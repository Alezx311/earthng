"""Canada's level crossings with the gates and lights they have, from Transport Canada's Grade Crossings Inventory.

OSM maps nearly every crossing and says at few what stands there; the inventory lists 24,852 with their protection.
enrich() makes a copy of the source tiles in which a crossing gets crossing:barrier and crossing:light from the
listed one it lies by. What OSM says itself stays. A node where a road and a railway meet and nobody tagged is
tagged railway=level_crossing when the inventory lists one there. generator.lua (SIGNS.railGear) draws them.

A listed place lies some 5 to 15 m from the crossing, so the two are paired: a crossing takes the nearest listed
one within NEAR that has no nearer crossing on another road. The tracks of one crossing, and the two carriageways
of one street, share theirs; a highway's carriageways, farther apart, by its name or number (TWIN).

Data: Transport Canada, Grade Crossings Inventory, Open Government Licence - Canada; a pack built with it credits it.
"""
import argparse
import csv
import hashlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import shutil
import time
import urllib.request

VERSION = 'canada-crossings-2'
YEAR = 2023
AGENT = 'EarthNG/0.1 (+https://github.com/Alezx311/earthng)'
URL = ('https://open.canada.ca/data/dataset/d0f54727-6c0b-4e5a-aa04-ea1463cf9f4c/resource/'
       'a53fda5b-134f-449d-a639-9b896065fc21/download/en-grade-crossing-inventory-2023-update.csv')
CREDIT = {'source': 'Transport Canada', 'data': f'Grade Crossings Inventory {YEAR}',
          'license': 'Open Government Licence - Canada',
          'url': 'https://open.canada.ca/data/en/dataset/d0f54727-6c0b-4e5a-aa04-ea1463cf9f4c'}
GEAR = {'Passive': {'crossing:barrier': 'no', 'crossing:light': 'no'},
        'Active - FLB': {'crossing:barrier': 'no', 'crossing:light': 'yes'},          # flashing lights and bell
        'Active - FLBG': {'crossing:barrier': 'half', 'crossing:light': 'yes'}}       # and gates
NEAR = 50.0            # m from a crossing to its listed place
OTHER = 20.0           # m a private crossing on a public road (or the other way) counts as farther
APART = 40.0           # m between the tracks, or the carriageways, of one crossing
TWIN = 110.0           # m between the carriageways of a divided highway: one listed place for both
RAILS = ('rail', 'light_rail', 'narrow_gauge')
PUBLIC = {k + end for k in ('motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential',
                            'living_street') for end in ('', '_link')}
NAME = 70              # letters kept of the source's name: a region's id, made of it, has 96 (build_country.ID)
TRIES = 4


def _open(url):
    import tls
    request = urllib.request.Request(url, headers={'User-Agent': AGENT})
    with urllib.request.urlopen(request, timeout=90, context=tls.context()) as response:
        return response.read()


def _rows(data):
    rows = list(csv.DictReader(io.StringIO(data.decode('utf-8-sig', errors='replace'))))
    if len(rows) < 1000 or not {'Latitude', 'Longitude', 'Access', 'Protection'} <= set(rows[0]):
        raise ValueError('not the crossing inventory')
    return rows


def fetch(cache, emit=print, opener=_open, wait=time.sleep):
    """The inventory's rows, from the copy kept in cache or downloaded (4 MB)."""
    path = Path(cache) / 'canada' / f'crossings-{YEAR}.csv'
    if path.is_file():
        return _rows(path.read_bytes())
    for attempt in range(1, TRIES + 1):
        try:
            data = opener(URL)
            rows = _rows(data)
            break
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if attempt == TRIES:
                raise RuntimeError(f'Canadian crossings: the inventory did not answer ({exc}). Run the same command again later') from exc
            wait(2 ** attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f'.{os.getpid()}.part')
    part.write_bytes(data)
    os.replace(part, path)
    emit(f'Canadian crossings: {len(rows)} in the inventory of {YEAR}')
    return rows


def listed(rows, box):
    """[(lon, lat, public, gear)] of the rows in box (W, S, E, N) whose place and protection are known."""
    out = []
    for row in rows:
        try:
            lon, lat = float(row['Longitude']), float(row['Latitude'])
        except ValueError:
            continue
        if row['Protection'] in GEAR and box[0] <= lon <= box[2] and box[1] <= lat <= box[3]:
            out.append((lon, lat, row['Access'] == 'Public', GEAR[row['Protection']]))
    return out


