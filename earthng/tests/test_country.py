"""Native-country source export invariants, independent of BeamNG and network."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon

import build_country as country
import country_format as binary
import fast_sources as sources


ROAD = {'xy': [[-200, 100], [33, 100], [33, 600], [1400, 600]],
        'prof': [[0, 233, 500, 733, 2100], [40, 41, 50, 55, 65]],
        'width': 7, 'tags': {'highway': 'residential', 'name': 'Вулиця'},
        'nodes': [9007199254740993, 9007199254740994]}


class Terrain:
    def sample(self, xy):
        xy = np.asarray(xy)
        return 40 + xy[:, 0] * .01 + xy[:, 1] * .02


class Store:
    def __init__(self):
        self.frame = sources.Frame.at(30.52, 50.45)
        self.terrain = Terrain()
        self.source_index = {'source': 'C:\\private\\sources\\ukraine-260918.osm.pbf'}
        self.db = Mock()
        self.queries = []

    def covered(self, rect):
        return rect[0] >= 0 and rect[1] >= 0 and rect[2] <= 2000 and rect[3] <= 1000

    def query(self, rect):
        self.queries.append(rect)
        road = (17, 'road', copy.deepcopy(ROAD), LineString(ROAD['xy']))
        return [road, (-1, 'junction', {'h': 50 + sources.ROAD_LIFT},
                       Polygon([(0, 0), (20, 0), (20, 20), (0, 20)])), road]

    def scenery(self, rect):
        building = (1, 'building', {'tags': {'building': 'yes', 'height': '12 m', 'min_height': '3'}},
                    Polygon([(900, 0), (1100, 0), (1100, 100), (900, 100)],
                            holes=[[(950, 25), (950, 75), (1050, 75), (1050, 25)]]))
        return [building, building,
                (2, 'water', {'tags': {}}, Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])),
                (-3, 'fence', {'tags': {'barrier': 'fence'}}, LineString([(900, 30), (1100, 30)])),
                (-4, 'stop', {'tags': {'highway': 'bus_stop'}}, Point(1000, 20))]


class CountryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # the fixture's box is Kyiv: the registers' real places stay out of it
        venues = patch.object(country.venues, 'catalogue', return_value=[])
        self.venues = venues.start()
        self.addCleanup(venues.stop)
        self.root = Path(self.temp.name)
        self.region = self.root / 'source'
        self.region.mkdir()
        self.store = Store()
        self.meta = {'id': 'test_region', 'generator': sources.VERSION, 'bbox': [30, 50, 31, 51],
                     'frame': self.store.frame.spec(), 'dem': '/private/dem', 'source': '/private/osm'}
        self.save_meta()
        (self.region / 'sources.sqlite').write_bytes(b'author-only database')
        (self.region / 'do-not-ship.exe').write_bytes(b'not a game dependency')

    def save_meta(self):
        (self.region / 'region.json').write_text(json.dumps(self.meta), encoding='utf8')

    def build(self, bbox=(-1000, 0, 2000, 1000)):
        with patch.object(sources, 'Store', return_value=self.store):
            return country.build_country('ua', 'Україна', '0.1.0', [self.region],
                                         self.root / 'mods', bbox, emit=lambda _: None)

    def test_a_pack_carries_its_routing_graph(self):
        with zipfile.ZipFile(self.build()) as archive:
            graphs = [n for n in archive.namelist() if '/routing/' in n]
            manifests = [n for n in archive.namelist() if n.endswith('/manifest.json') and '/regions/' in n]
            self.assertEqual(len(graphs), len(manifests))
            region = manifests[0].split('/')[4]
            self.assertTrue(archive.read(f'earthng/countries/ua/routing/{region}.bin'))

    def test_imagery_is_packaged_in_both_country_and_section_roots(self):
        import build_area_photos
        image_dir = self.root / 'imagery'
        image_dir.mkdir()
        index = image_dir / 'selection.json'
        index.write_text(json.dumps([{'file': 'sheet.dds', 'box': [0, 0, 1, 1],
                                     'minZoom': 6, 'maxZoom': 18, 'credit': build_area_photos.CREDIT}]))
        (image_dir / 'sheet.dds').write_bytes(b'DDS test sheet')
        for section in (None, {'id': 'test-region', 'title': 'Area'}):
            with patch.object(sources, 'Store', return_value=self.store):
                result = country.build_country('ua', 'Україна', '1', [self.region], self.root / 'mods',
                    bbox=(-1000, 0, 2000, 1000), emit=lambda _: None, section=section, photo_index=index)
            root = 'earthng/countries/ua' + ('/sections/test-region' if section else '')
            with zipfile.ZipFile(result) as archive:
                self.assertEqual(archive.read(root + '/photos/sheet.dds'), b'DDS test sheet')
                self.assertEqual(json.loads(archive.read(root + '/photos/index.json'))[0]['file'], 'sheet.dds')
                self.assertIn(b'CC-BY-4.0', archive.read(root + '/CREDITS.txt'))

    def test_sections_carry_their_own_map_without_a_country_zip(self):
        data = self.root / 'map'
        data.mkdir()
        (data / 'index.json').write_text(json.dumps({'version': 1, 'tiles': {}}))
        (data / 'places.json').write_text('[]')
        with patch.object(sources, 'Store', return_value=self.store):
            result = country.build_country('ua', 'Ukraine', '1', [self.region], self.root / 'mods',
                bbox=(-1000, 0, 2000, 1000), emit=lambda _: None, map_data=data,
                section={'id': 'test-region', 'title': 'Area'})
        with zipfile.ZipFile(result) as archive:
            root = 'earthng/countries/ua/sections/test-region/'
            self.assertIn(root + 'map/index.json', archive.namelist())
            self.assertIn(root + 'map/places.json', archive.namelist())
            self.assertFalse(any(n.startswith('earthng/planet/') for n in archive.namelist()))

    def test_a_section_zip_holds_one_region_and_no_country_manifest(self):
        import shapely
        region = {'dir': self.region, 'core': None, 'id': 'kyiv'}
        outline = shapely.box(*self.store.frame.geo_bbox([0, 0, 900, 900]))
        with patch.object(sources, 'Store', return_value=self.store):
            whole = country.build_country('ua', 'Україна', '0.1.0', [region], self.root / 'mods',
                                          (-1000, 0, 2000, 1000), emit=lambda _: None,
                                          section={'id': 'kyiv', 'title': 'Kyiv'})
            cut = country.build_country('ua', 'Україна', '0.1.0', [dict(region, shape=outline)],
                                        self.root / 'cut', (-1000, 0, 2000, 1000), emit=lambda _: None,
                                        section={'id': 'kyiv', 'title': 'Kyiv'})
        self.assertEqual(whole.name, 'earthng_ua_kyiv.zip')
        with zipfile.ZipFile(whole) as archive:
            names = archive.namelist()
            self.assertNotIn('earthng/countries/ua/manifest.json', names)
            section = json.loads(archive.read('earthng/countries/ua/sections/kyiv/section.json'))
            self.assertEqual((section['kind'], section['country'], section['id']), ('earthng-section', 'ua', 'kyiv'))
            self.assertEqual((section['title'], section['sectionTitle']), ('Україна', 'Kyiv'))
            self.assertNotIn('regions', section)
            self.assertEqual((section['region']['id'], section['region']['title']), ('kyiv', 'Kyiv'))
            data = json.loads(archive.read(section['region']['manifest'].lstrip('/')))
            self.assertEqual(data['cellCount'], 2)
        with zipfile.ZipFile(cut) as archive:
            section = json.loads(archive.read('earthng/countries/ua/sections/kyiv/section.json'))
            data = json.loads(archive.read(section['region']['manifest'].lstrip('/')))
            self.assertEqual(data['cellCount'], 1)  # the outline holds only cell 0_0
        with self.assertRaises(ValueError):
            country.build_country('ua', 'Україна', '0.1.0', [region], self.root / 'bad', emit=lambda _: None,
                                  section={'id': 'other', 'title': 'Other'})

    def test_sources_only_country_zip_and_exact_export_coverage(self):
        result = self.build()
        with zipfile.ZipFile(result) as archive:
            names = archive.namelist()
            self.assertTrue(all(name.startswith('earthng/countries/ua/') and name.endswith(('.json', '.bin', '.dds'))
                                for name in names if name != 'earthng/countries/ua/CREDITS.txt'))
            self.assertIn('earthng/countries/ua/CREDITS.txt', names)     # the data's credits travel along
            # the far view (build_country._add_far) comes only from the native Map Builder
            far = sorted(n for n in names if n.startswith('earthng/countries/ua/far/'))
            import native_tool
            if native_tool.tool():
                self.assertEqual(far, [f'earthng/countries/ua/far/test-region{s}'
                                       for s in ('.bin', '.color.dds', '_r.data.dds')])
            # country, region, one block of two source cells, the credits, the routing graph
            self.assertEqual(len(names), 5 + len(far))
            index = json.loads(archive.read('earthng/countries/ua/manifest.json'))
            self.assertEqual(index['runtime'], 'native')
            self.assertEqual(index['sourceFormat'], country.FORMAT)
            self.assertEqual(index['title'], 'Україна')
            self.assertEqual(index['source'], 'OpenStreetMap contributors')
            self.assertEqual(index['license'], 'ODbL-1.0')
            self.assertEqual(index['sourceId'], 'ukraine-260918')
            self.assertEqual(index['sourceDate'], '2026-09-18')
            descriptor = index['regions'][0]
            self.assertEqual(descriptor['id'], 'test-region')
            region = json.loads(archive.read(descriptor['manifest'].lstrip('/')))
            self.assertEqual((region['schemaVersion'], region['runtime'], region['blockCells']), (2, 'lua', 8))
            self.assertEqual(region['sourceId'], index['sourceId'])
            self.assertEqual(region['sourceDate'], index['sourceDate'])
            self.assertEqual(region['cellCount'], 2)
            self.assertEqual(region['seaLevel'], sources.LIFT)  # the DEM sea surface in region metres
            self.assertEqual(set(region['blocks']), {'0_0'})
            block = region['blocks']['0_0']
            self.assertEqual(block['mask'], '3000000000000000')  # slots 0 and 1: cells 0_0 and 1_0
            self.assertEqual(region['coverage'], [self.store.frame.geo_bbox([0, 0, 2000, 1000])])
            self.assertEqual(index['coverage'], region['coverage'])
            self.assertNotIn('landing', region)  # 2 x 1 km has no full 3 x 3 km landing neighbourhood
            self.assertNotIn('/private', archive.read(descriptor['manifest'].lstrip('/')).decode())
            self.assertEqual(len(region['geo']), 8)
            data = archive.read(block['path'].lstrip('/'))
            self.assertEqual(data[:4], b'EGB3' if country.FIXED_CELLS else b'EGB2')
            ranges = binary.decode_block(data)
            self.assertEqual(sorted(ranges), [0, 1])
            cell = binary.decode_cell(data, (1000, 0), [1000, 0, 2000, 1000], *ranges[1])
            self.assertEqual(cell['terrain']['rect'], [1000, 0, 2000, 1000])
            self.assertEqual(cell['roads'][0]['nodes'][0], '9007199254740993')
        self.store.db.close.assert_called_once()

    def test_rich_export_does_not_resume_a_baseline_region(self):
        import fast_style
        output = self.root / 'mods'
        opts = dict(bbox=(-1000, 0, 2000, 1000), emit=lambda _: None)
        # Simulate an interrupted country with this completed part still on disk.
        with patch.object(country.shutil, 'rmtree'), patch.object(sources, 'Store', return_value=self.store), \
                patch.object(fast_style, 'POIS', False):
            country.build_country('ua', 'Україна', '1', [self.region], output,
                                  experiments={'detail': True, 'shopfront': True}, **opts)
        parts = output / '.earthng_ua.parts'
        self.assertEqual(len(list(parts.glob('*.part'))), 1)
        calls_before = len(self.store.queries)
        with patch.object(sources, 'Store', return_value=self.store), patch.object(fast_style, 'POIS', True):
            path = country.build_country('ua', 'Україна', '1', [self.region], output,
                                         experiments={'detail': True, 'shopfront': True}, **opts)
        self.assertGreater(len(self.store.queries), calls_before)
        with zipfile.ZipFile(path) as archive:
            index = json.loads(archive.read('earthng/countries/ua/manifest.json'))
            region = json.loads(archive.read(index['regions'][0]['manifest'].lstrip('/')))
            self.assertEqual(region['experiments'], {'detail': True, 'shopfront': True})

    def test_deflated_block_reads_back(self):
        data = b'terrain-grid' * 80
        target = self.root / 'one.zip'
        with zipfile.ZipFile(target, 'w', allowZip64=True) as archive:
            country._write(archive, 'earthng/countries/ua/regions/r/blocks/0_0.bin', data)
        with zipfile.ZipFile(target) as archive:
            info = archive.getinfo('earthng/countries/ua/regions/r/blocks/0_0.bin')
            self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED)
            self.assertEqual(info.date_time, (2020, 1, 1, 0, 0, 0))
            self.assertLess(info.compress_size, len(data))
            self.assertEqual(archive.read(info), data)

    def test_cancel_stops_before_a_pack_is_published(self):
        cancel = threading.Event()
        cancel.set()
        with patch.object(sources, 'Store', return_value=self.store):
            with self.assertRaisesRegex(InterruptedError, 'build stopped'):
                country.build_country('ua', 'Title', '1', [self.region], self.root / 'mods',
                                      (-1000, 0, 2000, 1000), emit=lambda _line: None, cancel=cancel)
        self.assertEqual(list((self.root / 'mods').glob('earthng_ua.zip')), [])

    def test_binary_cell_round_trip_keeps_centimetres_and_shared_seams(self):
        a = country.compile_cell(self.store, [0, 0, 1000, 1000])
        b = country.compile_cell(self.store, [1000, 0, 2000, 1000])
        da = binary.decode_cell(binary.encode_cell(a, (0, 0)), (0, 0), [0, 0, 1000, 1000])
        db = binary.decode_cell(binary.encode_cell(b, (1000, 0)), (1000, 0), [1000, 0, 2000, 1000])
        self.assertEqual(da['roads'], db['roads'])  # same integers whatever the cell origin
        for kind in binary.KINDS:
            self.assertEqual([f['id'] for f in da[kind]], [f['id'] for f in a[kind]])
        for p, q in zip(a['roads'][0]['points'], da['roads'][0]['points']):
            self.assertTrue(all(abs(x - y) <= .005 for x, y in zip(p, q)))
        self.assertEqual(da['roads'][0]['tags'], ROAD['tags'])
        self.assertEqual(da['buildings'][0]['height'], 12.)
        self.assertEqual(len(da['buildings'][0]['rings']), 2)
        self.assertEqual(da['points'][0]['pos'], [1000., 20., 50.4])
        heights = da['terrain']['heights']
        self.assertTrue(all(abs(x - y) <= .05 for x, y in zip(heights, a['terrain']['heights'])))
        self.assertEqual(heights[40::41], db['terrain']['heights'][0::41])
        with self.assertRaisesRegex(ValueError, 'trailing'):
            binary.decode_cell(binary.encode_cell(a, (0, 0)) + b'\x00', (0, 0), [0, 0, 1000, 1000])
        with self.assertRaisesRegex(ValueError, 'truncated'):
            binary.decode_cell(binary.encode_cell(a, (0, 0))[:-3], (0, 0), [0, 0, 1000, 1000])

    def test_roads_read_alone_are_the_roads_of_the_cell_and_each_comes_once(self):
        road = {'id': 'way/7', 'width': 8, 'tags': {'highway': 'primary', 'name': 'Хрещатик'}, 'nodes': ['1', '2'],
                'points': [[10, 20, 3], [900, 40.5, 4]]}
        other = {'id': 'way/8', 'width': 4, 'tags': {}, 'nodes': ['2', '3'], 'points': [[5, 5, 0], [6, 6, 0]]}
        cell = {'terrain': {'nx': 2, 'ny': 2, 'heights': [1, 2, 3, 4]}, 'roads': [road, other],
                'buildings': [{'id': 'b', 'kind': 'yes', 'height': 3, 'minHeight': 0, 'tags': {}, 'rings': [[[0, 0, 0], [1, 0, 0], [1, 1, 0]]]}]}
        data = binary.encode_cell(cell, (1000, 0))
        whole = binary.decode_cell(data, (1000, 0), [1000, 0, 2000, 1000])['roads']
        seen = set()
        self.assertEqual(binary.decode_roads(data, (1000, 0), 0, len(data), seen), whole)
        self.assertEqual(seen, {'way/7', 'way/8'})
        self.assertEqual(binary.decode_roads(data, (1000, 0), 0, len(data), seen), [])
        seen = {'way/7'}
        self.assertEqual(binary.decode_roads(data, (1000, 0), 0, len(data), seen), whole[1:])

    def test_large_areas_are_cut_to_the_padded_cell(self):
        forest = (5, 'forest', {'tags': {'landuse': 'forest'}},
                  Polygon([(-5000, -5000), (6000, -5000), (6000, 6000), (-5000, 6000)]))
        self.store.scenery = lambda rect: [forest]
        cell = country.compile_cell(self.store, [0, 0, 1000, 1000])
        ring = cell['areas'][0]['rings'][0]
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        self.assertEqual((min(xs), min(ys), max(xs), max(ys)), (-100, -100, 1100, 1100))

    def test_a_power_line_past_the_downloaded_ground_ends_at_its_last_pole_on_it(self):
        # Truro, Nova Scotia: one runs 17 km past a small map, and took 4 of its 48 cells with it
        sample = self.store.terrain.sample

        def ground(xy):
            if (np.asarray(xy, dtype=float).reshape(-1, 2)[:, 1] < -3000).any():
                raise FileNotFoundError('no_dem: 12/1327/1470.png')
            return sample(xy)
        self.store.terrain.sample = ground
        poles = [(500, 900), (500, 100), (500, -2900), (500, -9000), (700, -9000), (900, -2900), (900, 500)]
        self.store.scenery = lambda rect: [(9, 'power', {'tags': {'power': 'line'}}, LineString(poles))]
        runs = country.compile_cell(self.store, [0, 0, 1000, 1000])['lines']
        self.assertEqual([[tuple(p[:2]) for p in run['points']] for run in runs], [poles[:3], poles[5:]])
        self.assertEqual([run['id'] for run in runs], ['9:0', '9:1'])
        self.store.scenery = lambda rect: [(9, 'power', {'tags': {'power': 'line'}}, LineString(poles[:3]))]
        whole = country.compile_cell(self.store, [0, 0, 1000, 1000])['lines']
        self.assertEqual([[tuple(p[:2]) for p in run['points']] for run in whole], [poles[:3]])
        self.store.terrain.sample = Mock(side_effect=ValueError('non-finite DEM'))
        with self.assertRaisesRegex(ValueError, 'non-finite'):  # only missing ground is passed over
            country.compile_cell(self.store, [0, 0, 1000, 1000])

    def test_ragged_package_edge_reads_quarters_from_several_tiles(self):
        calls = []

        def scenery(rect):
            calls.append(rect)
            if rect[2] - rect[0] > 600:
                raise ValueError('no_osm scenery coverage: ragged edge')
            if rect[0] < 0 and rect[1] < 0:
                raise ValueError('no_osm scenery coverage: open sea')
            return [(7, 'water', {'tags': {}}, Polygon([(0, 0), (50, 0), (50, 50)]))]
        self.store.scenery = scenery
        cell = country.compile_cell(self.store, [0, 0, 1000, 1000])
        self.assertEqual(len(cell['areas']), 1)  # one area, though three quarters returned it
        self.assertGreater(len(calls), 5)
        self.store.scenery = Mock(side_effect=ValueError('broken tile'))
        with self.assertRaisesRegex(ValueError, 'broken tile'):
            country.compile_cell(self.store, [0, 0, 1000, 1000])

    def test_grid_region_lands_on_roads_and_clips_coverage_to_its_core(self):
        self.store.covered = lambda rect: -3000 <= rect[0] and rect[2] <= 3000 and -3000 <= rect[1] and rect[3] <= 3000
        lon, lat = self.store.frame.geographic([-1500, 1500], [-1500, 1500])
        core = [float(lon[0]), float(lat[0]), float(lon[1]), float(lat[1])]
        with patch.object(sources, 'Store', return_value=self.store):
            result = country.build_country('ua', 'Україна', '1', [{'dir': self.region, 'core': core, 'id': 'e0300-n500'}],
                                           self.root / 'mods', emit=lambda _: None, landing=(50.45, 30.52))
        with zipfile.ZipFile(result) as archive:
            index = json.loads(archive.read('earthng/countries/ua/manifest.json'))
            self.assertEqual(index['landing'], {'lat': 50.45, 'lon': 30.52})
            region = json.loads(archive.read(index['regions'][0]['manifest'].lstrip('/')))
        self.assertEqual(region['id'], 'e0300-n500')
        self.assertEqual(region['cellCount'], 36)  # core +- 4 km margin, cut to source coverage
        self.assertEqual(set(region['blocks']), {'-1_-1', '0_-1', '-1_0', '0_0'})
        x, y = region['landing']
        self.assertTrue(-1000 <= x <= 1000 and -1000 <= y <= 1000)
        for box in region['coverage']:
            self.assertTrue(core[0] <= box[0] < box[2] <= core[2] and core[1] <= box[1] < box[3] <= core[3])

    def test_full_feature_halo_holes_profile_and_terrain_seams(self):
        a = country.compile_cell(self.store, [0, 0, 1000, 1000])
        b = country.compile_cell(self.store, [1000, 0, 2000, 1000])
        self.assertEqual(self.store.queries[0], [-100, -100, 1100, 1100])
        self.assertEqual(a['roads'], b['roads'])
        self.assertEqual(len(a['roads']), 1)  # duplicate source rows are harmless
        points = a['roads'][0]['points']
        self.assertIn([33., 100., 41.], points)  # original bend is exact
        self.assertIn([33., 367., 50.], points)  # solved profile knot is exact
        self.assertEqual(points[0], [-200., 100., 40.])  # full line, not clipped to the cell
        self.assertEqual(points[-1], [1400., 600., 65.])
        self.assertEqual(a['roads'][0]['nodes'][0], '9007199254740993')
        self.assertEqual(a['buildings'], b['buildings'])
        building = a['buildings'][0]
        self.assertEqual(len(a['buildings']), 1)
        self.assertEqual(len(building['rings']), 2)
        self.assertEqual(building['height'], 12.)
        self.assertEqual(building['minHeight'], 3.)
        self.assertEqual(a['junctions'][0]['height'], 50.)
        self.assertEqual(a['points'][0]['pos'], [1000., 20., 50.4])
        self.assertEqual(a['lines'][0]['kind'], 'fence')
        self.assertEqual(a['areas'][0]['kind'], 'water')
        ta, tb = a['terrain'], b['terrain']
        self.assertEqual((ta['nx'], ta['ny'], len(ta['heights'])), (41, 41, 1681))
        self.assertEqual(ta['heights'][40::41], tb['heights'][0::41])

    def test_identical_sources_produce_identical_zip(self):
        first = self.build().read_bytes()
        # the clock has moved on: a member stamped with it (routing was) shows now, not once in a while
        with patch('time.time', return_value=1.8e9):
            second = self.build().read_bytes()
        self.assertEqual(first, second)

    def test_failed_export_preserves_previous_archive_and_removes_temporary(self):
        target = self.build()
        expected = target.read_bytes()
        self.store.terrain.sample = Mock(side_effect=FileNotFoundError('no_dem'))
        with self.assertRaisesRegex(ValueError, 'no_dem'):  # every cell lacked elevation
            self.build()
        self.assertEqual(target.read_bytes(), expected)
        self.assertEqual(list(target.parent.glob('*.tmp')), [])

    def test_no_coverage_does_not_create_available_country(self):
        with self.assertRaisesRegex(ValueError, 'no fully covered source cells'):
            self.build(bbox=(-2000, -2000, -1000, -1000))
        self.assertFalse((self.root / 'mods' / 'earthng_ua.zip').exists())

    def test_bad_metadata_paths_and_normalized_duplicate_ids_are_rejected(self):
        for invalid in ('../escape', '-ua', 'ua-', 'ua_'):
            with self.subTest(country_id=invalid), self.assertRaisesRegex(ValueError, 'country id'):
                country.build_country(invalid, 'Title', '1', [self.region], self.root)
        self.meta['generator'] = 'old-index'
        self.save_meta()
        with self.assertRaisesRegex(ValueError, 'unsupported source index'):
            self.build()
        self.meta['generator'] = sources.VERSION
        self.save_meta()
        other = self.root / 'other'
        other.mkdir()
        (other / 'region.json').write_text(json.dumps(dict(self.meta, id='test-region')), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'duplicate region'):
            country.build_country('ua', 'Title', '1', [self.region, other], self.root)

    def test_source_provenance_never_exports_paths_or_invents_invalid_date(self):
        fields = country._provenance(self.meta, {'source': '/private/data/romania-261014.osm.pbf'})
        self.assertEqual(fields['sourceId'], 'romania-261014')
        self.assertEqual(fields['sourceDate'], '2026-10-14')
        self.assertNotIn('/private', json.dumps(fields))
        fields = country._provenance(self.meta, {'source': 'area-261399.osm.pbf'})
        self.assertNotIn('sourceDate', fields)

    def test_a_pack_lists_its_places_for_missions(self):
        self.venues.return_value = [{'type': 'demo', 'ref': '12', 'lat': 50.44, 'lon': 30.63}]
        credit = {'source': 'Оператор мережі', 'data': 'list of places', 'url': 'https://example.org/'}
        with patch.dict(country.venues.TYPES, {'demo': {'credit': credit}}), zipfile.ZipFile(self.build()) as archive:
            manifest = json.loads(archive.read('earthng/countries/ua/manifest.json'))
            self.assertEqual(manifest['venues'], 1)
            self.assertEqual(manifest['credits'][-1], credit)
            self.assertEqual(json.loads(archive.read('earthng/countries/ua/venues.json')), self.venues.return_value)
            self.assertIn('Оператор мережі', archive.read('earthng/countries/ua/CREDITS.txt').decode('utf-8'))

    def test_a_pack_carries_the_credits_of_its_data(self):
        # a pack shared without the repo still names its sources and their licences
        land = {'source': 'Republic of Estonia Land and Spatial Development Board (Maa- ja Ruumiamet)',
                'data': 'Elevation data, 10 m DTM, extracted 2026', 'license': 'Estonian Land Board open data licence',
                'url': 'https://geoportaal.maaruum.ee/opendata-licence'}
        region = {'dir': self.region, 'core': None, 'id': 'kyiv'}
        plain = self.build()
        with patch.object(sources, 'Store', return_value=self.store):
            section = country.build_country('ua', 'Україна', '0.1.0', [region], self.root / 'sec',
                                            (-1000, 0, 2000, 1000), emit=lambda _: None,
                                            section={'id': 'kyiv', 'title': 'Kyiv'}, credits=[land])
        with zipfile.ZipFile(plain) as archive:
            manifest = json.loads(archive.read('earthng/countries/ua/manifest.json'))
            self.assertEqual(manifest['credits'], list(country.CREDITS))
            text = archive.read('earthng/countries/ua/CREDITS.txt').decode('utf-8')
            self.assertIn('OpenStreetMap contributors', text)
            self.assertIn('ODbL-1.0', text)
            self.assertNotIn('Maa- ja Ruumiamet', text)
        with zipfile.ZipFile(section) as archive:
            manifest = json.loads(archive.read('earthng/countries/ua/sections/kyiv/section.json'))
            self.assertEqual(manifest['credits'], [*country.CREDITS, land])
            text = archive.read('earthng/countries/ua/sections/kyiv/CREDITS.txt').decode('utf-8')
            self.assertIn('Maa- ja Ruumiamet', text)
            self.assertIn('https://geoportaal.maaruum.ee/opendata-licence', text)

    def test_multiple_independent_regions_have_separate_namespaces(self):
        other = self.root / 'other'
        other.mkdir()
        (other / 'region.json').write_text(json.dumps(dict(self.meta, id='second-region')), encoding='utf8')
        with patch.object(sources, 'Store', side_effect=lambda _: Store()):
            result = country.build_country('ua', 'Title', '1', [self.region, other], self.root,
                                           bbox=[0, 0, 1000, 1000], emit=lambda _: None)
        with zipfile.ZipFile(result) as archive:
            index = json.loads(archive.read('earthng/countries/ua/manifest.json'))
            self.assertEqual(len(index['regions']), 2)
            self.assertTrue(any('/second-region/blocks/' in name for name in archive.namelist()))

    def test_a_fine_local_dem_exports_a_ten_metre_grid(self):
        import types
        fine = types.SimpleNamespace(terrain=country.Despiked(types.SimpleNamespace(zoom=13)))
        self.assertEqual(country.grid_step(fine), country.GRID_FINE)
        self.assertEqual(country.grid_step(types.SimpleNamespace(terrain=Terrain())), country.GRID)

    def test_dem_spikes_and_pits_take_the_neighbourhood_median_with_equal_seams(self):
        class Noisy:
            def sample(self, xy):
                xy = np.asarray(xy)
                h = 40 + xy[:, 0] * .2  # a steep, real 20 % slope stays
                h[(np.abs(xy[:, 0] - 1000) < 1) & (np.abs(xy[:, 1] - 500) < 1)] += 230  # a spike
                h[(np.abs(xy[:, 0] - 500) < 1) & (np.abs(xy[:, 1] - 500) < 1)] -= 90   # a pit
                return h
        terrain = country.Despiked(Noisy())
        self.assertEqual(list(terrain.sample([[1000, 500], [500, 500], [300, 300]])), [240., 140., 100.])
        self.store.terrain = terrain
        a = country.compile_cell(self.store, [0, 0, 1000, 1000])['terrain']['heights']
        b = country.compile_cell(self.store, [1000, 0, 2000, 1000])['terrain']['heights']
        self.assertEqual(a[40::41], b[0::41])
        self.assertEqual((a[20 * 41 + 40], a[20 * 41 + 20]), (240., 140.))  # spike and pit gone

    def test_coastline_sinks_the_blurred_sea_and_keeps_its_land_dry_with_equal_seams(self):
        # the coast runs east along y = 500, land (north) on its left; the DEM is a 3 m shelf
        coast = (-9, 'coastline', {'tags': {'natural': 'coastline'}}, LineString([(-3000, 500), (5000, 500)]))
        flat = Mock(sample=lambda xy: np.full(len(xy), sources.LIFT + 3.0))
        scenery = self.store.scenery
        self.store.scenery = lambda rect: scenery(rect) + [coast]
        self.store.terrain = flat
        cell = country.compile_cell(self.store, [0, 0, 1000, 1000])
        heights = np.array(cell['terrain']['heights']).reshape(41, 41)
        self.assertTrue((heights[:20] < sources.LIFT - 1).all())        # sea under the plane
        self.assertTrue((heights[21:] == sources.LIFT + 3.0).all())     # land keeps its DEM
        self.assertLess(heights[0, 0], heights[19, 0])                   # deeper away from shore
        self.assertNotIn('coastline', {f['kind'] for f in cell['lines']})
        right = country.compile_cell(self.store, [1000, 0, 2000, 1000])['terrain']['heights']
        self.assertEqual(cell['terrain']['heights'][40::41], right[0::41])
        # low land beside the coast stays above the sea plane; a polder farther in keeps its DEM
        self.store.terrain = Mock(sample=lambda xy: np.full(len(xy), sources.LIFT - 2.0))
        low = np.array(country.compile_cell(self.store, [0, 0, 1000, 1000])['terrain']['heights']).reshape(41, 41)
        self.assertTrue((low[21:33] >= sources.LIFT + 0.6).all())
        self.assertTrue((low[33:] == sources.LIFT - 2.0).all())

    def test_a_coastline_way_held_by_several_tiles_is_cached_once(self):
        # Every source tile of an island carries the island's whole coastline; a worker visits
        # hundreds of tiles, and each tile's copy (a list of tuples, ~110 bytes a vertex) kept in
        # a cache that never shrank took gigabytes of an export worker (Saaremaa: 4.9 GB).
        import types
        folder = self.root / 'coast'
        folder.mkdir()
        osm = ('<?xml version="1.0"?><osm version="0.6">'
               '<node id="1" lat="59.000" lon="24.000" version="1"/>'
               '<node id="2" lat="59.000" lon="24.020" version="1"/>'
               '<node id="3" lat="59.010" lon="24.040" version="1"/>'
               '<way id="10" version="1"><nd ref="1"/><nd ref="2"/><nd ref="3"/>'
               '<tag k="natural" v="coastline"/></way></osm>')
        for name in ('a.osm', 'b.osm'):
            (folder / name).write_text(osm, encoding='utf8')
        frame = sources.Frame.at(24.02, 59.0)
        store = types.SimpleNamespace(
            frame=frame, meta={'source': str(folder)},
            source_index={'tiles': {'a': {'file': 'a.osm', 'coverage': [23.95, 58.95, 24.025, 59.05]},
                                    'b': {'file': 'b.osm', 'coverage': [24.015, 58.95, 24.1, 59.05]}}})
        box = country._local_bbox(frame, [23.99, 58.99, 24.05, 59.02])
        lines = country._coastlines(store, box)
        self.assertEqual(len(lines), 1)
        x, y = frame.local([24.000, 24.020, 24.040], [59.000, 59.000, 59.010])
        self.assertTrue(np.allclose(np.asarray(lines[0].coords), np.column_stack([x, y])))
        self.assertEqual(len(store._coast_ways), 1)          # one copy, though two tiles hold it
        self.assertEqual(len(country._coastlines(store, box)), 1)       # and the cache answers again

    def test_coastline_nearest_shore_decides_beside_a_narrow_cape(self):
        # a cape 200 m wide pointing north (land inside, counter-clockwise outline): the sea 300 m
        # east of it is still sea although the cape's far shore is within the band
        cape = LineString([(600, -3000), (600, 900), (500, 1000), (400, 900), (400, -3000)])
        coast = (-9, 'coastline', {'tags': {'natural': 'coastline'}}, cape)
        self.store.scenery = lambda rect: [coast]
        self.store.terrain = Mock(sample=lambda xy: np.full(len(xy), sources.LIFT + 3.0))
        heights = np.array(country.compile_cell(self.store, [0, 0, 1000, 1000])['terrain']['heights']).reshape(41, 41)
        self.assertLess(heights[10, 36], sources.LIFT - 1)               # x = 900: sea east of the cape
        self.assertLess(heights[10, 4], sources.LIFT - 1)                # x = 100: sea west of it
        self.assertEqual(heights[10, 20], sources.LIFT + 3.0)            # x = 500: the cape itself

    def test_a_harbour_at_sea_level_sinks_under_the_sea_plane(self):
        harbour = shapely.box(100, 100, 500, 500)
        water = (-9, 'water', {'tags': {'natural': 'water', 'water': 'harbour'}}, harbour)
        self.store.scenery = lambda rect: [water]
        self.store.terrain = Mock(sample=lambda xy: np.full(len(xy), sources.LIFT + 6.0))
        heights = np.array(country.compile_cell(self.store, [0, 0, 1000, 1000])['terrain']['heights']).reshape(41, 41)
        self.assertLess(heights[12, 12], sources.LIFT)                   # (300, 300): the harbour
        self.assertEqual(heights[30, 30], sources.LIFT + 6.0)            # (750, 750): the shore

    def test_an_inland_port_keeps_its_level(self):
        water = (-9, 'water', {'tags': {'natural': 'water', 'water': 'harbour'}}, shapely.box(100, 100, 500, 500))
        self.store.scenery = lambda rect: [water]
        self.store.terrain = Mock(sample=lambda xy: np.full(len(xy), sources.LIFT + 90.0))
        heights = np.array(country.compile_cell(self.store, [0, 0, 1000, 1000])['terrain']['heights']).reshape(41, 41)
        self.assertEqual(heights[12, 12], sources.LIFT + 90.0)

    def test_nonfinite_geometry_and_terrain_are_rejected(self):
        data = copy.deepcopy(ROAD)
        self.assertNotIn('e2r_way', country.road_feature(1, data)['tags'])
        data['way'] = 4401
        self.assertEqual(country.road_feature(1, data)['tags']['e2r_way'], '4401', 'the OSM way, for edits')
        self.assertNotIn('e2r_way', ROAD['tags'], 'the source row is not changed')
        data['prof'][1][0] = float('nan')
        with self.assertRaisesRegex(ValueError, 'non-finite'):
            country.road_feature(1, data)
        self.store.terrain.sample = lambda xy: np.full(len(xy), float('inf'))
        with self.assertRaisesRegex(ValueError, 'non-finite'):
            country.compile_cell(self.store, [0, 0, 1000, 1000])


if __name__ == '__main__':
    unittest.main()


class ResumablePartTests(unittest.TestCase):
    def test_a_part_is_reused_only_for_the_same_region_and_settings(self):
        import tempfile
        from pathlib import Path
        import build_country
        region = {'dir': 'C:/x/fast-index/fast-18-abc', 'core': [30, 50, 31.5, 51], 'id': 'e0300-n500'}
        key = build_country._part_key(region, None, {'block': 'postsoviet'}, None)
        with patch.object(build_country, 'FIXED_CELLS', not build_country.FIXED_CELLS):
            self.assertNotEqual(key, build_country._part_key(region, None, {'block': 'postsoviet'}, None))
        self.assertEqual(key, build_country._part_key(dict(region), None, {'block': 'postsoviet'}, None))
        self.assertNotEqual(key, build_country._part_key(region, None, {'block': 'nordic'}, None))
        self.assertNotEqual(key, build_country._part_key(dict(region, dir='C:/x/fast-index/fast-18-def'),
                                                         None, {'block': 'postsoviet'}, None))
        import shapely
        first = dict(region, shape=shapely.box(30, 50, 30.5, 50.5))
        second = dict(region, shape=shapely.box(30, 50, 30.6, 50.5))
        first_key = build_country._part_key(first, None, {'block': 'postsoviet'}, None)
        self.assertNotEqual(key, first_key)
        self.assertNotEqual(first_key, build_country._part_key(second, None, {'block': 'postsoviet'}, None))
        self.assertEqual(first_key, build_country._part_key(
            dict(region, shape=shapely.geometry.mapping(first['shape'])), None, {'block': 'postsoviet'}, None))
        self.assertTrue(key.startswith('e0300-n500-'))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / key
            build_country._save_part(path, {'id': 'e0300-n500'}, [('a.bin', 1, 2, b'xy'), ('m.json', {'k': 1})])
            self.assertEqual(build_country._load_part(path)['members'][1], ('m.json', {'k': 1}))
            path.write_bytes(b'truncated')
            self.assertIsNone(build_country._load_part(path))          # a torn part is exported again
            self.assertIsNone(build_country._load_part(Path(tmp) / 'missing.part'))


class BlockPartsTests(unittest.TestCase):
    def test_city_blocks_split_by_rows_and_merge_whole(self):
        cells = [(i, j) for j in range(8) for i in range(8)]
        tasks = [((0, 0), cells), ((1, 0), [(i + 8, j) for i, j in cells])]
        self.assertIsNone(country._block_parts(tasks * 4, 2))        # enough blocks: none split
        parts = country._block_parts(tasks, 6)
        self.assertEqual(len(parts), 16)                             # 3 a worker -> 8 rows a block
        self.assertEqual(sorted(c for key, part in parts if key == (0, 0) for c in part), sorted(cells))

        class Done:
            def __init__(self, key, result):
                self.block, self.value = key, result
        futures = [Done(key, ({binary.slot(*c): b'%d' % c[0] for c in part}, {binary.slot(*c): 1 for c in part}))
                   for key, part in parts]
        # the payloads are stand-ins, not cells: packed as they are (v2), not transcoded to EGB3
        with patch.object(country, 'FIXED_CELLS', False):
            merged = dict(country._merged(futures, lambda f: [(f.block, f.value)]))
            whole = country._pack({binary.slot(*c): b'%d' % c[0] for c in cells}, {binary.slot(*c): 1 for c in cells})
        self.assertEqual(merged[(0, 0)], whole)
        self.assertEqual(len(merged[(1, 0)][1]), 64)


class SharedSchedulerTests(unittest.TestCase):
    def test_the_export_keeps_its_share_while_the_index_runs_then_takes_the_cores(self):
        from concurrent.futures import ThreadPoolExecutor
        lock, now, most = threading.Lock(), [0], {'during': 0, 'after': 0}
        index_done = threading.Event()
        gate = threading.Event()

        def index_task():
            gate.wait(5)
            return 'index'

        def export_task():
            with lock:
                now[0] += 1
                key = 'after' if index_done.is_set() else 'during'
                most[key] = max(most[key], now[0])
            threading.Event().wait(.05)
            with lock:
                now[0] -= 1
            return 'block'

        export_pool, index_pool = ThreadPoolExecutor(4), ThreadPoolExecutor(1)
        shared = country._Shared(export_pool, 5, index_pool, 1, export_slots=1, export_most=4)
        with patch('sysmem.jobs', return_value=8):
            first = shared.submit(index_task, kind='index')
            second = shared.submit(index_task, kind='index')
            blocks = [shared.submit(export_task) for _ in range(6)]
            threading.Event().wait(.2)
            index_done.set()
            gate.set()
            self.assertEqual((first.result(5), second.result(5)), ('index', 'index'))
            blocks += [shared.submit(export_task) for _ in range(16)]
            self.assertEqual({f.result(5) for f in blocks}, {'block'})
        shared.shutdown()
        self.assertEqual(most['during'], 1)
        self.assertIsNone(shared.pools['index'], 'the index pool goes with its last task')
        self.assertEqual(shared.caps['export'], 4)
        self.assertGreater(most['after'], 1)
