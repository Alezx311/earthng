"""Garden and wayside plants from the picture library: cut-out cards by region family.

  python earthng/plant_art.py --sheet out/plants   # the chosen takes of every family on a checker, to look at
  python earthng/plant_art.py --lua                # choose anew: plant_cells.json and e2r/plant_lib.lua

Until now a garden was the game's stock bushes: most players have no flora pack, and a Ukrainian
plot, an English front garden and a yard in Zanzibar grew the same three shrubs. The library
(earthng/assetlab, data/library2d/raw/plant, kept out of Git) has 40 plants photographed from the
side on a flat colour, 18 takes each. Here every take is cut from its background, judged, the best
few of a subject kept and packed an atlas a family of regions, so a tile needs one material:

  plant_lib_<family>.color      the plants, each trimmed to itself with its foot on its cell's bottom edge
  plant_lib_<family>_o.data     their outlines, half the size

and plant_lib.lua says where each cell lies, how tall the plant stands, how it is drawn (two
crossed cards, a row of clumps, a card on a wall) and RULES: what grows where (generator.lua
VEG.PLANTS). The generator draws them as cards into one quiet mesh a tile: no Forest item, no
collision.

The background is not one magenta: the model painted pink of every shade, a mint green behind
plants with pink flowers, soft shadows on it and sometimes a white frame. So the colour of each
picture's own background is read off its rim, and a pixel is background where it is that colour
under any shading (a shadow is the background, darker): by colour everywhere, since the
background shows between the leaves and stalks. What is left of it in the leaves' edges is taken
out of the colour (unmix, despill) and the plant's own colour pushed out past the outline (spread),
so neither the mips nor the alpha test's edge show pink.
A planet built where the library is absent has no atlas, and the gardens stay as they were.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

import library2d

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = library2d.raw() / 'plant'
LUA = ROOT / 'mod/lua/ge/extensions/e2r/plant_lib.lua'
CHOSEN = HERE / 'plant_cells.json'          # what build() packs: written by --lua, so a planet build repeats it
VERSION = '2'                               # change whenever a cut, a cell or its place changes
WIDE = 4096                                 # px an atlas is wide; as tall as its cells need: TALLS
TALLS = (2048, 4096)
GUTTER = 10                                 # px between two cells
REF = 110                                   # the alpha test's threshold, of 255
TONE = .84                                  # a photograph under an overcast sky is paler than the game's leaves in sun
PX_M = 215                                  # px a metre of a plant in its cell, between LEAST and MOST px
LEAST, MOST = 176, 512
TAKES = 4                                   # takes of a subject in a volume at most
VOLUMES = 5                                 # atlases of a family (library2d.py): a quarter of the world draws from one
GOOD = .3                                   # a take worse than this (judge) is left out where TAKES better ones are there
JUDGE = '1'                                 # change whenever cut() would say something else of a picture

# A subject: the library's region, m tall as it stands, how it is drawn (generator.lua VEG.PLANTS):
#   cross  two cards crossed at a right angle: a round plant seen from any side
#   row    clumps side by side along a row, one card each: a crop
#   wall   one card flat on a wall or a fence: a climber
#   flat   a patch seen from the side, leant back: a bed of low flowers
SUBJECTS = {
    'bush_round': ('any', 1.1, 'cross'), 'bush_wild': ('any', 1.3, 'cross'), 'cattail': ('any', 1.8, 'cross'),
    'creeper_red': ('any', 2.8, 'wall'), 'fern': ('any', .6, 'cross'), 'flowerbed': ('any', .45, 'cross'),
    'ivy': ('any', 2.8, 'wall'), 'juniper': ('any', 1.2, 'cross'), 'maize': ('any', 2.2, 'row'),
    'nettle': ('any', .9, 'cross'), 'reed': ('any', 2.2, 'cross'), 'rose_bush': ('any', 1.0, 'cross'),
    'tussock': ('any', .5, 'cross'), 'tussock_dry': ('any', .7, 'cross'), 'vine': ('any', 2.4, 'wall'),
    'weeds': ('any', .7, 'cross'),
    'cabbage': ('eeu', .35, 'row'), 'hollyhock': ('eeu', 1.7, 'cross'), 'lilac': ('eeu', 2.5, 'cross'),
    'potato': ('eeu', .5, 'row'), 'pumpkins': ('eeu', .45, 'row'), 'sunflower': ('eeu', 1.8, 'row'),
    'thuja': ('eeu', 2.5, 'cross'), 'tomato': ('eeu', 1.2, 'row'), 'wormwood': ('eeu', .8, 'cross'),
    'agave': ('med', 1.0, 'cross'), 'bougainvillea': ('med', 2.6, 'wall'), 'lavender': ('med', .6, 'cross'),
    'oleander': ('med', 2.2, 'cross'), 'prickly_pear': ('med', 1.6, 'cross'),
    'sagebrush': ('usa', .7, 'cross'), 'tumbleweed': ('usa', .6, 'cross'), 'yucca': ('usa', 1.5, 'cross'),
    'banana': ('swahili', 3.0, 'cross'), 'cassava': ('swahili', 2.0, 'row'), 'palm_small': ('swahili', 2.6, 'cross'),
    'hydrangea': ('ceu', 1.1, 'cross'), 'tulips': ('ceu', .4, 'row'),
    'gorse': ('brit', 1.4, 'cross'), 'heather': ('brit', .4, 'cross'),
}
# A family of regions shares an atlas; the subjects of `any` are in every one.
FAMILIES = {'eeu': ('eeu',), 'west': ('ceu', 'brit', 'nordic'), 'south': ('med', 'swahili', 'usa')}
# the family of a block of countries (generator.lua BLD.spec); a block not named takes `else`.
# North America is two: the humid East is planted like Europe's west, the dry West like the south
# (DRY: the climates of biome.lua in which a block of BY_CLIMATE takes the south's atlas)
BLOCKS = {'postsoviet': 'eeu', 'central': 'west', 'western': 'west', 'nordic': 'west', 'british': 'west', 'oceania': 'west',
          'mediterranean': 'south', 'latin': 'south', 'africa': 'south', 'middle-east': 'south', 'north-america': 'west'}
ELSE = 'west'
BY_CLIMATE = ('north-america', 'oceania', 'postsoviet', 'central', 'western')
DRY = ('desert', 'steppe_dry', 'mediterranean', 'savanna', 'rainforest')
# RULES: what grows in a place, a family, a climate: {subject: weight}. A place:
#   back      the rows of a private plot behind its house (crops; `back_few`: bushes among them)
#   front     by the fence or the porch of a private house
#   door      a bed either side of a block of flats' door
#   bed       a park's or a square's flower bed
#   allotment rows in landuse=allotments and a farmyard's plot
#   wall      on a house's blank wall or its fence
#   water     the bank of a pond, a lake, slow water
#   waste     a brownfield, a railway's verge, behind garages
#   dry       open dry ground
#   rough     rough upland
# The climates: `else`, and those of ZONES (generator.lua VEG.PLANTS.zoneOf reads biome.lua's group).
ZONES = {'desert': 'dry', 'steppe': 'dry', 'mediterranean': 'med', 'savanna': 'tropic', 'rainforest': 'tropic',
         'tundra': 'cold', 'ice': 'cold', 'boreal': 'cold'}
RULES = {
    'eeu': {
        'else': {
            'back': {'potato': 6, 'cabbage': 3, 'tomato': 3, 'maize': 3, 'sunflower': 2, 'pumpkins': 2},
            'front': {'hollyhock': 4, 'lilac': 3, 'thuja': 2, 'rose_bush': 2, 'flowerbed': 3, 'juniper': 1, 'bush_round': 1},
            'door': {'flowerbed': 4, 'rose_bush': 3, 'juniper': 2, 'lilac': 2, 'bush_round': 2, 'thuja': 1},
            'bed': {'flowerbed': 5, 'rose_bush': 3, 'juniper': 1},
            'allotment': {'potato': 5, 'cabbage': 3, 'tomato': 4, 'maize': 2, 'sunflower': 1, 'pumpkins': 2},
            'wall': {'vine': 4, 'ivy': 2, 'creeper_red': 2},
            'water': {'reed': 5, 'cattail': 4, 'tussock': 1},
            'waste': {'nettle': 4, 'wormwood': 4, 'weeds': 4, 'tussock_dry': 2, 'bush_wild': 1},
            'dry': {'wormwood': 4, 'tussock_dry': 4, 'weeds': 1},
            'rough': {'tussock': 3, 'tussock_dry': 2, 'fern': 2, 'juniper': 1},
        },
        'cold': {'back': {'potato': 8, 'cabbage': 4}, 'wall': {}, 'front': {'juniper': 3, 'thuja': 2, 'flowerbed': 2, 'bush_round': 2}},
        'dry': {'back': {'maize': 4, 'sunflower': 3, 'tomato': 3, 'pumpkins': 3, 'potato': 2}},
    },
    'west': {
        'else': {
            'back': {'maize': 1, 'rose_bush': 3, 'hydrangea': 3, 'bush_round': 2, 'flowerbed': 3, 'tulips': 2, 'fern': 1},
            'front': {'hydrangea': 4, 'rose_bush': 4, 'tulips': 2, 'flowerbed': 3, 'bush_round': 3, 'juniper': 2},
            'door': {'flowerbed': 3, 'bush_round': 3, 'rose_bush': 2, 'hydrangea': 2, 'juniper': 2, 'tulips': 1},
            'bed': {'tulips': 3, 'flowerbed': 4, 'rose_bush': 3, 'hydrangea': 1},
            'allotment': {'maize': 3, 'tulips': 1, 'flowerbed': 1, 'rose_bush': 1},
            'wall': {'ivy': 5, 'creeper_red': 3, 'vine': 1},
            'water': {'reed': 5, 'cattail': 4, 'tussock': 2},
            'waste': {'nettle': 5, 'weeds': 4, 'bush_wild': 2, 'fern': 1, 'tussock_dry': 1},
            'dry': {'tussock_dry': 4, 'weeds': 1, 'gorse': 2},
            'rough': {'heather': 6, 'gorse': 3, 'fern': 3, 'tussock': 2},
        },
        'cold': {'wall': {}, 'back': {'bush_round': 2, 'juniper': 2, 'fern': 1}, 'front': {'juniper': 3, 'bush_round': 2, 'flowerbed': 1}},
    },
    'south': {
        'else': {       # the Mediterranean's own, and what a block of the south has in a temperate place
            'back': {'maize': 3, 'vine': 0, 'lavender': 2, 'rose_bush': 2, 'oleander': 2, 'bush_round': 1},
            'front': {'oleander': 4, 'lavender': 3, 'agave': 2, 'rose_bush': 2, 'flowerbed': 2, 'prickly_pear': 1, 'juniper': 1},
            'door': {'oleander': 3, 'lavender': 3, 'flowerbed': 2, 'agave': 1, 'bush_round': 2, 'juniper': 1},
            'bed': {'lavender': 4, 'flowerbed': 3, 'rose_bush': 2, 'agave': 1},
            'allotment': {'maize': 4, 'lavender': 1, 'rose_bush': 1},
            'wall': {'bougainvillea': 5, 'vine': 3, 'ivy': 1},
            'water': {'reed': 5, 'cattail': 3},
            'waste': {'weeds': 4, 'tussock_dry': 4, 'bush_wild': 2, 'prickly_pear': 1, 'agave': 1},
            'dry': {'tussock_dry': 4, 'agave': 2, 'prickly_pear': 2, 'lavender': 1},
            'rough': {'tussock_dry': 3, 'lavender': 1, 'juniper': 2},
        },
        'dry': {
            'back': {'agave': 2, 'yucca': 2, 'prickly_pear': 2, 'maize': 1},
            'front': {'yucca': 4, 'agave': 3, 'prickly_pear': 3, 'oleander': 2, 'sagebrush': 1},
            'door': {'yucca': 3, 'agave': 3, 'oleander': 2, 'juniper': 1},
            'bed': {'agave': 3, 'yucca': 3, 'lavender': 2},
            'allotment': {'maize': 3},
            'wall': {'bougainvillea': 3, 'vine': 1},
            'waste': {'tumbleweed': 4, 'sagebrush': 4, 'tussock_dry': 3, 'weeds': 1},
            'dry': {'sagebrush': 7, 'tumbleweed': 2, 'yucca': 2, 'tussock_dry': 3, 'prickly_pear': 1, 'agave': 1},
            'rough': {'sagebrush': 5, 'yucca': 1, 'tussock_dry': 2},
        },
        'tropic': {
            'back': {'banana': 4, 'cassava': 5, 'maize': 3},
            'front': {'palm_small': 3, 'banana': 3, 'bougainvillea': 0, 'oleander': 2, 'flowerbed': 1, 'agave': 1},
            'door': {'palm_small': 3, 'oleander': 2, 'bush_round': 2, 'agave': 1},
            'bed': {'flowerbed': 3, 'agave': 2, 'palm_small': 1},
            'allotment': {'cassava': 5, 'banana': 3, 'maize': 3},
            'wall': {'bougainvillea': 6, 'vine': 1},
            'waste': {'weeds': 4, 'bush_wild': 3, 'banana': 1, 'tussock_dry': 2},
            'dry': {'tussock_dry': 4, 'agave': 1, 'bush_wild': 1},
            'rough': {'tussock_dry': 3, 'bush_wild': 2, 'fern': 2},
        },
        'cold': {'wall': {}, 'back': {'bush_round': 1}, 'front': {'juniper': 2, 'bush_round': 2}},
    },
}
REJECT = set()          # file stems a look at the sheet threw out


def ready():
    return SOURCE.is_dir() and CHOSEN.exists()


def family_subjects(family):
    """The subjects of a family's atlas: its regions' own and those of `any`, in SUBJECTS' order."""
    regions = FAMILIES[family]
    return [s for s, (region, _, _) in SUBJECTS.items() if region == 'any' or region in regions]


