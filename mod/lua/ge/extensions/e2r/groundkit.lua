-- The ground from the game's ready-made pieces.
--
-- A level of the game has no modelled ground: its land is one height map, and what makes it read
-- as ground from a metre away is laid over it from a small library. Snowy Mountain (0.41), Johnson
-- Valley and the Cliff all do it with the same forty stones, read from their own files:
--   * pebbles and fist-sized stones (0.1-0.5 m) are the engine's ground cover on the rocky layers
--     of the terrain (the levels' `Ground_cover_rocks`: up to 122 000 of them within 70 m, placed
--     and culled by the engine): turf.lua M.STONES puts those definitions on our bare layers;
--   * stones, boulders and blocks (1-5 m), flat outcrops, sheets of rubble and the rock sheets of a
--     cliff are single copies pushed into the land, the larger ones up to five times their size
--     (Snowy Mountain: 500 of them, 43 sheets of rubble). Those are this file's.
-- Nothing is computed for a piece but where it lies: the generator names a shape of the game's own
-- files, and the Forest draws its copies with the levels of detail and the collision its makers gave
-- it. Three families of the same shapes: `plain` (Johnson Valley's grey granite, in 0.40 too),
-- `moss` and `snow` (0.41's shared library).
--
-- M.lay is pure: the generator gives it the land (generator.lua VEG.kitLay).

local M = {}

local JV = '/levels/johnson_valley/art/shapes/rocks/'
local SM = '/assets/meshes/rocks/snowy_mountain/'
M.FAMILY = {
  plain = {dir = JV},
  moss = {dir = SM .. 's_rocks_desert_moss/', probe = 's_rocks_desert_medium_03'},
  snow = {dir = SM .. 's_rocks_desert_snow/', probe = 's_rocks_desert_medium_03'},
}
-- The two families' materials are defined by the Snowy Mountain level only, in a file that also
-- defines Johnson Valley's `rocks_desert_ca` anew (a washed copy): world.lua takes these two
-- definitions out of it and leaves the name the deserts use alone.
M.MATERIALS = {file = '/levels/snowy_mountain/art/shapes/rocks/main.materials.json',
  names = {'rocks_desert_ca_moss', 'rocks_desert_ca_snow'}}

-- A shape: how far it reaches under and over its origin (m, measured from the files), and how far
-- round it. `own`: the plain family alone has it, or alone is used: the flat outcrops and the low
-- heap of the moss and snow families carry a billboard their plain ones do not, so no shipped imposter can be
-- laid for them (M.seedImposters) and the engine rendered theirs at the landing (17.12).
M.SHAPE = {
  s_rocks_desert_low_tiny = {low = -.1, high = .4, reach = 4},
  s_rocks_desert_low_small = {low = -1.5, high = .6, reach = 6.5, own = true},
  s_rocks_desert_low_flat_01 = {low = -1.5, high = .5, reach = 2.8, own = true},
  s_rocks_desert_low_flat_02 = {low = -3.4, high = .5, reach = 4.5, own = true},
  s_rocks_desert_huge_sheet_1 = {low = -2.3, high = 1.3, reach = 5.5, own = true},
  s_rocks_desert_huge_sheet_2 = {low = -2.9, high = 2.6, reach = 5.5, own = true},
  s_rocks_desert_huge_sheet_3 = {low = -3.1, high = 1.2, reach = 4.5, own = true},
  s_rocks_desert_collection_01 = {low = -2.1, high = 1.6, reach = 3.3, own = true},
  s_rocks_desert_collection_02 = {low = -.9, high = .8, reach = 2.5, own = true},
  s_rocks_desert_collection_03 = {low = -1.4, high = .9, reach = 2.6, own = true},
  s_rocks_desert_large_02 = {low = -2.1, high = 2.3, reach = 2.1},
  s_rocks_desert_large_03 = {low = -1.5, high = 1.5, reach = 2.4},
  s_rocks_desert_large_04 = {low = -1.5, high = 1.5, reach = 2},
  s_rocks_desert_large_05 = {low = -1.7, high = 1.8, reach = 1.7},
  s_rocks_desert_large_06 = {low = -1.4, high = 1.3, reach = 1.6},
  s_rocks_desert_large_07 = {low = -1, high = .9, reach = 1.6},
  s_rocks_desert_medium_01 = {low = -1, high = 1.1, reach = 1.1},
  s_rocks_desert_medium_02 = {low = -1, high = 1, reach = 1.2},
  s_rocks_desert_medium_03 = {low = -.7, high = .7, reach = 1},
  s_rocks_desert_medium_04 = {low = -.7, high = .9, reach = .8},
  s_rocks_desert_medium_05 = {low = -.7, high = .8, reach = .7},
  s_rocks_desert_small_01 = {low = -.5, high = .5, reach = .6},
  s_rocks_desert_small_02 = {low = -.4, high = .5, reach = .5},
  s_rocks_desert_small_03 = {low = -.4, high = .5, reach = .5},
  s_rocks_desert_small_04 = {low = -.3, high = .4, reach = .5},
  s_rocks_desert_small_05 = {low = -.3, high = .3, reach = .6},
  s_rocks_desert_small_06 = {low = -.3, high = .4, reach = .5},
}
-- What a piece is. `lie`: it is laid on the land as the land lies, its origin at the ground (the
-- makers modelled these with their foot under the origin); the others stand in it, `sink` of
-- their height under the ground, tipped any way by up to `tilt` deg. `still`: nothing to drive
-- into, so no collision (a sheet of rubble is 0.4 m of pebbles). (17.12) The small stones and the
-- rock sheets too: every tile's arrival rebuilds the static collision of all the near world, and
-- with the kit those rebuilds led 73 of the A82 drive's frames over 33 ms, none without it (three
-- replay pairs, frames over 33 ms 38 -> 69). Of a Glen Coe tile's 500 solid pieces 290 were stones
-- of 0.3-0.5 m and 18 sheets lying on a crag's face, where no car drives.
M.PIECE = {
  rubble = {shapes = {'s_rocks_desert_low_tiny'}, lie = true, still = true},
  field = {shapes = {'s_rocks_desert_low_small'}, lie = true},
  slab = {shapes = {'s_rocks_desert_low_flat_01', 's_rocks_desert_low_flat_02'}, lie = true},
  sheet = {shapes = {'s_rocks_desert_huge_sheet_1', 's_rocks_desert_huge_sheet_2', 's_rocks_desert_huge_sheet_3'}, lie = true, still = true},
  heap = {shapes = {'s_rocks_desert_collection_01', 's_rocks_desert_collection_02', 's_rocks_desert_collection_03'}, lie = true},
  block = {shapes = {'s_rocks_desert_large_02', 's_rocks_desert_large_03', 's_rocks_desert_large_04',
    's_rocks_desert_large_05', 's_rocks_desert_large_06', 's_rocks_desert_large_07'}, sink = .4, tilt = 20},
  boulder = {shapes = {'s_rocks_desert_medium_01', 's_rocks_desert_medium_02', 's_rocks_desert_medium_03',
    's_rocks_desert_medium_04', 's_rocks_desert_medium_05'}, sink = .35, tilt = 35},
  stone = {shapes = {'s_rocks_desert_small_01', 's_rocks_desert_small_02', 's_rocks_desert_small_03',
    's_rocks_desert_small_04', 's_rocks_desert_small_05', 's_rocks_desert_small_06'}, sink = .3, tilt = 50, still = true},
}
-- Where the pieces lie: a kind of ground -> its layers, the large first (a tile's count is capped,
-- and what is left out is the small). A layer is a lattice of `cell` m over the world, a piece in
-- `chance` of its cells, `scale` times its size. `steep`: only on ground at least so steep (deg);
-- `gentle`: only on ground no steeper. The densities are chosen by eye against the levels'.
M.RULES = {
  -- loose stone under a rock wall: sheets of rubble, stones and boulders that came down, a block
  scree = {
    {piece = 'block', cell = 46, chance = .4, scale = {.8, 1.6}},
    {piece = 'field', cell = 34, chance = .4, scale = {.8, 1.2}, gentle = 32},
    {piece = 'heap', cell = 30, chance = .35, scale = {.7, 1.2}, gentle = 35},
    {piece = 'boulder', cell = 19, chance = .55, scale = {.7, 1.5}},
    {piece = 'rubble', cell = 13, chance = .5, scale = {.8, 1.4}, gentle = 38},
    {piece = 'stone', cell = 11, chance = .5, scale = {.7, 1.4}},
  },
  -- a rock face: its sheets, blocks grown into it, an outcrop
  rock = {
    {piece = 'sheet', cell = 17, chance = .6, scale = {1.3, 2.6}, steep = 30},
    {piece = 'block', cell = 21, chance = .5, scale = {1.2, 3}, sink = .5},
    {piece = 'slab', cell = 20, chance = .45, scale = {1, 2}},
    {piece = 'boulder', cell = 24, chance = .4, scale = {.8, 1.6}, gentle = 45},
    {piece = 'rubble', cell = 22, chance = .35, scale = {.9, 1.4}, gentle = 35},
  },
  -- a slope too steep for a meadow: outcrops through thin soil, stones
  rocky = {
    {piece = 'slab', cell = 26, chance = .45, scale = {.8, 1.5}},
    {piece = 'block', cell = 48, chance = .35, scale = {.8, 1.5}, sink = .5},
    {piece = 'boulder', cell = 26, chance = .45, scale = {.7, 1.4}},
    {piece = 'rubble', cell = 24, chance = .35, scale = {.8, 1.2}, gentle = 38},
    {piece = 'stone', cell = 15, chance = .45, scale = {.7, 1.3}},
  },
  -- an alpine meadow, the tundra: a stone in the turf here and there
  alp = {
    {piece = 'boulder', cell = 55, chance = .4, scale = {.7, 1.4}, sink = .45},
    {piece = 'slab', cell = 70, chance = .3, scale = {.6, 1}},
    {piece = 'stone', cell = 24, chance = .4, scale = {.6, 1.2}, sink = .4},
  },
  -- a desert floor and its washes
  desert = {
    {piece = 'heap', cell = 70, chance = .35, scale = {.7, 1.2}},
    {piece = 'boulder', cell = 42, chance = .4, scale = {.7, 1.5}},
    {piece = 'rubble', cell = 36, chance = .3, scale = {.8, 1.3}, gentle = 25},
    {piece = 'stone', cell = 20, chance = .4, scale = {.6, 1.3}},
  },
  -- a snowfield: what stands out of it
  snow = {
    {piece = 'block', cell = 90, chance = .3, scale = {.8, 1.6}, sink = .55},
    {piece = 'boulder', cell = 50, chance = .3, scale = {.7, 1.4}, sink = .5},
  },
}
-- most: pieces a tile; clear: m between a piece's edge and a road, a wall or water; grip: how much
-- deeper a standing piece sits on a slope (of its height, at 45 deg), so its downhill foot is in
-- the ground; seed: the lattices' own.
M.RULE = {most = 1100, clear = 1.5, grip = .3, seed = 7300}

-- 0-1 of an integer hash
local function unit(h, k) return math.floor(h / k) % 1000 / 1000 end

-- o: rect {x0, y0, x1, y1} (the tile: a piece is its tile's whose origin is in it), ground(x, y),
-- normal(x, y) -> nx, ny, nz of the land, classAt(x, y, slopeDeg) -> a kind of M.RULES and a
-- family of M.FAMILY (nil: nothing lies there), blocked(x, y, r), hash(seed, a, b), families
-- {moss = true, snow = true} that this game has, pause. Returns the pieces:
-- {x, y, z, shape, yaw, pitch, roll, scale, still, piece}.
function M.lay(o)
  local out, R = {}, M.RULE
  local rect, hash = o.rect, o.hash
  local most = o.most or R.most
  -- the layers of every kind, the large pieces of all kinds before the small of any
  local order = {'sheet', 'block', 'field', 'slab', 'heap', 'boulder', 'rubble', 'stone'}
  for index, name in ipairs(order) do
    for kindIndex, kind in ipairs({'rock', 'scree', 'rocky', 'alp', 'desert', 'snow'}) do
      for _, layer in ipairs(M.RULES[kind]) do
        if layer.piece == name then
          local piece, cell = M.PIECE[name], layer.cell
          local seed = R.seed + index * 17 + kindIndex
          for gy = math.floor(rect[2] / cell), math.floor(rect[4] / cell) do
            for gx = math.floor(rect[1] / cell), math.floor(rect[3] / cell) do
              local h = hash(seed, gx, gy)
              local x, y = (gx + .1 + unit(h, 1) * .8) * cell, (gy + .1 + unit(h, 1000) * .8) * cell
              if x >= rect[1] and x < rect[3] and y >= rect[2] and y < rect[4] and unit(h, 1e6) < layer.chance then
                local nx, ny, nz = o.normal(x, y)
                nz = math.max(.05, nz)
                local slope = math.deg(math.acos(math.min(1, nz)))
                local class, family = o.classAt(x, y, slope)
                if class == kind and slope >= (layer.steep or 0) and slope <= (layer.gentle or 90) then
                  local h2 = hash(seed + 500, gx, gy)
                  local shapeName = piece.shapes[h2 % #piece.shapes + 1]
                  local S = M.SHAPE[shapeName]
                  local scale = layer.scale[1] + unit(h2, 7) * (layer.scale[2] - layer.scale[1])
                  if not o.blocked(x, y, S.reach * scale + R.clear) then
                    if family ~= 'plain' and (S.own or not (o.families and o.families[family])) then family = 'plain' end
                    -- the plain rock in the colour of the place's rock, where its copies stand (M.TONE)
                    if family == 'plain' and o.families and o.families.tone then family = 'tone' end
                    local yaw = unit(h2, 7000) * 2 * math.pi
                    local hx, hy = math.cos(yaw), -math.sin(yaw)
                    -- the land's own lean along the piece and across it
                    local along, across = -(nx * hx + ny * hy) / nz, -(-nx * hy + ny * hx) / nz
                    local z, pitch, roll = o.ground(x, y)
                    if piece.lie then
                      pitch = math.atan(along)
                      roll = math.atan(across * math.cos(pitch))
                    else
                      -- any way up, and deeper in a slope: its downhill foot is in the ground
                      local tilt = math.rad(layer.tilt or piece.tilt or 0)
                      pitch, roll = (unit(h2, 13) - .5) * 2 * tilt, (unit(h2, 13000) - .5) * 2 * tilt
                      local sink = math.min(.75, (layer.sink or piece.sink or 0) + R.grip * math.min(1, math.tan(math.rad(slope))))
                      z = z + (-S.low) * scale * (1 - 2 * sink)
                    end
                    out[#out + 1] = {x, y, z, shape = M.FAMILY[family].dir .. shapeName .. '.dae', yaw = yaw, pitch = pitch,
                      roll = roll, scale = scale, still = piece.still, piece = name, family = family, class = kind}
                    if #out >= most then return out, true end
                  end
                end
              end
            end
            if o.pause then o.pause() end
          end
        end
      end
    end
  end
  return out, false
end

-- The plain family in the colour of the place (15.12). Its stock material is one grey, Johnson
-- Valley's granite, and the land's rock under it is the place's (palette.lua: pale in the
-- Dolomites, red in Utah): dark boulders on a pale face. A material is a mesh's by its name, and
-- a copy in the Forest has no colour of its own, so the family `tone` is the same meshes under
-- another material's name: each stock file read from the player's game, the name in it replaced
-- by one of the same length (the file's layout does not move), written to the profile's temp
-- folder; the material is the stock definition under that name, and palette.lua gives it the gain
-- of the place's rock as it does the land's layers. Nothing of the game goes into EarthNG's files.
-- factor: the material's own base colour factor (sRGB, as the engine reads it; the stock one is
-- 0.90). The land's rock layer is drawn lighter than its base colour by its detail maps, and the
-- stock rock beside it was the darker of the two (the Tre Cime, by eye: 1.28 stood out as white).
M.TONE = {from = 'rocks_desert_ca', name = 'e2rk_rock_toned', dir = '/temp/e2r_groundkit/',
  materials = JV .. 'main.materials.json', file = 'temp/e2r_groundkit/main.materials.json', factor = {1.1, 1.09, 1.06, 1}}
M.FAMILY.tone = {dir = M.TONE.dir}
-- Pure: a stock mesh's bytes under the toned material's name, or nil when the name is not in it
-- once (a file of another layout stays the stock one's).
function M.toned(bytes)
  local T = M.TONE
  if type(bytes) ~= 'string' or #T.from ~= #T.name then return nil end
  local a, b = bytes:find(T.from, 1, true)
  if not a or bytes:find(T.from, b + 1, true) then return nil end
  return bytes:sub(1, a - 1) .. T.name .. bytes:sub(b + 1)
end
-- Pure: the toned material's definition from the stock file's table.
function M.tonedMaterial(defs)
  local T = M.TONE
  local m = type(defs) == 'table' and defs[T.from]
  if type(m) ~= 'table' then return nil end
  local out = {}
  for k, v in pairs(m) do out[k] = v end
  out.name, out.mapTo, out.persistentId = T.name, T.name, nil
  if type(out.Stages) == 'table' and type(out.Stages[1]) == 'table' then
    local stages = {}
    for k, stage in ipairs(out.Stages) do stages[k] = stage end
    stages[1] = {}
    for k, v in pairs(out.Stages[1]) do stages[1][k] = v end
    stages[1].baseColorFactor = T.factor
    out.Stages = stages
  end
  return {[T.name] = out}
end
-- The copies and their material, once a session (world.lua at a landing, the game's main Lua).
-- io: {exists(path), size(path), read(path), write(path, bytes), mkdir(dir), readJson, writeJson,
-- loadMaterials(path)}. A copy of the stock file's size is kept (the name is as long as the stock
-- one). Sets M.toneReady; returns the number written, or nil and why.
function M.toneEnsure(io)
  local T, n = M.TONE, 0
  if M.toneReady ~= nil then return 0 end
  M.toneReady = false
  local def = M.tonedMaterial(io.readJson(T.materials))
  if not def then return nil, 'no stock material' end
  io.mkdir(T.dir)
  for name in pairs(M.SHAPE) do
    local from, to = JV .. name .. '.cdae', T.dir .. name .. '.cdae'
    if not io.exists(from) then return nil, 'no ' .. from end
    if not io.exists(to) or io.size(to) ~= io.size(from) then
      local bytes = M.toned(io.read(from))
      if not bytes then return nil, 'another layout: ' .. from end
      io.write(to, bytes)
      n = n + 1
    end
  end
  io.writeJson(T.file, def)
  io.loadMaterials('/' .. T.file)
  M.toneReady = true
  return n
end

-- The pieces' imposters, laid ready (17.12). A shape's last level of detail is a billboard
-- (`bb_autobillboard10`) the engine renders into the profile's temp folder the first time a copy is
-- drawn and whenever its file is newer than that picture. Johnson Valley ships them beside its
-- shapes; for the toned copies and the moss and snow families (the same meshes) there are none, so
-- every first landing with the kit rendered 44 of them while the tiles streamed in, and two runs of
-- about fifteen lost the GPU seconds after it (D3D12 TDR, Vulkan invalid memory). The shipped
-- pictures are copied to where the engine looks for those shapes' own ones (`cache` .. the shape's
-- path .. suffix), after the copies, so they are newer than them; at that size a moss or a toned
-- stone is its grey granite.
M.IMPOSTER = {cache = '/temp', suffixes = {'.dae.imposter.dds', '.dae.imposter_normals.dds'}}
-- Once a session, after M.toneEnsure. io: {exists(path), read(path), write(path, bytes), mkdir(dir)};
-- families: {name = true} (M.present's). Returns the number of files written.
function M.seedImposters(io, families)
  if M.seeded then return 0 end
  M.seeded = true
  local I, n = M.IMPOSTER, 0
  for fname in pairs(families or {}) do
    local family = M.FAMILY[fname]
    if family and fname ~= 'plain' then
      local made = false
      for name, shape in pairs(M.SHAPE) do
        if fname == 'tone' or not shape.own then
          for _, suffix in ipairs(I.suffixes) do
            local from = JV .. name .. suffix
            if io.exists(from) then
              local bytes = io.read(from)
              if bytes then
                if not made then io.mkdir(I.cache .. family.dir); made = true end
                io.write(I.cache .. family.dir .. name .. suffix, bytes)
                n = n + 1
              end
            end
          end
        end
      end
    end
  end
  return n
end

-- The families this game has ({moss = true, snow = true}; the plain one is in every game that has
-- Johnson Valley), or nil without the plain one. Asked in the game's main Lua (no files in a worker).
function M.present()
  local ok, fs = pcall(function() return FS end)
  if not ok or not fs then return nil end
  local function has(dir, name)
    return fs:fileExists(dir .. name .. '.dae') or fs:fileExists(dir .. name .. '.cdae')
  end
  if not has(JV, 's_rocks_desert_medium_03') or not has(JV, 's_rocks_desert_low_tiny') then return nil end
  local out = {plain = true}
  for name, family in pairs(M.FAMILY) do
    if family.probe and has(family.dir, family.probe) then out[name] = true end
  end
  out.tone = M.toneReady or nil
  return out
end

-- Whether tiles get the pieces: the switch (nil: the console's E2R_GROUNDKIT, then M.DEFAULT), and
-- only in a game that has them. Returns the families, or false.
M.DEFAULT = false
function M.wanted(switch)
  local on = switch
  if on == nil then
    local ok, global = pcall(function() return E2R_GROUNDKIT end)
    if ok and global ~= nil then on = global and true or false end
  end
  if on == nil then on = M.DEFAULT end
  if not on then return false end
  -- the toned copies before the first tile is asked for (the game's main Lua: its files)
  if M.toneReady == nil then
    local ok, why = pcall(function()
      local fs = FS
      local n, err = M.toneEnsure({
        exists = function(path) return fs:fileExists(path) end,
        size = function(path) local st = fs:stat(path); return st and st.filesize end,
        read = readFile, write = writeFile, mkdir = function(dir) fs:directoryCreate(dir) end,
        readJson = jsonReadFile, writeJson = function(path, t) jsonWriteFile(path, t, false) end,
        loadMaterials = loadJsonMaterialsFile})
      if not n then error(err, 0) end
    end)
    if not ok then
      M.toneReady = false
      M.toneWhy = tostring(why)
    end
  end
  local families = M.present()
  if families and not M.seeded then
    pcall(function()
      local fs = FS
      M.seededFiles = M.seedImposters({
        exists = function(path) return fs:fileExists(path) end,
        read = readFile, write = writeFile, mkdir = function(dir) fs:directoryCreate(dir) end}, families)
    end)
  end
  return families or false
end

return M
