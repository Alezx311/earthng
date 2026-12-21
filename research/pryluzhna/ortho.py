"""Mosaic of the Kyiv 2019 orthophoto (Kyiv City land department, ~19 cm, served as TMS by
OpenAerialMap; listed in JOSM's imagery for Ukraine) over a square round a point.

    python research/pryluzhna/ortho.py 50.4603 30.3445 1.3 out/pryluzhna/ortho

Writes mosaic_z19.jpg and mosaic.json (zoom, tile range, the Web Mercator pixel of the top-left
corner), so a point (lat, lon) maps to the mosaic by `pixel(lat, lon)` below. Tiles are cached
in <out>/tiles; a second run downloads nothing. For analysis on this machine only: the imagery
is not copied into packs.
"""
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

URL = 'https://tiles.openaerialmap.org/61a37853ca228100065cb960/0/61a37853ca228100065cb961/{z}/{x}/{y}'
Z = 19
SIZE = 256


def world(lat, lon, z=Z):
    """Web Mercator pixel of a point at zoom z"""
    n = SIZE * 2 ** z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def pixel(meta, lat, lon):
    x, y = world(lat, lon, meta['z'])
    return x - meta['x0'] * SIZE, y - meta['y0'] * SIZE


def metres_per_pixel(lat, z=Z):
    return 156543.03392 * math.cos(math.radians(lat)) / 2 ** z


def main(lat, lon, km, out):
    from PIL import Image
    lat, lon, km, out = float(lat), float(lon), float(km), Path(out)
    (out / 'tiles').mkdir(parents=True, exist_ok=True)
    half = km * 500 / metres_per_pixel(lat)
    cx, cy = world(lat, lon)
    x0, x1 = int((cx - half) // SIZE), int((cx + half) // SIZE)
    y0, y1 = int((cy - half) // SIZE), int((cy + half) // SIZE)
    mosaic = Image.new('RGB', ((x1 - x0 + 1) * SIZE, (y1 - y0 + 1) * SIZE))
    fetched = 0
    for ty in range(y0, y1 + 1):
        for tx in range(x0, x1 + 1):
            f = out / 'tiles' / f'{Z}_{tx}_{ty}.jpg'
            if not f.exists():
                for attempt in range(4):
                    try:
                        req = urllib.request.Request(URL.format(z=Z, x=tx, y=ty), headers={'User-Agent': 'research-script/1.0'})
                        f.write_bytes(urllib.request.urlopen(req, timeout=30).read())
                        break
                    except Exception as e:  # noqa: BLE001 - a flaky tile is retried, then left black
                        print('retry', tx, ty, e)
                        time.sleep(2 + attempt * 3)
                fetched += 1
                time.sleep(0.05)
            if f.exists():
                mosaic.paste(Image.open(f).convert('RGB'), ((tx - x0) * SIZE, (ty - y0) * SIZE))
    mosaic.save(out / 'mosaic_z19.jpg', quality=92)
    meta = {'z': Z, 'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'center': [lat, lon], 'km': km,
            'm_per_px': metres_per_pixel(lat), 'source': URL, 'licence': 'Kyiv City open data (law 2939-VI art. 10-1), via OpenAerialMap; analysis only'}
    (out / 'mosaic.json').write_text(json.dumps(meta, indent=1), encoding='utf-8')
    print(f'{(x1 - x0 + 1) * (y1 - y0 + 1)} tiles, {fetched} fetched, mosaic {mosaic.size}')


if __name__ == '__main__':
    main(*sys.argv[1:])
