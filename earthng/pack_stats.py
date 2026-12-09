"""What a pack holds, counted: the numbers the site shows beside a published country.

A pack keeps every feature whole in each cell whose padded box it touches (build_country.compile_cell),
so a plain count of what the cells hold says a road or a house several times. Here a feature belongs
to one cell only, the one its first vertex lies in; that cell is always in some pack, so adding the
numbers of regions and of countries stays honest.

    cells       cells of the region, the open sea among them
    area_km2    cells with a road or a building in them: open sea, and land nobody mapped a track
                on, do not count as covered ground
    roads, road_km   ways a car or a walker can take, and their length
    buildings, junctions, areas, lines
    points      everything that stands in one place: trees, benches, signs, shops, crossings
    trees, places    of the points: mapped trees; named places and points of interest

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

KEYS = ('cells', 'area_km2', 'roads', 'road_km', 'buildings', 'junctions', 'areas', 'lines', 'points',
        'trees', 'places')
BLOCK = re.compile(r'earthng/countries/[^/]+/regions/([^/]+)/blocks/-?\d+_-?\d+\.bin\Z')
MANIFEST = re.compile(r'earthng/countries/[^/]+/regions/([^/]+)/manifest\.json\Z')
PLACES = (b'poi', b'pin')


def empty():
    return dict.fromkeys(KEYS, 0)


def add(total, part):
    for key in KEYS:
        total[key] = total.get(key, 0) + part.get(key, 0)
    return total


def rounded(stats):
    return {key: round(stats[key], 1) if key in ('road_km', 'area_km2') else int(stats[key]) for key in KEYS}


def count_cell(data, at, end, size):
    """The numbers of one cell of a block; `size` is the cell's side in metres."""
    data, at, end = fmt._v2_cell(data, at, end)
    reader = fmt._Reader(data, at, end)
    tree, places = -1, set()
    for index in range(reader.u()):
        n = reader.u()
        word = bytes(data[reader.at:reader.at + n])
        if word == b'tree':
            tree = index
        elif word in PLACES:
            places.add(index)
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
    i = 2 + v[0] * v[1]
    held = 0
    count = v[i]; i += 1
    held += count
    for _ in range(count):                      # id, width, tags, nodes, points
        j = i + 2
        j += 1 + 2 * v[j]
        j += 1 + v[j]
        n = v[j]; j += 1
        if n and mine(j):
            out['roads'] += 1
            if n > 1:
                steps = values[j + 3:j + 3 * n].reshape(-1, 3)[:, :2]
                steps = (steps >> 1) ^ -(steps & 1)
                out['road_km'] += float(np.hypot(steps[:, 0], steps[:, 1]).sum()) / fmt.SCALE / 1000
        i = j + 3 * n
    count = v[i]; i += 1
    held += count
    for _ in range(count):                      # id, height, rings
        first, i = rings(i + 2)
        if first is not None and mine(first):
            out['junctions'] += 1
    count = v[i]; i += 1
    held += count
    for _ in range(count):                      # id, kind, height, min height, tags, rings
        j = i + 4
        first, i = rings(j + 1 + 2 * v[j])
        if first is not None and mine(first):
            out['buildings'] += 1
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
        sizes = {}
        for name in names:
            found = MANIFEST.match(name)
            if found:
                sizes[found.group(1)] = float(json.loads(archive.read(name)).get('cellSize') or 1000)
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
