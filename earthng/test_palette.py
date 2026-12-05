"""The land's colours by place: earthng/palette.py and mod/lua/ge/extensions/e2r/palette.lua (its pure
parts; the game side is seen in the dev session). Needs lupa and Pillow."""
import io
import json
import sys
import unittest
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import palette  # noqa: E402

try:
    from lupa.luajit21 import LuaRuntime
except ImportError:
    LuaRuntime = None

MOD = HERE.parent / 'mod/lua'


def load():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(f"package.path = '{MOD.as_posix()}/?.lua;' .. package.path")
    return lua, lua.eval("require('ge/extensions/e2r/palette')")


class PalettePyTests(unittest.TestCase):
    def test_the_generated_library_is_the_regions_file(self):
        regions = json.loads(palette.REGIONS.read_text(encoding='utf8'))
        self.assertEqual(palette.LUA.read_text(encoding='utf8'), palette.lua_text(regions))

    def test_the_base_place_keeps_its_own_colours(self):
        regions = json.loads(palette.REGIONS.read_text(encoding='utf8'))
        base = regions['places'][regions['base']]
        own, made = palette.base_palette(base), palette.palette_of(base, base)
        for key, c in made.items():
            self.assertLessEqual(max(abs(a - b) for a, b in zip(c, own[key])), 1, key)

    def test_a_desert_is_tan_not_salmon(self):
        regions = json.loads(palette.REGIONS.read_text(encoding='utf8'))
        base = regions['places'][regions['base']]
        reno = palette.palette_of(regions['places']['us-nv-reno'], base)
        r, g, b = reno['dry']
        # straw to tan: red over green over blue, and not far apart (the salmon was 1.5 red to green)
        self.assertGreater(r, g)
        self.assertGreater(g, b)
        self.assertLess(r / g, 1.25)

    def test_srgb_round_trip_and_unsaturate(self):
        for v in (0, 12, 128, 255):
            self.assertEqual(palette.enc(palette.lin(v)), v)
        grey = palette.unsaturate([90, 90, 90])
        self.assertEqual([round(v) for v in grey], [90, 90, 90])
        a = palette.unsaturate([60, 120, 40])
        self.assertLess(max(a) - min(a), 80)


@unittest.skipIf(LuaRuntime is None, 'needs lupa')
class PaletteLuaTests(unittest.TestCase):
    def setUp(self):
        self.lua, self.P = load()

    def test_a_reference_place_is_its_own_palette(self):
        lib = self.P.LIB
        place = lib.places[1]
        pal, label = self.P.at(place.lon, place.lat, self.lua.table_from({'class': place['class'], 'group': place.group}))
        self.assertEqual(label.split('+')[0], place.id)
        self.assertLessEqual(self.P.distance(pal, place.colours), 6)

    def test_nowhere_near_falls_back_by_class_then_group_then_base(self):
        lib = self.P.LIB
        any_place = lib.places[1]
        far = (-150.0, -75.0)           # the Southern Ocean: nothing within reach
        _, label = self.P.at(*far, self.lua.table_from({'class': any_place['class'], 'group': 'zzz'}))
        self.assertEqual(label, f"class:{any_place['class']}")
        _, label = self.P.at(*far, self.lua.table_from({'class': 999, 'group': any_place.group}))
        self.assertEqual(label, f'group:{any_place.group}')
        pal, label = self.P.at(*far, self.lua.table_from({'class': 999, 'group': 'zzz'}))
        self.assertEqual(label, 'base')
        self.assertEqual(self.P.distance(pal, lib.base), 0)

    def test_the_base_has_unit_gains_and_the_layers_their_planet_colours(self):
        base = self.P.LIB.base
        for key in ('grass', 'crop', 'forest', 'sand'):
            g = self.P.gainOf(base, key, base)
            self.assertEqual([round(g[i], 6) for i in (1, 2, 3)], [1, 1, 1], key)
        ones = self.lua.table_from({k: self.lua.table_from([1, 1, 1]) for k in self.P.KEYS.values()})
        colours = self.P.layerColours(ones)
        layers = self.P.LIB.layers
        for name in ('e2rLandGrass', 'e2rLandForest', 'e2rLandPine', 'e2rLandSand'):
            self.assertEqual(list(colours[name].values()), list(layers[name].values()), name)

    def test_a_palette_drifts_toward_another_by_steps(self):
        a = self.P.LIB.places[1].colours
        b = self.P.LIB.places[2].colours
        d = self.P.distance(a, b)
        step = self.P.toward(a, b, 5)
        if d > 5:
            self.assertLessEqual(self.P.distance(a, step), 6)
            self.assertLess(self.P.distance(step, b), d)
        self.assertEqual(self.P.distance(self.P.toward(a, b, 1000), b), 0)

    def test_materials_by_name_and_factors(self):
        key = self.P.keyOf
        self.assertEqual(key('e2rfar_tex_12_7'), 'farmap')
        self.assertEqual(key('e2rTurf_m_grass_green_short_01'), 'blades')
        self.assertEqual(key('e2rf_cut_dry3'), 'dry')
        self.assertEqual(key('e2rf_trodden'), 'soil')     # a footpath's earth is the place's soil
        self.assertIsNone(key('m_tree_oak'))
        self.assertEqual(self.P.scaled('1 1 1 0.5', self.lua.table_from([1, 1, 1])), '1.0000 1.0000 1.0000 0.5')
        # half the light is 0.7354 as the engine reads a factor
        self.assertEqual(self.P.scaled('1 1 1 1', self.lua.table_from([.5, .5, .5])).split()[0], '0.7354')

    def test_a_layers_map_is_a_png_of_its_colour(self):
        # the PNG's bytes as numbers (lupa would read the string as UTF-8)
        png = self.lua.eval('function(P, c, n) local s, t = P.flatPng(c, n), {} '
                            'for i = 1, #s do t[i] = s:byte(i) end return t end')
        raw = bytes(png(self.P, self.lua.table_from([58, 54, 38]), 16).values())
        img = Image.open(io.BytesIO(raw))
        img.load()
        self.assertEqual(img.size, (16, 16))
        self.assertEqual({c for _, c in img.convert('RGB').getcolors()}, {(58, 54, 38)})


if __name__ == '__main__':
    unittest.main()
