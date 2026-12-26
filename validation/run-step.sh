#!/usr/bin/env bash
set -euo pipefail

log=$(mktemp)
trap 'rm -f "$log"' EXIT
status=0
docker exec live555-validation python3 /opt/live555/validate.py "$1" >"$log" 2>&1 || status=$?
marker=$(cat /proc/sys/kernel/random/uuid)
printf '::stop-commands::%s\n' "$marker"
cat "$log"
printf '\n::%s::\n' "$marker"
exit "$status"
