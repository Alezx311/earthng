#!/usr/bin/env bash
# Walkers run down by the player's car (earthng/probe/ped_hit.lua), a sheet of stills a hit:
#   ped_session.sh <planet> <name> ["speed:name:throttle:after ..."]
# Kyiv centre, 600 walkers. Answers: out/goal/<name>.hit_<n>.txt, sheets out/goal/<name>.hit_<n>.jpg.
cd /c/js/EarthNG || exit 1
M="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current/mods"
PLANET="$1"; NAME="$2"; HITS="${3:-13.9:a:0.6:4 27.8:b:0.6:4 8.3:c:0.5:4}"
while tasklist | grep -qi "BeamNG.drive"; do sleep 3; done
rm -rf "out/goal/$NAME"
.venv/Scripts/python.exe earthng/test_world.py --out "out/goal/$NAME" --planet "$PLANET" --lat 50.4504 --lon 30.5245 \
  --manual --probe --quality 50 --walkers 600 --graphics Normal --resolution 1280x720 --renderer Vulkan \
  --shader-cache out/terrain/shaders-live-vk --mod "$M/earthng_kyiv-oblast.zip" --timeout 1500 > "out/goal/$NAME.log" 2>&1 &
for _ in $(seq 1 120); do [ -d "out/goal/$NAME/user" ] && break; sleep 2; done
.venv/Scripts/python.exe earthng/probe.py --user "out/goal/$NAME/user" --wait-landed --timeout 600 || echo "not landed"
sleep 45
for one in $HITS; do
  IFS=':' read -r speed n thr after <<< "$one"
  .venv/Scripts/python.exe earthng/probe.py --user "out/goal/$NAME/user" \
    "_G.__hit = {speed = $speed, name = '$n', throttle = $thr, after = $after} return 1" > /dev/null 2>&1
  .venv/Scripts/python.exe earthng/probe.py --user "out/goal/$NAME/user" -f earthng/probe/ped_hit.lua --timeout 120 \
    > "out/goal/$NAME.hit_$n.txt" 2>&1
  echo "hit $n ($speed m/s) exit $?"
  sleep 3
  .venv/Scripts/python.exe earthng/probe/strip.py "out/goal/$NAME/user/current/e2r_probe" "hit_$n" "out/goal/$NAME.hit_$n.jpg" --cols 8 --every 2 --count 48 --width 320 2>&1 | tail -1
done
.venv/Scripts/python.exe earthng/probe.py --user "out/goal/$NAME/user" "local s = extensions.e2r_world.dbg().S; return s.walk and s.walk.P and s.walk.P.stats" > "out/goal/$NAME.stats.txt" 2>&1
taskkill //F //IM BeamNG.drive.x64.exe > /dev/null 2>&1
wait
echo "=== $NAME done"
