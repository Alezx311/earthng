"""The colour of the land in summer round the reference places, by ESA WorldCover class.

    .venv\\Scripts\\python.exe research\\palette\\s2_summer.py [--only ID ...] [--scenes 4]

s2_worldcover.py measures the year's median (the WorldCover composite), and a year's median is not
the July the game draws: a corn belt is bare soil from October to May and comes out brown, a
Mediterranean hill is green all winter and comes out green. Here the same squares are measured in
single summer days: Sentinel-2 L2A scenes (Element 84's Earth Search STAC on AWS, open, no key;
Copernicus data, free and open) of the local summers of 2019-2023 (June to mid-August in the north,
mid-December to mid-February in the south), the clearest few and of them the least hazy (the
scene's own aerosol band: 2021's Californian Augusts were smoke), cloud and shadow masked by the
scene's own classification (SCL: vegetation and bare ground only), a pixel's median over them.
Toned with s2_colour.albedo on red, green and blue alone (the composite's July shift is for a
year's median). The same grid, classes and summary as s2_worldcover.py; writes
data/refs/summer.json.
"""
import argparse
import json
import math
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

# GDAL reads the scenes over HTTP in every thread of the pool: options by the environment
os.environ.update(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',
                  GDAL_HTTP_MAX_RETRY='4', GDAL_HTTP_RETRY_DELAY='2', GDAL_HTTP_USERAGENT='EarthNG research (land colour)')

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import s2_colour  # noqa: E402
import s2_worldcover as wc  # noqa: E402

STAC = 'https://earth-search.aws.element84.com/v1/search'
# the local summer, five years of it (2021's Californian Augusts were smoke: scenes are picked by
# their aerosol, not only by their cloud)
YEARS = (2019, 2020, 2021, 2022, 2023)
NORTH = '{y}-06-15T00:00:00Z/{y}-08-15T23:59:59Z'
SOUTH = '{y}-12-15T00:00:00Z/{z}-02-15T23:59:59Z'
CANDIDATES = 14        # the clearest scenes whose aerosol is read
AOT_MAX = .35          # a scene hazier than this is not used
BANDS = ('red', 'green', 'blue')
GOOD = (4, 5)          # SCL: vegetation, not vegetated (no cloud, shadow, water, snow)
UA = 'EarthNG research (land colour)'


