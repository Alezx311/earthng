"""The player's edits over a pack (edits.lua, editstore.lua): format, the tile's share, applying
them to a tile's cells, and the generator building the edited cells.

python -m unittest discover -s earthng -p test_edits.py
"""
import unittest
import uuid
from pathlib import Path

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
LUA = ROOT / 'mod/lua'
E2R = LUA / 'ge/extensions/e2r'

# the frame of the tests: 1 degree of latitude = 100 km, of longitude = 100 km, origin (50, 30)
FRAME = '''
  project = function(lat, lon) return (lon - 30) * 100000, (lat - 50) * 100000 end
'''


def geo(x, y):
    """lat, lon of a frame point"""
    return 50 + y / 100000, 30 + x / 100000


def new_id():
    return str(uuid.uuid4())


def runtime():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
    lua.execute(FRAME)
    return lua


def box(x0, y0, x1, y1):
    a, b = geo(x0, y0)
    c, d = geo(x1, y1)
    return [a, b, c, d]


def ring(x0, y0, x1, y1, z=10):
    return [[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z], [x0, y0, z]]


class Base(unittest.TestCase):
    def setUp(self):
        self.lua = runtime()
        self.edits = self.lua.eval("require('ge/extensions/e2r/edits')")

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k: self.table(v) for k, v in value.items()})
        if isinstance(value, (list, tuple)):
            return self.lua.table_from([self.table(v) for v in value])
        return value

    def plain(self, value):
        if self.lua.eval('type')(value) == 'table':
            keys = list(value.keys())
            if keys and all(isinstance(k, int) for k in keys):
                return [self.plain(value[k]) for k in sorted(keys)]
            return {k: self.plain(v) for k, v in value.items()}
        return value

    def doc(self, *edits):
        return {'schema': 'earthng-edits-v1', 'edits': list(edits)}

    def building_target(self, fid='100:0', x=50, y=50):
        return {'kind': 'buildings', 'id': fid, 'at': list(geo(x, y)), 'box': box(x - 10, y - 10, x + 10, y + 10)}

    def road_target(self, nodes=('1', '2'), a=(0, 0), b=(100, 0)):
        return {'kind': 'roads', 'nodes': list(nodes), 'at': list(geo((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)),
                'ends': [list(geo(*a)), list(geo(*b))], 'box': box(min(a[0], b[0]), min(a[1], b[1]) - 5,
                                                                   max(a[0], b[0]), max(a[1], b[1]) + 5)}

    def prepare(self, doc, name='mine'):
        edits, err = self.edits.validate(self.table(doc))
        self.assertIsNotNone(edits, err)
        layers = self.table([{'name': name}])
        layers[1].edits = edits
        return self.edits.prepare(layers, self.lua.globals().project)

    def cells(self):
        building = {'id': '100:0', 'kind': 'building', 'height': 9.0, 'minHeight': 0.0,
                    'tags': {'building': 'yes', 'building:levels': '3'}, 'rings': [ring(40, 40, 60, 60)]}
        other = {'id': '101:0', 'kind': 'building', 'height': 6.0, 'minHeight': 0.0,
                 'tags': {'building': 'yes'}, 'rings': [ring(140, 40, 160, 60)]}
        road = {'id': '7', 'width': 6.0, 'tags': {'highway': 'residential'}, 'nodes': ['1', '2'],
                'points': [[0, 0, 10], [100, 0, 10]]}
        area = {'id': '500:0', 'kind': 'meadow', 'tags': {'landuse': 'meadow'}, 'rings': [ring(0, 100, 200, 200)]}
        terrain = {'rect': [0, 0, 1000, 1000], 'nx': 2, 'ny': 2, 'heights': [10, 10, 10, 10]}
        a = {'terrain': terrain, 'roads': [road], 'buildings': [building, other], 'areas': [area],
             'lines': [], 'points': [], 'junctions': []}
        # the second cell holds its own copy of the building and the road (they cross into it)
        b = {'roads': [dict(road)], 'buildings': [dict(building)], 'areas': [], 'lines': [], 'points': [],
             'junctions': []}
        return self.table([a, b])

    def apply(self, prepared, cells, rect=(0, 0, 500, 500)):
        stats = self.lua.table()
        listed = self.edits.forRect(prepared, self.table(list(rect)))
        out = self.edits.apply(cells, listed, self.table(list(rect)), stats)
        return out, stats


class FormatTests(Base):
    def test_valid_document_and_every_reason_to_refuse_one(self):
        good = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(good)))[0])
        bad = [
            self.doc(dict(good, op='melt')),
            self.doc(dict(good, id='x')),
            self.doc(good, dict(good)),                                    # repeated id
            self.doc(dict(good, target=dict(self.building_target(), kind='clouds'))),
            self.doc(dict(good, colour='red')),                            # unknown field
            self.doc({'id': new_id(), 'op': 'tag', 'target': self.building_target()}),  # nothing to change
            self.doc({'id': new_id(), 'op': 'tag', 'target': self.building_target(), 'set': {'height': 5}}),
            {'schema': 'earthng-edits-v0', 'edits': []},
        ]
        for doc in bad:
            edits, err = self.edits.validate(self.table(doc))
            self.assertIsNone(edits, doc)
            self.assertTrue(err)

    def test_a_tile_gets_the_edits_whose_box_reaches_it_in_order(self):
        first = {'id': new_id(), 'op': 'hide', 'target': self.building_target(x=50, y=50)}
        far = {'id': new_id(), 'op': 'hide', 'target': self.building_target(fid='9:0', x=5000, y=50)}
        second = {'id': new_id(), 'op': 'tag', 'target': self.building_target(x=50, y=50),
                  'set': {'roof:shape': 'gabled'}}
        prepared = self.prepare(self.doc(first, far, second))
        here = self.plain(self.edits.forRect(prepared, self.table([0, 0, 500, 500])))
        self.assertEqual([e['id'] for e in here], [first['id'], second['id']])
        self.assertAlmostEqual(here[0]['at'][0], 50, places=3)
        self.assertIsNone(self.edits.forRect(prepared, self.table([1000, 1000, 1500, 1500])))
        # the pad: a tile 40 m from the box still takes it
        self.assertIsNotNone(self.edits.forRect(prepared, self.table([100, 0, 600, 500])))

    def test_a_signature_changes_with_any_field(self):
        e = self.table({'id': 'a', 'set': {'height': '9'}})
        f = self.table({'id': 'a', 'set': {'height': '12'}})
        self.assertNotEqual(self.edits.sig(e), self.edits.sig(f))
        self.assertEqual(self.edits.sig(e), self.edits.sig(self.table({'set': {'height': '9'}, 'id': 'a'})))


