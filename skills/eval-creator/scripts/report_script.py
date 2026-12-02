"""The report's one inline script and the Content Security Policy that allows it.

The script text is a constant. No data is ever formatted into it, and the page
allows it only by the SHA-256 hash of this exact text. It adds Expand all,
Collapse all and a failed-only filter to the case list; the page reads in full
without it. Expand all opens only the rows the filter shows; Collapse all closes
every row, so no hidden row stays open when the filter is cleared. The filter's
status line gets its text only from counts of case rows on the page.
"""
import base64
import hashlib

REPORT_SCRIPT = """(() => {
  const box = document.querySelector('[data-case-controls]');
  if (!box) return;
  box.hidden = false;
  const filter = box.querySelector('input[data-case-filter]');
  const status = box.querySelector('[data-case-status]');
  const apply = () => {
    const only = Boolean(filter && filter.checked);
    for (const group of document.querySelectorAll('[data-case-group]')) {
      group.hidden = only && group.dataset.caseGroup !== 'failed';
    }
    if (!status) return;
    const total = document.querySelectorAll('details.case').length;
    const failed = document.querySelectorAll('[data-case-group="failed"] details.case').length;
    status.textContent = only ? 'Showing ' + failed + ' failed of ' + total + ' cases'
      : 'Showing all ' + total + ' cases';
  };
  box.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-case-action]');
    if (!button) return;
    const open = button.dataset.caseAction === 'expand';
    for (const row of document.querySelectorAll('details.case')) {
      if (!open || !row.closest('[hidden]')) row.open = open;
    }
  });
  if (!filter) return;
  filter.addEventListener('change', apply);
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href^="#case-"]');
    if (!link || !filter.checked) return;
    const row = document.getElementById(link.getAttribute('href').slice(1));
    if (row && row.closest('[hidden]')) { filter.checked = false; apply(); }
  });
  apply();
})();"""


def script_hash(script=REPORT_SCRIPT):
    digest = hashlib.sha256(script.encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def content_security_policy(script=REPORT_SCRIPT):
    return (f"default-src 'none'; style-src 'unsafe-inline'; script-src '{script_hash(script)}'; "
            "base-uri 'none'; form-action 'none'")
