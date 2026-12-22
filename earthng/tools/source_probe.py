"""Ten 100 x 100 m plots: what the current generator builds there, and what every open data provider gives.

    python earthng/tools/source_probe.py plots
    python earthng/tools/source_probe.py baseline [--only kyiv,berlin]       # spot pack + generator.lua model page
    python earthng/tools/source_probe.py probe [--only ...] [--provider ...] [--timeout 60] [--workers 8]
    python earthng/tools/source_probe.py report                              # out/probe/report.md

The question (11.12.2026): one set of sources for every drivable point of the planet. Before a provider
goes into the pack build it has to answer here: does it give data for a 100 m square anywhere, how
fast, and what does it add over OpenStreetMap and Terrarium (what the generator reads today).

`PROVIDERS` is the dictionary: field, coverage, licence, access and a fetch for a plot. A fetch reads
only the plot's window (COG range reads through GDAL, PMTiles ranges, small API calls). Each answer
goes to out/probe/<plot>/<provider>.json and one line of out/probe/runs.jsonl (status, seconds,
bytes of the HTTP calls; GDAL range reads give no byte count). A provider that does not
answer within --timeout is written as `timeout` and the run goes on: a slow source is the finding.
Providers that need an account, Earth Engine or a bulk download are in the dictionary with their
reason and are not fetched.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import gzip
import io
import json
import math
import os
import re
from pathlib import Path
import struct
import sys
import threading
import time
import traceback

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
OUT = ROOT / 'out' / 'probe'
sys.path.insert(0, str(HERE))

os.environ.setdefault('GDAL_DISABLE_READDIR_ON_OPEN', 'EMPTY_DIR')
os.environ.setdefault('CPL_VSIL_CURL_ALLOWED_EXTENSIONS', '.tif,.tiff,.vrt,.TIF')
os.environ.setdefault('GDAL_HTTP_TIMEOUT', '45')
os.environ.setdefault('GDAL_HTTP_MAX_RETRY', '2')
os.environ.setdefault('GDAL_HTTP_RETRY_DELAY', '1')
os.environ.setdefault('VSI_CACHE', 'TRUE')
os.environ.setdefault('GDAL_HTTP_MULTIRANGE', 'YES')

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads

UA = 'EarthNG-source-probe/1.0 (open data survey; https://earthng.com)'
HALF = 50.0                         # m: half side of a plot

# id, title, lat, lon, PBF for the baseline spot pack, Geofabrik id of the look, region tags
PLOTS = [
    dict(id='kyiv', title='Kyiv, Maidan', lat=50.45010, lon=30.52360,
         pbf='data/pbf/spot-KyivCentre.osm.pbf', look='ukraine', tags=['ua', 'europe']),
    dict(id='ua-village', title='Opishnia, Poltava oblast', lat=49.95600, lon=34.61100,
         pbf='data/pbf/ukraine.osm.pbf', look='ukraine', tags=['ua', 'europe']),
    dict(id='ee-rural', title='Ardu, Tallinn-Tartu road', lat=59.16000, lon=25.38000,
         pbf='data/pbf/estonia.osm.pbf', look='estonia', tags=['ee', 'europe', 'eu']),
    dict(id='berlin', title='Berlin, Kollwitzplatz', lat=52.53650, lon=13.41750,
         pbf='data/pbf/spot-Berlin.osm.pbf', look='berlin', tags=['de', 'europe', 'eu']),
    dict(id='barcelona', title='Barcelona, Eixample', lat=41.39350, lon=2.16200,
         pbf='data/pbf/spot-Barcelona.osm.pbf', look='cataluna', tags=['es', 'europe', 'eu']),
    dict(id='brooklyn', title='Brooklyn, Park Slope', lat=40.67200, lon=-73.97800,
         pbf='data/pbf/spot-NewYork.osm.pbf', look='us/new-york', tags=['us', 'america']),
    dict(id='arizona', title='Cave Creek desert, Arizona', lat=33.83300, lon=-111.95100,
         pbf='data/pbf/us-arizona.osm.pbf', look='us/arizona', tags=['us', 'america']),
    dict(id='juba', title='Juba, South Sudan', lat=4.85900, lon=31.57100,
         pbf='data/pbf/south-sudan.osm.pbf', look='south-sudan', tags=['ss', 'africa']),
    dict(id='tokyo', title='Tokyo, Shimokitazawa', lat=35.66100, lon=139.66800,
         pbf='data/pbf/spot-Tokyo.osm.pbf', look='kanto', tags=['jp', 'asia']),
    dict(id='nepal', title='Nagarkot, Nepal', lat=27.71700, lon=85.52000,
         pbf='data/pbf/spot-nepal-latest.osm.pbf', look='nepal', tags=['np', 'asia']),
]


def plot_box(p, half=HALF):
    """(west, south, east, north) of a square of 2*half metres round the plot."""
    dlat = half / 111320.0
    dlon = half / (111320.0 * math.cos(math.radians(p['lat'])))
    return (p['lon'] - dlon, p['lat'] - dlat, p['lon'] + dlon, p['lat'] + dlat)


# ---------------------------------------------------------------- HTTP with a byte count

_local = threading.local()


class Meter:
    """Bytes a provider's fetch took through http(); set per worker thread."""
    def __init__(self):
        self.bytes = 0
        self.calls = 0


class Response:
    def __init__(self, status, content, url):
        self.status_code, self.content, self.url = status, content, url

    @property
    def text(self):
        return self.content.decode('utf-8', 'replace')

    def json(self):
        return json.loads(self.content)


