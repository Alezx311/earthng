"""The look of the maps (maptheme.lua) and its settings in world.lua: one theme for the atlas and
the panel, the panel's own choice or the atlas's, the photo under the atlas.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_map_theme.py"

docs/MAP.md. Lua checks need lupa.luajit21.
"""
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import test_options
from test_options import to_py

ROOT = Path(__file__).resolve().parents[2]
E2R = ROOT / 'mod/lua/ge/extensions/e2r'


def theme():
    lua = LuaRuntime()
    lua.globals().mt = lua.execute((E2R / 'maptheme.lua').read_text(encoding='utf8'))
    # an engine colour: the four bytes as a number, like ImGui's GetColorU32
    lua.execute('''
      made = 0
      col = function(r, g, b, a)
        made = made + 1
        local function byte(v) return math.floor(v * 255 + .5) end
        return byte(r) + byte(g) * 256 + byte(b) * 65536 + byte(a or 1) * 16777216
      end
    ''')
    return lua


class ThemeTests(unittest.TestCase):
    def test_four_themes_with_the_same_keys_and_the_sites_first(self):
        lua = theme()
        themes = to_py(lua.eval('mt.THEMES'))
        self.assertEqual(themes, ['site', 'night', 'day', 'contrast'])
        self.assertEqual(lua.eval('mt.DEFAULT'), 'site')
        keys = None
        for name in themes:
            rgba = to_py(lua.eval(f'mt.rgba("{name}")'))
            if keys is None:
                keys = set(rgba)
            self.assertEqual(set(rgba), keys, name)
            for key in ('panel', 'text', 'accent', 'land', 'built', 'green', 'water', 'street', 'avenue', 'highway',
                        'route', 'routeRim', 'car', 'banner', 'bannerText', 'tintRoads'):
                self.assertIn(key, rgba, name)
        # the plan's night colours
        sw = to_py(lua.eval('mt.swatch("night")'))
        self.assertEqual((sw['land'], sw['built'], sw['green'], sw['water']), ('#152334', '#213248', '#1F4241', '#103E60'))
        self.assertEqual((sw['street'], sw['avenue'], sw['route'], sw['car']), ('#425774', '#6C8397', '#B7A0FF', '#72F2FF'))
        self.assertEqual(sw['panel'], '#101A2A')
        # the default is earthng.com's own palette (EarthNG-site src/site.css): panel, text, accent;
        # the route and the one filled button are the accent, with the site's ink on it
        sw = to_py(lua.eval('mt.swatch("site")'))
        self.assertEqual((sw['panel'], sw['text'], sw['accent'], sw['route']), ('#191F27', '#F4F2EB', '#FF8A43', '#FF8A43'))
        self.assertEqual(lua.eval('mt.PALETTES.site.actionText'), '#171209')
        self.assertEqual(lua.eval('mt.PALETTES.site.rule'), '#333C46')
        for name in themes:
            self.assertEqual(len(to_py(lua.eval(f'mt.SHORT.{name}'))), 2, name)
            self.assertIn('radius', to_py(lua.eval(f'mt.SIZES.{name}')), name)

    def test_unknown_values_fall_back_and_the_panel_inherits(self):
        lua = theme()
        self.assertEqual(lua.eval('mt.normalMap("sepia")'), 'site')
        self.assertEqual(lua.eval('mt.normalMap(nil)'), 'site')
        self.assertEqual(lua.eval('mt.normalMap("night")'), 'night', 'a profile that chose the night keeps it')
        self.assertEqual(lua.eval('mt.normalMinimap("sepia")'), 'inherit')
        self.assertEqual(lua.eval('mt.normalMinimap("contrast")'), 'contrast')
        lua.execute('mt.setMap("day")')
        self.assertEqual(lua.eval('mt.map()'), 'day')
        self.assertEqual(lua.eval('mt.minimap()'), 'day', 'inherit: the panel shows the atlas theme')
        lua.execute('mt.setMinimap("contrast")')
        self.assertEqual((lua.eval('mt.map()'), lua.eval('mt.minimap()')), ('day', 'contrast'))
        lua.execute('mt.setMinimap("inherit"); mt.setMap("broken")')
        self.assertEqual((lua.eval('mt.map()'), lua.eval('mt.minimap()')), ('site', 'site'))
        lua.execute('mt.setMap("day"); mt.setMinimap("contrast"); mt.reset()')
        self.assertEqual((lua.eval('mt.map()'), lua.eval('mt.minimapSetting()')), ('site', 'inherit'))

    def test_colours_are_made_once_per_theme_and_again_after_a_change(self):
        lua = theme()
        lua.execute('a = mt.colours("map", col); n1 = made; b = mt.colours("map", col); n2 = made')
        self.assertGreater(lua.eval('n1'), 20)
        self.assertEqual(lua.eval('n1'), lua.eval('n2'), 'the second frame makes no colour')
        self.assertTrue(lua.eval('a == b'))
        self.assertEqual(lua.eval('a.name'), 'site')
        self.assertEqual((lua.eval('a.routeW'), lua.eval('a.routeRimW')), (5, 8.5))
        # where a landing works: the accent, faint (the chooser's and the atlas's coverage)
        self.assertEqual(lua.eval('a.cover') % 16777216, lua.eval('a.accent') % 16777216)
        self.assertLess(lua.eval('a.cover'), lua.eval('a.coverRim'))
        lua.execute('mt.setMap("day"); c = mt.colours("map", col); m = mt.colours("minimap", col)')
        self.assertEqual((lua.eval('c.name'), lua.eval('m.name')), ('day', 'day'))
        self.assertNotEqual(lua.eval('c.route'), lua.eval('a.route'))
        lua.execute('mt.setMinimap("contrast"); m2 = mt.colours("minimap", col)')
        self.assertEqual(lua.eval('m2.name'), 'contrast')
        self.assertEqual(lua.eval('mt.colours("map", col).name'), 'day', 'the panel\'s own theme leaves the atlas')

    def test_the_window_style_skips_what_the_binding_lacks(self):
        lua = theme()
        lua.execute('''
          im = {ImVec4 = function(r, g, b, a) return {r, g, b, a} end, Col_WindowBg = 2, Col_Text = 0}
          st = mt.style(im, 'map')
        ''')
        colours = to_py(lua.eval('st.colors'))
        self.assertEqual(sorted(c[0] for c in colours), [0, 2])


