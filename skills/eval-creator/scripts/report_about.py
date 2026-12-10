"""The "About this eval" block at the top of the summary, and the warnings about its length."""
import re

from report_format import sentences
from report_html import prose

ABOUT_PARAGRAPHS = 3
ABOUT_SENTENCES = 2
# A blank line in `purpose` starts a new paragraph.
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")


def about_paragraphs(data):
    """The block's paragraphs in order: `subject` when supplied, then `purpose`, split at each blank line."""
    subject = [data["subject"].strip()] if data.get("subject") else []
    return subject + [part.strip() for part in PARAGRAPH_BREAK.split(data["purpose"]) if part.strip()]


def about_block(data):
    """What is under test and why this run exists, under one label, so a reader who knows nothing starts here."""
    body = "".join(f"<p>{prose(data, part)}</p>" for part in about_paragraphs(data))
    return (f'<div class="verdict-about"><p class="label">About this eval</p>'
            f'<div class="about-text">{body}</div></div>')


def about_warnings(data):
    """One line for each way the block is longer than a first screen reads well. The page still renders: a saved
    report from before the limit stays readable, and the author of a new one sees the line and shortens the text."""
    parts = about_paragraphs(data)
    found = []
    if len(parts) > ABOUT_PARAGRAPHS:
        found.append(f'"About this eval" has {len(parts)} paragraphs (subject, then each paragraph of purpose); '
                     f"use at most {ABOUT_PARAGRAPHS}")
    for number, part in enumerate(parts, 1):
        count = len(sentences(part))
        if count > ABOUT_SENTENCES:
            found.append(f'"About this eval", paragraph {number} has {count} sentences; use at most '
                         f"{ABOUT_SENTENCES}, and start a new paragraph of purpose with a blank line")
    return found
