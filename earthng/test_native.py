"""LuaJIT tests for mounted source discovery and budgeted native generation.

Run with: python -m unittest discover -s earthng -p test_native.py
"""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
from lupa.luajit21 import LuaRuntime

sys.path.insert(0, str(ROOT / 'earthng'))
import country_format as binary


def fixture(size=4):
    base = '/earthng/countries/demo/'
    region_path = base + 'regions/sample.json'
    geo = [0, 0, 20, 40, .00001, .000004, -.000003, .00001]
    country = dict(schemaVersion=1, kind='earthng-country', id='demo', title='Demo', version='1',
                   runtime='native', sourceFormat='earthng-features-v1', coverage=[[19, 39, 21, 41]],
                   regions=[dict(id='sample', manifest=region_path, coverage=[[19, 39, 21, 41]])])
    region = dict(schemaVersion=1, id='sample', runtime='lua', tileSize=500, cellSize=1000,
                  geo=geo, bounds=[19, 39, 21, 41], cells={})
    files = {base + 'manifest.json': country, region_path: region}
    for i in range(size):
        for j in range(size):
            bounds = [i * 1000, j * 1000, (i + 1) * 1000, (j + 1) * 1000]
            path = base + f'regions/sample/cells/{i}_{j}.json'
            region['cells'][f'{i}_{j}'] = dict(path=path, bounds=bounds)
            files[path] = dict(roads=[], junctions=[], buildings=[], areas=[], lines=[], points=[],
                               terrain=dict(rect=bounds, nx=2, ny=2, heights=[0] * 4))
    return files


def geographic(x, y):
    return 40 - .000003 * x + .00001 * y, 20 + .00001 * x + .000004 * y


