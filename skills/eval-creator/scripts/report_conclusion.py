"""The author's conclusion: the Answer, What we learned and Next rows of the summary, the Glossary and Failures rows
of the Results card, and the Learnings in detail section."""
import re

from report_cases import WORDS, case_outcomes, glyph
from report_html import arm_labels, esc, heading, is_one_arm, ordered_variants, prose

# A baseline-only answer has no status chip: a one-version page is a baseline run, and its title and Eval scope
# block say what ran.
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
# Every word the Glossary row can define on its own. An author's `terms` entry may not define one of them again.
PAGE_TERMS = (tuple(term for term, _ in TERMS) + tuple(term for term, _, _ in CHECK_TERMS)
              + tuple(KIND_LABELS[k] for k in TERM_KIND_ORDER) + tuple(WORDS[k] for k in CHANGE_TERMS))


def all_link(count, target, noun):
    """` Both next steps` or ` All 3 learnings`: the link from a summary row to the full list, for two or more."""
    if count < 2:
        return ""
    words = "Both" if count == 2 else f"All {count}"
    return f' <a href="#{target}">{words} {noun}</a>'


def next_row(data):
    """The summary's Next row: the first next step, with a link to the full list when there are more; nothing when
    the author gave none. It is a plain row of its own, after What we learned, so the card ends with the action."""
    steps = (data.get("conclusion") or {}).get("next_steps") or []
    if not steps:
        return ""
    more = all_link(len(steps), "next-steps", "next steps")
    return (f'<div class="verdict-next"><p class="label">Next</p>'
            f'<p class="next-text">{prose(data, steps[0])}{more}</p></div>')


def learned_text(data):
    """The explanation (`conclusion.text`) when the summary shows it as What we learned, else None. It shows only
    when it differs from the answer; without `answer` or `answers` the answer row already shows it. Per-question
    answers never equal the explanation, so it always shows with them."""
    conclusion = data.get("conclusion")
    if not conclusion:
        return None
    if "answers" not in conclusion and ("answer" not in conclusion or conclusion["text"] == conclusion["answer"]):
        return None
    return conclusion["text"]


def learned_row(data):
    """The summary's What we learned row: the author's two or three sentences that sum up the run, with a link to
    the numbered learnings in Learnings in detail when there are two or more."""
    text = learned_text(data)
    if text is None:
        return ""
    # Two or more learnings always render the Learnings in detail section, so the link always has a target.
    more = all_link(len(data["conclusion"].get("learnings") or []), "conclusion", "learnings")
    return (f'<div class="verdict-learned"><p class="label">What we learned</p>'
            f'<p class="learned-text">{prose(data, text)}{more}</p></div>')


def answer_box(data):
    """The answers and the status word (none for a baseline-only run); empty until a conclusion exists. With
    `answers`, each question has its own numbered answer, in the order of `questions`; otherwise one answer (or the
    explanation when there is none) answers the decision. The next step has a row of its own."""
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
            f'{body}</div>')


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


def failures_row(data):
    """The Results card's Failures row: every reviewed failure, case defects first. Its `failures` anchor is the
    target of the test case rows' "Read the cause and action" links. Empty without reviewed failures."""
    if not (data.get("conclusion") or {}).get("failures"):
        return ""
    outcomes = case_outcomes(data)
    items = "".join(failure_item(data, f, outcomes) for f in ordered_failures(data))
    return (f'<div class="verdict-failures" id="failures"><p class="label">Failures</p>'
            f'<ul class="failure-list">{items}</ul></div>')


def rows(data):
    """Labelled rows in a fixed order: Learnings, the author's findings, Limits, Next steps (two or more). The
    failures are in the Results card."""
    conclusion = data["conclusion"]
    found = []
    points = learnings(data, conclusion)
    if points:
        found.append(row("Learnings", points))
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


def page_terms(data):
    """The page's own terms as (term, meaning) pairs: test case and trial always; each other word only when the
    page shows it."""
    kinds = {f["kind"] for f in (data.get("conclusion") or {}).get("failures", [])}
    text = page_text(data)
    shown = {o["shown"] for o in case_outcomes(data).values()}
    entries = list(TERMS) + [(term, meaning) for term, pattern, meaning in CHECK_TERMS if pattern.search(text)]
    entries += [(KIND_LABELS[k], KIND_TERMS[k]) for k in TERM_KIND_ORDER if k in kinds]
    entries += [(WORDS[k], meaning) for k, meaning in CHANGE_TERMS.items() if k in shown]
    return entries


def terms(data):
    """The Glossary row of the Results card: first the words the eval coined (the author's `terms`), then the
    page's own terms. Each definition stays short, so the row stays a quick reference."""
    own = "".join(f"<div><dt>{esc(t['term'])}</dt><dd>{prose(data, t['meaning'])}</dd></div>"
                  for t in data.get("terms") or [])
    body = own + "".join(f"<div><dt>{term}</dt><dd>{text}</dd></div>" for term, text in page_terms(data))
    return f'<div class="verdict-terms"><p class="label">Glossary</p><dl class="terms">{body}</dl></div>'


def has_conclusion_section(data):
    """True when Learnings in detail has a row: learnings, a finding, limits or two or more next steps."""
    return bool(data.get("conclusion")) and bool(rows(data))


def conclusion_section(data):
    """Learnings in detail: one card of labelled rows, the numbered learnings first. Empty when the summary already
    says everything."""
    if not has_conclusion_section(data):
        return ""
    return (f'<section id="conclusion" aria-labelledby="conclusion-title">'
            f'{heading("Learnings in detail", ident="conclusion-title")}'
            f'<dl class="conclusion-rows">{"".join(rows(data))}</dl></section>')
