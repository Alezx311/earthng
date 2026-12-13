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
    {'bridge', 'Bridge', {'', 'yes', 'viaduct'}},
    {'e2r:z', 'Deck over the ground, m'},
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
-- 'key=value' words (a space or a line between them; '*' any value, '!' none) as a where table
function M.whereOf(text)
  local out, n = {}, 0
  for word in tostring(text or ''):gmatch('[^%s,;]+') do
    local k, v = word:match('^([^=]+)=(.*)$')
    if not k then k, v = word, '*' end
    if v == '' then v = '!' end
    out[k], n = v, n + 1
  end
  return n > 0 and out or nil
end

-- The rules for the whole map a preset's tags make (one per kind), with where; nil and why
function M.ruleEdits(preset, where, force)
  if not where then return nil, 'a rule needs a filter: which features it is for' end
  local out = {}
  for kind, t in pairs(preset.tags or {}) do
    local e = {id = M.uuid(), op = 'rule', kind = kind, where = edits.copyTags(where), tags = edits.copyTags(t),
      name = preset.name, force = force or nil}
    local ok, why = edits.check.rule(e)
    if not ok then return nil, why end
    out[#out + 1] = e
  end
  if #out == 0 then return nil, 'this preset sets no tags' end
  return out
end

function M.zoneEdit(ring, preset, toGeo, name, force, where)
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
  if where and e.tags then e.where = edits.copyTags(where) end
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
-- Grade a road: an even slope along the line a -> b ({x, y}), levels {za, zb} at its ends, width
-- metres of flat ground across it, falloff metres of soft edge past that
function M.gradeEdit(a, b, levels, width, falloff, toGeo, roads)
  if not (a and b) then return nil, 'click both ends' end
  if (a[1] - b[1]) ^ 2 + (a[2] - b[2]) ^ 2 < 4 then return nil, 'the ends are too close' end
  if not (levels and tonumber(levels[1]) and tonumber(levels[2])) then return nil, 'give both heights' end
  local la, lo = toGeo(a[1], a[2])
  local lb, lob = toGeo(b[1], b[2])
  if not (la and lb) then return nil, 'a point is outside the map' end
  local e = {id = M.uuid(), op = 'ground', mode = 'grade', line = {{la, lo}, {lb, lob}},
    levels = {tonumber(levels[1]), tonumber(levels[2])}, width = math.max(1, math.min(60, width or 8)),
    falloff = math.max(0, math.min(100, falloff or 6))}
  if roads == false then e.roads = false end
  local ok, err = edits.check.ground(e)
  if not ok then return nil, err end
  return e
end

-- Clear here: a zone that takes out trees, props, fences or buildings (kinds: a list of edits.CLEAR)
M.CLEAR_KINDS = {{'trees', 'Trees, bushes, grass'}, {'props', 'Props and poles'}, {'fences', 'Fences'},
  {'buildings', 'Buildings'}}
function M.clearEdit(ring, kinds, toGeo)
  local area, err = ringToGeo(ring, toGeo)
  if not area then return nil, err end
  local list = {}
  for _, k in ipairs(M.CLEAR_KINDS) do if kinds[k[1]] then list[#list + 1] = k[1] end end
  if #list == 0 then return nil, 'choose what to clear' end
  return {id = M.uuid(), op = 'zone', area = area, name = 'Clear', clear = list}
end

-- The mouse wheel with Shift or Ctrl on the chosen feature: the tags it changes (a copy), or nil.
-- A road: Shift its width by half a metre, Ctrl its class along QUICK's list. A building: Shift
-- its levels, Ctrl its roof along QUICK's list.
local function step(list, now, by)
  local at = 1
  for k, v in ipairs(list) do if v == now then at = k end end
  return list[math.max(1, math.min(#list, at + by))]
end
local function choicesOf(kind, key)
  for _, q in ipairs(M.QUICK[kind] or {}) do
    if q[1] == key and type(q[3]) == 'table' then
      local out = {}
      for _, v in ipairs(q[3]) do if v ~= '' then out[#out + 1] = v end end
      return out
    end
  end
  return {}
end
function M.wheeled(kind, f, tags, by, shift, ctrl)
  by = by > 0 and 1 or -1
  local t = edits.copyTags(tags or f.tags or {})
  if kind == 'roads' then
    if shift then
      local w = tonumber(t.width) or f.width or 6
      t.width = string.format('%g', math.max(1, math.min(60, math.floor((w + .5 * by) * 2 + .5) / 2)))
    elseif ctrl then
      -- (the list runs from the largest class down: the wheel up makes the road larger)
      t.highway = step(choicesOf('roads', 'highway'), t.highway, -by)
    else return nil end
  elseif kind == 'buildings' then
    if shift then
      t['building:levels'] = M.levelsBy(t, f.height, by)
    elseif ctrl then
      t['roof:shape'] = step(choicesOf('buildings', 'roof:shape'), t['roof:shape'] or 'flat', by)
    else return nil end
  else
    return nil
  end
  return t
end

-- The place in the OpenStreetMap editor (iD) at zoom 19: the map's own error is fixed there
function M.osmUrl(lat, lon, zoom)
  return string.format('https://www.openstreetmap.org/edit?editor=id#map=%d/%.6f/%.6f', zoom or 19, lat, lon)
end

M.GROUND_FINE = 40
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
    -- A patch narrower than GROUND_FINE m is smaller than the cells of the open land's 25 m lattice:
    -- levelled to 27.2 m, a 30 m yard stood at 26.7 m in its middle (in game, 13.12). Unless the
    -- player chose (spec.fine true or false), such a patch takes the fine lattice by itself.
    local fine = spec.fine
    if fine == nil then
      local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
      for _, q in ipairs(ring) do
        x0, y0, x1, y1 = math.min(x0, q[1]), math.min(y0, q[2]), math.max(x1, q[1]), math.max(y1, q[2])
      end
      fine = math.min(x1 - x0, y1 - y0) < M.GROUND_FINE
    end
    if fine then e.fine = true end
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
  if a.id == nil or a.id ~= b.id then return false end
  -- a part of an area or a line ('700:0'): each cell numbers its own, so the same number a cell
  -- away is another part; its place tells them apart (edits.lua byId)
  if (a.kind == 'areas' or a.kind == 'lines') and a.id:find(':', 1, true) and a.at and b.at then
    return edits.metres2(a.at, b.at) <= edits.MATCH.near ^ 2
  end
  return true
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
  -- (a track is a line, as the pack keeps them: the generator draws highway=track as a ribbon to
  -- drive. Until 13.12 this entry wrote a road, which edits.check.add refused: "not saved".)
  {'track', 'Dirt track', 'lines', 'line', {highway = 'track', surface = 'dirt'}},
  {'tertiary', 'Local road', 'roads', 'line', {highway = 'tertiary'}},
  {'secondary', 'Main road', 'roads', 'line', {highway = 'secondary'}},
  -- a new road as a bridge or a tunnel: the generator lifts the deck (e2r:z over the ground in
  -- its middle, held to the grade of its ends) or sinks it under the ground
  {'bridge', 'Bridge', 'roads', 'line', {highway = 'residential', bridge = 'yes', layer = '1', ['e2r:z'] = '6'}},
  {'tunnel', 'Tunnel', 'roads', 'line', {highway = 'residential', tunnel = 'yes', layer = '-1'}},
  -- water drawn as a line: a water area of its width along it (band, m)
  {'river', 'River', 'areas', 'line', {natural = 'water', water = 'river'}, band = 24},
  {'stream', 'Stream', 'areas', 'line', {natural = 'water', water = 'stream'}, band = 4},
  {'canal', 'Canal', 'areas', 'line', {natural = 'water', water = 'canal'}, band = 12},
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
          -- (a piece another tee cut answers to the nodes of the road it was cut from: a tee names
          -- that road, its place the piece. Until 13.12 it named the piece's own nodes, which no
          -- road has when the tiles are built: the second driveway off one street never joined.)
          local n = f.e2rWas or f.nodes
          best, bd = {p[1], p[2], p[3], tee = {tostring(n[1]), tostring(n[#n])}}, d
        end
      end
    end
  end
  return best
end

-- A new feature from what the Draw mode drew: d = an entry of M.DRAW, pts = {{x, y, z, node?,
-- tee?}, ...} (a road's ends may carry a snap), extra = more tags (the panel's levels).
-- The outline of a band `width` m wide along the points (frame metres): the left side forward, the
-- right side back; the corners mitred, at most 2 x the half width out.
function M.band(pts, width)
  local n = #pts
  if n < 2 then return nil end
  local h = width / 2
  local left, right = {}, {}
  for k = 1, n do
    local a, b = pts[math.max(1, k - 1)], pts[math.min(n, k + 1)]
    local dx, dy = b[1] - a[1], b[2] - a[2]
    local l = math.sqrt(dx * dx + dy * dy)
    if l < 1e-6 then return nil end
    local nx, ny = -dy / l, dx / l
    -- a mitre: the offset grows as the turn sharpens (1 / cos of half the turn)
    local scale = 1
    if k > 1 and k < n then
      local ax, ay = pts[k][1] - pts[k - 1][1], pts[k][2] - pts[k - 1][2]
      local la = math.sqrt(ax * ax + ay * ay)
      if la > 1e-6 then
        local c = (-ay / la) * nx + (ax / la) * ny
        scale = c > .5 and 1 / c or 2
      end
    end
    local p = pts[k]
    left[k] = {p[1] + nx * h * scale, p[2] + ny * h * scale, p[3]}
    right[n - k + 1] = {p[1] - nx * h * scale, p[2] - ny * h * scale, p[3]}
  end
  for _, q in ipairs(right) do left[#left + 1] = q end
  return left
end

-- --- object sets (edits.checkSet) ----------------------------------------------------------------

-- A set of the features drawn in this layer among hits (a hit: {kind, feature}): their edits'
-- shapes in metres from their common middle. project(lat, lon) -> x, y. The set, how many were
-- left out (not drawn by the player); nil and why when none is.
function M.makeSet(doc, hits, name, project)
  local items, skipped, sx, sy, n = {}, 0, 0, 0, 0
  local seen = {}
  for _, h in ipairs(hits or {}) do
    local own = M.ownEdit(doc, h.feature)
    if own and own.op == 'add' and not seen[own.id] then
      seen[own.id] = true
      local geo = own.ring or own.line or (own.pos and {own.pos})
      local pts = {}
      for k, q in ipairs(geo) do
        local x, y = project(q[1], q[2])
        pts[k] = {x, y}
        sx, sy, n = sx + x, sy + y, n + 1
      end
      local tags = {}
      for k, v in pairs(own.tags) do if k ~= 'e2r:edit' then tags[k] = v end end
      items[#items + 1] = {kind = own.kind, tags = tags, fkind = own.fkind, pts = pts}
    else
      skipped = skipped + 1
    end
  end
  if #items == 0 then return nil, 'select features you drew to keep them as a set' end
  local cx, cy = sx / n, sy / n
  for _, it in ipairs(items) do
    for _, q in ipairs(it.pts) do
      q[1] = math.floor((q[1] - cx) * 100 + .5) / 100
      q[2] = math.floor((q[2] - cy) * 100 + .5) / 100
    end
  end
  local set, why = edits.checkSet({name = name, items = items})
  if not set then return nil, why end
  return set, skipped
end

-- The set placed with its middle at x, y, turned yaw degrees anticlockwise: one add edit per item
-- (fresh ids; a model's e2r:yaw turned along). The edits, or nil and why.
function M.placeSet(set, x, y, yaw, toGeo)
  local ok, why = edits.checkSet(set)
  if not ok then return nil, why end
  local a = math.rad(yaw or 0)
  local c, s = math.cos(a), math.sin(a)
  local out = {}
  for _, it in ipairs(ok.items) do
    local geo = {}
    for k, q in ipairs(it.pts) do
      local la, lo = toGeo(x + q[1] * c - q[2] * s, y + q[1] * s + q[2] * c)
      if not la then return nil, 'a point is outside the map' end
      geo[k] = {la, lo}
    end
    local tags = deepCopy(it.tags)
    if yaw and yaw ~= 0 and tonumber(tags['e2r:yaw']) then
      tags['e2r:yaw'] = tostring(math.floor(((tonumber(tags['e2r:yaw']) + yaw) % 360) * 10 + .5) / 10)
    end
    local e = {id = M.uuid(), op = 'add', kind = it.kind, tags = tags, fkind = it.fkind}
    local geom = edits.GEOM_OF[it.kind]
    if geom == 'pos' then e.pos = geo[1] else e[geom] = geo end
    local fine, err = edits.check.add(e)
    if not fine then return nil, err end
    out[#out + 1] = e
  end
  return out
end

function M.addEdit(d, pts, toGeo, extra)
  local kind, geom = d[3], d[4]
  if d.band then
    local ring = M.band(pts, tonumber(extra and extra.band) or d.band)
    if not ring then return nil, 'draw two points or more' end
    pts, geom = ring, 'ring'
    if extra then
      local rest = {}
      for k, v in pairs(extra) do if k ~= 'band' then rest[k] = v end end
      extra = rest
    end
  end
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
  if type(pts) ~= 'table' or #pts == 0 then
    return nil, nil, geom == 'pos' and 'click where it stands' or 'draw its new shape first'
  end
  -- a piece a tee cut off a road: the edit is of the whole road, the piece's new points in their
  -- place along it. (Until 13.12 the piece's points became the whole road: the rest of it went.)
  local root = kind == 'roads' and feature.e2rRoot
  local snaps = {pts[1], pts[#pts]}
  if root and root.points and feature.points then
    -- (the piece's end is the road's end only where the piece begins or ends the road)
    local fp, rp = feature.points, root.points
    if (fp[1][1] - rp[1][1]) ^ 2 + (fp[1][2] - rp[1][2]) ^ 2 > 1e-6 then snaps[1] = nil end
    if (fp[#fp][1] - rp[#rp][1]) ^ 2 + (fp[#fp][2] - rp[#rp][2]) ^ 2 > 1e-6 then snaps[2] = nil end
    pts = M.spliced(rp, fp, pts)
  end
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
    -- (a road the player drew as a track or made a footway is a line of points too)
    e[edits.GEOM_OF[own.kind] or geom] = g
    if own.kind == 'roads' and own.line then
      -- An end that stays where it was keeps what it joins (a junction, a tee into a road); an end
      -- drawn elsewhere joins what is there (the snap its point carries: M.snapRoad) or nothing.
      -- (Until 13.12 any new shape, a point moved in the middle too, cut the road off both.)
      local keptEnds, keptTees = {}, {}
      for n, which in ipairs({'a', 'b'}) do
        local was = n == 1 and own.line[1] or own.line[#own.line]
        local now = n == 1 and g[1] or g[#g]
        local q = snaps[n]
        if q and (q.node or q.tee) then
          if q.node then keptEnds[which] = q.node
          else keptTees[#keptTees + 1] = {nodes = {q.tee[1], q.tee[2]}, at = {toGeo(q[1], q[2])}, ['end'] = which} end
        elseif edits.metres2(was, now) <= M.END_SAME ^ 2 then
          keptEnds[which] = own.ends and own.ends[which] or nil
          for _, t in ipairs(own.tees or {}) do
            if t['end'] == which then keptTees[#keptTees + 1] = deepCopy(t) end
          end
        end
      end
      e.ends = next(keptEnds) and keptEnds or nil
      e.tees = #keptTees > 0 and keptTees or nil
    end
    local ok, why = edits.check.add(e)
    if not ok then return nil, nil, why end
    return e, own
  end
  -- (an area or a line: the part that was clicked, with its number: edits.lua prepTarget)
  local target = edits.targetOf(kind, feature, toGeo, true)
  if not target then return nil, nil, 'this feature cannot be edited' end
  local old
  for _, e in ipairs(M.editsOf(doc, target)) do if e.op == 'shape' then old = e end end
  local e = {id = old and old.id or M.uuid(), op = 'shape', target = target}
  e[geom] = g
  local ok, why = edits.check.shape(e)
  if not ok then return nil, nil, why end
  return e, old
end

M.END_SAME = .5   -- metres: an end of a drawn road no further than this from where it was has not moved
-- The points of a road with those of one piece of it (old) replaced by now: root, old and now are
-- frame points; old lies along root (a piece a tee cut: edits.lua cutTees).
function M.spliced(root, old, now)
  local n = #root
  local ka = edits.nearestOn(root, old[1][1], old[1][2]) or 1
  local kb = edits.nearestOn(root, old[#old][1], old[#old][2]) or (n - 1)
  local function same(p, q) return (p[1] - q[1]) ^ 2 + (p[2] - q[2]) ^ 2 < 1e-6 end
  local out = {}
  for k = 1, math.min(ka, n) do
    if not same(root[k], old[1]) then out[#out + 1] = {root[k][1], root[k][2], root[k][3]} end
  end
  for _, p in ipairs(now) do out[#out + 1] = {p[1], p[2], p[3]} end
  for k = math.max(kb + 1, 1), n do
    if not same(root[k], old[#old]) then out[#out + 1] = {root[k][1], root[k][2], root[k][3]} end
  end
  return out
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
-- A brush's strokes by the box of their grid, and a rule (it has no place: it is for the whole
-- map) always: until 13.12 neither was in the list, so neither could be taken away in the tool.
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
    if e.op == 'rule' then
      out[#out + 1] = e
    elseif e.op == 'ground' and e.mode == 'raster' and type(e.origin) == 'table' then
      local ok, x0, y0 = pcall(project, e.origin[1], e.origin[2])
      if ok and x0 then
        local x1, y1 = x0 + ((e.nx or 1) - 1) * (e.step or 0), y0 + ((e.ny or 1) - 1) * (e.step or 0)
        local dx = math.max(x0 - x, 0, x - x1)
        local dy = math.max(y0 - y, 0, y - y1)
        if dx * dx + dy * dy <= r * r then out[#out + 1] = e end
      end
    elseif at then
      local ok, ex, ey = pcall(project, at[1], at[2])
      if ok and ex and (ex - x) ^ 2 + (ey - y) ^ 2 <= r * r then out[#out + 1] = e end
    end
  end
  return out
end

-- A short line naming an edit, for the lists.
-- (tags of a Draw entry that the panel or the player changes: they do not tell the entries apart)
local DESCRIBE_SKIP = {['building:levels'] = true, ['roof:shape'] = true, surface = true, ['e2r:z'] = true, layer = true}
function M.describe(e)
  local what = e.target and (M.KIND_NAMES[e.target.kind] or e.target.kind) or (M.KIND_NAMES[e.kind] or e.kind or '')
  if e.op == 'hide' then return 'Hide ' .. what:lower() end
  if e.op == 'node' then return 'Junction moved' end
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
  if e.op == 'zone' and e.clear then return 'Cleared: ' .. table.concat(e.clear, ', ') end
  if e.op == 'zone' then return 'Zone: ' .. tostring(e.name or e.preset or '') end
  if e.op == 'rule' then return 'Rule: ' .. tostring(e.name or e.kind) end
  if e.op == 'shape' then return what .. ': drawn again' end
  if e.op == 'add' then
    -- the Draw panel's entry it was drawn as: of those whose tags it has, the one with the most
    -- (a river is natural=water and water=river: until 13.12 the first match named it, so a river
    -- was "New pond" and a bridge "New street")
    local label, most = M.KIND_NAMES[e.kind] or e.kind, 0
    for _, d in ipairs(M.DRAW) do
      -- (a track drawn before 13.12 is a road in its edit)
      local same = d[3] == e.kind or (e.kind == 'roads' and d[3] == 'lines' and d[5].highway ~= nil)
      local n = 0
      for k, v in pairs(d[5]) do
        if not DESCRIBE_SKIP[k] then
          if e.tags[k] ~= v then same = false end
          n = n + 1
        end
      end
      if same and n > most then label, most = d[2], n end
    end
    return 'New ' .. label:lower()
  end
  if e.op == 'ground' then
    if e.mode == 'cover' then return 'Ground: cover with ' .. tostring(e.kind) end
    if e.mode == 'flat' then return string.format('Ground: level to %.1f m', e.level or 0) end
    if e.mode == 'raster' then return string.format('Ground: brush strokes over %d x %d m', (e.nx - 1) * e.step, (e.ny - 1) * e.step) end
    if e.mode == 'grade' then return string.format('Ground: graded %.1f to %.1f m', e.levels[1], e.levels[2]) end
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

-- ---------------------------------------------------------------------------------------------
-- Direct handling (9.12): handles on a feature's points, turning, copying a look, ready sets,
-- brush strokes. All in the frame's metres; the window turns them into the edits above.

local GEOM = {buildings = 'ring', areas = 'ring', roads = 'line', lines = 'line', points = 'pos'}

-- The handles of a feature: {{x, y, z, fixed = true for a road's ends}, ...}, and whether they
-- close a ring. A ring's closing point is not a handle of its own.
function M.handlesOf(kind, f)
  local src = f.pos and {f.pos} or f.points or (f.rings and f.rings[1])
  if not src then return {}, false end
  local out = {}
  for k, q in ipairs(src) do out[k] = {q[1], q[2], q[3] or 0} end
  local closed = GEOM[kind] == 'ring'
  if closed and #out > 3 and out[1][1] == out[#out][1] and out[1][2] == out[#out][2] then out[#out] = nil end
  if kind == 'roads' and #out >= 2 then out[1].fixed, out[#out].fixed = true, true end
  return out, closed
end

M.HANDLE = {size = .012, least = .5, pixels = 5}
-- The handle the ray from cam along dir passes through: its index or nil. A handle is a ball of
-- radius distance * HANDLE.size (as the road editor's nodes), HANDLE.least m at the least.
function M.handleUnder(handles, cam, dir)
  local dl = math.sqrt(dir[1] ^ 2 + dir[2] ^ 2 + dir[3] ^ 2)
  if dl < 1e-9 then return nil end
  local best, bd
  for k, h in ipairs(handles) do
    local vx, vy, vz = h[1] - cam[1], h[2] - cam[2], (h[3] or 0) - cam[3]
    local along = (vx * dir[1] + vy * dir[2] + vz * dir[3]) / dl
    if along > 0 then
      local cx, cy, cz = vy * dir[3] - vz * dir[2], vz * dir[1] - vx * dir[3], vx * dir[2] - vy * dir[1]
      local off = math.sqrt(cx * cx + cy * cy + cz * cz) / dl
      local r = math.max(M.HANDLE.least, math.sqrt(vx * vx + vy * vy + vz * vz) * M.HANDLE.size)
      if off <= r and (not bd or along < bd) then best, bd = k, along end
    end
  end
  return best
end

-- The segment of the handles nearest (x, y), within most metres: k (the new point goes after
-- handle k) and the point on it, or nil.
function M.segmentNear(handles, closed, x, y, most)
  local n = #handles
  local best, bd, bp
  for k = 1, closed and n or n - 1 do
    local a, b = handles[k], handles[k % n + 1]
    local dx, dy = b[1] - a[1], b[2] - a[2]
    local d2 = dx * dx + dy * dy
    local t = d2 > 0 and math.max(0, math.min(1, ((x - a[1]) * dx + (y - a[2]) * dy) / d2)) or 0
    local px, py = a[1] + t * dx, a[2] + t * dy
    local d = math.sqrt((x - px) ^ 2 + (y - py) ^ 2)
    if d <= (most or 3) and (not bd or d < bd) then
      best, bd, bp = k, d, {px, py, (a[3] or 0) + ((b[3] or 0) - (a[3] or 0)) * t}
    end
  end
  return best, bp
end

local function copyHandles(handles)
  local out = {}
  for k, h in ipairs(handles) do out[k] = {h[1], h[2], h[3], fixed = h.fixed} end
  return out
end
-- handle k at (x, y, z): a road's end stays (nil, why)
function M.handleMoved(handles, k, x, y, z)
  if not handles[k] then return nil, 'no such point' end
  if handles[k].fixed then return nil, "a road's end stays: it is a junction" end
  local out = copyHandles(handles)
  out[k] = {x, y, z or handles[k][3]}
  return out
end
-- a road's end handle k dragged to (x, y): the junction there moves (a node edit; every road
-- with that end follows), or nil and why. An edit of the same node is replaced (old).
function M.nodeEdit(doc, f, handles, k, x, y, toGeo)
  local n = f.nodes
  if not (n and handles[k] and handles[k].fixed) then return nil, 'not a junction' end
  local node = tostring(k == 1 and n[1] or n[#n])
  local old
  for _, e in ipairs(doc and doc.edits or {}) do
    if e.op == 'node' and e.node == node then old = e end
  end
  local h = handles[k]
  local alat, alon = toGeo(h[1], h[2])
  if old then alat, alon = old.at[1], old.at[2] end
  local tlat, tlon = toGeo(x, y)
  if not (alat and tlat) then return nil, 'outside the map' end
  local e = {id = old and old.id or M.uuid(), op = 'node', node = node, at = {alat, alon}, to = {tlat, tlon}}
  local ok, why = edits.check.node(e)
  if not ok then return nil, why end
  return e, old
end
-- A road's end handle k dragged to (x, y, z): what that moves.
--   a junction of the map (the end of a road of the pack, of a drawn road that joins one): the
--     junction, by a node edit; every road with that end follows
--   the end of a road the player drew that is free or tees into a road: that road's own edit with
--     its end there. snap: what M.snapRoad found at the new place (of the other roads): the end
--     joins it
--   the joint another drawn road's tee made on this road: nothing (nil and why): that road's own
--     end is what moves
-- Returns the edit to put, the one it replaces, why not, and the change's name for the history.
-- (Until 13.12 the end of a drawn road could not be moved at all: its node 'e:<id>:a' is no
-- junction of the map and the node edit was refused as "bad node".)
function M.endEdit(doc, f, handles, k, x, y, z, toGeo, snap)
  if not (handles[k] and handles[k].fixed) then return nil, nil, 'not the end of a road' end
  local n = f.nodes
  local node = n and n[1] and tostring(k == 1 and n[1] or n[#n]) or nil
  if node and node:sub(1, 2) ~= 'e:' then
    local put, old = M.nodeEdit(doc, f, handles, k, x, y, toGeo)
    if not put then return nil, nil, old end
    return put, old, nil, 'move junction'
  end
  local own = M.ownEdit(doc, f)
  if own and own.op == 'add' and (node == nil or node == 'e:' .. own.id .. ':a' or node == 'e:' .. own.id .. ':b') then
    local pts = copyHandles(handles)
    if snap then pts[k] = {snap[1], snap[2], snap[3] or z or handles[k][3], node = snap.node, tee = snap.tee}
    else pts[k] = {x, y, z or handles[k][3]} end
    local put, old, why = M.shapeEdit(doc, 'roads', f, pts, toGeo)
    if not put then return nil, nil, why end
    return put, old, nil, 'move road end'
  end
  return nil, nil, 'a road you drew joins here: move the end of that road'
end
function M.handleAdded(handles, k, p)
  local out = copyHandles(handles)
  table.insert(out, k + 1, {p[1], p[2], p[3]})
  return out
end
-- handle k taken away: a ring keeps three, a line two (nil, why)
function M.handleRemoved(handles, k, closed)
  if not handles[k] then return nil, 'no such point' end
  if handles[k].fixed then return nil, "a road's end stays: it is a junction" end
  if #handles <= (closed and 3 or 2) then return nil, closed and 'a ring keeps three points' or 'a line keeps two points' end
  local out = copyHandles(handles)
  table.remove(out, k)
  return out
end

-- The geometry of a feature turned by deg (counter-clockwise) round its middle; a road cannot turn.
function M.rotated(kind, f, deg)
  if kind == 'roads' then return nil, 'a road keeps its junctions: move its points instead' end
  if kind == 'points' then return nil, 'a point has no outline to turn' end
  local cx, cy = M.middle(kind, f)
  local pts = M.handlesOf(kind, f)
  if not cx or #pts == 0 then return nil, 'nothing to turn' end
  local a = math.rad(deg)
  local c, s = math.cos(a), math.sin(a)
  local out = {}
  for k, q in ipairs(pts) do
    local dx, dy = q[1] - cx, q[2] - cy
    out[k] = {cx + dx * c - dy * s, cy + dx * s + dy * c, q[3]}
  end
  return out
end

-- The tags that make a feature's look (what Ctrl+C copies and Ctrl+V lays on another): not its
-- name, address or place in a network.
M.LOOK = {
  buildings = {'building', 'building:levels', 'height', 'min_height', 'roof:shape', 'roof:colour', 'roof:material',
    'roof:levels', 'roof:height', 'building:material', 'building:colour', 'e2r:style', 'e2r:seed'},
  roads = {'highway', 'lanes', 'width', 'surface', 'smoothness', 'sidewalk', 'lit', 'lane_markings', 'maxspeed'},
  areas = {'landuse', 'natural', 'leisure', 'leaf_type', 'surface', 'amenity', 'place'},
  lines = {'barrier', 'fence_type', 'height', 'highway', 'surface', 'width', 'natural'},
  points = {'natural', 'leaf_type', 'height', 'highway', 'amenity', 'e2r:shape', 'e2r:yaw', 'e2r:scale', 'e2r:height'},
}
function M.lookOf(kind, tags)
  local out = {}
  for _, k in ipairs(M.LOOK[kind] or {}) do if tags and tags[k] then out[k] = tags[k] end end
  return out
end
-- tags with a copied look laid over them: the look's keys replace theirs (one it has not, goes)
function M.withLook(kind, tags, look)
  local out = {}
  for k, v in pairs(tags or {}) do out[k] = v end
  for _, k in ipairs(M.LOOK[kind] or {}) do out[k] = look[k] end
  return out
end

-- Ready sets ("what should be here"): a name in both languages and the tags it lays on a feature
-- of its kind. The window's search finds them by name; the last ones used come first.
M.CHOICES = {
  {id = 'house', kind = 'buildings', uk = 'Приватний будинок', en = 'Private house',
    tags = {building = 'house', ['building:levels'] = '1', ['roof:shape'] = 'gabled', ['building:material'] = 'plaster'}},
  {id = 'cottage', kind = 'buildings', uk = 'Котедж, 2 поверхи', en = 'Cottage, 2 floors',
    tags = {building = 'detached', ['building:levels'] = '2', ['roof:shape'] = 'hipped', ['roof:material'] = 'roof_tiles'}},
  {id = 'khrushchevka', kind = 'buildings', uk = 'Хрущовка, 5 поверхів, цегла', en = 'Five-storey brick block',
    tags = {building = 'apartments', ['building:levels'] = '5', ['building:material'] = 'brick', ['roof:shape'] = 'flat'}},
  {id = 'panel9', kind = 'buildings', uk = 'Панельна дев\'ятиповерхівка', en = 'Nine-storey panel block',
    tags = {building = 'apartments', ['building:levels'] = '9', ['building:material'] = 'panel', ['roof:shape'] = 'flat'}},
  {id = 'panel16', kind = 'buildings', uk = 'Шістнадцятиповерхівка', en = 'Sixteen-storey tower',
    tags = {building = 'apartments', ['building:levels'] = '16', ['building:material'] = 'panel', ['roof:shape'] = 'flat'}},
  {id = 'newbuild', kind = 'buildings', uk = 'Новобудова, 24 поверхи', en = 'New tower, 24 floors',
    tags = {building = 'apartments', ['building:levels'] = '24', ['building:material'] = 'concrete', ['roof:shape'] = 'flat'}},
  {id = 'garage', kind = 'buildings', uk = 'Гараж', en = 'Garage', tags = {building = 'garage', ['building:levels'] = '1'}},
  {id = 'garages', kind = 'buildings', uk = 'Ряд гаражів', en = 'Row of garages',
    tags = {building = 'garages', ['building:levels'] = '1', ['roof:shape'] = 'flat'}},
  {id = 'shed', kind = 'buildings', uk = 'Сарай', en = 'Shed', tags = {building = 'shed', ['building:levels'] = '1'}},
  {id = 'shop', kind = 'buildings', uk = 'Магазин', en = 'Shop',
    tags = {building = 'retail', ['building:levels'] = '1', shop = 'convenience', ['roof:shape'] = 'flat'}},
  {id = 'kiosk', kind = 'buildings', uk = 'Кіоск', en = 'Kiosk', tags = {building = 'kiosk', ['building:levels'] = '1'}},
  {id = 'school', kind = 'buildings', uk = 'Школа', en = 'School',
    tags = {building = 'school', ['building:levels'] = '3', ['building:material'] = 'brick', ['roof:shape'] = 'flat'}},
  {id = 'kindergarten', kind = 'buildings', uk = 'Дитячий садок', en = 'Kindergarten',
    tags = {building = 'kindergarten', ['building:levels'] = '2', ['building:material'] = 'brick'}},
  {id = 'office', kind = 'buildings', uk = 'Офіс', en = 'Office',
    tags = {building = 'office', ['building:levels'] = '6', ['building:material'] = 'glass', ['roof:shape'] = 'flat'}},
  {id = 'warehouse', kind = 'buildings', uk = 'Склад', en = 'Warehouse',
    tags = {building = 'warehouse', ['building:levels'] = '1', ['building:material'] = 'metal', ['roof:shape'] = 'flat'}},
  {id = 'church', kind = 'buildings', uk = 'Церква', en = 'Church', tags = {building = 'church', ['roof:shape'] = 'onion'}},
  {id = 'street', kind = 'roads', uk = 'Житлова вулиця', en = 'Residential street',
    tags = {highway = 'residential', surface = 'asphalt'}},
  {id = 'drive', kind = 'roads', uk = 'Проїзд у двір', en = 'Driveway', tags = {highway = 'service', surface = 'asphalt'}},
  {id = 'track', kind = 'roads', uk = 'Ґрунтовка', en = 'Dirt track', tags = {highway = 'track', surface = 'dirt'}},
  {id = 'gravel', kind = 'roads', uk = 'Гравійка', en = 'Gravel road', tags = {highway = 'unclassified', surface = 'gravel'}},
  {id = 'cobbles', kind = 'roads', uk = 'Бруківка', en = 'Cobbled street', tags = {highway = 'residential', surface = 'sett'}},
  {id = 'main', kind = 'roads', uk = 'Головна дорога, 4 смуги', en = 'Main road, 4 lanes',
    tags = {highway = 'primary', lanes = '4', surface = 'asphalt', lit = 'yes'}},
  {id = 'worn', kind = 'roads', uk = 'Розбитий асфальт', en = 'Worn asphalt',
    tags = {surface = 'asphalt', smoothness = 'bad', lane_markings = 'no'}},
  {id = 'footway', kind = 'roads', uk = 'Пішохідна доріжка', en = 'Footway', tags = {highway = 'footway'}},
  {id = 'lawn', kind = 'areas', uk = 'Газон', en = 'Lawn', tags = {landuse = 'grass'}},
  {id = 'park', kind = 'areas', uk = 'Парк', en = 'Park', tags = {leisure = 'park'}},
  {id = 'forest', kind = 'areas', uk = 'Ліс', en = 'Wood', tags = {landuse = 'forest'}},
  {id = 'pines', kind = 'areas', uk = 'Сосновий ліс', en = 'Pine wood', tags = {landuse = 'forest', leaf_type = 'needleleaved'}},
  {id = 'square', kind = 'areas', uk = 'Бруківка, площа', en = 'Paved square', tags = {place = 'square', surface = 'paving_stones'}},
  {id = 'parking', kind = 'areas', uk = 'Стоянка', en = 'Parking', tags = {amenity = 'parking'}},
  {id = 'field', kind = 'areas', uk = 'Поле', en = 'Field', tags = {landuse = 'farmland'}},
  {id = 'garden', kind = 'areas', uk = 'Город, садок', en = 'Garden', tags = {landuse = 'allotments'}},
  {id = 'pond', kind = 'areas', uk = 'Ставок', en = 'Pond', tags = {natural = 'water'}},
  {id = 'fence', kind = 'lines', uk = 'Паркан', en = 'Fence', tags = {barrier = 'fence'}},
  {id = 'chainlink', kind = 'lines', uk = 'Сітка-рабиця', en = 'Chain-link fence', tags = {barrier = 'fence', fence_type = 'chain_link'}},
  {id = 'concretefence', kind = 'lines', uk = 'Бетонний паркан', en = 'Concrete fence', tags = {barrier = 'fence', fence_type = 'concrete'}},
  {id = 'hedge', kind = 'lines', uk = 'Живопліт', en = 'Hedge', tags = {barrier = 'hedge'}},
  {id = 'wall', kind = 'lines', uk = 'Стіна', en = 'Wall', tags = {barrier = 'wall'}},
  {id = 'tree', kind = 'points', uk = 'Дерево', en = 'Tree', tags = {natural = 'tree'}},
  {id = 'pine', kind = 'points', uk = 'Сосна', en = 'Pine', tags = {natural = 'tree', leaf_type = 'needleleaved'}},
  {id = 'lamp', kind = 'points', uk = 'Ліхтар', en = 'Street lamp', tags = {highway = 'street_lamp'}},
  {id = 'bench', kind = 'points', uk = 'Лавка', en = 'Bench', tags = {amenity = 'bench'}},
  {id = 'bin', kind = 'points', uk = 'Урна', en = 'Waste basket', tags = {amenity = 'waste_basket'}},
}
-- lower case for Latin and Cyrillic (string.lower knows only ASCII)
local UPPER = 'АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯЁЫЭЪ'
local LOWER = 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюяёыэъ'
local LOW = {}
do
  local u, l = {}, {}
  for ch in UPPER:gmatch('[\192-\223][\128-\191]') do u[#u + 1] = ch end
  for ch in LOWER:gmatch('[\192-\223][\128-\191]') do l[#l + 1] = ch end
  for k = 1, #u do LOW[u[k]] = l[k] end
end
function M.lower(text)
  return (tostring(text or ''):lower():gsub('[\192-\223][\128-\191]', LOW))
end

-- the ready sets of a kind whose name holds text (any case, either language), the recent ids first
function M.findChoices(kind, text, recent)
  text = M.lower(text)
  local rank = {}
  for n, id in ipairs(recent or {}) do rank[id] = n end
  local out = {}
  for _, c in ipairs(M.CHOICES) do
    if c.kind == kind and (text == '' or M.lower(c.uk):find(text, 1, true) or M.lower(c.en):find(text, 1, true)
        or c.id:find(text, 1, true)) then
      out[#out + 1] = c
    end
  end
  table.sort(out, function(a, b)
    local ra, rb = rank[a.id] or math.huge, rank[b.id] or math.huge
    if ra ~= rb then return ra < rb end
    return a.id < b.id
  end)
  return out
end
-- a choice laid on tags: its tags replace the feature's of the same keys
function M.withChoice(tags, choice)
  local out = {}
  for k, v in pairs(tags or {}) do out[k] = v end
  for k, v in pairs(choice.tags) do out[k] = v end
  return out
end
-- the recent list with id first (at most n)
function M.remember(recent, id, n)
  local out = {id}
  for _, r in ipairs(recent or {}) do if r ~= id and #out < (n or 8) then out[#out + 1] = r end end
  return out
end

-- Levels of a building one up or down (from its own tag, or from its height at 3 m a level).
function M.levelsBy(tags, height, delta)
  local now = tonumber(tags and tags['building:levels'])
  if not now then now = math.max(1, math.floor((height or 3) / 3 + .5)) end
  local n = math.max(1, math.min(200, now + delta))
  return tostring(n)
end

-- ---- the ground brush: a stroke is a sparse grid of height changes ({step, cells = {"i_j" =
-- {dz, z}}}, z the ground under the node when the stroke first reached it) laid by dabs; the
-- edit is its dense raster.
M.BRUSH = {step = 5, modes = {{'raise', 'Raise'}, {'lower', 'Lower'}, {'smooth', 'Smooth'}, {'flatten', 'Flatten'}},
  rate = 2, radius = 12, softness = .5}
function M.newStroke(step) return {step = step or M.BRUSH.step, cells = {}, level = nil} end

local function falloff(d, radius, softness)
  if d >= radius then return 0 end
  local hard = radius * (1 - softness)
  if d <= hard then return 1 end
  local t = 1 - (d - hard) / (radius - hard)
  return t * t * (3 - 2 * t)
end
M.brushWeight = falloff

-- One dab at (x, y): mode, radius, softness, amount (m for raise/lower; 0-1 of the way for smooth
-- and flatten), ground(x, y) -> z (read once per node). Returns how many nodes it changed.
function M.dab(stroke, mode, x, y, radius, softness, amount, ground)
  local s = stroke.step
  local n = 0
  local i0, i1 = math.floor((x - radius) / s), math.ceil((x + radius) / s)
  local j0, j1 = math.floor((y - radius) / s), math.ceil((y + radius) / s)
  local cells = stroke.cells
  local function cell(i, j)
    local k = i .. '_' .. j
    local c = cells[k]
    if not c then c = {dz = 0, z = ground(i * s, j * s) or 0, i = i, j = j}; cells[k] = c end
    return c
  end
  if mode == 'flatten' and not stroke.level then stroke.level = ground(x, y) or 0 end
  local mean
  if mode == 'smooth' then
    local sum, m = 0, 0
    for j = j0, j1 do for i = i0, i1 do
      if falloff(math.sqrt((i * s - x) ^ 2 + (j * s - y) ^ 2), radius, softness) > 0 then
        local c = cell(i, j)
        sum, m = sum + c.z + c.dz, m + 1
      end
    end end
    mean = m > 0 and sum / m or nil
  end
  for j = j0, j1 do
    for i = i0, i1 do
      local w = falloff(math.sqrt((i * s - x) ^ 2 + (j * s - y) ^ 2), radius, softness)
      if w > 0 then
        local c = cell(i, j)
        if mode == 'raise' then c.dz = c.dz + amount * w
        elseif mode == 'lower' then c.dz = c.dz - amount * w
        elseif mode == 'smooth' and mean then c.dz = c.dz + (mean - (c.z + c.dz)) * amount * w
        elseif mode == 'flatten' then c.dz = c.dz + (stroke.level - (c.z + c.dz)) * amount * w end
        n = n + 1
      end
    end
  end
  return n
end

-- The stroke as a ground edit (mode raster): nil, why when it changed nothing or is too large.
function M.strokeEdit(stroke, toGeo)
  local i0, j0, i1, j1 = math.huge, math.huge, -math.huge, -math.huge
  local any = false
  for _, c in pairs(stroke.cells) do
    if math.abs(c.dz) >= .005 then any = true end
    i0, j0, i1, j1 = math.min(i0, c.i), math.min(j0, c.j), math.max(i1, c.i), math.max(j1, c.j)
  end
  if not any then return nil, 'the stroke changed nothing' end
  -- a ring of zero round it: the change fades to nothing at the raster's edge
  i0, j0, i1, j1 = i0 - 1, j0 - 1, i1 + 1, j1 + 1
  local nx, ny = i1 - i0 + 1, j1 - j0 + 1
  local R = edits.RASTER
  if nx > R.side or ny > R.side or nx * ny > R.most then return nil, 'the stroke is too large: save it in parts' end
  local dz = {}
  for j = j0, j1 do
    for i = i0, i1 do
      local c = stroke.cells[i .. '_' .. j]
      local v = c and math.floor(c.dz * 100 + .5) or 0
      dz[#dz + 1] = math.max(-R.cm, math.min(R.cm, v))
    end
  end
  local la, lo = toGeo(i0 * stroke.step, j0 * stroke.step)
  if not la then return nil, 'the stroke is outside the map' end
  local e = {id = M.uuid(), op = 'ground', mode = 'raster', origin = {la, lo}, step = stroke.step, nx = nx, ny = ny, dz = dz}
  local ok, why = edits.check.ground(e)
  if not ok then return nil, why end
  return e
end

return M
