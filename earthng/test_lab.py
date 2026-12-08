"""The generator's lab (lab.lua): knobs for the world and for single tiles, their way into
generator.build through native.lua, and the pause menu's page that sets them.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_lab.py"

docs/PROVING_GROUND.md. Lua checks need lupa.luajit21.
"""
import json
from pathlib import Path
import re
import unittest

from lupa.luajit21 import LuaRuntime

import test_native
from test_options import to_py

ROOT = Path(__file__).resolve().parents[1]
E2R = ROOT / 'mod/lua/ge/extensions/e2r'
PAGE = ROOT / 'mod/ui/ui-vue/mods/earthng'
TUNE = "{roadLift=.12, groundDrop=.25, margin=.12, seat=1, seatDrop=-.04, seatMargin=.05, seatStep=12.5, " \
       "terrainStep=25, crown=.02, ruts=1, wear=1, smooth=1, lanes=1, taper=1, sidewalk=2, curb=.25, " \
       "pullFull=12, pullZero=70, fenceStep=4, wallThick=.2, pressEven=1}"


def lab(look="{block='postsoviet', asphalt='worn'}"):
    lua = LuaRuntime()
    lua.globals().lab = lua.execute((E2R / 'lab.lua').read_text(encoding='utf8'))
    lua.execute(f"quality = {{detail = 50, maxTrees = 1800}}; "
                f"lab.bind{{tune = {TUNE}, look = function() return {look} end, kitStyles = {{'brick', 'panel'}}, "
                f"kitWalls = {{'brick_red'}}, quality = function(key) return quality[key] end}}")
    return lua


