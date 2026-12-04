-- A tile built off the game thread. Runs only inside a worker VM: the Lua of a small hidden vehicle
-- (workers.lua spawns a pool of them). The engine runs every vehicle's Lua on its own thread beside
-- the frame, so N workers build N tiles at once while GE Lua only hands out jobs and loads results
-- (research/fast-tiles: 8 VMs at 16 ms of Lua each a frame cost the frame ~2 ms).
--
-- A worker builds with the game's own code: it reads the pack's cell blocks through the VFS and
-- decodes them with cellformat.lua as native.lua does, calls generator.build with the options
-- native.lua made for the tile, packs each layer's meshes into compiled shapes (tileshapes.lua)
-- and writes them and the rest of the layer (bridge_codec) to files GE Lua loads.
--
-- GE Lua drives it with queued commands: job(args), tick(ms) every frame, cancel(id). A tick
-- resumes the build for about `ms`: the frame waits for a vehicle's Lua, so a slice stays under
-- the frame's own length. Answers go back by obj:queueGameEngineLua(<notify>(worker, id, ...)).
--
-- A tile is built in stages, and the worker is free between them (24.11). A job with args.park
-- stops once its scene is out: it says "parked" and waits, its build suspended in this VM (what
-- it holds beyond the VM's cell cache is a few MB), until go(id) asks for the rest, the grass
-- layer. Meanwhile the worker takes other jobs. Before, a worker went on to the grass of a tile
-- 800 m from the car, a third of the tile's time, while a road the car was driving towards
-- waited for a worker; and when the game gave the grass up, the whole job was thrown away and
-- the tile built again later for its grass alone. The worker runs one job at a time: a new job
-- first, then a parked one that has been told to go. It says "free" with the count of the
-- commands it has taken when it has nothing to run, so GE Lua knows whether that answer is
-- older than the last command it sent.
local M = {}
local clock = os.clock   -- a vehicle VM has no hptimer; os.clock is the wall clock on Windows
-- (4.12) The JIT's room in this VM, for an A/B (GC_TUNE.jit, a list for jit.opt.start; none: the
-- game's). Every vehicle's Lua starts with maxtrace=2000 and maxmcode=4000 KB (lua/vehicle/main.lua),
-- and a worker running the generator filled that 83 times in a 150 s drive at 69 m/s
-- (out/night/n13-prof, PROF.flushes), each time throwing all its machine code away. With 8000 and
-- 32 MB (n14-jit) it never did and the JIT compiler's share fell 6.2 -> 1.9 %, but the collector's rose
-- 4.9 -> 18.9 % (the live traces' IR and snapshots are in this VM's heap, and every cycle walks them)
-- and fewer tiles were done (350 -> 229): the flush is what bounds them. Fewer aborted traces instead.
-- hotloop=112 (a loop twice as hot before it is traced): ~8 % fewer traces offline, the same time;
-- in game (nyc20 at 69 m/s, 3 runs each, out/night n36-n42) 316 against 322 ms a job, within the
-- runs' spread (307-340), so it is not set. hotexit above 255 stops side traces altogether (a
-- snapshot's exit count is 8 bits): a city tile took 2.2 times as long.
M.JIT = nil
local function jitRoom(list)
  if jit and jit.opt and type(list) == 'table' and #list > 0 then pcall(jit.opt.start, unpack(list)) end
end
jitRoom(M.JIT)

-- A vehicle VM has a fifth of GE Lua's trace cache (maxtrace 2000, maxmcode 4000: the game's
-- lua/vehicle/main.lua). That is enough for the generator: a Kyiv tile takes the same 850-910 ms
-- with these limits, GE Lua's and larger ones, against 3.3 s with LuaJIT's defaults
-- (research/fast-tiles/tile_to_shapes.py --jit). So the limits are left as the game set them.

if rawget(_G, 'hptimer') == nil then
  rawset(_G, 'hptimer', function()
    local t0 = clock()
    return {stop = function() return (clock() - t0) * 1000 end,
      stopAndReset = function() local now = clock(); local ms = (now - t0) * 1000; t0 = now; return ms end}
  end)
end

-- the mod's modules by the names GE Lua requires them (lua/ge is not on a vehicle VM's path)
local function searcher(name)
  if type(name) ~= 'string' or name:sub(1, 18) ~= 'ge/extensions/e2r/' then return nil end
  local chunk, err = loadfile('/lua/' .. name .. '.lua')
  return chunk or ('\n\t' .. tostring(err))
end
do
  local loaders = package.loaders or package.searchers
  local have = false
  for _, f in ipairs(loaders) do if f == M.searcher then have = true end end
  if not have then table.insert(loaders, 2, searcher) end
  M.searcher = searcher
end

local cellformat, generator, shapes, codec
local function modules()
  if generator then return end
  codec = require('ge/extensions/e2r/bridge_codec')
  cellformat = require('ge/extensions/e2r/cellformat')
  shapes = require('ge/extensions/e2r/tileshapes')
  generator = require('ge/extensions/e2r/generator')
end

local regions = {}
local blocks, blockClock, grids = {}, 0, {}
local function keyOf(i, j) return string.format('%d_%d', i, j) end
local function blocksOf(d)
  local b = type(d) == 'table' and d.blockCells
  return type(b) == 'number' and b >= 1 and b or cellformat.BLOCK
end
local function ownCell(d, i, j)
  local b = blocksOf(d)
  local block = d.blocks[keyOf(math.floor(i / b), math.floor(j / b))]
  return block ~= nil and cellformat.present(block.mask, i % b + (j % b) * b)
