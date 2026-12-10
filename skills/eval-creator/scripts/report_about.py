"""The "Eval scope" block at the top of the summary, and the warnings about the length of the summary's text."""
import re

from report_conclusion import learned_text
from report_format import sentences
from report_html import prose

ABOUT_PARAGRAPHS = 3
ABOUT_SENTENCES = 2
LEARNED_SENTENCES = 3
# A blank line in `purpose` starts a new paragraph.
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")


def about_paragraphs(data):
    """The block's paragraphs in order: `subject` when supplied, then `purpose`, split at each blank line."""
    subject = [data["subject"].strip()] if data.get("subject") else []
    return subject + [part.strip() for part in PARAGRAPH_BREAK.split(data["purpose"]) if part.strip()]


def about_block(data):
    """What is under test and why this run exists, under one label, so a reader who knows nothing starts here."""
    body = "".join(f"<p>{prose(data, part)}</p>" for part in about_paragraphs(data))
    return (f'<div class="verdict-about"><p class="label">Eval scope</p>'
            f'<div class="about-text">{body}</div></div>')


def summary_warnings(data):
    """One line for each way the summary's text is longer than a first screen reads well: the Eval scope block, and
    What we learned when the summary shows it. The page still renders: a saved report from before the limit stays
    readable, and the author of a new one sees the line and shortens the text."""
    parts = about_paragraphs(data)
    found = []
    if len(parts) > ABOUT_PARAGRAPHS:
        found.append(f'"Eval scope" has {len(parts)} paragraphs (subject, then each paragraph of purpose); '
                     f"use at most {ABOUT_PARAGRAPHS}")
    for number, part in enumerate(parts, 1):
        count = len(sentences(part))
        if count > ABOUT_SENTENCES:
            found.append(f'"Eval scope", paragraph {number} has {count} sentences; use at most '
                         f"{ABOUT_SENTENCES}, and start a new paragraph of purpose with a blank line")
    learned = learned_text(data)
    if learned is not None and len(sentences(learned)) > LEARNED_SENTENCES:
        found.append(f'"What we learned" has {len(sentences(learned))} sentences; use at most {LEARNED_SENTENCES}')
    return found
