"""Canada's national building outlines (NRCan) for a pack: the buildings OSM lacks, and heights for those it has.

OSM knows about 9 million buildings in Canada, the national file 12.7 million, most of them taken from
LiDAR and all with a height. enrich() makes a copy of the source tiles in which

- a building that touches none of OSM's, and no road, is added as building=yes with its height; not one that
  stands more than half in OSM's water (a scan's echo off a pond, or a cottage where OSM's shore is rough);
- an outline that is nearly a rectangle is made one, as people draw them: the generator pitches no roof else;
- a building OSM has without a height or levels gets the height of the outline that covers it.

What OSM already says always wins; nothing goes back to OSM. A building is as old as its survey: one
pulled down since still stands here. With --canada-lidar the heights are left to the scan, which
sees the roof too.

Data: Natural Resources Canada, Automatically Extracted Buildings (optimized), Open Government Licence -
Canada. One 2.3 GB GeoParquet file on NRCan's server, of which only the box's own pieces are read.
Needs duckdb besides requirements-fast.txt.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time

import numpy as np

import canada_lidar as lidar

VERSION = 'canada-buildings-2'
FILE = ('https://ftp.maps.canada.ca/pub/nrcan_rncan/extraction/auto_building/auto_building_opti_2/'
        'auto_building_opti_2.parquet')
CREDIT = {'source': 'Natural Resources Canada', 'data': 'Automatically Extracted Buildings',
          'license': 'Open Government Licence - Canada',
          'url': 'https://open.canada.ca/data/en/dataset/7a5cda52-c7df-427f-9ced-26f19a8a64d6'}
SYNTHETIC = 7_000_000_000_000    # ids of what is added: over OSM's own, under canada_lidar's
LEAST = 20.0                     # m2: anything smaller is a garden shed or a scanned van
SMALL = 260.0                    # m2: a house, whose roof the generator pitches
COVERED = .5                     # share of an OSM building an outline must cover to lend its height
WET = .5                         # share of an outline in OSM's water from which it is left out
SQUARE = (.7, .85)               # share of its least rectangle a small outline must fill to become one
TRIES = 4


def require():
    """Say what is missing before the build starts, not in the middle of it."""
    from importlib.util import find_spec
    if find_spec('duckdb') is None:
        raise RuntimeError('the Canadian buildings need duckdb: .venv\\Scripts\\python.exe -m pip install duckdb')


def fetch(box, cache, source=FILE, emit=print, wait=time.sleep):
    """The outlines under a (w, s, e, n) box in degrees: [(polygon in degrees, height of its top), ...].
    The box's piece is kept in cache/canada for canada_lidar.EMPTY_DAYS, an older one while the server is down."""
    import duckdb
    import shapely
    w, s, e, n = map(float, box)
    folder = Path(cache) / 'canada'
    path = folder / f"buildings-{hashlib.sha256(json.dumps([VERSION, source, w, s, e, n]).encode()).hexdigest()[:12]}.parquet"
    with duckdb.connect() as db:
        db.execute("set memory_limit = '2GB'; set preserve_insertion_order = true")
        if not (path.exists() and time.time() - path.stat().st_mtime < lidar.EMPTY_DAYS * 86400):
            folder.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(f'.{os.getpid()}.part')
            emit('Canadian buildings: reading the national file')
            for attempt in range(1, TRIES + 1):
                try:
                    if '://' in source:
                        db.execute('install httpfs; load httpfs')
                    db.execute(f"""copy (select feature_id id, st_aswkb(geometry) shape, heightmax top from read_parquet('{source}')
                        where geometry_bbox.xmax >= {w} and geometry_bbox.xmin <= {e}
                          and geometry_bbox.ymax >= {s} and geometry_bbox.ymin <= {n} order by id)
                        to '{part.as_posix().replace("'", "''")}' (format parquet)""")
                    os.replace(part, path)
                    break
                except (duckdb.Error, OSError) as exc:
                    part.unlink(missing_ok=True)
                    if attempt < TRIES:
                        wait(2 ** attempt)
                    elif path.exists():
                        emit(f'Canadian buildings: the server does not answer, last time\'s piece is used ({exc})')
                    else:
                        raise RuntimeError(f'Canadian buildings: the national file did not answer ({exc}). '
                                           'Run the same command again later') from exc
        rows = db.execute(f"""select shape, top from read_parquet('{path.as_posix().replace("'", "''")}')""").fetchall()
    shapes = shapely.make_valid(shapely.from_wkb([bytes(r[0]) for r in rows]))
    return [(g, float(r[1] or 0)) for g, r in zip(shapes, rows, strict=True) if g.geom_type == 'Polygon']