end
local function evict(cache, limit)
  local n, oldest, oldestKey = 0, nil, nil
  for k, v in pairs(cache) do
    n = n + 1
    if not oldest or v.used < oldest then oldest, oldestKey = v.used, k end
  end
  if n > limit and oldestKey then cache[oldestKey] = nil end
end

local function region(manifest)
  local d = regions[manifest]
  if d then return d end
  d = jsonReadFile(manifest)
  if type(d) ~= 'table' or type(d.blocks) ~= 'table' then error('e2r worker: region manifest: ' .. tostring(manifest)) end
  regions[manifest] = d
  return d
end

-- (read in parts under 128 KB: LuaJIT takes a bigger block straight from the system and gives it
-- back at its sweep, ~0.55 ms a MB in the game, a part at a time in one collector step)
local READ_PART = 61440
local function readBytes(path, pause)
  local f = io.open(path, 'rb')
  if not f then error('e2r worker: cannot open ' .. tostring(path)) end
  local parts = {}
  while true do
    local s = f:read(READ_PART)
    if not s then break end
    parts[#parts + 1] = s
    if #s < READ_PART then break end
    if #parts % 4 == 0 then pause() end
  end
  f:close()
  return table.concat(parts)
end

local function loadBlock(block, pause)
  blockClock = blockClock + 1
  local hit = blocks[block.path]
  if hit then hit.used = blockClock; return hit end
  local data = readBytes(block.path, pause)
  pause()
  hit = {data = data, slots = cellformat.block(data), used = blockClock}
  blocks[block.path] = hit
  evict(blocks, 8)
  return hit
end

local function minimumHeight(heights, pause)
  local low = math.huge
  for i, h in ipairs(heights) do
    if h < low then low = h end
    if i % 8192 == 0 then pause() end
  end
  return low
end

-- native.lua loadCell for the region's own schemaVersion 2 cell (GE Lua sends only tiles whose
-- cells are all its own region's, none live or a neighbour's)
local function loadCell(d, key, i, j, keep, pause, lows)
  local b, s = blocksOf(d), d.cellSize
  local block = d.blocks[keyOf(math.floor(i / b), math.floor(j / b))]
  if block.memory then error('e2r worker: live block') end
  local loaded = loadBlock(block, pause)
  local range = loaded.slots[i % b + (j % b) * b]
  if not range then error('source block lacks cell: ' .. key) end
  blockClock = blockClock + 1
  local grid = grids[block.path .. '|' .. key]
  if grid then grid.used = blockClock else
    grid = {data = {}, used = blockClock}
    grids[block.path .. '|' .. key] = grid
    evict(grids, 16)
  end
  local cell = cellformat.cell(loaded.data, range[1], range[2], i * s, j * s,
    {i * s, j * s, (i + 1) * s, (j + 1) * s}, pause, keep, grid.data)
  if lows[key] == nil then lows[key] = minimumHeight(cell.terrain.heights, pause) end
  return cell
end

-- native.lua loadTerrain: a vista block needs the cell's elevation grid alone
local function loadTerrain(d, key, i, j, pause, lows)
  local b, s = blocksOf(d), d.cellSize
  local block = d.blocks[keyOf(math.floor(i / b), math.floor(j / b))]
  if block.memory then error('e2r worker: live block') end
  local loaded = loadBlock(block, pause)
  local range = loaded.slots[i % b + (j % b) * b]
  if not range then error('source block lacks cell: ' .. key) end
  local cell = cellformat.terrain(loaded.data, range[1], range[2], {i * s, j * s, (i + 1) * s, (j + 1) * s}, pause)
  if lows[key] == nil then lows[key] = cell.low end
  return cell
end

