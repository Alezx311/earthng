"""The far view's grain: a tiling detail map and its normal map that make a wooded slope read as crowns.

    python research/terrain/far_grain.py --out out/terrain/overlay-far

The far land is one colour map a region (25 m a texel, rust/crates/pack/src/far_tex.rs): from a
summit a forest 2-10 km away was smooth green velvet (out/terrain/hov-summit-c1, 30.11). far.lua
lays these two over it as the material's detail maps, repeated every FAR.GRAIN_M m: blobs the size of
crowns and groups of crowns with dark gaps between, mean 0.5 (a detail map adds (2 * detail - 1) *
strength, so the land's colour does not shift), and the same field as a normal map (OpenGL green up).
Written as the planet's own files (research/perf/patch_planet.py --overlay):
levels/e2r_world/art/far_grain_dc.data.png, far_grain_dn.normal.png. No downloads, seeded.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 512
ART = 'levels/e2r_world/art'


def blobs(rng, count, r0, r1):
    """A tiling field of soft discs, each its own height."""
    field = np.zeros((SIZE, SIZE), np.float32)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
    for _ in range(count):
        cx, cy = rng.uniform(0, SIZE, 2)
        r = rng.uniform(r0, r1)
        h = rng.uniform(.45, 1.0)
        dx = np.minimum(np.abs(xx - cx), SIZE - np.abs(xx - cx))
        dy = np.minimum(np.abs(yy - cy), SIZE - np.abs(yy - cy))
        d = np.sqrt(dx * dx + dy * dy) / r
        dome = np.clip(1 - d * d, 0, 1) * h
        field = np.maximum(field, dome)
    return field


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    rng = np.random.default_rng(20261130)
    # crowns (a repeat is ~160 m: 0.31 m a pixel, so 10-22 px are 3-7 m of radius) over groups
    crowns = blobs(rng, 2600, 9, 22)
    groups = blobs(rng, 60, 60, 130)
    height = crowns * (.72 + .28 * groups)
    grain = height - height.mean()
    grain = grain / (np.abs(grain).max() + 1e-6)
    colour = np.clip(.5 + .5 * grain, 0, 1)
    colour = colour - (colour.mean() - .5)
    dc = Image.fromarray((np.clip(colour, 0, 1) * 255 + .5).astype(np.uint8), 'L').convert('RGB')
    # the normal of the height field (wrapped differences), OpenGL convention
    k = 5.0
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * k
    gy = (np.roll(height, 1, 0) - np.roll(height, -1, 0)) * k   # image rows run down: +y is up
    nz = np.ones_like(gx)
    n = np.sqrt(gx * gx + gy * gy + nz * nz)
    normal = np.stack([-gx / n, -gy / n, nz / n], -1)
    dn = Image.fromarray(((normal * .5 + .5) * 255 + .5).astype(np.uint8), 'RGB')
    folder = a.out / ART
    folder.mkdir(parents=True, exist_ok=True)
    dc.save(folder / 'far_grain_dc.data.png')
    dn.save(folder / 'far_grain_dn.normal.png')
    print('mean', float(np.asarray(dc)[..., 0].mean()) / 255, '->', folder)


if __name__ == '__main__':
    main()
