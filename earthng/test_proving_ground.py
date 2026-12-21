"""The proving ground's plan (proving_ground.py, proving_zones.py): the island at Point Nemo.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_proving_ground.py"

The pack itself is built by proving_ground.py; these check the plan it is built from.
"""
from collections import defaultdict
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

import proving_ground as ground
import proving_massif as massif
import proving_universes as universes
import proving_zones as zones
from fast_sources import DRIVABLE, Frame


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = ground.make_plan()

    def test_frame_is_the_middle_of_the_package(self):
        w, s, e, n = ground.box()
        self.assertAlmostEqual((w + e) / 2, ground.CENTRE[1], places=6)
        self.assertAlmostEqual((s + n) / 2, ground.CENTRE[0], places=6)
        frame = ground.frame()
        x, y = frame.local(ground.CENTRE[1], ground.CENTRE[0])
        self.assertLess(abs(float(x)) + abs(float(y)), 1.)
        # Point Nemo itself is on the island
        x, y = frame.local(ground.POINT_NEMO[1], ground.POINT_NEMO[0])
        self.assertGreater(float(ground.inland(np.float64(x), np.float64(y))), 500.)

    def test_every_tile_has_a_subject_a_start_and_cameras(self):
        tiles = self.plan.tiles
        # (an open block, the massif, lists only its named places)
        count = sum((b['tiles'][1] - b['tiles'][0]) * (b['tiles'][3] - b['tiles'][2]) for b in ground.BLOCKS if not b.get('open'))
        listed = [t for t in tiles.values() if not ground.BLOCK[t['block']].get('open')]
        self.assertEqual(len(listed), count)
        self.assertGreaterEqual(len(tiles) - count, 6)
        self.assertEqual(len([t for t in tiles.values() if t['block'] == 'main']), len(ground.COLS) * len(ground.ROWS))
        for name in ('A1', 'N10', 'MT-A1', 'MT-P6', 'DS-A1', 'SN-E12', 'MD-A1', 'BR-A1', 'BR-E6'):
            self.assertIn(name, tiles)
        frame = ground.frame()
        for name, tile in tiles.items():
            self.assertNotEqual(tile['zone'], 'free', name)
            self.assertEqual(ground.code(tile['i'], tile['j']), name)
            self.assertEqual(ground.block_of(tile['i'], tile['j'])['id'], tile['block'])
            self.assertTrue(tile['title'], name)
            self.assertGreaterEqual(len(tile['views']), 3, name)
            # the start and the street camera stand in the tile they belong to
            for x, y in (tile['at'][:2], tile['views'][0]['eye'][:2]):
                self.assertEqual((int(x // ground.TILE), int(y // ground.TILE)), (tile['i'], tile['j']), name)
            lon, lat = self.plan.lonlat(*tile['at'][:2])
            self.assertEqual(frame.tile_of(lon, lat), (tile['i'], tile['j']), name)

    def test_tables_fill_their_rows(self):
        columns = len(ground.COLS) - 1          # column H is the junctions
        for table in (zones.CLASSES, zones.PATHS, zones.SURFACES, zones.LANES, zones.TOWN, zones.WORKS,
                      zones.STREET, zones.PLANTS, zones.WATER, zones.RELIEF):
            self.assertEqual(len(table), columns)
        self.assertEqual(len(zones.COVERS), columns * 4)
        self.assertEqual(len(zones.ROWS_PLAN), len(ground.ROWS))

    def test_roads_are_one_net(self):
        """Every tile's avenue is joined to the ring road by ways that share nodes."""
        parent = {}

        def find(a):
            while parent.setdefault(a, a) != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        # (the world tour's roads are a net of their own on their own island: test_proving_tour)
        tour = ground.tour_outline()[3]
        roads = [(ids, tag) for ids, tag in self.plan.ways if tag.get('highway') in DRIVABLE and tag.get('area') != 'yes'
                 and min(self.plan.points[n][1] for n in ids) > tour]
        for ids, _ in roads:
            for n in ids[1:]:
                parent[find(n)] = find(ids[0])
        ring = next(ids for ids, tag in roads if tag.get('name', '').startswith('Кільцева'))
        root = find(ring[0])
        apart = defaultdict(int)
        for ids, tag in roads:
            if find(ids[0]) != root:
                apart[tag.get('name', '?')] += 1
        # the off-road tile's avenue is a track on purpose (not a road of the net), the rest is one net
        self.assertEqual(dict(apart), {})
        named = {tag['name'].split(' ', 1)[0] for _, tag in roads if tag.get('name', '')[:1].isalpha()}
        # every tile with a subject has its avenue in the net (N1 and its copies: the off-road track)
        missing = [name for name, tile in self.plan.tiles.items()
                   if tile['zone'] not in ('wild', 'tour', 'massif') and name not in named and tile['title'] != 'Бездоріжжя']
        self.assertEqual(missing, [])

    def test_no_road_lies_on_another(self):
        seen = {}
        for ids, tag in self.plan.ways:
            if tag.get('highway') in DRIVABLE and tag.get('area') != 'yes':
                for a, b in zip(ids, ids[1:]):
                    key = (min(a, b), max(a, b), tag.get('layer', '0'))
                    self.assertNotIn(key, seen, f"{tag.get('name')} over {seen.get(key)}")
                    seen[key] = tag.get('name')

    def test_coastline_keeps_the_land_on_its_left(self):
        ids = next(ids for ids, tag in self.plan.ways if tag.get('natural') == 'coastline')
        self.assertEqual(ids[0], ids[-1])
        pts = [self.plan.points[n][:2] for n in ids]
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:])) / 2
        self.assertGreater(area, 0)             # counter-clockwise
        self.assertGreater(area, (ground.LAND[2] - ground.LAND[0]) * (ground.LAND[3] - ground.LAND[1]))

    def test_heights(self):
        h = lambda x, y: float(self.plan.height(np.float64(x), np.float64(y)))
        self.assertAlmostEqual(h(-3250, 1250), ground.BASE, places=2)        # a plain tile of the surfaces row
        self.assertLess(h(9000, 0), -20)                                     # open sea
        self.assertLess(h(0, 14500), -20)                                    # and beyond the massif
        self.assertLess(h(0, -9600), -5)                                     # the strait to the tour's island
        edge = ground.LAND[2] + ground.SHORE
        self.assertLess(h(edge + 30, -2000), 0)
        self.assertGreater(h(edge - 30, -2000), 0)
        # row 1: the ridge of the 10 % tile is 18 m over the land, its foot is level
        grade = self.plan.tiles['B1']
        x0, y0 = grade['i'] * ground.TILE, grade['j'] * ground.TILE
        self.assertAlmostEqual(h(x0 + 250, y0 + 250), ground.BASE + 18, places=1)
        self.assertAlmostEqual(h(x0 + 30, y0 + 250), ground.BASE, places=1)
        self.assertAlmostEqual((h(x0 + 200, y0 + 250) - h(x0 + 100, y0 + 250)) / 100, .10, places=3)
        # row 2: the river runs in a bed under its banks
        river = self.plan.tiles['A2']
        x0, y0 = river['i'] * ground.TILE, river['j'] * ground.TILE
        self.assertLess(h(x0 + 250, y0 + 250), h(x0 + 60, y0 + 250) - 3)
        # no relief of a tile leaks far into the next row
        self.assertAlmostEqual(h(x0 + 60, y0 + 250), ground.BASE, places=1)

    def test_catalogue_is_what_the_game_reads(self):
        catalogue = self.plan.catalogue()
        text = json.dumps(catalogue, ensure_ascii=False)
        self.assertLess(len(text.encode('utf8')), 700_000)
        self.assertEqual([b['id'] for b in catalogue['blocks']], ['main', 'mountains', 'desert', 'snow', 'mud', 'jungle', 'spans', 'thanks',
                                                                       'massif', 'massif-west', 'expo', 'tour'])
        self.assertEqual((catalogue['blocks'][0]['cols'], catalogue['blocks'][0]['rows']),
                         ([ground.COLS[0], ground.COLS[-1]], [ground.ROWS[0], ground.ROWS[-1]]))
        self.assertEqual(catalogue['zones'][0]['id'], 'studio')
        self.assertEqual([z['id'] for z in catalogue['zones'] if not z['id'].startswith(('massif-', 'expo-'))][-8:], ['mountains', 'desert', 'snow', 'mud', 'jungle', 'spans', 'thanks', 'tour'])
        tile = next(t for t in catalogue['tiles'] if t['code'] == 'D7')
        self.assertEqual((tile['i'], tile['j'], tile['zone'], tile['block']), (-4, 1, 'town', 'main'))
        self.assertNotIn('universe', tile)
        lat, lon = tile['at']
        self.assertLess(abs(lat - ground.CENTRE[0]), .1)
        self.assertLess(abs(lon - ground.CENTRE[1]), .1)
        self.assertEqual([v['id'] for v in tile['views']], ['street', 'over', 'top'])
        self.assertEqual(len(tile['views'][0]['eye']), 3)

    def test_every_tile_has_a_theme_the_page_can_explain(self):
        """The card of the tile under the car says what its theme is there to show."""
        catalogue = self.plan.catalogue()
        themes = catalogue['themes']
        self.assertEqual({t['zone'] for t in catalogue['tiles']} - set(themes), set())
        for zone, theme in themes.items():
            for field in ('title', 'titleEn', 'about', 'aboutEn'):
                self.assertTrue(theme[field].strip(), (zone, field))
            self.assertLess(len(theme['about']), 200, zone)      # a sentence on a card, not a page

    def test_every_name_a_player_reads_has_its_english(self):
        """The map's points, the cards and the tile titles in English (proving_names.py)."""
        import re
        import proving_names
        cyrillic = re.compile('[Ѐ-ӿ]')
        for tags in [p[2] for p in self.plan.points] + [w[1] for w in self.plan.ways] + [r[1] for r in self.plan.relations]:
            self.assertEqual(proving_names.missing(tags), [])
            for key in proving_names.KEYS:
                if cyrillic.search(tags.get(key, '')):
                    self.assertFalse(cyrillic.search(tags[key + ':en']), (key, tags[key]))
        for tile in self.plan.catalogue()['tiles']:
            self.assertFalse(cyrillic.search(tile['titleEn']), tile['code'])
        self.assertFalse(cyrillic.search(ground.TITLE))
        self.assertEqual(proving_names.english('MT-C2 Ряд 3'), 'MT-C2 Row 3')
        self.assertEqual(proving_names.english('Двір concrete:plates'), 'Yard concrete:plates')
        self.assertEqual(proving_names.english('Latin only'), 'Latin only')
        self.assertIsNone(proving_names.english('Невідома назва'))

    def test_pbf_round_trip(self):
        from osmium_compat import osmium
        with tempfile.TemporaryDirectory() as folder:
            path = self.plan.write_pbf(Path(folder) / 'polygon.osm.pbf')
            counts = defaultdict(int)
            names = set()
            for obj in osmium.FileProcessor(str(path)):
                counts[obj.type_str()] += 1
                if obj.is_way() and 'highway' in obj.tags and 'name' in obj.tags:
                    names.add(obj.tags['name'])
            box = osmium.io.Reader(str(path), osmium.osm.osm_entity_bits.NOTHING).header().box()
        self.assertEqual(counts['n'], len(self.plan.points))
        self.assertEqual(counts['w'], len(self.plan.ways))
        self.assertEqual(counts['r'], len(self.plan.relations))
        self.assertIn('F9 surface=cobblestone', names)
        self.assertAlmostEqual(box.bottom_left.lon, ground.box()[0], places=5)


