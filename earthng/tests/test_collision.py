"""The static collision policy (collision.lua) under LuaJIT, with fake scene objects."""
from pathlib import Path
import sys
import unittest

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r'


class CollisionTests(unittest.TestCase):
    def make(self):
        lua = LuaRuntime()
        lua.globals().collision = lua.execute((ROOT / 'collision.lua').read_text())
        lua.execute('''
          objects, serial = {}, 0
          function make(owner, quiet)
            serial = serial + 1
            objects[serial] = {id = serial, hidden = false,
              isHidden = function(self) return self.hidden end,
              setHidden = function(self, h) self.hidden = h end}
            coll:track(owner, serial, quiet)
            return serial
          end
          function find(id) return objects[id] end
          seen = {}
          function reload()
            seen = {}
            for id, o in pairs(objects) do seen[id] = o.hidden end
          end
          function shown() for _, o in pairs(objects) do if o.hidden then return false end end return true end
          coll = collision.new()
          function mesh(...) local out = {} for k, m in ipairs({...}) do out[k] = {material = 'e2rf_' .. m} end return out end
        ''')
        return lua

    def test_quiet_materials_depend_on_layer(self):
        lua = self.make()
        lua.execute('''
          local q = collision.quiet
          assert(q(mesh('mark'), 'road') and q(mesh('mark_yellow'), 'scene'))
          -- the detailed ground is drawn and left out of the rebuild; the coarse proxy collides
          assert(q(mesh('park'), 'road') and q(mesh('ground'), 'road') and q(mesh('cut_grass0'), 'road'))
          assert(not q(mesh('road'), 'road') and not q(mesh('col_ground'), 'road'))
          assert(q(mesh('park'), 'scene') and q(mesh('footway', 'paved'), 'scene'))
          -- a facade wall is drawn; the shell (col_bldg) and a fence the car can hit stay solid
          assert(q(mesh('wall_brk_red'), 'scene') and not q(mesh('roof', 'wall_brk_red'), 'scene'))
          for _, roof in ipairs({'roof', 'roof_tile', 'roof_metal', 'roof_sheet', 'roof_mtile_red', 'roof_mtile_brown', 'roof_mtile_green'}) do
            assert(not q(mesh(roof), 'scene'), roof)
          end
          assert(not q(mesh('col_bldg'), 'scene') and not q(mesh('car'), 'scene'))
          assert(not q(mesh('fence_wall'), 'scene') and not q(mesh('fence_mesh'), 'scene'))
          assert(not q({}, 'scene') and not q(mesh('mark'), nil))
        ''')

    def test_rebuild_keeps_only_what_is_in_reach_and_shows_everything_after(self):
        lua = self.make()
        lua.execute('''
          local here, next, away = {i = 0, j = 0}, {i = 1, j = 0}, {i = 3, j = 0}
          local far, farAway, band = {i = -1, j = 0, far = true}, {i = 6, j = 0, far = true}, {horizon = true}
          local road, mark = make(here, false), make(here, true)
          local nextRoad, awayRoad = make(next, false), make(away, false)
          local farRoad, farAwayRoad, horizon = make(far, false), make(farAway, false), make(band, false)
          -- car at (250, 250) in tile 0_0; reach 800 m: tile 1_0 (250 m) and -1_0 (250 m) stay,
          -- 3_0 (1250 m) and 6_0 do not; the horizon and markings never join
          local hidden = coll:rebuild({{250, 250, 600, 800}}, 500, find, reload)
          assert(hidden == 4 and shown())
          assert(not seen[road] and not seen[nextRoad] and not seen[farRoad])
          assert(seen[mark] and seen[awayRoad] and seen[farAwayRoad] and seen[horizon])
          assert(collision.solid(here, {{250, 250, 600, 800}}, 500) and not collision.solid(away, {{250, 250, 600, 800}}, 500))
          -- tile 2_0 is 750 m away: kept by a rebuild (keep 800) but not yet wanted (want 600)
          local two = {i = 2, j = 0}
          assert(collision.solid(two, {{250, 250, 600, 800}}, 500) and not collision.within(two, {{250, 250, 600, 800}}, 500, 3))
          assert(collision.within(two, {{500, 250, 600, 800}}, 500, 3))
          -- a second focus point (a parked car, traffic) keeps its own ground
          coll:rebuild({{250, 250, 600, 800}, {1600, 250, 100, 300}}, 500, find, reload)
          assert(not seen[awayRoad] and seen[farAwayRoad])
          -- no focus at all: every live tile keeps its collision
          coll:rebuild({}, 500, find, reload)
          assert(not seen[awayRoad] and seen[mark] and seen[horizon])
        ''')

    def test_what_a_building_draws_is_quiet_whatever_its_material(self):
        lua = self.make()
        lua.execute('''
          local q = collision.quiet
          local function marked(...) local out = mesh(...) for _, m in ipairs(out) do m.quiet = true end return out end
          -- (generator.lua marks the meshes a building on the ground draws: its shell is in the proxies)
          assert(q(marked('roof', 'kw_plaster_ochre', 'hw_brick_red', 'parapet', 'gable', 'plinth'), 'scene'))
          assert(not q(mesh('roof'), 'scene') and not q(mesh('kw_plaster_ochre'), 'scene'))
          -- one mesh that is not marked keeps the object solid, and a proxy is never quiet
          local mixed = marked('roof')
          mixed[2] = {material = 'e2rf_fence_wall'}
          assert(not q(mixed, 'scene'))
          assert(not q(marked('col_bldg'), 'scene'))
        ''')

    def test_a_far_tile_is_met_as_its_ground_and_roads(self):
        lua = self.make()
        lua.execute('''
          local d = collision.drawn
          local function marked(...) local out = mesh(...) for _, m in ipairs(out) do m.quiet = true end return out end
          -- a tree's card is two sheets as wide as the tree is tall: never met, whatever its meshes say
          assert(d({cards = true}, mesh('far_tree')))
          -- the boxes of its buildings and its fences, marked where the generator made them
          assert(d({}, marked('wall_pnl_grey', 'roof', 'fence_mesh')))
          -- its ground and roads are not marked; one of them in an object keeps the object solid
          assert(not d({}, mesh('ground', 'road_worn')))
          local both = marked('roof')
          both[2] = {material = 'e2rf_ground'}
          assert(not d({}, both) and not d({}, {}) and not d(nil, nil))
        ''')

    def test_proxies_are_kept_further_than_they_are_asked_for(self):
        lua = self.make()
        lua.execute('''
          local tile = {i = 0, j = 0}
          local ids = {}
          local function proxy(ix)
            serial = serial + 1
            objects[serial] = {id = serial, hidden = true,
              isHidden = function(self) return self.hidden end,
              setHidden = function(self, h) self.hidden = h end}
            coll:track(tile, serial, false, 12, 'scene', {ix, 0, 64})
            ids[ix] = serial
          end
          for ix = 0, 12 do proxy(ix) end
          local function at(x) return {{x, 32, 200, 400}} end
          assert(collision.WANT_RING == 1 and collision.KEEP_RING == 3)
          -- the car in cell 2: a proxy of its 3x3 is not in, so a rebuild is asked for
          assert(coll:missingProxies(at(2 * 64 + 32)))
          local kept = {}
          coll:rebuild(at(2 * 64 + 32), 500, find, function()
            for ix, id in pairs(ids) do kept[ix] = not objects[id].hidden end
          end)
          -- it takes the cells three either side of the car, and hides them again after
          for ix = 0, 12 do assert(kept[ix] == (ix <= 5), ix) end
          for _, id in pairs(ids) do assert(objects[id].hidden) end
          -- two cells on nothing is asked: cells 3..5 are in. A third cell, and cell 6 is wanted
          assert(not coll:missingProxies(at(3 * 64 + 32)) and not coll:missingProxies(at(4 * 64 + 32)))
          assert(coll:missingProxies(at(5 * 64 + 32)))
        ''')

    def test_the_scene_keeps_to_its_own_window(self):
        lua = self.make()
        lua.execute('''
          function makeLayer(owner, layer)
            serial = serial + 1
            objects[serial] = {id = serial, hidden = false,
              isHidden = function(self) return self.hidden end,
              setHidden = function(self, h) self.hidden = h end}
            coll:track(owner, serial, false, 1000, layer)
            return serial
          end
          local here, ahead, beside = {i = 0, j = 0}, {i = 1, j = 0}, {i = 0, j = 1}
          local road, wall = makeLayer(here, 'road'), makeLayer(here, 'scene')
          local aheadRoad, aheadWall = makeLayer(ahead, 'road'), makeLayer(ahead, 'scene')
          local besideRoad, besideWall = makeLayer(beside, 'road'), makeLayer(beside, 'scene')
          -- at speed: the car at (250, 250) heading +x keeps the ground of all three tiles, its own
          -- walls (slot 5/6 of the car: 0, 100) and those round a point 100 m ahead (150 + 50 m):
          -- tile 1_0 is 150 m from it, tile 0_1 250 m
          local points = {{250, 250, 400, 600, 0, 100}, {350, 250, -1, -1, 150, 200}}
          coll:rebuild(points, 500, find, reload)
          assert(not seen[road] and not seen[aheadRoad] and not seen[besideRoad])
          assert(not seen[wall] and not seen[aheadWall] and seen[besideWall])
          assert(coll.lastScenes == 2 and coll.lastKept.scene == 2000 and coll.lastKept.road == 3000)
          assert(collision.sceneSolid(ahead, points, 500) and not collision.sceneSolid(beside, points, 500))
          -- the scene asks only within its own reach (slot 5)
          assert(collision.within(ahead, points, 500, 5) and not collision.within(beside, points, 500, 5))
          -- a point without scene slots keeps walls with the ground; with none at all, everything
          coll:rebuild({{250, 250, 400, 600}}, 500, find, reload)
          assert(not seen[besideWall])
          -- walls never stay where the ground goes
          coll:rebuild({{250, 250, 100, 200, 1000, 1000}}, 500, find, reload)
          assert(seen[besideRoad] and seen[besideWall] and not seen[wall])
        ''')

    def test_a_building_collides_as_its_shell_and_its_roof(self):
        # generator.lua: what a building on the ground draws is marked quiet, each wall piece is a
        # quad of its cell's proxy and so is every piece of the roof
        lua = self.make()
        g = lua.execute((ROOT / 'generator.lua').read_text(encoding='utf8'))
        lua.globals().generator = g
        lua.execute('''
          local function build(tags, shell)
            local cell = {roads = {{id = 'street', nodes = {'a', 'b'}, width = 8, tags = {highway = 'residential'},
              points = {{0, 90, 0}, {400, 90, 0}}}},
              buildings = {{id = 'b', height = 12, tags = tags, rings = {{{100, 200}, {140, 200}, {140, 230}, {100, 230}}}}}}
            local _, scene = generator.build({cell}, 0, 0, {terrainStep = 100, maxTrees = 0, relief = false, shell = shell})
            return scene
          end
          -- triangles by class: {solid = {material = n}, quiet = {...}, proxy = {...}}, and the proxies' own
          local function census(scene)
            local out = {solid = {}, quiet = {}, proxy = {}, caps = 0, walls = 0}
            for _, it in ipairs(scene.items) do
              if it.kind == 'proc' then
                local class = it.proxy and 'proxy' or (collision.quiet(it.meshes, 'scene') and 'quiet' or 'solid')
                for _, m in ipairs(it.meshes) do
                  out[class][m.material] = (out[class][m.material] or 0) + #m.faces / 3
                  if it.proxy then
                    assert(not m.quiet, 'a proxy is never quiet')
                    for t = 1, #m.faces - 2, 3 do
                      local a, b, c = m.verts[m.faces[t].v + 1], m.verts[m.faces[t + 1].v + 1], m.verts[m.faces[t + 2].v + 1]
                      if math.abs(a.z - b.z) < .01 and math.abs(a.z - c.z) < .01 then out.caps = out.caps + 1 else out.walls = out.walls + 1 end
                    end
                  end
                end
              end
            end
            return out
          end
          local function count(set, prefix)
            local n = 0
            for material, tris in pairs(set) do if material:sub(1, #prefix) == prefix then n = n + tris end end
            return n
          end
          -- as it was until 24.11: the roof, the plinth and the parapet collide as drawn, the
          -- photo walls are quiet by their name, and the proxy holds the shell alone: four walls
          local was = census(build({building = 'apartments'}, false))
          assert(count(was.solid, 'e2rf_roof') > 0 and count(was.solid, 'e2rf_p') > 0)
          assert(count(was.proxy, 'e2rf_col_bldg') == 8 and was.caps == 0)
          -- now nothing the building draws is left solid
          local now = census(build({building = 'apartments'}))
          assert(next(now.solid) == nil, 'solid pieces of a building')
          assert(count(now.quiet, 'e2rf_roof') == count(was.solid, 'e2rf_roof') and count(now.quiet, 'e2rf_wall_') > 0)
          assert(count(now.quiet, 'e2rf_p') == count(was.solid, 'e2rf_p'))
          -- and the proxy holds the same shell and what faces up: the roof, the parapet's top
          assert(now.caps >= count(now.quiet, 'e2rf_roof') and now.caps >= 2, now.caps)
          assert(count(now.proxy, 'e2rf_col_bldg') >= 8 + now.caps)
          -- a roof on columns is driven under: it collides as drawn, nothing of it is marked
          local canopy = census(build({building = 'roof'}))
          assert(count(canopy.solid, 'e2rf_roof') > 0 and next(canopy.proxy) == nil and next(canopy.quiet) == nil)
        ''')

    def test_at_speed_the_world_keeps_a_lane_ahead(self):
        # world.lua's collisionPoints with the real policy: Kyiv tiles (500 m), the car in the
        # middle of tile 0_0 at 69 m/s along +x
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from test_widget import load_world
        lua = self.make()
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          realRequire, require = require, function() return {} end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end''')
        src = (ROOT / 'world.lua').read_text(encoding='utf8')
        lua.globals().mod = load_world(lua, src)
        lua.execute('''
          local function up(fn, name)
            for i = 1, 200 do local n, v = debug.getupvalue(fn, i); if not n then return end; if n == name then return v end end
          end
          local points = up(up(mod.tick, 'updateCollision'), 'collisionPoints')
          local S = up(mod.tick, 'S')
          local function at(speed)
            local v = {x = speed, y = 0}
            function v:length() return speed end
            return points({x = 250, y = 250}, v)
          end
          local function kept(pts, slot)
            local out = {}
            for i = -2, 3 do for j = -2, 2 do
              local tile = {i = i, j = j}
              local keep = slot == 6 and collision.sceneSolid(tile, pts, 500) or collision.solid(tile, pts, 500)
              if keep then out[#out + 1] = i .. '_' .. j end
            end end
            return table.concat(out, ' ')
          end
          S.state = 'driving'
          local fast = at(69)
          -- ground: the car's tile and the lane ahead (376 m + 200 m); not the tiles beside or behind
          assert(kept(fast, 4) == '0_0 1_0', kept(fast, 4))
          -- the next tile asks for its ground before the car is there (want 376 m along the lane)
          assert(collision.within({i = 1, j = 0}, fast, 500, 3) and not collision.within({i = 0, j = 1}, fast, 500, 3))
          -- walls: the car's tile and the next
          assert(kept(fast, 6) == '0_0 1_0', kept(fast, 6))
          -- slow: the disc round the car as before (want 200, keep 400)
          local slow = at(5)
          assert(kept(slow, 4) == '-1_-1 -1_0 -1_1 0_-1 0_0 0_1 1_-1 1_0 1_1', kept(slow, 4))
          assert(kept(slow, 6) == kept(slow, 4))
        ''')

    def test_graves_stay_out_until_deleted_and_failures_show_the_world(self):
        lua = self.make()
        lua.execute('''
          local old, other = {i = 0, j = 0}, {i = 0, j = 0}
          local a, b = make(old, false), make(old, false)
          make(other, false)
          old.dropped = true
          coll:rebuild({{0, 0, 600, 800}}, 500, find, reload)
          assert(seen[a] and seen[b] and coll.owners[old])
          objects[a], objects[b] = nil, nil
          coll:rebuild({{0, 0, 600, 800}}, 500, find, reload)
          assert(coll.owners[old] == nil and coll.owners[other] and #old.solidIds == 0)
          -- an already hidden object is left as it was
          local spare = make(other, true)
          objects[spare].hidden = true
          coll:rebuild({{0, 0, 600, 800}}, 500, find, reload)
          assert(objects[spare].hidden)
          objects[spare] = nil
          local ok, err = pcall(function()
            make(other, true)
            coll:rebuild({{0, 0, 600, 800}}, 500, find, function() error('engine') end)
          end)
          assert(not ok and tostring(err):find('engine') and shown())
        ''')

    def test_proxy_cells_join_only_the_3x3_and_hide_again(self):
        lua = self.make()
        lua.execute('''
          function makeProxy(owner, cell)
            serial = serial + 1
            objects[serial] = {id = serial, hidden = true,
              isHidden = function(self) return self.hidden end,
              setHidden = function(self, h) self.hidden = h end}
            coll:track(owner, serial, false, 8, 'road', cell)
            return serial
          end
          local owner = {i = 0, j = 0}
          local near = makeProxy(owner, {0, 0, 64})
          local far = makeProxy(owner, {5, 5, 64})
          assert(coll:missingProxies({{10, 10}}))
          coll:rebuild({{10, 10, 100, 200}}, 500, find, reload)
          assert(not seen[near] and seen[far])
          assert(not coll:missingProxies({{10, 10}}))
          assert(coll:missingProxies({{320, 320}}))
          assert(objects[near].hidden and objects[far].hidden)
          local ok = pcall(function()
            objects[near].hidden, objects[far].hidden = true, true
            coll:rebuild({{10, 10, 100, 200}}, 500, find, function() error('engine') end)
          end)
          assert(not ok and objects[near].hidden and objects[far].hidden)
          assert(coll:missingProxies({{320, 320}})) -- a failed reload did not change coverage
          owner.dropped = true
          assert(not coll:missingProxies({{320, 320}}))
          coll:rebuild({{10, 10}}, 500, find, reload)
          assert(seen[near] and seen[far])
          assert(collision.nearCell({0, 0, 64}, {{10, 10}}) and not collision.nearCell({5, 5, 64}, {{10, 10}}))
          -- no focus: every proxy cell is kept for the rebuild
          assert(collision.nearCell({5, 5, 64}, {}))
        ''')

    def test_a_moving_focus_rebuilds_missing_proxies_even_when_tile_is_clean(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from test_widget import load_world
        lua = self.make()
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          require = function() return {} end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end
        ''')
        lua.globals().mod = load_world(lua, (ROOT / 'world.lua').read_text(encoding='utf8'))
        lua.execute('''
          local function up(fn, name, replacement)
            for i = 1, 200 do
              local n, v = debug.getupvalue(fn, i)
              if not n then return end
              if n == name then if replacement then debug.setupvalue(fn, i, replacement) end; return v end
            end
          end
          local update = up(mod.tick, 'updateCollision')
          local S = up(mod.tick, 'S')
          up(update, 'collision', collision)
          local p = {x=10, y=10}
          local v = {x=0, y=0, length=function() return 0 end}
          up(update, 'focus', function() return p, v end)
          S.state, S.now, S.collisionAt = 'driving', 10, 0
          S.collisionDirty, S.stream, S.tiles, S.coll = false, {tile=500, generator=true}, {}, coll
          local owner = {i=0,j=0}
          serial=serial+1
          local id=serial
          objects[id]={id=id, hidden=true, isHidden=function(self) return self.hidden end,
                       setHidden=function(self,h) self.hidden=h end}
          coll:track(owner,id,false,2,'road',{5,5,64})
          be={getObjectCount=function() return 0 end, reloadCollision=function() reload() end}
          scenetree={findObjectById=find}
          assert(not update()) -- the clean tile has no proxy near the original focus
          p.x, p.y = 320, 320
          assert(update() and not seen[id]) -- moving into its cell requires a rebuild
          assert(not S.collisionDirty and not update())
        ''')


    def test_near_tiles_spawn_on_every_open_gate(self):
        # a packet once a second left the city unpainted: the far view took the slot, and
        # three meshes a second never caught up however long the car waited
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from test_widget import load_world
        lua = self.make()
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          realRequire, require = require, function() return {} end
          hptimer=function() return {stopAndReset=function() return 1 end, stop=function() return 1 end} end''')
        src = (ROOT / 'world.lua').read_text(encoding='utf8')
        lua.globals().mod = load_world(lua, src)
        lua.execute('''
          local function up(fn, name)
            for i = 1, 200 do local n, v = debug.getupvalue(fn, i); if not n then return end; if n == name then return v end end
          end
          local LIMIT = up(mod.tick, 'LIMIT')
          local S = up(mod.tick, 'S')
          S.now, S.burstAt, S.state = 10, 10, 'driving'
          S.status = {stream = {wanted = {['1_0'] = 2}}}
          local yielded = false
          local gate = {yield = function() yielded = true end}
          S.queue = {{key = '1_0', tile = {}}}
          assert(LIMIT.nearQueued() and LIMIT.allowSpawn(gate) and not yielded)
          -- buildings of a near tile are the same: they do not wait out the second
          S.queue = {{key = '9_9', far = true, tile = {}}, {key = '1_0', scene = true, tile = {}}}
          assert(LIMIT.nearQueued() and LIMIT.allowSpawn(gate))
          -- grass and the far ring still share the packet
          yielded = false
          S.queue = {{key = '2_0', grass = true, tile = {}}, {key = '3_0', far = true, tile = {}}}
          assert(not LIMIT.nearQueued() and not LIMIT.allowSpawn(gate) and yielded)
          S.now, yielded = 10.3, false
          assert(LIMIT.allowSpawn(gate) and not yielded) -- near vegetation need not wait a full second
          S.now = 10
          S.burstAt, yielded = 0, false
          assert(LIMIT.allowSpawn(gate) and not yielded)
          -- a dropped near job does not hold the gate open for itself
          S.burstAt = 10
          S.queue = {{key = '1_0', tile = {dropped = true}}, {key = '4_0', horizon = true, tile = {}}}
          yielded = false
          assert(not LIMIT.nearQueued() and not LIMIT.allowSpawn(gate) and yielded)
          -- the far view keeps one open gate in four while the city is queued, and all of them after
          S.queue = {{key = '1_0', tile = {}}}
          S.farShare = 0
          local turns = {}
          for _ = 1, 8 do turns[#turns + 1] = LIMIT.shareFar() end
          assert(not turns[1] and not turns[2] and not turns[3] and turns[4])
          assert(not turns[5] and turns[8])
          S.queue = {{key = '2_0', grass = true, tile = {}}}
          assert(LIMIT.shareFar() and LIMIT.shareFar())
          local deep = {}
          for i = 1, 12 do deep[i] = {key = '1_0', tile = {}} end
          S.queue = deep
          S.now, S.forestCommitAt = 10, 10
          assert(not LIMIT.shareForest())
          S.forestCommitAt = 8
          assert(LIMIT.shareForest())
          S.queue = {}
          assert(LIMIT.shareForest())
          -- the far ring is behind the city in the queue; every fifth near burst it goes first
          S.queue = {{key = '1_0', tile = {}}, {key = '8_0', far = true, tile = {}}}
          S.ringShare = 0
          assert(not LIMIT.shareRing() and not LIMIT.shareRing())
          assert(not LIMIT.shareRing() and not LIMIT.shareRing())
          assert(LIMIT.shareRing() and LIMIT.ringTurn())
          assert(not LIMIT.ringTurn())
          S.queue = {{key = '2_0', grass = true, tile = {}}}
          assert(not LIMIT.shareRing() and not LIMIT.ringTurn())
          local tiles = {far = {sceneStarted=true}, near = {sceneStarted=true}, gone = {sceneStarted=true, dropped=true}}
          local grass = {far=true, near=true, gone=true}
          assert(LIMIT.nextGrass(tiles, grass, {far=20, near=1, gone=0}) == 'near')
          tiles.near.grassStarted = true
          assert(LIMIT.nextGrass(tiles, grass, {far=20, near=1}) == 'far')
        ''')


if __name__ == '__main__':
    unittest.main()
