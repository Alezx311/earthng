"""Packs already built and published on earthng.com, for EarthNG.exe to download instead of building.

The server (cloud_publish.py) keeps every published country in the download bucket:

    https://dl.earthng.com/index.json                         every country: id, title, size, bounds,
                                                              the key of its index, `whole` (the pack)
    packs/<country>/index.<hash>.json                         its sections (regions) with key, size,
                                                              sha256, bounds and title
    packs/<country>/<hash>/earthng_<country>.zip              the country in one file
    packs/<country>/<hash>/earthng_<country>_r-<region>.zip   one region; any number of them makes the
                                                              country in the game (countries.lua)

A country's id is places.slug() of its Geofabrik place, the name a local build gives its zip, so a
selection maps to published packs through the places of its plan (area_plan.py): the part's own place
or, failing that, the smallest of its ancestors that is published. Of that country the offer takes the
regions whose bounds meet the part, or the whole pack for a whole place.

Nothing from the catalogue is trusted beyond its shape: ids, file names and keys must be the ones
cloud_publish writes, URLs are built here from the keys (never read from the catalogue), and a
download must have the catalogue's size and sha256 and hold nothing but its own country's files (no
Lua) before it is installed into <user folder>/mods under the file name the game expects
(country_fetch.install_zip). The index itself is not signed (AGENTS.md, «Доступи»).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import urlsplit
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import country_fetch  # noqa: E402

DOWNLOADS = os.environ.get('EARTHNG_DOWNLOADS', 'https://dl.earthng.com/')
SCHEMA = 'earthng-index-v1'
COUNTRY_SCHEMA = 'earthng-country-index-v1'
COUNTRY = re.compile(r'[a-z0-9][a-z0-9-]{0,80}')
REGION = re.compile(r'r-[a-z0-9][a-z0-9-]{0,80}')
SHA256 = re.compile(r'[0-9a-f]{64}')
INDEX_BYTES = 16 << 20              # index.json is ~70 KB for 78 countries
INDEX_SECONDS = 300                 # how long a fetched index.json answers before it is asked again
BYTES_PER_SECOND = 3_000_000        # as the planet and add-ons (addons.BYTES_PER_SECOND)
INSTALL_BYTES_PER_SECOND = 150_000_000
MAX_FILES = 400                     # one job; Ukraine has ~120 regions


class Unavailable(OSError):
    """The catalogue could not be read: offline, or the server answered something else."""


# ------------------------------------------------------------------ the catalogue's shape
def _bounds(value):
    """[west, south, east, north] in degrees, or None."""
    if not isinstance(value, list) or len(value) != 4:
        return None
    try:
        w, s, e, n = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    if not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
        return None
    return [w, s, e, n]


def _size(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _file(country, region=None):
    return f'earthng_{country}.zip' if region is None else f'earthng_{country}_{region}.zip'


def check_key(key, country, file):
    """A pack's key as cloud_publish.section_key writes it: packs/<country>/<16 hex>/<file>."""
    if not isinstance(key, str) or not re.fullmatch(rf'packs/{re.escape(country)}/[0-9a-f]{{16}}/{re.escape(file)}', key):
        raise ValueError(f'{country}: unexpected key {key!r}')
    return key


def _file_entry(raw, country, region=None):
    """A downloadable file of the catalogue (whole pack or region), or ValueError."""
    if not isinstance(raw, dict):
        raise ValueError(f'{country}: a file entry is an object')
    file = _file(country, region)
    if raw.get('file') != file:
        raise ValueError(f'{country}: the file is {file}')
    size = _size(raw.get('size'))
    if size is None:
        raise ValueError(f'{country}: bad size')
    sha = raw.get('sha256')
    if sha is not None and not (isinstance(sha, str) and SHA256.fullmatch(sha)):
        raise ValueError(f'{country}: bad sha256')
    return {'file': file, 'key': check_key(raw.get('key'), country, file), 'size': size, 'sha256': sha}


def parse_index(payload):
    """index.json as a list of countries; a row that does not check out is left out, never trusted."""
    if not isinstance(payload, dict) or payload.get('schema') != SCHEMA or not isinstance(payload.get('countries'), list):
        raise ValueError('not an EarthNG pack index')
    found = {}
    for raw in payload['countries']:
        try:
            ident = raw['id']
            if not isinstance(ident, str) or not COUNTRY.fullmatch(ident) or ident in found:
                continue
            index = raw.get('index')
            if not isinstance(index, str) or not re.fullmatch(rf'packs/{re.escape(ident)}/index\.[0-9a-f]{{16}}\.json', index):
                continue
            whole = _file_entry(raw['whole'], ident) if raw.get('whole') is not None else None
        except (KeyError, TypeError, ValueError):
            continue
        title = raw.get('title')
        found[ident] = {'id': ident, 'title': title if isinstance(title, str) and title.strip() else ident,
                        'bounds': _bounds(raw.get('bounds')), 'size': _size(raw.get('size')),
                        'sections': raw.get('sections') if isinstance(raw.get('sections'), int) else None,
                        'version': raw.get('version') if isinstance(raw.get('version'), str) else None,
                        'published': raw.get('published') if isinstance(raw.get('published'), str) else None,
                        'index': index, 'whole': whole}
    return sorted(found.values(), key=lambda c: (c['title'].casefold(), c['id']))


