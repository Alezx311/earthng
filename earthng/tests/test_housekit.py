"""The houses of the kit: the catalogue against the kit, the choice (housekit.lua) and the tile
(generator.lua BLD.kitHouse), the shapes' levels and colours (cdae.py)."""
import math
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import cdae  # noqa: E402
import test_homes  # noqa: E402
from housekit import cook, looks, plans, styles  # noqa: E402
from housekit.geo import Mesh  # noqa: E402

ROOT = HERE.parent
LUA = ROOT / 'mod/lua/ge/extensions/e2r'


GROUND = .04    # the land is drawn this much over its grid of heights (test_generator.py)


def load():
    h, lua = test_homes.load()
    for name in ('housekit_lib', 'housekit'):
        lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
        lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
    h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
    return h, lua


class CatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h, cls.lua = load()
        cls.kit = cls.lua.eval("package.loaded['ge/extensions/e2r/housekit']")
        cls.regions = {k: list(v.values()) for k, v in cls.kit.lib.regions.items()}

    def test_the_catalogue_is_the_kits(self):
        built = {(r[6], r[0][len(r[6]) + 1:]): tuple(r[2]) for r in styles.models()}
        listed = {(k, row.n): (row.l, row.w) for k, rows in self.regions.items() for row in rows}
        self.assertEqual(built, listed, 'run earthng/housekit/blend.py --export and cook.py')

    def test_every_place_named_has_its_houses(self):
        for table in (self.kit.blocks, self.kit.countries):
            for place, spec in table.items():
                for zone, text in spec.items():
                    for name in text.split()[::2]:
                        self.assertIn(name, self.regions, f'{place}.{zone}')

    def test_every_block_of_the_generator_has_a_list(self):
        for block in test_homes_blocks(self.lua):
            self.assertTrue(self.kit.blocks[block], block)

    def test_ukraine_has_the_most_and_none_older_than_the_rest(self):
        self.assertGreaterEqual(len(self.regions['ukraine']), max(len(v) for v in self.regions.values()))
        # new houses, and old ones done up: insulated walls, plastic windows (styles.py)
        self.assertEqual(self.kit.blocks['postsoviet']['any'], 'ukraine 1')

    def test_a_body_lies_inside_its_house(self):
        for region, rows in self.regions.items():
            for row in rows:
                b = list(row.b.values())
                with self.subTest(house=f'{region}_{row.n}'):
                    self.assertGreaterEqual(b[0], -row.l / 2 - .3)
                    self.assertLessEqual(b[2], row.l / 2 + .3)
                    self.assertGreater((b[2] - b[0]) * (b[3] - b[1]), .4 * row.l * row.w)
                    self.assertTrue(b[0] - .01 <= b[5] <= b[7] <= b[2] + .01 and b[1] - .01 <= b[6] <= b[8] <= b[3] + .01)
                    self.assertLessEqual(b[4], b[9] + .11)
                    self.assertLessEqual(b[9], row.h + .01)
                    o = list(row.o.values())
                    self.assertTrue(o[0] <= b[0] + .01 and o[1] <= b[1] + .01 and o[2] >= b[2] - .01 and o[3] >= b[3] - .01)
                    self.assertLess(max(-o[0] - row.l / 2, o[2] - row.l / 2, -o[1] - row.w / 2, o[3] - row.w / 2), 4.2)

    def choose(self, l, w, h=1, street=(0, -1), turn=0., block='postsoviet', country='ukraine', zone=None, area=None, **tags):
        c, s = math.cos(turn), math.sin(turn)
        frame = self.lua.table_from({'ax': c, 'ay': s, 'bx': -s, 'by': c, 'u0': -l / 2, 'u1': l / 2, 'v0': -w / 2, 'v1': w / 2, 'area': area or l * w})
        found = self.kit.choose(self.lua.table_from({
            'h': h, 'frame': frame, 'x': 5., 'y': 7., 'tags': self.lua.table_from(tags), 'block': block, 'country': country, 'zone': zone,
            'street': street and self.lua.table_from(list(street))}))
        # (nil and why not: kept for test_a_refusal_says_why)
        self.why = found[1] if isinstance(found, tuple) else None
        return None if isinstance(found, tuple) else found

    def test_the_front_looks_to_the_street(self):
        for turn in (0, .4, 1.9, -2.6):
            for side in range(4):
                a = turn + side * math.pi / 2
                street = (math.cos(a), math.sin(a))
                for h in range(12):
                    p = self.choose(12, 10, h, street, turn)
                    self.assertIsNotNone(p)
                    front = (math.sin(p.yaw), -math.cos(p.yaw))            # the model's -y on the map
                    dot = front[0] * street[0] + front[1] * street[1]
                    self.assertAlmostEqual(dot, 0 if p.turned else 1, places=6)

    def test_a_house_fits_its_footprint(self):
        for l, w in ((9.6, 6.2), (10, 8), (12, 10.4), (13.4, 6.2), (15.5, 8.8), (16.5, 13), (19, 12)):
            for h in range(20):
                p = self.choose(l, w, h)
                if p is None:
                    continue
                self.assertTrue(.88 <= p.scale <= 1.1)
                front, deep = (l, w) if abs(math.cos(p.yaw)) > .7 else (w, l)
                self.assertLess(abs(math.log(p.row.l * p.scale / front)), math.log(1.2) + 1e-6)
                self.assertLess(abs(math.log(p.row.w * p.scale / deep)), math.log(1.2) + 1e-6)

    def test_what_osm_says_is_kept(self):
        self.assertTrue(all(self.choose(12, 10, h, **{'building:levels': '2'}).row.f == 2 for h in range(20)))
        self.assertTrue(all(self.choose(12, 10, h, **{'roof:shape': 'gabled'}).row.flat is None for h in range(20)))
        flat = [self.choose(12, 10, h, **{'roof:shape': 'flat'}) for h in range(20)]
        self.assertTrue(all(p is None or p.row.flat for p in flat))
        self.assertIsNone(self.choose(12, 10, **{'building:levels': '7'}))
        self.assertIsNone(self.choose(40, 9), 'no house is that long')
        self.assertIsNone(self.choose(5, 5), 'a shed')
        self.assertIsNone(self.choose(16, 14, area=110), 'an L')

    def test_a_refusal_says_why(self):
        for size, area, why in (((5, 5), None, 'small'), ((30, 25), None, 'large'), ((16, 14), 110, 'outline'), ((40, 9), None, 'size')):
            self.assertIsNone(self.choose(*size, area=area))
            self.assertEqual(self.why, why)
        self.assertIsNone(self.choose(12, 10, block='nowhere', country='atlantis'))
        self.assertEqual(self.why, 'place')

    def test_a_row_of_houses_is_a_row(self):
        for h in range(40):
            row = self.choose(28.5, 8.5, h * 977, block='british', country='great-britain', building='terrace')
            self.assertRegex(str(row.shape), r'/british_(row|pair)_')
        self.assertIsNone(self.choose(12, 8, block='british', country='great-britain', building='terrace'))
        self.assertEqual(self.why, 'size')

    def test_neighbours_differ(self):
        shapes = [self.choose(12, 10, h * 7717).shape for h in range(200)]
        self.assertGreaterEqual(len(set(shapes)), 10)
        self.assertLess(sum(a == b for a, b in zip(shapes, shapes[1:])) / 199, .2)
        self.assertTrue(.3 < sum(s.endswith('_v2.cdae') for s in shapes) / 200 < .7)

    def test_a_second_look_is_another_house_to_the_eye(self):
        rows = styles.models()
        second = looks.second(rows)
        self.assertGreater(len(second), .95 * len(rows))
        worn = {}
        for name, plan, size, style, options, _, block in rows:
            change, before = second.get(name, {}), (style['wall'], style['look']['roof'])
            after = tuple(change.get(w, w) for w in before)
            self.assertTrue(set(change) <= set(before), name)
            self.assertFalse(set(change.values()) & (set(styles.words(style)) | set(styles.words(options))), name)
            if change:
                self.assertNotIn(after, worn.get((block, plan, size), {before}), name)
                worn.setdefault((block, plan, size), set()).add(after)

    def test_a_place_goes_by_country_then_block_and_climate(self):
        def region(**where):
            return {p.region for p in (self.choose(12, 10, h * 977, **where) for h in range(40)) if p}
        self.assertEqual(region(), {'ukraine'})
        self.assertEqual(region(block='western', country='germany-berlin'), {'dach'})
        self.assertEqual(region(block='western', country='netherlands'), {'lowlands'})
        self.assertEqual(region(block='western', country='bretagne'), {'france'})
        self.assertEqual(region(block='mediterranean', country='nord-est'), {'mediterranean'})
        self.assertEqual(region(block='north-america', country='us'), {'usa'})
        self.assertEqual(region(block='north-america', country='nevada', zone='arid'), {'southwest'})
        self.assertEqual(region(block='nowhere', country='atlantis'), set())


