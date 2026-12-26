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
- A position or size that the markup or CSS fixes by assumption (the last
  tile sits at the right edge; every tile has a sub-line; the longest label
  leaves room for the text beside it) still holds when items wrap at 390, 800
  and 1440 px, when each optional part is absent, and when each text field
  holds its longest allowed value or one long unbroken word. For a field
  without a stated limit, try a value several times the usual length. When a
  change moves a block into another container, name the wrapping and width
  rules that the old container gave the block. Check for each rule that the
  new container gives it too, or that the change replaces it on purpose.
  (class: placement-assumes-default-layout)
- Code that splits author prose with a pattern (sentences, paragraphs) reads
  what authors validly write: a blank line with Windows line ends, a sentence
  that ends inside quotation marks or a bracket, an abbreviation, a quoted
  label in mid-sentence. A fix that changes such a pattern has a test for the
  nearest valid input that the changed pattern could now cut or join.
  (class: hand-parser-misreads-valid-syntax)

## Free-text detectors

**Trigger:** A change to how a detector matches or preprocesses free text.

- Compare the base and proposed detector on the same labelled regression
  corpus. Verify that required positives still report, and account for each
  lost baseline hit as an intended removal or a regression to fix.
  (class: heuristic-pattern-too-narrow)
