"""The top of the report: a comparison's header subtitle, the Summary card with its run line, the Results card with
its tiles, and the setup section."""
import re

from report_about import about_block
from report_cases import case_outcomes, cut, outcome_strip
from report_comparison import comparison, scoped_results
from report_conclusion import answer_box, failures_row, learned_row, next_row, terms
from report_cost import cost_tile
from report_format import (band_html, check_note, counts_trials, display_label, format_duration,
                           informative_note, is_binary_rate, metric_tip, partial_text, per_trial_text, rate_value,
                           row_step, scope_text, value_html)
from report_html import (Tip, arm_label, cases_text, display, esc, heading, is_one_arm, label_info, list_html,
                         ordered_variants, pill, prose, revision)
from report_schema_extras import outcome_metric_id

MAX_TILES = 5
# Default headline numbers on a comparison: 3, so the cost and repair tiles still fit in MAX_TILES.
MAX_AUTO_TILES = 3
MAX_LINKED_IDS = 6
MAX_ARM_ID = 3
REPAIR_LABEL = "Test cases that need repair"
REPAIR_TIP = ("These test cases are broken, so their failures say nothing about the version. Repair them before "
              "you compare versions.")
# Each line of the repair tile's tip keeps the first sentence of a cause; a longer first sentence is cut at a
# word near this many characters.
REPAIR_SENTENCE_LIMIT = 140
SENTENCE_END = re.compile(r"(?<=[.!?])\s")
# The outcome metric's tile and the run title use this word: a trial passes or fails, whatever the author's label.
PASSED = "Passed"
ALERTS = {
    "running": "This run is still going. Values cover completed trials only.",
    "incomplete": "This run stopped before every trial finished. Values cover completed trials only.",
    "failed": "This run failed. Values cover completed trials only.",
    "planned": "No trial has run yet.",
}


def unit_of(metric):
    return str(metric.get("unit", "")).strip().lower()


ARM_VERBS = ("solved", "solves", "scored", "scores", "passed", "passes", "failed", "fails", "completed",
             "completes", "beat", "beats", "missed", "misses", "found", "finds")


def names_an_arm(data, title):
    """True when a one-arm title uses the arm's short ID as a name.

    That is `Results: A ...`, or the ID followed by an arm verb, as in `A solved 14 of 16`. The article in
    `A faster prompt`, the `A/B` in `A/B test` and a comparison page never count.
    """
    if not is_one_arm(data):
        return False
    ident = data["variants"][0]["id"]
    if len(ident) > MAX_ARM_ID:
        return False
    name = rf"(?<![\w/]){re.escape(ident)}(?![\w/])"
    verbs = "|".join(ARM_VERBS)
    return bool(re.match(rf"\s*Results:\s*{name}", title) or re.search(rf"{name}\s+(?:{verbs})\b", title))


def sentence_start(text):
    return text[:1].upper() + text[1:]


def heading_title(data):
    """The page heading as plain text: the supplied title, or a run title when a one-arm title names the arm.

    The fallback reads as a sentence and uses only saved numbers: the first headline metric's counts and the
    author's case defects. The outcome metric reads `passed`; another one-word past-tense metric such as `Built`
    becomes the verb.
    """
    title = data["title"]
    if not names_an_arm(data, title):
        return title
    base = data["variants"][0]
    name = sentence_start(arm_label(data, base))
    metrics = headline_metrics(data)
    row = summary_row(base, metrics[0]) if metrics else {}
    if metrics and counts_known(metrics[0], row):
        label = tile_label(data, metrics[0])
        counts = f'{row["numerator"]:,} of {trials_text(base, metrics[0], row)}'
        verb = re.fullmatch(r"[A-Za-z]+ed", label)
        result = f"{name} {label.lower()} {counts}" if verb else f"{name}: {label} in {counts}"
    else:
        result = f"{name}: baseline run"
    failures = (data.get("conclusion") or {}).get("failures") or []
    defects = len({f["case_id"] for f in failures if f["kind"] == "case-defect"})
    repair = f'; {defects} test case{" needs" if defects == 1 else "s need"} repair' if defects else ""
    return result + repair


