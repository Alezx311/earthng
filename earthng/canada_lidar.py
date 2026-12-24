"""Canada's open LiDAR (NRCan HRDEM mosaic) for a pack: the ground, the buildings' heights and roofs, the trees.

OSM in Canada has outlines but hardly any heights: of 18,007 buildings round Halifax 150 name their
levels, and 48 km2 hold 709 mapped trees. Natural Resources Canada publishes a 1 m bare-earth model
(DTM) and a 1 m surface model (DSM) of most of the settled country. This module joins them on:

- refine(): the DTM burnt into the cached Terrarium tiles, z12 and z13, the way est_dem does it for
  Estonia (same files, same restore), so every later reader takes it unchanged;
- enrich(): a copy of the source tiles in which a building without a height gets `height` (as the
  generator reads it, height_tags), `roof:shape` and `roof:height`, and a tree stands (natural=tree with `height`,
  `diameter_crown`, `leaf_type`, `genus`) where the surface has a crown, but deep inside a wood; a
  closed canopy OSM does not know becomes natural=wood.

What OSM already says always wins. The copies are never edited in place, and nothing here goes back
to OSM: heights are measured, but leaf_type and genus are guesses (GENUS) that only choose a model.

Data: Natural Resources Canada, High Resolution Digital Elevation Model Mosaic (CanElevation),
Open Government Licence - Canada, https://open.canada.ca/en/open-government-licence-canada
Read straight from the mosaic's cloud GeoTIFFs, a square kilometre at a time.
Needs scipy and rasterio besides requirements-fast.txt.
"""
import argparse
from collections import OrderedDict
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import shutil
import threading
import time
import urllib.request

import numpy as np

VERSION = 'canada-lidar-6'
SHEET = 1000                     # metres of EPSG:3979 a sheet's side; one pixel a metre
NODATA = -1000.0                 # the files' -32767, and anything as deep
LAYERS = ('dtm', 'dsm')
# The mosaic's files, 500 km squares of whole EPSG:3979 metres, with their addresses (58 in 2026)
FILES = 'https://datacube.services.geo.ca/api/collections/hrdem-mosaic-1m/items?limit=1000'
AGENT = 'EarthNG/0.1 (+https://github.com/Alezx311/earthng)'
CREDIT = {'source': 'Natural Resources Canada', 'data': 'High Resolution Digital Elevation Model Mosaic (CanElevation)',
          'license': 'Open Government Licence - Canada',
          'url': 'https://open.canada.ca/data/en/dataset/0fe65119-e96e-4a57-8bfe-9d9245fba06b'}
# GDAL reads only the pieces of a file that a sheet needs: no listing of the folder, no sidecar files
GDAL = {'GDAL_DISABLE_READDIR_ON_OPEN': 'EMPTY_DIR', 'GDAL_HTTP_TIMEOUT': 90, 'GDAL_HTTP_CONNECTTIMEOUT': 30,
        'GDAL_HTTP_USERAGENT': AGENT}
_LISTING = threading.Lock()
_MOSAIC = None                   # a worker process's own (_job)
TRIES = 6                        # a sheet is asked for so often, with a longer wait each time
EMPTY_DAYS = 30                  # then an area without data is asked for again: the mosaic grows
RIM = 40                         # metres a sheet of canopy is read past its edges
SYNTHETIC = 8_000_000_000_000    # ids of what is added, over est_roads' and OSM's own

FEATHER = 200.0                  # metres over which the ground fades into Terrarium at the data's edge
STOREY = 3.0
EDGE = 1.5                       # metres inside a footprint that a wall's pixel may still spoil
FLAT = 1.0                       # a roof whose middle stands less than this over its edge is flat
TREE = 3.5                       # metres: lower than this is a hedge, a car, a van
WALL = 2.0                       # metres round a footprint: OSM's outline and the scan's walls differ by as much
VERGE = 1.0                      # metres past a road's asphalt without a trunk: OSM's line is no better
CROWN = 16.0                     # metres: a wider crown is a clump of trees
SKIRT = 20.0                     # metres into a wood that its trees are measured ones
WOOD = 2500.0                    # m2 of closed canopy: a wood, not a row of trees
# Settled Canada's common planted trees, a guess by leaf type alone
GENUS = {'broadleaved': ('Acer', 'Acer', 'Acer', 'Quercus', 'Ulmus', 'Betula', 'Tilia', 'Fraxinus'),
         'needleleaved': ('Picea', 'Picea', 'Picea', 'Abies', 'Pinus')}


def sheets(box):
    """The (e, n) kilometre indices of the sheets under an EPSG:3979 box (w, s, e, n)."""
    w, s, e, n = (math.floor(v / SHEET) for v in box)
    return [(i, j) for i in range(w, e + 1) for j in range(s, n + 1)]


def metres(box):
    """The EPSG:3979 box round a (w, s, e, n) box in degrees."""
    from pyproj import Transformer
    w, s, e, n = box
    x, y = Transformer.from_crs(4326, 3979, always_xy=True).transform(*np.meshgrid(np.linspace(w, e, 25), np.linspace(s, n, 25)))
    return x.min(), y.min(), x.max(), y.max()


# A route's or a section's map holds every 1 km cell its outline touches: whole cells, whose far corner
# is 1.42 km off, the 100 m round them a cell knows of, and the fade, which belongs outside the map.
# With the outline's own sheets alone 56 of the 216 highway cells between Halifax and Truro lay partly
# or wholly on the 24 m ground.
REACH = 1000.0 * 2 ** .5 + 100.0 + FEATHER


def under(box, rings=None, margin=60.0):
    """The sheets that touch a (w, s, e, n) box in degrees. North is not up in EPSG:3979: the box
    lies aslant there (28 degrees in Nova Scotia) and its bounding box holds twice the sheets.
    rings: [[(lon, lat), ...], ...] outlines (a road's corridor): the sheets of every cell they touch."""
    import shapely
    from pyproj import Transformer
    w, s, e, n = box
    t = np.linspace(0, 1, 25)
    lon = np.r_[w + (e - w) * t, np.full(25, e), e - (e - w) * t, np.full(25, w)]
    lat = np.r_[np.full(25, s), s + (n - s) * t, np.full(25, n), n - (n - s) * t]
    to = Transformer.from_crs(4326, 3979, always_xy=True)
    outline = shapely.Polygon(np.c_[to.transform(lon, lat)]).buffer(REACH if rings else margin)
    if rings:
        inside = [shapely.Polygon(np.c_[to.transform(*np.array(ring, float)[:, :2].T)]).buffer(REACH) for ring in rings]
        outline = outline & shapely.union_all(inside)
    shapely.prepare(outline)
    return [(i, j) for i, j in sheets(outline.bounds)
            if outline.intersects(shapely.box(i * SHEET, j * SHEET, (i + 1) * SHEET, (j + 1) * SHEET))]


