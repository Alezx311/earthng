"""Technical adapter: a semantic snapshot as one binary glTF 2.0 file (.glb), standard library only.

It proves the snapshot (semantic_snapshot.py, earthng-snapshot-v1) carries enough to rebuild the
place outside BeamNG; it is not a game level. Status: technical (adapter_contract.py).

- axes: the snapshot's ENU metres (x east, y north, z up) become glTF's right-handed Y-up frame:
  X = east, Y = up, Z = -north (glTF's -Z is "forward", here north). The map is a rotation, so
  counter-clockwise triangles seen from above stay counter-clockwise seen from +Y (glTF front faces)
- meshes: terrain grid, buildings extruded from footprint (walls, flat roof), road ribbons at their
  width, water polygons; one glTF material per material key, one primitive per key and layer
- instances and spawn points: empty nodes with translation and extras (asset key, source)
- scene extras: the snapshot identity, projection, provenance, layers, road graph, collision proxies
  and the capability check
- deterministic: the same snapshot gives the same bytes (sorted keys, no timestamps)

python earthng/adapter_glb.py PACK.zip --bounds WEST SOUTH EAST NORTH --out DIR [--name NAME]
       [--release R] [--planet-version V] [--layer EDITS.json ...] [--check-only]
python earthng/adapter_glb.py SNAPSHOT.json --out DIR
python earthng/adapter_glb.py --verify FILE.glb
"""
import argparse
import json
import math
import struct
import sys
from pathlib import Path

import adapter_contract as contract

ROAD_LIFT = 0.05          # metres a ribbon rides above its centre line, so it is not hidden by the terrain
WATER_LIFT = 0.02
FLOAT, UINT = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
JSON_CHUNK, BIN_CHUNK = 0x4E4F534A, 0x004E4942
PALETTE = {                                   # base colour by the first part of a material key
    'terrain': (0.29, 0.36, 0.22), 'road': (0.18, 0.19, 0.20), 'building': (0.74, 0.70, 0.64),
    'water': (0.12, 0.29, 0.38), 'area': (0.40, 0.45, 0.30), 'line': (0.55, 0.55, 0.52),
}
LIGHT_ROADS = ('footway', 'cycleway', 'path', 'pedestrian', 'steps', 'living_street')


class GlbAdapter(contract.Adapter):
    name = 'glb'
    target = 'gltf-2.0-binary'
    output_format = 'model/gltf-binary'
    status = 'technical'
    accepts = ('snapshot',)
    ops = ()
    capabilities = {'operations': 'no', 'collision': 'partial', 'height_edits': 'no', 'road_graph': 'partial',
                    'assets': 'partial', 'water': 'partial', 'lighting': 'no', 'navigation': 'no'}
    substitutes = {
        'collision': 'collision proxies listed in scene extras (heightfield, prisms, ribbons); no physics shapes',
        'road_graph': 'road graph (nodes, edges) in the roads node extras; no lanes or junction meshes',
        'assets': 'instances as empty nodes carrying an asset key; no models',
        'water': 'flat water polygons without holes; no shader or buoyancy',
        'lighting': None, 'navigation': None, 'operations': None, 'height_edits': None,
    }


# ------------------------------------------------------------------ geometry
def gl(p):
    """ENU (x east, y north, z up) -> glTF (X east, Y up, Z south)."""
    return (p[0], p[2], -p[1])


class Prim:
    def __init__(self):
        self.pos, self.nrm, self.idx = [], [], []

    def vertex(self, p, n):
        self.pos.append(gl(p))
        self.nrm.append(gl(n))
        return len(self.pos) - 1

    def tri(self, a, b, c):
        self.idx += (a, b, c)


def _area2(ring):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))


def triangulate(ring):
    """Ear clipping of a simple counter-clockwise ring: index triples, counter-clockwise."""
    n = len(ring)
    if n < 3:
        return []
    order = list(range(n))
    if _area2(ring) < 0:
        order.reverse()
    out, guard = [], 0

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= 0 and cross(b, c, p) >= 0 and cross(c, a, p) >= 0

    while len(order) > 3 and guard < 4 * n * n:
        guard += 1
        m = len(order)
        for k in range(m):
            i, j, l = order[k - 1], order[k], order[(k + 1) % m]
            a, b, c = ring[i], ring[j], ring[l]
            if cross(a, b, c) <= 1e-9:
                continue
            if any(inside(ring[q], a, b, c) for q in order if q not in (i, j, l)):
                continue
            out.append((i, j, l))
            del order[k]
            break
        else:                       # no ear (a self-touching ring): fan the rest
            out += [(order[0], order[q], order[q + 1]) for q in range(1, len(order) - 1)]
            return out
    if len(order) == 3:
        out.append(tuple(order))
    return out


