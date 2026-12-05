"""The colour of the land from above, by cover class, round reference places in many packs.

    .venv\\Scripts\\python.exe research\\palette\\s2_regions.py [--mods DIR] [--only ID ...] [--km 30]

For every anchor (ANCHORS) the pack region holding it is found among the installed packs, its far
raster (cover class and built share per texel) is cut to a square round the anchor, and the
Sentinel-2 composite (s2_colour, the same tone ground_colour.py measured Kyiv in) is read over it.
A class's colour is the median of the middle half of its lightness, as ground_colour.summary.
Writes data/refs/s2_regions.json; the cache of reads is data/s2.
"""
import argparse
import json
import sys
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import ground_colour  # noqa: E402
import s2_colour  # noqa: E402

MODS = Path.home() / 'AppData/Local/BeamNG/BeamNG.drive/current/mods'
# id: (lat, lon, pack name prefix)
ANCHORS = {
    'ua-polissia': (50.87, 30.73, 'earthng_ukraine.zip'),
    'ua-forest-steppe': (50.11, 30.88, 'earthng_ukraine.zip'),
    'ua-steppe': (46.75, 33.5, 'earthng_ukraine.zip'),
    'ua-carpathians': (48.45, 24.55, 'earthng_ukraine.zip'),
    'ua-poltava': (49.6, 34.5, 'earthng_ukraine.zip'),
    'ru-moscow': (55.75, 36.8, 'earthng_moscow-oblast'),
    'ru-volga': (None, None, 'earthng_volga-fed-district'),
    'se-sweden': (59.3, 16.5, 'earthng_sweden'),
    'ch-mittelland': (47.05, 7.6, 'earthng_switzerland'),
    'ch-alps': (46.6, 8.0, 'earthng_switzerland'),
    'nl-polder': (52.45, 5.4, 'earthng_flevoland'),
    'nl-holland': (None, None, 'earthng_noord-holland'),
    'es-meseta': (40.3, -3.9, 'earthng_spain'),
    'pt-alentejo': (38.6, -8.0, 'earthng_portugal'),
    'ca-alberta': (51.0, -113.6, 'earthng_alberta'),
    'ca-ontario': (44.2, -79.6, 'earthng_ontario'),
    'us-midwest': (40.2, -86.3, 'earthng_us-midwest'),
    'us-ny-hudson': (41.9, -74.0, 'earthng_us-new-york'),
    'us-pennsylvania': (None, None, 'earthng_us-pennsylvania_area-d98a'),
    'us-florida': (28.4, -81.4, 'earthng_us-florida'),
    'us-louisiana': (None, None, 'earthng_us-louisiana'),
    'us-ca-valley': (36.8, -119.8, 'earthng_us-california'),
    'us-ca-bayhills': (37.75, -122.05, 'earthng_us-california'),
    'us-ca-mojave': (34.9, -117.0, 'earthng_us-california'),
    'us-ca-sierra': (38.8, -120.5, 'earthng_us-california'),
    'us-nv-reno': (39.5, -119.65, 'earthng_us-nevada'),
    'us-nv-vegas': (36.2, -115.2, 'earthng_us-nevada'),
    'us-az-sonoran': (33.6, -111.9, 'earthng_us-arizona'),
    'us-az-flagstaff': (35.2, -111.65, 'earthng_us-arizona'),
    'us-hi-oahu': (21.45, -158.0, 'earthng_us-hawaii'),
    'br-sudeste': (-22.9, -47.1, 'earthng_sudeste'),
}


def packs(mods, prefix):
    return sorted(p for p in mods.glob('*.zip') if p.name.startswith(prefix.removesuffix('.zip'))
                  and (not prefix.endswith('.zip') or p.name == prefix))


def contains(manifest, lat, lon):
    b = manifest.get('bounds')
    if not b:
        return False
    # [lon0, lat0, lon1, lat1]
    return b[0] <= lon <= b[2] and b[1] <= lat <= b[3]


