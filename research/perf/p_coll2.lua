-- What a collision rebuild is made of (test_world.py --manual --probe, landed, the world's own
-- rebuilds held off):  python earthng/probe.py --user <out>/user --timeout 400 -f research/perf/p_coll2.lua
-- Each variant ROUNDS times, WAIT frames apart: the call's ms, the next two frames (ms, PhysicsAndVLUA,
-- Lua), and what was left in. Variants hide, for the call only, a part of what collision.lua keeps:
--   world      collision.lua's rebuild round the car (keep 400 m, roads and scene)
--   all        nothing hidden (every tile, far and horizon, every proxy)
--   noTiles    every object the tiles track hidden (roads, scene, proxies): Forest, vehicles, the rest
--   noForest   world, with the Forest objects hidden
--   bare       noTiles and no Forest: what the engine pays for nothing of ours
--   proxies    only the proxy cells round the car (no road or scene shapes)
--   roads      world without the scene shapes and proxies (roads alone)
local W = extensions.e2r_world
local D = W.dbg()
local S = D.S
local T = package.loaded['ge/extensions/e2r/turf']
local ROUNDS, WAIT = 4, 25
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local function find(id) return scenetree.findObjectById(id) end
local function carXY()
  local veh = getPlayerVehicle(0)
  local p = veh:getPosition()
  return p.x, p.y
end
local function forests()
  local list = {}
  for _, name in ipairs(scenetree.findClassObjects('Forest') or {}) do
    local o = scenetree.findObject(name)
    if o then list[#list + 1] = o end
  end
  return list
end
local function hideAll(ids, hidden)
  for _, id in ipairs(ids or {}) do
    local o = find(id)
    if o and not o:isHidden() then o:setHidden(true); hidden[#hidden + 1] = o end
  end
end
-- every id the collision tracker holds, by kind
local function tracked(kinds)
  local ids = {}
  for owner in pairs(S.coll and S.coll.owners or {}) do
    for _, key in ipairs(kinds) do
      for _, id in ipairs(owner[key] or {}) do ids[#ids + 1] = id end
    end
  end
  return ids
end
local function reload()
  local restore = T and T.sinkForCollision and T.sinkForCollision()
  local t = hptimer()
  local ok, err = pcall(be.reloadCollision, be)
  local ms = t:stop()
  if restore then restore() end
  return ms, ok, err
end
local function points()
  local x, y = carXY()
  return {{x, y, 200, 400, 200, 400}}
end
local function census()
  local c = {TSStatic = 0, TSStaticShown = 0, ProceduralMesh = 0, ProceduralMeshShown = 0, forests = #forests()}
  for _, class in ipairs({'TSStatic', 'ProceduralMesh'}) do
    for _, name in ipairs(scenetree.findClassObjects(class) or {}) do
      local o = scenetree.findObject(name)
      if o then
        c[class] = c[class] + 1
        if not o:isHidden() then c[class .. 'Shown'] = c[class .. 'Shown'] + 1 end
      end
    end
  end
  return c
end

local variants = {
  {'world', function()
    local ms
    S.coll:rebuild(points(), S.stream.tile, find, function() ms = reload() end)
    return ms, {hidden = S.coll.lastHidden, solid = S.coll.lastSolid, kept = S.coll.lastKept}
  end},
  {'all', function() return reload() end},
  {'noTiles', function()
    local hidden = {}
    hideAll(tracked({'solidIds', 'sceneIds', 'quietIds', 'proxyIds'}), hidden)
    local ms = reload()
    for k = 1, #hidden do hidden[k]:setHidden(false) end
    return ms, {hidden = #hidden}
  end},
  {'noForest', function()
    local fs, ms = forests(), nil
    for _, f in ipairs(fs) do f:setHidden(true) end
    S.coll:rebuild(points(), S.stream.tile, find, function() ms = reload() end)
    for _, f in ipairs(fs) do f:setHidden(false) end
    return ms, {forests = #fs}
  end},
  {'bare', function()
    local hidden, fs = {}, forests()
    hideAll(tracked({'solidIds', 'sceneIds', 'quietIds', 'proxyIds'}), hidden)
    for _, f in ipairs(fs) do f:setHidden(true) end
    local ms = reload()
    for _, f in ipairs(fs) do f:setHidden(false) end
    for k = 1, #hidden do hidden[k]:setHidden(false) end
    return ms, {hidden = #hidden}
  end},
  {'proxies', function()
    local hidden, ms = {}, nil
    hideAll(tracked({'solidIds', 'sceneIds'}), hidden)
    S.coll:rebuild(points(), S.stream.tile, find, function() ms = reload() end)
    for k = 1, #hidden do hidden[k]:setHidden(false) end
    return ms, {hidden = #hidden}
  end},
  {'roads', function()
    local hidden, ms = {}, nil
    hideAll(tracked({'sceneIds', 'proxyIds'}), hidden)
    S.coll:rebuild(points(), S.stream.tile, find, function() ms = reload() end)
    for k = 1, #hidden do hidden[k]:setHidden(false) end
    return ms, {hidden = #hidden}
  end},
}

local out, v, round, wait, watch = {order = {}, census = census()}, 1, 0, 40, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30     -- hold the world's own rebuilds
  if T then T.at = (S.now or 0) + 30 end
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(V%.1f L%.1f)', frameMs, metric('PhysicsAndVLUA'), metric('Lua'))
    if #watch.next >= 2 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = WAIT
  if v > #variants then
    -- the world's own rebuild once more, so the probe leaves collision as it found it
    pcall(variants[1][2])
    return out
  end
  local name, fn = variants[v][1], variants[v][2]
  local t = hptimer()
  local ok, ms, info = pcall(fn)
  local rec = {call = ok and ms and math.floor(ms * 10) / 10 or nil, whole = math.floor(t:stop() * 10) / 10,
    err = not ok and tostring(ms) or nil, info = round == 0 and ok and info or nil, next = {}}
  local row = out[name]
  if not row then row = {}; out[name] = row; out.order[#out.order + 1] = name end
  row[#row + 1] = rec
  watch = rec
  round = round + 1
  if round >= ROUNDS then v, round = v + 1, 0 end
  return nil
end)
