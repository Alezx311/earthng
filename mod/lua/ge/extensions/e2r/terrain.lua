-- The ground's fine relief (terrainlab, 1.12): what a pack's 25-30 m DEM does not hold, put back
-- as a pure function of the place.
--
--   H = the DEM and the generator's own shaping (generator.lua ground())
--     + texture(x, y)   the small unevenness every piece of this kind of ground has
--
-- The amplitudes are measured, not chosen: terrain_lib.lua (terrainlab/tools/export_lua.py) holds,
-- for each kind of ground and slope class, the amplitude of every octave that gives the texture
-- a 30 m DEM loses on real 1 m LiDAR ground (a robust width of each band, blind to the sparse
-- forms: ditches, field borders and embankments follow the map, the water's cuts follow the
-- drainage; neither is noise and neither is here).
--
-- Everything is hashed from world metres, so the same square of the Earth is the same ground in
-- every tile that holds it, on every machine. The lab's Python (terrainlab/lab/synth.py) is the
-- twin of this file: earthng/tests/test_terrain.py holds the two together.
local M = {}
local floor, cos, sin, pi = math.floor, math.cos, math.sin, math.pi
local HMOD = 2147483647

local okLib, lib = pcall(require, 'ge/extensions/e2r/terrain_lib')
if not okLib or type(lib) ~= 'table' then lib = nil end
M.lib = lib
M.SEED = 17
-- how calm or rolling a piece of ground is against its kind's own amplitude, over `cell` m
M.SWAY = {cell = 180, low = .55, high = 1.45, seed = 501}

-- generator.lua's ihash (every product stays under 2^53)
local function ihash(seed, a, b)
  local h = (seed * 1000003 + a) % HMOD
  h = (h * 1000003 + b) % HMOD
  h = (h * 48271 + 11) % HMOD
  return (h * 48271 + 7) % HMOD
end
-- ihash is affine in its last argument: neighbouring lattice points step by one constant, which
-- shows in noise as rows. One quadratic round over its low 15 bits breaks that (the largest
-- product is under 2^35).
local function nhash(seed, a, b)
  local h = ihash(seed, a, b)
  local lo = h % 32768
  local hi = (h - lo) / 32768
  h = (lo * lo * 7 + hi * 40503 + lo * hi + 12345) % HMOD
  return (h * 48271 + 11) % HMOD
end
M.nhash = nhash

-- the 4096 directions a lattice point's gradient takes
local DX, DY = {}, {}
for k = 0, 4095 do
  DX[k], DY[k] = cos(k * (2 * pi / 4096)), sin(k * (2 * pi / 4096))
end

-- Perlin noise with `cell` m between lattice points, about -1..1, zero mean
local function gradientNoise(x, y, cell, seed)
  local fx, fy = x / cell, y / cell
  local gx, gy = floor(fx), floor(fy)
  local tx, ty = fx - gx, fy - gy
  local sx, sy = tx * tx * tx * (tx * (tx * 6 - 15) + 10), ty * ty * ty * (ty * (ty * 6 - 15) + 10)
  local k = nhash(seed, gx, gy) % 4096
  local a = DX[k] * tx + DY[k] * ty
  k = nhash(seed, gx + 1, gy) % 4096
  local b = DX[k] * (tx - 1) + DY[k] * ty
  k = nhash(seed, gx, gy + 1) % 4096
  local c = DX[k] * tx + DY[k] * (ty - 1)
  k = nhash(seed, gx + 1, gy + 1) % 4096
  local d = DX[k] * (tx - 1) + DY[k] * (ty - 1)
  local top = a + (b - a) * sx
  return (top + (c + (d - c) * sx - top) * sy) * 1.5
end
M.gradientNoise = gradientNoise

