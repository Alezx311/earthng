-- The lab's terrain blocks stood in the world and looked at (tools/make_blocks.py wrote them and
-- their materials into the profile's unpacked mod; tools/ingame.py runs this in a test session).
--   LAB = {sample = 'vermont_farm', shots = true, sky = 400, drive = false, time = .9}
-- Every block of /terrainlab/<sample>/blocks.json becomes a TerrainBlock `sky` m over the car,
-- side by side (slot * (size + 60) m east). turf.lua's hidden block is taken away first, so the
-- first lab block is the one terrain the physics has after be:reloadCollision. Then the same
-- stills of every block: <user>/current/screenshots/lab-<sample>-<block>-<view>.png.
-- Reports what each block cost (the call and the frame it fell in) and what stands.
local LAB = rawget(_G, 'LAB') or LAB or {}
local sample = LAB.sample or 'vermont_farm'
local SKY = LAB.sky or 400
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local okS, S = pcall(function() return W.dbg().S end)
if not okS then S = nil end
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
if not T then return {error = 'no turf module: the texture set is unknown'} end
local plan = jsonReadFile('/terrainlab/' .. sample .. '/blocks.json')
if not plan then return {error = 'no /terrainlab/' .. sample .. '/blocks.json in the game'} end

local car0 = veh:getPosition()
local AX, AY, BASE = math.floor(car0.x), math.floor(car0.y), math.floor(car0.z) + SKY
local out = {sample = sample, blocks = {}, shots = {}, base = BASE}

local function hold()
  -- the world's own collision rebuild and the turf's step stay away while the probe works
  if S then S.collisionAt = (S.now or 0) + 30 end
  if T then T.at = (S and S.now or 0) + 30 end
end
local function frames(n)
  local worst = 0
  for _ = 1, n do
    local _, ms = coroutine.yield()
    hold()
    if ms and ms > worst then worst = ms end
  end
  return worst
end
local function origin(b) return AX + b.slot * (b.n * b.square + 60), AY end

local co = coroutine.create(function()
  frames(10)
  if T then
    T.enabled = false
    local turf = scenetree.findObject(T.NAME)
    out.turfWas = turf ~= nil
    if turf then turf:delete() end
  end
  -- blocks of an earlier run
  for _, b in ipairs(plan.blocks) do
    local old = scenetree.findObject('lab_' .. b.name)
    if old then old:delete() end
  end
  frames(10)
  for _, b in ipairs(plan.blocks) do
    local x0, y0 = origin(b)
    local name = 'lab_' .. b.name
    local t = hptimer()
    local tb = TerrainBlock and TerrainBlock() or createObject('TerrainBlock')
    tb:setName(name)
    tb:setField('baseTexSize', 0, '1024')
    tb:setField('castShadows', 0, '1')
    tb:setField('squareSize', 0, tostring(b.square))
    tb:setField('maxHeight', 0, tostring(b.maxHeight))
    tb:setField('materialTextureSet', 0, T.TEXTURE_SET)
    tb:setField('terrainFile', 0, b.file)
    tb.canSave = false
    tb:registerObject(name)
    scenetree.MissionGroup:addObject(tb)
    tb:setPosition(vec3(x0, y0, BASE))
    local callMs = t:stop()
    local frameMs = frames(6)
    out.blocks[#out.blocks + 1] = {name = b.name, callMs = math.floor(callMs * 10) / 10, frameMs = math.floor(frameMs * 10) / 10,
      at = {x0, y0, BASE}}
  end
  local t = hptimer()
  be:reloadCollision()
  out.reloadMs = math.floor(t:stop() * 10) / 10
  frames(20)
  -- is the first block the ground the physics has
  local first = plan.blocks[1]
  local fx, fy = origin(first)
  local sx, sy, sz = fx + first.spawn[1], fy + first.spawn[2], BASE + first.spawn[3]
  local d = castRayStatic(vec3(sx, sy, sz + 50), vec3(0, 0, -1), 200)
  out.rayOverGround = d and (50 - d) or 'none'
  if LAB.drive then
    veh:setPositionRotation(sx, sy, sz + 1.2, 0, 0, 0, 1)
    frames(240)
    local p = veh:getPosition()
    out.carOverGround = p.z - sz
  end
  if LAB.shots ~= false then
    -- the same light for every run: LAB.time of the game's day (0 noon, .5 midnight; .9 mid-morning)
    if LAB.time then
      pcall(function()
        local tod = core_environment.getTimeOfDay()
        tod.time, tod.play = LAB.time, false
        core_environment.setTimeOfDay(tod)
      end)
      frames(30)
    end
    pcall(function() commands.setFreeCamera() end)
    pcall(function() extensions.ui_visibility.setCef(false) end)
    for _, b in ipairs(plan.blocks) do
      local x0, y0 = origin(b)
      for _, v in ipairs(b.views) do
        local cam = vec3(x0 + v.cam[1], y0 + v.cam[2], BASE + v.cam[3])
        local look = vec3(x0 + v.look[1], y0 + v.look[2], BASE + v.look[3])
        local q = quatFromDir(look - cam, vec3(0, 0, 1))
        core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
        frames(150)
        local name = string.format('lab-%s-%s-%s', sample, b.name, v.name)
        createScreenshot2({filename = 'screenshots/' .. name, writeJPG = false, superSampling = 1})
        out.shots[#out.shots + 1] = name
        frames(45)
      end
    end
    pcall(function() extensions.ui_visibility.setCef(true) end)
    if not LAB.drive then pcall(function() commands.setGameCamera() end) end
  end
  return out
end)

return P.task(function(dt, ms)
  local ok, value = coroutine.resume(co, dt, ms)
  if not ok then return {error = tostring(value), partial = out} end
  if coroutine.status(co) == 'dead' then return value or out end
  return nil
end)
