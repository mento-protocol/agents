"""The author's conclusion: the answer box in the summary and the What we learned section."""
import re

from report_cases import WORDS, case_outcomes, glyph
from report_html import arm_labels, esc, heading, is_one_arm, ordered_variants, prose

# A baseline-only answer has no status chip: a one-version page is a baseline run, and its title and About block
# say what ran.
STATUS_LABELS = {
    "improvement": "Improvement",
    "regression": "Regression",
    "inconclusive": "Inconclusive",
    "incomplete": "Incomplete",
}
KIND_LABELS = {"case-defect": "Case defect", "fair-failure": "Fair failure"}
KIND_ORDER = ("case-defect", "fair-failure")
# The terms read the normal case first: a fair failure, then a case defect. The failures list keeps KIND_ORDER, so a
# case defect, which needs a repair, comes first there.
TERM_KIND_ORDER = ("fair-failure", "case-defect")
TERMS = (
    ("Test case", "One input for the agent, with the checks that decide whether a trial passes."),
    ("Trial", "One attempt at one test case."),
)
FAIR_ACTION = "none. The test case is fair and stays."
REPORTED_NOTE = "Reported checks only: they are not part of the required-check count or the grade."
NO_ACTION = "none supplied."
# The test case term already says that checks decide whether a trial passes, so a required check needs no term.
CHECK_TERMS = (
    ("Reported check", re.compile(r"\breported checks?\b", re.IGNORECASE),
     "An extra check. Its result is a warning signal and never changes pass or fail."),
)
CHANGE_TERMS = {
    "regressed": "The test case passed in the baseline and failed in this version.",
    "fixed": "The test case failed in the baseline and passed in this version.",
}
KIND_TERMS = {
    "fair-failure": "The version really failed what the test case asks. The test case stays.",
    "case-defect": "The test case is wrong. Its failures say nothing about the version. Repair the test case.",
}


def next_line(data, conclusion):
    """The first next step, with a link to the full list when there are more; nothing when the author gave none.
    Its label is the card's label and its text has an element of its own, so the two sit on the card's two
    columns like every other block."""
    steps = conclusion.get("next_steps") or []
    if not steps:
        return ""
    first = prose(data, steps[0])
    count = "Both" if len(steps) == 2 else f"All {len(steps)}"
    more = f' <a href="#next-steps">{count} next steps</a>' if len(steps) >= 2 else ""
    return (f'<p class="verdict-next"><span class="label">Next</span> '
            f'<span class="next-text">{first}{more}</span></p>')


def answer_box(data):
    """The answers, the status word (none for a baseline-only run) and the next step; empty until a conclusion
    exists. With `answers`, each question has its own numbered answer, in the order of `questions`; otherwise one
    answer (or the explanation when there is none) answers the decision."""
    conclusion = data.get("conclusion")
    if not conclusion:
        return ""
    status = conclusion["status"]
    chip = f'<span class="answer-status">{esc(STATUS_LABELS[status])}</span>' if status in STATUS_LABELS else ""
    answers = conclusion.get("answers") or []
    if len(answers) > 1:
        body = ('<ol class="answer-list">'
                + "".join(f'<li class="answer-text">{prose(data, a)}</li>' for a in answers) + "</ol>")
    else:
        single = answers[0] if answers else conclusion.get("answer", conclusion["text"])
        body = f'<p class="answer-text">{prose(data, single)}</p>'
    label = "Answers" if len(answers) > 1 else "Answer"
    return (f'<div class="answer answer-{esc(status)}">'
            f'<p class="answer-head"><span class="label">{label}</span>{chip}</p>'
            f'{body}{next_line(data, conclusion)}</div>')


def lead(data, conclusion):
    """The explanation, only when it differs from the answer shown in the summary. Per-question answers never
    equal the explanation, so it always shows with them."""
    if "answers" not in conclusion and ("answer" not in conclusion or conclusion["text"] == conclusion["answer"]):
        return ""
    return f'<p class="conclusion-lead">{prose(data, conclusion["text"])}</p>'


def learnings(data, conclusion):
    """The author's learnings as a numbered list, one point each. It is the first row of the section's card."""
    items = conclusion.get("learnings") or []
    if not items:
        return ""
    return '<ol class="learning-list">' + "".join(f"<li>{prose(data, v)}</li>" for v in items) + "</ol>"


def ordered_failures(data):
    """Case defects first, then fair failures; within a kind, dataset order, then version order."""
    cases = {c["id"]: i for i, c in enumerate(data["dataset"]["cases"])}
    arms = {v["id"]: i for i, v in enumerate(ordered_variants(data))}
    sole = data["variants"][0]["id"]
    return sorted(data["conclusion"].get("failures", []),
                  key=lambda f: (KIND_ORDER.index(f["kind"]), cases[f["case_id"]],
                                 arms[f.get("variant_id", sole)]))


def action_line(data, failure):
    """Every failure has an Action line: the author's action, else a constant line marked as the page's own words."""
    if "action" in failure:
        text, cls = prose(data, failure["action"]), "failure-action"
    else:
        text = FAIR_ACTION if failure["kind"] == "fair-failure" else NO_ACTION
        cls = "failure-action failure-action-default"
    return f'<p class="{cls}"><span class="failure-action-label">Action:</span> {text}</p>'


