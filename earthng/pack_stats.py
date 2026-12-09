"""What a pack holds, counted: the numbers the site shows beside a published country.

A pack keeps every feature whole in each cell whose padded box it touches (build_country.compile_cell),
so a plain count of what the cells hold says a road or a house several times. Here a feature belongs
to one cell only, the one its first vertex lies in; that cell is always in some pack, so adding the
numbers of regions and of countries stays honest.

    cells       cells of the region, the open sea among them
    area_km2    cells with a road or a building in them: open sea, and land nobody mapped a track
                on, do not count as covered ground
    roads, road_km   ways a car or a walker can take, and their length
    highway_km, main_km, street_km, path_km   that length by the kind of way: motorways and trunk
                roads; primary to tertiary; streets and service ways; tracks, footways and paths
    bridge_km, tunnel_km   of that length, on bridges and in tunnels
    buildings, junctions, areas, lines
    points      everything that stands in one place: trees, benches, signs, shops, crossings
    trees, places, crossings, benches   of the points: mapped trees; named places and points of
                interest; pedestrian crossings; benches
    tallest_m   the tallest building, metres
    highest_m   the highest ground, metres above the sea (a pack keeps its ground lifted by the
                manifest's seaLevel, with a made-up seabed under the water: so there is no "lowest")

Lengths, counts and the area add up over regions and countries; the two records are the largest
of the parts. `v` is the version of this list: a pack counted by an
older one lacks the newer numbers.

python earthng/pack_stats.py PACK_OR_SECTION.zip [...]
"""
import argparse
import json
import math
import os
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import country_format as fmt

VERSION = 2
KEYS = ('cells', 'area_km2', 'roads', 'road_km', 'buildings', 'junctions', 'areas', 'lines', 'points',
        'trees', 'places', 'highway_km', 'main_km', 'street_km', 'path_km', 'bridge_km', 'tunnel_km',
        'crossings', 'benches')
HIGH = ('tallest_m', 'highest_m')      # records: kept, not added
KM = ('area_km2', 'road_km', 'highway_km', 'main_km', 'street_km', 'path_km', 'bridge_km', 'tunnel_km')
WAYS = {b'motorway': 'highway_km', b'motorway_link': 'highway_km', b'trunk': 'highway_km', b'trunk_link': 'highway_km',
        b'primary': 'main_km', b'primary_link': 'main_km', b'secondary': 'main_km', b'secondary_link': 'main_km',
        b'tertiary': 'main_km', b'tertiary_link': 'main_km',
        b'track': 'path_km', b'path': 'path_km', b'footway': 'path_km', b'cycleway': 'path_km',
        b'bridleway': 'path_km', b'steps': 'path_km'}           # every other way is a street
SPANS = {b'bridge': 'bridge_km', b'tunnel': 'tunnel_km'}
STANDING = {b'crossing': 'crossings', b'bench': 'benches'}
BLOCK = re.compile(r'earthng/countries/[^/]+/regions/([^/]+)/blocks/-?\d+_-?\d+\.bin\Z')
MANIFEST = re.compile(r'earthng/countries/[^/]+/regions/([^/]+)/manifest\.json\Z')
PLACES = (b'poi', b'pin')


def empty():
    return dict.fromkeys(KEYS, 0)


def add(total, part):
    for key in KEYS:
        total[key] = total.get(key, 0) + part.get(key, 0)
    for key in HIGH:
        if part.get(key) is not None:
            total[key] = part[key] if total.get(key) is None else max(total[key], part[key])
    return total


def rounded(stats):
    out = {key: round(stats[key], 1) if key in KM else int(stats[key]) for key in KEYS}
    for key in HIGH:
        if stats.get(key) is not None:
            out[key] = round(stats[key], 1)
    out['v'] = VERSION
    return out


