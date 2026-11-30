# Host release-age windows

A host can delay new package versions for every project. It does this with
user-level settings: npm `min-release-age` (days) in `~/.npmrc`, pnpm
`minimumReleaseAge` (minutes) in its global `config.yaml`, and uv
`exclude-newer` (for example `"7 days"`) in its user `uv.toml`. Such a window
protects one-off installs. It also blocks this workflow, because a Dependabot
PR often targets a version published hours ago: the install fails (npm
`ETARGET`/`notarget`, pnpm `ERR_PNPM_MINIMUM_RELEASE_AGE_VIOLATION` or
`ERR_PNPM_NO_MATURE_MATCHING_VERSION`, uv "filtered by `exclude-newer`").

The repository decides how fresh its dependencies may be, through its own
config, its package manager's built-in defaults and Dependabot's `cooldown`.
The host setting does not. So remove only the host setting's effect, and only
for the install, regeneration and check commands of a selected PR's worktree.
Never edit, delete or relax the host's user-level setting. That is a host
security setting (SKILL.md, "Maintain through rollout", step 3).

## Find the host setting first

Act only on evidence of a host window. Read the user-level value for each
package manager the PR touches:

- npm: `npm config get min-release-age --location=user` and
  `npm config get before --location=user`.
- pnpm: `pnpm config get --location global minimumReleaseAge`.
- uv: the user `uv.toml` (`$XDG_CONFIG_HOME/uv/uv.toml`, else
  `~/.config/uv/uv.toml`), or `UV_EXCLUDE_NEWER` in the environment.

No value (`null`, `undefined`, unset): change nothing for that package
manager.

## Remove the host effect without touching repository policy

- **pnpm:** run the command with its global config directory pointed at a
  fresh empty directory: `XDG_CONFIG_HOME="$(mktemp -d)" pnpm install …`. pnpm
  then reads no global `config.yaml`, on macOS and Linux alike. Project
  config (`pnpm-workspace.yaml`, config includes, a project `.npmrc` that the
  pinned pnpm reads) and the version's built-in defaults stay in force.
  Built-in defaults matter: some pnpm releases ship a default
  `minimumReleaseAge`, which a value override such as
  `PNPM_CONFIG_MINIMUM_RELEASE_AGE=0` or `--minimum-release-age=0` would
  silently drop. Those overrides also outrank `pnpm-workspace.yaml`. Use
  neither. If the install needs another setting from the host's global pnpm
  config, report that instead of copying the host file.
- **npm:** npm has no built-in window (the default is `null`). If the
  repository's `.npmrc` sets none of `min-release-age`,
  `min-release-age-exclude` or `before`, pass `--min-release-age=0` on each
  affected command, or `NPM_CONFIG_MIN_RELEASE_AGE=0` in the environment of a
  tool that spawns npm. If the repository sets one, keep it and add nothing,
  because the command line outranks project config.
- **uv:** if `pyproject.toml` `[tool.uv]` and any repository `uv.toml` set
  neither `exclude-newer` nor `exclude-newer-package`, run the command with
  `UV_EXCLUDE_NEWER=false`. If the repository sets one, keep it and add
  nothing. Do not use a relative value such as `"0 seconds"`. uv records any
  relative cutoff in `uv.lock` (`[options]` `exclude-newer-span`), so the
  lockfile would gain host-only metadata and `uv lock --check` fails against
  the committed lockfile. A host `exclude-newer` left in effect causes the
  same problem. Before committing, check that the `uv.lock` diff adds no
  `exclude-newer` lines. If the pinned uv rejects `false`, report local
  validation as the remaining gate rather than committing a lockfile with a
  cutoff.

If the repository's own policy blocks the PR's target, the PR is not ready.
Report the conflict with Dependabot's cooldown as the PR's blocker, or add a
scoped exclude only when the repository's own process allows it.

## Record it

Write one line per PR and package manager into the PR's validation notes and
the run summary, for example:
`release-age: host npm window (7 days) skipped for #123 (lodash 4.17.22); repository policy: none`
or
`release-age: host pnpm config isolated for #124; repository policy kept (minimumReleaseAge 1440)`.
A reviewer can then see that every install outside the host window was
deliberate.