def http(url, timeout=40, headers=None, params=None, method='GET', data=None, ok=(200, 206)):
    """One request through urllib with the builder's TLS context (tls.py); bytes counted per provider."""
    import urllib.error
    import urllib.parse
    import urllib.request
    import tls
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params, doseq=True)
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()
    elif isinstance(data, str):
        data = data.encode()
    req = urllib.request.Request(url, data=data, method=method, headers={'User-Agent': UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=tls.context()) as r:
            resp = Response(r.status, r.read(), url)
    except urllib.error.HTTPError as e:
        resp = Response(e.code, e.read() or b'', url)
    m = getattr(_local, 'meter', None)
    if m is not None:
        m.bytes += len(resp.content)
        m.calls += 1
    if resp.status_code not in ok:
        raise RuntimeError(f'HTTP {resp.status_code} {url[:120]}: {resp.text[:200]!r}')
    return resp


def http_json(url, **kw):
    return http(url, **kw).json()


# ---------------------------------------------------------------- rasters (COG / VRT / image server)

def _summary(a, nodata=None, categorical=False, scale=1.0):
    a = np.asarray(a, dtype='float64')
    valid = np.isfinite(a)
    if nodata is not None:
        valid &= a != nodata
    v = a[valid] * scale
    out = {'pixels': int(a.size), 'valid': int(valid.sum())}
    if not v.size:
        return out
    if categorical:
        vals, counts = np.unique(v.astype('int64'), return_counts=True)
        order = np.argsort(-counts)
        out['classes'] = {str(int(vals[i])): round(float(counts[i]) / v.size, 3) for i in order[:8]}
    else:
        out.update(min=round(float(v.min()), 2), mean=round(float(v.mean()), 2), max=round(float(v.max()), 2))
    return out


def raster_window(path, box, categorical=False, scale=1.0, band=1, keep=False):
    """Stats of the pixels of `path` under box (lon/lat); at least one pixel, the nearest, for a
    raster coarser than the box. keep: also return the array and the pixel size in metres."""
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds, Window
    with rasterio.open(path) as ds:
        b = transform_bounds('EPSG:4326', ds.crs, *box, densify_pts=5)
        w = from_bounds(*b, transform=ds.transform)
        col0, row0 = math.floor(w.col_off), math.floor(w.row_off)
        col1, row1 = math.ceil(w.col_off + w.width), math.ceil(w.row_off + w.height)
        col1, row1 = max(col1, col0 + 1), max(row1, row0 + 1)
        win = Window(col0, row0, col1 - col0, row1 - row0)
        a = ds.read(band, window=win, boundless=True, fill_value=ds.nodata if ds.nodata is not None else 0)
        res = abs(ds.transform.a)
        if ds.crs and ds.crs.is_geographic:
            res *= 111320.0
        s = _summary(a, ds.nodata, categorical, scale)
        s['pixel_m'] = round(res, 2)
        s['crs'] = str(ds.crs)[:40] if ds.crs else None
        if keep:
            return s, a, res
        return s


def vsicurl(url):
    return '/vsicurl/' + url


# ---------------------------------------------------------------- PMTiles v3 and Mapbox vector tiles

def _varint(buf, pos):
    shift = result = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def _decompress(data, kind):
    if kind in (0, 1):
        return data
    if kind == 2:
        return gzip.decompress(data)
    if kind == 4:
        import zstandard
        return zstandard.ZstdDecompressor().decompress(data, max_output_size=64 << 20)
    raise RuntimeError(f'compression {kind} not supported')


def zxy_to_tileid(z, x, y):
    """PMTiles tile id: tiles of lower zooms first, then a Hilbert curve over the zoom."""
    acc = sum(4 ** i for i in range(z))
    n = 1 << z
    d, s = 0, n // 2
    while s > 0:
        rx = 1 if (x & s) else 0
        ry = 1 if (y & s) else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        s //= 2
    return acc + d


class PMTiles:
    """Range reads of one PMTiles v3 archive over HTTP; header and directories cached."""
    _cache = {}
    _lock = threading.Lock()

    @classmethod
    def open(cls, url):
        with cls._lock:
            got = cls._cache.get(url)
        if got is None:
            got = cls(url)
            with cls._lock:
                cls._cache[url] = got
        return got

    def __init__(self, url):
        self.url = url
        head = self._range(0, 16384)
        if head[:7] != b'PMTiles' or head[7] != 3:
            raise RuntimeError('not a PMTiles v3 archive')
        (self.root_off, self.root_len, self.meta_off, self.meta_len, self.leaf_off, self.leaf_len,
         self.data_off, self.data_len) = struct.unpack_from('<8Q', head, 8)
        self.internal, self.tile_comp, self.tile_type, self.min_zoom, self.max_zoom = \
            head[97], head[98], head[99], head[100], head[101]
        self.root = self._dir(head[self.root_off:self.root_off + self.root_len]
                              if self.root_off + self.root_len <= len(head)
                              else self._range(self.root_off, self.root_len))
        self.leaves = {}

    def _range(self, off, length):
        return http(self.url, headers={'Range': f'bytes={off}-{off + length - 1}'}).content

    def _dir(self, raw):
        buf = _decompress(raw, self.internal)
        n, pos = _varint(buf, 0)
        ids, runs, lens, offs = [], [], [], []
        last = 0
        for _ in range(n):
            v, pos = _varint(buf, pos)
            last += v
            ids.append(last)
        for _ in range(n):
            v, pos = _varint(buf, pos)
            runs.append(v)
        for _ in range(n):
            v, pos = _varint(buf, pos)
            lens.append(v)
        for i in range(n):
            v, pos = _varint(buf, pos)
            offs.append(offs[i - 1] + lens[i - 1] if (v == 0 and i > 0) else v - 1)
        return list(zip(ids, runs, lens, offs))

    def tile(self, z, x, y):
        tid = zxy_to_tileid(z, x, y)
        entries = self.root
        for _ in range(4):
            lo, hi, hit = 0, len(entries) - 1, None
            while lo <= hi:
                mid = (lo + hi) // 2
                if entries[mid][0] <= tid:
                    hit, lo = entries[mid], mid + 1
                else:
                    hi = mid - 1
            if hit is None:
                return None
            eid, run, length, off = hit
            if run == 0:
                key = off
                if key not in self.leaves:
                    self.leaves[key] = self._dir(self._range(self.leaf_off + off, length))
                entries = self.leaves[key]
                continue
            if tid < eid + run:
                return _decompress(self._range(self.data_off + off, length), self.tile_comp)
            return None
        return None


def lonlat_to_tile(lon, lat, z):
    n = 1 << z
    x = (lon + 180.0) / 360.0 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _pb_fields(buf):
    """(field number, wire type, value) of a protobuf message; length-delimited values as bytes."""
    pos, n = 0, len(buf)
    while pos < n:
        key, pos = _varint(buf, pos)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, pos = _varint(buf, pos)
        elif wt == 2:
            ln, pos = _varint(buf, pos)
            v, pos = buf[pos:pos + ln], pos + ln
        elif wt == 5:
            v, pos = buf[pos:pos + 4], pos + 4
        elif wt == 1:
            v, pos = buf[pos:pos + 8], pos + 8
        else:
            raise RuntimeError(f'wire type {wt}')
        yield f, wt, v


def _packed(buf):
    out, pos = [], 0
    while pos < len(buf):
        v, pos = _varint(buf, pos)
        out.append(v)
    return out


def _zz(v):
    return (v >> 1) ^ -(v & 1)


def _value(buf):
    for f, wt, v in _pb_fields(buf):
        if f == 1:
            return v.decode('utf-8', 'replace')
        if f == 2:
            return struct.unpack('<f', v)[0]
        if f == 3:
            return struct.unpack('<d', v)[0]
        if f in (4, 5):
            return v
        if f == 6:
            return _zz(v)
        if f == 7:
            return bool(v)
    return None


def mvt_features(data, box_px=None):
    """{layer: [ (props, type, (x0, y0, x1, y1) in tile units, extent) ]}; with box_px (x0, y0, x1, y1
    as fractions of the tile) only features whose bounding box meets it."""
    layers = {}
    for f, wt, v in _pb_fields(data):
        if f != 3:
            continue
        name, feats, keys, vals, extent = '', [], [], [], 4096
        for lf, lwt, lv in _pb_fields(v):
            if lf == 1:
                name = lv.decode()
            elif lf == 2:
                feats.append(lv)
            elif lf == 3:
                keys.append(lv.decode())
            elif lf == 4:
                vals.append(_value(lv))
            elif lf == 5:
                extent = lv
        out = []
        for fb in feats:
            tags, gtype, geom = [], 0, []
            for ff, fwt, fv in _pb_fields(fb):
                if ff == 2:
                    tags = _packed(fv)
                elif ff == 3:
                    gtype = fv
                elif ff == 4:
                    geom = _packed(fv)
            xs, ys, x, y, i = [], [], 0, 0, 0
            while i < len(geom):
                cmd, count = geom[i] & 7, geom[i] >> 3
                i += 1
                if cmd in (1, 2):
                    for _ in range(count):
                        x += _zz(geom[i])
                        y += _zz(geom[i + 1])
                        i += 2
                        xs.append(x)
                        ys.append(y)
            if not xs:
                continue
            bb = (min(xs) / extent, min(ys) / extent, max(xs) / extent, max(ys) / extent)
            if box_px and (bb[2] < box_px[0] or bb[0] > box_px[2] or bb[3] < box_px[1] or bb[1] > box_px[3]):
                continue
            props = {keys[tags[k]]: vals[tags[k + 1]] for k in range(0, len(tags) - 1, 2)}
            out.append((props, gtype, bb))
        layers[name] = out
    return layers


def pmtiles_features(url, p, zoom=None, half=HALF):
    """Features of a vector PMTiles archive under the plot, from the tile at `zoom` (default: the
    archive's max zoom), and the zoom used."""
    pm = PMTiles.open(url)
    z = min(zoom or pm.max_zoom, pm.max_zoom)
    w, s, e, n = plot_box(p, half)
    x0, y1 = lonlat_to_tile(w, s, z)
    x1, y0 = lonlat_to_tile(e, n, z)
    found = {}
    for tx in range(int(x0), int(x1) + 1):
        for ty in range(int(y0), int(y1) + 1):
            data = pm.tile(z, tx, ty)
            if not data:
                continue
            box = (x0 - tx, y0 - ty, x1 - tx, y1 - ty)
            for layer, feats in mvt_features(data, box).items():
                found.setdefault(layer, []).extend(feats)
    return found, z


def fill(feats, key):
    """Share of features with a non-empty property."""
    if not feats:
        return 0.0
    return round(sum(1 for f in feats if f[0].get(key) not in (None, '', 0)) / len(feats), 2)


def top(feats, key, n=6):
    counts = {}
    for f in feats:
        v = f[0].get(key)
        if v not in (None, ''):
            counts[str(v)[:40]] = counts.get(str(v)[:40], 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:n])


