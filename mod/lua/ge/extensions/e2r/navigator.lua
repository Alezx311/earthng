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
local revision = 0     -- the route's: a new route, a new state, a stop passed (M.state)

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
  revision = revision + 1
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

-- The route from (fromX, fromY) through stops, the last being the destination: 'ok', route or the
-- state of a failure (nograph, noroad, far, noroute). pause() is the caller's frame budget. The
-- graph is shared (cache): two searches on it run one after the other, never interleaved (the
-- search's arrays are the graph's own).
local function findRoute(source, fromX, fromY, stops, lang, avoid, pause)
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
    cache.revision = (cache.revision or 0) + 1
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
  route.graphRevision = cache.revision
  return 'ok', route
end
M.findRoute = findRoute

local function startJob(fromX, fromY)
  local lang, source, avoid = nav.lang, M.source, M.avoid
  local stops = {}
  for k, stop in ipairs(nav.stops or {nav.dest}) do stops[k] = stop end
  nav.job = coroutine.create(function(pause)
    return findRoute(source, fromX, fromY, stops, lang, avoid, pause)
  end)
  nav.state = nav.route and 'rerouting' or 'searching'
  nav.textAt = nil
end

-- cumulative metres along the line and the maps' chunks (lat/lon, a box each): a route found
-- for the GPS or for a look only (M.preview)
local function prepare(route)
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
  return route
end
M.prepare = prepare

local function install(route)
  prepare(route)
  revision = revision + 1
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
    revision = revision + 1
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
      revision = revision + 1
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
-- owner: who set it ('mission' for missions.lua; nil: the player by hand, or api.lua). A route
-- set by anyone else takes the GPS from its owner, who sees it in M.owner().
function M.setDestination(x, y, lat, lon, car, lang, owner)
  clearRoute()
  local dest = {x = x, y = y, lat = lat, lon = lon}
  nav = {state = 'none', dest = dest, stops = {dest}, lang = lang, owner = owner}
  revision = revision + 1
  if not (M.source and M.source.routing) then nav.state = 'nograph'; return end
  startJob(car.x, car.y)
end

