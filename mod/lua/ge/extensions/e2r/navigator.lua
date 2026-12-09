-- Navigation to a point picked on the widget's map (docs/NAVIGATION.md). The region's routing
-- graph (routing.lua) finds the route in a coroutine of BUDGET_MS a frame; the game's ground
-- markers show the next AHEAD m of it on the road, as navgraph nodes 'e2r_n<id>' (world.lua
-- navBuild names its junctions so); the minimap draws the line. The world frame is the driven
-- region's, so the graph needs no transform.
local M = {}
local routing = require('ge/extensions/e2r/routing')

local BUDGET_MS, BUDGET_STILL_MS = 2, 6
local AHEAD, SPACING = 700, 150      -- m of route handed to core_groundMarkers, m between its waypoints
local REACH = 950                    -- m: the farthest node handed over (world.lua NAV_R is 1000)
local OFF_M, OFF_S = 45, 3           -- this far off the line for this long: a new route from the car
local ARRIVE_M = 30
local FAR_M = 2000                   -- a destination this far from every road of the graph
local WINDOW = 80                    -- route segments searched round the last match each frame
local TEXT_EVERY = .5                -- s between refreshes of the widget's lines

-- M.source: native.lua (routing, readBytes, toGeo); tests give their own
local nav = {state = 'none'}
local cache = {}

local function timer()
  if hptimer then return hptimer() end
  local t0 = os.clock()
  return {stop = function() return (os.clock() - t0) * 1000 end}
end