def subtitle(data):
    """One sentence that names the run's shape: a baseline run or a comparison. The header shows it only on a
    comparison; a one-version page's title and Eval scope block already say what ran, and the Test cases line uses
    this sentence to leave out words it already holds. A comparison's sentence has a verb, and each version's
    label stands in quotation marks, so a label that holds "and" or reads like part of the sentence stays one
    name."""
    variants = ordered_variants(data)
    base, others = esc(arm_label(data, variants[0])), [f"“{esc(arm_label(data, v))}”" for v in variants[1:]]
    count = cases_text(len(data["dataset"]["cases"]))
    if not others:
        return f"Baseline run of {base} on {count}."
    if len(others) == 1:
        named = others[0]
    elif len(others) == 2:
        named = f"{others[0]} and {others[1]}"
    elif len(others) == 3:
        named = f"{others[0]}, {others[1]}, and {others[2]}"
    else:
        named = f"{len(others)} candidate versions"
    return f"This eval compares “{base}” (the baseline) with {named} on {count}."


def change_size(data, variant, metric):
    """How far a version's summary moved from the baseline's, from 0 to 1, so metrics of any unit rank together."""
    base = summary_row(next(v for v in data["variants"] if v["id"] == data["baseline_id"]), metric)
    row = summary_row(variant, metric)
    before, after = base["value"], row["value"]
    if is_binary_rate(metric) and has_counts(base) and has_counts(row):
        before, after = base["numerator"] / base["denominator"], row["numerator"] / row["denominator"]
    largest = max(abs(before), abs(after))
    return abs(after - before) / largest if largest else 0


def changed_metrics(data):
    """Metrics that a candidate measurably moved against the baseline: (worse, better), each largest change first.

    Only a Better or Worse comparison counts. An unknown, partial or not comparable difference never counts.
    A metric that is worse for any candidate counts as worse.
    """
    found = {"worse": [], "better": []}
    for index, metric in enumerate(data["metrics"]):
        sizes = {"worse": [], "better": []}
        for variant in ordered_variants(data)[1:]:
            state, _ = comparison(data, variant, metric)
            if state in sizes:
                sizes[state].append(change_size(data, variant, metric))
        state = "worse" if sizes["worse"] else "better" if sizes["better"] else None
        if state:
            found[state].append((-max(sizes[state]), index, metric))
    return tuple([m for _, _, m in sorted(found[key], key=lambda item: item[:2])] for key in ("worse", "better"))


def deciding_metrics(data):
    """A comparison's default headline: the largest regression, the largest improvement, then the other changes.

    The primary (first) metric leads when it changed. Empty when no metric changed.
    """
    worse, better = changed_metrics(data)
    order = worse[:1] + better[:1] + worse[1:] + better[1:]
    primary = data["metrics"][0]
    if primary in order:
        order = [primary] + [m for m in order if m is not primary]
    return order[:MAX_AUTO_TILES]


def headline_metrics(data):
    """The supplied headline metrics; else, on a comparison, the metrics that changed against the baseline;
    else the first metric, the first tokens metric and the first seconds metric."""
    by_id = {m["id"]: m for m in data["metrics"]}
    if "headline_metric_ids" in data:
        return [by_id[i] for i in data["headline_metric_ids"]]
    if not is_one_arm(data):
        deciding = deciding_metrics(data)
        if deciding:
            return deciding
    picks = []
    candidates = (data["metrics"][:1],
                  [m for m in data["metrics"] if unit_of(m) == "tokens"][:1],
                  [m for m in data["metrics"] if unit_of(m) == "seconds"][:1])
    for found in candidates:
        if found and found[0] not in picks:
            picks.append(found[0])
    return picks


def summary_row(variant, metric):
    return next((r for r in variant["summary"] if r["metric_id"] == metric["id"]), {})


def has_counts(row):
    return row.get("numerator") is not None and row.get("denominator")


def counts_known(metric, row):
    """True when a binary rate has a known value and counts: the tile then shows `n/d` and the rate.

    A rate with counts but no value stays unknown, as the Results table shows it. Any other metric shows its value.
    """
    return is_binary_rate(metric) and bool(has_counts(row)) and row.get("value") is not None