# ---------------------------------------------------------------- the dictionary of providers

class Skip(Exception):
    """A provider that has nothing for this plot (out of coverage): not a failure."""


PROVIDERS = []


def provider(pid, field, coverage, licence, access='open', note='', regions=None):
    """Register a fetch(p) -> summary dict. regions: plot tags the provider covers (None: global)."""
    def wrap(fn):
        PROVIDERS.append(dict(id=pid, field=field, coverage=coverage, licence=licence, access=access,
                              note=note, regions=regions, fetch=fn))
        return fn
    return wrap


def listed(pid, field, coverage, licence, access, note):
    """In the dictionary, not fetched: needs an account, Earth Engine or a bulk download."""
    PROVIDERS.append(dict(id=pid, field=field, coverage=coverage, licence=licence, access=access,
                          note=note, regions=None, fetch=None))


# ---- what the generator reads today

def _overpass(endpoint):
    def fetch(p):
        w, s, e, n = plot_box(p)
        bb = f'{s},{w},{n},{e}'
        q = (f'[out:json][timeout:50];('
             f'way["building"]({bb});relation["building"]({bb});way["highway"]({bb});'
             f'node["natural"="tree"]({bb});way["natural"]({bb});way["landuse"]({bb});way["leisure"]({bb});'
             f'node["shop"]({bb});node["amenity"]({bb});way["amenity"]({bb});'
             f');out tags;')
        r = http(endpoint, method='POST', data={'data': q}, timeout=60)
        if not r.text.lstrip().startswith('{'):
            import re
            msg = re.sub(r'<[^>]+>', ' ', r.text)
            msg = ' '.join(m for m in msg.split() if m)
            raise RuntimeError('not JSON: ' + (msg[msg.find('Error'):] if 'Error' in msg else msg)[:200])
        d = r.json()
        els = d.get('elements', [])
        b = [x['tags'] for x in els if 'building' in x.get('tags', {})]
        hw = [x['tags'] for x in els if 'highway' in x.get('tags', {}) and x['type'] == 'way']
        share = lambda items, *keys: round(sum(1 for t in items if any(k in t for k in keys)) / len(items), 2) if items else 0.0  # noqa: E731
        return {
            'elements': len(els),
            'buildings': len(b), 'building_height_or_levels': share(b, 'height', 'building:levels'),
            'building_roof_shape': share(b, 'roof:shape'), 'building_material': share(b, 'building:material'),
            'building_start_date': share(b, 'start_date'),
            'roads': len(hw), 'road_surface': share(hw, 'surface'), 'road_lanes': share(hw, 'lanes'),
            'road_width': share(hw, 'width'), 'road_maxspeed': share(hw, 'maxspeed'),
            'trees': sum(1 for x in els if x.get('tags', {}).get('natural') == 'tree'),
            'places': sum(1 for x in els if x['type'] == 'node' and ('shop' in x['tags'] or 'amenity' in x['tags'])),
            'landuse': sorted({x['tags'].get('landuse') or x['tags'].get('natural') or x['tags'].get('leisure')
                               for x in els if any(k in x.get('tags', {}) for k in ('landuse', 'natural', 'leisure'))
                               and not x['tags'].get('natural') == 'tree'} - {None})[:8],
        }
    return fetch


for _pid, _url in (('osm_overpass_de', 'https://overpass-api.de/api/interpreter'),
                   ('osm_overpass_kumi', 'https://overpass.kumi.systems/api/interpreter'),
                   ('osm_overpass_coffee', 'https://overpass.private.coffee/api/interpreter'),
                   ('osm_overpass_fr', 'https://overpass.openstreetmap.fr/api/interpreter')):
    provider(_pid, 'osm', 'global', 'ODbL', note=f'what the generator reads today; {_url}')(_overpass(_url))


@provider('terrarium_z12', 'ground', 'global', 'mixed open (SRTM, national)', note='the generator\'s heights today: AWS terrain tiles, z12 (~20-38 m)')
def _terrarium(p, z=12):
    from PIL import Image
    x, y = lonlat_to_tile(p['lon'], p['lat'], z)
    png = http(f'https://elevation-tiles-prod.s3.us-east-1.amazonaws.com/terrarium/{z}/{int(x)}/{int(y)}.png').content
    a = np.asarray(Image.open(io.BytesIO(png)).convert('RGB'), dtype='float64')
    h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    w, s, e, n = plot_box(p)
    xa, ya = lonlat_to_tile(w, n, z)
    xb, yb = lonlat_to_tile(e, s, z)
    size = h.shape[0]
    c0, r0 = int((xa - int(x)) * size), int((ya - int(y)) * size)
    c1, r1 = max(c0 + 1, int(math.ceil((xb - int(x)) * size))), max(r0 + 1, int(math.ceil((yb - int(y)) * size)))
    out = _summary(h[max(r0, 0):r1, max(c0, 0):c1])
    out['pixel_m'] = round(40075016.7 * math.cos(math.radians(p['lat'])) / (size << z), 1)
    return out


# ---- ground and surface heights

@provider('mapterhorn', 'ground', 'global 30 m + national LiDAR (EU, CH) at z13-17', 'per source (CC BY mostly)',
          note='download.mapterhorn.com PMTiles, Terrarium WebP 512')
def _mapterhorn(p):
    from PIL import Image
    x6, y6 = lonlat_to_tile(p['lon'], p['lat'], 6)
    pm, source = None, 'planet'
    try:
        pm = PMTiles.open(f'https://download.mapterhorn.com/6-{int(x6)}-{int(y6)}.pmtiles')
        source = f'6-{int(x6)}-{int(y6)}'
    except RuntimeError:
        pm = PMTiles.open('https://download.mapterhorn.com/planet.pmtiles')
    for z in range(pm.max_zoom, max(pm.min_zoom, 12) - 1, -1):
        x, y = lonlat_to_tile(p['lon'], p['lat'], z)
        data = pm.tile(z, int(x), int(y))
        if not data:
            continue
        a = np.asarray(Image.open(io.BytesIO(data)).convert('RGB'), dtype='float64')
        h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
        size = h.shape[0]
        w, s, e, n = plot_box(p)
        xa, ya = lonlat_to_tile(w, n, z)
        xb, yb = lonlat_to_tile(e, s, z)
        c0, r0 = int((xa - int(x)) * size), int((ya - int(y)) * size)
        c1, r1 = max(c0 + 1, int(math.ceil((xb - int(x)) * size))), max(r0 + 1, int(math.ceil((yb - int(y)) * size)))
        out = _summary(h[max(r0, 0):min(r1, size), max(c0, 0):min(c1, size)])
        out.update(zoom=z, archive=source, archive_max_zoom=pm.max_zoom,
                   pixel_m=round(40075016.7 * math.cos(math.radians(p['lat'])) / (size << z), 2))
        return out
    raise Skip('no tile')


@provider('gedtm30', 'ground', 'global, bare earth', 'CC BY 4.0', note='OpenGeoHub v1.2 COG')
def _gedtm30(p):
    return raster_window(vsicurl('https://s3.opengeohub.org/global/dtm/v1.2/'
                                 'gedtm_rf_m_30m_s_20060101_20151231_go_epsg.4326.3855_v1.2.tif'),
                         plot_box(p))


@provider('copernicus_glo30', 'surface', 'global, surface (DSM)', 'Copernicus DEM licence, free worldwide',
          note='AWS copernicus-dem-30m COG; minus a bare-earth model = height of trees and roofs')
def _glo30(p):
    lat, lon = math.floor(p['lat']), math.floor(p['lon'])
    ns, ew = ('N' if lat >= 0 else 'S'), ('E' if lon >= 0 else 'W')
    name = f'Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM'
    return raster_window(vsicurl(f'https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif'), plot_box(p))


@provider('usgs_3dep', 'ground', 'USA, bare earth 1-10 m', 'public domain', regions=['us'],
          note='The National Map 3DEPElevation ImageServer exportImage')
