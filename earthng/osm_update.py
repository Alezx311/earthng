"""Update a square from OpenStreetMap: the map's changes since the pack was built, as a layer of edits.

The buildings of the box are read from the installed pack (pack_read.py) and from the live map
(an Overpass query, or a saved answer with --osm). What differs becomes edits of the layer
earthng-edits-v1 the game applies like any other:
  - tags of the look (levels, height, roof, walls, name...) -> tag
  - an outline moved or redrawn by more than a metre -> shape
  - a building new on the map -> add
  - a building gone from the map -> hide
Roads wait for the pack's way ids (a road's number is the pack build's own; edits find a road by
its end nodes). The pack itself is not changed.

python earthng/osm_update.py PACK.zip LAT0 LON0 LAT1 LON1 [--out LAYER.json] [--osm ANSWER.json]
"""
import argparse
import json
import math
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date
from pathlib import Path

import pack_edits
import pack_read

# the public Overpass servers, tried in turn (one is often busy)
OVERPASS = ('https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter',
            'https://overpass.private.coffee/api/interpreter')
AGENT = 'EarthNG pack editor'
# the tags of a building's look the generator reads (and a name or a shop it shows)
LOOK = ('building', 'building:levels', 'building:min_level', 'height', 'min_height', 'roof:shape', 'roof:levels',
        'roof:height', 'roof:colour', 'roof:material', 'roof:direction', 'building:material', 'building:colour',
        'building:part', 'name', 'shop', 'amenity', 'addr:housenumber', 'addr:street')
# a road's tags compared with the map's (a pack built with e2r_way finds its way)
ROAD_LOOK = ('highway', 'name', 'ref', 'lanes', 'surface', 'smoothness', 'maxspeed', 'oneway', 'lit', 'width',
             'bridge', 'tunnel', 'layer', 'junction', 'service', 'tracktype')
MOVED = 1.0       # metres: an outline whose points moved by more is drawn again


def query(lat0, lon0, lat1, lon1):
    s, n = sorted((lat0, lat1))
    w, e = sorted((lon0, lon1))
    box = f'{s:.6f},{w:.6f},{n:.6f},{e:.6f}'
    return (f'[out:json][timeout:90];(way["building"]({box});relation["building"]["type"="multipolygon"]({box});'
            f'way["building:part"]({box});relation["building:part"]["type"="multipolygon"]({box});'
            f'way["highway"]({box}););out tags geom;')


def fetch(text, urls=OVERPASS, waits=(0, 5, 15)):
    data = urllib.parse.urlencode({'data': text}).encode()
    last = None
    # (a busy server answers 502 at once and asks for a back-off: three rounds, 5 then 15 s apart)
    for wait in waits:
        time.sleep(wait)
        for url in urls:
            req = urllib.request.Request(url, data=data, headers={'User-Agent': AGENT})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.loads(r.read().decode('utf8'))
            except (OSError, ValueError) as exc:
                last = exc
    raise RuntimeError(f'no Overpass server answered: {last}')


def outer(element):
    """The outer ring of a way or a multipolygon relation (its first outer member), [lat, lon] points."""
    if element['type'] == 'way':
        return [[p['lat'], p['lon']] for p in element.get('geometry') or []]
    for role in ('outer', ''):
        for m in element.get('members') or []:
            if m.get('role') == role and m.get('geometry'):
                return [[p['lat'], p['lon']] for p in m['geometry'] if p]
    return []


def area_id(element):
    """The pack's id of a building's area (osmium): 2 x way id, 2 x relation id + 1."""
    return 2 * element['id'] + (1 if element['type'] == 'relation' else 0)


def open_ring(ring):
    if len(ring) > 1 and ring[0][0] == ring[-1][0] and ring[0][1] == ring[-1][1]:
        return ring[:-1]
    return ring


def target(f):
    lats = [p[0] for p in f['geo']]
    lons = [p[1] for p in f['geo']]
    return {'kind': 'buildings', 'id': f['id'], 'at': f['at'], 'box': [min(lats), min(lons), max(lats), max(lons)]}


def moved(pack_xy, osm_xy):
    """The largest distance from a point of either outline to the nearest point of the other (m)."""
    def far(a, b):
        return max(min(math.hypot(p[0] - q[0], p[1] - q[1]) for q in b) for p in a)
    if not pack_xy or not osm_xy:
        return math.inf
    return max(far(pack_xy, osm_xy), far(osm_xy, pack_xy))


def road_target(f):
    """An edit's target for a pack road: its end nodes, its OSM way, its ends (edits.lua targetOf)."""
    geo = f['geo']
    lats = [p[0] for p in geo]
    lons = [p[1] for p in geo]
    t = {'kind': 'roads', 'nodes': [str(f['nodes'][0]), str(f['nodes'][-1])], 'at': f['at'],
         'box': [min(lats), min(lons), max(lats), max(lons)], 'ends': [list(geo[0]), list(geo[-1])]}
    if str((f.get('tags') or {}).get('e2r_way', '')).isdigit():
        t['way'] = str(f['tags']['e2r_way'])
    return t


