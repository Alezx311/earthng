"""EarthNG's asset registry: where each piece of art comes from and where it may go.

    python earthng/asset_registry.py scan [--out earthng/asset_registry.json]
    python earthng/asset_registry.py check ARTIFACT --channel web|beamng-pack|beamng-planet [--strict]

`scan` rebuilds earthng/asset_registry.json (schema earthng-asset-registry-v1) from what exists:
the Kyiv street objects in mod/art/shapes/earthng/kyiv3d (recipes in kyiv3d_assets.py, provenance.json),
the fal manifests (data/textures/{own,house,kit,street}, data/fal/{traffic,pin}), the CC0 library
(data/textures/manifest.json), the FoliMesh log and recipes (data/folimesh, earthng/flora/*.json,
addons.json) and the families EarthNG draws in code. A file's sha256 is recorded when the file is here;
a fal step with no seed, request id or reference makes its entry `provenance: "incomplete"`. Large
families keep one compact line per member and a digest of their files instead of every hash.

`check` reads a ZIP, a folder or a JSON index (the web preview-assets index) and rejects, with the
chain that leads to it:

- a reference to the stock game's VFS (stock levels, /art/shapes/ outside EarthNG's, /assets/,
  /vehicles/, /core/) in .json/.dae/.cdae/.prefab/.lua/.forest4.json, and a material definition or
  Collada material that is neither EarthNG's nor registered (policy.stock in the registry);
- an art file that no registry entry allows in the channel (unknown provenance);
- FoliMesh models in the web channel, and FoliMesh Collada (.dae) anywhere (licence 4(b)).

Exit code 0 when nothing is rejected, 1 otherwise, 2 for a usage error.
"""
import argparse
import ast
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REGISTRY = HERE / 'asset_registry.json'
SCHEMA = 'earthng-asset-registry-v1'
PREVIEW_SCHEMA = 'earthng-preview-assets-v1'
ALL = ['beamng-pack', 'beamng-planet', 'web']
GAME = ['beamng-pack', 'beamng-planet']

CHANNELS = {
    'web': {'title': 'earthng.com and its storage: browser preview, tiles, atlases, models',
            'stock': 'forbid', 'folimesh': 'forbid'},
    'beamng-pack': {'title': 'a new BeamNG ZIP: static level, region or edits pack, flora pack',
                    'stock': 'forbid', 'folimesh': 'allow'},
    'beamng-planet': {'title': "the planet ZIP: stock art named by VFS path in the player's game (AGENTS.md)",
                      'stock': 'runtime-reference', 'folimesh': 'allow'},
}
# stock levels named even when the release does not name them now
BASE_LEVELS = ['automation_test_track', 'cliff', 'derby', 'driver_training', 'east_coast_usa', 'gridmap',
               'gridmap_v2', 'hirochi_raceway', 'industrial', 'italy', 'johnson_valley', 'jungle_rock_island',
               'small_island', 'smallgrid', 'utah', 'west_coast_usa']
POLICY = {
    'artExtensions': ['.basis', '.cdae', '.dae', '.dds', '.dts', '.fbx', '.glb', '.gltf', '.jpeg', '.jpg', '.ktx2',
                      '.obj', '.png', '.ter', '.tga', '.webp'],
    'scanExtensions': ['.cs', '.dae', '.jbeam', '.json', '.lua', '.pc', '.prefab'],
    'binaryScanExtensions': ['.cdae'],
    'equivalentExtensions': [['.cdae', '.dae'], ['.dds', '.jpg', '.png']],
    'relocations': [r'^levels/[^/]+/art/planet/(.+)$'],
    'ownMaterialPatterns': ['^e2r', '^earthng'],
    'stock': {
        'prefixes': ['/art/', '/assets/', '/core/', '/levels/', '/vehicles/'],
        'ownPrefixes': ['/art/shapes/earthng/', '/e2r_stream/', '/earthng/', '/levels/e2r_', '/temp/e2r_',
                        '/vehicles/e2r_'],
        'materialPatterns': ['^(m|t|s)_', '^(eca|ita|italy|jri|jv|utah|wca|wcu)_', '^tree_', '^(defaultskycubemap)$'],
    },
}
FOLIMESH_FORBID = ['.dae', '.fbx', '.glb', '.gltf', '.obj']
FAL_REFERENCE_KEYS = ('image_url', 'image_urls', 'model_url', 'input_image_url')


# ---------------------------------------------------------------- helpers

def sha256(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def digest(paths, base):
    """A short digest over files (relative name and sha256): changes when any of them changes."""
    rows = sorted(f'{p.relative_to(base).as_posix()}:{file_sha(p)}' for p in paths if p.is_file())
    return (sha256('\n'.join(rows).encode())[:16], len(rows)) if rows else (None, 0)


def jsonl(path):
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding='utf8').splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def module_literal(path, name):
    """A literal top-level assignment of a module, read without importing it."""
    if not path.is_file():
        return None
    for node in ast.parse(path.read_text(encoding='utf8')).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


def latest_version(folder):
    if not folder.is_dir():
        return None
    versions = [p for p in folder.iterdir() if p.is_dir() and p.name.isdigit()]
    return max(versions, key=lambda p: int(p.name)) if versions else None


def glob_regex(pattern):
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith('**', i):
            out.append('.*')
            i += 2
            continue
        out.append('[^/]*' if c == '*' else '[^/]' if c == '?' else re.escape(c))
        i += 1
    return re.compile('^' + ''.join(out) + '$', re.I)


def literal_len(pattern):
    return len(re.sub(r'[*?]', '', pattern))


# ---------------------------------------------------------------- scan

def fal_steps(rows, name):
    """The accepted call of each endpoint for one name (the last one), in order: [step]."""
    last = {}
    for row in rows:
        if row.get('name') == name:
            last[row.get('endpoint')] = row
    steps = []
    for row in sorted(last.values(), key=lambda r: (r.get('t') or '', r.get('endpoint') or '')):
        inputs = row.get('input') or {}
        seed = row.get('seed') if row.get('seed') is not None else inputs.get('seed')
        ref = None
        for key in FAL_REFERENCE_KEYS:
            if inputs.get(key):
                ref = 'upstream:' + key
        steps.append({'endpoint': row.get('endpoint'), 'requestId': row.get('request_id'), 'seed': seed,
                      'reference': ref or 'prompt'})
    return steps, sum(1 for r in rows if r.get('name') == name)


def link_references(steps):
    """An image-conditioned step's reference is the previous step's request."""
    for k, step in enumerate(steps):
        if step['reference'].startswith('upstream:'):
            step['reference'] = 'previous-step' if k and steps[k - 1]['requestId'] else None
    return steps


