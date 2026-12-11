"""A country pack cut into sections: each one a pack the game's own catalog accepts."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import pack_sections

CATALOG = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r/countries.lua'
ROOT = 'earthng/countries/testland/'
DATE = (2020, 1, 1, 0, 0, 0)
WEST, EAST = 'e0100-n500', 'e0115-n500'          # two regions side by side, 1.5 by 1 degrees
BOXES = {WEST: [10.0, 50.0, 11.5, 51.0], EAST: [11.5, 50.0, 13.0, 51.0]}


def photo_box(z, x, y):
    size = 2 ** z
    return [x / size, y / size, (x + 1) / size, (y + 1) / size]


def country_pack(path, extra=None):
    """A small country pack with everything a real one holds, laid out as build_country writes it."""
    manifest = {
        'schemaVersion': 1, 'kind': 'earthng-country', 'id': 'testland', 'title': 'Testland', 'version': '0.4.0',
        'runtime': 'native', 'license': 'ODbL-1.0', 'source': 'OpenStreetMap contributors',
        'credits': [{'source': 'OpenStreetMap contributors', 'data': 'map data', 'license': 'ODbL-1.0',
                     'url': 'https://www.openstreetmap.org/copyright'}],
        'coverage': [BOXES[WEST], BOXES[EAST]],
        'regions': [{'id': rid, 'license': 'ODbL-1.0', 'coverage': [BOXES[rid]],
                     'manifest': f'/{ROOT}regions/{rid}/manifest.json'} for rid in (WEST, EAST)],
    }
    files = {ROOT + 'manifest.json': json.dumps(manifest).encode(), ROOT + 'CREDITS.txt': b'credits\n'}
    for n, rid in enumerate((WEST, EAST)):
        blocks = {key: {'mask': 'ff', 'path': f'/{ROOT}regions/{rid}/blocks/{key}.bin'} for key in ('0_0', '-1_2')}
        files[f'{ROOT}regions/{rid}/manifest.json'] = json.dumps(
            {'id': rid, 'schemaVersion': 2, 'bounds': BOXES[rid], 'blocks': blocks, 'landing': [0, 0]}).encode()
        for key in blocks:
            files[f'{ROOT}regions/{rid}/blocks/{key}.bin'] = (rid + key).encode() * 400
        files[f'{ROOT}far/{rid}.bin'] = b'far' + bytes([n]) * 50
        files[f'{ROOT}far/{rid}.color.dds'] = b'DDS ' + bytes([n]) * 300
        files[f'{ROOT}far/{rid}_r.data.dds'] = b'DDS ' + bytes([n + 7]) * 100
        files[f'{ROOT}routing/{rid}.bin'] = b'graph' + bytes([n]) * 80
    index = {'version': 1, 'places': 3, 'pois': 3, 'poiTags': 3,
             'tiles': {'9_10_50': {'box': [10, 50, 11, 51], 'zoom': 9, 'file': '9_10_50.json'},
                       '9_12_50': {'box': [12, 50, 13, 51], 'zoom': 9, 'file': '9_12_50.json'}},
             'raster': {}}
    files[ROOT + 'map/index.json'] = json.dumps(index).encode()
    files[ROOT + 'map/9_10_50.json'] = b'{"roads":"west"}'
    files[ROOT + 'map/9_12_50.json'] = b'{"roads":"east"}'
    files[ROOT + 'map/places.json'] = json.dumps([
        [50.5, 10.5, 9, 'Westown', 'Westown', 0, 9000, 'town', '', ''],
        [50.2, 10.2, 7, 'Westcity', 'Westcity', 0, 500000, 'city', '', ''],
        [50.5, 12.5, 11, 'Eastham', 'Eastham', 0, 300, 'village', '', '']]).encode()
    files[ROOT + 'map/pois.tsv'] = b'cafe\t50.5\t10.5\tWest cafe\nfuel\t50.5\t12.5\tEast fuel\nshop\t50.9\t12.9\tEast shop\n'
    files[ROOT + 'map/poi_tags.tsv'] = b'w-cafe\ne-fuel\ne-shop\n'
    # one coarse sheet over both regions, one fine sheet in each (zoom 8: a tile is 1.4 degrees wide)
    sheets = [{'file': 'c-4-8-5.dds', 'box': photo_box(4, 8, 5), 'minZoom': 6, 'maxZoom': 6},
              {'file': 's-8-135-86.dds', 'box': photo_box(8, 135, 86), 'minZoom': 7, 'maxZoom': 9},
              {'file': 's-8-137-86.dds', 'box': photo_box(8, 137, 86), 'minZoom': 7, 'maxZoom': 9}]
    files[ROOT + 'photos/index.json'] = json.dumps(sheets).encode()
    for sheet in sheets:
        files[ROOT + 'photos/' + sheet['file']] = b'DDS ' + sheet['file'].encode() * 30
    files.update(extra or {})
    with zipfile.ZipFile(path, 'w') as archive:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, DATE)
            stored = name.endswith('.dds')
            info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return files


class Cut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.work.name)
        cls.pack = cls.folder / 'earthng_testland.zip'
        cls.files = country_pack(cls.pack)
        cls.result = pack_sections.cut(cls.pack, cls.folder / 'out', emit=lambda *_: None)
        cls.zips = {s['region']: cls.folder / 'out' / s['file'] for s in cls.result['sections']}

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def read(self, region, name):
        with zipfile.ZipFile(self.zips[region]) as archive:
            return archive.read(ROOT + name)

    def test_one_valid_zip_a_region_named_by_its_section(self):
        self.assertEqual([s['file'] for s in self.result['sections']],
                         ['earthng_testland_r-e0100-n500.zip', 'earthng_testland_r-e0115-n500.zip'])
        self.assertEqual(self.result['left'], [])
        for section in self.result['sections']:
            with zipfile.ZipFile(self.folder / 'out' / section['file']) as archive:
                self.assertIsNone(archive.testzip())
                self.assertFalse([n for n in archive.namelist() if f'/{section["region"]}' in n.replace('r-', '')
                                  and '/r-' not in n], 'a path still under the region id')
            self.assertEqual(section['sha256'], pack_sections.sha256(self.folder / 'out' / section['file']))
            self.assertEqual(section['bounds'], BOXES[section['region']])

    def test_cells_far_and_graph_arrive_byte_for_byte_under_the_section_id(self):
        for rid in (WEST, EAST):
            for old in (f'regions/{rid}/blocks/0_0.bin', f'regions/{rid}/blocks/-1_2.bin', f'far/{rid}.bin',
                        f'far/{rid}.color.dds', f'far/{rid}_r.data.dds', f'routing/{rid}.bin'):
                self.assertEqual(self.read(rid, old.replace(rid, 'r-' + rid)), self.files[ROOT + old], old)
        with zipfile.ZipFile(self.pack) as source, zipfile.ZipFile(self.zips[WEST]) as section:
            before = source.getinfo(f'{ROOT}regions/{WEST}/blocks/0_0.bin')
            after = section.getinfo(f'{ROOT}regions/r-{WEST}/blocks/0_0.bin')
            self.assertEqual((after.compress_type, after.compress_size, after.CRC, after.date_time),
                             (before.compress_type, before.compress_size, before.CRC, before.date_time))

    def test_the_region_manifest_points_at_its_own_blocks(self):
        own = json.loads(self.read(EAST, f'regions/r-{EAST}/manifest.json'))
        self.assertEqual(own['id'], 'r-' + EAST)
        self.assertEqual(own['blocks']['-1_2']['path'], f'/{ROOT}regions/r-{EAST}/blocks/-1_2.bin')
        self.assertEqual(own['landing'], [0, 0])

    def test_the_section_carries_the_country_and_its_one_region(self):
        section = json.loads(self.read(WEST, f'sections/r-{WEST}/section.json'))
        self.assertEqual((section['kind'], section['country'], section['id']), ('earthng-section', 'testland', 'r-' + WEST))
        self.assertEqual(section['title'], 'Testland')
        self.assertEqual(section['sectionTitle'], 'Testland: Westcity')    # the city, not the nearer town
        self.assertEqual(section['coverage'], [BOXES[WEST]])
        self.assertEqual(section['region']['manifest'], f'/{ROOT}regions/r-{WEST}/manifest.json')
        self.assertNotIn('regions', section)
        self.assertIn(b'Testland - Testland: Westcity', self.read(WEST, f'sections/r-{WEST}/CREDITS.txt'))

    def test_a_region_without_a_settlement_is_named_by_its_middle(self):
        self.assertEqual(pack_sections.title_of('Testland', [], [10.0, 50.0, 11.5, 51.0]), 'Testland (50.500, 10.750)')

    def test_the_map_is_cut_to_the_region(self):
        with zipfile.ZipFile(self.zips[EAST]) as archive:
            names = {n[len(f'{ROOT}sections/r-{EAST}/map/'):] for n in archive.namelist() if '/map/' in n}
        self.assertEqual(names, {'index.json', '9_12_50.json', 'places.json', 'pois.tsv', 'poi_tags.tsv'})
        self.assertEqual(self.read(EAST, f'sections/r-{EAST}/map/pois.tsv').count(b'\n'), 2)
        self.assertEqual(self.read(EAST, f'sections/r-{EAST}/map/poi_tags.tsv'), b'e-fuel\ne-shop\n')
        places = json.loads(self.read(WEST, f'sections/r-{WEST}/map/places.json'))
        self.assertEqual([p[3] for p in places], ['Westown', 'Westcity'])

    def test_photos_go_with_every_region_they_touch(self):
        for rid, fine in ((WEST, 's-8-135-86.dds'), (EAST, 's-8-137-86.dds')):
            sheets = json.loads(self.read(rid, f'sections/r-{rid}/photos/index.json'))
            self.assertEqual([s['file'] for s in sheets], ['c-4-8-5.dds', fine])
            self.assertEqual(self.read(rid, f'sections/r-{rid}/photos/{fine}'), self.files[ROOT + 'photos/' + fine])

    def test_the_same_pack_gives_the_same_bytes(self):
        again = pack_sections.cut(self.pack, self.folder / 'again', emit=lambda *_: None)
        self.assertEqual([s['sha256'] for s in again['sections']], [s['sha256'] for s in self.result['sections']])

    def test_only_the_asked_regions_are_cut_and_nothing_else_is_reported_left(self):
        some = pack_sections.cut(self.pack, self.folder / 'some', only={EAST}, emit=lambda *_: None)
        self.assertEqual([s['region'] for s in some['sections']], [EAST])
        self.assertEqual(some['left'], [])

    def test_what_no_section_took_is_named(self):
        pack = self.folder / 'earthng_extra.zip'
        country_pack(pack, {ROOT + 'notes/readme.txt': b'hello'})
        result = pack_sections.cut(pack, self.folder / 'extra', emit=lambda *_: None)
        self.assertEqual(result['left'], [ROOT + 'notes/readme.txt'])

    def test_a_section_pack_is_not_cut_again(self):
        with self.assertRaises(ValueError):
            pack_sections.cut(self.zips[WEST], self.folder / 'twice', emit=lambda *_: None)


class InTheGame(unittest.TestCase):
    """The cut sections through the game's own catalog (countries.lua), mounted as the game would."""

    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.work.name)
        cls.pack = cls.folder / 'earthng_testland.zip'
        country_pack(cls.pack)
        result = pack_sections.cut(cls.pack, cls.folder / 'out', emit=lambda *_: None)
        cls.sections = [cls.folder / 'out' / s['file'] for s in result['sections']]

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def scan(self, zips):
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute('''
          mounted, documents, files = {}, {}, {}
          FS = {findFiles=function() return mounted end, fileExists=function(self, path) return files[path] == true end}
          jsonReadFile=function(path) return documents[path] end
        ''')
        mod = lua.execute(CATALOG.read_text(encoding='utf8'))

        def table(value):
            if isinstance(value, dict):
                return lua.table_from({k: table(v) for k, v in value.items()})
            if isinstance(value, list):
                return lua.table_from([table(v) for v in value])
            return value

        paths, docs = [], {}
        for path in zips:
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    paths.append('/' + name)
                    if name.endswith(('/manifest.json', '/section.json')) and name.count('/') in (3, 5):
                        docs['/' + name] = json.loads(archive.read(name))
        lua.globals().mounted = table(paths)
        lua.globals().files = table({p: True for p in paths})
        lua.globals().documents = table(docs)
        found, errors = mod.scan()
        return mod, list(found.values()), [dict(e) for e in errors.values()]

    def test_one_section_alone_is_a_country_you_can_land_in(self):
        mod, found, errors = self.scan(self.sections[:1])
        self.assertEqual(errors, [])
        self.assertEqual([c.id for c in found], ['testland'])
        self.assertEqual([r.id for r in found[0].regions.values()], ['r-' + WEST])
        country, region = mod.at(50.5, 10.5)
        self.assertEqual((country.id, region.id), ('testland', 'r-' + WEST))
        self.assertIsNone(mod.at(50.5, 12.5))

    def test_all_sections_make_the_whole_country(self):
        mod, found, errors = self.scan(self.sections)
        self.assertEqual(errors, [])
        self.assertEqual([r.id for r in found[0].regions.values()], ['r-' + WEST, 'r-' + EAST])
        self.assertEqual(mod.at(50.5, 12.5)[1].id, 'r-' + EAST)

    def test_a_section_beside_the_whole_country_pack_does_not_break_the_country(self):
        mod, found, errors = self.scan([self.pack, self.sections[0]])
        self.assertEqual(errors, [])
        self.assertEqual(sorted(r.id for r in found[0].regions.values()), sorted([WEST, EAST, 'r-' + WEST]))
        self.assertEqual(mod.at(50.5, 10.5)[1].id, 'r-' + WEST)    # the section answers first
        self.assertEqual(mod.at(50.5, 12.5)[1].id, EAST)


if __name__ == '__main__':
    unittest.main()
