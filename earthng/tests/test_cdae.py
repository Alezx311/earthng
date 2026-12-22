"""The compiled-shape writers: earthng/cdae.py, mod/lua/ge/extensions/e2r/cdae.lua and tileshapes.lua.

    .venv\\Scripts\\python.exe -m unittest earthng.test_cdae
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import cdae  # noqa: E402

LUA = HERE.parent / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r'

try:
    from lupa import luajit21 as lupa
except ImportError:  # pragma: no cover
    lupa = None


def triangles_of(mesh):
    """The mesh's triangles as sets of rounded corner positions, by material index."""
    n = mesh['verts'][0]
    pos = struct.unpack(f'<{n * 3}f', mesh['verts'][2])
    idx = struct.unpack(f"<{mesh['indices'][0]}I", mesh['indices'][2])
    prims = struct.unpack(f"<{mesh['primitives'][0] * 3}I", mesh['primitives'][2])
    out = {}
    for k in range(0, len(prims), 3):
        start, count, material = prims[k], prims[k + 1], prims[k + 2] & cdae.MATERIAL_MASK
        for t in range(start, start + count, 3):
            corners = tuple(tuple(round(v, 3) for v in pos[idx[t + c] * 3:idx[t + c] * 3 + 3]) for c in range(3))
            out.setdefault(material, []).append(corners)
    return out