def complete(steps):
    return bool(steps) and all(s['endpoint'] and s['requestId'] and s['seed'] is not None and s['reference']
                               for s in steps)


def kyiv3d(root):
    base = root / 'mod/art/shapes/earthng/kyiv3d'
    recipes = module_literal(root / 'earthng/kyiv3d_assets.py', 'ASSETS') or {}
    prov = {}
    if (base / 'provenance.json').is_file():
        prov = json.loads((base / 'provenance.json').read_text(encoding='utf8'))
    assets = {}
    for name in sorted(set(recipes) | {p.name for p in base.iterdir() if p.is_dir()} if base.is_dir() else recipes):
        folder, recipe = base / name, recipes.get(name, {})
        record = (prov.get('assets') or {}).get(name, {})
        steps = []
        for k, step in enumerate(record.get('steps', [])):
            inputs = step.get('input') or {}
            seed = step.get('seed') if step.get('seed') is not None else inputs.get('seed')
            ref = 'prompt'
            if any(key in inputs for key in FAL_REFERENCE_KEYS):
                ref = (f"{name}.png sha256:{record['png_sha256']}" if record.get('png_sha256')
                       else f"request:{record['steps'][k - 1].get('request_id')}" if k else None)
            steps.append({'endpoint': step.get('endpoint'), 'requestId': step.get('request_id'), 'seed': seed,
                          'reference': ref})
        mesh = json.loads((folder / 'mesh.json').read_text(encoding='utf8')) if (folder / 'mesh.json').is_file() else {}
        mats = json.loads((folder / 'main.materials.json').read_text(encoding='utf8')) \
            if (folder / 'main.materials.json').is_file() else {}
        files = [{'path': p.relative_to(root / 'mod').as_posix(), 'sha256': file_sha(p), 'bytes': p.stat().st_size}
                 for p in sorted(folder.iterdir()) if p.is_file()] if folder.is_dir() else []
        bounds = mesh.get('bounds')
        pivot = None
        if bounds:
            (x0, y0, z0), (x1, y1, _) = bounds
            pivot = 'base-centre' if abs(z0) < 1e-6 and abs(x0 + x1) < 1e-3 and abs(y0 + y1) < 1e-3 else 'other'
        built = bool(mesh)
        assets[f'kyiv3d/{name}'] = {
            'family': 'kyiv3d', 'origin': 'fal', 'status': 'built' if built else 'recipe-only',
            'title': f'Kyiv street object: {name} (regional artistic reconstruction)',
            'channels': ALL if built else [],
            'provenance': 'complete' if built and complete(steps) and mesh.get('source_sha256') else 'incomplete',
            'source': {'recipe': 'earthng/kyiv3d_assets.py', 'converter': 'earthng/fal_mesh.py',
                       'recipeSeed': recipe.get('seed'), 'sourceSha256': mesh.get('source_sha256'),
                       'evidence': prov.get('evidence')},
            'steps': steps,
            'files': files,
            'outputs': [f'art/shapes/earthng/kyiv3d/{name}/**'] if built else [],
            'geometry': {'size': mesh.get('size') or recipe.get('size'), 'bounds': bounds, 'pivot': pivot,
                         'units': 'm', 'yawDegrees': mesh.get('yaw_degrees'), 'vertices': mesh.get('vertices'),
                         'triangles': mesh.get('triangles')},
            'materials': sorted(mats),
            'lod': 'single mesh, no LOD chain' if built else None,
            'collision': mesh.get('collision'),
        }
    return assets


FAL_TEXTURES = (
    # id, manifest folder, recipe module, title, library folder of the members (or None)
    ('own-textures', 'data/textures/own', 'earthng/own_art.py', "EarthNG's own surfaces (PATINA)", 'data/textures'),
    ('house-textures', 'data/textures/house', 'earthng/house_art.py', 'House walls, roofs and window sheets',
     'data/textures'),
    ('kit-textures', 'data/textures/kit', 'earthng/kit_art.py', 'Facade kit: bands, windows, doors, cladding', None),
    ('street-textures', 'data/textures/street', 'earthng/street_art.py', 'Sidewalk surfaces', None),
    ('pin-materials', 'data/fal/pin/mat', 'earthng/pin_art.py', 'Monument materials (PATINA)', None),
    ('pin-sheets', 'data/fal/pin/sheet', 'earthng/pin_art.py', 'Monument reference sheets', None),
)


def _texture_path(root, folder, filename):
    """A shared cache can record the absolute path of the worktree that made it."""
    path = Path(filename)
    if '..' in path.parts:
        return None
    if path.is_relative_to(root):
        return path
    for parent in path.parents:
        if parent.match(folder):
            return root / folder / path.relative_to(parent)
    if not path.is_absolute():
        return root / folder / path
    return None


def fal_texture_family(root, fid, folder, recipe, title, library):
    rows = jsonl(root / folder / 'fal_manifest.jsonl')
    names = sorted({r.get('name') for r in rows if r.get('name')})
    members, paths, incomplete = {}, [], 0
    for name in names:
        steps, attempts = fal_steps(rows, name)
        steps = link_references(steps)
        ok = complete(steps)
        incomplete += not ok
        members[name] = {'steps': [[s['endpoint'], s['seed'], s['requestId'], s['reference']] for s in steps],
                         **({'attempts': attempts} if attempts > len(steps) else {}),
                         **({} if ok else {'provenance': 'incomplete'})}
        for row in rows:
            if row.get('name') == name:
                for filename in row.get('files') or []:
                    path = _texture_path(root, folder, filename)
                    if path is not None:
                        paths.append(path)
        if library and (root / library / name).is_dir():
            paths += list((root / library / name).iterdir())
    d, n = digest([p for p in paths if p.exists()], root) if paths else (None, 0)
    return {'family': fid, 'origin': 'fal', 'title': title, 'channels': ALL,
            'provenance': 'complete' if members and not incomplete else 'incomplete',
            'source': {'recipe': recipe, 'manifest': folder + '/fal_manifest.jsonl', 'terms': 'https://fal.ai/legal/terms-of-service'},
            **({'library': library} if library else {}),
            'memberFormat': ['endpoint', 'seed', 'requestId', 'reference'],
            'members': members, 'incompleteMembers': incomplete, 'filesDigest': d, 'fileCount': n,
            'outputs': []}


