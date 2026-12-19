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
if ! command -v uv >/dev/null; then curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; export PATH="$HOME/.local/bin:$PATH"; fi
need_nvcc() {
  command -v nvcc >/dev/null && return 0
  for d in /usr/local/cuda/bin /usr/local/cuda-12*/bin; do [ -x "$d/nvcc" ] && export PATH="$d:$PATH" CUDA_HOME="${d%/bin}" && return 0; done
  echo "no nvcc: installing the CUDA 12.4 toolkit from NVIDIA's apt repository"
  . /etc/os-release
  repo="ubuntu${VERSION_ID//./}"
  curl -fsSL -o /tmp/keyring.deb "https://developer.download.nvidia.com/compute/cuda/repos/${repo}/x86_64/cuda-keyring_1.1-1_all.deb" \
    && dpkg -i /tmp/keyring.deb >/dev/null && apt-get update -q >/dev/null && apt-get install -y -q cuda-toolkit-12-4 >/dev/null
  export PATH=/usr/local/cuda-12.4/bin:$PATH CUDA_HOME=/usr/local/cuda-12.4
  command -v nvcc >/dev/null
}
STAGES=$(python3 -c "import json;print(' '.join(json.load(open('$CODE/lab.json'))['stages']))")
for s in $STAGES; do
  stage "$s"
  t0=$(date +%s)
  case "$s" in
    probe)
      nvidia-smi; df -h /workspace / | sed 's/^/  /'; free -g | head -2; python3 --version; nvcc --version 2>/dev/null | tail -1 || echo "nvcc: none"
      rc=0 ;;
    flux)
      uv venv -q --seed --python 3.11 "$LAB/venvs/flux" 2>/dev/null || true
      "$LAB/venvs/flux/bin/pip" -q install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124 \
        && "$LAB/venvs/flux/bin/pip" -q install diffusers transformers accelerate sentencepiece protobuf pillow \
        && "$LAB/venvs/flux/bin/python" "$CODE/flux_images.py" "$CODE/lab.json" results
      rc=$? ;;
    trellis)
      need_nvcc && {
        [ -d "$LAB/TRELLIS.2" ] || git clone -q -b main --recursive https://github.com/microsoft/TRELLIS.2.git "$LAB/TRELLIS.2"
        uv venv -q --seed --python 3.10 "$LAB/venvs/trellis" 2>/dev/null || true
        . "$LAB/venvs/trellis/bin/activate"
        python -c "import torch" 2>/dev/null || pip -q install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
        if [ ! -f "$LAB/venvs/trellis/.ready" ]; then
          (cd "$LAB/TRELLIS.2" && . ./setup.sh --basic --flash-attn --nvdiffrast --nvdiffrec --cumesh --o-voxel --flexgemm) && touch "$LAB/venvs/trellis/.ready"
        fi
        python "$CODE/trellis_assets.py" "$CODE/lab.json" results "$LAB/TRELLIS.2"
      }
      rc=$?; deactivate 2>/dev/null || true ;;
    hunyuan)
      need_nvcc && {
        [ -d "$LAB/Hunyuan3D-2.1" ] || git clone -q https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1.git "$LAB/Hunyuan3D-2.1"
        uv venv -q --seed --python 3.10 "$LAB/venvs/hunyuan" 2>/dev/null || true
        . "$LAB/venvs/hunyuan/bin/activate"
        if [ ! -f "$LAB/venvs/hunyuan/.ready" ]; then
          pip -q install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124 \
            && (cd "$LAB/Hunyuan3D-2.1" && pip -q install -r requirements.txt \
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
