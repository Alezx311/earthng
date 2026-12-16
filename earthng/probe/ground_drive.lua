-- A slow drive off the road across the edge of two grounds and back (16.12, the ground's plan:
-- "slow physical drive off the verge across the cover edge, seam, turn, re-entry").
-- A session of test_world.py --manual --probe; before the file, set the way:
--   python earthng/probe.py --user <out>/user --timeout 30 "DRIVE = {from = {56.6679, -4.9867}, to = {56.6683, -4.9866}}"
--   python earthng/probe.py --user <out>/user --timeout 400 -f earthng/probe/ground_drive.lua
-- The car is set on `from` facing `to`, driven there at walking pace (a steering and throttle loop
-- of its own, no AI: the AI keeps to roads), turned round on its wheels and driven back. Every half second:
-- the time, the way left, the speed, the four wheels' contact materials (what the physics feels),
-- the block's layer under the car (what is drawn), the car's height over the block. At the end:
-- the materials met in order, whether it got there and back, the least and most height over the block.
-- Each sample also says what the car itself had: throttle, brake and steering as the vehicle's
-- electrics saw them (`in t.. b.. s..`), and `foreign` counts the samples where that was not what
-- the loop asked (an attached gamepad's input reaches the car even when the game is not in front:
-- three 'launches' at Glen Coe on 16.12 came while another game was played with a controller).
local DRIVE = rawget(_G, 'DRIVE') or {}
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
local native = package.loaded['ge/extensions/e2r/native']
local turf = package.loaded['ge/extensions/e2r/turf']
if not (native and native.localPoint and turf) then return {error = 'no native/turf'} end
local fx, fy = native.localPoint(DRIVE.from[1], DRIVE.from[2])
local tx, ty = native.localPoint(DRIVE.to[1], DRIVE.to[2])
if not (fx and tx) then return {error = 'off the region'} end
local speed, timeout = DRIVE.speed or 3, DRIVE.timeout or 70
local out = {samples = {}, met = {}, legs = {}, foreign = 0}
local function frames(n) for _ = 1, n do coroutine.yield() end end
local function blockAt(x, y) return core_terrain.getTerrainHeight(vec3(x, y, 0)) end
local function layerAt(x, y)
  local b = turf.dbgBlock and turf.dbgBlock()
  if not (b and b.layers and turf.N and turf.SQUARE) then return nil end
  local cx, cy = math.floor((x - b.x0) / turf.SQUARE + .5), math.floor((y - b.y0) / turf.SQUARE + .5)
  if cx < 0 or cy < 0 or cx >= turf.N or cy >= turf.N then return nil end
  return turf.LAYERS[turf.lAt(b.layers, cy * turf.N + cx) + 1]
end
local function wheels()
  rawset(_G, 'e2rContact', nil)
  rawset(_G, 'e2rInput', nil)
  veh:queueLuaCommand([[
    local m, t = particles.getMaterialsParticlesTable(), {}
    for _, wd in pairs(wheels.wheels) do
      local a = m[wd.contactMaterialID1]
      t[#t + 1] = a and a.name or tostring(wd.contactMaterialID1)
    end
    local e = electrics.values
    obj:queueGameEngineLua('rawset(_G, "e2rContact", ' .. serialize(t) .. ') rawset(_G, "e2rInput", '
      .. serialize({e.throttle_input or e.throttle or -1, e.brake_input or e.brake or -1,
        e.steering_input or -9}) .. ')')]])
end
local function control(steer, throttle, brake)
  veh:queueLuaCommand(string.format(
    'input.event("steering", %.3f, 1) input.event("throttle", %.3f, 1) input.event("brake", %.3f, 1) input.event("parkingbrake", 0, 1)',
    steer, throttle, brake))
end
-- set the car at (x, y) facing (ax, ay): a turn about z, checked by the car's own forward vector
-- (and the other half turn when it faces away)
local function place(x, y, ax, ay)
  local h = math.atan2(ay - y, ax - x)
  for _, a in ipairs({h + math.pi / 2, h - math.pi / 2}) do
    local q = quatFromEuler(0, 0, a)
    veh:setPositionRotation(x, y, (blockAt(x, y) or veh:getPosition().z) + .6, q.x, q.y, q.z, q.w)
    frames(10)
    local d = veh:getDirectionVector()
    if d.x * (ax - x) + d.y * (ay - y) > 0 then return true end
  end
  return false
end
local lastMet = nil
local function leg(name, x0, y0, x1, y1)
  -- (the way back starts where the car stands: it turns round on its own wheels)
  if x0 then place(x0, y0, x1, y1) end
  frames(90)
  if not x0 then local p = veh:getPosition(); x0, y0 = p.x, p.y end
  local t, reached, least, most, asked = 0, false, 1e9, -1e9, nil
  local full = math.sqrt((x1 - x0) ^ 2 + (y1 - y0) ^ 2)
  while t < timeout do
    local p = veh:getPosition()
    local dir = veh:getDirectionVector()
    local vel = veh:getVelocity()
    local v = math.sqrt(vel.x ^ 2 + vel.y ^ 2)
    local dx, dy = x1 - p.x, y1 - p.y
    local left = math.sqrt(dx * dx + dy * dy)
    if left < 3 then reached = true break end
    -- the heading error (the car's direction to the target), the speed held at `speed`
    local want, have = math.atan2(dy, dx), math.atan2(dir.y, dir.x)
    local err = (want - have + math.pi) % (2 * math.pi) - math.pi
    local steer = math.max(-1, math.min(1, -err * 1.6))
    local throttle = v < speed and math.min(.45, .2 + (speed - v) * .15) or 0
    local brake = v > speed * 1.4 and .3 or 0
    control(steer, throttle, brake)
    wheels()
    frames(30)
    -- what the car had against what was asked: the read is queued with this ask, so it sees the
    -- inputs of the ask before (`asked`, the last 30 frames' own); the input's smoothing leaves
    -- 0.2 at the speed's edge, a hand on a gamepad far more
    local got = rawget(_G, 'e2rInput')
    local inputs = '?'
    if type(got) == 'table' then
      inputs = string.format('in t%.2f b%.2f s%.2f', got[1], got[2], got[3])
      if asked and (math.abs(got[1] - asked[1]) > .25 or math.abs(got[2] - asked[2]) > .25) then
        out.foreign = out.foreign + 1
      end
    end
    asked = {throttle, brake}
    t = t + .5
    local here = blockAt(p.x, p.y)
    local over = here and (p.z - here) or nil
    if over then least, most = math.min(least, over), math.max(most, over) end
    local w = rawget(_G, 'e2rContact') or {}
    local layer = layerAt(p.x, p.y)
    out.samples[#out.samples + 1] = string.format('%s t%.1f left%.1f v%.1f over%s %s | %s | %s', name, t, left, v,
      over and string.format('%.2f', over) or '?', layer or '?', table.concat(w, ','), inputs)
    local key = (layer or '?') .. ':' .. table.concat(w, ',')
    if key ~= lastMet then out.met[#out.met + 1] = name .. ' ' .. key; lastMet = key end
  end
  control(0, 0, 1)
  frames(60)
  out.legs[#out.legs + 1] = {name = name, reached = reached, seconds = t, way = full, leastOver = least, mostOver = most}
end
local co = coroutine.create(function()
  leg('out', fx, fy, tx, ty)
  leg('back', nil, nil, fx, fy)
  control(0, 0, 0)
  return out
end)

return P.task(function()
  local ok, value = coroutine.resume(co)
  if not ok then return {error = tostring(value), partial = out} end
  if coroutine.status(co) == 'dead' then return value or out end
  return nil
end)
