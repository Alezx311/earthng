-- The roads the player has driven (the "roads driven" tracker): each piece of road between two
-- junctions is remembered once it is driven, by its two OSM node ids, so the record holds through
-- a rebuilt pack and across landings. The atlas draws them (M.draw) and counts their kilometres.
-- Pure Lua: nothing here calls the engine at load (earthng/test_driven.py).
--
-- A piece counts as driven when the car has covered SHARE of it, or WHOLE metres of a long one,
-- while on it: crossing a junction does not colour the side streets.
-- The record is a text file, a line a piece (settings/earthng_roads.tsv):
--   <node a>|<node b> TAB <metres> TAB <lat>,<lon>;<lat>,<lon>;...
-- the line of the piece thinned to at most POINTS points, five decimals (about a metre).
local M = {}
M.VERSION = 1
M.SHARE = .5         -- of a piece's length driven on it: it is driven
M.WHOLE = 150        -- m driven on a piece: driven, however long it is
M.SPEED = 1.5        -- m/s: slower, the car is not driving the road (parked beside it)
M.JUMP = 60          -- m between two looks: a teleport, not a drive
M.OFF = 4            -- m past the carriageway's edge the car may be and still be on the road
M.POINTS = 10        -- points kept of a piece's line
M.DRAW_MOST = 2500   -- line pieces drawn a frame: the nearest zoom levels show them all

local floor, sqrt, huge = math.floor, math.sqrt, math.huge

function M.new()
  return {edges = {}, order = {}, metres = 0, count = 0, dirty = false, cur = nil}
end

-- the key of a piece: its two junctions, the smaller id first (the piece is the same both ways)
function M.key(a, b)
  a, b = tostring(a), tostring(b)
  if a > b then a, b = b, a end
  return a .. '|' .. b
end

