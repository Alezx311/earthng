"""Import public pack requests from the EarthNG site's R2 inbox: one per extract (`<place>.json`) and
one per drawn area (`area-<key>.json`, checked by area_requests.py, built by release_area.py)."""
import json
import re
from urllib.parse import urlsplit

import cloud
import places

PREFIX = 'web-requests/v1/'
MAX_SOURCE_BYTES = 4 * 2**30
STAMP = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z')
AREA = re.compile(r'area-[0-9a-f]{24}')


def allowed(place):
    return (place and place['parent'] and place['id'] not in ('russia', 'belarus')
            and not {'russia', 'belarus'}.intersection(urlsplit(place['pbf']).path.split('/')))


def published(api, bucket):
    data = cloud.fetch(api, bucket, 'index.json')
    if data is None:
        return set()
    index = json.loads(data)
    if index.get('schema') != 'earthng-index-v1':
        raise ValueError('unsupported pack index')
    return {pack['id'] for pack in index['countries']}


def pull(queue, api, bucket, root, emit=print):
    # Retain the marker so the public API has an atomic, durable idempotency key.
    # The operator can retry failed jobs with the normal queue command.
    seen = {places.slug(job['place']) for state in ('pending', 'running', 'done', 'failed')
            for job in queue.jobs(state)
            if job['kind'] in ('pack', 'area') and (state in ('pending', 'running') or job.get('web_request'))}
    candidates, areas = [], []
    for key, size in cloud.listing(api, bucket, PREFIX).items():
        ident = key[len(PREFIX):-5]
        if key != PREFIX + ident + '.json' or ident in seen or not isinstance(size, int):
            continue
        if AREA.fullmatch(ident) and 0 < size <= 2048:
            areas.append((key, ident))
        elif places.SLUG.fullmatch(ident) and not AREA.fullmatch(ident) and 0 < size <= 256:
            candidates.append((key, ident))
    added = pull_areas(queue, api, bucket, root, areas, seen, emit) if areas else 0
    if not candidates:
        return added
    ready = published(api, bucket)
    catalog = places.by_id(places.load_index(root, emit=emit))
    requests = []
    for key, ident in candidates:
        if ident in ready:
            continue
        raw = cloud.fetch(api, bucket, key)
        try:
            doc = json.loads(raw or b'')
            place = doc['place']
            submitted = doc['submitted']
            if places.slug(place) != ident or not STAMP.fullmatch(submitted) or not allowed(catalog.get(place)):
                continue
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        requests.append((submitted, ident, place))
    for _, ident, place in sorted(requests):
        if ident not in seen:
            queue.add('pack', place=place, web_request=True)
            seen.add(ident)
            added += 1
            emit(f'web request: {place}')
    return added


def pull_areas(queue, api, bucket, root, markers, seen, emit=print):
    """Area markers in the order they were submitted; a marker that breaks the contract is skipped
    (the site checked it too, so only a tampered or outdated marker gets here)."""
    import area_requests
    import release_area
    requests = []
    for key, ident in markers:
        raw = cloud.fetch(api, bucket, key)
        try:
            area = area_requests.read_marker(json.loads(raw or b''), root)
        except (ValueError, TypeError) as error:
            emit(f'web request {ident}: skipped ({error})')
            continue
        if area['id'] != ident or release_area.published(api, bucket, area['key']):
            continue
        requests.append((area['submitted'], ident, json.loads(raw)))
    added = 0
    for _, ident, doc in sorted(requests):
        if ident in seen:
            continue
        title = f"Area {doc['km2']:g} km²"
        queue.add('area', place=ident, area=doc, title=title, web_request=True)
        seen.add(ident)
        added += 1
        emit(f'web request: {ident} ({title})')
    return added


def intake(queue, root, emit=print):
    try:
        return pull(queue, cloud.store(), cloud.resources()['buckets'][0]['name'], root, emit)
    except (OSError, ValueError, cloud.CloudError) as error:
        emit(f'web intake: {type(error).__name__}: {error}')
        return 0
