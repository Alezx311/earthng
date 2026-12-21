"""The packs the server keeps, built again and published by one command.

cloud/packs.json declares the fleet: the places, their build options and a revision. A pack's
recipe is that revision with its options; every publication records the recipe it was built from
(cloud_publish.py), so comparing the two says what the server lacks and what is out of date.

After a change that needs the packs built again, raise `revision` in cloud/packs.json and run:

    python earthng/cloud_fleet.py plan                 what is missing, stale, current
    python earthng/cloud_fleet.py run                  build and publish all that is not current
    python earthng/cloud_fleet.py run --only ukraine   only these (ids or places)
    python earthng/cloud_fleet.py run --force          build even what is current
    python earthng/cloud_fleet.py run --fresh          take today's OpenStreetMap, not the cached cut
    python earthng/cloud_fleet.py run --from DIR       publish DIR/earthng_<id>.zip where it exists
                                                       instead of building it
    python earthng/cloud_fleet.py plan --order demand  the same rows, the most downloaded first

A replacement is gradual: the published pack of a country stays downloadable until the moment its
new build is published in its place (the index is rewritten last), then the old files are deleted
(cloud_publish.py --prune). `--order demand` builds first what players download most
(cloud/demand.json: downloads a pack, written by `cloud_fleet.py demand [--days N]` on the
developer's computer from the store's own count of the bytes it served for each file), so the
packs most in use are the first to get the new build. What a build holds is
written beside it: the recipe names the revision, the version of EarthNG that built it and the
commit, and cloud/packs.json `builds` says in words what each revision brought.

Packs go one at a time: a country build takes the machine's memory, and two would fight for it.
A pack that fails is written down and the next one starts; the command ends with 1 if any failed.
Running it again continues: what is already published with the wanted recipe is not built twice.

Each build is its own process (country_fetch.py build), with the log in out/fleet/<id>.log, and
installs into out/fleet/staging, never into the game's mods. What happened is appended to
out/fleet/log.jsonl. The machine that runs this needs the checkout, its Python environment and the
Cloudflare token (cloud.py): today a developer's computer, any build server tomorrow.
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cloud
import cloud_publish
import encyclopedia_week
import places

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = 'earthng-fleet-v1'
FLAGS = {'block': '--block', 'asphalt': '--asphalt', 'markings': '--markings', 'verge': '--verge',
         'buildings': '--buildings', 'trees': '--trees', 'statics': '--statics'}
SWITCHES = {'local_dem': '--local-dem', 'road_register': '--road-register'}


def load(path=None):
    fleet = json.loads(Path(path or ROOT / 'cloud' / 'packs.json').read_text(encoding='utf-8'))
    if fleet.get('schema') != SCHEMA or not isinstance(fleet.get('revision'), int):
        raise ValueError(f'the fleet needs "schema": "{SCHEMA}" and a whole number "revision"')
    builds = fleet.get('builds') or {}
    if not isinstance(builds, dict) or any(not isinstance(b, dict) for b in builds.values()):
        raise ValueError('the fleet\'s "builds" is {revision: {"earthng": version, "brings": [...]}}')
    return fleet


def version(root=None):
    """The version of EarthNG in this checkout (the planet's, build_mod.py): a pack records the
    version that built it."""
    import re
    try:
        text = (Path(root or ROOT) / 'earthng' / 'build_mod.py').read_text(encoding='utf-8')
    except OSError:
        return None
    found = re.search(r"'kind': 'earthng-planet', 'version': '([\d.]+)'", text)
    return found.group(1) if found else None


def generations(fleet):
    """What the site says of the fleet's builds: the revision the server builds now and, for every
    revision that has notes, the version it began with and what it brought."""
    notes = {str(k): {key: v[key] for key in ('earthng', 'since', 'brings') if v.get(key)}
             for k, v in sorted((fleet.get('builds') or {}).items(), key=lambda kv: int(kv[0]))}
    return {'revision': fleet['revision'], 'builds': notes, 'versions': fleet.get('versions', {})}


def demand(path=None):
    """{pack id: downloads} of cloud/demand.json; {} when there is none."""
    try:
        doc = json.loads(Path(path or ROOT / 'cloud' / 'demand.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    counts = doc.get('downloads') if isinstance(doc, dict) else None
    return {str(k): v for k, v in (counts or {}).items() if isinstance(v, (int, float)) and v > 0}


def by_demand(rows, counts):
    """The rows with the most downloaded first; the rest keep the order of the fleet after them."""
    return sorted(rows, key=lambda row: -counts.get(row['id'], 0))


def wanted(fleet):
    """The declared packs: [{'place', 'id', 'options', 'recipe'}], in the order of the file."""
    out, seen = [], set()
    for pack in fleet.get('packs') or []:
        options = dict(pack.get('options') or {})
        unknown = sorted(set(options) - set(FLAGS) - set(SWITCHES) - {'landing'})
        if unknown:
            raise ValueError(f'{pack.get("place")}: unknown option {unknown[0]}')
        ident = places.slug(pack['place'])
        if ident in seen:
            raise ValueError(f'{ident} is declared twice')
        seen.add(ident)
        recipe = {'revision': fleet['revision'] + int(pack.get('revision') or 0), 'options': options}
        out.append({'place': pack['place'], 'id': ident, 'options': options, 'recipe': recipe})
    return out


def state(item, published):
    """('missing' | 'stale' | 'current', why) of a declared pack against the index entry of its country."""
    if published is None:
        return 'missing', 'not on the server'
    recipe = published.get('recipe')
    if not recipe:
        return 'stale', 'published without a recipe'
    if recipe.get('revision') != item['recipe']['revision']:
        return 'stale', f'revision {recipe.get("revision")} -> {item["recipe"]["revision"]}'
    if (recipe.get('options') or {}) != item['recipe']['options']:
        return 'stale', 'options changed'
    return 'current', f'revision {recipe["revision"]}, built {recipe.get("built", "?")}'


def plan(fleet, index):
    """Every declared pack with its state, then what is published and not declared."""
    listed = {c['id']: c for c in (index or {}).get('countries') or []}
    rows = []
    for item in wanted(fleet):
        what, why = state(item, listed.get(item['id']))
        rows.append(dict(item, state=what, why=why))
    declared = {row['id'] for row in rows}
    rows += [{'id': ident, 'place': None, 'state': 'undeclared', 'why': 'on the server, not in cloud/packs.json'}
             for ident in sorted(set(listed) - declared)]
    return rows


def chosen(rows, only=None, force=False):
    """The rows a run builds: not current (all with force), narrowed to `only` (ids or places)."""
    picked = [row for row in rows if row['place'] and (force or row['state'] != 'current')]
    if only:
        names = set(only)
        unknown = names - {r['id'] for r in rows if r['place']} - {r['place'] for r in rows if r['place']}
        if unknown:
            raise ValueError(f'not in the fleet: {", ".join(sorted(unknown))}')
        picked = [row for row in rows if row['place'] and (row['id'] in names or row['place'] in names)
                  and (force or row['state'] != 'current')]
    return picked


def build_command(item, staging, python=None):
    """country_fetch.py build for one pack, installing into the staging folder."""
    command = [python or sys.executable, str(ROOT / 'earthng' / 'country_fetch.py'), 'build',
               '--place', item['place'], '--mods', str(staging)]
    for key, value in sorted(item['options'].items()):
        if key in FLAGS:
            command += [FLAGS[key], str(value)]
        elif key in SWITCHES and value:
            command.append(SWITCHES[key])
        elif key == 'landing':
            command += ['--landing', str(value[0]), str(value[1])]
    return command


def forget_source(root, ident):
    """Drop the cached cut of a country so that its build asks the source for today's file."""
    import country_fetch
    shutil.rmtree(country_fetch.tiles_dir(root, ident, None), ignore_errors=True)


def stamped_call(command, cwd=None, stdout=None, stderr=None, env=None, clock=time.monotonic):
    """subprocess.call that writes each line with the seconds since the start in front of it: a
    build of hours says where its time went."""
    started = clock()
    process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                               text=True, encoding='utf-8', errors='replace')
    for line in process.stdout:
        stdout.write(f'{clock() - started:7.0f} {line}')
        stdout.flush()
    return process.wait()