-- bytes: a string, or a list of them written one after another (tileshapes.lua)
-- (WRITE: the longest write of the VM since its last report, ms and the file's tail: a write is one
-- call the slice cannot pause in, and a new file in the user's temp may wait for a scanner)
local WRITE = {ms = 0, at = '', slow = {}}
-- pause (optional): between the pieces of a table of them. A write that waits on the disk ends the
-- slice and the rest of the file goes in the next ones: in system I/O episodes single writes took
-- 90-143 ms (out/perf p49-long-a, 'w' of the tells), each a frame of 100-150 ms waiting for the VM.
-- The times told are the VM's own (the frames between the pieces left out).
local function writeFile_(path, bytes, pause)
  local t = clock()
  local f = io.open(path, 'wb')
  if not f then error('e2r worker: cannot write ' .. tostring(path)) end
  local opened = clock()
  local wrote = 0
  if type(bytes) == 'table' then
    local n = #bytes
    for k, piece in ipairs(bytes) do
      local w0 = clock()
      f:write(piece)
      wrote = wrote + clock() - w0
      if pause and k < n then pause() end
    end
  else
    f:write(bytes)
    wrote = clock() - opened
  end
  local written = clock()
  f:close()
  local now = clock()
  local closed = now - written
  written = opened + wrote
  now = written + closed
  local ms = (now - t) * 1000
  -- (and where it waited: open, write, close; a scanner waits at the close of a new file)
  -- (a write over 40 ms told as it happened, with the wall clock: tick below)
  if ms > 40 and #WRITE.slow < 8 then
    WRITE.slow[#WRITE.slow + 1] = string.format('write %.3f %s ms=%.0f o%.0f w%.0f c%.0f', t,
      tostring(path):match('[^/_]+_[^/_]+$') or '', ms, (opened - t) * 1000, (written - opened) * 1000, (now - written) * 1000)
  end
  if ms > WRITE.ms then
    WRITE.ms = ms
    WRITE.at = string.format('%s o%.0f w%.0f c%.0f', tostring(path):match('[^/_]+_[^/_]+$') or '',
      (opened - t) * 1000, (written - opened) * 1000, (now - written) * 1000)
  end
end

local function say(job, fmt, ...)
  obj:queueGameEngineLua(string.format('%s(%d, %d, ' .. fmt .. ')', job.notify, job.worker, job.id, ...))
end

-- The collector of this VM. The engine runs a full collection in a Lua VM whose heap has grown by
-- a third since the last one (gc.lua found it in GE Lua, 12.11), and the frame waits for it as for
-- any Lua of a vehicle: the first drives with the pool had 12-14 frames of 100-200 ms spent
-- waiting for vehicles, with no worker slice over 54 ms (23.11). So the heap is kept from that
-- line: a held array raises it (the engine counts a third of the heap it found, array included),
-- and the garbage of a build is collected in steps inside the worker's own slices, a share of
-- each once the heap has grown, and to the end of a cycle after every tile.
-- (share 1, 28.11: the frame's slices are short since the adaptive slice of workers.lua, and at
-- .3 of one the collector fell behind the build: the engine's full collection came 41 times a
-- 150 s drive, 100-250 ms each, a heap fall of up to 120 MB between two ticks, out/perf p2-d1)
-- The VM's own collector stays stopped (GC.stop, 28.11): LuaJIT runs a step when an allocation
-- passes its threshold and books what went past it as debt, and a later step does not return
-- until the debt is paid. A pack's .cdae strings and the encoded parts are MB at a time, so the
-- first step after them swept tens of MB in one go: 40-98 ms in a frame, 10-73 MB freed (out/perf
-- p7-c gcWorstAt, most in the collect after a tile). Stopped, nothing books debt, and each of the
-- steps below is a step's own work.
-- stepmul (nil: LuaJIT's 200, GCSTEPSIZE/100 * stepmul units a step: up to five sweeps of 40
-- objects): one step after a tile freed 146 MB in 156 ms (out/perf p13 gcWorst), a freed MB costs
-- ~0.55 ms in the game whatever its blocks (probe-vmfree). At 10 (one sweep of 40 objects a step)
-- the longest step fell to 34 ms, but the collector fell behind the build: the engine's full
-- collection came 25 times a drive (1 at 200), heap falls of 33-141 MB and frames of 250-590 ms
-- waiting for the vehicles (out/perf p14-a). The big blocks are gone at their source instead: the
-- codec's and the block reads' pieces stay under 128 KB (bridge_codec.lua, readBytes).
-- The engine's own full collection of this VM comes when the heap reaches 4/3 of what its last
-- full collection left (gc.lua found it in GE Lua; our cycles do not move that point), and it
-- marks every live object at once: 100-200 ms frames waiting for the vehicles with a heap fall of
-- 1-8 MB (out/perf p27-vk-a 162.9 s, 199 ms: two workers at heaps of 281 and 369 MB, ~1 ms a live
-- MB). The held array lifts that point to 4/3 of itself; the nudge (gc.lua's touch-down for GE
-- Lua) lifts it further: an array of nudgeMB is held as well while the engine's first full
-- collection of the VM runs (it comes at once: the held array alone is far over 4/3 of a fresh
-- VM's heap) and is let go after nudgeHold seconds and nudgeLooks looks (ticks or idle peeks,
-- one a frame or one every workers.lua PEEK frames). The point stays at 4/3 of the heap with
-- both arrays, the heap falls by the nudge, and the room before the engine's collection is a
-- third of the live heap and the held array plus 4/3 of the nudge. Its free is one step of the
-- collector, ~0.5 ms a MB, in the landing where the VM is spawned.
-- And the engine steps this VM's collector itself, every frame (every worker's heap fell in the
-- same frames of the landing, out/perf p27-vk-a tl): a step restarts a stopped collector, which
-- then stepped inside the build's own allocations, debt and all. It is stopped again at the start
-- of every tick and look (gcLook).
local GC = {heldMB = 160, rise = 48 * 1024, share = 1, floor = nil, running = false, steps = 0, cycles = 0, worst = 0,
  worstAt = '', stop = true, stepmul = nil, dropSpare = true, nudgeMB = 224, nudgeHold = 2, nudgeLooks = 8,
  quiet = true, panic = 192 * 1024}