class LabTests(unittest.TestCase):
    def test_untouched_lab_gives_the_generator_nothing(self):
        lua = lab()
        self.assertEqual(to_py(lua.eval("lab.resolve('r:0_0')")), {})
        self.assertEqual(to_py(lua.eval('lab.resolve(nil)')), {})
        self.assertTrue(lua.eval("lab.lookOf(nil, 'r:0_0') == nil"))

    def test_a_tile_wins_over_the_world_and_the_world_over_the_default(self):
        lua = lab()
        self.assertEqual(lua.eval("lab.get('crown', 'r:0_0')"), (.02, 'default'))
        self.assertEqual(lua.eval("lab.set('crown', .04)"), (.04, True))
        self.assertEqual(lua.eval("lab.get('crown', 'r:0_0')"), (.04, 'world'))
        self.assertEqual(lua.eval("lab.set('crown', .06, 'r:0_0')"), (.06, True))
        self.assertEqual(lua.eval("lab.get('crown', 'r:0_0')"), (.06, 'tile'))
        self.assertEqual(lua.eval("lab.get('crown', 'r:1_0')"), (.04, 'world'))
        self.assertEqual(to_py(lua.eval("lab.resolve('r:0_0')")), {'tune': {'crown': .06}})
        self.assertEqual(to_py(lua.eval("lab.resolve('r:1_0')")), {'tune': {'crown': .04}})
        # the tile set back to what the world gives has no value of its own
        self.assertEqual(lua.eval("lab.set('crown', .04, 'r:0_0')"), (.04, True))
        self.assertEqual(to_py(lua.eval('lab.scopes()')), {})
        # and the world set back to the default gives nothing again
        lua.execute("lab.set('crown', .02)")
        self.assertEqual(to_py(lua.eval("lab.resolve('r:0_0')")), {})

    def test_values_are_clamped_stepped_and_refused(self):
        lua = lab()
        self.assertEqual(lua.eval("lab.set('crown', 9)"), (.08, True))
        self.assertEqual(lua.eval("lab.set('sidewalk', 1.13)"), (1.25, True))
        self.assertEqual(lua.eval("lab.set('crown', 'x')"), (None, 'invalid value'))
        self.assertEqual(lua.eval("lab.set('look.block', 'atlantis')"), (None, 'invalid value'))
        self.assertEqual(lua.eval("lab.set('nothing', 1)")[0], None)

    def test_switches_reach_the_generator_as_numbers_and_the_look_as_slots(self):
        lua = lab()
        lua.execute("lab.set('wear', false); lab.set('seat', false, 'r:0_0'); lab.set('look.block', 'british', 'r:0_0')")
        lua.execute("lab.set('kit', 'off', 'r:0_0'); lab.set('kitStyle', 'brick'); lab.set('detail', 80, 'r:0_0')")
        got = to_py(lua.eval("lab.resolve('r:0_0')"))
        self.assertEqual(got['tune'], {'wear': 0, 'seat': 0})
        self.assertEqual(got['look'], {'block': 'british'})
        self.assertEqual(got['option'], {'kit': 'off', 'kitStyle': 'brick', 'detail': 80})
        # the pack's look is not changed, the tile's copy has the slot
        lua.execute("pack = {block = 'postsoviet', asphalt = 'worn'}; mine = lab.lookOf(pack, 'r:0_0')")
        self.assertEqual(to_py(lua.eval('mine')), {'block': 'british', 'asphalt': 'worn'})
        self.assertEqual(lua.eval('pack.block'), 'postsoviet')
        self.assertTrue(lua.eval("lab.lookOf(pack, 'r:5_5') == pack"))
        self.assertEqual((lua.eval("lab.switch('on', nil)"), lua.eval("lab.switch('off', true)"), lua.eval("lab.switch('auto', true)")),
                         (True, False, True))

    def test_defaults_follow_the_pack_and_the_quality(self):
        lua = lab()
        self.assertEqual(lua.eval("lab.get('look.block')"), ('postsoviet', 'default'))
        self.assertEqual(lua.eval("lab.get('look.asphalt')"), ('worn', 'default'))
        self.assertEqual(lua.eval("lab.get('look.verge')"), ('grass', 'default'))
        self.assertEqual(lua.eval("lab.get('detail')"), (50, 'default'))
        lua.execute('quality.detail = 70')
        self.assertEqual(lua.eval("lab.get('detail')"), (70, 'default'))
        # the seated ground's own defaults (generator.lua copies seatDrop and seatMargin over them)
        self.assertEqual(lua.eval("lab.get('groundDrop')"), (-.04, 'default'))
        self.assertEqual(lua.eval("lab.get('margin')"), (.05, 'default'))
        self.assertEqual(lua.eval("lab.get('terrainStep')"), (12.5, 'default'))

    def test_every_number_of_tune_is_a_knob(self):
        lua = lab()
        keys = {k['key']: g['key'] for g in to_py(lua.eval('lab.payload(nil)'))['groups'] for k in g['knobs']}
        self.assertEqual(keys['fenceStep'], 'advanced')
        self.assertEqual(keys['wallThick'], 'advanced')
        self.assertEqual(keys['crown'], 'road')
        for hidden in ('seatDrop', 'seatMargin', 'seatStep', 'pressEven'):
            self.assertNotIn(hidden, keys)

    def test_payload_says_where_a_value_comes_from(self):
        lua = lab()
        lua.execute("lab.set('crown', .04); lab.set('sidewalk', 3, 'r:0_0')")
        payload = to_py(lua.eval("lab.payload('r:0_0')"))
        json.dumps(payload)             # plain data: it goes to the page as JSON
        knobs = {k['key']: k for g in payload['groups'] for k in g['knobs']}
        self.assertEqual((knobs['crown']['from'], knobs['crown']['world'], knobs['crown'].get('tile')), ('world', .04, None))
        self.assertEqual((knobs['sidewalk']['from'], knobs['sidewalk']['tile'], knobs['sidewalk']['default']), ('tile', 3, 2))
        self.assertEqual(payload['scopes'], ['r:0_0'])
        self.assertTrue(payload['worldTouched'] and payload['tileTouched'])
        self.assertEqual([g['key'] for g in payload['groups']][:4], ['universe', 'look', 'buildings', 'road'])

    def test_report_says_what_is_in_force_for_a_tile(self):
        """The proving ground's card of the tile under the car: the asset set in force, and every
        other knob that is not at its default with where its value comes from."""
        lua = lab()
        report = to_py(lua.eval("lab.report('r:0_0', {'look'})"))
        json.dumps(report)
        self.assertEqual(to_py(report['changed']), {})                       # an untouched lab changes nothing
        look = {s['key']: s for s in report['groups']['look']}
        self.assertEqual(list(look), ['look.block', 'look.asphalt', 'look.markings', 'look.verge', 'look.buildings',
                                      'look.trees', 'look.statics'])
        self.assertEqual((look['look.block']['value'], look['look.block']['from'], look['look.block']['text']['en']),
                         ('postsoviet', 'default', 'Post-Soviet'))
        lua.execute("lab.set('crown', .04); lab.set('sidewalk', 3, 'r:0_0'); lab.set('look.block', 'british', 'r:0_0')")
        lua.execute("lab.set('wear', false, 'r:0_0')")
        report = to_py(lua.eval("lab.report('r:0_0', {'look'})"))
        changed = {k['key']: k for k in report['changed']}
        self.assertEqual(set(changed), {'crown', 'sidewalk', 'wear'})        # the look is listed whole, not here
        self.assertEqual((changed['crown']['from'], changed['crown']['value'], changed['crown']['default']), ('world', .04, .02))
        self.assertEqual((changed['sidewalk']['from'], changed['sidewalk']['default']), ('tile', 2))
        self.assertEqual((changed['wear']['value'], changed['wear']['default']), (False, True))
        self.assertTrue(changed['crown']['label']['uk'] and changed['crown']['label']['en'])
        block = next(s for s in report['groups']['look'] if s['key'] == 'look.block')
        self.assertEqual((block['value'], block['from'], block['text']['uk']), ('british', 'tile', 'Британія'))
        # another tile sees the world's change alone
        other = to_py(lua.eval("lab.report('r:5_5', {'look'})"))
        self.assertEqual([k['key'] for k in other['changed']], ['crown'])

    def test_file_round_trip_drops_what_it_does_not_know(self):
        lua = lab()
        lua.execute("saved = nil; lab.storage = {read = function() return saved end, write = function(cfg) saved = cfg end}")
        lua.execute("lab.set('crown', .04); lab.set('look.block', 'nordic', 'r:0_0')")
        saved = to_py(lua.eval('saved'))
        self.assertEqual(saved, {'schema': 'earthng-lab-v1', 'world': {'crown': .04}, 'tiles': {'r:0_0': {'look.block': 'nordic'}}})
        lua.execute("saved.world.gone = 5; saved.tiles['r:0_0'].crown = 'bad'; saved.tiles['r:9_9'] = {nothing = 1}")
        lua.execute('local keep = saved; lab.resetAll(); saved = keep; lab.load()')
        self.assertEqual(to_py(lua.eval("lab.resolve('r:0_0')")), {'tune': {'crown': .04}, 'look': {'block': 'nordic'}})
        self.assertEqual(to_py(lua.eval('lab.scopes()')), ['r:0_0'])
        # another schema is not read at all
        lua.execute("saved = {schema = 'other', world = {crown = .06}}; lab.load()")
        self.assertEqual(to_py(lua.eval('lab.resolve(nil)')), {})

    def test_reset(self):
        lua = lab()
        lua.execute("lab.set('crown', .04); lab.set('crown', .06, 'r:0_0'); lab.set('sidewalk', 3, 'r:0_0')")
        self.assertTrue(lua.eval("lab.reset('crown', 'r:0_0')"))
        self.assertEqual(lua.eval("lab.get('crown', 'r:0_0')"), (.04, 'world'))
        self.assertTrue(lua.eval("lab.reset(nil, 'r:0_0')"))
        self.assertFalse(lua.eval("lab.reset(nil, 'r:0_0')"))
        self.assertTrue(lua.eval('lab.resetAll()'))
        self.assertEqual(to_py(lua.eval("lab.resolve('r:0_0')")), {})


