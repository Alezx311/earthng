"""Single trees of a square from Meta's 1 m canopy height map (CC BY 4.0, dataforgood-fb-data,
forests/v1 alsgedi_global_v6_float): local maxima of the canopy, their heights and crown radii.

    python research/pryluzhna/trees.py 50.4603 30.3445 1.0 out/pryluzhna

Writes trees.json ([lat, lon, height m, crown radius m] each) and chm.png (the window, for a
look). Maxima under OSM buildings are dropped (a roof edge reads as a crown in places), and so
are those lower than 3 m. A crown is the 1 m pixels round the top over half its height.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import from_bounds
from PIL import Image, ImageDraw

URL = '/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{}.tif'
R = 6378137.0


def quadkey(lat, lon, z=9):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return ''.join(str((1 if x & (1 << (i - 1)) else 0) + (2 if y & (1 << (i - 1)) else 0)) for i in range(z, 0, -1))


def merc(lat, lon):
    return math.radians(lon) * R, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R


def unmerc(x, y):
    return math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2), math.degrees(x / R)


def main(lat, lon, km, root):
    lat, lon, km, root = float(lat), float(lon), float(km), Path(root)
    # a metre on the ground is 1/cos(lat) metres of Web Mercator
    half = km * 500 / math.cos(math.radians(lat))
    cx, cy = merc(lat, lon)
    with rasterio.open(URL.format(quadkey(lat, lon))) as src:
        win = from_bounds(cx - half, cy - half, cx + half, cy + half, src.transform)
        chm = src.read(1, window=win).astype(np.float32)
        tf = src.window_transform(win)
    print('window', chm.shape, 'max', chm.max())
    # buildings off the map of trees
    buildings = json.loads((root / 'buildings.json').read_text(encoding='utf-8'))
    mask = Image.new('L', (chm.shape[1], chm.shape[0]), 0)
    d = ImageDraw.Draw(mask)
    inv = ~tf
    for b in buildings:
        pts = [inv * merc(la, lo) for la, lo in b['ring']]
        d.polygon(pts, fill=255)
    built = np.asarray(mask) > 0
    # the map is soft and in whole metres (flat tops): smooth it twice with a 3 x 3 box, take the
    # highest pixels first and keep one only clear of a kept crown by 0.35 of its height (>= 3 m)
    m_px = tf.a * math.cos(math.radians(lat))      # ground metres a pixel
    sm = chm.copy()
    for _ in range(2):
        p = np.pad(sm, 1, mode='edge')
        sm = sum(p[dy:dy + sm.shape[0], dx:dx + sm.shape[1]] for dy in range(3) for dx in range(3)) / 9
    p = np.pad(sm, 2, constant_values=0)
    best = np.max([p[dy:dy + sm.shape[0], dx:dx + sm.shape[1]] for dy in range(5) for dx in range(5)], 0)
    tops = (sm >= best - 1e-6) & (chm >= 4) & ~built
    ys, xs = np.nonzero(tops)
    order = np.argsort(-sm[ys, xs])
    trees, seen, kept = [], set(), []
    grid = {}
    for i in order:
        y, x = int(ys[i]), int(xs[i])
        h = float(chm[y, x])
        r = max(3.0, .35 * h) / m_px
        cell = (y // 8, x // 8)
        near = [k for a in range(-2, 3) for b in range(-2, 3) for k in grid.get((cell[0] + a, cell[1] + b), ())]
        if any((y - ky) ** 2 + (x - kx) ** 2 < r * r for ky, kx in near):
            continue
        grid.setdefault(cell, []).append((y, x))
        seen.add((y, x))
        y0, y1, x0, x1 = max(0, y - 8), y + 9, max(0, x - 8), x + 9
        crown = (chm[y0:y1, x0:x1] >= h / 2).sum() * m_px * m_px
        mx, my = tf * (x + .5, y + .5)
        la, lo = unmerc(mx, my)
        trees.append([round(la, 7), round(lo, 7), round(h, 1), round(math.sqrt(crown / math.pi), 1)])
    (root / 'trees.json').write_text(json.dumps(trees), encoding='utf-8')
    img = Image.fromarray(np.clip(chm * 8, 0, 255).astype(np.uint8)).convert('RGB')
    dr = ImageDraw.Draw(img)
    for y, x in seen:
        dr.point((x, y), fill=(255, 0, 0))
    img.save(root / 'chm.png')
    hs = np.array([t[2] for t in trees])
    print(f'{len(trees)} trees; height median {np.median(hs):.1f} m, p90 {np.percentile(hs, 90):.1f} m; '
          f'canopy >= 3 m on {(chm >= 3).mean() * 100:.0f} % of the square')


if __name__ == '__main__':
    main(*sys.argv[1:])
