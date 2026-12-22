"""The colour of a place's bare open land from Sentinel-2: a small layer by degree of latitude and
longitude, for the real pack's ground and rock (palette.lua, groundcolour.lua).

    python earthng/tools/bare_colour.py --at LAT LON [--km 60] --out earthng_groundcolour_<name>.zip
    python earthng/tools/bare_colour.py --tiles N36W111 N36W110 --out ...

The palette of a place (palette.lua) comes from reference places within 700 km (palette_regions.json,
75 of them): Monument Valley's sand and rock were Flagstaff's, Sonora's and Las Vegas's beige-grey,
where the picture from space has a red-orange floor (sRGB ~170 120 74, red minus blue ~96; north-east
Arizona ~73, the Grand Canyon's rim ~45, Phoenix ~42; red-rocks run 17.12). Here the colour of the
bare land is measured where it is: the ESA WorldCover 2021 annual composite of Sentinel-2 (red, green,
blue, near infrared; cloud-free medians of a year; CC BY 4.0, s2_colour.py), read at its 16x overview
(~150 m a pixel), a pixel counted as bare where it has little green (NDVI under BARE_NDVI), is not
water (NDWI), snow (light and blue) or a cliff's shadow (dark against its window's bare land).

A degree is CELLS x CELLS cells (~2 km); a cell holds what the bare pixels of the WINDOW x WINDOW
cells round it have: their colour (sRGB 0-255, the palette's terms: s2_colour.albedo with its
saturation taken back, as palette.py UNSATURATE), how many there are, the share of the land they are,
and their spread (the middle half of their red minus blue and of their lightness). Where too few are
bare the cell is empty: the place keeps the palette it has (no new colour from no data).

A layer is a mod of its own (earthng/groundcolour/<tile>.json): nothing is read from the network in
the game. The data are the place's, not a pack's: any pack over the same degree reads the same file.

Walls (--walls, red rocks 18.12): the colour of the bare land measured on the walls themselves. A
pixel holds a wall where the steepest slope of the Terrarium z12 DEM (~38 m) inside it passes
WALL_SLOPE; a cell's wall colour is that of the bare wall pixels round it (its window, shadows left out
as for the floor), with how many there are. The floor's colour stood for the rock only where the floor
is bare: Bell Rock's red sandstone stands in a juniper wood (7 % bare), Zion's walls over a green
valley, and the rule had nothing to say there.
"""
import argparse
import json
import math
import os
import sys
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import s2_colour  # noqa: E402

SCHEMA = 'earthng-bare-colour-v1'
CELLS = 48                  # cells a degree each way (~2.3 km of latitude)
WINDOW = 3                  # cells each way a cell's numbers are taken over (~7 km)
LEVEL = 3                   # the composite's overview (16x: 750 px a degree, ~150 m)
BARE_NDVI = .15             # NDVI under which a pixel is bare land
WATER_NDWI = .05            # NDWI (green - nir) over which a pixel is water
SNOW = (.45, .02)           # albedo lightness over [0] with blue over red by [1]: snow or ice
SHADOW = .55                # a pixel darker than this share of its window's median bare lightness: shadow
MIN_BARE = 40               # bare pixels a window needs for a colour
WALL_SLOPE = 35             # degrees: the steepest DEM slope in a pixel over which it holds a wall
MIN_WALL = 6                # bare wall pixels a window needs for a wall colour
DEM_CACHE = HERE.parent / 'out' / 'world' / 'cache'
UNSATURATE = 1 / s2_colour.SATURATION
LUM = np.array([.2126, .7152, .0722], np.float32)


def tile_name(lat, lon):
    return s2_colour.tile_name(int(math.floor(lat)), int(math.floor(lon)))


def tile_of(name):
    """'N36W111' -> (36, -111): the degree's south-west corner."""
    lat = int(name[1:3]) * (1 if name[0] == 'N' else -1)
    lon = int(name[4:7]) * (1 if name[3] == 'E' else -1)
    return lat, lon


def tiles_round(lat, lon, km):
    """The degrees within km of a point."""
    dlat = km / 111.0
    dlon = km / (111.0 * max(.1, math.cos(math.radians(lat))))
    out = []
    for la in range(math.floor(lat - dlat), math.floor(lat + dlat) + 1):
        for lo in range(math.floor(lon - dlon), math.floor(lon + dlon) + 1):
            out.append(s2_colour.tile_name(la, lo))
    return out


def colour_of(reflectance):
    """The palette's colour (linear 0..1, ... x 3) of reflectance (... x 4): s2_colour.albedo with
    its saturation given back to the picture's."""
    a = s2_colour.albedo(reflectance)
    y = (a @ LUM)[..., None]
    return np.clip(y + (a - y) * UNSATURATE, 0, 1)


