#!/bin/bash
# rec.sh "<step>" '<shell command>': runs the command with bash from C:/Users/Admin/ear06, appends the step, the
# command, its combined output, exit status and duration to the run's log, and prints the same.
R="C:/Users/Admin/Documents/bachelor's thesis/code/evaluation/runs/SR09_8b383b6_2026-12-06"
cd C:/Users/Admin/ear06 || exit 1
step="$1"; shift
start=$(date +%s.%N)
{
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) $step"
  echo "\$ $*"
} | tee -a "$R/commands.log"
out=$(bash -c "$*" 2>&1 < /dev/null); status=$?
end=$(date +%s.%N)
{
  printf '%s\n' "$out"
  printf -- '--- exit %s, %.1fs\n\n' "$status" "$(awk "BEGIN{print $end - $start}")"
} | tee -a "$R/commands.log"
exit $status
