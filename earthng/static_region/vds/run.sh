#!/usr/bin/env bash
# The job on the build server: a Python environment of its own, then the stages job.json names.
SHA=$1
BASE=/srv/earthng/static
CODE=$BASE/code/$SHA
RUN=$BASE/runs/$SHA
finish() { code=$?; rm -f "$BASE/secrets/$SHA.env"; echo "$code" > "$RUN/exit"; echo "== exit $code $(date -u +%FT%TZ)"; }
trap finish EXIT
set -eo pipefail
set -a; . "$BASE/secrets/$SHA.env"; set +a
rm -f "$BASE/secrets/$SHA.env"
echo "== $(date -u +%FT%TZ) run $SHA on $(hostname) as $(whoami)"
cd "$CODE"
JOB=earthng/static_region/vds/job.json
cat "$JOB"

# Python: the newest 3.10+ the machine has, else a standalone one through uv (no root needed)
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY=$(command -v "$c"); break; fi
done
VENV=$BASE/venv
if [ ! -x "$VENV/bin/python" ]; then
  if [ -n "$PY" ] && "$PY" -m venv "$VENV" 2>/dev/null; then :; else
    echo "no usable python venv: installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$BASE/uv" sh
    "$BASE/uv/uv" venv --python 3.12 "$VENV"
  fi
fi
REQ="numpy shapely>=2.1 pillow"
if ! "$VENV/bin/python" -c 'import numpy, shapely, PIL; from shapely import constrained_delaunay_triangles' 2>/dev/null; then
  if [ -x "$VENV/bin/pip" ]; then "$VENV/bin/pip" install -q $REQ; else "$BASE/uv/uv" pip install -q --python "$VENV/bin/python" $REQ; fi
fi
"$VENV/bin/python" -c 'import numpy, shapely, PIL, sys; print("python", sys.version.split()[0], "numpy", numpy.__version__, "shapely", shapely.__version__)'
export PYTHONUNBUFFERED=1 PYTHONUTF8=1
"$VENV/bin/python" earthng/static_region/region.py --job "$JOB" --run "$RUN" --library "$BASE/library"
