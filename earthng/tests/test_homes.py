"""A house from parts (homes.lua): every style is dealt a recipe from parts that exist, a street of
houses gains its roof edges, ways in, chimneys and built-on rooms, what is built on stays clear of
the neighbours and the road, and a planet without the paints draws its houses as before."""
from pathlib import Path
import unittest

from lupa.luajit21 import LuaRuntime

import fast_style
import test_generator

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'


def load(homes=True):
    h = test_generator.GeneratorTests()
    lua = h.lua = LuaRuntime(unpack_returned_tuples=True)
    names = ('kit_cells', 'house_lib', 'kit', 'houses') + (('home_deco', 'homes') if homes else ())
    for name in names:
        lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
        lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
    h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
    return h, lua


def house(ident, x, y, length=11, depth=8, **tags):
    return {'id': ident, 'tags': {'building': 'house', **tags},
            'rings': [[[x, y, 20], [x + length, y, 20], [x + length, y + depth, 20], [x, y + depth, 20]]]}


def village(n=60, **tags):
    """n houses in rows 40 m apart, the first row along the road."""
    return [house(f'h{k}', 20 + k % 15 * 30, 80 + k // 15 * 40, **tags) for k in range(n)]


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h, cls.lua = load()
        cls.homes = cls.lua.eval("package.loaded['ge/extensions/e2r/homes']")
        cls.houses = cls.lua.eval("package.loaded['ge/extensions/e2r/houses']")

    def build(self, buildings, h=None, **opts):
        h = h or self.h
        road = {'id': 'r', 'width': 8, 'tags': {'highway': 'residential'}, 'points': [[0, 60, 20], [1000, 60, 20]]}
        cells = [{'buildings': buildings, 'roads': [road],
                  'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}]
        opts.setdefault('houseArt', True)
        opts.setdefault('ownArt', True)
        opts.setdefault('homes', True)
        opts.setdefault('homeDeco', True)
        opts.setdefault('kit', False)
        opts.setdefault('country', 'ukraine')
        opts.setdefault('detail', 75)
        return h.build(cells, 0, 0, maxTrees=0, maxGrass=0, propSpacing=0, **opts)[1]

    def materials(self, manifest, h=None):
        out = {}
        for _, mesh in (h or self.h).meshes(manifest):
            out[mesh.material] = out.get(mesh.material, 0) + len(mesh.faces) // 3
        return out

    # --- the tables ---------------------------------------------------------------------------
    def test_every_style_has_a_recipe_of_parts_that_exist(self):
        entries = set(self.homes.ENTRY.keys()) | {'none'}
        sides = {'shed', 'garage', 'gwing', 'wing', 'glass', 'carport', 'none'}
        cells = set(self.homes.CELL.keys())
        for name in self.houses.styles.keys():
            family = self.homes.FAMILY[name.split('_')[0]]
            self.assertIn(family, self.homes.RECIPES, name)
            r = self.homes.recipeOf(self.houses.styles[name])
            self.assertTrue(set(r.entries.values()) <= entries, name)
            self.assertTrue(set(r.sides.values()) <= sides, name)
            self.assertTrue(set(r.trims.values()) <= cells, name)
        for name in self.homes.STYLE.keys():
            self.assertIn(name, self.houses.styles, 'a recipe for a style that is not there')
        for trim, louvre in self.homes.LOUVRE.items():
            self.assertIn(trim, cells)
            self.assertIn(louvre, cells)
        self.assertEqual(len(set(self.homes.CELL.values())), 32)

    def test_every_generated_decoration_and_regional_door_has_a_recipe(self):
        import home_deco
        import house_art
        used = set(self.homes.AWNINGS.values()) | set(self.homes.ROOF_AERIALS.values())
        used.update({'vane', 'ladder', 'wreath', 'lantern', 'dish_mesh', 'blind_bamboo'})
        cells = set(self.homes.DECO.keys())
        for name, style in self.houses.styles.items():
            recipe = self.homes.recipeOf(style)
            for key, names in self.homes.LISTS.items():
                if key == 'stacks':
                    continue
                choices = set(recipe[names].values())
                self.assertTrue(choices <= cells, (name, key, choices - cells))
                used.update(choices)
        self.assertEqual(cells, set(home_deco.cell_names()))
        self.assertEqual(cells, used)
        doors = {door for table in self.homes.REGIONAL_DOORS.values() for door in table.values()}
        self.assertEqual(doors.intersection(needle for needle, *_ in house_art.SHEETS[house_art.REGIONAL_DOOR_SHEET][3]),
                         {needle for needle, *_ in house_art.SHEETS[house_art.REGIONAL_DOOR_SHEET][3]})

    def test_decor_is_real_only_and_old_planets_have_no_atlas_dependency(self):
        import json
        import fast_art
        name = 'e2rf_home_deco'
        for added in (False, True):
            fields = json.loads(fast_art.manifest_text(added))['fields']
            self.assertEqual([pack for pack, entries in fields.items() if name in entries], ['real'] if added else [])
            self.assertEqual(name in fast_art.planet_materials(added), added)
        mats = self.materials(self.build(village(24), country='japan', homeDeco=False))
        self.assertIn('e2rf_home_trim', mats)
        self.assertNotIn(name, mats)
        self.assertNotIn(name, self.materials(self.build(village(24), country='japan', realStyle=False)))

    def test_regional_parts_reach_the_tile_mesh(self):
        locations = {'us': ('gwing', 'bay'), 'japan': ('pot', 'aerial'), 'spain': ('slab_balcony', 'roofwash'),
                     'india': ('head', 'grille'), 'sweden': ('ladder', 'yard_deco'), 'australia': ('lace', 'rain_tank')}
        for country, expected in locations.items():
            with self.subTest(country=country):
                report = self.lua.table()
                group = village(88, **{'building:levels': '2'})
                for building in group[::2]:
                    building['tags'].update({'building:levels': '1', 'roof:shape': 'flat'})
                manifest = self.build(group, country=country, homeReport=report)
                parts = dict(report.parts)
                for part in expected:
                    self.assertGreater(parts.get(part, 0), 0, parts)
                self.assertGreater(self.materials(manifest).get('e2rf_home_deco', 0), 0)

    def test_the_paint_atlas_is_a_material_of_the_planet(self):
        self.assertIn(self.homes.KIND, fast_style.KINDS)
        self.assertTrue(fast_style.EXTRA[self.homes.KIND]['doubleSided'])

    def test_a_recipe_is_the_same_for_the_same_house(self):
        style = self.houses.styles.ua_brick
        a, b = self.homes.recipe(style, 12345, 75), self.homes.recipe(style, 12345, 75)
        for key in ('entry', 'side', 'trim', 'dormer', 'flue', 'gas', 'shutters'):
            self.assertEqual(a[key], b[key])
        self.assertIsNone(self.homes.recipe(style, 12345, 30))
        # the walls' dress is for the higher qualities
        self.assertFalse(self.homes.recipe(style, 12345, 45).dressy)

    # --- the build ----------------------------------------------------------------------------
    def test_a_village_gains_its_parts(self):
        report = self.lua.table()
        # (a village of khatas: Ukraine's own list has newer houses, some with a flat roof and no stack)
        plain = self.materials(self.build(village(), homes=False, country='belarus'))
        mats = self.materials(self.build(village(), homeReport=report, country='belarus'))
        self.assertEqual(report.houses, 60)
        parts = dict(report.parts)
        self.assertEqual(parts.get('edge'), 60)
        # a street of khatas: verandas, porches and canopies, sheds, stacks and flues
        entries = dict(report.entries)
        self.assertGreaterEqual(len(entries), 3, entries)
        self.assertGreater(parts.get('veranda', 0) + parts.get('gable', 0) + parts.get('canopy', 0) + parts.get('stoop', 0), 40, parts)
        self.assertGreater(parts.get('stack', 0) + parts.get('flue', 0), 40, parts)
        self.assertGreater(parts.get('shed', 0) + parts.get('garage', 0), 5, parts)
        self.assertGreater(mats.get('e2rf_home_trim', 0), 60 * 12)
        self.assertNotIn('e2rf_home_trim', plain)
        # a house costs a few hundred triangles more, not thousands
        extra = (sum(mats.values()) - sum(plain.values())) / 60
        self.assertGreater(extra, 40)
        self.assertLess(extra, 420, extra)
        known = set(fast_style.KINDS) | self.library('belarus')
        for material in mats:
            if not material.startswith('e2rf_col_'):
                self.assertIn(material[5:], known, material)

    def library(self, country='ukraine'):
        import house_art
        import own_art
        if not (own_art.ready() and house_art.ready()):
            return {m[5:] for m in self.materials(self.build(village(), country=country))}
        return set(house_art.wall_kinds()) | set(house_art.roof_kinds())

    def test_every_region_builds(self):
        for country in ('ukraine', 'us', 'great-britain', 'japan', 'germany', 'spain', 'india', 'australia', 'sweden', 'egypt',
                        'brazil', 'china', 'indonesia', 'kenya', 'switzerland', 'france', 'kazakhstan'):
            report = self.lua.table()
            self.build(village(30), country=country, homeReport=report)
            self.assertEqual(report.houses, 30, country)
            self.assertEqual(dict(report.parts).get('edge', 0) + dict(report.parts).get('flat', 0) > 0, True, country)

    def test_parts_keep_clear_of_the_neighbour_and_the_road(self):
        # two rows of houses a metre apart, and a row whose wall stands at the road's edge
        tight = [house(f't{k}', 20 + k * 12, 100, 11, 8) for k in range(12)]
        report = self.lua.table()
        manifest = self.build(tight, homeReport=report)
        # nothing is built on between two houses a metre apart: every drawn point of the paint
        # atlas and the walls stays out of the gaps' middle strip, at ground height
        for kind in ('e2rf_home_trim',):
            for tri in self.h.triangles(manifest, kind):
                for p in tri:
                    if p[2] < 22.3 and 101 < p[1] < 107:
                        gap = (p[0] - 20) % 12
                        self.assertFalse(11.35 < gap < 11.65, p)
        by_road = [house(f'r{k}', 20 + k * 30, 64.3, 11, 8) for k in range(10)]
        manifest = self.build(by_road)
        for tri in self.h.triangles(manifest, 'e2rf_home_trim'):
            for p in tri:
                if p[2] < 22:
                    self.assertGreater(p[1], 64.0, p)

    def test_low_detail_and_far_tiles_draw_no_parts(self):
        self.assertNotIn('e2rf_home_trim', self.materials(self.build(village(20), detail=30)))
        far = self.h.build([{'buildings': village(20), 'roads': [],
                            'terrain': {'rect': [0, 0, 1000, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}], 0, 0,
                           maxTrees=0, maxGrass=0, propSpacing=0, far=True, houseArt=True, ownArt=True, homes=True, country='ukraine')
        self.assertNotIn('e2rf_home_trim', self.materials(far[2]))

    def test_without_the_module_houses_are_as_before(self):
        h, lua = load(homes=False)
        report = lua.table()
        mats = self.materials(self.build(village(20), h=h, homeReport=report), h)
        self.assertNotIn('e2rf_home_trim', mats)
        self.assertIsNone(report.houses)

    def test_a_carport_parks_a_car(self):
        report = self.lua.table()
        manifest = self.build(village(60), country='japan', homeReport=report)
        if dict(report.parts).get('carport'):
            self.assertTrue(manifest.parking is not None and len(manifest.parking) > 0)

    def test_the_build_is_the_same_twice(self):
        a = self.materials(self.build(village(30)))
        b = self.materials(self.build(village(30)))
        self.assertEqual(a, b)


if __name__ == '__main__':
    unittest.main()
