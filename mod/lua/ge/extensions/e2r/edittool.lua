-- The editing tool's logic, apart from its window (editor/earthngEdit.lua draws that): which fields
-- the inspector offers for a kind of feature, and the edits a change makes. Pure: tests run it
-- without the game.
local M = {}
local edits = require('ge/extensions/e2r/edits')

-- The inspector's quick fields: {key, label, choices (a list; '' clears the tag)}. A field
-- without choices is free text. Any other tag is edited in the tag list below them.
M.QUICK = {
  buildings = {
    {'building', 'Type', {'yes', 'house', 'detached', 'apartments', 'residential', 'terrace', 'commercial', 'retail',
      'office', 'industrial', 'warehouse', 'garage', 'garages', 'shed', 'church', 'school', 'hospital', 'kiosk', 'hut'}},
    {'building:levels', 'Levels'},
    {'height', 'Height, m'},
    {'roof:shape', 'Roof', {'', 'flat', 'gabled', 'hipped', 'half-hipped', 'pyramidal', 'skillion', 'gambrel',
      'mansard', 'dome', 'onion', 'round'}},
    {'roof:colour', 'Roof colour'},
    {'roof:material', 'Roof material', {'', 'roof_tiles', 'metal', 'tar_paper', 'concrete', 'slate', 'asphalt',
      'copper', 'wood', 'thatch', 'glass'}},
    {'building:material', 'Walls', {'', 'brick', 'plaster', 'concrete', 'panel', 'wood', 'stone', 'glass', 'metal',
      'timber_framing', 'cement_block'}},
    {'building:colour', 'Wall colour'},
    {'name', 'Name'},
    {'shop', 'Shop'},
    {'e2r:style', 'Style', 'styles'},
    {'e2r:seed', 'Variant'},
    {'e2r:shape', 'Own model (.dae)'},
    {'e2r:yaw', 'Model turn, deg'},
    {'e2r:scale', 'Model scale'},
  },
  roads = {
    {'highway', 'Class', {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential',
      'living_street', 'service', 'track', 'footway', 'cycleway', 'path'}},
    {'lanes', 'Lanes'},
    {'width', 'Width, m'},
    {'surface', 'Surface', {'', 'asphalt', 'concrete', 'paving_stones', 'sett', 'cobblestone', 'compacted', 'gravel',
      'fine_gravel', 'unpaved', 'dirt', 'ground', 'grass', 'sand'}},
    {'smoothness', 'Smoothness', {'', 'excellent', 'good', 'intermediate', 'bad', 'very_bad', 'horrible'}},
    {'oneway', 'One way', {'', 'yes', 'no', '-1'}},
    {'sidewalk', 'Sidewalk', {'', 'both', 'left', 'right', 'no', 'separate'}},
    {'lit', 'Lit', {'', 'yes', 'no'}},
    {'maxspeed', 'Speed limit'},
    {'lane_markings', 'Markings', {'', 'yes', 'no'}},
    {'name', 'Name'},
  },
  areas = {
    {'landuse', 'Land use', {'', 'residential', 'commercial', 'retail', 'industrial', 'farmland', 'meadow', 'grass',
      'forest', 'orchard', 'vineyard', 'allotments', 'cemetery', 'construction', 'garages', 'railway'}},
    {'natural', 'Natural', {'', 'wood', 'scrub', 'heath', 'grassland', 'wetland', 'water', 'beach', 'sand',
      'bare_rock', 'scree'}},
    {'leisure', 'Leisure', {'', 'park', 'garden', 'playground', 'pitch', 'sports_centre'}},
    {'leaf_type', 'Leaves', {'', 'broadleaved', 'needleleaved', 'mixed'}},
    {'surface', 'Surface'},
  },
  lines = {
    {'barrier', 'Barrier', {'', 'fence', 'wall', 'hedge', 'guard_rail'}},
    {'fence_type', 'Fence', {'', 'chain_link', 'wood', 'metal', 'concrete', 'brick', 'railing', 'palisade'}},
    {'height', 'Height, m'},
    {'highway', 'Path', {'', 'footway', 'path', 'cycleway', 'track', 'steps', 'pedestrian'}},
    {'surface', 'Surface'},
    {'width', 'Width, m'},
  },
  points = {
    {'natural', 'Natural', {'', 'tree'}},
    {'leaf_type', 'Leaves', {'', 'broadleaved', 'needleleaved'}},
    {'height', 'Height, m'},
    {'amenity', 'Amenity'},
    {'name', 'Name'},
    {'e2r:shape', 'Own model (.dae)'},
    {'e2r:yaw', 'Model turn, deg'},
    {'e2r:scale', 'Model scale'},
    {'e2r:height', 'Model lift, m'},
  },
}

