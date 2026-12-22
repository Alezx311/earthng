-- The colour of a place's bare open land, measured (earthng/tools/bare_colour.py, red rocks 17.12): the
-- Sentinel-2 composite's bare pixels round each cell of a degree (~2 km), with how many there are,
-- the share of the land they are and their spread. A layer is a mod of its own, one file a degree
-- (/earthng/groundcolour/N36W111.json); nothing of it lives in a pack, so any pack over that degree
-- reads the same numbers. No file, or too few bare pixels: nothing (the place keeps its palette).
--
-- Why: the palette of a place (palette.lua) is a blend of reference places up to 700 km off.
-- Monument Valley's sand and rock were Flagstaff's, Sonora's and Las Vegas's beige-grey, where its
-- floor from space is red-orange; a regional guess cannot know a red floor 100 km wide, the picture
-- does. A colour enters only where the picture is sure of it: many bare pixels, a good share of the
-- land, one colour among them (a narrow spread of red minus blue).
--
-- Pure apart from M.readJson: M.at(lon, lat) -> {r, g, b (sRGB 0-255), conf (0..1), share (0..1),
-- wall} or nil. share: how much of the land is bare (the cells' share, weighted alike). wall: where
-- the layer has the walls' own colour (bare_colour.py --walls: bare pixels on slopes past 35 deg),
-- {r, g, b, conf}, conf by how many wall pixels there are, whatever the floor's share; nil without.
local M = {}

M.SCHEMA = 'earthng-bare-colour-v1'
M.DIR = '/earthng/groundcolour/'
-- confidence: from [1] to [2] bare pixels in a cell's window, of the land's share [1]..[2], a
-- spread of red minus blue (sRGB) under [1] (sure) to [2] (none: two grounds side by side)
M.CONF = {bare = {60, 400}, share = {.04, .2}, rb = {28, 60}}
-- a wall colour's confidence: from [1] to [2] bare wall pixels in a cell's window
M.WALL = {6, 60}

local tiles = {}   -- tile name -> its table, or false (none)

M.readJson = function(path)
  local ok, d = pcall(jsonReadFile, path)
  return ok and type(d) == 'table' and d or nil
end

local floor = math.floor

local function clamp(v) return v < 0 and 0 or (v > 1 and 1 or v) end
local function smooth(a, b, v)
  local t = clamp((v - a) / (b - a))
  return t * t * (3 - 2 * t)
end

-- 'N36W111' for the degree whose south-west corner is (lat, lon) (whole degrees)
function M.name(la, lo)
  return string.format('%s%02d%s%03d', la >= 0 and 'N' or 'S', math.abs(la), lo >= 0 and 'E' or 'W', math.abs(lo))
end

-- forget what was read (a new session, the tests)
function M.reset() tiles = {} end

function M.tile(la, lo)
  local key = M.name(la, lo)
  local hit = tiles[key]
  if hit ~= nil then return hit or nil end
  local d = M.readJson(M.DIR .. key .. '.json')
  if type(d) ~= 'table' or d.schema ~= M.SCHEMA or type(d.data) ~= 'table' or type(d.cells) ~= 'number' then
    tiles[key] = false
    return nil
  end
  tiles[key] = d
  return d
end

-- A cell's confidence (0..1) from its numbers {r, g, b, bare, share, rbIqr, lumIqr}
function M.confOf(c)
  if type(c) ~= 'table' or type(c[4]) ~= 'number' then return 0 end
  local C = M.CONF
  return smooth(C.bare[1], C.bare[2], c[4]) * smooth(C.share[1], C.share[2], c[5] or 0)
    * (1 - smooth(C.rb[1], C.rb[2], c[6] or 0))
end

-- the cell (gi, gj) of the world lattice of 1/cells degree (cells of the tile it falls in)
local function cellAt(gi, gj, n)
  local la, lo = floor(gj / n), floor(gi / n)
  local d = M.tile(la, lo)
  if not d or d.cells ~= n then return nil end
  local c = d.data[(gj - la * n) * n + (gi - lo * n) + 1]
  return type(c) == 'table' and c or nil
end

-- A cell's wall colour's confidence (0..1): {..., wallR, wallG, wallB, wall} past the floor's seven
function M.wallConfOf(c)
  if type(c) ~= 'table' or type(c[8]) ~= 'number' or type(c[11]) ~= 'number' then return 0 end
  return smooth(M.WALL[1], M.WALL[2], c[11])
end

-- The bare land's colour at (lon, lat): bilinear between the four nearest cells' centres, each
-- weighted by its confidence; conf the weights' bilinear sum. The walls' the same way by theirs. nil
-- where no cell has either (a wall with no sure floor: the wall's colour, conf 0, share 0).
function M.at(lon, lat, n)
  if type(lon) ~= 'number' or type(lat) ~= 'number' then return nil end
  if n == nil then
    local d = M.tile(floor(lat), floor(lon))
    n = d and d.cells
    if not n then return nil end
  end
  local fx, fy = lon * n - .5, lat * n - .5
  local i0, j0 = floor(fx), floor(fy)
  local tx, ty = fx - i0, fy - j0
  local acc, wsum, conf, share = {0, 0, 0}, 0, 0, 0
  local wacc, wwsum = {0, 0, 0}, 0
  for dj = 0, 1 do
    for di = 0, 1 do
      local w = (di == 0 and 1 - tx or tx) * (dj == 0 and 1 - ty or ty)
      local c = w > 0 and cellAt(i0 + di, j0 + dj, n)
      local k = c and M.confOf(c) or 0
      if k > 0 then
        for i = 1, 3 do acc[i] = acc[i] + c[i] * w * k end
        share = share + (tonumber(c[5]) or 0) * w * k
        wsum, conf = wsum + w * k, conf + w * k
      end
      local kw = c and M.wallConfOf(c) or 0
      if kw > 0 then
        for i = 1, 3 do wacc[i] = wacc[i] + c[7 + i] * w * kw end
        wwsum = wwsum + w * kw
      end
    end
  end
  local wall = wwsum > 0 and {wacc[1] / wwsum, wacc[2] / wwsum, wacc[3] / wwsum, conf = clamp(wwsum)} or nil
  if wsum <= 0 then
    return wall and {wall[1], wall[2], wall[3], conf = 0, share = 0, wall = wall} or nil
  end
  return {acc[1] / wsum, acc[2] / wsum, acc[3] / wsum, conf = conf, share = clamp(share / wsum), wall = wall}
end

return M
