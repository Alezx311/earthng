#!/usr/bin/env bash
# Sequential test_world.py drives on one planet (after research/perf/runs.sh):
#   drives.sh <planet> <name> "<extra args>" [<name> "<extra args>" ...]
# Each run lands in out/terrain/<name>; a run waits until no BeamNG process is left from the one
# before. ROUTE (out/terrain/routes/rural.json), SPEED (16 m/s), DRIVE_S (240), QUALITY (50),
# PACK (the live mods' earthng_kyiv-oblast.zip). The test polygons since 29.11 (the user's word):
#   New York: PACK=$M/earthng_us-new-york.zip ROUTE=out/terrain/routes/nyc.json (Times Square, 6 km)
#   Hoverla:  PACK=$M/earthng_ukraine.zip ROUTE=out/terrain/routes/hoverla-road.json (the valley road
#             under the mountain, 6.3 km from 48.20, 24.55); the summit's far view: summit.sh
# Vulkan with a copy of the live profile's shader cache, as the user's game runs.
cd /c/js/EarthNG || exit 1
LIVE="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current"
M="$LIVE/mods"
PLANET="$1"; shift
ROUTE="${ROUTE:-out/terrain/routes/rural.json}"
SPEED="${SPEED:-16}"
SECONDS_="${DRIVE_S:-240}"
[ -d out/terrain/shaders-live-vk ] || cp -r "$LIVE/temp/shaders" out/terrain/shaders-live-vk
while [ $# -ge 2 ]; do
  name="$1"; extra="$2"; shift 2
  while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
  [ -e "out/terrain/$name" ] && { echo "skip $name (exists)"; continue; }
  echo "=== $name: $extra ($(date +%T))"
  # shellcheck disable=SC2086
  .venv/Scripts/python.exe earthng/test_world.py --out "out/terrain/$name" --planet "$PLANET" \
    --route "$ROUTE" --speed "$SPEED" --drive-seconds "$SECONDS_" --quality "${QUALITY:-50}" --graphics Normal \
    --resolution 1280x720 --renderer Vulkan --shader-cache out/terrain/shaders-live-vk \
    --mod "${PACK:-$M/earthng_kyiv-oblast.zip}" --timeout 1500 $extra > "out/terrain/$name.log" 2>&1
  tail -1 "out/terrain/$name.log"
  sleep 5
done
echo "=== all done ($(date +%T))"
