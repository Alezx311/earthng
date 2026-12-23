-- Routes over the regions' routing graphs (routing/<region>.bin, earthng/routing_format.py).
-- The game's navgraph covers only NAV_R round the car (world.lua navBuild); this graph covers
-- the pack and carries the same junctions (OSM node ids), so a route found here is handed to the
-- game as navgraph nodes 'e2r_n<id>'. Everything a search touches lives in ffi arrays: the GC
-- never walks them (Lua tables of this size cost frames, native-perf-gc).
local M = {}
local ffi = require('ffi')
local bit = require('bit')
-- names in Latin letters for the English UI (translit.lua); as they are where it cannot load
local okTranslit, translit = pcall(require, 'ge/extensions/e2r/translit')
if not okTranslit or type(translit) ~= 'table' then translit = {latin = function(s) return s end} end
local byte, sub, floor, sqrt, atan2, huge = string.byte, string.sub, math.floor, math.sqrt, math.atan2, math.huge

local MAGIC, VERSION, SCALE = 'EGR1', 1, 10
local CLASSES = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'living_street'}
-- generator.lua SPEED (km/h): an edge without maxspeed
local SPEED = {110, 90, 60, 60, 50, 50, 40, 20}
local LINK, ONEWAY, RING = 8, 16, 32
local TOP_SPEED = 130 / 3.6        -- m/s: keeps the A* heuristic admissible
M.CLASSES, M.LINK, M.ONEWAY, M.RING = CLASSES, LINK, ONEWAY, RING

local function noPause() end

-- --- decoding -------------------------------------------------------------------------------------
-- One region: its nodes (ascending OSM id) and edges, in region-local metres turned to the world
-- by toWorld(x, y). Geometry stays in the file's bytes and is read when a route is drawn.
function M.decode(data, toWorld, pause)
  pause = pause or noPause
  if type(data) ~= 'string' or sub(data, 1, 4) ~= MAGIC then error('not an EarthNG routing file') end
  local pos, last = 5, #data
  local function u()
    local value, mul = 0, 1
    while true do
      if pos > last or mul > 2 ^ 49 then error('truncated routing file') end
      local b = byte(data, pos)
      pos = pos + 1
      if b < 128 then return value + b * mul end
      value, mul = value + (b - 128) * mul, mul * 128
    end
  end
  local function s()
    local v = u()
    if v % 2 == 0 then return v / 2 end
    return -(v + 1) / 2
  end
  if u() ~= VERSION then error('unsupported routing version') end
  -- the names stay in the file's bytes until a route step needs one: 10 k Lua strings made at
  -- once took 101 ms in the game (its 380 MB heap), all of it in one stretch without a pause
  local count = u()
  local strPos, strLen = ffi.new('int32_t[?]', count + 1), ffi.new('int32_t[?]', count + 1)
  for k = 1, count do
    local n = u()
    strPos[k], strLen[k] = pos, n
    pos = pos + n
    if k % 2048 == 0 then pause() end
  end
  local n = u()
  local r = {data = data, strPos = strPos, strLen = strLen, n = n, toWorld = toWorld,
    id = ffi.new('double[?]', n), x = ffi.new('double[?]', n), y = ffi.new('double[?]', n),
    lx = ffi.new('int32_t[?]', n), ly = ffi.new('int32_t[?]', n)}
  local id, qx, qy = 0, 0, 0
  for k = 0, n - 1 do
    id, qx, qy = id + u(), qx + s(), qy + s()
    r.id[k], r.lx[k], r.ly[k] = id, qx, qy
    local wx, wy = qx / SCALE, qy / SCALE
    if toWorld then wx, wy = toWorld(wx, wy) end
    r.x[k], r.y[k] = wx, wy
    if k % 1024 == 0 then pause() end
  end
  local e = u()
  r.e = e
  r.a, r.b = ffi.new('int32_t[?]', e), ffi.new('int32_t[?]', e)
  r.len, r.flags, r.speed = ffi.new('float[?]', e), ffi.new('uint8_t[?]', e), ffi.new('uint8_t[?]', e)
  r.names = ffi.new('int32_t[?]', 4 * e)          -- name, name:uk, name:en, ref (1-based, 0 none)
  r.geo, r.geoN = ffi.new('int32_t[?]', e), ffi.new('int32_t[?]', e)
  local a = 0
  for k = 0, e - 1 do
    a = a + u()
    r.a[k], r.b[k] = a, a + s()
    r.len[k], r.flags[k], r.speed[k] = u() / SCALE, u(), u()
    for f = 0, 3 do r.names[4 * k + f] = u() end
    local count = u()
    r.geo[k], r.geoN[k] = pos, count
    for _ = 1, 2 * count do u() end
    if k % 512 == 0 then pause() end
  end
  if u() ~= 0 or u() ~= 0 or pos ~= last + 1 then error('unexpected routing tail') end
  return r