def _on_ground(tags):
    return tags.get('bridge', 'no') == 'no' and tags.get('tunnel', 'no') == 'no'


def _oneway(tags):
    """1 or -1 where the way is for one direction, along it or against it, else 0."""
    said = tags.get('oneway', '')
    return -1 if said == '-1' else int(said in ('yes', 'true', '1') or (said == '' and tags['highway'] == 'motorway'))


def _twins(a, b):
    """Are two crossings on the two carriageways of one road: one name or number, and opposite ways?"""
    if not a.get('way') or not b.get('way') or not {v for v in a['roads'] & b['roads'] if isinstance(v, str)}:
        return False
    (ax, ay), (bx, by) = a['way'], b['way']
    return ax * bx + ay * by < -.7 * math.hypot(ax, ay) * math.hypot(bx, by)


def crossings(tiles, index):
    """{node id: {lon, lat, public, roads, tags, way}}: every node a drivable road and a railway share on the ground.
    roads: what tells its road, the ways' ids and names. way: where a one-way road goes,
    (east, north), else None. The road can be in one tile and the railway in the next."""
    from osmium_compat import osmium
    import fast_sources
    paths, rails, found = [str(Path(tiles) / tile['file']) for tile in index['tiles'].values()], set(), {}
    for path in paths:
        for way in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter('railway')):
            if way.tags.get('railway') in RAILS and _on_ground(way.tags):
                rails.update(n.ref for n in way.nodes)
    for path in paths if rails else ():
        met, sides = {}, {}
        for way in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter('highway')):
            shared = [n.ref for n in way.nodes if n.ref in rails]
            if not shared or not _on_ground(way.tags) or way.tags['highway'].removesuffix('_link') not in fast_sources.DRIVABLE:
                continue
            refs, one = [n.ref for n in way.nodes], _oneway(way.tags)
            for ref in shared:
                if one:
                    k = refs.index(ref)
                    sides[ref] = (refs[max(0, k - 1)], refs[min(len(refs) - 1, k + 1)])[::one]
                node = met.setdefault(ref, {'public': False, 'roads': set()})
                node['public'] |= way.tags['highway'] in PUBLIC
                node['roads'] |= {way.id} | {v for v in (way.tags.get('name'), way.tags.get('ref')) if v}
        spots = {}
        for node in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(set(met).union(*sides.values()))):
            spots[node.id] = node.location.lon, node.location.lat
            if node.id not in met:
                continue
            at = met[node.id]
            at.update(lon=node.location.lon, lat=node.location.lat, tags=dict(node.tags))
            if node.id in found:
                at['roads'] |= found[node.id]['roads']
                at['public'] |= found[node.id]['public']
            found[node.id] = at
        for ref, at in met.items():
            a, b = (spots.get(k) for k in sides.get(ref, (None, None)))
            at['way'] = a and b and ((b[0] - a[0]) * math.cos(math.radians(a[1])), b[1] - a[1]) or None
    return found