def parse_country(payload, country):
    """A country's index (packs/<country>/index.<hash>.json) as its regions, by id."""
    if not isinstance(payload, dict) or payload.get('schema') != COUNTRY_SCHEMA or payload.get('id') != country \
            or not isinstance(payload.get('sections'), list):
        raise ValueError(f'{country}: not its pack index')
    regions = {}
    for raw in payload['sections']:
        try:
            ident = raw['id']
            if not isinstance(ident, str) or not REGION.fullmatch(ident) or ident in regions:
                continue
            entry = _file_entry(raw, country, ident)
        except (KeyError, TypeError, ValueError):
            continue
        title = raw.get('title')
        regions[ident] = {'country': country, 'id': ident, 'bounds': _bounds(raw.get('bounds')),
                          'title': title if isinstance(title, str) and title.strip() else ident, **entry}
    return sorted(regions.values(), key=lambda r: r['id'])


def url(key, base=DOWNLOADS):
    """The download URL of a checked key: always under the catalogue's own https host."""
    if not allowed(base) or not isinstance(key, str) or '..' in key or key.startswith('/'):
        raise ValueError('published packs come from https only')
    return base.rstrip('/') + '/' + key


def allowed(address, base=DOWNLOADS):
    want, got = urlsplit(base), urlsplit(address)
    return got.scheme == 'https' and want.scheme == 'https' and (got.hostname or '').lower() == (want.hostname or '').lower()


# ------------------------------------------------------------------ coverage
def overlaps(a, b):
    """Two [w, s, e, n] boxes share some area (touching edges do not count)."""
    return a is not None and b is not None and a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def published_for(place, by_id, countries):
    """The published country id that holds `place`: the place itself, else its nearest published
    ancestor (a selection inside Oberbayern is in the Bayern pack). None when none is."""
    import places
    seen = set()
    while place and place not in seen:
        seen.add(place)
        try:
            ident = places.slug(place)
        except ValueError:
            ident = None
        if ident in countries:
            return ident
        place = (by_id.get(place) or {}).get('parent')
    return None


def cover(parts, by_id, countries, regions_of):
    """What of the catalogue covers a selection.

    parts: [(place id, box or None)], a plan's parts (area_plan.plan; box [w, s, e, n]) or one whole
    place with None; countries: {id: country} from parse_index; regions_of(country) -> its regions.
    Returns {'covered': every part has a published country, 'missing': places of the parts without,
    'countries': [id, ...], 'items': [{'country', 'region' (None: the whole pack), 'size', 'title'}]}.
    A whole place takes the whole pack when there is one; a box takes the regions it meets."""
    items, missing, used = {}, [], []
    for place, box in parts:
        ident = published_for(place, by_id, countries)
        if ident is None:
            missing.append(place)
            continue
        if ident not in used:
            used.append(ident)
        country = countries[ident]
        if box is None and country['whole']:
            items[(ident, None)] = {'country': ident, 'region': None, 'size': country['whole']['size'],
                                    'title': country['title']}
            continue
        for region in regions_of(ident):
            if box is None or overlaps(region['bounds'], box) or region['bounds'] is None:
                items.setdefault((ident, region['id']), {'country': ident, 'region': region['id'],
                                                         'size': region['size'], 'title': region['title']})
    # a whole pack already chosen makes its own regions redundant
    wholes = {c for c, r in items if r is None}
    chosen = [v for (c, r), v in items.items() if r is None or c not in wholes]
    return {'covered': not missing and bool(chosen), 'missing': missing, 'countries': used, 'items': chosen}


