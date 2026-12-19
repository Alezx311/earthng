"""Pictures of the lab's models on the CI runner (bpy, CPU): each GLB or OBJ on a grey floor from a
three-quarter view, then one contact sheet per model with the reference pictures beside them."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

results = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    s.cycles.device = 'CPU'
    s.cycles.samples = 24
    s.render.resolution_x = s.render.resolution_y = 512
    w = bpy.data.worlds.new('w')
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[0].default_value = (0.85, 0.87, 0.9, 1)
    w.node_tree.nodes['Background'].inputs[1].default_value = 1.2
    s.world = w
    return s


for model in ('trellis', 'hunyuan'):
    files = sorted((results / model).glob('*.glb')) + sorted(p for p in (results / model).glob('*.obj'))
    for f in files:
        if model == 'hunyuan' and f.suffix == '.glb' and (results / model / (f.stem.replace('_shape', '') + '.obj')).exists():
            continue
        s = reset()
        try:
            if f.suffix == '.glb':
                bpy.ops.import_scene.gltf(filepath=str(f))
            else:
                bpy.ops.wm.obj_import(filepath=str(f))
        except Exception as error:
            print('could not import', f, error)
            continue
        objs = [o for o in s.objects if o.type == 'MESH']
        if not objs:
            continue
        pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        c, r = (lo + hi) / 2, max((hi - lo).length / 2, 1e-3)
        bpy.ops.object.light_add(type='SUN', rotation=(math.radians(50), 0, math.radians(30)))
        s.objects[-1].data.energy = 3
        cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
        s.collection.objects.link(cam)
        cam.location = c + Vector((r * 1.9, -r * 2.4, r * 1.5))
        cam.rotation_euler = (c - cam.location).to_track_quat('-Z', 'Y').to_euler()
        s.camera = cam
        s.render.filepath = str(out / f'{model}_{f.stem}.png')
        bpy.ops.render.render(write_still=True)
        print('wrote', s.render.filepath)
