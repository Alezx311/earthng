"""Execute the actual Lua streaming policy under LuaJIT, with a fake scene API."""
from pathlib import Path
import sys
import unittest

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r'


class DetailTests(unittest.TestCase):
    def make(self):
        lua = LuaRuntime()
        lua.globals().detail = lua.execute((ROOT / 'detail.lua').read_text(encoding='utf-8'))
        lua.globals().quality = lua.execute((ROOT / 'quality.lua').read_text(encoding='utf-8'))
        lua.execute('''
          live, made, removed, serial = {}, 0, 0, 0
          stream = detail.new(function(parts, pause)
            pause(); serial=serial+1; live[serial]=parts; made=made+1; return serial
          end, function(id) assert(live[id]); live[id]=nil; removed=removed+1 end)
          tile={}; p={x=0,y=0,z=0}; tune=quality.preset(50); now=0
          timer={stop=function() return 0 end}
          function add(x,y,kind,owner)
            local it={kind='static',shape=kind=='rock' and '/rocks/a.dae' or '/3d_grass/a.dae',pos={x,y,0}}
            return stream:add(owner or tile,it)
          end
          function tufts() local n=0; for _,parts in pairs(live) do for _,part in ipairs(parts) do n=n+part.n end end; return n end
          function each(fn) for _,parts in pairs(live) do for _,part in ipairs(parts) do for k=1,part.n do fn(part.x[k],part.y[k]) end end end end
          function step(n)
            for i=1,n do
              now=now+.3; local before, gone=made, removed
              stream:step(p,tune,now,timer,1)
              assert(made-before<=2 and removed-gone<=16, 'unbounded engine mutations in a frame')
              assert(stream.count.grass<=tune.grassBudget and stream.count.rock<=tune.rockBudget)
              assert(stream.count.grass+stream.count.rock==tufts())
            end
          end
        ''')
        return lua

    def test_bubble_caps_distance_movement_and_return(self):
        lua = self.make()
        lua.execute('''
          tune.grassM=50; tune.grassBudget=400
          for x=-300,300,3 do for y=-80,80,3 do add(x,y) end end
          step(100); assert(stream.count.grass>0 and stream.count.grass<=400)
          local reach=(55+32*.71)^2
          each(function(x,y) assert(x^2+y^2<=reach*1.2) end)
          p={x=240,y=0,z=0}; step(100)
          each(function(x,y) assert((x-240)^2+y^2<=reach*1.2) end)
          p={x=0,y=0,z=0}; step(100); assert(stream.count.grass>0)
          p={x=0,y=0,z=500}; step(100); assert(stream.count.grass==0 and next(live)==nil)
        ''')

    def test_reports_mutations_across_a_yielding_cell_build(self):
        lua = self.make()
        lua.execute('''
          tune.grassM=40; tune.grassBudget=400
          stream=detail.new(function() coroutine.yield(); return {} end, function() end)
          add(1,1)
          local first=stream:step(p,tune,1,timer,1)
          assert(first and stream.creating, 'cell creation started and yielded')
          local second=stream:step(p,tune,1.1,timer,1)
          assert(second and not stream.creating and stream.count.grass==1, 'cell creation finished')
          local idle=stream:step(p,tune,1.2,timer,1)
          assert(not idle, 'an unchanged stream must not consume the gate')
        ''')

    def tame(self, lua):
        # the lawn's own chaos (detail.WILD) off: these tests check the rings' shares
        lua.execute('detail.WILD = {tall = {low = 1, high = 1, power = 1}, gap = {from = -2, to = -1}, weed = {from = 2, low = .55, high = 1}}')

    def test_crop_near_ring_uses_less_budget_and_counts_match(self):
        lua = self.make()
        self.tame(lua)
        lua.execute('''
          local function count(flag, level)
            local patch={x=0,y=0,shapes={'a','b','c'},spans={1,1,1},bottoms={0,0,0},samples={flag,0,0,0}}
            local expected=detail.patchCount(patch, level)
            local actual=detail.expand({tile={},staticN=0,level=level,patches={patch},x={},y={},z={},yaw={},scale={},shape={}}).n
            assert(expected==actual, expected..' ~= '..actual)
            return actual
          end
          assert(count(0,0)==5)
          assert(count(64,0)==3 and count(128,0)==3)
          for level=0,3 do count(64,level); count(128,level); count(96,level) end
          count(64,nil); count(128,nil)
        ''')

    def test_lawn_patch_expands_to_an_even_short_carpet(self):
        lua = self.make()
        self.tame(lua)
        lua.execute(r'''
          -- near ring only: the dense short carpet, without the outer rings' broad stray tufts
          local part = {tile={}, n=6, staticN=1, level=0, patches={{
            x=0, y=0, shapes={'/3d_grass/a.dae','/3d_grass/b.dae','/3d_grass/c.dae'},
            spans={0.265, 0.258, 0.255}, bottoms={-0.038, -0.033, -0.019},
            samples={0, 10, 0.1, -0.2}}},
            x={4}, y={5}, z={6}, yaw={0.2}, scale={1}, shape={'/rocks/kept.dae'}}
          local out = detail.expand(part)
          assert(out.n==6 and out.x[1]==4 and out.shape[1]=='/rocks/kept.dae')
          local minx, maxx, miny, maxy = 1e9, -1e9, 1e9, -1e9
          for k=2,out.n do
            local span = out.shape[k]=='/3d_grass/a.dae' and 0.265 or out.shape[k]=='/3d_grass/b.dae' and 0.258 or 0.255
            local height = out.scale[k] * span
            assert(height>=0.32-1e-6 and height<=0.50+1e-6, height)
            assert(math.abs(out.wide[k]-out.scale[k])<1e-9)
            local dx, dy = out.x[k]-1, out.y[k]-1
            local bottom = out.shape[k]=='/3d_grass/a.dae' and -0.038 or out.shape[k]=='/3d_grass/b.dae' and -0.033 or -0.019
            local expect = 10 + 0.1*dx - 0.2*dy - bottom*out.scale[k]
            assert(math.abs(out.z[k]-expect)<1e-6, out.z[k])
            if out.x[k]<minx then minx=out.x[k] end
            if out.x[k]>maxx then maxx=out.x[k] end
            if out.y[k]<miny then miny=out.y[k] end
            if out.y[k]>maxy then maxy=out.y[k] end
          end
          assert(maxx-minx>1.2 and maxy-miny>1.2)
          assert(maxx-minx<1.6 and maxy-miny<1.6)
          assert(minx>1-0.8 and maxx<1+0.8 and miny>1-0.8 and maxy<1+0.8)
        ''')

    def test_lawn_rings_split_a_patch_without_overlap(self):
        lua = self.make()
        self.tame(lua)
        lua.execute(r'''
          local function patch(samples) return {x=0, y=0, shapes={'/3d_grass/a.dae','/3d_grass/b.dae','/3d_grass/c.dae'},
            spans={0.265, 0.258, 0.255}, bottoms={-0.038, -0.033, -0.019}, samples=samples,
            tall={shapes={'/3d_grass/long.dae'}, spans={0.5}, bottoms={-0.02}}} end
          local function ring(samples, level)
            local out = detail.expand({tile={}, n=0, staticN=0, level=level, patches={patch(samples)}})
            local n = detail.patchCount(patch(samples), level)
            assert(out.n==n, 'the descriptor count is the expanded count')
            return out
          end
          -- squares 0 (even) and 1 (odd): the far ring shows the even square's middle only
          local plain = {0, 5, 0, 0, 1, 5, 0, 0}
          local far, mid, inner, near, all = ring(plain, 3), ring(plain, 2), ring(plain, 1), ring(plain, 0), ring(plain, nil)
          assert(far.n==1 and mid.n==3 and inner.n==4 and near.n==10 and all.n==18)
          local seen = {}
          for _, out in ipairs({far, mid, inner, near}) do
            for k=1,out.n do
              local key = string.format('%.4f:%.4f', out.x[k], out.y[k])
              assert(not seen[key], 'a tuft belongs to one ring'); seen[key] = true
            end
          end
          for k=1,all.n do assert(seen[string.format('%.4f:%.4f', all.x[k], all.y[k])]) end
          assert(far.wide[1] > far.scale[1] * 1.4, 'a far tuft is broad')
          -- thin grass on dry ground keeps two near tufts; a lush hollow's outer tufts are long
          assert(ring({0 + 32, 5, 0, 0}, 0).n==2 and ring({0 + 32, 5, 0, 0}, 1).n==0 and ring({0 + 32, 5, 0, 0}, 3).n==1)
          assert(ring({0 + 32, 5, 0, 0}, nil).n==4)
          -- dry land's thin squares take its own tufts (generator VEG.dryLawn), every ring
          local dryPatch = patch({0 + 32, 5, 0, 0, 1, 5, 0, 0})
          dryPatch.dry = {shapes={'/dry/a.dae'}, spans={0.71}, bottoms={-0.05}}
          local dryOut = detail.expand({tile={}, n=0, staticN=0, patches={dryPatch}})
          assert(dryOut.n==4+9)
          local dryN = 0
          for k=1,dryOut.n do if dryOut.shape[k]=='/dry/a.dae' then dryN = dryN + 1 end end
          assert(dryN==4, dryN)
          local lush = ring({0 + 16, 5, 0, 0}, 3)
          assert(lush.n==1 and lush.shape[1]=='/3d_grass/long.dae' and lush.scale[1]*0.5>=0.5-1e-6)
        ''')

    def test_wild_lawn_sways_thins_and_counts_an_upper_bound(self):
        lua = self.make()
        lua.execute(r'''
          local hs, gaps, weeds = {}, 0, 0
          for x = 0, 400, 2 do
            local height, keep, weed = detail.wild(x, 17)
            assert(height >= detail.WILD.tall.low - 1e-9 and height <= detail.WILD.tall.high + 1e-9)
            assert(keep >= 0 and keep <= 1)
            hs[#hs + 1] = height
            if keep < 1 then gaps = gaps + 1 end
            if weed then weeds = weeds + 1 end
          end
          table.sort(hs)
          assert(hs[#hs] - hs[1] > .3, 'the lawn sways in height')
          assert(gaps > 5 and gaps < 150, gaps)
          assert(weeds > 0 and weeds < 80, weeds)
          -- a patch over a gap shows fewer tufts than its count, never more
          local samples = {}
          for slot = 0, 15 do samples[#samples + 1] = slot; samples[#samples + 1] = 0; samples[#samples + 1] = 0; samples[#samples + 1] = 0 end
          local fewer = false
          for px = 0, 400, 8 do
            local patch = {x = px, y = 40, shapes = {'/3d_grass/a.dae', '/3d_grass/b.dae', '/3d_grass/c.dae'},
              spans = {.26, .26, .26}, bottoms = {0, 0, 0}, samples = samples}
            local out = detail.expand({tile = {}, n = 0, staticN = 0, patches = {patch}})
            local n = detail.patchCount(patch, nil)
            assert(out.n <= n)
            if out.n < n then fewer = true end
          end
          assert(fewer)
        ''')

    def test_field_crops_stand_even_wheat_and_straight_rows(self):
        lua = self.make()
        lua.execute(r'''
          local function field(flag)
            local samples = {}
            for slot = 0, 15 do samples[#samples + 1] = slot + flag; samples[#samples + 1] = 0; samples[#samples + 1] = 0; samples[#samples + 1] = 0 end
            return {x = 0, y = 0, shapes = {'/3d_grass/a.dae', '/3d_grass/b.dae', '/3d_grass/c.dae'},
              spans = {.26, .26, .26}, bottoms = {0, 0, 0}, samples = samples,
              tall = {shapes = {'/3d_grass/long.dae'}, spans = {.5}, bottoms = {0}},
              dry = {shapes = {'/dry/a.dae'}, spans = {.7}, bottoms = {0}}}
          end
          -- wheat: seven tufts per square (no wild gaps), dry ones, knee high
          local wheat = field(64)
          local out = detail.expand({tile = {}, n = 0, staticN = 0, patches = {wheat}})
          assert(out.n == 16 * 7 and out.n == detail.patchCount(wheat, nil), out.n)
          for k = 1, out.n do
            assert(out.shape[k] == '/dry/a.dae')
            local h = out.scale[k] * .7
            assert(h >= detail.CROP.wheat.low - 1e-6 and h <= detail.CROP.wheat.high + 1e-6, h)
          end
          -- rows across x: each tuft within a hand of its row (y on the 2/3 m grid)
          for _, case in ipairs({{128, 'y'}, {384, 'x'}}) do
            local rows = field(case[1])
            out = detail.expand({tile = {}, n = 0, staticN = 0, patches = {rows}})
            assert(out.n == 16 * 7 and out.n == detail.patchCount(rows, nil))
            local spread = 0
            for k = 1, out.n do
              assert(out.shape[k] == '/3d_grass/long.dae')
              local across = case[2] == 'y' and out.y[k] or out.x[k]
              local along = case[2] == 'y' and out.x[k] or out.y[k]
              local off = (across - 1/3) / (2/3)
              assert(math.abs(off - math.floor(off + .5)) * 2/3 <= detail.CROP.rows.across / 2 + 1e-6, across)
              local a = (along - 1/3) / (2/3)
              spread = math.max(spread, math.abs(a - math.floor(a + .5)) * 2/3)
            end
            assert(spread > .2, 'loose along the row')
          end
        ''')

    def test_far_ring_and_crops_skip_unused_wild_noise(self):
        lua = self.make()
        lua.execute(r'''
          local calls, original = 0, detail.wild
          detail.wild = function(x, y) calls = calls + 1; return original(x, y) end
          local patch = {x=0, y=0, shapes={'a','b','c'}, spans={1,1,1}, bottoms={0,0,0},
            tall={shapes={'long'}, spans={1}, bottoms={0}},
            dry={shapes={'dry'}, spans={1}, bottoms={0}}, samples={1,0,0,0}}
          local part = {tile={}, n=0, staticN=0, level=3, patches={patch}}
          assert(detail.expand(part).n == 0 and calls == 0) -- odd square, far ring
          patch.samples = {64,0,0,0} -- wheat
          assert(detail.expand(part).n == 1 and calls == 0)
          patch.samples = {128,0,0,0} -- rows with their own long model
          assert(detail.expand(part).n == 1 and calls == 0)
          patch.tall = nil -- rows fall back to wild grass when no crop model is available
          detail.expand(part)
          assert(calls == 1)
        ''')

    def test_lawn_rings_share_the_grass_budget(self):
        lua = self.make()
        lua.execute(r'''
          tune.grassM=100; tune.grassBudget=3000
          local samples = {}
          for slot=0,15 do samples[#samples+1]=slot; samples[#samples+1]=0; samples[#samples+1]=0; samples[#samples+1]=0 end
          for x=-200,192,8 do for y=-200,192,8 do
            stream:add(tile, {kind='static', shape='/3d_grass/a.dae', pos={x+1,y+1,0}, grassPatch={x=x, y=y,
              shapes={'/3d_grass/a.dae','/3d_grass/b.dae','/3d_grass/c.dae'}, spans={.26,.26,.26}, bottoms={0,0,0}, samples=samples}})
          end end
          step(400)
          assert(stream.count.grass>2000 and stream.count.grass<=3000, stream.count.grass)
          local far, near = 0, 0
          for key, entry in pairs(stream.live) do
            local cell = stream.cells[key]
            local d = math.sqrt(cell.x^2+cell.y^2)
            if entry.kind=='grassNear' then near=math.max(near,d) assert(d<=26*1.1+8) end
            if entry.kind=='grass' then far=math.max(far,d) end
          end
          assert(near>0 and far>near*1.8, 'the far ring reaches well past the dense one')
        ''')

    def test_groundcover_patches_stream_with_the_grass(self):
        lua = self.make()
        lua.execute('''
          local function kind(shape) return detail.kind({kind='static', shape=shape}) end
          assert(kind('/levels/east_coast_usa/art/shapes/groundcover/Clover_closetop.dae') == 'grass')
          assert(kind('/levels/east_coast_usa/art/shapes/groundcover/lush_ferns_01_a.dae') == 'grass')
          assert(kind('/levels/east_coast_usa/art/shapes/trees/ECA_coast_bush/generibush.dae') == nil)
          assert(kind('/levels/east_coast_usa/art/shapes/rocks/eca_rock_small.dae') == 'rock')
        ''')

    def test_rocks_have_their_own_cells_and_negative_cells_unload(self):
        lua = self.make()
        lua.execute('''
          assert(add(0,0,'rock'))
          add(-1,-1); add(-33,-33); step(20)
          assert(stream.count.grass==2 and stream.count.rock==1 and stream.cellsLive==3)
          stream:remove(tile); tile.dropped=true
          local replacement={}; add(-1,-1,nil,replacement)
          step(30); assert(stream.count.grass==1 and stream.count.rock==0 and stream.cellsLive==1)
          assert(removed==3)
          stream:remove(replacement); step(30)
          assert(next(stream.cells)==nil and next(stream.live)==nil and next(live)==nil)
        ''')

    def test_rock_reach_and_cap_are_their_own(self):
        lua = self.make()
        lua.execute('''
          tune.grassM=40; tune.rockM=300; tune.rockBudget=5
          for x=0,600,40 do add(x,0,'rock'); add(x,4) end
          step(60)
          assert(stream.count.rock==5 and stream.count.grass<=3)
          tune.rockM=0; step(60); assert(stream.count.rock==0)
        ''')

    def test_time_budget_yields_and_camera_change_during_work(self):
        lua = self.make()
        lua.execute('''
          for x=0,150,2 do for y=0,150,2 do add(x,y) end end
          timer={stop=function() return 2 end}
          step(1); assert(stream.work and made==0)
          p={x=10000,y=10000,z=0}; step(3000)
          assert(stream.count.grass==0 and next(live)==nil)
        ''')

    def test_hysteresis_and_disable(self):
        lua = self.make()
        lua.execute('''
          tune.grassM=50; add(36,8); step(20); assert(made==1)
          p.x=-3; step(30); assert(removed==0)
          p.x=-40; step(30); assert(removed==1)
          p.x=0; step(30); assert(made==2)
          tune.grassM=0; step(30); assert(next(live)==nil)
        ''')

    def test_tile_replacement_while_selection_is_suspended(self):
        lua = self.make()
        lua.execute('''
          for x=0,100 do for y=0,100 do add(x,y) end end
          timer={stop=function() return 2 end}; step(1)
          stream:remove(tile); tile.dropped=true
          local replacement={}; add(0,0,nil,replacement)
          timer={stop=function() return 0 end}
          step(3000)
          assert(stream.count.grass==1 and stream.cellsLive==1)
        ''')

    def test_cell_rebuilt_when_its_tufts_change(self):
        lua = self.make()
        lua.execute('''
          add(1,1); step(10); assert(made==1 and stream.count.grass==1)
          local other={}; add(2,2,nil,other); step(10)
          assert(made==2 and removed==1 and stream.count.grass==2)
          stream:remove(other); step(10)
          assert(made==3 and removed==2 and stream.count.grass==1)
        ''')

    def test_presets_monotonic_and_invalid_saved_settings(self):
        lua = self.make()
        lua.execute('''
          local prev=quality.preset(0)
          for q=1,100 do
            local t=quality.preset(q)
            for _,k in ipairs({'nearM','farM','maxTrees','maxFarTrees','grassM','rockM','grassBudget','rockBudget'}) do
              assert(t[k]>=prev[k],k)
            end
            prev=t
          end
          assert(quality.name(0)=='Potato' and quality.name(100)=='OASIS')
          local t=quality.clamp({grassM=0/0,rockBudget=math.huge,maxTrees=10,maxFarTrees=900,nearM=4000,farM=800})
          assert(t.grassM==100 and t.rockBudget==700 and t.maxFarTrees==10 and t.farM==4000)
          local a,b=quality.preset(50,0),quality.preset(50,100)
          assert(a.maxTrees==b.maxTrees and a.grassM<b.grassM)
        ''')

    def world(self):
        lua = self.make()
        lua.globals().collision = lua.execute((ROOT / 'collision.lua').read_text(encoding='utf-8'))
        lua.globals().fifo = lua.execute((ROOT / 'fifo.lua').read_text(encoding='utf-8'))
        lua.execute('''
          ui_imgui = setmetatable({ArrayChar=function() return {} end}, {__index=function() return function() end end})
          native={setTune=quality.clamp,unload=function() end}
          require=function(n)
            if n=='ge/extensions/e2r/quality' then return quality end
            if n=='ge/extensions/e2r/detail' then return detail end
            if n=='ge/extensions/e2r/collision' then return collision end
            if n=='ge/extensions/e2r/fifo' then return fifo end
            if n=='ge/extensions/e2r/native' then return native end
            return {}
          end
          hptimer=function() return {stop=function() return 0 end} end
          scenetree={findObject=function() end}
          createObject=function() return {registerObject=function() end} end
          jsonReadFile=function() return {lang='en', unrelated='keep'} end
          jsonWriteFile=function(_,cfg) saved=cfg end
          function up(fn,name)
            for i=1,100 do local n,v=debug.getupvalue(fn,i); if n==name then return v end end
            error(name)
          end
        ''')
        lua.globals().world = lua.execute((ROOT / 'world.lua').read_text(encoding='utf8'))
        lua.execute("state=up(world.tick,'S')")
        return lua

    def forest(self):
        """world.lua's Forest commit with a fake Forest: two crown kinds, calls recorded."""
        lua = self.world()
        lua.execute('''
          spawnForest=up(up(world.tick,'stepQueue'),'spawnItem')
          spawnForest=up(spawnForest,'spawnForestItem')
          commit=up(world.onUpdate,'forestCommit')
          retire=up(up(world.tick,'updateTiles'),'retireForest')
          calls={adds={}, removes={}, keepers=0}
          local kinds={}
          local function kindOf(shape)
            kinds[shape]=kinds[shape] or {getName=function() return 'kind:'..shape end, shape=shape}
            return kinds[shape]
          end
          local items={}
          data={
            createNewItem=function(_, kind, m, scale)
              local pos, key = {x=m.pos.x,y=m.pos.y,z=m.pos.z}, #items+1
              local item={getData=function() return kind end, kind=kind.shape,
                getPosition=function() return pos end,getKey=function() return key end}
              -- a kind's keeper crown, far off the world (world.lua M.commitKind, LIMIT.forestKeep)
              if pos.x >= 1e6 then calls.keepers=calls.keepers+1; return item end
              items[#items+1]=item; calls.adds[#calls.adds+1]=kind.shape; return item
            end,
            removeItem=function(_, item) calls.removes[#calls.removes+1]=item.kind end,
            getItemsBox=function() local out={}; for _,it in ipairs(items) do out[#out+1]=it end; return out end,
          }
          local forest={getData=function() return data end, getID=function() return 7 end}
          scenetree={findObject=function(name) if name=='e2rForest' then return forest end end,
            findObjectById=function() return forest end}
          MatrixF=function() return {setFromEuler=function() end, setPosition=function(self,p) self.pos=p end} end
          vec3=function(x,y,z) return {x=x or 0,y=y or 0,z=z or 0} end
          Box3F=function() return {} end
          local plantData=up(spawnForest,'plantDataFor')
          for _,shape in ipairs({'/trees/a.dae','/trees/b.dae'}) do
            local k=kindOf(shape); up(plantData,'plantData')[shape]=k; up(plantData,'plantShape')[k:getName()]=shape
          end
          state.stream={tile=500}
          tile={i=0,j=0}
          function plant(shape,n) for k=1,n do assert(spawnForest({shape=shape,pos={k,k,0},rot={0,0,0,1}},tile)) end end
          function run(seconds) for f=1,math.floor(seconds*60) do state.now=(state.now or 0)+1/60; commit() end end
        ''')
        return lua

    def test_forest_commit_takes_kinds_while_few_crowns_stand_in_them(self):
        """The engine's work for a commit grows with the crowns of every kind it touched."""
        lua = self.forest()
        lua.execute('''
          plant('/trees/a.dae',150); plant('/trees/b.dae',100)
          assert(#calls.adds==0, 'nothing reaches the Forest outside a commit')
          state.now=10; commit()
          -- a kind with no crown standing goes alone (its first crowns cost the engine 30-100 ms),
          -- and gets a keeper that keeps it warm
          assert(#calls.adds==150 and calls.keepers==1, 'a cold kind commits alone: '..#calls.adds)
          state.now=10.05; commit(); assert(#calls.adds==150, 'commits are spaced')
          state.now=10.15; commit(); assert(#calls.adds==250 and calls.keepers==2, 'then the other cold kind')
          -- warm kinds share a commit
          plant('/trees/a.dae',10); plant('/trees/b.dae',10)
          state.now=state.now+2; commit()
          assert(#calls.adds==270, 'two warm kinds share a commit: '..#calls.adds)
          plant('/trees/a.dae',10); run(0.5)
          assert(#calls.adds==270, 'a kind waits its interval')
          run(1.5); assert(#calls.adds==280)
          -- kinds holding many crowns go one at a time, the oldest first, commits spaced
          up(commit,'LIMIT').forestLive=200
          plant('/trees/a.dae',5); plant('/trees/b.dae',5)
          state.now=state.now+2; commit()
          assert(#calls.adds==285 and calls.adds[285]=='/trees/a.dae', #calls.adds)
          state.now=state.now+.05; commit(); assert(#calls.adds==285, 'commits are spaced')
          state.now=state.now+.1; commit(); assert(#calls.adds==290 and calls.adds[290]=='/trees/b.dae')
          -- a joining kind gets what is left of forestJoinCalls
          local L=up(commit,'LIMIT'); L.forestLive=6000
          plant('/trees/a.dae',350); plant('/trees/b.dae',300)
          state.now=state.now+2; commit()
          assert(#calls.adds==290+400, 'the first kind 350, the second the 50 left of 400: '..#calls.adds)
          assert(calls.keepers==2, 'one keeper a kind')
        ''')

    def test_retired_tile_skips_pending_crowns_and_removes_by_box(self):
        lua = self.forest()
        lua.execute('''
          plant('/trees/a.dae',5); plant('/trees/b.dae',3)
          state.now=10; run(3)
          assert(#calls.adds==8 and tile.forestId)
          plant('/trees/a.dae',4)
          retire(tile)
          run(4)
          assert(#calls.adds==8, 'crowns queued before the retire are not planted')
          assert(#calls.removes==8, 'every planted crown found by the rectangle')
          local a,b=0,0
          for _,k in ipairs(calls.removes) do if k=='/trees/a.dae' then a=a+1 else b=b+1 end end
          assert(a==5 and b==3)
        ''')

    def test_new_material_pairs_per_frame_are_capped_while_driving(self):
        lua = self.world()
        lua.execute('''
          local step=up(world.tick,'stepQueue')
          made=0
          createObject=function() return {obj={}, registerObject=function() end, getID=function() return made end,
            createMesh=function() made=made+1 end, setPosition=function() end} end
          vec3=function(x,y,z) return {x,y,z} end
          local group={addObject=function() end}
          local tile={group=group, decor=group, sceneGroup=group, left=9, roadLeft=9}
          for k=1,4 do
            state.queue[#state.queue+1]={tile=tile, key='0_0', item={kind='proc', name='p'..k, pos={0,0,0},
              meshes={{material='a'},{material='b'}}}}
          end
          state.state='driving'; state.now=1; state.pairsFrame=0
          step()
          -- 3 pairs allowed: the first piece (2), then one more is started (4); the rest wait
          assert(made==2 and #state.queue==2, made)
          state.pairsFrame=0; step()
          assert(made==4 and #state.queue==0)
        ''')

    def test_editor_objects_keep_full_transform_and_bypass_detail_and_forest(self):
        lua = self.world()
        lua.execute('''
          local queue=up(up(up(world.tick,'updateTiles'),'startScene'),'queueItems')
          local spawn=up(up(world.tick,'stepQueue'),'spawnItem')
          local added, scale, pose
          vec3=function(x,y,z) return {x,y,z} end
          createObject=function(kind)
            assert(kind=='TSStatic')
            return {setField=function() end, registerObject=function() end,
              setPosRot=function(_,...) pose={...} end,
              setScale=function(_,s) scale=s end, getID=function() return 77 end}
          end
          local group={addObject=function(_,obj) added=obj end}
          local it={kind='static',editorObject=true,shape='/3d_grass/a.dae',
            pos={1,2,3},rot={.1,.2,.3,.9},scale={2,3,4},name='editor'}
          local tile={}
          assert(queue({it},tile,'0_0','scene')==1)
          assert(state.queue[1].item==it, 'editor item must bypass detail and forest batching')
          assert(spawn(it,group,function() end,tile,'scene')==77 and added)
          assert(scale[1]==2 and scale[2]==3 and scale[3]==4)
          assert(pose[1]==1 and pose[3]==3 and pose[4]==.1 and pose[7]==.9)
        ''')

    def test_editor_object_is_drawn_once_and_never_from_a_stale_record(self):
        lua = self.world()
        lua.execute('''
          local spawn=up(up(world.tick,'stepQueue'),'spawnItem')
          local made=0
          vec3=function(x,y,z) return {x,y,z} end
          createObject=function()
            made=made+1
            return {setField=function() end, registerObject=function() end, setPosRot=function() end,
              setScale=function() end, getID=function() return made end}
          end
          local group={addObject=function() end}
          local function item() return {kind='static',editorObject=true,shape='/a.dae',pos={1,2,3},
            rot={0,0,0,1},scale={1,1,1},name='earthng_obj_x',editorId='x',editorRev=2} end
          current=2
          native.editorObjectCurrent=function(id, rev) return id=='x' and rev==current end
          local standing={getGroup=function() return {getName=function() return 'E2R_editor' end} end,
            setName=function(self, n) self.name=n end}
          scenetree.findObject=function(name) if name=='earthng_obj_x' then return standing end end
          spawn(item(),group,function() end,{},'scene')
          assert(made==0, 'the editor copy is standing: no second object')
          local buried={getGroup=function() return {getName=function() return '' end} end,
            setName=function(self, n) self.name=n end}
          scenetree.findObject=function(name) if name=='earthng_obj_x' then return buried end end
          spawn(item(),group,function() end,{},'scene')
          assert(made==1 and buried.name=='', 'a leaving tile gives the name up')
          scenetree.findObject=function() end
          current=3
          spawn(item(),group,function() end,{},'scene')
          assert(made==1, 'built before the save moved it: dropped')
        ''')

    def test_batching_crowns_into_forest_jobs_rocks_stay_static(self):
        lua = self.world()
        lua.execute('''
          local queue=up(up(up(world.tick,'updateTiles'),'startScene'),'queueItems')
          local items={}
          for i=1,4800 do items[#items+1]={kind='static',shape='/3d_grass/a.dae',pos={i,0,0}} end
          for i=1,2304 do items[#items+1]={kind='static',shape='/trees/a.dae',pos={i,0,0}} end
          for i=1,96 do items[#items+1]={kind='static',shape='/art/shapes/rocks/a.dae',pos={i,0,0}} end
          local owner={}
          -- 2304 crowns in 18 Forest batches of 128; grass and rocks go to the cell streamer
          assert(queue(items,owner,'0_0','scene')==18)
          assert(#state.queue==18 and #owner.detailCells>0)
          local crowns, rocks=0, 0
          for _,job in ipairs(state.queue) do
            assert(job.scene)
            if job.item.kind=='plants' then crowns=crowns+#job.item.items else rocks=rocks+1 end
          end
          assert(crowns==2304 and rocks==0)
        ''')

    def test_quality_change_preserves_roads_and_unrelated_settings(self):
        lua = self.world()
        lua.execute('''
          local apply=up(world.optionsBind,'applyTune')
          local roadGroup={sentinel=true}
          local tile={group=roadGroup,roadComplete=true,roadLeft=0,left=42,collided=true,sceneStarted=true}
          state.tiles={['0_0']=tile}; state.tune=quality.preset(100)
          state.queue={{tile=tile,item={kind='proc'}},{tile=tile,item={kind='plants'},scene=true}}
          apply()
          assert(state.tiles['0_0']==tile and tile.group==roadGroup and tile.collided and tile.roadComplete)
          assert(not tile.dropped and not tile.sceneStarted and tile.refreshScene)
          assert(#state.queue==1 and not state.queue[1].scene)
          assert(saved.unrelated=='keep' and saved.tune.quality==100)
        ''')

    def test_replaced_far_ground_is_hidden_before_grave_queue_deletes_it(self):
        lua = self.world()
        lua.execute('''
          local L=up(up(world.tick,'updateTiles'),'LIMIT')
          local ground={getClassName=function() return 'ProceduralMesh' end,
            setHidden=function(self, value) self.hidden=value end}
          local other={getClassName=function() return 'TSStatic' end,
            setHidden=function(self, value) self.hidden=value end}
          local group={getCount=function() return 2 end,
            getObject=function(_, i) return i==0 and ground or other end}
          L.hideFarGround({group=group})
          assert(ground.hidden==true and other.hidden==nil)
          -- a far tile from the workers: hidden by the ids it spawned, whatever their class
          local shape={setHidden=function(self, value) self.hidden=value end}
          local find=scenetree.findObjectById
          scenetree.findObjectById=function(id) return id==7 and shape or nil end
          local tile={group=group}
          L.ownMesh(tile, 'ground', 7)
          L.hideFarGround(tile)
          scenetree.findObjectById=find
          assert(shape.hidden==true)
        ''')

    def test_walkers_wait_out_a_shape_frame_with_their_time_carried(self):
        # (out/perf p47-user-s: shape frames of 33-36 ms carried 1-6 ms of the walkers' own work)
        lua = self.world()
        lua.execute('''
          local function put(fn, name, v)
            for i=1,200 do
              local n=debug.getupvalue(fn,i)
              if not n then break end
              if n==name then debug.setupvalue(fn,i,v); return end
            end
            error(name)
          end
          put(world.walkersStep, 'focus', function() return {x=0,y=0,z=0} end)
          steps, draws, hits = {}, 0, 0
          world.walkSim = {step=function(W, dt) steps[#steps+1]=dt end, draw=function() draws=draws+1; return 0 end,
            counts=function() return 0, 0, 0 end, sync=function() end}
          world.pedHit = {gameHitters=function() return {} end, step=function() hits=hits+1 end,
            activeCount=function() return 0 end}
          world.batchStats = function() end
          local clock = {stopAndReset=function() return 0 end, stop=function() return 0 end}
          state.walk = {W={target=0, list={}, stats={}}, V={}, P={pool={}, size=0, stats={}}, timer=clock}
          state.dtSim, state.now = .02, 10
          local function frame(busy)
            state.frameDid = busy and {shape=1} or {}
            world.walkersStep()
          end
          -- static shape files: every shape frame is a heavy one
          E2R_DYNAMIC = false
          frame(true); frame(true)
          assert(#steps == 0 and draws == 0 and hits == 2, 'the walkers wait, the hits are looked at')
          frame(false)
          assert(#steps == 1 and math.abs(steps[1] - .06) < 1e-9 and draws == 1, 'the time waited is walked')
          for _ = 1, 4 do frame(true) end
          assert(#steps == 2 and math.abs(steps[2] - .08) < 1e-9, 'no more than LIMIT.walkSkips frames in a row')
          -- dynamic ones (the default): only past LIMIT.shapeHeavyMs of calls in the frame's bundle
          E2R_DYNAMIC = nil
          state.frameNo = 5; state.bundle = {frame=5, n=1, ms=2}
          frame(true)
          assert(#steps == 3 and math.abs(steps[3] - .02) < 1e-9, 'a light dynamic shape frame: the walkers walk')
          state.bundle = {frame=5, n=2, ms=6}
          frame(true)
          assert(#steps == 3, 'a heavy dynamic one: they wait')
        ''')

    def test_horizon_blocks_go_in_a_few_a_frame(self):
        # (out/perf p49-user-s: 428 of 1500 shape frames were one horizon block each)
        lua = self.world()
        lua.execute('''
          local L=up(up(world.tick,'updateTiles'),'LIMIT')
          local turn=L.farTurn
          local spawned={}
          for i=1,100 do
            local n=debug.getupvalue(turn,i)
            if not n then break end
            if n=='spawnItem' then
              debug.setupvalue(turn,i,function(it)
                spawned[#spawned+1]=it.name
                local B=state.bundle
                if not B or B.frame~=state.frameNo then B={frame=state.frameNo,n=0,ms=0}; state.bundle=B end
                B.n, B.ms = B.n+1, B.ms+L.callMs(it)
              end)
            elseif n=='pairsLeft' then debug.setupvalue(turn,i,function() return 9 end)
            elseif n=='focus' then debug.setupvalue(turn,i,function() return nil end) end
          end
          state.poolStarted=true; state.state='driving'; state.now=50; state.frameNo=10; state.shapeWait=0
          local block={left=9,shapesLeft=9}
          local function job(name,at) return {horizon=true,key='h',tile=block,at=at,item={kind='shape',name=name,mats={'h'},triangles=300}} end
          -- two fresh blocks: no frame of their own
          state.queue={job('a',49), job('b',50)}
          assert(not turn() and #spawned==0, table.concat(spawned,','))
          -- the oldest waited 5 s: both go in
          state.now=55; state.frameNo=11; state.farShapeAt=nil
          assert(turn() and #spawned==2, table.concat(spawned,','))
          -- four fresh ones: a batch of three
          spawned={}; state.now=60; state.frameNo=12; state.farShapeAt=nil
          state.queue={job('c',60), job('d',60), job('e',60), job('f',60)}
          assert(turn() and #spawned==3 and #state.queue==1, table.concat(spawned,','))
          -- a far file opens the frame: blocks ride along as the bundle allows, fresh or not
          spawned={}; state.now=61; state.frameNo=13; state.farShapeAt=nil
          state.queue={job('g',61), {far=true,key='1_1',tile={left=9,shapesLeft=9},item={kind='shape',name='ground',mats={'a','b'},triangles=1000}}}
          assert(turn() and spawned[1]=='ground' and spawned[2]=='g' and #spawned==2, table.concat(spawned,','))
        ''')

    def test_queue_work_that_can_wait_skips_a_shape_frame_three_times_at_most(self):
        # (out/perf p48-user-s: the graves, the detail stream and the grass held 2.7-4 ms of a shape frame)
        lua = self.world()
        lua.execute('''
          local L=up(up(world.tick,'updateTiles'),'LIMIT')
          state.busySkips=nil
          local function ask(did) state.frameDid=did; return L.busy('graves') end
          -- static shape files: every shape frame is a heavy one
          E2R_DYNAMIC=false
          assert(ask({}) == false, 'a calm frame does its work')
          assert(ask({shape=1}) and ask({shape=1}) and ask({collision=1}), 'a shape or a rebuild: it waits')
          assert(ask({shape=1}) == false, 'not more than walkSkips frames in a row')
          assert(ask({shape=1}) == true, 'the count starts again after a frame that did it')
          state.frameDid={shape=1}
          assert(L.busy('detail') == true, 'each kind counts its own')
          local r=world.dbg().result.busySkipped
          assert(r.graves == 4 and r.detail == 1)
          -- dynamic ones (the default): only past LIMIT.shapeHeavyMs of calls; a rebuild always
          E2R_DYNAMIC=nil
          state.busySkips=nil; state.frameNo=7; state.bundle={frame=7, n=1, ms=2}
          assert(ask({shape=1}) == false, 'a light dynamic shape frame does its work')
          state.bundle.ms=6
          assert(ask({shape=1}) == true, 'a heavy dynamic one waits')
          state.bundle=nil
          assert(ask({collision=1}) == true, 'a rebuild waits with dynamic files too')
        ''')

    def test_far_turn_takes_more_far_files_while_the_bundle_fits(self):
        lua = self.world()
        lua.execute('''
          local L=up(up(world.tick,'updateTiles'),'LIMIT')
          local turn=L.farTurn
          local spawned={}
          for i=1,100 do
            local n=debug.getupvalue(turn,i)
            if not n then break end
            if n=='spawnItem' then
              debug.setupvalue(turn,i,function(it)
                spawned[#spawned+1]=it.name
                local B=state.bundle
                if not B or B.frame~=state.frameNo then B={frame=state.frameNo,n=0,ms=0}; state.bundle=B end
                B.n, B.ms = B.n+1, B.ms+L.callMs(it)
              end)
            elseif n=='pairsLeft' then debug.setupvalue(turn,i,function() return 9 end)
            elseif n=='focus' then debug.setupvalue(turn,i,function() return nil end) end
          end
          state.poolStarted=true; state.state='driving'; state.now=5; state.frameNo=40; state.shapeWait=0
          local far={left=9,shapesLeft=9}
          local function job(name,mats,kind) local m={} for k=1,mats do m[k]='m'..k end
            return {far=true,key='1_1',tile=far,item={kind=kind or 'shape',name=name,mats=m,triangles=1000}} end
          local function fill()
            -- a near job first, then far ground (5 materials), its cards (1), a far forest item, a heavy far file
            state.queue={{tile={},key='0_0',item={kind='shape',name='near',mats={'a'}}},
              job('ground',5), job('cards',1), job('trees',1,'forest'), job('heavy',8), job('cards2',1)}
          end
          -- static shape files
          E2R_DYNAMIC=false
          fill()
          assert(turn())
          -- ground 7.4 ms + cards 2.65 fit the bundle's 11 ms; the heavy file waits, so does the near one
          assert(#spawned==2 and spawned[1]=='ground' and spawned[2]=='cards', table.concat(spawned,','))
          assert(#state.queue==4 and state.queue[1].item.name=='near' and state.queue[3].item.name=='heavy')
          assert(far.left==7 and far.shapesLeft==7)
          -- off: one a turn
          E2R_FARMORE=false
          state.frameNo=41; state.now=6; state.farShapeAt=nil
          state.queue={job('a',1), job('b',1)}; spawned={}
          assert(turn() and #spawned==1)
          E2R_FARMORE=nil
          -- dynamic ones (the default): ground 1.9 + cards 1.42 + heavy 2.26 + cards2 1.42 fit
          -- shapeBundleDyn's 8 ms (6 ms until 1.12, cards2 did not); a second heavy file would not
          E2R_DYNAMIC=nil
          state.frameNo=42; state.now=7; state.farShapeAt=nil; far.left, far.shapesLeft = 9, 9; spawned={}
          fill()
          state.queue[#state.queue+1]=job('heavy2',8)
          assert(turn() and table.concat(spawned,',')=='ground,cards,heavy,cards2', table.concat(spawned,','))
          assert(#state.queue==3 and state.queue[1].item.name=='near' and state.queue[3].item.name=='heavy2')
        ''')

    def test_throttled_spawn_can_offer_its_open_gate_to_detail(self):
        lua = self.world()
        lua.execute('''
          local L=up(up(world.tick,'updateTiles'),'LIMIT')
          state.now=10; state.burstAt=10; state.queue={}; state.status={stream={wanted={}}}
          local gate={yielded=0,yield=function(self) self.yielded=self.yielded+1 end}
          assert(not L.allowSpawn(gate,true) and gate.yielded==0, 'detail can use this slot')
          assert(not L.allowSpawn(gate) and gate.yielded==1, 'unused slot is still yielded')
        ''')

    def test_early_grass_is_prioritised_and_replaced_without_duplicates(self):
        lua = self.world()
        lua.execute('''
          local L=up(up(world.tick,'updateTiles'),'LIMIT')
          state.stream={tile=500}
          local versions={near=1,far=1}; local pending={near=true,far=true}; local taken={}
          native.grassChunkState=function(key) return versions[key], pending[key] end
          native.takeGrassChunk=function(key)
            pending[key]=false; taken[#taken+1]=key
            local x=key=='near' and 1 or 501
            return {items={{kind='static',shape='/3d_grass/a.dae',pos={x,1,0}}},stockMaterials={}}
          end
          local tiles={near={i=0,j=0,decor={}},far={i=1,j=0,decor={}}}
          L.ingestGrassChunks(tiles,{x=0,y=0})
          assert(#taken==1 and taken[1]=='near')
          local old=tiles.near.grassEarlyOwner
          assert(old and #old.detailCells==1)
          L.ingestGrassChunks(tiles,{x=0,y=0})
          assert(#taken==2 and taken[2]=='far')
          versions.near=2; pending.near=true
          L.ingestGrassChunks(tiles,{x=0,y=0})
          assert(old.dropped and old.detailCells==nil)
          assert(tiles.near.grassEarlyOwner~=old and #tiles.near.grassEarlyOwner.detailCells==1)
        ''')


if __name__ == '__main__':
    unittest.main()
