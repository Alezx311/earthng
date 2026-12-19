"""The textures stage: every material the geometry uses gets its maps (colour, normal, roughness,
ambient occlusion), the cheapest way that is good enough:

1. the shared library (/srv/earthng/static/library): made once, reused by every region for free;
2. fal, within the job's budget: PATINA for whole PBR ground and roof materials, a FLUX image for
   facades and other surfaces, whose normal, roughness and AO maps are then derived here;
3. made here from a colour and noise (metal, glass, paint, leaves, cut-out rails), free.

Each paid call is a line in RUN/ledger.jsonl with the price this file assumes for it (PRICES,
with where and when the price was read). The fal dashboard is the truth; compare after a run.
"""
import hashlib
import io
import json
import math
import os
import shutil
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024
# USD per call. PATINA from fal's model page (26.10.2026); FLUX from fal's pricing (per megapixel:
# dev 0.025, schnell 0.003), not re-read on 19.12.2026: the ledger says what was assumed.
PRICES = {'fal-ai/patina/material': 0.08, 'fal-ai/flux/dev': 0.025, 'fal-ai/flux/schnell': 0.003}

STYLE = ('photographic texture, seamless tileable, flat even overcast light, no shadows, no perspective, '
         'orthographic straight-on view, no text, no logos, no people')

