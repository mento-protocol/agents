#!/usr/bin/env bash
# Verify the fixture clock independently of the poller's own decisions.
set -euo pipefail
SKILL_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=skills/babysit-pr/tests/fixtures/clock.sh
. "$SKILL_DIR/tests/fixtures/clock.sh"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin"
fixture_clock_install "$tmp/bin"
[[ $("$tmp/bin/date" +%s) == 1700000000 ]]
"$tmp/bin/sleep" 5
[[ $("$tmp/bin/date" +%s) == 1700000005 ]]
"$tmp/bin/sleep" 08
[[ $("$tmp/bin/date" +%s) == 1700000013 ]]
# The date reads do not advance time. Other formats retain the OS behavior.
[[ $("$tmp/bin/date" +%s) == 1700000013 ]]
[[ $("$tmp/bin/date" -u +%Y) == $(/bin/date -u +%Y) ]]
if "$tmp/bin/sleep" -1; then exit 1; fi
if "$tmp/bin/sleep" 0.5; then exit 1; fi
fixture_clock_install "$tmp/bin"
[[ $("$tmp/bin/date" +%s) == 1700000000 ]]
[[ $(/bin/date +%s) != 1700000000 ]]

# The exported functions keep the same clock as the commands, in this shell and
# in a bash process it starts, and take the same input.
[[ $(type -t date) == function && $(bash -c 'type -t sleep') == function ]]
sleep 5
[[ $("$tmp/bin/date" +%s) == 1700000005 ]]
bash -c 'sleep 08'
[[ $(date +%s) == 1700000013 && $(bash -c 'date +%s') == 1700000013 ]]
[[ $(date -u +%Y) == $(/bin/date -u +%Y) ]]
if sleep -1; then exit 1; fi
if sleep 0.5; then exit 1; fi
[[ $(date +%s) == 1700000013 ]]

# A clock that cannot be read fails both forms, also where errexit is off.
: >"$tmp/empty"
if FIXTURE_CLOCK_FILE="$tmp/empty" "$tmp/bin/date" +%s; then exit 1; fi
if FIXTURE_CLOCK_FILE="$tmp/empty" "$tmp/bin/sleep" 1; then exit 1; fi
if FIXTURE_CLOCK_FILE="$tmp/empty" bash -c 'date +%s'; then exit 1; fi
if FIXTURE_CLOCK_FILE="$tmp/empty" bash -c 'sleep 1'; then exit 1; fi
[[ ! -s "$tmp/empty" ]]

# An install that cannot write the clock reports it, so a caller that chains on
# the install does not start a run without a clock.
mkdir -p "$tmp/no-clock/clock"
if fixture_clock_install "$tmp/no-clock" 2>/dev/null; then exit 1; fi
echo 'fixture clock: PASS'