def classify(refl):
    """Per pixel: land (has data, not water), bare (land with little green, not snow) and the
    palette colour, from reflectance H x W x 4 (0..1)."""
    has = refl.any(axis=2)
    red, green, blue, nir = refl[..., 0], refl[..., 1], refl[..., 2], refl[..., 3]
    ndvi = (nir - red) / np.maximum(nir + red, 1e-4)
    ndwi = (green - nir) / np.maximum(green + nir, 1e-4)
    colour = colour_of(refl)
    lum = colour @ LUM
    water = ndwi > WATER_NDWI
    snow = (lum > SNOW[0]) & (blue > red + SNOW[1])
    land = has & ~water
    bare = land & (ndvi < BARE_NDVI) & ~snow
    return land, bare, colour, lum


def degree_slope(name, per, cache=DEM_CACHE, jobs=8):
    """The steepest slope (degrees) of the Terrarium z12 DEM inside each of a degree's per x per pixels
    (row 0 north), its tiles fetched into cache/terrain/12 where missing."""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    import fast_dem
    la, lo = tile_of(name)
    n = 2 ** 12
    def tx(lon): return (lon + 180) / 360 * n
    def ty(lat): return (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    x0, x1 = int(math.floor(tx(lo))), int(math.floor(tx(lo + 1) - 1e-9))
    y0, y1 = int(math.floor(ty(la + 1))), int(math.floor(ty(la) - 1e-9))
    tiles = [(x, y, Path(cache) / 'terrain/12' / str(x) / f'{y}.png') for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    def get(t):
        for attempt in range(4):
            try:
                return fast_dem.fetch(t[2])
            except Exception:
                if attempt == 3: raise
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(get, tiles))
    z = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), np.float32)
    for x, y, path in tiles:
        with Image.open(path) as image:
            z[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = \
                fast_dem.terrarium_heights(np.asarray(image.convert('RGB')))
    gy = (np.arange(z.shape[0]) + y0 * 256 + .5) / (256 * n)
    lat = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * gy))))
    lon = (np.arange(z.shape[1]) + x0 * 256 + .5) / (256 * n) * 360 - 180
    metres = 2 * math.pi * 6378137 / (256 * n) * np.cos(np.radians(lat))
    dy, dx = np.gradient(z)
    slope = np.degrees(np.arctan(np.hypot(dx, dy) / metres[:, None]))
    r = np.floor((la + 1 - lat) * per).astype(int)
    c = np.floor((lon - lo) * per).astype(int)
    kr, kc = (r >= 0) & (r < per), (c >= 0) & (c < per)
    slope, r, c = slope[kr][:, kc], r[kr], c[kc]
    sr = np.r_[0, np.flatnonzero(np.diff(r)) + 1]
    sc = np.r_[0, np.flatnonzero(np.diff(c)) + 1]
    pooled = np.maximum.reduceat(np.maximum.reduceat(slope, sr, axis=0), sc, axis=1)
    out = np.zeros((per, per), np.float32)
    out[np.ix_(r[sr], c[sc])] = pooled
    return out


def cells_of(refl, cells=CELLS, window=WINDOW, slope=None):
    """The layer's numbers of one degree's pixels (row 0 north): a list of CELLS x CELLS entries, row 0
    south, each [r, g, b, bare, share, rb_iqr, lum_iqr] or None; with slope (degree_slope, the same
    pixels) four more: the bare walls' [r, g, b, count] ([None, None, None, count] under MIN_WALL).
    A window with a wall colour and no floor colour (under MIN_BARE bare pixels) is
    [None, None, None, bare, share, None, None, r, g, b, count]."""
    h, w = refl.shape[:2]
    land, bare, colour, lum = classify(refl)
    wall = bare & (slope >= WALL_SLOPE) if slope is not None else None
    srgb = s2_colour._srgb(colour) * 255
    rb = srgb[..., 0] - srgb[..., 2]
    out = []
    half = window // 2
    for cj in range(cells):              # row 0 south
        for ci in range(cells):
            # the window's pixels: cells ci-half .. ci+half, rows counted from the north
            x0 = max(0, int((ci - half) * w / cells)); x1 = min(w, int((ci + half + 1) * w / cells))
            n0 = cells - 1 - cj
            y0 = max(0, int((n0 - half) * h / cells)); y1 = min(h, int((n0 + half + 1) * h / cells))
            b = bare[y0:y1, x0:x1]
            lnd = int(land[y0:y1, x0:x1].sum())
            nb = int(b.sum())
            if lnd == 0:
                out.append(None)
                continue
            # the walls' colour stands apart from the floor's (C1, release 1.3.4): a window with too
            # few bare pixels for a floor (MIN_BARE) still has its walls' (MIN_WALL), Bell Rock's
            walls = wall_of(colour[y0:y1, x0:x1], lum[y0:y1, x0:x1], wall[y0:y1, x0:x1]) if wall is not None else None
            entry, kept = None, 0
            if nb >= MIN_BARE:
                L = lum[y0:y1, x0:x1][b]
                # a cliff's shadow is not the rock's colour
                keep = L >= SHADOW * np.median(L)
                c = colour[y0:y1, x0:x1][b][keep]
                L = L[keep]
                r = rb[y0:y1, x0:x1][b][keep]
                kept = int(len(c))
                if kept >= MIN_BARE:
                    lo, hi = np.percentile(L, (25, 75))
                    mid = np.median(c[(L >= lo) & (L <= hi)], axis=0)
                    s = (s2_colour._srgb(mid) * 255).round().astype(int).tolist()
                    rq = np.percentile(r, (25, 75))
                    entry = [s[0], s[1], s[2], kept, round(nb / lnd, 3), round(float(rq[1] - rq[0]), 1),
                             round(float(hi - lo), 4)]
            elif nb:
                L = lum[y0:y1, x0:x1][b]
                kept = int((L >= SHADOW * np.median(L)).sum())
            if entry is None:
                if walls is None or walls[0] is None:
                    out.append(None)
                    continue
                # no floor colour: its count and share as they are (groundcolour.lua: confidence 0)
                entry = [None, None, None, kept, round(nb / lnd, 3), None, None]
            if walls is not None:
                entry += walls
            out.append(entry)
    return out