def require():
    """Say what is missing before hundreds of megabytes are fetched, not after."""
    from importlib.util import find_spec
    missing = [name for name in ('scipy', 'rasterio') if find_spec(name) is None]
    if missing:
        raise RuntimeError(f"the Canadian LiDAR needs {' and '.join(missing)}: "
                           f".venv\\Scripts\\python.exe -m pip install {' '.join(missing)}")


def here(layer, e, n, cache):
    """The sheet's file in the cache, None where the mosaic had no data lately, False if it is to be fetched."""
    folder = Path(cache) / 'canada' / layer
    path, none = folder / f'{e}_{n}.tif', folder / f'{e}_{n}.none'
    if path.exists():
        return path
    if none.exists() and time.time() - none.stat().st_mtime < EMPTY_DAYS * 86400:
        return None
    return False


def files(cache, opener=None):
    """The mosaic's files: [[w, s, e, n, {layer: address}], ...] in metres of EPSG:3979. The list is
    kept for EMPTY_DAYS, and an older one still serves while the catalogue does not answer."""
    path = Path(cache) / 'canada' / 'files.json'
    with _LISTING:
        kept = json.loads(path.read_text(encoding='utf8')) if path.exists() else None
        if kept and time.time() - path.stat().st_mtime < EMPTY_DAYS * 86400:
            return kept
        try:
            request = urllib.request.Request(FILES, headers={'User-Agent': AGENT})
            if opener is None:
                import tls
                response = urllib.request.urlopen(request, timeout=90, context=tls.context())
            else:
                response = opener(request, timeout=90)
            with response:
                items = json.load(response)['features']
            found = []
            for item in items:
                (dx, _, w, _, dy, n), (rows, columns) = item['properties']['proj:transform'][:6], item['properties']['proj:shape']
                if (dx, dy) != (1, -1) or w % 1 or n % 1:
                    raise ValueError(f"{item['id']} is not in whole metres")
                found.append([int(w), int(n) - rows, int(w) + columns, int(n), {k: item['assets'][k]['href'] for k in LAYERS}])
            if not found:
                raise ValueError('no file in the list')
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:     # urllib's are OSErrors
            if kept:
                return kept
            raise OSError(f'the list of the mosaic\'s files did not come ({exc})') from exc
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f'.{os.getpid()}.part')
        part.write_text(json.dumps(found), encoding='utf8')
        os.replace(part, path)
        return found


def read_window(layer, box, cache):
    """Heights of a (w, s, e, n) box of whole metres out of the mosaic's files, the north row first."""
    import rasterio
    from rasterio.windows import Window
    w, s, e, n = box
    out = np.full((n - s, e - w), -32767, np.float32)
    for left, bottom, right, top, address in files(cache):
        x0, y0, x1, y1 = max(w, left), max(s, bottom), min(e, right), min(n, top)
        if x0 >= x1 or y0 >= y1:
            continue
        with rasterio.Env(**GDAL), rasterio.open(address[layer]) as source:
            data = source.read(1, window=Window(x0 - left, top - y1, x1 - x0, y1 - y0))
        part = out[n - y1:n - y0, x0 - w:x1 - w]
        part[:] = np.where(part > NODATA, part, data)
    return out


def fetch_sheet(layer, e, n, cache, read=None, wait=time.sleep):
    """The sheet's GeoTIFF in cache/canada/<layer>/<e>_<n>.tif; None (and a .none marker) where the
    mosaic has no data at all. A broken line is tried again, TRIES times in all."""
    known = here(layer, e, n, cache)
    if known is not False:
        return known
    for attempt in range(1, TRIES + 1):
        try:
            return _fetch(layer, e, n, cache, read or read_window)
        except (OSError, ValueError) as exc:                                 # rasterio's read errors are OSErrors
            if attempt == TRIES:
                raise RuntimeError(f'Canadian LiDAR: sheet {layer} {e}_{n} did not come ({exc}). What is '
                                   'here is kept: run the same command again to go on') from exc
        wait(min(30, 2 ** attempt))


def _fetch(layer, e, n, cache, read):
    from PIL import Image
    folder = Path(cache) / 'canada' / layer
    path, none = folder / f'{e}_{n}.tif', folder / f'{e}_{n}.none'
    folder.mkdir(parents=True, exist_ok=True)
    heights = np.asarray(read(layer, (e * SHEET, n * SHEET, (e + 1) * SHEET, (n + 1) * SHEET), cache), np.float32)
    if heights.shape != (SHEET, SHEET):
        raise ValueError(f'a picture of {heights.shape} for {SHEET} m')
    if not (heights > NODATA).any():
        none.write_bytes(b'')
        return None
    part = path.with_suffix(f'.{os.getpid()}.part')
    Image.fromarray(np.where(heights > NODATA, heights, np.float32(-32767))).save(part, format='TIFF')
    os.replace(part, path)
    none.unlink(missing_ok=True)
    return path


def read_tiff(source):
    from PIL import Image
    with Image.open(source) as image:
        data = np.array(image, np.float32)
    if not (np.abs(data) < 1e5).all():                 # no height is a hundred kilometres
        raise ValueError('the picture holds no heights')
    return data


