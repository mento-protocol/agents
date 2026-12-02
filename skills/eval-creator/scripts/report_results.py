"""The Results section: quality and cost groups, grader agreement, run totals and the methods disclosure.

A one-arm run shows each group as a stat grid; a multi-arm run shows a comparison table. One template, one switch.
"""
from report_comparison import comparison
from report_cost import cost_issue, delta_html, is_directed
from report_format import (DIRECTION_WORDS, check_note, coverage_text, display_label, metric_group, partial_text,
                           per_trial_text, rate_value, row_step, scope_text, unit_label, value_html)
from report_html import arm_label, display, esc, heading, is_one_arm, list_html, ordered_variants

GROUPS = (("quality", "Quality"), ("cost", "Cost"))
BEST_POSSIBLE_NOTE = ("Best possible is the ideal result for the full planned dataset and repetitions. "
                      "It comes from the grading criteria, not from the measured scores.")
COMPARISON_NOTE = ("Colours repeat each cell's label. They show measured differences from the baseline in each "
                   "metric's direction. They do not show statistical significance or an overall winner. Partial or "
                   "differently scoped results stay neutral. Unknown means no value was supplied.")
TOTALS_NOTE = ("Input includes cached input. Summed trial time adds up each trial's own time. The run line shows "
               "wall-clock time from the start to the end of the whole run. That time also counts setup, grading "
               "and waits, and parallel trials shorten it. So the two times differ.")
DELTA_NOTE = ("Each candidate cell names its difference from the baseline. More time or more tokens in the "
              "evaluated workflow counts as worse. Cached input and eval setup stay neutral. A version that did "
              "not complete the same trials as the baseline shows no difference.")
RESOURCES = (("seconds", "Summed trial time"), ("input_tokens", "Input tokens"),
             ("cached_input_tokens", "Cached input (part of input)"), ("output_tokens", "Output tokens"))
SCOPES = (("usage", "Evaluated workflow"), ("overhead", "Eval setup and grading"))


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


def stat_parts(data, metric):
    """The small words under a stat value: per trial, coverage, scope, target, and the required-check flag."""
    row = summary_row(data["variants"][0], metric)
    target = (f'best {best_html(metric, "span")}' if metric.get("best_possible") is not None
              else DIRECTION_WORDS[metric["direction"]])
    flag = REQUIRED_SHORT if check_note(metric) else ""
    return [part for part in (per_trial_text(metric), coverage_text(metric, row), scope_text(data, metric),
                              target, flag) if part]


def stat(data, metric, lifted=()):
    """One cell of the stat grid: label, rounded value, then the small words the other stats do not share.

    The full required-check note sits in What these numbers mean, so a long note does not stretch the row.
    """
    variant = data["variants"][0]
    row = summary_row(variant, metric)
    meta = " · ".join(part for part in stat_parts(data, metric) if part not in lifted)
    partial = partial_text(variant, metric, row)
    meta += (f"<br>{partial}" if meta else partial) if partial else ""
    return (f'<div class="stat" data-metric="{esc(metric["id"])}"><dt>{esc(display_label(metric))}</dt>'
            f'<dd class="stat-value">{value_html(metric["unit"], rate_value(metric, row))}</dd>'
            f'<dd class="stat-meta">{meta}</dd></div>')


def stat_grid(data, metrics):
    """The stats of one group. Words that every stat shares, such as `mean per trial · 28 trials`, show once
    above the grid instead of under each value."""
    parts = [stat_parts(data, m) for m in metrics]
    lifted = [p for p in parts[0] if all(p in others for others in parts[1:])] if len(metrics) > 1 else []
    caption = f'<p class="stat-caption">Each value: {" · ".join(lifted)}</p>' if lifted else ""
    return f'{caption}<dl class="stat-grid">{"".join(stat(data, m, lifted) for m in metrics)}</dl>'


