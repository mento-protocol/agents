#!/usr/bin/env python3
"""Render saved eval evidence as a self-contained, offline HTML report."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from report_about import about_warnings
from report_schema import is_artifact_filename, validate
from report_cases import dataset_section, outcome_strip
from report_conclusion import conclusion_section, has_conclusion_section
from report_html import collapse_home, display, duration, esc, heading, is_one_arm, list_html, revision
from report_results import results_section
from report_script import REPORT_SCRIPT, content_security_policy
from report_summary import (has_setup_section, heading_title, is_briefing, setup_section, setup_title, subtitle,
                            summary_section)

# render_history.py imports these helpers from this module.
__all__ = ["display", "duration", "esc", "list_html", "revision", "reject_constant", "unique_keys", "render"]

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def evidence_section(data):
    """Raw results: the linked framework files, and the import provenance with them. Only when files are linked.

    A one-arm run that has started has no setup section, so its dataset, provenance and revision are listed here."""
    if not data.get("artifacts"):
        return ""
    links = "".join(f'<li><a href="{esc(a["path"])}">{esc(a["label"])}</a></li>' for a in data["artifacts"])
    source = data.get("source")
    provenance = f'<details><summary>Import provenance</summary><pre>{esc(json.dumps(source, indent=2))}</pre></details>' if source else ''
    return f'''<section id="evidence">{heading("Raw results")}
<div class="panel"><p>The framework's saved results: each test case's output, grading reasons, errors and traces.</p>
<ul>{links}</ul>{raw_facts(data)}{provenance}</div></section>'''


def raw_facts(data):
    """The dataset, its provenance and the revision of a one-arm run that has started; elsewhere the setup
    section states them."""
    if has_setup_section(data):
        return ""
    dataset = data["dataset"]
    return (f'<dl class="raw-facts"><dt>Dataset</dt><dd>{esc(dataset["name"])}, version {esc(dataset["version"])}</dd>'
            f'<dt>Provenance</dt><dd>{esc(dataset["provenance"])}</dd>'
            f'<dt>Revision</dt><dd>{revision(data["variants"][0])}</dd></dl>')


def nav(data):
    """Links to the sections that render, in page order."""
    learned = (("conclusion", "What we learned"),) if has_conclusion_section(data) else ()
    setup = (("setup", "Versions" if not is_one_arm(data) else setup_title(data)),) if has_setup_section(data) else ()
    raw = (("evidence", "Raw results"),) if data.get("artifacts") else ()
    if is_briefing(data):
        links = setup + learned + (("scores", "Results"), ("dataset", "Test cases")) + raw
    else:
        links = learned + (("scores", "Results"), ("dataset", "Test cases")) + setup + raw
    return ('<nav aria-label="Report sections">'
            + "".join(f'<a href="#{ident}">{label}</a>' for ident, label in links) + '</nav>')


def page_end(data):
    """The way out at the end of the page: back to the summary, and to the next steps when there is a list."""
    steps = (data.get("conclusion") or {}).get("next_steps") or []
    more = '<a href="#next-steps">Read the next steps</a>' if len(steps) >= 2 else ""
    return f'<nav class="page-end" aria-label="End of report"><a href="#summary">Back to the summary</a>{more}</nav>'


REPORT_NOTICE = ("Offline report with no provider calls or external resources. It renders supplied evidence and "
                 "does not verify it.")
HOME_NOTICE = " Paths in a home folder show as ~."


def page(data, digest, css, body):
    """The document shell. The one script is constant text, allowed by its hash.

    The page has no visible footer. The source digest and the notice about what the page is stay in the head as
    metadata for agents and tools. Home folder paths in the data show as ~, and the notice says so only when a
    path was collapsed; the CSS and the script hold none, so the script hash is unchanged.
    """
    title, in_title = collapse_home(esc(heading_title(data)))
    # A one-version page has no subtitle: its title and the About block already say what ran.
    sub = "" if is_one_arm(data) else f'<p class="subtitle">{subtitle(data)}</p>\n'
    head, in_head = collapse_home(f'<header><h1>{esc(heading_title(data))}</h1>\n{sub}{nav(data)}</header>')
    body, in_body = collapse_home(body)
    notice = REPORT_NOTICE + (HOME_NOTICE if in_title + in_head + in_body else "")
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="{content_security_policy()}">
<meta name="source-sha256" content="{esc(digest)}">
<meta name="report-notice" content="{esc(notice)}">
<title>{title} · Eval report</title><style>{css}</style></head><body>
<a class="skip-link" href="#summary">Skip to summary</a>
{head}
<main>{body}{page_end(data)}</main>
<script>{REPORT_SCRIPT}</script></body></html>'''


def render(data, digest):
    validate(data)
    css = (ASSETS / "report.css").read_text(encoding="utf-8")
    demo = ('<div class="demo"><strong>SYNTHETIC DEMONSTRATION · NOT A LIVE EVALUATION</strong>'
            '<span class="demo-more">All test cases, revisions, scores and usage below are fictional. '
            'They demonstrate the report format.</span></div>') if data["demonstration"] else ''
    sections = [conclusion_section(data), results_section(data), dataset_section(data, subtitle(data))]
    # A briefing must show what runs, on which cases, and the rules first; a run that has started leads with
    # its findings and keeps the setup near the end.
    sections.insert(0 if is_briefing(data) else 3, setup_section(data))
    body = summary_section(data, outcome_strip(data)) + "".join(sections) + evidence_section(data)
    return page(data, digest, css, demo + body)


def reject_constant(value):
    raise ValueError(f"Invalid JSON number: {value}")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Saved JSON report evidence")
    parser.add_argument("--output", type=Path, required=True, help="Self-contained HTML output")
    args = parser.parse_args()
    try:
        if (args.input.resolve() == args.output.resolve()
                or (args.output.exists() and args.output.samefile(args.input))):
            raise ValueError("input and output must be different files")
        raw = args.input.read_bytes()
        data = json.loads(raw, parse_constant=reject_constant, object_pairs_hook=unique_keys)
        content = render(data, hashlib.sha256(raw).hexdigest()).encode("utf-8")
        linked_files = [artifact["path"] for artifact in data.get("artifacts", [])]
        linked_files.extend(v["revision_url"] for v in data["variants"]
                            if is_artifact_filename(v.get("revision_url")))
        for name in linked_files:
            evidence = args.output.parent / name
            if (args.output.resolve() == evidence.resolve()
                    or (args.output.exists() and evidence.exists() and args.output.samefile(evidence))):
                raise ValueError("output must not overwrite linked evidence")
        args.output.write_bytes(content)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"render_report: {exc}", file=sys.stderr)
        return 1
    # A warning does not stop the page: a report saved before a writing limit still renders.
    for line in about_warnings(data):
        print(f"render_report: warning: {line}", file=sys.stderr)
    print(f"Saved offline report: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