def terrain_prim(t):
    prim = Prim()
    nx, ny, h = t['nx'], t['ny'], t['heights']
    sx, sy = t['dx'], t['dy']
    if nx < 2 or ny < 2:
        return prim
    for j in range(ny):
        for i in range(nx):
            k = j * nx + i
            i0, i1, j0, j1 = max(i - 1, 0), min(i + 1, nx - 1), max(j - 1, 0), min(j + 1, ny - 1)
            dzx = (h[j * nx + i1] - h[j * nx + i0]) / (sx * (i1 - i0))
            dzy = (h[j1 * nx + i] - h[j0 * nx + i]) / (sy * (j1 - j0))
            ln = math.sqrt(dzx * dzx + dzy * dzy + 1)
            prim.vertex((t['x0'] + i * sx, t['y0'] + j * sy, h[k]), (-dzx / ln, -dzy / ln, 1 / ln))
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            b, c, d = a + 1, a + nx + 1, a + nx
            prim.tri(a, b, c)
            prim.tri(a, c, d)
    return prim


def building_into(prim, b):
    ring = b['footprint']
    bottom = b['base'] + (b.get('min_height') or 0)
    top = b['base'] + b['height']
    if len(ring) < 3 or top <= bottom:
        return
    for p, q in zip(ring, ring[1:] + ring[:1]):
        dx, dy = q[0] - p[0], q[1] - p[1]
        ln = math.hypot(dx, dy)
        if ln < 1e-6:
            continue
        nrm = (dy / ln, -dx / ln, 0.0)        # outward for a counter-clockwise ring
        a = prim.vertex((p[0], p[1], bottom), nrm)
        c = prim.vertex((q[0], q[1], bottom), nrm)
        d = prim.vertex((q[0], q[1], top), nrm)
        e = prim.vertex((p[0], p[1], top), nrm)
        prim.tri(a, c, d)
        prim.tri(a, d, e)
    first = len(prim.pos)
    for p in ring:
        prim.vertex((p[0], p[1], top), (0.0, 0.0, 1.0))
    for i, j, k in triangulate(ring):
        prim.tri(first + i, first + j, first + k)


def flat_into(prim, ring, z):
    if len(ring) < 3:
        return
    first = len(prim.pos)
    for p in ring:
        prim.vertex((p[0], p[1], z), (0.0, 0.0, 1.0))
    for i, j, k in triangulate(ring):
        prim.tri(first + i, first + j, first + k)


def road_into(prim, r):
    pts = r['points']
    half = max(r.get('width') or 0, 0.5) / 2
    segs = []
    for p, q in zip(pts, pts[1:]):
        dx, dy = q[0] - p[0], q[1] - p[1]
        ln = math.hypot(dx, dy)
        segs.append((-dy / ln, dx / ln) if ln > 1e-6 else None)
    if not any(segs):
        return
    # a segment without length takes its neighbour's normal
    for k in range(len(segs)):
        if segs[k] is None:
            segs[k] = next((s for s in segs[k:] + segs[:k][::-1] if s), (0.0, 1.0))
    up = (0.0, 0.0, 1.0)
    left, right, plan = [], [], {}
    for k, p in enumerate(pts):
        a = segs[max(k - 1, 0)]
        b = segs[min(k, len(segs) - 1)]
        nx, ny = a[0] + b[0], a[1] + b[1]
        ln = math.hypot(nx, ny)
        nx, ny = (nx / ln, ny / ln) if ln > 1e-6 else b
        scale = half / max(nx * b[0] + ny * b[1], 0.5)          # mitre, at most twice the half width
        z = p[2] + ROAD_LIFT
        for side, sign in ((left, 1), (right, -1)):
            q = (p[0] + sign * nx * scale, p[1] + sign * ny * scale)
            side.append(prim.vertex((q[0], q[1], z), up))
            plan[side[-1]] = q

    def ccw(a, b, c):
        # a ribbon folded over itself at a sharp turn: its back-facing triangles are left out
        pa, pb, pc = plan[a], plan[b], plan[c]
        if (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]) > 1e-9:
            prim.tri(a, b, c)

    for k in range(len(pts) - 1):
        ccw(right[k], right[k + 1], left[k + 1])
        ccw(right[k], left[k + 1], left[k])


