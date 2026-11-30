-- What a tile's shape file costs when it comes in, and which part (test_world.py --manual --probe,
-- landed, tiles built round the car):
--   python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_shape.lua
-- Takes the largest-material .cdae files the workers wrote and loads copies of them (a new name:
-- the engine reads and maps a file once) as TSStatic, 40 frames apart:
--   fresh solid    a new file, collisionType 'Visible Mesh Final' (as a solid layer comes in)
--   fresh quiet    a new file, no collision
--   same again     the file the last fresh one loaded: the resource is cached (instance cost)
--   fresh hidden   a new file far under the ground (no draw, no shadow)
-- For each: ms of registerObject, then the next 3 frames with Render/RenderShadows/Lua.
local ROUNDS = 3
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return tonumber(metrics[name]) or -1
end

local files = FS:findFiles('/temp/e2r_tiles/', '*.cdae', -1, true, false) or {}
-- the biggest files: most materials and triangles
local sizes = {}
for _, f in ipairs(files) do
  local h = io.open(f:sub(2), 'rb')
  sizes[f] = h and h:seek('end') or 0
  if h then h:close() end
end
table.sort(files, function(a, b) return sizes[a] > sizes[b] end)
local pick = {}
for k = 1, math.min(6, #files) do pick[k] = files[k] end
local veh = getPlayerVehicle(0)
local car = veh and veh:getPosition() or vec3(0, 0, 0)
local seq, made, last = 0, {}, nil

local function copyOf(file)
  local f = io.open(file:sub(2), 'rb')
  if not f then error('cannot read ' .. file) end
  local bytes = f:read('*a')
  f:close()
  seq = seq + 1
  local out = string.format('/temp/e2r_probe_shape_%d.cdae', seq)
  local o = assert(io.open(out:sub(2), 'wb'))
  o:write(bytes)
  o:close()
  return out, #bytes
end

local function spawn(file, solid, z)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, file)
  obj:setField('collisionType', 0, solid and 'Visible Mesh Final' or 'None')
  obj:setField('decalType', 0, solid and 'Visible Mesh Final' or 'None')
  obj.canSave = false
  obj:setPosRot(car.x + 30, car.y + 30, z or car.z, 0, 0, 0, 1)
  local t = hptimer()
  obj:registerObject('')
  local ms = t:stop()
  made[#made + 1] = obj
  return ms
end

local variants = {
  {'fresh solid', function(src) local f, n = copyOf(src); last = f; return spawn(f, true), n end},
  {'fresh quiet', function(src) local f, n = copyOf(src); last = f; return spawn(f, false), n end},
  {'same again', function() return spawn(last, false), 0 end},
  {'fresh hidden', function(src) local f, n = copyOf(src); last = f; return spawn(f, false, car.z - 2000), n end},
}

local out, v, round, wait, watch = {order = {}, files = pick}, 1, 0, 60, nil
return P.task(function(dt, frameMs)
  if watch then
    watch.frames[#watch.frames + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
    if #watch.frames >= 3 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 40
  if #pick == 0 then return {error = 'no shape files in /temp/e2r_tiles'} end
  if v > #variants then
    for _, o in ipairs(made) do pcall(function() o:delete() end) end
    return out
  end
  local name, fn = variants[v][1], variants[v][2]
  local src = pick[round % #pick + 1]
  local ok, ms, bytes = pcall(fn, src)
  if not out[name] then out[name] = {}; out.order[#out.order + 1] = name end
  local rec = {ms = ok and math.floor(ms * 100) / 100 or nil, kb = ok and bytes and math.floor(bytes / 1024) or nil,
    err = not ok and tostring(ms) or nil, frames = {}}
  out[name][#out[name] + 1] = rec
  watch = rec
  round = round + 1
  if round >= ROUNDS or not ok then v, round = v + 1, 0 end
  return nil
end)