-- smooth 0..1 noise: for slow sways of an amplitude
local function valueNoise(x, y, cell, seed)
  local fx, fy = x / cell, y / cell
  local gx, gy = floor(fx), floor(fy)
  local tx, ty = fx - gx, fy - gy
  tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
  local v00, v10 = nhash(seed, gx, gy) % 1000 / 1000, nhash(seed, gx + 1, gy) % 1000 / 1000
  local v01, v11 = nhash(seed, gx, gy + 1) % 1000 / 1000, nhash(seed, gx + 1, gy + 1) % 1000 / 1000
  local a, b = v00 + (v10 - v00) * tx, v01 + (v11 - v01) * tx
  return a + (b - a) * ty
end
M.valueNoise = valueNoise

-- One octave of detail centred on `wavelength`: two lattices turned against each other, so the
-- lattice's own axes do not show.
local function octave(x, y, wavelength, seed)
  local cell = wavelength * .62
  local u, v = x * .8 - y * .6 + 1000.5, x * .6 + y * .8 - 2000.25
  return (gradientNoise(x, y, cell, seed) + gradientNoise(u, v, cell * 1.13, seed + 7)) * .7071
end
M.octave = octave

-- The kind of ground the lab knows (terrain_lib's groups) for a cover of the generator and the
-- climate group of the place (biome.lua): nil where the ground is made, not grown (paving, water).
M.COVER = {
  forest = 'forest', wood = 'forest', scrub = 'forest', orchard = 'grass', vineyard = 'grass',
  farmland = 'grass', meadow = 'grass', grass = 'grass', park = 'grass', ground = 'grass', heath = 'grass',
  residential = 'grass', bare_rock = 'rock', rock = 'rock', scree = 'rock', glacier = 'rock',
  sand = 'sand', dune = 'sand', beach = 'sand', desert = 'dirt', bare_ground = 'dirt', quarry = 'dirt',
  wetland = 'mud', mud = 'mud', marsh = 'mud',
}
M.DRY = {desert = 'dirt', savanna = 'dirt', steppe = 'grass'}
function M.groupOf(cover, climate)
  local group = M.COVER[cover or 'ground']
  if group == 'grass' and climate and M.DRY[climate] then group = M.DRY[climate] end
  return group
end

-- the amplitude (m) of octave `index` of a kind of ground on a slope, read between the classes
local function amplitude(rows, slopes, slopeDeg, index)
  local n = #slopes
  if slopeDeg <= slopes[1] then return rows[1][index] end
  if slopeDeg >= slopes[n] then return rows[n][index] end
  for k = 2, n do
    if slopeDeg <= slopes[k] then
      local t = (slopeDeg - slopes[k - 1]) / (slopes[k] - slopes[k - 1])
      return rows[k - 1][index] + (rows[k][index] - rows[k - 1][index]) * t
    end
  end
  return rows[n][index]
end

-- The texture at a point (m, either way): group a kind of ground of terrain_lib, slopeDeg the
-- ground's own slope there, least the shortest wavelength the caller's samples can hold (a
-- lattice of step s holds from 2 s; an octave under it would only alias), most the longest one
-- wanted (what another, coarser surface already carries is not added twice).
function M.texture(x, y, slopeDeg, group, least, most)
  local rows = lib and lib.groups[group]
  if not rows then return 0 end
  local octaves, slopes, share = lib.octaves, lib.slopes, lib.share
  local S = M.SWAY
  local sway = S.low + (S.high - S.low) * valueNoise(x, y, S.cell, M.SEED + S.seed)
  local h = 0
  for index = 1, #octaves do
    local w = octaves[index]
    if share[index] > 0 and w >= (least or 0) and w <= (most or 1e9) then
      local a = amplitude(rows, slopes, slopeDeg, index) * share[index]
      if a > 0 then h = h + a * octave(x, y, w, M.SEED + index - 1) end
    end
  end
  return h * sway
end

-- The most the texture can lower or lift a point of such ground (m): the sum of its octaves'
-- amplitudes at their fullest sway. A surface that must stay under the textured one lies this
-- far below it.
function M.reach(slopeDeg, group, least, most)
  local rows = lib and lib.groups[group]
  if not rows then return 0 end
  local total = 0
  for index = 1, #lib.octaves do
    local w = lib.octaves[index]
    if lib.share[index] > 0 and w >= (least or 0) and w <= (most or 1e9) then
      total = total + amplitude(rows, lib.slopes, slopeDeg, index) * lib.share[index]
    end
  end
  return total * M.SWAY.high
end

-- The long part, for a lattice of nodes (generator.lua RELIEF.long): the octaves a 12.5 m lattice
-- holds and a 25-30 m DEM has only in part, at LONG's share of their measured amplitude and never
-- over LONG.most m (a cliff's class is metres: a lattice would make a wall of it).
M.LONG = {share = {[32] = .5, [64] = .35}, most = 2}
function M.long(x, y, slopeDeg, group)
  local rows = lib and lib.groups[group]
  if not rows then return 0 end
  local h = 0
  for index = 1, #lib.octaves do
    local part = M.LONG.share[lib.octaves[index]]
    if part then
      local a = math.min(M.LONG.most, amplitude(rows, lib.slopes, slopeDeg, index) * part)
      if a > 0 then h = h + a * octave(x, y, lib.octaves[index], M.SEED + 40 + index) end
    end
  end
  local S = M.SWAY
  return h * (S.low + (S.high - S.low) * valueNoise(x, y, S.cell, M.SEED + S.seed))
end

-- Forms: what a kind of ground is shaped like beyond its texture. Not measured, drawn from what
-- such ground is known to do; every size is here to be tuned, and the generator scales them all
-- with one setting (options.reliefForms). Each is a function of the place (and of the ground's
-- own height and slope there), so two tiles agree on it.
--   bench    a slope is stepped along its contours: treads and risers, the risers `run` m apart
--            on the map (a function of the height itself, so a step follows the contour)
--            (`ledge` {from, width}: the share of a period either side of a tread's middle that is
--            its ledge, M.tread)
--   dune     sand in transverse dunes across the wind: a long windward side, a short lee
--   lands    a tilled field's ridge and furrow, each field (a `field` m cell) its own way
--   mound    a wood's pit and mound (a fallen tree's root plate and its hole)
--   hummock  tussocks of a meadow, the hummocks of a bog
--   knob     outcrops and boulders half in the ground
--   rill     the water's own lines down a bare slope
--   heap     one wide low mound among many squares of plain ground: a marmot's or a prairie dog's
--            town, a mima mound, the foot of a termite hill, a boulder the sward has grown over
-- The open grass of a region (M.REGION, 15.12) has its own of each. What the 1 m ground of the
-- sites shows (terrainlab dataset_downloader.py SITES, shaded): a meadow nobody levels is smooth
-- between its forms, and the forms are what tells an alp from a steppe. Over the tree line the
-- frost's hummocks and the lobes of creeping soil (a bench whose risers wander: `warp` m of noise
-- cell and the rises it moves a riser by), tors and grown-over boulders; on a mountain pasture
-- slumps, tussocks and anthills; mounds in fields on a Mediterranean plain (Merced's mima mounds)
-- and sheep tracks up its dry hills; coppice mounds under every shrub of a sagebrush flat; a
-- steppe's burrow mounds and a savanna's termite hills. A spec's `slope` {a, b}: all of it under
-- a deg, none from b; `patch` {cell, from, width}: only where a noise of that cell is over `from`
-- (a field of mounds here, plain ground there). `bare`: the mound's top is thrown-out soil.
M.FORMS = {
  bench = {grass = {slope = {14, 22, 40, 48}, strength = .22}, rock = {slope = {16, 24, 55, 65}, strength = .5},
    dirt = {slope = {14, 22, 45, 55}, strength = .3}, rises = {1.5, 3, 6}, run = {4.5, 9}, riser = .3, patch = 70,
    ledge = {.13, .06},
    alp = {slope = {7, 12, 30, 38}, strength = .45, rises = {.7, 1.4, 2.8}, run = {4.5, 12}, warp = {13, 2.6}, patch = 55},
    upland = {slope = {9, 15, 32, 40}, strength = .35, rises = {.9, 1.8, 3.6}, run = {4.5, 12}, warp = {17, 2.2}},
    medit = {slope = {12, 18, 38, 46}, strength = .3, rises = {.8, 1.6, 3.2}},
    prairie = {slope = {10, 16, 34, 42}, strength = .2}, savanna = {slope = {10, 16, 34, 42}, strength = .2}},
  dune = {wave = 28, height = .9, beach = .25, slope = {10, 18}, wind = .35, sway = 55},
  lands = {wave = 8, height = .06, field = 320, slope = {5, 9}},
  mound = {forest = {cell = 9, radius = 3.2, share = .45, height = .3, pit = .4}},
  hummock = {grass = {cell = 6, radius = 2.4, share = .35, height = .1}, mud = {cell = 6, radius = 2.6, share = .7, height = .22},
    alp = {cell = 5, radius = 2.2, share = .65, height = .15, slope = {14, 24}, patch = {65, .3, .25}},
    upland = {cell = 6, radius = 2.3, share = .5, height = .12, slope = {16, 26}, patch = {80, .35, .25}},
    prairie = {cell = 5, radius = 2, share = .4, height = .05}, scrub = {cell = 5, radius = 2.1, share = .65, height = .11},
    savanna = {cell = 5, radius = 2.2, share = .5, height = .09}, medit = {cell = 6, radius = 2.2, share = .3, height = .06}},
  knob = {rock = {cell = 13, radius = 4.5, share = .3, height = .55}},
  heap = {alp = {cell = 26, radius = 4.6, share = .25, height = .4},
    upland = {cell = 22, radius = 4, share = .2, height = .28},
    prairie = {cell = 19, radius = 4.4, share = .25, height = .26, slope = {8, 14}, patch = {140, .45, .2}, bare = true},
    savanna = {cell = 30, radius = 5.5, share = .3, height = .42, slope = {8, 14}, bare = true},
    medit = {cell = 13, radius = 5, share = .55, height = .28, slope = {5, 9}, patch = {120, .5, .15}}},
  rill = {dirt = {slope = {9, 16, 40, 50}, depth = .22}, rock = {slope = {14, 22, 45, 55}, depth = .16}, spacing = 6,
    alp = {slope = {10, 16, 32, 40}, depth = .1, from = .5, width = .25},
    upland = {slope = {8, 14, 32, 40}, depth = .13, from = .5, width = .25},
    prairie = {slope = {5, 9, 26, 36}, depth = .13, from = .5, width = .25},
    scrub = {slope = {4, 8, 30, 40}, depth = .17, from = .4, width = .3},
    savanna = {slope = {5, 9, 26, 36}, depth = .13, from = .5, width = .25},
    medit = {slope = {7, 12, 36, 46}, depth = .15, from = .45, width = .25}},
  -- a meadow's tussocks are not a lawn's or a field's
  smooth = {farmland = true, park = true, residential = true, orchard = true, vineyard = true},
  -- M.mark: a heap's top is where its dome is over `top` of its height, a rill's bed where the
  -- rill's own shape is under `bed` (-.62 its deepest, 0 the ground between two rills)
  top = .4, bed = -.42,
}
local function smooth(t)
  t = t < 0 and 0 or (t > 1 and 1 or t)
  return t * t * (3 - 2 * t)
end
-- 0 under a, 1 from b to c, 0 over d
local function band(v, a, b, c, d)
  if v <= a or v >= d then return 0 end
  if v < b then return smooth((v - a) / (b - a)) end
  if v > c then return smooth((d - v) / (d - c)) end
  return 1
end
-- The open grass of a region (15.12). terrain_lib's `grass` is a tilled field and a hay meadow
-- (Iowa, Illinois, Vermont), and every open ground of the planet had it. Grass nobody levels is
-- a ground of its own by where it is, each measured on its own sites and with its own forms
-- (M.FORMS): `alp` over the tree line (Colorado's and the Beartooth's tundra; the polar tundra
-- too, whose 1 m ground is not open data: Alaska's is a 5 m model), `upland` the mountain
-- grassland under it (a polonyna, an alp's pasture, a bald, a moor), `prairie` the dry steppe,
-- `scrub` the Americas' sagebrush west (turf.lua's `basin` set), `savanna` the tropics' grass,
-- `medit` the annual grass of a Mediterranean hill. The temperate lowland's meadow stays `grass`.
M.REGION = {
  -- the covers that are grass nobody levels: a meadow (natural=grassland and fell too), a heath,
  -- land with nothing mapped on it. A field, a park, a yard and a mown lawn are not.
  natural = {meadow = true, heath = true, ground = true},
  climate = {steppe = 'prairie', savanna = 'savanna', rainforest = 'savanna', mediterranean = 'medit', tundra = 'alp', ice = 'alp'},
  west = {steppe = 'scrub'},
  -- by the height over the tree line, m: the alp comes in from alp[1] and is all there is from
  -- alp[2]; the mountain grassland under it comes in from upland[1] and is whole from upland[2].
  -- A dry climate's hills are its steppe's up to the alp, and a desert has neither.
  alp = {-60, 40}, upland = {-700, -560}, dry = {steppe = true}, none = {desert = true},
  -- the steepest slope whose class these grounds take their texture from: the sites' ground over
  -- it is outcrops and talus (the alp's 40 deg class: 1.1 m at 8 m), a field of cones on 2 m squares
  steep = 25, group = {alp = true, upland = true, prairie = true, scrub = true, savanna = true, medit = true},
}
-- The ground of a cover (as M.groupOf) by the place: climate the climate's group, over m of the
-- ground over the tree line there (nil: not known, the climate alone), west: the Americas.
-- Returns the group, and where two grounds meet the other one and its share (0..1): the octaves
-- are the same noise for every ground, so the two blend without a step.
function M.regionOf(cover, climate, over, west)
  local R = M.REGION
  local group = M.groupOf(cover, climate)
  if not R.natural[cover or 'ground'] or M.COVER[cover or 'ground'] ~= 'grass' then return group end
  local low = (west and R.west[climate]) or R.climate[climate] or group
  if not over or R.none[climate] then return low end
  local a = smooth((over - R.alp[1]) / (R.alp[2] - R.alp[1]))
  if a >= 1 then return 'alp' end
  if not R.dry[climate] then
    local u = smooth((over - R.upland[1]) / (R.upland[2] - R.upland[1]))
    if u >= 1 then low = 'upland' elseif u > 0 then return low, 'upland', u end
  end
  if a > 0 then return low, 'alp', a end
  return low
end
-- the slope a ground's texture is read at (M.REGION.steep)
function M.textureSlope(group, slopeDeg)
  local R = M.REGION
  return (R.group[group] and slopeDeg > R.steep) and R.steep or slopeDeg
end
-- how much of a bump's spec is there at a point: its slope's fade and its patches
local function gate(spec, x, y, slopeDeg, seed)
  local on = 1
  if spec.slope then on = 1 - smooth((slopeDeg - spec.slope[1]) / (spec.slope[2] - spec.slope[1])) end
  if on > 0 and spec.patch then
    on = on * smooth((valueNoise(x, y, spec.patch[1], seed) - spec.patch[2]) / spec.patch[3])
  end
  return on
end
-- One bump a cell at most (`share` of the cells have one), wholly inside its cell, so a point is
-- under its own cell's bump or under none: 0..1 and the cell's hash.
local function bump(x, y, cell, radius, share, seed)
  local gx, gy = floor(x / cell), floor(y / cell)
  local k = nhash(seed, gx, gy)
  if k % 1000 >= share * 1000 then return 0, k end
  local r = radius * (.7 + .3 * (floor(k / 1000) % 100) / 100)
  local span = cell - 2 * r
  local cx = gx * cell + r + span * (floor(k / 100000) % 100) / 100
  local cy = gy * cell + r + span * (floor(k / 10000000) % 100) / 100
  local d2 = ((x - cx) * (x - cx) + (y - cy) * (y - cy)) / (r * r)
  if d2 >= 1 then return 0, k end
  return (1 - d2) * (1 - d2), k
end
M.bump = bump

-- The forms at a point, m either way. z: the ground's own height there (the benches follow it),
-- cover: the generator's cover, fall(cx, cy): the ground's gradient at a lattice corner (the rills
-- run down it; none without it).
-- M.mark is left for the caller: 0, or what the point is on, for the layer that lies there
-- (1 the top of a heap, 2 a heap's top of thrown-out soil, -1 the bed of a rill).
-- skip: forms to leave out ({bench = true, rill = true}; nil: all of the ground's own)
-- M.tread is left too: 0..1, how near the point is to the middle of a bench's tread (the ledge a
-- humid crag keeps its sward on, generator.lua VEG.fine.stoneOf), 0 off the benches.
-- The bench term of M.forms alone (its tread in M.tread): the steps of a hillside of this kind
-- of ground, 0 where it has none. M.forms adds it unless `skip.bench`; a caller that has the
-- other forms already adds it by itself (generator.lua VEG.fine.stoneOf: a crag's steps by the
-- humidity, 17.12, where a second whole M.forms cost Glen Coe's tiles 9 %).
function M.bench(x, y, z, slopeDeg, group)
  local F, h = M.FORMS, 0
  M.tread = 0
  local B = F.bench[group]
  if B and z then
    local on = band(slopeDeg, B.slope[1], B.slope[2], B.slope[3], B.slope[4])
    -- (a hillside is benched here and plain there)
    if on > 0 then on = on * smooth((valueNoise(x, y, B.patch or F.bench.patch, M.SEED + 801) - .35) / .3) end
    if on > 0 then
      local grade = math.tan(math.rad(math.max(slopeDeg, 1)))
      local run = B.run or F.bench.run
      local warp = B.warp and valueNoise(x, y, B.warp[1], M.SEED + 805) * B.warp[2] or valueNoise(x, y, 37, M.SEED + 803) * 1.6
      local total, weights, r, tread = 0, 0, F.bench.riser, 0
      for _, rise in ipairs(B.rises or F.bench.rises) do
        local w = band(rise / grade, run[1] * .6, run[1], run[2], run[2] * 1.7)
        if w > 0 then
          local p = (z / rise + warp) % 1
          total, weights = total + w * rise * (smooth((p - (1 - r) / 2) / r) - p), weights + w
          -- (the tread's middle is p 0 and 1, the riser's .5)
          tread = tread + w * (1 - smooth((math.min(p, 1 - p) - F.bench.ledge[1]) / F.bench.ledge[2]))
        end
      end
      if weights > 0 then
        h = on * B.strength * total / math.max(weights, 1)
        M.tread = on * tread / math.max(weights, 1)
      end
    end
  end
  return h
end

function M.forms(x, y, z, slopeDeg, group, cover, fall, skip)
  local F, h = M.FORMS, 0
  M.mark, M.tread = 0, 0
  if not (skip and skip.bench) then h = M.bench(x, y, z, slopeDeg, group) end
  if group == 'sand' then
    local D = F.dune
    local on = 1 - smooth((slopeDeg - D.slope[1]) / (D.slope[2] - D.slope[1]))
    if on > 0 then
      local across = (x * cos(D.wind) + y * sin(D.wind)) / D.wave + valueNoise(x, y, D.sway, M.SEED + 813) * 1.4
      local p = across % 1
      local shape = p < .7 and p / .7 or (1 - p) / .3
      local tall = (cover == 'beach' and D.beach or D.height) * (.45 + .9 * valueNoise(x, y, 90, M.SEED + 815))
      h = h + on * tall * (shape - .5)
    end
  end
  if cover == 'farmland' then
    local L = F.lands
    local on = 1 - smooth((slopeDeg - L.slope[1]) / (L.slope[2] - L.slope[1]))
    if on > 0 then
      local gx, gy = floor(x / L.field), floor(y / L.field)
      local k = nhash(M.SEED + 821, gx, gy)
      local a = (k % 8) * (pi / 8)
      -- a field's lands die out at its edge (the headland)
      local ex, ey = x / L.field - gx, y / L.field - gy
      local edge = smooth(math.min(ex, 1 - ex, ey, 1 - ey) / .08)
      h = h + on * edge * L.height * sin((x * cos(a) + y * sin(a)) * (2 * pi / L.wave) + k % 7)
    end
  end
  local spec = F.mound[group]
  if spec then
    local f, k = bump(x, y, spec.cell, spec.radius, spec.share, M.SEED + 831)
    if f ~= 0 then h = h + f * (floor(k / 7) % 100 < spec.pit * 100 and -spec.height * .8 or spec.height) end
  end
  spec = F.hummock[group]
  if spec and not F.smooth[cover or ''] then
    local on = gate(spec, x, y, slopeDeg, M.SEED + 851)
    if on > 0 then h = h + on * bump(x, y, spec.cell, spec.radius, spec.share, M.SEED + 833) * spec.height end
  end
  spec = F.knob[group]
  if spec then h = h + bump(x, y, spec.cell, spec.radius, spec.share, M.SEED + 835) * spec.height end
  spec = F.heap[group]
  if spec then
    local on = gate(spec, x, y, slopeDeg, M.SEED + 853)
    if on > 0 then
      local f = on * bump(x, y, spec.cell, spec.radius, spec.share, M.SEED + 837)
      if f > 0 then
        h = h + f * spec.height
        if f > F.top then M.mark = spec.bare and 2 or 1 end
      end
    end
  end
  spec = not (skip and skip.rill) and F.rill[group]
  if spec and fall then
    local on = band(slopeDeg, spec.slope[1], spec.slope[2], spec.slope[3], spec.slope[4])
    local spacing = F.rill.spacing
    -- (a slope has its rills here and none there: over `from` of a noise, the grass's own in fewer places)
    if on > 0 then on = on * smooth((valueNoise(x, y, spacing * 9, M.SEED + 843) - (spec.from or .3)) / (spec.width or .4)) end
    if on > 0 then
      -- (the lab's gully_field: every corner of a lattice lays a wave across the slope as it falls
      -- at the corner; where the corners disagree the rills fork and die out)
      local cell = spacing * 1.6
      local fx, fy = x / cell, y / cell
      local gx, gy = floor(fx), floor(fy)
      local tx, ty = fx - gx, fy - gy
      local total = 0
      for dj = 0, 1 do
        for di = 0, 1 do
          local ix, iy = gx + di, gy + dj
          local cx, cy = ix * cell, iy * cell
          local sx, sy = fall(cx, cy)
          local n = math.sqrt(sx * sx + sy * sy) + 1e-9
          local phase = nhash(M.SEED + 841, ix, iy) % 4096 * (2 * pi / 4096)
          local wx, wy = 1 - math.abs(tx - di), 1 - math.abs(ty - dj)
          total = total + wx * wx * (3 - 2 * wx) * wy * wy * (3 - 2 * wy)
            * cos(((x - cx) * -sy / n + (y - cy) * sx / n) * (pi / spacing) + phase)
        end
      end
      local bed = math.abs(total) ^ .8 - .62
      h = h + on * spec.depth * bed
      if M.mark == 0 and on > .5 and bed < F.bed then M.mark = -1 end
    end
  end
  return h
end

-- the most the forms can lower or lift a point of such ground (m)
-- (skip: the forms left out, as in M.forms)
function M.benchReach(group)
  local F = M.FORMS
  local B = F.bench[group]
  if not B then return 0 end
  local rises = B.rises or F.bench.rises
  return B.strength * rises[#rises] * .36
end
function M.formReach(group, cover, skip)
  local F, most = M.FORMS, 0
  if not (skip and skip.bench) then most = most + M.benchReach(group) end
  if group == 'sand' then most = most + F.dune.height * 1.35 * .5 end
  if cover == 'farmland' then most = most + F.lands.height end
  for _, name in ipairs({'mound', 'hummock', 'knob', 'heap'}) do
    if F[name][group] then most = most + F[name][group].height end
  end
  if F.rill[group] and not (skip and skip.rill) then most = most + F.rill[group].depth * .62 end
  return most
end

function M.ready() return lib ~= nil end

return M