# ------------------------------------------------------------------ glTF
def colour(key):
    head, _, tail = key.partition('/')
    rgb = PALETTE.get(head, (0.6, 0.6, 0.6))
    if head == 'road' and tail in LIGHT_ROADS:
        rgb = (0.55, 0.55, 0.52)
    return [rgb[0], rgb[1], rgb[2], 1.0]


def _f32(values):
    """The floats as glTF stores them (float32), to pack them and to give exact min/max."""
    return struct.unpack(f'<{len(values)}f', struct.pack(f'<{len(values)}f', *values))


class Writer:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors = [], []

    def _view(self, data, target):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.views.append({'buffer': 0, 'byteOffset': len(self.bin), 'byteLength': len(data), 'target': target})
        self.bin += data
        return len(self.views) - 1

    def vec3(self, items):
        flat = _f32([c for v in items for c in v])
        data = struct.pack(f'<{len(flat)}f', *flat)
        xs, ys, zs = flat[0::3], flat[1::3], flat[2::3]
        view = self._view(data, ARRAY_BUFFER)
        self.accessors.append({'bufferView': view, 'componentType': FLOAT, 'count': len(items), 'type': 'VEC3',
                               'min': [min(xs), min(ys), min(zs)], 'max': [max(xs), max(ys), max(zs)]})
        return len(self.accessors) - 1

    def indices(self, idx):
        data = struct.pack(f'<{len(idx)}I', *idx)
        view = self._view(data, ELEMENT_ARRAY_BUFFER)
        self.accessors.append({'bufferView': view, 'componentType': UINT, 'count': len(idx), 'type': 'SCALAR',
                               'min': [min(idx)], 'max': [max(idx)]})
        return len(self.accessors) - 1


def _round(v):
    return round(float(v), 4)


