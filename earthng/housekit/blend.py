"""Builds the houses in Blender: their three levels of detail, the light that settles in the corners
of each (ambient occlusion, into the colours of the vertices), portraits and an editable .blend.

  blender -b -P earthng/housekit/blend.py -- [--only name,name] [--part 0/3] [--look] [--blend file]
                                             [--export] [--out out/housekit]

  --look     a portrait of each house, <out>/look/<name>.png (Cycles, the sun of a June morning)
  --row      one picture of several houses side by side, <out>/row_<name>.png
  --export   <out>/mesh/<name>.npz for cook.py
  --set fronts   the feet and balconies of blocks of flats (fronts.py) in place of the houses
"""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
ROOT = HERE.parents[1]

from housekit import fronts, plans, styles  # noqa: E402
from housekit.geo import Mesh, area, newell, sub, unit  # noqa: E402

RAYS, REACH = 28, 3.2


SHEETS = ('open', 'trim', 'shop')
SETS = {'houses': styles, 'fronts': fronts}


def build(row, detail, waves):
    if len(row) == 6 and row[4] in fronts.PLANS:
        return fronts.build(row, detail)
    name, plan, (L, W), style, options, seed, _ = row
    m = Mesh(detail)
    # the relief runs with the picture's own waves where it shows them plainly
    pitch, phase, strength = waves.get(style['look']['roof'], (0, 0, 0))
    if strength > .5:
        style = dict(style, look=dict(style['look'], wave=(pitch, phase)))
    plans.PLANS[plan](m, L, W, style, seed, options)
    return m


# --- the light in the corners ------------------------------------------------------------------
def hemisphere(n):
    out, golden = [], math.pi * (3 - math.sqrt(5))
    for k in range(n):
        z2 = (k + .5) / n
        r = math.sqrt(z2)
        a = golden * k
        out.append((math.cos(a) * r, math.sin(a) * r, math.sqrt(1 - z2)))
    return out


DIRS = hemisphere(RAYS)


def occlusion(m, ground=True, wall=False):
    """For each polygon the share of the open sky and surroundings its corners see, 0..1. wall: the
    piece hangs on one, at y = 0, that is not in its mesh."""
    verts, faces = [], []
    for k, (_, pts, _, _) in enumerate(m.polys):
        if k in m.soft:
            continue
        faces.append(list(range(len(verts), len(verts) + len(pts))))
        verts += pts
    if ground:
        k = len(verts)
        verts += [(-60, -60, -.02), (60, -60, -.02), (60, 60, -.02), (-60, 60, -.02)]
        faces.append([k, k + 1, k + 2, k + 3])
    if wall:
        k = len(verts)
        verts += [(-60, .01, -30), (60, .01, -30), (60, .01, 30), (-60, .01, 30)]
        faces.append([k, k + 1, k + 2, k + 3])
    tree = BVHTree.FromPolygons(verts, faces, epsilon=0.)
    seen, out = {}, []
    for mat, pts, _, _ in m.polys:
        n = unit(newell(pts))
        c = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
        side = Vector(n).orthogonal().normalized()
        up = Vector(n).cross(side)
        basis = Matrix((side, up, Vector(n))).transposed()
        rays = None
        row = []
        for p in pts:
            key = (round(p[0], 2), round(p[1], 2), round(p[2], 2), round(n[0], 1), round(n[1], 1), round(n[2], 1))
            v = seen.get(key)
            if v is None:                               # (a buried corner is -1)
                rays = rays or [basis @ Vector(d) for d in DIRS]
                d = sub(c, p)
                far = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1
                # (a roof's faces run from eave to ridge: their corners hide under the caps and porches)
                k = min(.8 if mat[:2] == 'r:' else .06, far * .3) / far
                o = Vector((p[0] + d[0] * k + n[0] * .012, p[1] + d[1] * k + n[1] * .012, max(p[2] + d[2] * k + n[2] * .012, .02) if ground else p[2] + d[2] * k + n[2] * .012))
                lost, behind = 0., 0
                for r in rays:
                    _, face, _, hit = tree.ray_cast(o, r, REACH)
                    if hit is not None:
                        lost += 1 - (hit / REACH) ** .8
                        behind += face.dot(r) > 0
                v = seen[key] = -1. if behind > RAYS / 2 else 1 - lost / RAYS
            row.append(v)
        # a corner that lies inside another body (a wall's behind a lintel, a slope's under a gable
        # that stands on it) meets the backs of its faces and says nothing about the rest of its own
        open_ = [v for v in row if v >= 0]
        if len(open_) < len(row):
            row = [v if v >= 0 else sum(open_) / len(open_) if open_ else .5 for v in row]
        light = [v for v in row if v > .15]
        if len(light) < len(row) and light and max(light) > .5:
            row = [v if v > .15 else sum(light) / len(light) * .9 for v in row]
        out.append(row)
    return out


