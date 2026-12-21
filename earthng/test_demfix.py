"""A local finer DEM over a pack region (mod/lua/ge/extensions/e2r/demfix.lua, earthng/dem_patch.py):
the patch file round trip, the exact resampling, the guards, and a synthetic massif built by the
real generator through LuaJIT (two summits, the saddle between them on the seam of two tiles).

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_demfix.py"
"""
import json
import math
import os
from pathlib import Path
import random
import tempfile
import unittest

import numpy as np
from lupa.luajit21 import LuaRuntime

import dem_patch

ROOT = Path(__file__).resolve().parents[1]
LUA = ROOT / 'mod/lua'
SEA = 20
GEO = [0, 0, 12.3, 46.6, 1 / 76500, 0, 0, 1 / 111000]
REGION = 'test-region'


def pack_height(x, y):
    """The pack's smooth hill: what a 25 m Terrarium grid keeps of a massif."""
    return SEA + 1500 + 300 * math.exp(-((x - 1000) ** 2 + (y - 250) ** 2) / (2 * 300 ** 2))


def true_height(x, y):
    """The massif as a finer DEM has it: two summits 500 m apart and a saddle 120 m under them."""
    h = pack_height(x, y)
    for cx in (750, 1250):
        h += 260 * math.exp(-((x - cx) ** 2 + (y - 250) ** 2) / (2 * 60 ** 2))
    return h


