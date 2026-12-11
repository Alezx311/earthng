"""The BeamNG adapter of earthng-adapter-v1: it delegates to the native release builder.

BeamNG is EarthNG's own target, so this adapter takes no geometry: no semantic snapshot and no
browser meshes. It needs the primary data of the region (the Geofabrik extract or Overpass, the DEM
tiles) and the pinned dependencies (the planet earthng_planet.zip of the release), and it runs the
same builder EarthNG.exe runs (country_fetch.py build, then pack_edits.py bake for each layer).
The game itself applies the edit layers (edits.lua), so every edit operation is supported.

Status stays 'technical' until a pack built this way is confirmed in a clean profile of the game
(earthng/test_world.py); pass that game version to mark the report 'supported'.

python earthng/adapter_beamng.py plan --place liechtenstein --bounds W S E N --out DIR [--layer EDITS.json]
python earthng/adapter_beamng.py build --place liechtenstein --bounds W S E N --out DIR [--layer ...]
       [--confirmed-game-version 0.38.x]

--out must be a staging folder, never the game's live mods folder.
"""
import argparse
import json
import sys
from pathlib import Path

import adapter_contract as contract
import pack_edits

ROOT = Path(__file__).resolve().parents[1]


class BeamngAdapter(contract.Adapter):
    name = 'beamng-native'
    target = 'beamng.drive'
    output_format = 'earthng-country-zip'
    status = 'technical'
    accepts = ('primary',)
    ops = contract.EDIT_OPS
    capabilities = {f: 'yes' for f in contract.FEATURES}
    substitutes = {}

    def requirements(self, planet_version):
        return {'primary': ['the region\'s OSM extract (Geofabrik .osm.pbf, or Overpass for a small area)',
                            'Terrarium DEM tiles (AWS Terrain Tiles)'],
                'pinned': [{'file': 'earthng_planet.zip', 'version': planet_version}],
                'refuses': ['semantic snapshots', 'browser meshes']}

    def plan(self, request, place, out_dir, layer_files=(), python=None):
        """The builder's commands for the request, nothing run: the pack, then each layer baked."""
        w, s, e, n = request['area']['bounds']
        py = python or sys.executable
        commands = [[py, str(ROOT / 'earthng' / 'country_fetch.py'), 'build', '--place', str(place),
                     '--box', repr(w), repr(s), repr(e), repr(n), '--mods', str(out_dir)]]
        for path in layer_files:
            commands.append([py, str(ROOT / 'earthng' / 'pack_edits.py'), 'bake', str(path),
                             str(Path(out_dir) / f'earthng_{place}.zip')])
        return {'contract': contract.CONTRACT, 'adapter': self.name, 'commands': commands,
                'requires': self.requirements(request['identity']['planet_version']),
                'check': self.check(request, source='primary')}

    def build(self, request, place, out_dir, layer_files=(), confirmed_game_version=None, live_mods=None):
        """Run the native builder into a staging folder and report its zip."""
        out = Path(out_dir).resolve()
        if live_mods is None:
            import country_fetch
            live_mods = country_fetch.default_mods()
        live = Path(live_mods).resolve()
        if out == live or live in out.parents or out == live / 'mods':
            raise contract.ContractError(f'{out} is the game\'s live folder: build into a staging folder')
        import subprocess
        out.mkdir(parents=True, exist_ok=True)
        before = {q: q.stat().st_mtime for q in out.glob('earthng_*.zip')}
        command = self.plan(request, place, out)['commands'][0]
        subprocess.run(command, cwd=ROOT, check=True)
        built = [q for q in out.glob('earthng_*.zip') if before.get(q) != q.stat().st_mtime]
        if len(built) != 1:
            raise contract.ContractError(f'the builder left {len(built)} new packs in {out}, expected one')
        path = built[0]
        for layer in layer_files:
            pack_edits.bake(path, pack_edits.read_layer(layer))
        check = self.check(request, source='primary')
        identity = dict(request['identity'], pack_sha256=contract.sha256_file(path), pack_pending=False)
        request = dict(request, identity=identity)
        return contract.make_report(
            self, path, request, check,
            dependencies=[{'file': 'earthng_planet.zip', 'version': request['identity']['planet_version']}],
            install='Copy the zip with earthng_planet.zip of the same release into the mods folder of the BeamNG user '
                    'folder (EarthNG.exe does this), then choose the place on the EarthNG map.',
            confirmed_game_version=confirmed_game_version,
            status='supported' if confirmed_game_version else 'technical')


def request_for(bounds, place, layer_files=(), release=None, planet_version=None):
    """A request for primary data: the identity names the release and planet; the pack does not
    exist yet, so its sha256 is the sha256 of the request's own canonical text (replaced by the
    built zip's in the report)."""
    import semantic_snapshot
    layers = []
    docs = []
    for path in layer_files:
        data = Path(path).read_bytes()
        doc = json.loads(data.decode('utf-8'))
        docs.append(doc)
        layers.append({'name': Path(path).stem, 'sha256': semantic_snapshot.sha256_bytes(data), 'source': 'file'})
    bounds = contract.validate_bounds(bounds)
    seed = contract.dump({'place': place, 'bounds': bounds, 'layers': layers})
    identity = {'pack_id': str(place), 'pack_sha256': semantic_snapshot.sha256_bytes(seed),
                'release': release or semantic_snapshot.git_release() or 'unknown',
                'planet_version': planet_version or semantic_snapshot.planet_version_from_source() or 'unknown',
                'osm_date': None, 'dem_date': None, 'edit_layers': layers, 'pack_pending': True}
    return contract.make_request(bounds, identity, BeamngAdapter.target, contract.layer_ops(docs))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('command', choices=('plan', 'build'))
    p.add_argument('--place', required=True)
    p.add_argument('--bounds', type=float, nargs=4, required=True, metavar=('WEST', 'SOUTH', 'EAST', 'NORTH'))
    p.add_argument('--out', required=True)
    p.add_argument('--layer', action='append', default=[])
    p.add_argument('--release')
    p.add_argument('--planet-version')
    p.add_argument('--confirmed-game-version')
    a = p.parse_args(argv)
    request = request_for(a.bounds, a.place, a.layer, a.release, a.planet_version)
    adapter = BeamngAdapter()
    if a.command == 'plan':
        print(json.dumps(adapter.plan(request, a.place, a.out, a.layer), indent=1, ensure_ascii=True))
        return 0
    report = adapter.build(request, a.place, a.out, a.layer, a.confirmed_game_version)
    contract.write_json(report, Path(a.out) / (Path(report['output']['file']).stem + '.report.json'))
    print(json.dumps({'file': report['output']['file'], 'sha256': report['output']['sha256'], 'status': report['status']}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
