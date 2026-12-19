"""Hunyuan3D-2.1 (Tencent community licence: allowed in Ukraine, not in the EU, UK or South Korea)
image to shape, then PBR paint, for each reference picture: seconds, peak memory, faces, size."""
import json
import os
import sys
import time
import traceback
from pathlib import Path

lab = json.loads(Path(sys.argv[1]).read_text())
out = Path(sys.argv[2]).resolve()
root = Path(sys.argv[3])
sys.path[:0] = [str(root), str(root / 'hy3dshape'), str(root / 'hy3dpaint')]
os.chdir(root)
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline  # noqa: E402
from hy3dshape.rembg import BackgroundRemover  # noqa: E402

(out / 'hunyuan').mkdir(parents=True, exist_ok=True)
t = time.perf_counter()
shape = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained('tencent/Hunyuan3D-2.1')
rows = {'model': 'Hunyuan3D-2.1', 'load_seconds': round(time.perf_counter() - t, 1), 'items': []}
try:
    from textureGenPipeline import Hunyuan3DPaintConfig, Hunyuan3DPaintPipeline
    paint = Hunyuan3DPaintPipeline(Hunyuan3DPaintConfig(max_num_view=6, resolution=512))
except Exception as error:
    paint = None
    rows['paint_error'] = f'{type(error).__name__}: {error}'
    traceback.print_exc()
try:
    from hy3dshape.postprocessors import FaceReducer
    reducer = FaceReducer()
except Exception:
    reducer = None
cutout = BackgroundRemover()
for name in lab['objects']:
    src = out / 'images' / f'{name}.png'
    if not src.exists():
        continue
    row = {'name': name}
    try:
        torch.cuda.reset_peak_memory_stats()
        img = cutout(Image.open(src).convert('RGB'))
        t = time.perf_counter()
        mesh = shape(image=img)[0]
        row['shape_seconds'] = round(time.perf_counter() - t, 1)
        if reducer is not None:
            mesh = reducer(mesh, max_facenum=lab['faces'])
        raw = out / 'hunyuan' / f'{name}_shape.glb'
        mesh.export(raw)
        row['faces'] = int(len(mesh.faces))
        if paint is not None:
            t = time.perf_counter()
            done = paint(mesh_path=str(raw), image_path=str(src), output_mesh_path=str(out / 'hunyuan' / f'{name}.obj'))
            row['paint_seconds'] = round(time.perf_counter() - t, 1)
            row['painted'] = str(done)
        row['peak_vram_gb'] = round(torch.cuda.max_memory_allocated() / 2**30, 1)
    except Exception as error:
        row['error'] = f'{type(error).__name__}: {error}'
        traceback.print_exc()
    print(json.dumps(row), flush=True)
    rows['items'].append(row)
(out / 'hunyuan.json').write_text(json.dumps(rows, indent=1))
