"""A game-neutral semantic snapshot of an area of an installed EarthNG pack (earthng-snapshot-v1).

Taken before any engine-specific transform, from the pack's own source cells (pack_read.py, the
reader edit_layers.py also uses), so that an adapter for another game (adapter_glb.py) gets the same
facts the BeamNG generator starts from:

- projection: local east-north-up metres (x east, y north, z up) around the centre of the area;
  x, y exact on the WGS84 tangent plane, z the pack's height minus the origin's (no curvature drop);
  the vertical datum is the DEM's and the pack does not record it, so it stays null
- terrain: a regular grid sampled from the pack's elevation lattice (bilinear, as the game does)
- roads with connectivity (the OSM node ids at their ends) and the graph they make
- buildings (footprint, base, height), water, land surfaces, lines, point instances
- spawn points, collision proxies, material keys, provenance and rights per layer, and which
  layers the source actually provided in this area

The edits are not applied here: the identity lists the edit layers (baked into the pack or given
as files) by sha256 in order, and the adapter's capability check says what it would drop.

python earthng/semantic_snapshot.py PACK.zip WEST SOUTH EAST NORTH [--out SNAPSHOT.json]
       [--release R] [--planet-version V] [--osm-date D] [--dem-date D] [--layer EDITS.json ...]
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import adapter_contract as contract
import edit_layers
import pack_edits
import pack_read

SCHEMA = 'earthng-snapshot-v1'
ROOT = Path(__file__).resolve().parents[1]
WATER = ('water', 'pool')
GRID_MOST = 257              # terrain samples along one side, at most
A, F = 6378137.0, 1 / 298.257223563
E2 = F * (2 - F)
LAYERS = ('terrain', 'roads', 'road_graph', 'buildings', 'water', 'surfaces', 'lines', 'instances',
          'spawn_points', 'collision_proxies')


# ------------------------------------------------------------------ projection
class Enu:
    """Local east-north-up metres around (lon0, lat0) on WGS84. Horizontal coordinates are the
    tangent plane's, exact; heights are kept as height differences (z = h - h0)."""

    def __init__(self, lon0, lat0):
        self.lon0, self.lat0 = lon0, lat0
        p, l = math.radians(lat0), math.radians(lon0)
        self.sp, self.cp, self.sl, self.cl = math.sin(p), math.cos(p), math.sin(l), math.cos(l)
        self.o = _ecef(lat0, lon0)

    def forward(self, lat, lon):
        x, y, z = _ecef(lat, lon)
        dx, dy, dz = x - self.o[0], y - self.o[1], z - self.o[2]
        e = -self.sl * dx + self.cl * dy
        n = -self.sp * self.cl * dx - self.sp * self.sl * dy + self.cp * dz
        return e, n

    def inverse(self, e, n):
        """lat, lon of the ground point under (e, n): the plane point dropped onto the ellipsoid."""
        u = -(e * e + n * n) / (2 * A)
        dx = -self.sl * e - self.sp * self.cl * n + self.cp * self.cl * u
        dy = self.cl * e - self.sp * self.sl * n + self.cp * self.sl * u
        dz = self.cp * n + self.sp * u
        return _geodetic(self.o[0] + dx, self.o[1] + dy, self.o[2] + dz)


def _ecef(lat, lon):
    p, l = math.radians(lat), math.radians(lon)
    s = math.sin(p)
    nr = A / math.sqrt(1 - E2 * s * s)
    return nr * math.cos(p) * math.cos(l), nr * math.cos(p) * math.sin(l), nr * (1 - E2) * s


def _geodetic(x, y, z):
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - E2))
    for _ in range(6):
        s = math.sin(lat)
        nr = A / math.sqrt(1 - E2 * s * s)
        h = p / math.cos(lat) - nr
        lat = math.atan2(z, p * (1 - E2 * nr / (nr + h)))
    return math.degrees(lat), math.degrees(lon)


def _r(v, places=3):
    v = round(float(v), places)
    return 0.0 if v == 0 else v


