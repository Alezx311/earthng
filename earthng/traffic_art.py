"""Flow cars and pedestrians made with fal: the models without physics (flow.lua, walkers.lua).

Sources are paid and kept in data/fal/traffic (every call is logged by `um` in fal_manifest.jsonl
there); nothing is generated without an explicit --generate. The steps, each skipped when its file
is there already:

    image   a concept picture (Nano Banana 2): one car or one person on a plain background
    mesh    the picture as a textured low-poly model (Tripo H3.1, face_limit)
    rig     a person's model rigged and animated (Meshy: a walk, an idle, a seated idle)

    .venv\\Scripts\\python.exe earthng\\traffic_art.py --generate [--only car_sedan,ped_man_a]
    .venv\\Scripts\\python.exe earthng\\traffic_art.py --build       (the shapes, without any call)

build() cooks the sources into data/traffic-art/<VERSION>: a Collada shape and its maps per model
(the cars' paint as an instance-colour mask, the people's walk as static pose shapes), which
level_files() puts into the planet next to the drawn shapes of flow_art.py and people_art.py. A
checkout without the sources builds a planet with the drawn shapes only.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import colorsys
import json
import math
import re
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageFilter

import fal_mesh
import fast_dds

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / 'data' / 'fal' / 'traffic'
OUT = ROOT / 'data' / 'traffic-art'
VERSION = '3'          # change whenever a file this module cooks changes

IMAGE_MODEL = 'fal-ai/nano-banana-2'
MESH_MODEL = 'tripo3d/h3.1/image-to-3d'
RIG_MODEL = 'fal-ai/meshy/rigging/multi-animation'
# Meshy's animation library: Casual_Walk, Idle, Chair_Sit_Idle_M
WALK, IDLE, SIT = 30, 0, 33

# The paint is asked for in a colour no other part of a car has, so the texture's paint can be
# told from its lamps, glass and tyres by hue (cook: the paint becomes the instance colour's mask).
CAR_STYLE = (' Single car alone, centered, the entire car visible with a margin, three-quarter front view from slightly '
             'above, isolated on a plain pure white seamless background, flat even soft studio light, no ground shadow, '
             'no reflections of surroundings. Every painted body panel, both bumpers and the mirror caps in one matte '
             'solid uniform bright pure green paint (chroma key green). Every window is completely opaque glossy black glass: '
             'nothing of the interior is visible, no seats, no steering wheel. Black tyres with plain silver wheels, clear '
             'headlights, red tail lights, black grille. No brand badges, no logos, no text, no '
             'licence plate characters, no people. Photorealistic product render.')
# name: (flow body 1..4 as flow.lua BODIES, (length, width over the mirrors, height) m, faces,
# prompt). The size is the car's in the game: a model comes out tall and wide (a crossover 2.4 m
# across would not fit its lane) and is fitted to all three.
CARS = {
    'car_sedan': (1, (4.60, 2.04, 1.46), 2600, 'A generic 2015 mid-size four-door family sedan.'),
    'car_sedan_b': (1, (4.35, 1.92, 1.42), 2600, 'A generic boxy 1990s four-door compact sedan, an old modest East European city car.'),
    'car_hatch': (2, (4.05, 1.96, 1.47), 2600, 'A generic 2012 compact five-door hatchback city car.'),
    'car_hatch_b': (2, (3.70, 1.84, 1.50), 2600, 'A generic small 2008 three-door hatchback supermini.'),
    'car_suv': (3, (4.60, 2.06, 1.62), 2800, 'A generic 2018 compact crossover SUV.'),
    'car_suv_b': (3, (4.85, 2.18, 1.85), 2800, 'A generic large 2010 body-on-frame SUV, tall and square.'),
    'car_van': (4, (5.40, 2.28, 2.45), 3000, 'A generic high-roof passenger minibus van with a row of side windows, a city shuttle minibus.'),
    'car_van_b': (4, (5.00, 2.20, 1.95), 3000, 'A generic panel delivery van with a closed cargo body without side windows.'),
}

PED_STYLE = (' Full-body picture, standing straight in a relaxed A-pose: arms straight and held away from the body at '
             'about 35 degrees, hands open, legs slightly apart, facing the camera straight on, neutral face, the '
             'entire figure from head to shoes visible with a margin. Isolated on a plain light grey seamless '
             'background, flat even soft light, no shadow, nothing held in the hands, no bag. Photorealistic.')
# name: (height m, faces, prompt)
PEDS = {
    'ped_man_a': (1.80, 2400, 'An ordinary man of about 35 in a dark navy zipped jacket, blue jeans and grey sneakers.'),
    'ped_woman_a': (1.67, 2400, 'An ordinary woman of about 30 with shoulder-length brown hair in a short beige jacket, '
                    'black slim trousers and white sneakers.'),
    'ped_man_b': (1.76, 2400, 'An ordinary man of about 60 with grey hair in a brown short coat, dark grey trousers and '
                  'black shoes.'),
    'ped_woman_b': (1.62, 2400, 'An ordinary woman of about 60 with short grey hair in a dark red quilted jacket, dark '
                    'trousers and low brown boots.'),
    'ped_man_c': (1.83, 2400, 'A young man of about 20 in a grey hoodie, black joggers and white sneakers.'),
    'ped_woman_c': (1.70, 2400, 'A young woman of about 22 with long dark hair in a light blue denim jacket, black '
                    'leggings and white sneakers.'),
    'ped_man_d': (1.78, 2400, 'An ordinary man of about 45 in an olive green field jacket, dark jeans and brown boots.'),
    'ped_woman_d': (1.65, 2400, 'An ordinary woman of about 45 with blond hair tied back in a black short puffer jacket, '
                    'blue jeans and black ankle boots.'),
}


def um(*args):
    """One `um fal` call into SRC (it downloads the outputs and logs the call)."""
    exe = shutil.which('um')
    if not exe:
        raise SystemExit('`um` (universal-modder) is not on PATH: it makes and logs the fal calls')
    subprocess.run([exe, 'fal', *args], check=True, cwd=str(ROOT))


def found(folder, stem, suffixes):
    for suffix in suffixes:
        hit = sorted(folder.glob(stem + '*' + suffix))
        if hit:
            return hit[0]


def image(name, prompt):
    folder = SRC / 'img'
    hit = found(folder, name, ('.png', '.jpg', '.webp'))
    if not hit:
        um('image', prompt, '--out', str(folder), '--name', name, '--aspect', '4:3' if name.startswith('car') else '3:4')
        hit = found(folder, name, ('.png', '.jpg', '.webp'))
    return hit


def mesh(name, picture, faces):
    folder = SRC / 'mesh'
    hit = folder / f'{name}.glb'
    hit = hit if hit.is_file() else None
    if not hit:
        um('run', MESH_MODEL, f'image_url=@{picture}', f'face_limit:={faces}', 'pbr:=false', 'texture:=true',
           'texture_quality=standard', '--out', str(folder), '--name', name)
        hit = folder / f'{name}.glb'
    return hit


def facing_front(name, model):
    """The model turned to face glTF's +z, as a new GLB: Meshy fits its skeleton to a figure that
    faces +z, and a model that stood sideways got its arms' bones through its chest (the pilot).
    The figure's depth is the narrower of its two horizontal extents (it stands with its arms
    out); its front is where its feet reach out from its shins."""
    import io
    import struct
    target = SRC / 'mesh' / f'{name}_front.glb'
    if target.is_file():
        return target
    glb = fal_mesh.GLB(model)
    q = merged(glb.primitives())          # the game's axes: z up, uv with v up
    xy = q.positions[:, :2]
    _, across = min((np.ptp(xy @ np.array([math.cos(a), math.sin(a)])), a) for a in np.radians(np.arange(0, 180, .5)))
    depth = np.array([math.cos(across), math.sin(across)])
    z = (q.positions[:, 2] - q.positions[:, 2].min()) / np.ptp(q.positions[:, 2])
    feet, shins = xy[z < .03], xy[(z > .06) & (z < .16)]
    reach = (feet.mean(0) - shins.mean(0)) @ depth if len(feet) and len(shins) else 0
    if reach < 0:
        depth = -depth
    turn(q, -math.pi / 2 - math.atan2(depth[1], depth[0]))     # its front to -y: glTF's +z
    pos = np.stack([q.positions[:, 0], q.positions[:, 2], -q.positions[:, 1]], 1).astype('<f4')
    nrm = np.stack([q.normals[:, 0], q.normals[:, 2], -q.normals[:, 1]], 1).astype('<f4')
    uv = np.stack([q.uv[:, 0], 1 - q.uv[:, 1]], 1).astype('<f4')
    idx = q.faces.astype('<u4').ravel()
    picture = io.BytesIO()
    texture_of(glb).save(picture, format='JPEG', quality=94)
    chunks = [pos.tobytes(), nrm.tobytes(), uv.tobytes(), idx.tobytes(), picture.getvalue()]
    views, blob = [], b''
    for chunk in chunks:
        views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(chunk)})
        blob += chunk + bytes(1) * (-len(chunk) % 4)
    doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0, 'name': name}],
           'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'NORMAL': 1, 'TEXCOORD_0': 2}, 'indices': 3, 'material': 0}]}],
           'materials': [{'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}, 'metallicFactor': 0, 'roughnessFactor': .9}}],
           'textures': [{'source': 0}], 'images': [{'bufferView': 4, 'mimeType': 'image/jpeg'}],
           'buffers': [{'byteLength': len(blob)}], 'bufferViews': views,
           'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': len(pos), 'type': 'VEC3',
                          'min': pos.min(0).tolist(), 'max': pos.max(0).tolist()},
                         {'bufferView': 1, 'componentType': 5126, 'count': len(nrm), 'type': 'VEC3'},
                         {'bufferView': 2, 'componentType': 5126, 'count': len(uv), 'type': 'VEC2'},
                         {'bufferView': 3, 'componentType': 5125, 'count': len(idx), 'type': 'SCALAR'}]}
    text = json.dumps(doc).encode()
    text += b' ' * (-len(text) % 4)
    target.write_bytes(struct.pack('<4sII', b'glTF', 2, 28 + len(text) + len(blob)) + struct.pack('<II', len(text), 0x4E4F534A)
                       + text + struct.pack('<II', len(blob), 0x004E4942) + blob)
    return target


def rig(name, model, height):
    folder = SRC / 'rig' / name
    if not found(folder, '', ('.glb',)):
        model = facing_front(name, model)
        um('run', RIG_MODEL, f'model_url=@{model}', f'height_meters:={height}',
           f'animation_action_ids:={json.dumps([WALK, IDLE, SIT])}', '--out', str(folder), '--name', name)
    return folder


def generate(only=None, stage='rig'):
    jobs = [(n, s[-1] + CAR_STYLE, s[2], None) for n, s in CARS.items()]
    jobs += [(n, s[-1] + PED_STYLE, s[1], s[0]) for n, s in PEDS.items()]
    if only:
        jobs = [j for j in jobs if j[0] in only]

    def one(job):
        name, prompt, faces, height = job
        picture = image(name, prompt)
        model = mesh(name, picture, faces)
        if height and stage == 'rig':
            rig(name, model, height)
        return name

    with ThreadPoolExecutor(4) as pool:
        for name in pool.map(one, jobs):
            print('done', name, flush=True)




# --- the cook: sources to shapes ------------------------------------------------------------------
FLOW_DIR, PEOPLE_DIR = 'art/flow', 'art/people'
BODY_DIR = 'bodies'    # the figures' physical bodies (ped_body.figure_files puts them into vehicles/)
CAR_MAT, PED_MAT = 'e2r_flowm_', 'e2r_pedm_'
MAP = 1024             # px of a model's maps
POSES = 8              # walk poses (walkers.lua M.POSES)
FAR_CELL = .11         # m: the vertex grid of a person's far shape


def merged(primitives):
    """One primitive of them all (a model here has one material)."""
    pos, nrm, uv, faces, at = [], [], [], [], 0
    for q in primitives:
        if q.uv is None:
            raise ValueError('a model without texture coordinates')
        pos.append(q.positions); nrm.append(q.normals); uv.append(q.uv); faces.append(q.faces + at)
        at += len(q.positions)
    return fal_mesh.Primitive(np.concatenate(pos), np.concatenate(nrm), np.concatenate(uv), np.concatenate(faces), 0)


def texture_of(glb):
    """The base colour map of the model's first textured material, RGB."""
    for material in glb.doc.get('materials', []):
        spec = material.get('pbrMetallicRoughness', {}).get('baseColorTexture')
        if spec:
            tex = glb.doc['textures'][spec['index']]
            index = tex.get('source')
            for extension in ('EXT_texture_webp', 'EXT_texture_avif'):
                if index is None:
                    index = tex.get('extensions', {}).get(extension, {}).get('source')
            return glb.image(index).convert('RGB')
    raise ValueError('a model without a base colour map')