class ApplyTests(Base):
    def test_hide_takes_every_copy_and_leaves_the_cells_untouched(self):
        cells = self.cells()
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'hide', 'target': self.building_target()}))
        out, stats = self.apply(prepared, cells)
        ids = [[f.id for f in out[n].buildings.values()] for n in (1, 2)]
        self.assertEqual(ids, [['101:0'], []])
        self.assertEqual(len(cells[1].buildings), 2, 'the input cell is not changed')
        same = self.lua.eval('rawequal')
        self.assertTrue(same(out[1].roads, cells[1].roads), 'an unchanged list stays the same table')
        self.assertTrue(same(out[1].terrain, cells[1].terrain))
        self.assertEqual(stats.found, 1)
        self.assertEqual(len(stats.missed), 0)

    def test_levels_recompute_the_height_the_pack_wrote(self):
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': self.building_target(),
                                          'set': {'building:levels': '9', 'roof:shape': 'hipped'}}))
        out, _ = self.apply(prepared, self.cells())
        b = out[1].buildings[1]
        self.assertEqual(b.id, '100:0')
        self.assertEqual(b.height, 27)
        self.assertEqual(b.tags['roof:shape'], 'hipped')
        self.assertEqual(out[2].buildings[1].height, 27, 'the copy in the other cell alike')

    def test_road_found_by_its_end_nodes_and_rewidened(self):
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': self.road_target(nodes=('2', '1')),
                                          'set': {'highway': 'primary', 'lanes': '4'}}))
        out, stats = self.apply(prepared, self.cells())
        road = out[1].roads[1]
        self.assertEqual(road.tags.highway, 'primary')
        self.assertGreater(road.width, 13)
        self.assertEqual(stats.found, 1)

    def test_road_retagged_as_a_footway_becomes_a_path(self):
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': self.road_target(),
                                          'set': {'highway': 'footway'}}))
        out, _ = self.apply(prepared, self.cells())
        self.assertEqual(len(out[1].roads), 0)
        self.assertEqual(out[1].lines[1].kind, 'path')

    def test_area_kind_from_tags_or_given(self):
        target = {'kind': 'areas', 'id': '500:0', 'at': list(geo(100, 150)), 'box': box(0, 100, 200, 200)}
        out, _ = self.apply(self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': target,
                                                   'set': {'landuse': 'forest'}})), self.cells())
        self.assertEqual(out[1].areas[1].kind, 'forest')
        out, _ = self.apply(self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': target,
                                                   'kind': 'park'})), self.cells())
        self.assertEqual(out[1].areas[1].kind, 'park')

    def test_a_rebuilt_pack_is_found_by_place_and_a_lost_target_is_reported(self):
        # the pack was built again: the road has another number and the building's part another id
        moved = self.building_target(fid='100:7')
        lost = self.building_target(fid='999:0', x=300, y=300)
        road = self.road_target(nodes=('77', '88'))
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'hide', 'target': moved},
                                         {'id': new_id(), 'op': 'hide', 'target': road},
                                         {'id': new_id(), 'op': 'hide', 'target': lost}))
        out, stats = self.apply(prepared, self.cells())
        self.assertEqual([f.id for f in out[1].buildings.values()], ['101:0'])
        self.assertEqual(len(out[1].roads), 0)
        self.assertEqual(stats.found, 2)
        self.assertEqual(len(stats.missed), 1)

    def test_a_road_split_anew_is_found_by_its_osm_way(self):
        def split():
            cells = self.cells()
            # the pack was built again and the way split at a new junction: other end nodes, the same way
            for n in (1, 2):
                road = cells[n].roads[1]
                road.nodes = self.table(['31', '32'])
                road.tags = self.table({'highway': 'residential', 'e2r_way': '4401'})
            return cells
        cells = split()
        target = dict(self.road_target(a=(0, 30), b=(100, 30)), way='4401')   # ends 30 m off: no match by place
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': target, 'set': {'lanes': '3'}}))
        out, stats = self.apply(prepared, cells)
        self.assertEqual(out[1].roads[1].tags.lanes, '3')
        self.assertEqual(out[2].roads[1].tags.lanes, '3', 'every copy')
        self.assertEqual(stats.found, 1)
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': dict(target, way='9'), 'set': {'lanes': '3'}}))
        self.assertEqual(self.apply(prepared, split())[1].found, 0, 'another way is not taken')
        bad = self.doc({'id': new_id(), 'op': 'hide', 'target': dict(target, way='x1')})
        self.assertIsNone(self.edits.validate(self.table(bad))[0])

    def test_an_area_by_its_whole_osm_id_takes_every_part(self):
        cells = self.cells()
        part = {'id': '500:3', 'kind': 'meadow', 'tags': {'landuse': 'meadow'}, 'rings': [ring(0, 200, 200, 300)]}
        cells[2].areas = self.table([part])
        target = {'kind': 'areas', 'id': '500', 'at': list(geo(100, 200)), 'box': box(0, 100, 200, 300)}
        out, stats = self.apply(self.prepare(self.doc({'id': new_id(), 'op': 'tag', 'target': target,
                                                       'set': {'landuse': 'forest'}})), cells)
        self.assertEqual((out[1].areas[1].kind, out[2].areas[1].kind), ('forest', 'forest'))
        self.assertEqual(stats.found, 1)
        to_geo = self.lua.eval('function(x, y) return 50 + y / 100000, 30 + x / 100000 end')
        t = self.edits.targetOf('areas', cells[2].areas[1], to_geo)
        self.assertEqual(t.id, '500', 'its tags and hiding: the tool targets the whole area')

    def test_an_area_drawn_anew_is_the_part_that_was_clicked(self):
        # an area is cut at the cells' edges and each cell numbers its own parts: a new outline is for
        # the part at the target's place, and the other parts stay where they are
        cells = self.cells()
        other = {'id': '500:3', 'kind': 'meadow', 'tags': {'landuse': 'meadow'}, 'rings': [ring(0, 200, 200, 300)]}
        cells[2].areas = self.table([other])
        to_geo = self.lua.eval('function(x, y) return 50 + y / 100000, 30 + x / 100000 end')
        part = self.plain(self.edits.targetOf('areas', cells[1].areas[1], to_geo, True))
        self.assertEqual(part['id'], '500:0', 'the part, with its number')
        new = [list(geo(0, 100)), list(geo(150, 100)), list(geo(150, 200)), list(geo(0, 200))]
        drawn = {'id': new_id(), 'op': 'shape', 'target': part, 'ring': new}
        out, stats = self.apply(self.prepare(self.doc(drawn)), cells)
        self.assertEqual((len(out[1].areas), len(out[2].areas)), (1, 1), 'no part is taken away')
        self.assertAlmostEqual(max(p[1] for p in out[1].areas[1].rings[1].values()), 150, places=4)
        self.assertEqual(self.plain(out[2].areas[1].rings), [ring(0, 200, 200, 300)], 'the other part as it was')
        self.assertEqual(stats.found, 1)
        # the next cell's part of the same number is another outline: it is not drawn anew
        cells[2].areas[1].id = '500:0'
        out, stats = self.apply(self.prepare(self.doc(drawn)), cells)
        self.assertEqual(self.plain(out[2].areas[1].rings), [ring(0, 200, 200, 300)])
        self.assertAlmostEqual(max(p[1] for p in out[1].areas[1].rings[1].values()), 150, places=4)
        # drawn again: the same target (where the pack has the part), so the tool replaces its edit
        again = self.plain(self.edits.targetOf('areas', out[1].areas[1], to_geo, True))
        self.assertEqual(again['id'], '500:0')
        for a, b in zip(again['at'] + again['box'], part['at'] + part['box']):
            self.assertAlmostEqual(a, b, places=7)
        # a shape saved with the whole id (before 13.12): the part at its place, not "the first found"
        old = dict(drawn, id=new_id(), target=dict(part, id='500', at=list(geo(100, 250))))
        out, stats = self.apply(self.prepare(self.doc(old)), cells)
        self.assertEqual(self.plain(out[1].areas[1].rings), [ring(0, 100, 200, 200)])
        self.assertAlmostEqual(max(p[1] for p in out[2].areas[1].rings[1].values()), 150, places=4)

    def test_a_junction_moved_pulls_the_ends_of_its_roads(self):
        cells = self.cells()
        road = cells[1].roads[1]
        road.points = self.table([[0, 0, 10], [10, 0, 10], [50, 0, 10], [100, 0, 10]])
        cells[2].roads[1].points = road.points
        cells[1].junctions = self.table([{'id': '-2:0', 'height': 10, 'rings': [ring(95, -5, 105, 5)]}])
        e = {'id': new_id(), 'op': 'node', 'node': '2', 'at': list(geo(100, 0)), 'to': list(geo(100, 12))}
        out, stats = self.apply(self.prepare(self.doc(e)), cells)
        pts = self.plain(out[1].roads[1].points)
        self.assertAlmostEqual(pts[3][1], 12, places=3, msg='the end goes where the junction went')
        self.assertAlmostEqual(pts[2][1], 0, places=6, msg='50 m back: past the pull, it stays')
        self.assertEqual(pts[0], [0, 0, 10], 'the other end stays')
        self.assertAlmostEqual(self.plain(out[2].roads[1].points)[3][1], 12, places=3, msg='every copy')
        self.assertAlmostEqual(self.plain(out[1].junctions[1].rings)[0][0][1], 7, places=3)
        self.assertEqual(self.plain(cells[1].roads[1].points)[3], [100, 0, 10], 'the input cell is not changed')
        far = dict(e, to=list(geo(100, 90)))
        self.assertIsNone(self.edits.validate(self.table(self.doc(far)))[0], 'at most 60 m')

    def test_a_later_layer_wins(self):
        target = self.building_target()
        a = {'id': new_id(), 'op': 'tag', 'target': target, 'set': {'building:colour': 'red'}}
        b = {'id': new_id(), 'op': 'tag', 'target': target, 'set': {'building:colour': 'blue'}}
        edits_a, _ = self.edits.validate(self.table(self.doc(a)))
        edits_b, _ = self.edits.validate(self.table(self.doc(b)))
        layers = self.table([{'name': 'shared'}, {'name': 'mine'}])
        layers[1].edits, layers[2].edits = edits_a, edits_b
        prepared = self.edits.prepare(layers, self.lua.globals().project)
        out, _ = self.apply(prepared, self.cells())
        self.assertEqual(out[1].buildings[1].tags['building:colour'], 'blue')


class ZoneTests(Base):
    def zone(self, tags=None, options=None, force=None, x0=0, y0=0, x1=120, y1=120):
        e = {'id': new_id(), 'op': 'zone', 'name': 'test',
             'area': [list(geo(x0, y0)), list(geo(x1, y0)), list(geo(x1, y1)), list(geo(x0, y1))]}
        if tags is not None:
            e['tags'] = tags
        if options is not None:
            e['options'] = options
        if force is not None:
            e['force'] = force
        return e

    def test_features_inside_take_the_tags_they_lack(self):
        z = self.zone(tags={'buildings': {'building:material': 'brick', 'building:levels': '5'}})
        out, stats = self.apply(self.prepare(self.doc(z)), self.cells())
        inside, outside = out[1].buildings[1], out[1].buildings[2]
        self.assertEqual(inside.tags['building:material'], 'brick')
        self.assertEqual(inside.tags['building:levels'], '3', 'its own levels stay')
        self.assertEqual(inside.height, 9)
        self.assertIsNone(outside.tags['building:material'], 'the other building is outside the zone')
        self.assertEqual(out[2].buildings[1].tags['building:material'], 'brick', 'the copy alike')

    def test_force_and_a_hand_edit_win_in_their_order(self):
        z = self.zone(tags={'buildings': {'building:levels': '5', 'roof:colour': 'red'}}, force=True)
        hand = {'id': new_id(), 'op': 'tag', 'target': self.building_target(), 'set': {'roof:colour': 'green'}}
        out, _ = self.apply(self.prepare(self.doc(hand, z)), self.cells())
        b = out[1].buildings[1]
        self.assertEqual(b.height, 15)
        self.assertEqual(b.tags['roof:colour'], 'red', 'a forcing zone goes over a hand edit (zones apply after)')
        out, _ = self.apply(self.prepare(self.doc(hand, self.zone(tags={'buildings': {'roof:colour': 'red'}}))),
                            self.cells())
        self.assertEqual(out[1].buildings[1].tags['roof:colour'], 'green')

    def test_zone_options_for_the_tile_middle(self):
        z = self.zone(options={'houseStyle': 'brick_cottage', 'maxTrees': 0}, x1=300, y1=300)
        listed = self.edits.forRect(self.prepare(self.doc(z)), self.table([0, 0, 500, 500]))
        opts = self.edits.zoneOptions(listed, 250, 250)
        self.assertEqual(opts.houseStyle, 'brick_cottage')
        self.assertEqual(opts.maxTrees, 0)
        self.assertIsNone(self.edits.zoneOptions(listed, 400, 400))

    def test_a_zone_with_where_takes_only_the_features_it_names(self):
        z = self.zone(tags={'buildings': {'roof:colour': 'red'}}, x1=300, y1=300)
        z['where'] = {'building:levels': '!'}
        out, _ = self.apply(self.prepare(self.doc(z)), self.cells())
        self.assertIsNone(out[1].buildings[1].tags['roof:colour'], 'it has levels: not for it')
        self.assertEqual(out[1].buildings[2].tags['roof:colour'], 'red')

    def test_a_rule_tags_every_matching_feature_of_the_map_without_a_polygon(self):
        rule = {'id': new_id(), 'op': 'rule', 'kind': 'buildings', 'where': {'building': '*', 'building:levels': '!'},
                'tags': {'roof:shape': 'gabled'}, 'name': 'gabled houses'}
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(rule)))[0])
        prepared = self.prepare(self.doc(rule))
        far = self.edits.forRect(prepared, self.table([50000, 50000, 50500, 50500]))
        self.assertEqual(len(far), 1, 'a rule reaches every tile')
        out, _ = self.apply(prepared, self.cells())
        self.assertEqual(out[1].buildings[2].tags['roof:shape'], 'gabled')
        self.assertIsNone(out[1].buildings[1].tags['roof:shape'])
        for bad in ({k: v for k, v in rule.items() if k != 'where'}, dict(rule, kind='clouds'), dict(rule, tags={}),
                    dict(rule, area=[[0, 0], [0, 1], [1, 1]])):
            self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0], bad)

    def test_bad_zones_are_refused(self):
        good = self.zone(tags={'buildings': {'building:material': 'brick'}})
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(good)))[0])
        for bad in (dict(good, area=good['area'][:2]), dict(good, options={'gravity': 1}),
                    dict(good, options={'maxTrees': 'many'}), {k: v for k, v in good.items() if k != 'tags'},
                    dict(good, tags={'clouds': {'a': 'b'}})):
            self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0], bad)