class Mosaic:
    """The cached sheets of both layers as one surface; what no sheet covers is NaN."""

    def __init__(self, cache, box=None, read=None, fetch=True, keep=24, rings=None):
        """box: (w, s, e, n) degrees; no sheet beyond it (and beyond rings, see under) is asked for."""
        self.cache, self.read, self.fetch, self.keep = Path(cache), read, fetch, keep
        self.wanted = set(under(box, rings)) if box else None
        self.held = OrderedDict()

    def fill(self, jobs=6, emit=print):
        """Fetch every sheet of the box now, several at a time."""
        from concurrent.futures import ThreadPoolExecutor
        if not self.fetch or not self.wanted:
            return
        missing = [(layer, e, n) for layer in LAYERS for e, n in sorted(self.wanted) if here(layer, e, n, self.cache) is False]
        if missing:
            self.cache.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self.cache).free / 2 ** 20
            if free < 4 * len(missing) + 2048:
                raise RuntimeError(f'Canadian LiDAR: {4 * len(missing)} MB to download and {free:.0f} MB free on the disk of {self.cache}')
            emit(f'Canadian LiDAR: downloading {len(missing)} sheets, about {4 * len(missing)} MB')
            pool = ThreadPoolExecutor(jobs)
            try:
                for k, _ in enumerate(pool.map(lambda t: fetch_sheet(*t, self.cache, self.read), missing), 1):
                    if k % 25 == 0:
                        emit(f'Canadian LiDAR: {k}/{len(missing)} sheets here')
            finally:                                   # Ctrl+C or a sheet that fails: not the hundreds after it too
                pool.shutdown(cancel_futures=True)
        empty = self.empty()
        if empty:
            emit(f'Canadian LiDAR: no scan for {len(empty)} of {len(self.wanted)} km2 sheets; the ordinary ground stays there')

    def empty(self):
        """The wanted sheets without bare earth: outside the mosaic, water, or outside Canada."""
        return sorted(s for s in self.wanted or () if here('dtm', *s, self.cache) is None)

    def sheet(self, layer, e, n):
        key = (layer, e, n)
        if key not in self.held:
            path = self.cache / 'canada' / layer / f'{e}_{n}.tif'
            if self.wanted is not None and (e, n) not in self.wanted:
                path = None
            elif self.fetch:
                path = fetch_sheet(layer, e, n, self.cache, self.read)
            data = None
            if path is not None and path.exists():
                try:
                    data = read_tiff(path)
                except (OSError, ValueError, SyntaxError) as exc:      # Pillow's own errors are among them
                    path.unlink(missing_ok=True)
                    raise RuntimeError(f'Canadian LiDAR: {path} was damaged and is deleted: run the same command again') from exc
                data = np.where(data > NODATA, data, np.nan)[:SHEET, :SHEET]
            self.held[key] = data
            if len(self.held) > self.keep:
                self.held.popitem(last=False)
        self.held.move_to_end(key)
        return self.held[key]

    def window(self, layer, w, s, e, n):
        """Heights of whole metres [w, e) x [s, n), the north row first."""
        out = np.full((n - s, e - w), np.nan, np.float32)
        for i, j in sheets((w, s, e - 1, n - 1)):
            data = self.sheet(layer, i, j)
            if data is None:
                continue
            x0, x1 = max(w, i * SHEET), min(e, (i + 1) * SHEET)
            y0, y1 = max(s, j * SHEET), min(n, (j + 1) * SHEET)
            top = (j + 1) * SHEET
            out[n - y1:n - y0, x0 - w:x1 - w] = data[top - y1:top - y0, x0 - i * SHEET:x1 - i * SHEET]
        return out


# --- the ground ---------------------------------------------------------------------------------

def _burn(base, X, Y, dtm, size):
    """base heights at EPSG:3979 points X, Y with the DTM feathered in; None without any data.
    size: metres between the points, so each takes the mean of its own patch of ground."""
    from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates
    if not any(dtm.sheet('dtm', i, j) is not None for i, j in sheets((X.min() - 260, Y.min() - 260, X.max() + 260, Y.max() + 260))):
        return None
    # the mean of f x f metres: finer than the points need, and a tile is 50 km2
    f = max(1, int(size / 3))
    w, s = int(math.floor(X.min())) - 260, int(math.floor(Y.min())) - 260
    nx, ny = (int(math.ceil(X.max())) + 260 - w) // f, (int(math.ceil(Y.max())) + 260 - s) // f
    n = s + ny * f
    total, share = np.zeros((ny, nx), np.float32), np.zeros((ny, nx), np.float32)
    for r in range(0, ny, 256):                         # in bands: the whole at 1 m is 250 MB a copy
        rows = min(256, ny - r)
        z = dtm.window('dtm', w, n - (r + rows) * f, w + nx * f, n - r * f)
        known = np.isfinite(z)
        shape = rows, f, nx, f
        total[r:r + rows] = np.where(known, z, 0).reshape(shape).sum((1, 3))
        share[r:r + rows] = known.reshape(shape).mean((1, 3))
    if not share.any():
        return None
    total /= f * f
    sigma = max(.8, size / 3) / f
    share = gaussian_filter(share, sigma)
    smooth = gaussian_filter(total, sigma) / np.maximum(share, 1e-6)
    # small holes are filled by the smoothing; the distance to the data's edge fades the rest out
    solid = share > .02
    reach = distance_transform_edt(solid) * f if not solid.all() else np.full(solid.shape, FEATHER)
    at = [(n - Y.ravel()) / f - .5, (X.ravel() - w) / f - .5]
    weight = np.clip(map_coordinates(reach.astype(np.float32), at, order=1, mode='nearest') / FEATHER, 0, 1)
    weight = (weight * weight * (3 - 2 * weight)).reshape(X.shape)
    return base + (map_coordinates(smooth, at, order=1, mode='nearest').reshape(X.shape) - base) * weight


def refine(tiles, cache, mosaic=None, emit=print):
    """Burn the DTM into the cached z12 tiles (fast_dem.audit) and their z13 children. The first
    burn keeps the original in terrain/12.orig; est_dem.restore puts it back."""
    import est_dem
    from PIL import Image
    from pyproj import Transformer
    from fast_sources import Terrain
    require()
    cache, mosaic = Path(cache), mosaic or Mosaic(cache)
    to = Transformer.from_crs(3857, 3979, always_xy=True)
    done = []

    def save(path, heights):
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f'.{os.getpid()}.part')
        Image.fromarray(est_dem.encode(heights), 'RGB').save(part, format='PNG')
        os.replace(part, path)

    for path in map(Path, tiles):
        x, y = est_dem.tile_of(path)
        original = cache / 'terrain' / '12.orig' / str(x) / f'{y}.png'
        if not original.exists():
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, original)
        left, _bottom, _right, top = est_dem.tile_bounds(x, y)
        px = est_dem.TILE / 256
        mx, my = np.meshgrid(left + (np.arange(256) + .5) * px, top - (np.arange(256) + .5) * px)
        with Image.open(original) as image:
            base = est_dem.decode(np.asarray(image.convert('RGB')))
        X, Y = to.transform(mx, my)
        heights = _burn(base, X, Y, mosaic, px * .7)
        if heights is not None:
            save(path, heights)
            done.append((x, y))
        emit(f'Canadian LiDAR: ground tile {x}/{y} {"refined" if heights is not None else "has no data"}')
    fine = Terrain(cache, zoom=13)
    for x, y in done:
        size = est_dem.TILE / 2
        px = size / 256
        for a, b in [(2 * x + i, 2 * y + j) for i in (0, 1) for j in (0, 1)]:
            # pixel X of z13 samples the ground at X itself (est_dem.burn_fine)
            mx, my = np.meshgrid(-est_dem.R + a * size + np.arange(256) * px, est_dem.R - b * size - np.arange(256) * px)
            try:
                base = fine.upsampled(a, b)
            except FileNotFoundError:            # a neighbour past the cache's edge
                continue
            X, Y = to.transform(mx, my)
            heights = _burn(base, X, Y, mosaic, px * .7)
            if heights is not None:
                save(cache / 'terrain' / '13' / str(a) / f'{b}.png', heights)
    if done:
        record = cache / 'canada' / 'burnt.json'
        record.parent.mkdir(parents=True, exist_ok=True)
        burnt = set(json.loads(record.read_text())) if record.is_file() else set()
        record.write_text(json.dumps(sorted(burnt | {f'{x}/{y}' for x, y in done})))
    return len(done)


