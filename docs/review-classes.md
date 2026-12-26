# Review classes

This file is the repository's finding-class catalogue: the slugs that name its
defect mechanisms. Every `(class: <slug>)` tag in `docs/review.md` resolves to
a slug here. The `review` skill reads this file from the pinned base commit,
under the same rules as the guide. A review reuses a slug that names the
finding's mechanism. When none does, the review coins a new slug and lists it
in its report under "New classes". A review never edits this file: the PR that
adds a guide bullet with a new slug adds its line here. The review skill's
`skills/review/references/finding-classes.md` gives the slug rules.

Each bullet holds one class, in alphabetical order: the slug, a one-sentence
definition that names the mechanism, and the date of first use in this
repository.

## Classes

- `hand-parser-misreads-valid-syntax`: A hand-written parser of a formal
  language or of author prose (YAML, shell, sentences, paragraphs) misreads
  valid input, so the input is mis-measured, mis-split, mistyped or rejected.
  First seen 2026-12-11.
- `heuristic-pattern-too-narrow`: A detector's matching or preprocessing omits
  text within its intended coverage. First seen 2026-12-23.
- `incomplete-input-accepted-as-complete`: A partial, short or missing input
  set is accepted as complete, so unchecked items pass. First seen 2026-12-02.
- `output-drops-recorded-fields`: A summary, projection or rendered view drops
  recorded fields that readers need to interpret it. First seen 2026-12-03.
- `placement-assumes-default-layout`: A position, size or placement that the
  markup or stylesheet fixes for the default arrangement breaks when items
  wrap at another width, when an optional part is absent, or when a text is at
  its longest or holds one long unbroken word. First seen 2026-12-04.
