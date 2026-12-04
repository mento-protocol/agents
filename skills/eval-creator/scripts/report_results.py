"""The Results section: quality and cost groups, grader agreement, run totals and, on a comparison, the methods
disclosure.

A one-arm run shows one card of labelled rows, built like the summary card. Each group is a row of tiles of the
same kind as the summary's Key numbers, at most four in a line: the name with its info tooltip, the value and a
sub-line. The metrics that the summary tiles already show are left out. A multi-arm run shows a comparison table
per group. One template, one switch.
"""
from report_comparison import comparison
from report_cost import cost_issue, delta_html, is_directed
from report_format import (BAND_CAPTION, DIRECTION_WORDS, band, band_html, check_note, counts_trials, coverage_text, display_label,
                           format_duration, informative_note, is_binary_rate, metric_group, metric_tip, partial_text,
                           per_trial_text, rate_value, row_step, scope_text, unit_label, value_html)
from report_html import (Tip, arm_label, display, esc, heading, is_one_arm, label_info, list_html, ordered_variants,
                         prose)
from report_summary import tile_metrics, time_limit_text, trials_text

GROUPS = (("quality", "Quality of the solutions"), ("cost", "Cost per trial"))
# A cost group that holds any metric other than a per-trial mean is not "per trial".
COST_TITLE = "Cost"
TOTALS_TITLE = "Totals for the whole run"
BEST_POSSIBLE_NOTE = ("Best possible is the ideal result for the full planned dataset and repetitions. "
                      "It comes from the checks that decide whether a trial passes, not from the measured "
                      "scores.")
COMPARISON_NOTE = ("Colours repeat each cell's label. They show measured differences from the baseline in each "
                   "metric's direction. They do not show statistical significance or an overall winner. Partial or "
                   "differently scoped results stay neutral. Unknown means no value was supplied.")
TOTALS_NOTE = ("Input includes cached input. Summed trial time adds up each trial's own time; when trials run in "
               "parallel, the summed trial time is more than the elapsed time of the run.")
DELTA_NOTE = ("Each candidate cell names its difference from the baseline. More time, more tokens or a higher "
              "list price in the trials counts as worse. Cached input and the setup and grading overhead stay "
              "neutral. A version that did not complete the same trials as the baseline shows no difference.")
RESOURCES = (("seconds", "Summed trial time"), ("input_tokens", "Input tokens"),
             ("cached_input_tokens", "Cached input (part of input)"), ("output_tokens", "Output tokens"))
# The price at API list prices shows only when a version supplies it; time and tokens always show.
PRICE = ("list_price_usd", "Cost at API list prices")
SCOPES = (("usage", "Trials"), ("overhead", "Setup and grading overhead"))
# The overhead row's own names on a one-arm page, so its tiles never borrow the trials' words.
OVERHEAD_NAMES = {"seconds": "Setup and grading time", "input_tokens": "Setup and grading input tokens",
                  "cached_input_tokens": "Setup and grading cached input",
                  "output_tokens": "Setup and grading output tokens",
                  "list_price_usd": "Setup and grading cost at API list prices"}
# What each run total is, in the info tooltip of its stat, per scope; the same words for every run. The first line
# says what the total adds up; a second line, when there is one, adds a note.
TOTAL_TIPS = {
    "usage": {
        "seconds": Tip("Each trial's own time added together."),
        "input_tokens": Tip("Tokens sent to the model, added over every trial.",
                            lines=("Cached input is part of this number.",)),
        "cached_input_tokens": Tip("The part of the input tokens read from the cache.",
                                   lines=("Input tokens already count the cached part.",)),
        "output_tokens": Tip("Tokens the model wrote, added over every trial."),
        "list_price_usd": Tip("What all trials would cost at API list prices.", "Lower is better."),
    },
    "overhead": {
        "seconds": Tip("Time spent on setup and grading, added over every trial."),
        "input_tokens": Tip("Tokens that setup and grading sent to a model, added over every trial.",
                            lines=("Cached input is part of this number.",)),
        "cached_input_tokens": Tip("The part of the setup and grading input tokens read from the cache."),
        "output_tokens": Tip("Tokens a model wrote during setup and grading, added over every trial."),
        "list_price_usd": Tip("What setup and grading would cost at API list prices."),
    },
}
PARALLEL_TIP = ("Trials ran in parallel, so the summed trial time is more than the elapsed time "
                "of the run.")