def centre(manifest):
    b = manifest['bounds']
    return (b[1] + b[3]) / 2, (b[0] + b[2]) / 2


def measure(source, archive, root, region, manifest, lat, lon, km):
    """{class: N x 3 linear colours} within km/2 of the anchor (the whole region without one)."""
    frame = manifest.get('frame')
    path = f'{root}far/{region}.bin'
    if not frame or path not in archive.namelist():
        return None, 'no far raster'
    u0, v0, nu, nv, step, cls, built = ground_colour.raster(archive.read(path))
    ox, oy = frame['origin']
    if lat is not None:
        # the anchor in the frame: the manifest's geo affine (x0, y0, lon0, lat0, dlon/dx, dlon/dy, dlat/dx, dlat/dy)
        g = manifest.get('geo') or frame.get('geo')
        if not g:
            return None, 'no geo affine'
        x0, y0, lon0, lat0, a, b, c, d = g
        det = a * d - b * c
        dlon, dlat = lon - lon0, lat - lat0
        x = x0 + (d * dlon - b * dlat) / det
        y = y0 + (-c * dlon + a * dlat) / det
        half = km * 500 / step
        cu, cv = x / step - u0, y / step - v0
        a0, a1 = int(max(0, cu - half)), int(min(nu, cu + half))
        b0, b1 = int(max(0, cv - half)), int(min(nv, cv + half))
        if a1 - a0 < 20 or b1 - b0 < 20:
            return None, f'anchor outside raster ({cu:.0f}, {cv:.0f} of {nu} x {nv})'
    else:
        a0, a1, b0, b1 = 0, nu, 0, nv
    cls, built = cls[b0:b1, a0:a1], built[b0:b1, a0:a1]
    w, h = a1 - a0, b1 - b0
    x0 = ox + (u0 + a0) * step
    y1 = oy + (v0 + b1) * step
    rgb, mask = source.read(frame['crs'], x0, y1, step, step, w, h)
    if not mask.any():
        return None, 'no composite'
    colour, mask = s2_colour.albedo(rgb)[::-1], mask[::-1]
    out = {}
    for c, kind in ground_colour.CLASSES.items():
        pick = ground_colour.inside(cls == c) & (built == 0) & mask
        if pick.sum() >= 50:
            out[kind] = colour[pick]
    shares = {ground_colour.CLASSES.get(int(c), str(int(c))): round(float((cls == c).mean()), 4) for c in np.unique(cls)}
    return out, {'texels': int(w * h), 'step': step, 'shares': shares}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--mods', type=Path, default=MODS)
    p.add_argument('--only', nargs='*')
    p.add_argument('--km', type=float, default=30)
    p.add_argument('--out', type=Path, default=ROOT / 'data/refs/s2_regions.json')
    a = p.parse_args()
    old = json.loads(a.out.read_text(encoding='utf8')) if a.out.exists() else {}
    source = s2_colour.Source(ROOT / 'data/s2', print)
    for rid, (lat, lon, prefix) in ANCHORS.items():
        if a.only and rid not in a.only:
            continue
        found = None
        for pack in packs(a.mods, prefix):
            with zipfile.ZipFile(pack) as archive:
                regions = s2_colour.pack_regions(archive)
                for region, (root, manifest) in sorted(regions.items()):
                    if lat is None or contains(manifest, lat, lon):
                        found = (pack, region)
                        la, lo = (lat, lon) if lat is not None else centre(manifest)
                        samples, info = measure(source, archive, root, region, manifest, lat, lon, a.km)
                        if samples is None:
                            print(rid, pack.name, region, info)
                            found = None
                            continue
                        result = ground_colour.summary(samples)
                        old[rid] = {'pack': pack.name, 'region': region, 'lat': la, 'lon': lo, 'km': a.km,
                                    'info': info, 'kinds': result}
                        print(rid, pack.name, region, {k: v['srgb'] for k, v in result.items()})
                        break
            if found:
                break
        if not found:
            print(rid, 'no region found for', prefix)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(old, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()
