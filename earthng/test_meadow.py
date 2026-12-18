"""The micro-relief of open grass by region (terrain.lua M.REGION, generator.lua VEG.fine and
VEG.land.mountain): a synthetic climate block round a test tile, the real generator through LuaJIT,
and the grid it hands the engine's block (the squares' heights and layers).

Run with: python -m unittest discover -s earthng -p test_meadow.py
"""
from collections import Counter
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np
from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
LUA = ROOT / 'mod/lua'
# a region frame at 20.5 E, 45.5 N (the tree line there: 1995 m); west: 110.5 W
GEO = [0, 0, 20.5, 45.5, 1 / 78000, 0, 0, 1 / 111000]
GEO_WEST = [0, 0, -110.5, 45.5, 1 / 78000, 0, 0, 1 / 111000]
SEA = 20
# Koeppen classes of the climate grid (biome.lua GROUP)
SAVANNA, STEPPE, MEDITERRANEAN, TEMPERATE = 3, 7, 8, 26
GRASS, LUSH, DRY, WORN = 0, 16, 32, 262144
LAWN = (GRASS, LUSH, DRY)


def climate(folder, cls, lon=20):
    """A 10 degree block (40-50 N, from `lon` east), every cell of class cls."""
    w = h = 600
    name = f'{(lon + 180) // 10}_13.bin'
    (folder / name).write_bytes(b'EKG1' + struct.pack('<HH', w, h) + bytes([cls]) * (w * h))


class MeadowTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.start()

    def start(self):
        """A generator of its own (the biome keeps the climate blocks it has read)."""
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        self.gen = lua.execute((LUA / 'ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        module = lua.eval('require')('ge/extensions/e2r/biome')
        module.ROOT = self.root.as_posix() + '/'
        module.present = True
        self.terrain = lua.eval('require')('ge/extensions/e2r/terrain')
        self.unpack = lua.eval("""function(g, name, w)
          local s, t = g[name], {}
          for i = 1, #s, w do
            local v = 0
            for b = w - 1, 0, -1 do v = v * 256 + s:byte(i + b) end
            t[#t + 1] = v
          end
          return t
        end""")

    def tearDown(self):
        self.dir.cleanup()

    def table(self, v):
        if isinstance(v, dict):
            return self.lua.table_from({k: self.table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return self.lua.table_from([self.table(x) for x in v])
        return v

    def grid(self, height, grade, areas=(), i=0, geo=GEO, wide=False, **options):
        """The squares of the engine's block for a tile whose ground climbs `grade` (rise over run)
        to the east from `height` m over the sea: {(x, y): (z, flag)}."""
        n, step = (81, 25) if wide else (41, 25)
        heights = [SEA + height + grade * (k % n) * step for k in range(n * n)]
        cells = [dict(roads=[], junctions=[], buildings=[], areas=list(areas), lines=[], points=[],
                      terrain=dict(rect=[-250, -250, -250 + (n - 1) * step, 750], nx=n, ny=41 if not wide else n,
                                   heights=heights))]
        if wide:
            cells[0]['terrain']['rect'] = [-250, -250, 1750, 1750]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=45.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=geo,
                    groundBlock=True, relief=False, **{'terrainDetail': True, **options})
        road = self.gen.build(self.table(cells), i, 0, self.table(opts))[0]
        g = road.ground
        self.assertIsNotNone(g)
        count = int(g.n)
        h, l = list(self.unpack(g, 'heights', 2).values()), list(self.unpack(g, 'layers', 1).values())
        codes = list(g.codes.values())
        out = {}
        for k in range(count * count):
            if l[k] == g.hole:
                continue
            x, y = g.x0 + (k % count) * g.step, g.y0 + (k // count) * g.step
            out[(x, y)] = (g.base + h[k] * g.range / 65535, int(codes[l[k]]))
        return out

    @staticmethod
    def shares(squares):
        flags = Counter(v[1] for v in squares.values())
        return {k: v / len(squares) for k, v in flags.items()}

    def moves(self, a, b):
        return np.array([b[k][0] - a[k][0] for k in a if k in b])

    def test_a_mountain_meadow_keeps_its_sward_on_its_slopes(self):
        # 16 deg, a polonyna's own slope: a plain's bank that steep is dry tufts and loam
        climate(self.root, TEMPERATE)
        plain = self.shares(self.grid(100, .29))
        mountain = self.shares(self.grid(1500, .29))       # 400-500 m under the tree line
        lawn = lambda s: sum(s.get(f, 0) for f in LAWN)
        green = lambda s: s.get(GRASS, 0) + s.get(LUSH, 0)
        self.assertGreater(lawn(mountain), .9)
        self.assertGreater(green(mountain), .6)
        self.assertGreater(green(mountain), green(plain) + .15)
        # and it is not one colour: dry brows, and the greener beds of its rills
        self.assertGreater(mountain.get(DRY, 0), .03)
        self.assertGreater(mountain.get(LUSH, 0), .005)

    def test_another_styles_mountain_grassland_is_a_plains_as_in_1_3_0(self):
        # (release 1.3.4) VEG.land.hold is the real pack's: another style's lattice land on a
        # mountain's 16 deg slope is the plain's (as 1.3.0 drew it), the real pack's holds its sward
        climate(self.root, TEMPERATE)
        def lands(height, **options):
            n, step = 41, 25
            heights = [SEA + height + .29 * (k % n) * step for k in range(n * n)]
            cells = [dict(roads=[], junctions=[], buildings=[], areas=[], lines=[], points=[],
                          terrain=dict(rect=[-250, -250, 750, 750], nx=n, ny=n, heights=heights))]
            opts = dict(tileSize=500, seaLevel=SEA, latitude=45.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                        relief=False, terrainDetail=False, **options)
            out = Counter()
            for m in self.gen.build(self.table(cells), 0, 0, self.table(opts)):
                for item in (m['items'].values() if m is not None and m['items'] is not None else ()):
                    for k, mesh in (item.meshes.items() if item.kind == 'proc' and item.meshes else ()):
                        out[mesh.material or item.mats[k]] += len(mesh.faces) // 3
            return {k: v for k, v in out.items() if 'grass' in k or 'earth' in k or 'dry' in k or 'lush' in k}
        other = lands(1500, realStyle=False)
        self.assertGreater(sum(other.values()), 100, other)
        self.assertEqual(other, lands(100, realStyle=False))
        self.assertNotEqual(lands(1500), lands(100))

    def test_a_heath_is_green_ground_with_dry_patches(self):
        climate(self.root, TEMPERATE)
        heath = {'id': 'h', 'kind': 'heath', 'rings': [[[-200, -200], [700, -200], [700, 700], [-200, 700]]]}
        s = self.shares(self.grid(1500, .12, areas=[heath]))
        self.assertGreater(s.get(GRASS, 0) + s.get(LUSH, 0), .5)
        self.assertGreater(s.get(DRY, 0), .08)
        self.assertGreater(s.get(GRASS, 0) + s.get(LUSH, 0) + s.get(DRY, 0), .9)

    def test_a_region_has_its_own_relief(self):
        # level open land, the same tile under four climates
        got = {}
        for name, cls, geo in (('grass', TEMPERATE, GEO), ('prairie', STEPPE, GEO), ('savanna', SAVANNA, GEO),
                               ('medit', MEDITERRANEAN, GEO), ('scrub', STEPPE, GEO_WEST)):
            for f in self.root.glob('*.bin'):
                f.unlink()
            climate(self.root, cls, lon=20 if geo is GEO else -120)
            self.start()
            flat = self.grid(100, .03, geo=geo, terrainDetail=False)
            fine = self.grid(100, .03, geo=geo)
            self.assertEqual(set(flat), set(fine))
            m = self.moves(flat, fine)
            got[name] = (float(np.sqrt((m ** 2).mean())), float(np.abs(m).max()), self.shares(fine))
            reach = self.terrain.reach(8, name, 4, 16) + self.terrain.formReach(name, 'ground')
            self.assertLessEqual(got[name][1], reach + .02, name)
            self.assertGreater(got[name][0], .02, name)
            if name in ('prairie', 'savanna'):
                # a prairie dog town and a termite hill are thrown-out soil: worn squares on their
                # tops, and none without the forms
                bald = self.shares(self.grid(100, .03, geo=geo, reliefForms=0)).get(WORN, 0)
                self.assertGreater(got[name][2].get(WORN, 0), bald + .002, name)
        # every region moves the ground its own way: a savanna and a Mediterranean hill more than a
        # farm's grass, a prairie less (measured, 1 m LiDAR), with heaps the farm's grass has not
        rms = {name: v[0] for name, v in got.items()}
        self.assertGreater(rms['savanna'], rms['grass'] * 1.3)
        self.assertGreater(rms['medit'], rms['grass'] * 1.3)
        self.assertLess(rms['prairie'], rms['grass'] * .9)
        self.assertGreater(rms['scrub'], rms['prairie'] * 1.2)
        for name in ('prairie', 'savanna', 'medit'):
            self.assertGreater(got[name][1], got['grass'][1] * 1.3, name)

    def test_two_tiles_agree_where_two_grounds_meet(self):
        # the ground climbs through the belt where a lowland's grass turns into a mountain's
        # (700-560 m under the tree line): the tile beside has the same squares on the shared edge
        climate(self.root, TEMPERATE)
        left = self.grid(1275, .1, wide=True)
        right = self.grid(1275, .1, wide=True, i=1)
        shared = [k for k in left if k in right]
        self.assertGreater(len(shared), 200)
        for k in shared:
            self.assertAlmostEqual(left[k][0], right[k][0], delta=.011)
            self.assertEqual(left[k][1], right[k][1])
        zs = [left[k][0] - SEA - 1995 for k in shared]
        self.assertTrue(min(zs) < -560 and max(zs) > -700)


if __name__ == '__main__':
    unittest.main()
