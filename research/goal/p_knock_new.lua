-- What became knockable on 1.12, struck by the player's car: a guard rail across its way, a traffic
-- light, one with an arm, a small tree. For a manual session with the probe:
--   python earthng/probe.py --user <out>/user -f research/goal/p_knock_new.lua --timeout 120
-- The things are planted as the generator's would be (world.knockPlant) on the car's own line, the
-- car is given SPEED m/s at once. Stills e2r_probe/knew_<n>.png: before, and 0.6, 1.5, 3 and 6 s on.
local W = extensions.e2r_world
if not (W and W.knockPlant and W.breakaway) then return {error = 'no world.knockPlant / breakaway'} end
local B, K = W.breakaway, W.knock
local SPEED = _G.e2r_knew_speed or 16
local car = be:getPlayerVehicle(0)
if not car then return {error = 'no car'} end
local up = vec3(0, 0, 1)
local p0 = car:getPosition()
local d = car:getDirectionVector()
d.z = 0
d = d:normalized()
local side = vec3(-d.y, d.x, 0)
local function ground(p)
  local h = be:getSurfaceHeightBelow(vec3(p.x, p.y, p.z + 4))
  return (h and h > -1e6) and h or p.z
end
local R = {speed = SPEED, ready = B.ready, signals = B.signalsReady, planted = {}}
local tile = {}
-- an item's yaw for a model whose own x is to lie along (ax, ay): the engine turns by -yaw
local function yawFor(ax, ay) return -math.atan2(ay, ax) end
local function plant(name, shape, at, yaw, scale, spec)
  local z = ground(at)
  local id = W.knockPlant(tile, shape, at.x, at.y, z, yaw, scale, spec)
  R.planted[#R.planted + 1] = name .. (id and '' or ' FAILED')
  return id
end
-- the rail across the way 14 m on: six sections, their length across
for k = -3, 2 do
  local at = p0 + d * 14 + side * (k * 2 + 1)
  plant('rail' .. k, k % 2 == 0 and B.RAIL.shapePost or B.RAIL.shape, at, yawFor(side.x, side.y))
end
-- the lights face the car (the model's -y to the driver: its x along the car's right)
local right = vec3(d.y, -d.x, 0)
plant('signal', B.signalShape(nil), p0 + d * 24 + side * .3, yawFor(right.x, right.y))
plant('signalArm', B.signalShape(6), p0 + d * 34 - side * .3, yawFor(right.x, right.y))
local TREE = '/levels/east_coast_usa/art/shapes/trees/trees_oak/tree_oak_sml_a.dae'
plant('tree', TREE, p0 + d * 44, 0, .65, K.treeSpec(9))
local before = W.knockStatus()
pcall(function() commands.setFreeCamera() end)
local function camera()
  local at = p0 + d * 26
  local eye = p0 + d * 4 + side * 16 + up * 7
  eye.z = ground(eye) + 7
  core_camera.setPosition(0, eye)
  core_camera.setRotation(0, quatFromDir((at + up * 1.5 - eye):normalized(), up))
end
camera()
local t, frame, shots, launched = 0, 0, 0, nil
local marks = {.6, 1.5, 3, 6}
return P.task(function(dt)
  frame = frame + 1
  t = t + (dt or 1 / 60)
  camera()
  if frame == 40 then
    pcall(createScreenshot2, {filename = 'e2r_probe/knew_0', writeJPG = false, superSampling = 1})
  elseif frame == 70 then
    car:queueLuaCommand("input.event('parkingbrake', 0, 2)")
    car:applyClusterVelocityScaleAdd(car:getRefNodeId(), 0, d.x * SPEED, d.y * SPEED, 0)
    launched = t
  end
  if launched and marks[shots + 1] and t - launched >= marks[shots + 1] then
    shots = shots + 1
    pcall(createScreenshot2, {filename = 'e2r_probe/knew_' .. shots, writeJPG = false, superSampling = 1})
    R['speedAt' .. shots] = math.floor(car:getVelocity():length() * 10) / 10
  end
  if launched and t - launched > 7 then
    local st = W.knockStatus()
    R.knocked = (st.knocked or 0) - (before.knocked or 0)
    R.registered, R.active, R.lying = st.registered, st.active, st.lying
    R.travelled = math.floor((car:getPosition() - p0):length() * 10) / 10
    return R
  end
end)
