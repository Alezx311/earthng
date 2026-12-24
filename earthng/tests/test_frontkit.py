"""The feet of blocks of flats: the catalogue against the kit, the choice along a wall (blockkit.lua)
and the tile (generator.lua BLD.feetWall)."""
import collections
from pathlib import Path
import unittest

from lupa.luajit21 import LuaRuntime

import test_generator

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
MODULES = ('kit_cells', 'house_lib', 'kit', 'houses', 'home_deco', 'homes', 'shop_lib', 'frontkit_lib', 'blockkit', 'pin_lib')


def load():
    h = test_generator.GeneratorTests()
    lua = h.lua = LuaRuntime(unpack_returned_tuples=True)
    for name in MODULES:
        lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
        lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
    h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
    return h, lua


def flats(ident, x, y, length=60, depth=12, height=27, z=(20, 20), **tags):
    return {'id': ident, 'height': height, 'tags': {'building': 'apartments', **tags},
            'rings': [[[x, y, z[0]], [x + length, y, z[1]], [x + length, y + depth, z[1]], [x, y + depth, z[0]]]]}


def rows_of(group):
    for region, rows in group.items():
        for row in rows.values():
            yield region, row


class FrontKitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h, cls.lua = load()
        cls.kit = cls.lua.eval("package.loaded['ge/extensions/e2r/blockkit']")
        cls.styles = list(cls.lua.eval("package.loaded['ge/extensions/e2r/kit']").styles.keys())

    # the catalogue

    def test_the_catalogue_is_the_kits(self):
        import sys
        sys.path.insert(0, str(ROOT / 'earthng'))
        from housekit import fronts
        listed = {row.n for group in ('ent', 'shop', 'annex', 'terrace', 'foot', 'bal') for _, row in rows_of(self.kit.lib[group])}
        self.assertEqual({m[0] for m in fronts.models()}, listed, 'run earthng/housekit/blend.py --set fronts --export and cook_fronts.py')

    def test_every_region_has_doors_and_shops(self):
        for block, region in self.kit.regions.items():
            self.assertTrue(self.kit.lib.ent[region], block)
            trades = {row.t for row in self.kit.lib.shop[region].values()}
            for trade in ('cafe', 'grocery', 'pharmacy', 'hairdresser', 'bakery'):
                self.assertIn(trade, trades, block)

    def test_every_trade_has_its_word_in_every_language(self):
        rare = {'supermarket', 'furniture', 'jewellery', 'toys', 'post', 'bank', 'alcohol', 'chemist'}
        trades = {row.t for _, row in rows_of(self.kit.lib.shop)} | {row.t for _, row in rows_of(self.kit.lib.annex)}
        for lang, words in self.kit.words.items():
            missing = {t for t in trades if not words[t]} - (set() if lang in ('uk', 'en') else rare)
            self.assertEqual(missing, set(), lang)
        self.assertEqual(self.kit.lang('ukraine', 'postsoviet'), 'uk')
        self.assertEqual(self.kit.lang('us-utah', 'north-america'), 'en')
        self.assertIsNone(self.kit.lang('jordan', 'middle-east'))

    def test_the_places_people_look_for_are_never_guessed(self):
        for trade in ('bank', 'post', 'supermarket'):
            self.assertTrue(self.kit.MAPPED[trade])

    # the choice along one wall

    def wall(self, ground='function() return 20 end', clear='function() return true end', cols='WKSKWWKSKWWKSKW',
             limit='function() return 24.5 end', tallest=None, **over):
        c = {'h': 7, 'along': 0, 'style': 'panel', 'use': 'apartments', 'region': 'eeu', 'floors': 9, 'fh': 2.8, 'base': 20, 'z0': 21,
             'nb': len(cols), 'bw': 3.2, 'margin': .15, 'entry': True, 'props': True, **over}
        c['length'] = c['nb'] * c['bw'] + .3
        lists = {k: c.pop(k) for k in ('mapped', 'taken') if k in c}
        t = self.lua.table_from(c)
        t.cols = self.lua.table_from(list(cols))
        t.mapped = self.lua.table_from(lists.get('mapped', []))
        t.taken = self.lua.table_from([self.lua.table_from(x) for x in lists.get('taken', [])])
        t.used = self.lua.table()
        t.ground, t.clear = self.lua.eval(ground), self.lua.eval(clear)
        t.limit = self.lua.eval(limit)
        t.over = self.lua.eval(tallest) if tallest else None
        return self.kit.wall(t), c['length'], t

    def test_every_stair_gets_a_door_of_one_kind(self):
        for h in range(40):
            out, _, _ = self.wall(h=h)
            ents = [i for i in out.list.values() if i.group == 'ent']
            self.assertEqual(len(ents), 3, h)
            self.assertEqual(len({i.row.n for i in ents}), 1)
            self.assertEqual([i.no for i in ents], [1, 2, 3])

    def test_pieces_do_not_meet_and_stay_on_the_wall(self):
        for h in range(200):
            out, length, _ = self.wall(h=h, street='secondary', entry=h % 2 == 0)
            spans = sorted((i.s + i.row.x0, i.s + i.row.x1, i.row.n) for i in out.list.values() if i.group != 'terrace')
            for a, b in zip(spans, spans[1:]):
                self.assertLessEqual(a[1], b[0] + .05, (h, a, b))
            for i in out.list.values():
                self.assertGreaterEqual(i.s - i.row.w / 2, 0)
                self.assertLessEqual(i.s + i.row.w / 2, length)

    def test_a_street_gets_shops_the_map_does_not_have(self):
        def share(**over):
            return sum(any(i.group in ('shop', 'annex') for i in self.wall(h=h * 7919 + 13, entry=False, **over)[0].list.values()) for h in range(200)) / 200
        busy, quiet = share(street='secondary'), share(street='residential')
        self.assertGreater(busy, .7)
        self.assertTrue(.15 < quiet < .5, quiet)
        self.assertEqual(share(), 0)
        self.assertEqual(share(street='secondary', use='school'), 0)

    def test_one_wall_has_no_two_of_a_trade(self):
        for h in range(200):
            out, _, _ = self.wall(h=h * 31, street='secondary', entry=False, style='oldtown')
            trades = [i.trade for i in out.list.values() if i.group == 'shop']
            self.assertEqual(len(trades), len(set(trades)))
            self.assertFalse(set(trades) & {'bank', 'post', 'supermarket'})

    def test_a_cafe_has_its_tables_only_where_there_is_room(self):
        def tables(clear):
            return sum(i.group == 'terrace' for h in range(200) for i in self.wall(h=h * 31, street='secondary', entry=False, clear=clear)[0].list.values())
        self.assertGreater(tables('function() return true end'), 20)
        self.assertEqual(tables('function(a, b, out) return out < 3.2 end'), 0)

    def test_the_maps_doors_come_first(self):
        out, _, t = self.wall(mapped=[9.7, 33.])
        ents = [i for i in out.list.values() if i.group == 'ent']
        self.assertEqual(len(ents), 2)
        for i, s in zip(ents, (9.7, 33.)):
            self.assertLess(abs(i.s - s), 1.7)
        self.assertEqual({k for k in out.stairs}, {3, 11})
        # another wall of a building whose doors are known has none
        out, _, _ = self.wall(known=True)
        self.assertFalse([i for i in out.list.values() if i.group == 'ent'])

    def test_a_doorway_takes_the_window_over_it_rather_than_not_be_there(self):
        low = 'function() return 22 end'
        out, _, _ = self.wall(limit=low)
        self.assertFalse([i for i in out.list.values() if i.group == 'ent'])
        out, _, _ = self.wall(limit=low, tallest='function() return 25.5 end')
        self.assertEqual(len([i for i in out.list.values() if i.group == 'ent']), 3)
        self.assertGreater(out.high[3], 22)
        self.assertEqual(len(self.wall(tallest='function() return 25.5 end')[0].high), 0)

    def test_a_shop_of_the_map_keeps_its_stretch(self):
        for h in range(60):
            out, _, _ = self.wall(h=h, street='secondary', entry=False, taken=[(12, 18)])
            for i in out.list.values():
                self.assertFalse(i.s + i.row.x0 < 17.9 and i.s + i.row.x1 > 12.1, i.row.n)
            self.assertTrue(out.covered[5])

    def test_steep_ground_or_a_road_at_the_wall_takes_nothing(self):
        out, _, _ = self.wall(ground='function(s) return 20 + s * .6 end', street='secondary')
        self.assertFalse([i for i in out.list.values() if i.group != 'foot'])
        out, _, _ = self.wall(clear='function() return false end', street='secondary')
        self.assertEqual(len(out.list), 0)
        self.assertEqual(len(out.covered), 0)

    def test_every_style_has_doors_where_it_can_stand(self):
        for region in set(self.kit.regions.values()):
            for style in self.styles:
                out, _, _ = self.wall(region=region, style=style)
                self.assertTrue([i for i in out.list.values() if i.group == 'ent'], f'{region} {style}')

    # the tile

    def build(self, buildings, way='residential', points=(), z=20, **opts):
        road = {'id': 'r', 'width': 8, 'tags': {'highway': way}, 'points': [[0, 60, z], [1000, 60, z]]}
        cells = [{'buildings': buildings, 'roads': [road], 'points': list(points),
                  'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [z] * 4}}]
        o = {'kit': True, 'country': 'ukraine', 'detail': 75, 'frontKit': True, 'propSpacing': 12, 'maxTrees': 0, 'maxGrass': 0, 'ownArt': True, **opts}
        return self.h.build(cells, o.pop('i', 0), 0, **o)[1]

    def pieces(self, manifest):
        return [i for i in manifest['items'].values() if '_hf_' in str(i['name'])]

    def groups(self, manifest):
        out = collections.Counter()
        for i in self.pieces(manifest):
            words = str(i['shape']).split('/')[-1].split('_')
            out['bal' if words[0] == 'bal' else words[1]] += 1
        return out

    def district(self, n=8):
        return [flats(f'b{k}', 20 + k % 4 * 80, 75 + k // 4 * 60) for k in range(n)]

    def test_a_district_has_its_doors_and_balconies(self):
        self.assertEqual(self.pieces(self.build(self.district(), frontKit=None)), [])
        scene = self.build(self.district(), way='secondary')
        got = self.groups(scene)
        self.assertGreaterEqual(got['ent'], 16)
        self.assertGreater(got['shop'] + got['annex'], 4)
        self.assertGreater(got['bal'], 100)
        for i in self.pieces(scene):
            self.assertTrue(i['still'] and i['prop'])
        self.assertTrue(any('col_bldg' in str(m['material']) for _, m in self.h.meshes(scene)))

    def test_a_block_on_the_edge_of_two_tiles_is_whole_once(self):
        def places(m):
            return {(str(i['shape']), round(i['pos'][1], 2), round(i['pos'][2], 2), round(i['pos'][3], 2)) for i in self.pieces(m)}
        block = [flats('edge', 470, 75)]
        a, b = places(self.build(block, way='secondary')), places(self.build(block, way='secondary', i=1))
        self.assertTrue(a and b)
        self.assertFalse(a & b)
        self.assertTrue(all(p[1] < 500 for p in a) and all(p[1] >= 500 for p in b))
        moved = places(self.build([flats('edge', 270, 75)], way='secondary'))
        self.assertGreater(len(moved), 0)

    def test_a_piece_stands_at_the_wall_facing_out(self):
        import math
        for i in self.pieces(self.build([flats('b', 100, 75)])):
            if '_ent_' not in str(i['shape']):
                continue
            x, y = i['pos'][1], i['pos'][2]
            side = -1 if abs(y - 75) < .1 else 1
            self.assertTrue(abs(y - 75) < .1 or abs(y - 87) < .1, y)
            # BeamNG turns local x to (cos, -sin): local -y is the way out
            yaw = 2 * math.atan2(i['rot'][3], i['rot'][4])
            self.assertAlmostEqual(-math.cos(yaw), side, places=5)

    def doors(self, scene):
        return [(round(i['pos'][1], 1), round(i['pos'][2], 1)) for i in self.pieces(scene) if '_ent_' in str(i['shape'])]

    def test_a_door_that_is_a_vertex_of_the_outline_gets_its_entrance(self):
        # OSM's doors are nodes of the building's own way: the straight wall comes in three pieces
        block = flats('b', 100, 75)
        block['rings'] = [[[100, 75, 20], [160, 75, 20], [160, 87, 20], [142, 87, 20], [118, 87, 20], [100, 87, 20]]]
        points = [{'id': f'd{x}', 'kind': 'entrance', 'pos': [x, 87, 20], 'tags': {'entrance': 'staircase'}} for x in (142, 118)]
        got = sorted(self.doors(self.build([block], points=points)))
        self.assertEqual(len(got), 2, got)
        for (x, y), door in zip(got, (118, 142)):
            self.assertLess(abs(y - 87), .2)
            self.assertLess(abs(x - door), 4)

    def test_the_ways_in_are_on_a_wall_one_can_walk_to(self):
        # the yard's wall stands against a taller neighbour: the house is entered from the street
        behind = flats('n', 100, 87.1, height=30)
        got = [p for p in self.doors(self.build([flats('b', 100, 75), behind], way='residential')) if p[1] < 88]
        self.assertTrue(got)
        for _, y in got:
            self.assertLess(abs(y - 75), .2)

    def test_a_yard_wall_keeps_its_plinth_between_the_doorways(self):
        scene = self.build([flats('b', 100, 75)])
        doors = [x for x, y in self.doors(scene) if abs(y - 87) < .2]
        spots = set()
        for item, mesh in self.h.meshes(scene):
            if 'pin_front' in str(mesh['material']):
                spots |= {round(v.x + item['pos'][1], 1) for v in mesh['verts'].values() if abs(v.y + item['pos'][2] - 87) < .2}
        self.assertTrue(spots, 'a bare foot of the wall')
        self.assertTrue(doors)
        for d in doors:
            self.assertFalse([x for x in spots if abs(x - d) < 1], d)

    def heights(self, scene, x0, x1, y, front):
        """z of the corners of what `front` (a material's name) draws on the wall at y between x0 and x1"""
        out = set()
        for item, mesh in self.h.meshes(scene):
            if front in str(mesh['material']):
                for v in mesh['verts'].values():
                    p = (v.x + item['pos'][1], v.y + item['pos'][2], v.z + item['pos'][3])
                    if abs(p[1] - y) < .4 and x0 < p[0] < x1:
                        out.add(round(p[2], 1))
        return out

    def test_a_wall_over_a_low_neighbour_has_its_windows(self):
        annexe = {'id': 'shop', 'height': 4, 'tags': {'building': 'yes'},
                  'rings': [[[100, 87, 20], [160, 87, 20], [160, 100, 20], [100, 100, 20]]]}
        zs = self.heights(self.build([flats('b', 100, 75), annexe], frontKit=None), 101, 159, 87, 'kit_cells')
        self.assertTrue(zs, 'a blank wall over a one-storey annexe')
        self.assertGreater(min(zs), 24)

    def test_a_higher_part_leaves_its_buildings_windows_alone(self):
        whole = flats('77', 100, 75, height=18, **{'building:levels': '6'})
        part = {'id': 'p', 'height': 21, 'tags': {'building': 'yes', 'building:part': 'yes', 'e2r_part': '1', 'e2r_of': '77', 'building:levels': '7'},
                'rings': [[[130, 75, 20], [160, 75, 20], [160, 87, 20], [130, 87, 20]]]}
        scene = self.build([whole, part], frontKit=None)
        over = [z for z in self.heights(scene, 129.9, 160.1, 75, 'e2rf_wall_')]
        self.assertFalse([z for z in over if z < 37.5], 'the part hides the windows')
        self.assertLess(max(self.heights(scene, 129.9, 160.1, 75, 'e2rf_kw_')), 41.5)
        self.assertGreater(max(self.heights(scene, 129.9, 160.1, 75, 'e2rf_kw_')), 40)

    def test_a_mapped_shop_gets_a_front_of_its_trade(self):
        point = {'id': 'p1', 'kind': 'pin', 'pos': [130, 76, 20], 'tags': {'amenity': 'cafe', 'name': 'Мрія', 'e2r_cat': 'shop_map'}}
        scene = self.build([flats('b', 100, 75)], points=[point])
        cafes = [i for i in self.pieces(scene) if '_shop_cafe' in str(i['shape'])]
        self.assertEqual(len(cafes), 1)
        self.assertLess(abs(cafes[0]['pos'][1] - 130), 6)


if __name__ == '__main__':
    unittest.main()
