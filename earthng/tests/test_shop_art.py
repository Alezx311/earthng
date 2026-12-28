"""Whole shop fronts of the picture library (shop_art.py, shop_lib.lua, generator.lua BLD.libShop)."""
import importlib.util
import json
import unittest
from pathlib import Path

import fast_art
import fast_style
import shop_art
import test_pins

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
STREET = test_pins.STREET
QUAD = 6
BLOCK = {'id': 'block', 'rings': [[[40, 60, 0], [100, 60, 0], [100, 84, 0], [40, 84, 0]]],
         'tags': {'building': 'apartments', 'building:levels': '5'}}
HUT = {'id': 'hut', 'rings': [[[40, 80.8, 0], [43.2, 80.8, 0], [43.2, 84, 0], [40, 84, 0]]],
       'tags': {'building': 'apartments', 'building:levels': '5'}}
FRONTS = json.loads(shop_art.CHOSEN.read_text(encoding='utf8'))


def shop(name, x=70, id='shop', **tags):
    tags = {'e2r_cat': 'shop_map', 'shop': 'bakery', **({'name': name} if name else {}), **tags}
    return {'id': id, 'kind': 'pin', 'pos': [x, 82, 0], 'tags': tags}


class ShopLibrary(unittest.TestCase):
    def test_the_table_in_git_is_what_the_chosen_fronts_give(self):
        self.assertEqual((LUA / 'shop_lib.lua').read_text(encoding='utf8'), shop_art.lua_text(),
                         'run earthng/shop_art.py --lua')

    def test_every_block_of_countries_has_a_region_with_fronts(self):
        for region in {*shop_art.BLOCKS.values(), shop_art.ELSE}:
            self.assertIn(region, shop_art.TALL)
            self.assertIn(region if region in FRONTS else shop_art.BORROW.get(region), FRONTS, region)

    def test_a_tag_has_one_trade(self):
        for key in ('shop', 'amenity'):
            values = [v for tags in shop_art.TRADES.values() for v in tags.get(key, ())]
            self.assertEqual(len(values), len(set(values)), key)

    def test_a_front_lies_whole_in_its_atlas_with_its_fascia_inside(self):
        for region, trades in FRONTS.items():
            boxes = []
            self.assertGreaterEqual(len(trades), len(shop_art.TRADES) / 2, region)
            for trade, variants in trades.items():
                self.assertIn(trade, shop_art.TRADES)
                for v in variants:
                    (x, y), w = v['at'], v['w']
                    self.assertTrue(0 <= x and x + w <= shop_art.SIZE and y % shop_art.ROW == 0 and y + shop_art.ROW <= shop_art.SIZE, v)
                    self.assertTrue(.9 * shop_art.ROW <= w <= shop_art.WIDEST, v)
                    x0, y0, x1, y1 = v['fascia']
                    self.assertTrue(0 <= x0 < x1 < w and 0 <= y0 < y1 < .36 * shop_art.ROW, v)
                    self.assertGreaterEqual(x1 - x0, .35 * w, 'room for a name')
                    self.assertGreaterEqual(y1 - y0, .09 * shop_art.ROW, 'letters read from a car')
                    boxes.append((y, x, x + w))
            boxes.sort()
            for (ya, _, end), (yb, start, _) in zip(boxes, boxes[1:]):
                self.assertTrue(ya != yb or start - end >= shop_art.GUTTER, (region, ya, end, start))

    @unittest.skipUnless(shop_art.ready(), 'the picture library')
    def test_a_region_has_its_material_cut_by_the_outline_and_lit_by_night(self):
        self.assertEqual(set(fast_style.SHOP_FRONTS), {f'shop_front_{r}' for r in FRONTS})
        for kind in fast_style.SHOP_FRONTS:
            m = fast_style.MATERIALS['e2rf_' + kind]
            self.assertTrue(m['alphaTest'] and not m['castShadows'], kind)
            self.assertIn(kind + '_o.data', m['Stages'][0]['opacityMap'])
            night = fast_art.pack_fields('night', '/b')['e2rf_' + kind]
            self.assertEqual(night['emissiveMap'], f'/b/real/{kind}.glow.png')
            self.assertEqual(night['baseColorMap'], fast_art.pack_fields('real', '/b')['e2rf_' + kind]['baseColorMap'],
                             'a photograph in every pack')
            # by night the frame is dark and the room and the sign board shine
            real = fast_art.pack_fields('real', '/b')['e2rf_' + kind]
            self.assertLess(float(night['baseColorFactor'].split()[0]), float(real['baseColorFactor'].split()[0]))

    @unittest.skipUnless(shop_art.ready() and importlib.util.find_spec('cv2'), 'needs the picture library and OpenCV')
    def test_the_sign_board_is_lit_at_night_weaker_than_the_room(self):
        # a front with a pale board
        region, trade, v = next((r, t, v) for r in sorted(FRONTS) for t in sorted(FRONTS[r]) for v in FRONTS[r][t]
                                if min(v['colour']) > 200)
        glow = shop_art.atlas(region, {trade: [v]})[2]
        x0, y0, x1, y1 = v['fascia']
        at = v['at']
        board = glow.crop((at[0] + x0 + 8, at[1] + y0 + 8, at[0] + x1 - 8, at[1] + y1 - 8)).convert('L')
        values = sorted(board.getdata())
        self.assertGreater(values[len(values) // 2], 70, 'the board shines')
        self.assertLess(values[-1], shop_art.BOARD + 12, 'weaker than the room')


class ShopScene(test_pins.PinScene):
    """generator.lua with the libraries, as the game requires them."""
    def setUp(self):
        from lupa.luajit21 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        for name in ('pin_lib', 'type_lib', 'shop_lib'):
            self.lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            self.lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
        self.lib = self.lua.eval("package.loaded['ge/extensions/e2r/shop_lib']")
        self.g = self.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

    def scene(self, *points, buildings=(BLOCK,), **options):
        return self.build([{'roads': [STREET], 'buildings': list(buildings), 'points': list(points)}], pinArt=True, **options)

    def fronts(self, scene, region='ceu'):
        """The library's fronts of a scene: (x0, x1, z0, z1) of each quad."""
        points = self.corners(scene, f'e2rf_shop_front_{region}')
        out = []
        for k in range(0, len(points), QUAD):
            quad = points[k:k + QUAD]
            self.assertTrue(all(abs(p[1] - 84.06) < 1e-3 for p in quad), 'just before the wall to the street')
            out.append((min(p[0] for p in quad), max(p[0] for p in quad), min(p[2] for p in quad), max(p[2] for p in quad)))
        return sorted(out)

    def record(self, box, trade='bakery', region='ceu'):
        """The library's front a quad shows, by its proportions."""
        aspect = (box[1] - box[0]) / (box[3] - box[2])
        found = [f for f in self.lib.regions[region].fronts[trade].values() if abs(f.aspect - aspect) < 2e-3]
        self.assertTrue(found, aspect)
        return found[0]

    def letters(self, scene):
        return {kind: self.corners(scene, 'e2rf_' + kind) for kind in fast_style.TYPE_KINDS if self.corners(scene, 'e2rf_' + kind)}

    def test_a_shop_has_a_whole_front_of_its_trade_and_region(self):
        scene = self.scene(shop('Litera'))
        (x0, x1, z0, z1), = self.fronts(scene)
        tall = self.lib.regions.ceu.tall
        self.assertTrue(0 <= z0 < .1, 'on the pavement')
        self.assertTrue(self.g.LIB.least <= z1 - z0 <= tall, z1 - z0)
        self.assertTrue(x0 < 70 < x1, 'at the point')
        self.record((x0, x1, z0, z1))
        # in place of the bays and the band of the old fronts
        self.assertFalse(self.corners(scene, 'e2rf_pin_front') or self.corners(scene, 'e2rf_storefront'))
        # the country's own look: Ukraine's fronts are another atlas
        east = self.scene(shop('Litera'), country='ukraine')
        self.assertEqual(len(self.fronts(east, 'eeu')), 1)
        self.assertFalse(self.fronts(east))
        # a pack of a part of a country: by its look, whatever its id says
        oblast = self.scene(shop('Litera'), country='kyiv-oblast', look={'block': 'postsoviet'})
        self.assertEqual(len(self.fronts(oblast, 'eeu')), 1)
        self.assertFalse(self.fronts(oblast))

    def test_the_name_is_on_the_fronts_own_fascia(self):
        scene = self.scene(shop('Litera'))
        (x0, x1, z0, z1), = self.fronts(scene)
        front = self.record((x0, x1, z0, z1))
        (kind, points), = self.letters(scene).items()
        self.assertEqual(len(points), QUAD * len('Litera'))
        painted = bool(self.corners(scene, 'e2rf_brand_sign'))
        self.assertEqual(kind.endswith('_dark'), bool(front.pale) and not painted, 'dark letters on a pale board')
        f = front.fascia
        # the wall runs from x = 100 to 40 seen from the street: the front's left is at x1
        bx0, bx1 = x1 - f[3] * (x1 - x0), x1 - f[1] * (x1 - x0)
        bz0, bz1 = z0 + f[2] * (z1 - z0), z0 + f[4] * (z1 - z0)
        xs, zs = [p[0] for p in points], [p[2] for p in points]
        self.assertTrue(bx0 < min(xs) and max(xs) < bx1, (bx0, min(xs), max(xs), bx1))
        self.assertAlmostEqual((min(zs) + max(zs)) / 2, (bz0 + bz1) / 2, delta=.02)    # the capitals' middle, not the cell's
        self.assertAlmostEqual((min(xs) + max(xs)) / 2, (bx0 + bx1) / 2, delta=.05)
        self.assertTrue(all(p[1] > 84.06 for p in points), 'before the front')
        # the capitals take half the board
        face = self.lua.eval("package.loaded['ge/extensions/e2r/type_lib']").faces[kind[5:].replace('_dark', '')]
        self.assertLessEqual((max(zs) - min(zs)) * face.cap, self.g.LIB.cap * (bz1 - bz0) + 1e-6)

    def test_some_shops_paint_their_board_and_write_on_it_in_white(self):
        seen = set()
        for name in ('Litera', 'Bulka', 'Kava', 'Hlib', 'Zerno', 'Pekarnia', 'Korzh', 'Palianytsia'):
            scene = self.scene(shop(name))
            (x0, x1, z0, z1), = self.fronts(scene)
            f = self.record((x0, x1, z0, z1)).fascia
            board = self.corners(scene, 'e2rf_brand_sign')
            (kind, _), = self.letters(scene).items()
            seen.add(bool(board))
            if board:
                self.assertEqual(len(board), QUAD)
                self.assertFalse(kind.endswith('_dark'), name)
                self.assertAlmostEqual(min(p[0] for p in board), x1 - f[3] * (x1 - x0), places=3)
                self.assertAlmostEqual(max(p[0] for p in board), x1 - f[1] * (x1 - x0), places=3)
                self.assertAlmostEqual(max(p[2] for p in board), z0 + f[4] * (z1 - z0), places=3)
                self.assertTrue(all(84.06 < p[1] < 84.09 for p in board), 'between the front and the letters')
        self.assertEqual(seen, {True, False})

    def test_a_nameless_shop_keeps_its_fascia_blank(self):
        scene = self.scene(shop(None))
        self.assertEqual(len(self.fronts(scene)), 1)
        self.assertFalse(self.letters(scene))

    def test_shops_of_one_wall_stand_side_by_side(self):
        scene = self.scene(shop('Litera', 68, 'a'), shop('Bulka', 69, 'b'), shop('Kava', 70, 'c', shop='coffee'))
        boxes = self.fronts(scene)
        self.assertEqual(len(boxes), 3)
        for left, right in zip(boxes, boxes[1:]):
            self.assertGreaterEqual(right[0] - left[1], 2 * self.g.LIB.side - 1e-6)
        self.assertTrue(all(40 < b[0] and b[1] < 100 for b in boxes), 'on the wall')
        # their names are each on its own front
        for kind, points in self.letters(scene).items():
            for k in range(0, len(points), QUAD):
                x = sum(p[0] for p in points[k:k + QUAD]) / QUAD
                self.assertTrue(any(b[0] < x < b[1] for b in boxes), x)

    def test_a_full_wall_takes_no_more_shops(self):
        many = [shop(f'Shop {k}', 45 + k, str(k)) for k in range(30)]
        boxes = self.fronts(self.scene(*many))
        self.assertTrue(4 <= len(boxes) < 30, len(boxes))
        for left, right in zip(boxes, boxes[1:]):
            self.assertGreater(right[0], left[1])

    def test_a_wall_too_short_or_a_trade_without_a_front_keeps_the_old_front(self):
        short = self.scene(shop('Litera', 41.6), buildings=(HUT,))
        self.assertFalse(self.fronts(short))
        self.assertTrue(self.corners(short, 'e2rf_pin_front'))
        self.assertIsNone(self.g.libTrade(self.table({'shop': 'bicycle'})))
        self.assertEqual(self.g.libTrade(self.table({'amenity': 'pharmacy'})), 'pharmacy')
        self.assertEqual(self.g.libTrade(self.table({'shop': 'florist'})), 'flowers')

    def test_without_the_atlas_the_old_fronts_stay(self):
        off = self.scene(shop('Litera'), shopArt=False)
        self.assertFalse(self.fronts(off))
        self.assertTrue(self.corners(off, 'e2rf_pin_front'))
        self.assertTrue(self.letters(off))
        self.assertEqual(len(self.fronts(self.scene(shop('Litera'), shopArt=True))), 1)


class ShopAndStairs(unittest.TestCase):
    """A block of flats from the kit (kit.lua) with shops on its entrance wall."""
    def setUp(self):
        from lupa.luajit21 import LuaRuntime
        import test_generator
        self.h = test_generator.GeneratorTests()
        lua = self.lua = self.h.lua = LuaRuntime(unpack_returned_tuples=True)
        for name in ('kit_cells', 'kit', 'pin_lib', 'type_lib', 'shop_lib'):
            lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
        self.h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

    def build(self, points):
        import test_kit
        report = self.lua.table()
        road = {'id': 'r', 'width': 8, 'tags': {'highway': 'residential'}, 'points': [[0, 80, 20], [1000, 80, 20]]}
        cells = [{'buildings': [test_kit.block()], 'roads': [road], 'points': points,
                  'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}]
        scene = self.h.build(cells, 0, 0, maxTrees=0, maxGrass=0, propSpacing=0, kit=True, country='ukraine', pinArt=True,
                             kitReport=report)[1]
        fronts = len(list(self.h.triangles(scene, 'e2rf_shop_front_eeu'))) // 2
        return report.parts.entrance or 0, fronts

    def test_the_address_stands_beside_a_shops_front(self):
        # (New York, 22.12: "Lafayette Street 241" looked out from behind the shop's board)
        import test_kit
        block = test_kit.block()
        block['tags'].update({'addr:housenumber': '12', 'addr:street': 'High Street'})
        road = {'id': 'r', 'width': 8, 'tags': {'highway': 'residential', 'name': 'High Street'}, 'points': [[0, 90, 20], [1000, 90, 20]]}

        def places(points):
            cells = [{'buildings': [block], 'roads': [road], 'points': points,
                      'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}]
            scene = self.h.build(cells, 0, 0, maxTrees=0, maxGrass=0, propSpacing=0, kit=True, country='ukraine', pinArt=True,
                                 experimentalDetail=True)[1]
            span = lambda kind: [(min(p[0] for p in t), max(p[0] for p in t)) for t in self.h.triangles(scene, kind)]
            return span('e2rf_plate'), span('e2rf_shop_front_eeu')
        plate, _ = places([])
        self.assertAlmostEqual(min(x for x, _ in plate), 100.4, 3)
        # over no window: the one by the corner is 1.3-2.8 m along and 1.1-2.7 m up, the next floor's from 3.94 m
        scene = self.h.build([{'buildings': [block], 'roads': [road], 'points': [],
                               'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}], 0, 0, maxTrees=0, maxGrass=0,
                             propSpacing=0, kit=True, country='ukraine', pinArt=True, experimentalDetail=True)[1]
        heights = [p[2] for t in self.h.triangles(scene, 'e2rf_plate') for p in t]
        self.assertGreater(min(heights), 22.8)
        self.assertLess(max(heights), 23.9)
        shop = {'id': 's', 'kind': 'pin', 'pos': [102, 101, 20], 'tags': {'e2r_cat': 'shop_map', 'shop': 'bakery', 'name': 'Shop'}}
        plate, front = places([shop])
        self.assertTrue(front)
        self.assertEqual(len(plate), 2)
        self.assertGreater(min(x for x, _ in plate), max(x for _, x in front))

    def test_a_stair_has_no_door_under_a_shops_front(self):
        # the block stands 20 m off the street: its yard wall (y = 112) has the stairs' entrances
        alone, none = self.build([])
        self.assertGreater(alone, 0)
        self.assertEqual(none, 0)
        row = [{'id': f's{k}', 'kind': 'pin', 'pos': [103 + k * 6, 111, 20],
                'tags': {'e2r_cat': 'shop_map', 'shop': 'bakery', 'name': f'Shop {k}'}} for k in range(10)]
        beside, fronts = self.build(row)
        self.assertGreaterEqual(fronts, 6)
        self.assertLess(beside, alone, 'the stairs under the fronts lose their doors')
        # the generator tells where the fronts of the tile in hand stand
        self.assertTrue(self.h.generator.atShop(130, 112))
        self.assertFalse(self.h.generator.atShop(130, 140))
        self.build([])
        self.assertFalse(self.h.generator.atShop(130, 112), 'anew every tile')


    def test_the_facades_visor_stops_at_a_shops_front(self):
        # without the kit a long street wall has a concrete visor 3.2 m up along all of it
        def visor(points):
            import test_kit
            road = {'id': 'r', 'width': 8, 'tags': {'highway': 'residential'}, 'points': [[0, 92, 20], [1000, 92, 20]]}
            cells = [{'buildings': [test_kit.block()], 'roads': [road], 'points': points,
                      'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}]
            scene = self.h.build(cells, 0, 0, maxTrees=0, maxGrass=0, propSpacing=0, kit=False, country='ukraine',
                                 pinArt=True)[1]
            tops = [tri for tri in self.h.triangles(scene, 'e2rf_parapet')
                    if all(abs(p[2] - 23.2) < .25 and p[1] < 100.5 for p in tri)]
            fronts = [[p[0] for p in tri] for tri in self.h.triangles(scene, 'e2rf_shop_front_eeu')]
            return tops, fronts
        whole, none = visor([])
        self.assertTrue(whole)
        self.assertFalse(none)
        self.assertTrue(any(min(p[0] for p in tri) < 115 and max(p[0] for p in tri) > 145 for tri in whole))
        shop = {'id': 's', 'kind': 'pin', 'pos': [130, 101, 20], 'tags': {'e2r_cat': 'shop_map', 'shop': 'bakery', 'name': 'Shop'}}
        cut, fronts = visor([shop])
        self.assertTrue(fronts)
        x0, x1 = min(min(f) for f in fronts), max(max(f) for f in fronts)
        self.assertTrue(cut, 'the visor goes on either side of the front')
        for tri in cut:
            xs = [p[0] for p in tri]
            self.assertTrue(max(xs) <= x0 + .01 or min(xs) >= x1 - .01, (xs, x0, x1))
        self.assertTrue(any(max(p[0] for p in tri) <= x0 + .01 for tri in cut))
        self.assertTrue(any(min(p[0] for p in tri) >= x1 - .01 for tri in cut))


if __name__ == '__main__':
    unittest.main()
