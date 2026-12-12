"""A pack rebuild for shared edits (1.3): the published sections a closed period reached get the
admitted layers baked in, and only those sections are published again.

The hub (EarthNG-site worker/reviews.ts) closes a period into a build: a pack, the sections the
changes reach, and the full set of layers the pack must carry (slug, revision, the layer zip's
sha256, bounds). review_builds.py puts it into the queue; this module does it:

1. the hub hears `running`;
2. each layer zip is downloaded and checked against the sha256 the build names; it must hold one
   entry, earthng/edits/<name>/edits.json, that pack_edits.check accepts, so a layer cannot put
   any other file into a pack;
3. each reached section is read from the bucket and checked against its published sha256, then
   written anew: the same entries in the same order, the layers whose bounds (plus the generator's
   60 m) meet the section, and sections/<id>/shared-edits.json naming them. Layers a section
   carried before and the build no longer names leave it. The writing is deterministic: the same
   section and the same layers give the same bytes, and a section with no layers left is again
   the section as it was built;
4. changed sections go up under new keys (cloud_publish.py), then the country's index, then
   index.json, which is written only if the country still has the index this build started from:
   a full rebuild published meanwhile wins, and this build fails and runs again on top of it;
5. the hub hears `published` with the new index, or `failed` with the reason.

The cells are not rebuilt: edits are anchored by OSM ids and places (pack_edits.py), so the
section's own map stays byte for byte as it was.
"""
import datetime
import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path

import cloud_publish
import pack_edits
import pack_sections

EDITS = re.compile(r'earthng/edits/([A-Za-z0-9][A-Za-z0-9_-]{0,63})/edits\.json')
SECTION = re.compile(r'(earthng/countries/[a-z0-9-]+/sections/[^/]+)/section\.json')
MARK = 'shared-edits.json'
PAD_METRES = 60          # edits.lua M.PAD: a tile takes an edit 60 m round its box
SHA = re.compile(r'[0-9a-f]{64}')


class BuildError(Exception):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def layer_entry(data, expected):
    """(name, the entry's ZipInfo, its stored bytes) of a layer zip that matches `expected`."""
    if not (isinstance(expected, str) and SHA.fullmatch(expected)) or sha256(data) != expected:
        raise BuildError('a layer zip does not match the sha256 the build names')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) != 1:
            raise BuildError(f'a layer zip holds {len(infos)} files; it must hold only its edits.json')
        match = EDITS.fullmatch(infos[0].filename)
        if not match:
            raise BuildError(f'a layer zip holds {infos[0].filename!r}, not earthng/edits/<name>/edits.json')
        text = archive.read(infos[0])
        try:
            pack_edits.check(json.loads(text.decode('utf-8')))
        except (ValueError, UnicodeDecodeError) as error:
            raise BuildError(f'layer {match.group(1)}: {error}') from error
        return match.group(1), infos[0], pack_sections.stored(archive, infos[0])


def reach(bounds, is_global):
    """The boxes a layer reaches: its bounds plus 60 m, longitude margin taken nearest a pole."""
    if is_global or not bounds:
        return [[-180.0, -90.0, 180.0, 90.0]]
    w, s, e, n = (float(v) for v in bounds)
    d_lat = PAD_METRES / 111_320
    south, north = max(-90.0, s - d_lat), min(90.0, n + d_lat)
    cos = math.cos(math.radians(max(abs(south), abs(north))))
    d_lon = PAD_METRES / (111_320 * cos) if cos > 1e-12 else 360.0
    if d_lon >= 180 or e - w + 2 * d_lon >= 360:
        return [[-180.0, south, 180.0, north]]
    w, e = w - d_lon, e + d_lon
    if w < -180:
        return [[w + 360, south, 180.0, north], [-180.0, south, e, north]]
    if e > 180:
        return [[w, south, 180.0, north], [-180.0, south, e - 360, north]]
    return [[w, south, e, north]]


def meets(a, b):
    return a[0] <= b[2] and a[2] >= b[0] and a[1] <= b[3] and a[3] >= b[1]


def layers_for(section_bounds, layers):
    return [layer for layer in layers if any(meets(box, section_bounds) for box in reach(layer.get('bounds'), layer.get('global')))]


