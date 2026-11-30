"""The drive's GE Lua by function (test_world.py --sample-drive -> result.driveSamples).

  python research/perf/drive_samples.py out/perf/p43-user-s [--top 40]

A sample every 1 ms of GE Lua while the test drives (jit.profile 'i1': it counts the VM's own time, the
collector's steps inside it too). Per row: the share of the samples and the ms a frame it stands for
(the samples over the drive's frames).
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('dirs', nargs='+')
    p.add_argument('--top', type=int, default=40)
    a = p.parse_args()
    for d in a.dirs:
        g = json.loads((Path(d) / 'report.json').read_text(encoding='utf8')).get('game', {})
        ds = g.get('driveSamples') or {}
        n = ds.get('n') or 0
        frames = ds.get('frames') or (g.get('driveFrames') or {}).get('frames') or 1
        print(f'== {Path(d).name}: {n} samples over {frames} frames = {n / frames:.2f} ms of GE Lua a frame')
        if ds.get('state'):
            print('  by VM state (I interpreted, N compiled, C in C, G collector, J JIT): ' + ', '.join(
                f'{k} {v / frames:.2f} ms' for k, v in sorted(ds['state'].items(), key=lambda kv: -kv[1]))
                + f'  ({ds.get("calls")} callbacks)')
        for kind in ('top', 'chain'):
            print(f'  -- {kind}')
            for where, k in (ds.get(kind) or [])[:a.top]:
                print(f'  {100 * k / max(n, 1):5.1f} %  {k / frames:5.2f} ms  {where}')
        # by module (the file of the top function)
        mods = Counter()
        for where, k in ds.get('top') or []:
            m = re.match(r'^(.*?):\d+$', where)
            mods[m.group(1) if m else where] += k
        print('  -- by file (of the 150 top rows)')
        for m, k in mods.most_common(25):
            print(f'  {100 * k / max(n, 1):5.1f} %  {k / frames:5.2f} ms  {m}')


if __name__ == '__main__':
    main()
