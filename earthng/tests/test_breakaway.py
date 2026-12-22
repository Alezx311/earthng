"""Roadside things a car breaks off (mod/lua/ge/extensions/e2r/breakaway.lua): the shapes and the sections.

    .venv\\Scripts\\python.exe -m unittest earthng.test_breakaway
"""
import math
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import cdae  # noqa: E402
from test_cdae import triangles_of  # noqa: E402

LUA = HERE.parent / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r'

try:
    from lupa import luajit21 as lupa
except ImportError:  # pragma: no cover
    lupa = None


@unittest.skipIf(lupa is None, 'lupa with LuaJIT is not installed')
class Breakaway(unittest.TestCase):
    def setUp(self):
        self.lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute('''
          package.path = [[%s/?.lua;]] .. package.path
          package.preload['ge/extensions/e2r/breakaway'] = function() return dofile([[%s/breakaway.lua]]) end
          breakaway = require('ge/extensions/e2r/breakaway')
          cdae = dofile([[%s/cdae.lua]])
          knock = dofile([[%s/knock.lua]])
        ''' % ((LUA.as_posix(),) * 4))

    def test_a_section_is_a_closed_beam_whose_faces_look_outwards(self):
        # every triangle clockwise seen from its normal's side (the engine's front), the normals unit
        r = self.lua.execute('''
          local out = {}
          for _, post in ipairs({false, true}) do
            local m = breakaway.railMesh(post)
            local bad, lo, hi, long = 0, 1e9, -1e9, 0
            for k = 1, #m.faces, 3 do
              local a, b, c = m.verts[m.faces[k].v + 1], m.verts[m.faces[k + 1].v + 1], m.verts[m.faces[k + 2].v + 1]
              local n = m.normals[m.faces[k].n + 1]
              local ux, uy, uz, vx, vy, vz = b.x - a.x, b.y - a.y, b.z - a.z, c.x - a.x, c.y - a.y, c.z - a.z
              local gx, gy, gz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
              if gx * n.x + gy * n.y + gz * n.z > 1e-9 then bad = bad + 1 end
            end
            for _, n in ipairs(m.normals) do
              if math.abs(n.x * n.x + n.y * n.y + n.z * n.z - 1) > 1e-6 then bad = bad + 1 end
            end
            for _, v in ipairs(m.verts) do
              lo, hi, long = math.min(lo, v.z), math.max(hi, v.z), math.max(long, math.abs(v.x))
            end
            out[#out + 1] = {#m.faces / 3, bad, lo, hi, long}
          end
          return out[1][1], out[1][2], out[1][3], out[1][4], out[1][5], out[2][1], out[2][2], out[2][3]
        ''')
        plain, bad, low, top, half, with_post, bad_post, post_low = r
        self.assertEqual((bad, bad_post), (0, 0))
        self.assertEqual(plain, (6 * 2 + 6 * 2) * 2)          # two skins and two ends of six folds
        self.assertEqual(with_post, plain + 5 * 2)            # and a post: four sides and its top
        self.assertAlmostEqual(low, .43, places=3)            # the beam's foot, its top at .75 m
        self.assertAlmostEqual(top, .75, places=3)
        self.assertAlmostEqual(half, 1.04, places=3)
        self.assertAlmostEqual(post_low, -.3, places=3)       # the post goes into the ground

    def test_the_shape_files_are_whole_shapes_of_the_rail_material(self):
        with tempfile.TemporaryDirectory() as folder:
            self.lua.globals().OUT = folder.replace('\\', '/') + '/'
            n = self.lua.execute('''
              local files = {}
              local n = assert(breakaway.ensure(cdae, function(path, bytes)
                local name = path:match('([^/]+)$')
                local f = assert(io.open(OUT .. name, 'wb'))
                f:write(bytes)
                f:close()
              end))
              return n
            ''')
            self.assertEqual(n, 2)
            for path in sorted(Path(folder).glob('*.cdae')):
                shape = cdae.read(path)
                self.assertEqual(shape['left'], 0, path.name)
                self.assertEqual([m['name'] for m in shape['materials']], ['e2rf_clad_metal'])
                tris = triangles_of(shape['meshes'][0])
                self.assertEqual(len(tris[0]), 58 if 'rail2p' in path.name else 48)

    def test_knock_takes_a_section_as_a_heavy_prop(self):
        r = self.lua.execute('''
          local R = breakaway.RAIL
          local a, b = knock.kindOf(R.shape), knock.kindOf(R.shapePost)
          return a.class, b.class, a.r, b.mass > a.mass, R.shape:sub(1, #breakaway.DIR) == breakaway.DIR
        ''')
        self.assertEqual(r, ('heavy', 'heavy', .55, True, True))

    def test_sections_follow_the_rail_and_its_slope(self):
        # 8 m east on a 10 % climb, then the same with the posts on the other side
        r = self.lua.execute('''
          local pts = {}
          for k = 0, 4 do pts[#pts + 1] = {10 + 2 * k, 5, 100 + .2 * k} end
          local out = {}
          for _, behind in ipairs({1, -1}) do
            breakaway.railSections(pts, behind, function(x) return x < 17.5 end, function(shape, x, y, z, yaw, pitch)
              out[#out + 1] = {shape == breakaway.RAIL.shapePost, x, y, z, yaw, pitch}
            end)
          end
          local flat = {}
          for _, s in ipairs(out) do for _, v in ipairs(s) do flat[#flat + 1] = v end end
          return #out, unpack(flat)
        ''')
        n, flat = r[0], list(r[1:])
        rows = [flat[k:k + 6] for k in range(0, len(flat), 6)]
        self.assertEqual(n, 8)                                  # four stretches a side, all owned
        self.assertEqual([row[0] for row in rows[:4]], [True, False, True, False])
        self.assertEqual([row[1] for row in rows[:4]], [11, 13, 15, 17])
        self.assertAlmostEqual(rows[0][3], 100.1)
        self.assertAlmostEqual(rows[0][4], 0)
        self.assertAlmostEqual(rows[0][5], math.atan2(.2, 2))
        # the other side: turned round, so its own x points back down the slope
        self.assertAlmostEqual(rows[4][4], math.pi)
        self.assertAlmostEqual(rows[4][5], -math.atan2(.2, 2))


