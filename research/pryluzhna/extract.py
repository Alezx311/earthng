"""Cut a small .osm.pbf out of a big one: everything that touches the box, with the nodes it needs.

    .venv/Scripts/python.exe research/pryluzhna/extract.py data/pbf/ukraine.osm.pbf out/pryluzhna/area.osm.pbf 30.28 50.43 30.42 50.52

Ways with a node in the box are kept whole; relations with a kept member are kept. A second pass
(osmium.BackReferenceWriter) adds the nodes and ways they reference, so polygons stay closed.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'earthng'))
from osmium_compat import osmium  # noqa: E402


def main(src, dst, w, s, e, n):
    w, s, e, n = map(float, (w, s, e, n))
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    nodes, ways = set(), set()
    with osmium.BackReferenceWriter(dst, ref_src=src, overwrite=True) as out:
        for o in osmium.FileProcessor(src).with_locations():
            if o.is_node():
                if o.location.valid() and w <= o.location.lon <= e and s <= o.location.lat <= n:
                    nodes.add(o.id)
                    if len(o.tags):
                        out.add_node(o)
            elif o.is_way():
                if any(r.ref in nodes for r in o.nodes):
                    ways.add(o.id)
                    out.add_way(o)
            elif o.is_relation():
                if any((m.type == 'n' and m.ref in nodes) or (m.type == 'w' and m.ref in ways) for m in o.members):
                    out.add_relation(o)
    print(f'{len(nodes)} nodes in the box, {len(ways)} ways -> {dst}')


if __name__ == '__main__':
    main(*sys.argv[1:])
