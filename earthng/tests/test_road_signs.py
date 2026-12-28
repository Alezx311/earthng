"""Road signs (SIGNS, options.experimentalDetail): mapped nodes and what the roads at a node say."""
import math
import unittest

import fast_style
import test_generator

J = [250, 250, 10]
STYLES = test_generator.SOURCE.parent / 'signstyle.lua'


def arm(ident, end, highway='residential', **tags):
    return {'id': ident, 'nodes': ['j', ident], 'width': 8, 'tags': {'highway': highway, **tags},
            'points': [J, end]}


class Points(unittest.TestCase):
    def test_level_crossings_and_cameras_are_kept(self):
        self.assertIn('railway', fast_style.POINT_KEYS)
        self.assertEqual(fast_style.point_kind({'railway': 'level_crossing'}), 'level_crossing')
        self.assertEqual(fast_style.point_kind({'highway': 'speed_camera'}), 'speed_camera')
        self.assertIsNone(fast_style.point_kind({'railway': 'crossing'}), 'a footpath over the rails')


class CountrySignTests(unittest.TestCase):
    """A country's own faces (signstyle.lua): yellow diamonds, yellow triangles, MUTCD boards,
    Britain's roundel, the colours of town boards and street blades."""

    def setUp(self):
        self.h = test_generator.GeneratorTests()
        self.h.setUp()
        self.style = self.h.lua.execute(STYLES.read_text(encoding='utf8'))
        self.h.generator.setSignStyles(self.style)

    def build(self, roads, points=(), **opts):
        report = self.h.lua.table()
        opts.setdefault('experimentalDetail', True)
        scene = self.h.build([{'roads': roads, 'points': list(points)}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                             propSpacing=0, detailReport=report, **opts)[1]
        models = sorted(item.shape.split('italy_traf_sign_')[1][:-4] for item in scene['items'].values()
                        if item.streetKind == 'sign')
        return report, scene, models

    def tris(self, scene, material):
        return list(self.h.triangles(scene, 'e2rf_' + material))

    def bend(self):
        points = [[10, 100, 10], [200, 100, 10], [320, 100, 10], [370, 125, 10], [395, 170, 10], [400, 240, 10], [400, 480, 10]]
        return {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'secondary', 'maxspeed': '90'}, 'points': points}

    def limit_road(self, maxspeed):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'traffic_sign', 'pos': [250, 250, 10],
                'tags': {'traffic_sign': 'maxspeed', 'maxspeed': maxspeed, 'direction': 'forward'}}
        return [road], [node]

    def test_the_family_comes_from_the_pack_then_the_place(self):
        style = self.style
        country = style.country
        self.assertEqual(country('us-new-york'), 'US')
        self.assertEqual(country('ontario'), 'CA')
        self.assertEqual(country('kyiv-oblast'), 'UA')
        self.assertEqual(country('uk-wales'), 'GB')
        self.assertEqual(country('spot-london', 51.5, -0.12), 'GB')
        self.assertEqual(country('spot-innsbruck', 47.26, 11.39), 'AT')
        self.assertEqual(country('spot-belfast', 54.6, -5.93), 'GB', 'Northern Ireland is not Ireland')
        self.assertEqual(country('spot-dublin', 53.35, -6.26), 'IE')
        self.assertIsNone(country('spot-nowhere'))
        self.assertEqual(style.family('somewhere', self.h.table({'block': 'north-america'}))[0].warn, 'diamond')
        self.assertEqual(style.family('ukraine')[0].warn, 'triangle')

    # name, lat, lon: city centres; the pairs face each other over a river, a street or a bay
    CANADA = [('halifax', 44.65, -63.58), ('montreal', 45.50, -73.57), ('toronto', 43.65, -79.38),
              ('quebec city', 46.81, -71.21), ('vancouver', 49.28, -123.12), ('victoria', 48.43, -123.37),
              ('ottawa', 45.42, -75.70), ('winnipeg', 49.90, -97.14), ('fredericton', 45.96, -66.64),
              ('whitehorse', 60.72, -135.05), ('prince rupert', 54.315, -130.32)]
    AMERICA = [('boston', 42.36, -71.06), ('seattle', 47.61, -122.33), ('buffalo', 42.886, -78.878),
               ('rochester', 43.157, -77.61), ('burlington', 44.476, -73.212), ('bellingham', 48.75, -122.48),
               ('duluth', 46.787, -92.10), ('juneau', 58.30, -134.42), ('ketchikan', 55.342, -131.646),
               ('anchorage', 61.218, -149.90), ('point roberts', 48.985, -123.078), ('angle inlet', 49.345, -95.07)]
    PAIRS = [('windsor', 42.317, -83.040, 'detroit', 42.331, -83.046),
             ('niagara falls, on', 43.091, -79.075, 'niagara falls, ny', 43.0945, -79.050),
             ('sault ste. marie, on', 46.512, -84.334, 'sault ste. marie, mi', 46.495, -84.345),
             ('st. stephen', 45.193, -67.277, 'calais', 45.187, -67.279),
             ('edmundston', 47.364, -68.325, 'madawaska', 47.355, -68.332),
             ('fort frances', 48.611, -93.396, 'international falls', 48.600, -93.408),
             ('white rock', 49.021, -122.802, 'blaine', 48.994, -122.747),
             ('sarnia', 42.974, -82.406, 'port huron', 42.971, -82.425),
             ('campobello', 44.886, -66.957, 'lubec', 44.861, -66.984),
             ('stewart', 55.936, -129.990, 'hyder', 55.912, -130.025)]

    def test_canada_and_the_us_part_at_their_boundary(self):
        # the US boxes hold southern Canada too: a pack whose id says nothing read as American there
        america = self.h.table({'block': 'north-america'})
        rows = [(n, lat, lon, 'CA') for n, lat, lon in self.CANADA] + [(n, lat, lon, 'US') for n, lat, lon in self.AMERICA]
        for ca, a, b, us, c, d in self.PAIRS:
            rows += [(ca, a, b, 'CA'), (us, c, d, 'US')]
        for name, lat, lon, iso in rows:
            for ident in ('spot-001', 'live', '', None):       # none of them names a country
                with self.subTest(place=name, id=ident):
                    family, found = self.style.family(ident, america, lat, lon)
                    self.assertEqual((found, family.limit), (iso, iso.lower()))

    def test_a_pack_that_names_its_country_is_not_asked_where_it_is(self):
        country = self.style.country
        for ident, iso in (('ontario', 'CA'), ('nova-scotia', 'CA'), ('canada', 'CA'), ('canada-quebec', 'CA'),
                           ('spot-quebec', 'CA'), ('us-new-york', 'US'), ('us-washington', 'US'), ('california', 'US')):
            for lat, lon in ((43.65, -79.38), (42.36, -71.06), (None, None)):
                self.assertEqual(country(ident, lat, lon), iso, (ident, lat, lon))
        # nothing said and no place: the look's own family, no country
        family, iso = self.style.family('spot-001', self.h.table({'block': 'north-america'}))
        self.assertEqual((family.limit, iso), ('us', None))

    def test_the_boundary_only_parts_canada_from_the_us(self):
        # a point's answer is its first box's, as before; the line turns some of the US into Canada
        boxes = [list(b.values()) for b in self.style.BOXES.values()]
        turned = 0
        for lat in range(-60, 84, 3):
            for lon in range(-179, 180, 3):
                first = next((b[0] for b in boxes if b[1] <= lon <= b[3] and b[2] <= lat <= b[4]), None)
                found = self.style.country('spot-001', lat, lon)
                if first == 'US' and found == 'CA':
                    turned += 1
                else:
                    self.assertEqual(found, first, (lat, lon))
        self.assertGreater(turned, 10)
        self.assertEqual(self.style.country('spot-001', 32.5, -117.0), 'US')     # Tijuana's box, as it was

    def test_a_tile_says_maximum_in_toronto_and_speed_limit_in_buffalo(self):
        def letters(country, lat, lon):
            # geo: x0, y0, lon0, lat0 and the degrees of a metre east and north (BLD.lonlat)
            geo = [0, 0, lon, lat, 1 / 80000, 0, 0, 1 / 111320]
            _, scene, _ = self.build(*self.limit_road('50'), country=country, geo=geo,
                                     look={'block': 'north-america'})
            return len(self.tris(scene, 'glyphs_dark')) // 2
        toronto, buffalo = (43.65, -79.38), (42.886, -78.878)
        maximum, speed_limit = len('MAXIMUM' '50'), len('SPEED' 'LIMIT' '50')
        self.assertEqual(letters('spot-001', *toronto), maximum)
        self.assertEqual(letters('spot-001', *buffalo), speed_limit)
        self.assertEqual(letters('live', *toronto), maximum)
        self.assertEqual(letters('us-new-york', *toronto), speed_limit, 'the pack has the word')
        self.assertEqual(letters('ontario', *buffalo), maximum)

    def test_a_bend_in_america_is_a_yellow_diamond(self):
        report, scene, models = self.build([self.bend()], country='us-nevada')
        self.assertFalse([m for m in models if m.startswith('warn_')], 'no Italian triangle')
        self.assertEqual((report.signs.curve_l, report.signs.curve_r), (1, 1))
        self.assertTrue(self.tris(scene, 'sign_yellow'))
        self.assertTrue(self.tris(scene, 'sign_black'), 'the black edge and arrow')
        # in Ukraine the game's own triangle stands
        _, scene, models = self.build([self.bend()], country='ukraine')
        self.assertIn('warn_bend_l', models)
        self.assertFalse(self.tris(scene, 'sign_yellow'))

    def test_sweden_warns_on_yellow_triangles_and_limits_on_yellow_discs(self):
        report, scene, models = self.build([self.bend()], country='sweden')
        self.assertFalse([m for m in models if m.startswith('warn_')])
        self.assertTrue(self.tris(scene, 'sign_yellow'))
        self.assertTrue(self.tris(scene, 'paint_red'), 'the red rim of the triangle')
        report, scene, models = self.build(*self.limit_road('50'), country='sweden')
        self.assertNotIn('speed_50', models, 'the white disc of the game is not Swedish')
        self.assertEqual(report.signs.limit, 1)
        self.assertTrue(self.tris(scene, 'sign_yellow'))

    def test_america_has_no_priority_road_and_yields_in_words(self):
        roads = [arm('w', [0, 250, 10], 'primary'), arm('e', [500, 250, 10], 'primary'), arm('s', [250, 0, 10], 'residential')]
        report, scene, models = self.build(roads, country='us-ohio')
        self.assertNotIn('priorityroad', models)
        self.assertNotIn('give_way', models)
        self.assertEqual(report.signs.give_way, 1)
        self.assertTrue(self.tris(scene, 'glyphs_red'), 'YIELD')
        self.assertIsNone(report.signs.priority)

    def test_poland_gives_way_on_a_yellow_triangle(self):
        # issue #42: Poland's A-7 (and Sweden's, Finland's) has a yellow field
        roads = [arm('w', [0, 250, 10], 'primary'), arm('e', [500, 250, 10], 'primary'), arm('s', [250, 0, 10], 'residential')]
        report, scene, models = self.build(roads, country='poland')
        self.assertNotIn('give_way', models, "not the game's white triangle")
        self.assertEqual(report.signs.give_way, 1)
        self.assertTrue(self.tris(scene, 'sign_yellow'))
        self.assertTrue(self.tris(scene, 'paint_red'))
        self.assertFalse(self.tris(scene, 'glyphs_red'), 'no word on it')
        _, scene, models = self.build(roads, country='ukraine')
        self.assertIn('give_way', models)

    def test_canada_says_it_without_words(self):
        # Manitoba's Traffic Sign Pamphlet 2024: RA-2 yield, RB-23, RB-21, RB-31, RA-4 carry no word
        roads = [arm('w', [0, 250, 10], 'primary'), arm('e', [500, 250, 10], 'primary'), arm('s', [250, 0, 10], 'residential')]
        report, scene, models = self.build(roads, country='canada')
        self.assertNotIn('give_way', models)
        self.assertEqual(report.signs.give_way, 1)
        self.assertTrue(self.tris(scene, 'paint_red'))
        self.assertFalse(self.tris(scene, 'glyphs_red'), 'no YIELD')
        S = self.h.generator.SIGNS
        faces = {kind: S.faceOf(kind) for kind in ('give_way', 'noentry', 'oneway', 'no_overtaking', 'crossing', 'dead_end')}
        self.assertEqual(faces, {'give_way': 'yield_ca', 'noentry': 'noentry_ca', 'oneway': 'oneway_ca',
                                 'no_overtaking': 'nopass_ca', 'crossing': 'ped_ca', 'dead_end': 'noexit_ca'})
        self.build(roads, country='quebec')
        self.assertFalse(S.faceOf('dead_end'), 'no English words in Quebec')
        self.assertEqual(S.faceOf('give_way'), 'yield_ca')
        self.assertEqual(S.faceOf('stop_sign'), 'stop_fr')
        self.assertTrue(self.tris(self.drawn('stop_fr'), 'glyphs'), 'ARRÊT')
        # as before in the United States, and where the player wants the look as it was
        _, scene, _ = self.build(roads, country='us-ohio')
        self.assertTrue(self.tris(scene, 'glyphs_red'), 'YIELD')
        _, scene, _ = self.build(roads, country='canada', realStyle=False)
        self.assertTrue(self.tris(scene, 'glyphs_red'))

    def drawn(self, face, request=None):
        mesh = self.h.generator.collect(self.h.table([-10, -10, 10, 10]), 'face_' + face)
        self.h.generator.SIGNS.drawAmerican(mesh, 0, 0, 0, 0, face, self.h.table(request or {}))
        mesh.finish()
        return self.h.table({'items': mesh['items']})

    def facing(self, scene, material):
        """(x, y) each triangle of a material looks along, to a tenth"""
        out = set()
        for a, b, c in self.h.triangles(scene, 'e2rf_' + material):
            u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2])
            l = math.hypot(*n) or 1
            out.add((round(n[0] / l, 1) + 0.0, round(n[1] / l, 1) + 0.0))
        return out

    def test_a_canadian_one_way_sign_faces_the_cross_traffic(self):
        # Ontario Traffic Manual, Book 5: "facing the traffic moving perpendicular to the one-way street"
        S = self.h.generator.SIGNS
        S.symbols = 'en'
        front = self.facing(self.drawn('yield_ca'), 'paint_red')
        self.assertEqual(len(front), 1, 'the yield sign faces its own driver only')
        scene = self.drawn('oneway_ca')
        sides = self.facing(scene, 'sign_white')
        self.assertEqual({abs(s[0]) for s in sides}, {1.0})
        self.assertEqual(len(sides), 2, 'both faces')
        # both arrows point with the traffic (+y): the tip is the farthest white along the street
        for sign in (-1, 1):
            tips = [p for t in self.h.triangles(scene, 'e2rf_sign_white') for p in t if p[0] * sign > 0]
            top = max(tips, key=lambda p: p[1])
            low = [p for p in tips if p[1] < min(q[1] for q in tips) + .01]
            self.assertAlmostEqual(top[2], S.own.z, delta=.01)
            self.assertGreater(max(p[2] for p in low) - min(p[2] for p in low), .05, 'the blunt end is behind')

    def test_a_crosswalk_sign_is_double_sided_on_a_two_way_street(self):
        self.h.generator.SIGNS.symbols = 'en'
        self.assertEqual(len(self.facing(self.drawn('ped_ca'), 'sign_white')), 1)
        both = self.drawn('ped_ca', {'both': True})
        self.assertEqual(len(self.facing(both, 'sign_white')), 2)
        # the walker of either face steps towards the lanes, on the driver's left (-x)
        heads = [p for t in self.h.triangles(both, 'e2rf_sign_black') for p in t if p[2] > 2.45 + .75 * .3 and abs(p[0]) < .1]
        self.assertTrue(heads)
        self.assertLess(sum(p[0] for p in heads) / len(heads), 0)

    def crosswalk(self, *extra, **tags):
        road = {'id': 'a', 'nodes': ['x', 'k', 'y'], 'width': 8, 'tags': {'highway': 'tertiary', **tags},
                'points': [[0, 250, 10], [150, 250, 10], [250, 250, 10], [500, 250, 10]]}
        points = [{'id': 'z1', 'kind': 'crossing', 'tags': {'highway': 'crossing', 'crossing': 'zebra'}, 'pos': [150, 250, 10]}]
        return [road], points + list(extra)

    def test_no_crosswalk_sign_where_a_light_or_a_stop_holds_the_traffic(self):
        # Saskatoon's pedestrian crossings policy; the paint stays
        count = lambda country, *extra: self.build(*self.crosswalk(*extra), country=country)[0].signs.crossing or 0
        self.assertEqual(count('saskatchewan'), 2)
        stop = {'id': 's1', 'kind': 'stop_sign', 'tags': {'highway': 'stop', 'direction': 'forward'}, 'pos': [150, 250, 10]}
        self.assertEqual(count('saskatchewan', stop), 0)
        far = {**stop, 'pos': [250, 250, 10]}
        self.assertEqual(count('saskatchewan', far), 2, 'a stop 100 m on holds nobody here')
        self.assertEqual(count('us-ohio', stop), 2, 'as before elsewhere')
        light = {'id': 'l1', 'kind': 'signal', 'tags': {'highway': 'traffic_signals'}, 'pos': [150, 250, 10]}
        self.assertEqual(count('saskatchewan', light), 0)

    def test_the_pole_stands_behind_the_face(self):
        # issue #41: a pole round y = 0 stood 4 cm before the face's back (y -0.02)
        S = self.h.generator.SIGNS
        back = S.own.back
        draws = {
            'warn': lambda m: S.drawWarn(m, 0, 0, 0, 0, 'curve_l', 'triangle'),
            'diamond': lambda m: S.drawWarn(m, 0, 0, 0, 0, 'curve_l', 'diamond'),
            'limit': lambda m: S.drawLimit(m, 0, 0, 0, 0, 20),
            'yield': lambda m: S.drawAmerican(m, 0, 0, 0, 0, 'yield_yellow'),
            'rail': lambda m: S.drawRail(m, 0, 0, 0, 0),
            **{f: (lambda m, f=f: S.drawAmerican(m, 0, 0, 0, 0, f)) for f in ('yield_ca', 'stop_fr', 'noentry_ca', 'nopass_ca', 'ped_ca', 'noexit_ca')},
        }
        for name, draw in draws.items():
            mesh = self.h.generator.collect(self.h.table([-10, -10, 10, 10]), 'pole_' + name)
            draw(mesh)
            mesh.finish()
            nearest = min(p[1] for t in self.h.triangles(self.h.table({'items': mesh['items']}), 'e2rf_yard') for p in t)
            face = min(p[1] for t in self.h.triangles(self.h.table({'items': mesh['items']})) for p in t)
            self.assertGreaterEqual(nearest, back - 1e-6, name)
            self.assertLess(face, back, name)

    def test_britain_says_its_limit_on_a_roundel_without_miles(self):
        _, scene, _ = self.build(*self.limit_road('30 mph'), country='united-kingdom')
        self.assertTrue(self.tris(scene, 'paint_red'), 'the red ring')
        # the US board for the same tag in America: letters, no ring
        _, scene, _ = self.build(*self.limit_road('30 mph'), country='us-new-york')
        self.assertFalse(self.tris(scene, 'paint_red'))
        self.assertTrue(self.tris(scene, 'glyphs_dark'))

    def test_a_german_town_board_is_yellow_and_american_blades_green(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'traffic_sign', 'pos': [250, 250, 10],
                'tags': {'traffic_sign': 'city_limit', 'direction': 'forward', 'name': 'Bonn'}}
        _, scene, _ = self.build([road], [node], country='germany')
        self.assertTrue(self.tris(scene, 'sign_yellow'))
        self.assertFalse(self.tris(scene, 'sign_white'))
        roads = [arm('w', [0, 250, 10], 'residential', name='Main Street'), arm('e', [500, 250, 10], 'residential', name='Main Street'),
                 arm('s', [250, 0, 10], 'residential', name='Oak Lane')]
        _, scene, _ = self.build(roads, country='us-ohio')
        self.assertTrue(self.tris(scene, 'sign_green'))
        self.assertFalse(self.tris(scene, 'plate'))


