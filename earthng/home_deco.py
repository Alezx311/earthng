"""Cut-out decorations of a house: what homes.lua hangs on a wall, stands by a door or puts on a roof.

A house from parts (homes.lua) is still a clean model: nobody lives in it. What says somebody does
is small and has a ragged outline no few quads can draw: a vine up the wall, pots by the door, the
washing on its line, a wrought-iron grille, an aerial on the ridge, a bicycle, the bins, firewood.
Each is one picture here, cut out of its sheet with its own outline, and one quad in the tile
(kind home_deco: alpha-tested, seen from both sides).

    python earthng/home_deco.py --generate [--only dv dp]   # paid: the sheets that are missing
    python earthng/home_deco.py --look out/homes/deco.png   # the atlas over a checker, with names
    python earthng/home_deco.py --lua                       # rewrite home_deco.lua from what is there

The sheets are paid (Nano Banana 2, eight objects on cyan: magenta is a bougainvillea's own
colour), so made once and kept out of Git in data/textures/house (sheet_<name>.png, every call in
fal_manifest.jsonl). What takes them: fast_art (home_deco.color and its opacity), fast_style (kind
home_deco) and homes.lua through the generated home_deco.lua. A checkout without the sheets builds
the planet without the atlas, and homes.lua draws its houses without these.
"""
import argparse
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / 'data' / 'textures' / 'house'
LUA = ROOT / 'mod/lua/ge/extensions/e2r/home_deco.lua'
VERSION = '1'           # change whenever a sheet's picture or a cell's cut changes
MAPS = ('home_deco.color.dds', 'home_deco_o.data.dds')

STYLE = (' Each one isolated on a plain flat solid pure cyan #00FFFF background, with wide clear cyan gaps between '
         'them: nothing touches or overlaps its neighbour. Orthographic perfectly frontal view, no perspective, flat '
         'even overcast light, photorealistic, a little weathered. Only the objects themselves: no wall behind '
         'them, no ground, no floor, no cast shadows on the background, no text, no letters, no numbers, no labels. '
         'Nothing in the picture is cyan or turquoise except the background.')