def is_known(row):
    return row.get("value") is not None


def all_graded(variant, metric, row):
    """True when every planned trial in the metric's scope has a grade, so `graded` would add nothing."""
    return (variant["completed"] == variant["planned"]
            and row.get("denominator") == len(scoped_results(variant, metric)))


def trials_text(variant, metric, row):
    """`28 trials`, or `26 graded trials` when some planned trials have no grade."""
    graded = "" if all_graded(variant, metric, row) else "graded "
    return f'{row["denominator"]:,} {graded}trial{"" if row["denominator"] == 1 else "s"}'


def tile_label(data, metric):
    """`Passed` for the outcome metric with counts, so the reader meets one word for a trial's result; else the
    metric's display label."""
    return PASSED if metric["id"] == outcome_metric_id(data) and is_binary_rate(metric) else display_label(metric)


def rate_text(metric, row):
    rate = row["numerator"] / row["denominator"]
    if metric["unit"] == "fraction":
        return value_html("fraction", rate)
    return value_html("percent", rate * 100)


def tile_value(metric, row, step=0):
    if not is_known(row):
        return display(None)
    if counts_known(metric, row):
        return f'{display(row["numerator"])}/{display(row["denominator"])}'
    return value_html(metric["unit"], row["value"], step=step)


def tile_sub(variant, metric, row):
    if not is_known(row):
        return ""
    if counts_known(metric, row):
        return f"{rate_text(metric, row)} of {trials_text(variant, metric, row)}"
    if per_trial_text(metric):
        return per_trial_text(metric)
    if unit_of(metric) != "seconds" and counts_trials(metric) and row.get("denominator") is not None:
        return f'over {display(row["denominator"])} trials'
    return ""


def metric_tile(data, metric, last=False):
    """One headline tile: label (with an info icon when the metric says what it measures), value and sub-label.
    `last` anchors the tooltip to the right edge, so the right-most tile's tip stays on the screen."""
    variants = ordered_variants(data)
    rows = [summary_row(v, metric) for v in variants]
    if not any(is_known(row) for row in rows):
        return ""
    # A one-arm tile's tip adds the author's note on its value when the note says more than the tile; a
    # comparison table shows the notes, so a comparison tile's tip never carries the baseline's note.
    tip = metric_tip(metric, informative_note(rows[0].get("note"), rows[0]) if is_one_arm(data) else "")
    name = tile_label(data, metric)
    label = f'<dt>{label_info(name, tip, "tile-" + metric["id"], end=last)}</dt>'
    note = f'<dd class="tile-note">{check_note(metric)}</dd>' if check_note(metric) else ""
    if is_one_arm(data):
        # A rate's bar shows how close it is to the best possible, as in the Results stats. It opens the sub-line, so
        # it adds no height of its own and the tiles beside it keep their spacing.
        bar = band_html(metric, rate_value(metric, rows[0])) if is_known(rows[0]) else ""
        sub = tile_sub(variants[0], metric, rows[0])
        # A metric that counts only some test cases says so on its tile, since a headline tile leaves the stat grid
        # and the other test cases would otherwise read as missing evidence.
        scope = scope_text(data, metric)
        if scope and is_known(rows[0]):
            sub = f"{sub} · applies to {scope}" if sub else f"applies to {scope}"
        sub_html = f'<dd class="tile-sub">{bar}{sub}</dd>' if sub or bar else ""
        # Trials that carry no value are named on the tile, as in the stats, since the tile is not repeated there.
        partial = partial_text(variants[0], metric, rows[0])
        partial_html = f'<dd class="tile-note">{partial}</dd>' if partial else ""
        return (f'<div class="tile">{label}<dd class="tile-value numeric">{tile_value(metric, rows[0])}</dd>'
                f'{sub_html}{partial_html}{note}</div>')
    # The same tie-break as the Results table: rounding never shows two different values as one text.
    step = row_step(metric["unit"], [rate_value(metric, r) for r in rows])
    items = [f'<li><span class="tile-arm">{esc(arm_label(data, variants[0]))}</span> '
             f'<strong class="numeric">{tile_value(metric, rows[0], step)}</strong></li>']
    for variant, row in zip(variants[1:], rows[1:]):
        state, text = comparison(data, variant, metric)
        items.append(f'<li class="comparison-{esc(state)}"><span class="tile-arm">{esc(arm_label(data, variant))}</span> '
                     f'<strong class="numeric">{tile_value(metric, row, step)}</strong> '
                     f'<span class="comparison-label">{esc(text)}</span></li>')
    return (f'<div class="tile tile-compare">{label}<dd><ul class="tile-arms">{"".join(items)}</ul></dd>'
            f'{shared_sub(variants, metric, rows)}{note}</div>')


