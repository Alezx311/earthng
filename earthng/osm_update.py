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


def refused(answer):
    """Why an Overpass answer is not the map of the square, or None. A query that ran out of time
    or memory answers 200 with a remark and the elements it had so far (often none): taken as the
    map, every building of the pack would be hidden as "gone"."""
    if not isinstance(answer, dict) or not isinstance(answer.get('elements'), list):
        return 'the answer is not Overpass JSON'
    if answer.get('remark'):
        return f'Overpass did not finish the query: {str(answer["remark"])[:200]}'
    if not answer['elements']:
        return 'Overpass answered with an empty map for this square'
    return None


def fetch(text, urls=OVERPASS, waits=(0, 5, 15), cancel=None, post=None):
    """The answer of the first Overpass server that gives a whole one. cancel: a threading.Event
    (Stop in the app): InterruptedError as soon as it is set, between the servers and in the waits."""
    data = urllib.parse.urlencode({'data': text}).encode()
    last = None

    def ask(url):
        req = urllib.request.Request(url, data=data, headers={'User-Agent': AGENT})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode('utf8'))
    post = post or ask
    # (a busy server answers 502 at once and asks for a back-off: three rounds, 5 then 15 s apart)
    for wait in waits:
        if cancel is not None:
            cancel.wait(wait)
        else:
            time.sleep(wait)
        for url in urls:
            if cancel is not None and cancel.is_set():
                raise InterruptedError('stopped')
            try:
                answer = post(url)
            except (OSError, ValueError) as exc:
                last = str(exc) or type(exc).__name__
                continue
            why = refused(answer)
            if why is None:
                return answer
            last = why
    raise RuntimeError(f'no Overpass server gave the map of the square: {last}')


def way_rings(ways):
    """Ways joined end to end into closed rings; None when some of them do not close."""
    left = [list(w) for w in ways if len(w) >= 2]
    rings = []
    while left:
        ring = left.pop(0)
        while ring[0] != ring[-1]:
            for i, w in enumerate(left):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                else:
                    continue
                del left[i]
                break
            else:
                return None
        if len(ring) < 4:
            return None
        rings.append(ring)
    return rings


def outers(element):
    """The outer rings of a way or a multipolygon relation, [lat, lon] points, each closed; None
    when the outer ways of the relation do not close (a member outside the answer, a broken
    relation). An outline drawn by several ways is joined: its first way alone is not the building."""
    if element['type'] == 'way':
        ring = [[p['lat'], p['lon']] for p in element.get('geometry') or [] if p]
        return [ring] if len(ring) >= 4 and ring[0] == ring[-1] else None
    members = [m for m in element.get('members') or [] if m.get('type', 'way') == 'way']
    ways = [m for m in members if m.get('role') == 'outer'] or [m for m in members if not m.get('role')]
    if not ways or any(not m.get('geometry') or any(not p for p in m['geometry']) for m in ways):
        return None
    return way_rings([[[p['lat'], p['lon']] for p in m['geometry']] for m in ways]) or None


def outer(element):
    """The outer ring of a way or a relation of one outline; [] when it has none or several."""
    rings = outers(element)
    return rings[0] if rings and len(rings) == 1 else []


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
        clean = pack_edits.clean_tags(osm)[0]         # (a value the game refuses is left as the pack has it)
        put = {k: clean[k] for k in ROAD_LOOK if k in clean and tags.get(k) != clean[k]}
        gone = sorted(k for k in ROAD_LOOK if k in tags and k not in osm and k != 'highway')
        if put or gone:
            e = {'id': new_id(), 'op': 'tag', 'target': road_target(f), 'note': NOTE}
            if put:
                e['set'] = put
            if gone:
                e['unset'] = gone
            if pack_edits.problem(e):
                stats['skipped'] = stats.get('skipped', 0) + 1
                continue
            edits.append(e)
            stats['road_tag'] = stats.get('road_tag', 0) + 1
        else:
            stats['road_same'] = stats.get('road_same', 0) + 1
    return edits


def look(tags):
    """The tags of the look, those the game would refuse (no value, over 255 bytes) left out."""
    return pack_edits.clean_tags({k: v for k, v in (tags or {}).items() if k in LOOK})[0]


# what the pack build writes into a building's tags itself (fast_sources.link_parts): a part takes
# these from the building it stands in, so the map's part never had them
PART_TAGS = ('building', 'building:material', 'building:cladding', 'building:colour', 'historic', 'amenity')