def build_glb(snapshot, check=None):
    """The .glb bytes of a snapshot."""
    layers = {'terrain': {}, 'buildings': {}, 'roads': {}, 'water': {}}
    t = snapshot.get('terrain')
    if t:
        layers['terrain'][t.get('material', 'terrain/ground')] = terrain_prim(t)
    for b in snapshot.get('buildings', ()):
        building_into(layers['buildings'].setdefault(b['material'], Prim()), b)
    for r in snapshot.get('roads', ()):
        road_into(layers['roads'].setdefault(r['material'], Prim()), r)
    for w in snapshot.get('water', ()):
        flat_into(layers['water'].setdefault(w['material'], Prim()), w['outer'], w['level'] + WATER_LIFT)

    used = sorted({k for prims in layers.values() for k, p in prims.items() if p.idx})
    mat_index = {k: i for i, k in enumerate(used)}
    materials = []
    for k in used:
        water = k.startswith('water/')
        materials.append({'name': k, 'doubleSided': False,
                          'pbrMetallicRoughness': {'baseColorFactor': colour(k), 'metallicFactor': 0.0,
                                                   'roughnessFactor': 0.1 if water else 0.9},
                          'extras': {'material_key': k}})
    w = Writer()
    meshes, nodes = [], []
    children = []
    for name in ('terrain', 'buildings', 'roads', 'water'):
        prims = []
        for key in sorted(layers[name]):
            p = layers[name][key]
            if not p.idx:
                continue
            prims.append({'attributes': {'POSITION': w.vec3(p.pos), 'NORMAL': w.vec3(p.nrm)},
                          'indices': w.indices(p.idx), 'material': mat_index[key], 'mode': 4,
                          'extras': {'material_key': key}})
        if not prims:
            continue
        meshes.append({'name': name, 'primitives': prims})
        node = {'name': name, 'mesh': len(meshes) - 1, 'extras': {'layer': name, 'count': len(snapshot.get(name) or ()) if name != 'terrain' else 1}}
        if name == 'roads':
            node['extras']['road_graph'] = snapshot.get('road_graph')
        nodes.append(node)
        children.append(len(nodes) - 1)

    for group, items, key in (('instances', snapshot.get('instances', ()), 'asset_key'),
                              ('spawn_points', snapshot.get('spawn_points', ()), 'source')):
        if not items:
            continue
        kids = []
        for item in items:
            p = gl(item['position'])
            n = {'name': f"{group[:-1]}:{item['id']}", 'translation': [_round(v) for v in p],
                 'extras': {key: item.get(key), 'kind': item.get('kind'), 'id': item['id']}}
            if item.get('heading') is not None:
                # heading: degrees clockwise from north, a turn about +Y (glTF quaternion x, y, z, w)
                a = -math.radians(item['heading']) / 2
                n['rotation'] = [0.0, _round(math.sin(a)), 0.0, _round(math.cos(a))]
                n['extras']['heading'] = item['heading']
            nodes.append(n)
            kids.append(len(nodes) - 1)
        nodes.append({'name': group, 'children': kids, 'extras': {'layer': group, 'count': len(kids)}})
        children.append(len(nodes) - 1)

    identity = snapshot.get('identity')
    import semantic_snapshot
    extras = {
        'contract': contract.CONTRACT, 'snapshot_schema': snapshot.get('schema'),
        'snapshot_sha256': semantic_snapshot.digest(snapshot), 'identity': identity, 'area': snapshot.get('area'),
        'projection': snapshot.get('projection'),
        'gltf_axes': {'X': 'east', 'Y': 'up', '-Z': 'north', 'units': 'm', 'winding': 'counter-clockwise front faces'},
        'provenance': snapshot.get('provenance'), 'layers': snapshot.get('layers'), 'edits': snapshot.get('edits'),
        'collision_proxies': snapshot.get('collision_proxies'), 'capabilities': check,
        'not_drawn': ['surfaces', 'lines'],
    }
    nodes.append({'name': 'earthng', 'children': children, 'extras': {'pack': snapshot.get('pack')}})
    doc = {'asset': {'version': '2.0', 'generator': f'EarthNG adapter_glb ({contract.CONTRACT})',
                     'copyright': '; '.join(sorted({str(v.get('source')) for v in (snapshot.get('provenance') or {}).values()
                                                     if isinstance(v, dict) and v.get('source') and v.get('license')}))},
           'scene': 0, 'scenes': [{'name': 'earthng', 'nodes': [len(nodes) - 1], 'extras': extras}],
           'nodes': nodes}
    if meshes:
        doc.update(meshes=meshes, materials=materials, accessors=w.accessors, bufferViews=w.views,
                   buffers=[{'byteLength': len(w.bin)}])
    if not doc['asset']['copyright']:
        del doc['asset']['copyright']
    body = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    body += b' ' * (-len(body) % 4)
    binary = bytes(w.bin) + b'\0' * (-len(w.bin) % 4)
    out = struct.pack('<II', len(body), JSON_CHUNK) + body
    if meshes:
        out += struct.pack('<II', len(binary), BIN_CHUNK) + binary
    return struct.pack('<4sII', b'glTF', 2, 12 + len(out)) + out


def parse(data):
    """(json, bin) of a .glb, or ValueError: the 12-byte header, the JSON chunk, the BIN chunk,
    4-byte alignment and every accessor inside its buffer view."""
    if len(data) < 20:
        raise ValueError('too short for a glb')
    magic, version, length = struct.unpack_from('<4sII', data, 0)
    if magic != b'glTF' or version != 2 or length != len(data):
        raise ValueError('bad glb header')
    jlen, jtype = struct.unpack_from('<II', data, 12)
    if jtype != JSON_CHUNK or jlen % 4 or 20 + jlen > len(data):
        raise ValueError('bad JSON chunk')
    doc = json.loads(data[20:20 + jlen].decode('utf-8'))
    binary = b''
    at = 20 + jlen
    if at < len(data):
        blen, btype = struct.unpack_from('<II', data, at)
        if btype != BIN_CHUNK or blen % 4 or at + 8 + blen != len(data):
            raise ValueError('bad BIN chunk')
        binary = data[at + 8:at + 8 + blen]
    if doc.get('asset', {}).get('version') != '2.0':
        raise ValueError('not glTF 2.0')
    if doc.get('buffers'):
        if doc['buffers'][0]['byteLength'] > len(binary):
            raise ValueError('buffer longer than the BIN chunk')
    size = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
    width = {FLOAT: 4, UINT: 4, 5123: 2, 5121: 1}
    for a in doc.get('accessors', ()):
        v = doc['bufferViews'][a['bufferView']]
        if v['byteOffset'] % 4:
            raise ValueError('buffer view not 4-byte aligned')
        need = a['count'] * size[a['type']] * width[a['componentType']]
        if need > v['byteLength'] or v['byteOffset'] + v['byteLength'] > len(binary):
            raise ValueError('accessor outside its buffer view')
    return doc, binary


