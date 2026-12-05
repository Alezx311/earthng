"""The colour of the land from above round reference places, by ESA WorldCover class.

    .venv\\Scripts\\python.exe research\\palette\\s2_worldcover.py [--only ID ...] [--km 24] [--step 20]

Pack-free: the class of every texel is ESA WorldCover 2021 (10 m map, open bucket esa-worldcover,
CC BY 4.0) and its colour the same project's Sentinel-2 composite, read through s2_colour.Source
and toned as s2_colour.albedo (the tone ground_colour.py measured Kyiv's targets in). A class's
colour is the median of the middle half of its lightness, over texels whose four neighbours are of
the class too. 'ground' is all open land together (grass, crop, shrub, bare), as a pack's untagged
land is. Writes data/refs/worldcover.json; reads are cached in data/s2 (composite) and
data/refs/wc (class windows).
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import ground_colour  # noqa: E402
import s2_colour  # noqa: E402

WC = 'https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{}_Map.tif'
WC_OVERVIEWS = (2, 4, 8, 16, 32, 64)
NAMES = {10: 'forest', 20: 'scrub', 30: 'meadow', 40: 'farmland', 50: 'built', 60: 'bare', 70: 'snow', 80: 'water',
         90: 'wetland', 95: 'mangrove', 100: 'moss'}
OPEN = (20, 30, 40, 60)
# id: (lat, lon, note)
ANCHORS = {
    'ua-polissia': (50.87, 30.73, 'pine forest north of Kyiv'),
    'ua-forest-steppe': (50.11, 30.88, 'fields south of Kyiv (Vytachiv)'),
    'ua-poltava': (49.6, 34.5, 'forest-steppe, Poltava'),
    'ua-steppe': (46.75, 33.5, 'Kherson steppe'),
    'ua-odesa': (46.6, 30.4, 'Odesa steppe'),
    'ua-carpathians': (48.45, 24.55, 'Yaremche'),
    'ua-lviv': (49.8, 24.0, 'Lviv uplands'),
    'ru-moscow': (55.75, 36.8, 'mixed forest west of Moscow'),
    'ru-volga': (55.8, 49.1, 'Kazan'),
    'se-sweden': (59.3, 16.5, 'Södermanland'),
    'ch-mittelland': (46.95, 7.45, 'Bern plateau'),
    'ch-alps': (46.6, 8.0, 'Bernese Oberland'),
    'nl-polder': (52.45, 5.4, 'Flevoland'),
    'nl-holland': (52.6, 4.8, 'Noord-Holland'),
    'es-meseta': (40.3, -3.9, 'Madrid plateau'),
    'pt-alentejo': (38.6, -8.0, 'Alentejo'),
    'ca-alberta': (51.0, -113.6, 'prairie east of Calgary'),
    'ca-ontario': (44.2, -79.6, 'southern Ontario'),
    'us-midwest': (40.2, -86.3, 'Indiana corn belt'),
    'us-ny-hudson': (41.9, -74.0, 'Hudson Valley'),
    'us-pennsylvania': (40.3, -77.2, 'central Pennsylvania'),
    'us-florida': (28.4, -81.4, 'central Florida'),
    'us-louisiana': (30.4, -91.2, 'Baton Rouge'),
    'us-ca-valley': (36.8, -119.8, 'Central Valley'),
    'us-ca-bayhills': (37.75, -122.05, 'East Bay hills'),
    'us-ca-mojave': (34.9, -117.0, 'Mojave'),
    'us-ca-sierra': (38.8, -120.5, 'Sierra foothills'),
    'us-nv-reno': (39.5, -119.65, 'sagebrush near Reno'),
    'us-nv-vegas': (36.2, -115.2, 'Las Vegas valley'),
    'us-az-sonoran': (33.6, -111.9, 'Sonoran desert'),
    'us-az-flagstaff': (35.2, -111.65, 'ponderosa pine'),
    'us-hi-oahu': (21.45, -158.0, 'central Oahu'),
    'br-sudeste': (-22.9, -47.1, 'Campinas'),
    'br-minas': (-19.9, -43.9, 'Belo Horizonte'),
    # 5.12 second round: the installed packs' countries and the rest of the climates
    'gb-england': (52.2, -1.0, 'Northamptonshire farmland'),
    'gb-devon': (50.75, -3.8, 'Devon pasture'),
    'gb-scotland': (57.05, -3.9, 'Highland moor, Cairngorms'),
    'ie-midlands': (53.4, -7.8, 'Irish midlands'),
    'fr-beauce': (48.3, 1.6, 'Beauce wheat plain'),
    'fr-provence': (43.6, 5.4, 'Provence garrigue'),
    'de-bavaria': (48.3, 11.0, 'Bavarian farmland'),
    'pl-mazovia': (52.0, 20.5, 'Mazovian plain'),
    'ro-wallachia': (44.3, 26.0, 'Wallachian plain'),
    'ro-transylvania': (46.5, 24.0, 'Transylvanian hills'),
    'ee-estonia': (58.6, 25.5, 'central Estonia'),
    'fi-lakes': (62.0, 26.0, 'Finnish lakeland'),
    'no-east': (60.3, 11.2, 'eastern Norway'),
    'is-south': (64.0, -20.5, 'south Iceland'),
    'it-tuscany': (43.3, 11.3, 'Tuscan hills'),
    'gr-thessaly': (39.5, 22.3, 'Thessaly plain'),
    'tr-anatolia': (39.0, 32.8, 'central Anatolia'),
    'us-kentucky': (38.0, -84.5, 'Bluegrass'),
    'us-ohio': (40.3, -83.0, 'central Ohio'),
    'us-georgia': (33.3, -83.5, 'Georgia piedmont'),
    'us-tx-hill': (30.3, -98.3, 'Texas Hill Country'),
    'us-kansas': (38.5, -98.0, 'Kansas wheat'),
    'us-wa-olympic': (47.6, -123.3, 'Olympic rainforest'),
    'ca-bc-coast': (49.25, -122.5, 'Fraser valley'),
    'mx-bajio': (20.6, -100.4, 'Bajio, Queretaro'),
    'ar-pampa': (-34.5, -60.5, 'Pampa'),
    'tz-zanzibar': (-6.1, 39.3, 'Zanzibar'),
    'ke-highlands': (-0.5, 36.9, 'Kenyan highlands'),
    'za-highveld': (-26.3, 28.6, 'Highveld'),
    'eg-nile': (25.7, 32.6, 'Nile valley at Luxor'),
    'ma-haouz': (31.5, -8.0, 'Haouz plain, Marrakesh'),
    'sa-najd': (24.7, 46.9, 'Najd desert, Riyadh'),
    'in-punjab': (30.9, 75.8, 'Punjab plain'),
    'in-deccan': (18.5, 74.2, 'Deccan plateau'),
    'th-central': (14.5, 100.6, 'Chao Phraya rice plain'),
    'id-java': (-7.6, 110.4, 'central Java'),
    'cn-north-plain': (36.0, 116.0, 'North China Plain'),
    'jp-kanto': (36.2, 139.8, 'Kanto plain'),
    'mn-steppe': (47.9, 106.5, 'Mongolian steppe'),
    'au-nsw': (-33.3, 149.0, 'central west NSW'),
    'au-outback': (-23.7, 133.9, 'Alice Springs'),
}


def wc_tile(la, lo):
    """The 3-degree tile's name holding a degree."""
    a, b = la - la % 3, lo - lo % 3
    return f"{'N' if a >= 0 else 'S'}{abs(a):02d}{'E' if b >= 0 else 'W'}{abs(b):03d}"


