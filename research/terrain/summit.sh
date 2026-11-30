#!/usr/bin/env bash
# Stills from Hoverla's summit (48.160278, 24.500278; 2061 m), eight ways round: the far view's test.
#   summit.sh <name> <planet zip> ["more test_world.py arguments"]
# The camera stands 2.5 m over the summit and looks at a point 15 km off, 1300 m above the sea (a
# few degrees down, at the valleys and the ridges beyond). Each view waits until loading stops
# (VIEW_SETTLE s at most, 150). Stills and report: out/terrain/<name>.
# Vulkan with a copy of the live profile's shader cache; the live mods folder is only read.
cd /c/js/EarthNG || exit 1
LIVE="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current"
M="$LIVE/mods"
NAME="$1"; PLANET="$2"; EXTRA="$3"
LAT=48.160278; LON=24.500278
[ -d out/terrain/shaders-live-vk ] || cp -r "$LIVE/temp/shaders" out/terrain/shaders-live-vk
while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
[ -e "out/terrain/$NAME" ] && { echo "skip $NAME (exists)"; exit 0; }
V="$LAT,$LON,2.5"
# shellcheck disable=SC2086
.venv/Scripts/python.exe earthng/test_world.py --out "out/terrain/$NAME" --planet "$PLANET" \
  --lat "$LAT" --lon "$LON" --gallery --only-views --view-settle "${VIEW_SETTLE:-150}" \
  --geo-view "n:$V:48.2953,24.5003,1300a" --geo-view "ne:$V:48.2557,24.6435,1300a" \
  --geo-view "e:$V:48.1603,24.7028,1300a" --geo-view "se:$V:48.0648,24.6435,1300a" \
  --geo-view "s:$V:48.0253,24.5003,1300a" --geo-view "sw:$V:48.0648,24.3571,1300a" \
  --geo-view "w:$V:48.1603,24.2978,1300a" --geo-view "nw:$V:48.2557,24.3571,1300a" \
  --quality "${QUALITY:-100}" --graphics Normal --resolution 1280x720 --renderer Vulkan \
  --shader-cache out/terrain/shaders-live-vk --mod "${UKRAINE:-$M/earthng_ukraine.zip}" --timeout 2400 $EXTRA \
  > "out/terrain/$NAME.log" 2>&1
tail -1 "out/terrain/$NAME.log" | cut -c1-300
echo "=== $NAME done ($(date +%T))"