-- The quiet windows (GC.quiet): from the road's strips to its layer let go, from the scene's areas to
-- its layer let go. LuaJIT's mark is incremental but its end (the atomic phase) is one step: it
-- marks at once whatever was made during the cycle and is still live, and the meshes of a layer
-- being built are that (their vertices, faces and UVs are an FFI struct each in the game): single
-- steps of 20-46 ms freeing nothing came in pack-scene (out/perf p24-p27 gcWorstList), the frame
-- waiting for them. A cycle running when a window opens is ended first (the build waits, the
-- collector keeps its slices); none starts inside one unless the heap is `panic` over the floor
-- (the nudge leaves ~280 MB before the engine's own collection).
local QUIET_FROM, QUIET_TO = {strips = true, areas = true}, {trees = true}
local function gcStepRun(ms, where)
  local t = clock()
  local last = t
  repeat
    GC.steps = GC.steps + 1
    local kb = collectgarbage('count')
    local ended = collectgarbage('step', 0)
    -- the longest single step since the last report (the atomic phase, or one big table): the
    -- stage of the job it came in, the heap before it and what it freed (a sweep frees, a mark not)
    local now = clock()
    if now - last > GC.worst then
      GC.worst = now - last
      GC.worstAt = string.format('%s/%.0f/%.0f/%s', tostring(where), kb / 1024, (kb - collectgarbage('count')) / 1024,
        ended and 'end' or '')
    end
    last = now
    if ended then
      GC.running, GC.cycles = false, GC.cycles + 1
      GC.floor = collectgarbage('count')
      return true
    end
  until (now - t) * 1000 >= ms
  return false
end
local function gcStep(ms, where)
  local ended = gcStepRun(ms, where)
  if GC.stop then collectgarbage('stop') end
  return ended
end
-- (4.12) This VM's own profile, on test_world.py --workers '{"GC_TUNE": {"profile": 1}}': the traces
-- the JIT gave up, by place and reason number (lj_traceerr.h of LuaJIT 2.1: 1 a C function with no
-- stitching, 5 blacklisted, 7 NYI bytecode, 8/9 leaving/inner loop, 20 mixed sparse/dense table,
-- 30 spill slots, 34 register coalescing; the game's jit.vmdef does not load), and the flushes of
-- all its machine code, said with each job's "done" (workers.lua stats.prof). "profile": 2 adds
-- jit.profile's samples by the VM's state (N compiled, I interpreted, C a C function, G the
-- collector, J the JIT compiler) and by function; its timer thread crashed the game at the pool's
-- start in 4 runs of 6 with it in all eight vehicle VMs (n15-n17) and in a run with it in one
-- (n23-profone): not for use. Offline the
-- JIT compiles what the game's does not (an index into an FFI array, AGENTS.md).
local PROF = {on = false, states = {}, funcs = {}, aborts = {}, flushes = 0}
local function profStart(level)
  if PROF.on then return end
  PROF.on = true
  local okP, profile = pcall(require, 'jit.profile')
  if (tonumber(level) or 1) < 2 then okP = false end
  if okP and type(profile) == 'table' then
    profile.start('fi1', function(thread, samples, vmstate)
      -- (one a call: more than one is the time this VM stood between two ticks, which would go to
      -- the first function after it)
      PROF.states[vmstate] = (PROF.states[vmstate] or 0) + 1
      local f = profile.dumpstack(thread, 'F', 1)
      PROF.funcs[f] = (PROF.funcs[f] or 0) + 1
    end)
  else
    PROF.states.none = 1
  end
  local okU, util = pcall(require, 'jit.util')
  pcall(jit.attach, function(what, tr, func, pc, otr)
    if what == 'abort' then
      local info = okU and type(func) == 'function' and util.funcinfo(func, pc) or {}
      local key = tostring(info.loc or info.source or '?') .. '#' .. tostring(otr)
      PROF.aborts[key] = (PROF.aborts[key] or 0) + 1
    elseif what == 'flush' then
      PROF.flushes = PROF.flushes + 1
    end
  end, 'trace')
end
-- what was counted since the last "done", as a Lua table constructor (the top of each list)
local function profDump()
  if not PROF.on then return 'nil' end
  local function top(t, n)
    local list = {}
    for k, v in pairs(t) do list[#list + 1] = {k, v} end
    table.sort(list, function(a, b) return a[2] > b[2] end)
    local out = {}
    for k = 1, math.min(n, #list) do out[#out + 1] = string.format('[%q] = %d', tostring(list[k][1]), list[k][2]) end
    return '{' .. table.concat(out, ', ') .. '}'
  end
  local text = string.format('{states = %s, funcs = %s, aborts = %s, flushes = %d}', top(PROF.states, 8), top(PROF.funcs, 60),
    top(PROF.aborts, 30), PROF.flushes)
  PROF.states, PROF.funcs, PROF.aborts, PROF.flushes = {}, {}, {}, 0
  return text
end

-- the held array and the nudge (above), once a VM (and again for a new held size, tuneGC)
local function gcArm()
  if GC.held ~= nil then return end
  -- (an FFI array is one object to the collector: nothing to walk)
  local ffi = require('ffi')
  local ok, array = pcall(function() return ffi.new('uint8_t[?]', GC.heldMB * 1024 * 1024) end)
  GC.held = ok and array or false
  if GC.nudged == nil and (GC.nudgeMB or 0) > 0 then
    local okN, nudge = pcall(function() return ffi.new('uint8_t[?]', GC.nudgeMB * 1024 * 1024) end)
    GC.nudged = okN
    if okN then GC.nudge, GC.nudgeAt, GC.nudgeLeft = nudge, clock(), GC.nudgeLooks end
  end
  GC.floor = collectgarbage('count')
  if GC.stepmul then collectgarbage('setstepmul', GC.stepmul) end
  if GC.stop then collectgarbage('stop') end
end
local function gcPace(ms, where, job)
  if GC.held == nil then gcArm() end
  local kb = collectgarbage('count')
  -- (a cycle that has begun is taken to its end, window or not: left half done it kept GC.running
  -- up, and the next window's wait for it never ended)
  if not GC.running and GC.quiet and job and job.quiet and kb < (GC.floor or 0) + GC.panic then return end
  if GC.running or kb > (GC.floor or 0) + GC.rise then
    GC.running = true
    gcStep(ms * GC.share, where)
  end
end

-- The VM's timeline against GE Lua's (queuedAt: os.clock when GE Lua queued the tick; both states
-- read the same wall clock): how late a tick starts, how late it ends, and whether the heap fell
-- between two ticks (a collection outside the slice: the engine's own step of this VM).
-- bins: start <1, 3, 6, 10, 20, over ms; end <5, 10, 15, 20, 30, over ms
local TL = {start = {0, 0, 0, 0, 0, 0}, finish = {0, 0, 0, 0, 0, 0}, outsideKb = 0, outsideN = 0, lastKb = nil,
  bigN = 0, maxDropKb = 0, big = {}}
local function bin6(v, a, b, c, d, e)
  return v < a and 1 or (v < b and 2 or (v < c and 3 or (v < d and 4 or (v < e and 5 or 6))))
end

-- args: {id, worker, notify, manifest, i, j, size, options (native.lua's options without its
-- functions), roadEarly, sceneEarly, out (the path the files' names start with), shapes (false:
-- meshes stay tables)}
local function run(job, pause)
  modules()
  local args = job
  local t0 = clock()
  local d = region(args.manifest)
  local stageMs, last, lastStage = {}, clock(), 'cells'
  local size, s = args.size or d.tileSize, d.cellSize
  local x0, y0 = args.i * size, args.j * size
  local tileRect = {x0, y0, x0 + size, y0 + size}
  local cells, seen, lows = {}, {}, {}
  local function addCell(i, j)
    if not ownCell(d, i, j) then return end
    local cellKey = keyOf(i, j)
    if seen[cellKey] then return end
    seen[cellKey] = true
    cells[#cells + 1] = args.vista and loadTerrain(d, cellKey, i, j, pause, lows)
      or loadCell(d, cellKey, i, j, tileRect, pause, lows)
  end
  for i = math.floor(x0 / s), math.ceil((x0 + size) / s) - 1 do
    for j = math.floor(y0 / s), math.ceil((y0 + size) / s) - 1 do addCell(i, j) end
  end
  local pad = 40
  for i = math.floor((x0 - pad) / s), math.ceil((x0 + size + pad) / s) - 1 do
    for j = math.floor((y0 - pad) / s), math.ceil((y0 + size + pad) / s) - 1 do addCell(i, j) end
  end
  local function mark(stage)
    local now = clock()
    stageMs[lastStage] = (stageMs[lastStage] or 0) + (now - last) * 1000
    last, lastStage = now, stage
    job.where = stage
    -- a quiet window opens (GC.quiet): the cycle in hand ends first, the build waiting
    if GC.quiet and QUIET_FROM[stage] then
      if GC.running then
        -- (the window before this one may still be open: a landing tile and a far one have no
        -- roadReady, so nothing closed the road's at its end. gcPace steps no cycle inside a window
        -- under the panic line, and the wait for the cycle then never ended: the job and its worker
        -- were lost for good, the landing stood at 'Descent exceeded'. out/terrain d2-base, d3-base,
        -- hov-summit-base, 29.11)
        job.quiet = false
        job.where = 'gc-wait'
        while GC.running do coroutine.yield() end
        job.where = stage
      end
      job.quiet = true
    end
    if QUIET_TO[stage] then job.quiet = false end
  end
  mark('cells')
  local options = args.options or {}
  options.pause, options.mark = pause, mark
  -- the far view's colour maps a far or horizon tile is draped in, from their files (farmap.lua)
  if options.farMapData then
    options.farMap = require('ge/extensions/e2r/farmap').make(options.farMapData)
    options.farMapData = nil
  end
  local key = keyOf(args.i, args.j)
  local packMs, bytesOut, shapeCount, serial = 0, 0, 0, 0
  -- a layer's meshes into shapes, in place
  local function pack(manifest, layer)
    if args.shapes == false or type(manifest) ~= 'table' then return end
    manifest.key = key
    local t = clock()
    local was = job.where
    job.where = 'pack-' .. layer
    local stats = shapes.pack(manifest, layer,
      function(class) return string.format('%s_%s_%s.cdae', args.out, layer, class) end,
      function(path, bytes) return writeFile_(path, bytes, pause) end, pause)
    job.where = was
    packMs = packMs + (clock() - t) * 1000
    if stats then bytesOut, shapeCount = bytesOut + stats.bytes, shapeCount + stats.shapes end
  end
  local function send(kind, value)
    local t = clock()
    -- (the message as pieces of ~60 KB, written one after another: bridge_codec.lua)
    local pieces, size = codec.encodeParts(value, nil, pause)
    local encodeMs = (clock() - t) * 1000
    if encodeMs > (job.encodeMs or 0) then job.encodeMs = encodeMs end
    serial = serial + 1
    local path = string.format('%s_part%d.emc', args.out, serial)
    writeFile_(path, pieces, pause)
    pieces = nil
    packMs = packMs + (clock() - t) * 1000
    bytesOut = bytesOut + size
    say(job, '%q, %q, %d, %.1f', kind, path, size, (clock() - t0) * 1000)
  end
  -- A layer that went out is let go at once: the build keeps its manifest to its end (generator.lua
  -- returns it; with the layer early, nothing here takes it), and a build stopped after its scene
  -- (args.park) held the road's and the scene's proxies and statics, ~25 MB a parked tile in central
  -- Kyiv, marked at every full collection of this VM (research/perf/park_census.py).
  local function letGo(manifest)
    local items = type(manifest) == 'table' and manifest.items
    if type(items) == 'table' then for k = #items, 1, -1 do items[k] = nil end end
  end
  -- A stop the job passes when it has been told to go on as many times as it has stops behind it
  -- (M.go: the scheduler's word that the next layer is wanted). `after`: the stage it goes on in.
  local function stopHere(after)
    job.stops = (job.stops or 0) + 1
    if (job.goes or 0) < job.stops then
      mark('parked')
      job.where = 'parked'
      job.stop()
      mark(after)
    end
  end
  if args.roadEarly then
    options.roadReady = function(road, nav)
      pack(road, 'road')
      send('road', {road = road, nav = nav})
      letGo(road)
      job.quiet = false
      -- (args.parkRoad, 30.11: at speed the scene waits for its turn too. A near tile's job went on
      -- to its scene whatever the scheduler thought of it, and at 250 km/h, where no scene is on
      -- time, that was half of every job's work: r1-nyc-base, the scene's stages 71 s of 154.)
      if args.parkRoad and not options.groundReady then stopHere('scene-start') end
    end
    -- the land for the engine's terrain block (generator.lua VEG.groundGrid), right after the road
    -- and before the park: at speed the scene's turn may never come, and the land rode the grass
    -- layer before (2.12: the block's "transparent ground")
    if options.groundBlock then
      options.groundReady = function(grid)
        if grid then send('ground', {ground = grid}) end
        if args.parkRoad then stopHere('scene-start') end
      end
    end
    if args.sceneEarly then
      options.sceneReady = function(scene)
        pack(scene, 'scene')
        send('scene', {scene = scene})
        letGo(scene)
        job.quiet = false
        -- the rest (the grass layer) when it is asked for: the worker is free meanwhile
        if args.park then stopHere('grass-start') end
      end
    end
  end
  local road, scene, far, nav, grass = generator.build(cells, args.i, args.j, options)
  mark('done')
  job.doneAt = clock()
  -- (the tile's work after its build by part, wall ms with the frames between slices: out/perf
  -- p21-b had one slice of 890 ms from 'done' on, the frame waiting for it)
  local partAt, parts = clock(), {}
  local function part(name)
    local now = clock()
    parts[#parts + 1] = string.format('%s=%.0f', name, (now - partAt) * 1000)
    partAt = now
  end
  local final = {far = far, grass = grass, lows = lows}
  if not args.roadEarly then final.road, final.nav = road, nav; pack(road, 'road'); part('road') end
  if not (args.roadEarly and args.sceneEarly) or not grass then final.scene = scene; pack(scene, 'scene'); part('scene') end
  pack(far, options.horizon and 'horizon' or 'far')
  part('far')
  pack(grass, 'grass')
  part('grass')
  send('final', final)
  part('send')
  job.finalParts = table.concat(parts, ',')
  -- the tile is out: let go of it and finish a collector cycle before the next one starts
  local cellCount = #cells
  road, scene, far, nav, grass, final, cells, options = nil, nil, nil, nil, nil, nil, nil, nil
  job.options = nil
  -- (cdae.lua's spare tables go with the tile, and its collection frees them: GC.dropSpare)
  local cdaeLib = package.loaded['ge/extensions/e2r/cdae']
  if GC.dropSpare and cdaeLib and cdaeLib.dropSpare then cdaeLib.dropSpare() end
  job.where = 'collect'
  GC.running = true
  -- (the tile's own work after the build, and the collector's first step after it, apart)
  job.finalMs = (clock() - job.doneAt) * 1000
  while not gcStep(1, 'collect') do pause() end
  local writeMs, writeAt = WRITE.ms, WRITE.at
  WRITE.ms, WRITE.at = 0, ''
  -- (what stays live in this VM after the tile: the engine's own full collection of it comes when
  -- the heap has grown by a third, and in p21 the floor after our cycle reached 420 MB, 160 of it
  -- the held array, the falls freeing 8-20 MB: live data that grew)
  local blockMB, blockN, gridN = 0, 0, 0
  for _, hit in pairs(blocks) do blockMB, blockN = blockMB + #(hit.data or '') / 1048576, blockN + 1 end
  for _ in pairs(grids) do gridN = gridN + 1 end
  local cdaeMod = package.loaded['ge/extensions/e2r/cdae']
  local mem = string.format('floor=%.0f spare=%d blocks=%d/%.0f grids=%d', (GC.floor or 0) / 1024,
    cdaeMod and cdaeMod.spareCount and cdaeMod.spareCount() or -1, blockN, blockMB, gridN)
  -- the job's own ms by the stage a slice began in (job.stageBusy: the clock between two marks
  -- also counts the frames between slices, three to five times the work)
  local stages = {}
  for name, ms in pairs(job.stageBusy or stageMs) do stages[#stages + 1] = string.format('%s=%.0f', name, ms) end
  -- (ticks: how long this VM was held a tick, the build and the collector's share together, in
  -- frames of the tick's own slice: up to 1.5 of it, to 3, to 6, over 6; gcMs: the collector's)
  local h = job.ticks
  -- (the VM's timeline since its last report: TL above)
  local s, f = TL.start, TL.finish
  say(job, '"done", %q, %d, %.1f, {ms = %.1f, packMs = %.1f, shapes = %d, cells = %d, heapMB = %.0f, slices = %d, longest = %.1f, longestAt = %q, encodeMs = %.1f, over50 = %q, gcMs = %.1f, askedMs = %.1f, ticks = {%d, %d, %d, %d}, tlStart = {%d, %d, %d, %d, %d, %d}, tlEnd = {%d, %d, %d, %d, %d, %d}, outsideKb = %.0f, outsideN = %d, bigN = %d, maxDropKb = %.0f, big = %q, gcCycles = %d, floorMB = %.0f, gcWorst = %.1f, gcWorstAt = %q, finalMs = %.1f, finalParts = %q, writeMs = %.1f, writeAt = %q, mem = %q, prof = %s}',
    table.concat(stages, ' '), bytesOut, (clock() - t0) * 1000, job.busyMs, packMs, shapeCount, cellCount,
    collectgarbage('count') / 1024, job.slices, job.longest, tostring(job.longestAt), job.encodeMs or 0, table.concat(job.over, ' '),
    job.gcMs, job.askedMs, h[1], h[2], h[3], h[4], s[1], s[2], s[3], s[4], s[5], s[6], f[1], f[2], f[3], f[4], f[5], f[6],
    TL.outsideKb, TL.outsideN, TL.bigN, TL.maxDropKb, table.concat(TL.big, ' '), GC.cycles, (GC.floor or 0) / 1024, GC.worst * 1000, GC.worstAt, job.finalMs or 0,
    job.finalParts or '', writeMs, writeAt, mem, profDump())
  GC.worst, GC.worstAt = 0, ''
  for k = 1, 6 do s[k], f[k] = 0, 0 end
  TL.outsideKb, TL.outsideN, TL.bigN, TL.maxDropKb, TL.big = 0, 0, 0, 0, {}
end

-- The job being built, the new ones waiting for it to end or park, the parked ones by id, the
-- commands taken so far and the count the last "free" was said with.
local current
local queue, parked, seen, saidFree = {}, {}, 0, nil
local PARK = {}   -- a job's yield at the end of a stage
local who         -- {notify, worker}: where "free" is said (from the first job)
-- a slow slice or a heap fall said as it happens (workers.lua stats.tl, research/perf): 'what
-- wall rest', the wall clock at its start
local function tell(fmt, ...)
  if who then obj:queueGameEngineLua(string.format('%s(%d, 0, "tl", %q)', who.notify, who.worker, string.format(fmt, ...))) end
end

-- the next job to run: a new one, else a parked one that was told to go
local function nextJob()
  if #queue > 0 then return table.remove(queue, 1) end
  for id, job in pairs(parked) do
    if (job.goes or 0) >= (job.stops or 0) then
      parked[id] = nil
      return job
    end
  end
end

-- say "free" once there is nothing to run (GE Lua holds it against the commands it has sent)
local function settle()
  if not current then current = nextJob() end
  if not current and who and saidFree ~= seen then
    saidFree = seen
    local count = 0
    for _ in pairs(parked) do count = count + 1 end
    obj:queueGameEngineLua(string.format('%s(%d, 0, "free", %d, %d)', who.notify, who.worker, seen, count))
  end
end

-- A new job. It runs when the one in hand has ended or parked.
function M.job(args)
  seen = seen + 1
  local job = args
  who = who or {notify = job.notify, worker = job.worker}
  job.busyMs, job.slices, job.longest, job.over = 0, 0, 0, {}
  job.gcMs, job.askedMs, job.ticks = 0, 0, {0, 0, 0, 0}
  local deadline = 0
  local function pause()
    if clock() >= deadline then
      coroutine.yield()
    end
  end
  job.setDeadline = function(t) deadline = t end
  job.stop = function() coroutine.yield(PARK) end   -- (args.park is the job's own switch)
  job.co = coroutine.create(function() run(job, pause) end)
  queue[#queue + 1] = job
  settle()
end

-- The rest of a parked job is wanted (one that has not reached its stop yet will not make it).
function M.go(id)
  seen = seen + 1
  local job = parked[id]
  if job then
    job.goes = (job.goes or 0) + 1
  elseif current and current.id == id then
    current.goes = (current.goes or 0) + 1
  else
    for _, waiting in ipairs(queue) do
      if waiting.id == id then waiting.goes = (waiting.goes or 0) + 1 end
    end
  end
  settle()
end

function M.cancel(id)
  seen = seen + 1
  if current and (id == nil or current.id == id) then current = nil end
  if id == nil then
    queue, parked = {}, {}
  else
    parked[id] = nil
    for k = #queue, 1, -1 do
      if queue[k].id == id then table.remove(queue, k) end
    end
  end
  settle()
end

function M.timeline() return TL end
-- fields of the collector's table for an A/B (workers.lua GC_TUNE); a new held size takes a new array
function M.tuneGC(t)
  for k, v in pairs(type(t) == 'table' and t or {}) do
    if k == 'heldMB' and v ~= GC.heldMB then GC.held = nil end
    if k == 'stepmul' and tonumber(v) then collectgarbage('setstepmul', v) end
    if k == 'profile' and v then profStart(v) end
    if k == 'jit' then jitRoom(v) end
    GC[k] = v
  end
end
-- the modules loaded before the first job (workers.lua, at the VM's spawn during a landing)
function M.warm() modules(); gcArm() end

-- The developer's loop (earthng/dev, workers.lua M.reload): this VM's modules take their files
-- anew, each over its own table (hotswap.lua), so the locals above keep pointing at them. A job
-- built meanwhile goes on with the code it started with: GE Lua gives the builds up first.
-- list: {{name, data, carry}}; the answer is 'name=result ...' and the count that failed.
function M.reload(list, notify, worker)
  local said, failed = {}, 0
  local ok, err = pcall(function()
    local hotswap = require('ge/extensions/e2r/hotswap')
    local out
    out, failed = hotswap.reloadAll(list)
    for name, result in pairs(out) do said[#said + 1] = name .. '=' .. tostring(result) end
    table.sort(said)
  end)
  if not ok then said, failed = {'ERROR ' .. tostring(err)}, failed + 1 end
  obj:queueGameEngineLua(string.format('%s(%d, 0, "reloaded", %q, %d)', notify, worker, table.concat(said, ' '), failed))
end

-- An idle VM's heap against its last look (workers.lua M.PEEK): a fall meanwhile is the engine's
-- collection of this VM, and the frame waited for it as for a slice
-- at the start of a tick or a look: the collector stopped again (the engine's step of this VM
-- restarted it), and the nudge let go once its time is up (GC above)
local function gcLook()
  if GC.stop then collectgarbage('stop') end
  if not GC.nudge then return end
  GC.nudgeLeft = GC.nudgeLeft - 1
  if GC.nudgeLeft <= 0 and clock() - GC.nudgeAt >= GC.nudgeHold then
    GC.nudge = nil
    GC.floor = (GC.floor or 0) - GC.nudgeMB * 1024
    tell('nudge %.3f held=%.1f heap=%.0f', clock(), clock() - GC.nudgeAt, collectgarbage('count') / 1024)
  end
end

function M.peek()
  if current then return end
  gcLook()
  local t, kb = clock(), collectgarbage('count')
  if TL.lastKb and kb < TL.lastKb - 8192 then
    tell('fall %.3f gap=%.0f mb=%.0f heap=%.0f idle', t, (t - (TL.lastAt or t)) * 1000, (TL.lastKb - kb) / 1024, kb / 1024)
  end
  TL.lastKb, TL.lastAt = kb, t
end

-- Resume the job in hand for about `ms`.
function M.tick(ms, queuedAt)
  local job = current
  if not job then settle(); return end
  gcLook()
  local t = clock()
  if queuedAt then
    local b = bin6((t - queuedAt) * 1000, 1, 3, 6, 10, 20)
    TL.start[b] = TL.start[b] + 1
    local kb = collectgarbage('count')
    if TL.lastKb and kb < TL.lastKb - 256 then
      local drop = TL.lastKb - kb
      TL.outsideKb, TL.outsideN = TL.outsideKb + drop, TL.outsideN + 1
      -- (a drop of tens of MB between two ticks: the engine's full collection of this VM)
      if drop > 32768 then
        TL.bigN = TL.bigN + 1
        -- (when: the wall clock, GE Lua puts it on the level's own; the previous tick's end, MB)
        if #TL.big < 16 then TL.big[#TL.big + 1] = string.format('%.3f/%.3f/%.0f', t, TL.lastAt or t, drop / 1024) end
      end
      -- (said: a fall across a long frame, the engine's step of this VM: in game a freed MB costs
      -- 1-3 ms, out/perf p13; a full collection of a heap that is mostly live frees little, and the
      -- 200 ms frame of p24-vk-b at 94 s had no tell at the old 8 MB line)
      local gap = (t - (TL.lastAt or t)) * 1000
      if drop > 1024 and gap > 40 then
        tell('fall %.3f gap=%.0f mb=%.0f heap=%.0f', t, gap, drop / 1024, kb / 1024)
      end
      if drop > TL.maxDropKb then TL.maxDropKb = drop end
    end
  end
  job.setDeadline(t + ms / 1000)
  local before = job.where
  -- (builds of several tiles take turns in this VM: the generator keeps each one's scratch state)
  local ok, err = (generator and generator.resumeBuild or coroutine.resume)(job.co)
  local used = (clock() - t) * 1000
  job.busyMs, job.slices = job.busyMs + used, job.slices + 1
  local busy = job.stageBusy
  if not busy then busy = {}; job.stageBusy = busy end
  local at = tostring(before or 'start')
  busy[at] = (busy[at] or 0) + used
  if ok and job.where ~= 'collect' then gcPace(ms, job.where, job) end
  if #WRITE.slow > 0 then
    for _, line in ipairs(WRITE.slow) do tell('%s', line) end
    WRITE.slow = {}
  end
  -- the whole tick against what was asked (the frame waits for the longest of the pool's)
  local held = (clock() - t) * 1000
  local share = held / math.max(ms, .5)
  local h = job.ticks
  local bin = share <= 1.5 and 1 or (share <= 3 and 2 or (share <= 6 and 3 or 4))
  h[bin] = h[bin] + 1
  job.gcMs, job.askedMs = job.gcMs + (held - used), job.askedMs + ms
  if queuedAt then
    local b = bin6((clock() - queuedAt) * 1000, 5, 10, 15, 20, 30)
    TL.finish[b] = TL.finish[b] + 1
    TL.lastKb, TL.lastAt = collectgarbage('count'), clock()
  end
  if used > job.longest then job.longest, job.longestAt = used, tostring(before) .. '>' .. tostring(job.where) end
  -- (12 ms over: the drive's 33-50 ms frames waiting for vehicles were 25-40 ms over a few ms of
  -- slice, under the old 30 ms line, out/perf p24)
  if held > ms + 12 then
    tell('slow %.3f %s>%s used=%.0f held=%.0f heap=%.0f', t, tostring(before), tostring(job.where), used, held,
      collectgarbage('count') / 1024)
  end
  -- a slice far over what was asked: where it began and ended, for the report
  -- (and when: the wall clock at its start, GE Lua puts it on the level's own; workers.lua overAt)
  if used > ms + 30 and #job.over < 24 then
    job.over[#job.over + 1] = string.format('%s>%s:%.0f@%.3f', tostring(before), tostring(job.where), used, t)
  end
  if current ~= job then
    -- (cancelled from inside its own slice: nothing to do)
  elseif not ok then
    current = nil
    say(job, '"error", %q, 0, 0', tostring(err) .. '\n' .. debug.traceback(job.co))
  elseif coroutine.status(job.co) == 'dead' then
    current = nil
  elseif err == PARK then
    if (job.goes or 0) >= (job.stops or 0) then
      -- told to go on before it got here: no stop
    else
      current = nil
      parked[job.id] = job
      -- (the third field: which of its stops, 1 after the road where it has one, the last after the scene)
      say(job, '"parked", "", %d, %.1f', job.stops or 1, job.busyMs)
    end
  end
  if not current then settle() end
end

function M.idle() return current == nil and #queue == 0 end
-- (for the tests: the jobs parked here)
function M.parkedCount()
  local n = 0
  for _ in pairs(parked) do n = n + 1 end
  return n
end

return M
