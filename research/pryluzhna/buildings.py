"""The buildings of a square round a point, with their outlines and tags, from an .osm.pbf.

    python research/pryluzhna/buildings.py out/pryluzhna/area.osm.pbf 50.4603 30.3445 1.0 out/pryluzhna/buildings.json

Each entry: way id, tags, outline [[lat, lon], ...] (outer ring of a closed way; multipolygon
buildings are listed by their relation id with the first outer ring). Prints how many carry the
tags the generator reads for walls and roofs.
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'earthng'))
from osmium_compat import osmium  # noqa: E402

TAGS = ('building:levels', 'height', 'building:material', 'building:colour', 'roof:shape', 'roof:colour', 'roof:material')


def main(src, lat, lon, km, dst):
    lat, lon, km = float(lat), float(lon), float(km)
    dlat = km / 2 / 111.32
    dlon = km / 2 / (111.32 * math.cos(math.radians(lat)))
    box = (lon - dlon, lat - dlat, lon + dlon, lat + dlat)
    out = []
    for o in osmium.FileProcessor(src).with_locations().with_areas():
        if not o.is_area() or 'building' not in o.tags:
            continue
        try:
            rings = [[(n.lat, n.lon) for n in r] for r in o.outer_rings()]
        except osmium.InvalidLocationError:
            continue
        if not rings:
            continue
        ring = rings[0]
        cy = sum(p[0] for p in ring) / len(ring)
        cx = sum(p[1] for p in ring) / len(ring)
        if not (box[0] <= cx <= box[2] and box[1] <= cy <= box[3]):
            continue
        out.append({'id': ('w' if o.from_way() else 'r') + str(o.orig_id()), 'tags': dict(o.tags),
                    'ring': [[round(a, 7), round(b, 7)] for a, b in ring], 'centre': [round(cy, 7), round(cx, 7)]})
    Path(dst).write_text(json.dumps(out, ensure_ascii=False), encoding='utf-8')
    print(len(out), 'buildings in the square')
    print(Counter(b['tags'].get('building') for b in out).most_common(12))
    for t in TAGS:
        print(f'{t:20s}', sum(t in b['tags'] for b in out))
    print('levels', Counter(b['tags'].get('building:levels') for b in out).most_common(14))


if __name__ == '__main__':
    main(*sys.argv[1:])
