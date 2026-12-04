"""Small markup helpers shared by the report page and the history page."""
import functools
import html
import re
from typing import NamedTuple


# A macOS or Linux home folder in escaped text: the user's folder under `Users` or `home` at the root, at the end
# of the path or before a slash. A `file://` prefix goes with it, so a file address shows as `~/x.log`. A path
# inside a longer path or a web address (a letter, digit, dot, tilde, slash or dash just before it) stays.
# A name may hold `&` (escaped as `&amp;`) and inner dots; a dot, comma or bracket at its end ends the name.
_NAME_CHAR = r"""(?:[^/\s"'<>&.,;:!?()\[\]{}]|&amp;)"""
# `/Users/Shared` holds files for every user on macOS; it is no one's home folder, so it stays.
HOME_PATH = re.compile(rf"(?:\bfile://|(?<![\w.~/-]))/(?:Users|home)/(?!Shared(?!{_NAME_CHAR}))"
                       rf"{_NAME_CHAR}+(?:[.,;:!?()]+{_NAME_CHAR}+)*(?!{_NAME_CHAR})")
# Markup splits into tags and text. Only text and these plain-text attributes change; a URL attribute such as
# href or src never does, so the page links to what the evidence supplies.
_TAG = re.compile(r"(<[^>]*>)")
_TEXT_ATTRIBUTE = re.compile(r'(\s(?:title|aria-label|alt|data-label)=")([^"]*)(")')


def esc(value):
    return html.escape(str(value), quote=True)


def cases_text(count):
    """`1 test case`, `28 test cases`: the one name for a dataset item."""
    return f'{count} test case{"" if count == 1 else "s"}'


class Tip(NamedTuple):
    """A tooltip in lines: what the number measures, the direction in words, then notes that add information.
    Each part shows on a line of its own, so a tip never runs on as one paragraph."""
    summary: str
    direction: str = ""
    lines: tuple = ()


def as_tip(value):
    """A Tip from a Tip or from plain text, which is then the summary alone."""
    return value if isinstance(value, Tip) else Tip(str(value or ""))


def tip_body(tip):
    """The lines of a tip as safe HTML. A space separates the lines, so a screen reader reads them as sentences."""
    parts = [f'<span class="tip-line">{esc(tip.summary)}</span>']
    if tip.direction:
        parts.append(f'<span class="tip-line tip-direction">{esc(tip.direction)}</span>')
    parts += [f'<span class="tip-line">{esc(line)}</span>' for line in tip.lines if line]
    return " ".join(parts)


def info(tip, ident, label, end=False):
    """A small `i` button whose tooltip shows `tip` on hover and on keyboard focus, through CSS only; Escape
    hides it and keeps focus on the button (the page script marks the wrapper until the button loses focus).

    `tip` is a Tip or plain text. `ident` must be unique on the page: it names the tooltip that the button's
    aria-describedby points to. `label` names what the tooltip is about, so a screen reader says "About <label>".
    `end` anchors the tooltip to the button's right edge, for a host at the right of its row."""
    tip_id = esc(f"tip-{ident}")
    edge = " tip-end" if end else ""
    return (f'<span class="has-info"><button type="button" class="info" aria-label="About {esc(label)}" '
            f'aria-describedby="{tip_id}"><span aria-hidden="true">i</span></button>'
            f'<span class="tip{edge}" role="tooltip" id="{tip_id}">{tip_body(as_tip(tip))}</span></span>')


def label_info(label, tip, ident, end=False):
    """`label` as safe HTML with its info icon, or alone when the tip has no summary. The last word and the icon
    share one span that does not wrap, so the icon never sits alone on a line."""
    tip = as_tip(tip)
    if not tip.summary:
        return esc(label)
    head, _, last = str(label).rpartition(" ")
    lead = esc(head + " ") if head else ""
    return f'{lead}<span class="label-end">{esc(last)}{info(tip, ident, label, end)}</span>'


@functools.lru_cache(maxsize=8)
def _case_id_pattern(ids):
    """Exact IDs as whole words in escaped text, longest first; case-sensitive, so an ID that is an English word
    links only when written exactly as the ID. The look-behind skips the inside of a character reference
    (`&#x27;`, `&amp;`), of a longer dotted or dashed name, and of a web address or query string (after `=`, `@`,
    `~`, `?`, `#` or a backslash); the look-ahead keeps a sentence-final dot out. `prose` judges a slash."""
    alternatives = "|".join(re.escape(esc(i)) for i in sorted(ids, key=len, reverse=True))
    return re.compile(rf"(?<![\w.#&=@~?\\-])(?:{alternatives})(?![\w-])(?!\.[\w-])")


