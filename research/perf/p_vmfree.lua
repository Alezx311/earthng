-- What freeing memory costs inside a worker VM (a bodiless vehicle's Lua), by block size
-- (test_world.py --manual --probe, landed, the workers idle):
--   python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_vmfree.lua
-- out/perf p13: the frames that waited 80-260 ms for the vehicles were a worker's collector step
-- after a tile ('done>collect', 45-198 ms, freeing up to 146 MB in one step) or the engine's
-- collection of a worker (82 MB, 248 ms). Offline (lupa) 60 MB frees in 1-5 ms. Is it the size
-- of the blocks (LuaJIT takes a block over 128 KB from the system and gives it back when freed)?
-- In one worker VM, for each size: TOTAL MB of strings (or of tables' array parts) made, then
-- dropped, then one full collection timed; the VM writes its answer to a file this probe reads.
local W = extensions.e2r_world
local S = W.dbg().S
local workers = W.workers or package.loaded['ge/extensions/e2r/workers']
local OUT = '/temp/e2r_probe_vmfree.json'
local code = [[
local clock, out = os.clock, {}
collectgarbage('collect'); collectgarbage('collect')
collectgarbage('stop')
local TOTAL = 96 * 1024 * 1024
local function strings(size)
  local keep, n = {}, math.floor(TOTAL / size)
  local base = string.rep('x', size - 16)
  local t = clock()
  for k = 1, n do keep[k] = string.format('%016d', k) .. base end
  local made = (clock() - t) * 1000
  keep = nil
  local kb = collectgarbage('count')
  t = clock()
  collectgarbage('collect')
  return {made = made, free = (clock() - t) * 1000, mb = (kb - collectgarbage('count')) / 1024, n = n}
end
local function arrays(entries)
  local keep, n = {}, math.floor(TOTAL / (entries * 8))
  local t = clock()
  for k = 1, n do
    local a = {}
    for i = 1, entries do a[i] = i end
    keep[k] = a
  end
  local made = (clock() - t) * 1000
  keep = nil
  local kb = collectgarbage('count')
  t = clock()
  collectgarbage('collect')
  return {made = made, free = (clock() - t) * 1000, mb = (kb - collectgarbage('count')) / 1024, n = n}
end
for _, size in ipairs({16384, 65536, 120000, 140000, 262144, 1048576, 16777216}) do
  out['str ' .. size] = strings(size)
  out['str ' .. size .. ' again'] = strings(size)
end
for _, entries in ipairs({4096, 15000, 17000, 131072, 1048576}) do
  out['arr ' .. entries] = arrays(entries)
end
-- and many small tables (a mesh's vertices as {x, y, z}): 2M of them
do
  local keep, t = {}, clock()
  for k = 1, 2000000 do keep[k] = {k, k, k} end
  local made = (clock() - t) * 1000
  keep = nil
  local kb = collectgarbage('count')
  t = clock()
  collectgarbage('collect')
  out['small 2M'] = {made = made, free = (clock() - t) * 1000, mb = (kb - collectgarbage('count')) / 1024}
end
collectgarbage('restart')
local f = io.open(']] .. OUT .. [[', 'w')
if f then f:write(jsonEncode and jsonEncode(out) or 'no json'); f:close() end
]]
local sent, wait, out = false, 0, nil
return P.task(function(dt, frameMs)
  if not sent then
    local veh
    for k = 0, be:getObjectCount() - 1 do
      local o = be:getObject(k)
      if workers and workers.is and workers.is(o:getID()) then veh = o; break end
    end
    if not veh then return {err = 'no worker'} end
    pcall(function() FS:removeFile(OUT) end)
    veh:queueLuaCommand(code)
    sent = true
    return nil
  end
  wait = wait + 1
  if wait % 30 == 0 and FS:fileExists(OUT) then
    local ok, t = pcall(jsonReadFile, OUT)
    if ok and type(t) == 'table' then return t end
  end
  if wait > 3000 then return {err = 'timeout'} end
  return nil
end)
