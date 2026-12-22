"""The editing tool (edittool.lua) and its World Editor window (editor/earthngEdit.lua) on mocks:
picking, the edits a change makes, undo.

python -m unittest discover -s earthng -p test_edit_tool.py
"""
import unittest
from pathlib import Path

from test_edits import Base, geo, ring, new_id, LUA, ROOT


class ToolTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.lua.eval("require('ge/extensions/e2r/edittool')")
        self.lua.execute('toGeo = function(x, y) return 50 + y / 100000, 30 + x / 100000 end')

    def building(self):
        return self.table({'id': '100:0', 'kind': 'building', 'height': 9.0,
                           'tags': {'building': 'yes', 'building:levels': '3'}, 'rings': [ring(40, 40, 60, 60)]})

    def test_diff_set_and_unset(self):
        set_, unset = self.tool.diff(self.table({'a': '1', 'b': '2', 'c': '3'}),
                                     self.table({'a': '1', 'b': '5', 'c': '', 'd': '4'}))
        self.assertEqual(dict(set_), {'b': '5', 'd': '4'})
        self.assertEqual(list(unset.values()), ['c'])
        self.assertEqual(self.tool.diff(self.table({'a': '1'}), self.table({'a': '1'})), (None, None))

    def test_tag_edit_is_valid_and_one_per_feature(self):
        doc = self.table({'schema': 'earthng-edits-v1', 'edits': []})
        f = self.building()
        put, old = self.tool.tagEdit(doc, 'buildings', f, self.table({'building': 'yes', 'building:levels': '9'}),
                                     self.lua.globals().toGeo)[:2]
        self.assertIsNone(old)
        self.assertEqual(put.set['building:levels'], '9')
        self.assertEqual(put.target.id, '100:0')
        doc.edits[1] = put
        self.assertIsNotNone(self.edits.validate(doc)[0])
        # a second change of the same building goes into the same edit, on top of the first
        shown = self.table({'building': 'yes', 'building:levels': '9'})
        f.tags = shown
        put2, old2 = self.tool.tagEdit(doc, 'buildings', f, self.table({'building': 'house', 'building:levels': '9'}),
                                       self.lua.globals().toGeo)[:2]
        self.assertEqual(put2.id, put.id)
        self.assertEqual(dict(put2.set), {'building': 'house', 'building:levels': '9'})

    def test_a_road_is_targeted_by_its_nodes_and_ends(self):
        road = self.table({'id': '7', 'width': 6, 'tags': {'highway': 'residential'}, 'nodes': ['1', '2'],
                           'points': [[0, 0, 10], [100, 0, 10]]})
        t = self.edits.targetOf('roads', road, self.lua.globals().toGeo)
        self.assertIsNone(t.id)
        self.assertEqual(list(t.nodes.values()), ['1', '2'])
        self.assertAlmostEqual(t.ends[2][2], 30.001, places=6)

    def test_pick_order_and_inside(self):
        cells = self.cells()
        hits = self.edits.pick(cells, 50, 50, 4)
        self.assertEqual([(h.kind, h.feature.id) for h in hits.values()], [('buildings', '100:0')])
        hits = self.edits.pick(cells, 50, 1, 4)
        self.assertEqual(hits[1].kind, 'roads')
        hits = self.edits.pick(cells, 150, 150, 4)
        self.assertEqual(hits[1].kind, 'areas')

    def test_outline_of_a_road_has_both_edges(self):
        road = self.table({'id': '7', 'width': 6, 'points': [[0, 0, 10], [100, 0, 10]]})
        lines = self.tool.outline('roads', road)
        self.assertEqual(len(lines), 2)
        self.assertAlmostEqual(lines[1][1][2], 3)
        self.assertAlmostEqual(lines[2][1][2], -3)

    def test_handles_of_a_ring_a_road_and_a_point(self):
        hs, closed = self.tool.handlesOf('buildings', self.building())
        self.assertTrue(closed)
        self.assertEqual(len(hs), 4, 'the closing point is not a handle')
        road = self.table({'id': '7', 'width': 6, 'tags': {}, 'nodes': ['1', '2'],
                           'points': [[0, 0, 10], [50, 5, 10], [100, 0, 10]]})
        hs, closed = self.tool.handlesOf('roads', road)
        self.assertFalse(closed)
        self.assertTrue(hs[1].fixed and hs[3].fixed and not hs[2].fixed)
        self.assertIsNone(self.tool.handleMoved(hs, 1, 5, 5, 10)[0], "a road's end stays")
        moved = self.tool.handleMoved(hs, 2, 50, 20, 10)
        self.assertEqual(moved[2][2], 20)
        self.assertEqual(hs[2][2], 5, 'the handles given are not changed')
        self.assertIsNone(self.tool.handleRemoved(hs, 1, False)[0])
        self.assertEqual(len(self.tool.handleRemoved(hs, 2, False)), 2)
        two = self.tool.handleRemoved(hs, 2, False)
        self.assertIsNone(self.tool.handleRemoved(two, 1, False)[0], 'a line keeps two points')

    def test_a_road_end_dragged_moves_its_junction(self):
        road = self.table({'id': '7', 'width': 6, 'tags': {}, 'nodes': ['1', '2'],
                           'points': [[0, 0, 10], [50, 5, 10], [100, 0, 10]]})
        hs = self.tool.handlesOf('roads', road)[0]
        doc = self.table({'schema': 'earthng-edits-v1', 'edits': []})
        put, old = self.tool.nodeEdit(doc, road, hs, 3, 100, 10, self.lua.globals().toGeo)
        self.assertIsNone(old)
        self.assertEqual((put.op, put.node), ('node', '2'))
        doc.edits[1] = put
        self.assertIsNotNone(self.edits.validate(doc)[0])
        again, old = self.tool.nodeEdit(doc, road, hs, 3, 100, 20, self.lua.globals().toGeo)
        self.assertEqual((again.id, old.id), (put.id, put.id), 'one edit per junction, from where it was')
        self.assertEqual(list(again.at.values()), list(put.at.values()))
        self.assertIsNone(self.tool.nodeEdit(doc, road, hs, 2, 0, 0, self.lua.globals().toGeo)[0], 'a middle point is not a junction')
        self.assertIsNone(self.tool.nodeEdit(doc, road, hs, 3, 300, 0, self.lua.globals().toGeo)[0], 'at most 60 m')
        self.assertEqual(self.tool.describe(put), 'Junction moved')

    def test_drawn_features_kept_as_a_set_and_placed_again_turned(self):
        g = self.lua.globals()
        self.lua.execute('project = function(lat, lon) return (lon - 30) * 100000, (lat - 50) * 100000 end')
        d = self.tool.DRAW
        house = next(c for c in d.values() if c[3] == 'buildings')
        a = self.tool.addEdit(house, self.table([[0, 0], [10, 0], [10, 10], [0, 10]]), g.toGeo)
        doc = self.table({'schema': 'earthng-edits-v1', 'edits': [a]})
        hits = [{'kind': 'buildings', 'feature': {'tags': {'e2r:edit': a.id}}}, {'kind': 'roads', 'feature': {'tags': {}}}]
        set_, skipped = self.tool.makeSet(doc, self.table(hits), 'Hut', g.project)
        self.assertEqual((set_.name, skipped), ('Hut', 1), 'what the pack drew is left out')
        self.assertAlmostEqual(set_['items'][1].pts[1][1], -5, places=2, msg='metres from the middle')
        self.assertIsNone(set_['items'][1].tags['e2r:edit'])
        self.assertIsNotNone(self.edits.checkSet(set_))
        puts = self.tool.placeSet(set_, 1000, 2000, 90, g.toGeo)
        self.assertEqual(len(puts), 1)
        e = puts[1]
        self.assertNotEqual(e.id, a.id)
        x, y = g.project(e.ring[1][1], e.ring[1][2])
        self.assertAlmostEqual(x, 1005, places=1, msg='(-5, -5) turned 90 degrees')
        self.assertAlmostEqual(y, 1995, places=1)
        doc.edits[2] = e
        self.assertIsNotNone(self.edits.validate(doc)[0])
        far = self.table({'name': 'x', 'items': [{'kind': 'points', 'tags': {'a': 'b'}, 'pts': [[900, 0]]}]})
        self.assertIsNone(self.edits.checkSet(far)[0], 'at most 500 m from the middle')
        self.assertIsNone(self.tool.makeSet(self.table({'edits': []}), self.table(hits), 'x', g.project)[0])

    def test_a_filter_typed_as_words_and_a_rule_from_a_preset(self):
        w = self.tool.whereOf('building=* roof:shape= amenity=school')
        self.assertEqual(dict(w), {'building': '*', 'roof:shape': '!', 'amenity': 'school'})
        self.assertIsNone(self.tool.whereOf('  '))
        preset = self.table({'name': 'Brick', 'tags': {'buildings': {'building:material': 'brick'}}})
        puts = self.tool.ruleEdits(preset, w, True)
        self.assertEqual((len(puts), puts[1].op, puts[1].kind, puts[1].force), (1, 'rule', 'buildings', True))
        self.assertIsNone(self.tool.ruleEdits(preset, None)[0])
        self.assertEqual(self.tool.describe(puts[1]), 'Rule: Brick')

    def test_handle_under_a_ray_and_a_new_point_on_an_edge(self):
        hs = self.tool.handlesOf('buildings', self.building())[0]
        cam = self.table([40, 40, 110])
        self.assertEqual(self.tool.handleUnder(hs, cam, self.table([0, 0, -1])), 1)
        self.assertIsNone(self.tool.handleUnder(hs, cam, self.table([1, 0, 0])))
        k, p = self.tool.segmentNear(hs, True, 50, 41, 3)
        self.assertEqual(k, 1)
        self.assertAlmostEqual(p[2], 40)
        added = self.tool.handleAdded(hs, k, p)
        self.assertEqual(len(added), 5)
        self.assertAlmostEqual(added[2][1], 50)
        k, _ = self.tool.segmentNear(hs, True, 40, 50, 3)
        self.assertEqual(k, 4, 'the closing edge of a ring counts')
        self.assertIsNone(self.tool.segmentNear(hs, True, 50, 50, 3)[0])

    def test_turn_a_building_and_refuse_to_turn_a_road(self):
        pts = self.tool.rotated('buildings', self.building(), 90)
        self.assertAlmostEqual(pts[1][1], 60, places=6)
        self.assertAlmostEqual(pts[1][2], 40, places=6)
        road = self.table({'id': '7', 'width': 6, 'tags': {}, 'points': [[0, 0, 10], [100, 0, 10]]})
        self.assertIsNone(self.tool.rotated('roads', road, 90)[0])

    def test_look_copy_ready_sets_and_levels(self):
        look = self.tool.lookOf('buildings', self.table({'building': 'house', 'roof:shape': 'hipped', 'name': 'X'}))
        self.assertEqual(dict(look), {'building': 'house', 'roof:shape': 'hipped'})
        now = self.tool.withLook('buildings', self.table({'building': 'yes', 'building:levels': '3', 'name': 'Y'}), look)
        self.assertEqual(dict(now), {'building': 'house', 'roof:shape': 'hipped', 'name': 'Y'})
        found = [c.id for c in self.tool.findChoices('buildings', 'панель').values()]
        self.assertEqual(found, ['panel9'])
        found = [c.id for c in self.tool.findChoices('roads', '', self.table(['track'])).values()]
        self.assertEqual(found[0], 'track', 'the recent set first')
        self.assertEqual(list(self.tool.remember(self.table(['a', 'b']), 'b').values()), ['b', 'a'])
        self.assertEqual(self.tool.levelsBy(self.table({}), 9, 1), '4')
        self.assertEqual(self.tool.levelsBy(self.table({'building:levels': '1'}), 3, -1), '1')

    def test_a_brush_stroke_becomes_one_raster_edit(self):
        stroke = self.tool.newStroke(5)
        self.lua.execute('flat = function() return 10 end')
        flat = self.lua.globals().flat
        n = self.tool.dab(stroke, 'raise', 50, 50, 10, .5, 1, flat)
        self.assertGreater(n, 0)
        self.tool.dab(stroke, 'raise', 55, 50, 10, .5, 1, flat)
        e = self.tool.strokeEdit(stroke, self.lua.globals().toGeo)
        self.assertEqual(e.mode, 'raster')
        self.assertTrue(self.edits.check.ground(e))
        self.assertEqual(max(e.dz.values()), 200, 'two full dabs: 2 m in cm')
        self.assertEqual(e.dz[1], 0, 'a ring of zero round the change')
        flatten = self.tool.newStroke(5)
        self.lua.execute('slope = function(x, y) return x / 10 end')
        self.tool.dab(flatten, 'flatten', 50, 50, 10, 0, 1, self.lua.globals().slope)
        c = flatten.cells['11_10']
        self.assertAlmostEqual(c.z + c.dz, 5, places=6, msg='flattened to the height where it began')
        self.assertIsNone(self.tool.strokeEdit(self.tool.newStroke(5), self.lua.globals().toGeo)[0])

    def test_grade_clear_wheel_and_the_osm_link(self):
        g = self.lua.globals().toGeo
        e = self.tool.gradeEdit(self.table([0, 0]), self.table([100, 0]), self.table([10, 12]), 8, 6, g)
        self.assertEqual(e.mode, 'grade')
        self.assertTrue(self.edits.check.ground(e))
        self.assertIsNone(self.tool.gradeEdit(self.table([0, 0]), self.table([1, 0]), self.table([10, 12]), 8, 6, g)[0])
        c = self.tool.clearEdit(self.table([[0, 0], [50, 0], [50, 50]]), self.table({'trees': True, 'props': True}), g)
        self.assertEqual(list(c.clear.values()), ['trees', 'props'])
        self.assertTrue(self.edits.check.zone(c))
        self.assertIsNone(self.tool.clearEdit(self.table([[0, 0], [50, 0], [50, 50]]), self.table({}), g)[0])
        road = self.table({'id': '7', 'width': 6, 'tags': {'highway': 'residential'}, 'points': [[0, 0, 0], [9, 0, 0]]})
        self.assertEqual(self.tool.wheeled('roads', road, None, 1, True, False).width, '6.5')
        self.assertEqual(self.tool.wheeled('roads', road, None, 1, False, True).highway, 'unclassified')
        self.assertEqual(self.tool.wheeled('roads', road, None, -1, False, True).highway, 'living_street')
        self.assertIsNone(self.tool.wheeled('roads', road, None, 1, False, False))
        b = self.building()
        self.assertEqual(self.tool.wheeled('buildings', b, None, 1, True, False)['building:levels'], '4')
        self.assertEqual(self.tool.wheeled('buildings', b, None, 1, False, True)['roof:shape'], 'gabled')
        self.assertEqual(self.tool.osmUrl(50.45, 30.52), 'https://www.openstreetmap.org/edit?editor=id#map=19/50.450000/30.520000')

    def test_uuid_shape(self):
        ids = {self.tool.uuid() for _ in range(50)}
        self.assertEqual(len(ids), 50)
        self.assertTrue(all(self.edits.uuid(i) for i in ids))


    # --- the review before 1.3 (13.12) ---------------------------------------------------------

    def gline(self, *pts):
        return [list(geo(x, y)) for x, y in pts]

    def frame(self, line):
        project = self.lua.globals().project
        return [tuple(round(v, 3) for v in project(p[1], p[2])) for p in line.values()]

    def road_add(self, line, tags=None, **more):
        e = {'id': new_id(), 'op': 'add', 'kind': 'roads', 'tags': tags or {'highway': 'residential'},
             'line': self.gline(*line)}
        e.update(more)
        return e

    def test_a_drawn_feature_is_named_as_what_was_drawn(self):
        g = self.lua.globals().toGeo
        for d in self.tool.DRAW.values():
            if d[1] == 'model':
                continue
            pts = [[300, 300, 10]] if d[4] == 'pos' else [[300, 300, 10], [340, 300, 10], [340, 340, 10]]
            e = self.tool.addEdit(d, self.table(pts), g)
            self.assertEqual(self.lua.eval('type')(e), 'table', d[1])
            self.assertEqual(self.tool.describe(e), 'New ' + d[2].lower(), d[1])
            self.assertIsNotNone(self.edits.validate(self.table(self.doc(self.plain(e))))[0], d[1])
        names = {d[1]: d[2] for d in self.tool.DRAW.values()}
        self.assertEqual((names['river'], names['bridge'], names['tunnel']), ('River', 'Bridge', 'Tunnel'))
        # a dirt track is a line, as the pack keeps them; one drawn as a road before 13.12 is named too
        track = [d for d in self.tool.DRAW.values() if d[1] == 'track'][0]
        self.assertEqual(track[3], 'lines')
        old = self.table({'id': new_id(), 'op': 'add', 'kind': 'roads', 'tags': {'highway': 'track', 'surface': 'dirt'}})
        self.assertEqual(self.tool.describe(old), 'New dirt track')

    def test_brush_strokes_and_rules_are_among_the_edits_here(self):
        raster = {'id': new_id(), 'op': 'ground', 'mode': 'raster', 'origin': list(geo(200, 200)), 'step': 5,
                  'nx': 21, 'ny': 21, 'dz': [0] * 441}
        rule = {'id': new_id(), 'op': 'rule', 'kind': 'buildings', 'where': {'building': '*'},
                'tags': {'roof:shape': 'gabled'}}
        far = dict(raster, id=new_id(), origin=list(geo(900, 900)))
        doc = self.table(self.doc(raster, rule, far))
        project = self.lua.globals().project
        self.assertEqual([e.id for e in self.tool.near(doc, 250, 250, 60, project).values()], [raster['id'], rule['id']])
        self.assertEqual([e.id for e in self.tool.near(doc, 359, 250, 60, project).values()], [raster['id'], rule['id']],
                         '59 m off the edge of its grid')
        self.assertEqual([e.id for e in self.tool.near(doc, 362, 250, 60, project).values()], [rule['id']])

    def test_a_piece_of_a_road_drawn_again_is_the_whole_road_with_the_piece_changed(self):
        g = self.lua.globals().toGeo
        # a road of the pack cut by a driveway's tee: the piece from the tee to node 2
        drive = self.road_add([(30, 60), (30, 0)], {'highway': 'service'},
                              tees=[{'nodes': ['1', '2'], 'at': list(geo(30, 0)), 'end': 'b'}])
        out, _ = self.apply(self.prepare(self.doc(drive)), self.cells())
        piece = [h.feature for h in self.edits.pick(out, 70, 0, 2).values() if h.kind == 'roads'][0]
        self.assertEqual([round(v, 3) for v in piece.points[1].values()][:2], [30, 0])
        doc = self.table(self.doc(drive))
        put = self.tool.shapeEdit(doc, 'roads', piece, self.table([[30, 0, 10], [60, 15, 10], [100, 0, 10]]), g)[0]
        self.assertEqual((put.op, list(put.target.nodes.values())), ('shape', ['1', '2']))
        self.assertEqual(self.frame(put.line), [(0, 0), (30, 0), (60, 15), (100, 0)])
        out, stats = self.apply(self.prepare(self.doc(drive, self.plain(put))), self.cells())
        self.assertEqual((stats.found, len(stats.missed)), (1, 0))
        # a street of the player's own cut by a driveway: its north piece drawn again
        street = self.road_add([(300, 300), (300, 400)])
        way = self.road_add([(360, 350), (300, 350)], {'highway': 'service'},
                            tees=[{'nodes': ['e:' + street['id'] + ':a', 'e:' + street['id'] + ':b'],
                                   'at': list(geo(300, 350)), 'end': 'b'}])
        out, _ = self.apply(self.prepare(self.doc(street, way)), self.cells())
        north = [h.feature for h in self.edits.pick(out, 300, 380, 2).values() if h.kind == 'roads'][0]
        self.assertEqual([round(v, 3) for v in north.points[1].values()][:2], [300, 350], 'the piece from the joint')
        doc = self.table(self.doc(street, way))
        put, old = self.tool.shapeEdit(doc, 'roads', north, self.table([[300, 350, 10], [310, 375, 10], [300, 400, 10]]), g)[:2]
        self.assertEqual((put.op, put.id, old.id), ('add', street['id'], street['id']))
        line = self.frame(put.line)
        self.assertEqual((line[0], line[-3:]), ((300, 300), [(300, 350), (310, 375), (300, 400)]),
                         'the south piece is still there')
        self.assertTrue(all(x == 300 and y < 350 for x, y in line[:-3]), line)

    def test_a_drawn_road_reshaped_keeps_the_ends_that_did_not_move(self):
        g = self.lua.globals().toGeo
        own = self.road_add([(100, 0), (100, 40), (48, 40), (48, 0)], ends={'a': '2'},
                            tees=[{'nodes': ['1', '2'], 'at': list(geo(48, 0)), 'end': 'b'}])
        doc = self.table(self.doc(own))
        f = self.table({'id': 'e:' + own['id'], 'width': 6, 'tags': {'highway': 'residential', 'e2r:edit': own['id']},
                        'nodes': ['2', 'e:' + own['id'] + ':b'],
                        'points': [[100, 0, 10], [100, 40, 10], [48, 40, 10], [48, 0, 10]]})
        put = self.tool.shapeEdit(doc, 'roads', f, self.table([[100, 0, 10], [100, 60, 10], [48, 60, 10], [48, 0, 10]]), g)[0]
        self.assertEqual((put.ends.a, len(put.tees), put.tees[1]['end']), ('2', 1, 'b'),
                         'a point moved in its middle: still joined at both ends')
        self.assertIsNotNone(self.edits.validate(self.table(self.doc(self.plain(put))))[0])
        # an end drawn elsewhere lets go of its junction; the other end keeps its tee
        put = self.tool.shapeEdit(doc, 'roads', f, self.table([[130, 20, 10], [100, 60, 10], [48, 60, 10], [48, 0, 10]]), g)[0]
        self.assertEqual((put.ends, len(put.tees)), (None, 1))
        # the end of a road the player drew dragged onto a junction: it joins it there
        handles = self.tool.handlesOf('roads', f)[0]
        snap = self.table({1: 0, 2: 0, 3: 10, 'node': '1'})
        put, old, why, name = self.tool.endEdit(doc, f, handles, 4, 2, 1, 10, g, snap)
        self.assertEqual((name, put.op, put.ends.a, put.ends.b, put.tees), ('move road end', 'add', '2', '1', None))
        self.assertEqual(self.frame(put.line)[-1], (0, 0))
        # dragged over open ground: its end goes there and joins nothing
        put, old, why, name = self.tool.endEdit(doc, f, handles, 4, 60, -20, 10, g, None)
        self.assertEqual((put.ends.a, put.tees, self.frame(put.line)[-1]), ('2', None, (60, -20)))
        # its other end is a junction of the map: that moves, as for a road of the pack
        put, old, why, name = self.tool.endEdit(doc, f, handles, 1, 105, 5, 10, g, None)
        self.assertEqual((name, put.op, put.node), ('move junction', 'node', '2'))
        # the joint a drawn road made on a road of the pack is that road's end, not a junction
        piece = self.table({'id': '7:x:1a', 'width': 6, 'tags': {'highway': 'residential'},
                            'nodes': ['1', 'e:' + own['id'] + ':b'], 'points': [[0, 0, 10], [48, 0, 10]]})
        got = self.tool.endEdit(doc, piece, self.tool.handlesOf('roads', piece)[0], 2, 50, 5, 10, g, None)
        self.assertIsNone(got[0])
        self.assertIn('road you drew', got[2])

    def test_a_part_of_an_area_is_its_own_target_for_a_new_shape(self):
        a = {'kind': 'areas', 'id': '500:0', 'at': list(geo(100, 150)), 'box': [50.0, 30.0, 50.01, 30.01]}
        self.assertTrue(self.tool.sameTarget(self.table(a), self.table(dict(a))))
        self.assertFalse(self.tool.sameTarget(self.table(a), self.table(dict(a, at=list(geo(1100, 150))))),
                         'the same number in the next cell is another part')
        whole = dict(a, id='500')
        self.assertTrue(self.tool.sameTarget(self.table(whole), self.table(dict(whole, at=list(geo(1100, 150))))))

