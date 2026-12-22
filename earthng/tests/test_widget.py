"""Regression checks for the map windows of world.lua: the landing picker, the atlas's map and
what stands on the screen while driving (the driving widget is gone, 24.11). Lua checks require
lupa (or out/test-tools)."""
import sys
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime


UK_LABELS = {'back': 'Повернутися до їзди', 'hide': 'Приховати', 'show': 'Показати мапу'}
EN_LABELS = {'back': 'Back to driving', 'hide': 'Hide', 'show': 'Show map'}
E2R = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r'


def load_world(lua, src):
    root = Path(__file__).resolve().parents[2] / 'mod/lua'
    for name in ('quality', 'detail', 'options'):
        lua.globals()['e2r_' + name] = lua.execute((root / f'ge/extensions/e2r/{name}.lua').read_text(encoding='utf8'))
    lua.execute("local old=require; require=function(n) local m=n:match('^ge/extensions/e2r/(%a+)$'); "
                "if m=='quality' or m=='detail' or m=='options' then return _G['e2r_'..m] else return old(n) end end")
    return lua.execute(src)


WINGUARD = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/winguard.lua'


class WindowGuardTests(unittest.TestCase):
    """winguard.lua: EarthNG windows stay in the main viewport, never focus themselves."""

    def guard(self, display=(1920, 1080), win=(1899, 150), size=(392, 719)):
        lua = LuaRuntime()
        lua.globals().winguard_src = WINGUARD.read_text(encoding='utf8')
        lua.execute('''
          moved, began, pinned, allocs, mouseDown, appearing = {}, {}, {}, 0, false, false
          view = {ID=0x11111111, Pos={x=0, y=0}, Size={x=0, y=0}, Flags=0}
          win = {x=0, y=0, w=0, h=0}
          im = {
            WindowFlags_NoCollapse=1, WindowFlags_AlwaysAutoResize=64, WindowFlags_NoFocusOnAppearing=4096,
            WindowFlags_NoDocking=2097152, ViewportFlags_IsMinimized=4096, Cond_Always=1,
            ImVec2=function(x, y) allocs = allocs + 1; return {x=x, y=y} end,
            GetMainViewport=function() return view end,
            SetNextWindowViewport=function(id) pinned[#pinned + 1] = id end,
            Begin=function(name, open, flags) began[#began + 1] = {name, open, flags}; return true end,
            IsWindowAppearing=function() return appearing end,
            IsMouseDown=function() return mouseDown end,
            GetWindowPos=function() return {x=win.x, y=win.y} end,
            GetWindowWidth=function() return win.w end,
            GetWindowHeight=function() return win.h end,
            SetWindowPos1=function(p, cond) moved[#moved + 1] = {p.x, p.y, cond}; win.x, win.y = p.x, p.y end,
          }
          wg = loadstring(winguard_src)()''')
        lua.execute(f'view.Size.x, view.Size.y = {display[0]}, {display[1]}; '
                    f'win.x, win.y, win.w, win.h = {win[0]}, {win[1]}, {size[0]}, {size[1]}')
        return lua

    def test_window_off_the_right_edge_is_pulled_back(self):
        # imgui.ini had EarthNG##mini at ViewportPos=1899,150 on a 1920x1080 game: a 21 px strip
        lua = self.guard()
        self.assertTrue(lua.eval('wg.keepInside(im)'))
        self.assertEqual(list(lua.eval('moved[1]').values()), [1920 - 392, 150, 1])
        # inside now: nothing more to do
        self.assertFalse(lua.eval('wg.keepInside(im)'))

    def test_window_above_and_left_and_too_tall(self):
        lua = self.guard(win=(-900, -300), size=(392, 1400))
        self.assertTrue(lua.eval('wg.keepInside(im)'))
        # taller than the screen: the title bar at the top
        self.assertEqual(list(lua.eval('moved[1]').values())[:2], [0, 0])

    def test_window_on_screen_is_left_alone(self):
        lua = self.guard(win=(453, 202), size=(1180, 720))
        self.assertFalse(lua.eval('wg.keepInside(im)'))
        self.assertEqual(lua.eval('#moved'), 0)

    def test_zero_or_minimised_display_is_untouched(self):
        lua = self.guard(display=(0, 0), win=(2541, 422), size=(720, 173))
        self.assertFalse(lua.eval('wg.keepInside(im)'))
        lua.execute('view.Size.x, view.Size.y = 1920, 1080; view.Flags = 4096')
        self.assertFalse(lua.eval('wg.keepInside(im)'))
        self.assertEqual(lua.eval('#moved'), 0)
        lua.execute('view.Flags = 0')
        self.assertTrue(lua.eval('wg.keepInside(im)'))

    def test_begin_pins_to_main_viewport_without_focus(self):
        lua = self.guard()
        lua.execute('''
          appearing = true
          wg.begin(im, 'EarthNG##mini', im.WindowFlags_NoCollapse + im.WindowFlags_AlwaysAutoResize)''')
        self.assertEqual(lua.eval('pinned[1]'), 0x11111111)
        self.assertEqual(lua.eval('began[1][1]'), 'EarthNG##mini')
        self.assertIsNone(lua.eval('began[1][2]'))
        self.assertEqual(lua.eval('began[1][3]'), 1 + 64 + 4096 + 2097152)
        # appearing: checked at once and pulled back
        self.assertEqual(lua.eval('#moved'), 1)

    def test_begin_waits_for_the_mouse_and_throttles(self):
        lua = self.guard()
        lua.execute('''
          mouseDown = true
          for i = 1, 30 do wg.begin(im, 'EarthNG##mini', 0) end''')
        self.assertEqual(lua.eval('#moved'), 0)   # the player may be dragging it
        lua.execute('''
          mouseDown = false
          wg.begin(im, 'EarthNG##mini', 0)''')
        self.assertEqual(lua.eval('#moved'), 1)
        # off screen again: found within CHECK frames, one ImVec2 for the session
        lua.execute('''
          win.x = 5000
          for i = 1, wg.CHECK do wg.begin(im, 'EarthNG##mini', 0) end''')
        self.assertEqual(lua.eval('#moved'), 2)
        self.assertEqual(lua.eval('allocs'), 1)
        self.assertEqual(lua.eval('#pinned'), 30 + 1 + lua.eval('wg.CHECK'))


