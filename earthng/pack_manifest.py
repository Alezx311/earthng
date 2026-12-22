"""The readiness manifest of a built pack (earthng-pack-manifest-v1): what was built, by which pinned
release, from which sources, and that the ZIP was checked. It lies beside the ZIP on the server and the
site reads it before calling a pack ready (EarthNG-site `src/area-requests.ts` `readiness`).

A pack is checked before its manifest exists: the ZIP opens and its CRCs hold, it carries one EarthNG
country manifest, the layers of the release profile are switched on, the Map detail data is present, the
credits travel with it. Nothing here can say the pack plays like the release reference in the game:
`parity` stays null until a reference comparison (`pack_parity.py`) and a game run fill it in.

python earthng/pack_manifest.py check PACK.zip
python earthng/pack_manifest.py make PACK.zip --bounds W,S,E,N --out manifest.json
"""
import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'earthng-pack-manifest-v1'
COUNTRY = re.compile(r'^earthng/countries/([^/]+)/manifest\.json$')
# A regional section cut from a country pack (pack_sections.py) carries its own manifest and map.
SECTION = re.compile(r'^earthng/countries/([^/]+)/sections/([^/]+)/section\.json$')


class PackProblem(ValueError):
    pass


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def inspect(path):
    """What the ZIP holds, or PackProblem: the country manifest, Map detail, credits."""
    path = Path(path)
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as error:
        raise PackProblem(f'{path.name}: not a readable ZIP ({error})') from None
    with archive:
        broken = archive.testzip()
        if broken is not None:
            raise PackProblem(f'{path.name}: entry {broken} fails its CRC')
        names = archive.namelist()
        countries = [m for m in map(COUNTRY.match, names) if m]
        sections = [m for m in map(SECTION.match, names) if m]
        if len(countries) + len(sections) != 1:
            raise PackProblem(f'{path.name}: {len(countries) + len(sections)} country or section manifests, expected one')
        found = (countries or sections)[0]
        ident = found.group(1) if countries else found.group(1) + '/' + found.group(2)
        kind = 'earthng-country' if countries else 'earthng-section'
        try:
            country = json.loads(archive.read(found.group(0)).decode('utf-8'))
        except ValueError:
            raise PackProblem(f'{path.name}: the pack manifest is not JSON') from None
        if country.get('kind') != kind:
            raise PackProblem(f'{path.name}: the manifest is not an EarthNG {kind[8:]}')
        base = found.group(0).rsplit('/', 1)[0] + '/'
        bad = [n for n in names if not n.startswith(('earthng/countries/', 'earthng/edits/'))]
        if bad:
            raise PackProblem(f'{path.name}: entries outside earthng/countries: {bad[:3]}')
        if any(n.endswith('.lua') for n in names):
            raise PackProblem(f'{path.name}: a pack must not carry Lua')
        return {
            'id': ident,
            'country': country,
            'map_detail': base + 'map/index.json' in names,
            'credits': base + 'CREDITS.txt' in names or bool(country.get('credits')),
            'kind': kind,
            'entries': len(names),
            'regions': [r.get('id') for r in country.get('regions', [])],
            'edits': sorted({n.split('/')[2] for n in names if n.startswith('earthng/edits/')}),
        }


def make(paths, *, bounds, pin, builder, sources, keys=None, asset_policy=None):
    """The manifest for the built ZIPs (one per section of the area); PackProblem when a ZIP fails."""
    files, coverage, layers, details, credits = [], [], {}, [], []
    for path in map(Path, paths):
        seen = inspect(path)
        country = seen['country']
        for key, value in (country.get('include') or {}).items():
            layers[key] = layers.get(key, True) and bool(value)
        details.append(seen['map_detail'])
        coverage.extend(country.get('coverage') or [])
        for credit in country.get('credits') or []:
            if credit not in credits:
                credits.append(credit)
        entry = {'file': path.name, 'size': path.stat().st_size, 'sha256': sha256(path),
                 'country': seen['id'], 'regions': seen['regions']}
        if keys and path.name in keys:
            entry['key'] = keys[path.name]
        files.append(entry)
    wanted = pin['profile']['layers']
    complete = all(layers.get(k) is v for k, v in wanted.items()) and bool(details) and all(details)
    planet = pin['planet']
    dependencies = [{'id': 'planet', 'file': planet['file'], 'version': planet['version'], 'sha256': planet['sha256'],
                     'size': planet['size'], 'required': True, 'url': planet['url']}]
    dependencies += [{'id': a['id'], 'file': a['file'], 'sha256': a['sha256'], 'size': a['size'],
                      'required': bool(a.get('required')), 'url': a['url']} for a in pin.get('addons', [])]
    return {
        'schema': SCHEMA,
        'release': pin['release'],
        'planet': pin['planet']['version'],
        'minimumPlanet': pin['minimum']['fullPack']['planet'],
        'builder': builder,
        'bounds': list(bounds),
        'coverage': [[round(v, 6) for v in box] for box in coverage],
        'profile': {'id': pin['profile']['id'], 'layers': layers, 'mapDetail': bool(details) and all(details),
                    'complete': complete},
        'dependencies': dependencies,
        'files': files,
        'sources': sources,
        'credits': credits,
        'assetPolicy': asset_policy,
        'parity': None,
        'install': ['Install the EarthNG planet ' + pin['planet']['version'] + ' (EarthNG.exe does it).',
                    'Put the pack ZIP in the BeamNG.drive mods folder.',
                    'Optional: earthng_flora.zip beside it for the detailed vegetation.'],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    c = sub.add_parser('check', help='check a pack ZIP')
    c.add_argument('pack', nargs='+')
    m = sub.add_parser('make', help='write the readiness manifest of pack ZIPs')
    m.add_argument('pack', nargs='+')
    m.add_argument('--bounds', required=True, help='west,south,east,north')
    m.add_argument('--builder', default='unknown')
    m.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'check':
            for pack in args.pack:
                seen = inspect(pack)
                print(f"{pack}: {seen['id']}, {seen['entries']} entries, Map detail {'yes' if seen['map_detail'] else 'no'}, "
                      f"layers {seen['country'].get('include')}")
            return 0
        pin = json.loads((ROOT / 'cloud' / 'release-pin.json').read_text(encoding='utf-8'))
        doc = make(args.pack, bounds=[float(v) for v in args.bounds.split(',')], pin=pin, builder=args.builder,
                   sources=[])
    except PackProblem as problem:
        print(f'not ready: {problem}', file=sys.stderr)
        return 1
    text = json.dumps(doc, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + '\n', encoding='utf-8')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
