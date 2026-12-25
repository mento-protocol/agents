#!/usr/bin/env bash
#
# run-one.sh - run one bash or Python test file for scripts/test-skills.sh.
#
#   bash run-one.sh <repo-root> <results-dir> <index>:<kind>:<file>
#
# It starts in the repository root, writes the file's output to
# <results-dir>/<index>.out and, last, its exit status to <index>.status. The
# caller reads a missing status as a failure, so a run that is killed cannot
# pass. It prints one short line when the file ends, and always exits 0:
# xargs, which starts these in parallel, stops early on some exit statuses.

set -uo pipefail
unset CDPATH

HERE=$(cd "$(dirname "$0")" && pwd -P)
ROOT=$1
RESULTS=$2
INDEX=${3%%:*}
REST=${3#*:}
KIND=${REST%%:*}
FILE=${REST#*:}

cd "$ROOT" || exit 0
SECONDS=0
if [[ $KIND == python3 ]]; then
	# No __pycache__ next to the test: it would dirty the work tree.
	PYTHONDONTWRITEBYTECODE=1 python3 "$HERE/run-unittest.py" "$FILE" \
		>"$RESULTS/$INDEX.out" 2>&1 </dev/null
else
	bash "$FILE" >"$RESULTS/$INDEX.out" 2>&1 </dev/null
fi
status=$?
echo "$status" >"$RESULTS/$INDEX.status"
echo "-- $KIND $FILE: exit $status after ${SECONDS}s"
exit 0
