"""The geometry stage: OSM of the square -> meshes by layer, cut into 250 m cells, saved as .npz.

Layers: ground (roads, pavements, kerbs, yards: solid), buildings (solid), props (lamps, poles,
fences, benches: solid), foliage (crowns and bushes: drawn only), paint (road markings: drawn only).
"""
import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import buildings as B
import geo
import kit
from mesh import Mesh
from streets import Streets

CELL = 250.0
LAYERS = ('ground', 'buildings', 'props', 'foliage', 'paint', 'water', 'snow')
SOLID = {'ground': True, 'buildings': True, 'props': True, 'foliage': False, 'paint': False, 'water': False, 'snow': True}


def build(job, run):
    started = time.perf_counter()
    data = json.loads((run / 'osm.json').read_text(encoding='utf8'))
    f = geo.Features(data)
    half = job['size'] / 2
    rng = np.random.default_rng(job.get('seed', 20261219))
    meshes = {k: Mesh() for k in LAYERS}
    report = {}
    import dem
    try:
        terrain = dem.Ground(f.frame, half, run.parent.parent / 'dem') if job.get('relief', True) else dem.Flat()
        report['relief'] = {'source': 'Terrarium z15' if job.get('relief', True) else 'flat',
                            'base_m': round(terrain.base, 1), 'span_m': round(terrain.span, 1)}
    except Exception as error:
        print(f'relief: none ({error}); the ground is flat')
        terrain = dem.Flat()
        report['relief'] = {'source': f'flat ({error})'}
    grid = 8.0 if terrain.span > 0.5 else None
    st = Streets(f, half, rng)
    # buildings: those whose footprint is mostly inside the square
    entrances_by_building = {}
    entrances = [p for p in f.points if p['tags'].get('entrance') or p['tags'].get('door')]
    shop_points = [p for p in f.points if p['tags'].get('shop') or p['tags'].get('amenity') in
                   ('pharmacy', 'cafe', 'restaurant', 'bank', 'atm', 'post_office', 'clinic', 'dentist', 'pub', 'fast_food')]
    rows, polys = [], []
    from shapely.geometry import Point, Polygon, box as sbox
    square = sbox(-half, -half, half, half)
    parts = [i for i in f.tagged('building:part', None, kinds=('areas',)) if 'building' not in i['tags']]
    part_polys = [p for p in (B.footprint(i) for i in parts) if p is not None]
    for item in list(f.tagged('building', None, kinds=('areas',))) + parts:
        is_part = 'building' not in item['tags']
        if is_part:
            item['tags'] = dict(item['tags'], building=item['tags'].get('building:part', 'yes'))
        poly = B.footprint(item)
        if poly is None or poly.intersection(square).area < poly.area * 0.5:
            continue
        if not is_part and part_polys:
            covered = sum(poly.intersection(q).area for q in part_polys if q.intersects(poly))
            if covered > poly.area * 0.5:
                continue        # its parts draw it (Simple 3D Buildings)
        near = [e['xy'] for e in entrances if poly.exterior.distance(Point(e['xy'])) < 1.5]
        shops = [s_['xy'] for s_ in shop_points if poly.buffer(3).contains(Point(s_['xy']))][:6]
        row = B.build(item, meshes['buildings'], rng, entrances=near, ground=terrain.at if grid else None, shops=shops)
        if row:
            rows.append(row)
            polys.append(poly)
            entrances_by_building[item['id']] = near
    st.set_buildings(polys)
    report['buildings'] = summary(rows)
    st.surfaces(meshes['ground'], report, grid=grid)
    st.markings(meshes['paint'])
    entrance_points = [p for near in entrances_by_building.values() for p in near]
    if not entrance_points:
        # no mapped entrances: the middle of the street side of each tall block
        for poly, row in zip(polys, rows):
            if row['type'] in ('panel9', 'tower16', 'brick5') and poly.area > 300:
                c = poly.exterior.interpolate(poly.exterior.project(poly.centroid))
                entrance_points.append((c.x, c.y))
    forest = []
    st.furniture(meshes['props'], forest, report, entrance_points)
    import details
    counts = report['furniture']

    def count(k, n=1):
        counts[k] = counts.get(k, 0) + n
    ground_fn = terrain.at
    details.roads(st, f, meshes['paint'], meshes['props'], count)
    details.steps(st, f, meshes['props'], count, ground_fn)
    details.barriers(st, f, meshes['props'], count)
    details.yards(st, f, meshes['props'], forest, count, entrance_points, polys, rows)
    details.walls(st, f, meshes['buildings'], count, polys, rows, entrance_points, ground_fn)
    details.house_numbers(st, f, meshes['buildings'], count, polys, ground_fn)
    details.power(st, f, meshes['props'], count)
    details.trolley(st, f, meshes['props'], count)
    details.signs(st, f, meshes['props'], count)
    details.kiosks(st, f, meshes['props'], count)
    details.bins_near(st, f, meshes['props'], count)
    details.cables(st, meshes['buildings'], count, polys, rows, ground_fn)
    water = details.water(st, f, meshes['ground'], count, ground_fn)
    details.puddles(st, f, meshes['paint'], count)
    sites = [i['xy'] if isinstance(i['xy'][0], (int, float)) else Polygon(i['xy']).centroid.coords[0]
             for i in f.tagged('amenity', ('waste_disposal', 'recycling'), kinds=('points', 'areas'))]
    details.junk(st, meshes['props'], count, sites)
    import details2
    details2.ground_scatter(st, f, forest, count)
    details2.roads2(st, f, meshes['paint'], meshes['props'], count)
    details2.buildings2(st, f, meshes['buildings'], meshes['props'], count, polys, rows, ground_fn, entrance_points)
    details2.yards2(st, f, meshes['props'], forest, count, polys, rows)
    details2.street2(st, f, meshes['props'], meshes['paint'], count, polys, rows)
    import details3
    details3.roofs3(st, f, meshes['buildings'], polys, rows, ground_fn, count)
    details3.facades3(st, meshes['buildings'], polys, rows, ground_fn, count)
    details3.murals(st, f, meshes['buildings'], polys, rows, ground_fn, count)
    details3.monuments(st, f, meshes['props'], count)
    report['landmarks'] = details3.landmarks(f, count)
    details3.street3(st, f, meshes['props'], meshes['paint'], forest, count, polys, rows, entrance_points, job)
    winter = 'winter' in job.get('variants', [])
    if winter:
        details3.winter(st, f, meshes['snow'], count, polys, entrance_points)
    meshes['paint'].merge(st.litter)
    for w in water:
        meshes['water'].flat('water_surface', w['poly'], w['z'], tile=8.0)
    if water:
        import shapely
        wet = __import__('shapely.ops', fromlist=['unary_union']).unary_union([w['poly'].buffer(1.0) for w in water])
        keep = ~shapely.contains_xy(wet, np.array([i['pos'][0] for i in forest]), np.array([i['pos'][1] for i in forest])) \
            if forest else []
        forest[:] = [i for i, k in zip(forest, keep) if k]
    if grid:
        shaped = Shaped(terrain, st, water)
        for layer in ('ground', 'paint', 'props', 'snow'):
            meshes[layer].drape(shaped.at)
        shaped.beds(meshes['ground'])
        for item in forest:
            x, y, z = item['pos']
            item['pos'] = (x, y, z + float(shaped.at(np.array([x]), np.array([y]))[0]))
    out = run / 'work' / 'geometry'
    out.mkdir(parents=True, exist_ok=True)
    files = []
    tris = {}
    for layer, mesh in meshes.items():
        tris[layer] = mesh.triangles()
        for cell, arrays in cut(mesh, half).items():
            name = f'{layer}_{cell[0]}_{cell[1]}'
            save(out / f'{name}.npz', arrays)
            files.append({'file': f'{name}.npz', 'layer': layer, 'cell': cell, 'solid': SOLID[layer],
                          'centre': [(cell[0] + 0.5) * CELL - half, (cell[1] + 0.5) * CELL - half]})
    # the forest: each kind of tree or bush once, placed many times (instanced by the engine)
    shapes = {}
    for k in kit.TREE_HEIGHT:
        for seed in range(kit.TREE_SEEDS):
            shapes[f'tree_{k}_{seed}'] = kit.tree(k, kit.TREE_HEIGHT[k], seed)
    for seed in range(4):
        shapes[f'bush_{seed}'] = kit.bush(seed)
    for seed in range(3):
        shapes[f'tuft_{seed}'] = kit.tuft(seed)
        shapes[f'stone_{seed}'] = kit.stone(seed)
        shapes[f'branch_{seed}'] = kit.branch(seed)
    shapes['stump_0'] = kit.stump(0)
    for seed in range(2):
        shapes[f'leafpile_{seed}'] = kit.leaf_pile(seed)
    shapes['leafbags_0'] = kit.leaf_bags(3)
    (out / 'forest').mkdir(exist_ok=True)
    used = {item['shape'] for item in forest}
    forest_tris = 0
    for key, mesh in shapes.items():
        if key not in used:
            continue
        save(out / 'forest' / f'{key}.npz', mesh.arrays())
    for item in forest:
        forest_tris += shapes[item['shape']].triangles()
    (out / 'forest.json').write_text(json.dumps(forest), encoding='utf8')
    tris['forest (instanced)'] = forest_tris
    materials = sorted({m for layer, mesh in list(meshes.items()) + [('forest', shapes[k]) for k in used]
                        if layer != 'snow' for m, p in mesh.parts.items() if p.tri})
    extra = []
    if winter:
        from seasons import WINTER as _winter
        extra = sorted(({m for m, p in meshes['snow'].parts.items() if p.tri} | set(_winter.values())) - set(materials))
    (out / 'footpaths.json').write_text(json.dumps(details3.footpaths(st, terrain.at)), encoding='utf8')
    (out / 'roads.json').write_text(json.dumps(nav_roads(st, terrain.at)), encoding='utf8')
    spawn = spawn_point(st)
    spawn['pos'][2] = float(terrain.at(spawn['pos'][0], spawn['pos'][1]))
    (out / 'index.json').write_text(json.dumps({'files': files, 'forest_shapes': sorted(used), 'materials': materials, 'materials_extra': extra, 'half': half,
                                                 'spawn': spawn}, indent=1), encoding='utf8')
    top_view(f, st, polys, rows, half, run / 'preview_top.png')
    report.update(triangles=tris, total_triangles=sum(tris.values()), materials=materials, files=len(files),
                  seconds=round(time.perf_counter() - started, 1))
    print(json.dumps({k: v for k, v in report.items() if k != 'materials'}, indent=1, ensure_ascii=False))
    return report


