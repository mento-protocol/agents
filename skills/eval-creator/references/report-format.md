# Offline briefing and result summary

Render saved evidence with Python 3. No dependencies, provider calls, server,
network resources or browser storage are required.

```sh
python3 <skill-dir>/scripts/render_report.py \
  --input <skill-dir>/examples/review-demo.json \
  --output /tmp/eval-creator-review-demo.html
```

The page and this format use one set of terms. A **test case** is one input
for the agent, with the checks that decide whether a trial passes. The page's
"Glossary" row defines a test case as "One input for the agent"; in
every field you write, the name is "test case", never task, sample or candidate.
A **trial** is one attempt at one test case. State
**trials per test case** for repetitions. An **eval run** executes the selected
test cases once. A **version** is the thing under test; a comparison holds one
baseline version and candidate versions. Write `test case`, never a bare
`case`, in every text field the page shows.

The output contains its CSS and one fixed inline script. The script only adds
Expand all, Collapse all and a failed-only filter to the test case list, opens
a test case row when a link to it is clicked, and hides on Escape the tooltip
of a focused info button or outcome cell, with focus kept on it, and the
tooltip under the pointer until the pointer leaves it; the page reads in full
without it. The Content Security Policy allows that script
by its SHA-256 hash and nothing else. Open the page in a browser. Test case outputs,
grading reasons and search remain in the framework export. The page opens with
the Summary card: the eval scope, the questions, the answers, what we learned
and the next step; a run that is not complete also shows one line of run
progress. The Results section follows. It opens with a second card: the
headline numbers, the glossary, the outcome strip and the failures. The
sections follow the order in "Page layout".
In visible text and in hover titles, the page shows a macOS or Linux home
folder (the user's folder under `Users` or `home` at the root, with or without
a path after it) as `~`. A `file://` address of a home folder in text
collapses too, so it shows as `~/x.log`. A link target (`href`) never changes, so a supplied
address keeps its full path. A home folder that follows a letter, digit, dot,
tilde, slash or dash also stays: it is part of a longer path or a web address,
such as `https://example.com` followed by the folder. One that follows another
character, such as `=` or `#`, collapses. The JSON keeps the full path.

The page has no visible footer. Two `meta` tags in the page head keep the
facts for agents and tools: `source-sha256` holds the SHA-256 digest of the
input JSON file, and `report-notice` says "Offline report with no provider
calls or external resources. It renders supplied evidence and does not verify
it." When the renderer collapsed a home folder in the title, the header or the
body, the notice adds "Paths in a home folder show as ~." The page ends with
the `Back to the summary` link.
For multiple experiments, use the [experiment history contract](experiment-history.md)
and its static history renderer. Keep this per-run report linked from that history;
do not replace the native runner's records with a manually edited leaderboard.
Use the bundled example to inspect the design. Every example measurement is
fictional. Set `demonstration: true` only for fictional report measurements.
Real evaluations of generated inputs use `demonstration: false`. Describe the
input generation method in `dataset.provenance`. Do not use the bundled example
as baseline evidence.

The input is one JSON object. Adapt an existing runner's saved artifacts into
this object. The renderer does not run evaluations, compute grades, select a
winner or infer absent measurements. It validates basic consistency and displays
the supplied evidence. It does not certify that evidence is true.

## Page layout

One template renders every run. The page has these parts, in order:

1. Header: the title, a generated subtitle on a comparison only, and the
   section links. The title and the subtitle run as wide as the card below
   them. The subtitle names the comparison in one full sentence, with each
   version's label in quotation marks:
   `This eval compares “<baseline>” (the baseline) with “<candidate>” on N test cases.`
   The author does not write it. A one-version page has no subtitle, because
   the title and the Eval scope block already say what ran.
2. Summary: a card under the visible title "Summary". Its rows, in order: the
   run line (only for a run that is not complete), "Eval scope" (`subject`,
   then each paragraph of `purpose`), the questions, the answers, "What we
   learned" and "Next". The card ends with the next step. Every row of the
   card has the same small uppercase label. The same order holds on a phone.
   From 960 px every row has the same two columns: the label on the left and
   the content on the right, so the card has one label edge and one content
   edge. Below 960 px the label sits above its content. A hairline splits the
   rows. The Eval scope paragraphs sit one under the other at reading width.
   The content column has three text sizes: small (14 px on a 20 px line) for
   the terms, the tile labels and sub-lines and the count line; body (16 px on
   a 24 px line) for Eval scope, What we learned, Next and the failures; lead
   (18 px on a 28 px line) for the questions, the answers and the tile values.
   It has two weights:
   regular for sentences, and semibold for an answer, a tile value, a term, a
   tile label and the count line. A question and its answer have the same size
   and differ by weight alone. With `questions`, each question
   shows on a line of its own at the same size, and the label reads
   "Questions" for two or more, which are numbered; `decision` is then not
   shown. The answer box is the card's one tinted row: a band from edge to edge
   of the card. With `conclusion.answers`, the answers show in that band under
   the questions, numbered the same way, one answer per question; a single
   question has no number. The label then reads "Answers". A number has one
   style in both lists: as large as its text, regular and muted. It hangs to
   the left of the text, so every line of text starts at the content edge; a
   phone indents the two lists instead. "What we learned" shows
   `conclusion.text` as body text. It shows only when the text differs from
   the answer. When `learnings` has two or more items, the row ends with a link
   to Learnings in detail, such as `All 3 learnings` (`Both learnings` for
   two). "Next" is a plain row: the first next step, and a link such as
   `All 3 next steps` (`Both next steps` for two) when there are more. Without
   a next step the card has no Next row. A complete run shows no run line;
   any other run puts it first, with its status in words, and keeps stage,
   budget and plan behind it.
