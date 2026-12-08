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
function M.preset(id)
  for _, p in ipairs(M.PRESETS) do if p.id == id then return p end end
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

function M.hideEdit(doc, kind, feature, toGeo)
  local target = edits.targetOf(kind, feature, toGeo)
  if not target then return nil, 'this feature cannot be edited' end
  for _, e in ipairs(M.editsOf(doc, target)) do if e.op == 'hide' then return nil, 'already hidden' end end
  return {id = M.uuid(), op = 'hide', target = target}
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
    local at = e.target and e.target.at or e.at
    if not at and e.area and e.area[1] then
      local sl, so = 0, 0
      for _, q in ipairs(e.area) do sl, so = sl + q[1], so + q[2] end
      at = {sl / #e.area, so / #e.area}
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
