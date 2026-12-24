"""A finished pack against the laser scan it was built with (canada_lidar): is it right, anywhere?

Reads the pack as the game does and the scan's sheets from the elevation cache, and measures, by
the numbers, what a drive would only show by luck:

  ground     the terrain's nodes against the scan's bare earth, but water: the scan has its
             surface, the pack its bed
  road       every carriageway but bridges and tunnels: its height, and its grade over 100 m
  trees      trunks that stand on a carriageway's asphalt, as wide as the pack lays it
  buildings  the share with a measured or mapped height

    python earthng/tools/lidar_check.py PACK.zip --cache out/world/cache [--sample 40] [--json OUT]

Exit code 0: inside LIMITS; 1: outside; 2: the scan covers too little of the pack to tell.
"""
import argparse
from collections import OrderedDict
import json
from pathlib import Path
import random
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import canada_lidar as lidar  # noqa: E402

# A pack without the scan stands at about 2.4 m and 1.1 % (Nova Scotia's Highway 102).
LIMITS = {'ground_p90_m': 1.5, 'road_p90_m': 1.5, 'grade_p90_pct': 1.0, 'trees_on_roads': 0}
LEAST = .5                       # of the ground's samples must have a scan under them
TIDE = 3.                        # metres over the sea: a node under it in the pack, and under this in the scan, is sea
BANK = 20.                       # metres round mapped water where its bed is dug
NEAR = 5                         # metres round a point whose mean is its ground


class Scan:
    """The bare earth's mean round points of EPSG:3979."""

    def __init__(self, cache):
        self.mosaic, self.held = lidar.Mosaic(cache, fetch=False, keep=8), OrderedDict()

    def at(self, x, y):
        """Heights at the points; NaN where the scan has none. Sheet by sheet, so each is read once."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        out = np.full(x.shape, np.nan)
        sheets = np.stack([x // lidar.SHEET, y // lidar.SHEET], -1).astype(int)
        for e, n in np.unique(sheets, axis=0):
            take = (sheets[:, 0] == e) & (sheets[:, 1] == n)
            if self.mosaic.sheet('dtm', int(e), int(n)) is None:
                continue
            w, s, pad = int(e) * lidar.SHEET, int(n) * lidar.SHEET, NEAR + 1
            z = self.mosaic.window('dtm', w - pad, s - pad, w + lidar.SHEET + pad, s + lidar.SHEET + pad)
            col, row = (x[take] - w + pad).astype(int), (s + lidar.SHEET + pad - y[take]).astype(int)
            half = NEAR // 2
            around = np.stack([z[row + a, col + b] for a in range(-half, half + 1) for b in range(-half, half + 1)])
            known = np.isfinite(around)
            count = known.sum(0)
            out[take] = np.where(count > 12, np.where(known, around, 0).sum(0) / np.maximum(count, 1), np.nan)
        return out


def on_asphalt(trees, roads):
    """The trees (x, y) whose trunk is on a road's asphalt: [(tree's number, road's id)]."""
    import shapely
    if not len(trees) or not roads:
        return []
    shapes = [shapely.LineString([p[:2] for p in r['points']]).buffer(float(r['width']) / 2, cap_style='flat') for r in roads]
    hit = shapely.STRtree(shapes).query(shapely.points(np.asarray(trees, float)), predicate='within')
    return [(int(a), roads[int(b)]['id']) for a, b in hit.T]


def summary(error):
    error = np.abs(np.asarray(error, float))
    if not len(error):
        return None
    return {'median': round(float(np.median(error)), 3), 'p90': round(float(np.percentile(error, 90)), 3), 'worst': round(float(error.max()), 2)}


def check(pack, cache, sample=40, emit=print):
    """The measurements of a pack, {'ok': bool or None (too little scan), ...}."""
    import zipfile
    import pack_read
    import country_format
    from pyproj import Transformer
    to = Transformer.from_crs(4326, 3979, always_xy=True)
    scan, size = Scan(cache), country_format.BLOCK
    found = {'ground': [], 'road': [], 'grade': [], 'trees': 0, 'on_road': {}, 'buildings': 0, 'with_height': 0, 'known': 0, 'samples': 0, 'km': 0.}
    with zipfile.ZipFile(pack) as zf:
        for name in sorted(n for n in zf.namelist() if n.endswith('/manifest.json') and '/regions/' in n):
            region = pack_read.Region(zf, name)
            lift = float(region.manifest.get('seaLevel') or 0)

            def there(points, region=region):
                lat, lon = np.array([region.to_geo(float(p[0]), float(p[1])) for p in points]).T
                return to.transform(lon, lat)
            cells = sorted((bi * size + i, bj * size + j) for bi, bj in region.paths for i in range(size) for j in range(size))
            # the same cells every time, spread over the pack; block by block, which are read whole
            cells = sorted(random.Random(1).sample(cells, min(sample, len(cells))))
            for number, cell in enumerate(cells, 1):
                source = region.source(*cell)
                if not source:
                    continue
                measure_cell(source, there, scan, lift, found)
                if number % 10 == 0:
                    emit(f'{number}/{len(cells)} cells')
    known = found['known'] / max(1, found['samples'])
    ground, road, grade = (summary(found[k]) for k in ('ground', 'road', 'grade'))
    out = {'pack': Path(pack).name, 'scan_covers': round(known, 3), 'ground_m': ground, 'road_m': road, 'grade_pct': grade,
           'road_km': round(found['km'], 1), 'trees': found['trees'], 'trees_on_roads': len(found['on_road']), 'where': list(found['on_road'].values())[:10],
           'buildings': found['buildings'], 'with_height': found['with_height'], 'limits': LIMITS}
    out['ok'], out['outside'] = verdict(found)
    return out