def wc_level(step):
    """The overview level nearest a step in metres (10 m a full pixel)."""
    best = None
    for k, f in enumerate(WC_OVERVIEWS):
        if 10 * f <= step * 1.3:
            best = k
    return best


def wc_read(lon, lat, step, cache):
    """WorldCover class of every texel (nearest pixel of the level nearest the step)."""
    key = hashlib.sha256(json.dumps([float(lon[0, 0]), float(lat[0, 0]), float(lon[-1, -1]), float(lat[-1, -1]),
                                     lon.shape, step]).encode()).hexdigest()[:24]
    hit = cache / f'{key}.npy'
    if hit.is_file():
        return np.load(hit)
    import rasterio
    from rasterio.windows import Window
    level = wc_level(step)
    factor = 1 if level is None else WC_OVERVIEWS[level]
    per = 12000 / factor
    out = np.zeros(lon.shape, np.uint8)
    tiles = {}
    for la in range(math.floor(float(lat.min())), math.floor(float(lat.max())) + 1):
        for lo in range(math.floor(float(lon.min())), math.floor(float(lon.max())) + 1):
            tiles.setdefault(wc_tile(la, lo), (la - la % 3, lo - lo % 3))
    env = rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',
                       GDAL_HTTP_MAX_RETRY=3, GDAL_HTTP_RETRY_DELAY=2, GDAL_HTTP_USERAGENT='EarthNG research (land cover)')
    with env:
        for name, (la0, lo0) in tiles.items():
            inside = (lat >= la0) & (lat < la0 + 3) & (lon >= lo0) & (lon < lo0 + 3)
            if not inside.any():
                continue
            col = ((lon[inside] - lo0) * per).astype(int)
            row = ((la0 + 3 - lat[inside]) * per).astype(int)
            c0, r0 = int(col.min()), int(row.min())
            w, h = int(col.max()) - c0 + 1, int(row.max()) - r0 + 1
            try:
                options = {} if level is None else {'overview_level': level}
                with rasterio.open('/vsicurl/' + WC.format(name), **options) as ds:
                    win = ds.read(1, window=Window(c0, r0, w, h))
            except rasterio.errors.RasterioIOError as exc:
                print('  no WorldCover', name, str(exc)[:80])
                continue
            out[inside] = win[np.clip(row - r0, 0, win.shape[0] - 1), np.clip(col - c0, 0, win.shape[1] - 1)]
    cache.mkdir(parents=True, exist_ok=True)
    np.save(hit, out)
    return out


