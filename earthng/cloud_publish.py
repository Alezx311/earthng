"""A country pack published to the download bucket, a section a region (pack_sections.py).

In the bucket (https://dl.earthng.com/):

    packs/<country>/<hash>/earthng_<country>_r-<region>.zip   a section; <hash> is 16 hex of its sha256
    packs/<country>/<hash>/earthng_<country>.zip              the country whole, as it was built: one
                                                              download for who wants all of it
    packs/<country>/index.<hash>.json                         the country: its sections with size,
                                                              sha256, bounds, title, key and numbers
                                                              (pack_stats.py: area, roads, buildings)
    index.json                                                every country and the key of its index

A key that carries a hash is written once and never changed, so it is cached for a year; index.json
is the one name that is rewritten, and it is rewritten last: a reader sees the old country or the
new one, never a half of each. A section whose bytes did not change keeps its key and is not sent
again, which also makes a publication that broke off safe to run again.

Publishing deletes nothing: the files of the previous publication stay, so a player in the middle
of a download finishes it. `--prune HOURS` is the other half of a replacement: it deletes the
files under packs/<country>/ that the country's current index no longer names, for every country
whose current publication is at least HOURS old. The build server does it after each pack it
publishes (cloud_queue.py), so the bucket holds one generation of a country and, for a few
hours, the one before.

python earthng/cloud_publish.py PACK.zip [--work DIR] [--dry] [--only REGION ...] [--no-whole]
python earthng/cloud_publish.py --prune HOURS [--dry] [--only COUNTRY ...]
"""
import argparse
import datetime
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import cloud
import pack_sections
import pack_stats

SCHEMA = 'earthng-index-v1'
COUNTRY_SCHEMA = 'earthng-country-index-v1'
ROOT = Path(__file__).resolve().parent.parent


def section_key(country, section):
    return f'packs/{country}/{section["sha256"][:16]}/{section["file"]}'


def whole_entry(country, pack):
    """The country's pack as one download: the file as it was built, under its own hash."""
    digest = pack_sections.sha256(pack)
    file = f'earthng_{country}.zip'
    return {'file': file, 'size': Path(pack).stat().st_size, 'sha256': digest,
            'key': f'packs/{country}/{digest[:16]}/{file}'}


def country_index(result, published, recipe=None, whole=None):
    """What a client needs to offer, fetch and check the sections of one country. `recipe` is what
    the pack was built from (cloud_fleet.py): the fleet reads it back to see what is out of date."""
    sections = [{'id': s['id'], 'region': s['region'], 'title': s['title'], 'file': s['file'], 'size': s['size'],
                 'sha256': s['sha256'], 'bounds': s['bounds'], 'key': section_key(result['country'], s)}
                for s in sorted(result['sections'], key=lambda s: s['id'])]
    for section, source in zip(sections, sorted(result['sections'], key=lambda s: s['id'])):
        if source.get('stats'):
            section['stats'] = source['stats']
    index = {'schema': COUNTRY_SCHEMA, 'id': result['country'], 'title': result['title'],
             'version': result.get('version'), 'published': published, 'sections': sections}
    if any(s.get('stats') for s in sections):
        index['stats'] = pack_stats.summed(s.get('stats') for s in sections)
    if recipe:
        index['recipe'] = recipe
    if whole:
        index['whole'] = whole
    return index


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')


def index_key(country, data):
    return f'packs/{country}/index.{hashlib.sha256(data).hexdigest()[:16]}.json'


def merged(index, country, key, published):
    """The top index with this country's entry put in or replaced; the others are not touched."""
    if not isinstance(index, dict) or index.get('schema') != SCHEMA:
        index = {'schema': SCHEMA, 'countries': []}
    boxes = [s['bounds'] for s in country['sections']]
    entry = {'id': country['id'], 'title': country['title'], 'version': country.get('version'),
             'published': published, 'sections': len(country['sections']),
             'size': sum(s['size'] for s in country['sections']),
             'bounds': pack_sections.bounds(boxes), 'index': key}
    if country.get('recipe'):
        entry['recipe'] = country['recipe']
    if country.get('stats'):
        entry['stats'] = country['stats']
    if country.get('whole'):
        entry['whole'] = country['whole']
    others = [c for c in index.get('countries') or [] if c.get('id') != country['id']]
    return {'schema': SCHEMA, 'updated': published, 'countries': sorted(others + [entry], key=lambda c: c['id'])}