class PythonWriter(unittest.TestCase):
    def test_a_written_shape_reads_back_whole(self):
        mesh = cdae.grid(4, size=8.0, materials=2)
        data = cdae.write(None, [mesh], visible_size=2.0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'grid.cdae'
            path.write_bytes(data)
            shape = cdae.read(path)
        self.assertEqual(shape['left'], 0)
        self.assertEqual(shape['version'] & 0xff, cdae.VERSION)
        self.assertEqual(shape['header']['bodysize'], shape['bodyBytes'])
        self.assertEqual([m['name'] for m in shape['materials']], ['e2r_cdae_test_0', 'e2r_cdae_test_1'])
        self.assertEqual(shape['meshes'][0]['verts'][0], 25)
        self.assertEqual(shape['meshes'][0]['indices'][0], 4 * 4 * 6)
        self.assertEqual(shape['meshes'][0]['tangents'][0], 25)
        # one detail level that names all its triangles
        detail = struct.unpack('<3i3fi2i2IfI', shape['details'][2])
        self.assertEqual(detail[6], 32)

    def test_the_grid_faces_up_for_the_engine(self):
        # the engine draws and collides the clockwise side (research/fast-tiles, p3b)
        mesh = cdae.grid(2, size=2.0)
        part = mesh['parts'][0][1]
        p = mesh['positions']
        a, b, c = (p[i * 3:i * 3 + 2] for i in part[:3])
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        self.assertLess(cross, 0)

    def test_a_whole_float_is_written_as_an_int(self):
        self.assertEqual(bytes(cdae.pack(cdae.F32(25.0), bytearray())), b'\x19')
        self.assertEqual(bytes(cdae.pack(1.5, bytearray())), b'\xca' + struct.pack('>f', 1.5))


@unittest.skipIf(lupa is None, 'lupa.luajit21 is not installed')
class LuaWriter(unittest.TestCase):
    def setUp(self):
        self.lua = lupa.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("package.path = %r .. package.path" % (str(LUA.parents[2]).replace('\\', '/') + '/?.lua;'))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def build(self, body):
        """Run `body` (Lua, given `writer`, `shapes` and `write(path, bytes)`), return what it returns."""
        fn = self.lua.eval('''function(folder, body)
          local writer = require('ge/extensions/e2r/cdae')
          local shapes = require('ge/extensions/e2r/tileshapes')
          -- (every material into files unless the test says otherwise: tileshapes.CUT)
          shapes.CUT, shapes.BIN = {}, 1500
          -- (and no palette unless the test gives one: tileshapes.PALETTE, NEAR_PALETTE)
          shapes.PALETTE, shapes.NEAR_PALETTE = false, false
          local function write(path, bytes) local f = io.open(folder .. '/' .. path, 'wb'); if type(bytes) == 'table' then for _, p in ipairs(bytes) do f:write(p) end else f:write(bytes) end; f:close() end
          return assert(loadstring(body))(writer, shapes, write)
        end''')
        return fn(self.tmp.name.replace('\\', '/'), body)

    QUAD = '''
      local function quad(material, z)
        -- two triangles, clockwise from above; the corners share one normal
        local verts = {{x = 0, y = 0, z = z}, {x = 1, y = 0, z = z}, {x = 1, y = 1, z = z}, {x = 0, y = 1, z = z}}
        local uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 1, v = -1}, {u = 0, v = -1}}
        local faces = {}
        for _, v in ipairs({0, 2, 1, 0, 3, 2}) do faces[#faces + 1] = {v = v, n = 0, u = v} end
        return {verts = verts, normals = {{x = 0, y = 0, z = 1}}, uvs = uvs, faces = faces, material = material}
      end
    '''

    def test_meshes_become_one_object_with_a_part_a_material(self):
        stats = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local b = writer.builder()
          b:add('solid', quad('e2rf_road', 0))
          b:add('solid', quad('e2rf_ground', 0), 10, 0, 0)
          b:add('solid', quad('e2rf_road', 0), 20, 0, 0)
          local bytes, stats = b:encode(2)
          write('one.cdae', bytes)
          return stats
        ''')
        self.assertEqual(dict(stats), {'triangles': 6, 'objects': 1, 'materials': 2})
        shape = cdae.read(Path(self.tmp.name) / 'one.cdae')
        self.assertEqual(shape['left'], 0)
        self.assertEqual(shape['header']['objectNames'], ['solid'])
        self.assertEqual([m['name'] for m in shape['materials']], ['e2rf_road', 'e2rf_ground'])
        mesh = shape['meshes'][0]
        self.assertEqual(mesh['verts'][0], 12)          # a corner met again is one vertex
        by_material = triangles_of(mesh)
        self.assertEqual(len(by_material[0]), 4)
        self.assertEqual(len(by_material[1]), 2)
        # the second road quad stands 20 m along x
        self.assertIn(((20.0, 0.0, 0.0), (21.0, 1.0, 0.0), (21.0, 0.0, 0.0)), by_material[0])
        self.assertEqual(mesh['bounds'], [0, 0, 0, 21, 1, 0])

    def test_a_meshs_colour_is_on_its_vertices_and_the_rest_are_white(self):
        self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local b = writer.builder()
          b:add('quiet', quad('e2rf_road', 0))
          local tinted = quad('e2rf_road', 0)
          tinted.color = {1, .5, 0}
          b:add('quiet', tinted, 10, 0, 0)
          write('tint.cdae', (b:encode(2)))
          local plain = writer.builder()
          plain:add('quiet', quad('e2rf_road', 0))
          write('plain.cdae', (plain:encode(2)))
        ''')
        mesh = cdae.read(Path(self.tmp.name) / 'tint.cdae')['meshes'][0]
        count, size, data = mesh['colors']
        self.assertEqual((count, size), (mesh['verts'][0], 4))
        colours = [tuple(data[k:k + 4]) for k in range(0, len(data), 4)]
        # the plain quad's four corners first, then the tinted one's: r, g, b, a bytes
        self.assertEqual(colours, [(255, 255, 255, 255)] * 4 + [(255, 128, 0, 255)] * 4)
        # without a colour the file carries none
        self.assertEqual(cdae.read(Path(self.tmp.name) / 'plain.cdae')['meshes'][0]['colors'][0], 0)

    def test_a_file_built_with_the_spare_tables_of_another_is_the_same(self):
        same = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local function file(shift)
            local b = writer.builder()
            for k = 0, 40 do b:add('solid', quad(k % 3 == 0 and 'a' or 'b', k * .1), k * shift, 0, 0) end
            local bytes = b:encode(2)
            b:release()
            return bytes
          end
          -- a bigger file first, so the spare tables hold more than the next one fills
          local big = file(3)
          local spare = writer.spareCount()
          local again, fresh = file(1), nil
          writer.SPARE = 0
          package.loaded['ge/extensions/e2r/cdae'] = nil
          writer = require('ge/extensions/e2r/cdae')
          writer.SPARE = 0
          fresh = file(1)
          return {spare = spare, same = again == fresh, differs = big ~= fresh}
        ''')
        self.assertGreater(same.spare, 0)
        self.assertTrue(same.same)
        self.assertTrue(same.differs)

    def test_the_triangles_keep_the_generators_winding(self):
        self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local b = writer.builder()
          b:add('solid', quad('m', 0))
          write('wind.cdae', (b:encode(2)))
        ''')
        mesh = cdae.read(Path(self.tmp.name) / 'wind.cdae')['meshes'][0]
        (a, b, c) = triangles_of(mesh)[0][0]
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        self.assertLess(cross, 0, 'clockwise from above: the side the engine draws')

    def test_tangents_lie_along_u_with_the_games_hand(self):
        self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local b = writer.builder()
          b:add('solid', quad('m', 0))
          write('tan.cdae', (b:encode(2)))
        ''')
        mesh = cdae.read(Path(self.tmp.name) / 'tan.cdae')['meshes'][0]
        tangents = struct.unpack(f"<{mesh['tangents'][0] * 4}f", mesh['tangents'][2])
        for v in range(0, len(tangents), 4):
            self.assertAlmostEqual(tangents[v], 1.0, places=5)      # u grows along +x
            self.assertAlmostEqual(tangents[v + 1], 0.0, places=5)
            self.assertEqual(tangents[v + 3], -1.0)                 # as the game bakes a map that is not mirrored

    def test_a_block_boundary_loses_no_number(self):
        # the packer writes 64 numbers a block: counts on both sides of a block's edge
        values = self.build('''
          local writer = ...
          local out = {}
          for _, count in ipairs({1, 63, 64, 65, 200}) do
            local t = {}
            for k = 1, count do t[k] = k * .5 end
            out[#out + 1] = #writer.floatBytes(t, count) / 4
            local ints = {}
            for k = 1, count do ints[k] = k + 70000 end
            out[#out + 1] = #writer.uintBytes(ints, count) / 4
          end
          return table.concat(out, ' ')
        ''')
        self.assertEqual(values, '1 1 63 63 64 64 65 65 200 200')

    def test_a_class_past_the_engines_vertex_limit_is_several_meshes(self):
        # the engine's indices are 16-bit: 23.11 a town scene of one 150 000-vertex mesh drew beams across streets
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          writer.VERTICES = 10
          local b = writer.builder()
          for k = 1, 7 do b:add('solid', quad('m', 0), k * 2, 0, 0) end
          b:add('quiet', quad('m', 0))
          local bytes, stats = b:encode(2)
          write('split.cdae', bytes)
          return stats.objects, stats.triangles
        ''')
        self.assertEqual(tuple(result), (5, 16))
        shape = cdae.read(Path(self.tmp.name) / 'split.cdae')
        self.assertEqual(shape['header']['objectNames'], ['solid', 'solid_2', 'solid_3', 'solid_4', 'quiet'])
        for mesh in shape['meshes']:
            self.assertLessEqual(mesh['verts'][0], 10)
            indices = struct.unpack(f"<{mesh['indices'][0]}I", mesh['indices'][2])
            self.assertLess(max(indices), mesh['verts'][0])

    def test_the_python_writer_refuses_a_mesh_past_the_limit(self):
        mesh = cdae.grid(256)       # 257 x 257 vertices
        with self.assertRaises(ValueError):
            cdae.write(None, [mesh])

    def test_a_layer_is_packed_by_collision_class(self):
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CELLS = {}
          local function item(material, extra)
            local it = {kind = 'proc', name = 'x', pos = {250, 250, 0}, meshes = {quad(material, 0)}, triangles = 2, layer = 'road'}
            for k, v in pairs(extra or {}) do it[k] = v end
            return it
          end
          local manifest = {key = '0_0', items = {
            item('e2rf_road_asphalt'),                       -- the car drives on it
            item('e2rf_mark'),                               -- drawn only
            item('e2rf_col_ground', {proxy = true, cell = {1, 1, 64}}),   -- a hidden proxy: left alone
            {kind = 'static', shape = '/levels/x/tree.dae', pos = {1, 2, 3}},
            item('e2rf_kerb'),
          }}
          local stats = shapes.pack(manifest, 'road', function(class) return 'road_' .. class .. '.cdae' end, write)
          local kinds = {}
          for _, it in ipairs(manifest.items) do
            kinds[#kinds + 1] = it.kind .. (it.kind == 'shape' and ((it.solid and ':solid:' or ':quiet:') .. it.triangles .. ':' .. table.concat(it.mats, '+')) or '')
          end
          return table.concat(kinds, ' '), stats.shapes, stats.objects, stats.left
        ''')
        kinds, shapes_made, objects, left = result
        self.assertEqual(kinds, 'proc static shape:solid:4:e2rf_road_asphalt+e2rf_kerb shape:quiet:2:e2rf_mark')
        self.assertEqual((shapes_made, objects, left), (2, 3, 1))
        solid = cdae.read(Path(self.tmp.name) / 'road_solid.cdae')
        self.assertEqual([m['name'] for m in solid['materials']], ['e2rf_road_asphalt', 'e2rf_kerb'])

    def test_a_road_is_met_through_the_proxies_of_its_cells(self):
        # a rebuild takes the cells round the car, not whole tiles (out/perf p20-p23: 100-200k road
        # triangles from 3-7 tiles a rebuild, 26-36 ms)
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CELLS = {road = 64}
          local function item(material, pos, extra)
            local it = {kind = 'proc', name = 'x', pos = pos, meshes = {quad(material, 0)}, triangles = 2, layer = 'road'}
            for k, v in pairs(extra or {}) do it[k] = v end
            return it
          end
          local ground = item('e2rf_col_ground', {250, 250, 0}, {proxy = true, cell = {3, 3, 64}})
          local manifest = {key = '0_0', items = {
            item('e2rf_road_asphalt', {250, 250, 0}),        -- cell 3_3: into the ground's proxy
            item('e2rf_mark', {250, 250, 0}),                -- drawn only
            ground,
            item('e2rf_kerb', {300, 250, 0}),                -- cell 4_3: a proxy of its own
          }}
          local stats = shapes.pack(manifest, 'road', function(class) return 'cells_' .. class .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(manifest.items) do
            out[#out + 1] = it.kind .. (it.proxy and (':proxy:' .. it.cell[1] .. '_' .. it.cell[2] .. ':' .. it.triangles
              .. ':' .. table.concat(it.mats or {}, '+')) or '') .. (it.kind == 'shape' and ((it.solid and ':solid:' or ':quiet:')
              .. it.triangles .. ':' .. table.concat(it.mats, '+')) or '')
          end
          local own = manifest.items[2]
          local v = own.meshes and own.meshes[1] and own.meshes[1].verts[2]
          return table.concat(out, ' '), stats.cells, stats.cellTriangles, v and (v.x .. ',' .. v.y) or ''
        ''')
        kinds, cells, triangles, corner = result
        self.assertEqual(kinds, 'proc:proxy:3_3:4:e2rf_road_asphalt proc:proxy:4_3:2:e2rf_kerb '
                                'shape:quiet:6:e2rf_road_asphalt+e2rf_mark+e2rf_kerb')
        self.assertEqual((cells, triangles), (2, 4))
        # the kerb's proxy stands at the layer's origin, its corners moved by the item's offset
        self.assertEqual(corner, '51,1')
        self.assertFalse((Path(self.tmp.name) / 'cells_solid.cdae').exists())

    def test_two_meshes_of_a_material_in_a_cell_keep_their_own_corners(self):
        # each source mesh numbers its corners from 0: one index map for both joined the second's
        # faces to the first's corners, slivers across the road that stopped the car (out/perf p25)
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CELLS = {road = 64}
          local function item(x)
            return {kind = 'proc', name = 'x', pos = {x, 200, 0}, meshes = {quad('e2rf_road_asphalt', 0)}, triangles = 2, layer = 'road'}
          end
          local manifest = {key = '0_0', items = {item(200), item(210)}}
          shapes.pack(manifest, 'road', function(class) return 'two_' .. class .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(manifest.items) do
            if it.proxy then
              local mesh = it.meshes[1]
              for k = 1, #mesh.faces do
                local v = mesh.verts[mesh.faces[k].v + 1]
                out[#out + 1] = (v.x + it.pos[1]) .. ',' .. (v.y + it.pos[2])
              end
            end
          end
          return table.concat(out, ' ')
        ''')
        self.assertEqual(result, '200,200 201,201 201,200 200,200 200,201 201,201 '
                                 '210,200 211,201 211,200 210,200 210,201 211,201')

    def test_a_class_is_cut_into_files_of_a_few_materials(self):
        # a new shape file holds a frame ~1.3 ms for each of its materials: a hundred in one was 110-230 ms
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.MATERIALS = 3
          local items = {}
          for k = 1, 7 do
            items[k] = {kind = 'proc', pos = {0, 0, 0}, meshes = {quad('e2rf_wall_' .. k, 0)}, triangles = 2, layer = 'far'}
          end
          -- a material met again goes where its first mesh went
          items[8] = {kind = 'proc', pos = {5, 0, 0}, meshes = {quad('e2rf_wall_2', 0)}, triangles = 2, layer = 'far'}
          local manifest = {key = '0_0', items = items}
          local stats = shapes.pack(manifest, 'far', function(name) return 'cut_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(manifest.items) do out[#out + 1] = it.name .. '=' .. #it.mats .. ':' .. it.triangles end
          return table.concat(out, ' '), stats.shapes
        ''')
        names, count = result
        self.assertEqual(names, 'e2rs_0_0_far_solid=3:8 e2rs_0_0_far_solid2=3:6 e2rs_0_0_far_solid3=1:2')
        self.assertEqual(count, 3)
        first = cdae.read(Path(self.tmp.name) / 'cut_solid.cdae')
        self.assertEqual([m['name'] for m in first['materials']], ['e2rf_wall_1', 'e2rf_wall_2', 'e2rf_wall_3'])

    def test_a_files_triangles_are_capped_and_a_materials_meshes_stay_together(self):
        # a kit's walls of 200 000 triangles in one file held a frame 56-70 ms (out/perf 28.11)
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.TRIANGLES = 4
          local items = {}
          -- materials met in turn a, b, a, b, a: a's three quads go together, then b's two
          for k, m in ipairs({'a', 'b', 'a', 'b', 'a'}) do
            items[k] = {kind = 'proc', pos = {k, 0, 0}, meshes = {quad('e2rf_' .. m, 0)}, triangles = 2, layer = 'far'}
          end
          local manifest = {key = '0_0', items = items}
          shapes.pack(manifest, 'far', function(name) return 'cap_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(manifest.items) do out[#out + 1] = it.name .. '=' .. table.concat(it.mats, '+') .. ':' .. it.triangles end
          return table.concat(out, ' ')
        ''')
        self.assertEqual(result, 'e2rs_0_0_far_solid=e2rf_a:4 e2rs_0_0_far_solid2=e2rf_a+e2rf_b:4 e2rs_0_0_far_solid3=e2rf_b:2')
        third = cdae.read(Path(self.tmp.name) / 'cap_solid3.cdae')
        self.assertEqual([m['name'] for m in third['materials']], ['e2rf_b'])

    def test_cards_and_decor_are_shapes_of_their_own_and_a_horizon_is_quiet(self):
        # world.lua keeps a far tile's tree cards in a group that outlives its ground
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local function item(material, extra)
            local it = {kind = 'proc', pos = {0, 0, 0}, meshes = {quad(material, 0)}, triangles = 2, layer = 'far'}
            for k, v in pairs(extra or {}) do it[k] = v end
            return it
          end
          -- a far tile is met as its ground and roads: its cards and what the generator marked as
          -- only drawn (mesh.quiet: the boxes of its buildings, its fences) are quiet shapes
          local box = item('e2rf_wall_pnl_grey')
          box.meshes[1].quiet = true
          local far = {key = '0_0', items = {item('e2rf_ground'), item('e2rf_tree_cards', {cards = true}),
            item('e2rf_roof', {decor = true}), item('e2rf_ground', {decor = true}), box}}
          shapes.pack(far, 'far', function(name) return 'v_' .. name .. '.cdae' end, write)
          local horizon = {key = 'h', items = {item('e2rf_farmap_x')}}
          shapes.pack(horizon, 'horizon', function(name) return 'h_' .. name .. '.cdae' end, write)
          local out = {}
          for _, m in ipairs({far, horizon}) do
            for _, it in ipairs(m.items) do
              out[#out + 1] = it.name .. (it.solid and ':solid' or ':quiet') .. (it.cards and ':cards' or '') .. (it.decor and ':decor' or '') .. ':' .. it.triangles
            end
          end
          return table.concat(out, ' ')
        ''')
        self.assertEqual(result, 'e2rs_0_0_far_solid:solid:2 e2rs_0_0_far_quiet_cards:quiet:cards:2 '
                                 'e2rs_0_0_far_solid_decor:solid:decor:4 e2rs_0_0_far_quiet:quiet:2 '
                                 'e2rs_h_horizon_quiet:quiet:2')

    def test_a_near_tiles_lattice_land_is_shapes_of_its_own(self):
        # world.lua hides them while the engine's block holds the tile (turf.lua GROUND v2)
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CELLS = {}
          local function item(material, extra)
            local it = {kind = 'proc', pos = {0, 0, 0}, meshes = {quad(material, 0)}, triangles = 2, layer = 'road'}
            for k, v in pairs(extra or {}) do it[k] = v end
            return it
          end
          local road = {key = '0_0', items = {item('e2rf_road_asphalt'), item('e2rf_mark'),
            item('e2rf_ground', {land = true}), item('e2rf_grass', {land = true, decor = true}), item('e2rf_curb', {decor = true})}}
          shapes.pack(road, 'road', function(name) return 'l_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(road.items) do
            out[#out + 1] = it.name .. (it.land and ':land' or '') .. (it.decor and ':decor' or '')
          end
          return table.concat(out, ' ')
        ''')
        self.assertEqual(result, 'e2rs_0_0_road_solid e2rs_0_0_road_quiet e2rs_0_0_road_quiet_land:land '
                                 'e2rs_0_0_road_quiet_landdecor:land:decor e2rs_0_0_road_solid_decor:decor')

    def test_a_material_of_few_triangles_stays_meshes_in_bins(self):
        # a ProceduralMesh costs the game ~2.6 us a triangle and no RenderShadows, a new file 1.25 ms
        # a material and ~15 ms of RenderShadows (out/perf probe-procview, 29.11)
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CELLS, shapes.CUT, shapes.BIN = {}, {scene = 5}, 4
          local function item(material, x, n)
            local meshes = {}
            for k = 1, n or 1 do meshes[k] = quad(material, k) end
            return {kind = 'proc', name = 'x', pos = {x, 0, 0}, meshes = meshes, triangles = 2 * (n or 1), layer = 'scene'}
          end
          -- facade walls are only drawn (collision.quiet): a's six triangles go into a file, b, c
          -- and d's two each into bins of four triangles at most
          local manifest = {key = '0_0', items = {item('e2rf_wall_a', 0, 3), item('e2rf_wall_b', 0),
            item('e2rf_wall_c', 5), item('e2rf_wall_d', 0)}}
          local stats = shapes.pack(manifest, 'scene', function(name) return 'bin_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(manifest.items) do
            local quiet = ''
            for _, mesh in ipairs(it.meshes or {}) do quiet = quiet .. (mesh.quiet and 'q' or '-') end
            out[#out + 1] = it.kind .. ':' .. it.name .. ':' .. it.triangles .. ':' .. table.concat(it.mats, '+') .. ':' .. quiet
          end
          -- c stood 5 m along x: its corners are moved to the layer's origin
          local c = manifest.items[1].meshes[2].verts[2]
          return table.concat(out, ' '), stats.procs, stats.procTriangles, stats.shapes, c.x .. ',' .. c.y .. ',' .. c.z
        ''')
        kinds, procs, triangles, files, corner = result
        self.assertEqual(kinds, 'proc:e2rp_0_0_scene_quiet1:4:e2rf_wall_b+e2rf_wall_c:qq '
                                'proc:e2rp_0_0_scene_quiet2:2:e2rf_wall_d:q '
                                'shape:e2rs_0_0_scene_quiet:6:e2rf_wall_a:')
        self.assertEqual((procs, triangles, files), (2, 6, 1))
        self.assertEqual(corner, '6,0,1')

    def test_a_palette_member_in_a_bin_keeps_its_own_material(self):
        # createMesh takes no vertex colours: a near palette's member that goes to a ProceduralMesh bin
        # (its base under tileshapes.CUT) is drawn in its own material, without the base's colour
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CELLS, shapes.CUT, shapes.BIN = {}, {scene = 5}, 100
          shapes.NEAR_PALETTE = {e2rf_wall_red = {'e2rf_tv_wall', {1, .5, .5, 1}},
            e2rf_wall_big = {'e2rf_tv_big', {.2, .2, .2, 1}}}
          local function item(material, n)
            local meshes = {}
            for k = 1, n do meshes[k] = quad(material, k) end
            return {kind = 'proc', name = 'x', pos = {0, 0, 0}, meshes = meshes, triangles = 2 * n, layer = 'scene'}
          end
          local manifest = {key = '0_0', items = {item('e2rf_wall_red', 1), item('e2rf_wall_big', 3)}}
          shapes.pack(manifest, 'scene', function(name) return 'pal_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(manifest.items) do
            local colours = ''
            for _, mesh in ipairs(it.meshes or {}) do colours = colours .. (mesh.color and 'c' or '-') .. mesh.material .. ' ' end
            out[#out + 1] = it.kind .. ':' .. table.concat(it.mats, '+') .. ':' .. colours
          end
          return table.concat(out, ' | ')
        ''')
        self.assertEqual(result, 'proc:e2rf_wall_red:-e2rf_wall_red  | shape:e2rf_tv_big:')

    def test_a_far_tile_is_meshes_its_cards_apart_and_its_ground_met(self):
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.CUT = {far = 5000}
          local function item(material, extra)
            local it = {kind = 'proc', pos = {0, 0, 0}, meshes = {quad(material, 0)}, triangles = 2, layer = 'far'}
            for k, v in pairs(extra or {}) do it[k] = v end
            return it
          end
          local box = item('e2rf_wall_pnl_grey')
          box.meshes[1].quiet = true
          local far = {key = '0_0', items = {item('e2rf_ground'), item('e2rf_tree_cards', {cards = true}), box}}
          local stats = shapes.pack(far, 'far', function(name) return 'fm_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(far.items) do
            out[#out + 1] = it.kind .. ':' .. it.name .. (it.cards and ':cards' or '') .. ':' .. tostring(it.meshes[1].quiet or false)
          end
          return table.concat(out, ' '), stats.shapes
        ''')
        kinds, files = result
        # the ground is met (its meshes not quiet: collision.drawn), the cards and the boxes only drawn
        self.assertEqual(kinds, 'proc:e2rp_0_0_far_solid1:false proc:e2rp_0_0_far_quiet_cards1:cards:true '
                                'proc:e2rp_0_0_far_quiet1:true')
        self.assertEqual(files, 0)

    def test_a_far_tiles_walls_are_drawn_in_their_familys_material_and_colour(self):
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.PALETTE = {e2rf_wall_pnl_grey = {'e2rf_fv_pnl', {.5, .5, .5, 1}},
            e2rf_wall_pnl_pink = {'e2rf_fv_pnl', {1, .5, .5, 1}}}
          local function box(material)
            local mesh = quad(material, 0)
            mesh.quiet = true
            return {kind = 'proc', pos = {0, 0, 0}, meshes = {mesh}, triangles = 2, layer = 'far'}
          end
          local far = {key = '0_0', items = {box('e2rf_wall_pnl_grey'), box('e2rf_wall_pnl_pink'), box('e2rf_roof')}}
          shapes.pack(far, 'far', function(name) return 'fp_' .. name .. '.cdae' end, write)
          local near = {key = '0_0', items = {box('e2rf_wall_pnl_grey')}}
          near.items[1].layer = 'scene'
          shapes.CELLS = {}
          shapes.pack(near, 'scene', function(name) return 'np_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(far.items) do out[#out + 1] = it.name .. ':' .. table.concat(it.mats, ',') end
          return table.concat(out, ' '), table.concat(near.items[1].mats, ',')
        ''')
        far, near = result
        self.assertEqual(far, 'e2rs_0_0_far_quiet:e2rf_fv_pnl,e2rf_roof')
        # a near tile keeps its walls' own materials
        self.assertEqual(near, 'e2rf_wall_pnl_grey')
        shape = cdae.read(Path(self.tmp.name) / 'fp_quiet.cdae')
        self.assertEqual([m['name'] for m in shape['materials']], ['e2rf_fv_pnl', 'e2rf_roof'])
        count, size, data = shape['meshes'][0]['colors']
        colours = [tuple(data[k:k + 4]) for k in range(0, len(data), 4)]
        # grey's corners, pink's, then the roof's white
        self.assertEqual(colours, [(128, 128, 128, 255)] * 4 + [(255, 128, 128, 255)] * 4 + [(255, 255, 255, 255)] * 4)

    def test_a_near_tiles_colour_variants_are_one_material_in_their_colours(self):
        result = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          shapes.NEAR_PALETTE = {e2rf_roof_seam_red = {'e2rf_tv_roof_seam_black', {1, .5, .5, 1}},
            e2rf_roof_seam_black = {'e2rf_tv_roof_seam_black', {.2, .2, .2, 1}}}
          shapes.CELLS = {}
          local function box(material)
            local mesh = quad(material, 0)
            mesh.quiet = true
            return {kind = 'proc', pos = {0, 0, 0}, meshes = {mesh}, triangles = 2, layer = 'scene'}
          end
          local near = {key = '0_0', items = {box('e2rf_roof_seam_red'), box('e2rf_roof_seam_black'), box('e2rf_wall_pnl_grey')}}
          shapes.pack(near, 'scene', function(name) return 'nv_' .. name .. '.cdae' end, write)
          local out = {}
          for _, it in ipairs(near.items) do out[#out + 1] = it.name .. ':' .. table.concat(it.mats, ',') end
          return table.concat(out, ' ')
        ''')
        self.assertEqual(result, 'e2rs_0_0_scene_quiet:e2rf_tv_roof_seam_black,e2rf_wall_pnl_grey')
        shape = cdae.read(Path(self.tmp.name) / 'nv_quiet.cdae')
        count, size, data = shape['meshes'][0]['colors']
        colours = [tuple(data[k:k + 4]) for k in range(0, len(data), 4)]
        # red's corners, black's, then the wall's white
        self.assertEqual(colours, [(255, 128, 128, 255)] * 4 + [(51, 51, 51, 255)] * 4 + [(255, 255, 255, 255)] * 4)

    def test_a_far_layer_is_one_solid_shape(self):
        kinds = self.build(self.QUAD + '''
          local writer, shapes, write = ...
          local manifest = {key = '0_0', items = {
            {kind = 'proc', pos = {0, 0, 0}, meshes = {quad('e2rf_mark', 0), quad('e2rf_ground', 0)}, triangles = 4, layer = 'far'}}}
          shapes.pack(manifest, 'far', function(class) return 'far_' .. class .. '.cdae' end, write)
          return manifest.items[1].kind .. ' ' .. tostring(manifest.items[1].solid) .. ' ' .. #manifest.items
        ''')
        self.assertEqual(kinds, 'shape true 1')


if __name__ == '__main__':
    unittest.main()