class UniverseTests(unittest.TestCase):
    """Four universes round the main grid, each with the sample and land of its own."""

    @classmethod
    def setUpClass(cls):
        cls.plan = ground.make_plan()
        cls.catalogue = cls.plan.catalogue()

    def tiles(self, block):
        return [t for t in self.plan.tiles.values() if t['block'] == block]

    def test_every_tile_of_a_universe_names_it(self):
        for block in ('mountains', 'desert', 'snow', 'mud', 'jungle', 'massif'):
            entries = [t for t in self.catalogue['tiles'] if t['block'] == block]
            self.assertTrue(entries)
            self.assertEqual({t.get('universe') for t in entries}, {'mountains' if block == 'massif' else block})
        self.assertEqual({t.get('universe') for t in self.catalogue['tiles'] if t['block'] == 'main'}, {None})
        # the names the game knows them by
        source = (Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r/universe.lua').read_text(encoding='utf8')
        for block in ground.BLOCKS:
            if block['universe']:
                self.assertIn(f"\n  {block['universe']} = {{label", source)

    def test_the_same_sample_in_each(self):
        self.assertEqual(len(universes.SAMPLE), 32)
        self.assertEqual(len(set(universes.SAMPLE)), 32)
        first = [zones.TILES[theme] for theme, _ in universes.SAMPLE]
        self.assertTrue(all(first))
        titles = {}
        for block in ('mountains', 'desert', 'snow', 'mud'):
            titles[block] = {t['title'] for t in self.tiles(block) if t['zone'] not in ('wild', 'junctions')}
        # the sides have room for the first 24, the north and the south for 30 and two junctions
        self.assertEqual(len(titles['snow']), 24)
        self.assertEqual(titles['snow'], titles['mud'])
        self.assertEqual(len(titles['mountains']), 30)
        self.assertEqual(titles['mountains'], titles['desert'])
        self.assertTrue(titles['snow'] <= titles['mountains'])
        for block in ('mountains', 'desert'):
            self.assertEqual(len([t for t in self.tiles(block) if t['zone'] == 'junctions']), 2)
        # and every theme of the main grid is in it
        zones_in = {t['zone'] for t in self.tiles('snow')}
        self.assertTrue({'town', 'works', 'classes', 'surfaces', 'water', 'covers', 'plants', 'street', 'relief', 'lanes'} <= zones_in)

    def test_the_jungle_is_the_places_plants_are_looked_at_in(self):
        self.assertEqual(len(set(universes.JUNGLE)), 10)
        tiles = self.tiles('jungle')
        self.assertEqual(len(tiles), 25)
        subjects = {t['zone'] for t in tiles if t['zone'] != 'wild'}
        self.assertEqual(subjects, {'works', 'plants', 'covers', 'water', 'town', 'street'})
        titles = {t['titleEn'] for t in self.catalogue['tiles'] if t['block'] == 'jungle'}
        # a village, a wood, fields, a park and a town block: the user's list of 21.11
        for title in ('Village homesteads', 'Panel, 9 floors', 'Trees and hedges', 'Jungle village', 'Plantation', 'Rainforest'):
            self.assertIn(title, titles)
        self.assertTrue(any(t.startswith('farmland') for t in titles) and any(t.startswith('park') for t in titles))
        # the corner is not another block's
        i0, i1, j0, j1 = ground.BLOCK['jungle']['tiles']
        for other in ('desert', 'mud'):
            a0, a1, b0, b1 = ground.BLOCK[other]['tiles']
            self.assertFalse(i0 < a1 and a0 < i1 and j0 < b1 and b0 < j1, other)

    def test_each_has_land_of_its_own(self):
        wild = {block: {t['title'] for t in self.tiles(block) if t['zone'] == 'wild'}
                for block in ('mountains', 'desert', 'snow', 'mud', 'jungle')}
        self.assertTrue({'Дощовий ліс', 'Село в джунглях', 'Плантація', 'Мангри', 'Брід у джунглях'} <= wild['jungle'])
        self.assertTrue({'Ферлайтен, долина'} <= wild['mountains'])
        self.assertTrue({'Оаза', 'Столова гора', 'Шосе крізь дюни', 'Нафтопромисел'} <= wild['desert'])
        self.assertTrue({'Крижане озеро', 'Тайга', 'Полярна станція', 'Північне село'} <= wild['snow'])
        self.assertTrue({'Велике болото', 'Торфовище', 'Лісосіка', 'Село Грузьке', 'Брід'} <= wild['mud'])

    def test_relief(self):
        h = lambda x, y: float(self.plan.height(np.float64(x), np.float64(y)))
        # the sample at the massif's foot is level (the massif itself: MassifTests)
        self.assertAlmostEqual(h(-2750, 3250), ground.BASE, places=1)
        # dunes of several metres, a mesa of seventy, a level oasis
        dunes = [h(x, -5000) for x in range(-3500, 0, 20)]
        self.assertGreater(max(dunes) - min(dunes), 8)
        self.assertGreater(h(2700, -5200), ground.BASE + 60)
        self.assertLess(abs(h(-1500, -4400) - h(-1460, -4380)), .3)
        # the frozen lake is level, the ski hill stands over the village
        self.assertLess(abs(h(-5800, -300) - h(-5600, -200)), .3)
        self.assertGreater(h(-5950, 2250), h(-5300, 2250) + 80)
        # the lowland lies under the rest of the island and over the sea
        self.assertTrue(2 < h(5600, -850) < ground.BASE - 3, h(5600, -850))

    def test_roads_of_the_universes_join_the_net(self):
        parent = {}

        def find(a):
            while parent.setdefault(a, a) != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        # (the world tour's roads are a net of their own on their own island: test_proving_tour)
        tour = ground.tour_outline()[3]
        roads = [(ids, tag) for ids, tag in self.plan.ways if tag.get('highway') in DRIVABLE and tag.get('area') != 'yes'
                 and min(self.plan.points[n][1] for n in ids) > tour]
        for ids, _ in roads:
            for n in ids[1:]:
                parent[find(n)] = find(ids[0])
        root = find(next(ids for ids, tag in roads if tag.get('name', '').startswith('Кільцева'))[0])
        for wanted in ('Дорога до гір', 'Пустельне шосе', 'До оази', 'До станції', 'Північна вулиця', 'Грузька вулиця', 'Збірна дорога'):
            ids = next(ids for ids, tag in roads if tag.get('name') == wanted)
            self.assertEqual(find(ids[0]), root, wanted)


class MassifTests(unittest.TestCase):
    """The real massif in the north (proving_massif.py): its heights, its coast, its map."""

    @classmethod
    def setUpClass(cls):
        cls.plan = ground.make_plan()

    def h(self, x, y):
        return float(self.plan.height(np.float64(x), np.float64(y)))

    def test_the_real_heights_stand_where_nothing_shrinks_them(self):
        # Grosses Wiesbachhorn, 3564 m; Edelweissspitze, 2572 m; the Fusch valley's floor
        x, y = massif.plan_of(47.1565, 12.7553)
        top = max(self.h(x + a, y + b) for a in range(-120, 121, 12) for b in range(-120, 121, 12))
        self.assertGreater(float(massif.share(np.float64(x), np.float64(y))), .97)
        self.assertTrue(3500 < top - ground.BASE + massif.REAL_FLOOR < 3575, top)
        x, y = massif.plan_of(47.12360, 12.83060)
        self.assertTrue(1200 < self.h(x, y) < 1500, self.h(x, y))
        self.assertLess(self.h(*massif.plan_of(47.1400, 12.7990)), 300)
        # a place and its real point are one another's inverse
        lat, lon = massif.real_of(*massif.plan_of(47.12, 12.81))
        self.assertAlmostEqual(lat, 47.12, places=9)
        self.assertAlmostEqual(lon, 12.81, places=9)

    def test_its_real_colour_lies_where_the_real_heights_do(self):
        from PIL import Image
        import fast_dds
        import s2_colour
        # the far raster of the whole ground at a coarse size: a green drawn land, a lake in its west
        raster = (-75, -75, 130, 175, 200.)
        size = 256
        drawn, rough = np.zeros((size, size, 3), np.uint8), np.full((size, size, 3), 230, np.uint8)
        drawn[:] = (100, 140, 70)
        def texel(x, y):
            return int((x / 200. + 75) / 130 * size), int((100 - y / 200.) / 175 * size)
        c, r = texel(0, 6000)
        drawn[r - 4:r + 4, c - 4:c + 4], rough[r - 4:r + 4, c - 4:c + 4] = (30, 50, 80), 20
        image = massif.far_colour(raster, s2_colour.dds_bytes(Image.fromarray(drawn)), s2_colour.dds_bytes(Image.fromarray(rough), srgb=False))
        self.assertEqual(image.size, (512, 512))
        a = np.asarray(image).astype(int)
        at = lambda x, y: a[texel(x, y)[1] * 2 + 1, texel(x, y)[0] * 2 + 1]
        self.assertLess(abs(at(0, -8000) - (100, 140, 70)).max(), 9)        # the flat blocks keep the drawn map
        self.assertLess(abs(at(0, 6000) - (30, 50, 80)).max(), 9)           # so does water
        x, y = massif.plan_of(47.1565, 12.7553)                             # the glaciers round the Wiesbachhorn
        near = np.array([at(x + dx, y + dy) for dx in range(-1200, 1201, 200) for dy in range(-1200, 1201, 200)])
        self.assertGreater(near.min(axis=1).max(), 200)
        # an 8K map is compressed in strips: the same bytes
        noise = np.random.default_rng(1).integers(0, 255, (1032, 8192, 3), dtype=np.uint8)
        self.assertEqual(fast_dds.bc1(noise), b''.join(fast_dds.bc1(noise[k:k + 8]) for k in range(0, 1032, 8)))

    def test_every_camera_of_a_tile_has_a_name_of_its_own(self):
        for t in self.plan.catalogue()['tiles']:
            code, ids = t['code'], [v['id'] for v in t.get('views', ())]
            self.assertEqual(len(ids), len(set(ids)), (code, ids))

    def test_the_flat_blocks_keep_their_level(self):
        for x, y in ((-3700, 3990), (3700, 3990), (-5000, 3000), (4100, 5900), (0, 0), (0, -8000)):
            self.assertLess(abs(float(massif.apply(np.float64(x), np.float64(y), np.float64(12.))) - 12.), 1., (x, y))

    def test_its_coast_is_where_its_heights_meet_the_sea(self):
        land = self.plan.land
        self.assertGreater(land.area, 13e6 * 9)
        xs, ys = np.meshgrid(np.arange(-7300, 7300, 90.), np.arange(4200, 13900, 90.))
        h = self.plan.height(xs, ys)
        import shapely
        inside = shapely.contains_xy(land, xs, ys)
        near = shapely.distance(land.exterior, shapely.points(xs, ys)) < 40
        self.assertLess(float(np.mean((h > 0) & ~inside & ~near)), .002)       # land outside it: islets only
        self.assertLess(float(np.mean((h <= 0) & inside & ~near)), .002)       # no basin under the sea inside it
        # and nothing the map draws stands in the sea
        for ids, tag in self.plan.ways:
            if 'building' in tag and self.plan.points[ids[0]][1] > 4100:
                self.assertTrue(shapely.contains_xy(land, *self.plan.points[ids[0]][:2]), tag)

    def test_the_high_alpine_road_climbs_from_the_grid_to_the_pass(self):
        """One road from the link at the grid to the pass over the hairpins, over a kilometre up."""
        road = [ids for ids, tag in self.plan.ways if tag.get('highway') in ('secondary', 'tertiary') and
                tag.get('name') in ('Дорога до гір', 'Großglockner Hochalpenstraße')]
        self.assertGreater(len(road), 40)
        heights = [self.h(*self.plan.points[n][:2]) for ids in road for n in ids]
        self.assertLess(min(heights), 20)
        self.assertGreater(max(heights), 1200)
        # no step on it: the relief and the map are one place
        steep = []
        for ids in road:
            for a, b in zip(ids, ids[1:]):
                (ax, ay), (bx, by) = self.plan.points[a][:2], self.plan.points[b][:2]
                d = float(np.hypot(ax - bx, ay - by))
                if d > 15:
                    steep.append(abs(self.h(ax, ay) - self.h(bx, by)) / d)
        self.assertLess(float(np.percentile(steep, 95)), .22)

    def test_the_pack_names_the_sources_of_the_massif(self):
        import build_country
        text = build_country._credits_text('x', [*build_country.CREDITS, *massif.CREDITS]).decode('utf-8')
        for words in ('OpenStreetMap contributors', 'Digitales Geländemodell (DGM) Österreich', massif.COLOUR_CREDIT):
            self.assertIn(words, text)

    def test_the_files_in_git_are_small_and_say_whose_they_are(self):
        self.assertLess(massif.HEIGHTS.stat().st_size + massif.MAP.stat().st_size, 2_500_000)
        import gzip
        with gzip.open(massif.MAP, 'rt', encoding='utf8') as f:
            self.assertIn('ODbL', json.load(f)['source'])
        for el in massif.elements():
            self.assertFalse(set(el['tags']) & set(massif.DROP_KEYS))

    def test_heights_are_written_at_zoom_13_over_it_alone(self):
        import inspect
        self.assertIn("'terrain' / '13'", inspect.getsource(ground.Plan.write_dem))
        self.assertGreater(ground.Plan.FINE_FROM, 3500)


class WeldTests(unittest.TestCase):
    def test_crossing_lines_get_a_common_node(self):
        plan = ground.Plan()
        a = plan.way([(0, 0), (100, 0)], {'highway': 'residential'})
        b = plan.way([(50, -50), (50, 50)], {'highway': 'service'})
        c = plan.way([(80, 0), (80, 40)], {'highway': 'footway'})       # ends on the first road
        over = plan.way([(20, -50), (20, 50)], {'highway': 'primary', 'bridge': 'yes', 'layer': '1'})
        rail = plan.way([(70, -50), (70, 50)], {'railway': 'rail'})
        plan.weld()
        shared = set(plan.ways[a][0]) & set(plan.ways[b][0])
        self.assertEqual(len(shared), 1)
        self.assertEqual(plan.points[shared.pop()][:2], [50., 0.])
        self.assertEqual(len(set(plan.ways[a][0]) & set(plan.ways[c][0])), 1)
        self.assertFalse(set(plan.ways[a][0]) & set(plan.ways[over][0]))    # the bridge passes over
        crossing = (set(plan.ways[a][0]) & set(plan.ways[rail][0])).pop()
        self.assertEqual(plan.points[crossing][2], {'railway': 'level_crossing'})
        # the road's nodes stay in order along it
        xs = [plan.points[n][0] for n in plan.ways[a][0]]
        self.assertEqual(xs, sorted(xs))

    def test_a_point_drawn_twice_is_one_node(self):
        plan = ground.Plan()
        a = plan.node(1.001, 2.004)
        self.assertEqual(plan.node(1.0, 2.0, {'highway': 'crossing'}), a)
        self.assertEqual(plan.points[a][2], {'highway': 'crossing'})
        self.assertNotEqual(plan.node(1.02, 2.0), a)


if __name__ == '__main__':
    unittest.main()