def texels(image, uv):
    """The map's colour (0..1) at each texture coordinate (Collada's: v up)."""
    px = np.asarray(image, dtype=np.float32) / 255
    h, w = px.shape[:2]
    x = np.clip((uv[:, 0] % 1) * w, 0, w - 1).astype(int)
    y = np.clip((1 - uv[:, 1] % 1) * h, 0, h - 1).astype(int)
    return px[y, x]


def hsv(rgb):
    """Hue (degrees), saturation and value of an (..., 3) array of 0..1."""
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    safe = np.where(d > 1e-6, d, 1)
    hue = np.where(mx == r, ((g - b) / safe) % 6, np.where(mx == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60
    return np.where(d > 1e-6, hue, 0), np.where(mx > 1e-6, d / np.where(mx > 1e-6, mx, 1), 0), mx


def turn(q, angle):
    c, s = math.cos(angle), math.sin(angle)
    m = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]])
    q.positions = q.positions @ m.T
    q.normals = q.normals @ m.T


def paint_maps(image):
    """A car's map without its paint, and the paint as a mask. The paint was asked for in pure
    green: where the map is green it becomes the paint's shading in grey (its light and its
    panel gaps), which the game multiplies by the copy's colour through the mask."""
    rgb = np.asarray(image.resize((MAP, MAP), Image.LANCZOS), dtype=np.float32) / 255
    hue, sat, val = hsv(rgb)
    green = np.clip(1 - np.abs(hue - 120) / 55, 0, 1) * np.clip((sat - .18) / .25, 0, 1) * np.clip((val - .1) / .15, 0, 1)
    mask = Image.fromarray((np.clip(green * 1.6, 0, 1) * 255).astype(np.uint8))
    # the paint's own edge is a blend of green and its neighbour: take it into the mask
    mask = mask.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(.8))
    m = np.asarray(mask, dtype=np.float32)[..., None] / 255
    inside = val[green > .8]
    ref = float(np.percentile(inside, 85)) if inside.size else 1.
    shade = np.clip(val / max(ref, 1e-3), .2, 1.08)[..., None] * .92
    out = rgb * (1 - m) + shade * m
    palette = np.zeros_like(rgb)
    palette[..., 0] = m[..., 0]
    as_image = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8))
    return as_image(out), as_image(palette), float((m > .5).mean())


