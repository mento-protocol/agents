#!/usr/bin/env bash
# Fork first publication through the repository-trust preflight, as
# `ship-pr` uses it: `resolve --fork-of <base>` is the explicit opt-in that
# lets a fork checkout publish its first PR to the parent repository. It keeps
# every other refusal: no inference from the remotes, canonical URLs on both
# remotes, a fork the authenticated user owns, no push to the base repository,
# no branch that is the base's or the fork's default branch, and a HEAD that
# `push` re-checks against the one `resolve` bound. Later updates bind the PR
# as a cross-repository head. The preflight lives in babysit-pr/scripts/.

set -euo pipefail

SHIP_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
BABYSIT_DIR=$(cd "$SHIP_DIR/../babysit-pr" && pwd)
PREFLIGHT="$BABYSIT_DIR/scripts/repo-trust-preflight.sh"
TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/ship-fork-publication-test.XXXXXX")
trap 'rm -rf "$TMP_DIR"' EXIT

# shellcheck source=../../babysit-pr/tests/fixtures/trust-harness.sh
. "$BABYSIT_DIR/tests/fixtures/trust-harness.sh"

OUT="$TMP_DIR/out"
STATE="$TMP_DIR/state"
export REPO_TRUST_REREAD_SECONDS=0

fail() {
	printf 'not ok - %s\n' "$1" >&2
	cat "$OUT" >&2 2>/dev/null || true
	exit 1
}

run_preflight() {
	local expected=$1 status
	shift
	set +e
	(cd "$WORK" && PATH="$TRUST_BIN:$PATH" /bin/bash "$PREFLIGHT" "$@") >"$OUT" 2>&1
	status=$?
	set -e
	[[ $status == "$expected" ]] || fail "expected exit $expected, got $status for: $*"
}

expect_out() {
	grep -qF -- "$1" "$OUT" || fail "$2: expected output to contain: $1"
}

expect_line() {
	grep -qxF -- "$1" "$OUT" || fail "$2: expected the line: $1"
}

no_push_target() {
	if grep -q '^PUSH_' "$OUT"; then fail "$1: printed a push target"; fi
	[[ ! -f $STATE ]] || fail "$1: left a state file"
}

# A fork checkout: origin is me/widgets (a fork of acme/widgets), upstream
# serves acme/widgets, and gh is authenticated as me.
reset_fork() {
	rm -rf "$WORK" "$FX"
	mkdir -p "$WORK" "$FX/repo" "$FX/pr" "$FX/branches" "$FX/served"
	trust_repo_init
	"$REAL_GIT" -C "$WORK" remote set-url origin https://github.com/me/widgets.git
	"$REAL_GIT" -C "$WORK" remote add upstream https://github.com/acme/widgets.git
	trust_repo_json me/widgets main acme/widgets
	trust_user_json me
}

# --- The opt-in path: resolve, push, published. ------------------------------
reset_fork
run_preflight 0 resolve --fork-of acme/widgets --state "$STATE"
expect_line "CURRENT_REPO=me/widgets" "fork first publication"
expect_line "BASE_REPO=acme/widgets" "fork first publication"
expect_line "HEAD_REPO=me/widgets" "fork first publication"
expect_line "SCOPE=cross-repo" "fork first publication"
expect_line "PR_STATE=NONE" "fork first publication"
expect_line "BASE_REF=main" "fork first publication"
expect_line "BASE_REMOTE=upstream" "fork first publication"
expect_line "PUSH_REMOTE=origin" "fork first publication"
expect_line "PUSH_REFSPEC=$C2:refs/heads/feature" "fork first publication"
expect_line "FORK_OF=acme/widgets" "fork first publication"
expect_line "PR_HEAD=me:feature" "fork first publication"
expect_line "HEAD_OID=$C2" "fork first publication"
expect_line "TRUST_OK resolve cross-repo" "fork first publication"
grep -qF "repos/acme/widgets/pulls?state=open&per_page=100&head=me:feature" "$FX/gh.log" ||
	fail "fork first publication: expected an open-PR lookup for me:feature on the base"
