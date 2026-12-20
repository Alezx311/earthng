#!/bin/bash
# Starts one worker a GPU on the rented machine, one after another: a worker is started only when
# the one before it holds its model on the card, so two never read the weights at once.
#   bash run.sh jobs.jsonl /workspace/lib [gpus]
set -e
cd "$(dirname "$0")"
JOBS=${1:-jobs.jsonl}
OUT=${2:-/workspace/lib}
N=${3:-$(nvidia-smi --query-gpu=index --format=csv,noheader | wc -l)}
export HF_HOME=${HF_HOME:-/workspace/hf}
python3 worker.py --prepare > prepare.log 2>&1
for g in $(seq 0 $((N - 1))); do
  CUDA_VISIBLE_DEVICES=$g setsid nohup python3 worker.py --share "$g" --of "$N" --jobs "$JOBS" --out "$OUT" \
    > "worker-$g.log" 2>&1 < /dev/null &
  for _ in $(seq 1 90); do
    used=$(nvidia-smi --id="$g" --query-gpu=memory.used --format=csv,noheader,nounits)
    [ "$used" -gt 12000 ] && break
    sleep 2
  done
done
echo started "$N"
