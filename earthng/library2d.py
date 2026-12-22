"""The picture library as the art modules see it: where its pictures lie, how its takes are judged
once, and the volumes an atlas comes in.

The library (earthng/assetlab, data/library2d/raw, kept out of Git, 18 GB) has every subject
photographed 12 to 36 times. Until 1.4.1 an art module packed one atlas a region and stopped where
the atlas was full: eight windows of thirty-six, two gates of eighteen, and a whole street of a
region drew from the same few. Now an atlas comes in volumes, each with takes of every subject of
the region that no volume before it has:

  kit_lib_eeu, kit_lib_eeu_2, kit_lib_eeu_3 ...      (kind(base, n))

The generator gives a quarter of a town one volume (volumes.lua: a lattice of the
world, so a building that stands across two tiles is one volume in both), so a tile draws as many
materials as before and the next quarter has other windows, doors and shops.

judged() keeps what a module said of a picture in data/library2d-cache (its own file a module and
version), so choosing anew after a change of the packing takes seconds and not ten minutes.
"""
import re
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# processes that cut and judge pictures side by side (each holds a picture or two: 200 MB)
WORKERS = max(2, min(10, (os.cpu_count() or 4) * 5 // 8))
ATLASES = 4             # atlases drawn side by side (each 1 to 2 GB while its colours are pushed out)


def raw():
    """data/library2d/raw of this checkout, or of the main checkout a worktree lies in; the
    checkout's own path where neither has it (ready() of every module is false then)."""
    here = ROOT / 'data' / 'library2d' / 'raw'
    for root in (ROOT, *ROOT.parents):
        folder = root / 'data' / 'library2d' / 'raw'
        if folder.is_dir():
            return folder
    return here


def cache():
    return raw().parent.parent / 'library2d-cache'


def kind(base, volume):
    """The material of a volume of an atlas: the first has the plain name it always had."""
    return base if volume <= 1 else f'{base}_{volume}'


def _single():
    import cv2
    cv2.setNumThreads(1)            # a process a picture: OpenCV's own threads only get in the way


def judged(name, version, judge, jobs, workers=None):
    """[judge(*job)] for every job (a tuple whose first item is a picture's path), side by side,
    each answer kept under name and version while the picture is the same file. judge: a function of
    a module's top level whose answers are JSON (None: not usable)."""
    path = cache() / f'{name}-{version}.json'
    try:
        known = json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError):
        known = {}
    keys = []
    for job in jobs:
        s = os.stat(job[0])
        keys.append(hashlib.sha1(f'{Path(job[0]).name}:{s.st_size}:{s.st_mtime_ns}:{job[1:]}'.encode()).hexdigest())
    left = [k for k, key in enumerate(keys) if key not in known]
    if left:
        with ProcessPoolExecutor(workers or WORKERS, initializer=_single) as pool:
            columns = list(zip(*(jobs[k] for k in left)))
            for k, answer in zip(left, pool.map(judge, *columns, chunksize=max(1, min(8, len(left) // 40)))):
                known[keys[k]] = answer
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(known), encoding='utf8')
        temporary.replace(path)
    return [known[key] for key in keys]


def dump(data):
    """The text of a record of picks: a line an entry, a box or a place on one line of its own."""
    text = json.dumps(data, indent=1)
    return re.sub(r'\[\s+(-?[\d.]+(?:,\s+-?[\d.]+)*)\s+\]', lambda m: '[' + re.sub(r'\s+', ' ', m[1]) + ']', text)


def spread(files, volumes):
    """The takes of a subject dealt over the volumes: [[take, ...] a volume], the first takes to the
    first volume. A subject with fewer takes than volumes gives a volume without one of its own the
    takes of an earlier one, so every volume has every subject."""
    dealt = [list(files[k::volumes]) for k in range(volumes)]
    for k in range(volumes):
        if not dealt[k] and files:
            dealt[k] = [files[k % len(files)]]
    return dealt


_LAND = 'the land is drawn by measured scans in the colours of its place (fast_style, palette.lua): a picture of 1 K repeats in sight'
_SEASON = 'a season of its own: the planet has one summer for its asphalt and paving (autumn has its sheets of leaves)'
_KERB = "the generator's own part of a kerb: curbSlab's stone, and the kerb's sheets of leaves and grit (scatter_art)"
# Subjects of the library that nothing in the game draws, and why. earthng/tools/library_census.py
# holds it to this: a subject that no art module names and that is not here is a mistake.
UNUSED = {
    'balcony-loggia': 'two storeys and more in one picture: a cell is one balcony',
    'detail-awning_small': 'the cloth is painted in the colour of the background and goes with it',
    'detail-shutter_box': 'the box is painted in the colour of the background and goes with it',
    'detail-bench_front': 'the street has benches of three dimensions',
    'detail-canopy_concrete': "seen from below, in perspective: the kit's entrances have canopies of their own",
    'detail-steps': "seen from above, in perspective: the kit's entrances have steps of their own",
    'detail-vending': 'the machines are painted in the colour of the background and go with it',
    'fence-brit_hedge': 'hedges are plants (plant_art, the flora), not a sheet',
    'fence-guard_rail': 'the roads have crash barriers of three dimensions',
    'fence-mesh': "a wire of a third of a pixel: chain link is the game's own strip (fence_art STRIP)",
    'fence-usa_chain': "a wire of a third of a pixel: chain link is the game's own strip (fence_art STRIP)",
    'mark-gum': 'a plain grey sheet with a dozen specks: nothing to cut',
    'mark-rain_streak': 'paler than the grain of the wall it is on: nothing to cut',
    'mark-soot': 'smoke without an edge: the marks are cut by an outline, not blended',
    'shopwindow-bank': 'an empty glass that shows who walked by',
    'signbody-menu': 'glazed cases with a sheet of scribbles that reads as text',
    'signbody-plate': 'a blank plate says nothing at the size it has on a wall',
    'signbody-pylon': 'blank panels: a totem without its brands is a fence post (a mapped one has its price board)',
    'wall-glass_curtain': "a wall of the kit has windows of its own (its curtain wall's are lit at night)",
    'wall-glass_dark': "a wall of the kit has windows of its own (its curtain wall's are lit at night)",
    'ground-dirt_ruts': 'ruts across the way they are laid: the tracks have ruts of their own (ROADS.ruts)',
    'street-dirt_wet': 'ruts across the way they are laid: the tracks have ruts of their own (ROADS.ruts)',
    'street-manhole_asphalt_ring': 'one manhole every three metres: the covers lie singly (scatter_art COVERS)',
    'street-granite_kerb_side': _KERB, 'street-gutter_leaves': _KERB, 'street-gutter_sand': _KERB,
    'ground-snow_packed': _SEASON, 'ground-leaves_wet': _SEASON, 'street-asphalt_frost': _SEASON, 'street-asphalt_wet_leaves': _SEASON,
    **{f'ground-{k}': _LAND for k in ('forest_floor', 'pine_floor', 'heather', 'moss', 'lawn_mown', 'lawn_worn', 'meadow_dry', 'ploughed',
                                      'stubble', 'pebble_beach')},
    **{f'street-{k}': _LAND for k in ('lawn_daisies', 'lawn_dandelions', 'lawn_dry', 'lawn_leaves', 'lawn_moss', 'lawn_tall', 'field_edge',
                                      'roadside_gravel_grass', 'roadside_weeds', 'verge_dry', 'soil_bed', 'soil_roots', 'asphalt_gravel_edge')},
}


def subject(name):
    """'window-sov3' of 'window/window-sov3-07.png'"""
    return Path(name).stem.rsplit('-', 1)[0]


# the tables in Git that name the pictures of the atlases, a class or more each
TABLES = ('facade_takes', 'shop_fronts', 'sign_art', 'fence_cells', 'plant_cells', 'wall_picks', 'paving_chosen')


def named():
    """{picture: the module that draws it} of the whole library, by the tables in Git and the two
    modules that take pictures by rule (scatter_art: the first of a subject; paving_art: by number)."""
    import paving_art
    import scatter_art
    out = {}
    for table in TABLES:
        text = (ROOT / 'earthng' / f'{table}.json').read_text(encoding='utf8')
        for name in re.findall(r'[a-z_]+-[A-Za-z0-9_]+-\d+(?=\.png)', text):
            out[name] = table
    for kind, row in paving_art.MATERIALS.items():
        if row[2] is not None:
            out[f'{row[0]}-{row[1]}-{row[2]:02d}'] = 'paving_art'
    out.update({name: 'scatter_art' for name in scatter_art.named()})
    return out