3. Results: first one card, built like the Summary card: the same frame, rows,
   columns, sizes and weights. Its rows, in order: the tiles under the label
   "Key numbers", the "Glossary" row, the outcome strip under the label "Test
   case outcomes", and "Failures". A row without content is left out, so a
   briefing has no tiles and no failures. The "Glossary" row is a short list:
   one line per term, the term on the left and its meaning beside it. It shows
   the author's `terms` first, then the page's own terms, each in a few words.
   The tiles sit two per row, and in one row from 1200 px,
   where each tile is as wide as its text; five tiles go three and two. A term
   and a tile have no rule of their own. The tiles are up to 4
   headline numbers, then the cost tile (described below) and the repair tile
   when they apply. The card holds at most 5 tiles; when both extra tiles
   apply, the last headline number drops.
   The outcome metric's tile is labelled `Passed`, with a value such as `14/16`
   and the sub-label `87.5% of 16 trials`; it says `graded trials` only when
   some planned trials have no grade. A tile whose metric says what it
   measures (`summary`, or a short first sentence of `definition`) carries an
   info icon with that text, the direction in words ("Higher is better." or
   "Lower is better.") and, on a one-arm page, the clauses of the version's
   `summary[].note` that say more than the tile. Every tip shows its parts on
   lines of their own: what the number measures, then the direction in a
   small muted line, then a note only when one adds information. A one-arm tile also names the
   trials without a value, such
   as `1 trial without a value · test case scope-leak`. The repair tile's tip
   says in one sentence why the test cases need repair, then gives one line per
   test case with a case defect, in dataset order, as `ID: cause`. The line
   keeps the first sentence of the cause; a first sentence over 140 characters
   is cut at a word with an ellipsis. A test case that two versions report
   still gets one line. After six lines one more line counts the rest. The
   comparison's time and tokens tile carries a constant tip. The info icon is a
   button named `About <label>`; its tip shows on hover and on keyboard
   focus. Escape hides it while focus stays on the button, or, for a tip that
   the pointer opened, until the pointer leaves the icon. The label's
   last word and the icon never wrap apart. The cells of the outcome strip and
   the count line under them sit 24 px apart. The Failures row lists each
   reviewed failure, case defects first. Its anchor is `#failures`, the target
   of the "Read the cause and action" link in a test case row. A failure's
   `Action:` line and its version name are small. The row has no rules inside:
   space parts one failure from the next.
   After the card come "Quality of the solutions" and "Cost per trial" (plain "Cost" when
   a cost metric is not a per-trial mean), grader agreement, and
   "Totals for the whole run", which a complete run opens with its elapsed
   time, and adds "Cost at API list prices" when `list_price_usd` is
   supplied. On a one-arm page each rate carries a colour bar from green
   (close to the best possible) to red (far from it), and a group with a bar
   has one caption under its heading. A comparison adds the closed "How these
   results were measured" disclosure with the results note and the
   guardrails; a one-arm page shows no results note.
4. Learnings in detail: one card of labelled rows: Learnings (the numbered
   `learnings`), findings, Limits, Next steps. The section renders only when
   one of these rows exists. The summary already shows `text` and the Results
   card shows the failures, so this section repeats neither. The card is built
   like the summary card: the same frame, the same two columns from 960 px
   with the uppercase label on the left, a hairline between rows, and the same
   three text sizes and two weights. The learnings are lead text; the other
   rows are body text; a note is small. Numbers and bullets are muted and hang
   to the left of the text, as in the summary; a phone indents the lists. A
   single limit has no bullet. The nav link reads "Learnings".
