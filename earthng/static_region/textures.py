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
# a facade image must be wall and windows edge to edge: no sky, no ground, no corner of a building
WALL = ('an orthographic straight-on close crop of the wall only, the wall fills the whole frame edge to edge, '
        'no sky, no ground, no roof, no building corners, no trees, no people, no text, flat overcast light, '
        'architectural texture swatch')

# material: how it is made. 'patina' and 'flux' are paid (prompt), 'tint' reuses another material's
# maps with a colour change, 'local' is drawn here. roughness and metal go into the material.
CATALOG = {
    # --- ground (PATINA: full PBR from one call)
    'asphalt_road': {'how': 'patina', 'prompt': 'worn dark grey city asphalt road surface, fine aggregate, slight cracks and patched repairs, wet-looking after rain dried'},
    'pavement_tiles': {'how': 'patina', 'prompt': 'grey concrete paving bricks in a herringbone pattern, Eastern European city sidewalk, slightly dirty joints, a few fallen leaves'},
    'grass_yard': {'how': 'patina', 'prompt': 'short city lawn grass in autumn, green with yellowing patches, some fallen leaves and bare soil spots'},
    'concrete': {'how': 'patina', 'prompt': 'weathered grey precast concrete, stains and small pores, Soviet era'},
    'roof_bitumen': {'how': 'patina', 'prompt': 'top-down view of a flat apartment-block roof: dark grey bitumen roll roofing with long straight overlapping seams and repair patches'},
    'dirt': {'how': 'patina', 'prompt': 'compacted brown soil with small stones, dry patches, city yard ground'},
    # --- facades (FLUX image: 4 window bays wide, 3 floors high; maps derived here)
    'facade_panel_9': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'wall of a 1970s Soviet prefabricated concrete panel apartment block: light grey concrete panels with dark joints, a regular grid of plain double windows, exactly 4 windows across and 3 floors up'},
    'facade_panel_tower': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'wall of a 1980s Kyiv residential tower: beige and light brown small ceramic tile cladding panels, a regular grid of plain windows, exactly 4 windows across and 3 floors up'},
    'facade_brick_5': {'how': 'flux', 'tile': (12.8, 8.4), 'prompt': 'wall of a 1960s khrushchyovka: pale grey-white silicate brick, a regular grid of plain wooden-framed windows, exactly 4 windows across and 3 floors up'},
    'facade_modern': {'how': 'flux', 'tile': (13.6, 8.4), 'prompt': 'wall of a 2005 Ukrainian residential building: red-brown brick with light plaster bands, white plastic windows in a regular grid, exactly 4 windows across and 3 floors up'},
    'facade_pavilion': {'how': 'flux', 'tile': (8.0, 3.2), 'prompt': 'front wall of a row of small street shops: dark brown metal composite panels, two wide dark glass shop windows with a door between, no signs'},
    'facade_mall': {'how': 'flux', 'tile': (12.0, 9.0), 'prompt': 'wall of a shopping centre: orange-red metal composite cladding panels with thin joints, no windows, no signs'},
    'facade_garage': {'how': 'flux', 'tile': (12.0, 2.8), 'prompt': 'row of old Soviet metal garage doors in faded blue, green, brown and grey paint, brick between them, rust streaks, exactly 4 doors across'},
    'facade_plaster': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'wall of a Soviet public building: light cream plaster, a regular grid of plain windows, exactly 4 windows across and 3 floors up'},
    'facade_church': {'how': 'flux', 'tile': (12.0, 8.4), 'prompt': 'wall of a new Orthodox church: red-orange brick with white stone trims, tall narrow arched windows in a row'},
    'plinth_tile': {'how': 'flux', 'tile': (2.0, 1.0), 'prompt': 'base of an apartment building, dark brown ceramic tiles, small stains'},
    'balcony_front': {'how': 'flux', 'tile': (3.0, 1.0), 'prompt': 'close-up of the front of an enclosed balcony parapet: corrugated light grey metal sheet and painted concrete, horizontal'},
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
    'iron_cast': {'how': 'local', 'colour': (48, 46, 44), 'noise': 0.2, 'rough': 0.55, 'metal': 0.6, 'grid': True},
    'iron_grate': {'how': 'local', 'colour': (40, 38, 36), 'noise': 0.15, 'rough': 0.5, 'metal': 0.6, 'bars_dark': True},
    'sign_crossing': {'how': 'local', 'colour': (20, 80, 170), 'noise': 0.0, 'rough': 0.4, 'sign': 'crossing'},
    'tyre': {'how': 'local', 'colour': (25, 25, 25), 'noise': 0.05, 'rough': 0.9},
    'sign_board_0': {'how': 'local', 'colour': (30, 110, 60), 'noise': 0.02, 'rough': 0.4, 'board': True},
    'sign_board_1': {'how': 'local', 'colour': (180, 40, 40), 'noise': 0.02, 'rough': 0.4, 'board': True},
    'sign_board_2': {'how': 'local', 'colour': (240, 190, 30), 'noise': 0.02, 'rough': 0.4, 'board': True},
    'sign_board_3': {'how': 'local', 'colour': (30, 70, 150), 'noise': 0.02, 'rough': 0.4, 'board': True},
    'metal_galv': {'how': 'local', 'colour': (165, 170, 172), 'noise': 0.06, 'rough': 0.35, 'metal': 0.9},
    'metal_red': {'how': 'local', 'colour': (190, 40, 35), 'noise': 0.05, 'rough': 0.4, 'metal': 0.3},
    'metal_white': {'how': 'local', 'colour': (225, 225, 222), 'noise': 0.04, 'rough': 0.4, 'metal': 0.3},
    'ac_white': {'how': 'local', 'colour': (222, 222, 216), 'noise': 0.05, 'rough': 0.5},
    'paint_redwhite': {'how': 'local', 'colour': (200, 40, 35), 'rough': 0.4, 'stripes': True},
    'paint_green_table': {'how': 'local', 'colour': (40, 110, 70), 'noise': 0.05, 'rough': 0.6},
    'wall_concrete': {'how': 'tint', 'of': 'concrete', 'tint': (0.92, 0.92, 0.9)},
    'hedge_leaves': {'how': 'local', 'colour': (55, 90, 40), 'noise': 0.35, 'rough': 0.85, 'clumps': True},
    'net_cutout': {'how': 'local', 'colour': (235, 235, 235), 'rough': 0.6, 'cutout': 'net'},
    'cage_cutout': {'how': 'local', 'colour': (60, 110, 60), 'rough': 0.5, 'cutout': 'cage'},
    'grate_cutout': {'how': 'local', 'colour': (40, 40, 42), 'rough': 0.5, 'cutout': 'grate'},
    'grass_cutout': {'how': 'local', 'colour': (95, 120, 55), 'rough': 0.9, 'cutout': 'grass'},
    'intercom_face': {'how': 'local', 'colour': (150, 152, 155), 'rough': 0.4, 'panel': 'intercom'},
    'notice_paper': {'how': 'local', 'colour': (200, 190, 170), 'rough': 0.8, 'panel': 'notices'},
    'tyre_paint': {'how': 'local', 'colour': (230, 230, 230), 'noise': 0.1, 'rough': 0.8},
    'asphalt_patch': {'how': 'tint', 'of': 'asphalt_road', 'tint': (0.7, 0.7, 0.72)},
    'water_surface': {'how': 'local', 'colour': (52, 72, 70), 'noise': 0.04, 'rough': 0.05},
    'roof_red': {'how': 'tint', 'of': 'roof_bitumen', 'tint': (1.9, 1.0, 0.85)},
    'roof_green': {'how': 'tint', 'of': 'roof_bitumen', 'tint': (0.8, 1.4, 0.9)},
    'roof_blue': {'how': 'tint', 'of': 'roof_bitumen', 'tint': (0.8, 0.95, 1.6)},
    'sign_give_way': {'how': 'local', 'colour': (240, 240, 240), 'sign': 'give_way'},
    'sign_speed50': {'how': 'local', 'colour': (240, 240, 240), 'sign': 'speed50'},
    'sign_bus_stop': {'how': 'local', 'colour': (20, 80, 170), 'sign': 'bus_stop'},
    'insulation_plaster': {'how': 'local', 'colour': (226, 220, 200), 'noise': 0.06, 'rough': 0.8},
    'insulation_peach': {'how': 'local', 'colour': (225, 196, 160), 'noise': 0.06, 'rough': 0.8},
    'laundry': {'how': 'local', 'colour': (200, 200, 210), 'noise': 0.3, 'rough': 0.9, 'clumps': True},
    'puddle': {'how': 'local', 'colour': (40, 44, 48), 'noise': 0.03, 'rough': 0.02},
    'sofa': {'how': 'local', 'colour': (110, 80, 60), 'noise': 0.2, 'rough': 0.9},
    'stone': {'how': 'local', 'colour': (120, 118, 112), 'noise': 0.25, 'rough': 0.85},
    'pothole': {'how': 'local', 'colour': (34, 33, 32), 'noise': 0.25, 'rough': 0.9},
    'oil_stain': {'how': 'local', 'colour': (30, 30, 34), 'noise': 0.1, 'rough': 0.3, 'opacity': 0.6},
    'gutter_leaves': {'how': 'local', 'colour': (120, 95, 55), 'noise': 0.4, 'rough': 0.9, 'clumps': True},
    'tactile': {'how': 'local', 'colour': (220, 180, 40), 'noise': 0.05, 'rough': 0.7, 'dots': True},
    'cycle_red': {'how': 'tint', 'of': 'asphalt_road', 'tint': (1.7, 0.85, 0.7)},
    'flowers': {'how': 'local', 'colour': (70, 100, 45), 'noise': 0.3, 'rough': 0.8, 'flowers': True},
    'poster_a': {'how': 'local', 'colour': (40, 120, 190), 'rough': 0.3, 'poster': 0},
    'poster_b': {'how': 'local', 'colour': (220, 120, 40), 'rough': 0.3, 'poster': 1},
    'vending_face': {'how': 'local', 'colour': (180, 30, 40), 'rough': 0.3, 'poster': 2},
    'cone_orange': {'how': 'local', 'colour': (240, 110, 20), 'noise': 0.03, 'rough': 0.5, 'stripes_white': True},
    'damp_streak': {'how': 'local', 'colour': (60, 60, 55), 'rough': 0.9, 'cutout': 'streak'},
    'graffiti_0': {'how': 'local', 'colour': (200, 40, 160), 'rough': 0.6, 'cutout': 'graffiti'},
    'graffiti_1': {'how': 'local', 'colour': (40, 160, 220), 'rough': 0.6, 'cutout': 'graffiti'},
    'graffiti_2': {'how': 'local', 'colour': (30, 30, 30), 'rough': 0.6, 'cutout': 'graffiti'},
    'shelter_plate': {'how': 'local', 'colour': (20, 120, 60), 'rough': 0.4, 'sign': 'shelter'},
    'litter': {'how': 'local', 'colour': (220, 220, 215), 'rough': 0.7, 'cutout': 'litter'},
    # П3
    'solar_cell': {'how': 'local', 'colour': (25, 35, 70), 'rough': 0.2, 'metal': 0.2, 'cells': True},
    'granite': {'how': 'local', 'colour': (95, 88, 86), 'noise': 0.3, 'rough': 0.5},
    'bronze': {'how': 'local', 'colour': (70, 90, 70), 'noise': 0.25, 'rough': 0.45, 'metal': 0.7},
    'sign_children': {'how': 'local', 'colour': (240, 240, 240), 'sign': 'children'},
    'atm_face': {'how': 'local', 'colour': (60, 64, 70), 'rough': 0.35, 'panel': 'atm'},
    'bag_black': {'how': 'local', 'colour': (22, 22, 24), 'noise': 0.08, 'rough': 0.35},
    'generator_body': {'how': 'local', 'colour': (200, 60, 30), 'noise': 0.06, 'rough': 0.5},
    'sandbag': {'how': 'local', 'colour': (150, 135, 100), 'noise': 0.25, 'rough': 0.95},
    'mural_0': {'how': 'flux', 'whole': True, 'prompt': 'a large original painted mural seen straight on, filling the whole frame edge to edge: stylised sunflowers, wheat and a pair of storks in Ukrainian folk-art style, bold flat colours on a light background, no text, no letters, no signature, no building, no sky'},
    'mural_1': {'how': 'flux', 'whole': True, 'prompt': 'a large original painted mural seen straight on, filling the whole frame edge to edge: an abstract composition of blue and yellow waves, birds and a rising sun, flat graphic style, no text, no letters, no signature, no building, no sky'},
    'mural_2': {'how': 'flux', 'whole': True, 'prompt': 'a large original painted mosaic seen straight on, filling the whole frame edge to edge: a Soviet-modernist style mosaic of a girl planting a tree among geometric shapes, small square tiles, no text, no letters, no building, no sky'},
    # the winter variant: two FAL sets, the rest tinted or drawn here
    'snow_ground': {'how': 'patina', 'prompt': 'fresh snow cover on a city lawn seen from above, soft bumps, a few footprints and twigs, overcast light'},
    'snow_road': {'how': 'patina', 'prompt': 'packed snow and ice on a city road, grey slush in tyre tracks, salt and grit stains, Eastern European winter'},
    'snow_pavement': {'how': 'tint', 'of': 'snow_road', 'tint': (1.12, 1.12, 1.14)},
    'snow_roof': {'how': 'tint', 'of': 'snow_ground', 'tint': (0.97, 0.97, 1.0)},
    'ice': {'how': 'local', 'colour': (170, 185, 200), 'noise': 0.08, 'rough': 0.05},
    'salt_stain': {'how': 'local', 'colour': (225, 222, 215), 'rough': 0.9, 'cutout': 'litter'},
    'twig_card': {'how': 'local', 'colour': (70, 58, 48), 'rough': 0.9, 'cutout': 'twigs'},
    'leaf_card': {'how': 'local', 'colour': (88, 110, 46), 'rough': 0.8, 'cutout': 'leaves'},
    'needle_card': {'how': 'local', 'colour': (42, 66, 38), 'rough': 0.85, 'cutout': 'needles'},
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


