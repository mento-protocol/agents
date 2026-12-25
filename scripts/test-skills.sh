#!/usr/bin/env bash
#
# test-skills.sh - run every skill's own test suite.
#
#   bash scripts/test-skills.sh [repo-root]
#
# TEST_SKILLS_BASE=<commit> limits the run to the skills that a change since that
# commit can affect; lib/test-skills/select-skills.mjs holds the rule. Unset or
# empty, and whenever the rule gives no answer, every skill is tested.
#
# It takes the files from git (tracked, or new and not ignored) under skills/,
# never from a filesystem walk, and runs each kind with its own runner:
#
#   *.test.mjs                         node --test, all files in one run
#   *.test.sh, *-test.sh, test-*.sh    bash <file>, one process per file
#   test_*.py, *_test.py               python3 with unittest, one process per file
#
# A file of any kind that holds the line "# check: serial" runs alone, before
# the parallel files of its kind (bash and Python count as one): its tests
# measure time, and other files would slow them past their bounds on a small
# runner. The other bash and Python files share
# one pool of TEST_SKILLS_JOBS processes (default: the CPU count, at most 4;
# 1 runs one file at a time). Each file's whole output is printed under its own
# header, in list order, when the pool is done.
#
# Every runner starts in the repository root. lib/test-skills/run-unittest.py
# loads each Python file by its exact path, with the file's directory first on
# sys.path, so it imports its siblings as it does when it runs as a script; a
# Python file with no test case fails. A kind with no matching file is
# reported and passes.
#
# Exit 0: every file passed, or there was none. Exit 1: a file failed.
# Exit 2: the root is not the top of a git work tree, git cannot list its
# files, git lists a test file that is not on disk, a runner is not installed,
# or TEST_SKILLS_JOBS is not a whole number of at least 1.

set -uo pipefail
# An exported CDPATH makes cd print the directory it chose, which the command
# substitutions below would capture as part of the path.
unset CDPATH

HERE=$(cd "$(dirname "$0")" && pwd -P)
ROOT=${1:-$HERE/..}
SCOPED=0
SKILLS=" "
MISSING=()
NODE_FILES=()
BASH_FILES=()
PY_FILES=()
FAILED=()
PASSED=0
JOBS=
RESULTS=

# Set SCOPED and SKILLS, the names to test with a space on both sides, from
# TEST_SKILLS_BASE, and say which skills the run tests.
select_skills() {
	local answer
	[[ -n ${TEST_SKILLS_BASE-} ]] || return 0
	answer=$(node "$HERE/lib/test-skills/select-skills.mjs" "$ROOT" "$TEST_SKILLS_BASE") ||
		answer="all: the changed files since $TEST_SKILLS_BASE are unknown"
	case "$answer" in
	"only: "*)
		SCOPED=1
		SKILLS=" ${answer#only: } "
		echo "test-skills: testing only the skills this change can affect:${SKILLS% }"
		;;
	*) echo "test-skills: testing every skill: ${answer#all: }" ;;
	esac
}

# Sort each file under skills/ into the list of its kind. A process
# substitution hides the exit status of git, and an unreadable index would
# then pass as a repository with no tests, so the listing ends with an end
# marker only when git succeeded. No path under skills/ equals the marker.
collect_files() {
	local file base name complete=0
	while IFS= read -r -d '' file; do
		if [[ $file == "--end-of-listing--" ]]; then
			complete=1
			continue
		fi
		name=${file#skills/}
		((SCOPED == 0)) || [[ $SKILLS == *" ${name%%/*} "* ]] || continue
		base=${file##*/}
		case "$base" in
		*.test.mjs | *.test.sh | *-test.sh | test-*.sh | test_*.py | *_test.py) ;;
		*) continue ;;
		esac
		# A tracked test that is not on disk (a sparse checkout, a local
		# deletion) cannot run; the run is then incomplete, not a pass.
		if [[ ! -f "$ROOT/$file" ]]; then
			MISSING+=("$file")
			continue
		fi
		case "$base" in
		*.test.mjs) NODE_FILES+=("$file") ;;
		*.sh) BASH_FILES+=("$file") ;;
		*) PY_FILES+=("$file") ;;
		esac
	done < <(git -C "$ROOT" ls-files -z --cached --others --exclude-standard -- skills/ &&
		printf '%s\0' "--end-of-listing--")
	if ((complete == 0)); then
		echo "test-skills: git cannot list the files under $ROOT/skills" >&2
		exit 2
	fi
}