# ------------------------------------------------------------------ fetching the catalogue
def fetch_json(address, limit=INDEX_BYTES, timeout=20):
    import urllib.request
    import tls
    if not allowed(address):
        raise ValueError('the pack catalogue is read over https from its own host')
    request = urllib.request.Request(address, headers={'User-Agent': f'{country_fetch.USER_AGENT} EarthNG.exe',
                                                       'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout, context=tls.context()) as response:
        if not allowed(response.geturl()):
            raise ValueError('unexpected catalogue host')
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError('the pack catalogue is too large')
    return json.loads(payload.decode('utf-8-sig'))


class Catalog:
    """The live catalogue, read once a few minutes; a country's index is cached on disk under its
    key, which carries its hash and never changes."""

    def __init__(self, root, fetch=fetch_json, clock=time.monotonic):
        self.cache = Path(root) / 'downloads' / 'published'
        self.fetch, self.clock = fetch, clock
        self.lock = threading.Lock()
        self.read_at, self.rows = None, None

    def countries(self, refresh=False):
        """{id: country}; Unavailable when the catalogue cannot be read."""
        with self.lock:
            if not refresh and self.rows is not None and self.clock() - self.read_at < INDEX_SECONDS:
                return self.rows
        try:
            rows = parse_index(self.fetch(url('index.json')))
        except (OSError, ValueError) as exc:
            raise Unavailable(f'earthng.com pack catalogue is not reachable: {exc}') from exc
        with self.lock:
            self.rows, self.read_at = {c['id']: c for c in rows}, self.clock()
            return self.rows

    def regions(self, country):
        """The regions of a published country, from its index."""
        entry = self.countries().get(country)
        if entry is None:
            raise ValueError(f'{country} is not published')
        path = self.cache / entry['index']
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
            return parse_country(payload, country)
        except (OSError, ValueError):
            pass
        try:
            payload = self.fetch(url(entry['index']))
            regions = parse_country(payload, country)
        except (OSError, ValueError) as exc:
            raise Unavailable(f'{country}: its pack index is not reachable: {exc}') from exc
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix('.json.part')
            part.write_text(json.dumps(payload), encoding='utf-8')
            part.replace(path)
        except OSError:
            pass
        return regions

    def entry(self, country, region=None):
        """The file entry of a whole pack (region None) or of one region, re-read from the catalogue."""
        found = self.countries().get(country)
        if found is None:
            raise ValueError(f'{country} is not published')
        if region is None:
            if not found['whole']:
                raise ValueError(f'{country} is published by regions only')
            return {'country': country, 'region': None, 'title': found['title'], **found['whole']}
        for row in self.regions(country):
            if row['id'] == region:
                return {'region': region, **row}
        raise ValueError(f'{country} has no published region {region}')


# ------------------------------------------------------------------ in the game's mods folder
def target(entry, mods):
    return Path(mods) / 'mods' / entry['file']


def state(entry, mods):
    """'installed' (the catalogue's size), 'other' (another build: a local one, or an older
    publication) or 'missing'."""
    try:
        size = target(entry, mods).stat().st_size
    except OSError:
        return 'missing'
    return 'installed' if size == entry['size'] else 'other'


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def check_file(entry, path):
    """The download is the catalogue's file: its size, its sha256 (when the catalogue gives one),
    the marker the game reads, and nothing outside its country's folder or any Lua."""
    path = Path(path)
    if path.stat().st_size != entry['size']:
        raise ValueError(f"{entry['file']}: the size does not match the catalogue ({entry['size']} bytes)")
    if entry.get('sha256') and file_sha256(path) != entry['sha256']:
        raise ValueError(f"{entry['file']}: the file does not match the catalogue (sha256)")
    country, region = entry['country'], entry.get('region')
    root = f'earthng/countries/{country}/'
    marker = root + ('manifest.json' if region is None else f'sections/{region}/section.json')
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
    if marker not in names:
        raise ValueError(f"{entry['file']} is not the published pack (no {marker})")
    for name in names:
        if not name.startswith(root) or '..' in name.split('/') or '\\' in name or name.lower().endswith('.lua'):
            raise ValueError(f"{entry['file']} holds a file a country pack does not: {name}")


def download_path(root, entry):
    """downloads/published/<key>: the key's hash keeps two publications of a file apart."""
    return Path(root) / 'downloads' / 'published' / entry['key']


def fetch(entry, root, mods, emit=print, cancel=None, progress=None):
    """Download one published file, check it, install it into mods, drop the download. A file
    already installed with the catalogue's bytes is left as it is. Returns (path, 'installed' |
    'kept')."""
    final = target(entry, mods)
    if state(entry, mods) == 'installed' and (not entry.get('sha256') or file_sha256(final) == entry['sha256']):
        emit(f"{entry['file']} is already installed")
        if progress:
            progress(entry['size'])
        return final, 'kept'
    if final.exists():
        emit(f"{entry['file']} in mods is another build; it is replaced by the published one")
    download = download_path(root, entry)
    country_fetch.ensure_space(download.parent, entry['size'] + 2**26, f"Downloading {entry['file']}")
    emit(f"Downloading {entry['file']} ({entry['size'] / 2**20:.1f} MB) from {urlsplit(DOWNLOADS).hostname}")
    try:
        country_fetch.download(url(entry['key']), download, emit, cancel, progress=progress)
    except InterruptedError:
        raise
    except OSError as exc:              # offline, DNS, a server error after every resume
        raise OSError(f"{entry['file']} could not be downloaded ({exc or type(exc).__name__}). Check the "
                      'connection and press Retry: what has come so far is kept.') from exc
    try:
        check_file(entry, download)
    except (OSError, ValueError, zipfile.BadZipFile):
        download.unlink(missing_ok=True)      # never resume from a file that is not the catalogue's
        raise
    installed = country_fetch.install_zip(download, mods, entry['country'], section=entry.get('region'), cancel=cancel)
    download.unlink(missing_ok=True)
    emit(f'installed {installed.name}')
    return installed, 'installed'


def seconds(size):
    """Download and install times of `size` bytes, as the page's stage weights."""
    return [max(1, round(size / BYTES_PER_SECOND)), max(1, round(size / INSTALL_BYTES_PER_SECOND))]
