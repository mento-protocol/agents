"""Case outcomes: the outcome of each case in each version, the outcome strip and the Test cases section.

Every outcome is built at render time from saved trial scores and the author's
failure review. The page shows them with scripts off. Glyphs are constant SVG;
no data reaches them.
"""
import re

from report_comparison import comparison
from report_html import (LONG_HEX, arm_label, cases_text, esc, heading, is_one_arm, ordered_variants,
                         short_revision_text)
from report_schema_extras import outcome_metric_id

# The outcome kinds: `kind` decides the group and the filter; `shown` is what the page marks. A candidate's
# change against the baseline shows as Regressed (passed there, failed here) or Fixed (the reverse).
CHANGES = ("regressed", "fixed")
WORDS = {"fail": "Fail", "fair-failure": "Fair failure", "case-defect": "Case defect",
         "not-run": "Not graded", "pass": "Pass", "regressed": "Regressed", "fixed": "Fixed"}
LEGEND_ORDER = ("pass", "fixed", "fail", "regressed", "fair-failure", "case-defect", "not-run")
CHANGE_NOTE = "Regressed: passed in the baseline, failed here. Fixed: failed in the baseline, passed here."
GLYPHS = {
    "regressed": '<path d="M6 2v8M2.8 6.8L6 10l3.2-3.2"/>',
    "fixed": '<path d="M6 10V2M2.8 5.2L6 2l3.2 3.2"/>',
    "pass": '<path d="M2.5 6.5l2.5 2.5 4.5-5"/>',
    "fail": '<path d="M3 3l6 6M9 3l-6 6"/>',
    "fair-failure": '<path d="M3 3l6 6M9 3l-6 6"/>',
    "case-defect": '<path d="M6 1.8l4.6 8.4H1.4z"/><path d="M6 5v2.1M6 8.4v.2"/>',
    "not-run": '<path d="M3 6h6"/>',
}
FAILED = ("fail", "fair-failure", "case-defect")
GROUPS = (("failed", "Failed"), ("not-run", "Not graded"), ("passed", "Passed"))
CONTROLS = ('<div class="case-controls" data-case-controls hidden>'
            '<button type="button" class="case-control" data-case-action="expand">Expand all</button>'
            '<button type="button" class="case-control" data-case-action="collapse">Collapse all</button>'
            '{filter}</div>')
FILTER = ('<label class="case-control case-filter"><input type="checkbox" data-case-filter> '
          'Show failed test cases only</label>'
          # The script writes "Showing 2 failed of 16 test cases" here; without the script the whole box stays hidden.
          '<p class="case-filter-status" role="status" aria-live="polite" data-case-status></p>')
# Above COMPACT_LIMIT cases the strip shows glyph squares without ids. Above COLLAPSE_LIMIT cells in all its
# rows it sits behind "Show all N test cases", so a large run keeps the strip under about 700 px on a phone.
COMPACT_LIMIT = 60
COLLAPSE_LIMIT = 240


def glyph(kind):
    return ('<svg class="glyph" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true" '
            f'focusable="false">{GLYPHS[kind]}</svg>')


def reviews(data):
    """The author's failure review, keyed by (version id, case id)."""
    sole = data["variants"][0]["id"]
    failures = (data.get("conclusion") or {}).get("failures", [])
    return {(f.get("variant_id", sole), f["case_id"]): f for f in failures}


def planned_per_case(data, variant, by_case):
    """The trials each test case should have while the version is still running: its planned trials over the test
    cases when they divide evenly, else 0 (unknown), so only the saved trials count. A complete version, or one
    where a test case already has more saved trials than that share, has no even share: its plan is uneven, so a
    test case with fewer trials than the share is not missing any."""
    count = len(data["dataset"]["cases"])
    planned = variant.get("planned") or 0
    if variant.get("status") == "complete" or not count or planned % count:
        return 0
    share = planned // count
    return 0 if any(len(trials) > share for trials in by_case.values()) else share


