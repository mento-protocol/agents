# Fork first publication

How `ship-pr` opens a PR from a fork checkout to its parent repository. Read it
only when the user, or a trusted standing rule, says to publish this change from
a fork (for example, an upstream project that takes contributions as fork PRs),
or when `resolve` refuses an unsupported cross-repository first publication and
that rule applies. Never pick fork mode because the remotes look like a fork.

## Preconditions

- `origin` is the fork: a canonical GitHub URL, the same repository for fetch
  and push, owned by the authenticated `gh` user, and a GitHub fork of the base.
- One other remote, for example `upstream`, serves the base repository through
  a canonical URL. Add it as a new remote if it is missing. Never edit
  `origin`, and never add an `insteadOf` or a proxy to make a check pass.
- The branch is neither the base's default branch nor the fork's, and tracks
  nothing in the base. Create it with `--no-track`, or run
  `git branch --unset-upstream`, before `resolve`.

## Gates on a fork checkout

`pin` refuses cross-repository work, so the repository-local gates, adapters and
closeout reviews that need it cannot run. Report each one on its own `Not run:`
line with that cause. A fork request or standing rule chooses where to publish;
it does not accept that gap. Publish only when the user accepts the specific
gap, as §0 requires, and stop when a required verification depends on a gate that
cannot run and no one with that authority accepted it. A not-run gate is never a
pass, and the base repository's CI on the PR stays required for readiness.

## Body

The body follows the base repository's pull request template, not the fork's.
`publish.md` covers this: `## tl;dr` first, then the template's sections in
order, the 🚪 **Door** and 💥 **Blast Radius** bullets in `## Risk` or the
template's own risk section, and the bold-labelled validation bullets. A guard
on `gh pr create --repo <base>` reads the base repository's template.

## Publish

```text
repo-trust-preflight.sh resolve --fork-of <BASE_REPO> --state <file> [--base <branch>]
repo-trust-preflight.sh push --state <file> --set-upstream
gh pr create --repo <BASE_REPO> --base <BASE_REF> --head <PR_HEAD> --title <title> --body-file <body>
repo-trust-preflight.sh published --state <file> --pr <N>
```

`resolve --fork-of` checks the preconditions above and prints `PR_HEAD`
(`<fork owner>:<branch>`) and `HEAD_OID`. It refuses a `--pr` whose head is not
origin's repository. When it binds an open PR for that head (`PR_STATE=OPEN`),
skip `gh pr create` and follow "Later updates". With no upstream on the branch,
an open PR for the same branch name makes `resolve` refuse and ask for `--pr`:
check that PR's head is `PR_HEAD`, then resolve with `--pr <N>`. `push` pushes
`HEAD_OID` only while HEAD still equals it, and only to `origin`, after
re-checking its canonical push URL. It never pushes to the base repository and
never force-pushes.

Name the base on every later `gh pr` command (`--repo <BASE_REPO>` or the PR's
URL), including the §5 draft check and `gh pr ready`: in a fork checkout a bare
PR number can resolve against the fork.

Keep maintainer edits on: do not pass `--no-maintainer-edit` or `--draft`.
After a REST create, pass `-F maintainer_can_modify=true` in the same call.
`published` refuses a fork PR whose `maintainerCanModify` is false. Fix the
setting in the PR's sidebar or with `gh api -X PATCH repos/<BASE_REPO>/pulls/<N>
-F maintainer_can_modify=true`, then run `published` again. The failed-create
lookup in §5 uses the same `<fork owner>:<branch>` head.

## Later updates

Keep passing `--fork-of <BASE_REPO>` on every later `resolve`, with `--pr <N>`
or once the branch tracks `origin/<branch>`, then `push --state <file>` and
`published --state <file>`. With `--fork-of`, `resolve` binds the open PR as a
cross-repository head and keeps the fork checks, and `published` re-checks
maintainer edits. Without it the PR still binds, but `published` skips that
check. Hand the follow-through (`babysit-pr`) the PR's URL, not a bare number:
in a fork checkout a bare number can resolve against the fork. It watches the
base repository's checks and review threads. Adapters that need `pin` stay not
run.
