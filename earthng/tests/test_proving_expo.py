"""The exhibition of the asset library on the proving ground (proving_expo.py, expo.lua).

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_proving_expo.py"

expo.lua is drawn here with a sink that writes down every quad, so what a player drives past is
counted against the planet's own tables: every take once, in its tile, off the streets.
"""
import json
import re
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import expo_gallery
import proving_expo as expo
import proving_ground as ground

LUA = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r'
TABLES = ('facade_lib', 'shop_lib', 'wall_lib', 'house_lib', 'fence_lib', 'plant_lib', 'paving_lib', 'bits_lib', 'sign_lib', 'type_lib', 'pin_lib')
SINK = '''
  function(E, spec, i, j)
    local quads, items, shows, fails, models = {}, {}, {}, {}, {}
    local sink = {}
    local colours = {metal = 6, dark = 7, blue = 2, yellow = 1}
    function sink.quad(kind, a, b, c, d, solid) quads[#quads + 1] = {kind, a, b, c, d or false, solid or false} end
    function sink.model(shape, x, y, z) models[#models + 1] = {shape, x, y, z} end
    function sink.glyphs(text) local out = {}; for k = 1, #text do out[k] = text:sub(k, k) == ' ' and -1 or text:byte(k) % 200 end return out end
    function sink.cell(name) return assert(colours[name], name) end
    function sink.word() return true end
    function sink.has() return true end
    function sink.item(kind, name, side) items[#items + 1] = {kind, tostring(name)} end
    function sink.show(side, title, count) shows[#shows + 1] = {title, count or 0} end
    function sink.fail(what, short) fails[#fails + 1] = what .. ': ' .. tostring(short) end
    E.draw(E.slice(spec, i, j), sink)
    return quads, items, shows, fails, models
  end'''


def runtime():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute("mods = {}; require = function(name) local m = mods[name:match('[^/]+$')]; if not m then error(name) end; return m end")
    load = lua.eval("function(source, name) return assert(loadstring(source, '@' .. name))() end")
    for name in TABLES:
        lua.globals().mods[name] = load((LUA / f'{name}.lua').read_text(encoding='utf8'), name)
    # the flora's species with a model each, as the pack's manifest has them
    lua.globals().mods['flora'] = lua.eval('''(function()
        local F = {SPECIES = {}}
        for k = 1, 90 do F.SPECIES['species_' .. k] = true end
        function F.models(name)
          local k = tonumber(name:match('%d+'))
          local out = {{shape = '/a/' .. name .. '.cdae', height = .4 + (k % 9) * 2.4}}
          if k % 6 == 0 then out[2] = {shape = '/a/' .. name .. '_b.cdae', height = 9} end
          return out
        end
        return F end)()''')
    return lua, load((LUA / 'expo.lua').read_text(encoding='utf8'), 'expo')


def plain(value):
    """A Lua table as Python's own."""
    if not hasattr(value, 'items'):
        return value
    keys = list(value.keys())
    if keys and all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
        return [plain(value[k]) for k in range(1, len(keys) + 1)]
    return {k: plain(v) for k, v in value.items()}


class ExpoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua, cls.E = runtime()
        cls.spec = json.loads(json.dumps(expo.catalogue()))
        table = cls.lua.eval('function(f) local function conv(v) return v end return conv end')(None)
        cls.lua_spec = cls.table(cls.spec)
        draw = cls.lua.eval(SINK)
        cls.halls = {}
        for hall in cls.spec['halls']:
            quads, items, shows, fails, models = draw(cls.E, cls.lua_spec, hall['i'], hall['j'])
            cls.halls[hall['i'], hall['j']] = {
                'quads': plain(quads) or [], 'items': [tuple(x) for x in plain(items) or []], 'shows': [tuple(x) for x in plain(shows) or []],
                'fails': plain(fails) or [], 'models': plain(models) or []}
        cls.libs = {name: plain(cls.lua.globals().mods[name]) for name in TABLES}
        cls.items = [x for h in cls.halls.values() for x in h['items']]

    @classmethod
    def table(cls, value):
        if isinstance(value, dict):
            return cls.lua.table_from({k: cls.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return cls.lua.table_from([cls.table(v) for v in value])
        return value

    def once(self, kinds, expected):
        """Every take of these materials stands exactly once."""
        found = Counter(x for x in self.items if x[0] in kinds)
        self.assertEqual([x for x, n in found.items() if n != 1], [])
        self.assertEqual(len(found), expected)

    def test_every_hall_is_drawn_and_nothing_was_too_long_for_its_street(self):
        self.assertEqual(len(self.halls), 9)
        for at, hall in self.halls.items():
            self.assertEqual(hall['fails'], [], at)
            self.assertGreater(len(hall['quads']), 500, at)
        # a slice is one hall alone, and nothing off the island
        self.assertEqual(len(plain(self.E.slice(self.lua_spec, 0, -15))['halls']), 1)
        self.assertIsNone(self.E.slice(self.lua_spec, 9, 9))
        self.assertIsNone(self.E.slice(None, 0, 0))

    def test_a_label_is_words_not_a_table_s_key(self):
        for kind, words in {'w_kitchen': 'kitchen window', 'd_brit_pub': 'brit pub door', 'b_stalin': 'stalin balcony',
                            'x_downpipe_old': 'downpipe old', 'hw_l_plaster_white': 'plaster white'}.items():
            self.assertEqual(self.E.label(kind), words)

    @staticmethod
    def firsts(table):
        """The first volume of each atlas: the others hang in the gallery alone."""
        return {k: v for k, v in table.items() if not re.search(r'_\d+$', k)}

    def test_every_facade_take_stands_once(self):
        for look, atlas in self.firsts(self.libs['facade_lib']['atlases']).items():
            alias = atlas.get('alias') or {}
            count = 0
            for name, cell in atlas['cells'].items():
                if name not in alias:
                    count += sum(isinstance(k, int) for k in cell) if isinstance(cell, dict) else len(cell)
            self.once({atlas['kind']}, count)
        kinds = {a['kind'] for a in self.libs['facade_lib']['atlases'].values()}
        self.assertGreater(sum(1 for x in self.items if x[0] in kinds), 900)

    def test_every_shop_front_fence_gate_and_sign(self):
        for look, region in self.firsts(self.libs['shop_lib']['regions']).items():
            if self.E.NO_STREET[look]:
                self.once({'shop_front_' + look}, 0)
                continue
            self.once({'shop_front_' + look}, sum(len(v) for v in region['fronts'].values()))
        F = self.libs['fence_lib']
        self.once({'fence_lib'}, sum(len(K.get('cells') or []) for K in F['kinds'].values()) + sum(len(v) for v in F['gates'].values()))
        G = self.libs['sign_lib']
        self.once({'sign_body'}, sum(sum(isinstance(k, int) for k in B) if isinstance(B, dict) else 0 for B in G['body'].values()))
        self.once({'sign_display'}, sum(len(v) for v in G['display']['trades'].values()))
        self.once({'sign_poster'}, len(G['poster']['wide']) + len(G['poster']['tall']))
        self.once({'sign_mural'}, sum(isinstance(k, int) for k in G['mural']) if isinstance(G['mural'], dict) else len(G['mural']))

    def test_every_wall_roof_paving_and_plant(self):
        for wall in list(self.libs['wall_lib']['walls']) + list(self.libs['house_lib']['walls']):
            self.once({wall}, 1)
        seen = {x[0] for x in self.items}
        for roof in list(self.libs['wall_lib']['roofs']) + list(self.libs['house_lib']['roofs']):
            self.assertIn(roof, seen)
        for paving in self.libs['paving_lib']['metres']:
            self.once({paving}, 1)
        for family in self.firsts(self.libs['plant_lib']['families']).values():
            self.once({family['kind']}, sum(sum(isinstance(k, int) for k in p) for p in family['plants'].values()))
        B = self.libs['bits_lib']
        self.once({B['markKind']}, sum(len(v) for v in B['marks'].values()))
        self.once({B['coverKind']}, sum(len(v) for k, v in B['covers'].items() if k != 'east'))

    def test_every_tree_and_model(self):
        flora = [x for x in self.items if x[0].startswith('/a/')]
        self.assertEqual(len(flora), 105)
        self.assertEqual(len(set(flora)), 105)
        for name, shape in self.libs['pin_lib']['shapes'].items():
            self.once({shape['shape']}, 1)

    def test_every_picture_of_the_library_hangs_once(self):
        data = json.loads(expo_gallery.INDEX.read_text(encoding='utf8'))
        total = sum(n for _, n in data['classes'])
        self.assertEqual(sum(n for n, _ in data['runs']), total)
        self.assertGreater(total, 12_000)
        prints = [int(x[1]) for x in self.items if x[0].startswith('gallery_')]
        self.assertEqual(sorted(prints), list(range(total)))
        per = self.spec['gallery']['cols'] * self.spec['gallery']['rows']
        for kind, at in (x for x in self.items if x[0].startswith('gallery_')):
            self.assertEqual(kind, f'gallery_{int(at) // per}')
        self.assertLessEqual(self.spec['gallery']['cols'] * self.spec['gallery']['cell'], 1)
        # a cell in the atlas keeps the picture's proportions on the wall
        sizes = Counter()
        for hall in self.halls.values():
            for q in hall['quads']:
                if q[0].startswith('gallery_'):
                    sizes[round(abs(q[2][0] - q[1][0]) / (q[4][2] - q[1][2]), 2)] += 1
        expected = Counter()
        for n, aspect in data['runs']:
            expected[round(aspect, 2)] += n
        self.assertEqual(sizes, expected)

    def test_stands_keep_to_their_tile_and_off_the_streets(self):
        streets, cross = self.spec['streets'], (0., 500.)
        for at, hall in self.halls.items():
            for kind, *points, solid in hall['quads']:
                points = [p for p in points if p]
                xs, ys, zs = ([p[k] for p in points] for k in range(3))
                self.assertGreaterEqual(min(xs), 7, (at, kind))
                self.assertLessEqual(max(xs), 493, (at, kind))
                self.assertTrue(0 < min(ys) and max(ys) < 500, (at, kind))
                self.assertGreater(min(zs), -.7, (at, kind))
                for y in streets:
                    self.assertFalse(min(ys) < y + 8 and max(ys) > y - 8, (at, kind, y, min(ys), max(ys)))
            for shape, x, y, z in hall['models']:
                self.assertTrue(2 < x < 498 and 2 < y < 498, (at, shape))
                self.assertTrue(all(abs(y - s) > 9 for s in streets), (at, shape))

    def test_faces_look_out(self):
        """Every upright picture faces the street it stands on, every flat sheet the sky."""
        for at, hall in self.halls.items():
            for q in hall['quads']:
                kind, a, b, c = q[0], q[1], q[2], q[3]
                if not kind.startswith(('gallery_', 'sign_', 'shop_front', 'glyphs', 'kit_lib', 'pave_', 'street_')):
                    continue
                u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
                n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
                if abs(n[2]) > max(abs(n[0]), abs(n[1])):
                    self.assertGreater(n[2], 0, (at, kind))
                else:
                    street = min(self.spec['streets'], key=lambda s: abs(s - a[1]))
                    self.assertGreater(n[1] * (street - a[1]), 0, (at, kind))

    def test_the_board_counts_what_stands(self):
        census = {name: n for name, n in plain(self.E.census(self.lua_spec['gallery']))}
        shows = [s for h in self.halls.values() for s in h['shows']]
        by = lambda word: sum(n for title, n in shows if title.startswith(word))
        self.assertEqual(census['Windows, doors, balconies, fittings'] + census['Windows lit at night'], by('Windows, doors'))
        self.assertEqual(census['Shop fronts'], by('Shop fronts'))
        self.assertEqual(census['Walls'], by('Walls and roofs'))
        self.assertEqual(census['Garden plants'], by('Garden plants'))
        self.assertEqual(census['Pavings'], by('Pavings'))
        self.assertEqual(census['Leaves, litter, cracks, covers'], by('Leaves'))
        self.assertEqual(census['Murals'], by('Murals'))
        self.assertEqual(census['Trees, shrubs, herbs'], by('Trees'))
        self.assertEqual(census['All pictures of the library'], by('The whole library'))
        self.assertEqual(census['All pictures of the library'], 12849)
        # English only: the island's words are the game's
        self.assertFalse(re.search('[Ѐ-ӿ]', json.dumps([list(census), shows], ensure_ascii=False)))

    def test_every_material_is_one_the_planet_has(self):
        """The kinds with no table of their own are the generator's; a typo would draw orange."""
        known = {'yard', 'glyphs', 'glyphs_dark', 'pin_concrete', 'earth', 'road', 'roof', 'fence_mesh', 'fence_lib', 'sign_body', 'sign_display',
                 'sign_poster', 'sign_mural', 'street_marks', 'street_covers'}
        known |= {a[k] for a in self.libs['facade_lib']['atlases'].values() for k in ('kind', 'lit')}
        known |= {'shop_front_' + r for r in self.libs['shop_lib']['regions']} | {f['kind'] for f in self.libs['plant_lib']['families'].values()}
        for lib in ('wall_lib', 'house_lib'):
            known |= set(self.libs[lib]['walls']) | set(self.libs[lib]['roofs'])
        known |= set(self.libs['paving_lib']['metres']) | {self.libs['bits_lib']['kind']} | {s['kind'] for s in self.libs['bits_lib']['sets']}
        known |= set(plain(self.E.LAND))
        used = {q[0] for h in self.halls.values() for q in h['quads']}
        self.assertEqual({k for k in used if not k.startswith('gallery_')} - known, set())


class PrintTests(unittest.TestCase):
    """The cells of the gallery (expo_gallery.py): the magenta a subject was drawn on is not shown."""

    def cell(self, kind, draw):
        import tempfile
        import cv2
        import numpy as np
        import expo_gallery
        a = np.zeros((600, 600, 3), np.uint8)
        a[:] = (150, 45, 215)               # BGR
        draw(a)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / kind / f'{kind}-x-00.png'
            path.parent.mkdir()
            cv2.imwrite(str(path), a)
            out = expo_gallery.print_of(path).astype(int)
        self.assertEqual(out.shape, (expo_gallery.CELL, expo_gallery.CELL, 3))
        return out, expo_gallery.PAPER

    def pink(self, a):
        return ((a[..., 0] - a[..., 1] > 60) & (a[..., 2] - a[..., 1] > 30)).mean()

    def test_the_background_goes_and_the_subject_stays(self):
        def door(a):
            a[150:560, 200:400] = (40, 90, 30)
        out, paper = self.cell('door', door)
        self.assertEqual(self.pink(out), 0)
        self.assertLess(abs(out[4, 4] - paper).max(), 3)
        self.assertLess(abs(out[100, 84] - (30, 90, 40)).max(), 6)

    def test_a_railing_is_seen_through_and_a_white_border_is_not_a_picture(self):
        def fence(a):
            a[200:500, 60:540:40] = a[200:500, 61:541:40] = a[200:500, 62:542:40] = a[200:500, 63:543:40] = (40, 40, 40)
            a[200:210, 60:544] = a[490:500, 60:544] = (40, 40, 40)
            a[:30] = a[-30:] = a[:, :30] = a[:, -30:] = 255
        out, paper = self.cell('fence', fence)
        self.assertEqual(self.pink(out), 0)
        self.assertLess(abs(out[3, 3] - paper).max(), 3)

    def test_a_front_painted_in_the_background_s_colour_is_dyed(self):
        def front(a):
            a[100:500, 150:450] = (120, 30, 175)
            a[250:450, 200:400] = (30, 40, 50)
        out, paper = self.cell('front', front)
        self.assertEqual(self.pink(out), 0)
        self.assertGreater(abs(out[45, 84] - paper).max(), 25)      # the fascia is still there


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = ground.make_plan()

    def test_the_island_is_one_net_with_the_main_one(self):
        ways = [ids for ids, tag in self.plan.ways if 'highway' in tag]
        touching = defaultdict(set)
        for n, ids in enumerate(ways):
            for p in ids:
                touching[p].add(n)
        start = next(n for n, (ids, tag) in enumerate((w for w in self.plan.ways if 'highway' in w[1])) if tag.get('name') == 'EX-B3 1')
        seen, queue = {start}, [start]
        while queue:
            for p in ways[queue.pop()]:
                for m in touching[p] - seen:
                    seen.add(m)
                    queue.append(m)
        names = {tag.get('name') for n, (ids, tag) in enumerate(w for w in self.plan.ways if 'highway' in w[1]) if n in seen}
        for i, j in ((h['i'], h['j']) for h in expo.catalogue()['halls']):
            for street in (1, 2, 3):
                self.assertIn(f'{ground.code(i, j)} {street}', names)
        self.assertIn('До південного берега', names)

    def test_the_bridge_crosses_the_strait_and_the_land_is_level(self):
        import numpy as np
        h = lambda x, y: float(self.plan.height(np.float64(x), np.float64(y)))
        self.assertLess(h(expo.CAUSEWAY, -6350), -5)
        for tile in (t for t in self.plan.tiles.values() if t['block'] == 'expo'):
            for dx, dy in ((5, 5), (250, 250), (495, 495)):
                self.assertAlmostEqual(h(tile['i'] * 500 + dx, tile['j'] * 500 + dy), ground.BASE, places=2)

    def test_cameras(self):
        for name, tile in self.plan.tiles.items():
            if tile['block'] != 'expo':
                continue
            ids = [v['id'] for v in tile['views']]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertGreaterEqual(len(ids), 5, name)


if __name__ == '__main__':
    unittest.main()
