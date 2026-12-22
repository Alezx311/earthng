"""The world tour of the proving ground (proving_tour.py, tour.lua): 200 cities of the world on one
straight road, each built as its own place.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_proving_tour.py"

The plan's checks need the proving ground's plan; the Lua ones lupa (luajit21).
"""
from collections import defaultdict
from pathlib import Path
import unittest

import numpy as np
from lupa.luajit21 import LuaRuntime

import looks
import proving_ground as ground
import proving_tour as tour
from fast_sources import DRIVABLE

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
NORTH = ground.tour_outline()[3]


def centre(plan, ids):
    pts = [plan.points[n] for n in ids]
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


class StopTests(unittest.TestCase):
    def test_stops_fill_the_road(self):
        every = tour.stops()
        self.assertEqual(len(every), 200)
        self.assertEqual(len({st.id for st in every}), 200)
        self.assertEqual(every[0].x0, ground.TOUR['x0'])
        self.assertEqual(every[-1].x1, ground.TOUR['x1'])
        for st in every:
            self.assertIn(st.iso, tour.NATIONS, st.id)
            self.assertIn(st.form, tour.DRAW, st.id)
            self.assertIn(st.form, tour.FORMS, st.id)
            self.assertIn(st.block, looks.BLOCK_BY_ID, st.id)
            self.assertTrue(-90 < st.lat < 90 and -180 <= st.lon <= 180, st.id)
            self.assertTrue(st.name and st.name_en, st.id)
            # wartime: no city of the aggressor states stands on the road
            self.assertNotIn(st.iso, ('RU', 'BY'), st.id)
            self.assertNotIn(st.country, ('russia', 'belarus'), st.id)

    def test_the_world_is_on_it(self):
        every = tour.stops()
        # every look block of the planet, every kind of town, every inhabited continent
        self.assertEqual({st.block for st in every}, set(looks.BLOCK_BY_ID) - {'general'})
        self.assertEqual({st.form for st in every}, set(tour.FORMS))
        self.assertTrue(any(st.lat > 66.5 for st in every))           # past the Arctic Circle
        self.assertTrue(any(st.lat < -50 for st in every))            # Tierra del Fuego
        self.assertTrue(any(abs(st.lat) < 5 for st in every))         # on the equator
        self.assertGreaterEqual(len({st.iso for st in every}), 80)

    def test_the_named_materials_are_ones_the_houses_know(self):
        for st, m in tour.HOUSE_MATERIAL.items():
            self.assertIn(st, {s.id for s in tour.stops()})
            self.assertIn(m, ('stone', 'adobe', 'wood'))
        for st, c in tour.COLOUR.items():
            self.assertIn(st, {s.id for s in tour.stops()})


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = ground.make_plan()
        cls.stops = tour.stops()

    def stop_at(self, x):
        k = int((x - ground.TOUR['x0']) // ground.TOUR['step'])
        return self.stops[k] if 0 <= k < len(self.stops) else None

    def on_island(self, ids):
        return max(self.plan.points[n][1] for n in ids) <= NORTH

    def test_roads_are_one_net_end_to_end(self):
        parent = {}

        def find(a):
            while parent.setdefault(a, a) != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        roads = [ids for ids, tag in self.plan.ways if tag.get('highway') in DRIVABLE and tag.get('area') != 'yes'
                 and self.on_island(ids)]
        self.assertTrue(roads)
        for ids in roads:
            for n in ids[1:]:
                parent[find(n)] = find(ids[0])
        self.assertEqual(len({find(ids[0]) for ids in roads}), 1)
        avenue = [ids for ids, tag in self.plan.ways if tag.get('name:en') == tour.AVENUE[1]]
        self.assertEqual(len(avenue), 200)
        xs = [self.plan.points[n][0] for ids in avenue for n in ids]
        self.assertEqual((min(xs), max(xs)), (ground.TOUR['x0'], ground.TOUR['x1']))
        for ids in avenue:
            self.assertTrue(all(self.plan.points[n][1] == tour.Y for n in ids))

    def test_every_stop_has_its_signs_and_its_place(self):
        signs, places = defaultdict(list), defaultdict(list)
        for x, y, tag in self.plan.points:
            if y > NORTH:
                continue
            if tag.get('traffic_sign') == 'city_limit':
                signs[self.stop_at(x).id].append(tag)
            elif tag.get('place'):
                places[self.stop_at(x).id].append(tag)
        for st in self.stops:
            self.assertEqual(sorted(t['direction'] for t in signs[st.id]), ['backward', 'forward'], st.id)
            # (5.12, the user: a sign names its town in its own language, not in Ukrainian)
            self.assertTrue(all(t['name'] == st.local[0] and t['name:uk'] == st.name and t['name:en'] == st.name_en
                                for t in signs[st.id]), st.id)
            self.assertEqual(len(places[st.id]), 1, st.id)
            self.assertEqual(places[st.id][0]['name:en'], f'{st.name_en}, {st.nation[1]}')

    def test_signs_speak_the_towns_own_language(self):
        by = {st.id: st for st in self.stops}
        self.assertEqual(by['kyiv'].sign, ('Київ', 'Kyiv'))
        self.assertEqual(by['warsaw'].sign, ('Warszawa',))
        self.assertEqual(by['tokyo'].sign, ('東京', 'Tokyo'))
        self.assertEqual(by['belgrade'].sign, ('Београд', 'Beograd'))
        self.assertEqual(by['new-york'].sign, ('New York',))
        self.assertEqual(set(tour.LOCAL) - set(by), set())
        for st in self.stops:
            # a name not in Latin letters always has a Latin line under it
            self.assertTrue(tour.is_latin(st.sign[-1]), st.id)

    def test_tiles_are_numbered_along_the_road(self):
        tiles = {k: t for k, t in self.plan.tiles.items() if t['block'] == 'tour'}
        self.assertEqual(sorted(tiles), [f'WT-{n:02d}' for n in range(1, 41)])
        for n in range(40):
            t = tiles[f'WT-{n + 1:02d}']
            here = self.stops[5 * n:5 * n + 5]
            self.assertEqual(t['zone'], 'tour')
            self.assertEqual(t['tags'], ' · '.join(st.name_en for st in here))
            self.assertEqual(t['titleEn'], f'{here[0].name_en} → {here[-1].name_en}')
            self.assertEqual(t['i'] * ground.TILE, here[0].x0)
        self.assertIn('tour', [z['id'] for z in self.plan.zones])

    def test_buildings_stay_in_their_stop_and_off_the_road(self):
        rings = [(ids, tag) for ids, tag in self.plan.ways if tag.get('building') and self.on_island(ids)]
        for members, tag in self.plan.relations:
            if tag.get('building'):
                rings += [(self.plan.ways[w][0], tag) for kind, w, role in members
                          if role == 'outer' and self.on_island(self.plan.ways[w][0])]
        self.assertGreater(len(rings), 2000)
        built = set()
        for ids, tag in rings:
            st = self.stop_at(centre(self.plan, ids)[0])
            built.add(st.id)
            for n in ids:
                x, y = self.plan.points[n][:2]
                self.assertTrue(st.x0 + 8 <= x <= st.x1 - 8, (st.id, tag))
                self.assertTrue(11 <= abs(y - tour.Y) <= tour.DEPTH, (st.id, tag))
        # a stop with no house is no stop (a hamlet drew none at Alice Springs)
        self.assertEqual(built, {st.id for st in self.stops})

    def test_blocks_of_flats_name_their_walls(self):
        """A block of three floors and more names its material (else a post-Soviet one of 14 m is a
        panel block, Odesa's old town too); a skyscraper's height says what it is."""
        for ids, tag in self.plan.ways:
            if tag.get('building') == 'apartments' and self.on_island(ids) and 'height' not in tag:
                self.assertIn(tag.get('building:material'), ('brick', 'plaster', 'panel', 'glass'), tag)

    def test_coast_keeps_the_road_on_land(self):
        coast = [ids for ids, tag in self.plan.ways if tag.get('natural') == 'coastline' and self.on_island(ids)]
        self.assertEqual(len(coast), 1)
        ids = coast[0]
        self.assertEqual(ids[0], ids[-1])
        pts = [self.plan.points[n][:2] for n in ids]
        self.assertGreater(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:])), 0)   # counter-clockwise
        xs = np.linspace(ground.TOUR['x0'], ground.TOUR['x1'], 41)
        self.assertTrue((ground.inland(xs, np.full_like(xs, tour.Y)) > 150).all())
        # the strait between it and the exhibition's island is sea
        strait = (ground.expo_outline()[1] + NORTH) / 2
        self.assertTrue((ground.inland(xs, np.full_like(xs, strait)) < 0).all())

    def test_catalogue_is_what_the_game_reads(self):
        c = self.plan.catalogue()['tour']
        self.assertEqual(len(c['stops']), 200)
        self.assertEqual((c['x0'], c['y'], c['step']), (ground.TOUR['x0'], tour.Y, ground.TOUR['step']))
        self.assertGreaterEqual(c['half'], ground.TOUR['depth'])
        for s in c['stops']:
            self.assertEqual(s['look']['block'], s['block'])
            self.assertIsInstance(s['lat'], float)


class TourLuaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True)
        cls.lua.globals().source = (LUA / 'tour.lua').read_text(encoding='utf8')
        cls.T = cls.lua.execute("package.loaded['ge/extensions/e2r/tour'] = assert(loadstring(source, 'tour'))()"
                                "; return package.loaded['ge/extensions/e2r/tour']")
        cls.spec = cls.table(tour.catalogue())

    @classmethod
    def table(cls, v):
        if isinstance(v, dict):
            return cls.lua.table_from({k: cls.table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return cls.lua.table_from([cls.table(x) for x in v])
        return v

    def test_a_point_is_in_its_stop(self):
        x0, y = ground.TOUR['x0'], tour.Y
        s, k = self.T.at(self.spec, x0 + 5, y + 30)
        self.assertEqual((s.id, k), ('kharkiv', 1))
        s, k = self.T.at(self.spec, x0 + 100 * 187 + 50, y - 120)
        self.assertEqual(s.id, tour.STOPS[187][0])
        self.assertIsNone(self.T.at(self.spec, x0 + 50, y + 600))         # off the band: the sea
        self.assertIsNone(self.T.at(self.spec, x0 - 50, y))               # past the west end

    def test_lonlat_is_the_city_with_the_offset_in_metres(self):
        x0, y = ground.TOUR['x0'], tour.Y
        k = [st[0] for st in tour.STOPS].index('kyiv')
        lon, lat = self.T.lonlat(self.spec, x0 + 100 * k + 50, y)[:2]
        self.assertAlmostEqual(lat, 50.45, places=6)
        self.assertAlmostEqual(lon, 30.52, places=6)
        lon2, lat2 = self.T.lonlat(self.spec, x0 + 100 * k + 50, y + 111.32)[:2]
        self.assertAlmostEqual(lat2 - lat, .001, places=6)

    def test_a_slice_is_the_tiles_own(self):
        x0, y = ground.TOUR['x0'], tour.Y
        part = self.T.slice(self.spec, x0 + 500, y - 250, x0 + 1000, y + 250, 20)
        self.assertEqual(part.first, 5)                         # the stop west of the tile reaches it
        self.assertEqual(len(part.stops), 7)
        s, k = self.T.at(part, x0 + 550, y)
        self.assertEqual((s.id, k), (tour.STOPS[5][0], 6))
        self.assertEqual(self.T.middle(part, x0 + 500, y - 250, x0 + 1000, y + 250).id, tour.STOPS[7][0])
        self.assertIsNone(self.T.slice(self.spec, x0, y + 900, x0 + 500, y + 1400, 20))

    def test_biome_reads_the_tour_through_the_geo(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{(ROOT / 'mod/lua').as_posix()}/?.lua;' .. package.path")
        biome = lua.eval('require')('ge/extensions/e2r/biome')
        T = lua.eval('require')('ge/extensions/e2r/tour')
        spec = lua.table_from({'x0': 0., 'y': 0., 'step': 100., 'half': 200., 'first': 1, 'stops': lua.table_from([
            lua.table_from({'id': 'cairo', 'lat': 30.04, 'lon': 31.24}), lua.table_from({'id': 'tokyo', 'lat': 35.68, 'lon': 139.69})])})
        geo = T.geo(lua.table_from([0, 0, -130.0, -48.0, 1e-5, 0, 0, 1e-5]), spec)
        lon, lat = biome.lonlat(geo, 150, 0)
        self.assertAlmostEqual(lat, 35.68, places=6)
        self.assertAlmostEqual(lon, 139.69, places=6)
        lon, lat = biome.lonlat(geo, 150, 1000)                # off the road: the pack's own frame
        self.assertAlmostEqual(lat, -48.0 + .01, places=6)


class TourGeneratorTests(unittest.TestCase):
    """A tile of five stops: every house is built as its own stop's (houses.lua by its region and
    country), the census hook names the stop a building stood in."""

    STOPS = [('kharkiv', 'ukraine', 'postsoviet'), ('kyoto', 'japan', 'east-asia'), ('amsterdam', 'netherlands', 'western'),
             ('nairobi', 'kenya', 'africa'), ('boston', 'us', 'north-america')]
    PREFIX = {'kharkiv': ('ua_', 'ru_'), 'kyoto': ('jp_',), 'amsterdam': ('we_',), 'nairobi': ('af_',), 'boston': ('us_',)}

    @classmethod
    def setUpClass(cls):
        import test_generator
        h = cls.h = test_generator.GeneratorTests()
        lua = cls.lua = h.lua = LuaRuntime(unpack_returned_tuples=True)
        # the modules as a worker requires them, the tour's among them
        for name in ('tour', 'tour_names_lib', 'kit_cells', 'house_lib', 'kit', 'houses'):
            lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
        h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
        h.generator.setSignStyles(lua.execute((LUA / 'signstyle.lua').read_text(encoding='utf8')))

    def spec(self):
        iso = {'kharkiv': 'UA', 'kyoto': 'JP', 'amsterdam': 'NL', 'nairobi': 'KE', 'boston': 'US'}
        stops = [{'id': i, 'lat': 0., 'lon': 0., 'country': c, 'iso': iso[i], 'block': b,
                  'look': dict(looks.BLOCK_BY_ID[b]['look'], block=b)} for i, c, b in self.STOPS]
        return {'x0': 0., 'y': 60., 'step': 100., 'half': 300., 'first': 1, 'stops': stops}

    def test_each_stop_builds_its_own_houses(self):
        seen = defaultdict(list)

        def log(stop, kind, style, tags, height):
            seen[stop.id].append(style.name if style else None)
        self.h.generator.tourLog(log)
        try:
            buildings = []
            for k in range(5):
                for n in range(8):
                    x, y = k * 100 + 12 + n % 4 * 20, 100 + n // 4 * 30
                    buildings.append({'id': f'h{k}_{n}', 'tags': {'building': 'house'},
                                      'rings': [[[x, y, 20], [x + 10, y, 20], [x + 10, y + 8, 20], [x, y + 8, 20]]]})
            road = {'id': 'r', 'width': 8, 'tags': {'highway': 'primary'}, 'points': [[0, 60, 20], [500, 60, 20]]}
            cells = [{'buildings': buildings, 'roads': [road],
                      'terrain': {'rect': [0, 0, 500, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}]
            self.h.build(cells, 0, 0, maxTrees=0, maxGrass=0, propSpacing=0, houseArt=True, ownArt=True, kit=False,
                         country='ukraine', tour=self.spec())
        finally:
            self.h.generator.tourLog(None)
        self.assertEqual(set(seen), {s[0] for s in self.STOPS})
        for stop, styles in seen.items():
            self.assertEqual(len(styles), 8, stop)
            self.assertTrue(all(s and s.startswith(self.PREFIX[stop]) for s in styles), (stop, styles))

    def test_a_town_sign_is_its_stops_own_name_on_its_countrys_board(self):
        # (5.12, the user: larger signs, the name in the town's own language)
        import tour_names_art
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'primary'},
                'points': [[0, 60, 20], [108, 60, 20], [208, 60, 20], [500, 60, 20]]}
        points = [{'id': f's{x}', 'kind': 'traffic_sign', 'pos': [x, 60, 20],
                   'tags': {'traffic_sign': 'city_limit', 'direction': 'forward', 'name': name, 'name:en': en}}
                  for x, name, en in ((108, '京都', 'Kyoto'), (208, 'Amsterdam', 'Amsterdam'))]
        scene = self.h.build([{'roads': [road], 'points': points, 'terrain': {'rect': [0, 0, 500, 500], 'nx': 2, 'ny': 2,
                              'heights': [20] * 4}}], 0, 0, maxTrees=0, maxGrass=0, propSpacing=0,
                             experimentalDetail=True, country='ukraine', tour=self.spec())[1]
        cells = {sid: k for k, (sid, _, _) in enumerate(tour_names_art.plates())}
        per, rows = tour_names_art.PER, tour_names_art.ROWS
        # Kyoto: dark letters on Japan's white board; Amsterdam: white letters on the Dutch blue
        for material, stop in (('e2rf_tour_names_dark', 'kyoto'), ('e2rf_tour_names', 'amsterdam')):
            corners = list(self.h.uv_corners(scene, material))
            self.assertTrue(corners, material)
            col, row = cells[stop] % per, cells[stop] // per
            for x, y, z, u, v in corners:
                self.assertTrue(col / per - 1e-6 <= u <= (col + 1) / per + 1e-6, (stop, u))
                self.assertTrue(1 - (row + 1) / rows - 1e-6 <= v <= 1 - row / rows + 1e-6, (stop, v))
            self.assertAlmostEqual(max(c[2] for c in corners) - min(c[2] for c in corners), .98, 2)
        self.assertTrue(list(self.h.triangles(scene, 'e2rf_sign_blue')))
        self.assertFalse(list(self.h.triangles(scene, 'e2rf_glyphs_dark')), 'no glyph sign on the tour')


if __name__ == '__main__':
    unittest.main()
