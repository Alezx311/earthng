"""Build an area requested on earthng.com with the pinned release builder, check it, publish it.

The orchestration (this file, the queue) moves with the server's `deploy` branch; the builder does not.
`cloud/release-pin.json` names the release commit, and the build runs in a detached worktree of that
commit (`out/releases/<commit>`), so a pack requested today is built by the same code as the release's
EarthNG.exe. The worktree shares `data/` (PBFs, Geofabrik index) and the DEM cache with this checkout.

The area goes the way EarthNG.exe builds a selection: `area_plan.plan` → `selection_build.build`, with
the release defaults for look and layers and the regional PBF as the source (Map detail needs it).

python earthng/release_area.py prepare [--native]      the worktree (and its native tools)
python earthng/release_area.py build MARKER.json [--publish]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import area_requests
import pack_manifest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DRIVER = HERE / 'release_area_build.py'
RESULTS = 'areas/'


class AreaRefused(ValueError):
    """The area cannot be built for the public (no source, too large): not worth a retry."""


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', *args], cwd=str(cwd), text=True, stderr=subprocess.STDOUT).strip()


def _link(link, target):
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.exists() or link.is_symlink():
        return
    target.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        subprocess.check_call(['cmd', '/c', 'mklink', '/J', str(link), str(target)], stdout=subprocess.DEVNULL)
    else:
        link.symlink_to(target, target_is_directory=True)


def checkout(root=ROOT, commit=None, native=False, emit=print):
    """The worktree of the pinned builder commit, made once and checked on every use."""
    root = Path(root)
    commit = commit or area_requests.pin(root)['builderCommit']
    path = root / 'out' / 'releases' / commit[:12]
    if not (path / 'earthng' / 'country_fetch.py').is_file():
        if path.exists():
            shutil.rmtree(path)
        emit(f'release builder: worktree {commit[:12]}')
        git('worktree', 'add', '--detach', str(path), commit, cwd=root)
    head = git('rev-parse', 'HEAD', cwd=path)
    if head != commit:
        raise RuntimeError(f'{path} is at {head[:12]}, not the pinned {commit[:12]}')
    if git('status', '--porcelain', '--untracked-files=no', cwd=path):
        raise RuntimeError(f'{path} has local changes: the release builder must be the pinned commit as is')
    _link(path / 'data', root / 'data')
    _link(path / 'out' / 'world' / 'cache', root / 'out' / 'world' / 'cache')
    if native:
        cargo = Path.home() / '.cargo' / 'bin' / 'cargo'
        subprocess.check_call([str(cargo) if cargo.is_file() else 'cargo', 'build', '--release', '--locked',
                               '--workspace', '--exclude', 'app'], cwd=str(path / 'rust'))
    return path


def native_ready(release):
    names = ('earthng-mapbuilder', 'earthng-mapbuilder.exe')
    return any((release / where / name).is_file() for where in ('bin', 'rust/target/release') for name in names)


def run_driver(release, area, mods, emit=print):
    """Run the release builder on the area in its own process; returns the driver's result."""
    environ = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    if not native_ready(release):
        # the release export needs the native Map Builder (build_country._add_far refuses without it)
        raise RuntimeError(f'{release} has no native Map Builder: run release_area.py prepare --native first')
    args = json.dumps({'release_root': str(release), 'bounds': area['bounds'], 'mods': str(mods)})
    proc = subprocess.Popen([sys.executable, str(DRIVER), args], cwd=str(release), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=environ)
    result = None
    with proc.stdout:
        for line in proc.stdout:
            line = line.rstrip('\n')
            if line.startswith('RESULT '):
                result = json.loads(line[7:])
            else:
                emit(line)
    code = proc.wait()
    if result and result.get('refused'):
        raise AreaRefused(result['refused'])
    if code != 0 or not result:
        raise RuntimeError(f'the release builder ended with {code}')
    return result


def bake_edits(refs, paths, work, emit=print):
    """Put each requested edit layer revision into every built ZIP (pack_edits.bake), in order.
    Each layer comes from the hub and must be the revision and zip sha256 the request names."""
    if not refs:
        return []
    import zipfile
    import hub_client
    import pack_edits
    out = []
    for ref in refs:
        name, rest = ref.split('@')
        revision, sha = rest.split(':')
        got = hub_client.install(name, revision, Path(work) / 'layers')
        if hub_client.layer_catalog.file_sha256(got) != sha:
            raise AreaRefused(f'{name}@{revision} is not the layer the request named')
        with zipfile.ZipFile(got) as archive:
            doc = json.loads(archive.read(pack_edits.ENTRY.format(name=name)).decode('utf-8'))
        for path in paths:
            if name in pack_edits.baked(path):
                raise AreaRefused(f'{path.name} already carries a layer named {name}')
            pack_edits.bake(path, doc, name)
        emit(f'baked {name}@{revision} ({len(doc["edits"])} edits)')
        out.append({'layer': name, 'revision': revision, 'zipSha256': sha, 'edits': len(doc['edits'])})
    return out


