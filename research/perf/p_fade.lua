-- What a tile shape costs to spawn, by its file and its materials (test_world.py --manual --probe,
-- landed):  python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_fade.lua
-- out/perf p14: a road layer's quiet decor file (143 triangles, 8 land fades e2rf_fade_*) took
-- 90-93 ms of Lua to spawn, in three tiles of one drive; wall decor files 46-71 ms. Is it the
-- file (its first load), the materials (each spawn's instances), or the first draw?
-- For each picked file (the decor shapes the world has spawned, the slowest kinds first):
--   same    another TSStatic of the same file (loaded already)
--   copy    the file copied to a new name, then spawned (a new file, the same materials)
--   hidden  a second copy, spawned hidden, shown one frame later (the call, then the show)
-- Each: the call's ms, the next two frames (ms, Render, RenderShadows, Lua).
local W = extensions.e2r_world
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local DIR = '/temp/e2r_probe_fade/'
local spawned = {}
local function spawn(file, hidden)
  local t = hptimer()
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, file)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  local veh = getPlayerVehicle(0)
  local p = veh:getPosition()
  obj:setPosRot(p.x + 30, p.y + 30, p.z - 50, 0, 0, 0, 1)
  if hidden then obj:setHidden(true) end
  obj:registerObject('')
  spawned[#spawned + 1] = obj
  return math.floor(t:stop() * 10) / 10, obj
end
-- the decor files in the scene, fades first
local files = {}
for _, name in ipairs(scenetree.findClassObjects('TSStatic') or {}) do
  local o = scenetree.findObject(name)
  local f = o and o:getField('shapeName', 0) or ''
  if f:find('_quiet_decor', 1, true) and not files[f] then files[f] = true; files[#files + 1] = f end
end
table.sort(files, function(a, b)
  local ra, rb = a:find('_road_', 1, true) and 0 or 1, b:find('_road_', 1, true) and 0 or 1
  if ra ~= rb then return ra < rb end
  return a < b
end)
local pick = {}
for k = 1, math.min(6, #files) do pick[k] = files[k] end
local steps = {}
for k, f in ipairs(pick) do
  steps[#steps + 1] = {'same', f}
  steps[#steps + 1] = {'copy', f, k}
  steps[#steps + 1] = {'hidden', f, k}
end
local out, s, wait, watch, show = {files = #files, picked = pick, rows = {}}, 1, 30, nil, nil
pcall(function() FS:directoryCreate(DIR) end)
return P.task(function(dt, frameMs)
  if show then
    local t = hptimer()
    show.obj:setHidden(false)
    show.rec.show = math.floor(t:stop() * 10) / 10
    watch, show = show.rec, nil
    return nil
  end
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
    if #watch.next >= 2 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 20
  if s > #steps then
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  local kind, f, k = steps[s][1], steps[s][2], steps[s][3]
  s = s + 1
  local rec = {kind = kind, file = f:match('[^/]*$'), next = {}}
  local ok, err = pcall(function()
    if kind == 'same' then
      rec.call = spawn(f)
      watch = rec
    elseif kind == 'copy' then
      local path = DIR .. 'copy' .. k .. '.cdae'
      local bytes = readFile(f)
      writeFile(path, bytes)
      rec.call = spawn(path)
      watch = rec
    else
      local path = DIR .. 'hid' .. k .. '.cdae'
      writeFile(path, readFile(f))
      local ms, obj = spawn(path, true)
      rec.call = ms
      show = {obj = obj, rec = rec}
    end
  end)
  if not ok then rec.err = tostring(err) end
  out.rows[#out.rows + 1] = rec
  return nil
end)