ELAPSED_LABEL = "Elapsed time"
ELAPSED_TIP = "Time on the clock from the start to the end of the run, including setup and grading."
LIMIT_TIP = "The run's time limit shows under the elapsed time."


def role(name, on=True):
    """An explicit ARIA role. A stack table keeps table semantics when phone CSS turns its rows into cards."""
    return f' role="{name}"' if on else ""


def cell(column_label, content, cls=""):
    """A body cell that stacks under its column label on a phone. The label reaches the page only through esc()."""
    class_attr = f' class="{cls}"' if cls else ""
    return f'<td{role("cell")}{class_attr} data-label="{esc(column_label)}">{content}</td>'


def column_heads(labels, on=True):
    return "".join(f'<th scope="col"{role("columnheader", on)}>{esc(label)}</th>' for label in labels)


def summary_row(variant, metric):
    return next((r for r in variant["summary"] if r["metric_id"] == metric["id"]), {})


def best_html(metric, tag, step=0):
    return value_html(metric["unit"], metric.get("best_possible"), tag, step)


REQUIRED_SHORT = "required checks only"


def stat_coverage(variant, metric, row):
    """How many trials a one-arm value covers. `graded` shows only when some planned trials have no grade, as in
    the summary tiles; a value whose denominator the runner defines keeps its own words."""
    if not counts_trials(metric) or row.get("denominator") is None:
        return coverage_text(metric, row)
    trials = trials_text(variant, metric, row)
    if is_binary_rate(metric) and row.get("numerator") is not None:
        return f'{display(row["numerator"])} of {trials}'
    return f"Sum over {trials}" if metric.get("unit") == "count" else trials


def stat_parts(data, metric):
    """The small words under a stat value: per trial, coverage, scope, and the required-check flag."""
    variant = data["variants"][0]
    row = summary_row(variant, metric)
    flag = REQUIRED_SHORT if check_note(metric) else ""
    return [part for part in (per_trial_text(metric), stat_coverage(variant, metric, row),
                              scope_text(data, metric), flag) if part]


def stat_label(label, tip, ident):
    """A stat's label with its info icon; no icon when there is nothing to say."""
    return f'<dt>{label_info(label, tip, ident)}</dt>'


def sub_line(words, bar=""):
    """A tile's sub-line: a rate's colour bar, then the small words. The words have an element of their own, so
    they move under the bar whole when the tile has no room for both on one line. Empty when there is neither."""
    text = f'<span class="tile-words">{words}</span>' if words else ""
    return f'<dd class="tile-sub">{bar}{text}</dd>' if bar or text else ""


def stat(data, metric, lifted=()):
    """One tile of a Results group, of the same kind as a summary tile: label with its info icon, rounded value,
    then a sub-line with the rate's colour bar and the small words the other stats do not share, then a note
    that names trials without a value. The tip keeps the clauses of the value's note that say more than the
    words under it, such as why trials were left out."""
    variant = data["variants"][0]
    row = summary_row(variant, metric)
    words = " · ".join(part for part in stat_parts(data, metric) if part not in lifted)
    partial = partial_text(variant, metric, row)
    note = f'<dd class="tile-note">{partial}</dd>' if partial else ""
    sid = "stat-" + metric["id"]
    return (f'<div class="tile stat" data-metric="{esc(metric["id"])}">'
            f'{stat_label(display_label(metric), metric_tip(metric, informative_note(row.get("note"), row)), sid)}'
            f'<dd class="tile-value">{value_html(metric["unit"], rate_value(metric, row))}</dd>'
            f'{sub_line(words, band_html(metric, rate_value(metric, row)))}{note}</div>')


def stat_grid(data, metrics):
    """The tiles of one group. Words that every stat shares, such as `mean per trial · 28 trials`, show once
    under the tiles instead of under each value."""
    parts = [stat_parts(data, m) for m in metrics]
    lifted = [p for p in parts[0] if all(p in others for others in parts[1:])] if len(metrics) > 1 else []
    caption = f'<p class="stat-caption">Each value: {" · ".join(lifted)}</p>' if lifted else ""
    return f'<dl class="stat-grid">{"".join(stat(data, m, lifted) for m in metrics)}</dl>{caption}'