def build(item, work, fresh=False, emit=print, run=stamped_call):
    """Build one pack in its own process. Returns the zip in the staging folder."""
    staging = work / 'staging'
    staging.mkdir(parents=True, exist_ok=True)
    if fresh:
        forget_source(ROOT, item['id'])
    log = work / f'{item["id"]}.log'
    environ = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    with open(log, 'w', encoding='utf-8') as handle:
        code = run(build_command(item, staging), cwd=str(ROOT), stdout=handle, stderr=subprocess.STDOUT, env=environ)
    pack = staging / 'mods' / f'earthng_{item["id"]}.zip'
    if code != 0 or not pack.is_file():
        tail = ' | '.join(log.read_text(encoding='utf-8', errors='replace').strip().splitlines()[-3:])
        raise RuntimeError(f'the build ended with {code}: {tail} (log: {log})')
    return pack


def commit():
    try:
        return subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=str(ROOT), text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def source_date(ident):
    """The day of the OpenStreetMap file the pack was cut from, when it is still on disk."""
    import country_fetch
    pbf = country_fetch.pbf_path(ROOT, ident)
    if not pbf.is_file():
        return None
    return datetime.datetime.fromtimestamp(pbf.stat().st_mtime, datetime.timezone.utc).strftime('%Y-%m-%d')