def credit(index, cache):
    """CREDIT for a pack whose source tiles or ground carry the mosaic, else None. A burn outlives the
    build that made it: the record says which tiles have it."""
    if index.get('lidar'):
        return CREDIT
    record = Path(cache) / 'canada' / 'burnt.json'
    if not record.is_file():
        return None
    import est_dem
    import fast_dem
    burnt = set(json.loads(record.read_text()))
    under = (est_dem.tile_of(Path(p)) for p in fast_dem.audit(index, cache))
    return CREDIT if any(f'{x}/{y}' in burnt for x, y in under) else None


# --- buildings ----------------------------------------------------------------------------------

def _frame(ring):
    """Centre, long axis, cross axis, length and width of a ring's least rectangle."""
    import shapely
    box = np.array(shapely.Polygon(ring).minimum_rotated_rectangle.exterior.coords)[:4]
    a, b = box[1] - box[0], box[2] - box[1]
    if np.hypot(*a) < np.hypot(*b):
        a, b = b, a
    length, width = float(np.hypot(*a)), float(np.hypot(*b))
    return box.mean(0), a / max(length, 1e-9), b / max(width, 1e-9), length, width


def measure(polygon, mosaic):
    """{'top', 'eave', 'shape'} of a footprint (EPSG:3979) from the surface over the ground, or None.

    top: the roof's highest line over the ground beside the walls. eave: the height at the walls,
    carried down the measured slope over the pixels a wall spoils. shape: flat, gabled or hipped."""
    from shapely import contains_xy
    w, s, e, n = polygon.bounds
    w, s, e, n = int(w) - 4, int(s) - 4, int(e) + 5, int(n) + 5
    if e - w > 700 or n - s > 700:
        return None
    dtm, dsm = mosaic.window('dtm', w, s, e, n), mosaic.window('dsm', w, s, e, n)
    X, Y = np.meshgrid(np.arange(w, e) + .5, n - .5 - np.arange(n - s))
    ground = dtm[contains_xy(polygon.buffer(3), X, Y) & ~contains_xy(polygon.buffer(1), X, Y) & np.isfinite(dtm)]
    inner = polygon.buffer(-EDGE)
    if inner.is_empty or inner.area < 6:
        inner = polygon.buffer(-.7)
    if inner.is_empty or ground.size < 6:
        return None
    mask = contains_xy(inner, X, Y) & np.isfinite(dsm)
    if mask.sum() < 5:
        return None
    base = float(np.median(ground))
    z = dsm[mask] - base
    solid = z > 1.8
    # a footprint with no building on it (torn down, not built yet, shifted) says nothing
    if solid.mean() < .7:
        return None
    x, y, z = X[mask][solid], Y[mask][solid], z[solid]
    centre, along, across, length, width = _frame(np.array(polygon.exterior.coords))
    u = (x - centre[0]) * along[0] + (y - centre[1]) * along[1]
    v = (x - centre[0]) * across[0] + (y - centre[1]) * across[1]
    low, level = _level(z)
    flat = {'top': level, 'eave': level, 'shape': 'flat'}
    unsure = {'top': float(np.percentile(z[low], 90)), 'eave': float(np.percentile(z[low], 20)), 'shape': None}
    if z.size < 16:
        # of a shed or a narrow house only the strip under the ridge is measured, as level as a flat roof:
        # no roof is named, and the usual share of its height is the roof's
        top = unsure['top']
        return {'top': top, 'eave': min(unsure['eave'], top - min(2.0, .3 * top)), 'shape': None}
    if width > 22:
        return flat if np.ptp(np.percentile(z[low], (10, 90))) < 1.5 else unsure
    if width < 5 or polygon.area / max(1e-9, length * width) < .75:
        return unsure
    # a tent over the long axis, or over the short one where the plan is nearly square
    best = min((_tent(a, b, l, w) + (turned,) for turned, a, b, l, w in ((False, u, v, length, width), (True, v, u, width, length))
                if not turned or length < 1.35 * width for a, b, l, w in [((a, z), b, l, w)]), key=lambda t: t[0])
    miss, ridge, slope, shift, turned = best
    a, b, l, w = (v, u, width, length) if turned else (u, v, length, width)
    fall = slope * w / 2
    plain = float(np.sort(np.abs(z - level))[:max(8, int(.7 * z.size))].mean())
    # a house's shallow roof under an outline a metre off fits no tent; still it is not flat:
    # a flat one is level from wall to wall
    even = polygon.area > 260 or np.ptp(np.percentile(z[low], (10, 90))) < .5
    if fall < .7:
        return flat if plain < .25 and even else unsure
    if miss > .7 * plain or miss > .5:
        return flat if plain < .15 and even else unsure
    # a hip falls at the ends too: which of the two roofs do the ends lie on?
    ends = np.abs(a) > l / 2 - max(EDGE + 1.2, w / 3)
    gable = ridge - slope * np.abs(b[ends] - shift)
    hip = np.minimum(gable, ridge - slope * np.maximum(0, np.abs(a[ends]) - (l - w) / 2))
    hipped = not turned and ends.sum() >= 4 and np.median(np.abs(z[ends] - hip)) < .7 * np.median(np.abs(z[ends] - gable))
    # (the generator lays a ridge along the longer side: a turned one, on a nearly square plan, turns)
    return {'top': ridge, 'eave': max(2.0, ridge - fall), 'shape': 'hipped' if hipped else 'gabled'}