# material: how it is made. 'patina' and 'flux' are paid (prompt), 'tint' reuses another material's
# maps with a colour change, 'local' is drawn here. roughness and metal go into the material.
CATALOG = {
    # --- ground (PATINA: full PBR from one call)
    'asphalt_road': {'how': 'patina', 'prompt': 'worn dark grey city asphalt road surface, fine aggregate, slight cracks and patched repairs, wet-looking after rain dried'},
    'pavement_tiles': {'how': 'patina', 'prompt': 'grey concrete paving bricks in a herringbone pattern, Eastern European city sidewalk, slightly dirty joints, a few fallen leaves'},
    'grass_yard': {'how': 'patina', 'prompt': 'short city lawn grass in autumn, green with yellowing patches, some fallen leaves and bare soil spots'},
    'concrete': {'how': 'patina', 'prompt': 'weathered grey precast concrete, stains and small pores, Soviet era'},
    'roof_bitumen': {'how': 'patina', 'prompt': 'flat roof covered with dark bitumen roofing felt, overlapping seams, patches, gravel specks'},
    'dirt': {'how': 'patina', 'prompt': 'compacted brown soil with small stones, dry patches, city yard ground'},
    # --- facades (FLUX image: 4 window bays wide, 3 floors high; maps derived here)
    'facade_panel_9': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'facade of a 1970s Soviet nine-storey prefabricated concrete panel apartment block, light grey panels with visible joints, rows of plain double windows, 4 windows wide 3 floors high'},
    'facade_panel_tower': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'facade of a 1980s Kyiv sixteen-storey residential tower, beige and light brown ceramic tile cladding panels, plain windows in regular rows, 4 windows wide 3 floors high'},
    'facade_brick_5': {'how': 'flux', 'tile': (12.8, 8.4), 'prompt': 'facade of a 1960s khrushchyovka five-storey building, pale yellow-grey silicate brick walls, plain wooden-framed windows, 4 windows wide 3 floors high'},
    'facade_modern': {'how': 'flux', 'tile': (13.6, 8.4), 'prompt': 'facade of a 2005 Ukrainian residential building, red-brown brick lower part and light plaster, white plastic windows, 4 windows wide 3 floors high'},
    'facade_pavilion': {'how': 'flux', 'tile': (8.0, 3.2), 'prompt': 'front of a one-storey street pavilion of small shops, dark brown metal composite panels, glass shop windows and doors, no signs, 2 shop fronts wide'},
    'facade_mall': {'how': 'flux', 'tile': (12.0, 9.0), 'prompt': 'wall of a shopping centre clad in orange-red metal composite panels with a band of dark glass at street level, no signs'},
    'facade_garage': {'how': 'flux', 'tile': (12.0, 2.8), 'prompt': 'row of old Soviet metal garage doors painted in different faded colours, brick walls between them, rust streaks, 4 doors wide'},
    'facade_plaster': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'facade of a two-storey Soviet public building, light cream plaster, plain windows, 4 windows wide 3 floors high'},
    'facade_church': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'wall of a new Orthodox church built of red-orange brick with white stone trims and tall arched windows'},
    'plinth_tile': {'how': 'flux', 'tile': (2.0, 1.0), 'prompt': 'base of an apartment building, dark brown ceramic tiles, small stains'},
    'balcony_front': {'how': 'flux', 'tile': (3.0, 1.0), 'prompt': 'front panel of a Soviet apartment balcony, ribbed light grey concrete with patches of corrugated metal sheet'},
    # --- variants of the above (free)
    'asphalt_yard': {'how': 'tint', 'of': 'asphalt_road', 'tint': (1.15, 1.15, 1.15)},
    'grass_verge': {'how': 'tint', 'of': 'grass_yard', 'tint': (1.0, 1.05, 0.95)},
    'grass_park': {'how': 'tint', 'of': 'grass_yard', 'tint': (0.92, 1.0, 0.9)},
    'forest_floor': {'how': 'tint', 'of': 'dirt', 'tint': (0.8, 0.85, 0.7)},
    'kerb': {'how': 'tint', 'of': 'concrete', 'tint': (1.05, 1.05, 1.05)},
    'plinth_concrete': {'how': 'tint', 'of': 'concrete', 'tint': (0.85, 0.85, 0.85)},
    'balcony_slab': {'how': 'tint', 'of': 'concrete', 'tint': (1.0, 1.0, 1.0)},
    'roof_parapet': {'how': 'tint', 'of': 'concrete', 'tint': (0.9, 0.9, 0.92)},
    'roof_metal': {'how': 'tint', 'of': 'roof_bitumen', 'tint': (1.4, 1.1, 1.0)},
    'sand': {'how': 'tint', 'of': 'dirt', 'tint': (1.5, 1.35, 1.05)},
    'playground_rubber': {'how': 'tint', 'of': 'asphalt_road', 'tint': (1.6, 0.7, 0.6)},
    'pitch_rubber': {'how': 'tint', 'of': 'asphalt_road', 'tint': (1.5, 0.75, 0.55)},
    # --- drawn here (free)
    'road_paint': {'how': 'local', 'colour': (235, 235, 228), 'noise': 0.06, 'rough': 0.6},
    'metal_grey': {'how': 'local', 'colour': (128, 130, 132), 'noise': 0.08, 'rough': 0.45, 'metal': 0.6},
    'metal_blue': {'how': 'local', 'colour': (30, 80, 190), 'noise': 0.06, 'rough': 0.4, 'metal': 0.3},
    'paint_yellow': {'how': 'local', 'colour': (230, 190, 30), 'noise': 0.05, 'rough': 0.5},
    'wire': {'how': 'local', 'colour': (25, 25, 25), 'noise': 0.0, 'rough': 0.6},
    'lamp_glass': {'how': 'local', 'colour': (235, 230, 210), 'noise': 0.0, 'rough': 0.2},
    'signal_black': {'how': 'local', 'colour': (28, 28, 30), 'noise': 0.03, 'rough': 0.5},
    'signal_red': {'how': 'local', 'colour': (200, 30, 25), 'noise': 0.0, 'rough': 0.2},
    'signal_amber': {'how': 'local', 'colour': (220, 150, 20), 'noise': 0.0, 'rough': 0.2},
    'signal_green': {'how': 'local', 'colour': (30, 180, 90), 'noise': 0.0, 'rough': 0.2},
    'wood': {'how': 'local', 'colour': (120, 82, 50), 'noise': 0.15, 'rough': 0.7, 'grain': True},
    'bark': {'how': 'local', 'colour': (92, 84, 74), 'noise': 0.25, 'rough': 0.9, 'grain': True},
    'bark_pine': {'how': 'local', 'colour': (140, 80, 50), 'noise': 0.25, 'rough': 0.9, 'grain': True},
    'leaves': {'how': 'local', 'colour': (92, 112, 48), 'noise': 0.35, 'rough': 0.8, 'clumps': True},
    'needles': {'how': 'local', 'colour': (45, 70, 40), 'noise': 0.3, 'rough': 0.85, 'clumps': True},
    'dome_gold': {'how': 'local', 'colour': (212, 168, 60), 'noise': 0.04, 'rough': 0.25, 'metal': 1.0},
    'door': {'how': 'local', 'colour': (70, 60, 52), 'noise': 0.08, 'rough': 0.5, 'metal': 0.4},
    'shelter_glass': {'how': 'local', 'colour': (150, 170, 175), 'noise': 0.02, 'rough': 0.1, 'opacity': 0.35},
    'shop_glass': {'how': 'local', 'colour': (40, 52, 60), 'noise': 0.02, 'rough': 0.1},
    'balcony_glass': {'how': 'local', 'colour': (95, 110, 118), 'noise': 0.06, 'rough': 0.15, 'frames': True},
    'pavilion_wall': {'how': 'tint', 'of': 'facade_pavilion', 'tint': (1.0, 1.0, 1.0)},
    'rail_rings': {'how': 'local', 'colour': (120, 122, 125), 'rough': 0.45, 'metal': 0.6, 'cutout': 'rings'},
    'fence_bars_blue': {'how': 'local', 'colour': (30, 80, 190), 'rough': 0.4, 'metal': 0.3, 'cutout': 'bars'},
    'fence_bars_green': {'how': 'local', 'colour': (40, 95, 55), 'rough': 0.4, 'metal': 0.3, 'cutout': 'bars'},
    'fence_bars_grey': {'how': 'local', 'colour': (125, 128, 130), 'rough': 0.45, 'metal': 0.5, 'cutout': 'bars'},
    'fence_bars_dark': {'how': 'local', 'colour': (35, 35, 38), 'rough': 0.45, 'metal': 0.4, 'cutout': 'bars'},
    'metal_green': {'how': 'local', 'colour': (40, 95, 55), 'noise': 0.06, 'rough': 0.4, 'metal': 0.3},
    'metal_dark': {'how': 'local', 'colour': (35, 35, 38), 'noise': 0.06, 'rough': 0.45, 'metal': 0.4},
}


