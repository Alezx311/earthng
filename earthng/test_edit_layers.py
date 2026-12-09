"""EarthNG.exe edits (edit_layers.py, app_service edit commands): the game's layers, installed packs,
a JOSM change file, sharing and baking."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

import edit_layers
import pack_edits


def U(n):
    return f'00000000-0000-4000-8000-{n:012d}'


def made_up_pack(path):
    """A one-region pack with two buildings, its frame affine: lon = 30 + 1e-5 x, lat = 50 + 1e-5 y."""
    import country_format as binary
    cell = {k: [] for k in binary.KINDS}
    cell['terrain'] = {'nx': 2, 'ny': 2, 'heights': [10, 10, 10, 10]}
    cell['buildings'] = [{'id': '20:0', 'kind': 'building', 'height': 9, 'minHeight': 0, 'tags': {'building': 'yes'},
                          'rings': [[[100, 100, 10], [120, 100, 10], [120, 120, 10], [100, 120, 10], [100, 100, 10]]]}]
    cell['roads'] = [{'id': 7, 'kind': 'road', 'width': 6, 'nodes': [11, 12], 'tags': {'highway': 'residential'},
                      'points': [[50, 50, 10], [150, 150, 10]]}]
    block, m = binary.encode_block({binary.slot(0, 0): binary.encode_cell(cell, [0, 0])})
    region = {'id': 'r1', 'cellSize': 1000, 'tileSize': 500, 'geo': [0, 0, 30.0, 50.0, 1e-5, 0, 0, 1e-5],
              'blocks': {'0_0': {'mask': m, 'path': '/earthng/countries/c/regions/r1/blocks/0_0.bin'}}}
    country = {'id': 'c', 'kind': 'earthng-country', 'title': 'Made up',
               'regions': [{'id': 'r1', 'manifest': '/earthng/countries/c/regions/r1/manifest.json',
                            'coverage': [[30.0, 50.0, 30.01, 50.01]]}]}
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('earthng/countries/c/manifest.json', json.dumps(country))
        z.writestr('earthng/countries/c/regions/r1/manifest.json', json.dumps(region))
        z.writestr('earthng/countries/c/regions/r1/blocks/0_0.bin', block)


OSC = """<?xml version='1.0' encoding='UTF-8'?>
<osmChange version="0.6" generator="JOSM">
<create>
  <node id="-1" lat="50.0010" lon="30.0010"/><node id="-2" lat="50.0010" lon="30.0012"/>
  <node id="-3" lat="50.0012" lon="30.0012"/><node id="-4" lat="50.0012" lon="30.0010"/>
  <way id="-5"><nd ref="-1"/><nd ref="-2"/><nd ref="-3"/><nd ref="-4"/><nd ref="-1"/>
    <tag k="building" v="house"/><tag k="building:levels" v="2"/></way>
  <way id="-6"><nd ref="-1"/><nd ref="-3"/><tag k="highway" v="service"/></way>
  <way id="-7"><nd ref="-1"/><nd ref="-99"/><tag k="highway" v="service"/></way>
</create>
<modify>
  <node id="1" lat="50.0010" lon="30.0010"/><node id="2" lat="50.0010" lon="30.0012"/><node id="3" lat="50.0012" lon="30.0012"/>
  <way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="building" v="school"/></way>
</modify>
<delete>
  <way id="11"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="building" v="yes"/></way>