def surface(q, image):
    """Points spread over every face (six a face): their places, the map's colour there and the
    area each stands for. A lamp is a few faces of a low model and may hold no vertex at all."""
    bary = np.array([[.6, .2, .2], [.2, .6, .2], [.2, .2, .6], [.4, .4, .2], [.4, .2, .4], [.2, .4, .4]])
    pos = np.einsum('sb,fbk->fsk', bary, q.positions[q.faces]).reshape(-1, 3)
    uv = np.einsum('sb,fbk->fsk', bary, q.uv[q.faces]).reshape(-1, 2)
    a, b, c = (q.positions[q.faces[:, i]] for i in range(3))
    area = np.repeat(np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2 / len(bary), len(bary))
    return pos, texels(image, uv), area


def save_map(image, path):
    """A map as the PNG its material names (the check sheet reads it) and as the DDS the game
    loads in its place. A PNG the game first cooks into a DDS of its own, after the batch that
    wears it was made: the flow's cars, whose paint is a mask of their own, then drew nothing at
    all (look-03), and each map was 0.12 s of a frame."""
    image.save(path)
    fast_dds.save(image, path.with_suffix('.dds'))


def cook_car(name, out):
    body, (length, width, height), _, _ = CARS[name]
    source = SRC / 'mesh' / f'{name}.glb'
    if not source.is_file():
        return None
    glb = fal_mesh.GLB(source)
    q = merged(glb.primitives())
    image = texture_of(glb)
    # along +x: the turn about z at which the footprint is narrowest
    xy = q.positions[:, :2]
    best = min((np.ptp(xy @ np.array([-math.sin(a), math.cos(a)])), a) for a in np.radians(np.arange(0, 180, .5)))
    turn(q, -best[1])
    # the size of the game's car of that body
    fal_mesh.fit([q], size=[length, width, height])
    # the nose at +x: the red of the tail lamps lies at the back; a model without them (a van's are
    # thin) has its headlamps, the pale glass low on an end, at the front
    pos, colour, area = surface(q, image)
    hue, sat, val = hsv(colour)
    red = ((hue < 14) | (hue > 346)) & (sat > .55) & (val > .3)
    low = (pos[:, 2] > height * .25) & (pos[:, 2] < height * .62)
    pale = (val > .72) & (sat < .2) & low & (np.abs(pos[:, 0]) > length * .36)
    if area[red].sum() > .02:
        back, why = float((pos[red, 0] * area[red]).sum() / area[red].sum()), 'tail lamps'
    elif area[pale].sum() > .02:
        back, why = -float((pos[pale, 0] * area[pale]).sum() / area[pale].sum()), 'headlamps'
    else:
        back, why = 0., 'unknown'
    if back > 0:
        turn(q, math.pi)
    base, palette, share = paint_maps(image)
    save_map(base, out / f'{name}.color.png')
    save_map(palette, out / f'{name}_pal.color.png')
    label = CAR_MAT + name
    (out / f'{name}.dae').write_bytes(fal_mesh.collada([q], {0: label}, name))
    size = np.ptp(q.positions, axis=0)
    return {'name': name, 'body': body, 'shape': f'{name}.dae', 'material': label, 'triangles': int(len(q.faces)),
            'size': [round(float(v), 3) for v in size], 'nose': why, 'paint': round(share, 3)}


