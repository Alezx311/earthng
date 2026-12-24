import hashlib
import http.client
import io
import json
from pathlib import Path
import os
import tempfile
import time
import unittest
import unittest.mock
import urllib.error

import numpy as np

import canada_lidar as lidar

try:
    import scipy  # noqa: F401
    import shapely
    from pyproj import Transformer
    from osmium_compat import osmium
except ImportError:            # scipy is an authoring-only requirement
    scipy = None
try:
    import rasterio
except ImportError:
    rasterio = None


class Ground(lidar.Mosaic):
    """A made-up country: ground 50 m, and whatever `high(x, y)` puts on it."""

    def __init__(self, high, ground=lambda x, y: 50 + 0 * x):
        super().__init__('.', fetch=False)
        self.high, self.ground = high, ground

    def sheet(self, layer, e, n):
        return True

    def window(self, layer, w, s, e, n):
        x, y = np.meshgrid(np.arange(w, e) + .5, n - .5 - np.arange(n - s))
        z = self.ground(x, y)
        return (z + self.high(x, y) if layer == 'dsm' else z).astype(np.float32)


def house(x, y, long=14, wide=9, eave=4, rise=2.0, shape='gabled'):
    """Height of a house round (0, 0), its long side along x."""
    fall = np.abs(y) / (wide / 2)
    if shape == 'hipped':
        fall = np.maximum(fall, (np.abs(x) - (long - wide) / 2) / (wide / 2))
    roof = eave + (0 if shape == 'flat' else rise * (1 - np.clip(fall, 0, 1)))
    return np.where((np.abs(x) <= long / 2) & (np.abs(y) <= wide / 2), roof, 0)


def crown(x, y, cx, cy, height, width):
    d = np.hypot(x - cx, y - cy) / (width / 2)
    return np.where(d < 1, height * np.sqrt(np.clip(1 - .6 * d ** 2, 0, 1)), 0)


@unittest.skipIf(scipy is None, 'scipy not installed')
class RoofTests(unittest.TestCase):
    plan = property(lambda self: shapely.box(-7, -4.5, 7, 4.5))

    def test_a_gable_a_hip_and_a_flat_roof_are_told_apart(self):
        for shape in ('gabled', 'hipped', 'flat'):
            found = lidar.measure(self.plan, Ground(lambda x, y, s=shape: house(x, y, shape=s)))
            self.assertEqual(found['shape'], shape)
            self.assertAlmostEqual(found['eave'], 4, delta=.35, msg=shape)
            self.assertAlmostEqual(found['top'], 4 if shape == 'flat' else 6, delta=.35, msg=shape)

    def test_a_tree_over_half_the_roof_does_not_lift_it(self):
        found = lidar.measure(self.plan, Ground(lambda x, y: np.maximum(house(x, y), crown(x, y, 5, 6, 13, 9))))
        self.assertAlmostEqual(found['top'], 6, delta=.5)
        self.assertLess(found['eave'], 5)

    def test_an_outline_a_metre_off_still_measures_the_house(self):
        found = lidar.measure(shapely.box(-6, -3.5, 8, 5.5), Ground(house))
        self.assertEqual(found['shape'], 'gabled')
        self.assertAlmostEqual(found['top'], 6, delta=.4)

    def test_a_slope_under_the_house_is_not_part_of_its_height(self):
        found = lidar.measure(self.plan, Ground(lambda x, y: house(x, y, shape='flat') - .05 * x, lambda x, y: 50 + .05 * x))
        self.assertAlmostEqual(found['top'], 4, delta=.3)

    def test_a_shallow_roof_under_a_shifted_outline_is_not_called_flat(self):
        # Main Avenue, Halifax: 80 m2 houses, 1.4 m of roof, the outline 2 m off
        found = lidar.measure(shapely.box(-3, -2.5, 7, 5.5), Ground(lambda x, y: house(x, y, 10, 8, 4.6, 1.4, 'hipped')))
        self.assertNotEqual(found['shape'], 'flat')
        tags = lidar.height_tags({'building': 'yes'}, found)
        self.assertGreater(float(tags['roof:height']), .5)

    def test_a_narrow_house_is_not_called_flat(self):
        # Truro: two storeys on some 40 m2 under a gable, of which the scan leaves a dozen pixels along the ridge
        found = lidar.measure(shapely.box(-3.6, -2.8, 3.6, 2.8), Ground(lambda x, y: house(x, y, 7.2, 5.6, 4.6, 1.8)))
        self.assertIsNone(found['shape'])
        tags = lidar.height_tags({'building': 'yes'}, found)
        self.assertNotIn('roof:shape', tags)
        self.assertAlmostEqual(float(tags['height']) + float(tags['roof:height']), 6.4, delta=.5)      # the ridge
        self.assertGreater(float(tags['roof:height']), 1.2)

    def test_an_empty_plot_says_nothing(self):
        self.assertIsNone(lidar.measure(self.plan, Ground(lambda x, y: 0 * x)))

    def test_the_tags_follow_the_generator_and_leave_osm_alone(self):
        found = {'top': 6.0, 'eave': 4.0, 'shape': 'gabled'}
        # the generator stands the roof on `height` (test_layers)
        self.assertEqual(lidar.height_tags({'building': 'yes'}, found),
                         {'height': '4.0', 'roof:shape': 'gabled', 'roof:height': '2.0'})
        self.assertEqual(lidar.height_tags({'building': 'yes'}, {'top': 9.0, 'eave': 9.0, 'shape': 'flat'}),
                         {'height': '9.0', 'roof:shape': 'flat'})
        for key in ('height', 'building:levels', 'min_height'):
            self.assertEqual(lidar.height_tags({'building': 'yes', key: '3'}, found), {})
        self.assertNotIn('roof:shape', lidar.height_tags({'building': 'yes', 'roof:shape': 'hipped'}, found))
        self.assertEqual(lidar.height_tags({'building': 'roof'}, found), {})
        self.assertEqual(lidar.height_tags({'building': 'yes'}, None), {})


