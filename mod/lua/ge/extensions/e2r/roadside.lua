-- The road's edge from ready-made pieces (15.12, the user: build the ground near the car from
-- small pieces as the game's own maps do, instead of working out new geometry for every tile).
--
-- BeamNG 0.41's Snowy Mountain lays its roadsides this way. The ground is one heightmap; where a
-- heightmap cannot make detail (the seam of the road and the land, the crest of a cut) there are
-- modelled pieces set along a spline as plain rigid copies, one overlapping the next: the level
-- has 2 600 drain pieces and 1 200 overhangs of ten shapes. The numbers here are read from that
-- level's own files (road_sessions/splines*.json, the Mesh Spline tool's settings):
--   a drain piece is 6.04 m long and 3.2 m deep; its middle 4 m is the body, a metre at either
--   end sinks into the ground. The tool lays one every 4.04 m (Spacing -2: two metres of each
--   lie under its neighbours), the two shapes a and b in turn, the piece's own +y away from the
--   road, its origin 0.7 m past the paving's edge (median of 930 pieces against the road's width).
-- The shapes are the game's (/assets/meshes/props/nature, in every install of 0.41) and stay
-- there: this module only names them. Their materials are defined by the Snowy Mountain level,
-- so world.lua loads those files at a landing (M.MATERIALS), as it does the stock trees'.
--
-- The generator (in a worker VM too) calls M.chord for every chord of a carriageway's open edge
-- and gets items for the Forest: no vertex is made, no shape file is written, and the engine
-- draws the copies as instances with the artists' own detail levels.
local M = {}

local DIR = '/assets/meshes/props/nature/'

