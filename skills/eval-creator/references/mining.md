# Mine test cases from past work

Read this when the behavior under test already ran on real work, such as code
review on merged pull requests, and you need hard test cases with an answer key.
Mined test cases come before synthetic ones: their inputs are real and their
labels have a recorded correction behind them.

The method below comes from one pilot on an agent-operations repository. That
pilot read 775 merged PRs, built 59 packets and picked 7 hard test cases by
hand. A packet is one PR's pinned commits and its labelled review threads,
before an LLM classifies them. It then used them to compare a review skill with and without a second
model. The numbers in this document come from that pilot. They show where the
method fails. They are not rates for other repositories.

## What counts as a label

A label is a review thread that a later change proved right:

- A reviewer posted the thread on the PR. The reviewer is a bot or a person
  you name as a label source. The PR author's own threads never count.
- The PR author replied in the thread.
- A later commit of the PR itself changed the thread's path. A merge of the
  base branch into the PR does not count: it can change the path without
  fixing anything.
- No follow-up change to the path was reverted. When a later commit exactly
  undoes an earlier one on that path, the thread
  is excluded with the reason "a change to the path was reverted later", even
  when other edits in the same file survive: which edit fixed the thread is
  then unknown. The classifier also sees the net change from the reviewed
  commit to the merged head before the fix commits, so a partial revert
  shows as unfixed. An exact undo restores the same text at the same place,
  followed through the commits between the two. Whitespace and the final
  newline count. A fix that only changed the file mode, such as the executable
  bit, is undone when that mode comes back. Repeated lines can hide an undo:
  when a commit in between adds a copy of the fixed lines, or repeats the line
  after a deleted one, the thread can stay, and only the net change shows it.

The two conditions together filter well. In the pilot the classifier marked 185
of the 189 threads in the built packets as real and fixed. A thread the author declined, or one that
no later commit touched, is not a defect. Keep it in `excluded_threads`: it is
a candidate negative control and evidence for an unmatched finding.

When two reviewers report one root cause, the test case has one defect with
both sources in `found_by`, not two defects. The classifier marks the later
thread with `duplicate_of`.

