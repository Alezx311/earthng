"""The detail maps of a town's two grounds on the drawn land (turf_art.py LAND 'Town' and 'Trod',
generator.lua VEG.townGround): a mown courtyard lawn and the trodden earth of the people's lines.

The sources are pictures of the ground seen straight down, made with fal (Nano Banana 3, 19.12:
the prompts are in TOWN below), kept out of Git in data/textures/own_town/<name>.png. From each
this makes the four detail maps a terrain material takes, 1024 px, seamless:
  b   the colour's deviation from its mean, around mid grey: the engine adds (b * 2 - 1) * strength
      to the layer's flat base colour (shaders/common/terrain/terrain.h.hlsl), so the base colour
      is the ground's own and the picture gives only its grain;
  h   height: the picture's lightness, its broad shading taken out;
  nm  normal from that height;
  r   roughness: soil and grass are matt, a little smoother where the picture is darker (damp).

    python earthng/town_art.py SOURCE_DIR   # copies <name>.png sources in, writes the maps
"""
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / 'data/textures/own_town'
SIZE = 1024
# name: (the layer's suffix in turf_art.LAND, m a side of the picture, the prompt it was made from)
TOWN = {
    'lawn': ('Town', 2.5, 'Seamless tileable photographic ground texture, strictly top-down orthographic view straight down, '
             'flat even overcast daylight, no shadows: short freshly mown city lawn in a Kyiv courtyard in late spring, '
             'clover and dandelion leaves, specks of soil, dry clippings. Edges tile seamlessly, 2 m patch.'),
    'trod': ('Trod', 2.0, 'Seamless tileable photographic ground texture, strictly top-down orthographic view: compacted '
             'trodden bare soil of a footpath worn across a lawn between Soviet apartment blocks in Kyiv, grey-brown dusty '
             'loam, fine gravel, flattened dry leaves, sparse broken grass blades. Muted grey-brown, not sandy yellow.'),
}


def seamless(a, band=160):
    """The picture made to tile: shifted by half its size, the cross where its edges now meet
    is cross-faded with the unshifted picture (a and its shift are the same ground)."""
    h, w = a.shape[:2]
    s = np.roll(np.roll(a, h // 2, 0), w // 2, 1)
    y = np.abs(np.arange(h) - h / 2)[:, None]
    x = np.abs(np.arange(w) - w / 2)[None, :]
    # weight of the shifted picture: 0 on its seams (the middle cross), 1 away from them
    k = np.clip(np.minimum(y, x) / band, 0, 1) ** .7
    return s * k[..., None] + a * (1 - k[..., None]) if a.ndim == 3 else s * k + a * (1 - k)


def maps(source):
    """{'b', 'h', 'nm', 'r'}: PIL images of SIZE px from the source picture, and its mean colour."""
    img = Image.open(source).convert('RGB').resize((SIZE, SIZE), Image.LANCZOS)
    a = seamless(np.asarray(img).astype(np.float64))
    mean = a.reshape(-1, 3).mean(0)
    lum = a @ np.array([.299, .587, .114])
    # grey: the picture's light and dark alone, the colour the layer's base (its own channels each
    # off the mean drew magenta and blue specks over a lawn in the game, eyeH 19.12)
    b = np.repeat(np.clip(127.5 + (lum - lum.mean()) * .7, 0, 255)[..., None], 3, axis=2)
    # (the broad shading: a wrapped blur, so the map still tiles)
    pad = np.pad(lum, 72, mode='wrap')
    broad = np.asarray(Image.fromarray(np.clip(pad, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(24)))
    broad = broad[72:-72, 72:-72].astype(np.float64)
    hp = lum - broad
    hp = (hp - hp.min()) / max(1e-6, hp.max() - hp.min())
    hgt = np.asarray(Image.fromarray((hp * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))).astype(np.float64) / 255
    # (wrapping gradients: the map tiles)
    gx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * 2.2
    gy = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0)) * 2.2
    n = np.dstack([-gx, gy, np.ones_like(hgt)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    nm = (n * .5 + .5) * 255
    r = np.clip(232 - (1 - lum / max(1, lum.max())) * 30, 0, 255)
    out = {'b': b, 'h': hgt * 255, 'nm': nm, 'r': r}
    return {k: Image.fromarray(v.round().astype(np.uint8)) for k, v in out.items()}, tuple(int(round(c)) for c in mean)


def path(name, slot):
    return DIR / f'{name}_{slot}.png'


def ready():
    """Every map of every ground is there."""
    return all(path(name, slot).is_file() for name in TOWN for slot in ('b', 'h', 'nm', 'r'))


def files():
    """{turf_art.LAND suffix: (m a side, {slot: bytes})} of the maps there are."""
    out = {}
    for name, (suffix, metres, _prompt) in TOWN.items():
        if all(path(name, slot).is_file() for slot in ('b', 'h', 'nm', 'r')):
            out[suffix] = (metres, {slot: path(name, slot).read_bytes() for slot in ('b', 'h', 'nm', 'r')})
    return out


def main(argv):
    DIR.mkdir(parents=True, exist_ok=True)
    if argv:
        for name in TOWN:
            src = Path(argv[0]) / f'{name}.png'
            if src.is_file():
                shutil.copyfile(src, DIR / f'{name}.png')
    for name in TOWN:
        src = DIR / f'{name}.png'
        if not src.is_file():
            print('missing', src)
            continue
        out, mean = maps(src)
        for slot, im in out.items():
            im.save(path(name, slot))
        print(name, 'mean', mean)


if __name__ == '__main__':
    main(sys.argv[1:])