def _3dep(p):
    import rasterio
    w, s, e, n = plot_box(p)
    r = http('https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage',
             params={'bbox': f'{w},{s},{e},{n}', 'bboxSR': 4326, 'size': '100,100', 'format': 'tiff',
                     'pixelType': 'F32', 'f': 'image', 'interpolation': 'RSP_BilinearInterpolation'}, timeout=60)
    with rasterio.MemoryFile(r.content) as mem, mem.open() as ds:
        a = ds.read(1)
        out = _summary(a, ds.nodata)
    out['pixel_m'] = 1.0
    return out


# ---- cover and land

@provider('esa_worldcover', 'cover', 'global 10 m, 2021', 'CC BY 4.0', note='already in the packs (landcover.py)')
def _worldcover(p):
    lat3, lon3 = math.floor(p['lat'] / 3) * 3, math.floor(p['lon'] / 3) * 3
    tile = f"{'N' if lat3 >= 0 else 'S'}{abs(lat3):02d}{'E' if lon3 >= 0 else 'W'}{abs(lon3):03d}"
    return raster_window(vsicurl(f'https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/'
                                 f'ESA_WorldCover_10m_2021_v200_{tile}_Map.tif'), plot_box(p), categorical=True)


def _pc_item(collection, p, sort_newest=True, query=None):
    w, s, e, n = plot_box(p)
    body = {'collections': [collection], 'intersects': {'type': 'Point', 'coordinates': [p['lon'], p['lat']]},
            'limit': 20}
    if query:
        body['query'] = query
    d = http('https://planetarycomputer.microsoft.com/api/stac/v1/search', method='POST',
             data=json.dumps(body), headers={'Content-Type': 'application/json'}).json()
    feats = d.get('features', [])
    if not feats:
        raise Skip('no item')
    feats.sort(key=lambda f: f['properties'].get('datetime') or f['properties'].get('start_datetime') or '',
               reverse=sort_newest)
    token = http_json(f'https://planetarycomputer.microsoft.com/api/sas/v1/token/{collection}')['token']
    return feats[0], token


@provider('io_lulc_annual', 'cover', 'global 10 m, yearly 2017-2024', 'CC BY 4.0',
          note='Esri / Impact Observatory via Planetary Computer STAC + SAS token')
def _io_lulc(p):
    item, token = _pc_item('io-lulc-annual-v02', p)
    out = raster_window(vsicurl(item['assets']['data']['href'] + '?' + token), plot_box(p), categorical=True)
    out['year'] = (item['properties'].get('start_datetime') or '')[:4]
    return out


@provider('clcplus_backbone', 'cover', 'Europe (EEA38) 10 m, 2021', 'Copernicus (free)', regions=['eu', 'ua'],
          note='EEA discomap ImageServer exportImage')
def _clcplus(p):
    import rasterio
    w, s, e, n = plot_box(p)
    r = http('https://noise.discomap.eea.europa.eu/arcgis/rest/services/CLC_plus/CLMS_CLCplus_RASTER_2021_010m_eu/'
             'ImageServer/exportImage', params={'bbox': f'{w},{s},{e},{n}', 'bboxSR': 4326, 'size': '10,10',
                                                'format': 'tiff', 'f': 'image'}, timeout=60)
    with rasterio.MemoryFile(r.content) as mem, mem.open() as ds:
        return _summary(ds.read(1), ds.nodata, categorical=True)


# ---- trees

def _quadkey(lon, lat, z):
    x, y = lonlat_to_tile(lon, lat, z)
    x, y = int(x), int(y)
    q = ''
    for i in range(z, 0, -1):
        d = 0
        mask = 1 << (i - 1)
        if x & mask:
            d += 1
        if y & mask:
            d += 2
        q += str(d)
    return q


def crowns(h, res, spacing=4.0, least=3.0):
    """Tree tops in a canopy height grid: the grid (whole metres, so flat plateaus) smoothed 3 x 3, then
    a pixel that is the highest within `spacing` metres and stands over `least` metres; one top per
    plateau (the first pixel of equal maxima wins)."""
    pad = np.pad(h, 1, mode='edge')
    sm = sum(pad[i:i + h.shape[0], j:j + h.shape[1]] for i in range(3) for j in range(3)) / 9.0
    r = max(1, int(round(spacing / 2 / res)))
    big = np.pad(sm, r, constant_values=-1)
    k = 2 * r + 1
    win = np.max([big[i:i + h.shape[0], j:j + h.shape[1]] for i in range(k) for j in range(k)], axis=0)
    tops = (sm >= win - 1e-9) & (sm >= least)
    seen, count = set(), 0
    for y, x in zip(*np.nonzero(tops)):
        key = (y // k, x // k)
        if key not in seen:
            seen.add(key)
            count += 1
    return count


@provider('meta_chm_v1', 'canopy', 'global 1 m, 2018-2020', 'CC BY 4.0',
          note='WRI/Meta canopy height, AWS dataforgood-fb-data COG per z9 quadkey')
def _meta_chm(p):
    qk = _quadkey(p['lon'], p['lat'], 9)
    s, a, res = raster_window(vsicurl(f'https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/'
                                      f'alsgedi_global_v6_float/chm/{qk}.tif'), plot_box(p), keep=True)
    h = np.where(np.isfinite(a), a, 0).astype('float64')
    s['canopy_share_2m'] = round(float((h >= 2).mean()), 3)
    if (h >= 2).any():
        s['mean_tree_height'] = round(float(h[h >= 2].mean()), 1)
    s['crowns'] = crowns(h, res)
    s['quadkey'] = qk
    return s


# ---- buildings and built-up

OVERTURE = 'https://overturemaps-extras-us-west-2.s3.amazonaws.com/tiles/2026-11-18.0'


@provider('overture_buildings', 'buildings', 'global (OSM + Microsoft + Google + Esri)', 'ODbL',
          note='Overture 2026-11-18.0 buildings.pmtiles')
def _ov_buildings(p):
    found, z = pmtiles_features(f'{OVERTURE}/buildings.pmtiles', p)
    b = [f for f in found.get('building', []) if f[1] == 3]
    parts = found.get('building_part', [])
    heights = [float(f[0]['height']) for f in b if isinstance(f[0].get('height'), (int, float))]
    return {'zoom': z, 'buildings': len(b), 'parts': len(parts), 'height': fill(b, 'height'),
            'num_floors': fill(b, 'num_floors'), 'roof_shape': fill(b, 'roof_shape'),
            'facade_material': fill(b, 'facade_material'), 'roof_material': fill(b, 'roof_material'),
            'mean_height': round(sum(heights) / len(heights), 1) if heights else None,
            'geometry_source': top(b, '@geometry_source'), 'height_source': top(b, '@height_source'),
            'class': top(b, 'class'),
            'keys': sorted({k for f in b for k in f[0]})[:30]}


def _ghsl(path, p, **kw):
    return raster_window(vsicurl('https://jrc-ghsl.s3.amazonaws.com/' + path), plot_box(p), **kw)


GHS_C = {0: 'outside settlements', 1: 'open, low veg', 2: 'open, medium veg', 3: 'open, high veg', 4: 'open, water', 5: 'open, road',
         11: 'res <=3 m', 12: 'res 3-6 m', 13: 'res 6-15 m', 14: 'res 15-30 m', 15: 'res >30 m',
         21: 'non-res <=3 m', 22: 'non-res 3-6 m', 23: 'non-res 6-15 m', 24: 'non-res 15-30 m', 25: 'non-res >30 m'}


@provider('ghs_built_c', 'built', 'global 10 m, 2018', 'CC BY 4.0',
          note='JRC GHSL morphological settlement zone: residential / non-residential x height class; AWS jrc-ghsl COG')
def _ghs_c(p):
    s = _ghsl('ghs-built-c-msz/r2023a/54009/10m/2018/GHS_BUILT_C_MSZ_E2018_GLOBE_R2023A_54009_10_V1_0.tif',
              p, categorical=True)
    s['named'] = {GHS_C.get(int(k), k): v for k, v in s.get('classes', {}).items()}
    return s


@provider('ghs_built_h', 'built', 'global 100 m, 2018', 'CC BY 4.0', note='average net building height (m)')
def _ghs_h(p):
    return _ghsl('ghs-built-h-anbh/r2023a/54009/100m/2018/GHS_BUILT_H_ANBH_E2018_GLOBE_R2023A_54009_100_V1_0.tif', p)


GHS_AGE = {0: 'not built', 1: 'before 1975', 2: '1975-80', 3: '1980-85', 4: '1985-90', 5: '1990-95',
           6: '1995-2000', 7: '2000-05', 8: '2005-10', 9: '2010-15', 10: '2015-20'}


@provider('ghs_age', 'built', 'global 100 m, R2025A', 'CC BY 4.0',
          note='epoch when half of the 2020 built-up surface stood (5-year steps)')
def _ghs_age(p):
    s = _ghsl('ghs-age/r2025a/54009/100m/1975052020/GHS_AGE_1975052020_GLOBE_R2025A_54009_100_V1_0.tif',
                 p, categorical=True)
    s['named'] = {GHS_AGE.get(int(k), k): v for k, v in s.get('classes', {}).items()}
    return s


listed('google_open_buildings_25d', 'buildings', 'Global South, 2016-2023, height 4 m', 'CC BY 4.0 or ODbL',
       'gee', 'raster only in Earth Engine')
listed('ms_global_buildings', 'buildings', 'global', 'ODbL', 'bulk', 'already inside Overture buildings')

# ---- fields and crops


@provider('ftw_fields', 'fields', 'global, 2025 field polygons', 'CC BY (per collection)',
          note='Fields of The World 2nd edition fields-2025.pmtiles (40 GB, ranges)')
def _ftw(p):
    found, z = pmtiles_features('https://data.source.coop/ftw/global-data-2e/vector/2025/fields-2025.pmtiles', p)
    feats = [f for fs in found.values() for f in fs]
    return {'zoom': z, 'fields': len(feats), 'layers': sorted(found), 'keys': sorted({k for f in feats for k in f[0]})[:20]}


@provider('usda_cdl', 'fields', 'USA 30 m, yearly', 'public domain', regions=['us'],
          note='CropScape GetCDLValue (point)')
def _cdl(p):
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 5070, always_xy=True).transform(p['lon'], p['lat'])
    r = http('https://nassgeodata.gmu.edu/axis2/services/CDLService/GetCDLValue',
             params={'year': 2024, 'x': round(x, 1), 'y': round(y, 1)}, timeout=60)
    import re
    m = re.search(r'category:\s*"?([^",}]+)', r.text)
    return {'category': m.group(1).strip() if m else r.text[:160]}


