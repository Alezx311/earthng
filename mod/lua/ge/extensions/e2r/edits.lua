-- The player's edits over a pack (docs: Knowledge/docs/PACK_EDITING.md).
--
-- A layer of edits is a document of schema earthng-edits-v1: each edit names a feature of the pack
-- (by its id, a road by its two OSM end nodes, and where it lies) or brings a new one, in lat/lon,
-- so it outlives a rebuilt pack and a landing elsewhere. GE Lua validates the layers, turns them
-- into the landing's frame (M.prepare) and hands each tile the edits that reach it as plain data
-- (M.forRect, options.edits): a worker's VM gets them with its job and the generator applies them
-- to the tile's cells before it builds (M.apply, generator.lua M.build), the same in GE and in a
-- worker. The pack's files never change.
--
-- Pure Lua: no game globals here (the file side is editstore.lua), so a worker loads it too.
local M = {}
local rules = require('ge/extensions/e2r/osmrules')

M.SCHEMA = 'earthng-edits-v1'
M.MAX = 20000            -- edits in one layer
M.KINDS = {roads = true, buildings = true, areas = true, lines = true, points = true}
M.OPS = {tag = true, hide = true}
M.PAD = 60               -- metres round an edit's box that a tile still takes it for
M.MATCH = {near = 2.5, ends = 4} -- metres: the fallback match by place (centre; a road's ends)

local function finite(v) return type(v) == 'number' and v == v and v ~= math.huge and v ~= -math.huge end
local function keys(t, allowed)
  if type(t) ~= 'table' then return false end
  for k in pairs(t) do if not allowed[k] then return false end end
  return true
end
local function count(t)
  local n = 0
  for k in pairs(t) do
    if type(k) ~= 'number' or k < 1 or k % 1 ~= 0 then return nil end
    n = n + 1
  end
  for i = 1, n do if t[i] == nil then return nil end end
  return n
end
local function lat(v) return finite(v) and v >= -85 and v <= 85 end
local function lon(v) return finite(v) and v >= -180 and v <= 180 end
local function short(s, most) return type(s) == 'string' and #s > 0 and #s <= (most or 255) end
M.finite, M.count = finite, count

-- a tag table: string keys and values, at most 200 of them
local function tagTable(t)
  if type(t) ~= 'table' then return false end
  local n = 0
  for k, v in pairs(t) do
    n = n + 1
    if n > 200 or not short(k, 255) or not short(v, 255) then return false end
  end
  return true
end
local function keyList(t)
  local n = type(t) == 'table' and count(t)
  if not n or n > 200 then return false end
  for i = 1, n do if not short(t[i], 255) then return false end end
  return true
end
local function point(p) return type(p) == 'table' and count(p) == 2 and lat(p[1]) and lon(p[2]) end
local function box(b)
  return type(b) == 'table' and count(b) == 4 and lat(b[1]) and lon(b[2]) and lat(b[3]) and lon(b[4])
    and b[1] <= b[3] and b[2] <= b[4] and b[3] - b[1] < .2 and b[4] - b[2] < .3
end

-- target: what an edit changes. {kind, id} for a feature of the pack; a road also by its two end
-- nodes (its id is the pack build's own number), with its ends; at: where it lies; box: its extent.
local function target(t)
  if not keys(t, {kind = true, id = true, nodes = true, at = true, ends = true, box = true}) then return false end
  if not M.KINDS[t.kind] or not point(t.at) or not box(t.box) then return false end
  if t.id ~= nil and not short(t.id, 64) then return false end
  if t.nodes ~= nil and not (type(t.nodes) == 'table' and count(t.nodes) == 2 and short(t.nodes[1], 32) and short(t.nodes[2], 32)) then
    return false
  end
  if t.ends ~= nil and not (type(t.ends) == 'table' and count(t.ends) == 2 and point(t.ends[1]) and point(t.ends[2])) then
    return false
  end
  return t.id ~= nil or t.nodes ~= nil
end

-- The checks of one edit by its op; M.check grows with the ops of later stages (zones, ground,
-- geometry), each a function(edit) -> true or nil, reason.
M.check = {}
M.check.tag = function(e)
  if not keys(e, {id = true, op = true, target = true, set = true, unset = true, kind = true, note = true}) then
    return nil, 'unknown field'
  end
  if not target(e.target) then return nil, 'bad target' end
  if e.set ~= nil and not tagTable(e.set) then return nil, 'bad set' end
  if e.unset ~= nil and not keyList(e.unset) then return nil, 'bad unset' end
  if e.set == nil and e.unset == nil and e.kind == nil then return nil, 'nothing to change' end
  if e.kind ~= nil and not short(e.kind, 40) then return nil, 'bad kind' end
  return true
end
M.check.hide = function(e)
  if not keys(e, {id = true, op = true, target = true, note = true}) then return nil, 'unknown field' end
  if not target(e.target) then return nil, 'bad target' end
  return true
end

-- a ring of lat/lon points: 3 to 2000 of them, under 30 km across
local function geoRing(r, least)
  local n = type(r) == 'table' and count(r)
  if not n or n < (least or 3) or n > 2000 then return false end
  local la0, lo0, la1, lo1 = 90, 180, -90, -180
  for i = 1, n do
    if not point(r[i]) then return false end
    la0, lo0 = math.min(la0, r[i][1]), math.min(lo0, r[i][2])
    la1, lo1 = math.max(la1, r[i][1]), math.max(lo1, r[i][2])
  end
  return la1 - la0 < .3 and lo1 - lo0 < .45
end
M.geoRing = geoRing

-- What a zone may set for the tiles whose middle lies in it (native.lua M.zoneOptions): the lab's
-- per-tile knobs, by name, with the kind of value each takes.
M.ZONE_OPTIONS = {houseStyle = 'string', houseCountry = 'string', kitStyle = 'string', kitWall = 'string',
  floraZone = 'string', climate = 'string', maxTrees = 'number', maxGrass = 'number', maxRocks = 'number',
  forestSpacing = 'number', groundSpacing = 'number', propSpacing = 'number', parkedCars = 'number',
  block = 'string', buildingsLook = 'string', treesLook = 'string'}
M.check.zone = function(e)
  if not keys(e, {id = true, op = true, area = true, name = true, tags = true, force = true, options = true,
      preset = true, note = true}) then
    return nil, 'unknown field'
  end
  if not geoRing(e.area) then return nil, 'bad area' end
  if e.name ~= nil and not short(e.name, 120) then return nil, 'bad name' end
  if e.preset ~= nil and not short(e.preset, 40) then return nil, 'bad preset' end
  if e.force ~= nil and type(e.force) ~= 'boolean' then return nil, 'bad force' end
  if e.tags ~= nil then
    if not keys(e.tags, M.KINDS) then return nil, 'bad tags' end
    for _, t in pairs(e.tags) do if not tagTable(t) then return nil, 'bad tags' end end
  end
  if e.options ~= nil then
    if type(e.options) ~= 'table' then return nil, 'bad options' end
    for k, v in pairs(e.options) do
      local want = M.ZONE_OPTIONS[k]
      if not want or type(v) ~= want or (want == 'number' and not finite(v)) or (want == 'string' and not short(v, 64)) then
        return nil, 'bad option ' .. tostring(k)
      end
    end
  end
  if e.tags == nil and e.options == nil then return nil, 'nothing to change' end
  return true
end
M.OPS.zone = true

-- Ground: a stamp of height over an area (flat to a level, raise or lower by dz, falloff metres of
-- smooth edge outside it) or a cover (the area drawn as a ground kind: a meadow, a wood, paving).
M.GROUND_MODES = {flat = true, raise = true, lower = true, cover = true}
M.COVER_KINDS = {meadow = true, forest = true, park = true, paved = true, residential = true, water = true,
  farmland = true, orchard = true, vineyard = true, scrub = true, heath = true, wetland = true, beach = true,
  bare_ground = true, bare_rock = true, scree = true, playground = true, parking = true, grass = true}
M.check.ground = function(e)
  if not keys(e, {id = true, op = true, area = true, mode = true, level = true, dz = true, falloff = true,
      kind = true, tags = true, name = true, note = true, roads = true}) then
    return nil, 'unknown field'
  end
  if not geoRing(e.area) then return nil, 'bad area' end
  if not M.GROUND_MODES[e.mode] then return nil, 'bad mode' end
  if e.falloff ~= nil and not (finite(e.falloff) and e.falloff >= 0 and e.falloff <= 200) then return nil, 'bad falloff' end
  if e.mode == 'flat' and not (finite(e.level) and math.abs(e.level) < 20000) then return nil, 'flat needs a level' end
  if (e.mode == 'raise' or e.mode == 'lower') and not (finite(e.dz) and e.dz > 0 and e.dz <= 100) then
    return nil, 'raise and lower need dz (0-100 m)'
  end
  if e.mode == 'cover' and not M.COVER_KINDS[e.kind] then return nil, 'cover needs a ground kind' end
  if e.tags ~= nil and not tagTable(e.tags) then return nil, 'bad tags' end
  if e.roads ~= nil and type(e.roads) ~= 'boolean' then return nil, 'bad roads' end
  return true
end
M.OPS.ground = true

local function uuid(s)
  return type(s) == 'string' and #s == 36 and s:match('^[0-9a-f]+%-[0-9a-f]+%-[0-9a-f]+%-[0-9a-f]+%-[0-9a-f]+$') ~= nil
end
M.uuid = uuid

-- All or nothing: a malformed layer changes nothing in the world. Returns the edits in order, or
-- nil and the reason (with the index of the first bad edit).
function M.validate(doc)
  if type(doc) ~= 'table' or doc.schema ~= M.SCHEMA then return nil, 'not an ' .. M.SCHEMA .. ' document' end
  if not keys(doc, {schema = true, layer = true, title = true, author = true, license = true, note = true,
      edits = true, assets = true, styles = true}) then
    return nil, 'unknown field in the document'
  end
  if doc.title ~= nil and not short(doc.title, 200) then return nil, 'bad title' end
  local edits = doc.edits or {}
  local n = type(edits) == 'table' and count(edits)
  if not n then return nil, 'edits must be a list' end
  if n > M.MAX then return nil, 'too many edits' end
  local seen = {}
  for i = 1, n do
    local e = edits[i]
    if type(e) ~= 'table' or not uuid(e.id) or seen[e.id] then return nil, 'bad or repeated id at edit ' .. i end
    local check = M.OPS[e.op] and M.check[e.op]
    if not check then return nil, 'unknown op at edit ' .. i end
    local ok, why = check(e)
    if not ok then return nil, (why or 'invalid') .. ' at edit ' .. i end
    seen[e.id] = true
  end
  return edits, nil
end

local function copyTags(t)
  local out = {}
  for k, v in pairs(t or {}) do out[k] = v end
  return out
end
M.copyTags = copyTags

-- The prepare step of each op: function(edit, out, project) fills out (plain data in the frame).
M.prep = {}
local function prepTarget(t, out, project)
  out.kind, out.tid = t.kind, t.id
  if t.nodes then out.nodes = {t.nodes[1], t.nodes[2]} end
  local x, y = project(t.at[1], t.at[2])
  out.at = {x, y}
  if t.ends then
    local ax, ay = project(t.ends[1][1], t.ends[1][2])
    local bx, by = project(t.ends[2][1], t.ends[2][2])
    out.ends = {{ax, ay}, {bx, by}}
  end
  local x0, y0 = project(t.box[1], t.box[2])
  local x1, y1 = project(t.box[3], t.box[4])
  out.box = {math.min(x0, x1), math.min(y0, y1), math.max(x0, x1), math.max(y0, y1)}
end
M.prepTarget = prepTarget
M.prep.tag = function(e, out, project)
  prepTarget(e.target, out, project)
  out.set, out.fkind = e.set and copyTags(e.set) or nil, e.kind
  if e.unset then
    out.unset = {}
    for i, k in ipairs(e.unset) do out.unset[i] = k end
  end
end
M.prep.hide = function(e, out, project) prepTarget(e.target, out, project) end
-- a lat/lon ring in the frame, and its box
local function prepRing(r, project)
  local out, x0, y0, x1, y1 = {}, math.huge, math.huge, -math.huge, -math.huge
  for i, p in ipairs(r) do
    local x, y = project(p[1], p[2])
    out[i] = {x, y}
    x0, y0, x1, y1 = math.min(x0, x), math.min(y0, y), math.max(x1, x), math.max(y1, y)
  end
  return out, {x0, y0, x1, y1}
end
M.prepRing = prepRing
M.prep.ground = function(e, out, project)
  out.ring, out.box = prepRing(e.area, project)
  if e.mode == 'cover' then
    local tags = e.tags and copyTags(e.tags) or {}
    tags['e2r:edit'] = e.id
    out.add = {kind = 'areas', feature = {id = 'e:' .. e.id, kind = e.kind, tags = tags, rings = {out.ring}}}
  else
    local f = e.falloff or 10
    out.stamp = {mode = e.mode, level = e.level, dz = e.dz, falloff = f, roads = e.roads ~= false}
    out.box = {out.box[1] - f, out.box[2] - f, out.box[3] + f, out.box[4] + f}
  end
end
M.prep.zone = function(e, out, project)
  out.ring, out.box = prepRing(e.area, project)
  out.zone = true
  out.force = e.force or nil
  if e.tags then
    out.tags = {}
    for kind, t in pairs(e.tags) do out.tags[kind] = copyTags(t) end
  end
  out.options = e.options and copyTags(e.options) or nil
end

-- A string that changes with any field of the edit (keys sorted): a changed edit rebuilds its tiles.
local function dump(v)
  local t = type(v)
  if t == 'number' then return string.format('%.7g', v) end
  if t ~= 'table' then return tostring(v) end
  local ks = {}
  for k in pairs(v) do ks[#ks + 1] = k end
  table.sort(ks, function(a, b) return tostring(a) < tostring(b) end)
  local parts = {}
  for n, k in ipairs(ks) do parts[n] = tostring(k) .. '=' .. dump(v[k]) end
  return '{' .. table.concat(parts, ',') .. '}'
end
function M.sig(v)
  local s = dump(v)
  local h = 5381
  for k = 1, #s do h = (h * 33 + s:byte(k)) % 4294967296 end
  return string.format('%08x%x', h, #s)
end

-- layers: {{name, edits}, ...} in the order they apply (a later layer's edit of the same feature
-- wins: its op runs after). project(lat, lon) -> x, y of the landing's frame, nil outside it.
-- Returns {list = {...}, index = grid}: each prepared edit a plain table with its frame box.
function M.prepare(layers, project)
  local list, order = {}, 0
  for _, layer in ipairs(layers or {}) do
    for _, e in ipairs(layer.edits or {}) do
      order = order + 1
      local out = {id = e.id, op = e.op, layer = layer.name, order = order, sig = M.sig(e)}
      local ok = pcall(M.prep[e.op], e, out, function(a, b)
        local x, y = project(a, b)
        if not finite(x) or not finite(y) then error('outside the frame') end
        return x, y
      end)
      if ok and out.box and math.abs(out.box[1]) < 2e6 and math.abs(out.box[2]) < 2e6 then
        list[#list + 1] = out
      end
    end
  end
  -- a grid of 500 m squares over the boxes: a tile asks only its own squares
  local grid, G = {}, 500
  for n, e in ipairs(list) do
    local b = e.box
    for gi = math.floor((b[1] - M.PAD) / G), math.floor((b[3] + M.PAD) / G) do
      for gj = math.floor((b[2] - M.PAD) / G), math.floor((b[4] + M.PAD) / G) do
        local k = gi .. '_' .. gj
        local cell = grid[k]
        if not cell then cell = {}; grid[k] = cell end
        cell[#cell + 1] = n
      end
    end
  end
  return {list = list, grid = grid, size = G}
end

-- The edits whose box (and M.PAD) meets rect {x0, y0, x1, y1}, in their order: plain data for the
-- tile's options (a worker's job carries them). nil when none.
function M.forRect(prepared, rect)
  if not prepared or not prepared.list or #prepared.list == 0 then return nil end
  local G, picked, out = prepared.size, {}, {}
  for gi = math.floor(rect[1] / G), math.floor((rect[3] - 1e-6) / G) do
    for gj = math.floor(rect[2] / G), math.floor((rect[4] - 1e-6) / G) do
      for _, n in ipairs(prepared.grid[gi .. '_' .. gj] or {}) do
        if not picked[n] then
          local b = prepared.list[n].box
          if b[1] - M.PAD <= rect[3] and b[3] + M.PAD >= rect[1] and b[2] - M.PAD <= rect[4] and b[4] + M.PAD >= rect[2] then
            picked[n] = true
          end
        end
      end
    end
  end
  for n in pairs(picked) do out[#out + 1] = prepared.list[n] end
  if #out == 0 then return nil end
  table.sort(out, function(a, b) return a.order < b.order end)
  return out
end

-- A key that changes when any edit reaching rect changes (a tile built with other edits is stale).
function M.stamp(list)
  if not list then return '' end
  local parts = {}
  for i, e in ipairs(list) do parts[i] = e.id .. '#' .. tostring(e.sig or '') end
  return table.concat(parts, ',')
end

-- ---------------------------------------------------------------------------------------------
-- Applying the edits to a tile's cells

local function centre(feature, kind)
  if kind == 'points' then
    local p = feature.pos
    return p and p[1], p and p[2]
  end
  local pts = feature.points or (feature.rings and feature.rings[1])
  if not pts or #pts == 0 then return nil end
  if kind == 'roads' or kind == 'lines' then
    local p = pts[math.floor((#pts + 1) / 2)]
    return p[1], p[2]
  end
  local sx, sy, n = 0, 0, #pts
  if n > 1 and pts[1][1] == pts[n][1] and pts[1][2] == pts[n][2] then n = n - 1 end
  for k = 1, n do sx, sy = sx + pts[k][1], sy + pts[k][2] end
  return sx / n, sy / n
end
M.centre = centre

local function near2(ax, ay, bx, by) return (ax - bx) ^ 2 + (ay - by) ^ 2 end

-- does feature f (of kind) answer edit e's target
local function byId(e, f, kind)
  if e.kind ~= kind then return false end
  if kind == 'roads' and e.nodes then
    local n = f.nodes
    if n and n[1] then
      local a, b = tostring(n[1]), tostring(n[#n])
      if (a == e.nodes[1] and b == e.nodes[2]) or (a == e.nodes[2] and b == e.nodes[1]) then return true end
    end
    return false
  end
  return e.tid ~= nil and tostring(f.id) == e.tid
end
local function byPlace(e, f, kind)
  if e.kind ~= kind then return false end
  if e.ends and (kind == 'roads' or kind == 'lines') then
    local pts = f.points
    if not pts or #pts < 2 then return false end
    local a, b, r = pts[1], pts[#pts], M.MATCH.ends ^ 2
    local A, B = e.ends[1], e.ends[2]
    return (near2(a[1], a[2], A[1], A[2]) < r and near2(b[1], b[2], B[1], B[2]) < r)
      or (near2(a[1], a[2], B[1], B[2]) < r and near2(b[1], b[2], A[1], A[2]) < r)
  end
  local x, y = centre(f, kind)
  return x ~= nil and near2(x, y, e.at[1], e.at[2]) < M.MATCH.near ^ 2
end

-- What an op does to a feature it found: function(edit, feature, kind) -> the new feature (a
-- copy) and its kind (it may move to another list), or nil to take it away. Never changes the
-- feature it was given: cells are shared with other tiles and the pack's caches.
M.change = {}
M.change.hide = function() return nil end

local HEIGHT = {height = true, ['building:levels'] = true, min_height = true, ['building:min_level'] = true}
local WIDTH = {highway = true, lanes = true, width = true, oneway = true, junction = true, service = true}
local CLASS = {landuse = true, natural = true, leisure = true, amenity = true, waterway = true, place = true,
  highway = true, railway = true, barrier = true, ['crossing:markings'] = true, crossing = true,
  public_transport = true, bus = true, tram = true, trolleybus = true, area = true, footway = true,
  bridge = true, tunnel = true, layer = true, covered = true}

local function retag(e, tags)
  local out, touched = copyTags(tags), {}
  for k, v in pairs(e.set or {}) do out[k] = v; touched[k] = true end
  for _, k in ipairs(e.unset or {}) do out[k] = nil; touched[k] = true end
  return out, touched
end
local function any(touched, set)
  for k in pairs(touched) do if set[k] then return true end end
  return false
end
local function copy(f)
  local out = {}
  for k, v in pairs(f) do out[k] = v end
  return out
end
M.copy = copy

M.change.tag = function(e, f, kind)
  local g = copy(f)
  local tags, touched = retag(e, f.tags)
  g.tags = tags
  if kind == 'buildings' then
    if tags.building == 'no' or (tags.building == nil and tags['building:part'] == nil) then return nil end
    if any(touched, HEIGHT) then
      g.height, g.minHeight = rules.buildingHeight(tags), rules.minHeight(tags)
    end
    if e.fkind then g.kind = e.fkind end
  elseif kind == 'roads' then
    if any(touched, CLASS) and not rules.drivable(tags) then
      -- no longer a road: a path or nothing (the pack keeps paths as lines)
      local lk = rules.lineKind(tags)
      if not lk then return nil end
      return {id = g.id, kind = lk, tags = tags, points = g.points}, 'lines'
    end
    if any(touched, WIDTH) then g.width = rules.roadWidth(tags) end
  elseif kind == 'lines' then
    if any(touched, CLASS) and rules.drivable(tags) then
      return {id = g.id, width = rules.roadWidth(tags), tags = tags, points = g.points,
        nodes = {'e:' .. e.id .. ':a', 'e:' .. e.id .. ':b'}}, 'roads'
    end
    if e.fkind then g.kind = e.fkind
    elseif any(touched, CLASS) then g.kind = rules.lineKind(tags) or g.kind end
  elseif kind == 'areas' then
    if e.fkind then g.kind = e.fkind
    elseif any(touched, CLASS) then g.kind = rules.groundKind(tags) or g.kind end
  elseif kind == 'points' then
    if e.fkind then g.kind = e.fkind
    elseif any(touched, CLASS) then g.kind = rules.pointKind(tags) or g.kind end
  end
  return g, kind
end

local LISTS = {'roads', 'buildings', 'areas', 'lines', 'points'}
M.LISTS = LISTS

-- The tile's cells with the edits applied: a new list, the cells that change copied (their
-- feature lists new), the rest the same tables. extra: cells the ops of later stages add (new
-- features). stats (optional table): found, missed (ids of edits whose target lies in rect and
-- was not found), changed.
function M.apply(cells, list, rect, stats)
  if not list or #list == 0 then return cells end
  stats = stats or {}
  stats.found, stats.missed, stats.changed = stats.found or 0, stats.missed or {}, stats.changed or 0
  -- the edits that look for a feature, by kind; each feature's result is made once per tile, so
  -- every cell that holds it gets the same table (the generator keeps the first copy)
  local targeted, byKind = {}, {}
  for _, e in ipairs(list) do
    if M.change[e.op] and e.kind then
      targeted[#targeted + 1] = e
      local t = byKind[e.kind]
      if not t then t = {}; byKind[e.kind] = t end
      t[#t + 1] = e
    end
  end
  local found = {}
  local results = {}   -- kind -> feature -> {feature, kind} or false (taken away)
  -- found[edit id] = the id of the feature it took: every copy of that feature (a cell holds its
  -- own copy of a feature that crosses it) is changed alike, and no other
  local function resolve(f, kind, edits, match)
    local hit = false
    local g, gk = f, kind
    local fid = tostring(f.id)
    for _, e in ipairs(edits) do
      if (not found[e.id] or found[e.id] == fid) and match(e, f, kind) then
        found[e.id] = fid
        hit = true
        if g then g, gk = M.change[e.op](e, g, gk) end
      end
    end
    return hit, g, gk
  end
  local function walk(match)
    for _, cell in ipairs(cells) do
      for _, kind in ipairs(LISTS) do
        local edits = byKind[kind]
        if edits and cell[kind] then
          local res = results[kind]
          if not res then res = {}; results[kind] = res end
          for _, f in ipairs(cell[kind]) do
            if res[f] == nil then
              local hit, g, gk = resolve(f, kind, edits, match)
              if hit then res[f] = g and {g, gk} or false end
            end
          end
        end
      end
    end
  end
  walk(byId)
  -- the edits not found by id (the pack was built again): by place, among features no edit took
  local lost = {}
  for _, e in ipairs(targeted) do if not found[e.id] then lost[#lost + 1] = e end end
  if #lost > 0 then
    local saved = byKind
    byKind = {}
    for _, e in ipairs(lost) do
      local t = byKind[e.kind]
      if not t then t = {}; byKind[e.kind] = t end
      t[#t + 1] = e
    end
    walk(byPlace)
    byKind = saved
  end
  for _, e in ipairs(targeted) do
    if found[e.id] then
      stats.found = stats.found + 1
    elseif rect and e.at[1] >= rect[1] and e.at[1] < rect[3] and e.at[2] >= rect[2] and e.at[2] < rect[4] then
      stats.missed[#stats.missed + 1] = e.id
    end
  end
  -- the cells again, each changed list new
  local out = {}
  for n, cell in ipairs(cells) do
    local copyCell
    for _, kind in ipairs(LISTS) do
      local res = results[kind]
      local src = cell[kind]
      if res and src then
        local changed = false
        for _, f in ipairs(src) do if res[f] ~= nil then changed = true; break end end
        if changed then
          copyCell = copyCell or copy(cell)
          local kept = copyCell[kind] == src and {} or copyCell[kind]
          copyCell[kind] = kept
          for _, f in ipairs(src) do
            local r = res[f]
            if r == nil then
              kept[#kept + 1] = f
            elseif r then
              if r[2] == kind then
                kept[#kept + 1] = r[1]
              else
                -- moved to another list: the copy's list of that kind gets it
                local other = copyCell[r[2]]
                if other == cell[r[2]] then
                  local fresh = {}
                  for k, v in ipairs(other or {}) do fresh[k] = v end
                  copyCell[r[2]] = fresh
                  other = fresh
                end
                other[#other + 1] = r[1]
              end
            end
          end
          stats.changed = stats.changed + 1
        end
      end
    end
    out[n] = copyCell or cell
  end
  -- ops of later stages that add cells (new features) or carry tile-wide data
  for _, add in ipairs(M.adders or {}) do add(out, list, rect, stats) end
  return out
end
M.adders = {}

-- ---------------------------------------------------------------------------------------------
-- Ground stamps and new features

local function insideXY(x, y, ring)
  local hit = false
  local n = #ring
  for k = 1, n do
    local a, b = ring[k], ring[k % n + 1]
    if (a[2] > y) ~= (b[2] > y) and x < (b[1] - a[1]) * (y - a[2]) / (b[2] - a[2]) + a[1] then hit = not hit end
  end
  return hit
end
M.insideXY = insideXY

-- The height of a list of terrain grids at (x, y) (bilinear, the generator's demAt), nil outside
local function sampleGrids(grids, x, y)
  for _, g in ipairs(grids) do
    local r = g.rect
    if x >= r[1] and x <= r[3] and y >= r[2] and y <= r[4] and g.nx > 1 and g.ny > 1 then
      local fx = (x - r[1]) / (r[3] - r[1]) * (g.nx - 1)
      local fy = (y - r[2]) / (r[4] - r[2]) * (g.ny - 1)
      local i, j = math.min(math.floor(fx), g.nx - 2), math.min(math.floor(fy), g.ny - 2)
      local tx, ty = fx - i, fy - j
      local h = g.heights
      local a, b = h[j * g.nx + i + 1], h[j * g.nx + i + 2]
      local c, d = h[(j + 1) * g.nx + i + 1], h[(j + 1) * g.nx + i + 2]
      return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty
    end
  end
end
M.sampleGrids = sampleGrids

-- the distance from (x, y) to a ring's edge, negative inside it
local function signedDistance(x, y, ring)
  local best = math.huge
  local n = #ring
  for k = 1, n do
    local a, b = ring[k], ring[k % n + 1]
    local dx, dy = b[1] - a[1], b[2] - a[2]
    local d = dx * dx + dy * dy
    local t = d > 0 and math.max(0, math.min(1, ((x - a[1]) * dx + (y - a[2]) * dy) / d)) or 0
    best = math.min(best, (x - a[1] - t * dx) ^ 2 + (y - a[2] - t * dy) ^ 2)
  end
  best = math.sqrt(best)
  return insideXY(x, y, ring) and -best or best
end

-- the stamp's weight at signed distance d: 1 inside, a smooth step to 0 over the falloff
local function weight(d, falloff)
  if d <= 0 then return 1 end
  if falloff <= 0 or d >= falloff then return 0 end
  local t = 1 - d / falloff
  return t * t * (3 - 2 * t)
end

-- A stamp on a height h at (x, y)
local function stamped(st, ring, x, y, h)
  local w = weight(signedDistance(x, y, ring), st.falloff)
  if w <= 0 then return h end
  if st.mode == 'flat' then return h + (st.level - h) * w end
  if st.mode == 'raise' then return h + st.dz * w end
  return h - st.dz * w
end
M.stamped = stamped

M.STAMP_STEP = 12.5   -- a cell under a stamp is sampled again at this step (the seated lattice's)

-- the grid resampled at step (the same surface: bilinear at the new nodes)
local function finer(g, step)
  local r = g.rect
  local cur = (r[3] - r[1]) / (g.nx - 1)
  if cur <= step + 1e-6 then
    local h = {}
    for k = 1, #g.heights do h[k] = g.heights[k] end
    return {rect = r, nx = g.nx, ny = g.ny, heights = h, low = g.low, step = g.step}
  end
  local nx = math.floor((r[3] - r[1]) / step + .5) + 1
  local ny = math.floor((r[4] - r[2]) / step + .5) + 1
  local out, one = {}, {g}
  for j = 0, ny - 1 do
    local y = r[2] + (r[4] - r[2]) * j / (ny - 1)
    for i = 0, nx - 1 do
      local x = r[1] + (r[3] - r[1]) * i / (nx - 1)
      out[j * nx + i + 1] = sampleGrids(one, x, y)
    end
  end
  return {rect = r, nx = nx, ny = ny, heights = out, low = g.low, step = g.step or cur}
end
M.finer = finer

local function bridged(tags)
  local b, t = tags and tags.bridge, tags and tags.tunnel
  return (b ~= nil and b ~= 'no') or (t ~= nil and t ~= 'no')
end

-- The stamps: the grids under them are copied (finer where they are coarse) and stamped, and the
-- features over the changed ground move with it (a building whole, by its middle; a road point by
-- point, but not a bridge or a tunnel unless the stamp says roads = false... which keeps all roads).
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local stamps = {}
  for _, e in ipairs(list) do if e.stamp then stamps[#stamps + 1] = e end end
  if #stamps == 0 then return end
  local before, after = {}, {}
  local roadsToo = false
  for _, e in ipairs(stamps) do if e.stamp.roads then roadsToo = true end end
  for n, cell in ipairs(out) do
    local g = cell.terrain
    if g and g.rect and g.nx and g.nx > 1 then
      local r = g.rect
      local touched = {}
      for _, e in ipairs(stamps) do
        local b = e.box
        if b[1] <= r[3] and b[3] >= r[1] and b[2] <= r[4] and b[4] >= r[2] then touched[#touched + 1] = e end
      end
      before[#before + 1] = g
      if #touched > 0 then
        local f = finer(g, M.STAMP_STEP)
        local h = f.heights
        for _, e in ipairs(touched) do
          local b = e.box
          local sx = (r[3] - r[1]) / (f.nx - 1)
          local sy = (r[4] - r[2]) / (f.ny - 1)
          local i0, i1 = math.max(0, math.floor((b[1] - r[1]) / sx)), math.min(f.nx - 1, math.ceil((b[3] - r[1]) / sx))
          local j0, j1 = math.max(0, math.floor((b[2] - r[2]) / sy)), math.min(f.ny - 1, math.ceil((b[4] - r[2]) / sy))
          for j = j0, j1 do
            local y = r[2] + j * sy
            for i = i0, i1 do
              local k = j * f.nx + i + 1
              h[k] = stamped(e.stamp, e.ring, r[1] + i * sx, y, h[k])
            end
          end
        end
        local c = copy(cell)
        c.terrain = f
        out[n] = c
        after[#after + 1] = f
        stats.stamped = (stats.stamped or 0) + 1
      else
        after[#after + 1] = g
      end
    end
  end
  -- the features over the changed ground
  local function delta(x, y)
    for _, e in ipairs(stamps) do
      local b = e.box
      if x >= b[1] and x <= b[3] and y >= b[2] and y <= b[4] then
        local h0, h1 = sampleGrids(before, x, y), sampleGrids(after, x, y)
        if h0 and h1 then return h1 - h0 end
        return 0
      end
    end
    return 0
  end
  local moved = {}
  local function movePts(pts, dz)
    local o = {}
    for k, p in ipairs(pts) do
      local d = dz or delta(p[1], p[2])
      o[k] = {p[1], p[2], (p[3] or 0) + d}
    end
    return o
  end
  local function moveFeature(f, kind)
    local m = moved[f]
    if m ~= nil then return m end
    m = f
    if kind == 'buildings' or kind == 'junctions' then
      local x, y = centre(f, 'areas')
      local d = x and delta(x, y) or 0
      if math.abs(d) > 1e-4 then
        m = copy(f)
        local rings = {}
        for k, ring in ipairs(f.rings) do rings[k] = movePts(ring, d) end
        m.rings = rings
        if kind == 'junctions' and f.height then m.height = f.height + d end
      end
    elseif kind == 'roads' or kind == 'lines' then
      if (kind == 'lines' or roadsToo) and not bridged(f.tags) and f.points then
        local pts = movePts(f.points)
        local any = false
        for k, q in ipairs(pts) do if math.abs(q[3] - (f.points[k][3] or 0)) > 1e-4 then any = true; break end end
        if any then m = copy(f); m.points = pts end
      end
    elseif kind == 'areas' and f.rings then
      local any, rings = false, {}
      for k, ring in ipairs(f.rings) do
        rings[k] = movePts(ring)
        for q = 1, #ring do if math.abs(rings[k][q][3] - (ring[q][3] or 0)) > 1e-4 then any = true end end
      end
      if any then m = copy(f); m.rings = rings end
    elseif kind == 'points' and f.pos then
      local d = delta(f.pos[1], f.pos[2])
      if math.abs(d) > 1e-4 then m = copy(f); m.pos = {f.pos[1], f.pos[2], (f.pos[3] or 0) + d} end
    end
    moved[f] = m
    return m
  end
  local ALL = {'roads', 'junctions', 'buildings', 'areas', 'lines', 'points'}
  for n, cell in ipairs(out) do
    local c
    for _, kind in ipairs(ALL) do
      local src = cell[kind]
      if src then
        local list2
        for idx, f in ipairs(src) do
          local m = moveFeature(f, kind)
          if m ~= f and not list2 then
            list2 = {}
            for k = 1, idx - 1 do list2[k] = src[k] end
          end
          if list2 then list2[#list2 + 1] = m end
        end
        if list2 then
          c = c or (out[n] ~= cell and out[n]) or copy(cell)
          c[kind] = list2
        end
      end
    end
    if c then out[n] = c end
  end
  -- (new features after this sample the stamped ground)
  stats.grids = after
end

-- New features (a ground cover; the add op of stage 5): one cell of their own, appended, their
-- heights from the tile's ground (stamped). Every tile that reaches them builds the same features.
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local adds = {}
  for _, e in ipairs(list) do if e.add then adds[#adds + 1] = e end end
  if #adds == 0 then return end
  local grids = stats.grids
  if not grids then
    grids = {}
    for _, cell in ipairs(out) do if cell.terrain and cell.terrain.nx then grids[#grids + 1] = cell.terrain end end
  end
  local fallback
  local function z(x, y)
    local h = sampleGrids(grids, x, y)
    if h then return h end
    if not fallback then
      local s, n = 0, 0
      for _, g in ipairs(grids) do for k = 1, #g.heights, 97 do s, n = s + g.heights[k], n + 1 end end
      fallback = n > 0 and s / n or 0
    end
    return fallback
  end
  local extra = {roads = {}, junctions = {}, buildings = {}, areas = {}, lines = {}, points = {}, edits = true}
  for _, e in ipairs(adds) do
    local f = M.made and M.made(e.add, z) or nil
    if f then
      local l = extra[e.add.kind]
      l[#l + 1] = f
    end
  end
  out[#out + 1] = extra
  stats.added = (stats.added or 0) + #adds
end

-- The feature an add brings, with its heights: add = {kind, feature (x, y only)}; z(x, y) -> ground.
function M.made(add, z)
  local f = copy(add.feature)
  f.tags = copyTags(add.feature.tags)
  local function lift(pts, dz)
    local o = {}
    for k, p in ipairs(pts) do o[k] = {p[1], p[2], z(p[1], p[2]) + (dz or 0)} end
    return o
  end
  if f.rings then
    local rings = {}
    for k, ring in ipairs(f.rings) do
      local closed = lift(ring)
      local a, b = closed[1], closed[#closed]
      if a[1] ~= b[1] or a[2] ~= b[2] then closed[#closed + 1] = {a[1], a[2], a[3]} end
      rings[k] = closed
    end
    f.rings = rings
    if add.kind == 'buildings' then
      -- a building stands level on the lowest corner of its outline
      local low = math.huge
      for _, p in ipairs(rings[1]) do low = math.min(low, p[3]) end
      for _, ring in ipairs(rings) do for _, p in ipairs(ring) do p[3] = low end end
    end
  elseif f.points then
    f.points = lift(f.points, add.kind == 'roads' and .05 or 0)
  elseif f.pos then
    f.pos = {f.pos[1], f.pos[2], z(f.pos[1], f.pos[2])}
  end
  return f
end

-- Zones: each feature whose middle lies in a zone's ring takes the zone's tags for its kind -- only
-- the keys it has none of, unless the zone forces them -- and its width, height and kind follow
-- (M.change.tag). Zones go after the edits of single features and in the layers' order, so a
-- feature the player tagged by hand keeps those tags.
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local zones = {}
  for _, e in ipairs(list) do if e.zone and e.tags then zones[#zones + 1] = e end end
  if #zones == 0 then return end
  local made = {}   -- feature table -> its zoned copy (or itself)
  for n, cell in ipairs(out) do
    local copyCell
    for _, kind in ipairs(LISTS) do
      local src = cell[kind]
      if src and #src > 0 then
        local wanted = false
        for _, z in ipairs(zones) do if z.tags[kind] then wanted = true end end
        if wanted then
          local list2
          for idx, f in ipairs(src) do
            local g = made[f]
            if g == nil then
              g = f
              local x, y = centre(f, kind)
              if x then
                for _, z in ipairs(zones) do
                  local t = z.tags[kind]
                  local b = z.box
                  if t and x >= b[1] and x <= b[3] and y >= b[2] and y <= b[4] and insideXY(x, y, z.ring) then
                    local set = {}
                    local have = g.tags or {}
                    for k, v in pairs(t) do if z.force or have[k] == nil then set[k] = v end end
                    if next(set) then
                      local h, hk = M.change.tag({id = z.id, set = set}, g, kind)
                      if h and hk == kind then g = h end
                    end
                  end
                end
              end
              made[f] = g
            end
            if g ~= f then
              if not list2 then
                list2 = {}
                for k = 1, idx - 1 do list2[k] = src[k] end
              end
            end
            if list2 then list2[#list2 + 1] = g end
          end
          if list2 then
            copyCell = copyCell or copy(cell)
            copyCell[kind] = list2
            stats.changed = (stats.changed or 0) + 1
          end
        end
      end
    end
    out[n] = copyCell or cell
  end
end

-- The options of the zones whose ring holds (x, y) (a tile's middle), later zones over earlier.
function M.zoneOptions(list, x, y)
  local out
  for _, e in ipairs(list or {}) do
    if e.zone and e.options then
      local b = e.box
      if x >= b[1] and x <= b[3] and y >= b[2] and y <= b[4] and insideXY(x, y, e.ring) then
        out = out or {}
        for k, v in pairs(e.options) do out[k] = v end
      end
    end
  end
  return out
end

-- ---------------------------------------------------------------------------------------------
-- What the editor picks

local function segDist2(x, y, a, b)
  local dx, dy = b[1] - a[1], b[2] - a[2]
  local d = dx * dx + dy * dy
  local t = d > 0 and math.max(0, math.min(1, ((x - a[1]) * dx + (y - a[2]) * dy) / d)) or 0
  return (x - a[1] - t * dx) ^ 2 + (y - a[2] - t * dy) ^ 2
end
local function lineDist(x, y, pts)
  local best = math.huge
  for k = 1, #pts - 1 do best = math.min(best, segDist2(x, y, pts[k], pts[k + 1])) end
  if #pts == 1 then best = (x - pts[1][1]) ^ 2 + (y - pts[1][2]) ^ 2 end
  return math.sqrt(best)
end
local function insideRing(x, y, ring)
  local hit = false
  local n = #ring
  for k = 1, n do
    local a, b = ring[k], ring[k % n + 1]
    if (a[2] > y) ~= (b[2] > y) and x < (b[1] - a[1]) * (y - a[2]) / (b[2] - a[2]) + a[1] then hit = not hit end
  end
  return hit
end
local function inside(x, y, rings)
  if not rings or not rings[1] or not insideRing(x, y, rings[1]) then return false end
  for k = 2, #rings do if insideRing(x, y, rings[k]) then return false end end
  return true
end
M.inside, M.lineDist = inside, lineDist

local ORDER = {points = 0, buildings = 1, roads = 2, lines = 3, areas = 4}
-- The features of cells at (x, y) within radius m (a building or an area only when the point lies
-- in it), each once: {{kind, feature, distance}, ...}, nearest first (points before buildings
-- before roads before lines before areas at the same distance).
function M.pick(cells, x, y, radius)
  local seen, out = {}, {}
  for _, cell in ipairs(cells or {}) do
    for _, kind in ipairs(LISTS) do
      seen[kind] = seen[kind] or {}
      for _, f in ipairs(cell[kind] or {}) do
        local id = tostring(f.id)
        if not seen[kind][id] then
          seen[kind][id] = true
          local d
          if kind == 'buildings' or kind == 'areas' then
            d = inside(x, y, f.rings) and 0 or nil
            if not d and kind == 'buildings' and f.rings and f.rings[1] then
              local e = lineDist(x, y, f.rings[1])
              if e <= math.min(radius, 1.5) then d = e end
            end
          elseif kind == 'roads' then
            d = math.max(0, lineDist(x, y, f.points or {}) - (f.width or 4) / 2)
          elseif kind == 'lines' then
            d = lineDist(x, y, f.points or {})
          elseif f.pos then
            d = math.sqrt((x - f.pos[1]) ^ 2 + (y - f.pos[2]) ^ 2)
          end
          if d and d <= radius then out[#out + 1] = {kind = kind, feature = f, distance = d} end
        end
      end
    end
  end
  table.sort(out, function(a, b)
    if math.abs(a.distance - b.distance) > .25 then return a.distance < b.distance end
    if ORDER[a.kind] ~= ORDER[b.kind] then return ORDER[a.kind] < ORDER[b.kind] end
    return tostring(a.feature.id) < tostring(b.feature.id)
  end)
  return out
end

-- The target (schema form, lat/lon) of a feature of the pack, for an edit of it. toGeo(x, y) ->
-- lat, lon of a frame point.
function M.targetOf(kind, f, toGeo)
  local pts = f.points or (f.rings and f.rings[1]) or (f.pos and {f.pos}) or {}
  if #pts == 0 then return nil end
  local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
  for _, p in ipairs(pts) do
    x0, y0 = math.min(x0, p[1]), math.min(y0, p[2])
    x1, y1 = math.max(x1, p[1]), math.max(y1, p[2])
  end
  local cx, cy = centre(f, kind)
  local alat, alon = toGeo(cx, cy)
  local la0, lo0 = toGeo(x0, y0)
  local la1, lo1 = toGeo(x1, y1)
  if not (finite(alat) and finite(la0) and finite(la1)) then return nil end
  local t = {kind = kind, at = {alat, alon},
    box = {math.min(la0, la1), math.min(lo0, lo1), math.max(la0, la1), math.max(lo0, lo1)}}
  if kind == 'roads' and f.nodes and f.nodes[1] then
    t.nodes = {tostring(f.nodes[1]), tostring(f.nodes[#f.nodes])}
  end
  local id = tostring(f.id)
  -- a road's number is the pack build's own: its nodes find it, and its ends when they are new
  if kind ~= 'roads' or not t.nodes then t.id = #id <= 64 and id or nil end
  if (kind == 'roads' or kind == 'lines') and #pts >= 2 then
    local a1, b1 = toGeo(pts[1][1], pts[1][2])
    local a2, b2 = toGeo(pts[#pts][1], pts[#pts][2])
    t.ends = {{a1, b1}, {a2, b2}}
  end
  if not t.id and not t.nodes then return nil end
  return t
end

return M