class LookSettingsTests(unittest.TestCase):
    """world.lua's options of the group 'look' (Пауза → EarthNG → Налаштування → Вигляд)."""

    def world(self, disk=None):
        return test_options.WidgetSyncTests.world(self, disk)

    def test_the_look_group_and_its_defaults(self):
        lua = self.world()
        listed = {d['key']: d for d in to_py(lua.eval('o.list()'))}
        # (minimapZoom joins them where the game's minimap module is: not in this harness)
        for key, value in (('mapTheme', 'site'), ('minimapTheme', 'inherit'), ('earthngMinimap', 'styled')):
            self.assertEqual((listed[key]['group'], listed[key]['value']), ('look', value), key)
        self.assertEqual([v['value'] for v in listed['mapTheme']['values']], ['site', 'night', 'day', 'contrast'])
        self.assertEqual([v['value'] for v in listed['minimapTheme']['values']], ['inherit', 'site', 'night', 'day', 'contrast'])
        self.assertIn('swatch', listed['mapTheme']['values'][0])
        self.assertEqual(listed['mapTheme']['values'][0]['swatch']['route'], '#FF8A43')
        payload = to_py(lua.eval('o.payload()'))
        look = [g for g in payload['groups'] if g['key'] == 'look'][0]
        self.assertEqual([a['key'] for a in look['actions']], ['lookReset'])

    def test_a_theme_change_reaches_the_maps_and_the_file_and_reset_puts_back(self):
        lua = self.world()
        lua.execute("o.set('mapTheme', 'contrast', 'test'); o.set('minimapTheme', 'day', 'test')")
        self.assertEqual((lua.eval('mod.maptheme.map()'), lua.eval('mod.maptheme.minimap()')), ('contrast', 'day'))
        self.assertEqual((lua.eval('disk.mapTheme'), lua.eval('disk.minimapTheme')), ('contrast', 'day'))
        lua.execute("o.set('mapTheme', 'sepia', 'test')")
        self.assertEqual(lua.eval("o.get('mapTheme')"), 'contrast', 'an unknown value is refused')
        lua.execute("o.set('earthngMinimap', 'stock', 'test'); o.set('mapPhoto', true, 'test')")
        lua.execute("mod.optionsAction('lookReset')")
        for key, value in (('mapTheme', 'site'), ('minimapTheme', 'inherit'), ('earthngMinimap', 'styled'),
                           ('mapPhoto', False)):
            self.assertEqual(lua.eval(f"o.get('{key}')"), value, key)
        self.assertEqual(lua.eval('mod.maptheme.minimap()'), 'site')

    def test_a_profile_from_before_moves_to_the_new_default_once(self):
        # 1.4.0: the default is the site's theme. A file saved before has 'night' whether chosen or
        # not (the registry writes every option): it moves once (world.lua LIMIT.lookMigrate)
        old = self.world("{lang = 'uk', mapTheme = 'night', minimapTheme = 'day'}")
        self.assertEqual(old.eval("o.get('mapTheme')"), 'site')
        self.assertEqual((old.eval('disk.mapTheme'), old.eval('disk.lookRev')), ('site', 2))
        self.assertEqual(old.eval("o.get('minimapTheme')"), 'day', "the panel's own choice stays")
        # another theme chosen before stays; a night chosen since stays
        self.assertEqual(self.world("{mapTheme = 'contrast'}").eval("o.get('mapTheme')"), 'contrast')
        chosen = self.world("{mapTheme = 'night', lookRev = 2}")
        self.assertEqual(chosen.eval("o.get('mapTheme')"), 'night')
        # a fresh profile: the site's, and any save says the file was written after the change
        fresh = self.world()
        self.assertEqual(fresh.eval("o.get('mapTheme')"), 'site')
        fresh.execute("o.set('mapTheme', 'night', 'test')")
        self.assertEqual((fresh.eval('disk.mapTheme'), fresh.eval('disk.lookRev')), ('night', 2))
        again = self.world("{mapTheme = 'night', lookRev = 2}")
        self.assertEqual(again.eval('mod.maptheme.map()'), 'night')

    def test_the_game_minimap_mode_is_never_written(self):
        lua = self.world()
        lua.execute('''
          written = {}
          settings = {setValue = function(k, v) written[#written + 1] = k end, getValue = function() end}
          o.set('earthngMinimap', 'stock', 'test'); o.set('earthngMinimap', 'styled', 'test')
          o.set('minimapTheme', 'contrast', 'test')
        ''')
        self.assertNotIn('minimapMode', to_py(lua.eval('written')) or [])

    def test_the_photo_starts_off_in_a_new_profile_and_stays_on_in_an_old_one(self):
        # a new profile: nothing saved, the drawn chart
        lua = self.world('{lang = "uk"}')
        lua.execute('S.mapPhotoOld = false; o.restore(disk, true)')
        self.assertFalse(lua.eval("o.get('mapPhoto')"))
        # a profile from before (its tune saved, no mapPhoto): the photo as it was
        lua = self.world()
        lua.execute('S.mapPhoto = nil; S.mapPhotoOld = true')
        self.assertTrue(lua.eval("o.get('mapPhoto')"))
        # an explicit choice is read as it is
        lua = self.world('{lang = "uk", tune = {quality = 50}, mapPhoto = false}')
        lua.execute('S.mapPhotoOld = true; o.restore(disk, true)')
        self.assertFalse(lua.eval("o.get('mapPhoto')"))
        lua = self.world('{lang = "uk", mapPhoto = true}')
        lua.execute('S.mapPhotoOld = false; o.restore(disk, true)')
        self.assertTrue(lua.eval("o.get('mapPhoto')"))


if __name__ == '__main__':
    unittest.main()