def asset_policy(paths):
    """What the provenance check says about each ZIP in the BeamNG pack channel (asset_registry.py).
    A rejection is recorded, not hidden: the manifest says the pack is not clean."""
    import asset_registry
    results = []
    for path in paths:
        checked = asset_registry.check(str(path), 'beamng-pack')
        results.append({'file': Path(path).name, 'rejected': len(checked.problems), 'warnings': len(checked.warnings),
                        'kinds': sorted({p['kind'] for p in checked.problems})})
    return {'registry': 'earthng-asset-registry-v1', 'channel': 'beamng-pack',
            'clean': all(r['rejected'] == 0 for r in results), 'files': results}


def build(marker, root=ROOT, emit=print, work=None):
    """Build and check the area of a request marker. Returns (manifest, zip paths)."""
    root = Path(root)
    pin = area_requests.pin(root)
    try:
        area = area_requests.read_marker(marker, root)
    except ValueError as error:
        raise AreaRefused(str(error)) from None
    release = checkout(root, pin['builderCommit'], emit=emit)
    work = Path(work or root / 'out' / 'areas' / area['key'])
    mods = work / 'user'
    if (mods / 'mods').exists():
        shutil.rmtree(mods / 'mods')
    (mods / 'mods').mkdir(parents=True)
    started = time.monotonic()
    result = run_driver(release, area, mods, emit)
    paths = [Path(p) for p in result['paths']]
    baked = bake_edits(area.get('edits') or [], paths, work, emit)
    sources = [{'kind': 'osm', 'id': s['place'], 'extract': s.get('pbf'), 'date': s.get('date')} for s in result['sources']]
    sources.append({'kind': 'dem', 'id': 'terrarium', 'date': None})
    manifest = pack_manifest.make(paths, bounds=area['bounds'], pin=pin, builder=pin['builderCommit'],
                                  sources=sources, asset_policy=asset_policy(paths))
    manifest['request'] = {'id': area['id'], 'key': area['key'], 'submitted': area['submitted'],
                           'parts': len(result.get('parts', [])), 'build_s': round(time.monotonic() - started)}
    if baked:
        manifest['edits'] = baked
    manifest['orchestration'] = git('rev-parse', '--short', 'HEAD', cwd=root)
    if not manifest['profile']['complete']:
        raise RuntimeError('the built pack misses layers of the release profile or its Map detail')
    return manifest, paths


def publish(api, bucket, manifest, paths, emit=print):
    """ZIPs under immutable keys first, the manifest (the pointer the site reads) last."""
    import cloud
    key = manifest['request']['key']
    names = {}
    for path in paths:
        entry = next(f for f in manifest['files'] if f['file'] == path.name)
        target = f"{RESULTS}{key}/{entry['sha256'][:16]}/{path.name}"
        cloud.put(api, bucket, target, path, 'immutable')
        names[path.name] = target
        emit(f'published {target}')
    for entry in manifest['files']:
        entry['key'] = names[entry['file']]
    data = json.dumps(manifest, ensure_ascii=False, indent=1).encode('utf-8')
    cloud.put(api, bucket, f'{RESULTS}{key}/manifest.json', data, 'index')
    emit(f'published {RESULTS}{key}/manifest.json')
    return f'{RESULTS}{key}/manifest.json'


def published(api, bucket, key):
    import cloud
    return cloud.fetch(api, bucket, f'{RESULTS}{key}/manifest.json') is not None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare', help='make the release worktree')
    p.add_argument('--native', action='store_true', help='also build its native tools (cargo)')
    b = sub.add_parser('build', help='build the area of a request marker')
    b.add_argument('marker', type=Path)
    b.add_argument('--publish', action='store_true')
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):     # builder lines carry km², a cp1251 console cannot print them
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    if args.command == 'prepare':
        print(checkout(native=args.native))
        return 0
    manifest, paths = build(json.loads(args.marker.read_text(encoding='utf-8')))
    saved = paths[0].parent.parent.parent / 'manifest.json'      # out/areas/<key>/manifest.json
    saved.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'manifest: {saved}')
    if args.publish:
        import cloud
        publish(cloud.store(), cloud.resources()['buckets'][0]['name'], manifest, paths)
    print(json.dumps({k: manifest[k] for k in ('release', 'builder', 'profile', 'files')}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
