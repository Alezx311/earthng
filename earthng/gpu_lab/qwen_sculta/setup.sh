#!/usr/bin/env bash
# Готує pod RunPod до тесту Qwen4-35B-A3B + Sculta. Запуск: bash setup.sh [Q4_K_M|Q6_K|Q8_0]
# Образ: RunPod PyTorch (Ubuntu + CUDA 12). Нічого не купує і не платить.
set -euo pipefail
QUANT="${1:-Q4_K_M}"
W=/workspace
export LLAMA_CACHE="$W/models"
mkdir -p "$W/models" "$W/carng-parts" "$W/logs"
T0=$(date +%s)
log() { echo "$1" | tee -a "$W/logs/timings.txt"; }

apt-get update -qq
apt-get install -y -qq cmake build-essential git curl libcurl4-openssl-dev python3-venv >/dev/null

# Node 20+ для Sculta (MCP-сервер, працює на CPU)
if ! command -v node >/dev/null || [ "$(node -v | cut -c2- | cut -d. -f1)" -lt 20 ]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null
  apt-get install -y -qq nodejs >/dev/null
fi
npm install -g --silent sculta-3d@0.6.0

# llama.cpp з CUDA, лише сервер
if [ ! -x "$W/llama.cpp/build/bin/llama-server" ]; then
  [ -d "$W/llama.cpp/.git" ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp "$W/llama.cpp"
  cmake -S "$W/llama.cpp" -B "$W/llama.cpp/build" -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
  cmake --build "$W/llama.cpp/build" -j"$(nproc)" --target llama-server
fi

# окреме середовище: системний PyJWT із Debian не дає pip його оновити
[ -x "$W/venv/bin/python" ] || python3 -m venv "$W/venv"
"$W/venv/bin/pip" install -q --upgrade pip
"$W/venv/bin/pip" install -q "qwen-agent[mcp]" "mcp<1.27" numpy soundfile tqdm python-dateutil
"$W/venv/bin/python" -c "from qwen_agent.agents import Assistant; print('qwen-agent ok')"
log "setup_seconds=$(( $(date +%s) - T0 ))"

# Модель: llama-server сам качає GGUF з Hugging Face (ggml-org/Qwen4-35B-A3B-GGUF)
pkill -f llama-server || true
nohup "$W/llama.cpp/build/bin/llama-server" -hf "ggml-org/Qwen4-35B-A3B-GGUF:$QUANT" \
  --jinja -ngl 99 -c 65536 --host 127.0.0.1 --port 8080 > "$W/logs/llama.log" 2>&1 &
until curl -sf http://127.0.0.1:8080/health >/dev/null; do
  sleep 10
  if ! pgrep -f llama-server >/dev/null; then echo "llama-server впав, див. $W/logs/llama.log"; tail -20 "$W/logs/llama.log"; exit 1; fi
done
log "quant=$QUANT"
log "model_ready_seconds=$(( $(date +%s) - T0 ))"
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader | tee -a "$W/logs/timings.txt"
echo "Готово. Далі: /workspace/venv/bin/python agent.py task_rim.md"
