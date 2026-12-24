"""The engine's grass on a hidden terrain block (mod/lua/ge/extensions/e2r/turf.lua, earthng/turf_art.py):
what can be checked outside the game. Needs lupa."""
import json
import struct
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import turf_art

try:
    from lupa.luajit21 import LuaRuntime
except ImportError:
    LuaRuntime = None

LUA = HERE.parent / 'mod/lua/ge/extensions/e2r'


class LevelFilesTests(unittest.TestCase):
    def test_the_level_has_a_material_for_every_layer_and_their_maps(self):
        files = turf_art.level_files('e2r_world')
        defs = json.loads(files['levels/e2r_world/art/terrains/main.materials.json'])
        names = [name for name, _ in turf_art.LAYERS]
        self.assertEqual(names[0], 'e2rTurfNone')
        for name, ground in turf_art.LAYERS:
            m = defs[name]
            self.assertEqual((m['class'], m['internalName'], m['groundmodelName']), ('TerrainMaterial', name, ground))
            for key, value in m.items():
                if key.endswith('Tex'):
                    self.assertIn(value.lstrip('/'), files, key)
        texture_set = defs[turf_art.TEXTURE_SET]
        self.assertEqual(texture_set['class'], 'TerrainMaterialTextureSet')
        self.assertEqual(texture_set['baseTexSize'], [turf_art.SIZE] * 2)
        # every object keeps its id from build to build
        again = json.loads(turf_art.level_files('e2r_world')['levels/e2r_world/art/terrains/main.materials.json'])
        self.assertEqual({k: v['persistentId'] for k, v in defs.items()}, {k: v['persistentId'] for k, v in again.items()})
        self.assertEqual(len({v['persistentId'] for v in defs.values()}), len(defs))

    def test_the_planet_carries_them(self):
        import build_mod
        files = build_mod.level_files('en')
        self.assertIn('levels/e2r_world/art/terrains/main.materials.json', files)
        self.assertIn('levels/e2r_world/art/terrains/turf_b.png', files)


def _game_levels():
    try:
        import fast_art
        root = fast_art.game_dir()
    except Exception:
        return None
    levels = root and root / 'content' / 'levels'
    return levels if levels and levels.is_dir() else None


@unittest.skipIf(LuaRuntime is None, 'needs lupa.luajit21')
@unittest.skipIf(_game_levels() is None, 'needs the game: its levels hold the stock covers')
class StockReachTests(unittest.TestCase):
    """What the stock definitions say, read from the game's own level files."""

    def setUp(self):
        import zipfile
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.turf = self.lua.execute((LUA / 'turf.lua').read_text(encoding='utf8'))
        self.zips = {p.stem.lower(): p for p in _game_levels().glob('*.zip')}
        self.zipfile, self.cache = zipfile, {}

    def stock(self, source, src):
        items = self.turf.SOURCES[source]['items'].strip('/')
        if items not in self.cache:
            with self.zipfile.ZipFile(self.zips[items.split('/')[1].lower()]) as z:
                name = next(n for n in z.namelist() if n.lower() == items.lower())
                defs = {}
                for line in z.read(name).decode('utf-8', 'replace').splitlines():
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if d.get('class') == 'GroundCover':
                        defs[d.get('name')] = d
            self.cache[items] = defs
        return self.cache[items].get(src)

    def test_every_open_layers_grass_reaches_past_the_close_covers(self):
        # (17.12, the user from a summit: the patch the grass grows on had a clear edge. The close
        # covers end at 50-60 m, and the dry moor had nothing past them.)
        reach = self.turf.FAR_REACH
        self.assertGreaterEqual(reach, 90)
        for name, defs in self.turf.SETS.items():
            for layer in ('e2rTurfGrass', 'e2rTurfLush', 'e2rTurfDry'):
                radii = []
                for d in defs.values():
                    if d.layer != layer or d.still:
                        continue
                    stock = self.stock(d.source, d.src)
                    self.assertIsNotNone(stock, (name, d.source, d.src))
                    radii.append((d.fields and d.fields.radius) or stock.get('radius') or 0)
                if radii:
                    self.assertGreaterEqual(max(radii), reach, (name, layer, radii))