-- The kinds an area may be drawn as (the generator's ground kinds): the inspector's 'Draw as'.
M.AREA_KINDS = {'meadow', 'forest', 'park', 'paved', 'residential', 'water', 'farmland', 'orchard', 'vineyard',
  'scrub', 'heath', 'wetland', 'beach', 'bare_ground', 'bare_rock', 'scree', 'playground', 'parking'}

-- Zone presets (stage 3): what a district looks like, as tags its features take where they name
-- none (and tile knobs where it says so).
M.PRESETS = {
  {id = 'old_town', name = 'Old town: brick, hipped tiled roofs',
    tags = {buildings = {['building:material'] = 'brick', ['roof:shape'] = 'hipped', ['roof:material'] = 'roof_tiles',
      ['building:levels'] = '3'}}},
  {id = 'panel_blocks', name = 'Panel blocks: 9 floors, flat roofs',
    tags = {buildings = {['building:material'] = 'panel', ['roof:shape'] = 'flat', ['building:levels'] = '9'}}},
  {id = 'private_sector', name = 'Private sector: plastered houses, gabled',
    tags = {buildings = {building = 'house', ['building:material'] = 'plaster', ['roof:shape'] = 'gabled',
      ['roof:material'] = 'metal', ['building:levels'] = '1'}}},
  {id = 'wooden_village', name = 'Wooden village',
    tags = {buildings = {building = 'house', ['building:material'] = 'wood', ['roof:shape'] = 'gabled',
      ['building:levels'] = '1'}}},
  {id = 'resort', name = 'Resort town: white, flat roofs',
    tags = {buildings = {['building:material'] = 'plaster', ['building:colour'] = 'white', ['roof:shape'] = 'flat',
      ['building:levels'] = '3'}}},
  {id = 'industrial', name = 'Industrial: metal sheds, flat roofs',
    tags = {buildings = {building = 'industrial', ['building:material'] = 'metal', ['roof:shape'] = 'flat'},
      areas = {landuse = 'industrial'}}},
  {id = 'rough_roads', name = 'Worn roads',
    tags = {roads = {smoothness = 'bad', lane_markings = 'no'}}},
  {id = 'no_trees', name = 'No generated trees (tiles inside)', options = {maxTrees = 0}},
}
-- the zone presets: the built-in ones, then the style packs' (stylepack.lua; native.lua loads them)
M.packPresets = {}
function M.presetList()
  if #M.packPresets == 0 then return M.PRESETS end
  local out = {}
  for _, p in ipairs(M.PRESETS) do out[#out + 1] = p end
  for _, p in ipairs(M.packPresets) do out[#out + 1] = p end
  return out
end

function M.preset(id)
  for _, p in ipairs(M.presetList()) do if p.id == id then return p end end
end

-- The styles of houses there are (houses.lua): the inspector's Style list ('' leaves it to the place).
function M.styleNames()
  local ok, houses = pcall(require, 'ge/extensions/e2r/houses')
  local out = {''}
  if ok and type(houses) == 'table' and type(houses.styles) == 'table' then
    local names = {}
    for k in pairs(houses.styles) do names[#names + 1] = k end
    table.sort(names)
    for _, k in ipairs(names) do out[#out + 1] = k end
  end
  return out
end

-- A zone over ring (frame points {x, y}): toGeo(x, y) -> lat, lon. preset: one of M.PRESETS, or
-- {tags =, options =} of the player's own.
function M.zoneEdit(ring, preset, toGeo, name, force)
  if #ring < 3 then return nil, 'a zone needs three points or more' end
  local area = {}
  for k, p in ipairs(ring) do
    local la, lo = toGeo(p[1], p[2])
    if not la then return nil, 'a point is outside the map' end
    area[k] = {la, lo}
  end
  local e = {id = M.uuid(), op = 'zone', area = area, name = name or preset.name, preset = preset.id,
    force = force or nil}
  if preset.tags then
    e.tags = {}
    for kind, t in pairs(preset.tags) do e.tags[kind] = edits.copyTags(t) end
  end
  if preset.options then e.options = edits.copyTags(preset.options) end
  return e
end

-- the frame points of a drawn ring as lat/lon, or nil and why
local function ringToGeo(ring, toGeo, least)
  if #ring < (least or 3) then return nil, 'draw three points or more' end
  local area = {}
  for k, p in ipairs(ring) do
    local la, lo = toGeo(p[1], p[2])
    if not la then return nil, 'a point is outside the map' end
    area[k] = {la, lo}
  end
  return area
end
M.ringToGeo = ringToGeo

-- Ground (stage 4): the modes of the Ground panel and the kinds a cover draws
M.GROUND_MODES = {{'flat', 'Level to a height'}, {'raise', 'Raise'}, {'lower', 'Lower'}, {'cover', 'Cover with'}}
M.COVER_KINDS = {}
for k in pairs(edits.COVER_KINDS) do M.COVER_KINDS[#M.COVER_KINDS + 1] = k end
table.sort(M.COVER_KINDS)

-- A ground edit from a drawn ring: spec = {mode, level, dz, falloff, kind, roads}. A flat stamp
-- with no level takes the mean height of the clicked points.
function M.groundEdit(ring, spec, toGeo)
  local area, err = ringToGeo(ring, toGeo)
  if not area then return nil, err end
  local e = {id = M.uuid(), op = 'ground', mode = spec.mode, area = area}
  if spec.mode == 'cover' then
    e.kind = spec.kind
  else
    e.falloff = spec.falloff or 10
    if spec.mode == 'flat' then
      local level = spec.level
      if not level then
        local s = 0
        for _, q in ipairs(ring) do s = s + (q[3] or 0) end
        level = s / #ring
      end
      e.level = math.floor(level * 100 + .5) / 100
    else
      e.dz = spec.dz or 1
    end
    if spec.roads == false then e.roads = false end
  end
  local ok, why = edits.check.ground(e)
  if not ok then return nil, why end
  return e
end

M.KIND_NAMES = {roads = 'Road', buildings = 'Building', areas = 'Area', lines = 'Line', points = 'Point'}

local seeded = false
-- a random version-4 uuid (the edits' ids)
function M.uuid()
  if not seeded then
    math.randomseed(math.floor((os.time() % 100000) * 1000 + (os.clock() * 1e6) % 1000))
    seeded = true
  end
  local hex = '0123456789abcdef'
  local out = {}
  for n = 1, 36 do
    if n == 9 or n == 14 or n == 19 or n == 24 then out[n] = '-'
    elseif n == 15 then out[n] = '4'
    elseif n == 20 then local r = math.random(9, 12); out[n] = hex:sub(r, r)
    else local r = math.random(1, 16); out[n] = hex:sub(r, r) end
  end
  return table.concat(out)
end

-- The change from tags `was` to tags `now`: set (new or changed values) and unset (keys gone); an
-- empty value counts as gone. nil, nil when nothing changed.
function M.diff(was, now)
  local set, unset = {}, {}
  local any = false
  for k, v in pairs(now or {}) do
    if v ~= '' and was[k] ~= v then set[k] = v; any = true end
  end
  for k in pairs(was or {}) do
    local v = now[k]
    if v == nil or v == '' then unset[#unset + 1] = k; any = true end
  end
  if not any then return nil, nil end
  table.sort(unset)
  return next(set) and set or nil, #unset > 0 and unset or nil
end

-- does edit e (schema form) change the feature t (a schema target) points at
local function sameTarget(a, b)
  if a.kind ~= b.kind then return false end
  if a.nodes and b.nodes then
    return (a.nodes[1] == b.nodes[1] and a.nodes[2] == b.nodes[2]) or (a.nodes[1] == b.nodes[2] and a.nodes[2] == b.nodes[1])
  end
  return a.id ~= nil and a.id == b.id
end
M.sameTarget = sameTarget

-- The edits of a layer's document that point at target, in order.
function M.editsOf(doc, target)
  local out = {}
  for _, e in ipairs(doc and doc.edits or {}) do
    if e.target and sameTarget(e.target, target) then out[#out + 1] = e end
  end
  return out
end

-- A tag edit of the feature: `shown` are the tags the inspector started from (the pack's with the
-- edits applied), `now` what the player made of them. One tag edit per feature in a layer: an
-- existing one takes the change on top of its own. Returns the edit to put (nil when nothing
-- changes) and the edit it replaces (nil when it is new).
function M.tagEdit(doc, kind, feature, now, toGeo, drawAs)
  local target = edits.targetOf(kind, feature, toGeo)
  if not target then return nil, nil, 'this feature cannot be edited' end
  local set, unset = M.diff(feature.tags or {}, now)
  if drawAs == feature.kind then drawAs = nil end
  local old
  for _, e in ipairs(M.editsOf(doc, target)) do if e.op == 'tag' then old = e end end
  if not set and not unset and not drawAs then return nil, old end
  local e = {id = old and old.id or M.uuid(), op = 'tag', target = target}
  local s, u = {}, {}
  for k, v in pairs(old and old.set or {}) do s[k] = v end
  for _, k in ipairs(old and old.unset or {}) do u[k] = true end
  for k, v in pairs(set or {}) do s[k] = v; u[k] = nil end
  for _, k in ipairs(unset or {}) do s[k] = nil; u[k] = true end
  if next(s) then e.set = s end
  local ul = {}
  for k in pairs(u) do ul[#ul + 1] = k end
  table.sort(ul)
  if #ul > 0 then e.unset = ul end
  e.kind = drawAs or (old and old.kind) or nil
  if not e.set and not e.unset and not e.kind then return nil, old end
  return e, old
end

-- The edit that made a feature of the player's own (a new feature, a ground cover): its tags
-- carry the edit's id. nil for a feature of the pack.
function M.ownEdit(doc, feature)
  local id = feature and feature.tags and feature.tags['e2r:edit']
  if not id then return nil end
  for _, e in ipairs(doc and doc.edits or {}) do
    if e.id == id and (e.op == 'add' or e.op == 'ground') then return e end
  end
end

local function deepCopy(v)
  if type(v) ~= 'table' then return v end
  local out = {}
  for k, x in pairs(v) do out[k] = deepCopy(x) end
  return out
end
M.deepCopy = deepCopy

-- A feature of the player's own retagged: its add edit again with the new tags (and kind).
function M.ownTagEdit(own, now, drawAs)
  local e = deepCopy(own)
  local tags = {}
  for k, v in pairs(now or {}) do if k ~= 'e2r:edit' and v ~= '' then tags[k] = v end end
  if e.op == 'ground' then
    e.tags = next(tags) and tags or nil
    if drawAs and edits.COVER_KINDS[drawAs] then e.kind = drawAs end
  else
    if not next(tags) then return nil, 'a new feature needs tags' end
    e.tags = tags
    if drawAs then e.fkind = drawAs end
  end
  local ok, why = edits.check[e.op](e)
  if not ok then return nil, why end
  return e
end

function M.hideEdit(doc, kind, feature, toGeo)
  local target = edits.targetOf(kind, feature, toGeo)
  if not target then return nil, 'this feature cannot be edited' end
  for _, e in ipairs(M.editsOf(doc, target)) do if e.op == 'hide' then return nil, 'already hidden' end end
  return {id = M.uuid(), op = 'hide', target = target}
end

-- ---------------------------------------------------------------------------------------------
-- Geometry (stage 5): what the Draw mode draws and the edits a drawing or a move makes

-- {id, label, kind (list), geom, tags, fkind}: each choice of the Draw panel
M.DRAW = {
  {'building', 'Building', 'buildings', 'ring', {building = 'yes'}},
  {'house', 'House', 'buildings', 'ring', {building = 'house', ['building:levels'] = '1', ['roof:shape'] = 'gabled'}},
  {'garage', 'Garage', 'buildings', 'ring', {building = 'garage', ['building:levels'] = '1'}},
  {'shed', 'Shed', 'buildings', 'ring', {building = 'shed', ['building:levels'] = '1'}},
  {'lawn', 'Lawn', 'areas', 'ring', {landuse = 'grass'}},
  {'wood', 'Wood', 'areas', 'ring', {landuse = 'forest'}},
  {'park', 'Park', 'areas', 'ring', {leisure = 'park'}},
  {'paving', 'Paved square', 'areas', 'ring', {place = 'square'}},
  {'parking', 'Parking', 'areas', 'ring', {amenity = 'parking'}},
  {'water', 'Pond', 'areas', 'ring', {natural = 'water'}},
  {'field', 'Field', 'areas', 'ring', {landuse = 'farmland'}},
  {'fence', 'Fence', 'lines', 'line', {barrier = 'fence'}},
  {'wall', 'Wall', 'lines', 'line', {barrier = 'wall'}},
  {'path', 'Footpath', 'lines', 'line', {highway = 'footway'}},
  {'treerow', 'Row of trees', 'lines', 'line', {natural = 'tree_row'}},
  {'tree', 'Tree', 'points', 'pos', {natural = 'tree'}},
  {'lamp', 'Street lamp', 'points', 'pos', {highway = 'street_lamp'}, 'lamp'},
  {'bench', 'Bench', 'points', 'pos', {amenity = 'bench'}, 'bench'},
  {'basket', 'Waste basket', 'points', 'pos', {amenity = 'waste_basket'}, 'waste_basket'},
  {'model', 'Own model', 'points', 'pos', {}},
  {'residential', 'Street', 'roads', 'line', {highway = 'residential'}},
  {'service', 'Driveway', 'roads', 'line', {highway = 'service'}},
  {'track', 'Dirt track', 'roads', 'line', {highway = 'track', surface = 'dirt'}},
  {'tertiary', 'Local road', 'roads', 'line', {highway = 'tertiary'}},
  {'secondary', 'Main road', 'roads', 'line', {highway = 'secondary'}},
}
M.SNAP = {node = 8, tee = 6}
-- the middle of a feature (where a Move takes it from)
function M.middle(kind, f) return edits.centre(f, kind) end   -- metres: a new road's end joins a road's end node, or its middle

local function draws(id)
  for _, d in ipairs(M.DRAW) do if d[1] == id then return d end end
end
M.draws = draws

-- Where a new road's end at (x, y) joins the roads near it (hits: edits.pick's list): {x, y, z,
-- node} at a road's end node, {x, y, z, tee = {nodes}} on a road's middle, or nil.
function M.snapRoad(hits, x, y)
  local best, bd = nil, math.huge
  for _, h in ipairs(hits or {}) do
    local f = h.feature
    if h.kind == 'roads' and f.points and #f.points >= 2 and f.nodes and f.nodes[1] then
      local pts = f.points
      for e = 1, 2 do
        local q = e == 1 and pts[1] or pts[#pts]
        local d = math.sqrt((q[1] - x) ^ 2 + (q[2] - y) ^ 2)
        if d <= M.SNAP.node and d < bd then
          best, bd = {q[1], q[2], q[3], node = tostring(e == 1 and f.nodes[1] or f.nodes[#f.nodes])}, d
        end
      end
      if not best then
        local k, p, d = edits.nearestOn(pts, x, y)
        if k and d <= M.SNAP.tee and d < bd then
          best, bd = {p[1], p[2], p[3], tee = {tostring(f.nodes[1]), tostring(f.nodes[#f.nodes])}}, d
        end
      end
    end
  end
  return best
end

-- A new feature from what the Draw mode drew: d = an entry of M.DRAW, pts = {{x, y, z, node?,
-- tee?}, ...} (a road's ends may carry a snap), extra = more tags (the panel's levels).
function M.addEdit(d, pts, toGeo, extra)
  local kind, geom = d[3], d[4]
  local tags = {}
  for k, v in pairs(d[5]) do tags[k] = v end
  for k, v in pairs(extra or {}) do if v ~= '' then tags[k] = v end end
  local e = {id = M.uuid(), op = 'add', kind = kind, tags = tags, fkind = d[6]}
  if geom == 'pos' then
    if #pts < 1 then return nil, 'click where it stands' end
    local la, lo = toGeo(pts[1][1], pts[1][2])
    if not la then return nil, 'the point is outside the map' end
    e.pos = {la, lo}
  else
    local area, err = M.ringToGeo(pts, toGeo, geom == 'ring' and 3 or 2)
    if not area then return nil, geom == 'ring' and err or 'draw two points or more' end
    e[geom] = area
  end
  if kind == 'roads' then
    for n, q in ipairs({pts[1], pts[#pts]}) do
      local which = n == 1 and 'a' or 'b'
      if q.node then
        e.ends = e.ends or {}
        e.ends[which] = q.node
      elseif q.tee then
        e.tees = e.tees or {}
        e.tees[#e.tees + 1] = {nodes = {q.tee[1], q.tee[2]}, at = {toGeo(q[1], q[2])}, ['end'] = which}
      end
    end
  end
  local ok, why = edits.check.add(e)
  if not ok then return nil, why end
  return e
end

-- A feature drawn again (pts in the frame): a shape edit, one per feature in a layer (an existing
-- one is replaced), or for a feature of the player's own its add edit with the new geometry.
-- Returns the edit to put and the one it replaces.
function M.shapeEdit(doc, kind, feature, pts, toGeo)
  local geom = edits.GEOM_OF[kind]
  local function geo()
    if geom == 'pos' then
      local la, lo = toGeo(pts[1][1], pts[1][2])
      if not la then return nil, 'the point is outside the map' end
      return {la, lo}
    end
    return M.ringToGeo(pts, toGeo, geom == 'ring' and 3 or 2)
  end
  local g, err = geo()
  if not g then return nil, nil, err end
  local own = M.ownEdit(doc, feature)
  if own then
    if own.op ~= 'add' then return nil, nil, 'redraw a ground patch by drawing it again' end
    local e = deepCopy(own)
    e.ring, e.line, e.pos = nil, nil, nil
    e[geom] = g
    if kind == 'roads' then e.ends, e.tees = nil, nil end
    local ok, why = edits.check.add(e)
    if not ok then return nil, nil, why end
    return e, own
  end
  local target = edits.targetOf(kind, feature, toGeo)
  if not target then return nil, nil, 'this feature cannot be edited' end
  local old
  for _, e in ipairs(M.editsOf(doc, target)) do if e.op == 'shape' then old = e end end
  local e = {id = old and old.id or M.uuid(), op = 'shape', target = target}
  e[geom] = g
  local ok, why = edits.check.shape(e)
  if not ok then return nil, nil, why end
  return e, old
end

-- The geometry of a feature moved by (dx, dy): frame points for shapeEdit. A road cannot move
-- (it keeps its ends): redraw it.
function M.moved(kind, feature, dx, dy)
  if kind == 'roads' then return nil, 'a road keeps its junctions: redraw its line instead' end
  local src = feature.pos and {feature.pos} or feature.points or (feature.rings and feature.rings[1])
  if not src then return nil, 'nothing to move' end
  local out = {}
  for k, q in ipairs(src) do out[k] = {q[1] + dx, q[2] + dy, q[3]} end
  -- a closed ring once: the edit closes it again
  if #out > 3 and kind ~= 'lines' and out[1][1] == out[#out][1] and out[1][2] == out[#out][2] then out[#out] = nil end
  return out
end

-- The changes that undo `put` (an edit written in place of `old`, nil when it was new): for the
-- editor's history.
function M.undoOf(put, old)
  if old then return {put = {old}} end
  return {remove = {put.id}}
end

-- The edits of the document whose target or place lies within r metres of (x, y), for the
-- window's "Edits here" list: project(lat, lon) -> x, y.
function M.near(doc, x, y, r, project)
  local out = {}
  for _, e in ipairs(doc and doc.edits or {}) do
    local at = e.target and e.target.at or e.at or e.pos
    local pts = not at and (e.area or e.ring or e.line)
    if pts and pts[1] then
      local sl, so = 0, 0
      for _, q in ipairs(pts) do sl, so = sl + q[1], so + q[2] end
      at = {sl / #pts, so / #pts}
    end
    if at then
      local ok, ex, ey = pcall(project, at[1], at[2])
      if ok and ex and (ex - x) ^ 2 + (ey - y) ^ 2 <= r * r then out[#out + 1] = e end
    end
  end
  return out
end

-- A short line naming an edit, for the lists.
function M.describe(e)
  local what = e.target and (M.KIND_NAMES[e.target.kind] or e.target.kind) or (M.KIND_NAMES[e.kind] or e.kind or '')
  if e.op == 'hide' then return 'Hide ' .. what:lower() end
  if e.op == 'tag' then
    local parts = {}
    for k, v in pairs(e.set or {}) do parts[#parts + 1] = k .. '=' .. v end
    for _, k in ipairs(e.unset or {}) do parts[#parts + 1] = '-' .. k end
    table.sort(parts)
    if e.kind then table.insert(parts, 1, 'as ' .. e.kind) end
    local text = table.concat(parts, ', ')
    if #text > 60 then text = text:sub(1, 57) .. '...' end
    return what .. ': ' .. text
  end
  if e.op == 'zone' then return 'Zone: ' .. tostring(e.name or e.preset or '') end
  if e.op == 'shape' then return what .. ': drawn again' end
  if e.op == 'add' then
    local label = M.KIND_NAMES[e.kind] or e.kind
    for _, d in ipairs(M.DRAW) do
      local same = d[3] == e.kind
      for k, v in pairs(d[5]) do if k ~= 'building:levels' and k ~= 'roof:shape' and k ~= 'surface' and e.tags[k] ~= v then same = false end end
      if same then label = d[2]; break end
    end
    return 'New ' .. label:lower()
  end
  if e.op == 'ground' then
    if e.mode == 'cover' then return 'Ground: cover with ' .. tostring(e.kind) end
    if e.mode == 'flat' then return string.format('Ground: level to %.1f m', e.level or 0) end
    return string.format('Ground: %s %.1f m', e.mode, e.dz or 0)
  end
  return (e.op or '?') .. ' ' .. what:lower()
end

-- The outline of a feature to draw over the world: a list of polylines of {x, y, z} (z lifted a
-- little over the feature's own).
function M.outline(kind, f, lift)
  lift = lift or .4
  local function lifted(pts)
    local out = {}
    for k, p in ipairs(pts) do out[k] = {p[1], p[2], (p[3] or 0) + lift} end
    return out
  end
  if kind == 'points' and f.pos then
    local p, r = f.pos, 1.5
    local ring = {}
    for k = 0, 12 do
      local a = k / 12 * 2 * math.pi
      ring[#ring + 1] = {p[1] + math.cos(a) * r, p[2] + math.sin(a) * r, (p[3] or 0) + lift}
    end
    return {ring}
  end
  if f.rings then
    local out = {}
    for _, ring in ipairs(f.rings) do out[#out + 1] = lifted(ring) end
    if kind == 'buildings' and f.rings[1] and f.height then
      -- the roof line too
      local top = {}
      for k, p in ipairs(f.rings[1]) do top[k] = {p[1], p[2], (p[3] or 0) + f.height} end
      out[#out + 1] = top
    end
    return out
  end
  if f.points then
    if kind == 'roads' and #f.points >= 2 then
      -- both edges of the carriageway
      local w = (f.width or 4) / 2
      local left, right = {}, {}
      local n = #f.points
      for k = 1, n do
        local a, b = f.points[math.max(1, k - 1)], f.points[math.min(n, k + 1)]
        local dx, dy = b[1] - a[1], b[2] - a[2]
        local l = math.sqrt(dx * dx + dy * dy)
        if l < 1e-6 then l = 1 end
        local nx, ny = -dy / l * w, dx / l * w
        local p = f.points[k]
        left[k] = {p[1] + nx, p[2] + ny, (p[3] or 0) + lift}
        right[k] = {p[1] - nx, p[2] - ny, (p[3] or 0) + lift}
      end
      return {left, right}
    end
    return {lifted(f.points)}
  end
  return {}
end

return M