def prose(data, value):
    """The author's text, escaped, with each exact test case ID in it linked to that test case's row.

    Only an ID with at least one letter links: an ID of digits only, such as `1` or `28`, would link every
    count in the text. After a slash an ID links only when a linked ID ends right before the slash, as in
    `H1/H2`; a slash after any other text starts a path or a web address, such as `https://x.test/H2`."""
    text = esc(value)
    ids = tuple(c["id"] for c in (data.get("dataset") or {}).get("cases") or [] if re.search(r"[A-Za-z]", c["id"]))
    if not ids:
        return text
    linked_end = -1

    def link(match):
        nonlocal linked_end
        ident, start = match.group(0), match.start()
        if start and text[start - 1] == "/" and linked_end != start - 1:
            return ident
        linked_end = match.end()
        return f'<a class="case-ref" href="#case-{ident}">{ident}</a>'
    return _case_id_pattern(ids).sub(link, text)


def collapse_home(markup):
    """Show a local home folder as ~ so the page does not print a user name. Returns the markup and the count.

    Text and plain-text attributes change; tags, URL attributes and the content of a script or style element
    do not.
    """
    count = 0

    def text(value):
        nonlocal count
        value, found = HOME_PATH.subn("~", value)
        count += found
        return value

    def tag(match):
        return _TEXT_ATTRIBUTE.sub(lambda m: m.group(1) + text(m.group(2)) + m.group(3), match)

    parts, raw = [], False
    for index, part in enumerate(_TAG.split(markup)):
        if index % 2:
            parts.append(tag(part))
            name = re.match(r"</?\s*([a-zA-Z]+)", part)
            if name and name.group(1).lower() in ("script", "style"):
                raw = not part.startswith("</")
        else:
            parts.append(part if raw else text(part))
    return "".join(parts), count


def display(value, suffix="", places=4):
    if value is None:
        return '<span class="unknown">Unknown</span>'
    formatted = f"{value:,}" if type(value) is int else f"{value:,.{places}f}".rstrip("0").rstrip(".")
    return esc(formatted + suffix)


def duration(seconds):
    if seconds is None:
        return display(None)
    if seconds < 60:
        return display(seconds, " sec")
    minutes, remainder = divmod(round(seconds), 60)
    return f'{minutes:,} min' + (f' {remainder} sec' if remainder else '')


def ordered_variants(data):
    """The baseline first, then the candidates in input order."""
    return sorted(data["variants"], key=lambda v: v["id"] != data["baseline_id"])


SHORT_ARM_ID = re.compile(r"[A-Z]\d?")


def arm_labels(data):
    """Version id -> the label the page shows, the same in every place.

    A label that starts with a letter code id of one uppercase letter and at most one digit ('A vanilla',
    'B2: tuned', 'A - vanilla') shows without it. A dash joined to the next word, as in 'A-Team' or 'B-52', is
    part of the name and stays. A model or version name such as 'o3', 'gpt' or 'v2' stays in the label. When
    dropping the id would leave two versions with one label, every label stays as supplied.
    """
    supplied = {v["id"]: v["label"] for v in data["variants"]}
    plain = {}
    for ident, label in supplied.items():
        found = SHORT_ARM_ID.fullmatch(ident) and re.fullmatch(rf"{re.escape(ident)}(?:\s*:\s*|\s+[\u2013-]\s+|\s+)(\S.*)",
                                                                  label, re.DOTALL)
        plain[ident] = found.group(1).strip() if found else label
    return plain if len(set(plain.values())) == len(plain) else supplied


def arm_label(data, variant):
    return arm_labels(data)[variant["id"]]


def is_one_arm(data):
    """The only switch between the baseline-only page and the comparison page."""
    return len(data["variants"]) == 1


# A long hex revision, such as a commit hash: 12 or more hex digits with at least one letter. A label of digits
# only, such as the date stamp `202612031200`, is a name, not a hash, and shows in full.
LONG_HEX = re.compile(r"(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{12,}")
SHORT_HEX = 8


def short_revision_text(value):
    """The revision as the page shows it: a long hex revision as its first SHORT_HEX characters, else unchanged."""
    value = str(value)
    return value[:SHORT_HEX] if LONG_HEX.fullmatch(value) else value


def revision(variant):
    value = variant["revision"]
    label = short_revision_text(value)
    if variant.get("revision_url"):
        return f'<a href="{esc(variant["revision_url"])}" title="{esc(value)}">{esc(label)}</a>'
    return esc(label)


def pill(state):
    return f'<span class="pill {esc(state)}">{esc(state)}</span>'


def heading(title, hint="", ident=""):
    """A section heading. `ident` gives the h2 an id for aria-labelledby."""
    id_attr = f' id="{esc(ident)}"' if ident else ""
    hint_html = f'<p class="hint">{esc(hint)}</p>' if hint else ""
    return f'<div class="section-heading"><h2{id_attr}>{esc(title)}</h2>{hint_html}</div>'


def list_html(values, cls):
    if not values:
        return '<p class="unknown">None recorded.</p>'
    return f'<ul class="{cls}">' + "".join(f"<li>{esc(v)}</li>" for v in values) + "</ul>"
