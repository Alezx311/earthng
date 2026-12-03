"""Street furniture where it stands, low-voltage lines, building parts and domes."""
import unittest
import math
from pathlib import Path

from lupa.luajit21 import LuaRuntime
from shapely.geometry import box
import fast_sources as sources
import fast_style as style
import looks

ROOT = Path(__file__).resolve().parents[1]
STREET = {'id': 'street', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
          'points': [[0, 90, 0], [400, 90, 0]]}
POLE = 'electric_pole_wood_old_01.dae'


class PackTests(unittest.TestCase):
    def test_furniture_needs_no_experiment(self):
        saved, style.POIS = style.POIS, False
        try:
            self.assertEqual(style.point_kind({'amenity': 'bench'}), 'bench')
            self.assertEqual(style.point_kind({'amenity': 'waste_basket'}), 'waste_basket')
            self.assertEqual(style.point_kind({'barrier': 'lift_gate'}), 'lift_gate')
            self.assertEqual(style.point_kind({'barrier': 'gate'}), 'gate')
            self.assertIn('barrier', style.point_keys())
        finally:
            style.POIS = saved

    def test_only_a_streets_wires_reach_the_map(self):
        self.assertEqual(style.line_kind({'power': 'minor_line'}), 'power')
        for tags in ({'power': 'line', 'voltage': '110000'}, {'power': 'line', 'voltage': '330000'}, {'power': 'line'},
                     {'power': 'cable'}):
            with self.subTest(tags=tags):
                self.assertIsNone(style.line_kind(tags))
        for tags in ({'power': 'tower'}, {'power': 'substation'}, {'power': 'pole'}):
            with self.subTest(tags=tags):
                self.assertIsNone(style.point_kind(tags))

    def test_filters_follow_their_groups(self):
        self.assertFalse(looks.keep_scenery('bench', {'pois': False}))
        self.assertFalse(looks.keep_scenery('power', {'barriers': False}))
        self.assertTrue(looks.keep_scenery('power', {'cover': False}))
        # points of interest follow 'pois', the outlines of L3 sites 'buildings' (compile.rs too)
        self.assertFalse(looks.keep_scenery('pin', {'pois': False}))
        self.assertTrue(looks.keep_scenery('pin', {'cover': False}))
        self.assertFalse(looks.keep_scenery('pin_site', {'buildings': False}))
        self.assertTrue(looks.keep_scenery('pin_site', {'cover': False}))


