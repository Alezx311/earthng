"""Geometry/streaming invariants independent of a BeamNG installation."""
import hashlib
import tempfile
import unittest
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon

import fast_profile
import fast_sources as sources


class SourceTests(unittest.TestCase):


    def test_road_width_follows_class_and_implied_oneway(self):
        w = sources.road_width
        self.assertGreater(w({'highway': 'primary'}), w({'highway': 'tertiary'}))
        self.assertGreater(w({'highway': 'tertiary', 'lanes': '2'}), w({'highway': 'unclassified', 'lanes': '1'}))
        # two lanes, implied one-way, shoulders 0.75 + 2.5 m
        self.assertEqual(w({'highway': 'motorway'}), 10.75)
        self.assertEqual(w({'highway': 'trunk', 'lanes': '2', 'oneway': 'yes'}), 9.0)
        self.assertEqual(w({'highway': 'trunk'}), 9.0)                # two lanes, 1 m shoulders
        self.assertEqual(sources.shoulder({'highway': 'trunk', 'oneway': 'yes'}), (.5, 1.5))
        self.assertEqual(sources.shoulder({'highway': 'trunk', 'width': '8'}), (0., 0.))
        # the road register's shoulders (est_roads) win over the class, width tag or not
        self.assertEqual(sources.shoulder({'highway': 'tertiary', 'width': '8', 'shoulder:left:width': '0.5',
                                           'shoulder:right:width': '1'}), (.5, 1.))
        self.assertEqual(w({'highway': 'primary_link', 'oneway': 'yes'}), 4.0)   # lane plus margins
        # lanes=1 on a two-way road: unmarked, both directions share it (Loksa - Hara, 11283)
        self.assertAlmostEqual(w({'highway': 'tertiary', 'lanes': '1'}), 5.4)
        self.assertAlmostEqual(w({'highway': 'residential', 'lanes': '1'}), 5.4)
        self.assertEqual(w({'highway': 'residential'}), 6.0)
        self.assertEqual(w({'highway': 'tertiary', 'lanes': '1', 'oneway': 'yes'}), 4.0)
        # race tracks are drivable roads (Porsche Ring): a circuit's width, a kart track's
        self.assertIn('raceway', sources.DRIVABLE)
        self.assertEqual(w({'highway': 'raceway', 'sport': 'motor', 'oneway': 'yes'}), 12.0)
        self.assertEqual(w({'highway': 'raceway', 'sport': 'karting'}), 8.0)
        ring = w({'highway': 'tertiary', 'junction': 'roundabout'})  # implied one-way, one lane
        self.assertGreaterEqual(ring, 5.5)
        self.assertLess(ring, w({'highway': 'tertiary'}) + 1)
        self.assertEqual(w({'highway': 'trunk', 'junction': 'roundabout', 'lanes': '2'}), 8.0)
        self.assertEqual(w({'highway': 'service', 'service': 'driveway'}), 3.0)
        self.assertEqual(w({'highway': 'residential', 'width': '9'}), 9.0)  # a width tag wins
        self.assertEqual(w({'highway': 'primary', 'lanes:forward': '3', 'lanes:backward': '2'}), 18.5)
        self.assertEqual(w({'highway': 'primary', 'lanes:forward': '3', 'lanes:backward': '2', 'width': '14'}), 14.0)
        self.assertEqual(w({'highway': 'primary', 'lanes:forward': '3'}), w({'highway': 'primary'}))
        self.assertTrue(sources.oneway({'highway': 'motorway'}))
        self.assertFalse(sources.oneway({'highway': 'motorway', 'oneway': 'no'}))
        self.assertFalse(sources.oneway({'highway': 'primary'}))

    def test_a_bus_loop_is_read_and_a_closed_road_is_not(self):
        # Szydlowiecka loop, Skarzysko-Kamienna (OSM way 211630071): paved, access=no, bus=yes
        from osmium.osm.mutable import Node, Way
        import osmium
        loop = {'highway': 'service', 'access': 'no', 'bus': 'yes', 'oneway': 'yes', 'surface': 'paving_stones'}
        ways = {10: {'highway': 'service', 'access': 'no'}, 11: loop,
                12: {'highway': 'primary', 'access': 'no', 'psv': 'designated'},
                13: {'highway': 'service', 'access': 'no', 'emergency': 'yes', 'bus': 'no'},
                14: {'highway': 'residential', 'access': 'private'}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'tile.osm.pbf'
            with osmium.SimpleWriter(str(path)) as writer:
                writer.add_node(Node(id=1, location=(20.88407, 51.12388)))
                writer.add_node(Node(id=2, location=(20.88507, 51.12388)))
                for ident, tags in ways.items():
                    writer.add_way(Way(id=ident, nodes=[1, 2], tags=tags))
            roads = sources.read_roads(path, hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(sorted(roads), [11, 12, 14])
        self.assertEqual(roads[11][0], loop, 'its access=no goes on: that is what keeps it out of the routes')

    def test_dem_missing_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            terrain=sources.Terrain(d)
            with self.assertRaisesRegex(FileNotFoundError,'no_dem'):
                terrain.sample([[0,0]])

    def test_frame_roundtrip_and_negative_tiles(self):
        f=sources.Frame()
        lon,lat=f.geographic(-501,501)
        self.assertEqual(f.tile_of(lon,lat),(-2,1))
        x,y=f.local(lon,lat)
        self.assertAlmostEqual(float(x),-501,places=6)
        self.assertAlmostEqual(float(y),501,places=6)

    def test_frame_at_landing(self):
        # Uzhhorod: zone 34, origin on the point; far from Kyiv's old origin (-613 km)
        f=sources.Frame.at(22.29,48.62)
        self.assertEqual(f.crs,'EPSG:32634')
        x,y=f.local(22.30,48.63)
        self.assertTrue(abs(float(x))<1000 and abs(float(y))<1200)
        g=sources.Frame.of({'frame':f.spec()})
        lon,lat=g.geographic(x,y)
        self.assertAlmostEqual(float(lon),22.30,places=7); self.assertAlmostEqual(float(lat),48.63,places=7)
        self.assertEqual(sources.Frame.of({}).crs,sources.CRS)          # indexes before fast-9

    def test_large_package_is_indexed_as_a_window(self):
        cell=.05
        tiles={f'{x}_{y}':{'cell':[x*cell,y*cell,(x+1)*cell,(y+1)*cell]} for x in range(584,644) for y in range(983,1032)}
        index={'tiles':tiles,'package_box':[29.2,49.15,32.2,51.6]}
        small={'tiles':dict(list(tiles.items())[:50]),'package_box':[0,0,1,1]}
        self.assertIs(sources.window_of(small,(30.5,50.4))[0],small)
        a,wa=sources.window_of(index,(30.36,50.46)); b,wb=sources.window_of(index,(30.31,50.42))
        self.assertEqual(wa,wb)                                  # nearby landings share it
        self.assertEqual(a['centre'],b['centre'])                # and the frame's origin
        self.assertTrue(140<=len(a['tiles'])<=17*11)               # ~ the Kyiv package (162)
        self.assertTrue(wa[0]<30.36-.15 and wa[2]>30.36+.15 and wa[1]<50.46-.1 and wa[3]>50.46+.1)
        with self.assertRaisesRegex(ValueError,'no_osm'):
            sources.window_of(index,(10,10))


    def test_building_walls_face_outwards(self):
        cw=Polygon([(0,0),(0,10),(10,10),(10,0)])                  # clockwise in OSM order
        for poly in shapely.get_parts(shapely.orient_polygons(cw)):
            ring=list(poly.exterior.coords)
            for p,q in zip(ring,ring[1:]):
                quad=np.array([[*p,0],[*q,0],[*q,5]])
                n=np.cross(quad[1]-quad[0],quad[2]-quad[0])
                mid=(np.array(p)+np.array(q))/2
                self.assertGreater(float(n[:2]@(mid-[5,5])),0)


    def test_polylines_match_np_interp_bit_for_bit(self):
        # the index's mouths and junction heights are computed as arrays (write_index): they must
        # equal the per-mouth np.interp they replaced, ends and exact vertices included
        rng=np.random.default_rng(3)
        xp=[np.cumsum(rng.uniform(.01,50,n)) - (5. if n%2 else 0.) for n in rng.integers(2,40,300)]
        fp=[rng.normal(100,30,len(a)) for a in xp]
        k=rng.integers(0,len(xp),5000)
        x=np.array([rng.choice([a[0]-1,a[0],a[-1],a[-1]+1,rng.choice(a),rng.uniform(a[0],a[-1])]) for a in (xp[i] for i in k)])
        lines=sources.Polylines(xp)
        got=lines.value(x,lines.locate(x,k),np.concatenate(fp))
        want=np.array([np.interp(v,xp[i],fp[i]) for v,i in zip(x,k)])
        self.assertTrue(np.array_equal(got,want))

    def test_a_mosaic_over_far_apart_roads_holds_only_their_tiles(self):
        # The profile solve samples the DEM once, for all stations. A country's roads span
        # 400 km, and a grid over their bounding box was 4.7 GiB (Estonia, z13): the sampler
        # reads the tiles near each point, answers equal that grid's.
        import tracemalloc
        frame = sources.Frame.at(25.0, 59.0)

        class Tiles:
            zoom = 13
            def __init__(self):
                self.frame, self.asked = frame, set()
            def has(self, a, b):
                return (a, b) not in self.hole
            hole = set()
            def pixels(self, x, y):
                self.asked.add((int(x[0]) // 256, int(y[0]) // 256))
                return 40. + .013 * x - .007 * y + 3 * np.sin(x / 37.) * np.cos(y / 53.)
        terrain = Tiles()
        rng = np.random.default_rng(5)
        # two clusters about 550 km apart, points near tile edges
        a = frame.local(25.0 + rng.uniform(0, .05, 400), 59.0 + rng.uniform(0, .03, 400))
        far = frame.local(25.0 + rng.uniform(0, .05, 400), 54.0 + rng.uniform(0, .03, 400))
        xy = np.column_stack([np.r_[a[0], far[0]], np.r_[a[1], far[1]]])
        # the grid over their bounding box, as the sampler was first written
        lon, lat = frame.geographic(xy[:, 0], xy[:, 1])
        px, py = fast_profile.Mosaic._px(lon, lat, 13)
        tx0, ty0, tx1, ty1 = int(px.min() // 256) - 1, int(py.min() // 256) - 1, int(px.max() // 256) + 1, int(py.max() // 256) + 1
        terrain.hole = {(int(px[0] // 256), int(py[0] // 256))}     # a missing tile under the first point
        tracemalloc.start()
        mosaic = fast_profile.Mosaic(terrain, xy)
        got = mosaic.sample(xy, missing=True)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertLess(peak, 60e6)                          # that grid held 277 MB
        self.assertLess(len(terrain.asked), 400)
        # only tiles within one of a point's own: the DEM's edge tiles beyond that may be missing on
        # disk (z13 upsamples from z12 neighbours), and the grid never reached them
        own = {(int(a) // 256, int(b) // 256) for a, b in zip(px, py)}
        self.assertTrue(all(any(abs(t[0] - o[0]) <= 1 and abs(t[1] - o[1]) <= 1 for o in own) for t in terrain.asked))
        self.assertGreater((ty1 - ty0 + 1) * (tx1 - tx0 + 1) * 65536 * 4, 2e8)    # the grid: 277 MB
        # reference: the same filter on a grid of just the two clusters' tiles
        want = np.empty(len(xy))
        for part in (slice(0, 400), slice(400, 800)):
            sub = xy[part]
            lon, lat = frame.geographic(sub[:, 0], sub[:, 1])
            x, y = fast_profile.Mosaic._px(lon, lat, 13)
            x0, y0 = int(x.min() // 256) - 1, int(y.min() // 256) - 1
            x1, y1 = int(x.max() // 256) + 1, int(y.max() // 256) + 1
            grid = np.full(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), np.nan, dtype=np.float32)
            for p in range(x0, x1 + 1):
                for q in range(y0, y1 + 1):
                    if terrain.has(p, q):
                        gx, gy = np.meshgrid(np.arange(p * 256, p * 256 + 256), np.arange(q * 256, q * 256 + 256))
                        grid[(q - y0) * 256:(q - y0 + 1) * 256, (p - x0) * 256:(p - x0 + 1) * 256] = \
                            terrain.pixels(gx.ravel(), gy.ravel()).reshape(256, 256)
            ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
            u, v = x - ix, y - iy
            gx, gy = ix - x0 * 256, iy - y0 * 256
            z = np.zeros(len(x))
            for dx, dy, w in [(0, 0, .5), (-1, 0, .125), (1, 0, .125), (0, -1, .125), (0, 1, .125)]:
                s, t = gx + dx, gy + dy
                z += w * ((grid[t, s] * (1 - u) + grid[t, s + 1] * u) * (1 - v) + (grid[t + 1, s] * (1 - u) + grid[t + 1, s + 1] * u) * v)
            want[part] = z + sources.LIFT
        self.assertTrue(np.array_equal(got, want, equal_nan=True))
        self.assertTrue(np.isnan(got).any())
        with self.assertRaises(FileNotFoundError):
            mosaic.sample(xy, missing=False)               # the hole's points have no height


class ProfileTests(unittest.TestCase):
    @staticmethod
    def chain(xs, tags_at=lambda k: {}):
        """Straight road split into segments at xs (shared nodes 1..n)."""
        return [{'xy':[[a,0],[b,0]],'nodes':[k+1,k+2],'tags':tags_at(k)} for k,(a,b) in enumerate(zip(xs,xs[1:]))]

    def test_noisy_flat_dem_gives_gentle_road(self):
        rng=np.random.default_rng(3)
        noise=lambda xy: 40+rng.normal(0,1.5,len(xy))      # 24 m DEM noise floor
        segs=self.chain([0,12,25,31,60,200,215,400])
        prof,_=fast_profile.solve(segs,noise)
        g=max(np.abs(np.diff(h)/np.maximum(np.diff(s),.5)).max() for s,h in prof)
        self.assertLess(g,.06)

    def test_a_road_keeps_to_scanned_hills_and_only_there(self):
        # hills 3 m up and down every 320 m (6 %), as the scan shows them; west of x = 1000 it is burnt in
        hills=lambda xy: 40+3*np.sin(np.asarray(xy)[:,0]*2*np.pi/320)
        segs=self.chain(list(range(0,2001,200)),lambda k:{'highway':'secondary'})
        def off(**kw):
            prof,_=fast_profile.solve(segs,hills,**kw)
            each=[np.abs(h-hills(np.c_[k*200+s,0*s])).max() for k,(s,h) in enumerate(prof)]
            return max(each[1:4]),max(each[6:9])
        coarse,same=off()
        scanned,elsewhere=off(fine=lambda xy: np.asarray(xy)[:,0]<1000)
        self.assertLess(scanned,.35*coarse)
        self.assertAlmostEqual(elsewhere,same,delta=.05)

    def test_only_burnt_tiles_count_as_scanned(self):
        frame=sources.Frame.at(-63.28,45.36)
        x,y=fast_profile.Mosaic._px(-63.28,45.36,13)
        with tempfile.TemporaryDirectory() as folder:
            tile=Path(folder)/'terrain/13'/str(int(x//256)); tile.mkdir(parents=True)
            (tile/f'{int(y//256)}.png').write_bytes(b'')
            xy=np.array([[0,0],[0,9000]])
            self.assertEqual(fast_profile.Mosaic(sources.Terrain(folder,frame,13)).fine(xy).tolist(),[True,False])
            self.assertEqual(fast_profile.Mosaic(sources.Terrain(folder,frame,12)).fine(xy).tolist(),[False,False])

    def test_a_yard_loop_runs_down_the_slope_and_up_again(self):
        # the drive round the Ilis market (OSM 312050002): both ends at one junction, 45 m legs
        # down a 4.5 % slope; it stood level, 1.2 m over its foot, and the yard's ground with it
        dem=lambda xy: 167.4+.045*np.asarray(xy)[:,1]+.02*np.asarray(xy)[:,0]
        street=[(-34,28),(-13,29),(-5,29),(17,31),(20,31),(25,31)]
        loop=[(17,31),(20,-14),(24,-14),(26,-14),(28,-11),(25,31)]
        ids={}
        segs=[]
        for way in (street,loop):
            for a,b in zip(way,way[1:]):
                segs.append({'xy':[list(a),list(b)],'nodes':[ids.setdefault(a,len(ids)+1),ids.setdefault(b,len(ids)+1)],
                             'tags':{'highway':'service'},'width':4.})
        _,nodes=fast_profile.solve(segs,dem)
        foot=dem(np.array([[20.,-14.]]))[0]
        self.assertLess(nodes[ids[(20,-14)]]-foot,.6)
        self.assertGreater(nodes[ids[(17,31)]]-nodes[ids[(20,-14)]],1.)

    def test_shared_nodes_have_one_height(self):
        segs=self.chain([0,30,90,140])+[{'xy':[[30,0],[30,80]],'nodes':[2,9],'tags':{}}]
        prof,nodes=fast_profile.solve(segs,lambda xy: 40+np.asarray(xy)[:,0]*.03+np.asarray(xy)[:,1]*.05)
        self.assertAlmostEqual(prof[0][1][-1],prof[1][1][0])
        self.assertAlmostEqual(prof[0][1][-1],prof[3][1][0])
        self.assertAlmostEqual(nodes[2],prof[3][1][0])

    def test_building_passage_is_not_a_tunnel(self):
        flat=lambda xy: np.full(len(xy),40.)
        segs=self.chain([0,100,140,240],lambda k:{'tunnel':'building_passage'} if k==1 else {})
        prof,_=fast_profile.solve(segs,flat)
        self.assertLess(max(np.abs(h-40).max() for _,h in prof),1e-3)

    def test_a_bridge_split_over_water_keeps_its_deck(self):
        # the Golden Gate: one way ends at the tower, the DEM there is the sea
        strait=lambda xy: 60-60*(np.abs(np.asarray(xy)[:,0]-900)<600)
        segs=self.chain([0,200,900,1600,1800],lambda k:{'bridge':'yes','layer':'1'} if k in (1,2) else {})
        prof,nodes=fast_profile.solve(segs,strait)
        self.assertGreater(min(h.min() for _,h in prof),55)
        self.assertAlmostEqual(nodes[3],60,delta=2)

    def test_a_foot_bridge_runs_from_bank_to_bank_over_the_water(self):
        river = lambda xy: 40 - 8. * (np.abs(np.asarray(xy, dtype=float)[:, 0] - 60) < 40)
        seg = {'xy': [[0, 0], [120, 0]], 'nodes': ['fa', 'fb'], 'tags': {'highway': 'pedestrian', 'bridge': 'yes'}}
        (_, h), = fast_profile.foot_decks([seg], river, [[]])
        self.assertLess(np.ptp(h), .5)
        self.assertGreater(h.min(), 39.9)

    def test_a_foot_bridge_ends_level_with_the_street_of_its_bank(self):
        river = lambda xy: 40 - 8. * (np.abs(np.asarray(xy, dtype=float)[:, 0] - 60) < 40)
        seg = {'xy': [[0, 0], [120, 0]], 'nodes': ['fa', 'fb'], 'tags': {'highway': 'pedestrian', 'bridge': 'yes'}}
        (_, h), = fast_profile.foot_decks([seg], river, [[]], lambda xy: np.array([44., 39.]))
        self.assertEqual((h[0], h[-1]), (44, 40), 'a lower street leaves the end on the ground')
        (_, h), = fast_profile.foot_decks([seg], river, [[]], lambda xy: np.array([70., np.nan]))
        self.assertEqual(h[0], 40 + fast_profile.FOOT_BANK)

    def test_a_foot_bridge_split_over_water_keeps_its_deck(self):
        river = lambda xy: 40 - 30. * (np.abs(np.asarray(xy, dtype=float)[:, 0] - 100) < 80)
        pieces = [{'xy': [[0, 0], [100, 0]], 'nodes': ['fa', 'fb'], 'tags': {}}, {'xy': [[100, 0], [200, 0]], 'nodes': ['fb', 'fc'], 'tags': {}}]
        for _, h in fast_profile.foot_decks(pieces, river, [[], []]):
            self.assertGreater(h.min(), 39)

    def test_a_foot_bridge_clears_a_road_and_ends_on_the_ground(self):
        flat = lambda xy: np.full(len(xy), 40.)
        seg = {'xy': [[0, 0], [100, 0]], 'nodes': ['fa', 'fb'], 'tags': {}}
        (s, h), = fast_profile.foot_decks([seg], flat, [[(50., 40., 5.)]])
        self.assertAlmostEqual(np.interp(50, s, h), 40 + fast_profile.FOOT_CLEAR)
        self.assertAlmostEqual(np.interp(47, s, h), 40 + fast_profile.FOOT_CLEAR)      # all across the road
        self.assertEqual((h[0], h[-1]), (40, 40))
        # a road far over the deck's line, a viaduct, passes above it
        (_, low), = fast_profile.foot_decks([seg], flat, [[(50., 60., 5.)]])
        self.assertLess(low.max(), 41)

    def test_a_road_bridges_sidewalk_is_no_bridge_of_its_own(self):
        class Plain:
            local = staticmethod(lambda lon, lat: (np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)))
        road = {'tags': {'highway': 'tertiary', 'bridge': 'yes'}, 'xy': [[0, 0], [200, 0]], 'width': 8., 'prof': [[0, 200], [40, 40]]}
        feet = {1: ({'highway': 'footway', 'footway': 'sidewalk', 'bridge': 'yes'}, [(1, 0, 5), (2, 200, 5)]),
                2: ({'highway': 'footway', 'bridge': 'yes'}, [(3, 100, 30), (4, 300, 30)])}
        flat = lambda xy: np.full(len(xy), 40.)
        found = sources.foot_segments(feet, {}, Plain, [road], flat, emit=lambda _: None)
        self.assertEqual([seg['way'] for seg in found], [2])
        self.assertEqual(found[0]['nodes'], ['f3', 'f4'])                               # no node of a road

    def test_a_foot_bridge_takes_the_width_of_its_outline(self):
        class Plain:
            local = staticmethod(lambda lon, lat: (np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)))
        feet = {1: ({'highway': 'pedestrian', 'bridge': 'yes'}, [(1, 0, 0), (2, 70, 0)])}
        outline = {9: [(0, -8), (70, -8), (70, 8), (0, 8), (0, -8)]}
        flat = lambda xy: np.full(len(xy), 40.)
        (seg,) = sources.foot_segments(feet, outline, Plain, [], flat, emit=lambda _: None)
        self.assertAlmostEqual(seg['width'], 16)
        (plain,) = sources.foot_segments(feet, {}, Plain, [], flat, emit=lambda _: None)
        self.assertEqual(plain['width'], 4)
        self.assertEqual(sources.road_width({'highway': 'footway', 'width': '3'}), 3)

    def test_lanes_of_one_foot_bridge_are_one_deck(self):
        class Plain:
            local = staticmethod(lambda lon, lat: (np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)))
        way = lambda y, n: ({'highway': 'footway', 'bridge': 'yes'}, [(n, 0, y), (n + 1, 70, y)])
        feet = {1: way(-5, 1), 2: way(0, 3), 3: way(5, 5)}
        outline = {9: [(0, -8), (70, -8), (70, 8), (0, 8), (0, -8)]}
        flat = lambda xy: np.full(len(xy), 40.)
        found = sources.foot_segments(feet, outline, Plain, [], flat, emit=lambda _: None)
        self.assertEqual([(seg['way'], seg['width']) for seg in found], [(2, 16)])

    def test_a_stub_inside_a_road_bridges_outline_takes_nothing_from_it(self):
        class Plain:
            local = staticmethod(lambda lon, lat: (np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)))
        road = {'tags': {'highway': 'tertiary', 'bridge': 'yes'}, 'xy': [[0, 0], [100, 0]], 'width': 8., 'prof': [[0, 100], [40, 40]]}
        feet = {1: ({'highway': 'footway', 'bridge': 'yes'}, [(1, 50, 2), (2, 50, 18)])}
        outline = {9: [(0, -20), (100, -20), (100, 20), (0, 20), (0, -20)]}
        flat = lambda xy: np.full(len(xy), 40.)
        (seg,) = sources.foot_segments(feet, outline, Plain, [road], flat, emit=lambda _: None)
        self.assertEqual(seg['width'], 2.5)

    def test_a_split_bridge_stays_clear_of_the_ground(self):
        # a pass under a bridge in two pieces: the node between them is no abutment either
        hill=lambda xy: 40+10*(np.abs(np.asarray(xy)[:,0]-300)<60)
        segs=self.chain([0,150,300,450,600],lambda k:{'bridge':'yes','layer':'1'} if k in (1,2) else {})
        _,nodes=fast_profile.solve(segs,hill)
        self.assertGreater(nodes[3],52)                    # a soft pull: over the ground, not all the clearance

    def test_bridge_over_a_valley_ramps_smoothly(self):
        # river valley 12 m deep under a 300 m bridge: no step at the abutments
        valley=lambda xy: 40-12*(np.abs(np.asarray(xy)[:,0]-500)<150)
        segs=self.chain([0,200,350,650,800,1000],lambda k:{'bridge':'yes','layer':'1'} if k==2 else {})
        prof,_=fast_profile.solve(segs,valley)
        s=np.concatenate([p[0]+segs[k]['xy'][0][0] for k,p in enumerate(prof)])
        h=np.concatenate([p[1] for p in prof])
        order=np.argsort(s,kind='stable'); s,h=s[order],h[order]
        keep=np.r_[True,np.diff(s)>.01]; s,h=s[keep],h[keep]
        grade=np.abs(np.diff(h)/np.diff(s))
        self.assertLess(grade.max(),.08)
        mid=h[np.argmin(np.abs(s-500))]
        self.assertGreater(mid,39)               # the span stays with the banks, not the river bed

    def test_an_overpass_clears_the_road_under_it(self):
        # Juri: a 51 m trunk bridge over a ring road on flat ground (the DEM has no cutting)
        flat=lambda xy: np.full(len(xy),40.)
        over=self.chain([0,300,325,376,400,700],lambda k:{'bridge':'yes','layer':'1'} if k==2 else {})
        under=[{'xy':[[350,-400],[350,400]],'nodes':[21,22],'tags':{}}]
        prof,_=fast_profile.solve(over+under,flat)
        deck=np.interp(25,prof[2][0],prof[2][1])
        road=np.interp(400,prof[5][0],prof[5][1])
        self.assertGreater(deck-road,fast_profile.CLEARANCE-.15)
        self.assertGreater(deck-40,fast_profile.CLEARANCE/2-.5)  # the deck and the road share the rise
        self.assertLess(deck-40,fast_profile.CLEARANCE-1)         # ... it is not all the deck's
        self.assertGreater(road,40-fast_profile.CLEARANCE)        # the cutting is shallower than the clearance
        for k,(s,h) in enumerate(prof):
            # ramps a car can drive
            self.assertLess(np.abs(np.diff(h)/np.maximum(np.diff(s),.5)).max(),.1,k)
        # a deck already high over a valley road is left where it is (a lower bound)
        valley=lambda xy: 40-12*(np.abs(np.asarray(xy)[:,0]-350)<20)
        free,_=fast_profile.solve(over,valley)
        held,_=fast_profile.solve(over+under,valley)
        self.assertLess(abs(np.interp(25,free[2][0],free[2][1])-np.interp(25,held[2][0],held[2][1])),.05)

    def test_dual_carriageway_bridges_do_not_lift_each_other(self):
        # Tallinna ringtee at Jyri (OSM ways 112582273, 648255699 and their approaches): two
        # one-way bridges diverge from one end, each deck ribbon overlaps the other
        # carriageway's approach and the roads are joined at the bridge nodes. The clearance
        # springs once chased each other 730 m up the hill over a flat DEM.
        trunk = {'highway': 'trunk'}
        bridge = {'highway': 'trunk', 'bridge': 'yes', 'layer': '1'}
        way = lambda xy, nodes, tags: {'xy': xy, 'nodes': nodes, 'tags': tags, 'width': 8.}
        segments = [
            way([[19.2, -.6], [29.7, 18.1]], [1, 2], bridge),
            way([[29.7, 18.1], [76.7, 101.1], [112.5, 167.5]], [2, 3], trunk),
            way([[103.3, 169.7], [69.2, 105.3], [19.9, 18.9]], [4, 5], trunk),
            way([[19.9, 18.9], [9.3, -.4]], [5, 6], bridge),
            way([[9.3, -.4], [-123.4, -234.9]], [6, 7], trunk),
            way([[-82.5, -180.8], [19.2, -.6]], [8, 1], trunk)]
        profiles, _ = fast_profile.solve(segments, lambda xy: np.full(len(xy), 40.))
        self.assertLess(max(np.abs(h - 40).max() for _, h in profiles), fast_profile.CLEARANCE)

    def test_parallel_bridges_of_unconnected_carriageways_stay_level(self):
        # Tallinna ringtee at Lasnamae: the two carriageways meet again only kilometres away.
        # Their staggered decks overlap each other's approach ribbons, but no centre line crosses
        # another, so nothing is an overpass: the decks keep their own small rise over flat ground.
        bridge = {'highway': 'trunk', 'bridge': 'yes', 'layer': '1'}
        trunk = {'highway': 'trunk'}
        way = lambda xy, nodes, tags: {'xy': xy, 'nodes': nodes, 'tags': tags, 'width': 12.}
        segments = [
            way([[-200., 0.], [0., 0.]], [1, 2], trunk),
            way([[0., 0.], [80., 0.]], [2, 3], bridge),
            way([[80., 0.], [300., 0.]], [3, 4], trunk),
            way([[-200., 10.], [20., 10.]], [11, 12], trunk),
            way([[20., 10.], [100., 10.]], [12, 13], bridge),
            way([[100., 10.], [300., 10.]], [13, 14], trunk)]
        profiles, _ = fast_profile.solve(segments, lambda xy: np.full(len(xy), 40.))
        self.assertLess(max(np.abs(h - 40).max() for _, h in profiles), 2.)

    def test_a_road_under_the_bridge_end_is_not_tied_to_the_approach(self):
        # Juri bensiinijaama tee passes 2 m from the end of a 14 m trunk bridge: in plan it
        # touches the trunk's approach, which must not drag the trunk down into the underpass
        flat = lambda xy: np.full(len(xy), 40.)
        over = self.chain([0, 300, 343, 357, 400, 700], lambda k: {'bridge': 'yes', 'layer': '1'} if k == 2 else {})
        under = [{'xy': [[355, -400], [355, 400]], 'nodes': [21, 22], 'tags': {}}]
        prof, _ = fast_profile.solve(over + under, flat)
        deck = np.interp(12, prof[2][0], prof[2][1])
        road = np.interp(400, prof[5][0], prof[5][1])
        self.assertGreater(deck - road, fast_profile.CLEARANCE - .15)
        for k, (s, h) in enumerate(prof):
            self.assertLess(np.abs(np.diff(h) / np.maximum(np.diff(s), .5)).max(), .1, k)

    def test_short_stacked_bridges_have_clearance_and_continuous_approaches(self):
        for length in (14, 30, 50):
            with self.subTest(length=length):
                xs = [-350, -length / 2, length / 2, 350]
                upper = self.chain(xs, lambda k: {'bridge': 'yes', 'layer': '2'} if k == 1 else {})
                lower = self.chain(xs, lambda k: {'bridge': 'yes', 'layer': '1'} if k == 1 else {})
                for segment in lower:
                    segment['xy'] = [[y, x] for x, y in segment['xy']]
                    segment['nodes'] = [n + 10 for n in segment['nodes']]
                profiles, _ = fast_profile.solve(upper + lower, lambda xy: np.full(len(xy), 40.))
                gap = np.interp(length / 2, *profiles[1]) - np.interp(length / 2, *profiles[4])
                self.assertGreater(gap, fast_profile.CLEARANCE - .15)
                for start in (0, 3):
                    self.assertEqual(profiles[start][1][-1], profiles[start + 1][1][0])
                    self.assertEqual(profiles[start + 1][1][-1], profiles[start + 2][1][0])
                for s, h in profiles:
                    self.assertLess(np.abs(np.diff(h) / np.maximum(np.diff(s), .5)).max(), .1)

    def test_an_urban_overpass_ramps_at_its_class_grade(self):
        # Kyiv: a 50 m primary overpass over a primary street on flat ground (Borshchahivska was 14 %)
        flat = lambda xy: np.full(len(xy), 40.)
        primary = lambda k: {'highway': 'primary', **({'bridge': 'yes', 'layer': '1'} if k == 2 else {})}
        over = self.chain([0, 300, 325, 375, 400, 700], primary)
        under = [{'xy': [[350, -400], [350, 400]], 'nodes': [21, 22], 'tags': {'highway': 'primary'}}]
        prof, _ = fast_profile.solve(over + under, flat)
        deck = np.interp(25, prof[2][0], prof[2][1])
        road = np.interp(400, prof[5][0], prof[5][1])
        self.assertGreater(deck - road, fast_profile.CLEARANCE - .15)
        for k, (s, h) in enumerate(prof):
            self.assertLess(np.abs(np.diff(h) / np.maximum(np.diff(s), .5)).max(), .065, k)
        # a street on a real 12 % hill keeps its hill
        hill = lambda xy: 40 + np.asarray(xy)[:, 0] * .12
        street, _ = fast_profile.solve(self.chain([0, 200, 400, 600, 800, 1000], lambda k: {'highway': 'residential'}), hill)
        grades = np.concatenate([np.diff(h) / np.diff(s) for s, h in street])
        self.assertGreater(np.median(grades), .11)

    def test_clearance_uses_the_solved_lower_bridge_height(self):
        # Three levels: the lower short bridge has no interior DEM target. Lifting it
        # for a ground road must also lift the bridge above it, not report a false pass.
        xs = [-350, -7, 7, 350]
        upper = self.chain(xs, lambda k: {'bridge': 'yes', 'layer': '2'} if k == 1 else {})
        lower = self.chain(xs, lambda k: {'bridge': 'yes', 'layer': '1'} if k == 1 else {})
        for segment in lower:
            segment['xy'] = [[y, x] for x, y in segment['xy']]
            segment['nodes'] = [n + 10 for n in segment['nodes']]
        ground = [{'xy': [[-350, 5], [350, 5]], 'nodes': [21, 22], 'tags': {}}]
        profiles, _ = fast_profile.solve(upper + lower + ground, lambda xy: np.full(len(xy), 40.))
        upper_z = np.interp(7, *profiles[1])
        lower_z = np.interp(7, *profiles[4])
        ground_z = np.interp(350, *profiles[6])
        self.assertGreaterEqual(upper_z - lower_z, fast_profile.CLEARANCE - .02)
        self.assertGreaterEqual(np.interp(12, *profiles[4]) - ground_z, fast_profile.CLEARANCE - .02)
        self.assertGreater(ground_z, 40 - fast_profile.CLEARANCE - .5)   # a cutting, not a pit
        for start in (0, 3):
            self.assertEqual(profiles[start][1][-1], profiles[start + 1][1][0])
            self.assertEqual(profiles[start + 1][1][-1], profiles[start + 2][1][0])

    def test_wide_skew_crossing_clears_the_whole_road_not_only_its_axis(self):
        over = self.chain([0, 250, 300, 400, 450, 700],
                          lambda k: {'highway': 'primary', **({'bridge': 'yes'} if k == 2 else {})})
        for segment in over:
            segment['width'] = 20.
        under = [{'xy': [[100, -200], [600, 200]], 'nodes': [21, 22],
                  'tags': {'highway': 'primary'}, 'width': 24.}]
        profiles, _ = fast_profile.solve(over + under, lambda xy: 40 + xy[:, 1] * .04)
        # Independently sample the common footprint, including the bridge's 2 m sidewalks.
        x, y = np.meshgrid(np.linspace(300, 400, 201), np.linspace(-12, 12, 97))
        points = np.column_stack((x.ravel(), y.ravel()))
        direction = np.array([500., 400.]); length = np.linalg.norm(direction); direction /= length
        offset = points - [100, -200]
        inside = np.abs(offset[:, 0] * direction[1] - offset[:, 1] * direction[0]) <= 12.
        points, offset = points[inside], offset[inside]
        top = np.interp(points[:, 0] - 300, *profiles[2])
        bottom = np.interp(offset @ direction, *profiles[-1])
        self.assertGreaterEqual(float(np.min(top - bottom)), fast_profile.CLEARANCE - .02)
        for s, h in profiles:
            self.assertLess(np.max(np.abs(np.diff(h) / np.diff(s))), .1)

    def test_bridge_layer_rejects_nonfinite_osm_values(self):
        for value in ('inf', '-inf', 'nan', '', None):
            with self.subTest(value=value):
                self.assertEqual(fast_profile.layer({'layer': value}), 1.)
                segments = self.chain([0, 100, 200, 300],
                    lambda k: {'bridge': 'yes', 'layer': value} if k == 1 else {})
                profiles, _ = fast_profile.solve(segments, lambda xy: np.full(len(xy), 40.))
                self.assertTrue(all(np.isfinite(h).all() for _, h in profiles))

    @staticmethod
    def along(segs, prof):
        """The chain's solved line: metres from its first point, heights."""
        s = np.concatenate([p[0] + segs[k]['xy'][0][0] for k, p in enumerate(prof[:len(segs)])])
        h = np.concatenate([p[1] for p in prof[:len(segs)]])
        order = np.argsort(s, kind='stable'); s, h = s[order], h[order]
        keep = np.r_[True, np.diff(s) > .01]
        return s[keep], h[keep]

    def test_a_bridge_over_a_flood_plain_does_not_dip_over_the_water(self):
        # Kyiv's Paton bridge: 600 m of deck, the river a part of it. Pulled to the clearance over
        # the ground under every station the deck rose over each bank and fell back over the
        # water, the letter M from the side; mapped in pieces it did the same
        river = lambda xy: 100 - 5. * (np.abs(np.asarray(xy, dtype=float)[:, 0] - 500) < 50)
        for xs in ([0, 200, 800, 1000], [0, 200, 400, 600, 800, 1000]):
            with self.subTest(pieces=len(xs) - 3):
                segs = self.chain(xs, lambda k: {'bridge': 'yes', 'layer': '1'} if 0 < k < len(xs) - 2 else {})
                s, h = self.along(segs, fast_profile.solve(segs, river)[0])
                deck = (s >= 200) & (s <= 800)
                self.assertLess((fast_profile.brim(h[deck]) - h[deck]).max(), .05)
                # it stands the clearance over the water, not over its banks as well
                self.assertGreater(np.interp(500, s, h) - 95, fast_profile.BRIDGE_CLEAR - .5)
                self.assertLess(h.max() - 100, fast_profile.BRIDGE_CLEAR - 4)

    def test_a_deck_over_two_roads_does_not_sag_between_them(self):
        flat = lambda xy: np.full(len(xy), 100.)
        segs = self.chain([0, 200, 1000, 1200], lambda k: {'highway': 'secondary', **({'bridge': 'yes', 'layer': '1'} if k == 1 else {})})
        under = [{'xy': [[x, -300], [x, 300]], 'nodes': [20 + n, 30 + n], 'tags': {'highway': 'secondary'}}
                 for n, x in enumerate((300, 900))]
        s, h = self.along(segs, fast_profile.solve(segs + under, flat)[0])
        deck = (s >= 200) & (s <= 1000)
        self.assertLess((fast_profile.brim(h[deck]) - h[deck]).max(), fast_profile.SAG_TOL)

    def test_a_tunnel_runs_straight_under_the_hill_it_passes(self):
        # pulled to TUNNEL_DEPTH under the surface everywhere, the floor climbed 11 m with the
        # ridge; mapped in pieces, every split of the way came up to the ridge's top
        ridge = lambda xy: 100 + 34. * np.clip(1 - np.abs(np.asarray(xy, dtype=float)[:, 0] - 500) / 115, 0, 1)
        for xs in ([0, 200, 400, 600, 800, 1000], [0, 200, 400, 470, 530, 600, 800, 1000]):
            with self.subTest(pieces=len(xs) - 5):
                segs = self.chain(xs, lambda k: {'tunnel': 'yes', 'layer': '-1'} if 1 < k < len(xs) - 3 else {})
                s, h = self.along(segs, fast_profile.solve(segs, ridge)[0])
                tube = (s >= 400) & (s <= 600)
                self.assertLess(h[tube].max() - h[tube][[0, -1]].max(), 2.)       # no climb inside
                self.assertGreater(134 - np.interp(500, s, h), 25)               # the ridge stays over it
        # under level ground it still dives, as an underpass does
        flat = lambda xy: np.full(len(xy), 100.)
        segs = self.chain([0, 200, 350, 650, 800, 1000], lambda k: {'tunnel': 'yes', 'layer': '-1'} if k == 2 else {})
        s, h = self.along(segs, fast_profile.solve(segs, flat)[0])
        self.assertLess(np.interp(500, s, h), 100 - fast_profile.TUNNEL_DEPTH + 2)

    def test_a_tunnel_passes_under_the_street_over_it(self):
        # an underpass shorter than two stations has none of its own inside to be pulled down:
        # it stayed level with the street it should pass under, a box across it in the game
        flat = lambda xy: np.full(len(xy), 100.)
        for length in (16, 30, 60):
            with self.subTest(length=length):
                xs = [0, 300, 500 - length / 2, 500 + length / 2, 700, 1000]
                segs = self.chain(xs, lambda k: {'highway': 'secondary', **({'tunnel': 'yes', 'layer': '-1'} if k == 2 else {})})
                street = [{'xy': [[500, -300], [500, 300]], 'nodes': [21, 22], 'tags': {'highway': 'primary'}, 'width': 14.}]
                prof, _ = fast_profile.solve(segs + street, flat)
                s, h = self.along(segs, prof)
                self.assertAlmostEqual(np.interp(300, *prof[5]), 100, delta=.05)          # the street stays
                self.assertLess(np.interp(500, s, h), 100 - fast_profile.UNDERPASS + .1)   # the tunnel dives
                self.assertLess(np.abs(np.diff(h) / np.diff(s)).max(), .07)                # by a ramp a car drives
        # a street that only meets the tunnel's mouth is not over it
        segs = self.chain([0, 300, 485, 515, 700, 1000], lambda k: {'tunnel': 'yes', 'layer': '-1'} if k == 2 else {})
        side = [{'xy': [[485, 0], [485, 300]], 'nodes': [3, 22], 'tags': {}}]
        s, h = self.along(segs, fast_profile.solve(segs + side, flat)[0])
        self.assertGreater(h.min(), 100 - fast_profile.UNDERPASS + 3)     # its own dive, not a street's clearance

    def test_an_arch_tagged_as_a_tunnel_is_not_dug_into_its_yard(self):
        # the houses are not known to the solve: a short tunnel, or a yard's way, keeps the soft pull
        flat = lambda xy: np.full(len(xy), 100.)
        for length, highway in ((22, 'service'), (60, 'residential'), (140, 'service')):
            with self.subTest(length=length, highway=highway):
                xs = [0, 300, 500 - length / 2, 500 + length / 2, 700, 1000]
                segs = self.chain(xs, lambda k: {'highway': highway, **({'tunnel': 'yes'} if k == 2 else {})})
                s, h = self.along(segs, fast_profile.solve(segs, flat)[0])
                self.assertGreater(h.min(), 100 - 2.5)
        # a street's tunnel 300 m long under level ground is a real one: all the way down
        segs = self.chain([0, 200, 350, 650, 800, 1000], lambda k: {'highway': 'secondary', **({'tunnel': 'yes'} if k == 2 else {})})
        s, h = self.along(segs, fast_profile.solve(segs, flat)[0])
        self.assertLess(h.min(), 100 - fast_profile.TUNNEL_DEPTH + .5)

    def test_the_grade_runs_smoothly_through_an_abutment(self):
        # a bridge's ends are nodes of two roads: with the change of grade held inside a segment
        # alone, the road broke at each of them (7 % at the worst tenth of Bern's bridges)
        valley = lambda xy: 100 - 12. * (np.abs(np.asarray(xy, dtype=float)[:, 0] - 500) < 150) + .03 * np.asarray(xy, dtype=float)[:, 0]
        segs = self.chain([0, 200, 350, 650, 800, 1000], lambda k: {'bridge': 'yes', 'layer': '1'} if k == 2 else {})
        s, h = self.along(segs, fast_profile.solve(segs, valley)[0])
        grade = np.diff(h) / np.diff(s)
        for x in (350, 650):
            k = int(np.argmin(np.abs(s - x)))
            self.assertLess(abs(grade[k] - grade[k - 1]), .01, x)

    def test_spans_mapped_in_pieces_are_joined_in_order(self):
        tags = [{}, {'bridge': 'yes'}, {'bridge': 'yes'}, {}, {'bridge': 'yes'}]
        segs = [{'xy': [[0, 0], [1, 0]], 'nodes': list(n), 'tags': t}
                for n, t in zip((('a', 'b'), ('c', 'b'), ('c', 'd'), ('d', 'e'), ('e', 'f')), tags)]
        index = {n: k for k, n in enumerate('abcdef')}
        kinds = np.array([fast_profile.kind(seg['tags']) == 'bridge' for seg in segs], dtype=int)
        found = sorted(fast_profile.chains(segs, index, kinds, 1))
        # d-c-b: the piece drawn c to d is turned to run on into the one drawn c to b
        self.assertEqual(found, [[(2, True), (1, False)], [(4, False)]])
        np.testing.assert_allclose(fast_profile.brim([3, 1, 2, 0, 5, 4]), [3, 3, 3, 3, 5, 4])
        np.testing.assert_allclose(fast_profile.majorant(np.arange(5.), np.array([0., 3, 1, 3, 0])), [0, 3, 3, 3, 0])

    def test_parallel_carriageways_share_height(self):
        # two oneway halves 12 m apart, 13 m wide (they overlap), over a DEM tilted across them
        dem=lambda xy: 40+np.asarray(xy)[:,1]*.15
        segs=[{'xy':[[0,0],[300,0]],'nodes':[1,2],'tags':{},'width':13.},
              {'xy':[[300,12],[0,12]],'nodes':[3,4],'tags':{},'width':13.}]
        prof,_=fast_profile.solve(segs,dem)
        a=np.interp(150,prof[0][0],prof[0][1]); b=np.interp(150,prof[1][0],prof[1][1])
        self.assertLess(abs(a-b),.05)
        far=[dict(segs[0]),dict(segs[1],xy=[[300,60],[0,60]])]
        prof,_=fast_profile.solve(far,dem)                      # apart: each keeps its ground
        self.assertGreater(abs(np.interp(150,prof[1][0],prof[1][1])-np.interp(150,prof[0][0],prof[0][1])),8)

    def test_station_ids_end_at_nodes(self):
        segs=self.chain([0,7,50,51.5])
        st,ids,pos,seg_of,run,nvar=fast_profile.stations(segs,{1:0,2:1,3:2,4:3})
        for k in range(len(segs)):
            run_ids=ids[seg_of==k]
            self.assertEqual((run_ids[0],run_ids[-1]),(k,k+1))
        self.assertEqual(len(set(ids.tolist())),nvar)


if __name__=='__main__':
    unittest.main()