def counted(result, work, emit=print, count=pack_stats.whole):
    """Give every cut section its numbers (pack_stats.py). A section whose cells cannot be read is
    published without them: the numbers are for the site, and never a reason not to publish."""
    for section in result['sections']:
        try:
            section['stats'] = count(Path(work) / section['file'])
        except (ValueError, IndexError, KeyError, OSError) as error:
            emit(f'no numbers for {section["file"]}: {error}')
    return result


def publish(api, bucket, pack, work, only=None, dry=False, published=None, emit=print, recipe=None, whole=True,
            guide=None):
    """Cut `pack`, send what the bucket lacks, then the country's index, then index.json.

    Returns {'country', 'sent', 'kept', 'bytes', 'index', 'stale', 'changed', 'whole'}: `stale` are the
    keys of this country that the index no longer names, `changed` is False when the country was
    already published with exactly these sections (then no index is written), `whole` is the key of
    the country in one file ('' when it is not published: `whole=False`, or only some regions).
    `guide`: the players' field-guide articles to put in the sections (pack_sections.cut)."""
    work = Path(work)
    result = counted(pack_sections.cut(pack, work, only, emit, guide=guide), work, emit)
    if result['left']:
        emit(f'{len(result["left"])} entries of the pack went into no section, first: {result["left"][0]}')
    entire = whole_entry(result['country'], pack) if whole and not only else None
    country = country_index(result, published, recipe, entire)
    have = cloud.listing(api, bucket, f'packs/{country["id"]}/')
    sent, kept, total = [], [], 0
    for n, section in enumerate(country['sections']):
        key = section['key']
        if have.get(key) == section['size']:
            kept.append(key)
            continue
        emit(f'{"would send" if dry else "sending"} {n + 1}/{len(country["sections"])} {key} '
             f'{section["size"] / 1e6:.1f} MB')
        if not dry:
            cloud.put(api, bucket, key, work / section['file'], 'immutable')
        sent.append(key)
        total += section['size']
    if entire and have.get(entire['key']) != entire['size']:
        emit(f'{"would send" if dry else "sending"} the whole country {entire["key"]} {entire["size"] / 1e6:.1f} MB')
        if not dry:
            cloud.put(api, bucket, entire['key'], pack, 'immutable')
        total += entire['size']
    # Start the grace period after the uploads. A large country can take hours to send.
    published = published or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    country['published'] = published
    if not dry:
        files = country['sections'] + ([entire] if entire else [])
        remote = cloud.listing(api, bucket, f'packs/{country["id"]}/')
        if not country['sections'] or any(remote.get(f['key']) != f['size'] for f in files):
            raise ValueError('incomplete upload, keeping the previous country index')
    before = cloud.fetch(api, bucket, 'index.json')
    index = json.loads(before) if before else None
    if before and (index.get('schema') != SCHEMA or not isinstance(index.get('countries'), list)):
        raise ValueError('invalid top index')
    listed = next((c for c in (index or {}).get('countries') or [] if c.get('id') == country['id']), None)
    current = cloud.fetch(api, bucket, listed['index']) if listed and listed.get('index') else None
    was = json.loads(current) if current else {}
    if (was.get('sections') == country['sections'] and was.get('whole') == country.get('whole')
            and (recipe is None or was.get('recipe') == recipe)):
        # the same sections as are published now: the country keeps its index and its date
        own, changed = listed['index'], False
    else:
        data = encode(country)
        own, changed = index_key(country['id'], data), True
        if not dry:
            cloud.put(api, bucket, own, data, 'immutable')
            if cloud.fetch(api, bucket, own) != data:
                raise ValueError('uploaded country index failed verification')
            # A parallel community edit may have updated another country during the upload.
            latest = cloud.fetch(api, bucket, 'index.json')
            if latest != before:
                raise ValueError('catalogue changed during publication, retry on the new index')
            cloud.put(api, bucket, 'index.json', encode(merged(index, country, own, published)), 'index')
    named = {s['key'] for s in country['sections']} | {own} | ({entire['key']} if entire else set())
    stale = sorted(key for key in have if key not in named)
    return {'country': country['id'], 'sent': sent, 'kept': kept, 'bytes': total, 'index': own, 'stale': stale,
            'changed': changed, 'whole': entire['key'] if entire else ''}


