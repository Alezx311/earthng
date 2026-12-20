"""One GPU's worker of the 2D asset library: takes its share of the job file and writes pictures.

    CUDA_VISIBLE_DEVICES=0 python worker.py --share 0 --of 2 --jobs queue.jsonl --out /workspace/lib

A job done is a file <out>/<class>/<id>.png and a line in <out>/manifest-<share>.jsonl; a job whose
line is there is skipped, so the worker can be stopped and started. The job file is read again
after every chunk: jobs appended meanwhile are taken up.

Measured on an RTX 4090 (20.12.2026): 5 s a picture of 1 MP whatever the batch, 21 GB at a batch of
four with the text model off the card. So the prompts of a chunk are encoded first, the text model
goes back to the CPU, and the pictures are drawn from the stored embeddings.

A 'tile' job is drawn seamless in one pass: the latent is rolled by a new offset between the steps,
so the picture's edge lies somewhere else at every step and no step can leave a seam there; the
decode takes the latent with a wrapped margin, cut off after. (Drawing the picture and then
redrawing a cross over its rolled edges left the cross visible: bricks and boards did not meet.)
"""
import argparse
import json
import os
import time
from pathlib import Path

import torch
import torch._dynamo

MODEL = 'Tongyi-MAI/Z-Image-Turbo'
LOCAL = Path('/workspace/model')      # the model in bfloat16: 20 GB of the download's 33, loaded straight
STEPS = 9            # the card's own number: eight passes of the transformer
BATCH = 4
CHUNK = 256          # jobs whose prompts are encoded in one visit of the text model to the card
PAD = 8              # latent cells of wrapped margin in a tile's decode (64 px)


def prepare():
    """The downloaded model saved once in bfloat16 on the disk. The download is float32 (33 GB): two
    workers that each read it whole, beside a copy in the RAM disk, went past the container's
    memory limit and took the rented machine down (20.12)."""
    from diffusers import ZImagePipeline
    if (LOCAL / 'model_index.json').exists():
        return
    pipe = ZImagePipeline.from_pretrained(MODEL, torch_dtype=torch.bfloat16)
    pipe.save_pretrained(LOCAL, safe_serialization=True)


def load():
    from diffusers import ZImagePipeline
    source = LOCAL if (LOCAL / 'model_index.json').exists() else MODEL
    pipe = ZImagePipeline.from_pretrained(source, torch_dtype=torch.bfloat16)
    pipe.transformer.to('cuda')
    pipe.vae.to('cuda')
    pipe.vae.enable_slicing()
    pipe.set_progress_bar_config(disable=True)
    if os.environ.get('COMPILE'):
        # 3.5 s a picture in place of 5.1 on a 4090, but only for a list of one picture size, one batch
        # size and one prompt length (in steps of 32 tokens): each new combination is compiled again
        # for one to two minutes. The mixed list of spec.py lost more than it won, so it runs without.
        for name in ('recompile_limit', 'cache_size_limit'):
            if hasattr(torch._dynamo.config, name):
                setattr(torch._dynamo.config, name, 64)
        pipe.transformer.compile()
    return pipe


def encode(pipe, prompts):
    out = []
    pipe.text_encoder.to('cuda')
    with torch.no_grad():
        for n in range(0, len(prompts), 8):
            embeds, _ = pipe.encode_prompt(prompts[n:n + 8], device='cuda', do_classifier_free_guidance=False)
            out += list(embeds)
    pipe.text_encoder.to('cpu')
    torch.cuda.empty_cache()
    return out


def roll(pipe, step, timestep, kw):
    lat = kw['latents']
    g = torch.Generator().manual_seed(1000 + step)
    dy = int(torch.randint(1, lat.shape[-2] // 2, (1,), generator=g)) * 2      # even: whole patches
    dx = int(torch.randint(1, lat.shape[-1] // 2, (1,), generator=g)) * 2
    kw['latents'] = torch.roll(lat, (dy, dx), (-2, -1))
    return kw


def decode_wrapped(pipe, lat):
    out = []
    with torch.no_grad():
        z = lat.to(pipe.vae.dtype) / pipe.vae.config.scaling_factor + pipe.vae.config.shift_factor
        z = torch.cat([z[..., -PAD:, :], z, z[..., :PAD, :]], -2)
        z = torch.cat([z[..., -PAD:], z, z[..., :PAD]], -1)
        for one in z:
            im = pipe.image_processor.postprocess(pipe.vae.decode(one[None], return_dict=False)[0], output_type='pil')[0]
            cut = PAD * im.width // z.shape[-1]
            out.append(im.crop((cut, cut, im.width - cut, im.height - cut)))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--share', type=int, default=0)
    p.add_argument('--of', type=int, default=1)
    p.add_argument('--jobs', default='queue.jsonl')
    p.add_argument('--out', default='/workspace/lib')
    p.add_argument('--limit', type=int, default=0)
    p.add_argument('--once', action='store_true')
    p.add_argument('--prepare', action='store_true')
    a = p.parse_args()
    if a.prepare:
        return prepare()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / f'manifest-{a.share}.jsonl'
    done = set()
    if manifest.exists():
        done = {json.loads(line)['id'] for line in manifest.read_text(encoding='utf8').splitlines() if line.strip()}
    pipe = load()
    made, started = 0, time.time()
    size = int(os.environ.get('BATCH', BATCH))
    while True:
        jobs = [json.loads(line) for line in Path(a.jobs).read_text(encoding='utf8').splitlines() if line.strip()]
        chunk = [j for i, j in enumerate(jobs) if i % a.of == a.share and j['id'] not in done][:CHUNK]
        if not chunk:
            if a.once:
                break
            time.sleep(30)
            continue
        embeds = dict(zip((j['id'] for j in chunk), encode(pipe, [j['prompt'] for j in chunk])))
        while chunk:
            first = chunk[0]
            tile = first['kind'] == 'tile'
            batch = [j for j in chunk[:64] if (j['w'], j['h'], j['kind'] == 'tile') == (first['w'], first['h'], tile)][:size]
            t0 = time.time()
            call = dict(prompt_embeds=[embeds[j['id']] for j in batch], width=first['w'], height=first['h'],
                        num_inference_steps=STEPS, guidance_scale=0.0,
                        generator=[torch.Generator('cuda').manual_seed(j['seed']) for j in batch])
            try:
                if tile:
                    images = decode_wrapped(pipe, pipe(output_type='latent', callback_on_step_end=roll, **call).images)
                else:
                    images = pipe(**call).images
            except torch.OutOfMemoryError:
                torch.cuda.empty_cache()
                if size == 1:
                    raise
                size = max(1, size // 2)
                print(f'out of memory: batch {size}', flush=True)
                continue
            ids = {j['id'] for j in batch}
            chunk = [j for j in chunk if j['id'] not in ids]
            spent = (time.time() - t0) / len(batch)
            with manifest.open('a', encoding='utf8') as f:
                for j, im in zip(batch, images):
                    folder = out / j['class']
                    folder.mkdir(exist_ok=True)
                    im.save(folder / f"{j['id']}.png", compress_level=3)
                    f.write(json.dumps(dict(j, seconds=round(spent, 2), model=MODEL, at=int(time.time())), ensure_ascii=False) + '\n')
                    done.add(j['id'])
            made += len(batch)
            if made % 40 < len(batch):
                print(f'{made} made, {(time.time() - started) / made:.2f} s each, last {spent:.2f} s', flush=True)
            if a.limit and made >= a.limit:
                return


if __name__ == '__main__':
    os.environ.setdefault('HF_HOME', '/workspace/hf')
    main()
