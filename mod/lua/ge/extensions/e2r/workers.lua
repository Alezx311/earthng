-- The pool of tile workers: small bodiless vehicles (vehicles/e2r_worker) whose Lua VMs build
-- tiles off the game thread (tileworker.lua). The engine runs each vehicle's Lua on its own
-- thread beside the frame; GE Lua here only spawns the pool, hands out jobs, gives every busy
-- worker its slice of the frame and collects what they wrote. Knowledge/docs/FAST_TILES.md.
--
-- A worker must stay active: a vehicle switched off (setActive 0) drops the commands queued to
-- it. It is hidden, belongs to no traffic, and the player cannot switch into it.
local M = {}

local MODEL = 'e2r_worker'
local SCRIPT = '/lua/ge/extensions/e2r/tileworker.lua'
local NOTIFY = 'e2rWorkerSays'
-- ms of a frame a worker builds for. The frame waits for a vehicle's Lua, and about three times
-- the slice when that Lua allocates as the generator does (research/fast-tiles, p6 and p9): 4 ms
-- took a 9 ms frame to 17. While the player waits for a landing the frame is not what matters.
-- So the slice follows what is owed (native.lua M.poolNeed): 6 ms while a road is due within
-- seconds, 4 while near tiles are owed, 2 when only the far ring is left to fill. A town driven
-- at 58 km/h with 4 ms throughout had the workers busy nearly all the time and the frame no
-- shorter than without them (24.7 against 24.4 ms, drive-pool-5).
M.SLICE, M.SLICE_LANDING = 4, 40
-- frames between two looks at an idle VM's heap (tileworker.lua peek; nil: none)
M.PEEK = 30
-- [3] (30.11): a near road the car reaches within seconds is not built yet (native.lua poolNeed).
-- The user's own drive through Manhattan at 250 km/h (out/terrain/play-nyc-2): all eight workers
-- busy and not one job back for a minute, 108 of 238 jobs given up half built; the workers had
-- 135 s of work in 721 s of their jobs' wall time, the adapted slice 1.7 ms a frame on average.
-- With a road due the frame pays: 10 ms of building a frame is a frame of ~15.5 ms (the VMs' cycle
-- and ~5.5 ms, FAST_TILES.md), not adapted down. FLOOR: the least an adapted slice falls to.
-- Second look (r2-nyc-slice): the urgent frames were 5 % of a 250 km/h replay, the rest ran at the
-- adapted 1.7-3.3 ms and the duty rose 23 -> 26 % only. The adapting itself is what starves the
-- pool: one tick in four runs past 1.5x of a 2 ms slice whatever is asked (the generator's pause
-- points are 5-15 ms apart), so the wait it reacts to is there at any slice, and it settles at the
-- floor. Near work owed is now a steady 8 ms a frame (a frame of ~13.5 ms, 74 a second) and is not
-- adapted (STEADY); only the far ring alone still is.
-- Third look (r4-nyc-all, a steady 8 ms whenever near tiles were owed): the frame paid for it.
-- Mean 11.7 -> 16.5 ms, frames over 33 ms 112 -> 315, over 100 ms 7 -> 24: 44 long frames waiting
-- for the VMs (6 before), and fifteen shape files whose one call took 107-172 ms (one before): the
-- game thread's own calls slow down while eight VMs build beside it. So the steady slice is for a
-- road that is due (6 ms) or late (10 ms) only; near tiles merely owed are adapted between 3 and 5,
-- the far ring alone between 2 and 4. What the 250 km/h drive needs more is in world.lua: the far
-- tiles' files let in faster (LIMIT.farShapeEveryDyn) and their buildings kept (LIMIT.skin).
M.SLICES = {[0] = 4, [1] = 5, [2] = 6, [3] = 10}
M.FLOOR = {[0] = 2, [1] = 3}
M.STEADY = {[2] = true, [3] = true}
M.FOLDER = '/temp/e2r_tiles'

