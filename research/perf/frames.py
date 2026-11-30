"""The stutter of drives side by side: what a player feels, from each frame's length.

    python research/perf/frames.py out/perf/base-d1 out/perf/x-d1 ...

Reads report.json (earthng/test_world.py). Besides mean and p99 it counts what reads as a stutter:
frames over 33/50/100 ms, a frame over 1.5x/2x the median of the 15 before it (a spike the eye
catches), and the engine's own smoothing (pace.lua): runs of two slow frames in a row. From the
ledger's series (world.lua LIMIT.ledger, planets from 28.11.2026 on) when there is one, else from
driveFrames. --long N prints the N longest frames with the engine's parts.
"""
import argparse
import json
import statistics
from pathlib import Path


def load(folder):
    path = Path(folder)
    report = json.loads((path / 'report.json' if path.is_dir() else path).read_text(encoding='utf-8'))
    return report.get('game') or {}


def stutter(series):
    out = {'frames': len(series)}
    if not series:
        return out
    s = sorted(series)
    out['mean'] = sum(series) / len(series)
    out['p50'] = s[len(s) // 2]
    out['p95'] = s[int(len(s) * .95)]
    out['p99'] = s[int(len(s) * .99)]
    out['p999'] = s[min(len(s) - 1, int(len(s) * .999))]
    out['worst'] = s[-1]
    for limit in (25, 33.4, 50, 100):
        out[f'>{limit:g}'] = sum(1 for v in series if v > limit)
    spikes15 = spikes2 = pairs = 0
    window = []
    for k, v in enumerate(series):
        if len(window) >= 15:
            med = statistics.median(window)
            if v > 1.5 * med and v - med > 6:
                spikes15 += 1
            if v > 2 * med and v - med > 10:
                spikes2 += 1
        window.append(v)
        if len(window) > 15:
            window.pop(0)
        if k and v > 33.4 and series[k - 1] > 33.4:
            pairs += 1
    out['spike1.5x'] = spikes15
    out['spike2x'] = spikes2
    out['slow pairs'] = pairs
    # the time the player spent in frames over 33 ms, share of the drive
    total = sum(series)
    out['ms in >33 %'] = 100 * sum(v for v in series if v > 33.4) / total
    # frame-to-frame jitter: mean |dt - dt_prev|
    out['jitter ms'] = sum(abs(series[k] - series[k - 1]) for k in range(1, len(series))) / max(1, len(series) - 1)
    return out


def drive_series(g):
    """The ledger's frames of the drive only: planets before 28.11 late kept recording after it (the
    test's brake to a standstill and the overview camera, 290-300 ms frames)."""
    series = ((g.get('ledger') or {}).get('series')) or []
    if isinstance(series, dict):
        series = [series[k] for k in sorted(series, key=int)]
    n = (g.get('driveFrames') or {}).get('frames')
    return series[:n] if n else series


def drive_end(g, drive_s):
    """The level's clock (s) at the drive's end: the touch-down (ready + 3 s warm-up + descent) and the
    drive's seconds on that clock (it stands still in a long frame); None when the report lacks them."""
    ready, descent = g.get('readyAt'), g.get('spawnSeconds')
    if ready is None or descent is None:
        return None
    return ready + 3 + descent + drive_s + .3


def main():
    p = argparse.ArgumentParser()
    p.add_argument('folders', nargs='+')
    p.add_argument('--long', type=int, default=0)
    p.add_argument('--drive-s', type=float, default=150, help='seconds of the drive (runs.sh DRIVE_S)')
    a = p.parse_args()
    games = [load(f) for f in a.folders]
    names = [Path(f).name[:14] for f in a.folders]
    rows = []
    for g in games:
        series = drive_series(g)
        st = stutter(series) if series else {}
        if not series:
            d = g.get('driveFrames') or {}
            st = {'frames': d.get('frames'), 'mean': d.get('meanFrameMs'), 'p50': d.get('p50FrameMs'),
                  'p99': d.get('p99FrameMs'), '>33.4': d.get('over33'), '>100': d.get('over100'),
                  'worst': d.get('worstFrameMs'), 'slow pairs': d.get('slowPairs15')}
        st['travelled m'] = g.get('travelledM')
        st['tiles built'] = (g.get('native') or {}).get('built')
        st['jobs done'] = ((g.get('native') or {}).get('pool') or {}).get('done')
        rows.append(st)
    keys = []
    for st in rows:
        for k in st:
            if k not in keys:
                keys.append(k)
    width = max(len(k) for k in keys)
    print(' ' * width + '  ' + '  '.join(f'{n:>14}' for n in names))
    for k in keys:
        vals = []
        for st in rows:
            v = st.get(k)
            vals.append('-' if v is None else (f'{v:.1f}' if isinstance(v, float) else str(v)))
        print(f'{k:<{width}}  ' + '  '.join(f'{v:>14}' for v in vals))
    if a.long:
        for name, g in zip(names, games):
            long = (g.get('ledger') or {}).get('long') or []
            if isinstance(long, dict):
                long = list(long.values())
            end = drive_end(g, a.drive_s)
            if end is not None:
                long = [r for r in long if r[0] <= end]
            long = sorted(long, key=lambda r: -r[1])[:a.long]
            print(f'\n{name}: longest frames  [s, ms, cause, VLUA, Render, Shadows, Lua, LuaGC, Ticking, did]')
            for r in long:
                print('  ', r)


if __name__ == '__main__':
    main()