def fal_models(root):
    """Traffic and monument models: one entry each, with their chain of fal calls."""
    assets = {}
    traffic = latest_version(root / 'data/traffic-art')
    rows = jsonl(root / 'data/fal/traffic/img/fal_manifest.jsonl') + jsonl(root / 'data/fal/traffic/mesh/fal_manifest.jsonl')
    for rig in sorted((root / 'data/fal/traffic/rig').glob('*/fal_manifest.jsonl')):
        rows += jsonl(rig)
    models = json.loads((traffic / 'models.json').read_text(encoding='utf8')) if traffic else {}
    for kind in ('cars', 'peds'):
        for m in models.get(kind, []):
            name = m['name']
            steps, _ = fal_steps(rows, name)
            steps = link_references(steps)
            files = [p for p in (traffic / 'art').rglob(f'{name}*') if p.is_file()] if traffic else []
            d, n = digest(files, root)
            body = m.get('body') if isinstance(m.get('body'), dict) else {}
            if kind == 'cars':
                outputs = [f'levels/e2r_world/art/flow/{name}.dae', f'levels/e2r_world/art/flow/{name}.color.*',
                           f'levels/e2r_world/art/flow/{name}_pal.color.*']
                lod, collision = 'single mesh', 'none (DynamicShapeBatch copies, no physics)'
                size = m.get('size')
            else:
                outputs = [f'levels/e2r_world/art/people/{name}_*', f'levels/e2r_world/art/people/{name}.color.*',
                           f'vehicles/e2r_{name}/**']
                lod = sorted((m.get('shapes') or {}).keys())
                collision = f"physical body vehicles/e2r_{name} (jbeam) after a hit" if body else None
                size = [None, None, m.get('height')]
            assets[f'traffic/{name}'] = {
                'family': 'traffic', 'origin': 'fal', 'status': 'built', 'title': f'Traffic {kind[:-1]}: {name}',
                'channels': ALL, 'provenance': 'complete' if complete(steps) else 'incomplete',
                'source': {'recipe': 'earthng/traffic_art.py', 'manifest': 'data/fal/traffic/{img,mesh,rig}',
                           'bake': f'data/traffic-art/{traffic.name}' if traffic else None},
                'steps': steps, 'filesDigest': d, 'fileCount': n, 'outputs': outputs,
                'geometry': {'size': size, 'units': 'm', 'pivot': 'base-centre', 'triangles': m.get('triangles')},
                'materials': [x for x in (m.get('material'), body.get('material')) if x],
                'lod': lod, 'collision': collision}
    pins = latest_version(root / 'data/pin-art')
    rows = jsonl(root / 'data/fal/pin/img/fal_manifest.jsonl') + jsonl(root / 'data/fal/pin/mesh/fal_manifest.jsonl')
    models = json.loads((pins / 'models.json').read_text(encoding='utf8')) if pins and (pins / 'models.json').is_file() else {}
    for m in models.get('models', []):
        name = m['name']
        steps, _ = fal_steps(rows, name)
        steps = link_references(steps)
        files = [p for p in pins.glob(f'{name}.*') if p.is_file()]
        d, n = digest(files, root)
        assets[f'pins/{name}'] = {
            'family': 'pins', 'origin': 'fal', 'status': 'built', 'title': f'Monument: {name}', 'channels': ALL,
            'provenance': 'complete' if complete(steps) else 'incomplete',
            'source': {'recipe': 'earthng/pin_art.py', 'manifest': 'data/fal/pin/{img,mesh}', 'bake': f'data/pin-art/{pins.name}'},
            'steps': steps, 'filesDigest': d, 'fileCount': n,
            'outputs': [f'levels/e2r_world/art/pins/{name}.*'],
            'geometry': {'size': m.get('size'), 'units': 'm', 'pivot': 'base-centre', 'triangles': m.get('triangles')},
            'materials': [m['material']] if m.get('material') else [], 'lod': 'single mesh',
            'collision': 'Collision Mesh from the visible mesh (generator BLD.PIN)'}
    return assets


def cc0(root):
    manifest = root / 'data/textures/manifest.json'
    data = json.loads(manifest.read_text(encoding='utf8')) if manifest.is_file() else {}
    members = {}
    for name in sorted(data):
        rec = data[name]
        members[name] = [rec.get('asset'), rec.get('source'), rec.get('license')]
    paths = [p for name in data for p in (root / 'data/textures' / name).glob('*') if p.is_file()]
    d, n = digest(paths, root)
    return {'family': 'cc0-textures', 'origin': 'cc0', 'title': 'CC0 texture library (ambientCG, Poly Haven, Panelka)',
            'channels': ALL, 'provenance': 'complete' if members else 'incomplete',
            'source': {'manifest': 'data/textures/manifest.json', 'fetch': 'earthng/fetch_textures.py'},
            'library': 'data/textures', 'memberFormat': ['asset', 'sourceUrl', 'licence'],
            'members': members, 'filesDigest': d, 'fileCount': n, 'outputs': []}


def unrecorded_textures(root, known):
    lib = root / 'data/textures'
    names = sorted(p.name for p in lib.iterdir() if p.is_dir()) if lib.is_dir() else []
    # the fal manifests' own folders are not sets
    names = [n for n in names if n not in known and n not in ('own', 'house', 'kit', 'street')]
    return {'family': 'texture-library-unrecorded', 'origin': None,
            'title': 'Sets in data/textures with no source record: not allowed in any channel until recorded',
            'channels': [], 'provenance': 'incomplete', 'library': 'data/textures',
            'memberFormat': ['files'], 'members': {n: sorted(p.name for p in (lib / n).iterdir()) for n in names},
            'outputs': []}