def failure_item(data, failure, outcomes):
    """One shape for every failure: the title with the ID link and the mark behind it (and the version on a
    comparison), then the cause, then the action."""
    titles = {c["id"]: c["title"] for c in data["dataset"]["cases"]}
    labels = arm_labels(data)
    case_id = failure["case_id"]
    variant_id = failure.get("variant_id", data["variants"][0]["id"])
    outcome = outcomes.get((variant_id, case_id)) or {}
    # A candidate failure that passed in the baseline reads as Regressed; the review still shows in the action.
    shown = "regressed" if outcome.get("shown") == "regressed" else failure["kind"]
    word = WORDS[shown] if shown == "regressed" else KIND_LABELS[shown]
    variant = "" if is_one_arm(data) else f'<span class="failure-variant">{esc(labels[variant_id])}</span>'
    return (f'<li class="failure"><p class="failure-head"><span class="failure-title">{esc(titles[case_id])}</span>'
            f'<a class="case-ref" href="#case-{esc(case_id)}">{esc(case_id)}</a>'
            f'<span class="outcome outcome-{shown}">{glyph(shown)}{word}</span>{variant}</p>'
            f'<p class="failure-cause">{prose(data, failure["cause"])}</p>{action_line(data, failure)}</li>')


def row(label, body, ident=""):
    """One row of the section's card: the summary card's label, then the content."""
    id_attr = f' id="{ident}"' if ident else ""
    return f'<div class="conclusion-row"{id_attr}><dt class="label">{label}</dt><dd>{body}</dd></div>'


def rows(data):
    """Labelled rows in a fixed order: Learnings, Failures, the author's findings, Limits, Next steps (two or
    more)."""
    conclusion = data["conclusion"]
    found = []
    points = learnings(data, conclusion)
    if points:
        found.append(row("Learnings", points))
    failures = ordered_failures(data)
    if failures:
        outcomes = case_outcomes(data)
        items = "".join(failure_item(data, f, outcomes) for f in failures)
        found.append(row("Failures", f'<ul class="failure-list">{items}</ul>', "failures"))
    for finding in conclusion.get("findings", []):
        # A constant note, so a reported-check count never reads as the required-check count beside it.
        note = f'<p class="finding-note">{REPORTED_NOTE}</p>' if CHECK_TERMS[0][1].search(finding["label"]) else ""
        found.append(row(esc(finding["label"]), f'<p>{prose(data, finding["text"])}</p>{note}'))
    if conclusion.get("limits"):
        items = "".join(f"<li>{prose(data, v)}</li>" for v in conclusion["limits"])
        found.append(row("Limits", f'<ul class="plain-list">{items}</ul>', "limits"))
    steps = conclusion.get("next_steps") or []
    if len(steps) >= 2:
        items = "".join(f"<li>{prose(data, v)}</li>" for v in steps)
        found.append(row("Next steps", f'<ol class="next-list">{items}</ol>', "next-steps"))
    return found


def page_text(data):
    """The author's words that the page shows about metrics, findings and learnings, for the check terms."""
    parts = [f'{m["label"]} {m["definition"]}' for m in data["metrics"]]
    conclusion = data.get("conclusion") or {}
    parts += [f'{f["label"]} {f["text"]}' for f in conclusion.get("findings", [])]
    parts += conclusion.get("learnings", [])
    return " ".join(parts)


def terms(data):
    """The "How to read this" row in the summary: test case and trial always; each other word only when the page
    shows it. Each definition stays short, so the row fits the first screen."""
    kinds = {f["kind"] for f in (data.get("conclusion") or {}).get("failures", [])}
    text = page_text(data)
    shown = {o["shown"] for o in case_outcomes(data).values()}
    entries = list(TERMS) + [(term, meaning) for term, pattern, meaning in CHECK_TERMS if pattern.search(text)]
    entries += [(KIND_LABELS[k], KIND_TERMS[k]) for k in TERM_KIND_ORDER if k in kinds]
    entries += [(WORDS[k], meaning) for k, meaning in CHANGE_TERMS.items() if k in shown]
    body = "".join(f"<div><dt>{term}</dt><dd>{text}</dd></div>" for term, text in entries)
    return f'<div class="verdict-terms"><p class="label">How to read this</p><dl class="terms">{body}</dl></div>'


def has_conclusion_section(data):
    conclusion = data.get("conclusion")
    return bool(conclusion) and bool(lead(data, conclusion) or rows(data))


def conclusion_section(data):
    """What we learned: the intro, then one card of labelled rows, the numbered learnings first. Empty when the
    answer box already says everything."""
    if not has_conclusion_section(data):
        return ""
    found = rows(data)
    listing = f'<dl class="conclusion-rows">{"".join(found)}</dl>' if found else ""
    return (f'<section id="conclusion" aria-labelledby="conclusion-title">'
            f'{heading("What we learned", ident="conclusion-title")}'
            f'{lead(data, data["conclusion"])}{listing}</section>')
