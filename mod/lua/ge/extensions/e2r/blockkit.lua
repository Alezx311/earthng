-- The feet of blocks of flats and what hangs on them: which pieces of the kit made in Blender
-- (earthng/housekit/fronts.py, frontkit_lib.lua) stand along a wall that kit.lua draws, and where.
-- Entrances with their steps, canopies and benches at the stairs; on a street shops, flats turned
-- offices, tables before a cafe; what is left of the foot gets what a wall gathers: meters, bicycles,
-- a parcel locker, tubs. The map's own shops and doors come first; where it knows nothing the wall
-- is filled by the kind of its street, the building's build and the part of the world.
--
-- A piece stands against the wall as it is: kit.lua only leaves out the ground floor's windows and
-- doors behind it. Everything here is told by numbers and callbacks, so a test needs no tile.
local M = {}
local floor, max, min, abs = math.floor, math.max, math.min, math.abs

local lib
do
  local ok, found = pcall(require, 'ge/extensions/e2r/frontkit_lib')
  lib = ok and type(found) == 'table' and found.ent and found or nil
end
M.lib = lib

-- the part of the kit a block of countries takes its doors and shops from
M.regions = {postsoviet = 'eeu', central = 'ceu', western = 'ceu', nordic = 'ceu', british = 'brit', mediterranean = 'med',
  ['north-america'] = 'usa', oceania = 'usa', latin = 'med', ['east-asia'] = 'gen', ['south-asia'] = 'gen', ['southeast-asia'] = 'gen',
  ['middle-east'] = 'gen', africa = 'gen'}
function M.region(block) return M.regions[block or ''] or 'gen' end

M.RULE = {
  drop = .95,          -- m the ground may fall along a piece (its base goes down 1.3)
  level = .22,         -- m along a cafe's tables
  gap = .3,            -- m between neighbours
  kerb = .35,          -- m from a piece to a road
  walk = 1.1,          -- m to pass between a cafe's tables and the road
  tables = 1.15,       -- m from the wall to where its tables begin: the way to the door
  balconies = 4200,    -- copies a tile
  props = 52,          -- % of the free bays that get something at their foot
}
-- how many walls of a hundred on such a street hold shops the map says nothing of
M.TRADE = {trunk = 70, primary = 88, secondary = 88, tertiary = 72, pedestrian = 95, unclassified = 48, residential = 36, road = 40}
-- ... by region: a street of terraces or brownstones is homes
M.STREET = {brit = {residential = 12, unclassified = 25}, usa = {residential = 14, unclassified = 30}, ceu = {residential = 30}, gen = {residential = 60, unclassified = 70}}
-- ... and by the building's build: the share of such a wall its shops take
M.FILL = {panel = 52, brick = 55, stalin = 82, oldtown = 86, modern = 74, low = 50, british = 80, american = 80, euro = 80, med = 82}
-- houses that keep no shops of their own unless the map has them
M.PLAIN = {school = true, kindergarten = true, hospital = true, university = true, college = true, public = true, civic = true, government = true, dormitory = true,
  convent = true, monastery = true, presbytery = true, theatre = true, philharmonic = true, museum = true, library = true,
  barracks = true, military = true, townhall = true}
-- trades no street gets by guess: a bank, a post office and a hall of a supermarket are places people look for
M.MAPPED = {bank = true, post = true, supermarket = true, furniture = true, jewellery = true, toys = true, dentist = false}
M.TABLES = {cafe = 100, restaurant = 90, bakery = 45}

local function deal(h, a, b)
  return floor((h % 1000003) * 7919 + a * 104729 + (b or 0) * 1299709 + floor(h / 1000003) * 31) % 1000003
end
M.deal = deal