run_preflight 0 push --state "$STATE" --set-upstream
grep -qx "push origin $C2:refs/heads/feature" "$FX/push.log" ||
	fail "fork push: expected the bound commit pushed to origin feature"
[[ "$("$REAL_GIT" -C "$WORK" config branch.feature.remote)" == "origin" ]] ||
	fail "fork push: expected the upstream set to origin"
trust_pr_json 30 me widgets feature "$C2" main true
run_preflight 0 published --state "$STATE" --pr 30
expect_out "TRUST_OK published PR #30 at $C2" "fork published"
grep -qF "pr view 30 --repo acme/widgets --json maintainerCanModify" "$FX/gh.log" ||
	fail "fork published: expected a maintainerCanModify read on the base"
# Maintainer edits off, or unreadable, is no confirmed publication.
trust_pr_json 30 me widgets feature "$C2" main true OPEN "" false
run_preflight 1 published --state "$STATE" --pr 30
expect_out "TRUST_REFUSED PR #30 on acme/widgets has maintainer edits off" "maintainer edits off"
trust_pr_json 30 me widgets feature "$C2" main true OPEN "" null
run_preflight 4 published --state "$STATE" --pr 30
expect_out "TRUST_UNKNOWN maintainerCanModify for PR #30 read back as null" "maintainer edits unreadable"
# A PR created on the fork itself, or from another owner's head, is not it.
trust_pr_json 30 me widgets feature "$C2" main false OPEN https://github.com/me/widgets/pull/30
run_preflight 3 published --state "$STATE" --pr 30
expect_out "not a PR on the bound base repository acme/widgets" "PR opened on the fork"
trust_pr_json 30 someone widgets feature "$C2" main true
run_preflight 1 published --state "$STATE" --pr 30
expect_out "TRUST_REFUSED PR #30 head repository is someone/widgets, not the bound me/widgets" "other owner's head"

# A stacked fork publication keeps the intended base; ssh remotes work too.
reset_fork
"$REAL_GIT" -C "$WORK" remote set-url origin git@github.com:me/widgets.git
"$REAL_GIT" -C "$WORK" remote set-url upstream git@github.com:acme/widgets.git
run_preflight 0 resolve --fork-of acme/widgets --base release --state "$STATE"
expect_line "BASE_REF=release" "stacked fork publication"
# Case does not matter for the slug; the base keeps GitHub's spelling.
reset_fork
run_preflight 0 resolve --fork-of ACME/Widgets --state "$STATE"
expect_line "FORK_OF=acme/widgets" "case-insensitive --fork-of"

# --- Never inferred. ---------------------------------------------------------
reset_fork
run_preflight 1 resolve --state "$STATE"
expect_out "TRUST_REFUSED unsupported cross-repository first publication: the checkout is me/widgets and the base is acme/widgets" "no opt-in"
expect_out "opt in with --fork-of acme/widgets" "no opt-in names the flag"
no_push_target "no opt-in"
run_preflight 1 pin --state "$STATE"
expect_out "publish from a checkout of acme/widgets or leave the PR to the user" "pin names no resolve-only flag"
run_preflight 1 resolve --base-repo acme/widgets --state "$STATE"
expect_out "unsupported cross-repository first publication" "--base-repo is no opt-in"
no_push_target "--base-repo is no opt-in"

# --- The declared base must be origin's GitHub parent. -----------------------
reset_fork
run_preflight 1 resolve --fork-of other/widgets --state "$STATE"
expect_out "TRUST_REFUSED --fork-of other/widgets: checkout origin me/widgets is not a GitHub fork of it (parent: acme/widgets)" "wrong parent"
no_push_target "wrong parent"
run_preflight 1 resolve --fork-of acme/widgets --base-repo me/widgets --state "$STATE"
expect_out "TRUST_REFUSED --fork-of acme/widgets disagrees with the base repository me/widgets" "base-repo disagrees"
no_push_target "base-repo disagrees"
# A checkout of the base itself is no fork: fork mode would push to the base.
reset_fork
"$REAL_GIT" -C "$WORK" remote set-url origin https://github.com/acme/widgets.git
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED --fork-of acme/widgets: checkout origin acme/widgets is not a GitHub fork of it (parent: none)" "base checkout"
no_push_target "base checkout"
reset_fork
run_preflight 2 resolve --fork-of 'acme/../x' --state "$STATE"
expect_out "TRUST_USAGE invalid --fork-of" "invalid slug"
run_preflight 2 pin --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_USAGE --fork-of applies to resolve only" "pin refuses the flag"
run_preflight 2 push --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_USAGE --fork-of applies to resolve only" "push refuses the flag"