def shared_notes(data, metric):
    """The coverage and the note that every version shares, else None for each.

    A comparison row shows them in its definition, once, and keeps only a coverage or a note that differs in
    its cells.
    """
    rows = [summary_row(v, metric) for v in ordered_variants(data)]
    return shared([coverage_text(metric, r) for r in rows]), shared([r.get("note") for r in rows])


def definition(data, metric):
    parts = [unit_label(metric["unit"]), DIRECTION_WORDS[metric["direction"]]]
    if metric.get("best_possible") is not None:
        parts.append(f'best possible {best_html(metric, "span")}: {esc(metric["best_possible_note"])}')
    scope = scope_text(data, metric)
    if scope:
        parts.append(f"applies to {scope}")
    coverage, note = shared_notes(data, metric)
    coverage_html = f'<dd class="metric-note">Each version: {coverage}</dd>' if coverage is not None else ""
    note_html = f'<dd class="metric-note">{esc(note)}</dd>' if note is not None else ""
    return (f'<div><dt>{esc(display_label(metric))}</dt><dd>{esc(metric["definition"])}</dd>'
            f'<dd class="metric-note">{" · ".join(parts)}</dd>{coverage_html}{note_html}</div>')


def definitions(data, metrics, best_column):
    """A comparison's definitions, units, targets, scope and shared coverage, one step down from the numbers."""
    lead = f"<p>{BEST_POSSIBLE_NOTE}</p>" if best_column else ""
    entries = "".join(definition(data, m) for m in metrics)
    return (f'<details class="metric-definitions"><summary>What these numbers mean</summary>'
            f'{lead}<dl>{entries}</dl></details>')


def shared(values):
    """The one value every arm shares, else None."""
    return values[0] if values and values[0] is not None and all(v == values[0] for v in values) else None


def comparison_row(data, metric, best_column):
    """One metric row: name and direction in the header, one value per version.

    A note or coverage that every version shares sits in the What these numbers mean disclosure. A cell keeps
    only the coverage or note that differs between versions, in one short line.
    """
    variants = ordered_variants(data)
    rows = [summary_row(v, metric) for v in variants]
    values = [rate_value(metric, r) for r in rows]
    step = row_step(metric["unit"], values + [metric.get("best_possible")])
    direction = DIRECTION_WORDS[metric["direction"]]
    scope = scope_text(data, metric)
    note = direction[:1].upper() + direction[1:] + (f" · applies to {scope}" if scope else "")
    note += f'<span class="check-note"> · {check_note(metric)}</span>' if check_note(metric) else ""
    if best_column and metric.get("best_possible") is not None:
        # Shown on a phone only, where the Best possible cell is hidden; desktop keeps the column.
        note += f'<span class="row-best"> · Best {best_html(metric, "span", step)}</span>'
    notes = [row.get("note") for row in rows]
    coverages = [coverage_text(metric, row) for row in rows]
    common_note, common_coverage = shared(notes), shared(coverages)
    best = cell("Best possible", best_html(metric, "strong", step), "best-possible") if best_column else ""
    cells = []
    for variant, row, value, coverage in zip(variants, rows, values, coverages):
        state, label = comparison(data, variant, metric)
        partial = partial_text(variant, metric, row)
        extra = (f'<div class="metric-note">{esc(row["note"])}</div>'
                 if common_note is None and row.get("note") is not None else "")
        own_coverage = "" if common_coverage is not None else f'<div class="metric-note">{coverage}</div>'
        cells.append(cell(arm_label(data, variant), f'{value_html(metric["unit"], value, "strong", step)}'
                          f'<div class="comparison-label">{esc(label)}</div>{own_coverage}'
                          + (f'<div class="metric-note">{partial}</div>' if partial else "") + extra,
                          f"comparison-{esc(state)}"))
    return (f'<tr role="row"><th scope="row" role="rowheader"><strong>{esc(display_label(metric))}</strong>'
            f'<div class="metric-note">{note}</div></th>{best}{"".join(cells)}</tr>')


