-- Engine facts for a ground made of one TerrainBlock a tile (2.12): several blocks side by side
-- (what each costs, whether their borders crack), a hole by layer 255, which blocks the physics
-- has, and whether the physics follows a block whose file is swapped without be:reloadCollision.
--   MB = {sky = 300, east = 900, shots = true}
-- Everything stands `sky` m over the car and `east` m east of it, away from the world's own ground.
-- turf.lua's hidden block is taken away first (as p_blocks.lua), so the first block made here is
-- the first TerrainBlock of the scene. Stills: <user>/current/screenshots/mb-<view>.png.
local MB = rawget(_G, 'MB') or {}
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local okS, S = pcall(function() return W.dbg().S end)
if not okS then S = nil end
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
if not T then return {error = 'no turf module'} end
local ffi = require('ffi')
local floor, sin, cos = math.floor, math.sin, math.cos

local car0 = veh:getPosition()
local AX, AY = floor(car0.x) + (MB.east or 900), floor(car0.y)
local BASE = floor(car0.z) + (MB.sky or 300)
local out = {base = BASE, at = {AX, AY}, blocks = {}, rays = {}, shots = {}}
local SQ = 2

-- the test relief, continuous over every block: m over BASE at a world point
local function relief(x, y, lift)
  return 20 + 6 * sin(x / 37) * cos(y / 53) + 3 * sin((x + y) / 19) + (lift or 0)
end

local land = T.landReady and T.landReady() or false
local names = {}
for i, name in ipairs(T.LAYERS) do names[i] = land and (name:gsub('^e2rTurf', 'e2rLand')) or name end
local set = land and T.LAND_SET or T.TEXTURE_SET
out.land = land

local function write(path, bytes)
  local folder = path:match('^(.*)/[^/]+$')
  if folder and FS.directoryCreate and not FS:directoryExists('/' .. folder) then FS:directoryCreate('/' .. folder, true) end
  local f = assert(io.open(path, 'wb'))
  f:write(bytes)
  f:close()
end