class Ledger:
    def __init__(self, run, budget):
        self.path = run / 'ledger.jsonl'
        self.budget = budget
        self.spent = 0.0
        if self.path.exists():
            for line in self.path.read_text(encoding='utf8').splitlines():
                self.spent += json.loads(line).get('usd', 0)

    def can(self, usd):
        return self.spent + usd <= self.budget + 1e-9

    def add(self, **row):
        self.spent += row.get('usd', 0)
        row['time'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        row['spent_total'] = round(self.spent, 4)
        with self.path.open('a', encoding='utf8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')


# ---------------------------------------------------------------------------------------------- fal

def fal(model, payload, key, timeout=600):
    """One call through fal's queue: submit, wait, return the result JSON."""
    headers = {'Authorization': f'Key {key}', 'Content-Type': 'application/json', 'User-Agent': 'earthng-static'}
    req = urllib.request.Request(f'https://queue.fal.run/{model}', data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        sub = json.loads(r.read())
    status_url, response_url = sub['status_url'], sub['response_url']
    deadline = time.time() + timeout
    while time.time() < deadline:
        with urllib.request.urlopen(urllib.request.Request(status_url, headers=headers), timeout=60) as r:
            st = json.loads(r.read())
        if st.get('status') == 'COMPLETED':
            break
        if st.get('status') in ('FAILED', 'ERROR'):
            raise RuntimeError(f'fal {model}: {st}')
        time.sleep(3)
    else:
        raise TimeoutError(f'fal {model}: no answer in {timeout} s')
    with urllib.request.urlopen(urllib.request.Request(response_url, headers=headers), timeout=120) as r:
        return json.loads(r.read()), sub.get('request_id')


def images_in(result):
    """Every (where, url) of an image in a fal result, wherever it sits."""
    found = []

    def walk(v, path):
        if isinstance(v, dict):
            if isinstance(v.get('url'), str) and v['url'].startswith('http'):
                found.append(('/'.join(path) + '/' + str(v.get('file_name', '')), v['url']))
            for k, x in v.items():
                walk(x, path + [str(k)])
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, path + [str(i)])
    walk(result, [])
    return found


def download(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'earthng-static'}), timeout=120) as r:
        return Image.open(io.BytesIO(r.read())).convert('RGB')