class Rig:
    """A skinned and animated GLB (Meshy's): its mesh as it stands at a moment of its clip."""

    def __init__(self, path):
        glb = self.glb = fal_mesh.GLB(path)
        doc = glb.doc
        self.nodes = doc['nodes']
        self.names = {n.get('name'): i for i, n in enumerate(self.nodes)}
        self.parent = {c: i for i, n in enumerate(self.nodes) for c in n.get('children', [])}
        self.order = []
        todo = [i for i in range(len(self.nodes)) if i not in self.parent]
        while todo:
            i = todo.pop()
            self.order.append(i)
            todo += self.nodes[i].get('children', [])
        holder = next(n for n in self.nodes if 'mesh' in n and 'skin' in n)
        skin = doc['skins'][holder['skin']]
        self.joints = skin['joints']
        self.inverse = glb.accessor(skin['inverseBindMatrices']).astype(float).reshape(-1, 4, 4).transpose(0, 2, 1)
        pos, nrm, uv, faces, joints, weights, at = [], [], [], [], [], [], 0
        for prim in doc['meshes'][holder['mesh']]['primitives']:
            a = prim['attributes']
            p = glb.accessor(a['POSITION']).astype(float)
            pos.append(p)
            nrm.append(glb.accessor(a['NORMAL']).astype(float))
            t = glb.accessor(a['TEXCOORD_0']).astype(float)
            t[:, 1] = 1 - t[:, 1]
            uv.append(t)
            joints.append(glb.accessor(a['JOINTS_0']).astype(int))
            weights.append(glb.accessor(a['WEIGHTS_0']).astype(float))
            faces.append(glb.accessor(prim['indices']).reshape(-1, 3).astype(np.int64) + at)
            at += len(p)
        self.pos, self.nrm, self.uv, self.faces = (np.concatenate(v) for v in (pos, nrm, uv, faces))
        self.jidx, self.w = np.concatenate(joints), np.concatenate(weights)
        self.w = self.w / np.maximum(self.w.sum(1, keepdims=True), 1e-9)
        self.channels, self.duration = [], 0.
        for anim in doc.get('animations', [])[:1]:
            for ch in anim['channels']:
                sampler = anim['samplers'][ch['sampler']]
                times = glb.accessor(sampler['input']).astype(float)[:, 0]
                values = glb.accessor(sampler['output']).astype(float)
                if sampler.get('interpolation') == 'CUBICSPLINE':
                    values = values.reshape(len(times), 3, -1)[:, 1]
                self.channels.append((ch['target']['node'], ch['target']['path'], times, values))
                self.duration = max(self.duration, float(times[-1]))

    @staticmethod
    def _matrix(t, r, s):
        x, y, z, w = r / np.linalg.norm(r)
        m = np.eye(4)
        m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                              [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                              [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) @ np.diag(s)
        m[:3, 3] = t
        return m

    def world(self, at):
        """Every node's transform in the scene at `at` s of the clip."""
        trs = {}
        for i, n in enumerate(self.nodes):
            trs[i] = [np.array(n.get('translation', [0, 0, 0]), float), np.array(n.get('rotation', [0, 0, 0, 1]), float),
                      np.array(n.get('scale', [1, 1, 1]), float)]
        for node, path, times, values in self.channels:
            k = int(np.clip(np.searchsorted(times, at) - 1, 0, max(len(times) - 2, 0)))
            if len(times) == 1:
                v = values[0]
            else:
                f = float(np.clip((at - times[k]) / max(times[k + 1] - times[k], 1e-9), 0, 1))
                a, b = values[k], values[k + 1]
                if path == 'rotation':
                    if np.dot(a, b) < 0:
                        b = -b
                    v = a + (b - a) * f
                    v = v / np.linalg.norm(v)
                else:
                    v = a + (b - a) * f
            slot = {'translation': 0, 'rotation': 1, 'scale': 2}.get(path)
            if slot is not None:
                trs[node][slot] = v
        out = {}
        for i in self.order:
            n = self.nodes[i]
            local = (np.asarray(n['matrix'], float).reshape(4, 4, order='F') if 'matrix' in n
                     else self._matrix(*trs[i]))
            out[i] = out[self.parent[i]] @ local if i in self.parent else local
        return out

    def pose(self, at):
        """The mesh at `at` s in the game's axes (x, -z, y of glTF): positions, normals, the joints' places by name."""
        world = self.world(at)
        skin = np.stack([world[j] @ self.inverse[k] for k, j in enumerate(self.joints)])
        per = np.einsum('vk,vkij->vij', self.w, skin[self.jidx])
        pos = np.einsum('vij,vj->vi', per[:, :3, :3], self.pos) + per[:, :3, 3]
        nrm = np.einsum('vij,vj->vi', per[:, :3, :3], self.nrm)
        axes = fal_mesh.AXES[:3, :3]
        pos, nrm = pos @ axes.T, nrm @ axes.T
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        places = {n.get('name'): world[i][:3, 3] @ axes.T for i, n in enumerate(self.nodes)}
        return pos, nrm, places


def far_shape(q, cell=FAR_CELL, patch=1 / 12):
    """The shape on a grid of `cell` m: the vertices of a cell become one (a person at 60 m and
    beyond). Only vertices of one patch of the map join (a grid of `patch` of it): a vertex made of
    both sides of a seam would draw the map between them across its faces."""
    keys = np.concatenate([np.floor(q.positions / cell), np.floor(q.uv / patch)], axis=1).astype(np.int64)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.reshape(-1)
    count = np.bincount(inverse).astype(float)[:, None]
    pos = np.zeros((len(first), 3))
    nrm = np.zeros((len(first), 3))
    uv = np.zeros((len(first), 2))
    np.add.at(pos, inverse, q.positions)
    np.add.at(nrm, inverse, q.normals)
    np.add.at(uv, inverse, q.uv)
    faces = inverse[q.faces]
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    faces = faces[keep]
    # one of each pair of faces a collapse folded onto each other
    _, unique = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    faces = faces[np.sort(unique)]
    length = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.where(length > 1e-9, nrm / np.maximum(length, 1e-9), [[0, 0, 1.]])
    # the place of a vertex is its cell's whatever its patch: the two sides of a seam stay shut
    _, cell_of = np.unique(keys[first][:, :3], axis=0, return_inverse=True)
    cell_of = cell_of.reshape(-1)
    total, members = np.zeros((cell_of.max() + 1, 3)), np.zeros((cell_of.max() + 1, 1))
    np.add.at(total, cell_of, pos)
    np.add.at(members, cell_of, count)
    # and a face with two corners in one cell has no area left
    cells = cell_of[faces]
    faces = faces[(cells[:, 0] != cells[:, 1]) & (cells[:, 1] != cells[:, 2]) & (cells[:, 0] != cells[:, 2])]
    return fal_mesh.Primitive((total / members)[cell_of], nrm, uv / count, faces, 0)


def look_of(image, q, forward):
    """The colours of the clothes and the skin (sRGB 0..1) for the physical body that takes this
    walker's place (pedhit.lua): the middle colour of the chest, of the thighs and of the face."""
    colour = texels(image, q.uv)
    z = (q.positions[:, 2] - q.positions[:, 2].min()) / max(np.ptp(q.positions[:, 2]), 1e-6)
    side = np.abs(q.positions[:, 1])
    front = q.normals @ forward > .3
    pick = lambda mask: [round(float(v), 3) for v in np.median(colour[mask], axis=0)] if mask.sum() >= 4 else None
    # the face among hair, a hood and a collar: what has the hue of skin
    hue, sat, val = hsv(colour)
    skin = (hue > 4) & (hue < 42) & (sat > .15) & (sat < .65) & (val > .35)
    return {'shirt': pick((z > .62) & (z < .78) & (side < .14)) or [.4, .4, .4],
            'pants': pick((z > .25) & (z < .42)) or [.2, .2, .25],
            'skin': pick((z > .86) & (z < .95) & front & (side < .08) & skin) or [.8, .62, .5]}


# A figure's physical body (ped_body.py): the part of the body each joint of Meshy's rig moves
BODY_PART = {'Hips': 'trunk', 'Spine02': 'trunk', 'Spine01': 'trunk', 'Spine': 'trunk', 'LeftShoulder': 'trunk',
             'RightShoulder': 'trunk', 'neck': 'head', 'Head': 'head', 'head_end': 'head', 'headfront': 'head'}
BODY_LIMBS = {'Arm': 'upper_', 'ForeArm': 'fore_', 'Hand': 'fore_', 'UpLeg': 'thigh_', 'Leg': 'shin_', 'Foot': 'foot_',
              'ToeBase': 'foot_'}


def cook_body(name, rig, at, scale, yaw, q, out, height):
    """The figure as the body that takes its place when a car hits it: the nodes of ped_body's
    skeleton at the figure's own joints in the pose `at` of the clip (q: that pose's shape), and the
    shape cut into the body's parts, a mesh a part named for its flexbody. A vertex belongs to the
    part its weights favour; a face that spans two parts is in both, so a bent joint shows no gap.
    Vehicle space: forward -y, up +z. Returns the manifest entry."""
    import ped_body
    model = 'e2r_' + name
    pos, _, places = rig.pose(at)
    hips = places['Hips']
    c, s = math.cos(yaw), math.sin(yaw)
    low = float((pos[:, 2] * scale).min())

    def at_joint(joint):
        p = (places[joint] - [hips[0], hips[1], 0]) * scale
        return np.array([c * p[0] - s * p[1], s * p[0] + c * p[1], p[2] - low])

    J = {n.get('name'): at_joint(n.get('name')) for n in (rig.nodes[j] for j in rig.joints)}
    fwd, up = np.array([1., 0, 0]), np.array([0, 0, 1.])
    unit = lambda v: v / max(np.linalg.norm(v), 1e-9)
    mid = lambda a, b: (a + b) / 2
    # which of the rig's sides is the figure's left (+y, as it faces +x)
    sides = {('l' if J[pre + 'UpLeg'][1] > J[other + 'UpLeg'][1] else 'r'): pre
             for pre, other in (('Left', 'Right'), ('Right', 'Left'))}
    N, part_of = {}, dict(BODY_PART)
    for tag, pre in sides.items():
        side = 1 if tag == 'l' else -1
        for joint, part in BODY_LIMBS.items():
            part_of[pre + joint] = part + tag
        h, k, a, toe = J[pre + 'UpLeg'], J[pre + 'Leg'], J[pre + 'Foot'], J[pre + 'ToeBase']
        foot = toe - a
        foot[2] = 0
        foot = unit(foot) if np.linalg.norm(foot) > 1e-3 else fwd
        across = np.cross(up, foot) * side
        sole = toe - up * min(.025, toe[2])
        N['p' + tag], N['k' + tag], N['a' + tag] = h, k, a
        N['t' + tag] = sole + foot * .06
        heel = a - foot * .06
        N['h' + tag] = np.array([heel[0], heel[1], max(min(sole[2], a[2] - .05), 0)])
        N['o' + tag] = mid(N['t' + tag], N['h' + tag]) + across * .05 + up * .03
        sh, e, w = J[pre + 'Arm'], J[pre + 'ForeArm'], J[pre + 'Hand']
        N['c' + tag], N['e' + tag] = sh, e
        N['w' + tag] = w + unit(w - e) * .05
        # two fins a segment, off its line: one forward, one outward
        for fin, a0, a1, r in (('q', h, k, .08), ('s', k, a, .09), ('u', sh, e, .07), ('f', e, N['w' + tag], .06)):
            seg = unit(a1 - a0)
            ahead = unit(fwd - seg * (fwd @ seg))
            out_ = unit(np.cross(seg, ahead)) * (1 if np.cross(seg, ahead)[1] * side > 0 else -1)
            first, second = (ahead, out_) if fin in 'qs' else (out_, ahead)
            N[fin + tag] = mid(a0, a1) + first * r
            N[fin + tag + 'x'] = mid(a0, a1) + second * r
    pelvis, chest = mid(N['pl'], N['pr']), J['Spine']
    N['pf'], N['pb'] = pelvis + fwd * .10 + up * .05, pelvis - fwd * .10 + up * .05
    N['cf'], N['cb'] = chest + fwd * .12 - up * .05, chest - fwd * .11 - up * .05
    N['n'] = J['neck'] + up * .03
    N['hd'] = mid(J['Head'], J['head_end']) + fwd * .01
    N['hb'] = N['hd'] - fwd * .09 - up * .03
    order = list(ped_body.skeleton())
    assert set(order) == set(N), sorted(set(order) ^ set(N))
    nodes = {n: [round(float(v), 4) for v in ped_body.to_vehicle(N[n])] for n in order}

    # the mesh by part
    names = [rig.nodes[j].get('name') for j in rig.joints]
    parts = sorted(set(part_of.values()))
    share = np.zeros((len(rig.w), len(parts)))
    for column in range(rig.jidx.shape[1]):
        index = np.array([parts.index(part_of[names[j]]) for j in rig.jidx[:, column]])
        np.add.at(share, (np.arange(len(index)), index), rig.w[:, column])
    vertex_part = share.argmax(1)
    face_parts = vertex_part[q.faces]
    meshes = {}
    for k, part in enumerate(parts):
        faces = q.faces[(face_parts == k).any(1)]
        used, inverse = np.unique(faces, return_inverse=True)
        v = lambda a: np.stack([a[:, 1], -a[:, 0], a[:, 2]], 1)
        meshes[f'{model}_{part}'] = fal_mesh.Primitive(v(q.positions[used]), v(q.normals[used]), q.uv[used],
                                                       inverse.reshape(-1, 3), 0)
    label = 'e2r_pedv_' + name
    folder = out.parent.parent / BODY_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f'{model}.dae').write_bytes(parts_collada(meshes, label))
    return {'model': model, 'dae': f'{model}.dae', 'material': label, 'nodes': nodes,
            # a person's weight for the height (a body mass index of 22.5)
            'mass': round(22.5 * height * height, 1),
            'refZ': round(float(N['pf'][2]), 3), 'refAhead': round(float(N['pf'][0]), 3),
            'triangles': int(sum(len(m.faces) for m in meshes.values()))}