def accessor_values(doc, binary, index):
    a = doc['accessors'][index]
    v = doc['bufferViews'][a['bufferView']]
    n = a['count'] * {'SCALAR': 1, 'VEC3': 3}[a['type']]
    fmt = 'f' if a['componentType'] == FLOAT else 'I'
    return struct.unpack_from(f'<{n}{fmt}', binary, v['byteOffset'] + a.get('byteOffset', 0))


# ------------------------------------------------------------------ the adapter run
def request_of(snapshot):
    return contract.make_request(snapshot['area']['bounds'], snapshot['identity'], GlbAdapter.target,
                                 (snapshot.get('edits') or {}).get('ops') or ())


def export(snapshot, out_dir, name=None):
    """Check, then write <name>.glb, .snapshot.json, .check.json and .report.json. The report."""
    import semantic_snapshot
    adapter = GlbAdapter()
    request = request_of(snapshot)
    check = adapter.check(request)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = name or f"{snapshot['identity']['pack_id']}_{semantic_snapshot.digest(snapshot)[:10]}"
    contract.write_json(check, out / f'{name}.check.json')
    contract.write_json(snapshot, out / f'{name}.snapshot.json')
    glb = out / f'{name}.glb'
    glb.write_bytes(build_glb(snapshot, check))
    report = contract.make_report(
        adapter, glb, request, check, dependencies=[],
        install='Self-contained, no game files. Open in any glTF 2.0 viewer or engine: Blender (File > Import > '
                'glTF 2.0), Godot 4 (copy into the project; scene extras become node metadata). Metres; +Y up, '
                '-Z north, X east; origin at projection.origin of the snapshot.',
        confirmed_game_version=None, status='technical',
        extra={'snapshot': {'file': f'{name}.snapshot.json', 'sha256': semantic_snapshot.digest(snapshot)}})
    contract.write_json(report, out / f'{name}.report.json')
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('source', nargs='?', help='a pack zip (with --bounds) or a snapshot .json')
    p.add_argument('--bounds', type=float, nargs=4, metavar=('WEST', 'SOUTH', 'EAST', 'NORTH'))
    p.add_argument('--out')
    p.add_argument('--name')
    p.add_argument('--release')
    p.add_argument('--planet-version')
    p.add_argument('--osm-date')
    p.add_argument('--dem-date')
    p.add_argument('--layer', action='append', default=[])
    p.add_argument('--check-only', action='store_true', help='print the capability check and stop')
    p.add_argument('--verify', help='parse a .glb and print its counts')
    a = p.parse_args(argv)
    if a.verify:
        doc, _ = parse(Path(a.verify).read_bytes())
        print(json.dumps({'meshes': len(doc.get('meshes', [])), 'materials': len(doc.get('materials', [])),
                          'accessors': len(doc.get('accessors', [])), 'nodes': len(doc['nodes'])}))
        return 0
    if not a.source:
        p.error('a pack zip or a snapshot .json is needed')
    import semantic_snapshot
    if a.source.lower().endswith('.json'):
        snapshot = json.loads(Path(a.source).read_text(encoding='utf-8'))
        if snapshot.get('schema') != semantic_snapshot.SCHEMA:
            p.error(f'{a.source} is not an {semantic_snapshot.SCHEMA} document')
    else:
        if not a.bounds:
            p.error('--bounds WEST SOUTH EAST NORTH is needed with a pack')
        snapshot = semantic_snapshot.take(a.source, a.bounds, a.release, a.planet_version, a.osm_date, a.dem_date, a.layer)
    check = GlbAdapter().check(request_of(snapshot))
    print('capabilities:', json.dumps({'complete': check['complete'], 'partial': [x['feature'] for x in check['partial']],
                                       'unsupported': [x['feature'] for x in check['unsupported']]}))
    if a.check_only:
        print(json.dumps(check, indent=1, ensure_ascii=True))
        return 0
    if not a.out:
        p.error('--out DIR is needed to build')
    report = export(snapshot, a.out, a.name)
    print(json.dumps({'file': report['output']['file'], 'sha256': report['output']['sha256'],
                      'size': report['output']['size'], 'status': report['status']}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
