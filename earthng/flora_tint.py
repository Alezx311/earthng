"""The flora pack's leaves in their species' colours, and each shape of a species in a shade of it.

    python earthng/flora_tint.py                 # what would change, species by species
    python earthng/build_flora.py --zip-only     # the pack again with it (build_flora calls plan())

FoliMesh draws nearly every species' leaves from one green atlas (about 95 121 62 under the
opacity), and a wood of oak, birch, pine and alder read as one colour (the user, 5.12). The crown
colour of each species is in earthng/leaf_colours.json (not in earthng/flora/: every JSON
there is a recipe, folimesh.regions). Here, while the pack is zipped (the
folder data/flora/all stays as built: the cooked shapes are matched to it by hash, flora_cook.py):

  * a species' leaf material gets the colour factor that takes its atlas's leaf colour (the mean
    of its green texels under the opacity, linear) to the species' colour;
  * a species with more than one shape gives each shape a material of its own (the material's
    name in the shape is changed in place: the same length, so the compiled .cdae keeps every
    offset), its factor the species' times a shade (lighter or darker, warmer or cooler, by a hash
    of the shape's name);
  * each shape's imposter (the billboard a far tree is drawn as, baked from the old material) is
    tinted by the same factor on its leaf texels, so a tree does not change colour at the distance
    its billboard takes over. Its DXT3 colour blocks are encoded again (fast_dds.bc1), its alpha
    blocks kept as they are.

Forest items have no colour of their own in 0.39 (0.40's customData is for windows), so this is
the variety a pack can carry: species, and shapes of a species.
"""
import argparse
import colorsys
import hashlib
import json
import struct
import sys
import uuid
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import fast_dds  # noqa: E402

TABLE = HERE / 'leaf_colours.json'
PACK = ROOT / 'data' / 'flora' / 'all'
FLORA = 'art/shapes/earthng/flora'
LEAVES = ('_leaves', '_needles', '_foliage', '_fronds', '_leaf')
GAIN_MIN, GAIN_MAX = .35, 2.5
# a texel counts as leaf by its hue (yellow-green to blue-green) and saturation; bark and blossom keep theirs
LEAF_HUE = (45 / 360, 175 / 360)


def lin(c):
    c = np.asarray(c, np.float64) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def enc(c):
    c = np.clip(np.asarray(c, np.float64), 0, None)
    return np.where(c <= .0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - .055)


def leafiness(rgb):
    """0..1 a texel (N x 3 sRGB 0-255) is leaf: green's lead over red and blue, eased."""
    rgb = np.asarray(rgb, np.float32)
    lead = rgb[..., 1] - np.maximum(rgb[..., 0], rgb[..., 2]) * .92
    return np.clip(lead / 18, 0, 1)


def atlas_colour(pack, stage):
    """The mean colour (sRGB) of an atlas's leaf texels under its opacity; None without them."""
    from PIL import Image
    base = Path(pack) / stage.get('baseColorMap', '').lstrip('/')
    if not base.is_file():
        return None
    a = np.asarray(Image.open(base).convert('RGB').resize((128, 128)), np.float32)
    op = stage.get('opacityMap')
    mask = np.ones(a.shape[:2], bool)
    if op and (Path(pack) / op.lstrip('/')).is_file():
        mask = np.asarray(Image.open(Path(pack) / op.lstrip('/')).convert('L').resize((128, 128))) > 128
    px = a[mask]
    w = leafiness(px)
    if w.sum() < 30:
        return None
    m = (lin(px) * w[:, None]).sum(0) / w.sum()
    f = stage.get('baseColorFactor')
    if f:
        m = m * lin(np.array(f[:3]) * 255)
    return (enc(m) * 255).round().astype(int).tolist()


def shade(stem, table):
    """(lightness, tilt) of a shape: by a hash of its name, in -1..1 each."""
    h = hashlib.sha256(stem.encode()).digest()
    u1, u2 = h[0] / 127.5 - 1, h[1] / 127.5 - 1
    s = table.get('shade', {})
    return 1 + s.get('light', .1) * u1, s.get('tilt', .06) * u2


def factor_of(gain):
    """A linear gain as a material's colour factor (the engine reads factors as sRGB)."""
    return [round(float(v), 4) for v in enc(np.clip(gain, GAIN_MIN, GAIN_MAX))] + [1.0]


def new_name(name, stem):
    """The material's name for one shape: its last six hex digits from the shape's name."""
    head, tail = name.rsplit('_', 1)
    digits = hashlib.sha256((name + '/' + stem).encode()).hexdigest()[:len(tail)]
    return head + '_' + digits


# --- DXT3 -----------------------------------------------------------------------------------------