class NativeLabTests(unittest.TestCase):
    """native.lua hands each tile its own knobs and builds a tile again on request."""

    def make(self):
        lua, mod, cv = test_native.NativeTests('make').make()
        lua.globals().lab = lua.execute((E2R / 'lab.lua').read_text(encoding='utf8'))
        lua.execute(f"lab.bind{{tune = {TUNE}, kitStyles = {{'brick'}}}}")
        mod.lab = lua.globals().lab
        lua.execute('''
          seen = {}
          local build = stubGenerator.build
          stubGenerator.build = function(cells, i, j, options)
            seen[i .. '_' .. j .. (options.far and ':far' or options.horizon and ':horizon' or '')] = options
            return build(cells, i, j, options)
          end''')
        lat, lon = test_native.geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        for _ in range(400):
            mod.update(.016, 2)
            if mod.status().job.state != 'working':
                break
        return lua, mod

    def test_tile_under_the_car(self):
        lua, mod = self.make()
        self.assertEqual(tuple(mod.tileAt()), ('3_3', 'sample:3_3', 3, 3))
        self.assertEqual(tuple(mod.tileAt(10, 510)), ('0_1', 'sample:0_1', 0, 1))

    def test_a_tile_is_built_with_its_own_knobs(self):
        lua, mod = self.make()
        self.assertIsNone(lua.eval("seen['3_3'].tune"))
        self.assertIsNone(lua.eval("seen['3_3'].kit"))
        lua.execute("lab.set('crown', .04); lab.set('sidewalk', 3, 'sample:3_3'); lab.set('look.block', 'british', 'sample:3_3')")
        lua.execute("lab.set('kit', 'off', 'sample:3_3'); lab.set('kitStyle', 'brick', 'sample:3_3'); lab.set('detail', 90, 'sample:3_3')")
        lua.execute("landed = seen['2_3']")
        self.assertEqual(mod.rebuild('3_3'), 1)
        self.assertIsNone(mod.status().stream.ready['3_3'])
        for _ in range(300):
            mod.update(.016, 2)
        self.assertTrue(mod.status().stream.ready['3_3'])
        mine = lua.eval("seen['3_3']")
        self.assertEqual(to_py(mine.tune), {'crown': .04, 'sidewalk': 3})
        self.assertEqual(mine.look.block, 'british')
        self.assertEqual((mine.kit, mine.kitStyle, mine.detail), (False, 'brick', 90))
        # a neighbour was not built again: the very options table of the landing
        self.assertTrue(lua.eval("seen['2_3'] == landed"))
        self.assertIsNone(lua.eval("seen['2_3'].tune"))
        # every tile again: the world's value reaches them all
        self.assertGreater(mod.rebuild(), 1)
        for _ in range(600):
            mod.update(.016, 2)
        self.assertEqual(to_py(lua.eval("seen['2_3'].tune")), {'crown': .04})
        self.assertIsNone(lua.eval("seen['2_3'].look"))

    def test_native_without_the_lab_builds_as_before(self):
        lua, mod, cv = test_native.NativeTests('make').make()
        self.assertIsNone(mod.lab)
        lat, lon = test_native.geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        for _ in range(400):
            mod.update(.016, 2)
            if mod.status().job.state != 'working':
                break
        self.assertEqual(mod.status().job.state, 'ready')