def _frame(rgb):
    """The picture without a white frame or white bars round it: (x0, y0, x1, y1)."""
    white = (rgb.min(2) > 232) & (rgb.max(2) - rgb.min(2) < 16)
    h, w = white.shape
    x0, y0, x1, y1 = 0, 0, w, h
    while y0 < h // 3 and white[y0, x0:x1].mean() > .9:
        y0 += 1
    while y1 > 2 * h // 3 and white[y1 - 1, x0:x1].mean() > .9:
        y1 -= 1
    while x0 < w // 3 and white[y0:y1, x0].mean() > .9:
        x0 += 1
    while x1 > 2 * w // 3 and white[y0:y1, x1 - 1].mean() > .9:
        x1 -= 1
    if (x0, y0, x1, y1) != (0, 0, w, h):                           # the frame's soft inner edge
        x0, y0, x1, y1 = x0 + 6 * (x0 > 0), y0 + 6 * (y0 > 0), x1 - 6 * (x1 < w), y1 - 6 * (y1 < h)
    return x0, y0, x1, y1


def _away(rgb, back):
    """How far each pixel is from the background's colour under any shading, in the colour's own
    units: the part of it that no darker or lighter background explains, and what a shade too deep
    for a shadow adds."""
    k = (rgb * back).sum(2) / np.maximum((back * back).sum(2), 1.)
    rest = np.sqrt(((rgb - k[..., None] * back) ** 2).sum(2))
    return rest + 255 * (np.maximum(0, .5 - k) + np.maximum(0, k - 1.18)), k