-- What a shop with no name of its own has on its board: the word for what it sells, in the language
-- of the place. A language without a line leaves the board to its pictogram.
M.words = {
  uk = {cafe = 'Кава', restaurant = 'Ресторан', bakery = 'Пекарня', grocery = 'Продукти', supermarket = 'Супермаркет', pharmacy = 'Аптека', chemist = 'Побутова хімія',
    flowers = 'Квіти', hairdresser = 'Перукарня', clothes = 'Одяг', shoes = 'Взуття', electronics = 'Електроніка', hardware = 'Будматеріали', alcohol = 'Вино',
    optician = 'Оптика', pet = 'Зоотовари', books = 'Книги', furniture = 'Меблі', jewellery = 'Прикраси', toys = 'Іграшки', post = 'Пошта', greengrocer = 'Овочі та фрукти',
    butcher = "М'ясо", bank = 'Банк', dentist = 'Стоматологія', beauty = 'Манікюр', office = 'Нотаріус'},
  en = {cafe = 'Coffee', restaurant = 'Restaurant', bakery = 'Bakery', grocery = 'Groceries', supermarket = 'Supermarket', pharmacy = 'Pharmacy', chemist = 'Chemist',
    flowers = 'Flowers', hairdresser = 'Hairdresser', clothes = 'Clothing', shoes = 'Shoes', electronics = 'Electronics', hardware = 'Hardware', alcohol = 'Wine & Spirits',
    optician = 'Optician', pet = 'Pet Supplies', books = 'Books', furniture = 'Furniture', jewellery = 'Jewellery', toys = 'Toys', post = 'Post', greengrocer = 'Fruit & Veg',
    butcher = 'Butcher', bank = 'Bank', dentist = 'Dentist', beauty = 'Nails', office = 'Offices'},
  pl = {cafe = 'Kawiarnia', restaurant = 'Restauracja', bakery = 'Piekarnia', grocery = 'Sklep spożywczy', supermarket = 'Supermarket', pharmacy = 'Apteka', chemist = 'Drogeria',
    flowers = 'Kwiaciarnia', hairdresser = 'Fryzjer', clothes = 'Odzież', shoes = 'Obuwie', electronics = 'Elektronika', hardware = 'Artykuły metalowe', alcohol = 'Wina',
    optician = 'Optyk', pet = 'Zoologiczny', books = 'Księgarnia', furniture = 'Meble', jewellery = 'Jubiler', toys = 'Zabawki', post = 'Poczta', greengrocer = 'Warzywa i owoce',
    butcher = 'Mięso i wędliny', bank = 'Bank', dentist = 'Dentysta', beauty = 'Paznokcie', office = 'Notariusz'},
  de = {cafe = 'Café', restaurant = 'Restaurant', bakery = 'Bäckerei', grocery = 'Lebensmittel', supermarket = 'Supermarkt', pharmacy = 'Apotheke', chemist = 'Drogerie',
    flowers = 'Blumen', hairdresser = 'Friseur', clothes = 'Mode', shoes = 'Schuhe', electronics = 'Elektronik', hardware = 'Eisenwaren', alcohol = 'Weine',
    optician = 'Optik', pet = 'Tierbedarf', books = 'Bücher', furniture = 'Möbel', jewellery = 'Schmuck', toys = 'Spielwaren', post = 'Post', greengrocer = 'Obst & Gemüse',
    butcher = 'Metzgerei', bank = 'Bank', dentist = 'Zahnarzt', beauty = 'Nagelstudio', office = 'Kanzlei'},
  fr = {cafe = 'Café', restaurant = 'Restaurant', bakery = 'Boulangerie', grocery = 'Alimentation', supermarket = 'Supermarché', pharmacy = 'Pharmacie', chemist = 'Droguerie',
    flowers = 'Fleuriste', hairdresser = 'Coiffeur', clothes = 'Vêtements', shoes = 'Chaussures', electronics = 'Électronique', hardware = 'Quincaillerie', alcohol = 'Vins',
    optician = 'Opticien', pet = 'Animalerie', books = 'Librairie', furniture = 'Meubles', jewellery = 'Bijouterie', toys = 'Jouets', post = 'Poste', greengrocer = 'Fruits et légumes',
    butcher = 'Boucherie', bank = 'Banque', dentist = 'Dentiste', beauty = 'Institut de beauté', office = 'Notaire'},
  es = {cafe = 'Cafetería', restaurant = 'Restaurante', bakery = 'Panadería', grocery = 'Alimentación', supermarket = 'Supermercado', pharmacy = 'Farmacia', chemist = 'Droguería',
    flowers = 'Floristería', hairdresser = 'Peluquería', clothes = 'Moda', shoes = 'Zapatería', electronics = 'Electrónica', hardware = 'Ferretería', alcohol = 'Vinos',
    optician = 'Óptica', pet = 'Mascotas', books = 'Librería', furniture = 'Muebles', jewellery = 'Joyería', toys = 'Juguetes', post = 'Correos', greengrocer = 'Frutería',
    butcher = 'Carnicería', bank = 'Banco', dentist = 'Clínica dental', beauty = 'Uñas', office = 'Notaría'},
  pt = {cafe = 'Café', restaurant = 'Restaurante', bakery = 'Padaria', grocery = 'Mercearia', supermarket = 'Supermercado', pharmacy = 'Farmácia', chemist = 'Drogaria',
    flowers = 'Flores', hairdresser = 'Cabeleireiro', clothes = 'Roupa', shoes = 'Sapataria', electronics = 'Eletrónica', hardware = 'Ferragens', alcohol = 'Vinhos',
    optician = 'Ótica', pet = 'Animais', books = 'Livraria', furniture = 'Móveis', jewellery = 'Joalharia', toys = 'Brinquedos', post = 'Correios', greengrocer = 'Frutaria',
    butcher = 'Talho', bank = 'Banco', dentist = 'Dentista', beauty = 'Manicure', office = 'Notário'},
  it = {cafe = 'Bar Caffè', restaurant = 'Ristorante', bakery = 'Panificio', grocery = 'Alimentari', supermarket = 'Supermercato', pharmacy = 'Farmacia', chemist = 'Profumeria',
    flowers = 'Fiori', hairdresser = 'Parrucchiere', clothes = 'Abbigliamento', shoes = 'Calzature', electronics = 'Elettronica', hardware = 'Ferramenta', alcohol = 'Enoteca',
    optician = 'Ottica', pet = 'Animali', books = 'Libreria', furniture = 'Arredamento', jewellery = 'Gioielleria', toys = 'Giocattoli', post = 'Poste', greengrocer = 'Frutta e verdura',
    butcher = 'Macelleria', bank = 'Banca', dentist = 'Dentista', beauty = 'Estetica', office = 'Notaio'},
  ro = {cafe = 'Cafenea', restaurant = 'Restaurant', bakery = 'Brutărie', grocery = 'Alimentară', supermarket = 'Supermarket', pharmacy = 'Farmacie', chemist = 'Drogherie',
    flowers = 'Florărie', hairdresser = 'Frizerie', clothes = 'Haine', shoes = 'Încălțăminte', electronics = 'Electronice', hardware = 'Fierărie', alcohol = 'Vinuri',
    optician = 'Optică', pet = 'Pet shop', books = 'Librărie', greengrocer = 'Legume și fructe', butcher = 'Măcelărie', dentist = 'Stomatologie', beauty = 'Manichiură', office = 'Notar'},
  cs = {cafe = 'Kavárna', restaurant = 'Restaurace', bakery = 'Pekařství', grocery = 'Potraviny', supermarket = 'Supermarket', pharmacy = 'Lékárna', chemist = 'Drogerie',
    flowers = 'Květiny', hairdresser = 'Kadeřnictví', clothes = 'Oděvy', shoes = 'Obuv', electronics = 'Elektro', hardware = 'Železářství', alcohol = 'Víno',
    optician = 'Optika', pet = 'Chovatelské potřeby', books = 'Knihy', greengrocer = 'Ovoce a zelenina', butcher = 'Řeznictví', dentist = 'Zubní ordinace', beauty = 'Manikúra', office = 'Notář'},
  hu = {cafe = 'Kávézó', restaurant = 'Étterem', bakery = 'Pékség', grocery = 'Élelmiszer', pharmacy = 'Gyógyszertár', chemist = 'Drogéria', flowers = 'Virág', hairdresser = 'Fodrászat',
    clothes = 'Ruházat', shoes = 'Cipő', electronics = 'Elektronika', hardware = 'Vasbolt', alcohol = 'Borok', optician = 'Optika', pet = 'Állateledel', books = 'Könyvek',
    greengrocer = 'Zöldség-gyümölcs', butcher = 'Hentes', dentist = 'Fogászat', beauty = 'Manikűr', office = 'Közjegyző'},
  nl = {cafe = 'Koffie', restaurant = 'Restaurant', bakery = 'Bakkerij', grocery = 'Levensmiddelen', pharmacy = 'Apotheek', chemist = 'Drogist', flowers = 'Bloemen', hairdresser = 'Kapper',
    clothes = 'Kleding', shoes = 'Schoenen', electronics = 'Elektronica', hardware = 'IJzerwaren', alcohol = 'Wijn', optician = 'Opticien', pet = 'Dierenwinkel', books = 'Boekhandel',
    greengrocer = 'Groente en fruit', butcher = 'Slagerij', dentist = 'Tandarts', beauty = 'Nagelstudio', office = 'Notaris'},
  tr = {cafe = 'Kahve', restaurant = 'Lokanta', bakery = 'Fırın', grocery = 'Bakkal', pharmacy = 'Eczane', flowers = 'Çiçekçi', hairdresser = 'Kuaför', clothes = 'Giyim', shoes = 'Ayakkabı',
    electronics = 'Elektronik', hardware = 'Hırdavat', optician = 'Optik', pet = 'Petshop', books = 'Kitabevi', greengrocer = 'Manav', butcher = 'Kasap', dentist = 'Diş Hekimi', beauty = 'Güzellik Salonu', office = 'Noter'},
}
local LANG = {uk = 'ukraine kyiv', pl = 'poland', de = 'germany austria switzerland liechtenstein', es = 'spain mexico argentina chile colombia peru uruguay paraguay bolivia ecuador venezuela cuba guatemala honduras nicaragua panama',
  pt = 'portugal brazil', it = 'italy', ro = 'romania moldova', cs = 'czech czech-republic', hu = 'hungary', nl = 'netherlands', tr = 'turkey',
  fr = 'france monaco alsace aquitaine auvergne basse-normandie bourgogne bretagne centre champagne-ardenne corse franche-comte haute-normandie ile-de-france languedoc-roussillon limousin lorraine midi-pyrenees nord-pas-de-calais pays-de-la-loire picardie poitou-charentes provence provence-alpes-cote-d-azur rhone-alpes'}