def to_lua(value):
    """A plain Python value as Lua source."""
    if value is None:
        return 'nil'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return '{' + ', '.join(to_lua(v) for v in value) + '}'
    return '{' + ', '.join(f'[{to_lua(k)}] = {to_lua(v)}' for k, v in value.items()) + '}'


def card_world(here='D7'):
    """world.lua on a small proving ground, with the real lab and universes behind a stub of
    native.lua: what the page's card of the tile under the car is made of (M.polygonDetail)."""
    import proving_zones
    from test_options import WORLD_IM
    from test_widget import load_world
    tiles = [
        {'code': 'D7', 'i': -4, 'j': 1, 'block': 'main', 'zone': 'town', 'title': 'Панельки 9 поверхів',
         'titleEn': 'Panel, 9 floors', 'tags': 'building=apartments building:levels=9', 'at': [-48.87, -123.42], 'views': []},
        {'code': 'SN-B2', 'i': -12, 'j': -5, 'block': 'snow', 'zone': 'wild', 'title': 'Тайга', 'titleEn': 'Taiga',
         'tags': '', 'at': [-48.9, -123.5], 'views': [], 'universe': 'snow'}]
    plan = {'tile': 500, 'tiles': tiles, 'zones': [], 'themes': proving_zones.themes(),
            'blocks': [{'id': 'main', 'title': 'Основна сітка', 'titleEn': 'Main grid', 'universe': None},
                       {'id': 'snow', 'title': 'Сніг', 'titleEn': 'Snow', 'universe': 'snow'}]}
    lua = LuaRuntime()
    lua.globals().parking_mod = lua.execute((E2R / 'parking.lua').read_text(encoding='utf8'))
    lua.globals().winguard_mod = lua.execute((E2R / 'winguard.lua').read_text(encoding='utf8'))
    lua.execute(WORLD_IM)
    src = (E2R / 'world.lua').read_text(encoding='utf8').replace('local NATIVE = true', 'local NATIVE = false')
    lua.globals().mod = load_world(lua, src)
    lua.globals().lab = lua.execute((E2R / 'lab.lua').read_text(encoding='utf8'))
    lua.globals().U = lua.execute((E2R / 'universe.lua').read_text(encoding='utf8'))
    tile = next(t for t in tiles if t['code'] == here)
    lua.execute(f'''
      S = up(mod.tick, 'S')
      plan = {to_lua(plan)}
      at = {{i = {tile['i']}, j = {tile['j']}}}
      S.status = {{stream = {{country = 'polygon', tile = 500, ready = {{}}, scenes = {{}}, building = 1, queued = 2}},
        countries = {{{{id = 'polygon', title = 'Proving ground', polygon = plan}}}}}}
      up(mod.labTile, 'NATIVE', true)
      up(mod.labTile, 'native', {{lab = lab, universes = U,
        tileAt = function() return at.i .. '_' .. at.j, 'polygon:' .. at.i .. '_' .. at.j, at.i, at.j end}})
      lab.bind{{tune = {TUNE}, universes = U.choices(), climates = U.climates, rules = U.get,
        floraZones = {{{{'polissia', 'Полісся', 'Polissia'}}, {{'tropics', 'Тропіки', 'Tropics'}}}},
        universeOf = function(scope)
          local i, j = tostring(scope):match(':(-?%d+)_(-?%d+)$')
          local t = i and mod.polygonHere(tonumber(i), tonumber(j))
          return t and t.universe or nil
        end,
        look = function() return {{block = 'postsoviet', asphalt = 'worn'}} end,
        quality = function(key) return ({{detail = 50, maxTrees = 1800, maxGrass = 4000, maxRocks = 120}})[key] end}}
    ''')
    return lua


