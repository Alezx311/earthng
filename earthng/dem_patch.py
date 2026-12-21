"""A local DEM patch: a finer elevation model laid over one region of a country pack, in game.

A country pack carries a 25 m grid (Terrarium). Over a mountain that is too coarse for the
silhouette: at Tre Cime di Lavaredo the pack's Cima Piccola stands 28 m under its own saddle
(out/atlas-research-20261215, tin_check.json). This tool samples a local 10 m DEM (a GeoTIFF:
TINITALY 1.1 for the first patch) over a box of one pack region and writes the difference to the
pack's own surface, on a world-anchored 12.5 m lattice of the region's frame:

  delta(x, y) = weight(x, y) * (dem(x, y) - bias - pack(x, y))

12.5 m divides the pack's 25 m, so the game (demfix.lua) resamples a cell's grid onto it exactly
(bilinear on bilinear) and adds the delta: where it is 0 the ground is the pack's to the last bit,
and the near tiles' seated lattice (12.5 m) takes every node. The weight fades the patch in over
--fade metres inside the box edge and keeps the pack's own profile (0) within --keep metres of a
road, a track, a building or a water area, with a smoothstep out to --keep + --ease (the roads'
profiles and the lakes' levels are the pack's: recomputing them is the next step). bias: the median
difference on the calm ground of the box (slope under 12 degrees in both models), taken off, so the
fade does not tilt the land.

The patch is a mod of its own (earthng_demfix_<name>.zip: earthng/demfix/<name>.json + .bin), not
part of the planet: regional data stays out of it (build_mod.py). The JSON names the region id, its
frame (CRS and origin), the sea level, the source and its sha256, and for every cell the patch
reaches the sum of the cell's heights: a pack rebuilt with other heights leaves its cells as they
are. No patch mounted: no change.

python earthng/dem_patch.py --pack out/atlas-before/packs/earthng_nord-est.zip \
    --tif "zip://C:/.../w51575_s10.zip!w51575_s10/w51575_s10.tif" --box 46.604 12.281 46.633 12.326 \
    --name tre-cime --out data/demfix --source "TINITALY 1.1 ..." --check out/.../tin_check.json
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import zipfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA = 'earthng-demfix-v1'
STEP = 12.5
SCALE = 10          # the delta in decimetres, int16 (+-3276 m)


def smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def cell_sum(heights):
    """What demfix.lua compares: the sum of a cell's heights in the order they are stored."""
    s = 0.0
    for h in heights:
        s += h
    return round(s, 2)


class PackSurface:
    """The pack's own ground of one region as the game reads it (demAt: bilinear, lower origin wins)."""

    def __init__(self, region):
        self.region = region
        self.cells = {}

    def grid(self, i, j):
        if (i, j) not in self.cells:
            cell = self.region.source(i, j)
            self.cells[(i, j)] = cell['terrain'] if cell and cell.get('terrain') else None
        return self.cells[(i, j)]

    def at(self, x, y):
        s = self.region.cell
        i, j = math.floor(x / s), math.floor(y / s)
        g = self.grid(i, j)
        if g is None:
            return None
        x0, y0, x1, y1 = g['rect']
        nx, ny, h = g['nx'], g['ny'], g['heights']
        gx = min(nx - 1, max(0, (x - x0) / (x1 - x0) * (nx - 1)))
        gy = min(ny - 1, max(0, (y - y0) / (y1 - y0) * (ny - 1)))
        ix, iy = min(nx - 2, int(gx)), min(ny - 2, int(gy))
        tx, ty = gx - ix, gy - iy
        k = iy * nx + ix
        return (h[k] * (1 - tx) + h[k + 1] * tx) * (1 - ty) + (h[k + nx] * (1 - tx) + h[k + nx + 1] * tx) * ty


