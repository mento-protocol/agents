#!/usr/bin/env bash
# Repository-trust preflight shared by the `babysit-pr` and `ship-pr`
# skills. A repo-local adapter — a `$REPO_ROOT/.claude/babysit-pr.sh`
# gate, an operator hook gate, `pnpm pr:ready-state`, `pnpm pr:feedback-state`,
# `BABYSIT_FEEDBACK_CMD`, a repository gate or closeout review — runs code and
# reads state from the checkout. This script decides whether that checkout may
# stand in for the repository under review, and detects when it stops doing so.
#
# Subcommands:
#   identity Require one canonical GitHub origin whose repository is the base
#            repository. No PR, no fetch, no state. A checkout-only check;
#            it does not replace `pin` before an adapter or a hook file.
#   resolve  Bind the checkout, the base repository, and the head repository.
#            Prints the publication target. Refuses a cross-repository first
#            publication unless --fork-of names the base, and a first
#            publication whose head branch is the base or default branch. Use
#            before a push.
#   pin      resolve, then require same-repository work through one canonical
#            GitHub `origin`, fetch the base branch and the default branch
#            with explicit refspecs, check both OIDs against GitHub, and write
#            them to the state file. Use before the first adapter call.
#   verify   Re-check the remotes and the retained refs against the state file,
#            and re-read both branch OIDs from GitHub. Use immediately before
#            and after each adapter call.
#   push     Re-check the bound push remote and the checkout's transport
#            config, then push the commit resolve bound, while HEAD still is it,
#            with the bound refspec in the same process.
#            --set-upstream for a first publication. --lease OLD for a push onto
#            a branch someone else may move: only when HEAD_OID descends from
#            OLD, with --force-with-lease=refs/heads/<head branch>:OLD. Reads a
#            resolve state file.
#   published
#            After a push: require the PR's head repository, head branch, and
#            `headRefOid` to equal the bound head repository, the bound branch,
#            and local HEAD. A head that is not local HEAD is read once more
#            after 5 seconds, because GitHub can report the previous head for a
#            moment after a push; the second read decides.
#
# Options:
#   --repo-root DIR     checkout to judge (default: current directory)
#   --state FILE        state file to write (resolve, pin) or read (verify, published)
#   --pr N              existing PR number, looked up on the base repository
#   --base-repo O/R     base repository (default: the checkout's parent when it is
#                       a fork, else the checkout's own repository)
#   --base BRANCH       intended base branch; with --pr it must equal baseRefName
#   --fork-of O/R       resolve only: opt in to a first publication from a fork
#                       checkout. O/R must be origin's GitHub parent, origin must
#                       belong to the authenticated gh user, and a second remote
#                       must serve O/R. Never inferred from the remotes.
#   --set-upstream      push only: set the upstream of the current branch
#   --lease OLD         push only: OLD is the full 40-character lowercase SHA of
#                       the remote head branch as last observed. Refuses unless
#                       the bound commit descends from OLD (a fast-forward) in
#                       the real local commit graph (no replace refs, grafts or
#                       lazy fetch; needs git 2.45+), and makes git reject a branch update
#                       unless the remote branch is still OLD. Without it the
#                       push carries no lease.
#
# Output: `KEY=value` lines, then one verdict line: `TRUST_OK`,
# `TRUST_REFUSED <reason>`, `TRUST_DRIFT <reason>`, or `TRUST_UNKNOWN <reason>`.
#
# Exit codes (every non-zero code means: stop, run no adapter, and treat any
# evidence obtained since the last successful pin as invalid):
#   0  trusted and consistent
#   1  refused: non-canonical or mismatched origin, cross-repository head for an
#      adapter, a cross-repository first publication without a valid --fork-of,
#      maintainer edits off on a fork PR (published), a first
#      publication onto the base or default branch, ambiguous target,
#      checkout-local transport commands in git config, a push --lease whose
#      bound commit does not descend from the lease
#   2  usage error
#   3  drift: a remote URL, a retained ref, or a GitHub branch OID changed
#      since the pin, or the fetched OID differs from what GitHub reports
#   4  unknown: a git or GitHub read failed; a failed read is never a pass;
#      the --lease commit is not a commit in the checkout, or git is older than 2.45
#      (these lease failures push nothing; `push --set-upstream` can also
#      exit 4 after a successful push when it cannot set the upstream)
#   5  push only: the checks passed and `git push` itself failed, for example
#      on a non-fast-forward or a branch update the --lease rejected
#
# Bash 3.2 compatible, like babysit-prs.sh.

set -uo pipefail

# Functions exported through the environment (BASH_FUNC_*) would shadow git,
# gh, and the text tools below. Drop every imported function before defining
# this script's own.
for imported_function in $(compgen -A function); do
	unset -f "$imported_function"
done
unset imported_function