listed('worldcereal', 'fields', 'global 10 m crop types', 'open (licence to check)', 'bulk', 'VDM zips / Earth Engine')
listed('esa_cci_pft', 'canopy', 'global 300 m plant functional types', 'to check', 'bulk', 'CEDA netCDF per year')

# ---- life: people, light, places, roads


@provider('hrsl_population', 'people', 'global 30 m', 'CC BY 4.0', note='Meta/CIESIN HRSL, AWS VRT of COGs')
def _hrsl(p):
    s = raster_window(vsicurl('https://dataforgood-fb-data.s3.amazonaws.com/hrsl-cogs/hrsl_general/hrsl_general-latest.vrt'),
                      plot_box(p), keep=True)
    s, a, res = s
    v = np.where(np.isfinite(a) & (a > 0), a, 0)
    s['people_in_plot'] = round(float(v.sum()), 1)
    return s


@provider('ghs_pop', 'people', 'global 100 m, 2025', 'CC BY 4.0', note='JRC GHSL people per 100 m cell')
def _ghs_pop(p):
    return _ghsl('ghs-pop/r2023a/54009/100m/2025/GHS_POP_E2025_GLOBE_R2023A_54009_100_V1_0.tif', p)


@provider('black_marble', 'light', 'global ~500 m, 2016', 'NASA open', note='NASA GIBS WMS VIIRS_Black_Marble')
def _black_marble(p):
    from PIL import Image
    w, s, e, n = plot_box(p, 750)
    r = http('https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi',
             params={'SERVICE': 'WMS', 'REQUEST': 'GetMap', 'VERSION': '1.3.0', 'LAYERS': 'VIIRS_Black_Marble',
                     'CRS': 'EPSG:4326', 'BBOX': f'{s},{w},{n},{e}', 'WIDTH': 6, 'HEIGHT': 6,
                     'FORMAT': 'image/png', 'TIME': '2016-01-01'}, timeout=60)
    a = np.asarray(Image.open(io.BytesIO(r.content)).convert('L'), dtype='float64')
    return {'brightness_0_255': round(float(a[2:4, 2:4].mean()), 1), 'ring_1500m': round(float(a.mean()), 1)}


@provider('overture_places', 'places', 'global (Meta, Microsoft, Foursquare...)', 'CDLA-Permissive-2.0 / Apache-2.0',
          note='Overture places.pmtiles')
def _ov_places(p):
    found, z = pmtiles_features(f'{OVERTURE}/places.pmtiles', p, half=150)
    pl = [f for fs in found.values() for f in fs]
    sure = [f for f in pl if isinstance(f[0].get('confidence'), float) and f[0]['confidence'] >= 0.6]
    return {'zoom': z, 'places_300m': len(pl), 'confident_300m': len(sure), 'categories': top(sure, 'basic_category'),
            'keys': sorted({k for f in pl for k in f[0]})[:20]}


@provider('overture_transportation', 'roads', 'global', 'ODbL', note='Overture transportation.pmtiles')
def _ov_roads(p):
    found, z = pmtiles_features(f'{OVERTURE}/transportation.pmtiles', p)
    seg = [f for f in found.get('segment', []) if f[1] == 2]
    return {'zoom': z, 'segments': len(seg), 'class': top(seg, 'class'),
            'keys': sorted({k for f in seg for k in f[0]})[:30],
            'surface': fill(seg, 'road_surface') or fill(seg, 'surface'),
            'speed_limits': fill(seg, 'speed_limits') or fill(seg, 'max_speed'),
            'width': fill(seg, 'width_rules') or fill(seg, 'width')}


@provider('overture_base', 'cover', 'global (OSM land, land use, water)', 'ODbL', note='Overture base.pmtiles')
def _ov_base(p):
    found, z = pmtiles_features(f'{OVERTURE}/base.pmtiles', p)
    return {'zoom': z, 'layers': {k: len(v) for k, v in found.items()},
            'subtypes': {k: top(v, 'subtype', 4) for k, v in found.items()}}


@provider('wikidata', 'places', 'global', 'CC0', note='SPARQL items within 500 m')
def _wikidata(p):
    q = f'''SELECT ?item ?itemLabel ?typeLabel WHERE {{
      SERVICE wikibase:around {{ ?item wdt:P625 ?loc . bd:serviceParam wikibase:center "Point({p["lon"]} {p["lat"]})"^^geo:wktLiteral .
        bd:serviceParam wikibase:radius "0.5" . }}
      OPTIONAL {{ ?item wdt:P31 ?type }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,uk". }} }} LIMIT 200'''
    d = http_json('https://query.wikidata.org/sparql', params={'query': q, 'format': 'json'}, timeout=60)
    rows = d['results']['bindings']
    items = {r['item']['value'] for r in rows}
    names = list(dict.fromkeys(r['itemLabel']['value'] for r in rows))[:6]
    return {'items_500m': len(items), 'sample': names}


@provider('wikipedia_geosearch', 'places', 'global', 'CC BY-SA', note='en.wikipedia list=geosearch, 500 m')
def _wikipedia(p):
    d = http_json('https://en.wikipedia.org/w/api.php', params={
        'action': 'query', 'list': 'geosearch', 'gscoord': f"{p['lat']}|{p['lon']}", 'gsradius': 500,
        'gslimit': 50, 'format': 'json'})
    g = d['query']['geosearch']
    return {'articles_500m': len(g), 'sample': [x['title'] for x in g[:5]]}


@provider('nominatim_reverse', 'address', 'global (OSM)', 'ODbL', note='nominatim.openstreetmap.org, 1 request/s')
def _nominatim(p):
    d = http_json('https://nominatim.openstreetmap.org/reverse', params={
        'lat': p['lat'], 'lon': p['lon'], 'format': 'jsonv2', 'zoom': 18, 'accept-language': 'en'})
    a = d.get('address', {})
    return {'display': d.get('display_name', '')[:120], 'country_code': a.get('country_code'),
            'road': a.get('road'), 'suburb': a.get('suburb') or a.get('village') or a.get('town')}