def folimesh(root):
    log = jsonl(root / 'data/folimesh/log.jsonl')
    members = {}
    for row in sorted(log, key=lambda r: r.get('at') or ''):
        # the log's reply carries a signed download link: never copied here
        members[Path(row['file']).stem] = [row.get('species'), row.get('seed'), row.get('age'), row.get('style'),
                                            (row.get('sha256') or '')[:16] or None]
    recipes = {}
    for path in sorted((root / 'earthng/flora').glob('*.json')):
        spec = json.loads(path.read_text(encoding='utf8'))
        recipes[path.name] = sum(len(s.get('variants') or [{}]) for s in spec.get('species', {}).values())
    cooked = root / 'data/flora/cooked/index.json'
    cooked_n = len(json.loads(cooked.read_text(encoding='utf8'))) if cooked.is_file() else None
    family = {'family': 'folimesh-flora', 'origin': 'folimesh',
              'title': 'FoliMesh vegetation models (species, seed, age)',
              'channels': ['beamng-pack'],
              'provenance': 'complete' if members else 'incomplete',
              'source': {'generator': 'https://folimesh.com', 'fetch': 'earthng/folimesh.py',
                         'pack': 'earthng/build_flora.py', 'recipes': recipes, 'cookedShapes': cooked_n,
                         'log': 'data/folimesh/log.jsonl'},
              'licence': {'url': 'https://folimesh.com/license', 'credit': 'Vegetation created with FoliMesh',
                          'note': 'only the welded BeamNG flora ZIP (.cdae, imposters, textures, NOTICE.txt); '
                                  'no Collada and no public web format without written permission (docs/FLORA.md)'},
              'forbidExtensions': {c: FOLIMESH_FORBID for c in ALL},
              'memberFormat': ['species', 'seed', 'age', 'style', 'glbSha256Prefix'],
              'members': dict(sorted(members.items())), 'outputs': ['art/shapes/earthng/flora/**']}
    assets = {'folimesh-flora': family}
    addons = root / 'earthng/addons.json'
    for addon in (json.loads(addons.read_text(encoding='utf8')).get('addons', []) if addons.is_file() else []):
        version = addon.get('url', '').split('/download/')[-1].split('/')[0] or None
        entry = {'file': addon['file'], 'url': addon.get('url'), 'sha256': addon.get('sha256'), 'bytes': addon.get('size')}
        if addon['id'] == 'flora':
            assets['folimesh-flora/pack'] = {
                'family': 'folimesh-flora', 'origin': 'folimesh', 'status': 'released', 'channels': ['beamng-pack'],
                'title': f'earthng_flora.zip {version}: the FoliMesh pack approved for BeamNG',
                'provenance': 'complete', 'files': [entry], 'outputs': [],
                'licence': family['licence']}
        elif addon['id'] == 'gallery':
            assets['addon/gallery'] = {
                'family': 'addons', 'origin': 'ai-generated', 'status': 'released', 'channels': ['beamng-pack'],
                'title': f"{addon['file']} {version}: every picture of the picture library, small "
                         '(Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab)',
                'provenance': 'complete', 'files': [entry], 'outputs': ['art/shapes/earthng/gallery/**'],
                'source': {'code': 'earthng/expo_gallery.py', 'note': 'data/library2d is kept out of Git'}}
        else:
            assets[f"addon/{addon['id']}"] = {
                'family': 'addons', 'origin': 'procedural', 'status': 'released', 'channels': ['beamng-pack'],
                'title': f"{addon['file']} {version}", 'provenance': 'complete', 'files': [entry], 'outputs': [],
                'source': {'catalogue': 'earthng/addons.json'}}
    return assets


