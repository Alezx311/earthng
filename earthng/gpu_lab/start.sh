#!/usr/bin/env bash
# Starts run.sh in the background on the GPU box (a dropped SSH connection does not stop it).
set -eu
SHA="$1"
CODE=/workspace/lab/code/$SHA/earthng/gpu_lab
RUN=/workspace/lab/runs/$SHA
mkdir -p "$RUN"
touch ~/.no_auto_tmux
read -r -t 3 HF_TOKEN || true
[ -n "${HF_TOKEN:-}" ] && export HF_TOKEN
nohup bash "$CODE/run.sh" "$RUN" > "$RUN/log.txt" 2>&1 < /dev/null &
echo "started $!"