@provider('panoramax', 'street_photos', 'global (mostly France)', 'CC BY-SA 4.0 (+ODbL for derived)',
          note='api.panoramax.xyz STAC search, 300 m')
def _panoramax(p):
    w, s, e, n = plot_box(p, 150)
    d = http_json('https://api.panoramax.xyz/api/search', params={'bbox': f'{w},{s},{e},{n}', 'limit': 100})
    return {'pictures_300m': len(d.get('features', []))}


@provider('mapillary', 'street_photos', 'global', 'CC BY-SA 4.0 photos; API terms', access='account',
          note='needs MAPILLARY_TOKEN')
def _mapillary(p):
    token = os.environ.get('MAPILLARY_TOKEN')
    if not token:
        raise Skip('no MAPILLARY_TOKEN')
    w, s, e, n = plot_box(p, 150)
    d = http_json('https://graph.mapillary.com/images', params={
        'access_token': token, 'bbox': f'{w},{s},{e},{n}', 'limit': 500, 'fields': 'id,captured_at'})
    return {'pictures_300m': len(d.get('data', []))}


_SPEEDS = {}


@provider('legal_speeds', 'roads', 'global by country', 'data: OSM wiki CC BY-SA 2.0',
          note='westnordost/osm-legal-default-speeds JSON (one file for the planet)')
def _legal_speeds(p):
    if 'd' not in _SPEEDS:
        _SPEEDS['d'] = http_json('https://raw.githubusercontent.com/westnordost/osm-legal-default-speeds/master/'
                                 'demo/distribution/legal_default_speeds.json')
    d = _SPEEDS['d']
    cc = p['tags'][0].upper()
    rules = d.get('speedLimitsByCountryCode', {}).get(cc)
    if rules is None:
        raise Skip(f'no rules for {cc}')
    return {'country': cc, 'road_types': len(rules), 'sample': [r.get('name') for r in rules[:6]]}


listed('ms_road_detections', 'roads', 'global, 1.16 M km missing in OSM', 'ODbL', 'bulk', 'per-country TSV files')
listed('heigit_road_surface', 'roads', 'global paved/unpaved from Mapillary', 'to check', 'bulk', 'HeiData download')
listed('foursquare_os_places', 'places', 'global 100 M+', 'Apache 2.0', 'account', 'Hugging Face gate; part already in Overture places')

# ---- ground, water, season, colour


@provider('soilgrids', 'soil', 'global 250 m', 'CC BY 4.0', note='ISRIC REST properties/query (beta service)')
def _soilgrids(p):
    d = http_json('https://rest.isric.org/soilgrids/v2.0/properties/query', params=[
        ('lon', p['lon']), ('lat', p['lat']), ('property', 'clay'), ('property', 'sand'), ('property', 'soc'),
        ('depth', '0-5cm'), ('value', 'mean')], timeout=60)
    out = {}
    for layer in d.get('properties', {}).get('layers', []):
        v = layer['depths'][0]['values'].get('mean')
        out[layer['name']] = v / layer['unit_measure'].get('d_factor', 1) if v is not None else None
    return out


@provider('jrc_surface_water', 'water', 'global 30 m, 1984-2021', 'free (EC JRC / Google)',
          note='occurrence %, 10 degree GeoTIFF tiles on GCS')
def _gsw(p):
    lon0 = math.floor(p['lon'] / 10) * 10
    lat0 = math.ceil(p['lat'] / 10) * 10
    tile = f"{abs(lon0)}{'E' if lon0 >= 0 else 'W'}_{abs(lat0)}{'N' if lat0 >= 0 else 'S'}"
    return raster_window(vsicurl(f'https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/'
                                 f'occurrence_{tile}v1_4_2021.tif'), plot_box(p))


@provider('sentinel2_l2a', 'colour', 'global 10 m, every 5 days', 'Copernicus (free)',
          note='Element 84 earth-search STAC + COG visual window; least cloudy of 2026 summer')
def _s2(p):
    body = {'collections': ['sentinel-2-l2a'], 'intersects': {'type': 'Point', 'coordinates': [p['lon'], p['lat']]},
            'datetime': '2026-05-01T00:00:00Z/2026-09-30T23:59:59Z', 'limit': 50,
            'query': {'eo:cloud_cover': {'lt': 20}}}
    d = http('https://earth-search.aws.element84.com/v1/search', method='POST', data=json.dumps(body),
             headers={'Content-Type': 'application/json'}).json()
    feats = d.get('features', [])
    if not feats:
        raise Skip('no clear scene')
    feats.sort(key=lambda f: f['properties'].get('eo:cloud_cover', 100))
    item = feats[0]
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds
    with rasterio.open(vsicurl(item['assets']['visual']['href'])) as ds:
        win = from_bounds(*transform_bounds('EPSG:4326', ds.crs, *plot_box(p)), transform=ds.transform)
        a = ds.read(window=win.round_offsets().round_lengths(), boundless=True)
    rgb = [round(float(a[i].mean()), 1) for i in range(3)]
    return {'scenes': len(feats), 'date': item['properties']['datetime'][:10],
            'cloud': item['properties'].get('eo:cloud_cover'), 'mean_rgb': rgb}


@provider('naip', 'colour', 'USA 0.6 m, every 2-3 years', 'public domain', regions=['us'],
          note='Planetary Computer STAC + SAS token')
def _naip(p):
    item, token = _pc_item('naip', p)
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds
    with rasterio.open(vsicurl(item['assets']['image']['href'] + '?' + token)) as ds:
        win = from_bounds(*transform_bounds('EPSG:4326', ds.crs, *plot_box(p)), transform=ds.transform)
        a = ds.read(window=win.round_offsets().round_lengths(), boundless=True)
        res = abs(ds.transform.a)
    return {'date': item['properties']['datetime'][:10], 'pixel_m': round(res, 2),
            'mean_rgb': [round(float(a[i].mean()), 1) for i in range(3)]}


@provider('open_meteo', 'weather', 'global', 'CC BY 4.0', note='current weather + elevation (Copernicus 90 m)')
def _open_meteo(p):
    d = http_json('https://api.open-meteo.com/v1/forecast', params={
        'latitude': p['lat'], 'longitude': p['lon'], 'current': 'temperature_2m,weather_code,snow_depth,cloud_cover'})
    c = d.get('current', {})
    return {'elevation': d.get('elevation'), 'temperature': c.get('temperature_2m'),
            'weather_code': c.get('weather_code'), 'snow_depth': c.get('snow_depth'), 'cloud': c.get('cloud_cover')}


listed('modis_phenology', 'season', 'global 500 m green-up / dormancy', 'no restrictions', 'account', 'NASA Earthdata login')
listed('black_marble_vnp46a4', 'light', 'global 15", yearly since 2012', 'NASA open', 'account', 'Earthdata login (GIBS 2016 layer used instead)')
listed('chelsa_bioclim', 'climate', 'global 1 km, snow days, clouds', 'to check', 'bulk', 'per-variable GeoTIFFs')
listed('fathomdem', 'ground', 'global 30 m bare earth', 'CC BY-NC-SA', 'excluded', 'non-commercial')
listed('global_building_atlas', 'buildings', 'global LoD1', 'CC BY-NC', 'excluded', 'non-commercial')


# ---------------------------------------------------------------- probe runner

def applies(prov, p):
    return prov['regions'] is None or any(t in prov['regions'] for t in p['tags'])