def plan(nodes, places):
    """{node id: tags to add} for the crossings (crossings()) that have a listed place (listed())."""
    import numpy as np
    import shapely
    if not nodes or not places:
        return {}
    ids = sorted(nodes)
    lat = np.radians(np.mean([p[1] for p in places]))
    scale = np.array([111320 * np.cos(lat), 111132])
    here = np.array([(nodes[i]['lon'], nodes[i]['lat']) for i in ids]) * scale
    there = np.array([p[:2] for p in places]) * scale
    best_place, best_node = {}, {}             # by the distance, an odd pair of public and private set back
    near = shapely.STRtree(shapely.points(there)).query(shapely.points(here), predicate='dwithin', distance=NEAR)
    for a, b in near.T.tolist():
        cost = float(np.hypot(*(here[a] - there[b]))) + OTHER * (nodes[ids[a]]['public'] != places[b][2])
        best_place[a] = min(best_place.get(a, (cost, b)), (cost, b))
        best_node[b] = min(best_node.get(b, (cost, a)), (cost, a))
    pairs = {}
    for a, (_, b) in best_place.items():
        own = best_node[b][1]
        if own == a or (nodes[ids[a]]['roads'] & nodes[ids[own]]['roads'] and np.hypot(*(here[a] - here[own])) <= APART):
            pairs[a] = b
    tree, own = shapely.STRtree(shapely.points(here)), dict(pairs)
    for a, i in enumerate(ids):
        if a not in own and nodes[i].get('way'):
            twins = [(float(np.hypot(*(here[a] - here[k]))), k) for k in
                     tree.query(shapely.Point(here[a]), predicate='dwithin', distance=TWIN).tolist()
                     if k in own and _twins(nodes[i], nodes[ids[k]])]
            if twins:
                pairs[a] = own[min(twins)[1]]
    out = {}
    for a, b in pairs.items():
        tags = nodes[ids[a]]['tags']
        add = {k: v for k, v in places[b][3].items() if k not in tags}
        if 'railway' not in tags:
            add['railway'] = 'level_crossing'
        if add:
            out[ids[a]] = add
    return out


def _write_tile(src, dst, updates):
    from osmium_compat import osmium
    part = Path(str(dst) + '.part')
    part.unlink(missing_ok=True)
    writer = osmium.SimpleWriter(osmium.io.File(str(part), 'pbf'))
    try:
        for obj in osmium.FileProcessor(str(src)):
            kind = obj.type_str()
            if kind == 'n' and obj.id in updates:
                obj = obj.replace(tags={**dict(obj.tags), **updates[obj.id]})
            {'n': writer.add_node, 'w': writer.add_way, 'r': writer.add_relation}[kind](obj)
    finally:
        writer.close()
    part.replace(dst)


def enrich(tiles, cache, emit=print, opener=_open):
    """The source tiles directory with the inventory's gates and lights joined on, built once next to tiles."""
    tiles = Path(tiles)
    index = json.loads((tiles / 'index.json').read_text(encoding='utf-8'))
    places = listed(fetch(cache, emit, opener), index['package_box'])
    digest = hashlib.sha256((VERSION + json.dumps([YEAR, tiles.name, index['tiles'], places], sort_keys=True)).encode()).hexdigest()[:8]
    out = tiles.with_name(f'{tiles.name[:NAME]}-crossings-{digest}')       # the digest has the whole name
    if (out / 'index.json').is_file():
        emit(f'Canadian crossings: reusing {out.name}')
        return out
    nodes = crossings(tiles, index)
    updates = plan(nodes, places)
    gear = [updates[i].get('crossing:barrier') == 'half' for i in updates], [updates[i].get('crossing:light') == 'yes' for i in updates]
    counts = {'known': len(nodes), 'told': len(updates), 'gates': sum(gear[0]), 'lights': sum(gear[1])}
    emit('Canadian crossings: {told} of the {known} places where a road crosses a railway told by the inventory, '
         '{lights} with lights, {gates} of those with gates'.format(**counts))
    work = out.with_name(out.name + '.part')
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(tiles, work)
    for tile in index['tiles'].values():
        dst = work / tile['file']
        _write_tile(tiles / tile['file'], dst, updates)
        tile.update(bytes=dst.stat().st_size, sha256=hashlib.sha256(dst.read_bytes()).hexdigest())
    index['crossing_inventory'] = {'version': VERSION, 'year': YEAR, **counts,
                                   'attribution': f"{CREDIT['source']}, {CREDIT['data']} ({CREDIT['license']})"}
    (work / 'index.json').write_text(json.dumps(index, indent=1), encoding='utf-8')
    if out.exists():
        shutil.rmtree(out)
    import sysmem
    sysmem.replace_dir(work, out)
    return out


def credit(index):
    """CREDIT where the tiles hold what the inventory says, else None."""
    return CREDIT if (index.get('crossing_inventory') or {}).get('told') else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('tiles', type=Path, help='source tiles directory (osm_tiles index.json)')
    parser.add_argument('--cache', type=Path, required=True, help='where the inventory is kept')
    a = parser.parse_args()
    started = time.time()
    print(enrich(a.tiles, a.cache), f'{time.time() - started:.0f} s')


if __name__ == '__main__':
    main()