class RoadSignTests(unittest.TestCase):
    def setUp(self):
        self.h = test_generator.GeneratorTests()
        self.h.setUp()

    def signs(self, roads, points=(), **opts):
        cells = [{'roads': roads, 'points': list(points)}]
        opts.setdefault('experimentalDetail', True)
        scene = self.h.build(cells, 0, 0, terrainStep=100, maxTrees=0, maxGrass=0, propSpacing=0, **opts)[1]
        out = []
        for item in scene['items'].values():
            if item.streetKind == 'sign':
                yaw = 2 * math.atan2(item.rot[3], item.rot[4])
                out.append((item.shape.split('italy_traf_sign_')[1][:-4], item.pos[1], item.pos[2], yaw))
        return sorted(out)

    def counts(self, roads, points=(), **opts):
        report = self.h.lua.table()
        self.h.build([{'roads': roads, 'points': list(points)}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                     propSpacing=0, detailReport=report, experimentalDetail=True, **opts)
        return dict(report.signs.items()) if report.signs else {}

    def t_junction(self, minor='residential', **extra):
        return [arm('w', [0, 250, 10], 'primary'), arm('e', [500, 250, 10], 'primary'),
                arm('s', [250, 0, 10], minor, **extra)]

    def test_off_by_default(self):
        self.assertEqual(self.signs(self.t_junction(), experimentalDetail=False), [])

    def test_a_side_street_gives_way_and_the_main_road_is_signed(self):
        signs = self.signs(self.t_junction())
        kinds = [s[0] for s in signs]
        self.assertEqual(kinds.count('give_way'), 1)
        self.assertEqual(kinds.count('priorityroad'), 2)
        give = [s for s in signs if s[0] == 'give_way'][0]
        # on the right of who drives north up the side street, short of the junction, facing south
        self.assertTrue(254 < give[1] < 258, give)
        self.assertTrue(235 < give[2] < 250, give)
        self.assertAlmostEqual(math.sin(give[3]), 0, places=3)
        self.assertGreater(math.cos(give[3]), .99)
        for _, x, y, yaw in [s for s in signs if s[0] == 'priorityroad']:
            # beside the main road, out of the carriageway, turned to the approach
            self.assertTrue(abs(y - 250) > 4.2, (x, y))
            # the face looks away from the junction, at the driver coming up to it
            fx, fy = -math.sin(yaw), -math.cos(yaw)
            self.assertGreater(fx * (x - 250), 0, (x, y, yaw))

    def test_no_priority_signs_where_crossings_have_lights_or_roads_are_equal(self):
        lights = [{'id': 'c1', 'kind': 'crossing', 'tags': {'highway': 'crossing', 'crossing': 'traffic_signals'},
                   'pos': [250, 230, 10]}]
        self.assertFalse([s for s in self.signs(self.t_junction(), lights) if s[0] in ('give_way', 'priorityroad')])
        equal = [arm('w', [0, 250, 10]), arm('e', [500, 250, 10]), arm('s', [250, 0, 10])]
        self.assertEqual(self.signs(equal), [])
        # a service way out of a yard is not signed either
        self.assertFalse([s for s in self.signs(self.t_junction('service')) if s[0] == 'give_way'])

    def test_a_mapped_give_way_node_stands_once(self):
        node = {'id': 'g1', 'kind': 'give_way', 'tags': {'highway': 'give_way'}, 'pos': [250, 0 + 230, 10]}
        roads = self.t_junction()
        roads[2]['points'] = [J, [250, 230, 10], [250, 0, 10]]
        kinds = [s[0] for s in self.signs(roads, [node])]
        self.assertEqual(kinds.count('give_way'), 1)

    def test_explicit_sign_codes_are_conservative(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'traffic_sign', 'tags': {'traffic_sign': 'UA:2.2', 'direction': 'forward'},
                'pos': [250, 250, 10]}
        self.assertEqual([s[0] for s in self.signs([road], [node])], ['stop'])
        node['tags']['traffic_sign'] = 'US:R1-1'
        self.assertEqual([s[0] for s in self.signs([road], [node])], ['stop'])
        node['tags']['traffic_sign'] = 'XX:999'
        self.assertEqual(self.signs([road], [node]), [])

    def test_a_code_and_its_number_make_a_limit(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'traffic_sign', 'tags': {'traffic_sign': 'DE:274-50', 'direction': 'forward'}, 'pos': [250, 250, 10]}
        self.assertEqual([s[0] for s in self.signs([road], [node])], ['speed_50'])
        node['tags']['traffic_sign'] = 'UA:3.29[60]'
        self.assertEqual([s[0] for s in self.signs([road], [node])], ['speed_60'])
        node['tags'].update({'traffic_sign': 'maxspeed', 'maxspeed': '100'})
        self.assertEqual([s[0] for s in self.signs([road], [node])], ['speed_100'])

    def drawn(self, roads, points=(), material='e2rf_glyphs_dark'):
        report = self.h.lua.table()
        scene = self.h.build([{'roads': roads, 'points': list(points)}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                             propSpacing=0, detailReport=report, experimentalDetail=True)[1]
        return report, list(self.h.meshes(scene, material))

    def test_a_limit_the_game_has_no_model_of_is_drawn(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'traffic_sign', 'tags': {'traffic_sign': 'DE:274-70', 'direction': 'forward'}, 'pos': [250, 250, 10]}
        report, meshes = self.drawn([road], [node])
        self.assertEqual(report.signs.limit, 1)
        self.assertTrue(meshes, 'the digits')

    def test_a_sign_mapped_beside_the_road_faces_those_on_its_side(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [400, 250, 10]]}
        south = {'id': 's', 'kind': 'traffic_sign', 'tags': {'traffic_sign': 'stop'}, 'pos': [250, 243, 10]}
        signs = self.signs([road], [south])
        self.assertEqual([s[0] for s in signs], ['stop'])
        self.assertLess(signs[0][2], 250, 'on the right of who drives east')
        north = {'id': 's', 'kind': 'traffic_sign', 'tags': {'traffic_sign': 'stop'}, 'pos': [250, 257, 10]}
        self.assertGreater(self.signs([road], [north])[0][2], 250)

    def test_a_crossing_of_two_named_streets_says_their_names_once(self):
        roads = [arm('w', [0, 250, 10], 'residential', name='Main Street'), arm('e', [500, 250, 10], 'residential', name='Main Street'),
                 arm('s', [250, 0, 10], 'residential', name='Oak Lane')]
        report, meshes = self.drawn(roads, material='e2rf_plate')
        self.assertEqual(report.signs.names, 1)
        self.assertTrue(meshes)

    def test_one_name_alone_is_no_crossing_of_names(self):
        roads = [arm('w', [0, 250, 10], 'residential', name='Main Street'), arm('e', [500, 250, 10], 'residential', name='Main Street'),
                 arm('s', [250, 0, 10], 'residential')]
        self.assertEqual(self.drawn(roads, material='e2rf_plate')[1], [])

    def test_a_town_is_named_where_a_mapped_sign_says_so(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'traffic_sign', 'tags': {'traffic_sign': 'city_limit', 'direction': 'forward', 'name': 'Bucha'}, 'pos': [250, 250, 10]}
        self.assertEqual(self.drawn([road], [node], 'e2rf_sign_white')[0].signs.town, 1)
        # its letters 0.34 m tall, read from the car
        scene = self.h.build([{'roads': [road], 'points': [node]}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                             propSpacing=0, experimentalDetail=True)[1]
        letters = list(self.h.triangles(scene, 'e2rf_glyphs_dark'))
        self.assertEqual({round(max(p[2] for p in t) - min(p[2] for p in t), 3) for t in letters}, {.34})

    def test_a_name_in_letters_the_atlas_lacks_signs_its_english_name(self):
        # (5.12) a Greek name drew only spaces: the board said nothing
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        def letters(**tags):
            node = {'id': 's', 'kind': 'traffic_sign', 'pos': [250, 250, 10],
                    'tags': {'traffic_sign': 'city_limit', 'direction': 'forward', **tags}}
            return len(self.drawn([road], [node])[1])
        self.assertEqual(letters(name='Αθήνα'), 0)
        self.assertGreater(letters(name='Αθήνα', **{'name:en': 'Athens'}), 0)
        self.assertGreater(letters(name='Буча', **{'name:en': 'Bucha'}), 0)
        # a letter or two short keeps its own name: Köln is no Cologne, and its ö is set as o (#50)
        scene = self.h.build([{'roads': [road], 'points': [{'id': 's', 'kind': 'traffic_sign', 'pos': [250, 250, 10],
                              'tags': {'traffic_sign': 'city_limit', 'direction': 'forward', 'name': 'Köln',
                                       'name:en': 'Cologne'}}]}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                             propSpacing=0, experimentalDetail=True)[1]
        self.assertEqual(len(list(self.h.triangles(scene, 'e2rf_glyphs_dark'))), 4 * 2)

    def test_a_bend_out_of_town_is_warned_of_on_its_own_side(self):
        # east, then round to the north: a left-hander for who drives it east
        points = [[10, 100, 10], [200, 100, 10], [320, 100, 10], [370, 125, 10], [395, 170, 10], [400, 240, 10], [400, 480, 10]]
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'secondary', 'maxspeed': '90'}, 'points': points}
        kinds = sorted(s[0] for s in self.signs([road]))
        self.assertIn('warn_bend_l', kinds)
        self.assertIn('warn_bend_r', kinds)

    def test_a_town_street_of_the_same_shape_has_no_warning(self):
        points = [[10, 100, 10], [200, 100, 10], [320, 100, 10], [370, 125, 10], [395, 170, 10], [400, 240, 10], [400, 480, 10]]
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'}, 'points': points}
        self.assertEqual(self.signs([road]), [])

    def test_a_turn_off_the_road_into_a_lower_limit_is_signed_once(self):
        roads = [arm('w', [0, 250, 10], 'primary', maxspeed='50'), arm('e', [500, 250, 10], 'primary', maxspeed='50'),
                 arm('s', [250, 0, 10], 'residential', maxspeed='30')]
        kinds = [s[0] for s in self.signs(roads)]
        self.assertEqual(kinds.count('speed_30'), 1)
        self.assertEqual(kinds.count('speed_50'), 0)

    def test_on_the_left_of_the_road_a_sign_stands_on_the_left(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential', 'oneway': 'yes'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        node = {'id': 's', 'kind': 'give_way', 'tags': {'direction': 'forward'}, 'pos': [250, 250, 10]}
        self.assertLess(self.signs([road], [node])[0][2], 250)
        self.assertGreater(self.signs([road], [node], leftHand=True)[0][2], 250)

    def test_who_drives_on_the_left(self):
        left = lambda id, block: self.h.generator.keepsLeft(id, self.h.table({'block': block}))
        self.assertTrue(left('spot-london', 'british'))
        self.assertTrue(left('zanzibar', 'general'))
        self.assertTrue(left('new-zealand', 'general'))
        self.assertFalse(left('ukraine', 'postsoviet'))
        self.assertFalse(left('california', 'general'))
        for id in ('uk', 'uk-london-south-east', 'uk-northern-ireland', 'uk-wales', 'europe-great-britain',
                   'guernsey-jersey', 'south-africa', 'new-south-wales', 'india', 'zambia'):
            self.assertTrue(left(id, 'general'), id)
        # a region of such a country is a pack of its own, and its id does not name the country
        for id in ('hokkaido', 'chubu', 'queensland', 'victoria', 'northern-territory', 'java'):
            self.assertTrue(left(id, 'general'), id)
        # a word is whole parts of the id: Indiana is not India, New Jersey is not the island
        for id in ('indiana', 'us-indiana', 'new-jersey', 'us-new-jersey', 'kyiv-oblast', 'new-york',
                   'germany-berlin', 'nigeria', 'ukraine', ''):
            self.assertFalse(left(id, 'general'), id)

    def test_what_a_maxspeed_says(self):
        def limit(v):
            out = self.h.generator.limit(self.h.table({'maxspeed': v}))
            return () if out is None else out if isinstance(out, tuple) else (out,)
        self.assertEqual(limit('50'), (50, 50, False))
        self.assertEqual(limit('50 km/h'), (50, 50, False))
        self.assertEqual(limit('50;30'), (50, 50, False))
        kmh, shown, mph = limit('30 mph')
        self.assertEqual((round(kmh, 1), shown, mph), (48.3, 30, True))
        self.assertEqual(limit('RU:urban'), (60, 60, False))
        self.assertEqual(limit('UA:urban'), (50, 50, False))
        self.assertEqual(limit('RO:rural'), (90, 90, False))
        kmh, shown, mph = limit('GB:nsl_single')
        self.assertEqual((round(kmh, 1), shown, mph), (96.5, 60, True))
        # no limit: driven at 130, no number to show
        self.assertEqual(limit('none'), (130,))
        self.assertEqual(limit('DE:motorway'), (130,))
        for nothing in ('', 'signals', 'variable', '0', '50 knots'):
            self.assertEqual(limit(nothing), (), nothing)

    def test_a_level_crossing_has_its_cross_on_both_ways(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        counts = self.counts([road], [{'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [250, 250, 10]}])
        self.assertEqual(counts['rail'], 2)

    def test_out_of_town_a_level_crossing_is_warned_of(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'secondary', 'maxspeed': '90'},
                'points': [[0, 250, 10], [250, 250, 10], [499, 250, 10]]}
        counts = self.counts([road], [{'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [250, 250, 10]}])
        self.assertEqual(counts['danger'], 2)

    def railway(self, *crossings, country=None, highway='residential', **opts):
        """A road east over a railway at each (x, tags), and what is drawn: report, {material: vertices}."""
        self.h.generator.setSignStyles(self.h.lua.execute(STYLES.read_text(encoding='utf8')))
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': opts.pop('width', 8), 'tags': {'highway': highway, **opts.pop('tags', {})},
                'points': [[100, 250, 10], *([x, 250, 10] for x, _ in crossings), [480, 250, 10]]}
        points = [{'id': f'x{x}', 'kind': 'level_crossing', 'tags': tags, 'pos': [x, 250, 10]} for x, tags in crossings]
        report = self.h.lua.table()
        scene = self.h.build([{'roads': [road], 'points': points, 'lines': opts.pop('lines', [])}], 0, 0, terrainStep=100, maxTrees=0,
                             maxGrass=0, propSpacing=0, detailReport=report, experimentalDetail=True, signCountry=country, **opts)[1]
        found = {}
        for item in scene['items'].values():
            for mesh in item.meshes.values() if item.kind == 'proc' and item.meshes else ():
                found.setdefault(mesh.material.removeprefix('e2rf_'), []).extend(
                    (v.x + item.pos[1], v.y + item.pos[2], v.z + item.pos[3]) for v in mesh.verts.values())
        places = sorted((round(report[k].x), round(report[k].y)) for k in range(1, len(report) + 1) if report[k].kind == 'sign_rail')
        return dict(report.signs.items()), places, found

    def test_a_mapped_gate_and_its_lights_stand_open_beside_the_road(self):
        _, places, plain = self.railway((250, {}))
        self.assertEqual(places, [(244, 244), (256, 256)])       # 2.1 m off a road without a kerb
        self.assertNotIn('lens_dark', plain)
        _, _, lit = self.railway((250, {'crossing:light': 'yes'}))
        self.assertTrue(lit['lens_dark'])
        top = max(z for _, _, z in lit['yard'])
        self.assertLess(top, 14)
        _, _, gated = self.railway((250, {'crossing:barrier': 'half'}))
        self.assertTrue(gated['lens_dark'], 'a gate has its lights')
        self.assertGreater(max(z for _, _, z in gated['yard']), top)
        # a raised arm keeps off the lanes (the road is 246..254)
        self.assertFalse([p for p in gated['yard'] if 246.5 < p[1] < 253.5 and 200 < p[0] < 300])
        self.assertNotIn('lens_dark', self.railway((250, {'crossing:barrier': 'no', 'crossing:light': 'no'}))[2])

    def test_a_crossing_in_a_bend_the_road_is_rounded_at_has_its_signs(self):
        def signs(at, **opts):
            road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                    'points': [[100, 250, 10], [250, 250, 10], [350, 350, 10], [350, 450, 10]]}
            return self.counts([road], [{'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [*at, 10]}], **opts).get('rail', 0)
        self.assertEqual(signs((250, 250)), 2)
        self.assertEqual(signs((250, 250), realStyle=False), 0, 'as it was')
        self.assertEqual(signs((250, 258)), 0, 'a path beside the road')

    def test_two_tracks_are_one_crossing(self):
        counts, places, _ = self.railway((250, {}), (254, {'crossing:barrier': 'yes'}))
        self.assertEqual((counts['rail'], places), (2, [(244, 243), (260, 257)]))
        self.assertEqual(self.railway((250, {}), (300, {}))[0]['rail'], 4)
        # the picture as it was before stays so
        self.assertEqual(self.railway((250, {}), (254, {}), realStyle=False)[0]['rail'], 4)

    def test_the_arm_reaches_the_middle_of_a_road_and_across_a_one_way_one(self):
        def high(tags, **road):
            return max(z for _, _, z in self.railway((250, tags), tags=road)[2]['yard'])
        half = high({'crossing:barrier': 'half'})
        self.assertGreater(high({'crossing:barrier': 'full'}), half + 3)
        self.assertGreater(high({'crossing:barrier': 'half'}, oneway='yes'), half + 3)

    def test_canada_and_the_us_have_their_own_cross_and_warning(self):
        gear = {'crossing:light': 'yes'}
        us, ca, de = (self.railway((250, gear), country=c, highway='secondary', tags={'maxspeed': '90'})
                      for c in ('us', 'canada', 'germany'))
        self.assertEqual([c[0].get('rail_ahead') for c in (us, ca, de)], [2, 2, None])
        self.assertEqual(de[0]['danger'], 2)
        self.assertNotIn('paint_red', us[2])
        for found in (us[2], ca[2]):
            self.assertTrue(found['sign_yellow'] and found['sign_black'] and found['sign_white'])
        self.assertTrue(ca[2]['paint_red'])
        self.assertIn('glyphs_dark', us[2])
        self.assertNotIn('glyphs_dark', ca[2])

    def test_a_north_american_crossing_has_the_official_sizes(self):
        def near(found, material):
            return [(round(x - 243.98, 3), round(y - 243.9, 3), z - low) for x, y, z in found.get(material, ()) if x < 245 and y < 246]
        for country, middle in (('canada', 2.5), ('us', 2.74)):
            plain = self.railway((250, {}), country=country)[2]
            low = min(z for x, y, z in plain['yard'] if x < 245 and y < 246)
            white = [z for *_, z in near(plain, 'sign_white')]
            self.assertAlmostEqual(min(white) - .3, 0, delta=.05, msg='the strip on the post')
            cross = near(plain, 'paint_red' if country == 'canada' else 'sign_white')
            top = max(z for *_, z in cross)
            self.assertAlmostEqual(top, middle + .61 * .707 + (.1 if country == 'canada' else .114) * .707, delta=.03)
            wide = [y for _, y, z in cross if z > middle]
            self.assertAlmostEqual(max(wide) - min(wide), 2 * (top - middle), delta=.03, msg='at right angles')
        lit = self.railway((250, {'crossing:light': 'yes'}), country='canada')[2]
        low = min(z for x, y, z in lit['yard'] if x < 246 and y < 246)
        self.assertAlmostEqual(min(z for x, y, z in lit['lens_dark'] if x < 246 and y < 246) - low, 2.7 - .15, delta=.03)

    def test_the_number_of_tracks_is_told_in_north_america_alone(self):
        def ink(country, *at):
            return len(self.railway(*((x, {}) for x in at), country=country)[2].get('glyphs_red' if country == 'canada' else 'glyphs_dark', []))
        self.assertEqual((ink('canada', 250), ink('germany', 250, 254)), (0, 0))
        self.assertGreater(ink('canada', 250, 254), 0)
        self.assertGreater(ink('us', 250, 254), ink('us', 250))

    def test_a_wide_one_way_road_has_gates_on_both_sides_and_a_wide_two_way_one_lamps_over_it(self):
        gates = {'crossing:barrier': 'half'}
        one = {'oneway': 'yes', 'lanes': '2'}
        self.assertEqual(self.railway((250, gates), country='canada', tags=one)[1], [(244, 243), (244, 257)])
        self.assertEqual(self.railway((250, gates), country='germany', tags=one)[1], [(244, 243)])
        width = lambda w: self.railway((250, {'crossing:light': 'yes'}), country='canada', width=w)[2]['lens_dark']
        over = lambda found: [p for p in found if abs(p[1] - 250) < 4 and p[2] > min(q[2] for q in found) + 2]
        self.assertFalse(over(width(8)))
        self.assertTrue(over(width(16)))

    def test_a_road_cut_in_two_at_the_track_has_both_its_posts(self):
        self.h.generator.setSignStyles(self.h.lua.execute(STYLES.read_text(encoding='utf8')))
        half = lambda name, a, b: {'id': name, 'nodes': [name + '0', name + '1'], 'width': 8, 'tags': {'highway': 'residential'},
                                   'points': [[a, 250, 10], [b, 250, 10]]}
        line = {'id': 't', 'kind': 'rail', 'tags': {'railway': 'rail'}, 'points': [[250, 150, 10], [250, 350, 10]]}
        report = self.h.lua.table()
        self.h.build([{'roads': [half('p', 100, 250), half('q', 250, 480)], 'lines': [line], 'points': [
            {'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [250, 250, 10]}]}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
            propSpacing=0, detailReport=report, experimentalDetail=True, signCountry='canada')
        self.assertEqual(sorted((round(q.x), round(q.y)) for q in report.values() if getattr(q, 'kind', None) == 'sign_rail'),
                         [(244, 244), (256, 256)])

    def test_a_crossing_by_a_seam_has_both_its_posts_each_drawn_by_one_tile(self):
        # Onslow Road near Truro: 7.5 m past a tile's edge, and the post before it on the edge's other side
        import country_format as binary
        lua, h = self.h.lua, self.h
        h.generator.setSignStyles(lua.execute(STYLES.read_text(encoding='utf8')))
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'}, 'points': [[300, 250, 10], [505.8, 250, 10], [800, 250, 10]]}
        rail = {'id': 't', 'kind': 'rail', 'tags': {'railway': 'rail'}, 'points': [[505.8, 150, 10], [505.8, 350, 10]]}
        cell = {'roads': [road], 'junctions': [], 'buildings': [], 'areas': [], 'lines': [rail],
                'points': [{'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [505.8, 250, 10]}],
                'terrain': {'rect': [0, 0, 1000, 1000], 'nx': 2, 'ny': 2, 'heights': [10, 10, 10, 10]}}
        data, _ = binary.encode_block({binary.slot(0, 0): binary.encode_cell(cell, (0, 0))}, False)
        cells = lua.eval('''function(cellformat, data, keep)
          local r = cellformat.block(data)[0]
          return {cellformat.cell(data, r[1], r[2], 0, 0, {0, 0, 1000, 1000}, nil, keep)}
        end''')
        cellformat = lua.execute((STYLES.parent / 'cellformat.lua').read_text(encoding='utf8'))
        posts = []
        for i in (0, 1):
            report = lua.table()
            h.generator.build(cells(cellformat, data, h.table([i * 500, 0, (i + 1) * 500, 500])), i, 0, h.table({
                'maxTrees': 0, 'maxGrass': 0, 'propSpacing': 0, 'detailReport': report, 'experimentalDetail': True, 'signCountry': 'canada'}))
            posts.append([round(q.x) for q in report.values() if getattr(q, 'kind', None) == 'sign_rail'])
        self.assertEqual(posts, [[500], [512]])

    def test_no_tree_or_lamp_hides_what_stands_at_a_level_crossing(self):
        self.h.generator.setSignStyles(self.h.lua.execute(STYLES.read_text(encoding='utf8')))
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'secondary', 'lit': 'yes'}, 'points': [[0, 250, 10], [500, 250, 10]]}
        line = {'id': 't', 'kind': 'rail', 'tags': {'railway': 'rail'}, 'points': [[250, 150, 10], [250, 350, 10]]}
        # mapped ones all along the road's right side, where the post stands at (244, 243)
        trees = [{'id': f't{x}', 'kind': 'tree', 'tags': {}, 'pos': [x, 243.5, 10]} for x in range(180, 250, 2)]

        def stand(crossing, kind):
            points = trees * (kind == 'point_t') + [{'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [250, 250, 10]}] * crossing
            scene = self.h.build([{'roads': [road], 'lines': [line], 'points': points}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                                 maxRocks=0, propSpacing=6, experimentalDetail=True, signCountry='canada')[1]
            return sorted(i['pos'][1] for i in scene['items'].values() if '_' + kind in str(i['name']) and i['pos'][2] < 250)
        before, after = stand(False, 'point_t'), stand(True, 'point_t')
        self.assertEqual(len(before), len(trees))
        report = self.h.lua.table()                            # what is drawn after them is still there
        house = {'id': 'h', 'kind': 'building', 'tags': {'building': 'yes'}, 'height': 6, 'rings': [[[100, 280], [120, 280], [120, 300], [100, 300]]]}
        def meshes(points):
            scene = self.h.build([{'roads': [road], 'lines': [line], 'buildings': [house], 'points': points}], 0, 0, terrainStep=100, maxTrees=0,
                                 maxGrass=0, maxRocks=0, propSpacing=0, experimentalDetail=True, signCountry='canada', detailReport=report)[1]
            return sum(1 for i in scene['items'].values() if i['kind'] == 'proc')
        x = [{'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [250, 250, 10]}]
        self.assertGreater(meshes(x), 0)
        self.assertEqual(meshes(x + trees), meshes(x))
        self.assertEqual([x for x in after if 230 < x < 247], [])
        self.assertEqual([x for x in after if x < 226], [x for x in before if x < 226])
        self.assertEqual([x for x in stand(True, 'streetlamp') if 231 < x < 246], [])

    def test_a_footpath_along_the_road_does_not_take_the_posts_place(self):
        path = {'id': 'f', 'kind': 'path', 'tags': {'highway': 'footway'}, 'points': [[100, 244, 10], [480, 244, 10]]}
        places = self.railway((250, {}), country='canada', lines=[path])[1]
        self.assertEqual(places, [(244, 242), (256, 256)])

    def test_what_stands_at_a_crossing_keeps_off_a_slanting_track_and_goes_back_for_it(self):
        def gap(slant):
            line = {'id': 't', 'kind': 'rail', 'tags': {'railway': 'rail'}, 'points': [[250 - 100 * slant, 150, 10], [250, 250, 10], [250 + 100 * slant, 350, 10]]}
            places = self.railway((250, {'crossing:light': 'yes'}), country='canada', lines=[line])[1]
            self.assertEqual(len(places), 2)
            return min(abs((x - 250) - (y - 250) * slant) / (1 + slant ** 2) ** .5 for x, y in places), places
        self.assertGreaterEqual(gap(0)[0], 3.7)
        self.assertGreaterEqual(gap(1.2)[0], 3.2)                 # (whole metres)
        self.assertLess(min(gap(1.2)[1])[0], 240)

    def test_a_camera_stands_for_the_way_it_watches(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        camera = {'id': 'c', 'kind': 'speed_camera', 'tags': {'direction': 'forward'}, 'pos': [250, 250, 10]}
        self.assertEqual(self.counts([road], [camera])['speed_camera'], 1)

    def test_a_road_with_no_overtaking_says_so(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'tertiary', 'overtaking': 'no'},
                'points': [[100, 250, 10], [400, 250, 10]]}
        self.assertEqual([s[0] for s in self.signs([road])].count('no_overtaking'), 2)

    def test_signal_is_placed_on_allowed_approaches_and_suppresses_guessed_priority(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        signal = {'id': 's', 'kind': 'signal', 'tags': {'highway': 'traffic_signals'}, 'pos': [250, 250, 10]}
        def run(roads, point, **opts):
            report = self.h.lua.table()
            opts.setdefault('experimentalDetail', True)
            scene = self.h.build([{'roads': roads, 'points': [point]}], 0, 0, terrainStep=100,
                                 maxTrees=0, maxGrass=0, propSpacing=0, detailReport=report, **opts)[1]
            return report, scene
        report, scene = run([road], signal, statics='none')
        self.assertEqual(report.signs.signal, 2)
        meshes = list(self.h.meshes(scene, 'e2rf_yard'))
        self.assertTrue(meshes)
        self.assertTrue(all(item.decor for item, _ in meshes))
        signal['tags']['traffic_signals:direction'] = 'forward'
        report, _ = run([road], signal)
        self.assertEqual(report.signs.signal, 1)
        report, _ = run([road], signal, experimentalDetail=False)
        self.assertIsNone(report.signs)
        signal['pos'] = J
        report, _ = run(self.t_junction(), signal)
        self.assertIsNone(report.signs.give_way)
        self.assertIsNone(report.signs.priority)

    def test_old_pack_crossing_can_make_unlit_signals(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[100, 250, 10], [250, 250, 10], [400, 250, 10]]}
        point = {'id': 'c', 'kind': 'crossing', 'tags': {'highway': 'crossing', 'crossing': 'traffic_signals'},
                 'pos': [250, 250, 10]}
        report = self.h.lua.table()
        self.h.build([{'roads': [road], 'points': [point]}], 0, 0, terrainStep=100, maxTrees=0,
                     maxGrass=0, propSpacing=0, experimentalDetail=True, detailReport=report)
        self.assertEqual(report.signs.signal, 2)

    def test_missing_stock_sign_does_not_create_a_broken_object(self):
        self.h.lua.execute('FS = {fileExists = function(_, path) return not path:find("italy_traf_sign_", 1, true) end}')
        self.assertEqual(self.signs(self.t_junction()), [])

    def test_signal_avoids_buildings_and_does_not_duplicate_at_tile_boundary(self):
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'residential'},
                'points': [[0, 250, 10], [500, 250, 10], [1000, 250, 10]]}
        signal = {'id': 's', 'kind': 'signal', 'tags': {'highway': 'traffic_signals'}, 'pos': [500, 250, 10]}
        reports = []
        for i in (0, 1):
            report = self.h.lua.table()
            self.h.build([{'roads': [road], 'points': [signal]}], i, 0, terrainStep=100, maxTrees=0,
                         maxGrass=0, propSpacing=0, experimentalDetail=True, detailReport=report)
            reports.extend([(round(r.x, 2), round(r.y, 2)) for r in report.values()
                            if getattr(r, 'kind', None) == 'sign_signal'])
        self.assertEqual(len(reports), 2)
        self.assertEqual(len(set(reports)), 2)
        building = {'id': 'b', 'kind': 'building', 'height': 6, 'tags': {'building': 'yes'},
                    'rings': [[[490, 245], [510, 245], [510, 240], [490, 240]]]}
        report = self.h.lua.table()
        self.h.build([{'roads': [road], 'points': [signal], 'buildings': [building]}], 0, 0,
                     terrainStep=100, maxTrees=0, maxGrass=0, propSpacing=0, experimentalDetail=True,
                     detailReport=report)
        self.assertIsNone(report.signs.signal)

    def test_a_speed_change_and_a_marked_crossing(self):
        roads = [{'id': 'a', 'nodes': ['x', 'k'], 'width': 8, 'tags': {'highway': 'tertiary', 'maxspeed': '50'},
                  'points': [[0, 250, 10], [100, 250, 10], [250, 250, 10]]},   # the crossing is a vertex
                 {'id': 'b', 'nodes': ['k', 'y'], 'width': 8, 'tags': {'highway': 'tertiary', 'maxspeed': '30'},
                  'points': [[250, 250, 10], [500, 250, 10]]}]
        crossing = {'id': 'z1', 'kind': 'crossing', 'tags': {'highway': 'crossing', 'crossing': 'zebra'},
                    'pos': [100, 250, 10]}
        signs = self.signs(roads, [crossing])
        speed = [s for s in signs if s[0].startswith('speed_')]
        self.assertEqual([s[0] for s in speed], ['speed_30', 'speed_50'])
        thirty = speed[0]
        # 8 m past the node eastbound, on the south (right) side, facing west
        self.assertAlmostEqual(thirty[1], 258, delta=.6)
        self.assertLess(thirty[2], 246)
        self.assertLess(-math.sin(thirty[3]), -.99)
        zebras = [s for s in signs if s[0] == 'zebra']
        self.assertEqual(len(zebras), 2)
        self.assertEqual(sorted(s[2] > 250 for s in zebras), [False, True])
        # 40 km/h has no model: nothing rather than a wrong number
        roads[1]['tags']['maxspeed'] = '40'
        self.assertEqual([s[0] for s in self.signs(roads) if s[0].startswith('speed_')], ['speed_50'])

    def test_one_way_street_off_a_junction(self):
        roads = self.t_junction(oneway='yes')
        roads[2]['points'] = [J, [250, 0, 10]]          # leaves the junction southwards
        kinds = [s[0] for s in self.signs(roads)]
        self.assertIn('one_way', kinds)
        self.assertNotIn('noentry', kinds)
        self.assertNotIn('give_way', kinds)             # nobody drives up it to the junction
        roads[2]['tags']['oneway'] = '-1'
        kinds = [s[0] for s in self.signs(roads)]
        self.assertIn('noentry', kinds)
        self.assertIn('give_way', kinds)

    def test_tiles_agree(self):
        """A sign stands once over the four tiles round a junction on their corner."""
        roads = [{'id': i, 'nodes': ['j', i], 'width': 8, 'tags': {'highway': h},
                  'points': [[500, 500, 10], end]}
                 for i, h, end in (('w', 'primary', [0, 500, 10]), ('e', 'primary', [1000, 500, 10]),
                                   ('s', 'residential', [500, 0, 10]), ('n', 'residential', [500, 1000, 10]))]
        seen = []
        for i in (0, 1):
            for j in (0, 1):
                cells = [{'roads': roads, 'points': []}]
                scene = self.h.build(cells, i, j, terrainStep=100, maxTrees=0, maxGrass=0, propSpacing=0,
                                     experimentalDetail=True)[1]
                seen += [(round(it.pos[1], 3), round(it.pos[2], 3)) for it in scene['items'].values()
                         if it.streetKind == 'sign']
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), 4)                  # two give-ways, two main-road signs


if __name__ == '__main__':
    unittest.main()
