"""How much of the woods round every place is coniferous, for the planet (flora.lua through e2r/biome.lua).

    python earthng/build_woods.py            # builds out/woods/<VERSION>/ once
    python earthng/build_woods.py --force    # again

OSM draws a wood and seldom says what grows in it. The generator then took a climate's usual share of
conifers (.2 of a temperate wood, .78 of a boreal one), the same in Bavaria's spruce as in Burgundy's oak.
This is the share measured from space: the forest types of the Copernicus Global Land Cover 2019 (100 m,
all land from 60 S to 78 N) counted over one arc minute, about 1.85 km. No type is pure: a needleleaf forest
of that map has over 70% conifers, .81 of them on average in the air-photo inventory of Nova Scotia, so it
counts as .85, a broadleaf one as .1 and a mixed one as the middle. A cell with little wood of its own takes
that of the woods round it, up to about 10 km away.

One file per 10 x 10 degree block with woods, named and laid out as build_climate.py's: b'EKG1', u16 width,
u16 height, one byte per cell, rows from the south edge up. 0 = no wood known, else 1 + 20 x the share.

Source (downloaded once to data/woods/, 1 GB):
https://doi.org/10.5281/zenodo.3939050 (the Forest-Type layer)
Buchhorn, M. et al. Copernicus Global Land Service: Land Cover 100m: collection 3: epoch 2019: Globe
(2020). CC BY 4.0.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import struct
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / 'data/woods'
OUT = ROOT / 'out/woods'
VERSION = '1'
NAME = 'PROBAV_LC100_global_v3.0.1_2019-nrt_Forest-Type-layer_EPSG-4326.tif'
URL = 'https://zenodo.org/records/3939050/files/' + NAME
BLOCK_DEG = 10
SIDE = 600                          # cells a block: one arc minute
MAGIC = b'EKG1'
STEPS = 20                          # the share in steps of 5%
BROAD, NEEDLE = .1, .85             # the conifers of a broadleaf and of a needleleaf forest
HALVES = np.zeros(256, np.uint8)    # needleleaf forest of a pixel, in halves
HALVES[[1, 3]], HALVES[5] = 2, 1    # evergreen and deciduous needleleaf; mixed
KNOWN = np.zeros(256, bool)
KNOWN[1:6] = True                   # 0: a wood of unknown type; 255: no wood
ENOUGH = 12                         # pixels of wood (12 ha) a cell needs to speak for itself
REACH = (1, 2, 5)                   # cells round a poorer one that are asked instead, nearest first
MARGIN = max(REACH)


def source(whole=True):
    """The forest types' GeoTIFF (downloaded if missing), or its address: enough to read a few blocks."""
    tif = SRC / NAME
    if tif.is_file():
        return str(tif)
    if not whole:
        return '/vsicurl/' + URL
    sys.path.insert(0, str(HERE))
    import country_fetch
    country_fetch.download(URL, tif)
    return str(tif)


def counts(types, cells):
    """(halves of needleleaf forest, pixels of known wood) in cells x cells squares of a square of forest type codes."""
    edges = [np.linspace(0, n, cells + 1).round().astype(int)[:-1] for n in types.shape]

    def over(a):
        return np.add.reduceat(np.add.reduceat(a, edges[0], axis=0, dtype=np.int64), edges[1], axis=1)
    return over(HALVES[types]), over(KNOWN[types])


def _round(a, reach):
    """The sums of a over the squares of 2 reach + 1 cells, the same shape."""
    total = np.pad(a, reach + 1)[:-1, :-1].cumsum(0).cumsum(1)
    n = 2 * reach + 1
    return total[n:, n:] - total[:-n, n:] - total[n:, :-n] + total[:-n, :-n]


def codes(halves, wood):
    """The bytes of a block (0, or 1 + STEPS x share) from its counts."""
    out, asked = np.zeros(wood.shape, np.uint8), np.zeros(wood.shape, bool)
    for reach in (0, *REACH):
        h, w = (_round(halves, reach), _round(wood, reach)) if reach else (halves, wood)
        now = ~asked & (w >= ENOUGH)
        out[now] = 1 + np.round(STEPS * (BROAD + (NEEDLE - BROAD) * h[now] / (2 * w[now]))).astype(np.uint8)
        asked |= now
    return out


def block(raster, col, row):
    """The cells of a block, south up, or None where it has no woods."""
    from rasterio.windows import from_bounds
    pad = MARGIN / 60
    west, south = col * BLOCK_DEG - 180, row * BLOCK_DEG - 90
    window = from_bounds(west - pad, south - pad, west + BLOCK_DEG + pad, south + BLOCK_DEG + pad, raster.transform)
    types = raster.read(1, window=window.round_offsets().round_lengths(), boundless=True, fill_value=255)
    halves, wood = counts(types, SIDE + 2 * MARGIN)
    if not wood.any():
        return None
    found = codes(halves, wood)[MARGIN:-MARGIN, MARGIN:-MARGIN][::-1]
    return found if found.any() else None


def _write(folder, tif, col, row):
    import rasterio
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_HTTP_MAX_RETRY='5', GDAL_HTTP_RETRY_DELAY='3',
                      GDAL_HTTP_TIMEOUT='90', CPL_VSIL_CURL_CHUNK_SIZE='524288'), rasterio.open(tif) as raster:
        found = block(raster, col, row)
    if found is None:
        return None
    name = f'{col}_{row}.bin'
    (folder / name).write_bytes(MAGIC + struct.pack('<HH', SIDE, SIDE) + np.ascontiguousarray(found).tobytes())
    return name


def build(force=False, blocks=None, out=None, jobs=4):
    """blocks: only these (col, row), for a test or a part of the world."""
    out = Path(out or OUT / VERSION)
    if (out / 'index.txt').is_file() and not force:
        return out
    tif = source(whole=not blocks)
    tmp = out.with_name(out.name + '.tmp')
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    todo = blocks or [(col, row) for row in range(3, 17) for col in range(360 // BLOCK_DEG)]     # the source: 60 S to 80 N
    with ThreadPoolExecutor(jobs) as pool:
        names = [n for n in pool.map(lambda at: _write(tmp, tif, *at), todo) if n]
    (tmp / 'index.txt').write_text('\n'.join(names) + '\n', encoding='utf-8')
    shutil.rmtree(out, ignore_errors=True)
    tmp.replace(out)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--force', action='store_true')
    out = build(p.parse_args().force)
    files = list(out.glob('*.bin'))
    print(out, len(files), 'blocks', sum(f.stat().st_size for f in files) // 1000, 'kB')


if __name__ == '__main__':
    main()
