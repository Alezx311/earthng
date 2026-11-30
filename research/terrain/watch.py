"""Watch a game session the user is driving (research/terrain/play.sh, test_world.py --manual --probe).

    python research/terrain/watch.py out/terrain/play-nyc-2 [--every 15] [--baseline-errors N]

Every `--every` s it asks the game (earthng/probe.py) for the last frames, the tile workers, the
queue, the Lua heap and the car, counts the Lua errors in beamng.log, and appends a line to
<session>.watch.log. It ends, with the reason on its last line, when:
  closed    the game is gone (or stopped answering for 60 s)
  errors    new Lua errors in the log ("attempt to ...") since the start or --baseline-errors
  stuck     tile jobs out with the workers and none coming back for 150 s
  nolanding no landing 240 s after the start
  freeze    a frame over --freeze ms (default 1500)
  checkpoint  --minutes passed (default 12): a look at how it goes
Frames over 100 ms are marked in the log as they come (LONG); they do not end the watch.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERE / 'earthng'))
import probe  # noqa: E402

LUA = r'''
local W = extensions.e2r_world
local ok, d = pcall(function() return W.dbg() end)
local S = ok and d and d.S or {}
-- the frames since the last look, counted in the game itself (one table kept between the looks)
if not E2R_WATCH then
  E2R_WATCH = {n = 0, sum = 0, worst = 0, o33 = 0, o50 = 0, o100 = 0}
  P.task(function(dt, ms)
    local w = E2R_WATCH
    w.n, w.sum = w.n + 1, w.sum + ms
    if ms > w.worst then w.worst = ms end
    if ms > 33.4 then w.o33 = w.o33 + 1 end
    if ms > 50 then w.o50 = w.o50 + 1 end
    if ms > 100 then w.o100 = w.o100 + 1 end
  end)
end
local w = E2R_WATCH
local p = P.frames(%d)
local f = {n = w.n, mean = w.n > 0 and w.sum / w.n or 0, p50 = p.p50, p99 = p.p99, worst = w.worst}
local o33, o50, o100 = w.o33, w.o50, w.o100
w.n, w.sum, w.worst, w.o33, w.o50, w.o100 = 0, 0, 0, 0, 0, 0
local sent, done, failed, cancelled, free, workers, parked = -1, -1, -1, -1, -1, -1, 0
local okW, pool = pcall(require, 'ge/extensions/e2r/workers')
if okW and type(pool) == 'table' and pool.stats then
  local okS, s = pcall(pool.stats)
  if okS and s then
    sent, done, failed, cancelled, free, workers = s.jobs or 0, s.done or 0, s.failed or 0, s.cancelled or 0, s.free or 0, s.workers or 0
    parked = s.parkedNow or 0
  end
end
local kmh, x, y, z = -1, 0, 0, 0
local veh = getPlayerVehicle(0)
if veh then
  local v, p = veh:getVelocity(), veh:getPosition()
  kmh, x, y, z = v:length() * 3.6, p.x, p.y, p.z
end
local tiles = 0
for _ in pairs(S.tiles or {}) do tiles = tiles + 1 end
local objects = scenetree.MissionGroup and scenetree.MissionGroup.getCount and scenetree.MissionGroup:getCount() or -1
return string.format('%%s|%%.1f|%%d|%%.1f|%%.1f|%%.1f|%%.1f|%%d|%%d|%%d|%%d|%%d|%%d|%%d|%%d|%%.0f|%%.0f|%%.0f|%%.0f|%%d|%%d|%%d|%%d|%%d|%%d',
  tostring(S.state), S.now or -1, f.n, f.mean, f.p50, f.p99, f.worst, sent, done, failed, cancelled, free, workers,
  S.queue and #S.queue or -1, tiles, collectgarbage('count') / 1024, kmh, x, y, objects, S.testLanded and 1 or 0, parked, o33, o50, o100)
'''
FIELDS = ('state', 'now', 'n', 'mean', 'p50', 'p99', 'worst', 'sent', 'done', 'failed', 'cancelled', 'free', 'workers',
          'queue', 'tiles', 'heapMB', 'kmh', 'x', 'y', 'objects', 'landed', 'parked', 'o33', 'o50', 'o100')


def game_running(user):
    out = subprocess.run(['powershell', '-NoProfile', '-Command',
                          "Get-CimInstance Win32_Process -Filter \"Name like 'BeamNG%'\" | ForEach-Object { $_.CommandLine }"],
                         capture_output=True, text=True).stdout
    return str(Path(user).resolve()).lower() in out.lower().replace('/', '\\')


def lua_errors(log):
    try:
        text = log.read_text(encoding='utf8', errors='replace')
    except OSError:
        return 0, ''
    lines = [line for line in text.splitlines() if 'attempt to' in line or 'stack traceback' in line.lower()]
    real = [line for line in lines if 'attempt to' in line]
    return len(real), (real[-1][:300] if real else '')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('session', type=Path)
    p.add_argument('--every', type=float, default=15)
    p.add_argument('--baseline-errors', type=int, default=0)
    p.add_argument('--freeze', type=float, default=1500)
    p.add_argument('--minutes', type=float, default=12)
    p.add_argument('--skip-freeze-before', type=float, default=0, help="the level's clock: freezes before it are known")
    a = p.parse_args()
    user = a.session / 'user'
    log = user / 'current' / 'beamng.log'
    out = a.session.with_suffix('.watch.log')
    started = time.time()
    # frames asked each time: what the game draws between two looks, and some
    frames = 600
    last_done, done_at, silent_since, landed_at = None, time.time(), None, None
    reason = 'closed'
    with out.open('a', encoding='utf8') as fh:
        fh.write(f'# watch from {time.strftime("%H:%M:%S")}, every {a.every:g} s: ' + ' '.join(FIELDS) + '\n')
        while True:
            for _ in range(120):
                if user.exists():
                    break
                time.sleep(1)
            if time.time() - started > 90 and not game_running(user):
                break
            text = probe.run(user, LUA % frames, timeout=20).strip()
            stamp = time.strftime('%H:%M:%S')
            m = re.match(r'^"(.*)"$', text)
            if not m:
                # no answer: loading, a menu that stops the Lua, or the game is gone
                silent_since = silent_since or time.time()
                fh.write(f'{stamp} no answer ({text[:60]})\n')
                fh.flush()
                if time.time() - silent_since > 60 and not game_running(user):
                    break
                if time.time() - started > 240 and landed_at is None and time.time() - silent_since > 200:
                    reason = 'nolanding'
                    break
                time.sleep(a.every)
                continue
            silent_since = None
            row = dict(zip(FIELDS, m.group(1).split('|')))
            n = {k: float(v) for k, v in row.items() if k != 'state'}
            errors, last_error = lua_errors(log)
            # (a job parked after its scene waits for its grass turn: not out with a worker)
            out_jobs = n['sent'] - n['done'] - n['failed'] - n['cancelled'] - n['parked']
            mark = ''
            if n['worst'] > 100:
                mark += f' LONG {n["worst"]:.0f}ms'
            fh.write(f'{stamp} {row["state"]} t={n["now"]:.0f} fr {n["n"]:.0f} mean {n["mean"]:.1f} p50 {n["p50"]:.1f} p99 {n["p99"]:.1f} '
                     f'worst {n["worst"]:.0f} >33/50/100 {n["o33"]:.0f}/{n["o50"]:.0f}/{n["o100"]:.0f} | pool out {out_jobs:.0f} free {n["free"]:.0f}/{n["workers"]:.0f} done {n["done"]:.0f} '
                     f'fail {n["failed"]:.0f} | queue {n["queue"]:.0f} tiles {n["tiles"]:.0f} heap {n["heapMB"]:.0f} MB '
                     f'obj {n["objects"]:.0f} | {n["kmh"]:.0f} km/h at {n["x"]:.0f},{n["y"]:.0f} | errors {errors}{mark}\n')
            fh.flush()
            if row['state'] == 'driving' and landed_at is None:
                landed_at = time.time()
            if last_done != n['done']:
                last_done, done_at = n['done'], time.time()
            if errors > a.baseline_errors:
                reason = f'errors {errors}: {last_error}'
                break
            if out_jobs > 0 and time.time() - done_at > 150:
                reason = f'stuck: {out_jobs:.0f} jobs out, none back for {time.time() - done_at:.0f} s, free {n["free"]:.0f}/{n["workers"]:.0f}'
                break
            if landed_at is None and time.time() - started > 240:
                reason = 'nolanding'
                break
            if n['worst'] > a.freeze and n['now'] > a.skip_freeze_before and row['state'] == 'driving' and landed_at and time.time() - landed_at > 20:
                reason = f'freeze {n["worst"]:.0f} ms at t={n["now"]:.0f}'
                break
            if time.time() - started > a.minutes * 60:
                reason = 'checkpoint'
                break
            time.sleep(a.every)
        fh.write(f'# end {time.strftime("%H:%M:%S")}: {reason}\n')
    print(reason)


if __name__ == '__main__':
    main()