def shared_notes(data, metric):
    """The coverage and the note that every version shares, else None for each.

    A comparison row shows them here, once, and keeps only a coverage or a note that differs in its cells.
    A one-arm stat shows its own coverage, so only its note comes here.
    """
    rows = [summary_row(v, metric) for v in ordered_variants(data)]
    coverage = None if is_one_arm(data) else shared([coverage_text(metric, r) for r in rows])
    return coverage, shared([r.get("note") for r in rows])


def definition(data, metric):
    parts = [unit_label(metric["unit"]), DIRECTION_WORDS[metric["direction"]]]
    if metric.get("best_possible") is not None:
        parts.append(f'best possible {best_html(metric, "span")}: {esc(metric["best_possible_note"])}')
    scope = scope_text(data, metric)
    if scope:
        parts.append(f"applies to {scope}")
    coverage, note = shared_notes(data, metric)
    coverage_html = f'<dd class="metric-note">Each version: {coverage}</dd>' if coverage is not None else ""
    if is_one_arm(data) and check_note(metric):
        # A comparison row names the note in its header; a one-arm stat keeps only "required checks only".
        coverage_html += f'<dd class="metric-note check-note">{check_note(metric)}</dd>'

    note_html = f'<dd class="metric-note">{esc(note)}</dd>' if note is not None else ""
    return (f'<div><dt>{esc(display_label(metric))}</dt><dd>{esc(metric["definition"])}</dd>'
            f'<dd class="metric-note">{" · ".join(parts)}</dd>{coverage_html}{note_html}</div>')


def definitions(data, metrics, best_column=False):
    """Definitions, units, targets, scope and shared coverage, one step down from the numbers."""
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
            f'<caption>{title} metrics for each version</caption>'
            f'<thead role="rowgroup"><tr role="row"><th scope="col" role="columnheader">Metric</th>{best_head}{heads}'
            f'</tr></thead><tbody role="rowgroup">{rows}</tbody></table></div>{definitions(data, metrics, best_column)}')


def group_block(data, metrics, ident, title):
    if not metrics:
        return ""
    if is_one_arm(data):
        return (f'<div class="results-group" id="{ident}"><h3>{title}</h3>'
                f'{stat_grid(data, metrics)}{definitions(data, metrics)}</div>')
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
    return f'''<div class="results-group" id="grader-agreement"><h3>Grader agreement</h3>
<div class="table-wrap"><table class="grader-validation stack-table" role="table"><caption>Grader agreement with reference labels</caption>
<thead role="rowgroup"><tr role="row">{column_heads(("Grader",) + GRADER_COLUMNS)}</tr></thead>
<tbody role="rowgroup">{"".join(grader_row(r) for r in rows)}</tbody></table></div>
<details class="metric-definitions"><summary>How to read this table</summary><p>The majority-class floor is the agreement
of always choosing the more common reference label. Raw agreement at or below it shows no skill beyond that rule. Kappa
corrects agreement for chance. Positive and negative agreement are the specific agreement on each label. The author
supplies every number; this viewer computes none and sets no pass bar.</p></details></div>'''


def total_cell(label, value, key, step, stack, delta=""):
    """One version's total; a candidate cell in a comparison adds its difference from the baseline."""
    unit = "seconds" if key == "seconds" else "tokens"
    return (f'<td{role("cell", stack)} class="numeric" data-label="{esc(label)}">'
            f'{value_html(unit, value, "span", step)}{delta}</td>')


def scope_totals(data, scope, label):
    """One version's totals for one scope as a stat row, or one line when the scope has no values."""
    values = data["variants"][0].get(scope) or {}
    if all(values.get(key) is None for key, _ in RESOURCES):
        return f'<p class="totals-missing" data-scope="{scope}">{label}: not recorded.</p>'
    stats = "".join(
        f'<div class="stat" data-scope="{scope}" data-resource="{key}"><dt>{name}</dt>'
        f'<dd class="stat-value">{value_html("seconds" if key == "seconds" else "tokens", values.get(key))}</dd></div>'
        for key, name in RESOURCES)
    return f'<p class="stat-caption">{label}, over all trials</p><dl class="stat-grid totals-grid">{stats}</dl>'


