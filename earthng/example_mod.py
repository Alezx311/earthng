"""The example mod of docs/PACK_EDITS.md: an own model for a building and own textures for houses.

    python earthng/example_mod.py [--out out/example_mod]

Writes the unpacked mod (earthng_example_mod/) and its ZIP. Everything in it is drawn here, so the
example is free to copy:

  art/shapes/earthng_example/kiosk/kiosk.dae      a kiosk 4 x 3 m, with its collision
  art/shapes/earthng_example/kiosk/main.materials.json + kiosk_b.color.png
  earthng/styles/example.json                     a style pack: the style example_house, a zone preset
  earthng/styles/example.materials.json           its walls and roof (e2rf_hw_example_*, e2rf_roof_example_*)
  earthng/styles/example/*.color.png              their textures

In the game: Draw > Own model with /art/shapes/earthng_example/kiosk/kiosk.dae, or the tag
e2r:shape on a building; the style as e2r:style = example_house on a building, or the preset
"Example: tiled houses" in Zone.
"""
import argparse
import hashlib
import json
import random
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import fal_mesh

ROOT = Path(__file__).resolve().parents[1]
SHAPE = 'art/shapes/earthng_example/kiosk'
STYLES = 'earthng/styles'
MATERIAL = 'earthng_example_kiosk'


def speckle(image, rng, amount):
    """A little grain, so a flat colour does not read as plastic."""
    a = np.asarray(image).astype(np.int16)
    noise = np.asarray([rng.randint(-amount, amount) for _ in range(a.shape[0] * a.shape[1])], dtype=np.int16)
    a = np.clip(a + noise.reshape(a.shape[0], a.shape[1], 1), 0, 255).astype(np.uint8)
    return Image.fromarray(a, 'RGB')


def tiles(size=512, seed=1):
    """Glazed wall tiles 15 cm on a side (the texture is 3 m across): tileable."""
    rng = random.Random(seed)
    image = Image.new('RGB', (size, size), (214, 219, 214))
    draw = ImageDraw.Draw(image)
    n = 16
    cell = size // n
    for j in range(n):
        for i in range(n):
            base = (86, 141, 173) if (i + j) % 7 else (232, 232, 222)
            shade = rng.randint(-10, 10)
            colour = tuple(max(0, min(255, c + shade)) for c in base)
            draw.rectangle([i * cell + 1, j * cell + 1, (i + 1) * cell - 2, (j + 1) * cell - 2], fill=colour)
    return speckle(image, rng, 4)


def plaster(size=512, seed=2):
    """Warm painted plaster with soft stains: tileable (the stains wrap round the edges)."""
    rng = random.Random(seed)
    image = Image.new('RGB', (size, size), (226, 196, 150))
    draw = ImageDraw.Draw(image, 'RGBA')
    for _ in range(60):
        x, y, r = rng.randrange(size), rng.randrange(size), rng.randint(20, 70)
        tone = rng.choice([(255, 240, 210, 14), (150, 110, 70, 12)])
        for dx in (-size, 0, size):
            for dy in (-size, 0, size):
                draw.ellipse([x - r + dx, y - r + dy, x + r + dx, y + r + dy], fill=tone)
    return speckle(image, rng, 6)


def tin(size=512, seed=3):
    """A standing seam roof, red oxide: a seam every 0.5 m of a texture 3 m across; tileable."""
    rng = random.Random(seed)
    image = Image.new('RGB', (size, size), (140, 52, 44))
    draw = ImageDraw.Draw(image)
    step = size / 6
    for k in range(6):
        x = round(k * step)
        draw.rectangle([x, 0, x + 3, size], fill=(96, 34, 30))
        draw.rectangle([x + 4, 0, x + 7, size], fill=(176, 78, 66))
    return speckle(image, rng, 5)