class GroundTests(Base):
    def ground(self, mode, x0=20, y0=20, x1=80, y1=80, **more):
        e = {'id': new_id(), 'op': 'ground', 'mode': mode,
             'area': [list(geo(x0, y0)), list(geo(x1, y0)), list(geo(x1, y1)), list(geo(x0, y1))]}
        e.update(more)
        return e

    def test_every_mode_needs_its_own_fields(self):
        good = [self.ground('flat', level=15), self.ground('raise', dz=2), self.ground('lower', dz=2, falloff=0),
                self.ground('cover', kind='forest')]
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(*good)))[0])
        for bad in (self.ground('flat'), self.ground('raise'), self.ground('raise', dz=500), self.ground('cover'),
                    self.ground('cover', kind='lava'), self.ground('dig', dz=1), self.ground('flat', level=1, falloff=-1),
                    self.ground('flat', level=1, sky=1)):
            self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0], bad)

    def test_a_flat_stamp_levels_the_ground_and_lifts_what_stands_on_it(self):
        cells = self.cells()
        out, stats = self.apply(self.prepare(self.doc(self.ground('flat', level=15, falloff=10))), cells)
        t = out[1].terrain
        self.assertGreater(t.nx, 2, 'the cell is sampled finer under a stamp')
        self.assertEqual(t.step, 1000, 'and keeps the step of its source for the lattice')
        self.assertEqual(cells[1].terrain.nx, 2, 'the cell of the pack is not changed')
        at = self.edits.sampleGrids(self.table([t]), 50, 50)
        self.assertAlmostEqual(at, 15, places=3)
        self.assertAlmostEqual(self.edits.sampleGrids(self.table([t]), 500, 500), 10, places=3)
        st = self.table({'mode': 'flat', 'level': 15, 'falloff': 10})
        sq = self.table([[20, 20], [80, 20], [80, 80], [20, 80]])
        self.assertAlmostEqual(self.edits.stamped(st, sq, 50, 85, 10), 12.5, places=6, msg='half way down the falloff')
        self.assertLess(self.edits.sampleGrids(self.table([t]), 50, 85), 15)
        b = out[1].buildings[1]
        self.assertAlmostEqual(b.rings[1][1][3], 15, places=3, msg='the building stands on the new ground')
        self.assertAlmostEqual(out[2].buildings[1].rings[1][1][3], 15, places=3, msg='its copy alike')
        self.assertAlmostEqual(out[1].buildings[2].rings[1][1][3], 10, places=3, msg='a building outside stays')
        self.assertEqual(out[1].roads[1].points[1][3], 10, 'the road is beyond the falloff')
        self.assertEqual(stats.stamped, 1)

    def test_a_fine_ground_edit_samples_its_cell_at_six_metres(self):
        out, _ = self.apply(self.prepare(self.doc(self.ground('raise', dz=2, falloff=5, fine=True))), self.cells())
        t = out[1].terrain
        self.assertEqual(t.lattice, 6.25)
        self.assertEqual(t.nx, 161, '1000 m at 6.25 m')
        bad = self.ground('raise', dz=2, fine='yes')
        self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0])

    def test_clear_here_takes_out_trees_and_fences_and_leaves_an_area_for_the_scatter(self):
        def clear(*kinds, x0=0, y0=0, x1=300, y1=300):
            return {'id': new_id(), 'op': 'zone', 'clear': list(kinds),
                    'area': [list(geo(x0, y0)), list(geo(x1, y0)), list(geo(x1, y1)), list(geo(x0, y1))]}
        self.assertIsNone(self.edits.validate(self.table(self.doc(clear('lava'))))[0])
        self.assertIsNone(self.edits.validate(self.table(self.doc(clear())))[0])
        cells = self.cells()
        cells[1].points = self.table([{'id': 't1', 'kind': 'tree', 'tags': {'natural': 'tree'}, 'pos': [30, 30, 10]},
                                      {'id': 'b1', 'kind': 'bench', 'tags': {'amenity': 'bench'}, 'pos': [32, 30, 10]},
                                      {'id': 's1', 'kind': 'pin', 'tags': {'shop': 'bakery'}, 'pos': [34, 30, 10]}])
        cells[1].lines = self.table([{'id': 'f1', 'kind': 'barrier', 'tags': {'barrier': 'fence'},
                                      'points': [[10, 20, 10], [20, 20, 10]]},
                                     {'id': 'f2', 'kind': 'barrier', 'tags': {'barrier': 'fence'},
                                      'points': [[400, 400, 10], [410, 400, 10]]}])
        e = clear('trees', 'fences')
        out, stats = self.apply(self.prepare(self.doc(e)), cells)
        self.assertEqual([p.id for p in out[1].points.values()], ['b1', 's1'], 'the bench stays: props were not asked')
        out2, _ = self.apply(self.prepare(self.doc(clear('props'))), cells)
        self.assertEqual([p.id for p in out2[1].points.values()], ['t1', 's1'], 'a shop is no prop: its building shows it')
        self.assertEqual([l.id for l in out[1].lines.values()], ['f2'], 'the fence outside stays')
        self.assertEqual(len(out[1].buildings), 2)
        self.assertEqual(stats.cleared, 2)
        area = out[len(out)].areas[1]
        self.assertEqual(area.kind, 'clear')
        self.assertEqual(area.tags['e2r:clear'], 'fences;trees')
        self.assertEqual(len(cells[1].points), 3, 'the cell of the pack is not changed')
        out, _ = self.apply(self.prepare(self.doc(clear('buildings', x1=100, y1=100))), self.cells())
        self.assertEqual([b.id for b in out[1].buildings.values()], ['101:0'])
        self.assertEqual(len(out), 2, 'no area when nothing of the scatter goes')

    def test_a_deck_height_is_a_number_in_reach(self):
        good = {'id': new_id(), 'op': 'tag', 'target': self.road_target(), 'set': {'e2r:z': '7.5'}}
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(good)))[0])
        for bad in ('high', '500'):
            self.assertIsNone(self.edits.validate(self.table(self.doc(dict(good, set={'e2r:z': bad}))))[0])

    def raster(self, dz, nx=3, ny=3, x0=30, y0=30, step=10, **more):
        e = {'id': new_id(), 'op': 'ground', 'mode': 'raster', 'origin': list(geo(x0, y0)), 'step': step,
             'nx': nx, 'ny': ny, 'dz': dz}
        e.update(more)
        return e

    def test_a_raster_of_brush_strokes_lifts_the_ground_between_its_nodes(self):
        e = self.raster([0, 0, 0, 0, 400, 0, 0, 0, 0])
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(e)))[0])
        for bad in (self.raster([0] * 8), self.raster([0] * 9, step=0.2), self.raster([0.5] + [0] * 8),
                    self.raster([0] * 9, area=e.get('area') or [list(geo(0, 0))] * 3), self.raster([0] * 9, nx=1, ny=9)):
            self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0], bad)
        out, stats = self.apply(self.prepare(self.doc(e)), self.cells())
        t = out[1].terrain
        st = self.table({'mode': 'raster', 'x0': 30, 'y0': 30, 'step': 10, 'nx': 3, 'ny': 3,
                         'dz': [0, 0, 0, 0, 4, 0, 0, 0, 0]})
        self.assertAlmostEqual(self.edits.rasterAt(st, 40, 40), 4, places=6, msg='the middle node: 4 m up')
        self.assertAlmostEqual(self.edits.rasterAt(st, 45, 40), 2, places=6)
        self.assertEqual(self.edits.rasterAt(st, 80, 40), 0)
        self.assertGreater(self.edits.sampleGrids(self.table([t]), 40, 40), 11, 'the ground under it rises')
        self.assertAlmostEqual(self.edits.sampleGrids(self.table([t]), 500, 500), 10, places=3)
        self.assertEqual(stats.stamped, 1)

    def test_a_grade_levels_the_ground_along_its_line(self):
        e = {'id': new_id(), 'op': 'ground', 'mode': 'grade', 'line': [list(geo(0, 0)), list(geo(100, 0))],
             'levels': [8, 12], 'width': 8, 'falloff': 5}
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(e)))[0])
        self.assertIsNone(self.edits.validate(self.table(self.doc(dict(e, levels=[8]))))[0])
        self.assertIsNone(self.edits.validate(self.table(self.doc(dict(e, width=0))))[0])
        out, _ = self.apply(self.prepare(self.doc(e)), self.cells())
        g = self.table([out[1].terrain])
        self.assertAlmostEqual(self.edits.sampleGrids(g, 50, 0), 10, delta=.3, msg='half way: half the rise')
        self.assertAlmostEqual(self.edits.sampleGrids(g, 50, 200), 10, places=3, msg='off the line: as it was')
        road = out[1].roads[1]
        self.assertLess(road.points[1][3], road.points[2][3], 'the road on it climbs with it')

    def test_a_lowered_road_follows_but_a_bridge_keeps_its_deck(self):
        cells = self.cells()
        bridge = self.table({'id': '8', 'width': 6.0, 'tags': {'highway': 'residential', 'bridge': 'yes'},
                             'nodes': ['3', '4'], 'points': [[0, 50, 16], [100, 50, 16]]})
        cells[1].roads[2] = bridge
        e = self.ground('lower', x0=-10, y0=-20, x1=120, y1=60, dz=3, falloff=0)
        out, _ = self.apply(self.prepare(self.doc(e)), cells)
        self.assertAlmostEqual(out[1].roads[1].points[1][3], 7, places=3)
        self.assertEqual(out[1].roads[2].points[1][3], 16)
        kept = dict(e, id=new_id(), roads=False)
        out, _ = self.apply(self.prepare(self.doc(kept)), self.cells())
        self.assertEqual(out[1].roads[1].points[1][3], 10, 'roads = false leaves the roads where they are')

    def test_a_cover_adds_its_area_on_the_ground_once_for_the_tile(self):
        e = self.ground('cover', kind='forest', tags={'leaf_type': 'needleleaved'})
        out, stats = self.apply(self.prepare(self.doc(self.ground('raise', dz=4, falloff=0, x0=0, y0=0, x1=1000, y1=1000), e)),
                                self.cells())
        self.assertEqual(len(out), 3, 'one cell of new features')
        area = out[3].areas[1]
        self.assertEqual(area.kind, 'forest')
        self.assertEqual(area.tags['leaf_type'], 'needleleaved')
        self.assertEqual(area.tags['e2r:edit'], e['id'])
        self.assertAlmostEqual(area.rings[1][1][3], 14, places=3, msg='on the stamped ground')
        r = area.rings[1]
        self.assertEqual((r[1][1], r[1][2]), (r[len(r)][1], r[len(r)][2]), 'the ring is closed')
        self.assertEqual(stats.added, 1)


