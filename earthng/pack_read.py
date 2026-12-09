"""The features of an installed country pack in a box of lat/lon, read lazily from its zip.

One block of cells is read only when the box reaches it, so a whole country's pack opens at once.
The geometry comes back both in the region's frame (metres, as the game has it) and as lat/lon.
Used by osm_update.py (the map's changes since the pack) and the EarthNG.exe edits panel
(features(box): outlines to pick on the 2D map).

python earthng/pack_read.py PACK.zip LAT0 LON0 LAT1 LON1
"""
import json
import sys
import zipfile

import country_format as binary

KINDS = ('roads', 'buildings', 'areas', 'lines', 'points')
MOST = 0.03       # a box at most this many degrees across (~3 km)


class Region:
    """One region of a pack: its frame (geo, an affine map) and its blocks of cells."""

    def __init__(self, zf, manifest_path):
        self.zip = zf
        self.manifest = json.loads(zf.read(manifest_path.lstrip('/')))
        m = self.manifest
        self.id = m.get('id')
        self.cell = m['cellSize']
        self.geo = m['geo']
        self.paths = {tuple(map(int, k.split('_'))): b['path'] for k, b in m['blocks'].items()}
        self.blocks = {}
        g = self.geo
        # lat = g3 + g6 x + g7 y, lon = g2 + g4 x + g5 y (road_quality.Pack.geo): the fit the game
        # falls back on; a region with a frame (UTM minus an origin) is read by its projection, as
        # the game does (native.lua geographic)
        self.det = g[4] * g[7] - g[5] * g[6]
        self.frame = None
        spec = m.get('frame')
        if spec:
            import pyproj
            self.frame = (pyproj.Transformer.from_crs('EPSG:4326', spec['crs'], always_xy=True),
                          pyproj.Transformer.from_crs(spec['crs'], 'EPSG:4326', always_xy=True),
                          float(spec['origin'][0]), float(spec['origin'][1]))

    def to_geo(self, x, y):
        if self.frame:
            lon, lat = self.frame[1].transform(x + self.frame[2], y + self.frame[3])
            return lat, lon
        g = self.geo
        return g[3] + g[6] * x + g[7] * y, g[2] + g[4] * x + g[5] * y

    def to_frame(self, lat, lon):
        if self.frame:
            x, y = self.frame[0].transform(lon, lat)
            return x - self.frame[2], y - self.frame[3]
        g = self.geo
        a, b = lon - g[2], lat - g[3]
        return (a * g[7] - b * g[5]) / self.det, (b * g[4] - a * g[6]) / self.det

    def block(self, bi, bj):
        if (bi, bj) not in self.blocks:
            path = self.paths.get((bi, bj))
            data = self.zip.read(path.lstrip('/')) if path else None
            self.blocks[(bi, bj)] = (data, binary.decode_block(data)) if data else None
        return self.blocks[(bi, bj)]

    def source(self, i, j):
        b = binary.BLOCK
        block = self.block(i // b, j // b)
        hit = block and block[1].get(binary.slot(i, j))
        if not hit:
            return None
        rect = [i * self.cell, j * self.cell, (i + 1) * self.cell, (j + 1) * self.cell]
        return binary.decode_cell(block[0], rect[:2], rect, hit[0], hit[1])

    def features(self, rect):
        """The features of the cells rect {x0, y0, x1, y1} reaches, each once (a road and a building
        are stored whole in every cell they cross; areas and lines are cut per cell, each part its
        own id)."""
        out = {k: [] for k in KINDS}
        seen = {k: set() for k in KINDS}
        s = self.cell
        for i in range(int(rect[0] // s), int(rect[2] // s) + 1):
            for j in range(int(rect[1] // s), int(rect[3] // s) + 1):
                cell = self.source(i, j)
                for kind in KINDS:
                    for f in (cell or {}).get(kind, ()):
                        if f['id'] not in seen[kind]:
                            seen[kind].add(f['id'])
                            out[kind].append(f)
        return out


class PackReader:
    def __init__(self, path):
        self.zip = zipfile.ZipFile(path)
        names = self.zip.namelist()
        top = next((n for n in names if n.count('/') == 3 and n.endswith('manifest.json')), None)
        if top:
            self.country = json.loads(self.zip.read(top))
        else:
            # one region's zip (a county download) has no country manifest
            self.country = {'regions': [{'id': n.split('/')[-2], 'manifest': n} for n in names
                                        if '/regions/' in n and n.endswith('/manifest.json')]}
        self.regions = {}

    def region(self, rid):
        if rid not in self.regions:
            entry = next(r for r in self.country['regions'] if r['id'] == rid)
            self.regions[rid] = Region(self.zip, entry['manifest'])
        return self.regions[rid]

    def region_at(self, lat, lon):
        """The region whose coverage holds (lat, lon), or None. Coverage boxes are [lon0, lat0, lon1, lat1]."""
        for r in self.country['regions']:
            cover = r.get('coverage')
            if cover is None:
                return self.region(r['id'])
            for b in cover:
                if b[0] <= lon <= b[2] and b[1] <= lat <= b[3]:
                    return self.region(r['id'])
        return None


def middle(points):
    """The middle the game takes for a ring (edits.lua centre): the mean of its points, the closing one left out."""
    n = len(points)
    if n > 1 and points[0][0] == points[-1][0] and points[0][1] == points[-1][1]:
        n -= 1
    return sum(p[0] for p in points[:n]) / n, sum(p[1] for p in points[:n]) / n


def features_in(pack, lat0, lon0, lat1, lon1, kinds=KINDS):
    """{region, features: {kind: [feature with geo]}}: the features whose middle lies in the box.
    A feature keeps the pack's fields and gains 'geo': its points as [lat, lon] (rings: the outer one)."""
    lat0, lat1 = sorted((lat0, lat1))
    lon0, lon1 = sorted((lon0, lon1))
    if lat1 - lat0 > MOST or lon1 - lon0 > MOST * 1.6:
        raise ValueError('the box is too large: at most about 3 km across')
    reader = pack if isinstance(pack, PackReader) else PackReader(pack)
    region = reader.region_at((lat0 + lat1) / 2, (lon0 + lon1) / 2)
    if not region:
        raise ValueError('the pack does not cover this place')
    corners = [region.to_frame(la, lo) for la in (lat0, lat1) for lo in (lon0, lon1)]
    rect = [min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners), max(c[1] for c in corners)]
    out = {}
    for kind, items in region.features(rect).items():
        if kind not in kinds:
            continue
        keep = []
        for f in items:
            pts = f.get('points') or (f.get('rings') or [None])[0] or ([f['pos']] if f.get('pos') else None)
            if not pts:
                continue
            x, y = pts[(len(pts) + 1) // 2 - 1][:2] if kind in ('roads', 'lines') else middle(pts)
            la, lo = region.to_geo(x, y)
            if lat0 <= la <= lat1 and lon0 <= lo <= lon1:
                g = dict(f)
                g['geo'] = [list(region.to_geo(p[0], p[1])) for p in pts]
                g['at'] = [la, lo]
                keep.append(g)
        out[kind] = keep
    return {'region': region.id, 'frame': region, 'features': out}


def main(argv=None):
    a = (argv or sys.argv[1:])
    if len(a) != 5:
        print(__doc__)
        return 2
    got = features_in(a[0], *map(float, a[1:]))
    print(json.dumps({'region': got['region'], 'counts': {k: len(v) for k, v in got['features'].items()}}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