def kiosk_atlas(size=1024):
    """One sheet for the kiosk. Top left: the front with its window and counter; top right: the
    boarded sides and back; bottom left: the roof; bottom right: the striped awning."""
    rng = random.Random(4)
    h = size // 2
    image = Image.new('RGB', (size, size), (70, 70, 70))
    draw = ImageDraw.Draw(image)
    green, cream, dark = (46, 104, 84), (238, 228, 200), (28, 40, 46)
    # boards (front and sides)
    for x0 in (0, h):
        draw.rectangle([x0, 0, x0 + h - 1, h - 1], fill=green)
        for k in range(0, h, 32):
            draw.line([x0 + k, 0, x0 + k, h - 1], fill=(36, 86, 70), width=2)
        draw.rectangle([x0, h - 60, x0 + h - 1, h - 1], fill=(58, 60, 62))      # a plinth
    # the front: a wide window, a counter under it, a door
    draw.rectangle([40, 110, 330, 300], fill=cream)
    draw.rectangle([52, 122, 318, 288], fill=dark)
    draw.line([185, 122, 185, 288], fill=cream, width=8)
    draw.rectangle([30, 300, 340, 322], fill=(196, 160, 96))                    # the counter
    draw.rectangle([372, 110, 480, h - 60], fill=cream)
    draw.rectangle([382, 120, 470, h - 60], fill=(120, 84, 52))
    draw.ellipse([452, 290, 462, 300], fill=(220, 200, 120))
    draw.rectangle([40, 36, 480, 84], fill=cream)                               # a blank sign board
    for k in range(5):                                                          # (wordless: five cups)
        cx = 96 + k * 82
        draw.rectangle([cx - 14, 48, cx + 14, 74], fill=(170, 60, 50))
        draw.arc([cx + 8, 52, cx + 26, 70], -90, 90, fill=(170, 60, 50), width=4)
    # the roof: grey felt
    draw.rectangle([0, h, h - 1, size - 1], fill=(72, 74, 78))
    for k in range(0, h, 64):
        draw.line([0, h + k, h - 1, h + k], fill=(60, 62, 66), width=2)
    # the awning: stripes
    for k in range(8):
        draw.rectangle([h + k * (h // 8), h, h + (k + 1) * (h // 8) - 1, size - 1], fill=(190, 50, 44) if k % 2 else cream)
    return speckle(image, rng, 5)


def quad(corners, uv):
    """Two triangles over four corners (counter-clockwise seen from outside), flat shaded."""
    p = np.asarray(corners, dtype=float)
    n = np.cross(p[1] - p[0], p[2] - p[0])
    n = n / np.linalg.norm(n)
    return p, np.tile(n, (4, 1)), np.asarray(uv, dtype=float), np.asarray([[0, 1, 2], [0, 2, 3]])


def box(x0, y0, z0, x1, y1, z1, uvs):
    """The six faces of a box; uvs: {'front','back','left','right','top','bottom'} -> (u0, v0, u1, v1)
    of the atlas, v up. The front faces -y."""
    def r(name):
        u0, v0, u1, v1 = uvs[name]
        return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    return [
        quad([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], r('front')),
        quad([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], r('back')),
        quad([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], r('left')),
        quad([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], r('right')),
        quad([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], r('top')),
        quad([(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], r('bottom')),
    ]


def kiosk():
    """The kiosk's mesh: its body, a roof slab that overhangs, an awning over the counter.
    Metres, z up, the ground at 0, the front to -y. One primitive, one material."""
    e = .004     # (keep off the regions' borders)
    front, side = (0 + e, .5 + e, .5 - e, 1 - e), (.5 + e, .5 + e, 1 - e, 1 - e)
    roof, awning = (0 + e, 0 + e, .5 - e, .5 - e), (.5 + e, 0 + e, 1 - e, .5 - e)
    parts = box(-2, -1.5, 0, 2, 1.5, 2.6, {'front': front, 'back': side, 'left': side, 'right': side, 'top': roof, 'bottom': roof})
    parts += box(-2.3, -1.9, 2.6, 2.3, 1.7, 2.75, {k: roof for k in ('front', 'back', 'left', 'right', 'top', 'bottom')})
    # the awning: a sloped sheet from under the roof's edge, seen from above and from below
    a = [(-1.9, -2.7, 2.15), (1.9, -2.7, 2.15), (1.9, -1.5, 2.6), (-1.9, -1.5, 2.6)]
    u0, v0, u1, v1 = awning
    uv = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    parts += [quad(a, uv), quad(a[::-1], uv[::-1])]
    positions, normals, uvs, faces, at = [], [], [], [], 0
    for p, n, t, f in parts:
        positions.append(p); normals.append(n); uvs.append(t); faces.append(f + at)
        at += len(p)
    primitive = fal_mesh.Primitive(np.vstack(positions), np.vstack(normals), np.vstack(uvs), np.vstack(faces), 0)
    # the collision: the body alone
    c = np.asarray([(x, y, z) for z in (0, 2.75) for y in (-1.5, 1.5) for x in (-2, 2)], dtype=float)
    cf = np.asarray([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7],
                     [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]])
    return primitive, (c, cf)


def material(name, colour, rough=.85, double=False):
    out = {'name': name, 'mapTo': name, 'class': 'Material', 'version': 1.5, 'groundType': 'ROCK',
           'Stages': [{'baseColorMap': colour, 'roughnessFactor': rough, 'metallicFactor': 0}, {}, {}, {}],
           'persistentId': hashlib.md5(name.encode()).hexdigest()}
    if double:
        out['doubleSided'] = True
    return out


STYLE_PACK = {
    'schema': 'earthng-styles-v1',
    'title': 'Example: tiled houses',
    'materials': 'example.materials.json',
    'styles': {
        'example_house': {'walls': 'example_tiles 3 example_plaster 2', 'roofs': 'example_tin 1',
                          'shapes': 'gabled 2 hipped 1', 'pitch': [25, 35]},
    },
    # (tags, not options: a zone's options reach only the tiles whose middle lies in the zone, and a
    # zone drawn round a few houses changed nothing: in game, 13.12)
    'presets': [{'id': 'example_street', 'name': 'Example: tiled houses',
                 'tags': {'buildings': {'e2r:style': 'example_house'}}}],
}

README = """EarthNG example mod: an own model and own textures for buildings
=================================================================

Put this folder (or its ZIP) into the game's mods folder, start the game, land in EarthNG.

1. An own model. Alt+E > Draw > Own model, the path
       /art/shapes/earthng_example/kiosk/kiosk.dae
   click the ground. To put it in place of a building: choose the building, Own model, the same path.
   Turn it with , and . ; e2r:scale and e2r:height are in the panel.

2. Own textures. Choose a building, set the tag e2r:style = example_house. Or Zone > the preset
   "Example: tiled houses" round a block.

How it is made
--------------
art/shapes/earthng_example/kiosk/   kiosk.dae (metres, Z up, the ground at 0, a node Colmesh-1 for
                                    the collision), main.materials.json (the material the DAE
                                    names), kiosk_b.color.png
earthng/styles/example.json         schema earthng-styles-v1: "materials" names the file beside it
earthng/styles/example.materials.json
                                    materials named e2rf_hw_example_<name> (walls) and
                                    e2rf_roof_example_<name> (roofs) become the words
                                    example_<name> of "walls" and "roofs"
earthng/styles/example/             the textures (tileable, about 3 m across)

Everything here was drawn by earthng/example_mod.py: copy and change it freely.
"""


def build(out):
    """Write the unpacked mod under out/earthng_example_mod and its ZIP beside it. -> the ZIP."""
    root = Path(out) / 'earthng_example_mod'
    shape, styles = root / SHAPE, root / STYLES
    (styles / 'example').mkdir(parents=True, exist_ok=True)
    shape.mkdir(parents=True, exist_ok=True)
    primitive, collision = kiosk()
    (shape / 'kiosk.dae').write_bytes(fal_mesh.collada([primitive], {0: MATERIAL}, 'kiosk', collision))
    kiosk_atlas().save(shape / 'kiosk_b.color.png', optimize=True)
    (shape / 'main.materials.json').write_text(json.dumps(
        {MATERIAL: material(MATERIAL, f'/{SHAPE}/kiosk_b.color.png', double=True)}, indent=2), encoding='utf-8')
    tiles().save(styles / 'example' / 'tiles_b.color.png', optimize=True)
    plaster().save(styles / 'example' / 'plaster_b.color.png', optimize=True)
    tin().save(styles / 'example' / 'tin_b.color.png', optimize=True)
    (styles / 'example.materials.json').write_text(json.dumps({
        'e2rf_hw_example_tiles': material('e2rf_hw_example_tiles', f'/{STYLES}/example/tiles_b.color.png', .35),
        'e2rf_hw_example_plaster': material('e2rf_hw_example_plaster', f'/{STYLES}/example/plaster_b.color.png', .9),
        'e2rf_roof_example_tin': material('e2rf_roof_example_tin', f'/{STYLES}/example/tin_b.color.png', .5, True),
    }, indent=2), encoding='utf-8')
    (styles / 'example.json').write_text(json.dumps(STYLE_PACK, indent=2), encoding='utf-8')
    (root / 'README.txt').write_text(README, encoding='utf-8')
    target = Path(out) / 'earthng_example_mod.zip'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(root.rglob('*')):
            if path.is_file():
                z.write(path, path.relative_to(root).as_posix())
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', default=str(ROOT / 'out' / 'example_mod'))
    args = parser.parse_args()
    print(build(args.out))


if __name__ == '__main__':
    main()
