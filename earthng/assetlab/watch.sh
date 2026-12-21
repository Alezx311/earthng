#!/bin/bash
# Watches the workers on the rented machine and ends with one line when something is wrong or the
# list is done:  bash watch.sh "-p 41128 root@84.68.6.50" [library folder on this PC]
# Wrong: no new picture for 6 minutes, fewer workers than cards, no answer three times running,
# under 3 GB of disk left, or this PC's sync log untouched for 20 minutes.
box=$1
lib=${2:-/c/js/EarthNG/data/library2d}
miss=0
while true; do
    out=$(ssh -o BatchMode=yes -o ConnectTimeout=20 $box 'python3 - <<EOF
import glob, json, os, shutil, subprocess, time
rows = [json.loads(l) for f in glob.glob("/workspace/lib/manifest-*.jsonl") for l in open(f, encoding="utf8") if l.strip()]
made = {r["id"] for r in rows}
jobs = len(rows) + sum(1 for l in open("/workspace/run/queue.jsonl", encoding="utf8") if l.strip() and json.loads(l)["id"] not in made)
workers = int(subprocess.run("pgrep -fc \"python3 [w]orker.py\"", shell=True, capture_output=True, text=True).stdout or 0)
cards = len(subprocess.run("nvidia-smi --query-gpu=index --format=csv,noheader", shell=True, capture_output=True, text=True).stdout.split())
age = int(time.time() - max(r["at"] for r in rows)) if rows else 0
print("STATE", len(rows), jobs, workers, cards, age, shutil.disk_usage("/workspace").free // 2**30)
EOF' 2>/dev/null | tr -d '\r' | grep '^STATE')
    if [ -z "$out" ]; then
        miss=$((miss + 1))
        [ "$miss" -ge 3 ] && { echo "NO ANSWER from the machine three times running"; exit 1; }
        sleep 60; continue
    fi
    miss=0
    set -- $out
    made=$2 jobs=$3 workers=$4 cards=$5 age=$6 free=$7
    [ "$made" -ge "$jobs" ] && { echo "DONE $made of $jobs"; exit 0; }
    [ "$workers" -lt "$cards" ] && { echo "WORKERS $workers of $cards running, $made of $jobs made"; exit 1; }
    [ "$age" -gt 360 ] && { echo "STALLED no picture for $age s, $made of $jobs made"; exit 1; }
    [ "$free" -lt 3 ] && { echo "DISK $free GB left on the machine, $made of $jobs made"; exit 1; }
    if [ -f "$lib/sync.log" ] && [ $(( $(date +%s) - $(stat -c %Y "$lib/sync.log") )) -gt 1200 ]; then
        echo "SYNC the log on this PC is older than 20 minutes, $made of $jobs made"; exit 1
    fi
    sleep 180
done
