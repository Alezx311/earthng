"""A house from parts (homes.lua): every style is dealt a recipe from parts that exist, a street of
houses gains its roof edges, ways in, chimneys and built-on rooms, what is built on stays clear of
the neighbours and the road, and a planet without the paints draws its houses as before."""
import math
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

    # --- a roof for a house with wings ------------------------------------------------------
    WINGS = {'L': [(0, 0), (14, 0), (14, 8), (6, 8), (6, 13), (0, 13)],
             'L from the gable': [(0, 0), (10, 0), (10, 3), (16, 3), (16, 8), (0, 8)],
             'T': [(0, 0), (15, 0), (15, 8), (10, 8), (10, 12), (4, 12), (4, 8), (0, 8)],
             'U': [(0, 0), (18, 0), (18, 11), (13, 11), (13, 7), (5, 7), (5, 11), (0, 11)],
             'H': [(0, 0), (6, 0), (6, 4), (11, 4), (11, 0), (17, 0), (17, 12), (11, 12), (11, 9), (6, 9), (6, 12), (0, 12)],
             'Z': [(0, 0), (9, 0), (9, 5), (15, 5), (15, 12), (5, 12), (5, 7), (0, 7)]}

    def outline(self, points, turn=.35, **tags):
        c, s = math.cos(turn), math.sin(turn)
        return {'id': 'w', 'tags': {'building': 'house', 'height': '5', **tags}, 'height': 5,
                'rings': [[[100 + x * c - y * s, 100 + x * s + y * c, 20] for x, y in points]]}

    def roof(self, points, turn=.35, opts=None, **tags):
        """The highest roof over a point of the outline's own frame (nil where there is none), and its faces."""
        manifest = self.build([self.outline(points, turn, **tags)], **{'homes': False, **(opts or {})})
        c, s = math.cos(turn), math.sin(turn)
        faces = []
        for _, mesh in self.h.meshes(manifest):
            if str(mesh.material).startswith('e2rf_roof'):
                for triangle in self.h.triangles(manifest, mesh.material):
                    faces.append([((x - 100) * c + (y - 100) * s, -(x - 100) * s + (y - 100) * c, z) for x, y, z in triangle])
                break

        def over(x, y):
            best = None
            for a, b, d in faces:
                area = (b[0] - a[0]) * (d[1] - a[1]) - (d[0] - a[0]) * (b[1] - a[1])
                if abs(area) < 1e-9:
                    continue
                u = ((x - a[0]) * (d[1] - a[1]) - (d[0] - a[0]) * (y - a[1])) / area
                v = ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / area
                if u >= -1e-6 and v >= -1e-6 and u + v <= 1 + 1e-6:
                    z = a[2] + u * (b[2] - a[2]) + v * (d[2] - a[2])
                    best = z if best is None else max(best, z)
            return best
        return over, faces

    @staticmethod
    def inside(points, x, y):
        odd = False
        for k, a in enumerate(points):
            b = points[k - 1]
            if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                odd = not odd
        return odd

    def test_a_house_with_wings_is_all_under_a_pitched_roof_and_its_yard_is_not(self):
        for name, points in self.WINGS.items():
            for shape in ('gabled', 'hipped'):
                with self.subTest(outline=name, shape=shape):
                    over, faces = self.roof(points, **{'roof:shape': shape})
                    yard = 0
                    for i in range(-4, 38):
                        for j in range(-4, 28):
                            x, y = i / 2 + .23, j / 2 + .23
                            z = over(x, y)
                            if self.inside(points, x, y):
                                self.assertIsNotNone(z, (x, y))
                                self.assertGreater(z, 25)          # above the walls' top, all of it
                            elif not any(self.inside(points, x + a, y + b) for a in (-.6, 0, .6) for b in (-.6, 0, .6)):
                                self.assertIsNone(z, (x, y))       # farther out than the eaves
                                yard += 1
                    self.assertGreater(yard, 10)
                    # no face lies flat
                    for a, b, d in faces:
                        self.assertGreater(max(p[2] for p in (a, b, d)) - min(p[2] for p in (a, b, d)), .1)

    def test_a_wing_meets_the_house_in_a_valley_and_stays_under_its_ridge(self):
        over, faces = self.roof(self.WINGS['L'], **{'roof:shape': 'gabled', 'roof:height': '3'})
        self.assertAlmostEqual(over(10, 4), 28, places=2)       # the house's ridge, half of 8 m in
        self.assertAlmostEqual(over(3, 11), 25 + 3 * 3 / 4, places=2)      # the wing's, 6 m wide at the same pitch
        self.assertAlmostEqual(max(p[2] for f in faces for p in f), 28, places=2)
        # up the valley from the inner corner both roofs are one height, and off it the higher one shows
        for step in (.5, 1, 2):
            self.assertAlmostEqual(over(6 - step, 8 - step), 25 + step * 3 / 4, places=2)
        # a wing broader than the house has no higher ridge
        broad = [(0, 0), (16, 0), (16, 6), (12, 6), (12, 10), (2, 10), (2, 6), (0, 6)]
        _, faces = self.roof(broad, **{'roof:shape': 'gabled', 'roof:height': '3'})
        self.assertLess(max(p[2] for f in faces for p in f), 28.01)

    def test_two_roof_faces_of_a_house_never_lie_in_one_plane_over_the_same_ground(self):
        for name, points in self.WINGS.items():
            for shape in ('gabled', 'hipped'):
                with self.subTest(outline=name, shape=shape):
                    _, faces = self.roof(points, turn=0, **{'roof:shape': shape})
                    planes = []
                    for a, b, d in faces:
                        area = (b[0] - a[0]) * (d[1] - a[1]) - (d[0] - a[0]) * (b[1] - a[1])
                        if abs(area) < .05:
                            continue
                        gx = ((b[2] - a[2]) * (d[1] - a[1]) - (d[2] - a[2]) * (b[1] - a[1])) / area
                        gy = ((b[0] - a[0]) * (d[2] - a[2]) - (d[0] - a[0]) * (b[2] - a[2])) / area
                        planes.append((gx, gy, a[2] - gx * a[0] - gy * a[1], (a, b, d)))
                    for k, (gx, gy, z0, face) in enumerate(planes):
                        for hx, hy, y0, other in planes[:k]:
                            if abs(gx - hx) + abs(gy - hy) < 1e-4 and abs(z0 - y0) < 1e-3:
                                x = sum(p[0] for p in face) / 3
                                y = sum(p[1] for p in face) / 3
                                self.assertFalse(self.inside(other, x, y), (face, other))

    def test_a_round_house_and_the_old_style_keep_their_flat_roof(self):
        tank = [(6 + 6 * math.cos(k * math.pi / 8), 6 + 6 * math.sin(k * math.pi / 8)) for k in range(16)]
        flat = lambda faces: all(abs(p[2] - f[0][2]) < 1e-6 for f in faces for p in f)
        self.assertTrue(flat(self.roof(tank)[1]))
        self.assertFalse(flat(self.roof(self.WINGS['L'], **{'roof:shape': 'gabled'})[1]))
        self.assertTrue(flat(self.roof(self.WINGS['L'], opts={'wingRoofs': False}, **{'roof:shape': 'gabled'})[1]))
        self.assertTrue(flat(self.roof(self.WINGS['L'], opts={'realStyle': False}, **{'roof:shape': 'gabled'})[1]))

    def test_houses_of_one_rectangle_are_as_they_were(self):
        self.assertEqual(self.materials(self.build(village(60))), self.materials(self.build(village(60), wingRoofs=False)))

    def test_the_parts_of_a_house_with_wings_leave_the_wings_alone(self):
        report = self.lua.table()
        group = []
        for k in range(60):
            b = self.outline(self.WINGS['T'], 0, **{'roof:shape': 'gabled'})
            b['id'] = f'w{k}'
            b['rings'] = [[[x - 100 + 20 + k % 15 * 30, y - 100 + 80 + k // 15 * 40, z] for x, y, z in b['rings'][0]]]
            group.append(b)
        self.build(group, country='us', homeReport=report)
        parts = dict(report.parts)
        self.assertEqual(parts.get('edge'), 60, parts)
        self.assertTrue(parts.get('stack', 0) + parts.get('flue', 0) + parts.get('endstack', 0), parts)

    def test_the_build_is_the_same_twice(self):
        a = self.materials(self.build(village(30)))
        b = self.materials(self.build(village(30)))
        self.assertEqual(a, b)


if __name__ == '__main__':
    unittest.main()