# The modules live in repo-trust/ next to this file's physical path. Locating
# and sourcing them uses builtins only, so nothing resolves through PATH
# before harden_path runs.
case "${BASH_SOURCE[0]}" in
*/*) PREFLIGHT_DIR=${BASH_SOURCE[0]%/*} ;;
*) PREFLIGHT_DIR=. ;;
esac
PREFLIGHT_DIR=$(cd -P "$PREFLIGHT_DIR" 2>/dev/null && pwd -P) || {
	printf 'TRUST_UNKNOWN cannot locate the preflight modules\n'
	exit 4
}
for preflight_module in common resolve pin-verify publish; do
	# shellcheck source=/dev/null
	. "$PREFLIGHT_DIR/repo-trust/$preflight_module.sh" || {
		printf 'TRUST_UNKNOWN cannot load the preflight module %s\n' "$preflight_module"
		exit 4
	}
done
unset preflight_module

MODE=""
ROOT="."
STATE_FILE=""
PR=""
BASE_REPO_ARG=""
BASE_ARG=""
FORK_OF_ARG=""
SET_UPSTREAM=0
PUSH_LEASE=""
# Seconds `published` waits before its second read of a PR head that is not
# local HEAD. REPO_TRUST_REREAD_SECONDS overrides it with 0 to 60, for the
# tests; any other value keeps the default.
PUBLISHED_REREAD_SECONDS=5
case "${REPO_TRUST_REREAD_SECONDS-}" in
[0-9] | [1-5][0-9] | 60)
	# shellcheck disable=SC2034 # read by repo-trust/publish.sh
	PUBLISHED_REREAD_SECONDS=$REPO_TRUST_REREAD_SECONDS
	;;
esac

# ------------------------------------------------------------------- main ----

[[ $# -gt 0 ]] || usage_error "missing subcommand"
MODE=$1
shift
case "$MODE" in
identity | resolve | pin | verify | push | published) ;;
*) usage_error "unknown subcommand: $MODE" ;;
esac
while [[ $# -gt 0 ]]; do
	case "$1" in
	--repo-root)
		[[ $# -ge 2 ]] || usage_error "--repo-root needs a value"
		ROOT=$2
		shift 2
		;;
	--state)
		[[ $# -ge 2 ]] || usage_error "--state needs a value"
		STATE_FILE=$2
		shift 2
		;;
	--pr)
		[[ $# -ge 2 ]] || usage_error "--pr needs a value"
		# shellcheck disable=SC2034 # read by repo-trust/resolve.sh
		PR=$2
		shift 2
		;;
	--base-repo)
		[[ $# -ge 2 ]] || usage_error "--base-repo needs a value"
		# shellcheck disable=SC2034 # read by repo-trust/resolve.sh
		BASE_REPO_ARG=$2
		shift 2
		;;
	--base)
		[[ $# -ge 2 ]] || usage_error "--base needs a value"
		# shellcheck disable=SC2034 # read by repo-trust/resolve.sh
		BASE_ARG=$2
		shift 2
		;;
	--fork-of)
		[[ $# -ge 2 ]] || usage_error "--fork-of needs a value"
		# shellcheck disable=SC2034 # read by repo-trust/resolve.sh
		FORK_OF_ARG=$2
		shift 2
		;;
	--set-upstream)
		# shellcheck disable=SC2034 # read by repo-trust/publish.sh
		SET_UPSTREAM=1
		shift
		;;
	--lease)
		[[ $# -ge 2 ]] || usage_error "--lease needs a value"
		[[ $2 =~ ^[0-9a-f]{40}$ ]] ||
			usage_error "--lease needs a full 40-character lowercase commit SHA"
		# shellcheck disable=SC2034 # read by repo-trust/publish.sh
		PUSH_LEASE=$2
		shift 2
		;;
	*) usage_error "unknown argument: $1" ;;
	esac
done

[[ -z $FORK_OF_ARG || $MODE == "resolve" ]] || usage_error "--fork-of applies to resolve only"
[[ -z $PUSH_LEASE || $MODE == "push" ]] || usage_error "--lease applies to push only"

case "$MODE" in
verify) verify ;;
push) push ;;
published) published ;;
esac

ROOT=$(cd "$ROOT" 2>/dev/null && pwd -P) || usage_error "--repo-root is not a directory"
harden_path
[[ $MODE != "pin" || -n $STATE_FILE ]] || usage_error "pin needs --state"
[[ $MODE != "identity" ]] || STATE_FILE=""
if [[ -n $STATE_FILE ]]; then
	rm -f "$STATE_FILE" "$STATE_FILE.tmp" || unknown "cannot reset state file $STATE_FILE"
fi

resolve
if [[ $MODE == "identity" ]]; then
	printf 'CURRENT_REPO=%s\nBASE_REPO=%s\nTRUST_OK identity\n' "$CURRENT_REPO" "$BASE_REPO"
	exit 0
fi
if [[ $MODE == "pin" ]]; then
	pin
fi
emit_identity
if [[ $MODE == "pin" ]]; then
	emit BASE_OID "$BASE_OID"
	emit DEFAULT_OID "$DEFAULT_OID"
	emit DEFAULT_PROTECTED "$DEFAULT_PROTECTED"
fi
if [[ -n $STATE_FILE ]]; then
	mv "$STATE_FILE.tmp" "$STATE_FILE" || unknown "cannot write state file $STATE_FILE"
fi
printf 'TRUST_OK %s %s\n' "$MODE" "$SCOPE"
exit 0