def cell(i, n=41, step=25.0, f=pack_height):
    x0, y0 = i * 1000.0, 0.0
    heights = [f(x0 + (k % n) * step, y0 + (k // n) * step) for k in range(n * n)]
    return dict(roads=[], junctions=[], buildings=[], areas=[], lines=[], points=[],
                terrain=dict(rect=[x0, y0, x0 + 1000, y0 + 1000], nx=n, ny=n, heights=heights))


def bilinear(grid, x, y):
    x0, y0, x1, y1 = grid['rect']
    nx, ny, h = grid['nx'], grid['ny'], grid['heights']
    gx = min(nx - 1, max(0, (x - x0) / (x1 - x0) * (nx - 1)))
    gy = min(ny - 1, max(0, (y - y0) / (y1 - y0) * (ny - 1)))
    ix, iy = min(nx - 2, int(gx)), min(ny - 2, int(gy))
    tx, ty = gx - ix, gy - iy
    k = iy * nx + ix
    return (h[k] * (1 - tx) + h[k + 1] * tx) * (1 - ty) + (h[k + nx] * (1 - tx) + h[k + nx + 1] * tx) * ty


def patch(cells, rect, delta_fn, folder, name='t', region=REGION, sums=None):
    """A patch file over rect with delta_fn(x, y) at its nodes (as dem_patch.build writes one)."""
    step = dem_patch.STEP
    nx, ny = int(round((rect[2] - rect[0]) / step)) + 1, int(round((rect[3] - rect[1]) / step)) + 1
    xs, ys = rect[0] + step * np.arange(nx), rect[1] + step * np.arange(ny)
    delta = np.array([[delta_fn(x, y) for x in xs] for y in ys])
    q = np.round(delta * dem_patch.SCALE).astype(np.int64)
    import struct
    data = struct.pack('<%dh' % q.size, *q.ravel().tolist())
    entries = {}
    for c in cells:
        t = c['terrain']
        key = f"{int(t['rect'][0] // 1000)}_{int(t['rect'][1] // 1000)}"
        entries[key] = {'sum': dem_patch.cell_sum(t['heights']) if sums is None else sums, 'nx': t['nx'], 'ny': t['ny']}
    meta = {'schema': dem_patch.SCHEMA, 'name': name, 'region': region, 'crs': 'EPSG:32633', 'origin': [0, 0],
            'seaLevel': SEA, 'cellSize': 1000, 'rect': rect, 'step': step, 'nx': nx, 'ny': ny,
            'scale': dem_patch.SCALE, 'data': name + '.bin', 'cells': entries, 'bias': 0}
    dem_patch.write(meta, data, folder, '# test\n')
    return str((Path(folder) / (name + '.json')).as_posix()), delta


def massif_delta(x, y):
    """The finer DEM minus the pack's own surface, faded over 200 m inside [0, 0, 2000, 1000]."""
    edge = min(x, 2000 - x, y, 1000 - y)
    w = float(dem_patch.smoothstep(np.array(edge / 200.0)))
    return w * (true_height(x, y) - pack_height(x, y))


class Lua(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.folder = Path(self.dir.name)
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")

        def read_json(path):
            p = Path(path)
            return self.table(json.loads(p.read_text(encoding='utf8'))) if p.is_file() else None
        lua.globals().jsonReadFile = read_json
        self.fix = lua.eval('require')('ge/extensions/e2r/demfix')
        self.fix.reset()

    def tearDown(self):
        self.dir.cleanup()

    def table(self, v):
        if isinstance(v, dict):
            return self.lua.table_from({k: self.table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return self.lua.table_from([self.table(x) for x in v])
        return v

    def same(self, a, b):
        return bool(self.lua.eval('rawequal')(a, b))

    def grid_of(self, t):
        return {'rect': list(t.rect.values()), 'nx': int(t.nx), 'ny': int(t.ny), 'heights': list(t.heights.values())}


class PatchTests(Lua):
    """demfix.lua alone: what it does to a list of grids."""

    def apply(self, cells, paths):
        terrain = self.table([c['terrain'] for c in cells])
        out = self.fix.apply(terrain, self.table(paths))
        return terrain, out

    def test_the_file_reads_back_to_the_decimetre(self):
        cells = [cell(0)]
        path, delta = patch(cells, [0, 0, 1000, 1000], lambda x, y: (x - 500) * .6 - y * .05, self.folder)
        p = self.fix.load(path)
        self.assertEqual(int(p.nx) * int(p.ny), delta.size)
        got = np.array(list(p.delta.values())).reshape(delta.shape)
        self.assertLess(np.abs(got - delta).max(), .051)
        self.assertLess(got.min(), -250)      # the negative half survives int16

    @unittest.skipUnless(os.name == 'nt', 'a backslash is a path separator only on Windows')
    def test_a_windows_path_finds_its_data_beside_it(self):
        # (17.12) site_census handed str(Path) with backslashes: the folder was never found and the
        # patch read as nil, so an offline census ran without it while the game had it
        cells = [cell(0)]
        path, delta = patch(cells, [0, 0, 1000, 1000], lambda x, y: 10.0, self.folder)
        p = self.fix.load(str(Path(path)).replace('/', '\\'))
        self.assertIsNotNone(p)
        self.assertEqual(int(p.nx) * int(p.ny), delta.size)

    def test_where_the_delta_is_zero_the_surface_is_the_packs_own(self):
        cells = [cell(0)]
        # a delta only in the north-east corner: the rest of the cell keeps the pack's surface
        path, _ = patch(cells, [0, 0, 1000, 1000], lambda x, y: 40.0 if x > 800 and y > 800 else 0.0, self.folder)
        terrain, out = self.apply(cells, [path])
        new = self.grid_of(out[1])
        self.assertEqual(new['nx'], 81)
        old = cells[0]['terrain']
        rnd = random.Random(4)
        for _ in range(400):
            x, y = rnd.uniform(0, 780), rnd.uniform(0, 1000)
            self.assertAlmostEqual(bilinear(new, x, y), bilinear(old, x, y), places=9)
        self.assertAlmostEqual(bilinear(new, 900, 900) - bilinear(old, 900, 900), 40.0, places=6)
        # the tile's lattice keeps the source's step
        self.assertEqual(out[1].step, 25)

    def test_a_patch_of_zeros_hands_back_the_same_list(self):
        cells = [cell(0)]
        path, _ = patch(cells, [0, 0, 1000, 1000], lambda x, y: 0.0, self.folder)
        terrain, out = self.apply(cells, [path])
        self.assertTrue(self.same(terrain, out))

    def test_a_cell_of_other_heights_is_left_as_it_is(self):
        cells = [cell(0)]
        path, _ = patch(cells, [0, 0, 1000, 1000], lambda x, y: 10.0, self.folder, sums=12345.0)
        terrain, out = self.apply(cells, [path])
        self.assertTrue(self.same(terrain, out))
        self.assertEqual(self.fix.stats.mismatched, 1)

    def test_no_patch_a_missing_file_or_a_broken_one_changes_nothing(self):
        cells = [cell(0)]
        for paths in ([], ['/nowhere/x.json']):
            terrain, out = self.apply(cells, paths)
            self.assertTrue(self.same(terrain, out))
        path, _ = patch(cells, [0, 0, 1000, 1000], lambda x, y: 10.0, self.folder, name='cut')
        (self.folder / 'cut.bin').write_bytes(b'\x00' * 10)
        self.fix.reset()
        terrain, out = self.apply(cells, [path])
        self.assertTrue(self.same(terrain, out))

    def test_two_cells_meet_on_their_shared_edge(self):
        cells = [cell(0), cell(1)]
        path, _ = patch(cells, [0, 0, 2000, 1000], massif_delta, self.folder)
        terrain, out = self.apply(cells, [path])
        a, b = self.grid_of(out[1]), self.grid_of(out[2])
        for y in np.linspace(0, 1000, 161):
            self.assertAlmostEqual(bilinear(a, 1000, y), bilinear(b, 1000, y), places=9)

    def test_the_switch_and_an_unknown_region_find_nothing(self):
        self.lua.execute('FS = nil')
        self.assertIsNone(self.fix.forRegion(REGION, False))
        self.lua.globals().E2R_DEMFIX = False
        self.assertIsNone(self.fix.forRegion(REGION))
        self.lua.globals().E2R_DEMFIX = None
        self.assertIsNone(self.fix.forRegion('another-region'))


class PinCheckTests(unittest.TestCase):
    """dem_patch.check_pins: a pin beside its top is read at the top within TOP_R m."""

    def test_a_pin_beside_a_tower_reads_the_towers_top(self):
        step = dem_patch.STEP
        xs = np.arange(0, 1000 + step, step)
        X, Y = np.meshgrid(xs, xs)
        tower = lambda top: SEA + 1700 + top * (np.hypot(X - 500, Y - 500) < 40)
        P, patched = tower(100.0), tower(180.0)          # the pack's top 80 m low, the DEM's right

        class Region:
            def to_frame(self, lat, lon):
                return lat, lon
        arrays = {'region': Region(), 'sea': SEA, 'X': X, 'Y': Y, 'P': P, 'delta': patched - P}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'pins.json'
            # the pin 90 m off the tower's middle, on the plain: a label's place
            path.write_text(json.dumps({'pins': [{'name': 'Butte', 'tag': 1880.0, 'lat_lon': [590.0, 500.0]}]}))
            check = dem_patch.check_pins(arrays, path)
        row = check['pins'][0]
        self.assertAlmostEqual(row['pack'], 1700, places=1)
        self.assertAlmostEqual(row['patched'], 1700, places=1)
        self.assertAlmostEqual(row['pack_top'], 1800, places=1)
        self.assertAlmostEqual(row['patched_top'], 1880, places=1)
        self.assertEqual(check['median_abs_patched_top_m'], 0.0)


class MassifTests(Lua):
    """The real generator over the patched grids: the engine block's ground of the tiles."""

    def setUp(self):
        super().setUp()
        self.gen = self.lua.execute((LUA / 'ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        self.unpack = self.lua.eval("""function(g, name, w)
          local s, t = g[name], {}
          for i = 1, #s, w do
            local v = 0
            for b = w - 1, 0, -1 do v = v * 256 + s:byte(i + b) end
            t[#t + 1] = v
          end
          return t
        end""")
        self.cells = [cell(0), cell(1)]
        self.path, _ = patch(self.cells, [0, 0, 2000, 1000], massif_delta, self.folder)

    def ground(self, i, j=0, **options):
        """{(x, y): z} of the engine block's squares of tile (i, j)."""
        opts = dict(tileSize=500, seaLevel=SEA, latitude=46.6, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, relief=False, terrainDetail=False, reliefStrength=0, reliefForms=0)
        opts.update(options)
        road = self.gen.build(self.table(self.cells), i, j, self.table(opts))[0]
        g = road.ground
        count = int(g.n)
        h = list(self.unpack(g, 'heights', 2).values())
        l = list(self.unpack(g, 'layers', 1).values())
        return {(g.x0 + (k % count) * g.step, g.y0 + (k // count) * g.step): g.base + h[k] * g.range / 65535
                for k in range(count * count) if l[k] != g.hole}

    @staticmethod
    def near(squares, x, y):
        return min(squares.items(), key=lambda kv: (kv[0][0] - x) ** 2 + (kv[0][1] - y) ** 2)[1]

    def test_two_summits_and_a_saddle_where_the_pack_has_one_hill(self):
        before = {**self.ground(1), **self.ground(2)}
        after = {**self.ground(1, demFix=[self.path]), **self.ground(2, demFix=[self.path])}
        west, east, saddle = (self.near(after, 750, 250), self.near(after, 1250, 250), self.near(after, 1000, 250))
        # the pack: the saddle is the top of the hill
        self.assertGreater(self.near(before, 1000, 250), self.near(before, 750, 250))
        # the patch: two summits over the saddle, each near the finer DEM's height
        self.assertGreater(west - saddle, 100)
        self.assertGreater(east - saddle, 100)
        for x in (750, 1250):
            self.assertLess(abs(self.near(after, x, 250) - true_height(x, 250)), 25)
        # off the patch's fade the ground is the pack's
        self.assertAlmostEqual(self.near(after, 600, 20), self.near(before, 600, 20), places=1)

    def test_the_two_tiles_have_one_ground_on_their_seam(self):
        west, east = self.ground(1, demFix=[self.path]), self.ground(2, demFix=[self.path])
        shared = [k for k in west if k in east and abs(k[0] - 1000) < 1e-6]
        self.assertGreater(len(shared), 100)
        for k in shared:
            self.assertAlmostEqual(west[k], east[k], delta=.02)

    def test_without_the_patch_or_off_the_real_pack_the_ground_is_as_before(self):
        before = self.ground(1)
        self.assertEqual(before, self.ground(1, demFix=[]))
        self.assertNotEqual(before, self.ground(1, demFix=[self.path]))
        # another pack (toon, model, ...) keeps the pack's DEM: the patch takes no grid there
        self.fix.reset()
        opts = dict(tileSize=500, seaLevel=SEA, latitude=46.6, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    realStyle=False, demFix=[self.path])
        self.gen.build(self.table(self.cells), 1, 0, self.table(opts))
        self.assertEqual(self.fix.stats.grids, 0)
        opts['realStyle'] = None
        self.gen.build(self.table(self.cells), 1, 0, self.table(opts))
        self.assertGreater(self.fix.stats.grids, 0)


if __name__ == '__main__':
    unittest.main()