def shade(v):
    """What the vertex colour holds (sRGB bytes read as such by the game): corners fall to .42."""
    return .34 + .66 * min(1., v * 1.12) ** .85


# --- materials --------------------------------------------------------------------------------
class Kit:
    def __init__(self, art):
        self.art = art
        self.cells = json.loads((art / 'cells.json').read_text(encoding='utf8'))
        self.done = {}

    def picture(self, name, data=False):
        img = bpy.data.images.load(str(self.art / f'{name}.png'), check_existing=True)
        if data:
            img.colorspace_settings.name = 'Non-Color'
        return img

    def uv(self, mat, uvs):
        """The kit's own UV as Blender's (v up), for one polygon."""
        where, _, cell = mat.partition(':')
        if where in SHEETS:
            x0, y0, x1, y1 = self.cells[where][cell]
            if where == 'trim':
                su, sv = max(1., max(u[0] for u in uvs)), max(.12, max(u[1] for u in uvs))
                uvs = [(u[0] / su, u[1] / sv) for u in uvs]
            return [(x0 + (x1 - x0) * min(1, max(0, u)), 1 - y1 + (y1 - y0) * min(1, max(0, v))) for u, v in uvs]
        if where == 'guard':
            return [(0, 0)] * len(uvs)
        k = self.cells['kinds'][mat]['metres']
        return [(u / k, v / k) for u, v in uvs]

    @staticmethod
    def word(mat):
        """The engine's material of a polygon: a whole sheet is one material."""
        where = mat.partition(':')[0]
        return where if where in SHEETS else mat

    def material(self, word):
        if word in self.done:
            return self.done[word]
        mat = bpy.data.materials.new('hk_' + word.replace(':', '_'))
        mat.use_nodes = True
        t, link = mat.node_tree.nodes, mat.node_tree.links.new
        shader = t['Principled BSDF']
        ao = t.new('ShaderNodeVertexColor')
        ao.layer_name = 'ao'
        mix = t.new('ShaderNodeMix')
        mix.data_type, mix.blend_type = 'RGBA', 'MULTIPLY'
        mix.inputs[0].default_value = 1
        link(ao.outputs[0], mix.inputs[7])
        link(mix.outputs[2], shader.inputs['Base Color'])

        def tex(name, data=False):
            n = t.new('ShaderNodeTexImage')
            n.image = self.picture(name, data)
            return n
        if word == 'guard':
            mix.inputs[6].default_value = (.55, .68, .68, 1)
            shader.inputs['Alpha'].default_value = .22
            shader.inputs['Roughness'].default_value = .05
        elif word in SHEETS:
            link(tex('hk_' + word + '.color').outputs[0], mix.inputs[6])
            link(tex(f'hk_{word}_r.data', True).outputs[0], shader.inputs['Roughness'])
            if word == 'trim':
                link(tex('hk_trim_m.data', True).outputs[0], shader.inputs['Metallic'])
        else:
            row = self.cells['kinds'][word]
            gain = t.new('ShaderNodeMix')
            gain.data_type, gain.blend_type = 'RGBA', 'MULTIPLY'
            gain.inputs[0].default_value = 1
            gain.clamp_factor = False
            link(tex(row['texture'] + '.color').outputs[0], gain.inputs[6])
            gain.inputs[7].default_value = (*row['gain'], 1)
            link(gain.outputs[2], mix.inputs[6])
            bump = t.new('ShaderNodeNormalMap')
            bump.inputs[0].default_value = 1.
            link(tex(row['texture'] + '.normal', True).outputs[0], bump.inputs[1])
            link(bump.outputs[0], shader.inputs['Normal'])
            shader.inputs['Roughness'].default_value = row['rough']
            shader.inputs['Metallic'].default_value = row['metal']
        self.done[word] = mat
        return mat

    def thing(self, name, m, ao):
        """A Blender object of a mesh of the kit."""
        verts, faces, uvs, normals, colours, slots, mats = [], [], [], [], [], [], []
        for (mat, pts, uv, nrm), light in zip(m.polys, ao):
            k = len(verts)
            verts += pts
            faces.append(range(k, k + len(pts)))
            uvs += self.uv(mat, uv)
            n = unit(newell(pts))
            normals += nrm or [n] * len(pts)
            colours += [shade(v) for v in light]
            word = self.word(mat)
            if word not in mats:
                mats.append(word)
            slots.append(mats.index(word))
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, [], [list(f) for f in faces])
        for w in mats:
            me.materials.append(self.material(w))
        me.polygons.foreach_set('material_index', slots)
        layer = me.uv_layers.new(name='uv')
        layer.data.foreach_set('uv', np.array(uvs, np.float32).ravel())
        c = me.color_attributes.new('ao', 'BYTE_COLOR', 'CORNER')
        a = np.ones((len(colours), 4), np.float32)
        a[:, :3] = np.array(colours, np.float32)[:, None]
        c.data.foreach_set('color_srgb', a.ravel())
        me.polygons.foreach_set('use_smooth', [True] * len(faces))
        me.normals_split_custom_set([Vector(n) for n in normals])
        me.update()
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


