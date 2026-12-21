-- The ground kit's stones against a car (17.12, the plan: "confirm the look in motion, the physical
-- contact and the cost"). A session of test_world.py --manual --probe --ground-kit:
--   python earthng/probe.py --user <out>/user --wait-landed --timeout 400 -f earthng/probe/kit_contact.lua
-- The kit's copies within REACH m of the car (Forest items of its shapes, groundkit.lua), the near
-- ones first. For each: a ray down onto its middle must stop over the ground round it (`rise`: the
-- static collision has the stone, about its height). For up to TRIES of them with a flat approach
-- (the ground GAP m off and at the stone within FLAT m, the best of eight sides), the player's car
-- is set GAP m before it facing it and pushed at SPEED m/s until it is at the stone's edge, then
-- left COAST frames: it must not pass through (its centre no further along than the stone's far
-- side) and must lose most of its speed. Reports per stone: shape, size, rise, the car's least
-- distance, its speed at the edge and after, how far past the stone's centre it went, its damage.
-- (The first round, 17.12 K14c, came at the stones from the car's side: they stood up a slope, the
-- car rolled back and never met one.) The car goes back where it stood.
local REACH, TRIES, GAP, SPEED, COAST, FLAT, PUSH = 250, 4, 9, 6, 90, 1.0, 240
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
local up = vec3(0, 0, 1)
local KIT = package.loaded['ge/extensions/e2r/groundkit']
local p0, r0 = veh:getPosition(), quat(veh:getRotation())
local R = {at = {math.floor(p0.x), math.floor(p0.y)}, stones = 0, rises = {}, runs = {}}

