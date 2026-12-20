"""A probe on one card: time a picture with the text model off the card, and try seamless tiles
by rolling the latent between the steps (the picture's edge is somewhere else at every step, so
no step can leave a seam) with a wrapped decode.   CUDA_VISIBLE_DEVICES=0 python probe.py"""
import inspect
import json
import time

import numpy as np
import torch
from PIL import Image
from diffusers import ZImagePipeline
from diffusers.pipelines.z_image import pipeline_z_image as m

src = inspect.getsource(m.ZImagePipeline.__call__)
k = src.find('output_type == "latent"')
print(src[k - 100:k + 700])

pipe = ZImagePipeline.from_pretrained('/workspace/model', torch_dtype=torch.bfloat16).to('cuda')
pipe.set_progress_bar_config(disable=True)
jobs = {j['id']: j for j in map(json.loads, open('jobs.jsonl', encoding='utf8'))}
tiles = [jobs[i] for i in ('wall-brick_yellow-00', 'roof-thatch-00', 'ground-dirt_road-00', 'wall-siding_plastic-00')]
with torch.no_grad():
    emb, _ = pipe.encode_prompt([j['prompt'] for j in tiles], device='cuda', do_classifier_free_guidance=False)
print(type(emb), len(emb), emb[0].shape, emb[0].dtype)
pipe.text_encoder.to('cpu')
torch.cuda.empty_cache()
for b in (1, 2, 4, 4):
    torch.cuda.reset_peak_memory_stats()
    t = time.time()
    pipe(prompt_embeds=emb[:b], width=1024, height=1024, num_inference_steps=9, guidance_scale=0.0)
    print('batch', b, round((time.time() - t) / b, 2), 's each, peak', round(torch.cuda.max_memory_allocated() / 1e9, 1), 'GB', flush=True)

shapes = []


def roll(p, i, t, kw):
    lat = kw['latents']
    shapes.append(tuple(lat.shape))
    g = torch.Generator().manual_seed(1000 + i)
    dy = int(torch.randint(1, lat.shape[-2] // 2, (1,), generator=g)) * 2
    dx = int(torch.randint(1, lat.shape[-1] // 2, (1,), generator=g)) * 2
    kw['latents'] = torch.roll(lat, (dy, dx), (-2, -1))
    return kw


gens = [torch.Generator('cuda').manual_seed(j['seed']) for j in tiles]
lat = pipe(prompt_embeds=emb, width=1024, height=1024, num_inference_steps=9, guidance_scale=0.0, generator=gens,
           output_type='latent', callback_on_step_end=roll).images
print('callback latents', shapes[0], 'out', tuple(lat.shape), lat.dtype)
PAD = 8
with torch.no_grad():
    z = lat.to(pipe.vae.dtype)
    z = z / pipe.vae.config.scaling_factor + pipe.vae.config.shift_factor
    z = torch.cat([z[..., -PAD:, :], z, z[..., :PAD, :]], -2)
    z = torch.cat([z[..., -PAD:], z, z[..., :PAD]], -1)
    out = []
    for one in z:
        im = pipe.vae.decode(one[None], return_dict=False)[0]
        out.append(pipe.image_processor.postprocess(im, output_type='pil')[0])
for j, im in zip(tiles, out):
    w, h = im.size
    cut = (w - 1024) // 2
    im = im.crop((cut, cut, cut + 1024, cut + 1024))
    a = np.asarray(im)
    Image.fromarray(np.tile(a, (2, 2, 1))).resize((1024, 1024), Image.LANCZOS).save(f"/workspace/probe-{j['id']}.jpg", quality=90)
    print(j['id'], im.size, 'edge step', round(float(np.abs(a[:, 0].astype(int) - a[:, -1].astype(int)).mean()), 1),
          'inner step', round(float(np.abs(a[:, 500].astype(int) - a[:, 501].astype(int)).mean()), 1))
