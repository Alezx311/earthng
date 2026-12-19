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
LAYERS = ('ground', 'buildings', 'props', 'foliage', 'paint')
SOLID = {'ground': True, 'buildings': True, 'props': True, 'foliage': False, 'paint': False}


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
    from shapely.geometry import Point, box as sbox
    square = sbox(-half, -half, half, half)
    for item in f.tagged('building', None, kinds=('areas',)):
        poly = B.footprint(item)
        if poly is None or poly.intersection(square).area < poly.area * 0.5:
            continue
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
    meshes['paint'].merge(st.litter)
    if grid:
        for layer in ('ground', 'paint', 'props'):
            meshes[layer].drape(terrain.at)
        for item in forest:
            x, y, z = item['pos']
            item['pos'] = (x, y, z + float(terrain.at(x, y)))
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
    materials = sorted({m for mesh in list(meshes.values()) + [shapes[k] for k in used]
                        for m, p in mesh.parts.items() if p.tri})
    spawn = spawn_point(st)
    spawn['pos'][2] = float(terrain.at(spawn['pos'][0], spawn['pos'][1]))
    (out / 'index.json').write_text(json.dumps({'files': files, 'forest_shapes': sorted(used), 'materials': materials, 'half': half,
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
