-- EarthNG for other mods (docs/API.md): what the world knows about where the player is, read
-- through the extension `earthng` (lua/ge/extensions/earthng.lua forwards every function here).
-- Nothing in this file calls the engine at load: lupa tests run it as is (earthng/tests/test_api.py).
--
-- Everything is read only but the destination. Outside the EarthNG level, or before a landing,
-- active() is false and every other function returns nil (placesNear: an empty list).
-- Returned tables are the caller's own (copies), so a mod may keep or change them.
--
-- The hooks (extensions.hook): onEarthNGLanded(info), onEarthNGLeft(), onEarthNGRoadChanged(road),
-- onEarthNGPlaceChanged(place), onEarthNGRouteChanged(route). They are looked at POLL times a
-- second, not every frame.
local M = {}
M.VERSION = 1        -- grows when a function's answer changes shape; new functions do not raise it
M.POLL = 0.25        -- s between looks at what the hooks tell of
M.NEAR_MOST = 200    -- places one placesNear() call returns at most
M.NEAR_REACH = 20000 -- m: the widest placesNear() looks
M.TWICE = 4          -- m: a tile's point this near an indexed one of its category is the same place

-- world.lua's hands (M.bind): {driving(), focus() -> pos, vel, location() -> location.lua's
-- state, navigator, native, poiindex() -> the points' index or nil, lang(), navigate(lat, lon),
-- pack() -> the installed pack's id, latin(text) -> the text in Latin letters, tilePoints(visit)
-- -> visit(rec) for every point of the loaded tiles ({x, y, label, cat}), hook(name, ...)}. Kept on M: a hot swap of this file
-- (earthng/dev) runs it over the same table.
M.host = M.host or nil
M.seen = M.seen or {}

function M.bind(host)
  M.host = host
  M.seen = {}
end

local function driving()
  local h = M.host
  return h ~= nil and h.driving() == true
end

function M.version() return M.VERSION end

-- true while the player drives in the EarthNG world
function M.active() return driving() end

-- world metres of the level -> latitude, longitude (WGS 84)
function M.toGeo(x, y)
  if not driving() then return nil end
  local native = M.host.native
  if not (native and native.toGeo and tonumber(x) and tonumber(y)) then return nil end
  return native.toGeo(tonumber(x), tonumber(y))
end

-- latitude, longitude -> world metres of the level (x, y); the height is the ground's own
function M.toWorld(lat, lon)
  if not driving() then return nil end
  local native = M.host.native
  if not (native and native.localPoint and tonumber(lat) and tonumber(lon)) then return nil end
  return native.localPoint(tonumber(lat), tonumber(lon))
end

-- {x, y, z, lat, lon, speed (m/s), heading (degrees clockwise from north; nil standing still)}
function M.position()
  if not driving() then return nil end
  local p, v = M.host.focus()
  if not p then return nil end
  local out = {x = p.x, y = p.y, z = p.z}
  out.lat, out.lon = M.toGeo(p.x, p.y)
  local vx, vy = v and v.x or 0, v and v.y or 0
  out.speed = math.sqrt(vx * vx + vy * vy)
  if out.speed > .5 then out.heading = (math.deg(math.atan2(vx, vy)) + 360) % 360 end
  return out
end

local function roadOf(seg)
  local n = seg and seg.names
  if not seg then return nil end
  local out = {name = n and n.n or nil, nameUk = n and n.u or nil, nameEn = n and n.e or nil, ref = n and n.r or nil,
    class = n and n.h or nil, link = n and n.k == true or false, tunnel = n and n.t == true or false,
    destination = n and n.d or nil, destinationRef = n and n.dr or nil, junctionRef = n and n.j or nil}
  local limit = n and tonumber(n.l)
  if limit then
    out.limit, out.unit = limit, n.m and 'mph' or 'km/h'
    out.limitKmh = n.m and limit * 1.609344 or limit
  end
  return out
end

