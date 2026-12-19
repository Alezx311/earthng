"""TRELLIS.2-4B (MIT) image to a textured GLB for each reference picture: seconds, peak memory,
faces and file size, decimated to the lab's face budget with 1K textures."""
import json
import os
import sys
import time
import traceback
from pathlib import Path

os.environ.setdefault('OPENCV_IO_ENABLE_OPENEXR', '1')
lab = json.loads(Path(sys.argv[1]).read_text())
out = Path(sys.argv[2]).resolve()
sys.path.insert(0, sys.argv[3])
os.chdir(sys.argv[3])
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from trellis2.pipelines import Trellis2ImageTo3DPipeline  # noqa: E402
import o_voxel  # noqa: E402

(out / 'trellis').mkdir(parents=True, exist_ok=True)
t = time.perf_counter()
pipe = Trellis2ImageTo3DPipeline.from_pretrained('microsoft/TRELLIS.2-4B')
pipe.cuda()
rows = {'model': 'TRELLIS.2-4B', 'load_seconds': round(time.perf_counter() - t, 1), 'items': []}
for name in lab['objects']:
    src = out / 'images' / f'{name}.png'
    if not src.exists():
        continue
    row = {'name': name}
    try:
        torch.cuda.reset_peak_memory_stats()
        t = time.perf_counter()
        mesh = pipe.run(Image.open(src))[0]
        row['generate_seconds'] = round(time.perf_counter() - t, 1)
        mesh.simplify(16777216)
        t = time.perf_counter()
        glb = o_voxel.postprocess.to_glb(vertices=mesh.vertices, faces=mesh.faces, attr_volume=mesh.attrs,
                                         coords=mesh.coords, attr_layout=mesh.layout, voxel_size=mesh.voxel_size,
                                         aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
                                         decimation_target=lab['faces'], texture_size=lab['texture_size'],
                                         remesh=True, remesh_band=1, remesh_project=0, verbose=False)
        target = out / 'trellis' / f'{name}.glb'
        glb.export(target)
        row.update(export_seconds=round(time.perf_counter() - t, 1), peak_vram_gb=round(torch.cuda.max_memory_allocated() / 2**30, 1),
                   faces=int(len(glb.faces)) if hasattr(glb, 'faces') else None, kb=round(target.stat().st_size / 1024))
    except Exception as error:
        row['error'] = f'{type(error).__name__}: {error}'
        traceback.print_exc()
    print(json.dumps(row), flush=True)
    rows['items'].append(row)
(out / 'trellis.json').write_text(json.dumps(rows, indent=1))