-- the kit's large copies near the car
local stones = {}
pcall(function()
  for _, name in ipairs(scenetree.findClassObjects('Forest') or {}) do
    local forest = scenetree.findObject(name)
    local data = forest and forest:getData()
    if data then
      local box = Box3F()
      box.minExtents = vec3(p0.x - REACH, p0.y - REACH, p0.z - 400)
      box.maxExtents = vec3(p0.x + REACH, p0.y + REACH, p0.z + 400)
      for _, item in ipairs(data:getItemsBox(box) or {}) do
        local d = item:getData()
        local shape = d and tostring(d:getField('shapeFile', 0)) or ''
        local base = shape:match('([^/]+)%.dae$') or ''
        -- the boulders and blocks a car can meet (not rubble, outcrops or a cliff's sheets)
        if base:find('s_rocks_desert_large_', 1, true) or base:find('s_rocks_desert_collection_', 1, true) then
          local p = item:getPosition()
          local okS, s = pcall(function() return item:getScale() end)
          s = okS and tonumber(s) or 1
          -- its size from the kit's own table (groundkit.lua M.SHAPE: reach, low, high a unit copy)
          local S = KIT and KIT.SHAPE and KIT.SHAPE[base] or {}
          local size = 2 * (S.reach or 1) * s
          local height = (S.high or 1) * s
          R.stones = R.stones + 1
          if height > .6 and size < 12 then
            stones[#stones + 1] = {p = vec3(p.x, p.y, p.z), shape = base, size = size, height = height,
              collidable = tostring(d:getField('collidable', 0)), dist = (vec3(p.x, p.y, 0) - vec3(p0.x, p0.y, 0)):length()}
          end
        end
      end
    end
  end
end)
table.sort(stones, function(a, b) return a.dist < b.dist end)
if #stones == 0 then return R end

local function groundAt(x, y, z)
  local d = castRayStatic(vec3(x, y, z + 60), vec3(0, 0, -1), 200)
  return d and d < 200 and (z + 60 - d) or nil
end
local function r1(v) return v and math.floor(v * 10 + .5) / 10 end
-- the stone's top over the ground round it, and its flattest side
local usable = {}
for n, s in ipairs(stones) do
  if n > 12 then break end
  local top = groundAt(s.p.x, s.p.y, s.p.z + 10)
  local low, side, best = math.huge, nil, math.huge
  for a = 0, 7 do
    local d = vec3(math.cos(a * math.pi / 4), math.sin(a * math.pi / 4), 0)
    local e = groundAt(s.p.x + d.x * (s.size / 2 + 1.5), s.p.y + d.y * (s.size / 2 + 1.5), s.p.z)
    local f = groundAt(s.p.x + d.x * GAP, s.p.y + d.y * GAP, s.p.z)
    if e then low = math.min(low, e) end
    if e and f and math.abs(f - e) < best then best, side = math.abs(f - e), d end
  end
  s.rise = top and low < math.huge and top - low or nil
  R.rises[#R.rises + 1] = {shape = s.shape, size = r1(s.size), height = r1(s.height), rise = r1(s.rise), flat = r1(best)}
  if side and best <= FLAT then s.dir = vec3(-side.x, -side.y, 0); usable[#usable + 1] = s end
end
stones = usable
if #stones == 0 then return R end
local function speed()
  local v = veh:getVelocity()
  return v and math.sqrt(v.x * v.x + v.y * v.y) or 0
end
local function damage()
  local dmg = 0
  pcall(function() dmg = map.objects[veh:getID()].damage or 0 end)
  return dmg
end

local k, phase, frame, run = 0, 'next', 0, nil
local function body()
  if phase == 'next' then
    k = k + 1
    if k > math.min(TRIES, #stones) then
      veh:setPositionRotation(p0.x, p0.y, p0.z + .5, r0.x, r0.y, r0.z, r0.w)
      return R
    end
    local s = stones[k]
    -- come at it from its flattest side
    local dir = s.dir
    local fx, fy = s.p.x - dir.x * GAP, s.p.y - dir.y * GAP
    local gz = groundAt(fx, fy, s.p.z) or s.p.z
    local from = vec3(fx, fy, gz + .6)
    local hit = castRayStatic(from, dir, GAP + s.size)
    run = {shape = s.shape, size = math.floor(s.size * 10 + .5) / 10, height = math.floor(s.height * 10 + .5) / 10,
      collidable = s.collidable, rise = r1(s.rise), rayStop = hit and hit < GAP + s.size and math.floor(hit * 10 + .5) / 10 or false,
      least = math.huge, dir = dir, s = s, damage0 = damage()}
    local q = quatFromDir(dir, up)
    veh:setPositionRotation(fx, fy, gz + .4, q.x, q.y, q.z, q.w)
    veh:queueLuaCommand('recovery.startRecovering() recovery.stopRecovering()')
    phase, frame = 'settle', 0
  elseif phase == 'settle' then
    frame = frame + 1
    if frame >= 60 then phase, frame = 'push', 0 end
  elseif phase == 'push' or phase == 'coast' then
    frame = frame + 1
    local p = veh:getPosition()
    local rel = vec3(p.x - run.s.p.x, p.y - run.s.p.y, 0)
    run.least = math.min(run.least, rel:length())
    run.past = math.max(run.past or -math.huge, rel:dot(run.dir))
    if phase == 'push' then
      -- held at SPEED along the line (a push, not the engine: the car's own gears and grip are not
      -- what is tested) until its middle is 2.5 m from the stone's edge
      local v = veh:getVelocity()
      local along = v and (v.x * run.dir.x + v.y * run.dir.y) or 0
      if along < SPEED then veh:applyClusterVelocityScaleAdd(veh:getRefNodeId(), 0, run.dir.x * (SPEED - along), run.dir.y * (SPEED - along), 0) end
      if -rel:dot(run.dir) < run.s.size / 2 + 2.5 or frame >= PUSH then
        run.speedEdge, run.pushFrames = r1(speed()), frame
        phase, frame = 'coast', 0
      end
    elseif frame >= COAST then
      run.speedAfter = math.floor(speed() * 10 + .5) / 10
      run.damage = math.floor((damage() - run.damage0) + .5)
      run.least = math.floor(run.least * 10 + .5) / 10
      run.past = math.floor(run.past * 10 + .5) / 10
      -- through: the car's centre went past the stone's far side
      run.through = run.past > run.s.size / 2 + .5
      run.dir, run.s, run.damage0 = nil, nil, nil
      R.runs[#R.runs + 1] = run
      phase = 'next'
    end
  end
end

return P.task(function()
  local ok, res = pcall(body)
  if ok then return res end
  R.error = tostring(res)
  pcall(function() veh:setPositionRotation(p0.x, p0.y, p0.z + .5, r0.x, r0.y, r0.z, r0.w) end)
  return R
end)