end

-- --- the merged graph ---------------------------------------------------------------------------
local function findId(r, id)
  local lo, hi = 0, r.n - 1
  while lo <= hi do
    local mid = floor((lo + hi) / 2)
    local v = r.id[mid]
    if v == id then return mid end
    if v < id then lo = mid + 1 else hi = mid - 1 end
  end
end

-- --- the player's roads (edits.lua) -------------------------------------------------------------
-- An overlay region from the player's edits: the new roads, the roads they cut in two (a tee) and
-- the roads hidden. A new node gets a number over every OSM id (BASE + k, exact in a double) and
-- keeps its own name in alias, so the route hands the game 'e2r_n<its name>' as world.lua names it.
M.BASE = 2 ^ 51
local function pairKey(a, b)
  local x, y = string.format('%.0f', a), string.format('%.0f', b)
  if x > y then x, y = y, x end
  return x .. '_' .. y
end
M.pairKey = pairKey
local function classOf(tags)
  local h = tostring(tags and tags.highway or ''):gsub('_link$', '')
  for k, c in ipairs(CLASSES) do if c == h then return k - 1 end end
  return 6     -- residential
end
local function polyLength(pts)
  local s = 0
  for k = 2, #pts do s = s + sqrt((pts[k][1] - pts[k - 1][1]) ^ 2 + (pts[k][2] - pts[k - 1][2]) ^ 2) end
  return s
end

