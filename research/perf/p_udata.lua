-- Does the GE collector's atomic step grow with the userdata made during a cycle? LuaJIT's atomic
-- phase walks every userdata in the heap (lj_gc_separateudata: the list after the main thread) and
-- moves the white ones with a __gc to be finalized; the engine's objects come to Lua as userdata
-- (scenetree.findObject, getObjectByID, ColorF, MatrixF, Box3F, ForestItem lists...). The driving
-- atomic step is 25-41 ms against 3-8 ms in a cycle run inside one frame (out/perf p50, p51)
-- (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 900 -f research/perf/p_udata.lua
-- Each case: the cycle in progress is finished, then N garbage objects of the case are made, then
-- one whole cycle runs in small steps; its longest steps {ms, heap change KB, phase guess} and the
-- step the sweep starts at. Cases: none (twice), userdata of each kind the game has, FFI vec3 and
-- plain tables (they are not in the userdata list: the control).
local N = 200000
local STEPMUL = 400
local out = {cases = {}}
local function cycle(make)
  local old = collectgarbage('setstepmul', STEPMUL)
  for _ = 1, 4000000 do if collectgarbage('step', 0) then break end end
  local made, makeMs = 0, 0
  if make then
    local t0 = hptimer()
    made = make()
    makeMs = t0:stop()
  end
  local t, steps, top = hptimer(), 0, {}
  local kb = collectgarbage('count')
  local startKb, sweepAt = kb, nil
  for i = 1, 4000000 do
    local t0 = t:stop()
    local ended = collectgarbage('step', 0)
    local ms = t:stop() - t0
    local now = collectgarbage('count')
    local delta = now - kb
    kb = now
    steps = i
    if delta < -0.5 and not sweepAt then sweepAt = i end
    if ms >= 1 then
      top[#top + 1] = {i, ms, math.floor(delta)}
      if #top > 30 then
        table.sort(top, function(a, b) return a[2] > b[2] end)
        top[#top] = nil
      end
    end
    if ended then break end
  end
  local total = t:stop()
  collectgarbage('setstepmul', old)
  table.sort(top, function(a, b) return a[2] > b[2] end)
  local rows, atomicMs = {}, nil
  for k = 1, math.min(6, #top) do
    local r = top[k]
    local phase = not sweepAt and '?' or (r[1] < sweepAt and 'mark') or (r[1] == sweepAt and 'atomic') or 'sweep'
    if phase == 'atomic' and not atomicMs then atomicMs = math.floor(r[2] * 10) / 10 end
    rows[k] = string.format('#%d %.1f ms %+d KB %s', r[1], r[2], r[3], phase)
  end
  return {made = made, makeMs = math.floor(makeMs), atomicMs = atomicMs, steps = steps, ms = math.floor(total),
    sweepAt = sweepAt, heapMB = math.floor(startKb / 1024), top = rows}
end
local function maker(ctor)
  return function()
    local keep = 0
    for _ = 1, N do
      local o = ctor()
      if o ~= nil then keep = keep + 1 end
    end
    return keep
  end
end
-- the kinds of this game's userdata (each tried once; a missing or failing one is left out)
local kinds = {}
local function try(name, ctor)
  local ok, o = pcall(ctor)
  out['type_' .. name] = ok and type(o) or ('error ' .. tostring(o))
  if ok and o ~= nil then kinds[#kinds + 1] = {name, ctor} end
end
try('ColorF', function() return ColorF(0, 0, 0, 0) end)
try('Point3F', function() return Point3F(0, 0, 0) end)
try('MatrixF', function() return MatrixF(true) end)
try('Box3F', function() return Box3F() end)
local veh = getPlayerVehicle(0)
local vid = veh and veh:getID()
if vid then try('getObjectByID', function() return getObjectByID(vid) end) end
local cases = {{'none', nil}, {'none2', nil}}
for _, k in ipairs(kinds) do cases[#cases + 1] = {k[1], maker(k[2])} end
cases[#cases + 1] = {'vec3', maker(function() return vec3(0, 0, 0) end)}
cases[#cases + 1] = {'table', maker(function() return {} end)}
cases[#cases + 1] = {'none3', nil}
local at, wait = 1, 60
return P.task(function()
  wait = wait - 1
  if wait > 0 then return nil end
  local c = cases[at]
  if not c then return out end
  local r = cycle(c[2])
  r.case = c[1]
  out.cases[#out.cases + 1] = r
  at, wait = at + 1, 40
  return nil
end)