# --- The fork must belong to the authenticated user. -------------------------
reset_fork
trust_user_json someone
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED fork publication pushes to me/widgets, which the authenticated user someone does not own" "other user's fork"
no_push_target "other user's fork"
reset_fork
rm "$FX/user.json"
run_preflight 4 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_UNKNOWN cannot read the authenticated GitHub user" "unreadable user"
no_push_target "unreadable user"

# --- No head branch that is a default branch or tracks the base. -------------
reset_fork
"$REAL_GIT" -C "$WORK" update-ref refs/remotes/upstream/main "$C1"
"$REAL_GIT" -C "$WORK" branch -q --set-upstream-to=upstream/main feature
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED feature tracks acme/widgets, not the checkout repository me/widgets" "tracks the base remote"
no_push_target "tracks the base remote"
reset_fork
"$REAL_GIT" -C "$WORK" update-ref refs/remotes/origin/main "$C1"
"$REAL_GIT" -C "$WORK" branch -q --set-upstream-to=origin/main feature
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "first publication would push to main, the base or default branch" "tracks the fork's main"
no_push_target "tracks the fork's main"
reset_fork
trust_repo_json me/widgets trunk acme/widgets
"$REAL_GIT" -C "$WORK" branch -q -m feature trunk
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED fork publication would push to trunk, the default branch of me/widgets" "fork default branch"
no_push_target "fork default branch"

# --- Canonical URLs on both remotes, no push to the base. --------------------
reset_fork
"$REAL_GIT" -C "$WORK" remote remove upstream
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED no remote serves acme/widgets; add it as a new remote" "no base remote"
no_push_target "no base remote"
# An insteadOf rewrite that sends the base remote through a proxy host.
reset_fork
"$REAL_GIT" -C "$WORK" config url.https://proxy.example.invalid/github/.insteadOf https://github.com/acme/
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED no remote serves acme/widgets" "base remote rewritten"
no_push_target "base remote rewritten"
# A pushInsteadOf on origin that pushes to the base repository.
reset_fork
"$REAL_GIT" -C "$WORK" config url.https://github.com/acme/.pushInsteadOf https://github.com/me/
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED origin fetches me/widgets but pushes to acme/widgets" "origin pushes to the base"
no_push_target "origin pushes to the base"
reset_fork
"$REAL_GIT" -C "$WORK" remote set-url origin http://github.com/me/widgets.git
run_preflight 1 resolve --fork-of acme/widgets --state "$STATE"
expect_out "TRUST_REFUSED origin is not a canonical GitHub URL" "non-canonical origin"
no_push_target "non-canonical origin"
# A second remote for the fork does not make it ambiguous: origin wins.
reset_fork
"$REAL_GIT" -C "$WORK" remote add mine https://github.com/me/widgets.git
run_preflight 0 resolve --fork-of acme/widgets --state "$STATE"
expect_line "PUSH_REMOTE=origin" "origin preferred over a duplicate fork remote"