def comparison_table(data, metrics, title):
    best_column = any(m.get("best_possible") is not None for m in metrics)
    variants = ordered_variants(data)
    heads = column_heads(arm_label(data, v) for v in variants)
    best_head = ('<th scope="col" role="columnheader" class="best-possible">Best possible</th>'
                 if best_column else "")
    rows = "".join(comparison_row(data, m, best_column) for m in metrics)
    classes = ("comparison-table metrics stack-table" + (" has-best" if best_column else "")
               + (" pair" if len(variants) == 2 else ""))
    return (f'<div class="table-wrap"><table class="{classes}" role="table" style="--variant-count:{len(variants)}">'
            f'<caption>{title} for each version</caption>'
            f'<thead role="rowgroup"><tr role="row"><th scope="col" role="columnheader">Metric</th>{best_head}{heads}'
            f'</tr></thead><tbody role="rowgroup">{rows}</tbody></table></div>{definitions(data, metrics, best_column)}')


def group_title(metrics, ident, title):
    """`Cost per trial` only when every cost metric is a per-trial mean; else `Cost`."""
    if ident == "cost" and not all(per_trial_text(m) for m in metrics):
        return COST_TITLE
    return title


def group_label(data, title):
    """A group's heading: the card's uppercase label on a one-arm page, a plain heading above a comparison's
    table."""
    return f'<h3 class="label">{title}</h3>' if is_one_arm(data) else f"<h3>{title}</h3>"


def band_caption(data, metrics):
    """One line under the tiles of a one-arm group that says what the colour of the bars means; only when a stat
    in the group has a bar."""
    variant = data["variants"][0]
    if not any(band(m, rate_value(m, summary_row(variant, m))) for m in metrics):
        return ""
    return f'<p class="band-caption">{BAND_CAPTION}</p>'


def group_block(data, metrics, ident, title):
    if not metrics:
        return ""
    title = group_title(metrics, ident, title)
    if is_one_arm(data):
        return (f'<div class="results-group" id="{ident}">{group_label(data, title)}'
                f'{stat_grid(data, metrics)}{band_caption(data, metrics)}</div>')
    return (f'<div class="results-group" id="{ident}"><div class="group-heading"><h3>{title}</h3>'
            '<p class="hint">Each cell names its difference from the baseline.</p></div>'
            f'{comparison_table(data, metrics, title)}</div>')


GRADER_COLUMNS = ("Raw agreement", "Majority-class floor", "Kappa", "Agreement on positives / negatives",
                  "Items", "Reference labels")


def grader_row(r):
    def rate(value):
        return display(None if value is None else value * 100, "%", 2)
    note = f'<div class="metric-note">{esc(r["note"])}</div>' if r.get("note") is not None else ""
    positive = (f'<div class="metric-note">Positive label: {esc(r["positive_label"])}</div>'
                if r.get("positive_label") is not None else "")
    raw, floor, kappa, split, items, reference = GRADER_COLUMNS
    return (f'<tr role="row"><th scope="row" role="rowheader"><strong>{esc(r["grader"])}</strong>{note}</th>'
            + cell(raw, rate(r["raw_agreement"]), "numeric") + cell(floor, rate(r["majority_floor"]), "numeric")
            + cell(kappa, display(r.get("kappa"), places=3), "numeric")
            + cell(split, f'<span class="numeric">{rate(r.get("positive_agreement"))} / '
                          f'{rate(r.get("negative_agreement"))}</span>{positive}')
            + cell(items, display(r["n"]), "numeric") + cell(reference, esc(r["reference"])) + "</tr>")


def grader_validation(data):
    """One row per validated grader, raw agreement beside the majority-class floor; nothing is computed here."""
    rows = data.get("grader_validation")
    if not rows:
        return ""
    return f'''<div class="results-group" id="grader-agreement">{group_label(data, "Grader agreement")}
<div class="table-wrap"><table class="grader-validation stack-table" role="table"><caption>Grader agreement with reference labels</caption>
<thead role="rowgroup"><tr role="row">{column_heads(("Grader",) + GRADER_COLUMNS)}</tr></thead>
<tbody role="rowgroup">{"".join(grader_row(r) for r in rows)}</tbody></table></div>
<details class="metric-definitions"><summary>How to read this table</summary><p>The majority-class floor is the agreement
of always choosing the more common reference label. Raw agreement at or below it shows no skill beyond that rule. Kappa
corrects agreement for chance. Positive and negative agreement are the specific agreement on each label. The author
supplies every number; this viewer computes none and sets no pass bar.</p></details></div>'''


def resource_unit(key):
    """The unit a run total formats in: time, dollars or tokens."""
    return {"seconds": "seconds", PRICE[0]: "usd"}.get(key, "tokens")


