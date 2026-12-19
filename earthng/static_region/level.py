"""The level stage: the geometry's cells as compiled shapes (.cdae), the materials with their maps,
the trees as a Forest, the sky and a spawn point -> levels/<name> and its zip, with a report.

The level is an ordinary BeamNG level: no Lua, no planet, nothing streamed. Map data ©
OpenStreetMap contributors (ODbL); the level's info.json says so.
"""
import hashlib
import json
import math
import shutil
import sys
import time
import uuid
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cdae  # noqa: E402  (earthng/cdae.py: the compiled shape writer of the tile builder)

from scene import load  # noqa: E402
from seasons import WINTER, WINTER_SKIP

TEX_SIZE = {'patina': 1024, 'flux': 1024}
ALPHA = {'salt_stain', 'twig_card', 'damp_streak', 'graffiti_0', 'graffiti_1', 'graffiti_2', 'litter', 'leaf_card', 'needle_card', 'grass_cutout', 'net_cutout', 'cage_cutout', 'grate_cutout', 'rail_rings', 'fence_bars_blue', 'fence_bars_green', 'fence_bars_grey', 'fence_bars_dark'}
TRANSLUCENT = {'shelter_glass': 0.35, 'water_surface': 0.75, 'puddle': 0.8, 'oil_stain': 0.6}
METAL = {'metal_grey': 0.6, 'metal_blue': 0.3, 'metal_green': 0.3, 'metal_dark': 0.4, 'dome_gold': 1.0, 'rail_rings': 0.6, 'door': 0.4, 'iron_cast': 0.6, 'iron_grate': 0.6}

SKY_FALLBACK = [
    {'class': 'ScatterSky', 'name': 'sunsky', 'azimuth': 142, 'elevation': 35, 'brightness': 0.85, 'castShadows': True,
     'shadowDistance': 1200, 'skyBrightness': 26, 'texSize': 2048},
    {'class': 'TimeOfDay', 'name': 'tod', 'position': [0, 0, 0], 'axisTilt': 23.44, 'day': 40, 'dayLength': 1800,
     'latitude': 50.45, 'longitude': 30.52, 'play': False, 'startTime': 0.9, 'time': 0.9, 'version': 2},
    {'class': 'LevelInfo', 'name': 'theLevelInfo', 'canvasClearColor': [0.58, 0.66, 0.76, 255],
     'fogColor': [0.66, 0.71, 0.77, 1], 'fogDensity': 0.0004, 'globalEnviromentMap': 'BNG_Sky_02_cubemap',
     'gravity': -9.81, 'visibleDistance': 2500},
]


def stable_id(*parts):
    return str(uuid.UUID(hashlib.md5('/'.join(map(str, parts)).encode()).hexdigest()))


def engine_meshes(name, arrays):
    """Our arrays -> cdae meshes: v flipped (the engine reads v down), triangles turned clockwise,
    and split so no mesh has more than 65535 vertices."""
    meshes = []
    for material, (pos, nrm, uv, tri) in arrays.items():
        tri = np.asarray(tri)
        start = 0
        while start < len(tri):
            # take triangles until their distinct vertices would pass the limit
            step = len(tri) - start
            while True:
                sel = tri[start:start + step]
                used = np.unique(sel)
                if len(used) <= 65000 or step == 1:
                    break
                step = step // 2
            remap = {int(v): i for i, v in enumerate(used)}
            local = np.vectorize(remap.get)(sel) if len(used) < 2000 else np.searchsorted(used, sel)
            local = local[:, [0, 2, 1]]
            u = uv[used].astype(np.float64).copy()
            u[:, 1] = -u[:, 1]
            meshes.append({'name': f'{name}_{len(meshes)}', 'positions': pos[used].astype(np.float64).ravel().tolist(),
                           'normals': nrm[used].astype(np.float64).ravel().tolist(), 'uvs': u.ravel().tolist(),
                           'parts': [(material, local.ravel().tolist())]})
            start += step
    return meshes