# Stop with exit 2 when git lists a test file that is not on disk.
require_present() {
	local file
	((${#MISSING[@]} == 0)) && return
	for file in "${MISSING[@]}"; do
		echo "test-skills: $file is tracked but not on disk" >&2
	done
	exit 2
}

# Stop with exit 2 when a kind has files but its runner is missing.
require_runner() {
	local runner=$1 count=$2
	if ((count > 0)) && ! command -v "$runner" >/dev/null 2>&1; then
		echo "test-skills: $runner is not installed; $count file(s) need it" >&2
		exit 2
	fi
}

record() {
	local status=$1 label=$2
	if ((status == 0)); then
		PASSED=$((PASSED + 1))
	else
		FAILED+=("$label (exit $status)")
	fi
}

# Run node --test on the given files in the repository root.
node_test() {
	# A runner started from node --test inherits NODE_TEST_CONTEXT, which makes
	# the child report to that parent and exit 0 on a failure. Drop it.
	(cd "$ROOT" && env -u NODE_TEST_CONTEXT node --test "$@")
}

run_node() {
	local file status serial=() parallel=()
	if ((${#NODE_FILES[@]} == 0)); then
		echo "== node: no *.test.mjs files"
		return
	fi
	for file in "${NODE_FILES[@]}"; do
		if grep -qx '# check: serial' "$ROOT/$file"; then
			serial+=("$file")
		else
			parallel+=("$file")
		fi
	done
	# Bash 3.2 treats an empty array as unbound under set -u: check the count.
	if ((${#serial[@]} > 0)); then
		for file in "${serial[@]}"; do
			echo "== node --test $file (alone)"
			node_test "$file"
			status=$?
			record "$status" "node --test $file"
		done
	fi
	((${#parallel[@]} > 0)) || return 0
	echo "== node --test: ${#parallel[@]} file(s)"
	node_test "${parallel[@]}"
	status=$?
	record "$status" "node --test (${#parallel[@]} file(s))"
}

# Set JOBS from TEST_SKILLS_JOBS, else from the CPU count, at most 4.
choose_jobs() {
	JOBS=${TEST_SKILLS_JOBS:-}
	if [[ -z $JOBS ]]; then
		JOBS=$(getconf _NPROCESSORS_ONLN 2>/dev/null) || JOBS=1
		[[ $JOBS =~ ^[1-9][0-9]*$ ]] || JOBS=1
		((JOBS <= 4)) || JOBS=4
	fi
	if [[ ! $JOBS =~ ^[1-9][0-9]{0,2}$ ]]; then
		echo "test-skills: TEST_SKILLS_JOBS must be a whole number from 1 to 999: $JOBS" >&2
		exit 2
	fi
}

# Print and record the result of one entry, <index>:<kind>:<file>.
report() {
	local rest=${1#*:} base=$RESULTS/${1%%:*} status
	echo "== ${rest%%:*} ${rest#*:}$2"
	[[ ! -f $base.out ]] || cat "$base.out"
	# A run that was killed leaves no status.
	status=$(cat "$base.status" 2>/dev/null) || status="none: it did not finish"
	[[ $status == 0 ]] && PASSED=$((PASSED + 1)) && return
	FAILED+=("${rest%%:*} ${rest#*:} (exit $status)")
}

# Run the bash and Python files: the serial ones alone, then the rest in a pool.
run_files() {
	local entry index=0 serial=() parallel=()
	((${#BASH_FILES[@]} > 0)) || echo "== bash: no *.test.sh, *-test.sh or test-*.sh files"
	((${#PY_FILES[@]} > 0)) || echo "== python3: no test_*.py or *_test.py files"
	((${#BASH_FILES[@]} + ${#PY_FILES[@]} > 0)) || return 0
	# Bash 3.2 treats an empty array as unbound under set -u: ${a[@]+...}.
	for entry in ${BASH_FILES[@]+"${BASH_FILES[@]/#/bash:}"} ${PY_FILES[@]+"${PY_FILES[@]/#/python3:}"}; do
		index=$((index + 1))
		if grep -qx '# check: serial' "$ROOT/${entry#*:}"; then
			serial+=("$index:$entry")
		else
			parallel+=("$index:$entry")
		fi
	done
	for entry in ${serial[@]+"${serial[@]}"}; do
		bash "$HERE/lib/test-skills/run-one.sh" "$ROOT" "$RESULTS" "$entry"
		report "$entry" " (alone)"
	done
	((${#parallel[@]} > 0)) || return 0
	echo "== bash and python3: ${#parallel[@]} file(s), $JOBS at a time"
	# xargs stops the queue when a process it started is killed, so a shell that
	# outlives run-one.sh stands between them.
	# shellcheck disable=SC2016  # the inner shell expands these
	printf '%s\0' "${parallel[@]}" |
		xargs -0 -n 1 -P "$JOBS" bash -c 'bash "$@" || true' run-one \
			"$HERE/lib/test-skills/run-one.sh" "$ROOT" "$RESULTS"
	for entry in "${parallel[@]}"; do
		report "$entry" ""
	done
}

main() {
	local entry top given=$ROOT
	# An absolute root, and the top of its work tree: a relative root would
	# resolve again inside the subshells, which already start in the root, and
	# a subdirectory would make git look for skills/ below it.
	if ! ROOT=$(cd "$given" 2>/dev/null && pwd -P) ||
		! top=$(git -C "$ROOT" rev-parse --show-toplevel 2>/dev/null) ||
		[[ "$(cd "$top" && pwd -P)" != "$ROOT" ]]; then
		echo "test-skills: $given is not the top of a git work tree" >&2
		exit 2
	fi
	select_skills
	collect_files
	require_present
	require_runner node "${#NODE_FILES[@]}"
	require_runner bash "${#BASH_FILES[@]}"
	require_runner python3 "${#PY_FILES[@]}"
	choose_jobs
	# Absolute: every file starts in the root, and TMPDIR can be relative.
	if [[ -n ${TMPDIR:-} && $TMPDIR != /* ]]; then
		export TMPDIR=$PWD/$TMPDIR
	fi
	RESULTS=$(mktemp -d "${TMPDIR:-/tmp}/test-skills.XXXXXX") || exit 2
	trap 'rm -rf "$RESULTS"' EXIT
	run_node
	run_files
	if ((${#FAILED[@]} > 0)); then
		echo "test-skills: ${#FAILED[@]} failed, $PASSED passed:"
		for entry in "${FAILED[@]}"; do
			echo "  FAIL $entry"
		done
		exit 1
	fi
	echo "test-skills: $PASSED run(s) passed"
}

main