# ------------------------------------------------------------------ terrain
class Ground:
    """The pack's height at a point of the region's frame: the elevation lattice of its cell,
    bilinear (span_census.Ground, the game's terrain)."""

    def __init__(self, region):
        self.region, self.cells, self.spacing = region, {}, None

    def lattice(self, i, j):
        if (i, j) not in self.cells:
            cell = self.region.source(i, j)
            t = cell and cell['terrain']
            if t and t['nx'] > 1 and t['ny'] > 1:
                self.cells[(i, j)] = (t['rect'], t['nx'], t['ny'], t['heights'])
                if self.spacing is None:
                    self.spacing = (t['rect'][2] - t['rect'][0]) / (t['nx'] - 1)
            else:
                self.cells[(i, j)] = None
        return self.cells[(i, j)]

    def at(self, x, y):
        size = self.region.cell
        hit = self.lattice(math.floor(x / size), math.floor(y / size))
        if not hit:
            return None
        rect, nx, ny, h = hit
        u = min(max((x - rect[0]) / (rect[2] - rect[0]) * (nx - 1), 0), nx - 1 - 1e-9)
        v = min(max((y - rect[1]) / (rect[3] - rect[1]) * (ny - 1), 0), ny - 1 - 1e-9)
        i, j = int(u), int(v)
        fu, fv = u - i, v - j
        k = j * nx + i
        return ((h[k] * (1 - fu) + h[k + 1] * fu) * (1 - fv)
                + (h[k + nx] * (1 - fu) + h[k + nx + 1] * fu) * fv)


def _fill(grid, nx, ny, default):
    """Samples the pack does not cover (outside its cells) take the mean of their known
    neighbours, spreading inwards-out; whatever stays unknown takes default. Returns the count."""
    missing = [k for k, v in enumerate(grid) if v is None]
    todo = set(missing)
    while todo:
        done = {}
        for k in sorted(todo):
            i, j = k % nx, k // nx
            near = [grid[q] for q in ((k - 1) if i > 0 else None, (k + 1) if i < nx - 1 else None,
                                      (k - nx) if j > 0 else None, (k + nx) if j < ny - 1 else None)
                    if q is not None and grid[q] is not None]
            if near:
                done[k] = sum(near) / len(near)
        if not done:
            break
        for k, v in done.items():
            grid[k] = v
        todo -= set(done)
    for k in todo:
        grid[k] = default
    return len(missing)


# ------------------------------------------------------------------ identity
def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def planet_version_from_source(root=ROOT):
    """The planet version build_mod.py writes into earthng_planet.zip, read from its source."""
    text = (Path(root) / 'earthng' / 'build_mod.py').read_text(encoding='utf-8')
    m = re.search(r"'kind':\s*'earthng-planet',\s*'version':\s*'([^']+)'", text)
    return m.group(1) if m else None


def git_release(root=ROOT):
    try:
        return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True,
                                       stderr=subprocess.DEVNULL).strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def country_manifest(zf):
    names = zf.namelist()
    top = next((n for n in names if n.count('/') == 3 and n.startswith('earthng/countries/')
                and n.endswith('/manifest.json')), None)
    return json.loads(zf.read(top)) if top else {}


def edit_layers_of(pack, files=()):
    """The ordered edit layers of a snapshot: those baked into the pack (by name), then the given
    files in their order. [(entry for the identity, document)]."""
    out = []
    with zipfile.ZipFile(pack) as zf:
        entries = sorted(n for n in zf.namelist() if re.fullmatch(r'earthng/edits/[^/]+/edits\.json', n))
        for entry in entries:
            data = zf.read(entry)
            doc = json.loads(data.decode('utf-8'))
            out.append(({'name': entry.split('/')[2], 'sha256': sha256_bytes(data), 'source': 'baked',
                         'edits': len(doc.get('edits') or [])}, doc))
    for path in files:
        data = Path(path).read_bytes()
        doc = json.loads(data.decode('utf-8'))
        pack_edits.check(doc)
        out.append(({'name': Path(path).stem, 'sha256': sha256_bytes(data), 'source': 'file',
                     'edits': len(doc['edits'])}, doc))
    return out


def identity_of(pack, release=None, planet_version=None, osm_date=None, dem_date=None, layers=None):
    with zipfile.ZipFile(pack) as zf:
        m = country_manifest(zf)
    layers = edit_layers_of(pack) if layers is None else layers
    return contract.validate_identity({
        'pack_id': str(m.get('id') or Path(pack).stem),
        'pack_version': m.get('version'),
        'pack_sha256': contract.sha256_file(pack),
        'release': release or git_release() or 'unknown',
        'planet_version': planet_version or planet_version_from_source() or 'unknown',
        'osm_date': osm_date or m.get('osmDate'),
        'dem_date': dem_date or m.get('demDate'),
        'edit_layers': [entry for entry, _ in layers],
    })


# ------------------------------------------------------------------ geometry helpers
def _area2(ring):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))


def _clean(points, closed):
    out = []
    for p in points:
        if not out or abs(p[0] - out[-1][0]) > 1e-3 or abs(p[1] - out[-1][1]) > 1e-3:
            out.append(p)
    if closed and len(out) > 1 and abs(out[0][0] - out[-1][0]) <= 1e-3 and abs(out[0][1] - out[-1][1]) <= 1e-3:
        out.pop()
    return out