def run_one(prov, p, out_dir):
    _local.meter = Meter()
    t0 = time.perf_counter()
    rec = {'plot': p['id'], 'provider': prov['id'], 'field': prov['field'], 'at': time.strftime('%Y-%m-%dT%H:%M:%S')}
    try:
        rec['data'] = prov['fetch'](p)
        rec['status'] = 'ok' if rec['data'] else 'empty'
    except Skip as e:
        rec['status'], rec['error'] = 'skip', str(e)
    except Exception as e:  # noqa: BLE001 - every failure is a finding
        rec['status'], rec['error'] = 'error', f'{type(e).__name__}: {e}'[:400]
        rec['trace'] = traceback.format_exc(limit=3)[-600:]
    rec['seconds'] = round(time.perf_counter() - t0, 2)
    rec['bytes'] = _local.meter.bytes
    rec['calls'] = _local.meter.calls
    (out_dir / f"{prov['id']}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    return rec


def probe(plots, providers, timeout, workers):
    OUT.mkdir(parents=True, exist_ok=True)
    runs = OUT / 'runs.jsonl'
    lock = threading.Lock()
    pool = ThreadPoolExecutor(max_workers=workers)
    jobs = []
    for p in plots:
        out_dir = OUT / p['id']
        out_dir.mkdir(parents=True, exist_ok=True)
        for prov in providers:
            if prov['fetch'] is None:
                continue
            if not applies(prov, p):
                continue
            jobs.append((p, prov, pool.submit(run_one, prov, p, out_dir), time.perf_counter()))
    done = 0
    for p, prov, fut, t0 in jobs:
        left = max(0.1, timeout - (time.perf_counter() - t0))
        try:
            rec = fut.result(timeout=left)
        except FutureTimeout:
            rec = {'plot': p['id'], 'provider': prov['id'], 'field': prov['field'], 'status': 'timeout',
                   'seconds': float(timeout), 'bytes': None, 'at': time.strftime('%Y-%m-%dT%H:%M:%S')}
            (OUT / p['id'] / f"{prov['id']}.json").write_text(json.dumps(rec, indent=1), encoding='utf-8')
        done += 1
        with lock, runs.open('a', encoding='utf-8') as f:
            f.write(json.dumps({k: v for k, v in rec.items() if k not in ('data', 'trace')}, default=str) + '\n')
        print(f"[{done}/{len(jobs)}] {p['id']:<11} {prov['id']:<26} {rec['status']:<7} {rec['seconds']:>7.2f} s"
              + (f"  {rec.get('error', '')[:90]}" if rec['status'] != 'ok' else ''), flush=True)
    pool.shutdown(wait=False, cancel_futures=True)


# ---------------------------------------------------------------- baseline: the current generator

BIG_PBF = 100 << 20       # bytes: a source this big is cut to the plot's cells first


def small_source(p, jobs=2, emit=print):
    """The PBF the spot pack of a plot is built from. A city extract as it is; a country PBF is cut to
    the spot's cells and the cells merged into out/probe/pbf/<plot>.osm.pbf, so the spot's offline map
    (build_map reads the whole source) is the plot's, not the country's (Ukraine: half an hour)."""
    import country_fetch
    import places as places_mod
    import spot_pack
    from osmium_compat import osmium
    big = ROOT / p['pbf']
    if big.stat().st_size < BIG_PBF:
        return big
    out = OUT / 'pbf' / f"{p['id']}.osm.pbf"
    if out.exists():
        return out
    box = spot_pack.spot_box(p['lat'], p['lon'], 1.0)
    tiles = country_fetch.tiles_dir(ROOT, places_mod.slug(f"spot-probe-{p['id']}"), box)
    if not country_fetch.tiles_current(tiles, box):
        country_fetch.cut_tiles(big, tiles, box, jobs, emit)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + '.part.osm.pbf')
    header = osmium.io.Header()
    header.add_box(osmium.osm.Box(osmium.osm.Location(box[0], box[1]), osmium.osm.Location(box[2], box[3])))
    header.set('generator', 'EarthNG source_probe: cells of the plot merged')
    seen = {'n': set(), 'w': set(), 'r': set()}
    with osmium.SimpleWriter(osmium.io.File(str(part), 'pbf'), header=header, overwrite=True) as w:
        for kind, key, add in ((osmium.osm.NODE, 'n', w.add_node), (osmium.osm.WAY, 'w', w.add_way),
                               (osmium.osm.RELATION, 'r', w.add_relation)):
            for f in sorted(tiles.glob('*.osm.pbf')):
                for obj in osmium.FileProcessor(str(f), kind):
                    if obj.id not in seen[key]:
                        seen[key].add(obj.id)
                        add(obj)
    part.replace(out)
    emit(f"{p['id']}: {out.name} {out.stat().st_size >> 10} KB from {len(list(tiles.glob('*.osm.pbf')))} cells")
    return out


def census(pack, lat, lon, half=HALF):
    """What the generator puts in the plot besides meshes: scene items (trees, lamps, cars, signs) by kind,
    counted by their position; the name loses its tile prefix and its id ('e2rl_0_-4_tree_forest_112...'
    is 'tree_forest')."""
    import road_audit as audit
    import road_quality as rq
    from collections import Counter
    pk = rq.Pack(Path(pack), None)
    x0, y0 = audit.local(pk, lat, lon)
    _, lua, mods, build, data, slots, cover = audit._runtime(str(pack), None, None)
    tune, size, out = lua.table_from({'all': 1}), pk.size, Counter()
    for i in range(math.floor((x0 - half) / size), math.floor((x0 + half) / size) + 1):
        for j in range(math.floor((y0 - half) / size), math.floor((y0 + half) / size) + 1):
            res = build(mods['generator'], mods['cellformat'], data, slots, i, j, size, pk.cell,
                        pk.region.get('seaLevel'), tune, cover, 1)
            for line in ((res.scene or '').split('\n') if res else ()):
                if not line:
                    continue
                kind, x, y, name = (line.split(' ', 3) + [''])[:4]
                if abs(float(x) - x0) <= half and abs(float(y) - y0) <= half:
                    out[item_class(kind, name)] += 1
    return dict(out.most_common())


def item_class(kind, name):
    """'e2rl_0_-4_tree_forest_1126001911636168' -> 'tree_forest', 'lawn_-1008_-2184' -> 'lawn',
    'flower_1.12e+15' -> 'flower': the name's words before the first number."""
    base = name.split('/')[-1]
    m = re.match(r'e2r\w?_-?\d+_-?\d+_(.+)$', base)
    words = []
    for w in (m.group(1) if m else base).split('_'):
        if not w or re.fullmatch(r'-?[\d.]+(e[+-]?\d+)?', w):
            break
        words.append(w)
    return '_'.join(words) or kind


def baseline(plots, jobs=2):
    import model_viewer
    import places as places_mod
    import looks
    import spot_pack
    known = places_mod.by_id(places_mod.load_index(ROOT))
    for p in plots:
        out_dir = OUT / p['id']
        out_dir.mkdir(parents=True, exist_ok=True)
        rec = {'plot': p['id'], 'title': p['title']}
        t0 = time.perf_counter()
        try:
            look = looks.recommended(p['look'], known)
            source = small_source(p, jobs)
            pack = spot_pack.build_spot(f"probe-{p['id']}", p['title'], p['lat'], p['lon'], 1.0, str(source),
                                        look, OUT / 'packs', jobs=jobs)
            rec['pack'] = str(pack)
            rec['pack_seconds'] = round(time.perf_counter() - t0, 1)
            t1 = time.perf_counter()
            data = model_viewer.build(pack, None, p['lat'], p['lon'], HALF)
            rec['model_seconds'] = round(time.perf_counter() - t1, 1)
            rec['triangles'] = data['tris']
            rec['groups'] = {g['name']: g['tris'] for g in data['groups']}
            rec['items'] = census(pack, p['lat'], p['lon'])
            (out_dir / 'current.html').write_text(model_viewer.page(data), encoding='utf-8')
            rec['status'] = 'ok'
        except Exception as e:  # noqa: BLE001
            rec['status'], rec['error'] = 'error', f'{type(e).__name__}: {e}'[:400]
            rec['trace'] = traceback.format_exc(limit=6)[-1500:]
        (out_dir / 'current.json').write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
        print(f"{p['id']:<11} {rec['status']} {rec.get('pack_seconds', '')} s pack, {rec.get('model_seconds', '')} s model, "
              f"{rec.get('triangles', '')} triangles {rec.get('error', '')}", flush=True)


# ---------------------------------------------------------------- report

def load_records():
    recs = {}
    for p in PLOTS:
        for f in (OUT / p['id']).glob('*.json'):
            if f.name == 'current.json':
                continue
            r = json.loads(f.read_text(encoding='utf-8'))
            recs[(p['id'], r['provider'])] = r
    return recs