def total_cell(label, value, key, step, stack, delta=""):
    """One version's total; a candidate cell in a comparison adds its difference from the baseline."""
    return (f'<td{role("cell", stack)} class="numeric" data-label="{esc(label)}">'
            f'{value_html(resource_unit(key), value, "span", step)}{delta}</td>')


def resources(variants, scope):
    """The totals a scope shows: time and tokens always, and the list price when any version supplies it."""
    priced = any((v.get(scope) or {}).get(PRICE[0]) is not None for v in variants)
    return RESOURCES + ((PRICE,) if priced else ())


def has_values(variant, scope):
    values = variant.get(scope) or {}
    return any(values.get(key) is not None for key, _ in RESOURCES + (PRICE,))


def total_tip(data, scope, key):
    """A total's constant tip. Summed trial time names parallel trials only when it is more than the elapsed
    time the page shows, so the tip never contradicts the two numbers."""
    tip = TOTAL_TIPS[scope][key]
    summed, elapsed = (data["variants"][0].get(scope) or {}).get(key), run_elapsed(data)
    if scope == "usage" and key == "seconds" and None not in (summed, elapsed) and summed > elapsed:
        return tip._replace(lines=tip.lines + (PARALLEL_TIP,))
    return tip


def scope_totals(data, scope, label, captioned, lead=""):
    """One version's totals for one scope as a row of tiles, or one line when the scope has no values. Each total
    carries a constant info tooltip that says what it adds up. `lead` is a tile that opens the row."""
    variant = data["variants"][0]
    if not has_values(variant, scope):
        return f'<p class="totals-missing" data-scope="{scope}">{label}: not recorded.</p>'
    values = variant[scope]
    names = [(key, OVERHEAD_NAMES[key] if scope == "overhead" else name)
             for key, name in resources([variant], scope)]
    stats = "".join(
        f'<div class="tile stat" data-scope="{scope}" data-resource="{key}">'
        f'{stat_label(name, total_tip(data, scope, key), f"total-{scope}-{key}")}'
        f'<dd class="tile-value">{value_html(resource_unit(key), values.get(key))}</dd></div>'
        for key, name in names)
    caption = f'<p class="stat-caption">{label}</p>' if captioned else ""
    return f'{caption}<dl class="stat-grid totals-grid">{lead}{stats}</dl>'


def run_elapsed(data):
    """The elapsed time of a complete run, else None: a run that is not complete shows it in its run line."""
    run = data["run"]
    return run.get("elapsed_seconds") if run["status"] == "complete" else None


def elapsed_stat(data):
    """A complete run's elapsed time; the time limit, when known, stays beside it as `of a 3 h limit`."""
    seconds = run_elapsed(data)
    if seconds is None:
        return ""
    limit = time_limit_text(data["budget"]).strip()
    tip = Tip(ELAPSED_TIP, lines=(LIMIT_TIP,) if limit else ())
    return (f'<div class="tile stat" data-resource="elapsed">{stat_label(ELAPSED_LABEL, tip, "total-elapsed")}'
            f'<dd class="tile-value">{value_html("seconds", seconds)}</dd>{sub_line(esc(limit))}</div>')


def one_arm_totals(data):
    """A one-arm run: the totals as a row of tiles, with no table, no version column and no note under it.

    A complete run's elapsed time opens the trials' row. When both scopes have values, each row has
    a caption and the elapsed time, which spans both, gets a row of its own. A scope with no values is one line,
    such as `Setup and grading overhead: not recorded.`
    """
    variant = data["variants"][0]
    captioned = all(has_values(variant, scope) for scope, _ in SCOPES)
    elapsed = elapsed_stat(data)
    alone = elapsed and (captioned or not has_values(variant, "usage"))
    lead = f'<dl class="stat-grid totals-grid totals-elapsed">{elapsed}</dl>' if alone else ""
    scopes = "".join(scope_totals(data, scope, label, captioned, "" if alone or scope != "usage" else elapsed)
                     for scope, label in SCOPES)
    return f'<div class="results-group" id="usage">{group_label(data, TOTALS_TITLE)}{lead}{scopes}</div>'


