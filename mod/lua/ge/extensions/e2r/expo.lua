-- The exhibition of the asset library on the proving ground (earthng/proving_expo.py): an island of
-- nine tiles where every take of every library table stands once, with its name, beside a street
-- one drives along. The pack's manifest (country.polygon.expo) says only which show stands on
-- which side of which street; what is in a show is read here from the planet's own tables
-- (facade_lib, shop_lib, wall_lib, ...), so a take the library gains stands here with the next
-- planet and nobody edits a list.
--
-- spec: {tile = m, x0, x1 = the stretch of a street in a tile that has stands, front = m from a
-- street's middle to the line the stands begin at, streets = {y, ...} of a tile,
-- halls = {{i, j, streets = {{north = show, south = show}, ...}}, ...}, gallery = {...}}
-- show: {kind = one of M.SHOWS, ...its own words (a look, a part of a longer row)}.
--
-- A show is drawn on a Side: one side of one street, s metres along it as a passer-by reads it,
-- left to right, `out` metres from the front line toward the street (behind it below zero), z over
-- the ground. The generator gives the sink the pieces go to (generator.lua, after the buildings);
-- a test gives its own and counts them (earthng/tests/test_proving_expo.py).
local M = {}
local floor, ceil, max, min, sin, cos = math.floor, math.ceil, math.max, math.min, math.sin, math.cos

local function lib(name)
  local ok, data = pcall(require, 'ge/extensions/e2r/' .. name)
  return ok and type(data) == 'table' and data or nil
end
-- the tables, read at the first question (tests put their own)
M.libs = setmetatable({}, {__index = function(t, name)
  local data = lib(name) or false
  rawset(t, name, data)
  return data
end})

