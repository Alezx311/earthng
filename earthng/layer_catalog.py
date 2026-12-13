"""The catalogue of shared edit layers: layers other players made, to install in one click.

    .venv\\Scripts\\python.exe earthng\\layer_catalog.py entry <earthng_edits_name.zip> <url> --title "..." --author "..."

prints the catalogue row of a layer zip (edit_layers.share_layer makes one) published at url. The
catalogue is earthng/layer_catalog.json in the repository: a layer is added by a pull request with
its row (docs/PACK_EDITS.md). EarthNG.exe reads the live list from GitHub (CATALOG_URL), falls back
to the copy it carries, downloads a chosen layer, checks its size, sha256 and contents (one
earthng/edits/<id>/edits.json that pack_edits.check accepts, nothing else), and installs it as
<user folder>/mods/earthng_edits_<id>.zip: the game reads it as a shared layer (editstore.lua),
which the pause menu's Edits tab turns on and off.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pack_edits  # noqa: E402

SCHEMA = 'earthng-layer-catalog-v1'
CATALOG = HERE / 'layer_catalog.json'
CATALOG_URL = 'https://raw.githubusercontent.com/Alezx311/earthng/master/earthng/layer_catalog.json'
HOSTS = {'github.com', 'raw.githubusercontent.com', 'objects.githubusercontent.com'}
ID = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
MAX_SIZE = 20 * 2**20          # a layer of 20000 edits zips to a few MB
MAX_ROWS = 500
FILE = 'earthng_edits_{id}.zip'


def allowed_url(url):
    parts = urlsplit(str(url))
    return parts.scheme == 'https' and (parts.hostname or '').lower() in HOSTS


def _text(entry, key, most, need=False):
    v = entry.get(key)
    if v is None and not need:
        return None
    if not isinstance(v, str) or not v.strip() or len(v) > most:
        raise ValueError(f'{entry.get("id")}: bad {key}')
    return v.strip()


def check_entry(entry):
    """A catalogue row as the service may use it, or ValueError."""
    if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not ID.match(entry['id']):
        raise ValueError('a row needs an id: a-z, 0-9, - and _')
    ident = entry['id']
    url, size, sha = entry.get('url'), entry.get('size'), entry.get('sha256')
    if not allowed_url(url):
        raise ValueError(f'{ident}: the URL is a GitHub file (https)')
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_SIZE:
        raise ValueError(f'{ident}: bad size')
    if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha):
        raise ValueError(f'{ident}: bad sha256')
    out = {'id': ident, 'title': _text(entry, 'title', 120, True), 'url': url, 'size': size, 'sha256': sha,
           'file': FILE.format(id=ident)}
    for key, most in (('author', 80), ('description', 600), ('pack', 64)):
        v = _text(entry, key, most)
        if v:
            out[key] = v
    area = entry.get('area')
    if area is not None:
        ok = (isinstance(area, list) and len(area) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in area)
              and -90 <= area[0] < area[2] <= 90 and -180 <= area[1] < area[3] <= 180)
        if not ok:
            raise ValueError(f'{ident}: area is [south, west, north, east]')
        out['area'] = [float(v) for v in area]
    edits = entry.get('edits')
    if isinstance(edits, int) and not isinstance(edits, bool) and 0 < edits <= pack_edits.MAX:
        out['edits'] = edits
    return out


def parse(payload):
    """The rows of a catalogue document that check out (a bad row is left out, never trusted)."""
    if not isinstance(payload, dict) or payload.get('schema') != SCHEMA or not isinstance(payload.get('layers'), list):
        return []
    found = {}
    for entry in payload['layers'][:MAX_ROWS]:
        try:
            row = check_entry(entry)
        except ValueError:
            continue
        found.setdefault(row['id'], row)
    return list(found.values())


def load(path=CATALOG):
    try:
        return parse(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return []


def fetch_list(url=CATALOG_URL, fallback=CATALOG, timeout=15):
    """The live catalogue from GitHub, or the copy this runtime carries: (rows, 'live'|'local')."""
    if allowed_url(url):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'EarthNG layer catalogue'})
            with urllib.request.urlopen(req, timeout=timeout) as answer:
                text = answer.read(4 * 2**20)
            return parse(json.loads(text.decode('utf-8'))), 'live'
        except (OSError, ValueError):
            pass
    return load(fallback), 'local'


def target(entry, mods):
    return Path(mods) / 'mods' / entry['file']


def state(entry, mods):
    """'installed' (this very file), 'other' (another version of the layer) or 'missing'."""
    path = target(entry, mods)
    try:
        size = path.stat().st_size
    except OSError:
        return 'missing'
    return 'installed' if size == entry['size'] and file_sha256(path) == entry['sha256'] else 'other'


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def check_zip(entry, path):
    """The file is the row's (size, sha256) and a layer zip: one earthng/edits/<id>/edits.json the
    game accepts, nothing else. Returns how many edits it holds."""
    path = Path(path)
    if path.stat().st_size != entry['size']:
        raise ValueError(f"{entry['id']}: the size does not match the catalogue")
    if file_sha256(path) != entry['sha256']:
        raise ValueError(f"{entry['id']}: the file does not match the catalogue")
    want = pack_edits.ENTRY.format(name=entry['id'])
    with zipfile.ZipFile(path) as archive:
        # (every entry counts: a name ending in "/" can carry bytes too, and the game mounts them)
        if archive.namelist() != [want]:
            raise ValueError(f"{entry['id']}: a layer zip holds only {want}")
        info = archive.getinfo(want)
        if info.file_size > 64 * 2**20:
            raise ValueError(f"{entry['id']}: the layer is too large")
        try:
            doc = json.loads(archive.read(want).decode('utf-8'))
        except RecursionError:
            raise ValueError(f"{entry['id']}: the layer is not a layer document") from None
    return len(pack_edits.check(doc))


def download(url, dest, size, timeout=60):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + '.part')
    req = urllib.request.Request(url, headers={'User-Agent': 'EarthNG layer catalogue'})
    with urllib.request.urlopen(req, timeout=timeout) as answer, part.open('wb') as out:
        got = 0
        while True:
            chunk = answer.read(1 << 16)
            if not chunk:
                break
            got += len(chunk)
            if got > size:
                raise ValueError('the file is larger than the catalogue says')
            out.write(chunk)
    os.replace(part, dest)
    return dest


def install(entry, root, mods, fetch=download):
    """Download the layer into <root>/downloads, check it, put it into <mods>/mods. Returns its path."""
    folder = Path(root) / 'downloads'
    got = fetch(entry['url'], folder / entry['file'], entry['size'])
    try:
        check_zip(entry, got)
        final = target(entry, mods)
        final.parent.mkdir(parents=True, exist_ok=True)
        tmp = final.with_suffix('.zip.part')
        tmp.write_bytes(Path(got).read_bytes())
        os.replace(tmp, final)
        return final
    finally:
        Path(got).unlink(missing_ok=True)


def remove(entry, mods):
    path = target(entry, mods)
    if path.is_file():
        path.unlink()
        return True
    return False


def entry_for(path, url, title, author=None, description=None, pack=None):
    """The catalogue row of a layer zip (earthng_edits_<id>.zip) published at url."""
    path = Path(path)
    m = re.fullmatch(r'earthng_edits_([a-z0-9][a-z0-9_-]{0,63})\.zip', path.name)
    if not m:
        raise ValueError('a layer zip is named earthng_edits_<id>.zip (a-z, 0-9, - and _)')
    ident = m.group(1)
    row = {'id': ident, 'title': title, 'url': url, 'size': path.stat().st_size, 'sha256': file_sha256(path)}
    if author:
        row['author'] = author
    if description:
        row['description'] = description
    if pack:
        row['pack'] = pack
    entry = check_entry(row)
    entry['edits'] = check_zip(entry, path)
    entry.pop('file')
    return entry


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    e = sub.add_parser('entry', help='the catalogue row of a layer zip')
    e.add_argument('zip', type=Path)
    e.add_argument('url')
    e.add_argument('--title', required=True)
    e.add_argument('--author')
    e.add_argument('--description')
    e.add_argument('--pack')
    sub.add_parser('list', help='the live catalogue')
    a = p.parse_args()
    if a.cmd == 'entry':
        print(json.dumps(entry_for(a.zip, a.url, a.title, a.author, a.description, a.pack), ensure_ascii=False, indent=2))
    else:
        rows, where = fetch_list()
        print(f'{len(rows)} layers ({where})')
        for row in rows:
            print(f"{row['id']}: {row['title']} ({row['size']} bytes) {row['url']}")


if __name__ == '__main__':
    main()