@unittest.skipIf(scipy is None, 'scipy not installed')
class GroundTests(unittest.TestCase):
    def test_the_ground_is_the_scans_and_fades_out_at_its_edge(self):
        class Half(Ground):
            def window(self, layer, w, s, e, n):
                z = super().window(layer, w, s, e, n)
                z[:, np.arange(w, e) >= 1000] = np.nan
                return z
        land = Half(lambda x, y: 0 * x, lambda x, y: 50 + .02 * x - .03 * y)
        X, Y = np.meshgrid(np.arange(0, 2000, 13.), np.arange(500, -500, -13.))
        for size in (2, 7, 13):
            z = lidar._burn(np.full(X.shape, 20.), X, Y, land, size)
            inside = X < 1000 - lidar.FEATHER - 15
            np.testing.assert_allclose(z[inside], (50 + .02 * X - .03 * Y)[inside], atol=.05)
            np.testing.assert_allclose(z[X > 1040], 20)
            self.assertLess(np.abs(np.diff(z, axis=1)).max(), 6)            # no cliff between the two


@unittest.skipIf(scipy is None, 'scipy not installed')
class TreeTests(unittest.TestCase):
    def grid(self, high, blocked=None):
        x, y = np.meshgrid(np.arange(-40, 40) + .5, 39.5 - np.arange(80))
        z = high(x, y)
        return z, np.zeros(z.shape, bool) if blocked is None else blocked(x, y)

    def test_two_trees_and_their_sizes(self):
        z, blocked = self.grid(lambda x, y: np.maximum(crown(x, y, -15, 0, 12, 9), crown(x, y, 15, 5, 7, 6)))
        rows, cols, tops, widths, _ = lidar.crowns(z, blocked)
        found = sorted(zip(cols - 39.5, 39.5 - rows, tops, widths))
        self.assertEqual(len(found), 2)
        for (x, y, h, w), (ax, ay, ah, aw) in zip(found, ((-15, 0, 12, 9), (15, 5, 7, 6)), strict=True):
            self.assertLess(np.hypot(x - ax, y - ay), 1.5)
            self.assertAlmostEqual(h, ah, delta=.5)
            self.assertAlmostEqual(w, aw, delta=1.6)

    def test_poles_wires_and_lorries_are_no_trees(self):
        z, blocked = self.grid(lambda x, y: np.maximum.reduce([
            np.where(np.hypot(x + 20, y) < 1.8, 11, 0),                       # a pole with its lamp
            np.where(np.abs(y - 20) < 1, 9, 0),                               # a wire
            np.where((np.abs(x - 10) < 6) & (np.abs(y) < 1.6), 3.9, 0)]))     # a lorry
        self.assertEqual(len(lidar.crowns(z, blocked)[0]), 0)

    def test_a_wall_beside_its_outline_is_no_tree(self):
        z, blocked = self.grid(lambda x, y: np.where((np.abs(x) < 12) & (np.abs(y) < 8), 9, 0),
                               lambda x, y: (np.abs(x + 3) < 12) & (np.abs(y) < 10))
        self.assertEqual(len(lidar.crowns(z, blocked)[0]), 0)

    def test_a_wood_is_an_area_and_a_row_is_not(self):
        z, blocked = self.grid(lambda x, y: np.where((x < 20) & (x > -38) & (np.abs(y) < 28), 12, 0))
        wood = lidar.woods(z, blocked)
        self.assertGreater(wood.sum(), 2800)
        ring, = lidar.outlines(wood, -40, 40)
        self.assertAlmostEqual(ring.area, 58 * 56, delta=200)
        z, blocked = self.grid(lambda x, y: np.where(np.abs(y) < 4, 12, 0))
        self.assertEqual(lidar.woods(z, blocked).sum(), 0)


    def test_a_woods_edge_has_its_measured_trees_and_its_inside_none(self):
        spots = [(x, y) for x in range(-60, 61, 8) for y in range(-60, 61, 8)]
        land = Ground(lambda x, y: np.maximum.reduce([crown(x, y, a, b, 12, 11) for a, b in spots]))
        box = (-140, -140, 140, 140)
        _groves, stand = lidar._canopy(land, box, [], [shapely.box(-66, -66, 66, 66)], [])
        depth = [66 - max(abs(x), abs(y)) for x, y, *_ in stand]
        self.assertGreater(len(stand), 80)
        self.assertLessEqual(max(depth), lidar.SKIRT + 1.5)


