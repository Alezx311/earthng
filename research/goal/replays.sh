#!/usr/bin/env bash
# Replays for the goal of 1.12 (detail near the car at ordinary speeds, a steady picture):
#   replays.sh <planet> <name> <city|rural|nyc|hov> <speed m/s> ["more test_world.py arguments"] ...
# (five arguments a run). The user's own settings: quality 100, near 993 m, far 3056 m, 410 walkers.
# Report in out/goal/<name>; summary line by research/terrain/replay_summary.py.
cd /c/js/EarthNG || exit 1
LIVE="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current"
M="$LIVE/mods"
PLANET="$1"; shift
[ -d out/terrain/shaders-live-vk ] || cp -r "$LIVE/temp/shaders" out/terrain/shaders-live-vk
while [ $# -ge 4 ]; do
  name="$1"; place="$2"; speed="$3"; extra="$4"; shift 4
  case "$place" in
    city)  PACK="$M/earthng_kyiv-oblast.zip"; ROUTE=out/goal/routes/kyiv-a.json ;;
    rural) PACK="$M/earthng_kyiv-oblast.zip"; ROUTE=out/terrain/routes/rural.json ;;
    nyc)   PACK="$M/earthng_us-new-york.zip"; ROUTE=out/terrain/routes/nyc20.json ;;
    hov)   PACK="$M/earthng_ukraine.zip"; ROUTE=out/terrain/routes/hoverla-road.json ;;
    *) echo "place?"; exit 1 ;;
  esac
  while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
  [ -e "out/goal/$name" ] && { echo "skip $name (exists)"; continue; }
  echo "=== $name: $place $speed m/s $extra ($(date +%T))"
  # shellcheck disable=SC2086
  .venv/Scripts/python.exe earthng/test_world.py --out "out/goal/$name" --planet "$PLANET" \
    --route "$ROUTE" --speed "$speed" --drive-seconds "${DRIVE_S:-150}" --quality 100 --near-m 993 --far-m 3056 \
    --walkers "${WALKERS:-410}" --parked 0 --graphics Normal --replay \
    --resolution 1280x720 --renderer Vulkan --shader-cache out/terrain/shaders-live-vk \
    --mod "$PACK" --timeout 1500 $extra > "out/goal/$name.log" 2>&1
  tail -1 "out/goal/$name.log" | cut -c1-300
  .venv/Scripts/python.exe research/terrain/replay_summary.py "out/goal/$name"
  sleep 5
done
echo "=== all done ($(date +%T))"
