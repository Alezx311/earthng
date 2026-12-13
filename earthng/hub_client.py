"""Share an edit layer through the EarthNG hub, and install one from it (docs/EDITS_HUB.md).

The hub is earthng.com/api/hub/v1. Publishing needs an author key: the hub makes it once
(`register`), the client keeps it in %LOCALAPPDATA%\\EarthNG\\hub-author.json, never in the game
folder, a mod or a shared link. Only the layer the player chose is sent; drafts stay local.

    python earthng/hub_client.py register "Alias"
    python earthng/hub_client.py publish LAYER.json SLUG --title "Kyiv yards" [--catalog] [--parent REV]
    python earthng/hub_client.py show SLUG [REV]
    python earthng/hub_client.py install SLUG REV --mods "<BeamNG user folder>"

Installing never turns a layer on by itself: it lands in mods/ as earthng_edits_<slug>.zip,
checked against the revision's size and sha256 (layer_catalog.check_zip), and the player turns it
on, off and sets its order in the pause menu.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import layer_catalog
import pack_edits

HUB = os.environ.get('EARTHNG_HUB', 'https://earthng.com/api/hub/v1/')
SLUG = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
REVISION = re.compile(r'^[0-9a-f]{12}$')
AGENT = 'EarthNG hub client'


class HubError(Exception):
    def __init__(self, status, message, body=None):
        super().__init__(f'{status}: {message}')
        self.status, self.body = status, body or {}


def key_file():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.local' / 'share')
    return base / 'EarthNG' / 'hub-author.json'


def _call(method, path, body=None, key=None, hub=HUB, raw=False):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
    headers = {'User-Agent': AGENT, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    if key:
        headers['Authorization'] = f'Bearer {key}'
    request = urllib.request.Request(hub.rstrip('/') + '/' + path.lstrip('/'), data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            payload = answer.read()
            return (payload, dict(answer.headers)) if raw else json.loads(payload or b'{}')
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read() or b'{}')
        except ValueError:
            detail = {}
        raise HubError(error.code, detail.get('error') or error.reason, detail) from None


def register(alias, hub=HUB, path=None):
    """A new author key from the hub, kept in the user's app data. Returns the alias."""
    path = Path(path or key_file())
    if path.is_file():
        raise ValueError(f'{path} already holds an author key; remove it first to make a new author')
    answer = _call('POST', 'authors', {'alias': alias}, hub=hub)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.part')
    tmp.write_text(json.dumps({'hub': hub, 'alias': answer['alias'], 'key': answer['key']}), encoding='utf-8')
    os.replace(tmp, path)
    return answer['alias']


def author_key(path=None):
    path = Path(path or key_file())
    if not path.is_file():
        raise ValueError('no author key yet: run register first')
    return json.loads(path.read_text(encoding='utf-8'))['key']


def publish(layer, slug, *, title, description='', licence='ODbL-1.0', nature='fix', catalog=False, parent=None,
            base=None, min_client=None, rights_confirmed=False, hub=HUB, key=None):
    """Publish a layer document (checked here first, as the game checks it). A retry of the same
    content returns the revision it made. Returns the hub's answer: revision, url, status."""
    if not SLUG.match(slug):
        raise ValueError('a layer name is a-z, 0-9, - and _ (up to 64)')
    if not rights_confirmed:
        raise ValueError('confirm that you may share these edits and every model and style they name')
    pack_edits.check(layer)
    doc = {k: v for k, v in layer.items() if k in ('schema', 'title', 'author', 'license', 'note', 'edits', 'assets')}
    body = {'layer': doc, 'title': title, 'description': description, 'licence': licence, 'nature': nature,
            'visibility': 'catalog' if catalog else 'link', 'parent': parent, 'base': base or {},
            'minClient': min_client, 'rightsConfirmed': True}
    return _call('POST', f'layers/{slug}/revisions', body, key=key or author_key(), hub=hub)


def slug_for(name):
    """A hub layer name from a game layer's name (the game allows capitals; the hub does not)."""
    slug = re.sub(r'[^a-z0-9_-]+', '-', str(name).lower()).strip('-_')[:64].rstrip('-')
    return slug if SLUG.match(slug) else 'my-edits'


def current_revision(slug, hub=HUB):
    """The layer's current revision on the hub, None when the name is free or its last revision was withdrawn."""
    try:
        return show(slug, hub=hub)['manifest']['revision']
    except HubError as error:
        if error.status in (404, 410):
            return None
        raise


def share(layer, slug, *, title, hub=HUB, key=None, **options):
    """One-step publish for the app and the site: on top of the layer's current revision, and once
    more on top of a revision someone published in between. Returns the hub's answer with `link`."""
    parent = current_revision(slug, hub)
    try:
        answer = publish(layer, slug, title=title, parent=parent, hub=hub, key=key, **options)
    except HubError as error:
        if error.status != 409 or 'current' not in error.body:
            raise
        answer = publish(layer, slug, title=title, parent=error.body['current'], hub=hub, key=key, **options)
    site = hub.split('/api/')[0] if '/api/' in hub else hub.rstrip('/')
    return dict(answer, link=site + answer['url'])