@unittest.skipIf(lupa is None, 'lupa with LuaJIT is not installed')
class GeneratorWithBreakaway(unittest.TestCase):
    """The generator with the module in reach, as the game and its workers have it."""

    def setUp(self):
        self.lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute('''
          package.preload['ge/extensions/e2r/breakaway'] = function() return dofile([[%s/breakaway.lua]]) end
        ''' % LUA.as_posix())
        self.generator = self.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k: self.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return self.lua.table_from([self.table(v) for v in value])
        return value

    def build(self, cells, **options):
        options.setdefault('relief', False)
        options['tune'] = {'lanes': 0, 'crown': 0, 'ruts': 0, 'smooth': 0, **(options.get('tune') or {})}
        return self.generator.build(self.table(cells), 0, 0, self.table(options))

    def rail_cell(self):
        rail = {'id': 'g', 'kind': 'guard_rail', 'tags': {'barrier': 'guard_rail'},
                'points': [[100, 100, 0], [200, 100, 0]]}
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 6, 'points': [[100, 96, 0], [204, 96, 0]],
                'tags': {'highway': 'residential', 'sidewalk': 'no'}}
        return [{'roads': [road], 'lines': [rail]}]

    def items(self, scene):
        return [scene['items'][k] for k in range(1, len(scene['items']) + 1)]

    def test_a_guard_rail_is_sections_a_car_knocks_down(self):
        scene = self.build(self.rail_cell())[1]
        rails = [it for it in self.items(scene) if it['streetKind'] == 'rail']
        self.assertEqual(len(rails), 50)                         # 100 m in sections of 2 m
        self.assertTrue(all(it['prop'] and '/e2r_rail2' in it['shape'] for it in rails))
        self.assertEqual(sum('rail2p' in it['shape'] for it in rails), 25)   # a post every other one
        xs = sorted(it['pos'][1] for it in rails)
        self.assertAlmostEqual(xs[0], 101, places=3)
        self.assertAlmostEqual(xs[1] - xs[0], 2, places=3)
        self.assertTrue(all(abs(it['pos'][2] - 100) < 1e-6 for it in rails))
        # and nothing of the beam is left in the tile's own mesh
        metal = sum(len(mesh['faces']) for it in self.items(scene) if it['kind'] == 'proc'
                    for mesh in it['meshes'].values() if mesh['material'] == 'e2rf_clad_metal')
        self.assertEqual(metal, 0)

    def test_a_bridge_approachs_rails_are_sections_too(self):
        # a main road onto a bridge over a hollow: 40 m of rail either side of each approach
        n = 21
        heights = [10 if 200 <= i * 25 <= 300 else 30 for j in range(n) for i in range(n)]
        terrain = {'rect': [0, 0, 500, 500], 'nx': n, 'ny': n, 'heights': heights}
        deck = {'id': 'b', 'nodes': ['b1', 'b2'], 'width': 8, 'points': [[190, 250, 31], [310, 250, 31]],
                'tags': {'highway': 'primary', 'bridge': 'yes', 'layer': '1', 'sidewalk': 'no'}}
        west = {'id': 'w', 'nodes': ['w1', 'b1'], 'width': 8, 'points': [[60, 250, 30], [190, 250, 31]],
                'tags': {'highway': 'primary', 'sidewalk': 'no'}}
        east = {'id': 'e', 'nodes': ['b2', 'e1'], 'width': 8, 'points': [[310, 250, 31], [440, 250, 30]],
                'tags': {'highway': 'primary', 'sidewalk': 'no'}}
        scene = self.build([{'roads': [deck, west, east], 'terrain': terrain}])[1]
        rails = [it for it in self.items(scene) if it['streetKind'] == 'rail']
        self.assertGreaterEqual(len(rails), 60)                  # four rails of ~40 m in sections of 2 m
        self.assertTrue(all(abs(abs(it['pos'][2] - 250) - 4) < 1.5 for it in rails))   # beside the carriageway
        # both sides' posts stand away from the road: the sections of one side are turned round
        yaws = {round(2 * math.atan2(it['rot'][3], it['rot'][4]), 1) % 6.3 for it in rails}
        self.assertGreaterEqual(len(yaws), 2)

    def test_the_rail_is_drawn_as_before_where_sections_are_off(self):
        scene = self.build(self.rail_cell(), breakaway=False)[1]
        self.assertFalse([it for it in self.items(scene) if it['streetKind'] == 'rail'])
        metal = sum(len(mesh['faces']) for it in self.items(scene) if it['kind'] == 'proc'
                    for mesh in it['meshes'].values() if mesh['material'] == 'e2rf_clad_metal')
        self.assertGreater(metal, 100)

    def test_a_traffic_lights_shape_is_the_generators_own_mesh(self):
        counts = self.lua.execute('''
          local g = ...
          local function count(reach)
            local n, mats, lo, hi, left = 0, {}, 1e9, -1e9, 0
            for _, mesh in ipairs(g.signalMeshes(reach)) do
              n = n + #mesh.faces
              mats[mesh.material] = true
              for _, v in pairs(mesh.verts) do
                lo, hi, left = math.min(lo, v.z), math.max(hi, v.z), math.min(left, v.x)
              end
            end
            local names = {}
            for name in pairs(mats) do names[#names + 1] = name end
            table.sort(names)
            return n, table.concat(names, ','), lo, hi, left
          end
          local a = {count(nil)}
          local b = {count(6)}
          return a[1], a[2], a[3], a[4], b[1], b[4], b[5]
        ''', self.generator)
        plain, mats, low, top, armed, arm_top, arm_left = counts
        self.assertGreater(plain, 100)
        self.assertEqual(mats, 'e2rf_lens_dark,e2rf_yard')      # no lit lens in the shape
        self.assertAlmostEqual(low, 0, places=3)
        self.assertAlmostEqual(top, 3.55, places=2)
        self.assertGreater(armed, plain)                         # the taller pole, its arm, a second head
        self.assertGreater(arm_top, 6)
        self.assertLess(arm_left, -5.5)


if __name__ == '__main__':
    unittest.main()
