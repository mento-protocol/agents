# Host release-age windows

A host can delay new package versions for every project. It does this with
user-level settings: npm `min-release-age` (days) in `~/.npmrc`, pnpm
`minimumReleaseAge` (minutes) in its global `config.yaml`, and uv
`exclude-newer` (for example `"7 days"`) in `~/.config/uv/uv.toml`. Such a
window protects one-off installs. It also blocks this workflow, because a
Dependabot PR often targets a version published hours ago: the install fails
(npm `ETARGET`/`notarget`, pnpm `ERR_PNPM_MINIMUM_RELEASE_AGE_VIOLATION` or
`ERR_PNPM_NO_MATURE_MATCHING_VERSION`, uv "filtered by `exclude-newer`").

The repository decides how fresh its dependencies may be, through its own
config and Dependabot's `cooldown`. The host default does not. So skip the host
window only, and only for the install, regeneration and check commands of a
selected PR's worktree.

## Which policy applies

Before the first install in a worktree, read the repository's own setting for
each package manager the PR touches:

- pnpm: `minimumReleaseAge` or `minimumReleaseAgeExclude` in
  `pnpm-workspace.yaml`.
- npm: `min-release-age`, `min-release-age-exclude` or `before` in the
  repository's `.npmrc`.
- uv: `exclude-newer` or `exclude-newer-package` under `[tool.uv]` in
  `pyproject.toml`, or in a repository `uv.toml`.

Then:

- **The repository sets a policy:** leave it in force and add no override.
  The command-line and environment overrides below take precedence over
  repository config. pnpm's `PNPM_CONFIG_MINIMUM_RELEASE_AGE` overrides
  `pnpm-workspace.yaml`, for example. Applying one would silently defeat the
  repository's policy. If that policy blocks the PR's target, the PR is not
  ready: report the conflict with Dependabot's cooldown as the PR's blocker,
  or add a scoped exclude only when the repository's own process allows it.
- **The repository sets none:** pass the override on each affected command,
  never in a global or user config file:
  - npm: `--min-release-age=0` (or `NPM_CONFIG_MIN_RELEASE_AGE=0` in the
    command's environment for tools that spawn npm).
  - pnpm: `--minimum-release-age=0` (or `PNPM_CONFIG_MINIMUM_RELEASE_AGE=0`
    in the command's environment).
  - uv: `--exclude-newer "0 seconds"` (or `UV_EXCLUDE_NEWER="0 seconds"`).
    This cutoff is the current time, so it filters nothing already published.

A value of 0 means no cutoff for npm and pnpm. While the host sets no window,
each override changes nothing, so applying it unconditionally to
override-eligible commands is safe.

## Record it

Write one line per PR and package manager into the PR's validation notes and
the run summary, for example:
`release-age: host npm window skipped for #123 (lodash 4.17.22); repository
policy: none`. When the repository has a policy, record
`release-age: repository policy kept (pnpm minimumReleaseAge 1440)`. A
reviewer can then see that every install outside the host window was
deliberate.

Never edit, delete or relax the host's user-level setting to get past a
failure. That is a host security setting (SKILL.md, "Maintain through
rollout", step 3).