def procedural(root):
    """The families EarthNG draws in code. Their inputs name the registry entries they are made from."""
    brands = root / 'data/brands/SOURCES.json'
    brand_n = len(json.loads(brands.read_text(encoding='utf8'))) if brands.is_file() else None
    fam = {
        'fast-art': ('procedural', 'Planet atlases and sheets (distributable build)', ALL,
                     ['e2r_stream/fast-art/**'], 'earthng/fast_art.py',
                     ['cc0-textures', 'own-textures', 'house-textures', 'kit-textures', 'street-textures', 'brand-logos'],
                     'the planet takes data/art-distributable; the local build (data/art) also decodes game textures'),
        'fast-art/glyphs': ('third-party-font', 'Address-plate letters rendered from the game-installed Noto Sans Mono (OFL)',
                            ALL, ['e2r_stream/fast-art/*/real/glyphs*', 'e2r_stream/fast-art/*/pixel/glyphs*'],
                            'earthng/fast_art.py glyph_art', [], 'the font file is read from the BeamNG install'),
        'fast-art/shop-fronts': ('ai-generated', 'Whole shop fronts by trade and region from the picture library '
                                 '(Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab)',
                                 ALL, ['e2r_stream/fast-art/*/real/shop_front_*'],
                                 'earthng/shop_art.py build', [], 'data/library2d is kept out of Git; no text, brands or people asked'),
        'fast-art/regions': ('ai-generated', 'Regional walls, roofs, facade cells and garden plants from the picture library '
                             '(Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab)',
                             ALL, ['e2r_stream/fast-art/*/real/' + prefix + '*' for prefix in
                                   ('wl_', 'rl_', 'kit_lib_', 'kit_lit_', 'plant_lib_')],
                             'earthng/wall_art.py, facade_art.py and plant_art.py build', [], 'data/library2d is kept out of Git'),
        'fast-art/signs': ('ai-generated', "Awnings, blade signs, blank boards and pavement boards cut from the picture library, "
                           'shop window displays by trade, murals and wordless posters '
                           '(Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab)',
                           ALL, ['e2r_stream/fast-art/*/real/sign_*'],
                           'earthng/sign_art.py build', [], 'data/library2d is kept out of Git; no text, brands or people: takes '
                           'that show any are rejected by eye (sign_art.REJECT)'),
        'fast-art/street-bits': ('ai-generated', 'Sheets of small things on the ground (leaves, grit, litter, weeds) composed of '
                                 'pieces cut from the picture library (Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab)',
                                 ALL, ['e2r_stream/fast-art/*/real/street_' + k + '*' for k in ('bits', 'marks', 'covers')],
                                 'earthng/scatter_art.py build', [], 'data/library2d is kept out of Git; no text, brands or people asked'),
        'fast-art/fences': ('ai-generated', 'Fences, gates and garage doors by region, cut from the picture library '
                            '(Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab)',
                            ALL, ['e2r_stream/fast-art/*/real/fence_lib*'],
                            'earthng/fence_art.py build', [], 'data/library2d is kept out of Git; no text, brands or people asked'),
        'fast-art/paving': ('ai-generated', "Regional pavements: seamless pictures of the picture library "
                            '(Z-Image Turbo, Apache 2.0, on rented GPUs; earthng/assetlab) with normals read off them',
                            ALL, ['e2r_stream/fast-art/*/real/pave_*'],
                            'earthng/paving_art.py build', [], 'data/library2d is kept out of Git'),
        'fast-art/type': ('third-party-font', "Shop-sign letters rendered from the game-installed Noto Sans, Roboto Condensed, "
                          'Roboto Slab (OFL / Apache 2.0) and Russo One (OFL)',
                          ALL, ['e2r_stream/fast-art/*/real/type_*'],
                          'earthng/type_art.py build', [], 'the font files are read from the BeamNG install'),
        'fast-art/fence': ('procedural', 'PO-2 fence sheet from the panelka_fence set', ALL,
                           ['e2r_stream/fast-art/*/real/fence_po2*'], 'earthng/fast_art.py build',
                           ['texture-library-unrecorded/panelka_fence'], 'panelka_fence has no source record'),
        'brand-logos': ('cc-by-sa', f'Shop and fuel brand logos from Wikimedia Commons ({brand_n} sources)', ALL, [],
                        'earthng/brand_logos.py', [], 'data/brands/SOURCES.json; logos are trademarks'),
        'generator-tiles': ('procedural', "Tile geometry the generator builds (static levels' art/tiles)", ALL,
                            ['levels/*/art/tiles/**'], 'mod/lua/ge/extensions/e2r/generator.lua, tileshapes.lua', [], None),
        'flow-art': ('procedural', 'Drawn traffic car shapes and paints', ALL,
                     ['levels/e2r_world/art/flow/**'], 'earthng/flow_art.py', [], None),
        'people-art': ('procedural', 'Drawn pedestrians, blood stains and the e2r_ped body', ALL,
                       ['levels/e2r_world/art/people/**', 'vehicles/e2r_ped/**'],
                       'earthng/people_art.py, earthng/blood_art.py, earthng/ped_body.py', [], None),
        'pin-art': ('fal', 'Monument materials baked beside the models', ALL, ['levels/e2r_world/art/pins/**'],
                    'earthng/pin_art.py', ['pin-materials', 'pin-sheets'], None),
        'turf-art': ('procedural', "Turf and land terrain layers (flat maps of EarthNG's own)", ALL,
                     ['levels/e2r_world/art/terrains/**'], 'earthng/turf_art.py', [],
                     "the e2rLand* definitions borrow East Coast USA detail/macro maps by VFS path"),
        'planet-level': ('procedural', 'Planet level files: pad, far maps, preview', ALL,
                         ['levels/e2r_world/**', 'levels/*/preview.jpg'], 'earthng/build_mod.py', [], None),
        'basemap': ('procedural', 'Offline map tiles drawn from Natural Earth (public domain)', ALL,
                    ['earthng/planet/basemap/**', 'earthng/planet/map_icons.png'], 'earthng/build_mod.py',
                    [], 'https://www.naturalearthdata.com/about/terms-of-use/'),
        'blue-marble': ('public-domain', 'NASA Blue Marble world photo sheets', ALL, ['earthng/planet/photos/**'],
                        'earthng/build_mod.py', [], 'https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/'),
        'pack-map': ('procedural', "The pack's own map: vector tiles and their raster fallbacks drawn from its OSM data",
                     ['beamng-pack', 'beamng-planet'], ['earthng/countries/*/map/**', 'earthng/countries/*/sections/*/map/**'],
                     'earthng/build_map.py', [], 'OpenStreetMap data, ODbL; credited in the pack CREDITS.txt'),
        'pack-far': ('procedural', "The pack's far view: height and colour rasters of its region drawn from the DEM and land cover",
                     ['beamng-pack', 'beamng-planet'], ['earthng/countries/*/far/**', 'earthng/countries/*/sections/*/far/**'],
                     'earthng/build_country.py _add_far (native Map Builder)', [], 'DEM and ESA WorldCover; credited in CREDITS.txt'),
        'pack-photos': ('cc-by', 'Ground-cover colour sheets of the pack area from ESA WorldCover 2021 / Copernicus Sentinel-2',
                        ['beamng-pack', 'beamng-planet'], ['earthng/countries/*/photos/**', 'earthng/countries/*/sections/*/photos/**'],
                        'earthng/build_area_photos.py, earthng/s2_colour.py', [],
                        'ESA WorldCover CC BY 4.0; each sheet carries its credit in photos/index.json'),
        'ui': ('earthng', 'EarthNG UI app icon and pages', ALL, ['ui/**'], 'mod/ui', [], None),
        'web-preview': ('procedural', 'Web preview surfaces: atlas and tiles resized from registered sources', ['web'],
                        [], 'EarthNG-site scripts/build-preview-resources.py', [], 'checked by sourceId'),
    }
    out = {}
    for fid, (origin, title, channels, outputs, src, inputs, note) in fam.items():
        out[fid] = {'family': fid.split('/')[0], 'origin': origin, 'title': title, 'channels': channels,
                    'provenance': 'incomplete' if fid in ('fast-art/glyphs', 'fast-art/fence') else 'complete',
                    'source': {'code': src, **({'note': note} if note else {})},
                    **({'inputs': inputs} if inputs else {}), 'outputs': outputs}
    return out


COMMISSION_SCHEMA = 'earthng-commission-v1'
COMMISSION_MADE = {'own', 'fal', 'hand'}


def commissioned(root):
    """Assets made to order for a place (docs/COMMISSIONS.md). Each order that shipped has a record
    earthng/commissions/<id>.json; only art whose rights passed to EarthNG may ship, and then in
    every channel, so the result is everyone's who drives there."""
    out = {}
    for path in sorted((Path(root) / 'earthng/commissions').glob('c-*.json')):
        rec = json.loads(path.read_text(encoding='utf8'))
        if rec.get('schema') != COMMISSION_SCHEMA or rec.get('id') != path.stem:
            raise ValueError(f'{path.name}: schema {COMMISSION_SCHEMA} and an id equal to the file name')
        if rec.get('made') not in COMMISSION_MADE:
            raise ValueError(f'{path.name}: made is one of {sorted(COMMISSION_MADE)}')
        owned = rec.get('rights') == 'transferred'
        outputs = list(rec.get('outputs') or [])
        if any(not o.startswith(f"levels/e2r_world/art/commissions/{rec['id']}/") for o in outputs):
            raise ValueError(f"{path.name}: outputs live under levels/e2r_world/art/commissions/{rec['id']}/")
        out[f"commissioned/{rec['id']}"] = {
            'family': 'commissioned', 'origin': 'fal' if rec['made'] == 'fal' else 'earthng',
            'status': 'released' if owned else 'blocked', 'title': f"Made to order: {rec.get('place', rec['id'])}",
            'channels': ALL if owned else [], 'provenance': 'complete' if owned else 'incomplete',
            'source': {'record': f'earthng/commissions/{path.name}', 'made': rec['made'],
                       **({'note': 'rights not transferred to EarthNG: may not ship'} if not owned else {})},
            'outputs': outputs}
    return out