def parts_collada(meshes, label):
    """A Collada of named meshes (a vehicle's flexbodies find theirs by name), one material."""
    import xml.etree.ElementTree as ET
    NS = fal_mesh.NS
    ET.register_namespace('', NS)

    def add(parent, tag, text=None, **attrs):
        node = ET.SubElement(parent, f'{{{NS}}}{tag}', {k: str(v) for k, v in attrs.items()})
        node.text = text
        return node
    root = ET.Element(f'{{{NS}}}COLLADA', version='1.4.1')
    asset = add(root, 'asset')
    add(asset, 'unit', name='meter', meter='1')
    add(asset, 'up_axis', 'Z_UP')
    effect = add(add(root, 'library_effects'), 'effect', id=f'{label}-fx')
    technique = add(add(effect, 'profile_COMMON'), 'technique', sid='common')
    add(add(add(technique, 'lambert'), 'diffuse'), 'color', '1 1 1 1')
    add(add(add(root, 'library_materials'), 'material', id=label, name=label), 'instance_effect', url=f'#{label}-fx')
    geometries = add(root, 'library_geometries')
    visual = add(add(root, 'library_visual_scenes'), 'visual_scene', id='Scene')
    for name, q in meshes.items():
        mesh = add(add(geometries, 'geometry', id=f'{name}-g', name=name), 'mesh')
        for suffix, array, params in (('pos', q.positions, 'XYZ'), ('nrm', q.normals, 'XYZ'), ('uv', q.uv, 'ST')):
            src = add(mesh, 'source', id=f'{name}-{suffix}')
            add(src, 'float_array', ' '.join(format(float(v), '.6g') for v in array.ravel()),
                id=f'{name}-{suffix}-array', count=array.size)
            accessor = add(add(src, 'technique_common'), 'accessor', source=f'#{name}-{suffix}-array',
                           count=len(array), stride=len(params))
            for param in params:
                add(accessor, 'param', name=param, type='float')
        add(add(mesh, 'vertices', id=f'{name}-vtx'), 'input', semantic='POSITION', source=f'#{name}-pos')
        triangles = add(mesh, 'triangles', material=label, count=len(q.faces))
        add(triangles, 'input', semantic='VERTEX', source=f'#{name}-vtx', offset=0)
        add(triangles, 'input', semantic='NORMAL', source=f'#{name}-nrm', offset=1)
        add(triangles, 'input', semantic='TEXCOORD', source=f'#{name}-uv', offset=2, set=0)
        add(triangles, 'p', ' '.join(map(str, np.repeat(q.faces.ravel(), 3))))
        node = add(visual, 'node', id=name, name=name)
        bind = add(add(add(node, 'instance_geometry', url=f'#{name}-g'), 'bind_material'), 'technique_common')
        add(add(bind, 'instance_material', symbol=label, target=f'#{label}'), 'bind_vertex_input',
            semantic='UVMap', input_semantic='TEXCOORD', input_set=0)
    add(add(root, 'scene'), 'instance_visual_scene', url='#Scene')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def cook_ped(name, out):
    height = PEDS[name][0]
    folder = SRC / 'rig' / name
    clips = {'walk': folder / f'{name}_walking_glb.glb', 'stand': folder / f'{name}_animation_glb_2.glb',
             'sit': folder / f'{name}_animation_glb_3.glb'}
    if not all(path.is_file() for path in clips.values()):
        return None
    walk = Rig(clips['walk'])
    image = texture_of(walk.glb)
    save_map(image.resize((MAP, MAP), Image.LANCZOS), out / f'{name}.color.png')
    label = PED_MAT + name

    def shape(rig, at, scale, yaw):
        pos, nrm, places = rig.pose(at)
        hips = places['Hips']
        pos = pos - [hips[0], hips[1], 0]
        q = fal_mesh.Primitive(pos * scale, nrm, rig.uv.copy(), rig.faces.copy(), 0)
        turn(q, yaw)
        q.positions[:, 2] -= q.positions[:, 2].min()
        return q

    def facing(rig, at):
        """The turn about z that brings the way the feet point to +x."""
        _, _, places = rig.pose(at)
        toe = (places['LeftToeBase'] + places['RightToeBase']) / 2 - (places['LeftFoot'] + places['RightFoot']) / 2
        return -math.atan2(toe[1], toe[0])

    # the stand: the idle's first moment; its height sets the scale of every pose
    idle = Rig(clips['stand'])
    pos, _, _ = idle.pose(0)
    scale = height / max(np.ptp(pos[:, 2]), 1e-6)
    stand = shape(idle, 0, scale, facing(idle, 0))
    # the walk: one stride, from the moment the left foot passes the right one going forward
    yaw = facing(walk, 0)
    fwd = np.array([math.cos(-yaw), math.sin(-yaw), 0])
    times = np.linspace(0, walk.duration, 97)
    lead = []
    for at in times:
        _, _, places = walk.pose(at)
        lead.append(float((places['LeftFoot'] - places['RightFoot']) @ fwd))
    lead = np.array(lead)
    ups = [k for k in range(len(lead) - 1) if lead[k] <= 0 < lead[k + 1]]
    if len(ups) >= 2:
        start, stride = float(times[ups[0]]), float(times[ups[1]] - times[ups[0]])
    else:
        start, stride = float(times[ups[0]]) if ups else 0., walk.duration
    shapes = {}
    for k in range(POSES):
        at = (start + stride * k / POSES) % max(walk.duration, 1e-6)
        shapes[f'walk{k}'] = shape(walk, at, scale, yaw)
    shapes['stand'] = stand
    seat = Rig(clips['sit'])
    # the clip's first moment: upright, hands on the thighs (later it leans on its knees)
    shapes['sit'] = shape(seat, 0, scale, facing(seat, 0))
    shapes['far'] = far_shape(shapes['walk0'])
    # the body that takes the walker's place when it is hit: the first step of the walk (the leg
    # passing, the arms by the sides: the pose nearest to all the others)
    body = cook_body(name, walk, start % max(walk.duration, 1e-6), scale, yaw, shapes['walk0'], out, height)
    files = {}
    for key, q in shapes.items():
        file = f'{name}_{key}.dae'
        (out / file).write_bytes(fal_mesh.collada([q], {0: label}, f'{name}_{key}'))
        files[key] = file
    return {'name': name, 'height': height, 'material': label, 'shapes': files, 'triangles': int(len(stand.faces)),
            'farTriangles': int(len(shapes['far'].faces)), 'stride': round(stride, 3),
            'look': look_of(image, stand, np.array([1., 0, 0])), 'body': body}