def shared_sub(variants, metric, rows):
    """The trial count under a comparison tile, when every version has the same one; a rate stays per version."""
    if any(not is_known(row) or counts_known(metric, row) for row in rows):
        return ""
    subs = {tile_sub(variant, metric, row) for variant, row in zip(variants, rows)}
    sub = subs.pop() if len(subs) == 1 else ""
    return f'<dd class="tile-sub">{sub} each</dd>' if sub.startswith("over ") else ""


def repair_tile(data):
    """Cases the author marked as defects in the case itself; only when there is at least one.

    A zero tile would take a headline place to say nothing; the Test cases groups already show the count. The
    sub-line names the fit count, so an answer that says "15 of 16 cases fit" matches a number in the strip, only
    when every case was graded and every failure was reviewed. Otherwise a case with no defect entry is not known
    to be fit, so the line gives the case total and no fit count.
    """
    failures = (data.get("conclusion") or {}).get("failures") or []
    defects = {f["case_id"] for f in failures if f["kind"] == "case-defect"}
    cases = data["dataset"]["cases"]
    ids = [c["id"] for c in cases if c["id"] in defects]
    if not ids:
        return ""
    links = ", ".join(f'<a href="#case-{esc(i)}">{esc(i)}</a>' for i in ids[:MAX_LINKED_IDS])
    if len(ids) > MAX_LINKED_IDS:
        links += f" and {len(ids) - MAX_LINKED_IDS} more"
    kinds = {o["kind"] for o in case_outcomes(data).values()}
    settled = bool(kinds) and not kinds & {"fail", "not-run"}
    count = f"{len(cases) - len(ids)} of {cases_text(len(cases))} fit" if settled else f"of {cases_text(len(cases))}"
    # The repair tile follows every metric tile, so its tip opens toward the left.
    tip = Tip(REPAIR_TIP, lines=repair_lines(data, ids))
    return (f'<div class="tile"><dt>{label_info(REPAIR_LABEL, tip, "gen-repair", end=True)}</dt>'
            f'<dd class="tile-value numeric">{len(ids)}</dd><dd class="tile-sub">{count} · {links}</dd></div>')


def repair_lines(data, ids):
    """One plain line per test case with a case defect for the repair tile's tip, `ID: cause`, in dataset order
    (`ids`). A test case that several versions report keeps the cause of the first version in the page's order.
    Each line keeps the cause's first sentence. The same cap as the tile's links applies, with the rest counted on
    a last line."""
    rank = {v["id"]: index for index, v in enumerate(data["variants"])}
    sole = data["variants"][0]["id"]
    causes = {}
    found = [f for f in data["conclusion"]["failures"] if f["kind"] == "case-defect"]
    for failure in sorted(found, key=lambda f: rank.get(f.get("variant_id", sole), len(rank))):
        causes.setdefault(failure["case_id"], failure["cause"])
    lines = [f"{ident}: {first_sentence(causes[ident])}" for ident in ids if ident in causes]
    if len(lines) > MAX_LINKED_IDS:
        lines = lines[:MAX_LINKED_IDS] + [f"And {len(lines) - MAX_LINKED_IDS} more."]
    return tuple(lines)



def first_sentence(text):
    """The first sentence of `text`; one over REPAIR_SENTENCE_LIMIT characters is cut at a word, with an
    ellipsis."""
    sentence = SENTENCE_END.split(text.strip(), maxsplit=1)[0]
    return cut(sentence, REPAIR_SENTENCE_LIMIT)


TIME_AND_TOKEN_UNITS = {"tokens", "token", "seconds", "second", "sec", "s"}


