"""Home census: the outlines of a pack's small houses, outside the game.

  python earthng/tools/home_census.py PACK --lat 50.359 --lon 30.403 --radius 2000

What the houses of a place are in plan decides what a generator of houses has to draw: how many
are plain rectangles, how many are an L, a T or a rectangle with a notch (rectilinear, which
homes.lua covers with rectangles and roofs wing by wing), how many are neither. The report also
says how many of them generator.lua's pitched roof took before homes.lua (a ring that fills 82 %
of its own box), which is the share that stood under a flat lid.
"""
import argparse
import glob
import json
import math
import zipfile
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import road_quality as rq

HOMES = {'yes', 'house', 'detached', 'semidetached_house', 'bungalow', 'terrace', 'residential', 'farm', 'cabin'}


def clean(ring, eps=.05):
    out = []
    for p in ring:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > eps:
            out.append((p[0], p[1]))
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= eps:
        out.pop()
    return out


def frame(ring):
    ax, ay, longest, area = 1, 0, 0, 0
    for k, p in enumerate(ring):
        q = ring[(k + 1) % len(ring)]
        dx, dy = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dy)
        if length > longest:
            ax, ay, longest = dx / length, dy / length, length
        area += p[0] * q[1] - q[0] * p[1]
    us = [p[0] * ax + p[1] * ay for p in ring]
    vs = [-p[0] * ay + p[1] * ax for p in ring]
    return (ax, ay), (min(us), min(vs), max(us), max(vs)), abs(area) / 2


def rectilinear(ring, axis, tolerance=12):
    """Every edge over .4 m lies within `tolerance` degrees of the frame's axes."""
    ax, ay = axis
    for k, p in enumerate(ring):
        q = ring[(k + 1) % len(ring)]
        dx, dy = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dy)
        if length < .4:
            continue
        a = math.degrees(math.atan2(abs(dx * ay - dy * ax), abs(dx * ax + dy * ay)))
        if min(a, 90 - a) > tolerance:
            return False
    return True


def census(pack, lat, lon, radius):
    g = pack.region['geo']
    # the inverse of geo(): lon = g2 + g4 x + g5 y, lat = g3 + g6 x + g7 y
    det = g[4] * g[7] - g[5] * g[6]
    x = ((lon - g[2]) * g[7] - (lat - g[3]) * g[5]) / det
    y = ((lat - g[3]) * g[4] - (lon - g[2]) * g[6]) / det
    cell = pack.cell
    shapes, corners, sizes, seen = Counter(), Counter(), [], set()
    for ci in range(int((x - radius) // cell), int((x + radius) // cell) + 1):
        for cj in range(int((y - radius) // cell), int((y + radius) // cell) + 1):
            source = pack.source(ci, cj)
            for b in (source or {}).get('buildings', []):
                tags = b.get('tags') or {}
                ident = b.get('id')
                if ident in seen or tags.get('building', 'yes') not in HOMES or tags.get('e2r_part'):
                    continue
                seen.add(ident)
                height = b.get('height') or 0
                rings = b.get('rings') or []
                if not rings or height >= 8:
                    continue
                ring = clean(rings[0])
                if len(ring) < 3:
                    continue
                axis, box, area = frame(ring)
                if area < 30 or area > 400:
                    continue
                fill = area / max(1e-6, (box[2] - box[0]) * (box[3] - box[1]))
                corners[min(len(ring), 13)] += 1
                sizes.append(area)
                if len(rings) > 1:
                    shapes['courtyard'] += 1
                elif fill >= .82:
                    shapes['box (pitched before)'] += 1
                elif rectilinear(ring, axis):
                    shapes['rectilinear (flat lid before)'] += 1
                else:
                    shapes['other (flat lid)'] += 1
    return shapes, corners, sizes, (x, y)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('pack', help='a pack ZIP, or a glob of them (the one that covers the place is used)')
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=float, default=1500)
    args = p.parse_args()
    for path in sorted(glob.glob(args.pack)) or [args.pack]:
        names = zipfile.ZipFile(path).namelist()
        manifest = next((n for n in names if '/regions/' in n and n.endswith('/manifest.json')), None)
        bounds = manifest and json.loads(zipfile.ZipFile(path).read(manifest)).get('bounds')
        if bounds and not (bounds[0] <= args.lon <= bounds[2] and bounds[1] <= args.lat <= bounds[3]):
            continue
        pack = rq.Pack(Path(path))
        shapes, corners, sizes, at = census(pack, args.lat, args.lon, args.radius)
        total = sum(shapes.values())
        if not total:
            continue
        print(f'{Path(path).name}: {total} houses of 30-400 m2 within {args.radius:.0f} m of x={at[0]:.0f} y={at[1]:.0f}')
        for name, n in shapes.most_common():
            print(f'  {name:32s} {n:6d}  {100 * n / total:5.1f} %')
        print('  corners:', ', '.join(f'{k}{"+" if k == 13 else ""}: {n}' for k, n in sorted(corners.items())))
        sizes.sort()
        print(f'  area m2: median {sizes[len(sizes) // 2]:.0f}, p10 {sizes[len(sizes) // 10]:.0f}, p90 {sizes[len(sizes) * 9 // 10]:.0f}')


if __name__ == '__main__':
    main()