def height_tags(top, area):
    """`height` is the walls' and the roof stands on it (canada_lidar.height_tags): on a house the
    ridge comes out at the measured top, how much of it is roof is a guess."""
    if not 2 <= top <= 400:
        return {}
    if area >= SMALL:
        return {'height': f'{top:.1f}'}
    rise = min(2.0, top * .3)
    return {'height': f'{max(2.2, top - rise):.1f}', 'roof:height': f'{rise:.1f}'}


def squared(shape):
    """A house's outline (metres) as a rectangle of the same area where a notch or two is all it lacks, else None."""
    import shapely
    if len(shape.interiors) or shape.area >= SMALL:
        return None
    least = shape.minimum_rotated_rectangle
    share = shape.area / least.area if least.area else 0
    if not SQUARE[0] <= share < SQUARE[1]:
        return None
    middle, by = shapely.get_coordinates(least.centroid)[0], share ** .5
    return shapely.transform(least, lambda p: middle + (p - middle) * by)


def plan(tiles, outlines, heights=True):
    """(tag updates {(kind, id): tags}, new buildings [([(lon, lat), ...], tags)], counts)."""
    import shapely
    from pyproj import Transformer
    to = Transformer.from_crs(4326, 3979, always_xy=True)
    index = json.loads((Path(tiles) / 'index.json').read_text(encoding='utf-8'))
    flat = shapely.transform([g for g, _ in outlines], lambda p: np.c_[to.transform(*p.T)]) if outlines else np.array([])
    tree, area = shapely.STRtree(flat), shapely.area(flat)
    taken, lent, seen = area < LEAST, {}, set()
    small, walls, lines, waters = int(taken.sum()), [], [], []
    for tile in index['tiles'].values():
        buildings, _, _, roads, water = lidar._read(Path(tiles) / tile['file'], to)
        seen.update(buildings)
        walls += [polygon for _, polygon in buildings.values()]
        lines += [line for line, _ in roads.values()]
        waters += water
        for (key, (tags, polygon)) in buildings.items():
            near = tree.query(polygon, predicate='intersects')
            taken[near] = True
            if not heights or key in lent or not len(near):
                continue
            shared = shapely.area(shapely.intersection(flat[near], polygon))
            best = int(shared.argmax())
            if shared[best] >= COVERED * polygon.area and not (
                    {'height', 'building:levels', 'min_height'} & tags.keys() or tags.get('building') == 'roof'):
                found = height_tags(outlines[near[best]][1], polygon.area)
                if found:
                    lent[key] = {k: v for k, v in found.items() if k not in tags}
        if roads:                                      # no house on the asphalt: a covered bridge, a lorry, an old plot
            taken[np.unique(tree.query([line for line, _ in roads.values()], predicate='dwithin', distance=1.0)[1])] = True
    dry = shapely.STRtree(waters)

    def wet(k):
        # (the whole of the water at once: a pond on a seam is in both tiles)
        near = [waters[j] for j in dry.query(flat[k], predicate='intersects')]
        return bool(near) and shapely.area(shapely.intersection(flat[k], shapely.union_all(near))) > WET * area[k]

    built, paved = shapely.STRtree(walls), shapely.STRtree(lines)
    new, drowned = [], 0
    left, bottom, right, top = index['package_box']
    order = np.argsort(-area, kind='stable')
    stands = np.zeros(len(flat), bool)
    for k in order:
        if taken[k]:
            continue
        # two surveys of one house: the larger outline stays
        if any(stands[j] and shapely.area(shapely.intersection(flat[k], flat[j])) > .1 * area[k]
               for j in tree.query(flat[k], predicate='intersects') if j != k):
            continue
        shape, height = outlines[k]
        middle = shape.centroid
        if not (left <= middle.x <= right and bottom <= middle.y <= top):
            continue
        if wet(k):
            drowned += 1
            continue
        stands[k] = True
        plain = squared(flat[k])
        if plain is not None and not len(built.query(plain, predicate='intersects')) and not len(paved.query(plain, predicate='dwithin', distance=1.0)):
            shape = shapely.transform(plain, lambda p: np.c_[to.transform(*p.T, direction='INVERSE')])
        new.append((list(shape.exterior.coords)[:-1],
                    {'building': 'yes', 'source': 'NRCan', **(height_tags(height, area[k]) if heights else {})}))
    return lent, new, {'outlines': len(outlines), 'known': len(seen), 'added': len(new), 'heights': len(lent), 'tiny': small, 'wet': drowned}