def summarise(colour, cls, mask):
    out, shares = {}, {}
    total = max(1, int(mask.sum()))
    for c, name in NAMES.items():
        m = (cls == c) & mask
        shares[name] = round(float(m.sum()) / total, 4)
    samples = {}
    for c, name in NAMES.items():
        pick = ground_colour.inside(cls == c) & mask
        if pick.sum() >= 80:
            samples[name] = colour[pick]
    open_ = np.isin(cls, OPEN)
    pick = ground_colour.inside(open_) & mask
    if pick.sum() >= 80:
        samples['ground'] = colour[pick]
    for name, a in ground_colour.summary(samples).items():
        out[name] = a
    return out, shares


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--only', nargs='*')
    p.add_argument('--km', type=float, default=24)
    p.add_argument('--step', type=float, default=20)
    p.add_argument('--out', type=Path, default=ROOT / 'data/refs/worldcover.json')
    a = p.parse_args()
    old = json.loads(a.out.read_text(encoding='utf8')) if a.out.exists() else {}
    source = s2_colour.Source(ROOT / 'data/s2', lambda t: None)
    n = int(a.km * 1000 / a.step)
    for rid, (lat, lon, note) in ANCHORS.items():
        if a.only and rid not in a.only:
            continue
        crs = f'+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs'
        x0, y1 = -a.km * 500, a.km * 500
        rgb, mask = source.read(crs, x0, y1, a.step, a.step, n, n)
        glon, glat = s2_colour.Source.lonlat(crs, x0, y1, a.step, a.step, n, n)
        cls = wc_read(glon, glat, a.step, ROOT / 'data/refs/wc')
        colour = s2_colour.albedo(rgb)
        kinds, shares = summarise(colour, cls, mask & (cls > 0))
        old[rid] = {'lat': lat, 'lon': lon, 'note': note, 'km': a.km, 'step': a.step, 'shares': shares, 'kinds': kinds}
        print(f"{rid:18s} " + ' '.join(f"{k}={v['srgb']}" for k, v in kinds.items() if k in ('ground', 'meadow', 'farmland', 'forest', 'scrub', 'bare')),
              ' tree', shares.get('forest'))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(old, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()
