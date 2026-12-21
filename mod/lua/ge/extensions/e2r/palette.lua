-- The colours of the land by place (5.12, the user: the vegetation and the ground were the same
-- green everywhere). The planet's land is toned to one place: the drawn ground's layers, the
-- ground meshes (fast_tone: Sentinel-2 round Kyiv), the far view's classes and the grass's tint.
-- Here every place gets its own: palette_lib.lua (earthng/palette.py) holds measured palettes of
-- reference places (Sentinel-2 colour by land cover class, summer photos of the place), and the
-- place under the car takes the nearest ones of its own climate, or its climate class's.
--
-- A palette is a set of sRGB colours by key (grass, lush, dry, crop, soil, floor, needles,
-- forest, meadow, park, orchard, scrub, wetland, sand, rock, blades, farmap). What the game draws is the
-- planet's colour times the gain of its key, linear, a channel: gain = palette / base, where the
-- base palette is the one the planet was toned to. Kyiv's place is thus the planet as it was.
--
-- Applied without a new planet, at run time:
--  * the drawn ground's layers (turf.lua, e2rLand*): each layer's flat base map is a 256 px PNG
--    written to the profile (e2r_world/land/) and swapped in by TerrainBlock:updateMaterial,
--    ~11 ms a call in game (dev session 5.12), every layer that moved in one call;
--  * the ground meshes' materials (e2rf_<kind>), the far view's class materials (e2rfar_*), its
--    colour maps (e2rfar_tex_*, e2rf_farmap_*) and the tinted grass (e2rTurf_*): baseColorFactor,
--    which the engine reads as sRGB, set on the live material and reloaded (~2 ms each).
local M = {}

local floor, min, max, sqrt, abs = math.floor, math.min, math.max, math.sqrt, math.abs

local okLib, LIB = pcall(require, 'ge/extensions/e2r/palette_lib')
if not okLib or type(LIB) ~= 'table' then LIB = {base = {}, places = {}} end
M.LIB = LIB

M.KEYS = {'grass', 'lush', 'dry', 'crop', 'soil', 'floor', 'needles', 'forest', 'meadow', 'park', 'orchard', 'scrub',
  'wetland', 'sand', 'rock', 'blades', 'farmap', 'stony', 'crag', 'desert'}
-- a key a palette does not name takes another's gain
M.FALLBACK = {lush = 'grass', meadow = 'grass', park = 'meadow', orchard = 'meadow', scrub = 'meadow', wetland = 'meadow',
  floor = 'soil', needles = 'floor', dry = 'grass', crop = 'grass', blades = 'grass', farmap = 'grass', forest = 'grass',
  sand = 'soil', rock = 'soil', stony = 'soil'}
-- keys no reference place names and nothing falls back to: the far and near meshes' bare rock, cliff
-- and scree (crag) and desert floor (desert) keep the planet's own colour, except where a measured
-- local colour of the bare land gives them one (M.bareOf, groundcolour.lua). Their base, to take a
-- gain against, is another key's.
M.BASE_OF = {crag = 'rock', desert = 'soil'}
-- how far a reference place's palette reaches (km): past it only places of the same climate class
-- count, by their class's mean
M.REACH = 700
M.NEAR = 40          -- km: closer than this a reference place is the place itself
-- a reference place of another climate class counts this much (of the same group / of another)
M.SAME_GROUP, M.OTHER_GROUP = .5, .12
M.CHANGE = 5         -- sRGB units: a palette nearer than this to the one in force is not applied
M.EVERY = 6          -- s between two looks at the place
-- (a desert's sand against Vytachiv's summer grass is 5 times as light in red, linear)
M.GAIN_MIN, M.GAIN_MAX = .15, 8

-- --- colour ------------------------------------------------------------------------------------

local function lin(c)
  c = c / 255
  return c <= .04045 and c / 12.92 or ((c + .055) / 1.055) ^ 2.4
end
local function enc(c)
  c = max(0, c)
  return c <= .0031308 and 12.92 * c or 1.055 * c ^ (1 / 2.4) - .055
end
M.lin, M.enc = lin, enc
-- a factor as the engine reads it (sRGB 0..1) to linear and back
local function flin(f) return f <= .04045 and f / 12.92 or ((f + .055) / 1.055) ^ 2.4 end
M.flin = flin

-- Pure: a palette's colour of a key (sRGB 0-255), with the fallbacks; nil when nothing names it.
function M.colour(pal, key)
  local seen = 0
  while key and seen < 6 do
    local c = pal and pal[key]
    if type(c) == 'table' then return c end
    key, seen = M.FALLBACK[key], seen + 1
  end
  return nil
end

-- Pure: the linear gain {r, g, b} of a key in a palette against the base palette.
function M.gainOf(pal, key, base)
  base = base or LIB.base
  local c, b = M.colour(pal, key), M.colour(base, key) or (M.BASE_OF[key] and M.colour(base, M.BASE_OF[key]))
  if not (c and b) then return {1, 1, 1} end
  local g = {}
  for i = 1, 3 do
    g[i] = min(M.GAIN_MAX, max(M.GAIN_MIN, lin(c[i]) / max(lin(b[i]), 1e-4)))
  end
  return g
end

-- Pure: the blend of palettes {pal, weight}: linear mean of every key any of them names.
function M.blend(list)
  local out, total = {}, 0
  for _, e in ipairs(list) do total = total + e[2] end
  if total <= 0 then return nil end
  for _, key in ipairs(M.KEYS) do
    local acc, w = {0, 0, 0}, 0
    for _, e in ipairs(list) do
      local c = M.colour(e[1], key)
      if c then
        for i = 1, 3 do acc[i] = acc[i] + lin(c[i]) * e[2] end
        w = w + e[2]
      end
    end
    if w > 0 then
      out[key] = {floor(enc(acc[1] / w) * 255 + .5), floor(enc(acc[2] / w) * 255 + .5), floor(enc(acc[3] / w) * 255 + .5)}
    end
  end
  return out
end

-- Pure: the largest difference of two palettes over their keys, sRGB units.
function M.distance(a, b)
  if not a or not b then return math.huge end
  local d = 0
  for _, key in ipairs(M.KEYS) do
    local x, y = M.colour(a, key), M.colour(b, key)
    if x and y then
      for i = 1, 3 do d = max(d, abs(x[i] - y[i])) end
    elseif x or y then
      d = max(d, 255)
    end
  end
  return d
end

-- --- the place -----------------------------------------------------------------------------------

local function km(lon1, lat1, lon2, lat2)
  local p = math.pi / 180
  local dl, dp = (lon2 - lon1) * p, (lat2 - lat1) * p
  local a = math.sin(dp / 2) ^ 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin(dl / 2) ^ 2
  return 6371 * 2 * math.asin(min(1, sqrt(a)))
