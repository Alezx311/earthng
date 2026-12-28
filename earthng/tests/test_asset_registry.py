"""The asset registry: stock paths, unknown files and FoliMesh per channel are rejected with their chain."""
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

import asset_registry as ar

OWN_DAE = b'<COLLADA><library_materials><material id="e2r_kiosk_0" name="e2r_kiosk_0"/></library_materials></COLLADA>'


def registry():
    """A small registry: one own model, one FoliMesh family, one CC0 set, the real policy."""
    data = {
        'schema': ar.SCHEMA, 'channels': ar.CHANNELS,
        'policy': {**json.loads(json.dumps(ar.POLICY)),
                   'stock': {**ar.POLICY['stock'], 'levels': ['east_coast_usa', 'italy'],
                             'materialNames': ['oak_leaves_01']}},
        'assets': {
            'kyiv3d/kiosk': {'origin': 'fal', 'channels': ar.ALL, 'provenance': 'complete',
                             'outputs': ['art/shapes/earthng/kyiv3d/kiosk/**'],
                             'files': [{'path': 'art/shapes/earthng/kyiv3d/kiosk/kiosk.dae',
                                        'sha256': ar.sha256(OWN_DAE)}]},
            'folimesh-flora': {'origin': 'folimesh', 'channels': ['beamng-pack'], 'provenance': 'complete',
                               'outputs': ['art/shapes/earthng/flora/**'],
                               'forbidExtensions': {c: ar.FOLIMESH_FORBID for c in ar.ALL},
                               'members': {'oak_s1': ['oak', 1, 80, 'real', None]}},
            'cc0-textures': {'origin': 'cc0', 'channels': ar.ALL, 'provenance': 'complete', 'library': 'data/textures',
                             'members': {'road_worn': ['Asphalt026C', 'https://ambientcg.com/', 'CC0-1.0']},
                             'outputs': []},
            'own-textures': {'origin': 'fal', 'channels': ar.ALL, 'provenance': 'incomplete', 'library': 'data/textures',
                             'members': {'own_lawn': {'steps': [['fal-ai/patina/material', 7, 'r1', 'prompt']]},
                                         'own_bad': {'steps': [], 'provenance': 'incomplete'}},
                             'outputs': []},
            'web-preview': {'origin': 'procedural', 'channels': ['web'], 'provenance': 'complete', 'outputs': []},
        }}
    return ar.Registry(data)