def recount(api, bucket, work, only=None, dry=False, emit=print, count=pack_stats.whole, now=None):
    """Count again what is already published, without building anything: every section whose
    numbers are missing or were counted by an older pack_stats is read back from the bucket, and
    the country's index and index.json get the new numbers. The files, their keys and the dates
    of the countries stay as they are. Returns {country id: sections counted}."""
    now = now or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    before = cloud.fetch(api, bucket, 'index.json')
    index = json.loads(before) if before else {}
    done = {}
    for listed in index.get('countries') or []:
        if only and listed['id'] not in only:
            continue
        current = cloud.fetch(api, bucket, listed['index'])
        if not current:
            emit(f'{listed["id"]}: its index {listed["index"]} is not in the bucket')
            continue
        country = json.loads(current)
        old = [s for s in country['sections'] if (s.get('stats') or {}).get('v') != pack_stats.VERSION]
        if not old:
            continue
        emit(f'{listed["id"]}: {len(old)} of {len(country["sections"])} sections to count')
        fresh = 0
        for section in old:
            data = None if dry else cloud.fetch(api, bucket, section['key'])
            if dry:
                continue
            if data is None or hashlib.sha256(data).hexdigest() != section['sha256']:
                emit(f'{section["key"]} is missing or is not the file the index names: left as it is')
                continue
            path = work / section['file']
            path.write_bytes(data)
            del data
            try:
                section['stats'] = count(path)
                fresh += 1
            except (ValueError, IndexError, KeyError, OSError) as error:
                emit(f'no numbers for {section["file"]}: {error}')
            finally:
                path.unlink()
        done[listed['id']] = fresh
        if not fresh:
            continue
        country['stats'] = pack_stats.summed(s.get('stats') for s in country['sections'])
        data = encode(country)
        own = index_key(country['id'], data)
        cloud.put(api, bucket, own, data, 'immutable')
        # index.json is read again for each country: a build may have published another meanwhile
        top = json.loads(cloud.fetch(api, bucket, 'index.json'))
        entry = next((c for c in top['countries'] if c['id'] == country['id']), None)
        if not entry or entry.get('index') != listed['index']:
            emit(f'{country["id"]} was published again meanwhile: its new numbers come with that build')
            continue
        entry['index'], entry['stats'] = own, country['stats']
        top['updated'] = now
        cloud.put(api, bucket, 'index.json', encode(top), 'index')
        emit(f'{country["id"]}: {fresh} sections counted')
    return done


