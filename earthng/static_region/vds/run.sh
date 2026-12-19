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

# Python: the app's own environment when it has what we need (numpy, shapely 2.1+, Pillow: the
# pack builder's requirements), else one of our own made with uv (no root, no python3-venv needed)
APPPY=/srv/earthng/app/.venv/bin/python
VENV=$BASE/venv
CHECK='import numpy, shapely, PIL; from shapely import constrained_delaunay_triangles'
if [ -x "$APPPY" ] && "$APPPY" -c "$CHECK" 2>/dev/null; then
  PYTHON=$APPPY
else
  if ! [ -x "$VENV/bin/python" ] || ! "$VENV/bin/python" -c "$CHECK" 2>/dev/null; then
    rm -rf "$VENV"
    if ! [ -x "$BASE/uv/uv" ]; then curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$BASE/uv" UV_NO_MODIFY_PATH=1 sh; fi
    "$BASE/uv/uv" venv --python 3.12 "$VENV"
    "$BASE/uv/uv" pip install -q --python "$VENV/bin/python" numpy "shapely>=2.1" pillow
  fi
  PYTHON=$VENV/bin/python
fi
"$PYTHON" -c 'import numpy, shapely, PIL, sys; print("python", sys.executable, sys.version.split()[0], "numpy", numpy.__version__, "shapely", shapely.__version__)'
export PYTHONUNBUFFERED=1 PYTHONUTF8=1
"$PYTHON" earthng/static_region/region.py --job "$JOB" --run "$RUN" --library "$BASE/library"
