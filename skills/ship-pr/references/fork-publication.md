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
line with that cause. The explicit fork request or standing rule accepts this gap
for publication. It does not turn a not-run gate into a pass, and the base
repository's CI on the PR stays required for readiness.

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
(`<fork owner>:<branch>`) and `HEAD_OID`. It still finds an open PR for that
head first and binds it instead of creating another one. `push` refuses when
HEAD moved since `resolve`, and pushes only to `origin`, after re-checking its
canonical push URL. `push` never pushes to the base repository and never
force-pushes.

Keep maintainer edits on: do not pass `--no-maintainer-edit` or `--draft`.
After a REST create, pass `-F maintainer_can_modify=true` in the same call.
`published` refuses a fork PR whose `maintainerCanModify` is false. Fix the
setting in the PR's sidebar or with `gh api -X PATCH repos/<BASE_REPO>/pulls/<N>
-F maintainer_can_modify=true`, then run `published` again. The failed-create
lookup in §5 uses the same `<fork owner>:<branch>` head.

## Later updates

Later pushes bind that PR as a cross-repository head without `--fork-of`:
`resolve --state <file> --pr <N>`, or bare `resolve` once the branch tracks
`origin/<branch>`, then `push --state <file>` and `published`. The follow-through
watches the base repository's checks and review threads. Adapters that need
`pin` stay not run.