class NativeTests(unittest.TestCase):
    def test_style_switch_invalidates_prepared_tiles_and_rebuilds_with_new_style(self):
        lua, mod, cv = self.make()
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertTrue(set(mod.status().stream.ready.keys()))
        self.assertTrue(lua.globals().lastRealStyle)
        self.assertTrue(mod.setRealStyle(False))
        self.assertFalse(set(mod.status().stream.ready.keys()))
        self.assertFalse(mod.setRealStyle(False))
        for _ in range(200):
            mod.update(.016, 2)
        self.assertFalse(lua.globals().lastRealStyle)
        self.assertTrue(set(mod.status().stream.ready.keys()))
        self.assertTrue(mod.setRealStyle(True))
        for _ in range(200):
            mod.update(.016, 2)
        self.assertTrue(lua.globals().lastRealStyle)

    def test_the_place_description_is_on_unless_switched_off(self):
        # site.lua: options.site is nil (on) by default, false only from the switch (native.site,
        # E2R_SITE); an `and nil or false` once made it always false
        lua, mod, cv = self.make()
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertEqual(lua.globals().lastSite, 'nil')
        self.assertIsNone(mod.siteWanted())
        mod.site = False
        self.assertIs(mod.siteWanted(), False)
        mod.site = None
        lua.globals().E2R_SITE = False
        self.assertIs(mod.siteWanted(), False)
        lua.globals().E2R_SITE = None
        self.assertIsNone(mod.siteWanted())

    def test_the_cliffs_stone_is_off_unless_asked_for(self):
        # generator VEG.CLIFF: off by default since the game's frames of 16.12
        lua, mod, _ = self.make()
        self.assertIsNone(mod.cliffWanted())
        lua.globals().E2R_CLIFF = True
        self.assertIs(mod.cliffWanted(), True)
        lua.globals().E2R_CLIFF = None
        mod.cliff = True
        self.assertIs(mod.cliffWanted(), True)
        mod.cliff = False
        self.assertIsNone(mod.cliffWanted())
        # a mountain wood's glades as grass (generator VEG.GLADE): the same kind of switch
        self.assertIsNone(mod.gladeWanted())
        lua.globals().E2R_GLADE = True
        self.assertIs(mod.gladeWanted(), True)
        lua.globals().E2R_GLADE = None
        self.assertIsNone(mod.gladeWanted())
        # the shared decision of open ground (groundrule.lua): form and plants, each its own switch,
        # on by default (16.12); false or 0 in the console or the player's false turns it off
        for name, key, field in (('groundFormWanted', 'E2R_GROUND_FORM', 'groundForm'),
                                 ('groundPlantsWanted', 'E2R_GROUND_PLANTS', 'groundPlants')):
            self.assertIs(mod[name](), True)
            lua.globals()[key] = False
            self.assertIsNone(mod[name]())
            lua.globals()[key] = 0
            self.assertIsNone(mod[name]())
            lua.globals()[key] = None
            mod[field] = False
            self.assertIsNone(mod[name]())
            mod[field] = None
            self.assertIs(mod[name](), True)

    def test_quality_invalidates_prepared_density_but_distance_keeps_ready_tiles(self):
        _, mod, cv = self.make()
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        ready = set(mod.status().stream.ready.keys())
        self.assertTrue(ready)
        tune = dict(mod.setTune(cv({})))
        tune['grassM'] = 45
        tune['farM'] = 1800
        mod.setTune(cv(tune))
        self.assertEqual(set(mod.status().stream.ready.keys()), ready)
        tune['maxTrees'] = 700
        mod.setTune(cv(tune))
        self.assertFalse(set(mod.status().stream.ready.keys()))
        self.assertFalse(set(mod.status().stream.scenes.keys()))
        for _ in range(200):
            mod.update(.016, 2)
        self.assertTrue(set(mod.status().stream.ready.keys()))

    def make(self, files=None, real_generator=False, prelude=None):
        # prelude: Lua run just before native.lua loads (test_pool_schedule.py: a pool of workers)
        lua = LuaRuntime()

        def convert(value):
            if isinstance(value, dict):
                return lua.table_from({k: convert(v) for k, v in value.items()})
            if isinstance(value, (list, tuple)):
                return lua.table_from([convert(v) for v in value])
            return value

        files = deepcopy(files if files is not None else fixture())
        lua.globals().files = convert(files)
        lua.globals().manifestPaths = convert([p for p in files if p.endswith(('/manifest.json', '/section.json'))])
        lua.execute('''
          FS={fileExists=function(_,p) return files[p]~=nil end,
              findFiles=function(_, root, name)
                local found = {}
                if root:find('edits', 1, true) then
                  -- the player's edit layers (editstore.lua): any file under root with the name's end
                  local suffix = name:gsub('^%*', '')
                  for p in pairs(files) do
                    if p:sub(1, #root) == root and p:sub(-#suffix) == suffix then found[#found + 1] = p end
                  end
                  return found
                end
                for _, p in ipairs(manifestPaths) do
                  if p:sub(-#name - 1) == '/' .. name then found[#found + 1] = p end
                end
                return found
              end}
          jsonReadFile=function(p) return files[p] end
          io.open=function(p, mode)
            local data = files[p]
            if type(data) ~= 'string' then return nil end
            return {read=function() return data end, close=function() end}
          end
          jsonWriteFile=function() error('native provider must not write files') end
          logs={}; log=function(level, source, message) logs[#logs+1]={level, source, message} end
          -- every read moves the clock: the generator's pause reads it at every pause point
          hptimer=function() local elapsed=0; return {stop=function() elapsed=elapsed+0.2; return elapsed end} end
          buildCalls=0; fakeTriangles=0; fakeFarTriangles=0; fakeGrassChunks=false; seenManual={}; seenEditor={}; seenEdits={}
          stubGenerator={build=function(cells,i,j,options)
            buildCalls=buildCalls+1
            lastRealStyle=options.realStyle
            lastSite=options.site == nil and 'nil' or options.site
            if options.manualPlan then
              local t = options.tileSize
              local plan = options.manualPlan({i*t,j*t,(i+1)*t,(j+1)*t}, {}, {}, {items={}}, {})
              for _, p in ipairs(plan) do seenManual[#seenManual+1] = p end
            end
            -- the editor objects reach the tile as data (a worker gets them with its job)
            for _, p in ipairs(options.editorItems or {}) do seenEditor[#seenEditor+1] = p end
            if options.edits then seenEdits[#seenEdits+1] = {i=i, j=j, edits=options.edits} end
            for n=1,5 do options.pause() end
            local t=options.tileSize
            local road={items=fakeTriangles>0 and {{triangles=fakeTriangles,meshes={}}} or {},mats={'earthng_ground'},drivable=true,
              spawn={pos={(i+0.5)*t,(j+0.5)*t,5},dir={0,1,0}}}
            local nav={segments={{'segment'}}}
            -- the road goes out before the scene, as generator.lua does
            if options.roadReady then options.roadReady(road, nav) end
            -- and the land's grid right after it (nil without the engine's block)
            if options.roadReady and options.groundReady then
              options.groundReady(options.groundBlock and {n=251, key=i..'_'..j} or nil)
            end
            for n=1,5 do options.pause() end
            local far=options.far and {items=fakeFarTriangles>0 and {{triangles=fakeFarTriangles,meshes={}}} or {},mats={}} or nil
            -- and the scene before its grass
            if options.sceneReady then
              local scene={items={},mats={}}
              options.sceneReady(scene)
              if fakeGrassChunks and options.grassChunk then
                options.grassChunk({{name='early-lawn'}}, {'test.materials.json'})
              end
              for n=1,5 do options.pause() end
              return road,scene,far,nav,{items={},mats={}}
            end
            return road,{items={},mats={}},far,nav
          end}
        ''')
        if real_generator:
            lua.globals().stubGenerator = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        lua.globals().countries = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/countries.lua').read_text(encoding='utf8'))
        coordinate_path = ROOT / 'mod/lua/ge/extensions/e2r/coordinates.lua'
        lua.globals().coordinates = lua.execute(coordinate_path.read_text(encoding='utf8')) if coordinate_path.exists() else lua.table()
        lua.globals().cellformat = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/cellformat.lua').read_text(encoding='utf8'))
        lua.globals().manual = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/manual.lua').read_text(encoding='utf8'))
        lua.globals().manualEditor = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/manual_editor.lua').read_text(encoding='utf8'))
        lua.execute("require=function(name) if name=='ge/extensions/e2r/countries' then return countries elseif name=='ge/extensions/e2r/coordinates' then return coordinates elseif name=='ge/extensions/e2r/cellformat' then return cellformat elseif name=='ge/extensions/e2r/manual' then return manual elseif name=='ge/extensions/e2r/manual_editor' then return manualEditor else return stubGenerator end end")
        # the player's edits: the real modules (they require each other through this require)
        lua.execute("realModules = {}; local stubbed = require; require = function(n) if realModules[n] then return realModules[n] end return stubbed(n) end")
        for name in ('osmrules', 'edits', 'editstore'):
            lua.globals().realModules['ge/extensions/e2r/' + name] = lua.execute(
                (ROOT / f'mod/lua/ge/extensions/e2r/{name}.lua').read_text(encoding='utf8'))
        lua.globals().quality = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/quality.lua').read_text(encoding='utf8'))
        lua.execute("local old=require; require=function(n) if n=='ge/extensions/e2r/quality' then return quality else return old(n) end end")
        if prelude:
            lua.execute(prelude)
        mod = lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/native.lua').read_text(encoding='utf8'))
        return lua, mod, convert

    def pump(self, mod, count=400):
        for _ in range(count):
            mod.update(.016, 2)
            job = mod.status().job
            if job and job.state != 'working':
                return job
        self.fail('native landing did not finish')

    def test_manual_override_is_opt_in_and_uses_active_region_projection(self):
        lat, lon = geographic(1750, 1750)
        files = fixture()
        path = 'settings/earthng-overrides.json'
        bench = '/levels/east_coast_usa/art/shapes/clutter/clutter_city_bench_wood.dae'
        files[path] = {'schema': 'earthng-object-overrides-v1', 'objects': [
            {'id': 'a07fe504-2403-4129-81b7-53724bf21874', 'lat': lat, 'lon': lon, 'shape': bench,
             'altitude': {'mode': 'terrain', 'meters': .5}, 'yaw_degrees': 90, 'scale': 1}]}
        files[bench] = True
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertIsNone(mod.status().stream.manualError)
        self.assertGreater(len(lua.globals().seenManual), 0)
        p = lua.globals().seenManual[1]
        self.assertAlmostEqual(p.x, 1750, places=5)
        self.assertAlmostEqual(p.y, 1750, places=5)
        self.assertTrue(any('accepted a07fe504' in entry[3] for entry in lua.globals().logs.values()))

        files[path]['objects'][0]['scale'] = -1
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=2, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertIn('invalid object', mod.status().stream.manualError)
        self.assertEqual(len(lua.globals().seenManual), 0)
        self.assertTrue(any('Cannot load' in entry[3] for entry in lua.globals().logs.values()))

    def test_edits_load_at_landing_reach_their_tiles_and_a_change_names_the_tiles_to_build(self):
        lat, lon = geographic(1750, 1750)
        files = fixture()
        def doc(height):
            a, b = geographic(1700, 1700), geographic(1800, 1800)
            return {'schema': 'earthng-edits-v1', 'edits': [{
                'id': 'a07fe504-2403-4129-81b7-53724bf21874', 'op': 'tag', 'set': {'height': height},
                'target': {'kind': 'buildings', 'id': '1:0', 'at': [lat, lon], 'box': [a[0], a[1], b[0], b[1]]}}]}
        files['settings/earthng/edits/mine.json'] = doc('20')
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertEqual(mod.status().stream.edits, 1)
        seen = list(lua.globals().seenEdits.values())
        self.assertTrue(seen, 'a tile under the edit got it')
        self.assertTrue(all(abs(s.i * 500 + 250 - 1750) <= 500 and abs(s.j * 500 + 250 - 1750) <= 500 for s in seen))
        self.assertAlmostEqual(seen[0].edits[1].at[1], 1750, places=3)
        # the same file again: nothing to build; a changed edit: the built tiles under its box
        self.assertEqual(len(mod.reloadEdits()), 0)
        lua.globals().files['settings/earthng/edits/mine.json'] = cv(doc('30'))
        keys = list(mod.reloadEdits().values())
        self.assertIn('3_3', keys)
        self.assertNotIn('0_0', keys)
        # collected changes (the edit tool's hold): the game reads them at once, so what it picks and
        # the tiles built from now on have them, and the build that follows still names the tiles
        lua.globals().files['settings/earthng/edits/mine.json'] = cv(doc('40'))
        self.assertTrue(mod.stageEdits())
        self.assertEqual(mod.status().stream.edits, 1)
        two = doc('40')
        two['edits'].append(dict(two['edits'][0], id='b17fe504-2403-4129-81b7-53724bf21875',
                                 target=dict(two['edits'][0]['target'], id='2:0')))
        lua.globals().files['settings/earthng/edits/mine.json'] = cv(two)
        self.assertTrue(mod.stageEdits())
        self.assertEqual(mod.status().stream.edits, 2, 'read at once')
        lua.globals().files['settings/earthng/edits/mine.json'] = cv(doc('50'))
        self.assertTrue(mod.stageEdits())
        self.assertIn('3_3', list(mod.reloadEdits().values()))
        self.assertEqual(len(mod.reloadEdits()), 0, 'built: nothing left to build')
        # changes that undo each other before the build leave nothing to build
        lua.globals().files['settings/earthng/edits/mine.json'] = cv(doc('60'))
        mod.stageEdits()
        lua.globals().files['settings/earthng/edits/mine.json'] = cv(doc('50'))
        mod.stageEdits()
        self.assertEqual(len(mod.reloadEdits()), 0)

    def test_a_tile_built_with_a_collected_change_is_built_again_when_the_change_is_undone(self):
        lat, lon = geographic(1750, 1750)
        files = fixture()
        def doc(height):
            a, b = geographic(1700, 1700), geographic(1800, 1800)
            return {'schema': 'earthng-edits-v1', 'edits': [{
                'id': 'a07fe504-2403-4129-81b7-53724bf21874', 'op': 'tag', 'set': {'height': height},
                'target': {'kind': 'buildings', 'id': '1:0', 'at': [lat, lon], 'box': [a[0], a[1], b[0], b[1]]}}]}
        path = 'settings/earthng/edits/mine.json'
        files[path] = doc('20')
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertEqual(len(mod.reloadEdits()), 0)
        # a change is collected (not built), and tile 3_3 is built meanwhile for another reason:
        # it has the change
        lua.globals().files[path] = cv(doc('60'))
        self.assertTrue(mod.stageEdits())
        seen = len(lua.globals().seenEdits)
        self.assertEqual(mod.rebuild('3_3'), 1)
        for _ in range(400):
            mod.update(.016, 2)
        built = [s for s in list(lua.globals().seenEdits.values())[seen:] if (s.i, s.j) == (3, 3)]
        self.assertTrue(built and built[-1].edits[1].set.height == '60', 'tile 3_3 was built with the change')
        # the player undoes it before the build: the edits are those of before, and that tile alone
        # stands with other ones
        lua.globals().files[path] = cv(doc('20'))
        self.assertTrue(mod.stageEdits())
        self.assertEqual(list(mod.reloadEdits().values()), ['3_3'])
        self.assertEqual(len(mod.reloadEdits()), 0, 'named once: it is being built again')
        # pure: a tile whose stamp is that of the edits now is not named; a far tile by its own stamp
        stamps = cv({'3_3': 'x', '3_3|far': '', '2_2': ''})
        tiles = cv({'3_3': {'road': True, 'far': True}, '2_2': {'road': True}})
        keys = mod.staleKeys(cv([]), mod.edits(), stamps, tiles, cv({}), 500)
        self.assertEqual(list(keys.values()), ['3_3'])

    def test_a_layers_unreadable_edits_are_left_out_and_reported_at_the_landing(self):
        lat, lon = geographic(1750, 1750)
        a, b = geographic(1700, 1700), geographic(1800, 1800)
        good = {'id': 'a07fe504-2403-4129-81b7-53724bf21874', 'op': 'tag', 'set': {'height': '20'},
                'target': {'kind': 'buildings', 'id': '1:0', 'at': [lat, lon], 'box': [a[0], a[1], b[0], b[1]]}}
        files = fixture()
        files['settings/earthng/edits/mine.json'] = {'schema': 'earthng-edits-v1', 'edits': [
            good, {'id': 'b17fe504-2403-4129-81b7-53724bf21875', 'op': 'terraform'}]}
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        stream = mod.status().stream
        self.assertEqual(stream.edits, 1, 'the valid edit applies')
        self.assertEqual(list(stream.editErrors.values()),
                         ['settings/earthng/edits/mine.json: 1 edit left out (the first: unknown op at edit 2)'])

    def test_edit_keys_reach_horizon_and_vista_blocks_by_their_own_size(self):
        lua, mod, cv = self.make(fixture())
        boxes = cv([[1700, 1700, 1800, 1800]])
        tiles = cv({'3_3': True, '0_0': True})
        horizon = cv({'h1000:1_1': True, 'v500:3_3': True, 'v1000:5_5': True, 'h500:9_9': True})
        keys = list(mod.editKeys(boxes, tiles, horizon, 500, 40).values())
        self.assertEqual(keys, sorted(['3_3', 'h1000:1_1', 'v500:3_3']))

    def test_editor_objects_load_at_landing_in_active_region(self):
        lat, lon = geographic(1750, 1750)
        files = fixture()
        files['settings/earthng-editor-objects.json'] = {
            'schema': 'earthng-editor-objects-v1', 'objects': [{
                'id': 'a07fe504-2403-4129-81b7-53724bf21874', 'lat': lat, 'lon': lon,
                'z': 60, 'shape': '/some/model.dae', 'rotation': [0, 0, 0, 1],
                'scale': [1, 2, 1], 'radius': 3}]}
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        self.assertIsNone(mod.status().stream.editorObjectsError)
        self.assertGreater(len(lua.globals().seenEditor), 0)
        p = lua.globals().seenEditor[1]
        self.assertAlmostEqual(p.x, 1750, places=5)
        self.assertAlmostEqual(p.y, 1750, places=5)
        self.assertEqual(p.z, 60)

    def test_saved_editor_objects_reload_without_a_new_landing(self):
        lat, lon = geographic(1750, 1750)
        path = 'settings/earthng-editor-objects.json'
        def row(uid, z):
            return {'id': uid, 'lat': lat, 'lon': lon, 'z': z, 'shape': '/some/model.dae',
                    'rotation': [0, 0, 0, 1], 'scale': [1, 1, 1], 'radius': 3}
        a, b = 'a07fe504-2403-4129-81b7-53724bf21874', 'b07fe504-2403-4129-81b7-53724bf21874'
        files = fixture()
        files[path] = {'schema': 'earthng-editor-objects-v1', 'objects': [row(a, 60)]}
        lua, mod, cv = self.make(files)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        first = mod.editorObjects()[1]
        self.assertTrue(mod.editorObjectCurrent(a, first.rev))
        # the editor saves: a moved up, b added; the read stub serves the new file
        def lua_value(value):
            if isinstance(value, dict):
                return lua.table_from({k: lua_value(v) for k, v in value.items()})
            if isinstance(value, list):
                return lua.table_from([lua_value(v) for v in value])
            return value
        lua.globals().files[path] = lua_value({'schema': 'earthng-editor-objects-v1',
                                               'objects': [row(a, 61), row(b, 60)]})
        count, err = mod.reloadEditorObjects()
        self.assertEqual((count, err), (2, None))
        self.assertFalse(mod.editorObjectCurrent(a, first.rev), 'a scene built before the save must not spawn it')
        self.assertTrue(mod.editorObjectCurrent(a, mod.editorObjects()[1].rev))
        self.assertTrue(mod.editorObjectCurrent(b, mod.editorObjects()[2].rev))
        self.assertFalse(mod.editorObjectCurrent('c07fe504-2403-4129-81b7-53724bf21874', 1))

    def test_section_places_are_counties_not_grid_tiles(self):
        _, mod, cv = self.make()
        places = mod.sectionPlaces(cv([
            dict(id='e0300-n5040', country='ukraine', title='Україна', landing=dict(lat=50.4, lon=30.3)),
            dict(id='e0310-n5050', country='ukraine', title='Україна', landing=dict(lat=50.5, lon=30.5)),
            dict(id='lviv', country='ukraine', title='Львів', section=True, landing=dict(lat=49.84, lon=24.03)),
            dict(id='harju', country='estonia', title='Harju', section=True, landing=dict(lat=59.4, lon=24.7)),
            dict(id='noland', country='estonia', title='Saare', section=True),
        ]))
        got = [(places[i][1], places[i][2], places[i][3], places[i][4]) for i in range(1, len(places) + 1)]
        self.assertEqual(got, [('Львів', 49.84, 24.03, 'ukraine'), ('Harju', 59.4, 24.7, 'estonia')])
        self.assertEqual(len(mod.sectionPlaces(None)), 0)

    def test_the_tile_under_the_landing_is_offered_before_the_square_is_built(self):
        lua, mod, cv = self.make()
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=3, lat=lat, lon=lon)))
        early_at = None
        for step in range(400):
            mod.update(.016, 2)
            job = mod.status().job
            if job.early and early_at is None:
                early_at = (step, job.state, job.progress)
                self.assertEqual(list(job.early.tile.values())[:2], [3, 3])     # 1750 m / 500 m tiles
                self.assertEqual(len(job.early.spawn.pos), 3)
            if job.state != 'working':
                break
        self.assertEqual(job.state, 'ready')
        self.assertIsNotNone(early_at)
        self.assertEqual(early_at[1], 'working')
        self.assertLess(early_at[2], 1)        # offered while the square was still being built

    def test_landing_uses_budgeted_generation_and_direct_manifests(self):
        lua, mod, cv = self.make()
        self.assertEqual(mod.refresh().countryCount, 1)
        region = mod.status().regions[1]   # the map lists a country's regions at their landings
        self.assertEqual((region.landing.lat, region.landing.lon), (mod.status().countries[1].landing.lat,
                                                                    mod.status().countries[1].landing.lon))
        lat, lon = geographic(1750, 1750)
        job = mod.land(cv(dict(seq=7, lat=lat, lon=lon)))
        self.assertEqual(job.state, 'working')
        self.assertEqual(lua.globals().buildCalls, 0)
        mod.update(.016, .5)
        self.assertEqual(job.state, 'working')
        job = self.pump(mod)
        self.assertEqual(job.state, 'ready')
        self.assertEqual(job.seq, 7)
        self.assertEqual(job.country, 'demo')
        self.assertEqual(job.manifest.spawn.yaw, 0)
        self.assertIsNone(job.horizonZ)
        self.assertTrue(job.horizonDem)
        self.assertGreaterEqual(mod.status().stream.readyCount, 9)
        key = f'{job.tile[1]}_{job.tile[2]}'
        self.assertEqual(mod.manifest(key, 'road').materials, '/earthng/planet/materials.json')
        self.assertEqual(mod.manifest(key, 'road').navSegments[1][1], 'segment')
        self.assertIsNotNone(mod.manifest(key, 'scene'))
        self.assertIsNone(mod.manifest(key, 'far'))

    def test_affine_inverse_and_safe_source_coverage(self):
        _, mod, _ = self.make()
        mod.refresh()
        lat, lon = geographic(1250, 1750)
        country, region, x, y, _ = mod.at(lat, lon)
        self.assertEqual((country.id, region.id), ('demo', 'sample'))
        self.assertAlmostEqual(x, 1250, places=5)
        self.assertAlmostEqual(y, 1750, places=5)
        # Both points are inside the broad geographic box, but lack source cells
        # or the complete 1 km startup neighbourhood.
        self.assertIsNone(mod.at(*geographic(-100, 2000)))
        self.assertIsNone(mod.at(*geographic(250, 2000)))
        self.assertIsNone(mod.at(float('nan'), lon))

    def test_exact_projection_controls_selection_and_car_affine(self):
        files = fixture()
        files['/earthng/countries/demo/regions/sample.json']['frame'] = {'testProjection': True}
        lua, mod, cv = self.make(files)
        # Deliberately differ from fixture.geo: exact frame coordinates take
        # precedence, while legacy sources without frame retain affine support.
        lua.execute('''coordinates.frame=function(spec)
          if not spec or not spec.testProjection then return nil end
          return {
            localPoint=function(lat,lon) return (lon-20)*100000,(lat-40)*100000 end,
            geographic=function(x,y) return 20+x/100000,40+y/100000 end,
            affineAt=function(x,y) return {x,y,20+x/100000,40+y/100000,.00001,0,0,.00001} end}
        end''')
        mod.refresh()
        _, _, x, y, _ = mod.at(40.0175, 20.0175)
        self.assertAlmostEqual(x, 1750)
        self.assertAlmostEqual(y, 1750)
        mod.land(cv(dict(seq=1, lat=40.0175, lon=20.0175)))
        self.assertAlmostEqual(mod.status().stream.geo[1], 1750)
        self.assertAlmostEqual(mod.status().stream.geo[2], 1750)
        mod.pose(cv(dict(x=2200, y=2100, vx=0, vy=0)))
        geo = mod.status().stream.geo
        self.assertEqual((geo[1], geo[2]), (2200, 2100))
        self.assertAlmostEqual(geo[3], 20.022)
        self.assertAlmostEqual(geo[4], 40.021)

    def test_missing_or_escaping_cell_disables_country(self):
        for invalid in ('missing', 'traversal'):
            files = fixture()
            path = files['/earthng/countries/demo/regions/sample.json']['cells']['1_1']['path']
            if invalid == 'missing':
                del files[path]
            else:
                files['/earthng/countries/demo/regions/sample.json']['cells']['1_1']['path'] = '/earthng/countries/demo/../other.json'
            with self.subTest(invalid=invalid):
                _, mod, _ = self.make(files)
                st = mod.refresh()
                self.assertEqual(st.countryCount, 0)
                self.assertFalse(st.countries[1].available)
                self.assertGreater(len(st.errors), 0)
                self.assertIsNone(mod.at(*geographic(1750, 1750)))

    def test_invalid_elevation_becomes_visible_job_error(self):
        files = fixture()
        for path, value in files.items():
            if '/cells/' in path:
                value['terrain']['heights'] = [0]
        _, mod, cv = self.make(files)
        mod.land(cv(dict(seq=2, lat=geographic(1750, 1750)[0], lon=geographic(1750, 1750)[1])))
        job = self.pump(mod)
        self.assertEqual(job.state, 'error')
        self.assertIn('elevation', job.message)

    def test_pose_preserves_geo_and_refresh_discards_old_generation(self):
        _, mod, cv = self.make()
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.pump(mod)
        mod.pose(cv(dict(x=2300, y=2100, vx=25, vy=0, region='sample')))
        st = mod.status()
        want_lat, want_lon = geographic(2300, 2100)
        self.assertAlmostEqual(st.stream.car[1], want_lon)
        self.assertAlmostEqual(st.stream.car[2], want_lat)
        self.assertGreater(st.heartbeat, 0)
        mod.refresh()
        self.assertIsNone(mod.status().stream)
        self.assertIsNone(mod.status().job)
        self.assertIsNone(mod.manifest('3_3', 'road'))

    def test_no_coverage_cannot_start_generator(self):
        lua, mod, cv = self.make()
        job = mod.land(cv(dict(seq=1, lat=0, lon=0)))
        self.assertEqual(job.state, 'error')
        mod.update(.016, 2)
        self.assertEqual(lua.globals().buildCalls, 0)

    def test_source_cells_generate_playable_meshes_without_companion(self):
        files = fixture()
        for path, cell in files.items():
            if '/cells/' in path:
                cell['roads'] = [dict(id='main', nodes=[1, 2], width=8,
                                      points=[[0, 1750, 0], [4000, 1750, 20]],
                                      tags={'highway': 'residential', 'sidewalk': 'no'})]
        _, mod, cv = self.make(files, real_generator=True)
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=3, lat=lat, lon=lon)))
        job = self.pump(mod, count=8000)
        self.assertEqual(job.state, 'ready')
        self.assertGreater(job.manifest.triangles, 0)
        self.assertIsNotNone(job.manifest['items'][1].meshes)
        self.assertGreater(len(job.manifest.navSegments), 0)
        self.assertAlmostEqual(job.manifest.spawn.pos[3], 8.85)

    def test_no_road_within_reach_lands_on_the_ground_at_the_point(self):
        # a summit or a desert: no road in the landing square, the car stands on the DEM there
        _, mod, cv = self.make(real_generator=True)
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=4, lat=lat, lon=lon)))
        job = self.pump(mod, count=8000)
        self.assertEqual(job.state, 'ready')
        self.assertTrue(job.manifest.offRoad)
        self.assertFalse(job.manifest.drivable)
        self.assertAlmostEqual(job.manifest.spawn.pos[1], 1750, delta=1)
        self.assertAlmostEqual(job.manifest.spawn.pos[2], 1750, delta=1)

    def test_invalid_geometry_is_a_visible_job_error(self):
        files = fixture()
        for path, cell in files.items():
            if '/cells/' in path:
                cell['roads'] = [dict(id='bad', points=[[float('inf'), 1750, 0], [2000, 1750, 0]])]
        _, mod, cv = self.make(files, real_generator=True)
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=4, lat=lat, lon=lon)))
        job = self.pump(mod)
        self.assertEqual(job.state, 'error')
        self.assertIn('source geometry', job.message)

    def test_geometry_cache_is_bounded_and_does_not_rebuild_evicted_tiles(self):
        lua, mod, cv = self.make(fixture(6))
        lua.globals().fakeTriangles = 20000
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=4, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        # The renderer still needs all startup tiles during warm-up/descent.
        # Its first driving pose is the explicit release of that working set.
        self.assertGreaterEqual(mod.status().stream.readyCount, 9)
        # (nine near tiles of 20 000 triangles wait for the renderer: more than the budget, and
        # not over it, as what is wanted near is held whatever it weighs)
        self.assertGreater(mod.status().stream.cachedTriangles, 80000)
        self.assertFalse(mod.status().stream.cacheOverBudget)
        for _ in range(30):
            mod.update(.016, 2)
        self.assertGreaterEqual(mod.status().stream.readyCount, 9)
        mod.pose(cv(dict(x=1750, y=1750, vx=0, vy=0, state='driving')))
        for _ in range(1000):
            mod.update(.016, 2)
            stream = mod.status().stream
            for key in list(stream.ready.keys()):
                mod.manifest(key, 'road')
                mod.release(key, 'road')
            for key in list(stream.scenes.keys()):
                mod.manifest(key, 'scene')
                mod.release(key, 'scene')
        stream = mod.status().stream
        self.assertLessEqual(stream.cachedTiles, stream.cacheLimits.tiles)
        self.assertLessEqual(stream.cachedCells, stream.cacheLimits.cells)
        self.assertLessEqual(stream.cachedTriangles, 80000)
        self.assertFalse(stream.cacheOverBudget)
        self.assertGreater(len(list(stream.far.keys())), 0)
        built = stream.built
        for _ in range(100):
            mod.update(.016, 2)
        self.assertEqual(stream.built, built)
        self.assertLess(built, 150)

    def test_tile_cache_holds_the_whole_oasis_ring(self):
        # 1.4 km near and 4 km far want ~230 tiles: over the old fixed 160 the far ring evicted
        # itself, and a parked camera kept the holes (a ridge floating over Innsbruck)
        lua, mod, cv = self.make(fixture(20))
        lua.globals().fakeTriangles = 10
        tune = dict(mod.setTune(cv({})))
        tune.update(nearM=1400, farM=4000)
        mod.setTune(cv(tune))
        lat, lon = geographic(10000, 10000)
        mod.land(cv(dict(seq=7, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=10000, y=10000, vx=0, vy=0, state='driving')))
        for _ in range(4000):
            mod.update(.016, 8)
        stream = mod.status().stream
        tiles = [k for k in stream.wanted.keys() if not str(k).startswith('h')]
        self.assertGreater(len(tiles), 160)
        self.assertGreaterEqual(stream.cacheLimits.tiles, len(tiles))
        self.assertEqual(stream.queued, 0)

    def test_far_layers_left_behind_do_not_hold_the_new_ring(self):
        # far builds wait while far geometry the renderer has not taken fills half the budget;
        # layers a camera jump left behind are never taken and must not count (Bergisel view)
        lua, mod, cv = self.make(fixture(24))
        lua.globals().fakeFarTriangles = 15000
        lat, lon = geographic(5000, 5000)
        mod.land(cv(dict(seq=8, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=5000, y=5000, vx=0, vy=0, state='driving')))
        for _ in range(500):
            mod.update(.016, 8)          # nobody takes these far layers
        self.assertGreater(len(list(mod.status().stream.far.keys())), 0)
        mod.pose(cv(dict(x=17000, y=17000, vx=0, vy=0, state='driving')))
        for _ in range(3000):
            mod.update(.016, 8)
            for key in list(mod.status().stream.far.keys()):
                i, j = (int(v) for v in str(key).split('_'))
                # the renderer takes the far layers of its ring (world.lua farLoadR), not those behind
                if ((i + .5) * 500 - 17000) ** 2 + ((j + .5) * 500 - 17000) ** 2 <= 4500 ** 2:
                    mod.manifest(key, 'far')
        self.assertEqual(mod.status().stream.queued, 0)

    def test_full_far_geometry_does_not_block_separate_horizon_cache(self):
        lua, mod, cv = self.make(fixture(24))
        lua.globals().fakeFarTriangles = 15000
        lat, lon = geographic(5000, 5000)
        mod.land(cv(dict(seq=81, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=5000, y=5000, vx=0, vy=0, state='driving')))
        for _ in range(2500):
            mod.update(.016, 8)
            stream = mod.status().stream
            for layer, keys in (('road', stream.ready), ('scene', stream.scenes)):
                for key in list(keys.keys()):
                    if mod.manifest(key, layer) is not None:
                        mod.release(key, layer)
        stream = mod.status().stream
        self.assertGreaterEqual(stream.cachedTriangles, 40000, 'untaken far geometry fills its buffer')
        self.assertGreater(len(list(stream.horizon.keys())), 0, 'the separate horizon cache still makes progress')
        far_keys = list(stream.far.keys())
        self.assertTrue(far_keys)
        mod.manifest(far_keys[0], 'far')
        mod.release(far_keys[0], 'far')
        for _ in range(500):
            mod.update(.016, 8)
        self.assertGreater(len(list(mod.status().stream.far.keys())), len(far_keys),
                           'normal far tiles resume when their buffer has room')

    def test_geometry_budget_keeps_delivered_far_layers(self):
        # the far ring is built, taken and released; then near tiles are rebuilt with geometry
        # nobody takes yet, over the budget. Evicting the delivered far layers freed nothing and
        # dropped the ring's bookkeeping (rebuilt at the next epoch while still on screen).
        lua, mod, cv = self.make(fixture(20))
        lat, lon = geographic(10000, 10000)
        mod.land(cv(dict(seq=9, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=10000, y=10000, vx=0, vy=0, state='driving')))

        def run(frames):
            for _ in range(frames):
                mod.update(.016, 8)
                stream = mod.status().stream
                for layer, keys in (('far', stream.far), ('road', stream.ready), ('scene', stream.scenes)):
                    for key in list(keys.keys()):
                        if mod.manifest(key, layer) is not None:
                            mod.release(key, layer)
        run(1500)
        stream = mod.status().stream
        far_wanted = [k for k, p in stream.wanted.items() if not str(k).startswith('h') and p >= 1e6]
        self.assertGreater(len(far_wanted), 40)
        self.assertGreaterEqual(len(list(stream.far.keys())), len(far_wanted))
        lua.globals().fakeTriangles = 30000
        for key in [k for k, p in stream.wanted.items() if not str(k).startswith('h') and p < 1e6]:
            mod.unload(key)
        run(1500)
        stream = mod.status().stream
        self.assertLessEqual(stream.cachedTriangles, 80000)
        self.assertGreaterEqual(len(list(stream.far.keys())), len(far_wanted))

    def test_far_tiles_are_not_evicted_by_a_near_refill(self):
        # After a fast drive the car stops and the near disk is built again: its geometry, not yet
        # taken, kept the cache over budget, and each far tile built then was evicted at once. An
        # evicted tile waited for the next epoch (250 m of travel), so a parked car kept the holes
        # for good (out/all-10: ~20 of ~160 far tiles); then it was built again once it fitted,
        # which in a town it never did for long (23.11, a still: 361 far layers built for nothing
        # in 200 s). What is wanted near no longer counts against the far tiles' budget.
        lua, mod, cv = self.make(fixture(20))
        lat, lon = geographic(10000, 10000)
        mod.land(cv(dict(seq=9, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=10000, y=10000, vx=0, vy=0, state='driving')))

        def run(frames, near):
            for _ in range(frames):
                mod.update(.016, 8)
                stream = mod.status().stream
                layers = [('far', stream.far)] + ([('road', stream.ready), ('scene', stream.scenes)] if near else [])
                for layer, keys in layers:
                    for key in list(keys.keys()):
                        if mod.manifest(key, layer) is not None:
                            mod.release(key, layer)
        run(1500, True)
        stream = mod.status().stream
        far_wanted = [k for k, p in stream.wanted.items() if not str(k).startswith('h') and p >= 1e6]
        near_wanted = [k for k, p in stream.wanted.items() if not str(k).startswith('h') and p < 1e6]
        lua.globals().fakeTriangles, lua.globals().fakeFarTriangles = 30000, 4000
        for key in near_wanted:
            mod.unload(key)
        for key in far_wanted:
            mod.unload(key, 'far')
        run(1500, False)     # the renderer is busy with the far ring: the near layers wait
        stream = mod.status().stream
        self.assertGreater(stream.cachedTriangles, 80000)
        self.assertGreaterEqual(len(list(stream.far.keys())), len(far_wanted))
        self.assertFalse(stream.farEvicted)
        self.assertEqual(stream.rebuilds, len(far_wanted) + len(near_wanted))   # once each after the unload
        run(3000, True)      # it catches up; the car has not moved
        stream = mod.status().stream
        self.assertGreaterEqual(len(list(stream.far.keys())), len(far_wanted))
        self.assertLessEqual(stream.cachedTriangles, 80000)

    def test_gpu_release_drops_arrays_and_unload_regenerates(self):
        lua, mod, cv = self.make()
        lua.globals().fakeTriangles = 1000
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=5, lat=lat, lon=lon)))
        job = self.pump(mod)
        key = f'{job.tile[1]}_{job.tile[2]}'
        road = mod.manifest(key, 'road')
        before = mod.status().stream.cachedTriangles
        self.assertTrue(mod.release(key, 'road'))
        # delivered: the item tables go, the count stays (the renderer's collision check)
        self.assertIsNone(road['items'][1])
        self.assertGreaterEqual(road.itemCount, 1)
        self.assertIsNotNone(road.spawn)
        self.assertEqual(road.navSegments[1][1], 'segment')
        self.assertTrue(mod.status().stream.ready[key])
        self.assertEqual(mod.status().stream.cachedTriangles, before - 1000)
        scene = mod.manifest(key, 'scene')
        scene['items'][1] = cv(dict(kind='proc', decor=True, meshes=[dict(verts=[])], triangles=1))
        self.assertTrue(mod.release(key, 'scene'))
        self.assertIsNone(scene['items'][1])
        self.assertGreaterEqual(scene.itemCount, 1)
        self.assertTrue(mod.unload(key))
        self.assertIsNone(mod.status().stream.ready[key])
        self.assertIsNone(mod.status().stream.scenes[key])
        self.assertIsNone(mod.manifest(key, 'road'))
        for _ in range(100):
            mod.update(.016, 2)
            if mod.manifest(key, 'road') is not None:
                break
        self.assertIsNotNone(mod.manifest(key, 'road')['items'][1].meshes)

    def test_release_while_real_generator_is_suspended_keeps_scene_and_grass(self):
        lua, mod, cv = self.make(real_generator=True)
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=6, lat=lat, lon=lon)))
        lua.globals().native = mod
        run = lua.eval('''function(cells, release)
          local function upvalue(f, key)
            for i = 1, 200 do
              local name, value = debug.getupvalue(f, i)
              if not name then break end
              if name == key then return value end
            end
          end
          local function copy(value)
            if type(value) ~= 'table' then return value end
            local out = {}
            for k, v in pairs(value) do out[k] = copy(v) end
            return out
          end
          local active = upvalue(native.update, 'active')
          local sceneCopy, roadCopy
          local co = coroutine.create(function()
            return stubGenerator.build(cells, 0, 0, {
              tileSize=100, terrainStep=25, maxTrees=15, maxGrass=30, maxRocks=4,
              propSpacing=0, experimentalDetail=true,
              roadReady=function(road) coroutine.yield('road', road) end,
              sceneReady=function(scene) coroutine.yield('scene', scene) end,
            })
          end)
          local ok, phase, road = coroutine.resume(co)
          assert(ok and phase == 'road', tostring(phase))
          roadCopy = copy(road)
          assert(#road.items > 0)
          local weak = setmetatable({}, {__mode='v'})
          for _, item in ipairs(road.items) do
            if item.kind == 'proc' and not item.decor then weak[1] = item; break end
          end
          for _, item in ipairs(road.items) do
            if item.kind == 'proc' and item.decor then weak[2] = item; break end
          end
          assert(weak[1] and weak[2], 'fixture needs road and decorative road meshes')
          active.tiles['test'] = {road=road}
          if release then
            local oldItems = road.items
            assert(native.release('test', 'road'))
            assert(#oldItems == 0 and #road.items == 0)
            collectgarbage('collect')
            assert(weak[1] == nil, 'delivered road mesh remains held by a collector')
            assert(weak[2] == nil, 'delivered road decor remains held by its collector')
          end
          local ok2, nextPhase, scene = coroutine.resume(co)
          assert(ok2 and nextPhase == 'scene', tostring(nextPhase))
          sceneCopy = copy(scene)
          -- The lens collectors are emitted with pairs(), whose iteration order need not
          -- match between runs. Delivery order does not affect the generated scene.
          table.sort(sceneCopy.items, function(a, b) return a.name < b.name end)
          active.tiles['test'].scene = scene
          for _, item in ipairs(scene.items) do
            if item.kind == 'proc' and item.decor then
              if item.lens ~= nil then weak[4] = item else weak[3] = item end
            end
          end
          assert(weak[3] and weak[4], 'fixture needs scene decor and a traffic-light lens')
          if release then
            assert(native.release('test', 'scene'))
            collectgarbage('collect')
            assert(weak[3] == nil, 'delivered scene decor remains held by its collector')
            assert(weak[4] == nil, 'delivered lens remains held by its collector')
          end
          local ok3, finalRoad, finalScene, far, nav, grass = coroutine.resume(co)
          assert(ok3, tostring(finalRoad))
          assert(coroutine.status(co) == 'dead' and grass)
          return roadCopy, sceneCopy, copy(grass)
        end''')
        cell = dict(roads=[dict(id='r', nodes=['a', 'b'], width=8,
                                points=[[0, 50, 0], [50, 50, 0], [100, 50, 0]],
                                tags={'highway': 'residential', 'lanes': '2', 'lane_markings': 'yes', 'sidewalk': 'no'})],
                    buildings=[dict(id='b', height=9, kind='building', tags={'building': 'yes'},
                                    rings=[[[20, 20, 0], [40, 20, 0], [40, 40, 0], [20, 40, 0]]])],
                    junctions=[], areas=[], lines=[],
                    points=[dict(id='signal', kind='signal', pos=[50, 50, 0], tags={})],
                    terrain=dict(rect=[0, 0, 100, 100], nx=2, ny=2, heights=[0] * 4))

        def plain(value):
            if hasattr(value, 'items'):
                entries = dict(value.items())
                return {key: plain(item) for key, item in entries.items()}
            return value

        before = run(cv([cell]), False)
        after = run(cv([cell]), True)
        self.assertEqual([plain(value) for value in before], [plain(value) for value in after])

    def test_a_near_tile_over_the_geometry_budget_waits_for_the_renderer(self):
        # A tile of central Kyiv alone is over the budget: evicted before the renderer took it, it
        # was built again at the next epoch and the city along the road never came up.
        lua, mod, cv = self.make(fixture(6))
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=7, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        lua.globals().fakeTriangles = 130000
        # (two tiles on: the bubble round a standing car needs six tiles the landing did not build)
        mod.pose(cv(dict(x=2750, y=1750, vx=0, vy=0, state='driving')))
        for _ in range(2000):
            mod.update(.016, 2)
        stream = mod.status().stream
        self.assertGreater(stream.cachedTriangles, 80000)
        self.assertFalse(stream.cacheOverBudget)    # held: it is wanted near
        self.assertEqual(stream.rebuilds, 0)
        self.assertGreater(len(list(stream.ready.keys())), 9)

    def test_taken_manifests_are_neither_evicted_nor_rebuilt_until_released(self):
        # A layer the renderer has taken is queued for spawning there. Evicting it freed nothing
        # and the tile was built again (92 rebuilds in a 10 km replay, native-replay-03).
        lua, mod, cv = self.make()
        lua.globals().fakeTriangles = 20000
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=6, lat=lat, lon=lon)))
        self.pump(mod)
        held = {key: mod.manifest(key, 'road') for key in mod.status().stream.ready.keys()}
        mod.pose(cv(dict(x=1750, y=1750, state='driving')))
        for _ in range(200):
            mod.update(.016, 2)
        stream = mod.status().stream
        self.assertEqual(stream.rebuilds, 0)
        same = lua.eval('rawequal')
        for key, manifest in held.items():
            self.assertTrue(same(mod.manifest(key, 'road'), manifest))
        key = next(iter(held))
        self.assertIsNotNone(held[key]['items'][1].meshes)
        self.assertTrue(mod.release(key, 'road'))
        self.assertIsNone(held[key]['items'][1])



