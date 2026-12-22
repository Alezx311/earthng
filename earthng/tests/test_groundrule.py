"""One decision of a point's open ground (mod/lua/ge/extensions/e2r/groundrule.lua, 16.12, the
ground's plan): the relief, the engine block's layer and the far surface from the same inputs.

The module alone: the fallback for nothing known, heath on a humid and on a dry slope, the site's
rock and debris, a smooth passage of the stone share, a beach without dunes, the desert's bare
floor, covers the rule leaves to their own rules. Then the generator with options.groundForm: a
heath slope of a humid climate keeps its sward where the old block painted rock, and two tiles
agree where the sward meets the stone.

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_groundrule.py"
"""
from collections import Counter
import math
import re
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np
from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua'


class GroundRuleModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True)
        cls.lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        cls.rule = cls.lua.eval('require')('ge/extensions/e2r/groundrule')

    def decide(self, **i):
        d = self.rule.decide(self.lua.table_from(i))
        return {k: d[k] for k in ('a', 'b', 'share', 'layer', 'stone', 'calm', 'wet', 'open', 'dir', 'source', 'conf')}

    def test_nothing_known_is_a_calm_meadow_with_low_confidence(self):
        d = self.decide()
        self.assertEqual(d['a'], 'meadow')
        self.assertEqual(d['layer'], 'lawn')
        self.assertEqual(d['stone'], 0)
        self.assertEqual(d['source'], 'fallback')
        self.assertLessEqual(d['conf'], .3)
        # stone the map drew is stone, on any slope
        self.assertEqual(self.decide(cover='scree', mapped=True, climate='temperate', humid=1, slope=12)['layer'], 'scree')
        self.assertEqual(self.decide(cover='bare_rock', mapped=True, climate='temperate', slope=5)['layer'], 'rock')
        # an unknown cover kind is not open ground: its own rule stands
        self.assertEqual(self.decide(cover='farmland', slope=10)['layer'], 'keep')
        self.assertEqual(self.decide(cover='forest', slope=45)['layer'], 'keep')
        self.assertEqual(self.decide(cover='something_new', slope=5)['layer'], 'keep')

    def test_a_mapped_rocks_gentle_ground_is_slabs_rubble_and_scree(self):
        # (16.12) a jebel massif's bare_rock polygon was one grey over its wadis (Wadi Rum)
        gentle = Counter(self.decide(cover='bare_rock', mapped=True, climate='desert', slope=6, screeNoise=n / 20)['layer']
                         for n in range(21))
        self.assertEqual(set(gentle), {'rock', 'rocky', 'scree'}, gentle)
        self.assertLess(gentle['rock'], 15)
        # its faces are rock whatever the noise
        for n in range(21):
            self.assertEqual(self.decide(cover='bare_rock', mapped=True, climate='desert', slope=35, screeNoise=n / 20)['layer'], 'rock')
        # a mapped scree is scree
        self.assertEqual(self.decide(cover='scree', mapped=True, slope=6, screeNoise=.9)['layer'], 'scree')

    def test_over_a_given_tree_line_rubble_is_grey_debris(self):
        # the Tauern's massif on the proving ground: a brown strip lay between a glacier and its rock
        for n in range(20):
            rock = self.decide(cover='bare_rock', mapped=True, climate='boreal', humid=.9, slope=6, screeNoise=n / 20, high=True)
            self.assertIn(rock['layer'], ('rock', 'scree'))
            steep = self.decide(cover='grassland', mapped=True, climate='boreal', humid=0, slope=35, screeNoise=n / 20, high=True)
            self.assertNotEqual(steep['layer'], 'rocky')
        self.assertEqual(self.decide(cover='bare_rock', mapped=True, climate='boreal', slope=6, screeNoise=.5)['layer'], 'rocky')

    def test_a_scarp_is_stone_under_a_humid_sky_in_ribs(self):
        # (16.12) a step much steeper than the land round it (site.lua scarp) is a crag: the
        # Quiraing's escarpment was all sward under the humid sky's 40-47 deg
        base = dict(cover='ground', climate='temperate', humid=1, slope=30)
        plain = self.decide(**base)
        self.assertEqual(plain['layer'], 'lawn')
        layers = Counter(self.decide(**base, scarp=1, screeNoise=n / 20)['layer'] for n in range(21))
        self.assertGreater(layers['rock'] + layers['rocky'], 10, layers)
        # ribs: the noise's low end keeps grass ledges
        self.assertGreater(layers['lawn'], 0, layers)
        # a weak scarp on a gentle slope is no crag
        self.assertEqual(self.decide(**dict(base, slope=14), scarp=.3, screeNoise=.5)['layer'], 'lawn')
        # no scarp, nothing changes
        self.assertEqual(self.decide(**base, scarp=0, screeNoise=.9)['layer'], plain['layer'])

    def test_a_humid_heath_keeps_its_sward_where_a_dry_one_is_rubble(self):
        humid = self.decide(cover='heath', mapped=True, climate='temperate', humid=1, slope=35)
        dry = self.decide(cover='heath', mapped=True, climate='steppe', humid=0, slope=35)
        self.assertEqual(humid['layer'], 'lawn')
        self.assertIn(dry['layer'], ('rocky', 'scree'))
        self.assertEqual(humid['a'], 'heath')
        # a crag is rock under any sky
        for h in (0, 1):
            self.assertEqual(self.decide(cover='heath', climate='temperate', humid=h, slope=60)['layer'], 'rock')

    def test_the_site_puts_rock_on_a_brow_and_scree_in_a_fan(self):
        brow = self.decide(cover='ground', climate='temperate', humid=1, slope=28, rock=.8, debris=0, moist=.3)
        fan = self.decide(cover='ground', climate='temperate', humid=1, slope=25, rock=.05, debris=.6, moist=.5)
        sward = self.decide(cover='ground', climate='temperate', humid=1, slope=38, rock=.1, debris=0, moist=.5)
        self.assertEqual(brow['layer'], 'rock')
        self.assertEqual(fan['layer'], 'scree')
        self.assertEqual(sward['layer'], 'lawn')
        self.assertEqual(brow['source'], 'site')
        self.assertGreater(brow['conf'], sward['conf'] - .01)
        # the relief takes the stone's share: the brow all, the fan most, the sward little
        self.assertGreater(brow['stone'], .9)
        self.assertGreater(fan['stone'], .5)
        self.assertLess(sward['stone'], .2)
        self.assertEqual(brow['b'], 'rock')
        self.assertEqual(fan['b'], 'scree')

    def test_the_stone_share_climbs_smoothly(self):
        for humid in (0, .5, 1):
            for site in (None, .3):
                last = None
                for tenth in range(150, 650):
                    i = dict(cover='heath', climate='temperate', humid=humid, slope=tenth / 10)
                    if site is not None:
                        i.update(rock=site, debris=0)
                    s = self.decide(**i)['stone']
                    if last is not None:
                        self.assertGreaterEqual(s, last - 1e-9)
                        self.assertLessEqual(s - last, .06, (humid, site, tenth))
                    last = s

    def test_a_beach_is_a_strand_and_a_dune_a_dune(self):
        beach = self.decide(cover='beach', mapped=True, climate='temperate', slope=3, water=20)
        self.assertEqual((beach['a'], beach['layer'], beach['calm']), ('beach', 'sand', True))
        dune = self.decide(cover='dune', mapped=True, climate='temperate', slope=8, water=300)
        self.assertEqual((dune['a'], dune['calm']), ('dune', False))
        desert_shore = self.decide(cover='beach', climate='desert', slope=4, water=200)
        self.assertEqual(desert_shore['a'], 'dune')
        self.assertGreater(beach['wet'], .5)

    def test_a_desert_floor_is_bare_with_sward_only_in_moist_hollows(self):
        flat = self.decide(cover='ground', surface='desert', climate='desert', slope=4, rock=0, debris=0, moist=.3)
        hollow = self.decide(cover='ground', surface='desert', climate='desert', slope=4, rock=0, debris=0, moist=.7)
        self.assertEqual((flat['a'], flat['layer']), ('hardpan', 'bare'))
        self.assertEqual(hollow['layer'], 'dry')
        # a mapped meadow in a desert is the mapper's, not the hardpan's
        self.assertNotEqual(self.decide(cover='meadow', mapped=True, climate='desert', slope=4)['a'], 'hardpan')
        # and a desert's rock face is rock
        self.assertEqual(self.decide(cover='ground', surface='desert', climate='desert', slope=4, rock=.9)['layer'], 'rock')

    def test_the_rule_has_no_place_in_it(self):
        src = (LUA / 'ge/extensions/e2r/groundrule.lua').read_text(encoding='utf8')
        code = '\n'.join(l.split('--')[0] for l in src.splitlines()).lower()
        for word in ('lat', 'lon', 'latitude', 'longitude', 'country', 'region', 'pin', 'glen', 'atacama', 'quiraing'):
            self.assertIsNone(re.search(rf'\b{word}\b', code), word)
        # the same input, the same answer; the input is left as it was
        i = self.lua.table_from(dict(cover='heath', slope=33, humid=.4, rock=.3, debris=.2, fray=.05))
        a, b = self.rule.decide(i), self.rule.decide(i)
        self.assertEqual((a.layer, a.stone), (b.layer, b.stone))
        self.assertEqual(i.slope, 33)
        # a table the caller keeps is filled anew: nothing of the last answer stays
        keep = self.lua.table()
        self.rule.decide(self.lua.table_from(dict(cover='heath', slope=60, humid=0)), keep)
        self.rule.decide(self.lua.table_from(dict(cover='heath', slope=5, humid=0)), keep)
        self.assertEqual((keep.layer, keep.stone, keep.b), ('lawn', 0, None))

    def test_keeps_says_what_decide_says_for_every_cover(self):
        # the generator skips the place's description where the cover keeps its own rule (keeps):
        # the same answer as the whole decision's, for each cover the rule knows and some it does not
        covers = (set(self.rule.OPEN.keys()) | set(self.rule.SHORE.keys()) | set(self.rule.WET.keys())
                  | set(self.rule.STONE.keys()) | {'forest', 'park', 'farmland', 'residential', 'orchard', None})
        n = 0
        for cover in covers:
            for surface in (None, 'sand', 'mud', 'gravel', 'ground'):
                for mapped in (False, True):
                    for climate, slope in (('temperate', 5), ('desert', 40), ('boreal', 75)):
                        i = dict(cover=cover, surface=surface, mapped=mapped, climate=climate, slope=slope,
                                 humid=1, rock=.8, debris=.6, moist=.5, scarp=.9)
                        i = {k: v for k, v in i.items() if v is not None}
                        self.assertEqual(self.rule.keeps(cover, surface, mapped),
                                         self.decide(**i)['layer'] == 'keep', (cover, surface, mapped, climate))
                        n += 1
        self.assertGreater(n, 400)

    def test_plants_never_grow_past_the_old_density(self):
        plants = lambda **i: self.rule.plantsOf(self.rule.decide(self.lua.table_from(i)))
        dry = plants(cover='ground', climate='desert', slope=3, rock=0, debris=0, moist=.3)
        wash = plants(cover='ground', climate='desert', slope=3, rock=0, debris=0, moist=.8)
        self.assertLess(dry, .05)
        self.assertGreater(wash, .9)
        self.assertEqual(plants(cover='heath', climate='temperate', humid=1, slope=70), 0)
        self.assertEqual(plants(cover='meadow', climate='temperate', slope=5), 1)
        self.assertEqual(plants(cover='forest', slope=5), 1)
        for i in (dict(), dict(cover='beach', slope=2), dict(cover='scree', mapped=True, slope=20)):
            self.assertLessEqual(plants(**i), 1)

    def test_the_way_downhill(self):
        d = self.decide(cover='meadow', slope=10, gx=.2, gy=0)      # rising east: downhill is west
        self.assertAlmostEqual(abs(d['dir']), math.pi, places=6)
        self.assertIsNone(self.decide(cover='meadow', slope=0, gx=0, gy=0)['dir'])


