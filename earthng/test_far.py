"""The far view keeps the ground's true shape and bends it with the Earth (far.lua).

An earlier fold put everything past 7.5 km on a rising bowl: the land stood up behind the town
like the inside of a dish. These tests hold the opposite: past the near world the ground only
sinks, as on a sphere, the far plane bounds what is drawn, and a coarser level hangs a skirt from
the rim of its hole so a seam between levels built for different cameras never opens.
"""
from pathlib import Path
import math
import struct
import unittest

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r/far.lua'


def slope_raster(half=2000.0, step=200.0, grade=0.2, base=200.0, cls=2):
    """EGF1 whose height rises with x, so an edge normal is the slope, not half of it."""
    n = int(2 * half / step)
    u0 = v0 = -n // 2
    heights = []
    for _v in range(n + 1):
        for u in range(n + 1):
            heights.append(int((base + grade * (u0 + u) * step + 500) * 4))
    elev = struct.pack(f'<{len(heights)}H', *heights)
    classes = bytes([cls]) * (n * n)
    head = b'EGF1' + bytes([1]) + struct.pack('<iiIIff', u0, v0, n, n, step, float('nan'))
    return head + elev + classes + bytes(n * n) + bytes(n * n) + struct.pack('<I', 0)


def flat_raster(half, step=200.0, height=100.0, cls=2, forest_box=None):
    """An EGF1 blob: a square region of `half` metres round the origin at one height and class."""
    n = int(2 * half / step)
    u0 = v0 = -n // 2
    elev = struct.pack(f'<{(n + 1) * (n + 1)}H', *([int((height + 500) * 4)] * ((n + 1) * (n + 1))))
    classes = bytearray([cls]) * (n * n)
    if forest_box:
        a0, b0, a1, b1 = forest_box
        for v in range(n):
            for u in range(n):
                x, y = (u0 + u + .5) * step, (v0 + v + .5) * step
                if a0 <= x <= a1 and b0 <= y <= b1:
                    classes[v * n + u] = 3
    head = b'EGF1' + bytes([1]) + struct.pack('<iiIIff', u0, v0, n, n, step, float('nan'))
    return head + elev + bytes(classes) + bytes(n * n) + bytes(n * n) + struct.pack('<I', 0)


class FarCurveTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.globals().far = self.lua.execute(ROOT.read_text(encoding='utf8'))
        self.far = self.lua.globals().far

    def test_flat_inside_the_near_world_then_a_sphere(self):
        r_eff = float(self.far.FAR.R_EFF)
        self.assertEqual(float(self.far.curve(3000, 5000)), 0)
        self.assertAlmostEqual(float(self.far.curve(10000, 5000)), (1e8 - 2.5e7) / (2 * r_eff), places=6)
        # standard refraction: a 2 m eye sees a plain end ~5.4 km out (geometric 5.0 km)
        horizon = math.sqrt(2 * r_eff * 2)
        self.assertGreater(horizon, 5300)
        self.assertLess(horizon, 5600)

    def test_skirts_cover_the_seam_of_a_late_camera(self):
        far = self.far.FAR
        for level in range(1, int(far.LEVELS)):
            s = float(far.BASE) * 2 ** level
            rim = (float(far.N) / 4 - 2) * s
            # the camera moved up to 2*sqrt(2) steps between the coarse and the fine build
            step = rim * (2 * math.sqrt(2) * s) / float(far.R_EFF)
            self.assertGreater(float(self.far.skirt(level)), step)

    def test_staged_meshes_are_released_after_each_successful_spawn(self):
        self.lua.execute('''
          local function up(name, value, set)
            for i=1,200 do
              local n, old = debug.getupvalue(far.update, i)
              if not n then break end
              if n == name then
                if set then debug.setupvalue(far.update, i, value) end
                return old
              end
            end
            error('missing upvalue: '..name)
          end
          local region, source = {}, {}
          source.region = region
          up('RS', {source=source}, true)
          up('active', true, true)
          local bands = {{meshes={{id=1}},faces=1},{meshes={{id=2}},faces=1}}
          local parts = {{meshes={{id=3}},faces=1}}
          local done = {co=coroutine.create(function() end), p={x=0,y=0},
            plan={[0]={circle={0,0,1}}},
            out={[0]={bands=bands,pos={0,0,0},faces=2}, marks={parts=parts,pos={0,0,0},faces=1,count=1}}}
          up('job', done, true)
          hptimer = function() return {stop=function() return 0 end} end
          local spawned, fail = {}, true
          up('spawnHidden', function(name, meshes)
            if fail then error('simulated spawn failure') end
            assert(meshes and meshes[1]); spawned[#spawned+1] = meshes[1].id
          end, true)
          scenetree = {findObject=function() return {setHidden=function() end} end}
          far.applied = true
          local p = {x=0,y=0,z=0}
          far.update(p, source, 1, nil, true)
          local staged = up('staged')
          assert(staged and not bands[1].meshes and not bands[2].meshes and not parts[1].meshes)
          assert(staged.items[1].meshes and staged.items[2].meshes and staged.items[3].meshes)
          assert(not pcall(far.update, p, source, 1, nil, true))
          assert(staged.items[1].meshes, 'failed spawn must retain its mesh for retry')
          fail = false
          for i=1,3 do
            far.update(p, source, 1, nil, true)
            assert(staged.items[i].meshes == nil, 'spawned mesh remains held')
            if i < 3 then assert(staged.items[i+1].meshes, 'future mesh released early') end
          end
          far.update(p, source, 1, nil, true) -- reveal the complete batch
          assert(up('staged') == nil and #spawned == 3)
        ''')


    def test_held_ground_plans_level_zero_again_only_a_while_after_the_last_batch(self):
        # (out/perf p47-user-s: 199 of 252 batches were for held ground alone, ~15 band frames each)
        self.lua.execute('''
          local function up(name, value, set)
            for i=1,200 do
              local n, old = debug.getupvalue(far.update, i)
              if not n then break end
              if n == name then
                if set then debug.setupvalue(far.update, i, value) end
                return old
              end
            end
            error('missing upvalue: '..name)
          end
          local source = {region = {}}
          up('RS', {source=source, list={}, byRegion={}, home={}}, true)
          up('active', true, true)
          local p = {x=10, y=20, z=0}
          local LV = up('plan')(p, 3000, 3000)
          LV.marks = {x=p.x, y=p.y}
          up('LV', LV, true)
          hptimer = function() return {stop=function() return 0 end} end
          far.stale, far.batchAt = true, os.clock()
          far.update(p, source, 3000, nil, true, 3000)
          assert(up('job') == nil, 'held ground right after a batch waits')
          far.batchAt = os.clock() - far.FAR.STALE_GAP - 1
          far.update(p, source, 3000, nil, true, 3000)
          assert(up('job') ~= nil, 'held ground a while after the batch plans level 0 again')
        ''')


    def test_the_build_waits_out_a_frame_that_puts_in_a_shape_file(self):
        self.lua.execute('''
          local function up(name, value, set)
            for i=1,200 do
              local n, old = debug.getupvalue(far.update, i)
              if not n then break end
              if n == name then
                if set then debug.setupvalue(far.update, i, value) end
                return old
              end
            end
            error('missing upvalue: '..name)
          end
          local source = {region = {}}
          up('RS', {source=source, list={}, byRegion={}}, true)
          up('active', true, true)
          local resumed = 0
          up('job', {co=coroutine.create(function() while true do resumed = resumed + 1; coroutine.yield() end end)}, true)
          hptimer = function() return {stop=function() return 0 end} end
          local p = {x=0, y=0, z=0}
          far.hold = true
          far.update(p, source, 1, nil, true)
          assert(resumed == 0, 'no build slice in a shape frame')
          far.hold = false
          far.update(p, source, 1, nil, true)
          assert(resumed == 1)
        ''')

    def test_a_reveal_hides_what_it_replaces_and_deletes_it_a_few_a_frame(self):
        # (out/perf p50/p51: deleting a level's 30-60 bands in the reveal's frame took 30-56 ms)
        self.lua.execute('''
          local function upOf(f, name, value, set)
            for i=1,200 do
              local n, old = debug.getupvalue(f, i)
              if not n then break end
              if n == name then
                if set then debug.setupvalue(f, i, value) end
                return old
              end
            end
            error('missing upvalue: '..name)
          end
          local function up(name, value, set) return upOf(far.update, name, value, set) end
          local source = {region = {}}
          up('RS', {source=source}, true)
          up('active', true, true)
          upOf(up('reveal'), 'current', {[0] = {'old1', 'old2', 'old3'}}, true)
          local objs = {}
          scenetree = {findObject=function(name)
            local o = objs[name]
            if not o then
              o = {hidden=false, deleted=false}
              function o:setHidden(v) self.hidden = v end
              function o:delete() self.deleted = true end
              objs[name] = o
            end
            return o
          end}
          hptimer = function() return {stop=function() return 2 end} end
          far.applied = true
          up('staged', {items={}, next=1, names={[0]={'new1'}},
            done={plan={[0]={circle={0,0,1}}}, out={[0]={faces=1}}, p={x=0,y=0}}}, true)
          local p = {x=0, y=0, z=0}
          far.update(p, source, 1, nil, true)
          assert(up('staged') == nil, 'the batch is revealed')
          for _, name in ipairs({'old1', 'old2', 'old3'}) do
            assert(objs[name].hidden and not objs[name].deleted, 'hidden in the reveal, not deleted: '..name)
          end
          assert(not objs.new1.hidden)
          -- later frames: the next batch waits on the gate; deletes go on, one a frame past DROP_MS
          up('staged', {items={{name='x'}}, next=1, names={}, done={}}, true)
          far.gate = function() return false end
          local function deleted()
            local n = 0
            for _, name in ipairs({'old1', 'old2', 'old3'}) do if objs[name].deleted then n = n + 1 end end
            return n
          end
          far.hold = true
          far.update(p, source, 1, nil, true)
          assert(deleted() == 0, 'no deletes in a shape frame')
          far.hold = false
          far.update(p, source, 1, nil, true)
          assert(deleted() == 1, 'one delete over the frame budget')
          far.update(p, source, 1, nil, true)
          far.update(p, source, 1, nil, true)
          assert(deleted() == 3 and not objs.new1.deleted)
          far.gate = nil
        ''')


class FarLevelTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.globals().far = self.lua.execute(ROOT.read_text(encoding='utf8'))
        self.far = self.lua.globals().far
        self.lua.globals().blob = flat_raster(30000, forest_box=(-12000, 6000, -8000, 9000))
        self.lua.execute('R = far.parse(blob)')

    def levels(self, cam=(150.0, -90.0), hole=4600.0, levels=2, drop=None):
        lua = self.lua
        lua.execute(f'out, P = far.buildLevels(R, {{x = {cam[0]}, y = {cam[1]}, z = 102}}, {hole}, {levels}, '
                    f'{"nil" if drop is None else drop})')
        out = lua.globals().out
        result = {}
        for level in range(levels):
            built = out[level]
            if built is None:
                continue
            px, py = float(built.pos[1]), float(built.pos[2])
            meshes = {}
            for b in range(1, len(built.bands) + 1):
                band = built.bands[b]
                self.assertLess(int(band.faces), 12000, 'a band is one frame of createMesh')
                for k in range(1, len(band.meshes) + 1):
                    m = band.meshes[k]
                    verts = [(float(m.verts[i].x) + px, float(m.verts[i].y) + py, float(m.verts[i].z))
                             for i in range(1, len(m.verts) + 1)]
                    meshes.setdefault(str(m.material), []).extend(verts)
            result[level] = meshes
        return result

    def test_a_band_ends_at_its_triangle_budget(self):
        # a forest raised over the ground costs ~3x its quads: by rows alone such a band took ~30 ms
        # of createMesh in one frame (out/perf p50-user-s far spawnMax 29.8)
        self.lua.globals().blob = flat_raster(30000, forest_box=(-30000, -30000, 30000, 30000))
        self.lua.execute('R = far.parse(blob)')
        self.lua.execute('out, P = far.buildLevels(R, {x = 150, y = -90, z = 102}, 4600, 2, nil)')
        cap, row = int(self.far.FAR.BAND_TRIS), 6 * int(self.far.FAR.N)
        for level in range(2):
            built = self.lua.globals().out[level]
            faces = [int(built.bands[b].faces) for b in range(1, len(built.bands) + 1)]
            self.assertTrue(faces)
            # (skirts are not in the estimate: an edge row may run over by one)
            self.assertLessEqual(max(faces), cap + row, faces)
            self.assertGreater(len(faces), 128 // int(self.far.FAR.BAND), 'bands split under the rows cap')

    def test_the_ground_only_sinks_with_distance(self):
        cam = (150.0, -90.0)
        built = self.levels(cam)
        far = self.far.FAR
        ground = [v for level in built.values() for v in level.get('e2rfar_meadow', [])]
        self.assertGreater(len(ground), 1000)
        top = 0
        for x, y, z in ground:
            d = math.hypot(x - cam[0], y - cam[1])
            if z > 99:   # skirts hang lower; the ground itself is at 100 minus the curve
                expect = 100 - float(self.far.curve(d, 4600)) - (float(far.DROP) if d < 5600 else 0)
                self.assertAlmostEqual(z, expect, delta=float(far.DROP) + .01)
            if d > 15000:
                top = max(top, z)
        # nothing out there rises over the near ground: no bowl
        self.assertLess(top, 100 - float(self.far.curve(15000, 4600)) + .01)

    def test_level_zero_fills_up_to_the_built_ground_and_sinks_under_the_planned_horizon(self):
        # 13.11: the hole went to the planned DEM horizon (4.6 km) while only the city tiles were
        # in, and a disc of nothing stood round them. Now the hole is where built ground ends.
        cam = (150.0, -90.0)
        built = self.levels(cam, hole=1000.0, levels=1, drop=4600.0)
        ground = [v for v in built[0].get('e2rfar_meadow', []) if v[2] > 90]
        near = [math.hypot(x - cam[0], y - cam[1]) for x, y, _ in ground]
        self.assertGreater(len(ground), 100)
        self.assertGreater(min(near), 1000 - 200 * math.sqrt(2))
        self.assertLess(min(near), 1400)
        drop = float(self.far.FAR.DROP)
        for (x, y, z), d in zip(ground, near):
            if d <= 4600:   # under the planned horizon: sunk, and the Earth still flat
                self.assertAlmostEqual(z, 100 - drop, delta=.01)
            elif d < 4600 + 1000:   # sunk, and bent from the planned horizon on
                self.assertAlmostEqual(z, 100 - drop - float(self.far.curve(d, 4600)), delta=.01)

    def test_level_zero_leaves_out_the_built_cells_past_its_disc(self):
        # 18.11: at speed the tiles behind the car go, the disc shrank to them (~200 m), and level 0,
        # sunk only 6 m, stood over every built tile ahead: flat planes across the road and a
        # terraced wall. Past the disc it now leaves out the quads lying wholly on built cells.
        lua = self.lua
        cam = (150.0, -90.0)
        lua.execute('ahead = function(i, j, x, y) return x > 0 end')
        lua.execute(f'out, P = far.buildLevels(R, {{x = {cam[0]}, y = {cam[1]}, z = 102}}, 200, 1, 4600, ahead, 500)')
        built = lua.globals().out[0]
        px, py = float(built.pos[1]), float(built.pos[2])
        ground = []
        for b in range(1, len(built.bands) + 1):
            band = built.bands[b]
            for k in range(1, len(band.meshes) + 1):
                m = band.meshes[k]
                if str(m.material) != 'e2rfar_meadow':
                    continue
                ground += [(float(m.verts[i].x) + px, float(m.verts[i].y) + py, float(m.verts[i].z))
                           for i in range(1, len(m.verts) + 1)]

        def inside(x0, x1, y0, y1):
            return [v for v in ground if x0 < v[0] < x1 and y0 < v[1] < y1 and v[2] > 90]
        # built ground ahead, well inside the planned horizon: nothing of level 0 over it
        self.assertEqual(inside(600, 3000, -2000, 2000), [])
        # the cells still missing (behind): level 0 fills them up to its small disc
        behind = inside(-3000, -600, -2000, 2000)
        self.assertGreater(len(behind), 100)
        # past the planned horizon it stays, sunk under the DEM horizon's own ground as before
        self.assertGreater(len(inside(4800, 5600, -500, 500)), 0)
        # cells are taken only wholly inside the planned radius
        cells = lua.eval('far.cellsBuilt({x = 150, y = -90}, 4600, ahead, 500)')
        for i in cells.set.keys():
            for j in cells.set[i].keys():
                x0, y0 = i * 500, j * 500
                far_x = max(abs(x0 - cam[0]), abs(x0 + 500 - cam[0]))
                far_y = max(abs(y0 - cam[1]), abs(y0 + 500 - cam[1]))
                self.assertLessEqual(math.hypot(far_x, far_y), 4600)
                self.assertGreaterEqual(x0, 0)

    def test_ground_reach_stops_at_the_first_missing_cell_with_data(self):
        lua = self.lua
        lua.execute('''
          p = {x = 250, y = 250}
          inside = function(i, j, x, y) return math.sqrt((x - 250) ^ 2 + (y - 250) ^ 2) < 1600 end
          everything = function() return true end
          nothing = function() return false end
        ''')
        self.assertEqual(float(lua.eval('far.reachOver(R, p, 4600, everything)')), 4600)
        self.assertEqual(float(lua.eval('far.reachOver(R, p, 4600, nothing)')), 0)
        reach = float(lua.eval('far.reachOver(R, p, 4600, inside)'))
        # the 3x3 ring round the car's cell is in (centres up to 707 m), the next one starts 750 m out
        self.assertGreater(reach, 700)
        self.assertLess(reach, 1600)
        # past the raster's data nothing is waited for: a small region counts as all built
        small = LuaRuntime()
        small.globals().far = small.execute(ROOT.read_text(encoding='utf8'))
        small.globals().blob = flat_raster(1000)
        small.execute('R = far.parse(blob); p = {x = 0, y = 0}; inside = function(i, j, x, y) return math.abs(x) < 1000 and math.abs(y) < 1000 end')
        self.assertEqual(float(small.eval('far.reachOver(R, p, 4600, inside)')), 4600)

    def test_a_coarse_level_hangs_a_skirt_from_its_hole(self):
        built = self.levels()
        low = [z for z in (v[2] for v in built[1].get('e2rfar_meadow', []))]
        depth = float(self.far.skirt(1))
        self.assertTrue(any(z < 100 - depth + 1 for z in low), 'no skirt under the hole rim of level 1')

    def test_the_forest_stands_as_a_canopy(self):
        built = self.levels()
        canopy = [v for level in built.values() for v in level.get('e2rfar_canopy', [])]
        self.assertTrue(canopy)
        for x, y, z in canopy:
            self.assertGreater(z, 100 - float(self.far.curve(math.hypot(x, y), 4600)) + 10)

    def test_an_edge_normal_is_the_full_slope(self):
        self.assertAlmostEqual(float(self.far.FAR.FOG), 6e-5)
        self.lua.globals().blob = slope_raster()
        self.lua.execute('R = far.parse(blob)')
        built = self.levels(cam=(0.0, 0.0), hole=400.0, levels=1)
        meadow = built[0]['e2rfar_meadow']
        # west edge of the level: the old clamp made this about half the slope (-0.1)
        west = min(v[0] for v in meadow)
        normals = self.lua.globals().out[0].bands
        steep = []
        for b in range(1, len(normals) + 1):
            band = normals[b]
            px = float(self.lua.globals().out[0].pos[1])
            for k in range(1, len(band.meshes) + 1):
                mesh = band.meshes[k]
                if str(mesh.material) != 'e2rfar_meadow':
                    continue
                for i in range(1, len(mesh.verts) + 1):
                    z = float(mesh.verts[i].z)
                    if abs(float(mesh.verts[i].x) + px - west) < 1 and z > 200 + 0.2 * west - 2:
                        steep.append(float(mesh.normals[i].x))
        self.assertTrue(steep, 'no ground vertex on the west edge')
        self.assertLess(max(steep), -0.15)

    def test_nothing_past_the_far_plane(self):
        self.lua.execute('far.FAR.VIEW = 12000')
        built = self.levels(levels=2)
        for level in built.values():
            for verts in level.values():
                for x, y, _ in verts:
                    self.assertLess(math.hypot(x - 150, y + 90), 12000 + 2 * 400 * 1.5)


class FarTexturedTests(unittest.TestCase):
    """With a colour map the ground is one textured surface: forests swell, nothing stands as a box."""

    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.globals().far = self.lua.execute(ROOT.read_text(encoding='utf8'))
        self.lua.globals().blob = flat_raster(30000, forest_box=(-12000, 6000, -8000, 9000))
        self.lua.execute("R = far.parse(blob); R.texMat = 'e2rfar_tex_test'")

    def test_one_textured_surface_with_uvs_and_a_forest_dome(self):
        lua = self.lua
        lua.execute('out, P = far.buildLevels(R, {x = 150, y = -90, z = 102}, 4600, 2)')
        out = lua.globals().out
        names, top, uvs = set(), 0, 0
        for level in range(2):
            built = out[level]
            px, py = float(built.pos[1]), float(built.pos[2])
            for b in range(1, len(built.bands) + 1):
                band = built.bands[b]
                for k in range(1, len(band.meshes) + 1):
                    m = band.meshes[k]
                    names.add(str(m.material))
                    self.assertEqual(len(m.uvs), len(m.verts))
                    for i in range(1, len(m.verts) + 1):
                        u, v = float(m.uvs[i].u), float(m.uvs[i].v)
                        x, y = float(m.verts[i].x) + px, float(m.verts[i].y) + py
                        # the raster spans -30..30 km: u runs west to east, v north to south
                        self.assertAlmostEqual(u, (x + 30000) / 60000, places=4)
                        self.assertAlmostEqual(v, 1 - (y + 30000) / 60000, places=4)
                        uvs += 1
                        if -11000 < x < -9000 and 7000 < y < 8000:
                            ground = 100 - float(self.far.curve(math.hypot(x - 150, y + 90), 4600))
                            top = max(top, float(m.verts[i].z) - ground)
        self.assertEqual(names, {'e2rfar_tex_test'})
        self.assertGreater(uvs, 1000)
        self.assertGreater(top, float(self.far.FAR.CANOPY) - 1, 'the wood stands up as a dome')

    @property
    def far(self):
        return self.lua.globals().far


class FarRasterTests(unittest.TestCase):
    def parsed(self, marks):
        lua = LuaRuntime()
        lua.globals().far = lua.execute(ROOT.read_text(encoding='utf8'))
        lua.globals().blob = flat_raster(2000)[:-4] + struct.pack('<I', len(marks)) + b''.join(marks)
        lua.execute('parsed = far.parse(blob)')
        return lua, lua.globals().parsed

    def test_legacy_29_byte_landmarks_decode(self):
        # an earlier writer stored 7 f32 and a u8 kind
        marks = [struct.pack('<7fB', 100 * k, -50, 120, 40 + k, 12, 8, .5, 2) for k in range(3)]
        lua, parsed = self.parsed(marks)
        self.assertEqual(int(parsed.markCount), 3)
        self.assertAlmostEqual(float(lua.eval('parsed.markFloats[8 + 3]')), 41)
        self.assertEqual(float(lua.eval('parsed.markFloats[8 + 7]')), 2)

    def test_32_byte_landmarks_decode(self):
        marks = [struct.pack('<8f', 100 * k, -50, 120, 40 + k, 12, 8, .5, 1) for k in range(2)]
        lua, parsed = self.parsed(marks)
        self.assertEqual(int(parsed.markCount), 2)
        self.assertAlmostEqual(float(lua.eval('parsed.markFloats[8 + 3]')), 41)
        self.assertEqual(float(lua.eval('parsed.markFloats[7]')), 1)

    def glass_faces(self, height):
        mark = struct.pack('<8f', 8000, 0, 100, height, 18, 12, 0, 1)
        blob = flat_raster(20000)[:-4] + struct.pack('<I', 1) + mark
        lua = LuaRuntime()
        lua.globals().far = lua.execute(ROOT.read_text(encoding='utf8'))
        lua.globals().blob = blob
        lua.execute('R = far.parse(blob); marks = far.buildMarks(R, {x=0, y=0, z=100}, 2000)')
        self.assertEqual(int(lua.eval('#marks.parts')), 1)
        n = int(lua.eval('#marks.parts[1].meshes'))
        glass = 0
        for i in range(1, n + 1):
            if str(lua.eval(f'marks.parts[1].meshes[{i}].material')) == 'e2rfar_glass':
                glass = int(lua.eval(f'#marks.parts[1].meshes[{i}].faces'))
        self.assertEqual(int(lua.eval('marks.count')), 1)
        return glass

    def test_a_tall_tower_carries_more_glass_than_a_short_block(self):
        # one row is 4 walls * 2 triangles * 3 indices; 90 m is three rows, 42 m is one
        self.assertEqual(self.glass_faces(42), 24)
        self.assertEqual(self.glass_faces(90), 72)

    def test_a_city_of_towers_spawns_in_parts_the_game_can_take(self):
        # Kyiv: 1800 towers with glass were 94k vertices in one createMesh, and the game spun in
        # it (13.11). Every object stays under MARK_VERTS plus one box, every index list under 16 bits.
        marks = [struct.pack('<8f', 6000 + 40 * (k % 60), 40 * (k // 60), 100, 90, 18, 12, 0, 1) for k in range(2000)]
        blob = flat_raster(20000)[:-4] + struct.pack('<I', len(marks)) + b''.join(marks)
        lua = LuaRuntime()
        lua.globals().far = lua.execute(ROOT.read_text(encoding='utf8'))
        lua.globals().blob = blob
        lua.execute('R = far.parse(blob); marks = far.buildMarks(R, {x=0, y=0, z=100}, 2000)')
        self.assertEqual(int(lua.eval('marks.count')), 1800)
        parts = int(lua.eval('#marks.parts'))
        self.assertGreater(parts, 1)
        total = 0
        for k in range(1, parts + 1):
            verts = int(lua.eval(f'marks.parts[{k}].verts'))
            self.assertLessEqual(verts, 16000 + 68)
            total += verts
            for i in range(1, int(lua.eval(f'#marks.parts[{k}].meshes')) + 1):
                self.assertLess(int(lua.eval(f'#marks.parts[{k}].meshes[{i}].faces')), 65536)
        self.assertEqual(total, int(lua.eval('marks.verts')))
        # 1800 boxes: 16 wall + 4 roof vertices each, and three glass rows of 4 walls * 4
        self.assertEqual(total, 1800 * (16 + 4 + 48))


if __name__ == '__main__':
    unittest.main()