def materials(manifest):
    """The models' materials by folder: {folder: {name: material}} (paths filled in by level_files)."""
    cars, peds = {}, {}
    for car in manifest['cars']:
        cars[car['material']] = {'name': car['material'], 'mapTo': car['material'], 'class': 'Material', 'version': 1.5,
                                 'Stages': [{'baseColorMap': car['name'] + '.color.png', 'colorPaletteMap': car['name'] + '_pal.color.png',
                                             'instanceDiffuse': True, 'roughnessFactor': .34, 'metallicFactor': .3,
                                             'clearCoatFactor': .4, 'clearCoatRoughnessFactor': .2}, {}, {}, {}]}
    for ped in manifest['peds']:
        peds[ped['material']] = {'name': ped['material'], 'mapTo': ped['material'], 'class': 'Material', 'version': 1.5,
                                 'Stages': [{'baseColorMap': ped['name'] + '.color.png', 'roughnessFactor': .86}, {}, {}, {}]}
    return {FLOW_DIR: cars, PEOPLE_DIR: peds}


# Parked cars (generator.lua ROADS.parkedStatic): each model in three paints of a street's own,
# the paint baked into its map (a Forest copy has no colour of its own), its shape a copy that names
# that material. Kyiv's kerbs, 19.12 (Pryluzhna's photos 08, 11, 16): white, silver, grey and black
# most, a few dark blue, wine, beige and green.
PARKED_DIR, PARKED_MAT, PARKED_PX = 'art/parked', 'e2r_parkm_', 512
PAINTS = {'white': (.97, .97, .96), 'silver': (.70, .71, .73), 'grey': (.42, .43, .45), 'black': (.07, .07, .08),
          'blue': (.10, .16, .32), 'wine': (.38, .07, .09), 'beige': (.66, .58, .45), 'green': (.14, .24, .17)}
PARKED_PAINTS = [('white', 'black', 'silver'), ('silver', 'grey', 'blue'), ('white', 'wine', 'grey'),
                 ('black', 'silver', 'beige'), ('white', 'grey', 'black'), ('silver', 'black', 'green'),
                 ('white', 'silver', 'grey'), ('grey', 'white', 'blue')]


def parked_variants(manifest):
    """[(name, car, paint)] of the parked copies, in the order generator.lua picks them by."""
    return [(f"{car['name']}_{paint}", car, paint)
            for car, paints in zip(manifest['cars'], PARKED_PAINTS) for paint in paints]


def bake_paint(base, palette, paint):
    """The map with its paint in: the shade (the texel's grey) times the colour where the mask is,
    and where the chroma green the mask's soft edge left in the map shows (a white car's roof
    came out with a green film, eyeH 19.12)."""
    rgb = np.asarray(base.convert('RGB'), dtype=np.float32) / 255
    m = np.asarray(palette.convert('RGB'), dtype=np.float32)[..., 0] / 255
    hue, sat, val = hsv(rgb)
    green = np.clip(1 - np.abs(hue - 120) / 50, 0, 1) * np.clip((sat - .08) / .2, 0, 1)
    m = np.clip(np.maximum(m * 1.3, green), 0, 1)[..., None]
    grey = rgb.max(axis=2, keepdims=True) * .92
    out = rgb * (1 - m) + grey * np.array(PAINTS[paint], np.float32) * m
    return Image.fromarray((np.clip(out, 0, 1) * 255 + .5).astype(np.uint8))


# The parked copy's far detail level: its vertices clustered on a PARKED_FAR_CELL m grid (500-750 of
# 2400-2700 triangles), drawn
# under PARKED_FAR_PX on screen (~120 m away at 1600 px) down to PARKED_FAR_MIN (~450 m), past which it
# is not drawn. A street holds a hundred and more of them in a tile: 2400 triangles each at any
# distance (fal_mesh.collada writes one level).
PARKED_FAR_CELL, PARKED_FAR_PX, PARKED_FAR_MIN = .3, 60, 15


def cluster_lod(pos, uv, faces, cell):
    """(positions, uvs, faces) of a mesh whose vertices are merged per grid cell: a vertex of each
    cell (its first) stands for the rest; faces that lose a corner go."""
    key = np.floor(pos / cell).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.ravel()
    f = inverse[faces]
    keep = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    f = f[keep]
    # one face per corner set
    _, once = np.unique(np.sort(f, axis=1), axis=0, return_index=True)
    f = f[np.sort(once)]
    return pos[first], uv[first] if uv is not None else None, f


