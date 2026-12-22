"""A town's lawn on the engine's ground block (generator.lua VEG.townGround, 18.12): mown among
blocks of flats, trodden earth from an entrance to its path, across a path's turn and on a
playground, long grass at a fence's foot; the meadow outside a town as it was.

Run with: python -m unittest discover -s earthng -p test_town_ground.py
"""
from collections import Counter
from pathlib import Path
import math
import struct
import tempfile
import unittest

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua'
GEO = [0, 0, 30.5, 50.5, 1 / 71000, 0, 0, 1 / 111000]
SEA = 20
TEMPERATE = 26
GRASS, LUSH, DRY, MOWN, WORN = 0, 16, 32, 524288, 1048576


def climate(folder, cls):
    """A 10 degree block (40-50 N... 50-60 N, from 30 E), every cell of class cls."""
    w = h = 600
    for row in (13, 14):
        (folder / f'{(30 + 180) // 10}_{row}.bin').write_bytes(b'EKG1' + struct.pack('<HH', w, h) + bytes([cls]) * (w * h))


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def flats(x0, y0, w=50, h=14):
    return {'id': f'flats_{x0}_{y0}', 'tags': {'building': 'apartments', 'building:levels': '9'}, 'rings': [rect(x0, y0, x0 + w, y0 + h)]}


def footway(points, ident):
    return {'id': ident, 'kind': 'path', 'tags': {'highway': 'footway'}, 'points': [list(p) for p in points]}


# a microdistrict: 9-storey blocks every 80 m along x and 100 m along y (0.09 of the ground built)
BLOCKS = [flats(10 + 80 * i, 20 + 100 * j) for i in range(-3, 9) for j in range(-3, 8)
          if not (90 <= 10 + 80 * i <= 140 and j == 1)]
TOWN = {'id': 'town', 'kind': 'residential', 'tags': {'landuse': 'residential'}, 'rings': [rect(-250, -250, 750, 750)]}


class TownGroundTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        climate(self.root, TEMPERATE)
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        self.gen = lua.execute((LUA / 'ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        module = lua.eval('require')('ge/extensions/e2r/biome')
        module.ROOT = self.root.as_posix() + '/'
        module.present = True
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

    def grid(self, buildings=(), lines=(), points=(), areas=(TOWN,), i=0, **options):
        """{(x, y): flag} of the engine's block for tile (i, 0) on level ground."""
        n, step = 61, 25
        cells = [dict(roads=[], junctions=[], buildings=list(buildings), areas=list(areas), lines=list(lines),
                      points=list(points),
                      terrain=dict(rect=[-250, -250, 1250, 1250], nx=n, ny=n, heights=[SEA + 120] * (n * n)))]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=50.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, relief=False, **options)
        g = self.gen.build(self.table(cells), i, 0, self.table(opts))[0].ground
        self.assertIsNotNone(g)
        count = int(g.n)
        layers = list(self.unpack(g, 'layers', 1).values())
        codes = list(g.codes.values())
        return {(g.x0 + (k % count) * g.step, g.y0 + (k // count) * g.step): int(codes[layers[k]])
                for k in range(count * count) if layers[k] != g.hole}

    @staticmethod
    def share(squares, flag, where=lambda x, y: True):
        picked = [f for (x, y), f in squares.items() if where(x, y)]
        return sum(f == flag for f in picked) / max(1, len(picked)), len(picked)

    def test_a_towns_lawn_is_mown_and_the_meadow_outside_it_is_not(self):
        town = self.grid(BLOCKS)
        mown, _ = self.share(town, MOWN)
        self.assertGreater(mown, .45)
        # with some long grass left: not every yard is mown (a few hundredths: Pryluzhna's yards and
        # the strips along its streets are cut in May, 19.12)
        self.assertGreater(self.share(town, GRASS)[0] + self.share(town, LUSH)[0], .015)
        # and trodden patches, a few hundredths of it
        worn, _ = self.share(town, WORN)
        self.assertTrue(.01 < worn < .12, worn)
        # the same land with no buildings round it, or with the rule off: the meadow as before
        for squares in (self.grid(), self.grid(BLOCKS, townGround=False)):
            self.assertLess(self.share(squares, MOWN)[0], .05)
            self.assertLess(self.share(squares, WORN)[0], .01)

    def test_an_entrance_has_a_trodden_line_to_its_path(self):
        # a block of flats with its door 26 m from the footway in front of it
        block = flats(91, 120, 50, 14)
        walk = footway([(0, 160), (500, 160)], 'walk')
        door = {'id': 'door', 'kind': 'entrance', 'tags': {'entrance': 'staircase'}, 'pos': [116, 134]}

        def line(x, y):
            return x == 116 and 140 <= y <= 154
        with_door = self.grid(BLOCKS + [block], lines=[walk], points=[door])
        without = self.grid(BLOCKS + [block], lines=[walk])
        worn, count = self.share(with_door, WORN, line)
        self.assertGreater(count, 5)
        self.assertGreater(worn, .9)
        self.assertLess(self.share(without, WORN, line)[0], .3)
        # a door on its path has no line of its own: only the trodden ground round it
        near = {'id': 'near', 'kind': 'entrance', 'tags': {'entrance': 'staircase'}, 'pos': [116, 158.5]}
        self.assertLess(self.share(self.grid(BLOCKS + [block], lines=[walk], points=[near]), WORN, line)[0], .3)

    def test_a_paths_turn_is_cut_across_and_a_crossing_is_not(self):
        bend = footway([(300, 300), (400, 300), (400, 400)], 'bend')

        def chord(x, y):
            # the cut from 9 m back along each leg: x - y = 91, between the legs
            return 391 <= x <= 400 and 300 <= y <= 309 and abs((x - y) - 91) / math.sqrt(2) < .75
        cut, count = self.share(self.grid(BLOCKS, lines=[bend]), WORN, chord)
        self.assertGreater(count, 3)
        self.assertGreater(cut, .5)
        # the same corner as two crossing paths (four legs): no cut
        cross = [footway([(300, 300), (400, 300), (480, 300)], 'ew'), footway([(400, 220), (400, 300), (400, 400)], 'ns')]
        self.assertLess(self.share(self.grid(BLOCKS, lines=cross), WORN, chord)[0], .3)

    def test_a_playground_is_trodden_earth_and_a_fences_foot_long_grass(self):
        play = {'id': 'play', 'kind': 'playground', 'tags': {'leisure': 'playground'}, 'rings': [rect(200, 40, 230, 70)]}
        squares = self.grid(BLOCKS, areas=(TOWN, play))
        inside, count = self.share(squares, WORN, lambda x, y: 202 <= x <= 228 and 42 <= y <= 68)
        self.assertGreater(count, 100)
        self.assertGreater(inside, .95)
        fence = {'id': 'fence', 'kind': 'fence', 'tags': {'barrier': 'fence'}, 'points': [[260, 250], [460, 250]]}

        def foot(x, y):
            return 262 <= x <= 458 and y == 250
        long, count = self.share(self.grid(BLOCKS, lines=[fence]), LUSH, foot)
        self.assertGreater(count, 50)
        self.assertGreater(long, .9)
        self.assertLess(self.share(self.grid(BLOCKS), LUSH, foot)[0], .3)

    def test_the_ground_under_a_mapped_trees_crown_is_partly_bare(self):
        tree = {'id': 'lime', 'kind': 'tree', 'tags': {'natural': 'tree', 'diameter_crown': '12'}, 'pos': [300, 400]}

        def under(x, y):
            return (x - 300) ** 2 + (y - 400) ** 2 <= 3.2 ** 2
        bare, count = self.share(self.grid(BLOCKS, points=[tree]), WORN, under)
        self.assertGreater(count, 5)
        self.assertGreater(bare, .25)
        self.assertLess(self.share(self.grid(BLOCKS), WORN, under)[0], .2)
        # far past the crown nothing changes
        def past(x, y):
            return 12 ** 2 <= (x - 300) ** 2 + (y - 400) ** 2 <= 20 ** 2
        self.assertEqual({k: v for k, v in self.grid(BLOCKS, points=[tree]).items() if past(*k)},
                         {k: v for k, v in self.grid(BLOCKS).items() if past(*k)})

    def test_an_untagged_fence_among_flats_is_mesh_and_a_tagged_one_keeps_its_kind(self):
        region = self.table({'fences': ['fence_prof_brown', 'fence_boards', 'fence_brick']})
        kinds = {self.gen.fenceKind(self.table({'barrier': 'fence'}), h, region, .1)[0] for h in range(0, 60, 5)}
        self.assertEqual(kinds, {'fence_mesh'})
        # among private houses: the region's mix, as before
        kinds = {self.gen.fenceKind(self.table({'barrier': 'fence'}), h, region, .03)[0] for h in range(0, 60, 5)}
        self.assertEqual(kinds, {'fence_prof_brown', 'fence_boards', 'fence_brick'})
        # a wall stays a wall
        self.assertEqual(self.gen.fenceKind(self.table({'barrier': 'wall'}), 7, region, .1)[0], 'fence_wall')

    def test_an_untagged_building_takes_the_floors_of_its_kind_and_size(self):
        h = lambda tags, area: self.gen.buildingHeight(self.table({'height': 9}), self.table(tags), area, 1)
        # a block of flats of 800 m2 was three floors of the pack: five by Ukraine's table
        self.assertAlmostEqual(h({'building': 'apartments'}, 800), 5 * 3.1)
        self.assertAlmostEqual(h({'building': 'apartments'}, 2000), 9 * 3.1)
        self.assertAlmostEqual(h({'building': 'school'}, 1000), 2 * 3.1)
        # tagged levels win
        self.assertEqual(h({'building': 'apartments', 'building:levels': '16'}, 800), 9)
        # among the tile's own flats: their median from 400 m2
        tile = self.table([flats(0, 0, 50, 14), flats(0, 40, 50, 14), flats(0, 80, 50, 14)])
        self.assertEqual(self.gen.flatsMedian(tile), 9)
        self.assertIsNone(self.gen.flatsMedian(self.table([flats(0, 0, 50, 14)])))

    def test_a_car_parks_paving_stays_when_the_block_holds_the_tile(self):
        # (21.12) the whole ground triangles of a paved area were in the land's objects, hidden once
        # the block held the tile: a car park was the block's bare earth in the game
        lot = {'id': 'lot', 'kind': 'paved', 'tags': {'amenity': 'parking'}, 'rings': [rect(200, 200, 330, 300)]}
        n, step = 61, 25
        cells = [dict(roads=[], junctions=[], buildings=BLOCKS, areas=[TOWN, lot], lines=[], points=[],
                      terrain=dict(rect=[-250, -250, 1250, 1250], nx=n, ny=n, heights=[SEA + 120] * (n * n)))]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=50.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, relief=False)
        road = self.gen.build(self.table(cells), 0, 0, self.table(opts))[0]
        kept = hidden = 0
        for item in road['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material != 'e2rf_paved':
                    continue
                verts, faces = mesh.verts, mesh.faces
                for f in range(1, len(faces) + 1, 3):
                    pts = [verts[faces[f + d].v + 1] for d in range(3)]
                    cx = sum(p.x for p in pts) / 3 + item.pos[1]
                    cy = sum(p.y for p in pts) / 3 + item.pos[2]
                    if 205 < cx < 325 and 205 < cy < 295:
                        if item.land:
                            hidden += 1
                        else:
                            kept += 1
        self.assertEqual(hidden, 0)
        self.assertGreater(kept, 20)
        # and the block lies under the paving, bare: not a lawn over it
        squares = self.grid(BLOCKS, areas=[TOWN, lot])
        inside = [f for (x, y), f in squares.items() if 210 < x < 320 and 210 < y < 290]
        self.assertGreater(len(inside), 500)
        self.assertLess(sum(f in (GRASS, LUSH, MOWN) for f in inside) / len(inside), .02)

    def test_a_glacier_stays_ice_when_the_block_holds_the_tile(self):
        # (21.12, the Glockner on the proving ground) the block has no layer of snow or ice: a glacier
        # turned into brown earth as soon as the block took its tile
        ice = {'id': 'ice', 'kind': 'glacier', 'tags': {'natural': 'glacier'}, 'rings': [rect(100, 100, 400, 400)]}
        n, step = 61, 25
        cells = [dict(roads=[], junctions=[], buildings=[], areas=[ice], lines=[], points=[],
                      terrain=dict(rect=[-250, -250, 1250, 1250], nx=n, ny=n, heights=[SEA + 120] * (n * n)))]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=50.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, relief=False)
        road = self.gen.build(self.table(cells), 0, 0, self.table(opts))[0]
        kept = hidden = 0
        for item in road['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material == 'e2rf_glacier':
                    if item.land:
                        hidden += len(mesh.faces) // 3
                    else:
                        kept += len(mesh.faces) // 3
        self.assertEqual(hidden, 0)
        self.assertGreater(kept, 150)
        # and the block goes down under it (its coarser squares far off came through the ice), but not
        # where a square of it reaches out from under the edge: no trench round the glacier
        g = road.ground
        count, heights = int(g.n), list(self.unpack(g, 'heights', 2).values())
        layers, codes = list(self.unpack(g, 'layers', 1).values()), list(g.codes.values())
        low, flags = {}, set()
        for k, h in enumerate(heights):
            x, y = g.x0 + (k % count) * g.step, g.y0 + (k // count) * g.step
            low[x, y] = SEA + 120 - (g.base + h * g.range / 65535)
            if 104 < x < 396 and 104 < y < 396:
                flags.add(int(codes[layers[k]]))
        self.assertEqual(flags, {4096})                          # nothing grows there
        self.assertGreater(min(v for (x, y), v in low.items() if 130 < x < 370 and 130 < y < 370), 1.5)
        self.assertLess(max(v for (x, y), v in low.items() if not (100 < x < 400 and 100 < y < 400)), .1)

    def test_the_wheels_stand_on_the_ice_not_on_the_net_under_the_block(self):
        ice = {'id': 'ice', 'kind': 'glacier', 'tags': {'natural': 'glacier'}, 'rings': [rect(100, 100, 400, 400)]}
        n, step = 61, 25
        cells = [dict(roads=[], junctions=[], buildings=[], areas=[ice], lines=[], points=[],
                      terrain=dict(rect=[-250, -250, 1250, 1250], nx=n, ny=n, heights=[SEA + 120] * (n * n)))]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=50.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, groundPhysics=True, terrainDetail=True, relief=False)
        road = self.gen.build(self.table(cells), 0, 0, self.table(opts))[0]
        under, beside = [], []
        for item in road['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material not in ('e2rf_col_ground', 'e2rf_col_snow'):
                    continue
                verts, faces = mesh.verts, mesh.faces
                for f in range(1, len(faces) + 1, 3):
                    pts = [verts[faces[f + d].v + 1] for d in range(3)]
                    cx = sum(p.x for p in pts) / 3 + item.pos[1]
                    cy = sum(p.y for p in pts) / 3 + item.pos[2]
                    z = [p.z + item.pos[3] for p in pts]
                    if 130 < cx < 370 and 130 < cy < 370:
                        under += z
                    elif cx < 70 or cy < 70 or cx > 430 or cy > 430:
                        beside += z
        self.assertGreater(len(under), 300)
        self.assertLess(max(under) - min(under), .01)           # the ice's own plane
        self.assertLess(max(beside), min(under) - .2)           # the net, under the block

    def test_two_tiles_agree_on_their_edge(self):
        # a door's line across the tiles' edge at x = 500
        block = flats(470, 220, 20, 14)
        walk = footway([(520, 0), (520, 500)], 'walk')
        door = {'id': 'door', 'kind': 'entrance', 'tags': {'entrance': 'staircase'}, 'pos': [490, 228]}
        a = self.grid(BLOCKS + [block], lines=[walk], points=[door], i=0)
        b = self.grid(BLOCKS + [block], lines=[walk], points=[door], i=1)
        edge = [(x, y) for (x, y) in a if x == 500 and (x, y) in b]
        self.assertGreater(len(edge), 200)
        self.assertEqual([a[k] for k in edge], [b[k] for k in edge])
        self.assertEqual(a[(500, 228)], WORN)


if __name__ == '__main__':
    unittest.main()
