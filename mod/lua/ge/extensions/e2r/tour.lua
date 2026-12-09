-- The world tour of the proving ground (earthng/proving_tour.py): a straight road where another
-- city of the world stands every 100 m. The pack's manifest (country.polygon.tour) names each
-- stop's place, country and look block; here a point of the road's band learns which stop it is in
-- and where on the Earth it stands. biome.lua reads that place for the climate (and with it the
-- generator's ground, trees and houses' climate lists), native.lua for the palette and the grass
-- under the car, the generator for a building's look block and country.
--
-- spec: {x0, y, step, half, stops = {{id, lat, lon, country, block, look, ...}, ...}, first = 1}.
-- A tile's copy (M.slice) holds only the stops it reaches, first being the index of its first one.
--
-- The edit lab (earthng/edit_lab.py) lays its stops on a grid instead: {grid = true, x0, y0, step,
-- cols, rows, stops}, stop k at column (k - 1) % cols, row (k - 1) // cols from (x0, y0), a stop a
-- step x step square. A tile's copy of a grid is the grid itself (sixteen stops).
local M = {}
local floor, abs, max, min, cos, rad = math.floor, math.abs, math.max, math.min, math.cos, math.rad

local M_PER_DEG = 111320

local function valid(spec)
  if type(spec) ~= 'table' or type(spec.stops) ~= 'table' or type(spec.x0) ~= 'number'
    or type(spec.step) ~= 'number' or spec.step <= 0 then return false end
  if spec.grid then
    return type(spec.y0) == 'number' and type(spec.cols) == 'number' and type(spec.rows) == 'number'
  end
  return type(spec.y) == 'number'
end
M.valid = valid

-- a grid's column and row at a point (0-based), nil outside it
local function cell(spec, x, y)
  local c, r = floor((x - spec.x0) / spec.step), floor((y - spec.y0) / spec.step)
  if c < 0 or r < 0 or c >= spec.cols or r >= spec.rows then return nil end
  return c, r
end

-- The stop's index along the whole road (1 = the west end); the band is half metres either side.
-- On a grid: its stop's number, row by row from the south-west.
function M.index(spec, x, y)
  if not valid(spec) or type(x) ~= 'number' or type(y) ~= 'number' then return nil end
  if spec.grid then
    local c, r = cell(spec, x, y)
    return c and r * spec.cols + c + 1 or nil
  end
  if abs(y - spec.y) > (spec.half or 0) then return nil end
  return floor((x - spec.x0) / spec.step) + 1
end

-- The stop a point is in, or nil off the road's band and past its ends.
function M.at(spec, x, y)
  local k = M.index(spec, x, y)
  local s = k and spec.stops[k - (spec.first or 1) + 1]
  if not s then return nil end
  return s, k
end

-- Where a point stands on the Earth: the stop's latitude and longitude, the point's offset from the
-- stop's middle kept in metres (a stop is a patch of its city, not one point of it). nil off the road.
function M.lonlat(spec, x, y)
  local s, k = M.at(spec, x, y)
  if not s or type(s.lat) ~= 'number' or type(s.lon) ~= 'number' then return nil end
  local cx, cy = spec.x0 + (k - .5) * spec.step, spec.y
  if spec.grid then
    cx = spec.x0 + ((k - 1) % spec.cols + .5) * spec.step
    cy = spec.y0 + (floor((k - 1) / spec.cols) + .5) * spec.step
  end
  local lat = s.lat + (y - cy) / M_PER_DEG
  local lon = s.lon + (x - cx) / (M_PER_DEG * max(.2, cos(rad(s.lat))))
  return lon, lat, s
end

-- A tile's own copy: the stops whose ground reaches [xa - pad, xb + pad] x [ya - pad, yb + pad];
-- nil where none does (a job for a worker carries only these).
function M.slice(spec, xa, ya, xb, yb, pad)
  if not valid(spec) then return nil end
  pad = pad or 0
  if spec.grid then
    local x1, y1 = spec.x0 + spec.cols * spec.step, spec.y0 + spec.rows * spec.step
    if xb + pad < spec.x0 or xa - pad > x1 or yb + pad < spec.y0 or ya - pad > y1 then return nil end
    return spec
  end
  local half = spec.half or 0
  if yb + pad < spec.y - half or ya - pad > spec.y + half then return nil end
  local n = #spec.stops
  local a = max(1, floor((xa - pad - spec.x0) / spec.step) + 1)
  local b = min(n, floor((xb + pad - spec.x0) / spec.step) + 1)
  if a > b then return nil end
  local out = {x0 = spec.x0, y = spec.y, step = spec.step, half = half, first = a, stops = {}}
  for k = a, b do out.stops[#out.stops + 1] = spec.stops[k] end
  return out
end

-- The stop at a rectangle's middle, the road's nearest where the middle is past its ends (a tile's
-- look, country and latitude); nil when the rectangle is off the road's band.
function M.middle(spec, xa, ya, xb, yb)
  if not valid(spec) then return nil end
  if spec.grid then
    local c = max(0, min(spec.cols - 1, floor(((xa + xb) / 2 - spec.x0) / spec.step)))
    local r = max(0, min(spec.rows - 1, floor(((ya + yb) / 2 - spec.y0) / spec.step)))
    return spec.stops[r * spec.cols + c + 1]
  end
  local half = spec.half or 0
  if yb < spec.y - half or ya > spec.y + half then return nil end
  local first = spec.first or 1
  local k = floor(((xa + xb) / 2 - spec.x0) / spec.step) + 1
  k = max(first, min(first + #spec.stops - 1, k))
  return spec.stops[k - first + 1]
end

-- A pack's geographic affine that answers for the tour (biome.lua M.lonlat reads geo.tour).
function M.geo(geo, spec)
  if type(geo) ~= 'table' or not valid(spec) then return geo end
  local out = {}
  for k = 1, 8 do out[k] = geo[k] end
  out.tour = spec
  return out
end

-- A look whose slots are the stop's in force (M.now, set by the generator round a building), else
-- the tile's own: the generator's look table for a tile of the tour.
function M.look(base, holder)
  base = type(base) == 'table' and base or {}
  return setmetatable({}, {__index = function(_, key)
    local s = holder.tourNow
    local look = s and s.look
    if type(look) == 'table' and look[key] ~= nil then return look[key] end
    return base[key]
  end})
end

return M