def run(api, bucket, rows, work, fresh=False, source=None, keep=False, emit=print, builder=build,
        publisher=cloud_publish.publish, clock=time.time):
    """Build and publish the rows one after another. Returns a result for each."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    results = []
    for n, item in enumerate(rows):
        started = clock()
        emit(f'[{n + 1}/{len(rows)}] {item["id"]}: {item["why"]}')
        result = {'id': item['id'], 'place': item['place'], 'started': _stamp(started)}
        made = None
        try:
            ready = Path(source) / f'earthng_{item["id"]}.zip' if source else None
            if ready is not None and ready.is_file():
                pack = ready
                emit(f'  taking {ready}')
            else:
                pack = made = builder(item, work, fresh, emit)
            built = clock()
            recipe = dict(item['recipe'], built=_stamp(built)[:10], commit=commit(), osm=source_date(item['id']),
                          earthng=version())
            recipe = {k: v for k, v in recipe.items() if v is not None}
            # the players' field-guide articles of the last weekly update (encyclopedia_week.py)
            guide = encyclopedia_week.cached_articles()
            if made is not None and guide:
                encyclopedia_week.attach(pack, guide)
            done = publisher(api, bucket, pack, work / 'cut' / item['id'], recipe=recipe,
                             emit=lambda line: emit('  ' + line), **({'guide': guide} if guide else {}))
            result.update(ok=True, build_s=round(built - started), publish_s=round(clock() - built),
                          sent=len(done['sent']), kept=len(done['kept']), megabytes=round(done['bytes'] / 1e6, 1),
                          stale=len(done['stale']), index=done['index'])
            emit(f'  published: {result["sent"]} sent, {result["kept"]} kept, {result["megabytes"]} MB')
        except Exception as error:   # noqa: BLE001 - one pack must not stop the fleet
            result.update(ok=False, error=f'{type(error).__name__}: {error}')
            emit(f'  FAILED: {result["error"]}')
        finally:
            if not keep:
                shutil.rmtree(work / 'cut' / item['id'], ignore_errors=True)
                if made is not None:
                    Path(made).unlink(missing_ok=True)
        result['seconds'] = round(clock() - started)
        with open(work / 'log.jsonl', 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(result, ensure_ascii=False) + '\n')
        results.append(result)
    return results


def _stamp(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def table(rows, counts=None):
    width = max([len(row['id']) for row in rows] + [4])
    asked = (lambda row: f'{counts.get(row["id"], 0):>7}  ') if counts else (lambda row: '')
    return '\n'.join(f'{row["id"]:<{width}}  {asked(row)}{row["state"]:<10}  {row["why"]}' for row in rows)


DEMAND_QUERY = """query($a:String!,$s:Date!,$e:Date!,$b:String!){viewer{accounts(filter:{accountTag:$a}){
 rows: r2OperationsAdaptiveGroups(limit:10000,orderBy:[sum_requests_DESC],
   filter:{date_geq:$s,date_leq:$e,bucketName:$b,actionType:"GetObject"}){
   sum{responseBytes} dimensions{objectName responseStatusCode}}}}}"""
DEMAND_SOURCE = ('the store\'s count of the bytes it served (GetObject 200/206): a whole-country zip\'s bytes over its size, '
                 'plus the sections\' bytes over the size of all the country\'s sections; a file of up to 512 MB is '
                 'cached at the edge, so its number is a floor')


def served(api, bucket, days, today=None, window=3):
    """{object key: bytes served} over the last `days` days, read a few days at a time (the
    store answers at most 10000 rows a question). Needs the account's token: not for the server."""
    import datetime
    end = today or datetime.datetime.now(datetime.timezone.utc).date()
    day, out = end - datetime.timedelta(days=days - 1), {}
    while day <= end:
        last = min(day + datetime.timedelta(days=window - 1), end)
        doc = api.call('POST', '/graphql', whole=True, body={
            'query': DEMAND_QUERY, 'variables': {'a': api.account, 's': str(day), 'e': str(last), 'b': bucket}})
        if doc.get('errors'):
            raise ValueError('the store\'s analytics: ' + str(doc['errors'][0].get('message', ''))[:200])
        accounts = ((doc.get('data') or {}).get('viewer') or {}).get('accounts') or [{}]
        for row in accounts[0].get('rows') or []:
            where = row.get('dimensions') or {}
            if where.get('responseStatusCode') in (200, 206):
                key = where.get('objectName')
                out[key] = out.get(key, 0) + ((row.get('sum') or {}).get('responseBytes') or 0)
        day = last + datetime.timedelta(days=1)
    return out


