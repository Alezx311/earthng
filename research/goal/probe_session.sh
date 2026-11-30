#!/usr/bin/env bash
# A manual session with the probe (after research/perf/probe_session.sh): land, wait, run probe files
# in turn, keep their answers and stills, close the game.
#   probe_session.sh <planet> <name> <probe.lua[,probe2.lua...]> [lat lon] ["more test_world.py arguments"]
# Answers: out/goal/<name>.<probe>.txt; stills: out/goal/<name>/user/e2r_probe.
cd /c/js/EarthNG || exit 1
M="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current/mods"
PLANET="$1"; NAME="$2"; PROBE="$3"; LAT="${4:-50.86}"; LON="${5:-30.78}"; EXTRA="$6"
while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
rm -rf "out/goal/$NAME"
# shellcheck disable=SC2086
.venv/Scripts/python.exe earthng/test_world.py --out "out/goal/$NAME" --planet "$PLANET" --lat "$LAT" --lon "$LON" \
  --manual --probe --quality 50 --graphics Normal --resolution 1280x720 --renderer Vulkan \
  --shader-cache out/terrain/shaders-live-vk --mod "$M/earthng_kyiv-oblast.zip" --timeout 1500 $EXTRA > "out/goal/$NAME.log" 2>&1 &
for _ in $(seq 1 120); do [ -d "out/goal/$NAME/user" ] && break; sleep 2; done
.venv/Scripts/python.exe earthng/probe.py --user "out/goal/$NAME/user" --wait-landed --timeout 600 || echo "not landed"
sleep 30
IFS=',' read -ra PROBES <<< "$PROBE"
for one in "${PROBES[@]}"; do
  .venv/Scripts/python.exe earthng/probe.py --user "out/goal/$NAME/user" --timeout 180 -f "$one" > "out/goal/$NAME.$(basename "$one" .lua).txt" 2>&1
  echo "probe $one exit $?"
done
grep -c "attempt to\|stack traceback" "out/goal/$NAME/user/beamng.log" 2>/dev/null
taskkill //F //IM BeamNG.drive.x64.exe > /dev/null 2>&1
wait
echo "=== $NAME done"
