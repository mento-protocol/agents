# Exact bot feedback formats

The predicates recognize complete informational bodies, not review outcomes:

- Codex review containers permit one exact leading `codex-review-receipt:v1`
  marker. The full normalized boilerplate must still match. The paired
  address-feedback inventory uses the same body rule and its own Codex-author
  join. Inline findings, direct dispositions, thread resolution and sign-offs
  remain independent. A container on an old revision is not a current approval.
- A claude-code-action review summary is free-form model text, so it has no
  full-body shape. It is informational only when it comes from exactly
  `github-actions[bot]` or exactly `claude[bot]`, starts with the action's
  `**Claude finished @<login>'s task in <time>** —— [View job](<run URL>)`
  header and a `---` rule, followed by the one line
  `Review result: LGTM, no findings` and nothing else. The action posts as
  `github-actions[bot]` when its workflow passes the Actions `GITHUB_TOKEN`,
  and as `claude[bot]` when it runs with the Claude GitHub App token; it
  writes the same body in both cases. Any other author keeps it actionable. A
  checklist, a heading, analysis prose or a roll-up keeps it actionable. The repository's review prompt asks for that line on a clean review only;
  a repository whose prompt does not ask for it keeps every summary actionable.
- A claude-code-action failure notice has a fixed shape too: the header
  `**Claude encountered an error**` (when the action has timing, the header reads
  `**Claude encountered an error after <time>**`), one space, then
  `—— [View job](<run URL>)`, a `---` rule,
  and the sentence `I'll analyze this and get back to you.` It is informational
  only when it comes from exactly `github-actions[bot]` or exactly `claude[bot]`,
  has that whole body, and a clean pass (the bullet above) from the same full run
  URL, repository and run ID, is posted after it. The action retries inside one run, so a first
  attempt can fail and a later attempt in the same run can pass. Any other error
  text, author or run URL stays actionable, and so does a notice that no later
  clean pass from its run supersedes.

Unknown versions, malformed markers, extra prose and mixed findings remain
feedback. `tests/exact-feedback-formats_test.py` exercises the captured Codex
container and a captured Claude summary through production consumers offline. Existing poller and paired
inventory suites cover unresolved, unanswered, reopened and dispositioned
inline findings.

These source tests do not establish live PR readiness or reviewer requirements.
