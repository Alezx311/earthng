"""Import one public pack request per extract from the EarthNG site's R2 inbox."""
import json
import re
from urllib.parse import urlsplit

import cloud
import places

PREFIX = 'web-requests/v1/'
MAX_SOURCE_BYTES = 4 * 2**30
STAMP = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z')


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
            if job['kind'] == 'pack' and (state in ('pending', 'running') or job.get('web_request'))}
    candidates = []
    for key, size in cloud.listing(api, bucket, PREFIX).items():
        ident = key[len(PREFIX):-5]
        if (key == PREFIX + ident + '.json' and places.SLUG.fullmatch(ident)
                and ident not in seen and isinstance(size, int) and 0 < size <= 256):
            candidates.append((key, ident))
    if not candidates:
        return 0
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
    added = 0
    for _, ident, place in sorted(requests):
        if ident not in seen:
            queue.add('pack', place=place, web_request=True)
            seen.add(ident)
            added += 1
            emit(f'web request: {place}')
    return added


def intake(queue, root, emit=print):
    try:
        return pull(queue, cloud.store(), cloud.resources()['buckets'][0]['name'], root, emit)
    except (OSError, ValueError, cloud.CloudError) as error:
        emit(f'web intake: {type(error).__name__}: {error}')
        return 0
