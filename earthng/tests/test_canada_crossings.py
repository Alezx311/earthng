import json
from pathlib import Path
import tempfile
import unittest

import canada_crossings as rails

try:
    import shapely
    from osmium_compat import osmium
except ImportError:
    shapely = None

LON, LAT = -63.28, 45.36
M = 1 / 111132                         # degrees of latitude in a metre
E = M / .7026                          # and of longitude, here
GATES, LIGHTS, SIGNS = (rails.GEAR[k] for k in ('Active - FLBG', 'Active - FLB', 'Passive'))


def node(x, y, public=True, roads=('Main Street',), way=None, **tags):
    return {'lon': LON + x * E, 'lat': LAT + y * M, 'public': public, 'roads': set(roads), 'way': way,
            'tags': {k.replace('__', ':'): v for k, v in tags.items()}}


def place(x, y, gear, public=True):
    return LON + x * E, LAT + y * M, public, gear


class CreditTests(unittest.TestCase):
    def test_the_credit_follows_the_tiles(self):
        self.assertIsNone(rails.credit({}))
        self.assertIsNone(rails.credit({'crossing_inventory': {'told': 0}}))
        self.assertEqual(rails.credit({'crossing_inventory': {'told': 2}}), rails.CREDIT)


@unittest.skipUnless(shapely, 'shapely and osmium')
class PairTests(unittest.TestCase):
    def test_a_crossing_is_told_and_osm_keeps_its_word(self):
        known = {'railway': 'level_crossing'}
        nodes = {1: node(0, 0, **known), 2: node(200, 0, crossing__barrier='full', **known), 3: node(400, 0), 4: node(900, 0, **known)}
        told = rails.plan(nodes, [place(8, 5, LIGHTS), place(205, 3, LIGHTS), place(400, 9, SIGNS), place(700, 0, GATES)])
        self.assertEqual(told, {1: LIGHTS, 2: {'crossing:light': 'yes'}, 3: {**SIGNS, 'railway': 'level_crossing'}})

    def test_the_tracks_and_carriageways_of_one_road_share_it_and_the_next_street_does_not(self):
        nodes = {1: node(0, 0, roads=(11, 'Main Street')), 2: node(0, 12, roads=(11, 'Main Street')), 3: node(14, 0, roads=(12, 'Main Street')),
                 4: node(35, 0, roads=(13, 'Oak Lane'))}
        told = rails.plan(nodes, [place(2, 2, GATES)])
        self.assertEqual(sorted(told), [1, 2, 3])
        self.assertEqual(rails.plan({1: node(0, 0, roads=(1,)), 2: node(12, 0, roads=(2,))}, [place(1, 0, GATES)]).keys(), {1})

    def test_the_far_carriageway_of_a_divided_highway_has_what_the_near_one_has(self):
        near, east = node(0, 0, roads=(1, '7'), way=(1, 0)), (1, .1)
        def told(x, y, **far):
            return sorted(rails.plan({1: near, 2: node(x, y, **far)}, [place(3, 0, GATES)]))
        self.assertEqual(told(0, 85, roads=(2, '7'), way=(-1, .1)), [1, 2])
        self.assertEqual(told(0, 85, roads=(2, '7'), way=east), [1], 'the same way: another road')
        self.assertEqual(told(0, 85, roads=(2, '14'), way=(-1, 0)), [1])
        self.assertEqual(told(0, 85, roads=(2, '7')), [1], 'a two-way road')
        self.assertEqual(told(0, 140, roads=(2, '7'), way=(-1, 0)), [1])
        own = rails.plan({1: near, 2: node(0, 85, roads=(2, '7'), way=(-1, 0))}, [place(3, 0, GATES), place(2, 88, LIGHTS)])
        self.assertEqual((own[1], own[2]), ({**GATES, 'railway': 'level_crossing'}, {**LIGHTS, 'railway': 'level_crossing'}))

    def test_a_drive_beside_the_street_does_not_take_the_streets_gates(self):
        nodes = {1: node(0, 0), 2: node(24, 0, public=False, roads=('Farm',))}
        self.assertEqual(rails.plan(nodes, [place(14, 0, GATES)]).keys(), {1})
        told = rails.plan(nodes, [place(14, 0, GATES), place(20, 0, SIGNS, public=False)])
        self.assertEqual((told[1]['crossing:light'], told[2]['crossing:light']), ('yes', 'no'))

    def test_only_rows_with_a_place_and_a_known_protection_count(self):
        row = {'Longitude': str(LON), 'Latitude': str(LAT), 'Access': 'Public', 'Protection': 'Active - FLBG'}
        rows = [row, {**row, 'Latitude': '-'}, {**row, 'Protection': 'Other'}, {**row, 'Longitude': '-90'}]
        self.assertEqual(rails.listed(rows, (LON - 1, LAT - 1, LON + 1, LAT + 1)), [(LON, LAT, True, GATES)])
        self.assertEqual(rails.plan({}, []), {})