def _cell(r):
    if r is None:
        return '·'
    s = r['status']
    mark = {'ok': '✓', 'empty': '∅', 'skip': '–', 'error': '✗', 'timeout': '⏱'}.get(s, s)
    return f"{mark} {r['seconds']:.1f}" if s in ('ok', 'empty', 'error', 'timeout') else mark


def report():
    recs = load_records()
    lines = ['# Проба джерел: 10 ділянок 100 × 100 м', '',
             f"Зібрано: {time.strftime('%Y-%m-%d %H:%M')}. ✓ дані, ∅ порожньо, – поза покриттям, ✗ помилка, "
             '⏱ тайм-аут; число — секунди. Таблиця провайдерів — усі прогони з runs.jsonl, матриця й ділянки — останній.', '']
    lines += ['## Провайдери', '', '| провайдер | поле | ок / спроб | медіана, с | макс, с | байти (медіана) | доступ | ліцензія |',
              '|---|---|---|---|---|---|---|---|']
    runs = []
    if (OUT / 'runs.jsonl').exists():
        runs = [json.loads(x) for x in (OUT / 'runs.jsonl').read_text(encoding='utf-8').splitlines() if x.strip()]
    for prov in PROVIDERS:
        rs = [r for r in runs if r['provider'] == prov['id'] and r['status'] != 'skip'] or \
             [r for (pid, prid), r in recs.items() if prid == prov['id'] and r['status'] != 'skip']
        ok = [r for r in rs if r['status'] == 'ok']
        secs = sorted(r['seconds'] for r in ok)
        by = sorted(r['bytes'] for r in ok if r.get('bytes'))
        med = f'{secs[len(secs) // 2]:.1f}' if secs else '–'
        mx = f'{max(r["seconds"] for r in rs):.1f}' if rs else '–'
        mb = f'{by[len(by) // 2] / 1024:.0f} КБ' if by else '–'
        tried = f'{len(ok)} / {len(rs)}' if prov['fetch'] else 'не пробувався'
        lines.append(f"| {prov['id']} | {prov['field']} | {tried} | {med} | {mx} | {mb} | {prov['access']} | {prov['licence']} |")
    lines += ['', '## Скільки чекати на ділянку', '',
              'Останній прогін. Послідовно — сума всіх запитів; паралельно — найдовший запит (усі разом), '
              'без нього — найдовший серед решти.', '',
              '| ділянка | запитів | ок | послідовно, с | паралельно, с | хто найдовший | без нього, с |', '|---|---|---|---|---|---|---|']
    for p in PLOTS:
        rs = sorted((r for (pid, _), r in recs.items() if pid == p['id'] and r['status'] != 'skip'),
                    key=lambda r: -r['seconds'])
        if not rs:
            continue
        lines.append(f"| {p['id']} | {len(rs)} | {sum(r['status'] == 'ok' for r in rs)} | "
                     f"{sum(r['seconds'] for r in rs):.0f} | {rs[0]['seconds']:.1f} | {rs[0]['provider']} ({rs[0]['status']}) | "
                     f"{rs[1]['seconds'] if len(rs) > 1 else 0:.1f} |")
    lines += ['', '## Висота: глобальні моделі проти лідара', '',
              'Еталон — Mapterhorn на z15+ (національний лідар) або USGS 3DEP. Різниця середніх висот у квадраті, м.', '',
              '| ділянка | еталон | terrarium_z12 | gedtm30 | copernicus_glo30 |', '|---|---|---|---|---|']
    for p in PLOTS:
        ref, name = None, ''
        m = recs.get((p['id'], 'mapterhorn'))
        if m and m['status'] == 'ok' and m['data'].get('zoom', 0) >= 15:
            ref, name = m['data']['mean'], f"lidar z{m['data']['zoom']} {m['data']['pixel_m']} m"
        d3 = recs.get((p['id'], 'usgs_3dep'))
        if ref is None and d3 and d3['status'] == 'ok' and 'mean' in d3['data']:
            ref, name = d3['data']['mean'], '3DEP'
        if ref is None:
            continue
        row = [p['id'], f'{name}: {ref:.1f}']
        for pid in ('terrarium_z12', 'gedtm30', 'copernicus_glo30'):
            r = recs.get((p['id'], pid))
            row.append(f"{r['data']['mean'] - ref:+.1f}" if r and r['status'] == 'ok' and 'mean' in r['data'] else '–')
        lines.append('| ' + ' | '.join(row) + ' |')
    lines += ['', '## Матриця', '', '| провайдер | ' + ' | '.join(p['id'] for p in PLOTS) + ' |',
              '|---|' + '---|' * len(PLOTS)]
    for prov in PROVIDERS:
        if prov['fetch'] is None:
            continue
        lines.append(f"| {prov['id']} | " + ' | '.join(_cell(recs.get((p['id'], prov['id']))) for p in PLOTS) + ' |')
    lines += ['', '## Ділянки', '']
    for p in PLOTS:
        lines.append(f"### {p['id']} — {p['title']} ({p['lat']}, {p['lon']})")
        cur = OUT / p['id'] / 'current.json'
        if cur.exists():
            c = json.loads(cur.read_text(encoding='utf-8'))
            if c.get('status') == 'ok':
                lines.append(f"Поточний генератор: {c['triangles']:,} трикутників у квадраті; "
                             + ', '.join(f'{k} {v:,}' for k, v in c['groups'].items())
                             + f"; пак {c['pack_seconds']} с, модель {c['model_seconds']} с.")
            else:
                lines.append(f"Поточний генератор: помилка {c.get('error')}")
        lines.append('')
        for prov in PROVIDERS:
            r = recs.get((p['id'], prov['id']))
            if r and r['status'] == 'ok':
                d = {k: v for k, v in r['data'].items() if k not in ('keys', 'crs')}
                lines.append(f"- **{prov['id']}** ({r['seconds']} с): `{json.dumps(d, ensure_ascii=False, default=str)[:300]}`")
        lines.append('')
    (OUT / 'report.md').write_text('\n'.join(lines), encoding='utf-8')
    print(OUT / 'report.md')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('plots')
    sub.add_parser('providers')
    b = sub.add_parser('baseline')
    b.add_argument('--only', default='')
    b.add_argument('--jobs', type=int, default=2)
    pr = sub.add_parser('probe')
    pr.add_argument('--only', default='')
    pr.add_argument('--provider', default='')
    pr.add_argument('--timeout', type=float, default=60)
    pr.add_argument('--workers', type=int, default=8)
    sub.add_parser('report')
    ce = sub.add_parser('census', help='scene items of the plots already built into their current.json')
    ce.add_argument('--only', default='')
    a = ap.parse_args()
    only = set(filter(None, getattr(a, 'only', '').split(',')))
    plots = [p for p in PLOTS if not only or p['id'] in only]
    if a.cmd == 'plots':
        for p in PLOTS:
            print(f"{p['id']:<11} {p['lat']:>10.5f} {p['lon']:>11.5f}  {p['title']}  ({p['pbf']})")
    elif a.cmd == 'providers':
        for prov in PROVIDERS:
            print(f"{prov['id']:<26} {prov['field']:<13} {prov['access']:<8} {prov['coverage'][:50]:<50} {prov['licence']}")
    elif a.cmd == 'baseline':
        baseline(plots, a.jobs)
    elif a.cmd == 'probe':
        want = set(filter(None, a.provider.split(',')))
        provs = [x for x in PROVIDERS if not want or x['id'] in want]
        probe(plots, provs, a.timeout, a.workers)
        report()
        sys.stdout.flush()
        os._exit(0)          # a provider still hanging in its thread is already written as a timeout
    elif a.cmd == 'report':
        report()
    elif a.cmd == 'census':
        for p in plots:
            cur = OUT / p['id'] / 'current.json'
            rec = json.loads(cur.read_text(encoding='utf-8')) if cur.exists() else {}
            if rec.get('status') != 'ok':
                continue
            rec['items'] = census(rec['pack'], p['lat'], p['lon'])
            cur.write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
            print(p['id'], rec['items'])


if __name__ == '__main__':
    main()
