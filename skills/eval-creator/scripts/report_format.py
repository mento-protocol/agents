"""Readable numbers for the report page: rounding by unit, the exact value on hover, coverage words and metric groups.

The history page keeps `display` and `duration` from report_html; nothing here changes them.
"""
from decimal import ROUND_HALF_UP, Decimal, localcontext
import math
import re

from report_comparison import scoped_results
from report_html import Tip, cases_text, display, esc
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
# followed by a space, so it never ends one. Abbreviations match case-sensitively: one that leads into more
# words never ends a sentence; `etc.` or initials such as `U.S.` end one only before a capital; `No.` is an
# abbreviation only before a number.
# A closing quotation mark or bracket after the end mark belongs to the sentence, and ends it only before a capital
# letter or the end of the text: `The card says “Ready?” The grader ...` is two sentences, and `the “Ready?” button`
# is inside one.
SENTENCE_END = re.compile(r"[.!?][”’\"')\]]*(?=\s|\Z)")
NEVER_ENDS = {"e.g", "E.g", "i.e", "I.e", "vs", "cf", "Cf", "approx", "Approx"}
INITIALS = re.compile(r"(?:[A-Z]\.)+[A-Z]")
# A word a reader of the page does not use: a backtick, a snake_case name, a file name such as `grade.json`,
# or a path with a leading slash or two segments.
CODE_TOKEN = re.compile(r"`|\b[A-Za-z0-9]+_\w+|\b[\w-]+\.[a-z]{2,4}\b|(?:^|[\s(])[~.]*/\w|\w/[\w.-]+/")


def abbreviation_continues(word, rest):
    """True when the dot after `word` is an abbreviation's dot inside the sentence, given the text after it."""
    following = rest.lstrip()[:1]
    if word in NEVER_ENDS:
        return True
    if word == "No":
        return following.isdigit()
    if word == "etc" or INITIALS.fullmatch(word):
        return not following.isupper()
    return False


def first_sentence(text):
    """The first sentence of `text`, or the whole text when no sentence end is found."""
    for end in SENTENCE_END.finditer(text):
        word = re.split(r"[\s(\[]", text[:end.start()])[-1]
        following = text[end.end():].lstrip()[:1]
        if text[end.start()] == "." and abbreviation_continues(word, text[end.end():]):
            continue
        if len(end.group()) > 1 and following and not following.isupper():
            continue
        return text[:end.end()]
    return text


def metric_summary(metric):
    """What the metric measures, in a few plain words, for its info tooltip; empty when there is nothing short.

    The author's `summary`, else the first sentence of `definition` when it fits METRIC_SUMMARY_LIMIT and holds
    no code word, such as a snake_case name or a file path: such a sentence is written for the runner."""
    if metric.get("summary"):
        return metric["summary"]
    sentence = first_sentence(str(metric.get("definition", "")).strip())
    return sentence if 0 < len(sentence) <= METRIC_SUMMARY_LIMIT and not CODE_TOKEN.search(sentence) else ""


DIRECTION_SENTENCES = {"higher": "Higher is better.", "lower": "Lower is better."}


TIP_SENTENCES = 3


def sentences(text):
    """The sentences of `text`, split where `first_sentence` would end one."""
    found, rest = [], str(text or "").strip()
    while rest:
        head = first_sentence(rest)
        found.append(head.strip())
        rest = rest[len(head):].strip()
    return found


def metric_tip(metric, note=""):
    """A tile's or a stat's tooltip as a Tip: what the metric measures, its direction, then the informative
    clauses of the value's own note. The whole tip holds TIP_SENTENCES sentences at most: the summary keeps room
    for the direction, and the note fills what is left. Coverage stays out: the words under the value already
    show it. Empty, so no icon, when the metric says nothing short about what it measures: a note alone does not
    explain the number."""
    summary = metric_summary(metric)
    if not summary:
        return Tip("")
    direction = DIRECTION_SENTENCES.get(metric.get("direction"), "")
    kept = sentences(summary)[:TIP_SENTENCES - (1 if direction else 0)]
    room = TIP_SENTENCES - len(kept) - (1 if direction else 0)
    extra = " ".join(sentences(note)[:room])
    return Tip(" ".join(kept), direction, (extra,) if extra else ())