def lost(had, tags, pack_tags):
    """The look tags of a pack building that the map has no more. Not the ones the pack build gave
    it: a part's tags of its building, and the height of a building that holds parts in the air
    (given when the map has neither a height nor levels)."""
    keep = set()
    if pack_tags.get('e2r_part') or pack_tags.get('e2r_of') or 'building:part' in tags:
        keep.update(PART_TAGS)
    if 'height' not in tags and 'building:levels' not in tags:
        keep.add('height')
    return sorted(k for k in had if k not in tags and k not in keep)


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
    stats = {'tag': 0, 'shape': 0, 'add': 0, 'hide': 0, 'same': 0, 'skipped': 0}

    def put_edit(e, count):
        # (an edit the game would refuse - an outline of 3000 points, a block 40 km long - would
        # switch off the whole layer: left out and counted)
        if pack_edits.problem(e):
            stats['skipped'] += 1
            return False
        edits.append(e)
        stats[count] += 1
        return True

    for el in answer.get('elements', ()):
        t = el.get('tags') or {}
        if el.get('type') not in ('way', 'relation') or not ('building' in t or 'building:part' in t):
            continue
        aid = str(area_id(el))
        seen.add(aid)             # on the map, whatever its outline: never "gone"
        rings = outers(el)
        if not rings:
            stats['skipped'] += 1
            continue
        tags = look(el['tags'])
        f = pack.get(aid)
        if not f:
            for ring in rings:
                ring = open_ring(ring)
                la, lo = pack_read.middle(ring)
                if lat0 <= la <= lat1 and lon0 <= lo <= lon1:
                    put_edit({'id': new_id(), 'op': 'add', 'kind': 'buildings', 'tags': tags, 'ring': ring,
                              'note': f'OSM {el["type"]} {el["id"]}'}, 'add')
            continue
        had = look(f.get('tags'))
        put = {k: v for k, v in tags.items() if had.get(k) != v}
        gone = lost(had, t, f.get('tags') or {})
        changed = False
        if put or gone:
            e = {'id': new_id(), 'op': 'tag', 'target': target(f), 'note': NOTE}
            if put:
                e['set'] = put
            if gone:
                e['unset'] = gone
            changed = put_edit(e, 'tag')
        # (an outline of several rings: the pack keeps each as its own piece, not compared here)
        if len(rings) == 1:
            ring = open_ring(rings[0])
            pack_xy = [p[:2] for p in open_ring(f['rings'][0])]
            osm_xy = [region.to_frame(p[0], p[1]) for p in ring]
            if moved(pack_xy, osm_xy) > MOVED:
                changed = put_edit({'id': new_id(), 'op': 'shape', 'target': target(f), 'ring': ring, 'note': NOTE},
                                   'shape') or changed
        if not changed:
            stats['same'] += 1
    for aid, f in pack.items():
        if aid not in seen:
            put_edit({'id': new_id(), 'op': 'hide', 'target': target(f), 'note': GONE}, 'hide')
    return edits, stats


NOTE = 'OSM update'
GONE = 'not on the map any more'


def place_of(e):
    """Where an edit lies, [lat, lon], or None."""
    t = e.get('target')
    if isinstance(t, dict) and t.get('at'):
        return t['at']
    for key in ('ring', 'line', 'area'):
        if e.get(key):
            return list(pack_read.middle(e[key]))
    return e.get('pos') or e.get('at')


def target_key(e):
    t = e.get('target')
    if not isinstance(t, dict):
        return None
    return (e.get('op'), t.get('kind'), t.get('id'), tuple(t.get('nodes') or ()))


def merge(old, new, box):
    """The layer of earlier updates with a new square's edits: an edit an update made inside the
    square is made again (dropped, the new ones stand for it), an edit of the same target gives
    way to the new one; every other square's edits, and the player's own, stay."""
    lat0, lon0, lat1, lon1 = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
    again = {target_key(e) for e in new} - {None}
    keep = []
    for e in old:
        note = str(e.get('note') or '')
        made_here = note == NOTE or note == GONE or note.startswith('OSM way ') or note.startswith('OSM relation ')
        at = place_of(e)
        inside = bool(at) and lat0 <= at[0] <= lat1 and lon0 <= at[1] <= lon1
        if (made_here and inside) or target_key(e) in again:
            continue
        keep.append(e)
    return keep + list(new)


def update(pack, box, answer=None, cancel=None):
    """The layer (earthng-edits-v1) and its counts for the box [lat0, lon0, lat1, lon1]. An answer
    that is not the whole map of the square (refused) is an error, never "all of it is gone"."""
    # (the pack's zip is closed before the map is asked: held open, the pack could not be written
    # anew by a bake, and an error would keep it open until the collector came round)
    reader = pack if isinstance(pack, pack_read.PackReader) else pack_read.PackReader(pack)
    try:
        found = pack_read.features_in(reader, *box, kinds=('buildings', 'roads'))
    finally:
        if reader is not pack:
            reader.zip.close()
    if answer is None:
        answer = fetch(query(*box), cancel=cancel)
    why = refused(answer)
    if why:
        raise ValueError(f'{why}: nothing was changed. Try again later or take a smaller square.')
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