@unittest.skipUnless(shapely, 'shapely and osmium')
class TileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def tiles(self):
        """A railway north to south; a street, a bridge and a footway across it."""
        from osmium.osm import mutable
        folder = self.root / 'tiles'
        folder.mkdir()
        writer = osmium.SimpleWriter(str(folder / 'a.osm.pbf'))
        for k in range(5):
            writer.add_node(mutable.Node(id=k + 1, location=(LON, LAT + k * 300 * M), version=1,
                                         tags={'railway': 'level_crossing', 'name': 'x'} if k == 1 else {}))
        for k in range(1, 4):
            writer.add_node(mutable.Node(id=10 + k, location=(LON - .002, LAT + k * 300 * M), version=1))
        writer.add_way(mutable.Way(id=1, nodes=[1, 2, 3, 4, 5], version=1, tags={'railway': 'rail'}))
        for k, tags in ((1, {'highway': 'residential'}), (2, {'highway': 'primary', 'bridge': 'yes'}), (3, {'highway': 'footway'})):
            writer.add_way(mutable.Way(id=k + 1, nodes=[10 + k, k + 1], version=1, tags=tags))
        writer.close()
        box = [LON - .01, LAT - .01, LON + .01, LAT + .02]
        (folder / 'index.json').write_text(json.dumps({'package_box': box, 'tiles': {'a': {'file': 'a.osm.pbf', 'coverage': box}}}))
        return folder

    def test_a_road_and_a_railway_from_two_tiles_meet(self):
        from osmium.osm import mutable
        folder = self.root / 'two'
        folder.mkdir()
        for name, tags in (('a', {'highway': 'primary'}), ('b', {'railway': 'rail'})):
            writer = osmium.SimpleWriter(str(folder / f'{name}.osm.pbf'))
            for k, place in ((1, (LON, LAT)), (2 + (name == 'b'), (LON + .01, LAT + .01 * (name == 'b')))):
                writer.add_node(mutable.Node(id=k, location=place, version=1))
            writer.add_way(mutable.Way(id=ord(name), nodes=[1, 2 + (name == 'b')], version=1, tags=tags))
            writer.close()
        found = rails.crossings(folder, {'tiles': {n: {'file': f'{n}.osm.pbf'} for n in 'ab'}})
        self.assertEqual({k: (v['public'], v['roads']) for k, v in found.items()}, {1: (True, {ord('a')})})

    def test_a_one_way_road_is_told_with_where_it_goes(self):
        from osmium.osm import mutable
        folder = self.root / 'ways'
        folder.mkdir()
        writer = osmium.SimpleWriter(str(folder / 'a.osm.pbf'))
        for k in range(3):
            for row in range(3):
                writer.add_node(mutable.Node(id=10 * row + k + 1, location=(LON + (k - 1) * 50 * E, LAT + row * 40 * M), version=1))
        writer.add_way(mutable.Way(id=1, nodes=[2, 12, 22], version=1, tags={'railway': 'rail'}))
        for row, said in enumerate(('yes', '-1', 'no')):
            writer.add_way(mutable.Way(id=2 + row, nodes=[10 * row + k for k in (1, 2, 3)], version=1,
                                       tags={'highway': 'trunk', 'ref': '7', 'oneway': said}))
        writer.close()
        found = rails.crossings(folder, {'tiles': {'a': {'file': 'a.osm.pbf'}}})
        way = {k: v['way'] and round(v['way'][0] / M) for k, v in found.items()}
        self.assertEqual(way, {2: 100, 12: -100, 22: None})

    def inventory(self, protection='Active - FLBG'):
        rows = [f'{LAT + 305 * M:.5f},{LON:.5f},Public,{protection}'] + ['-,-,Private,Passive'] * 999
        return ('\ufeffLatitude,Longitude,Access,Protection\n' + '\n'.join(rows)).encode()

    def test_the_copy_has_the_gates_and_the_source_stays(self):
        source, said, asked = self.tiles(), [], []

        def opener(url):
            asked.append(url)
            return self.inventory()
        before = {p.name: p.read_bytes() for p in source.iterdir()}
        self.assertEqual(list(rails.crossings(source, json.loads(before['index.json']))), [2])
        out = rails.enrich(source, self.root / 'cache', said.append, opener)
        tags = {o.id: dict(o.tags) for o in osmium.FileProcessor(str(out / 'a.osm.pbf'), osmium.osm.NODE) if len(o.tags)}
        self.assertEqual(tags, {2: {'railway': 'level_crossing', 'name': 'x', **GATES}})
        self.assertEqual(sum(1 for _ in osmium.FileProcessor(str(out / 'a.osm.pbf'))), 12)
        index = json.loads((out / 'index.json').read_text())
        self.assertEqual((index['crossing_inventory']['gates'], index['tiles']['a']['bytes']), (1, (out / 'a.osm.pbf').stat().st_size))
        self.assertEqual(rails.credit(index), rails.CREDIT)
        self.assertEqual({p.name: p.read_bytes() for p in source.iterdir()}, before)
        self.assertEqual(rails.enrich(source, self.root / 'cache', said.append, opener), out)
        self.assertEqual(len(asked), 1)

    def test_a_source_other_sources_were_joined_to_still_gives_a_region_id(self):
        import build_country
        source = self.tiles()
        names = set()
        for end in 'ab':
            long = source.rename(self.root / ('newfoundland-and-labrador-user-cells-12345678' + '-lidar-12345678' * 3 + end))
            out = rails.enrich(long, self.root / 'cache', lambda text: None, lambda url: self.inventory())
            self.assertRegex(out.name, build_country.ID)
            names.add(out.name)
            source = long
        self.assertEqual(len(names), 2)

    def test_a_page_instead_of_the_list_is_asked_for_again_then_said(self):
        waits = []
        with self.assertRaisesRegex(RuntimeError, 'did not answer'):
            rails.fetch(self.root, opener=lambda url: b'<html>busy</html>', wait=waits.append)
        self.assertEqual((waits, list(self.root.rglob('*.csv'))), ([2, 4, 8], []))


if __name__ == '__main__':
    unittest.main()