-- a .ter (version 9) of n samples a side for the block whose south-west corner is (x0, y0):
-- heights over z0 at range m, layer 1 (grass), 255 where hole(sx, sy) says so (square sx, sy)
local function ter(path, n, x0, y0, z0, range, lift, hole)
  local heights = ffi.new('uint16_t[?]', n * n)
  local layers = ffi.new('uint8_t[?]', n * n)
  local scale = 65535 / range
  for sy = 0, n - 1 do
    for sx = 0, n - 1 do
      local k = sy * n + sx
      local h = relief(x0 + sx * SQ, y0 + sy * SQ, lift) + BASE - z0
      heights[k] = math.max(0, math.min(65535, floor(h * scale + .5)))
      layers[k] = (hole and hole(sx, sy)) and 255 or ((floor(sx / 16) + floor(sy / 16)) % 2 == 0 and 1 or 3)
    end
  end
  local head = ffi.new('uint8_t[5]', 9, n % 256, floor(n / 256) % 256, 0, 0)
  local parts = {ffi.string(head, 5), ffi.string(heights, n * n * 2), ffi.string(layers, n * n), string.char(#names, 0, 0, 0)}
  for _, name in ipairs(names) do parts[#parts + 1] = string.char(#name) .. name end
  write(path, table.concat(parts))
end

local function hold()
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
local function r1(v) return floor(v * 10 + .5) / 10 end

local function make(name, n, x0, y0, z0, range, file)
  local t = hptimer()
  local tb = TerrainBlock and TerrainBlock() or createObject('TerrainBlock')
  tb:setName(name)
  tb:setField('baseTexSize', 0, '256')
  tb:setField('castShadows', 0, '0')
  tb:setField('squareSize', 0, tostring(SQ))
  tb:setField('maxHeight', 0, tostring(range))
  tb:setField('materialTextureSet', 0, set)
  tb:setField('terrainFile', 0, '/' .. file)
  tb.canSave = false
  tb:registerObject(name)
  scenetree.MissionGroup:addObject(tb)
  tb:setPosition(vec3(x0, y0, z0))
  local callMs = t:stop()
  return tb, callMs
end

-- the physics' ground under a point: castRayStatic from 60 m over the test relief
local function ray(x, y, lift)
  local top = BASE + relief(x, y, lift) + 60
  local d = castRayStatic(vec3(x, y, top), vec3(0, 0, -1), 200)
  local want = BASE + relief(x, y, lift)
  return d and r1(top - d - want) or 'none'
end

local co = coroutine.create(function()
  frames(10)
  T.enabled = false
  local turf = scenetree.findObject(T.NAME)
  out.turfWas = turf ~= nil
  if turf then turf:delete() end
  for _, name in ipairs({'mb_phys', 'mb_00', 'mb_10', 'mb_01', 'mb_11', 'mb_big'}) do
    local old = scenetree.findObject(name)
    if old then old:delete() end
  end
  frames(10)
  local z0, range = BASE, 64

  -- 1. the physics block first: 256 samples a side, south of the tile blocks
  local px0, py0 = AX, AY - 1200
  ter('e2r_stream/lab/mb_phys_1.ter', 256, px0, py0, z0, range, 0)
  local phys, ms = make('mb_phys', 256, px0, py0, z0, range, 'e2r_stream/lab/mb_phys_1.ter')
  out.blocks.phys = {callMs = r1(ms), frameMs = r1(frames(6))}

  -- 2. four tile blocks of 256 samples (510 m) on a 500 m pitch: each one's last 5 squares a
  -- side (the 10 m over its neighbour) are holes; a 40 m hole in the middle of mb_10
  for _, ij in ipairs({{0, 0}, {1, 0}, {0, 1}, {1, 1}}) do
    local i, j = ij[1], ij[2]
    local name = string.format('mb_%d%d', i, j)
    local x0, y0 = AX + i * 500, AY + j * 500
    local file = 'e2r_stream/lab/' .. name .. '_1.ter'
    local tw = hptimer()
    ter(file, 256, x0, y0, z0, range, 0, function(sx, sy)
      if sx >= 250 or sy >= 250 then return true end
      return i == 1 and j == 0 and sx >= 115 and sx < 135 and sy >= 115 and sy < 135
    end)
    local writeMs = tw:stop()
    local _, callMs = make(name, 256, x0, y0, z0, range, file)
    out.blocks[name] = {writeMs = r1(writeMs), callMs = r1(callMs), frameMs = r1(frames(6))}
  end

  -- 3. a 1024 block (as turf.lua's ground block), far to the north
  local bx0, by0 = AX, AY + 1500
  local tw = hptimer()
  ter('e2r_stream/lab/mb_big_1.ter', 1024, bx0, by0, z0, range, 0)
  local bigWrite = tw:stop()
  local big, bigCall = make('mb_big', 1024, bx0, by0, z0, range, 'e2r_stream/lab/mb_big_1.ter')
  out.blocks.big = {writeMs = r1(bigWrite), callMs = r1(bigCall), frameMs = r1(frames(6))}

  frames(20)
  local t = hptimer()
  be:reloadCollision()
  out.reloadMs = r1(t:stop())
  frames(20)
  -- which blocks the physics has after a rebuild
  out.rays.afterReload = {
    phys = ray(px0 + 255, py0 + 255), b00 = ray(AX + 250, AY + 250), b10 = ray(AX + 760, AY + 200),
    hole10 = ray(AX + 500 + 250, AY + 250), b11 = ray(AX + 760, AY + 760), big = ray(bx0 + 1000, by0 + 1000)}

  -- 4. the physics block's file swapped (+3 m), its place set first, then the file (BeamNG.Earth's order)
  ter('e2r_stream/lab/mb_phys_2.ter', 256, px0, py0, z0, range, 3)
  t = hptimer()
  phys:setPosition(vec3(px0, py0, z0))
  phys:setField('terrainFile', 0, '/e2r_stream/lab/mb_phys_2.ter')
  phys:postApply()
  out.swapPhys = {callMs = r1(t:stop()), frameMs = r1(frames(3))}
  out.rays.afterSwap = {lift3 = ray(px0 + 255, py0 + 255, 3), lift0 = ray(px0 + 255, py0 + 255, 0)}
  frames(30)
  out.rays.afterSwap30 = {lift3 = ray(px0 + 255, py0 + 255, 3), lift0 = ray(px0 + 255, py0 + 255, 0)}

  -- 5. moved 100 m east by setPosition alone, then the file again after it (turf.lua's order)
  t = hptimer()
  phys:setPosition(vec3(px0 + 100, py0, z0))
  out.movePhys = {callMs = r1(t:stop()), frameMs = r1(frames(3))}
  -- (the relief is a function of the world point: the block moved, its heights did not)
  out.rays.afterMove = {old = ray(px0 + 30, py0 + 255, 3), new = ray(px0 + 400 + 30, py0 + 255, 3)}
  ter('e2r_stream/lab/mb_phys_3.ter', 256, px0 + 100, py0, z0, range, 6)
  t = hptimer()
  phys:setField('terrainFile', 0, '/e2r_stream/lab/mb_phys_3.ter')
  phys:postApply()
  phys:setPosition(vec3(px0 + 100, py0, z0))
  out.swapAfter = {callMs = r1(t:stop()), frameMs = r1(frames(3))}
  out.rays.afterSwapThenPos = {lift6 = ray(px0 + 355, py0 + 255, 6), lift3 = ray(px0 + 355, py0 + 255, 3)}

  -- 6. a tile block swapped in place (its next version): the cost of a 256 swap, drawn
  ter('e2r_stream/lab/mb_11_2.ter', 256, AX + 500, AY + 500, z0, range, 2, function(sx, sy) return sx >= 250 or sy >= 250 end)
  local b11 = scenetree.findObject('mb_11')
  t = hptimer()
  b11:setField('terrainFile', 0, '/e2r_stream/lab/mb_11_2.ter')
  b11:postApply()
  out.swap256 = {callMs = r1(t:stop()), frameMs = r1(frames(3))}
  -- 7. the 1024 block swapped
  ter('e2r_stream/lab/mb_big_2.ter', 1024, bx0, by0, z0, range, 2)
  t = hptimer()
  big:setField('terrainFile', 0, '/e2r_stream/lab/mb_big_2.ter')
  big:postApply()
  out.swap1024 = {callMs = r1(t:stop()), frameMs = r1(frames(3))}
  frames(20)

  if MB.shots ~= false then
    pcall(function()
      local tod = core_environment.getTimeOfDay()
      tod.time, tod.play = .9, false
      core_environment.setTimeOfDay(tod)
    end)
    pcall(function() commands.setFreeCamera() end)
    pcall(function() extensions.ui_visibility.setCef(false) end)
    local cx, cy = AX + 500, AY + 500
    local views = {
      {'corner-near', {cx - 40, cy - 60, 30}, {cx, cy, 18}},
      {'corner-far', {cx - 300, cy - 420, 90}, {cx, cy, 20}},
      {'seam-low', {cx - 250, cy - 6, 25}, {cx + 200, cy - 2, 20}},
      {'hole-top', {AX + 750, AY + 180, 120}, {AX + 750, AY + 250, 20}},
      {'overview', {AX - 400, AY - 400, 400}, {AX + 500, AY + 500, 20}},
    }
    for _, v in ipairs(views) do
      local cam = vec3(v[2][1], v[2][2], BASE + v[2][3])
      local look = vec3(v[3][1], v[3][2], BASE + v[3][3])
      local q = quatFromDir(look - cam, vec3(0, 0, 1))
      core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
      frames(120)
      local name = 'mb-' .. v[1]
      createScreenshot2({filename = 'screenshots/' .. name, writeJPG = false, superSampling = 1})
      out.shots[#out.shots + 1] = name
      frames(40)
    end
    pcall(function() extensions.ui_visibility.setCef(true) end)
    pcall(function() commands.setGameCamera() end)
  end
  return out
end)

return P.task(function(dt, ms)
  local ok, value = coroutine.resume(co, dt, ms)
  if not ok then return {error = tostring(value), partial = out} end
  if coroutine.status(co) == 'dead' then return value or out end
  return nil
end)