-- A route through several points at once ({{x, y, lat, lon, name}, ...}, the destination last).
function M.setStops(list, car, lang, owner)
  clearRoute()
  local stops = {}
  for k, p in ipairs(list) do stops[k] = {x = p.x, y = p.y, lat = p.lat, lon = p.lon, name = p.name} end
  nav = {state = 'none', dest = stops[#stops], stops = stops, lang = lang, owner = owner}
  revision = revision + 1
  if #stops == 0 then nav = {state = 'none'}; return end
  if not (M.source and M.source.routing) then nav.state = 'nograph'; return end
  startJob(car.x, car.y)
end

function M.owner() return nav.state ~= 'none' and nav.owner or nil end

-- A route found by M.preview made the GPS's own, without a second search: stops are its points
-- (the destination last). The route in hand is dropped only now.
function M.adopt(route, list, lang, owner)
  clearRoute()
  local stops = {}
  for k, p in ipairs(list) do stops[k] = {x = p.x, y = p.y, lat = p.lat, lon = p.lon, name = p.name} end
  nav = {state = 'none', dest = stops[#stops], stops = stops, lang = lang, owner = owner}
  if not route.cum then prepare(route) end
  install(route)
end

-- Leg k of a route through stops (stopsAt) as a route of its own, prepared: the line between
-- the stops cut where they stand, its steps and junctions shifted to start at 0. A job's next
-- leg goes to the GPS from its preview with no second search (missions.lua).
function M.slice(route, k)
  local stopsAt = route.stopsAt or {route.length}
  local from, to = k > 1 and stopsAt[k - 1] or 0, stopsAt[k]
  if not to or to <= from then return nil end
  if not route.cum then prepare(route) end
  local p, cum = route.points, route.cum
  local n = #cum
  local scale = cum[n] / math.max(1e-6, route.length)
  local a, b = from * scale, math.min(cum[n], to * scale)
  local out = {points = {}, ids = {}, at = {}, steps = {}, length = to - from,
    time = (route.time or 0) * (to - from) / math.max(1e-6, route.length)}
  local pts = out.points
  local function put(x, y)
    local m = #pts
    if m >= 2 and pts[m - 1] == x and pts[m] == y then return end
    pts[m + 1], pts[m + 2] = x, y
  end
  local function at(metres)    -- the point on the line at line metres
    for i = 1, n - 1 do
      if cum[i + 1] >= metres then
        local f = (metres - cum[i]) / math.max(1e-9, cum[i + 1] - cum[i])
        return p[2 * i - 1] + f * (p[2 * i + 1] - p[2 * i - 1]), p[2 * i] + f * (p[2 * i + 2] - p[2 * i])
      end
    end
    return p[2 * n - 1], p[2 * n]
  end
  put(at(a))
  for i = 1, n do
    if cum[i] > a and cum[i] < b then put(p[2 * i - 1], p[2 * i]) end
  end
  put(at(b))
  if #pts < 4 then put(pts[1] + .01, pts[2]) end
  for _, step in ipairs(route.steps or {}) do
    if step.at > from + .5 and step.at <= to + .5 and not step.stop then
      local copy = {}
      for key, value in pairs(step) do copy[key] = value end
      copy.at = step.at - from
      out.steps[#out.steps + 1] = copy
    end
  end
  for i, id in ipairs(route.ids or {}) do
    local m = route.at[i]
    if m >= from - .5 and m <= to + .5 then
      out.ids[#out.ids + 1], out.at[#out.at + 1] = id, m - from
    end
  end
  out.stopsAt = {out.length}
  out.graphRevision = route.graphRevision
  return prepare(out)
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

-- --- routes for a look only ---------------------------------------------------------------------
-- A route found without touching the GPS in hand (the missions' offers, docs/MISSIONS.md): from
-- (fromX, fromY) through stops, done(state, route) once, route prepared as the GPS's (cum, chunks).
-- One search at a time, after the GPS's own: a preview the GPS's search cut into starts again
-- (the graph's arrays are shared). Returns the preview's handle for M.cancelPreview.
local previews, previewSerial = {}, 0
function M.preview(fromX, fromY, stops, lang, done)
  previewSerial = previewSerial + 1
  local p = {id = previewSerial, x = fromX, y = fromY, stops = stops, lang = lang, done = done, avoid = M.avoid}
  previews[#previews + 1] = p
  return p.id
end
function M.cancelPreview(id)
  for k = #previews, 1, -1 do
    if id == nil or previews[k].id == id then table.remove(previews, k) end
  end
end
function M.previewsWaiting() return #previews end

local function previewStep(source)
  local p = previews[1]
  if not p then return end
  if not (source and source.routing) then
    table.remove(previews, 1)
    pcall(p.done, 'nograph')
    return
  end
  if not p.job then
    local stops, lang, avoid = p.stops, p.lang, p.avoid
    p.job = coroutine.create(function(pause)
      return findRoute(source, p.x, p.y, stops, lang, avoid, pause)
    end)
  end
  budget = BUDGET_MS
  frameTimer = timer()
  local ok, result, route = coroutine.resume(p.job, pauseJob)
  if not ok or coroutine.status(p.job) == 'dead' then
    table.remove(previews, 1)
    if not ok then pcall(p.done, 'error', nil, tostring(result))
    else pcall(p.done, result, result == 'ok' and prepare(route) or nil) end
  end
end

-- one frame: focus() gives the car; now in seconds
function M.step(focus, now, lang)
  if nav.state == 'none' then previewStep(M.source); return end
  if nav.state == 'arrived' and now - (nav.arrivedAt or now) > 6 then
    nav = {state = 'none'}
    revision = revision + 1
    return
  end
  nav.now, nav.lang = now, lang or nav.lang
  if nav.job then
    -- (the GPS's search goes first; a preview it interrupts starts again on the same arrays)
    if previews[1] and previews[1].job then previews[1].job = nil end
    -- standing still the search may take more of the frame (several regions' graphs load first)
    local _, v = focus()
    budget = (v and v.length and v:length() < 1) and BUDGET_STILL_MS or BUDGET_MS
    frameTimer = timer()
    local ok, result, route = coroutine.resume(nav.job, pauseJob)
    if not ok then
      nav.job, nav.state, nav.error = nil, 'error', tostring(result)
      clearRoute()
      revision = revision + 1
    elseif coroutine.status(nav.job) == 'dead' then
      nav.job = nil
      if result == 'ok' then install(route) else clearRoute(); nav.state = result end
      revision = revision + 1
    end
    nav.textAt = nil
  elseif previews[1] then
    previewStep(M.source)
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
M.distance = distance

-- a step's manoeuvre as a word the maps draw (navpanel.lua turnIcon) and say
local function turnKind(s)
  if s.stop then return 'stop' end
  local t = s.turn or 0
  if s.ring then return 'ring' end
  if math.abs(t) < 35 then return 'straight' end
  if math.abs(t) > 150 then return 'uturn' end
  if t > 0 then return math.abs(t) > 110 and 'sharpLeft' or 'left' end
  return math.abs(t) > 110 and 'sharpRight' or 'right'
end
M.turnKind = turnKind

local TURN_WORDS = {
  ring = {'на кільце', 'onto the roundabout'}, straight = {'прямо', 'straight on'}, uturn = {'розворот', 'U-turn'},
  left = {'ліворуч', 'left'}, sharpLeft = {'різко ліворуч', 'sharp left'}, right = {'праворуч', 'right'},
  sharpRight = {'різко праворуч', 'sharp right'}, stop = {'зупинка', 'the stop'}, arrive = {'ціль', 'the destination'},
}
function M.turnWord(kind, L) local w = TURN_WORDS[kind]; return w and L(w[1], w[2]) or '' end

-- The route in hand as numbers, one table filled in place (no garbage), the same for the atlas,
-- the panel in the corner, the line at the top and the missions:
--   revision  moves with a new route, state, stop passed
--   state     none, searching, rerouting, route, arrived, nograph, far, noroad, noroute, error
--   leftM, leftS          to the destination (the route's end)
--   targetM, target       to the current target: the next stop, or the destination; its point
--   stopsLeft             stops still before the destination
--   turn, turnM, street   the next manoeuvre ('left'.. 'stop', 'arrive'), metres to it, its street
--   off, owner, dest, seg
local st = {revision = -1, state = 'none'}
function M.state()
  local now = nav.now or 0
  if st.revision == revision and st.at == now and st.state == nav.state then return st end
  st.revision, st.at, st.state = revision, now, nav.state
  st.owner, st.dest, st.off = nav.owner, nav.dest, nav.off
  st.leftM, st.leftS, st.targetM, st.target, st.stopsLeft = nil, nil, nil, nil, 0
  st.turn, st.turnM, st.street, st.ref, st.seg = nil, nil, nil, nil, nav.seg
  local route = nav.route
  if not route then
    if nav.dest then st.target = nav.dest end
    return st
  end
  local total = route.cum[#route.cum]
  local left = math.max(0, total - (nav.along or 0))
  st.leftM = left
  st.leftS = route.time * left / math.max(1, total)
  local scale = total / math.max(1, route.length)    -- edge metres -> line metres
  local at, reached = route.stopsAt, nav.reached or 0
  st.stopsLeft = at and math.max(0, #at - reached - 1) or 0
  if at and #at - reached > 1 then
    st.targetM = math.max(0, at[reached + 1] * scale - (nav.along or 0))
    st.target = nav.stops and nav.stops[1] or nav.dest
  else
    st.targetM, st.target = left, nav.dest
  end
  for _, step in ipairs(route.steps) do
    local d = step.at * scale - (nav.along or 0)
    if d > 5 then
      st.turn, st.turnM = turnKind(step), d
      if not step.stop then st.street, st.ref = step.name, step.ref end
      break
    end
  end
  if not st.turn then st.turn, st.turnM = 'arrive', left end
  return st
end
function M.revision() return revision end

-- the widget's lines: {main, next} (refreshed every TEXT_EVERY s), or nil without navigation;
-- made from M.state(), as everything else that shows the route
function M.lines(L)
  if nav.state == 'none' then return nil end
  local now = nav.now or 0
  if nav.lines and nav.textAt and now - nav.textAt < TEXT_EVERY then return nav.lines end
  nav.textAt = now
  local main, nextLine
  local s = M.state()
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
  elseif nav.route and s.leftM then
    main = string.format(L('До цілі %s, ~%d хв', '%s to go, ~%d min'), distance(s.leftM, L),
      math.max(1, math.floor(s.leftS / 60 + .5)))
    if s.stopsLeft > 0 then
      main = string.format(L('До зупинки %s (ще %d) · ', '%s to the stop (%d left) · '),
        distance(s.targetM, L), s.stopsLeft) .. main
    end
    if s.turn == 'stop' then
      nextLine = string.format(L('Через %s зупинка', 'In %s, the stop'), distance(s.turnM, L))
    elseif s.turn ~= 'arrive' then
      local name = s.street or s.ref
      nextLine = string.format(L('Через %s %s', 'In %s, %s'), distance(s.turnM, L), M.turnWord(s.turn, L))
        .. (name and (': ' .. name) or '')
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
-- (every ImVec2 is an engine object). dash: the length of a dash and of its gap, px (nil: whole).
local P0, P1
local function drawChunks(im, dl, chunks, z, ox, oy, merc, f, colour, width, dash, north, west, south, east)
  P0, P1 = P0 or im.ImVec2(0, 0), P1 or im.ImVec2(0, 0)
  local lineTo, stroke = im.ImDrawList_PathLineTo, im.ImDrawList_PathStroke
  for _, chunk in ipairs(chunks) do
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
      if not dash then
        P0.x, P0.y = px, py
        lineTo(dl, P0)
        for k = 3, #m - 1, 2 do
          local x, y = m[k] * f + ox, m[k + 1] * f + oy
          if k == #m - 1 or (x - px) ^ 2 + (y - py) ^ 2 >= 36 then
            P0.x, P0.y = x, y
            lineTo(dl, P0)
            px, py = x, y
          end
        end
        stroke(dl, colour, 0, width)
      else
        -- dashes along the line: on for dash px, off for dash px, carried from piece to piece
        local on, run = true, 0
        for k = 3, #m - 1, 2 do
          local x, y = m[k] * f + ox, m[k + 1] * f + oy
          local dx, dy = x - px, y - py
          local len = math.sqrt(dx * dx + dy * dy)
          local t = 0
          while len > 0 and t < len do
            local piece = math.min(dash - run, len - t)
            if on then
              P0.x, P0.y = px + dx * t / len, py + dy * t / len
              P1.x, P1.y = px + dx * (t + piece) / len, py + dy * (t + piece) / len
              im.ImDrawList_AddLine(dl, P0, P1, colour, width)
            end
            t, run = t + piece, run + piece
            if run >= dash then run, on = 0, not on end
          end
          px, py = x, y
        end
      end
    end
  end
end
M.drawChunks = drawChunks

-- the colours the line was drawn with before the themes (maptheme.lua gives the maps their own)
local OLD_LOOK
local function oldLook(col)
  if not OLD_LOOK or OLD_LOOK.col ~= col then
    OLD_LOOK = {col = col, route = col(.2, .45, .95, .95), routeRim = col(1, 1, 1, .9), routeW = 4, rimW = 7,
      dest = col(.2, .45, .95), destInk = col(1, 1, 1), pinRim = col(.1, .1, .12), stopFill = col(.2, .45, .95),
      stopRim = col(1, 1, 1, .95), text = col(1, 1, 1)}
  end
  return OLD_LOOK
end

-- a stop's numbered disc
local NUM = {}
for k = 1, 9 do NUM[k] = tostring(k) end
local function stopDisc(im, dl, x, y, k, look, r)
  r = r or 8
  P0 = P0 or im.ImVec2(0, 0)
  P0.x, P0.y = x, y
  im.ImDrawList_AddCircleFilled(dl, P0, r + 2, look.stopRim or look.routeRim, 20)
  im.ImDrawList_AddCircleFilled(dl, P0, r, look.stopFill or look.route, 20)
  if k and NUM[k] then
    local size = im.CalcTextSize(NUM[k])
    P0.x, P0.y = x - size.x / 2, y - size.y / 2
    im.ImDrawList_AddText1(dl, P0, look.destInk or look.text, NUM[k])
  end
end
M.stopDisc = stopDisc

-- the destination's flag: the pole and a cloth in the route's colour
local function flag(im, dl, x, y, look)
  im.ImDrawList_AddLine(dl, im.ImVec2(x, y), im.ImVec2(x, y - 22), look.pinRim, 2.5)
  im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x, y - 22), im.ImVec2(x + 14, y - 17), im.ImVec2(x, y - 12), look.destInk)
  im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x + 1, y - 20.5), im.ImVec2(x + 11.5, y - 17), im.ImVec2(x + 1, y - 13.5), look.dest)
  im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), 3, look.pinRim)
end
M.flag = flag

-- the destination under a theme (maptheme.lua): a disc in its colour with a flag in it, as the
-- numbered stops are
local function destDisc(im, dl, x, y, look)
  local r = 12
  im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y + 1.5), r + 3, look.routeRim, 24)
  im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), r + 2, look.pinRim, 24)
  im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), r, look.dest, 24)
  local ink = look.destInk
  im.ImDrawList_AddLine(dl, im.ImVec2(x - 3.5, y + 6), im.ImVec2(x - 3.5, y - 6.5), ink, 1.8)
  im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x - 3, y - 6.5), im.ImVec2(x + 6, y - 3.5), im.ImVec2(x - 3, y - .5), ink)
