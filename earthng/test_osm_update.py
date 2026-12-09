"""osm_update.py: the map's changes since the pack as edits (buildings), on a made-up pack and answer.

python -m unittest discover -s earthng -p test_osm_update.py
"""
import unittest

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
        self.assertEqual(stats, {'tag': 1, 'shape': 1, 'add': 1, 'hide': 1, 'same': 1})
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