def _levels(w, h, mips):
    out, off = [], 128
    for _ in range(mips):
        bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
        out.append((off, w, h, bw, bh))
        off += bw * bh * 16
        w, h = max(1, w // 2), max(1, h // 2)
    return out


def _decode_colour(blocks):
    """n x 8 bytes of BC1 colour (always four-colour, as in DXT3) -> n x 16 x 3 float."""
    c = blocks[:, :4].copy().view('<u2').astype(np.uint32)
    idx = blocks[:, 4:].copy().view('<u4')[:, 0]
    p0, p1 = fast_dds._unpack(c[:, 0]), fast_dds._unpack(c[:, 1])
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
    sel = (idx[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    return np.take_along_axis(pal, sel[:, :, None].astype(np.int64).repeat(3, 2), 1)


def tint_dxt3(data, gain):
    """A DXT3 DDS with its leaf texels' colour times a linear gain (every level); its alpha kept."""
    if data[84:88] != b'DXT3':
        return None
    h, w, mips = struct.unpack_from('<III', data, 12)[0], struct.unpack_from('<I', data, 16)[0], max(1, struct.unpack_from('<I', data, 28)[0])
    out = bytearray(data)
    g = np.asarray(gain, np.float64)
    for off, lw, lh, bw, bh in _levels(w, h, mips):
        raw = np.frombuffer(data, np.uint8, bw * bh * 16, off).reshape(-1, 16)
        rgb = _decode_colour(raw[:, 8:])                                         # n x 16 x 3
        k = leafiness(rgb)[..., None]
        new = enc(lin(rgb) * (1 + (g - 1) * k)) * 255
        # blocks back into an image (bh*4 x bw*4) for the encoder
        img = new.reshape(bh, bw, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 3)
        colour = np.frombuffer(fast_dds.bc1(np.clip(img.round(), 0, 255).astype(np.uint8)), np.uint8).reshape(-1, 8)
        level = np.concatenate([raw[:, :8], colour], 1)
        out[off:off + level.size] = level.tobytes()
    return bytes(out)


# --- the plan -------------------------------------------------------------------------------------

def plan(pack=PACK, table=None, say=None):
    """{path in the pack: new bytes} for every file the tint changes (materials, shapes, imposters)."""
    pack = Path(pack)
    table = table or json.loads(TABLE.read_text(encoding='utf8'))
    colours = table['species']
    out = {}
    for mats in sorted((pack / FLORA).glob('*/*/main.materials.json')):
        species = mats.parent.name
        if species not in colours:
            continue
        defs = json.loads(mats.read_text(encoding='utf8'))
        leaves = {k: v for k, v in defs.items() if isinstance(v, dict) and any(w in k for w in LEAVES)}
        if not leaves:
            continue
        shapes = sorted(mats.parent.glob('*.dae'))
        target = lin(colours[species])
        changed = False
        for name, m in list(leaves.items()):
            st = m['Stages'][0]
            now = atlas_colour(pack, st)
            if now is None:
                continue
            own = lin(np.array(st.get('baseColorFactor', [1, 1, 1])[:3]) * 255)
            gain = target / np.maximum(lin(now), 1e-4)
            if say:
                say(f'{species:14s} {name[-6:]} atlas {now} -> {colours[species]}  gain {np.round(gain, 2).tolist()}')
            if len(shapes) < 2:
                st['baseColorFactor'] = factor_of(gain * own)
                changed = True
                for dae in shapes:
                    imp = dae.with_name(dae.name + '.imposter.dds')
                    if imp.is_file():
                        tinted = tint_dxt3(imp.read_bytes(), gain)
                        if tinted:
                            out[imp.relative_to(pack).as_posix()] = tinted
                continue
            for dae in shapes:
                text = dae.read_bytes()
                if name.encode() not in text:
                    continue
                light, tilt = shade(dae.stem, table)
                g = gain * light * np.array([1 + tilt, 1, 1 - tilt])
                own_name = new_name(name, dae.stem)
                copy = json.loads(json.dumps(m))
                copy['name'] = copy['mapTo'] = own_name
                if 'persistentId' in copy:
                    copy['persistentId'] = str(uuid.uuid5(uuid.NAMESPACE_URL, 'earthng/flora/' + own_name))
                copy['Stages'][0]['baseColorFactor'] = factor_of(g * own)
                defs[own_name] = copy
                changed = True
                old_b, new_b = name.encode(), own_name.encode()
                out[dae.relative_to(pack).as_posix()] = text.replace(old_b, new_b)
                cdae = dae.with_suffix('.cdae')
                if cdae.is_file():
                    out[cdae.relative_to(pack).as_posix()] = cdae.read_bytes().replace(old_b, new_b)
                imp = dae.with_name(dae.name + '.imposter.dds')
                if imp.is_file():
                    tinted = tint_dxt3(imp.read_bytes(), g)
                    if tinted:
                        out[imp.relative_to(pack).as_posix()] = tinted
        if changed:
            out[mats.relative_to(pack).as_posix()] = (json.dumps(defs, indent=1) + '\n').encode('utf8')
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, default=PACK)
    a = p.parse_args()
    files = plan(a.pack, say=print)
    kinds = {}
    for rel in files:
        kinds[rel.rsplit('.', 1)[-1]] = kinds.get(rel.rsplit('.', 1)[-1], 0) + 1
    print(len(files), 'files would change:', kinds)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