def tile_plan(data):
    """The headline metrics that draw a tile, and the extra tiles after them: a cost tile on a comparison without
    a time or token headline, then the repair tile."""
    shown = [(m, metric_tile(data, m)) for m in headline_metrics(data)]
    # A time or token headline without a value draws no tile, so it does not stand in for the cost tile.
    has_cost = any(t and unit_of(m) in TIME_AND_TOKEN_UNITS for m, t in shown)
    extra = [t for t in ("" if is_one_arm(data) or has_cost else cost_tile(data), repair_tile(data)) if t]
    return [m for m, t in shown if t][:MAX_TILES - len(extra)], extra


def tile_metrics(data):
    """The metrics the summary shows as tiles, so a one-arm Results section does not repeat them."""
    return tile_plan(data)[0]


def tiles(data):
    """Headline metric tiles, then a cost tile on a comparison without a time or token headline, then repairs."""
    kept, extra = tile_plan(data)
    # Built again with `last` so the right-most metric tile, when no extra tile follows, opens its tip leftward.
    found = [metric_tile(data, m, last=not extra and i == len(kept) - 1) for i, m in enumerate(kept)] + extra
    if not found:
        return ""
    return f'<div class="verdict-numbers"><p class="label">Key numbers</p><dl class="verdict-tiles">{"".join(found)}</dl></div>'


def article(spoken_number):
    """'an' before numbers read with a leading vowel sound: 8, 11, 18, 80 to 89, 800 and so on."""
    return "an" if re.match(r"8|1[18](\D|$)", spoken_number) else "a"


def time_limit_text(budget):
    """` of a 3 h limit` from `budget.max_seconds`, or empty when the limit is unknown."""
    limit = budget.get("max_seconds")
    if limit is None:
        return ""
    return f" of {article(format_duration(limit))} {format_duration(limit)} limit"


def time_text(run, budget):
    elapsed, limit_text = run.get("elapsed_seconds"), time_limit_text(budget)
    if elapsed is None:
        return f'Wall-clock time {display(None)}{limit_text}'
    return f"{format_duration(elapsed)} wall clock{limit_text} (includes setup and grading)"


def run_line(data):
    """Run progress in one line; stage, budget and plan sit behind the disclosure."""
    run, budget = data["run"], data["budget"]
    status = run["status"]
    done = sum(v["completed"] for v in data["variants"])
    planned = sum(v["planned"] for v in data["variants"])
    across = "" if is_one_arm(data) else f" across {len(data['variants'])} versions"
    alert = ALERTS.get(status)
    alert_html = f'<span class="run-alert-text">{esc(alert)}</span>' if alert else ""
    return (f'<details class="run-line run-{esc(status)}{" run-alert" if alert else ""}">'
            f'<summary>{alert_html}{pill(status)}'
            f'<span>{done} of {planned} trials completed{across}</span>'
            f'<span class="run-sep" aria-hidden="true">·</span><span>{time_text(run, budget)}</span>'
            '<span class="run-more">Run details</span></summary>'
            f'<div class="run-detail"><dl><dt>Stage</dt><dd>{esc(run["phase"])}</dd>'
            f'<dt>Budget</dt><dd>{esc(budget["status"])}</dd>'
            f'<dt>Model call limit</dt><dd class="numeric">{display(budget.get("max_calls"))}</dd>'
            f'<dt>Plan</dt><dd>{esc(budget["note"])}</dd></dl></div></details>')


def question_block(data):
    """The decision the run informs, large and light, with the card's label before it. `questions`, when
    supplied, replaces `decision`: one question per line, so a decision made of several questions reads as a
    list."""
    questions = data.get("questions")
    if not questions:
        return (f'<div class="verdict-question"><p class="label">Question</p>'
                f'<p class="question-text">{prose(data, data["decision"])}</p></div>')
    label = "Question" if len(questions) == 1 else "Questions"
    items = "".join(f'<li class="question-text">{prose(data, q)}</li>' for q in questions)
    # Several questions are numbered, so the answers can say which question each one answers.
    tag = "ul" if len(questions) == 1 else "ol"
    return (f'<div class="verdict-question"><p class="label">{label}</p>'
            f'<{tag} class="question-list">{items}</{tag}></div>')


