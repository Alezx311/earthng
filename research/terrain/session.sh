#!/usr/bin/env bash
# A manual test session for the terrain probes: land, wait, run probe files in turn, save their
# answers, close the game. (After research/perf/probe_session.sh.)
#   session.sh <name> <probe.lua[,probe2.lua...]> [lat lon] [probe timeout s]
# The planet is a copy of the live one (out/terrain/planet.zip, made once), the shader cache a copy
# of the live profile's (the user's game runs Vulkan). The live mods folder is only read.
# The answers land in out/terrain/<name>.<probe file name>.txt; the session's folder in out/terrain/<name>.
# SESSION_EXTRA: more test_world.py arguments. PLANET: another planet ZIP (out/terrain/planet-ground.zip:
# the tree's Lua and the terrain materials of ground_materials.py, by research/perf/patch_planet.py).
cd /c/js/EarthNG || exit 1
LIVE="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current"
M="$LIVE/mods"
NAME="$1"; PROBE="$2"; LAT="${3:-50.87}"; LON="${4:-30.73}"; PT="${5:-600}"
mkdir -p out/terrain
[ -f out/terrain/planet.zip ] || cp "$M/earthng_planet.zip" out/terrain/planet.zip
[ -d out/terrain/shaders-live-vk ] || cp -r "$LIVE/temp/shaders" out/terrain/shaders-live-vk
while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
rm -rf "out/terrain/${NAME:?}"
.venv/Scripts/python.exe earthng/test_world.py --out "out/terrain/$NAME" --planet "${PLANET:-out/terrain/planet.zip}" \
  --lat "$LAT" --lon "$LON" --manual --probe --quality 50 --graphics Normal --resolution 1280x720 \
  --renderer Vulkan --shader-cache out/terrain/shaders-live-vk --mod "$M/earthng_kyiv-oblast.zip" \
  --timeout 1500 $SESSION_EXTRA > "out/terrain/$NAME.log" 2>&1 &
# the profile folder appears once the session starts
for _ in $(seq 1 120); do [ -d "out/terrain/$NAME/user" ] && break; sleep 2; done
.venv/Scripts/python.exe earthng/probe.py --user "out/terrain/$NAME/user" --wait-landed --timeout 600 || echo "not landed"
# the first tiles round the car
sleep 45
IFS=',' read -ra PROBES <<< "$PROBE"
for one in "${PROBES[@]}"; do
  .venv/Scripts/python.exe earthng/probe.py --user "out/terrain/$NAME/user" --timeout "$PT" -f "$one" \
    > "out/terrain/$NAME.$(basename "$one" .lua).txt" 2>&1
  echo "probe $one exit $?"
done
taskkill //F //IM BeamNG.drive.x64.exe > /dev/null 2>&1
wait
echo "=== $NAME done"
