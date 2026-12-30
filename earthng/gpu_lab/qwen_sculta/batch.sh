#!/usr/bin/env bash
# Черга деталей на pod: кожна деталь — окремий запуск agent.py у своїй теці. Обрив SSH черзі не шкодить (nohup).
# bash batch.sh /workspace/carng/golf
set -uo pipefail
B="${1:-/workspace/carng/golf}"
cd /workspace
: > "$B/results.jsonl"
while read -r pid; do
  [ -z "$pid" ] && continue
  echo "$pid" > "$B/current"
  R="$B/parts/$pid"; mkdir -p "$R"
  t0=$(date +%s)
  PARTS_ROOT="$R" LOGS_DIR="$R" /workspace/venv/bin/python agent.py "$B/tasks/$pid.md" > "$R/agent.log" 2>&1
  code=$?
  /workspace/venv/bin/python check_part.py "$pid" "$R" "$B/tasks/$pid.json" "$code" "$(( $(date +%s) - t0 ))" >> "$B/results.jsonl"
done < "$B/tasks/order.txt"
echo done > "$B/current"