class GeometryTests(Base):
    def gline(self, *pts):
        return [list(geo(x, y)) for x, y in pts]

    def add(self, kind, tags, **geom):
        e = {'id': new_id(), 'op': 'add', 'kind': kind, 'tags': tags}
        e.update(geom)
        return e

    def test_shape_and_add_are_checked(self):
        b = self.building_target()
        good = [{'id': new_id(), 'op': 'shape', 'target': b, 'ring': self.gline((0, 0), (10, 0), (10, 10))},
                {'id': new_id(), 'op': 'shape', 'target': self.road_target(), 'line': self.gline((0, 0), (100, 0))},
                self.add('buildings', {'building': 'house'}, ring=self.gline((0, 0), (10, 0), (10, 10))),
                self.add('points', {'natural': 'tree'}, pos=list(geo(5, 5))),
                self.add('roads', {'highway': 'service'}, line=self.gline((0, 0), (50, 0)), ends={'a': '2'})]
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(*good)))[0])
        bad = [{'id': new_id(), 'op': 'shape', 'target': b, 'line': self.gline((0, 0), (10, 0))},
               self.add('buildings', {}, ring=self.gline((0, 0), (10, 0), (10, 10))),
               self.add('points', {'natural': 'tree'}, ring=self.gline((0, 0), (10, 0), (10, 10))),
               self.add('roads', {'highway': 'construction'}, line=self.gline((0, 0), (50, 0))),
               self.add('roads', {'highway': 'service', 'e2r:scale': float('nan')}, line=self.gline((0, 0), (50, 0))),
               self.add('lines', {'barrier': 'fence'}, line=self.gline((0, 0), (5, 0)), ends={'a': '1'}),
               self.add('roads', {'highway': 'service'}, line=self.gline((0, 0), (50, 0)),
                        tees=[{'nodes': ['1', '2'], 'at': list(geo(0, 0)), 'end': 'c'}]),
               self.add('castles', {'a': 'b'}, pos=list(geo(5, 5)))]
        for e in bad:
            self.assertIsNone(self.edits.validate(self.table(self.doc(e)))[0], e)

    def test_a_building_moved_stands_level_on_the_ground_there(self):
        cells = self.cells()
        cells[1].terrain.heights = self.table([10, 20, 10, 20])   # 1 m up every 100 m eastwards
        e = {'id': new_id(), 'op': 'shape', 'target': self.building_target(),
             'ring': self.gline((200, 200), (230, 200), (230, 220), (200, 220))}
        out, stats = self.apply(self.prepare(self.doc(e)), cells)
        for n in (1, 2):
            r = out[n].buildings[1].rings[1]
            self.assertAlmostEqual(r[1][1], 200, places=5)
            self.assertAlmostEqual(r[1][2], 200, places=5)
            self.assertEqual(len(r), 5, 'the ring is closed')
            self.assertAlmostEqual(r[3][3], 12, places=6, msg='level on its lowest corner')
        self.assertEqual(stats.found, 1)
        self.assertEqual(cells[1].buildings[1].rings[1][1][1], 40, 'the pack is not changed')

    def test_a_road_drawn_again_keeps_its_ends(self):
        cells = self.cells()
        e = {'id': new_id(), 'op': 'shape', 'target': self.road_target(),
             'line': self.gline((100, 0), (50, 40), (0, 0))}
        out, _ = self.apply(self.prepare(self.doc(e)), cells)
        pts = out[1].roads[1].points
        self.assertEqual((pts[1][1], pts[1][2], pts[1][3]), (0, 0, 10), 'drawn backwards: still from its first end')
        self.assertEqual((pts[len(pts)][1], pts[len(pts)][2]), (100, 0))
        self.assertTrue(any(abs(q[1] - 50) < 1e-6 and abs(q[2] - 40) < 1e-6 for q in pts.values()))
        self.assertGreater(len(pts), 3, 'sampled every 10 m for its profile')

    def test_new_building_tree_and_fence(self):
        doc = self.doc(self.add('buildings', {'building': 'house', 'building:levels': '2'},
                                ring=self.gline((300, 300), (320, 300), (320, 315), (300, 315))),
                       self.add('points', {'natural': 'tree'}, pos=list(geo(310, 330))),
                       self.add('lines', {'barrier': 'fence'}, line=self.gline((290, 290), (330, 290))))
        out, stats = self.apply(self.prepare(doc), self.cells())
        extra = out[3]
        b = extra.buildings[1]
        self.assertEqual((b.kind, b.height), ('house', 6))
        self.assertTrue(b.id.startswith('e:'))
        self.assertEqual(extra.points[1].kind, 'tree')
        self.assertEqual(extra.points[1].pos[3], 10)
        self.assertEqual(extra.lines[1].kind, 'fence')
        self.assertEqual(stats.added, 3)

    def test_a_new_road_joins_an_end_node_and_its_height(self):
        cells = self.cells()
        cells[1].roads[1].points[2][3] = 11.5
        cells[2].roads[1].points[2][3] = 11.5
        e = self.add('roads', {'highway': 'residential'}, line=self.gline((100, 0), (100, 200)), ends={'a': '2'})
        out, _ = self.apply(self.prepare(self.doc(e)), cells)
        road = out[3].roads[1]
        self.assertEqual(road.nodes[1], '2')
        self.assertEqual(road.nodes[2], 'e:' + e['id'] + ':b')
        self.assertEqual(road.points[1][3], 11.5, 'level with the road it joins')
        self.assertAlmostEqual(road.points[len(road.points)][3], 10, places=6)
        self.assertGreater(road.width, 4)

    def test_a_tee_cuts_the_road_it_joins_in_every_copy(self):
        e = self.add('roads', {'highway': 'service'}, line=self.gline((50, 0), (50, -150)),
                     tees=[{'nodes': ['1', '2'], 'at': list(geo(50, 0)), 'end': 'a'}])
        out, stats = self.apply(self.prepare(self.doc(e)), self.cells())
        joint = 'e:' + e['id'] + ':a'
        for n in (1, 2):
            roads = [r for r in out[n].roads.values()]
            self.assertEqual(len(roads), 2, 'cut in two')
            a, b = roads
            self.assertEqual((a.nodes[1], a.nodes[2]), ('1', joint))
            self.assertEqual((b.nodes[1], b.nodes[2]), (joint, '2'))
            self.assertAlmostEqual(a.points[len(a.points)][1], 50, places=6)
        self.assertEqual(out[3].roads[1].nodes[1], joint)
        self.assertEqual(stats.tees, 1)
        # the halves are found by the old road's nodes: a tag edit still reaches both
        tag = {'id': new_id(), 'op': 'tag', 'target': self.road_target(), 'set': {'surface': 'gravel'}}
        out, _ = self.apply(self.prepare(self.doc(tag, e)), self.cells())
        self.assertEqual([r.tags['surface'] for r in out[1].roads.values()], ['gravel', 'gravel'])

    def test_the_profile_is_smooth_and_pinned(self):
        z = self.lua.eval('function(x, y) return 10 + ((x % 20 < 10) and 2 or 0) end')
        pts = self.table([[0, 0], [200, 0]])
        prof = self.edits.profile(pts, z, self.table([5, 7]), False)
        hs = [prof[k][3] for k in range(1, len(prof) + 1)]
        self.assertEqual((hs[0], hs[-1]), (5, 7))
        middle = hs[5:-5]
        self.assertLess(max(middle) - min(middle), 1.2, 'the bumps are smoothed')
        deck = self.edits.profile(pts, z, self.table([5, 7]), True)
        self.assertAlmostEqual(deck[11][3], 6, places=6, msg='a deck runs straight')


class ModelTests(Base):
    def test_a_model_path_and_its_numbers_are_checked(self):
        t = self.building_target()
        ok = {'id': new_id(), 'op': 'tag', 'target': t, 'set': {'e2r:shape': '/art/shapes/my/tower.dae', 'e2r:yaw': '45'}}
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(ok)))[0])
        for shape, yaw in (('/art/../x.dae', '0'), ('art/x.dae', '0'), ('/art/x.png', '0'), ('C:/x.dae', '0'),
                           ('/art/x.dae', 'north'), ('/art/x.dae', '400')):
            bad = dict(ok, set={'e2r:shape': shape, 'e2r:yaw': yaw})
            self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0], (shape, yaw))

    def test_a_building_given_a_model_becomes_the_model_at_its_middle(self):
        e = {'id': new_id(), 'op': 'tag', 'target': self.building_target(), 'set': {'e2r:shape': '/art/shapes/my/tower.dae'}}
        out, stats = self.apply(self.prepare(self.doc(e)), self.cells())
        self.assertEqual([b.id for b in out[1].buildings.values()], ['101:0'], 'the procedural building is gone')
        shape = [p for p in out[1].points.values() if p.kind == 'shape'][0]
        self.assertAlmostEqual(shape.pos[1], 50, places=6)
        self.assertEqual(shape.tags['e2r:yaw'], '0.00', 'along its longest wall')
        models = self.edits.models(out, self.table([0, 0, 500, 500]))
        self.assertEqual(len(models), 1, 'one model for the building and its copy')
        m = models[1]
        self.assertEqual((m.shape, m.scale, m.height), ('/art/shapes/my/tower.dae', 1, 0))
        self.assertEqual(stats.models, 2)

    def test_a_new_point_with_a_model(self):
        e = {'id': new_id(), 'op': 'add', 'kind': 'points', 'pos': list(geo(300, 300)),
             'tags': {'e2r:shape': '/art/shapes/my/kiosk.dae', 'e2r:scale': '2', 'e2r:yaw': '90'}}
        out, _ = self.apply(self.prepare(self.doc(e)), self.cells())
        m = self.edits.models(out, self.table([0, 0, 500, 500]))[1]
        self.assertEqual(m.scale, 2)
        self.assertAlmostEqual(m.yaw, 1.5707963, places=5)
        self.assertEqual(len(self.edits.models(out, self.table([1000, 1000, 1500, 1500]))), 0)


class StyleTests(Base):
    def setUp(self):
        super().setUp()
        self.pack = self.lua.eval("require('ge/extensions/e2r/stylepack')")
        self.houses = self.lua.table_from({'styles': self.table({
            'ua_brick': {'walls': 'silicate 5 brick_red 4', 'roofs': 'sheet 5 mtile_red 2', 'shapes': 'gabled 5 hipped 4',
                         'pitch': [28, 38], 'win': 'ua_brown 2', 'door': 'ua_door_steel 3', 'plinth': 'plinth 3',
                         'gable': 'wall', 'two': .15}})})

    def doc(self, styles=None, presets=None):
        d = {'schema': 'earthng-styles-v1'}
        if styles is not None:
            d['styles'] = styles
        if presets is not None:
            d['presets'] = presets
        return self.table(d)

    def test_a_style_mixes_the_built_in_pieces(self):
        good = {'my_yard': {'walls': 'brick_red 3 silicate 1', 'roofs': 'mtile_red 1', 'shapes': 'hipped 1',
                            'pitch': [20, 30], 'eave': .4, 'two': .5, 'porch': False}}
        got = self.pack.validate(self.doc(good), self.houses, self.edits.ZONE_OPTIONS)
        self.assertIsNotNone(got)
        self.assertEqual(got.styles.my_yard.walls, 'brick_red 3 silicate 1')
        for bad in ({'my_yard': {'walls': 'gold 1', 'roofs': 'sheet 1'}},
                    {'my_yard': {'walls': 'silicate', 'roofs': 'sheet 1'}},
                    {'my_yard': {'walls': 'silicate 1'}},
                    {'my_yard': {'walls': 'silicate 1', 'roofs': 'sheet 1', 'pitch': [40, 20]}},
                    {'my_yard': {'walls': 'silicate 1', 'roofs': 'sheet 1', 'lasers': True}},
                    {'ua_brick': {'walls': 'silicate 1', 'roofs': 'sheet 1'}},
                    {'1bad': {'walls': 'silicate 1', 'roofs': 'sheet 1'}}):
            self.assertIsNone(self.pack.validate(self.doc(bad), self.houses, self.edits.ZONE_OPTIONS)[0], bad)

    def test_presets_and_install(self):
        styles = {'my_yard': {'walls': 'silicate 1', 'roofs': 'sheet 1'}}
        presets = [{'id': 'yard', 'name': 'My yard', 'tags': {'buildings': {'building:levels': '5'}},
                    'options': {'houseStyle': 'my_yard', 'maxTrees': 100}}]
        got = self.pack.validate(self.doc(styles, presets), self.houses, self.edits.ZONE_OPTIONS)
        self.assertEqual(got.presets[1].options.houseStyle, 'my_yard')
        bad = [dict(presets[0], options={'houseStyle': 'nope'})]
        self.assertIsNone(self.pack.validate(self.doc(styles, bad), self.houses, self.edits.ZONE_OPTIONS)[0])
        self.assertEqual(self.pack.install(got.styles, self.houses), 1)
        self.assertEqual(self.houses.styles.my_yard.walls, 'silicate 1')
        self.assertEqual(self.pack.install(self.table({'ua_brick': {'walls': 'x 1', 'roofs': 'y 1'}}), self.houses), 0,
                         'a built-in style is never replaced')
        # a later install replaces a pack's own; a style already installed does not block validation
        self.assertIsNotNone(self.pack.validate(self.doc(styles), self.houses, self.edits.ZONE_OPTIONS))

    def test_a_pack_brings_its_own_wall_and_roof_textures(self):
        self.assertEqual(self.pack.prefixOf('/settings/earthng/styles/My Town.json'), 'my_town')
        defs = self.table({'e2rf_hw_my_town_logs': {'Stages': [{}]}, 'e2rf_roof_my_town_reed': {},
                           'e2rf_hw_other_x': {}, 'asphalt': {}})
        words, keep = self.pack.materialWords(defs, 'my_town')
        self.assertTrue(words.walls.my_town_logs)
        self.assertTrue(words.roofs.my_town_reed)
        self.assertIsNone(keep.e2rf_hw_other_x, "another pack's name is left out")
        self.assertIsNone(keep.asphalt, 'and a stock material is never redefined')
        self.assertEqual(keep.e2rf_hw_my_town_logs.mapTo, 'e2rf_hw_my_town_logs')
        styles = {'log_huts': {'walls': 'my_town_logs 1', 'roofs': 'my_town_reed 1'}}
        doc = self.doc(styles); doc.materials = 'my_town.materials.json'
        self.assertIsNone(self.pack.validate(doc, self.houses, self.edits.ZONE_OPTIONS)[0], 'unknown words alone')
        got = self.pack.validate(doc, self.houses, self.edits.ZONE_OPTIONS, words)
        self.assertEqual(got.styles.log_huts.walls, 'my_town_logs 1')
        doc.materials = '../evil.json'
        self.assertIsNone(self.pack.validate(doc, self.houses, self.edits.ZONE_OPTIONS, words)[0])

    def test_the_real_styles_are_their_own_vocabulary(self):
        houses = self.lua.eval("require('ge/extensions/e2r/houses')")
        styles = {}
        for name in list(houses.styles.keys())[:40]:
            d = self.plain(houses.styles[name])
            styles['copy_' + name] = d
        got = self.pack.validate(self.doc(styles), houses, self.edits.ZONE_OPTIONS)
        self.assertIsNotNone(got, 'every built-in style passes as a pack style under another name')

    def test_the_store_finds_packs_in_mods_and_the_player_folder(self):
        self.lua.execute('''
          disk = {}
          FS = {fileExists = function(_, path) return disk[path] ~= nil end,
                findFiles = function(_, dir) local out = {}
                  for path in pairs(disk) do if path:sub(1, #dir) == dir then out[#out + 1] = path end end
                  return out end}
          jsonReadFile = function(path) return disk[path] end
        ''')
        disk = self.lua.globals().disk
        disk['/earthng/styles/kyiv.json'] = self.doc({'kyiv_yard': {'walls': 'silicate 1', 'roofs': 'sheet 1'}},
                                                     [{'id': 'kyiv', 'name': 'Kyiv', 'options': {'houseStyle': 'kyiv_yard'}}])
        disk['settings/earthng/styles/bad.json'] = self.doc({'x': {'walls': 'gold 1', 'roofs': 'sheet 1'}})
        store = self.lua.eval("require('ge/extensions/e2r/editstore')")
        got = store.loadStyles(self.houses)
        self.assertEqual(list(got.styles.keys()), ['kyiv_yard'])
        self.assertEqual(got.presets[1].id, 'kyiv')
        self.assertEqual(len(got.errors), 1)


    def test_a_presets_tags_are_checked_as_an_edits(self):
        ok = self.doc(presets=[{'id': 'kiosks', 'name': 'Kiosks', 'tags': {'points': {'e2r:shape': '/art/k.dae',
                                                                                  'e2r:scale': '2'}}}])
        self.assertEqual(self.pack.validate(ok, self.houses).presets[1].id, 'kiosks')
        for tags in ({'roads': {'e2r:z': 'nan'}}, {'points': {'e2r:shape': '../k.dae'}},
                     {'buildings': {'e2r:scale': 'inf'}}):
            bad = self.doc(presets=[{'id': 'bad', 'name': 'Bad', 'tags': tags}])
            got, why = self.pack.validate(bad, self.houses)
            self.assertIsNone(got, tags)
            self.assertIn('e2r:shape', why)