def sample_dem(ds, xs, ys, transformer):
    """Bilinear at pixel centres of a GeoTIFF band 1, at frame-derived (lon, lat) arrays; NaN where
    any of the four pixels is NoData or out of the raster."""
    ex, ny_ = transformer.transform(xs, ys)
    inv = ~ds.transform
    col, row = inv * (np.asarray(ex), np.asarray(ny_))
    col, row = np.asarray(col) - .5, np.asarray(row) - .5
    c0, r0 = np.floor(col).astype(int), np.floor(row).astype(int)
    u, v = col - c0, row - r0
    cmin, cmax, rmin, rmax = c0.min(), c0.max() + 1, r0.min(), r0.max() + 1
    if cmin < 0 or rmin < 0 or cmax >= ds.width or rmax >= ds.height:
        raise SystemExit('the box reaches past the DEM raster')
    from rasterio.windows import Window
    band = ds.read(1, window=Window(cmin, rmin, cmax - cmin + 1, rmax - rmin + 1)).astype(np.float64)
    nodata = ds.nodata
    if nodata is not None:
        band[band == nodata] = np.nan
    cc, rr = c0 - cmin, r0 - rmin
    z00, z10 = band[rr, cc], band[rr, cc + 1]
    z01, z11 = band[rr + 1, cc], band[rr + 1, cc + 1]
    return (z00 * (1 - u) + z10 * u) * (1 - v) + (z01 * (1 - u) + z11 * u) * v


def seg_distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 <= 1e-9:
        return np.hypot(px - ax, py - ay)
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / l2, 0, 1)
    return np.hypot(px - (ax + t * dx), py - (ay + t * dy))


def ring_inside(px, py, ring):
    """Even-odd test of points against one ring."""
    inside = np.zeros(px.shape, bool)
    n = len(ring)
    for k in range(n):
        ax, ay = ring[k][0], ring[k][1]
        bx, by = ring[(k + 1) % n][0], ring[(k + 1) % n][1]
        cond = (ay > py) != (by > py)
        with np.errstate(divide='ignore', invalid='ignore'):
            xcross = ax + (py - ay) * (bx - ax) / (by - ay)
        inside ^= cond & (px < xcross)
    return inside


def keep_distance(features, X, Y):
    """Metres from each node to the nearest thing whose profile stays the pack's: a road's edge
    (pack roads, tracks), a building or a water area (0 inside)."""
    d = np.full(X.shape, np.inf)
    for road in features['roads']:
        pts, half = road['points'], max(.5, float(road.get('width') or 6)) / 2
        for a, b in zip(pts, pts[1:]):
            d = np.minimum(d, seg_distance(X, Y, a[0], a[1], b[0], b[1]) - half)
    for line in features['lines']:
        if line.get('kind') == 'path' and (line.get('tags') or {}).get('highway') == 'track':
            pts = line['points']
            for a, b in zip(pts, pts[1:]):
                d = np.minimum(d, seg_distance(X, Y, a[0], a[1], b[0], b[1]) - 2)
    polys = [b['rings'] for b in features['buildings']]
    polys += [a['rings'] for a in features['areas'] if a.get('kind') == 'water']
    for rings in polys:
        ring = rings[0]
        edge = np.full(X.shape, np.inf)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            edge = np.minimum(edge, seg_distance(X, Y, a[0], a[1], b[0], b[1]))
        edge[ring_inside(X, Y, ring)] = 0
        d = np.minimum(d, edge)
    return np.maximum(d, 0)