class PartTests(unittest.TestCase):
    def test_a_part_takes_its_buildings_tags_and_the_parts_replace_the_box(self):
        outline = {'building': 'church', 'building:colour': 'white', 'amenity': 'place_of_worship'}
        part = {'e2r_part': '1', 'building:part': 'yes'}
        found = {7: ('building', outline, box(0, 0, 10, 10)), 8: ('building', part, box(1, 1, 9, 9))}
        sources.link_parts(found)
        self.assertEqual(part['e2r_of'], '7')
        self.assertEqual((part['building'], part['building:colour'], part['amenity']), ('church', 'white', 'place_of_worship'))
        self.assertEqual(outline['e2r_outline'], '1')

    def test_a_small_part_leaves_the_building_standing(self):
        outline = {'building': 'yes'}
        part = {'e2r_part': '1', 'building:part': 'yes', 'building:material': 'brick'}
        sources.link_parts({7: ('building', outline, box(0, 0, 10, 10)), 8: ('building', part, box(1, 1, 3, 3))})
        self.assertNotIn('e2r_outline', outline)
        self.assertEqual(part['building:material'], 'brick')

    def test_a_dome_in_the_air_leaves_the_building_under_it(self):
        outline = {'building': 'yes', 'historic': 'tomb'}
        dome = {'e2r_part': '1', 'building:part': 'roof', 'min_height': '17', 'roof:shape': 'dome'}
        sources.link_parts({7: ('building', outline, box(0, 0, 10, 10)), 8: ('building', dome, box(1, 1, 9, 9))})
        self.assertNotIn('e2r_outline', outline)
        self.assertEqual(outline['height'], '17.0')
        self.assertEqual(dome['historic'], 'tomb')

    def test_parts_inside_a_tall_slab_replace_it(self):
        # the London Eye: a 136 m slab, its rim, spokes and capsules parts in the air inside it
        outline = {'building': 'yes', 'height': '136.5', 'min_height': '1.5', 'building:cladding': 'metal'}
        rim = {'e2r_part': '1', 'building:part': 'yes', 'min_height': '40', 'height': '44'}
        sources.link_parts({7: ('building', outline, box(0, 0, 10, 10)), 8: ('building', rim, box(1, 1, 9, 9))})
        self.assertEqual(outline['e2r_outline'], '1')
        self.assertEqual(rim['building:cladding'], 'metal')

    def test_a_dome_on_a_building_with_a_height_stands_on_it(self):
        outline = {'building': 'yes', 'height': '20'}
        dome = {'e2r_part': '1', 'building:part': 'roof', 'min_height': '20', 'roof:shape': 'dome'}
        sources.link_parts({7: ('building', outline, box(0, 0, 10, 10)), 8: ('building', dome, box(1, 1, 9, 9))})
        self.assertNotIn('e2r_outline', outline)

    def test_a_shop_inside_lends_its_part_no_sign(self):
        outline = {'building': 'retail', 'amenity': 'bank'}
        part = {'e2r_part': '1', 'building:part': 'yes'}
        sources.link_parts({7: ('building', outline, box(0, 0, 10, 10)), 8: ('building', part, box(1, 1, 9, 9))})
        self.assertNotIn('amenity', part)

    def test_a_part_alone_is_a_building(self):
        part = {'e2r_part': '1', 'building:part': 'yes'}
        sources.link_parts({8: ('building', part, box(1, 1, 9, 9))})
        self.assertEqual(part['building'], 'yes')
        self.assertNotIn('e2r_of', part)

    def test_the_smallest_building_round_a_part_holds_it(self):
        big, small = {'building': 'yes'}, {'building': 'yes'}
        part = {'e2r_part': '1', 'building:part': 'yes'}
        sources.link_parts({1: ('building', big, box(0, 0, 100, 100)), 2: ('building', small, box(1, 1, 9, 9)),
                            3: ('building', part, box(2, 2, 8, 8))})
        self.assertEqual(part['e2r_of'], '2')


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.g = self.lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k: self.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return self.lua.table_from([self.table(v) for v in value])
        return value

    def build(self, **cell):
        cell.setdefault('roads', [STREET])
        return self.g.build(self.table([cell]), 0, 0, self.table({'terrainStep': 100, 'maxTrees': 0, 'relief': False}))[1]

    def corners(self, scene, material):
        out = []
        for item in scene['items'].values():
            for mesh in (item.meshes or self.lua.table()).values():
                if mesh.material == material:
                    for k in range(1, len(mesh.faces) + 1):
                        p = mesh.verts[mesh.faces[k].v + 1]
                        out.append((p.x + item.pos[1], p.y + item.pos[2], p.z + item.pos[3]))
        return out

    def items(self, scene, name):
        return [item for item in scene['items'].values() if name in str(item.shape or '')]

    @staticmethod
    def line(points, kind='power', tags=None):
        return {'id': 'l', 'kind': kind, 'points': [[x, y, 0] for x, y in points], 'tags': tags or {'power': 'minor_line'}}

    def test_furniture_stands_where_it_is_mapped(self):
        for kind, shape in (('bench', 'bench_wood'), ('waste_basket', 'bin_round')):
            with self.subTest(kind=kind):
                scene = self.build(points=[{'id': 'p', 'kind': kind, 'pos': [200, 200, 0], 'tags': {}}])
                near = [i for i in self.items(scene, shape) if abs(i.pos[1] - 200) < 1 and abs(i.pos[2] - 200) < 1]
                self.assertEqual(len(near), 1)

    def test_a_pole_on_each_node_with_its_arm_across_the_line(self):
        scene = self.build(lines=[self.line([[100, 200], [150, 200], [200, 200]])])
        poles = self.items(scene, POLE)
        self.assertEqual(sorted(round(p.pos[1]) for p in poles), [100, 150, 200])
        # the line runs along +x: the pole's y turns to +x, a quarter turn clockwise
        for pole in poles:
            self.assertAlmostEqual(abs(pole.rot[3]), .7071, places=3)
            self.assertEqual(pole.collision, 'Collision Mesh')

    def test_a_long_span_gets_poles_of_its_own(self):
        scene = self.build(lines=[self.line([[100, 200], [280, 200]])])
        xs = sorted(round(p.pos[1]) for p in self.items(scene, POLE))
        self.assertEqual(xs, [100, 145, 190, 235, 280])

    def test_no_pole_on_the_carriageway(self):
        scene = self.build(lines=[self.line([[200, 40], [200, 90], [200, 140]])])
        ys = sorted(round(p.pos[2]) for p in self.items(scene, POLE))
        self.assertEqual(ys, [40, 140])

    def test_wires_hang_between_the_poles_lowest_mid_span(self):
        scene = self.build(lines=[self.line([[100, 200], [160, 200]])])
        wire = self.corners(scene, 'e2rf_wire')
        self.assertTrue(wire)
        ends = [p[2] for p in wire if abs(p[0] - 100) < .01]
        mid = [p[2] for p in wire if abs(p[0] - 130) < .01]
        self.assertGreater(max(ends) - .01, max(mid))
        self.assertAlmostEqual(max(ends) - max(mid), .012 * 60, places=2)
        self.assertEqual({round(p[1], 1) for p in wire}, {199.3, 199.4, 200.6, 200.7})

    def test_a_wire_crossing_tiles_stays_whole(self):
        here = self.corners(self.build(lines=[self.line([[470, 200], [530, 200]])]), 'e2rf_wire')
        self.assertAlmostEqual(max(p[0] for p in here), 500, places=3)
        scene = self.g.build(self.table([{'lines': [self.line([[470, 200], [530, 200]])], 'roads': [STREET]}]), 1, 0,
                             self.table({'terrainStep': 100, 'maxTrees': 0}))[1]
        self.assertAlmostEqual(min(p[0] for p in self.corners(scene, 'e2rf_wire')), 500, places=3)

    def test_other_lines_draw_no_wires(self):
        scene = self.build(lines=[self.line([[100, 200], [160, 200]], 'path', {'highway': 'footway'})])
        self.assertEqual(self.corners(scene, 'e2rf_wire'), [])

    @staticmethod
    def building(ident='b', ring=None, height=12, **tags):
        return {'id': ident, 'height': height, 'tags': {'building': 'yes', **tags},
                'rings': [ring or [[100, 200], [120, 200], [120, 220], [100, 220]]]}

    def tops(self, scene):
        return [p[2] for p in self.corners(scene, 'e2rf_roof')]

    def test_an_outline_its_parts_replace_draws_nothing(self):
        plain = self.build(buildings=[self.building(height=12)])
        hidden = self.build(buildings=[self.building(height=12, e2r_outline='1')])
        self.assertTrue(self.corners(plain, 'e2rf_roof'))
        self.assertEqual(self.corners(hidden, 'e2rf_roof'), [])

    def test_a_lifted_part_starts_above_the_ground(self):
        part = self.building(height=30, e2r_part='1')
        part['minHeight'] = 20
        walls = [p for item in self.build(buildings=[part])['items'].values()
                 for mesh in (item.meshes or self.lua.table()).values() if mesh.material.startswith('e2rf_wall')
                 for p in [mesh.verts[mesh.faces[k].v + 1].z + item.pos[3] for k in range(1, len(mesh.faces) + 1)]]
        self.assertGreaterEqual(min(walls), 19.5)

    def test_parts_of_one_building_share_its_walls(self):
        kinds = set()
        for n in range(6):
            part = self.building(f'p{n}', height=20, e2r_part='1', e2r_of='77')
            scene = self.build(buildings=[part])
            kinds.add(tuple(sorted(m.material for i in scene['items'].values()
                                   for m in (i.meshes or self.lua.table()).values() if m.material.startswith('e2rf_wall'))))
        self.assertEqual(len(kinds), 1)

    def test_a_church_is_plaster_not_a_panel_block(self):
        scene = self.build(buildings=[self.building(height=24, building='church')])
        walls = {m.material for i in scene['items'].values() for m in (i.meshes or self.lua.table()).values() if m.material.startswith('e2rf_wall')}
        self.assertEqual(walls, {'e2rf_wall_pls_cream'})

    def test_a_monument_is_bare_masonry(self):
        for tags in ({'building': 'amphitheatre'}, {'building': 'ruins'}, {'historic': 'archaeological_site'}, {'building': 'triumphal_arch'}, {'building': 'yes', 'historic': 'tomb'}):
            scene = self.build(buildings=[self.building(height=40, **tags)])
            walls = {m.material for i in scene['items'].values() for m in (i.meshes or self.lua.table()).values() if m.material.startswith('e2rf_')}
            self.assertIn('e2rf_hw_ashlar', walls, tags)
            self.assertFalse([w for w in walls if 'wall_' in w or 'win' in w], tags)

    def test_a_cathedral_tower_is_stone(self):
        scene = self.build(buildings=[self.building(height=60, building='cathedral')])
        self.assertTrue(self.corners(scene, 'e2rf_hw_ashlar'))
        self.assertFalse(self.corners(scene, 'e2rf_wall_pls_cream'))

    def test_a_steel_tower_is_metal(self):
        scene = self.build(buildings=[self.building(height=80, building='tower', **{'building:material': 'steel'})])
        self.assertTrue(self.corners(scene, 'e2rf_clad_metal'))
        scene = self.build(buildings=[self.building(height=80, e2r_part='1', man_made='tower', **{'tower:type': 'bridge'})])
        self.assertTrue(self.corners(scene, 'e2rf_clad_metal'))

    def test_a_slim_block_in_the_air_is_a_mast(self):
        scene = self.build(buildings=[self.building(height=150, min_height='20')])
        self.assertTrue(self.corners(scene, 'e2rf_clad_metal'))
        for building in (self.building(height=130, min_height='120'), self.building(height=150, min_height='20', e2r_part='1'),
                         self.building(height=150)):
            self.assertFalse(self.corners(self.build(buildings=[building]), 'e2rf_clad_metal'), building['tags'])

    def test_metal_cladding_is_metal_unless_a_material_says_otherwise(self):
        spoke = self.building(height=44, min_height='40', e2r_part='1', window='no', **{'building:cladding': 'metal'})
        self.assertTrue(self.corners(self.build(buildings=[spoke]), 'e2rf_clad_metal'))
        capsule = self.building(height=44, min_height='40', e2r_part='1', **{'building:cladding': 'metal', 'building:material': 'glass'})
        self.assertFalse(self.corners(self.build(buildings=[capsule]), 'e2rf_clad_metal'))

    def test_a_dome_rises_from_the_walls(self):
        scene = self.build(buildings=[self.building(height=12, **{'roof:shape': 'dome'})])
        roofs = [p for mesh in ('e2rf_roof_metal', 'e2rf_roof_tile', 'e2rf_roof_sheet', 'e2rf_roof_mtile_red', 'e2rf_roof_mtile_brown', 'e2rf_roof_mtile_green')
                 for p in self.corners(scene, mesh)]
        self.assertTrue(roofs)
        radius = max(p[0] for p in roofs) - 110
        self.assertLess(radius, 15)
        self.assertAlmostEqual(max(p[2] for p in roofs) - min(p[2] for p in roofs), radius, delta=1)

    def test_an_onion_bulges_and_tapers(self):
        scene = self.build(buildings=[self.building(height=12, **{'roof:shape': 'onion', 'roof:colour': 'gold'})])
        gold = self.corners(scene, 'e2rf_roof_gold')
        self.assertTrue(gold)
        low = min(p[2] for p in gold)
        foot = max(p[0] for p in gold if abs(p[2] - low) < .01)
        self.assertGreater(max(p[0] for p in gold), foot + .5)     # wider above its foot
        self.assertLess(max(p[0] for p in gold if p[2] == max(q[2] for q in gold)), 110.01)

    ROOFS = ('e2rf_roof_metal', 'e2rf_roof_tile', 'e2rf_roof_sheet', 'e2rf_roof_mtile_red', 'e2rf_roof_mtile_brown',
             'e2rf_roof_mtile_green', 'e2rf_roof_slate', 'e2rf_roof_shingle')

    def roof_corners(self, scene):
        names = {m.material for i in scene['items'].values() for m in (i.meshes or self.lua.table()).values()}
        return [p for mesh in names if mesh.startswith('e2rf_roof_') for p in self.corners(scene, mesh)]

    def test_a_cone_comes_to_a_point(self):
        ring = [[110 + 6 * math.cos(a / 8 * math.pi), 210 + 6 * math.sin(a / 8 * math.pi)] for a in range(16)]
        scene = self.build(buildings=[self.building(ring=ring, height=12, **{'roof:shape': 'cone'})])
        roof = self.roof_corners(scene)
        self.assertTrue(roof)
        apex = max(p[2] for p in roof)
        self.assertAlmostEqual(apex - min(p[2] for p in roof), 6 * 1.6, delta=.5)
        tip = [p for p in roof if p[2] > apex - .01]
        self.assertTrue(all(math.dist(p[:2], (110, 210)) < .2 for p in tip))
        # straight sides: the radius falls with the height in proportion
        foot = min(p[2] for p in roof)
        for p in roof:
            r = math.dist(p[:2], (110, 210))
            self.assertAlmostEqual(r, 5.85 * (1 - (p[2] - foot) / (apex - foot)), delta=.3)

    def test_a_gambrel_breaks_its_long_slopes_and_a_mansard_every_side(self):
        # 20 m along x, 10 m across: walls to 12 m
        ring = [[100, 200], [120, 200], [120, 210], [100, 210]]
        for shape, levels in (('gambrel', 3), ('mansard', 3)):
            scene = self.build(buildings=[self.building(ring=ring, height=12, **{'roof:shape': shape, 'roof:height': '4'})])
            roof = self.roof_corners(scene)
            self.assertTrue(roof, shape)
            tops = sorted({round(p[2], 2) for p in roof if p[2] > 12.2})
            ridge = max(tops)
            self.assertAlmostEqual(ridge, 16, delta=.15, msg=shape)
            # the break: a level between the walls' top and the ridge where the slope turns
            breaks = [z for z in tops if 12.5 < z < ridge - .2]
            self.assertTrue(breaks, (shape, tops))
            if shape == 'gambrel':
                # its ridge runs end to end (past the walls by the eaves); the gables are walls
                along = [p[0] for p in roof if p[2] > ridge - .01]
                self.assertLess(min(along), 100.01)
                self.assertGreater(max(along), 119.99)
            else:
                # hipped: the ridge stops short of both ends
                along = [p[0] for p in roof if p[2] > ridge - .01]
                self.assertGreater(min(along), 103)
                self.assertLess(max(along), 117)
                # and its steep sides reach the break on the short ends too
                ends = [p for p in roof if abs(p[2] - breaks[0]) < .01]
                self.assertTrue(min(p[0] for p in ends) > 100.5 and max(p[0] for p in ends) < 119.5)

    def test_a_low_part_without_a_roof_of_its_own_stays_flat(self):
        scene = self.build(buildings=[self.building(height=6, e2r_part='1')])
        self.assertTrue(self.corners(scene, 'e2rf_roof'))

    def test_a_skillion_falls_along_its_direction(self):
        tags = {'roof:shape': 'skillion', 'roof:height': '5', 'roof:direction': '90'}
        for direction in ('90', 'E'):
            tags['roof:direction'] = direction
            scene = self.build(buildings=[self.building(height=10, **tags)])
            roof = self.corners(scene, 'e2rf_roof')
            west = max(p[2] for p in roof if p[0] < 101)
            east = max(p[2] for p in roof if p[0] > 119)
            self.assertAlmostEqual(west - east, 5, delta=.01)     # high on the west, facing east

    def test_a_skillion_part_rises_to_its_height_on_walls_under_the_plane(self):
        part = self.building(height=10, e2r_part='1', **{'roof:shape': 'skillion', 'roof:height': '8', 'roof:direction': '0'})
        part['tags']['height'] = '10'
        scene = self.build(buildings=[part])
        roof = self.corners(scene, 'e2rf_roof')
        self.assertAlmostEqual(max(p[2] for p in roof) - min(p[2] for p in roof), 8, delta=.01)
        self.assertTrue([m for i in scene['items'].values() for m in (i.meshes or self.lua.table()).values()
                         if m.material.startswith('e2rf_wall')])

    def test_a_part_without_walls_is_the_plane_alone(self):
        part = self.building(height=10, e2r_part='1', wall='no', **{'roof:shape': 'skillion', 'roof:height': '8', 'roof:direction': '0'})
        part['tags']['height'] = '10'
        scene = self.build(buildings=[part])
        self.assertTrue(self.corners(scene, 'e2rf_roof'))
        self.assertFalse([m for i in scene['items'].values() for m in (i.meshes or self.lua.table()).values()
                          if m.material.startswith('e2rf_wall')])


if __name__ == '__main__':
    unittest.main()