end
M.km = km

-- Rock under a humid sky (Koeppen classes as groundrule.lua M.HUMID: Af, Am; Cwb, Cwc; Cfb, Cfc):
-- wet, with lichen and moss on it, darker and greyer than the bare soil Sentinel-2 measures, whose
-- colour the palettes' `rock` is (Glen Coe's faces in photo 07 are a grey of about 80 sRGB, the
-- palette's 137: the faces read as pale paint, 17.12). `dark`: the share of the colour a fully humid
-- climate takes away, `grey`: how far it goes toward its own grey.
M.HUMID_ROCK = {classes = {[1] = 1, [2] = 1, [11] = .8, [12] = .6, [13] = .8, [15] = 1, [16] = 1}, dark = .38, grey = .5}
-- Pure: pal with its rock as under the climate class `class` (a copy where it changes; pal itself
-- where the class is not humid)
function M.humidRock(pal, class)
  local H = M.HUMID_ROCK
  local h = class and H.classes[class] or 0
  if h <= 0 or type(pal) ~= 'table' or type(pal.rock) ~= 'table' then return pal end
  local out = {}
  for k, v in pairs(pal) do out[k] = v end
  local c = pal.rock
  local g = (c[1] + c[2] + c[3]) / 3
  local rock = {}
  for k = 1, 3 do rock[k] = floor((c[k] + (g - c[k]) * H.grey * h) * (1 - H.dark * h) + .5) end
  out.rock = rock
  return out
end

-- A humid summer's dry grass is olive, not straw (17.12, the recipe of photo 07): the planet's dry
-- layer is a yellow a third lighter than its grass, so a moor's mottles of the dry layer read as
-- blots of straw on green where Glen Coe's slopes are green with olive and yellowish tints (its
-- texture is lighter than the grass's too: at halfway the patches still rendered straw, K9). Under
-- a humid sky (M.HUMID_ROCK.classes) the dry key goes `toward` its way to the colour the grass
-- layer has, in linear light: the layer then lies between its own colour and the grass's.
M.HUMID_DRY = {toward = .8}
-- Pure: the colour of key `key` (sRGB) that puts the layer `layer` (of that key) `t` of its way to
-- the colour the layer `to` (of key `toKey`) has, in linear light; nil when one is not known
local function layerToward(pal, lib, layer, key, to, toKey, t)
  local L, base = lib.layers, lib.base
  if not (L and L[layer] and L[to] and base) then return nil end
  local a, b, ba, bb = M.colour(pal, key), M.colour(pal, toKey), M.colour(base, key), M.colour(base, toKey)
  if not (a and b and ba and bb) then return nil end
  local c = {}
  for i = 1, 3 do
    -- the layers' colours now (linear): the planet's times the key's gain
    local la = lin(L[layer][i]) * lin(a[i]) / max(lin(ba[i]), 1e-4)
    local lb = lin(L[to][i]) * lin(b[i]) / max(lin(bb[i]), 1e-4)
    c[i] = min(255, floor(enc((la + (lb - la) * t) / max(lin(L[layer][i]), 1e-4) * lin(ba[i])) * 255 + .5))
  end
  return c
end
local function humidShare(pal, class) return type(pal) == 'table' and class and M.HUMID_ROCK.classes[class] or 0 end
-- Pure: pal with its dry key moved so (a copy where it changes)
function M.humidDry(pal, class, lib)
  local h = humidShare(pal, class)
  local c = h > 0 and layerToward(pal, lib or LIB, 'e2rLandDry', 'dry', 'e2rLandGrass', 'grass', M.HUMID_DRY.toward * h)
  if not c then return pal end
  local out = {}
  for k, v in pairs(pal) do out[k] = v end
  out.dry = c
  return out
end
-- Stony ground under a humid sky is stone, not soil (17.12, Glen Coe): the rocky layer (scree and
-- stony heath round a crag) had the soil's colour, a light brown, and lay as a tan rim round the
-- dark grey faces, where photo 07 has grey scree and green between. Under a humid sky its key
-- `stony` (the soil's elsewhere) goes `toward` its way to the colour the rock layer has (after
-- M.humidRock), in linear light.
M.HUMID_STONY = {toward = .7}
function M.humidStony(pal, class, lib)
  local h = humidShare(pal, class)
  local c = h > 0 and layerToward(pal, lib or LIB, 'e2rLandRocky', 'stony', 'e2rLandRock', 'rock', M.HUMID_STONY.toward * h)
  if not c then return pal end
  local out = {}
  for k, v in pairs(pal) do out[k] = v end
  out.stony = c
  return out
end
-- Pure: what a humid sky does to a palette (M.humidRock, then M.humidDry, M.humidStony)
function M.humid(pal, class, lib)
  return M.humidStony(M.humidDry(M.humidRock(pal, class), class, lib), class, lib)
end
-- (release 1.3.4) the humid sky is the real pack's: another style's palette is as in 1.3.0
local function asIs(pal) return pal end