SEG = {'0': 'abcfed', '1': 'bc', '2': 'abged', '3': 'abgcd', '4': 'fgbc', '5': 'afgcd', '6': 'afgedc', '7': 'abc',
       '8': 'abcdefg', '9': 'abcdfg'}


def draw_digits(d, text, cx, cy, h, colour):
    """Digits as seven-segment strokes (letters after a number become a small bar)."""
    w = h * 0.55
    digits = [c for c in text if c.isdigit()]
    total = len(digits) * (w + h * 0.2)
    x = cx - total / 2
    for c in digits:
        x0, y0, x1, y1, ym = x, cy - h / 2, x + w, cy + h / 2, cy
        lines = {'a': (x0, y0, x1, y0), 'b': (x1, y0, x1, ym), 'c': (x1, ym, x1, y1), 'd': (x0, y1, x1, y1),
                 'e': (x0, ym, x0, y1), 'f': (x0, y0, x0, ym), 'g': (x0, ym, x1, ym)}
        for seg in SEG[c]:
            d.line(lines[seg], fill=colour, width=max(3, int(h / 7)))
        x += w + h * 0.2


def number_plate(text):
    """A house number plate: dark blue with a white edge and the number (addr:housenumber)."""
    img = Image.new('RGB', (256, 180), (25, 55, 120))
    d = ImageDraw.Draw(img)
    d.rectangle([4, 4, 251, 175], outline=(240, 240, 240), width=6)
    draw_digits(d, text, 128, 90, 100, (245, 245, 245))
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
    if spec.get('board'):
        # a plain sign: a light border and a lighter band where letters would be, no words
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, n - 1, n - 1], outline=(235, 235, 230), width=10)
        d.rectangle([n * 0.12, n * 0.38, n * 0.88, n * 0.62], fill=tuple(min(255, int(c * 1.6) + 40) for c in spec['colour']))
    if spec.get('grid'):
        d = ImageDraw.Draw(img)
        for k in range(0, n, 16):
            d.line([k, 0, k, n], fill=(30, 29, 28), width=3)
            d.line([0, k, n, k], fill=(30, 29, 28), width=3)
    if spec.get('bars_dark'):
        d = ImageDraw.Draw(img)
        for k in range(0, n, 20):
            d.rectangle([k, 10, k + 9, n - 10], fill=(8, 8, 8))
    if spec.get('cells'):
        d = ImageDraw.Draw(img)
        for i in range(0, n, n // 6):
            d.line([i, 0, i, n], fill=(170, 175, 185), width=2)
        for j in range(0, n, n // 10):
            d.line([0, j, n, j], fill=(90, 100, 130), width=1)
    if spec.get('panel') == 'atm':
        d = ImageDraw.Draw(img)
        d.rectangle([50, 30, 206, 120], fill=(30, 70, 110))
        for r in range(4):
            for c in range(3):
                d.rectangle([80 + c * 34, 140 + r * 22, 104 + c * 34, 156 + r * 22], fill=(190, 190, 195))
        d.rectangle([70, 240, 186, 250], fill=(20, 20, 20))
    if spec.get('sign') == 'children':
        img = Image.new('RGB', (256, 256), (235, 235, 235))
        d = ImageDraw.Draw(img)
        d.polygon([(128, 12), (248, 232), (8, 232)], fill=(200, 30, 30))
        d.polygon([(128, 56), (212, 206), (44, 206)], fill=(245, 245, 245))
        for cx, h in ((108, 1.0), (148, 0.8)):
            d.ellipse([cx - 9, 110, cx + 9, 128], fill=(20, 20, 20))
            d.line([cx, 128, cx, 128 + 34 * h], fill=(20, 20, 20), width=8)
            d.line([cx, 128 + 34 * h, cx - 10, 196], fill=(20, 20, 20), width=6)
            d.line([cx, 128 + 34 * h, cx + 10, 196], fill=(20, 20, 20), width=6)
    if spec.get('dots'):
        d = ImageDraw.Draw(img)
        for i in range(8):
            for j in range(8):
                cx, cy = 16 + i * 32, 16 + j * 32
                d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=(245, 205, 60))
    if spec.get('flowers'):
        d = ImageDraw.Draw(img)
        for k in range(160):
            x, y = rng.uniform(0, n), rng.uniform(0, n)
            col = [(220, 60, 60), (240, 200, 40), (240, 240, 240), (200, 90, 200)][int(rng.integers(0, 4))]
            d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=col)
    if spec.get('poster') is not None:
        # an advert with no words or brands: colour fields, a shape, a band
        k = spec['poster']
        img = Image.new('RGB', (512, 256), spec['colour'])
        d = ImageDraw.Draw(img)
        d.rectangle([0, 190, 512, 256], fill=(245, 245, 240))
        d.ellipse([300, 30, 470, 200], fill=tuple(255 - c for c in spec['colour']))
        for j in range(3):
            d.rectangle([30, 40 + j * 40, 250 - j * 40, 62 + j * 40], fill=(250, 250, 250))
        if k == 2:
            img = Image.new('RGB', (256, 512), spec['colour'])
            d = ImageDraw.Draw(img)
            d.rectangle([20, 40, 236, 330], fill=(30, 30, 35))
            for r in range(5):
                for c in range(4):
                    d.rectangle([30 + c * 52, 50 + r * 56, 70 + c * 52, 96 + r * 56], fill=tuple(int(v) for v in rng.integers(60, 230, 3)))
    if spec.get('stripes_white'):
        d = ImageDraw.Draw(img)
        d.rectangle([0, n * 0.35, n, n * 0.5], fill=(240, 240, 240))
    if spec.get('sign') == 'shelter':
        img = Image.new('RGB', (256, 170), (20, 120, 60))
        d = ImageDraw.Draw(img)
        d.rectangle([4, 4, 251, 165], outline=(245, 245, 245), width=6)
        d.polygon([(40, 85), (110, 40), (110, 70), (210, 70), (210, 100), (110, 100), (110, 130)], fill=(245, 245, 245))
    if spec.get('stripes'):
        d = ImageDraw.Draw(img)
        for k in range(0, n, 64):
            d.rectangle([k, 0, k + 31, n], fill=(240, 240, 240))
    if spec.get('panel') == 'intercom':
        d = ImageDraw.Draw(img)
        d.rectangle([60, 30, 196, 90], fill=(40, 60, 70))
        for r in range(4):
            for c in range(3):
                d.rectangle([70 + c * 42, 110 + r * 32, 100 + c * 42, 132 + r * 32], fill=(70, 70, 72))
    if spec.get('panel') == 'notices':
        d = ImageDraw.Draw(img)
        img.paste((95, 70, 45), (0, 0, n, n))
        for k in range(9):
            x0, y0 = int(rng.integers(5, n - 80)), int(rng.integers(5, n - 90))
            d.rectangle([x0, y0, x0 + int(rng.integers(50, 90)), y0 + int(rng.integers(60, 100))], fill=(236, 232, 220))
            for line in range(5):
                d.line([x0 + 6, y0 + 12 + line * 10, x0 + 40, y0 + 12 + line * 10], fill=(120, 120, 120), width=2)
    if spec.get('sign') in ('give_way', 'speed50', 'bus_stop'):
        img = Image.new('RGB', (256, 256), (235, 235, 235))
        d = ImageDraw.Draw(img)
        if spec['sign'] == 'give_way':
            d.polygon([(10, 30), (246, 30), (128, 236)], fill=(200, 30, 30))
            d.polygon([(52, 54), (204, 54), (128, 186)], fill=(245, 245, 245))
        elif spec['sign'] == 'speed50':
            d.ellipse([8, 8, 248, 248], fill=(200, 30, 30))
            d.ellipse([40, 40, 216, 216], fill=(245, 245, 245))
            draw_digits(d, '50', 128, 128, 70, (20, 20, 20))
        else:
            img = Image.new('RGB', (256, 256), (20, 80, 170))
            d = ImageDraw.Draw(img)
            d.rectangle([40, 70, 216, 170], fill=(245, 245, 245))
            d.rectangle([52, 82, 204, 120], fill=(20, 80, 170))
            for x in (70, 186):
                d.ellipse([x - 16, 160, x + 16, 192], fill=(245, 245, 245))
    if spec.get('sign') == 'crossing':
        # a generic pedestrian-crossing sign: blue square, white triangle, a walking figure, zebra
        img = Image.new('RGB', (256, 256), (20, 80, 170))
        d = ImageDraw.Draw(img)
        d.rectangle([4, 4, 251, 251], outline=(240, 240, 240), width=6)
        d.polygon([(128, 26), (232, 222), (24, 222)], fill=(245, 245, 245))
        for k in range(5):
            d.rectangle([62 + k * 28, 196, 76 + k * 28, 212], fill=(20, 20, 20))
        d.ellipse([118, 86, 138, 106], fill=(20, 20, 20))
        d.line([128, 108, 124, 150], fill=(20, 20, 20), width=9)
        d.line([124, 150, 104, 186], fill=(20, 20, 20), width=8)
        d.line([124, 150, 146, 184], fill=(20, 20, 20), width=8)
        d.line([126, 118, 104, 138], fill=(20, 20, 20), width=7)
        d.line([126, 118, 150, 132], fill=(20, 20, 20), width=7)
    if spec.get('frames'):
        d = ImageDraw.Draw(img)
        for x in range(0, n, n // 3):
            d.rectangle([x, 0, x + 6, n], fill=(225, 225, 220))
        d.rectangle([0, n // 2 - 3, n, n // 2 + 3], fill=(225, 225, 220))
    if spec.get('cutout'):
        alpha = Image.new('L', (512, 512), 0)
        d = ImageDraw.Draw(alpha)
        if spec['cutout'] in ('leaves', 'needles'):
            # 2 x 2 cells of leaf clusters: small leaves (or needle tufts) in varied greens and
            # autumn yellows, the alpha their shapes; the colour map is drawn with them
            img = Image.new('RGB', (512, 512), tuple(int(c * 0.7) for c in spec['colour']))
            dc = ImageDraw.Draw(img)
            for cell in range(4):
                ox, oy = (cell % 2) * 256, (cell // 2) * 256
                for k in range(260 if spec['cutout'] == 'leaves' else 420):
                    r = rng.uniform(0, 1) ** 0.6 * 118
                    t = rng.uniform(0, 6.283)
                    x, y = ox + 128 + r * math.cos(t), oy + 128 + r * math.sin(t)
                    base = np.array(spec['colour'], dtype=float)
                    if spec['cutout'] == 'leaves' and rng.random() < 0.22:
                        base = np.array((170, 150, 60), dtype=float)        # yellowing leaves
                    col = tuple(int(v) for v in np.clip(base * rng.uniform(0.7, 1.3), 0, 255))
                    if spec['cutout'] == 'leaves':
                        a = rng.uniform(0, 3.14)
                        lx, ly = 7 * math.cos(a), 7 * math.sin(a)
                        box = [x - 6, y - 6, x + 6, y + 6]
                        d.ellipse(box, fill=255)
                        dc.ellipse(box, fill=col)
                    else:
                        a = rng.uniform(0, 3.14)
                        lx, ly = 9 * math.cos(a), 9 * math.sin(a)
                        d.line([x - lx, y - ly, x + lx, y + ly], fill=255, width=2)
                        dc.line([x - lx, y - ly, x + lx, y + ly], fill=col, width=2)
                # twigs
                for k in range(5):
                    t = rng.uniform(0, 6.283)
                    d.line([ox + 128, oy + 128, ox + 128 + 100 * math.cos(t), oy + 128 + 100 * math.sin(t)], fill=255, width=2)
                    dc.line([ox + 128, oy + 128, ox + 128 + 100 * math.cos(t), oy + 128 + 100 * math.sin(t)], fill=(70, 58, 45), width=2)
            return img, alpha
        if spec['cutout'] == 'twigs':
            img = Image.new('RGB', (256, 256), spec['colour'])
            alpha = Image.new('L', (256, 256), 0)
            d = ImageDraw.Draw(alpha)
            for k in range(24):
                x, y = rng.uniform(0, 256), rng.uniform(0, 256)
                ang = rng.uniform(0, math.tau)
                for seg in range(4):
                    ang += rng.uniform(-0.6, 0.6)
                    x1, y1 = x + math.cos(ang) * 22, y + math.sin(ang) * 22
                    d.line([x, y, x1, y1], fill=255, width=max(1, 4 - seg))
                    x, y = x1, y1
            return img, alpha
        if spec['cutout'] in ('streak', 'graffiti', 'litter'):
            img = Image.new('RGB', (256, 256), spec['colour'])
            dc = ImageDraw.Draw(img)
            alpha = Image.new('L', (256, 256), 0)
            d = ImageDraw.Draw(alpha)
            if spec['cutout'] == 'streak':
                for k in range(14):
                    x = rng.uniform(60, 196)
                    d.line([x, 0, x + rng.uniform(-8, 8), rng.uniform(80, 256)], fill=int(rng.integers(40, 110)), width=int(rng.integers(6, 20)))
                alpha = alpha.filter(ImageFilter.GaussianBlur(6))
            elif spec['cutout'] == 'graffiti':
                # abstract tag strokes, no letters
                for k in range(5):
                    pts = [(rng.uniform(20, 236), rng.uniform(60, 200)) for _ in range(6)]
                    col = tuple(int(v) for v in np.clip(np.array(spec['colour']) * rng.uniform(0.7, 1.2), 0, 255))
                    d.line(pts, fill=230, width=int(rng.integers(8, 16)))
                    dc.line(pts, fill=col, width=int(rng.integers(8, 16)))
            else:
                for k in range(10):
                    x, y = rng.uniform(20, 236), rng.uniform(20, 236)
                    w, h = rng.uniform(6, 20), rng.uniform(3, 12)
                    col = [(230, 230, 225), (60, 120, 200), (200, 50, 40), (240, 210, 60), (90, 160, 70)][int(rng.integers(0, 5))]
                    d.rectangle([x, y, x + w, y + h], fill=255)
                    dc.rectangle([x, y, x + w, y + h], fill=col)
            return img, alpha
        if spec['cutout'] == 'grass':
            img = Image.new('RGB', (256, 256), spec['colour'])
            dc = ImageDraw.Draw(img)
            alpha = Image.new('L', (256, 256), 0)
            d = ImageDraw.Draw(alpha)
            for k in range(70):
                x = rng.uniform(10, 246)
                h = rng.uniform(80, 250)
                lean = rng.uniform(-30, 30)
                col = tuple(int(v) for v in np.clip(np.array(spec['colour']) * rng.uniform(0.7, 1.35), 0, 255))
                if rng.random() < 0.3:
                    col = (150, 140, 80)
                d.line([x, 256, x + lean, 256 - h], fill=255, width=3)
                dc.line([x, 256, x + lean, 256 - h], fill=col, width=3)
            return img, alpha
        if spec['cutout'] in ('net', 'cage', 'grate'):
            step = {'net': 22, 'cage': 30, 'grate': 64}[spec['cutout']]
            width = {'net': 3, 'cage': 4, 'grate': 9}[spec['cutout']]
            for k in range(0, 512, step):
                d.line([k, 0, k, 512], fill=255, width=width)
                d.line([0, k, 512, k], fill=255, width=width)
            if spec['cutout'] == 'grate':
                d.rectangle([0, 0, 511, 511], outline=255, width=14)
            return img.resize((512, 512)), alpha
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
    wanted = list(index['materials']) + [m for m in index.get('materials_extra', []) if m not in index['materials']]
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
        spec = CATALOG.get(name) or ({'how': 'local', 'plate': name[4:]} if name.startswith('num_') else
                                     {'how': 'local', 'colour': (180, 180, 180), 'noise': 0.05})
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
                        suffix = '' if spec.get('whole') else ', ' + (WALL if name.startswith(('facade_', 'balcony_', 'plinth_')) else STYLE)
                        payload = {'prompt': spec['prompt'] + suffix, 'image_size': {'width': SIZE, 'height': SIZE},
                                   'num_images': 1, 'enable_safety_checker': True}
                        if model.endswith('dev'):
                            payload.update(num_inference_steps=28, guidance_scale=3.5)
                    t = time.perf_counter()
                    result, request_id = fal(model, payload, key)
                    found = images_in(result)
                    roles = roles_of(found)
                    if how == 'patina' and len(found) > 1 and not {'normal', 'rough'} & set(roles):
                        # no names that say which map is which: the order asked for (basecolor, normal,
                        # roughness, height), as the result lists them
                        order = ['color', 'normal', 'rough', 'height']
                        roles = {order[i]: url for i, (_, url) in enumerate(found[:4])}
                    ledger.add(material=name, model=model, usd=price, request_id=request_id,
                               seconds=round(time.perf_counter() - t, 1), maps=sorted(roles), images=len(found),
                               where=[w for w, _ in found], keys=sorted(result) if isinstance(result, dict) else None)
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
        if 'color' not in maps and spec.get('plate'):
            maps['color'] = number_plate(spec['plate'])
        if 'color' not in maps:
            colour = spec.get('colour') or fallback_colour(name)
            if name.startswith('facade_') and 'windows' not in spec:
                spec = dict(spec, windows=FACADE_GRID.get(name, (4, 3)))
            img, alpha = drawn(dict(spec, colour=colour, noise=spec.get('noise', 0.12)), seed=len(name))
            maps['color'] = img
            if alpha is not None:
                maps['alpha'] = alpha
        if how == 'flux' and 'color' in maps and source != 'local' and not spec.get('whole'):
            # keep the middle: generators like to frame a wall with a little of its surroundings
            c = maps['color']
            w, h = c.size
            m = int(min(w, h) * 0.08)
            maps['color'] = tileable(c.crop((m, m, w - m, h - m)).resize((w, h), Image.LANCZOS), edge=0.06)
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
