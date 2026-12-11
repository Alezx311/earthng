#!/usr/bin/env bash
# The checkout and what it builds with, as the user `earthng`, after `cloud_queue.py deploy` pushed
# the `deploy` branch. Later deploys are the queue's own `update` job; this is the first one, and
# the one to run again by hand if an update left the checkout unable to start.
#
#   ssh earthng-build bash /srv/earthng/setup-app.sh
set -euo pipefail
BASE=/srv/earthng
APP=$BASE/app
if [ ! -d "$APP/.git" ]; then
  git clone -q --branch deploy "$BASE/repo.git" "$APP"
else
  git -C "$APP" fetch -q --prune origin
  git -C "$APP" reset -q --hard origin/deploy
fi
cd "$APP"

# The interpreter the Linux package ships and its tests ran on (prepare_linux.py names it).
read -r URL SHA < <(python3 - <<'PY'
import ast
names = {}
for node in ast.parse(open('earthng/prepare_linux.py', encoding='utf-8').read()).body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') in ('PYTHON_URL', 'PYTHON_SHA256'):
        names[node.targets[0].id] = ast.literal_eval(node.value)
print(names['PYTHON_URL'], names['PYTHON_SHA256'])
PY
)
if [ ! -x "$BASE/python-$SHA/python/bin/python3" ]; then
  curl -sSfL -o "$BASE/python.tar.gz.part" "$URL"
  echo "$SHA  $BASE/python.tar.gz.part" | sha256sum -c - >/dev/null
  rm -rf "$BASE/python-$SHA" && mkdir -p "$BASE/python-$SHA"
  tar -xzf "$BASE/python.tar.gz.part" -C "$BASE/python-$SHA"
  rm -f "$BASE/python.tar.gz.part"
  rm -rf "$APP/.venv"
fi
[ -x "$APP/.venv/bin/python" ] || "$BASE/python-$SHA/python/bin/python3" -m venv "$APP/.venv"
"$APP/.venv/bin/python" -m pip install -q --disable-pip-version-check --only-binary=:all: -r requirements-fast.txt
"$APP/.venv/bin/python" -c "import numpy, shapely, pyproj, osmium, PIL, sys; print('python', sys.version.split()[0], 'packages ok')"

export PATH="$HOME/.cargo/bin:$PATH"
if ! command -v cargo >/dev/null 2>&1; then
  curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --no-modify-path
fi
(cd rust && cargo build --release --locked --workspace --exclude app)
ls -la rust/target/release/earthng-mapbuilder rust/target/release/libearthng_native.so
echo "app ready at $(git rev-parse --short HEAD)"