def fixture_v2(size=4, roads=False, landing=(1750, 1750), fixed=False):
    """The same demo region in earthng-features-v2: binary 8 x 8 cell blocks."""
    base = '/earthng/countries/demo/'
    region_path = base + 'regions/sample.json'
    files = fixture(1)
    country = files[base + 'manifest.json']
    country['sourceFormat'] = 'earthng-features-v2'
    blocks, payloads = {}, {}
    for i in range(size):
        for j in range(size):
            bounds = [i * 1000, j * 1000, (i + 1) * 1000, (j + 1) * 1000]
            cell = dict(roads=[], junctions=[], buildings=[], areas=[], lines=[], points=[],
                        terrain=dict(rect=bounds, nx=2, ny=2, heights=[0, 1.5, -2.25, 3]))
            if roads:
                cell['roads'] = [dict(id='main', nodes=['1', '2'], width=8,
                                      points=[[0, 1750, 0], [4000, 1750, 20]],
                                      tags={'highway': 'residential', 'sidewalk': 'no'})]
            payloads.setdefault((i // 8, j // 8), {})[binary.slot(i, j)] = binary.encode_cell(cell, bounds[:2])
    for (bi, bj), cells in payloads.items():
        data, mask = binary.encode_block(cells, fixed)
        path = base + f'regions/sample/blocks/{bi}_{bj}.bin'
        files[path] = data
        blocks[f'{bi}_{bj}'] = dict(path=path, mask=mask)
    files[region_path] = dict(schemaVersion=2, id='sample', runtime='lua', sourceFormat='earthng-features-v2',
                              tileSize=500, cellSize=1000, blockCells=8, geo=files[region_path]['geo'],
                              bounds=[19, 39, 21, 41], coverage=[[19, 39, 21, 41]], landing=list(landing),
                              blocks=blocks)
    for path in [p for p in files if '/cells/' in p]:
        del files[path]
    return files


class NativeV2Tests(NativeTests.__base__):
    def test_slow_resume_keeps_old_fields_and_attributes_io(self):
        for world_time in (123.5, None):
            with self.subTest(world_time=world_time):
                lua, mod, cv = self.make(fixture_v2())
                # Every timer reports 31 ms, forcing a slow resume without a real delay.
                lua.execute('''
                  hptimer=function() return {stop=function() return 31 end} end
                  local old = stubGenerator.build
                  stubGenerator.build=function(cells, i, j, options)
                    options.mark('test-stage')
                    return old(cells, i, j, options)
                  end
                ''')
                lat, lon = geographic(1750, 1750)
                mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
                for _ in range(40):
                    mod.update(.1, 2, None, world_time)
                stream = mod.status().stream
                events = list(stream.slowResumes.values())
                self.assertTrue(events)
                event = next(e for e in events if e[8] > 0 and e[9] > 0)
                self.assertIsInstance(event[1], str)  # tile key
                self.assertEqual(event[2], 'near')    # old layer classification
                self.assertEqual(event[3], 31)        # old duration in ms
                self.assertEqual(event[4], 'road')    # detailed kind
                self.assertEqual(event[5], 'start')
                self.assertEqual(event[6], 'start')
                self.assertEqual(event[8], 31)        # read time inside this resume
                self.assertEqual(event[9], 31)        # concat time inside this resume
                if world_time is None:
                    self.assertGreater(event[7], 0)
                    self.assertEqual(event[10], 'land-update')
                else:
                    self.assertEqual(event[7], world_time)
                    self.assertEqual(event[10], 'world')
                self.assertGreaterEqual(stream.ioStats.readCount, 1)
                self.assertEqual(stream.ioStats.readMs, stream.ioStats.readCount * 31)
                self.assertEqual(stream.ioStats.readMaxMs, 31)
                self.assertGreaterEqual(stream.ioStats.concatCount, 1)
                self.assertEqual(stream.ioStats.concatMs, stream.ioStats.concatCount * 31)
                self.assertEqual(stream.ioStats.concatMaxMs, 31)
                self.assertTrue(any(e[6] == 'test-stage' for e in events))

    make = NativeTests.make
    pump = NativeTests.pump

    def test_lua_decoder_matches_reference_decoder(self):
        for fixed in (False, True):
            with self.subTest(fixed=fixed):
                self.check_lua_decoder(fixed)

    @staticmethod
    def plain(value):
        if hasattr(value, 'items') and not isinstance(value, dict):
            items = dict(value.items())
            if items and all(isinstance(k, int) for k in items):
                return [NativeV2Tests.plain(items[k]) for k in sorted(items)]
            return {k: NativeV2Tests.plain(v) for k, v in items.items()}
        if isinstance(value, bytes):
            return value.decode('utf8')
        return value

    def check_lua_decoder(self, fixed):
        lua, _, _ = self.make()
        cell = dict(roads=[dict(id='w1', nodes=['9007199254740993', 'b'], width=7.25, tags={'highway': 'primary', 'name': 'Вулиця'},
                                points=[[1000.004, 2000.5, 151.237], [1999.99, -3.5, -12.01]])],
                    junctions=[dict(id='j:0', height=50.5, rings=[[[1, 2, 3], [4, 5, 6], [7, 8, 9]]])],
                    buildings=[dict(id='b:0', kind='building', height=12, minHeight=3, tags={'building': 'yes'},
                                    rings=[[[0, 0, 1], [10, 0, 1], [10, 10, 1]], [[2, 2, 1], [3, 2, 1], [3, 3, 1]]])],
                    areas=[dict(id='a:0', kind='water', tags={}, rings=[[[0, 0, 0], [5, 0, 0], [5, 5, 0]]])],
                    lines=[dict(id='l:0', kind='fence', tags={'barrier': 'fence'}, points=[[1, 1, 1], [2, 2, 2]])],
                    points=[dict(id='p:0', kind='stop', tags={'highway': 'bus_stop'}, pos=[1000, 20, 50.4])],
                    terrain=dict(rect=[1000, 0, 2000, 1000], nx=2, ny=3, heights=[1, 2.04, 3, -4, 5, 6.66]))
        data, _ = binary.encode_block({binary.slot(1, 0): binary.encode_cell(cell, (1000, 0))}, fixed)
        self.assertEqual(data[:4], b'EGB3' if fixed else b'EGB2')
        expected = binary.decode_cell(data, (1000, 0), [1000, 0, 2000, 1000], *binary.decode_block(data)[1])
        lua.globals().blockData = data
        got = lua.execute('''local slots = cellformat.block(blockData)
          local r = slots[1]
          return cellformat.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000})''')
        got = self.plain(got)
        for kind in binary.KINDS:
            for feature in got[kind]:
                feature.setdefault('tags', {}) if kind != 'junctions' else None
        self.assertEqual(got, expected)
        lua.globals().blockData = data[:-1]
        with self.assertRaises(Exception):
            lua.execute('cellformat.block(blockData)')

    def test_a_cells_feature_index_reads_only_what_a_tiles_keep_reaches(self):
        # (3.12) four tiles and their pads read a 1 km cell: the first read records where each
        # feature starts and its bounds, the later ones read only what keep reaches; the same tables
        def road(i, x0, y0, x1, y1):
            return dict(id=f'r{i}', nodes=[f'{i}a', f'{i}b'], width=6, tags={'highway': 'residential'},
                        points=[[x0, y0, 100], [x1, y1, 101]])
        def house(i, x, y):
            return dict(id=f'b{i}', kind='building', height=9, minHeight=0, tags={'building': 'house'},
                        rings=[[[x, y, 100], [x + 12, y, 100], [x + 12, y + 9, 100]]])
        cell = dict(roads=[road(k, 1000 + 90 * k, 40 + 70 * k, 1100 + 90 * k, 60 + 70 * k) for k in range(10)],
                    junctions=[dict(id='j', height=100, rings=[[[1490, 490, 1], [1510, 490, 1], [1500, 510, 1]]])],
                    buildings=[house(k, 1020 + 97 * k, 30 + 95 * k) for k in range(10)],
                    areas=[dict(id='a', kind='grass', tags={'landuse': 'grass'}, rings=[[[1700, 700, 0], [1900, 700, 0], [1900, 900, 0]]])],
                    lines=[dict(id='l', kind='fence', tags={'barrier': 'fence'}, points=[[1300, 300, 1], [1320, 320, 1]])],
                    points=[dict(id='p', kind='crossing', tags={'highway': 'crossing'}, pos=[1520, 250, 100]),
                            dict(id='q', kind='bench', tags={'amenity': 'bench'}, pos=[1510, 260, 100])],
                    terrain=dict(rect=[1000, 0, 2000, 1000], nx=2, ny=2, heights=[100, 101, 102, 103]))
        data, _ = binary.encode_block({binary.slot(1, 0): binary.encode_cell(cell, (1000, 0))}, False)
        lua, _, _ = self.make()
        lua.globals().blockData = data
        run = lua.eval('''function(keeps)
          local r = cellformat.block(blockData)[1]
          local grid, out = {}, {}
          for k, keep in ipairs(keeps) do
            local plain = cellformat.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000}, nil, keep)
            local shared = cellformat.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000}, nil, keep, grid)
            local ids = {}
            for _, set in ipairs({plain, shared}) do
              local list = {}
              for _, kind in ipairs(cellformat.KINDS) do
                for _, f in ipairs(set[kind]) do list[#list + 1] = kind .. ':' .. f.id end
              end
              ids[#ids + 1] = table.concat(list, ' ')
            end
            out[k] = {ids[1], ids[2], grid.index and grid.index.ready or false}
          end
          return out
        end''')
        keeps = [[1000, 0, 1500, 500], [1500, 0, 2000, 500], [1000, 500, 1500, 1000], [1500, 500, 2000, 1000],
                 [500, 0, 1000, 500], [1530, 230, 1560, 240], [3000, 3000, 3500, 3500]]
        out = self.plain(run(lua.table_from([lua.table_from(k) for k in keeps])))
        for plain, shared, ready in out:
            self.assertEqual(shared, plain)
            self.assertTrue(ready)
        # the first quarter's roads and houses, the crossing 10 m past a keep's edge (a detail: 30 m)
        self.assertIn('roads:r0', out[0][0])
        self.assertIn('points:p', out[5][0])
        self.assertNotIn('points:q', out[5][0])
        self.assertEqual(out[6][0], '')

    def test_a_track_is_kept_as_far_out_of_a_tile_as_a_road(self):
        # (14.12) the generator makes a road of a 'path' line with highway=track, and a deck is raised over
        # a track under it. Kept 5 m out like the other lines, a track 60 m past a tile's edge raised the S52
        # viaduct at Piaski (50.1004, 19.8304) in the next tile alone: 1.26 m across both carriageways at the seam.
        def path(name, x, **tags):
            return dict(id=name, kind='path', tags=tags, points=[[x, 200, 100], [x, 300, 100]])
        cell = dict(roads=[dict(id='r', nodes=['a', 'b'], width=6, tags={'highway': 'residential'},
                               points=[[1610, 200, 100], [1610, 300, 100]])],
                    junctions=[], buildings=[], areas=[], points=[],
                    lines=[path('near', 1560, highway='track'), path('walk', 1562, highway='footway'),
                           path('far', 1630, highway='track', tracktype='grade3'), path('in', 1400, highway='footway'),
                           dict(id='fence', kind='fence', tags={'highway': 'track'}, points=[[1561, 200, 100], [1561, 300, 100]])],
                    terrain=dict(rect=[1000, 0, 2000, 1000], nx=2, ny=2, heights=[100, 101, 102, 103]))
        for fixed in (False, True):
            data, _ = binary.encode_block({binary.slot(1, 0): binary.encode_cell(cell, (1000, 0))}, fixed)
            lua, _, _ = self.make()
            lua.globals().blockData = data
            run = lua.eval('''function(keep)
              local r = cellformat.block(blockData)[1]
              local grid, out = {}, {}
              -- twice with the shared grid: the second read goes by the first one's feature index
              for k = 1, 3 do
                local cell = cellformat.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000}, nil, keep, k > 1 and grid or nil)
                local ids = {}
                for _, kind in ipairs({'roads', 'lines'}) do
                  for _, f in ipairs(cell[kind]) do ids[#ids + 1] = f.id end
                end
                out[k] = table.concat(ids, ' ')
              end
              return out
            end''')
            for keep, expected in (([1000, 0, 1500, 500], 'r near in'),        # 60 m out: the track; 130 m: not
                                   ([1500, 0, 2000, 500], 'r near walk far fence'),
                                   ([1000, 500, 1500, 1000], '')):
                self.assertEqual(self.plain(run(lua.table_from(keep))), [expected] * 3, (fixed, keep))

    def egb3_cell(self):
        """A cell whose numbers need the escape: a road reaching 60 km out, 4.4 km mountains."""
        return dict(roads=[dict(id='far', nodes=['1', '2'], width=12.5, tags={'highway': 'motorway'},
                                points=[[1000, 0, 4400], [61000.37, -29000.5, 4381.2], [1500, 500, 4390]])],
                    junctions=[dict(id='j', height=-12.5, rings=[[[1000, 0, 1], [1700, 0, 1], [1000, 900, 1]]])],
                    buildings=[], areas=[], points=[],
                    lines=[dict(id='l', kind='fence', tags={}, points=[[999, 999, 4400], [1001, 1, 4401]])],
                    terrain=dict(rect=[1000, 0, 2000, 1000], nx=3, ny=2,
                                 heights=[4400, 4410.3, 4398.7, 4402, 4407.7, 4396.1]))

    def test_egb3_words_escape_large_values_and_high_ground(self):
        cell = self.egb3_cell()
        payload = binary.encode_cell(cell, (1000, 0))
        v3 = binary.transcode_cell(payload)
        self.assertEqual(binary.cell_to_v2(v3), payload)
        data, _ = binary.encode_block({binary.slot(1, 0): payload}, True)
        first, last = binary.decode_block(data)[binary.slot(1, 0)]
        expected = binary.decode_cell(data, (1000, 0), [1000, 0, 2000, 1000], first, last)
        self.assertEqual(expected, binary.decode_cell(payload, (1000, 0), [1000, 0, 2000, 1000]))
        lua, _, _ = self.make()
        lua.globals().blockData = data
        got = self.plain(lua.execute('''local r = cellformat.block(blockData)[1]
          return cellformat.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000})'''))
        for kind in binary.KINDS:
            got[kind] = got[kind] or []     # an empty Lua table reads back as {}
        self.assertEqual(got, expected)
        terrain = lua.globals().cellformat.terrain(data, first + 1, last, lua.table_from([1000, 0, 2000, 1000]))
        self.assertEqual(list(terrain.terrain.heights.values()), expected['terrain']['heights'])
        self.assertEqual(terrain.low, 4396.1)
        roads = self.plain(lua.globals().cellformat.roads(data, first + 1, last, 1000, 0))
        self.assertEqual(roads, [{'id': 'far', 'highway': 'motorway',
                                  'xy': [p for q in expected['roads'][0]['points'] for p in q[:2]]}])
        with self.assertRaises(Exception):
            lua.globals().cellformat.cell(data[:-1], first + 1, last - 1, 1000, 0, lua.table_from([1000, 0, 2000, 1000]))

    def test_egb3_reads_the_same_without_ffi_and_with_a_shared_grid(self):
        data, _ = binary.encode_block({binary.slot(1, 0): binary.encode_cell(self.egb3_cell(), (1000, 0))}, True)
        source = (ROOT / 'mod/lua/ge/extensions/e2r/cellformat.lua').read_text(encoding='utf8')
        results = []
        for blocked in (False, True):
            lua = LuaRuntime()
            if blocked:
                lua.execute("local r = require; require = function(n) if n == 'ffi' then error('no ffi') end return r(n) end")
            cf = lua.execute(source)
            self.assertEqual(cf.ffi, not blocked)
            lua.globals().cf, lua.globals().blockData = cf, data
            results.append(self.plain(lua.execute('''local r = cf.block(blockData)[1]
              local grid = {}
              local a = cf.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000}, nil, nil, grid)
              local b = cf.cell(blockData, r[1], r[2], 1000, 0, {1000, 0, 2000, 1000}, nil, {1000, 0, 1500, 500}, grid)
              assert(a.terrain.heights == b.terrain.heights, 'the grid is shared')
              return {a, b}''')))
        self.assertEqual(results[0], results[1])

    def test_v2_region_lands_without_enumerating_cells(self):
        for fixed in (False, True):
            with self.subTest(fixed=fixed):
                self.check_region_lands(fixed)

    def check_region_lands(self, fixed):
        lua, mod, cv = self.make(fixture_v2(fixed=fixed))
        st = mod.refresh()
        self.assertEqual(st.countryCount, 1)
        lat, lon = geographic(1750, 1750)
        self.assertAlmostEqual(st.countries[1].landing.lat, lat)
        self.assertAlmostEqual(st.countries[1].landing.lon, lon)
        self.assertIsNotNone(mod.at(lat, lon))
        self.assertIsNone(mod.at(*geographic(250, 2000)))  # the startup square leaves the cells
        lua.execute('''local build = stubGenerator.build
          stubGenerator.build = function(cells, ...) lastCells = cells; return build(cells, ...) end''')
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        job = self.pump(mod)
        self.assertEqual(job.state, 'ready')
        terrain = lua.globals().lastCells[1].terrain
        self.assertEqual((terrain.nx, terrain.ny, terrain.heights[3]), (2, 2, -2.2))  # decimetres

    def test_drive_goes_on_into_a_neighbour_region(self):
        """Past the landing region's east edge the cells come from the region beside it, whose
        grid is 3700 x 250 m off: moved into this frame, the copy of a road this region has dropped."""
        files = fixture_v2(roads=True)
        base = '/earthng/countries/demo/'
        country = files[base + 'manifest.json']
        lon0, lat0 = 20 + 3700e-5 + 250 * 4e-6, 40 - 3700 * 3e-6 + 250e-5     # geographic(3700, 250)
        payloads = {}
        for i in range(4):
            for j in range(4):
                bounds = [i * 1000, j * 1000, (i + 1) * 1000, (j + 1) * 1000]
                cell = dict(roads=[dict(id='b1', nodes=['1', '2'], width=8, points=[[-3700, 1500, 0], [300, 1500, 20]],
                                        tags={'highway': 'residential'}),
                                   dict(id='b2', nodes=['2', '3'], width=8, points=[[300, 1500, 20], [4000, 1500, 20]],
                                        tags={'highway': 'residential'})],
                            junctions=[], buildings=[], areas=[], lines=[], points=[],
                            terrain=dict(rect=bounds, nx=2, ny=2, heights=[7, 7, 7, 7]))
                payloads[binary.slot(i, j)] = binary.encode_cell(cell, bounds[:2])
        data, mask = binary.encode_block(payloads)
        files[base + 'regions/east/blocks/0_0.bin'] = data
        files[base + 'regions/east.json'] = dict(
            schemaVersion=2, id='east', runtime='lua', sourceFormat='earthng-features-v2', tileSize=500, cellSize=1000,
            blockCells=8, geo=[0, 0, lon0, lat0, .00001, .000004, -.000003, .00001], bounds=[20.03, 39.95, 20.09, 40.05],
            coverage=[[20.03, 39.95, 20.09, 40.05]], landing=[1750, 1750],
            blocks={'0_0': dict(path=base + 'regions/east/blocks/0_0.bin', mask=mask)})
        country['regions'].append(dict(id='east', manifest=base + 'regions/east.json', coverage=[[20.03, 39.95, 20.09, 40.05]]))
        lua, mod, cv = self.make(files)
        lua.execute('''local build = stubGenerator.build
          tileCells = {}
          stubGenerator.build = function(cells, i, j, ...) tileCells[i .. '_' .. j] = cells; return build(cells, i, j, ...) end''')
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=1, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=3800, y=1750, vx=0, vy=0, state='driving')))
        for _ in range(600):
            mod.update(.016, 2)
        stream = mod.status().stream
        self.assertIn('8_3', dict(stream.ready.items()))         # 4000-4500 m: the neighbour's land
        self.assertNotIn('8_1', dict(stream.wanted.items()))     # the neighbour lacks a cell under it
        cells = lua.globals().tileCells['8_3']
        cells = [cells[k] for k in range(1, len(cells) + 1)]
        foreign = [c for c in cells if c.foreign == 'east']
        own = [c for c in cells if not c.foreign]
        self.assertTrue(foreign and own)                         # the seam: x 3960 is this region's
        cell = foreign[0]
        self.assertEqual([cell.terrain.rect[k] for k in range(1, 5)], [4000, 1000, 5000, 2000])
        self.assertTrue(all(cell.terrain.heights[k] == 7 for k in range(1, 5)))
        roads = {cell.roads[k].id: cell.roads[k] for k in range(1, len(cell.roads) + 1)}
        self.assertEqual(set(roads), {'feast:b2'})                # b1 is this region's 'main' again
        start = roads['feast:b2'].points[1]
        self.assertAlmostEqual(start[1], 4000, places=3)
        self.assertAlmostEqual(start[2], 1750, places=3)
        self.assertEqual(stream.edgeKm, 99)        # the fixture's own bounds (19..21 E) reach far round it

    def test_v2_cells_generate_meshes_with_the_real_generator(self):
        _, mod, cv = self.make(fixture_v2(roads=True), real_generator=True)
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=3, lat=lat, lon=lon)))
        job = self.pump(mod, count=8000)
        self.assertEqual(job.state, 'ready')
        self.assertGreater(job.manifest.triangles, 0)
        self.assertGreater(len(job.manifest.navSegments), 0)
        self.assertAlmostEqual(job.manifest.spawn.pos[3], 8.85)

    def test_map_streets_come_from_blocks_before_landing(self):
        _, mod, cv = self.make(fixture_v2(roads=True))
        mod.refresh()
        s, w = geographic(0, 0)
        n, e = geographic(4000, 4000)
        view = dict(w=min(w, e) - .01, s=min(s, n) - .01, e=max(w, e) + .01, n=max(s, n) + .01)
        lines = []
        for _ in range(50):
            got = mod.mapRoads(cv(view), 50)
            lines = [line for block in got.values() for line in block.values()]
            if lines:
                break
        self.assertEqual(len(lines), 1)  # one road, though all 16 cells hold it
        self.assertEqual(lines[0].rank, 2)
        geo = list(lines[0].geo.values())
        self.assertAlmostEqual(geo[0], geographic(0, 1750)[0], places=6)
        self.assertAlmostEqual(geo[1], geographic(0, 1750)[1], places=6)
        self.assertAlmostEqual(geo[-2], geographic(4000, 1750)[0], places=6)
        far = dict(w=view['w'] - 40, s=view['s'] - 20, e=view['e'] + 40, n=view['n'] + 20)
        self.assertEqual(len(mod.mapRoads(cv(far), 50)), 0)  # zoomed far out: no streets, no loading

    def test_v2_bad_landing_or_block_paths_disable_region(self):
        for name, change in (('landing outside', lambda f: f['/earthng/countries/demo/regions/sample.json'].update(landing=[250, 2000])),
                             ('escaping block', lambda f: next(iter(f['/earthng/countries/demo/regions/sample.json']['blocks'].values())).update(path='/earthng/countries/demo/../x.bin')),
                             ('bad mask', lambda f: next(iter(f['/earthng/countries/demo/regions/sample.json']['blocks'].values())).update(mask='zz')),
                             ('missing block', lambda f: f.pop('/earthng/countries/demo/regions/sample/blocks/0_0.bin'))):
            files = fixture_v2()
            change(files)
            with self.subTest(name):
                _, mod, _ = self.make(files)
                st = mod.refresh()
                self.assertEqual(st.countryCount, 0)
                self.assertGreater(len(st.errors), 0)

    def test_v2_corrupt_block_is_a_visible_job_error(self):
        files = fixture_v2()
        path = '/earthng/countries/demo/regions/sample/blocks/0_0.bin'
        files[path] = files[path][:-5]
        _, mod, cv = self.make(files)
        lat, lon = geographic(1750, 1750)
        mod.land(cv(dict(seq=2, lat=lat, lon=lon)))
        job = self.pump(mod)
        self.assertEqual(job.state, 'error')
        self.assertIn('source block', job.message)

    def test_author_landing_is_used_only_when_landable(self):
        for point, expected in (((1250, 2250), (1250, 2250)), ((100, 100), (1750, 1750))):
            files = fixture_v2()
            lat, lon = geographic(*point)
            files['/earthng/countries/demo/manifest.json']['landing'] = dict(lat=lat, lon=lon)
            with self.subTest(point=point):
                _, mod, _ = self.make(files)
                landing = mod.refresh().countries[1].landing
                want = geographic(*expected)
                self.assertAlmostEqual(landing.lat, want[0])
                self.assertAlmostEqual(landing.lon, want[1])

    def test_fast_driving_still_wants_far_ground_and_the_horizon(self):
        _, mod, cv = self.make(fixture(8))
        lat, lon = geographic(3500, 3500)
        mod.land(cv(dict(seq=11, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        # 40 m/s is past the 90 km/h decor gate. Far ground and the horizon stay wanted.
        mod.pose(cv(dict(x=3500, y=3500, vx=40, vy=0, state='driving')))
        mod.update(.016, 2)
        far = horizon = 0
        wanted = mod.status().stream.wanted
        for key in wanted.keys():
            priority = wanted[key]
            if str(key).startswith('h'):
                horizon += 1
                self.assertGreaterEqual(priority, 2_000_000)
            elif priority >= 1_000_000:
                far += 1
        self.assertGreater(far, 0)
        self.assertGreater(horizon, 0)

    def test_the_predicted_path_is_a_corridor_and_its_side_tiles_are_not_urgent(self):
        # 1.12: the tiles within PATH.side m of the path are near too (the block beside the street),
        # PATH.sideCost m of road later than the path's own, and none of them makes a road urgent
        _, mod, cv = self.make(fixture(12))
        lat, lon = geographic(2750, 5250)
        mod.land(cv(dict(seq=12, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        # 30 m/s east along y = 5400: 100 m under row 11, 400 m over row 9
        path = []
        for k in range(0, 31):
            path += [2750 + 50 * k, 5400, 50 * k]
        mod.pose(cv(dict(x=2750, y=5400, vx=30, vy=0, state='driving', path=path)))
        mod.update(.016, 2)
        wanted = mod.status().stream.wanted
        # (the corridor reaches ahead as it does aside: 7_10 is within 230 m of the point 550 m on)
        self.assertAlmostEqual(wanted['7_10'], (550 + 120) / 30)
        self.assertAlmostEqual(wanted['7_11'], (550 + 120) / 30)     # the tile beside it, the same
        self.assertGreaterEqual(wanted['7_9'], 1_000_000)            # 400 m to the other side: far ground
        self.assertAlmostEqual(wanted['6_11'], (50 + 120) / 30)
        # 6_11 is due within the urgent 6 s... were it the path's own: beside the way it hurries nobody
        # (1: near tiles are waiting; 3 would be a road due within the urgent seconds)
        self.assertEqual(mod.poolNeed(), 1)
        # and the same tile missing on the path itself is urgent (a pose 100 m short of an unbuilt tile)
        mod.pose(cv(dict(x=3400, y=5250, vx=30, vy=0, state='driving',
                         path=[3400, 5250, 0, 3600, 5250, 200, 4100, 5250, 700])))
        mod.update(.016, 2)
        self.assertLess(mod.status().stream.wanted['7_10'], 6)
        self.assertEqual(mod.poolNeed(), 3)

    def test_at_speed_the_road_ahead_comes_before_the_tiles_beside(self):
        _, mod, cv = self.make(fixture(12))
        lat, lon = geographic(2750, 5250)
        mod.land(cv(dict(seq=12, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=2750, y=5250, vx=100, vy=0, state='driving')))
        mod.update(.016, 2)
        wanted = mod.status().stream.wanted
        # at speed the near set is the path ahead (here the heading's own line) and a small bubble,
        # and the far ground a sleeve along it: 750 m ahead is near, 500 m beside is far ground,
        # 1000 m beside is not wanted at all
        self.assertAlmostEqual(wanted['7_10'], 7.5)
        self.assertGreaterEqual(wanted['7_11'], 1_000_000)
        self.assertGreaterEqual(wanted['7_9'], 1_000_000)
        self.assertIsNone(wanted['7_12'])
        self.assertIsNone(wanted['7_8'])
        # (the tiles beside the car itself were built whole by the landing, and a whole tile stays
        # near in the bubble of a slow car: test_modes)
        self.assertLess(wanted['5_11'], 1_000_000)
        # the path is read 24 s ahead (2400 m at 100 m/s); past its end is not near
        self.assertAlmostEqual(wanted['8_10'], 12.5)
        self.assertAlmostEqual(wanted['9_10'], 17.5)
        near = {k for k, p in wanted.items() if p is not None and p < 1_000_000}
        self.assertIn('10_10', near)
        self.assertNotIn('11_10', near)
        # a car further on, where no tile beside it stands yet: 7_11's edge is 250 m to its side,
        # inside a fast car's bubble (PATH.bubbleFast, 260 m since 1.12: the tile beside the street
        # is what the driver looks at; it was far ground, asked for as near at 100 m)
        mod.pose(cv(dict(x=3600, y=5250, vx=100, vy=0, state='driving')))
        mod.update(.016, 2)
        wanted = mod.status().stream.wanted
        self.assertAlmostEqual(wanted['7_11'], 2.5)
        self.assertGreaterEqual(wanted['8_11'], 1_000_000)
        # standing still it is the distance again, the same all round
        mod.pose(cv(dict(x=2750, y=5250, vx=0, vy=0, state='driving')))
        mod.update(.016, 2)
        wanted = mod.status().stream.wanted
        self.assertAlmostEqual(wanted['7_10'], wanted['5_12'])
        self.assertGreaterEqual(wanted['8_10'], 1_000_000)

    def test_tiles_behind_at_speed_are_not_wanted_even_as_far(self):
        # unload used to fight the planner: a dropped behind tile stayed in wanted as far ground
        # and was rebuilt every time the car moved (200 km/h city drive)
        _, mod, cv = self.make(fixture(12))
        lat, lon = geographic(2750, 5250)
        mod.land(cv(dict(seq=14, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=2750, y=5250, vx=55, vy=0, state='driving')))
        mod.update(.016, 2)
        wanted = dict(mod.status().stream.wanted.items())
        # 1000 m behind the car (tile 3_10) is past keepBack (~200 + 55*3.5) and must stay out
        self.assertNotIn('3_10', wanted)
        # ahead stays near; a side tile inside the far ring may be far, but not behind
        self.assertLess(wanted['7_10'], 1_000_000)
        behind = [k for k, prio in wanted.items()
                  if not str(k).startswith(('h', 'v')) and '_' in str(k)]
        for key in behind:
            i, j = (int(v) for v in str(key).split('_'))
            cx, cy = (i + .5) * 500, (j + .5) * 500
            along = cx - 2750
            dist = ((cx - 2750) ** 2 + (cy - 5250) ** 2) ** .5
            if along < 0 and dist > 200 + 55 * 3.5 + 250:
                self.fail(f'behind tile {key} still wanted at priority {wanted[key]}')

    def test_a_tile_left_behind_at_speed_stays_unwanted_when_the_car_slows(self):
        # a town drive crossing 15 m/s: the tiles left behind going up were asked for again going down
        # (out/perf p43: 75 of 139 near tiles built twice); now they wait until the car comes back
        lat, lon = geographic(2750, 5250)

        def drive(steps, seq):
            _, mod, cv = self.make(fixture(12))
            mod.land(cv(dict(seq=seq, lat=lat, lon=lon)))
            self.assertEqual(self.pump(mod).state, 'ready')
            out = []
            for x, vx in steps:
                # (the plan is made again every 100 m: native.lua pose)
                mod.pose(cv(dict(x=x, y=5250, vx=vx, vy=0, state='driving')))
                mod.update(.016, 2)
                out.append(dict(mod.status().stream.wanted.items()))
            return out
        # west at 20 m/s: 6_10 (its centre 500 m behind) is past keepBack; slowing down 110 m on, the
        # slow bubble would take it again, and it stays out; turned round, it lies ahead and comes
        fast, slow, back = drive(((2750, -20), (2640, -8), (2540, 8)), 16)
        self.assertNotIn('6_10', fast)
        self.assertNotIn('6_10', slow)
        self.assertIn('6_10', back)
        # (a car that never went fast there wants it)
        self.assertIn('6_10', drive(((2640, -8),), 17)[0])

    def test_tile_under_the_car_stays_near_after_its_centre_is_behind(self):
        # past mid-tile the centre is rearward; dropping that tile unloaded the road under the car
        _, mod, cv = self.make(fixture(12))
        lat, lon = geographic(2900, 5250)
        mod.land(cv(dict(seq=15, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=2900, y=5250, vx=55, vy=0, state='driving')))
        mod.update(.016, 2)
        wanted = mod.status().stream.wanted
        # tile 5_10 centre is 150 m behind the car; it must stay near, not vanish from wanted
        self.assertLess(wanted['5_10'], 1_000_000)
        self.assertNotIn('3_10', dict(wanted.items()))

    def test_arrival_time_is_refreshed_within_the_same_tile_at_high_speed(self):
        _, mod, cv = self.make(fixture(12))
        lat, lon = geographic(2700, 5250)
        mod.land(cv(dict(seq=13, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        mod.pose(cv(dict(x=2700, y=5250, vx=60, vy=0, state='driving')))
        mod.update(.016, 2)
        before = mod.status().stream.wanted['7_10']
        # Position, look-ahead point and corridor end all remain in the same 500 m
        # tiles. The road becomes closer and must not retain the old ETA.
        mod.pose(cv(dict(x=2810, y=5250, vx=60, vy=0, state='driving')))
        mod.update(.016, 2)
        after = mod.status().stream.wanted['7_10']
        self.assertAlmostEqual(before - after, 110 / 60)

    def test_while_driving_a_road_goes_out_before_its_scene(self):
        lua, mod, cv = self.make(fixture(10))
        lat, lon = geographic(1250, 4750)
        mod.land(cv(dict(seq=13, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        x, early, parked = 1250.0, set(), 0
        for frame in range(1500):
            x += 60 / 60
            mod.pose(cv(dict(x=x, y=4750, vx=60, vy=0, state='driving')))
            mod.update(.016, 4)
            stream = mod.status().stream
            for key in stream.ready.keys():
                if stream.scenes[key] is None:
                    early.add(key)
            parked = max(parked, stream.parked or 0)
        self.assertTrue(early)
        self.assertLessEqual(parked, 3)
        self.assertLess(mod.status().stream.budgetMs, 6)
        # the car where no road is built yet: a road due within 6 s raises the budget to 6 ms
        mod.pose(cv(dict(x=7250, y=4750, vx=60, vy=0, state='driving')))
        mod.update(.016, 4)
        self.assertEqual(mod.status().stream.budgetMs, 6)
        # stopped, every near tile gets its scene; none is built twice for it
        built = mod.status().stream.built
        for _ in range(3000):
            mod.update(.016, 4)
        stream = mod.status().stream
        for key in stream.ready.keys():
            self.assertTrue(stream.scenes[key], key)
        self.assertEqual(stream.parked, 0)
        self.assertEqual(len(list(stream.failed.keys())), 0)
        self.assertGreater(stream.built, built)

    def test_while_driving_the_grass_goes_out_after_its_scene(self):
        _, mod, cv = self.make(fixture(10))
        lat, lon = geographic(1250, 4750)
        mod.land(cv(dict(seq=14, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        x, waiting, parked, lost = 1250.0, set(), 0, 0
        for frame in range(1500):
            x += 60 / 60
            mod.pose(cv(dict(x=x, y=4750, vx=60, vy=0, state='driving')))
            mod.update(.016, 4)
            stream = mod.status().stream
            for key in stream.scenes.keys():
                if stream.grass[key] is None:
                    waiting.add(key)
            parked = max(parked, stream.parkedGrass or 0)
            lost = max(lost, stream.grassLost or 0)
        # The scene goes out first; keep a bounded set of suspended grass builds.
        self.assertTrue(waiting)
        self.assertLessEqual(parked, 4)
        got = {key for key in mod.status().stream.grass.keys()}
        self.assertTrue(got)
        # stopped, a near tile that lost its grass is built again for it (its road and scene stay)
        mod.pose(cv(dict(x=x, y=4750, vx=0, vy=0, state='driving')))
        for _ in range(4000):
            mod.update(.016, 4)
        stream = mod.status().stream
        self.assertEqual(stream.grassLost, 0)
        self.assertEqual(stream.parkedGrass, 0)
        self.assertEqual(len(list(stream.failed.keys())), 0)
        for key, due in stream.wanted.items():
            if due < 1e6 and stream.grass[key] is not None:
                self.assertTrue(stream.scenes[key], key)

    def test_grass_chunks_are_available_before_the_full_layer_even_when_slow(self):
        lua, mod, cv = self.make(fixture(10))
        lat, lon = geographic(1250, 4750)
        mod.land(cv(dict(seq=14, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')
        lua.globals().fakeGrassChunks = True
        mod.pose(cv(dict(x=2500, y=4750, vx=1, vy=0, state='driving')))
        for _ in range(2000):
            mod.update(.016, 1)
            stream = mod.status().stream
            for key in stream.scenes.keys():
                version, pending = mod.grassChunkState(key)
                if pending:
                    self.assertGreater(version, 0)
                    self.assertIsNone(stream.grass[key], 'the full grass layer is not ready yet')
                    chunk = mod.takeGrassChunk(key)
                    self.assertEqual(chunk['items'][1].name, 'early-lawn')
                    self.assertFalse(mod.grassChunkState(key)[1])
                    mod.unload(key)
                    self.assertEqual(mod.grassChunkState(key), (None, False))
                    return
        self.fail('no early grass chunk delivered')

    def test_terrain_only_decoder_reads_the_grid_of_a_full_cell(self):
        lua, _, _ = self.make()
        cell = dict(roads=[dict(id='w1', nodes=['a', 'b'], width=7, tags={'highway': 'primary'},
                                points=[[1000, 0, 5], [1500, 10, 6]])],
                    junctions=[], buildings=[], areas=[], lines=[], points=[],
                    terrain=dict(rect=[1000, 0, 2000, 1000], nx=2, ny=3, heights=[1, 2.04, 3, -4, 5, 6.66]))
        for fixed in (False, True):
            data, _ = binary.encode_block({binary.slot(1, 0): binary.encode_cell(cell, (1000, 0))}, fixed)
            first, last = binary.decode_block(data)[binary.slot(1, 0)]
            got = lua.globals().cellformat.terrain(data, first + 1, last, lua.table_from([1000, 0, 2000, 1000]))
            self.assertEqual(list(got.terrain.heights.values()), [1, 2.0, 3, -4, 5, 6.7])
            self.assertEqual(got.low, -4)
            self.assertEqual(len(got.roads), 0)

    def test_terrain_only_decoder_yields_and_preserves_large_grid(self):
        lua, _, _ = self.make()
        heights = [((i * 17) % 101 - 50) / 10 for i in range(257 * 257)]
        cell = dict(roads=[], junctions=[], buildings=[], areas=[], lines=[], points=[],
                    terrain=dict(rect=[0, 0, 1000, 1000], nx=257, ny=257, heights=heights))
        data, _ = binary.encode_block({0: binary.encode_cell(cell, (0, 0))})
        first, last = binary.decode_block(data)[0]
        check = lua.eval('''function(data, first, last)
          local rect = {0, 0, 1000, 1000}
          local expected = cellformat.terrain(data, first, last, rect)
          local co = coroutine.create(function()
            return cellformat.terrain(data, first, last, rect, function() coroutine.yield() end)
          end)
          local yields, got = 0, nil
          repeat
            local ok, result = coroutine.resume(co)
            assert(ok, result)
            if coroutine.status(co) == 'dead' then got = result else yields = yields + 1 end
          until got
          assert(got.low == expected.low)
          assert(got.terrain.nx == 257 and got.terrain.ny == 257)
          assert(#got.terrain.heights == #expected.terrain.heights)
          for i = 1, #expected.terrain.heights do
            assert(got.terrain.heights[i] == expected.terrain.heights[i])
          end
          return yields
        end''')
        self.assertEqual(check(data, first + 1, last), (257 * 257) // 8192)

    def test_vista_runs_on_from_a_summit_but_not_while_driving_or_on_the_plain(self):
        _, mod, cv = self.make(fixture(40))
        lat, lon = geographic(20000, 20000)
        mod.land(cv(dict(seq=12, lat=lat, lon=lon)))
        self.assertEqual(self.pump(mod).state, 'ready')

        def vista(**pose):
            mod.pose(cv(dict(x=20000, y=20000, state='driving', **pose)))
            mod.update(.016, 2)
            wanted = mod.status().stream.wanted
            return [k for k in wanted.keys() if str(k).startswith('v4000')], mod.status().stream

        # 400 m over the lowest ground round the camera, standing: 4 km blocks out to 24 km
        keys, st = vista(z=400, vx=0, vy=0)
        self.assertGreater(len(keys), 20)
        # past 5 km nothing decodes whole cells: the full horizon tiles are those of the 5 km ring
        full = sum(1 for k in st.wanted.keys() if str(k).startswith('h'))
        light = sum(1 for k in st.wanted.keys() if str(k).startswith('v'))
        self.assertLess(light, 260)
        self.assertEqual(st.vista, 24000)
        wanted = st.wanted
        self.assertTrue(all(wanted[k] >= 3_000_000 for k in keys))
        # the blocks and the 1 km horizon cover each 500 m quadrant once
        quads = {}
        for key in wanted.keys():
            key = str(key)
            kind, _, ij = key.partition(':')
            if kind not in ('v4000', 'v1000', 'v500', 'h1000', 'h500'):
                continue
            i, j = map(int, ij.split('_'))
            n = {'v4000': 8, 'v1000': 2, 'v500': 1, 'h1000': 2, 'h500': 1}[kind]
            for a in range(n):
                for b in range(n):
                    q = (i * n + a, j * n + b)
                    self.assertNotIn(q, quads, key)
                    quads[q] = key
        # driving at 20 m/s or standing on the plain: the 5 km horizon alone
        keys, st = vista(z=400, vx=20, vy=0)
        self.assertEqual(keys, [])
        self.assertEqual(full, sum(1 for k in st.wanted.keys() if str(k).startswith('h')))
        self.assertEqual(vista(z=100, vx=0, vy=0)[0], [])
        self.assertIsNone(mod.status().stream.vista)

    def test_coarse_horizon_stays_until_its_children_are_ready(self):
        _, mod, cv = self.make()

        def rect(x, y, size):
            return [x, y, x + size, y + size]

        parent = dict(key='parent', rank=1, rect=rect(0, 0, 1000))
        children = [dict(key=f'c{n}', rank=0, rect=rect(x, y, 500))
                    for n, (x, y) in enumerate(((0, 0), (500, 0), (0, 500), (500, 500)))]

        def show(ready_keys):
            ready = {key: True for key in ready_keys}
            table = mod.horizonShow(cv([parent, *children]), cv(ready))
            return {table[i] for i in range(1, len(table) + 1)}

        self.assertEqual(show(['parent', 'c0', 'c1', 'c2']), {'parent'})
        self.assertEqual(show(['parent', 'c0', 'c1', 'c2', 'c3']), {'c0', 'c1', 'c2', 'c3'})
        # A shared edge is not an overlap, so this neighbour is not one of the parent's children.
        neighbour = dict(key='edge', rank=0, rect=rect(1000, 0, 500))
        table = mod.horizonShow(cv([parent, neighbour]), cv(dict(parent=True, edge=True)))
        self.assertEqual({table[i] for i in range(1, len(table) + 1)}, {'parent', 'edge'})
        alone = mod.horizonShow(cv([dict(key='solo', rank=0, rect=rect(2000, 0, 500))]), cv(dict(solo=True)))
        self.assertEqual([alone[i] for i in range(1, len(alone) + 1)], ['solo'])


if __name__ == '__main__':
    unittest.main()