# A clause that only says how many trials have a value; the words under the value, or the notice of trials
# without a value, already say it.
COVERAGE_CLAUSE = re.compile(
    r"\b(?:ha(?:ve|s)\s+(?:an?|no)|without\s+an?|lacks?\s+an?)\s+value\b|\bleft unknown\b|\bunknown values?\b"
    r"|\bmissing\s+(?:for\s+\d+\s+trials?|(?:an?\s+|the\s+)?(?:values?|grades?|scores?)\b)|^\W*missing\W*$",
    re.IGNORECASE)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def informative_note(note, row):
    """The clauses of a summary row's note that tell the reader something the tile does not: a clause that only
    states coverage, or whose numbers are all the tile's own counts (`14 of 16 trials passed` beside 14/16),
    is left out. Empty when no clause is left."""
    shown = {str(row.get(key)) for key in ("numerator", "denominator") if row.get(key) is not None}
    kept = []
    for clause in re.split(r"(?<=[.;])\s+", str(note or "").strip()):
        numbers = [n.replace(",", "") for n in NUMBER.findall(clause)]
        if not clause or COVERAGE_CLAUSE.search(clause) or (numbers and set(numbers) <= shown):
            continue
        kept.append(clause)
    text = " ".join(kept).rstrip(";").strip()
    return text + ("" if not text or text.endswith((".", "!", "?")) else ".")


# The aggregations that are a mean over trials. Any other `mean_per_*`, such as `mean_per_request`, is a mean over
# the runner's own unit: its label and words stay the author's.
PER_TRIAL_AGGREGATIONS = {"mean_per_trial", "mean_per_trial_that_ran", "mean_per_completed_trial"}


def per_trial_text(metric):
    """`mean per trial` for a per-trial mean, else empty: the tile and the stat grid use the same words."""
    return "mean per trial" if metric.get("aggregation") in PER_TRIAL_AGGREGATIONS else ""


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
    if step == 0 and 0 < value < 0.01:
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


# Five bands of closeness to the best possible value, closest first: the lowest closeness of the band, its
# number for the CSS, and the words a screen reader says, so colour is never the only signal.
BANDS = ((0.95, 1, "Close to the best possible."), (0.80, 2, "Fairly close to the best possible."),
         (0.60, 3, "Midway to the best possible."), (0.40, 4, "Far from the best possible."),
         (0.0, 5, "Very far from the best possible."))
BAND_CAPTION = "Colour shows how close each value is to the best possible: green is close, red is far."
RATE_SCALE = {"percent": 1, "fraction": 100}


def closeness(metric, value):
    """How close a rate is to the best possible value, from 0 (far) to 1 (at it), else None.

    Only a `percent` or `fraction` metric whose direction is higher or lower has one. On the 0 to 100 scale the
    best possible is `best_possible` when supplied, else 100 when higher is better and 0 when lower is better.
    Higher: value / best. Lower: (100 - value) / (100 - best). The result is clamped to 0..1. An unknown value,
    or a best possible that leaves no room (0 when higher is better, 100 when lower is better), gives None."""
    scale = RATE_SCALE.get(metric.get("unit"))
    direction = metric.get("direction")
    if value is None or scale is None or direction not in ("higher", "lower"):
        return None
    value = value * scale
    best = metric.get("best_possible")
    best = (100 if direction == "higher" else 0) if best is None else best * scale
    room = best if direction == "higher" else 100 - best
    if room <= 0:
        return None
    share = value / room if direction == "higher" else (100 - value) / room
    return min(1.0, max(0.0, share))


def band(metric, value):
    """(band number, words) for a rate's closeness to the best possible, else None."""
    found = closeness(metric, value)
    if found is None:
        return None
    return next((number, words) for lowest, number, words in BANDS if found >= lowest)


def bar_fill(metric, value):
    """The share of a rate's bar that is filled: the raw value on the 0 to 100 scale, divided by 100 and clamped
    to 0..1, so a low failure rate draws a short bar whatever its closeness."""
    return min(1.0, max(0.0, value * RATE_SCALE[metric["unit"]] / 100))


def band_html(metric, value):
    """A short bar under a rate: its fill shows the raw value and its colour the band of closeness to the best
    possible, and visually hidden words name the band. Empty for a metric or value without a band. Only numbers
    reach the style attribute."""
    found = band(metric, value)
    if found is None:
        return ""
    number, words = found
    return (f'<span class="band band-{number}" style="--fill:{bar_fill(metric, value):.3f}">'
            f'<span class="visually-hidden">{words}</span></span>')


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
                 "Reported checks are counted apart, under Learnings in detail.")


def check_note(metric):
    """A constant note for a metric about required checks, so it never reads as the reported-check count."""
    return REQUIRED_NOTE if REQUIRED_CHECK.search(str(metric["label"])) else ""


def partial_text(variant, metric, row):
    """Words for completed trials in scope that carry no value; empty when none are missing.

    When the saved trials show which ones lack the value, the words name their cases and link to the rows.
    Otherwise they name the metric.
    """
    denominator = row.get("denominator")
    # A binary rate, a count or a per-trial mean has a denominator that counts trials; the runner defines any other.
    if not counts_trials(metric):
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
