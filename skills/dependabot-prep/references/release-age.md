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

Act only on evidence of a host window. For each package manager the PR
touches, read both its user-level value and the environment:

- npm: `npm config get min-release-age --location=user`,
  `npm config get before --location=user`, and the variables
  `NPM_CONFIG_MIN_RELEASE_AGE`, `NPM_CONFIG_BEFORE` (any case).
- pnpm: `pnpm config get --location global minimumReleaseAge`, run with the
  repository's pinned pnpm (`packageManager`), and the variable
  `PNPM_CONFIG_MINIMUM_RELEASE_AGE` (any case).
- uv: the user `uv.toml` (`$XDG_CONFIG_HOME/uv/uv.toml`, else
  `~/.config/uv/uv.toml`) and `UV_EXCLUDE_NEWER`.

No value anywhere (`null`, `undefined`, unset): change nothing for that
package manager. A window set through an environment variable outranks
project config. Remove it from the affected commands with `env -u <VAR>`
rather than adding an override on top.

## Remove the host effect without touching repository policy

A repository window means `min-release-age` or `before` (npm, in the
repository's `.npmrc`), `minimumReleaseAge` (pnpm project config), or
`exclude-newer` (uv, in `[tool.uv]` or a repository `uv.toml`). Exclude lists
such as `min-release-age-exclude`, `minimumReleaseAgeExclude` or
`exclude-newer-package` only exempt packages and do not set a window.

- **pnpm:** run each pnpm install and regeneration command, and the cache
  repair below, through the bundled wrapper, and nothing else:
  `node <skill>/scripts/pnpm-without-host-config.mjs pnpm install …`.
  Behind a managed host wrapper, put it inside:
  `<host wrapper> -- node <skill>/scripts/pnpm-without-host-config.mjs pnpm …`.
  It points `XDG_CONFIG_HOME` at a new empty directory for that one command,
  passes signals and the exit status through, and removes the directory when
  the command ends. Do not create such a directory by hand: nothing removes
  it. pnpm then reads no global `config.yaml`, on macOS and Linux alike.
  Project config (`pnpm-workspace.yaml`, config includes, a project `.npmrc`
  that the pinned pnpm reads) and the version's built-in defaults stay in
  force. Built-in defaults matter: some pnpm releases ship a default
  `minimumReleaseAge`, which a value override such as
  `PNPM_CONFIG_MINIMUM_RELEASE_AGE=0` or `--minimum-release-age=0` would
  silently drop. Those overrides also outrank `pnpm-workspace.yaml`. Use
  neither. Do not set the variable on other commands (the wrapper refuses
  other programs, but cannot see what `pnpm exec` or `pnpm run` starts): `gh`,
  git and other tools re-root their config under `XDG_CONFIG_HOME` and lose
  logins, identity or helpers. The empty directory
  also drops any other host-global pnpm setting, such as `store-dir` or a
  registry mirror. If the install needs one, report that instead of copying
  the host file.

  Keep pnpm's normal cache, shared by every command and PR. It holds registry
  data and past lockfile checks, not the host's window, and pnpm reuses a past
  check only when its window was at least as long as the current one. Never
  set a private cache, by flag (the wrapper refuses it) or by variable
  (`PNPM_CONFIG_CACHE_DIR`, `npm_config_cache_dir`, `XDG_CACHE_HOME`): it costs
  100 to 900 MB per command. If pnpm reports `ERR_PNPM_NO_MATCHING_VERSION` for a
  version that `npm view <package> versions` lists, its cached copy is stale:
  pnpm 11.9.0 does not refresh a package once an exact version of it was read
  from the cache. Run the wrapper with `pnpm cache delete <package>` for that
  one package, then retry once. If the error stays, report it as the PR's
  blocker; do not switch to a private cache.

- **npm:** npm has no built-in window (the default is `null`). If the
  repository sets no npm window, pass `--min-release-age=0` on each affected
  command, or `NPM_CONFIG_MIN_RELEASE_AGE=0` in the environment of a tool
  that spawns npm. On the command line it also clears a host-level `before`.
  If the repository sets a window, keep it and add nothing, because the
  command line outranks project config.
- **uv:** if the repository sets no uv window, run the command with
  `UV_EXCLUDE_NEWER=false`. If it sets one, keep it and add nothing, after
  removing any host `UV_EXCLUDE_NEWER` with `env -u`. Do not use a relative
  value such as `"0 seconds"`. uv records any relative cutoff in `uv.lock`
  (`[options]` `exclude-newer-span`), so the lockfile would gain host-only
  metadata and `uv lock --check` fails against the committed lockfile. A
  host `exclude-newer` left in effect causes the same problem. Before
  committing, check that the `uv.lock` diff adds no `exclude-newer` lines.
  If the pinned uv rejects `false`, report local validation as the remaining
  gate rather than committing a lockfile with a cutoff.
- **Other package managers** (Yarn `npmMinimalAgeGate`, Bun
  `minimumReleaseAge` and others): this reference does not cover them.
  Report a host window there as the PR's blocker.

Skipping the host window admits a version younger than the host's own
safety delay. For that install, prefer scripts disabled
(`--ignore-scripts`) when the repository's validation can run without
them. When it cannot, say so in the record line below. The tier rules for
new or changed install scripts still apply in full.

If the repository's own policy blocks the PR's target, the PR is not ready.
Report the conflict with Dependabot's cooldown as the PR's blocker, or add a
scoped exclude only when the repository's own process allows it.

## Record it

Write one line per PR and package manager into the PR's validation notes and
the run summary, for example:
`release-age: host npm window (7 days) skipped for #123 (lodash 4.17.22); repository policy: none; scripts: disabled`
or
`release-age: host pnpm config isolated for #124; repository policy kept (minimumReleaseAge 1440)`.
A reviewer can then see that every install outside the host window was
deliberate.