def cut(path):
    """(RGBA trimmed to the plant, facts) of a plant photographed on a flat colour, or (None, facts).
    facts: what judge() reads (how much of the rim the plant touches, its shadow, its lean)."""
    import cv2
    whole = np.asarray(Image.open(path).convert('RGB')).astype(np.float32)
    x0, y0, x1, y1 = _frame(whole)
    rgb = whole[y0:y1, x0:x1]
    H, W = rgb.shape[:2]
    rim = np.concatenate([rgb[:10].reshape(-1, 3), rgb[-10:].reshape(-1, 3), rgb[:, :10].reshape(-1, 3), rgb[:, -10:].reshape(-1, 3)])
    back = np.median(rim, axis=0)
    flat = np.broadcast_to(back, rgb.shape).astype(np.float32)
    away, _ = _away(rgb, flat)
    # the background's colour drifts over the picture (a vignette is a shade, a paler corner is not):
    # its own colour near each pixel, from what is surely background
    sure = (away < 16).astype(np.float32)
    if sure.mean() < .08:
        return None, {'why': 'no flat background'}
    weight = cv2.GaussianBlur(sure, (0, 0), 40)
    local = cv2.GaussianBlur(rgb * sure[..., None], (0, 0), 40) / np.maximum(weight, 1e-3)[..., None]
    local = np.where(weight[..., None] > .02, local, flat)
    away, k = _away(rgb, local)
    alpha = np.clip((away - 15) / 22, 0, 1)
    alpha = alpha * alpha * (3 - 2 * alpha)
    # a soft shadow that the shading did not explain lies low and wide under the plant: nothing
    # of the plant is there, so thin wisps that are no part of a solid piece go
    solid = (alpha > .5).astype(np.uint8)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if count < 2:
        return None, {'why': 'nothing but background'}
    areas = stats[1:, cv2.CC_STAT_AREA]
    main = 1 + int(np.argmax(areas))
    bx, by, bw, bh = (int(stats[main, c]) for c in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
    keep = np.zeros(count, bool)
    for c in range(1, count):                                      # the plant's own loose leaves and stalks
        cx, cy, cw, ch = (int(stats[c, k_]) for k_ in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
        near = cx + cw > bx - .06 * W and cx < bx + bw + .06 * W and cy + ch > by - .06 * H and cy < by + bh + .03 * H
        keep[c] = c == main or (near and stats[c, cv2.CC_STAT_AREA] >= 30)
    body = cv2.dilate(keep[labels].astype(np.uint8), np.ones((7, 7), np.uint8))
    alpha = alpha * body
    ys, xs = np.where(alpha > .5)
    if len(ys) < 400:
        return None, {'why': 'too little left'}
    top, bottom, left, right = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    # the foot line: the lowest row the plant itself fills (a shadow's rim under it is thin there)
    cols = (alpha[:, left:right] > .5).sum(1)
    foot = bottom
    while foot > top + 8 and cols[foot - 1] < .04 * (right - left):
        foot -= 1
    shadow = float(((k < .93) & (away < 15))[max(0, foot - int(.12 * H)):min(H, foot + int(.06 * H)), left:right].mean())
    alpha[foot:] = 0
    bottom = foot
    # the background out of the colour: what a pixel half the plant's holds of it, then what is
    # left of its hue in the edges
    a3 = alpha[..., None]
    own = np.where(a3 > .12, (rgb - (1 - a3) * local) / np.maximum(a3, .12), rgb)
    tint = local - local.mean(2, keepdims=True)
    tint /= np.maximum(np.sqrt((tint * tint).sum(2, keepdims=True)), 1e-3)
    spill = np.maximum(0, ((own - own.mean(2, keepdims=True)) * tint).sum(2, keepdims=True))
    edge = cv2.GaussianBlur((alpha < .97).astype(np.float32), (0, 0), 2.5)[..., None]
    # (a leaf's edge on pink only: a red petal inside the plant keeps its colour, and the mint
    # behind a plant with pink flowers is a leaf's own hue: taking it out greyed the leaves)
    if back[0] > back[1] + 40 and back[2] > back[1] + 25:
        own = own - spill * tint * np.clip(edge * 2.2, 0, 1)
    rgba = np.dstack([np.clip(own, 0, 255), alpha * 255]).astype(np.uint8)[top:bottom, left:right]
    part = alpha[top:bottom, left:right]
    h, w = part.shape
    mass = part.sum(0)
    lean = float((mass * np.arange(w)).sum() / max(1., mass.sum()) / w - .5)
    base = part[int(.85 * h):].sum(0)
    stand = float((base * np.arange(w)).sum() / max(1., base.sum()) / w - .5)
    facts = {'touch': [int(left <= 1), int(top <= 1), int(right >= W - 1), int(bottom >= H - 1)],
             'shadow': round(shadow, 4), 'lean': round(lean, 4), 'stand': round(stand, 4), 'fill': round(float(part.mean()), 4),
             'aspect': round(w / h, 4), 'share': round(w * h / (W * H), 4)}
    return Image.fromarray(rgba, 'RGBA'), facts


def judge(facts, aspect):
    """How good a take is, 0..1: whole in its picture, upright, of its subject's usual shape,
    without a shadow under it. aspect: the subject's median width over height."""
    if not facts or 'why' in facts:
        return 0.
    left, top, right, bottom = facts['touch']
    score = 1.
    score *= .15 if left or right else 1.
    score *= .35 if top else 1.
    score *= .8 if bottom else 1.                                  # a stem cut by the picture's foot still stands
    score *= max(.2, 1 - abs(np.log(facts['aspect'] / aspect)) * 1.4)
    score *= max(.3, 1 - 2.5 * abs(facts['lean'])) * max(.4, 1 - 1.2 * abs(facts['stand']))
    score *= max(.3, 1 - 3 * facts['shadow'])
    score *= .5 if facts['share'] < .12 else 1.
    return float(score)


def cell_tall(subject):
    """px a subject's cell is tall: PX_M px a metre, a multiple of 16 between LEAST and MOST."""
    return int(min(MOST, max(LEAST, round(SUBJECTS[subject][1] * PX_M / 16) * 16)))


def _facts(path, subject):
    return cut(path)[1]


def choose(emit=None):
    """{subject: [(file, facts, score)]}: the good takes of every subject, the best first."""
    out = {}
    jobs = [(str(p), subject) for subject in SUBJECTS for p in sorted(SOURCE.glob(f'plant-{subject}-*.png')) if p.stem not in REJECT]
    said = library2d.judged('plant', JUDGE, _facts, jobs)
    for subject in SUBJECTS:
        takes = [(Path(path).name, facts) for (path, s), facts in zip(jobs, said) if s == subject and 'why' not in facts]
        if not takes:
            continue
        aspect = float(np.median([f['aspect'] for _, f in takes]))
        scored = sorted(((name, f, judge(f, aspect)) for name, f in takes), key=lambda t: (-t[2], t[0]))
        out[subject] = [t for k, t in enumerate(scored) if k < TAKES or t[2] >= GOOD]
        if emit:
            emit(f'{subject}: {len(takes)} takes cut, kept ' + ', '.join(f'{n[6 + len(subject) + 1:-4]} {s:.2f}' for n, _, s in out[subject]))
    return out


def volumes(family, chosen, emit=None):
    """{atlas: record} of a family: its takes dealt over the volumes, as many of each as fit."""
    out = {}
    subs = [s for s in family_subjects(family) if s in chosen]
    for volume in range(VOLUMES):
        own = {s: library2d.spread(chosen[s], VOLUMES)[volume] for s in subs}
        for most in range(TAKES, 0, -1):
            try:
                cells, tall = pack(family, {s: v[:most] for s, v in own.items()})
                break
            except ValueError:
                if most == 1:
                    raise
        name = library2d.kind(family, volume + 1)
        out[name] = {'family': family, 'tall': tall, 'cells': cells}
        if emit:
            emit(f'{name}: {len(cells)} plants, {sum(len(v) for v in cells.values())} cells, {WIDE} x {tall}')
    return out


def pack(family, chosen):
    """({subject: [cell]}, tall) of a family: shelves of cells of one height, the tallest first.
    A cell: file, at (x, y of its top left), w, h."""
    cells = []
    for subject in family_subjects(family):
        h = cell_tall(subject)
        for name, facts, _ in chosen.get(subject, ()):
            w = max(24, int(round(h * facts['aspect'])))
            if w > 1024:                                           # a very wide patch: lower, not narrower
                h2 = int(h * 1024 / w)
                cells.append((subject, name, 1024, h2))
            else:
                cells.append((subject, name, w, h))
    order = sorted(range(len(cells)), key=lambda i: (-cells[i][3], i))
    out, x, y, shelf = {}, GUTTER // 2, GUTTER // 2, 0
    for i in order:
        subject, name, w, h = cells[i]
        if x + w + GUTTER // 2 > WIDE:
            x, y, shelf = GUTTER // 2, y + shelf + GUTTER, 0
        shelf = max(shelf, h)
        out.setdefault(subject, []).append({'file': name, 'at': [x, y + shelf - h], 'w': w, 'h': h})
        x += w + GUTTER
    need = y + shelf + GUTTER // 2
    tall = next((t for t in TALLS if t >= need), None)
    if tall is None:
        raise ValueError(f'{family}: the cells need {need} px, more than {TALLS[-1]}')
    # (in SUBJECTS' order, each subject's cells best first: the file reads the same every time)
    order = {s: {c[0]: k for k, c in enumerate(chosen[s])} for s in out}
    return {s: sorted(out[s], key=lambda c: order[s][c['file']]) for s in family_subjects(family) if s in out}, tall


def spread(rgba):
    """The colours pushed out past the outline, so the mips and the alpha test's edge take the
    plant's own colour and not the background's (shop_art.spread; here the edge's own half-clear
    pixels give way to the solid ones behind them)."""
    import cv2
    a = np.asarray(rgba).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3:] / 255
    firm = np.clip((alpha - .45) / .4, 0, 1)
    out = rgb * firm
    weight = firm.copy()
    for sigma in (1.5, 4, 12, 36, 90):
        blur = cv2.GaussianBlur(rgb * firm, (0, 0), sigma)
        w = cv2.GaussianBlur(firm, (0, 0), sigma)
        w = w[..., None] if w.ndim == 2 else w
        fill = blur / np.maximum(w, 1e-4)
        take = (weight < .999) & (w > .01)
        out = np.where(take, out + fill * (1 - weight), out)
        weight = np.where(take, 1., weight)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGB')


def atlas(cells, tall):
    """(colour, outlines) of a family from its cells (plant_cells.json)."""
    colour = Image.new('RGBA', (WIDE, tall), (0, 0, 0, 0))
    for subject, variants in cells.items():
        for v in variants:
            plant, _ = cut(SOURCE / v['file'])
            colour.paste(plant.resize((v['w'], v['h']), Image.LANCZOS), tuple(v['at']))
    alpha = colour.getchannel('A')
    rgb = np.asarray(spread(colour)).astype(np.float32) * TONE
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB'), alpha


def chosen_cells():
    return json.loads(CHOSEN.read_text(encoding='utf8')) if CHOSEN.exists() else {}


def families():
    """The atlases (plant_cells.json: every volume of every family), for the materials."""
    return list(chosen_cells())


def kind(family):
    return f'plant_lib_{family}'


def build(r):
    """The atlases of every family of plant_cells.json, flipped like the facades so v grows upward.
    Without the library there is no file."""
    if not ready():
        return False
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(write, r, family, record) for family, record in chosen_cells().items()]:
            future.result()
    (r / 'plant_lib.version').write_text(VERSION)
    return True