def with_far_level(dae, name, cell=PARKED_FAR_CELL, size=PARKED_FAR_PX, least=PARKED_FAR_MIN):
    """The DAE text (fal_mesh.collada's, one geometry g0 at detail 100) with a far level of its
    own: the same mesh clustered (cluster_lod), node `{name}_a{least}`; the near one keeps 100."""
    def floats(sid):
        m = re.search(r'<float_array id="' + sid + r'-array" count="\d+">([^<]*)</float_array>', dae)
        return np.array(m.group(1).split(), dtype=np.float64)
    pos = floats('g0-pos').reshape(-1, 3)
    uv = floats('g0-uv').reshape(-1, 2) if 'g0-uv-array' in dae else None
    tri = re.search(r'<triangles material="([^"]+)" count="(\d+)">(.*?)<p>([^<]*)</p>', dae, re.S)
    label = tri.group(1)
    stride = 3 if uv is not None else 2
    idx = np.array(tri.group(4).split(), dtype=np.int64).reshape(-1, 3, stride)[..., 0]
    p2, uv2, f2 = cluster_lod(pos, uv, idx, cell)
    # normals of the merged mesh (area-weighted)
    n = np.zeros_like(p2)
    fn = np.cross(p2[f2[:, 1]] - p2[f2[:, 0]], p2[f2[:, 2]] - p2[f2[:, 0]])
    for k in range(3):
        np.add.at(n, f2[:, k], fn)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)

    def arr(sid, a):
        return (f'<source id="{sid}"><float_array id="{sid}-array" count="{a.size}">'
                + ' '.join(format(float(v), '.6g') for v in a.ravel())
                + f'</float_array><technique_common><accessor source="#{sid}-array" count="{len(a)}" '
                + f'stride="{a.shape[1]}">' + ''.join(f'<param name="{c}" type="float" />' for c in ('XYZ' if a.shape[1] == 3 else 'ST'))
                + '</accessor></technique_common></source>')
    inputs = '<input semantic="VERTEX" source="#gf-vtx" offset="0" /><input semantic="NORMAL" source="#gf-nrm" offset="1" />'
    if uv2 is not None:
        inputs += '<input semantic="TEXCOORD" source="#gf-uv" offset="2" set="0" />'
    indices = ' '.join(map(str, np.repeat(f2.ravel(), stride)))
    geometry = ('<geometry id="gf" name="gf"><mesh>' + arr('gf-pos', p2) + arr('gf-nrm', n)
                + (arr('gf-uv', uv2) if uv2 is not None else '')
                + '<vertices id="gf-vtx"><input semantic="POSITION" source="#gf-pos" /></vertices>'
                + f'<triangles material="{label}" count="{len(f2)}">{inputs}<p>{indices}</p></triangles></mesh></geometry>')
    bind = (f'<instance_material symbol="{label}" target="#{label}">'
            + ('<bind_vertex_input semantic="UVMap" input_semantic="TEXCOORD" input_set="0" />' if uv2 is not None else '')
            + '</instance_material>')
    node = (f'<node id="{name}_a{least}" name="{name}_a{least}"><instance_geometry url="#gf"><bind_material>'
            f'<technique_common>{bind}</technique_common></bind_material></instance_geometry></node>')
    dae = dae.replace('</library_geometries>', geometry + '</library_geometries>', 1)
    # the near level: from `size` px (its node's number)
    dae = re.sub(r'(<node id=")([^"]+)_a100(" name=")([^"]+)_a100(")', lambda m: f'{m.group(1)}{m.group(2)}_a{size}{m.group(3)}{m.group(4)}_a{size}{m.group(5)}', dae, count=1)
    i = dae.index('<node id="start01" name="start01">') + len('<node id="start01" name="start01">')
    return dae[:i] + node + dae[i:], len(f2)


def parked_files(level, manifest, out):
    """The parked copies for the planet: {path: bytes} and the shapes' list (traffic_models.json)."""
    files, mats, shapes = {}, {}, []
    root = f'levels/{level}/{PARKED_DIR}/'
    cache = out / PARKED_DIR
    cache.mkdir(parents=True, exist_ok=True)
    for name, car, paint in parked_variants(manifest):
        label = PARKED_MAT + name
        dds = cache / f'{name}.color.dds'
        if not dds.is_file():
            base = Image.open(out / FLOW_DIR / f"{car['name']}.color.png")
            palette = Image.open(out / FLOW_DIR / f"{car['name']}_pal.color.png")
            image = bake_paint(base, palette, paint).resize((PARKED_PX, PARKED_PX), Image.LANCZOS)
            fast_dds.save(image, dds)
        files[root + dds.name] = dds.read_bytes()
        dae = (out / FLOW_DIR / car['shape']).read_text(encoding='utf8')
        flow = car['material']
        # the label and its effect's id; a longer label that starts with this one is not this one
        dae = re.sub(re.escape(flow) + r'(?=[-"<\s])', label, dae)
        try:
            dae, _ = with_far_level(dae, car['name'])
        except (AttributeError, ValueError):
            pass                                  # not fal_mesh.collada's: the one level it has
        files[root + f'{name}.dae'] = dae.encode('utf8')
        mats[label] = {'name': label, 'mapTo': label, 'class': 'Material', 'version': 1.5,
                       'Stages': [{'baseColorMap': '/' + root + f'{name}.color.png', 'roughnessFactor': .34,
                                   'metallicFactor': .3, 'clearCoatFactor': .4, 'clearCoatRoughnessFactor': .2},
                                  {}, {}, {}]}
        shapes.append('/' + root + f'{name}.dae')
    files[root + 'parked.materials.json'] = json.dumps(mats, indent=1)
    return files, shapes


def cooked():
    return OUT / VERSION


def build(only=None):
    """The shapes and maps of every model whose sources are there, into cooked(); returns the manifest."""
    out = cooked()
    (out / FLOW_DIR).mkdir(parents=True, exist_ok=True)
    (out / PEOPLE_DIR).mkdir(parents=True, exist_ok=True)
    manifest = {'version': VERSION, 'cars': [], 'peds': []}
    for name in CARS:
        if not only or name in only:
            car = cook_car(name, out / FLOW_DIR)
            if car:
                manifest['cars'].append(car)
    for name in PEDS:
        if not only or name in only:
            ped = cook_ped(name, out / PEOPLE_DIR)
            if ped:
                manifest['peds'].append(ped)
    (out / 'models.json').write_text(json.dumps(manifest, indent=1), encoding='utf8')
    return manifest


def level_files(level):
    """The cooked models for the planet ZIP (build_mod.py): {} when nothing is cooked."""
    out = cooked()
    index = out / 'models.json'
    if not index.is_file():
        return {}
    manifest = json.loads(index.read_text(encoding='utf8'))
    files = {}
    for folder, mats in materials(manifest).items():
        root = f'levels/{level}/{folder}/'
        for material in mats.values():
            stage = material['Stages'][0]
            for field in ('baseColorMap', 'colorPaletteMap'):
                if field in stage:
                    # the DDS goes into the planet under the PNG's name with its own suffix: the
                    # game loads it where the material names the PNG
                    source = out / folder / stage[field]
                    packed = source.with_suffix('.dds') if source.with_suffix('.dds').is_file() else source
                    files[root + packed.name] = packed.read_bytes()
                    stage[field] = '/' + root + stage[field]
        if mats:
            files[root + 'fal.materials.json'] = json.dumps(mats, indent=1)
    for car in manifest['cars']:
        files[f'levels/{level}/{FLOW_DIR}/{car["shape"]}'] = (out / FLOW_DIR / car['shape']).read_bytes()
    for ped in manifest['peds']:
        for file in ped['shapes'].values():
            files[f'levels/{level}/{PEOPLE_DIR}/{file}'] = (out / PEOPLE_DIR / file).read_bytes()
    parked, parkedShapes = parked_files(level, manifest, out)
    files.update(parked)
    # what the Lua side reads (world.lua M.trafficModels): the shapes by body, the people and their
    # looks, the parked copies (native.lua passes them to the generator)
    files[f'levels/{level}/art/traffic_models.json'] = json.dumps({
        'parked': parkedShapes,
        'cars': [{'name': c['name'], 'body': c['body'], 'shape': f'/levels/{level}/{FLOW_DIR}/{c["shape"]}'} for c in manifest['cars']],
        'peds': [{'name': q['name'], 'look': q['look'],
                  # its physical body (ped_body.figure_files): the vehicle, and where its ref node stands
                  'body': q.get('body') and {'model': q['body']['model'], 'refZ': q['body']['refZ'],
                                             'refAhead': q['body']['refAhead']},
                  'shapes': {k: f'/levels/{level}/{PEOPLE_DIR}/{v}' for k, v in q['shapes'].items()}} for q in manifest['peds']]})
    return files


