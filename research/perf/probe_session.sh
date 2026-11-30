#!/usr/bin/env bash
# A manual test session with the probe: land, wait, run probe files in turn, save their answers, close the game.
#   probe_session.sh <planet> <name> <probe.lua[,probe2.lua...]> [lat lon] [probe timeout s]
# PROBE_EXTRA: more test_world.py arguments (e.g. "--renderer Vulkan --shader-cache out/perf/shaders-live-vk").
# The answers land in out/perf/<name>.<probe file name>.txt; the session's folder in out/perf/<name>.
cd /c/js/EarthNG || exit 1
M="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current/mods"
PLANET="$1"; NAME="$2"; PROBE="$3"; LAT="${4:-50.4504}"; LON="${5:-30.5245}"; PT="${6:-400}"
while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
rm -rf "out/perf/$NAME"
.venv/Scripts/python.exe earthng/test_world.py --out "out/perf/$NAME" --planet "$PLANET" --lat "$LAT" --lon "$LON" \
  --manual --probe --quality 100 --graphics Normal --resolution 1280x720 --mod "$M/earthng_kyiv-oblast.zip" \
  --timeout 1500 $PROBE_EXTRA > "out/perf/$NAME.log" 2>&1 &
# the profile folder appears once the session starts
for _ in $(seq 1 120); do [ -d "out/perf/$NAME/user" ] && break; sleep 2; done
.venv/Scripts/python.exe earthng/probe.py --user "out/perf/$NAME/user" --wait-landed --timeout 600 || echo "not landed"
# a few seconds for the first tiles round the car
sleep 40
IFS=',' read -ra PROBES <<< "$PROBE"
for one in "${PROBES[@]}"; do
  .venv/Scripts/python.exe earthng/probe.py --user "out/perf/$NAME/user" --timeout "$PT" -f "$one"     > "out/perf/$NAME.$(basename "$one" .lua).txt" 2>&1
  echo "probe $one exit $?"
done
taskkill //F //IM BeamNG.drive.x64.exe > /dev/null 2>&1
wait
echo "=== $NAME done"