end
M.destDisc = destDisc

-- look: {route, routeRim, routeW, rimW, dest, destInk, pinRim, stopFill, stopRim} engine colours
-- and widths (maptheme.lua); nil: the old blue line
function M.draw(im, dl, z, ox, oy, merc, col, north, west, south, east, f, look)
  f = f or 1
  look = look or oldLook(col)
  local route = nav.route
  if route then
    drawChunks(im, dl, route.chunks, z, ox, oy, merc, f, look.routeRim, look.rimW, nil, north, west, south, east)
    drawChunks(im, dl, route.chunks, z, ox, oy, merc, f, look.route, look.routeW, nil, north, west, south, east)
  end
  local d = nav.dest
  -- the stops on the way: numbered discs in the route's colour
  if nav.state ~= 'arrived' then
    for k, stop in ipairs(nav.stops or {}) do
      if stop ~= d and stop.lat then
        local x, y = merc(stop.lat, stop.lon, z)
        stopDisc(im, dl, x * f + ox, y * f + oy, k, look)
      end
    end
  end
  -- (a job's stops are numbered by missions.lua over the points)
  if d and d.lat and nav.state ~= 'arrived' and nav.owner ~= 'mission' then
    local x, y = merc(d.lat, d.lon, z)
    if look.name then destDisc(im, dl, x * f + ox, y * f + oy, look) else flag(im, dl, x * f + ox, y * f + oy, look) end
  end
end

return M