</delete>
</osmChange>"""


class EditLayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_layer_saved_for_the_game_reads_back_and_keeps_the_old_one(self):
        doc = {'schema': pack_edits.SCHEMA, 'title': 'mine', 'edits': [
            {'id': U(11), 'op': 'zone', 'name': 'Clear', 'area': [[50, 30], [50, 30.001], [50.001, 30.001]], 'clear': ['trees']}]}
        path = edit_layers.save_layer(self.user, 'mine', doc)
        self.assertEqual(path, self.user / 'settings' / 'earthng' / 'edits' / 'mine.json')
        edit_layers.save_layer(self.user, 'mine', dict(doc, edits=[]))
        self.assertTrue((path.parent / 'mine.json.bak').is_file())
        self.assertEqual(edit_layers.list_layers(self.user), [{'name': 'mine', 'title': 'mine', 'count': 0}])
        self.assertEqual(edit_layers.load_layer(self.user, 'none')['edits'], [], 'a layer not there yet is empty')
        with self.assertRaises(ValueError):
            edit_layers.save_layer(self.user, '../x', doc)
        with self.assertRaises(ValueError):
            edit_layers.save_layer(self.user, 'bad', {'schema': pack_edits.SCHEMA, 'edits': [{'id': U(15), 'op': 'nope'}]})

    def test_the_page_edits_are_valid_layers(self):
        """What edit.js writes: a clear zone, a cover, a new building and road, tags and a hide."""
        target = {'kind': 'buildings', 'id': '20:0', 'at': [50.0011, 30.0011], 'box': [50.001, 30.001, 50.0012, 30.0012]}
        area = [[50.449, 30.519], [50.449, 30.521], [50.451, 30.521]]
        pack_edits.check({'schema': pack_edits.SCHEMA, 'edits': [
            {'id': U(1), 'op': 'zone', 'name': 'Clear', 'area': area, 'clear': ['trees', 'props']},
            {'id': U(2), 'op': 'ground', 'mode': 'cover', 'kind': 'meadow', 'area': area},
            {'id': U(3), 'op': 'add', 'kind': 'buildings', 'tags': {'building': 'yes', 'building:levels': '3'}, 'ring': area},
            {'id': U(4), 'op': 'add', 'kind': 'roads', 'tags': {'highway': 'residential'}, 'line': area[:2]},
            {'id': U(5), 'op': 'tag', 'target': target, 'set': {'building': 'apartments'}, 'unset': ['building:colour']},
            {'id': U(6), 'op': 'hide', 'target': target}]})

    def test_installed_packs_and_their_features_for_the_map(self):
        mods = self.user / 'mods'
        mods.mkdir()
        made_up_pack(mods / 'earthng_c.zip')
        (mods / 'other.zip').write_bytes(b'not a zip')
        packs = edit_layers.installed_packs(self.user)
        self.assertEqual([(p['file'], p['title'], p['coverage']) for p in packs], [('earthng_c.zip', 'Made up', [[30.0, 50.0, 30.01, 50.01]])])
        got = edit_layers.features(mods / 'earthng_c.zip', [50.0, 30.0, 50.003, 30.003])
        b = got['features']['buildings'][0]
        self.assertEqual(len(b['geo']), 4, 'the closing point left out')
        self.assertEqual(b['target']['id'], '20:0')
        r = got['features']['roads'][0]
        self.assertEqual(r['target']['nodes'], ['11', '12'], 'a road is found by its end nodes')
        self.assertNotIn('id', r['target'])
        self.assertEqual(len(r['target']['ends']), 2)
        self.assertNotIn('points', got['features'])
        pack_edits.check({'schema': pack_edits.SCHEMA, 'edits': [
            {'id': U(12), 'op': 'tag', 'target': r['target'], 'set': {'lanes': '2'}},
            {'id': U(13), 'op': 'hide', 'target': b['target']}]})

    def test_a_josm_change_file_becomes_edits(self):
        edits, stats = edit_layers.import_osc(OSC)
        self.assertEqual(stats, {'add': 2, 'tag': 1, 'hide': 1, 'skipped': 1})
        ops = [(e['op'], e.get('kind') or e['target']['kind']) for e in edits]
        self.assertEqual(ops, [('add', 'buildings'), ('add', 'roads'), ('tag', 'buildings'), ('shape', 'buildings'), ('hide', 'buildings')])
        self.assertEqual(len(edits[0]['ring']), 4)
        self.assertEqual(edits[2]['target']['id'], '20:0', 'a way is the pack area id 2 x way')
        self.assertEqual(edits[4]['target']['id'], '22:0')

    def test_a_shared_layer_is_a_mod_zip(self):
        edit_layers.save_layer(self.user, 'mine', {'schema': pack_edits.SCHEMA, 'title': 'Mine', 'edits': []})
        path = edit_layers.share_layer(self.user, 'mine', self.user / 'shared')
        with zipfile.ZipFile(path) as z:
            doc = json.loads(z.read('earthng/edits/mine/edits.json'))
        self.assertEqual((doc['layer'], doc['title']), ('mine', 'Mine'))


class ServiceEditTests(unittest.TestCase):
    def test_the_service_lists_saves_reads_features_and_bakes(self):
        import app_service
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            service = app_service.Service(out=out, root=Path(d) / 'home')
            game = Path(d) / 'game'
            (game / 'mods').mkdir(parents=True)
            made_up_pack(game / 'mods' / 'earthng_c.zip')
            service.settings['mods'] = str(game)
            layer = {'schema': pack_edits.SCHEMA, 'title': 'mine', 'edits': [
                {'id': U(14), 'op': 'hide', 'target': {'kind': 'buildings', 'id': '20:0', 'at': [50.0011, 30.0011],
                                                     'box': [50.001, 30.001, 50.0012, 30.0012]}}]}
            self.assertEqual(service.cmd_edit_layer_save('mine', layer)['edits'], 1)
            listed = service.cmd_edit_layers()
            self.assertEqual([l['name'] for l in listed['layers']], ['mine'])
            self.assertEqual([p['file'] for p in listed['packs']], ['earthng_c.zip'])
            got = service.cmd_features('earthng_c.zip', [50.0, 30.0, 50.003, 30.003])
            self.assertEqual(len(got['features']['buildings']), 1)
            with self.assertRaises(ValueError):
                service.cmd_features('../../secret.zip', [50.0, 30.0, 50.003, 30.003])
            service.cmd_bake_edits('mine', 'earthng_c.zip')
            service.job.join(30)
            done = [json.loads(line) for line in out.getvalue().splitlines() if '"done"' in line]
            self.assertEqual(done[-1]['result'], 'complete', done)
            self.assertEqual(list(pack_edits.baked(game / 'mods' / 'earthng_c.zip')), ['mine'])
            edits = service.cmd_import_osc(OSC)
            self.assertEqual(edits['stats']['add'], 2)


if __name__ == '__main__':
    unittest.main()