-- The road under the player: {name, nameUk, nameEn, ref, class ('primary', 'residential', ...),
-- link (a slip road), tunnel, limit (the number on its sign), unit ('km/h' or 'mph'), limitKmh,
-- destination, destinationRef, junctionRef}; nil off the roads. limit is nil where the map has
-- no word on it (the road's class then says how it is driven: see docs/API.md).
function M.road()
  if not driving() then return nil end
  local t = M.host.location and M.host.location()
  return roadOf(t and t.under)
end

-- the posted limit of the road under the player: number, unit, km/h; nil when there is none
function M.speedLimit()
  local road = M.road()
  if not (road and road.limit) then return nil end
  return road.limit, road.unit, road.limitKmh
end

-- true in a tunnel, false on an open road, nil off the roads
function M.inTunnel()
  local road = M.road()
  if not road then return nil end
  return road.tunnel
end

local function placeName(p, en)
  if not p then return nil end
  if en then return p[4] or p[5] end
  return p[5] or p[4]
end

-- Where the player is: {country, region, town, district, near (the nearest town when outside
-- one), street, ref, pack (the id of the installed pack), lat, lon}. Names are in the mod's
-- language; a field the map has no word for is nil.
function M.place()
  if not driving() then return nil end
  local t = M.host.location and M.host.location()
  local en = M.host.lang and M.host.lang() == 'en'
  local out = {pack = M.host.pack and M.host.pack() or nil}
  if t then
    -- (the pack's own words; in English, in Latin letters, as the street line shows them)
    local latin = en and M.host.latin or nil
    out.country = latin and t.country and latin(t.country) or t.country
    out.region = latin and t.region and latin(t.region) or t.region
    out.town, out.district, out.near = placeName(t.town, en), placeName(t.part, en), placeName(t.near, en)
    out.street, out.ref = t.main, t.ref
  end
  local p = M.host.focus()
  if p then out.lat, out.lon = M.toGeo(p.x, p.y) end
  return out
end

local function routeOf(withPoints)
  local nav = M.host.navigator
  if not (nav and nav.info) then return nil end
  local state, route, along, dest, stops = nav.info()
  if state == 'none' or state == nil then return nil end
  local out = {state = state}
  if dest then out.destination = {x = dest.x, y = dest.y, lat = dest.lat, lon = dest.lon} end
  -- the points still ahead, the destination last
  out.stops = {}
  for k, stop in ipairs(stops or {dest}) do out.stops[k] = {x = stop.x, y = stop.y, lat = stop.lat, lon = stop.lon} end
  if route then
    local total = route.cum and route.cum[#route.cum] or route.length or 0
    along = math.max(0, math.min(total, along or 0))
    out.length, out.time = total, route.time
    out.remaining = total - along
    out.remainingTime = total > 0 and route.time * out.remaining / total or 0
    -- the steps' distances are along the graph's line; the drawn line may be a little longer
    local scale = total / math.max(1, route.length or total)
    out.steps = {}
    for k, s in ipairs(route.steps or {}) do
      local at = s.at * scale
      out.steps[k] = {at = at, ahead = at - along, turn = s.turn, name = s.name, ref = s.ref,
        roundabout = s.ring and true or false, stop = s.stop and true or nil}
    end
    if withPoints then
      local p, points = route.points, {}
      for k = 1, #p do points[k] = p[k] end
      out.points = points
    end
  end
  return out
end

-- The route in hand, or nil without one: {state ('searching', 'rerouting', 'route', 'arrived' or
-- why there is none: 'nograph', 'far', 'noroad', 'noroute', 'error'), destination = {x, y, lat,
-- lon}, stops = {{x, y, lat, lon}, ...} (the points still ahead, the destination last), length (m),
-- time (s), remaining (m), remainingTime (s), steps = {{at (m from the start), ahead (m from the
-- car; negative: passed), turn (degrees, left positive), name, ref, roundabout, stop (true: a
-- stop on the way, not a turn)}, ...}}. withPoints: also points = {x1, y1, x2, y2, ...}, the line in world metres.
function M.route(withPoints)
  if not driving() then return nil end
  return routeOf(withPoints == true)
end

-- a route from the car to a point; true when the search began (its end is told by the hook)
function M.setDestination(lat, lon)
  if not driving() then return false end
  lat, lon = tonumber(lat), tonumber(lon)
  if not (lat and lon and M.host.navigate) then return false end
  return M.host.navigate(lat, lon) == true
end

function M.clearDestination()
  local nav = M.host and M.host.navigator
  -- (a job of missions.lua holds the GPS until it ends: docs/MISSIONS.md)
  if M.host and M.host.missionActive and M.host.missionActive() then return false end
  if nav and nav.clear then nav.clear(); return true end
  return false
end

-- the roads driven so far (the atlas's green lines): {edges = pieces of road, metres = their length};
-- nil while the player keeps the record off
function M.driven()
  local h = M.host
  if not (h and h.driven) then return nil end
  local stats = h.driven()
  if not stats then return nil end
  return {edges = stats.edges, metres = stats.metres}
end

local EVERY = setmetatable({}, {__index = function() return true end})

-- A point's category is the map's broad one ('food') or a finer kind of it ('service_map/fuel').
-- A caller's word matches the whole name, the broad part, or the fine one: 'fuel' finds petrol
-- stations, 'service_map' everything a driver stops for.
local function inCategory(cat, want)
  if want == nil or cat == want then return true end
  if type(cat) ~= 'string' or type(want) ~= 'string' then return false end
  local slash = cat:find('/', 1, true)
  if not slash then return false end
  return cat:sub(1, slash - 1) == want or cat:sub(slash + 1) == want
end
M.inCategory = inCategory

-- The mapped places round a point, the nearest first: {{name, category, lat, lon, distance (m),
-- tags = {key = value, ...} or nil}, ...} and, second, whether the points' index is ready (it is
-- read a little a frame after a landing: an empty list with false means "ask again").
-- radius: metres (up to NEAR_REACH); category: one of the map's (docs/API.md), or nil for any;
-- most: how many (20; up to NEAR_MOST).
function M.placesNear(lat, lon, radius, category, most)
  local out = {}
  if not driving() then return out, false end
  local index = M.host.poiindex and M.host.poiindex() or nil
  lat, lon = tonumber(lat), tonumber(lon)
  if not (lat and lon) then return out, false end
  if not (index and index.collect) then index = {collect = function() end} end
  radius = math.max(1, math.min(M.NEAR_REACH, tonumber(radius) or 500))
  most = math.max(1, math.min(M.NEAR_MOST, math.floor(tonumber(most) or 20)))
  local ready = false
  for _, e in ipairs(index.entries and index.entries() or {}) do
    if e.ready then ready = true end
  end
  local mLat = 111320
  local mLon = 111320 * math.cos(math.rad(lat))
  local dLat, dLon = radius / mLat, radius / math.max(1, mLon)
  local lang = M.host.lang and M.host.lang() or 'uk'
  local found = {}
  index.collect(lon - dLon, lat - dLat, lon + dLon, lat + dLat, index.SCAN or 1500, EVERY, function(e, i)
    local cat = index.category(e, i)
    if inCategory(cat, category) then
      local pLat, pLon = index.position(e, i)
      local dx, dy = (pLon - lon) * mLon, (pLat - lat) * mLat
      local d = math.sqrt(dx * dx + dy * dy)
      if d <= radius then found[#found + 1] = {e = e, i = i, d = d, cat = cat, lat = pLat, lon = pLon} end
    end
  end)
  -- The points of the tiles round the car, for a pack built before its points were indexed (and
  -- for what the index has not read yet): the same places the minimap marks. One the index has
  -- too (within TWICE m of it, in the same category) is not told twice.
  if M.host.tilePoints and M.host.native and M.host.native.toGeo then
    local cx, cy = M.toWorld(lat, lon)
    if cx then
      local latin = lang == 'en' and M.host.latin or nil
      local toGeo = M.host.native.toGeo
      M.host.tilePoints(function(rec)
        local dx, dy = rec.x - cx, rec.y - cy
        local d = math.sqrt(dx * dx + dy * dy)
        -- (a record without a category is a sign's own mark, not a place)
        if d > radius or rec.cat == nil or not inCategory(rec.cat, category) then return end
        local pLat, pLon = toGeo(rec.x, rec.y)
        if not pLat then return end
        for _, f in ipairs(found) do
          if f.cat == rec.cat and math.abs(f.lat - pLat) * mLat < M.TWICE and math.abs(f.lon - pLon) * mLon < M.TWICE then return end
        end
        local name = rec.label
        if name and latin then name = latin(name) end
        found[#found + 1] = {d = d, cat = rec.cat, lat = pLat, lon = pLon, name = name or ''}
      end)
    end
  end
  table.sort(found, function(a, b) return a.d < b.d end)
  for k = 1, math.min(most, #found) do
    local f = found[k]
    local item = {name = f.name or index.name(f.e, f.i, lang), category = f.cat, lat = f.lat, lon = f.lon, distance = f.d}
    local details = f.e and index.details and index.details(f.e, f.i)
    if details then
      item.tags = {}
      for _, pair in ipairs(details) do item.tags[pair[1]] = pair[2] end
    end
    out[k] = item
  end
  return out, ready
end

-- --- the hooks -------------------------------------------------------------------------------------
local function tell(name, ...)
  local h = M.host
  if h and h.hook then h.hook(name, ...) end
end

local function roadKey(road)
  if not road then return '' end
  return table.concat({road.name or '', road.ref or '', road.class or '', road.limit or '', road.unit or '',
    road.tunnel and 't' or '', road.link and 'k' or ''}, '|')
end

-- world.lua calls it every frame of a drive (and once more when the drive ends)
function M.step(now)
  local seen = M.seen
  local on = driving()
  if on ~= (seen.on or false) then
    seen.on = on
    if on then
      seen.at = -math.huge
      tell('onEarthNGLanded', {pack = M.host.pack and M.host.pack() or nil, position = M.position()})
    else
      seen.road, seen.place, seen.route = nil, nil, nil
      tell('onEarthNGLeft')
    end
  end
  if not on or now - (seen.at or -math.huge) < M.POLL then return end
  seen.at = now
  local road = M.road()
  local key = roadKey(road)
  if key ~= (seen.road or '') then
    seen.road = key
    tell('onEarthNGRoadChanged', road)
  end
  local t = M.host.location and M.host.location()
  local placeKey = t and table.concat({tostring(t.country), tostring(t.region), tostring(t.town), tostring(t.part)}, '|') or ''
  if placeKey ~= (seen.place or '') then
    seen.place = placeKey
    tell('onEarthNGPlaceChanged', M.place())
  end
  local nav = M.host.navigator
  local state, route = 'none', nil
  if nav and nav.info then state, route = nav.info() end
  if state ~= seen.routeState or route ~= seen.routeTable then
    seen.routeState, seen.routeTable = state, route
    tell('onEarthNGRouteChanged', routeOf(false))
  end
end

return M
