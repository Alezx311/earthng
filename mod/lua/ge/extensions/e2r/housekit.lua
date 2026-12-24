-- The houses of the kit: whole detached houses made in Blender from the kit's modules
-- (earthng/housekit), each a shape of the planet, put on the footprints of the map as copies in
-- the Forest. The generator asks for one (BLD.kitHouse) where a house stands by itself on a plain
-- footprint; every other house keeps the walls and roofs of houses.lua and homes.lua.
--
-- A copy can only be turned and scaled alike in all directions, so a house is chosen by its size:
-- the kit builds every region's houses in some eight sizes that cover nine footprints of ten
-- within a tenth. What a car meets is the house's own walls and roof (M.body), not the footprint.
local M = {}

local lib
do
  local ok, found = pcall(require, 'ge/extensions/e2r/housekit_lib')
  lib = ok and type(found) == 'table' and found or {regions = {}}
end
M.lib = lib

M.RULE = {
  area = {42, 470},      -- m2 of footprint
  fill = .62,            -- of its frame a footprint covers: under it an L or a T no house here has
  scale = {.88, 1.1},    -- of a copy
  off = 1.2,             -- the most one side may differ from the footprint's, as a ratio
  near = .06,            -- houses this much worse than the best fit are as good as it
  drop = 2.2,            -- m from the highest ground along the walls to the lowest (the walls go down 2.5)
  row = 22,              -- m: a building=terrace shorter than this is not a row the kit has
  every = 4,             -- m between the points of that ground
  floors = 3,
}

-- The regions of the kit a place takes its houses from, 'region weight' words, as houses.lua has
-- its styles: by the look's block, with a zone of the climate in place of `any` where it is named.
M.blocks = {
  postsoviet = {any = 'ukraine 1'},
  central = {any = 'central 1', med = 'mediterranean 2 central 1'},
  western = {any = 'dach 1', med = 'mediterranean 1', cold = 'alpine 1'},
  british = {any = 'british 1'},
  nordic = {any = 'nordic 1'},
  mediterranean = {any = 'mediterranean 1', cold = 'alpine 1 mediterranean 2'},
  ['north-america'] = {any = 'usa 1', arid = 'southwest 1', med = 'southwest 3 usa 1'},
  latin = {any = 'latin 1'},
  ['east-asia'] = {any = 'china 1'},
  ['south-asia'] = {any = 'southasia 1'},
  ['southeast-asia'] = {any = 'seasia 1'},
  ['middle-east'] = {any = 'arid 1'},
  africa = {any = 'africa 1', arid = 'arid 2 africa 1', med = 'arid 1 mediterranean 1'},
  oceania = {any = 'oceania 1'},
}
-- a country of its own inside its block, by a pack's id or its first word
M.countries = {
  estonia = {any = 'nordic 2 central 2 ukraine 1'},
  romania = {any = 'central 2 ukraine 1'},
  croatia = {any = 'central 1', med = 'mediterranean 1'},
  georgia = {any = 'ukraine 2 mediterranean 1'},
  uzbekistan = {any = 'ukraine 1', arid = 'ukraine 1 arid 1'},
  france = {any = 'france 1', med = 'mediterranean 2 france 1', cold = 'alpine 1'},
  netherlands = {any = 'lowlands 1'},
  switzerland = {any = 'dach 3 alpine 2', cold = 'alpine 1'},
  turkey = {any = 'mediterranean 2 central 1'},
  israel = {any = 'arid 2 mediterranean 1'},
  japan = {any = 'japan 1'},
  ['south-korea'] = {any = 'japan 1 china 1'},
  ['south-africa'] = {any = 'oceania 1 mediterranean 1 africa 1'},
}
-- (France comes in regions too)
for id in ('alsace aquitaine auvergne basse-normandie bourgogne bretagne centre champagne-ardenne corse franche-comte haute-normandie '
    .. 'ile-de-france languedoc-roussillon limousin lorraine midi-pyrenees nord-pas-de-calais pays-de-la-loire picardie poitou-charentes '
    .. 'provence-alpes-cote-d-azur rhone-alpes'):gmatch('%S+') do M.countries[id] = M.countries.france end