Treat every mined answer key as **partial**. It holds only what earlier
reviewers posted. Report recall on the labelled subset. A finding the key does
not list is an unresolved claim, not a false positive
([methodology](methodology.md#handle-incomplete-labels-and-new-findings)).

## Pin each test case

Each test case records three commits:

- `base_sha`: the parent of the PR's first commit.
- `prefix_head_sha`: the first commit the label sources reviewed, which is the
  change before any fix. The subject reviews `base_sha..prefix_head_sha`.
- `final_head_sha`: the merged head. The grader reads
  `prefix_head_sha..final_head_sha` to see how each defect was fixed.

Drop a PR when one of these commits is missing from the local clone, when a
merge commit comes before the reviewed commit, or when no commit follows it.
`fetch` reads at most 100 commits and 100 review threads per PR, and 50
comments per thread; a longer PR is marked truncated and dropped.

The pre-fix head is the earliest commit, in PR order, that a label source
reviewed. Labelled threads posted on another commit are kept in
`excluded_threads` with the reason "posted on another commit".
Force-pushes remove reviewed commits: in the pilot, 44 of 154 PRs failed for
that reason. Fetch PR heads into the clone first, for example with
`git fetch origin '+refs/pull/*/head:refs/remotes/origin/pr/*'`.

## Run the steps

`scripts/mine_review_cases.py` runs each step separately and writes a file
a person can read. It needs `gh` with read access for `fetch` and a local
clone for `build`.

`classify` sends each packet's PR title, review comments, replies and fix diffs
to the command you give it. Read access to the PRs is not permission to send
them to a model provider. Before you name a hosted model, confirm that the
owner approved sending this repository's content to that provider. Its calls
count toward the eval's approved allowance; `--budget-seconds` bounds them.

```sh
S=<skill-dir>/scripts/mine_review_cases.py
python3 $S fetch --repo owner/name --since 2026-01-01 --until 2026-03-31 \
  --out mined/fetched.json
python3 $S build --input mined/fetched.json --repo-dir ~/code/name \
  --label-source review-bot-login=review-bot --human-source human \
  --severities P0,P1,P2 --min-lines 250 --max-lines 2500 \
  --out mined/packets.jsonl
python3 $S classify --input mined/packets.jsonl --out-dir mined/classified \
  --budget-seconds 900 --command "<llm cli that reads stdin and prints JSON>"
python3 $S select --input mined/packets.jsonl --classified-dir mined/classified \
  --min-hard 6 --out mined/shortlist.jsonl
python3 $S by-source --cases approved.jsonl --plan plan.jsonl --grades grades.jsonl
```

- `mine_review_cases.py fetch` reads merged PRs in the date window, with their
  review threads and commits. GitHub search returns at most 1,000 PRs, so the
  step stops and asks for a narrower window above that. A PR whose lists the
  API truncated is marked and later dropped.
- `mine_review_cases.py build` applies the label rule and the pins above. Each
  `--label-source LOGIN=SOURCE` names a reviewer login and the source name the
  results report; a trailing `[bot]` on the login is ignored. `--human-source`
  also counts other human reviewers. `--severities` keeps only threads
  from reviewers matched by `--label-source` with a matching badge, such as
  `P1`. Human threads matched only by `--human-source` rarely carry a badge,
  so the filter does not apply to them, even when a named reviewer reports
  under the same source name. It
  prints a funnel that says why each dropped PR was dropped. A net change longer
  than `--diff-cap` keeps the hunks nearest to the thread's line, not the top
  of the file: a cut that drops the fix makes the classifier answer "unclear".
  A thread on a deleted line, and a file that an older `fetch` wrote without
  the side of each thread, still get the top of the diff. Run `fetch` again
  for such a file.
- `mine_review_cases.py classify` sends one prompt per packet to `--command`
  and saves the parsed verdict and difficulty for each thread. Its rubric
  makes the net change at the merged head decide whether a finding was
  fixed; an author's reply alone is not proof. Run a command
  with no tools and no repository context. A malformed answer is saved as an
  error, not as a guess. Each call runs in its own process group, which is
  killed at the call's timeout. The run stops starting calls when the shared
  budget runs out and exits 1 with the packets it left. Ctrl-C or SIGTERM to
  the mining process also kills the active call's process group. A descendant that
  starts its own session escapes that cleanup; for such a command, use the
  [process supervisor](process-supervision.md). Each record is written to a
  temporary file and then renamed into place, so a stopped run leaves no
  partial record. It stores a hash of its prompt and the classifier command. A rerun skips a packet only when both
  match, so a packet rebuilt with other threads, or a run with another
  command, is classified again. `select` ignores a stale record and warns when
  the records come from more than one command. A real-fixed finding without a
  root cause is an error. A fix diff with bytes that are not UTF-8 is sent
  with each such byte replaced by U+FFFD; the run logs the count on stderr
  and the record keeps it as `replaced_bytes`.
- `mine_review_cases.py select` keeps threads the classifier marked
  real-fixed and shortlists test cases that are hard: at least two labels, two
  of them medium or hard, and one of them hard. It exits with status 3 when
  fewer than `--min-hard` qualify.
- `mine_review_cases.py by-source` prints recall per label source and version
  over the approved test cases. Give it the planned trial grid with `--plan`,
  one row per planned trial: `version`, `case_id` and `trial`. Every version
  must plan every approved test case with the same number of trials, because
  pooled recall weights each test case by its trials. Give it one grade row per trial and
  defect: `case_id`, `version`, `trial`, `defect_id` and `verdict` (found,
  partial or missed; partial counts 0.5). The plan sets the denominator. A
  cell where a planned trial left a defect ungraded reads "incomplete", each
  planned trial without any grade row is named as skipped, and the command
  exits 1, because that recall would not be comparable. A duplicate row, or a
  grade for an unplanned trial, is an error.

## Choose the final set

The shortlist has `status: proposed`. A person picks the final set and sets
`status: approved`; the script never does. Pick for spread across areas, for a
size the subject can review within the trial limit, and for enough labels per
test case. Record why each test case was chosen and why others were not.

Set the minimum number of hard test cases from the decision before you look at
the shortlist. When fewer qualify, do not pad the set with easy test cases:
they dilute the comparison toward ties. Widen the date window, add a label
source, or lower the minimum as a recorded decision.

Do not trust a single LLM call for difficulty. In the pilot, 53 of 59 packets
came back "hard". The number of labels, the per-label difficulty and the size
of the change sorted the packets better. `select` prints the difficulty spread;
check it before you use it.

Negative controls can come from the same source, but a mined control is
unverified until a person checks it. A revision after the fix, or a PR whose
threads were all declined, can still hold real defects: a declined thread may
be deferred, and an unchanged path may have been fixed elsewhere. Check the
pinned revision before you use it as a case where "no defect" is correct, and
record who checked it.

## Report the label bias

The answer key inherits the reviewers that posted it. A version that shares a
model family with a label source may find that source's labels because it
agrees with that source, not because the labels are easy. In the pilot, 19 of
30 labels came from one bot, and the version that ran the same model family
gained most on that bot's labels. Run `mine_review_cases.py by-source` and put
recall by label source in the results whenever a version shares a model family
with a source. Say in the limits which sources produced the key.

Known limitation: a defect that two sources reported counts once, in a
combined row such as `bot-a+bot-b`, not in each source's own row. The row for
one source therefore omits the defects it shared, and can be missing when all
its defects were shared. Read the combined rows with each source's row, or
count shared defects per source by hand before you draw a bias conclusion.

## Transcripts are optional

Linking a PR to the agent session that wrote it adds context: the request, the
tools the agent used, and the corrections the user made. In the pilot, a text
search linked only 2 of 7 test cases to a session. Do not make a transcript a
requirement for a test case. Link only by recorded identifiers, such as a PR
number or a head SHA stored next to the session key when the PR was opened.
Pass those records to `build --transcripts` as JSONL rows with a `ref` and
either a `head_sha` or both `repo` (`owner/name`) and `pr`. A test case without a link stays usable.

## Keep the key away from the subject

The packets and the shortlist contain the answer key. Store them outside the
subject's checkout and follow the isolation rules in the entry skill. Give the
subject a fresh checkout at `prefix_head_sha`, and do not give it the
later commits.