@unittest.skipIf(LuaRuntime is None, 'needs lupa.luajit21')
class TurfTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.turf = self.lua.execute((LUA / 'turf.lua').read_text(encoding='utf8'))
        # outside the game: the level's layers are taken as there
        self.turf.readyState = True
        self.lua.execute('function HEX(s) return (s:gsub(".", function(c) return string.format("%02x", c:byte()) end)) end')

    def patch(self, x, y, samples):
        """A lawn patch as generator.lua lawnCarpet makes it: (slot + flags, z, gx, gy) a square."""
        flat = [v for sample in samples for v in sample]
        return self.lua.table_from({'x': x, 'y': y, 'samples': self.lua.table_from(flat)})

    def test_layers_are_the_levels_materials_in_order(self):
        self.assertEqual(list(self.turf.LAYERS.values()), [name for name, _ in turf_art.LAYERS])
        self.assertEqual(self.turf.TEXTURE_SET, turf_art.TEXTURE_SET)

    def test_a_samples_flags_pick_its_layer(self):
        layer = self.turf.layerOf
        self.assertEqual([layer(f) for f in (0, 16, 32, 64, 128, 128 + 256, 16 + 32)], [1, 2, 3, 4, 14, 14, 3])
        self.assertEqual(self.turf.LAYERS[layer(128) + 1], 'e2rTurfTown', 'a field in rows is no flowering meadow')
        self.turf.townLayers = False        # a planet without a town's lawn
        self.assertEqual(layer(128), 2)

    def test_the_block_sits_on_the_lawns_lattice_round_the_car(self):
        x0, y0 = self.turf.originFor(1234.5, -987.0)
        self.assertEqual((x0 % 8, y0 % 8), (0, 0))
        span = (self.turf.N - 1) * self.turf.SQUARE
        self.assertLess(abs(x0 + span / 2 - 1234.5), 4.01)
        self.assertLess(abs(y0 + span / 2 + 987.0), 4.01)

    def gather(self, x0, y0):
        read = self.lua.eval('''function(turf, x0, y0)
          local heights, layers, base, range, squares = turf.gather(x0, y0)
          if not heights then return nil end
          local N = turf.N
          return {base = base, range = range, squares = squares,
            h = function(cx, cy) return turf.hAt(heights, cy * N + cx) end, l = function(cx, cy) return turf.lAt(layers, cy * N + cx) end,
            ter = function() return HEX(turf.terBytes(heights, layers)) end}
        end''')
        return read(self.turf, x0, y0)

    def test_a_patch_becomes_squares_of_its_layer_at_the_grounds_height(self):
        tile = self.lua.table()
        # two squares of a patch at (800, 400): the common lawn on a slope to the east, a lush one
        self.assertTrue(self.turf.take(tile, self.patch(800, 400, [(0, 100.0, .1, 0), (5 + 16, 101.0, 0, 0)])))
        out = self.gather(0, 0)
        self.assertEqual(out.squares, 2)
        cx, cy = 400, 200
        self.assertEqual(out.l(cx, cy), 1)
        self.assertEqual(out.l(cx + 1, cy + 1), 2)
        self.assertEqual(out.l(cx + 2, cy), 0)
        self.assertEqual(out.l(cx - 1, cy), 0)

        def z(v):
            return out.base + v * out.range / 65535
        sink = self.turf.SINK
        # the first square's corners lie on its plane: 10 % up to the east, a square is 2 m
        self.assertAlmostEqual(z(out.h(cx, cy)), 100 - .1 - sink, delta=.01)
        self.assertAlmostEqual(z(out.h(cx, cy + 1)), 100 - .1 - sink, delta=.01)
        # the corner it shares with the lush square takes the lower of the two (100.1 and 101)
        self.assertAlmostEqual(z(out.h(cx + 1, cy + 1)), 100 + .1 - sink, delta=.01)
        self.assertAlmostEqual(z(out.h(cx + 2, cy + 2)), 101 - sink, delta=.01)
        # nothing is over the ground, and where there is no lawn the block lies far under it
        self.assertEqual(out.h(cx + 5, cy + 5), 0)
        self.assertLessEqual(out.base, 100 - self.turf.DEEP)
        self.assertGreater(out.base + out.range, 101)

    def test_the_range_grows_with_the_relief_and_patches_outside_are_left(self):
        tile = self.lua.table()
        self.turf.take(tile, self.patch(80, 80, [(0, 10.0, 0, 0)]))
        self.turf.take(tile, self.patch(400, 400, [(0, 290.0, 0, 0)]))
        self.turf.take(tile, self.patch(-64, 80, [(0, 5000.0, 0, 0)]))     # west of the block
        self.turf.take(tile, self.patch(1016, 80, [(0, 5000.0, 0, 0)]))    # across its east edge
        out = self.gather(0, 0)
        self.assertEqual(out.squares, 2)
        self.assertEqual(out.range, 512)
        self.assertEqual(self.gather(4000, 4000), None)

    def test_a_tile_that_goes_takes_its_lawn_with_it(self):
        a, b = self.lua.table(), self.lua.table()
        self.turf.take(a, self.patch(80, 80, [(0, 10.0, 0, 0)]))
        self.turf.take(b, self.patch(160, 80, [(0, 10.0, 0, 0), (1, 10.0, 0, 0)]))
        self.assertEqual(self.gather(0, 0).squares, 3)
        self.turf.remove(a)
        self.assertEqual(self.gather(0, 0).squares, 2)
        self.turf.remove(b)
        self.assertIsNone(self.gather(0, 0))

    def test_new_lawn_at_the_same_place_is_a_patch_of_the_samples_that_changed(self):
        run = self.lua.eval('''function(turf, add)
          local tile = {}
          turf.take(tile, add(80, 80, 10.0))
          local h0, l0, base, range = turf.gather(0, 0)
          local keep = {base = base, range = range}
          -- a second patch 600 m away: the block keeps its scale, and only its samples differ
          turf.take(tile, add(600, 600, 12.0))
          local h1, l1, b1, r1, squares, kept = turf.gather(0, 0, nil, keep)
          local chunks, n = turf.diff(h0, l0, h1, l1)
          local N, C = turf.N, turf.PATCH_CHUNK
          local inside = true
          for _, c in ipairs(chunks) do
            for _, k in ipairs(c[5]) do
              local x, y = k % N, math.floor(k / N)
              if x < c[1] or x > c[3] or y < c[2] or y > c[4] then inside = false end
            end
          end
          -- lawn far over the block's top: written whole again
          turf.take(tile, add(300, 300, base + range + 50))
          local _, _, b2, r2, _, kept2 = turf.gather(0, 0, nil, keep)
          turf.PATCH_MAX = 3
          local none, many = turf.diff(h0, l0, h1, l1)
          return {kept = kept, same = b1 == base and r1 == range, chunks = #chunks, n = n, inside = inside,
            first = chunks[1][1] .. ',' .. chunks[1][2], kept2 = kept2, grew = r2 > range, none = none == nil, many = many}
        end''')
        add = self.lua.eval('''function(x, y, z) return {x = x, y = y, samples = {0, z, 0, 0}} end''')
        out = run(self.turf, add)
        self.assertTrue(out.kept)
        self.assertTrue(out.same)
        # one square: its four corner heights and its layer, all in the chunk at (300, 300)
        self.assertEqual(out.n, 4)
        self.assertEqual(out.chunks, 1)
        self.assertEqual(out.first, '288,288')
        self.assertTrue(out.inside)
        self.assertFalse(out.kept2)
        self.assertTrue(out.grew)
        self.assertTrue(out.none)
        self.assertEqual(out.many, 4)

    def test_a_move_regrows_only_the_chunks_near_the_car_whose_lawn_changed(self):
        run = self.lua.eval('''function(turf, add)
          local tile = {}
          turf.take(tile, add(480, 480, 10.0))
          local h0, l0, base0, range0 = turf.gather(0, 0)
          local old = {x0 = 0, y0 = 0, heights = h0, layers = l0, base = base0, range = range0}
          -- new lawn lower down (the moved block's base falls with it) near the car, and far off
          turf.take(tile, add(520, 520, 5.0))
          turf.take(tile, add(900, 100, 10.0))
          local h1, l1, base1, range1 = turf.gather(64, 0)
          local chunks, n = turf.moveDiff(old, 64, 0, h1, l1, base1, range1, 500, 500, 120)
          -- the same block again, nothing changed
          local _, none = turf.moveDiff({x0 = 64, y0 = 0, heights = h1, layers = l1, base = base1, range = range1},
            64, 0, h1, l1, base1, range1, 500, 500, 120)
          -- (3.12) the old block's in-place patch had the new square in already when the move came:
          -- the chunks it did (their grass grown again) count as its rows; one it had not reached does not
          local hp, lp, _, _, _, kept = turf.gather(0, 0, nil, {base = base0, range = range0})
          local C = turf.PATCH_CHUNK
          local per = math.floor((turf.N + C - 1) / C)
          local all, other = {}, {[0] = true}
          for id = 0, per * per - 1 do all[id] = true end
          local _, withPatch = turf.moveDiff(old, 64, 0, h1, l1, base1, range1, 500, 500, 120, nil,
            {heights = hp, layers = lp, done = all})
          local _, notReached = turf.moveDiff(old, 64, 0, h1, l1, base1, range1, 500, 500, 120, nil,
            {heights = hp, layers = lp, done = other})
          return {n = n, first = chunks[1] and table.concat({chunks[1][1], chunks[1][2], chunks[1][3], chunks[1][4]}, ','),
            moved = base1 ~= base0, none = none, kept = kept, withPatch = withPatch, notReached = notReached}
        end''')
        add = self.lua.eval('''function(x, y, z) return {x = x, y = y, samples = {0, z, 0, 0}} end''')
        out = run(self.turf, add)
        # the old lawn stands where it stood although the base moved: only the new square's chunk
        self.assertTrue(out.moved)
        self.assertEqual(out.n, 1)
        c = self.turf.PATCH_CHUNK
        self.assertEqual(out.first, f'224,256,{224 + c},{256 + c}')
        self.assertEqual(out.none, 0)
        self.assertTrue(out.kept)
        self.assertEqual(out.withPatch, 0)
        self.assertEqual(out.notReached, 1)

    def test_the_terrain_file_is_the_games_format(self):
        tile = self.lua.table()
        self.turf.take(tile, self.patch(8, 16, [(0, 50.0, 0, 0)]))
        out = self.gather(0, 0)
        data = bytes.fromhex(out.ter())
        n = self.turf.N
        # version 9, size, heights (2 bytes a sample), layers (1), the material names (a stock level's file)
        self.assertEqual(data[0], 9)
        self.assertEqual(struct.unpack_from('<I', data, 1)[0], n)
        at = 5 + n * n * 3
        self.assertEqual(struct.unpack_from('<I', data, at)[0], len(turf_art.LAYERS))
        at += 4
        names = []
        for _ in turf_art.LAYERS:
            names.append(data[at + 1:at + 1 + data[at]].decode())
            at += 1 + data[at]
        self.assertEqual(names, [name for name, _ in turf_art.LAYERS])
        self.assertEqual(at, len(data))
        # the square (4, 8): its layer, and its south-west corner's height in the row-by-row maps
        cx, cy = 4, 8
        self.assertEqual(data[5 + n * n * 2 + cy * n + cx], 1)
        self.assertEqual(struct.unpack_from('<H', data, 5 + 2 * (cy * n + cx))[0], out.h(cx, cy))
        self.assertGreater(out.h(cx, cy), 0)

    def test_stock_ground_cover_is_bound_to_our_layer_and_thinned(self):
        null = object()
        stock = self.lua.table_from({
            'name': 'small_grass_close', 'class': 'GroundCover', 'maxElements': 306000, 'radius': 50, 'dissolveRadius': 30,
            'material': 'm_grass_green_short_01', 'position': self.lua.table_from([1, 2, 3]),
            'Types': self.lua.table_from([
                self.lua.table_from({'layer': 'Grass', 'sizeMax': .3, 'billboardUVs': self.lua.table_from([0, .5, 1, .25])}),
                self.lua.table_from({'layer': 'RockyDirt', 'sizeMax': .5}),
                self.lua.table_from({'layer': '', 'sizeMax': .1})])})
        calls = self.turf.fieldsFor(stock, 'e2rTurfGrass', .25, 1.5, null)
        got = {(c[1], c[2]): c[3] for c in calls.values()}
        self.assertEqual(got[('maxElements', 0)], '76500')
        self.assertEqual(got[('radius', 0)], '75')
        self.assertEqual(got[('dissolveRadius', 0)], '45')
        self.assertEqual(got[('material', 0)], 'm_grass_green_short_01')
        # every type that grew on some stock layer grows on ours; an empty one stays empty
        self.assertEqual((got[('layer', 0)], got[('layer', 1)], got[('layer', 2)]), ('e2rTurfGrass', 'e2rTurfGrass', ''))
        self.assertEqual(got[('billboardUVs', 0)], '0 0.5 1 0.25')
        # the stock object's own name and place are not copied
        self.assertNotIn(('name', 0), got)
        self.assertNotIn(('position', 0), got)

    def test_a_mown_lawn_grows_its_short_types_alone_and_smaller(self):
        null = object()
        types = [self.lua.table_from({'layer': 'Grass', 'sizeMin': .15, 'sizeMax': .3}),
                 self.lua.table_from({'layer': 'Grass2', 'sizeMin': .6, 'sizeMax': 1.2})]
        stock = self.lua.table_from({'name': 'small_grass_close', 'class': 'GroundCover', 'maxElements': 1000,
                                     'Types': self.lua.table_from(types)})
        got = {(c[1], c[2]): c[3] for c in self.turf.fieldsFor(stock, 'e2rTurfTown', 1, 1, null, .6, .35).values()}
        self.assertEqual((got[('layer', 0)], got[('layer', 1)]), ('e2rTurfTown', ''))
        self.assertAlmostEqual(float(got[('sizeMax', 0)]), .18)
        town = [d for d in self.turf.TOWN.values() if d.layer == 'e2rTurfTown' and d.name == 'small_grass_town'][0]
        self.assertEqual(town.short, .35)
        self.assertEqual(self.turf.SIZE[town.name], .6)

    def test_a_sparse_herbs_billboards_are_drawn_smaller(self):
        null = object()
        types = [self.lua.table_from({'layer': 'forest_floor', 'sizeMin': .3, 'sizeMax': .5}) for _ in range(2)]
        stock = self.lua.table_from({'name': 'Forest_weed', 'class': 'GroundCover', 'maxElements': 1000,
                                     'Types': self.lua.table_from(types)})
        got = {(c[1], c[2]): c[3] for c in self.turf.fieldsFor(stock, 'e2rTurfPine', 1, 1, null).values()}
        # the SSAO's square under each herb: Weed2's size, not 0.3-0.5 m
        self.assertAlmostEqual(float(got[('sizeMin', 1)]), .165)
        self.assertAlmostEqual(float(got[('sizeMax', 0)]), .275)
        self.assertEqual(got[('layer', 1)], 'e2rTurfPine')
        other = self.lua.table_from({'name': 'Weed2', 'class': 'GroundCover', 'Types': self.lua.table_from(
            [self.lua.table_from({'layer': 'Forest', 'sizeMax': .3})])})
        got = {(c[1], c[2]): c[3] for c in self.turf.fieldsFor(other, 'e2rTurfPine', 1, 1, null).values()}
        self.assertAlmostEqual(float(got[('sizeMax', 0)]), .3)

    def test_the_american_dry_steppe_has_its_own_set(self):
        place = self.lua.eval('function(group, west) return {group = group, west = west} end')
        self.assertEqual(self.turf.setOf(place('steppe', True)), 'basin')
        self.assertEqual(self.turf.setOf(place('steppe', False)), 'steppe')
        # every set's definitions come from a known level, and the basin has no flowers in drifts
        for name, defs in self.turf.SETS.items():
            for d in defs.values():
                self.assertIsNotNone(self.turf.SOURCES[d.source], (name, d.source))
        srcs = {d.src for d in self.turf.SETS.basin.values() if d.layer != 'e2rTurfVerge'}
        self.assertFalse({s for s in srcs if 'flower' in s.lower()})
        # its roadside is the dry lands'
        self.assertIn('small_dry_verge', {d.name for d in self.turf.SETS.basin.values()})

    def test_off_or_without_the_levels_layers_the_lawn_keeps_its_tufts(self):
        tile = self.lua.table()
        self.turf.readyState = False
        self.assertFalse(self.turf.take(tile, self.patch(8, 16, [(0, 50.0, 0, 0)])))
        self.turf.readyState = True
        self.turf.enabled = False
        self.assertFalse(self.turf.take(tile, self.patch(8, 16, [(0, 50.0, 0, 0)])))
        self.assertFalse(self.turf.active())

    def test_only_the_real_pack_grows_it(self):
        self.lua.execute('scenetree = {findObject = function() return nil end}')
        tile = self.lua.table()
        self.assertTrue(self.turf.take(tile, self.patch(8, 16, [(0, 50.0, 0, 0)])))
        # another texture pack: the lawn held is let go (its tiles are built again as tufts)
        self.turf.setReal(False)
        self.assertFalse(self.turf.active())
        self.assertIsNone(self.gather(0, 0))
        self.assertFalse(self.turf.take(tile, self.patch(8, 16, [(0, 50.0, 0, 0)])))
        self.turf.setReal(True)
        self.assertTrue(self.turf.take(tile, self.patch(8, 16, [(0, 50.0, 0, 0)])))
        self.assertEqual(self.gather(0, 0).squares, 1)

    def test_new_lawn_counts_only_near_the_car(self):
        tile = self.lua.table()
        self.assertFalse(self.turf.freshNear(100, 100))
        self.turf.take(tile, self.patch(400, 96, [(0, 50.0, 0, 0)]))
        # 300 m away: the grass does not reach it, the block's next move will take it
        self.assertFalse(self.turf.freshNear(100, 100))
        self.assertTrue(self.turf.freshNear(300, 100))
        self.turf.take(tile, self.patch(-64, 96, [(0, 50.0, 0, 0)]))
        self.assertTrue(self.turf.freshNear(100, 100))

    def test_the_qualitys_grass_settings_scale_it(self):
        f = self.turf.factors
        self.assertTrue(self.turf.setAmount('high'))
        self.assertEqual(f(self.lua.table_from({'grassM': 100, 'grassBudget': 9000})), (1, 1))
        density, distance = f(self.lua.table_from({'grassM': 45, 'grassBudget': 600}))
        self.assertAlmostEqual(density, .3)
        self.assertAlmostEqual(distance, .6)
        density, distance = f(self.lua.table_from({'grassM': 220, 'grassBudget': 14000}))
        self.assertAlmostEqual(density, 1.5)
        self.assertAlmostEqual(distance, 1.4)
        # no grass asked for at all
        self.assertEqual(f(self.lua.table_from({'grassM': 0, 'grassBudget': 9000})), (0, 0))

    def test_the_players_amount_of_grass_scales_the_qualitys(self):
        # (16.12, the user: off, little, medium, a lot over the quality; little by default for now)
        f, q = self.turf.factors, self.lua.table_from({'grassM': 100, 'grassBudget': 9000})
        self.assertEqual(self.turf.amount, 'low')
        self.assertAlmostEqual(f(q)[0], .3)
        self.assertTrue(self.turf.setAmount('medium'))
        self.assertAlmostEqual(f(q)[0], .65)
        self.assertFalse(self.turf.setAmount('medium'))       # the same: nothing to make again
        self.assertFalse(self.turf.setAmount('plenty'))       # not a name
        self.assertTrue(self.turf.setAmount('off'))
        self.assertEqual(f(q), (0, 0))
        self.assertIsNone(self.turf.tune)                     # M.step reads the factors again


