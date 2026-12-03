"""Readable numbers for the report page: rounding by unit, the exact value on hover, coverage words and metric groups.

The history page keeps `display` and `duration` from report_html; nothing here changes them.
"""
from decimal import ROUND_HALF_UP, Decimal, localcontext
import math
import re

from report_comparison import scoped_results
from report_html import cases_text, display, esc
from report_schema_extras import METRIC_SUMMARY_LIMIT

COST_UNITS = {"tokens", "token", "usd", "dollars", "seconds", "second", "sec", "s",
              "milliseconds", "ms", "requests", "calls", "turns"}
SECOND_UNITS = {"seconds", "second", "sec", "s"}
EXACT_STEP = 2
# The last step shows every digit of the stored value, so two different values never share one text.
FULL_STEP = 3
MAX_PLACES = 12
# Matched only at the end of a label with its trailing space removed, so the time stays linear in the label length.
SECONDS_SUFFIX = re.compile(r"\((?:seconds?|secs?|s)\)\Z", re.IGNORECASE)
TOTAL_PREFIX = re.compile(r"\s*total\s+(\S.*)", re.IGNORECASE | re.DOTALL)
DIRECTION_WORDS = {"higher": "higher is better", "lower": "lower is better", "context": "context only"}
# Above these sizes a value shows as a power of ten, so no number runs wider than its box. The title keeps it exact.
HUGE = 10 ** 15
HUGE_SECONDS = 3_600_000_000
HUGE_PERCENT = 10 ** 6
SUPERSCRIPT = str.maketrans("0123456789-", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207b")


def unit_key(unit):
    return str(unit or "").strip().lower()


def metric_group(metric):
    """`quality` or `cost`: the supplied group, else cost for resource units."""
    return metric.get("group") or ("cost" if unit_key(metric.get("unit")) in COST_UNITS else "quality")


def display_label(metric):
    """The metric label as the page shows it; the data keeps the supplied label.

    A seconds value shows as time words such as `3 min 7 s`, so a trailing `(seconds)`, `(sec)` or `(s)` would
    repeat or contradict it; drop that. A per-trial mean labelled `Total tokens` shows one trial, not a total,
    so it reads `Tokens per trial`.
    """
    label = str(metric["label"])
    if unit_key(metric.get("unit")) in SECOND_UNITS:
        trimmed = label.rstrip()
        found = SECONDS_SUFFIX.search(trimmed, max(0, len(trimmed) - 9))
        label = (trimmed[:found.start()].rstrip() if found else label) or label
    total = TOTAL_PREFIX.match(label)
    if total and per_trial_text(metric) and "per trial" not in label.lower():
        rest = total.group(1)
        label = f"{rest[:1].upper()}{rest[1:]} per trial"
    return label


# A sentence ends at `.`, `!` or `?` before a space or the end. A dot between digits, as in `1.5`, is never
# followed by a space, so it never ends one; an abbreviation's dot is skipped by name.
SENTENCE_END = re.compile(r"[.!?](?=\s|\Z)")
ABBREVIATIONS = {"e.g", "i.e", "vs", "no", "etc", "cf", "approx"}


def first_sentence(text):
    """The first sentence of `text`, or the whole text when no sentence end is found."""
    for end in SENTENCE_END.finditer(text):
        word = re.split(r"[\s(\[]", text[:end.start()])[-1].lower()
        if text[end.start()] == "." and word in ABBREVIATIONS:
            continue
        return text[:end.end()]
    return text


def metric_summary(metric):
    """What the metric measures, in a few plain words, for its info tooltip; empty when there is nothing short.

    The author's `summary`, else the first sentence of `definition` when it fits METRIC_SUMMARY_LIMIT."""
    if metric.get("summary"):
        return metric["summary"]
    sentence = first_sentence(str(metric.get("definition", "")).strip())
    return sentence if 0 < len(sentence) <= METRIC_SUMMARY_LIMIT else ""


DIRECTION_SENTENCES = {"higher": "Higher is better.", "lower": "Lower is better."}


def metric_tip(metric, note=""):
    """A tile's or a stat's tooltip: what the metric measures and its direction in one sentence, then a tile's
    own note. Coverage stays out: the words under the value already show it. Empty when nothing is short."""
    summary = metric_summary(metric)
    direction = DIRECTION_SENTENCES.get(metric.get("direction"), "") if summary else ""
    return " ".join(part for part in (summary, direction, note) if part)


def per_trial_text(metric):
    """`mean per trial` for a per-trial mean, else empty: the tile and the stat grid use the same words."""
    return "mean per trial" if str(metric.get("aggregation", "")).startswith("mean_per") else ""


def to_decimal(value):
    """The exact Decimal of an int, a float or a Decimal. An int of any size never goes through float."""
    if isinstance(value, Decimal):
        return value
    return Decimal(value) if type(value) is int else Decimal(repr(float(value)))


def rounded(value, places=0):
    """Round half up to `places`. The context holds every digit, so a value of any size the schema accepts rounds."""
    number = to_decimal(value)
    with localcontext() as context:
        context.prec = max(28, number.adjusted() + places + 3)
        return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def fixed(value, places):
    """Round half up to `places`, add thousands separators, drop trailing zeros."""
    text = f"{rounded(value, places):,.{places}f}"
    if places:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def significant(value, figures):
    """At least `figures` significant figures, never fewer digits than the integer part.

    At most MAX_PLACES decimal places: a value smaller than that shows as 0, not as hundreds of zeros.
    """
    if value == 0:
        return "0"
    digits = math.floor(math.log10(abs(value))) + 1
    return fixed(value, min(MAX_PLACES, max(0, figures - digits)))


def power_text(value, exact=False):
    """`2.8 × 10³⁰`: one decimal place of the leading digits and the power of ten, or all of them when `exact`."""
    number = to_decimal(value)
    exponent = number.adjusted()
    with localcontext() as context:
        # The exact form keeps every digit, so two values that differ in a late digit stay apart.
        context.prec = max(28, len(number.as_tuple().digits) + 2) if exact else 28
        mantissa = number.scaleb(-exponent)
        text = format(mantissa.normalize(), "f") if exact else ""
    if exact:
        return f"{text} \u00d7 10{str(exponent).translate(SUPERSCRIPT)}"
    text = fixed(mantissa, 1)
    if text == "10":
        text, exponent = "1", exponent + 1
    return f"{text} \u00d7 10{str(exponent).translate(SUPERSCRIPT)}"


def huge_text(unit, value, step=0):
    """The short text of a value too large to print in full, else empty. The last step keeps every digit."""
    key = unit_key(unit)
    exact = step >= FULL_STEP
    if key in SECOND_UNITS:
        if abs(value) < HUGE_SECONDS:
            return ""
        with localcontext() as context:
            context.prec = max(28, len(to_decimal(value).as_tuple().digits) + 12) if exact else 28
            return f"{power_text(to_decimal(value) / 3_600, exact)} h"
    if abs(value) < (HUGE_PERCENT if key == "percent" else HUGE):
        return ""
    text = power_text(value, exact)
    if key == "percent":
        return f"{text}%"
    if key in ("usd", "dollars"):
        return f"${text}"
    return f"{text} ms" if key in ("milliseconds", "ms") else text


def tokens_text(value, step):
    """Tokens at step 0 or 1. `format_value` handles the exact and full steps before it calls this."""
    if step >= 1:
        return fixed(value, 0)
    if value < 1_000:
        return fixed(value, 0)
    if value < 999_500:
        thousands = to_decimal(value) / 1_000
        return fixed(thousands, 1 if thousands < Decimal("99.95") else 0) + "K"
    with localcontext() as context:
        context.prec = max(28, to_decimal(value).adjusted() + 3)
        millions = to_decimal(value) / 1_000_000
    return fixed(millions, 2 if millions < Decimal("9.995") else 1) + "M"


def usd_text(value, step):
    if step == 0 and 0 < value < 0.005:
        return "< $0.01"
    if step == 0 and value >= 1_000:
        return "$" + fixed(value, 0)
    text = fixed(value, 2 + step)
    whole, _, cents = text.partition(".")
    return f"${whole}.{cents.ljust(2, '0')}"


def time_parts(total, places):
    """`1 h 2 min 3 s` from a rounded number of seconds; zero parts drop out."""
    with localcontext() as context:
        context.prec = max(28, total.adjusted() + 3)
        minutes, rest = divmod(total, 60)
    hours, minutes = divmod(int(minutes), 60)
    parts = [f"{hours:,} h"] if hours else []
    parts += [f"{minutes:,} min"] if minutes else []
    parts += [f"{fixed(rest, places)} s"] if rest else []
    return " ".join(parts)


def format_duration(seconds, step=0):
    """Plain time words: `42 s`, `3 min 7 s`, `1 h 23 min`. Returns safe HTML.

    The value rounds first and splits after, so a rest never reads `60 s` and a minute never reads `60 min`.
    """
    if seconds is None:
        return display(None)
    if huge_text("seconds", seconds, step):
        return esc(huge_text("seconds", seconds, step))
    if step >= FULL_STEP:
        return esc(full_text("seconds", seconds))
    if step >= EXACT_STEP:
        return esc(exact_text("seconds", seconds))
    small = 1 + step if seconds < 10 else step
    if rounded(seconds, small) < 60:
        return f"{fixed(seconds, small)} s"
    total = rounded(seconds, step)
    if step == 0 and total >= 3_600:
        with localcontext() as context:
            context.prec = max(28, total.adjusted() + 3)
            hours, minutes = divmod(int(rounded(to_decimal(seconds) / 60)), 60)
        return f"{hours:,} h" + (f" {minutes} min" if minutes else "")
    return time_parts(total, step)


def exact_number(value):
    """Up to 4 places. A nonzero value that would round to 0 shows in 3 significant figures, or as a power of
    ten when even that rounds to 0, so it never reads 0."""
    text = fixed(value, 4)
    if text != "0" or value == 0:
        return text
    small = significant(value, 3)
    return small if small != "0" else power_text(value)


def full_number(value):
    """Every digit of the stored value. A value too small to print in full shows as a power of ten."""
    if type(value) is int:
        return f"{value:,}"
    number = to_decimal(value)
    return power_text(value, exact=True) if number != 0 and number.adjusted() < -15 else f"{number:,f}"


def full_text(unit, value):
    """The stored value with every digit and its unit mark: the last tie-break step."""
    key = unit_key(unit)
    if key == "percent":
        return f"{full_number(value)}%"
    if key in ("usd", "dollars"):
        return f"${full_number(value)}"
    if key in SECOND_UNITS:
        return f"{full_number(value)} s"
    if key in ("milliseconds", "ms"):
        return f"{full_number(value)} ms"
    return full_number(value)


def exact_text(unit, value):
    """The stored value with up to 4 places, for the hover title and the second tie-break step."""
    key = unit_key(unit)
    if key == "percent":
        return f"{exact_number(value)}%"
    if key in ("usd", "dollars"):
        return f"${exact_number(value)}"
    if key in SECOND_UNITS:
        return f"{exact_number(value)} s"
    if key in ("milliseconds", "ms"):
        return f"{exact_number(value)} ms"
    return f"{value:,}" if type(value) is int else exact_number(value)


def format_value(unit, value, step=0):
    """The rounded text of a known value, as safe HTML. Step 1 and 2 add precision to break ties."""
    if value is None:
        return display(None)
    key = unit_key(unit)
    if key in SECOND_UNITS:
        return format_duration(value, step)
    if huge_text(unit, value, step):
        return esc(huge_text(unit, value, step))
    if step >= FULL_STEP:
        return esc(full_text(unit, value))
    if step >= EXACT_STEP:
        return esc(exact_text(unit, value))
    if key == "percent":
        return f"{fixed(value, 1 + step)}%"
    if key == "fraction":
        return fixed(value, 2 + step)
    if key == "count":
        return f"{value:,}" if type(value) is int else fixed(value, 1 + step)
    if key in ("tokens", "token"):
        return tokens_text(value, step)
    if key in ("usd", "dollars"):
        return esc(usd_text(value, step))
    if key in ("milliseconds", "ms"):
        return f"{significant(value, 3 + step)} ms"
    return significant(value, 3 + step)


def value_html(unit, value, tag="span", step=0):
    """`<tag class="numeric" title="exact">rounded</tag>`; the title only when rounding changed the text."""
    if value is None:
        return display(None)
    rounded = format_value(unit, value, step)
    exact = esc(full_text(unit, value) if step >= FULL_STEP else exact_text(unit, value))
    title = "" if exact == rounded else f' title="{exact}"'
    return f'<{tag} class="numeric"{title}>{rounded}</{tag}>'


def row_step(unit, values):
    """The smallest step at which different raw values never share one rounded text."""
    known = [v for v in values if v is not None]
    for step in range(FULL_STEP):
        texts = {}
        if all(texts.setdefault(format_value(unit, v, step), v) == v for v in known):
            return step
    return FULL_STEP


def is_binary_rate(metric):
    """A binary mean in the exact unit `percent` or `fraction`: the units the validator checks against saved grades."""
    return metric.get("aggregation") == "binary_mean" and metric.get("unit") in ("percent", "fraction")


def rate_value(metric, row):
    """The shown value. A binary-mean rate comes from its validated counts, not the stored value."""
    value = row.get("value")
    if value is not None and is_binary_rate(metric) and row.get("numerator") is not None and row.get("denominator"):
        return row["numerator"] / row["denominator"] * (100 if metric["unit"] == "percent" else 1)
    return value


def counts_trials(metric):
    """True when the summary denominator is a count of graded trials: a binary rate or a count, which the
    validator checks against the saved grades, or a per-trial mean. For any other metric the runner defines it."""
    return is_binary_rate(metric) or metric.get("unit") == "count" or bool(per_trial_text(metric))


def coverage_text(metric, row):
    """How many trials a value covers, in words; a denominator that the runner defines is named as one."""
    denominator = row.get("denominator")
    if not counts_trials(metric):
        if row.get("numerator") is not None:
            return f'{display(row["numerator"])} / {display(denominator)}'
        return f'Denominator: {display(denominator)}'
    if denominator is None:
        return f'Trials: {display(None)}'
    if is_binary_rate(metric) and row.get("numerator") is not None:
        return f'{display(row["numerator"])} of {display(denominator)} graded trials'
    if metric.get("unit") == "count":
        return f'Sum over {display(denominator)} graded trials'
    return f'{display(denominator)} trials'


MAX_NAMED_CASES = 4
REQUIRED_CHECK = re.compile(r"\brequired checks?\b", re.IGNORECASE)
REQUIRED_NOTE = ("Counts required checks only, the checks that decide pass or fail. "
                 "Reported checks are counted apart, under What we learned.")


def check_note(metric):
    """A constant note for a metric about required checks, so it never reads as the reported-check count."""
    return REQUIRED_NOTE if REQUIRED_CHECK.search(str(metric["label"])) else ""


def partial_text(variant, metric, row):
    """Words for completed trials in scope that carry no value; empty when none are missing.

    When the saved trials show which ones lack the value, the words name their cases and link to the rows.
    Otherwise they name the metric.
    """
    denominator = row.get("denominator")
    # Only a binary rate or a count has a denominator that counts graded trials; the runner defines any other.
    if not (is_binary_rate(metric) or metric.get("unit") == "count"):
        return ""
    completed = [r for r in scoped_results(variant, metric) if r["status"] == "completed"]
    if not isinstance(denominator, int) or isinstance(denominator, bool) or denominator >= len(completed):
        return ""
    missing = len(completed) - denominator
    lacking = [r["case_id"] for r in completed if (r.get("scores") or {}).get(metric["id"]) is None]
    count = f'{missing} trial{"" if missing == 1 else "s"} without a value'
    if len(lacking) != missing:
        return f'<span class="partial">{count} for {esc(display_label(metric))}</span>'
    cases = list(dict.fromkeys(lacking))
    links = ", ".join(f'<a href="#case-{esc(c)}">{esc(c)}</a>' for c in cases[:MAX_NAMED_CASES])
    if len(cases) > MAX_NAMED_CASES:
        links += f" and {len(cases) - MAX_NAMED_CASES} more"
    noun = "test case" if len(cases) == 1 else "test cases"
    return f'<span class="partial">{count} · {noun} {links}</span>'


def scope_text(data, metric):
    if "case_ids" not in metric:
        return ""
    return f'{len(metric["case_ids"])} of {cases_text(len(data["dataset"]["cases"]))}'


def unit_label(unit):
    text = str(unit)
    return esc(text[:1].upper() + text[1:])