class GeneratorTests(Base):
    def test_the_generator_builds_the_edited_cells_in_ge_and_in_a_worker(self):
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        prepared = self.prepare(self.doc({'id': new_id(), 'op': 'hide', 'target': self.building_target()}))
        listed = self.edits.forRect(prepared, self.table([0, 0, 500, 500]))

        def build(with_edits):
            opts = self.table({'tileSize': 500, 'terrainStep': 100, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0})
            if with_edits:
                opts.edits = listed
            road, scene = gen.build(self.cells(), 0, 0, opts)[:2]
            return scene

        plain = build(False)
        edited = build(True)
        self.assertEqual(gen.editStats.found, 1)
        self.assertNotEqual(len(plain['items']), len(edited['items']), 'the hidden building is not built')

    def test_the_generator_builds_stamped_ground_and_a_cover(self):
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        g = GroundTests.ground
        doc = self.doc(g(self, 'flat', level=14, falloff=20, x0=200, y0=200, x1=300, y1=300),
                       g(self, 'cover', kind='forest', x0=320, y0=320, x1=420, y1=420))
        listed = self.edits.forRect(self.prepare(doc), self.table([0, 0, 500, 500]))
        opts = self.table({'tileSize': 500, 'terrainStep': 100, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0})
        opts.edits = listed
        result = gen.build(self.cells(), 0, 0, opts)
        self.assertIsNotNone(result[1])
        self.assertEqual(gen.editStats.added, 1)
        self.assertEqual(gen.editStats.stamped, 1)

    def test_the_generator_builds_a_fine_tile_and_holds_its_edge_to_the_neighbours(self):
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        doc = self.doc(GroundTests.ground(self, 'raise', dz=3, falloff=10, x0=200, y0=200, x1=300, y1=300, fine=True))
        listed = self.edits.forRect(self.prepare(doc), self.table([0, 0, 500, 500]))
        opts = self.table({'tileSize': 500, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0})
        opts.edits = listed
        result = gen.build(self.cells(), 0, 0, opts)
        self.assertIsNotNone(result[1])
        self.assertEqual(gen.editStats.stamped, 1)
        self.assertEqual(opts.usedStep, 6.25, 'the tile under a fine edit takes its lattice')
        plain = self.table({'tileSize': 500, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0})
        gen.build(self.cells(), 0, 0, plain)
        self.assertEqual(plain.usedStep, 12.5, 'a tile without it the seated one')

    def test_the_generator_builds_new_roads_buildings_and_shapes(self):
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        g = GeometryTests
        doc = self.doc(
            {'id': new_id(), 'op': 'add', 'kind': 'roads', 'tags': {'highway': 'residential'},
             'line': [list(geo(50, 0)), list(geo(50, -150))],
             'tees': [{'nodes': ['1', '2'], 'at': list(geo(50, 0)), 'end': 'a'}]},
            {'id': new_id(), 'op': 'add', 'kind': 'buildings', 'tags': {'building': 'house'},
             'ring': [list(geo(300, 300)), list(geo(320, 300)), list(geo(320, 315)), list(geo(300, 315))]},
            {'id': new_id(), 'op': 'shape', 'target': self.building_target(),
             'ring': [list(geo(200, 200)), list(geo(230, 200)), list(geo(230, 220))]})
        listed = self.edits.forRect(self.prepare(doc), self.table([0, 0, 500, 500]))
        opts = self.table({'tileSize': 500, 'terrainStep': 100, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0})
        opts.edits = listed
        result = gen.build(self.cells(), 0, 0, opts)
        self.assertIsNotNone(result[1])
        self.assertEqual(gen.editStats.added, 2)
        self.assertEqual(gen.editStats.tees, 1)
        self.assertEqual(gen.editStats.shaped, 2)

    def test_a_drawn_bridge_stands_its_deck_over_the_ground_and_a_river_is_water(self):
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        tool = self.lua.eval("require('ge/extensions/e2r/edittool')")
        to_geo = self.lua.eval('function(x, y) return 50 + y * 1e-5, 30 + x * 1e-5 end')
        pts = self.table([[300, 300, 10], [500, 300, 10]])
        bridge = tool.addEdit(tool.draws('bridge'), pts, to_geo)
        river = tool.addEdit(tool.draws('river'), self.table([[300, 350, 10], [400, 350, 10], [450, 420, 10]]), to_geo)
        self.assertEqual(river.kind, 'areas')
        self.assertEqual(len(river.ring), 6, 'a band: both sides of the three points')
        out, stats = self.apply(self.prepare(self.doc(self.plain(bridge), self.plain(river))), self.cells(), rect=(0, 0, 1000, 1000))
        extra = out[len(out)]
        road = extra.roads[1]
        gen.liftDecks(self.table([road]), self.lua.eval('function() end'), True)
        zs = [p[2] for p in self.plain(road.points)]
        self.assertAlmostEqual(zs[0], 10, places=3)
        self.assertGreater(max(zs), 15, 'the middle stands about 6 m over the ground')
        self.assertEqual(extra.areas[1].kind, 'water')
        wet = self.plain(tool.addEdit(tool.draws('stream'), pts, to_geo, self.table({'band': '2', 'e2r:depth': '1.5'})))
        self.assertNotIn('band', wet['tags'])
        self.assertEqual(wet['tags']['e2r:depth'], '1.5')
        self.assertAlmostEqual(abs(wet['ring'][0][0] - wet['ring'][-1][0]) * 1e5, 2, places=3, msg='2 m wide')
        bad = dict(self.plain(river), id=new_id(), tags={'natural': 'water', 'e2r:level': 'high'})
        self.assertIsNone(self.edits.validate(self.table(self.doc(bad)))[0])

    def test_a_raised_hill_stands_over_a_tunnel_drawn_under_it(self):
        """A hill the player raised 9 m, a tunnel drawn level under it and a street to each of its
        mouths, 4 m off the hill's foot. The generator's pull of the ground to its roads took the
        stamp for the DEM's noise: the hill was a cone cut down to the streets' height, 1-4 m high
        beside the tunnel, and the tube stood bare in the cutting (in game, 13.12)."""
        import test_generator
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        tool = self.lua.eval("require('ge/extensions/e2r/edittool')")
        to_geo = self.lua.eval('function(x, y) return 50 + y * 1e-5, 30 + x * 1e-5 end')
        reader = test_generator.GeneratorTests()
        reader.lua = self.lua
        cx, cy, z0 = 250, 250, 30

        def drawn(name, x0, x1, a=None, b=None):
            pts = self.table([[x0, cy, z0], [x1, cy, z0]])
            pts[1].node, pts[2].node = a, b
            return self.plain(tool.addEdit(tool.draws(name), pts, to_geo))

        def build(mouth):
            """The hill (60 x 70 m, 12 m of falloff) and the tunnel with its mouths `mouth` m from
            the hill's middle: the land's triangles, the tube's, the asphalt's."""
            hill = GroundTests.ground(self, 'raise', dz=9, falloff=12, fine=True,
                                      x0=cx - 30, y0=cy - 35, x1=cx + 30, y1=cy + 35)
            west = drawn('residential', cx - 110, cx - mouth)
            east = drawn('residential', cx + mouth, cx + 110)
            tunnel = drawn('tunnel', cx - mouth, cx + mouth, 'e:%s:b' % west['id'], 'e:%s:a' % east['id'])
            self.assertEqual(tunnel['tags']['tunnel'], 'yes')
            listed = self.edits.forRect(self.prepare(self.doc(hill, west, tunnel, east)), self.table([0, 0, 500, 500]))
            cell = {'terrain': {'rect': [0, 0, 1000, 1000], 'nx': 41, 'ny': 41, 'heights': [z0] * (41 * 41)},
                    'roads': [], 'buildings': [], 'areas': [], 'lines': [], 'points': [], 'junctions': []}
            opts = self.table({'tileSize': 500, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0, 'relief': False})
            opts.edits = listed
            road, scene = gen.build(self.table([cell]), 0, 0, opts)[:2]
            self.assertEqual((gen.editStats.stamped, gen.editStats.added), (1, 3))
            land, asphalt = [], []
            for name in sorted({str(mesh.material) for _, mesh in reader.meshes(road)}):
                if name.startswith('e2rf_road'):
                    asphalt += list(reader.triangles(road, name))
                elif not name.startswith('e2rf_col_'):
                    land += list(reader.triangles(road, name))
            tube = [t for t in reader.triangles(scene, 'e2rf_fence_wall') if all(abs(p[1] - cy) < 8 for p in t)]
            return land, tube, asphalt

        land, tube, _ = build(46)
        # across the tunnel at the hill's middle and 12, 20 and 28 m east of it, to the plateau's sides
        for dx in (0, 12, 20, 28):
            for dy in (-30, -20, -10, -5, 5, 10, 20, 30):
                rise = reader.surface_at(land, cx + dx + .3, cy + dy + .3) - z0
                self.assertAlmostEqual(rise, 9, delta=.4, msg=(dx, dy))
        # the tube is built and the hill covers it: its roof is out only at the mouths
        self.assertTrue(tube)
        roof = max(p[2] for t in tube for p in t if abs(p[0] - cx) < 25)
        self.assertGreater(roof, z0 + 5)
        for dx in (-20, 0, 20):
            self.assertGreater(reader.surface_at(land, cx + dx + .3, cy + .3), roof + 1, dx)
        # the streets lie on the land as it was, and the land beside them is not lifted to the hill
        for dx in (-100, -60, 60, 100):
            self.assertAlmostEqual(reader.surface_at(land, cx + dx + .3, cy + 15.3), z0, delta=.2, msg=dx)

        # The mouths on the hill's slope: the roof would stand out of the hill, and the road is an
        # open one over it in a cutting (generator ROADS.span.open), as before.
        land, tube, asphalt = build(34)
        self.assertFalse(tube)
        top = reader.surface_at(asphalt, cx + .3, cy + .3)
        self.assertGreater(top, z0 + 5)
        self.assertLess(top, z0 + 8)
        self.assertLess(reader.surface_at(land, cx + .3, cy + 5.3), top)

    def test_a_flat_stamp_beside_a_road_stands_level(self):
        """A pad levelled at 46 m on a hillside (5 % up to the east, 41-44 m under the pad), 20 m
        from a street of the pack that lies at 40 m: level all over. The pull to the street tilted
        it (40.5 m at its near side); and what a flat stamp levels is not pulled a second time
        (the grid's .kept: the pack's slope is gone there)."""
        import test_generator
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        reader = test_generator.GeneratorTests()
        reader.lua = self.lua
        pad = GroundTests.ground(self, 'flat', level=46, falloff=10, fine=True, x0=220, y0=200, x1=280, y1=300)
        listed = self.edits.forRect(self.prepare(self.doc(pad)), self.table([0, 0, 500, 500]))
        street = {'id': '7', 'width': 6.0, 'tags': {'highway': 'residential'}, 'nodes': ['1', '2'],
                  'points': [[200, y, 40] for y in range(0, 501, 20)]}
        cell = {'terrain': {'rect': [0, 0, 1000, 1000], 'nx': 41, 'ny': 41,
                            'heights': [30 + .05 * i * 25 for _ in range(41) for i in range(41)]},
                'roads': [street], 'buildings': [], 'areas': [], 'lines': [], 'points': [], 'junctions': []}
        opts = self.table({'tileSize': 500, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0, 'relief': False})
        opts.edits = listed
        road = gen.build(self.table([cell]), 0, 0, opts)[0]
        land = []
        for name in sorted({str(mesh.material) for _, mesh in reader.meshes(road)}):
            if not name.startswith('e2rf_col_') and not name.startswith('e2rf_road'):
                land += list(reader.triangles(road, name))
        for x in (225, 235, 250, 265, 275):
            for y in (210, 250, 290):
                self.assertAlmostEqual(reader.surface_at(land, x + .3, y + .3), 46, delta=.15, msg=(x, y))
        # the land at the street's edge is the street's still
        self.assertAlmostEqual(reader.surface_at(land, 204.3, 250.3), 40, delta=.15)

    def test_the_generator_places_a_model_and_takes_a_pack_style(self):
        gen = self.lua.execute((E2R / 'generator.lua').read_text(encoding='utf8'))
        doc = self.doc({'id': new_id(), 'op': 'tag', 'target': self.building_target(),
                        'set': {'e2r:shape': '/art/shapes/my/tower.dae'}})
        listed = self.edits.forRect(self.prepare(doc), self.table([0, 0, 500, 500]))
        opts = self.table({'tileSize': 500, 'terrainStep': 100, 'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0,
                           'styles': {'my_yard': {'walls': 'silicate 1', 'roofs': 'sheet 1'}}})
        opts.edits = listed
        result = gen.build(self.cells(), 0, 0, opts)
        scene = result[1]
        shapes = [it.shape for it in scene['items'].values() if it.shape]
        self.assertIn('/art/shapes/my/tower.dae', shapes)
        self.assertEqual(gen.editStats.models, 2)