def _level(z):
    """(mask of the points of a flat roof, its height): what stands far over the rest is a tree."""
    keep = np.ones(z.size, bool)
    for _ in range(4):
        mid = float(np.median(z[keep]))
        keep = z < mid + max(1.0, 2.5 * float(np.median(np.abs(z[keep] - mid))))
    return keep, float(np.median(z[keep]))


def _tent(along, v, length, width):
    """(mean miss, ridge height, slope, ridge's shift) of the best z = ridge - slope |v - shift| in the
    middle of the length. Only what stands over the fit is dropped: trees hang over a roof."""
    a, z = along
    mid = np.abs(a) < length / 2 - min(width / 2, length / 3)
    if mid.sum() < 12:
        mid = np.ones(z.size, bool)
    v, z = v[mid], z[mid]
    best = (9e9, 0.0, 0.0, 0.0)
    for shift in (0.0, -.8, .8, -1.6, 1.6):               # OSM's outline stands a metre or two off the scan's
        d = np.abs(v - shift)
        keep = np.ones(z.size, bool)
        slope = ridge = 0.0
        for _ in range(5):
            q, h = d[keep], z[keep]
            m = q.mean()
            spread = ((q - m) ** 2).sum()
            slope = float(-((q - m) * (h - h.mean())).sum() / spread) if spread > 1e-6 else 0.0
            ridge = float(h.mean() + slope * m)
            over = z - (ridge - slope * d)
            keep = over < max(.35, 2 * float(np.median(np.abs(over[keep]))))
            if keep.sum() < 10:
                break
        least = np.sort(np.abs(z - (ridge - slope * d)))[:max(8, int(.7 * z.size))]
        found = (float(least.mean()) + .02 * abs(shift), ridge, slope, shift)
        if keep.sum() >= max(10, .4 * z.size) and found[0] < best[0]:
            best = found
    return best


def height_tags(tags, found, small=True):
    """The tags a measured building gets; what OSM names stays as it is.

    `height` is written the way the generator draws it: the walls' height, the roof standing on it
    by `roof:height` (test_layers: a 12 m building with a 4 m roof has its ridge at 16 m)."""
    if found is None or 'height' in tags or 'building:levels' in tags or 'min_height' in tags or tags.get('building') == 'roof':
        return {}
    rise = found['top'] - found['eave']
    pitched = found['shape'] not in (None, 'flat')
    if not pitched and 'roof:shape' in tags and tags['roof:shape'] != 'flat':
        pitched = rise > .5
    # an undecided roof on a small house: the generator gives it a pitched one of its own
    guessed = found['shape'] is None and small and 'roof:shape' not in tags and rise > .5
    out = {'height': f'{max(2.2, found["eave"] if pitched or guessed else found["top"]):.1f}'}
    if found['shape'] and 'roof:shape' not in tags:
        out['roof:shape'] = found['shape']
    if (pitched or guessed) and 'roof:height' not in tags:
        out['roof:height'] = f'{min(rise, 6.0):.1f}'
    return out


# --- trees --------------------------------------------------------------------------------------

def crowns(high, blocked):
    """Trees of a canopy height grid (metres, 1 m a pixel): (rows, cols, heights, crown widths, needle).

    A crown's top is the highest smoothed pixel within a reach that grows with its height; its
    ground is what flows down from it (a watershed of the canopy). blocked: pixels of buildings."""
    from scipy import ndimage as nd
    high = np.where(blocked | ~np.isfinite(high), 0, high)
    high = np.clip(high, 0, 45)
    # a wire, a pole, a lamp: nothing wider than a pixel or two
    solid = nd.binary_opening(high > 2.0, np.ones((3, 3), bool))
    high = np.where(solid, high, 0)
    smooth = nd.gaussian_filter(high, .9)
    peak = np.zeros(high.shape, bool)
    for low, up, reach in ((TREE, 7, 2), (7, 12, 3), (12, 45.1, 4)):
        yy, xx = np.mgrid[-reach:reach + 1, -reach:reach + 1]
        peak |= (smooth >= nd.maximum_filter(smooth, footprint=xx * xx + yy * yy <= reach * reach + 1)) & (smooth >= low * .85) & (smooth < up)
    marks, count = nd.label(peak, np.ones((3, 3), int))
    if not count:
        return tuple(np.zeros(0) for _ in range(5))
    index = np.arange(1, count + 1)
    where = np.array(nd.maximum_position(smooth, marks, index), int).reshape(-1, 2)
    seeds = np.zeros(high.shape, np.int32)
    seeds[where[:, 0], where[:, 1]] = index
    seeds[high <= 0] = count + 1
    basin = nd.watershed_ift((65535 - np.clip(smooth * 1000, 0, 65535)).astype(np.uint16), seeds, np.ones((3, 3), int))
    top = nd.maximum(high, basin, index)
    crown = (basin <= count) & (high > .35 * np.r_[0, top, 0][np.clip(basin, 0, count + 1)])
    area = nd.sum(crown, basin, index)
    width = 2 * np.sqrt(area / np.pi)
    mean = nd.sum(np.where(crown, high, 0), basin, index) / np.maximum(area, 1)
    keep = (top >= TREE) & (area >= 7)
    keep &= ~((width < 4.5) & (top > 2.2 * width))                 # a power pole, a street lamp, a crossing of wires
    keep &= ~((mean > .86 * top) & (top < 6))                      # as flat as a lorry's or a shed's top
    # a strip of wall left outside its outline; anything over 35 m is a tower's, not a tree's
    beside = nd.maximum_filter(blocked, 5)[where[:, 0], where[:, 1]]
    keep &= ~(beside & ((width < 6) | (mean > .86 * top))) & (top < 35)
    rows, cols, top, width = where[keep, 0], where[keep, 1], top[keep], np.minimum(width[keep], CROWN)
    # a clump grown into one crown: more trees where the canopy lies outside the crowns found
    yy, xx = np.mgrid[:high.shape[0], :high.shape[1]]
    left = (smooth > 5) & ~nd.binary_dilation(blocked, np.ones((7, 7), bool))
    for a, b, d in zip(rows, cols, width, strict=True):
        k = int(d / 2) + 2
        view = np.s_[max(0, a - k):a + k + 1, max(0, b - k):b + k + 1]
        left[view] &= (yy[view] - a) ** 2 + (xx[view] - b) ** 2 > (d / 2) ** 2
    room = nd.distance_transform_edt(left)
    more, count = nd.label((room >= 2.5) & (room >= nd.maximum_filter(room, 9)), np.ones((3, 3), int))
    if count:
        at = np.array(nd.maximum_position(room, more, np.arange(1, count + 1)), int).reshape(-1, 2)
        rows, cols = np.r_[rows, at[:, 0]], np.r_[cols, at[:, 1]]
        top, width = np.r_[top, smooth[at[:, 0], at[:, 1]]], np.r_[width, np.minimum(CROWN, 2 * room[at[:, 0], at[:, 1]] + 2)]
    # The mosaic's surface is smoothed: a spruce's cone and a maple's dome look alike in it. Tall
    # for its width is a guess at a conifer, no more.
    return rows, cols, top, width, (top > 1.55 * width) & (top > 7)