# --- portraits --------------------------------------------------------------------------------
def stage(size, samples):
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == 'OPTIX'
        s.cycles.device = 'GPU'
    except TypeError:
        pass
    s.cycles.samples, s.cycles.use_denoising = samples, True
    s.cycles.max_bounces = 5
    s.render.resolution_x, s.render.resolution_y = size
    s.render.image_settings.file_format = 'PNG'
    s.view_settings.view_transform = 'AgX'
    s.view_settings.look = 'AgX - Medium High Contrast'
    s.view_settings.exposure = -.1
    w = bpy.data.worlds.new('sky')
    s.world = w
    w.use_nodes = True
    n = w.node_tree.nodes
    sky = n.new('ShaderNodeTexSky')
    for kind in ('MULTIPLE_SCATTERING', 'NISHITA', 'HOSEK_WILKIE'):
        try:
            sky.sky_type = kind
            break
        except TypeError:
            continue
    if hasattr(sky, 'sun_elevation'):
        sky.sun_elevation, sky.sun_rotation = math.radians(38), math.radians(215)
        sky.sun_intensity = .5
    w.node_tree.links.new(sky.outputs[0], n['Background'].inputs[0])
    n['Background'].inputs[1].default_value = .11
    # a lawn
    me = bpy.data.meshes.new('lawn')
    me.from_pydata([(-300, -300, -.01), (300, -300, -.01), (300, 300, -.01), (-300, 300, -.01)], [], [[0, 1, 2, 3]])
    lawn = bpy.data.objects.new('lawn', me)
    s.collection.objects.link(lawn)
    mat = bpy.data.materials.new('lawn')
    mat.use_nodes = True
    t = mat.node_tree.nodes
    noise = t.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 900
    ramp = t.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (.045, .075, .018, 1), (.13, .19, .055, 1)
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = .35, .65
    mat.node_tree.links.new(noise.outputs[0], ramp.inputs[0])
    mat.node_tree.links.new(ramp.outputs[0], t['Principled BSDF'].inputs['Base Color'])
    t['Principled BSDF'].inputs['Roughness'].default_value = 1
    me.materials.append(mat)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    s.collection.objects.link(cam)
    s.camera = cam
    return cam


def backdrop(x0, x1, height):
    """The wall the pieces of fronts.py hang on, for their portraits, a footpath before it."""
    for name, pts, colour in (('wall', [(x0, .005, -1), (x1, .005, -1), (x1, .005, height), (x0, .005, height)], (.42, .36, .28, 1)),
                              ('path', [(x0, -7, 0.), (x1, -7, 0.), (x1, .005, 0.), (x0, .005, 0.)], (.2, .195, .185, 1))):
        me = bpy.data.meshes.new(name)
        me.from_pydata(pts, [], [[0, 1, 2, 3]])
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = colour
        mat.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .95
        me.materials.append(mat)
        bpy.context.scene.collection.objects.link(bpy.data.objects.new(name, me))


def aim(cam, box, turn=-34, height=3.4, lens=35, fill=1.0):
    """Stands the camera where the whole box fits, at `turn` degrees off the house's front."""
    x0, y0, _, x1, y1, z1 = box
    mid = Vector(((x0 + x1) / 2, (y0 + y1) / 2, z1 * .44))
    a = math.radians(turn)
    way = Vector((math.sin(a), -math.cos(a), 0))
    s = bpy.context.scene.render
    cam.data.lens = lens
    half = math.atan(18 / lens)
    vert = math.atan(math.tan(half) * s.resolution_y / s.resolution_x)
    side = Vector((-way.y, way.x, 0))
    need = 0
    for x in (x0, x1):
        for y in (y0, y1):
            for z in (0, z1):
                p = Vector((x, y, z)) - mid
                need = max(need, abs(p.dot(side)) / math.tan(half) + p.dot(way), abs(p.z) / math.tan(vert) + p.dot(way))
    cam.location = mid + way * need * 1.06 / fill
    cam.location.z = height
    cam.rotation_euler = (mid - cam.location).to_track_quat('-Z', 'Y').to_euler()


