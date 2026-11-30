"""What a drive put in, by layer: shape files and meshes, and what their frames cost (out/perf reports).

  python research/perf/layers.py out/perf/p29-vk-b out/perf/p31-vk-a ...

From each report.json: result.shapesBy (files, (file, material) pairs, triangles), result.procsBy
(meshes, pairs, triangles, call ms), the ledger's frames that put in only shapes (ledger.shapes) or
only meshes (ledger.procs) with their median length and RenderShadows, and the bands' shape, mesh
and LuaGC frames over 33 ms.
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
        led = game.get('ledger', {})
        print(f'== {Path(path).name}')
        for slot, row in sorted((game.get('shapesBy') or {}).items()):
            print(f'  shapes {slot:12s} files {row[0]:5d} pairs {row[1]:6d} tris {row[2]:9d}')
        for slot, row in sorted((game.get('procsBy') or {}).items()):
            print(f'  meshes {slot:12s} count {row[0]:5d} pairs {row[1]:6d} tris {row[2]:9d} call {row[3]:6d} ms'
                  f' ({row[3] / max(1, row[0]):.1f} a mesh)')
        shapes = led.get('shapes') or []
        procs = led.get('procs') or []
        if shapes:
            print(f'  shape-only frames {len(shapes)}: median {med([s[2] for s in shapes]):.1f} ms, S {med([s[4] for s in shapes]):.1f},'
                  f' Lua {med([s[6] for s in shapes]):.1f}, over 33: {sum(1 for s in shapes if s[2] > 33.4)}')
        # (by the layer of the frame's file, where the ledger has it: shapes[10])
        by = {}
        for sh in shapes:
            if len(sh) > 10 and sh[10]:
                by.setdefault(sh[10], []).append(sh)
        for slot, rows in sorted(by.items(), key=lambda kv: -len(kv[1])):
            print(f'    {slot:14s} {len(rows):4d} frames: median {med([r[2] for r in rows]):.1f} ms, mats {med([r[0] for r in rows]):.0f},'
                  f' over 33: {sum(1 for r in rows if r[2] > 33.4)}')
        # (the Lua parts of the shape frames over 33 ms, where the ledger has them: shapes[11])
        slow = [sh for sh in shapes if len(sh) > 11 and sh[2] > 33.4]
        for sh in sorted(slow, key=lambda r: -r[2])[:12]:
            print(f'      {sh[2]:5.1f} ms {sh[0]} mats S {sh[4]:4.1f} Lua {sh[6]:4.1f} {sh[10] or "":10s} {sh[11]}')
        if procs:
            print(f'  mesh-only frames {len(procs)}: median {med([p[3] for p in procs]):.1f} ms, S {med([p[5] for p in procs]):.1f},'
                  f' Lua {med([p[7] for p in procs]):.1f}, tris {med([p[2] for p in procs]):.0f}, over 33: {sum(1 for p in procs if p[3] > 33.4)}')
        bands = led.get('bands') or {}
        for band in ('17-33', '33-50', '50-100', '100+'):
            row = bands.get(band) or {}
            parts = ', '.join(f'{k} {v[0]}' for k, v in sorted(row.items(), key=lambda kv: -kv[1][0])[:8])
            print(f'  {band:6s} {parts}')


if __name__ == '__main__':
    main(sys.argv[1:])
