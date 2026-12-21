-- One decision of a point's open ground for the real pack (16.12, the ground's plan). Three parts
-- of the generator answered the same question apart and disagreed: the fine relief
-- (VEG.fine.groupAt: whose forms a square takes), the engine block's layer (VEG.groundGridSample:
-- what is drawn there and what the wheel feels) and the far tile's surface (surfaceKind). On Glen
-- Coe's heath 47 % of the squares had a meadow's tussocks under a rock or scree layer: the block
-- painted every slope over 30 deg grey wherever it was, the surface drew heath, the relief grass.
-- On the Atacama's bare desert the block laid dry grass (GRASS under the wheel); a beach had a
-- desert's transverse dunes. Here one answer for the three, from the same inputs.
--
-- Pure: M.decide(i) -> d. No place, no country, no coordinates: only what the ground is.
--   i.cover    the generator's cover kind ('ground' where nothing is mapped; nil: not known)
--   i.mapped   a polygon drew the cover (OSM or a satellite class), not the climate's guess
--   i.surface  the surface the far tile draws (surfaceKind: 'heath', 'desert', 'beach', ...)
--   i.climate  the climate's group (biome.lua: temperate, boreal, tundra, desert, steppe, ...)
--   i.humid    0..1: an oceanic or wet tropical climate, whose steep slopes keep their sward
--   i.high     true: over the tree line of a climate given with its humidity (universe.lua)
--   i.slope    deg: the sample's own slope (the block's ~12 m normal)
--   i.rock, i.debris, i.moist, i.shelter   site.lua's numbers there (nil: no description)
--   i.water    m to open water (nil: not known)
--   i.fray     -.15 .. .15: the caller's smooth noise, so borders fray (a function of the place)
--   i.scarp    0..1 site.lua's scarp: a band much steeper than the land 500 m round (nil: none)
--   i.screeNoise  0..1: the caller's 17 m noise for scree among rocky ground without a site
--   i.gx, i.gy the ground's gradient (rise over run east, north), for the direction downhill
-- d:
--   a, b, share  the family of ground and, where two meet, the other and its share (0..1)
--   layer        'lawn' (the caller's own sward: green, dry, lush), 'dry', 'bare', 'rock', 'rocky',
--                'scree', 'sand', 'mud', or 'keep' (not open ground: the caller's old rule)
--   stone        0..1: how much of the rock's relief the square takes (continuous, for a smooth
--                passage between the sward's tussocks and the stone's knobs)
--   calm         the sand's waves are off (a beach is a strand, not a dune field)
--   wet, open    0..1: the ground's moisture, the share of the sky over it (no trees: 1)
--   dir          radians: the way downhill (nil on the level), for a fan or a rill
--   source       what decided: 'site', 'slope', 'cover', 'climate', 'fallback'
--   conf         0..1: how sure the inputs make it (a mapped polygon and a description: high)
local M = {}

-- Open natural ground: the covers whose stone this rule decides (the rest keep their own rules)
M.OPEN = {ground = true, heath = true, meadow = true, grass = true, scrub = true, bare_ground = true,
  bare_rock = true, scree = true, tundra = true, alpine = true, steppe = true, dry_grass = true, desert = true}
M.SHORE = {beach = true, sand = true, dune = true}
M.WET = {wetland = true, marsh = true, mud = true, bog = true}
M.STONE = {bare_rock = 'rock', scree = 'scree'}
-- The slope (deg) a sample's stone begins at, a dry climate's .. a humid one's: in the open sun of
-- a dry hill a 30 deg slope is rubble; under an oceanic sky (Glen Coe, the Faroes, Fiordland) the
-- sward holds to 40 and the crags start near 47. `band`: the half-width of each smooth step;
-- `crag`: with a description, the sample's own slope is rock only this far over the rock's start.
M.SLOPE = {rocky = {30, 40}, rock = {38, 47}, band = 4, crag = {1, 9}}
-- site.lua's rock and debris (with the caller's fray): bare from, all bare at
M.SITE = {rock = {.45, .65}, debris = {.25, .45}}
-- site.lua's scarp (a band much steeper than the land round it): rock and rubble from, all at.
-- Under a humid sky too: an escarpment the DEM smooths is a crag (the Quiraing lost its basalt
-- step to the 40-47 deg of a humid slope, 16.12).
-- `rib`: a 17 m noise (screeNoise) sharpened between rib[1] and rib[2], the step's share kept at its
-- low and high (rib[3], rib[4]); `own`: the sample's own slope (deg) over which a step is all its
-- own. Ribs of rock with grass ledges between, not a grey blot of 80 m (the DEM's smoothed scarp
-- is wider than its cliff).
M.SCARP = {rock = {.55, .85}, rocky = {.3, .55}, rib = {.35, .65, .35, 1.2}, own = {18, 34}}
-- A mapped rock (bare_rock): rock on its faces from `steep` deg; its gentler ground slabs, rubble
-- and scree by the caller's 17 m noise (screeNoise over `slab` a slab, over `rubble` rubble). A
-- jebel massif's polygon holds its wadis: all of it one grey was a blot (Wadi Rum, 16.12).
M.MAPPED = {steep = {14, 24}, slab = .56, rubble = .38}
-- a desert's floor keeps a sparse dry sward only in its moist hollows (site.lua moist)
M.HARDPAN = {moist = .62}
-- Koeppen classes (biome.lua) and how humid their open slopes are: Af, Am; Cwa, Cwb, Cwc; Cfb, Cfc.
-- Cwa (17.12, the recipe of photo 28, Mu Cang Chai): the game's summer is its monsoon, and its
-- steep slopes are sward and terraces, not the rubble and straw of the dry rule (21 % stone, 19 %
-- bare, 25 % straw of the photo's 16 tiles); a dry winter keeps it under the oceanic ones. Cfa is
-- not here: no photo of its own has judged it yet.
M.HUMID = {[1] = 1, [2] = 1, [11] = .8, [12] = .6, [13] = .8, [15] = 1, [16] = 1}

local function clamp(v) return v < 0 and 0 or (v > 1 and 1 or v) end
local function smooth(a, b, v)
  local t = clamp((v - a) / (b - a))
  return t * t * (3 - 2 * t)
end
M.smooth = smooth

-- The humidity of a climate class (0..1): a caller blends it between places, so it has no steps
function M.humidOf(class) return M.HUMID[class] or 0 end

-- The stone of a sample: rock, rocky ground and scree shares (0..1 each), and where they came from
function M.stoneOf(i)
  local S, slope, humid, fray = M.SLOPE, i.slope or 0, clamp(i.humid or 0), i.fray or 0
  local rockFrom = S.rock[1] + (S.rock[2] - S.rock[1]) * humid
  local rockyFrom = S.rocky[1] + (S.rocky[2] - S.rocky[1]) * humid
  local rock = smooth(rockFrom - S.band, rockFrom + S.band, slope + fray * 20)
  local rocky = smooth(rockyFrom - S.band, rockyFrom + S.band, slope + fray * 20)
  local scree, source = 0, 'slope'
  if i.rock then
    -- the place's own face and brow (80 m), and its fan of debris under a wall; the sample's own
    -- slope keeps the crag in a slope the 80 m base smooths away (`crag` deg over the rock's own
    -- start), and where the place is partly bare its steep steps go first
    local site = smooth(M.SITE.rock[1], M.SITE.rock[2], i.rock + fray)
    rock = clamp(math.max(site, rock * smooth(rockFrom + S.crag[1], rockFrom + S.crag[2], slope), rock * site * 2))
    scree = smooth(M.SITE.debris[1], M.SITE.debris[2], (i.debris or 0) + fray)
    -- rubble under a humid sky only where the place is a face's edge (no grey band along every
    -- 35 deg slope); a dry slope's rubble is the slope's own
    rocky = math.min(rocky, math.max(smooth(.2, .45, i.rock + fray), 1 - humid))
    source = 'site'
  elseif (i.screeNoise or 0) > .55 then
    scree, rocky = rocky, 0
  end
  if (i.scarp or 0) > 0 then
    local C = M.SCARP
    local rib = smooth(C.rib[1], C.rib[2], i.screeNoise or .5)
    local s = i.scarp * (.55 + .45 * smooth(C.own[1], C.own[2], slope)) * (C.rib[3] + (C.rib[4] - C.rib[3]) * rib) + fray
    rock = math.max(rock, smooth(C.rock[1], C.rock[2], s))
    rocky = math.max(rocky, smooth(C.rocky[1], C.rocky[2], s))
  end
  -- the relief's share of stone: of the shares before each hides the next, so it only climbs
  local stone = clamp(math.max(rock, scree * .8, rocky * .6))
  -- the layer's shares: rock over scree over rubble
  scree = scree * (1 - rock)
  rocky = rocky * (1 - rock) * (1 - scree)
  return rock, rocky, scree, source, stone
