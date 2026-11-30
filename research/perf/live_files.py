"""Live shape files of a drive, by layer, against its frames (out/perf reports with result.liveShapes*).

  python research/perf/live_files.py out/perf/p40-long-a out/perf/p40-reach-a ...

From each report.json: the reach (result.reach), the live TSStatic and their distinct files at the
drive's start and end by layer (world.lua LIMIT.liveShapes), the frames over 33 / 50 / 100 ms, p99,
and the shape-only frames' median length and RenderShadows (out/perf probe-shscale2: a new file's S
hit ~6.3 ms + 0.007 ms a live file).
"""
import json
import statistics
import sys
from pathlib import Path


def med(values):
    return statistics.median(values) if values else 0


def main(paths):
    for path in paths:
        report = json.loads((Path(path) / 'report.json').read_text(encoding='utf8'))
        game = report.get('game', {})
        df = game.get('driveFrames') or {}
        print(f'== {Path(path).name}  reach {game.get("reach")}  travelled {game.get("travelledM") or 0:.0f} m')
        print(f'  frames {df.get("frames")} p50 {df.get("p50FrameMs")} p99 {df.get("p99FrameMs")} >33 {df.get("over33")}'
              f' >100 {df.get("over100")} worst {df.get("worstFrameMs", 0):.0f}')
        print(f'  farTaken {game.get("farTaken")} farDrops {game.get("farDrops")} takes {game.get("takes")}'
              f' horizonCovered {game.get("horizonCovered")}')
        lp = game.get('luaProfile') or {}
        if lp:
            print(f'  GE heap {lp.get("heapKb", 0) / 1024:.0f} MB, cycles {(lp.get("gc") or {}).get("cycles")},'
                  f' garbage {lp.get("garbageKbPerFrame", 0):.0f} KB a frame')
        parts = (game.get('ledger') or {}).get('partsMs') or {}
        nfr0 = (game.get('ledger') or {}).get('frames') or 1
        if parts:
            print('  GE Lua parts a frame: ' + ', '.join(f'{k} {v / nfr0:.2f}' for k, v in
                                                     sorted(parts.items(), key=lambda kv: -kv[1])[:9]))
        for tag in ('liveShapesStart', 'liveShapesEnd'):
            live = game.get(tag) or {}
            by = live.get('by') or {}
            parts = ', '.join(f'{k} {v[1]}/{v[0]}' for k, v in sorted(by.items(), key=lambda kv: -kv[1][1]))
            print(f'  {tag:16s} statics {live.get("statics")} files {live.get("files")} (files/statics): {parts}')
        shapes = (game.get('ledger') or {}).get('shapes') or []
        if shapes:
            print(f'  shape-only frames {len(shapes)}: median {med([s[2] for s in shapes]):.1f} ms,'
                  f' S {med([s[4] for s in shapes]):.1f}, over 33 {sum(1 for s in shapes if s[2] > 33.4)},'
                  f' over 50 {sum(1 for s in shapes if s[2] > 50)}')
            # (S by minute of the drive, where the rows carry the time: shapes[13])
            by_min = {}
            for s in shapes:
                if len(s) > 13 and s[13]:
                    by_min.setdefault(int(s[13] // 60), []).append(s[4])
            if by_min:
                print('  S by minute ' + ' '.join(f'{k}:{med(v):.1f}' for k, v in sorted(by_min.items())))
        led = game.get('ledger') or {}
        eng, nfr = led.get('engine') or {}, led.get('frames') or 1
        print('  a frame: ' + ', '.join(f'{k} {eng.get(k, 0) / nfr:.2f}' for k in
              ('FramePresent', 'Render', 'RenderShadows', 'PhysicsAndVLUA', 'Lua', 'LuaGC')))
        series = led.get('series') or []
        if series and isinstance(series[0], (int, float)):
            n = len(series)
            print('  first ' + str(n) + ' frames over 16.7 / 25 / 33: ' + ' / '.join(
                f'{100 * sum(1 for x in series if x > t) / n:.2f} %' for t in (16.7, 25, 33.4)))
        procs = game.get('procsBy') or {}
        if procs:
            print('  meshes ' + ', '.join(f'{k} {v[0]} ({v[2] // 1000}k tris, {v[3]} ms)' for k, v in sorted(procs.items())))
        bands = led.get('bands') or {}
        for band in ('33-50', '50-100', '100+'):
            row = bands.get(band) or {}
            print(f'  {band:6s} ' + ', '.join(f'{k} {v[0]}' for k, v in sorted(row.items(), key=lambda kv: -kv[1][0])[:7]))
        pool = (game.get('native') or {}).get('pool') or {}
        tl = pool.get('tlDrive') or []
        print(f'  worker writes >40 ms {sum(1 for x in tl if " write " in x)}, slices over {sum(v[0] for v in (pool.get("over") or {}).values())}')


if __name__ == '__main__':
    main(sys.argv[1:])
