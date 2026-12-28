"""A pack of a part of a country looks like the country (origin.lua): every extract of Geofabrik's
index gets its country's houses, signs and side of the road, and neighbours do not differ."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'tools'))

import looks  # noqa: E402
import origin_lua  # noqa: E402
import test_housekit  # noqa: E402
from lupa.luajit21 import LuaRuntime  # noqa: E402

ROOT = HERE.parent
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
INDEX = ROOT / 'data/geofabrik/index-v1.json'
E = 'ge/extensions/e2r/'


class OriginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        cls.mod = {}
        for name in ('origin', 'housekit_lib', 'housekit', 'kit_cells', 'house_lib', 'kit', 'houses', 'signstyle', 'generator'):
            lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            cls.mod[name] = lua.execute(f"local m = assert(loadstring(source, '{name}'))() package.loaded['{E}{name}'] = m return m")
        cls.parts = {k: v.split() for k, v in cls.mod['origin'].PARTS.items()}

    def of(self, place):
        return self.mod['origin'].of(place)

    def test_a_part_names_its_country(self):
        for part, country in {'kanto': 'japan', 'noord-holland': 'netherlands', 'alsace': 'france', 'ontario': 'canada',
                              'western-zone': 'india', 'rutland': 'england', 'crimean-fed-district': 'ukraine'}.items():
            self.assertEqual(self.of(part), country)
        for whole in ('japan', 'us-utah', 'scotland', 'south-africa', 'georgia', 'live', 'spot-probe-kyiv', 'kyiv-oblast'):
            self.assertEqual(self.of(whole), whole)
        self.assertIsNone(self.of(None))

    def test_every_part_has_its_countrys_houses_and_signs(self):
        kit, houses, signs = self.mod['housekit'], self.mod['houses'], self.mod['signstyle']
        for country, parts in self.parts.items():
            block = self.mod['generator'].blockOf(country)
            for part in parts:
                self.assertTrue(kit.region(block or 'latin', self.of(part)), part)
                self.assertTrue(houses.region(block or 'latin', self.of(part)), part)
                self.assertEqual(signs.country(part), signs.country(country), part)
        any_of = lambda place: kit.region('x', self.of(place))['any']     # noqa: E731
        self.assertEqual(any_of('hokkaido'), any_of('japan'))
        self.assertEqual(any_of('utrecht'), any_of('netherlands'))
        self.assertEqual(any_of('south-africa-and-lesotho'), any_of('south-africa'))

    def test_the_side_of_the_road_is_the_countrys(self):
        left = self.mod['generator'].keepsLeft
        for country, parts in self.parts.items():
            if country in ('england', 'united-kingdom'):    # by their look
                continue
            for part in parts:
                want = country in ('japan', 'india', 'australia', 'indonesia') or part in ('hong-kong', 'macau')
                self.assertEqual(left(part), want, part)
        for place in ('us-indiana', 'us-new-jersey', 'american-oceania', 'kyiv-oblast', 'france'):
            self.assertFalse(left(place), place)
        for place in ('us-us-virgin-islands', 'guyana', 'east-timor', 'thailand'):
            self.assertTrue(left(place), place)

    def test_a_country_without_signs_of_its_own_is_not_a_neighbour(self):
        signs = self.mod['signstyle']
        self.assertEqual(signs.country('lorraine', 48.7, 6.2), 'FR')         # the box of Germany
        self.assertEqual(signs.country('xinjiang', 43, 87), 'CN')            # the box of Russia
        self.assertEqual(signs.country('spot-somewhere', 50.45, 30.5), 'UA')  # a spot: by the box
        self.assertEqual(signs.family('bolivia', None, -17, -65)[0].warn, 'diamond')

    def test_a_part_far_from_its_country_looks_like_where_it_lies(self):
        for place, block in self.mod['origin'].BLOCKS.items():
            self.assertEqual(looks.recommended(place, {})['block'], block)
            look = self.lua.table_from({'block': 'western', 'asphalt': 'smooth'})
            got = self.mod['origin'].look(place, look)
            self.assertEqual((got.block, got.asphalt, look.block), (block, 'smooth', 'western'))

    @unittest.skipUnless(INDEX.is_file(), 'no Geofabrik index')
    def test_every_extract_of_the_index(self):
        index = json.loads(INDEX.read_text(encoding='utf8'))
        self.assertEqual((LUA / 'origin.lua').read_text(encoding='utf8'), origin_lua.source(*origin_lua.tables(index)))
        by_id = {f['properties']['id']: f['properties'] for f in index['features']}
        for place, props in by_id.items():
            if place in origin_lua.CONTINENTS or place == 'antarctica':
                continue
            block, name = looks.recommended(place, by_id)['block'], origin_lua.slug(place)
            self.assertTrue(self.mod['housekit'].region(block, self.of(name)), place)
            self.assertTrue(self.mod['houses'].region(block, self.of(name)), place)


class PackTests(unittest.TestCase):
    """A tile of a part of a country is built as the country's."""

    def test_the_generator_takes_the_countrys_lists(self):
        h, lua = test_housekit.load()
        lua.globals().source = (LUA / 'origin.lua').read_text(encoding='utf8')
        lua.execute(f"package.loaded['{E}origin'] = assert(loadstring(source, 'origin'))()")
        h.generator, seen = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8')), []
        real = lua.eval("package.loaded['ge/extensions/e2r/houses']")
        region = real.region
        real.region = lambda block, country: (seen.append((block, country)), region(block, country))[1]
        for place, block in (('kanto', 'east-asia'), ('noord-holland', 'western'), ('kyiv-oblast', 'postsoviet')):
            h.build([], 0, 0, maxTrees=0, maxGrass=0, country=place, look={'block': block}, houseArt=True)
        self.assertIn(('east-asia', 'japan'), seen)
        self.assertIn(('western', 'netherlands'), seen)
        self.assertIn(('postsoviet', 'kyiv-oblast'), seen)


if __name__ == '__main__':
    unittest.main()