@unittest.skipIf(scipy is None, 'scipy not installed')
class FileTests(unittest.TestCase):
    def test_a_roads_corridor_asks_for_its_own_strip_only(self):
        box = (-63.70, 44.70, -63.28, 45.40)                        # Halifax to Truro
        strip = [(-63.70, 44.70), (-63.68, 44.70), (-63.28, 45.40), (-63.30, 45.40)]
        near = set(lidar.under(box, [strip]))
        self.assertLess(len(near), 700)
        self.assertGreater(len(lidar.under(box)), 2500)
        self.assertLessEqual(near, set(lidar.under(box, margin=lidar.REACH)))
        here = Transformer.from_crs(4326, 3979, always_xy=True).transform(-63.49, 45.05)
        self.assertIn((int(here[0] // 1000), int(here[1] // 1000)), near)
        self.assertEqual(lidar.Mosaic('nowhere', box, rings=[strip]).wanted, near)

    def test_a_corridor_has_the_scan_under_every_whole_cell_it_touches(self):
        # the pack holds whole 1 km cells: any corner of one that the strip only just enters
        strip = [(-63.70, 44.70), (-63.69, 44.70), (-63.29, 45.40), (-63.30, 45.40)]
        near = set(lidar.under((-63.70, 44.70, -63.29, 45.40), [strip]))
        to = Transformer.from_crs(4326, 3979, always_xy=True)
        t = np.linspace(0, 1, 40)
        for a, b in zip(strip, strip[1:] + strip[:1]):
            x, y = to.transform(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            for turn in np.linspace(0, 2 * np.pi, 16, endpoint=False):
                far = 1000 * 2 ** .5 + lidar.FEATHER
                e, n = (x + far * np.cos(turn)) // 1000, (y + far * np.sin(turn)) // 1000
                self.assertLessEqual(set(zip(e.astype(int).tolist(), n.astype(int).tolist())), near)

    def test_only_sheets_that_touch_the_slanting_box_are_asked_for(self):
        to = Transformer.from_crs(4326, 3979, always_xy=True)
        box = (-63.345, 45.330, -63.235, 45.395)                    # Truro, 62 km2
        chosen = set(lidar.under(box))
        self.assertLess(len(chosen), 110)
        lon, lat = np.meshgrid(np.linspace(box[0], box[2], 60), np.linspace(box[1], box[3], 60))
        x, y = to.transform(lon, lat)
        self.assertLessEqual({(int(a // 1000), int(b // 1000)) for a, b in zip(x.ravel(), y.ravel())}, chosen)

    def test_the_credit_follows_the_data_not_the_builds_flag(self):
        import fast_dem
        with tempfile.TemporaryDirectory() as folder:
            index = {'package_box': [-63.66, 44.65, -63.64, 44.66]}
            self.assertIsNone(lidar.credit(index, folder))
            self.assertEqual(lidar.credit({**index, 'lidar': {'version': 1}}, folder), lidar.CREDIT)
            (Path(folder) / 'canada').mkdir()
            record = Path(folder) / 'canada' / 'burnt.json'
            tiles = [Path(folder) / 'terrain/12/1323/1478.png']
            with unittest.mock.patch.object(fast_dem, 'audit', lambda index, cache: tiles):
                record.write_text('["9/9"]')
                self.assertIsNone(lidar.credit(index, folder))
                record.write_text('["1323/1478"]')
                self.assertEqual(lidar.credit(index, folder), lidar.CREDIT)

    def test_a_sheet_is_kept_and_no_data_is_remembered(self):
        z = np.full((lidar.SHEET, lidar.SHEET), 87.5, np.float32)
        z[0, 0] = -32767
        asked = []

        def answer(data):
            data = data.copy()
            return lambda layer, box, cache: asked.append((layer, box)) or data
        with tempfile.TemporaryDirectory() as folder:
            path = lidar.fetch_sheet('dtm', 1, 2, folder, answer(z))
            self.assertEqual((path.name, asked), ('1_2.tif', [('dtm', (1000, 2000, 2000, 3000))]))
            window = lidar.Mosaic(folder, fetch=False).window('dtm', 990, 2990, 1010, 3005)
            self.assertEqual(window.shape, (15, 20))
            self.assertTrue(np.isnan(window[:, :10]).all())               # the sheet to the west is not there
            self.assertEqual(window[8, 15], 87.5)
            self.assertTrue(np.isnan(lidar.Mosaic(folder, fetch=False).window('dtm', 1000, 2999, 1001, 3000)[0, 0]))
            z[:] = -32767
            self.assertIsNone(lidar.fetch_sheet('dtm', 5, 5, folder, answer(z)))
            self.assertTrue((Path(folder) / 'canada/dtm/5_5.none').exists())
            # an area once empty is asked for again after a while: the mosaic grows
            old = time.time() - (lidar.EMPTY_DAYS + 1) * 86400
            os.utime(Path(folder) / 'canada/dtm/5_5.none', (old, old))
            z[:] = 12
            self.assertEqual(lidar.fetch_sheet('dtm', 5, 5, folder, answer(z)).name, '5_5.tif')
            self.assertFalse((Path(folder) / 'canada/dtm/5_5.none').exists())

            # a broken line or half a picture: read again, then right
            whole, waits = answer(z), []
            def broken(layer, box, cache):
                raise ConnectionResetError('reset')
            answers = [broken, answer(z[:400]), whole]
            path = lidar.fetch_sheet('dtm', 6, 6, folder, lambda *a: answers.pop(0)(*a), waits.append)
            self.assertEqual((path.name, len(answers), waits), ('6_6.tif', 0, [2, 4]))
            # it gives up in the end, says what to do, and leaves nothing half done
            with self.assertRaisesRegex(RuntimeError, 'run the same command again'):
                lidar.fetch_sheet('dtm', 7, 7, folder, broken, waits.append)
            self.assertEqual(list((Path(folder) / 'canada/dtm').glob('7_7*')), [])
            # a file the disk spoilt goes, so the next run fetches it anew
            path.write_bytes(path.read_bytes()[:5000])
            with self.assertRaisesRegex(RuntimeError, 'damaged'):
                lidar.Mosaic(folder, fetch=False).window('dtm', 6000, 6000, 6010, 6010)
            self.assertFalse(path.exists())

    def listing(self, *files):
        """The catalogue's answer: (id, west, north, metres a side, folder) of each file."""
        return lambda request, timeout: io.BytesIO(json.dumps({'features': [
            {'id': k, 'properties': {'proj:transform': [1.0, 0.0, w, 0.0, -1.0, n, 0, 0, 1], 'proj:shape': [side, side]},
             'assets': {layer: {'href': f'{folder}/{k}-{layer}.tif'} for layer in lidar.LAYERS}}
            for k, w, n, side, folder in files]}).encode())

    def test_the_list_of_files_is_kept_and_an_old_one_serves_while_the_catalogue_is_down(self):
        def down(request, timeout):
            raise urllib.error.HTTPError('u', 503, 'busy', {}, None)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(OSError, 'did not come'):
                lidar.files(folder, down)
            with self.assertRaisesRegex(OSError, 'no file'):
                lidar.files(folder, self.listing())
            with self.assertRaisesRegex(OSError, 'whole metres'):
                lidar.files(folder, self.listing(('a', 1000.5, 3000.0, 1000, 'x')))
            found = lidar.files(folder, self.listing(('a', 1000.0, 3000.0, 1000, 'x')))
            self.assertEqual(found, [[1000, 2000, 2000, 3000, {'dtm': 'x/a-dtm.tif', 'dsm': 'x/a-dsm.tif'}]])
            self.assertEqual(lidar.files(folder, down), found)
            old = time.time() - (lidar.EMPTY_DAYS + 1) * 86400
            os.utime(Path(folder) / 'canada/files.json', (old, old))
            self.assertEqual(lidar.files(folder, down), found)
            def short(request, timeout):
                raise http.client.IncompleteRead(b'{')
            self.assertEqual(lidar.files(folder, short), found)
            self.assertEqual(len(lidar.files(folder, self.listing(('a', 0.0, 9.0, 9, 'x'), ('b', 9.0, 9.0, 9, 'x')))), 2)

    @unittest.skipUnless(rasterio, 'rasterio is an authoring-only requirement')
    def test_a_sheet_over_two_files_is_read_from_both(self):
        from rasterio.transform import from_origin
        with tempfile.TemporaryDirectory() as folder:
            for name, west, height in (('a', 0, 10), ('b', 1500, 20)):
                z = np.full((1500, 1500), height, np.float32)
                z[0] = height + 1                                             # the north row
                z[:, 0] = -32767                                              # and no data in the west one
                with rasterio.open(f'{folder}/{name}-dtm.tif', 'w', driver='GTiff', width=1500, height=1500, count=1,
                                   dtype='float32', nodata=-32767, transform=from_origin(west, 1500, 1, 1)) as out:
                    out.write(z, 1)
            lidar.files(folder, self.listing(('a', 0.0, 1500.0, 1500, folder), ('b', 1500.0, 1500.0, 1500, folder)))
            z = lidar.read_window('dtm', (1000, 1000, 2000, 2000), folder)
            self.assertEqual(z.shape, (1000, 1000))
            self.assertTrue((z[:500] == -32767).all(), 'north of both files')
            self.assertEqual([z[500, 0], z[501, 0], z[999, 499], z[999, 500], z[999, 501], z[500, 999]], [11, 10, 10, -32767, 20, 21])
            self.assertTrue((lidar.read_window('dtm', (90000, 0, 91000, 1000), folder) == -32767).all())

    def test_a_place_without_a_scan_says_so_and_builds_again_once_there_is_one(self):
        said = []
        with tempfile.TemporaryDirectory() as folder:
            box = (-63.66, 44.65, -63.655, 44.653)
            empty = lambda layer, e, n, cache, read=None: (Path(cache) / 'canada' / layer).mkdir(parents=True, exist_ok=True) or (
                Path(cache) / 'canada' / layer / f'{e}_{n}.none').write_bytes(b'') and None
            mosaic = lidar.Mosaic(folder, box)
            with unittest.mock.patch.object(lidar, 'fetch_sheet', empty):
                mosaic.fill(emit=said.append)
            self.assertEqual(mosaic.empty(), sorted(mosaic.wanted))
            self.assertIn(f'no scan for {len(mosaic.wanted)} of {len(mosaic.wanted)}', said[-1])
            with unittest.mock.patch.object(lidar.shutil, 'disk_usage', lambda p: unittest.mock.Mock(free=2 ** 20)):
                with self.assertRaisesRegex(RuntimeError, 'free on the disk'):
                    lidar.Mosaic(folder, (-63.5, 44.8, -63.49, 44.81)).fill(emit=said.append)

    def test_a_missing_library_is_named_before_the_download(self):
        with unittest.mock.patch('importlib.util.find_spec', lambda name: None):
            with self.assertRaisesRegex(RuntimeError, 'pip install scipy rasterio'):
                lidar.require()

    def test_tiles_get_heights_and_trees_and_the_source_stays(self):
        from osmium.osm import mutable
        to = Transformer.from_crs(4326, 3979, always_xy=True)
        back = Transformer.from_crs(3979, 4326, always_xy=True)
        cx, cy = (round(v) for v in to.transform(-63.65, 44.655))
        with tempfile.TemporaryDirectory() as folder:
            tiles = Path(folder) / 'tiles'
            tiles.mkdir()
            writer = osmium.SimpleWriter(str(tiles / 'a.osm.pbf'))
            corners = [(-7, -4.5), (7, -4.5), (7, 4.5), (-7, 4.5)]
            for k, (x, y) in enumerate(corners):
                writer.add_node(mutable.Node(id=k + 1, location=back.transform(cx + x, cy + y), version=1))
            # a bridge's deck with a lorry's worth of width, and a crown whose middle is over a street
            # and a main street between two sidewalks, 5.6 m wide by its class and 12 by them
            lines = {10: ((-30, -40), (30, -40)), 11: ((-30, 30), (30, 30)),
                     12: ((-65, 60), (65, 60)), 13: ((-65, 67.2), (65, 67.2)), 14: ((-65, 52.8), (65, 52.8))}
            for way, ends in lines.items():
                for k, (x, y) in enumerate(ends):
                    writer.add_node(mutable.Node(id=way * 10 + k, location=back.transform(cx + x, cy + y), version=1))
            writer.add_way(mutable.Way(id=9, nodes=[1, 2, 3, 4, 1], tags={'building': 'yes', 'name': 'Home'}, version=1))
            writer.add_way(mutable.Way(id=10, nodes=[100, 101], tags={'highway': 'motorway', 'bridge': 'yes', 'lanes': '2'}, version=1))
            writer.add_way(mutable.Way(id=11, nodes=[110, 111], tags={'highway': 'residential'}, version=1))
            writer.add_way(mutable.Way(id=12, nodes=[120, 121], tags={'highway': 'tertiary', 'lanes': '2'}, version=1))
            for way in (13, 14):
                writer.add_way(mutable.Way(id=way, nodes=[way * 10, way * 10 + 1], tags={'highway': 'footway', 'footway': 'sidewalk'}, version=1))
            writer.close()
            lon, lat = back.transform(cx, cy)
            box = [lon - .001, lat - .0007, lon + .001, lat + .0007]
            data = (tiles / 'a.osm.pbf').read_bytes()
            (tiles / 'index.json').write_text(json.dumps({'package_box': box, 'tiles': {'a': {
                'file': 'a.osm.pbf', 'coverage': box, 'sha256': hashlib.sha256(data).hexdigest()}}}))
            land = Ground(lambda x, y: np.maximum.reduce([
                house(x - cx, y - cy), crown(x, y, cx + 25, cy + 10, 11, 8), crown(x, y, cx - 15, cy + 31, 10, 8),
                crown(x, y, cx + 5, cy + 65, 10, 8),
                np.where((np.abs(x - cx) < 30) & (np.abs(y - cy + 40) < 5), 7 + .5 * np.sin(x) * np.cos(y), 0)]))
            out = lidar.enrich(tiles, folder, land, emit=lambda s: None)
            self.assertEqual((tiles / 'a.osm.pbf').read_bytes(), data)
            index = json.loads((out / 'index.json').read_text())
            self.assertEqual((index['lidar']['measured'], index['lidar']['trees']), (1, 1))
            self.assertIn('Natural Resources Canada', index['lidar']['attribution'])
            self.assertEqual(index['tiles']['a']['sha256'], hashlib.sha256((out / 'a.osm.pbf').read_bytes()).hexdigest())
            ways, trees = [], []
            for o in osmium.FileProcessor(str(out / 'a.osm.pbf')):
                if o.is_way():
                    ways.append(dict(o.tags))
                elif o.is_node() and o.tags.get('natural') == 'tree':
                    trees.append((dict(o.tags), to.transform(o.location.lon, o.location.lat)))
            self.assertEqual((ways[0]['name'], ways[0]['roof:shape']), ('Home', 'gabled'))
            tags, (x, y) = trees[0]
            self.assertAlmostEqual(float(tags['height']), 11, delta=.6)
            self.assertLess(np.hypot(x - cx - 25, y - cy - 10), 1.6)
            self.assertEqual(lidar.enrich(tiles, folder, land, emit=lambda s: None), out)     # built once


if __name__ == '__main__':
    unittest.main()