def slope_deg(z, step):
    gy, gx = np.gradient(z, step)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def build(pack_path, tif, box, name, fade=200.0, keep=70.0, ease=120.0, source='', credit=None):
    import pack_read
    import pyproj
    import rasterio
    pack = pack_read.PackReader(pack_path)
    lat0, lon0, lat1, lon1 = box
    region = pack.region_at((lat0 + lat1) / 2, (lon0 + lon1) / 2)
    if region is None or region.frame is None:
        raise SystemExit('the pack has no projected region at the box')
    sea = float(region.manifest['seaLevel'])
    corners = [region.to_frame(la, lo) for la in (lat0, lat1) for lo in (lon0, lon1)]
    bx0 = math.ceil(min(c[0] for c in corners) / STEP) * STEP
    by0 = math.ceil(min(c[1] for c in corners) / STEP) * STEP
    bx1 = math.floor(max(c[0] for c in corners) / STEP) * STEP
    by1 = math.floor(max(c[1] for c in corners) / STEP) * STEP
    nx, ny = int(round((bx1 - bx0) / STEP)) + 1, int(round((by1 - by0) / STEP)) + 1
    xs, ys = bx0 + STEP * np.arange(nx), by0 + STEP * np.arange(ny)
    X, Y = np.meshgrid(xs, ys)
    surface = PackSurface(region)
    P = np.array([[surface.at(x, y) for x in xs] for y in ys], dtype=np.float64)
    if np.any(np.isnan(P)):
        raise SystemExit('the box reaches past the pack')
    with rasterio.open(tif) as ds:
        crs = region.manifest['frame']['crs']
        ox, oy = region.frame[2], region.frame[3]
        to_dem = pyproj.Transformer.from_crs(crs, ds.crs, always_xy=True)
        flat_x, flat_y = (X + ox).ravel(), (Y + oy).ravel()
        D = sample_dem(ds, flat_x, flat_y, to_dem).reshape(X.shape) + sea
        dem_crs = str(ds.crs)
    # the edge fade, in the frame's metres from the box edge
    edge = np.minimum.reduce([X - bx0, bx1 - X, Y - by0, by1 - Y])
    w_edge = smoothstep(edge / fade)
    # the pack's own profile kept by roads, buildings and water
    rect = [bx0, by0, bx1, by1]
    features = region.features([bx0 - keep - ease, by0 - keep - ease, bx1 + keep + ease, by1 + keep + ease])
    dist = keep_distance(features, X, Y)
    w_keep = smoothstep((dist - keep) / ease)
    valid = ~np.isnan(D)
    # bias on calm ground away from the kept profiles
    calm = valid & (slope_deg(P, STEP) < 12) & (slope_deg(np.where(valid, D, P), STEP) < 12) & (w_keep > .99)
    bias = float(np.median((D - P)[calm])) if calm.sum() > 50 else 0.0
    # a horizontal shift check: the median |dem - pack| with the DEM sampled 0-20 m off
    weight = np.where(valid, w_edge * w_keep, 0.0)
    delta = np.where(valid, weight * (D - bias - P), 0.0)
    q = np.round(delta * SCALE).astype(np.int64)
    if np.abs(q).max() > 32767:
        raise SystemExit('a delta past int16')
    # the cells the patch reaches, with their sums
    s = region.cell
    cells = {}
    for i in range(math.floor(bx0 / s), math.floor(bx1 / s) + 1):
        for j in range(math.floor(by0 / s), math.floor(by1 / s) + 1):
            g = surface.grid(i, j)
            if g:
                cells[f'{i}_{j}'] = {'sum': cell_sum(g['heights']), 'nx': g['nx'], 'ny': g['ny']}
    data = struct.pack('<%dh' % q.size, *q.ravel().tolist())
    meta = {
        'schema': SCHEMA, 'name': name, 'region': region.id, 'crs': region.manifest['frame']['crs'],
        'origin': region.manifest['frame']['origin'], 'seaLevel': sea, 'cellSize': s,
        'rect': rect, 'step': STEP, 'nx': nx, 'ny': ny, 'scale': SCALE, 'data': name + '.bin',
        'dataSha256': hashlib.sha256(data).hexdigest(), 'cells': cells,
        'fade': fade, 'keep': keep, 'ease': ease, 'bias': round(bias, 2),
        'source': source, 'sourceCrs': dem_crs, 'credit': credit or [],
    }
    stats = {
        'nodes': int(q.size), 'cells': len(cells), 'bias_m': round(bias, 2), 'calm_nodes': int(calm.sum()),
        'delta_abs_max_m': round(float(np.abs(delta).max()), 1),
        'delta_abs_p95_m': round(float(np.percentile(np.abs(delta), 95)), 1),
        'kept_share': round(float((w_keep < .01).mean()), 3), 'nodata_share': round(float((~valid).mean()), 4),
    }
    return meta, data, stats, {'X': X, 'Y': Y, 'P': P, 'D': D - bias, 'delta': delta, 'weight': weight,
                               'region': region, 'sea': sea}


TOP_R = 150.0