def rebake(source, target, layers):
    """Write `source` (a section zip) to `target` with exactly `layers` baked in: each a dict with
    slug, revision, zipSha256 and the layer entry (name, info, stored bytes). Returns the names."""
    with zipfile.ZipFile(source) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        folders = [m.group(1) for m in map(SECTION.fullmatch, (i.filename for i in infos)) if m]
        if len(folders) != 1:
            raise BuildError(f'{Path(source).name}: a section has one section.json, this has {len(folders)}')
        mark = f'{folders[0]}/{MARK}'
        before = json.loads(archive.read(mark)) if mark in {i.filename for i in infos} else []
        dropped = {f'earthng/edits/{item["name"]}/edits.json' for item in before if isinstance(item, dict) and item.get('name')}
        chosen = sorted(layers, key=lambda layer: layer['entry'][0])
        names = [layer['entry'][0] for layer in chosen]
        if len(set(names)) != len(names):
            raise BuildError(f'two layers share the name {next(n for n in names if names.count(n) > 1)!r}')
        own = {i.filename for i in infos} - dropped - {mark}
        clash = [n for n in names if f'earthng/edits/{n}/edits.json' in own]
        if clash:
            raise BuildError(f'the section already carries a layer named {clash[0]!r} of its own')
        writer = pack_sections.Writer(target)
        try:
            for info in infos:
                if info.filename in dropped or info.filename == mark:
                    continue
                writer.raw(info.filename, pack_sections.stored(archive, info), info.compress_type, info.CRC,
                           info.file_size, info.date_time)
            for layer in chosen:
                name, info, data = layer['entry']
                writer.raw(f'earthng/edits/{name}/edits.json', data, info.compress_type, info.CRC, info.file_size)
            if chosen:
                writer.add(mark, pack_sections.encode([{'slug': l['slug'], 'revision': l['revision'], 'name': l['entry'][0],
                                                        'zipSha256': l['zipSha256']} for l in chosen]))
            writer.close()
        except BaseException:
            writer.abort()
            Path(target).unlink(missing_ok=True)
            raise
    return names


class Store:
    """The download bucket through cloud.py: what publish() reads and writes."""

    def __init__(self, api, bucket):
        import cloud
        self.cloud, self.api, self.bucket = cloud, api, bucket

    def fetch(self, key):
        return self.cloud.fetch(self.api, self.bucket, key)

    def put(self, key, source, cache):
        return self.cloud.put(self.api, self.bucket, key, source, cache)


def publish(store, build, work, layer_zip, report=lambda status, **extra: None, emit=print, published=None):
    """Do one build (a row of the hub's /builds). `layer_zip(slug, revision)` gives a layer's zip
    bytes; `report(status, **extra)` tells the hub. Returns {'index', 'sent', 'kept', 'changed'}."""
    fingerprint = build.get('fingerprint')
    report('running')
    try:
        result = _publish(store, build, Path(work), layer_zip, emit, published)
    except Exception as error:
        report('failed', error=f'{type(error).__name__}: {error}'[:500])
        raise
    report('published', index=result['index'])
    emit(f'{build["pack"]} generation {build.get("generation")}: {len(result["sent"])} sections sent, '
         f'{len(result["kept"])} kept ({fingerprint[:12] if fingerprint else "?"})')
    return result


def _country(store, country):
    top = store.fetch('index.json')
    if top is None:
        raise BuildError('the bucket has no index.json')
    index = json.loads(top)
    listed = next((c for c in index.get('countries') or [] if c.get('id') == country), None)
    if not listed or not listed.get('index'):
        raise BuildError(f'{country} is not published')
    return index, listed


def _publish(store, build, work, layer_zip, emit, published):
    country = build['pack']
    _, listed = _country(store, country)
    own = json.loads(store.fetch(listed['index']) or b'null')
    if not isinstance(own, dict) or not isinstance(own.get('sections'), list):
        raise BuildError(f'{listed["index"]} is not a country index')
    layers = []
    for item in build.get('layers') or []:
        layers.append(dict(item, entry=layer_entry(layer_zip(item['slug'], item['revision']), item.get('zipSha256'))))
    work.mkdir(parents=True, exist_ok=True)
    # a rebuild after a full build of the pack (review_builds.reapply) goes over every section
    reached = {s['id'] for s in own['sections']} if build.get('reapply') else set(build.get('sections') or [])
    unknown = reached - {s['id'] for s in own['sections']}
    if unknown:
        emit(f'not in the published {country}, skipped: {", ".join(sorted(unknown))}')
    sections, sent, kept = [], [], []
    for section in own['sections']:
        if section['id'] not in reached:
            sections.append(section)
            continue
        data = store.fetch(section['key'])
        if data is None or sha256(data) != section['sha256']:
            raise BuildError(f'{section["key"]} is missing or does not match its index')
        source = work / ('old-' + section['file'])
        target = work / section['file']
        source.write_bytes(data)
        names = rebake(source, target, layers_for(section['bounds'], layers))
        source.unlink()
        new = dict(section, size=target.stat().st_size, sha256=pack_sections.sha256(target))
        new['key'] = cloud_publish.section_key(country, new)
        new.pop('edits', None)
        if names:
            new['edits'] = names
        if new['sha256'] == section['sha256']:
            kept.append(section['key'])
        else:
            store.put(new['key'], target, 'immutable')
            sent.append(new['key'])
        target.unlink()
        sections.append(new)
    if sections == own['sections']:
        return {'index': listed['index'], 'sent': [], 'kept': kept, 'changed': False}
    published = published or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    index = dict(own, sections=sections, published=published)
    data = cloud_publish.encode(index)
    key = cloud_publish.index_key(country, data)
    store.put(key, data, 'immutable')
    # index.json last, and only over the country this build started from
    top, now = _country(store, country)
    if now['index'] != listed['index']:
        raise BuildError(f'{country} was published again meanwhile ({now["index"]}); the build runs again on top of it')
    store.put('index.json', cloud_publish.encode(cloud_publish.merged(top, index, key, published)), 'index')
    return {'index': key, 'sent': sent, 'kept': kept, 'changed': True}