ROLE_WORDS = (('normal', 'normal'), ('rough', 'rough'), ('height', 'height'), ('displace', 'height'),
              ('basecolor', 'color'), ('base_color', 'color'), ('albedo', 'color'), ('diffuse', 'color'),
              ('ao', 'ao'), ('occlusion', 'ao'), ('metal', 'metal'))


def roles_of(found):
    maps = {}
    for where, url in found:
        low = where.lower()
        role = next((r for word, r in ROLE_WORDS if word in low), None)
        if role and role not in maps:
            maps[role] = url
    if 'color' not in maps and found:
        maps['color'] = found[0][1]
    return maps


# ---------------------------------------------------------------------------------------------- local maps

def tileable(img, edge=0.12):
    """Make an image wrap: blend it with itself moved by half, through a mask that is 1 in the
    middle and 0 at the seams."""
    a = np.asarray(img, dtype=np.float32)
    h, w = a.shape[:2]
    b = np.roll(np.roll(a, h // 2, axis=0), w // 2, axis=1)
    y = np.minimum(np.arange(h), h - 1 - np.arange(h)) / (h * edge)
    x = np.minimum(np.arange(w), w - 1 - np.arange(w)) / (w * edge)
    m = np.clip(np.minimum.outer(y, x), 0, 1)[..., None]
    return Image.fromarray(np.clip(a * m + b * (1 - m), 0, 255).astype(np.uint8))


def derived(color, strength=2.0, rough=(0.55, 0.9)):
    """normal, roughness and AO from a colour map: its blurred brightness read as height."""
    lum = np.asarray(color.convert('L').filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32) / 255
    gx = (np.roll(lum, -1, axis=1) - np.roll(lum, 1, axis=1)) * strength
    gy = (np.roll(lum, -1, axis=0) - np.roll(lum, 1, axis=0)) * strength
    n = np.dstack([-gx, gy, np.ones_like(lum)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    normal = Image.fromarray(((n * 0.5 + 0.5) * 255).astype(np.uint8))
    lo, hi = rough
    r = lo + (hi - lo) * (1 - (lum - lum.min()) / max(1e-6, lum.max() - lum.min()))
    roughness = Image.fromarray((r * 255).astype(np.uint8))
    big = np.asarray(color.convert('L').filter(ImageFilter.GaussianBlur(8)), dtype=np.float32) / 255
    ao = np.clip(1 - (big - lum) * 1.5, 0.55, 1)
    return normal, roughness, Image.fromarray((ao * 255).astype(np.uint8))


def facade_drawn(spec, rng, n=512):
    """A facade drawn here when no image is paid for: wall colour with noise and a grid of windows
    (bays across, floors up), some lit by curtains, some with a darker frame."""
    across, up = spec['windows']
    wall = np.array(spec['colour'], dtype=np.float32)
    field = rng.normal(0, 1, (32, 32)).astype(np.float32)
    field = np.asarray(Image.fromarray(field).resize((n, n), Image.BICUBIC))
    rgb = np.clip(wall[None, None, :] * (1 + field[..., None] * 0.05), 0, 255).astype(np.uint8)
    img = Image.fromarray(rgb)
    d = ImageDraw.Draw(img)
    bw, fh = n / across, n / max(up, 1)
    for i in range(across):
        for j in range(max(up, 1)):
            if not up:
                x0, x1 = i * bw + bw * 0.08, (i + 1) * bw - bw * 0.08
                d.rectangle([x0, n * 0.15, x1, n * 0.85], fill=(38, 46, 52))
                continue
            x0, x1 = i * bw + bw * 0.28, (i + 1) * bw - bw * 0.28
            y0, y1 = j * fh + fh * 0.22, (j + 1) * fh - fh * 0.3
            d.rectangle([x0 - 3, y0 - 3, x1 + 3, y1 + 3], fill=(225, 225, 220))
            tone = tuple(int(v) for v in rng.integers(40, 90, 3))
            d.rectangle([x0, y0, x1, y1], fill=tone)
            d.line([(x0 + x1) / 2, y0, (x0 + x1) / 2, y1], fill=(225, 225, 220), width=3)
    return img


def drawn(spec, seed):
    """A small texture drawn here: a colour with noise, wood grain, leaf clumps, window frames, or
    an alpha cut-out (rings, bars)."""
    rng = np.random.default_rng(seed)
    n = 256
    base = np.array(spec['colour'], dtype=np.float32)
    noise = spec.get('noise', 0.05)
    field = rng.normal(0, 1, (n // 8, n // 8)).astype(np.float32)
    field = np.asarray(Image.fromarray(field).resize((n, n), Image.BICUBIC))
    fine = rng.normal(0, 0.5, (n, n)).astype(np.float32)
    v = 1 + (field * 0.7 + fine * 0.3) * noise
    if spec.get('grain'):
        v *= 1 + 0.12 * np.sin(np.linspace(0, 60, n))[None, :] * (1 + 0.3 * field)
    if spec.get('clumps'):
        v *= 0.75 + 0.5 * np.clip(field * 0.5 + 0.5, 0, 1)
    rgb = np.clip(base[None, None, :] * v[..., None], 0, 255).astype(np.uint8)
    img = Image.fromarray(rgb)
    alpha = None
    if spec.get('windows'):
        img = facade_drawn(spec, rng)
    if spec.get('frames'):
        d = ImageDraw.Draw(img)
        for x in range(0, n, n // 3):
            d.rectangle([x, 0, x + 6, n], fill=(225, 225, 220))
        d.rectangle([0, n // 2 - 3, n, n // 2 + 3], fill=(225, 225, 220))
    if spec.get('cutout'):
        alpha = Image.new('L', (512, 512), 0)
        d = ImageDraw.Draw(alpha)
        if spec['cutout'] == 'rings':
            d.rectangle([0, 0, 512, 10], fill=255)
            d.rectangle([0, 490, 512, 512], fill=255)
            for k in range(6):
                cx = (k + 0.5) * 512 / 6
                d.ellipse([cx - 40, 210, cx + 40, 290], outline=255, width=7)
            for k in range(12):
                x = k * 512 / 12
                d.rectangle([x, 470, x + 22, 478], fill=255)
        else:
            d.rectangle([0, 0, 512, 14], fill=255)
            d.rectangle([0, 470, 512, 484], fill=255)
            for k in range(18):
                x = (k + 0.5) * 512 / 18
                d.rectangle([x - 4, 0, x + 4, 512], fill=255)
        img = img.resize((512, 512))
    return img, alpha


# ---------------------------------------------------------------------------------------------- the stage

def key_of(name, spec):
    return name + '_' + hashlib.sha1(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8]


def make(job, run, library):
    index = json.loads((run / 'work' / 'geometry' / 'index.json').read_text(encoding='utf8'))
    wanted = list(index['materials'])
    # a tint needs its source
    for name in list(wanted):
        spec = CATALOG.get(name, {})
        if spec.get('how') == 'tint' and spec['of'] not in wanted:
            wanted.append(spec['of'])
    ledger = Ledger(run, float(job.get('fal_budget_usd', 1.0)))
    key = os.environ.get('FAL_KEY')
    out = run / 'work' / 'textures'
    out.mkdir(parents=True, exist_ok=True)
    made = {}
    order = sorted(wanted, key=lambda n: {'patina': 0, 'flux': 1, 'local': 2, 'tint': 3}.get(CATALOG.get(n, {}).get('how'), 4))
    for name in order:
        spec = CATALOG.get(name) or {'how': 'local', 'colour': (180, 180, 180), 'noise': 0.05}
        how = spec['how']
        lib = library / key_of(name, spec)
        if how == 'tint':
            src = made.get(spec['of'])
            if src is None:
                continue
            maps = {}
            for role, path in src['maps'].items():
                img = Image.open(path)
                if role == 'color':
                    a = np.asarray(img.convert('RGB'), dtype=np.float32) * np.array(spec['tint'])
                    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
                target = out / f'{name}_{role}.png'
                img.save(target)
                maps[role] = target
            made[name] = {'source': f"tint of {spec['of']}", 'maps': maps, 'usd': 0}
            continue
        if (lib / 'meta.json').exists():
            meta = json.loads((lib / 'meta.json').read_text(encoding='utf8'))
            made[name] = {'source': f"library ({meta.get('source')})", 'usd': 0,
                          'maps': {r: lib / f'{r}.png' for r in ('color', 'normal', 'rough', 'ao', 'alpha')
                                   if (lib / f'{r}.png').exists()}}
            continue
        lib.mkdir(parents=True, exist_ok=True)
        source, usd = 'local', 0.0
        maps = {}
        if how in ('patina', 'flux'):
            model = 'fal-ai/patina/material' if how == 'patina' else job.get('flux_model', 'fal-ai/flux/dev')
            price = PRICES[model]
            if key and ledger.can(price):
                try:
                    if how == 'patina':
                        payload = {'prompt': spec['prompt'], 'image_size': 'square_hd',
                                   'maps': ['basecolor', 'normal', 'roughness', 'height'], 'enable_prompt_expansion': False}
                    else:
                        payload = {'prompt': spec['prompt'] + ', ' + STYLE, 'image_size': {'width': SIZE, 'height': SIZE},
                                   'num_images': 1, 'enable_safety_checker': True}
                        if model.endswith('dev'):
                            payload.update(num_inference_steps=28, guidance_scale=3.5)
                    t = time.perf_counter()
                    result, request_id = fal(model, payload, key)
                    found = images_in(result)
                    roles = roles_of(found)
                    ledger.add(material=name, model=model, usd=price, request_id=request_id,
                               seconds=round(time.perf_counter() - t, 1), maps=sorted(roles), images=len(found))
                    for role, url in roles.items():
                        if role in ('color', 'normal', 'rough', 'ao', 'height'):
                            img = download(url)
                            if img.size[0] > SIZE:
                                img = img.resize((SIZE, SIZE), Image.LANCZOS)
                            maps[role] = img
                    source, usd = model, price
                except Exception as error:
                    print(f'  {name}: fal failed ({error}); drawing it here instead')
                    maps = {}
            elif not key:
                print(f'  {name}: no FAL_KEY; drawing it here')
            else:
                print(f'  {name}: over the budget (${ledger.spent:.3f} of ${ledger.budget}); drawing it here')
        if 'color' not in maps:
            colour = spec.get('colour') or fallback_colour(name)
            if name.startswith('facade_') and 'windows' not in spec:
                spec = dict(spec, windows=FACADE_GRID.get(name, (4, 3)))
            img, alpha = drawn(dict(spec, colour=colour, noise=spec.get('noise', 0.12)), seed=len(name))
            maps['color'] = img
            if alpha is not None:
                maps['alpha'] = alpha
        if how == 'flux' and 'color' in maps and source != 'local':
            maps['color'] = tileable(maps['color'], edge=0.06)
        if 'normal' not in maps or 'rough' not in maps:
            nrm, rough, ao = derived(maps['color'], strength=3.0 if how != 'local' else 1.0,
                                     rough=(spec.get('rough', 0.6) * 0.85, min(1, spec.get('rough', 0.6) * 1.2)))
            maps.setdefault('normal', nrm)
            maps.setdefault('rough', rough)
            maps.setdefault('ao', ao)
        if 'height' in maps and 'ao' not in maps:
            h = maps.pop('height').convert('L')
            big = h.filter(ImageFilter.GaussianBlur(10))
            ao = np.clip(1 - (np.asarray(big, np.float32) - np.asarray(h, np.float32)) / 255 * 2, 0.5, 1)
            maps['ao'] = Image.fromarray((ao * 255).astype(np.uint8))
        maps.pop('height', None)
        paths = {}
        for role, img in maps.items():
            p = lib / f'{role}.png'
            (img if role in ('color', 'normal') else img.convert('L')).save(p)
            paths[role] = p
        (lib / 'meta.json').write_text(json.dumps({'name': name, 'source': source, 'usd': usd, 'spec': spec,
                                                   'made': time.strftime('%Y-%m-%d')}, ensure_ascii=False), encoding='utf8')
        made[name] = {'source': source, 'maps': paths, 'usd': usd}
    # every map copied into the run (paths relative to it), so the run alone is enough to build or look
    maps_dir = out / 'maps'
    maps_dir.mkdir(exist_ok=True)
    rel = {}
    for n, m in made.items():
        rel[n] = {'source': m['source'], 'usd': m['usd'], 'maps': {}}
        for r, p in m['maps'].items():
            target = maps_dir / f'{n}_{r}.png'
            if Path(p).resolve() != target.resolve():
                shutil.copyfile(p, target)
            rel[n]['maps'][r] = str(target.relative_to(run))
    (out / 'made.json').write_text(json.dumps(rel, indent=1, ensure_ascii=False), encoding='utf8')
    sheet(made, run / 'preview_materials.jpg')
    paid = {n: m['source'] for n, m in made.items() if m['usd']}
    summary = {'materials': len(made), 'paid_now': paid, 'usd_this_run': round(sum(m['usd'] for m in made.values()), 4),
               'usd_ledger_total': round(ledger.spent, 4), 'budget': ledger.budget,
               'from_library': sorted(n for n, m in made.items() if str(m['source']).startswith('library')),
               'drawn_here': sorted(n for n, m in made.items() if m['source'] == 'local')}
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return summary


FACADE_GRID = {'facade_pavilion': (2, 0), 'facade_mall': (2, 0), 'facade_garage': (4, 0)}
FACADE_COLOUR = {'facade_panel_9': (196, 196, 190), 'facade_panel_tower': (205, 188, 160), 'facade_brick_5': (200, 192, 170),
                 'facade_modern': (170, 100, 80), 'facade_pavilion': (75, 55, 45), 'facade_mall': (200, 80, 45),
                 'facade_garage': (120, 110, 100), 'facade_plaster': (215, 205, 180), 'facade_church': (190, 100, 70)}


def fallback_colour(name):
    if name in FACADE_COLOUR:
        return FACADE_COLOUR[name]
    table = {'facade': (190, 185, 175), 'asphalt': (70, 70, 72), 'grass': (90, 120, 60), 'roof': (60, 58, 56),
             'pavement': (140, 136, 130), 'concrete': (150, 150, 146), 'dirt': (110, 90, 70), 'plinth': (100, 80, 70),
             'balcony': (170, 170, 165)}
    for k, c in table.items():
        if k in name:
            return c
    return (170, 170, 170)


def sheet(made, path):
    """All colour maps on one contact sheet, with names, for a look."""
    names = sorted(made)
    cols = 8
    cell = 160
    rows = math.ceil(len(names) / cols)
    img = Image.new('RGB', (cols * cell, rows * (cell + 16)), (30, 30, 30))
    d = ImageDraw.Draw(img)
    for i, n in enumerate(names):
        p = made[n]['maps'].get('color')
        if not p:
            continue
        t = Image.open(p).convert('RGB').resize((cell - 4, cell - 4))
        x, y = (i % cols) * cell, (i // cols) * (cell + 16)
        img.paste(t, (x + 2, y + 2))
        d.text((x + 3, y + cell), (n + (' $' if made[n]['usd'] else ''))[:24], fill=(230, 230, 230))
    img.save(path, quality=85)