def summary_section(data):
    """The Summary card, read top-down and ending with the action: run alert (only for a run that is not complete),
    Eval scope, questions, answers, What we learned, Next."""
    line = "" if data["run"]["status"] == "complete" else run_line(data)
    return ('<section id="summary" aria-labelledby="summary-title">'
            f'{heading("Summary", ident="summary-title")}<div class="verdict">'
            + line + about_block(data) + question_block(data) + answer_box(data) + learned_row(data) + next_row(data)
            + '</div></section>')


def results_card(data):
    """The first card of Results: Key numbers, Glossary, Test case outcomes and Failures, each only when it has
    content. It reuses the Summary card's frame and rows, so the two cards read alike."""
    found = tiles(data) + terms(data) + outcome_strip(data) + failures_row(data)
    return f'<div class="verdict results-card">{found}</div>' if found else ""


def variant_card(data, variant):
    role = "Baseline" if variant["id"] == data["baseline_id"] else "Candidate"
    done, planned = variant["completed"], variant["planned"]
    state = "" if variant["status"] == "complete" else " " + pill(variant["status"])
    bar = ""
    if done < planned:
        bar = f'<div class="bar" aria-hidden="true"><span style="width:{100 * done / planned:.2f}%"></span></div>'
    return (f'<article class="panel"><h3>{esc(arm_label(data, variant))} <span class="role">{role}</span></h3>'
            f'<p class="revision">{revision(variant)}</p>'
            f'<p class="hint">Runtime: {esc(variant.get("runtime") or "Unknown")}</p>'
            f'{list_html(variant["changes"], "changes")}'
            f'<p class="progress-label">{done} of {planned} trials completed{state}</p>{bar}</article>')


def dataset_panel(data):
    dataset = data["dataset"]
    return (f'<div class="panel"><h3>{cases_text(len(dataset["cases"]))} · {esc(dataset["name"])}</h3>'
            f'<p class="small">{esc(dataset["provenance"])}</p>'
            f'<p class="hint">Dataset version: {esc(dataset["version"])}</p></div>')


def is_briefing(data):
    """A planned run: no trial has run, so the page is a briefing before execution."""
    return data["run"]["status"] == "planned"


def has_setup_section(data):
    """A comparison and a briefing show the setup section. A one-arm run that has started does not: the title and
    the Eval scope block say what ran, and the Test cases heading carries the rest."""
    return not is_one_arm(data) or is_briefing(data)


def setup_title(data):
    """'Versions compared' for a comparison; 'What will run' for a one-arm briefing."""
    return "What will run" if is_one_arm(data) else "Versions compared"


def guardrails_block(data):
    """The eval's rules as an open list. Only a briefing shows them here; a run that has started keeps them
    in the Results methods disclosure, so the page lists them once."""
    rules = data.get("guardrails") or []
    if not is_briefing(data) or not rules:
        return ""
    return f'<div class="panel setup-rules"><h3>Rules this eval follows</h3>{list_html(rules, "guardrails")}</div>'


def setup_section(data):
    """Each version and the dataset, each stated once; a briefing adds the rules. The purpose is in the
    summary's Eval scope block. Empty for a one-arm run that has started."""
    if not has_setup_section(data):
        return ""
    title, rules = setup_title(data), guardrails_block(data)
    if is_one_arm(data):
        variant = data["variants"][0]
        card = (f'<div class="panel"><h3>{esc(arm_label(data, variant))}</h3><p class="revision">{revision(variant)}</p>'
                f'<p class="hint">Runtime: {esc(variant.get("runtime") or "Unknown")}</p>'
                f'{list_html(variant["changes"], "changes")}</div>')
        return (f'<section id="setup">{heading(title)}'
                f'<div class="setup-grid">{card}{dataset_panel(data)}</div>{rules}</section>')
    cards = "".join(variant_card(data, v) for v in ordered_variants(data))
    return (f'<section id="setup">{heading(title)}'
            f'<div class="setup-grid"><div class="variant-grid">{cards}</div>{dataset_panel(data)}</div>{rules}</section>')