local byCountry = {}
for lang, ids in pairs(LANG) do for id in ids:gmatch('%S+') do byCountry[id] = lang end end
function M.lang(country, block)
  local id = tostring(country or '')
  return byCountry[id] or byCountry[id:match('^[^-]+') or ''] or (block == 'british' or block == 'north-america' or block == 'oceania') and 'en' or nil
end
function M.word(trade, country, block)
  local words = M.words[M.lang(country, block) or '']
  return words and words[trade] or nil
end

-- The rows of a group in a region, sorted by nothing but their file's order.
local function rowsOf(group, region)
  local t = lib and lib[group]
  return t and (t[region] or t.gen or t.all) or {}
end
M.rowsOf = rowsOf

local function top(row) return row.sign and row.sign[4] + .12 or row.h end

-- A shop's front of a trade no wider than `room`, or nil: the widest there is for it.
function M.front(region, trade, room)
  local best
  for _, row in ipairs(rowsOf('shop', region)) do
    if row.t == trade and row.x1 - row.x0 <= room and (not best or row.w > best.w) then best = row end
  end
  return best
end

-- One wall. c:
--   h the building's number, along: the wall's own offset on the outline (its share of the dice)
--   style (kit.lua's name), use (building=), region, floors, fh, base, z0 (the ground floor's level)
--   length, nb, cols (letters of the bays, changed here where the map has a door), bw, margin
--   entry: the stairs open on this wall; street: the class of the road before it, or nil
--   mapped: {s, ...} doors the map has on this wall; known: it has some of this building's
--   taken: {{s0, s1}, ...} stretches already given (the map's shops)
--   ground(s, out): the height there; clear(s0, s1, out): no road and no wall that near
--   limit(i): how high the wall is free over bay i; over(i): how high a doorway may go there, the window
--   over it left out (`high` of the result); used: {trade = true} not to be told again
-- Returns {list = {{row, group, s, out, z, trade, no}, ...}, covered = {[bay] = true}, doors = {s, ...},
-- stairs = {[bay] = true}: where a way in belongs, for kit.lua's own door where no piece had room}.
function M.wall(c)
  local R, out = M.RULE, {list = {}, covered = {}, high = {}, doors = {}, stairs = {}}
  local taken = {}
  for _, t in ipairs(c.taken or {}) do taken[#taken + 1] = {t[1] - .1, t[2] + .1} end
  local along = floor((c.along or 0) * 2 + .5)
  local function rnd(a, b) return deal(c.h, a * 131 + along, b) end
  local function bay(s) return max(1, min(c.nb, floor((s - c.margin) / c.bw) + 1)) end
  local function middle(i) return c.margin + (i - .5) * c.bw end
  local function free(s0, s1)
    for _, t in ipairs(taken) do if s0 < t[2] and s1 > t[1] then return false end end
    return true
  end
  local function cover(s0, s1)
    for i = bay(s0), bay(s1) do
      local m = middle(i)
      if m + .85 > s0 and m - .85 < s1 then out.covered[i] = true end
    end
  end
  for _, t in ipairs(taken) do cover(t[1], t[2]) end
  -- the ground under a piece: its highest, or nil where it falls too far
  local function stand(row, s, off, most)
    local hi, lo = -math.huge, math.huge
    local n = max(2, floor((row.x1 - row.x0) / 1.5) + 1)
    for k = 0, n do
      for _, o in ipairs({.25, max(.5, row.o * .7)}) do
        local z = c.ground(s + row.x0 + (row.x1 - row.x0) * k / n, off + o)
        if z then hi, lo = max(hi, z), min(lo, z) end
      end
    end
    if hi < lo or hi - lo > (most or R.drop) then return nil end
    return hi
  end
  local function put(row, group, s, o)
    o = o or {}
    local s0, s1, off = s + row.x0, s + row.x1, o.off or 0
    if s - row.w / 2 < .05 or s + row.w / 2 > c.length - .05 or s0 < -.6 or s1 > c.length + .6 then return nil end
    if not o.over and not free(s0 + .04, s1 - .04) then return nil end
    local z, tall = stand(row, s, off, o.level), nil
    if not z then return nil end
    if not o.low then
      local h = z + top(row)
      local i0, i1 = bay(s - row.w / 2 + .1), bay(s + row.w / 2 - .1)
      for i = i0, i1 do
        if h > c.limit(i) and not (o.tall and c.over and h <= c.over(i)) then return nil end
      end
      if o.tall then tall = {i0, i1, h} end
    end
    if not c.clear(max(0, s0), min(c.length, s1), off + row.o + (o.pad or R.kerb)) then return nil end
    for i = tall and tall[1] or 1, tall and tall[2] or 0 do out.high[i] = tall[3] end
    local item = {row = row, group = group, s = s, out = off, z = z, trade = o.trade, no = o.no}
    out.list[#out.list + 1] = item
    if not o.over then taken[#taken + 1] = {s0 - R.gap / 2, s1 + R.gap / 2} end
    if not o.keep then cover(s - row.w / 2, s + row.w / 2) end
    return item
  end

  -- 1. the ways in: where the map has them, else at the stairs
  local stairs = out.stairs
  if #(c.mapped or {}) > 0 then
    for _, s in ipairs(c.mapped) do
      local i = bay(s)
      if not stairs[i] then stairs[i] = true; c.cols[i] = 'S' end
    end
  elseif c.entry and not c.known then
    for i = 1, c.nb do if c.cols[i] == 'S' then stairs[i] = true end end
  end
  local list, flats = {}, {}
  for _, row in ipairs(rowsOf('ent', c.region)) do
    if row.s[c.style] then local t = row.flat and flats or list; t[#t + 1] = row end
  end
  if #list == 0 then for _, row in ipairs(rowsOf('ent', c.region)) do local t = row.flat and flats or list; t[#t + 1] = row end end
  local first, count = deal(c.h, 41, c.region == 'eeu' and 7 or 3), 0
  -- a wide entrance in the first or the last bay stands a step in from the wall's end
  local function inside(row, s)
    local half = row.w / 2 + .06
    return c.length > half * 2 and max(half, min(c.length - half, s)) or s
  end
  for i = 1, c.nb do
    if stairs[i] then
      count = count + 1
      local s, done = middle(i), nil
      -- one build of door for all the stairs of a house: the next one only where it has no room
      -- (tall: where the house stands in a slope, or its floors are low, a doorway may take the place of
      -- the window over it rather than not be there)
      for round = 1, 2 do
        local tall = round == 2
        for k = 0, done and -1 or #list - 1 do
          local row = list[(first + k) % #list + 1]
          done = put(row, 'ent', inside(row, s), {no = count, tall = tall})
          if done then break end
        end
        for k = 0, done and -1 or #flats - 1 do
          local row = flats[(first + k) % #flats + 1]
          done = put(row, 'ent', inside(row, s), {no = count, pad = .1, tall = tall})
          if done then break end
        end
      end
      if done then out.doors[#out.doors + 1] = done.s end
    end
  end

  -- 2. the street: shops and offices nobody mapped
  local class = c.street
  if class and c.shops ~= false and not M.PLAIN[c.use or ''] and c.length >= 6 then
    local by = M.STREET[c.region]
    local share = by and by[class] or M.TRADE[class] or 20
    if c.floors <= 2 then share = share * .55 end
    if c.style == 'oldtown' or c.style == 'stalin' then share = share + (class == 'residential' and 24 or 8) end
    if c.use == 'commercial' or c.use == 'retail' then share = 100 end
    if deal(c.h, 61, along % 7) % 100 < share then
      local fill, used = M.FILL[c.style] or 60, c.used or {}
      local annex = rowsOf('annex', c.region)
      local homely = lib.annex and lib.annex[c.region] and (c.style == 'panel' or c.style == 'brick' or c.style == 'low')
      local total, trades = 0, {}
      for _, row in ipairs(rowsOf('shop', c.region)) do
        if not M.MAPPED[row.t] and (row.p or 0) > 0 and not trades[row.t] then
          trades[row.t] = true; trades[#trades + 1] = {row.t, row.p}; total = total + row.p
        end
      end
      local s, n, tries = .3 + rnd(3) % 100 / 60, 0, 0
      while s < c.length - 3.4 and tries < 60 do
        n, tries = n + 1, tries + 1
        local item
        if rnd(5, n) % 100 < fill then
          local room = c.length - .1 - s
          if homely and rnd(7, n) % 100 < 45 then
            local row = annex[rnd(11, n) % #annex + 1]
            if not used['annex_' .. row.t] and row.x1 - row.x0 <= room then item = put(row, 'annex', s - row.x0, {trade = row.t}) end
          end
          for k = 1, item and 0 or 5 do
            local at, trade = rnd(13 + k, n) % total, nil
            for _, t in ipairs(trades) do
              if at < t[2] then trade = t[1]; break end
              at = at - t[2]
            end
            if trade and not used[trade] then
              -- (one front in three takes the narrow one of its trade)
              local row = M.front(c.region, trade, rnd(29, n) % 3 == 0 and min(room, 4.6) or room)
              if row then item = put(row, 'shop', s - row.x0, {trade = trade}) end
              if item then break end
            end
          end
        end
        if item then
          used[item.group == 'annex' and 'annex_' .. item.trade or item.trade] = true
          s = item.s + item.row.x1 + (fill >= 74 and .25 or .6 + rnd(17, n) % 240 / 100)
        else
          s = s + 1.4 + rnd(19, n) % 160 / 100
        end
      end
    end
  end

  -- 3. tables before the places that serve
  M.tables(c, out, put, rnd)

  -- 4. what the rest of the foot gathers
  if c.props ~= false then
    local foot = {}
    for _, row in ipairs(rowsOf('foot', 'all')) do foot[row.t] = foot[row.t] or {}; table.insert(foot[row.t], row) end
    local pier = c.bw - 1.5                              -- wall between two windows
    local yard = c.entry or not class
    local kinds = yard and {'cabinets', 'bench', 'bikes', 'hedge', 'tubs', 'cellar', 'grille', 'hedge', 'bikes', 'fans', 'mail'}
      or {'tubs', 'bikes', 'poster', 'fans', 'hedge', 'locker', 'grille', 'vending', 'tubs', 'atm', 'poster'}
    -- at the windows a thing stands under the sill; the taller ones go to a pier, the widest take a bay
    local LOW, BAY = {bench = true, bikes = true, hedge = true, tubs = true, grille = true}, {cellar = true, locker = true, vending = true}
    local once = {cellar = 1, locker = 1, vending = 1, atm = 1, mail = 1, cabinets = 2, fans = 2}
    for i = 1, c.nb do
      if not out.covered[i] and rnd(71, i) % 100 < R.props then
        for k = 0, 2 do
          local what = kinds[(rnd(73, i) + k * 5) % #kinds + 1]
          local rows = foot[what]
          if rows and (once[what] or 9) > 0 then
            local row = rows[rnd(79, i) % #rows + 1]
            local s, done = middle(i), nil
            if LOW[what] then done = put(row, 'foot', s, {keep = true, low = true})
            elseif BAY[what] then
              if c.nb >= 5 then done = put(row, 'foot', s) end
            elseif row.w <= pier + .2 and i < c.nb then done = put(row, 'foot', s + c.bw / 2, {keep = true}) end
            if done then once[what] = (once[what] or 9) - 1; break end
          end
        end
      end
    end
  end
  return out
end

-- A cafe's tables beyond the way to its door, where the footpath is wide enough to walk past them.
function M.tables(c, out, put, rnd)
  local rows = rowsOf('terrace', 'all')
  if #rows == 0 then return end
  for n = 1, #out.list do
    local item = out.list[n]
    local share = item.group == 'shop' and M.TABLES[item.trade or '']
    if share and rnd(83, n) % 100 < share then
      local first = rnd(89, n)
      for k = 0, #rows - 1 do
        local row = rows[(first + k) % #rows + 1]
        local s0, s1, room = item.s + row.x0, item.s + row.x1, row.w <= item.row.w + 1.2
        for m, other in ipairs(out.list) do
          if m ~= n and s0 < other.s + other.row.x1 + .3 and s1 > other.s + other.row.x0 - .3 then room = false end
        end
        for _, t in ipairs(c.taken or {}) do if s0 < t[2] and s1 > t[1] then room = false end end
        if room and put(row, 'terrace', item.s, {off = M.RULE.tables, over = true, keep = true, low = true, level = M.RULE.level, pad = M.RULE.walk}) then break end
      end
    end
  end
end

-- The front of a shop the map has, on its wall: c as for M.wall (h, region, length, ground, clear), and
-- trade, want (m along the wall), taken, high (how far up the wall is free). Returns an item or nil.
function M.shop(c)
  if not lib then return nil end
  local best, at
  table.sort(c.taken, function(p, q) return p[1] < q[1] end)
  local function gap(lo, hi)
    local row = M.front(c.region, c.trade, hi - lo - .2)
    if not row then return end
    local s = max(lo + .1 - row.x0, min(hi - .1 - row.x1, c.want))
    local off = abs(s - c.want)
    if not at or off < at then best, at = {row = row, group = 'shop', s = s, out = 0, trade = c.trade}, off end
  end
  local from = 0
  for _, t in ipairs(c.taken) do
    if t[1] > from then gap(from, t[1]) end
    from = max(from, t[2])
  end
  if c.length > from then gap(from, c.length) end
  if not best then return nil end
  local row, hi, lo = best.row, -math.huge, math.huge
  for k = 0, 4 do
    for _, o in ipairs({.25, 1.1}) do
      local z = c.ground(best.s + row.x0 + (row.x1 - row.x0) * k / 4, o)
      if z then hi, lo = max(hi, z), min(lo, z) end
    end
  end
  if hi < lo or hi - lo > M.RULE.drop or hi + top(row) > c.high then return nil end
  if not c.clear(max(0, best.s + row.x0), min(c.length, best.s + row.x1), 1.2) then return nil end
  best.z = hi
  return best
end

-- The balcony of one flat, or nil where the kit has none for the build: glazed a share of them, a new
-- block's all alike, an old one's each its own.
M.HANG = {panel = 'panel', brick = 'brick', low = 'brick', stalin = 'stalin', oldtown = 'stalin', modern = 'modern', euro = 'euro', med = 'med'}
M.ALIKE = {stalin = true, oldtown = true, modern = true, euro = true}
function M.balcony(style, h, bay, k, glazed)
  local rows = lib and lib.bal and lib.bal[M.HANG[style] or '']
  if not rows then return nil end
  local alike = M.ALIKE[style]
  local dice = alike and deal(h, 97) or deal(h, 97 + bay, k)
  local want = (alike and deal(h, 101) or deal(h, 101 + bay, k)) % 100 < (glazed or .5) * 100 and 'glazed' or 'open'
  local list = {}
  for _, row in ipairs(rows) do if row.t == want then list[#list + 1] = row end end
  if #list == 0 then list = rows end
  return list[dice % #list + 1]
end

function M.file(row) return lib.dir .. row.n .. '.cdae' end

-- The shapes a place can meet (world.lua warms them at the landing): its own doors, the shops every
-- street has, and what stands and hangs everywhere.
function M.shapes(block)
  local out, region = {}, M.region(block)
  if not lib then return out end
  local function all(rows, ok) for _, row in ipairs(rows or {}) do if not ok or ok(row) then out[#out + 1] = M.file(row) end end end
  all(rowsOf('ent', region))
  all(rowsOf('shop', region), function(row) return (row.p or 0) >= 3 end)
  all(lib.annex and lib.annex[region])
  all(rowsOf('terrace', 'all'))
  all(rowsOf('foot', 'all'))
  local hang = {postsoviet = 'panel brick stalin modern', central = 'euro panel brick modern', western = 'euro modern', nordic = 'modern euro', mediterranean = 'med modern',
    ['north-america'] = 'modern', british = 'modern', oceania = 'modern'}
  for style in (hang[block or ''] or 'modern med panel'):gmatch('%S+') do all(lib.bal[style]) end
  return out
end

return M
