"""The numbers of a pack: every feature counted in one cell only, whatever cells keep a copy of it."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import country_format as fmt
import pack_stats


def cell(origin, roads=(), buildings=(), points=(), areas=(), lines=(), junctions=()):
    """A compiled cell from lists of vertices in region metres."""
    xyz = lambda pts: [[x, y, 0.] for x, y in pts]
    return fmt.encode_cell({
        'terrain': {'rect': [origin[0], origin[1], origin[0] + 1000, origin[1] + 1000], 'nx': 2, 'ny': 2,
                    'heights': [1., 2., 3., 4.]},
        'roads': [{'id': f'r{n}', 'width': 6., 'tags': {'highway': 'residential'}, 'nodes': ['a', 'b'],
                   'points': xyz(pts)} for n, pts in enumerate(roads)],
        'junctions': [{'id': f'j{n}', 'height': 1., 'rings': [xyz(pts)]} for n, pts in enumerate(junctions)],
        'buildings': [{'id': f'b{n}', 'kind': 'building', 'height': 9., 'minHeight': 0., 'tags': {'levels': '3'},
                       'rings': [xyz(pts)]} for n, pts in enumerate(buildings)],
        'areas': [{'id': f'a{n}', 'kind': 'forest', 'tags': {}, 'rings': [xyz(pts)]} for n, pts in enumerate(areas)],
        'lines': [{'id': f'l{n}', 'kind': 'fence', 'tags': {}, 'points': xyz(pts)} for n, pts in enumerate(lines)],
        'points': [{'id': f'p{n}', 'kind': kind, 'tags': {'name': 'x'}, 'pos': [x, y, 0.]}
                   for n, (kind, x, y) in enumerate(points)],
    }, origin)


SQUARE = [(100, 100), (120, 100), (120, 120), (100, 120), (100, 100)]
ROAD = [(900, 500), (1200, 500), (1200, 900)]          # starts in the west cell, 300 m + 400 m
WEST = dict(roads=[ROAD], buildings=[SQUARE, [(1040, 10), (1060, 10), (1060, 30), (1040, 10)]],
            points=[('tree', 5, 5), ('poi', 6, 6), ('bench', 7, 7), ('tree', 1050, 50)],
            areas=[SQUARE], lines=[[(10, 10), (20, 20)]], junctions=[SQUARE])
EAST = dict(roads=[ROAD], buildings=[[(1040, 10), (1060, 10), (1060, 30), (1040, 10)]],
            points=[('tree', 1050, 50), ('pin', 1500, 500)])


class Counted(unittest.TestCase):
    def count(self, origin, **what):
        data = cell(origin, **what)
        return pack_stats.count_cell(data, 0, len(data), 1000)

    def test_a_feature_belongs_to_the_cell_its_first_vertex_is_in(self):
        west, east = self.count((0, 0), **WEST), self.count((1000, 0), **EAST)
        self.assertEqual((west['roads'], east['roads']), (1, 0))
        self.assertAlmostEqual(west['road_km'], 0.7)
        self.assertEqual(east['road_km'], 0)
        self.assertEqual((west['buildings'], east['buildings']), (1, 1))
        self.assertEqual((west['points'], west['trees'], west['places']), (3, 1, 1))
        self.assertEqual((east['points'], east['trees'], east['places']), (2, 1, 1))
        self.assertEqual((west['areas'], west['lines'], west['junctions']), (1, 1, 1))

    def test_ground_is_covered_where_a_road_or_a_building_is_and_not_in_an_empty_cell(self):
        self.assertEqual(self.count((0, 0), **WEST)['area_km2'], 1)
        self.assertEqual(self.count((0, 0), points=[('tree', 5, 5)], areas=[SQUARE])['area_km2'], 0)
        sea = self.count((0, 0))
        self.assertEqual((sea['cells'], sea['area_km2'], sea['roads']), (1, 0, 0))

    def test_a_cell_that_does_not_end_where_its_features_do_is_refused(self):
        data = cell((0, 0), **WEST) + b'\x01'
        with self.assertRaises(ValueError):
            pack_stats.count_cell(data, 0, len(data), 1000)


class Kinds(unittest.TestCase):
    """What the roads are, how high the ground and the houses go."""

    def count(self, origin=(0, 0)):
        road = lambda n, tags, pts: {'id': f'r{n}', 'width': 6., 'tags': tags, 'nodes': ['a', 'b'],
                                     'points': [[x, y, 0.] for x, y in pts]}
        house = lambda n, height: {'id': f'b{n}', 'kind': 'building', 'height': height, 'minHeight': 0., 'tags': {},
                                   'rings': [[[x, y, 0.] for x, y in SQUARE]]}
        data = fmt.encode_cell({
            'terrain': {'rect': [0, 0, 1000, 1000], 'nx': 2, 'ny': 2, 'heights': [12., 340.5, -3., 8.]},
            'roads': [road(0, {'highway': 'motorway', 'bridge': 'yes'}, [(0, 0), (300, 400)]),
                      road(1, {'highway': 'tertiary_link', 'tunnel': 'no'}, [(0, 0), (0, 1000)]),
                      road(2, {'highway': 'living_street', 'tunnel': 'building_passage'}, [(10, 10), (10, 260)]),
                      road(3, {'highway': 'path', 'name': 'track'}, [(10, 10), (110, 10)]),
                      road(4, {'highway': 'motorway'}, [(-50, 0), (5000, 0)])],      # begins in another cell
            'junctions': [], 'buildings': [house(0, 9.), house(1, 170.), house(2, 31.5)], 'areas': [],
            'lines': [{'id': 'l0', 'kind': 'path', 'tags': {}, 'points': [[1., 1., 0.], [2., 2., 0.]]}],
            'points': [{'id': f'p{n}', 'kind': kind, 'tags': {}, 'pos': [5., 5., 0.]}
                       for n, kind in enumerate(['crossing', 'crossing', 'bench', 'tree'])],
        }, origin)
        return pack_stats.count_cell(data, 0, len(data), 1000)

    def test_road_length_is_split_by_the_kind_of_way_and_adds_up_to_all_of_it(self):
        got = self.count()
        self.assertAlmostEqual(got['highway_km'], 0.5)
        self.assertAlmostEqual(got['main_km'], 1.0)
        self.assertAlmostEqual(got['street_km'], 0.25)
        self.assertAlmostEqual(got['path_km'], 0.1)
        self.assertAlmostEqual(got['road_km'], got['highway_km'] + got['main_km'] + got['street_km'] + got['path_km'])
        self.assertAlmostEqual(got['bridge_km'], 0.5)
        self.assertAlmostEqual(got['tunnel_km'], 0.25)      # tunnel=no is not a tunnel

    def test_records_and_what_stands_in_the_street(self):
        got = self.count()
        self.assertEqual((got['tallest_m'], got['highest_m']), (170.0, 340.5))
        self.assertEqual((got['crossings'], got['benches'], got['trees'], got['points']), (2, 1, 1, 4))

    def test_records_are_kept_and_not_added_and_old_numbers_join_without_them(self):
        one = pack_stats.rounded(self.count())
        old = {key: 1 for key in ('cells', 'roads', 'road_km', 'buildings')}       # counted before version 2
        both = pack_stats.summed([one, dict(one, tallest_m=20.0, highest_m=900.0), old, None])
        self.assertEqual((both['tallest_m'], both['highest_m']), (170.0, 900.0))
        self.assertEqual(both['buildings'], 7)
        self.assertEqual(both['v'], pack_stats.VERSION)
        self.assertNotIn('tallest_m', pack_stats.summed([old]))


class Pack(unittest.TestCase):
    def test_a_pack_gives_each_region_its_numbers_and_they_add_up(self):
        root = 'earthng/countries/testland/'
        manifest = json.dumps({'cellSize': 1000}).encode()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'earthng_testland.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr(root + 'manifest.json', b'{}')
                for region, slot, what, origin in (('west', 0, WEST, (0, 0)), ('east', 1, EAST, (1000, 0))):
                    block, _ = fmt.encode_block({slot: cell(origin, **what)})
                    lifted = json.dumps({'cellSize': 1000, 'seaLevel': 20.0}).encode()
                    archive.writestr(f'{root}regions/{region}/manifest.json', lifted if region == 'east' else manifest)
                    archive.writestr(f'{root}regions/{region}/blocks/0_0.bin', block)
                block, _ = fmt.encode_block({0: cell((0, 0), **WEST), 9: cell((1000, 1000))}, fixed=True)
                archive.writestr(f'{root}regions/west/blocks/0_1.bin', block)   # an EGB3 block reads the same
            regions = pack_stats.regions(path)
            whole = pack_stats.whole(path)
        self.assertEqual(sorted(regions), ['east', 'west'])
        self.assertEqual((regions['west']['cells'], regions['west']['roads'], regions['west']['buildings']), (3, 2, 2))
        self.assertEqual(regions['west']['area_km2'], 2.0)
        self.assertEqual(regions['east']['roads'], 0)
        # the ground of a pack is stored lifted by its sea level: the height above the sea is without it
        self.assertEqual((regions['west']['highest_m'], regions['east']['highest_m']), (4.0, 0.0))   # 4 m under a 20 m lift
        self.assertEqual(whole['buildings'], 3)
        self.assertEqual(whole['road_km'], 1.4)
        self.assertEqual(whole, pack_stats.summed(list(regions.values()) + [None]))


if __name__ == '__main__':
    unittest.main()