def stock_policy(root):
    policy = json.loads(json.dumps(POLICY))
    levels = set(BASE_LEVELS)
    try:
        sys.path.insert(0, str(HERE))
        import stock_art_report
        levels |= {n.lower() for n in stock_art_report.stock_levels(stock_art_report.collect(root))}
    except Exception as error:      # the report is optional for the registry
        print('stock_art_report:', error, file=sys.stderr)
    policy['stock']['levels'] = sorted(levels)
    trees = root / 'earthng/fast_tree_materials.json'
    names = set(json.loads(trees.read_text(encoding='utf8'))) if trees.is_file() else set()
    # and the names fast_style defines for the stock models' own materials (leaves_thin ...)
    style = root / 'earthng/fast_style.py'
    if style.is_file():
        names |= {n for n in re.findall(r"MATERIALS\['([^']+)'\]", style.read_text(encoding='utf8'))
                  if not re.match('|'.join(POLICY['ownMaterialPatterns']), n)}
    policy['stock']['materialNames'] = sorted(names)
    return policy


def scan(root=ROOT):
    root = Path(root)
    assets = {}
    assets.update(kyiv3d(root))
    known = set()
    for fid, folder, recipe, title, library in FAL_TEXTURES:
        fam = fal_texture_family(root, fid, folder, recipe, title, library)
        assets[fid] = fam
        if library:
            known |= set(fam['members'])
    assets.update(fal_models(root))
    assets['cc0-textures'] = cc0(root)
    known |= set(assets['cc0-textures']['members'])
    assets['texture-library-unrecorded'] = unrecorded_textures(root, known)
    assets.update(folimesh(root))
    assets.update(procedural(root))
    assets.update(commissioned(root))
    counts = Counter(a['origin'] for a in assets.values())
    return {'schema': SCHEMA,
            'generatedBy': 'python earthng/asset_registry.py scan',
            'note': 'Generated; do not edit. Stock BeamNG art is never a source of a new output (web, new packs).',
            'channels': CHANNELS, 'policy': stock_policy(root),
            'summary': {'entries': len(assets), 'byOrigin': dict(sorted((k or 'unknown', v) for k, v in counts.items())),
                        'incomplete': sorted(k for k, a in assets.items() if a.get('provenance') != 'complete')},
            'assets': dict(sorted(assets.items()))}


def dumps(value, depth=0, key=None):
    """JSON with the structure on lines and each member or step on one line: small diffs, small file."""
    pad, inner = ' ' * depth, ' ' * (depth + 1)
    if isinstance(value, dict) and value and (depth < 3 or key == 'members'):
        if key == 'members':
            items = [f'{inner}{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, sort_keys=True)}'
                     for k, v in value.items()]
        else:
            items = [f'{inner}{json.dumps(k, ensure_ascii=False)}: {dumps(v, depth + 1, k)}' for k, v in value.items()]
        return '{\n' + ',\n'.join(items) + '\n' + pad + '}'
    if isinstance(value, list) and value and key in ('files', 'steps') and all(isinstance(v, dict) for v in value):
        return '[\n' + ',\n'.join(inner + json.dumps(v, ensure_ascii=False, sort_keys=True) for v in value) + '\n' + pad + ']'
    return json.dumps(value, ensure_ascii=False, sort_keys=isinstance(value, dict))


# ---------------------------------------------------------------- check

class Registry:
    def __init__(self, data):
        if data.get('schema') != SCHEMA:
            raise ValueError(f"not an {SCHEMA} file")
        self.data = data
        self.assets = data['assets']
        self.policy = data['policy']
        self.channels = data['channels']
        stock = self.policy['stock']
        self.own = [p.lower() for p in stock['ownPrefixes']]
        self.prefixes = [p.lower() for p in stock['prefixes']]
        self.levels = {n.lower() for n in stock['levels']}
        self.stock_names = {n.lower() for n in stock.get('materialNames', [])}
        self.stock_patterns = [re.compile(p, re.I) for p in stock.get('materialPatterns', [])]
        self.own_materials = [re.compile(p, re.I) for p in self.policy['ownMaterialPatterns']]
        self.relocations = [re.compile(p, re.I) for p in self.policy['relocations']]
        self.art = set(self.policy['artExtensions'])
        self.scan_ext = set(self.policy['scanExtensions'])
        self.binary_ext = set(self.policy['binaryScanExtensions'])
        self.equivalent = [set(group) for group in self.policy['equivalentExtensions']]
        self.patterns, self.by_sha, self.library = [], {}, {}
        for aid, entry in self.assets.items():
            for pattern in entry.get('outputs', []):
                self.patterns.append((literal_len(pattern), glob_regex(pattern), aid))
            for f in entry.get('files', []) or []:
                if f.get('sha256'):
                    self.by_sha[f['sha256']] = aid
            if entry.get('library'):
                for member in entry.get('members', {}):
                    self.library.setdefault(member, f'{aid}/{member}')
        self.patterns.sort(key=lambda t: -t[0])

    def entry(self, aid):
        """(entry, provenance) of an id; a family member takes its family's fields."""
        if aid in self.assets:
            return self.assets[aid], self.assets[aid].get('provenance')
        family, _, member = aid.rpartition('/')
        fam = self.assets.get(family)
        if fam and member in fam.get('members', {}):
            m = fam['members'][member]
            # a fal member carries its own flag (absent: complete); a listed member shares the family's
            prov = m.get('provenance', 'complete') if isinstance(m, dict) else fam.get('provenance')
            return fam, prov
        return None, None

    def match(self, path, sha=None):
        if sha and sha in self.by_sha:
            return self.by_sha[sha]
        candidates = [path]
        for rx in self.relocations:
            m = rx.match(path)
            if m:
                candidates.append(m.group(1))
        for _, rx, aid in self.patterns:
            if any(rx.match(c) for c in candidates):
                return aid
        return None

    def own_material(self, name):
        return any(rx.search(name) for rx in self.own_materials)

    def stock_material(self, name):
        return name.lower() in self.stock_names or any(rx.search(name) for rx in self.stock_patterns)

    def stock_reason(self, ref, shipped, levels):
        low = ref.lower().split('#', 1)[0]
        if any(low.startswith(p) for p in self.own):
            return None
        inner = low.lstrip('/')
        if inner in shipped:
            return None
        stem, ext = (inner.rsplit('.', 1) + [''])[:2] if '.' in PurePosixPath(inner).name else (inner, '')
        for group in self.equivalent:
            if '.' + ext in group and any(f'{stem}{e}' in shipped for e in group):
                return None
        m = re.match(r'^/levels/([^/]+)/', low)
        if m:
            level = m.group(1)
            if level in levels:
                return None
            if level in self.levels:
                return f'stock level "{level}"'
            return f'level "{level}" is neither shipped nor EarthNG\'s'
        for prefix in self.prefixes:
            if low.startswith(prefix):
                return f'stock VFS prefix {prefix}'
        return None


