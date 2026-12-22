"""The land's colours by place: earthng/palette.py and mod/lua/ge/extensions/e2r/palette.lua (its pure
parts; the game side is seen in the dev session). Needs lupa and Pillow."""
import io
import json
import sys
import unittest
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parents[1]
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

    def test_stock_plants_take_a_share_of_the_leaf_tone(self):
        # 21.12: Flora's cut-outs were toned and the game's own tufts, bushes and beeches beside
        # them stood in the stock yellow-green
        P = self.P
        leaves = self.lua.table_from([.82, .71, .96])
        whole = list(P.stockGain(leaves, 1).values())
        half = list(P.stockGain(leaves, .5).values())
        none = list(P.stockGain(leaves, 0).values())
        self.assertEqual([round(v, 3) for v in whole], [.82, .71, .96])
        self.assertEqual([round(v, 3) for v in half], [.91, .855, .98])
        self.assertEqual(none, [1, 1, 1])
        stock = dict(P.STOCK)
        for name in ('m_grass_green_short_01', 'm_grass_green_long_01', 'beech_leaves', 'generibush_leaves',
                     'm_oak_leaves_01', 'forest_vegetation'):
            self.assertIn(name, stock)
        self.assertTrue(all(0 < v <= 1 for v in stock.values()))
        # no bark, trunk or branch among them, and none of the mod's own (those go by M.MESH)
        self.assertFalse([n for n in stock if 'bark' in n.lower() or 'trunk' in n or 'branch' in n or n.startswith('e2r')])
        self.assertFalse([n for n in stock if P.keyOf(n)])

    def test_floras_solid_greens_are_calmed(self):
        P = self.P
        self.assertTrue(P.leafy('0.35 0.44 0 1'))            # maize
        self.assertTrue(P.leafy('0.4157 0.5412 0.2706 1'))
        self.assertFalse(P.leafy('1 1 1 1'))                 # a textured part: its map is its colour
        self.assertFalse(P.leafy('0.45 0.36 0.25 1'))        # a stem's brown
        self.assertFalse(P.leafy(''))

        def sat(text):
            c = [float(v) for v in text.split()[:3]]
            return (max(c) - min(c)) / max(c)

        def lum(text):
            c = [palette.lin(float(v) * 255) for v in text.split()[:3]]
            return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]

        for raw in ('0.35 0.44 0 1', '0.24 0.47 0.03 1', '0.31 0.48 0.18 1'):
            calm = P.calmed(raw)
            self.assertLessEqual(sat(calm), .5 + 1e-3, raw)
            self.assertGreater(sat(calm), .45, raw)
            self.assertAlmostEqual(lum(calm), lum(raw), delta=lum(raw) * .03, msg=raw)
            c = [float(v) for v in calm.split()]
            self.assertGreater(c[1], c[0]); self.assertGreater(c[0], c[2])    # still a green
            self.assertEqual(c[3], 1)
        # a calm colour is left as it is
        self.assertEqual(P.calmed('0.35 0.42 0.21 1'), '0.35 0.42 0.21 1')
        self.assertTrue(self.lua.eval('function(P, name) return name:find(P.SOLID.name) ~= nil end')(P, 'e2rfl_corn_bark_4910a9'))
        self.assertFalse(self.lua.eval('function(P, name) return name:find(P.SOLID.name) ~= nil end')(P, 'e2rfl_corn_leaves_4910a9'))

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

    def test_rock_under_a_humid_sky_is_dark_grey_not_the_soils_tan(self):
        # (17.12, the recipe of photo 07) the palettes' rock is the bare soil Sentinel-2 measures:
        # Glen Coe's faces were pale paint where the photo's are a grey of about 80
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        for pid, dark in (('gb-scotland', True), ('au-outback', False)):
            place = by[pid]
            pal, _ = self.P.at(place.lon, place.lat, self.lua.table_from({'class': place['class'], 'group': place.group}))
            rock, soil = [pal.rock[k] for k in (1, 2, 3)], [pal.soil[k] for k in (1, 2, 3)]
            if dark:
                self.assertLess(sum(rock) / 3, .7 * sum(soil) / 3, (pid, rock, soil))
                self.assertLess(max(rock) - min(rock), max(soil) - min(soil), (pid, rock, soil))
            else:
                self.assertEqual(rock, soil, pid)

    def test_dry_grass_under_a_humid_sky_is_olive_between_straw_and_green(self):
        # (17.12, the recipe of photo 07) the dry layer's straw lay in blots on Glen Coe's green;
        # in the photo the moor is green with olive tints. Under a humid sky the dry layer's colour
        # goes most of the way to the grass layer's; a dry climate's stays its own.
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        def layers(pid, humid):
            place = by[pid]
            cls = place['class'] if humid else None
            pal, _ = self.P.at(place.lon, place.lat, self.lua.table_from({'class': cls, 'group': place.group}))
            g = self.lua.eval('function(P, pal) local g = {} for _, k in ipairs(P.KEYS) do g[k] = P.gainOf(pal, k) end return P.layerColours(g) end')(self.P, pal)
            return [g.e2rLandDry[k] for k in (1, 2, 3)], [g.e2rLandGrass[k] for k in (1, 2, 3)]
        dry0, grass0 = layers('gb-scotland', False)
        dry1, grass1 = layers('gb-scotland', True)
        self.assertEqual(grass0, grass1)
        gap0 = sum(abs(a - b) for a, b in zip(dry0, grass0))
        gap1 = sum(abs(a - b) for a, b in zip(dry1, grass1))
        self.assertLess(gap1, .35 * gap0, (dry0, dry1, grass1))
        self.assertGreater(gap1, .1 * gap0, (dry0, dry1, grass1))
        # a dry climate keeps its straw
        self.assertEqual(layers('au-outback', False), layers('au-outback', True))

    def test_stony_ground_under_a_humid_sky_is_grey_like_its_rock(self):
        # (17.12, Glen Coe) the rocky layer had the soil's light brown and lay as a tan rim round
        # the crag's dark grey; under a humid sky it goes most of the way to the rock layer's
        # colour, the bare soil stays brown, and a dry climate keeps its stony ground as it was.
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        def layers(pid, humid):
            place = by[pid]
            cls = place['class'] if humid else None
            pal, _ = self.P.at(place.lon, place.lat, self.lua.table_from({'class': cls, 'group': place.group}))
            g = self.lua.eval('function(P, pal) local g = {} for _, k in ipairs(P.KEYS) do g[k] = P.gainOf(pal, k) end return P.layerColours(g) end')(self.P, pal)
            return {n: [g[n][k] for k in (1, 2, 3)] for n in ('e2rLandRocky', 'e2rLandRock', 'e2rLandNone')}
        dry, wet = layers('gb-scotland', False), layers('gb-scotland', True)
        # the gap to the humid rock: of the soil-coloured layer, of the stony one
        gap = lambda c: sum(abs(a - b) for a, b in zip(c, wet['e2rLandRock']))
        self.assertLess(gap(wet['e2rLandRocky']), .45 * gap(dry['e2rLandRocky']), (dry, wet))
        self.assertGreater(gap(wet['e2rLandRocky']), .1 * gap(dry['e2rLandRocky']), (dry, wet))
        # grey: its channels close together, closer than the soil's
        spread = lambda c: max(c) - min(c)
        self.assertLess(spread(wet['e2rLandRocky']), .6 * spread(dry['e2rLandRocky']), wet)
        self.assertEqual(dry['e2rLandNone'], wet['e2rLandNone'])
        self.assertEqual(layers('au-outback', False), layers('au-outback', True))
        # where nothing is humid the stony key is the soil's: the layer as before (its own key)
        base = lib.base
        self.assertEqual([round(self.P.gainOf(base, 'stony', base)[i], 6) for i in (1, 2, 3)], [1, 1, 1])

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

    def test_a_measured_bare_land_takes_the_floor_and_most_of_the_rock(self):
        # (red rocks 17.12) Monument Valley's palette was Flagstaff's, Sonora's and Vegas's beige-grey;
        # its floor from space is red-orange (groundcolour.lua). Measured with full confidence the
        # floor takes it whole, the rock most of it, the far meshes' cliffs and desert too
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        plain, label = self.P.at(-110.1, 36.98, where)
        red = self.lua.table_from({1: 156, 2: 119, 3: 93, 'conf': 1})
        pal, label2 = self.P.at(-110.1, 36.98, where, None, red)
        self.assertEqual(label2, label + '+bare')
        # (18.12) in the far map's saturation: the floor's colour as the game draws its picture
        seen = self.P.saturated(red, 1.45)
        self.assertLessEqual(max(abs(pal.sand[k] - seen[k]) for k in (1, 2, 3)), 1)
        self.assertLessEqual(max(abs(pal.soil[k] - seen[k]) for k in (1, 2, 3)), 1)
        for key in ('rock', 'crag', 'stony'):
            c = [pal[key][k] for k in (1, 2, 3)]
            self.assertGreater(c[0] - c[2], 40, key)          # red over blue, not grey
            self.assertGreater(c[0] - c[2], plain.rock[1] - plain.rock[3], key)
        self.assertIsNone(plain.crag)                          # no measure: the planet's own
        # a grey bare land (a grey massif, Atacama's ash) keeps its rock grey: no red wall from nothing
        grey = self.P.at(-110.1, 36.98, where, None, self.lua.table_from({1: 128, 2: 126, 3: 122, 'conf': 1}))[0]
        for key in ('rock', 'crag', 'stony', 'sand'):
            c = [grey[key][k] for k in (1, 2, 3)]
            self.assertLess(c[0] - c[2], plain.rock[1] - plain.rock[3] + 4, key)
        # half sure: halfway
        half = self.P.at(-110.1, 36.98, where, None, self.lua.table_from({1: 156, 2: 119, 3: 93, 'conf': .5}))[0]
        self.assertTrue(plain.sand[3] > half.sand[3] > pal.sand[3])
        # no measure, or none sure: the place's palette as it was
        none_ = self.P.at(-110.1, 36.98, where, None, self.lua.table_from({1: 156, 2: 119, 3: 93, 'conf': 0}))
        self.assertEqual(none_[1], label)
        self.assertEqual(self.P.distance(none_[0], plain), 0)

    def test_a_bare_grassland_takes_its_soil_a_green_one_keeps_its_straw(self):
        # (red rocks 18.12) Monument Valley's "grassland" is 95 % bare from space: its dry layer was
        # straw yellow over red sand. Past half bare it moves to the soil's colour; under, it stays
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        plain = self.P.at(-110.1, 36.98, where)[0]
        def layers(share):
            b = self.lua.table_from({1: 156, 2: 119, 3: 93, 'conf': 1, 'share': share})
            pal = self.P.at(-110.1, 36.98, where, None, b)[0]
            g = self.lua.table_from({k: self.P.gainOf(pal, k) for k in ('soil', 'dry', 'grass', 'lush', 'crop', 'floor',
                                                                         'needles', 'rock', 'stony', 'sand')})
            out = self.P.layerColours(g)
            return [out.e2rLandDry[k] for k in (1, 2, 3)], [out.e2rLandNone[k] for k in (1, 2, 3)], pal
        self.assertEqual([layers(.4)[2].dry[k] for k in (1, 2, 3)], [plain.dry[k] for k in (1, 2, 3)])
        dry, soil, _ = layers(.95)
        # the bare grassland is drawn as its soil (the floor's colour, its own lightness to the .25)
        lum = lambda c: sum(w * ((v / 255) ** 2.2) for w, v in zip((.2126, .7152, .0722), c))
        self.assertLess(abs(dry[0] / dry[1] - soil[0] / soil[1]), .05)
        self.assertLess(abs(lum(dry) / lum(soil) - 1), .15)
        mid = layers(.7)[0]
        green = layers(.4)[0]
        self.assertTrue(green[1] > mid[1] > dry[1])   # halfway between straw and the red soil

    def test_a_bare_floor_is_its_measured_colour_not_cream_blots_on_brown(self):
        # (red rocks 18.12) Monument Valley's floor: the sand (188,139,91) and the grass layer
        # (134,115,85, the patches between the tufts) beside the soil's (102,70,45) were cream blots
        # on red-brown (B6, B10). Past half bare the floor's layers go to the measured colour
        # saturated as the far map draws it, the sand a little lighter; the measure unsaturated
        # (B8) washed it to beige.
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        keys = ('soil', 'dry', 'grass', 'lush', 'crop', 'floor', 'needles', 'rock', 'stony', 'sand')
        floor = ('e2rLandSand', 'e2rLandNone', 'e2rLandDry', 'e2rLandGrass')
        def palette(share, conf=1):
            b = self.lua.table_from({1: 156, 2: 121, 3: 94, 'conf': conf, 'share': share})
            return self.P.at(-110.1, 36.98, where, None, b)[0]
        def layers(share, conf=1):
            pal = palette(share, conf)
            out = self.P.layerColours(self.lua.table_from({k: self.P.gainOf(pal, k) for k in keys}))
            return {n: [out[n][k] for k in (1, 2, 3)] for n in floor}
        lum = lambda c: sum(w * ((v / 255) ** 2.2) for w, v in zip((.2126, .7152, .0722), c))
        hue = lambda c: c[0] / c[1]
        sat = self.P.saturated(self.lua.table_from({1: 156, 2: 121, 3: 94}), 1.45)
        sat = [sat[k] for k in (1, 2, 3)]
        self.assertGreater(sat[0] - sat[2], 156 - 94 + 20)                     # redder than the measure
        bare, half = layers(.95), layers(.4)
        for a, b in zip(bare['e2rLandNone'], sat):
            self.assertLessEqual(abs(a - b), 2)                                  # the soil is the far map's floor
        for n in floor:
            self.assertLess(abs(hue(bare[n]) - hue(sat)), .1, n)                # one red floor
            self.assertLess(lum(bare[n]) / lum(bare['e2rLandNone']), 1.6, n)
        self.assertGreater(lum(bare['e2rLandSand']) / lum(bare['e2rLandNone']), 1.05)  # the sand a little lighter
        self.assertGreater(lum(half['e2rLandSand']) / lum(half['e2rLandNone']), 2.5)   # a steppe keeps its own
        self.assertEqual(layers(.95, 0), layers(.4, 0))                                  # unsure: nothing
        # what takes the grass's colour keeps it: the engine's blades, the far map, the woods
        for key in ('blades', 'farmap', 'forest', 'meadow', 'crop'):
            g1, g2 = self.P.gainOf(palette(.95), key), self.P.gainOf(palette(.4), key)
            self.assertEqual([round(g1[k], 6) for k in (1, 2, 3)], [round(g2[k], 6) for k in (1, 2, 3)], key)

    def test_bare_land_rock_takes_the_floors_hue_at_its_own_lightness(self):
        # (red rocks 18.12) Monument Valley's walls: the crag's gain through the planet's grey stone
        # drew (118,95,63), grey-brown on a red floor (B16); drawn in the palette's colour (B17) they
        # went pale peach in a low sun. Past half bare the rock layer and the crag meshes draw the
        # measured floor's hue at the lightness they drew; a steppe, or no measure, keeps them.
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        keys = ('soil', 'dry', 'grass', 'lush', 'crop', 'floor', 'needles', 'rock', 'stony', 'sand')
        def palette(share, colour=(156, 121, 94), conf=1):
            b = self.lua.table_from({1: colour[0], 2: colour[1], 3: colour[2], 'conf': conf, 'share': share})
            return self.P.at(-110.1, 36.98, where, None, b)[0]
        lin = lambda v: ((v / 255 + .055) / 1.055) ** 2.4 if v / 255 > .04045 else v / 255 / 12.92
        enc = lambda v: 255 * (1.055 * max(0, v) ** (1 / 2.4) - .055 if v > .0031308 else 12.92 * v)
        lum = lambda c: .2126 * lin(c[0]) + .7152 * lin(c[1]) + .0722 * lin(c[2])
        def drawn(pal, own, key):
            g = self.P.gainOf(pal, key)
            return [enc(lin(own[k - 1]) * g[k]) for k in (1, 2, 3)]
        def layer(pal, name):
            out = self.P.layerColours(self.lua.table_from({k: self.P.gainOf(pal, k) for k in keys}))
            return [out[name][k] for k in (1, 2, 3)]
        own = [self.P.ROCK.drawn.crag[k] for k in (1, 2, 3)]
        floor = self.P.saturated(self.lua.table_from({1: 156, 2: 121, 3: 94}), 1.45)
        floor = [floor[k] for k in (1, 2, 3)]
        hue = lambda c: (lin(c[0]) / lin(c[1]), lin(c[2]) / lin(c[1]))
        bare, steppe = palette(.95), palette(.4)
        for was, now in ((drawn(steppe, own, 'crag'), drawn(bare, own, 'crag')),
                         (layer(steppe, 'e2rLandRock'), layer(bare, 'e2rLandRock'))):
            self.assertLess(abs(lum(now) / lum(was) - 1), .04)            # its own lightness
            for x, y in zip(hue(now), hue(floor)):
                self.assertLess(abs(x / y - 1), .06)                       # the floor's hue
            self.assertGreater(now[0] - now[2], was[0] - was[2] + 15)      # redder than it was
        # unsure: as a steppe
        self.assertEqual(list(self.P.gainOf(palette(.95, conf=0), 'crag').values()), [1, 1, 1])
        # a grey bare land keeps a grey wall
        grey = drawn(palette(.95, (128, 126, 122)), own, 'crag')
        self.assertLess(grey[0] - grey[2], 12)

    def test_the_rock_takes_the_walls_hue_where_the_floor_is_green(self):
        # (red rocks 18.12, C1) Bell Rock: the floor 7 % bare (no floor rule), the walls measured red
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        def palette(wall, wconf=1, conf=.08, share=.07):
            t = {1: 146, 2: 122, 3: 106, 'conf': conf, 'share': share}
            if wall:
                t['wall'] = self.lua.table_from({1: wall[0], 2: wall[1], 3: wall[2], 'conf': wconf})
            return self.P.at(-111.76, 34.8, where, None, self.lua.table_from(t))[0]
        lin = lambda v: ((v / 255 + .055) / 1.055) ** 2.4 if v / 255 > .04045 else v / 255 / 12.92
        enc = lambda v: 255 * (1.055 * max(0, v) ** (1 / 2.4) - .055 if v > .0031308 else 12.92 * v)
        own = [self.P.ROCK.drawn.crag[k] for k in (1, 2, 3)]
        def drawn(pal):
            g = self.P.gainOf(pal, 'crag')
            return [enc(lin(own[k - 1]) * g[k]) for k in (1, 2, 3)]
        none, red, grey = drawn(palette(None)), drawn(palette((165, 120, 90))), drawn(palette((150, 148, 144)))
        self.assertGreater(red[0] - red[2], none[0] - none[2] + 25)     # red walls: red rock
        self.assertLess(abs(grey[0] - grey[2]), 15)                     # grey walls: grey rock
        half = drawn(palette((165, 120, 90), wconf=.5))
        self.assertLess(half[0] - half[2], red[0] - red[2])            # half sure: part of the way
        # the floor's layers are not moved by a wall
        keys = ('soil', 'dry', 'grass', 'lush', 'crop', 'floor', 'needles', 'rock', 'stony', 'sand')
        lay = lambda pal: self.P.layerColours(self.lua.table_from({k: self.P.gainOf(pal, k) for k in keys}))
        a, b = lay(palette(None)), lay(palette((165, 120, 90)))
        self.assertEqual([a.e2rLandNone[k] for k in (1, 2, 3)], [b.e2rLandNone[k] for k in (1, 2, 3)])

    def test_a_walls_say_grows_with_its_confidence_over_a_sure_floor(self):
        # (C1, release 1.3.4) a sure grey floor (Flagstaff's grey, past DRY_SHARE) with red walls: a
        # wall barely seen (conf .001) was the walls' full red, the same as a sure one. Now the rock
        # goes from the floor's grey (conf 0: exactly as without a wall) to the walls' red (conf 1).
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        def palette(wconf=None, wall=(165, 120, 90)):
            t = {1: 150, 2: 148, 3: 144, 'conf': 1, 'share': .95}
            if wconf is not None:
                t['wall'] = self.lua.table_from({1: wall[0], 2: wall[1], 3: wall[2], 'conf': wconf})
            return self.P.at(-111.76, 34.8, where, None, self.lua.table_from(t))[0]
        def colour(pal, key):
            c = self.P.colour(pal, key)
            return [c[k] for k in (1, 2, 3)]
        def red(pal, key='crag'):
            c = colour(pal, key)
            return c[0] - c[2]
        none = palette()
        for key in ('crag', 'rock'):
            self.assertEqual(colour(palette(0), key), colour(none, key))            # conf 0: no wall
            self.assertLessEqual(max(abs(a - b) for a, b in zip(colour(palette(.001), key), colour(none, key))), 1)
            reds = [red(palette(c), key) for c in (.001, .01, .25, .5, .75, 1)]
            self.assertEqual(reds, sorted(reds), key)                               # more sure, redder
            self.assertGreater(reds[-1], red(none, key) + 40, key)                  # sure: the walls' red
            self.assertLess(reds[0], red(none, key) + 2, key)
        # the whole palette with conf 0 is the one without a wall
        self.assertEqual(self.P.distance(palette(0), none), 0)
        # grey walls over the grey floor change nothing much at any confidence
        self.assertLessEqual(abs(red(palette(1, (150, 148, 144))) - red(none)), 3)
        # the floor's layers are the floor's alone
        keys = ('soil', 'dry', 'grass', 'lush', 'crop', 'floor', 'needles', 'rock', 'stony', 'sand')
        lay = lambda pal: self.P.layerColours(self.lua.table_from({k: self.P.gainOf(pal, k) for k in keys}))
        a, b = lay(none), lay(palette(1))
        for name in ('e2rLandNone', 'e2rLandDry', 'e2rLandGrass', 'e2rLandSand'):
            self.assertEqual([a[name][k] for k in (1, 2, 3)], [b[name][k] for k in (1, 2, 3)], name)

    def test_a_wall_alone_moves_the_rock_by_its_confidence(self):
        # no floor colour at all (groundcolour.at: conf 0, share 0, the wall's colour): the rock goes
        # the walls' confidence of its way; the floor's keys are untouched
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        place = by['us-az-flagstaff']
        where = self.lua.table_from({'class': place['class'], 'group': place.group})
        def palette(wconf):
            t = {1: 165, 2: 120, 3: 90, 'conf': 0, 'share': 0}
            if wconf is not None:
                t['wall'] = self.lua.table_from({1: 165, 2: 120, 3: 90, 'conf': wconf})
            return self.P.at(-111.76, 34.8, where, None, self.lua.table_from(t))[0]
        none = palette(None)
        self.assertEqual(self.P.distance(palette(0), none), 0)
        lin = lambda v: ((v / 255 + .055) / 1.055) ** 2.4 if v / 255 > .04045 else v / 255 / 12.92
        enc = lambda v: 255 * (1.055 * max(0, v) ** (1 / 2.4) - .055 if v > .0031308 else 12.92 * v)
        own = [self.P.ROCK.drawn.crag[k] for k in (1, 2, 3)]
        def crag(pal):
            g = self.P.gainOf(pal, 'crag')
            c = [enc(lin(own[k - 1]) * g[k]) for k in (1, 2, 3)]
            return c[0] - c[2]
        reds = [crag(palette(c)) for c in (0, .1, .5, 1)]
        self.assertEqual(reds, sorted(reds))
        self.assertGreater(reds[-1], reds[0] + 25)
        for key in ('soil', 'sand', 'dry', 'grass'):
            self.assertEqual(list(self.P.gainOf(palette(1), key).values()), list(self.P.gainOf(none, key).values()), key)

    def test_another_styles_palette_has_no_humid_sky_and_no_measured_bare_land(self):
        # (release 1.3.4) M.at(..., real = false), as world.lua asks for a style other than real's:
        # the palette of 1.3.0 (the reference places' blend alone), whatever the climate or a layer
        lib = self.P.LIB
        by = {lib.places[k].id: lib.places[k] for k in range(1, len(lib.places) + 1)}
        for pid in ('us-az-flagstaff',) + tuple(p for p in by if by[p]['class'] in (15, 16))[:3]:
            place = by[pid]
            where = self.lua.table_from({'class': place['class'], 'group': place.group})
            bare = self.lua.table_from({1: 190, 2: 110, 3: 70, 'conf': 1, 'share': .95,
                                        'wall': self.lua.table_from({1: 190, 2: 110, 3: 70, 'conf': 1})})
            other, _ = self.P.at(place.lon, place.lat, where, None, bare, False)
            # the 1.3.0 rule: blend, no bare, no humid
            near = self.P.at(place.lon, place.lat, where, None, None, False)[0]
            self.assertEqual(self.P.distance(other, near), 0, pid)
            real, _ = self.P.at(place.lon, place.lat, where, None, bare)
            self.assertGreater(self.P.distance(real, other), 0, pid)
            if place['class'] in (1, 2, 11, 12, 13, 15, 16):
                plain = self.P.at(place.lon, place.lat, where, None, None)[0]
                self.assertGreater(self.P.distance(plain, other), 0, pid)       # real darkens its wet rock
                humid = self.P.humid(other, place['class'], None)
                self.assertEqual(self.P.distance(humid, plain), 0, pid)         # by M.humid alone

    def test_the_meshes_rock_and_desert_keep_their_colour_without_a_measure(self):
        key = self.P.keyOf
        self.assertEqual(key('e2rf_bare_rock'), 'crag')
        self.assertEqual(key('e2rf_cliff'), 'crag')
        self.assertEqual(key('e2rf_scree'), 'crag')
        self.assertEqual(key('e2rf_desert'), 'desert')
        self.assertIsNone(key('e2rf_beach'))
        lib = self.P.LIB
        for k in range(1, len(lib.places) + 1):
            place = lib.places[k]
            pal, _ = self.P.at(place.lon, place.lat, self.lua.table_from({'class': place['class'], 'group': place.group}))
            for name in ('crag', 'desert'):
                self.assertEqual(list(self.P.gainOf(pal, name).values()), [1, 1, 1], (place.id, name))

    def test_materials_by_name_and_factors(self):
        key = self.P.keyOf
        self.assertEqual(key('e2rfar_tex_12_7'), 'farmap')
        self.assertEqual(key('e2rTurf_m_grass_green_short_01'), 'blades')
        self.assertEqual(key('e2rf_cut_dry3'), 'dry')
        self.assertEqual(key('e2rf_trodden'), 'soil')     # a footpath's earth is the place's soil
        # a far wood's crown shade takes the tone of the cards over it; the near wood's litter none
        self.assertEqual(key('e2rf_forest_far'), key('e2rf_far_tree_a'))
        self.assertIsNone(key('e2rf_forest'))
        self.assertIsNone(key('m_tree_oak'))
        self.assertEqual(key('e2rfl_oak_leaves_a9ff13'), 'leaves')
        self.assertEqual(key('e2rf_plant_lib_west'), 'leaves')
        self.assertIsNone(key('e2rfl_oak_bark_a9ff13'))
        self.assertEqual(self.P.LAYER_KEY.e2rLandTown, 'grass')
        self.assertEqual(self.P.LAYER_KEY.e2rLandTrod, 'soil')
        self.assertEqual(self.P.scaled('1 1 1 0.5', self.lua.table_from([1, 1, 1])), '1.0000 1.0000 1.0000 0.5')
        # half the light is 0.7354 as the engine reads a factor
        self.assertEqual(self.P.scaled('1 1 1 1', self.lua.table_from([.5, .5, .5])).split()[0], '0.7354')

    def test_a_town_lawn_is_painted_only_by_the_players_switch(self):
        P, lib = self.P, self.P.LIB
        unit = self.lua.eval('''function(P) local g = {} for _, k in ipairs(P.KEYS) do g[k] = {1, 1, 1} end return g end''')(P)
        self.assertFalse(P.lawnPaint)
        self.assertEqual(list(P.layerColours(unit).e2rLandTown.values()), list(lib.layers.e2rLandTown.values()))
        self.assertEqual(list(lib.layers.e2rLandTown.values()), list(lib.layers.e2rLandGrass.values()))
        P.S.current = lib.base
        P.setLawnPaint(True)
        self.assertEqual(list(P.layerColours(unit).e2rLandTown.values()), list(lib.lawn.values()))
        self.assertEqual(list(P.layerColours(unit).e2rLandGrass.values()), list(lib.layers.e2rLandGrass.values()))
        self.assertIsNone(P.S.current, 'the layers are coloured again at the next look')
        P.setLawnPaint(False)

    def test_layers_wait_for_a_calm_car_and_reloads_are_few_a_frame(self):
        # (5.12, the world tour's drive: the block's texture array built again stalled the next
        # frame 0.4-0.9 s, every palette met while driving; ~20 reloads a frame 100-360 ms)
        self.lua.execute('''
          E2R_T = {updates = 0, reloads = 0, writes = 0, mats = {}}
          local function mat(name)
            local m = {f = {baseColorFactor = '1 1 1 1', baseColorBaseTex = '/old.png'}}
            function m:getField(k) return self.f[k] end
            function m:setField(k, _, v) self.f[k] = v end
            function m:flush() end
            function m:reload() E2R_T.reloads = E2R_T.reloads + 1 end
            E2R_T.mats[name] = m
          end
          for k = 1, 12 do mat('e2rf_cut_dry' .. k) end
          mat('e2rLandGrass'); mat('e2rLandSand')
          local block = {updateMaterial = function() E2R_T.updates = E2R_T.updates + 1 end}
          scenetree = {findObject = function(n) return n == 'e2rTurf' and block or E2R_T.mats[n] end,
            findClassObjects = function()
              local out = {}
              for n in pairs(E2R_T.mats) do out[#out + 1] = n end
              return out
            end}
          writeFile = function() E2R_T.writes = E2R_T.writes + 1 end
        ''')
        P, T = self.P, self.lua.eval('E2R_T')
        P.reset()
        names = self.lua.table_from(['e2rLandGrass', 'e2rLandSand'])
        far =self.lua.eval("function(P) local d, best = 0, nil for _, p in ipairs(P.LIB.places) do "
                            "local x = P.distance(P.LIB.base, p.colours) if x > d then d, best = x, p end end return best end")(P)
        P.calm = False
        P.apply(far.colours, 'test', names)
        for _ in range(40):
            before = T.reloads
            P.step(0, 0, 0, names)
            self.assertLessEqual(T.reloads - before, P.PER_FRAME)
        self.assertEqual(T.updates, 0)
        self.assertGreater(T.reloads, 0)
        self.assertIsNotNone(P.S.held)
        self.assertEqual(T.writes, 0)        # layers that wait are not written
        P.calm = True
        for _ in range(4):                   # a map a frame, then the swap
            P.step(0, 0, 0, names)
        self.assertEqual(T.updates, 1)
        self.assertEqual(T.writes, 2)
        self.assertIsNone(P.S.held)
        self.lua.execute('scenetree, writeFile, E2R_T = nil, nil, nil')
        P.reset()

    def test_a_standing_car_gets_its_place_in_one_swap(self):
        # (9.12, the user on the world tour: a calm car took the layers of every step of the drift,
        # a 3.0-3.6 s frame each in the player's game, one every look or two for as long as it stood)
        self.lua.execute('''
          E2R_T = {updates = 0, writes = 0, mats = {}}
          local function mat(name)
            local m = {f = {baseColorFactor = '1 1 1 1', baseColorBaseTex = '/old.png'}}
            function m:getField(k) return self.f[k] end
            function m:setField(k, _, v) self.f[k] = v end
            function m:flush() end
            function m:reload() end
            E2R_T.mats[name] = m
          end
          mat('e2rLandGrass'); mat('e2rLandSand'); mat('e2rf_ground')
          local block = {updateMaterial = function() E2R_T.updates = E2R_T.updates + 1 end}
          scenetree = {findObject = function(n) return n == 'e2rTurf' and block or E2R_T.mats[n] end,
            findClassObjects = function() return {'e2rLandGrass', 'e2rLandSand', 'e2rf_ground'} end}
          writeFile = function() E2R_T.writes = E2R_T.writes + 1 end
        ''')
        P, T = self.P, self.lua.eval('E2R_T')
        P.reset()
        names = self.lua.table_from(['e2rLandGrass', 'e2rLandSand'])
        pick = self.lua.eval('''function(P)
          local a, b, d = nil, nil, 0
          for _, p in ipairs(P.LIB.places) do
            for _, q in ipairs(P.LIB.places) do
              local x = P.distance(p.colours, q.colours)
              if x > d then a, b, d = p, q, x end
            end
          end
          return a, b, d
        end''')
        a, b, d = pick(P)
        self.assertGreater(d, 3 * P.DRIFT)   # the drift would be many steps
        at = {'p': a}
        P.where = lambda x, y: (at['p'].lon, at['p'].lat, self.lua.table_from({'class': at['p']['class'],
                                                                                 'group': at['p'].group}))
        P.calm = True
        now = 0.0

        def run(seconds):
            nonlocal now
            for _ in range(int(seconds * 10)):
                now += .1
                P.step(now, 0, 0, names)

        run(20)                              # the landing: the place's palette, one swap
        self.assertEqual(T.updates, 1)
        at['p'] = b                          # the car stands at another place of the tour
        run(P.SWAP_EVERY - 25)
        self.assertEqual(T.updates, 1)       # too soon after the last swap: the layers wait
        self.assertIsNotNone(P.S.held)
        self.assertLess(P.distance(P.S.current, b.colours), P.CHANGE + 7)   # its materials at once
        run(120)                             # and it stands on: one swap, however long
        self.assertEqual(T.updates, 2)
        self.assertIsNone(P.S.held)
        P.calm = False                       # driving on to a third place: the drift, no swap
        at['p'] = a
        run(60)
        self.assertEqual(T.updates, 2)
        P.where = None
        self.lua.execute('scenetree, writeFile, E2R_T = nil, nil, nil')
        P.reset()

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
