"""Style assets and Lua transitions, including BeamNG's per-frame celestial driver."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import fast_art as art
import fast_pixel as pixel
import fast_style as style
import fast_packs
import fast_photo as photo
import fast_dds
import fast_tone as tone

ROOT = Path(__file__).resolve().parents[2]
from lupa.luajit21 import LuaRuntime


class AssetTests(unittest.TestCase):
    def test_guard_rails_are_lines(self):
        self.assertEqual(style.line_kind({'barrier': 'guard_rail'}), 'guard_rail')
        self.assertEqual(style.line_kind({'barrier': 'fence'}), 'fence')

    def test_road_detail_nodes_have_kinds(self):
        kind = style.point_kind
        self.assertEqual(kind({'highway': 'crossing', 'crossing': 'uncontrolled'}), 'crossing')
        self.assertEqual(kind({'highway': 'crossing', 'crossing:markings': 'zebra', 'crossing': 'unmarked'}), 'crossing')
        self.assertIsNone(kind({'highway': 'crossing', 'crossing': 'unmarked'}))
        self.assertIsNone(kind({'highway': 'crossing', 'crossing:markings': 'no'}))
        self.assertEqual(kind({'highway': 'give_way', 'direction': 'forward'}), 'give_way')
        self.assertEqual(kind({'highway': 'stop'}), 'stop_sign')
        self.assertEqual(kind({'highway': 'turning_loop'}), 'turning_circle')
        self.assertEqual(kind({'highway': 'mini_roundabout'}), 'mini_roundabout')
        self.assertEqual(kind({'highway': 'passing_place'}), 'passing_place')
        self.assertEqual(kind({'highway': 'bus_stop'}), 'stop')
        self.assertEqual(kind({'highway': 'traffic_signals', 'traffic_signals:direction': 'forward'}), 'signal')
        self.assertEqual(kind({'traffic_sign': 'UA:2.1'}), 'traffic_sign')
        self.assertIn('traffic_sign', style.point_keys())

    def test_yard_features_have_kinds(self):
        # a playground (area or node), a hedge and a block's stair doors reach the pack
        self.assertEqual(style.ground_kind({'leisure': 'playground', 'landuse': 'residential'}), 'playground')
        self.assertEqual(style.point_kind({'leisure': 'playground'}), 'playground')
        self.assertEqual(style.line_kind({'barrier': 'hedge'}), 'hedge')
        self.assertEqual(style.point_kind({'entrance': 'staircase', 'ref': '2'}), 'entrance')
        self.assertIsNone(style.point_kind({'entrance': 'service'}))
        for kind in ('yard', *style.RAILINGS):
            self.assertIn('e2rf_' + kind, style.MATERIALS)
        self.assertTrue(style.MATERIALS['e2rf_railing_blue']['alphaTest'])

    def test_street_points_and_separate_sidewalks_reach_the_pack(self):
        # generator.lua places point trees and lamps, and props along a footway=sidewalk
        self.assertEqual(style.point_kind({'natural': 'tree'}), 'tree')
        self.assertEqual(style.point_kind({'highway': 'street_lamp'}), 'lamp')
        self.assertEqual(style.line_kind({'highway': 'footway', 'footway': 'sidewalk'}), 'path')
        self.assertEqual(style.line_kind({'highway': 'footway', 'footway': 'crossing'}), 'path')
        self.assertIsNone(style.line_kind({'highway': 'footway', 'bridge': 'yes'}))
        # a pedestrian area is the generator's square; a pedestrian street is a road
        self.assertEqual(style.ground_kind({'highway': 'pedestrian', 'area': 'yes'}), 'paved')
        self.assertIsNone(style.ground_kind({'highway': 'pedestrian'}))

    def test_raw_cut_keeps_every_tagged_point(self):
        import osm_select
        self.assertTrue(osm_select.poi({'highway': 'street_lamp'}))
        self.assertTrue(osm_select.poi({'entrance': 'yes'}))
        self.assertFalse(osm_select.poi({'created_by': 'JOSM', 'source': 'survey'}))
        self.assertFalse(osm_select.poi({}))

    def test_yard_art_has_a_cell_per_colour_and_see_through_bars(self):
        with tempfile.TemporaryDirectory() as tmp:
            art.yard_art(Path(tmp))
            atlas = Image.open(Path(tmp) / 'yard.color.png')
            self.assertEqual(atlas.size, (32 * 16, 32))
            self.assertEqual(atlas.getpixel((16 + 32 * 8, 16)), art.YARD_COLOURS[8])
            bars = np.asarray(Image.open(Path(tmp) / 'railing_o.data.png').convert('L')) > 127
            self.assertTrue(.15 < bars.mean() < .6)
            self.assertTrue(bars[16].all() and bars[240].all())     # the rails
            self.assertFalse(bars[128].all())                        # bars, not a board

    def test_traffic_islands_and_gantries_have_kinds(self):
        self.assertEqual(style.ground_kind({'area:highway': 'traffic_island'}), 'island')
        self.assertEqual(style.ground_kind({'traffic_calming': 'island', 'landuse': 'grass'}), 'island')
        self.assertEqual(style.line_kind({'man_made': 'gantry'}), 'gantry')

    def test_dark_surfaces_are_not_light_sources(self):
        for pack in ('night', 'rain', 'cyber'):
            fields = art.pack_fields(pack, style.ART)
            for kind in ('road', 'sidewalk', 'ground', 'roof', 'water', 'wall_pnl_grey_end'):
                self.assertEqual(fields['e2rf_' + kind]['emissiveFactor'], '0 0 0', (pack, kind))
                self.assertFalse(fields['e2rf_' + kind]['emissiveMap'], (pack, kind))
        glow = np.asarray(fast_packs.facade_glow('panel', 'night'))
        self.assertTrue((glow[0, 0] == 0).all())
        self.assertGreater(glow.max(), 0)

    def test_pixel_facades_are_palette_limited_and_repeat_at_floor_scale(self):
        for name, n in [('panel', 1), ('pnl_grey', 4), ('lgg_cream', 11)]:
            im = pixel.facade(name)
            self.assertLessEqual(len(im.getcolors(100) or []), len(pixel.PALETTE))
            self.assertIsNotNone(im.getcolors(100))
            # Count cream sills on one vertical scan line: one per 3m floor.
            a = np.asarray(im)
            x = round(im.width * 7 / (32 * n))
            line = (a[:, x] == pixel.CREAM).all(axis=1)
            runs = np.count_nonzero(line[1:] != line[:-1])
            self.assertGreaterEqual(runs, n * 2)
        self.assertNotEqual(pixel.facade('pnl_grey').tobytes(), pixel.facade('pnl_grey_end').tobytes())
        self.assertEqual(pixel.facade('shop_red').tobytes(), pixel.facade('shop_red').tobytes())

    def test_pixel_maps_and_dds_chain(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pixel.build(root)
            fields = pixel.fields(style.ART)
            self.assertTrue(all('e2rf_' + k in fields for k in style.KINDS))
            for kind in style.KINDS:
                drawn = fields['e2rf_' + kind]['baseColorMap']
                if '/pixel/' in drawn:
                    with Image.open(root / 'pixel' / drawn.rsplit('/', 1)[1].replace('.dds', '.png')) as im:
                        self.assertGreater(im.width, 0)
                self.assertEqual(fields['e2rf_' + kind]['metallicFactor'], 0)
            image = pixel.facade('panel')
            dest = root / 'panel.color.dds'
            fast_dds.save(image, dest)
            import struct
            data = dest.read_bytes()
            self.assertEqual(struct.unpack_from('<II', data, 12), image.size)
            self.assertEqual(struct.unpack_from('<I', data, 28)[0], 11)
            self.assertEqual(struct.unpack_from('<I', data, 128)[0], fast_dds.BC1_UNORM_SRGB)
            self.assertEqual(len(data), 148 + sum(max(1, (1024 >> i) // 4) ** 2 * 8 for i in range(11)))

    def test_version_paths_agree(self):
        self.assertEqual(style.ART, '/e2r_stream/fast-art/' + art.VERSION)
        source = (ROOT / 'mod/lua/ge/extensions/e2r/native.lua').read_text(encoding='utf8')
        self.assertIn(style.ART + '/packs.json', source)
        self.assertIn('pixel', art.PACKS)
        for name in ('pixel', 'night', 'rain', 'cyber', 'synth'):
            self.assertTrue(art.environment(name)['authoredSun'])
        self.assertFalse(art.environment('real').get('authoredSun', False))
        # the real sun is the level's TimeOfDay's, also after a switch back; the flat packs keep theirs
        self.assertNotIn('elevation', art.environment('real')['objects']['sunsky'])
        self.assertEqual(art.environment('toon')['objects']['sunsky']['elevation'], '48')


def lua_table(lua, value):
    """Nested dicts and lists as Lua tables (lists 1-based)."""
    if isinstance(value, dict):
        return lua.table_from({k: lua_table(lua, v) for k, v in value.items()})
    if isinstance(value, list):
        return lua.table_from([lua_table(lua, v) for v in value])
    return value


class RoadDecalTests(unittest.TestCase):
    """The game's decal-road and trim maps on roads, and their fallback for an older game."""

    def test_generator_checks_exactly_the_edge_maps(self):
        lua = LuaRuntime()
        generator = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        checked = {generator.EDGE_MAPS[k] for k in range(1, len(generator.EDGE_MAPS) + 1)}
        maps = {p[:-4] + '.dds' for kind in style.EDGES for p in style.TEXTURES[kind].values()}
        self.assertEqual(checked, maps)

    def test_asphalt_repeat_matches_the_generator(self):
        # the aerial base spans the generator's road repeat; the detail tiles it ROAD_M / DETAIL_M times
        source = (ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8')
        for kind in ('road', 'road_major', 'road_worn', 'footway_asphalt'):
            self.assertIn(f'{kind} = {style.ROAD_M:g}', source)
            self.assertEqual(style.KINDS[kind][3], style.ROAD_M)
            stage = style.MATERIALS['e2rf_' + kind]['Stages'][0]
            self.assertEqual(stage['detailScale'], [style.ROAD_M / style.DETAIL_M] * 2)
            self.assertTrue(stage['detailNormalMap'].endswith('.dds'))
        real = art.pack_fields('real', '/e2r_stream/fast-art/' + art.VERSION)
        self.assertEqual(real['e2rf_road']['detailScale'], '15.0 15.0')
        soil = '/assets/materials/terrain/soil/macro_clumply/t_macro_clumpy_b.color.dds'
        veg = '/assets/materials/terrain/grass/t_dirt_vegetation/t_dirt_vegetation_b.png'
        for kind in style.TURF:
            stage = style.MATERIALS['e2rf_' + kind]['Stages'][0]
            self.assertEqual(stage['baseColorMap'], soil, kind)
            self.assertEqual(stage['detailMap'], veg, kind)
            self.assertEqual(stage['detailScale'], [style.TURF_BASE_M / style.TURF_DETAIL_M] * 2, kind)
            self.assertEqual(stage['detailNormalMapStrength'], 1.0, kind)
            self.assertEqual(stage['detailBaseColorMapStrength'], .55 if kind == 'park' else .38, kind)
            # no tint of its own: only the real pack's tone (fast_tone) of the map's colour
            self.assertEqual(stage.get('baseColorFactor'),
                             tone.factor(kind, {k: v for k, v in stage.items() if k != 'baseColorFactor'}), kind)
            self.assertNotIn('ground_ground', stage['baseColorMap'])
        self.assertEqual(real['e2rf_park']['detailScale'], '12.0 12.0')
        self.assertTrue(real['e2rf_park']['baseColorMap'].endswith('t_macro_clumpy_b.color.dds'))
        # open land: a 96 m colour sheet under a grey 2 m terrain detail map of the game
        self.assertEqual(real['e2rf_ground']['detailScale'], '48.0 48.0')
        self.assertTrue(real['e2rf_ground']['baseColorMap'].endswith('/real/macro_grass.color.png'))
        self.assertEqual(real['e2rf_meadow']['baseColorMap'], real['e2rf_ground']['baseColorMap'])
        self.assertTrue(real['e2rf_earth']['detailMap'].endswith('t_dirt_crumbly_b.png'))
        # a piece where one land passes into another: the land coming in over its level's share
        # of the mask, the land under it over the rest (the inverse mask), a few grey levels shared
        for level in range(1, style.LAND_LEVELS + 1):
            fade = style.MATERIALS[f'e2rf_fade_earth{level}']
            cut = style.MATERIALS[f'e2rf_cut_grass{level}']
            self.assertTrue(fade['alphaTest'] and cut['alphaTest'] and not fade['castShadows'])
            self.assertTrue(fade['Stages'][0]['opacityMap'].endswith('/real/land_blend_o.data.dds'))
            self.assertTrue(cut['Stages'][0]['opacityMap'].endswith('/real/land_blend_inv_o.data.dds'))
            self.assertTrue(fade['Stages'][0]['baseColorMap'].endswith('/real/macro_earth.color.dds'))
            self.assertEqual(cut['Stages'][0]['baseColorMap'], style.MATERIALS['e2rf_ground']['Stages'][0]['baseColorMap'])
            # fade shows mask >= ref, cut shows mask <= 255 - ref: together the whole piece
            self.assertEqual(255 - cut['alphaRef'] - fade['alphaRef'], style.LAND_OVERLAP)
            self.assertEqual(cut['groundType'], 'GRASS')
        self.assertEqual(art.pack_fields('toon', '/e2r_stream/fast-art/' + art.VERSION)['e2rf_road']['detailMap'], '')

    def test_the_land_mask_cuts_far_pieces_at_half(self):
        """Over 3 m texels the dissolve mask keeps its pattern; the coarser mips (6-96 m, the size
        of a piece) are one grey, at which every level shows one land whole: under below half,
        coming in from half (no chequer of whole pieces far off, no hole, no overlap)."""
        import struct
        rng = np.random.default_rng(7)
        mask = Image.fromarray((rng.random((256, 256)) * 255).astype(np.uint8)).convert('RGB')
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / 'land_blend_o.data.dds'
            fast_dds.save(mask, dest, alpha_ref='uniform')
            data = dest.read_bytes()
        self.assertEqual(struct.unpack_from('<I', data, 28)[0], 9)    # the whole chain, the engine checks it
        # the first flat level of the 96 m sheet has texels of 6 m at most, half a piece
        self.assertLessEqual(style.MACRO_M / (fast_dds.UNIFORM_MIN_SIDE // 2), 6.0)
        offset, side, reds = 148, 256, {}
        while True:
            n = max(1, side // 4) ** 2
            blocks = np.frombuffer(data, '<u4', n * 2, offset).reshape(n, 2)
            offset += n * 8
            # every texel's red from its block's two endpoints and its 2-bit index
            r0, r1 = ((blocks[:, 0] & 0xffff) >> 11) * 255 / 31, (blocks[:, 0] >> 27) * 255 / 31
            palette = np.stack([r0, r1, (2 * r0 + r1) / 3, (r0 + 2 * r1) / 3], 1)
            index = (blocks[:, 1:2] >> (2 * np.arange(16, dtype=np.uint32))) & 3
            reds[side] = np.take_along_axis(palette, index.astype(np.int64), 1)[:, :min(16, side * side)].ravel()
            if side == 1:
                break
            side //= 2
        for side, red in reds.items():
            if side >= fast_dds.UNIFORM_MIN_SIDE:
                # every grey level over about the same share
                self.assertLess(abs(np.quantile(red, .25) - 64), 16, side)
                self.assertLess(abs(np.quantile(red, .75) - 192), 16, side)
            else:
                self.assertTrue(np.all(red == red[0]), side)
                grey = red[0]
                for level, cover in enumerate(style.LAND_COVER, 1):
                    fade = style.EXTRA[f'fade_dry{level}']['alphaRef']
                    cut = style.EXTRA[f'cut_grass{level}']['alphaRef']
                    # the inverse map is mid grey as well
                    shown = (grey >= fade, grey >= cut)
                    self.assertEqual(shown, (False, True) if cover < .5 else (True, False), (side, level))

    def test_decal_kinds_fall_back_to_their_old_look(self):
        decal_paths = ('/assets/materials/decalroad/', '/assets/materials/trim/')
        for kind, old in style.DECAL_FALLBACK.items():
            material = style.MATERIALS['e2rf_' + kind]
            stage = material['Stages'][0]
            self.assertTrue(stage['baseColorMap'].startswith(decal_paths), kind)
            fallback = material['e2rFallback']
            self.assertEqual(fallback['name'], 'e2rf_' + kind)
            self.assertNotIn('e2rFallback', fallback)
            values = [v for v in fallback['Stages'][0].values() if isinstance(v, str)]
            self.assertFalse(any(v.startswith(decal_paths) for v in values), kind)
            if old is None:
                self.assertIn('diffuseColor', fallback['Stages'][0])
        for kind in ('mark', 'edge_grass', 'edge_dirt'):
            self.assertTrue(style.MATERIALS['e2rf_' + kind]['alphaTest'])
            self.assertNotIn('translucent', style.MATERIALS['e2rf_' + kind])
            self.assertIn('opacityMap', style.MATERIALS['e2rf_' + kind]['Stages'][0])
        self.assertNotIn('e2rFallback', style.MATERIALS['e2rf_road'])

    def test_flat_packs_hide_the_edges_and_keep_the_line_outline(self):
        base = '/e2r_stream/fast-art/' + art.VERSION
        line = style.TEXTURES['line_worn']['opacityMap']
        for pack in ('toon', 'model', 'synth', 'pixel'):
            fields = art.pack_fields(pack, base)
            for kind in style.EDGES:
                self.assertEqual(fields['e2rf_' + kind]['opacityFactor'], 0, (pack, kind))
            self.assertEqual(fields['e2rf_mark']['opacityMap'], line, pack)
        real = art.pack_fields('real', base)
        self.assertEqual(real['e2rf_mark']['baseColorFactor'], '0.990 0.990 0.990 1')
        self.assertNotIn('opacityFactor', real['e2rf_edge_grass'])
        winter = fast_packs.fields('winter', base, real)
        for kind in style.EDGES:
            self.assertEqual(winter['e2rf_' + kind]['baseColorMap'], f'{base}/winter/ground_ground.color.dds')
            self.assertEqual(winter['e2rf_' + kind]['opacityMap'], style.TEXTURES[kind]['opacityMap'])
        self.assertEqual(winter['e2rf_ground']['detailMap'], '')
        self.assertEqual(winter['e2rf_meadow']['detailNormalMap'], '')
        autumn = fast_packs.fields('autumn', base, real)
        # open land keeps its sheet in autumn and yellows; no pieces dissolve under the snow
        self.assertNotEqual(autumn['e2rf_ground']['detailMap'], '')
        self.assertEqual(autumn['e2rf_ground']['baseColorFactor'], '1.2 0.98 0.7 1')
        self.assertEqual(winter['e2rf_fade_dry2']['opacityFactor'], 0)
        self.assertEqual(winter['e2rf_cut_grass2']['opacityMap'], '')
        self.assertEqual(winter['e2rf_grass_dry']['baseColorMap'], f'{base}/winter/ground_ground.color.dds')
        self.assertEqual(autumn['e2rf_park']['detailNormalMapStrength'], 0)
        self.assertEqual(autumn['e2rf_edge_grass']['opacityFactor'], 0)
        self.assertNotIn('opacityFactor', autumn['e2rf_edge_dirt'])


class RutsTests(unittest.TestCase):
    """Field tracks' ruts (fast_style RUTS, fast_art.ruts_art, generator.lua ROADS.ruts)."""

    def test_ruts_are_the_real_packs_own(self):
        base = '/e2r_stream/fast-art/' + art.VERSION
        for kind, (_, _, ground) in style.RUTS.items():
            material = style.MATERIALS['e2rf_' + kind]
            stage = material['Stages'][0]
            self.assertTrue(material['alphaTest'])
            self.assertEqual(material['alphaRef'], style.RUTS_REF)
            self.assertFalse(material['castShadows'])
            self.assertEqual(material['groundType'], ground)
            self.assertTrue(stage['baseColorMap'].startswith(style.RUTS_STEM))
            self.assertTrue(stage['normalMap'].startswith(style.RUTS_STEM))
            self.assertTrue(stage['opacityMap'].startswith(base + '/real/ruts'))
            self.assertTrue(stage['opacityMap'].endswith('.dds'))
            # an older game without the maps: a flat colour, and the generator draws none
            self.assertIn('diffuseColor', material['e2rFallback']['Stages'][0])
        real = art.pack_fields('real', base)
        for kind in style.RUTS:
            self.assertNotIn('opacityFactor', real['e2rf_' + kind])
        self.assertNotEqual(real['e2rf_ruts_dirt']['baseColorFactor'], real['e2rf_ruts_dry']['baseColorFactor'])
        for pack in art.PACKS:
            if pack == 'real':
                continue
            fields = art.pack_fields(pack, base)
            for kind in style.RUTS:
                self.assertEqual(fields['e2rf_' + kind]['opacityFactor'], 0, (pack, kind))
            if pack == 'pixel':
                self.assertTrue(fields['e2rf_ruts_dirt']['baseColorMap'].endswith('/pixel/trodden.color.dds'))

    def test_ruts_never_collide(self):
        source = (ROOT / 'mod/lua/ge/extensions/e2r/collision.lua').read_text(encoding='utf8')
        quiet = source.split('local QUIET', 1)[1].split('end', 1)[0]
        for kind in style.RUTS:
            self.assertIn(f"'{kind}'", quiet)

    def test_the_bed_is_always_under_solid_ruts(self):
        import numpy as np
        full, two = art.ruts_masks()
        w = full.shape[1]
        bed = .5 * (1 - style.RUTS_CORE)
        b0, b1 = int(np.ceil(bed * w)), int(np.floor((1 - bed) * w))
        self.assertTrue((full[:, b0:b1] >= style.RUTS_REF).all())
        # the decal's own edge is never drawn, and its ragged part is partly dirt, partly grass
        self.assertTrue((full[:, :2] < style.RUTS_REF).all())
        self.assertTrue((full[:, -2:] < style.RUTS_REF).all())
        ragged = full[:, 2:b0] >= style.RUTS_REF
        self.assertTrue(.2 < ragged.mean() < .8)
        # the two-track: a grass strip in the middle, solid ruts between it and the bed's edges
        self.assertTrue((two[:, b0:int(.35 * w)] >= style.RUTS_REF).all())
        self.assertTrue((two[:, int(.65 * w):b1] >= style.RUTS_REF).all())
        middle = two[:, int(.45 * w):int(.55 * w)] < style.RUTS_REF
        self.assertTrue(.3 < middle.mean() < .95)
        # repeat along the track without a seam
        self.assertLess(np.abs(full[0].astype(int) - full[-1].astype(int)).mean(), 40)


class DrawnArtTests(unittest.TestCase):
    def spec(self):
        return self.source().split('BLD.spec = {', 1)[1].split('\n}\n', 1)[0]

    def source(self):
        return (ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8')

    def test_every_kind_a_region_names_has_a_material(self):
        import re
        named = set(re.findall(r'\b((?:hw|roof|fence|pnl|brk|pls)_[a-z_0-9]+) \d+', self.spec()))
        self.assertGreater(len(named), 60)
        missing = sorted(kind for kind in named if kind not in style.KINDS and 'wall_' + kind not in style.KINDS)
        import house_art
        import own_art
        if missing and not (own_art.ready() and house_art.ready()):
            self.skipTest(f'{len(missing)} kinds belong to the own and house libraries, whose paid sources '
                          'are not in this checkout')
        self.assertFalse(missing)

    def test_a_house_list_adds_up_to_a_hundred_with_plaster_first(self):
        import re
        lists = re.findall(r"houses = ('.*?'(?:\s*\.\.\s*'.*?')?),?\s*(?:roofs|\n)", self.spec(), re.S)
        self.assertGreater(len(lists), 12)
        for words in lists:
            self.assertEqual(sum(int(n) for n in re.findall(r' (\d+)', words)), 100, words)

    def test_blocks_of_the_spec_are_blocks_of_looks(self):
        import re
        import looks
        ids = re.findall(r"^  (?:\['([a-z-]+)'\]|([a-z]+)) = \{", self.spec(), re.M)
        self.assertGreater(len(ids), 12)
        self.assertLessEqual({a or b for a, b in ids}, set(looks.BLOCK_BY_ID))

    def test_countries_of_old_packs_match_the_look_blocks(self):
        import re
        import looks
        table = self.source().split('BLD.countries = {', 1)[1].split('\n}\n', 1)[0]
        lua = {}
        for key, body in re.findall(r"^  (\S+) = ('.*?'(?:\s*\.\.\s*'.*?')?),?$", table, re.M | re.S):
            block = key.strip("[]'")
            for word in ' '.join(re.findall(r"'([^']*)'", body)).split():
                lua[word] = block
        for block in looks.BLOCKS:
            if block['id'] in ('postsoviet', 'general'):
                continue
            for place in block['ids']:
                self.assertEqual(lua.get(place), block['id'], place)

    def test_lua_repeats_are_the_kinds_own(self):
        import re
        source = self.source()
        scale = source.split('BLD.wallScale = {', 1)[1].split('}', 1)[0]
        repeats = source.split('BLD.repeats = {', 1)[1].split('}', 1)[0]
        lua = {k: float(v) for k, v in re.findall(r'(\w+) = ([\d.]+)', scale + repeats)}
        for kind in (*style.SHEET_WALLS, *style.SHEET_ROOFS):
            self.assertEqual(lua.get(kind, 3 if kind in style.SHEET_WALLS else 2), style.KINDS[kind][3], kind)

    def test_a_drawn_wall_is_a_12_m_repeat_with_a_normal_map(self):
        import fast_facade
        self.assertEqual(fast_facade.REPEAT_M, 12)
        for name in fast_facade.STYLES:
            self.assertEqual(style.KINDS['wall_' + name][3], 12, name)
            self.assertIn('_d_', name)
            self.assertIn('normalMap', style.MATERIALS['e2rf_wall_' + name]['Stages'][0], name)

    def test_flat_packs_and_glow_reuse_older_art(self):
        import fast_facade
        base = '/e2r_stream/fast-art/' + art.VERSION
        toon, real = art.pack_fields('toon', base), art.pack_fields('real', base)
        night = fast_packs.fields('night', base, real)
        for name in photo.PHOTO_WALLS:
            if fast_facade.like(name) != name:
                self.assertIn(fast_facade.like(name), photo.PHOTO_WALLS)
                self.assertNotIn(f'/{name}.color', toon['e2rf_wall_' + name]['baseColorMap'])
        self.assertTrue(night['e2rf_wall_brk_d_sil']['emissiveMap'].endswith('/night/layout_std.glow.dds'))
        self.assertTrue(night['e2rf_wall_pnl_patch_grey']['emissiveMap'].endswith('/night/pnl_grey.glow.dds'))

    def test_layout_boxes_stay_centred_on_the_3_m_grid(self):
        import fast_facade
        for layout, (x0, y0, x1, y1) in fast_facade.LAYOUTS.items():
            self.assertLess(y0, y1)
            self.assertAlmostEqual(x0 + x1, 1, msg=layout)
            self.assertEqual(len(fast_facade.boxes(layout)), fast_facade.BAYS ** 2)
        self.assertEqual(len(fast_packs.windows_of('layout_tall')), fast_facade.BAYS ** 2)

    def test_warm_up_does_not_repeat_a_map(self):
        seen = set()
        fields = {'e2rf_a': {'baseColorMap': 'x', 'normalMap': 'y'}, 'e2rf_b': {'baseColorMap': 'x'},
                  'e2rf_c': {'baseColorMap': 'x', 'normalMap': 'z'}}
        self.assertEqual(set(art.warm_defs('real', fields, seen)), {'e2rf_pk_real_a', 'e2rf_pk_real_c'})
        self.assertEqual(art.warm_defs('night', fields, seen), {})


class BuildingStyleTests(unittest.TestCase):
    def test_pixel_cache_repairs_only_missing_referenced_maps(self):
        base = '/e2r_stream/fast-art/' + art.VERSION
        fields = {'old': {'baseColorMap': base + '/pixel/road.color.dds'},
                  'new': {'baseColorMap': base + '/pixel/track.color.dds'},
                  'shared': {'opacityMap': base + '/real/track_o.data.dds'}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixel').mkdir()
            old = root / 'pixel' / 'road.color.dds'
            old.write_bytes(b'old pixel art')

            def fake_dds(folder):
                for png in folder.glob('*.png'):
                    png.with_suffix('.dds').write_bytes(b'new pixel art')
                    png.unlink()

            with patch.object(art, 'pack_fields', return_value=fields), \
                    patch.object(art, 'to_dds', side_effect=fake_dds) as convert, \
                    patch.object(pixel, 'surface', return_value=Image.new('RGB', (2, 2))):
                art.repair_pixel_cache(root)
                self.assertEqual((root / 'pixel' / 'track.color.dds').read_bytes(), b'new pixel art')
                self.assertEqual(old.read_bytes(), b'old pixel art')
                art.repair_pixel_cache(root)
                self.assertEqual(convert.call_count, 1)

    def test_manifest_check_finds_missing_maps_in_any_pack(self):
        import json
        base = '/e2r_stream/fast-art/' + art.VERSION
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'real').mkdir()
            (root / 'real' / 'road.color.dds').write_bytes(b'present')
            manifest = {'fields': {'real': {'road': {'baseColorMap': base + '/real/road.color.dds'}},
                                   'pixel': {'rail': {'baseColorMap': base + '/pixel/rail.color.dds'}}},
                        'extra': [{'opacityMap': base + '/real/missing.data.dds'},
                                  {'baseColorMap': '/assets/game-owned.dds'}]}
            (root / 'packs.json').write_text(json.dumps(manifest), encoding='utf8')
            self.assertEqual(art.missing_art(root), {'pixel/rail.color.dds', 'real/missing.data.dds'})

    def test_lua_post_soviet_countries_match_the_look_block(self):
        import re
        import looks
        source = (ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8')
        table = source.split('BLD.postsoviet = {', 1)[1].split('}', 1)[0]
        lua_ids = set(re.findall(r'([a-z]+) = true', table))
        block = next(b for b in looks.BLOCKS if b['id'] == 'postsoviet')
        self.assertEqual(lua_ids, set(block['ids']))

    def test_every_pack_names_only_art_that_ships(self):
        base = '/e2r_stream/fast-art/' + art.VERSION
        shipped = ROOT / 'data/art-distributable' / art.VERSION
        if not shipped.is_dir():
            self.skipTest('no distributable art in this checkout')
        missing = set()
        for pack in art.PACKS:
            for fields in art.pack_fields(pack, base).values():
                for value in fields.values():
                    if isinstance(value, str) and value.startswith(base + '/'):
                        path = shipped / value[len(base) + 1:]
                        if not path.exists() and not path.with_suffix('.dds').exists():
                            missing.add(value)
        self.assertEqual(missing, set())

    def test_factor_is_an_srgb_colour(self):
        # a map's own mean colour needs no tint; half its linear brightness is .73 in sRGB
        self.assertEqual(style._factor((188, 188, 188), .5)[:3], [1.0, 1.0, 1.0])
        half = style._factor((137, 137, 137), .5)[0]
        self.assertAlmostEqual(half, .735, places=2)
        self.assertEqual(style._factor((255, 0, 0), .2), [1.0, 0.0, 0.0, 1])

    def test_real_pack_is_toned_and_the_seasonal_packs_are_not(self):
        base = '/e2r_stream/fast-art/' + art.VERSION
        raw, real = art.pack_fields('real', base, toned=False), art.pack_fields('real', base)
        means = tone.means()

        def albedo(fields, name):
            f, m = fields[name], means[tone.key(fields[name]['baseColorMap'])]
            c = [tone._lin(float(x)) for x in f['baseColorFactor'].split()[:3]]
            rgb = [m[i] * c[i] for i in range(3)]
            return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2], tone._sat(rgb)
        # the sidewalk was twice a stock level's (.51 against ~.27), a white house .82
        for name, top in (('e2rf_sidewalk', .29), ('e2rf_curb', .29), ('e2rf_roof_metal', .37), ('e2rf_hw_white', .51)):
            self.assertGreater(albedo(raw, name)[0], top + .1, name)
            self.assertLessEqual(albedo(real, name)[0], top, name)
        # a footpath's trodden earth is a soil's brown, half a sidewalk's light (fast_tone.FIXED)
        light, _ = albedo(real, 'e2rf_trodden')
        self.assertLess(light, .16)
        f, m = real['e2rf_trodden'], means[tone.key(real['e2rf_trodden']['baseColorMap'])]
        r, g, b = (tone._enc(m[i] * tone._lin(float(x))) for i, x in enumerate(f['baseColorFactor'].split()[:3]))
        self.assertGreater(r, g)
        self.assertGreater(g, b)
        # house paints and grass lose their loudness, glass towers and road paint keep their colour
        for name in ('e2rf_hw_render_ochre', 'e2rf_hw_yellow', 'e2rf_ground', 'e2rf_scrub', 'e2rf_orchard'):
            # (open land is the colour it has from above, fast_tone.SATELLITE: scrub is .35 there)
            self.assertLessEqual(albedo(real, name)[1], .36 if name == 'e2rf_scrub' else .33, name)
            self.assertLess(albedo(real, name)[1], albedo(raw, name)[1], name)
        # open land is the colour the Sentinel-2 composite has for its class (ground_targets.json)
        targets = tone.satellite()
        self.assertGreaterEqual(set(targets), {'ground', 'meadow', 'park', 'orchard', 'scrub', 'wetland', 'forest'})
        for kind, cls in tone.SATELLITE.items():
            f, m = real['e2rf_' + kind], means[tone.key(real['e2rf_' + kind]['baseColorMap'])]
            rgb = [m[i] * tone._lin(float(x)) for i, x in enumerate(f['baseColorFactor'].split()[:3])]
            for got, want in zip(rgb, targets[cls]):
                self.assertAlmostEqual(tone._enc(got), tone._enc(want), delta=.012, msg=kind)
        # the lush grass and the verge move with the common grass: none greener than the picture
        for name in ('e2rf_grass_lush', 'e2rf_edge_grass'):
            f, m = real[name], means[tone.key(real[name]['baseColorMap'])]
            rgb = [m[i] * tone._lin(float(x)) for i, x in enumerate(f['baseColorFactor'].split()[:3])]
            self.assertLess(tone._enc(rgb[1]) - tone._enc(rgb[0]), .04, name)
        for name in ('e2rf_wall_off_blue', 'e2rf_mark', 'e2rf_mark_yellow', 'e2rf_water', 'e2rf_lens_red'):
            self.assertEqual(real[name].get('baseColorFactor'), raw[name].get('baseColorFactor'), name)
        # the level's materials are the real pack: the same tone, or a switch back would change them
        for name in ('e2rf_sidewalk', 'e2rf_ground', 'e2rf_wall_pnl_beige', 'e2rf_hw_white'):
            stage = style.MATERIALS[name]['Stages'][0]
            self.assertEqual(' '.join(f'{c:.3f}' for c in stage['baseColorFactor'][:3]),
                             ' '.join(real[name]['baseColorFactor'].split()[:3]), name)
        # the seasonal packs start from the untoned real pack: their look is unchanged
        with patch.object(fast_packs, 'fields', wraps=fast_packs.fields) as seasonal:
            art.pack_fields('winter', base)
        self.assertEqual(seasonal.call_args[0][2], raw)
        # a map nobody measured keeps its factor
        self.assertIsNone(tone.factor('sidewalk', {'baseColorMap': '/nowhere/x.png', 'baseColorFactor': [1, 1, 1, 1]}))

    def test_building_kinds_fall_back_and_roofs_are_double_sided(self):
        for kind in style.BUILDING_FALLBACK:
            material = style.MATERIALS['e2rf_' + kind]
            self.assertIn('e2rFallback', material)
            old = material['e2rFallback']['Stages'][0]
            self.assertTrue(all(not v.startswith('/assets/materials/tileable/metal/corrugation') for v in old.values()
                                if isinstance(v, str)))
        for kind in style.ROOFS:
            self.assertTrue(style.MATERIALS['e2rf_' + kind]['doubleSided'])
        self.assertFalse(style.MATERIALS['e2rf_roof']['doubleSided'])


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.lua = lua = LuaRuntime()
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          require=function(n) if n=='ge/extensions/e2r/gc' then return {step=function() end} end return {} end
          hptimer=function() return {stop=function() return 1 end, stopAndReset=function() return 1 end} end
          function up(fn, name)
            for i=1,200 do
              local n,v=debug.getupvalue(fn,i)
              if not n then break end
              if n==name then return v end
            end
            error('missing upvalue '..name)
          end
          exposure={autoExposure=true, manualEV=12}
          function object(fields)
            return {fields=fields, getField=function(self,k) return self.fields[k] or '' end,
              setField=function(self,k,_,v) self.fields[k]=tostring(v) end,
              postApply=function() if exposure then exposure.autoExposure=true end end,
              reload=function() end}
          end
          sky=object({elevation='15', azimuth='142', nightColor='0.1 0.1 0.1 1'})
          road=object({roughnessFactor='0.8', emissiveFactor='0 0 0'})
          objects={sunsky=sky, e2rf_road=road}
          scenetree={findObject=function(name)
            if name=='PostEffectLocalExposureObject' then return exposure end
            return objects[name]
          end}
          priorDriver=function(ctx) ctx.sunEl=15; ctx.sunAz=142; ctx.other=true end
          driver=priorDriver
          core_celestial={getDriver=function() return driver end, setDriver=function(fn) driver=fn end}
        ''')
        lua.globals().quality = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/quality.lua').read_text(encoding='utf8'))
        lua.execute("local old=require; require=function(n) if n=='ge/extensions/e2r/quality' then return quality else return old(n) end end")
        lua.globals().mod = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/world.lua').read_text(encoding='utf8'))
        lua.execute('''
          S=up(mod.tick,'S'); S.now=10
          apply=up(up(mod.tick,'beginArrival'),'applyPack')
          again=up(mod.tick,'envAgainStep')
          S.packs={night={e2rf_road={roughnessFactor=.2}}, real={e2rf_road={emissiveFactor='0 0 0'}}}
          S.packEnv={night={exposure=5,authoredSun=true,objects={sunsky={elevation='-25',azimuth='142'}}},
            real={objects={sunsky={elevation='48',azimuth='142'}}}}
        ''')

    def test_celestial_driver_holds_authored_sun_and_restores_previous(self):
        self.lua.execute('''
          apply('night')
          local ctx={}; driver(ctx)
          assert(ctx.sunEl==-25 and ctx.other)
          assert(exposure.autoExposure==false and exposure.manualEV==5)
          S.now=11; again()
          assert(exposure.autoExposure==false)
          apply('real')
          assert(driver==priorDriver and exposure.autoExposure==true and exposure.manualEV==12)
          assert(road.fields.roughnessFactor=='0.8')
          S.now=20; again()
          assert(sky.fields.elevation=='48' and exposure.autoExposure==true)
        ''')

    def test_late_exposure_and_unload_restore(self):
        self.lua.execute('''
          exposure=nil; apply('night'); assert(S.exposurePending)
          exposure={autoExposure=true,manualEV=11}; S.now=10.6; again()
          assert(exposure.manualEV==5 and not exposure.autoExposure)
          mod.onExtensionUnloaded()
          assert(exposure.manualEV==11 and exposure.autoExposure)
          assert(driver==priorDriver and S.envAgain==nil and S.exposurePending==nil)
          assert(sky.fields.elevation=='15' and S.packOrig==nil and S.packsWarm==nil)
        ''')

    def test_a_switch_into_or_out_of_real_builds_the_tiles_again_whole(self):
        # applyTune keeps the road meshes: the road built in the pack before kept its lattice land
        # and paved squares (bare earth under the block in real, lawn at night), style-switch 21.12
        self.lua.execute('''
          local real = true
          local fakeNative = {setRealStyle = function(v) local was = real; real = v ~= false; return was ~= real end}
          local tunes, agains = 0, {}
          for i = 1, 200 do
            local n = debug.getupvalue(apply, i)
            if not n then break end
            if n == 'native' then debug.setupvalue(apply, i, fakeNative) end
            if n == 'applyTune' then debug.setupvalue(apply, i, function(force) tunes = tunes + 1 end) end
          end
          S.packs.toon = {}
          mod.tileAgain = function(key) agains[#agains + 1] = key == nil and 'all' or key; return 0 end
          apply('night'); assert(#agains == 1 and agains[1] == 'all' and tunes == 1, #agains)
          apply('toon'); assert(#agains == 1, 'a switch between two other packs builds nothing')
          apply('real'); assert(#agains == 2 and tunes == 2)
          apply('real'); assert(#agains == 2)
        ''')

    def test_other_driver_is_not_removed_and_older_engine_works(self):
        self.lua.execute('''
          apply('night'); local other=function() end; driver=other
          apply('real'); assert(driver==other)
          core_celestial=nil; apply('night')
          assert(exposure.manualEV==5)
          mod.onExtensionUnloaded(); assert(exposure.manualEV==12)
        ''')

    def test_missing_game_maps_load_the_fallback_material_and_clear_pack_fields(self):
        self.lua.execute('''
          -- an older game: no decal-road maps; the trim's colour map only as a .dds
          FS = {fileExists = function(_, path)
            return not path:find('/decalroad/', 1, true) and not path:find('_curb_trim_01_b.color.png', 1, true)
          end}
          function findUp(name)
            local seen, queue, i = {}, {}, 1
            for _, f in pairs(mod) do if type(f) == 'function' then queue[#queue + 1] = f end end
            while queue[i] do
              local fn = queue[i]; i = i + 1
              if not seen[fn] then
                seen[fn] = true
                for k = 1, 255 do
                  local n, v = debug.getupvalue(fn, k)
                  if not n then break end
                  if n == name then return v end
                  if type(v) == 'function' then queue[#queue + 1] = v end
                end
              end
            end
            error('no upvalue ' .. name)
          end
          materialFor, dropMissingMaps = findUp('materialFor'), findUp('dropMissingMaps')
        ''')
        lua = self.lua
        for kind in ('mark', 'edge_grass', 'curb'):
            material = lua.table_from(lua_table(lua, style.MATERIALS['e2rf_' + kind]))
            loaded = lua.globals().materialFor(material)
            if kind == 'mark':
                # the line paint ships with the planet: no older game lacks it
                self.assertTrue(str(loaded.Stages[1].baseColorMap).startswith('/e2r_stream/fast-art/'))
            elif kind == 'curb':
                # every trim map is there (the colour map as its .dds): the decal look stays
                self.assertTrue(str(loaded.Stages[1].baseColorMap).endswith('_curb_trim_01_b.color.png'))
            else:
                self.assertIsNotNone(loaded.Stages[1].diffuseColor, kind)
                self.assertIsNone(loaded.Stages[1].baseColorMap, kind)
            self.assertIsNone(loaded.e2rFallback)
        road = lua.globals().materialFor(lua.table_from(lua_table(lua, style.MATERIALS['e2rf_road'])))
        self.assertTrue(str(road.Stages[1].baseColorMap).startswith('/e2r_stream/fast-art/'))
        fields = lua_table(lua, {'e2rf_mark': dict(style.TEXTURES['line_worn'], baseColorFactor='1 1 1 1'),
                                 'e2rf_pk_real_mark': {'Stages': [dict(style.TEXTURES['line_worn'])]}})
        cleared = lua.globals().dropMissingMaps(lua.table_from(fields))
        self.assertEqual(cleared.e2rf_mark.baseColorMap, '')
        self.assertEqual(cleared.e2rf_mark.baseColorFactor, '1 1 1 1')
        self.assertIsNone(cleared.e2rf_pk_real_mark.Stages[1].opacityMap)

    def test_rapid_switch_preserves_pending_material_reloads(self):
        self.lua.execute('''
          S.packs.second={e2rf_road={roughnessFactor=.2}}
          S.packEnv.second=S.packEnv.night
          apply('night'); assert(#S.reloadQueue==1)
          apply('second'); assert(#S.reloadQueue==1)
          apply('real'); assert(#S.reloadQueue==1)
          assert(road.fields.roughnessFactor=='0.8')
          S.now=30; again()
          assert(driver==priorDriver and exposure.autoExposure==true)
        ''')


if __name__ == '__main__':
    unittest.main()