def case_outcomes(data):
    """(version id, case id) -> outcome; empty when the report has no outcome metric.

    A case whose graded trials all pass while other trials have no grade is not a pass: another trial could
    still fail. It counts as Not graded and its label says "Partly graded · 1 of 2" (graded of planned trials).
    A failed graded trial keeps the case a failure."""
    metric = outcome_metric_id(data)
    if metric is None:
        return {}
    reviewed = reviews(data)
    found = {}
    for variant in ordered_variants(data):
        by_case = {}
        for result in variant["results"]:
            by_case.setdefault(result["case_id"], []).append(result)
        per_case = planned_per_case(data, variant, by_case)
        for case in data["dataset"]["cases"]:
            trials = sorted(by_case.get(case["id"], []), key=lambda r: r["trial"])
            graded = [r for r in trials if r["status"] == "completed" and (r.get("scores") or {}).get(metric) is not None]
            passed = sum(1 for r in graded if r["scores"][metric] == 1)
            planned = max(len(trials), per_case)
            review = reviewed.get((variant["id"], case["id"]))
            counts = f" · {passed} of {len(graded)}" if len(graded) > 1 else ""
            word = None
            if not graded:
                kind = "not-run"
            elif passed == len(graded) and len(graded) < planned:
                kind, word, counts = "not-run", "Partly graded", f" · {len(graded)} of {planned}"
            elif passed == len(graded):
                kind = "pass"
            else:
                kind = review["kind"] if review else "fail"
            found[variant["id"], case["id"]] = {"kind": kind, "shown": kind, "review": review, "trials": trials,
                                                "counts": counts, "word": word}
    mark_changes(data, found)
    for outcome in found.values():
        # A Not graded case never shows a change, so its own word stays.
        outcome["label"] = (outcome.pop("word") or WORDS[outcome["shown"]]) + outcome.pop("counts")
    return found


def change(base, kind):
    """`regressed` or `fixed` against the baseline outcome, else None. A case defect is never a version change."""
    if base == "pass" and kind in ("fail", "fair-failure"):
        return "regressed"
    if base in ("fail", "fair-failure") and kind == "pass":
        return "fixed"
    return None


def mark_changes(data, found):
    """On a multi-arm page, mark each candidate outcome that differs from the baseline's for the same case.

    The Results table decides whether the versions can be compared on the outcome metric: eligibility, complete
    versions, the same trials, every trial graded, a consistent summary. A case shows a change only when that
    comparison reaches a direction. Otherwise each version keeps its own pass or fail. The gate is the table's
    own, so the strip cannot drift from it.
    """
    if is_one_arm(data):
        return
    base, *others = ordered_variants(data)
    metric = next(m for m in data["metrics"] if m["id"] == outcome_metric_id(data))
    for variant in others:
        if comparison(data, variant, metric)[0] == "neutral":
            continue
        for case in data["dataset"]["cases"]:
            outcome, before = found[variant["id"], case["id"]], found[base["id"], case["id"]]
            outcome["shown"] = change(before["kind"], outcome["kind"]) or outcome["kind"]


def shown_kinds(outcomes):
    return {o["shown"] for o in outcomes.values()}


def group_of(kinds):
    if any(k in FAILED for k in kinds):
        return "failed"
    return "passed" if all(k == "pass" for k in kinds) else "not-run"


def legend(data, outcomes, variant_id=None):
    """One item per outcome kind present, Pass always once a case is graded; with counts on a one-version page."""
    kinds = [o["shown"] for (v, _), o in outcomes.items() if variant_id is None or v == variant_id]
    items = []
    for kind in LEGEND_ORDER:
        count = kinds.count(kind)
        if count or (kind == "pass" and set(kinds) != {"not-run"}):
            number = f" {count}" if variant_id is not None else ""
            items.append(f'<span class="legend-item outcome-{kind}">{glyph(kind)}{WORDS[kind]}{number}</span>')
    return f'<p class="outcome-legend">{"".join(items)}</p>'


def cell_tip(case, outcome, tip_id):
    """What is behind a cell, shown on hover and keyboard focus without a click: the ID and outcome, the test
    case title, and the cause from the author's failure review when there is one."""
    review = outcome.get("review")
    cause = f'<span class="cell-tip-line">{esc(review["cause"])}</span>' if review else ""
    return (f'<span class="tip cell-tip" role="tooltip" id="{tip_id}">'
            f'<span class="cell-tip-head">{esc(case["id"])} · {esc(outcome["label"])}</span>'
            f'<span class="cell-tip-line">{esc(case["title"])}</span>{cause}</span>')


def cells(data, outcomes, variant_id):
    """One linked cell per test case. Above COMPACT_LIMIT test cases a cell is a 24 px glyph square; its ID is in
    hidden text and in the tip, and the row it links to shows it. The link's name holds the ID and the outcome."""
    compact = len(data["dataset"]["cases"]) > COMPACT_LIMIT
    arm = [v["id"] for v in ordered_variants(data)].index(variant_id)
    found = []
    for index, case in enumerate(data["dataset"]["cases"]):
        outcome = outcomes[variant_id, case["id"]]
        ident, word = esc(case["id"]), esc(outcome["label"])
        name = (f'<span class="visually-hidden">{ident}: {word}</span>' if compact else
                f'<span class="outcome-cell-id">{ident}</span><span class="visually-hidden">: {word}</span>')
        # Positions, not IDs, name the tip: an ID may hold any character, and two ID pairs never collide this way.
        tip_id = f"tip-cell-{arm}-{index}"
        found.append(f'<li><a class="outcome-cell outcome-{outcome["shown"]}" href="#case-{ident}" '
                     f'aria-describedby="{tip_id}">{glyph(outcome["shown"])}{name}'
                     f'{cell_tip(case, outcome, tip_id)}</a></li>')
    kind = " outcome-cells-compact" if compact else ""
    return f'<ol class="outcome-cells{kind}">{"".join(found)}</ol>'