# --- a look without the game ---------------------------------------------------------------------
def preview(q, image, view, size=360, tint=None, palette=None):
    """The shape drawn from `view` ('side', 'front', 'top', 'quarter') with its map, flat lit: a
    check of the turn, the scale and the paint before the game sees it."""
    turns = {'side': (0, 0), 'front': (90, 0), 'top': (0, 90), 'quarter': (-35, 20)}
    yaw, pitch = (math.radians(v) for v in turns[view])
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    # screen x: across the view, screen y: up, depth: towards the viewer (who looks along -y turned)
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1.]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    p = q.positions @ rz.T @ rx.T
    sx, sz, depth = p[:, 0], p[:, 2], -p[:, 1]
    span = max(np.ptp(sx), np.ptp(sz)) * 1.08
    px = ((sx - (sx.min() + sx.max()) / 2) / span + .5) * size
    py = (.5 - (sz - (sz.min() + sz.max()) / 2) / span) * size
    tex = np.asarray(image.convert('RGB').resize((512, 512)), dtype=np.float32) / 255
    if tint is not None and palette is not None:
        m = np.asarray(palette.convert('RGB').resize((512, 512)), dtype=np.float32)[..., :1] / 255
        tex = tex * (1 - m) + tex * np.array(tint) * m
    canvas = np.ones((size, size, 3), dtype=np.float32) * .78
    zbuf = np.full((size, size), -1e9)
    light = np.array([.3, -.6, .74])
    n_view = q.normals @ rz.T @ rx.T
    for f in q.faces:
        x, y = px[f], py[f]
        x0, x1 = int(max(0, math.floor(x.min()))), int(min(size - 1, math.ceil(x.max())))
        y0, y1 = int(max(0, math.floor(y.min()))), int(min(size - 1, math.ceil(y.max())))
        if x0 > x1 or y0 > y1:
            continue
        area = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if abs(area) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
        w0 = ((x[1] - gx) * (y[2] - gy) - (x[2] - gx) * (y[1] - gy)) / area
        w1 = ((x[2] - gx) * (y[0] - gy) - (x[0] - gx) * (y[2] - gy)) / area
        w2 = 1 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        d = w0 * depth[f[0]] + w1 * depth[f[1]] + w2 * depth[f[2]]
        box = zbuf[y0:y1 + 1, x0:x1 + 1]
        hit = inside & (d > box)
        if not hit.any():
            continue
        u = w0 * q.uv[f[0], 0] + w1 * q.uv[f[1], 0] + w2 * q.uv[f[2], 0]
        v = w0 * q.uv[f[0], 1] + w1 * q.uv[f[1], 1] + w2 * q.uv[f[2], 1]
        tx = np.clip((u % 1) * 512, 0, 511).astype(int)
        ty = np.clip((1 - v % 1) * 512, 0, 511).astype(int)
        shade = .55 + .45 * max(0., float(n_view[f].mean(0) @ light))
        box[hit] = d[hit]
        canvas[y0:y1 + 1, x0:x1 + 1][hit] = tex[ty[hit], tx[hit]] * shade
    return Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8))


def read_dae(path):
    """A shape this module wrote, back as a primitive (for preview)."""
    import xml.etree.ElementTree as ET
    ns = {'c': fal_mesh.NS}
    root = ET.parse(path).getroot()
    arrays = {}
    for source in root.iterfind('.//c:source', ns):
        values = np.array(source.find('c:float_array', ns).text.split(), dtype=float)
        stride = int(source.find('.//c:accessor', ns).get('stride'))
        arrays[source.get('id').rsplit('-', 1)[-1]] = values.reshape(-1, stride)
    idx = np.array(root.find('.//c:triangles/c:p', ns).text.split(), dtype=np.int64).reshape(-1, 3, 3)[:, :, 0]
    return fal_mesh.Primitive(arrays['pos'], arrays['nrm'], arrays['uv'], idx, 0)


def sheet(manifest, path):
    """Every cooked model on one picture: the cars from the side, the front and above in two
    paints, the people's poses from the side and the front."""
    out = cooked()
    rows = []
    for car in manifest['cars']:
        q = read_dae(out / FLOW_DIR / car['shape'])
        base = Image.open(out / FLOW_DIR / (car['name'] + '.color.png'))
        pal = Image.open(out / FLOW_DIR / (car['name'] + '_pal.color.png'))
        rows.append([preview(q, base, 'side', tint=(.55, .07, .06), palette=pal), preview(q, base, 'front', tint=(.86, .86, .84), palette=pal),
                     preview(q, base, 'top', tint=(.1, .17, .35), palette=pal), preview(q, base, 'quarter', tint=(.05, .05, .06), palette=pal)])
    for ped in manifest['peds']:
        base = Image.open(out / PEOPLE_DIR / (ped['name'] + '.color.png'))
        row = []
        for key, view in (('stand', 'front'), ('walk0', 'side'), ('walk2', 'side'), ('walk4', 'side'), ('walk6', 'side'), ('sit', 'side'), ('far', 'front')):
            row.append(preview(read_dae(out / PEOPLE_DIR / ped['shapes'][key]), base, view, size=240))
        rows.append(row)
    if not rows:
        return
    width = max(sum(im.width for im in row) for row in rows)
    canvas = Image.new('RGB', (width, sum(row[0].height for row in rows)), 'white')
    y = 0
    for row in rows:
        x = 0
        for im in row:
            canvas.paste(im, (x, y))
            x += im.width
        y += row[0].height
    canvas.save(path, quality=88)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--generate', action='store_true', help='make the missing sources with fal (paid)')
    p.add_argument('--only', help='comma list of model names')
    p.add_argument('--stage', choices=('image', 'mesh', 'rig'), default='rig', help='--generate stops after this step')
    p.add_argument('--build', action='store_true', help='cook the sources into shapes (no call)')
    p.add_argument('--sheet', type=Path, help='with --build: a picture of every cooked model')
    a = p.parse_args()
    only = set(a.only.split(',')) if a.only else None
    if a.generate:
        if a.stage == 'image':
            names = [n for n in list(CARS) + list(PEDS) if not only or n in only]
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda n: image(n, (CARS[n][-1] + CAR_STYLE) if n in CARS else (PEDS[n][-1] + PED_STYLE)), names))
        else:
            generate(only, a.stage)
    if a.build:
        manifest = build(only)
        for item in manifest['cars'] + manifest['peds']:
            print(json.dumps({k: v for k, v in item.items() if k not in ('shapes', 'body')}))
        if a.sheet:
            sheet(manifest, a.sheet)


if __name__ == '__main__':
    main()