def enrich(tiles, cache, emit=print, heights=True, source=FILE):
    """The source tiles directory with the national buildings joined on, built once next to tiles."""
    require()
    tiles = Path(tiles)
    index = json.loads((tiles / 'index.json').read_text(encoding='utf-8'))
    outlines = fetch(index['package_box'], cache, source, emit)
    import shapely
    digest = hashlib.sha256((VERSION + str(heights) + json.dumps(index['tiles'], sort_keys=True)).encode()
                            + b''.join(shapely.to_wkb([g for g, _ in outlines])) + str([h for _, h in outlines]).encode()).hexdigest()[:8]
    out = tiles.with_name(f'{tiles.name}-buildings-{digest}')
    if (out / 'index.json').is_file():
        emit(f'Canadian buildings: reusing {out.name}')
        return out
    updates, new, counts = plan(tiles, outlines, heights)
    emit('Canadian buildings: {added} added to the {known} OSM has, {heights} of those got a height'.format(**counts))
    ident, rings = SYNTHETIC, []
    for ring, tags in new:
        nodes = []
        for lon, lat in ring:
            ident += 1
            nodes.append((ident, lon, lat))
        ident += 1
        rings.append((ident, nodes, tags))
    work = out.with_name(out.name + '.part')
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    for tile in index['tiles'].values():
        w, s, e, n = tile['coverage']
        dst = work / tile['file']
        tile.update(lidar._write_tile(tiles / tile['file'], dst, updates, [],
                                      [r for r in rings if any(w <= p[1] <= e and s <= p[2] <= n for p in r[1])]),
                    bytes=dst.stat().st_size, sha256=hashlib.sha256(dst.read_bytes()).hexdigest())
    index['national_buildings'] = {'version': VERSION, **counts,
                                   'attribution': f"{CREDIT['source']}, {CREDIT['data']} ({CREDIT['license']})"}
    (work / 'index.json').write_text(json.dumps(index, indent=1), encoding='utf-8')
    if out.exists():
        shutil.rmtree(out)
    import sysmem
    sysmem.replace_dir(work, out)
    return out


def credit(index):
    """CREDIT where the tiles hold the national buildings, else None."""
    found = index.get('national_buildings') or {}
    return CREDIT if found.get('added') or found.get('heights') else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('tiles', type=Path, help='source tiles directory (osm_tiles index.json)')
    parser.add_argument('--cache', type=Path, required=True, help='where the national file\'s pieces are kept')
    a = parser.parse_args()
    started = time.time()
    print(enrich(a.tiles, a.cache), f'{time.time() - started:.0f} s')


if __name__ == '__main__':
    main()