# --- push re-checks the bound remote and the bound HEAD. ---------------------
# A branch switch on the same commit would set the upstream of the wrong branch.
reset_fork
run_preflight 0 resolve --fork-of acme/widgets --state "$STATE"
"$REAL_GIT" -C "$WORK" checkout -q -b other
run_preflight 3 push --state "$STATE" --set-upstream
expect_out "TRUST_DRIFT the current branch is no longer feature that resolve bound" "branch switched"
[[ ! -f "$FX/push.log" ]] || fail "branch switched: ran git push"
reset_fork
run_preflight 0 resolve --fork-of acme/widgets --state "$STATE"
printf 'three\n' >>"$WORK/file"
"$REAL_GIT" -C "$WORK" commit -qam three
run_preflight 3 push --state "$STATE" --set-upstream
expect_out "TRUST_DRIFT HEAD is" "HEAD moved"
expect_out "that resolve bound; resolve again; nothing was pushed" "HEAD moved"
[[ ! -f "$FX/push.log" ]] || fail "HEAD moved: ran git push"
reset_fork
run_preflight 0 resolve --fork-of acme/widgets --state "$STATE"
"$REAL_GIT" -C "$WORK" config url.https://github.com/acme/.pushInsteadOf https://github.com/me/
run_preflight 3 push --state "$STATE" --set-upstream
expect_out "TRUST_DRIFT push URL of origin changed since resolve" "pushInsteadOf to the base after resolve"
[[ ! -f "$FX/push.log" ]] || fail "pushInsteadOf to the base after resolve: ran git push"

# --- --fork-of with a bound PR keeps every fork check. -----------------------
# A PR whose head lives in the base repository: fork mode never pushes there.
reset_fork
trust_pr_json 40 acme widgets main "$C2" release false
run_preflight 1 resolve --fork-of acme/widgets --pr 40 --state "$STATE"
expect_out "TRUST_REFUSED fork publication pushes only to me/widgets, but the head repository is acme/widgets" "PR head in the base"
no_push_target "PR head in the base"
# Another owner's fork PR, and a PR from the fork's default branch.
reset_fork
"$REAL_GIT" -C "$WORK" remote add theirs https://github.com/someone/widgets.git
trust_pr_json 41 someone widgets feature "$C2" main true
run_preflight 1 resolve --fork-of acme/widgets --pr 41 --state "$STATE"
expect_out "fork publication pushes only to me/widgets, but the head repository is someone/widgets" "other owner's PR"
reset_fork
trust_pr_json 42 me widgets main "$C2" main true
run_preflight 1 resolve --fork-of acme/widgets --pr 42 --state "$STATE"
expect_out "TRUST_REFUSED fork publication would push to main, the default branch of me/widgets" "PR from the fork's main"
# Fork default trunk, base default main: a bound PR from the fork's main.
reset_fork
trust_repo_json me/widgets trunk acme/widgets
trust_pr_json 43 me widgets main "$C2" main true
run_preflight 1 resolve --fork-of acme/widgets --pr 43 --state "$STATE"
expect_out "TRUST_REFUSED fork publication would push to main, the default branch of acme/widgets" "PR from the base's default name"
no_push_target "PR from the base's default name"
reset_fork
trust_user_json someone
trust_pr_json 30 me widgets feature "$C2" main true
run_preflight 1 resolve --fork-of acme/widgets --pr 30 --state "$STATE"
expect_out "which the authenticated user someone does not own" "PR on another user's fork"

# --- Later updates bind the PR as a cross-repository head. -------------------
reset_fork
"$REAL_GIT" -C "$WORK" update-ref refs/remotes/origin/feature "$C2"
"$REAL_GIT" -C "$WORK" branch -q --set-upstream-to=origin/feature feature
printf '[{"number":30,"head":{"ref":"feature","repo":{"name":"widgets","owner":{"login":"me"}}}}]\n' >"$FX/prlist.json"
trust_pr_json 30 me widgets feature "$C2" main true
run_preflight 0 resolve --state "$STATE"
expect_line "PR=30" "later update by upstream"
expect_line "SCOPE=cross-repo" "later update by upstream"
expect_line "PUSH_REMOTE=origin" "later update by upstream"
expect_line "FORK_OF=" "later update by upstream"
run_preflight 0 push --state "$STATE"
grep -qx "push origin $C2:refs/heads/feature" "$FX/push.log" ||
	fail "later update: expected the bound commit pushed to origin feature"
run_preflight 0 resolve --pr 30 --state "$STATE"
expect_line "HEAD_REPO=me/widgets" "later update by --pr"
# --fork-of on a branch whose PR exists binds that PR instead of a second one.
run_preflight 0 resolve --fork-of acme/widgets --state "$STATE"
expect_line "PR=30" "--fork-of with an open PR"
expect_line "PR_STATE=OPEN" "--fork-of with an open PR"

echo "fork-publication.test.sh: OK"