VFS_REF = re.compile(r'(?<![\w.:/\\-])(/(?:levels|art|assets|vehicles|core)/[^\s"\'<>(){}\[\],;|*?]+)', re.I)
DAE_MATERIAL = re.compile(rb'<material\b[^>]*?\b(?:name|id)="([^"]+)"', re.I)


class Artifact:
    """A ZIP, a folder or a single JSON file as {path: bytes reader}."""

    def __init__(self, path):
        self.path = Path(path)
        self.name = self.path.name
        if self.path.is_dir():
            self.files = {p.relative_to(self.path).as_posix(): p for p in sorted(self.path.rglob('*')) if p.is_file()}
            self.read = lambda n: self.files[n].read_bytes()
        elif zipfile.is_zipfile(self.path):
            self.zip = zipfile.ZipFile(self.path)
            self.files = {i.filename: i for i in self.zip.infolist() if not i.is_dir()}
            self.read = lambda n: self.zip.read(self.files[n])
        elif self.path.is_file():
            self.files = {self.path.name: self.path}
            self.read = lambda n: self.path.read_bytes()
        else:
            raise FileNotFoundError(self.path)

    def close(self):
        if getattr(self, 'zip', None):
            self.zip.close()


def json_docs(data):
    text = data.decode('utf8', 'replace').lstrip('﻿')
    try:
        return [(None, json.loads(text))]
    except json.JSONDecodeError:
        out = []
        for k, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    out.append((k, json.loads(line)))
                except json.JSONDecodeError:
                    pass
        return out