def cell_block(data, outcomes, variant):
    """The cells of one version; behind a "Show all N test cases" disclosure when the strip would pass COLLAPSE_LIMIT cells."""
    found = cells(data, outcomes, variant["id"])
    count = len(data["dataset"]["cases"])
    if count * len(data["variants"]) <= COLLAPSE_LIMIT:
        return found
    who = "" if is_one_arm(data) else f'<span class="visually-hidden"> for {esc(arm_label(data, variant))}</span>'
    return f'<details class="outcome-all"><summary>Show all {cases_text(count)}{who}</summary>{found}</details>'


def row_count(data, outcomes, variant_id):
    """`3 of 4 pass` over graded cases only. A case that no trial graded never counts as a fail."""
    kinds = [outcomes[variant_id, c["id"]]["kind"] for c in data["dataset"]["cases"]]
    graded = [k for k in kinds if k != "not-run"]
    if not graded:
        return "Not graded"
    passed = graded.count("pass")
    if len(graded) == len(kinds):
        return f"{passed} of {len(kinds)} pass"
    return f"{passed} of {len(graded)} graded pass · {len(kinds) - len(graded)} not graded"


def outcome_strip(data):
    """One linked cell per case, in dataset order, one row per version; empty without an outcome metric or cases."""
    outcomes = case_outcomes(data)
    if not outcomes:
        return ""
    variants = ordered_variants(data)
    if is_one_arm(data):
        rows = cell_block(data, outcomes, variants[0]) + legend(data, outcomes, variants[0]["id"])
    else:
        rows = "".join(
            f'<div class="outcome-row"><p class="outcome-row-label">{esc(arm_label(data, v))} '
            f'<span class="outcome-row-count">{row_count(data, outcomes, v["id"])}</span></p>'
            f'{cell_block(data, outcomes, v)}</div>'
            for v in variants) + legend(data, outcomes)
    return ('<nav class="outcome-strip" aria-label="Outcome of each test case"><p class="label">Test case outcomes</p>'
            f'{rows}{strip_note(data, outcomes)}</nav>')


def strip_note(data, outcomes):
    """On a comparison, the review words and the change words under the strip; a one-version page needs neither,
    since its terms row defines the review words and it shows no change."""
    if is_one_arm(data):
        return ""
    notes = [review_note(data)] + ([CHANGE_NOTE] if shown_kinds(outcomes) & set(CHANGES) else [])
    text = " ".join(n for n in notes if n)
    return f'<p class="outcome-source">{text}</p>' if text else ""


def review_note(data):
    """Name only the review words that the author used: `fair failure`, `case defect` or both."""
    used = {f["kind"] for f in (data.get("conclusion") or {}).get("failures", [])}
    words = [f'"{WORDS[k]}"' if not i else f'"{WORDS[k].lower()}"'
             for i, k in enumerate(k for k in ("fair-failure", "case-defect") if k in used)]
    if not words:
        return ""
    if len(words) == 1:
        return f"{words[0]} is the author's review of each failure."
    return f"{words[0]} and {words[1]} are the author's review of each failure."


def trial_line(trial, metric, label):
    score = (trial.get("scores") or {}).get(metric)
    if trial["status"] != "completed":
        word = f'Not graded ({esc(trial["status"])})'
    elif score is None:
        word = f"Not graded (no {esc(label)} score)"
    else:
        word = "Pass" if score == 1 else "Fail"
    return f'<li><strong>Trial {trial["trial"]}</strong> · {word}</li>'


def result_block(outcome, metric, label, heading_text):
    lines = "".join(trial_line(t, metric, label) for t in outcome["trials"]) or "<li>No trial ran.</li>"
    review = ""
    if outcome["review"]:
        review = (f'<p class="case-review">A review found a {WORDS[outcome["review"]["kind"]].lower()}. '
                  '<a href="#failures">Read the cause and action</a></p>')
    return f'<p class="case-result-title">{esc(heading_text)}</p><ul class="trial-list">{lines}</ul>{review}'