def search(lon0, lat0, lon1, lat1, when, limit=60):
    body = json.dumps({'collections': ['sentinel-2-l2a'], 'bbox': [lon0, lat0, lon1, lat1], 'datetime': when,
                       'query': {'eo:cloud_cover': {'lt': 25}}, 'limit': limit}).encode()
    req = urllib.request.Request(STAC, data=body, headers={'Content-Type': 'application/json', 'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)['features']


def covers(item, lon0, lat0, lon1, lat1):
    b = item['bbox']
    return b[0] <= lon0 and b[1] <= lat0 and b[2] >= lon1 and b[3] >= lat1


def candidates(items, box):
    """The scenes of distinct tiles and days that cover the box, clearest first (of a tile's day
    the reprocessed copy, which has the offset applied, when both have a classification)."""
    seen = {}
    for it in items:
        p = it['properties']
        if 'scl' not in it['assets'] or 'aot' not in it['assets'] or not all(b in it['assets'] for b in BANDS):
            continue
        key = (p.get('s2:mgrs_tile') or it['id'].split('_')[1], it['id'].split('_')[2])
        old = seen.get(key)
        if old is None or (it['id'].endswith('_1_L2A') and not old['id'].endswith('_1_L2A')):
            seen[key] = it
    full = [it for it in seen.values() if covers(it, *box)]
    pool = full if len(full) >= 2 else list(seen.values())
    pool.sort(key=lambda it: it['properties']['eo:cloud_cover'])
    return pool


def aerosol(item, glon, glat):
    """The scene's mean aerosol optical thickness over the box (its AOT band, x 1000)."""
    from pyproj import Transformer
    tr = Transformer.from_crs('EPSG:4326', f'EPSG:{epsg_of(item)}', always_xy=True)
    xs, ys = tr.transform(glon[::12, ::12], glat[::12, ::12])
    v, inside = sample(item['assets']['aot']['href'], xs, ys, 1)
    v = v[inside & (v > 0)]
    return float(v.mean()) / 1000 if v.size else 9.


def epsg_of(item):
    p = item['properties']
    return p.get('proj:epsg') or str(p.get('proj:code', 'EPSG:0')).split(':')[-1]


def pick(pool, glon, glat, n):
    """Of the clearest candidates, the n least hazy of distinct days."""
    rated = []
    for it in pool[:CANDIDATES]:
        try:
            rated.append((aerosol(it, glon, glat), it))
        except Exception as exc:  # noqa: BLE001 - a scene that cannot be read is not a candidate
            print(f"  {it['id']}: aot failed: {str(exc)[:80]}")
    rated.sort(key=lambda t: t[0])
    # a year a scene first, then the rest: the clearest skies of five summers are one drought's
    # (England's 2022 came out a brown lawn when its days were taken by aerosol alone)
    out, days, years = [], set(), set()
    for second in (False, True):
        for aot, it in rated:
            day = it['properties']['datetime'][:10]
            if aot > AOT_MAX or day in days or (not second and day[:4] in years) or len(out) >= n:
                continue
            days.add(day)
            years.add(day[:4])
            it['aot'] = round(aot, 3)
            out.append(it)
    return out


def offset(item):
    p = item['properties']
    base = str(p.get('s2:processing_baseline') or '0')
    if p.get('earthsearch:boa_offset_applied'):
        return 0
    return -1000 if base >= '04.00' else 0


def sample(href, xs, ys, overview):
    import rasterio
    from rasterio.windows import Window
    opts = {} if overview is None else {'overview_level': overview}
    with rasterio.open('/vsicurl/' + href, **opts) as ds:
        inv = ~ds.transform
        col, row = inv * (xs, ys)
        col, row = np.floor(col).astype(int), np.floor(row).astype(int)
        inside = (col >= 0) & (row >= 0) & (col < ds.width) & (row < ds.height)
        out = np.zeros(xs.shape, np.int32)
        if not inside.any():
            return out, inside
        c0, r0 = int(col[inside].min()), int(row[inside].min())
        w, h = int(col[inside].max()) - c0 + 1, int(row[inside].max()) - r0 + 1
        win = ds.read(1, window=Window(c0, r0, w, h))
        out[inside] = win[row[inside] - r0, col[inside] - c0]
        return out, inside


def scene(item, glon, glat):
    """(N x 3 reflectance with NaN where not good) of a scene on the grid."""
    from pyproj import Transformer
    tr = Transformer.from_crs('EPSG:4326', f'EPSG:{epsg_of(item)}', always_xy=True)
    xs, ys = tr.transform(glon, glat)
    scl, inside = sample(item['assets']['scl']['href'], xs, ys, None)
    good = inside & np.isin(scl, GOOD)
    rgb = np.full(glon.shape + (3,), np.nan, np.float32)
    if good.mean() < .05:
        return rgb, float(good.mean())
    add = offset(item)
    for k, band in enumerate(BANDS):
        v, _ = sample(item['assets'][band]['href'], xs, ys, 0)
        r = (v.astype(np.float32) + add) / 10000
        r[~good | (v == 0)] = np.nan
        rgb[..., k] = r
    # a scene whose land reads near black is not surface reflectance as the others are (an offset
    # not as its metadata says: the North China Plain came out 0 31 0)
    with np.errstate(all='ignore'):
        if not np.nanmedian(rgb[..., 1]) >= .02:
            return np.full(glon.shape + (3,), np.nan, np.float32), 0.
    return rgb, float(good.mean())


def measure(rid, lat, lon, note, km, step, n):
    crs = f'+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs'
    size = int(km * 1000 / step)
    x0, y1 = -km * 500, km * 500
    glon, glat = s2_colour.Source.lonlat(crs, x0, y1, step, step, size, size)
    cls = wc.wc_read(glon, glat, step, ROOT / 'data/refs/wc')
    box = (float(glon.min()), float(glat.min()), float(glon.max()), float(glat.max()))
    found = []
    for y in YEARS:
        when = (NORTH if lat >= 0 else SOUTH).format(y=y, z=y + 1)
        try:
            found += search(*box, when, 40)
        except Exception as exc:  # noqa: BLE001 - a year that fails is left out
            print(f'  {rid}: search {y} failed: {str(exc)[:80]}')
    items = pick(candidates(found, box), glon, glat, n)
    stack, used = [], []
    for it in items:
        try:
            rgb, share = scene(it, glon, glat)
        except Exception as exc:  # noqa: BLE001 - one bad scene is skipped
            print(f'  {rid}: {it["id"]} failed: {str(exc)[:90]}')
            continue
        if share >= .05:
            stack.append(rgb)
            used.append({'id': it['id'], 'cloud': round(it['properties']['eo:cloud_cover'], 2), 'aot': it.get('aot'),
                         'good': round(share, 3)})
    if not stack:
        return rid, None
    with np.errstate(all='ignore'):
        rgb = np.nanmedian(np.stack(stack), axis=0)
    mask = np.isfinite(rgb).all(axis=2) & (cls > 0)
    colour = s2_colour.albedo(np.nan_to_num(rgb))
    kinds, shares = wc.summarise(colour, cls, mask)
    return rid, {'lat': lat, 'lon': lon, 'note': note, 'km': km, 'step': step, 'season': (NORTH if lat >= 0 else SOUTH).format(y='YYYY', z='YYYY+1'),
                 'scenes': used, 'shares': shares, 'kinds': kinds}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--only', nargs='*')
    p.add_argument('--km', type=float, default=24)
    p.add_argument('--step', type=float, default=20)
    p.add_argument('--scenes', type=int, default=4)
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--out', type=Path, default=ROOT / 'data/refs/summer.json')
    p.add_argument('--fresh', action='store_true', help='forget the places measured before')
    a = p.parse_args()
    old = json.loads(a.out.read_text(encoding='utf8')) if a.out.exists() and not a.fresh else {}
    todo = [(rid, *v) for rid, v in wc.ANCHORS.items() if not a.only or rid in a.only]
    with ThreadPoolExecutor(a.workers) as pool:
        for rid, result in pool.map(lambda t: measure(t[0], t[1], t[2], t[3], a.km, a.step, a.scenes), todo):
            if result is None:
                print(f'{rid:18s} no clear scene')
                continue
            old[rid] = result
            k = result['kinds']
            print(f"{rid:18s} " + ' '.join(f"{n}={k[n]['srgb']}" for n in ('ground', 'meadow', 'farmland', 'forest', 'scrub', 'bare') if n in k),
                  f" scenes {len(result['scenes'])}", flush=True)
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps(old, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()