def write(job, run, library, season=None):
    started = time.perf_counter()
    name = job['name'] + (f'_{season}' if season else '')
    remap = WINTER if season == 'winter' else {}
    geo_dir = run / 'work' / 'geometry'
    index = json.loads((geo_dir / 'index.json').read_text(encoding='utf8'))
    made = json.loads((run / 'work' / 'textures' / 'made.json').read_text(encoding='utf8'))
    out = run / ('level' if not season else f'level_{season}')
    if out.exists():
        shutil.rmtree(out)
    root = out / 'levels' / name
    (root / 'art' / 'shapes').mkdir(parents=True)
    (root / 'art' / 'tex').mkdir(parents=True)
    vfs = f'/levels/{name}'
    objects = []
    tris = 0
    for f in index['files']:
        if f['layer'] == 'snow' and season != 'winter':
            continue
        arrays = load(geo_dir / f['file'])
        meshes = engine_meshes(f['file'][:-4], arrays)
        tris += sum(len(m['parts'][0][1]) // 3 for m in meshes)
        target = root / 'art' / 'shapes' / (f['file'][:-4] + '.cdae')
        cdae.write(target, meshes, visible_size=2.0)
        solid = f['solid']
        objects.append({'class': 'TSStatic', '__parent': 'region', 'persistentId': stable_id(name, f['file']),
                        'name': f"sr_{f['file'][:-4]}", 'shapeName': f'{vfs}/art/shapes/{target.name}',
                        'position': [round(f['centre'][0], 3), round(f['centre'][1], 3), 0.0],
                        'collisionType': 'Visible Mesh Final' if solid else 'None',
                        'decalType': 'Visible Mesh Final' if solid and f['layer'] == 'ground' else 'None',
                        'useInstanceRenderData': True})
    # forest: one shape per kind, many placements
    forest = json.loads((geo_dir / 'forest.json').read_text(encoding='utf8'))
    (root / 'art' / 'forest').mkdir(parents=True)
    (root / 'forest').mkdir()
    item_data, lines = {}, {}
    for key in index.get('forest_shapes', []):
        arrays = load(geo_dir / 'forest' / f'{key}.npz')
        target = root / 'art' / 'forest' / f'sr_{key}.cdae'
        cdae.write(target, engine_meshes(key, arrays), visible_size=2.0)
        kind = f'sr_{key}'
        item_data[kind] = {'name': kind, 'internalName': kind, 'class': 'TSForestItemData',
                           'persistentId': stable_id(name, 'forest-type', key), 'shapeFile': f'{vfs}/art/forest/{target.name}',
                           'radius': 1}
    if season == 'winter':
        forest = [i for i in forest if not i['shape'].startswith(WINTER_SKIP)]
    for item in forest:
        kind = f"sr_{item['shape']}"
        c, s = math.cos(item['yaw']), math.sin(item['yaw'])
        lines.setdefault(kind, []).append(json.dumps({
            'ctxid': 0, 'pos': [round(v, 3) for v in item['pos']], 'rotationMatrix': [c, -s, 0, s, c, 0, 0, 0, 1],
            'scale': item['scale'], 'type': kind}))
    (root / 'art' / 'forest' / 'managedItemData.json').write_text(json.dumps(item_data, indent=1), encoding='utf8')
    for kind, rows in lines.items():
        (root / 'forest' / f'{kind}.forest4.json').write_text('\n'.join(rows) + '\n', encoding='utf8')
    # materials
    materials, tex_bytes = {}, 0
    wanted = list(index['materials']) + (list(index.get('materials_extra', [])) if season == 'winter' else [])
    for material in wanted:
        entry = made.get(remap.get(material, material)) or made.get(material)
        stage = {}
        if entry:
            maps = {r: run / v for r, v in entry['maps'].items()}
            for role, slot, suffix in (('color', 'baseColorMap', 'color'), ('normal', 'normalMap', 'normal'),
                                       ('rough', 'roughnessMap', 'data'), ('ao', 'ambientOcclusionMap', 'data')):
                if role not in maps:
                    continue
                img = Image.open(maps[role])
                if role == 'normal':
                    r, g, b = img.convert('RGB').split()
                    img = Image.merge('RGB', (r, g.point(lambda v: 255 - v), b))   # BeamNG reads green down
                if role == 'color' and 'alpha' in maps:
                    img = img.convert('RGB').resize(Image.open(maps['alpha']).size)
                    img.putalpha(Image.open(maps['alpha']).convert('L'))
                file = root / 'art' / 'tex' / f'{material}.{role}.{suffix}.png'
                img.save(file, compress_level=6)
                tex_bytes += file.stat().st_size
                stage[slot] = f'{vfs}/art/tex/{file.name}'
        if material in METAL:
            stage['metallicFactor'] = METAL[material]
        m = {'name': material, 'mapTo': material, 'class': 'Material', 'version': 1.5,
             'persistentId': stable_id(name, 'material', material), 'Stages': [stage, {}, {}, {}]}
        if material in ALPHA or (remap.get(material) == 'twig_card'):
            m.update(alphaTest=True, alphaRef=100, doubleSided=False)
        if remap.get(material) == 'ice':
            stage['baseColorFactor'] = [1, 1, 1, 0.85]
            m.update(translucent=True, translucentBlendOp='LerpAlpha', translucentZWrite=False)
        elif material in TRANSLUCENT:
            stage['baseColorFactor'] = [1, 1, 1, TRANSLUCENT[material]]
            m.update(translucent=True, translucentBlendOp='LerpAlpha', translucentZWrite=False, doubleSided=True)
        if material in ('leaves', 'needles', 'leaf_card', 'needle_card', 'grass_cutout', 'net_cutout', 'cage_cutout'):
            m['doubleSided'] = True
        materials[material] = m
    (root / 'art' / 'main.materials.json').write_text(json.dumps(materials, indent=1, sort_keys=True), encoding='utf8')
    # sky, spawn, groups
    try:
        import build_mod
        sky_src = build_mod.SKY
    except Exception:
        sky_src = SKY_FALLBACK
    lat, lon = job.get('lat'), job.get('lon')
    osm = json.loads((run / 'osm.json').read_text(encoding='utf8'))['frame']
    lat, lon = osm['lat'], osm['lon']
    sky = []
    for obj in sky_src:
        obj = dict(obj, __parent='Sky', persistentId=stable_id(name, 'sky', obj['name']))
        if obj['class'] == 'TimeOfDay':
            obj.update(latitude=lat, longitude=lon, startTime=0.9, time=0.9)
        if obj['class'] == 'LevelInfo':
            obj.update(visibleDistance=2500)
        sky.append(obj)
    spawn = index['spawn']
    h = math.radians(spawn['heading'] - 90)
    top = [{'class': 'SimGroup', '__parent': 'MissionGroup', 'name': 'Sky', 'persistentId': stable_id(name, 'Sky')},
           {'class': 'SimGroup', '__parent': 'MissionGroup', 'name': 'region', 'persistentId': stable_id(name, 'region')},
           {'class': 'SpawnSphere', '__parent': 'MissionGroup', 'name': 'spawn_default', 'dataBlock': 'SpawnSphereMarker',
            'persistentId': stable_id(name, 'spawn'), 'position': [round(spawn['pos'][0], 2), round(spawn['pos'][1], 2), round(spawn['pos'][2] + 0.8, 2)],
            'rotationMatrix': [math.cos(h), -math.sin(h), 0, math.sin(h), math.cos(h), 0, 0, 0, 1], 'radius': 2},
           {'class': 'Forest', '__parent': 'MissionGroup', 'name': 'theForest', 'persistentId': stable_id(name, 'forest'),
            'lodReflectScalar': 2},
           # a big plane under everything, so nothing falls through a gap at the edge
           ]
    # the AI's road graph: an invisible decal road along each road's centre line (BeamNG builds its
    # navigation graph from DecalRoads that are drivable; road_invisible is the game's own material)
    roads_file = geo_dir / 'roads.json'
    if roads_file.exists():
        for k, road in enumerate(json.loads(roads_file.read_text(encoding='utf8'))):
            nodes = [[p[0], p[1], p[2], road['width']] for p in road['pts']]
            if len(nodes) < 2:
                continue
            objects.append({'class': 'DecalRoad', '__parent': 'region', 'persistentId': stable_id(name, 'road', k),
                            'name': f'sr_road_{k}', 'material': 'road_invisible', 'drivability': 1,
                            'oneWay': bool(road['oneway']), 'improvedSpline': True, 'overObjects': True,
                            'autoLanes': True, 'textureLength': 5, 'breakAngle': 3, 'renderPriority': 9,
                            'distanceFade': [1000, 1000], 'nodes': nodes, 'position': nodes[0][:3]})
    main = root / 'main'
    (main / 'MissionGroup' / 'Sky').mkdir(parents=True)
    (main / 'MissionGroup' / 'region').mkdir()
    (main / 'items.level.json').write_text(json.dumps({'class': 'SimGroup', 'name': 'MissionGroup',
                                                       'persistentId': stable_id(name, 'MissionGroup')}) + '\n', encoding='utf8')
    (main / 'MissionGroup' / 'items.level.json').write_text(''.join(json.dumps(o) + '\n' for o in top), encoding='utf8')
    (main / 'MissionGroup' / 'Sky' / 'items.level.json').write_text(''.join(json.dumps(o) + '\n' for o in sky), encoding='utf8')
    (main / 'MissionGroup' / 'region' / 'items.level.json').write_text(''.join(json.dumps(o) + '\n' for o in objects),
                                                                        encoding='utf8')
    size = job['size']
    title = job.get('title', name) + (' (winter)' if season == 'winter' else '')
    paths_file = geo_dir / 'footpaths.json'
    if paths_file.exists():
        shutil.copyfile(paths_file, root / 'earthng_footpaths.json')
    (root / 'info.json').write_text(json.dumps({
        'title': title, 'authors': 'EarthNG', 'description': f'{title}. A static level of a real place, made by '
        'EarthNG. Map data © OpenStreetMap contributors (ODbL).', 'defaultSpawnPointName': 'spawn_default',
        'size': [size, size], 'previews': ['preview.jpg'],
        'spawnPoints': [{'name': title, 'objectname': 'spawn_default', 'preview': 'preview.jpg'}]},
        ensure_ascii=False, indent=2), encoding='utf8')
    preview = run / 'preview_top.png'
    if preview.exists():
        Image.open(preview).convert('RGB').resize((512, 512)).save(root / 'preview.jpg', quality=85)
    (root / 'earthng.json').write_text(json.dumps({'schema': 'earthng-static-region-v0', 'lat': lat, 'lon': lon,
                                                   'size': size, 'made': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                                   'osm_fetched': json.loads((run / 'osm.json').read_text(encoding='utf8')).get('fetched')},
                                                  indent=1), encoding='utf8')
    archive = run / f'earthng_static_{name}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted((out / 'levels').rglob('*')):
            if path.is_file():
                how = zipfile.ZIP_STORED if path.suffix.lower() in ('.png', '.jpg', '.dds') else zipfile.ZIP_DEFLATED
                z.write(path, path.relative_to(out).as_posix(), compress_type=how)

    def mb(p):
        return round(sum(x.stat().st_size for x in p.rglob('*') if x.is_file()) / 1e6, 1)
    report = {'objects': len(objects), 'forest_items': len(forest), 'forest_kinds': len(item_data),
              'materials': len(materials), 'triangles_static': tris, 'shapes_mb': mb(root / 'art' / 'shapes'),
              'forest_mb': mb(root / 'art' / 'forest'), 'textures_mb': round(tex_bytes / 1e6, 1), 'folder_mb': mb(root),
              'zip_mb': round(archive.stat().st_size / 1e6, 1), 'zip': str(archive),
              'seconds': round(time.perf_counter() - started, 1)}
    print(json.dumps(report, indent=1))
    return report