# a region frame at 20.5 E, 45.5 N (test_meadow.py's); Koeppen classes (biome.lua GROUP)
GEO = [0, 0, 20.5, 45.5, 1 / 78000, 0, 0, 1 / 111000]
SEA = 20
BWH, CFB, DFB = 4, 15, 26
GRASS, LUSH, DRY, BARE, ROCK, ROCKY, SAND, SCREE, WORN = 0, 16, 32, 4096, 8192, 16384, 32768, 131072, 262144
STONE = (ROCK, ROCKY, SCREE)


def climate(folder, cls, lon=20):
    """A 10 degree block (40-50 N, from `lon` east), every cell of class cls."""
    w = h = 600
    (folder / f'{(lon + 180) // 10}_13.bin').write_bytes(b'EKG1' + struct.pack('<HH', w, h) + bytes([cls]) * (w * h))


class GeneratorRule(unittest.TestCase):
    """generator.lua with options.groundForm: the block's layers and heights of a tile."""

    def start(self, cls):
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name)
        climate(root, cls)
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        self.gen = lua.execute((LUA / 'ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        biome = lua.eval('require')('ge/extensions/e2r/biome')
        biome.ROOT = root.as_posix() + '/'
        biome.present = True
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
        if hasattr(self, 'dir'):
            self.dir.cleanup()

    def table(self, v):
        if isinstance(v, dict):
            return self.lua.table_from({k: self.table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return self.lua.table_from([self.table(x) for x in v])
        return v

    def grid(self, height, grade, areas=(), i=0, wide=False, j=0, **options):
        n, step = (81, 25) if wide else (41, 25)
        heights = [SEA + height + grade * (k % n) * step for k in range(n * n)]
        rect = [-250, -250, 1750, 1750] if wide else [-250, -250, -250 + (n - 1) * step, 750]
        cells = [dict(roads=[], junctions=[], buildings=[], areas=list(areas), lines=[], points=[],
                      terrain=dict(rect=rect, nx=n, ny=n if wide else 41, heights=heights))]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=45.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, relief=False, terrainDetail=True, reliefStrength=2, reliefForms=2, **options)
        road = self.gen.build(self.table(cells), i, j, self.table(opts))[0]
        g = road.ground
        self.assertIsNotNone(g)
        count = int(g.n)
        h, l = list(self.unpack(g, 'heights', 2).values()), list(self.unpack(g, 'layers', 1).values())
        r = list(self.unpack(g, 'relief8', 1).values())
        codes = list(g.codes.values())
        out = {}
        for k in range(count * count):
            if l[k] == g.hole:
                continue
            x, y = g.x0 + (k % count) * g.step, g.y0 + (k // count) * g.step
            rel = (r[k] - 256 if r[k] > 127 else r[k]) * g.relief
            out[(x, y)] = (g.base + h[k] * g.range / 65535, int(codes[l[k]]), rel)
        return out

    @staticmethod
    def shares(squares):
        flags = Counter(v[1] for v in squares.values())
        return {k: v / len(squares) for k, v in flags.items()}

    HEATH = {'id': 'h', 'kind': 'heath', 'rings': [[[-200, -200], [700, -200], [700, 700], [-200, 700]]]}

    def over_net(self, cls, height, grade):
        """How far the block's squares lie over the collision net under them (options.groundPhysics)."""
        import numpy as np
        self.start(cls)
        gen, roads = self.gen, []

        class Keep:
            def build(self, *a):
                roads.append(gen.build(*a)[0])
                return roads[-1:]
        self.gen = Keep()
        pts = np.array([(x, y, v[0]) for (x, y), v in self.grid(height, grade, groundForm=True, groundPhysics=True).items()])
        over = np.full(len(pts), np.inf)
        for item in roads[0]['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if 'e2rf_col_' not in str(mesh.material):
                    continue
                v = np.array([(p.x + item.pos[1], p.y + item.pos[2], p.z + item.pos[3]) for p in mesh.verts.values()])
                f = [q.v for q in mesh.faces.values()]
                for a, b, c in ((v[f[k]], v[f[k + 1]], v[f[k + 2]]) for k in range(0, len(f), 3)):
                    det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
                    lo, hi = np.minimum(np.minimum(a, b), c), np.maximum(np.maximum(a, b), c)
                    m = np.where(((pts[:, :2] >= lo[:2]) & (pts[:, :2] <= hi[:2])).all(1))[0]
                    if abs(det) < 1e-6 or not len(m):
                        continue
                    dx, dy = pts[m, 0] - c[0], pts[m, 1] - c[1]
                    u = ((b[1] - c[1]) * dx + (c[0] - b[0]) * dy) / det
                    w = ((c[1] - a[1]) * dx + (a[0] - c[0]) * dy) / det
                    on = (u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6)
                    net = u * a[2] + w * b[2] + (1 - u - w) * c[2]
                    over[m[on]] = np.minimum(over[m[on]], (pts[m, 2] - net)[on])
        self.dir.cleanup()
        self.assertTrue(np.isfinite(over).all())
        return float(over.min()), float(np.median(over))

    def test_the_net_under_the_block_is_below_every_square_and_no_deeper_than_it_must(self):
        # (22.12: the rule's stone was counted whole, and the net lay 6 m under level grass)
        for cls, height, grade, most in ((CFB, 60, 0, 4.2), (DFB, 60, 0, 2.6), (CFB, 1500, .45, 8), (BWH, 60, .9, 9)):
            least, middle = self.over_net(cls, height, grade)
            self.assertGreater(least, .4, (cls, height, grade))
            self.assertLess(middle, most, (cls, height, grade))

    def test_a_humid_heath_slope_keeps_its_sward(self):
        # 35 deg under an oceanic sky: the old block painted it rubble and scree from 30 deg
        self.start(CFB)
        old = self.shares(self.grid(300, .7, areas=[self.HEATH]))
        new = self.shares(self.grid(300, .7, areas=[self.HEATH], groundForm=True))
        stone = lambda s: sum(s.get(f, 0) for f in STONE)
        sward = lambda s: sum(s.get(f, 0) for f in (GRASS, LUSH, DRY))
        self.assertGreater(stone(old), .6)
        self.assertGreater(sward(new), .8)
        self.assertLess(stone(new), .1)
        # a crag stays rock with the rule
        crag = self.shares(self.grid(300, 1.6, areas=[self.HEATH], groundForm=True))
        self.assertGreater(stone(crag), .8)

    def test_a_heaths_mapped_edge_is_frayed_not_a_ruled_line(self):
        # (16.12) a moor's straight edge against a meadow read as a line of green against straw:
        # the heath's straw now reaches past its polygon and the meadow's green into it, in tongues
        # (an oceanic sky: its meadow has no straw of its own; its heath's straw is a minority since
        # 17.12, test_a_humid_heath_is_green_with_straw_in_mottles)
        self.start(CFB)
        half = {'id': 'h', 'kind': 'heath', 'rings': [[[-200, -200], [250, -200], [250, 700], [-200, 700]]]}
        meadow = {'id': 'm', 'kind': 'grass', 'rings': [[[250, -200], [700, -200], [700, 700], [250, 700]]]}
        sq = self.grid(200, .02, areas=[half, meadow], groundForm=True)
        # the straw's share in 2 m strips across the edge: on the heath's side it falls off before
        # the line, on the meadow's it reaches past it, and no strip is a cliff of 0 to all
        strips = {}
        for (x, y), v in sq.items():
            if 200 <= x < 300:
                strips.setdefault(int(x // 2), []).append(v[1] == DRY)
        share = {k: sum(f) / len(f) for k, f in strips.items() if len(f) > 50}
        deep_heath = [v for k, v in share.items() if k * 2 < 230]
        deep_meadow = [v for k, v in share.items() if k * 2 >= 270]
        self.assertGreater(min(deep_heath), .12)
        self.assertLess(max(deep_meadow), .05)
        # inside 6 m of the line on either side both kinds are found, and the shares between pass
        # through middle values
        self.assertGreater(share[(250 + 4) // 2], .01)
        self.assertLess(share[(250 - 6) // 2], min(deep_heath) + .3)
        self.assertTrue(any(.05 < v < max(deep_heath) - .05 for k, v in share.items() if 240 <= k * 2 < 262), share)

    def test_a_heaths_straw_patches_have_no_ruled_edges(self):
        # (16.12) the straw was a 38 m value noise cut at a level: its lattice's rows were green
        # patches with straight edges along the map's axes in the driver's view (Glen Coe). The
        # edges' directions, seen over 30 m, now spread round the compass: within 10 deg of an
        # axis 22 % of them would be chance; the lattice's noise gave 33 %, the frayed one 19 %
        # (a continental sky's moor, two thirds straw)
        self.start(DFB)
        sq = self.grid(200, .02, areas=[self.HEATH], groundForm=True)
        xs, ys = sorted({x for x, _ in sq}), sorted({y for _, y in sq})
        ix, iy = {x: k for k, x in enumerate(xs)}, {y: k for k, y in enumerate(ys)}
        straw = np.zeros((len(ys), len(xs)))
        for (x, y), v in sq.items():
            straw[iy[y], ix[x]] = v[1] == DRY
        self.assertTrue(.5 < straw.mean() < .8, straw.mean())
        ker = np.ones(15) / 15
        a = np.apply_along_axis(lambda r: np.convolve(r, ker, 'same'), 0, straw)
        a = np.apply_along_axis(lambda r: np.convolve(r, ker, 'same'), 1, a)[15:-15, 15:-15]
        gy, gx = np.gradient(a)
        edge = np.hypot(gx, gy) > .05
        ang = np.degrees(np.arctan2(gy[edge], gx[edge])) % 90
        self.assertGreater(int(edge.sum()), 5000)
        self.assertLess(float(((ang < 10) | (ang > 80)).mean()), .26)

    def straw_map(self, cls):
        self.start(cls)
        sq = self.grid(200, .02, areas=[self.HEATH], groundForm=True)
        xs, ys = sorted({x for x, _ in sq}), sorted({y for _, y in sq})
        ix, iy = {x: k for k, x in enumerate(xs)}, {y: k for k, y in enumerate(ys)}
        straw = np.zeros((len(ys), len(xs)))
        for (x, y), v in sq.items():
            straw[iy[y], ix[x]] = v[1] == DRY
        return straw

    def test_a_humid_heath_is_green_with_straw_in_mottles(self):
        # (17.12, the recipe of photo 07) Glen Coe's moor in summer is green; the old rule laid two
        # thirds of an oceanic heath as straw in blots of 40 m with hard edges, a camouflage of
        # yellow and green seen from the road. Under a humid sky the straw is a minority and finer.
        wet, dry = self.straw_map(CFB), self.straw_map(DFB)
        self.assertTrue(.12 < wet.mean() < .4, wet.mean())
        self.assertTrue(.5 < dry.mean() < .8, dry.mean())
        # finer: more border per square of straw (a 2 m step's change between neighbours)
        def border(m):
            return (np.abs(np.diff(m, axis=0)).sum() + np.abs(np.diff(m, axis=1)).sum()) / max(1, min(m.sum(), (1 - m).sum()))
        self.assertGreater(border(wet), 1.4 * border(dry))

    def test_an_oceanic_upland_of_the_old_world_is_open_moor(self):
        # (17.12, photos 07 and 08) the Quiraing's bare slip stood under broadleaf woods: the
        # lattice of unmapped land knew no moor. Cfb and Cfc poleward of 50 deg, in the Old World,
        # over a line that goes from 300 m at 50 deg down to the shore by 57.5 deg.
        self.start(CFB)
        moor = self.lua.eval('function(g, class, lat, west, e) return g.moorOf({class = class, lat = lat, west = west}, e) end')
        f = lambda cls, lat, e, west=False: moor(self.gen, cls, lat, west, e)
        self.assertEqual(f(16, 57.6, 300), 1)          # the Quiraing
        self.assertEqual(f(15, 56.6, 150), 1)          # Glen Coe's floor
        self.assertEqual(f(15, 50.6, 450), 1)          # Dartmoor's top
        self.assertEqual(f(15, 50.6, 100), 0)          # Devon's lowland pasture and its woods
        self.assertTrue(0 < f(15, 53, 200) < 1)        # the Pennines' fringe
        self.assertEqual(f(15, 48.5, 900), 0)          # the Black Forest: south of 50 deg
        self.assertEqual(f(26, 60, 300), 0)            # a boreal hill (Dfb)
        self.assertEqual(f(16, 57, 300, True), 0)      # Alaska's panhandle: the New World's rainforest
        self.assertEqual(f(15, -55, 300), 1)           # (the south by the same latitude)

    def test_a_monsoon_slope_keeps_its_sward(self):
        # (17.12, photo 28) Mu Cang Chai's slopes of 30-40 deg are sward and terraces in the game's
        # summer, its monsoon; under the dry rule they were rubble, loam and straw (21 % stone, 19 %
        # bare, 25 % straw). Cwa is humid now, and a humid sky holds a steep slope as a mountain
        # grassland does. A dry summer (Csa) keeps its rubble, and Cfa, not judged by a photo of its
        # own, its old rule.
        def ground(cls, grade):
            self.start(cls)
            sh = self.shares(self.grid(300, grade, groundForm=True))
            self.tearDown()
            return (sum(sh.get(k, 0) for k in STONE), sh.get(BARE, 0) + sh.get(WORN, 0), sh.get(GRASS, 0) + sh.get(LUSH, 0))
        CWA, CSA, CFA = 11, 8, 14
        for grade in (.35, .7):
            stone, bare, green = ground(CWA, grade)
            self.assertEqual((stone, bare), (0, 0), grade)
            self.assertGreater(green, .7, grade)
        self.assertGreater(ground(CSA, .7)[0], .9)
        self.assertGreater(ground(CFA, .7)[0], .9)
        self.assertEqual(self.lua.eval('require')('ge/extensions/e2r/groundrule').humidOf(CWA), .8)

    def far_materials(self, cls, height, areas=(), **more):
        # triangles by material, each mesh of an item on its own (an item may hold several)
        self.start(cls)
        n = 41
        heights = [SEA + height + .02 * (k % n) * 25 for k in range(n * n)]
        cells = [dict(roads=[], junctions=[], buildings=[], areas=list(areas), lines=[], points=[],
                      terrain=dict(rect=[-250, -250, 750, 750], nx=n, ny=n, heights=heights))]
        opts = dict(tileSize=500, seaLevel=SEA, latitude=45.5, maxTrees=0, maxGrass=0, maxRocks=0, geo=GEO,
                    groundBlock=True, relief=False, terrainDetail=True, reliefStrength=2, reliefForms=2, far=True)
        opts.update(more)
        out = Counter()
        for m in self.gen.build(self.table(cells), 0, 0, self.table(opts)):
            for item in (m['items'].values() if m is not None and m['items'] is not None else ()):
                for k, mesh in (item.meshes.items() if item.kind == 'proc' and item.meshes else ()):
                    out[mesh.material or item.mats[k]] += len(mesh.faces) // 3
        return out

    def test_a_humid_alpine_belt_is_green_ground_in_the_far_ring(self):
        # (17.12, photo 07) the near block draws the belt's turf in its lawn layers, green under a
        # humid sky; the far ring drew it in the alpine gravel sheet, and Glen Coe's ridges were a
        # grey-brown wall over green near tiles. Under a humid sky the far belt is the common ground
        # (one material, as cheap as the sheet); a continental belt keeps its alpine turf.
        # (the scree of the belts over it, bio.ground, lies lower under an oceanic sky: half the
        # tile at 2400 m, an eighth under a continental one)
        wet, dry = self.far_materials(CFB, 2400), self.far_materials(DFB, 2400)
        self.assertEqual(set(wet), {'e2rf_ground', 'e2rf_scree'}, wet)
        self.assertEqual(set(dry), {'e2rf_alpine', 'e2rf_scree'}, dry)
        self.assertGreater(dry['e2rf_alpine'], .8 * sum(dry.values()), dry)
        self.assertEqual(sum(wet.values()), sum(dry.values()))
        # under the tree line both are the open land's own pairs, as before
        self.assertEqual(self.far_materials(CFB, 1500), self.far_materials(DFB, 1500))

    def test_a_humid_heath_is_green_ground_in_the_far_ring(self):
        # (17.12, photo 07) a mapped heath: the block draws it in the lawn's layers, the far ring
        # drew it in the heath's straw tint over the grass sheet, a grey-brown face with a 24 m
        # repeat 1-2 km off (two thirds of the far tiles on Aonach Eagach were heath, a third alpine)
        heath = dict(self.HEATH, rings=[[[-250, -250], [750, -250], [750, 750], [-250, 750]]])
        wet, dry = self.far_materials(CFB, 300, [heath]), self.far_materials(DFB, 300, [heath])
        self.assertNotIn('e2rf_heath', wet)
        self.assertGreater(wet['e2rf_ground'], .9 * sum(wet.values()), wet)
        self.assertGreater(dry['e2rf_heath'], .9 * sum(dry.values()), dry)

    def test_the_humid_far_ring_of_another_style_is_as_in_1_3_0(self):
        # (release 1.3.4) the swap of VEG.land.humidKinds is the real pack's: since 11d40bb the far
        # ring of every style drew a humid alpine belt and a mapped heath as the common ground
        heath = dict(self.HEATH, rings=[[[-250, -250], [750, -250], [750, 750], [-250, 750]]])
        for args in ((CFB, 2400), (CFB, 300, [heath])):
            other = self.far_materials(*args, realStyle=False)
            self.assertNotIn('e2rf_ground', other, (args[1], other))
            self.assertTrue({'e2rf_alpine', 'e2rf_heath'} & set(other), other)
            self.assertIn('e2rf_ground', self.far_materials(*args), args[1])

    def test_a_humid_alpine_belt_is_green_ground_on_a_near_tile_past_the_block(self):
        # (18.12, Glen Coe from Stob Coire Raineach) the near tiles 1-2 km off, past the engine's
        # block, drew the belt and a mapped heath in their 24 m sheets: a lattice of diamonds on the
        # slopes between the green block and the green far ring. Now the common ground whole, as the
        # far ring; a continental belt keeps its alpine, another style its sheets.
        heath = dict(self.HEATH, rings=[[[-250, -250], [750, -250], [750, 750], [-250, 750]]])
        wet, dry = self.far_materials(CFB, 2400, far=False), self.far_materials(DFB, 2400, far=False)
        self.assertNotIn('e2rf_alpine', wet, wet)
        self.assertGreater(wet['e2rf_ground'], 0, wet)
        self.assertGreater(dry['e2rf_alpine'], 0, dry)
        self.assertNotIn('e2rf_ground', dry, dry)
        other = self.far_materials(CFB, 2400, far=False, realStyle=False)
        self.assertGreater(other['e2rf_alpine'], 0, other)
        self.assertNotIn('e2rf_ground', other, other)
        moor = self.far_materials(CFB, 300, [heath], far=False)
        self.assertNotIn('e2rf_heath', moor, moor)
        self.assertGreater(self.far_materials(CFB, 300, [heath], far=False, realStyle=False)['e2rf_heath'], 0)
        # no more triangles than the sheets took
        self.assertLessEqual(sum(wet.values()), sum(dry.values()))
        # under the tree line the open land's own pairs, as before
        self.assertEqual(self.far_materials(CFB, 1500, far=False), self.far_materials(DFB, 1500, far=False))

    def test_a_desert_floor_is_bare_ground_not_dry_grass(self):
        self.start(BWH)
        old = self.shares(self.grid(600, .03, aridLawn=True))
        new_sq = self.grid(600, .03, aridLawn=True, groundForm=True)
        new = self.shares(new_sq)
        self.assertGreater(old.get(DRY, 0), .8)
        self.assertGreater(new.get(BARE, 0) + new.get(WORN, 0), .85)
        self.assertLess(new.get(SAND, 0), .01)
        # and its relief is a reg's, not a badland's cones
        rel = np.array([v[2] for v in new_sq.values()])
        self.assertLess(float(np.abs(rel).max()), 1.0)

    def test_a_beach_has_no_dune_waves(self):
        self.start(CFB)
        beach = {'id': 'b', 'kind': 'beach', 'rings': [[[-200, -200], [700, -200], [700, 700], [-200, 700]]]}
        rms = {}
        for on in (False, True):
            sq = self.grid(20, .02, areas=[beach], groundForm=on)
            rel = np.array([v[2] for v in sq.values() if v[1] == SAND])
            self.assertGreater(len(rel), 1000)
            rms[on] = float(np.sqrt((rel ** 2).mean()))
        self.assertLess(rms[True], rms[False] * .7)

    def test_two_tiles_agree_through_the_passage_to_stone(self):
        # a 42 deg heath across two tiles under an oceanic sky: sward, rubble and stone meet there
        self.start(CFB)
        def build(i):
            return self.grid(300, .9, areas=[dict(self.HEATH, rings=[[[-250, -250], [1750, -250], [1750, 1750], [-250, 1750]]])],
                             i=i, wide=True, groundForm=True)
        left, right = build(0), build(1)
        shared = [k for k in left if k in right]
        self.assertGreater(len(shared), 200)
        for k in shared:
            self.assertAlmostEqual(left[k][0], right[k][0], delta=.011)
            self.assertEqual(left[k][1], right[k][1])


    def test_four_tiles_and_their_corner_agree_in_any_order_and_vm(self):
        # 2 x 2 tiles of a 42 deg heath, each built in a VM of its own, in reverse order: every
        # shared side and the corner all four share have one height and one layer
        everywhere = dict(self.HEATH, rings=[[[-250, -250], [1750, -250], [1750, 1750], [-250, 1750]]])
        tiles = {}
        for i, j in ((1, 1), (0, 1), (1, 0), (0, 0)):
            if hasattr(self, 'dir'):
                self.dir.cleanup()
            self.start(CFB)
            tiles[(i, j)] = self.grid(300, .9, areas=[everywhere], i=i, j=j, wide=True, groundForm=True, groundPlants=True)
        layers = Counter(v[1] for v in tiles[(0, 0)].values())
        self.assertGreater(len(layers), 2)           # the passage is there: sward and stone
        pairs = [((0, 0), (1, 0)), ((0, 0), (0, 1)), ((1, 0), (1, 1)), ((0, 1), (1, 1)), ((0, 0), (1, 1)), ((1, 0), (0, 1))]
        corner = None
        for a, b in pairs:
            shared = [k for k in tiles[a] if k in tiles[b]]
            self.assertGreater(len(shared), 0 if a[0] != b[0] and a[1] != b[1] else 200, (a, b))
            for k in shared:
                self.assertAlmostEqual(tiles[a][k][0], tiles[b][k][0], delta=.011, msg=(a, b, k))
                self.assertEqual(tiles[a][k][1], tiles[b][k][1], (a, b, k))
            if a == (0, 0) and b == (1, 1):
                corner = shared
        self.assertTrue(corner)


if __name__ == '__main__':
    unittest.main()
