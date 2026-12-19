"""FLUX.1-schnell (Apache 2.0; its download needs a Hugging Face token) or, without one, SDXL base 1.0
(CreativeML OpenRAIL++-M, open download) on the local GPU: one reference picture per object (the input of the
image-to-3D models) and one swatch per texture, with the seconds each took."""
import json
import sys
import time
from pathlib import Path

import torch
from diffusers import DiffusionPipeline, FluxPipeline

lab = json.loads(Path(sys.argv[1]).read_text())
out = Path(sys.argv[2])
(out / 'images').mkdir(parents=True, exist_ok=True)
(out / 'textures').mkdir(parents=True, exist_ok=True)
t = time.perf_counter()
model, steps, guidance = 'FLUX.1-schnell', 4, 0.0
try:
    pipe = FluxPipeline.from_pretrained('black-forest-labs/FLUX.1-schnell', torch_dtype=torch.bfloat16)
except Exception as error:
    print(f'FLUX.1-schnell not available ({type(error).__name__}); using SDXL base 1.0', flush=True)
    model, steps, guidance = 'SDXL base 1.0', 30, 6.0
    pipe = DiffusionPipeline.from_pretrained('stabilityai/stable-diffusion-xl-base-1.0', torch_dtype=torch.float16,
                                             variant='fp16', use_safetensors=True)
try:
    pipe.to('cuda')
    where = 'gpu'
except torch.cuda.OutOfMemoryError:
    torch.cuda.empty_cache()
    pipe.enable_model_cpu_offload()
    where = 'cpu offload'
load = time.perf_counter() - t
rows = []
for kind, items, size, suffix in (
        ('object', lab['objects'], 1024, ', a single object, three-quarter view from slightly above, centred, whole object '
                                         'in frame, plain white background, soft even light, product photo, no text, no people'),
        ('texture', lab['textures'], 1024, ', no text, no logos, no people')):
    for name, prompt in items.items():
        t = time.perf_counter()
        extra = {'max_sequence_length': 256} if model.startswith('FLUX') else {}
        img = pipe(prompt + suffix, num_inference_steps=steps, guidance_scale=guidance, height=size, width=size,
                   generator=torch.Generator('cpu').manual_seed(7), **extra).images[0]
        s = time.perf_counter() - t
        img.save(out / ('images' if kind == 'object' else 'textures') / f'{name}.png')
        rows.append({'kind': kind, 'name': name, 'seconds': round(s, 2)})
        print(f'{kind} {name}: {s:.1f} s', flush=True)
peak = torch.cuda.max_memory_allocated() / 2**30
(out / 'flux.json').write_text(json.dumps({'model': model, 'mode': where, 'load_seconds': round(load, 1),
                                           'peak_vram_gb': round(peak, 1), 'items': rows}, indent=1))