def test_homes_blocks(lua):
    lua.execute("local l = package.loaded['ge/extensions/e2r/houses']; blocks_ = {}; for k in pairs(l.regions) do blocks_[#blocks_ + 1] = k end")
    return list(lua.globals().blocks_.values())


class TileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h, cls.lua = load()

    def build(self, buildings, **opts):
        opts.setdefault('houseKit', True)
        return test_homes.HomeTests.build(self, buildings, h=self.h, **opts)

    def kit(self, manifest):
        return [i for i in manifest['items'].values() if '_hk_' in str(i['name'])]

    def kinds(self, manifest):
        return {mesh['material'] for _, mesh in self.h.meshes(manifest)}

    def test_a_village_stands_as_copies_with_a_body(self):
        plain = self.build(test_homes.village(30), houseKit=False)
        scene = self.build(test_homes.village(30))
        copies = self.kit(scene)
        self.assertEqual(self.kit(plain), [])
        self.assertEqual(len(copies), 30)
        self.assertGreater(len({str(i['shape']) for i in copies}), 3)
        for item in copies:
            self.assertTrue(item['still'] and item['prop'])
            self.assertTrue(str(item['shape']).startswith('/levels/e2r_world/art/houses/ukraine_'))
            self.assertAlmostEqual(item['pos'][3], 20 + GROUND, places=3)
        walls = {k for k in self.kinds(scene) if 'hw_' in k or 'mtile' in k}
        self.assertEqual(walls, set(), 'the generator drew a wall of a house of the kit')
        self.assertTrue(any('col_bldg' in k for k in self.kinds(scene)), 'nothing to meet')

    def test_a_house_stands_on_the_ground_that_is_drawn(self):
        opts = dict(houseArt=True, ownArt=True, homes=True, homeDeco=True, kit=False, country='ukraine', detail=75, houseKit=True,
                    maxTrees=0, maxGrass=0, propSpacing=0)
        # the pack's own height of the plot is off the land by up to two metres, both ways
        for off in (-1.8, 0, 1.8):
            homes = test_homes.village(10)
            for home in homes:
                home['rings'] = [[[p[0], p[1], 20 + off] for p in ring] for ring in home['rings']]
            copies = self.kit(self.build(homes))
            self.assertEqual(len(copies), 10, off)
            for item in copies:
                self.assertAlmostEqual(item['pos'][3], 20 + GROUND, places=3)
        # on a slope along x: no wall below the land, none more than the walls' depth over it
        def slope(rise):
            cells = [{'buildings': test_homes.village(10), 'roads': [], 'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20, 20 + rise] * 2}}]
            return self.kit(self.h.build(cells, 0, 0, **opts)[1])
        copies = slope(100)
        self.assertGreater(len(copies), 5)
        for item in copies:
            over = item['pos'][3] - (20 + item['pos'][1] * .1)
            self.assertGreater(over, .3)
            self.assertLess(over, 1.1)
        self.assertEqual(slope(400), [], 'a slope no house of the kit has walls for')

    def test_the_fronts_of_the_first_row_look_at_the_road(self):
        for item in self.kit(self.build(test_homes.village(15))):
            yaw = -2 * math.atan2(item['rot'][3], item['rot'][4])
            front = (math.sin(yaw), -math.cos(yaw))
            self.assertGreater(abs(front[1]) + abs(front[0]), .99)
            self.assertLess(front[1], .01, 'its back to the road')

    def test_the_generator_keeps_what_the_kit_cannot_give(self):
        for tags in ({'roof:colour': 'red'}, {'building:material': 'brick'}, {'shop': 'convenience'}, {'building:levels': '9'}):
            self.assertEqual(self.kit(self.build(test_homes.village(5, **tags))), [], tags)
        # two halves of one house share a wall
        pair = [test_homes.house('a', 100, 80), test_homes.house('b', 111, 80)]
        self.assertEqual(self.kit(self.build(pair)), [])
        self.assertEqual(self.kit(self.build(test_homes.village(5), realStyle=False)), [])

    def test_a_house_on_the_edge_is_one_tiles(self):
        edge = [test_homes.house('edge', 494, 100)]
        cells = [{'buildings': edge, 'roads': [], 'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}]
        opts = dict(houseArt=True, ownArt=True, homes=True, homeDeco=True, kit=False, country='ukraine', detail=75, houseKit=True,
                    maxTrees=0, maxGrass=0, propSpacing=0)
        a, b = (self.h.build(cells, i, 0, **opts)[1] for i in (0, 1))
        self.assertEqual(len(self.kit(a)) + len(self.kit(b)), 1)
        for scene in (a, b):
            self.assertFalse({k for k in self.kinds(scene) if 'hw_' in k})


class ShapeTests(unittest.TestCase):
    def test_levels_and_colours_come_back(self):
        top, low = cdae.grid(4, 10), cdae.grid(2, 10)
        for mesh in (top, low):
            mesh['colors'] = bytes([90, 90, 90, 255]) * (len(mesh['positions']) // 3)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'a.cdae'
            cdae.write(path, [top], 170, lower=[(40, [low])])
            shape = cdae.read(path)
        self.assertEqual(shape['left'], 0)
        self.assertEqual([m['verts'][0] for m in shape['meshes']], [25, 9])
        self.assertEqual([m['colors'][0] for m in shape['meshes']], [25, 9])
        self.assertEqual(shape['details'][0], 2)
        self.assertIn('detail170', shape['names'])
        self.assertIn('detail40', shape['names'])
        with self.assertRaises(ValueError):
            cdae.write(None, [top], 170, lower=[(40, [])])

    def test_every_house_builds_lighter_by_its_levels(self):
        for name, plan, size, style, options, seed, _ in styles.models()[::9]:
            counts = []
            for detail in range(3):
                mesh = Mesh(detail)
                plans.PLANS[plan](mesh, *size, style, seed, options)
                counts.append(sum(len(p[1]) - 2 for p in mesh.polys))
            with self.subTest(house=name):
                self.assertTrue(counts[0] > counts[1] > counts[2] > 40, counts)
                self.assertLess(counts[0], 9000)

    def test_a_planet_without_the_houses_is_whole(self):
        kept = cook.DATA
        try:
            cook.DATA = Path(tempfile.gettempdir()) / 'no-such-houses'
            self.assertEqual(cook.level_files('e2r_world'), {})
        finally:
            cook.DATA = kept


if __name__ == '__main__':
    unittest.main()
