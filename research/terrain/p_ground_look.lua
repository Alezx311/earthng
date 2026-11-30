-- The land on the terrain block (turf.lua M.GROUND): what it is in the game and how it looks.
-- (test_world.py --manual --probe --ground-block --near-m 250, landed; research/terrain/session.sh):
--   python earthng/probe.py --user <out>/user --timeout 400 -f research/terrain/p_ground_look.lua
-- Waits until the block stands and nothing is being gathered for CALM s (WAIT s at most), reports
-- the turf's own numbers and the frames, then takes stills round the car into
-- <user>/current/screenshots/ground-<view>.png.
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local okS, S = pcall(function() return W.dbg().S end)
if not okS then S = nil end
local CALM, WAIT = 12, 150
-- {name, camera back / side / up of the car, target back / side / up}
local VIEWS = {
  {'car', 9, 2.5, 2.8, -20, 0, .5},
  {'low', -6, 7, 1.3, -40, -12, .6},
  {'side', 0, 25, 6, 0, -30, 0},
  {'high', 70, 0, 45, -60, 0, 0},
  {'top', 6, 0, 220, 0, 0, 0},
  {'far', 260, 40, 130, -300, 0, 0},
}
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
local p0, d0 = veh:getPosition(), veh:getDirectionVector()
local f = vec3(d0.x, d0.y, 0):normalized()
local r = vec3(f.y, -f.x, 0)
local function at(back, side, up) return vec3(p0.x - f.x * back + r.x * side, p0.y - f.y * back + r.y * side, p0.z + up) end

local out = {shots = {}}
local started, lastBusy, phase, vi, mark = P.now(), P.now(), 'wait', 0, 0
local lastMoves = -1
return P.task(function()
  local now = P.now()
  if phase == 'wait' then
    local st = T.stats or {}
    local block = T.dbgBlock and T.dbgBlock()
    local moves = (st.moves or 0) + (st.inPlace or 0) + (st.refreshed or 0)
    if not block or moves ~= lastMoves then lastBusy, lastMoves = now, moves end
    if (block and now - lastBusy >= CALM) or now - started >= WAIT then
      out.waited = math.floor(now - started)
      out.ground = T.GROUND
      out.stats = {}
      for k, v in pairs(st) do if type(v) ~= 'table' or k == 'log' or k == 'gatherS' then out.stats[k] = v end end
      if block then
        out.block = {x0 = block.x0, y0 = block.y0, base = block.base, range = block.range, seq = block.seq, n = T.N,
          carDx = math.floor(p0.x - block.x0), carDy = math.floor(p0.y - block.y0)}
      end
      local tb = scenetree.findObject(T.NAME)
      out.object = tb and true or false
      out.frames = P.frames(600)
      out.tiles = S and (function() local n = 0; for _ in pairs(S.tiles or {}) do n = n + 1 end; return n end)() or nil
      phase, mark = 'cam', now
      pcall(function() commands.setFreeCamera() end)
      pcall(function() extensions.ui_visibility.setCef(false) end)
    end
    return nil
  end
  if phase == 'cam' then
    vi = vi + 1
    local v = VIEWS[vi]
    if not v then
      pcall(function() extensions.ui_visibility.setCef(true) end)
      pcall(function() commands.setGameCamera() end)
      return out
    end
    local cam, look = at(v[2], v[3], v[4]), at(v[5], v[6], v[7])
    local q = quatFromDir(look - cam, vec3(0, 0, 1))
    core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
    phase, mark = 'settle', now
    return nil
  end
  if phase == 'settle' then
    if now - mark > 2.5 then
      local name = 'ground-' .. VIEWS[vi][1]
      createScreenshot2({filename = 'screenshots/' .. name, writeJPG = false, superSampling = 1})
      out.shots[#out.shots + 1] = name
      phase, mark = 'shot', now
    end
    return nil
  end
  if phase == 'shot' then
    if now - mark > 1 then phase = 'cam' end
    return nil
  end
end)