-- [k] = {veh, id, state = 'loading' | 'idle' | 'busy', sent = the commands sent to it (a job, a
-- go, a cancel), parked = the jobs it holds stopped after their scene}. A worker is idle from
-- its "free" that counts every command sent (tileworker.lua): it has nothing to run then,
-- whatever it holds parked.
local pool = {}
local byId = {}        -- vehicle id -> k
local jobs = {}        -- [job id] = {worker, parts = {}, state = 'running' | 'done' | 'error', args}
local inbox = {}
local nextJob, session, wanted, at = 0, nil, 0, nil
local stats = {spawned = 0, spawnMs = 0, jobs = 0, done = 0, failed = 0, cancelled = 0, busyMs = 0, wallMs = 0,
  longest = 0, parts = 0, over = {}}
local doomed = {}      -- files to remove, a few frames after their objects went
local reloads          -- the last M.reload: {sent, answered, failed, said = {[worker] = text}}

rawset(_G, NOTIFY, function(worker, id, kind, a, bytes, ms, detail)
  inbox[#inbox + 1] = {worker = worker, id = id, kind = kind, a = a, bytes = bytes, ms = ms, detail = detail}
end)

local function exists() return rawget(_G, 'core_vehicles') ~= nil and rawget(_G, 'be') ~= nil end

local function removeFolder()
  if not (FS and FS.findFiles) then return end
  local ok, files = pcall(function() return FS:findFiles(M.FOLDER, '*', -1, false, false) end)
  if not ok or type(files) ~= 'table' then return end
  for _, file in ipairs(files) do pcall(function() FS:removeFile(file) end) end
end

local function spawnOne(k)
  local name = MODEL .. '_' .. k
  local t = hptimer()
  local ok, veh = pcall(core_vehicles.spawnNewVehicle, MODEL, {
    pos = vec3(at.x + k * 2, at.y, at.z - 100), rot = quat(0, 0, 0, 1),
    autoEnterVehicle = false, canSpawnAnotherVehicleCheck = false, vehicleName = name})
  -- (the spawn returns nothing for a vehicle without a body: find it by its name)
  if not ok or not veh then
    local found = scenetree and scenetree.findObject and scenetree.findObject(name)
    veh = found and getObjectByID and getObjectByID(found:getID()) or nil
  end
  stats.spawnMs = stats.spawnMs + t:stop()
  if not veh then
    stats.spawnError = tostring(ok and 'no vehicle' or veh)
    return false
  end
  pcall(function() veh.playerUsable = false end)
  pcall(function() veh:setHidden(true) end)
  local id = veh:getID()
  pool[k] = {veh = veh, id = id, state = 'loading', sent = 0, parked = 0}
  byId[id] = k
  stats.spawned = stats.spawned + 1
  veh:queueLuaCommand(string.format(
    -- (and its modules at once: the generator's chunk is ~150 ms of a VM, and the first job paid
    -- it inside a slice while driving, out/perf p2-d1)
    "local ok, w = pcall(function() return assert(loadfile(%q))() end) e2rTileWorker = ok and w or nil "
    .. "if ok and w.warm then pcall(w.warm) end "
    .. "obj:queueGameEngineLua(string.format('%s(%d, 0, %%q, %%q)', ok and 'ready' or 'broken', ok and '' or tostring(w)))",
    SCRIPT, NOTIFY, k))
  return true
end

-- Ask for a pool of n workers round the point (a landing). They are spawned one a frame by
-- update(): a vehicle's spawn is a frame of 0.1-0.6 s, which a landing hides.
function M.start(n, x, y, z)
  if not exists() then return false end
  if not session then
    session = tostring(os.time() % 1000000)
    removeFolder()
  end
  wanted, at = math.max(0, math.min(16, math.floor(n or 0))), {x = x, y = y, z = z}
  return true
end

function M.stop()
  for k, w in pairs(pool) do
    pcall(function() if w.veh then w.veh:delete() end end)
    pool[k] = nil
  end
  byId, jobs, inbox, wanted = {}, {}, {}, 0
  removeFolder()
  session = nil
end

-- The developer's loop (earthng/dev): every worker's VM takes the named modules' files anew
-- (tileworker.lua M.reload, hotswap.lua). list: {{name, data, carry}} in the order to reload.
-- The caller gives the builds in flight up first (native.lua M.cancelBuilds): a job goes on with
-- the code it began with. Returns the table M.reloaded() reads later: answered == sent when every
-- VM has said what it did.
function M.reload(list)
  reloads = {sent = 0, answered = 0, failed = 0, said = {}}
  for k, w in pairs(pool) do
    if w.state ~= 'loading' and w.state ~= 'broken' then
      w.veh:queueLuaCommand(string.format('if e2rTileWorker and e2rTileWorker.reload then e2rTileWorker.reload(%s, %q, %d) end',
        serialize(list), NOTIFY, k))
      reloads.sent = reloads.sent + 1
    end
  end
  return reloads
end
function M.reloaded() return reloads end

-- is the vehicle one of the pool's (the world leaves them out of its collision and its traffic)
function M.is(id) return byId[id] ~= nil end

function M.count()
  local ready, free = 0, 0
  for _, w in pairs(pool) do
    if w.state ~= 'loading' then ready = ready + 1 end
    if w.state == 'idle' then free = free + 1 end
  end
  return ready, free
end

-- an idle worker: the one that read most of `cells` (optional: the source cells the tile reads)
-- lately, then the one that holds the fewest parked jobs. (3.12) Each VM keeps the cells it read
-- and an index of their features (cellformat.lua): a tile whose cells it holds decodes ~2.7 ms a
-- cell instead of ~25 in Manhattan.
M.CELLS_KEPT = 16
function M.free(cells)
  local best, bestScore
  for k, w in pairs(pool) do
    if w.state == 'idle' then
      local score = 0
      if cells and w.cells then
        for _, c in ipairs(cells) do if w.cells[c] then score = score + 1 end end
      end
      if not best or score > bestScore or (score == bestScore and w.parked < pool[best].parked) then
        best, bestScore = k, score
      end
    end
  end
  return best
end
-- the cells a worker read, the latest M.CELLS_KEPT
local function readCells(w, cells)
  if not cells then return end
  w.cells, w.cellList = w.cells or {}, w.cellList or {}
  for _, c in ipairs(cells) do
    if w.cells[c] then
      for k, v in ipairs(w.cellList) do if v == c then table.remove(w.cellList, k); break end end
    end
    w.cells[c] = true
    w.cellList[#w.cellList + 1] = c
  end
  while #w.cellList > M.CELLS_KEPT do w.cells[table.remove(w.cellList, 1)] = nil end
end

-- Hand a tile to a free worker. args: what tileworker.job takes, without id, worker, notify and
-- out. Returns the job's id, or nil when no worker is free.
function M.submit(args)
  local cells = args.cells
  args.cells = nil
  local k = M.free(cells)
  if not k then return nil end
  -- (the report's pool.cellAsks / cellHits: the cells asked and those the chosen worker held)
  if cells then
    local held = pool[k].cells
    for _, c in ipairs(cells) do
      stats.cellAsks = (stats.cellAsks or 0) + 1
      if held and held[c] then stats.cellHits = (stats.cellHits or 0) + 1 end
    end
  end
  readCells(pool[k], cells)
  nextJob = nextJob + 1
  local id = nextJob
  args.id, args.worker, args.notify = id, k, NOTIFY
  args.out = string.format('%s/%s/%d_%d_%d', M.FOLDER, session, args.i, args.j, id)
  local w = pool[k]
  w.state, w.sent = 'busy', w.sent + 1
  jobs[id] = {worker = k, parts = {}, state = 'running', timer = hptimer(), key = args.i .. '_' .. args.j}
  stats.jobs = stats.jobs + 1
  w.veh:queueLuaCommand('if e2rTileWorker then e2rTileWorker.job(' .. serialize(args) .. ') end')
  return id
end

-- Is the job stopped after its scene (args.park), its worker gone on to other tiles?
function M.parked(id)
  local job = jobs[id]
  return job ~= nil and job.parked == true
end

-- Can the rest of a parked job start at once: its worker has nothing else to run. (Its build
-- lives in that worker's VM: no other worker can take it.)
function M.ready(id)
  local job = jobs[id]
  local w = job and pool[job.worker]
  return job ~= nil and job.state == 'running' and (job.parked or not job.went) and w ~= nil and w.state == 'idle'
end

-- Ask for the rest of the job (its grass layer). Its worker runs it after the job it has in hand.
-- True when the job was told now or before.
-- stop: which of the job's stops it may pass (1 by default; a job that stops after its road too,
-- args.parkRoad, has 2: the scene's turn, then the grass's).
function M.go(id, stop)
  local job = jobs[id]
  if not job or job.state ~= 'running' then return false end
  stop = stop or 1
  if (job.went or 0) >= stop then return true end
  local w = pool[job.worker]
  if not w then return false end
  if job.parked then
    job.parked = false
    w.parked = math.max(0, w.parked - 1)
    stats.resumed = (stats.resumed or 0) + 1
  end
  -- (one command a stop: the worker counts them)
  for _ = (job.went or 0) + 1, stop do
    w.state, w.sent = 'busy', w.sent + 1
    w.veh:queueLuaCommand('if e2rTileWorker then e2rTileWorker.go(' .. id .. ') end')
  end
  job.went = stop
  return true
end

-- Give the job up: its worker drops it and is free again; what it wrote already is removed.
function M.cancel(id)
  local job = jobs[id]
  if not job then return end
  if job.state == 'running' then
    local w = pool[job.worker]
    if w then
      -- (the worker says "free" when the cancel leaves it nothing to run)
      w.sent = w.sent + 1
      w.veh:queueLuaCommand('if e2rTileWorker then e2rTileWorker.cancel(' .. id .. ') end')
      if job.parked then
        w.parked = math.max(0, w.parked - 1)
        stats.parkedDropped = (stats.parkedDropped or 0) + 1
      end
    end
    stats.cancelled = stats.cancelled + 1
  end
  for _, part in ipairs(job.parts) do
    if part.kind ~= 'done' and part.kind ~= 'error' then doomed[#doomed + 1] = {file = part.a, frames = 2} end
  end
  jobs[id] = nil
end

-- the job has parts not taken yet, or has ended
function M.news(id)
  local job = jobs[id]
  return job == nil or #job.parts > 0 or job.state ~= 'running'
end

-- The parts that came since the last call, in order: {kind = 'road' | 'scene' | 'final', a = the
-- file}, then {kind = 'done', detail} or {kind = 'error', a = the message}. A job taken to its
-- end is forgotten. nil: no such job (it was cancelled).
function M.parts(id)
  local job = jobs[id]
  if not job then return nil end
  local parts = job.parts
  job.parts = {}
  if job.state ~= 'running' then
    jobs[id] = nil
  else
    -- its last part taken: what the worker says after it (the job's end) needs no reader
    for _, part in ipairs(parts) do
      if part.kind == 'final' then job.closed = true end
    end
  end
  return parts
end

-- Remove a file a worker wrote, once it is read (a few frames from now).
function M.forget(file)
  if type(file) == 'string' and file:sub(1, #M.FOLDER) == M.FOLDER then doomed[#doomed + 1] = {file = file, frames = 8} end
end

-- A shape file belongs to the object made of it: when the object is gone (its tile was unloaded
-- by whichever path), the file goes too. A long drive would otherwise leave gigabytes behind.
local owned, ownedAt = {}, 0
function M.own(file, id)
  if type(file) == 'string' and file:sub(1, #M.FOLDER) == M.FOLDER then owned[#owned + 1] = {file = file, id = id} end
end
local function sweep()
  -- a few of them a frame, in turn
  for _ = 1, math.min(12, #owned) do
    ownedAt = ownedAt % #owned + 1
    local o = owned[ownedAt]
    local alive = scenetree and scenetree.findObjectById and scenetree.findObjectById(o.id)
    if not alive then
      doomed[#doomed + 1] = {file = o.file, frames = 4}
      owned[ownedAt] = owned[#owned]
      owned[#owned] = nil
      if #owned == 0 then break end
    end
  end
end

-- Every frame: spawn what is owed and take what the workers said (update), then give the busy
-- ones their slice (tick). A caller that never calls tick has update do both, as until 24.11.
function M.update(landing, need, noTick)
  if not exists() then return end
  if at and #pool < wanted then spawnOne(#pool + 1) end
  local said = inbox
  if #said > 0 then
    inbox = {}
    for _, part in ipairs(said) do
      local w = pool[part.worker]
      if part.id == 0 and part.kind == 'tl' then
        -- (research/perf: a VM's slow slice or heap fall as it happened, 'what wall ...': its wall
        -- clock put on the level's own, tileworker.lua tell)
        -- (the landing's and the drive's apart: the landing's alone filled the list, out/perf p19)
        local key = landing and 'tl' or 'tlDrive'
        local list = stats[key] or {}
        stats[key] = list
        if #list < 300 then
          local what, at, rest = tostring(part.a):match('^(%S+) ([%d%.]+) ?(.*)$')
          if what then
            local now = M.now and M.now() or 0
            list[#list + 1] = string.format('%.2f w%d %s %s', now - (os.clock() - tonumber(at)), part.worker, what, rest)
          end
        end
      elseif part.id == 0 and part.kind == 'reloaded' then
        -- (M.reload: part.a = 'module=result ...', part.bytes = how many failed in that VM)
        if reloads then
          reloads.answered = reloads.answered + 1
          reloads.said[part.worker or 0] = tostring(part.a)
          if (tonumber(part.bytes) or 0) > 0 then reloads.failed = reloads.failed + 1 end
        end
      elseif part.id == 0 then
        if part.kind == 'free' then
          -- nothing to run, as of the commands it had taken: idle unless one was sent since
          if w and w.state ~= 'loading' and w.state ~= 'broken' and tonumber(part.a) == w.sent then w.state = 'idle' end
        else
          if w then w.state = part.kind == 'ready' and 'idle' or 'broken' end
          if part.kind ~= 'ready' then stats.broken = tostring(part.a) end
          -- (an A/B of the VM's collector: test_world.py --workers '{"GC_TUNE": {...}}', tileworker.lua GC)
          if w and part.kind == 'ready' and type(M.GC_TUNE) == 'table' then
            w.veh:queueLuaCommand('if e2rTileWorker and e2rTileWorker.tuneGC then e2rTileWorker.tuneGC(' .. serialize(M.GC_TUNE) .. ') end')
          end
        end
      elseif part.kind == 'parked' then
        -- its scene is out and it waits for go(): the worker goes on to other jobs
        local job = jobs[part.id]
        -- (part.bytes: which stop; one it was told to pass meanwhile is no stop)
        if job and job.state == 'running' and (job.went or 0) < (tonumber(part.bytes) or 1) and not job.parked then
          job.parked = true
          if w then w.parked = w.parked + 1 end
          stats.parks = (stats.parks or 0) + 1
        end
      else
        local job = jobs[part.id]
        local ended = part.kind == 'done' or part.kind == 'error'
        if ended then
          if part.kind == 'done' then
            stats.done = stats.done + 1
            local d = type(part.detail) == 'table' and part.detail or {}
            stats.busyMs = stats.busyMs + (d.ms or 0)
            stats.packMs = (stats.packMs or 0) + (d.packMs or 0)
            -- the workers' ticks by their length against the slice asked (tileworker.lua)
            stats.slices = (stats.slices or 0) + (d.slices or 0)
            stats.gcMs, stats.askedMs = (stats.gcMs or 0) + (d.gcMs or 0), (stats.askedMs or 0) + (d.askedMs or 0)
            stats.ticks = stats.ticks or {0, 0, 0, 0}
            for k = 1, 4 do stats.ticks[k] = stats.ticks[k] + (type(d.ticks) == 'table' and d.ticks[k] or 0) end
            -- the VMs' timeline (tileworker.lua TL): ticks by start and end after GE Lua queued them
            stats.tlStart, stats.tlEnd = stats.tlStart or {0, 0, 0, 0, 0, 0}, stats.tlEnd or {0, 0, 0, 0, 0, 0}
            for k = 1, 6 do
              stats.tlStart[k] = stats.tlStart[k] + (type(d.tlStart) == 'table' and d.tlStart[k] or 0)
              stats.tlEnd[k] = stats.tlEnd[k] + (type(d.tlEnd) == 'table' and d.tlEnd[k] or 0)
            end
            stats.outsideKb, stats.outsideN = (stats.outsideKb or 0) + (d.outsideKb or 0), (stats.outsideN or 0) + (d.outsideN or 0)
            stats.bigN = (stats.bigN or 0) + (d.bigN or 0)
            stats.maxDropKb = math.max(stats.maxDropKb or 0, d.maxDropKb or 0)
            -- each VM's heap after a tile and what its last own collector cycle left (MB; the held
            -- array in both), its cycles so far
            stats.heapMax = math.max(stats.heapMax or 0, d.heapMB or 0)
            stats.floorMax = math.max(stats.floorMax or 0, d.floorMB or 0)
            stats.gcCycles = math.max(stats.gcCycles or 0, d.gcCycles or 0)
            -- the longest single collector step in a VM; the tile's work after its build (wall ms,
            -- frames between slices included)
            stats.gcWorst = math.max(stats.gcWorst or 0, d.gcWorst or 0)
            stats.gcWorstList = stats.gcWorstList or {}
            if #stats.gcWorstList < 60 then
              stats.gcWorstList[#stats.gcWorstList + 1] = string.format('%.0f@%s', d.gcWorst or 0, tostring(d.gcWorstAt or ''))
            end
            -- the big falls on the level's clock ('s of the level/ms since the tick before/MB'):
            -- against the ledger's frames of PhysicsAndVLUA (world.lua)
            local now, wall = M.now and M.now() or 0, os.clock()
            stats.bigAt = stats.bigAt or {}
            for at, before, mb in tostring(d.big or ''):gmatch('([%d%.]+)/([%d%.]+)/(%d+)') do
              if #stats.bigAt < 80 then
                stats.bigAt[#stats.bigAt + 1] = string.format('%.1f/%.0f/%s', now - (wall - tonumber(at)),
                  (tonumber(at) - tonumber(before)) * 1000, mb)
              end
            end
            if job then stats.wallMs = stats.wallMs + job.timer:stop() end
            -- (part.a: 'stage=ms stage=ms ...', the generator's stages of this job)
            stats.stages = stats.stages or {}
            for stage, ms in tostring(part.a or ''):gmatch('([%w_%-]+)=(%d+)') do
              -- ('parked' is the time the job stood stopped, not work)
              if stage == 'parked' then stats.parkedMs = (stats.parkedMs or 0) + tonumber(ms)
              else stats.stages[stage] = (stats.stages[stage] or 0) + tonumber(ms) end
            end
            if (d.longest or 0) > stats.longest then stats.longest = d.longest end
            -- the slices that ran far past what was asked, by the generator's stage they began
            -- in: where it needs a pause point (the frame waits for a vehicle's Lua)
            for stage, ms in tostring(d.over50 or ''):gmatch('([^>%s]+)[^:%s]*:(%d+)') do
              local row = stats.over[stage] or {0, 0}
              stats.over[stage] = row
              row[1], row[2] = row[1] + 1, math.max(row[2], tonumber(ms) or 0)
            end
            -- (and as said: 'began>ended:ms', where the slice ended too)
            stats.overRaw = stats.overRaw or {}
            for one in tostring(d.over50 or ''):gmatch('%S+') do
              if #stats.overRaw < 80 then
                -- ('@wall' at the end: the slice's start on the level's clock)
                local head, at = one:match('^(.-)@([%d%.]+)$')
                if head then one = string.format('%s@%.1f', head, now - (wall - tonumber(at))) end
                stats.overRaw[#stats.overRaw + 1] = one
              end
            end
            stats.encodeMax = math.max(stats.encodeMax or 0, d.encodeMs or 0)
            -- the VMs' own profile (tileworker.lua PROF, GC_TUNE.profile): summed, M.stats sorts it
            if type(d.prof) == 'table' then
              local P = stats.profSums or {states = {}, funcs = {}, aborts = {}, flushes = 0}
              stats.profSums = P
              for _, name in ipairs({'states', 'funcs', 'aborts'}) do
                for k, v in pairs(type(d.prof[name]) == 'table' and d.prof[name] or {}) do P[name][k] = (P[name][k] or 0) + v end
              end
              P.flushes = P.flushes + (tonumber(d.prof.flushes) or 0)
            end
            -- the longest work after a build (its parts, tileworker.lua) and the longest file write
            if (d.finalMs or 0) > (stats.finalMax or 0) then stats.finalMax, stats.finalAt = d.finalMs, d.finalParts end
            if (d.writeMs or 0) > (stats.writeMax or 0) then stats.writeMax, stats.writeAt = d.writeMs, d.writeAt end
            -- each VM's live heap after its tiles, in order (tileworker.lua mem)
            stats.memList = stats.memList or {}
            if #stats.memList < 120 and d.mem then
              stats.memList[#stats.memList + 1] = string.format('%.0f w%d %s', M.now and M.now() or 0, part.worker or -1, d.mem)
            end
          else
            stats.failed = stats.failed + 1
            stats.error = tostring(part.a)
          end
        end
        if job and not job.closed then
          job.parts[#job.parts + 1] = part
          stats.parts = stats.parts + 1
          if ended then job.state = part.kind end
        elseif job and ended then
          jobs[part.id] = nil
        elseif not ended then
          -- a part of a job given up meanwhile
          doomed[#doomed + 1] = {file = part.a, frames = 2}
        end
      end
    end
  end
  if not noTick then M.tick(landing, need) end
  if #owned > 0 then sweep() end
  for k = #doomed, 1, -1 do
    local d = doomed[k]
    d.frames = d.frames - 1
    if d.frames <= 0 then
      pcall(function() FS:removeFile(d.file) end)
      table.remove(doomed, k)
    end
  end
end

-- The busy workers' slice of this frame. A vehicle's VM runs what is queued to it after GE Lua's
-- update of this frame and has until the end of GE Lua's update of the next one: a slice that
-- fits there costs the frame nothing, and one that does not makes it wait (research/fast-tiles
-- p10, 24.11: 15 ms of plain work in eight VMs under a 20 ms step of the game thread: frame
-- 31.4 ms with it and 31.5 without; 16 ms in a 10 ms frame: 22 ms). boostMs: the ms the game
-- thread's next update will take over its usual (a new shape file, a collision rebuild: the
-- world knows a frame ahead): the slice grows by BOOST of it, BOOST_MAX at most.
M.BOOST, M.BOOST_MAX = .7, 24

-- The slice by what the frame waited for (28.11). The frame waits for the slowest busy VM, and a
-- VM's cycle is not its slice: allocation, the collector and stages without a pause point make one
-- tick in ten 1.5-3 slices long, and with six busy workers four frames in ten waited over 10 ms
-- (out/perf/base-d1: the wait for vehicles 12.8 ms a frame, no frame without it; the same drive
-- without the pool 0.14 ms). So the slice follows the wait the engine measured for the last
-- frame (PhysicsAndVLUA): it shrinks by DOWN when the wait was over HI ms and grows by UP ms when it
-- was under LO, between MIN and the need's own cap (SLICES). The building a frame then is what fits
-- beside the frame, not what the frame waits for. ADAPT.on = false: the fixed slices, as before.
M.ADAPT = {on = true, min = .5, hi = 1.5, lo = .5, down = .7, up = .25}
local ctl = {metrics = {}}
local function lastWait()
  local engine = rawget(_G, 'Engine')
  local dbg = type(engine) == 'table' and engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return nil end
  if not pcall(dbg.getLastPerformanceMetrics, ctl.metrics) then return nil end
  return tonumber(ctl.metrics.PhysicsAndVLUA)
end
-- the slice for this frame: the need's cap, or less after waits
function M.adapt(cap, floor)
  local A = M.ADAPT
  local wait = A.on and rawget(_G, 'E2R_ADAPT') ~= false and lastWait() or nil
  if not wait then ctl.slice = nil; return cap end
  local s = ctl.slice or cap
  if wait > A.hi then s = s * A.down elseif wait < A.lo then s = s + A.up end
  s = math.max(floor or A.min, math.min(cap, s))
  ctl.slice = s
  stats.adaptN, stats.adaptSum = (stats.adaptN or 0) + 1, (stats.adaptSum or 0) + s
  return s
end

function M.tick(landing, need, boostMs)
  if not exists() then return end
  local cap = M.SLICES[need or 1] or M.SLICE
  local slice = landing and M.SLICE_LANDING or (M.STEADY[need or 1] and rawget(_G, 'E2R_STEADY') ~= false and cap or M.adapt(cap, M.FLOOR[need or 1]))
  -- (the frames of each need and the ms asked in them: the report's native.pool.needN / needMs)
  if not landing then
    stats.needN, stats.needMs = stats.needN or {0, 0, 0, 0}, stats.needMs or {0, 0, 0, 0}
    local k = (need or 1) + 1
    stats.needN[k], stats.needMs[k] = (stats.needN[k] or 0) + 1, (stats.needMs[k] or 0) + slice
  end
  local boost = 0
  if not landing and boostMs and boostMs > 0 then boost = math.min(M.BOOST_MAX, boostMs * M.BOOST) end
  -- (the second argument: the wall clock it was queued at, os.clock in both states; the worker
  -- times its start and end against it, research/perf)
  local tick = string.format('if e2rTileWorker then e2rTileWorker.tick(%.1f, %.4f) end', slice + boost, os.clock())
  -- (M.sliced, M.boosted: the ms of building asked of the pool this frame, for the world's ledger)
  M.sliced, M.boosted = 0, 0
  -- (an idle VM is looked at every PEEK frames: tileworker.lua peek, research/perf)
  ctl.peek = (ctl.peek or 0) + 1
  local peek = M.PEEK and ctl.peek % M.PEEK == 0
  for _, w in pairs(pool) do
    if w.state == 'busy' then
      w.veh:queueLuaCommand(tick)
      M.sliced, M.boosted = M.sliced + slice + boost, M.boosted + boost
    elseif peek and w.state == 'idle' then
      w.veh:queueLuaCommand('if e2rTileWorker and e2rTileWorker.peek then e2rTileWorker.peek() end')
    end
  end
  if boost > 0 then
    stats.boosts, stats.boostMs = (stats.boosts or 0) + 1, (stats.boostMs or 0) + M.boosted
  end
end

function M.stats()
  local ready, free = M.count()
  local out = {workers = ready, free = free, wanted = wanted}
  out.parkedNow = 0
  for _, w in pairs(pool) do out.parkedNow = out.parkedNow + (w.parked or 0) end
  for k, v in pairs(stats) do out[k] = v end
  -- (the VMs' profile as lists: 'share% name' by samples, aborts 'count place#reason')
  local P = stats.profSums
  if P then
    out.profSums = nil
    local samples = 0
    for _, n in pairs(P.states) do samples = samples + n end
    local function sorted(t, n, share)
      local list = {}
      for k, v in pairs(t) do list[#list + 1] = {k, v} end
      table.sort(list, function(a, b) return a[2] > b[2] end)
      local lines = {}
      for k = 1, math.min(n, #list) do
        lines[k] = share and string.format('%.1f%% %s', 100 * list[k][2] / math.max(1, samples), list[k][1])
          or string.format('%d %s', list[k][2], list[k][1])
      end
      return lines
    end
    out.prof = {samples = samples, states = sorted(P.states, 8, true), funcs = sorted(P.funcs, 60, true),
      aborts = sorted(P.aborts, 40, false), flushes = P.flushes}
  end
  return out
end

return M
