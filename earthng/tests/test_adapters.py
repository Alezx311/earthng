"""Game adapters (earthng-adapter-v1): the contract, the semantic snapshot of a pack, the technical
GLB adapter and the BeamNG adapter's delegation. No network, no game."""
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

import adapter_beamng
import adapter_contract as contract
import adapter_glb
import pack_edits
import semantic_snapshot

BOUNDS = [30.0, 50.0, 30.008, 50.008]       # west, south, east, north


def U(n):
    return f'00000000-0000-4000-8000-{n:012d}'


def made_up_pack(path):
    """A one-region pack, its frame affine (lon = 30 + 1e-5 x, lat = 50 + 1e-5 y): a sloped 3 x 3
    terrain lattice, three roads meeting at node 12, two buildings (one with a courtyard), a pond,
    a park, a fence, a tree and a landing."""
    import country_format as binary
    cell = {k: [] for k in binary.KINDS}
    cell['terrain'] = {'nx': 3, 'ny': 3, 'heights': [100, 105, 110, 100, 105, 110, 100, 105, 110]}
    cell['roads'] = [
        {'id': 7, 'width': 6, 'nodes': [11, 12], 'tags': {'highway': 'residential', 'e2r_way': '700'},
         'points': [[50, 50, 102.5], [300, 300, 115]]},
        {'id': 8, 'width': 8, 'nodes': [12, 13], 'tags': {'highway': 'primary'},
         'points': [[300, 300, 115], [600, 300, 130], [700, 300, 135]]},
        {'id': 9, 'width': 3, 'nodes': [12, 14], 'tags': {'highway': 'footway'},
         'points': [[300, 300, 115], [300, 600, 115]]}]
    cell['buildings'] = [
        {'id': '20:0', 'kind': 'building', 'height': 9, 'minHeight': 0, 'tags': {'building': 'yes'},
         # clockwise on purpose: the snapshot turns footprints counter-clockwise
         'rings': [[[100, 100, 105], [100, 120, 105], [120, 120, 106], [120, 100, 106], [100, 100, 105]]]},
        {'id': '22:0', 'kind': 'building', 'height': 15, 'minHeight': 0, 'tags': {'building': 'apartments'},
         'rings': [[[400, 400, 120], [460, 400, 123], [460, 460, 123], [400, 460, 120], [400, 400, 120]],
                   [[420, 420, 121], [420, 440, 121], [440, 440, 122], [440, 420, 122], [420, 420, 121]]]}]
    cell['areas'] = [
        {'id': '30:0', 'kind': 'water', 'tags': {'natural': 'water'},
         'rings': [[[600, 600, 130], [700, 600, 135], [700, 700, 135], [600, 700, 130], [600, 600, 130]]]},
        {'id': '32:0', 'kind': 'park', 'tags': {'leisure': 'park'},
         'rings': [[[150, 500, 107], [250, 500, 112], [250, 600, 112], [150, 600, 107], [150, 500, 107]]]}]
    cell['lines'] = [{'id': '40:0', 'kind': 'fence', 'tags': {'barrier': 'fence'}, 'points': [[500, 100, 125], [550, 100, 127]]}]
    cell['points'] = [{'id': '50:0', 'kind': 'tree', 'tags': {'natural': 'tree'}, 'pos': [200, 200, 110]}]
    block, m = binary.encode_block({binary.slot(0, 0): binary.encode_cell(cell, [0, 0])})
    region = {'id': 'r1', 'cellSize': 1000, 'tileSize': 500, 'geo': [0, 0, 30.0, 50.0, 1e-5, 0, 0, 1e-5], 'seaLevel': 20.0,
              'sourceFormat': 'earthng-features-v2',
              'blocks': {'0_0': {'mask': m, 'path': '/earthng/countries/c/regions/r1/blocks/0_0.bin'}}}
    country = {'id': 'c', 'kind': 'earthng-country', 'title': 'Made up', 'version': '0.1.0',
               'landing': {'lat': 50.0035, 'lon': 30.0035},
               'credits': [{'data': 'map data', 'license': 'ODbL-1.0', 'source': 'OpenStreetMap contributors',
                            'url': 'https://www.openstreetmap.org/copyright'},
                           {'data': 'elevation', 'source': 'Terrarium elevation tiles (AWS Terrain Tiles)'}],
               'regions': [{'id': 'r1', 'manifest': '/earthng/countries/c/regions/r1/manifest.json',
                            'coverage': [[30.0, 50.0, 30.01, 50.01]]}]}
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('earthng/countries/c/manifest.json', json.dumps(country))
        z.writestr('earthng/countries/c/regions/r1/manifest.json', json.dumps(region))
        z.writestr('earthng/countries/c/regions/r1/blocks/0_0.bin', block)
    return path


