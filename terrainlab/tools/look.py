"""Hillshades of extracted stock levels, to look at before measuring.

    python terrainlab/tools/look.py italy            overview + the crop with the roughest ground
    python terrainlab/tools/look.py italy --at 1200 2600 --size 512   a crop by its south-west sample
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import core  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('levels', nargs='+')
    parser.add_argument('--at', type=int, nargs=2)
    parser.add_argument('--size', type=int, default=512)
    parser.add_argument('--out', type=Path, default=core.OUT / 'look')
    args = parser.parse_args(argv)
    for level in args.levels:
        h, layers, meta = core.load(level)
        sq = meta['square']
        step = max(1, h.shape[0] // 1024)
        core.save_gray(args.out / f'{level}-overview.png', core.hillshade(h[::step, ::step], sq * step))
        if args.at:
            x, y = args.at
        else:
            # the crop whose detail under 30 m is the strongest
            detail = np.abs(h - core.lowpass(h, sq, 30))
            n = args.size
            grid = detail[:h.shape[0] // n * n, :h.shape[1] // n * n].reshape(h.shape[0] // n, n, h.shape[1] // n, n).mean((1, 3))
            gy, gx = np.unravel_index(np.argmax(grid), grid.shape)
            x, y = gx * n, gy * n
        crop = h[y:y + args.size, x:x + args.size]
        core.save_gray(args.out / f'{level}-crop-{x}-{y}.png', core.hillshade(crop, sq))
        print(f'{level}: overview 1 px = {sq * step:g} m, crop at ({x}, {y}) {args.size * sq:g} m, relief {crop.max() - crop.min():.1f} m')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
