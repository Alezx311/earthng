"""Railway and tram tracks (PACK_DATA A5): pack lines, the bed and rails, level crossings."""
import copy
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime
from shapely.geometry import LineString
import build_country as country
import country_format as binary
import fast_style as style
import looks
from test_country import Store

ROOT = Path(__file__).resolve().parents[1]
STREET = {'id': 'street', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
          'points': [[0, 90, 0], [500, 90, 0]]}
BROAD = {'railway': 'rail', 'gauge': '1520'}


class PackTests(unittest.TestCase):
    def test_tracks_are_lines_and_tunnels_stay_off(self):
        for value in style.RAILS:
            with self.subTest(railway=value):
                self.assertEqual(style.line_kind({'railway': value}), 'rail')
        for tags in ({'railway': 'rail', 'tunnel': 'yes'}, {'railway': 'subway'}, {'railway': 'abandoned'},
                     {'railway': 'tram', 'covered': 'yes'}, {'railway': 'level_crossing'},
                     {'railway': 'subway', 'layer': '-1'}, {'railway': 'subway', 'layer': '1', 'tunnel': 'yes'}):
            with self.subTest(tags=tags):
                self.assertIsNone(style.line_kind(tags))
        # a metro up on its guideway (issue #44)
        for tags in ({'railway': 'subway', 'layer': '1'}, {'railway': 'subway', 'bridge': 'viaduct'}):
            with self.subTest(tags=tags):
                self.assertEqual(style.line_kind(tags), 'rail')
        # a platform: a line of its own when mapped as one, else its area on paved ground
        # (generator.lua SCATTER.platform; a closed way is the area only, Store.build_scene)
        self.assertEqual(style.line_kind({'railway': 'platform'}), 'platform')
        self.assertIsNone(style.line_kind({'railway': 'platform', 'area': 'yes'}))
        self.assertEqual(style.ground_kind({'railway': 'platform', 'public_transport': 'platform'}), 'paved')
        self.assertIsNone(style.ground_kind({'railway': 'platform', 'area': 'no'}))
        # a metro station's platform under the street is nothing on the ground (6.12: Kyiv's
        # Akademmistechko stood as a slab across the junction over it)
        for more in ({'location': 'underground'}, {'layer': '-2'}, {'level': '-1'}, {'tunnel': 'yes'}, {'layer': ' - 1'}):
            with self.subTest(more=more):
                self.assertTrue(style.buried(more))
                self.assertIsNone(style.ground_kind(dict({'railway': 'platform', 'subway': 'yes'}, **more)))
                self.assertIsNone(style.line_kind(dict({'railway': 'platform'}, **more)))
        for more in ({}, {'layer': '0'}, {'layer': '1'}, {'level': '0'}, {'tunnel': 'no'}, {'covered': 'yes'}, {'layer': '-'}):
            with self.subTest(more=more):
                self.assertFalse(style.buried(more))
                self.assertEqual(style.ground_kind(dict({'railway': 'platform'}, **more)), 'paved')
                self.assertEqual(style.line_kind(dict({'railway': 'platform'}, **more)), 'platform')
        # a pier mapped as an area is its own kind (generator.lua SCATTER.pierArea; issue #45),
        # a pier way is a line
        self.assertEqual(style.ground_kind({'man_made': 'pier', 'area': 'yes', 'highway': 'footway'}), 'pier')
        self.assertIsNone(style.ground_kind({'man_made': 'pier'}))
        self.assertIsNone(style.line_kind({'man_made': 'pier', 'area': 'yes', 'highway': 'footway'}))
        # an outdoor swimming pool (issue #46), not one indoors
        self.assertEqual(style.ground_kind({'leisure': 'swimming_pool', 'location': 'outdoor'}), 'pool')
        self.assertEqual(style.ground_kind({'leisure': 'swimming_pool'}), 'pool')
        self.assertIsNone(style.ground_kind({'leisure': 'swimming_pool', 'location': 'indoor'}))
        # a track on a bridge reaches the generator: it keeps the part over a road deck
        self.assertEqual(style.line_kind({'railway': 'rail', 'bridge': 'yes'}), 'rail')

    def test_a_track_keeps_only_the_tags_the_generator_reads(self):
        tags = {'railway': 'rail', 'gauge': '1520', 'electrified': 'contact_line', 'voltage': '3000',
                'name': 'Київ — Фастів', 'operator': 'Укрзалізниця', 'usage': 'main', 'bridge': 'yes'}
        self.assertEqual(style.rail_tags(tags), {'railway': 'rail', 'gauge': '1520', 'electrified': 'contact_line',
                                                 'usage': 'main', 'bridge': 'yes'})

    def test_tracks_stay_whatever_the_layers(self):
        self.assertTrue(looks.keep_scenery('rail', {'cover': False, 'barriers': False, 'pois': False}))

    def test_a_station_ground_stays_paved_in_the_pack(self):
        # an older runtime keeps a yard free of trees; this one draws it in ballast (RAIL.cover)
        self.assertEqual(style.ground_kind({'landuse': 'railway'}), 'paved')

    def test_materials(self):
        track = style.MATERIALS['e2rf_track']
        self.assertTrue(track['alphaTest'])
        self.assertTrue(track['Stages'][0]['opacityMap'].endswith('/real/track_o.data.dds'))
        self.assertEqual(style.MATERIALS['e2rf_ballast']['groundType'], 'GRAVEL')
        for kind in ('rail', 'rail_side'):
            self.assertIn('diffuseColor', style.MATERIALS['e2rf_' + kind]['Stages'][0])

    def test_a_long_track_is_cut_to_the_padded_cell_and_survives_the_format(self):
        store = Store()
        line = (-5, 'rail', {'tags': dict(BROAD)}, LineString([(-3000, 500), (4000, 500)]))
        store.scenery = lambda rect: [line]
        cell = country.compile_cell(store, [0, 0, 1000, 1000])
        rails = [f for f in cell['lines'] if f['kind'] == 'rail']
        self.assertEqual(len(rails), 1)
        xs = [p[0] for p in rails[0]['points']]
        self.assertEqual((min(xs), max(xs)), (-100, 1100))
        back = binary.decode_cell(binary.encode_cell(copy.deepcopy(cell), (0, 0)), (0, 0), [0, 0, 1000, 1000])
        self.assertEqual([f['tags'] for f in back['lines'] if f['kind'] == 'rail'], [BROAD])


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

    def build(self, i=0, **cell):
        cell.setdefault('roads', [STREET])
        # tune.lanes 0: the carriageway as one quad a chord in 'e2rf_road' (test_road_lanes has the lanes)
        return self.g.build(self.table([cell]), i, 0, self.table({"terrainStep": 100, "maxTrees": 0, "tune": {"lanes": 0}}))[:2]

    @staticmethod
    def track(points, tags=None, ident='t'):
        return {'id': ident, 'kind': 'rail', 'points': [[x, y, 0] for x, y in points], 'tags': tags or dict(BROAD)}

    def corners(self, layers, material):
        out = []
        for layer in layers:
            for item in layer['items'].values():
                for mesh in (item.meshes or self.lua.table()).values():
                    if mesh.material == material:
                        for k in range(1, len(mesh.faces) + 1):
                            p = mesh.verts[mesh.faces[k].v + 1]
                            out.append((p.x + item.pos[1], p.y + item.pos[2], p.z + item.pos[3]))
        return out

    def test_open_track_is_a_bed_and_two_rails_a_gauge_apart(self):
        layers = self.build(lines=[self.track([[50, 300], [450, 300]])])
        bed, rails, sides = (self.corners(layers, 'e2rf_' + k) for k in ('track', 'rail', 'rail_side'))
        self.assertTrue(bed and rails and sides)
        # the bed: 1.52 m gauge + 1.25 m each side, a few cm over the ground
        self.assertAlmostEqual(min(p[1] for p in bed), 300 - 2.01, places=3)
        self.assertAlmostEqual(max(p[1] for p in bed), 300 + 2.01, places=3)
        heads = sorted({round(p[1], 3) for p in rails})
        self.assertEqual(heads, [299.168, 299.24, 300.76, 300.832])     # inner faces 1.52 m apart
        bed_z = max(p[2] for p in bed)
        self.assertAlmostEqual(max(p[2] for p in rails) - bed_z, .15, delta=.02)
        self.assertAlmostEqual(min(p[2] for p in sides), min(p[2] for p in bed), delta=.02)

    def test_a_standard_gauge_track_outside_the_former_union(self):
        layers = self.build(lines=[self.track([[50, 300], [450, 300]], {'railway': 'rail'})])
        heads = sorted({round(p[1], 3) for p in self.corners(layers, 'e2rf_rail')})
        self.assertAlmostEqual(heads[2] - heads[1], 1.435, places=2)

    def test_a_level_crossing_lays_the_rails_flush_with_the_carriageway(self):
        layers = self.build(lines=[self.track([[200, 20], [200, 160]])])
        road = max(p[2] for p in self.corners(layers, 'e2rf_road') if abs(p[1] - 90) < 4.01)
        on = [p for p in self.corners(layers, 'e2rf_rail') if abs(p[1] - 90) < 3.8]
        self.assertTrue(on)
        for p in on:
            self.assertAlmostEqual(p[2], road + .012, places=3)
        # no bed and no rail sides on the asphalt; the bed comes back past the curb
        self.assertFalse([p for p in self.corners(layers, 'e2rf_track') if abs(p[1] - 90) < 3.9])
        self.assertFalse([p for p in self.corners(layers, 'e2rf_rail_side') if abs(p[1] - 90) < 3.85])
        bed = self.corners(layers, 'e2rf_track')
        self.assertTrue([p for p in bed if 90 + 4 < p[1] < 90 + 6])
        self.assertTrue([p for p in bed if 90 - 6 < p[1] < 90 - 4])

    def test_a_crossing_is_cut_finely_and_open_track_coarsely(self):
        layers = self.build(lines=[self.track([[200, 20], [200, 300]])])
        knots = sorted({round(p[1], 3) for p in self.corners(layers, 'e2rf_rail') if abs(p[0] - 200.832) < 1e-3})
        near = [y for y in knots if abs(y - 90) < 8]
        far = [y for y in knots if y > 200]
        self.assertLessEqual(max(b - a for a, b in zip(near, near[1:])), 1.0 + 1e-6)
        self.assertGreater(min(b - a for a, b in zip(far, far[1:])), 4)

    def test_a_tram_in_the_street_is_only_its_rail_heads(self):
        layers = self.build(lines=[self.track([[100, 90.6], [400, 90.6]], {'railway': 'tram', 'gauge': '1524'})])
        self.assertTrue(self.corners(layers, 'e2rf_rail'))
        self.assertFalse(self.corners(layers, 'e2rf_track'))
        self.assertFalse(self.corners(layers, 'e2rf_rail_side'))

    def test_a_bridge_over_no_road_deck_has_a_deck_of_its_own(self):
        # (1.12; until then such a track was not drawn, and a railway stopped at every river)
        layers = self.build(lines=[self.track([[50, 300], [450, 300]], {'railway': 'rail', 'bridge': 'yes'})])
        bed, rails, girder = (self.corners(layers, 'e2rf_' + k) for k in ('track', 'rail', 'rail_side'))
        self.assertTrue(bed and rails and girder)
        # level from end to end, the rails on it, a girder .9 m deep under its edges
        zs = {round(p[2], 3) for p in bed}
        self.assertEqual(len(zs), 1)
        level = zs.pop()
        self.assertAlmostEqual(max(p[2] for p in rails) - level, .15, delta=.02)
        self.assertAlmostEqual(level - min(p[2] for p in girder), .9, delta=.02)
        self.assertEqual((round(min(p[0] for p in bed)), round(max(p[0] for p in bed))), (50, 450))
        # a car meets the deck
        solid = [item for layer in layers for item in layer['items'].values() if item['forceCollision']]
        self.assertTrue(solid)
        self.assertTrue(any(mesh.material == 'e2rf_track' for item in solid for mesh in item.meshes.values()))
        # as it was: nothing
        old = self.build_with({'railBed': False}, lines=[self.track([[50, 300], [450, 300]], {'railway': 'rail', 'bridge': 'yes'})])
        self.assertFalse(self.corners(old, 'e2rf_rail'))

    def test_a_bridge_over_a_street_clears_it(self):
        # its ends on flat ground: a deck at their height lay across the street below
        layers = self.build_with({'relief': False}, lines=[self.track([[200, 40], [200, 140]], {'railway': 'rail', 'bridge': 'yes'})])
        road = max(p[2] for p in self.corners(layers, 'e2rf_road'))      # (flat: one quad end to end)
        bed = self.corners(layers, 'e2rf_track')
        self.assertEqual(len({round(p[2], 3) for p in bed}), 1)
        self.assertAlmostEqual(bed[0][2] - road, 5.5, delta=.15)
        girder = [p for p in self.corners(layers, 'e2rf_rail_side') if abs(p[1] - 90) < 4]
        self.assertGreater(min(p[2] for p in girder) - road, 4.4)
        # its piers stand off the street and its kerbs (the street: 8 m wide at y 90)
        piers = [p for p in self.corners(layers, 'e2rf_rail_side') if p[2] < road]
        self.assertTrue(piers)
        self.assertGreater(min(abs(p[1] - 90) for p in piers), 4 + 4 - .6)

    LIGHT = {'railway': 'light_rail', 'gauge': '1435', 'layer': '1'}

    def test_an_elevated_line_runs_over_the_street_on_piers(self):
        # (issue #44: Vancouver's SkyTrain lay on the ground and across the streets; a station on
        # the guideway is often no bridge, only its layer says it is up)
        layers = self.build_with({'relief': False}, lines=[self.track([[200, 20], [200, 400]], dict(self.LIGHT))])
        road = max(p[2] for p in self.corners(layers, 'e2rf_road'))
        bed = self.corners(layers, 'e2rf_track')
        self.assertTrue(bed)
        self.assertEqual(len({round(p[2], 2) for p in bed}), 1)
        self.assertAlmostEqual(bed[0][2], 5.5 + .2, delta=.15)
        self.assertGreater(min(p[2] for p in bed if abs(p[1] - 90) < 5) - road, 5.4)
        piers = [p for p in self.corners(layers, 'e2rf_rail_side') if p[2] < 1]
        self.assertTrue(piers)
        self.assertGreater(min(abs(p[1] - 90) for p in piers), 4 + 4 - .6)
        # a second layer a step higher
        high = self.build_with({'relief': False}, lines=[self.track([[200, 20], [200, 400]], {**self.LIGHT, 'layer': '2'})])
        self.assertAlmostEqual(max(p[2] for p in self.corners(high, 'e2rf_track')) - bed[0][2], 3, delta=.1)
        # an embankment is ground, a tram stays in the street
        for tags in ({**self.LIGHT, 'embankment': 'yes'}, {'railway': 'tram', 'layer': '1'}):
            with self.subTest(tags=tags):
                low = self.build_with({'relief': False}, lines=[self.track([[200, 200], [200, 400]], tags)])
                self.assertLess(max(p[2] for p in self.corners(low, 'e2rf_rail')), 2)

    def test_an_elevated_line_comes_down_only_to_a_track_at_grade(self):
        up = self.track([[50, 300], [300, 300]], dict(self.LIGHT), 'up')
        grade = self.track([[300, 300], [450, 300]], {'railway': 'light_rail', 'gauge': '1435'}, 'grade')
        layers = self.build_with({'relief': False}, lines=[up, grade])
        bed = self.corners(layers, 'e2rf_track')

        def at(x):
            return max(p[2] for p in bed if abs(p[0] - x) < 6)
        self.assertAlmostEqual(at(100), 5.7, delta=.15)
        self.assertLess(at(300), 1)
        self.assertTrue(at(100) > at(230) > at(280) > at(300))
        # a piece cut at a cell's edge is no end: up all the way
        alone = self.build_with({'relief': False}, lines=[up])
        self.assertAlmostEqual(min(p[2] for p in self.corners(alone, 'e2rf_track')), 5.7, delta=.15)

    def test_an_elevated_line_meets_itself_at_the_tiles_seam(self):
        line = self.track([[300, 300], [555, 340], [700, 345]], dict(self.LIGHT))
        left, right = (self.build_with({}, i, roads=[], lines=[line]) for i in (0, 1))

        def edge(layers):
            return sorted((round(p[1], 3), round(p[2], 3)) for p in self.corners(layers, 'e2rf_track') if abs(p[0] - 500) < 1e-6)
        self.assertTrue(edge(left))
        self.assertEqual(set(edge(left)), set(edge(right)))
        self.assertGreater(min(z for _, z in edge(left)), 4)

    def build_with(self, options, i=0, **cell):
        cell.setdefault('roads', [STREET])
        return self.g.build(self.table([cell]), i, 0, self.table({"terrainStep": 100, "maxTrees": 0, "tune": {"lanes": 0}, **options}))[:2]

    def test_a_track_under_a_road_bridge_lies_in_a_cutting(self):
        # The DEM holds an overpass's banks and its deck: a track laid on it stood level with the road
        # on the bridge, its bank across the lanes (prospekt Povitrianykh Syl over the railway, Kyiv,
        # 50.4467, 30.4866). Under the deck it lies 7.5 m under the road, coming up at 8 % either way.
        over = {'id': 'over', 'nodes': ['o1', 'o2'], 'width': 10, 'points': [[250, 150, .5], [250, 450, .5]],
                'tags': {'highway': 'primary', 'bridge': 'yes', 'layer': '1'}}
        options = {'relief': False, 'terrainStep': 10}
        track = self.track([[20, 300], [480, 300]])
        layers = self.build_with(options, roads=[STREET, over], lines=[track])
        deck = max(p[2] for p in self.corners(layers, 'e2rf_mark') if abs(p[0] - 250) < 8)   # the deck's lane marks
        bed = self.corners(layers, 'e2rf_track')
        under = [p[2] for p in bed if abs(p[0] - 250) < 6]
        self.assertTrue(under)
        self.assertLess(max(under), deck - 6.5)
        # unbroken, coming up at no more than 8 % (and what the lattice's corners add), as it was past it
        xs = sorted({round(p[0]) for p in bed})
        self.assertEqual((xs[0], xs[-1]), (20, 480))
        self.assertLessEqual(max(b - a for a, b in zip(xs, xs[1:])), 40)
        tops = {x: max(p[2] for p in bed if round(p[0]) == x) for x in xs}
        self.assertLess(max(abs(tops[b] - tops[a]) / (b - a) for a, b in zip(xs, xs[1:])), .15)
        plain = self.corners(self.build_with(options, roads=[STREET], lines=[track]), 'e2rf_track')
        for x in (30, 470):
            self.assertAlmostEqual(max(p[2] for p in bed if abs(p[0] - x) < 6), max(p[2] for p in plain if abs(p[0] - x) < 6),
                                   places=3, msg=x)
        # a tram runs on a road bridge untagged as often as under one: it is left
        tram = self.track([[20, 300], [480, 300]], {'railway': 'tram'})
        rails = self.corners(self.build_with(options, roads=[STREET, over], lines=[tram]), 'e2rf_rail')
        self.assertGreater(min(p[2] for p in rails if abs(p[0] - 250) < 30), deck - 1)
        # an electrified line's wire runs under the deck's girder and no mast stands through the deck
        live = self.track([[20, 300], [480, 300]], dict(BROAD, electrified='contact_line'))
        layers = self.build_with(options, roads=[STREET, over], lines=[live])
        wire = [p for p in self.corners(layers, 'e2rf_wire') if abs(p[0] - 250) < 13]
        self.assertTrue(wire)
        self.assertLess(max(p[2] for p in wire), deck - 1)
        self.assertFalse([p for p in self.corners(layers, 'e2rf_pipe') if abs(p[0] - 250) < 8 and p[2] < deck - 1])

    def test_an_open_track_lies_on_a_bank_of_ballast(self):
        # (relief off: the open land's own bumps would be in every height here)
        layers = self.build_with({'relief': False}, lines=[self.track([[50, 300], [450, 300]])])
        bed, bank = self.corners(layers, 'e2rf_track'), self.corners(layers, 'e2rf_ballast')
        self.assertTrue(bank)
        top, foot = max(p[2] for p in bed), min(p[2] for p in bank)
        # .3 m of bank and the bed's own few cm over the ground, the sides 1 in 1.5 out to the ground
        self.assertAlmostEqual(top - foot, .3 + .05 + .03, delta=.03)
        self.assertAlmostEqual(max(p[1] for p in bank) - (300 + 2.01), .3 * 1.5, delta=.01)
        self.assertAlmostEqual((300 - 2.01) - min(p[1] for p in bank), .3 * 1.5, delta=.01)
        self.assertAlmostEqual(max(p[2] for p in bank), top, delta=.001)
        # the bank and its bed are met by a car, the rails are not
        solid = {mesh.material for layer in layers for item in layer['items'].values() if item['forceCollision']
                 for mesh in item.meshes.values()}
        self.assertTrue({'e2rf_track', 'e2rf_ballast'} <= solid, solid)
        self.assertFalse({'e2rf_rail', 'e2rf_rail_side'} & solid)
        # the flat bed of before
        flat = self.build_with({'railBed': False, 'relief': False}, lines=[self.track([[50, 300], [450, 300]])])
        self.assertFalse(self.corners(flat, 'e2rf_ballast'))
        self.assertLess(max(p[2] for p in self.corners(flat, 'e2rf_track')), top - .25)

    def test_a_stations_tracks_keep_the_flat_bed(self):
        tags = dict(BROAD, service='siding')
        layers = self.build(lines=[self.track([[50, 300], [450, 300]], tags)])
        self.assertTrue(self.corners(layers, 'e2rf_track'))
        self.assertFalse(self.corners(layers, 'e2rf_ballast'))

    def test_the_bank_comes_down_to_a_level_crossing(self):
        # the street of the test crosses the track's line: within 3 m of the asphalt the bed is flat,
        # within 7 m half as high
        street = {'id': 'x', 'nodes': ['xa', 'xb'], 'width': 8, 'tags': {'highway': 'residential', 'sidewalk': 'no'},
                  'points': [[250, 100, 0], [250, 300, 0], [250, 480, 0]]}
        layers = self.build_with({'relief': False}, roads=[street], lines=[self.track([[50, 300], [450, 300]])])
        bed = self.corners(layers, 'e2rf_track')
        far = max(p[2] for p in bed if p[0] < 200)
        near = max(p[2] for p in bed if 4 + 3.2 < abs(p[0] - 250) < 4 + 6.5)
        self.assertAlmostEqual(far - near, .15, delta=.03)
        at_edge = [p[2] for p in bed if 4 + .5 < abs(p[0] - 250) < 4 + 2.2]
        self.assertTrue(at_edge)
        self.assertAlmostEqual(far - max(at_edge), .3, delta=.03)
        # no bank within reach of the road
        self.assertFalse([p for p in self.corners(layers, 'e2rf_ballast') if abs(p[0] - 250) < 4 + 2])

    def test_a_trolleybus_street_has_two_pairs_of_wires_on_spans_between_masts(self):
        # Kyiv maps trolley_wire=yes on the street; none was drawn before 18.12
        street = {'id': 'pryluzhna', 'width': 14, 'tags': {'highway': 'secondary', 'trolley_wire': 'yes'},
                  'points': [[10, 250, 0], [490, 250, 0]]}
        layers = self.build_with({'relief': False}, roads=[street])
        wire, masts = self.corners(layers, 'e2rf_wire'), self.corners(layers, 'e2rf_pipe')
        self.assertTrue(wire and masts)
        road_z = 0
        contact = [p for p in wire if abs(p[2] - road_z - 5.8) < .2]
        # four contact wires along the street: two pairs, 0.6 m apart in a pair, over each half
        ys = sorted({round(p[1], 1) for p in contact if 100 < p[0] < 400})
        self.assertEqual(len(ys), 4, ys)
        self.assertAlmostEqual(ys[1] - ys[0], .6, delta=.05)
        self.assertAlmostEqual(ys[3] - ys[2], .6, delta=.05)
        self.assertTrue(ys[1] < 250 < ys[2])
        # masts past both edges of the carriageway, every 32 m of the way, as tall as 8.6 m
        feet = sorted({(round(p[0]), round(p[1])) for p in masts if p[2] < 1})
        sides = {y > 250 for _, y in feet}
        self.assertEqual(sides, {True, False})
        self.assertTrue(all(abs(abs(y - 250) - 7.9) < .5 for _, y in feet), feet)
        xs = sorted({x for x, _ in feet})
        self.assertTrue(all(abs((x - 10) % 32) < 1 or abs((x - 10) % 32 - 32) < 1 for x in xs), xs)
        self.assertGreater(max(p[2] for p in masts), 8.4)
        # a one-way street has one pair; a street without the tag none
        one = dict(street, tags={'highway': 'secondary', 'trolley_wire': 'yes', 'oneway': 'yes'})
        ys = {round(p[1], 1) for p in self.corners(self.build_with({'relief': False}, roads=[one]), 'e2rf_wire')
              if abs(p[2] - 5.8) < .2 and 100 < p[0] < 400}
        self.assertEqual(len(ys), 2, ys)
        plain = dict(street, tags={'highway': 'secondary'})
        self.assertFalse(self.corners(self.build_with({'relief': False}, roads=[plain]), 'e2rf_wire'))

    def test_an_electrified_line_has_its_masts_and_wires(self):
        tags = dict(BROAD, electrified='contact_line')
        layers = self.build_with({'relief': False}, lines=[self.track([[20, 300], [480, 300]], tags)])
        wire, masts, rails = (self.corners(layers, 'e2rf_' + k) for k in ('wire', 'pipe', 'rail'))
        self.assertTrue(wire and masts)
        rail_top = max(p[2] for p in rails)
        # the contact wire 5.75 m over the rails, the messenger up to 1.15 m over it
        self.assertAlmostEqual(min(p[2] for p in wire) - rail_top, 5.75, delta=.05)
        self.assertAlmostEqual(max(p[2] for p in wire) - rail_top, 5.75 + 1.15 + .03, delta=.06)
        self.assertTrue(all(abs(p[1] - 300) < .01 for p in wire))
        # a mast every 50 m of the line, beside the bed on alternate sides, with its arm over the track
        feet = sorted({round(p[0]) for p in masts if p[2] < rail_top})
        groups = []
        for x in feet:
            if not groups or x - groups[-1] > 5:
                groups.append(x)
        self.assertEqual(groups, [20, 70, 120, 170, 220, 270, 320, 370, 420, 470])     # from the line's own start
        sides = {round(p[1] - 300) > 0 for p in masts if p[2] < rail_top}
        self.assertEqual(sides, {True, False})
        self.assertGreater(max(p[2] for p in masts) - rail_top, 7)
        # a line that is not electrified has neither
        plain = self.build(lines=[self.track([[20, 300], [480, 300]])])
        self.assertFalse(self.corners(plain, 'e2rf_wire'))
        self.assertFalse(self.corners(plain, 'e2rf_pipe'))
        # a station's sidings stand under no wire of their own (thirty tracks of masts)
        siding = self.build(lines=[self.track([[20, 300], [480, 300]], dict(tags, service='yard'))])
        self.assertFalse(self.corners(siding, 'e2rf_wire'))

    def test_a_trams_wire_hangs_over_the_street_without_masts_in_it(self):
        layers = self.build(lines=[self.track([[100, 90.6], [400, 90.6]], {'railway': 'tram', 'gauge': '1524'})])
        wire, rails = self.corners(layers, 'e2rf_wire'), self.corners(layers, 'e2rf_rail')
        self.assertTrue(wire)
        self.assertAlmostEqual(min(p[2] for p in wire) - max(p[2] for p in rails), 5.3, delta=.05)
        self.assertAlmostEqual(max(p[2] for p in wire) - min(p[2] for p in wire), .03, delta=.01)   # no messenger
        self.assertFalse(self.corners(layers, 'e2rf_pipe'))
        # a tram mapped as not electrified (a horse tram, a museum line)
        none = self.build(lines=[self.track([[100, 90.6], [400, 90.6]], {'railway': 'tram', 'electrified': 'no'})])
        self.assertFalse(self.corners(none, 'e2rf_wire'))

    def test_a_kilometre_of_open_track_stays_cheap(self):
        layers = self.build(lines=[self.track([[0, 300], [500, 300]])])
        tris = sum(len(self.corners(layers, 'e2rf_' + k)) // 3 for k in ('track', 'rail', 'rail_side'))
        # 8 m knots: a bed quad and two rails of three quads, 14 triangles: ~1.75 k a kilometre
        self.assertLess(tris * 2, 1900)

    def test_a_siding_has_rail_sides_only_near_a_road(self):
        far = self.build(lines=[self.track([[50, 300], [450, 300]], {**BROAD, 'service': 'siding'})])
        self.assertTrue(self.corners(far, 'e2rf_rail'))
        self.assertFalse(self.corners(far, 'e2rf_rail_side'))
        near = self.build(lines=[self.track([[50, 110], [450, 110]], {**BROAD, 'service': 'siding'})])
        self.assertTrue(self.corners(near, 'e2rf_rail_side'))

    def test_two_tiles_meet_on_the_same_edge(self):
        line = self.track([[300, 300], [555, 340], [700, 345]])
        left = self.build(0, lines=[line])
        right = self.build(1, lines=[line])

        def edge(layers, material):
            return sorted((round(p[1], 3), round(p[2], 3)) for p in self.corners(layers, material) if abs(p[0] - 500) < 1e-6)
        for material in ('e2rf_track', 'e2rf_rail'):
            with self.subTest(material=material):
                self.assertTrue(edge(left, material))
                self.assertEqual(set(edge(left, material)), set(edge(right, material)))

    def test_side_by_side_beds_never_share_a_height(self):
        layers = self.build(lines=[self.track([[50, 300], [450, 300]], ident=f't{n}') for n in range(2)])
        heights = {round(p[2], 4) for p in self.corners(layers, 'e2rf_track')}
        self.assertGreater(len(heights), 1)

    def test_a_station_ground_is_ballast(self):
        ring = [[100, 200], [400, 200], [400, 450], [100, 450], [100, 200]]
        yard = {'id': 'y', 'kind': 'paved', 'tags': {'landuse': 'railway'}, 'rings': [ring]}
        layers = self.build(areas=[yard])
        self.assertTrue(self.corners(layers, 'e2rf_ballast'))
        self.assertFalse(self.corners(layers, 'e2rf_paved'))
        parking = {'id': 'p', 'kind': 'paved', 'tags': {'amenity': 'parking'}, 'rings': [ring]}
        layers = self.build(areas=[parking])
        self.assertTrue(self.corners(layers, 'e2rf_paved'))
        self.assertFalse(self.corners(layers, 'e2rf_ballast'))

    def test_an_industrial_yard_is_paved_only_round_its_sheds(self):
        # (5.12) a works' land was all concrete: Trypillia's ash fields were a 5 km grey slab
        ring = [[0, 150], [500, 150], [500, 480], [0, 480], [0, 150]]
        works = {'id': 'w', 'kind': 'paved', 'tags': {'landuse': 'industrial'}, 'rings': [ring]}
        shed = {'id': 's', 'height': 9, 'tags': {'building': 'industrial'},
                'rings': [[[20, 200], [110, 200], [110, 300], [20, 300], [20, 200]]]}
        layers = self.build(areas=[works], buildings=[shed])
        paved = self.corners(layers, 'e2rf_paved')
        self.assertTrue(paved)
        self.assertLess(max(p[0] for p in paved), 300)   # none at the far end, 200 m past the shed
        self.assertTrue([p for p in self.corners(layers, 'e2rf_bare_ground') if p[0] > 300])
        # no shed at all: no concrete; a car park on industrial land stays paved
        self.assertFalse(self.corners(self.build(areas=[works]), 'e2rf_paved'))
        lot = dict(works, tags={'landuse': 'industrial', 'amenity': 'parking'})
        self.assertTrue(self.corners(self.build(areas=[lot]), 'e2rf_paved'))
        # a far tile reads the cover itself (surfaceKind): the slab was its 'paved' triangles
        terrain = {'rect': [-500, -500, 1000, 1000], 'nx': 2, 'ny': 2, 'heights': [20] * 4}
        far = self.g.build(self.table([{'areas': [works], 'roads': [STREET], 'terrain': terrain}]), 0, 0,
                           self.table({'far': True, 'terrainStep': 100, 'maxTrees': 0}))[2]
        self.assertTrue(self.corners([far], 'e2rf_bare_ground'))
        self.assertFalse(self.corners([far], 'e2rf_paved'))

    def test_tracks_make_no_collision(self):
        collision = self.lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/collision.lua').read_text(encoding='utf8'))
        for kind in ('track', 'rail', 'rail_side', 'ballast'):
            self.assertTrue(collision.QUIET.scene['e2rf_' + kind])


if __name__ == '__main__':
    unittest.main()