class WidgetTests(unittest.TestCase):
    def test_map_ui_keeps_streaming(self):
        self.map_ui_flow('uk', UK_LABELS)

    def test_map_ui_in_english(self):
        # the UK and California packages: build_mod.py --lang en rewrites the LANG line
        self.map_ui_flow('en', EN_LABELS)

    def test_package_offers_its_own_buttons(self):
        lua = LuaRuntime()
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          require=function() return {} end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end''')
        src = (Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/world.lua').read_text(encoding='utf8').replace('local NATIVE = true', 'local NATIVE = false')
        lua.globals().mod = load_world(lua, src)
        shown = lua.eval('''function(status)
          local function up(fn, name)
            for i=1,100 do local n,v=debug.getupvalue(fn,i); if n==name then return v end end
          end
          local side=up(up(up(mod.onUpdate,'drawWindow'),'drawPicker'),'drawSidebar')
          up(mod.tick,'S').status=status
          local inPackage, out = up(side,'presetInPackage'), {}
          for _, p in ipairs(up(side,'PRESETS')) do if inPackage(p) then out[#out+1]=p[1] end end
          return table.concat(out, ',')
        end''')
        # Wales' box overlaps Bristol and Liverpool; only Welsh buttons
        wales = shown(lua.table_from({'area': 'uk-wales', 'packageBox': lua.table_from([-5.4, 51.35, -2.6, 53.45])}))
        self.assertEqual(wales.split(','), ['Cardiff', 'Swansea', 'Snowdonia', 'Aberystwyth', 'Conwy', 'Brecon Beacons'])
        # the whole UK: every UK button
        whole = shown(lua.table_from({'area': 'united-kingdom', 'packageBox': lua.table_from([-8.75, 49.4192, 1.9, 61.0])}))
        self.assertIn('Bristol', whole)
        self.assertIn('Stornoway', whole)
        self.assertNotIn('Times Square', whole)
        # the Ukraine box holds Bucharest and Iasi; the Romania box, Chernivtsi
        ukraine = shown(lua.table_from({'area': 'ukraine', 'packageBox': lua.table_from([22.1, 44.3, 40.3, 52.4])}))
        self.assertIn('Чернівці', ukraine)
        self.assertNotIn('Bucharest', ukraine)
        romania = shown(lua.table_from({'area': 'romania', 'packageBox': lua.table_from([20.2, 43.6, 29.8, 48.3])}))
        self.assertEqual(romania.split(',')[0], 'Bucharest')
        self.assertNotIn('Чернівці', romania)
        # a package the buttons do not know (a dev extract): by the box
        other = shown(lua.table_from({'area': 'kyiv', 'packageBox': lua.table_from([30.2, 50.2, 30.8, 50.6])}))
        self.assertEqual(other.split(','), ['Оболонь', 'Поділ', 'Хрещатик', 'Печерськ', 'Голосіїв', 'Біличі', 'Ірпінь', 'Бровари'])

    def test_atlas_covers_the_strip_and_the_street_line(self):
        # The compass strip and the street line are ImGui windows of their own: once they held
        # focus (a restart at 2520x1080) they stood over the open atlas. Not drawn while it is open.
        lua = LuaRuntime()
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          require=function() return {} end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end''')
        src = (Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/world.lua').read_text(encoding='utf8').replace('local NATIVE = true', 'local NATIVE = false')
        lua.globals().mod = load_world(lua, src)
        drawn = lua.eval('''function(bigMap)
          local function up(fn, name)
            for i=1,100 do local n,v=debug.getupvalue(fn,i); if n==name then return v end end
          end
          local draw, S = up(mod.onUpdate, 'drawWindow'), up(mod.tick, 'S')
          local LIMIT = up(draw, 'LIMIT')
          local calls = {}
          S.state, S.bigMap, S.location, S.pickerOpen = 'driving', bigMap, {street = 'A'}, false
          mod.compassDraw = function() calls[#calls+1] = 'compass'; return 40 end
          mod.location = {draw = function(_, _, _, off) calls[#calls+1] = 'line@' .. tostring(off) end}
          mod.poicard, mod.navigator = nil, nil
          LIMIT.navpanelDraw = function() return false end
          LIMIT.notices = function() end
          draw()
          return table.concat(calls, ',')
        end''')
        self.assertEqual(drawn(False), 'compass,line@40')
        self.assertEqual(drawn(True), '')

    def native_widget(self, basemap=True, browser=False):
        """world.lua in native mode with the real planetMap, a fake native and the built base map."""
        import json
        root = Path(__file__).resolve().parents[2]
        base = root / 'out/basemap'
        found = sorted((d for d in base.glob('*') if (d / 'index.json').exists()), key=lambda d: int(d.name)) if base.exists() else []
        if basemap and not found:
            self.skipTest('no base map: run earthng/build_basemap.py')
        lua = LuaRuntime()
        files = {}
        if basemap:
            files['/earthng/planet/basemap/index.json'] = found[-1] / 'index.json'
            files['/earthng/planet/basemap/labels.json'] = found[-1] / 'labels.json'
        files['/earthng/planet/coastline.json'] = root / 'mod/earthng/planet/coastline.json'
        if browser:
            for name in ('worldmap', 'poiindex'):
                lua.globals()[name + '_src'] = (root / f'mod/lua/ge/extensions/e2r/{name}.lua').read_text(encoding='utf8')

        def read_json(path):
            return lua.table_from(json.loads(files[path].read_text(encoding='utf8')), recursive=True)
        lua.globals().py_exists = lambda path: path in files
        lua.globals().py_json = read_json
        lua.globals().planet_src = (root / 'mod/lua/ge/extensions/e2r/planetMap.lua').read_text(encoding='utf8')
        lua.globals().maptheme_src = (root / 'mod/lua/ge/extensions/e2r/maptheme.lua').read_text(encoding='utf8')
        lua.globals().catalog_src = (root / 'mod/lua/ge/extensions/e2r/mapCatalog.lua').read_text(encoding='utf8')
        lua.globals().navigation_src = (root / 'mod/lua/ge/extensions/e2r/navigation.lua').read_text(encoding='utf8')
        lua.globals().navigator_src = (root / 'mod/lua/ge/extensions/e2r/navigator.lua').read_text(encoding='utf8')
        lua.globals().routing_src = (root / 'mod/lua/ge/extensions/e2r/routing.lua').read_text(encoding='utf8')
        lua.globals().winguard_src = (root / 'mod/lua/ge/extensions/e2r/winguard.lua').read_text(encoding='utf8')
        lua.globals().pins_src = (root / 'mod/lua/ge/extensions/e2r/pins.lua').read_text(encoding='utf8')
        for name in ('mapmotion', 'maproads', 'minimap', 'map_icons'):
            lua.globals()[name + '_src'] = (root / f'mod/lua/ge/extensions/e2r/{name}.lua').read_text(encoding='utf8')
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function(n) return require('ffi').new('char[?]', n) end,
            Button=function(label) return label == clicked end,
            Selectable1=function(label) return label == clicked end,
            GetIO=function() return {MouseWheel=0, DisplaySize={x=1280, y=720}} end,
            GetMousePos=function() return {x=-100,y=-100} end,
            GetItemRectMin=function() return {x=0,y=0} end,
            IsItemHovered=function() return false end,
            IsMouseDown=function() return false end,
            CalcTextSize=function(t) return {x=7*#t,y=13} end,
            GetStyle=function() return {ItemSpacing={x=4}, FramePadding={x=8, y=5}} end,
            GetWindowPos=function() return {x=380, y=620} end,
            GetWindowSize=function() return {x=600, y=76} end,
            GetCursorPosX=function() return 0 end, GetCursorPosY=function() return 0 end,
            WindowFlags_NoTitleBar=16, WindowFlags_NoResize=32, WindowFlags_NoMove=64,
            WindowFlags_NoBringToFrontOnFocus=128, WindowFlags_NoSavedSettings=256, WindowFlags_NoDocking=512,
            ImVec2=function(x, y) return {x=x, y=y} end,
            GetFontSize=function() return 13 end,
            GetFont=function() return nil end,
            GetContentRegionAvailWidth=function() return 280 end,
            GetContentRegionAvail=function() return {x=1100, y=640} end,
            GetFrameHeightWithSpacing=function() return 26 end,
            WindowFlags_NoCollapse=1, WindowFlags_AlwaysAutoResize=2, WindowFlags_NoScrollbar=4,
            WindowFlags_NoScrollWithMouse=8},
            {__index=function() return function() end end})
          FS={fileExists=function(_, path) return py_exists(path) end}
          jsonReadFile=function(path) return py_json(path) end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end
          countries={
            {id='ukraine', title='Україна', available=true, landing={lat=50.45, lon=30.52}},
            {id='zanzibar', title='Zanzibar', available=true, landing={lat=-6.16, lon=39.19}}}
          status={countries=countries, errors={}, packageBox={22, -6.5, 40.3, 52.4},
            coverage={{30.0, 50.0, 30.6, 50.3}, {30.5, 50.2, 31.0, 50.6}, {39.1, -6.4, 39.6, -5.7}},
            regions={{country='ukraine', coverage={{22, 44.3, 40.3, 52.4}}}, {country='zanzibar', coverage={{39.1, -6.4, 39.6, -5.7}}}}}
          fakeNative={status=function() return status end, refresh=function() end,
            mapRoads=function() return {} end,
            sectionPlaces=function(regions)
              local places = {}
              if type(regions) ~= 'table' then return places end
              for _, region in ipairs(regions) do
                local at = type(region) == 'table' and region.section == true and region.landing
                if type(at) == 'table' and type(at.lat) == 'number' and type(at.lon) == 'number' then
                  local title = region.title or region.id
                  places[#places + 1] = {title, at.lat, at.lon, region.country, title}
                end
              end
              return places
            end,
            at=function(lat, lon)
              for _, r in ipairs(status.regions) do
                local c = r.coverage[1]
                if lon >= c[1] and lon <= c[3] and lat >= c[2] and lat <= c[4] then
                  for _, k in ipairs(countries) do if k.id == r.country then return k end end
                end
              end
            end}
          local realRequire = require
          require=function(name)
            if name == 'ge/extensions/e2r/native' then return fakeNative end
            if name == 'ge/extensions/e2r/planetMap' then return loadstring(planet_src)() end
            if name == 'ge/extensions/e2r/maptheme' then return loadstring(maptheme_src)() end
            if name == 'ge/extensions/e2r/mapCatalog' then return loadstring(catalog_src)() end
            if name == 'ge/extensions/e2r/navigation' then return loadstring(navigation_src)() end
            if name == 'ge/extensions/e2r/navigator' then return loadstring(navigator_src)() end
            if name == 'ge/extensions/e2r/routing' then return loadstring(routing_src)() end
            if name == 'ge/extensions/e2r/winguard' then return loadstring(winguard_src)() end
            if name == 'ge/extensions/e2r/pins' then return loadstring(pins_src)() end
            for _, own in ipairs({'mapmotion', 'maproads', 'minimap', 'map_icons'}) do
              if name == 'ge/extensions/e2r/' .. own then
                loaded = loaded or {}
                loaded[own] = loaded[own] or loadstring(_G[own .. '_src'])()
                return loaded[own]
              end
            end
            if name == 'ge/extensions/e2r/worldmap' and worldmap_src then return loadstring(worldmap_src)() end
            if name == 'ge/extensions/e2r/poiindex' and poiindex_src then return loadstring(poiindex_src)() end
            if name == 'bit' then return realRequire('bit') end
            if name == 'ui/imguiUtils' then return {texObj=function(path) return {texId=1, path=path} end} end
            if name == 'ffi' then return realRequire('ffi') end
            return {}
          end
          function up(fn, name)
            for i=1,200 do
              local n,v=debug.getupvalue(fn,i)
              if not n then break end
              if n==name then return v end
            end
            error('missing upvalue '..name)
          end''')
        src = (root / 'mod/lua/ge/extensions/e2r/world.lua').read_text(encoding='utf8')
        lua.globals().mod = load_world(lua, src)
        lua.execute('''
          S=up(mod.tick,'S'); draw=up(mod.onUpdate,'drawWindow')
          picker=up(draw,'drawPicker'); side=up(picker,'drawSidebar'); drawMap=up(picker,'drawMap')
          S.status=status; S.coverage=status.coverage; S.state='pick'; S.now=10''')
        return lua

    def test_driving_draws_no_map_window_and_the_atlas_opens_at_the_car(self):
        lua = self.native_widget(basemap=False)
        lua.execute('''
          S.state='driving'; S.stream={}
          getPlayerVehicle=function() return nil end
          LIMIT=up(draw,'LIMIT')
          begun={}
          mod.winguard={begin=function(_, name) begun[#begun+1]=name end, keepInside=function() end}
          draw()
          assert(#begun==0, 'no window of ours while driving: '..table.concat(begun, ','))
          -- the atlas starts where the picker's map stood, zoomed to a town
          S.center={lat=25.78,lon=-80.22}; S.zoom=5
          local center, zoom = LIMIT.worldApi().start()
          assert(center.lat==25.78 and zoom==14)
          S.state='pick'
          assert(select(2, LIMIT.worldApi().start())==5)
        ''')

    def test_streamed_pins_draw_on_small_expanded_and_world_maps(self):
        lua = self.native_widget(basemap=False)
        lua.execute('''
          S.state='pick'; S.stream={}
          S.tiles={one={manifest={},brandPOIs={{kind='pin',cat='parking',lat=25.78,lon=-80.22}}}}
          local im=ui_imgui
          -- a pin is a badge with its mark from the atlas of pictograms (map_icons.png)
          pinsDrawn, marks=0, {}
          im.ImDrawList_AddImage=function(_,tex,a,b,u0,u1) pinsDrawn=pinsDrawn+1; marks[#marks+1]={u0.x,u0.y,b.x-a.x} end
          for _,size in ipairs({{360,180},{920,580},{1200,800}}) do
            drawMap(size[1],size[2],{center={lat=25.78,lon=-80.22},zoom=17,world=size[1]==1200})
          end
          assert(pinsDrawn==3, 'a pin survives expanding the viewport')
          local icons=require('ge/extensions/e2r/map_icons')
          local cell=icons.cells.parking
          assert(math.abs(marks[1][1]-(cell%icons.per)/icons.per)<1e-9 and math.abs(marks[1][2]-math.floor(cell/icons.per)/icons.rows)<1e-9)
          assert(marks[1][3]==16, 'the mark fills four fifths of a badge of radius 10')
          -- between two whole zoom levels the same pin stands on the same place of the map
          drawMap(920,580,{center={lat=25.78,lon=-80.22},zoom=16.6})
          assert(pinsDrawn==4)
        ''')

    def test_the_atlas_routes_to_a_place_and_the_route_is_drawn_and_dropped(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import routing_format
        import test_routing
        lua = self.native_widget(basemap=False)
        lua.globals().blob = routing_format.encode(routing_format.graph(test_routing.grid()))
        lua.execute('''
          -- the grid of test_routing in a frame of 1e-5 degrees a metre
          fakeNative.localPoint = function(lat, lon) return lon * 1e5, lat * 1e5 end
          fakeNative.toGeo = function(x, y) return y / 1e5, x / 1e5 end
          fakeNative.routing = function() return '/r.bin', 'demo' end
          fakeNative.readBytes = function() return blob end
          car = {x = 0, y = 0}
          getPlayerVehicle = function() return nil end
          vec3 = vec3 or function(x, y, z) return {x = x, y = y, z = z} end
          local function set(fn, name, value)
            for i = 1, 200 do
              local n = debug.getupvalue(fn, i)
              if not n then break end
              if n == name then debug.setupvalue(fn, i, value); return end
            end
            error('missing upvalue ' .. name)
          end
          LIMIT = up(draw, 'LIMIT')
          set(LIMIT.notices, 'focus', function() return car end)
          -- no base map here: the map's own picture is not what this test reads
          local planet = up(drawMap, 'planetMap')
          planet.draw, planet.drawLabels = function() end, function() end
          -- (the route is a path of points stroked once; a dashed leg is lines)
          lines = 0
          ui_imgui.ImDrawList_AddLine = function() lines = lines + 1 end
          ui_imgui.ImDrawList_PathLineTo = function() lines = lines + 1 end
          S.state, S.now, S.stream, S.pickerOpen = 'driving', 10, {tile = 500}, false
          api = LIMIT.worldApi()
          assert(api.canNavigate())
          assert(api.navigate(.005, .005))
          for k = 1, 100 do mod.navigator.step(function() return car end, 10 + k * .016, 'uk') end
          route = api.route()
          -- the atlas's map draws the line, stretched between two whole zoom levels as well
          drawMap(600, 400, {center = {lat = .0025, lon = .0025}, zoom = 15, world = true})
          whole = lines
          drawMap(600, 400, {center = {lat = .0025, lon = .0025}, zoom = 15.3, world = true})''')
        route = [lua.eval('route')[k] for k in (1, 2)]
        self.assertTrue(route[0].startswith('До цілі'), route)
        self.assertTrue(route[1].startswith('Через '), route)
        self.assertGreater(lua.eval('whole'), 4)
        self.assertEqual(lua.eval('lines'), 2 * lua.eval('whole'), 'the same line at a zoom on its way')
        dest = lua.eval('mod.navigator.destination()')
        self.assertAlmostEqual(dest.x, 500, delta=1)
        self.assertAlmostEqual(dest.y, 500, delta=1)
        lua.execute('api.clearRoute()')
        self.assertFalse(lua.eval('mod.navigator.active()'))
        self.assertIsNone(lua.eval('api.route()'))

    def test_landing_zones_do_not_overlap(self):
        lua = self.native_widget(basemap=False)
        rects = lua.eval('up(drawMap, "mergedCoverage")(status.coverage)')
        rects = [tuple(r.values()) for r in rects.values()]
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                overlap = min(a[2], b[2]) - max(a[0], b[0]) > 1e-9 and min(a[3], b[3]) - max(a[1], b[1]) > 1e-9
                self.assertFalse(overlap, (a, b))
        area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects)
        # two Kyiv boxes overlapping by 0.1 x 0.1, and Zanzibar
        expected = 0.6 * 0.3 + 0.5 * 0.4 - 0.1 * 0.1 + 0.5 * 0.7  # (on the 0.005 grid already)
        self.assertAlmostEqual(area, expected, places=6)

    def test_picker_lists_packs_and_flies_to_one(self):
        lua = self.native_widget()
        lua.execute('S.fitAll=true; clicked=nil; draw()')
        self.assertEqual(lua.eval('S.zoom'), lua.eval('S.zoom'))   # the window draws without errors
        self.assertGreater(lua.eval('S.center.lat'), -7)          # both packs in view
        lua.execute("clicked='Zanzibar##pack_zanzibar'; draw()")
        self.assertEqual(lua.eval('S.selectedPack'), 'zanzibar')
        self.assertAlmostEqual(lua.eval('S.center.lat'), -6.05, places=2)
        self.assertGreaterEqual(lua.eval('S.zoom'), 8)
        # the selected pack lists its own presets, which land at the place
        lua.execute("clicked='Stone Town##preset1'; draw()")
        self.assertAlmostEqual(lua.eval('S.marker.lat'), -6.163, places=3)

    def test_the_landing_chooser_has_the_atlas_design_and_the_maps_theme(self):
        # 1.4.0: the chart over the whole screen under the maps' theme (the site's by default), the
        # packs in a card at the left and the landing in a card at the bottom (world.lua drawPicker)
        lua = self.native_widget(basemap=False)
        lua.execute('''
          begun, sized, pushedColours = {}, {}, 0
          mod.winguard = {begin=function(_, name) begun[#begun+1] = name end, keepInside=function() end}
          ui_imgui.Begin = function(name) begun[#begun+1] = name end
          ui_imgui.SetNextWindowSize = function(size) sized[#sized+1] = {size.x, size.y} end
          ui_imgui.PushStyleColor2 = function() pushedColours = pushedColours + 1 end
          ui_imgui.PopStyleColor = function(n) pushedColours = pushedColours - (n or 1) end
          clicked = nil; draw()''')
        self.assertEqual(list(lua.eval('begun').values()), ['EarthNG##planet', 'EarthNG##planetcard', 'EarthNG##planetbar'])
        self.assertEqual(list(lua.eval('sized[1]').values()), [1280, 720], 'the chart takes the whole screen')
        self.assertEqual(lua.eval('sized[2][1]'), lua.eval("up(draw, 'LIMIT').PICK.card"))
        self.assertEqual(lua.eval('S.look.name'), 'site')
        self.assertEqual((lua.eval('S.mapW'), lua.eval('S.mapH')), (1280, 720 - 46 - 4))
        self.assertEqual(lua.eval('#S.pickBoxes'), 2, 'names keep off both cards')
        self.assertEqual(lua.eval('pushedColours'), 0, 'every colour pushed is popped')
        # another theme: the chooser follows the maps' setting
        lua.execute("mod.maptheme.setMap('day'); draw()")
        self.assertEqual(lua.eval('S.look.name'), 'day')

    def test_shared_browser_selects_a_pack_and_lands_on_a_listed_start_only_by_request(self):
        lua = self.native_widget(basemap=False, browser=True)
        lua.execute('''
          ui_imgui.BeginCombo = function(id) return id == drop end
          drop, clicked = '##browsePack', 'Zanzibar##browse_zanzibar'
          draw()
          assert(S.pickerBrowser.pack == 'zanzibar')
          assert(S.selectedPack == 'zanzibar')
          assert(S.center.lon > 39)
          assert(S.pickerBrowser.rows[1].title == 'Stone Town')
          drop, clicked = nil, 'Stone Town##browseResult1'
          draw()
        ''')
        self.assertAlmostEqual(lua.eval('S.marker.lat'), -6.163, places=3)
        self.assertEqual(lua.eval('S.state'), 'pick')

    def test_search_finds_cities_in_any_case(self):
        lua = self.native_widget()
        planet = lua.eval("require('ge/extensions/e2r/planetMap')")
        self.assertEqual(planet.lower('КИЇВ Ґанок Єнакієве Іршава'), 'київ ґанок єнакієве іршава')
        lua.globals().planet = planet
        first = lua.eval("planet.search('київ', 'uk', 5)[1]")
        self.assertAlmostEqual(first.lat, 50.43, places=1)
        self.assertEqual(lua.eval("planet.search('LVIV', 'en', 5)[1].name"), 'Lviv')

    def test_stock_minimap_graph_updates_without_traffic_while_parked(self):
        lua = self.native_widget(basemap=False)
        lua.execute('''
          step=up(mod.tick,'navStep'); build=up(step,'navBuild')
          function replace(fn, name, value)
            for i=1,200 do local n=debug.getupvalue(fn,i)
              if n==name then debug.setupvalue(fn,i,value); return end
            end
            error('missing '..name)
          end
          car={x=0,y=0,z=0}
          replace(build,'focus',function() return car end)
          graph={nodes={},buildSerial=0}; resets=0; invalidations=0
          map={getMap=function() return graph end, reset=function(nodes)
            resets=resets+1; graph={nodes=nodes,buildSerial=resets} end}
          ui_apps_minimap_roads={reset=function() invalidations=invalidations+1 end}
          vec3=function(x,y,z) return {x=x,y=y,z=z} end
          table.clear=function(t) for k in pairs(t) do t[k]=nil end end
          S.stream={}; S.tiles={a={}}; S.nav={}; S.navPending={}
          S.navPending[1]={key='a',data={segments={{1,10,11,'1-1',50,4,1,0,0,0,100,0,0}}}}
          -- (a rebuild goes to the game and the minimap in the frames after it: navStep's follow-up)
          function settle() for _=1,4 do if not S.navFollow then return end; step() end end
          S.now=10; step(); settle()
          assert(resets==1 and invalidations==1 and graph.nodes.e2r_n10)
          local keep=graph.nodes
          S.navPending[1]={key='a',data={segments={{2,11,12,'1-1',50,4,1,100,0,0,200,0,0}}}}
          S.now=10.1; step(); settle(); assert(resets==1)
          S.now=12.1; step(); settle()
          assert(resets==2 and graph.nodes==keep and graph.nodes.e2r_n12)
          assert(invalidations==2)
          S.now=14.2; step(); settle(); assert(resets==2)
          S.tiles={}; S.navDirty=true; S.now=16.3; step(); settle()
          assert(resets==3 and next(graph.nodes)==nil)
        ''')

    def test_traffic_kind_picks_its_cars(self):
        # simple: the game's simple_traffic (PropTraffic, never the PropParked ones); full: its
        # soft-body cars and trucks without police, whatever trafficSimpleVehicles says; a kind whose
        # cars are missing falls back to the game's own group
        lua = self.native_widget(basemap=False)
        lua.execute('''
          local seen = {}
          local function find(fn, name)
            if seen[fn] then return end
            seen[fn] = true
            for i=1,200 do
              local n,v=debug.getupvalue(fn,i)
              if not n then break end
              if n==name then return v end
              if type(v)=='function' then local r=find(v,name); if r then return r end end
            end
          end
          set=find(mod.onUpdate,'setTraffic') or find(mod.tick,'setTraffic')
          assert(set, 'setTraffic')
          local function replace(fn, name, value)
            for i=1,200 do local n=debug.getupvalue(fn,i)
              if n==name then debug.setupvalue(fn,i,value); return end
            end
          end
          replace(set,'navBuild',function() end)
          map={getMap=function() return {nodes={a={}}} end}
          setups={}
          gameplay_traffic={setupTraffic=function(amount, options) setups[#setups+1]={amount, options} end,
            deleteVehicles=function() end}
          gameplay_traffic_trafficUtils={getBaseGroupParams=function()
            return {filters={Type={car=1, truck=0.6}}, country='default', maxYear=0, minPop=50} end}
          core_multiSpawn={createGroup=function(amount, params)
            spawnParams[#spawnParams+1]=params; local g={} for k=1,amount do g[k]={model='simple_traffic'} end; return g end}
          FS={fileExists=function() return false end}
          spawnParams={}
          set(16, 'simple')
          set(8, 'full')
          set(8, 'agent')
          core_multiSpawn.createGroup=function() return {} end
          set(8, 'simple')
        ''')
        g = lua.globals()
        self.assertEqual(g.setups[1][1], 16)
        self.assertEqual(len(list(g.setups[1][2].vehGroup.values())), 16)
        simple, full = g.spawnParams[1], g.spawnParams[2]
        self.assertEqual(dict(simple.filters.Type), {'proptraffic': 1})
        self.assertIsNone(simple.maxYear)
        self.assertEqual(dict(full.filters.Type), {'car': 1, 'truck': 0.6})
        self.assertEqual(full.filters['Config Type'].Police, 0)
        self.assertEqual(full.minPop, 50)
        self.assertEqual(len(list(g.setups[2][2].vehGroup.values())), 8)
        for k in (3, 4):
            self.assertIsNone(g.setups[k][2].vehGroup)
        self.assertEqual(lua.eval("up(mod.tick,'S').trafficSource"), 'game cars')

    def map_ui_flow(self, lang, labels):
        lua = LuaRuntime()
        lua.globals().winguard_src = WINGUARD.read_text(encoding='utf8')
        lua.globals().motion_src = (E2R / 'mapmotion.lua').read_text(encoding='utf8')
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end,
            Button=function(label) return label == clicked end,
            GetIO=function() return {MouseWheel=0, DisplaySize={x=1280, y=720}} end,
            GetMousePos=function() return {x=0,y=0} end,
            GetItemRectMin=function() return {x=0,y=0} end,
            IsItemHovered=function() return false end,
            IsMouseDown=function() return false end,
            CalcTextSize=function() return {x=10,y=10} end,
            GetStyle=function() return {ItemSpacing={x=4}, FramePadding={x=8, y=5}} end,
            GetWindowPos=function() return {x=380, y=620} end,
            GetWindowSize=function() return {x=600, y=76} end,
            GetCursorPosX=function() return 0 end, GetCursorPosY=function() return 0 end,
            WindowFlags_NoTitleBar=16, WindowFlags_NoResize=32, WindowFlags_NoMove=64,
            WindowFlags_NoBringToFrontOnFocus=128, WindowFlags_NoSavedSettings=256, WindowFlags_NoDocking=512,
            ImVec2=function(x, y) return {x=x, y=y} end,
            GetContentRegionAvailWidth=function() return 360 end,
            GetContentRegionAvail=function() return {x=1100, y=640} end,
            GetFrameHeightWithSpacing=function() return 26 end,
            WindowFlags_NoCollapse=1, WindowFlags_AlwaysAutoResize=2, WindowFlags_NoScrollbar=4,
            WindowFlags_NoScrollWithMouse=8},
            {__index=function() return function() end end})
          require=function(n)
            if n=='ge/extensions/e2r/winguard' then return loadstring(winguard_src)() end
            if n=='ge/extensions/e2r/mapmotion' then motion_mod = motion_mod or loadstring(motion_src)(); return motion_mod end
            return {}
          end
          FS={fileExists=function() return false end}
          spawnParams={}
          maptileRequests=0
          jsonWriteFile=function(path, tbl) if tbl.type=='maptiles' then maptileRequests=maptileRequests+1 end end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end
          function up(fn, name, replacement)
            for i=1,100 do
              local n,v=debug.getupvalue(fn,i)
              if not n then break end
              if n==name then
                if replacement then debug.setupvalue(fn,i,replacement) end
                return v
              end
            end
            error('missing upvalue '..name)
          end
        ''')
        src = (Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/world.lua').read_text(encoding='utf8').replace('local NATIVE = true', 'local NATIVE = false')
        mod = load_world(lua, src.replace("local LANG = 'uk'", f"local LANG = '{lang}'"))
        lua.globals().mod = mod
        for key, label in labels.items():
            lua.globals()['label_' + key] = label
        lua.execute('''
          S=up(mod.tick,'S')
          draw=up(mod.onUpdate,'drawWindow')
          S.state='driving'; S.now=10; S.stream={}; S.viewDirty=true
          test=up(mod.onUpdate,'test')
          up(mod.tick,'test',{skipMap=true,manual=true})
          up(mod.tick,'placeSun',function() end)
          up(mod.tick,'readStatus',function() end)
          up(mod.tick,'replayStep',function() end)
          poses=0; tiles=0; collision=0
          up(mod.tick,'writePose',function() poses=poses+1 end)
          up(mod.tick,'updateTiles',function() tiles=tiles+1 end)
          up(mod.tick,'updateCollision',function() collision=collision+1; return true end)
          up(up(draw,'LIMIT').notices,'focus',function() return nil end)
          -- driving: no window; the picker opened over the drive (a landing elsewhere) is a map
          draw()
          assert(maptileRequests==0)
          S.pickerOpen=true; draw()
          assert(S.state=='driving' and S.pickerOpen)
          mod.tick(0.016)
          assert(poses==1 and tiles==1 and collision==1)
          -- the map asks the companion for its OSM tiles (none are on disk here)
          assert(maptileRequests==1)
          clicked=label_back; draw()
          assert(S.state=='driving' and not S.pickerOpen)
          S.pickerOpen=true
          clicked=label_hide; draw()
          assert(S.widgetHidden)
          local asked=maptileRequests
          mod.tick(0.016); draw()
          assert(poses==2 and tiles==2 and maptileRequests==asked)  -- a hidden map asks nothing
          clicked=label_show; draw()
          assert(not S.widgetHidden and S.state=='driving')
          mod.tick(0.016)
          assert(poses==3)
          clicked=nil; S.now=30; draw()
          assert(maptileRequests>asked)  -- shown again: asks again (retry after MAP_RETRY)
        ''')



if __name__ == '__main__':
    unittest.main()
