"""P1 contracts across source classification, offline export and the real Lua generator."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np
import shapely
from shapely.geometry import Polygon

import nature
import fast_style
import country_format
import build_country
from test_country import Store
import test_generator as harness


def patch(kind, rect=(0, 0, 500, 500), tags=None, name=None):
    x0, y0, x1, y1 = rect
    return {'id': name or kind, 'kind': kind, 'tags': tags or {},
            'rings': [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]}


def terrain(z=100):
    return {'rect': [-100, -100, 1100, 1100], 'nx': 2, 'ny': 2, 'heights': [z]*4}


class Sources(unittest.TestCase):
    def test_all_natural_tags_have_material_and_physical_ground(self):
        for kind in nature.NATURAL:
            tags = {'landuse': kind} if kind in ('meadow', 'farmland', 'orchard', 'vineyard') else {'natural': kind}
            self.assertEqual(fast_style.ground_kind(tags), kind)
            material = fast_style.MATERIALS['e2rf_' + kind]
            self.assertTrue(material['groundType'])
            self.assertTrue(material['Stages'][0])
        self.assertEqual(fast_style.ground_kind({'natural': 'grassland'}), 'meadow')
        self.assertEqual(fast_style.ground_kind({'natural': 'wood'}), 'forest')

    def test_country_road_grades_have_distinct_physical_surfaces(self):
        import fast_pixel
        expect = {'road_worn': 'ASPHALT', 'road_gravel': 'GRAVEL', 'road_dirt': 'DIRT',
                  'road_broken': 'DIRT', 'road_track': 'DIRT'}
        for kind, ground in expect.items():
            material = fast_style.MATERIALS['e2rf_' + kind]
            self.assertEqual(material['groundType'], ground)
            self.assertGreaterEqual(material['Stages'][0]['roughnessFactor'], .9)
            self.assertIn(kind, fast_pixel.SURFACES)

    def test_overlap_partition_keeps_holes_and_explicit_priority(self):
        forest = patch('forest')
        lake = patch('water', (100, 100, 200, 200))
        field = patch('farmland', (250, 0, 500, 500))
        output = nature.partition([forest, field, lake])
        geoms = [Polygon(f['rings'][0], f['rings'][1:]) for f in output]
        self.assertAlmostEqual(sum(g.area for g in geoms), 250000)
        for i, a in enumerate(geoms):
            for b in geoms[i+1:]:
                self.assertLess(a.intersection(b).area, .001)
        self.assertEqual(output, nature.partition([lake, forest, field]))

    def test_a_pitch_keeps_its_ground_inside_a_running_track_mapped_as_an_area(self):
        # a stadium: the track a filled oval of tartan (paved, the first of the kinds), the grass
        # pitch inside it. The pitch stays whole and the track gets a hole for it.
        track = patch('paved', (50, 50, 310, 200), {'leisure': 'track', 'sport': 'running'}, 'track')
        pitch = patch('meadow', (90, 80, 270, 170), {'leisure': 'pitch', 'sport': 'soccer'}, 'pitch')
        lawn = patch('meadow', (0, 0, 400, 300), {'landuse': 'grass'}, 'lawn')
        output = nature.partition([lawn, track, pitch])
        by = {f['id']: f for f in output}
        self.assertEqual(by['pitch']['rings'], pitch['rings'])               # untouched: its own id and ring
        geoms = {f['id']: Polygon(f['rings'][0], f['rings'][1:]) for f in output}
        self.assertAlmostEqual(geoms['pitch'].area, 180 * 90)
        ring = [g for name, g in geoms.items() if name.startswith('track')]
        self.assertAlmostEqual(sum(g.area for g in ring), 260 * 150 - 180 * 90)
        self.assertAlmostEqual(sum(g.area for g in geoms.values()), 400 * 300)
        for a in geoms.values():
            for b in geoms.values():
                if a is not b:
                    self.assertLess(a.intersection(b).area, .001)
        # the order the areas come in does not matter, and a pitch on its own is as it was
        self.assertEqual(output, nature.partition([pitch, track, lawn]))
        self.assertEqual(nature.partition([pitch]), [pitch])

    def test_pack_switches_reference_existing_pixel_surfaces_and_real_normals(self):
        import fast_art
        import fast_pixel
        pixels = fast_pixel.fields(fast_style.ART)
        real = fast_art.pack_fields('real', fast_style.ART)
        for kind in nature.NATURAL:
            file = pixels['e2rf_' + kind]['baseColorMap'].rsplit('/', 1)[1]
            self.assertIn(file.split('.')[0], fast_pixel.SURFACES)
            for field in ('baseColorMap', 'normalMap'):
                stage = fast_style.real_stage(kind)
                if field in stage:
                    self.assertEqual(real['e2rf_' + kind][field], stage[field])

    def test_new_classes_survive_compiler_and_v2_binary(self):
        store = Store()
        records = [(n, k, {'tags': {'natural': k, 'leaf_type': 'mixed'}},
                    Polygon([(n*50, 0), (n*50+40, 0), (n*50+40, 40), (n*50, 40)]))
                   for n, k in enumerate(nature.NATURAL)]
        store.scenery = lambda rect: records
        cell = build_country.compile_cell(store, [0, 0, 1000, 1000])
        decoded = country_format.decode_cell(country_format.encode_cell(cell, (0, 0)), (0, 0), [0, 0, 1000, 1000])
        self.assertEqual({f['kind'] for f in decoded['areas']}, set(nature.NATURAL))
        self.assertTrue(all(f['tags']['leaf_type'] == 'mixed' for f in decoded['areas']))

    def test_worldcover_window_nodata_holes_and_osm_override(self):
        import rasterio
        from affine import Affine
        from landcover import WorldCover, provenance
        store = Store()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = temp.name
        path = Path(directory) / 'worldcover.tif'
        data = np.full((40, 40), 10, dtype=np.uint8)
        data[:10, :10] = 0
        data[:10, 10:20] = 50  # built-up is not a forest/field guess
        data[20:, :] = 40
        with rasterio.open(path, 'w', driver='GTiff', width=40, height=40, count=1,
                           dtype='uint8', crs=store.frame.crs, nodata=0,
                           transform=Affine(25, 0, store.frame.cx, 0, -25, store.frame.cy+1000)) as ds:
            ds.write(data, 1)
        cover = WorldCover([path], store.frame)
        self.addCleanup(cover.close)
        override = Polygon([(0, 0), (1000, 0), (1000, 250), (0, 250)])
        areas = list(cover.areas([0, 0, 1000, 1000], [override]))
        self.assertEqual({k for k, _, _ in areas}, {'forest', 'farmland'})
        self.assertAlmostEqual(sum(g.area for _, g, _ in areas), 625000)
        self.assertTrue(all(g.intersection(override).area < .01 for _, g, _ in areas))
        meta = provenance([path])
        self.assertEqual(meta['license'], 'CC-BY-4.0')
        self.assertEqual(len(meta['files'][0]['sha256']), 64)
        self.assertNotIn(directory, json.dumps(meta))
        store.landcover = cover
        compiled = build_country.compile_cell(store, [0, 0, 1000, 1000])
        self.assertTrue(any(f['tags'].get('source') == 'worldcover-2021-v200' for f in compiled['areas']))


class Runtime(unittest.TestCase):
    def setUp(self):
        self.g = harness.GeneratorTests()
        self.g.setUp()

    def statics(self, manifest):
        return sorted((i.shape, tuple(i.pos.values()), i.scale, tuple(i.rot.values()))
                      for i in manifest['items'].values() if i.kind == 'static')

    def test_every_natural_material_renders_near_far_and_horizon(self):
        for kind in nature.NATURAL:
            cell = {'terrain': terrain(), 'areas': [patch(kind)]}
            for options, index in (({}, 0), ({'far': True}, 2), ({'horizon': True}, 2)):
                with self.subTest(kind=kind, options=options):
                    manifest = self.g.build([cell], **options)[index]
                    # a field is drawn as its crop (generator FIELD): farmland, _wheat, _rows_y...
                    names = {mesh.material for _, mesh in self.g.meshes(manifest)}
                    crops = {n for n in names if n.startswith('e2rf_farmland')} if kind == 'farmland' else set()
                    self.assertTrue(crops or list(self.g.triangles(manifest, 'e2rf_' + kind)), names)

    def test_a_field_shows_the_crop_it_is_tagged_with(self):
        def looks(crop, ident, box=(0, 0, 500, 500), **more):
            field = dict(patch('farmland', box, tags={'landuse': 'farmland', **({'crop': crop} if crop else {}), **more}), id=ident)
            names = {mesh.material for _, mesh in self.g.meshes(self.g.build([{'terrain': terrain(), 'areas': [field]}])[0])}
            return {n for n in names if n.startswith('e2rf_farmland')}
        ids = [f'way/{n}:0' for n in range(6)]
        for crop, look in (('barley', 'e2rf_farmland_wheat'), ('Maize', 'e2rf_farmland_rows'), ('fallow', 'e2rf_farmland'),
                           ('rapeseed', 'e2rf_farmland_stubble'),
                           ('wheat; maize', 'e2rf_farmland_wheat')):
            with self.subTest(crop=crop):      # whatever the id: its cells and cut pieces have their own
                self.assertEqual([looks(crop, i) for i in ids], [{look}] * len(ids))
        self.assertEqual(looks('barley', ids[0], (0, 0, 200, 500)), {'e2rf_farmland_wheat_y'})
        self.assertEqual(looks('barley', ids[0], **{'e2r:rows': 'y'}), {'e2rf_farmland_wheat_y'})
        self.assertEqual(looks('barley', ids[0], (0, 0, 200, 500), **{'e2r:rows': 'x'}), {'e2rf_farmland_wheat'})
        # a crop nothing is known of, and none: the id's own, as before
        self.assertEqual([looks('field_cropland', i) for i in ids], [looks(None, i) for i in ids])
        self.assertGreater(len({frozenset(looks(None, i)) for i in ids}), 1)

    def test_far_plants_are_exact_near_subset_with_same_shape_transform(self):
        cell = {'terrain': terrain(1200), 'areas': [patch('forest', tags={'leaf_type': 'needleleaved'})],
                'buildings': [dict(patch('building', (100, 100, 200, 200)), height=10)]}
        near = self.statics(self.g.build([cell])[1])
        far = self.statics(self.g.build([cell], far=True)[2])
        self.assertTrue(far)
        self.assertGreater(len(far), 40)
        self.assertLessEqual(len(far), 800)
        self.assertTrue(set(far).issubset(set(near)))
        # needleleaved at 1200 m: mostly the mountain fir, some pines (VEG.firFrom, firRamp)
        self.assertTrue(all('scots_pine' in s[0] or 'douglasfir' in s[0] for s in far))
        self.assertGreater(sum('douglasfir' in s[0] for s in far), len(far) / 2)
        self.assertTrue(all(not (100 < s[1][0] < 200 and 100 < s[1][1] < 200) for s in near))
        self.assertEqual(near, self.statics(self.g.build([copy.deepcopy(cell)])[1]))

    def test_a_far_wood_stands_its_edge_not_an_even_scatter(self):
        # a wood over the west half of the tile, open farmland east of it: a far tile's cap goes
        # first to the wood's edge (x 225..250, EDGE_TURN a cell), not one crown in every cell
        cell = {'terrain': terrain(), 'areas': [patch('forest', (0, 0, 250, 500)), patch('farmland', (250, 0, 500, 500))]}
        def trees(**extra):
            return [s for s in self.statics(self.g.build([cell], groundTrees=False, **extra)[2 if extra.get('far') else 1])
                    if 'grass' not in s[0] and 'rock' not in s[0]]
        far = trees(far=True, maxFarTrees=120)
        near = trees()
        self.assertTrue(far and len(far) <= 120)
        self.assertTrue(set(far).issubset(set(near)), 'far stays a prefix of near')
        edge = sum(1 for s in far if s[1][0] >= 225)
        # the edge's 20 cells take three a turn, the other 180 one: the edge holds ~25 %, not 10 %
        self.assertGreater(edge / len(far), .2, (edge, len(far)))
        # the tile's own border is not an edge: no line of crowns along y = 0..25
        border = sum(1 for s in far if s[1][1] < 25 and s[1][0] < 225)
        self.assertLess(border / len(far), .12, (border, len(far)))

    def test_vegetation_excludes_water_rock_and_regional_tree_line(self):
        cell = {'terrain': terrain(), 'areas': [patch('forest'), patch('water', (0, 0, 250, 500)),
                                               patch('bare_rock', (250, 0, 500, 500))]}
        near = self.statics(self.g.build([cell])[1])
        far = self.statics(self.g.build([cell], far=True)[2])
        self.assertTrue(near)
        self.assertTrue(all('rock' in item[0] and item[1][0] >= 250 for item in near))
        self.assertTrue(set(far).issubset(set(near)))
        self.assertTrue(all('rock' in item[0] for item in far))
        cell['areas'] = [patch('forest')]
        cell['terrain'] = terrain(2500)
        self.assertFalse(self.statics(self.g.build([cell], nature={'treeLine': 2000})[1]))
        grown = self.statics(self.g.build([cell], nature={'treeLine': 3000})[1])
        self.assertTrue(any('_bush_' not in item[0] and 'grass' not in item[0] and 'rock' not in item[0] for item in grown))

    def test_scrub_uses_stock_bushes_not_full_trees(self):
        cell = {'terrain': terrain(), 'areas': [patch('scrub')]}
        items = self.statics(self.g.build([cell])[1])
        self.assertTrue(items)
        self.assertTrue(all('_bush_' in i[0] for i in items))

    def test_steep_rock_uses_vertical_uv_and_keeps_p0_normals(self):
        cell = {'terrain': dict(terrain(), heights=[0, 3600, 0, 3600]), 'areas': [patch('meadow')]}
        manifest = self.g.build([cell])[0]
        # (16.12) asked for (VEG.CLIFF), a wall of bare rock is the cliff's stone, 40 m a repeat;
        # by default, or with the place's description off, bare_rock's 12 m, as before
        cliff = self.g.build([cell], cliff=True)[0]
        off = self.g.build([cell], cliff=True, site=False)[0]
        for built, material, scale in ((cliff, 'e2rf_cliff', 40), (manifest, 'e2rf_bare_rock', 12),
                                       (off, 'e2rf_bare_rock', 12)):
            meshes = list(self.g.meshes(built, material))
            self.assertTrue(meshes, material)
            for item, mesh in meshes:
                for face in mesh.faces.values():
                    p, uv = mesh.verts[face.v+1], mesh.uvs[face.u+1]
                    self.assertAlmostEqual(uv.u, (p.y+item.pos[2])/scale, places=4)
                    self.assertAlmostEqual(uv.v, (p.z+item.pos[3])/scale, places=4)
                self.assertTrue(all(n.z > 0 for n in mesh.normals.values()))
        self.assertFalse(list(self.g.meshes(off, 'e2rf_cliff')))
        self.assertFalse(list(self.g.meshes(manifest, 'e2rf_cliff')))
        steep_forest = self.statics(self.g.build([dict(cell, areas=[patch('forest')])])[1])
        self.assertTrue(steep_forest)
        self.assertTrue(all('rock' in item[0] for item in steep_forest))

    def test_negative_tile_boundary_has_no_duplicate_plants(self):
        cell = {'areas': [patch('forest', (-1000, -500, 500, 500))]}
        left = self.statics(self.g.build([cell], i=-1)[1])
        right = self.statics(self.g.build([cell], i=0)[1])
        self.assertTrue(left and right)
        self.assertFalse({i[1][:2] for i in left} & {i[1][:2] for i in right})

    def test_worldcover_base_does_not_add_overlay_geometry_or_override_osm(self):
        forest = patch('forest', tags={'source': 'worldcover-2021-v200'})
        cell = {'terrain': terrain(), 'areas': [forest]}
        road, scene, _, _ = self.g.build([cell], maxTrees=0)
        # every triangle of the tile's ground lattice (12.5 m: generator TUNE.seatStep)
        self.assertEqual(len(list(self.g.triangles(road, 'e2rf_forest'))), 2 * 40 * 40)
        self.assertFalse(list(self.g.triangles(scene)))
        cell['areas'].append(patch('bare_rock', tags={'natural': 'bare_rock'}))
        for far, index in ((False, 0), (True, 2)):
            output = self.g.build([cell], far=far)[index]
            self.assertTrue(list(self.g.triangles(output, 'e2rf_bare_rock')))
            self.assertFalse(list(self.g.triangles(output, 'e2rf_forest')))

    def ribbon(self, tags, points=None, line=False):
        points = points or [[0, 250, 10], [500, 250, 10]]
        if line:
            cell = {'lines': [{'id': 't', 'kind': 'path', 'tags': tags, 'points': points}]}
        else:
            cell = {'roads': [{'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': tags, 'points': points}]}
        return self.g.build([cell])[0]

    def profile(self, manifest, material):
        triangles = list(self.g.triangles(manifest, material))
        return [z for z in (self.g.surface_at(triangles, x, 250) for x in range(16, 485, 12)) if z is not None]

    def test_country_roads_gain_a_grade_without_moving_city_asphalt(self):
        city = self.ribbon({'highway': 'residential', 'sidewalk': 'both'})   # a city street: no buildings here
        city_z = self.profile(city, 'e2rf_road')
        self.assertTrue(city_z)
        self.assertTrue(all(abs(z - 10.1) < 1e-4 for z in city_z))
        self.assertTrue(list(self.g.triangles(city, 'e2rf_sidewalk')))
        worn = self.ribbon({'highway': 'residential', 'smoothness': 'bad', 'sidewalk': 'both'})
        self.assertTrue(self.profile(worn, 'e2rf_road_worn'))
        self.assertFalse(list(self.g.triangles(worn, 'e2rf_road')))
        self.assertTrue(list(self.g.triangles(worn, 'e2rf_sidewalk')))
        self.assertTrue(all(abs(z - 10.1) < 1e-4 for z in self.profile(worn, 'e2rf_road_worn')))
        dirt = self.ribbon({'highway': 'unclassified', 'surface': 'dirt'})
        dirt_z = self.profile(dirt, 'e2rf_road_dirt')
        self.assertGreater(max(dirt_z) - min(dirt_z), .05)
        self.assertFalse(list(self.g.triangles(dirt, 'e2rf_sidewalk')))
        mouths = [p[2] for triangle in self.g.triangles(dirt, 'e2rf_road_dirt') for p in triangle if abs(p[0]) < 1e-6]
        self.assertTrue(mouths)
        self.assertTrue(all(abs(z - 10.1) < 1e-4 for z in mouths))
        gravel = self.ribbon({'highway': 'primary', 'surface': 'gravel'})
        self.assertTrue(self.profile(gravel, 'e2rf_road_gravel'))
        self.assertFalse(list(self.g.triangles(gravel, 'e2rf_road_major')))
        self.assertFalse(list(self.g.triangles(gravel, 'e2rf_sidewalk')))
        track = self.ribbon({'highway': 'track', 'tracktype': 'grade5', 'surface': 'grass'}, line=True)
        track_z = self.profile(track, 'e2rf_road_track')
        self.assertGreater(max(track_z) - min(track_z), .08)
        self.assertFalse(list(self.g.triangles(track, 'e2rf_trodden')))
        self.assertFalse(list(self.g.triangles(track, 'e2rf_road')))

    def test_a_footpath_is_drawn_in_its_surface(self):
        # a footway in a wood tagged dirt is trodden earth, not paving tiles (Holosiiv, 5.12)
        for tags, material in (({'highway': 'footway', 'surface': 'dirt'}, 'e2rf_trodden'),
                               ({'highway': 'footway', 'surface': 'ground'}, 'e2rf_trodden'),
                               ({'highway': 'path'}, 'e2rf_trodden'),
                               ({'highway': 'path', 'surface': 'paving_stones'}, 'e2rf_footway'),
                               ({'highway': 'footway'}, 'e2rf_footway'),
                               ({'highway': 'footway', 'surface': 'asphalt'}, 'e2rf_footway_asphalt'),
                               ({'highway': 'cycleway'}, 'e2rf_footway_asphalt')):
            cell = {'lines': [{'id': 't', 'kind': 'path', 'tags': tags, 'points': [[0, 250, 10], [500, 250, 10]]}]}
            path = self.g.build([cell])[1]          # (a path is draped in the tile's scene)
            self.assertTrue(list(self.g.triangles(path, material)), (tags, material))
            for other in {'e2rf_trodden', 'e2rf_footway', 'e2rf_footway_asphalt'} - {material}:
                self.assertFalse(list(self.g.triangles(path, other)), (tags, other))

    def test_a_paths_bend_has_no_notch(self):
        # a left turn: the outside of the bend (below and right of the corner) is paved through
        cell = {'lines': [{'id': 't', 'kind': 'path', 'tags': {'highway': 'path'},
                           'points': [[100, 250, 10], [250, 250, 10], [250, 400, 10]]}]}
        tris = list(self.g.triangles(self.g.build([cell])[1], 'e2rf_trodden'))
        self.assertIsNotNone(self.g.surface_at(tris, 250.7, 249.3))
        self.assertIsNotNone(self.g.surface_at(tris, 200, 250.5))
        self.assertIsNone(self.g.surface_at(tris, 251.5, 248.5))
        # a turn back on itself keeps square ends: no spike out past the corner
        cell['lines'][0]['points'] = [[100, 250, 10], [250, 250, 10], [100, 252, 10]]
        tris = list(self.g.triangles(self.g.build([cell])[1], 'e2rf_trodden'))
        self.assertIsNone(self.g.surface_at(tris, 253, 251))

    def test_track_edges_follow_cross_slope(self):
        cell = {'terrain': dict(terrain(), heights=[0, 0, 120, 120]),
                'lines': [{'id': 't', 'kind': 'path', 'tags': {'highway': 'track', 'surface': 'dirt'},
                           'points': [[20, 250, 0], [480, 250, 0]]}]}
        road = self.g.build([cell], relief=False)[0]
        triangles = list(self.g.triangles(road, 'e2rf_road_dirt'))
        south = self.g.surface_at(triangles, 240, 249)
        north = self.g.surface_at(triangles, 240, 251)
        self.assertIsNotNone(south)
        self.assertIsNotNone(north)
        self.assertAlmostEqual(north - south, .2, delta=.03)

    def track(self, tags, heights=(0, 0, 120, 120), **options):
        cell = {'terrain': dict(terrain(), heights=list(heights)),
                'lines': [{'id': 't', 'kind': 'path', 'tags': tags, 'points': [[20, 250, 0], [480, 250, 0]]}]}
        return self.g.build([cell], relief=False, **options)[0]

    def test_field_tracks_get_ruts_over_their_bed(self):
        road = self.track({'highway': 'track', 'surface': 'dirt'})
        bed = list(self.g.triangles(road, 'e2rf_road_dirt'))
        ruts = list(self.g.triangles(road, 'e2rf_ruts_dirt'))
        self.assertTrue(bed)
        self.assertTrue(ruts)
        hw = 3.2 / 2                      # TRACK_WIDTH of grade 3 (generator.lua, index grade + 1)
        for x in range(40, 461, 20):
            # over the whole bed, a few millimetres over it, on the cross slope
            for y in (250 - hw + .05, 250, 250 + hw - .05):
                under, over = self.g.surface_at(bed, x, y), self.g.surface_at(ruts, x, y)
                self.assertIsNotNone(over, (x, y))
                self.assertGreater(over - under, .004)
                self.assertLess(over - under, .02)
            # the ragged part lies beyond the bed, on the verge, and ends at 1.45 half widths
            self.assertIsNotNone(self.g.surface_at(ruts, x, 250 + hw * 1.3))
            self.assertIsNotNone(self.g.surface_at(ruts, x, 250 - hw * 1.3))
            self.assertIsNone(self.g.surface_at(ruts, x, 250 + hw * 1.5))
        corners = list(self.g.uv_corners(road, 'e2rf_ruts_dirt'))
        self.assertTrue(all(-1e-6 <= c[3] <= 1 + 1e-6 for c in corners))
        # u grows to the right of the way (it runs east: 0 on the north side, 1 on the south),
        # the bed between the core's u
        south = [c[3] for c in corners if c[1] < 250 - hw * 1.4]
        north = [c[3] for c in corners if c[1] > 250 + hw * 1.4]
        self.assertTrue(south and all(c > .98 for c in south))
        self.assertTrue(north and all(c < .02 for c in north))
        core = 1 / 1.45
        on_bed = [c[3] for c in corners if abs(c[1] - 250) < hw - .01]
        self.assertTrue(all(abs(u - .5) <= core / 2 + 1e-6 for u in on_bed))
        # the bed keeps its own material, its collision and its look for the other packs
        self.assertTrue(all(item.decor is None or not item.decor for item, _ in self.g.meshes(road, 'e2rf_road_dirt')))

    def test_ruts_by_grade_and_none_on_paved_ways(self):
        kinds = {'e2rf_ruts_dirt', 'e2rf_ruts_two', 'e2rf_ruts_gravel', 'e2rf_ruts_dry'}

        def ruts(road):
            return {mesh.material for _, mesh in self.g.meshes(road) if mesh.material in kinds}
        self.assertEqual(ruts(self.track({'highway': 'track'})), {'e2rf_ruts_dirt'})
        self.assertEqual(ruts(self.track({'highway': 'track', 'tracktype': 'grade4'})), {'e2rf_ruts_dirt'})
        self.assertEqual(ruts(self.track({'highway': 'track', 'tracktype': 'grade5', 'surface': 'grass'})), {'e2rf_ruts_two'})
        self.assertEqual(ruts(self.track({'highway': 'track', 'surface': 'gravel'})), {'e2rf_ruts_gravel'})
        self.assertEqual(ruts(self.track({'highway': 'track', 'surface': 'concrete'})), set())
        # a road, even an unpaved one, keeps its old surface: the ruts are the tracks' slice
        cell = {'terrain': terrain(0), 'roads': [{'id': 'r', 'nodes': ['a', 'b'], 'width': 6,
                'tags': {'highway': 'unclassified', 'surface': 'dirt'}, 'points': [[0, 250, 0], [500, 250, 0]]}]}
        self.assertEqual(ruts(self.g.build([cell], relief=False)[0]), set())
        # a far tile draws no ruts
        far = self.g.build([{'terrain': terrain(0), 'lines': [{'id': 't', 'kind': 'path', 'tags': {'highway': 'track'},
                            'points': [[20, 250, 0], [480, 250, 0]]}]}], far=True, relief=False)
        self.assertFalse([1 for manifest in far[:3] if manifest is not None and manifest['items'] is not None
                          for _, mesh in self.g.meshes(manifest) if mesh.material in kinds])

    def test_ruts_stop_where_a_track_meets_a_road(self):
        cell = {'terrain': terrain(0),
                'roads': [{'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'tertiary'},
                           'points': [[250, 0, 0], [250, 500, 0]]}],
                'lines': [{'id': 't', 'kind': 'path', 'tags': {'highway': 'track'}, 'points': [[20, 250, 0], [480, 250, 0]]}]}
        road = self.g.build([cell], relief=False)[0]
        ruts = list(self.g.triangles(road, 'e2rf_ruts_dirt'))
        self.assertTrue(ruts)
        for x in (247, 250, 253):
            for y in (247, 250, 253):
                self.assertIsNone(self.g.surface_at(ruts, x, y), (x, y))

    def test_meadow_grass_forest_floor_and_rocks_stay_off_roads_and_far_grass(self):
        meadow = {'terrain': terrain(), 'areas': [patch('meadow')],
                  'roads': [{'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential', 'sidewalk': 'no'},
                             'points': [[0, 250, 10], [500, 250, 10]]}]}
        grass = [item for item in self.statics(self.g.build([meadow])[1]) if 'grass' in item[0]]
        self.assertTrue(grass)
        self.assertTrue(all(abs(item[1][1] - 250) > 6 for item in grass))
        self.assertFalse([item for item in self.statics(self.g.build([meadow], far=True)[2]) if 'grass' in item[0]])
        forest = self.statics(self.g.build([{'terrain': terrain(), 'areas': [patch('forest')]}])[1])
        self.assertTrue(any('grass' in item[0] for item in forest))
        self.assertTrue(any('_bush_' in item[0] for item in forest))
        self.assertTrue(any('_bush_' not in item[0] and 'grass' not in item[0] for item in forest))
        far = self.statics(self.g.build([{'terrain': terrain(), 'areas': [patch('forest', tags={'leaf_type': 'needleleaved'})]}], far=True)[2])
        self.assertTrue(far)
        self.assertTrue(all('scots_pine' in item[0] for item in far))
        rocks = self.statics(self.g.build([{'terrain': terrain(), 'areas': [patch('scree')]}])[1])
        self.assertTrue(rocks)
        self.assertTrue(all('rock' in item[0] for item in rocks))
        self.assertFalse(self.statics(self.g.build([{'terrain': terrain(), 'areas': [patch('scree')]}], far=True, maxRocks=0)[2]))

    def test_open_ground_gets_grass_and_flat_ground_stays_clear_of_rocks(self):
        open_ground = {'terrain': terrain()}
        near = self.statics(self.g.build([open_ground])[1])
        grass = [item for item in near if 'grass' in item[0]]
        trees = [item for item in near if 'grass' not in item[0] and 'rock' not in item[0]]
        self.assertTrue(grass)
        self.assertGreater(len(trees), 40)
        self.assertTrue(any('scots_pine' in item[0] for item in trees))
        self.assertTrue(any('scots_pine' not in item[0] for item in trees))
        self.assertFalse([item for item in near if 'rock' in item[0]])
        far = self.statics(self.g.build([open_ground], far=True)[2])
        self.assertFalse([item for item in far if 'grass' in item[0]])
        far_trees = [item for item in far if 'grass' not in item[0] and 'rock' not in item[0]]
        self.assertGreater(len(far_trees), 40)
        self.assertLessEqual(len(far_trees), 800)
        self.assertTrue(set(far_trees).issubset(set(trees)))
        steep = {'terrain': dict(terrain(), heights=[0, 3600, 0, 3600])}
        rocks = self.statics(self.g.build([steep])[1])
        self.assertTrue(rocks)
        self.assertTrue(all('rock' in item[0] for item in rocks))
        far_rocks = self.statics(self.g.build([steep], far=True)[2])
        self.assertTrue(far_rocks)
        self.assertLessEqual(len(far_rocks), 16)
        self.assertTrue(set(far_rocks).issubset(set(rocks)))

    def crowns(self, items):
        # trees only: not grass, clover, daisies or ferns (all from the groundcover folders), nor stones
        return [item for item in items if 'groundcover' not in item[0] and 'rock' not in item[0]]

    def test_open_ground_among_buildings_gets_groves_not_a_forest(self):
        # 30 x 30 m blocks every 60 m, past the tile too: a 25 % built-up share, like a city district
        houses = [dict(patch('building', (x, y, x + 30, y + 30), name=f'b{x}_{y}'), height=10)
                  for x in range(-160, 660, 60) for y in range(-160, 660, 60)]
        hill = self.crowns(self.statics(self.g.build([{'terrain': terrain()}])[1]))
        town = self.crowns(self.statics(self.g.build([{'terrain': terrain(), 'buildings': houses}])[1]))
        self.assertGreater(len(town), 100)
        self.assertLess(len(town), len(hill) / 2)
        self.assertFalse([item for item in town if 'scots_pine' in item[0]])
        for item in town:
            x, y = item[1][0], item[1][1]
            gap = min(math.hypot(max(h['rings'][0][0][0] - x, 0, x - h['rings'][0][2][0]),
                                 max(h['rings'][0][0][1] - y, 0, y - h['rings'][0][2][1])) for h in houses)
            self.assertGreaterEqual(gap, 3 - 1e-6)
        far = self.crowns(self.statics(self.g.build([{'terrain': terrain(), 'buildings': houses}], far=True)[2]))
        self.assertTrue(far)
        self.assertTrue(set(far).issubset(set(town)))

    def test_osm_tree_rows_are_planted_every_8_m_before_the_lattice(self):
        row = {'id': 'row', 'kind': 'tree_row', 'tags': {'natural': 'tree_row'},
               'points': [[10, 250, 100], [490, 250, 100]]}
        cell = {'terrain': terrain(), 'lines': [row]}
        near = self.crowns(self.statics(self.g.build([cell], groundTrees=False)[1]))
        self.assertEqual(len(near), 60)
        self.assertTrue(all(abs(item[1][1] - 250) < 1e-6 for item in near))
        xs = sorted(item[1][0] for item in near)
        self.assertTrue(all(abs(b - a - 8) < 1e-6 for a, b in zip(xs, xs[1:])))
        far = self.crowns(self.statics(self.g.build([cell], groundTrees=False, far=True, maxFarTrees=20)[2]))
        self.assertEqual(len(far), 20)
        self.assertTrue(set(far).issubset(set(near)))
        # rows spend the cap first: a capped tile keeps every row crown
        capped = self.crowns(self.statics(self.g.build([cell], maxTrees=100)[1]))
        self.assertEqual(len(capped), 100)
        self.assertTrue(set(near).issubset(set(capped)))


if __name__ == '__main__':
    unittest.main()
