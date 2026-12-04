# Review guide

This file records precedents from this repository's own review findings that
the author confirmed and fixed. Each section names a trigger. Apply only the
sections whose trigger matches the changed paths or behaviour. The checks
supplement the review skill's instructions; they do not replace them.

Each bullet ends with a `(class: <slug>)` tag that names its defect class, per
the review skill's `skills/review/references/finding-classes.md`. Each slug
resolves to a slug in the class catalogue `docs/review-classes.md`. No check
enforces the tags yet.

## Report renderers and the claims they show

**Trigger:** a change to a skill script, template or stylesheet that renders
saved results into a report page (for example
`skills/eval-creator/scripts/report_*.py`, `render_report.py`,
`assets/report.css`).

- A claim the page shows is derived only from evidence that covers the whole
  set that claim names, and each claim has its own set. Pass needs every
  planned trial of the case graded: a case whose graded trials all pass while
  others are ungraded is Not graded, and a case with a failed graded trial
  stays a failure. Fixed and Regressed need the matching table to reach a
  direction for the outcome metric, which needs among other things the same
  graded trials in both versions: otherwise each version keeps its own outcome
  and the case is not marked as changed. A count of cases that fit needs every
  case graded and every failure reviewed: a case with no defect entry is not
  known to be fit. Take each such gate from the one function that decides the
  matching table or verdict, not from a partial copy of its rules.
  (class: incomplete-input-accepted-as-complete)
- Each recorded field a reader needs to interpret a number reaches the page
  wherever the number shows, the compact view included: the version's
  revision, the time limit beside the elapsed time, the note that explains an
  exclusion. When a view shows a number without such a field, ask where the
  field went. (class: output-drops-recorded-fields)
- A position that the markup or CSS fixes by assumption (the last tile sits at
  the right edge; every tile has a sub-line) still holds when items wrap at
  390, 800 and 1440 px and when each optional part is absent.
  (class: placement-assumes-default-layout)