for id, like in pairs({latvia = 'estonia', lithuania = 'estonia', bulgaria = 'romania', moldova = 'romania', serbia = 'croatia',
    ['bosnia-herzegovina'] = 'croatia', montenegro = 'croatia', macedonia = 'croatia', kosovo = 'croatia', albania = 'croatia',
    slovenia = 'croatia', armenia = 'georgia', azerbaijan = 'georgia', turkmenistan = 'uzbekistan', tajikistan = 'uzbekistan',
    kyrgyzstan = 'uzbekistan', belgium = 'netherlands', austria = 'switzerland', liechtenstein = 'switzerland',
    alps = 'switzerland', ['israel-and-palestine'] = 'israel', lebanon = 'israel', jordan = 'israel'}) do
  M.countries[id] = M.countries[like]
end

-- The kinds of building a single family lives in; a plain building=yes is one by its size.
M.homes = {yes = true, house = true, detached = true, residential = true, bungalow = true, villa = true, farm = true, cabin = true,
  cottage = true, semidetached_house = true, terrace = true}

function M.region(block, country)
  local id = tostring(country or '')
  return M.countries[id] or M.countries[id:match('^[^-]+') or ''] or M.blocks[block or '']
end

local parsed = {}
local function words(spec)
  local list = parsed[spec]
  if not list then
    list = {total = 0}
    for name, weight in spec:gmatch('(%S+)%s+(%d+)') do
      if lib.regions[name] then
        list[#list + 1] = {name, tonumber(weight)}
        list.total = list.total + tonumber(weight)
      end
    end
    parsed[spec] = list
  end
  return list
end

-- A whole number of `m` from a house's own number, another for each `salt`.
local function deal(h, salt, m)
  return math.floor((h % 1000003) * 7919 + salt * 104729 + math.floor(h / 1000003) * 31) % 1000003 % m
end

-- How a house of l x w stands on du (along the street) by dv: its scale and how far off it is.
local function fit(l, w, du, dv)
  local R = M.RULE
  local s = math.max(R.scale[1], math.min(R.scale[2], math.sqrt(du * dv / (l * w))))
  return s, math.max(math.abs(math.log(s * l / du)), math.abs(math.log(s * w / dv)))
end

-- The file of a house of the catalogue; look 2 is the same shape in other paint (housekit/looks.py).
local function file(region, row, look)
  return lib.dir .. region .. '_' .. row.n .. (look == 2 and '_v2' or '') .. '.cdae'
end

-- The house for a footprint, or nil where the kit has none that fits it.
-- c: h (the building's number), frame (generator.lua footprintFrame: ax, ay, bx, by, u0..v1, area),
--    x, y (the footprint's middle), tags, block, country, zone (houses.lua M.zone),
--    street ({x, y} towards it, or nil), sunY (the sun's side where there is no street: -1 or 1),
--    clear(dx, dy): whether the side that looks that way has room before it (a house turned aside)
-- Returns {row, region, shape, x, y, yaw, scale}: yaw turns the model's axes into the map's; or nil
-- and why not: small, large, outline, place, size (with the size asked for).
function M.choose(c)
  local R, f, tags = M.RULE, c.frame, c.tags or {}
  local du, dv = f.u1 - f.u0, f.v1 - f.v0
  if f.area < R.area[1] then return nil, 'small' end
  if f.area > R.area[2] then return nil, 'large', du, dv end
  if tags.building == 'terrace' and math.max(du, dv) < R.row then return nil, 'size', du, dv end
  local fill = f.area / (du * dv)
  if fill < R.fill then return nil, 'outline' end
  -- a footprint with a corner missing takes a house of its own area, not of its frame's
  if fill < .93 then local k = math.sqrt(fill / .93); du, dv = du * k, dv * k end
  local spec = M.region(c.block, c.country)
  if not spec then return nil, 'place' end
  local lists = words(c.zone and spec[c.zone] or spec.any)
  if lists.total == 0 then return nil, 'place' end
  local levels = tonumber(tags['building:levels'])
  local height = tonumber(tags.height)
  local shape = tags['roof:shape']
  -- the way the front looks: to the street, else to the sun; a house turned aside to it is the
  -- second choice (a narrow plot's house has its door at its side)
  local sx, sy = 0, c.sunY or -1
  if c.street then sx, sy = c.street[1], c.street[2] end
  local ca, cb = sx * f.ax + sy * f.ay, sx * f.bx + sy * f.by
  local along = math.abs(cb) >= math.abs(ca)       -- the street lies across v: the front runs along u
  -- the region by its weight, then the others in their order
  local n, first = deal(c.h, 11, lists.total), 1
  for k, item in ipairs(lists) do
    if n < item[2] then first = k; break end
    n = n - item[2]
  end
  for k = 0, #lists - 1 do
    local region = lists[(first + k - 1) % #lists + 1][1]
    local found, best = {}, math.log(R.off)
    for _, row in ipairs(lib.regions[region]) do
      local ok = not (levels and math.abs(row.f - levels) > .6) and not (height and math.abs(row.h - height) > 2.2)
      if ok and shape then ok = (shape == 'flat') == (row.flat == true) end
      if ok then
        for turn = 0, 1 do
          local front, deep = du, dv
          if along == (turn == 1) then front, deep = dv, du end
          local s, off = fit(row.l, row.w, front, deep)
          off = off + turn * .05
          if off <= math.log(R.off) then
            found[#found + 1] = {row, s, off, turn}
            best = math.min(best, off)
          end
        end
      end
    end
    local good = {}
    for _, one in ipairs(found) do if one[3] <= best + R.near then good[#good + 1] = one end end
    if #good > 0 then
      local one = good[deal(c.h, 23, #good) + 1]
      -- the front's way out: the street's side of the frame, or the side next to it
      local ox, oy = f.bx, f.by
      if not along then ox, oy = f.ax, f.ay end
      if ox * sx + oy * sy < 0 then ox, oy = -ox, -oy end
      if one[4] == 1 then
        ox, oy = -oy, ox
        if c.clear and not c.clear(ox, oy) then ox, oy = -ox, -oy end
      end
      return {row = one[1], region = region, shape = file(region, one[1], one[1].v and deal(c.h, 37, one[1].v) + 1), x = c.x, y = c.y,
        yaw = math.atan2(ox, -oy), scale = one[2], turned = one[4] == 1}
    end
  end
  return nil, 'size', du, dv
end

-- A point of the model on the map.
function M.at(p, x, y)
  local c, s = math.cos(p.yaw) * p.scale, math.sin(p.yaw) * p.scale
  return p.x + x * c - y * s, p.y + x * s + y * c
end

-- All the ground it takes, its porch, terrace and drive too: four corners on the map.
function M.ground(p)
  local o, out = p.row.o, {}
  for k, q in ipairs({{o[1], o[2]}, {o[3], o[2]}, {o[3], o[4]}, {o[1], o[4]}}) do
    local x, y = M.at(p, q[1], q[2])
    out[k] = {x, y}
  end
  return out
end

-- What a car meets: `face(points)` for each side of the walls and of the roof over them, the
-- corners counter-clockwise from outside. base: the ground's height at the house, bottom: how far
-- down the walls go.
function M.body(p, base, bottom, face)
  local b, s = p.row.b, p.scale
  local function ring(x0, y0, x1, y1, z)
    local out = {}
    for k, q in ipairs({{x0, y0}, {x1, y0}, {x1, y1}, {x0, y1}}) do
      local x, y = M.at(p, q[1], q[2])
      out[k] = {x, y, z}
    end
    return out
  end
  local low, eaves = ring(b[1], b[2], b[3], b[4], bottom), ring(b[1], b[2], b[3], b[4], base + b[5] * s)
  local crown = ring(b[6], b[7], b[8], b[9], base + b[10] * s)
  for k = 1, 4 do
    local n = k % 4 + 1
    face({low[k], low[n], eaves[n], eaves[k]}, false)
    if b[10] - b[5] > .3 then face({eaves[k], eaves[n], crown[n], crown[k]}, false) end
  end
  face(crown, true)
end

-- The shapes a place can meet (world.lua warms them at the landing: a shape's first copy costs the
-- engine tens of milliseconds).
function M.shapes(block, country)
  local spec, seen, out = M.region(block, country), {}, {}
  for _, list in pairs(spec or {}) do
    for _, item in ipairs(words(list)) do
      if not seen[item[1]] then
        seen[item[1]] = true
        for _, row in ipairs(lib.regions[item[1]]) do
          for look = 1, row.v or 1 do out[#out + 1] = file(item[1], row, look) end
        end
      end
    end
  end
  table.sort(out)
  return out
end

return M