_GRID = 'Sprite sheet: a strict grid of {c} columns and {r} rows showing {n} different {what}'
# name: (columns a row, rows, prompt, cells in reading order as (cell, width m, height m)). A
# cell keeps its picture's own shape: of the two sizes the larger is kept and the other follows.
SHEETS = {
    'dv': (4, 2, _GRID.format(c=4, r=2, n=8, what='climbing plants as they grow flat against a house wall, each a large '
           'irregular ragged patch of foliage seen from the front, with nothing behind it.') + ' Row 1: dense dark green '
           'ivy; a grapevine with broad leaves and a few bunches of dark grapes; a bougainvillea in full magenta-pink '
           'bloom; a wide hanging band of wisteria with drooping lilac flower clusters. Row 2: a climbing rose with '
           'many red roses; Virginia creeper in deep autumn red; star jasmine, dark leaves covered in small white '
           'flowers; an orange-flowered trumpet vine. Each patch is taller than a door and has an uneven outline with '
           'loose shoots at its edges.',
           [('vine_ivy', 2.6, 2.8), ('vine_grape', 3.0, 2.4), ('vine_bougain', 2.6, 2.6), ('vine_wisteria', 3.0, 1.5),
            ('vine_rose', 2.0, 2.6), ('vine_red', 2.6, 2.8), ('vine_jasmine', 2.2, 2.6), ('vine_trumpet', 2.4, 2.6)]),
    'dp': (4, 2, _GRID.format(c=4, r=2, n=8, what='groups of potted plants as they stand by the front door of a family '
           'house, each group seen from the front.') + ' Row 1: a row of five terracotta pots of red geraniums; a '
           'cluster of pots of different sizes with green leafy plants and a fern; three pots of agave, aloe and a '
           'tall cactus; one large glazed pot with a small areca palm. Row 2: a low wooden stand with a pine bonsai, '
           'an azalea and small Japanese ceramic pots; old painted olive oil tins used as planters with basil and '
           'marigolds; a hanging basket overflowing with trailing purple and white petunias, on its chains; a wooden '
           'half-barrel planter with a blue hydrangea bush.',
           [('pots_geranium', 1.5, .7), ('pots_mixed', 1.3, .8), ('pots_cactus', 1.0, .9), ('pots_palm', 1.0, 1.7),
            ('pots_bonsai', 1.1, .9), ('pots_tins', 1.0, .7), ('pots_hanging', .6, .55), ('pots_tub', 1.1, 1.2)]),
    'dl': (2, 4, _GRID.format(c=2, r=4, n=8, what='lines of washing hung out to dry, each seen from the front as one '
           'long horizontal object.') + ' Row 1: a clothes line with shirts, towels and trousers of mixed colours on '
           'pegs; a clothes line with white bed sheets and white towels. Row 2: a clothes line of small bright '
           'children\'s clothes and socks; a line with long bright saris and scarves in red, orange, yellow and '
           'purple hanging in long strips. Row 3: a horizontal metal rail with two futon mattresses and a blanket '
           'folded over it, Japanese; a folding wire drying rack standing on its legs, covered in clothes. Row 4: a '
           'clothes line with blue jeans, dark work clothes and checked shirts; two horizontal laundry poles with '
           'shirts on plastic hangers and a ring of clothes pegs with socks, Japanese. Every line is a thin rope '
           'with the washing hanging below it.',
           [('laundry_mix', 3.2, 1.3), ('laundry_white', 3.2, 1.3), ('laundry_kids', 2.8, 1.0), ('laundry_sari', 3.4, 1.5),
            ('laundry_futon', 2.4, 1.0), ('laundry_rack', 1.4, 1.1), ('laundry_work', 3.0, 1.3), ('laundry_pole', 2.6, 1.4)]),
    'di': (4, 2, _GRID.format(c=4, r=2, n=8, what='pieces of ironwork and railing of family houses, each seen exactly '
           'from the front with the cyan background showing through every gap between its bars.') + ' Row 1: a black '
           'wrought-iron Spanish window grille of vertical bars with scrolls; a white painted burglar-bar window '
           'grille with a diamond pattern; an ornamental window grille of a house in India painted light green, a '
           'geometric flower pattern; a square panel of white diagonal wooden garden trellis. Row 2, four wide low '
           'balcony railings about twice as wide as tall: black wrought iron with scrolls and a handrail; a white '
           'concrete balustrade of turned balusters under a rail; an Alpine chalet balcony front of brown carved '
           'wooden boards with heart cut-outs; a plain modern railing of white steel tubes.',
           [('grille_reja', 1.2, 1.3), ('grille_bars', 1.2, 1.2), ('grille_ornate', 1.2, 1.3), ('rail_lattice', 1.6, 1.6),
            ('rail_iron', 2.0, 1.0), ('rail_baluster', 2.0, .95), ('rail_wood', 2.0, 1.0), ('rail_steel', 2.0, 1.0),
            # (the model drew its row of railings twice)
            ('rail_iron2', 2.0, 1.0), ('rail_baluster2', 2.0, .95), ('rail_wood2', 2.0, 1.0), ('rail_steel2', 2.0, 1.0)]),
    'dr': (4, 2, _GRID.format(c=4, r=2, n=8, what='things seen on the roofs and by the doors of family houses.')
           + ' Row 1, four tall narrow objects: a rooftop Yagi television aerial with many short crossbars on a '
           'thin steel mast; an old rooftop television aerial of another kind, a wide fishbone array with a round '
           'loop, on a mast; a black wrought-iron weather vane with a rooster and the four arrows; an old wooden '
           'ladder standing upright. Row 2: a round red Chinese paper lantern with a gold tassel; a plain green '
           'door wreath of leaves with a red ribbon; a neat stack of split firewood logs seen from '
           'their cut ends, under a small sheet of corrugated tin; a doghouse of weathered wooden boards with a '
           'pitched roof.',
           [('antenna_yagi', 1.2, 2.4), ('antenna_fish', 1.3, 2.2), ('vane', .8, 1.3), ('ladder', .6, 2.6),
            ('lantern', .35, .55), ('wreath', .5, .5), ('firewood', 1.8, 1.2), ('kennel', 1.0, .95)]),
    'dy': (4, 2, _GRID.format(c=4, r=2, n=8, what='things that stand against the wall of a family house, each seen '
           'from the side or the front.') + ' Row 1: an old black city bicycle with a basket, side view; a small '
           'red motor scooter, side view; two wheelie bins side by side, one dark green and one black; an old '
           'wooden garden bench painted green. Row 2: two steel gas cylinders, one red and one orange; a dark navy '
           'blue plastic water barrel with a lid; two white plastic garden chairs and a small white plastic table; '
           'garden tools leaning together, a spade, a rake and a broom, with a green watering can at their foot.',
           [('bike', 1.75, 1.05), ('scooter', 1.75, 1.1), ('bins', 1.3, 1.1), ('bench', 1.5, .9),
            ('cylinders', .6, .8), ('barrel', .65, .95), ('chairs', 1.0, .9), ('tools', 1.0, 1.6)]),
    'dg': (3, 2, _GRID.format(c=3, r=2, n=6, what='things seen in the yards of family houses around the world.')
           + ' Row 1: an Australian rotary clothes hoist, a steel pole with a square web of lines and some washing '
           'on it; a large old satellite dish of grey wire mesh on a steel pole, tilted up; three wooden beehives '
           'on low stands painted blue, yellow and green. Row 2: strings of golden-yellow corn cobs hung up to dry '
           'in a bunch; a long hanging string of dried red chili peppers; four yellow plastic jerrycans standing '
           'together.',
           [('hoist', 3.0, 2.0), ('dish_mesh', 2.0, 2.4), ('beehives', 2.2, .9),
            ('hang_corn', .8, .6), ('hang_chili', .3, .9), ('jerrycans', .9, .5)]),
    'da': (4, 2, _GRID.format(c=4, r=2, n=8, what='window boxes and wooden ornament of family houses, each seen '
           'exactly from the front.') + ' Row 1, four long window flower boxes: a wooden window box overflowing '
           'with red trailing geraniums; a window box of purple and white petunias; a terracotta window box of '
           'yellow and orange marigolds and nasturtiums; a window box of green herbs and trailing ivy. Row 2: a '
           'bamboo roller blind half let down, seen from outside; a long horizontal strip of carved wooden '
           'fretwork eaves trim of a village house in Ukraine, painted blue and white, a row of pointed scallops '
           'with holes; a long horizontal strip of white Victorian gingerbread porch trim, wooden brackets and '
           'spindles; a long horizontal strip of black cast-iron lace verandah frieze of an Australian terrace '
           'house. The cyan background shows through every hole of the three strips.',
           # (the strips came six, two to a column beside the blind: a column's from the top)
           [('box_geranium', 1.2, .5), ('box_petunia', 1.2, .5), ('box_mixed', 1.2, .5), ('box_herbs', 1.2, .45),
            ('blind_bamboo', 1.0, 1.1), ('lace_blue', 1.8, .3), ('lace_white', 1.8, .35), ('lace_blue2', 1.8, .3),
            ('lace_iron', 1.8, .45), ('lace_pale', 1.8, .3), ('lace_iron2', 1.8, .45)]),
}
# sheet -> its rows (from 0) where two low wide things stand one over the other in a column
STACKED = {'da': (1,)}
# drawn here, four in one slot: an awning's canvas in stripes down its slope
AWNINGS = {'awning_green': ((44, 104, 72), (234, 230, 216)), 'awning_red': ((168, 48, 44), (236, 232, 220)),
           'awning_blue': ((40, 70, 124), (232, 232, 226)), 'awning_ochre': ((206, 150, 60), (238, 228, 200))}