-- the job's pause point: the timer is the current frame's (a closure made at the first resume
-- would keep the first frame's timer and yield at every point after it)
local frameTimer, budget
local function pauseJob()
  if frameTimer:stop() >= budget then coroutine.yield() end
end

local function setMarkers(list)
  if not (core_groundMarkers and core_groundMarkers.setPath) then return end
  pcall(core_groundMarkers.setPath, list, list and {clearPathOnReachingTarget = false} or nil)
end

local function clearRoute()
  if nav.markersSig then setMarkers(nil) end
  nav.route, nav.markersSig, nav.offSince, nav.lines = nil, nil, nil, nil
end

function M.clear()
  clearRoute()
  nav = {state = 'none'}
end

-- --- the search job -----------------------------------------------------------------------------
-- The file in CHUNK reads with a pause between them: the Kyiv graph (2.8 MB) in one read was an
-- 18 ms stretch in the game, and the zip entry inflates as it is read.
local CHUNK = 262144
local function readFile(source, path, pause)
  local f = io.open(path, 'rb')
  if not f then return source.readBytes(path) end
  local parts = {}
  while true do
    local s = f:read(CHUNK)
    if not s then break end
    parts[#parts + 1] = s
    if #s < CHUNK then break end
    pause()
  end
  f:close()
  return table.concat(parts)
end

-- The regions whose graphs the route needs: those round the car and the destination, MARGIN
-- degrees out (a detour leaves the straight line), the driven one alone without lat/lon.
local MARGIN = .15
local function graphsFor(source, fromX, fromY, stops)
  local lat0, lon0
  if source.toGeo then lat0, lon0 = source.toGeo(fromX, fromY) end
  if source.routingRegions and lat0 then
    local s, w, n, e = lat0, lon0, lat0, lon0
    local known = true
    for _, stop in ipairs(stops) do
      if stop.lat and stop.lon then
        s, w, n, e = math.min(s, stop.lat), math.min(w, stop.lon), math.max(n, stop.lat), math.max(e, stop.lon)
      else
        known = false
      end
    end
    if known then
      local list = source.routingRegions(s - MARGIN, w - MARGIN, n + MARGIN, e + MARGIN)
      if #list > 0 then return list end
    end
  end
  local path, key = source.routing()
  return path and {{path = path, key = key}} or {}
end

-- The legs of a route through its stops as one route: the line, the junction ids and the steps
-- run on, a step {stop = k} marks each stop on the way, stopsAt[k] is the metres to stop k.
local function join(legs)
  local out = {ids = {}, at = {}, points = {}, length = 0, time = 0, steps = {}, stopsAt = {}}
  for k, leg in ipairs(legs) do
    local skip = k > 1 and 1 or 0     -- a leg starts at the node the one before it ended at
    for i = 1 + skip, #leg.ids do
      out.ids[#out.ids + 1], out.at[#out.at + 1] = leg.ids[i], leg.at[i] + out.length
    end
    for i = 1 + 2 * skip, #leg.points do out.points[#out.points + 1] = leg.points[i] end
    for _, s in ipairs(leg.steps) do
      s.at = s.at + out.length
      out.steps[#out.steps + 1] = s
    end
    out.length, out.time = out.length + leg.length, out.time + leg.time
    out.stopsAt[k] = out.length
    if k < #legs then out.steps[#out.steps + 1] = {at = out.length, turn = 0, stop = k} end
  end
  return out
end
M.join = join

local function startJob(fromX, fromY)
  local lang, source, avoid = nav.lang, M.source, M.avoid
  local stops = {}
  for k, stop in ipairs(nav.stops or {nav.dest}) do stops[k] = stop end
  nav.job = coroutine.create(function(pause)
    local list = graphsFor(source, fromX, fromY, stops)
    if #list == 0 then return 'nograph' end
    local keys = {}
    for k, item in ipairs(list) do keys[k] = item.key end
    local key = table.concat(keys, ',')
    -- the player's roads (edits) go into the graph too: a change of them is another graph
    local spec = source.routingEdits and source.routingEdits()
    if spec then key = key .. '|' .. spec.sig end
    if cache.key ~= key then
      cache.graph, cache.key = nil, nil
      local regions = {}
      for k, item in ipairs(list) do
        regions[k] = routing.decode(readFile(source, item.path, pause), item.toWorld, pause)
      end
      local hidden
      if spec then
        local overlay
        overlay, hidden = routing.overlay(spec, regions)
        if overlay.n > 0 then regions[#regions + 1] = overlay end
      end
      cache.graph, cache.key = routing.graph(regions, pause, hidden), key
    end
    local g = cache.graph
    local at = routing.nearest(g, fromX, fromY)
    if not at then return 'noroad' end
    -- a leg to each stop in turn, the last being the destination
    local legs = {}
    for k, stop in ipairs(stops) do
      pause()
      local to, gap = routing.nearest(g, stop.x, stop.y)
      if not to then return 'noroad' end
      if gap > FAR_M then return 'far' end
      pause()
      local leg = routing.route(g, at, to, lang, pause, avoid)
      if not leg then return 'noroute' end
      legs[k], at = leg, to
    end
    local route = #legs == 1 and legs[1] or join(legs)
    route.stopsAt = route.stopsAt or {route.length}
    route.stops = stops
    return 'ok', route
  end)
  nav.state = nav.route and 'rerouting' or 'searching'
  nav.textAt = nil
end

-- cumulative metres along the line and the minimap's chunks (lat/lon, a box each)
local function install(route)
  local p, cum = route.points, {0}
  for k = 3, #p - 1, 2 do
    cum[#cum + 1] = cum[#cum] + math.sqrt((p[k] - p[k - 2]) ^ 2 + (p[k + 1] - p[k - 1]) ^ 2)
  end
  route.cum = cum
  route.chunks = {}
  local toGeo = M.source and M.source.toGeo
  if toGeo then
    local chunk
    for k = 1, #p - 1, 2 do
      if not chunk or #chunk.geo >= 64 then
        local last = chunk and {chunk.geo[#chunk.geo - 1], chunk.geo[#chunk.geo]}
        chunk = {geo = {}, box = {math.huge, math.huge, -math.huge, -math.huge}}
        route.chunks[#route.chunks + 1] = chunk
        if last then chunk.geo[1], chunk.geo[2] = last[1], last[2] end
      end
      local lat, lon = toGeo(p[k], p[k + 1])
      local g, b = chunk.geo, chunk.box
      g[#g + 1], g[#g + 2] = lat, lon
      b[1], b[2], b[3], b[4] = math.min(b[1], lat), math.min(b[2], lon), math.max(b[3], lat), math.max(b[4], lon)
    end
  end
  nav.route, nav.seg, nav.along, nav.offSince, nav.markersSig, nav.markersAlong = route, 1, 0, nil, nil, nil
  nav.state, nav.textAt = 'route', nil
  nav.reached = 0     -- stops of this route passed
end

-- --- following ----------------------------------------------------------------------------------
local function follow(x, y, now)
  local route = nav.route
  local p, cum = route.points, route.cum
  local n = #cum
  local best, bestSeg, bestF = math.huge, nav.seg, 0
  for s = math.max(1, nav.seg - 2), math.min(n - 1, nav.seg + WINDOW) do
    local ax, ay, bx, by = p[2 * s - 1], p[2 * s], p[2 * s + 1], p[2 * s + 2]
    local dx, dy = bx - ax, by - ay
    local l2 = dx * dx + dy * dy
    local f = l2 > 0 and math.max(0, math.min(1, ((x - ax) * dx + (y - ay) * dy) / l2)) or 0
    local ex, ey = ax + f * dx - x, ay + f * dy - y
    local d = ex * ex + ey * ey
    if d < best then best, bestSeg, bestF = d, s, f end
  end
  nav.seg = bestSeg
  nav.along = cum[bestSeg] + bestF * (cum[bestSeg + 1] - cum[bestSeg])
  nav.off = math.sqrt(best)
  if cum[n] - nav.along < ARRIVE_M then
    clearRoute()
    nav.state, nav.arrivedAt, nav.textAt = 'arrived', now, nil
    return
  end
  -- A stop on the way is reached within ARRIVE_M along the line: it leaves the list, so a new
  -- route from the car (off the line, a stop added) goes on to the ones left.
  local at = route.stopsAt
  if at and #at > 1 then
    local edge = nav.along * route.length / math.max(1, cum[n])    -- line metres -> edge metres
    while (nav.reached or 0) < #at - 1 and edge >= at[(nav.reached or 0) + 1] - ARRIVE_M do
      nav.reached = (nav.reached or 0) + 1
      if nav.stops and #nav.stops > 1 then table.remove(nav.stops, 1) end
      nav.textAt = nil
    end
  end
  if nav.off > OFF_M then
    nav.offSince = nav.offSince or now
    if now - nav.offSince > OFF_S and not nav.job then startJob(x, y) end
  else
    nav.offSince = nil
  end
end

-- the route's next AHEAD m as navgraph nodes the game has now
local function feedMarkers()
  local route = nav.route
  if not (map and map.getMap) then return end
  local m = map.getMap()
  local nodes = m and m.nodes
  if not nodes then return end
  local serial = m.buildSerial
  local scale = route.length / math.max(1, route.cum[#route.cum])   -- line metres -> edge metres
  local a = nav.along * scale
  -- again after SPACING m, a new navgraph, or nearing the last node handed over (on a long
  -- straight it can be the only one, 58 m ahead in the Kyiv drive: the arrows ended there)
  if nav.markersSig and serial == nav.markersSerial and nav.markersAlong and a - nav.markersAlong < SPACING
    and a < (nav.markersEnd or math.huge) - 60 then return end
  local list, last = {}, -math.huge
  local ids, at = route.ids, route.at
  for k = 1, #ids do
    if at[k] > a + 20 and at[k] <= a + AHEAD then
      local id = 'e2r_n' .. ids[k]
      if nodes[id] and (at[k] - last >= SPACING or k == #ids) then list[#list + 1] = id; last = at[k] end
    elseif at[k] > a + AHEAD then
      -- a long stretch to the next junction: its far end too, if the navgraph (NAV_R round
      -- the car) has it already
      if last < a + AHEAD - SPACING and at[k] <= a + REACH and nodes['e2r_n' .. ids[k]] then
        list[#list + 1] = 'e2r_n' .. ids[k]; last = at[k]
      end
      break
    end
  end
  local sig = table.concat(list, ',')
  nav.markersSerial, nav.markersAlong, nav.markersEnd = serial, a, last
  if sig == nav.markersSig then return end
  nav.markersSig = sig
  setMarkers(#list > 0 and list or nil)
end

-- --- public -------------------------------------------------------------------------------------
-- a destination at world x, y (lat, lon for the pin); the route starts at the car
function M.setDestination(x, y, lat, lon, car, lang)
  clearRoute()
  local dest = {x = x, y = y, lat = lat, lon = lon}
  nav = {state = 'none', dest = dest, stops = {dest}, lang = lang}
  if not (M.source and M.source.routing) then nav.state = 'nograph'; return end
  startJob(car.x, car.y)
end

-- One more point after the destination in hand: that one becomes a stop on the way and the new
-- point the destination (STOPS_MOST points at most). Without a route it is a destination.
-- Returns false when the list is full.
M.STOPS_MOST = 8
function M.addStop(x, y, lat, lon, car, lang)
  local stops = nav.stops
  if not (stops and #stops > 0) or nav.state == 'none' or nav.state == 'arrived' or not nav.dest then
    M.setDestination(x, y, lat, lon, car, lang)
    return true
  end
  if #stops >= M.STOPS_MOST then return false end
  local dest = {x = x, y = y, lat = lat, lon = lon}
  stops[#stops + 1] = dest
  nav.dest, nav.lang = dest, lang or nav.lang
  if not (M.source and M.source.routing) then nav.state = 'nograph'; return true end
  startJob(car.x, car.y)      -- the route in hand stays on the road until the new one is found
  return true
end

-- the points still ahead, the destination last: {{x, y, lat, lon}, ...} (the navigator's own list)
function M.stops() return nav.stops or {} end

-- What a route keeps away from ({motorway = true}; nil or {}: nothing). A route in hand is
-- found again from the car at the next step.
M.avoid = M.avoid or nil
function M.setAvoid(avoid)
  local was, now = M.avoid and M.avoid.motorway or false, type(avoid) == 'table' and avoid.motorway or false
  M.avoid = now and {motorway = true} or nil
  if was ~= now and (nav.route or nav.job) then nav.again = true end
end

-- one frame: focus() gives the car; now in seconds
function M.step(focus, now, lang)
  if nav.state == 'none' then return end
  if nav.state == 'arrived' and now - (nav.arrivedAt or now) > 6 then nav = {state = 'none'}; return end
  nav.now, nav.lang = now, lang or nav.lang
  if nav.job then
    -- standing still the search may take more of the frame (several regions' graphs load first)
    local _, v = focus()
    budget = (v and v.length and v:length() < 1) and BUDGET_STILL_MS or BUDGET_MS
    frameTimer = timer()
    local ok, result, route = coroutine.resume(nav.job, pauseJob)
    if not ok then
      nav.job, nav.state, nav.error = nil, 'error', tostring(result)
      clearRoute()
    elseif coroutine.status(nav.job) == 'dead' then
      nav.job = nil
      if result == 'ok' then install(route) else clearRoute(); nav.state = result end
    end
    nav.textAt = nil
  end
  if nav.again and not nav.job and nav.state ~= 'arrived' then
    -- (what the route keeps away from changed: again from the car)
    local p = focus()
    if p then nav.again = nil; startJob(p.x, p.y) end
  end
  if nav.route then
    local p = focus()
    if p then
      follow(p.x, p.y, now)
      if nav.route then feedMarkers() end
    end
  end
end

local function distance(m, L)
  if m < 1000 then return string.format(L('%d м', '%d m'), math.floor(m / 10 + .5) * 10) end
  return string.format(L('%.1f км', '%.1f km'), m / 1000)
end

local function turnText(s, L)
  local t = s.turn
  if s.ring then return L('на кільце', 'onto the roundabout') end
  if math.abs(t) < 35 then return L('прямо', 'straight on') end
  if math.abs(t) > 150 then return L('розворот', 'U-turn') end
  if t > 0 then return math.abs(t) > 110 and L('різко ліворуч', 'sharp left') or L('ліворуч', 'left') end
  return math.abs(t) > 110 and L('різко праворуч', 'sharp right') or L('праворуч', 'right')
end

-- the widget's lines: {main, next} (refreshed every TEXT_EVERY s), or nil without navigation
function M.lines(L)
  if nav.state == 'none' then return nil end
  local now = nav.now or 0
  if nav.lines and nav.textAt and now - nav.textAt < TEXT_EVERY then return nav.lines end
  nav.textAt = now
  local main, nextLine
  if nav.state == 'searching' or nav.state == 'rerouting' then
    main = nav.state == 'searching' and L('Будую маршрут...', 'Finding the route...') or L('Перебудовую маршрут...', 'Finding a new route...')
  elseif nav.state == 'nograph' then
    main = L('Для цього регіону немає графа маршрутів (routing/*.bin).', 'This region has no routing graph (routing/*.bin).')
  elseif nav.state == 'far' then
    main = L('Ціль далеко від доріг встановлених паків.', 'The destination is far from the roads of the installed packs.')
  elseif nav.state == 'noroad' or nav.state == 'noroute' then
    main = L('Маршруту туди немає.', 'No route there.')
  elseif nav.state == 'error' then
    main = L('Помилка маршруту: ', 'Route error: ') .. tostring(nav.error)
  elseif nav.state == 'arrived' then
    main = L('Ви на місці.', 'You have arrived.')
  elseif nav.route then
    local route = nav.route
    local total = route.cum[#route.cum]
    local left = math.max(0, total - nav.along)
    main = string.format(L('До цілі %s, ~%d хв', '%s to go, ~%d min'), distance(left, L),
      math.max(1, math.floor(route.time * left / math.max(1, total) / 60 + .5)))
    local scale = total / math.max(1, route.length)
    -- stops still on the way: how far the next one is, and how many
    local at, reached = route.stopsAt, nav.reached or 0
    if at and #at - reached > 1 then
      main = string.format(L('До зупинки %s (ще %d) · ', '%s to the stop (%d left) · '),
        distance(math.max(0, at[reached + 1] * scale - nav.along), L), #at - reached - 1) .. main
    end
    for _, s in ipairs(route.steps) do
      local d = s.at * scale - nav.along
      if d > 5 then
        if s.stop then
          nextLine = string.format(L('Через %s зупинка', 'In %s, the stop'), distance(d, L))
        else
          local what = turnText(s, L)
          local name = s.name or s.ref
          nextLine = string.format(L('Через %s %s', 'In %s, %s'), distance(d, L), what) .. (name and (': ' .. name) or '')
        end
        break
      end
    end
  end
  nav.lines = {main, nextLine}
  return nav.lines
end

function M.active() return nav.state ~= 'none' end
-- the route's line (flat x, y world metres) while one is followed: world.lua predicts along it
function M.routePoints() return nav.route and nav.route.points or nil end
function M.destination() return nav.dest end
-- the route in hand for api.lua: the state, the route's own table (not to be changed), the metres
-- driven along it, the destination
function M.info() return nav.state, nav.route, nav.along, nav.dest, nav.stops end

-- The line on a map at the whole zoom level z: merc(lat, lon, z) -> pixels, stretched by f (the
-- view's zoom is a real number, mapmotion.lua; nil: 1); ox, oy shift them to the screen.
-- Pixels are kept per chunk and level, and a point under 6 px from the last drawn one is skipped
-- (every ImVec2 is an engine object).
function M.draw(im, dl, z, ox, oy, merc, col, north, west, south, east, f)
  f = f or 1
  local route = nav.route
  if route then
    local line, rim = col(.2, .45, .95, .95), col(1, 1, 1, .9)
    for pass = 1, 2 do
      local c, w = pass == 1 and rim or line, pass == 1 and 7 or 4
      for _, chunk in ipairs(route.chunks) do
        local b = chunk.box
        if b[1] <= north and b[3] >= south and b[2] <= east and b[4] >= west then
          local m = chunk.merc
          if chunk.zoom ~= z then
            m = {}
            local g = chunk.geo
            for k = 1, #g - 1, 2 do m[k], m[k + 1] = merc(g[k], g[k + 1], z) end
            chunk.merc, chunk.zoom = m, z
          end
          local px, py = m[1] * f + ox, m[2] * f + oy
          local from = im.ImVec2(px, py)
          for k = 3, #m - 1, 2 do
            local x, y = m[k] * f + ox, m[k + 1] * f + oy
            if k == #m - 1 or (x - px) ^ 2 + (y - py) ^ 2 >= 36 then
              local to = im.ImVec2(x, y)
              im.ImDrawList_AddLine(dl, from, to, c, w)
              from, px, py = to, x, y
            end
          end
        end
      end
    end
  end
  local d = nav.dest
  -- the stops on the way: a white dot with a blue middle each
  if nav.state ~= 'arrived' then
    for _, stop in ipairs(nav.stops or {}) do
      if stop ~= d and stop.lat then
        local x, y = merc(stop.lat, stop.lon, z)
        x, y = x * f + ox, y * f + oy
        im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), 7, col(1, 1, 1, .95))
        im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), 4.5, col(.2, .45, .95))
      end
    end
  end
  if d and d.lat and nav.state ~= 'arrived' then
    local x, y = merc(d.lat, d.lon, z)
    x, y = x * f + ox, y * f + oy
    -- a flag: the pole and a cloth, blue like the line
    im.ImDrawList_AddLine(dl, im.ImVec2(x, y), im.ImVec2(x, y - 22), col(.1, .1, .12), 2.5)
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x, y - 22), im.ImVec2(x + 14, y - 17), im.ImVec2(x, y - 12), col(1, 1, 1))
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x + 1, y - 20.5), im.ImVec2(x + 11.5, y - 17), im.ImVec2(x + 1, y - 13.5), col(.2, .45, .95))
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), 3, col(.1, .1, .12))
  end
end

return M