def age_s(published, now):
    """Seconds from a publication's stamp to `now` (seconds since the epoch); None when unreadable."""
    try:
        then = datetime.datetime.strptime(published, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None
    return now - then.timestamp()


def prune(api, bucket, hours, only=None, dry=False, emit=print, now=None):
    """Delete what a newer publication replaced: every key under packs/<country>/ that the
    country's current index does not name, once that publication is `hours` old (a download that
    began before it has had that long to end).

    Only a country that index.json lists is touched, and only when its own index is read and names
    at least one file: a bucket whose indexes cannot be read loses nothing. A file written after
    the current publication is never deleted: it belongs to the next one, whose index is not
    written yet (sections go up first, the index last). Returns
    {country: {'deleted': [keys], 'bytes': n}} for the countries that had something to delete."""
    now = time.time() if now is None else now
    before = cloud.fetch(api, bucket, 'index.json')
    index = json.loads(before) if before else {}
    done = {}
    for listed in index.get('countries') or []:
        ident = listed.get('id')
        if not ident or (only and ident not in only) or not listed.get('index'):
            continue
        age = age_s(listed.get('published'), now)
        if age is None or age < hours * 3600:
            continue
        current = cloud.fetch(api, bucket, listed['index'])
        if not current:
            emit(f'{ident}: its index {listed["index"]} is not in the bucket: nothing pruned')
            continue
        country = json.loads(current)
        if (country.get('id') != ident or country.get('schema') != COUNTRY_SCHEMA
                or index_key(ident, current) != listed['index'] or not country.get('sections')
                or listed.get('sections') != len(country['sections']) or country.get('whole') != listed.get('whole')):
            continue
        files = country['sections'] + ([country['whole']] if country.get('whole') else [])
        named = {s['key'] for s in files}
        named.add(listed['index'])
        have = cloud.listing(api, bucket, f'packs/{ident}/')
        if any(have.get(f['key']) != f['size'] for f in files):
            emit(f'{ident}: the bucket lacks files its index names: nothing pruned')
            continue
        written = cloud.uploaded(api, bucket, f'packs/{ident}/')
        since = now - age
        # Restrict cleanup to the two immutable key formats written by this publisher.
        pattern = re.compile(rf'packs/{re.escape(ident)}/(?:index\.[a-f0-9]{{16}}\.json|[a-f0-9]{{16}}/earthng_{re.escape(ident)}(?:_r-[a-zA-Z0-9_-]+)?\.zip)')
        stale = sorted(key for key in have if key not in named and pattern.fullmatch(key)
                       and (written.get(key) or now) < since)
        if not stale:
            continue
        size = sum(have[key] or 0 for key in stale)
        emit(f'{ident}: {"would delete" if dry else "deleting"} {len(stale)} replaced files, {size / 1e6:.1f} MB')
        if not dry:
            if cloud.fetch(api, bucket, 'index.json') != before:
                break  # a newer publication may have reused an old section
            for key in stale:
                cloud.delete(api, bucket, key)
        done[ident] = {'deleted': stale, 'bytes': size}
    return done


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('pack', type=Path, nargs='?')
    parser.add_argument('--prune', type=float, metavar='HOURS',
                        help='delete the files a newer publication replaced at least HOURS ago (--only: these countries)')
    parser.add_argument('--recount', nargs='*', metavar='COUNTRY',
                        help='count the published sections again without building (all countries, or the ones named)')
    parser.add_argument('--work', type=Path, help='where the sections are cut (default out/publish/<pack>)')
    parser.add_argument('--bucket')
    parser.add_argument('--only', nargs='*', help='region ids to publish (the country index then names only these)')
    parser.add_argument('--dry', action='store_true', help='cut and compare, send nothing')
    parser.add_argument('--no-whole', action='store_true', help='sections only, not the country in one file')
    args = parser.parse_args(argv)
    try:
        api = cloud.store()
        bucket = args.bucket or cloud.resources()['buckets'][0]['name']
        if args.recount is not None:
            done = recount(api, bucket, args.work or ROOT / 'out' / 'publish' / 'recount', set(args.recount), args.dry)
            print(json.dumps({'recounted': done}))
            return 0
        if args.prune is not None:
            done = prune(api, bucket, args.prune, set(args.only) if args.only else None, args.dry)
            print(json.dumps({'pruned': {k: {'files': len(v['deleted']), 'megabytes': round(v['bytes'] / 1e6, 1)}
                                         for k, v in done.items()}}))
            return 0
        if not args.pack:
            parser.error('name the pack to publish, --recount or --prune')
        work = args.work or ROOT / 'out' / 'publish' / args.pack.stem
        done = publish(api, bucket, args.pack, work, set(args.only) if args.only else None, args.dry,
                       whole=not args.no_whole)
    except (cloud.CloudError, ValueError) as error:
        print(f'publish: {error}', file=sys.stderr)
        return 1
    print(json.dumps({'country': done['country'], 'sent': len(done['sent']), 'kept': len(done['kept']),
                      'megabytes': round(done['bytes'] / 1e6, 1), 'index': done['index'],
                      'changed': done['changed'], 'stale': len(done['stale'])}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
