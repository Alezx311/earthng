#!/usr/bin/env bash
# One experiment on the rented GPU: each stage in its own venv under /workspace/lab, so a failure of
# one model does not stop the others. Writes results/ and report.json; samples the GPU every 5 s.
set -u
CODE="$(cd "$(dirname "$0")" && pwd)"
LAB=/workspace/lab
OUT="$1"
mkdir -p "$LAB" "$OUT/results"
export HF_HOME="$LAB/hf" PIP_CACHE_DIR="$LAB/pip" UV_CACHE_DIR="$LAB/uv" PYTHONUNBUFFERED=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
cd "$OUT"
date -u +%s > started
( while true; do nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used --format=csv,noheader,nounits >> gpu.csv 2>/dev/null; sleep 5; done ) &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null' EXIT
stage() { echo; echo "=== STAGE $1 $(date -u +%H:%M:%S)"; }
mark() { python3 - "$@" <<'PY'
import json, sys, time, pathlib
p = pathlib.Path('stages.json'); d = json.loads(p.read_text()) if p.exists() else {}
d[sys.argv[1]] = {'status': sys.argv[2], 'seconds': float(sys.argv[3])}
p.write_text(json.dumps(d, indent=1))
PY
}
command -v git >/dev/null && command -v curl >/dev/null || { apt-get update -q >/dev/null; apt-get install -y -q git curl >/dev/null; }
if ! command -v uv >/dev/null; then curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; export PATH="$HOME/.local/bin:$PATH"; fi
need_nvcc() {
  for d in /usr/local/cuda-12.4/bin /usr/local/cuda-12*/bin; do [ -x "$d/nvcc" ] && export PATH="$d:$PATH" CUDA_HOME="${d%/bin}" && return 0; done
  if command -v nvcc >/dev/null && nvcc --version | grep -q 'release 12\.'; then return 0; fi
  echo "no nvcc: installing the CUDA 12.4 toolkit from NVIDIA's apt repository"
  . /etc/os-release
  repo="ubuntu${VERSION_ID//./}"
  curl -fsSL -o /tmp/keyring.deb "https://developer.download.nvidia.com/compute/cuda/repos/${repo}/x86_64/cuda-keyring_1.1-1_all.deb" \
    && dpkg -i /tmp/keyring.deb >/dev/null && apt-get update -q >/dev/null && apt-get install -y -q cuda-toolkit-12-4 >/dev/null
  export PATH=/usr/local/cuda-12.4/bin:$PATH CUDA_HOME=/usr/local/cuda-12.4
  command -v nvcc >/dev/null
}
SYS_TORCH=$(python3 -c "import torch;print(torch.version.cuda or '')" 2>/dev/null)
NVCC_CUDA=$(nvcc --version 2>/dev/null | sed -n 's/.*release \([0-9]*\.[0-9]*\).*/\1/p')
if [ -n "$SYS_TORCH" ] && [ "${SYS_TORCH%%.*}" = "${NVCC_CUDA%%.*}" ]; then
  USE_SYS=1; echo "using the image's torch (CUDA $SYS_TORCH, nvcc $NVCC_CUDA)"
  export CUDA_HOME=$(dirname "$(dirname "$(command -v nvcc)")")
else
  USE_SYS=0