def count_cell(data, at, end, size):
    """The numbers of one cell of a block; `size` is the cell's side in metres."""
    data, at, end = fmt._v2_cell(data, at, end)
    reader = fmt._Reader(data, at, end)
    tree, places = -1, set()
    highway, no, ways, spans, standing = -1, -1, {}, {}, {}
    for index in range(reader.u()):
        n = reader.u()
        word = bytes(data[reader.at:reader.at + n])
        if word == b'tree':
            tree = index
        elif word in PLACES:
            places.add(index)
        elif word == b'highway':
            highway = index
        elif word == b'no':
            no = index
        if word in WAYS:                 # a word can be a kind of way and a kind of line at once
            ways[index] = WAYS[word]
        if word in SPANS:
            spans[index] = SPANS[word]
        if word in STANDING:
            standing[index] = STANDING[word]
        reader.at += n
    values = fmt._varints(memoryview(data)[reader.at:end])
    v = values.tolist()
    limit = int(size * fmt.SCALE)

    def mine(k):
        """Is the vertex written at v[k], v[k + 1] (its step from the cell's corner) inside the cell?"""
        x, y = (v[k] >> 1) ^ -(v[k] & 1), (v[k + 1] >> 1) ^ -(v[k + 1] & 1)
        return 0 <= x < limit and 0 <= y < limit

    def rings(j):
        """(the place of the first vertex or None, the place after the rings) of rings starting at v[j]."""
        first = None
        count = v[j]
        j += 1
        for _ in range(count):
            n = v[j]
            if first is None and n:
                first = j + 1
            j += 1 + 3 * n
        return first, j

    out = empty()
    out['cells'] = 1
    ground = v[0] * v[1]
    if ground:                                  # heights: steps from one to the next, decimetres
        steps = values[2:2 + ground]
        heights = np.cumsum((steps >> 1) ^ -(steps & 1))
        out['highest_m'] = float(heights.max()) / fmt.TERRAIN       # as stored: regions() takes the lift off
    i = 2 + ground
    held = 0
    count = v[i]; i += 1
    held += count
    for _ in range(count):                      # id, width, tags, nodes, points
        tags = i + 2
        j = tags + 1 + 2 * v[tags]
        j += 1 + v[j]
        n = v[j]; j += 1
        if n and mine(j):
            out['roads'] += 1
            if n > 1:
                steps = values[j + 3:j + 3 * n].reshape(-1, 3)[:, :2]
                steps = (steps >> 1) ^ -(steps & 1)
                km = float(np.hypot(steps[:, 0], steps[:, 1]).sum()) / fmt.SCALE / 1000
                out['road_km'] += km
                kind = 'street_km'
                for q in range(tags + 1, tags + 1 + 2 * v[tags], 2):
                    if v[q] == highway:
                        kind = ways.get(v[q + 1], 'street_km')
                    elif v[q] in spans and v[q + 1] != no:
                        out[spans[v[q]]] += km
                out[kind] += km
        i = j + 3 * n
    count = v[i]; i += 1
    held += count
    for _ in range(count):                      # id, height, rings
        first, i = rings(i + 2)
        if first is not None and mine(first):
            out['junctions'] += 1
    count = v[i]; i += 1
    held += count
    tallest = 0
    for _ in range(count):                      # id, kind, height, min height, tags, rings
        height = v[i + 2]
        j = i + 4
        first, i = rings(j + 1 + 2 * v[j])
        if first is not None and mine(first):
            out['buildings'] += 1
            tallest = max(tallest, height)
    if tallest:
        out['tallest_m'] = tallest / fmt.SCALE
    count = v[i]; i += 1
    for _ in range(count):                      # id, kind, tags, rings
        j = i + 2
        first, i = rings(j + 1 + 2 * v[j])
        if first is not None and mine(first):
            out['areas'] += 1
    for name in ('lines', 'points'):            # id, kind, tags, points
        count = v[i]; i += 1
        for _ in range(count):
            kind = v[i + 1]
            j = i + 2
            j += 1 + 2 * v[j]
            n = v[j]; j += 1
            if n and mine(j):
                out[name] += 1
                if name == 'points':
                    if kind == tree:
                        out['trees'] += 1
                    elif kind in places:
                        out['places'] += 1
                    elif kind in standing:
                        out[standing[kind]] += 1
            i = j + 3 * n
    if i != len(v):
        raise ValueError('a cell did not end where its features do')
    out['area_km2'] = (size / 1000) ** 2 if held else 0
    return out


def count_block(data, size):
    total = empty()
    for at, end in fmt.decode_block(data).values():
        add(total, count_cell(data, at, end, size))
    return total


_OPEN = {}


def _block(task):
    path, name, size = task
    archive = _OPEN.get(path)      # a pool worker keeps its pack open between blocks
    if archive is None:
        for other in _OPEN.values():
            other.close()
        _OPEN.clear()
        archive = _OPEN[path] = zipfile.ZipFile(path)
    return count_block(archive.read(name), size)


def regions(path, jobs=None):
    """{region id: its numbers} of a pack or a section zip."""
    path = str(path)
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        sizes, lifts = {}, {}
        for name in names:
            found = MANIFEST.match(name)
            if found:
                manifest = json.loads(archive.read(name))
                sizes[found.group(1)] = float(manifest.get('cellSize') or 1000)
                lifts[found.group(1)] = float(manifest.get('seaLevel') or 0)
    tasks, owners = [], []
    for name in names:
        found = BLOCK.match(name)
        if found and found.group(1) in sizes:
            tasks.append((path, name, sizes[found.group(1)]))
            owners.append(found.group(1))
    out = {region: empty() for region in sizes}
    jobs = jobs or max(1, (os.cpu_count() or 2) - 1)
    if jobs > 1 and len(tasks) > 16:
        with ProcessPoolExecutor(jobs) as pool:
            parts = pool.map(_block, tasks, chunksize=max(1, min(64, len(tasks) // (jobs * 8))))
            for owner, part in zip(owners, parts):
                add(out[owner], part)
    else:
        with zipfile.ZipFile(path) as archive:
            for owner, (_, name, size) in zip(owners, tasks):
                add(out[owner], count_block(archive.read(name), size))
    for region, stats in out.items():
        if stats.get('highest_m') is not None:
            stats['highest_m'] = max(0., stats['highest_m'] - lifts[region])
    return {region: rounded(stats) for region, stats in out.items()}


def whole(path, jobs=None):
    total = empty()
    for stats in regions(path, jobs).values():
        add(total, stats)
    return rounded(total)


def summed(parts):
    """The numbers of several regions or countries as one. Parts without numbers add nothing."""
    total = empty()
    for part in parts:
        if part:
            add(total, part)
    return rounded(total)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('packs', nargs='+')
    parser.add_argument('--jobs', type=int, default=0)
    args = parser.parse_args(argv)
    for pack in args.packs:
        print(json.dumps({'pack': os.path.basename(pack), **whole(pack, args.jobs or None)}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