def downloads(index, bytes_by_key):
    """{pack id: downloads} from the bytes served a file: a download in parts counts once, by size."""
    out = {}
    for country in (index or {}).get('countries') or []:
        prefix = f'packs/{country["id"]}/'
        whole = country.get('whole') or {}
        mine = {key: n for key, n in bytes_by_key.items() if key and key.startswith(prefix) and key.endswith('.zip')}
        entire = mine.pop(whole.get('key'), 0)
        count = (entire / whole['size'] if whole.get('size') else 0) + \
                (sum(mine.values()) / country['size'] if country.get('size') else 0)
        if count > 0:
            out[country['id']] = round(count, 1)
    return out


def write_demand(counts, source, days, path=None, now=None):
    """cloud/demand.json: what `--order demand` reads. In Git, so that the server orders its queue
    by the same numbers the developer saw."""
    stamp = _stamp(time.time() if now is None else now)
    doc = {'schema': 'earthng-demand-v1', 'updated': stamp, 'source': source, 'days': days,
           'downloads': dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))}
    path = Path(path or ROOT / 'cloud' / 'demand.json')
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('command', choices=('plan', 'run', 'demand'))
    parser.add_argument('--days', type=int, default=30, help='demand: how many days back to count')
    parser.add_argument('--order', choices=('fleet', 'demand'), default='fleet',
                        help='demand: the most downloaded packs first (cloud/demand.json)')
    parser.add_argument('--only', nargs='*', help='ids or places of the fleet')
    parser.add_argument('--force', action='store_true', help='build what is current too')
    parser.add_argument('--fresh', action='store_true', help="drop the cached cut: today's OpenStreetMap")
    parser.add_argument('--from', dest='source', type=Path, help='a folder of built earthng_<id>.zip to publish')
    parser.add_argument('--keep', action='store_true', help='leave the built zip and the cut sections on disk')
    parser.add_argument('--work', type=Path, default=ROOT / 'out' / 'fleet')
    parser.add_argument('--bucket')
    args = parser.parse_args(argv)
    try:
        fleet = load()
        api = cloud.store()
        bucket = args.bucket or cloud.resources()['buckets'][0]['name']
        before = cloud.fetch(api, bucket, 'index.json')
        rows = plan(fleet, json.loads(before) if before else None)
        if args.command == 'demand':
            # the analytics answer the account's token only, never the server's bucket key
            counts = downloads(json.loads(before) if before else None,
                               served(cloud.Api(cloud.credentials()), bucket, args.days))
            print(f'{len(counts)} packs with downloads in {args.days} days -> {write_demand(counts, DEMAND_SOURCE, args.days)}')
            return 0
        counts = demand() if args.order == 'demand' else None
        if counts:
            rows = by_demand(rows, counts)
        if args.command == 'plan':
            print(table(rows, counts))
            return 0
        todo = chosen(rows, args.only, args.force)
        if counts:
            todo = by_demand(todo, counts)
        if not todo:
            print('nothing to build: every chosen pack is current')
            return 0
        results = run(api, bucket, todo, args.work, args.fresh, args.source, args.keep)
    except (cloud.CloudError, ValueError, OSError) as error:
        print(f'fleet: {error}', file=sys.stderr)
        return 1
    failed = [r['id'] for r in results if not r['ok']]
    print(json.dumps({'built': len(results) - len(failed), 'failed': failed,
                      'seconds': sum(r['seconds'] for r in results)}))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