class ReviewTests(Base):
    """The defects the review before 1.3 found in edits.lua (13.12), one test each."""

    def setUp(self):
        super().setUp()
        self.rules = self.lua.eval("require('ge/extensions/e2r/osmrules')")
        self.to_geo = self.lua.eval('function(x, y) return 50 + y / 100000, 30 + x / 100000 end')

    def valid(self, *edits):
        return self.edits.validate(self.table(self.doc(*edits)))[0] is not None

    def gline(self, *pts):
        return [list(geo(x, y)) for x, y in pts]

    def road_add(self, line, tags=None, **more):
        e = {'id': new_id(), 'op': 'add', 'kind': 'roads', 'tags': tags or {'highway': 'residential'},
             'line': self.gline(*line)}
        e.update(more)
        return e

    # 1 ------------------------------------------------------------------------------------------
    def test_model_tags_and_numbers_are_checked_wherever_tags_come_from(self):
        ring_ = self.gline((0, 0), (100, 0), (100, 100))

        def rule(tags, kind='roads'):
            return {'id': new_id(), 'op': 'rule', 'kind': kind, 'where': {'highway': '*'}, 'tags': tags}

        def zone(tags):
            return {'id': new_id(), 'op': 'zone', 'area': ring_, 'tags': tags}
        self.assertTrue(self.valid(rule({'e2r:z': '6'}), zone({'roads': {'e2r:z': '6'}}),
                                   zone({'points': {'e2r:shape': '/art/shapes/a.dae', 'e2r:scale': '2'}})))
        for bad in (rule({'e2r:z': 'nan'}), rule({'e2r:z': 'inf'}), rule({'e2r:scale': '1e999'}, 'points'),
                    rule({'e2r:shape': '/art/../../x.dae'}, 'points'), zone({'roads': {'e2r:z': 'nan'}}),
                    zone({'buildings': {'e2r:shape': 'C:/x.dae'}}), zone({'points': {'e2r:height': '-nan'}}),
                    {'id': new_id(), 'op': 'tag', 'target': self.building_target(), 'set': {'e2r:yaw': 'nan'}},
                    self.road_add([(0, 0), (50, 0)], {'highway': 'service', 'e2r:z': 'nan'})):
            self.assertFalse(self.valid(bad), bad)
        # a pack's own tags are not checked: the model's numbers are still ones the engine can take
        cells = self.cells()
        cells[1].points = self.table([{'id': '9', 'kind': 'shape', 'pos': [20, 20, 10],
                                       'tags': {'e2r:shape': '/art/a.dae', 'e2r:scale': 'nan', 'e2r:yaw': 'inf',
                                                'e2r:height': '1e9'}}])
        m = self.edits.models(cells, self.table([0, 0, 500, 500]))[1]
        self.assertEqual((m.scale, m.yaw, m.height), (1, 0, 500))

    # 3 ------------------------------------------------------------------------------------------
    def test_a_raceway_is_a_road_and_only_its_class_takes_a_road_out_of_the_roads(self):
        self.assertTrue(self.rules.drivable(self.table({'highway': 'raceway'})))
        self.assertEqual(self.rules.roadWidth(self.table({'highway': 'raceway'})), 12)
        self.assertEqual(self.rules.roadWidth(self.table({'highway': 'raceway', 'sport': 'karting'})), 8)
        self.assertTrue(self.valid(self.road_add([(0, 0), (50, 0)], {'highway': 'raceway'})))
        # a road of a class this file does not know as one (the pack's own rule kept it): a tag laid
        # on it leaves it a road
        cells = self.cells()
        for n in (1, 2):
            cells[n].roads[1].tags = self.table({'highway': 'busway'})
        e = {'id': new_id(), 'op': 'tag', 'target': self.road_target(), 'set': {'layer': '1', 'surface': 'dirt'}}
        out, stats = self.apply(self.prepare(self.doc(e)), cells)
        self.assertEqual((len(out[1].roads), out[1].roads[1].tags.surface, stats.found), (1, 'dirt', 1))
        # the class itself changed to a path's: a line, shown to the tool as the same road
        e = {'id': new_id(), 'op': 'tag', 'target': self.road_target(), 'set': {'highway': 'footway'}}
        out, stats = self.apply(self.prepare(self.doc(e)), self.cells())
        self.assertEqual((len(out[1].roads), len(out[1].lines), out[1].lines[1].kind), (0, 1, 'path'))
        hit = self.edits.pick(out, 50, 1, 4)[1]
        self.assertEqual((hit.kind, hit.feature.tags.highway), ('roads', 'footway'))
        t = self.edits.targetOf(hit.kind, hit.feature, self.to_geo)
        self.assertEqual(list(t.nodes.values()), ['1', '2'], 'the same target: its class can go back')
        back = dict(e, set={'highway': 'residential'})
        out, stats = self.apply(self.prepare(self.doc(back)), self.cells())
        self.assertEqual((len(out[1].roads), len(out[1].lines)), (1, 0))

    def test_a_lifted_road_keeps_its_lift_through_a_change_of_class(self):
        # drawn again (its heights to be set by the lift step), then made a path: still lifted
        shape = {'id': new_id(), 'op': 'shape', 'target': self.road_target(),
                 'line': self.gline((0, 0), (50, 20), (100, 0))}
        tag = {'id': new_id(), 'op': 'tag', 'target': self.road_target(), 'set': {'highway': 'path'}}
        cells = self.cells()
        cells[1].terrain.heights = self.table([10, 20, 10, 20])     # 1 m up every 100 m eastwards
        out, stats = self.apply(self.prepare(self.doc(shape, tag)), cells)
        line = out[1].lines[1]
        self.assertAlmostEqual(line.points[2][3], 10.5, places=3, msg='on the ground there, not at 0')
        hit = self.edits.pick(out, 50, 20, 4)[1]
        self.assertEqual(hit.kind, 'roads')
        self.assertAlmostEqual(hit.feature.points[2][2], 20, places=4, msg='shown where it is drawn now')

    # 4 ------------------------------------------------------------------------------------------
    def test_a_track_drawn_as_a_road_is_kept_as_a_line(self):
        old = self.road_add([(200, 200), (260, 200)], {'highway': 'track', 'surface': 'dirt'}, ends={'a': '2'})
        self.assertTrue(self.valid(old), 'a layer saved before 13.12 with such a road still loads')
        self.assertFalse(self.valid(self.road_add([(0, 0), (9, 0)], {'highway': 'construction'})))
        out, stats = self.apply(self.prepare(self.doc(old)), self.cells())
        made = out[len(out)]
        self.assertEqual(len(made.roads), 0)
        self.assertEqual((made.lines[1].kind, made.lines[1].tags.highway), ('path', 'track'))
        hit = self.edits.pick(out, 230, 200, 4)[1]
        self.assertEqual((hit.kind, hit.feature.tags['e2r:edit']), ('roads', old['id']), 'the tool shows the road drawn')

    # 5 ------------------------------------------------------------------------------------------
    def test_a_model_on_a_building_of_the_pack_is_picked_as_that_building(self):
        e = {'id': new_id(), 'op': 'tag', 'target': self.building_target(), 'set': {'e2r:shape': '/art/shapes/a.dae'}}
        out, stats = self.apply(self.prepare(self.doc(e)), self.cells())
        self.assertEqual(stats.models, 2)
        hits = [h for h in self.edits.pick(out, 42, 42, 4).values()]   # a corner of its outline, 11 m from the model
        self.assertEqual([(h.kind, h.feature.id) for h in hits], [('buildings', '100:0')])
        t = self.edits.targetOf('buildings', hits[0].feature, self.to_geo)
        self.assertEqual(t.id, '100:0', 'an edit of it is an edit of the building')
        # so hiding it hides the building, model and all
        hide = {'id': new_id(), 'op': 'hide', 'target': self.plain(t)}
        out, stats = self.apply(self.prepare(self.doc(e, hide)), self.cells())
        self.assertEqual(len(self.edits.pick(out, 50, 50, 4)), 0)
        self.assertEqual(len(stats.missed), 0)

    # 6, 7 ---------------------------------------------------------------------------------------
    def test_a_piece_a_tee_cut_is_targeted_as_the_road_of_the_pack(self):
        drive = self.road_add([(30, 60), (30, 0)], {'highway': 'service'},
                              tees=[{'nodes': ['1', '2'], 'at': list(geo(30, 0)), 'end': 'b'}])
        out, stats = self.apply(self.prepare(self.doc(drive)), self.cells())
        piece = [h.feature for h in self.edits.pick(out, 70, 0, 2).values() if h.kind == 'roads'][0]
        self.assertEqual(piece.nodes[1], 'e:' + drive['id'] + ':b')
        t = self.plain(self.edits.targetOf('roads', piece, self.to_geo))
        self.assertEqual(t['nodes'], ['1', '2'], 'the nodes of the road it was cut from')
        self.assertAlmostEqual(t['ends'][0][1], 30.0, places=6, msg='and its ends: the whole road')
        self.assertAlmostEqual(t['ends'][1][1], 30.001, places=6)
        # the edit made from that target finds the road when the tiles are built (found, not only saved)
        tag = {'id': new_id(), 'op': 'tag', 'target': t, 'set': {'surface': 'sett'}}
        out, stats = self.apply(self.prepare(self.doc(drive, tag)), self.cells())
        self.assertEqual((stats.found, len(stats.missed)), (1, 0))
        self.assertEqual([r.tags.surface for r in out[1].roads.values()], ['sett', 'sett'], 'both pieces: one road')
        hide = {'id': new_id(), 'op': 'hide', 'target': t}
        out, stats = self.apply(self.prepare(self.doc(drive, hide)), self.cells())
        self.assertEqual((stats.found, len(out[1].roads)), (1, 0))

    def test_two_tees_15_m_apart_cut_the_piece_each_lies_on(self):
        # a crescent: both ends on road 7, 15 m apart (within the 25 m a tee reaches)
        c = self.road_add([(40, 0), (40, 30), (55, 30), (55, 0)], {'highway': 'service'},
                          tees=[{'nodes': ['1', '2'], 'at': list(geo(40, 0)), 'end': 'a'},
                                {'nodes': ['1', '2'], 'at': list(geo(55, 0)), 'end': 'b'}])
        out, stats = self.apply(self.prepare(self.doc(c)), self.cells())
        pieces = [r for r in out[1].roads.values()]
        spans = sorted((round(r.points[1][1]), round(r.points[len(r.points)][1])) for r in pieces)
        self.assertEqual(spans, [(0, 40), (40, 55), (55, 100)], 'three pieces, none of no length')
        self.assertEqual(len({r.id for r in pieces}), 3)
        a, b = 'e:' + c['id'] + ':a', 'e:' + c['id'] + ':b'
        nodes = sorted(tuple(r.nodes.values()) for r in pieces)
        self.assertEqual(nodes, sorted([('1', a), (a, b), (b, '2')]))
        made = out[len(out)].roads[1]
        self.assertEqual(tuple(made.nodes.values()), (a, b))
        # a tee at the very end of a road is that end: no piece of no length, the road's own node
        d = self.road_add([(0, 40), (0.3, 0)], {'highway': 'service'},
                          tees=[{'nodes': ['1', '2'], 'at': list(geo(0.3, 0)), 'end': 'b'}])
        out, stats = self.apply(self.prepare(self.doc(d)), self.cells())
        self.assertEqual(len(out[1].roads), 1, 'road 7 is not cut')
        made = out[len(out)].roads[1]
        self.assertEqual(made.nodes[2], '1')
        self.assertAlmostEqual(made.points[len(made.points)][1], 0, places=6, msg='its end is the junction')
        # a tee further from the end of the new road than a snap can be is not a tee of it
        bad = self.road_add([(0, 40), (0, 0)], {'highway': 'service'},
                            tees=[{'nodes': ['1', '2'], 'at': list(geo(80, 0)), 'end': 'b'}])
        self.assertFalse(self.valid(bad))

    # 8 ------------------------------------------------------------------------------------------
    def test_a_drawn_road_pinned_to_a_junction_follows_it_when_it_moves(self):
        drive = self.road_add([(100, 0), (100, 30), (100, 60)], {'highway': 'service'}, ends={'a': '2'})
        move = {'id': new_id(), 'op': 'node', 'node': '2', 'at': list(geo(100, 0)), 'to': list(geo(110, 5))}
        out, stats = self.apply(self.prepare(self.doc(drive, move)), self.cells())
        made = out[len(out)].roads[1]
        self.assertAlmostEqual(made.points[1][1], 110, places=4)
        self.assertAlmostEqual(made.points[1][2], 5, places=4)
        self.assertAlmostEqual(made.points[len(made.points)][2], 60, places=4, msg='its far end stays')
        pack = out[1].roads[1]
        self.assertAlmostEqual(pack.points[len(pack.points)][1], 110, places=4, msg='as the road of the pack there does')
        # a node the player's own road ends at is not a junction of the map: said plainly
        own = {'id': new_id(), 'op': 'node', 'node': 'e:' + drive['id'] + ':b', 'at': list(geo(100, 60)),
               'to': list(geo(100, 70))}
        ok, why = self.edits.check.node(self.table(own))
        self.assertIsNone(ok)
        self.assertIn('road you drew', why)

    # 10 -----------------------------------------------------------------------------------------
    def test_a_road_made_a_path_beside_another_edit_of_a_line_leaves_the_lines_whole(self):
        cells = self.cells()
        fence = {'id': '900:0', 'kind': 'fence', 'tags': {'barrier': 'fence'}, 'points': [[0, 20, 10], [50, 20, 10]]}
        hedge = {'id': '901:0', 'kind': 'hedge', 'tags': {'barrier': 'hedge'}, 'points': [[0, 30, 10], [50, 30, 10]]}
        cells[1].lines = self.table([fence, hedge])
        path = {'id': new_id(), 'op': 'tag', 'target': self.road_target(), 'set': {'highway': 'footway'}}
        hide = {'id': new_id(), 'op': 'hide', 'target': {'kind': 'lines', 'id': '900', 'at': list(geo(25, 20)),
                                                         'box': box(0, 19, 50, 21)}}
        out, stats = self.apply(self.prepare(self.doc(path, hide)), cells)
        self.assertEqual(sorted(l.id for l in out[1].lines.values()), ['7', '901:0'],
                         'the fence is gone, the hedge once, the road as a path')
        self.assertEqual(stats.found, 2)

    # 11 -----------------------------------------------------------------------------------------
    def test_of_two_roads_between_the_same_nodes_the_edit_is_of_the_one_at_its_place(self):
        def cells():
            c = self.cells()
            twin = {'id': '8', 'width': 6.0, 'tags': {'highway': 'residential'}, 'nodes': ['1', '2'],
                    'points': [[0, 0, 10], [50, 12, 10], [100, 0, 10]]}
            for n in (1, 2):
                c[n].roads = self.table([self.plain(c[n].roads[1]), twin])
            return c
        for at, left in (((50, 12), '7'), ((50, 0), '8')):
            t = dict(self.road_target(), at=list(geo(*at)))
            out, stats = self.apply(self.prepare(self.doc({'id': new_id(), 'op': 'hide', 'target': t})), cells())
            for n in (1, 2):
                self.assertEqual([r.id for r in out[n].roads.values()], [left], (at, n))
            self.assertEqual(stats.found, 1)
        # and the tool's target of the bent one says where it is
        t = self.edits.targetOf('roads', cells()[1].roads[2], self.to_geo)
        self.assertAlmostEqual(t.at[1], 50.00012, places=7)

    # 13 -----------------------------------------------------------------------------------------
    def test_geometry_is_held_near_its_target_and_no_box_is_larger_than_an_edit_can_be(self):
        near = {'id': new_id(), 'op': 'shape', 'target': self.building_target(),
                'ring': self.gline((3000, 0), (3020, 0), (3020, 20))}
        far = dict(near, id=new_id(), ring=self.gline((9000, 0), (9020, 0), (9020, 20)))
        self.assertTrue(self.valid(near))
        self.assertFalse(self.valid(far), 'a shape 9 km from its feature')
        # an edit whose box is not one an edit can have (a file made by hand, read without the
        # checks) reaches no tile and costs nothing: the other edits apply
        layers = self.table([{'name': 'mine'}])
        good = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        huge = dict(good, id=new_id(), target=dict(self.building_target(), box=[49.0, 29.0, 51.0, 31.0]))
        layers[1].edits = self.table([good, huge])
        prepared = self.edits.prepare(layers, self.lua.globals().project)
        self.assertEqual([e.id for e in prepared.list.values()], [good['id']])
        self.assertLess(len(prepared.grid), 20)

    # A ------------------------------------------------------------------------------------------
    def test_an_edit_two_layers_hold_applies_once_as_the_later_layer_has_it(self):
        uid = new_id()
        raise_ = {'id': uid, 'op': 'ground', 'mode': 'raise', 'dz': 2, 'falloff': 0,
                  'area': self.gline((-50, -50), (1050, -50), (1050, 1050), (-50, 1050))}
        layers = self.table([{'name': 'pack'}, {'name': 'mine'}])
        layers[1].edits = self.table([raise_])
        layers[2].edits = self.table([dict(raise_, dz=3)])
        prepared = self.edits.prepare(layers, self.lua.globals().project)
        self.assertEqual([(e.id, e.layer, e.stamp.dz) for e in prepared.list.values()], [(uid, 'mine', 3)])
        out, stats = self.apply(prepared, self.cells())
        self.assertAlmostEqual(out[1].terrain.heights[1], 13, places=6, msg='raised once, by the later 3 m')

    # C ------------------------------------------------------------------------------------------
    def test_sift_keeps_the_valid_edits_of_a_document_and_counts_the_others(self):
        good = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        doc = self.doc(good, dict(good, id=new_id(), op='melt'), dict(good), {'id': 'x', 'op': 'hide'},
                       dict(good, id=new_id(), target=self.building_target(fid='101:0', x=150)))
        self.assertIsNone(self.edits.validate(self.table(doc))[0], 'saving stays strict')
        kept, skipped, first = self.edits.sift(self.table(doc))
        self.assertEqual([e.id for e in kept.values()], [doc['edits'][0]['id'], doc['edits'][4]['id']])
        self.assertEqual(skipped, 3)
        self.assertEqual(first, 'unknown op at edit 2')
        self.assertIsNone(self.edits.sift(self.table({'schema': 'other', 'edits': []}))[0], 'not a layer at all')

    # 2 ------------------------------------------------------------------------------------------
    def test_the_parts_of_a_cut_area_give_the_box_of_the_whole(self):
        cells = self.cells()
        cells[1].areas = self.table([{'id': '500:0', 'kind': 'forest', 'tags': {'landuse': 'forest'},
                                      'rings': [ring(700, 100, 1100, 300)]}])
        cells[2].terrain = self.table({'rect': [1000, 0, 2000, 1000], 'nx': 2, 'ny': 2, 'heights': [10, 10, 10, 10]})
        cells[2].areas = self.table([{'id': '500:0', 'kind': 'forest', 'tags': {'landuse': 'forest'},
                                      'rings': [ring(900, 100, 1400, 300)]}])
        hits = self.edits.pick(cells, 1050, 200, 4)
        hit = [h for h in hits.values() if h.kind == 'areas'][0]
        self.assertEqual(self.plain(hit.feature.rings), [ring(900, 100, 1400, 300)],
                         'of two parts with one number, the part of the cell the click is in')
        self.assertEqual(list(hit.whole.values()), [700, 100, 1400, 300])
        self.assertEqual(list(self.edits.wholes(hits)['areas|500'].values()), [700, 100, 1400, 300])
        self.assertTrue(self.edits.clipped(self.table([700, 100, 1100, 300])), 'x = 1100: a cell edge and its halo')
        self.assertFalse(self.edits.clipped(self.table([700, 150, 950, 300])))
        self.assertEqual(self.edits.wholeId('areas', hit.feature), '500')
        self.assertIsNone(self.edits.wholeId('buildings', cells[1].buildings[1]))