-- The measured colour of the place's bare land (groundcolour.lua: {r, g, b, conf}, sRGB 0-255; red
-- rocks 17.12). The reference places' sand is their bare class from space too, so the local one
-- takes its place: the palette's bare keys move to it by its confidence. A key's colour is its base
-- times the sand's local gain to `power` (palette.py's DERIVED: soil and rock followed the far sand
-- softly; here the bare land is this place's own, so the floor takes it whole, the rock most of it).
-- The layers keep their own base colours (a rock layer darker than the sand), so sand, scree and
-- wall are kindred, not one paint. The measure is taken in the far map's saturation (M.FLOOR.sat):
-- its own was taken back for the reference places' terms, and the game draws the same picture with
-- it far off. Unsaturated, Monument Valley's crag was grey-brown on red sand: the game's grey stone
-- (t_rock_cliff_01 sRGB 115) times its gain came to (106,88,75), the plinth a grey wedge (red rocks
-- 18.12, B10; the look lab's rock 1.12/.94/.86 warmer was the photo's red-brown, this gain is about it).
M.BARE = {sand = 1, soil = 1, desert = 1, stony = .85, rock = .8, crag = .8}
-- The dry grass layer (key dry) is a steppe's or a desert's grassland: from space mostly its ground
-- where the land is bare. Its drawn layer goes with the floor's others (M.FLOOR) to the measured
-- floor's colour by the bare share of the land past DRY_SHARE[1] (none) to [2] (whole), times the
-- confidence: Monument Valley's "grassland" (bare .95) was straw yellow over red sand (red rocks
-- 18.12, the trio camera's foreground 87 % e2rTurfDry). The dry layer's own tone times the soil's
-- gain was olive (B2: rendered (170,132,64) for the photo's (195,122,80)): its straw green stayed.
-- A green or a golden steppe (bare under .5) keeps its straw.
M.DRY_SHARE = {.5, .9}
-- The floor's sand on such land (the same share past DRY_SHARE, times the confidence) is the
-- soil's colour, keeping the `q` power of its own lightness against the soil layer's (linear).
-- Each key's gain on the base had kept the planet's ratios: on Monument Valley's floor the sand
-- layer (the bare patches between the tufts, VEG.measuredPatch) came out (188,139,91) beside the
-- soil's (102,70,45), cream blots on red-brown (B6, the trio camera; the photo's floor is one red
-- sand, rendered (192,120,80) where B7's soil patches rendered (147,98,58) and its sand (191,164,127)).
-- The measured colour itself as the floor's (B8) washed it all out to beige (185,141,109), and the
-- sand to the soil's colour (B10) left the cream: the patches between the tufts are the grass
-- layer (e2rTurfGrass 32 % of the near floor, the steppe's ground where VEG.measuredPatch keeps no
-- plant), (134,115,85), rendered (191,164,127). The measure is in the palette's terms, its
-- saturation taken back (bare_colour.py UNSATURATE); the far map draws the same picture with
-- s2_colour.SATURATION (the Sentinel-2 floor ~(170,120,74)). So the floor's layers go to the
-- measured colour saturated as the far map's, the near floor the far one's colour, each keeping
-- the `q` power of its own lightness against the `ref` layer's (linear): the sand a little lighter
-- than the soil. Pairs: {layer, key}. The keys that take another's colour (FALLBACK: the engine's
-- grass blades, the far map, the woods take the grass's) keep the one they had.
M.FLOOR = {q = .25, sat = 1.45, ref = 'e2rLandNone',
  layers = {{'e2rLandNone', 'soil'}, {'e2rLandDry', 'dry'}, {'e2rLandGrass', 'grass'}, {'e2rLandSand', 'sand'}}}
-- The rock on such land (the same share past DRY_SHARE, times the confidence) takes the floor's hue
-- at its own lightness: the block's rock layers (key rock; e2rLandScree takes the same gain) and the
-- meshes' bare rock, cliff and scree (crag) draw the measured floor colour (in the far map's
-- saturation, as the floor) scaled to the luminance they drew. Sentinel-2 has Monument Valley's
-- walls (156,111,74; slopes over 40 deg) of the floor's hue (173,120,74; under 4 deg): red over
-- blue 2.1. The palette's rock and crag (M.BARE, power .8) drawn through the planet's grey stone
-- were (126,95,66) and (118,95,63), grey-brown on a red floor: in the photo's morning shade the
-- walls (79,77,79) for (85,63,78), lit at noon (100,88,85) beside a floor of (209,143,103) (red rocks
-- 18.12, B16). Drawn in their palette colour instead (B17) they were the floor's lightness: in a
-- low afternoon sun pale peach (202,155,128) where the photo's are a dark red-brown; at their own
-- lightness (B18) red-brown (174,130,110), the plinth (196,138,106) for the photo's (136,92,87). DRAWN: what a
-- key's meshes draw at gain 1, the texture's linear mean times the material's factor. The crag's is
-- the bare rock's (t_macro_rocky, the walls); the cliff (t_rock_cliff_01, 100,97,90) and the scree
-- (t_dirt_rocky, 110,111,97) keep their own lightness against it.
M.ROCK = {layer = 'e2rLandRock', drawn = {crag = {113, 118, 108}}}
-- (red rocks 18.12, C1) Where the layer has the walls' own colour (groundcolour.lua: bare pixels on
-- slopes past 35 deg, times how many there are) the rock takes the walls' hue at its own lightness,
-- the floor's share or not: Bell Rock's red sandstone stands in a juniper wood (7 % bare) and Zion's
-- walls over a green valley, where the floor's rule above had nothing to say (B19's held-out Bell
-- Rock: grey cones). Both weigh by their confidence: the floor's share past DRY_SHARE times its own,
-- the walls' by their pixels (groundcolour.lua M.WALL); with no wall colour the floor's rule alone.
-- Pure: an sRGB colour with its distance from its grey (the same luminance, linear) times `sat`
function M.saturated(c, sat)
  local a = {lin(c[1]), lin(c[2]), lin(c[3])}
  local y = .2126 * a[1] + .7152 * a[2] + .0722 * a[3]
  local out = {}
  for i = 1, 3 do out[i] = min(255, floor(enc(max(0, y + (a[i] - y) * sat)) * 255 + .5)) end
  return out
end
-- Pure: the colour of key `key` that puts layer `layer` `t` of its way to `colour` (sRGB) times the
-- layer's lightness against `ref`'s to the q power, in linear light; nil when one is not known
local function layerTo(pal, lib, layer, key, colour, ref, q, t)
  local L, base = lib.layers, lib.base
  if not (L and L[layer] and L[ref] and base) then return nil end
  local a, ba = M.colour(pal, key), M.colour(base, key)
  if not (a and ba) then return nil end
  local function lum(c) return .2126 * lin(c[1]) + .7152 * lin(c[2]) + .0722 * lin(c[3]) end
  local k = (lum(L[layer]) / max(lum(L[ref]), 1e-4)) ^ q
  local c = {}
  for i = 1, 3 do
    local la = lin(L[layer][i]) * lin(a[i]) / max(lin(ba[i]), 1e-4)
    local lt = lin(colour[i]) * k
    c[i] = min(255, floor(enc((la + (lt - la) * t) / max(lin(L[layer][i]), 1e-4) * lin(ba[i])) * 255 + .5))
  end
  return c
end
-- Pure: the colour of key `key` that puts a mesh drawing `own` at gain 1 `t` of its way to `hue`'s
-- colour at the luminance it draws now (sRGB, linear light; the key's base its own or M.BASE_OF's);
-- nil when one is not known
local function lum(c) return .2126 * c[1] + .7152 * c[2] + .0722 * c[3] end
local function drawnTo(pal, lib, key, own, hue, t)
  local base = lib.base
  local a = M.colour(pal, key)
  local ba = base and (M.colour(base, key) or (M.BASE_OF[key] and M.colour(base, M.BASE_OF[key])))
  if not (a and ba and hue and own) then return nil end
  local la, h = {}, {}
  for i = 1, 3 do
    la[i] = lin(own[i]) * lin(a[i]) / max(lin(ba[i]), 1e-4)
    h[i] = lin(hue[i])
  end
  local k = lum(la) / max(lum(h), 1e-6)
  local c = {}
  for i = 1, 3 do
    local lt = h[i] * k
    c[i] = min(255, floor(enc((la[i] + (lt - la[i]) * t) / max(lin(own[i]), 1e-4) * lin(ba[i])) * 255 + .5))
  end
  return c