local function keys(t)
  local out = {}
  for k in pairs(t or {}) do if type(k) == 'string' then out[#out + 1] = k end end
  table.sort(out)
  return out
end

-- The names of a library's atlases that have a stand: the first volume of each (volumes.lua). The
-- others hold more takes of the same subjects; they hang in the halls of the whole library.
local function firsts(t)
  local out = {}
  for _, name in ipairs(keys(t)) do if not name:find('_%d+$') then out[#out + 1] = name end end
  return out
end

M.LIFT = .06    -- m: the stands' floor over the ground (the paving in front of them lies on it)
M.ROOT = .6     -- m: how deep a stand's walls go under it

-- the densities a hall is built without (native.lua): street trees and furniture hide the stands
M.BARE = {maxTrees = true, propSpacing = true, maxGrass = true}

-- --- the plan ---------------------------------------------------------------------------------
function M.valid(spec)
  return type(spec) == 'table' and type(spec.halls) == 'table' and type(spec.streets) == 'table'
    and type(spec.x0) == 'number' and type(spec.x1) == 'number' and type(spec.front) == 'number'
end
-- What stands in tile (i, j): the spec with that tile's hall alone (a job for a worker), or nil
function M.slice(spec, i, j)
  if not M.valid(spec) then return nil end
  for _, hall in ipairs(spec.halls) do
    if hall.i == i and hall.j == j then
      return {x0 = spec.x0, x1 = spec.x1, front = spec.front, streets = spec.streets, halls = {hall}, gallery = spec.gallery}
    end
  end
  return nil
end

-- --- a side of a street -------------------------------------------------------------------------
local Side = {}
Side.__index = Side
-- face: the way the stands look, -1 south (the street's north side), 1 north
function M.side(sink, spec, y, face)
  return setmetatable({sink = sink, L = spec.x1 - spec.x0, x0 = spec.x0, x1 = spec.x1, y = y - face * spec.front, face = face}, Side)
end
-- a point of the side in the tile's metres
function Side:at(s, out, z, u, v)
  if self.face < 0 then return {self.x0 + s, self.y - out, z, u, v} end
  return {self.x1 - s, self.y + out, z, u, v}
end
-- an upright picture, uv = {left, bottom, right, top}
function Side:picture(kind, s0, s1, z0, z1, out, uv, solid)
  self.sink.quad(kind, self:at(s0, out, z0, uv[1], uv[2]), self:at(s1, out, z0, uv[3], uv[2]),
    self:at(s1, out, z1, uv[3], uv[4]), self:at(s0, out, z1, uv[1], uv[4]), solid)
end
-- a take of a library table {u0, v0, u1, v1}: v0 its foot, or its top where `down` (the kit's cells)
function Side:take(kind, box, s0, s1, z0, z1, out, down)
  self:picture(kind, s0, s1, z0, z1, out, down and {box[1], box[4], box[3], box[2]} or {box[1], box[2], box[3], box[4]})
end
-- a sheet lying on the ground, seen from the street: uv as of a picture (its foot at the street)
function Side:flat(kind, s0, s1, out0, out1, z, uv, solid)
  self.sink.quad(kind, self:at(s0, out0, z, uv[1], uv[2]), self:at(s1, out0, z, uv[3], uv[2]),
    self:at(s1, out1, z, uv[3], uv[4]), self:at(s0, out1, z, uv[1], uv[4]), solid)
end
-- a box, out0 < out1, in a tileable material at m metres a repeat, or (m nil) in a colour of the
-- yard atlas; `open` names faces left out ('b' back, 't' top)
function Side:box(kind, m, s0, s1, out0, out1, z0, z1, open)
  -- (what stands on the ground goes on into it: the land's own unevenness must not show a gap)
  if z0 == 0 then z0 = -M.ROOT end
  local ds, d, h = s1 - s0, out1 - out0, z1 - z0
  open = open or ''
  local function uv(a, b)
    if m then return {0, b == h and z0 / m or 0, a / m, (b == h and z1 or b) / m} end
    local u = (self.sink.cell(kind) + .5) / 16
    return {u, .5, u, .5}
  end
  local mat = m and kind or 'yard'
  local q, a = self.sink.quad, function(...) return self:at(...) end
  local f, e, t = uv(ds, h), uv(d, h), uv(ds, d)
  q(mat, a(s0, out1, z0, f[1], f[2]), a(s1, out1, z0, f[3], f[2]), a(s1, out1, z1, f[3], f[4]), a(s0, out1, z1, f[1], f[4]), true)
  if not open:find('b') then
    q(mat, a(s1, out0, z0, f[1], f[2]), a(s0, out0, z0, f[3], f[2]), a(s0, out0, z1, f[3], f[4]), a(s1, out0, z1, f[1], f[4]), true)
  end
  q(mat, a(s1, out1, z0, e[1], e[2]), a(s1, out0, z0, e[3], e[2]), a(s1, out0, z1, e[3], e[4]), a(s1, out1, z1, e[1], e[4]), true)
  q(mat, a(s0, out0, z0, e[1], e[2]), a(s0, out1, z0, e[3], e[2]), a(s0, out1, z1, e[3], e[4]), a(s0, out0, z1, e[1], e[4]), true)
  if not open:find('t') then
    q(mat, a(s0, out1, z1, t[1], t[2]), a(s1, out1, z1, t[3], t[2]), a(s1, out0, z1, t[3], t[4]), a(s0, out0, z1, t[1], t[4]), true)
  end
end
-- A line of text centred at s, `size` m a letter (smaller where `room` m would not hold it), its
-- foot at z. ink: 'dark' on a pale board. lying: on the ground, its foot at `out`, read from the street.
M.TEXT = {aspect = .6, perRow = 16, least = .05}
function Side:text(str, size, s, out, z, room, ink, lying)
  local T = M.TEXT
  local glyphs = self.sink.glyphs(str)
  if #glyphs == 0 then return 0 end
  if room and #glyphs * size * T.aspect > room then size = max(T.least, room / (#glyphs * T.aspect)) end
  local cw = size * T.aspect
  local pad, at = (size - cw) / 2, s - #glyphs * cw / 2
  local kind = ink == 'dark' and 'glyphs_dark' or 'glyphs'
  for k, g in ipairs(glyphs) do
    if g >= 0 then
      local col, row = g % T.perRow, floor(g / T.perRow)
      local uv = {col / T.perRow, 1 - (row + 1) / T.perRow, (col + 1) / T.perRow, 1 - row / T.perRow}
      local l = at + (k - 1) * cw - pad
      if lying then self:flat(kind, l, l + size, out, out - size, z, uv)
      else self:picture(kind, l, l + size, z, z + size, out, uv) end
    end
  end
  return size
end
-- a kind's name as one reads it: no prefix of its table, no underscores; a facade's one-letter
-- prefix as the word it stands for (w_kitchen: a kitchen window; x: a fitting, its name says it)
local WORD = {w = ' window', m = ' attic window', d = ' door', md = ' door', b = ' balcony', x = ''}
function M.label(kind)
  local class, name = kind:match('^(%l%l?)_(.+)$')
  if class and WORD[class] then return (name:gsub('_', ' ')) .. WORD[class] end
  return (kind:gsub('^hw_[lh]_', ''):gsub('^clad_o_l_', 'clad '):gsub('^roof_[lh]_', ''):gsub('^pave_', ''):gsub('_', ' '))
end
-- One label for the neighbours of one name (a letter under a hand high is lost ten metres off):
-- list = {{name, s0, s1, z}, ...} in order along the side; z: the label's foot, the highest of its group
function Side:labels(list, size, out, ink)
  local k = 1
  while k <= #list do
    local e, last, z = list[k], k, list[k][4]
    while list[last + 1] and list[last + 1][1] == e[1] do last = last + 1; z = max(z, list[last][4]) end
    local before = list[k - 1] and list[k - 1][3] or 0
    local after = list[last + 1] and list[last + 1][2] or self.L
    local room = list[last][3] - e[2] + min(e[2] - before, after - list[last][3], 1)
    self:text(M.label(e[1]), size, (e[2] + list[last][3]) / 2, out, z, room, ink)
    k = last + 1
  end
end
-- a name plate: lines of text on a dark board, its middle at s and its foot at z
function Side:plate(lines, s, out, z, wide, size)
  size = size or .16
  local high = #lines * size * 1.35 + size * .5
  self:box('dark', nil, s - wide / 2, s + wide / 2, out - .04, out, z, z + high)
  for k, line in ipairs(lines) do
    self:text(line, size, s, out + .012, z + high - k * size * 1.35 - size * .1, wide - .12)
  end
  return high
end
-- a name plate on two posts in the grass
function Side:board(lines, s, out, wide, size)
  self:box('metal', nil, s - wide * .4 - .03, s - wide * .4 + .03, out - .1, out - .04, 0, .7)
  self:box('metal', nil, s + wide * .4 - .03, s + wide * .4 + .03, out - .1, out - .04, 0, .7)
  return self:plate(lines, s, out, .7, wide, size)
end
-- the show's heading over its middle: a long dark board on tall posts at the street's edge
function Side:heading(title, count)
  local text = (count and string.format('%s - %d', title, count) or title):gsub(':', ' /')
  self.sink.show(self, title, count)
  local size, wide = .9, #text * .9 * M.TEXT.aspect + 1.2
  local s = self.L / 2
  for _, x in ipairs({s - wide / 2 + .3, s + wide / 2 - .3}) do self:box('metal', nil, x - .1, x + .1, .3, .5, 0, 7.6) end
  self:box('dark', nil, s - wide / 2, s + wide / 2, .28, .52, 7.6, 9)
  self:text(text, size, s, .54, 7.85, wide - .6)
end

-- Things of widths w[k] in a row over [a, b] of the side, spread evenly: the start of each.
-- least: the smallest gap. Returns nil where they do not fit (a test asks for every show).
function M.spread(w, a, b, least)
  local total = 0
  for _, x in ipairs(w) do total = total + x end
  local gap = (b - a - total) / #w
  if gap < least - 1e-9 then return nil, total + least * #w - (b - a) end
  local out, at = {}, a + gap / 2
  for k, x in ipairs(w) do out[k], at = at, at + x + gap end
  return out, gap
end

-- --- the library's walls and roofs, by turn ------------------------------------------------------
-- every wall as {kind, metres a repeat}: the picture library's (wall_lib), then the houses' own
-- (house_lib); the same for the roofs
local function sheets(what)
  local out, seen = {}, {}
  local W, H = M.libs.wall_lib, M.libs.house_lib
  for _, name in ipairs(keys(W and W[what])) do out[#out + 1], seen[name] = {name, W[what][name]}, true end
  for _, name in ipairs(keys(H and H[what])) do
    if not seen[name] then out[#out + 1], seen[name] = {name, H[what][name]}, true end
  end
  return out
end
function M.walls() M.wallList = M.wallList or sheets('walls'); return M.wallList end
function M.roofs() M.roofList = M.roofList or sheets('roofs'); return M.roofList end
-- roofs that lie flat: a sheet of them on a pitch is no roof
M.FLAT = {roof_l_bitumen = true, roof_l_membrane = true, roof_l_gravel_roof = true, roof_l_polycarbonate = true, roof_h_flat_grey = true,
  roof_h_flat_mud = true, roof_h_flat_tan = true, roof_h_flat_white = true}
local function flatRoof(kind) return M.FLAT[kind] == true end
-- a quiet wall to hang things on: the library's own by turn, the pale ones (the labels are dark)
M.BACK = {'hw_l_plaster_scratch_white', 'hw_l_brick_painted_cream', 'hw_l_plaster_scratch_grey', 'hw_l_sandstone', 'hw_l_plaster_scratch_cream',
  'hw_l_brick_painted_white', 'hw_l_plaster_roughcast_cream', 'hw_l_shell_limestone', 'hw_l_plaster_scratch_ochre', 'hw_l_plaster_roughcast_white'}
local function backs()
  local W = M.libs.wall_lib
  local out = {}
  for _, kind in ipairs(M.BACK) do if W and W.walls[kind] then out[#out + 1] = {kind, W.walls[kind]} end end
  if #out == 0 then out = {M.walls()[1] or {'hw_white', 3}} end
  return out
end
-- a long wall of panels to hang takes on
function Side:gallery(s0, s1, high, panel)
  local pool = backs()
  local n = max(1, floor((s1 - s0) / (panel or 15) + .5))
  for k = 1, n do
    local w = pool[(k - 1) % #pool + 1]
    self:box(w[1], w[2], s0 + (s1 - s0) * (k - 1) / n, s0 + (s1 - s0) * k / n, -.5, 0, 0, high)
  end
  self:box('metal', nil, s0 - .05, s1 + .05, -.55, .05, high, high + .12)
end

-- --- the shows ----------------------------------------------------------------------------------
local S = {}
M.SHOWS = S

-- The takes of one regional atlas: {{name, k, w, h, box, lit, foot}, ...} windows first, then
-- doors, balconies and fittings. The kit shares some takes between two names (kit.lua, `alias`):
-- a table met twice is one subject.
local ORDER = {w = 1, m = 1, d = 2, md = 2, b = 3, x = 4}
function M.facadeTakes(look)
  local F = M.libs.facade_lib
  local A = F and F.atlases[look]
  if not A then return {}, nil end
  local names, seen, out = keys(A.cells), {}, {}
  for name in pairs(A.alias or {}) do seen[name] = true end
  table.sort(names, function(a, b)
    local p, q = ORDER[a:match('^%a+')] or 9, ORDER[b:match('^%a+')] or 9
    if p ~= q then return p < q end
    return a < b
  end)
  for _, name in ipairs(names) do
    local C = A.cells[name]
    if not seen[name] and not seen[C] then
      seen[C] = true
      for k, c in ipairs(C) do
        local class = ORDER[name:match('^%a+')] or 9
        out[#out + 1] = {name = name, k = k, w = c[5], h = c[6], box = c, class = class,
          lit = C.lit and C.lit[k] or nil, foot = class == 2 and 0 or class == 3 and .9 or class == 1 and .75 or 1.1}
      end
    end
  end
  return out, A
end
-- Windows, doors, balconies and fittings on one long wall at the height of the eye, a window's
-- night take over it.
function S.facades(side, show)
  local takes, A = M.facadeTakes(show.look)
  if not A then return end
  local w = {}
  for k, t in ipairs(takes) do w[k] = max(t.w, .75) end
  local at, gap = M.spread(w, 1, side.L - 1, .25)
  if not at then return side.sink.fail('facades ' .. show.look, gap) end
  side:gallery(0, side.L, 6.2)
  local nights, labels = 0, {}
  for k, t in ipairs(takes) do
    local s = at[k] + (w[k] - t.w) / 2
    local z = max(t.foot, t.h > 2.4 and .15 or 0)
    if t.class == 2 then z = 0 end
    side.sink.item(A.kind, t.name .. ' ' .. t.k, side)
    side:take(A.kind, t.box, s, s + t.w, z, z + t.h, .06, true)
    labels[k] = {t.name, s, s + t.w, t.class == 2 and t.h + .12 or 3.06}
    if t.lit then
      nights = nights + 1
      side:take(A.lit, t.lit, s, s + t.w, 3.55, 3.55 + t.h, .06, true)
    end
  end
  side:labels(labels, .32, .03, 'dark')
  side:heading(show.title or show.look, #takes + nights)
end

-- Whole shop fronts of a region as a street of two-storey buildings, two or three shops each
M.TRADES = {grocery = 'Grocery', supermarket = 'Supermarket', bakery = 'Bakery', pharmacy = 'Pharmacy', cafe = 'Cafe',
  restaurant = 'Restaurant', clothes = 'Clothes', shoes = 'Shoes', hairdresser = 'Hair salon', flowers = 'Flowers', butcher = 'Butcher',
  electronics = 'Electronics', books = 'Books', hardware = 'Hardware', pet = 'Pet shop', alcohol = 'Wine shop', greengrocer = 'Fruit and veg',
  chemist = 'Drugstore', bank = 'Bank', jewellery = 'Jewellery', toys = 'Toys', furniture = 'Furniture', optician = 'Optician', post = 'Post office'}
function S.shops(side, show)
  local lib = M.libs.shop_lib
  local R = lib and lib.regions[show.look]
  if not R then return end
  local fronts, w = {}, {}
  for _, trade in ipairs(keys(R.fronts)) do
    for k, f in ipairs(R.fronts[trade]) do
      fronts[#fronts + 1] = {trade = trade, k = k, f = f}
      w[#w + 1] = R.tall * f.aspect
    end
  end
  -- the buildings: fronts side by side until one is wide enough, a passage between two of them
  local houses, wide = {}, {}
  for k = 1, #fronts do
    local h = houses[#houses]
    if not h or h.w >= 14 then h = {w = .4, list = {}}; houses[#houses + 1] = h end
    h.list[#h.list + 1] = {k, h.w}
    h.w = h.w + w[k] + .4
  end
  for k, h in ipairs(houses) do wide[k] = h.w end
  local at, gap = M.spread(wide, 0, side.L, .4)
  if not at then return side.sink.fail('shops ' .. show.look, gap) end
  local kind, walls, roofs = 'shop_front_' .. show.look, M.walls(), M.roofs()
  local faces = keys(M.libs.type_lib and M.libs.type_lib.faces)
  local takes, A = M.facadeTakes(show.look)
  local windows = {}
  for _, t in ipairs(takes) do if t.class == 1 and t.w <= 1.7 and t.h <= 2 then windows[#windows + 1] = t end end
  local flat = {}
  for _, r in ipairs(roofs) do if flatRoof(r[1]) then flat[#flat + 1] = r end end
  for n, h in ipairs(houses) do
    local floors = 1 + (n * 7) % 3
    local s0, base = at[n], R.tall + .45
    local top = base + floors * 3
    local wall = walls[((show.first or 0) + n * 5) % #walls + 1]
    side:box(wall[1], wall[2], s0, s0 + h.w, -9, 0, 0, top, 't')
    local r = flat[n % max(1, #flat) + 1] or {'roof', 6}
    side:flat(r[1], s0, s0 + h.w, 0, -9, top - .02, {0, 0, h.w / r[2], 9 / r[2]}, true)
    side:box('metal', nil, s0 - .08, s0 + h.w + .08, -.05, .1, top - .02, top + .12)
    side:box('metal', nil, s0, s0 + h.w, -.02, .08, base - .12, base)
    for _, e in ipairs(h.list) do
      local F = fronts[e[1]]
      local f, a = F.f, s0 + e[2]
      local width = w[e[1]]
      side.sink.item(kind, F.trade .. ' ' .. F.k, side)
      side:take(kind, f.uv, a, a + width, 0, R.tall, .06)
      local b = f.fascia
      if b then
        local tall = (b[4] - b[2]) * R.tall
        local size = min(tall * .62, .62)
        local text, face = M.TRADES[F.trade] or F.trade, #faces > 0 and faces[(e[1] * 5) % #faces + 1] or nil
        local s, z, room = a + (b[1] + b[3]) / 2 * width, (b[2] + b[4]) / 2 * R.tall - size / 2, (b[3] - b[1]) * width * .86
        -- (in the shops' own lettering, a face each by turn; the plain letters where the planet has none)
        if not (face and side.sink.word(side, face, text, size * 1.25, s, .1, z - size * .125, room, f.pale and 'dark' or nil)) then
          side:text(text, size, s, .1, z, room, f.pale and 'dark' or nil)
        end
      end
    end
    -- the flats over the shops, by the same region's windows
    if #windows > 0 then
      local cols = max(1, floor(h.w / 2.6))
      for fl = 0, floors - 1 do
        for c = 1, cols do
          local t = windows[(n * 3) % #windows + 1]
          local m = s0 + h.w * (c - .5) / cols
          side:take(A.kind, t.box, m - t.w / 2, m + t.w / 2, base + fl * 3 + .7, base + fl * 3 + .7 + t.h, .05, true)
        end
      end
    end
  end
  side:heading(show.title or show.look, #fronts)
end

-- A house of one wall and one roof: the ridge along the street, a door and two windows
M.HOUSE = {w = 8.6, d = 7.4, tall = 3.1, eave = .45, pitch = .72}
function Side:house(s, wall, roof, dress, name)
  local H = M.HOUSE
  local out, s1 = -3, s + H.w
  local back, mid = out - H.d, out - H.d / 2
  local flat = flatRoof(roof[1])
  self:box(wall[1], wall[2], s, s1, back, out, 0, H.tall, 't')
  if flat then
    self:flat(roof[1], s - .15, s1 + .15, out + .15, back - .15, H.tall + .12, {0, 0, (H.w + .3) / roof[2], (H.d + .3) / roof[2]}, true)
    self:box('metal', nil, s - .2, s1 + .2, out + .12, out + .2, H.tall - .1, H.tall + .16)
  else
    local rise = H.d / 2 * H.pitch
    local m, q = wall[2], self.sink.quad
    -- the gables: a triangle of the wall over each end (a quad with two corners in one)
    for _, e in ipairs({{s, back, out}, {s1, out, back}}) do
      local a, b, c = self:at(e[1], e[2], H.tall, 0, H.tall / m), self:at(e[1], e[3], H.tall, H.d / m, H.tall / m),
        self:at(e[1], mid, H.tall + rise, H.d / 2 / m, (H.tall + rise) / m)
      q(wall[1], a, b, c, nil, true)
    end
    local e, r = H.eave, roof[2]
    local drop = e * H.pitch
    local slope = math.sqrt((H.d / 2 + e) ^ 2 + (rise + drop) ^ 2)
    local sa, sb, u = s - e, s1 + e, (H.w + 2 * e) / r
    q(roof[1], self:at(sa, out + e, H.tall - drop, 0, 0), self:at(sb, out + e, H.tall - drop, u, 0),
      self:at(sb, mid, H.tall + rise, u, slope / r), self:at(sa, mid, H.tall + rise, 0, slope / r), true)
    q(roof[1], self:at(sb, back - e, H.tall - drop, 0, 0), self:at(sa, back - e, H.tall - drop, u, 0),
      self:at(sa, mid, H.tall + rise, u, slope / r), self:at(sb, mid, H.tall + rise, 0, slope / r), true)
  end
  if dress then
    local d, a, b = dress.door, dress.a, dress.b
    local m = s + H.w / 2
    self:take(dress.kind, d.box, m - d.w / 2, m + d.w / 2, 0, d.h, out + .05, true)
    for k, t in ipairs({a, b}) do
      local x = m + (k == 1 and -1 or 1) * H.w * .3
      self:take(dress.kind, t.box, x - t.w / 2, x + t.w / 2, .85, .85 + t.h, out + .05, true)
    end
  end
  self:board(name, s + H.w / 2, -.4, 4.6, .3)
end
-- what a house of a look has in its front
local function dressOf(look, n)
  local takes, A = M.facadeTakes(look)
  local windows, doors = {}, {}
  for _, t in ipairs(takes) do
    if t.class == 1 and t.w <= 1.7 and t.h <= 1.9 then windows[#windows + 1] = t end
    if t.class == 2 and t.h <= 2.5 then doors[#doors + 1] = t end
  end
  if #windows == 0 or #doors == 0 then return nil end
  local w = windows[(n * 5) % #windows + 1]
  return {kind = A.kind, door = doors[(n * 3) % #doors + 1], a = w, b = w}
end
-- Every wall of the library as a house, the roofs by turn over them. part/of: the row of a street
function S.walls(side, show)
  local walls, roofs = M.walls(), M.roofs()
  local n0, n1 = floor(#walls * (show.part - 1) / show.of), floor(#walls * show.part / show.of)
  local w = {}
  for k = n0 + 1, n1 do w[#w + 1] = M.HOUSE.w end
  local at, gap = M.spread(w, 0, side.L, 1.2)
  if not at then return side.sink.fail('walls', gap) end
  local looks = keys(M.libs.facade_lib and M.libs.facade_lib.atlases)
  for k = n0 + 1, n1 do
    local wall, roof = walls[k], roofs[(k - 1) % #roofs + 1]
    side.sink.item(wall[1], wall[1], side)
    side.sink.item(roof[1], roof[1], side)
    side:house(at[k - n0], wall, roof, #looks > 0 and dressOf(looks[k % #looks + 1], k) or nil, {M.label(wall[1]), M.label(roof[1])})
  end
  side:heading(show.title or 'Walls and roofs', n1 - n0)
end

-- Every kind of fence, its takes one after another, in the length the photograph has
function S.fences(side, show)
  local F = M.libs.fence_lib
  if not F then return end
  local names, w = keys(F.kinds), {}
  for k, name in ipairs(names) do
    local K = F.kinds[name]
    local long = 0
    for _, c in ipairs(K.cells or {}) do long = long + c[5] end
    w[k] = long > 0 and long or 12
  end
  local at, gap = M.spread(w, 0, side.L, 1)
  if not at then return side.sink.fail('fences', gap) end
  for k, name in ipairs(names) do
    local K, s = F.kinds[name], at[k]
    if K.strip then
      side.sink.item(K.strip, name, side)
      for n = 0, 5 do side:picture(K.strip, s + n * 2, s + n * 2 + 2, 0, K.tall, 0, {0, 0, 1, 1}, true) end
    else
      for n, c in ipairs(K.cells) do
        side.sink.item(F.kind, name .. ' ' .. n, side)
        side:picture(F.kind, s, s + c[5], 0, K.tall, 0, {c[1], c[2], c[3], c[4]}, true)
        if K.solid then
          -- masonry has a back and a coping
          side.sink.quad(F.kind, side:at(s + c[5], -.25, 0, c[1], c[2]), side:at(s, -.25, 0, c[3], c[2]),
            side:at(s, -.25, K.tall, c[3], c[4]), side:at(s + c[5], -.25, K.tall, c[1], c[4]), true)
          side:flat(F.kind, s, s + c[5], 0, -.25, K.tall, {c[1], c[4] - (c[4] - c[2]) * .04, c[3], c[4]}, true)
        end
        s = s + c[5]
      end
    end
    side:board({M.label(name)}, at[k] + w[k] / 2, .9, 3.4, .36)
  end
  side:heading(show.title or 'Fences', #names)
end

-- Gates, garage doors and shutters, each between two posts
function S.gates(side, show)
  local F = M.libs.fence_lib
  if not F then return end
  local list, w = {}, {}
  for _, name in ipairs(keys(F.gates)) do
    for k, c in ipairs(F.gates[name]) do list[#list + 1] = {name, k, c}; w[#w + 1] = c[5] + .5 end
  end
  local at, gap = M.spread(w, 0, side.L, .3)
  if not at then return side.sink.fail('gates', gap) end
  local pool, labels = backs(), {}
  for k, g in ipairs(list) do
    local c, s = g[3], at[k]
    local wall = pool[(k - 1) % #pool + 1]
    local tall = c[6] + .1
    side.sink.item(F.kind, g[1] .. ' ' .. g[2], side)
    if g[1]:find('^yard') or g[1]:find('^barrier') then
      side:box(wall[1], wall[2], s, s + .25, -.25, 0, 0, tall)
      side:box(wall[1], wall[2], s + c[5] + .25, s + c[5] + .5, -.25, 0, 0, tall)
      side:picture(F.kind, s + .25, s + .25 + c[5], 0, c[6], -.1, {c[1], c[2], c[3], c[4]}, true)
    else
      -- a door stands in a wall: a garage
      side:box(wall[1], wall[2], s, s + c[5] + .5, -5, -.02, 0, tall + .4)
      side:picture(F.kind, s + .25, s + .25 + c[5], 0, c[6], .02, {c[1], c[2], c[3], c[4]})
    end
    labels[k] = {g[1], s, s + c[5] + .5, .3}
  end
  -- a low board before each pair
  for k = 1, #labels do
    if not labels[k - 1] or labels[k - 1][1] ~= labels[k][1] then
      local last = k
      while labels[last + 1] and labels[last + 1][1] == labels[k][1] do last = last + 1 end
      side:board({M.label(labels[k][1])}, (labels[k][2] + labels[last][3]) / 2, 1.6, 3.8, .34)
    end
  end
  side:heading(show.title or 'Gates and garage doors', #list)
end

-- The garden plants of the three families, every take of a plant side by side in its own bed
function M.plantList()
  local P = M.libs.plant_lib
  local out = {}
  for _, family in ipairs(firsts(P and P.families)) do
    local F = P.families[family]
    for _, name in ipairs(keys(F.plants)) do out[#out + 1] = {family = family, name = name, kind = F.kind, p = F.plants[name]} end
  end
  return out
end
function S.plants(side, show)
  local all = M.plantList()
  local n0, n1 = floor(#all * (show.part - 1) / show.of), floor(#all * show.part / show.of)
  local pitch = side.L / max(1, n1 - n0)
  local count = 0
  for k = n0 + 1, n1 do
    local e = all[k]
    local p, s = e.p, (k - n0 - 1) * pitch
    local wide = 0
    for _, t in ipairs(p) do wide = max(wide, p.tall * t[5]) end
    local step = min(pitch / #p, max(1.1, wide * 1.15))
    local first = s + pitch / 2 - step * (#p - 1) / 2
    if p.form == 'wall' then
      local w = M.walls()[(k * 11) % #M.walls() + 1]
      side:box(w[1], w[2], s + .2, s + pitch - .2, -2.9, -2.6, 0, max(2.6, p.tall + .3))
    else
      side:flat('earth', s + .3, s + pitch - .3, -.8, -3.6, .03, {0, 0, (pitch - .6) / 6, .5})
    end
    for n, t in ipairs(p) do
      local x, half = first + (n - 1) * step, p.tall * t[5] / 2
      side.sink.item(e.kind, e.name .. ' ' .. n, side)
      count = count + 1
      local uv = {t[1], t[2], t[3], t[4]}
      if p.form == 'wall' then
        side:picture(e.kind, x - half, x + half, 0, p.tall, -2.55, uv)
      elseif p.form == 'row' then
        -- a crop: three short rows of the clump
        for r = 0, 2 do side:picture(e.kind, x - half, x + half, -.04, p.tall, -1.5 - r * .7, uv) end
      else
        side:picture(e.kind, x - half, x + half, -.04, p.tall, -2.1, uv)
        side.sink.quad(e.kind, side:at(x, -2.1 + half, -.04, uv[1], uv[2]), side:at(x, -2.1 - half, -.04, uv[3], uv[2]),
          side:at(x, -2.1 - half, p.tall, uv[3], uv[4]), side:at(x, -2.1 + half, p.tall, uv[1], uv[4]))
      end
    end
    side:board({M.label(e.name)}, s + pitch / 2, -.2, min(4.4, pitch * .75), .36)
  end
  side:heading(show.title or 'Garden plants', count)
end

-- Pads one after another to drive over: every paving of the library, or the roads and the land
M.LAND = {'road', 'road_worn', 'road_broken', 'road_sett', 'road_gravel', 'road_dirt', 'road_track', 'footway', 'footway_asphalt',
  'sidewalk_tile', 'sidewalk_asphalt', 'ground', 'grass_lush', 'grass_dry', 'meadow', 'park', 'forest', 'orchard', 'scrub', 'heath',
  'steppe', 'dry_grass', 'tundra', 'farmland', 'vineyard', 'earth', 'bare_ground', 'trodden', 'mud', 'wetland', 'sand', 'beach', 'dune',
  'desert', 'scree', 'alpine', 'ballast', 'bare_rock', 'snow', 'glacier'}
M.LAND_M = {road_sett = 3, footway = 3, sidewalk_tile = 2.4, sidewalk_asphalt = 3, mud = 4, ballast = 4}
function S.pads(side, show)
  local list = {}
  if show.of == 'land' then
    for _, kind in ipairs(M.LAND) do list[#list + 1] = {kind, M.LAND_M[kind] or 12} end
  else
    local P = M.libs.paving_lib
    for _, kind in ipairs(keys(P and P.metres)) do list[#list + 1] = {kind, P.metres[kind]} end
  end
  local pitch = side.L / max(1, #list)
  for k, p in ipairs(list) do
    local s0, s1, m = (k - 1) * pitch, k * pitch, p[2]
    side.sink.item(p[1], p[1], side)
    -- (a lane of a car and a half beside the street: the pads touch, one drives over them all)
    side:flat(p[1], s0, s1, -1, -11, .05, {0, 0, pitch / m, 10 / m}, true)
    side:board({M.label(p[1])}, (s0 + s1) / 2, -11.6, min(6, pitch - .6), .5)
  end
  side:box('metal', nil, 0, side.L, -1, -.94, 0, .055)
  side:heading(show.title or 'Pavings', #list)
end

-- What lies on the ground, on a strip of asphalt: the sheets of leaves, grit and litter, the marks
-- (cracks, oil, tyres, potholes) and the covers
function S.details(side, show)
  local B = M.libs.bits_lib
  if not B then return end
  local list = {}
  local function sheetsOf(kind, sheets)
    for k, sheet in ipairs(sheets or {}) do
      list[#list + 1] = {kind = kind, name = sheet.use .. ' ' .. k, uv = sheet.uv, w = B.metres, h = B.metres, many = sheet.use ~= 'kerb'}
    end
  end
  sheetsOf(B.kind, B.sheets)
  for _, set in ipairs(B.sets or {}) do if set.kind ~= B.kind then sheetsOf(set.kind, set.sheets) end end
  for _, name in ipairs(keys(B.marks)) do
    for k, c in ipairs(B.marks[name]) do list[#list + 1] = {kind = B.markKind, name = name .. ' ' .. k, uv = c.uv, w = c.size[1], h = c.size[2]} end
  end
  for _, name in ipairs(keys(B.covers)) do
    -- (generator.lua makes `east` of the others: no cover of its own)
    if name ~= 'east' then
      for k, c in ipairs(B.covers[name]) do list[#list + 1] = {kind = B.coverKind, name = name .. ' ' .. k, uv = c.uv, w = c.size[1], h = c.size[2]} end
    end
  end
  local cols = ceil(#list / 2)
  local pitch = side.L / max(1, cols)
  for k = 0, 11 do
    side:flat('road', side.L * k / 12, side.L * (k + 1) / 12, -1, -11.4, .05, {0, 0, side.L / 12 / 30, 10.4 / 30}, true)
  end
  for k, e in ipairs(list) do
    local col, row = floor((k - 1) / 2), (k - 1) % 2
    local s, out = (col + .5) * pitch, row == 0 and -4.1 or -9.1
    side.sink.item(e.kind, e.name, side)
    -- a sheet as it is used, beside its own: two by two; a mark and a cover alone, half as large again
    if e.many and pitch >= 4.2 then
      for a = -1, 0 do
        for b = -1, 0 do side:flat(e.kind, s + a * e.w, s + (a + 1) * e.w, out - b * e.h, out - (b + 1) * e.h, .06, e.uv) end
      end
    else
      side:flat(e.kind, s - e.w / 2, s + e.w / 2, out + e.h / 2, out - e.h / 2, .06, e.uv)
    end
    side:text(M.label(e.name), .42, s, out + 2.6, .062, pitch * .92, nil, true)
  end
  side:heading(show.title or 'Leaves, litter, cracks, covers', #list)
end

-- The cut sign bodies, then what stands behind a shop's glass
function S.signs(side, show)
  local G = M.libs.sign_lib
  if not G then return end
  local list, w = {}, {}
  for _, name in ipairs(keys(G.body)) do
    local B = G.body[name]
    if type(B) == 'table' then
      for k, c in ipairs(B) do list[#list + 1] = {'sign_body', name .. ' ' .. k, c.uv, B.tall}; w[#w + 1] = B.tall * c.aspect end
    end
  end
  local D = G.display
  for _, trade in ipairs(keys(D and D.trades)) do
    for k, cell in ipairs(D.trades[trade]) do
      local x, y = cell % D.cols, floor(cell / D.cols)
      list[#list + 1] = {'sign_display', trade .. ' ' .. k, {(x + .01) / D.cols, 1 - (y + .99) / D.rows, (x + .99) / D.cols, 1 - (y + .01) / D.rows}, 1.4}
      w[#w + 1] = 1.4 * D.aspect
    end
  end
  -- two rows: the lower at the eye, the upper over it
  local half = ceil(#list / 2)
  side:gallery(0, side.L, 6.2)
  for row = 0, 1 do
    local part = {}
    for k = row * half + 1, min(#list, (row + 1) * half) do part[#part + 1] = w[k] end
    local at, gap = M.spread(part, 1, side.L - 1, .2)
    if not at then return side.sink.fail('signs', gap) end
    local labels = {}
    for n = 1, #part do
      local e, z = list[row * half + n], row == 0 and .6 or 3.7
      side.sink.item(e[1], e[2], side)
      side:take(e[1], e[3], at[n], at[n] + part[n], z, z + e[4], .06)
      labels[n] = {e[2]:match('^(.-) %d+$') or e[2], at[n], at[n] + part[n], z - .42}
    end
    side:labels(labels, .32, .03, 'dark')
  end
  side:heading(show.title or 'Signs and shop windows', #list)
end

-- Posters: the wide ones on roadside boards, the tall ones on stands, and the shop lettering's faces
function S.posters(side, show)
  local G, T = M.libs.sign_lib, M.libs.type_lib
  local P = G and G.poster
  if not P then return end
  local n = #P.wide + #P.tall
  local w = {}
  for _ = 1, #P.wide do w[#w + 1] = 7.2 end
  for _ = 1, #P.tall do w[#w + 1] = 2.4 end
  local faces = keys(T and T.faces)
  local part = #faces > 0 and side.L * .8 or side.L
  local at, gap = M.spread(w, 0, part, .5)
  if not at then return side.sink.fail('posters', gap) end
  for k = 1, n do
    local wide = k <= #P.wide
    local uv = wide and P.wide[k] or P.tall[k - #P.wide]
    local s, width = at[k], w[k]
    local tall = wide and width / P.wideAspect or width / P.tallAspect
    local foot = wide and 2.2 or .8
    side.sink.item('sign_poster', (wide and 'wide ' or 'tall ') .. (wide and k or k - #P.wide), side)
    for _, x in ipairs({s + width * .2, s + width * .8}) do side:box('metal', nil, x - .08, x + .08, -.3, -.14, 0, foot + tall) end
    side:box('dark', nil, s - .1, s + width + .1, -.14, 0, foot - .1, foot + tall + .1)
    side:take('sign_poster', uv, s, s + width, foot, foot + tall, .02)
  end
  if #faces > 0 then
    -- a face of the shops' lettering a board
    local step = (side.L - part) / #faces
    for k, face in ipairs(faces) do
      local s = part + (k - .5) * step
      side.sink.item('type_' .. face, face, side)
      side:box('dark', nil, s - step * .46, s + step * .46, -.14, 0, .8, 3.6)
      side.sink.word(side, face, 'Aa', 1.5, s, .03, 1.6, step * .85)
      side:text(face, .4, s, .03, 1, step * .85)
    end
  end
  side:heading(show.title or 'Posters', n)
end

-- Murals on the blind ends of tall houses
function S.murals(side, show)
  local G, walls = M.libs.sign_lib, M.walls()
  local all = G and G.mural or {}
  local n0, n1 = floor(#all * (show.part - 1) / show.of), floor(#all * show.part / show.of)
  local w, tall = {}, {}
  for k = n0 + 1, n1 do
    local h = all[k].aspect > 1 and 10.5 or 13.5
    tall[#tall + 1], w[#w + 1] = h, h * all[k].aspect + 2
  end
  local at, gap = M.spread(w, 0, side.L, 3)
  if not at then return side.sink.fail('murals', gap) end
  for k = 1, #w do
    local p, wall = all[n0 + k], walls[(n0 + k * 9) % #walls + 1]
    local top = tall[k] + 4.6
    side.sink.item('sign_mural', p.subject .. ' ' .. (n0 + k), side)
    side:box(wall[1], wall[2], at[k], at[k] + w[k], -14, -4, 0, top)
    side:box('metal', nil, at[k] - .1, at[k] + w[k] + .1, -14.1, -3.9, top, top + .15)
    side:take('sign_mural', p.uv, at[k] + 1, at[k] + w[k] - 1, 3.2, 3.2 + tall[k], -3.94)
    side:board({M.label(p.subject)}, at[k] + w[k] / 2, -2, 6, .5)
  end
  side:heading(show.title or 'Murals', #w)
end

-- The planet's own 3D models: monuments and wells (pin_lib), the cars, the street things
M.CARS = {root = '/levels/e2r_world/art/', parked = {'sedan_white', 'sedan_black', 'sedan_silver', 'sedan_b_silver', 'sedan_b_grey', 'sedan_b_blue',
  'hatch_white', 'hatch_wine', 'hatch_grey', 'hatch_b_black', 'hatch_b_silver', 'hatch_b_beige', 'suv_white', 'suv_grey', 'suv_black',
  'suv_b_silver', 'suv_b_black', 'suv_b_green', 'van_white', 'van_silver', 'van_grey', 'van_b_grey', 'van_b_white', 'van_b_blue'}}
M.PEOPLE = {'man_a', 'woman_a', 'man_b', 'woman_b', 'man_c', 'woman_c', 'man_d', 'woman_d'}
M.STREET = {'bakery', 'coffee', 'flower_display', 'flowers', 'pharmacy', 'produce'}
function M.modelList(what)
  local out = {}
  if what == 'monuments' then
    local P = M.libs.pin_lib
    for _, name in ipairs(keys(P and P.shapes)) do
      local m = P.shapes[name]
      out[#out + 1] = {name = name, shape = m.shape, w = max(m.w or 2, m.d or 2), h = m.h or 2, foot = m.foot, lift = m.lift, footKind = m.footKind}
    end
  else
    for _, name in ipairs(M.CARS.parked) do
      out[#out + 1] = {name = 'car ' .. name:gsub('_', ' '), shape = M.CARS.root .. 'parked/car_' .. name .. '.dae', w = 4.8, h = 1.5, yaw = math.pi / 2}
    end
    for _, name in ipairs(M.PEOPLE) do
      out[#out + 1] = {name = 'person ' .. name:gsub('_', ' '), shape = M.CARS.root .. 'people/ped_' .. name .. '_stand.dae', w = 1.4, h = 1.8}
    end
    for _, name in ipairs(M.STREET) do
      out[#out + 1] = {name = name:gsub('_', ' '), shape = '/art/shapes/earthng/kyiv3d/' .. name .. '/' .. name .. '.dae', w = 2.6, h = 2,
        materials = '/art/shapes/earthng/kyiv3d/' .. name .. '/main.materials.json'}
    end
  end
  return out
end
function S.models(side, show)
  local list, w = M.modelList(show.of), {}
  for k, m in ipairs(list) do w[k] = max(2, m.w) + 1 end
  local at, gap = M.spread(w, 0, side.L, .8)
  if not at then return side.sink.fail('models ' .. tostring(show.of), gap) end
  for k, m in ipairs(list) do
    local s, out = at[k] + w[k] / 2, -4
    local base = .12
    side.sink.item(m.shape, m.name, side)
    side:box('pin_concrete', 3, at[k], at[k] + w[k], out - w[k] / 2, out + w[k] / 2, 0, base)
    if m.lift then
      -- a bust: its own pedestal
      local r = (m.foot or .6) / 2 + .06
      side:box('pin_concrete', 3, s - r, s + r, out - r, out + r, base, base + m.lift)
    end
    local p = side:at(s, out, base + (m.lift or 0))
    side.sink.model(m.shape, p[1], p[2], p[3], (side.face < 0 and 0 or math.pi) + (m.yaw or 0), 1, m.materials)
    side:board({M.label(m.name)}, s, out + w[k] / 2 + 1, min(5, w[k] + gap * .8), .34)
  end
  side:heading(show.title or 'Models', #list)
end

-- The trees, shrubs and herbs: every model of a species in a front row, its own small grove behind
function M.floraList()
  local F = M.libs.flora
  if not F then return {} end
  local out = {}
  for _, name in ipairs(keys(F.SPECIES)) do
    local models, own = F.models(name), {}
    for _, m in ipairs(models) do own[#own + 1] = m end
    if #own > 0 then out[#out + 1] = {name = name, models = own} end
  end
  return out
end
local function crown(h) return h > 14 and 11 or h > 7 and 7.5 or h > 3 and 4.5 or h > 1.2 and 2.6 or 1.6 end
function S.flora(side, show)
  local all = M.floraList()
  -- the species of this side: the rows cut where the widths are even
  local widths, total = {}, 0
  for k, e in ipairs(all) do
    local w = 1.5
    for _, m in ipairs(e.models) do w = w + crown(m.height) end
    widths[k], total = max(w, 4), total + max(w, 4)
  end
  local mine, w, sum = {}, {}, 0
  for k, e in ipairs(all) do
    local mid = sum + widths[k] / 2
    sum = sum + widths[k]
    if min(show.of, floor(mid / total * show.of) + 1) == show.part then mine[#mine + 1], w[#w + 1] = e, widths[k] end
  end
  if #mine == 0 then return end
  local at, gap = M.spread(w, 0, side.L, 0)
  if not at then return side.sink.fail('flora', gap) end
  local count = 0
  for k, e in ipairs(mine) do
    local s = at[k] + .75
    local tallest = 0
    for n, m in ipairs(e.models) do
      local c = crown(m.height)
      side.sink.item(m.shape, e.name .. ' ' .. n, side)
      count = count + 1
      local p = side:at(s + c / 2, -3 - c * .5, 0)
      side.sink.model(m.shape, p[1], p[2], p[3], n * 1.7, 1, m.materials)
      tallest = max(tallest, m.height)
      -- the grove: the same model again, larger and smaller, in two rows behind
      for r = 1, 2 do
        local q = side:at(s + c / 2 + ((r + n) % 2 - .5) * c * .5, -3 - c * (.5 + r), 0)
        side.sink.model(m.shape, q[1], q[2], q[3], n + r * 2.3, r == 1 and .85 or 1.1, m.materials)
      end
      s = s + c
    end
    side:board({M.label(e.name), string.format('%.1f m', tallest)}, at[k] + w[k] / 2, -.2, min(5, w[k] - .3), .34)
  end
  side:heading(show.title or 'Trees and herbs', count)
end

-- Every picture of the raw library, the kept and the passed over: small prints on long walls, in
-- the atlases of a zip of their own (earthng/expo_gallery.py).
-- gallery: {cell = the share of an atlas a print takes, inset = the rim of a cell left out, cols, rows, materials = the file that defines
-- the atlases' materials, classes = {{name, n}, ...}, runs = {{n, width by height}, ...}}: the runs
-- follow one another through the whole library in the classes' order.
M.PRINT = {size = 1.8, rows = 3, foot = .55, gap = .12}
function M.galleryTotal(g)
  local n = 0
  for _, c in ipairs(g and g.classes or {}) do n = n + c[2] end
  return n
end
-- walks a list of {.., n} by a number that only grows
local function cursor(list, field)
  local at, first = 1, 0
  return function(n)
    while list[at + 1] and n >= first + list[at][field] do first, at = first + list[at][field], at + 1 end
    return list[at], first
  end
end
function S.gallery(side, show)
  local g = side.sink.gallery
  local total = M.galleryTotal(g)
  if total == 0 then return end
  local P = M.PRINT
  local cols = ceil(total / show.of / P.rows)
  local pitch = (side.L - 1) / cols
  local size = min(P.size, pitch - .06)
  local per, a = g.cols * g.rows, (show.part - 1) * cols * P.rows
  local n = min(total, a + cols * P.rows) - a
  if n <= 0 then return end
  if size < 1.2 then return side.sink.fail('gallery', 1.2 - size) end
  side:gallery(0, side.L, P.foot + P.rows * (size + P.gap) + .9, 32)
  local there = side.sink.has(g.materials)
  if not there then
    side:text('earthng_gallery.zip is not installed', 1, side.L / 2, .04, 3, 60, 'dark')
  end
  local class, run, inset = cursor(g.classes, 2), cursor(g.runs, 1), g.inset or .012
  local every = max(1, floor(30 / pitch))
  for k = 0, n - 1 do
    local at = a + k
    local C, first = class(at)
    local R = run(at)
    local col, row = floor(k / P.rows), P.rows - 1 - k % P.rows
    local s, z = .5 + (col + .5) * pitch, P.foot + row * (size + P.gap)
    local cell = at % per
    local x, y = cell % g.cols, floor(cell / g.cols)
    local w, h = size * min(1, R[2]), size / max(1, R[2])
    local kind = 'gallery_' .. floor(at / per)
    side.sink.item(kind, at, side)
    if there then
      -- (the atlas lies in its file as a picture does: v from its top)
      side:take(kind, {(x + inset) * g.cell, (y + 1 - inset) * g.cell, (x + 1 - inset) * g.cell, (y + inset) * g.cell},
        s - w / 2, s + w / 2, z + (size - h) / 2, z + (size + h) / 2, .04)
    end
    -- a class begins: its name over its first pictures, and again every thirty metres
    if k % P.rows == 0 and (at - first < P.rows or col % every == 0) then
      side:text(string.format('%s  %d', C[1], C[2]), .5, s + 3, .04, P.foot + P.rows * (size + P.gap) + .15, 9, 'dark')
    end
  end
  side:heading(show.title or 'The whole library', n)
end

-- The regions whose shop fronts have no street here: the island's plan is the polygon's pack
-- (proving_expo.HALLS), made before Britain had an atlas of fronts. They hang in the gallery.
M.NO_STREET = {brit = true}
-- How many of each class stand here: {{what, n}, ...}, the entrance's board
function M.census(gallery)
  local out = {}
  local function add(what, n) if n and n > 0 then out[#out + 1] = {what, n} end end
  local n, night = 0, 0
  for _, look in ipairs(firsts(M.libs.facade_lib and M.libs.facade_lib.atlases)) do
    for _, t in ipairs((M.facadeTakes(look))) do n = n + 1; if t.lit then night = night + 1 end end
  end
  add('Windows, doors, balconies, fittings', n)
  add('Windows lit at night', night)
  n = 0
  local shops = M.libs.shop_lib and M.libs.shop_lib.regions
  for _, look in ipairs(firsts(shops)) do
    if not M.NO_STREET[look] then for _, list in pairs(shops[look].fronts) do n = n + #list end end
  end
  add('Shop fronts', n)
  add('Walls', #M.walls())
  add('Roofs', #M.roofs())
  local F = M.libs.fence_lib
  n = 0
  for _, K in pairs(F and F.kinds or {}) do n = n + max(1, #(K.cells or {})) end
  add('Fence panels', n)
  n = 0
  for _, list in pairs(F and F.gates or {}) do n = n + #list end
  add('Gates and garage doors', n)
  n = 0
  for _, e in ipairs(M.plantList()) do n = n + #e.p end
  add('Garden plants', n)
  add('Pavings', #keys(M.libs.paving_lib and M.libs.paving_lib.metres))
  local B = M.libs.bits_lib
  n = 0
  if B then
    n = #B.sheets
    for _, set in ipairs(B.sets or {}) do if set.kind ~= B.kind then n = n + #(set.sheets or {}) end end
    for _, list in pairs(B.marks or {}) do n = n + #list end
    for name, list in pairs(B.covers or {}) do if name ~= 'east' then n = n + #list end end
  end
  add('Leaves, litter, cracks, covers', n)
  local G = M.libs.sign_lib
  n = 0
  if G then
    for _, L in pairs(G.body) do if type(L) == 'table' then n = n + #L end end
    for _, L in pairs(G.display.trades) do n = n + #L end
    n = n + #G.poster.wide + #G.poster.tall
    add('Signs, displays, posters', n)
    add('Murals', #G.mural)
  end
  n = 0
  for _, e in ipairs(M.floraList()) do n = n + #e.models end
  add('Trees, shrubs, herbs', n)
  add('3D models', #M.modelList('monuments') + #M.modelList('cars'))
  add('All pictures of the library', M.galleryTotal(gallery))
  return out
end
-- The entrance: a wall with the exhibition's name and what stands in it
function S.entrance(side, show)
  local list = M.census(side.sink.gallery)
  local wide, size = 26, .62
  local s, top = side.L / 2, 2.4 + (#list + 3) * size * 1.4
  side:box('metal', nil, s - wide / 2 - .3, s + wide / 2 + .3, -1.2, -.4, 0, 1.2)
  side:box('hw_l_plaster_scratch_white', 3, s - wide / 2, s + wide / 2, -1, -.5, 1.2, top + .6)   -- (it faces away from the sun)
  side:box('blue', nil, s - wide / 2, s + wide / 2, -1.05, -.45, top + .9, top + 1.2)
  side:box('yellow', nil, s - wide / 2, s + wide / 2, -1.05, -.45, top + .6, top + .9)
  side:text('EarthNG asset library', 1.3, s, -.48, top - 1.1, wide - 2, 'dark')
  for k, e in ipairs(list) do
    local z = top - 1.6 - k * size * 1.4
    -- the number, then the name: read together from any side
    local name, n = e[1], tostring(e[2])
    side:text(n, size, s - wide / 2 + 4.6 - #n * size * M.TEXT.aspect / 2, -.48, z, nil, 'dark')
    side:text(name, size, s - wide / 2 + 5.6 + #name * size * M.TEXT.aspect / 2, -.48, z, nil, 'dark')
  end
  side.sink.show(side, show.title or 'Entrance', nil)
end

-- --- the tile -----------------------------------------------------------------------------------
-- Draws a tile's hall into a sink: quad(kind, a, b, c, d or nil, solid), model(shape, x, y, z, yaw,
-- scale, materials), glyphs(text), cell(colour), word(side, face, text, size, s, out,
-- z, room, ink) -> drawn, has(file),
-- and what a test counts: item(kind, name), show(side, title, count), fail(what, metres short).
function M.draw(spec, sink, pause)
  sink.gallery = spec.gallery
  for _, hall in ipairs(spec.halls) do
    for n, street in ipairs(hall.streets) do
      for _, e in ipairs({{street.north, -1}, {street.south, 1}}) do
        local show = e[1]
        local make = type(show) == 'table' and S[show.kind]
        if make then make(M.side(sink, spec, spec.streets[n], e[2]), show) end
        if pause then pause() end
      end
    end
  end
end

return M
