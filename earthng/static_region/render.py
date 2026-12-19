"""Pictures of the built region without the game: Blender as a Python module (bpy), Cycles on the CPU.

    python render.py RUN_DIR [--views street,air] [--samples 16]

Loads the geometry stage's cells and forest and the textures stage's colour maps, and renders a
view from the street at the spawn point and one from the air. Only for looking: the level does
not need Blender.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from scene import load  # noqa: E402

RUN = Path('.')


REMAP = {}


def material(name, made, cache):
    if name in cache:
        return cache[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    bsdf = nodes['Principled BSDF']
    entry = made.get(REMAP.get(name, name)) or made.get(name)
    if entry and 'color' in entry['maps']:
        tex = nodes.new('ShaderNodeTexImage')
        tex.image = bpy.data.images.load(str(RUN / entry['maps']['color']))
        m.node_tree.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
        if 'alpha' in entry['maps']:
            a = nodes.new('ShaderNodeTexImage')
            a.image = bpy.data.images.load(str(RUN / entry['maps']['alpha']))
            m.node_tree.links.new(a.outputs['Color'], bsdf.inputs['Alpha'])
    bsdf.inputs['Roughness'].default_value = 0.7
    cache[name] = m
    return m


def add(name, arrays, offset, made, cache, instances=None):
    for material_name, (pos, nrm, uv, tri) in arrays.items():
        me = bpy.data.meshes.new(f'{name}_{material_name}')
        verts = (pos + np.asarray(offset, np.float32)).tolist()
        me.from_pydata(verts, [], tri.tolist())
        uvl = me.uv_layers.new()
        loops = tri.ravel()
        uvl.data.foreach_set('uv', uv[loops].astype(np.float32).ravel())
        me.materials.append(material(material_name, made, cache))
        me.update()
        if instances is None:
            ob = bpy.data.objects.new(me.name, me)
            bpy.context.collection.objects.link(ob)
        else:
            for k, (p, yaw, scale) in enumerate(instances):
                ob = bpy.data.objects.new(f'{me.name}_{k}', me)
                ob.location = p
                ob.rotation_euler = (0, 0, yaw)
                ob.scale = (scale, scale, scale)
                bpy.context.collection.objects.link(ob)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run', type=Path)
    ap.add_argument('--views', default='street,air')
    ap.add_argument('--samples', type=int, default=16)
    ap.add_argument('--size', default='1280x720')
    ap.add_argument('--forest-radius', type=float, default=350)
    ap.add_argument('--season', default='')
    args = ap.parse_args()
    global RUN
    RUN = args.run.resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    geo = args.run / 'work' / 'geometry'
    index = json.loads((geo / 'index.json').read_text())
    made_path = args.run / 'work' / 'textures' / 'made.json'
    made = json.loads(made_path.read_text()) if made_path.exists() else {}
    cache = {}
    if args.season == 'winter':
        sys.path.insert(0, str(Path(__file__).parent))
        from seasons import WINTER, WINTER_SKIP
        REMAP.update(WINTER)
    for f in index['files']:
        if f['layer'] == 'snow' and args.season != 'winter':
            continue
        add(f['file'], load(geo / f['file']), (f['centre'][0], f['centre'][1], 0), made, cache)
    spawn = index['spawn']['pos']
    forest = json.loads((geo / 'forest.json').read_text())
    by = {}
    if args.season == 'winter':
        forest = [i for i in forest if not i['shape'].startswith(WINTER_SKIP)]
    for item in forest:
        if math.dist(item['pos'][:2], spawn[:2]) < args.forest_radius:
            by.setdefault(item['shape'], []).append((item['pos'], item['yaw'], item['scale']))
    for key, inst in by.items():
        add(key, load(geo / 'forest' / f'{key}.npz'), (0, 0, 0), made, cache, instances=inst)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    w, h = map(int, args.size.split('x'))
    scene.render.resolution_x, scene.render.resolution_y = w, h
    world = bpy.data.worlds.new('sky')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.62, 0.66, 0.72, 1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value = 1.6
    scene.world = world
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy = 2.0
    sun.rotation_euler = (math.radians(50), 0, math.radians(30))
    bpy.context.collection.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    heading = math.radians(index['spawn']['heading'])
    for view in args.views.split(','):
        if view == 'street':
            cam.location = (spawn[0], spawn[1], spawn[2] + 1.7)
            cam.rotation_euler = (math.radians(88), 0, heading - math.pi / 2)
            cam.data.lens = 22
        elif view == 'air':
            cam.location = (spawn[0] - 260 * math.cos(heading + 0.6), spawn[1] - 260 * math.sin(heading + 0.6), spawn[2] + 170)
            cam.rotation_euler = (math.radians(58), 0, heading + 0.6 - math.pi / 2)
            cam.data.lens = 24
        elif view == 'side':
            cam.location = (spawn[0], spawn[1], spawn[2] + 1.7)
            cam.rotation_euler = (math.radians(86), 0, heading)
            cam.data.lens = 22
        scene.render.filepath = str(args.run / f"render_{view}{'_' + args.season if args.season else ''}.png")
        bpy.ops.render.render(write_still=True)
        print('wrote', scene.render.filepath)


if __name__ == '__main__':
    main()