fi
venv() {   # venv <name> <python>: with the image's torch when it fits, else a clean one
  if [ "$USE_SYS" = 1 ]; then uv venv -q --seed --system-site-packages --python "$(command -v python3)" "$LAB/venvs/$1" 2>/dev/null || true
  else uv venv -q --seed --python "$2" "$LAB/venvs/$1" 2>/dev/null || true; fi
}
torch_for() {   # torch_for <pip> <torch spec...>: only when the image's torch is not used
  [ "$USE_SYS" = 1 ] && return 0
  "$@"
}
STAGES=$(python3 -c "import json;print(' '.join(json.load(open('$CODE/lab.json'))['stages']))")
for s in $STAGES; do
  stage "$s"
  t0=$(date +%s)
  df -h / | tail -1
  case "$s" in
    clean)
      rm -rf "$LAB/pip" "$HF_HOME/xet" /tmp/pip-* "$HF_HOME"/hub/models--microsoft--TRELLIS* 2>/dev/null
      du -sh "$LAB"/* 2>/dev/null; df -h / | tail -1
      rc=0 ;;
    probe)
      nvidia-smi; df -h /workspace / | sed 's/^/  /'; free -g | head -2; python3 --version; nvcc --version 2>/dev/null | tail -1 || echo "nvcc: none"
      rc=0 ;;
    flux)
      venv flux 3.11
      torch_for "$LAB/venvs/flux/bin/pip" -q install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124 \
        && "$LAB/venvs/flux/bin/pip" -q install diffusers transformers accelerate sentencepiece protobuf pillow \
        && "$LAB/venvs/flux/bin/python" "$CODE/flux_images.py" "$CODE/lab.json" results
      rm -rf "$HF_HOME/hub/models--black-forest-labs--FLUX.1-schnell" "$HF_HOME/hub/models--stabilityai--stable-diffusion-xl-base-1.0"   # space for the 3D models
      rc=$? ;;
    trellis)
      { [ "$USE_SYS" = 1 ] || need_nvcc; } && {
        [ -d "$LAB/TRELLIS.2" ] || git clone -q -b main --recursive https://github.com/microsoft/TRELLIS.2.git "$LAB/TRELLIS.2"
        venv trellis 3.10
        . "$LAB/venvs/trellis/bin/activate"
        python -c "import torch" 2>/dev/null || pip -q install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
        if [ ! -f "$LAB/venvs/trellis/.ready" ]; then
          pip -q install packaging ninja wheel psutil \
            && { python -c "import flash_attn" 2>/dev/null || MAX_JOBS=8 pip -q install flash-attn --no-build-isolation; } \
            && (cd "$LAB/TRELLIS.2" && . ./setup.sh --basic --nvdiffrast --nvdiffrec --cumesh --o-voxel --flexgemm) && touch "$LAB/venvs/trellis/.ready"
        fi
        python "$CODE/trellis_assets.py" "$CODE/lab.json" results "$LAB/TRELLIS.2"
      }
      rm -rf "$HF_HOME"/hub/models--microsoft--TRELLIS* "$HF_HOME"/hub/models--facebook--dinov* "$PIP_CACHE_DIR"   # room for the next model
      rc=$?; deactivate 2>/dev/null || true ;;
    hunyuan)
      { [ "$USE_SYS" = 1 ] || need_nvcc; } && {
        [ -d "$LAB/Hunyuan3D-2.1" ] || git clone -q https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1.git "$LAB/Hunyuan3D-2.1"
        venv hunyuan 3.10
        . "$LAB/venvs/hunyuan/bin/activate"
        if [ ! -f "$LAB/venvs/hunyuan/.ready" ]; then
          torch_for pip -q install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124 \
            && (cd "$LAB/Hunyuan3D-2.1" && grep -v -i -E '^(torch|torchvision|torchaudio|xformers|nvidia-|numpy)' requirements.txt \
                  | sed 's/[<>=~!].*$//' | grep -v -E '^\s*(#|$)' > /tmp/hy_req.txt \
                && while read -r r; do pip -q install "$r" >/dev/null 2>&1 || echo "skipped $r"; done < /tmp/hy_req.txt \
                && (cd hy3dpaint/custom_rasterizer && pip -q install --no-build-isolation -e .) \
                && (cd hy3dpaint/DifferentiableRenderer && bash compile_mesh_painter.sh) \
                && mkdir -p hy3dpaint/ckpt \
                && { [ -f hy3dpaint/ckpt/RealESRGAN_x4plus.pth ] || curl -fsSL -o hy3dpaint/ckpt/RealESRGAN_x4plus.pth https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth; }) \
            && touch "$LAB/venvs/hunyuan/.ready"
        fi
        python "$CODE/hunyuan_assets.py" "$CODE/lab.json" results "$LAB/Hunyuan3D-2.1"
      }
      rc=$?; deactivate 2>/dev/null || true ;;
    *) echo "unknown stage $s"; rc=1 ;;
  esac
  t1=$(date +%s)
  mark "$s" "$([ $rc -eq 0 ] && echo ok || echo failed)" "$((t1 - t0))"
  echo "=== STAGE $s done rc=$rc in $((t1 - t0)) s"
done
date -u +%s > finished
python3 "$CODE/summary.py" . > report.json
cat report.json
echo "=== LAB DONE"