class TileCardTests(unittest.TestCase):
    """The proving ground's page tells what the tile under the car shows and which rules build it."""

    def detail(self, lua):
        d = to_py(lua.eval('mod.polygonDetail()'))
        json.dumps(d)                                        # plain data: it goes to the page as JSON
        return d

    def test_a_tile_of_the_main_grid(self):
        lua = card_world('D7')
        d = self.detail(lua)
        self.assertEqual((d['code'], d['titleEn'], d['zone'], d['key'], d['scope'], d['size']),
                         ('D7', 'Panel, 9 floors', 'town', '-4_1', 'polygon:-4_1', 500))
        self.assertEqual(d['block'], {'id': 'main', 'title': 'Основна сітка', 'titleEn': 'Main grid'})
        self.assertEqual(d['theme']['titleEn'], 'Town blocks')
        self.assertTrue(d['theme']['about'] and d['theme']['aboutEn'])
        self.assertEqual(d['tags'], 'building=apartments building:levels=9')
        self.assertEqual(d['at'], [-48.87, -123.42])
        self.assertNotIn('universe', d)                      # the place's own rules
        self.assertEqual([r['key'] for r in d['rules']], ['universe', 'climate', 'floraZone', 'feel'])
        self.assertEqual({s['key']: s['value'] for s in d['look']}['look.block'], 'postsoviet')
        self.assertEqual(to_py(d['changed']), {})
        self.assertEqual(d['state'], {'ready': False, 'scene': False, 'building': 1, 'queued': 2})
        self.assertFalse(d['pinned'])

    def test_the_labs_changes_are_listed_with_their_source(self):
        lua = card_world('D7')
        lua.execute("lab.set('crown', .04); lab.set('sidewalk', 3, 'polygon:-4_1'); lab.set('look.block', 'british', 'polygon:-4_1')")
        lua.execute("S.status.stream.ready['-4_1'] = true; S.status.stream.scenes['-4_1'] = true")
        d = self.detail(lua)
        changed = {k['key']: (k['value'], k['from'], k['default']) for k in d['changed']}
        self.assertEqual(changed, {'crown': (.04, 'world', .02), 'sidewalk': (3, 'tile', 2)})
        block = next(s for s in d['look'] if s['key'] == 'look.block')
        self.assertEqual((block['value'], block['from'], block['text']['en']), ('british', 'tile', 'British'))
        self.assertEqual((d['state']['ready'], d['state']['scene']), (True, True))
        # the whole world as another universe: the tile is built by its rules, and the card says whose choice it is
        lua.execute("lab.set('universe', 'mud')")
        d = self.detail(lua)
        self.assertEqual((d['universe']['id'], d['universe']['from'], d['universe']['label']['en']), ('mud', 'world', 'Mud'))
        self.assertTrue(d['universe']['about']['uk'])

    def test_a_tile_of_a_universe(self):
        lua = card_world('SN-B2')
        d = self.detail(lua)
        self.assertEqual((d['code'], d['zone'], d['block']['id']), ('SN-B2', 'wild', 'snow'))
        u = d['universe']
        self.assertEqual((u['id'], u['from']), ('snow', 'pack'))          # the plan names it for its own tile
        self.assertEqual(u['climate'], {'class': 27, 'name': 'boreal', 'snowline': -3000})
        self.assertIn(['mark', False], u['swaps'])
        look = {s['key']: (s['value'], s['from']) for s in d['look']}
        self.assertEqual(look['look.block'], ('nordic', 'universe'))
        self.assertEqual(look['look.markings'], ('none', 'universe'))
        self.assertEqual(look['look.asphalt'], ('worn', 'default'))      # the pack's own
        # what the universe turns off in the generator is listed as its doing
        changed = {k['key']: (k['value'], k['from']) for k in d['changed']}
        self.assertEqual(changed['lanes'], (False, 'universe'))
        self.assertEqual(changed['wear'], (False, 'universe'))
        self.assertEqual(changed['maxGrass'], (0, 'universe'))
        # taken out of its universe by hand: no universe, nothing changed
        lua.execute("lab.set('universe', 'none', 'polygon:-12_-5')")
        d = self.detail(lua)
        self.assertNotIn('universe', d)
        self.assertEqual(next(r for r in d['rules'] if r['key'] == 'universe')['from'], 'tile')
        self.assertEqual(to_py(d['changed']), {})

    def test_the_page_gets_the_card_with_the_plan(self):
        lua = card_world('SN-B2')
        lua.execute('pushed = {}; mod.polygonList()')
        sent = to_py(lua.eval('pushed[#pushed]'))
        json.dumps(sent)
        self.assertEqual(sent['name'], 'EarthNGPolygon')
        data = sent['data']
        self.assertEqual((data['here'], data['detail']['code'], data['mounted']), ('SN-B2', 'SN-B2', True))
        self.assertEqual(set(data['plan']['themes']), set(__import__('proving_zones').THEMES))
        # off the plan's subjects (the ring road, the sea): the rules are told all the same
        lua.execute('at.i, at.j = 40, 40; pushed = {}; mod.polygonList()')
        data = to_py(lua.eval('pushed[#pushed].data'))
        self.assertNotIn('here', data)
        self.assertNotIn('code', data['detail'])
        self.assertEqual(data['detail']['key'], '40_40')
        self.assertEqual(len(data['detail']['look']), 7)


