-- One description of a place's ground, for the land, the rock and the plants (15.12, the atlas
-- night). The rule of the transition: on a convex brow and a steep wall the rock is bare; below
-- the place where a wall's slope eases the debris spreads in a fan; in a concave sheltered strip
-- the ground is darker where there is water and the plants gather in groups; on a ridge they are
-- low, in a sheltered pocket taller.
--
-- Pure: M.at(ground, x, y, o) reads the ground's height function round a point and answers numbers
-- 0..1 (all of them functions of the world position and o, so neighbouring tiles agree):
--   rock     the bedrock showing (a steep face, a sharp convex brow)
--   debris   the scree that gathers under a wall, where the slope eases (the fan opens downwards)
--   shelter  how concave the place is over 40 and 120 m (a hollow, a gully, a valley floor)
--   shade    a slope facing the pole (north of the equator: north), for its share of the sun
--   moist    shelter, shade and water nearby, less on a steep or convex slope
--   trees    the share of the land's trees a place holds about the tree line (1 under it): the line
--            climbs in shelter and drops on a ridge and over rock, so it is torn, not a contour
--   stature  how tall those trees grow (1 well under the line, low over it: crooked pines, scrub)
--   lift     metres the tree line stands over the climate's here (up in shelter and on a sunny
--            face, down on a ridge, over rock)
--   cool     metres to add to the height when choosing a mountain wood's belt: a shaded, moist
--            hollow and a high basin's floor are the spruce's lower than a sunny brow (the
--            Carpathian beech belt's spruce comes down along the cold valleys and round Synevyr's
--            bowl); an artistic hypothesis of the night, not measured
--   basin    m the ground 500 m round stands over the place (the floor of a basin: over 0)
--   slope    deg over 80 m (the biome's base); wall: the steepest slope over 40-160 m upslope
--   rslope   deg over 500 m (the land's own); scarp: 0..1, a band much steeper than that land
--            (M.SCARP), or the wall under a plateau's brink (brink; only the ground's rule reads
--            them, groundrule.lua)
--   brink    0..1, a steep place under the edge of a plateau (M.BRINK): uphill it breaks into
--            land much gentler than itself that keeps up, neither falling away (a ridge's crest)
--            nor climbing on as steep (a long mountainside); the band under the edge is the crag
--            (Quiraing's basalt under the Trotternish moor, 16.12: the DEM smooths its 100 m face
--            to 35 deg under the moor's 20). Only with o.brink (options.groundBrink). Its round 5
--            failed (Mu Cang Chai's hills, the negative control, gained 1.2 points of stone, the
--            limit 1: off by default, 6c478eb); round 6 (17.12, out/ground-world-20261216/
--            brink6-expect.md) passed: Mu Cang Chai's layers unchanged to the eye in game, Madeira
--            +0.13 points of stone, the Transfagarasan +0.39 on its cirque walls alone. Its cost
--            did not: Glen Coe's tiles (much steep land, every node walks up to 9 samples uphill)
--            took 4-7 % more at p50 with it, over the plan's 5 %. Off unless asked.
--
-- The numbers are not measured: they are the rule's own scales, written so a test can hold them.
-- The callers (generator.lua bio.site) keep one answer per node of a world-anchored 16 m lattice
-- (the flora's stands' squares) and read it bilinearly.
local M = {}

M.STEP = 16
-- the cross-section: the base of the slope (half of it each side), the two rings of curvature
M.BASE, M.NEAR, M.FAR = 40, 40, 120
-- the basin's ring: how far a place lies under the land round it (cold air gathers in a high basin)
M.BASIN = 500
-- the land's own slope round a place: over 2 x REGION m. A scarp: a band SCARP[1..2] deg steeper
-- than that land, itself SCARP[3..4] deg (16.12): an escarpment the DEM smooths to 30 deg (the
-- Quiraing's basalt step over gentle moor) is a crag all the same, a long even mountainside
-- (Glen Coe's 35 deg slopes under 30 deg land) is not.
M.REGION = 250
M.SCARP = {8, 16, 22, 30}
-- the brink: walked uphill by `step` m up to `reach` m, the edge is where a step's slope falls `drop`
-- deg under the place's own (or under `flat`); past it, over `run` m, the land neither falls more
-- than `fall` m nor climbs as steep as the edge's step; the wall bares within band[1] m under the
-- edge, fading out at band[2] m
M.BRINK = {reach = 288, step = 32, drop = 12, flat = 12, run = 240, fall = 15, band = {100, 220}}
-- uphill samples for the wall over a place
M.UP = {40, 80, 120, 160}
-- thresholds (deg, m)
M.ROCK = {34, 50}          -- a face from 34 deg bares, from 50 it is all rock
M.BROW = {2, 10}           -- m a place stands over its 40 m ring: a brow bares from 2, fully at 10
M.WALL = {42, 60}          -- the wall over a place: from 42 deg it sheds debris, fully from 60
M.FAN = {12, 40}           -- the debris lies on slopes between these (deg), most at the middle
M.LINE = {up = 120, down = 100, rock = 120, fade = 110, pocket = 40}

local function clamp(v) return v < 0 and 0 or (v > 1 and 1 or v) end
local function smooth(a, b, v)
  local t = clamp((v - a) / (b - a))
  return t * t * (3 - 2 * t)
end
M.smooth = smooth

local function slopeDeg(dz, run) return math.deg(math.atan(math.abs(dz) / run)) end

-- ground(x, y): the height (nil off the land: the answer is nil then). o: {treeline (m over the
-- sea, nil: no mountain), sea (the height of the sea in ground metres), south (the southern
-- hemisphere), wet (water within reach: a number 0..1 or a bool), brink (the brink is wanted)}.
function M.at(ground, x, y, o)
  o = o or {}
  local z = ground(x, y)
  if not z then return nil end
  local b = M.BASE
  local ze, zw, zn, zs = ground(x + b, y), ground(x - b, y), ground(x, y + b), ground(x, y - b)
  if not (ze and zw and zn and zs) then return nil end
  local gx, gy = (ze - zw) / (2 * b), (zn - zs) / (2 * b)
  local grade = math.sqrt(gx * gx + gy * gy)
  local slope = math.deg(math.atan(grade))
  -- curvature: the mean of the rings over the point's own height (over 0: a hollow)
  local near = (ze + zw + zn + zs) / 4 - z
  local far, n = 0, 0
  local r = M.FAR
  for k = 0, 7 do
    local a = k * math.pi / 4
    local h = ground(x + r * math.cos(a), y + r * math.sin(a))
    if h then far, n = far + h, n + 1 end
  end
  far = n > 0 and far / n - z or near
  local basin, m = 0, 0
  for k = 0, 7 do
    local a = (k + .5) * math.pi / 4
    local h = ground(x + M.BASIN * math.cos(a), y + M.BASIN * math.sin(a))
    if h then basin, m = basin + h, m + 1 end
  end
  basin = m > 0 and basin / m - z or 0
  -- the land's slope over 500 m (nil ends: the place's own)
  local R = M.REGION
  local re, rw, rn, rs = ground(x + R, y), ground(x - R, y), ground(x, y + R), ground(x, y - R)
  local rslope = slope
  if re and rw and rn and rs then
    local rx, ry = (re - rw) / (2 * R), (rn - rs) / (2 * R)
    rslope = math.deg(math.atan(math.sqrt(rx * rx + ry * ry)))
  end
  local scarp = smooth(M.SCARP[1], M.SCARP[2], slope - rslope) * smooth(M.SCARP[3], M.SCARP[4], slope)
  -- the brink over a steep place: the plateau's edge within reach upslope
  local brink = 0
  local B = M.BRINK
  if o.brink and grade > 1e-3 and slope >= M.SCARP[3] then
    local ux, uy = gx / grade, gy / grade
    local last = z
    local gentle = math.tan(math.rad(math.max(B.flat, slope - B.drop)))
    for d = B.step, B.reach, B.step do
      local h = ground(x + ux * d, y + uy * d)
      if not h then break end
      if h - last < B.step * gentle then
        -- the edge, d - step m up: the land past it keeps up, neither falls nor climbs on as steep
        local e = d - B.step
        local far = ground(x + ux * (e + B.run), y + uy * (e + B.run))
        local mid = ground(x + ux * (e + B.run / 2), y + uy * (e + B.run / 2))
        if far and mid then
          local low = math.min(far, mid) - last
          local rise = math.max(far - last, (mid - last) * 2)
          if low > -B.fall and rise < B.run * gentle then
            brink = (1 - smooth(B.band[1], B.band[2], e)) * smooth(M.SCARP[3], M.SCARP[4], slope)
          end
        end
        break
      end
      last = h
    end
  end
  scarp = math.max(scarp, brink)
  -- the wall over the place: the steepest of the stretches upslope
  local wall = slope
  if grade > 1e-3 then
    local ux, uy = gx / grade, gy / grade
    local last, lastD = z, 0
    for _, d in ipairs(M.UP) do
      local h = ground(x + ux * d, y + uy * d)
      if not h then break end
      local s = slopeDeg(h - last, d - lastD)
      if h > last and s > wall then wall = s end
      last, lastD = h, d
    end
  end
  -- the sun: a slope's face towards the pole is shaded (north of the equator +y is north)
  local facing = grade > 1e-3 and gy / grade or 0           -- ground rising to the north: faces south (1)
  if o.south then facing = -facing end
  local steepness = smooth(5, 30, slope)
  local shade = clamp(.5 - .5 * facing * steepness)
  -- rock: a face, or a sharp brow on a slope
  local face = smooth(M.ROCK[1], M.ROCK[2], slope)
  local brow = smooth(M.BROW[1], M.BROW[2], -near) * smooth(18, 34, slope)
  local rock = clamp(face + brow * .7)
  -- debris: under a wall, where the slope has eased, more in a hollow; none on the face itself
  local fanMid = (M.FAN[1] + M.FAN[2]) / 2
  local onFan = 1 - smooth(0, (M.FAN[2] - M.FAN[1]) / 2, math.abs(slope - fanMid))
  local shed = smooth(M.WALL[1], M.WALL[2], wall)
  local debris = clamp(shed * onFan * (.75 + .5 * smooth(-4, 12, far)) * (1 - face))
  -- shelter: concave over 40 and 120 m
  local shelter = clamp(.5 + far / 40 + near / 12)
  local wet = o.wet == true and 1 or (type(o.wet) == 'number' and clamp(o.wet) or 0)
  local moist = clamp(.35 + .45 * (shelter - .5) * 2 + .25 * (shade - .5) * 2 + .45 * wet
    - .3 * smooth(25, 45, slope) - .35 * rock)
  -- the tree line torn by the land: higher in shelter, lower on a ridge, over rock and in the open sun
  local L = M.LINE
  local trees, stature, lift = 1, 1, 0
  if o.treeline and o.sea then
    local e = z - o.sea
    lift = L.up * (shelter - .5) * 2 - L.down * smooth(.5, .1, shelter) - L.rock * rock - 40 * (shade - .5) * 2
    local line = o.treeline + lift
    trees = smooth(line + L.fade * .5, line - L.fade * .5, e)
    -- a pocket of crooked trees over the line where the shelter is deep
    local pocket = smooth(.6, .85, shelter) * (1 - rock)
    trees = math.max(trees, pocket * smooth(line + 260, line + 60, e) * .6)
    stature = smooth(line + 40, line - 250, e)
  end
  trees = trees * (1 - rock) * (1 - .6 * debris)
  -- a cold hollow keeps the spruce lower; a sunny brow pushes it up; the floor of a basin, where
  -- the night's cold air lies, more (up to 150 m from 250 m under the ring round it)
  local cool = 220 * (moist - .45) + 120 * (shade - .5) + 80 * (shelter - .5)
    + 150 * smooth(0, 250, basin)
  return {rock = rock, debris = debris, shelter = shelter, shade = shade, moist = moist, trees = clamp(trees),
    stature = clamp(stature), lift = lift, cool = cool, slope = slope, wall = wall, near = near, far = far,
    basin = basin, rslope = rslope, scarp = scarp, brink = brink}
end

-- A lattice of answers, one per node of a STEP m world grid, read bilinearly (numbers only).
-- ground as in M.at; o a table as in M.at or function(x, y) -> such a table (a node's place:
-- its climate's tree line); post(r, x, y): the caller's own numbers added to a node's answer
-- (once a node: what a caller reads at every point of a fine lattice is cheaper read here).
-- M.lattice(...) -> read(x, y, name) (nil off the land).
function M.lattice(ground, o, step, post)
  step = step or M.STEP
  local nodes = {}
  local place = type(o) == 'function' and o or function() return o end
  local function node(i, j)
    local k = (i + 524288) * 1048576 + j + 524288
    local v = nodes[k]
    if v == nil then
      v = M.at(ground, i * step, j * step, place(i * step, j * step)) or false
      if v and post then post(v, i * step, j * step) end
      nodes[k] = v
    end
    return v
  end
  -- the last cell read: a caller reads several names at one point
  local li, lj, a, b, c, d
  return function(x, y, name)
    local fx, fy = x / step, y / step
    local i, j = math.floor(fx), math.floor(fy)
    local tx, ty = fx - i, fy - j
    if i ~= li or j ~= lj then
      a, b, c, d = node(i, j), node(i + 1, j), node(i, j + 1), node(i + 1, j + 1)
      li, lj = i, j
    end
    if not (a and b and c and d) then
      local any = a or b or c or d
      return any and any[name] or nil
    end
    return (a[name] * (1 - tx) + b[name] * tx) * (1 - ty) + (c[name] * (1 - tx) + d[name] * tx) * ty
  end
end

return M
