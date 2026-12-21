"""The area's .osm.pbf with what the photo and the models say, as OSM tags the generator reads.

    python research/pryluzhna/enrich.py out/pryluzhna [--no-trees] [--no-roofs] [--no-new]

Inputs in the folder: area.osm.pbf, roofs.json (roofs.py), roofs-vlm.json (vlm_roofs.py on the
server), trees.json (trees.py). Writes enriched.osm.pbf and enrich.json (what changed, counts).

- roofs: an OSM building of up to three floors whose crop the model says holds a roof gets
  roof:shape, roof:material and roof:colour where OSM has none (OSM's own tags win);
- new buildings: a Microsoft ML outline that no OSM outline covers and the model calls a
  building becomes a way with building=<kind>, building:levels and the roof tags;
- trees: every canopy top of trees.json becomes natural=tree with height (Meta's canopy map).
Every derived tag set also carries source:e2r=<what> so the pack can tell them apart.
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'earthng'))
from osmium_compat import osmium  # noqa: E402

NEW_ID = 10 ** 11
MATERIAL = {'metal_tile': 'metal', 'corrugated_metal': 'metal', 'asbestos_slate': 'eternit', 'clay_tile': 'roof_tiles',
            'bitumen_shingle': 'shingle', 'roofing_felt': 'tar_paper', 'concrete': 'concrete', 'glass': 'glass', 'gravel': 'gravel'}
# the generator's roof colours (BLD.colour): red, brown, green, grey, white, silver
COLOUR = {'red': 'red', 'brown': 'brown', 'green': 'green', 'grey': 'grey', 'dark_grey': 'grey', 'blue': 'blue',
          'white': 'white', 'black': 'grey', 'silver': 'silver', 'beige': 'white'}
KIND = {'house': 'house', 'garage': 'garage', 'shed': 'shed', 'apartments': 'apartments', 'shop': 'retail', 'school': 'school',
        'industrial': 'industrial', 'greenhouse': 'greenhouse', 'kiosk': 'kiosk', 'church': 'church', 'other': 'yes'}


def colour_of_lab(lab):
    """A roof's colour name from the photo's median: the model's word is checked against it"""
    L, a, b = lab
    c, h = math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360
    if c < 10:
        return 'white' if L > 72 else 'grey'
    if h < 50 or h > 330:
        return 'red' if a > 14 else 'brown'
    if h < 85:
        return 'brown'
    if h < 200:
        return 'green'
    return 'blue'


def roof_tags(answer, lab):
    tags = {'roof:shape': answer['shape'] if answer['shape'] != 'complex' else None,
            'roof:material': MATERIAL.get(answer['material'])}
    said = COLOUR.get(answer['colour'])
    seen = colour_of_lab(lab) if lab else None
    # the model names a hue the photo's pixels do not have: trust the pixels
    tags['roof:colour'] = said if seen is None or said == seen or {said, seen} <= {'grey', 'white', 'silver'} else seen
    return {k: v for k, v in tags.items() if v}


def area_m2(ring):
    lat0 = ring[0][0]
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    pts = [((lo - ring[0][1]) * kx, (la - lat0) * ky) for la, lo in ring]
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root', type=Path)
    ap.add_argument('--no-trees', action='store_true')
    ap.add_argument('--no-roofs', action='store_true')
    ap.add_argument('--no-new', action='store_true')
    ap.add_argument('--out', default='enriched.osm.pbf')
    a = ap.parse_args()
    root = a.root
    roofs = json.loads((root / 'roofs.json').read_text(encoding='utf-8'))['buildings']
    vlm = json.loads((root / 'roofs-vlm.json').read_text(encoding='utf-8'))
    trees = [] if a.no_trees else json.loads((root / 'trees.json').read_text(encoding='utf-8'))
    report = {'roofs_tagged': 0, 'roofs_kept_osm': 0, 'no_roof_seen': 0, 'new_buildings': 0, 'trees': len(trees),
              'colour_overruled': 0, 'kinds': {}}
    way_tags, new_ways = {}, []
    for b in roofs:
        ans = (vlm.get(b['id']) or {}).get('a') or {}
        if 'building' not in ans:
            continue
        if not ans['building']:
            report['no_roof_seen'] += 1
            continue
        tags = roof_tags(ans, b.get('lab'))
        if COLOUR.get(ans['colour']) != tags.get('roof:colour'):
            report['colour_overruled'] += 1
        if b['ms']:
            if a.no_new:
                continue
            kind = KIND[ans['kind']]
            if kind in ('apartments', 'school'):
                kind = 'yes'          # a nadir crop of a small outline: not a block of flats
            area = area_m2(b['ring'])
            levels = 1 if kind != 'house' or area < 110 else 2
            t = {'building': kind, 'building:levels': str(levels), **tags, 'source:e2r': 'ms-outline;ai-ortho-roof'}
            new_ways.append((b['ring'], t))
            report['new_buildings'] += 1
            report['kinds'][kind] = report['kinds'].get(kind, 0) + 1
        elif not a.no_roofs and b['id'].startswith('w'):
            own = {k: v for k, v in tags.items() if k not in b['tags']}
            if len(own) < len(tags):
                report['roofs_kept_osm'] += 1
            if own:
                own['source:e2r'] = 'ai-ortho-roof'
                way_tags[int(b['id'][1:])] = own
                report['roofs_tagged'] += 1
    src, dst = str(root / 'area.osm.pbf'), str(root / a.out)
    next_id = NEW_ID
    new_nodes, ways = [], []
    for ring, t in new_ways:
        ids = []
        for la, lo in ring[:-1] if ring[0] == ring[-1] else ring:
            new_nodes.append(osmium.osm.mutable.Node(id=next_id, location=(lo, la), version=1, tags={}))
            ids.append(next_id)
            next_id += 1
        ways.append(osmium.osm.mutable.Way(id=next_id, nodes=ids + ids[:1], version=1, tags=t))
        next_id += 1
    for la, lo, h, r in trees:
        new_nodes.append(osmium.osm.mutable.Node(id=next_id, location=(lo, la), version=1,
                                                 tags={'natural': 'tree', 'height': f'{h:g}', 'diameter_crown': f'{2 * r:g}',
                                                       'source:e2r': 'meta-chm-v1'}))
        next_id += 1
    stage = 'n'
    with osmium.SimpleWriter(dst, overwrite=True) as w:
        for o in osmium.FileProcessor(src):
            if o.is_way() and stage == 'n':
                for n in new_nodes:
                    w.add_node(n)
                stage = 'w'
            if o.is_relation() and stage != 'r':
                if stage == 'n':
                    for n in new_nodes:
                        w.add_node(n)
                for x in ways:
                    w.add_way(x)
                stage = 'r'
            if o.is_node():
                w.add_node(o)
            elif o.is_way():
                extra = way_tags.get(o.id)
                w.add_way(o.replace(tags={**dict(o.tags), **extra}) if extra else o)
            else:
                w.add_relation(o)
        if stage != 'r':
            if stage == 'n':
                for n in new_nodes:
                    w.add_node(n)
            for x in ways:
                w.add_way(x)
    (root / 'enrich.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