def woods(high, blocked, least=WOOD):
    """Mask of closed canopies of at least `least` m2: over 5 m high, gaps under 5 m filled."""
    from scipy import ndimage as nd
    canopy = np.where(blocked | ~np.isfinite(high), 0, high) > 5
    disc = np.hypot(*np.mgrid[-4:5, -4:5]) <= 4.2
    # what survives the opening is wider than a street's row of trees
    closed = nd.binary_closing(canopy, np.ones((5, 5), bool))
    closed = nd.binary_dilation(nd.binary_erosion(closed, disc, iterations=2), disc, iterations=2) & closed
    names, count = nd.label(closed)
    if not count:
        return closed
    area = nd.sum(closed, names, np.arange(count + 1))
    area[0] = 0
    return area[names] >= least


def outlines(mask, w, n):
    """Polygons of a mask's patches in the grid's metres, simplified; the pixel (0, 0) is at (w, n)."""
    import shapely
    boxes = []
    for r in range(mask.shape[0]):                       # each row's runs as rectangles, then their union
        edge = np.flatnonzero(np.diff(np.r_[0, mask[r].astype(np.int8), 0]))
        boxes += [shapely.box(w + a, n - r - 1, w + b, n - r) for a, b in zip(edge[::2], edge[1::2], strict=True)]
    if not boxes:
        return []
    merged = shapely.unary_union(boxes).simplify(.75).buffer(-1, quad_segs=2).simplify(.5).buffer(2, quad_segs=2).buffer(-1, quad_segs=2).simplify(2.0)
    return [g for g in getattr(merged, 'geoms', [merged]) if g.area > 0]


# --- the source tiles -----------------------------------------------------------------------------

ROADS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'living_street', 'service',
         'motorway_link', 'trunk_link', 'primary_link', 'secondary_link', 'tertiary_link'}


def road_widths(files):
    """{way id: metres} of the asphalt as the index will lay it (fast_sources): with the lanes carried
    over from its neighbours and the width read off its sidewalks, which no single way's tags tell."""
    import fast_sources
    roads, walks, seen = {}, [], set()
    for file, sha in files:
        part, _feet, _decks, (ids, counts, lon, lat) = fast_sources.read_ways(file, sha)
        for way, road in part.items():
            roads.setdefault(way, road)
        end = 0
        for way, count in zip(ids.tolist(), counts.tolist(), strict=True):
            end += count
            if way not in seen:
                seen.add(way)
                walks.append((lon[end - count:end], lat[end - count:end]))
    fast_sources.infer_lanes(roads)
    fast_sources.infer_widths(roads, walks)
    return {way: fast_sources.road_width(tags) for way, (tags, _nodes) in roads.items()}


def _read(path, to):
    """(buildings {('w'|'r', id): (tags, polygon)}, woods and waters [polygon], mapped trees [(x, y)],
    roads {id: (its line, whether it is a bridge)}, the waters alone [polygon]) in EPSG:3979."""
    from osmium_compat import osmium
    import shapely
    found, cover, trees, roads, waters = {}, [], [], {}, []

    def polygon(area):
        rings = []
        for outer in area.outer_rings():
            shell = [(p.lon, p.lat) for p in outer]
            holes = [[(p.lon, p.lat) for p in inner] for inner in area.inner_rings(outer)]
            rings.append(shapely.Polygon(*(lambda s, h: (s, h))(np.c_[to.transform(*np.array(shell).T)],
                                                                 [np.c_[to.transform(*np.array(q).T)] for q in holes])))
        return rings

    class Reader(osmium.SimpleHandler):
        def node(self, o):
            if o.tags.get('natural') == 'tree':
                trees.append(to.transform(o.location.lon, o.location.lat))

        def way(self, o):
            if o.tags.get('tunnel', 'no') != 'no':
                return
            bridge = o.tags.get('bridge', 'no') != 'no'
            if o.tags.get('highway') not in ROADS and not (bridge and ('highway' in o.tags or 'railway' in o.tags)):
                return
            line = [(n.location.lon, n.location.lat) for n in o.nodes if n.location.valid()]
            if len(line) > 1:
                roads[o.id] = shapely.LineString(np.c_[to.transform(*np.array(line).T)]), bridge

        def area(self, a):
            tags = a.tags
            building = 'building' in tags and tags['building'] != 'no'
            wood = tags.get('natural') in ('wood', 'water') or tags.get('landuse') in ('forest', 'reservoir', 'basin') or 'waterway' in tags
            if not (building or wood):
                return
            try:
                parts = [p if p.is_valid else p.buffer(0) for p in polygon(a)]
            except (ValueError, RuntimeError, osmium.InvalidLocationError):
                return
            parts = [p for p in parts if not p.is_empty]
            if building and parts:
                found[('w' if a.from_way() else 'r', a.orig_id())] = (dict(tags), max(parts, key=lambda p: p.area))
            elif wood:
                cover.extend(parts)
                if tags.get('natural') == 'water' or tags.get('landuse') == 'reservoir' or 'waterway' in tags:
                    waters.extend(parts)

    Reader().apply_file(str(path), locations=True)
    return found, cover, trees, roads, waters


def _houses(mosaic, group):
    """[(key, tags to add)] of the buildings of one sheet."""
    found = ((key, height_tags(tags, measure(polygon, mosaic), polygon.area < 260)) for key, tags, polygon in group)
    return [(key, add) for key, add in found if add]


