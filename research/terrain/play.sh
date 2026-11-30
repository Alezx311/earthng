#!/usr/bin/env bash
# A session the user drives: the game lands and hands the car over; it runs until the game is closed.
#   play.sh <name> <nyc|hoverla|summit|rural> [planet zip] ["more test_world.py arguments"]
# The probe mod is in (earthng/probe.py --user out/terrain/<name>/user "<lua>" runs Lua while the
# user drives). Report and the frame ledger: out/terrain/<name>/report.json once the game is closed.
# 1920x1080 window, Vulkan, a copy of the live profile's shader cache; the live mods are only read.
cd /c/js/EarthNG || exit 1
LIVE="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current"
M="$LIVE/mods"
NAME="$1"; PLACE="$2"; PLANET="${3:-out/terrain/planet.zip}"; EXTRA="$4"
case "$PLACE" in
  nyc)     LAT=40.7580;   LON=-73.9855;  PACK="$M/earthng_us-new-york.zip" ;;
  hoverla) LAT=48.2000;   LON=24.5500;   PACK="$M/earthng_ukraine.zip" ;;
  summit)  LAT=48.160278; LON=24.500278; PACK="$M/earthng_ukraine.zip" ;;
  rural)   LAT=50.86;     LON=30.78;     PACK="$M/earthng_kyiv-oblast.zip" ;;
  *) echo "place: nyc, hoverla, summit or rural"; exit 1 ;;
esac
[ -d out/terrain/shaders-live-vk ] || cp -r "$LIVE/temp/shaders" out/terrain/shaders-live-vk
while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
rm -rf "out/terrain/${NAME:?}"
# shellcheck disable=SC2086
.venv/Scripts/python.exe earthng/test_world.py --out "out/terrain/$NAME" --planet "$PLANET" \
  --lat "$LAT" --lon "$LON" --manual --probe --sound --quality "${QUALITY:-50}" --graphics "${GRAPHICS:-Normal}" \
  --resolution "${RESOLUTION:-1920x1080}" --renderer Vulkan --shader-cache out/terrain/shaders-live-vk \
  --mod "$PACK" --timeout 7200 $EXTRA > "out/terrain/$NAME.log" 2>&1
tail -1 "out/terrain/$NAME.log" | cut -c1-400
echo "=== $NAME closed ($(date +%T))"
