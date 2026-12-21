#!/usr/bin/env bash
# `push --lease OLD`: the exact-head lease a push onto an existing PR branch
# needs when someone else (Dependabot, say) may move that branch. The push must
# carry `--force-with-lease=refs/heads/<head branch>:OLD`, and it must run only
# when the bound commit descends from OLD: a matching lease alone would let git
# replace the branch with unrelated history. Without --lease, `push` is the
# plain push that ship-pr/scripts/publish-target.test.sh covers.

set -euo pipefail

SKILL_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
PREFLIGHT="$SKILL_DIR/scripts/repo-trust-preflight.sh"
TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/babysit-pr-push-lease-test.XXXXXX")
trap 'rm -rf "$TMP_DIR"' EXIT

# shellcheck source=fixtures/trust-harness.sh
. "$SKILL_DIR/tests/fixtures/trust-harness.sh"

OUT="$TMP_DIR/out"
STATE="$TMP_DIR/state"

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

# A bound, open PR #9 whose head branch `feature` is at C2 locally.
reset_fixture() {
	rm -rf "$WORK" "$FX"
	mkdir -p "$WORK" "$FX/repo" "$FX/pr" "$FX/branches" "$FX/served"
	trust_repo_init
	trust_pr_json 9 acme widgets feature "$C2" main false
	run_preflight 0 resolve --pr 9 --state "$STATE"
}

# --- A fast-forward of the lease is pushed with the exact-ref lease. ---------
reset_fixture
run_preflight 0 push --state "$STATE" --lease "$C1"
expect_out "TRUST_OK pushed $C2:refs/heads/feature to origin" "fast-forward lease"
grep -qx "push --force-with-lease=refs/heads/feature:$C1 origin $C2:refs/heads/feature" "$FX/push.log" ||
	fail "fast-forward lease: expected the exact-ref lease and the bound refspec, got: $(cat "$FX/push.log" 2>/dev/null)"

# The lease may name the bound commit itself (nothing to fast-forward).
reset_fixture
run_preflight 0 push --state "$STATE" --lease "$C2"
grep -qx "push --force-with-lease=refs/heads/feature:$C2 origin $C2:refs/heads/feature" "$FX/push.log" ||
	fail "lease at HEAD: expected the lease on the bound commit"

# --- A bound commit that does not descend from the lease is never pushed. ----
# C3 sits on a side branch off main, so C2 does not descend from it: with a
# matching lease, git would replace the remote branch with C2's history.
reset_fixture
"$REAL_GIT" -C "$WORK" checkout -q -b side main
printf 'side\n' >>"$WORK/file"
"$REAL_GIT" -C "$WORK" commit -qam side
C3=$("$REAL_GIT" -C "$WORK" rev-parse HEAD)
"$REAL_GIT" -C "$WORK" checkout -q feature
run_preflight 1 push --state "$STATE" --lease "$C3"
expect_out "TRUST_REFUSED $C2 does not descend from the lease $C3" "non-descendant"
expect_out "nothing was pushed" "non-descendant"
[[ ! -f "$FX/push.log" ]] || fail "non-descendant: ran git push"

# --- A lease commit the checkout does not have cannot be proven. -------------
reset_fixture
run_preflight 4 push --state "$STATE" --lease 0123456789abcdef0123456789abcdef01234567
expect_out "TRUST_UNKNOWN lease commit 0123456789abcdef0123456789abcdef01234567 is not in the checkout" "unknown lease commit"
[[ ! -f "$FX/push.log" ]] || fail "unknown lease commit: ran git push"

# A lease that names a tree, not a commit, is not a commit either.
reset_fixture
TREE=$("$REAL_GIT" -C "$WORK" rev-parse "$C1^{tree}")
run_preflight 4 push --state "$STATE" --lease "$TREE"
expect_out "TRUST_UNKNOWN lease commit $TREE is not in the checkout" "tree as lease"
[[ ! -f "$FX/push.log" ]] || fail "tree as lease: ran git push"

# --- The lease is a full lowercase SHA, and for push only. -------------------
reset_fixture
for bad in "" "${C1:0:12}" "$(printf '%s' "$C1" | tr '[:lower:]' '[:upper:]')" "HEAD~1" "refs/heads/main"; do
	run_preflight 2 push --state "$STATE" --lease "$bad"
	expect_out "TRUST_USAGE --lease needs a full 40-character lowercase commit SHA" "malformed lease '$bad'"
done
run_preflight 2 push --state "$STATE" --lease
expect_out "TRUST_USAGE --lease needs a value" "missing lease value"
run_preflight 2 resolve --pr 9 --state "$STATE" --lease "$C1"
expect_out "TRUST_USAGE --lease applies to push only" "lease on resolve"
[[ ! -f "$FX/push.log" ]] || fail "usage errors: ran git push"

# --- The lease does not skip any check that the plain push makes. ------------
reset_fixture
trust_pr_json 9 acme widgets feature "$C2" main false CLOSED
run_preflight 3 push --state "$STATE" --lease "$C1"
expect_out "TRUST_DRIFT PR #9 is CLOSED since resolve; nothing was pushed" "closed PR with lease"
[[ ! -f "$FX/push.log" ]] || fail "closed PR with lease: ran git push"

reset_fixture
printf 'three\n' >>"$WORK/file"
"$REAL_GIT" -C "$WORK" commit -qam three
run_preflight 3 push --state "$STATE" --lease "$C1"
expect_out "TRUST_DRIFT HEAD is" "moved HEAD with lease"
[[ ! -f "$FX/push.log" ]] || fail "moved HEAD with lease: ran git push"

# A lease the remote rejects (the branch moved) is a failed git push.
reset_fixture
: >"$FX/push.fail"
run_preflight 5 push --state "$STATE" --lease "$C1"
expect_out "TRUST_PUSH_FAILED git push exited 1" "rejected lease"

# --- Without --lease the push is unchanged: no lease option at all. ----------
reset_fixture
run_preflight 0 push --state "$STATE"
grep -qx "push origin $C2:refs/heads/feature" "$FX/push.log" ||
	fail "no lease: expected the plain push, got: $(cat "$FX/push.log" 2>/dev/null)"

echo "repo-trust-push-lease.test.sh: OK"
