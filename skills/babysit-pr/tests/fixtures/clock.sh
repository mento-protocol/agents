#!/usr/bin/env bash
# Sourced by transition fixtures. No production clock or timing hook is added.
#
# The clock has two forms with one behavior. fixture_clock_functions defines
# `date` and `sleep` as exported functions, so a bash process of the run reads
# the clock without starting a program. The commands in clock-command.sh sit
# first on PATH for a process that takes no functions from its environment,
# such as another shell.
fixture_clock_install() {
	local bin=$1 source
	source=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/clock-command.sh
	cp "$source" "$bin/date"
	cp "$source" "$bin/sleep"
	chmod +x "$bin/date" "$bin/sleep"
	export FIXTURE_CLOCK_FILE="$bin/clock"
	printf '%s\n' 1700000000 >"$FIXTURE_CLOCK_FILE" || return
	fixture_clock_functions
}

# Called by the install, not at load, so a test that only sources this file
# keeps the real commands.
fixture_clock_functions() {
	# Anything but `date +%s` goes to the OS command, as in clock-command.sh.
	# shellcheck disable=SC2329 # exported, called by the processes of the run
	date() {
		local now
		if [[ $# == 1 && $1 == +%s ]]; then
			IFS= read -r now <"$FIXTURE_CLOCK_FILE" || return
			printf '%s\n' "$now"
		else
			/bin/date "$@"
		fi
	}
	# The integer-second rule of the command, with the same exit status.
	# shellcheck disable=SC2329 # exported, called by the processes of the run
	sleep() {
		local now
		[[ $# == 1 && $1 =~ ^[0-9]+$ ]] || return 2
		IFS= read -r now <"$FIXTURE_CLOCK_FILE" || return
		printf '%s\n' "$((now + 10#$1))" >"$FIXTURE_CLOCK_FILE"
	}
	export -f date sleep
}
