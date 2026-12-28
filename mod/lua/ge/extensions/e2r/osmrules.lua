-- The OSM rules a pack's builder applies to tags (fast_style.py, fast_sources.py, build_country.py),
-- in Lua: the live window compiles cells with them (live.lua) and the player's edits recompute a
-- retagged feature's width, height and kind with them (edits.lua). Pure: no game globals, so a
-- worker's VM loads it too.
local M = {}

local DRIVABLE = {motorway = true, trunk = true, primary = true, secondary = true, tertiary = true,
  residential = true, unclassified = true, service = true, living_street = true, road = true,
  -- a race track is driven too (fast_sources.DRIVABLE). Until 13.12 it was missing here: a class
  -- tag laid on a pack's raceway by an edit (layer, bridge) took the road out of the map
  raceway = true}
-- a raceway's carriageway when it has no width tag (fast_sources.RACEWAY, RACEWAY_WIDTH)
local RACEWAY = {karting = 8}
local RACEWAY_WIDTH = 12

local LANE = {motorway = 3.75, trunk = 3.5, primary = 3.5, secondary = 3.25, tertiary = 3,
  unclassified = 2.75, residential = 2.75, road = 3}

local NARROW = {living_street = 4.5, service = 4}

local PATHS = {footway = true, path = true, pedestrian = true, cycleway = true, steps = true,
  bridleway = true, track = true}

local PAVED = {industrial = true, commercial = true, retail = true, railway = true, garages = true,
  construction = true, depot = true}

local WOODS = {forest = true, wood = true}

-- tracks the generator lays (fast_style.RAILS); one in a tunnel stays off the map
local RAILS = {rail = true, light_rail = true, tram = true, narrow_gauge = true}

local PARKS = {park = true, garden = true, recreation_ground = true, cemetery = true, village_green = true}

local function number(v, default)
  if type(v) == 'number' and v == v then return v end
  if type(v) ~= 'string' then return default end
  local s = v:match('^%s*([%+%-]?%d+[%.,]?%d*)')
  if not s then return default end
  return tonumber((s:gsub(',', '.'))) or default
end

local function oneway(tags)
  local v = tostring(tags.oneway or ''):lower()
  if v == 'yes' or v == '1' or v == '-1' or v == 'true' then return true end
  if v == 'no' or v == 'false' or v == '0' or v == 'reversible' or v == 'alternating' then return false end
  return tags.highway == 'motorway' or tags.junction == 'roundabout' or tags.junction == 'circular'
end

local function roadWidth(tags)
  local highway = tostring(tags.highway or '')
  local klass = highway:gsub('_link$', '')
  local one = oneway(tags)
  local fallback
  if klass == 'raceway' then
    fallback = RACEWAY[tags.sport] or RACEWAY_WIDTH
  elseif NARROW[klass] and tags.lanes == nil then
    fallback = (tags.service == 'driveway' or tags.service == 'alley') and 3 or NARROW[klass]
  else
    local lanes = math.max(1, number(tags.lanes, (highway == 'motorway' or not one) and 2 or 1))
    fallback = lanes * (LANE[klass] or 3.3)
    if tags.junction == 'roundabout' or tags.junction == 'circular' then
      fallback = math.max(5.5, lanes * 4)
    end
    local left, right = 0, 0
    if tags.width == nil and tags.junction ~= 'roundabout' and tags.junction ~= 'circular' then
      if highway == 'motorway_link' or highway == 'trunk_link' then left, right = 0.25, 1
      elseif one and highway == 'trunk' then left, right = 0.5, 1.5
      elseif one and highway == 'primary' then left, right = 0.25, 0.75
      elseif highway == 'motorway' then left, right = 0.75, 2.5
      elseif highway == 'trunk' then left, right = 1, 1
      elseif highway == 'primary' then left, right = 0.5, 0.5
      elseif highway == 'secondary' then left, right = 0.25, 0.25
      end
    end
    fallback = math.max(3.2, fallback) + left + right
  end
  return math.min(35, math.max(2.5, number(tags.width, fallback)))
end