def _canopy(mosaic, box, solids, cover, mapped):
    """(woods, trees [(x, y, height, crown, conifer)]) of one sheet; box carries RIM metres more on every side."""
    import shapely
    high = mosaic.window('dsm', *box) - mosaic.window('dtm', *box)
    if not np.isfinite(high).any():
        return [], []
    blocked, inside = rasterise(solids, box), rasterise(cover, box)
    grove = woods(high, blocked | inside)
    core = np.zeros(grove.shape, bool)
    core[RIM:-RIM, RIM:-RIM] = True
    # a wood is its edge from the road, and the generator's lattice stands thin there: the measured
    # trees make the edge, the lattice only what lies deeper
    from scipy.ndimage import distance_transform_edt
    deep = distance_transform_edt(np.pad(inside | grove, 1, constant_values=True))[1:-1, 1:-1] > SKIRT
    known, stand = shapely.STRtree(mapped), []
    for r, c, h, d, cone in zip(*crowns(high, blocked), strict=True):
        x, y = box[0] + c + .5, box[3] - r - .5
        if core[r, c] and not deep[r, c] and not (mapped and len(
                known.query(shapely.Point(x, y), predicate='dwithin', distance=max(2.5, d / 2)))):
            stand.append((x, y, float(h), float(d), bool(cone)))
    return [ring for ring in outlines(grove & core, box[0], box[3]) if ring.area >= 400], stand


def _job(cache, work, args):
    global _MOSAIC
    if _MOSAIC is None:
        _MOSAIC = Mosaic(cache, fetch=False, keep=12)
    return work.__name__, work(_MOSAIC, *args)


def _run(tasks, mosaic, jobs, emit=print):
    """The tasks' (name, result) in order; in worker processes when jobs allow and the mosaic is one on disk."""
    if jobs <= 1 or type(mosaic) is not Mosaic or len(tasks) < 4:
        for work, args in tasks:
            yield work.__name__, work(mosaic, *args)
        return
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(jobs) as pool:
        for future in [pool.submit(_job, mosaic.cache, work, args) for work, args in tasks]:
            yield future.result()