def export(kit, path, levels, anchors):
    """Triangles of every level: positions, normals, uv (v up), light, the material's number."""
    words, data = [], {}
    for k, (m, ao) in enumerate(levels):
        P, N, T, C, M = [], [], [], [], []
        for (mat, pts, uv, nrm), light in zip(m.polys, ao):
            word = kit.word(mat)
            if word not in words:
                words.append(word)
            n = unit(newell(pts))
            nrm = nrm or [n] * len(pts)
            uv = kit.uv(mat, uv)
            for i in range(1, len(pts) - 1):
                for j in (0, i, i + 1):
                    P.append(pts[j])
                    N.append(nrm[j])
                    T.append(uv[j])
                    C.append(shade(light[j]))
                M.append(words.index(word))
        data.update({f'p{k}': np.array(P, np.float32), f'n{k}': np.array(N, np.float32), f't{k}': np.array(T, np.float32),
                     f'c{k}': np.array(C, np.float32), f'm{k}': np.array(M, np.int32)})
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, words=np.array(words), anchors=json.dumps(anchors), **data)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--only', default='')
    p.add_argument('--set', default='houses', choices=sorted(SETS))
    p.add_argument('--part', default='0/1')
    p.add_argument('--out', type=Path, default=ROOT / 'out' / 'housekit')
    p.add_argument('--look', action='store_true')
    p.add_argument('--row', default='')
    p.add_argument('--back', action='store_true')
    p.add_argument('--turn', type=float, default=-34)
    p.add_argument('--detail', type=int, default=0)
    p.add_argument('--export', action='store_true')
    p.add_argument('--blend', default='')
    p.add_argument('--size', default='1280x800')
    p.add_argument('--samples', type=int, default=48)
    p.add_argument('--gap', type=float, default=5)
    p.add_argument('--height', type=float, default=3.4)
    p.add_argument('--lift', type=float, default=1.2)
    p.add_argument('--wall', type=float, default=5.5)
    args = p.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    rows = SETS[args.set].models()
    if args.only:
        want = args.only.split(',')
        rows = [r for r in rows if any(r[0] == w or (w.endswith('*') and r[0].startswith(w[:-1])) for w in want)]
        if args.row:
            rows.sort(key=lambda r: next(k for k, w in enumerate(want) if r[0] == w or (w.endswith('*') and r[0].startswith(w[:-1]))))
    i, n = map(int, args.part.split('/'))
    rows = rows[i::n]
    kit = Kit(args.out / 'art')
    waves = {word: k['wave'] for word, k in kit.cells['kinds'].items() if 'wave' in k}
    show = args.look or args.row
    cam = stage(tuple(map(int, args.size.split('x'))), args.samples) if show else None
    x, boxes = 0., []
    feet = args.set == 'fronts'
    if show and feet and args.look:
        backdrop(-40, 40, 9)
    for row in rows:
        t0 = time.time()
        name = row[0]
        levels = []
        for d in ((0, 1, 2) if args.export else (args.detail,)):
            m = build(row, d, waves)
            hung = feet and row[2] == 'bal'
            levels.append((m, occlusion(m, ground=not hung, wall=feet)))
        if args.export:
            export(kit, args.out / ('mesh_fronts' if feet else 'mesh') / f'{name}.npz', levels, levels[0][0].anchors)
        text = ' / '.join(str(m.triangles()) for m, _ in levels)
        if show or args.blend:
            ob = kit.thing(name, *levels[0])
            box = levels[0][0].bounds()
            if args.look:
                aim(cam, box, turn=180 + args.turn if args.back else args.turn, height=args.height)
                bpy.context.scene.render.filepath = str(args.out / 'look' / f"{name}{'_back' if args.back else ''}.png")
                bpy.ops.render.render(write_still=True)
                ob.hide_render = True
            else:
                ob.location.x = x - box[0]
                if hung:
                    ob.location.z = args.lift
                boxes.append((x, box[1], 0, x + box[3] - box[0], box[4], box[5]))
                x += box[3] - box[0] + args.gap
        print(f'HK {name}: {text} triangles, {time.time() - t0:.1f} s', flush=True)
    if args.row and boxes:
        if feet:
            backdrop(-30, x + 30, args.wall)
        whole = [min(b[k] for b in boxes) for k in range(3)] + [max(b[k] for b in boxes) for k in range(3, 6)]
        aim(cam, whole, turn=args.turn, height=args.height, lens=35)
        bpy.context.scene.render.filepath = str(args.out / f'row_{args.row}.png')
        bpy.ops.render.render(write_still=True)
    if args.blend:
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.blend).resolve()), compress=True)


main()