def make_zip(path, files):
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.reg = registry()

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, artifact, channel, strict=False):
        return ar.Check(self.reg, channel, strict).run(artifact)

    def kinds(self, result):
        return sorted({p['kind'] for p in result.problems})

    def test_stock_path_rejected_with_chain(self):
        forest = {'e2r_oak': {'name': 'e2r_oak', 'class': 'TSForestItemData',
                              'shapeFile': '/levels/east_coast_usa/art/shapes/trees/trees_oak/tree_oak_sml_a.dae'}}
        art = make_zip(self.dir / 'earthng_static_x.zip', {
            'levels/x/art/forest/managedItemData.json': json.dumps(forest),
            'levels/x/forest/e2r_oak.forest4.json': json.dumps({'type': 'e2r_oak', 'pos': [0, 0, 0]}) + '\n',
        })
        result = self.run_check(art, 'beamng-pack')
        self.assertEqual(self.kinds(result), ['stock-reference'])
        chain = result.problems[0]['chain']
        self.assertEqual(chain, ['earthng_static_x.zip', 'levels/x/forest/e2r_oak.forest4.json (type e2r_oak)',
                                 'levels/x/art/forest/managedItemData.json', 'e2r_oak.shapeFile',
                                 '/levels/east_coast_usa/art/shapes/trees/trees_oak/tree_oak_sml_a.dae'])
        self.assertIn('east_coast_usa', result.problems[0]['why'])
        # the planet may name it: the player's game has it
        planet = self.run_check(art, 'beamng-planet')
        self.assertEqual(planet.problems, [])
        self.assertEqual(planet.allowed['stock runtime reference'], 1)

    def test_stock_material_and_texture_in_definitions(self):
        mats = {'oak_leaves_01': {'name': 'oak_leaves_01', 'class': 'Material',
                                  'Stages': [{'baseColorMap': '/assets/materials/tree/oak/t_oak_leaves_b.color.png'}]},
                'BNGGrass': {'name': 'BNGGrass', 'class': 'Material', 'Stages': [{}]}}
        art = make_zip(self.dir / 'pack.zip', {'levels/x/art/main.materials.json': json.dumps(mats)})
        result = self.run_check(art, 'beamng-pack')
        self.assertEqual(self.kinds(result), ['stock-reference', 'unknown-material'])
        chains = [' > '.join(p['chain']) for p in result.problems]
        self.assertIn('pack.zip > levels/x/art/main.materials.json > oak_leaves_01.Stages[0].baseColorMap > '
                      '/assets/materials/tree/oak/t_oak_leaves_b.color.png', chains)
        self.assertIn('pack.zip > levels/x/art/main.materials.json > material "BNGGrass"', chains)

    def test_unknown_file_rejected(self):
        art = make_zip(self.dir / 'pack.zip', {'art/shapes/somebody/thing.dae': b'<COLLADA/>',
                                              'art/shapes/somebody/thing.color.png': b'png'})
        result = self.run_check(art, 'beamng-pack')
        self.assertEqual(self.kinds(result), ['unknown-provenance'])
        self.assertEqual(sorted(p['chain'][-1] for p in result.problems),
                         ['art/shapes/somebody/thing.color.png', 'art/shapes/somebody/thing.dae'])

    def test_folimesh_per_channel(self):
        files = {'art/shapes/earthng/flora/trees/oak/oak_s1.cdae': b'\x00shape\x00',
                 'art/shapes/earthng/flora/trees/oak/oak_s1.dae.imposter.dds': b'dds',
                 'art/shapes/earthng/flora/trees/oak/main.materials.json':
                     json.dumps({'e2rfl_oak_bark': {'name': 'e2rfl_oak_bark', 'class': 'Material', 'Stages': [{}]}})}
        art = make_zip(self.dir / 'earthng_flora.zip', files)
        self.assertEqual(self.run_check(art, 'beamng-pack').problems, [])
        web = self.run_check(art, 'web')
        self.assertEqual(self.kinds(web), ['folimesh-channel'])
        self.assertEqual(len(web.problems), 3)
        # the licence allows no Collada even in a BeamNG pack
        raw = make_zip(self.dir / 'raw.zip', {**files, 'art/shapes/earthng/flora/trees/oak/oak_s1.dae': b'<COLLADA/>'})
        self.assertEqual(self.kinds(self.run_check(raw, 'beamng-pack')), ['licence-format'])

    def test_registered_own_asset_passes(self):
        folder = self.dir / 'out'
        (folder / 'art/shapes/earthng/kyiv3d/kiosk').mkdir(parents=True)
        (folder / 'art/shapes/earthng/kyiv3d/kiosk/kiosk.dae').write_bytes(OWN_DAE)
        (folder / 'art/shapes/earthng/kyiv3d/kiosk/main.materials.json').write_text(json.dumps(
            {'e2r_kiosk_0': {'name': 'e2r_kiosk_0', 'class': 'Material',
                             'Stages': [{'baseColorMap': '/art/shapes/earthng/kyiv3d/kiosk/k.color.png'}]}}))
        (folder / 'art/shapes/earthng/kyiv3d/kiosk/k.color.png').write_bytes(b'png')
        for channel in ('web', 'beamng-pack', 'beamng-planet'):
            result = self.run_check(folder, channel)
            self.assertEqual(result.problems, [], channel)
            self.assertEqual(result.warnings, [], channel)

    def test_web_index(self):
        index = {'schema': ar.PREVIEW_SCHEMA, 'revision': 'abc', 'atlas': 'atlas.webp', 'grid': 'climate.bin',
                 'materials': {'lawn': {'file': 'lawn.webp', 'sourceId': 'own_lawn'},
                               'asphalt': {'file': 'asphalt.webp', 'sourceId': 'road_worn'}}}
        path = self.dir / 'index.json'
        path.write_text(json.dumps(index))
        self.assertEqual(self.run_check(path, 'web').problems, [])
        index['materials']['bark'] = {'file': 'bark.webp', 'sourceId': 'oak_s1'}        # a FoliMesh member
        index['materials']['mystery'] = {'file': 'm.webp', 'sourceId': 'nobody_knows'}
        index['materials']['bad'] = {'file': 'b.webp', 'sourceId': 'own_bad'}
        self.reg.library['oak_s1'] = 'folimesh-flora/oak_s1'
        path.write_text(json.dumps(index))
        result = self.run_check(path, 'web')
        self.assertEqual(self.kinds(result), ['folimesh-channel', 'unknown-provenance'])
        self.assertEqual([w['chain'][-1] for w in result.warnings], ['own-textures/own_bad'])
        self.assertIn('incomplete-provenance', self.kinds(self.run_check(path, 'web', strict=True)))

    def test_cli_exit_code(self):
        reg_path = self.dir / 'reg.json'
        reg_path.write_text(json.dumps(self.reg.data))
        bad = make_zip(self.dir / 'bad.zip', {'levels/x/main/items.level.json':
                                              json.dumps({'shapeName': '/art/shapes/objects/lamp1.dae'}) + '\n'})
        good = make_zip(self.dir / 'good.zip', {'art/shapes/earthng/kyiv3d/kiosk/kiosk.dae': OWN_DAE})
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(ar.main(['check', str(bad), '--channel', 'beamng-pack', '--registry', str(reg_path)]), 1)
            self.assertEqual(ar.main(['check', str(good), '--channel', 'web', '--registry', str(reg_path)]), 0)
        text = out.getvalue()
        self.assertIn('bad.zip > levels/x/main/items.level.json > shapeName > /art/shapes/objects/lamp1.dae',
                      text)
        self.assertIn('PASS good.zip channel=web', text)