def run_totals(data):
    """Time and tokens over all trials, one column per version. A scope with no values says so once.

    A one-arm run shows a row of tiles instead; only a comparison needs the table.
    """
    if is_one_arm(data):
        return one_arm_totals(data)
    variants = ordered_variants(data)
    stack = len(variants) > 1
    span = len(variants) + 1
    row, rows = role("row", stack), []
    issues = [None] + [cost_issue(data, v) for v in variants[1:]]
    for scope, label in SCOPES:
        rows.append(f'<tr class="scope-row"{row}><th colspan="{span}" scope="rowgroup"{role("rowheader", stack)}>'
                    f'{label}</th></tr>')
        if not any(has_values(v, scope) for v in variants):
            rows.append(f'<tr data-scope="{scope}"{row}><td colspan="{span}"{role("cell", stack)} class="unknown">'
                        'Not recorded.</td></tr>')
            continue
        for key, name in resources(variants, scope):
            values = [(v.get(scope) or {}).get(key) for v in variants]
            step = row_step(resource_unit(key), values)
            deltas = [""] + [delta_html(values[0], value, is_directed(scope, key), issue=issue)
                             for value, issue in zip(values[1:], issues[1:])]
            cells = "".join(total_cell(arm_label(data, v), value, key, step, stack, delta)
                            for v, value, delta in zip(variants, values, deltas))
            rows.append(f'<tr data-scope="{scope}" data-resource="{key}"{row}>'
                        f'<th scope="row"{role("rowheader", stack)}>{name}</th>{cells}</tr>')
    classes = ("totals-table stack-table" + (" pair" if len(variants) == 2 else "")) if stack else "totals-table"
    group = role("rowgroup", stack)
    elapsed = run_elapsed(data)
    clock = (f"{ELAPSED_LABEL} of the whole run: {format_duration(elapsed)}{time_limit_text(data['budget'])}, "
             "including setup and grading. "
             if elapsed is not None else "")
    note = clock + TOTALS_NOTE + (" " + DELTA_NOTE if stack else "")
    return (f'<div class="results-group" id="usage"><h3>{TOTALS_TITLE}</h3><div class="totals-body">'
            f'<div class="table-wrap"><table class="{classes}"{role("table", stack)} style="--variant-count:{len(variants)}">'
            f'<caption>Totals over all trials</caption><thead{group}><tr{row}>'
            f'{column_heads(["Resource"] + [arm_label(data, v) for v in variants], stack)}</tr></thead>'
            f'<tbody{group}>{"".join(rows)}</tbody></table></div><p class="note">{note}</p></div></div>')


def methods(data):
    """How the numbers were counted, on a comparison: the author's note, the comparison caveat and the eval's
    rules, once each. A one-arm page has no such disclosure and no results note: each of its stats carries its
    counting rule in a tooltip.

    A planned run shows the rules openly in the setup section, so they are left out here.
    """
    if is_one_arm(data):
        return ""
    rules = [] if data["run"]["status"] == "planned" else data.get("guardrails") or []
    count = f' · {len(rules)} rule{"" if len(rules) == 1 else "s"}' if rules else ""
    note = f'<p>{prose(data, data["results_note"])}</p>' if "results_note" in data else ""
    caveat = f"<p>{COMPARISON_NOTE}</p>"
    listed = f'<h4>Rules this eval follows</h4>{list_html(rules, "guardrails")}' if rules else ""
    return (f'<details class="methods" id="methods"><summary>How these results were measured{count}</summary>'
            f'<div class="methods-body">{note}{caveat}<p>Parallel trial times cannot be added to get elapsed time.</p>'
            f'{listed}</div></details>')


def results_section(data):
    # A one-arm page does not repeat a number that a summary tile already shows. A comparison table needs every
    # metric, so it keeps them all.
    shown = tile_metrics(data) if is_one_arm(data) else []
    groups = {ident: [m for m in data["metrics"] if metric_group(m) == ident and m not in shown]
              for ident, _ in GROUPS}
    quality, cost = (group_block(data, groups[ident], ident, title) for ident, title in GROUPS)
    groups_html = f"{quality}{grader_validation(data)}{cost}{run_totals(data)}"
    if is_one_arm(data):
        # One card of labelled rows, as in the summary and What we learned.
        groups_html = f'<div class="results-card">{groups_html}</div>'
    return f'<section id="scores">{heading("Results")}{groups_html}{methods(data)}</section>'