-- access=no, and not even a bus drives there: no road of the map. A bus loop, lane or terminal
-- (access=no with bus or psv) is drawn; its access=no keeps it out of the routes and the traffic
-- (generator.lua navSegment, routing.lua overlay). fast_sources.closed.
local function closed(tags)
  if tags.access ~= 'no' then return false end
  local bus, psv = tags.bus, tags.psv
  return not (bus == 'yes' or bus == 'designated' or psv == 'yes' or psv == 'designated')
end

local function drivable(tags)
  local h = tags.highway
  if type(h) ~= 'string' or tags.area == 'yes' or closed(tags) then return false end
  if DRIVABLE[h] then return true end
  local base = h:gsub('_link$', '')
  return base ~= h and DRIVABLE[base] == true
end

local function lineKind(tags)
  if tags.natural == 'coastline' then return 'coastline' end
  if RAILS[tags.railway] and (tags.tunnel == nil or tags.tunnel == 'no') and (tags.covered == nil or tags.covered == 'no')
      and tags.area ~= 'yes' then
    return 'rail'
  end
  local h = tags.highway
  if PATHS[h] and tags.area ~= 'yes' and tags.footway ~= 'sidewalk' and tags.footway ~= 'crossing'
      and (tags.bridge == nil or tags.bridge == 'no') and (tags.tunnel == nil or tags.tunnel == 'no')
      and (tags.layer == nil or tags.layer == '0' or tags.layer == '') then
    return 'path'
  end
  if tags.natural == 'tree_row' then return 'tree_row' end
  if tags.barrier == 'fence' or tags.barrier == 'wall' then return 'fence' end
end

local function pointKind(tags)
  local h = tags.highway
  if h == 'crossing' then
    local marked = tags['crossing:markings'] or tags.crossing
    if marked == 'no' or marked == 'none' or marked == 'unmarked' then return nil end
    return 'crossing'
  end
  if h == 'give_way' then return 'give_way' end
  if h == 'stop' then return 'stop_sign' end
  if h == 'mini_roundabout' then return 'mini_roundabout' end
  if h == 'turning_circle' or h == 'turning_loop' then return 'turning_circle' end
  if h == 'passing_place' then return 'passing_place' end
  if h == 'bus_stop' then return 'stop' end
  if tags.public_transport == 'platform' and (tags.bus == 'yes' or tags.trolleybus == 'yes' or tags.tram == 'yes') then
    return 'stop'
  end
end

local function groundKind(tags)
  if tags.natural == 'water' or tags.waterway == 'riverbank' or tags.landuse == 'reservoir' or tags.natural == 'bay' then
    return 'water'
  end
  local land, natural = tags.landuse, tags.natural
  if PAVED[land] or tags.amenity == 'parking' or tags.place == 'square' then return 'paved' end
  if WOODS[land] or WOODS[natural] then return 'forest' end
  if PARKS[tags.leisure] or PARKS[land] then return 'park' end
  if land == 'residential' then return 'residential' end
  if natural == 'bare_rock' or natural == 'scree' or natural == 'beach' or natural == 'wetland'
      or natural == 'glacier' or natural == 'scrub' or natural == 'heath' then return natural end
  if natural == 'shingle' then return 'scree' end
  if natural == 'sand' then return 'beach' end
  if natural == 'bare_ground' then return 'bare_ground' end
  if natural == 'grassland' or natural == 'fell' or land == 'meadow' or land == 'grass' then return 'meadow' end
  if land == 'farmland' or land == 'orchard' or land == 'vineyard' then return land end
  if land == 'farmyard' then return 'bare_ground' end
end

-- A building's height and the height its walls start at, as build_country.py writes them
-- (3 m a level, 2.5 to 850 m).
local function buildingHeight(tags)
  return math.max(2.5, math.min(850, number(tags.height, number(tags['building:levels'], 3) * 3)))
end
local function minHeight(tags)
  return math.max(0, number(tags.min_height, number(tags['building:min_level'], 0) * 3))
end

M.DRIVABLE = DRIVABLE
M.LANE = LANE
M.NARROW = NARROW
M.PATHS = PATHS
M.PAVED = PAVED
M.WOODS = WOODS
M.RAILS = RAILS
M.PARKS = PARKS
M.number = number
M.oneway = oneway
M.roadWidth = roadWidth
M.closed = closed
M.drivable = drivable
M.lineKind = lineKind
M.pointKind = pointKind
M.groundKind = groundKind
M.buildingHeight = buildingHeight
M.minHeight = minHeight
return M