def check_pins(arrays, check_path):
    """The patched surface at the audit's peaks and saddles (tin_check.json: OSM ele)."""
    region, sea = arrays['region'], arrays['sea']
    X, Y = arrays['X'], arrays['Y']
    x0, y0 = X[0, 0], Y[0, 0]
    rows = []
    for p in json.loads(Path(check_path).read_text(encoding='utf8'))['pins']:
        x, y = region.to_frame(*p['lat_lon'])
        gx, gy = (x - x0) / STEP, (y - y0) / STEP
        if not (0 <= gx < X.shape[1] - 1 and 0 <= gy < X.shape[0] - 1):
            continue
        ix, iy = int(gx), int(gy)
        tx, ty = gx - ix, gy - iy

        def bil(A):
            return (A[iy, ix] * (1 - tx) + A[iy, ix + 1] * tx) * (1 - ty) + (A[iy + 1, ix] * (1 - tx) + A[iy + 1, ix + 1] * tx) * ty
        # a pin stands beside its top as often as on it (a label's place): the highest node within
        # TOP_R m is the summit the silhouette shows (Monument Valley: West Mitten's pin 87 m under
        # the patched top beside it)
        near = np.hypot(X - x, Y - y) < TOP_R
        rows.append({'name': p['name'], 'tag': p['tag'], 'pack': round(bil(arrays['P']) - sea, 1),
                     'patched': round(bil(arrays['P'] + arrays['delta']) - sea, 1),
                     'pack_top': round(float(arrays['P'][near].max()) - sea, 1),
                     'patched_top': round(float((arrays['P'] + arrays['delta'])[near].max()) - sea, 1)})
    med = lambda k: round(float(np.median([abs(r[k] - r['tag']) for r in rows])), 1) if rows else None
    return {'pins': rows, 'median_abs_pack_m': med('pack'), 'median_abs_patched_m': med('patched'),
            'top_radius_m': TOP_R, 'median_abs_pack_top_m': med('pack_top'), 'median_abs_patched_top_m': med('patched_top')}


def write(meta, data, out, credits_text):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / (meta['name'] + '.json')).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf8')
    (out / meta['data']).write_bytes(data)
    zpath = out / f"earthng_demfix_{meta['name']}.zip"
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"earthng/demfix/{meta['name']}.json", json.dumps(meta, ensure_ascii=False))
        z.writestr(f"earthng/demfix/{meta['data']}", data)
        z.writestr(f"earthng/demfix/{meta['name']}.CREDITS.md", credits_text)
    return zpath


def picture(arrays, path):
    """delta | weight side by side (grey: 0; red up, blue down; weight black..white)."""
    from PIL import Image
    d, w = arrays['delta'][::-1], arrays['weight'][::-1]
    m = max(1.0, float(np.abs(d).max()))
    t = d / m
    rgb = np.stack([np.where(t > 0, 128 + 127 * t, 128 + 128 * t),
                    128 - 127 * np.abs(t) * 0.6,
                    np.where(t < 0, 128 - 127 * t, 128 - 128 * t)], -1)
    g = np.repeat((w * 255)[..., None], 3, -1)
    img = np.concatenate([rgb, np.full((d.shape[0], 4, 3), 255.0), g], 1)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).resize((img.shape[1] * 2, img.shape[0] * 2)).save(path)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', required=True)
    p.add_argument('--tif', required=True, help='GeoTIFF path or rasterio zip:// URL')
    p.add_argument('--box', nargs=4, type=float, required=True, metavar=('LAT0', 'LON0', 'LAT1', 'LON1'))
    p.add_argument('--name', required=True)
    p.add_argument('--out', default='data/demfix')
    p.add_argument('--fade', type=float, default=200.0)
    p.add_argument('--keep', type=float, default=70.0)
    p.add_argument('--ease', type=float, default=120.0)
    p.add_argument('--source', default='')
    p.add_argument('--credit', action='append', default=[])
    p.add_argument('--check', help='tin_check.json of the audit: peaks and saddles with OSM ele')
    p.add_argument('--picture', help='a PNG of the delta and the weight')
    a = p.parse_args(argv)
    meta, data, stats, arrays = build(a.pack, a.tif, a.box, a.name, a.fade, a.keep, a.ease, a.source, a.credit)
    if a.check:
        stats['check'] = check_pins(arrays, a.check)
    credits = '# ' + a.name + '\n\n' + '\n'.join('- ' + c for c in ([a.source] + a.credit) if c) + '\n'
    z = write(meta, data, a.out, credits)
    if a.picture:
        picture(arrays, a.picture)
    stats['zip'] = str(z)
    stats['zip_bytes'] = Path(z).stat().st_size
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