def wall_of(colour, lum, wall):
    """[r, g, b, count] of a window's bare wall pixels (sRGB 0-255; shadows left out as on the floor),
    [None, None, None, count] under MIN_WALL."""
    L = lum[wall]
    if len(L) == 0:
        return [None, None, None, 0]
    keep = L >= SHADOW * np.median(L)
    c, L = colour[wall][keep], L[keep]
    if len(c) < MIN_WALL:
        return [None, None, None, int(len(c))]
    lo, hi = np.percentile(L, (25, 75))
    mid = np.median(c[(L >= lo) & (L <= hi)], axis=0)
    s = (s2_colour._srgb(mid) * 255).round().astype(int).tolist()
    return [s[0], s[1], s[2], int(len(c))]


def read_degree(source, name):
    """A degree's composite at LEVEL (H x W x 4 reflectance 0..1, row 0 north), or None (no file)."""
    la, lo = tile_of(name)
    per = s2_colour.DEGREE_PX // s2_colour.OVERVIEWS[LEVEL]
    key = None
    if source.cache:
        key = source.cache / f'bare-{name}-{LEVEL}.npz'
        if key.is_file():
            with np.load(key) as data:
                px = data['px']
            return None if px.size == 0 else px.astype(np.float32) / 10000
    px = source.window(la, lo, LEVEL, 0, 0, per, per)
    if source.cache:
        source.cache.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(key, px=px if px is not None else np.zeros(0, np.uint16))
    return None if px is None else px.astype(np.float32) / 10000


def layer(name, refl, slope=None):
    la, lo = tile_of(name)
    d = {'schema': SCHEMA, 'tile': name, 'lat': la, 'lon': lo, 'cells': CELLS, 'window': WINDOW,
         'level': LEVEL, 'bareNdvi': BARE_NDVI,
         'source': s2_colour.ATTRIBUTION, 'license': s2_colour.LICENSE,
         # [r, g, b (sRGB 0-255), bare pixels, bare share of the land, red-blue IQR, lightness IQR]
         'fields': ['r', 'g', 'b', 'bare', 'share', 'rbIqr', 'lumIqr'],
         'data': cells_of(refl, slope=slope)}
    if slope is not None:
        d['fields'] += ['wallR', 'wallG', 'wallB', 'wall']
        d['wallSlope'] = WALL_SLOPE
        d['dem'] = 'Terrarium z12 (Mapzen / AWS Terrain Tiles)'
    return d


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--at', type=float, nargs=2, metavar=('LAT', 'LON'))
    p.add_argument('--km', type=float, default=60)
    p.add_argument('--tiles', nargs='*', default=[])
    p.add_argument('--cache', type=Path, default=HERE.parent / 'data' / 's2')
    p.add_argument('--out', type=Path, required=True, help='a ZIP (a mod) or a folder')
    p.add_argument('--walls', action='store_true', help='the colour of the bare walls too (the DEM\'s slope)')
    a = p.parse_args()
    names = list(a.tiles)
    if a.at:
        names += [n for n in tiles_round(a.at[0], a.at[1], a.km) if n not in names]
    source = s2_colour.Source(a.cache, print)
    files = {}
    for name in names:
        refl = read_degree(source, name)
        if refl is None:
            print(name, 'no data')
            continue
        slope = degree_slope(name, refl.shape[0]) if a.walls else None
        d = layer(name, refl, slope)
        full = sum(1 for c in d['data'] if c)
        walls = sum(1 for c in d['data'] if c and len(c) > 7 and c[7] is not None)
        print(name, f'{full} of {CELLS * CELLS} cells with a colour' + (f', {walls} with a wall colour' if a.walls else ''))
        files[f'earthng/groundcolour/{name}.json'] = json.dumps(d, separators=(',', ':')).encode()
    if a.out.suffix == '.zip':
        a.out.parent.mkdir(parents=True, exist_ok=True)
        tmp = a.out.with_suffix('.tmp')
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for path in sorted(files):
                info = zipfile.ZipInfo(path, date_time=(2020, 1, 1, 0, 0, 0))
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o600 << 16
                z.writestr(info, files[path])
        os.replace(tmp, a.out)
    else:
        for path, data in files.items():
            q = a.out / path
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(data)
    print(a.out, len(files), 'tiles')


if __name__ == '__main__':
    main()