class Scan(unittest.TestCase):
    def test_deterministic(self):
        first = ar.dumps(ar.scan(ar.ROOT))
        second = ar.dumps(ar.scan(ar.ROOT))
        self.assertEqual(first, second)
        data = json.loads(first)
        self.assertEqual(data['schema'], ar.SCHEMA)
        self.assertIn('/assets/', data['policy']['stock']['prefixes'])
        # committed kyiv3d models are always here, with hashes and fal steps
        bakery = data['assets']['kyiv3d/bakery']
        self.assertEqual(bakery['origin'], 'fal')
        self.assertTrue(all(len(f['sha256']) == 64 for f in bakery['files']))
        self.assertTrue(all(s['endpoint'] and s['requestId'] for s in bakery['steps']))
        self.assertEqual(data['assets']['folimesh-flora']['channels'], ['beamng-pack'])

    def test_shared_texture_manifest_uses_this_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'checkout'
            folder = 'data/textures/own'
            local = root / folder / 'tmp/lawn.png'
            local.parent.mkdir(parents=True)
            local.write_bytes(b'local')
            old = Path(tmp) / 'original' / folder / 'tmp/lawn.png'
            old.parent.mkdir(parents=True)
            old.write_bytes(b'original')
            row = {'name': 'lawn', 'files': [str(old), str(Path(tmp) / 'unrelated.png')]}
            (root / folder / 'fal_manifest.jsonl').write_text(json.dumps(row))
            family = ar.fal_texture_family(root, 'own-textures', folder, '', '', None)
            self.assertEqual((family['filesDigest'], family['fileCount']), ar.digest([local], root))

    def test_fixture_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            own = root / 'data/textures/own'
            own.mkdir(parents=True)
            (root / 'data/textures/own_lawn').mkdir()
            (root / 'data/textures/own_lawn/albedo.jpg').write_bytes(b'lawn')
            (root / 'data/textures/mystery').mkdir()
            rows = [{'t': '1', 'endpoint': 'fal-ai/patina/material', 'name': 'own_lawn', 'request_id': 'r1',
                     'seed': 5, 'files': [], 'input': {'prompt': 'grass'}},
                    {'t': '2', 'endpoint': 'fal-ai/nano-banana-2', 'name': 'own_sheet', 'request_id': 'r2',
                     'seed': None, 'files': [], 'input': {'prompt': 'sheet'}}]
            (own / 'fal_manifest.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
            first, second = ar.dumps(ar.scan(root)), ar.dumps(ar.scan(root))
            self.assertEqual(first, second)
            data = json.loads(first)
            fam = data['assets']['own-textures']
            self.assertEqual(fam['members']['own_lawn'], {'steps': [['fal-ai/patina/material', 5, 'r1', 'prompt']]})
            self.assertEqual(fam['members']['own_sheet']['provenance'], 'incomplete')
            self.assertEqual(fam['provenance'], 'incomplete')
            self.assertEqual(list(data['assets']['texture-library-unrecorded']['members']), ['mystery'])
            self.assertEqual(data['assets']['texture-library-unrecorded']['channels'], [])



class Commissioned(unittest.TestCase):
    def record(self, root, **fields):
        rec = {'schema': ar.COMMISSION_SCHEMA, 'id': 'c-0123456789', 'place': 'Kyiv, Irpinska 64', 'made': 'own',
               'rights': 'transferred', 'outputs': ['levels/e2r_world/art/commissions/c-0123456789/**'], **fields}
        folder = Path(root) / 'earthng/commissions'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{rec['id']}.json").write_text(json.dumps(rec), encoding='utf-8')

    def test_owned_order_ships_everywhere(self):
        with tempfile.TemporaryDirectory() as root:
            self.record(root)
            entry = ar.commissioned(root)['commissioned/c-0123456789']
            self.assertEqual(entry['channels'], ar.ALL)
            self.assertEqual(entry['provenance'], 'complete')

    def test_order_without_rights_is_blocked(self):
        with tempfile.TemporaryDirectory() as root:
            self.record(root, rights='licensed')
            entry = ar.commissioned(root)['commissioned/c-0123456789']
            self.assertEqual(entry['channels'], [])
            self.assertEqual(entry['status'], 'blocked')

    def test_outputs_stay_in_the_order_folder(self):
        with tempfile.TemporaryDirectory() as root:
            self.record(root, outputs=['levels/e2r_world/art/pins/**'])
            with self.assertRaises(ValueError):
                ar.commissioned(root)

if __name__ == '__main__':
    unittest.main()