end

-- d: a table to fill (a caller asking at every sample keeps one: no garbage a sample)
-- Whether decide's answer for this cover is 'keep' whatever the rest of its inputs (a field, a
-- park, a wood, a yard: their own rules stand). The caller can skip the place's description, the
-- climate's humidity and the noise the decision would need: most of a town's and a farm's squares
-- (the tile's worker time rose 15-20 % with the rule on, 16.12). The same order as decide's.
function M.keeps(cover, surface, mapped)
  local kind = surface or cover or 'ground'
  if M.SHORE[cover or ''] or M.SHORE[kind] or M.WET[cover or ''] or M.WET[kind] then return false end
  if mapped and M.STONE[cover or ''] then return false end
  return not (M.OPEN[cover or 'ground'] or M.OPEN[kind])
end

function M.decide(i, d)
  i = i or {}
  local cover, surface = i.cover, i.surface
  d = d or {}
  d.a, d.b, d.share, d.layer, d.stone, d.calm, d.wet, d.open, d.dir, d.source, d.conf =
    nil, nil, 0, 'lawn', 0, false, 0, 1, nil, 'fallback', .2
  if i.gx and i.gy and (i.gx * i.gx + i.gy * i.gy) > 1e-6 then d.dir = math.atan2(-i.gy, -i.gx) end
  local near = i.water and (1 - smooth(5, 60, i.water)) or 0
  d.wet = clamp(math.max(i.moist or .35, near))
  -- nothing known: a calm local profile, the meadow's, low confidence
  if not cover and not surface and not i.climate and not i.slope then
    d.a = 'meadow'
    return d
  end
  local kind = surface or cover or 'ground'
  -- the water's edge: a strand of sand without a desert's dunes; dunes only where they are drawn
  -- (a dune) or where the shore is a desert's
  if M.SHORE[cover or ''] or M.SHORE[kind] then
    local dune = kind == 'dune' or cover == 'dune' or (i.climate == 'desert' and not (i.water and i.water < 40))
    d.a, d.layer, d.calm, d.source = dune and 'dune' or 'beach', 'sand', not dune, 'cover'
    d.conf = i.mapped and .8 or .5
    return d
  end
  if M.WET[cover or ''] or M.WET[kind] then
    d.a, d.layer, d.source, d.conf, d.wet = 'bog', 'mud', 'cover', i.mapped and .8 or .5, math.max(d.wet, .8)
    return d
  end
  -- stone the map drew is stone
  if i.mapped and M.STONE[cover or ''] then
    d.a, d.layer, d.source, d.conf = cover, M.STONE[cover], 'cover', .8
    d.stone = cover == 'bare_rock' and 1 or .8
    if cover == 'bare_rock' then
      local P, n = M.MAPPED, i.screeNoise or 1
      if smooth(P.steep[1], P.steep[2], (i.slope or 90) + (i.fray or 0) * 20) < .5 and n <= P.slab then
        -- (over the tree line, i.high, a rock's rubble is its own grey debris: no loam between)
        local loam = n > P.rubble and not i.high
        d.layer, d.stone = loam and 'rocky' or 'scree', loam and .6 or .8
      end
    end
    return d
  end
  if not (M.OPEN[cover or 'ground'] or M.OPEN[kind]) then
    -- a field, a park, a wood, a yard: their own rules stand
    d.a, d.layer, d.source, d.conf = cover or kind, 'keep', 'cover', .5
    return d
  end
  local rock, rocky, scree, source, stone = M.stoneOf(i)
  -- the family of the sward: a heath, a desert's bare floor, or a meadow (the climate's own)
  local family = (kind == 'heath' or cover == 'heath' or cover == 'scrub') and 'heath' or 'meadow'
  local layer = 'lawn'
  if i.climate == 'desert' and (kind == 'desert' or kind == 'ground' or kind == 'bare_ground') and not i.mapped then
    family = 'hardpan'
    layer = (i.moist or 0) >= M.HARDPAN.moist and 'dry' or 'bare'
  end
  d.a, d.source = family, (i.rock and source) or (i.mapped and 'cover') or (i.climate and 'climate') or source
  d.conf = (i.mapped and .6 or .4) + (i.rock and .2 or 0) + (i.climate and .1 or 0)
  -- the stone: the layer goes over at half, the relief blends all the way
  if rock >= .5 then layer = 'rock'
  elseif scree >= .5 then layer = 'scree'
  elseif rocky >= .5 then layer = i.high and 'scree' or 'rocky' end
  d.layer = layer
  d.stone = stone
  if stone > 0 then
    d.b = rock >= scree and rock >= rocky and 'rock' or (scree >= rocky and 'scree' or 'rocky')
    d.share = stone
  end
  d.open = 1
  if i.moist then d.wet = clamp(math.max(i.moist * (1 - .6 * stone), near)) end
  return d
end

-- The share of the old plants' density an answer keeps (0..1; never more than the old): a
-- desert's bare floor grows only in its moist hollows (the Atacama's floor had sagebrush every
-- few metres), rock none, scree and rubble a few, a strand few; the rest as they were.
M.PLANTS = {hardpan = {.45, .75}, rock = 0, scree = .25, rocky = .55, sand = .2}
function M.plantsOf(d)
  if not d or d.layer == 'keep' then return 1 end
  local P = M.PLANTS
  if d.a == 'hardpan' then
    local f = smooth(P.hardpan[1], P.hardpan[2], d.wet or 0)
    if d.layer == 'rock' or d.layer == 'scree' or d.layer == 'rocky' then f = f * P[d.layer] end
    return f
  end
  return P[d.layer] or 1
end

return M
