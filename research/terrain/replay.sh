#!/usr/bin/env bash
# The goal's measure (30.11): a replay at 250 km/h, and what is missing ahead of the camera.
#   replay.sh <name> <planet zip> [nyc|hoverla] ["more test_world.py arguments"]
# nyc: Manhattan from Times Square (out/terrain/routes/nyc20.json, 10.8 km); hoverla: the valley road
# (out/terrain/routes/hoverla-road.json). SPEED (69 m/s), DRIVE_S (150). Prints the summary line:
# the share of frames with no road / scene 4, 8 and 12 s ahead and no ground 2 km ahead, the pool's
# jobs (sent / done / cancelled), the workers' duty and the frames. Report: out/terrain/<name>.
cd /c/js/EarthNG || exit 1
M="/c/Users/Alezx311/AppData/Local/BeamNG/BeamNG.drive/current/mods"
NAME="$1"; PLANET="$2"; PLACE="${3:-nyc}"; EXTRA="$4"
case "$PLACE" in
  nyc)     export PACK="$M/earthng_us-new-york.zip" ROUTE=out/terrain/routes/nyc20.json ;;
  hoverla) export PACK="$M/earthng_ukraine.zip" ROUTE=out/terrain/routes/hoverla-road.json ;;
  *) echo "place: nyc or hoverla"; exit 1 ;;
esac
export SPEED="${SPEED:-69}" DRIVE_S="${DRIVE_S:-150}"
bash research/terrain/drives.sh "$PLANET" "$NAME" "--replay $EXTRA" > "out/terrain/$NAME.drives.log" 2>&1
.venv/Scripts/python.exe research/terrain/replay_summary.py "out/terrain/$NAME"