def plan(tiles, mosaic, emit=print, trees=True, jobs=1):
    """(tag updates {(kind, id): tags}, new trees [(lon, lat, tags)], new woods [[(lon, lat), ...]], counts)."""
    import shapely
    from pyproj import Transformer
    to = Transformer.from_crs(4326, 3979, always_xy=True)
    back = Transformer.from_crs(3979, 4326, always_xy=True)
    index = json.loads((Path(tiles) / 'index.json').read_text(encoding='utf-8'))
    buildings, cover, mapped, roads, files = {}, [], [], {}, []
    wanted = getattr(mosaic, 'wanted', None)
    for tile in index['tiles'].values():
        if wanted is not None and wanted.isdisjoint(under(tile['coverage'])):
            continue
        a, b, c, d, _ = _read(Path(tiles) / tile['file'], to)
        files.append((Path(tiles) / tile['file'], tile['sha256']))
        roads.update(d)
        buildings.update(a)
        cover += b
        mapped += c
    widths = road_widths(files) if trees and roads else {}
    # no trunk on the asphalt, nor VERGE past it; a foot or railway bridge is taken as 4 m
    roads = {way: (line.buffer(widths.get(way, 4.) / 2 + VERGE), bridge) for way, (line, bridge) in roads.items()}
    updates, shapes, stand, groves = {}, {}, [], []
    # a sheet of buildings, then a sheet of trees, each a job of its own
    groups = {}
    for key, (tags, polygon) in buildings.items():
        if polygon.geom_type == 'Polygon':
            w, s, e, n = (int(v // SHEET) for v in polygon.bounds)
            if wanted is None or not wanted.isdisjoint(((w, s), (w, n), (e, s), (e, n))):
                groups.setdefault((w, s), []).append((key, tags, polygon))
    tasks = [(_houses, (group,)) for _, group in sorted(groups.items())]
    if trees:
        # a bridge's deck stands over the ground as a crown does: 2 m past it, for its parapets
        solids = [p.buffer(WALL) for _, p in buildings.values()] + [p.buffer(2) for p, bridge in roads.values() if bridge]
        solid, woodland = shapely.STRtree(solids), shapely.STRtree(cover)
        points = [shapely.Point(p) for p in mapped]
        known = shapely.STRtree(points)
        for i, j in sorted(wanted) if wanted is not None else under(index['package_box']):
            box = (i * SHEET - RIM, j * SHEET - RIM, (i + 1) * SHEET + RIM, (j + 1) * SHEET + RIM)
            near = shapely.box(*box)
            tasks.append((_canopy, (box, [solids[k] for k in solid.query(near)], [cover[k] for k in woodland.query(near)],
                                    [points[k] for k in known.query(near)])))
    for n, (kind, found) in enumerate(_run(tasks, mosaic, jobs, emit)):
        if kind == '_houses':
            for key, add in found:
                updates[key] = add
                shapes[add.get('roof:shape')] = shapes.get(add.get('roof:shape'), 0) + 1
        else:
            groves += found[0]
            stand += found[1]
        if n % 25 == 24:
            emit(f'Canadian LiDAR: {n + 1}/{len(tasks)} sheets measured')
    counts = {'buildings': sum(map(len, groups.values())), 'measured': len(updates), 'roofs': shapes}
    out, (w, s, e, n) = [], index['package_box']
    asphalt = shapely.STRtree([p for p, _ in roads.values()])
    for x, y, h, d, cone in stand:
        if len(asphalt.query(shapely.Point(x, y), predicate='within')):
            continue
        lon, lat = back.transform(x, y)
        if not (w <= lon <= e and s <= lat <= n):
            continue
        leaf = 'needleleaved' if cone else 'broadleaved'
        # one kind to a street's stretch rather than to a tree: planted rows are of a kind
        pick = int(hashlib.sha256(f'{x // 60:.0f} {y // 60:.0f} {int(x * 7 + y * 13) % 3 == 0} {leaf}'.encode()).hexdigest()[:6], 16)
        out.append((lon, lat, {'natural': 'tree', 'height': f'{h:.1f}', 'diameter_crown': f'{d:.1f}', 'leaf_type': leaf,
                               'genus': GENUS[leaf][pick % len(GENUS[leaf])], 'source': 'NRCan HRDEM'}))
    rings = []
    for g in groves:
        lon, lat = back.transform(*np.array(g.exterior.coords).T)
        rings.append(list(zip(lon.tolist(), lat.tolist(), strict=True)))
    counts.update(trees=len(out), needle=sum(t['leaf_type'] == 'needleleaved' for _, _, t in out), woods=len(rings))
    return updates, out, rings, counts


def rasterise(polygons, box):
    """Mask of the polygons on the metre grid of box (w, s, e, n), the north row first."""
    from PIL import Image, ImageDraw
    w, s, e, n = box
    image = Image.new('1', (e - w, n - s))
    draw = ImageDraw.Draw(image)
    for polygon in polygons:
        for part in getattr(polygon, 'geoms', [polygon]):
            if part.is_empty or part.geom_type != 'Polygon':
                continue
            draw.polygon([(x - w, n - y) for x, y in part.exterior.coords], fill=1)
            for hole in part.interiors:
                draw.polygon([(x - w, n - y) for x, y in hole.coords], fill=0)
    return np.array(image, bool)


def _write_tile(src, dst, updates, trees, rings):
    """src copied to dst with the updates, and the trees and the rings after its own nodes and ways.
    rings: [(id, [(node id, lon, lat), ...], tags), ...], a wood where no tags are given."""
    from osmium_compat import osmium
    from osmium.osm import mutable
    counts = {'nodes': 0, 'ways': 0, 'relations': 0}
    part = Path(str(dst) + '.part')
    if part.exists():
        part.unlink()
    writer = osmium.SimpleWriter(osmium.io.File(str(part), 'pbf'))
    phase = ['n']

    def flush(to):
        if phase[0] == 'n' and to in ('w', 'r'):
            points = [(i, lon, lat, tags) for i, lon, lat, tags in trees]
            points += [(i, lon, lat, None) for _, nodes, *_ in rings for i, lon, lat in nodes]
            for i, lon, lat, tags in sorted(points, key=lambda p: p[0]):
                writer.add_node(mutable.Node(id=i, location=(lon, lat), version=1, tags=tags or {}))
                counts['nodes'] += 1
            phase[0] = 'w'
        if phase[0] == 'w' and to == 'r':
            for i, nodes, *tags in rings:
                refs = [p[0] for p in nodes]
                writer.add_way(mutable.Way(id=i, nodes=refs + refs[:1], version=1,
                                            tags=tags[0] if tags else {'natural': 'wood', 'source': 'NRCan HRDEM'}))
                counts['ways'] += 1
            phase[0] = 'r'

    try:
        for obj in osmium.FileProcessor(str(src)):
            kind = obj.type_str()
            flush(kind)
            add = updates.get((kind, obj.id))
            if add:
                obj = obj.replace(tags={**dict(obj.tags), **add})
            {'n': writer.add_node, 'w': writer.add_way, 'r': writer.add_relation}[kind](obj)
            counts[{'n': 'nodes', 'w': 'ways', 'r': 'relations'}[kind]] += 1
        flush('r')
    finally:
        writer.close()
    part.replace(dst)
    return counts


def enrich(tiles, cache, mosaic=None, emit=print, trees=True, jobs=1, rings=None):
    """The source tiles directory with the measured heights, roofs and trees joined on, built once next
    to tiles. rings: only the ground inside them is read (Mosaic)."""
    tiles = Path(tiles)
    index = json.loads((tiles / 'index.json').read_text(encoding='utf-8'))
    require()
    mosaic = mosaic or Mosaic(cache, index['package_box'], rings=rings)
    empty = []
    if type(mosaic) is Mosaic:
        mosaic.fill(emit=emit)
        empty = mosaic.empty()
    # what the mosaic lacks today is part of the name: once it is scanned, the tiles are made again
    digest = hashlib.sha256((VERSION + str(trees) + (json.dumps([rings, REACH]) if rings else '') + (json.dumps(empty) if empty else '') + json.dumps(index['tiles'], sort_keys=True)).encode()).hexdigest()[:8]
    out = tiles.with_name(f'{tiles.name}-lidar-{digest}')
    if (out / 'index.json').is_file():
        emit(f'Canadian LiDAR: reusing {out.name}')
        return out
    updates, stand, rings, counts = plan(tiles, mosaic, emit, trees, jobs)
    emit('Canadian LiDAR: {measured} of {buildings} buildings measured, {trees} trees, {woods} woods'.format(
        **{'trees': 0, 'woods': 0, **counts}))
    ident, numbered, woods_ = SYNTHETIC, [], []
    for lon, lat, tags in stand:
        ident += 1
        numbered.append((ident, lon, lat, tags))
    for ring in rings:
        nodes = []
        for lon, lat in ring[:-1]:
            ident += 1
            nodes.append((ident, lon, lat))
        ident += 1
        woods_.append((ident, nodes))
    work = out.with_name(out.name + '.part')
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    for tile in index['tiles'].values():
        w, s, e, n = tile['coverage']

        def on(lon, lat, w=w, s=s, e=e, n=n):
            return w <= lon <= e and s <= lat <= n
        dst = work / tile['file']
        tile.update(_write_tile(tiles / tile['file'], dst, updates, [t for t in numbered if on(t[1], t[2])],
                                [r for r in woods_ if any(on(p[1], p[2]) for p in r[1])]),
                    bytes=dst.stat().st_size, sha256=hashlib.sha256(dst.read_bytes()).hexdigest())
    index['lidar'] = {'version': VERSION, **counts, 'attribution': f"{CREDIT['source']}, {CREDIT['data']} ({CREDIT['license']})"}
    (work / 'index.json').write_text(json.dumps(index, indent=1), encoding='utf-8')
    if out.exists():
        shutil.rmtree(out)
    import sysmem
    sysmem.replace_dir(work, out)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('tiles', type=Path, help='source tiles directory (osm_tiles index.json)')
    parser.add_argument('--cache', type=Path, required=True, help='the elevation cache (terrain/12)')
    parser.add_argument('--no-trees', action='store_true')
    parser.add_argument('--no-ground', action='store_true')
    parser.add_argument('--jobs', type=int, default=max(1, min(6, (os.cpu_count() or 2) // 2)))
    a = parser.parse_args()
    started = time.time()
    if not a.no_ground:
        import fast_dem
        index = json.loads((a.tiles / 'index.json').read_text(encoding='utf-8'))
        refine(fast_dem.audit(index, a.cache), a.cache, Mosaic(a.cache, index['package_box']))
    print(enrich(a.tiles, a.cache, trees=not a.no_trees, jobs=a.jobs), f'{time.time() - started:.0f} s')


if __name__ == '__main__':
    main()