class PageTests(unittest.TestCase):
    """The pause menu's tab: files the game's UI runtime loads from ui/ui-vue/mods/earthng."""

    def test_files(self):
        for name in ('index.js', 'call.js', 'style.js', 'Knob.vue', 'Settings.vue', 'Lab.vue', 'Polygon.vue', 'Edits.vue'):
            self.assertTrue((PAGE / name).is_file(), name)
        index = (PAGE / 'index.js').read_text(encoding='utf8')
        self.assertIn('export async function onLoad', index)
        self.assertIn('export async function onUnload', index)
        for card in ('Settings.vue', 'Lab.vue', 'Polygon.vue', 'Edits.vue'):
            self.assertIn(card, index)
            self.assertTrue((PAGE / card).is_file())

    def test_no_style_blocks(self):
        # the runtime's SCSS subset resolves no imports: the look is style.js, put into the page once
        for path in PAGE.glob('*.vue'):
            source = path.read_text(encoding='utf8')
            self.assertNotIn('<style', source, path.name)
            self.assertEqual(source.count('<template>'), 1, path.name)
            self.assertEqual(source.count('<script setup>'), 1, path.name)
        for card in ('Settings.vue', 'Lab.vue', 'Polygon.vue', 'Edits.vue'):
            self.assertIn('ensureStyle()', (PAGE / card).read_text(encoding='utf8'))

    def test_every_call_is_a_function_of_the_world(self):
        world = (E2R / 'world.lua').read_text(encoding='utf8')
        defined = set(re.findall(r'^function M\.(\w+)\(', world, re.M))
        called = set()
        for path in PAGE.glob('*.vue'):
            called |= set(re.findall(r"world\('(\w+)'", path.read_text(encoding='utf8')))
        self.assertTrue(called)
        self.assertEqual(called - defined, set())
        # and the same registration in Lua as in index.js
        for name in re.findall(r'id: "(earthng-\w+)"', (PAGE / 'index.js').read_text(encoding='utf8')):
            self.assertIn(f"id = '{name}'", world)

    def test_classes_used_are_styled(self):
        style = (PAGE / 'style.js').read_text(encoding='utf8')
        for path in PAGE.glob('*.vue'):
            for name in set(re.findall(r'class="(eng-[\w-]+)', path.read_text(encoding='utf8'))):
                self.assertIn('.' + name, style, f'{path.name}: {name}')

    def test_hooks_have_a_sender(self):
        world = (E2R / 'world.lua').read_text(encoding='utf8')
        for path in PAGE.glob('*.vue'):
            for hook in set(re.findall(r'events\.on\("(\w+)"', path.read_text(encoding='utf8'))):
                self.assertIn(f"guihooks.trigger('{hook}'", world, f'{path.name}: {hook}')


if __name__ == '__main__':
    unittest.main()
