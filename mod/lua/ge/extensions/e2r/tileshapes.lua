-- A layer's ProceduralMesh items packed into compiled shapes (cdae.lua): the drawn geometry of a
-- tile as a few TSStatic instead of ~140 ProceduralMesh. Runs where the tile is built (a worker
-- VM); the game thread only loads the files.
--
-- A mesh goes into a shape of its collision class, as collision.lua sorts ProceduralMesh:
--   solid: what the car can meet (roads, kerbs, the scene's walls, a far tile's ground and roads). A TSStatic
--     with collisionType 'Visible Mesh Final', tracked by collision.lua like the meshes it replaces.
--   quiet: drawn only (markings, covers, the detailed ground over its proxy). collisionType 'None',
--     so a rebuild never has to hide it.
-- A class is cut into files of MATERIALS materials and TRIANGLES triangles at most. The engine
-- takes a new shape file in one frame: ~8 ms, ~1.1 ms for each of its materials and ~0.12 ms for
-- each thousand triangles (out/perf 28.11, 355 shape frames of four drives through Kyiv), and the
-- shadows drawn again, ~9 ms. A town scene's hundred materials in one file held a frame for
-- 110-230 ms (23.11, the first drive with the pool); twelve at a time held one ~28 ms, but a
-- building kit's walls are 150-230 000 triangles of a tile in twelve materials, a 56-70 ms frame.
-- So a class's meshes go into files by material (in the order the materials are met: a
-- material's meshes together), a new file when one is full.
-- A horizon block is never met by a car: it is quiet whole. A far tile's tree cards and a layer's
-- decor are shapes of their own, with the item's mark (world.lua keeps each in its own group: the
-- cards outlive the far ground until the near tile's crowns are planted). A near tile's lattice land
-- under the engine's terrain block (item.land, generator.lua options.groundBlock) is shapes of its
-- own too, 'land' and 'landdecor': world.lua hides them while the block holds the tile.
-- Left as they are: the invisible collision proxies of a near tile (each its own cell, shown only
-- for a rebuild round the car) and a mesh something addresses by itself (a traffic light's lens).
local M = {}
local cdae = require('ge/extensions/e2r/cdae')
local collision = require('ge/extensions/e2r/collision')

M.MATERIALS = 8
M.TRIANGLES = 50000   -- a mesh over it goes whole into a file of its own

-- A material with few triangles in a layer stays meshes (ProceduralMesh items), not a file's part.
-- In the game (out/perf probe-vcol and probe-procview, 29.11, Vulkan) a ProceduralMesh decoded from
-- a worker's bytes costs ~1 ms + ~2.6 us a triangle and no RenderShadows, one material or seven;
-- a new shape file 2.8 ms + 1.25 ms a material + 0.13 ms a thousand triangles and ~15 ms of
-- RenderShadows in its frame. A far tile was ~7 files of ~7 materials, 41 of its ~45 materials
-- under 1000 triangles (the boxes of its buildings in the near walls' own materials), and a town
-- scene 64 of its 75 (research/perf/layer_items.py): most of a drive's shape frames. CUT[layer]:
-- the triangles a material must have in the layer to go into files (nil: all do); BIN: the
-- triangles of one ProceduralMesh at most (a bigger mesh is one of its own).
-- OFF: driven it was worse (out/perf p31 with far tiles as meshes, p32 near layers only, against
-- p29). A drawn ProceduralMesh joins be:reloadCollision unless hidden (a quiet shape is
-- collisionType None), and the physics after each rebuild held 55 frames a drive over 100 ms
-- (PhysicsAndVLUA, p32: 0 in p29); and every frame drew them dearer (FramePresent 0.14 -> 0.65 ms a
-- frame with the near ones, 1.7-2.1 with the far ones: the median frame 12.3 -> 14-16.5 ms).
-- And p41 (29.11): every drawn mesh of the near layers as meshes, without hulls (world.lua quietPM,
-- collisionType None), was far worse: the median frame 11.5 -> 23.5 ms, 92 % of frames over 16.7 ms.
-- GE Lua 5.6 -> 14.7 ms a frame: decoding ~11M triangles into tables (bridge_codec) and createMesh
-- (~1.6 us a triangle), and the collector after them (gc.lua 5.6 ms a frame, LuaGC 3 ms); FramePresent
-- 0.12 -> 1.14 ms. A file loads in the engine, off our heap: the files stay.
-- p42 (29.11): only the near layers' small materials (under 1000 triangles in the layer: ~64 of a town
-- scene's 75, ~17 % of its triangles) as meshes without hulls (world.lua quietPM): near files 3x
-- fewer (shape frames 1901 -> 1459 a drive, over 33 236 -> 128), but every frame dearer: FramePresent
-- 0.12 -> 0.82 ms, RenderShadows 1.72 -> 2.32, the median frame 11.5 -> 14, frames over 16.7 ms
-- 15.7 -> 24.1 %, collision rebuilds over 50 ms 4 -> 31. A drawn ProceduralMesh costs each frame;
-- far cards or horizon blocks as meshes would too. Off.
M.CUT = {}
M.BIN = 1500

-- A far tile's walls in a few materials (research/perf/far_palette.py): at its distance a wall is its
-- mean colour and the size of its pattern, so the planet's walls of one pattern size are drawn in one
-- material, each mesh in its own material's mean colour as vertex colours (cdae.lua; a vertColor
-- material multiplies them in). A far tile was ~7 files of ~45 materials, ~38 of them its buildings'
-- walls; a new file costs the game ~1 ms a material (out/perf probe-matcost). The planet's
-- far_palette.json: {material: [base, {r, g, b, a}]}; PALETTE = false: none (the files as before).
M.PALETTE_FILE = '/earthng/planet/far_palette.json'
M.PALETTE_LAYERS = {far = true, horizon = true}
-- A near layer's colour variants (research/perf/near_palette.py): the planet's materials that differ only
-- in colour (house walls, roofs, kit walls, cladding, doors: 250 in 64 sets), each drawn as its set's one
-- material in its own colour as vertex colours, the same texture under the same factor. A town scene
-- tile was ~9 files of ~72 materials. near_palette.json: as far_palette.json; NEAR_PALETTE = false: none.
M.NEAR_PALETTE_FILE = '/earthng/planet/near_palette.json'
M.NEAR_PALETTE_LAYERS = {road = true, scene = true}
local function readPalette(path)
  local ok, t = pcall(function() return jsonReadFile and jsonReadFile(path) end)
  return ok and type(t) == 'table' and next(t) ~= nil and t or false
end
function M.palette(layer)
  if layer and M.NEAR_PALETTE_LAYERS[layer] then
    if M.NEAR_PALETTE == nil then M.NEAR_PALETTE = readPalette(M.NEAR_PALETTE_FILE) end
    return M.NEAR_PALETTE
  end
  if M.PALETTE == nil then M.PALETTE = readPalette(M.PALETTE_FILE) end
  return M.PALETTE
end

-- What the car meets of a near layer, in the invisible proxies of 64 m cells instead of the drawn
-- files: the drawn meshes go into the quiet files, and each of their triangles into the proxy of the
-- cell its middle is in (the same triangles, the same materials, so the same ground under the
-- wheels), joined to the ground's proxy of that cell where there is one. A rebuild then takes the
-- cells round the car (collision.lua KEEP_RING) instead of whole 500 m tiles: out/perf p20-p23 kept
-- 100-200k road triangles a rebuild from 3-7 tiles (curb 40 %, verge 37 %), 26-36 ms and ~20 ms of
-- physics the next frame, the most of the drive's frames over 50 ms. CELLS[layer] = the cell size.
M.CELLS = {road = 64, scene = 64}
local ffi = require('ffi')
local FACE
do
  pcall(ffi.cdef, 'typedef struct { int32_t v, n, u; } e2r_face_t; typedef struct { double u, v; } e2r_uv_t;')
  local ok, ct = pcall(ffi.typeof, 'e2r_face_t')
  FACE = ok and ct or function(v, n, u) return {v = v, n = n, u = u} end
end
-- cells[key] = {cell = {ix, iy, size}, meshes = {material -> mesh}, order = {materials}, triangles}
local function toCells(cells, it, meshes, origin, size, pause)
  local ox, oy, oz = it.pos[1], it.pos[2], it.pos[3] or 0
  -- (the proxies stand at the layer's origin, as the ground's do)
  local dx, dy, dz = ox - origin[1], oy - origin[2], oz - (origin[3] or 0)
  local floor = math.floor
  for m = 1, #meshes do
    local mesh = meshes[m]
    local verts, normals, faces, material = mesh.verts, mesh.normals, mesh.faces, mesh.material or ''
    for f = 1, #faces - 2, 3 do
      local fa, fb, fc = faces[f], faces[f + 1], faces[f + 2]
      local a, b, c = verts[fa.v + 1], verts[fb.v + 1], verts[fc.v + 1]
      local ix = floor(((a.x + b.x + c.x) / 3 + ox) / size)
      local iy = floor(((a.y + b.y + c.y) / 3 + oy) / size)
      local key = ix * 65536 + iy
      local cell = cells[key]
      if not cell then
        cell = {cell = {ix, iy, size}, meshes = {}, order = {}, triangles = 0}
        cells[key] = cell
      end
      local out = cell.meshes[material]
      if not out then
        out = {verts = {}, normals = {}, uvs = {mesh.uvs[1] or {u = 0, v = 0}}, faces = {}, material = material}
        cell.meshes[material] = out
        cell.order[#cell.order + 1] = material
      end
      -- (the index maps are the source mesh's: two meshes of one material in a cell number their
      -- corners each from 0, and one map for both joined the second's faces to the first's corners,
      -- long slivers across the road that stopped the car dead, out/perf p25)
      if out.src ~= mesh then out.src, out.vmap, out.nmap = mesh, {}, {} end
      local of = out.faces
      for k = 0, 2 do
        local face = faces[f + k]
        local v = out.vmap[face.v]
        if not v then
          local p = verts[face.v + 1]
          if dx ~= 0 or dy ~= 0 or dz ~= 0 then
            -- (a vertex of the same type as the mesh's: the codec sends an array of one cdata type whole)
            p = type(p) == 'cdata' and ffi.typeof(p)(p.x + dx, p.y + dy, p.z + dz) or {x = p.x + dx, y = p.y + dy, z = p.z + dz}
          end
          out.verts[#out.verts + 1] = p
          v = #out.verts - 1
          out.vmap[face.v] = v
        end
        local n = out.nmap[face.n]
        if not n then
          out.normals[#out.normals + 1] = normals[face.n + 1]
          n = #out.normals - 1
          out.nmap[face.n] = n
        end
        of[#of + 1] = FACE(v, n, 0)
      end
      cell.triangles = cell.triangles + 1
      if pause and f % 3000 == 1 then pause() end
    end
  end
end

-- file(name) -> the path the shape `name` (solid, solid2, quiet, ...) is written to
-- write(path, bytes) puts the bytes there
-- Replaces the packed items of the layer by 'shape' items. Returns what was packed: {shapes,
-- triangles, objects (the ProceduralMesh the shapes stand for), bytes, left (meshes kept)}.
function M.pack(manifest, layer, file, write, pause)
  local items = manifest and manifest.items
  if type(items) ~= 'table' then return nil end
  local distant = layer == 'far' or layer == 'horizon'
  local groups, order, shapes, kept = {}, {}, {}, {}
  local stats = {shapes = 0, triangles = 0, objects = 0, bytes = 0, left = 0, cells = 0, cellTriangles = 0, procs = 0,
    procTriangles = 0}
  local origin
  local cellSize = not distant and M.CELLS and M.CELLS[layer]
  local cells = cellSize and {} or nil
  local palette = (M.PALETTE_LAYERS[layer] or M.NEAR_PALETTE_LAYERS[layer]) and M.palette(layer) or nil
  for _, it in ipairs(items) do
    local meshes = it.kind == 'proc' and it.meshes
    local lens = false
    if meshes then
      for k = 1, #meshes do if meshes[k].lens then lens = true end end
    end
    -- (a mesh the world shows at night only, YARD.glow: an object of its own to hide by day)
    if not meshes or it.proxy or lens or it.lens or it.night or type(it.pos) ~= 'table' then
      kept[#kept + 1] = it
      if meshes then stats.left = stats.left + 1 end
    else
      -- (a far tile: its ground and roads are met, its cards and what stands on it are drawn)
      local class = (layer == 'horizon' or (distant and collision.drawn(it, meshes)) or (not distant and not it.forceCollision
        and collision.quiet(meshes, it.layer or layer))) and 'quiet' or 'solid'
      local variant = it.cards and 'cards' or (it.land and (it.decor and 'landdecor' or 'land'))
        or (it.decor and 'decor' or '')
      origin = origin or it.pos
      -- (met through the cells' proxies, drawn with the quiet ones: M.CELLS)
      if cells and class == 'solid' then
        toCells(cells, it, meshes, origin, cellSize, pause)
        class = 'quiet'
      end
      local dx, dy, dz = it.pos[1] - origin[1], it.pos[2] - origin[2], (it.pos[3] or 0) - (origin[3] or 0)
      local name = variant == '' and class or (class .. '_' .. variant)
      local g = groups[name]
      if not g then
        g = {name = name, class = class, variant = variant, of = {}, mats = {}}
        groups[name] = g
        order[#order + 1] = g
      end
      for k = 1, #meshes do
        local mesh = meshes[k]
        local material = mesh.material or ''
        local pal = palette and palette[material]
        if pal then
          -- (paletteFrom: the member, for a mesh that goes to a ProceduralMesh bin, which takes no colours)
          mesh.paletteFrom = mesh.paletteFrom or mesh.material
          material = pal[1]
          mesh.material, mesh.color = material, pal[2]
        end
        local list = g.of[material]
        if not list then list = {}; g.of[material] = list; g.mats[#g.mats + 1] = material end
        list[#list + 1] = {mesh, dx, dy, dz}
      end
      stats.objects = stats.objects + 1
      if pause then pause() end
    end
  end
  -- the layer's triangles by material (M.CUT)
  local cut = M.CUT and M.CUT[layer]
  local layerTris
  if cut then
    layerTris = {}
    for _, g in ipairs(order) do
      for _, material in ipairs(g.mats) do
        local n = 0
        for _, e in ipairs(g.of[material]) do n = n + #e[1].faces / 3 end
        layerTris[material] = (layerTris[material] or 0) + n
      end
    end
  end
  -- a few-triangle material's meshes into the ProceduralMesh bins of their class, at the origin
  local bins, binOrder = {}, {}
  local function toBin(g, e, material)
    local mesh, dx, dy, dz = e[1], e[2], e[3], e[4]
    local tris = #mesh.faces / 3
    local b = bins[g.name]
    if not b or (b.triangles > 0 and b.triangles + tris > M.BIN) then
      b = {g = g, meshes = {}, mats = {}, has = {}, triangles = 0, n = (b and b.n or 0) + 1}
      bins[g.name] = b
      binOrder[#binOrder + 1] = b
    end
    -- (a palette's member in its own material: createMesh takes no vertex colours, and a mesh pays
    -- nothing a material)
    if mesh.paletteFrom then material = mesh.paletteFrom; mesh.material, mesh.color = material, nil end
    local out = mesh
    if dx ~= 0 or dy ~= 0 or dz ~= 0 then
      local verts = {}
      for k = 1, #mesh.verts do
        local p = mesh.verts[k]
        verts[k] = type(p) == 'cdata' and ffi.typeof(p)(p.x + dx, p.y + dy, p.z + dz) or {x = p.x + dx, y = p.y + dy, z = p.z + dz}
        if pause and k % 4096 == 0 then pause() end
      end
      out = {verts = verts, normals = mesh.normals, uvs = mesh.uvs, faces = mesh.faces, material = mesh.material,
        quiet = mesh.quiet}
    end
    -- (a quiet class is only drawn: collision.lua quiet/drawn read mesh.quiet; a near layer's
    -- solid meshes went to its cells' proxies above)
    if g.class == 'quiet' then out.quiet = true end
    b.meshes[#b.meshes + 1] = out
    if not b.has[material] then b.has[material] = true; b.mats[#b.mats + 1] = material end
    b.triangles = b.triangles + tris
  end
  -- each class's materials into files, a material's meshes together
  for _, g in ipairs(order) do
    local b, parts = nil, 0
    for _, material in ipairs(g.mats) do
      if layerTris and layerTris[material] < cut then
        for _, e in ipairs(g.of[material]) do toBin(g, e, material) end
        if pause then pause() end
      else
        for _, e in ipairs(g.of[material]) do
          local tris = #e[1].faces / 3
          if not b or (b.triangles > 0 and b.triangles + tris > M.TRIANGLES)
              or (not b.has[material] and #b.mats >= M.MATERIALS) then
            parts = parts + 1
            b = {name = parts == 1 and g.name or (g.name .. parts), class = g.class, variant = g.variant,
              shape = cdae.builder(), mats = {}, has = {}, triangles = 0, matTris = {}}
            shapes[#shapes + 1] = b
          end
          if not b.has[material] then b.has[material] = true; b.mats[#b.mats + 1] = material end
          local added = b.shape:add(g.class, e[1], e[2], e[3], e[4], pause)
          b.triangles = b.triangles + added
          -- (a solid file's triangles by material: what the collision rebuilds carry, world.lua report)
          if g.class == 'solid' then b.matTris[material] = (b.matTris[material] or 0) + added end
          if pause then pause() end
        end
      end
    end
  end
  for _, b in ipairs(binOrder) do
    kept[#kept + 1] = {kind = 'proc', name = string.format('e2rp_%s_%s_%s%d', manifest.key or '', layer, b.g.name, b.n),
      pos = origin, meshes = b.meshes, triangles = b.triangles, mats = b.mats, layer = layer,
      cards = b.g.variant == 'cards' or nil, decor = (b.g.variant == 'decor' or b.g.variant == 'landdecor') or nil,
      land = (b.g.variant == 'land' or b.g.variant == 'landdecor') or nil}
    stats.procs, stats.procTriangles = (stats.procs or 0) + 1, (stats.procTriangles or 0) + b.triangles
  end
  if cells then
    -- the cells' proxies: into the ground's proxy of the cell where the layer has one, else their own
    -- (only a proxy of the same cell size: the road's ground proxies are 128 m cells, generator.lua)
    local byCell = {}
    for _, it in ipairs(kept) do
      if it.proxy and it.cell and it.cell[3] == cellSize and it.kind == 'proc' and it.meshes then
        byCell[it.cell[1] * 65536 + it.cell[2]] = it
      end
    end
    local keys = {}
    for key in pairs(cells) do keys[#keys + 1] = key end
    table.sort(keys)
    for _, key in ipairs(keys) do
      local cell = cells[key]
      local list, mats = {}, {}
      for _, material in ipairs(cell.order) do
        local mesh = cell.meshes[material]
        mesh.vmap, mesh.nmap, mesh.src = nil, nil, nil
        list[#list + 1], mats[#mats + 1] = mesh, material
      end
      local host = byCell[key]
      if host and host.pos and origin and host.pos[1] == origin[1] and host.pos[2] == origin[2]
          and (host.pos[3] or 0) == (origin[3] or 0) then
        for k = 1, #list do
          host.meshes[#host.meshes + 1] = list[k]
          host.mats = host.mats or {}
          host.mats[#host.mats + 1] = mats[k]
        end
        host.triangles = (host.triangles or 0) + cell.triangles
      else
        kept[#kept + 1] = {kind = 'proc', name = string.format('e2rc_%s_%s_%d_%d', manifest.key or '', layer, cell.cell[1], cell.cell[2]),
          pos = origin, meshes = list, triangles = cell.triangles, mats = mats, layer = layer, proxy = true, cell = cell.cell}
      end
      stats.cells, stats.cellTriangles = stats.cells + 1, stats.cellTriangles + cell.triangles
      if pause then pause() end
    end
  end
  for _, b in ipairs(shapes) do
    -- (the file's pieces, written one after another: write takes a string or a list of them)
    local bytes, size = b.shape:encodeParts(2, pause)
    -- (its tables kept for the next file, cdae.lua spare)
    b.shape:release(pause)
    if bytes then
      local path = file(b.name)
      write(path, bytes, size)
      kept[#kept + 1] = {kind = 'shape', name = 'e2rs_' .. (manifest.key or '') .. '_' .. layer .. '_' .. b.name,
        file = path, pos = origin, solid = b.class == 'solid', triangles = b.triangles, mats = b.mats, layer = layer,
        matTris = b.class == 'solid' and b.matTris or nil,
        cards = b.variant == 'cards' or nil, decor = (b.variant == 'decor' or b.variant == 'landdecor') or nil,
        land = (b.variant == 'land' or b.variant == 'landdecor') or nil}
      stats.shapes, stats.triangles, stats.bytes = stats.shapes + 1, stats.triangles + b.triangles, stats.bytes + size
    end
    if pause then pause() end
  end
  -- (in place: the generator's collector keeps the list it filled, generator.lua collector, and a
  -- build stopped after its scene, tileworker.lua park, held every packed mesh through it: 45-60 MB
  -- a parked tile, ~60 ms more of the engine's full collection of the VM, research/perf/park_census.py)
  for k = #items, 1, -1 do items[k] = nil end
  for k = 1, #kept do items[k] = kept[k] end
  return stats
end

return M