def one_arm_totals(data):
    """A one-arm run: the four totals as a stat row, no table and no version column.

    A scope with no values is one line, such as `Eval setup and grading: not recorded.`
    """
    scopes = "".join(scope_totals(data, scope, label) for scope, label in SCOPES)
    return (f'<div class="results-group" id="usage"><h3>Run totals</h3>{scopes}'
            f'<p class="note">{TOTALS_NOTE}</p></div>')


def run_totals(data):
    """Time and tokens over all trials, one column per version. A scope with no values says so once.

    A one-arm run shows a stat row instead; only a comparison needs the table.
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
        if all((v.get(scope) or {}).get(key) is None for v in variants for key, _ in RESOURCES):
            rows.append(f'<tr data-scope="{scope}"{row}><td colspan="{span}"{role("cell", stack)} class="unknown">'
                        'Not recorded.</td></tr>')
            continue
        for key, name in RESOURCES:
            unit = "seconds" if key == "seconds" else "tokens"
            values = [(v.get(scope) or {}).get(key) for v in variants]
            step = row_step(unit, values)
            deltas = [""] + [delta_html(values[0], value, is_directed(scope, key), issue=issue)
                             for value, issue in zip(values[1:], issues[1:])]
            cells = "".join(total_cell(arm_label(data, v), value, key, step, stack, delta)
                            for v, value, delta in zip(variants, values, deltas))
            rows.append(f'<tr data-scope="{scope}" data-resource="{key}"{row}>'
                        f'<th scope="row"{role("rowheader", stack)}>{name}</th>{cells}</tr>')
    classes = ("totals-table stack-table" + (" pair" if len(variants) == 2 else "")) if stack else "totals-table"
    group = role("rowgroup", stack)
    note = TOTALS_NOTE + (" " + DELTA_NOTE if stack else "")
    return (f'<div class="results-group" id="usage"><h3>Run totals</h3><div class="totals-body">'
            f'<div class="table-wrap"><table class="{classes}"{role("table", stack)} style="--variant-count:{len(variants)}">'
            f'<caption>Totals over all trials</caption><thead{group}><tr{row}>'
            f'{column_heads(["Resource"] + [arm_label(data, v) for v in variants], stack)}</tr></thead>'
            f'<tbody{group}>{"".join(rows)}</tbody></table></div><p class="note">{note}</p></div></div>')


def methods(data):
    """How the numbers were counted: the author's note, the comparison caveat and the eval's rules, once each.

    A planned run shows the rules openly in the setup section, so they are left out here.
    """
    rules = [] if data["run"]["status"] == "planned" else data.get("guardrails") or []
    count = f' · {len(rules)} rule{"" if len(rules) == 1 else "s"}' if rules else ""
    note = f'<p>{esc(data["results_note"])}</p>' if "results_note" in data else ""
    caveat = "" if is_one_arm(data) else f"<p>{COMPARISON_NOTE}</p>"
    listed = f'<h4>Rules this eval follows</h4>{list_html(rules, "guardrails")}' if rules else ""
    return (f'<details class="methods" id="methods"><summary>How these results were measured{count}</summary>'
            f'<div class="methods-body">{note}{caveat}<p>Parallel trial times cannot be added to get elapsed time.</p>'
            f'{listed}</div></details>')


def results_section(data):
    groups = {ident: [m for m in data["metrics"] if metric_group(m) == ident] for ident, _ in GROUPS}
    quality, cost = (group_block(data, groups[ident], ident, title) for ident, title in GROUPS)
    return (f'<section id="scores">{heading("Results")}{quality}{grader_validation(data)}{cost}'
            f'{run_totals(data)}{methods(data)}</section>')
