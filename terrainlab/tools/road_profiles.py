"""How the ground meets a road in the stock levels: cross profiles off the road's edge.

Every drivable road of an extracted level is walked every 4 m; on each side the ground is read
from the edge outwards (0 .. 30 m, every 0.5 m), as height over the road's edge there. A side is
then one of three by where its ground stands 20 m out:

    level   within +-0.6 m of the road      -> shoulder, ditch, verge
    up      higher (the road is cut in)     -> cut bank and its ditch
    down    lower (the road is on a fill)   -> embankment

and the tool keeps the 25 / 50 / 75 % heights at every distance for paved and unpaved roads:
terrainlab/knowledge/beamng_road_profiles.json, a sheet of curves in out/terrainlab/roads/.

    python terrainlab/tools/road_profiles.py [levels]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import core  # noqa: E402
from tools.terrain_analyzer import KNOWLEDGE, NATURAL, drivable  # noqa: E402

REACH, STEP, ALONG = 30.0, 0.5, 4.0
FAR, LEVEL = 20.0, 0.6
SIDES = ('level', 'up', 'down')


def paved(road: dict) -> bool:
    name = (road.get('material') or '').lower()
    return not any(word in name for word in ('dirt', 'sand', 'mud', 'gravel', 'trail', 'track', 'grass'))


def bilinear(h: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    n = h.shape[0]
    x, y = np.clip(x, 0, n - 1.001), np.clip(y, 0, n - 1.001)
    ix, iy = x.astype(int), y.astype(int)
    tx, ty = x - ix, y - iy
    return (h[iy, ix] * (1 - tx) + h[iy, ix + 1] * tx) * (1 - ty) + (h[iy + 1, ix] * (1 - tx) + h[iy + 1, ix + 1] * tx) * ty


def profiles(level: str):
    """{(paved, side): float32 [k, m]} heights over the road edge, m = REACH / STEP + 1 distances."""
    h, layers, meta = core.load(level)
    sq, (ox, oy, _) = meta['square'], meta['origin']
    offsets = np.arange(0, REACH + STEP / 2, STEP)
    far = int(FAR / STEP)
    out = {(p, s): [] for p in (True, False) for s in SIDES}
    lim = h.shape[0] * sq
    for road in meta['roads']:
        if not drivable(road) or road.get('class') != 'DecalRoad':
            continue
        nodes = np.array([n[:4] for n in road['nodes']], np.float64)
        seg = np.diff(nodes[:, :2], axis=0)
        length = np.hypot(seg[:, 0], seg[:, 1])
        if length.sum() < 2 * ALONG:
            continue
        run = np.concatenate(([0], np.cumsum(length)))
        s = np.arange(ALONG, run[-1] - ALONG / 2, ALONG)
        k = np.clip(np.searchsorted(run, s) - 1, 0, len(seg) - 1)
        t = ((s - run[k]) / np.maximum(length[k], 1e-6))[:, None]
        pos = nodes[k, :2] + seg[k] * t
        width = nodes[k, 3] + (nodes[k + 1, 3] - nodes[k, 3]) * t[:, 0]
        tangent = seg[k] / np.maximum(length[k], 1e-6)[:, None]
        normal = np.stack([-tangent[:, 1], tangent[:, 0]], 1)
        is_paved = paved(road)
        for side in (1, -1):
            d = (width[:, None] / 2 + offsets[None, :]) * side
            x = pos[:, 0:1] + normal[:, 0:1] * d
            y = pos[:, 1:2] + normal[:, 1:2] * d
            inside = ((x > ox + 8) & (x < ox + lim - 8) & (y > oy + 8) & (y < oy + lim - 8)).all(1)
            z = bilinear(h, (x - ox) / sq, (y - oy) / sq)
            rel = (z - z[:, 0:1])[inside]
            if not len(rel):
                continue
            end = rel[:, far]
            out[(is_paved, 'level')].append(rel[np.abs(end) <= LEVEL])
            out[(is_paved, 'up')].append(rel[end > LEVEL])
            out[(is_paved, 'down')].append(rel[end < -LEVEL])
    return {key: np.concatenate(parts).astype(np.float32) if parts else np.zeros((0, len(offsets)), np.float32)
            for key, parts in out.items()}, offsets


def sheet(path: Path, curves: dict, offsets: np.ndarray) -> None:
    from PIL import Image, ImageDraw
    cell_w, cell_h, pad = 520, 260, 34
    keys = [(p, s) for p in (True, False) for s in SIDES]
    image = Image.new('RGB', (cell_w * 3, cell_h * 2), 'white')
    draw = ImageDraw.Draw(image)
    for index, key in enumerate(keys):
        cx, cy = index % 3 * cell_w, index // 3 * cell_h
        data = curves.get(key)
        draw.text((cx + pad, cy + 6), f"{'paved' if key[0] else 'unpaved'}, side goes {key[1]}: n={0 if data is None else data['n']}", fill='black')
        if not data or not data['n']:
            continue
        lo = min(min(data['p25']), -1.5)
        hi = max(max(data['p75']), 1.5)

        def at(d, z, cx=cx, cy=cy, lo=lo, hi=hi):
            return cx + pad + d / REACH * (cell_w - 2 * pad), cy + cell_h - pad - (z - lo) / (hi - lo) * (cell_h - 2 * pad)
        draw.line([at(0, 0), at(REACH, 0)], fill=(170, 170, 170))
        for metres in range(0, int(REACH) + 1, 5):
            x, y = at(metres, lo)
            draw.text((x - 6, y + 4), str(metres), fill=(90, 90, 90))
        for value in (lo, hi):
            draw.text((cx + 2, at(0, value)[1] - 6), f'{value:.1f}', fill=(90, 90, 90))
        for name, colour, width in (('p25', (150, 170, 230), 1), ('p75', (150, 170, 230), 1), ('p50', (20, 60, 180), 3)):
            draw.line([at(d, z) for d, z in zip(offsets, data[name])], fill=colour, width=width)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('levels', nargs='*')
    args = parser.parse_args(argv)
    have = core.levels()
    wanted = args.levels or [name for name in NATURAL if name in have]
    path = KNOWLEDGE / 'beamng_road_profiles.json'
    known = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'levels': {}}
    gathered = {}
    for level in wanted:
        found, offsets = profiles(level)
        curves = {}
        for key, rel in found.items():
            gathered.setdefault(key, []).append(rel)
            if len(rel) >= 50:
                q = np.percentile(rel, (25, 50, 75), axis=0)
                curves[f"{'paved' if key[0] else 'unpaved'}/{key[1]}"] = {
                    'n': int(len(rel)), 'p25': np.round(q[0], 3).tolist(), 'p50': np.round(q[1], 3).tolist(), 'p75': np.round(q[2], 3).tolist()}
        known['levels'][level] = curves
        total = sum(len(v) for v in found.values())
        share = {s: sum(len(found[(p, s)]) for p in (True, False)) / max(total, 1) for s in SIDES}
        print(f"{level}: {total} sides  level {share['level']:.0%}  cut {share['up']:.0%}  fill {share['down']:.0%}")
        sheet(core.OUT / 'roads' / f'{level}.png',
              {key: curves.get(f"{'paved' if key[0] else 'unpaved'}/{key[1]}") for key in found}, offsets)
    known.update(offsets_m=offsets.tolist(), note='ground height over the road edge by distance from it, m; stock BeamNG levels')
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(known), encoding='utf-8')
    if len(wanted) > 1:
        curves = {}
        for key, parts in gathered.items():
            rel = np.concatenate(parts)
            if len(rel) >= 50:
                q = np.percentile(rel, (25, 50, 75), axis=0)
                curves[key] = {'n': int(len(rel)), 'p25': q[0].tolist(), 'p50': q[1].tolist(), 'p75': q[2].tolist()}
        sheet(core.OUT / 'roads' / 'all.png', curves, offsets)
        for key in sorted(curves, key=str):
            mid = curves[key]['p50']
            print(f"{'paved' if key[0] else 'unpaved':8} {key[1]:6} n={curves[key]['n']:6d}  median at 1/2/3/5/8/12/20 m: "
                  + ' '.join(f'{mid[int(d / STEP)]:+.2f}' for d in (1, 2, 3, 5, 8, 12, 20)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
