"""Cost against the baseline: time and token differences in words, for the run totals and the summary tile.

A difference needs two known values. When either value is unknown, the page says so and computes nothing.
A difference also needs comparable trials: both versions complete, every trial completed, and the same case and
trial keys (the rule comparison() uses for metrics). Otherwise the cell says "Not comparable" and why, with no
number and no Better or Worse.
More time, more tokens and a higher list price count as worse for the trials. Cached input is part of
input, and eval setup and grading are not the version's own cost, so their differences stay neutral. The
arrows are constant SVG; no data reaches them.
"""
from decimal import localcontext

from report_cases import GLYPHS
from report_comparison import trial_set_issue
from report_format import fixed, huge_text, row_step, to_decimal, value_html
from report_html import Tip, arm_label, esc, label_info, ordered_variants

ARROWS = {True: GLYPHS["fixed"], False: GLYPHS["regressed"]}
DIRECTED = {("usage", "seconds"), ("usage", "input_tokens"), ("usage", "output_tokens"),
            ("usage", "list_price_usd")}
TILE_RESOURCES = (("seconds", ""), ("input_tokens", " input tokens"))
TILE_NOTE = ("Each value adds up all trials of one version. Each difference is against the baseline; "
             "more counts as worse.")
TILE_LABEL = "Time and input tokens"
# Generated tiles name their tips with `gen-`, metric tiles with `tile-`, so a metric called `cost` never
# shares an ID with this tile.
GENERATED_TIP_ID = "gen-cost"
TILE_TIP = Tip("Each version's trial times and input tokens, added over all its trials.",
               lines=("Setup and grading are not counted.",))


def unit(key):
    return "seconds" if key == "seconds" else "tokens"


def arrow(up):
    return ('<svg class="glyph" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true" '
            f'focusable="false">{ARROWS[up]}</svg>')


def percent_text(base, value):
    """The size of a change as a whole percent of the baseline.

    `under 1%` when it rounds to zero, and `over 99%` for a decrease that rounds to 100% but leaves a value.
    """
    before, after = to_decimal(base), to_decimal(value)
    with localcontext() as context:
        context.prec = 28
        share = abs(after - before) * 100 / before
    huge = huge_text("percent", share)
    if huge:
        return huge
    text = fixed(share, 0)
    if text == "100" and 0 != after < before:
        return "over 99%"
    return "under 1%" if text == "0" else f"{text}%"


def change(base, value, directed=True):
    """(state, more, words) for a known value against a known baseline value, else None.

    `more` is True, False or None (no change). A zero baseline gives no percent, only the direction.
    """
    if base is None or value is None:
        return None
    if value == base:
        return "same", None, "same as baseline"
    more = value > base
    amount = "" if base == 0 else percent_text(base, value) + " "
    state = ("worse" if more else "better") if directed else "context"
    return state, more, f'{amount}{"more" if more else "less"}'


def delta_html(base, value, directed=True, suffix=" than baseline", issue=None):
    """A difference in words with an arrow, led by Worse or Better when the direction counts.

    Empty for an unknown value, which already reads Unknown. `issue` names why the trials are not comparable;
    then the cell shows that reason and no difference.
    """
    if value is None:
        return ""
    if issue:
        return f'<span class="delta delta-context delta-issue">Not comparable: {esc(issue[:1].lower() + issue[1:])}</span>'
    found = change(base, value, directed)
    if found is None:
        return '<span class="delta delta-unknown">Difference unknown</span>'
    state, more, words = found
    if more is None:
        return f'<span class="delta delta-same">{words[:1].upper()}{words[1:]}</span>'
    verdict = {"worse": "Worse · ", "better": "Better · "}.get(state, "")
    return f'<span class="delta delta-{state}">{arrow(more)}{verdict}{words}{suffix}</span>'


def is_directed(scope, key):
    return (scope, key) in DIRECTED


def cost_issue(data, variant):
    """Why a version's totals cannot be compared with the baseline's, else None."""
    baseline = next(v for v in data["variants"] if v["id"] == data["baseline_id"])
    return trial_set_issue(baseline, variant)


def usage_values(variants, key, scope="usage"):
    return [(v.get(scope) or {}).get(key) for v in variants]


def cost_tile(data):
    """Summed trial time and input tokens per version, with each candidate's difference from the baseline.

    Only for a comparison whose headline numbers hold no time or token metric, after at least one trial
    finished, and when some value is known.
    """
    variants = ordered_variants(data)
    if len(variants) < 2 or not any(v["completed"] for v in variants):
        return ""
    values = {key: usage_values(variants, key) for key, _ in TILE_RESOURCES}
    if all(v is None for found in values.values() for v in found):
        return ""
    steps = {key: row_step(unit(key), found) for key, found in values.items()}
    items = []
    for index, variant in enumerate(variants):
        parts = []
        issue = None if index == 0 else cost_issue(data, variant)
        for key, noun in TILE_RESOURCES:
            value = values[key][index]
            delta = "" if index == 0 else delta_html(values[key][0], value, suffix="", issue=issue)
            parts.append(f'<span class="tile-cost">{value_html(unit(key), value, "strong", steps[key])}{noun}'
                         f'{" " + delta if delta else ""}</span>')
        items.append(f'<li><span class="tile-arm">{esc(arm_label(data, variant))}</span> '
                     f'{"".join(parts)}</li>')
    # The cost tile comes after the metric tiles, so its tip opens toward the left.
    return (f'<div class="tile tile-compare"><dt>{label_info(TILE_LABEL, TILE_TIP, GENERATED_TIP_ID, end=True)}</dt>'
            f'<dd><ul class="tile-arms tile-costs">{"".join(items)}</ul></dd><dd class="tile-sub">{TILE_NOTE}</dd></div>')
