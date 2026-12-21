"""Real ground at 1 m as terrain samples: open LiDAR elevation for the lab's reference sites.

    python terrainlab/tools/dataset_downloader.py                  every site of SITES
    python terrainlab/tools/dataset_downloader.py iowa_crop        named sites
    python terrainlab/tools/dataset_downloader.py --list

Source: USGS 3DEP (public domain) through The National Map's elevation image service, which
answers with the best elevation it has for the box. Where no 1 m LiDAR exists it resamples the
10 m model (5 m in Alaska): such a sample is smooth below 20 m, the tool measures that and marks it
`coarse`; learn_profiles.py leaves it out.

A sample is data/terrainlab/lidar/<site>.npz (heights float32 [n, n] m, row 0 south; layers all 0)
and <site>.json in beamng_extractor.py's layout, with the site's class as its one material.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import core  # noqa: E402

SERVICE = 'https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage'
SIZE = 2048   # samples a side, 1 m each
# name: (lat, lon, the lab's group, what the place is)
SITES = {
    'iowa_crop': (42.030, -93.800, 'grass', 'row crops on glacial till, Story County, Iowa'),
    'illinois_crop': (40.100, -88.500, 'grass', 'row crops on a flat plain, Champaign County, Illinois'),
    'kansas_prairie': (38.800, -96.550, 'prairie', 'tallgrass prairie on rolling limestone hills, Flint Hills'),
    'dakota_badlands': (43.750, -102.350, 'dirt', 'eroded clay badlands, South Dakota'),
    'appalachian_forest': (38.700, -79.600, 'forest', 'hardwood forest on steep ridges, West Virginia'),
    'michigan_forest': (44.650, -84.700, 'forest', 'pine and hardwood on glacial sands, Michigan'),
    'cascades_forest': (47.400, -121.600, 'forest', 'conifer forest on glaciated mountains, Washington'),
    'colorado_alpine': (39.600, -105.800, 'rock', 'alpine ridges and talus above the tree line, Colorado'),
    'utah_canyon': (38.550, -109.600, 'rock', 'sandstone canyons and mesas near Moab, Utah'),
    'johnson_valley': (34.450, -116.500, 'sand', 'Mojave dry lake, fans and rock piles, California'),
    'arizona_desert': (32.300, -111.200, 'dirt', 'Sonoran desert fans and washes, Arizona'),
    'louisiana_swamp': (29.950, -90.750, 'mud', 'cypress swamp and levees, Louisiana'),
    'california_coast': (36.400, -121.900, 'grass', 'coastal grass slopes and gulches, Big Sur'),
    'detroit_urban': (42.400, -83.100, 'other', 'residential grid, Detroit, Michigan'),
    'vermont_farm': (44.200, -73.200, 'grass', 'hay fields, hedgerows and woodlots, Champlain valley'),
    # Meadows by region (15.12): natural grassland is not a tilled field. The groups are terrain.lua's
    # (M.REGION): alp over the tree line, upland the mountain grassland under it (a polonyna, an
    # alp's pasture), prairie the steppes, scrub the shrub steppe, savanna, medit.
    'trail_ridge_tundra': (40.412, -105.733, 'alp', 'alpine tundra on a broad ridge, Trail Ridge, Colorado'),
    'beartooth_tundra': (44.960, -109.470, 'alp', 'alpine tundra plateau, Beartooth, Wyoming'),
    'uinta_tundra': (40.790, -110.050, 'alp', 'alpine tundra uplands, Uinta Mountains, Utah'),
    'niwot_tundra': (40.055, -105.590, 'alp', 'alpine tundra ridge, Niwot Ridge, Colorado'),
    'gravelly_upland': (44.900, -111.850, 'upland', 'grazed subalpine grassland ridges, Gravelly Range, Montana'),
    'bighorn_upland': (44.600, -107.600, 'upland', 'subalpine grass parks, Bighorn Mountains, Wyoming'),
    'wasatch_upland': (39.300, -111.450, 'upland', 'grazed meadows of the Wasatch Plateau top, Utah'),
    'maxpatch_upland': (35.797, -82.957, 'upland', 'a grassy bald of the southern Appalachians, Max Patch'),
    'cochetopa_upland': (38.150, -106.700, 'upland', 'montane grass parks, Cochetopa Hills, Colorado'),
    'osage_prairie': (36.840, -96.420, 'prairie', 'tallgrass prairie preserve, Osage Hills, Oklahoma'),
    'pawnee_steppe': (40.820, -104.720, 'prairie', 'shortgrass steppe, Pawnee grassland, Colorado'),
    'pierre_prairie': (44.100, -100.300, 'prairie', 'mixed-grass prairie, Fort Pierre grassland, South Dakota'),
    'konza_prairie': (39.090, -96.570, 'prairie', 'tallgrass prairie on benched limestone hills, Konza, Kansas'),
    'wyoming_sage': (42.250, -108.900, 'scrub', 'sagebrush steppe, Red Desert, Wyoming'),
    'nevada_sage': (40.500, -116.500, 'scrub', 'sagebrush basin, northern Nevada'),
    'oregon_sage': (43.000, -119.000, 'scrub', 'sagebrush steppe, Harney basin, Oregon'),
    'idaho_sage': (43.550, -112.750, 'scrub', 'sagebrush steppe, Snake River plain, Idaho'),
    'waimea_pasture': (20.020, -155.620, 'savanna', 'upland ranch pasture, Waimea, Hawaii'),
    'edwards_savanna': (30.600, -100.000, 'savanna', 'live-oak savanna on limestone, Edwards Plateau, Texas'),
    'kissimmee_prairie': (27.580, -81.050, 'savanna', 'subtropical dry prairie, Kissimmee, Florida'),
    'merced_grass': (37.380, -120.380, 'medit', 'annual grassland with mima mounds and vernal pools, Merced, California'),
    'carrizo_grass': (35.190, -119.860, 'medit', 'arid annual grassland, Carrizo Plain, California'),
    'diablo_grass': (37.720, -121.700, 'medit', 'oak-studded annual grass hills, Diablo Range, California'),
    'arctic_tundra': (70.200, -148.450, 'tundra', 'coastal plain tundra with ice-wedge polygons, North Slope, Alaska'),
    'toolik_tundra': (68.630, -149.600, 'tundra', 'tussock tundra foothills, Toolik, Alaska'),
}


def utm(lat: float, lon: float):
    from rasterio.warp import transform
    zone = int((lon + 180) // 6) + 1
    epsg = 26900 + zone
    xs, ys = transform('EPSG:4326', f'EPSG:{epsg}', [lon], [lat])
    return epsg, xs[0], ys[0]


def fetch(lat: float, lon: float, size: int = SIZE) -> tuple[np.ndarray, dict]:
    import rasterio
    import requests
    epsg, x, y = utm(lat, lon)
    x0, y0 = round(x) - size // 2, round(y) - size // 2
    params = {
        'bbox': f'{x0},{y0},{x0 + size},{y0 + size}', 'bboxSR': epsg, 'imageSR': epsg, 'size': f'{size},{size}',
        'format': 'tiff', 'pixelType': 'F32', 'interpolation': 'RSP_BilinearInterpolation', 'f': 'image',
    }
    reply = requests.get(SERVICE, params=params, timeout=300, headers={'User-Agent': 'terrain-lab'})
    reply.raise_for_status()
    if not reply.content.startswith((b'II*', b'MM\x00*')):
        raise RuntimeError(f'not a TIFF: {reply.content[:200]!r}')
    with rasterio.open(io.BytesIO(reply.content)) as source:
        heights = source.read(1).astype(np.float32)
        nodata = source.nodata
    if nodata is not None:
        heights[heights == nodata] = np.nan
    return heights[::-1].copy(), {'epsg': epsg, 'origin': [x0, y0, 0]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('sites', nargs='*')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--again', action='store_true', help='fetch a site that is already there')
    args = parser.parse_args(argv)
    if args.list:
        for name, (lat, lon, group, what) in SITES.items():
            print(f'{name:20} {lat:8.3f} {lon:9.3f}  {group:7} {what}')
        return 0
    out = core.DATA / 'lidar'
    out.mkdir(parents=True, exist_ok=True)
    for name in args.sites or SITES:
        lat, lon, group, what = SITES[name]
        if (out / f'{name}.npz').exists() and not args.again:
            print(f'{name}: have it')
            continue
        try:
            heights, where = fetch(lat, lon)
        except Exception as error:   # a site the service cannot answer does not stop the rest
            print(f'{name}: {error}')
            continue
        bad = ~np.isfinite(heights)
        if bad.mean() > .2:
            print(f'{name}: {bad.mean():.0%} without data, skipped')
            continue
        heights[bad] = np.nanmin(heights)
        # how much lives under 8 m: a resampled 10 m model has next to nothing there
        fine = core.bands(heights, 1.0, (4,))[4]
        fine_cm = float(np.sqrt((fine[128:-128, 128:-128] ** 2).mean()) * 100)
        # (.5 since 15.12: the 5 m model of Alaska and a 3 m one of the Uintas read .33-.43 cm and learnt as
        # ground with nothing under 32 m; the poorest real 1 m site is .84)
        coarse = fine_cm < .5
        np.savez_compressed(out / f'{name}.npz', heights=heights, layers=np.where(bad, 255, 0).astype(np.uint8))
        meta = {'level': name, 'size': int(heights.shape[0]), 'square': 1.0, 'origin': where['origin'], 'epsg': where['epsg'],
                'lat': lat, 'lon': lon, 'what': what, 'source': 'USGS 3DEP via The National Map (public domain)',
                'coarse': coarse, 'fine_cm': round(fine_cm, 3),
                'materials': [{'name': group}], 'roads': [], 'waters': []}
        (out / f'{name}.json').write_text(json.dumps(meta), encoding='utf-8')
        print(f"{name}: relief {heights.max() - heights.min():.1f} m, 4 m band {fine_cm:.2f} cm{' (coarse: no 1 m LiDAR here)' if coarse else ''}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
