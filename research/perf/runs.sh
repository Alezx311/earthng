#!/usr/bin/env bash
# Sequential test_world.py drives on one planet: runs.sh <planet> <name> "<extra args>" [<name> "<extra args>" ...]
# Each run lands in out/perf/<name>; a run waits until no BeamNG process is left from the one before.
cd /c/js/EarthNG || exit 1
M="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current/mods"
PLANET="$1"; shift
ROUTE="${ROUTE:-out/routes/kyiv-center.json}"
SPEED="${SPEED:-16}"
SECONDS_="${DRIVE_S:-150}"
while [ $# -ge 2 ]; do
  name="$1"; extra="$2"; shift 2
  while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
  [ -e "out/perf/$name" ] && { echo "skip $name (exists)"; continue; }
  echo "=== $name: $extra ($(date +%T))"
  # shellcheck disable=SC2086
  .venv/Scripts/python.exe earthng/test_world.py --out "out/perf/$name" --planet "$PLANET" \
    --route "$ROUTE" --speed "$SPEED" --drive-seconds "$SECONDS_" --quality 100 --graphics Normal \
    --resolution 1280x720 --mod "$M/earthng_kyiv-oblast.zip" --timeout 1500 $extra > "out/perf/$name.log" 2>&1
  tail -1 "out/perf/$name.log"
  sleep 5
done
echo "=== all done ($(date +%T))"
