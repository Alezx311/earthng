"""Overture buildings in a box (footprints OSM lacks: ML outlines from Microsoft and others).

    python research/pryluzhna/overture.py <duckdb dir> 2026-12-16.0 30.334 50.455 30.355 50.466 out/pryluzhna/overture.json

Needs the duckdb package (passed as a directory to put on sys.path, so the project venv is not
touched). Writes id, sources, height, num_floors, roof/facade fields and the outline as
[[lat, lon], ...] of the outer ring.
"""
import json
import sys
import time


def main(deps, release, w, s, e, n, dst):
    sys.path.insert(0, deps)
    import duckdb
    w, s, e, n = map(float, (w, s, e, n))
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region='us-west-2';")
    path = f's3://overturemaps-us-west-2/release/{release}/theme=buildings/type=building/*'
    t = time.time()
    rows = con.execute(f"""
        SELECT id, to_json(sources) AS sources, height, num_floors, roof_shape, roof_color, facade_color,
               facade_material, subtype, class, ST_AsText(geometry) AS wkt
        FROM read_parquet('{path}', hive_partitioning=1)
        WHERE bbox.xmin < {e} AND bbox.xmax > {w} AND bbox.ymin < {n} AND bbox.ymax > {s}""").fetchall()
    names = [d[0] for d in con.description]
    out = []
    for r in rows:
        d = dict(zip(names, r))
        wkt = d.pop('wkt')
        inner = wkt[wkt.index('((') + 2:wkt.index(')')]
        d['ring'] = [[round(float(p.split()[1]), 7), round(float(p.split()[0]), 7)] for p in inner.split(',')]
        d['sources'] = json.loads(d['sources']) if d['sources'] else []
        out.append(d)
    with open(dst, 'w', encoding='utf-8') as f:
        json.dump(out, f, default=str)
    datasets = {}
    for d in out:
        for src in d['sources'] or []:
            datasets[src.get('dataset')] = datasets.get(src.get('dataset'), 0) + 1
    print(f'{len(out)} buildings in {time.time() - t:.0f} s; sources {datasets}')


if __name__ == '__main__':
    main(*sys.argv[1:])