class WindowTests(Base):
    """earthngEdit.lua with the game mocked: a click picks, Apply writes, undo restores."""

    def setUp(self):
        super().setUp()
        self.lua.execute('''
          disk = {}; rebuilt = 0; history = {}
          FS = {fileExists = function(_, path) return disk[path] ~= nil end,
                findFiles = function(_, dir)
                  local out = {}
                  for path in pairs(disk) do if path:sub(1, #dir) == dir then out[#out + 1] = path end end
                  return out
                end, directoryCreate = function() return true end}
          jsonReadFile = function(path) return disk[path] end
          jsonWriteFile = function(path, data, pretty, precision, atomic) disk[path] = data; return true end
          getCurrentLevelIdentifier = function() return 'e2r_world' end
          extensions = {e2r_world = {editsChanged = function() rebuilt = rebuilt + 1; return 1 end}}
          editor = {history = {commitAction = function(self, name, data, undo, redo)
            history[#history + 1] = {name = name, undo = undo, redo = redo}; redo() end}}
        ''')
        self.lua.globals().pickCells = self.cells()
        self.lua.execute('''
          local edits = require('ge/extensions/e2r/edits')
          local store = require('ge/extensions/e2r/editstore')
          package.loaded['ge/extensions/e2r/native'] = {
            toGeo = function(x, y) return 50 + y / 100000, 30 + x / 100000 end,
            localPoint = function(lat, lon) return (lon - 30) * 100000, (lat - 50) * 100000 end,
            status = function() return {stream = {}} end,
            featuresAt = function(x, y, r)
              -- the cells as the game would read them: the player's layer applied
              local layers = store.load()
              local prepared = edits.prepare(layers, project)
              local list = edits.forRect(prepared, {x - 100, y - 100, x + 100, y + 100})
              local cells = list and edits.apply(pickCells, list, {0, 0, 500, 500}) or pickCells
              return edits.pick(cells, x, y, r)
            end,
            featuresIn = function(rect)
              local layers = store.load()
              local prepared = edits.prepare(layers, project)
              local list = edits.forRect(prepared, rect)
              local cells = list and edits.apply(pickCells, list, {0, 0, 500, 500}) or pickCells
              return edits.within(cells, rect)
            end}
        ''')
        self.window = self.lua.execute((LUA / 'ge/extensions/editor/earthngEdit.lua').read_text(encoding='utf8'))
        self.tool = self.lua.eval("require('ge/extensions/e2r/edittool')")

    def mine(self):
        return self.lua.globals().disk['settings/earthng/edits/mine.json']

    def test_drag_a_handle_add_and_remove_points_and_turn(self):
        w = self.window
        w.pickAt(50, 50, 10)
        self.assertEqual(len(w.state.handles), 4)
        w.moveHandle(1, 35, 35, 10)
        self.assertEqual(self.mine().edits[1].op, 'shape')
        w.pickAt(50, 50, 10)
        self.assertAlmostEqual(w.state.handles[1][1], 35, places=3, msg='the building is drawn with the new corner')
        self.assertTrue(w.insertHandle(50, 41))
        self.assertEqual(len(w.state.handles), 5)
        w.removeHandle(2)
        self.assertEqual(len(w.state.handles), 4)
        self.assertEqual(len(self.mine().edits), 1, 'one shape edit per feature')
        w.turn(90)
        self.assertEqual(len(self.mine().edits), 1)

    def test_levels_variant_copy_and_paste_a_look(self):
        w = self.window
        w.pickAt(50, 50, 10)
        w.levels(2)
        self.assertEqual(self.mine().edits[1].set['building:levels'], '5')
        w.copyLook()
        w.pickAt(150, 50, 10)
        self.assertEqual(w.chosen().feature.id, '101:0')
        w.pasteLook()
        edits = self.mine().edits
        self.assertEqual(len(edits), 2)
        self.assertEqual(edits[2].set['building:levels'], '5')

    def test_a_box_selection_takes_one_undo_for_every_change(self):
        w = self.window
        sel = w.selectBox(0, 0, 200, 90, 'buildings')
        self.assertEqual(len(sel), 2)
        history = self.lua.globals().history
        before = len(history)
        choice = self.tool.CHOICES[3]
        w.applyChoice(choice)
        self.assertEqual(len(history), before + 1, 'one action')
        self.assertEqual(len(self.mine().edits), 2)
        history[len(history)].undo()
        self.assertEqual(len(self.mine().edits), 0)
        w.selectBox(0, 0, 200, 90, 'buildings')
        self.assertEqual(w.hideSelection(), 2)

    def test_a_brush_stroke_is_saved_as_one_ground_edit(self):
        w = self.window
        self.lua.execute('flat = function() return 10 end')
        w.brushBegin()
        w.state.brush.mode = 1
        w.brushDab(250, 250, 0.5, self.lua.globals().flat)
        w.brushDab(255, 250, 0.5, self.lua.globals().flat)
        e = w.brushEnd()
        self.assertEqual(e.mode, 'raster')
        self.assertEqual(self.mine().edits[1].mode, 'raster')

    def test_changes_wait_for_the_debounce_or_the_hold_in_a_frame_loop(self):
        w = self.window
        w.state.framed = True
        self.assertTrue(w.state.hold, 'changes are collected from the start')
        w.state.hold = False
        w.pickAt(50, 50, 10)
        rebuilt = self.lua.globals().rebuilt
        w.levels(1)
        self.assertEqual(self.lua.globals().rebuilt, rebuilt, 'not at once')
        self.assertIsNotNone(w.state.rebuildAt)
        w.state.hold = True
        w.state.rebuildAt = None
        w.levels(1)
        self.assertIsNone(w.state.rebuildAt, 'held')
        self.assertEqual(w.state.pending, 2)
        w.flush()
        self.assertEqual(self.lua.globals().rebuilt, rebuilt + 1, 'both in one rebuild')

    def test_collected_changes_stand_as_outlines_until_their_tiles_are_built(self):
        # (9.12, the user: see a change at once, collect the changes, build them with one button)
        w = self.window
        self.lua.execute('''
          staged, left = 0, 2
          package.loaded['ge/extensions/e2r/native'].stageEdits = function() staged = staged + 1; return true end
          extensions.e2r_world.editsBuilding = function() return left, 2 end
        ''')
        g = self.lua.globals()
        w.state.framed = True
        w.pickAt(50, 50, 10)
        rebuilt = g.rebuilt
        w.levels(1)
        w.levels(1)
        # nothing is built, the game has read both, and the second was made from the first
        self.assertEqual(g.rebuilt, rebuilt)
        self.assertIsNone(w.state.rebuildAt)
        self.assertEqual(g.staged, 2)
        self.assertEqual(self.mine().edits[1].set['building:levels'], '5')
        self.assertEqual(w.state.pending, 2)
        # one edit, one outline, waiting: the box of the building it changes
        self.assertEqual(w.stagedCount(), 1)
        st = list(w.state.staged.values())[0]
        self.assertEqual(st.state, 'waiting')
        self.assertTrue(st.parts[1].closed)
        self.assertGreaterEqual(len(st.parts[1].pts), 4)
        # the build: the outline stays, as building, until the world says the tiles stand
        self.assertTrue(w.key('build'))
        self.assertEqual(g.rebuilt, rebuilt + 1)
        self.assertEqual(w.state.pending, 0)
        self.assertEqual(list(w.state.staged.values())[0].state, 'building')
        w.stagedStep()
        self.assertEqual(w.stagedCount(), 1)
        self.assertEqual(w.state.building.left, 2)
        g.left = 0
        w.stagedStep()
        self.assertEqual(w.stagedCount(), 0)
        self.assertIsNone(w.state.building)
        # undo: the edit as it was before waits again; undone to nothing, it is an outline of what
        # goes until its tile is built without it
        g.history[len(g.history)].undo()
        self.assertEqual(w.stagedCount(), 1)
        self.assertEqual(self.mine().edits[1].set['building:levels'], '4')
        self.assertIsNone(list(w.state.staged.values())[0].removed)
        g.history[len(g.history) - 1].undo()
        self.assertEqual(w.stagedCount(), 1)
        self.assertTrue(list(w.state.staged.values())[0].removed)

    def test_the_outline_of_a_drawn_shape_and_none_for_a_rule(self):
        w = self.window
        lat, lon = 50.001, 30.001
        ring = [[lat, lon], [lat + .0002, lon], [lat + .0002, lon + .0002], [lat, lon + .0002]]
        parts = w.stagedParts(self.table({'id': 'x', 'op': 'add', 'kind': 'buildings', 'tags': self.table({'building': 'yes'}),
                                          'ring': self.table([self.table(p) for p in ring])}),
                              lambda x, y: 7)
        self.assertEqual(len(parts[1].pts), 4)
        self.assertTrue(parts[1].closed)
        self.assertEqual(parts[1].pts[1][3], 7)
        self.assertAlmostEqual(parts[1].pts[1][1], 100, places=3)
        rule = self.table({'id': 'r', 'op': 'rule', 'kind': 'buildings', 'where': self.table({}), 'tags': self.table({'a': 'b'})})
        self.assertIsNone(w.stagedParts(rule, None))

    def test_level_a_road_and_clear_here_from_the_window(self):
        w = self.window
        w.key('mode1')
        w.state.mode = 'grade'
        w.modes.grade.click(0, 0, 10)
        w.modes.grade.click(100, 0, 14)
        e = w.saveGrade()
        self.assertEqual(list(e.levels.values()), [10, 14])
        w.state.mode = 'clear'
        for p in ((0, 0), (90, 0), (90, 90)):
            w.modes.clear.click(p[0], p[1], 10)
        c = w.saveClear()
        self.assertEqual(sorted(c.clear.values()), ['props', 'trees'])
        self.assertEqual(len(self.mine().edits), 2)

    def test_the_wheel_widens_the_chosen_road(self):
        w = self.window
        w.pickAt(50, 1, 10)
        self.assertEqual(w.chosen().kind, 'roads')
        self.assertTrue(w.wheel(1, True, False))
        self.assertEqual(self.mine().edits[1].set['width'], '6.5')
        self.assertFalse(w.wheel(1, False, False))

    def test_edit_this_place_in_the_game_has_its_own_undo_and_leaves_on_esc(self):
        self.lua.execute('''
          camera = 'game'; maps = {}
          commands = {isFreeCamera = function() return camera == 'free' end,
                      setFreeCamera = function() camera = 'free' end, setGameCamera = function() camera = 'game' end}
          -- (ge_utils.lua passes on what the engine's push and pop answer: nothing)
          pushActionMapHighestPriority = function(name) maps[#maps + 1] = name end
          popActionMap = function(name) maps[#maps] = nil end
        ''')
        play = self.lua.eval("require('ge/extensions/e2r/editplay')")
        w = self.window
        self.assertTrue(play.start())
        g = self.lua.globals()
        self.assertEqual((g.camera, g.maps[1]), ('free', 'EarthNGEdit'))
        before = len(g.history)
        w.pickAt(50, 50, 10)
        w.levels(1)
        self.assertEqual(len(g.history), before, "the editor's history is not the game's")
        self.assertEqual(self.mine().edits[1].set['building:levels'], '4')
        w.key('undo')
        self.assertEqual(len(self.mine().edits), 0)
        w.key('redo')
        self.assertEqual(len(self.mine().edits), 1)
        w.key('cancel')
        self.assertTrue(play.isOn(), 'the first Esc lets go of the chosen building')
        w.key('cancel')
        self.assertFalse(play.isOn())
        self.assertEqual(g.camera, 'game')
        self.assertEqual(len(g.maps), 0, "Esc is the pause menu's again (issue #73)")

    def test_keys(self):
        w = self.window
        self.assertTrue(w.key('mode3'))
        self.assertEqual(w.state.mode, 'ground')
        w.state.ring = self.table([[0, 0, 0]])
        w.key('cancel')
        self.assertEqual(len(w.state.ring), 0)
        w.key('mode1')
        w.pickAt(50, 50, 10)
        w.key('levelsUp')
        self.assertEqual(self.mine().edits[1].set['building:levels'], '4')
        r = w.state.brush.radius
        w.key('brushBigger')
        self.assertGreater(w.state.brush.radius, r)
        self.assertFalse(w.key('nothing'))

    def test_pick_change_apply_undo_redo(self):
        w = self.window
        hits = w.pickAt(50, 50, 10)
        self.assertEqual(hits[1].feature.id, '100:0')
        w.state.tags['building:levels'] = '12'
        w.applyTags()
        doc = self.mine()
        self.assertEqual(len(doc.edits), 1)
        self.assertEqual(doc.edits[1].set['building:levels'], '12')
        self.assertEqual(self.lua.globals().rebuilt, 1)
        # the window reads the point again: the building is shown edited
        self.assertEqual(w.state.hits[1].feature.height, 36)
        history = self.lua.globals().history
        history[1].undo()
        self.assertEqual(len(self.mine().edits), 0)
        history[1].redo()
        self.assertEqual(len(self.mine().edits), 1)

    def test_hide_then_remove_the_edit(self):
        w = self.window
        w.pickAt(50, 50, 10)
        w.hide()
        self.assertEqual(self.mine().edits[1].op, 'hide')
        self.assertNotIn('100:0', [h.feature.id for h in w.state.hits.values()], 'the hidden building is gone')
        w.removeEdit(self.mine().edits[1])
        self.assertEqual(len(self.mine().edits), 0)

    def test_zone_drawn_by_clicks_and_saved_with_a_preset(self):
        w = self.window
        w.state.mode = 'zone'
        for x, y in ((0, 0), (120, 0), (120, 120), (0, 120)):
            w.modes.zone.click(x, y, 10)
        w.state.preset = 2   # panel blocks
        w.saveZone()
        e = self.mine().edits[1]
        self.assertEqual(e.op, 'zone')
        self.assertEqual(e.tags.buildings['building:material'], 'panel')
        self.assertEqual(len(w.state.ring), 0)
        self.assertIsNotNone(self.edits.validate(self.mine())[0])
        # the inspector shows the building inside with the zone's tags
        hits = w.pickAt(50, 50, 10)
        self.assertEqual(hits[1].feature.tags['building:material'], 'panel')


    def test_ground_drawn_by_clicks_levels_to_the_points_mean_and_lifts_the_building(self):
        w = self.window
        w.state.mode = 'ground'
        for x, y, z in ((20, 20, 12), (80, 20, 14), (80, 80, 14), (20, 80, 12)):
            w.modes.ground.click(x, y, z)
        w.state.ground.mode = 1   # level
        w.saveGround()
        e = self.mine().edits[1]
        self.assertEqual((e.op, e.mode, e.level, e.falloff), ('ground', 'flat', 13, 10))
        self.assertIsNotNone(self.edits.validate(self.mine())[0])
        hits = w.pickAt(50, 50, 10)
        self.assertAlmostEqual(hits[1].feature.rings[1][1][3], 13, places=3)
        self.assertEqual(self.lua.eval("require('ge/extensions/e2r/edittool')").describe(e), 'Ground: level to 13.0 m')

    def test_a_small_patch_of_ground_takes_the_fine_lattice_by_itself(self):
        """A 30 m yard is smaller than a cell of the open land's lattice: it is fine unless the
        player said otherwise; a wide field is not."""
        w = self.window
        w.state.mode = 'ground'
        def patch(size, fine=None):
            for x, y in ((100, 100), (100 + size, 100), (100 + size, 100 + size), (100, 100 + size)):
                w.modes.ground.click(x, y, 12)
            w.state.ground.mode = 1
            w.state.ground.fine = fine
            w.saveGround()
            edits = self.mine().edits
            return edits[len(edits)].fine
        self.assertTrue(patch(30))
        self.assertIsNone(patch(30, False))
        self.assertIsNone(patch(120))
        self.assertTrue(patch(120, True))
        self.assertIsNotNone(self.edits.validate(self.mine())[0])

    def test_a_cover_and_a_refused_one(self):
        w = self.window
        w.state.mode = 'ground'
        for x, y in ((0, 300), (100, 300), (100, 400)):
            w.modes.ground.click(x, y, 10)
        w.state.ground.mode = 4
        w.state.ground.kind = 'forest'
        w.saveGround()
        self.assertEqual(self.mine().edits[1].kind, 'forest')
        w.modes.ground.click(0, 0, 10)
        w.saveGround()
        self.assertEqual(len(self.mine().edits), 1, 'one point is no patch')
        self.assertIn('three points', w.state.message)


    def choose(self, ident):
        tool = self.lua.eval("require('ge/extensions/e2r/edittool')")
        for n, d in tool.DRAW.items():
            if d[1] == ident:
                self.window.state.draw.choice = n
                return
        raise AssertionError(ident)

    def test_draw_a_house_then_retag_move_and_remove_it(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('house')
        for x, y in ((300, 300), (320, 300), (320, 315), (300, 315)):
            w.modes.draw.click(x, y, 10)
        w.state.draw.levels = 2
        w.saveDraw()
        e = self.mine().edits[1]
        self.assertEqual((e.op, e.kind, e.tags['building'], e.tags['building:levels']), ('add', 'buildings', 'house', '2'))
        hits = w.pickAt(310, 307, 10)
        self.assertEqual(hits[1].feature.id, 'e:' + e.id)
        self.assertEqual(hits[1].feature.height, 6)
        # a feature of the player's own: its tags go to its add edit
        w.state.tags['building:levels'] = '3'
        w.applyTags()
        self.assertEqual(len(self.mine().edits), 1)
        self.assertEqual(self.mine().edits[1].tags['building:levels'], '3')
        # moved: the add edit takes the new ring
        w.state.moving = w.state.hits[1]
        w.modes.pick.click(410, 407, 10)
        self.assertEqual(len(self.mine().edits), 1)
        hits = w.pickAt(410, 407, 10)
        self.assertEqual(hits[1].feature.id, 'e:' + e.id)
        w.hide()
        self.assertEqual(len(self.mine().edits), 0, 'hiding a new feature removes it')

    def test_a_tree_is_planted_with_one_click(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('tree')
        w.modes.draw.click(250, 250, 10)
        w.modes.draw.click(260, 250, 10)
        self.assertEqual([e.pos is not None for e in self.mine().edits.values()], [True, True])

    def test_a_drawn_road_joins_an_end_node_and_tees_into_a_road(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('residential')
        w.modes.draw.click(102, 3, 10)      # near the end node '2' at (100, 0)
        w.modes.draw.click(100, 80, 10)
        w.modes.draw.click(50, 82, 10)
        w.modes.draw.click(48, 2, 10)       # on the middle of road 7
        w.saveDraw()
        e = self.mine().edits[1]
        self.assertEqual(e.ends.a, '2')
        self.assertEqual(e.tees[1]['end'], 'b')
        self.assertEqual(list(e.tees[1].nodes.values()), ['1', '2'])
        self.assertIsNotNone(self.edits.validate(self.mine())[0])
        hits = w.pickAt(30, 0, 10)
        self.assertEqual(hits[1].feature.nodes[2], 'e:' + e.id + ':b', 'road 7 is cut at the tee')
        # the piece of road 7 the tee left: one of its ends is the new road's own node (41
        # characters: until 13.12 a target's node took 32 at most and the piece could not be edited)
        w.state.tags['surface'] = 'sett'
        w.applyTags()
        self.assertEqual(len(self.mine().edits), 2, w.state.message)
        self.assertIsNotNone(self.edits.validate(self.mine())[0])

    def test_a_drawn_road_tees_into_a_road_the_player_drew(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('residential')
        w.modes.draw.click(300, 300, 10)    # a street of the player's own, on open ground
        w.modes.draw.click(300, 400, 10)
        w.saveDraw()
        street = self.mine().edits[1]
        self.choose('service')
        w.modes.draw.click(360, 350, 10)
        w.modes.draw.click(301, 350, 10)    # on the middle of that street
        w.saveDraw()
        self.assertEqual(len(self.mine().edits), 2, w.state.message)
        drive = self.mine().edits[2]
        self.assertEqual(drive.tees[1]['end'], 'b')
        self.assertIsNotNone(self.edits.validate(self.mine())[0])
        # the street is cut where the driveway meets it: both pieces end at the driveway's node
        joint = 'e:' + drive.id + ':b'
        north = [h for h in w.pickAt(300, 380, 10).values() if h.kind == 'roads'][0].feature
        south = [h for h in w.pickAt(300, 320, 10).values() if h.kind == 'roads'][0].feature
        self.assertNotEqual(north.id, south.id, 'the street is two roads now')
        self.assertIn(joint, list(north.nodes.values()))
        self.assertIn(joint, list(south.nodes.values()))
        self.assertEqual(north.tags['e2r:edit'], street.id, 'each piece is still the street the player drew')
        # and the driveway ends at the street's height there
        way = [h for h in w.pickAt(340, 350, 10).values() if h.kind == 'roads'][0].feature
        end = way.points[len(way.points)]
        cut = [p for p in north.points.values() if abs(p[1] - end[1]) < .5 and abs(p[2] - end[2]) < .5]
        self.assertTrue(cut, 'the street has a point at the joint')
        self.assertAlmostEqual(cut[0][3], end[3], places=3)

    def test_redraw_a_building_of_the_pack(self):
        w = self.window
        hits = w.pickAt(50, 50, 10)
        w.state.redraw, w.state.mode = hits[1], 'redraw'
        for x, y in ((40, 40), (70, 40), (70, 60), (40, 60)):
            w.modes.redraw.click(x, y, 10)
        w.saveShape(w.state.redraw, w.state.ring)
        e = self.mine().edits[1]
        self.assertEqual(e.op, 'shape')
        self.assertEqual(len(e.ring), 4)
        hits = w.pickAt(65, 50, 10)
        self.assertEqual(hits[1].feature.id, '100:0', 'the building now reaches x = 70')
        # drawn again: the same edit takes the new shape
        w.saveShape(hits[1], self.lua.table_from([self.lua.table_from(q) for q in ((40, 40, 10), (60, 40, 10), (50, 70, 10))]))
        self.assertEqual(len(self.mine().edits), 1)
        self.assertEqual(len(self.mine().edits[1].ring), 3)


    def test_an_own_model_is_placed_and_a_pack_preset_is_offered(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('model')
        w.modes.draw.click(250, 250, 10)
        self.assertIsNone(self.mine(), 'no shape file: refused')
        w.state.draw.shape = '/art/shapes/my/kiosk.dae'
        w.modes.draw.click(250, 250, 10)
        e = self.mine().edits[1]
        self.assertEqual(e.tags['e2r:shape'], '/art/shapes/my/kiosk.dae')
        tool = self.lua.eval("require('ge/extensions/e2r/edittool')")
        n = len(tool.PRESETS)
        tool.packPresets = self.lua.table_from([self.lua.table_from({'id': 'kyiv', 'name': 'Kyiv yard',
                                                                     'options': self.lua.table_from({'maxTrees': 10})})])
        self.assertEqual(len(tool.presetList()), n + 1)
        self.assertEqual(tool.preset('kyiv').name, 'Kyiv yard')


    # --- the review before 1.3 (13.12) ---------------------------------------------------------

    def choice(self, ident):
        return [c for c in self.tool.CHOICES.values() if c.id == ident][0]

    def test_a_dirt_track_is_drawn_and_a_road_made_a_track_can_be_a_street_again(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('track')
        w.modes.draw.click(300, 300, 10)
        w.modes.draw.click(360, 300, 10)
        e = w.saveDraw()
        self.assertIsNotNone(e, w.state.message)
        self.assertEqual((self.mine().edits[1].kind, w.state.message), ('lines', 'New dirt track'))
        self.assertIsNotNone(self.edits.validate(self.mine())[0])
        # road 7 of the pack made a track with a ready set: a line now, picked as the same road
        w.pickAt(50, 1, 10)
        w.applyChoice(self.choice('track'))
        self.assertEqual(len(self.mine().edits), 2, w.state.message)
        hit = w.pickAt(50, 1, 10)[1]
        self.assertEqual((hit.kind, hit.feature.tags.highway), ('roads', 'track'))
        w.applyChoice(self.choice('street'))
        self.assertEqual(len(self.mine().edits), 2, 'the same edit of the same road')
        hit = w.pickAt(50, 1, 10)[1]
        self.assertEqual((hit.kind, hit.feature.tags.highway), ('roads', 'residential'))
        self.assertEqual(len(hit.feature.nodes), 2, 'a road of the pack again, with its junctions')

    def test_a_model_on_a_building_turns_scales_and_hides_as_the_building(self):
        w = self.window
        w.pickAt(50, 50, 10)
        w.state.tags['e2r:shape'] = '/art/shapes/kiosk.dae'
        w.applyTags()
        self.assertEqual(len(self.mine().edits), 1, w.state.message)
        hit = w.pickAt(50, 50, 10)[1]
        self.assertEqual((hit.kind, hit.feature.id, len(w.state.hits)), ('buildings', '100:0', 1))
        w.turn(15)
        w.state.tags['e2r:scale'] = '2'
        w.applyTags()
        doc = self.mine()
        self.assertEqual(len(doc.edits), 1, 'one tag edit of the building')
        self.assertEqual((doc.edits[1].target.id, doc.edits[1].set['e2r:yaw'], doc.edits[1].set['e2r:scale']),
                         ('100:0', '15', '2'))
        models = self.edits.models(self.lua.eval('''(function()
          local edits = require('ge/extensions/e2r/edits')
          local store = require('ge/extensions/e2r/editstore')
          local list = edits.forRect(edits.prepare(store.load(), project), {0, 0, 500, 500})
          return edits.apply(pickCells, list, {0, 0, 500, 500})
        end)()'''), self.table([0, 0, 500, 500]))
        self.assertAlmostEqual(models[1].scale, 2)
        w.pickAt(50, 50, 10)
        w.hide()
        self.assertEqual((self.mine().edits[2].op, self.mine().edits[2].target.id), ('hide', '100:0'))
        self.assertEqual(len(w.pickAt(50, 50, 10)), 0, 'building and model are gone')

    def test_the_end_of_a_drawn_road_is_dragged_to_a_new_place(self):
        w = self.window
        w.state.mode = 'draw'
        self.choose('residential')
        w.modes.draw.click(300, 300, 10)
        w.modes.draw.click(300, 400, 10)
        w.saveDraw()
        w.state.mode = 'pick'
        w.pickAt(300, 350, 10)
        self.assertEqual(w.chosen().kind, 'roads')
        w.moveHandle(2, 320, 420, 10)
        e = self.mine().edits[1]
        self.assertEqual(len(self.mine().edits), 1, w.state.message)
        project = self.lua.globals().project
        self.assertEqual(tuple(round(v, 2) for v in project(e.line[2][1], e.line[2][2])), (320, 420))
        # dragged onto the end of road 7: it joins that junction
        w.pickAt(300, 350, 10)
        w.moveHandle(1, 101, 2, 10)
        e = self.mine().edits[1]
        self.assertEqual((len(self.mine().edits), e.ends.a), (1, '2'))
        self.assertEqual(tuple(round(v, 2) for v in project(e.line[1][1], e.line[1][2])), (100, 0))

    def test_similar_to_a_feature_without_the_tag_are_those_of_its_kind(self):
        w = self.window
        cells = self.lua.globals().pickCells
        cells[1].areas = self.table([
            {'id': '500:0', 'kind': 'forest', 'tags': {'natural': 'wood'}, 'rings': [ring(200, 200, 240, 240)]},
            {'id': '501:0', 'kind': 'forest', 'tags': {'natural': 'wood'}, 'rings': [ring(250, 200, 290, 240)]},
            {'id': '502:0', 'kind': 'water', 'tags': {'natural': 'water'}, 'rings': [ring(200, 250, 240, 290)]},
            {'id': '503:0', 'kind': 'parking', 'tags': {'amenity': 'parking'}, 'rings': [ring(250, 250, 290, 290)]}])
        w.pickAt(220, 220, 10)
        self.assertEqual(w.chosen().feature.id, '500:0')
        self.assertEqual(sorted(h.feature.id for h in w.selectSimilar(100).values()), ['500:0', '501:0'])

    def test_a_ready_set_goes_to_the_selected_features_of_its_kind_only(self):
        w = self.window
        sel = w.selectBox(0, -10, 200, 90)
        self.assertEqual(sorted(h.kind for h in sel.values()), ['buildings', 'buildings', 'roads'])
        w.applyChoice(self.choice('worn'))
        edits = list(self.mine().edits.values())
        self.assertEqual([e.target.kind for e in edits], ['roads'], 'worn asphalt is for roads')
        self.assertEqual(w.state.message, '1 changed')

    def test_a_change_the_store_refuses_is_said_and_is_no_step_of_the_history(self):
        w = self.window
        g = self.lua.globals()
        # the player's layer holds an edit this version cannot read: the store saves nothing into it
        g.disk['settings/earthng/edits/mine.json'] = self.table({'schema': 'earthng-edits-v1', 'edits': [
            {'id': new_id(), 'op': 'terraform'}]})
        before = len(g.history)
        w.state.mode = 'draw'
        self.choose('tree')
        w.modes.draw.click(250, 250, 10)
        self.assertEqual(len(g.history), before, 'nothing to undo')
        self.assertIn('not saved', w.state.message)
        self.assertIn('unknown op', w.state.message)
        for x, y in ((0, 0), (120, 0), (120, 120)):
            w.state.ring[len(w.state.ring) + 1] = self.table([x, y, 10])
        w.state.mode = 'zone'
        w.saveZone()
        self.assertIn('not saved', w.state.message)
        self.assertEqual(len(w.state.ring), 3, 'the drawn corners are kept')
        self.assertEqual(len(g.history), before)

    def test_enter_in_redraw_before_a_click_saves_nothing(self):
        w = self.window
        w.pickAt(50, 50, 10)
        w.state.redraw, w.state.ring, w.state.mode = w.chosen(), self.table([]), 'redraw'
        self.assertTrue(w.key('save'))
        self.assertEqual((w.state.mode, self.mine()), ('redraw', None))
        self.assertIn('first', w.state.message)
        for x, y in ((40, 40), (70, 40), (70, 60)):
            w.modes.redraw.click(x, y, 10)
        w.key('save')
        self.assertEqual((w.state.mode, self.mine().edits[1].op), ('pick', 'shape'))

    def test_a_cut_area_is_retagged_whole_and_drawn_again_by_the_part(self):
        w = self.window
        self.lua.execute('''
          local edits = require('ge/extensions/e2r/edits')
          local store = require('ge/extensions/e2r/editstore')
          local function wood(x0, x1)
            return {id = '500:0', kind = 'forest', tags = {landuse = 'forest'},
              rings = {{{x0, 100, 10}, {x1, 100, 10}, {x1, 300, 10}, {x0, 300, 10}, {x0, 100, 10}}}}
          end
          -- three cells of 1 km, each with its own part (cut 100 m outside the cell) of one wood
          local world = {}
          for i, span in ipairs({{700, 1100}, {900, 2100}, {1900, 2400}}) do
            world[i] = {terrain = {rect = {(i - 1) * 1000, 0, i * 1000, 1000}, nx = 2, ny = 2, heights = {10, 10, 10, 10}},
              roads = {}, buildings = {}, areas = {wood(span[1], span[2])}, lines = {}, points = {}, junctions = {}}
          end
          reads = 0
          local function cellsAt(rect)
            local out = {}
            for _, c in ipairs(world) do
              local r = c.terrain.rect
              if rect[1] < r[3] and rect[3] >= r[1] and rect[2] < r[4] and rect[4] >= r[2] then out[#out + 1] = c end
            end
            local list = edits.forRect(edits.prepare(store.load(), project), rect)
            return list and edits.apply(out, list, rect) or out
          end
          local native = package.loaded['ge/extensions/e2r/native']
          native.featuresAt = function(x, y, r)
            return edits.pick(cellsAt({x - r - 60, y - r - 60, x + r + 60, y + r + 60}), x, y, r)
          end
          native.featuresIn = function(rect)
            reads = reads + 1
            return edits.within(cellsAt({rect[1] - 60, rect[2] - 60, rect[3] + 60, rect[4] + 60}), rect)
          end
        ''')
        w.pickAt(800, 200, 10)
        self.assertEqual(w.chosen().kind, 'areas')
        w.state.tags['landuse'] = 'meadow'
        w.applyTags()
        e = self.mine().edits[1]
        self.assertEqual((e.op, e.target.id), ('tag', '500'))
        project = self.lua.globals().project
        x0, y0 = project(e.target.box[1], e.target.box[2])
        x1, y1 = project(e.target.box[3], e.target.box[4])
        self.assertAlmostEqual(x0, 700, places=2)
        self.assertAlmostEqual(x1, 2400, places=2, msg='the box of every part: the tiles 1.5 km on take the edit')
        self.assertEqual(self.lua.globals().reads, 3, 'three cells read for it')
        # so the part two cells on is a meadow too
        self.assertEqual(w.pickAt(2300, 200, 10)[1].feature.tags.landuse, 'meadow')
        # hidden: the same box
        w.pickAt(800, 200, 10)
        w.hide()
        h = self.mine().edits[2]
        self.assertAlmostEqual(project(h.target.box[3], h.target.box[4])[0], 2400, places=2)
        w.removeEdit(h)
        # drawn again: the part that was clicked, with its number; the next cell's part stays
        w.pickAt(800, 200, 10)
        w.saveShape(w.chosen(), self.table([[700, 100, 10], [1000, 100, 10], [1000, 250, 10], [700, 250, 10]]))
        s = self.mine().edits[2]
        self.assertEqual((s.op, s.target.id), ('shape', '500:0'), w.state.message)
        self.assertEqual([p[1] for p in w.pickAt(1500, 200, 10)[1].feature.rings[1].values()],
                         [900, 2100, 2100, 900, 900], 'the middle part is as it was')
        self.assertAlmostEqual(max(p[2] for p in w.pickAt(800, 200, 10)[1].feature.rings[1].values()), 250, places=4)
        # a wood inside one cell needs no reading round
        self.lua.globals().reads = 0
        small = self.lua.eval("{kind = 'areas', feature = {id = '9:0'}, whole = {300, 300, 340, 340}}")
        self.assertEqual(list(w.wholeBox(small).values()), [300, 300, 340, 340])
        self.assertEqual(self.lua.globals().reads, 0)

if __name__ == '__main__':
    unittest.main()