class StoreTests(Base):
    def setUp(self):
        super().setUp()
        self.lua.execute('''
          disk = {}; writes = 0
          FS = {fileExists = function(_, path) return disk[path] ~= nil end,
                findFiles = function(_, dir, pattern)
                  local out = {}
                  for path in pairs(disk) do
                    if path:sub(1, #dir) == dir and path:match('%.json$') then out[#out + 1] = path end
                  end
                  return out
                end,
                directoryCreate = function() return true end}
          -- (a file read is a copy, as from a real disk: a change in memory is not on disk)
          local function copy(v)
            if type(v) ~= 'table' then return v end
            local t = {}
            for k, x in pairs(v) do t[k] = copy(x) end
            return t
          end
          jsonReadFile = function(path) return copy(disk[path]) end
          jsonWriteFile = function(path, data, pretty, precision, atomic)
            assert(atomic == true); writes = writes + 1; disk[path] = copy(data); return true
          end
        ''')
        self.store = self.lua.eval("require('ge/extensions/e2r/editstore')")

    def test_put_replace_remove_and_refuse_a_bad_edit_without_writing(self):
        a = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        b = {'id': new_id(), 'op': 'tag', 'target': self.building_target(), 'set': {'height': '20'}}
        self.assertEqual(self.store.apply(self.table({'put': [a, b]})), 2)
        b2 = dict(b, set={'height': '30'})
        self.assertEqual(self.store.apply(self.table({'put': [b2], 'remove': [a['id']]})), 1)
        doc = self.lua.globals().disk['settings/earthng/edits/mine.json']
        self.assertEqual(doc.edits[1].set.height, '30')
        writes = self.lua.globals().writes
        ok, err = self.store.apply(self.table({'put': [dict(a, op='melt')]}))
        self.assertIsNone(ok)
        self.assertTrue(err)
        self.assertEqual(self.lua.globals().writes, writes)

    def test_a_save_keeps_a_copy_every_ten_minutes_and_a_copy_comes_back(self):
        a = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        b = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        self.lua.execute('clock = 1000; os.time = function() return clock end')
        self.store.apply(self.table({'put': [a]}))
        self.assertEqual(len(self.store.backups()), 0, 'nothing to copy before the first save')
        self.store.apply(self.table({'put': [b]}))
        copies = self.store.backups()
        self.assertEqual([(c.n, c.count) for c in copies.values()], [(1, 1)])
        self.store.apply(self.table({'remove': [a['id']]}))
        self.assertEqual(len(self.store.backups()), 1, 'a copy at most every BACKUP_EVERY s')
        self.lua.execute('clock = clock + 601')
        self.store.apply(self.table({'remove': [b['id']]}))
        self.assertEqual([(c.n, c.count) for c in self.store.backups().values()], [(1, 1), (2, 1)])
        self.assertEqual(self.store.restore('mine', 2), 1)
        doc = self.lua.globals().disk['settings/earthng/edits/mine.json']
        self.assertEqual(doc.edits[1].id, a['id'])
        self.assertEqual(self.store.backups()[1].count, 0, 'the state before the restore is copy 1')
        self.assertIsNone(self.store.restore('mine', 9)[0])
        self.assertEqual(len(self.store.list()), 1, 'the copies are not layers')

    def test_layers_order_off_and_shared_ones_first(self):
        hide = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        disk = self.lua.globals().disk
        disk['settings/earthng/edits/mine.json'] = self.table(self.doc(hide))
        disk['/earthng/edits/kyiv-fixes/edits.json'] = self.table(self.doc(dict(hide, id=new_id())))
        disk['settings/earthng/edits/broken.json'] = self.table({'schema': 'nope'})
        names = [layer.name for layer in self.store.list().values()]
        self.assertEqual(names, ['kyiv-fixes', 'broken', 'mine'])
        layers, errors = self.store.load()
        self.assertEqual([layer.name for layer in layers.values()], ['kyiv-fixes', 'mine'])
        self.assertEqual(len(errors), 1)
        self.store.saveSettings(self.table({'order': ['mine', 'kyiv-fixes'], 'off': {'kyiv-fixes': True}}))
        layers, _ = self.store.load()
        self.assertEqual([layer.name for layer in layers.values()], ['mine'])


    def test_turn_off_move_and_share_a_layer(self):
        hide = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        disk = self.lua.globals().disk
        disk['settings/earthng/edits/mine.json'] = self.table(self.doc(hide))
        disk['/earthng/edits/kyiv-fixes/edits.json'] = self.table(self.doc(dict(hide, id=new_id())))
        self.assertTrue(self.store.setOff('kyiv-fixes', True))
        self.assertEqual([l.name for l in self.store.load()[0].values()], ['mine'])
        self.store.setOff('kyiv-fixes', False)
        self.assertTrue(self.store.move('mine', -1))
        self.assertEqual([l.name for l in self.store.list().values()], ['mine', 'kyiv-fixes'])
        self.assertIsNone(self.store.move('nothing', 1)[0])
        folder = self.store.export('mine', 'mine-shared')
        self.assertEqual(folder, 'mods/unpacked/earthng_edits_mine-shared/earthng/edits/mine-shared/')
        shared = disk[folder + 'edits.json']
        self.assertEqual(shared.layer, 'mine-shared')
        self.assertIsNotNone(self.edits.validate(shared)[0])
        self.assertTrue(self.store.settings().off['mine-shared'], 'the copy is off where the own layer is')
        self.assertIsNone(self.store.export('mine', '../x')[0])
        rows = self.store.payload()
        self.assertEqual([(r.name, r.count, bool(r.shared)) for r in rows.values()],
                         [('mine', 1, False), ('kyiv-fixes', 1, True)])


    def test_a_layer_with_edits_this_version_cannot_read_loads_without_them(self):
        good = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        newer = dict(good, id=new_id(), op='terraform')
        disk = self.lua.globals().disk
        disk['/earthng/edits/kyiv-fixes/edits.json'] = self.table(self.doc(good, newer, dict(newer, id=new_id())))
        disk['settings/earthng/edits/mine.json'] = self.table(self.doc(dict(good, id=new_id()), dict(newer, id='x')))
        layers, errors = self.store.load()
        self.assertEqual([(l.name, len(l.edits)) for l in layers.values()], [('kyiv-fixes', 1), ('mine', 1)])
        errors = list(errors.values())
        self.assertEqual(len(errors), 2)
        self.assertIn('/earthng/edits/kyiv-fixes/edits.json: 2 edits left out (the first: unknown op at edit 2)', errors)
        self.assertIn('settings/earthng/edits/mine.json: 1 edit left out (the first: bad or repeated id at edit 2)',
                      errors)
        rows = {r.name: r for r in self.store.payload().values()}
        self.assertEqual((rows['kyiv-fixes'].count, rows['kyiv-fixes'].skipped, rows['kyiv-fixes'].error),
                         (1, 2, None))
        self.assertEqual(rows['kyiv-fixes'].skippedWhy, 'unknown op at edit 2')
        self.assertEqual(len(disk['/earthng/edits/kyiv-fixes/edits.json'].edits), 3, 'the file is not touched')
        # the store itself stays strict: it does not save into a layer it cannot read whole
        before = self.lua.globals().writes
        saved, why = self.store.apply(self.table({'put': [dict(good, id=new_id())]}))
        self.assertIsNone(saved)
        self.assertIn('bad or repeated id at edit 2', why)
        self.assertEqual(self.lua.globals().writes, before)
        # a document that is no layer at all is still an error of the whole layer
        disk['/earthng/edits/broken/edits.json'] = self.table({'schema': 'earthng-edits-v0', 'edits': []})
        layers, errors = self.store.load()
        self.assertEqual([l.name for l in layers.values()], ['kyiv-fixes', 'mine'])
        self.assertTrue(any('broken' in e and 'not an earthng-edits-v1 document' in e for e in errors.values()))

    def test_check_says_whether_a_change_would_be_saved_and_writes_nothing(self):
        good = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        before = self.lua.globals().writes
        self.assertTrue(self.store.check(self.table({'put': [good]})))
        ok, why = self.store.check(self.table({'put': [dict(good, op='melt')]}))
        self.assertIsNone(ok)
        self.assertIn('unknown op', why)
        self.assertEqual(self.lua.globals().writes, before)
        self.assertIsNone(self.lua.globals().disk['settings/earthng/edits/mine.json'])

    def test_sets_and_shared_layers_named_in_cyrillic_get_file_names_of_their_own(self):
        f = self.store.fileName
        self.assertEqual(f('Двір на Прилужній'), 'dvir_na_pryluzhnii')
        self.assertEqual(f('Сад 1'), 'sad_1')
        self.assertEqual(f('Yard 4/15'), 'yard_4_15', 'a Latin name as before')
        names = ['Двір', 'Сад', 'Двір 1', 'Сад 1', '中文', '日本', 'κήπος']
        files = [f(n) for n in names]
        self.assertTrue(all(files), files)
        self.assertEqual(len(set(files)), len(names), files)
        for name in files:
            self.assertRegex(name, r'^[a-z0-9][a-z0-9_-]*$')
        self.assertIsNone(f('///'))
        # two sets kept under Cyrillic names are two files, and both are listed
        item = {'kind': 'points', 'tags': {'natural': 'tree'}, 'pts': [[0, 0]]}
        for name in ('Двір', 'Сад'):
            self.assertIsInstance(self.store.saveSet(self.table({'name': name, 'items': [item]})), str)
        self.assertEqual(sorted(s.set.name for s in self.store.listSets().values()), ['Двір', 'Сад'])
        # a layer shared under such a name: a folder in Latin letters, the name as its title
        hide = {'id': new_id(), 'op': 'hide', 'target': self.building_target()}
        disk = self.lua.globals().disk
        disk['settings/earthng/edits/mine.json'] = self.table(self.doc(hide))
        folder = self.store.export('mine', 'Мій двір')
        self.assertEqual(folder, 'mods/unpacked/earthng_edits_mii_dvir/earthng/edits/mii_dvir/')
        self.assertEqual((disk[folder + 'edits.json'].layer, disk[folder + 'edits.json'].title), ('mii_dvir', 'Мій двір'))
        for bad in ('../x', 'a/b', 'a\\b', 'c:x', ''):
            self.assertIsNone(self.store.export('mine', bad)[0], bad)

    def test_a_style_packs_materials_file_is_not_read_as_a_pack(self):
        disk = self.lua.globals().disk
        disk['/earthng/styles/example.json'] = self.table({
            'schema': 'earthng-styles-v1', 'materials': 'example.materials.json',
            'presets': [{'id': 'p1', 'name': 'One', 'options': {'maxTrees': 0}}]})
        disk['/earthng/styles/example.materials.json'] = self.table({})
        disk['/earthng/styles/other.json'] = self.table({'schema': 'earthng-styles-v1', 'materials': 'othermats.json'})
        disk['/earthng/styles/othermats.json'] = self.table({})
        disk['/earthng/styles/stray.json'] = self.table({'hello': 1})
        got = self.store.loadStyles()
        errors = list(got.errors.values())
        self.assertEqual(errors, ['/earthng/styles/stray.json: not an earthng-styles-v1 document'],
                         'a materials file is not a pack; a stray file is still reported')
        self.assertEqual([p.id for p in got.presets.values()], ['p1'])

if __name__ == '__main__':
    unittest.main()
