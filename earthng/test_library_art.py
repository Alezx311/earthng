"""Generated tables and the real tile generator must agree on the library's materials."""
import unittest

from lupa.luajit21 import LuaRuntime

import facade_art
import fast_tone
import fence_art
import plant_art
import sign_art
import test_biome
import test_generator
import test_kit
import wall_art


class LibraryTests(unittest.TestCase):
    def test_cell_tables_match_the_selected_photographs(self):
        for name, module in (('facade', facade_art), ('wall', wall_art), ('fence', fence_art),
                             ('sign', sign_art), ('plant', plant_art)):
            with self.subTest(name=name):
                actual = (test_kit.LUA / (name + '_lib.lua')).read_text(encoding='utf8')
                self.assertTrue(actual == module.lua_text(), name + ' table is out of date')

    def test_tone_includes_new_surfaces_and_spares_signs(self):
        for kind, group in (('kw_bitumen', 'roof'), ('roof_l_bitumen', 'roof'), ('hw_l_brick_red_brit', 'wall'),
                            ('kw_plaster', 'wall'), ('pave_plate', 'pave'), ('sign_display', None)):
            self.assertEqual(fast_tone.klass(kind), group, kind)

    def setUp(self):
        h = self.h = test_generator.GeneratorTests()
        lua = h.lua = LuaRuntime(unpack_returned_tuples=True)
        lua.globals().artPath = (test_kit.LUA.parents[2] / '?.lua').as_posix()
        lua.execute("package.path=artPath..';'..package.path; FS={fileExists=function(self,path) "
                    "return path:find('/fast%-art/')~=nil end}")
        h.generator = lua.execute((test_kit.LUA / 'generator.lua').read_text(encoding='utf8'))

    def town(self, country, style, **options):
        road = dict(id='r', width=8, tags={'highway': 'residential'}, points=[[0, 80, 20], [1000, 80, 20]])
        blocks = [test_kit.block(ident='b' + str(i), x=50 + 75*i) for i in range(5)]
        shops = [dict(id=f's{k}', kind='pin', pos=[53 + k*6, 101, 20],
                      tags={'e2r_cat': 'shop_map', 'shop': 'bakery', 'name': f'Shop {k}'}) for k in range(9)]
        fence = dict(id='f', kind='fence', tags={'barrier': 'fence', 'fence_type': 'railing'},
                     points=[[110, 155, 20], [450, 155, 20]])
        garden = dict(id='a', kind='residential', tags={'landuse': 'allotments'},
                      rings=[[[50, 160], [200, 160], [200, 240], [50, 240]]])
        cells = [dict(buildings=blocks, roads=[road], points=shops, lines=[fence], areas=[garden],
                      terrain=dict(rect=[0, 0, 1000, 500], nx=2, ny=2, heights=[20]*4))]
        layers = self.h.build(cells, 0, 0, maxTrees=0, maxGrass=80, propSpacing=12, kit=True,
                              detail=80, kitStyle=style, country=country, pinArt=True, **options)
        return sorted(mesh.material[5:] for _, mesh in self.h.meshes(layers[1]))

    def test_region_with_a_live_climate_uses_the_matching_plant_family(self):
        self.h.lua.eval('require')('ge/extensions/e2r/biome').present = True
        for cls, family in ((8, 'south'), (15, 'eeu')):
            with self.subTest(cls=cls):
                materials = self.town('ukraine', 'panel', geo=test_biome.GEO, climate={'class': cls})
                self.assertIn('plant_lib_' + family, set(materials))

    def test_region_and_style_can_change_on_the_same_worker(self):
        first = self.town('ukraine', 'panel')
        self.assertIn('plant_lib_eeu', first)
        self.assertIn('sign_mural', first)
        for country, style, family in (('ukraine', 'panel', 'eeu'), ('united-kingdom', 'british', 'brit'),
                                       ('us', 'american', 'usa')):
            materials = set(self.town(country, style))
            expected = {'kit_lib_' + family, 'kit_lit_' + family, 'sign_body', 'sign_display', 'fence_lib'}
            self.assertFalse(expected - materials, expected - materials)
            self.assertTrue(any(k.startswith('hw_l_') for k in materials))
        distinct = ('hw_l_', 'kit_lib_', 'kit_lit_', 'fence_lib', 'plant_lib_', 'sign_body', 'sign_display',
                    'sign_mural', 'roof_l_')
        other = self.town('ukraine', 'panel', realStyle=False)
        self.assertFalse([m for m in other if m.startswith(distinct)][:10])
        self.assertEqual(first, self.town('ukraine', 'panel'))