LAYER = {'schema': pack_edits.SCHEMA, 'title': 'fixes', 'edits': [
    {'id': U(1), 'op': 'hide', 'target': {'kind': 'buildings', 'id': '20:0', 'at': [50.0011, 30.0011],
                                          'box': [50.001, 30.001, 50.0012, 30.0012]}},
    {'id': U(2), 'op': 'ground', 'mode': 'cover', 'kind': 'meadow', 'area': [[50.001, 30.001], [50.001, 30.002], [50.002, 30.002]]}]}


def identity(**over):
    base = {'pack_id': 'c', 'pack_sha256': 'a' * 64, 'release': 'r1', 'planet_version': '1.2.0.1',
            'osm_date': None, 'dem_date': '2024-01-01', 'edit_layers': []}
    base.update(over)
    return base


class ContractTests(unittest.TestCase):
    def test_bounds_are_checked_and_converted_for_the_reader(self):
        self.assertEqual(contract.validate_bounds(BOUNDS), BOUNDS)
        self.assertEqual(contract.reader_box(BOUNDS), [50.0, 30.0, 50.008, 30.008], 'reader box is [lat0, lon0, lat1, lon1]')
        for bad in ([30.0, 50.0, 30.008], [30.01, 50.0, 30.0, 50.008], [30.0, 50.0, 30.0, 50.008],
                    [30.0, 50.01, 30.008, 50.0], [30.0, 91, 30.008, 92], [190, 50, 191, 50.1], ['x', 1, 2, 3],
                    [float('nan'), 50, 30, 51]):
            with self.assertRaises(contract.ContractError, msg=bad):
                contract.validate_bounds(bad)
        with self.assertRaisesRegex(contract.ContractError, 'antimeridian'):
            contract.validate_bounds([179.9, 10, -179.9, 11])

    def test_identity_must_be_complete(self):
        contract.validate_identity(identity())
        for key in contract.IDENTITY_KEYS:
            broken = identity()
            del broken[key]
            with self.assertRaisesRegex(contract.ContractError, key):
                contract.validate_identity(broken)
        for over in ({'pack_sha256': 'abc'}, {'release': ''}, {'osm_date': 'yesterday'}, {'edit_layers': [{'name': 'x'}]}):
            with self.assertRaises(contract.ContractError, msg=over):
                contract.validate_identity(identity(**over))
        with self.assertRaises(contract.ContractError):
            contract.make_request(BOUNDS, identity(), 'x', ['teleport'])

    def test_a_report_is_supported_only_with_a_confirmed_game_version(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'a.glb'
            out.write_bytes(b'data')
            adapter = adapter_glb.GlbAdapter()
            request = contract.make_request(BOUNDS, identity(), adapter.target)
            report = contract.make_report(adapter, out, request, adapter.check(request))
            self.assertEqual((report['status'], report['confirmed_game_version']), ('technical', None))
            self.assertEqual(report['output']['size'], 4)
            with self.assertRaisesRegex(contract.ContractError, 'confirmed_game_version'):
                contract.make_report(adapter, out, request, {}, status='supported')
            self.assertEqual(contract.make_report(adapter, out, request, {}, status='supported',
                                                  confirmed_game_version='0.38')['status'], 'supported')


class CapabilityTests(unittest.TestCase):
    def test_the_glb_check_lists_what_it_cannot_carry_before_building(self):
        adapter = adapter_glb.GlbAdapter()
        request = contract.make_request(BOUNDS, identity(), adapter.target, ['hide', 'ground'])
        check = adapter.check(request)
        missing = {u['feature']: u for u in check['unsupported']}
        self.assertEqual(set(missing), {'operations', 'height_edits', 'lighting', 'navigation'})
        self.assertEqual(missing['operations']['ops'], ['hide', 'ground'])
        self.assertEqual({p['feature'] for p in check['partial']}, {'collision', 'road_graph', 'assets', 'water'})
        self.assertFalse(check['complete'])
        self.assertFalse(check['edits_complete'], 'an export that drops edits is not a result with edits')
        plain = adapter.check(contract.make_request(BOUNDS, identity(), adapter.target))
        self.assertNotIn('operations', plain['required'])
        self.assertTrue(plain['edits_complete'])

    def test_the_beamng_adapter_takes_primary_data_not_meshes(self):
        adapter = adapter_beamng.BeamngAdapter()
        request = contract.make_request(BOUNDS, identity(), adapter.target, ['hide', 'ground'])
        self.assertTrue(adapter.check(request, source='primary')['complete'])
        refused = adapter.check(request, source='snapshot')
        self.assertEqual(refused['unsupported'][0]['feature'], 'input')
        self.assertFalse(refused['complete'])


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pack = made_up_pack(Path(cls.tmp.name) / 'earthng_c.zip')
        pack_edits.bake(cls.pack, LAYER, 'fixes')
        cls.snap = semantic_snapshot.take(cls.pack, BOUNDS, release='test', planet_version='1.2.0.1')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_snapshot_has_the_layers_the_pack_provides(self):
        s = self.snap
        self.assertEqual(s['schema'], 'earthng-snapshot-v1')
        provided = {k for k, v in s['layers'].items() if v['provided']}
        self.assertEqual(provided, set(semantic_snapshot.LAYERS))
        self.assertEqual({k: s['layers'][k]['count'] for k in ('roads', 'buildings', 'water', 'surfaces', 'lines', 'instances')},
                         {'roads': 3, 'buildings': 2, 'water': 1, 'surfaces': 1, 'lines': 1, 'instances': 1})
        self.assertEqual(s['provenance']['roads']['license'], 'ODbL-1.0')
        self.assertIn('Terrarium', s['provenance']['terrain']['source'])
        self.assertEqual(s['spawn_points'][0]['source'], 'pack manifest landing')
        self.assertIn('water/water', s['materials'])
        self.assertEqual(s['buildings'][0]['anchor']['id'], '20:0', 'objects keep the edit anchors')

    def test_identity_lists_the_baked_layer_and_its_ops(self):
        ident = self.snap['identity']
        contract.validate_identity(ident)
        self.assertEqual(ident['pack_id'], 'c')
        self.assertEqual(ident['pack_sha256'], contract.sha256_file(self.pack))
        self.assertEqual([(l['name'], l['source'], l['edits']) for l in ident['edit_layers']], [('fixes', 'baked', 2)])
        self.assertEqual(self.snap['edits']['ops'], ['hide', 'ground'])
        self.assertFalse(self.snap['edits']['applied'])

    def test_projection_is_local_enu_metres(self):
        s = self.snap
        o = s['projection']['origin']
        self.assertEqual((o['lon'], o['lat']), (30.004, 50.004))
        self.assertAlmostEqual(o['height'], 104.0, places=1, msg='lattice 100..110 over 1 km, the centre at x = 400 m')
        enu = semantic_snapshot.Enu(30.004, 50.004)
        lat, lon = enu.inverse(*enu.forward(50.0071, 30.0012))
        self.assertAlmostEqual(lat, 50.0071, places=9)
        self.assertAlmostEqual(lon, 30.0012, places=9)
        e, n = enu.forward(50.004, 30.005)
        self.assertGreater(e, 70)
        self.assertAlmostEqual(n, 0, delta=0.01)
        t = s['terrain']
        self.assertEqual(len(t['heights']), t['nx'] * t['ny'])
        self.assertLess(t['heights'][0], t['heights'][t['nx'] - 1], 'the lattice rises to the east')
        b = next(b for b in s['buildings'] if b['id'] == '20:0')
        self.assertGreater(semantic_snapshot._area2(b['footprint']), 0, 'footprints are counter-clockwise')
        self.assertAlmostEqual(b['base'], 1.0, delta=0.01, msg='lowest ring point 105 m, origin 104 m')
        court = next(b for b in s['buildings'] if b['id'] == '22:0')
        self.assertEqual(len(court['holes']), 1)
        self.assertLess(semantic_snapshot._area2(court['holes'][0]), 0, 'holes are clockwise')

    def test_roads_keep_their_connectivity(self):
        graph = self.snap['road_graph']
        degree = {n['id']: n['degree'] for n in graph['nodes']}
        self.assertEqual(degree, {'11': 1, '12': 3, '13': 1, '14': 1})
        self.assertEqual(sorted((e['from'], e['to']) for e in graph['edges']), [('11', '12'), ('12', '13'), ('12', '14')])
        self.assertEqual({r['class'] for r in self.snap['roads']}, {'residential', 'primary', 'footway'})

    def test_the_glb_parses_back_and_is_deterministic(self):
        with tempfile.TemporaryDirectory() as d:
            a = adapter_glb.export(self.snap, Path(d) / 'a', 'c')
            again = semantic_snapshot.take(self.pack, BOUNDS, release='test', planet_version='1.2.0.1')
            b = adapter_glb.export(again, Path(d) / 'b', 'c')
            self.assertEqual(a['output']['sha256'], b['output']['sha256'], 'same input, same bytes')
            stored = json.loads((Path(d) / 'a' / 'c.snapshot.json').read_text(encoding='utf-8'))
            self.assertEqual(adapter_glb.build_glb(stored, a['capabilities']), (Path(d) / 'a' / 'c.glb').read_bytes(),
                             'the written snapshot rebuilds the same glb')
            self.assertEqual(a['status'], 'technical')
            self.assertIsNone(a['confirmed_game_version'])
            self.assertFalse(a['capabilities']['complete'])
            self.assertEqual(json.loads((Path(d) / 'a' / 'c.check.json').read_text(encoding='utf-8')), a['capabilities'])
            data = (Path(d) / 'a' / 'c.glb').read_bytes()
        magic, version, length = struct.unpack_from('<4sII', data)
        self.assertEqual((magic, version, length), (b'glTF', 2, len(data)))
        jlen, jtype = struct.unpack_from('<II', data, 12)
        self.assertEqual((jtype, jlen % 4), (0x4E4F534A, 0))
        blen, btype = struct.unpack_from('<II', data, 20 + jlen)
        self.assertEqual((btype, blen % 4), (0x004E4942, 0))
        doc, binary = adapter_glb.parse(data)
        self.assertEqual([m['name'] for m in doc['meshes']], ['terrain', 'buildings', 'roads', 'water'])
        self.assertEqual(len(doc['materials']), len({m['name'] for m in doc['materials']}), 'one material per key')
        self.assertIn('water/water', {m['name'] for m in doc['materials']})
        extras = doc['scenes'][0]['extras']
        self.assertEqual(extras['identity']['pack_sha256'], self.snap['identity']['pack_sha256'])
        self.assertEqual(extras['gltf_axes']['-Z'], 'north')
        self.assertIn('roads', extras['provenance'])
        for mesh in doc['meshes']:
            for prim in mesh['primitives']:
                pos = doc['accessors'][prim['attributes']['POSITION']]
                nrm = doc['accessors'][prim['attributes']['NORMAL']]
                self.assertEqual(pos['count'], nrm['count'])
                values = adapter_glb.accessor_values(doc, binary, prim['attributes']['POSITION'])
                self.assertEqual(len(values), 3 * pos['count'])
                for axis in range(3):
                    self.assertEqual(pos['min'][axis], min(values[axis::3]))
                    self.assertEqual(pos['max'][axis], max(values[axis::3]))
                idx = adapter_glb.accessor_values(doc, binary, prim['indices'])
                self.assertEqual(len(idx) % 3, 0)
                self.assertLess(max(idx), pos['count'])
        # the axes: the pond lies north-east of the centre, so glTF X > 0 and Z < 0
        water = doc['meshes'][3]['primitives'][0]
        pond = doc['accessors'][water['attributes']['POSITION']]
        self.assertGreater(pond['min'][0], 0)
        self.assertLess(pond['max'][2], 0)
        # counter-clockwise from above (+Y): the water's normal and its winding agree
        v = adapter_glb.accessor_values(doc, binary, water['attributes']['POSITION'])
        i = adapter_glb.accessor_values(doc, binary, water['indices'])[:3]
        p = [v[3 * k:3 * k + 3] for k in i]
        ny = (p[1][2] - p[0][2]) * (p[2][0] - p[0][0]) - (p[1][0] - p[0][0]) * (p[2][2] - p[0][2])
        self.assertGreater(ny, 0)
        names = {n['name'] for n in doc['nodes']}
        self.assertIn('instance:50:0', names)
        self.assertIn('spawn_points', names)


class GlbTests(unittest.TestCase):
    def test_triangulation_of_a_concave_ring(self):
        ring = [[0, 0], [4, 0], [4, 4], [2, 1], [0, 4]]
        tris = adapter_glb.triangulate(ring)
        self.assertEqual(len(tris), 3)
        area = sum(abs((ring[b][0] - ring[a][0]) * (ring[c][1] - ring[a][1]) - (ring[b][1] - ring[a][1]) * (ring[c][0] - ring[a][0]))
                   for a, b, c in tris) / 2
        self.assertAlmostEqual(area, semantic_snapshot._area2(ring) / 2)

    def test_an_empty_scene_is_still_a_valid_glb(self):
        snap = {'schema': 'earthng-snapshot-v1', 'identity': identity(), 'area': {'bounds': BOUNDS}}
        doc, binary = adapter_glb.parse(adapter_glb.build_glb(snap))
        self.assertEqual(binary, b'')
        self.assertNotIn('buffers', doc)

    def test_parse_refuses_a_broken_file(self):
        with self.assertRaises(ValueError):
            adapter_glb.parse(b'glTF' + struct.pack('<II', 1, 20) + b'\0' * 8)


class BeamngTests(unittest.TestCase):
    def test_the_plan_delegates_to_the_native_builder(self):
        with tempfile.TemporaryDirectory() as d:
            layer = Path(d) / 'fixes.json'
            layer.write_text(json.dumps(LAYER), encoding='utf-8')
            request = adapter_beamng.request_for(BOUNDS, 'liechtenstein', [layer], release='r', planet_version='1.2.0.1')
            self.assertEqual(request['ops'], ['hide', 'ground'])
            plan = adapter_beamng.BeamngAdapter().plan(request, 'liechtenstein', Path(d) / 'stage', [layer], python='py')
        build, bake = plan['commands']
        self.assertEqual(build[1:4], [str(adapter_beamng.ROOT / 'earthng' / 'country_fetch.py'), 'build', '--place'])
        self.assertEqual(build[build.index('--box') + 1:build.index('--box') + 5], ['30.0', '50.0', '30.008', '50.008'])
        self.assertEqual(bake[2], 'bake')
        self.assertEqual(plan['requires']['pinned'], [{'file': 'earthng_planet.zip', 'version': '1.2.0.1'}])
        self.assertIn('browser meshes', plan['requires']['refuses'])
        self.assertTrue(plan['check']['complete'])

    def test_it_never_builds_into_the_live_game_folder(self):
        with tempfile.TemporaryDirectory() as d:
            live = Path(d) / 'current'
            request = adapter_beamng.request_for(BOUNDS, 'liechtenstein', release='r', planet_version='1')
            for out in (live, live / 'mods'):
                with self.assertRaisesRegex(contract.ContractError, 'live folder'):
                    adapter_beamng.BeamngAdapter().build(request, 'liechtenstein', out, live_mods=live)


if __name__ == '__main__':
    unittest.main()
