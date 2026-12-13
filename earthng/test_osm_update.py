"""osm_update.py: the map's changes since the pack as edits (buildings), on a made-up pack and answer.

python -m unittest discover -s earthng -p test_osm_update.py
"""
import tempfile
import threading
import unittest
from pathlib import Path

import osm_update
import pack_edits


class Frame:
    """1e-5 degrees = 1 m, both ways (near enough for the test's few metres)."""
    def to_frame(self, lat, lon):
        return (lon - 30) * 1e5, (lat - 50) * 1e5

    def to_geo(self, x, y):
        return 50 + y / 1e5, 30 + x / 1e5


def ring_geo(x0, y0, x1, y1):
    f = Frame()
    return [list(f.to_geo(x, y)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def pack_building(aid, x0, y0, x1, y1, **tags):
    rings = [[[x, y, 10] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]]
    geo = ring_geo(x0, y0, x1, y1)
    return {'id': f'{aid}:0', 'kind': 'building', 'tags': tags, 'rings': rings, 'geo': geo + [geo[0]],
            'at': [sum(p[0] for p in geo) / 4, sum(p[1] for p in geo) / 4]}


def way(wid, x0, y0, x1, y1, **tags):
    geo = ring_geo(x0, y0, x1, y1)
    return {'type': 'way', 'id': wid, 'tags': tags, 'geometry': [{'lat': p[0], 'lon': p[1]} for p in geo + [geo[0]]]}


class DiffTests(unittest.TestCase):
    def test_tags_outlines_new_and_gone_buildings(self):
        found = {'frame': Frame(), 'features': {'buildings': [
            pack_building(20, 0, 0, 20, 20, building='yes', **{'building:levels': '5'}),
            pack_building(40, 50, 0, 70, 20, building='yes'),
            pack_building(60, 100, 0, 120, 20, building='yes', **{'e2r_style': 'x'}),
            pack_building(80, 150, 0, 170, 20, building='retail', **{'building:part': 'yes'}),
        ]}}
        answer = {'elements': [
            way(10, 0, 0, 20, 20, building='yes', **{'building:levels': '9'}),        # levels changed
            way(20, 50, 0, 70, 25, building='yes'),                                   # drawn again, 5 m longer
            way(40, 150, 0, 170, 20, **{'building:part': 'yes'}),                     # a part as it was
            way(50, 200, 0, 220, 20, building='house'),                               # new
        ]}
        box = [50 - 1e-4, 30 - 1e-4, 50 + 4e-4, 30 + 3e-3]
        edits, stats = osm_update.diff(found, answer, box)
        self.assertEqual(stats, {'tag': 1, 'shape': 1, 'add': 1, 'hide': 1, 'same': 1, 'skipped': 0})
        by = {(e['op'], (e.get('target') or {}).get('id')): e for e in edits}
        self.assertEqual(by[('tag', '20:0')]['set'], {'building:levels': '9'})
        self.assertEqual(len(by[('shape', '40:0')]['ring']), 4)
        self.assertIn(('hide', '60:0'), by)
        add = by[('add', None)]
        self.assertEqual(add['tags'], {'building': 'house'})
        pack_edits.check({'schema': pack_edits.SCHEMA, 'edits': edits})

    def test_roads_of_a_pack_with_their_osm_way_take_the_map_tags(self):
        def road(nodes, way=None, **tags):
            if way:
                tags['e2r_way'] = way
            return {'id': '1', 'nodes': nodes, 'tags': tags, 'geo': [[50, 30], [50.001, 30.001]], 'at': [50.0005, 30.0005]}
        found = {'features': {'roads': [road([1, 2], '70', highway='residential', name='Стара'),
                                        road([2, 3], '70', highway='residential', name='Стара'),
                                        road([5, 6], '71', highway='service', surface='asphalt'),
                                        road([7, 8], None, highway='primary')]}}
        answer = {'elements': [{'type': 'way', 'id': 70, 'tags': {'highway': 'tertiary', 'name': 'Нова'}},
                               {'type': 'way', 'id': 71, 'tags': {'highway': 'service', 'surface': 'asphalt'}}]}
        stats = {}
        edits = osm_update.road_diff(found, answer, stats)
        self.assertEqual(stats, {'road_tag': 2, 'road_same': 1, 'roads_unknown': 1})
        self.assertEqual(edits[0]['set'], {'highway': 'tertiary', 'name': 'Нова'})
        self.assertEqual(edits[0]['target']['way'], '70')
        self.assertEqual(edits[1]['target']['nodes'], ['2', '3'], 'each segment of the way')
        pack_edits.check({'schema': pack_edits.SCHEMA, 'edits': edits})

    def test_an_unfinished_or_empty_answer_is_an_error_not_a_square_of_gone_buildings(self):
        from test_edit_layers import made_up_pack
        timed_out = {'elements': [], 'remark': 'runtime error: Query timed out in "query" at line 1 after 91 seconds.'}
        with tempfile.TemporaryDirectory() as d:
            pack = Path(d) / 'earthng_c.zip'
            made_up_pack(pack)
            box = [50.0, 30.0, 50.003, 30.003]
            for answer in (timed_out, {'elements': []}, {'remark': 'x'}, []):
                with self.assertRaises(ValueError, msg=answer):
                    osm_update.update(pack, box, answer)
            # the map with the pack's building on it: nothing to do, and nothing hidden
            doc, stats = osm_update.update(pack, box, {'elements': [way(10, 100, 100, 120, 120, building='yes')]})
            self.assertEqual((doc['edits'], stats['hide'], stats['same']), ([], 0, 1))

    def test_a_server_that_did_not_finish_is_passed_over_for_the_next(self):
        good = {'elements': [way(10, 0, 0, 20, 20, building='yes')]}
        answers = {'a': {'elements': [], 'remark': 'runtime error: out of memory'}, 'b': good}
        asked = []

        def post(url):
            asked.append(url)
            return answers[url]
        self.assertIs(osm_update.fetch('q', urls=('a', 'b'), waits=(0,), post=post), good)
        self.assertEqual(asked, ['a', 'b'])
        with self.assertRaisesRegex(RuntimeError, 'out of memory'):
            osm_update.fetch('q', urls=('a',), waits=(0, 0), post=post)

    def test_stop_ends_the_asking(self):
        stop = threading.Event()
        stop.set()
        asked = []
        with self.assertRaises(InterruptedError):
            osm_update.fetch('q', urls=('a', 'b'), waits=(0, 30, 30), cancel=stop, post=asked.append)
        self.assertEqual(asked, [], 'no server asked, no wait slept through')

    def test_an_outline_of_several_ways_is_joined_or_left_alone(self):
        whole = ring_geo(0, 0, 20, 20)

        def relation(rid, *ways, **tags):
            members = [{'type': 'way', 'ref': n, 'role': 'outer', 'geometry': [{'lat': p[0], 'lon': p[1]} for p in w]}
                       for n, w in enumerate(ways)]
            return {'type': 'relation', 'id': rid, 'tags': dict(tags, type='multipolygon'), 'members': members}
        # the outline as two ways, the second drawn against the first
        two = relation(10, whole[:3], [whole[0], whole[3], whole[2]], building='yes')
        self.assertEqual(osm_update.outers(two), [whole[:3] + [whole[3], whole[0]]])
        found = {'frame': Frame(), 'features': {'buildings': [pack_building(21, 0, 0, 20, 20, building='yes'),
                                                              pack_building(23, 50, 0, 70, 20, building='yes')]}}
        open_one = relation(11, ring_geo(50, 0, 70, 20)[:3], building='yes')       # its other way is not in the answer
        box = [50 - 1e-4, 30 - 1e-4, 50 + 4e-4, 30 + 3e-3]
        edits, stats = osm_update.diff(found, {'elements': [two, open_one]}, box)
        self.assertEqual(edits, [], 'no outline of three points for the first, no hide or shape for the second')
        self.assertEqual((stats['same'], stats['skipped'], stats['shape'], stats['hide']), (1, 1, 0, 0))

    def test_tags_the_pack_build_gave_are_not_tags_the_map_lost(self):
        found = {'frame': Frame(), 'features': {'buildings': [
            # a part: wall material and colour of the building it stands in (fast_sources.link_parts)
            pack_building(20, 0, 0, 20, 20, building='yes', e2r_part='1', e2r_of='40',
                          **{'building:part': 'yes', 'building:colour': 'white', 'building:material': 'brick'}),
            # a building that holds parts in the air: a height of the pack build's
            pack_building(40, 50, 0, 70, 20, building='yes', height='136'),
            # and a tag the map did lose
            pack_building(60, 100, 0, 120, 20, building='yes', **{'roof:shape': 'gabled'}),
        ]}}
        answer = {'elements': [way(10, 0, 0, 20, 20, **{'building:part': 'yes'}), way(20, 50, 0, 70, 20, building='yes'),
                               way(30, 100, 0, 120, 20, building='yes')]}
        edits, stats = osm_update.diff(found, answer, [50 - 1e-4, 30 - 1e-4, 50 + 4e-4, 30 + 3e-3])
        self.assertEqual([(e['op'], e['target']['id'], e.get('unset')) for e in edits], [('tag', '60:0', ['roof:shape'])])

    def test_what_the_game_would_refuse_is_left_out_not_written(self):
        long_name = 'Дуже довга назва ' * 20                                         # 340 bytes: over the game's 255
        huge = {'type': 'way', 'id': 50, 'tags': {'building': 'yes'},
                'geometry': [{'lat': 50 + i * 1e-7, 'lon': 30 + (i % 2) * 1e-4} for i in range(2500)]}
        huge['geometry'].append(huge['geometry'][0])
        found = {'frame': Frame(), 'features': {'buildings': [pack_building(20, 0, 0, 20, 20, building='yes')]}}
        answer = {'elements': [way(10, 0, 0, 20, 20, building='yes', name=long_name, shop=''), huge]}
        edits, stats = osm_update.diff(found, answer, [50 - 1e-4, 30 - 1e-4, 50 + 4e-4, 30 + 3e-3])
        self.assertEqual((edits, stats['skipped'], stats['same']), ([], 1, 1))

    def test_a_second_square_keeps_the_first_and_the_players_own(self):
        def at(lat, lon, op='hide', note=None, ident='20:0'):
            e = {'id': osm_update.new_id(), 'op': op,
                 'target': {'kind': 'buildings', 'id': ident, 'at': [lat, lon], 'box': [lat, lon, lat + 1e-4, lon + 1e-4]}}
            if note:
                e['note'] = note
            return e
        first = at(50.001, 30.001, note=osm_update.GONE)                    # an earlier update, another square
        stale = at(50.005, 30.005, note=osm_update.GONE, ident='40:0')      # an earlier update of this square
        added = {'id': osm_update.new_id(), 'op': 'add', 'kind': 'buildings', 'tags': {'building': 'yes'},
                 'ring': [[50.005, 30.005], [50.005, 30.0051], [50.0051, 30.0051]], 'note': 'OSM way 77'}
        own = at(50.0055, 30.0055, ident='60:0')                             # the player's own, in this square
        old_tag = dict(at(50.0056, 30.0056, op='tag', ident='80:0'), set={'building': 'yes'})    # written before notes
        new_tag = dict(at(50.0056, 30.0056, op='tag', note=osm_update.NOTE, ident='80:0'), set={'building': 'school'})
        merged = osm_update.merge([first, stale, added, own, old_tag], [new_tag], [50.004, 30.004, 50.007, 30.007])
        self.assertEqual(merged, [first, own, new_tag])

    def test_the_query_asks_for_buildings_and_their_parts(self):
        q = osm_update.query(50.441, 30.52, 50.44, 30.51)
        self.assertIn('way["building"](50.440000,30.510000,50.441000,30.520000)', q)
        self.assertIn('building:part', q)
        self.assertIn('way["highway"]', q)


if __name__ == '__main__':
    unittest.main()


class PackReadTests(unittest.TestCase):
    def test_a_box_of_a_made_up_pack_by_its_affine_frame(self):
        import json, tempfile, zipfile, os
        import country_format as binary
        import pack_read
        cell = {k: [] for k in binary.KINDS}
        cell['terrain'] = {'nx': 2, 'ny': 2, 'heights': [10, 10, 10, 10]}
        cell['buildings'] = [{'id': '20:0', 'kind': 'building', 'height': 9, 'minHeight': 0, 'tags': {'building': 'yes'},
                              'rings': [[[100, 100, 10], [120, 100, 10], [120, 120, 10], [100, 120, 10], [100, 100, 10]]]},
                             {'id': '40:0', 'kind': 'building', 'height': 9, 'minHeight': 0, 'tags': {'building': 'yes'},
                              'rings': [[[900, 900, 10], [920, 900, 10], [920, 920, 10], [900, 920, 10], [900, 900, 10]]]}]
        payload = binary.encode_cell(cell, [0, 0])
        block, m = binary.encode_block({binary.slot(0, 0): payload})
        geo = [0, 0, 30.0, 50.0, 1e-5, 0, 0, 1e-5]       # lon = 30 + 1e-5 x, lat = 50 + 1e-5 y
        region = {'id': 'r1', 'cellSize': 1000, 'tileSize': 500, 'geo': geo,
                  'blocks': {'0_0': {'mask': m, 'path': '/earthng/countries/c/regions/r1/blocks/0_0.bin'}}}
        country = {'regions': [{'id': 'r1', 'manifest': '/earthng/countries/c/regions/r1/manifest.json',
                                'coverage': [[30.0, 50.0, 30.01, 50.01]]}]}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'pack.zip')
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr('earthng/countries/c/manifest.json', json.dumps(country))
                z.writestr('earthng/countries/c/regions/r1/manifest.json', json.dumps(region))
                z.writestr('earthng/countries/c/regions/r1/blocks/0_0.bin', block)
            reader = pack_read.PackReader(path)
            r = reader.region_at(50.001, 30.001)
            x, y = r.to_frame(*r.to_geo(123.0, 456.0))
            self.assertAlmostEqual(x, 123, places=6)
            self.assertAlmostEqual(y, 456, places=6)
            got = pack_read.features_in(reader, 50.0005, 30.0005, 50.002, 30.002)
            self.assertEqual([f['id'] for f in got['features']['buildings']], ['20:0'], 'only what has its middle in the box')
            self.assertAlmostEqual(got['features']['buildings'][0]['at'][0], 50.0011, places=6)
            self.assertIsNone(reader.region_at(51, 31))
            with self.assertRaises(ValueError):
                pack_read.features_in(reader, 50, 30, 50.2, 30.2)
            reader.zip.close()