def verdict(found):
    """(True, False or None for too little scan, the limits passed over)."""
    p90 = {k: (summary(found[k]) or {}).get('p90', 0) for k in ('ground', 'road', 'grade')}
    values = {'ground_p90_m': p90['ground'], 'road_p90_m': p90['road'], 'grade_p90_pct': p90['grade'], 'trees_on_roads': len(found['on_road'])}
    outside = [k for k, limit in LIMITS.items() if values[k] > limit]
    return (None if found['known'] < LEAST * max(1, found['samples']) else not outside), outside


def measure_cell(source, there, scan, lift, found):
    import shapely
    terrain = source.get('terrain')
    if terrain and terrain.get('heights'):
        x0, y0, x1, y1 = terrain['rect']
        nx, ny = terrain['nx'], terrain['ny']
        step = max(1, nx // 12)
        spots = [(i, j) for i in range(step // 2, nx, step) for j in range(step // 2, ny, step)]
        points = [(x0 + (x1 - x0) * i / (nx - 1), y0 + (y1 - y0) * j / (ny - 1)) for i, j in spots]
        real = scan.at(*there(points)) + lift
        have = np.array([terrain['heights'][j * nx + i] for i, j in spots])
        good = np.isfinite(real)
        water = [shapely.Polygon(a['rings'][0]).buffer(BANK) for a in source.get('areas', ()) if a['kind'] == 'water' and len(a['rings'][0]) > 3]
        wet = (have < lift) & (real < lift + TIDE)
        if water:
            wet[shapely.STRtree(water).query(shapely.points(points), predicate='within')[0]] = True
        found['samples'] += len(spots)
        found['known'] += int(good.sum())
        found['ground'] += list((have - real)[good & ~wet])
    roads = [r for r in source.get('roads', ()) if r['tags'].get('highway') in lidar.ROADS and r['tags'].get('tunnel', 'no') == 'no']
    for road in roads:
        if road['tags'].get('bridge', 'no') != 'no':
            continue
        line = np.array([p[:3] for p in road['points']], float)
        along = np.r_[0, np.cumsum(np.hypot(*np.diff(line[:, :2], axis=0).T))]
        if along[-1] < 20:
            continue
        at = np.arange(0, along[-1], 10.)
        points = np.stack([np.interp(at, along, line[:, k]) for k in range(3)], -1)
        real = scan.at(*there(points)) + lift
        error = points[:, 2] - real
        found['km'] += along[-1] / 1000
        found['road'] += list(error[np.isfinite(error)])
        if len(at) > 10:
            slope = error[10:] - error[:-10]            # metres in 100 m: per cent
            found['grade'] += list(slope[np.isfinite(slope)])
    standing = [p for p in source.get('points', ()) if p['kind'] == 'tree' and p['tags'].get('source') == 'NRCan HRDEM']
    trees = [p['pos'][:2] for p in standing]
    found['trees'] += len(trees)
    for tree, road in on_asphalt(trees, roads):
        found['on_road'][standing[tree]['id']] = {'road': road, 'x': trees[tree][0], 'y': trees[tree][1]}      # (once: cells share theirs)
    for building in source.get('buildings', ()):
        found['buildings'] += 1
        found['with_height'] += any(building['tags'].get(k) for k in ('height', 'building:levels'))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('pack', type=Path)
    parser.add_argument('--cache', type=Path, required=True, help='the elevation cache the pack was built with (out/world/cache)')
    parser.add_argument('--sample', type=int, default=40, help='cells of the pack to measure (1 km2 each)')
    parser.add_argument('--json', type=Path)
    a = parser.parse_args()
    out = check(a.pack, a.cache, a.sample)
    text = json.dumps(out, indent=1)
    print(text)
    if a.json:
        a.json.write_text(text, encoding='utf-8')
    print({True: 'OK', False: 'OUTSIDE THE LIMITS: ' + ', '.join(out['outside']), None: 'NOT ENOUGH SCAN TO TELL'}[out['ok']])
    sys.exit({True: 0, False: 1, None: 2}[out['ok']])


if __name__ == '__main__':
    main()