ATLAS, COLS, ROWS, GUTTER = 4096, 9, 8, 8
SLOT_W, SLOT_H = ATLAS // COLS, ATLAS // ROWS
REF = 112               # the opacity an edge is cut at (fast_style EXTRA, fast_art MIP_REFS)


def sheet_path(name):
    return SRC / f'sheet_{name}.png'


def ready():
    return all(sheet_path(n).exists() for n in SHEETS)


def built(real):
    return all((real / name).is_file() for name in MAPS)


def cell_names():
    return [cell for spec in SHEETS.values() for cell, _, _ in spec[3]] + list(AWNINGS)


def generate(only=None, workers=4):
    """Paid fal calls for the sheets that are missing. Returns the lines of what was made."""
    cli = shutil.which('um')
    if not cli:
        raise SystemExit('um (universal-modder) is required for generation')
    SRC.mkdir(parents=True, exist_ok=True)
    jobs = [(n, spec[2] + STYLE) for n, spec in SHEETS.items() if not sheet_path(n).exists() and (not only or n in only)]

    def one(job):
        name, prompt = job
        tmp = SRC / 'tmp' / name
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            argv = [cli, 'fal', 'image', prompt, '--model', 'fal-ai/nano-banana-2', '--res', '2K', '--aspect', '16:9',
                    '--out', str(tmp), '--name', name]
            done = subprocess.run(argv, capture_output=True, text=True, encoding='utf8', errors='replace')
            if done.returncode:
                return f'{name}: FAILED {done.stdout[-300:]} {done.stderr[-300:]}'
            shutil.move(tmp / f'{name}.png', sheet_path(name))
            log = tmp / 'fal_manifest.jsonl'
            if log.exists():
                with (SRC / 'fal_manifest.jsonl').open('a', encoding='utf8') as book:
                    book.write(log.read_text(encoding='utf8'))
                log.unlink()
            return f'{name}: ok'
        except Exception as error:      # one failed sheet must not lose the others
            return f'{name}: FAILED {error}'

    lines = []
    with ThreadPoolExecutor(workers) as pool:
        for line in pool.map(one, jobs):
            print(line, flush=True)
            lines.append(line)
    return lines