def marks(data, outcomes, case_id):
    variants = ordered_variants(data)
    if is_one_arm(data):
        outcome = outcomes[variants[0]["id"], case_id]
        return f'<span class="outcome outcome-{outcome["shown"]}">{glyph(outcome["shown"])}{esc(outcome["label"])}</span>'
    found = []
    for v in variants:
        outcome = outcomes[v["id"], case_id]
        found.append(f'<span class="outcome outcome-{outcome["shown"]}" title="{esc(arm_label(data, v))}: {esc(outcome["label"])}">'
                     f'{glyph(outcome["shown"])}<span class="outcome-arm">{esc(arm_label(data, v))}</span>: {esc(outcome["label"])}</span>')
    return f'<span class="case-marks">{"".join(found)}</span>'


def causes(data, outcomes, case_id):
    """The one-line cause of each reviewed failure, shown in the collapsed row under the title; on a comparison
    each line names its version. Plain text: a link inside a row's summary would compete with opening the row."""
    lines = []
    for v in ordered_variants(data):
        outcome = outcomes[v["id"], case_id]
        if outcome["kind"] in FAILED and outcome["review"]:
            who = "" if is_one_arm(data) else f'<span class="outcome-arm">{esc(arm_label(data, v))}</span>: '
            lines.append(f'<span class="case-cause">{who}{esc(outcome["review"]["cause"])}</span>')
    return "".join(lines)


def case_row(data, outcomes, case):
    """A row: the outcome, the ID, the title and, for a reviewed failure, its cause. The tags are internal
    labels, so they show only in the opened row."""
    ident = esc(case["id"])
    all_tags = ""
    if case.get("tags"):
        listed = "".join(f'<span class="tag">{esc(tag)}</span>' for tag in case["tags"])
        all_tags = f'<div class="case-tags"><p class="label">Tags</p><p class="tags">{listed}</p></div>'
    mark, result, cause = "", "", ""
    if outcomes:
        metric = outcome_metric_id(data)
        label = next(m["label"] for m in data["metrics"] if m["id"] == metric)
        mark = marks(data, outcomes, case["id"])
        cause = causes(data, outcomes, case["id"])
        variants = ordered_variants(data)
        blocks = "".join(result_block(outcomes[v["id"], case["id"]], metric, label,
                                      "Result" if is_one_arm(data) else arm_label(data, v)) for v in variants)
        result = f'<div class="case-result">{blocks}</div>'
    return (f'<details class="case" id="case-{ident}"><summary>{mark}<strong class="case-id">{ident}</strong>'
            f'<span class="case-title">{esc(case["title"])}</span>{cause}</summary>'
            f'<div class="case-content">{result}{all_tags}<p class="label">Input</p><pre>{esc(case["input"])}</pre>'
            f'<p class="label">Checks that decide a pass</p><pre>{esc(case["expected"])}</pre></div></details>')


def case_list(data):
    """Controls and the case rows: failures first, in groups, when an outcome metric exists."""
    cases = data["dataset"]["cases"]
    if not cases:
        return '<p class="empty">No test cases supplied.</p>'
    outcomes = case_outcomes(data)
    if not outcomes:
        controls = CONTROLS.format(filter="") if len(cases) > 1 else ""
        return controls + f'<div class="case-list">{"".join(case_row(data, outcomes, c) for c in cases)}</div>'
    variants = ordered_variants(data)
    members = {key: [] for key, _ in GROUPS}
    for case in cases:
        members[group_of([outcomes[v["id"], case["id"]]["kind"] for v in variants])].append(case)
    shown = [key for key, _ in GROUPS if members[key]]
    controls = ""
    if len(cases) > 1:
        has_filter = members["failed"] and len(shown) > 1
        controls = CONTROLS.format(filter=FILTER if has_filter else "")
    groups = "".join(
        f'<div class="case-group" data-case-group="{key}"><h3 class="case-group-title">{title} · '
        f'{len(members[key])}</h3><div class="case-list">'
        + "".join(case_row(data, outcomes, c) for c in members[key]) + '</div></div>'
        for key, title in GROUPS if members[key])
    return controls + groups


RUN_FACTS_FILLER = {"this", "report", "the", "a", "an", "of", "run"}
RUN_FACTS_LIMIT = 160
# A part that holds a path (`~/` or `./`, two slashes, or a file name after a slash) or a long hex run, such as a
# hash, is for the machine; the JSON and Raw results keep it. A command such as `/review` stays.
MACHINE_PART = re.compile(r"(?:^|[\s(])(?:~|\.{1,2})/|/[\w.-]+/|\w/[\w-]+\.\w{1,5}\b|[0-9a-fA-F]{32,}")