def _ring(points, ccw):
    ring = _clean(points, True)
    if len(ring) >= 3 and (_area2(ring) > 0) != ccw:
        ring.reverse()
    return ring


def material_key(layer, f):
    tags = f.get('tags') or {}
    if layer == 'roads':
        return 'road/' + str(tags.get('highway') or 'road')
    if layer == 'buildings':
        b = tags.get('building')
        return 'building/' + ('part' if tags.get('e2r_part') else 'generic' if b in (None, 'yes') else str(b))
    if layer == 'water':
        return 'water/' + str(f.get('kind') or 'water')
    if layer == 'surfaces':
        return 'area/' + str(f.get('kind') or 'ground')
    if layer == 'lines':
        return 'line/' + str(f.get('kind') or 'line')
    return 'point/' + str(f.get('kind') or 'point')


def _credit(credits, data):
    c = next((c for c in credits if c.get('data') == data), None)
    return {'source': c.get('source'), 'license': c.get('license'), 'url': c.get('url')} if c else None


# ------------------------------------------------------------------ the snapshot
def take(pack, bounds, release=None, planet_version=None, osm_date=None, dem_date=None, layer_files=(),
         spacing=None):
    """The earthng-snapshot-v1 of an area [west, south, east, north] of a pack zip."""
    bounds = contract.validate_bounds(bounds)
    w, s, e, n = bounds
    layers = edit_layers_of(pack, layer_files)
    identity = identity_of(pack, release, planet_version, osm_date, dem_date, layers)
    reader = pack_read.PackReader(pack)
    found = pack_read.features_in(reader, *contract.reader_box(bounds))
    region, feats = found['frame'], found['features']
    with zipfile.ZipFile(pack) as zf:
        manifest = country_manifest(zf)
    credits = manifest.get('credits') or []

    lon0, lat0 = (w + e) / 2, (s + n) / 2
    enu = Enu(lon0, lat0)
    ground = Ground(region)

    def height_at(lat, lon):
        return ground.at(*region.to_frame(lat, lon))

    h0 = height_at(lat0, lon0)

    # terrain grid over the area's extent in ENU
    corners = [enu.forward(la, lo) for la in (s, lat0, n) for lo in (w, lon0, e)]
    x0, x1 = min(c[0] for c in corners), max(c[0] for c in corners)
    y0, y1 = min(c[1] for c in corners), max(c[1] for c in corners)
    native = ground.spacing or 25.0
    step = max(float(spacing or native), (x1 - x0) / (GRID_MOST - 1), (y1 - y0) / (GRID_MOST - 1))
    # the grid spans the area exactly: a step per axis no longer than the one asked for
    gx, gy = max(int(math.ceil((x1 - x0) / step)) + 1, 2), max(int(math.ceil((y1 - y0) / step)) + 1, 2)
    dx, dy = (x1 - x0) / (gx - 1), (y1 - y0) / (gy - 1)
    raw = []
    for j in range(gy):
        for i in range(gx):
            raw.append(height_at(*enu.inverse(x0 + i * dx, y0 + j * dy)))
    known = [v for v in raw if v is not None]
    if h0 is None:
        h0 = sum(known) / len(known) if known else 0.0
    filled = _fill(raw, gx, gy, sum(known) / len(known) if known else h0)
    terrain = {'x0': _r(x0), 'y0': _r(y0), 'dx': _r(dx, 4), 'dy': _r(dy, 4), 'nx': gx, 'ny': gy,
               'order': 'row-major, rows south to north', 'heights': [_r(v - h0, 2) for v in raw],
               'filled': filled, 'source_spacing': _r(native), 'material': 'terrain/ground'}

    def xyz(p):
        lat, lon = region.to_geo(p[0], p[1])
        x, y = enu.forward(lat, lon)
        z = p[2] if len(p) > 2 else (height_at(lat, lon) or h0)
        return [_r(x), _r(y), _r(z - h0)]

    materials = {'terrain/ground': {'layer': 'terrain', 'kind': 'ground'}}

    def keyed(layer, f):
        key = material_key(layer, f)
        materials.setdefault(key, {'layer': layer, 'kind': key.split('/', 1)[1]})
        return key

    def anchor(kind, f):
        try:
            return edit_layers.target_of(kind, f)
        except (KeyError, IndexError, TypeError):
            return None

    roads = []
    for f in feats.get('roads', ()):
        pts = _clean([xyz(p) for p in f['points']], False)
        if len(pts) < 2:
            continue
        tags = f.get('tags') or {}
        roads.append({'id': str(f['id']), 'class': tags.get('highway'), 'width': _r(f.get('width') or 0),
                      'nodes': [str(v) for v in (f.get('nodes') or [])], 'points': pts, 'tags': tags,
                      'osm_way': tags.get('e2r_way'), 'material': keyed('roads', f), 'anchor': anchor('roads', f)})
    roads.sort(key=lambda r: r['id'])

    graph_nodes, edges = {}, []
    for r in roads:
        if len(r['nodes']) < 2:
            continue
        a, b = r['nodes'][0], r['nodes'][-1]
        for node, p in ((a, r['points'][0]), (b, r['points'][-1])):
            entry = graph_nodes.setdefault(node, {'id': node, 'position': p, 'degree': 0})
            entry['degree'] += 1
        length = sum(math.dist(p[:2], q[:2]) for p, q in zip(r['points'], r['points'][1:]))
        edges.append({'road': r['id'], 'from': a, 'to': b, 'length': _r(length, 2)})
    road_graph = {'nodes': [graph_nodes[k] for k in sorted(graph_nodes)], 'edges': edges}

    buildings = []
    for f in feats.get('buildings', ()):
        rings = [[xyz(p) for p in ring] for ring in f.get('rings') or []]
        if not rings:
            continue
        outer = _ring(rings[0], True)
        if len(outer) < 3:
            continue
        base = min(p[2] for p in outer)
        buildings.append({'id': str(f['id']), 'kind': f.get('kind'), 'footprint': [p[:2] for p in outer],
                          'holes': [[p[:2] for p in _ring(r, False)] for r in rings[1:] if len(_ring(r, False)) >= 3],
                          'base': _r(base), 'height': _r(f.get('height') or 0), 'min_height': _r(f.get('minHeight') or 0),
                          'tags': f.get('tags') or {}, 'material': keyed('buildings', f), 'anchor': anchor('buildings', f)})
    buildings.sort(key=lambda b: b['id'])

    water, surfaces = [], []
    for f in feats.get('areas', ()):
        rings = [[xyz(p) for p in ring] for ring in f.get('rings') or []]
        if not rings:
            continue
        outer = _ring(rings[0], True)
        if len(outer) < 3:
            continue
        layer = 'water' if f.get('kind') in WATER else 'surfaces'
        item = {'id': str(f['id']), 'kind': f.get('kind'), 'outer': [p[:2] for p in outer],
                'holes': [[p[:2] for p in _ring(r, False)] for r in rings[1:] if len(_ring(r, False)) >= 3],
                'level': _r(min(p[2] for p in outer)), 'tags': f.get('tags') or {},
                'material': keyed(layer, f), 'anchor': anchor('areas', f)}
        (water if layer == 'water' else surfaces).append(item)
    water.sort(key=lambda a: a['id'])
    surfaces.sort(key=lambda a: a['id'])

    lines = []
    for f in feats.get('lines', ()):
        pts = _clean([xyz(p) for p in f['points']], False)
        if len(pts) >= 2:
            lines.append({'id': str(f['id']), 'kind': f.get('kind'), 'points': pts, 'tags': f.get('tags') or {},
                          'material': keyed('lines', f), 'anchor': anchor('lines', f)})
    lines.sort(key=lambda a: a['id'])

    instances = []
    for f in feats.get('points', ()):
        instances.append({'id': str(f['id']), 'kind': f.get('kind'), 'position': xyz(f['pos']), 'heading': None,
                          'asset_key': material_key('instances', f), 'tags': f.get('tags') or {},
                          'anchor': anchor('points', f)})
    instances.sort(key=lambda a: a['id'])

    spawn = []

    def spawn_at(ident, lat, lon, source, heading=None):
        if w <= lon <= e and s <= lat <= n:
            x, y = enu.forward(lat, lon)
            z = height_at(lat, lon)
            spawn.append({'id': ident, 'position': [_r(x), _r(y), _r((z if z is not None else h0) - h0)],
                          'heading': heading, 'source': source})

    land = manifest.get('landing')
    if isinstance(land, dict) and 'lat' in land:
        spawn_at('pack-landing', float(land['lat']), float(land['lon']), 'pack manifest landing')
    rl = region.manifest.get('landing')
    if isinstance(rl, list) and len(rl) == 2:
        spawn_at('region-landing', *region.to_geo(float(rl[0]), float(rl[1])), 'region manifest landing')
    if not spawn and roads:
        longest = max(roads, key=lambda r: (sum(math.dist(p[:2], q[:2]) for p, q in zip(r['points'], r['points'][1:])), r['id']))
        k = len(longest['points']) // 2
        p, q = longest['points'][max(k - 1, 0)], longest['points'][k]
        heading = _r(math.degrees(math.atan2(q[0] - p[0], q[1] - p[1])) % 360, 1)     # degrees clockwise from north
        spawn.append({'id': 'road-' + longest['id'], 'position': p, 'heading': heading, 'source': 'derived: middle of the longest road'})

    proxies = ([{'type': 'heightfield', 'ref': 'terrain'}] if known else []) \
        + [{'type': 'prism', 'ref': b['id']} for b in buildings] \
        + [{'type': 'ribbon', 'ref': r['id'], 'width': r['width']} for r in roads]

    osm, dem = _credit(credits, 'map data'), _credit(credits, 'elevation')
    others = [c for c in credits if c.get('data') not in ('map data', 'elevation')]
    counts = {'terrain': len(known), 'roads': len(roads), 'road_graph': len(edges), 'buildings': len(buildings),
              'water': len(water), 'surfaces': len(surfaces), 'lines': len(lines), 'instances': len(instances),
              'spawn_points': len(spawn), 'collision_proxies': len(proxies)}
    source_of = {'terrain': dem, 'spawn_points': {'source': 'pack manifest or derived from roads'},
                 'collision_proxies': {'source': 'derived from terrain, buildings and roads'},
                 'road_graph': osm}
    provenance = {name: dict(source_of.get(name, osm) or {'source': None},
                             provided=counts[name] > 0, count=counts[name]) for name in LAYERS}
    provenance['other_credits'] = others
    provenance['assets'] = {'source': None, 'note': 'no meshes or textures are taken: game assets stay in the player install; '
                                                     'material and asset keys are names only'}
    snapshot = {
        'schema': SCHEMA,
        'contract': contract.CONTRACT,
        'identity': identity,
        'area': {'bounds': [_r(v, 7) for v in bounds], 'crs': 'EPSG:4326', 'order': 'west,south,east,north'},
        'projection': {'kind': 'enu', 'axes': {'x': 'east', 'y': 'north', 'z': 'up'}, 'units': 'm', 'ellipsoid': 'WGS84',
                       'origin': {'lon': _r(lon0, 7), 'lat': _r(lat0, 7), 'height': _r(h0, 2)},
                       'vertical': {'datum': None, 'reference': "the pack's DEM heights", 'sea_level': region.manifest.get('seaLevel')},
                       'method': 'x, y on the WGS84 tangent plane at the origin; z = pack height - origin height'},
        'pack': {'id': identity['pack_id'], 'version': identity.get('pack_version'), 'region': found['region'],
                 'frame': (region.manifest.get('frame') or {}).get('crs'), 'format': region.manifest.get('sourceFormat')},
        'terrain': terrain, 'roads': roads, 'road_graph': road_graph, 'buildings': buildings, 'water': water,
        'surfaces': surfaces, 'lines': lines, 'instances': instances, 'spawn_points': spawn,
        'collision_proxies': proxies, 'materials': materials, 'provenance': provenance,
        'layers': {name: {'provided': counts[name] > 0, 'count': counts[name]} for name in LAYERS},
        'edits': {'applied': False, 'layers': identity['edit_layers'], 'ops': contract.layer_ops([d for _, d in layers]),
                  'note': 'the snapshot is the base pack; edit layers are listed, not applied'},
        'ownership': 'a feature belongs to the area when its middle lies inside it (pack_read.features_in)',
    }
    return snapshot


def digest(snapshot):
    """sha256 of the snapshot's canonical JSON: the same pack, area and identity give the same hash."""
    return sha256_bytes(contract.dump(snapshot))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('pack')
    p.add_argument('bounds', type=float, nargs=4, metavar=('WEST', 'SOUTH', 'EAST', 'NORTH'))
    p.add_argument('--out')
    p.add_argument('--release')
    p.add_argument('--planet-version')
    p.add_argument('--osm-date')
    p.add_argument('--dem-date')
    p.add_argument('--layer', action='append', default=[])
    p.add_argument('--spacing', type=float, help='terrain grid step in metres (default: the pack lattice)')
    a = p.parse_args(argv)
    snap = take(a.pack, a.bounds, a.release, a.planet_version, a.osm_date, a.dem_date, a.layer, a.spacing)
    if a.out:
        contract.write_json(snap, a.out)
    print(json.dumps({'schema': SCHEMA, 'sha256': digest(snap), 'layers': snap['layers'],
                      'materials': len(snap['materials'])}, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