-- a line {x1, y1, x2, y2, ...} thinned to at most `most` points, the ends kept
local function thin(flat, most)
  local n = #flat / 2
  if n <= most then return flat end
  local out = {}
  for k = 0, most - 1 do
    local i = floor(k * (n - 1) / (most - 1) + .5)
    out[#out + 1], out[#out + 2] = flat[2 * i + 1], flat[2 * i + 2]
  end
  return out
end

local function add(t, key, metres, geo)
  if t.edges[key] then return false end
  local box = {huge, huge, -huge, -huge}
  for k = 1, #geo - 1, 2 do
    box[1], box[2] = math.min(box[1], geo[k]), math.min(box[2], geo[k + 1])
    box[3], box[4] = math.max(box[3], geo[k]), math.max(box[4], geo[k + 1])
  end
  local edge = {key = key, metres = metres, geo = geo, box = box}
  t.edges[key] = edge
  t.order[#t.order + 1] = edge
  t.metres, t.count = t.metres + metres, t.count + 1
  return true
end

-- The car at x, y moving at `speed` on the road piece `seg` (world.lua's navgraph segment:
-- seg.s = {id, node a, node b, lanes, speed, radius, drive, x1, y1, z1, ...}), or nil off the
-- roads. toGeo(x, y) -> lat, lon. Returns the piece's record when it has just become driven.
function M.step(t, seg, x, y, speed, toGeo)
  local cur = t.cur
  if not seg or not seg.s or not seg.s[2] or not seg.s[3] then
    t.cur = nil
    return nil
  end
  if not cur or cur.seg ~= seg then
    local s, length = seg.s, 0
    for k = 11, #s - 2, 3 do
      length = length + sqrt((s[k] - s[k - 3]) ^ 2 + (s[k + 1] - s[k - 2]) ^ 2)
    end
    cur = {seg = seg, key = M.key(s[2], s[3]), length = length, x = x, y = y, on = 0}
    cur.known = t.edges[cur.key] ~= nil
    t.cur = cur
    return nil
  end
  local d = sqrt((x - cur.x) ^ 2 + (y - cur.y) ^ 2)
  cur.x, cur.y = x, y
  if cur.known or d > M.JUMP or (speed or 0) < M.SPEED then return nil end
  -- on its carriageway: a field track beside the road is not the road
  local s, off = seg.s, huge
  for k = 8, #s - 5, 3 do
    local ax, ay = s[k], s[k + 1]
    local dx, dy = s[k + 3] - ax, s[k + 4] - ay
    local l2 = dx * dx + dy * dy
    local f = l2 > 0 and math.max(0, math.min(1, ((x - ax) * dx + (y - ay) * dy) / l2)) or 0
    local ex, ey = ax + f * dx - x, ay + f * dy - y
    off = math.min(off, ex * ex + ey * ey)
  end
  if sqrt(off) > (tonumber(s[6]) or 4) + M.OFF then return nil end
  cur.on = cur.on + d
  if cur.on < math.min(M.WHOLE, cur.length * M.SHARE) then return nil end
  cur.known = true
  local flat = {}
  for k = 8, #s - 2, 3 do flat[#flat + 1], flat[#flat + 2] = s[k], s[k + 1] end
  flat = thin(flat, M.POINTS)
  local geo = {}
  for k = 1, #flat - 1, 2 do
    local lat, lon = toGeo(flat[k], flat[k + 1])
    if not lat then return nil end
    geo[#geo + 1], geo[#geo + 2] = lat, lon
  end
  if #geo < 4 or not add(t, cur.key, cur.length, geo) then return nil end
  t.dirty = true
  return t.edges[cur.key]
end

-- the record as the file's text
function M.save(t)
  local lines = {'earthng roads ' .. M.VERSION}
  for _, edge in ipairs(t.order) do
    local geo, points = edge.geo, {}
    for k = 1, #geo - 1, 2 do points[#points + 1] = string.format('%.5f,%.5f', geo[k], geo[k + 1]) end
    lines[#lines + 1] = edge.key .. '\t' .. string.format('%.1f', edge.metres) .. '\t' .. table.concat(points, ';')
  end
  t.dirty = false
  return table.concat(lines, '\n') .. '\n'
end

-- the file's text into the record (lines it cannot read are skipped); returns the pieces read
function M.load(t, text)
  if type(text) ~= 'string' then return 0 end
  local read = 0
  for line in text:gmatch('[^\r\n]+') do
    local key, metres, points = line:match('^([^\t]+)\t([%d%.]+)\t(.+)$')
    metres = tonumber(metres)
    if key and metres and key:find('|', 1, true) then
      local geo = {}
      for lat, lon in points:gmatch('(-?[%d%.]+),(-?[%d%.]+)') do
        geo[#geo + 1], geo[#geo + 2] = tonumber(lat), tonumber(lon)
      end
      if #geo >= 4 and add(t, key, metres, geo) then read = read + 1 end
    end
  end
  return read
end

-- {edges = pieces, metres = their length}
function M.stats(t) return {edges = t.count, metres = t.metres} end

-- The driven roads on a map, as the route's line is drawn (navigator.lua M.draw): merc(lat,
-- lon, z) -> pixels of the whole zoom level z, stretched by f and shifted by ox, oy. A piece's
-- pixels are kept for the level; a point under 5 px from the last drawn one is skipped (every
-- ImVec2 is an engine object), and a frame draws DRAW_MOST line pieces at most.
function M.draw(t, im, dl, z, ox, oy, merc, colour, north, west, south, east, f)
  f = f or 1
  local drawn = 0
  for _, edge in ipairs(t.order) do
    local b = edge.box
    if b[1] <= north and b[3] >= south and b[2] <= east and b[4] >= west then
      local m = edge.merc
      if edge.zoom ~= z then
        m = {}
        local g = edge.geo
        for k = 1, #g - 1, 2 do m[k], m[k + 1] = merc(g[k], g[k + 1], z) end
        edge.merc, edge.zoom = m, z
      end
      local px, py = m[1] * f + ox, m[2] * f + oy
      local from = im.ImVec2(px, py)
      for k = 3, #m - 1, 2 do
        local x, y = m[k] * f + ox, m[k + 1] * f + oy
        if k == #m - 1 or (x - px) ^ 2 + (y - py) ^ 2 >= 25 then
          local to = im.ImVec2(x, y)
          im.ImDrawList_AddLine(dl, from, to, colour, 3)
          from, px, py = to, x, y
          drawn = drawn + 1
        end
      end
      if drawn >= M.DRAW_MOST then break end
    end
  end
  return drawn
end

return M