def words(text):
    """The lowercase words of a text, without the punctuation around them; a `label:` word is left out."""
    return {w.strip(".,;()[]").lower() for w in str(text).split() if not w.endswith(":")} - {""}


def clean_parts(parts):
    """Each part once, without a final period, and without a part written for the machine."""
    kept = []
    for part in parts:
        part = str(part).strip().rstrip(".").strip()
        if part and part not in kept and not MACHINE_PART.search(part):
            kept.append(part)
    return kept


def short_runtime(runtime):
    """The runtime once, its ` · ` parts joined by commas: a part whose words all appeared in an earlier part, such
    as a `measured: 2.1` echo of the runner version, is left out."""
    kept, seen = [], set()
    for part in clean_parts(str(runtime).split(" · ")):
        found = words(part)
        if found and not found <= seen:
            kept.append(part)
        seen |= found
    return ", ".join(kept)


def version_changes(data, subtitle_text):
    """What the version is, from its `changes`: an entry that only names the baseline or repeats the run-shape
    sentence (`subtitle`), such as `Baseline of this report.`, says nothing new and is left out."""
    said = words(subtitle_text) | RUN_FACTS_FILLER
    return [c for c in clean_parts(data["variants"][0]["changes"]) if not words(c) <= said]


def cut(text, room):
    """`text` cut at a word boundary to fit `room` characters, with an ellipsis when cut."""
    if len(text) <= room:
        return text
    head = text[:max(0, room - 1)].rsplit(" ", 1)[0].rstrip(" ,;:")
    return f"{head}\u2026" if head else ""


def short_revision(variant):
    """The revision for the run line, shortened as everywhere on the page (`short_revision_text`); a path or a
    hash inside other text is for the machine and is left out (empty)."""
    value = str(variant.get("revision") or "").strip()
    if LONG_HEX.fullmatch(value):
        return short_revision_text(value)
    kept = clean_parts([value])
    return kept[0] if kept else ""


def run_facts(data, subtitle_text):
    """A one-arm run that has started has no setup section. One quiet line under the Test cases heading says what
    the version is, what ran it and, when no Raw results section lists it, which revision produced the result; the
    title and the Eval scope block say what ran, so the line leaves out the words of the run-shape sentence
    (`subtitle`), which names the version and the test case count. The dataset provenance and version stay in the
    JSON and in Raw results. The line holds about RUN_FACTS_LIMIT characters at most, cut at a word. A revision
    links to its `revision_url`, whose title holds the full revision."""
    variant = data["variants"][0]
    facts = [("Version", "; ".join(version_changes(data, subtitle_text))),
             ("Runtime", short_runtime(variant.get("runtime") or ""))]
    rev = short_revision(variant)
    said = words(subtitle_text) | set().union(*(words(text) for _, text in facts))
    # Raw results list the revision when files are linked; a revision whose words the line already holds is said.
    if not data.get("artifacts") and not words(rev) <= said:
        facts.append(("Revision", rev))
    # The revision is the only place that names the version that produced the result, so a long change list or
    # runtime never pushes it out: it takes at most half the line, and the other parts share the rest.
    reserved = 0
    if facts[-1][0] == "Revision":
        facts[-1] = ("Revision", cut(rev, RUN_FACTS_LIMIT // 2 - len("Revision") - 4))
        reserved = len("Revision") + 4 + len(facts[-1][1]) if facts[-1][1] else 0
    parts, room = [], RUN_FACTS_LIMIT - reserved
    for label, text in facts:
        if label == "Revision":
            room += reserved
        text = cut(text, room - len(label) - 1 - (3 if parts else 0))
        if not text:
            continue
        room -= len(label) + 1 + len(text) + (3 if parts else 0)
        shown = esc(text)
        if label == "Revision" and variant.get("revision_url"):
            shown = f'<a href="{esc(variant["revision_url"])}" title="{esc(variant["revision"])}">{shown}</a>'
        parts.append(f'<span class="run-facts-label">{label}</span> {shown}')
    return f'<p class="hint run-facts">{" · ".join(parts)}</p>' if parts else ""


def dataset_section(data, subtitle_text=""):
    dataset = data["dataset"]
    if is_one_arm(data) and data["run"]["status"] != "planned":
        title = heading("Test cases") + run_facts(data, subtitle_text)
    else:
        title = heading("Test cases", f'{cases_text(len(dataset["cases"]))} · version {dataset["version"]}')
    return f'<section id="dataset">{title}{case_list(data)}</section>'