def save(path, arrays):
    pack = {}
    for k, (material, (pos, nrm, uv, tri)) in enumerate(arrays.items()):
        pack[f'm{k}_name'] = np.array(material)
        pack[f'm{k}_pos'], pack[f'm{k}_nrm'], pack[f'm{k}_uv'], pack[f'm{k}_tri'] = pos, nrm, uv, tri.astype(np.int32)
    np.savez_compressed(path, **pack)


def load(path):
    data = np.load(path)
    out, k = {}, 0
    while f'm{k}_name' in data:
        out[str(data[f'm{k}_name'])] = (data[f'm{k}_pos'], data[f'm{k}_nrm'], data[f'm{k}_uv'], data[f'm{k}_tri'])
        k += 1
    return out


def summary(rows):
    by = {}
    for r in rows:
        b = by.setdefault(r['type'], {'count': 0, 'triangles': 0, 'max_levels': 0})
        b['count'] += 1
        b['triangles'] += r['triangles']
        b['max_levels'] = max(b['max_levels'], r['levels'])
    return {'count': len(rows), 'by_type': by}


def cut(mesh, half):
    """{(i, j): {material: arrays}}: each triangle goes to the cell of its centre; vertices are
    shifted so a cell's shape sits round its own centre (the level places it there)."""
    out = {}
    n = int(math.ceil(2 * half / CELL))
    for material, (pos, nrm, uv, tri) in mesh.arrays().items():
        centres = pos[tri].mean(axis=1)
        ci = np.clip(((centres[:, 0] + half) // CELL).astype(int), 0, n - 1)
        cj = np.clip(((centres[:, 1] + half) // CELL).astype(int), 0, n - 1)
        for i in range(n):
            for j in range(n):
                sel = tri[(ci == i) & (cj == j)]
                if not len(sel):
                    continue
                used, inverse = np.unique(sel.ravel(), return_inverse=True)
                c = np.array([(i + 0.5) * CELL - half, (j + 0.5) * CELL - half, 0.0], dtype=np.float32)
                out.setdefault((i, j), {})[material] = (pos[used] - c, nrm[used], uv[used], inverse.reshape(-1, 3))
    return out


class Shaped:
    """The ground as the level shows it: the DEM, with each road level across (its height that of
    its centre line, so it sits on a little embankment or in a cutting), the change blended over
    the next 6 m, a few centimetres of bumps on lawns and yards, and lake beds dug in."""

    def __init__(self, terrain, st, water, cell=8.0):
        import shapely
        from streets import lines_of
        self.t, self.st, self.water, self.cell = terrain, st, water, cell
        pts = []
        for geom, tags, w in st.roads:
            for seg in lines_of(geom.intersection(st.square.buffer(20))):
                n = max(2, int(seg.length / 2) + 1)
                for k in range(n):
                    p = seg.interpolate(k / (n - 1), normalized=True)
                    pts.append((p.x, p.y, w / 2))
        self.p = np.array(pts) if pts else np.zeros((0, 3))
        self.h = terrain.at(self.p[:, 0], self.p[:, 1]) if len(pts) else np.zeros(0)
        try:
            from scipy.spatial import cKDTree
            self.tree = cKDTree(self.p[:, :2]) if len(self.p) else None
        except ImportError:
            self.tree = None
        self.grid = {}
        for i, (x, y, _) in enumerate(self.p):
            self.grid.setdefault((int(x // cell), int(y // cell)), []).append(i)
        self.lawn = st.square.difference(st.carriage.buffer(3)).difference(st.pavement.buffer(1))
        shapely.prepare(self.lawn)

    def at(self, x, y):
        import shapely
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        dem = self.t.at(x, y)
        out = dem.copy()
        if len(self.p) and self.tree is not None:
            bd, best_all = self.tree.query(np.column_stack([x, y]), k=1)
            d = bd - self.p[best_all, 2]
            k = np.clip((10.0 - d) / 6.0, 0, 1)
            k = k * k * (3 - 2 * k)
            out = dem * (1 - k) + self.h[best_all] * k
        elif len(self.p):
            cx, cy = np.floor(x / self.cell).astype(int), np.floor(y / self.cell).astype(int)
            for i in range(len(x)):
                best, bd = -1, 1e18
                for gx in (cx[i] - 1, cx[i], cx[i] + 1):
                    for gy in (cy[i] - 1, cy[i], cy[i] + 1):
                        for j in self.grid.get((gx, gy), ()):
                            d = (self.p[j, 0] - x[i]) ** 2 + (self.p[j, 1] - y[i]) ** 2
                            if d < bd:
                                best, bd = j, d
                if best < 0:
                    continue
                d = math.sqrt(bd) - self.p[best, 2]          # metres past the road's edge
                if d <= 4.0:
                    k = 1.0
                elif d < 10.0:
                    k = (10.0 - d) / 6.0
                    k = k * k * (3 - 2 * k)
                else:
                    continue
                out[i] = dem[i] * (1 - k) + self.h[best] * k
        bumps = (np.sin(x * 0.37 + np.cos(y * 0.23) * 2) * np.cos(y * 0.41 + np.sin(x * 0.19) * 2)) * 0.08
        inside = shapely.contains_xy(self.lawn, x, y)
        return out + np.where(inside, bumps, 0.0)

    def beds(self, mesh):
        """Dig the ground down under lakes (after the drape: their surface is at an absolute height)."""
        import shapely
        for w in self.water:
            for part in mesh.parts.values():
                for a in part.pos:
                    inside = shapely.contains_xy(w['poly'].buffer(-1.0), a[:, 0], a[:, 1])
                    a[inside, 2] = np.minimum(a[inside, 2], w['z'] - 1.2)


def nav_roads(st, ground):
    """Road centre lines for the level's AI graph: points (x, y, z) every ~10 m, width, one way."""
    out = []
    from streets import lines_of
    for geom, tags, w in st.roads:
        if tags.get('highway') in ('track',) or tags.get('service') in ('parking_aisle',):
            continue
        for seg in lines_of(geom.intersection(st.square.buffer(-1))):
            n = max(2, int(seg.length / 10) + 1)
            pts = [seg.interpolate(k / (n - 1), normalized=True) for k in range(n)]
            out.append({'pts': [[round(p.x, 2), round(p.y, 2), round(float(ground(p.x, p.y)) + 0.05, 2)] for p in pts],
                        'width': round(w, 1), 'oneway': tags.get('oneway') == 'yes', 'kind': tags.get('highway')})
    return out


def spawn_point(st):
    """On the carriageway of the street the job names, nearest the centre; else any road."""
    from shapely.geometry import Point
    best = None
    for geom, tags, w in st.roads:
        d = geom.distance(Point(0, 0))
        if best is None or d < best[0]:
            q = geom.interpolate(geom.project(Point(0, 0)))
            a, b = geom.interpolate(max(0, geom.project(q) - 1)), geom.interpolate(min(geom.length, geom.project(q) + 1))
            best = (d, [q.x - math.sin(math.atan2(b.y - a.y, b.x - a.x)) * w / 4,
                        q.y + math.cos(math.atan2(b.y - a.y, b.x - a.x)) * w / 4, 0.0],
                    math.degrees(math.atan2(b.y - a.y, b.x - a.x)))
    return {'pos': best[1], 'heading': best[2]} if best else {'pos': [0, 0, 0], 'heading': 0}


def top_view(f, st, polys, rows, half, path, px=1600):
    """A map of what was built, for a look without the game."""
    s = px / (2 * half)
    img = Image.new('RGB', (px, px), (96, 132, 78))
    d = ImageDraw.Draw(img)

    def xy(p):
        return (p[0] + half) * s, (half - p[1]) * s

    def fill(geom, colour):
        for g in getattr(geom, 'geoms', [geom]):
            if g.geom_type != 'Polygon' or g.is_empty:
                continue
            d.polygon([xy(p) for p in g.exterior.coords], fill=colour)
            for hole in g.interiors:
                d.polygon([xy(p) for p in hole.coords], fill=(96, 132, 78))
    fill(st.verge, (110, 150, 85))
    fill(st.carriage, (60, 60, 64))
    fill(st.pavement, (150, 146, 140))
    colours = {'tower16': (214, 196, 160), 'panel9': (205, 205, 200), 'brick5': (176, 110, 80), 'modern': (190, 170, 150),
               'pavilion': (90, 60, 45), 'mall': (210, 90, 50), 'garage': (140, 140, 150), 'house': (200, 180, 150),
               'church': (230, 200, 90), 'service': (170, 170, 160)}
    for poly, row in zip(polys, rows):
        fill(poly, colours.get(row['type'], (200, 200, 200)))
    img.save(path)