-- period: metres of road a piece takes; out: its origin past the paving's edge (the level's own
-- 0.7 m leaves room for its baked road's chamfer; ours has none, so the piece's lip, 0.34 m
-- behind its origin, lies just under the paving's edge); half: half its length; deep: how far
-- past its origin it reaches (the clearance probes); rise: what its own far edge stands over its
-- lip, a metre of reach (measured: 0.40 m at 2.87): on level land the piece is rolled down by it
M.KIT = {
  drain_grass = {period = 4.04, out = .3, half = 3.0, deep = 2.87, rise = .14,
    shapes = {DIR .. 's_road_side_drain_dirt/s_road_side_drain_grass_4m_a.dae',
      DIR .. 's_road_side_drain_dirt/s_road_side_drain_grass_4m_b.dae'}},
  drain_dirt = {period = 4.04, out = .3, half = 3.0, deep = 2.87, rise = .14,
    shapes = {DIR .. 's_road_side_drain_dirt/s_road_side_drain_dirt_4m_a.dae',
      DIR .. 's_road_side_drain_dirt/s_road_side_drain_dirt_4m_b.dae'}},
}
-- the piece for the land beside the road (generator.lua's surface kinds); nothing where no piece
-- of the kit looks like the land (sand, rock, snow: their own pieces are not made yet)
M.COVER = {ground = 'drain_grass', meadow = 'drain_grass', park = 'drain_grass', farmland = 'drain_grass',
  residential = 'drain_grass', yard = 'drain_grass', scrub = 'drain_grass', heath = 'drain_grass',
  forest = 'drain_dirt'}
-- the materials of the shapes, by the level that defines them (world.lua, at a landing)
M.MATERIALS = {'/levels/snowy_mountain/art/shapes/roads/main.materials.json',
  '/levels/snowy_mountain/art/shapes/misc/main.materials.json'}
-- lean, fall: the land beside the road a piece lies on, rise per metre across (steeper up: a
-- cut's face; lower than `fall`: an embankment, whose ditch is at its foot, not at the paving);
-- grade: the steepest road; road: the worst surface grade of a road that has them; built: the
-- built-up share of the place at most (a town's roadside is kerbs, fences and gates);
-- most: pieces a tile at most; solid: a piece collides, by the collision mesh its artists gave it
-- (the ground under it is cut away, M.GROUND: without it the wheels stood 0.7 m under the grass)
M.RULE = {lean = .3, fall = -.1, grade = .22, road = 1, built = .12, most = 700, solid = true}

-- Whether the game has the kit (0.41 and later). FS is the game's; without it (a bench) nil.
function M.present()
  if M.have == nil then
    -- (the game's globals are not raw fields of _G; a VM without the game has none at all)
    local ok, fs = pcall(function() return FS end)
    if not ok or not fs then return nil end
    local shape = M.KIT.drain_grass.shapes[1]
    M.have = (fs:fileExists(shape) or fs:fileExists((shape:gsub('%.dae$', '.cdae')))) and true or false
  end
  return M.have
end
-- What a tile is built with (native.lua's options.roadsideKit): the player's switch, the
-- console's E2R_ROADSIDE, else M.DEFAULT; never without the shapes.
M.DEFAULT = false
function M.wanted(switch)
  local on = switch
  if on == nil then
    local ok, global = pcall(function() return E2R_ROADSIDE end)
    if ok then on = global end
  end
  if on == nil then on = M.DEFAULT end
  return on and M.present() and true or false
end

-- The pieces of one chord of an open edge.
--   a, b: the paving's edge at the chord's ends {x, y, z}; oa, ob: the verge's outer corners
--   (they give the way out from the road); d0, d1: the road's own distance at the ends (the same
--   in every tile that draws the road, so a piece stands at the same place whichever tile owns it).
--   ctx.mine(x, y): the tile owns the point; ctx.kindAt(x, y): the land's kind there, nil for none;
--   ctx.height(x, y): the ground; ctx.blocked(x, y): paving, water or anything a piece must not
--   lie on;
--   ctx.put(piece): {x, y, z, shape =, yaw =, pitch =, roll =, hx =, hy =, kind =, d =, mine =}: yaw as
--   the engine turns an item (its x axis to (cos, -sin) = (hx, hy)), pitch up along the piece's
--   x, roll up along its y (away from the road). A piece of the tile beside this one is put too
--   (mine = false): the ground under it is this tile's as well.
-- Returns how many it put.
function M.chord(a, b, oa, ob, d0, d1, ctx)
  local R = M.RULE
  local dx, dy = b[1] - a[1], b[2] - a[2]
  local len = math.sqrt(dx * dx + dy * dy)
  if len < 1e-6 or d1 - d0 < 1e-6 then return 0 end
  local grade = (b[3] - a[3]) / len
  if math.abs(grade) > R.grade then return 0 end
  local put = 0
  -- one period for every kind yet: a station is a whole number of periods of the road's distance
  local period = M.KIT.drain_grass.period
  for n = math.ceil(d0 / period - 1e-9), math.huge do
    local d = n * period
    if d >= d1 then break end
    local t = (d - d0) / (d1 - d0)
    local ex, ey, ez = a[1] + dx * t, a[2] + dy * t, a[3] + (b[3] - a[3]) * t
    local ux, uy = oa[1] + (ob[1] - oa[1]) * t - ex, oa[2] + (ob[2] - oa[2]) * t - ey
    local w = math.sqrt(ux * ux + uy * uy)
    local kind = w > .3 and M.KIT[M.COVER[ctx.kindAt(ex + ux / w * 2, ey + uy / w * 2) or ''] or '']
    if kind then
      ux, uy = ux / w, uy / w
      local reach = kind.out + kind.deep
      local lean = (ctx.height(ex + ux * reach, ey + uy * reach) - ez) / reach
      if lean <= R.lean and lean >= R.fall then
        local x, y = ex + ux * kind.out, ey + uy * kind.out
        -- the piece's own x: its length, with +y away from the road to its left
        local hx, hy = uy, -ux
        -- (five places along it, 1.4 m apart: a footpath across the verge is no narrower)
        local clear = true
        for i = -2, 2 do
          local px, py = x + hx * kind.half * .465 * i, y + hy * kind.half * .465 * i
          if ctx.blocked(px + ux * .15, py + uy * .15) or ctx.blocked(px + ux * kind.deep * .8, py + uy * kind.deep * .8) then
            clear = false
            break
          end
        end
        if clear then
          -- (the chord's direction along the piece's x: with it on the right side, against it on the left)
          local along = (hx * dx + hy * dy) / len
          ctx.put({x, y, ez, shape = kind.shapes[n % #kind.shapes + 1], kind = kind, hx = hx, hy = hy, d = d,
            yaw = math.atan2(-hy, hx), pitch = math.atan(grade * along), roll = math.atan(lean - kind.rise),
            mine = ctx.mine(x, y) and true or false})
          put = put + 1
        end
      end
    end
  end
  return put
end

-- The ground under the pieces. The level the kit comes from has its terrain cut away under its
-- roadsides; ours lies level with the verge, and a piece set into it showed only its lip (15.12,
-- the first look in the game). So the engine's block (generator.lua VEG.groundGridSample) lies
-- `sink` m lower under a piece: along it within `body` m of its middle, fading to `tail` (the
-- piece's ends dive under the ground themselves); across it, measured from its origin, from
-- near[1] to near[2] (under the paving's edge) and from far[1] to far[2], where the piece's far
-- edge comes back up to the land. The block's samples are 2 m apart, so the hollow is wider and
-- shallower than these numbers: they are chosen for the piece to clear it at any place of the
-- samples. cover: metres of road either way of a piece's station that it takes from the verge.
M.GROUND = {sink = .8, body = 2.1, tail = 3.1, near = {-.6, -.1}, far = {1.0, 2.2}, cover = 2.1, bin = 10}

-- The pieces by 10 m bin (every bin a piece's hollow reaches).
function M.bins(pieces)
  local G, bins = M.GROUND, {}
  local floor = math.floor
  for _, p in ipairs(pieces) do
    local r = G.tail + G.far[2]
    for bx = floor((p[1] - r) / G.bin), floor((p[1] + r) / G.bin) do
      for by = floor((p[2] - r) / G.bin), floor((p[2] + r) / G.bin) do
        local key = (bx + 32768) * 65536 + by + 32768
        local bin = bins[key]
        if not bin then bin = {}; bins[key] = bin end
        bin[#bin + 1] = p
      end
    end
  end
  return bins
end
-- Metres the ground lies lower at (x, y) for the pieces of M.bins.
function M.sinkAt(bins, x, y)
  local G = M.GROUND
  local bin = bins[(math.floor(x / G.bin) + 32768) * 65536 + math.floor(y / G.bin) + 32768]
  if not bin then return 0 end
  local best = 0
  for k = 1, #bin do
    local p = bin[k]
    local dx, dy = x - p[1], y - p[2]
    local px = dx * p.hx + dy * p.hy
    if px < 0 then px = -px end
    if px < G.tail then
      -- (the piece's +y, away from the road, is (-hy, hx))
      local py = dy * p.hx - dx * p.hy
      if py > G.near[1] and py < G.far[2] then
        local w = px <= G.body and 1 or (G.tail - px) / (G.tail - G.body)
        if py < G.near[2] then w = w * (py - G.near[1]) / (G.near[2] - G.near[1])
        elseif py > G.far[1] then w = w * (G.far[2] - py) / (G.far[2] - G.far[1]) end
        if w > best then best = w end
      end
    end
  end
  return best * G.sink
end
-- The parts of a chord [d0, d1] of the road's distance that no piece of `stations` (their
-- distances along the road) takes from the verge: a list of {from, to}; the whole chord when none.
function M.uncovered(stations, d0, d1)
  local c = M.GROUND.cover
  local taken = {}
  for _, d in ipairs(stations) do
    if d + c > d0 and d - c < d1 then taken[#taken + 1] = d end
  end
  if #taken == 0 then return {{d0, d1}} end
  table.sort(taken)
  local out, at = {}, d0
  for _, d in ipairs(taken) do
    if d - c > at + .05 then out[#out + 1] = {at, d - c} end
    at = math.max(at, d + c)
  end
  if d1 > at + .05 then out[#out + 1] = {at, d1} end
  return out
end

return M
