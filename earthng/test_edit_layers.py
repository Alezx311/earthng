"""EarthNG.exe edits (edit_layers.py, app_service edit commands): the game's layers, installed packs,
a JOSM change file, sharing and baking."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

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


TARGET = {'kind': 'buildings', 'id': '20:0', 'at': [50.0011, 30.0011], 'box': [50.001, 30.001, 50.0012, 30.0012]}


def hide(n, **more):
    return dict({'id': U(n), 'op': 'hide', 'target': TARGET}, **more)


def doc_of(*edits, **more):
    return dict({'schema': pack_edits.SCHEMA, 'edits': list(edits)}, **more)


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
        edit_layers.save_layer(self.user, 'mine', dict(doc, edits=[]), baseline=[U(11)])
        self.assertTrue((path.parent / 'mine.json.bak').is_file())
        self.assertEqual(edit_layers.list_layers(self.user), [{'name': 'mine', 'title': 'mine', 'count': 0}])
        self.assertEqual(edit_layers.load_layer(self.user, 'none')['edits'], [], 'a layer not there yet is empty')
        with self.assertRaises(ValueError):
            edit_layers.save_layer(self.user, '../x', doc)
        with self.assertRaises(ValueError):
            edit_layers.save_layer(self.user, 'bad', {'schema': pack_edits.SCHEMA, 'edits': [{'id': U(15), 'op': 'nope'}]})

    def test_a_save_keeps_what_the_page_never_read(self):
        """The page opened the layer with a and b; the game then made c; the page removed a, changed b, made d."""
        made_in_game = doc_of(hide(1), hide(2), title='Двір', author='Ann', license='ODbL-1.0', note='keep me')
        path = edit_layers.save_layer(self.user, 'mine', made_in_game)
        baseline = [U(1), U(2)]
        edit_layers.save_layer(self.user, 'mine', doc_of(hide(1), hide(2), hide(3)), baseline=baseline + [U(3)])   # the game's c
        text = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual((text['title'], text['author'], text['license'], text['note']), ('Двір', 'Ann', 'ODbL-1.0', 'keep me'),
                         'a save that names none of them keeps them')
        _, merged = edit_layers.write_layer(self.user, 'mine', doc_of(hide(2, note='changed'), hide(4)), baseline=baseline)
        self.assertEqual([e['id'] for e in merged['edits']], [U(2), U(3), U(4)])
        self.assertEqual(merged['edits'][0]['note'], 'changed')
        self.assertEqual(edit_layers.load_layer(self.user, 'mine'), merged)
        # the page that opened nothing (Save pressed on a fresh page): everything in the file stays
        _, merged = edit_layers.write_layer(self.user, 'mine', doc_of(hide(5)))
        self.assertEqual([e['id'] for e in merged['edits']], [U(2), U(3), U(4), U(5)])
        self.assertEqual(merged['title'], 'Двір')
        self.assertEqual(edit_layers.write_layer(self.user, 'mine', doc_of(title='Yard'), baseline=[])[1]['title'], 'Yard')

    def test_several_backups_are_kept_and_a_save_of_nothing_new_makes_none(self):
        folder = self.user / 'settings' / 'earthng' / 'edits'
        for n in range(1, 9):
            edit_layers.save_layer(self.user, 'mine', doc_of(hide(n)))
        counts = {p.name: len(json.loads(p.read_text(encoding='utf-8'))['edits']) for p in folder.iterdir()}
        self.assertEqual(counts, {'mine.json': 8, 'mine.json.bak': 7, 'mine.json.bak2': 6, 'mine.json.bak3': 5,
                                  'mine.json.bak4': 4, 'mine.json.bak5': 3})
        for _ in range(3):                           # Save pressed again with nothing changed
            edit_layers.save_layer(self.user, 'mine', doc_of())
        self.assertEqual(len(json.loads((folder / 'mine.json.bak5').read_text(encoding='utf-8'))['edits']), 3)
        self.assertEqual([p.name for p in folder.glob('*.json')], ['mine.json'], 'the game lists *.json: the layer alone')

    def test_a_file_that_is_no_layer_document_is_not_written_over(self):
        folder = self.user / 'settings' / 'earthng' / 'edits'
        folder.mkdir(parents=True)
        for broken in ('{"schema": "earthng-edits-v1", "edits": [', json.dumps({'schema': 'something-else', 'edits': []})):
            (folder / 'mine.json').write_text(broken, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'mine.json.*not a layer document'):
                edit_layers.save_layer(self.user, 'mine', doc_of(hide(3)))
            self.assertEqual((folder / 'mine.json').read_text(encoding='utf-8'), broken)
            with self.assertRaises(ValueError):
                edit_layers.load_layer(self.user, 'mine')
            self.assertIn('error', edit_layers.list_layers(self.user)[0])

    def test_a_layer_with_an_edit_the_game_leaves_out_opens_without_it(self):
        """As the game loads it (edits.lua M.sift): one bad edit does not close the rest of the layer."""
        folder = self.user / 'settings' / 'earthng' / 'edits'
        folder.mkdir(parents=True)
        bad = [{'id': U(2), 'op': 'tag', 'target': TARGET},                           # a tag edit of nothing
               {'id': U(3), 'op': 'grow', 'area': []},                               # an op of another version
               hide(1)]                                                              # an id for the second time
        as_it_was = json.dumps(doc_of(hide(1), bad[0], hide(4), bad[1], bad[2], title='Двір'))
        (folder / 'mine.json').write_text(as_it_was, encoding='utf-8')
        layer, skipped = edit_layers.read(self.user, 'mine')
        self.assertEqual(([e['id'] for e in layer['edits']], layer['title']), ([U(1), U(4)], 'Двір'))
        self.assertEqual(len(skipped), 3)
        self.assertRegex(skipped[0], r'^edit 2 \(tag buildings 20:0\): a tag edit needs set or unset')
        self.assertRegex(skipped[1], r"^edit 4 \(grow\): unknown op 'grow'")
        self.assertRegex(skipped[2], r'^edit 5 .*twice')
        self.assertEqual(edit_layers.load_layer(self.user, 'mine'), layer)
        self.assertEqual(edit_layers.list_layers(self.user), [{'name': 'mine', 'title': 'Двір', 'count': 2, 'skipped': 3}])
        self.assertEqual((folder / 'mine.json').read_text(encoding='utf-8'), as_it_was, 'reading changes nothing')

    def test_a_save_over_such_a_layer_drops_the_bad_edits_and_keeps_the_file_as_a_backup(self):
        folder = self.user / 'settings' / 'earthng' / 'edits'
        folder.mkdir(parents=True)
        as_it_was = json.dumps(doc_of(hide(1), {'id': U(2), 'op': 'tag', 'target': TARGET}, hide(4)), indent=1)
        (folder / 'mine.json').write_text(as_it_was, encoding='utf-8')
        opened = edit_layers.load_layer(self.user, 'mine')
        dropped = []
        # Save pressed with nothing changed on the page
        _, merged = edit_layers.write_layer(self.user, 'mine', doc_of(*opened['edits']),
                                            baseline=[e['id'] for e in opened['edits']], dropped=dropped)
        self.assertEqual([e['id'] for e in merged['edits']], [U(1), U(4)])
        self.assertEqual(len(dropped), 1)
        self.assertEqual((folder / 'mine.json.bak').read_text(encoding='utf-8'), as_it_was, 'the file as it was')
        self.assertEqual(pack_edits.read_sifted(folder / 'mine.json')[1], [], 'what is written the game takes whole')
        # and a page that read nothing of the file still drops only the bad ones
        (folder / 'mine.json').write_text(as_it_was, encoding='utf-8')
        _, merged = edit_layers.write_layer(self.user, 'mine', doc_of(hide(5)))
        self.assertEqual([e['id'] for e in merged['edits']], [U(1), U(4), U(5)])
        self.assertEqual((folder / 'mine.json.bak').read_text(encoding='utf-8'), as_it_was)

    def test_the_games_own_layers_json_is_not_a_layer(self):
        folder = self.user / 'settings' / 'earthng' / 'edits'
        folder.mkdir(parents=True)
        settings = json.dumps({'schema': 'earthng-edit-layers-v1', 'order': ['mine'], 'off': {'osm-update': True}})
        (folder / 'layers.json').write_text(settings, encoding='utf-8')
        edit_layers.save_layer(self.user, 'mine', doc_of(hide(1)))
        self.assertEqual([l['name'] for l in edit_layers.list_layers(self.user)], ['mine'])
        for name in ('layers', 'Layers', 'LAYERS'):
            with self.assertRaises(ValueError):
                edit_layers.save_layer(self.user, name, doc_of(hide(2)))
            with self.assertRaises(ValueError):
                edit_layers.load_layer(self.user, name)
        self.assertEqual((folder / 'layers.json').read_text(encoding='utf-8'), settings)
        self.assertNotEqual(edit_layers.name_for('layers'), 'layers')

    def test_no_game_folder_is_made_by_a_save(self):
        nowhere = self.user / 'BeamNG' / 'not-there'
        with self.assertRaisesRegex(ValueError, 'not a BeamNG user folder'):
            edit_layers.save_layer(nowhere, 'mine', doc_of(hide(1)))
        self.assertFalse(nowhere.exists())

    def test_a_title_in_any_script_gives_a_file_name(self):
        self.assertEqual(edit_layers.name_for('Kyiv yard (2)'), 'Kyiv-yard-2')
        cyrillic = edit_layers.name_for('Мій двір')
        self.assertRegex(cyrillic, r'^layer-[0-9a-f]{8}$')
        self.assertEqual(cyrillic, edit_layers.name_for(' Мій двір '), 'the same name each time')
        self.assertNotEqual(cyrillic, edit_layers.name_for('Мій гараж'))
        self.assertTrue(edit_layers.valid_name(edit_layers.name_for('Двір №1')))
        with self.assertRaises(ValueError):
            edit_layers.name_for('  ')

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
        self.assertEqual(edit_layers.pack_at(packs, 50.005, 30.005)['file'], 'earthng_c.zip')
        self.assertIsNone(edit_layers.pack_at(packs, 51, 31))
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

    def test_a_pack_is_found_under_all_of_its_land(self):
        mods = self.user / 'mods'
        mods.mkdir()
        # a country of 3 regions, 100 boxes each, a degree apart: its last box is far past the 64th
        regions = [{'id': f'r{r}', 'coverage': [[30 + r + i * .01, 50.0, 30 + r + i * .01 + .01, 50.5] for i in range(100)]}
                   for r in range(3)]
        with zipfile.ZipFile(mods / 'earthng_big.zip', 'w') as z:
            z.writestr('earthng/countries/big/manifest.json', json.dumps({'id': 'big', 'kind': 'earthng-country', 'regions': regions}))
        # an area pack: one region, its square in the region's own manifest
        with zipfile.ZipFile(mods / 'earthng_spot.zip', 'w') as z:
            z.writestr('earthng/countries/ukraine/regions/yard/manifest.json', json.dumps({'id': 'yard', 'bounds': [24.0, 49.8, 24.1, 49.9]}))
        packs = edit_layers.installed_packs(self.user)
        self.assertEqual([len(p['coverage']) for p in packs], [300, 1])
        self.assertEqual(edit_layers.pack_at(packs, 50.2, 32.995)['file'], 'earthng_big.zip')
        self.assertEqual(edit_layers.pack_at(packs, 49.85, 24.05)['file'], 'earthng_spot.zip')
        with patch.object(edit_layers, '_pack_row', side_effect=AssertionError('read again')):
            self.assertEqual(edit_layers.installed_packs(self.user), packs, 'a pack as it was is not read twice')

    def test_a_josm_change_file_becomes_edits(self):
        edits, stats = edit_layers.import_osc(OSC)
        self.assertEqual(stats, {'add': 2, 'tag': 1, 'hide': 1, 'skipped': 1, 'unplaced': 0})
        ops = [(e['op'], e.get('kind') or e['target']['kind']) for e in edits]
        self.assertEqual(ops, [('add', 'buildings'), ('add', 'roads'), ('tag', 'buildings'), ('shape', 'buildings'), ('hide', 'buildings')])
        self.assertEqual(len(edits[0]['ring']), 4)
        self.assertEqual(edits[2]['target']['id'], '20:0', 'a way is the pack area id 2 x way')
        self.assertEqual(edits[4]['target']['id'], '22:0')

    def test_a_josm_change_file_gives_only_what_the_game_takes(self):
        def osc(body):
            nodes = ''.join(f'<node id="-{n}" lat="{50.001 + n * 1e-4}" lon="{30.001 + (n % 2) * 1e-4}"/>' for n in range(1, 5))
            return f'<osmChange version="0.6"><create>{nodes}{body}</create></osmChange>'

        def way(wid, tags, closed=False):
            refs = ''.join(f'<nd ref="-{n}"/>' for n in ((1, 2, 3, 4, 1) if closed else (1, 2, 3)))
            return f'<way id="{wid}">{refs}' + ''.join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items()) + '</way>'
        long_text = 'Опис ' * 80                                                  # 720 bytes: over the game's 255
        edits, stats = edit_layers.import_osc(osc(
            way(-10, {'highway': 'track'}) + way(-11, {'highway': 'footway'}) + way(-12, {'highway': 'residential'})
            + way(-13, {'highway': 'construction'}) + way(-14, {'highway': 'service', 'access': 'no'})
            + way(-15, {'highway': 'pedestrian', 'area': 'yes'}, closed=True)
            + way(-16, {'building': 'yes', 'description': long_text, 'name': '', 'building:levels': '3'}, closed=True)
            + '<way><nd ref="-1"/><nd ref="-2"/><tag k="highway" v="service"/></way>'))
        self.assertEqual([(e['kind'], e['tags']) for e in edits], [
            ('lines', {'highway': 'track'}), ('lines', {'highway': 'footway'}), ('roads', {'highway': 'residential'}),
            ('buildings', {'building': 'yes', 'building:levels': '3'})])
        self.assertEqual((stats['add'], stats['skipped']), (4, 4))
        for bad in ('not xml at all', '<osmChange><create><way id="1"'):
            with self.assertRaisesRegex(ValueError, 'not an OSM change file'):
                edit_layers.import_osc(bad)
        nodes_gone = '<osmChange><create><node id="-1" lat="x" lon="30"/><node id="-2" lat="50" lon="30"/>' \
                     '<way id="-3"><nd ref="-1"/><nd ref="-2"/><tag k="highway" v="service"/></way></create></osmChange>'
        self.assertEqual(edit_layers.import_osc(nodes_gone)[1]['skipped'], 1)

    def test_a_way_josm_retagged_or_deleted_is_found_among_the_buildings_shown(self):
        # JOSM writes such a way without its nodes: only the pack knows where it stands
        change = """<osmChange version="0.6"><modify>
          <way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="building" v="school"/></way>
          <way id="77"><nd ref="5"/><nd ref="6"/><nd ref="7"/><nd ref="5"/><tag k="building" v="yes"/></way>
          </modify><delete><way id="10"/><way id="78"/></delete></osmChange>"""
        edits, stats = edit_layers.import_osc(change)
        self.assertEqual((edits, stats['unplaced']), ([], 4), 'with no pack shown: none placed, and said so')
        mods = self.user / 'mods'
        mods.mkdir()
        made_up_pack(mods / 'earthng_c.zip')
        shown = edit_layers.features(mods / 'earthng_c.zip', [50.0, 30.0, 50.003, 30.003])
        known = {f['id']: f['target'] for f in shown['features']['buildings']}
        edits, stats = edit_layers.import_osc(change, known)
        self.assertEqual([(e['op'], e['target']['id'], e.get('set')) for e in edits],
                         [('tag', '20:0', {'building': 'school'}), ('hide', '20:0', None)])
        self.assertEqual((stats['tag'], stats['hide'], stats['unplaced']), (1, 1, 2))

    def test_a_shared_layer_is_a_mod_zip(self):
        edit_layers.save_layer(self.user, 'Kyiv-yard', {'schema': pack_edits.SCHEMA, 'title': 'Київський двір', 'edits': []})
        path = edit_layers.share_layer(self.user, 'Kyiv-yard', self.user / 'shared')
        self.assertEqual(path.name, 'earthng_edits_Kyiv-yard.zip')
        with zipfile.ZipFile(path) as z:
            doc = json.loads(z.read('earthng/edits/Kyiv-yard/edits.json'))
        self.assertEqual((doc['layer'], doc['title']), ('Kyiv-yard', 'Київський двір'))

    def test_a_layer_called_mine_is_shared_under_a_name_of_its_own(self):
        # (shared as "mine" it would hide behind the receiver's own layer "mine": editstore.lua)
        edit_layers.save_layer(self.user, 'mine', doc_of(hide(1), title='mine'))
        for title in (None, '', 'Mine', 'osm-update'):
            with self.assertRaisesRegex(ValueError, 'title of its own'):
                edit_layers.share_layer(self.user, 'mine', self.user / 'shared', title)
        self.assertFalse((self.user / 'shared').exists())
        path = edit_layers.share_layer(self.user, 'mine', self.user / 'shared', 'Kyiv yard')
        self.assertEqual(path.name, 'earthng_edits_Kyiv-yard.zip')
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), ['earthng/edits/Kyiv-yard/edits.json'])
            doc = json.loads(z.read(z.namelist()[0]))
        self.assertEqual((doc['layer'], doc['title'], len(doc['edits'])), ('Kyiv-yard', 'Kyiv yard', 1))
        # a layer that has a title of its own already goes by it
        edit_layers.save_layer(self.user, 'osm-update', doc_of(hide(1), title='OSM update 2026-12-13'))
        self.assertEqual(edit_layers.share_layer(self.user, 'osm-update', self.user / 'shared').name,
                         'earthng_edits_OSM-update-2026-12-13.zip')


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
            self.assertEqual(list(pack_edits.baked(game / 'mods' / 'earthng_c.zip')), ['earthng_c'],
                             'the pack\'s own layer (docs/PACK_EDITS.md), not the player\'s name for it')
            edits = service.cmd_import_osc(OSC)
            self.assertEqual(edits['stats']['add'], 2)
            retag = '<osmChange><modify><way id="10"><nd ref="1"/><tag k="building" v="school"/></way></modify></osmChange>'
            got = service.cmd_import_osc(retag, pack='earthng_c.zip', box=[50.0, 30.0, 50.003, 30.003])
            self.assertEqual([(e['op'], e['target']['id']) for e in got['edits']], [('tag', '20:0')])

    def service(self, d):
        import app_service
        service = app_service.Service(out=io.StringIO(), root=Path(d) / 'home')
        game = Path(d) / 'game'
        (game / 'mods').mkdir(parents=True)
        service.settings['mods'] = str(game)
        return service, game

    def test_the_page_saves_with_what_it_read_and_gets_the_layer_back(self):
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            edit_layers.save_layer(game, 'mine', doc_of(hide(1), hide(2), title='Двір'))
            got = service.cmd_edit_layer_save(name='mine', layer=doc_of(hide(3)), baseline=[U(1)])
            self.assertEqual((got['name'], got['edits'], got['layer']['title']), ('mine', 2, 'Двір'))
            self.assertEqual([e['id'] for e in got['layer']['edits']], [U(2), U(3)])

    def test_the_page_is_told_what_was_left_out_and_what_a_save_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            folder = game / 'settings' / 'earthng' / 'edits'
            folder.mkdir(parents=True)
            bad = [{'id': U(n), 'op': 'tag', 'target': TARGET} for n in range(10, 15)]
            (folder / 'mine.json').write_text(json.dumps(doc_of(hide(1), *bad)), encoding='utf-8')
            got = service.cmd_edit_layer_load('mine')
            self.assertEqual(([e['id'] for e in got['layer']['edits']], got['skipped'], len(got['why'])), ([U(1)], 5, 3))
            self.assertIn('a tag edit needs set or unset', got['why'][0])
            saved = service.cmd_edit_layer_save(name='mine', layer=doc_of(hide(1), hide(2)), baseline=[U(1)])
            self.assertEqual((saved['edits'], saved['dropped']), (2, 5))
            again = service.cmd_edit_layer_load('mine')
            self.assertEqual((len(again['layer']['edits']), again['skipped'], again['why']), (2, 0, []))
            self.assertEqual(len(json.loads((folder / 'mine.json.bak').read_text(encoding='utf-8'))['edits']), 6)
            # sharing, publishing and baking take the layer as the game does: without the bad edits
            (folder / 'yard.json').write_text(json.dumps(doc_of(hide(1), *bad)), encoding='utf-8')
            with zipfile.ZipFile(edit_layers.share_layer(game, 'yard', Path(d) / 'shared')) as z:
                self.assertEqual(len(pack_edits.check(json.loads(z.read('earthng/edits/yard/edits.json')))), 1)

    def test_a_change_file_is_taken_when_the_pack_shown_is_not_there(self):
        # the square stored from "Read the pack here" is not in the pack any more, or the pack is gone:
        # the import goes on with no lookup, and the ways without nodes are counted as unplaced
        retag = '<osmChange><modify><way id="10"><nd ref="1"/><tag k="building" v="school"/></way></modify>' \
                '<create><node id="-1" lat="50.001" lon="30.001"/><node id="-2" lat="50.002" lon="30.002"/>' \
                '<way id="-3"><nd ref="-1"/><nd ref="-2"/><tag k="highway" v="service"/></way></create></osmChange>'
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            made_up_pack(game / 'mods' / 'earthng_c.zip')
            for pack, box in (('earthng_c.zip', [60.0, 40.0, 60.003, 40.003]),          # outside the pack
                              ('earthng_c.zip', [50.0, 30.0, 51.0, 31.0]),              # too large a square
                              ('earthng_gone.zip', [50.0, 30.0, 50.003, 30.003])):      # no such pack
                got = service.cmd_import_osc(retag, pack=pack, box=box)
                self.assertEqual((len(got['edits']), got['stats']['add'], got['stats']['unplaced']), (1, 1, 1), (pack, box))

    def test_a_new_layer_named_in_any_script(self):
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            got = service.cmd_edit_layer_save(name='mine', layer=doc_of(hide(1)), title='Мій двір')
            self.assertRegex(got['name'], r'^layer-[0-9a-f]{8}$')
            self.assertEqual(got['layer']['title'], 'Мій двір')
            self.assertEqual(edit_layers.list_layers(game), [{'name': got['name'], 'title': 'Мій двір', 'count': 1}])
            # the same title again is the same layer; a plain name is itself, and keeps the title its file has
            again = service.cmd_edit_layer_save(name=got['name'], layer=doc_of(hide(2)), title='Мій двір', baseline=[U(1)])
            self.assertEqual((again['name'], again['edits']), (got['name'], 1))
            # saved as another layer that exists: the page read none of that one, so all of it stays
            other = service.cmd_edit_layer_save(name='mine', layer=doc_of(hide(5)), title='Мій двір', baseline=[U(2)])
            self.assertEqual([e['id'] for e in other['layer']['edits']], [U(2), U(5)])
            edit_layers.save_layer(game, 'yard', doc_of(title='Двір на Прилужній'))
            self.assertEqual(service.cmd_edit_layer_save(layer=doc_of(hide(3)), title='yard')['layer']['title'], 'Двір на Прилужній')
            with self.assertRaises(ValueError):
                service.cmd_edit_layer_save(name='layers', layer=doc_of(hide(4)))

    def test_no_game_folder_no_save(self):
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            service.settings['mods'] = str(Path(d) / 'not-there')
            with self.assertRaisesRegex(ValueError, 'not a BeamNG user folder'):
                service.cmd_edit_layer_save(name='mine', layer=doc_of(hide(1)))
            self.assertFalse((Path(d) / 'not-there').exists())

    def test_an_osm_update_of_a_second_square_keeps_the_first(self):
        import osm_update

        def way(wid, x):
            ring = [[50.001, x], [50.001, x + 2e-4], [50.0012, x + 2e-4], [50.0012, x], [50.001, x]]
            return {'type': 'way', 'id': wid, 'tags': {'building': 'yes'}, 'geometry': [{'lat': a, 'lon': b} for a, b in ring]}
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            made_up_pack(game / 'mods' / 'earthng_c.zip')
            own = hide(9, target=dict(TARGET, id='90:0', at=[50.0055, 30.0055]))
            edit_layers.save_layer(game, 'osm-update', doc_of(own))
            # square 1: the pack's building 20:0 is not on the map, a new one is; square 2: one new building
            answers = iter([{'elements': [way(70, 30.002)]}, {'elements': [way(71, 30.005)]}])
            with patch.object(osm_update, 'fetch', side_effect=lambda q, **kw: next(answers)):
                for box in ([50.0, 30.0, 50.003, 30.003], [50.0, 30.004, 50.003, 30.007]):
                    service.cmd_osm_update('earthng_c.zip', box)
                    service.job.join(30)
            done = [json.loads(line) for line in service.out.getvalue().splitlines() if '"done"' in line]
            self.assertEqual([m['result'] for m in done], ['complete', 'complete'], done)
            edits = edit_layers.load_layer(game, 'osm-update')['edits']
            self.assertEqual(sorted((e['op'], str(e.get('note'))) for e in edits),
                             [('add', 'OSM way 70'), ('add', 'OSM way 71'), ('hide', 'None'), ('hide', 'not on the map any more')])

    def test_an_osm_update_that_got_no_map_changes_nothing(self):
        import osm_update
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            made_up_pack(game / 'mods' / 'earthng_c.zip')
            timed_out = {'elements': [], 'remark': 'runtime error: Query timed out'}
            with patch.object(osm_update, 'fetch', side_effect=lambda q, **kw: timed_out):
                service.cmd_osm_update('earthng_c.zip', [50.0, 30.0, 50.003, 30.003])
                service.job.join(30)
            done = [json.loads(line) for line in service.out.getvalue().splitlines() if '"done"' in line][-1]
            self.assertEqual(done['result'], 'failed')
            self.assertIn('timed out', done['error'])
            self.assertEqual(edit_layers.list_layers(game), [], 'no layer that hides the square')

    def test_stop_ends_an_osm_update(self):
        import osm_update
        with tempfile.TemporaryDirectory() as d:
            service, game = self.service(d)
            made_up_pack(game / 'mods' / 'earthng_c.zip')
            asked = []

            def urlopen(*a, **kw):
                asked.append(a)
                service.cancel.set()                 # Stop pressed while the first server is busy
                raise OSError('502 Bad Gateway')
            with patch.object(osm_update.urllib.request, 'urlopen', urlopen):
                service.cmd_osm_update('earthng_c.zip', [50.0, 30.0, 50.003, 30.003])
                service.job.join(30)
            done = [json.loads(line) for line in service.out.getvalue().splitlines() if '"done"' in line][-1]
            self.assertEqual((done['result'], len(asked)), ('stopped', 1), done)
            os.replace(game / 'mods' / 'earthng_c.zip', game / 'mods' / 'moved.zip')      # the pack is not held open


if __name__ == '__main__':
    unittest.main()
