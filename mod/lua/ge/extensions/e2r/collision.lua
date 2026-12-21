-- What joins the static collision. be:reloadCollision rebuilds it from every ProceduralMesh in
-- the scene, whatever its group, flags or material (~0.27 ms per 1000 triangles: central Kyiv
-- 116-145 ms, plus 20-30 ms of physics the next frame). A hidden object is left out, and stays
-- out once shown again until the next rebuild (night 18.10 collision probe), so each rebuild
-- hides, for its duration only, what the car cannot touch.
--
-- The ground and the building shells the car can actually meet are separate invisible meshes
-- (generator col_ground / col_bldg): the ground is the same lattice the ground is drawn with,
-- the shell is one quad per wall instead of the windowed facade. A rebuild keeps the proxy
-- cells in the 3x3 around the car (and the other focus points) and leaves the detailed
-- ground and facade walls out. Roads stay the meshes they are drawn with.
--   - the horizon, and far tiles out of the car's reach (Kyiv: 145 -> 67 ms);
--   - near tiles out of that reach too: they are rebuilt with collision as the car comes;
--   - markings and edge decals (mm to cm over the road and verge), and the scene's ground covers: areas and paths
--     are drapes 2.5-4 cm over the ground mesh, which collides. The road layer's ground
--     takes those same cover materials where a cover fills a cell, so they stay solid there;
--   - railway tracks (generator.lua RAIL): flush on a carriageway, 20 cm over the ground beside it.
-- Hiding and showing ~1000 meshes costs ~1.5 ms; rendering does not see it (one Lua call).
--
-- A building on the ground is met only as its proxies (24.11): the shell's quads and its roof's
-- pieces lie in the proxy of their 64 m cell, and all the building draws is marked quiet where it
-- is made (generator.lua, the collector's hooks.quiet and hooks.cap; mesh.quiet). Before, only
-- the photo walls were left out by their name, and a town's rebuild took 0.4-0.9 M triangles of
-- kit facades, house walls, roofs and parapets every two seconds of a drive (drive-pool-8).
--
-- The proxies a rebuild keeps reach KEEP_RING cells round each focus point, and one is asked for
-- when a proxy within WANT_RING cells is not in: the car covers KEEP_RING - WANT_RING cells
-- between two rebuilds the proxies ask for. With both at one cell every 64 m of a drive asked.
-- A point may carry its own rings (slots 7 and 8, below 0: none): world.lua gives the car the
-- defaults and the other cars and the points along the road ahead less (out/perf p23: of a drive's
-- rebuilds asked by a proxy, most were asked round a parked car or a point 300 m ahead, not the car).
local M = {WANT_RING = 1, KEEP_RING = 3}

local QUIET = {road = {}, scene = {}}
-- (and the field tracks' ruts, generator.lua ROADS.ruts: the bed under them collides)
for _, kind in ipairs({'mark', 'mark_yellow', 'edge_grass', 'edge_dirt', 'manhole', 'drain', 'patch',
    'crack_net', 'crack_line', 'wear',   -- a seated road's wear (generator.lua ROADS.covers)
    'street_bits', 'street_covers',      -- and the small things and covers lying on it (ROADS.BITS)
    'ruts_dirt', 'ruts_two', 'ruts_gravel', 'ruts_dry'}) do
  QUIET.road['e2rf_' .. kind], QUIET.scene['e2rf_' .. kind] = true, true
end
-- the land coming into another in a piece of open ground (generator.lua VEG.land): it lies in
-- the ground's own triangles, and the land under it (cut_*) is the one that collides
-- (levels: generator.lua VEG.land.levels, fast_style.LAND_LEVELS)
for _, land in ipairs({'dry', 'lush', 'earth'}) do
  for level = 1, 6 do
    QUIET.road['e2rf_fade_' .. land .. level], QUIET.scene['e2rf_fade_' .. land .. level] = true, true
  end
end
for _, kind in ipairs({'win_pvc', 'win_wood', 'door_house', 'door_garage', 'door_rust', 'chimney', 'pipe', 'ac_unit', 'dish', 'plate', 'glyphs', 'glyphs_dark', 'glyphs_red', 'type_sans', 'type_sans_dark', 'type_cond', 'type_cond_dark', 'type_slab', 'type_slab_dark', 'type_display', 'type_display_dark', 'tour_names', 'tour_names_dark', 'flags', 'sign_white', 'sign_yellow', 'sign_green', 'sign_blue', 'sign_black', 'lens_dark', 'lens_red', 'lens_yellow', 'lens_green', 'paint_red', 'fascia',
    'footway', 'footway_asphalt', 'trodden', 'ground', 'grass_dry', 'grass_lush', 'earth',
    'paved', 'water', 'glacier', 'bare_rock', 'scree', 'beach', 'wetland', 'orchard', 'vineyard', 'farmland',
    'meadow', 'heath', 'scrub', 'forest', 'park', 'bare_ground', 'ballast', 'track', 'rail', 'rail_side'}) do
  QUIET.scene['e2rf_' .. kind] = true
end
-- a field's crops (generator.lua FIELD), each along x and along y
local FIELDS = {}
for _, crop in ipairs({'farmland', 'farmland_wheat', 'farmland_stubble', 'farmland_rows'}) do
  FIELDS[#FIELDS + 1], FIELDS[#FIELDS + 2] = crop, crop .. '_y'
end
for _, kind in ipairs(FIELDS) do QUIET.scene['e2rf_' .. kind] = true end
M.QUIET = QUIET
-- the detailed ground the road layer draws. The coarse proxy (e2rf_col_ground) collides instead,
-- so these stay out of the rebuild. Roads, kerbs and sidewalks are not in this set.
local TERRAIN = {}
for _, kind in ipairs({'ground', 'meadow', 'grass', 'grass_dry', 'grass_lush', 'earth', 'park', 'forest',
    'farmland', 'orchard', 'vineyard', 'heath', 'scrub', 'wetland', 'bare_ground', 'beach', 'bare_rock',
    'scree', 'sand', 'desert', 'dune', 'steppe', 'dry_grass', 'tundra', 'alpine', 'snow', 'snow_edge', 'mud'}) do
  TERRAIN['e2rf_' .. kind] = true
end
for _, kind in ipairs(FIELDS) do TERRAIN['e2rf_' .. kind] = true end

-- true when no mesh of a near object ('road' or 'scene' layer) needs collision
function M.quiet(meshes, layer)
  local set = QUIET[layer]
  if not set or not meshes or #meshes == 0 then return false end
  for _, mesh in ipairs(meshes) do
    local name = mesh.material or ''
    -- the proxies are the collision; a facade wall (e2rf_wall_*) is drawn, the shell collides
    -- (col_ground, col_bldg and the grounds a universe is felt by: col_snow, col_sand, col_mud)
    if name:sub(1, 9) == 'e2rf_col_' then return false end
    -- (mesh.quiet: drawn by a building whose shell and roof are in the proxies)
    local skip = mesh.quiet or set[name]
      or (layer == 'road' and (TERRAIN[name] or name:sub(1, 9) == 'e2rf_cut_' or name:sub(1, 7) == 'e2rf_s2'))
      or (layer == 'scene' and name:sub(1, 10) == 'e2rf_wall_')
    if not skip then return false end
  end
  return true
end

-- A far tile is met as its ground and its roads. true for an object of it that is only drawn:
-- its trees' cards (item.cards: two crossed sheets as wide as the tree is tall, 16-22 m, mostly
-- clear, and a rebuild takes a sheet whole: a street tree's card was a wall across the street
-- nobody could see), and what the generator marked where it made it (mesh.quiet on every mesh:
-- the boxes of the buildings, fences and rails, the collector's hooks.drawn).
function M.drawn(item, meshes)
  if item and item.cards then return true end
  if not meshes or #meshes == 0 then return false end
  for _, mesh in ipairs(meshes) do
    if not mesh.quiet then return false end
  end
  return true
end

-- is a proxy cell {ix, iy, size} within `ring` cells of a focus point (1, its 3x3, when not given);
-- slot: a point's own ring where it has one (q[slot], below 0: the point wants none)
function M.nearCell(cell, points, ring, slot)
  if not cell then return false end
  if not points or #points == 0 then return true end
  local size = cell[3] or 64
  if size < 1 then size = 64 end
  ring = ring or 1
  for _, q in ipairs(points) do
    local r = slot and q[slot] or ring
    if r >= 0 then
      local cx, cy = math.floor(q[1] / size), math.floor(q[2] / size)
      if math.abs(cx - cell[1]) <= r and math.abs(cy - cell[2]) <= r then return true end
    end
  end
  return false
end

-- distance from (x, y) to the owner's tile square; nil for owners without a tile
local function reach(owner, x, y, size)
  if not (owner.i and owner.j) then return nil end
  local x0, y0 = owner.i * size, owner.j * size
  local dx = math.max(x0 - x, 0, x - (x0 + size))
  local dy = math.max(y0 - y, 0, y - (y0 + size))
  return math.sqrt(dx * dx + dy * dy)
end

-- points: {x, y, want, keep, sceneWant, sceneKeep} for the car or the camera, a parked car and
-- every vehicle. A tile without collision within `want` of one asks for a rebuild; a rebuild keeps
-- the tiles within `keep`, so the next one is due only after the car has covered keep - want.
-- The solid scene of a near tile (walls, fences: tracked with layer 'scene') has its own pair, slots
-- 5 and 6 (keep when a point has none; below 0: none): at speed the car reaches buildings only on
-- its own tile and the next, and they were 2/3 of a city rebuild's triangles.
function M.within(owner, points, size, slot)
  for _, q in ipairs(points) do
    local d = reach(owner, q[1], q[2], size)
    if d ~= nil and d <= q[slot] then return true end
  end
  return false
end

-- does the owner's collision stay in a rebuild (no points: every live tile's does)
function M.solid(owner, points, size)
  if owner.dropped or owner.horizon then return false end
  return #points == 0 or M.within(owner, points, size, 4)
end

-- does the owner's solid scene stay as well
function M.sceneSolid(owner, points, size)
  if not M.solid(owner, points, size) then return false end
  if #points == 0 then return true end
  for _, q in ipairs(points) do
    local d = reach(owner, q[1], q[2], size)
    if d ~= nil and d <= (q[6] or q[4]) then return true end
  end
  return false
end

function M.new()
  local self = {owners = {}, activeProxies = {}, lastHidden = 0, lastSolid = 0, lastScenes = 0}

  -- Tile-level collision can already be marked ready while a later proxy cell was
  -- excluded from the last rebuild. Ask again when a focus approaches that cell.
  function self:missingProxies(points)
    for owner in pairs(self.owners) do
      if not owner.dropped and owner.proxyIds then
        for _, id in ipairs(owner.proxyIds) do
          if not self.activeProxies[id] and M.nearCell(owner.proxyCell[id], points, M.WANT_RING, 7) then
            -- (and the first point it is near: 1 the car, then the others, world.lua collisionPoints)
            for k, q in ipairs(points) do
              if M.nearCell(owner.proxyCell[id], {q}, M.WANT_RING, 7) then return true, k end
            end
            return true
          end
        end
      end
    end
    return false
  end

  -- owner: a near tile {i, j}, a far tile {i, j, far = true} or a horizon block {horizon = true};
  -- dropped owners (owner.dropped) are graves until the engine has deleted their objects
  -- triangles, layer (optional): what a rebuild keeps, for the automation report (lastKept)
  -- cell: {ix, iy, size} of an invisible proxy mesh (kept only in the 3x3 round the car)
  function self:track(owner, id, quiet, triangles, layer, cell)
    if cell then
      local list = owner.proxyIds
      if not list then list = {}; owner.proxyIds = list end
      list[#list + 1] = id
      local cells = owner.proxyCell
      if not cells then cells = {}; owner.proxyCell = cells end
      cells[id] = cell
      self.owners[owner] = true
      return
    end
    local key = quiet and 'quietIds' or (layer == 'scene' and 'sceneIds') or 'solidIds'
    local list = owner[key]
    if not list then list = {}; owner[key] = list end
    list[#list + 1] = id
    self.owners[owner] = true
    if not quiet and triangles then
      local kept = owner.solidTris or {}
      owner.solidTris = kept
      local slot = layer or (owner.horizon and 'horizon') or (owner.far and 'far') or 'other'
      kept[slot] = (kept[slot] or 0) + triangles
    end
  end

  local function hide(ids, find, hidden)
    if not ids then return 0 end
    local n, k, live = #ids, 1, 0
    while k <= n do
      local obj = find(ids[k])
      if obj then
        if not obj:isHidden() then obj:setHidden(true); hidden[#hidden + 1] = obj end
        live, k = live + 1, k + 1
      else
        ids[k] = ids[n]; ids[n] = nil; n = n - 1
      end
    end
    return live
  end

  -- find(id) -> object or nil; reload() runs the engine rebuild. Everything hidden here is
  -- shown again even when reload() fails, so a failed rebuild cannot blank the world.
  -- does the last rebuild's ring take the cell of `size` m at (x, y): a road met through its cells'
  -- proxies (tileshapes.lua CELLS) has ground there only then, and a car parked there needs it. By
  -- the rule the rebuild kept its proxies with (KEEP_RING, the points' own rings), not by the
  -- proxies it found: a cell with no road of its own is as near as its neighbours. nil: no rebuild.
  function self:cellActive(x, y, size)
    if not self.keptPoints then return nil end
    size = size or 64
    return M.nearCell({math.floor(x / size), math.floor(y / size), size}, self.keptPoints, M.KEEP_RING, 8)
  end

  function self:rebuild(points, size, find, reload)
    local hidden, opened, solid, scenes, kept, active = {}, {}, 0, 0, {}, {}
    for owner in pairs(self.owners) do
      if owner.proxyIds then
        local cells, n, k = owner.proxyCell, #owner.proxyIds, 1
        while k <= n do
          local id = owner.proxyIds[k]
          local obj = find(id)
          if obj then
            if not owner.dropped and M.nearCell(cells and cells[id], points, M.KEEP_RING, 8) then
              active[id] = true
              if obj:isHidden() then obj:setHidden(false); opened[#opened + 1] = obj end
            elseif not obj:isHidden() then
              obj:setHidden(true)
            end
            k = k + 1
          else
            owner.proxyIds[k] = owner.proxyIds[n]
            owner.proxyIds[n] = nil
            if cells then cells[id] = nil end
            n = n - 1
          end
        end
      end
      local live = hide(owner.quietIds, find, hidden)
      local tris = owner.solidTris or {}
      if M.solid(owner, points, size) then
        solid = solid + 1
        live = live + #(owner.solidIds or {})
        for slot, n in pairs(tris) do
          if slot ~= 'scene' then kept[slot] = (kept[slot] or 0) + n end
        end
      else
        live = live + hide(owner.solidIds, find, hidden)
      end
      if owner.sceneIds then
        if M.sceneSolid(owner, points, size) then
          scenes = scenes + 1
          live = live + #owner.sceneIds
          kept.scene = (kept.scene or 0) + (tris.scene or 0)
        else
          live = live + hide(owner.sceneIds, find, hidden)
        end
      end
      live = live + #(owner.proxyIds or {})
      if owner.dropped and live == 0 then self.owners[owner] = nil end
    end
    local ok, err = pcall(reload)
    for k = 1, #opened do opened[k]:setHidden(true) end
    for k = 1, #hidden do hidden[k]:setHidden(false) end
    self.lastHidden, self.lastSolid, self.lastScenes, self.lastKept = #hidden, solid, scenes, kept
    if not ok then error(err, 0) end
    -- (a copy: the caller's list of points is its own, cellActive)
    local keptPoints = {}
    for k, q in ipairs(points) do keptPoints[k] = q end
    self.activeProxies, self.keptPoints = active, keptPoints
    return #hidden
  end

  return self
end

return M
