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
M.MATCH = {near = 2.5, ends = 4, way = 60} -- metres: the fallback match by place (centre; a road's ends;
-- a segment of the target's OSM way whose middle is this near, when its end nodes changed)

local function finite(v) return type(v) == 'number' and v == v and v ~= math.huge and v ~= -math.huge end
local NONE = {}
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
  if not keys(t, {kind = true, id = true, nodes = true, at = true, ends = true, box = true, way = true}) then return false end
  if t.way ~= nil and not (type(t.way) == 'string' and t.way:match('^%d+$') and #t.way <= 20) then return false end
  if not M.KINDS[t.kind] or not point(t.at) or not box(t.box) then return false end
  if t.id ~= nil and not short(t.id, 64) then return false end
  if t.nodes ~= nil and not (type(t.nodes) == 'table' and count(t.nodes) == 2 and short(t.nodes[1], 64) and short(t.nodes[2], 64)) then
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
-- Own models (stage 7): a tag e2r:shape names a shape file of a mounted mod (/art/..., /vehicles/...
-- .dae, .cdae or .dts). A point that has one is drawn as that model; a building that has one is
-- drawn as the model in its place (e2r:yaw degrees, e2r:scale, e2r:height metres over the ground).
local function shapePath(s)
  return type(s) == 'string' and #s <= 255 and s:sub(1, 1) == '/' and not s:find('%.%.', 1)
    and not s:find('[%c\\:]') and (s:match('%.dae$') or s:match('%.cdae$') or s:match('%.dts$')) ~= nil
end
M.shapePath = shapePath
-- (e2r:z: a bridge's deck, metres over the ground the pack has under it: ROADS.liftDecks)
local SHAPE_NUMBERS = {['e2r:yaw'] = {-360, 360}, ['e2r:scale'] = {.05, 50}, ['e2r:height'] = {-50, 500},
  ['e2r:z'] = {-30, 80}, ['e2r:level'] = {-500, 9000}, ['e2r:depth'] = {.1, 30}}
-- Every place tags come from goes through this (a tag edit's set, a new feature's tags, a rule's
-- and a zone's tags, a style pack's presets): the generator reads these numbers as they are, and
-- 'nan' is a number to tonumber (a rule's e2r:z = 'nan' on a bridge threw 'table index is NaN'
-- out of the build of every tile, 13.12).
local function shapeTags(t)
  if not t then return true end
  if t['e2r:shape'] ~= nil and not shapePath(t['e2r:shape']) then return false end
  for k, r in pairs(SHAPE_NUMBERS) do
    local v = t[k]
    if v ~= nil then
      local n = tonumber(v)
      if not (finite(n) and n >= r[1] and n <= r[2]) then return false end
    end
  end
  return true
end
M.shapeTags = shapeTags
M.BAD_MODEL = 'bad model or number (e2r:shape, e2r:yaw, e2r:scale, e2r:height, e2r:z, e2r:level, e2r:depth)'
-- one of those numbers as the generator may take it: default when it is no finite number, held to its range
function M.shapeNumber(t, key, default)
  local n, r = tonumber(t and t[key]), SHAPE_NUMBERS[key]
  if not finite(n) then return default end
  return math.max(r[1], math.min(r[2], n))
end
M.check.tag = function(e)
  if not keys(e, {id = true, op = true, target = true, set = true, unset = true, kind = true, note = true}) then
    return nil, 'unknown field'
  end
  if not target(e.target) then return nil, 'bad target' end
  if e.set ~= nil and not tagTable(e.set) then return nil, 'bad set' end
  if e.unset ~= nil and not keyList(e.unset) then return nil, 'bad unset' end
  if e.set == nil and e.unset == nil and e.kind == nil then return nil, 'nothing to change' end
  if not shapeTags(e.set) then return nil, M.BAD_MODEL end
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
-- What a zone may clear ('Clear here'): trees (the trees, bushes, grass and stones the generator
-- scatters, and the mapped trees and tree rows), props (the points of the map and the things laid on
-- a lattice), fences (barriers), buildings.
M.CLEAR = {trees = true, props = true, fences = true, buildings = true}
-- where: the features a zone's or a rule's tags go to, by their tags ({key = value}; '*' any value,
-- '!' none): {"building": "*", "roof:shape": "!"} the buildings without a roof shape.
local function whereOk(w)
  if w == nil then return true end
  if not tagTable(w) or next(w) == nil then return false end
  local n = 0
  for _ in pairs(w) do n = n + 1 end
  return n <= 20
end
local function matches(where, tags)
  if not where then return true end
  tags = tags or NONE
  for k, v in pairs(where) do
    local have = tags[k]
    if v == '*' then if have == nil then return false end
    elseif v == '!' then if have ~= nil then return false end
    elseif have ~= v then return false end
  end
  return true
end
M.matches = matches
M.check.zone = function(e)
  if not keys(e, {id = true, op = true, area = true, name = true, tags = true, force = true, options = true,
      preset = true, note = true, clear = true, where = true}) then
    return nil, 'unknown field'
  end
  if not whereOk(e.where) then return nil, 'bad where' end
  if not geoRing(e.area) then return nil, 'bad area' end
  if e.name ~= nil and not short(e.name, 120) then return nil, 'bad name' end
  if e.preset ~= nil and not short(e.preset, 40) then return nil, 'bad preset' end
  if e.force ~= nil and type(e.force) ~= 'boolean' then return nil, 'bad force' end
  if e.tags ~= nil then
    if not keys(e.tags, M.KINDS) then return nil, 'bad tags' end
    for _, t in pairs(e.tags) do
      if not tagTable(t) then return nil, 'bad tags' end
      if not shapeTags(t) then return nil, M.BAD_MODEL end
    end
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
  if e.clear ~= nil then
    if not keyList(e.clear) or #e.clear == 0 then return nil, 'bad clear' end
    for _, k in ipairs(e.clear) do if not M.CLEAR[k] then return nil, 'bad clear ' .. tostring(k) end end
  end
  if e.tags == nil and e.options == nil and e.clear == nil then return nil, 'nothing to change' end
  return true
end
M.OPS.zone = true

-- rule: a zone without a polygon -- tags for every feature of a kind whose tags match where, over
-- the whole map ("every house without a roof shape: gabled"). {id, op, kind, where, tags, force}
M.check.rule = function(e)
  if not keys(e, {id = true, op = true, kind = true, where = true, tags = true, force = true, name = true, note = true}) then
    return nil, 'unknown field'
  end
  if not M.KINDS[e.kind] then return nil, 'bad kind' end
  if e.where == nil or not whereOk(e.where) then return nil, 'a rule needs where' end
  if not tagTable(e.tags) or next(e.tags) == nil then return nil, 'a rule needs tags' end
  if not shapeTags(e.tags) then return nil, M.BAD_MODEL end
  if e.force ~= nil and type(e.force) ~= 'boolean' then return nil, 'bad force' end
  if e.name ~= nil and not short(e.name, 120) then return nil, 'bad name' end
  return true
end
M.OPS.rule = true
M.RULE_BOX = {-1.9e6, -1.9e6, 1.9e6, 1.9e6}

-- Ground: a stamp of height over an area (flat to a level, raise or lower by dz, falloff metres of
-- smooth edge outside it) or a cover (the area drawn as a ground kind: a meadow, a wood, paving).
-- raster: a brush's strokes, a grid of height changes over the ground (origin = its south-west
-- corner, step metres between nodes along the frame's x and y, dz in centimetres row by row from
-- the south); no area. grade: the ground along a line from one height to another (a road's bump
-- or dip levelled): line = two points, levels = {za, zb}, width metres, falloff past it; no area.
M.GROUND_MODES = {flat = true, raise = true, lower = true, cover = true, raster = true, grade = true}
M.RASTER = {most = 40000, side = 400, stepLo = 1, stepHi = 25, cm = 20000}
M.COVER_KINDS = {meadow = true, forest = true, park = true, paved = true, residential = true, water = true,
  farmland = true, orchard = true, vineyard = true, scrub = true, heath = true, wetland = true, beach = true,
  bare_ground = true, bare_rock = true, scree = true, playground = true, parking = true, grass = true}
local function checkRaster(e)
  local R = M.RASTER
  if not point(e.origin) then return nil, 'raster needs an origin' end
  if not (finite(e.step) and e.step >= R.stepLo and e.step <= R.stepHi) then return nil, 'bad raster step' end
  local nx, ny = e.nx, e.ny
  if not (finite(nx) and finite(ny) and nx % 1 == 0 and ny % 1 == 0 and nx >= 2 and ny >= 2
      and nx <= R.side and ny <= R.side and nx * ny <= R.most) then
    return nil, 'bad raster size'
  end
  if type(e.dz) ~= 'table' or count(e.dz) ~= nx * ny then return nil, 'raster needs nx * ny heights' end
  for k = 1, nx * ny do
    local v = e.dz[k]
    if not (finite(v) and v % 1 == 0 and math.abs(v) <= R.cm) then return nil, 'bad raster height' end
  end
  return true
end
local function checkGrade(e)
  if not geoRing(e.line, 2) or count(e.line) ~= 2 then return nil, 'grade needs a line of two points' end
  if type(e.levels) ~= 'table' or count(e.levels) ~= 2 or not finite(e.levels[1]) or not finite(e.levels[2])
      or math.abs(e.levels[1]) > 20000 or math.abs(e.levels[2]) > 20000 then
    return nil, 'grade needs two levels'
  end
  if not (finite(e.width) and e.width > 0 and e.width <= 100) then return nil, 'bad grade width' end
  return true
end
M.check.ground = function(e)
  if not keys(e, {id = true, op = true, area = true, mode = true, level = true, dz = true, falloff = true,
      kind = true, tags = true, name = true, note = true, roads = true, origin = true, step = true, nx = true, fine = true,
      ny = true, line = true, levels = true, width = true}) then
    return nil, 'unknown field'
  end
  if not M.GROUND_MODES[e.mode] then return nil, 'bad mode' end
  if e.mode == 'raster' or e.mode == 'grade' then
    if e.area ~= nil then return nil, e.mode .. ' takes no area' end
    local ok, why = (e.mode == 'raster' and checkRaster or checkGrade)(e)
    if not ok then return nil, why end
  elseif not geoRing(e.area) then
    return nil, 'bad area'
  end
  if e.falloff ~= nil and not (finite(e.falloff) and e.falloff >= 0 and e.falloff <= 200) then return nil, 'bad falloff' end
  if e.mode == 'flat' and not (finite(e.level) and math.abs(e.level) < 20000) then return nil, 'flat needs a level' end
  if (e.mode == 'raise' or e.mode == 'lower') and not (finite(e.dz) and e.dz > 0 and e.dz <= 100) then
    return nil, 'raise and lower need dz (0-100 m)'
  end
  if e.mode == 'cover' and not M.COVER_KINDS[e.kind] then return nil, 'cover needs a ground kind' end
  if e.tags ~= nil and not tagTable(e.tags) then return nil, 'bad tags' end
  if e.roads ~= nil and type(e.roads) ~= 'boolean' then return nil, 'bad roads' end
  if e.fine ~= nil and type(e.fine) ~= 'boolean' then return nil, 'bad fine' end
  return true
end
M.OPS.ground = true

-- Geometry (stage 5). shape: a feature of the pack drawn again (a building or area by a new ring,
-- a road or line by a new line, a point at a new place); a road keeps its two ends, so its
-- junctions stay. add: a new feature (kind, tags, geometry). A new road's ends may join the end
-- node of a road of the pack (ends = {a = node id, b = node id}) or the middle of one (tees: the
-- road is split there and the new one joins the cut).
local GEOM_OF = {buildings = 'ring', areas = 'ring', roads = 'line', lines = 'line', points = 'pos'}
M.GEOM_OF = GEOM_OF
local function geometryFits(e, kind)
  local want = GEOM_OF[kind]
  for _, g in ipairs({'ring', 'line', 'pos'}) do
    if g ~= want and e[g] ~= nil then return false end
  end
  if want == 'ring' then return geoRing(e.ring, 3) end
  if want == 'line' then return geoRing(e.line, 2) end
  return point(e.pos)
end
M.check.shape = function(e)
  if not keys(e, {id = true, op = true, target = true, ring = true, line = true, pos = true, note = true}) then
    return nil, 'unknown field'
  end
  if not target(e.target) then return nil, 'bad target' end
  if not geometryFits(e, e.target.kind) then return nil, 'bad geometry for a ' .. tostring(e.target.kind) end
  -- the new shape lies where the feature does: a shape a country away made one box of both places,
  -- and M.prepare filled two million squares of its grid for it (2 s and 290 MB, 13.12)
  local b, r = e.target.box, M.SHAPE_REACH
  local dlat = r / 111320
  local dlon = r / (111320 * math.max(.05, math.cos(math.rad(e.target.at[1]))))
  for _, p in ipairs(e.ring or e.line or {e.pos}) do
    if p[1] < b[1] - dlat or p[1] > b[3] + dlat or p[2] < b[2] - dlon or p[2] > b[4] + dlon then
      return nil, 'the new shape lies further than ' .. r / 1000 .. ' km from the feature'
    end
  end
  return true
end
M.OPS.shape = true
M.SHAPE_REACH = 5000   -- metres past its own box a feature may be drawn again or moved
M.TEE_REACH = 25       -- metres from a tee's place to the road it cuts (the road may have been drawn again)
M.TEE_END = 30         -- metres from a tee's place to the end of the new road that joins there
-- metres between two lat/lon points, squared (flat: for distances of metres to kilometres)
local function metres2(a, b)
  local dy = (a[1] - b[1]) * 111320
  local dx = (a[2] - b[2]) * 111320 * math.cos(math.rad(a[1]))
  return dx * dx + dy * dy
end
M.metres2 = metres2
local function tee(t)
  return keys(t, {nodes = true, at = true, ['end'] = true}) and type(t.nodes) == 'table' and count(t.nodes) == 2
    and short(t.nodes[1], 64) and short(t.nodes[2], 64) and point(t.at) and (t['end'] == 'a' or t['end'] == 'b')
end
M.check.add = function(e)
  if not keys(e, {id = true, op = true, kind = true, fkind = true, tags = true, ring = true, line = true, pos = true,
      ends = true, tees = true, name = true, note = true}) then
    return nil, 'unknown field'
  end
  if not M.KINDS[e.kind] then return nil, 'bad kind' end
  if not tagTable(e.tags) or next(e.tags) == nil then return nil, 'a new feature needs tags' end
  if not shapeTags(e.tags) then return nil, M.BAD_MODEL end
  if e.fkind ~= nil and not short(e.fkind, 40) then return nil, 'bad fkind' end
  if not geometryFits(e, e.kind) then return nil, 'bad geometry for a ' .. e.kind end
  -- a road of a path class (a track, a footway) is a line, as the pack keeps them: M.prep.add
  -- stores it so (a "Dirt track" drawn before 13.12, a drawn street the player made a footway)
  if e.kind == 'roads' and not rules.drivable(e.tags) and rules.lineKind(e.tags) ~= 'path' then
    return nil, 'a road needs a drivable highway tag'
  end
  if e.ends ~= nil then
    if e.kind ~= 'roads' or not keys(e.ends, {a = true, b = true}) then return nil, 'bad ends' end
    if (e.ends.a ~= nil and not short(e.ends.a, 64)) or (e.ends.b ~= nil and not short(e.ends.b, 64)) then
      return nil, 'bad ends'
    end
  end
  if e.tees ~= nil then
    local n = type(e.tees) == 'table' and count(e.tees)
    if e.kind ~= 'roads' or not n or n > 2 then return nil, 'bad tees' end
    for i = 1, n do
      local t = e.tees[i]
      if not tee(t) then return nil, 'bad tee' end
      -- a tee is where that end of the new road lies
      local last = t['end'] == 'a' and e.line[1] or e.line[#e.line]
      if metres2(t.at, last) > M.TEE_END ^ 2 then return nil, 'a tee lies at the end of the road it joins' end
    end
  end
  return true
end
M.OPS.add = true

-- An object set: drawn features kept together to place again, anywhere, turned (edittool.lua
-- makeSet/placeSet). Saved as settings/earthng/sets/<name>.json, or in a style pack's "sets".
--   {"name": "...", "items": [{"kind": "buildings", "tags": {...}, "fkind": "...", "pts": [[x, y], ...]}]}
-- pts are metres from the set's middle (east, north); one point for a points item.
M.SET = {items = 200, reach = 500, points = 2000}
function M.checkSet(set)
  if type(set) ~= 'table' or not short(set.name, 80) or type(set.items) ~= 'table' then return nil, 'a set needs a name and items' end
  local n = count(set.items)
  if not n or n == 0 or n > M.SET.items then return nil, 'a set holds 1-' .. M.SET.items .. ' items' end
  local out, total = {name = set.name, items = {}}, 0
  for i = 1, n do
    local it = set.items[i]
    if not keys(it, {kind = true, tags = true, fkind = true, pts = true}) then return nil, 'item ' .. i .. ': unknown field' end
    if not M.KINDS[it.kind] then return nil, 'item ' .. i .. ': bad kind' end
    if not tagTable(it.tags) or next(it.tags) == nil then return nil, 'item ' .. i .. ': needs tags' end
    if it.fkind ~= nil and not short(it.fkind, 40) then return nil, 'item ' .. i .. ': bad fkind' end
    local m = type(it.pts) == 'table' and count(it.pts)
    local least = ({ring = 3, line = 2, pos = 1})[GEOM_OF[it.kind]]
    if not m or m < least or (least == 1 and m ~= 1) then return nil, 'item ' .. i .. ': bad points' end
    total = total + m
    if total > M.SET.points then return nil, 'too many points' end
    local pts = {}
    for k = 1, m do
      local q = it.pts[k]
      if type(q) ~= 'table' or not finite(q[1]) or not finite(q[2]) or math.abs(q[1]) > M.SET.reach
          or math.abs(q[2]) > M.SET.reach then
        return nil, 'item ' .. i .. ': a point further than ' .. M.SET.reach .. ' m'
      end
      pts[k] = {q[1], q[2]}
    end
    local tags = {}
    for k, v in pairs(it.tags) do tags[k] = v end
    out.items[i] = {kind = it.kind, tags = tags, fkind = it.fkind, pts = pts}
  end
  return out
end

-- node: a junction moved. Every road with that end node pulls its last PULL metres to the new
-- place, the junction's own surface (-<node>:n) goes with it. at is where it was (lat, lon), to
-- where it goes; at most NODE_REACH metres.
M.PULL = 30
M.NODE_REACH = 60
M.check.node = function(e)
  if not keys(e, {id = true, op = true, node = true, at = true, to = true, note = true}) then return nil, 'unknown field' end
  if type(e.node) == 'string' and e.node:sub(1, 2) == 'e:' then
    -- (the end of a road the player drew, or the joint its tee made: its place is in that road's own
    -- add edit, so the tool moves the road's end there: edittool.endEdit)
    return nil, 'a road you drew ends here: this is not a junction of the map, move the end of that road'
  end
  if not (type(e.node) == 'string' and e.node:match('^%-?[%w_]+$') and #e.node <= 32) then return nil, 'bad node' end
  if not point(e.at) or not point(e.to) then return nil, 'a node edit needs at and to' end
  local dy = (e.to[1] - e.at[1]) * 111320
  local dx = (e.to[2] - e.at[2]) * 111320 * math.cos(math.rad(e.at[1]))
  if dx * dx + dy * dy > M.NODE_REACH ^ 2 then return nil, 'a junction moves at most ' .. M.NODE_REACH .. ' m' end
  return true
end
M.OPS.node = true

local function uuid(s)
  return type(s) == 'string' and #s == 36 and s:match('^[0-9a-f]+%-[0-9a-f]+%-[0-9a-f]+%-[0-9a-f]+%-[0-9a-f]+$') ~= nil
end
M.uuid = uuid

-- the document round its edits: the list of edits and how many, or nil and why
local function checkDoc(doc)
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
  return edits, n
end
-- one edit of a document: true, or nil and why (seen: the ids of the edits before it)
local function checkEdit(e, seen)
  if type(e) ~= 'table' or not uuid(e.id) or seen[e.id] then return nil, 'bad or repeated id' end
  local check = M.OPS[e.op] and M.check[e.op]
  if not check then return nil, 'unknown op' end
  -- (a check is written for the fields it names; a field of a kind it does not expect, a number
  -- where a list goes, must refuse the edit and not throw out of the whole load)
  local called, ok, why = pcall(check, e)
  if not called then return nil, 'malformed' end
  if not ok then return nil, why or 'invalid' end
  return true
end

-- All or nothing: what the store writes (editstore.apply, restore). A malformed document is not
-- saved. Returns the edits in order, or nil and the reason (with the index of the first bad edit).
function M.validate(doc)
  local edits, n = checkDoc(doc)
  if not edits then return nil, n end
  local seen = {}
  for i = 1, n do
    local e = edits[i]
    local ok, why = checkEdit(e, seen)
    if not ok then return nil, why .. ' at edit ' .. i end
    seen[e.id] = true
  end
  return edits, nil
end

-- A layer as it is LOADED (a shared layer, a pack's, the player's own of another version): the
-- valid edits in order, how many were left out and the first reason. One bad edit does not cost
-- the player the rest of the layer (until 13.12 it did: the layer changed nothing and the Layers
-- tab showed one line of error). nil and why only when the document itself is not a layer.
function M.sift(doc)
  local edits, n = checkDoc(doc)
  if not edits then return nil, n end
  local kept, seen, skipped, first = {}, {}, 0, nil
  for i = 1, n do
    local e = edits[i]
    local ok, why = checkEdit(e, seen)
    if ok then
      seen[e.id] = true
      kept[#kept + 1] = e
    else
      skipped = skipped + 1
      first = first or (why .. ' at edit ' .. i)
    end
  end
  return kept, skipped, first
end

local function copyTags(t)
  local out = {}
  for k, v in pairs(t or {}) do out[k] = v end
  return out
end
M.copyTags = copyTags

-- The prepare step of each op: function(edit, out, project) fills out (plain data in the frame).
M.prep = {}
local function prepTarget(t, out, project, op)
  out.kind, out.tid, out.way = t.kind, t.id, t.way
  local split = t.id ~= nil and (t.kind == 'areas' or t.kind == 'lines')
  if split and op == 'shape' then
    -- An area or a line is cut at the cells' edges and each cell numbers its own parts, so the same
    -- '700:0' is another outline in the next cell. A new shape is for the one part that lies at the
    -- target's place (byId); the other parts stay as they are. (Until 13.12 it went to "the first
    -- part found" and the others were taken away: which part that was differed by tile.)
    out.part = true
  elseif split and not t.id:find(':', 1, true) then
    -- its tags and hiding by the whole OSM id (no :n): every part of it, in every cell
    out.whole = true
  end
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
  prepTarget(e.target, out, project, 'tag')
  out.set, out.fkind = e.set and copyTags(e.set) or nil, e.kind
  if e.unset then
    out.unset = {}
    for i, k in ipairs(e.unset) do out.unset[i] = k end
  end
end
M.prep.hide = function(e, out, project) prepTarget(e.target, out, project, 'hide') end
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
  if e.mode == 'raster' then
    local x0, y0 = project(e.origin[1], e.origin[2])
    local x1, y1 = x0 + (e.nx - 1) * e.step, y0 + (e.ny - 1) * e.step
    local dz = {}
    for k = 1, e.nx * e.ny do dz[k] = e.dz[k] / 100 end
    out.stamp = {mode = 'raster', x0 = x0, y0 = y0, step = e.step, nx = e.nx, ny = e.ny, dz = dz,
      falloff = 0, roads = e.roads ~= false, fine = e.fine or nil}
    out.ring = {{x0, y0}, {x1, y0}, {x1, y1}, {x0, y1}}
    out.box = {x0, y0, x1, y1}
    return
  elseif e.mode == 'grade' then
    local ax, ay = project(e.line[1][1], e.line[1][2])
    local bx, by = project(e.line[2][1], e.line[2][2])
    local f = e.falloff or 10
    local half = e.width / 2
    out.stamp = {mode = 'grade', ax = ax, ay = ay, bx = bx, by = by, za = e.levels[1], zb = e.levels[2],
      half = half, falloff = f, roads = e.roads ~= false, fine = e.fine or nil}
    local r = half + f
    out.ring = {{ax, ay}, {bx, by}}
    out.box = {math.min(ax, bx) - r, math.min(ay, by) - r, math.max(ax, bx) + r, math.max(ay, by) + r}
    return
  end
  out.ring, out.box = prepRing(e.area, project)
  if e.mode == 'cover' then
    local tags = e.tags and copyTags(e.tags) or {}
    tags['e2r:edit'] = e.id
    out.add = {kind = 'areas', feature = {id = 'e:' .. e.id, kind = e.kind, tags = tags, rings = {out.ring}}}
  else
    local f = e.falloff or 10
    out.stamp = {mode = e.mode, level = e.level, dz = e.dz, falloff = f, roads = e.roads ~= false, fine = e.fine or nil}
    out.box = {out.box[1] - f, out.box[2] - f, out.box[3] + f, out.box[4] + f}
  end
end
-- frame geometry of a shape or add edit: ring/line as {x, y} lists, pos as {x, y}
local function prepGeometry(e, out, project)
  if e.ring then
    out.ring, out.gbox = prepRing(e.ring, project)
  elseif e.line then
    out.line, out.gbox = prepRing(e.line, project)
  elseif e.pos then
    local x, y = project(e.pos[1], e.pos[2])
    out.pos, out.gbox = {x, y}, {x, y, x, y}
  end
end
M.prep.shape = function(e, out, project)
  prepTarget(e.target, out, project, 'shape')
  prepGeometry(e, out, project)
  -- (home: where the pack has the feature. What is drawn again carries it, so the next edit of it
  -- is of the same target and keeps the same box: edits.targetOf)
  local a, b = out.box, out.gbox
  out.home = {at = out.at, box = a, ends = out.ends}
  out.box = {math.min(a[1], b[1]), math.min(a[2], b[2]), math.max(a[3], b[3]), math.max(a[4], b[4])}
end
local function buildingKind(tags) return tags.building or (tags['building:part'] and 'yes') or 'yes' end
M.prep.add = function(e, out, project)
  prepGeometry(e, out, project)
  out.box = out.gbox
  local tags = copyTags(e.tags)
  tags['e2r:edit'] = e.id
  local f = {id = 'e:' .. e.id, tags = tags}
  local kind = e.kind
  if kind == 'roads' and not rules.drivable(tags) then
    -- a track, a footway: a line, as the pack keeps them (the generator draws highway=track as a
    -- ribbon to drive). The tool still shows it as the road the player drew (e2rAs): its class
    -- can go back to a street's.
    kind = 'lines'
    f.kind = rules.lineKind(tags) or 'path'
    f.e2rAs = {kind = 'roads'}
  elseif kind == 'buildings' then
    f.kind = e.fkind or buildingKind(tags)
    f.height, f.minHeight = rules.buildingHeight(tags), rules.minHeight(tags)
  elseif kind == 'areas' then
    f.kind = e.fkind or rules.groundKind(tags) or 'meadow'
  elseif kind == 'lines' then
    f.kind = e.fkind or rules.lineKind(tags) or 'fence'
  elseif kind == 'points' then
    f.kind = (tags['e2r:shape'] and 'shape') or e.fkind or rules.pointKind(tags) or (tags.natural == 'tree' and 'tree') or 'tree'
  elseif kind == 'roads' then
    f.width = rules.roadWidth(tags)
    local ends = e.ends or {}
    local a, b = ends.a or ('e:' .. e.id .. ':a'), ends.b or ('e:' .. e.id .. ':b')
    out.tees = {}
    for k, t in ipairs(e.tees or {}) do
      local x, y = project(t.at[1], t.at[2])
      local node = 'e:' .. e.id .. ':' .. t['end']
      out.tees[k] = {nodes = {t.nodes[1], t.nodes[2]}, at = {x, y}, node = node, id = e.id .. ':' .. k}
      if t['end'] == 'a' then a = node else b = node end
      out.box = {math.min(out.box[1], x), math.min(out.box[2], y), math.max(out.box[3], x), math.max(out.box[4], y)}
    end
    f.nodes = {a, b}
    out.pins = {a = ends.a, b = ends.b}
  end
  if out.ring then f.rings = {out.ring}
  elseif out.line then f.points = out.line
  else f.pos = out.pos end
  out.add = {kind = kind, feature = f}
end
M.prep.rule = function(e, out)
  out.zone, out.rule, out.force = true, true, e.force or nil
  out.box = M.RULE_BOX
  out.where = copyTags(e.where)
  out.tags = {[e.kind] = copyTags(e.tags)}
end
M.prep.zone = function(e, out, project)
  out.ring, out.box = prepRing(e.area, project)
  out.zone = true
  out.force = e.force or nil
  out.where = e.where and copyTags(e.where) or nil
  if e.tags then
    out.tags = {}
    for kind, t in pairs(e.tags) do out.tags[kind] = copyTags(t) end
  end
  out.options = e.options and copyTags(e.options) or nil
  if e.clear then
    out.clear = {}
    for _, k in ipairs(e.clear) do out.clear[k] = true end
  end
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
M.BOX_MOST = 60000   -- metres: the largest box an edit may have (a zone's ring is under 0.3 x 0.45 degrees)
function M.prepare(layers, project)
  local list, order = {}, 0
  -- One application per id: an edit that two layers hold (a layer baked into a pack and the same
  -- one in the player's folder, a layer installed twice) is the later layer's. (Until 13.12 both
  -- applied: a raise of 2 m was 4 m, a new road two roads on each other.)
  local last, at = {}, 0
  for _, layer in ipairs(layers or {}) do
    for _, e in ipairs(layer.edits or {}) do
      at = at + 1
      if e.id ~= nil then last[e.id] = at end
    end
  end
  at = 0
  for _, layer in ipairs(layers or {}) do
    for _, e in ipairs(layer.edits or {}) do
      at = at + 1
      if e.id == nil or last[e.id] == at then
        order = order + 1
        local out = {id = e.id, op = e.op, layer = layer.name, order = order, sig = M.sig(e)}
        local ok = pcall(M.prep[e.op], e, out, function(a, b)
          local x, y = project(a, b)
          if not finite(x) or not finite(y) then error('outside the frame') end
          return x, y
        end)
        -- (both corners in the frame and the box no larger than an edit can be: the grid below
        -- takes a square for every 500 m of it)
        local b = ok and out.box
        if b and (out.rule or (math.abs(b[1]) < 2e6 and math.abs(b[2]) < 2e6 and math.abs(b[3]) < 2e6 and math.abs(b[4]) < 2e6
            and b[3] - b[1] <= M.BOX_MOST and b[4] - b[2] <= M.BOX_MOST and b[3] >= b[1] and b[4] >= b[2])) then
          list[#list + 1] = out
        end
      end
    end
  end
  -- a grid of 500 m squares over the boxes: a tile asks only its own squares
  local grid, G = {}, 500
  local rules = {}
  for n, e in ipairs(list) do
    local b = e.box
    -- (a rule reaches every tile: not on the grid, forRect adds it)
    if e.rule then rules[#rules + 1] = n; b = {0, 0, -1, -1} end
    for gi = math.floor((b[1] - M.PAD) / G), math.floor((b[3] + M.PAD) / G) do
      for gj = math.floor((b[2] - M.PAD) / G), math.floor((b[4] + M.PAD) / G) do
        local k = gi .. '_' .. gj
        local cell = grid[k]
        if not cell then cell = {}; grid[k] = cell end
        cell[#cell + 1] = n
      end
    end
  end
  return {list = list, grid = grid, size = G, rules = rules}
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
  for _, n in ipairs(prepared.rules or NONE) do picked[n] = true end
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
  if e.part then
    -- one part of an area or a line: its id (or, for a shape saved before 13.12, any part of the
    -- whole id) and its place, which tells it from the next cell's part of the same number
    local fid = tostring(f.id)
    if fid ~= e.tid and not (not e.tid:find(':', 1, true) and fid:sub(1, #e.tid + 1) == e.tid .. ':') then return false end
    local x, y = centre(f, kind)
    return x ~= nil and near2(x, y, e.at[1], e.at[2]) < M.MATCH.near ^ 2
  end
  if e.whole then
    local fid = tostring(f.id)
    return fid == e.tid or fid:sub(1, #e.tid + 1) == e.tid .. ':'
  end
  return e.tid ~= nil and tostring(f.id) == e.tid
end
-- a road whose end nodes changed (the way was split anew): a segment of the same OSM way near
local function byWay(e, f, kind)
  if kind ~= 'roads' or e.kind ~= kind or not e.way or not f.tags or f.tags.e2r_way ~= e.way then return false end
  local x, y = centre(f, kind)
  return x ~= nil and near2(x, y, e.at[1], e.at[2]) < M.MATCH.way ^ 2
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
    if any(touched, WIDTH) then g.width = rules.roadWidth(tags) end
    -- Only a change of the class itself takes a road out of the roads. The pack's own rule kept
    -- this road; a layer, a bridge or an access tag laid on it by an edit does not undo that
    -- (until 13.12 any class tag did: layer = 1 on a raceway, which this file did not know as a
    -- road, deleted it).
    if touched.highway and not rules.drivable(tags) then
      -- no longer a road: a path or nothing (the pack keeps paths as lines). The line carries the
      -- road it was (e2rAs): the tool picks it as that road again, so its class can go back.
      local lk = rules.lineKind(tags)
      if not lk then return nil end
      return {id = g.id, kind = lk, tags = tags, points = g.points, e2rLift = f.e2rLift and 'ground' or nil,
        e2rAs = {kind = 'roads', feature = g}}, 'lines'
    end
  elseif kind == 'lines' then
    if touched.highway and rules.drivable(tags) then
      return {id = g.id, width = rules.roadWidth(tags), tags = tags, points = g.points,
        nodes = {'e:' .. e.id .. ':a', 'e:' .. e.id .. ':b'}, e2rLift = f.e2rLift and 'road' or nil,
        e2rHome = f.e2rHome, e2rAs = {kind = 'lines', feature = g}}, 'roads'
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

-- shape: the new geometry; its heights are set by the lift (an adder: it needs the tile's ground).
-- A road keeps its two end points (their heights too): its junctions stay where they were.
M.change.shape = function(e, f, kind)
  local g = copy(f)
  if e.ring and f.rings then
    local ring = {}
    for k, q in ipairs(e.ring) do ring[k] = {q[1], q[2], 0} end
    local a, b = ring[1], ring[#ring]
    if a[1] ~= b[1] or a[2] ~= b[2] then ring[#ring + 1] = {a[1], a[2], 0} end
    g.rings = {ring}
    g.e2rLift = kind == 'buildings' and 'level' or 'ground'
  elseif e.line and f.points and #f.points >= 2 then
    local pts = {}
    if kind == 'roads' then
      local A, B = f.points[1], f.points[#f.points]
      -- the drawn line runs from the end nearer the old first point
      local L = e.line
      local first, last = L[1], L[#L]
      if (first[1] - B[1]) ^ 2 + (first[2] - B[2]) ^ 2 < (first[1] - A[1]) ^ 2 + (first[2] - A[2]) ^ 2
          and (last[1] - A[1]) ^ 2 + (last[2] - A[2]) ^ 2 < (last[1] - B[1]) ^ 2 + (last[2] - B[2]) ^ 2 then
        local r = {}
        for k = #L, 1, -1 do r[#r + 1] = L[k] end
        L = r
      end
      pts[1] = {A[1], A[2], A[3] or 0}
      for k = 2, #L - 1 do pts[#pts + 1] = {L[k][1], L[k][2], 0} end
      pts[#pts + 1] = {B[1], B[2], B[3] or 0}
      g.e2rPins = {A[3] or 0, B[3] or 0}
    else
      for k, q in ipairs(e.line) do pts[k] = {q[1], q[2], 0} end
    end
    g.points = pts
    g.e2rLift = kind == 'roads' and 'road' or 'ground'
    -- (what the tool shows in its place, a road an edit made a path: with the new line too)
    if g.e2rAs and g.e2rAs.feature then
      local v = copy(g.e2rAs.feature)
      v.points = pts
      g.e2rAs = {kind = g.e2rAs.kind, feature = v}
    end
  elseif e.pos and f.pos then
    g.pos = {e.pos[1], e.pos[2], 0}
    g.e2rLift = 'ground'
  else
    return f, kind
  end
  -- where the pack has it (the first edit's target): edits.targetOf of the feature as it is now
  g.e2rHome = f.e2rHome or e.home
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
      if (not found[e.id] or found[e.id] == fid or e.whole) and match(e, f, kind) then
        if not found[e.id] then found[e.id] = fid end
        hit = true
        if g then g, gk = M.change[e.op](e, g, gk) end
      end
    end
    return hit, g, gk
  end
  -- Two roads of the pack between the same two nodes (the halves of a short dual carriageway, a
  -- loop): the edit is of the one its place lies on. (Until 13.12 it took the first in the cells'
  -- order: hiding one hid the other.)
  if byKind.roads then
    local pairsOf
    for _, e in ipairs(byKind.roads) do
      if e.nodes then
        if not pairsOf then
          pairsOf = {}
          for _, cell in ipairs(cells) do
            for _, road in ipairs(cell.roads or NONE) do
              local n = road.nodes
              if n and n[1] and road.points then
                local a, b = tostring(n[1]), tostring(n[#n])
                if b < a then a, b = b, a end
                local key = a .. '|' .. b
                local t = pairsOf[key]
                if not t then t = {}; pairsOf[key] = t end
                t[tostring(road.id)] = road
              end
            end
          end
        end
        local a, b = e.nodes[1], e.nodes[2]
        if b < a then a, b = b, a end
        local best, bd, n = nil, math.huge, 0
        for id, road in pairs(pairsOf[a .. '|' .. b] or NONE) do
          n = n + 1
          local d = lineDist(e.at[1], e.at[2], road.points)
          if d < bd or (d == bd and id < best) then best, bd = id, d end
        end
        if n > 1 then found[e.id] = best end
      end
    end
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
  -- the edits not found by id (the pack was built again): by their road's OSM way, then by place,
  -- among features no edit took
  for _, match in ipairs({byWay, byPlace}) do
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
      walk(match)
      byKind = saved
    end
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
    local copyCell, incoming
    for _, kind in ipairs(LISTS) do
      local res = results[kind]
      local src = cell[kind]
      if res and src then
        local changed = false
        for _, f in ipairs(src) do if res[f] ~= nil then changed = true; break end end
        if changed then
          copyCell = copyCell or copy(cell)
          local kept = {}
          for _, f in ipairs(src) do
            local r = res[f]
            if r == nil then
              kept[#kept + 1] = f
            elseif r then
              if r[2] == kind then
                kept[#kept + 1] = r[1]
              else
                -- moved to another list: it joins that kind's list once every list is made. (Until
                -- 13.12 it went into a copy of that list at once, and that list's own turn then
                -- wrote every feature into the copy again: a road made a path beside a hidden
                -- fence left the fence standing and the other lines twice.)
                incoming = incoming or {}
                local l = incoming[r[2]]
                if not l then l = {}; incoming[r[2]] = l end
                l[#l + 1] = r[1]
              end
            end
          end
          copyCell[kind] = kept
          stats.changed = stats.changed + 1
        end
      end
    end
    for kind, l in pairs(incoming or NONE) do
      local list2 = copyCell[kind]
      if list2 == cell[kind] then
        list2 = {}
        for k, v in ipairs(cell[kind] or NONE) do list2[k] = v end
        copyCell[kind] = list2
      end
      for _, f in ipairs(l) do list2[#list2 + 1] = f end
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

-- a raster stamp's change at (x, y): bilinear between its nodes, 0 off it
local function rasterAt(st, x, y)
  local fx, fy = (x - st.x0) / st.step, (y - st.y0) / st.step
  if fx < 0 or fy < 0 or fx > st.nx - 1 or fy > st.ny - 1 then return 0 end
  local i, j = math.min(math.floor(fx), st.nx - 2), math.min(math.floor(fy), st.ny - 2)
  local tx, ty = fx - i, fy - j
  local d = st.dz
  local a, b = d[j * st.nx + i + 1], d[j * st.nx + i + 2]
  local c, e = d[(j + 1) * st.nx + i + 1], d[(j + 1) * st.nx + i + 2]
  return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + e * tx) * ty
end
M.rasterAt = rasterAt

-- A stamp on a height h at (x, y)
local function stamped(st, ring, x, y, h)
  if st.mode == 'raster' then return h + rasterAt(st, x, y) end
  if st.mode == 'grade' then
    local dx, dy = st.bx - st.ax, st.by - st.ay
    local d2 = dx * dx + dy * dy
    local t = d2 > 0 and math.max(0, math.min(1, ((x - st.ax) * dx + (y - st.ay) * dy) / d2)) or 0
    local off = math.sqrt((x - st.ax - t * dx) ^ 2 + (y - st.ay - t * dy) ^ 2) - st.half
    local w = weight(off, st.falloff)
    if w <= 0 then return h end
    return h + (st.za + (st.zb - st.za) * t - h) * w
  end
  local w = weight(signedDistance(x, y, ring), st.falloff)
  if w <= 0 then return h end
  if st.mode == 'flat' then return h + (st.level - h) * w end
  if st.mode == 'raise' then return h + st.dz * w end
  return h - st.dz * w
end
M.stamped = stamped

M.STAMP_STEP = 12.5   -- a cell under a stamp is sampled again at this step (the seated lattice's)
M.FINE_STEP = 6.25    -- and at this one under a fine ground edit (fine = true): the tile's lattice too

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

-- The stamps: the grids under them are copied (finer where they are coarse) and stamped, and the
-- features over the changed ground move with it (a building whole, by its middle; a road point by
-- point, but not a bridge or a tunnel unless the stamp says roads = false... which keeps all roads).
local function bridged(tags)
  local b, t = tags and tags.bridge, tags and tags.tunnel
  return (b ~= nil and b ~= 'no') or (t ~= nil and t ~= 'no')
end
M.PROFILE = {step = 10, smooth = 2, passes = 2, pin = 30}

-- A road's heights along points {x, y}: the ground every step metres, smoothed (a road does not
-- take every bump of a 30 m DEM), its ends at pins[1], pins[2] when given (a junction's height),
-- eased into the profile over PROFILE.pin metres. A bridge or tunnel runs straight between its ends.
function M.profile(points, z, pins, deck)
  local P = M.PROFILE
  local dense = {{points[1][1], points[1][2]}}
  for k = 2, #points do
    local a, b = points[k - 1], points[k]
    local d = math.sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
    local n = math.max(1, math.ceil(d / P.step))
    for q = 1, n do dense[#dense + 1] = {a[1] + (b[1] - a[1]) * q / n, a[2] + (b[2] - a[2]) * q / n} end
  end
  local along = {0}
  for k = 2, #dense do
    along[k] = along[k - 1] + math.sqrt((dense[k][1] - dense[k - 1][1]) ^ 2 + (dense[k][2] - dense[k - 1][2]) ^ 2)
  end
  local total = along[#along]
  local h = {}
  for k, q in ipairs(dense) do h[k] = z(q[1], q[2]) end
  local za = pins and pins[1] or h[1]
  local zb = pins and pins[2] or h[#h]
  if deck then
    for k = 1, #dense do
      local t = total > 0 and along[k] / total or 0
      dense[k][3] = za + (zb - za) * t
    end
    return dense
  end
  for _ = 1, P.passes do
    local s = {}
    for k = 1, #h do
      local sum, n = 0, 0
      for q = math.max(1, k - P.smooth), math.min(#h, k + P.smooth) do sum, n = sum + h[q], n + 1 end
      s[k] = sum / n
    end
    h = s
  end
  local offA, offB = za - h[1], zb - h[#h]
  for k = 1, #dense do
    local wa = math.max(0, 1 - along[k] / P.pin)
    local wb = math.max(0, 1 - (total - along[k]) / P.pin)
    dense[k][3] = h[k] + offA * wa + offB * wb
  end
  dense[1][3], dense[#dense][3] = za, zb
  return dense
end

-- the ground of the tile's cells as z(x, y), and a fallback (the cells' mean) off every grid
local function groundOf(grids)
  local fallback
  return function(x, y)
    local h = sampleGrids(grids, x, y)
    if h then return h end
    if not fallback then
      local s, n = 0, 0
      for _, g in ipairs(grids) do for k = 1, #g.heights, 97 do s, n = s + g.heights[k], n + 1 end end
      fallback = n > 0 and s / n or 0
    end
    return fallback
  end
end
M.groundOf = groundOf

local function gridsOf(out)
  local grids = {}
  for _, cell in ipairs(out) do if cell.terrain and cell.terrain.nx then grids[#grids + 1] = cell.terrain end end
  return grids
end

M.prep.node = function(e, out, project)
  local ax, ay = project(e.at[1], e.at[2])
  local bx, by = project(e.to[1], e.to[2])
  out.node, out.from, out.to = e.node, {ax, ay}, {bx, by}
  local r = M.PULL
  out.box = {math.min(ax, bx) - r, math.min(ay, by) - r, math.max(ax, bx) + r, math.max(ay, by) + r}
end
-- a road's points with its end at node pulled by (dx, dy): the end fully, then less up to PULL m along
local function pulled(pts, atStart, dx, dy)
  local n = #pts
  local out = {}
  for k = 1, n do out[k] = pts[k] end
  local from, to, step = 1, n, 1
  if not atStart then from, to, step = n, 1, -1 end
  local s, prev = 0, pts[from]
  for k = from, to, step do
    local p = pts[k]
    s = s + math.sqrt((p[1] - prev[1]) ^ 2 + (p[2] - prev[2]) ^ 2)
    prev = p
    if s >= M.PULL then break end
    local w = 1 - s / M.PULL
    out[k] = {p[1] + dx * w, p[2] + dy * w, p[3]}
  end
  return out
end
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local moves = {}
  for _, e in ipairs(list) do if e.node and e.to then moves[e.node] = e end end
  if next(moves) == nil then return end
  local done = {}
  local function road(f)
    if done[f] ~= nil then return done[f] end
    local g = f
    local n = f.nodes
    if n and f.points and #f.points >= 2 then
      local a, b = moves[tostring(n[1])], moves[tostring(n[#n])]
      for _, m in ipairs({{a, true}, {b, false}}) do
        local e, atStart = m[1], m[2]
        if e then
          local p = atStart and g.points[1] or g.points[#g.points]
          if g == f then g = copy(f) end
          g.points = pulled(g.points, atStart, e.to[1] - p[1], e.to[2] - p[2])
          stats.nodes = (stats.nodes or 0) + 1
        end
      end
    end
    done[f] = g
    return g
  end
  local function junction(f)
    if done[f] ~= nil then return done[f] end
    local node = tostring(f.id):match('^%-([^:]+):%d+$')
    local e = node and moves[node]
    local g = f
    if e and f.rings then
      local dx, dy = e.to[1] - e.from[1], e.to[2] - e.from[2]
      g = copy(f)
      local rings = {}
      for k, ring in ipairs(f.rings) do
        local r = {}
        for q, p in ipairs(ring) do r[q] = {p[1] + dx, p[2] + dy, p[3]} end
        rings[k] = r
      end
      g.rings = rings
    end
    done[f] = g
    return g
  end
  for n, cell in ipairs(out) do
    local c
    for kind, fn in pairs({roads = road, junctions = junction}) do
      local src = cell[kind]
      if src then
        local list2
        for idx, f in ipairs(src) do
          local g = fn(f)
          if g ~= f and not list2 then
            list2 = {}
            for k = 1, idx - 1 do list2[k] = src[k] end
          end
          if list2 then list2[#list2 + 1] = g end
        end
        if list2 then
          c = c or copy(cell)
          c[kind] = list2
        end
      end
    end
    if c then out[n] = c end
  end
end

-- Heights for what a shape drew (e2rLift): before the stamps, which then move it with the ground.
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local any = false
  for _, e in ipairs(list) do if e.op == 'shape' then any = true; break end end
  if not any then return end
  local z = groundOf(gridsOf(out))
  for _, cell in ipairs(out) do
    for _, kind in ipairs(LISTS) do
      for _, f in ipairs(cell[kind] or {}) do
        local how = rawget(f, 'e2rLift')
        if how then
          f.e2rLift = nil
          if how == 'level' then
            local low = math.huge
            for _, q in ipairs(f.rings[1]) do low = math.min(low, z(q[1], q[2])) end
            for _, ring in ipairs(f.rings) do for _, q in ipairs(ring) do q[3] = low end end
          elseif how == 'road' then
            f.points = M.profile(f.points, z, f.e2rPins, bridged(f.tags))
            f.e2rPins = nil
          elseif f.rings then
            for _, ring in ipairs(f.rings) do for _, q in ipairs(ring) do q[3] = z(q[1], q[2]) end end
          elseif f.points then
            for _, q in ipairs(f.points) do q[3] = z(q[1], q[2]) end
          elseif f.pos then
            f.pos[3] = z(f.pos[1], f.pos[2])
          end
          stats.shaped = (stats.shaped or 0) + 1
        end
      end
    end
  end
end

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
        local fine = false
        for _, e in ipairs(touched) do if e.stamp.fine then fine = true end end
        local f = finer(g, fine and M.FINE_STEP or M.STAMP_STEP)
        if fine then f.lattice = M.FINE_STEP end
        local h = f.heights
        -- For the generator's pull of the ground to its roads (generator.lua `pulled`), which
        -- keeps the relief a stamp made: the pack's own grid, the box of the stamps, and under a
        -- flat or a grade stamp the share of the pack's relief left at each node (a stamp makes
        -- h * share + c of a height h; raise, lower and a raster leave all of it).
        f.pack = g
        for _, e in ipairs(touched) do
          local b = e.box
          local u = f.stampBox
          f.stampBox = u and {math.min(u[1], b[1]), math.min(u[2], b[2]), math.max(u[3], b[3]), math.max(u[4], b[4])}
            or {b[1], b[2], b[3], b[4]}
          local levels = e.stamp.mode == 'flat' or e.stamp.mode == 'grade'
          if levels and not f.kept then
            f.kept = {}
            for k = 1, #h do f.kept[k] = 1 end
          end
          local sx = (r[3] - r[1]) / (f.nx - 1)
          local sy = (r[4] - r[2]) / (f.ny - 1)
          local i0, i1 = math.max(0, math.floor((b[1] - r[1]) / sx)), math.min(f.nx - 1, math.ceil((b[3] - r[1]) / sx))
          local j0, j1 = math.max(0, math.floor((b[2] - r[2]) / sy)), math.min(f.ny - 1, math.ceil((b[4] - r[2]) / sy))
          for j = j0, j1 do
            local y = r[2] + j * sy
            for i = i0, i1 do
              local k = j * f.nx + i + 1
              local z = stamped(e.stamp, e.ring, r[1] + i * sx, y, h[k])
              if levels then f.kept[k] = f.kept[k] * (stamped(e.stamp, e.ring, r[1] + i * sx, y, h[k] + 1) - z) end
              h[k] = z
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

-- New features (a ground cover, the add op): one cell of their own, appended, their heights from
-- the tile's ground (stamped). Every tile that reaches them builds the same features. A new road
-- that tees into a road of the pack cuts that road in two at the joint, in every cell that holds
-- a copy of it (both halves keep the old road's end nodes and share the joint's).

-- the nearest point of a line to (x, y): segment index k (between points k and k+1), the point
local function nearestOn(pts, x, y)
  local best, bk, bp = math.huge, nil, nil
  for k = 1, #pts - 1 do
    local a, b = pts[k], pts[k + 1]
    local dx, dy = b[1] - a[1], b[2] - a[2]
    local d = dx * dx + dy * dy
    local t = d > 0 and math.max(0, math.min(1, ((x - a[1]) * dx + (y - a[2]) * dy) / d)) or 0
    local px, py = a[1] + t * dx, a[2] + t * dy
    local dd = (px - x) ^ 2 + (py - y) ^ 2
    if dd < best then
      best, bk = dd, k
      bp = {px, py, (a[3] or 0) + ((b[3] or 0) - (a[3] or 0)) * t}
    end
  end
  return bk, bp, math.sqrt(best)
end
M.nearestOn = nearestOn

local function endsOf(road)
  local n = road.e2rWas or road.nodes
  if not n or not n[1] then return nil end
  return tostring(n[1]), tostring(n[#n])
end

-- Cut the roads a tee joins. Returns the joints (tee.node -> {x, y, z, node}): where each lies
-- on the road, its height, and under `node` the road's own end node when the joint is that end.
-- A road cut before (another tee) is two pieces that answer to the same two nodes (e2rWas): the
-- piece the joint lies on is cut, and only that one. (Until 13.12 every piece within 25 m was: a
-- crescent with both ends on one street 15 m apart left a road of no length at the first joint.)
-- A joint within M.TEE_SAME m of a piece's end is that end: nothing is cut, the new road takes its node.
M.TEE_SAME = 1
local function cutTees(out, tees, stats)
  local joints = {}
  local function reach(road, t)
    local a, b = endsOf(road)
    local hit = a and ((a == t.nodes[1] and b == t.nodes[2]) or (a == t.nodes[2] and b == t.nodes[1]))
    if hit and road.points and #road.points >= 2 then return nearestOn(road.points, t.at[1], t.at[2]) end
  end
  for _, t in ipairs(tees) do
    local best = math.huge
    for _, cell in ipairs(out) do
      for _, road in ipairs(cell.roads or NONE) do
        local k, _, d = reach(road, t)
        if k and d < best then best = d end
      end
    end
    local cut
    for n, cell in ipairs(best < M.TEE_REACH and out or NONE) do
      local roads = cell.roads
      if roads then
        local list2
        for idx, road in ipairs(roads) do
          -- (every cell's copy of the road is alike: each is as near, each is cut)
          local k, p, d = reach(road, t)
          local done = false
          if k and d <= best + 1e-6 then
            local pts = road.points
            local first, last = pts[1], pts[#pts]
            local dA = math.sqrt((p[1] - first[1]) ^ 2 + (p[2] - first[2]) ^ 2)
            local dB = math.sqrt((p[1] - last[1]) ^ 2 + (p[2] - last[2]) ^ 2)
            if math.min(dA, dB) < M.TEE_SAME then
              local e = dA <= dB and first or last
              joints[t.node] = joints[t.node] or {e[1], e[2], e[3],
                node = tostring(dA <= dB and road.nodes[1] or road.nodes[#road.nodes])}
            else
              local head, tail = {}, {}
              for q = 1, k do head[#head + 1] = pts[q] end
              head[#head + 1] = p
              tail[1] = {p[1], p[2], p[3]}
              for q = k + 1, #pts do tail[#tail + 1] = pts[q] end
              local was = road.e2rWas or road.nodes
              local n1, n2 = road.nodes[1], road.nodes[#road.nodes]
              local A, B = copy(road), copy(road)
              A.id, A.points, A.nodes, A.e2rWas = tostring(road.id) .. ':' .. t.id .. 'a', head, {n1, t.node}, was
              B.id, B.points, B.nodes, B.e2rWas = tostring(road.id) .. ':' .. t.id .. 'b', tail, {t.node, n2}, was
              -- the road as it was before any cut: what an edit of a piece is an edit of (targetOf)
              A.e2rRoot = road.e2rRoot or road
              B.e2rRoot = A.e2rRoot
              if not list2 then
                list2 = {}
                for q = 1, idx - 1 do list2[q] = roads[q] end
              end
              list2[#list2 + 1] = A
              list2[#list2 + 1] = B
              joints[t.node] = joints[t.node] or {p[1], p[2], p[3]}
              cut, done = true, true
            end
          end
          if not done and list2 then list2[#list2 + 1] = road end
        end
        if list2 then
          local c = copy(cell)
          c.roads = list2
          out[n] = c
        end
      end
    end
    if cut then stats.tees = (stats.tees or 0) + 1 end
  end
  return joints
end

-- the height of a road end node of the pack, from the roads of the tile (nil when none ends there)
local function nodeHeight(out, node)
  for _, cell in ipairs(out) do
    for _, road in ipairs(cell.roads or {}) do
      local n, pts = road.nodes, road.points
      if n and pts and #pts >= 1 then
        if tostring(n[1]) == node then return pts[1][3] end
        if tostring(n[#n]) == node then return pts[#pts][3] end
      end
    end
  end
end

M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local adds = {}
  for _, e in ipairs(list) do if e.add then adds[#adds + 1] = e end end
  if #adds == 0 then return end
  local joints = {}
  for _, e in ipairs(adds) do
    if e.tees and #e.tees > 0 then
      for node, j in pairs(cutTees(out, e.tees, stats)) do joints[node] = j end
    end
  end
  -- the junctions moved (the node op): a road drawn up to one goes with it, as the pack's roads
  -- there did (until 13.12 it stayed where the junction had been)
  local moves
  for _, e in ipairs(list) do
    if e.node and e.to then moves = moves or {}; moves[e.node] = e end
  end
  local z = groundOf(stats.grids or gridsOf(out))
  local extra = {roads = {}, junctions = {}, buildings = {}, areas = {}, lines = {}, points = {}, edits = true}
  -- a tee into a road the player drew: that road is not in the pack's cells but among the adds
  -- made so far (until 13.12 only the pack's roads were cut, and a driveway drawn up to the
  -- player's own street lay on it with no junction)
  local function cutOwn(tees)
    local open = {}
    for _, t in ipairs(tees) do if joints[t.node] == nil then open[#open + 1] = t end end
    if #open == 0 or #extra.roads == 0 then return end
    local box = {extra}
    for node, j in pairs(cutTees(box, open, stats)) do joints[node] = j end
    extra = box[1]
  end
  for _, e in ipairs(adds) do
    local add, pins, names = e.add, nil, nil
    if add.kind == 'roads' then
      if e.tees and #e.tees > 0 then cutOwn(e.tees) end
      local f = add.feature
      local nodes = f.nodes
      local ja, jb = joints[nodes[1]], joints[nodes[2]]
      -- each end where it joins: at the joint on the road it tees into (that road may have been
      -- drawn again or pulled by a moved junction since), or at the junction where that went
      local pts
      for _, m in ipairs({{ja, e.pins and e.pins.a, true}, {jb, e.pins and e.pins.b, false}}) do
        local joint, pin, atStart = m[1], m[2], m[3]
        local to = joint or (pin and moves and moves[pin] and moves[pin].to)
        if to then
          local cur = pts or f.points
          local p = atStart and cur[1] or cur[#cur]
          local dx, dy = to[1] - p[1], to[2] - p[2]
          if dx * dx + dy * dy > 1e-6 then pts = pulled(cur, atStart, dx, dy) end
        end
      end
      if pts then
        local g = copy(f)
        g.points = pts
        add = {kind = add.kind, feature = g}
      end
      local pa = (ja and ja[3]) or (e.pins and e.pins.a and nodeHeight(out, e.pins.a))
      local pb = (jb and jb[3]) or (e.pins and e.pins.b and nodeHeight(out, e.pins.b))
      pins = {pa, pb}
      -- (a joint that is the end of the road it meets: that end's node, not one of its own)
      names = {ja and ja.node, jb and jb.node}
    end
    local f = M.made(add, z, pins)
    if f then
      if names and f.nodes then f.nodes = {names[1] or f.nodes[1], names[2] or f.nodes[2]} end
      local l = extra[add.kind]
      l[#l + 1] = f
    end
  end
  -- (a tee into a road that comes later in the list: cut now, the joint at that road's height)
  for _, e in ipairs(adds) do
    if e.add.kind == 'roads' and e.tees and #e.tees > 0 then cutOwn(e.tees) end
  end
  out[#out + 1] = extra
  stats.added = (stats.added or 0) + #adds
end

-- The feature an add brings, with its heights: add = {kind, feature (x, y only)}; z(x, y) -> ground;
-- pins: a new road's end heights where it joins a road ({a, b}, either nil).
function M.made(add, z, pins)
  local f = copy(add.feature)
  f.tags = copyTags(add.feature.tags)
  if f.nodes then f.nodes = {f.nodes[1], f.nodes[2]} end
  if f.rings then
    local rings = {}
    for k, ring in ipairs(f.rings) do
      local closed = {}
      for q, p in ipairs(ring) do closed[q] = {p[1], p[2], z(p[1], p[2])} end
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
    if add.kind == 'roads' then
      local zp = pins and {pins[1] or z(f.points[1][1], f.points[1][2]),
        pins[2] or z(f.points[#f.points][1], f.points[#f.points][2])} or nil
      f.points = M.profile(f.points, z, zp, bridged(f.tags))
    else
      local pts = {}
      for k, p in ipairs(f.points) do pts[k] = {p[1], p[2], z(p[1], p[2])} end
      f.points = pts
    end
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
                  if t and matches(z.where, g.tags)
                      and (z.rule or (x >= b[1] and x <= b[3] and y >= b[2] and y <= b[4] and insideXY(x, y, z.ring))) then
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

-- Clear here: a zone with `clear` takes out of the pack's cells the features of those kinds whose
-- middle lies in it (not the player's own new ones: they are drawn on purpose), and leaves an area
-- of kind 'clear' in a cell of its own. The generator keeps its scatter out of that area (trees,
-- grass and stones; with props the lattice things too).
-- props: the street's furniture and poles, not the places a building shows (a shop, a door)
M.CLEAR_PROPS = {
  highway = {street_lamp = true}, power = {pole = true, tower = true, portal = true, catenary_mast = true},
  amenity = {bench = true, waste_basket = true, bicycle_parking = true, recycling = true, waste_disposal = true,
    vending_machine = true, post_box = true, telephone = true, drinking_water = true, shelter = true,
    parcel_locker = true, atm = true, clock = true},
  man_made = {mast = true, utility_pole = true, street_cabinet = true, flagpole = true, pole = true, tower = true,
    water_tap = true, manhole = true},
  leisure = {picnic_table = true, playground = true}, emergency = {fire_hydrant = true},
  barrier = true, advertising = true, telecom = true, playground = true}
local function prop(t)
  for k, v in pairs(M.CLEAR_PROPS) do
    local tv = t[k]
    if tv and (v == true or v[tv]) then return true end
  end
  return false
end
local function clearKind(kind, f)
  local t = f.tags or {}
  if kind == 'buildings' then return 'buildings' end
  if kind == 'points' then
    if f.kind == 'tree' or t.natural == 'tree' then return 'trees' end
    return prop(t) and 'props' or nil
  end
  if kind == 'lines' then
    if t.natural == 'tree_row' or f.kind == 'tree_row' then return 'trees' end
    if t.barrier or f.kind == 'barrier' or f.kind == 'fence' or f.kind == 'wall' or f.kind == 'hedge' then return 'fences' end
  end
end
M.clearKind = clearKind
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  local zones = {}
  for _, e in ipairs(list) do if e.zone and e.clear then zones[#zones + 1] = e end end
  if #zones == 0 then return end
  for n, cell in ipairs(out) do
    if not cell.edits then
      local copyCell
      for _, kind in ipairs({'buildings', 'points', 'lines'}) do
        local src = cell[kind]
        if src and #src > 0 then
          local list2
          for idx, f in ipairs(src) do
            local gone = false
            local what = clearKind(kind, f)
            if what then
              local x, y = centre(f, kind)
              if x then
                for _, z in ipairs(zones) do
                  local b = z.box
                  if z.clear[what] and x >= b[1] and x <= b[3] and y >= b[2] and y <= b[4] and insideXY(x, y, z.ring) then
                    gone = true
                    break
                  end
                end
              end
            end
            if gone and not list2 then
              list2 = {}
              for k = 1, idx - 1 do list2[k] = src[k] end
            elseif list2 and not gone then
              list2[#list2 + 1] = f
            end
            if gone then stats.cleared = (stats.cleared or 0) + 1 end
          end
          if list2 then
            copyCell = copyCell or copy(cell)
            copyCell[kind] = list2
          end
        end
      end
      out[n] = copyCell or cell
    end
  end
  local extra = {roads = {}, junctions = {}, buildings = {}, areas = {}, lines = {}, points = {}, edits = true}
  for _, z in ipairs(zones) do
    if z.clear.trees or z.clear.props then
      local ring = {}
      for k, p in ipairs(z.ring) do ring[k] = {p[1], p[2], 0} end
      if ring[1][1] ~= ring[#ring][1] or ring[1][2] ~= ring[#ring][2] then ring[#ring + 1] = {ring[1][1], ring[1][2], 0} end
      local what = {}
      for k in pairs(z.clear) do what[#what + 1] = k end
      table.sort(what)
      extra.areas[#extra.areas + 1] = {id = 'clear:' .. z.id, kind = 'clear', rings = {ring},
        tags = {['e2r:clear'] = table.concat(what, ';'), ['e2r:edit'] = z.id}}
    end
  end
  if #extra.areas > 0 then out[#out + 1] = extra end
end

-- The options of the zones whose ring holds (x, y) (a tile's middle), later zones over earlier.
-- Own models: a building with e2r:shape leaves the buildings for a point of kind 'shape' at its
-- middle (facing along its longest wall unless e2r:yaw says), a point with one becomes kind
-- 'shape'. Last of the adders: tags from a zone or a hand edit are in by now.
local function longestYaw(ring)
  local best, yaw = -1, 0
  for k = 1, #ring - 1 do
    local a, b = ring[k], ring[k + 1]
    local d = (b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2
    if d > best then best, yaw = d, math.atan2(b[2] - a[2], b[1] - a[1]) end
  end
  return yaw
end
M.longestYaw = longestYaw
M.adders[#M.adders + 1] = function(out, list, rect, stats)
  for n, cell in ipairs(out) do
    local c
    local blds = cell.buildings
    if blds then
      local kept, moved
      for idx, b in ipairs(blds) do
        local shape = b.tags and b.tags['e2r:shape']
        if shape and b.rings and b.rings[1] then
          if not kept then
            kept, moved = {}, {}
            for q = 1, idx - 1 do kept[q] = blds[q] end
          end
          local x, y = centre(b, 'areas')
          local tags = copyTags(b.tags)
          if not tags['e2r:yaw'] then tags['e2r:yaw'] = string.format('%.2f', math.deg(longestYaw(b.rings[1]))) end
          -- (e2rAs: the tool picks the model as the building it stands for, so turning, scaling,
          -- moving and hiding it are edits of that building. Until 13.12 they were edits of a
          -- point 'shape:<id>' that no pack has, and changed nothing.)
          moved[#moved + 1] = {id = 'shape:' .. tostring(b.id), kind = 'shape', tags = tags, pos = {x, y, b.rings[1][1][3] or 0},
            e2rAs = {kind = 'buildings', feature = b}}
        elseif kept then
          kept[#kept + 1] = b
        end
      end
      if kept then
        c = copy(cell)
        c.buildings = kept
        local pts = {}
        for q, p in ipairs(cell.points or {}) do pts[q] = p end
        for _, p in ipairs(moved) do pts[#pts + 1] = p end
        c.points = pts
        stats.models = (stats.models or 0) + #moved
      end
    end
    local pts = (c or cell).points
    if pts then
      local list2
      for idx, p in ipairs(pts) do
        if p.kind ~= 'shape' and p.tags and p.tags['e2r:shape'] and p.pos then
          if not list2 then
            list2 = {}
            for q = 1, idx - 1 do list2[q] = pts[q] end
          end
          local g = copy(p)
          g.kind = 'shape'
          list2[#list2 + 1] = g
        elseif list2 then
          list2[#list2 + 1] = p
        end
      end
      if list2 then
        c = c or copy(cell)
        c.points = list2
      end
    end
    if c then out[n] = c end
  end
end

-- The models a tile's cells carry (points of kind 'shape'), as World Editor items for the
-- generator's own path for them (generator.lua OFFROAD.manual): {id, shape, x, y, height, yaw,
-- scale, radius}. Every copy of one model once; only those whose place is in rect (+ margin).
function M.models(cells, rect)
  local out, seen = {}, {}
  for _, cell in ipairs(cells or {}) do
    for _, p in ipairs(cell.points or {}) do
      local t = p.tags
      if p.kind == 'shape' and t and t['e2r:shape'] and p.pos and not seen[tostring(p.id)] then
        seen[tostring(p.id)] = true
        local x, y = p.pos[1], p.pos[2]
        if not rect or (x >= rect[1] - 50 and x <= rect[3] + 50 and y >= rect[2] - 50 and y <= rect[4] + 50) then
          -- (numbers the engine can take, whatever the tags hold: a pack's own tags are not checked)
          local scale = M.shapeNumber(t, 'e2r:scale', 1)
          out[#out + 1] = {id = 'edit_' .. tostring(p.id):gsub('[^%w]', '_'), shape = t['e2r:shape'], x = x, y = y,
            height = M.shapeNumber(t, 'e2r:height', 0), yaw = math.rad(M.shapeNumber(t, 'e2r:yaw', 0)),
            scale = scale, radius = 2 * scale}
        end
      end
    end
  end
  return out
end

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
-- the extent of a feature: x0, y0, x1, y1 (nil when it has no geometry)
local function boxOf(f)
  local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
  local function take(pts)
    for _, p in ipairs(pts) do
      x0, y0 = math.min(x0, p[1]), math.min(y0, p[2])
      x1, y1 = math.max(x1, p[1]), math.max(y1, p[2])
    end
  end
  if f.points then take(f.points) end
  for _, ring in ipairs(f.rings or NONE) do take(ring) end
  if f.pos then take({f.pos}) end
  if x0 == math.huge then return nil end
  return x0, y0, x1, y1
end
M.boxOf = boxOf
-- An area or a line of the pack is cut at its cell's edge, HALO m outside it (build_country.py
-- CELL, HALO): each cell holds its own parts '<osm id>:<n>'. Its whole OSM id, nil for another id.
M.CLIP = {cell = 1000, halo = 100}
function M.wholeId(kind, f)
  if kind ~= 'areas' and kind ~= 'lines' then return nil end
  return (tostring(f.id):match('^(.-):%d+$'))
end
-- does an edge of box lie on a line the cells are cut along (so the feature goes on past it)
function M.clipped(box)
  local s, h = M.CLIP.cell, M.CLIP.halo
  for _, c in ipairs(box) do
    for _, off in ipairs({h, -h}) do
      local m = (c - off) % s
      if m < .03 or s - m < .03 then return true end
    end
  end
  return false
end
-- The boxes of the cut features among cells: '<kind>|<whole id>' -> {x0, y0, x1, y1} over every
-- part of it there. An edit of the whole feature (its tags, hiding it) takes its box from all the
-- parts, so every tile that holds one gets the edit (editui.lua wholeBox).
local function wholesOf(cells)
  local out = {}
  for _, cell in ipairs(cells or NONE) do
    for _, kind in ipairs({'areas', 'lines'}) do
      for _, f in ipairs(cell[kind] or NONE) do
        local id = M.wholeId(kind, f)
        local x0, y0, x1, y1 = boxOf(f)
        if id and x0 then
          local key = kind .. '|' .. id
          local b = out[key]
          if not b then out[key] = {x0, y0, x1, y1}
          else b[1], b[2], b[3], b[4] = math.min(b[1], x0), math.min(b[2], y0), math.max(b[3], x1), math.max(b[4], y1) end
        end
      end
    end
  end
  return out
end
M.wholesOf = wholesOf
-- the boxes that go with a list pick or within returned (the list itself holds hits only)
local WHOLES = setmetatable({}, {__mode = 'k'})
function M.wholes(hits) return hits and WHOLES[hits] or nil end
-- what the tool is given for feature f of a list: the feature it stands for when it carries one
-- (e2rAs: a road an edit made a path, a model that stands for a building), with the box of its whole
local function hitOf(kind, f, d, wholes)
  local as = f.e2rAs
  local hit = {kind = as and as.kind or kind, feature = as and as.feature or f, distance = d}
  local id = M.wholeId(kind, f)
  if id then hit.whole = wholes[kind .. '|' .. id] end
  return hit
end
-- The features of cells at (x, y) within radius m (a building or an area only when the point lies
-- in it), each once: {{kind, feature, distance}, ...}, nearest first (points before buildings
-- before roads before lines before areas at the same distance). M.wholes(list): wholesOf.
function M.pick(cells, x, y, radius)
  local seen, out = {}, {}
  -- the cell the point lies in first: of two cells' parts with one number, that cell's is the one
  -- its tiles draw (native.lua loads a tile's own cell first)
  local order = {}
  for _, cell in ipairs(cells or {}) do
    local r = cell.terrain and cell.terrain.rect
    if r and x >= r[1] and x < r[3] and y >= r[2] and y < r[4] then table.insert(order, 1, cell)
    else order[#order + 1] = cell end
  end
  local wholes = wholesOf(order)
  WHOLES[out] = wholes
  for _, cell in ipairs(order) do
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
            -- (a model that stands for a building: anywhere in the building's outline)
            local as = f.e2rAs
            if as and as.kind == 'buildings' and as.feature and inside(x, y, as.feature.rings) then d = 0 end
          end
          if d and d <= radius then out[#out + 1] = hitOf(kind, f, d, wholes) end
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

-- The features whose middle lies in rect {x0, y0, x1, y1} (a box selection): {kind, feature},
-- each feature once however many cells hold a copy of it. M.wholes(list): wholesOf.
function M.within(cells, rect)
  local seen, out = {}, {}
  local wholes = wholesOf(cells)
  WHOLES[out] = wholes
  for _, cell in ipairs(cells or {}) do
    for _, kind in ipairs(LISTS) do
      seen[kind] = seen[kind] or {}
      for _, f in ipairs(cell[kind] or {}) do
        local id = tostring(f.id)
        if not seen[kind][id] then
          seen[kind][id] = true
          local x, y = centre(f, kind == 'buildings' and 'areas' or kind)
          if x and x >= rect[1] and x <= rect[3] and y >= rect[2] and y <= rect[4] then
            out[#out + 1] = hitOf(kind, f, 0, wholes)
          end
        end
      end
    end
  end
  return out
end

-- The target (schema form, lat/lon) of a feature of the pack, for an edit of it. toGeo(x, y) ->
-- lat, lon of a frame point. part: one part of an area or a line (its id with its :n), for a new
-- shape; without it the whole OSM id, for its tags and hiding.
function M.targetOf(kind, f, toGeo, part)
  -- a piece a tee cut off a road answers as the road it was cut from (its nodes, its place): an
  -- edit of the piece is an edit of that road of the pack
  local g = kind == 'roads' and f.e2rRoot or f
  local pts = g.points or (g.rings and g.rings[1]) or (g.pos and {g.pos}) or {}
  if #pts == 0 then return nil end
  local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
  for _, p in ipairs(pts) do
    x0, y0 = math.min(x0, p[1]), math.min(y0, p[2])
    x1, y1 = math.max(x1, p[1]), math.max(y1, p[2])
  end
  local cx, cy = centre(g, kind)
  local ends = (kind == 'roads' or kind == 'lines') and #pts >= 2 and {pts[1], pts[#pts]} or nil
  -- drawn again by an edit: its target is where the pack has it, not where it is drawn now (the
  -- next edit is of the same target, and its box still holds the place the feature left)
  local home = f.e2rHome or g.e2rHome
  if home then
    cx, cy = home.at[1], home.at[2]
    x0, y0, x1, y1 = home.box[1], home.box[2], home.box[3], home.box[4]
    ends = home.ends or ends
  end
  local alat, alon = toGeo(cx, cy)
  local la0, lo0 = toGeo(x0, y0)
  local la1, lo1 = toGeo(x1, y1)
  if not (finite(alat) and finite(la0) and finite(la1)) then return nil end
  local t = {kind = kind, at = {alat, alon},
    box = {math.min(la0, la1), math.min(lo0, lo1), math.max(la0, la1), math.max(lo0, lo1)}}
  local nodes = kind == 'roads' and (f.e2rWas or g.nodes)
  if nodes and nodes[1] then
    t.nodes = {tostring(nodes[1]), tostring(nodes[#nodes])}
  end
  local id = tostring(g.id)
  -- an area's or a line's tags: its whole OSM id, every part in every cell (the :n of a cut part differs by cell)
  if (kind == 'areas' or kind == 'lines') and not part then id = id:match('^(.-):%d+$') or id end
  -- a road's number is the pack build's own: its nodes find it, its OSM way when they changed,
  -- and its ends when they are new
  if kind ~= 'roads' or not t.nodes then t.id = #id <= 64 and id or nil end
  local way = kind == 'roads' and g.tags and g.tags.e2r_way
  if way and tostring(way):match('^%d+$') and #tostring(way) <= 20 then t.way = tostring(way) end
  if ends then
    local a1, b1 = toGeo(ends[1][1], ends[1][2])
    local a2, b2 = toGeo(ends[2][1], ends[2][2])
    t.ends = {{a1, b1}, {a2, b2}}
  end
  if not t.id and not t.nodes then return nil end
  return t
end

return M