if __name__ == '__main__':
    unittest.main()


# generator.lua VEG.GRID.codes: a grid's layer byte is the index of its flag here
CODES = [0, 16, 32, 64, 128, 384, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072, 262144]


@unittest.skipIf(LuaRuntime is None, 'needs lupa.luajit21')
class GroundBlockTests(unittest.TestCase):
    """The block that is the land itself, from the near tiles' grids (turf.lua GROUND v2, 2.12)."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.turf = self.lua.execute((LUA / 'turf.lua').read_text(encoding='utf8'))
        self.turf.readyState = True
        self.turf.setGround(True)
        # a small block for the tests: 64 samples, 126 m
        self.turf.N = 64

    def grid(self, x0, y0, size, z, code=1, relief=0, hole=None, rise=0.0):
        """A tile's grid as generator.lua VEG.groundGrid makes it: every sample at z (m, its relief
        `relief` units of 2 cm included), layer `code`; `rise` m a sample higher eastward."""
        n = size // 2 + 1
        base, rng = int(z) - 1 - int(abs(rise) * n + 1), 64 + int(2 * abs(rise) * n + 2)
        qs = [round((z + rise * (k % n) - base) * 65535 / rng) for k in range(n * n)]
        layers = bytearray([code] * (n * n))
        if hole is not None:
            layers[hole[1] * n + hole[0]] = 255
        return self.lua.table_from({'x0': x0, 'y0': y0, 'n': n, 'step': 2, 'size': size, 'base': base, 'range': rng,
                                    'heights': struct.pack('<%dH' % (n * n), *qs),
                                    'layers': bytes(layers), 'relief8': bytes([relief & 255] * (n * n)),
                                    'codes': self.lua.table_from(CODES), 'hole': 255, 'relief': .02})

    def gather(self, x0=0, y0=0):
        read = self.lua.eval('''function(turf, x0, y0)
          local heights, layers, base, range, squares, kept, held = turf.gatherGround(x0, y0)
          if not heights then return nil end
          local N, keys = turf.N, {}
          for key in pairs(held) do keys[#keys + 1] = key end
          table.sort(keys)
          return {squares = squares, held = keys, base = base,
            z = function(cx, cy) local q = turf.hAt(heights, cy * N + cx); return q > 0 and base + q * range / 65535 or nil end,
            l = function(cx, cy) return turf.lAt(layers, cy * N + cx) end}
        end''')
        return read(self.turf, x0, y0)

    def test_a_tiles_grid_becomes_the_blocks_samples(self):
        self.turf.APRON.rows = 3
        self.assertTrue(self.turf.takeGround('a', self.grid(40, 40, 40, 100.5, code=1)))
        out = self.gather()
        self.assertEqual(list(out.held.values()), ['a'])
        self.assertEqual(out.squares, 21 * 21)
        sink = self.turf.SINK
        # the tile's corner at (40, 40) is the block's sample (20, 20); its layer the flag's (16: lush)
        self.assertAlmostEqual(out.z(30, 30), 100.5 - sink, delta=.003)
        self.assertEqual(out.l(30, 30), self.turf.layerOf(16))
        # the row past an edge with no tile beside it lies SKIRT m under the edge, the apron's on
        # (level land: `drop` a square lower each); past it the floor
        drop = self.turf.APRON.drop
        self.assertAlmostEqual(out.z(19, 30), 100.5 - sink - self.turf.SKIRT, delta=.003)
        self.assertAlmostEqual(out.z(30, 41), 100.5 - sink - self.turf.SKIRT, delta=.003)
        self.assertAlmostEqual(out.z(17, 30), 100.5 - sink - self.turf.SKIRT - 2 * drop, delta=.003)
        self.assertIsNone(out.z(16, 30))
        self.assertLessEqual(out.base, 100 - self.turf.DEEP)

    def test_the_blocks_samples_are_rows_of_strings_and_a_new_tile_changes_only_its_rows(self):
        # (3.12: FFI arrays are not compiled by the game's LuaJIT, 42 ns an element; earthng/probe/jit_ffi_forms.lua)
        self.turf.APRON.rows = 1
        self.turf.takeGround('a', self.grid(40, 40, 40, 100.5, code=1))
        run = self.lua.eval('''function(turf, b)
          local N = turf.N
          local h, l, base, range = turf.gatherGround(0, 0)
          local shaped = #h == N and #l == N
          for y = 1, N do shaped = shaped and type(h[y]) == 'string' and #h[y] == 2 * N and #l[y] == N end
          turf.takeGround('b', b)
          local h2, l2 = turf.gatherGround(0, 0, nil, {heights = h, layers = l, base = base, range = range})
          local changed, first, last = 0, nil, nil
          for y = 1, N do
            if h2[y] ~= h[y] or l2[y] ~= l[y] then changed = changed + 1; first = first or y - 1; last = y - 1 end
          end
          local _, n = turf.diff(h, l, h2, l2)
          return {shaped = shaped, changed = changed, first = first, last = last, n = n, ter = #turf.terBytes(h2, l2)}
        end''')
        out = run(self.turf, self.grid(80, 80, 40, 100.5, code=1))
        self.assertTrue(out.shaped)
        # the new tile's rows 40..60 and its skirts on either side, nothing else
        self.assertEqual((out.changed, out.first, out.last), (23, 39, 61))
        self.assertGreater(out.n, 21 * 21)
        N = self.turf.N
        self.assertGreaterEqual(out.ter, 5 + 3 * N * N + 4)

    def test_the_block_has_room_for_lower_and_higher_land_to_come(self):
        # (3.12: lower land coming in wrote the whole block again at its own place)
        self.turf.takeGround('a', self.grid(40, 40, 40, 100.5))
        out = self.gather()
        room = self.turf.GROUND_SET.room
        self.assertLessEqual(out.base, 100.5 - self.turf.DEEP - room)
        keep = self.lua.eval('function(turf) local h, l, base, range = turf.gatherGround(0, 0); '
                             'return {heights = h, base = base, range = range} end')(self.turf)
        self.turf.takeGround('b', self.grid(0, 40, 40, 100.5 - room + 5))
        self.turf.takeGround('c', self.grid(80, 40, 40, 100.5 + room - 5))
        kept = self.lua.eval('function(turf, keep) return select(6, turf.gatherGround(0, 0, nil, keep)) end')(self.turf, keep)
        self.assertTrue(kept)

    def test_the_patch_left_is_put_nearest_the_car_again(self):
        P = self.lua.eval('''function()
          local chunks = {}
          for i = 0, 9 do chunks[#chunks + 1] = {i * 16, 0, i * 16 + 16, 16, {}} end
          return {chunks = chunks, i = 3}
        end''')()
        self.turf.resort(P, 0, 0, 300, 16)     # the car at chunk 9's end
        order = [P.chunks[k][1] // 16 for k in range(1, 11)]
        self.assertEqual(order[:2], [0, 1])    # done already: left where they are
        self.assertEqual(order[2:], [9, 8, 7, 6, 5, 4, 3, 2])
        P.j = 5                                # chunk 3 (now 9) half in: it stays the next
        self.turf.resort(P, 0, 0, 0, 16)
        order = [P.chunks[k][1] // 16 for k in range(1, 11)]
        self.assertEqual(order[2], 9)
        self.assertEqual(order[3:], [2, 3, 4, 5, 6, 7, 8])

    # A stand-in for the engine's TerrainBlock: the samples it was given, by file and one by one.
    ENGINE = '''function(turf, calls)
      local N, saved = turf.N, nil
      local E = {h = {}, l = {}, range = 0, grids = 0}
      local tb = {}
      local function load()
        for k = 0, N * N - 1 do
          E.h[k] = saved:byte(6 + 2 * k) + saved:byte(7 + 2 * k) * 256
          E.l[k] = saved:byte(6 + 2 * N * N + k)
        end
      end
      function tb:setName() end
      function tb:setField(name, _, value) if name == 'maxHeight' then E.range = tonumber(value) end end
      function tb:registerObject() E.there = true; load() end
      function tb:postApply() load() end
      function tb:setPosition(p) E.pos = p end
      function tb:setRenderEnabled() end
      function tb:setHeightGrid(x, y, z) E.h[y * N + x] = math.floor(z * 65535 / E.range + .5) end
      function tb:setMaterialIdx(x, y, idx) E.l[y * N + x] = idx end
      function tb:updateGrid() E.grids = E.grids + 1 end
      function tb:updateGridMaterials() end
      TerrainBlock = function() return tb end
      vec3 = function(x, y, z) return {x = x, y = y, z = z} end
      hptimer = function() return {stop = function() return 0 end} end
      log = function(...) E.log = table.concat({...}, ' ') end
      FS = {directoryExists = function() return true end, removeFile = function() end}
      io = {open = function() return {write = function(_, bytes) saved = bytes end, close = function() end} end}
      scenetree = {findObject = function() return E.there and tb or nil end, MissionGroup = {addObject = function() end}}
      turf.DEFS, turf.PATCH_CALLS, turf.PERIOD = {}, calls, 0
      -- the block in the game is what a gathering of the tiles as they are now gives
      E.right = function()
        local heights, layers, base, range = turf.gatherGround(E.pos.x, E.pos.y, nil, {base = E.pos.z, range = E.range})
        if base ~= E.pos.z or range ~= E.range then return 'scale' end
        for k = 0, N * N - 1 do
          if turf.hAt(heights, k) ~= E.h[k] then return 'height ' .. k % N .. ' ' .. math.floor(k / N) end
          if turf.lAt(layers, k) ~= E.l[k] then return 'layer ' .. k % N .. ' ' .. math.floor(k / N) end
        end
        return 'same'
      end
      return E
    end'''

    def run_steps(self, n, at=0.0, x=0.0, y=0.0):
        for k in range(n):
            self.turf.step(self.lua.table_from({'x': x, 'y': y, 'z': 100.0}), at + k * .1, None)
        return at + n * .1

    def test_land_that_comes_beside_the_car_joins_the_patch_under_way(self):
        # (22.12: it waited for the patch's end, 11-26 s of the first drive, and the car fell
        # through the grass of the next tile onto the net under it)
        turf, E = self.turf, self.lua.eval(self.ENGINE)(self.turf, 150)
        turf.takeGround('a', self.grid(-60, -60, 40, 100.0))
        at = self.run_steps(4)
        self.assertEqual((E.right(), turf.holds('a')), ('same', True))
        turf.takeGround('b', self.grid(-20, -60, 40, 101.0, code=2))
        at = self.run_steps(6, at)
        self.assertNotEqual(E.right(), 'same')                    # the patch is under way
        self.assertFalse(turf.holds('b'))
        # the tile the car is on; one that went meanwhile goes with it, its samples back at the floor
        turf.takeGround('c', self.grid(-20, -20, 40, 102.0))
        turf.removeGround('a')
        at = self.run_steps(3, at)
        joined = list(turf.stats.eventLog.values())
        self.assertTrue(any(str(e).startswith('patch+') for e in joined), joined)
        self.assertFalse(turf.holds('c'))                         # not before every sample is in
        self.run_steps(200, at)
        self.assertEqual(E.right(), 'same')
        self.assertTrue(turf.holds('b') and turf.holds('c'))
        self.assertIsNone(E.log)

    def test_land_far_from_the_car_waits_for_the_patchs_end(self):
        turf = self.turf
        self.lua.eval(self.ENGINE)(turf, 150)
        turf.takeGround('a', self.grid(-60, -60, 40, 100.0))
        at = self.run_steps(4)
        turf.takeGround('b', self.grid(-20, -60, 40, 101.0))
        self.run_steps(3, at)
        turf.takeGround('c', self.grid(20, 20, 40, 102.0))
        turf.AHEAD.least = 30
        self.assertTrue(turf.landWanted(0, 0, 0))                 # 28 m to its corner
        self.assertTrue(turf.landWanted(-10, 0, 20))              # and by the speed
        turf.AHEAD.least = 20
        self.assertFalse(turf.landWanted(0, 0, 0))
        self.assertFalse(turf.landWanted(0, 0, 5))

    def test_the_physics_has_the_land_round_the_car_before_the_patch_is_all_in(self):
        turf = self.turf
        self.lua.eval(self.ENGINE)(turf, 400)
        turf.setGround(False)
        turf.setGround(True, self.lua.table_from({'physics': True}))
        turf.N = 64
        turf.takeGround('a', self.grid(-60, -60, 40, 100.0))
        at = self.run_steps(4)
        turf.solidified()
        turf.AHEAD.solid = 40
        turf.takeGround('b', self.grid(-20, -60, 40, 101.0))
        turf.takeGround('c', self.grid(20, 20, 40, 102.0))
        due = None
        for k in range(60):
            at = self.run_steps(1, at, -10, -40)
            if turf.physicsDirty:
                due = k
                break
        self.assertIsNotNone(due)
        self.assertFalse(turf.holds('b'))                         # the patch still goes in
        self.assertTrue(turf.solidDue(-10, -40))
        turf.solidified()                                         # world.lua: the collision is rebuilt
        self.assertFalse(turf.solidDue(-10, -40))

    def test_a_patch_takes_what_a_gathering_beside_it_found(self):
        P = self.lua.eval('''function()
          local function c(i, list) return {i * 16, 0, i * 16 + 16, 16, list} end
          return {chunks = {c(0, {1}), c(1, {17}), c(2, false)}, i = 2, j = 2, done = {[0] = true}, refresh = true}
        end''')()
        r = self.lua.eval('''function()
          local function c(i, list) return {i * 16, 0, i * 16 + 16, 16, list} end
          return {chunks = {c(0, {2}), c(1, {18, 19}), c(2, {33}), c(3, {49})}, heights = 'h', layers = 'l', held = 'held'}
        end''')()
        self.turf.extend(P, r)
        order = [(c[1] // 16, list(c[5].values()), c.all) for c in P.chunks.values()]
        self.assertEqual(order, [(0, [1], None), (1, [17, 18, 19], True), (2, [33], True), (0, [2], True), (3, [49], True)])
        self.assertIsNone(P.done[0])
        self.assertEqual((P.heights, P.layers, P.held, P.refresh), ('h', 'l', 'held', None))

    def test_the_relief_fades_out_only_where_the_ground_beside_is_not_held(self):
        # two tiles side by side, 20 cm of relief in every sample (10 units of 2 cm)
        self.turf.takeGround('a', self.grid(40, 40, 40, 100.2, relief=10))
        self.turf.takeGround('b', self.grid(80, 40, 40, 100.2, relief=10))
        out = self.gather()
        self.assertEqual(list(out.held.values()), ['a', 'b'])
        sink, row = self.turf.SINK, 30     # the tiles' middle row: 20 m from their south and north edges
        # the outer edges meet the lattice land: no relief there, all of it FADE m in
        self.assertAlmostEqual(out.z(20, row), 100 - sink, delta=.003)
        self.assertAlmostEqual(out.z(60, row), 100 - sink, delta=.003)
        self.assertAlmostEqual(out.z(26, row), 100.2 - sink, delta=.003)
        self.assertAlmostEqual(out.z(23, row), 100.1 - sink, delta=.003)
        # where the two meet, both are held: the relief stays
        self.assertAlmostEqual(out.z(40, row), 100.2 - sink, delta=.003)
        # the south edge is open for both: faded there too
        self.assertAlmostEqual(out.z(40, 20), 100 - sink, delta=.003)

    def test_past_an_open_edge_the_block_goes_on_under_the_land_beside_not_down_to_its_floor(self):
        # (red rocks 18.12: a far square of the engine's across the edge leant to the floor, DEEP m
        # down, and a seam with the sky in it ran along the edge past a kilometre)
        self.turf.APRON.rows = 4
        # the land rises 0.4 m a sample eastward: it falls away past the west edge, rises past the east
        self.turf.takeGround('a', self.grid(40, 40, 40, 100.0, rise=.4))
        out = self.gather()
        sink, skirt, drop = self.turf.SINK, self.turf.SKIRT, self.turf.APRON.drop
        row = 30
        west, east = 100.0 - sink, 100.0 + .4 * 20 - sink
        self.assertAlmostEqual(out.z(20, row), west, delta=.01)
        self.assertAlmostEqual(out.z(40, row), east, delta=.01)
        # west: down with the land's fall, under it
        for r in (1, 2, 4):
            self.assertAlmostEqual(out.z(20 - r, row), west - .4 * r - skirt - drop * (r - 1), delta=.01)
        # east: never up with a rise beside, only its own drop
        for r in (1, 2, 4):
            self.assertAlmostEqual(out.z(40 + r, row), east - skirt - drop * (r - 1), delta=.01)
        # past the apron the floor; the floor stays DEEP m under the lowest of it all
        self.assertIsNone(out.z(15, row))
        self.assertIsNone(out.z(45, row))
        self.assertLessEqual(out.base, west - .4 * 4 - skirt - drop * 3 - self.turf.DEEP)

    def test_two_aprons_that_cross_keep_the_lower_and_none_lies_on_a_held_tile(self):
        self.turf.APRON.rows = 6
        self.turf.takeGround('a', self.grid(20, 40, 20, 100.0))      # samples 10..20
        self.turf.takeGround('b', self.grid(60, 40, 20, 104.0))      # samples 30..40, a gap of 9 between
        self.turf.takeGround('c', self.grid(44, 40, 4, 90.0))        # samples 22..24
        out = self.gather()
        sink, skirt, drop = self.turf.SINK, self.turf.SKIRT, self.turf.APRON.drop
        row = 21                                                       # a row all three hold
        # the gap's samples 21 and 25..29: each the lowest apron that reaches it
        self.assertAlmostEqual(out.z(21, row), 90 - sink - skirt, delta=.01)
        self.assertAlmostEqual(out.z(26, row), min(90 - sink - skirt - drop, 104 - sink - skirt - 3 * drop,
                                                   100 - sink - skirt - 5 * drop), delta=.01)
        # a held tile's own samples are its own
        self.assertAlmostEqual(out.z(23, row), 90 - sink, delta=.01)
        self.assertAlmostEqual(out.z(30, row), 104 - sink, delta=.01)
        self.assertAlmostEqual(out.z(20, row), 100 - sink, delta=.01)

    def test_past_an_open_corner_the_apron_fills_the_whole_square(self):
        self.turf.APRON.rows = 3
        self.turf.takeGround('a', self.grid(40, 40, 20, 100.0))      # samples 20..30
        out = self.gather()
        sink, skirt, drop = self.turf.SINK, self.turf.SKIRT, self.turf.APRON.drop
        for sx, sy in ((31, 31), (33, 31), (31, 33), (32, 33), (33, 33), (19, 17), (17, 18)):
            r = max(abs(sx - (30 if sx > 30 else 20)), abs(sy - (30 if sy > 30 else 20)))
            self.assertAlmostEqual(out.z(sx, sy), 100 - sink - skirt - drop * (r - 1), delta=.01, msg=(sx, sy))
        self.assertIsNone(out.z(34, 33))

    def test_a_tunnel_mouth_is_an_empty_square_at_the_grounds_height(self):
        # (Mexico City, Supervía Poniente, 19.3305, -99.2372: the sample was sunk under the block, a
        # cliff across the tube to the squares beside it)
        self.turf.takeGround('a', self.grid(40, 40, 40, 100.0, hole=(10, 10)))
        out = self.gather()
        self.assertEqual(out.l(30, 30), self.turf.EMPTY)
        self.assertAlmostEqual(out.z(30, 30), 100 - self.turf.SINK, delta=.003)
        self.assertEqual(out.l(31, 30), self.turf.layerOf(16))
        # the tile beside it has the same sample on their edge: the hole stays one
        self.turf.takeGround('a', self.grid(40, 40, 40, 100.0, hole=(20, 10)))
        self.turf.takeGround('b', self.grid(80, 40, 40, 100.0))
        self.assertEqual(self.gather().l(40, 30), self.turf.EMPTY)

    @staticmethod
    def due(r):
        return (r,) if isinstance(r, bool) else r

    def test_the_block_moves_ahead_of_the_car_before_its_reach_leaves_it(self):
        # (3.12: the move came once the car was out, and the grass grew again round it)
        turf = self.turf
        turf.N = 1024
        x0 = turf.originFor(0, 0)[0]
        self.assertEqual(x0, -1022)
        move = lambda px, vx, vy=0: self.due(turf.moveFor(x0, x0, px, 0, vx, vy))
        # standing 600 m from the middle: the near tiles are all inside
        self.assertFalse(move(600, 0)[0])
        # driving out at 50 km/h: due, and the new block stands ahead, the car well inside it
        due, nx0, ny0 = move(600, 14)
        self.assertTrue(due)
        self.assertEqual((nx0, ny0), (-22, -1022))
        # driving back in: not due
        self.assertFalse(move(600, -14)[0])
        # out already, standing: due all the same
        self.assertEqual(move(800, 0), (True, -22, -1022))
        # fast: due sooner, at most LEAD.most m ahead
        self.assertEqual(move(400, 40), (True, -22, -1022))
        self.assertFalse(move(250, 40)[0])

    def test_the_lawns_block_moves_ahead_of_the_car_too(self):
        turf = self.turf
        turf.setGround(False)
        self.assertEqual(turf.N, 512)
        self.assertFalse(self.due(turf.moveFor(0, 0, 600, 511, 14, 0))[0])
        due, x0, y0 = turf.moveFor(0, 0, 700, 511, 14, 0)
        self.assertTrue(due)
        self.assertEqual((x0, y0), (384, 0))
        self.assertGreaterEqual(700 - x0, turf.EDGE)

    def test_the_cars_velocity_is_tracked_and_a_jump_is_a_stop(self):
        turf = self.turf
        for k in range(40):
            turf.track(self.lua.table_from({'x': 10.0 * k * .05 * 2, 'y': 0.0}), k * .05)
        self.assertAlmostEqual(turf.vx, 20.0, delta=.5)
        turf.track(self.lua.table_from({'x': 5000.0, 'y': 0.0}), 2.05)
        self.assertEqual((turf.vx, turf.vy), (0, 0))

    def test_a_tile_not_wholly_in_the_block_is_left(self):
        self.turf.takeGround('a', self.grid(100, 40, 40, 100.0))     # reaches 140 m, the block 126
        self.assertIsNone(self.gather())
        self.turf.takeGround('b', self.grid(40, 40, 40, 100.0))
        self.assertEqual(list(self.gather().held.values()), ['b'])

    def test_grids_come_and_go_and_only_the_land_block_takes_them(self):
        good = self.grid(40, 40, 40, 100.0)
        self.assertFalse(self.turf.takeGround('a', self.lua.table_from({'step': 2})))
        coarse = self.grid(40, 40, 40, 100.0)
        coarse.step = 4
        self.assertFalse(self.turf.takeGround('a', coarse))
        self.assertTrue(self.turf.takeGround('a', good))
        self.assertEqual(self.turf.groundCount(), 1)
        # nothing is held before the block is in the game
        self.assertFalse(self.turf.holds('a'))
        rev = self.turf.heldRevision
        self.turf.removeGround('a')
        self.assertEqual(self.turf.groundCount(), 0)
        self.assertGreater(self.turf.heldRevision, rev)
        self.assertIsNone(self.gather())
        self.turf.setGround(False)
        self.assertFalse(self.turf.takeGround('a', good))


class LandFamilyTests(unittest.TestCase):
    """The drawn family of the layers (turf_art.LAND, turf.lua M.landReady): the block that is the
    land itself is written in its names, the hidden block in the flat ones."""

    STOCK = {'materials': {source: {'internalName': source, 'class': 'TerrainMaterial', 'groundmodelName': 'X',
                                    'baseColorDetailTex': f'/assets/{source}_b.png', 'baseColorBaseTex': '/stock/base.png',
                                    'detailDistances': [0, 0, 25, 50], 'annotation': 'NATURE'}
                           for source, _ in turf_art.LAND.values()},
             'set': {'detailTexSize': [1024, 1024], 'macroTexSize': [2048, 2048]}}

    def test_every_layer_has_a_drawn_twin_with_the_stock_maps_and_its_own_base(self):
        self.assertEqual(set(turf_art.LAND), {name[len('e2rTurf'):] for name, _ in turf_art.LAYERS})
        files = turf_art.level_files('e2r_world', self.STOCK)
        defs = json.loads(files['levels/e2r_world/art/terrains/main.materials.json'])
        for name, ground in turf_art.LAYERS:
            flat, drawn = defs[name], defs[turf_art.land_name(name)]
            self.assertEqual(drawn['groundmodelName'], ground)
            self.assertEqual(drawn['internalName'], turf_art.land_name(name))
            self.assertTrue(drawn['baseColorDetailTex'].startswith('/assets/'))
            self.assertIn(drawn['baseColorBaseTex'].lstrip('/'), files)
            self.assertNotIn('annotation', drawn)
            # the hidden block's family is as it was: flat maps of the planet's own
            self.assertTrue(flat['baseColorDetailTex'].startswith('/levels/e2r_world/'))
        self.assertEqual(defs[turf_art.LAND_SET]['detailTexSize'], [1024, 1024])
        self.assertEqual(defs[turf_art.LAND_SET]['macroTexSize'], [2048, 2048])
        self.assertEqual(defs[turf_art.TEXTURE_SET]['detailTexSize'], [turf_art.SIZE, turf_art.SIZE])
        # without the game the planet is the old one
        plain = json.loads(turf_art.level_files('e2r_world')['levels/e2r_world/art/terrains/main.materials.json'])
        self.assertFalse([k for k in plain if k.startswith('e2rLand')])

    def test_the_grass_layers_are_a_meadows_floor_not_a_picture_of_grass(self):
        # (17.12, the user: no green that saturated in life; the grass grows on the ground, the
        # ground need not be drawn as grass)
        import colorsys
        # (21.12, the user again, on the town's lawn painted green: the lawn is its grass on the
        # earth; the painted one is an option)
        for name in ('Grass', 'Lush', 'Verge', 'Town'):
            source, colour = turf_art.LAND[name]
            self.assertLessEqual(colorsys.rgb_to_hsv(*[c / 255 for c in colour])[1], .35, name)
            self.assertNotIn(source, ('Grass', 'Grass2', 'Grass3', 'Grass4'), name)
        self.assertEqual(turf_art.LAND['Town'], turf_art.LAND['Grass'])
        self.assertNotIn('Town', turf_art.OWN_DETAIL)
        # the painted lawn keeps its blue well under half of its green (it read teal otherwise)
        self.assertLess(turf_art.LAWN[2], turf_art.LAWN[1] / 2)
        stock = turf_art.stock_materials()
        if stock is None:
            self.skipTest('needs the game')
        for name in ('Grass', 'Lush', 'Verge'):
            detail = stock['materials'][turf_art.LAND[name][0]]['baseColorDetailTex']
            self.assertTrue(detail.startswith('/assets/'), detail)
            self.assertFalse(any(w in detail for w in ('t_grass_0', 'buttercup')), detail)

    @unittest.skipUnless(LuaRuntime, 'lupa is not installed')
    def test_the_land_is_written_in_the_drawn_names_and_the_hidden_block_in_the_flat_ones(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        turf = lua.execute((LUA / 'turf.lua').read_text(encoding='utf8'))
        self.assertEqual(turf.layerName('e2rTurfGrass'), 'e2rTurfGrass')
        self.assertEqual(turf.textureSet(), 'e2rTurfTextureSet')
        turf.landState = True
        self.assertEqual(turf.layerName('e2rTurfGrass'), 'e2rTurfGrass')     # the land is not on
        turf.setGround(True, lua.table_from({'physics': True, 'detail': True}))
        self.assertEqual(turf.layerName('e2rTurfGrass'), 'e2rLandGrass')
        self.assertEqual(turf.layerName('e2rTurfRocky'), 'e2rLandRocky')
        self.assertEqual(turf.textureSet(), 'e2rLandTextureSet')
        self.assertFalse(turf.PHYSICS_FREE)
        self.assertEqual((turf.layerOf(8192), turf.layerOf(262144), turf.layerOf(1024)), (8, 13, 6))
        turf.setGround(False)
        self.assertEqual(turf.layerName('e2rTurfGrass'), 'e2rTurfGrass')
        self.assertEqual(turf.textureSet(), 'e2rTurfTextureSet')
        self.assertTrue(turf.PHYSICS_FREE)
        # a planet without the drawn family: the land keeps the flat names (and is not offered)
        turf.landState = None
        turf.setGround(True, lua.table_from({'physics': True}))
        self.assertEqual(turf.layerName('e2rTurfGrass'), 'e2rTurfGrass')