-- spec: {roads = {{nodes = {a, b}, points = {{x, y}, ...}, tags}}, tees = {{nodes = {a, b}, at = {x, y},
-- node = j}}, hidden = {{a, b}}} in the world's metres. regions: the decoded ones (an OSM node's
-- place, a cut road's line). Returns the region and the set of hidden node pairs (pairKey).
function M.overlay(spec, regions)
  local hidden = {}
  local ids, place, alias, count = {}, {}, {}, 0
  local function idOf(name)
    name = tostring(name)
    if ids[name] then return ids[name] end
    local n = name:match('^%d+$') and tonumber(name)
    if not n or n >= M.BASE then
      count = count + 1
      n = M.BASE + count
      alias[n] = name
    end
    ids[name] = n
    return n
  end
  local function osmPlace(n)
    for _, r in ipairs(regions) do
      local k = findId(r, n)
      if k then return {r.x[k], r.y[k]} end
    end
  end
  local edges = {}
  local function edge(a, b, pts, flags, speed, name)
    local na, nb = idOf(a), idOf(b)
    place[na] = place[na] or osmPlace(na) or {pts[1][1], pts[1][2]}
    place[nb] = place[nb] or osmPlace(nb) or {pts[#pts][1], pts[#pts][2]}
    local inner = {}
    for k = 2, #pts - 1 do inner[#inner + 1] = {pts[k][1], pts[k][2]} end
    edges[#edges + 1] = {a = na, b = nb, len = math.max(.1, polyLength(pts)), flags = flags, speed = speed,
      name = name, inner = inner}
  end
  for _, h in ipairs(spec.hidden or {}) do
    local a, b = tonumber(h[1]), tonumber(h[2])
    if a and b then hidden[pairKey(a, b)] = true end
  end
  -- a tee: the road a-b gives way to a-j and j-b along its own line, cut at the point nearest j
  for _, t in ipairs(spec.tees or {}) do
    local A, B = tonumber(t.nodes[1]), tonumber(t.nodes[2])
    local found
    for _, r in ipairs(regions) do
      local ka, kb = A and findId(r, A), B and findId(r, B)
      if ka and kb then
        for k = 0, r.e - 1 do
          if (r.a[k] == ka and r.b[k] == kb) or (r.a[k] == kb and r.b[k] == ka) then
            local back = r.a[k] == kb
            local pts = {{r.x[ka], r.y[ka]}}
            for _, p in ipairs(M.inner(r, k, back)) do pts[#pts + 1] = p end
            pts[#pts + 1] = {r.x[kb], r.y[kb]}
            found = {pts = pts, flags = r.flags[k], speed = r.speed[k], name = M.nameOf(r, k)}
            break
          end
        end
      end
      if found then break end
    end
    if found and A and B then
      hidden[pairKey(A, B)] = true
      local pts, best, bk = found.pts, huge, 1
      for k = 1, #pts - 1 do
        local mx, my = (pts[k][1] + pts[k + 1][1]) / 2, (pts[k][2] + pts[k + 1][2]) / 2
        local d = (mx - t.at[1]) ^ 2 + (my - t.at[2]) ^ 2
        if d < best then best, bk = d, k end
      end
      local first, second = {}, {{t.at[1], t.at[2]}}
      for k = 1, bk do first[#first + 1] = pts[k] end
      first[#first + 1] = {t.at[1], t.at[2]}
      for k = bk + 1, #pts do second[#second + 1] = pts[k] end
      edge(t.nodes[1], t.node, first, found.flags, found.speed, found.name)
      edge(t.node, t.nodes[2], second, found.flags, found.speed, found.name)
    end
  end
  for _, road in ipairs(spec.roads or {}) do
    local tags, pts = road.tags or {}, road.points
    -- (closed to cars: drawn, but no way through, as routing_format.edge_of leaves it out)
    if pts and #pts >= 2 and road.nodes and tags.access ~= 'no' and tags.access ~= 'private' then
      local flags = classOf(tags)
      if tostring(tags.highway or ''):match('_link$') then flags = flags + LINK end
      if tags.oneway == 'yes' or tags.oneway == '1' or tags.junction == 'roundabout' then flags = flags + ONEWAY end
      local speed = math.min(255, math.max(0, math.floor(tonumber(tags.maxspeed) or 0)))
      edge(road.nodes[1], road.nodes[2], pts, flags, speed, tags.name)
    end
  end
  local order = {}
  for _, n in pairs(ids) do if place[n] then order[#order + 1] = n end end
  table.sort(order)
  local r = {overlay = true, n = #order, e = 0, alias = alias, points = {}, text = {},
    id = ffi.new('double[?]', #order), x = ffi.new('double[?]', #order), y = ffi.new('double[?]', #order)}
  local index = {}
  for k, n in ipairs(order) do
    r.id[k - 1], r.x[k - 1], r.y[k - 1] = n, place[n][1], place[n][2]
    index[n] = k - 1
  end
  local keep = {}
  for _, e in ipairs(edges) do if index[e.a] and index[e.b] and e.a ~= e.b then keep[#keep + 1] = e end end
  r.e = #keep
  r.a, r.b = ffi.new('int32_t[?]', r.e), ffi.new('int32_t[?]', r.e)
  r.len, r.flags, r.speed = ffi.new('float[?]', r.e), ffi.new('uint8_t[?]', r.e), ffi.new('uint8_t[?]', r.e)
  for k, e in ipairs(keep) do
    r.a[k - 1], r.b[k - 1], r.len[k - 1], r.flags[k - 1], r.speed[k - 1] = index[e.a], index[e.b], e.len, e.flags, e.speed
    r.points[k - 1], r.text[k - 1] = e.inner, e.name
  end
  return r, hidden
end

-- Regions share the nodes on their borders (the same OSM id) and the edges that cross them
-- (stored in both): one node per id, one arc per (from, to, length). hidden: node pairs
-- (pairKey) whose edges the player took away; an overlay region's own edges stay.
function M.graph(regions, pause, hidden)
  pause = pause or noPause
  local g = {regions = regions, n = 0, alias = {}}
  for _, r in ipairs(regions) do
    for id, name in pairs(r.alias or {}) do g.alias[id] = name end
  end
  local function gone(r, k)
    return hidden and not r.overlay and hidden[pairKey(r.id[r.a[k]], r.id[r.b[k]])]
  end
  local canon = {}
  for ri, r in ipairs(regions) do
    local map = ffi.new('int32_t[?]', r.n)
    for k = 0, r.n - 1 do
      local found
      for rj = 1, ri - 1 do
        local hit = findId(regions[rj], r.id[k])
        if hit then found = canon[rj][hit]; break end
      end
      if found then map[k] = found else map[k] = g.n; g.n = g.n + 1 end
      if k % 1024 == 0 then pause() end
    end
    canon[ri] = map
  end
  local n, edges = g.n, 0
  for _, r in ipairs(regions) do edges = edges + r.e end
  g.x, g.y, g.id = ffi.new('double[?]', n), ffi.new('double[?]', n), ffi.new('double[?]', n)
  for ri, r in ipairs(regions) do
    for k = 0, r.n - 1 do
      local c = canon[ri][k]
      g.x[c], g.y[c], g.id[c] = r.x[k], r.y[k], r.id[k]
    end
  end
  -- arcs: a -> b always, b -> a unless one-way; counted, then filled (CSR)
  local degree = ffi.new('int32_t[?]', n + 1)
  for ri, r in ipairs(regions) do
    local map = canon[ri]
    for k = 0, r.e - 1 do
      if not gone(r, k) then
        degree[map[r.a[k]]] = degree[map[r.a[k]]] + 1
        if bit.band(r.flags[k], ONEWAY) == 0 then degree[map[r.b[k]]] = degree[map[r.b[k]]] + 1 end
      end
    end
  end
  local first = ffi.new('int32_t[?]', n + 1)
  for k = 0, n - 1 do first[k + 1] = first[k] + degree[k] end
  local arcs = first[n]
  local fill = ffi.new('int32_t[?]', n)
  g.first, g.to, g.cost, g.len = first, ffi.new('int32_t[?]', arcs), ffi.new('float[?]', arcs), ffi.new('float[?]', arcs)
  g.region, g.edge, g.back = ffi.new('uint16_t[?]', arcs), ffi.new('int32_t[?]', arcs), ffi.new('uint8_t[?]', arcs)
  g.from = ffi.new('int32_t[?]', arcs)
  -- an arc's road class, 1..8 (CLASSES): what a search may be asked to keep away from
  g.cls, g.mult = ffi.new('uint8_t[?]', arcs), ffi.new('float[?]', #CLASSES + 1)
  local used = ffi.new('int32_t[?]', n + 1)
  local function add(from, to, ri, k, back, r)
    local length = r.len[k]
    for q = first[from], first[from] + used[from] - 1 do
      if g.to[q] == to and math.abs(g.len[q] - length) < .15 then return end    -- the same edge, from a neighbour
    end
    local q = first[from] + used[from]
    used[from] = used[from] + 1
    local cls = bit.band(r.flags[k], 7) + 1
    local speed = r.speed[k] > 0 and r.speed[k] or SPEED[cls]
    g.to[q], g.from[q], g.len[q], g.cost[q] = to, from, length, length / (speed / 3.6)
    g.region[q], g.edge[q], g.back[q], g.cls[q] = ri, k, back and 1 or 0, cls
  end
  for ri, r in ipairs(regions) do
    local map = canon[ri]
    for k = 0, r.e - 1 do
      if not gone(r, k) then
        local a, b = map[r.a[k]], map[r.b[k]]
        add(a, b, ri, k, false, r)
        if bit.band(r.flags[k], ONEWAY) == 0 then add(b, a, ri, k, true, r) end
      end
      if k % 512 == 0 then pause() end
    end
  end
  g.used, g.arcs = used, arcs
  g.stamp, g.search = ffi.new('int32_t[?]', n), 0
  g.dist, g.via, g.done = ffi.new('double[?]', n), ffi.new('int32_t[?]', n), ffi.new('uint8_t[?]', n)
  g.heapCap = 4096
  g.heapF, g.heapN = ffi.new('double[?]', g.heapCap), ffi.new('int32_t[?]', g.heapCap)
  return g
end

-- the node nearest to a world point that has a way out
function M.nearest(g, x, y)
  local best, at = huge, nil
  for k = 0, g.n - 1 do
    if g.used[k] > 0 then
      local dx, dy = g.x[k] - x, g.y[k] - y
      local d = dx * dx + dy * dy
      if d < best then best, at = d, k end
    end
  end
  return at, at and sqrt(best)
end

-- --- search -------------------------------------------------------------------------------------
-- A* on travel time. pause() is the caller's coroutine budget (native.lua active.pause).
-- avoid: {motorway = true} counts a second on a motorway (and its slip roads) as AVOID seconds:
-- the route keeps off it wherever another way is at most AVOID times longer, and still takes it
-- where there is no other. The time returned is then the weighted one (M.route gives the real).
M.AVOID = 12
function M.search(g, from, to, pause, avoid)
  pause = pause or noPause
  g.search = g.search + 1
  local stamp, search, dist, via, done = g.stamp, g.search, g.dist, g.via, g.done
  local first, used, target, cost = g.first, g.used, g.to, g.cost
  local cls, mult = g.cls, g.mult
  for c = 0, #CLASSES do mult[c] = 1 end
  if type(avoid) == 'table' then
    for c, name in ipairs(CLASSES) do
      if avoid[name] then mult[c] = M.AVOID end
    end
  end
  local tx, ty, gx, gy = g.x[to], g.y[to], g.x, g.y
  local heapF, heapN, size = g.heapF, g.heapN, 0
  local function push(f, node)
    if size >= g.heapCap then
      local cap = g.heapCap * 2
      local nf, nn = ffi.new('double[?]', cap), ffi.new('int32_t[?]', cap)
      ffi.copy(nf, heapF, 8 * size); ffi.copy(nn, heapN, 4 * size)
      heapF, heapN, g.heapF, g.heapN, g.heapCap = nf, nn, nf, nn, cap
    end
    local k = size
    size = size + 1
    while k > 0 do
      local parent = floor((k - 1) / 2)
      if heapF[parent] <= f then break end
      heapF[k], heapN[k] = heapF[parent], heapN[parent]
      k = parent
    end
    heapF[k], heapN[k] = f, node
  end
  local function pop()
    local node = heapN[0]
    size = size - 1
    local f, last = heapF[size], heapN[size]
    local k = 0
    while true do
      local c = 2 * k + 1
      if c >= size then break end
      if c + 1 < size and heapF[c + 1] < heapF[c] then c = c + 1 end
      if heapF[c] >= f then break end
      heapF[k], heapN[k] = heapF[c], heapN[c]
      k = c
    end
    heapF[k], heapN[k] = f, last
    return node
  end
  local function h(node)
    local dx, dy = gx[node] - tx, gy[node] - ty
    return sqrt(dx * dx + dy * dy) / TOP_SPEED
  end
  stamp[from], dist[from], via[from], done[from] = search, 0, -1, 0
  push(h(from), from)
  local expanded = 0
  while size > 0 do
    local node = pop()
    if done[node] == 0 then
      if node == to then return dist[to], expanded end
      done[node] = 1
      expanded = expanded + 1
      local d = dist[node]
      for q = first[node], first[node] + used[node] - 1 do
        local next = target[q]
        local nd = d + cost[q] * mult[cls[q]]
        if stamp[next] ~= search then
          stamp[next], dist[next], via[next], done[next] = search, nd, q, 0
          push(nd + h(next), next)
        elseif done[next] == 0 and nd < dist[next] then
          dist[next], via[next] = nd, q
          push(nd + h(next), next)
        end
      end
      if expanded % 256 == 0 then pause() end
    end
  end
  return nil, expanded
end

-- --- the found route ----------------------------------------------------------------------------
local function text(r, k)
  if k <= 0 then return nil end
  local at = r.strPos[k]
  return sub(r.data, at, at + r.strLen[k] - 1)
end

local function nameOf(r, k, lang)
  if r.overlay then
    local name = r.text[k]
    if lang == 'en' and name then name = translit.latin(name) end
    return name, nil
  end
  local base = 4 * k
  local local_ = lang == 'uk' and r.names[base + 1] or lang == 'en' and r.names[base + 2] or 0
  local name = text(r, local_ > 0 and local_ or r.names[base])
  -- (no English name: the local one in Latin letters for English)
  if lang == 'en' then name = translit.latin(name) end
  return name, text(r, r.names[base + 3])
end

-- the inner points of an edge in the world, in the direction it is driven
local function inner(r, k, back)
  if r.overlay then
    local out = {}
    for i, p in ipairs(r.points[k] or {}) do out[i] = {p[1], p[2]} end
    if back then
      for i = 1, floor(#out / 2) do out[i], out[#out - i + 1] = out[#out - i + 1], out[i] end
    end
    return out
  end
  local data, pos = r.data, r.geo[k]
  local function u()
    local value, mul = 0, 1
    while true do
      local b = byte(data, pos)
      pos = pos + 1
      if b < 128 then return value + b * mul end
      value, mul = value + (b - 128) * mul, mul * 128
    end
  end
  local out, qx, qy = {}, r.lx[r.a[k]], r.ly[r.a[k]]
  for _ = 1, r.geoN[k] do
    local v = u(); qx = qx + (v % 2 == 0 and v / 2 or -(v + 1) / 2)
    v = u(); qy = qy + (v % 2 == 0 and v / 2 or -(v + 1) / 2)
    local wx, wy = qx / SCALE, qy / SCALE
    if r.toWorld then wx, wy = r.toWorld(wx, wy) end
    out[#out + 1] = {wx, wy}
  end
  if back then
    for i = 1, floor(#out / 2) do out[i], out[#out - i + 1] = out[#out - i + 1], out[i] end
  end
  return out
end

local function heading(ax, ay, bx, by) return atan2(by - ay, bx - ax) end
M.inner, M.nameOf = inner, function(r, k) return (nameOf(r, k)) end
local function idText(g, node)
  local id = g.id[node]
  return g.alias and g.alias[id] or string.format('%.0f', id)
end

-- {ids = {'<osm id>', ...}, at = {m along the route at each id}, points = {x1, y1, ...},
-- length = m, time = s, steps = {...}}
-- A step is a junction where the way turns (> TURN degrees) or the name changes:
-- {at = m from the start, turn = degrees (+ left), name = .., ref = .., ring = bool}.
local TURN = 35
function M.route(g, from, to, lang, pause, avoid)
  local time = M.search(g, from, to, pause, avoid)
  if not time then return nil end
  local arcs = {}
  local node = to
  time = 0     -- the drive's own seconds: a search that kept off a class weighed its arcs
  while node ~= from do
    local q = g.via[node]
    arcs[#arcs + 1] = q
    time = time + g.cost[q]
    node = g.from[q]
    if #arcs > g.n then error('routing: broken path') end
  end
  local out = {ids = {}, at = {0}, points = {}, length = 0, time = time, steps = {}}
  local function point(x, y)
    local p = out.points
    p[#p + 1], p[#p + 2] = x, y
  end
  local fromNode = from
  out.ids[1] = idText(g, from)
  point(g.x[from], g.y[from])
  local lastHeading, lastName
  for i = #arcs, 1, -1 do
    local q = arcs[i]
    local r, k, back = g.regions[g.region[q]], g.edge[q], g.back[q] == 1
    local toNode = g.to[q]
    local bends = inner(r, k, back)
    local fx, fy = g.x[fromNode], g.y[fromNode]
    local first = bends[1] or {g.x[toNode], g.y[toNode]}
    local inHeading = heading(fx, fy, first[1], first[2])
    local name, ref = nameOf(r, k, lang)
    if lastHeading then
      local turn = math.deg(inHeading - lastHeading)
      turn = (turn + 540) % 360 - 180
      local junction = g.used[fromNode] > 2 or (g.used[fromNode] == 2 and bit.band(r.flags[k], ONEWAY) ~= 0)
      if junction and (math.abs(turn) > TURN or name ~= lastName) then
        out.steps[#out.steps + 1] = {at = out.length, turn = turn, name = name, ref = ref,
          ring = bit.band(r.flags[k], RING) ~= 0, node = out.ids[#out.ids]}
      end
    end
    for _, p in ipairs(bends) do point(p[1], p[2]) end
    point(g.x[toNode], g.y[toNode])
    out.length = out.length + g.len[q]
    out.ids[#out.ids + 1] = idText(g, toNode)
    out.at[#out.at + 1] = out.length
    local lastP = bends[#bends] or {fx, fy}
    lastHeading = heading(lastP[1], lastP[2], g.x[toNode], g.y[toNode])
    lastName = name
    fromNode = toNode
  end
  return out
end

return M