def road_diff(found, answer, stats):
    """Tag edits for the pack's roads whose OSM way (e2r_way) has other tags on the map now. Roads of
    a pack built before e2r_way are counted as roads_unknown. New and removed roads are not
    handled here: a new road needs its junctions (Draw a road in the game)."""
    ways = {}
    for el in answer.get('elements', ()):
        if el.get('type') == 'way' and 'highway' in (el.get('tags') or {}):
            ways[str(el['id'])] = el['tags']
    edits = []
    for f in found['features'].get('roads', ()):
        tags = f.get('tags') or {}
        way = str(tags.get('e2r_way', ''))
        if not way:
            stats['roads_unknown'] = stats.get('roads_unknown', 0) + 1
            continue
        osm = ways.get(way)
        if osm is None or not f.get('nodes'):
            continue
        put = {k: osm[k] for k in ROAD_LOOK if k in osm and tags.get(k) != osm[k]}
        gone = sorted(k for k in ROAD_LOOK if k in tags and k not in osm and k != 'highway')
        if put or gone:
            e = {'id': new_id(), 'op': 'tag', 'target': road_target(f)}
            if put:
                e['set'] = put
            if gone:
                e['unset'] = gone
            edits.append(e)
            stats['road_tag'] = stats.get('road_tag', 0) + 1
        else:
            stats['road_same'] = stats.get('road_same', 0) + 1
    return edits


def look(tags):
    return {k: v for k, v in (tags or {}).items() if k in LOOK}


def new_id():
    return str(uuid.uuid4())


def diff(found, answer, box):
    """The edits from the pack's buildings (pack_read.features_in) to the map's (Overpass json)."""
    region = found['frame']
    lat0, lon0, lat1, lon1 = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
    pack = {}
    for f in found['features'].get('buildings', ()):
        aid, _, part = str(f['id']).partition(':')
        if part == '0':
            pack[aid] = f
    edits, seen = [], set()
    stats = {'tag': 0, 'shape': 0, 'add': 0, 'hide': 0, 'same': 0}
    for el in answer.get('elements', ()):
        t = el.get('tags') or {}
        if el.get('type') not in ('way', 'relation') or not ('building' in t or 'building:part' in t):
            continue
        aid = str(area_id(el))
        seen.add(aid)
        ring = open_ring(outer(el))
        if len(ring) < 3:
            continue
        tags = look(el['tags'])
        f = pack.get(aid)
        if not f:
            la, lo = pack_read.middle(ring)
            if lat0 <= la <= lat1 and lon0 <= lo <= lon1:
                edits.append({'id': new_id(), 'op': 'add', 'kind': 'buildings', 'tags': tags, 'ring': ring,
                              'note': f'OSM {el["type"]} {el["id"]}'})
                stats['add'] += 1
            continue
        had = look(f.get('tags'))
        put = {k: v for k, v in tags.items() if had.get(k) != v}
        # (the pack gives a building:part a building tag of its own: not a tag the map lost)
        gone = sorted(k for k in had if k not in tags and not (k == 'building' and 'building:part' in tags))
        changed = False
        if put or gone:
            e = {'id': new_id(), 'op': 'tag', 'target': target(f)}
            if put:
                e['set'] = put
            if gone:
                e['unset'] = gone
            edits.append(e)
            stats['tag'] += 1
            changed = True
        pack_xy = [p[:2] for p in open_ring(f['rings'][0])]
        osm_xy = [region.to_frame(p[0], p[1]) for p in ring]
        if moved(pack_xy, osm_xy) > MOVED:
            edits.append({'id': new_id(), 'op': 'shape', 'target': target(f), 'ring': ring})
            stats['shape'] += 1
            changed = True
        if not changed:
            stats['same'] += 1
    for aid, f in pack.items():
        if aid not in seen:
            edits.append({'id': new_id(), 'op': 'hide', 'target': target(f), 'note': 'not on the map any more'})
            stats['hide'] += 1
    return edits, stats


def update(pack, box, answer=None):
    """The layer (earthng-edits-v1) and its counts for the box [lat0, lon0, lat1, lon1]."""
    found = pack_read.features_in(pack, *box, kinds=('buildings', 'roads'))
    if answer is None:
        answer = fetch(query(*box))
    edits, stats = diff(found, answer, box)
    edits += road_diff(found, answer, stats)
    doc = {'schema': pack_edits.SCHEMA, 'title': f'OSM update {date.today().isoformat()}', 'edits': edits}
    pack_edits.check(doc)
    return doc, stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pack')
    ap.add_argument('box', nargs=4, type=float, metavar=('LAT0', 'LON0', 'LAT1', 'LON1'))
    ap.add_argument('--out', help='the layer file (default: osm-update-<date>.json here)')
    ap.add_argument('--osm', help='a saved Overpass answer instead of asking the live map')
    a = ap.parse_args(argv)
    answer = json.loads(Path(a.osm).read_text(encoding='utf8')) if a.osm else None
    t = time.time()
    doc, stats = update(a.pack, a.box, answer)
    out = Path(a.out or f'osm-update-{date.today().strftime("%Y%m%d")}.json')
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf8')
    print(json.dumps({'out': str(out), 'edits': len(doc['edits']), **stats, 'seconds': round(time.time() - t, 1)}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
