"""The report's one inline script and the Content Security Policy that allows it.

The script text is a constant. No data is ever formatted into it, and the page
allows it only by the SHA-256 hash of this exact text. It adds Expand all,
Collapse all and a failed-only filter to the test case list, a click on a
link to a test case row opens that row, and Escape hides the tooltip of the
focused info button or outcome cell while focus stays on it (a mark on its
parent, cleared when it loses focus) and the tooltip under the pointer (a
separate hover mark on its wrapper, cleared only when the pointer leaves that
wrapper, so leaving one wrapper never clears a mark that the keyboard set on
another); the page reads in full without it.
Expand all opens only the rows the filter shows; Collapse all closes
every row, so no hidden row stays open when the filter is cleared. The filter's
status line gets its text only from counts of test case rows on the page.
"""
import base64
import hashlib

REPORT_SCRIPT = """(() => {
  const box = document.querySelector('[data-case-controls]');
  const filter = box && box.querySelector('input[data-case-filter]');
  const status = box && box.querySelector('[data-case-status]');
  const apply = () => {
    const only = Boolean(filter && filter.checked);
    for (const group of document.querySelectorAll('[data-case-group]')) {
      group.hidden = only && group.dataset.caseGroup !== 'failed';
    }
    if (!status) return;
    const total = document.querySelectorAll('details.case').length;
    const failed = document.querySelectorAll('[data-case-group="failed"] details.case').length;
    status.textContent = only ? 'Showing ' + failed + ' failed of ' + total + ' test cases'
      : 'Showing all ' + total + ' test cases';
  };
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href^="#case-"]');
    if (!link) return;
    const row = document.getElementById(link.getAttribute('href').slice(1));
    if (!row) return;
    if (filter && filter.checked && row.closest('[hidden]')) { filter.checked = false; apply(); }
    if (row.matches('details.case')) row.open = true;
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    const control = document.activeElement;
    if (control && control.matches('.info, .outcome-cell')) control.parentElement.dataset.tipHidden = '';
    const hovered = document.querySelector(':hover > .tip');
    if (hovered) hovered.parentElement.dataset.tipHoverHidden = '';
  });
  document.addEventListener('focusout', (event) => {
    const host = event.target.parentElement;
    if (host && 'tipHidden' in host.dataset) delete host.dataset.tipHidden;
  });
  document.addEventListener('mouseout', (event) => {
    const host = event.target.closest('[data-tip-hover-hidden]');
    if (host && !host.contains(event.relatedTarget)) delete host.dataset.tipHoverHidden;
  });
  if (!box) return;
  box.hidden = false;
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
  apply();
})();"""


def script_hash(script=REPORT_SCRIPT):
    digest = hashlib.sha256(script.encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def content_security_policy(script=REPORT_SCRIPT):
    return (f"default-src 'none'; style-src 'unsafe-inline'; script-src '{script_hash(script)}'; "
            "base-uri 'none'; form-action 'none'")