def author(path=None):
    """{alias} of the author kept on this PC, or None."""
    path = Path(path or key_file())
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return {'alias': data['alias']}
    except (OSError, ValueError, KeyError):
        return None


def show(slug, revision=None, hub=HUB):
    return _call('GET', f'layers/{slug}' + (f'/revisions/{revision}' if revision else ''), hub=hub)


def zip_file(z):
    """The zip's file name from a hub manifest: a plain name, or it is not asked for."""
    name = str(z.get('file') or '')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,120}', name):
        raise ValueError('the hub names a layer file that is not a plain file name')
    return name


def install(slug, revision, mods, hub=HUB):
    """Download the revision's layer zip, check it against the hub's manifest and the game's rules,
    and put it into <mods>/mods atomically. Returns the installed path."""
    if not SLUG.match(slug) or not REVISION.match(revision):
        raise ValueError('bad layer or revision')
    manifest = show(slug, revision, hub)['manifest']
    z = manifest['zip']
    data, _ = _call('GET', f'layers/{slug}/revisions/{revision}/{zip_file(z)}', hub=hub, raw=True)
    entry = {'id': slug, 'size': z['size'], 'sha256': z['sha256']}
    # (the file's name is ours: the manifest's own could name any place on the disk)
    final = Path(mods) / 'mods' / layer_catalog.FILE.format(id=slug)
    final.parent.mkdir(parents=True, exist_ok=True)
    part = final.with_suffix('.zip.part')
    part.write_bytes(data)
    try:
        layer_catalog.check_zip(entry, part)
        os.replace(part, final)
    finally:
        part.unlink(missing_ok=True)
    return final


def fleet_key(path=None):
    """The build server's moderator key: EARTHNG_HUB_FLEET_KEY names the file (default
    ~/.earthng/hub-fleet.json, written like hub-author.json). It never goes into a pack or a log."""
    path = Path(path or os.environ.get('EARTHNG_HUB_FLEET_KEY') or Path.home() / '.earthng' / 'hub-fleet.json')
    if not path.is_file():
        raise ValueError(f'no fleet key at {path}')
    return json.loads(path.read_text(encoding='utf-8'))['key']


def builds(key, hub=HUB):
    """The hub's closed periods and their pack builds (moderators only; 1.3, HUB_WINDOWS)."""
    return _call('GET', 'builds', key=key, hub=hub)['builds']


def report_build(build, status, key, hub=HUB, **extra):
    """Tell the hub a build is running, published (index=<country index key>) or failed (error=...)."""
    body = dict({'status': status, 'fingerprint': build['fingerprint']}, **extra)
    return _call('POST', f'builds/{int(build["id"])}/status', body, key=key, hub=hub)


def layer_zip(slug, revision, hub=HUB):
    """A revision's layer zip, as bytes (the caller checks its sha256)."""
    if not SLUG.match(slug) or not REVISION.match(revision):
        raise ValueError('bad layer or revision')
    z = show(slug, revision, hub)['manifest']['zip']
    data, _ = _call('GET', f'layers/{slug}/revisions/{revision}/{zip_file(z)}', hub=hub, raw=True)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--hub', default=HUB)
    sub = parser.add_subparsers(dest='command', required=True)
    r = sub.add_parser('register')
    r.add_argument('alias')
    p = sub.add_parser('publish')
    p.add_argument('layer', type=Path)
    p.add_argument('slug')
    p.add_argument('--title', required=True)
    p.add_argument('--description', default='')
    p.add_argument('--licence', default='ODbL-1.0')
    p.add_argument('--variant', action='store_true', help='an author variant, not a fix of the real place')
    p.add_argument('--catalog', action='store_true', help='ask for a listing in the catalogue (after review)')
    p.add_argument('--parent')
    p.add_argument('--pack', help='the pack id the layer was made on')
    p.add_argument('--i-have-the-rights', action='store_true', dest='rights')
    s = sub.add_parser('show')
    s.add_argument('slug')
    s.add_argument('revision', nargs='?')
    i = sub.add_parser('install')
    i.add_argument('slug')
    i.add_argument('revision')
    i.add_argument('--mods', required=True, help="the game's user folder (holding mods/)")
    args = parser.parse_args(argv)
    try:
        if args.command == 'register':
            print(f'author {register(args.alias, hub=args.hub)}: key kept in {key_file()}')
        elif args.command == 'publish':
            layer = json.loads(args.layer.read_text(encoding='utf-8'))
            answer = publish(layer, args.slug, title=args.title, description=args.description, licence=args.licence,
                             nature='variant' if args.variant else 'fix', catalog=args.catalog, parent=args.parent,
                             base={'pack': args.pack} if args.pack else None, rights_confirmed=args.rights, hub=args.hub)
            print(json.dumps(answer, indent=1))
        elif args.command == 'show':
            print(json.dumps(show(args.slug, args.revision, args.hub), indent=1, ensure_ascii=False))
        else:
            print(install(args.slug, args.revision, args.mods, args.hub))
    except (HubError, ValueError) as error:
        print(f'hub: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