def _grow(mask, n):
    if n <= 0:
        return mask
    return np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * n + 1))) > 127


def background(im):
    """Where a sheet is its cyan, and what the cyan has bled into at an object's edge."""
    r, g, b = im[..., 0].astype(np.int32), im[..., 1].astype(np.int32), im[..., 2].astype(np.int32)
    bg = (g > 140) & (b > 140) & (r < 130) & ((g + b) // 2 - r > 80) & (abs(g - b) < 70)
    fringe = _grow(bg, 2) & ((g + b) // 2 - r > 45) & (g > 110) & (b > 110) & (abs(g - b) < 60)
    return bg | fringe


def _runs(mask, least):
    """[start, end) runs of True at least `least` long."""
    out, start = [], None
    for k, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = k
        elif not v and start is not None:
            if k - start >= least:
                out.append((start, k))
            start = None
    return out


def cut(name):
    """The objects of one sheet as [(cell, RGB array, alpha 0/1, width m, height m)]: its rows from
    the top, a row's columns from the left, and what stands one over the other in a column from
    the top (the model stacks low wide things two to a cell)."""
    cols, _, _, cells = SHEETS[name]
    im = np.asarray(Image.open(sheet_path(name)).convert('RGB'))
    bg = background(im)
    boxes = []
    for band, (y0, y1) in enumerate(_runs((~bg).mean(axis=1) > .012, 24)):
        # a row's columns: what is drawn there, parted at its widest gaps (the washing on a
        # line is many pieces with the rope between them)
        spans = _runs((~bg[y0:y1]).mean(axis=0) > .012, 3)
        gaps = sorted(range(1, len(spans)), key=lambda k: spans[k - 1][1] - spans[k][0])[:cols - 1]
        starts = [0] + sorted(gaps) + [len(spans)]
        for a, b in zip(starts, starts[1:]):
            x0, x1 = spans[a][0], spans[b - 1][1]
            stack = _runs((~bg[y0:y1, x0:x1]).mean(axis=1) > .012, 40) if band in STACKED.get(name, ()) else [(0, y1 - y0)]
            for s0, s1 in stack:
                part = ~bg[y0 + s0:y0 + s1, x0:x1]
                xs, ys = np.where(part.mean(axis=0) > .012)[0], np.where(part.mean(axis=1) > .006)[0]
                boxes.append((y0 + s0 + ys[0], y0 + s0 + ys[-1] + 1, x0 + xs[0], x0 + xs[-1] + 1))
    if len(boxes) != len(cells):
        raise ValueError(f'{name}: {len(boxes)} objects, expected {len(cells)}')
    out = []
    for (cell, wm, hm), (y0, y1, x0, x1) in zip(cells, boxes):
        rgb, alpha = im[y0:y1, x0:x1], ~bg[y0:y1, x0:x1]
        aspect = (x1 - x0) / (y1 - y0)
        if wm >= hm:
            hm = round(wm / aspect, 2)
        else:
            wm = round(hm * aspect, 2)
        out.append((cell, rgb, alpha, wm, hm))
    return out


def bleed(rgb, alpha):
    """The picture with its own colours spread out under what is cut away: a filtered edge of the
    cut-out mixes with leaf green, not with cyan."""
    out = rgb.astype(np.float64)
    known = alpha.astype(np.float64)
    for radius in (1.5, 3, 6, 12, 32):
        weight = Image.fromarray((known * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
        weight = np.asarray(weight, dtype=np.float64) / 255
        spread = np.stack([np.asarray(Image.fromarray((out[..., k] * known).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius)),
                                      dtype=np.float64) for k in range(3)], axis=2)
        fill = (known < .5) & (weight > .02)
        out[fill] = (spread / np.maximum(weight, 1e-3)[..., None])[fill]
        known = np.where(fill, 1.0, known)
    rest = known < .5
    if rest.any() and alpha.any():
        out[rest] = rgb[alpha].mean(axis=0)
    return np.clip(out, 0, 255).astype(np.uint8)


def atlas():
    """(colour, opacity) images and {cell: (u0, v0, u1, v1, width m, height m)}; v0 is the top."""
    colour = np.full((ATLAS, ATLAS, 3), 96, np.uint8)
    opacity = np.zeros((ATLAS, ATLAS), np.uint8)
    table = {}
    cells = [c for name in SHEETS for c in cut(name)]
    if len(cells) + 1 > COLS * ROWS:
        raise ValueError('the decorations do not fit their atlas')
    size = (SLOT_W - 2 * GUTTER, SLOT_H - 2 * GUTTER)
    for k, (cell, rgb, alpha, wm, hm) in enumerate(cells):
        pic = np.asarray(Image.fromarray(bleed(rgb, alpha)).resize(size, Image.LANCZOS))
        mask = np.asarray(Image.fromarray((alpha * 255).astype(np.uint8)).resize(size, Image.BILINEAR))
        x, y = k % COLS * SLOT_W, k // COLS * SLOT_H
        colour[y:y + SLOT_H, x:x + SLOT_W] = np.pad(pic, ((GUTTER, GUTTER), (GUTTER, GUTTER), (0, 0)), mode='edge')
        opacity[y + GUTTER:y + SLOT_H - GUTTER, x + GUTTER:x + SLOT_W - GUTTER] = mask
        table[cell] = (round((x + GUTTER + .5) / ATLAS, 5), round((y + GUTTER + .5) / ATLAS, 5),
                       round((x + SLOT_W - GUTTER - .5) / ATLAS, 5), round((y + SLOT_H - GUTTER - .5) / ATLAS, 5), wm, hm)
    # the awnings' slot: four bands of stripes, each band a cell
    k = len(cells)
    x, y = k % COLS * SLOT_W, k // COLS * SLOT_H
    band = SLOT_W // len(AWNINGS)
    for i, (cell, (dark, light)) in enumerate(AWNINGS.items()):
        x0 = x + i * band
        for col in range(band):
            colour[y:y + SLOT_H, x0 + col] = dark if (col * 6 // band) % 2 == 0 else light
        opacity[y:y + SLOT_H, x0:x0 + band] = 255
        table[cell] = (round((x0 + 10.5) / ATLAS, 5), round((y + 10.5) / ATLAS, 5), round((x0 + band - 10.5) / ATLAS, 5),
                       round((y + SLOT_H - 10.5) / ATLAS, 5), 1.2, 1.0)
    return Image.fromarray(colour), Image.fromarray(opacity).convert('RGB'), table


def lua_text(table):
    def row(values):
        return '{' + ', '.join(f'{v:g}' for v in values) + '}'
    lines = ['-- Generated by earthng/home_deco.py (--lua): the cut-out decorations as built. Do not edit.',
             f'return {{version = {VERSION},',
             '  -- cell = {u0, v0, u1, v1, metres wide, metres high}; v0 is the top',
             '  cells = {']
    lines += [f'    {name} = {row(v)},' for name, v in sorted(table.items())]
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def build(real, lua=False):
    """Write home_deco.color.png and home_deco_o.data.png into the art root's real/ folder (the
    caller makes the DDS). With lua=True also rewrite home_deco.lua."""
    real = Path(real)
    real.mkdir(parents=True, exist_ok=True)
    colour, opacity, table = atlas()
    colour.save(real / 'home_deco.color.png')
    opacity.save(real / 'home_deco_o.data.png')
    if lua:
        LUA.write_text(lua_text(table), encoding='utf8', newline='\n')
    return table


def look(path):
    """The atlas over a checker with each cell's name: what was cut, and how."""
    colour, opacity, table = atlas()
    c, a = np.asarray(colour).astype(np.float64), np.asarray(opacity.convert('L')).astype(np.float64)[..., None] / 255
    yy, xx = np.mgrid[0:ATLAS, 0:ATLAS]
    checker = np.where(((yy // 32 + xx // 32) % 2 == 0)[..., None], 205.0, 150.0)
    out = Image.fromarray((c * (a > REF / 255) + checker * (a <= REF / 255)).astype(np.uint8)).resize((ATLAS // 2, ATLAS // 2), Image.LANCZOS)
    d = ImageDraw.Draw(out)
    for name, v in table.items():
        d.text((int(v[0] * ATLAS / 2) + 2, int(v[1] * ATLAS / 2) + 2), f'{name} {v[4]:g}x{v[5]:g}', fill=(255, 255, 0))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    out.save(path)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--generate', action='store_true', help='paid: make the missing sheets with fal')
    ap.add_argument('--only', nargs='*', help='names of sheets')
    ap.add_argument('--look', type=Path)
    ap.add_argument('--lua', action='store_true', help='rewrite home_deco.lua (needs every sheet)')
    a = ap.parse_args()
    if a.generate:
        generate(a.only)
    if a.look:
        look(a.look)
    if a.lua:
        _, _, table = atlas()
        LUA.write_text(lua_text(table), encoding='utf8', newline='\n')
        print(len(table), 'cells ->', LUA)
    missing = [n for n in SHEETS if not sheet_path(n).exists()]
    print('ready' if not missing else 'missing: ' + ' '.join(missing))