end

function M.bareOf(pal, bare, lib)
  local conf = type(bare) == 'table' and tonumber(bare.conf) or 0
  local wall = type(bare) == 'table' and type(bare.wall) == 'table' and bare.wall or nil
  local tw = wall and min(1, max(0, tonumber(wall.conf) or 0)) or 0
  if type(pal) ~= 'table' or (conf <= 0 and tw <= 0) then return pal end
  conf = min(1, max(0, conf))
  lib = lib or LIB
  local base = lib.base or {}
  local sand = M.colour(base, 'sand')
  if not sand then return pal end
  local g, seen = {}, M.saturated(bare, M.FLOOR.sat)
  for i = 1, 3 do
    g[i] = min(M.GAIN_MAX, max(M.GAIN_MIN, lin(seen[i]) / max(lin(sand[i]), 1e-4)))
  end
  local out = {}
  for k, v in pairs(pal) do out[k] = v end
  for key, power in pairs(M.BARE) do
    local b = M.colour(base, key) or (M.BASE_OF[key] and M.colour(base, M.BASE_OF[key])) or sand
    local cur = M.colour(pal, key) or b
    local c = {}
    for i = 1, 3 do
      local want = lin(b[i]) * g[i] ^ power
      c[i] = min(255, floor(enc(lin(cur[i]) * (1 - conf) + want * conf) * 255 + .5))
    end
    out[key] = c
  end
  local s = tonumber(bare.share)
  local t = s and min(1, max(0, (s - M.DRY_SHARE[1]) / (M.DRY_SHARE[2] - M.DRY_SHARE[1]))) * conf or 0
  -- (C1) the walls weigh by how sure their colour is: the rock goes tr of its way, to a hue between
  -- the floor's and the walls' by what each is sure of (u, the walls' part, in linear light). No
  -- wall colour (tw 0): the floor's rule as it was (B19); a wall barely seen over a sure grey floor
  -- stays near the floor's grey (a step to the walls' full red at any tw > 0 was C1's first cut).
  local tr = t + (1 - t) * tw
  if tr > 0 and lib.layers then
    for _, key in ipairs(M.KEYS) do
      if out[key] == nil then out[key] = M.colour(out, key) end
    end
    local floorColour, moved = M.saturated(bare, M.FLOOR.sat), {}
    if t > 0 then
      for _, pair in ipairs(M.FLOOR.layers) do
        moved[pair[2]] = layerTo(out, lib, pair[1], pair[2], floorColour, M.FLOOR.ref, M.FLOOR.q, t)
      end
    end
    local hue = floorColour
    if tw > 0 then
      local u, w = tw / (tw + t * (1 - tw)), M.saturated(wall, M.FLOOR.sat)
      hue = {}
      for i = 1, 3 do hue[i] = enc(lin(floorColour[i]) * (1 - u) + lin(w[i]) * u) * 255 end
    end
    moved.rock = drawnTo(out, lib, 'rock', lib.layers[M.ROCK.layer], hue, tr)
    for key, own in pairs(M.ROCK.drawn) do moved[key] = drawnTo(out, lib, key, own, hue, tr) end
    for key, c in pairs(moved) do out[key] = c end
  end
  return out
end

-- Pure: the palette of a place: lon, lat and its climate (biome.lua's place: class, group).
-- Reference places within REACH, weighted by 1 / (d² + NEAR²), times SAME_GROUP for another class
-- of the place's group and OTHER_GROUP for another group (a climate border is then a turn of the
-- weights, not a cut); none within reach: the mean of the reference places of its climate class,
-- then of its group; then the base. Returns the palette and a label of what it is made of.
-- bare: the measured colour of its bare land (M.bareOf), nil where none is known. real: false for a
-- style other than the real pack's (no humid sky, no measured bare land: the palette of 1.3.0).
function M.at(lon, lat, place, lib, bare, real)
  lib = lib or LIB
  local humid = real == false and asIs or M.humid
  if real == false then bare = nil end
  local places = lib.places or {}
  local class = type(place) == 'table' and place.class or nil
  local group = type(place) == 'table' and place.group or nil
  local near, label = {}, {}
  for _, p in ipairs(places) do
    local d = km(lon, lat, p.lon, p.lat)
    if d <= (p.reach or M.REACH) then
      local w = 1 / (d * d + M.NEAR * M.NEAR)
      if class and p.class ~= class then w = w * (p.group == group and M.SAME_GROUP or M.OTHER_GROUP) end
      near[#near + 1] = {p.colours, w, p.id, d}
    end
  end
  if #near > 0 then
    table.sort(near, function(a, b) return a[2] > b[2] end)
    for k = 1, min(3, #near) do label[#label + 1] = near[k][3] end
    local pal = M.blend(near)
    local local_ = M.bareOf(pal, bare, lib)
    return humid(local_, class, lib), table.concat(label, '+') .. (local_ ~= pal and '+bare' or '')
  end
  for _, field in ipairs({'class', 'group'}) do
    local want = field == 'class' and class or group
    if want then
      local same = {}
      for _, p in ipairs(places) do
        if p[field] == want then same[#same + 1] = {p.colours, 1, p.id} end
      end
      if #same > 0 then
        local pal = M.blend(same)
        local local_ = M.bareOf(pal, bare, lib)
        return humid(local_, class, lib), field .. ':' .. tostring(want) .. (local_ ~= pal and '+bare' or '')
      end
    end
  end
  local local_ = M.bareOf(lib.base, bare, lib)
  return humid(local_, class, lib), 'base' .. (local_ ~= lib.base and '+bare' or '')
end

-- --- the game ------------------------------------------------------------------------------------

-- material families: name pattern -> key (the first that matches)
M.MESH = {
  {'^e2rf_farmland', 'crop'},
  {'^e2rf_cut_dry', 'dry'}, {'^e2rf_fade_dry', 'dry'}, {'^e2rf_dry_grass$', 'dry'}, {'^e2rf_grass_dry$', 'dry'},
  {'^e2rf_steppe$', 'dry'},
  {'^e2rf_cut_earth', 'soil'}, {'^e2rf_fade_earth', 'soil'}, {'^e2rf_earth$', 'soil'}, {'^e2rf_bare_ground$', 'soil'},
  {'^e2rf_edge_dirt$', 'soil'}, {'^e2rf_trodden$', 'soil'},
  {'^e2rf_cut_lush', 'lush'}, {'^e2rf_fade_lush', 'lush'}, {'^e2rf_grass_lush$', 'lush'},
  {'^e2rf_cut_grass', 'grass'}, {'^e2rf_fade_grass', 'grass'}, {'^e2rf_ground$', 'grass'}, {'^e2rf_verge$', 'grass'},
  {'^e2rf_edge_grass$', 'grass'}, {'^e2rf_road_track$', 'grass'},
  {'^e2rf_meadow$', 'meadow'}, {'^e2rf_heath$', 'meadow'}, {'^e2rf_tundra$', 'meadow'},
  {'^e2rf_park$', 'park'}, {'^e2rf_orchard$', 'orchard'}, {'^e2rf_vineyard$', 'orchard'},
  {'^e2rf_scrub$', 'scrub'}, {'^e2rf_wetland$', 'wetland'},
  -- the far view: its classes, the woods' sides and the colour maps of the regions
  {'^e2rfar_grass$', 'grass'}, {'^e2rfar_farmland$', 'crop'}, {'^e2rfar_meadow$', 'meadow'},
  {'^e2rfar_forest$', 'forest'}, {'^e2rfar_canopy', 'forest'}, {'^e2rfar_orchard$', 'orchard'},
  {'^e2rfar_park$', 'park'}, {'^e2rfar_wetland$', 'wetland'}, {'^e2rfar_bare$', 'sand'}, {'^e2rfar_scrub$', 'scrub'},
  {'^e2rfar_rock$', 'rock'}, {'^e2rfar_tex_', 'farmap'}, {'^e2rf_farmap_', 'farmap'}, {'^e2rf_far_tree', 'forest'},
  -- a far wood's ground is the shade of its crowns (generator.lua emitTri): the cards' tone
  {'^e2rf_forest_far$', 'forest'},
  -- the engine's grass in the land's tone (turf.lua tintedMaterial)
  {'^e2rTurf_', 'blades'},
  -- Flora's leaf cutouts only. Bark, flowers on other materials and stock trees keep their maps.
  {'^e2rfl_.+_leaves_%x+$', 'leaves'}, {'^e2rf_plant_lib_', 'leaves'},
  -- the land's ready-made rock pieces in the place's rock (groundkit.lua M.TONE)
  {'^e2rk_rock', 'rock'},
  -- the meshes' bare rock, cliff, scree and desert floor (generator.lua surface kinds): only by a
  -- measured local colour (M.BASE_OF)
  {'^e2rf_bare_rock$', 'crag'}, {'^e2rf_cliff$', 'crag'}, {'^e2rf_scree$', 'crag'}, {'^e2rf_desert$', 'desert'},
}
-- the drawn ground's layers (turf.lua M.LAYERS order) -> key
M.LAYER_KEY = {e2rLandNone = 'soil', e2rLandGrass = 'grass', e2rLandLush = 'lush', e2rLandDry = 'dry',
  e2rLandCrop = 'crop', e2rLandForest = 'floor', e2rLandPine = 'needles', e2rLandVerge = 'grass',
  e2rLandRock = 'rock', e2rLandRocky = 'stony', e2rLandSand = 'sand', e2rLandMud = 'soil', e2rLandScree = 'rock',
  e2rLandWorn = 'soil', e2rLandTown = 'grass', e2rLandTrod = 'soil'}

function M.keyOf(name)
  for _, rule in ipairs(M.MESH) do
    if name:find(rule[1]) then return rule[2] end
  end
  return nil
end

-- The game's own plants beside Flora's (21.12: a calm meadow of Flora's toned cut-outs, and in it
-- tufts, bushes and young beeches in the stock yellow-green). Material -> the share of the leaves'
-- gain it takes, by its measured colour (its map's mean over the opaque texels times its factor):
-- none under a saturation of .40 and all from .60, none under a luminance of .03 and all from .06
-- (dark needles and grey-green olives keep their colour; the blades, the beech and the cork oak
-- take all of it). The lower levels of detail are materials of their own (`_distant`); a tree's
-- baked billboard is a picture and keeps its colour. The poplar's is our own summer green
-- (fast_style.POPLAR_LEAVES) times the gain.
M.STOCK = {m_grass_green_long_01 = 1, m_grass_green_short_01 = 1, m_seeded_grass_01 = .45, m_seeded_grass_02 = 1,
  m_seeded_grass_03 = .6, forest_vegetation = .4, Groundcover_spring = .35, tall_plant_vegetation = .25,
  generibush_leaves = .95, cork_oak = 1, m_cork_oak_distant = .9, beech_leaves = 1, m_ind_beech_leaves = 1,
  m_beech_leaves_distant = .7, oak_leaves_01 = .6, oak_leaves_02 = .6, m_oak_leaves_01 = .65, m_oak_leaves_02 = .65,
  m_oak_leaves_distant = .45, m_oak_leaves_02_distant = .65, Moss_01 = .85, m_poplar_leaves_01 = 1,
  m_poplar_leaves_02 = 1, scots_pine = .2, fir_leaves = .2, fir_leaves_02 = .15, m_fanpalm_leaves = .2}

-- Pure: the gain of a stock plant's material: `share` of the way from none to the leaves' gain.
function M.stockGain(leaves, share)
  return {1 + (leaves[1] - 1) * share, 1 + (leaves[2] - 1) * share, 1 + (leaves[3] - 1) * share}
end

-- Flora's solid green parts (a blade of meadow grass, a maize leaf, a lily pad: plain geometry in
-- one colour, the material's factor, named `bark` like every part that is not a cut-out). A flat
-- colour can be brought to any other, so these are first brought under the saturation the toned
-- cut-outs have (maize stood at sRGB 89 112 0), then take the leaves' gain.
M.SOLID = {name = '^e2rfl_.+_bark_%x+$', green = 1.08, sat = .5}

-- Pure: whether a factor string is a leaf's green (green over red and blue by M.SOLID.green).
function M.leafy(factor)
  local f = {}
  for v in tostring(factor or ''):gmatch('[-%d.eE]+') do f[#f + 1] = tonumber(v) end
  if #f < 3 then return false end
  return f[2] > f[1] * M.SOLID.green and f[2] > f[3] * M.SOLID.green
end

-- Pure: a factor string with its saturation ((max - min) / max, sRGB) brought down to `sat` at the
-- same luminance: every channel moved toward the colour's grey by the same share, linear.
function M.calmed(factor, sat)
  sat = sat or M.SOLID.sat
  local f = {}
  for v in tostring(factor or ''):gmatch('[-%d.eE]+') do f[#f + 1] = tonumber(v) end
  for i = 1, 4 do f[i] = f[i] or 1 end
  local hi, lo = max(f[1], f[2], f[3]), min(f[1], f[2], f[3])
  if hi <= 0 or (hi - lo) / hi <= sat then return factor end
  local c = {flin(f[1]), flin(f[2]), flin(f[3])}
  local y = .2126 * c[1] + .7152 * c[2] + .0722 * c[3]
  -- the share kept of each channel's distance from the grey: by halving, on the encoded colour
  local a, b = 0, 1
  local out
  for _ = 1, 16 do
    local k = (a + b) / 2
    local e = {enc(y + (c[1] - y) * k), enc(y + (c[2] - y) * k), enc(y + (c[3] - y) * k)}
    local mx, mn = max(e[1], e[2], e[3]), min(e[1], e[2], e[3])
    if (mx - mn) / max(mx, 1e-6) > sat then b = k else a, out = k, e end
  end
  if not out then return factor end
  return string.format('%.4f %.4f %.4f %g', out[1], out[2], out[3], f[4])
end

-- Pure: a factor string "r g b a" times a linear gain, as the engine reads factors (sRGB).
function M.scaled(factor, gain)
  local f = {}
  for v in tostring(factor or ''):gmatch('[-%d.eE]+') do f[#f + 1] = tonumber(v) end
  for i = 1, 4 do f[i] = f[i] or 1 end
  local out = {}
  for i = 1, 3 do out[i] = string.format('%.4f', enc(flin(f[i]) * gain[i])) end
  out[4] = string.format('%g', f[4])
  return table.concat(out, ' ')
end

-- Pure: a PNG of one flat colour (sRGB 0-255), size x size, 8-bit RGB, its deflate stream stored
-- (no compression: ~197 KB at 256 px). The engine reads a terrain layer's base map through its
-- bitmap loader, which takes PNG and not DDS (dev session 5.12: "unable to find registration for
-- extension [dds]").
local crcTable
local function crc32(parts, bitlib)
  local band, bxor, rshift, bnot = bitlib.band, bitlib.bxor, bitlib.rshift, bitlib.bnot
  if not crcTable then
    crcTable = {}
    for i = 0, 255 do
      local c = i
      for _ = 1, 8 do
        if band(c, 1) == 1 then c = bxor(rshift(c, 1), 0xEDB88320) else c = rshift(c, 1) end
      end
      crcTable[i] = c
    end
  end
  local c = 0xFFFFFFFF
  for _, s in ipairs(parts) do
    for i = 1, #s do
      c = bxor(crcTable[band(bxor(c, s:byte(i)), 0xFF)], rshift(c, 8))
    end
  end
  c = bnot(c)
  if c < 0 then c = c + 4294967296 end
  return c
end
local function be32(v) return string.char(floor(v / 16777216) % 256, floor(v / 65536) % 256, floor(v / 256) % 256, v % 256) end
local function chunk(kind, data, bitlib)
  return be32(#data) .. kind .. data .. be32(crc32({kind, data}, bitlib))
end
function M.flatPng(c, size, bitlib)
  size = size or 256
  bitlib = bitlib or bit
  local px = string.char(c[1], c[2], c[3])
  local first = '\0' .. string.rep(px, size)
  local rest = '\2' .. string.rep('\0', size * 3)          -- filter 2 (Up): a row like the one above
  local raw = first .. string.rep(rest, size - 1)
  -- zlib: header, stored blocks of at most 65535 bytes, Adler-32
  local z = {'\120\1'}
  local n, pos = #raw, 1
  while pos <= n do
    local len = min(65535, n - pos + 1)
    local final = pos + len > n and 1 or 0
    z[#z + 1] = string.char(final, len % 256, floor(len / 256), (65535 - len) % 256, floor((65535 - len) / 256))
    z[#z + 1] = raw:sub(pos, pos + len - 1)
    pos = pos + len
  end
  local a, b = 1, 0
  -- (Adler-32 of a few runs: the first row, then rows of zeros after their filter byte)
  for i = 1, #first do a = (a + first:byte(i)) % 65521; b = (b + a) % 65521 end
  for _ = 1, size - 1 do
    a = (a + 2) % 65521; b = (b + a) % 65521
    b = (b + a * size * 3) % 65521
  end
  z[#z + 1] = be32(b * 65536 + a)
  local ihdr = be32(size) .. be32(size) .. '\8\2\0\0\0'
  return '\137PNG\r\n\26\n' .. chunk('IHDR', ihdr, bitlib) .. chunk('IDAT', table.concat(z), bitlib)
    .. chunk('IEND', '', bitlib)
end

local S = {orig = {}, set = {}, layerOrig = {}, layerIndex = {}, layerColour = {}, current = nil, label = nil, at = nil,
  todo = nil, list = nil, scanAt = nil, stats = {applied = 0, materials = 0, layers = 0, ms = 0, worstMs = 0}}
M.S = S
M.stats = S.stats

-- Linear light: take the bright yellow-green edge off sunlit cutouts without giving
-- foliage the full colour of the ground (a dry field need not have straw-coloured trees).
local function gains(pal, real)
  local g = {}
  for _, key in ipairs(M.KEYS) do g[key] = M.gainOf(pal, key) end
  g.leaves = real == false and {1, 1, 1} or {.82, .71, .96}
  -- the game's own plants by their share of it, Flora's solid greens all of it (calmed first)
  for name, share in pairs(M.STOCK) do g[name] = M.stockGain(g.leaves, share) end
  g.solid, g.calmSolid = g.leaves, real ~= false
  return g
end

-- Pure: two factor strings within a thousandth a channel
local function numbers(s)
  local f = {}
  for v in tostring(s or ''):gmatch('[-%d.eE]+') do f[#f + 1] = tonumber(v) end
  return f
end
function M.same(a, b)
  local x, y = numbers(a), numbers(b)
  for i = 1, 4 do
    if abs((x[i] or 1) - (y[i] or 1)) > 1e-3 then return false end
  end
  return true
end

-- Pure: a palette moved from `cur` toward `target` by at most `step` sRGB units on its largest
-- difference (the whole palette by the same share, linear); the target itself when it is closer.
function M.toward(cur, target, step)
  if not cur then return target end
  local d = M.distance(cur, target)
  if d <= step then return target end
  local t = step / d
  return M.blend({{cur, 1 - t}, {target, t}})
end

-- the materials of the families above, found by a scan of the scene's materials (names kept; a
-- scan at most every SCAN s: the list of every material's name is a few thousand strings)
M.SCAN = 4
local keyCache = {}
local function candidates(now)
  if S.list and S.scanAt and now and now - S.scanAt < M.SCAN then return S.list end
  S.scanAt = now
  local list = {}
  if scenetree and scenetree.findClassObjects then
    for _, name in ipairs(scenetree.findClassObjects('Material') or {}) do
      if name:sub(1, 3) == 'e2r' then
        local key = keyCache[name]
        if key == nil then
          key = M.keyOf(name) or false
          -- a far map in the land's real colour (Sentinel-2, s2_colour.py) is the place already
          if key == 'farmap' then
            local m = scenetree.findObject(name)
            local map = m and m:getField('baseColorMap', 0) or ''
            if map:find('%.s2%.') then key = false end
          end
          -- one of Flora's solid parts that is a leaf's green (its factor, read once)
          if not key and name:find(M.SOLID.name) then
            local m = scenetree.findObject(name)
            if m and M.leafy(m:getField('baseColorFactor', 0)) then key = 'solid' end
          end
          keyCache[name] = key
        end
        if key then list[#list + 1] = name end
      elseif M.STOCK[name] then
        keyCache[name] = name
        list[#list + 1] = name
      end
    end
  end
  S.list = list
  return list
end
M.candidates = candidates

-- one material to the palette in force: its own factor (as its maker set it) times its key's gain.
-- A factor that is not the one set here was set by its maker (a new material, or one loaded again
-- from its file): that is its own factor from now on. Returns whether it was changed.
local function applyOne(name, g)
  local m = scenetree.findObject(name)
  if not m then return false end
  local cur, set = m:getField('baseColorFactor', 0), S.set[name]
  if not (set and M.same(cur, set)) then S.orig[name] = cur end
  local key = keyCache[name]
  local want = M.scaled(key == 'solid' and g.calmSolid and M.calmed(S.orig[name]) or S.orig[name], g[key] or {1, 1, 1})
  S.set[name] = want
  if M.same(cur, want) then return false end
  m:setField('baseColorFactor', 0, want)
  pcall(function() m:flush() end)
  pcall(function() m:reload() end)
  return true
end

-- the factor a material made now should have (far.lua, turf.lua): its own times its key's gain
function M.factorFor(name, factor)
  local key = M.keyOf(name)
  if not key or not S.gains then return factor end
  return M.scaled(factor, S.gains[key])
end

-- The maps of earlier sessions go before this session's first (9.12: a player's profile held 1937
-- of them, 380 MB; every step of every palette had written its own). Not after a reload of Lua
-- alone: the layers may still show a file of this session.
local cleaned
local function cleanMaps()
  if cleaned then return end
  cleaned = true
  pcall(function()
    if not (FS and FS.findFiles and FS.removeFile and scenetree) then return end
    for layer in pairs(M.LAYER_KEY) do
      local mat = scenetree.findObject(layer)
      if mat and tostring(mat:getField('baseColorBaseTex', 0)):find('e2r_world/land/', 1, true) then return end
    end
    for _, file in ipairs(FS:findFiles('/e2r_world/land/', '*.png', 0, false, false) or {}) do
      if file:find('e2r_world/land/', 1, true) then FS:removeFile(file) end
    end
  end)
end

-- the layer's base map for a colour: written once a colour
local written = {}
local function layerMap(layer, c)
  local file = string.format('e2r_world/land/%s_%02x%02x%02x.png', layer, c[1], c[2], c[3])
  cleanMaps()
  if not written[file] then
    local ok = pcall(function() writeFile(file, M.flatPng(c)) end)
    if not ok then return nil end
    written[file] = true
  end
  return '/' .. file
end

-- The player's switch (world.lua 'lawnPaint'): a town's lawn painted green, not the soil under its
-- grass. Off by default (21.12, the user: the painted lawn's colour and texture look weak; the
-- grass grown on earth with a good texture is the lawn, the painted one an option).
M.lawnPaint = false
function M.setLawnPaint(on)
  on = on and true or false
  if M.lawnPaint == on then return end
  M.lawnPaint = on
  -- the layers are coloured again at the next look, as after a landing
  S.current, S.label, S.at, S.held, S.swapAt = nil, nil, nil, nil, nil
end

-- the layers' colours of a palette's gains (sRGB): each layer's planet colour times its key's gain
function M.layerColours(g)
  local out = {}
  for layer, key in pairs(M.LAYER_KEY) do
    local base = LIB.layers and LIB.layers[layer]
    if layer == 'e2rLandTown' and M.lawnPaint and LIB.lawn then base = LIB.lawn end
    if base then
      local c = {}
      for i = 1, 3 do c[i] = min(255, floor(enc(lin(base[i]) * g[key][i]) * 255 + .5)) end
      out[layer] = c
    end
  end
  return out
end

-- every layer whose colour moved: its map written (one file a frame: ~2 ms and 200 KB each), then
-- all set and the block told once (the engine builds the block's texture array again for any one
-- layer it is told of: ~11 ms of the call, and then 440-875 ms of the next frame's render, the
-- world tour's drive 5.12, out/polygon/tour-run/b: every stall of it). So the block is told only
-- while M.calm is true (world.lua: the landing, or a car that stands): a palette met while driving
-- holds its layers (S.held) until then, its materials applied at once.
-- (9.12, the user on the world tour: the grass is made again and the game freezes over and over
-- while the car stands. A calm car took the layers of every step of the drift, one every look or
-- two: the live profile's e2r-hang.txt had a 3.0-3.6 s frame for each, fourteen in one session, as
-- the player's settings build the array far longer than the dev session's. Now a calm look goes to
-- its place's palette at once (M.step), so a stand is one swap, and two swaps are SWAP_EVERY s
-- apart whatever asks; layers that wait are not written either.)
M.LAYER_CHANGE = 3     -- sRGB units: a layer nearer than this to what it shows keeps its map
M.SWAP_EVERY = 45      -- s between two swaps of the block's layers at the least
-- whether the block may be told of its layers now (M.now: M.step's clock)
local function swapDue()
  return M.calm and (not S.swapAt or (M.now or 0) - S.swapAt >= M.SWAP_EVERY or (M.now or 0) < S.swapAt)
end
local function writeOne(it)
  local mat = scenetree.findObject(it.layer)
  if mat and not S.layerOrig[it.layer] then S.layerOrig[it.layer] = mat:getField('baseColorBaseTex', 0) end
  it.path = layerMap(it.layer, it.colour)
end
local function swapLayers(items)
  local tb = scenetree.findObject(M.BLOCK or 'e2rTurf')
  local last
  for _, it in ipairs(items) do
    local mat = scenetree.findObject(it.layer)
    if mat then
      if not S.layerOrig[it.layer] then S.layerOrig[it.layer] = mat:getField('baseColorBaseTex', 0) end
      local path = it.path
      if path and mat:getField('baseColorBaseTex', 0) ~= path then
        mat:setField('baseColorBaseTex', 0, path)
        S.layerIndex[it.layer] = it.index
        S.stats.layers = S.stats.layers + 1
        last = it
      end
      S.layerColour[it.layer] = it.colour
    end
  end
  if last and tb and tb.updateMaterial then
    pcall(function() tb:updateMaterial(last.index, last.layer) end)
  end
end

-- the work of a palette, a little a frame: the layers' files one a frame, the materials by
-- BUDGET_MS and at most PER_FRAME a frame (a reload's own cost comes in the next render: by ~20 a
-- frame those frames were 100-360 ms, 1.6 s once, the tour's drive 5.12), the layers held for M.calm
M.BUDGET_MS = 1.5
M.PER_FRAME = 2
M.calm = true
-- the frame after a phase (the engine's own work of a swap or a reload comes in the next render):
-- its wall time, the most by phase (S.stats.after) and the last few (S.stats.afterLog)
local function afterPhase()
  if not S.phase then return end
  local ms = (os.clock() - S.phaseAt) * 1000
  local st = S.stats
  st.after = st.after or {}
  st.after[S.phase] = max(st.after[S.phase] or 0, ms)
  if ms > 50 then
    st.afterLog = st.afterLog or {}
    if #st.afterLog < 60 then st.afterLog[#st.afterLog + 1] = string.format('%s %.0f', S.phase, ms) end
  end
  S.phase = nil
end
local function stepWork()
  local todo = S.todo
  if not todo then return false end
  local t0 = os.clock()
  local phase
  -- (layers met while driving, or too soon after a swap, wait unwritten: S.held, M.step)
  if todo.layers and not swapDue() then S.held, todo.layers, todo.w = todo.layers, nil, 1 end
  if todo.layers and todo.w <= #todo.layers then
    phase = 'write'
    writeOne(todo.layers[todo.w])
    todo.w = todo.w + 1
  elseif todo.layers then
    phase = 'swap'
    swapLayers(todo.layers)
    todo.layers, S.swapAt = nil, M.now or 0
    S.stats.swaps = (S.stats.swaps or 0) + 1
  else
    phase = 'materials'
    local list, g, reloads = todo.materials, todo.gains, 0
    while todo.k <= #list do
      if applyOne(list[todo.k], g) then
        S.stats.materials = S.stats.materials + 1
        reloads = reloads + 1
      end
      todo.k = todo.k + 1
      if reloads >= M.PER_FRAME or (os.clock() - t0) * 1000 >= M.BUDGET_MS then break end
    end
    if todo.k > #list then S.todo = nil end
  end
  local ms = (os.clock() - t0) * 1000
  local st = S.stats
  st.ms = st.ms + ms
  st.worstMs = max(st.worstMs, ms)
  st.worst = st.worst or {}
  st.worst[phase] = max(st.worst[phase] or 0, ms)
  S.phase, S.phaseAt = phase, os.clock()
  return S.todo ~= nil
end

-- Put a palette in force: the layers next frame (those that moved), the materials over the frames
-- after it. layerNames: the block's layer names in order (turf.lua M.LAYERS through M.layerName).
-- A layer is always the library's colour times the gain, the base palette's too: the library's
-- colours are the land's (palette.py reads turf_art.LAND), and a planet built before they
-- changed shows the new ones all the same.
function M.apply(pal, label, layerNames, real)
  S.current, S.label, S.held = pal, label, nil
  S.gains = gains(pal, real)
  local colours = M.layerColours(S.gains)
  local layers = {}
  for k, name in ipairs(layerNames or {}) do
    local c, was = colours[name], S.layerColour[name]
    if c and (not was or max(abs(c[1] - was[1]), abs(c[2] - was[2]), abs(c[3] - was[3])) >= M.LAYER_CHANGE) then
      layers[#layers + 1] = {layer = name, index = k - 1, colour = c}
    end
  end
  S.todo = {layers = #layers > 0 and layers or nil, w = 1, materials = candidates(nil), k = 1, gains = S.gains}
  S.stats.applied = S.stats.applied + 1
  S.stats.label = label
end

-- Every frame from world.lua: the clock, the car's point in the landing's frame and the block's
-- layer names. A look every EVERY s, through M.where(x, y) -> lon, lat, climate (world.lua sets
-- it; nil: not known); a palette that differs by CHANGE or more is moved toward by DRIFT at a
-- look, so a border of climates is a slow turn of colour, not a jump. A calm car (M.calm) takes
-- the place's palette whole at its look: its layers are then one swap, not one a step.
M.DRIFT = 10
function M.step(now, x, y, layerNames)
  M.now = now
  afterPhase()
  if S.todo then return stepWork() end
  if S.held and swapDue() then
    -- (their maps a frame each, then the swap: stepWork)
    S.todo = {layers = S.held, w = 1, materials = {}, k = 1, gains = S.gains}
    S.held = nil
    S.stats.heldSwaps = (S.stats.heldSwaps or 0) + 1
    return stepWork()
  end
  if not M.where or (S.at and now - S.at < M.EVERY) then return false end
  S.at = now
  local lon, lat, place, bare, real = M.where(x, y)
  if not (lon and lat) then return false end
  local target, label = M.at(lon, lat, place, nil, bare, real)
  if not target then return false end
  if S.current and M.distance(target, S.current) < M.CHANGE then return false end
  M.apply(M.toward(S.current, target, S.current and not M.calm and M.DRIFT or 255), label, layerNames, real)
  return true
end

-- A new landing: the palette is chosen again at once (no drift), the materials found anew.
function M.reset()
  S.current, S.label, S.at, S.todo, S.list, S.scanAt, S.held = nil, nil, nil, nil, nil, nil, nil
  S.swapAt = nil
  S.layerColour = {}
  keyCache = {}
end

-- Materials made after the palette (a region's far map, the grass's tinted copies): the gains in
-- force. world.lua calls this every few seconds; a scan of names and a look at each, nothing set
-- where nothing is new.
-- (as the palette's own work: PER_FRAME reloads a frame; all in one frame was a stall when a
-- region's far maps came in)
function M.refresh(now)
  if not S.gains or S.todo then return 0 end
  local list = candidates(now)
  S.todo = {materials = list, k = 1, gains = S.gains}
  return #list
end

-- Everything as the planet has it, at once: the materials' own factors, the layers' own maps (the
-- developer's loop before a swap; the palette switched off).
function M.restore()
  for name, orig in pairs(S.orig) do
    local m = scenetree.findObject(name)
    if m and S.set[name] and M.same(m:getField('baseColorFactor', 0), S.set[name]) then
      m:setField('baseColorFactor', 0, orig)
      pcall(function() m:flush() end)
      pcall(function() m:reload() end)
    end
  end
  local tb = scenetree.findObject(M.BLOCK or 'e2rTurf')
  local last
  for layer, path in pairs(S.layerOrig) do
    local mat = scenetree.findObject(layer)
    if mat and mat:getField('baseColorBaseTex', 0) ~= path then
      mat:setField('baseColorBaseTex', 0, path)
      if S.layerIndex[layer] then last = layer end
    end
  end
  if last and tb and tb.updateMaterial then pcall(function() tb:updateMaterial(S.layerIndex[last], last) end) end
  S.orig, S.set, S.layerOrig, S.layerIndex = {}, {}, {}, {}
  M.reset()
end

return M
