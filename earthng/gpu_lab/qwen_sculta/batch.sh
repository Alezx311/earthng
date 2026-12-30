#!/usr/bin/env bash
# Черга деталей на pod: кожна деталь — окремий запуск agent.py у своїй теці. Обрив SSH черзі не шкодить (nohup).
# bash batch.sh /workspace/carng/golf
set -uo pipefail
B="${1:-/workspace/carng/golf}"
cd "$(dirname "$0")"
: > "$B/results.jsonl"
while read -r pid; do
  [ -z "$pid" ] && continue
  echo "$pid" > "$B/current"
  R="$B/parts/$pid"; mkdir -p "$R"
  t0=$(date +%s)
  QWEN_AGENT_MAX_LLM_CALL_PER_RUN="${MAXCALLS:-30}" PARTS_ROOT="$R" LOGS_DIR="$R" MAX_TOKENS="${MAX_TOKENS:-8192}" /workspace/venv/bin/python agent.py "$B/tasks/$pid.md" > "$R/agent.log" 2>&1
  code=$?
  # an empty run (all tokens went into thinking, no tool call) gets one more try with a bigger token budget
  if ! grep -q '"tool_calls": [1-9]' "$R/report.json" 2>/dev/null; then
    echo "retry $pid with MAX_TOKENS=24576" >> "$B/batch.log"
    MAX_TOKENS=24576 QWEN_AGENT_MAX_LLM_CALL_PER_RUN="${MAXCALLS:-30}" PARTS_ROOT="$R" LOGS_DIR="$R" /workspace/venv/bin/python agent.py "$B/tasks/$pid.md" > "$R/agent2.log" 2>&1
    code=$?
  fi
  /workspace/venv/bin/python check_part.py "$pid" "$R" "$B/tasks/$pid.json" "$code" "$(( $(date +%s) - t0 ))" >> "$B/results.jsonl"
done < "$B/tasks/order.txt"
echo done > "$B/current"