def walk_strings(value, where=''):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from walk_strings(v, f'{where}.{k}' if where else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from walk_strings(v, f'{where}[{i}]')
    elif isinstance(value, str):
        yield where, value


def is_material(v):
    return isinstance(v, dict) and (v.get('class') in ('Material', 'TerrainMaterial', 'CustomMaterial')
                                    or 'Stages' in v or 'mapTo' in v)


class Check:
    def __init__(self, registry, channel, strict=False):
        if channel not in registry.channels:
            raise ValueError(f'unknown channel {channel}: {", ".join(registry.channels)}')
        self.reg, self.channel, self.strict = registry, channel, strict
        self.rules = registry.channels[channel]
        self.problems, self.warnings, self.allowed = [], [], Counter()

    def reject(self, kind, chain, why):
        self.problems.append({'kind': kind, 'chain': chain, 'why': why})

    def warn(self, kind, chain, why):
        self.warnings.append({'kind': kind, 'chain': chain, 'why': why})

    def asset_ok(self, aid, chain, what):
        entry, prov = self.reg.entry(aid)
        if entry is None:
            self.reject('unknown-provenance', chain, f'{what}: no registry entry')
            return
        if entry.get('origin') == 'folimesh' and self.rules.get('folimesh') == 'forbid':
            self.reject('folimesh-channel', chain + [aid], f'FoliMesh licence: no {self.channel} distribution without '
                        'written permission (docs/FLORA.md)')
            return
        if self.channel not in entry.get('channels', []):
            self.reject('channel', chain + [aid], f'{aid} is not allowed in {self.channel} '
                        f"(allowed: {', '.join(entry.get('channels') or ['none'])})")
            return
        ext = PurePosixPath(chain[-1]).suffix.lower()
        if ext in entry.get('forbidExtensions', {}).get(self.channel, []):
            self.reject('licence-format', chain + [aid], f'{ext} of {aid} may not ship ({entry.get("origin")} licence)')
            return
        if prov != 'complete':
            (self.reject if self.strict else self.warn)('incomplete-provenance', chain + [aid],
                                                        f'{aid}: provenance {prov}')

    def stock(self, chain, ref, reason):
        if self.rules['stock'] == 'forbid':
            self.reject('stock-reference', chain + [ref], reason)
        else:
            self.allowed['stock runtime reference'] += 1

    def run(self, artifact):
        self.art = Artifact(artifact)
        try:
            return self._run(self.art)
        finally:
            self.art.close()

    def _run(self, art):
        names = list(art.files)
        shipped = {n.lower() for n in names}
        levels = {m.group(1).lower() for n in names for m in [re.match(r'^levels/([^/]+)/', n, re.I)] if m}
        root = [art.name]
        index = None
        for n in names:
            if PurePosixPath(n).name == 'index.json' and n.count('/') == 0:
                docs = json_docs(art.read(n))
                if docs and isinstance(docs[0][1], dict) and docs[0][1].get('schema') == PREVIEW_SCHEMA:
                    index = (n, docs[0][1])
        derived = {}
        if index:
            single = self.art.path.is_file() and not zipfile.is_zipfile(self.art.path)
            derived = self.preview_index(root if single else root + [index[0]], index[1])
        defined = set()
        materials = []
        for n in names:
            low = n.lower()
            if low.endswith('materials.json'):
                for _, doc in json_docs(art.read(n)):
                    if isinstance(doc, dict):
                        for key, v in doc.items():
                            if is_material(v):
                                name = v.get('name') or key
                                defined.add(name.lower())
                                materials.append((n, name))
        for n, name in materials:
            if self.reg.own_material(name):
                continue
            chain = root + [n, f'material "{name}"']
            if self.reg.stock_material(name):
                self.stock(chain[:-1], chain[-1], 'a stock material name defined in the output')
            else:
                self.reject('unknown-material', chain, 'neither an EarthNG material (policy.ownMaterialPatterns) '
                            'nor registered')
        for n in names:
            ext = PurePosixPath(n).suffix.lower()
            chain = root + [n]
            if index and n.startswith(index[1].get('revision', '\0') + '/'):
                base = PurePosixPath(n).name
                if base in derived:
                    continue
            if index and n == index[0]:
                continue
            data = None
            if ext in self.reg.art or ext in self.reg.scan_ext or ext in self.reg.binary_ext:
                data = art.read(n)
            sha = sha256(data) if data is not None and ext in self.reg.art else None
            aid = self.reg.match(n, sha)
            if aid:
                entry, _ = self.reg.entry(aid)
                if ext in self.reg.art or (entry and entry.get('origin') == 'folimesh'):
                    self.asset_ok(aid, chain, n)
            elif ext in self.reg.art:
                self.reject('unknown-provenance', chain, f'no registry entry allows this file in {self.channel}')
            if data is None:
                continue
            if ext in self.reg.binary_ext:
                text = re.sub(rb'[^\x20-\x7e]+', b'\n', data).decode('ascii')
                self.refs(chain, [(None, text)], shipped, levels)
            elif ext == '.json' or ext == '.jbeam':
                docs = json_docs(data)
                strings = []
                for line, doc in docs:
                    for where, s in walk_strings(doc):
                        strings.append(((f'line {line}: ' if line else '') + where, s))
                self.refs(chain, strings, shipped, levels, json_mode=True)
            else:
                text = data.decode('utf8', 'replace')
                self.refs(chain, [(None, text)], shipped, levels)
                if ext == '.dae':
                    for raw in sorted({m.group(1) for m in DAE_MATERIAL.finditer(data)}):
                        name = raw.decode('utf8', 'replace')
                        bare = re.sub(r'(-material|-effect|-fx)$', '', name)
                        if self.reg.own_material(bare) or bare.lower() in defined:
                            continue
                        if self.reg.stock_material(bare):
                            self.stock(chain, f'material "{bare}"', 'the Collada names a stock material')
                        else:
                            self.reject('unknown-material', chain + [f'material "{bare}"'],
                                        'not defined in the output, not EarthNG\'s')
        return self

    def refs(self, chain, strings, shipped, levels, json_mode=False):
        seen = set()
        managed = chain[-1].lower().endswith('manageditemdata.json')
        for where, text in strings:
            for m in VFS_REF.finditer(text):
                ref = m.group(1).rstrip('.')
                reason = self.reg.stock_reason(ref, shipped, levels)
                if not reason:
                    continue
                if not json_mode:
                    line = text.count('\n', 0, m.start()) + 1
                    where_ = f'line {line}' if text.count('\n') else None
                else:
                    where_ = where
                key = (where_, ref)
                if key in seen:
                    continue
                seen.add(key)
                c = list(chain)
                if managed and where_:
                    kind = where_.split('.', 1)[0]
                    level_root = chain[-1].rsplit('art/forest/', 1)[0]
                    forest = f'{level_root}forest/{kind}.forest4.json'
                    if forest.lower() in shipped:
                        c = c[:1] + [forest + f' (type {kind})'] + c[1:]
                self.stock(c + ([where_] if where_ else []), ref, reason)

    def preview_index(self, chain, index):
        """The web preview index: each surface's source must be registered for the web."""
        derived = {}
        for name, mat in sorted((index.get('materials') or {}).items()):
            sid = mat.get('sourceId')
            aid = self.reg.library.get(sid) if sid else None
            c = chain + [f'materials.{name}', f'sourceId {sid}']
            if aid is None:
                self.reject('unknown-provenance', c, f'source set "{sid}" is not in the registry')
            else:
                self.asset_ok(aid, c, sid)
            if mat.get('file'):
                derived[mat['file']] = aid
        for key in ('atlas', 'grid'):
            if index.get(key):
                derived[index[key]] = 'web-preview'
        pack = index.get('runtimePack') or {}
        if pack:
            aid = self.reg.by_sha.get(pack.get('sha256'))
            c = chain + ['runtimePack', pack.get('key') or '?']
            if not aid:
                self.reject('unknown-provenance', c, 'the linked BeamNG pack is not in the registry by sha256')
            else:
                entry, _ = self.reg.entry(aid)
                if 'beamng-pack' not in entry.get('channels', []):
                    self.reject('channel', c + [aid], f'{aid} is not a released BeamNG pack')
                else:
                    self.allowed[f'linked download {aid} (BeamNG pack, not drawn on the web)'] += 1
        rest = {k: v for k, v in index.items() if k not in ('runtimePack',)}
        strings = list(walk_strings(rest))
        self.refs(chain, strings, set(), set(), json_mode=True)
        return derived

    def report(self, out=None, limit=40):
        out = out or sys.stdout
        by_kind = defaultdict(list)
        for p in self.problems:
            by_kind[p['kind']].append(p)
        for kind in sorted(by_kind):
            rows = by_kind[kind]
            print(f'REJECT {kind}: {len(rows)}', file=out)
            for p in rows[:limit]:
                print('  ' + ' > '.join(str(x) for x in p['chain']), file=out)
                print('      ' + p['why'], file=out)
            if len(rows) > limit:
                print(f'  ... and {len(rows) - limit} more', file=out)
        warn = Counter(w['kind'] for w in self.warnings)
        for kind, n in sorted(warn.items()):
            first = next(w for w in self.warnings if w['kind'] == kind)
            print(f'WARN {kind}: {n} (e.g. {" > ".join(first["chain"])})', file=out)
        for what, n in sorted(self.allowed.items()):
            print(f'ALLOWED {what}: {n}', file=out)
        verdict = 'FAIL' if self.problems else 'PASS'
        print(f'{verdict} {self.art.name} channel={self.channel}: {len(self.problems)} rejected, '
              f'{len(self.warnings)} warnings, {len(self.art.files)} files', file=out)


def load(path=REGISTRY):
    return Registry(json.loads(Path(path).read_text(encoding='utf8')))


def check(artifact, channel, registry=None, strict=False):
    reg = registry if isinstance(registry, Registry) else load(registry or REGISTRY)
    return Check(reg, channel, strict).run(artifact)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('scan', help='rebuild the registry from the files here')
    s.add_argument('--root', type=Path, default=ROOT)
    s.add_argument('--out', type=Path, default=REGISTRY)
    c = sub.add_parser('check', help='check an output against the registry')
    c.add_argument('artifact', type=Path)
    c.add_argument('--channel', required=True)
    c.add_argument('--registry', type=Path, default=REGISTRY)
    c.add_argument('--strict', action='store_true', help='incomplete provenance fails too')
    c.add_argument('--limit', type=int, default=40, help='chains shown per kind')
    c.add_argument('--json', type=Path, help='write the problems as JSON')
    a = p.parse_args(argv)
    if a.cmd == 'scan':
        data = scan(a.root)
        text = dumps(data) + '\n'
        a.out.write_text(text, encoding='utf8', newline='\n')
        print(f"{a.out}: {data['summary']['entries']} entries, {data['summary']['byOrigin']}, "
              f"{len(data['summary']['incomplete'])} incomplete, {len(text):,} bytes")
        return 0
    try:
        result = check(a.artifact, a.channel, a.registry, a.strict)
    except (ValueError, FileNotFoundError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 2
    result.report(limit=a.limit)
    if a.json:
        a.json.write_text(json.dumps({'problems': result.problems, 'warnings': result.warnings,
                                      'allowed': dict(result.allowed)}, ensure_ascii=False, indent=1), encoding='utf8')
    return 1 if result.problems else 0


if __name__ == '__main__':
    sys.exit(main())
