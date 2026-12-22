"""The roadside from the game's ready-made pieces (mod/lua/ge/extensions/e2r/roadside.lua; needs lupa).

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_roadside.py"
"""
import math
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import test_road_seat

LUA = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r'
PERIOD, OUT = 4.04, .3


class Pieces(unittest.TestCase):
    """roadside.lua alone: the pieces of an edge's chords."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.kit = self.lua.execute((LUA / 'roadside.lua').read_text(encoding='utf8'))
        # an edge along x at y = 0, the land to the north (+y); cuts: the chords' ends along the road
        self.run = self.lua.eval('''function(kit, cuts, o)
          o = o or {}
          local out = {}
          local ctx = {kindAt = function(x, y) return o.kind and o.kind(x, y) or (o.kindName or 'ground') end,
            height = function(x, y) return (o.rise or 0) * y end,
            blocked = function(x, y) return o.blocked and o.blocked(x, y) or false end,
            mine = function(x, y) return x < (o.mineBefore or 1e9) end,
            put = function(p) out[#out + 1] = {p[1], p[2], p[3], p.shape, p.yaw, p.pitch, p.roll, p.mine, p.d} end}
          local n = 0
          for k = 1, #cuts - 1 do
            local x0, x1 = cuts[k], cuts[k + 1]
            local z0, z1 = (o.grade or 0) * x0, (o.grade or 0) * x1
            n = n + kit.chord({x0, 0, z0}, {x1, 0, z1}, {x0, 1.2, z0}, {x1, 1.2, z1}, x0, x1, ctx)
          end
          return out, n
        end''')

    def pieces(self, cuts, **o):
        rows, n = self.run(self.kit, self.lua.table_from(cuts), self.lua.table_from(o))
        out = [tuple(row.values()) for row in rows.values()]
        self.assertEqual(len(out), n)
        return out

    def test_a_piece_stands_at_the_roads_own_distance_whatever_the_chords(self):
        whole = self.pieces([0, 40])
        split = self.pieces([0, 3, 17, 17.5, 40])
        self.assertEqual(len(whole), 10)                       # 0, 4.04, ..., 36.36
        self.assertEqual([round(p[0], 6) for p in whole], [round(k * PERIOD, 6) for k in range(10)])
        for a, b in zip(whole, split):
            for u, v in zip(a[:3] + a[4:7], b[:3] + b[4:7]):
                self.assertAlmostEqual(u, v, places=9)
            self.assertEqual(a[3], b[3])
        # the origin stands `out` past the paving's edge, level with it
        self.assertEqual({round(p[1], 9) for p in whole}, {OUT})
        self.assertEqual({round(p[2], 9) for p in whole}, {0})
        # the two shapes in turn, by the station's number (so the tile beside draws the same one)
        self.assertEqual([p[3][-6:] for p in whole[:4]], ['_a.dae', '_b.dae', '_a.dae', '_b.dae'])
        self.assertEqual(self.pieces([8.08, 12.12])[0][3], whole[2][3])

    def test_a_piece_faces_away_from_the_road(self):
        # the engine turns an item's x axis to (cos yaw, -sin yaw) and its y to the left of it: with
        # the land to the north the piece's +y is north, so its x points east (yaw 0)
        p = self.pieces([0, 4])[0]
        hx, hy = math.cos(p[4]), -math.sin(p[4])
        self.assertAlmostEqual(-hy, 0, places=9)
        self.assertAlmostEqual(hx, 1, places=9)
        # level land: rolled down by the piece's own rise, its far edge back on the ground
        rise = self.kit.KIT.drain_grass.rise
        self.assertAlmostEqual(p[6], math.atan(-rise), places=9)
        # land that climbs as the piece does: flat on its own shape
        self.assertAlmostEqual(self.pieces([0, 4], rise=rise)[0][6], 0, places=9)
        # a road that climbs: the piece along it
        self.assertAlmostEqual(self.pieces([0, 4], grade=.05)[0][5], math.atan(.05), places=9)

    def test_no_piece_where_the_land_or_the_road_does_not_take_one(self):
        R = self.kit.RULE
        self.assertEqual(len(self.pieces([0, 40], rise=R.lean + .01)), 0)          # a cut's face
        self.assertEqual(len(self.pieces([0, 40], rise=R.fall - .01)), 0)          # an embankment
        self.assertEqual(len(self.pieces([0, 40], rise=R.lean - .01)), 10)
        self.assertEqual(len(self.pieces([0, 40], grade=R.grade + .01)), 0)
        self.assertEqual(len(self.pieces([0, 40], kindName='sand')), 0)            # no piece looks like it yet
        self.assertTrue(all('drain_dirt' in p[3] for p in self.pieces([0, 40], kindName='forest')))
        # paving a metre wide across the verge at x = 20 (a footpath): the piece over it is left out
        # (the probes stand 1.4 m apart over 5.6 m of the piece; its ends dive under the ground)
        blocked = self.lua.eval('function(x, y) return x > 19.5 and x < 20.5 and y > 1 end')
        left = self.pieces([0, 40], blocked=blocked)
        self.assertEqual([round(p[8] / PERIOD) for p in left], [0, 1, 2, 3, 4, 6, 7, 8, 9])
        for at in (17.2, 18.6, 21.4, 22.8):
            blocked = self.lua.eval('function(x, y) return x > %s - .5 and x < %s + .5 and y > 1 end' % (at, at))
            self.assertNotIn(5, [round(p[8] / PERIOD) for p in self.pieces([0, 40], blocked=blocked)])

    def test_the_tile_beside_owns_its_own_pieces(self):
        got = self.pieces([0, 40], mineBefore=20)
        self.assertEqual(len(got), 10)                         # every piece is known: the ground under it is shared
        self.assertEqual([p[7] for p in got], [True] * 5 + [False] * 5)

    def test_the_ground_lies_lower_under_a_piece_only(self):
        G = self.kit.GROUND
        bins = self.kit.bins(self.lua.table_from([self.lua.table_from({1: 100, 2: 50, 'hx': 1, 'hy': 0})]))
        at = lambda px, py: self.kit.sinkAt(bins, 100 + px, 50 + py)
        self.assertAlmostEqual(at(0, .5), G.sink)
        self.assertAlmostEqual(at(-2, .9), G.sink)
        self.assertEqual(at(0, G.near[1] - .01), 0)            # under the paving
        self.assertEqual(at(0, G.far[2] + .01), 0)             # where the piece is back on the land
        self.assertEqual(at(G.tail + .01, .5), 0)              # past its end
        self.assertAlmostEqual(at((G.body + G.tail) / 2, .5), G.sink / 2)
        self.assertAlmostEqual(at(0, (G.far[1] + G.far[2]) / 2), G.sink / 2)
        self.assertEqual(self.kit.sinkAt(bins, 300, 300), 0)

    def test_the_verge_is_left_where_no_piece_lies(self):
        c = self.kit.GROUND.cover
        parts = lambda stations, d0, d1: [tuple(round(v, 6) for v in p.values())
                                          for p in self.kit.uncovered(self.lua.table_from(stations), d0, d1).values()]
        self.assertEqual(parts([], 0, 10), [(0, 10)])
        self.assertEqual(parts([100], 0, 10), [(0, 10)])
        self.assertEqual(parts([4.04, 8.08], 0, 20), [(0, round(4.04 - c, 6)), (round(8.08 + c, 6), 20)])
        self.assertEqual(parts([0, 4.04, 8.08, 12.12], 2, 10), [])          # neighbours close the chord
        self.assertEqual(parts([8.08, 0], 0, 10), [(c, round(8.08 - c, 6))])


class Build(unittest.TestCase):
    """options.roadsideKit in a tile (generator.lua ROADS.kitLay, ROADS.kitTrim, VEG.groundGridSample)."""

    def setUp(self):
        self.h = test_road_seat.RoadSeatTests()
        lua = self.h.lua = LuaRuntime(unpack_returned_tuples=True)
        lua.globals().source = (LUA / 'roadside.lua').read_text(encoding='utf8')
        lua.execute("package.loaded['ge/extensions/e2r/roadside'] = assert(loadstring(source, 'roadside'))()")
        self.h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
        self.cell = self.h.cell(self.h.road('r', 250))

    def kit(self, scene):
        return [it for it in scene['items'].values() if it.kit]

    def test_pieces_line_both_edges_of_a_country_road(self):
        _, scene = self.h.build([self.cell], maxTrees=0, maxRocks=0, groundBlock=True, roadsideKit=True)[:2]
        kit = self.kit(scene)
        # 500 m of road, a piece every 4.04 m, two sides (the piece on the tile's east edge is the next tile's)
        self.assertEqual(len(kit), 2 * 124)
        self.assertTrue(all(0 <= it.pos[1] < 500 for it in kit))
        # an untagged service way is drawn 6 m wide (ROADS.YARD.least): the origins 0.3 m past its edges,
        # at the edge's height
        self.assertEqual({round(abs(it.pos[2] - 250), 6) for it in kit}, {3 + OUT})
        self.assertEqual({round(it.pos[3], 3) for it in kit}, {round(20 + test_road_seat.LIFT, 3)})
        self.assertTrue(all(it.prop and it.collision == 'Collision Mesh' and it.roll < 0 for it in kit))
        self.assertTrue(all(it.shape.startswith('/assets/meshes/props/nature/') for it in kit))
        # the same pieces from the tile beside it, where the road goes on
        _, east = self.h.build([self.cell], i=1, maxTrees=0, maxRocks=0, groundBlock=True, roadsideKit=True)[:2]
        ends = sorted(it.pos[1] for it in self.kit(east))
        self.assertAlmostEqual(ends[0] - max(it.pos[1] for it in kit), PERIOD, places=6)

    def test_none_without_the_switch_or_without_the_block(self):
        for options in ({'groundBlock': True}, {'roadsideKit': True}, {'groundBlock': True, 'roadsideKit': True, 'realStyle': False},
                        {'groundBlock': True, 'roadsideKit': True, 'far': True}):
            with self.subTest(options=options):
                scene = self.h.build([self.cell], maxTrees=0, maxRocks=0, **options)[1]
                self.assertEqual(self.kit(scene), [])

    def test_a_piece_takes_the_verges_place_and_the_ground_under_it_is_cut_away(self):
        def edge_quads(road):
            ground = self.h.triangles(road, test_road_seat.GROUND)
            return [t for t in ground if any(abs(abs(p[1] - 250) - 3) < 1e-6 for p in t)]
        plain = self.h.build([self.cell], maxTrees=0, maxRocks=0, groundBlock=True)[0]
        with_kit = self.h.build([self.cell], maxTrees=0, maxRocks=0, groundBlock=True, roadsideKit=True)[0]
        self.assertTrue(edge_quads(plain))
        self.assertEqual([t for t in edge_quads(with_kit) if all(20 < p[0] < 480 for p in t)], [])
        # the block's samples: lower by the hollow beside the road, the same far from it
        grids = []
        for road in (plain, with_kit):
            g = road.ground
            lua = self.h.lua
            unpack = lua.eval("""function(g, name, w)
              local s, t = g[name], {}
              for i = 1, #s, w do
                local v = 0
                for b = w - 1, 0, -1 do v = v * 256 + s:byte(i + b) end
                t[#t + 1] = v
              end
              return t
            end""")
            n, step = int(g.n), float(g.step)
            h = list(unpack(g, 'heights', 2).values())
            grids.append({(g.x0 + (k % n) * step, g.y0 + (k // n) * step): g.base + h[k] * g.range / 65535 for k in range(n * n)})
        before, after = grids
        sink = self.h.lua.eval("package.loaded['ge/extensions/e2r/roadside'].GROUND.sink")
        beside = [after[k] - before[k] for k in before if 100 < k[0] < 400 and abs(abs(k[1] - 250) - 3.5) < .6]
        self.assertTrue(beside)
        self.assertLess(max(beside), -sink * .6)
        self.assertGreater(min(beside), -sink - .02)
        far = [after[k] - before[k] for k in before if abs(k[1] - 250) > 8]
        self.assertLess(max(abs(d) for d in far), .02)
        # on the carriageway's own samples nothing moves
        on = [after[k] - before[k] for k in before if abs(k[1] - 250) < 1.5]
        self.assertLess(max(abs(d) for d in on), .02)


if __name__ == '__main__':
    unittest.main()