def write(r, family, record):
    """The maps of one atlas."""
    colour, alpha = atlas(record['cells'], record['tall'])
    flip = Image.FLIP_TOP_BOTTOM
    colour.transpose(flip).save(r / f'{kind(family)}.color.png', compress_level=1)
    alpha.resize((WIDE // 2, record['tall'] // 2), Image.LANCZOS).convert('RGB').transpose(flip).save(r / f'{kind(family)}_o.data.png')


def _weights(table):
    return '{' + ', '.join(f"{{'{s}', {w}}}" for s, w in table.items() if w > 0) + '}'


def lua_text(chosen=None):
    import fast_style
    chosen = chosen if chosen is not None else chosen_cells()
    lines = ['-- Generated by earthng/plant_art.py --lua from the picture library; do not edit.',
             '-- Garden and wayside plants as cut-out cards (generator.lua VEG.PLANTS). A family of regions has',
             '-- one atlas. A plant: m tall, how it is drawn (cross: two crossed cards; row: clumps along a row;',
             "-- wall: a card on a wall) and its takes {u0, v0, u1, v1, width over height} (v grows upward, the",
             "-- plant's foot at v0). rules[family][climate][place] = {{plant, weight}, ...}: what grows where.",
             'return {',
             f'  version = {VERSION},',
             '  -- the family of a block of countries; the blocks of byClimate take the south where it is dry or hot',
             '  blocks = {' + ', '.join(f"['{b}'] = '{f}'" for b, f in BLOCKS.items()) + '},',
             f"  other = '{ELSE}',",
             '  byClimate = {' + ', '.join(f"['{b}'] = true" for b in BY_CLIMATE) + '},',
             '  dry = {' + ', '.join(f'{g} = true' for g in DRY) + '},',
             "  -- the climate of a rule by biome.lua's group; a group not named takes `else`",
             '  zones = {' + ', '.join(f"{g} = '{z}'" for g, z in ZONES.items()) + '},',
             '  families = {']
    for family, record in chosen.items():
        tall = record['tall']
        lines.append(f"    {family} = {{kind = '{kind(family)}', art = '{fast_style.ART}/real/{kind(family)}.color.dds', plants = {{")
        for subject, variants in record['cells'].items():
            _, metres, form = SUBJECTS[subject]
            takes = ', '.join('{{{:.5f}, {:.5f}, {:.5f}, {:.5f}, {:.4f}}}'.format(
                v['at'][0] / WIDE, 1 - (v['at'][1] + v['h']) / tall, (v['at'][0] + v['w']) / WIDE, 1 - v['at'][1] / tall,
                v['w'] / v['h']) for v in variants)
            lines.append(f"      {subject} = {{tall = {metres:g}, form = '{form}', {takes}}},")
        lines.append('    }},')
    lines += ['  },', "  -- the volumes of a family's atlas (volumes.lua): the same plants in other takes",
              '  volumes = {' + ', '.join(f'{f} = {{' + ', '.join(f"'{a}'" for a, r in chosen.items() if r.get('family', a) == f) + '}'
                                          for f in FAMILIES if f in chosen) + '},', '  rules = {']
    for family, zones in RULES.items():
        if family not in chosen:
            continue
        lines.append(f'    {family} = {{')
        for zone, places in zones.items():
            name = f"['{zone}']" if zone == 'else' else zone
            lines.append(f'      {name} = {{')
            for place, table in places.items():
                lines.append(f'        {place} = {_weights(table)},')
            lines.append('      },')
        lines.append('    },')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def checker(size, a=(150, 150, 150), b=(96, 96, 96), step=32):
    ys, xs = np.mgrid[0:size[1], 0:size[0]]
    on = ((xs // step + ys // step) % 2 == 0)[..., None]
    return Image.fromarray(np.where(on, a, b).astype(np.uint8), 'RGB')


def sheet(out):
    """A picture a family of its atlas as the game cuts it (the alpha test at REF) on a checker,
    every cell named: no pink may show at an edge."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(sheet_of, family, record, out) for family, record in chosen_cells().items()]:
            future.result()


def sheet_of(family, record, out):
    from PIL import ImageDraw
    if True:
        colour, alpha = atlas(record['cells'], record['tall'])
        im = checker(colour.size)
        # (the outlines are stored at half the size: cut as the game does)
        small = alpha.resize((alpha.width // 2, alpha.height // 2), Image.LANCZOS).resize(alpha.size, Image.BILINEAR)
        im.paste(colour, (0, 0), small.point(lambda v: 255 if v >= REF else 0))
        d = ImageDraw.Draw(im)
        for subject, variants in record['cells'].items():
            for v in variants:
                d.text((v['at'][0] + 4, v['at'][1] + 2), f"{subject} {v['file'][6 + len(subject) + 1:-4]}", fill=(255, 255, 0))
        im.resize((im.width // 2, im.height // 2), Image.LANCZOS).save(out / f'plants-{family}.jpg', quality=90)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='choose the takes anew, rewrite plant_cells.json and plant_lib.lua')
    ap.add_argument('--sheet', help='write a picture a family of the chosen cells to this folder')
    a = ap.parse_args()
    if not SOURCE.is_dir():
        raise SystemExit(f'no picture library at {SOURCE}')
    if a.lua:
        chosen = choose(print)
        record = {}
        for family in FAMILIES:
            record.update(volumes(family, chosen, print))
        CHOSEN.write_text(library2d.dump(record), encoding='utf8', newline='\n')
        LUA.write_text(lua_text(record), encoding='utf8', newline='\n')
        print(CHOSEN, LUA)
    if a.sheet:
        sheet(a.sheet)


if __name__ == '__main__':
    main()