5. Test cases: the controls (a failed-only filter with its status line, and
   Expand all and Collapse all; the three need the script), then the test case
   list in groups: "Failed · N", "Not graded · N" and "Passed · N". A failed
   row with a review shows its cause under the title. The opened row shows the
   result, the tags, the input and "Checks that decide a pass" (the test
   case's `expected`).
6. The setup section, on a comparison or a briefing only: each version with its
   changes, and the dataset with its provenance. Its heading is
   "Versions compared" for a comparison and "What will run" for a one-arm
   briefing. A one-arm run that has started has no setup section: the title
   and the Eval scope block say what ran, and one short quiet line under the Test
   cases heading says what the version is (its `changes`, without an entry
   that only names the baseline or the version and its test case count) and
   the runtime, each part of the runtime once, such as
   `Version plain: no skills · Runtime Fictional runner 2.4, model-x high`.
   Without `artifacts` the line also names the revision that produced the result, as
   `Revision fictional release 3`. A valid `revision_url` makes the revision
   a link whose title holds the full revision. The renderer drops a
   repeated entry, a final period, and a part that holds a path or a hash of
   32 or more hex digits, and cuts the line at a word near 160 characters. The
   revision keeps at most half of the line, so a long change list never removes
   it. No fact shows twice. The dataset version and provenance show only in Raw
   results, which also list the revision when `artifacts` link files. Both
   places shorten a revision by one rule: a revision of 12 or more hex
   digits with at least one letter, such as a commit hash, shows its first 8
   characters, and the page drops the rest; the JSON and a link's title keep
   it. A revision of digits only, such as the date stamp `202612031200`, and
   any shorter revision show in full.
7. Raw results, only when `artifacts` link framework files. It lists them and
   holds the import provenance; on a one-arm run that has started it also
   lists the dataset, its provenance and the revision. The nav link follows
   the section.
8. The end of the page: the `Back to the summary` link, and the
   `Read the next steps` link when there are two or more next steps. There is
   no visible footer;
   the source digest and the offline notice are `meta` tags in the head.

A planned run (`run.status` is `planned`) is a briefing. It moves the setup
section directly after the summary, before Results and Learnings in detail, and
shows the guardrails there as an open list, "Rules this eval follows". The
methods disclosure then leaves them out, so the page lists them once. On a
one-arm briefing the setup heading is "What will run". So the first screen
answers what runs, on which test cases, which version is live, which candidates
are compared, and what must not regress. Every other status keeps the order
above.

A one-arm run shows each metric group as a stat grid. A metric that a headline
tile in the Results card shows is not repeated there. Each stat shows its label, its value and a
short coverage line, such as `0 of 16 trials`. Its info icon shows the
metric's `summary` (or a short first sentence of `definition`), the
direction in words ("Higher is better." or "Lower is better.") and, as on a
one-arm tile, the clauses of `summary[].note` that say more than the coverage
line, such as why trials were left out; a clause that only states coverage
stays out. A whole tip holds three sentences at most: the summary keeps room
for the direction, and the note gets the sentences that are left. The fallback
skips a sentence that holds a code word, such as a snake_case name, a file
name or a path. With no summary and no such short sentence there is no icon,
so write a `summary` for every metric. Words that every stat in a group shares, such as
"mean per trial · 16 trials", show once above the grid.

A one-arm page shows a colour scale for each rate: a `percent` or `fraction`
metric whose direction is `higher` or `lower`. A short bar under the value of
each such stat, and in the sub-line of each such headline tile (such as
"Passed"), shows the value and how close the value is to the best possible. In
a tile the bar stands before the words on a wide screen and above them on a
narrow one, so it never adds a row of its own. The bar's length shows
the raw value: 0% is an empty bar and 100% a full one, whatever the direction.
The bar's colour shows the closeness. The best possible is `best_possible`
when supplied; otherwise it is 100% when higher is better and 0% when lower
is better. On the 0 to 100 scale the closeness is value / best when higher is
better and (100 - value) / (100 - best) when lower is better, clamped to 0..1.
The colour names one of five bands: green from 0.95, light green from 0.80,
amber from 0.60, orange from 0.40, and red below 0.40. So 0% of trials timed
out draws an empty bar with a green outline. The five colours differ in
lightness as well as hue, and the outline of the track has the band colour,
so an empty bar still shows its band. In a group with a bar, every value
keeps the bar's row free, so all values share one baseline. Colour is never
the only signal. Visually hidden words name
the band, such as "Fairly close to the best possible.", and a group with a bar
has one caption under its heading: "Colour shows how close each value is to
the best possible: green is close, red is far." Counts, tokens, time, money,
context metrics and unknown values have no bar. A `best_possible` that leaves
no room (0 when higher is better, 100% when lower is better) also gives no bar.
Comparison tables and their difference colours do not change. On a one-arm page the
only disclosure in Results is the grader agreement table's "How to read this
table", when `grader_validation` is supplied. Each run total has a constant
info tooltip that says what it adds up. The "Summed trial time" tip says that
trials ran in parallel only when the summed time is more than the elapsed time
the page shows. The setup and grading overhead row has its own labels, such as
"Setup and grading time", and its own tips. A complete run's totals open with
"Elapsed time", such as `2 h 5 min`, from `run.elapsed_seconds`, when it is
known: "Time on the clock from the start to the end of the run, including
setup and grading." When `budget.max_seconds` is known, the limit stays beside
it as the line `of a 20 min limit`, and the tip adds "The run's time limit
shows under the elapsed time."; an unknown limit adds nothing. When both scopes have values, each row has a caption,
"Trials" or "Setup and grading overhead", and the elapsed time sits in a row
of its own. A
comparison states it once in its totals note, with the limit when it is known. A run with two or more
variants shows a comparison table per group, with a Best possible column only
when a metric in that table supplies a target. A comparison row shows the
metric name, its direction and one value per version. Coverage and notes that
every version shares sit in the "What these numbers mean" disclosure; a cell
keeps only coverage or a note that differs. A comparison keeps this per-group
disclosure and the methods disclosure: a table of several versions needs the
definitions that a one-arm page puts in its tooltips.

Without `headline_metric_ids`, a one-arm run's tiles are the first metric, the
first tokens metric and the first seconds metric. A comparison's tiles are up
to 3 metrics that a candidate measurably changed against the baseline: the
largest regression, then the largest improvement, then the other regressions
and the other improvements, each ranked by the size of the change relative to
the larger of the two values. A metric that any candidate made worse counts as
a regression. The first metric leads only when it changed.
A difference that is unknown, partial or not comparable never picks a tile.
When no metric changed, a comparison uses the one-arm default. A supplied
`headline_metric_ids` always wins. Name it when two changed metrics state the
same fact, such as defects found and defects missed: show one of them, and the
Results table keeps both. A comparison tile puts each version's name above its
value. A count tile adds `over 4 trials each` when every version shares that
count.

The summary shows a "Test cases that need repair" tile only when at least one
case defect exists. Its sub-line links the defects. It says how many test cases
fit, such as `15 of 16 test cases fit`, only when every test case was graded and
every failure has a review; otherwise it says `of 16 test cases` and no fit
count, because a test case with no defect entry is not known to be fit. On a comparison
whose headline numbers hold no time or token metric, the summary adds one tile
with each version's summed trial time and input tokens and the candidate's
difference from the baseline in words. A one-arm run leaves out the
comparison table, the repeated baseline block and any proposed-change wording.
Below 700 px each table row becomes a card, so no value needs sideways scroll.
The section links then sit in one or two rows of equal cells, each at least 44 px
tall, so every link shows without sideways scroll. The links do not stick to
the top; the `Back to the summary` link at the end of the page returns to them.
With scripts off, the controls stay hidden and everything else reads the same.

Light and dark: the page follows the system's light or dark setting. It has
no toggle and no script for it. The light palette is the page as it was before
dark mode. The dark palette puts the same roles on a dark teal-gray page with
lighter cards and lighter accents of the same hues. Print always uses the light
palette. `assets/report.css` holds every colour as a role token on `:root`,
with its dark value in the one `prefers-color-scheme: dark` block. Add a new
colour as a token with both values. Do not write a colour literal in a rule.
Add each new text, ring, fill or meaningful edge, with its background, as a
pair in `tests/test_report_dark.py`. That test checks the WCAG 2.1 contrast of
every pair in both palettes: 4.5:1 for body text, 3:1 for large text and for
an edge, ring or fill that carries meaning.

## Required fields

| Field                          | Meaning                                                                                                                                                    |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `schema_version`               | Integer `1`.                                                                                                                                               |
| `demonstration`                | Explicit boolean. True marks a fictional report demonstration.                                                                                             |
| `title`, `purpose`, `decision` | Nonempty text. For a briefing, name what the eval tests. For results, lead the title with the main findings. Preserve the original question in `decision`. |
| `baseline_id`                  | ID of the current baseline in `variants`.                                                                                                                  |
| `dataset`                      | `name`, `version`, `provenance`, and `cases`.                                                                                                              |
| `metrics`                      | Metric objects with `id`, `label`, `definition`, `unit`, and `direction`.                                                                                  |
| `guardrails`                   | Array of concrete constraints.                                                                                                                             |
| `budget`                       | `status`, `note`, and nullable limits `max_calls`, `max_cost_usd`, `max_seconds`.                                                                          |
| `run`                          | `status`, `phase`, and `elapsed_seconds` (number or explicit null).                                                                                        |
| `variants`                     | Baseline and candidate objects described below.                                                                                                            |

The page heading is `title`. Write it as the run and its main result in plain
words, in about 80 characters. Do not start with `Results:`, and do not use arm
IDs such as `A`. Example: `Baseline model passes 14 of 16 test cases; 1 test case needs
repair` (an interim report). On a one-arm page, when `title` uses the arm's ID of at most 3
characters as a name, the renderer shows a run title instead. That is a title
that starts with `Results:` and the ID, or the ID followed by a verb such as
`solved`, `scored`, `passed`, `failed` or `completed`. The article in
`A faster prompt` and the `A/B` in `A/B test` do not count. A comparison page
always keeps its title. The run title is a sentence: the arm label, the first
headline metric's counts, and the number of case defects in
`conclusion.failures`, for example `Vanilla passed 14 of 16 trials; 1 test case
needs repair`. The outcome metric always reads `passed`, whatever its label.
The title says `graded trials` only when some planned trials have no grade.

The page names each version by one label everywhere: header, tiles, tables,
outcome strip, test case rows and failures. When a label starts with a letter code
ID, such as `A vanilla` for ID `A`, `B2: tuned` for ID `B2` or `A - vanilla`,
the page drops that ID. A letter code ID is one uppercase letter and at most one
digit. A dash joined to the next word, as in `A-Team` or `B-52`, is part of the
name and stays. Other IDs, such as `o3`, `gpt` or `v2`, stay in the label. When two
versions would then share a label, every label stays as supplied. The input
data stays unchanged.

## Optional presentation fields

All of these are optional. A report without them stays valid.

| Field                                | Meaning                                                                                                                                                                                                              |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `subject`                            | 1 to 300 characters: one or two full sentences that say what is under test and what it does, such as the app or skill and its kind of work. Shown first under "Eval scope", before `purpose`.                        |
| `questions`                          | 1 to 4 questions (200 characters each), one question of the decision per item. Shown under "Question" (or "Questions") instead of `decision`, one per line; `decision` stays required for older readers.             |
| `terms`                              | 1 to 6 objects, each `term` (1 to 40 characters) and `meaning` (1 to 160). Shown first in "Glossary". Terms are unique, case ignored; a term the page defines itself is an error.                                    |
| `conclusion.answers`                 | 1 to 4 answers (300 characters each), one per question in `questions`, in the same order. Shown numbered in one box under the questions. Replaces `answer`; `questions` must have the same count.                    |
| `variants[].usage.list_price_usd`    | Nonnegative number or null: what all trials would cost at API list prices, in US dollars. Adds the total "Cost at API list prices". Unknown stays unknown.                                                           |
| `variants[].overhead.list_price_usd` | Nonnegative number or null: what setup and grading would cost at API list prices. Adds "Setup and grading cost at API list prices".                                                                                  |
| `headline_metric_ids`                | 1 to 4 unique IDs from `metrics`: the numbers to show first.                                                                                                                                                         |
| `outcome_metric`                     | ID of the metric that decides pass or fail for each test case. It must be a `percent` or `fraction` metric with `aggregation: "binary_mean"` and direction `higher`. Default: the first metric that meets this rule. |
| `metrics[].group`                    | `quality` or `cost`. Default from the unit: tokens, dollars, time, requests, calls and turns are `cost`; every other unit is `quality`.                                                                              |
| `metrics[].summary`                  | 1 to 160 characters: what the number measures, in plain words, shown in the metric's info tooltip. For a time metric, say what is timed and per what. Default: the first sentence of `definition` when it fits.      |
| `conclusion.learnings`               | 1 to 6 learnings (300 characters each), one point each, shown as a numbered list under "Learnings in detail".                                                                                                        |
| `conclusion.failures`                | One entry per failed test case. See below.                                                                                                                                                                           |
| `conclusion.findings`                | 1 to 6 labelled results, each `label` (40 characters at most, unique) and `text` (480 at most).                                                                                                                      |
| `conclusion.limits`                  | 1 to 5 sentences (240 characters each) on what the run cannot show.                                                                                                                                                  |
| `conclusion.next_steps`              | 1 to 5 actions (200 characters each) that the result supports. Supply at least one for every finished run: without one, the summary has no `Next` row.                                                               |

The outcome metric decides each test case outcome: score `1` is a pass and score `0`
is a fail. The default is the first metric that meets the rule above, so a
lower-is-better rate such as an error rate is never picked. A report with no
such metric has no test case outcomes, and `conclusion.failures` is rejected.
Each row of the outcome strip counts graded test cases only: `3 of 4 pass`, or
`Not graded` when no trial was graded, so an unrun test case never reads as a fail.
A test case whose graded trials all pass while other trials have no grade is not a
pass: it shows "Partly graded · 1 of 2" (graded of planned trials) and counts as
Not graded. A failed graded trial keeps the test case a failure.
An outcome metric with `case_ids` shows test cases outside that list as Not graded.
Hovering over a cell or focusing it with the keyboard shows a tip with the test
case ID, its outcome, its title and, when `conclusion.failures` reviews it, the
cause; no click and no script are needed. On a comparison, a line under the strip
names the review words and the change words; a one-version strip has no caption.
Above 60 test cases each cell is a 24 px square with a glyph only; the cell's tip
and the row it links to show the test case ID. When the strip holds more than 240
cells across its rows, each row sits behind a `Show all N test cases` disclosure,
which works without the script. The failed-only filter writes its state to a
status line next to it, such as `Showing 2 failed of 16 test cases`.
On a page with two or more variants, a candidate's outcome that differs from
the baseline's shows as `Regressed` (passed in the baseline, failed here) or
`Fixed` (failed in the baseline, passed here), in the strip, the test case rows and
the failures list. A case defect never shows as a change. A test case shows a change only
when the Results table reaches a direction for the outcome metric: the metric is
`comparison_eligible`, both versions are complete, every trial completed and graded, the same
trials, and the summaries agree with the saved grades. Otherwise each version keeps its own pass
or fail. The strip uses the table's own comparison, so the two cannot disagree. Each mark has a glyph
and a word, never colour alone. The weight of a mark follows the action it asks
for. A case defect (solid amber) and a regression (solid red with a dark edge)
are filled, because the reader must act on them. A fair failure is a pale red
tint with a red edge, because it needs no action. A pass and a fix are pale
green. In the strip, a test case with no graded trial has a dashed edge. Up to 60
test cases, a strip cell shows the whole test case ID, wrapped onto more lines when it
is long.

Every failure in the Failures row of the Results card has the same shape. The test case title leads,
with the ID link, the mark and, on a comparison, the version behind it on the same
line. The title is semibold and the ID is an ordinary link. The cause follows on
its own line in regular weight, then a small `Action:` line.
Without an `action`, a fair
failure reads `Action: none. The test case is fair and stays.` and a case defect reads
`Action: none supplied.` The "Glossary" row defines each word the page shows. It
adds `Reported check` when a metric or a finding names reported checks. It never
defines a required check, because the test case term already says that checks
decide whether a trial passes. A tile whose metric label names required checks carries the constant note
`Counts required checks only, the checks that decide pass or fail. Reported
checks are counted apart, under Learnings in detail.`; such a stat shows the short
flag `required checks only` under its value. A finding whose label names
reported checks carries the constant note `Reported checks only: they are not
part of the required-check count or the grade.` The renderer never renames a
supplied label.

Each `conclusion.failures` entry has `case_id` (in `dataset.cases`), `kind`,
`cause` (240 characters at most), optional `action` (160 at most), and
`variant_id`. `variant_id` is required when the report has two or more
variants. With one variant it is optional, and when present it must name that
variant. `kind` is `fair-failure` (the test case is sound and the agent failed it)
or `case-defect` (the test case itself is wrong and needs repair). Each entry must
point at a completed trial that scored `0` on the outcome metric. A variant and
test case pair appears once. When any of `learnings`, `failures`, `findings`,
`limits` or `next_steps` is present, `conclusion.text` is at most 600
characters; without them it has no limit.

A `case-defect` failure belongs only in an interim report. Repair each
defective test case and rerun it before you render the final report, so a
final report lists no test case that needs repair.

`run.status` uses the same states as a variant. `phase` states the current stage
in plain language. `elapsed_seconds` is overall elapsed run time, not a sum of
parallel test case durations. A run that is not complete shows it in the run
line beside the total time budget; a complete run shows it as the "Elapsed
time" total in Results. A complete
run requires every variant to be complete. A planned run has only planned
variants and zero or unknown elapsed time.

Optional `results_note` is nonempty text shown once. On a comparison it sits
in the results section's methods disclosure, "How these results were
measured", with the `guardrails`, except on a planned run, where the rules
show openly in the setup section. Only a comparison shows the note: a one-arm
page has no methods disclosure, and the note and the rules stay in the JSON
and in the briefing. A stat's tooltip shows only the metric's `summary` and
its direction, so put each metric's counting rule in its `summary`, in at
most 160 characters. For a comparison, use the note for shared counting rules
or context that applies to every metric, in one or two sentences.
Keep `summary[].note` for caveats specific to one metric and version. Omitted
cell notes render no placeholder. When every version has the same note, or the
same trial coverage, the comparison shows it once in the "What these numbers
mean" disclosure under that metric. A one-arm headline tile adds its note to
its info tooltip only when the note says more than the tile: a clause that
only states coverage, or that repeats the tile's own counts, is left out. A
one-arm stat does not show the note. All notes are escaped as
inert text.

Optional `grader_validation` is a nonempty array with one object per validated
grader or judge: `id`; `grader` and `reference` (nonempty text; `reference`
names the labels the grader was checked against, such as owner labels or a
second labeller); `n` (integer, at least 1); `raw_agreement` and
`majority_floor` (fractions from 0 to 1); and optional, nullable `kappa` (Cohen's
kappa, from -1 to 1), `positive_agreement`, `negative_agreement`,
`positive_label` and `note`. `majority_floor` is the agreement of always
choosing the more common reference label. For two-class labels with `a` items
both label positive, `d` both label negative and `b` and `c` the two kinds of
disagreement, `positive_agreement` is 2a / (2a + b + c) and
`negative_agreement` is 2d / (2d + b + c) (specific agreement). Supplying
either one requires `positive_label`, the label counted as positive, and a
`majority_floor` of at least 0.5. The viewer shows one row per grader in the
results section, with raw agreement beside the floor. It computes none of these
numbers and sets no pass bar. Report the class counts and the confusion matrix
as well; the block holds only this agreement summary.

Optional `conclusion` contains `status`, `text`, optional `answer` or `answers`,
and the optional structured keys in the table above. Status is
`baseline-only`, `improvement`, `regression`, `inconclusive`, or `incomplete`.
`answer` gives a direct answer to `decision`, or to `questions` when supplied,
in one or two sentences. `answers` replaces `answer` when `questions` has
several items: 1 to 4 answers of at most 300 characters, exactly one per
question and in the same order. A report with `answers` must also have
`questions` with the same count, and cannot have `answer`. The viewer
shows the answers in the summary, below the questions.
`text` is the "What we learned" row of the summary. It sums up the run in two
or three sentences. The row shows only when `text` differs from the answer;
with `answers`, it always shows. Without `answer` or `answers`, the answer row
shows `text`, and the summary has no What we learned row. When the row shows
`text` with more than three sentences, the renderer prints a warning and still
writes the page. The first next step follows as the "Next" row.
The viewer never derives either. The numbered `learnings` are the first row of
the "Learnings in detail" card, labelled "Learnings": write
one learning per item, not a paragraph. Then the card shows labelled
rows in a fixed order: each finding in the author's order, Limits, and Next
steps (only with two or more steps; the summary links to it). The failures
(case defects first) are the last row of the Results card. A prose-only
conclusion (a long `text` and no structured keys) still renders, in the
summary. Learnings in detail is left out when it has no row.
The "Glossary" row of the Results card, between the tiles and the outcome
strip, first shows the author's `terms`. Then it defines test case and trial,
and each of these that the page shows: reported check, each failure kind (a
fair failure first, then a case defect), Regressed and Fixed. Each definition
is one or two complete sentences of at most 17 words, so the row stays a quick
reference. A reported check is an extra check:
its result shows as a warning signal and never changes pass or fail.
Put each word that the eval coined into `terms`, at most six. A `meaning`
holds at most 160 characters. A term that the page defines itself, such as
"Trial" or "Fair failure", is a validation error. Still introduce each actor
and each thing that the eval made in the text, where it first appears. Define
any other harness-specific word where it first appears, in `answer`, `text`, a
learning or a finding.

Write `subject` (what is under test, such as the app or skill and the kind of
work it does) and `purpose` (why this run exists and which decision it feeds) so that
a reader who knows nothing sees both in the first screen, under "Eval
scope". Keep that block to at most three paragraphs of at most two sentences
each. `subject` is the first paragraph, and a blank line in `purpose` starts a
new one. For a block past either limit the renderer prints a line that starts
with `render_report: warning:` and still writes the page, so that a report
saved before the limit stays readable. A finished page has no warning. Write
`subject` as one or two full sentences that name the thing under test and say
what it does, such as "The review skill reads one pull request per test case
and reports the defects it finds." A phrase without a verb, such as "The
review skill, on 40 pull requests with three models.", is not a sentence.
Write every text field for that reader:

- Write `purpose` so that its first two sentences say what the eval finds out
  and why that matters, and one sentence says what a later comparison
  compares. Do not write sentences about what the run does not do, such as
  "Nothing is compared in this run."
- Put each question of the decision into `questions`, one question per item,
  and answer each one in `conclusion.answers`, in the same order.
- Write complete sentences with a subject and a verb. Repeat the noun instead
  of "it". Say who does what, such as "the grader scores each trial".
- Make one statement in each sentence. Split a sentence that joins two
  statements with "and" when one of them holds another "and" or "or", such as
  "The eval grades each trial as the agent left the work, and again after the
  check and one note."
- Explain each domain word in plain words the first time it appears, such as
  "burndown endpoint, a report of the work left in a list over time". When the
  explanation needs more than a few words, give it a sentence of its own
  before the sentence that uses the word. Do not hang it on the end of a
  sentence that already makes its statement.
- Name each agent role once, the first time it appears: the trial agent that
  attempts the test case, the reviewer that judges a failure, and the
  challenger that argues the other side. Do the same for every other actor
  and for every thing that the eval made. Before a sentence relies on "two
  readers" or "a drafted document", a sentence says who or what it is and who
  made it, such as "two models read each document that the trial agent
  drafted".
- Use the full name of a thing every time. Do not shorten a name and do not
  invent a short form: when the thing under test is "the review skill's
  second pass", do not call it "the pass" two sentences later. Say which one:
  a bare "the rules" or "the file" makes the reader guess, so write "the
  project's rules in “AGENTS.md”".
- Use one name for one thing. Do not introduce a second name for a word that
  the page defines, such as "A session is one trial". When the reader knows
  the product's own word, such as "Claude Code session", use that word without
  a definition.
- Put a name that the reader must take as one unit in quotation marks: a
  button or menu label, a version's label, a rule's title, a file name. Write
  "the “Tell the agent” button", not "the button Tell the agent".
- Start each learning with what it means and what to do, then give the
  evidence. A fact without a consequence is not a learning.
- Start each failure `cause` with why the trial failed, then add detail. The
  page shows the cause on its own line under the test case title.

Write each metric `label` in plain words that say what is counted, such as
`Trials that timed out`, not a bare word such as `Quality` or `Timed out`.
Give each metric a `summary` of at most 160 characters for its info tooltip;
for a time metric, say what is timed and per what, such as `Time from the
first prompt to the final answer, per trial`. Phrase the labels of one group so
that higher is better, or group the failure counts together, so the reader
does not switch direction inside one row.

Write a test case by its exact ID, such as `scope-leak`, in any prose field:
`decision`, `purpose`, `subject`, `answer`, `text`, `learnings`, finding
`text`, `limits`, `next_steps`, a failure's `cause` and `action`, and
`results_note`. The page links each exact ID to its test case row, and the
click opens the row. Tooltip text is plain, so an ID in a metric `summary`
does not link. The match is case-sensitive and whole-word: a trailing sentence
dot stays outside the link, and an ID inside a longer name stays plain text.
Only an ID with at least one letter links, so the IDs of a dataset numbered
`1` to `28` never turn the counts in the text into links. An ID right after
`=`, `@`, `~`, `?`, `#` or a backslash stays plain, and so does an ID right
after a slash unless a linked ID ends just before that slash. So a web
address, path or query string is not linked, while `scope-leak/tax-id`,
`scope-leak:` and `(scope-leak)` link.

Write the answer so that it agrees with the tiles in the Results card. The reader
compares the two. Follow these rules:

- Write `answer` as the verdict in plain words. Do not repeat a number that a
  tile already shows, and do not contradict the tiles. An answer to a question
  that asks for a number, such as "How many tokens does a trial use?", states
  that number.
- Write one answer per question in `answers`, in the order of `questions`.
  Start each answer with the reply to its question: "Yes", "No", "Mostly yes",
  or the figure asked for.
- In `text`, `learnings` and findings, give each sentence at most one measure.
  When two counts have the same value, name what each one counts.
- Give each number its noun and its group in the same sentence. Write "of the
  84 trials in which the agent had not seen the rules, 54 ended off track",
  not "54 fell to 22 of 84".
- Before you give the result of a part, say how the whole splits into its
  parts, so that the parts add up for the reader: "The agent could read the
  rules in 140 of the 224 trials and not in the other 84."
- When you cite a number that a tile, a stat or the title shows, use the
  same unit and rounding: `1.73M tokens`, not `2.1 million tokens`; `3 min 7 s`,
  not `3 min 7 sec`; `31% more time`, as the time and tokens tile says it.
- Say in plain words who accepted what. Write "a manual review accepted 1 more
  solution", not "an audit accepts". Write "the baseline already solves 14 of
  16, so a new version can gain at most 2", not "leaves little room above it".
- Supply at least one `next_steps` item for a finished run, and at most five.
  The first one shows in the summary as `Next`; without one the page shows
  nothing there.

Bad answer: `15 of the 16 test cases are fit; it solved 14 test cases, and an
audit accepts its solution in 15.` Good answer: `Yes: the baseline is a fair
reference. A manual review accepted 1 more solution than the grade.`

Test the first screen on a reader who has no context from the work. In the
independent design review, give the reviewer only the title, the subtitle,
"Eval scope", the questions, the answers and "What we learned". Ask for every word that the
reviewer cannot explain, every number whose group the reviewer cannot name,
every sentence without a verb and every sentence that the reviewer read
twice. Fix each one in the text before delivery.

The answer box uses green for improvement, red for regression, amber for
inconclusive, blue for baseline-only, and gray for incomplete. Improvement,
Regression, Inconclusive and Incomplete also show a status chip; baseline-only
shows none, because a one-version page is a baseline run and its title and
Eval scope block say what ran. The box holds the answer only. The first next
step has a "Next" row of its own at the end of the summary; without a next
step there is no Next row. A planned briefing can omit the conclusion.
An improvement or baseline-only claim requires a complete run. Baseline-only
also requires exactly one variant with completed trial evidence. Improvement or
regression requires completed trial evidence for the baseline and at least one
candidate, with a shared measured metric marked `comparison_eligible`. The metric
needs matching completed test case/trial keys and a supported summary. Improvement
requires the full applicable trial sets to match, with all applicable metric grades present. A regression
can use a measured matching subset in a partial run that stopped early.
Count-based claims require positive matching denominators. Both sides must have
exactly the same graded test case/trial keys for the supporting metric;
one-sided extra grades cannot support the claim. These checks prevent empty or
unpaired comparison claims. Improvement also needs at least one supported metric
that improved; regression needs at least one that worsened. Equal or opposite
results cannot support that direction. The checks use exact derived rates, not
rounded display values. The author still owns the interpretation, tradeoffs,
cohort comparability, and statistical support; the renderer does not select a winner.

IDs contain letters, digits, underscores, periods or hyphens. They start with a
letter or digit and have at most 80 characters. IDs are unique within their
collection. References must resolve. All text remains inert text, except the optional
artifact and revision links described below. The renderer reads file contents only
from the selected JSON and bundled CSS. It resolves local evidence paths and
compares file identities to prevent output collisions. It does not fetch linked
URLs or read linked file contents. The output is one HTML file at the selected path.

Each test case has `id`, `title`, `input`, `expected`, and optional `tags` (text array).
Tags are internal labels, such as `group: hard`: the collapsed test case row
shows none, and the opened row lists every tag.
Include enough input and enough of the checks that decide a pass (`expected`) for
the reader to inspect the test case.
Only include data the reader is authorized to see. This viewer has no separate
access boundary for sealed test cases or private gold labels.

Optional `artifacts` is an array of `{ "label": "Test case details", "path": "results.html" }`.
Only plain filenames in the report directory are accepted. Allowed extensions
are `html`, `json`, `jsonl`, and `txt`. URLs, directory components, and active
schemes are rejected. The operator supplies the files and controls their
contents. A link does not certify that its target is safe or network-free.
The importer omits an automatic native JSON link unless it has a safe sibling
filename; an invalid explicit `--details` filename still fails validation.
Optional `source` records import provenance as inert JSON text. The page
shows it only inside Raw results, so a report without `artifacts` does not
show it.

Metric direction is `higher`, `lower`, or `context`. `comparison_eligible`
defaults to false. Set it true only when the same rubric, scope, and aggregation
make the metric comparable. Directional color also requires complete paired
applicable test case/trial sets, all applicable grades present, and equal positive summary denominators.
The baseline stays first across quality and resource tables. Incomplete or
unknown measurements stay neutral. Colors describe differences, not significance.
`unit` is descriptive text;
`percent` and `fraction` additionally validate rate ranges and consistency with
supplied counts. Set `aggregation: "binary_mean"` only when the rate is the mean
of saved binary trial grades. Its numerator must equal their sum, and its
denominator must equal their count. Supplied rates may differ from the validated
ratio by at most 0.051 percentage points or 0.00051 for fractions. The renderer
displays the ratio derived from those counts, so accepted source rounding cannot
create different displayed values for equal rates. Percent values show one
decimal place and fractions two; tokens show as K or M, and seconds as minutes
and seconds. Dollars always show two places, so a whole amount reads `$1.00`
next to `$1.46`. An amount under one cent reads `< $0.01`, and an amount of
$1,000 or more shows whole dollars. The exact value is in each number's hover
title. A comparison row and a headline tile add places when rounding would hide a
difference between versions, up to every digit of the stored value, so two
different values never read the same. A seconds metric drops a trailing `(seconds)`,
`(sec)` or `(s)` from its label, because its value already reads as time. A
per-trial mean (`aggregation` `mean_per_trial`, `mean_per_trial_that_ran` or
`mean_per_completed_trial`) says "mean per trial" in its tile and its stat, and a label
such as `Total tokens` on a per-trial mean shows as `Tokens per trial`. Any other
aggregation, such as `mean_per_request`, keeps its label and no "per trial" words. Time
rounds before it splits into hours, minutes and seconds, so it never reads
`60 s`. Every finite value the schema accepts formats, however large. A value
of at least 10^15 in size (one million hours for time, one million percent for a percent
value or a difference), positive or negative, shows as a power of ten, such as `2.8 × 10²⁶ h`, so no
number runs wider than its box; the hover title keeps the exact value. The grader
agreement table keeps two percent places.
Measured binary means require both numerator and denominator, even when comparison
is disabled or no conclusion is supplied. Directional comparisons use the derived
rate, so rounding cannot create a difference.
Supplied binary-rate counts must match the saved grades even when the rate is unknown.
Unknown or custom rate aggregations remain neutral and cannot support comparative
conclusions. They are not silently treated as test case averages. Every measured count
summary must equal the sum of saved count grades, including in incomplete reports.
Count summaries must omit `numerator` or set it to null; counts are totals, not rates.
A supplied count denominator must count completed trials with a nonnull grade for
that metric, even when the total is unknown or omitted. A planned summary can
supply zero graded trials. This denominator does not count labeled defects.
The renderer shows it as "Sum over N graded trials"; a one-arm stat drops
"graded" when every planned trial has a grade. Count
totals can exceed the number of graded trials.
For a metric that applies to only some test cases, supply `case_ids` as a nonempty,
unique subset of the dataset test case IDs. Omit this field when the metric applies
to every test case. Scores outside that subset must be absent or null, not zero.
Summary counts and paired comparisons use only the declared test cases. A
headline tile of such a metric says `applies to 1 of 4 test cases`. Every
applicable test case/trial still needs a grade for a directional comparison.
Declaring a subset does not make an incomplete run complete or change its
planned trial count. State the subset in the metric definition so readers can
see what the score covers.
Missing count coverage stays unknown and cannot establish a directional comparison.
A missing or null summary value remains unknown; validation does not invent one. A headline tile
and the Results table leave a rate unknown when its value is null, even if it carries counts. Only a
`binary_mean` in the exact unit `percent` or `fraction` shows counts as graded trials and derives its
rate from them. A count, or a per-trial mean, also names its denominator as trials. Any other unit or
aggregation shows its supplied value and its numerator and denominator as `n / d` or `Denominator: d`,
never as a trial count. For other units, the runner owns the aggregation definition.

Optional `best_possible` supplies the ideal score for the full planned dataset
and repetitions. Supply `best_possible_note` to explain its basis. For example,
10 known bugs with one trial each gives a best possible found count of 10;
zero is best for false findings. This is separate from the graded-trial
denominator. Repeated finding counts need a target for all planned repetitions.
Do not derive it from the highest observed score or treat it as a passing
threshold. Define it with the rubric before execution. Missing or null values
display as unknown. Numbers must be finite; count targets must be nonnegative
integers, and rate targets must fit their unit. The renderer does not attest
the target against the dataset or use it to grade or select a winner. A
one-arm page uses it only as the end of its colour scale and does not show
the number; a comparison table
shows a Best possible column only when a metric in that table supplies one. Run
totals have no Best possible column.

## Variants and saved results

Each variant has:

- `id`, `label`, `revision`: exact source revision or an explicitly described
  unavailable revision. A baseline claim needs a verified revision, not a branch
  name. The renderer requires text but cannot verify Git identity.
  `label` supplies the quality and resource column headers and the version-card
  heading. For model comparisons, include model name, version and effort, such
  as `Model A 2.1 medium` or `Model B 1.4 high`. Keep the same label in test case views.
- Optional `revision_url`: an HTTPS source link or a plain sibling artifact
  filename, with the same extensions as `artifacts`. Always supply a verified
  link for a real Git commit. For a local-only commit, link a saved source or
  patch artifact. Never invent repository URLs for fictional revisions. A
  revision of 12 or more hex digits with at least one letter, such as a Git
  hash, displays as its first 8 characters on the report and the history page;
  the full value remains in the JSON and link title. The renderer permits HTTPS links without
  credentials on the default HTTPS port. It does not fetch or attest targets.
- Optional `runtime`: model, effort and relevant runner identity as text.
  Keep it concise, for example `Runner 1.2.0 · model-b-1.4 high · fast`.
  Put configuration and verification details in the linked raw results.
- `changes`: a text array describing differences from the baseline.
- `status`: `planned`, `running`, `complete`, `incomplete`, or `failed`.
- `planned`, `completed`: nonnegative integer trial counts. A complete variant
  requires a positive planned count and saved completed evidence; zero trials
  cannot establish completion.
- `summary`: metric objects with `metric_id`, nullable `value`, nullable integer
  `numerator` and `denominator`, and optional `note`.
- `results`: saved trial objects.
- Optional `usage` and `overhead`: resource objects described below.

A trial has `case_id`, `trial` (integer starting at 1), `status`, optional `scores`
(metric ID to finite number or null), optional `evidence`, and optional `note`.
The page never shows `evidence` or `note`: they can hold a provider's raw response,
which stays in the framework export. A test case row lists each trial's status and grade only.
Trial status is `pending`, `running`, `completed`, `error`, or `skipped`.
Test case/trial pairs must be unique within a variant. Scores belong to completed
trials. A scored model failure is a completed trial with an appropriate score;
a provider error is an error trial with unknown scores.

`completed` must equal the count of completed saved trial rows. A `complete`
variant must have exactly `planned` completed trials and no pending, error or
skipped rows. It must cover every declared dataset test case at least once.
A completed trial can still have an unknown metric. Execution
completion does not imply all metrics were measured. Use `incomplete` or
`failed` when expected measurements could not run. A `planned` variant has no
saved results and no measured summary values.

If all planned work finished but source evidence cannot settle a judgment, keep
that metric unknown and explain the missing evidence. Do not label execution
unfinished solely because an assessment remains uncertain. Use `run.phase` to
state what finished and `conclusion` to state what the evidence can support.
Preserve the frozen grading rules and original records when correcting status.
Resolve metrics independently. When every known-root match is settled, report
known bugs found and missed even if a separate claim remains unresolved. A
count of confirmed findings and a count of unresolved claims can both be known.
Label confirmed-only counts explicitly; they are not eventual totals. Record a
new grading version when this changes an existing aggregation rule. The renderer
does not perform that reassessment or infer counts from prose.

Every summary is supplied by the runner. Declared binary means display the rate
derived from validated counts; the supplied JSON remains unchanged. Numerators
cannot exceed denominators.
A zero denominator requires an unknown score. Partial summaries must identify
their scored denominator and explain exclusions in `note`. The renderer does
not infer comparable scope or derive confidence intervals.

## Resources and unknown values

Both `usage` (evaluated system) and `overhead` (evaluation and grading) accept
nullable `input_tokens`, `cached_input_tokens`, `output_tokens`, `seconds`,
`cost_usd` and `list_price_usd`. Run totals ("Totals for the whole run") in the results section show time (as
"Summed trial time") and tokens; for a run that is not complete, the run line
shows wall-clock time for the whole run, and a complete run shows it as the
"Elapsed time" total. On a comparison they form a table, and a scope with no value in any version
shows one "Not recorded." row. A one-arm run shows the totals as a stat
row, each total with an info tooltip that says what it adds up, and a scope
with no value is a subtitle under the "Totals for the whole run" heading, such as
"Setup and grading overhead: not recorded." or "Trials: not recorded."
On a comparison, each candidate cell names its difference from the baseline
with an arrow and words, such as "Worse · 31% more than baseline". More time
or tokens in the trials counts as worse. Cached input and eval
setup differences stay neutral. An unknown candidate value reads Unknown, and
when only the baseline value is unknown the cell says "Difference unknown";
neither computes a difference. When the candidate or the baseline
is not complete, a trial did not complete, or the two hold different test case and
trial keys, the cell says "Not comparable" and why, with no number and no
Better or Worse. The time and tokens tile follows the same rule.
`list_price_usd` is what the work would cost at API list prices, in US dollars,
as a proxy for spend when the runs use a subscription. When a version supplies
it, the totals add "Cost at API list prices" (or "Setup and grading cost at API
list prices") in the dollar format, such as `$41.00`, with the tip "What all
trials would cost at API list prices." and "Lower is better."; on a comparison
a higher trial price counts as worse, and the overhead price stays neutral.
The legacy `cost_usd` field remains accepted but is not displayed. Use the
framework billing artifact when actual API charges matter. Input tokens include the cached subset. Never add the subset again.
Include retries in the responsible scope. Explain the time basis in the budget
note or metric notes. Parallel per-test-case durations are not elapsed run time.

Omitted resource fields and JSON null render as **Unknown**. Zero renders as
zero. Nonfinite numbers, scores outside the supported floating-point range,
negative counts/resources and booleans in numeric fields are invalid. Unknown scores do not become failures. The total budget
applies across variants and overhead; the viewer displays but does not enforce
it. Failed validation returns exit 1 without replacing the output file.
Both CLIs reject output paths that refer to input or linked local evidence files,
including hard links.

For the Promptfoo importer, preserve original measurements before the framework
normalizes them. Put subject usage in `response.metadata.evalCreator.usage` and
grader usage in `row.metadata.evalCreator.graderUsage`. These objects accept
`prompt`, `completion`, `cached`, optional `latencyMs`, and optional `cost`.
Each omitted field remains unknown; an explicit zero is a measurement. The
importer does not fall back to native `tokenUsage`, `tokensUsed`, latency, or
cost aggregates, because normalization can insert zeros. This convention
preserves declared coverage; it does not prove that child agents or retries
were included.

## Import a Promptfoo export

The bundled importer supports the tested 0.123.1 JSON export shape. It is an
adapter, not a runner or grader. Use a repository-pinned compatible Promptfoo
installation. The example below only replays fictional saved outputs. It never
loads a model provider or an LLM grader.

Keep all generated files outside this skill. For example, after creating an
artifact directory, run the installed framework with the bundled configuration:

```sh
PROMPTFOO_CONFIG_DIR=/tmp/eval-demo-state \
PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 \
PROMPTFOO_DISABLE_SHARING=1 \
  promptfoo eval -c <skill-dir>/examples/promptfoo/promptfooconfig.cjs \
  --no-share --output /tmp/eval-demo/promptfoo-results.json \
  --output /tmp/eval-demo/promptfoo-results.html

python3 <skill-dir>/scripts/import_promptfoo.py \
  --input /tmp/eval-demo/promptfoo-results.json \
  --brief <skill-dir>/examples/review-demo.json \
  --details promptfoo-results.html --output /tmp/eval-demo/summary.json

python3 <skill-dir>/scripts/render_report.py \
  --input /tmp/eval-demo/summary.json --output /tmp/eval-demo/summary.html
```

The fictional comparison has two expected assertion failures, so Promptfoo exits
100 after exporting results. This is not a failed adapter check. The imported
summary deliberately has no adoption verdict. Read the test case results and record
a supported conclusion separately. Replay time does not establish the original
campaign time. Unknown overhead remains unknown.

The brief supplies version identity, dataset, metric definitions, and planned
trial counts. Exact provider labels bind variants. Exact named-score keys bind
metric labels. Each test supplies `metadata.case_id` or `vars.case_id`. Its
exported `vars.input` must exactly equal the frozen test case `input`, including
whitespace. A matching ID or metadata copy alone cannot establish input identity. Repeated
trials should supply an explicit zero-based `repeatIndex` in saved metadata.
For Promptfoo 0.123.1 only, a missing index can use persisted `testIdx` with
explicit ordered `config.tests`, one unique frozen test case/input per test, scalar
merged variables, and a uniform repeat count. The importer checks all row
identities and any explicit indices. It rejects unknown versions, variable
expansion, and ambiguous maps. It never infers repeats from output order.
Freeze the brief before the run and bind it through
`config.metadata.evalCreator.brief_sha256` as `sha256:` followed by the exact
file-byte SHA-256 hex digest, as the example does. The prefix prevents this
public fingerprint from being redacted as a secret by the tested exporter. A matching marker
proves the export declares that brief; it does not prove the workflow ran.

Only nonnegative integer count sums and binary trial rates (`percent` or
`fraction`) are supported. The importer marks these rates `aggregation: "binary_mean"`
and rejects a conflicting rate aggregation declaration. Each named score needs exactly one direct contribution
in `gradingResult.componentResults`, with an omitted or numeric `1` assertion
weight and a matching value. Missing, nested, weighted, or multiple contributions
are rejected. An aggregate weight of one alone does not establish raw counts.
Counts use graded-trial denominators, not defect
recall denominators. Unsupported metrics need a narrowly scoped adapter in the
owning repo. Repeated count scores represent finding events across trials, not
unique defects across the dataset. Update the metric definition and frozen brief
when repetitions change its meaning; this importer does not deduplicate roots.
Metric `case_ids` limits summary coverage to those test cases and every planned
repetition. Scores outside that scope stay absent or null. Missing applicable
grades, missing trials, and infrastructure errors keep the
comparison incomplete. The importer clears old summary values and conclusions;
it never copies Promptfoo's overall pass badge into a correctness claim.

The CLI telemetry flag does not block native-viewer analytics. For private data,
use inspected static exports or verify network containment first. See
[framework limits](frameworks.md) for the pinned evidence and live-pilot gaps.
