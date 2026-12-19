"""A static BeamNG level of a small square of the real world, built on the server.

    python earthng/static_region/region.py --job job.json --run RUN_DIR --library LIB_DIR

job.json: {"stages": [...], "street" + "city" or "lat" + "lon", "size": metres, "name", "title",
"fal_budget_usd"}. Stages, in order:

    probe     what the machine is and has (CPU, GPU, disk and what fills it, packs, reachability)
    clean     remove only download caches and this user's old temp files; report the space freed
    osm       fetch OpenStreetMap for the square (Overpass), keep it as osm.json
    geometry  buildings, ground, roads, kerbs, markings, furniture and trees as meshes (CPU, numpy)
    textures  the materials' maps: from the shared library, else paid fal calls within the budget,
              else made locally; every paid call in ledger.jsonl
    level     the level folder (levels/<name>), its zip, previews and report.json

Every stage writes its part of report.json in RUN_DIR; a later run reuses osm.json and the
library, so a second region pays only for what it lacks.
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent))


def stage_probe(job, run, report, library):
    import probe
    info = probe.probe()
    (run / 'probe.json').write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding='utf8')
    for key in ('host', 'os', 'cpus', 'cpu', 'memory', 'gpu', 'disk', 'pythons', 'blender', 'x_libs', 'app_head',
                'packs', 'planet', 'own_textures', 'fal_key', 'reach', 'queue'):
        print(f'-- {key}:\n{info[key]}')
    print('-- biggest folders:')
    for group, rows in info['disk_usage'].items():
        print(f'   [{group}]')
        for row in rows[:15]:
            print(f"   {row['gb']:8.2f} GB  {row['path']}")
    report['probe'] = {k: info[k] for k in ('cpus', 'gpu', 'fal_key', 'reach')}


def stage_clean(job, run, report, library):
    import probe
    result = probe.clean()
    print(json.dumps(result, indent=1, ensure_ascii=False))
    report['clean'] = result


def stage_drop_tiles(job, run, report, library):
    """Remove whole countries' OSM tiles the owner named (job 'drop_tiles'): only folders directly in
    /srv/earthng/app/data/osm_tiles, by exact name, never Ukraine."""
    import shutil
    base = Path('/srv/earthng/app/data/osm_tiles')
    before = shutil.disk_usage('/').free
    done = []
    for name in job.get('drop_tiles', []):
        target = base / name
        if '/' in name or name.startswith('.') or 'ukrain' in name.lower() or target.parent != base:
            print(f'refused: {name}')
            continue
        if not target.is_dir():
            print(f'not there: {target}')
            continue
        size = sum(f.stat().st_size for f in target.rglob('*') if f.is_file()) / 1e9
        shutil.rmtree(target)
        done.append({'folder': str(target), 'gb': round(size, 1)})
        print(f'removed {target} ({size:.1f} GB)')
    report['drop_tiles'] = {'removed': done, 'freed_gb': round((shutil.disk_usage('/').free - before) / 1e9, 1),
                            'free_gb_now': round(shutil.disk_usage('/').free / 1e9, 1)}
    print(report['drop_tiles'])


def stage_osm(job, run, report, library):
    import geo
    cache = run.parent.parent / 'osm' / f"{job['name']}.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if 'lat' in job and 'lon' in job:
        lat, lon, ways = job['lat'], job['lon'], None
    elif cache.exists() and job.get('osm_reuse', True):
        f = json.loads(cache.read_text(encoding='utf8'))['frame']
        lat, lon, ways = f['lat'], f['lon'], 'cached'
    else:
        lat, lon, ways = geo.find_street(job['street'], job.get('city', 'Київ'))
    print(f'centre {lat:.6f} {lon:.6f} ({ways} ways of {job.get("street")})')
    if cache.exists() and job.get('osm_reuse', True):
        data = json.loads(cache.read_text(encoding='utf8'))
        f = data['frame']
        if abs(f['lat'] - lat) < 1e-6 and abs(f['lon'] - lon) < 1e-6 and f['half'] == job['size'] / 2:
            print(f'osm: reusing {cache} ({data.get("fetched")})')
            (run / 'osm.json').write_text(cache.read_text(encoding='utf8'), encoding='utf8')
            report['osm'] = {'lat': lat, 'lon': lon, 'elements': len(data['elements']), 'reused': True}
            return
    data = geo.fetch(geo.Frame(lat, lon), job['size'] / 2, run / 'osm.json')
    cache.write_text((run / 'osm.json').read_text(encoding='utf8'), encoding='utf8')
    report['osm'] = {'lat': lat, 'lon': lon, 'elements': len(data['elements']), 'fetched': data['fetched']}
    print(f"osm: {len(data['elements'])} elements")


def stage_geometry(job, run, report, library):
    import scene
    report['geometry'] = scene.build(job, run)


def stage_textures(job, run, report, library):
    import textures
    report['textures'] = textures.make(job, run, library)


def stage_level(job, run, report, library):
    import level
    report['level'] = level.write(job, run, library)
    for season in job.get('variants', []):
        report[f'level_{season}'] = level.write(job, run, library, season=season)


STAGES = {'probe': stage_probe, 'clean': stage_clean, 'drop_tiles': stage_drop_tiles, 'osm': stage_osm, 'geometry': stage_geometry,
          'textures': stage_textures, 'level': stage_level}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--job', type=Path, required=True)
    ap.add_argument('--run', type=Path, required=True)
    ap.add_argument('--library', type=Path, required=True)
    args = ap.parse_args(argv)
    job = json.loads(args.job.read_text(encoding='utf8'))
    args.run.mkdir(parents=True, exist_ok=True)
    args.library.mkdir(parents=True, exist_ok=True)
    path = args.run / 'report.json'
    report = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    report['job'] = job
    timings = report.setdefault('seconds', {})
    failed = None
    for name in job['stages']:
        print(f'\n===== {name} ({time.strftime("%H:%M:%S")})', flush=True)
        started = time.perf_counter()
        try:
            STAGES[name](job, args.run, report, args.library)
        except Exception as error:
            import traceback
            traceback.print_exc()
            failed = f'{name}: {error}'
            report.setdefault('errors', []).append(failed)
        timings[name] = round(time.perf_counter() - started, 1)
        path.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf8')
        if failed:
            break
    print(f'\nseconds by stage: {timings}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
