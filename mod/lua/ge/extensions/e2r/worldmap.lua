-- The world map on M (docs/MAP.md "Карта світу"): the whole planet on one screen with the points
-- of interest of the installed map sidecars. A side panel holds the search, the layers, the filters
-- by group and category with their counts, and the chosen point's card; the map (world.lua
-- drawMap, view.world) shows the enabled points (poiindex.lua): the weightiest of a zoom as round
-- badges with their marks (pins.lua badge) and the rest as ringed dots when far, every point a
-- badge from ICON_ZOOM, names close up, and the OSM facts (poi_tags.tsv) of the point under the
-- cursor. A click only picks a point or a place; its card offers the route there and a landing,
-- so a stray click never moves the car. The game pauses while the map is open (a layer switch).
--
-- Every frame: the markers are collected only when the whole zoom level or the filters change or
-- the view leaves the box they were collected for (the view and PAD of it again on each side),
-- thinned to one a square of a grid fixed to the world (a drag never swaps the point of a square)
-- and kept best first; a frame projects the kept few hundred and draws at most MAX_DOTS dots and
-- MAX_ICONS badges. Markers go into reused arrays, the circles share reused ImVec2s, labels and
-- cards are cached by point. The view's zoom is a real number (mapmotion.lua): the keys and the
-- buttons ask for a step or a place and the view eases there.
local M = {}
local okFfi, ffi = pcall(require, 'ffi')
local index = require('ge/extensions/e2r/poiindex')
local motion = require('ge/extensions/e2r/mapmotion')
-- names in Latin letters for the English UI (translit.lua); as they are where it cannot load
local okTranslit, translit = pcall(require, 'ge/extensions/e2r/translit')
if not okTranslit or type(translit) ~= 'table' then translit = {latin = function(s) return s end} end
local mercUnit = motion.mercUnit
local floor, max, min = math.floor, math.max, math.min

local catalog, pins
do
  local ok, module = pcall(require, 'ge/extensions/e2r/mapCatalog')
  catalog = ok and type(module) == 'table' and module.catalogs and module or nil
  ok, module = pcall(require, 'ge/extensions/e2r/pins')
  pins = ok and type(module) == 'table' and module.STYLE and module or nil
  index.attach(catalog, pins)
end
function M.attach(catalogModule, pinsModule)
  catalog, pins = catalogModule, pinsModule
  index.attach(catalogModule, pinsModule)
end
M.index = index

M.FROM = 6                 -- points show from this zoom
M.ICON_ZOOM = 13           -- from this zoom every kept point is a badge with its mark
M.DOT_CELL, M.ICON_CELL = 46, 64
-- markers drawn a frame at most: a dot is three engine calls, a badge four (3000 dots and
-- 27-40 thousand candidates projected a frame made the zoomed-out map slow, 18.11)
M.MAX_DOTS, M.MAX_ICONS, M.MAX_LABELS = 300, 170, 36
M.LOOK_ICONS, M.LOOK_LABELS = 70, 12   -- the same under a theme (maptheme.lua): the route stays readable
M.PAD = 0.5                -- the collected box: the view and this share of it again on each side
M.SLICE = 0.002            -- s of collecting a frame (os.clock); the last markers stay meanwhile
M.LABEL_ZOOM = 15          -- names next to icons from this zoom (or a category's labelZoom)

local GROUP_ORDER = {'car', 'transport', 'stay', 'shop', 'money', 'health', 'sight', 'nature', 'water', 'civic'}
local GROUP_NAMES = {
  car = {'Авто й пальне', 'Driving and fuel'}, transport = {'Транспорт', 'Transport'}, stay = {'Ночівля', 'Stay'},
  shop = {'Магазини та їжа', 'Shops and food'}, money = {'Гроші', 'Money'}, health = {'Здоров\'я', 'Health'},
  sight = {'Пам\'ятки', 'Sights'}, nature = {'Природа', 'Nature'}, water = {'Вода', 'Water'}, civic = {'Громада', 'Civic'},
}
M.GROUP_ORDER, M.GROUP_NAMES = GROUP_ORDER, GROUP_NAMES

-- the OSM facts on a card: label {Ukrainian, English} by key, in the file's order (build_map.py
-- POI_DETAILS); the address and fuels are put together, kinds and the id go last
local DETAIL = {
  ['name:uk'] = {'Українською', 'In Ukrainian'}, opening_hours = {'Години', 'Hours'}, phone = {'Телефон', 'Phone'},
  ['contact:phone'] = {'Телефон', 'Phone'}, website = {'Сайт', 'Website'}, ['contact:website'] = {'Сайт', 'Website'},
  cuisine = {'Кухня', 'Cuisine'}, brand = {'Бренд', 'Brand'}, operator = {'Оператор', 'Operator'},
  network = {'Мережа', 'Network'}, ref = {'Номер', 'Ref'}, religion = {'Релігія', 'Religion'},
  denomination = {'Конфесія', 'Denomination'}, description = {'Опис', 'Description'},
  wheelchair = {'Доступ на візку', 'Wheelchair'}, internet_access = {'Інтернет', 'Internet'}, fee = {'Платно', 'Fee'},
  capacity = {'Місць', 'Capacity'}, stars = {'Зірок', 'Stars'}, rooms = {'Номерів', 'Rooms'},
  ele = {'Висота, м', 'Elevation, m'}, height = {'Висота споруди, м', 'Height, m'}, start_date = {'Відкрито', 'Since'},
  heritage = {'Пам\'ятка спадщини', 'Heritage'}, wikipedia = {'Вікіпедія', 'Wikipedia'}, wikidata = {'Wikidata', 'Wikidata'},
  drive_through = {'Drive-through', 'Drive-through'}, takeaway = {'З собою', 'Takeaway'}, delivery = {'Доставка', 'Delivery'},
  outdoor_seating = {'Тераса', 'Outdoor seating'}, toilets = {'Туалет', 'Toilets'},
  compressed_air = {'Підкачка шин', 'Tyre air'}, car_wash = {'Мийка', 'Car wash'}, iata = {'IATA', 'IATA'}, icao = {'ICAO', 'ICAO'},
  -- what Wikidata says of it (wikidata_facts.py, added at pack build)
  ['wd:about'] = {'Що це', 'What it is'}, ['wd:inception'] = {'Збудовано', 'Built'},
  ['wd:architect'] = {'Архітектор', 'Architect'}, ['wd:style'] = {'Стиль', 'Style'},
  ['wd:heritage'] = {'Охорона', 'Protected as'}, ['wd:height'] = {'Висота споруди, м', 'Height, m'},
}
local YES = {yes = {'так', 'yes'}, no = {'ні', 'no'}, limited = {'частково', 'limited'}, only = {'лише', 'only'},
  designated = {'так', 'yes'}, wlan = {'Wi-Fi', 'Wi-Fi'}, wifi = {'Wi-Fi', 'Wi-Fi'}}
-- the keys whose values are sentences, not names (worldmap card in English)
local PROSE = {description = true, inscription = true, note = true, ['wd:about'] = true, ['wd:heritage'] = true,
  ['wd:style'] = true}
local FUEL = {{'fuel:diesel', 'дизель', 'diesel'}, {'fuel:octane_95', 'А-95', '95'}, {'fuel:lpg', 'газ', 'LPG'}}
local KIND_KEYS = {'amenity', 'shop', 'tourism', 'leisure', 'historic', 'natural', 'railway', 'aeroway', 'man_made',
  'office', 'craft', 'healthcare', 'sport'}
M.DETAIL = DETAIL

local S = {off = {}, open = {}, ptr = {}, browser = {}, coverage = false, points = true, pause = true, filterRev = 0}
M.state = S

function M.openSearch()
  S.tab, S.cardOpen, S.pick, S.browser.focus = 'places', true, nil, true
end

-- a category's look: its STYLE (pins.lua), a finer kind with its own shape or letters
local styles = {}
local function styleOf(id)
  local st = styles[id]
  if st == nil then
    local name, parent = index.CATS[id], index.PARENT[id]
    local base = pins and parent and pins.STYLE[parent]
    st = base or false
    if base and name ~= parent then
      local sub = index.SUB[parent] and index.SUB[parent][name:sub(#parent + 2)]
      local look = sub and (sub.shape or sub.text) and sub or base
      st = {group = base.group, text = look.text, shape = look.shape, labelZoom = base.labelZoom}
    end
    styles[id] = st
  end
  return st or nil
end
M.styleOf = styleOf

-- a category's name in the language
local function catName(name, L)
  if not name then return '' end
  local parent, kind = name:match('^([^/]+)/(.+)$')
  local sub = parent and index.SUB[parent] and index.SUB[parent][kind]
  if sub then return L(sub[1], sub[2]) end
  local n = pins and pins.NAMES and pins.NAMES[parent or name]
  return n and L(n[1], n[2]) or name
end
M.catName = catName

-- the categories shown: number -> true, rebuilt when a filter, the index or its categories change
local enabled, enabledKey = {}, nil
local function refreshEnabled()
  local category, pack = S.browser.category or 'all', S.browser.pack
  local key = table.concat({S.filterRev, index.revision, #index.CATS, S.points and 1 or 0, category, pack or ''}, ':')
  if key == enabledKey then return end
  enabledKey = key
  for k in pairs(enabled) do enabled[k] = nil end
  if not S.points then return end
  for id, name in ipairs(index.CATS) do
    local style = styleOf(id)
    if style and not S.off[name] and (category == 'all' or category == 'poi' or style.group == category) then enabled[id] = true end
  end
end

-- the filter list: groups of categories with their counts and labels (made when the counts or
-- the language change, no strings a frame)
local counts, filters, filterKey = {}, {}, nil
local function refreshFilters(L, lang)
  local key = index.revision * 1e3 + #index.CATS + (lang == 'en' and .5 or 0)
  if key == filterKey then return filters end
  filterKey = key
  index.counts(counts)
  filters = {}
  for name, count in pairs(counts) do
    local parent = name:match('^[^/]+')
    local st = pins and pins.STYLE[parent]
    if st then
      local g = filters[st.group]
      if not g then g = {cats = {}, total = 0}; filters[st.group] = g end
      g.cats[#g.cats + 1] = {name = name, count = count, label = catName(name, L)}
      g.total = g.total + count
    end
  end
  for group, g in pairs(filters) do
    table.sort(g.cats, function(a, b)
      if a.count ~= b.count then return a.count > b.count end
      return a.name < b.name
    end)
    for _, c in ipairs(g.cats) do c.text = string.format('%s  %d##wc_%s', c.label, c.count, c.name) end
    local n = GROUP_NAMES[group]
    g.text = string.format('%s  %d##wg_%s', n and L(n[1], n[2]) or group, g.total, group)
  end
  return filters
end

-- --- candidates and markers -----------------------------------------------------------------
local LEVELS = index.LEVELS
local bucketE, bucketI, levelCount = {}, {}, {}
for l = 1, LEVELS do bucketE[l], bucketI[l], levelCount[l] = {}, {}, 0 end
local function add(e, i, level)
  local n = levelCount[level] + 1
  levelCount[level] = n
  bucketE[level][n], bucketI[level][n] = e, i
end
-- The kept markers: two sets, the one drawn and the one being made. A set holds its points best
-- first with their priority and the whole zoom level it was thinned for; where a point stands on
-- the screen is asked every frame (a few hundred projections), so a zoom on its way or a thrown
-- map moves them exactly with the map under them.
local function newSet() return {n = 0, e = {}, i = {}, level = {}} end
local shown, making = newSet(), newSet()
M.kept = shown
M.collects = 0
local job, target = nil, {}
local occupied, stamp = {}, 0   -- one marker a square: square -> stamp of the collect that took it
local LAT = 85.06

-- Collect the box into a set and thin it to one marker a square of a grid fixed to the world
-- (Mercator pixels of the level, so a later collect keeps the same point of a square), best
-- first: the buckets go by priority. pause() yields when the frame's slice is spent.
local function build(set, z, w, s, e, n, pause)
  for l = 1, LEVELS do levelCount[l] = 0 end
  local cell = z < M.ICON_ZOOM and M.DOT_CELL or M.ICON_CELL
  local scale = 256 * 2 ^ z
  local px = index.GRID / 360 * scale   -- an index cell on the screen
  local per = px <= cell and 1 or min(400, math.ceil((px / cell) ^ 2))
  index.collect(w, s, e, n, per, enabled, add, pause, S.browser.pack)
  local xa, ya = mercUnit(n, w)
  local xb, yb = mercUnit(s, e)
  local fx0, fy0 = floor(xa * scale / cell), floor(ya * scale / cell)
  local nx, ny = floor(xb * scale / cell) - fx0 + 1, floor(yb * scale / cell) - fy0 + 1
  stamp = stamp + 1
  local E, I, LV, k = set.e, set.i, set.level, 0
  for level = 1, LEVELS do
    local bE, bI = bucketE[level], bucketI[level]
    for j = 1, levelCount[level] do
      local en, i = bE[j], bI[j]
      local x, y = mercUnit(en.lat[i], en.lon[i])
      local fx, fy = floor(x * scale / cell) - fx0, floor(y * scale / cell) - fy0
      -- a point of an index cell over the box's edge stays out: it is off the box
      if fx >= 0 and fx < nx and fy >= 0 and fy < ny then
        local key = fy * nx + fx + 1
        if occupied[key] ~= stamp then
          occupied[key], k = stamp, k + 1
          E[k], I[k], LV[k] = en, i, level
        end
      end
      if j % 512 == 0 then pause() end
    end
  end
  for j = k + 1, set.n do E[j] = nil end
  set.n, set.z = k, z
end

-- Keep the markers over the view: a new collect when the level or the filters change or the view
-- leaves the box of the last one (the view and PAD of it on each side), a slice a frame; the
-- markers shown stay until it is done. True when a collect is under way.
local function collect(z, w, s, e, n)
  w, e, s, n = max(-180, w), min(180, e), max(-LAT, s), min(LAT, n)
  local t = target
  if not (t.z == z and t.key == enabledKey and w >= t.w and e <= t.e and s >= t.s and n <= t.n) then
    local pw, ph = (e - w) * M.PAD, (n - s) * M.PAD
    t.z, t.key = z, enabledKey
    t.w, t.e, t.s, t.n = max(-180, w - pw), min(180, e + pw), max(-LAT, s - ph), min(LAT, n + ph)
    local set, bw, bs, be, bn = making, t.w, t.s, t.e, t.n
    job = coroutine.create(function(start)
      local clock = os.clock
      local function pause()
        if clock() - start > M.SLICE then start = coroutine.yield() end
      end
      build(set, z, bw, bs, be, bn, pause)
    end)
  end
  if not job then return false end
  local ok, err = coroutine.resume(job, os.clock())
  if not ok then
    job = nil
    if log then log('W', 'e2r.worldmap', 'collecting the points failed: ' .. tostring(err)) end
    return false
  end
  if coroutine.status(job) ~= 'dead' then return true end
  job = nil
  shown, making = making, shown
  M.kept, M.collects = shown, M.collects + 1
  return false
end
M.collect = collect
M.levelCount = levelCount

local drawnX, drawnY, drawnE, drawnI, drawnR = {}, {}, {}, {}, {}
M.drawn = {n = 0, x = drawnX, y = drawnY, e = drawnE, i = drawnI, r = drawnR}
local colours, P             -- U32 colours made once; one ImVec2 for the rings
local widths, widthCount = {}, 0

local function textWidth(im, text)
  local w = widths[text]
  if not w then
    widthCount = widthCount + 1
    if widthCount > 4000 then widths, widthCount = {}, 1 end
    w = im.CalcTextSize(text).x
    widths[text] = w
  end
  return w
end

-- the markers' and the hover card's colours; the card's follow the atlas's theme (M.look)
M.look = nil
local function makeColours(col)
  local t = M.look
  colours = {white = col(1, 1, 1), dark = col(.12, .12, .12), halo = col(1, 1, 1, .92), ring = col(1, .85, .1),
    shade = col(0, 0, 0, .30), labelShade = col(0, 0, 0, .22),
    pick = col(.86, .15, .12), pickDark = col(.5, .05, .05), cardBg = t and t.panelSoft or col(.10, .11, .13, .95),
    cardRim = t and t.accent or col(.45, .70, 1),
    title = t and t.text or col(1, 1, 1), text = t and t.text or col(.88, .9, .93), muted = t and t.muted or col(.62, .65, .70),
    accent = t and t.accent or col(.45, .70, 1), group = {}, look = t}
  for g, rgb in pairs(pins and pins.GROUP or {}) do colours.group[g] = col(rgb[1], rgb[2], rgb[3]) end
  -- a theme: the points as dark discs with the category's colour in the mark (they stay under the
  -- route), names on the theme's panel
  if t then
    colours.poiFill, colours.poiRing = t.panel, t.rule
    colours.halo, colours.dark, colours.labelShade = t.panelSoft, t.text, t.shadow
    colours.ink = {}
    for g, rgb in pairs(pins and pins.GROUP or {}) do
      colours.ink[g] = col(.35 + rgb[1] * .65, .35 + rgb[2] * .65, .35 + rgb[3] * .65)
    end
  end
end
M.makeColours = makeColours

-- How minor a point may be and still stand as a badge with its mark at a whole zoom level; the
-- rest of the kept points are ringed dots. From ICON_ZOOM every point is a badge.
local function badgeLevel(z)
  if z >= M.ICON_ZOOM then return LEVELS end
  return z >= 11 and 4 or z >= 9 and 3 or 2
end
M.badgeLevel = badgeLevel

-- the markers over the map (view.overlay, called by drawMap before the streamed pins). z is the
-- view's zoom, a real number; the markers are those of the whole level nearest to it.
local function overlay(api, dl, screen, z, north, west, south, east, mouse, hovered, r0, r1)
  local im = api.im
  if not colours then makeColours(api.col) end
  if not P then P = im.ImVec2(0, 0) end
  refreshEnabled()
  local zl = floor(z + .5)
  local on = zl >= M.FROM and S.points
  if on then collect(zl, west, south, east, north) end
  local icons = zl >= M.ICON_ZOOM
  local topLevel = badgeLevel(zl)
  local themed = colours.ink ~= nil
  local badgeR, dotR = icons and (themed and 10 or 11) or zl >= 11 and 10 or 9, zl >= 10 and 4.2 or 3.6
  local white, shade, n, badges, dots = colours.white, colours.shade, 0, 0, 0
  local maxIcons, maxLabels = themed and M.LOOK_ICONS or M.MAX_ICONS, themed and M.LOOK_LABELS or M.MAX_LABELS
  local x0, y0, x1, y1 = r0.x - 14, r0.y - 14, r1.x + 14, r1.y + 14
  -- The shown markers where the map has them now. While a new level is collected the last
  -- level's stay, and a category just switched off is left out.
  local set = shown
  local E, I, LV = set.e, set.i, set.level
  local place = api.planetMap.place
  for k = 1, on and set.n or 0 do
    if badges >= maxIcons and dots >= M.MAX_DOTS then break end
    local e, i = E[k], I[k]
    local x, y = screen(e.lat[i], e.lon[i])
    if x >= x0 and x <= x1 and y >= y0 and y <= y1 then
      local cat = e.cat[i]
      local st = enabled[cat] and (not S.browser.pack or e.c.id == S.browser.pack) and styleOf(cat)
      if st then
        local badge = LV[k] <= topLevel
        local r = badge and badgeR or dotR
        if ((badge and badges < maxIcons) or (not badge and dots < M.MAX_DOTS))
          and place(x - r - 2, y - r - 2, x + r + 2, y + r + 2) then
          n = n + 1
          drawnX[n], drawnY[n], drawnE[n], drawnI[n], drawnR[n] = x, y, e, i, r
          local fill = colours.group[st.group] or colours.dark
          if badge and themed then
            badges = badges + 1
            pins.badge(im, dl, index.CATS[cat], st, x, y, r, colours.poiFill, colours.poiRing, shade,
              colours.ink[st.group] or white)
          elseif badge then
            badges = badges + 1
            pins.badge(im, dl, index.CATS[cat], st, x, y, r, fill, white, shade)
          else
            dots = dots + 1
            pins.dot(im, dl, x, y, r, fill, white, shade)
          end
        end
      end
    end
  end
  M.drawn.n = n
  -- names beside the badges where they fit (the place names keep out of them, planetMap.place)
  if zl >= 12 and api.planetMap then
    local lang, labels = api.lang(), 0
    for k = 1, n do
      if labels >= maxLabels then break end
      local e, i, r = drawnE[k], drawnI[k], drawnR[k]
      local st = styleOf(e.cat[i])
      if r >= 9 and zl >= min(M.LABEL_ZOOM, st.labelZoom or M.LABEL_ZOOM) then
        local name = index.name(e, i, lang)
        if name ~= '' then
          local x, y, w = drawnX[k] + r + 5, drawnY[k], textWidth(im, name)
          if place(x - 2, y - 9, x + w + 8, y + 9) then
            labels = labels + 1
            im.ImDrawList_AddRectFilled(dl, im.ImVec2(x - 1, y - 7), im.ImVec2(x + w + 7, y + 10), colours.labelShade, 5)
            im.ImDrawList_AddRectFilled(dl, im.ImVec2(x - 2, y - 9), im.ImVec2(x + w + 6, y + 8), colours.halo, 5)
            im.ImDrawList_AddText1(dl, im.ImVec2(x + 2, y - 8), colours.dark, name)
          end
        end
      end
    end
  end
  -- the point under the cursor
  S.hoverE, S.hoverI = nil, nil
  if hovered and mouse then
    local best, reach = nil, nil
    for k = 1, n do
      local d = (drawnX[k] - mouse.x) ^ 2 + (drawnY[k] - mouse.y) ^ 2
      local within = (drawnR[k] + 3) ^ 2
      if d < within and (not reach or d < reach) then best, reach = k, d end
    end
    if best then
      S.hoverE, S.hoverI, S.hoverX, S.hoverY = drawnE[best], drawnI[best], drawnX[best], drawnY[best]
      im.ImDrawList_AddCircle(dl, im.ImVec2(S.hoverX, S.hoverY), drawnR[best] + 4, colours.ring, 24, 2.5)
    end
  end
  -- the picked point: a red pin
  local pick = S.pick
  if pick then
    local x, y = screen(pick.lat, pick.lon)
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y + 1), 5, colours.shade, 12)
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y - 18), 11.5, white, 24)
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x - 9, y - 13), im.ImVec2(x + 9, y - 13), im.ImVec2(x, y), white)
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y - 18), 9.6, colours.pick, 24)
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x - 7.2, y - 13.5), im.ImVec2(x + 7.2, y - 13.5), im.ImVec2(x, y - 2), colours.pick)
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y - 18), 3.6, white, 12)
  end
end
M.overlay = overlay

-- --- cards ----------------------------------------------------------------------------------
local function distance(lat1, lon1, lat2, lon2)
  local k = math.cos(math.rad((lat1 + lat2) / 2))
  return math.sqrt(((lat2 - lat1) * 110574) ^ 2 + ((lon2 - lon1) * 111320 * k) ^ 2)
end

-- a line cut to `most` bytes on a whole UTF-8 letter
local function cut(text, most)
  if #text <= most then return text end
  local stop = most
  while stop > 1 and text:byte(stop + 1) and text:byte(stop + 1) >= 128 and text:byte(stop + 1) < 192 do stop = stop - 1 end
  return text:sub(1, stop) .. '...'
end

-- The lines of a point's card: {text, kind ('title', 'text', 'muted', 'accent')}. p: {e, i} of the
-- index or {lat, lon, title, cat} (a search hit or a place).
function M.card(api, p)
  local L = api.L
  local out = {}
  local function line(text, kind) out[#out + 1] = {cut(text, 90), kind or 'text'} end
  local e, i = p.e, p.i
  local lat, lon = p.lat, p.lon
  local title, cat = p.title, p.cat
  local en = api.lang() == 'en'
  if e then
    lat, lon = index.position(e, i)
    title, cat = index.name(e, i, api.lang()), index.category(e, i)
  end
  -- (in English a name with no English form in Latin letters: translit.lua)
  if en and title then title = translit.latin(title) end
  line(title ~= '' and title or catName(cat, L), 'title')
  if p.article then
    local a = p.article
    line(L(a.area.uk, a.area.en), 'muted')
    out[#out + 1] = {L(a.summary.uk, a.summary.en), 'text'}
    line(L('Джерело · ', 'Source · ') .. a.source, 'muted')
  end
  local where = e and e.title or (not p.article and p.context or nil)
  if en and where then where = translit.latin(where) end
  if cat or where then line((cat and catName(cat, L) or '') .. (cat and where and ' · ' or '') .. (where or ''), 'muted') end
  local details = e and index.details(e, i)
  if details then
    local tags = {}
    for _, kv in ipairs(details) do tags[kv[1]] = kv[2] end
    local street, city = en and tags['addr:street:en'] or tags['addr:street'], tags['addr:city']
    if street or city then
      local a = street and (street .. (tags['addr:housenumber'] and (' ' .. tags['addr:housenumber']) or '')) or ''
      if city then a = a ~= '' and (a .. ', ' .. city) or city end
      line(L('Адреса: ', 'Address: ') .. (en and translit.latin(a) or a))
    end
    local fuels = {}
    for _, f in ipairs(FUEL) do if tags[f[1]] == 'yes' then fuels[#fuels + 1] = L(f[2], f[3]) end end
    if #fuels > 0 then line(L('Пальне: ', 'Fuel: ') .. table.concat(fuels, ', ')) end
    for _, kv in ipairs(details) do
      local d = DETAIL[kv[1]]
      if kv[1] == 'wd:height' and tags.height then d = nil end   -- OSM's own height is shown
      if d then
        local v = kv[2]
        local y = YES[v]
        if y then v = L(y[1], y[2]) end
        if kv[1] == 'cuisine' then v = v:gsub(';', ', '):gsub('_', ' ') end
        if en and v then
          -- OSM's own words in English: the key's English form, a name in Latin letters, and no
          -- sentence in a script an English reader cannot read (an original name stays as itself)
          local own = tags[kv[1] .. ':en']
          if own then v = own
          elseif PROSE[kv[1]] then v = not v:find('[\208\209\210]') and v or nil
          elseif kv[1] ~= 'name:uk' then v = translit.latin(v) end
        end
        if v then line(L(d[1], d[2]) .. ': ' .. v) end
      end
    end
    local kinds = {}
    for _, k in ipairs(KIND_KEYS) do if tags[k] then kinds[#kinds + 1] = k .. '=' .. tags[k] end end
    if #kinds > 0 then line('OSM: ' .. table.concat(kinds, ', '), 'muted') end
    local osm = tags.osm
    if osm then
      local t = osm:sub(1, 1)
      line('osm.org/' .. (t == 'w' and 'way' or t == 'r' and 'relation' or 'node') .. '/' .. osm:sub(2), 'muted')
    end
  elseif e then
    line(L('Деталі OSM - з оновленими даними мапи', 'OSM details come with updated map data'), 'muted')
  end
  if lat and lon then line(string.format('%.5f, %.5f', lat, lon), 'muted') end
  local car = api.car()
  if car and lat then
    local d = distance(car.lat, car.lon, lat, lon)
    line(d < 1000 and string.format(L('%d м від авто', '%d m from the car'), floor(d))
      or string.format(L('%.1f км від авто', '%.1f km from the car'), d / 1000), 'accent')
  end
  return out
end

local function hoverCard(api)
  local e, i = S.hoverE, S.hoverI
  if not e then return nil end
  if S.cardE ~= e or S.cardI ~= i or S.cardLang ~= api.lang() then
    S.cardE, S.cardI, S.cardLang = e, i, api.lang()
    local name = index.name(e, i, api.lang())
    local category = catName(index.category(e, i), api.L)
    S.card = {{cut(name ~= '' and name or category, 64), 'title'},
      {name ~= '' and category or e.title, 'muted'}}
  end
  return S.card
end

local function drawCard(im, dl, lines, x, y, left, top, right, bottom)
  local w, h = 0, 10
  for _, l in ipairs(lines) do
    if not l.w then l.w = im.CalcTextSize(l[1]).x end
    w, h = max(w, l.w), h + 18
  end
  w = w + 20
  if x + w > right then x = x - w - 32 end
  if y + h > bottom then y = bottom - h end
  x, y = max(left, x), max(top, y)
  im.ImDrawList_AddRectFilled(dl, im.ImVec2(x, y), im.ImVec2(x + w, y + h), colours.cardBg, 6)
  im.ImDrawList_AddRect(dl, im.ImVec2(x, y), im.ImVec2(x + w, y + h), colours.cardRim, 6, 0, 1.5)
  local ty = y + 6
  for _, l in ipairs(lines) do
    im.ImDrawList_AddText1(dl, im.ImVec2(x + 10, ty), colours[l[2]] or colours.text, l[1])
    ty = ty + 18
  end
end

-- --- the panel ------------------------------------------------------------------------------
local function ptr(im, key, value)
  local p = S.ptr[key]
  if not p then p = im.BoolPtr(value); S.ptr[key] = p end
  p[0] = value
  return p
end

local function bufText(buf)
  if okFfi and type(buf) == 'cdata' then return ffi.string(buf) end
  return type(buf) == 'table' and buf.text or ''
end
local function clearBuf(buf)
  if okFfi and type(buf) == 'cdata' then ffi.fill(buf, 128) elseif type(buf) == 'table' then buf.text = '' end
end

local function pickPoint(view, p, zoom)
  S.pick = p
  view.follow = false
  motion.flyTo(view, p.lat, p.lon, zoom or view.zoom, S.mapW, S.mapH)
end

local SEARCH_LIMIT, PAGE_SIZE = 48, 8
local BROWSE_KINDS = {
  all = {'Усі категорії', 'All categories'}, start = {'Стартові місця', 'Starting points'},
  towns = {'Міста й села', 'Towns and villages'}, guide = {'Путівник', 'Field guide'},
  poi = {'Точки інтересу', 'Points of interest'},
}

local function nearby(near, pack, group, lang)
  local active = {}
  for id in ipairs(index.CATS) do
    local style = styleOf(id)
    if style and (group == 'poi' or style.group == group) then active[id] = true end
  end
  local around, radius = {}, .22   -- about 25 km
  local cos = max(.2, math.cos(math.rad(near.lat)))
  index.collect(near.lon - radius / cos, near.lat - radius, near.lon + radius / cos, near.lat + radius,
    24, active, function(e, i)
      local lat, lon = index.position(e, i)
      local d = (lat - near.lat)^2 + ((lon - near.lon) * cos)^2
      if d <= radius^2 then around[#around + 1] = {e = e, i = i, lat = lat, lon = lon, d = d} end
    end, nil, pack)
  table.sort(around, function(a, b)
    if a.d ~= b.d then return a.d < b.d end
    if a.e.title ~= b.e.title then return a.e.title < b.e.title end
    return a.i < b.i
  end)
  for k = #around, SEARCH_LIMIT + 1, -1 do around[k] = nil end
  for _, p in ipairs(around) do
    p.title, p.context = index.name(p.e, p.i, lang), p.e.title
    p.cat, p.zoom = index.category(p.e, p.i), 16
  end
  return around
end

local function townRow(p, lang)
  return {title = lang == 'en' and p[4] or p[5], context = p.context, kind = p[8],
    lat = p[1], lon = p[2], zoom = 14}
end

local function browseResults(api, query, category, pack, packs, near)
  local map, lang, L = api.planetMap, api.lang(), api.L
  local rows = {}
  local needle = map.lower(query)
  local function matches(name) return name and map.lower(name):find(needle, 1, true) end
  if category == 'all' or category == 'start' then
    for _, c in ipairs(packs) do
      if not pack or c.id == pack then
        for _, p in ipairs(c.starts) do
          if matches(p[1]) or matches(p[5]) or matches(c.title) then
            rows[#rows + 1] = {title = lang == 'en' and (p[5] or p[1]) or p[1],
              lat = p[2], lon = p[3], context = c.title, kind = 'start', zoom = 15}
          end
        end
      end
    end
  end
  if not pack and (category == 'guide' or category == 'all' and query == '') then
    for _, a in ipairs(map.articles()) do
      if matches(a.title.en) or matches(a.title.uk) or matches(a.area.en) or matches(a.area.uk) then
        rows[#rows + 1] = {title = L(a.title.uk, a.title.en), context = L(a.area.uk, a.area.en),
          lat = a.lat, lon = a.lon, article = a, zoom = 16}
      end
    end
  end
  if category == 'all' or category == 'towns' then
    if query == '' and pack then
      local towns = map.packPlaces(pack)
      if category == 'towns' then return rows, towns end
      for k = 1, min(SEARCH_LIMIT, #towns) do
        rows[#rows + 1] = townRow(towns[k], lang)
      end
    elseif query ~= '' then
      for _, p in ipairs(map.search(query, lang, SEARCH_LIMIT, pack, category == 'towns')) do
        rows[#rows + 1] = {title = p.name, lat = p.lat, lon = p.lon, context = p.context,
          kind = p.kind, article = p.article, zoom = p.zoom}
      end
    end
  end
  if category == 'poi' or GROUP_NAMES[category] or category == 'all' and query ~= '' then
    local points
    if query == '' then
      points = nearby(near, pack, category, lang)
    else
      local accepts
      if GROUP_NAMES[category] then
        accepts = function(cat)
          local style = pins.STYLE[cat]
          return style and style.group == category
        end
      end
      points = map.searchPois(query, SEARCH_LIMIT, near, pack, accepts)
      for _, p in ipairs(points) do
        p.e, p.i = index.find(p.lat, p.lon, p.cat, p.pack)
        p.title, p.zoom = lang == 'en' and (p.en or p.name) or p.name, 17
        if p.e then p.cat = index.category(p.e, p.i) end
      end
    end
    for _, p in ipairs(points) do rows[#rows + 1] = p end
  end
  return rows
end

local function fitText(im, text, width)
  if im.CalcTextSize(text).x <= width then return text end
  local n = #text
  repeat
    n = n - 1
    while n > 0 and text:byte(n + 1) >= 128 and text:byte(n + 1) < 192 do n = n - 1 end
    local short = text:sub(1, n) .. '…'
    if im.CalcTextSize(short).x <= width then return short end
  until n == 0
  return ''
end

-- Used by the landing picker and atlas. Each keeps its own query, scope and list position.
function M.drawBrowser(api, view, browser, choose)
  local im, L, map = api.im, api.L, api.planetMap
  local packs = api.packs()
  local pack
  for _, c in ipairs(packs) do if c.id == browser.pack then pack = c; break end end
  browser.pack = pack and pack.id
  browser.category = browser.category or 'all'
  local function title(pair) return L(pair[1], pair[2]) end
  if browser.category == 'guide' and pack then browser.category = 'all' end
  local filter = browser.category
  local packLabel = L('Усі пакети', 'All packs')
  im.SetNextItemWidth(-1)
  if im.BeginCombo('##browsePack', pack and pack.title or packLabel) then
    if im.Selectable1(packLabel, not pack) then
      browser.pack = nil
      if api.selectPack and pack then api.selectPack(nil) end
    end
    for _, c in ipairs(packs) do
      if im.Selectable1(c.title .. '##browse_' .. c.id, pack == c) then
        browser.pack = c.id
        if api.selectPack and pack ~= c then api.selectPack(c) end
      end
    end
    im.EndCombo()
  end
  im.SetNextItemWidth(-1)
  if im.BeginCombo('##browseCategory', title(BROWSE_KINDS[filter] or GROUP_NAMES[filter])) then
    local function option(key, names)
      if im.Selectable1(title(names) .. '##category_' .. key, filter == key) then browser.category = key end
    end
    for _, key in ipairs({'all', 'start', 'towns', 'guide', 'poi'}) do
      if key ~= 'guide' or not browser.pack then option(key, BROWSE_KINDS[key]) end
    end
    for _, key in ipairs(GROUP_ORDER) do option(key, GROUP_NAMES[key]) end
    im.EndCombo()
  end
  if browser.category == 'guide' and browser.pack then browser.category = 'all' end
  browser.buf = browser.buf or im.ArrayChar(128)
  im.SetNextItemWidth(-38)
  if browser.focus then im.SetKeyboardFocusHere(0); browser.focus = false end
  local wasTyping = browser.typing
  local submitted = im.InputTextWithHint('##browseSearch', L('Місто, пам’ятка, заклад…', 'Town, landmark, venue…'),
    browser.buf, 128, im.InputTextFlags_EnterReturnsTrue)
  browser.typing = im.IsItemActive()
  im.SameLine()
  if im.Button('×##browseClear') then clearBuf(browser.buf) end
  if im.IsItemHovered() then im.SetTooltip(L('Очистити пошук', 'Clear search')) end
  local query = bufText(browser.buf):gsub('^%s+', ''):gsub('%s+$', '')
  if (browser.typing or wasTyping) and im.IsKeyPressed(im.GetKeyIndex(im.Key_Escape))
    and (query ~= '' or browser.query and browser.query ~= '') then
    clearBuf(browser.buf)
    query, browser.escaped = '', true
  end
  local scoped
  for _, c in ipairs(packs) do if c.id == browser.pack then scoped = c; break end end
  local localList = query == '' and (browser.category == 'poi' or GROUP_NAMES[browser.category])
  if localList then
    if im.SmallButton(L('Оновити місця поблизу', 'Refresh nearby places')) then browser.key = nil end
    if im.IsItemHovered() then
      im.SetTooltip(L('До 25 км від центра мапи або старту пакета', 'Within 25 km of the map centre or pack start'))
    end
  end
  local _, letters = query:gsub('[^\128-\191]', '')
  if letters == 1 then
    im.TextWrapped(L('Введіть щонайменше дві літери.', 'Enter at least two characters.'))
    return
  end
  local key = table.concat({query, browser.category, browser.pack or '', api.lang(), map.revision(), index.revision}, '\0')
  if key ~= browser.key or packs ~= browser.packs then
    local near = view.center
    if scoped and scoped.landing and (not api.packAt or api.packAt(near.lat, near.lon) ~= scoped.id) then near = scoped.landing end
    local same = query == browser.query and browser.lastPack == browser.pack and browser.lastCategory == browser.category
    browser.key, browser.packs, browser.query = key, packs, query
    browser.lastPack, browser.lastCategory = browser.pack, browser.category
    browser.rows, browser.towns = browseResults(api, query, browser.category, browser.pack, packs, near)
    browser.townRows = {}
    if not same then browser.row = 1 end
  end
  local rows = browser.rows
  local count = browser.towns and #browser.towns or #rows
  if count == 0 then
    local stats = index.stats()
    if localList and stats.done < stats.total then im.TextWrapped(L('Завантажуємо місця з паків…', 'Reading places from packs…'))
    elseif query ~= '' then im.TextWrapped(L('Нічого не знайдено в поточному пакеті й категорії.', 'No matches for these filters.'))
    elseif localList then im.TextWrapped(L('Поруч немає місць цієї категорії.', 'There are no nearby places in this category.'))
    elseif not scoped and browser.category == 'towns' then im.TextWrapped(L('Оберіть пакет або введіть назву.', 'Choose a pack or enter a name.'))
    elseif #packs == 0 then im.TextWrapped(L('Встановіть пак місцевості, щоб побачити його місця.', 'Install a region pack to browse its places.'))
    else im.TextWrapped(L('У цьому пакеті немає списку для цієї категорії.', 'This pack has no list for this category.')) end
    return
  end
  local row = max(1, min(count, browser.row or 1))
  if browser.typing then
    if im.IsKeyPressed(im.GetKeyIndex(im.Key_DownArrow)) then row = min(count, row + 1) end
    if im.IsKeyPressed(im.GetKeyIndex(im.Key_UpArrow)) then row = max(1, row - 1) end
  end
  local page = floor((row - 1) / PAGE_SIZE)
  if browser.page ~= page then browser.page, browser.townRows = page, {} end
  local width = im.GetContentRegionAvailWidth() - 12
  local fontsize = im.GetFontSize()
  for i = page * PAGE_SIZE + 1, min(count, (page + 1) * PAGE_SIZE) do
    local p = rows[i] or browser.townRows[i]
    if not p then
      p = townRow(browser.towns[i], api.lang())
      browser.townRows[i] = p
    end
    if not p.caption or p.width ~= width or p.fontsize ~= fontsize then
      local meta = p.cat and catName(p.cat, L) or p.kind == 'start' and browser.category ~= 'start' and L('Старт', 'Start') or
        p.article and browser.category ~= 'guide' and L('Путівник', 'Field guide') or nil
      local context = p.context
      if scoped and context then
        local prefix = scoped.title .. ' · '
        if context == scoped.title then context = nil
        elseif context:sub(1, #prefix) == prefix then context = context:sub(#prefix + 1) end
      end
      if meta then context = context and meta .. ' · ' .. context or meta end
      -- (in English the names with no English form in Latin letters: translit.lua)
      if api.lang() == 'en' then p.title, context = translit.latin(p.title), context and translit.latin(context) end
      p.caption, p.subtitle = fitText(im, p.title, width), context and fitText(im, context, width)
      p.width, p.fontsize = width, fontsize
    end
    local clicked = im.Selectable1(p.caption .. '##browseResult' .. i, i == row)
    if p.caption ~= p.title and im.IsItemHovered() then im.SetTooltip(p.title) end
    if p.subtitle then im.TextColored(api.theme().muted, p.subtitle) end
    if clicked or submitted and i == row then browser.row = i; choose(p); return end
  end
  if count > PAGE_SIZE then
    if im.SmallButton(L('‹ Назад', '‹ Previous') .. '##browsePrev') then row = max(1, (page - 1) * PAGE_SIZE + 1) end
    im.SameLine()
    im.Text(string.format('%d / %d', page + 1, math.ceil(count / PAGE_SIZE)))
    im.SameLine()
    if im.SmallButton(L('Далі ›', 'Next ›') .. '##browseNext') then row = min(page + 1, floor((count - 1) / PAGE_SIZE)) * PAGE_SIZE + 1 end
  end
  browser.row = row
end

local function drawFilters(api)
  local im, L, theme = api.im, api.L, api.theme()
  local list = refreshFilters(L, api.lang())
  im.Text(L('Точки інтересу', 'Points of interest'))
  im.SameLine()
  if im.Button(L('Усі', 'All') .. '##wall', im.ImVec2(56, 0)) then S.off, S.filterRev = {}, S.filterRev + 1 end
  im.SameLine()
  if im.Button(L('Жодної', 'None') .. '##wnone', im.ImVec2(64, 0)) then
    for name in pairs(counts) do S.off[name] = true end
    S.filterRev = S.filterRev + 1
  end
  local any = false
  for _, g in ipairs(GROUP_ORDER) do
    local group = list[g]
    if group then
      any = true
      if im.Button((S.open[g] and '-' or '+') .. '##wo_' .. g, im.ImVec2(22, 0)) then S.open[g] = not S.open[g] end
      im.SameLine()
      local at = im.GetCursorScreenPos()
      im.ImDrawList_AddRectFilled(im.GetWindowDrawList(), im.ImVec2(at.x, at.y + 5), im.ImVec2(at.x + 12, at.y + 17),
        colours and colours.group[g] or 0, 3)
      im.Dummy(im.ImVec2(14, 20))
      im.SameLine()
      local on = false
      for _, c in ipairs(group.cats) do if not S.off[c.name] then on = true; break end end
      local p = ptr(im, 'g_' .. g, on)
      if im.Checkbox(group.text, p) then
        for _, c in ipairs(group.cats) do S.off[c.name] = (not p[0]) or nil end
        S.filterRev = S.filterRev + 1
      end
      if S.open[g] then
        for _, c in ipairs(group.cats) do
          im.Dummy(im.ImVec2(30, 1))
          im.SameLine()
          local cp = ptr(im, c.name, not S.off[c.name])
          if im.Checkbox(c.text, cp) then
            S.off[c.name] = (not cp[0]) or nil
            S.filterRev = S.filterRev + 1
          end
        end
      end
    end
  end
  if not any then
    im.TextWrapped(L('Точок ще немає: їх дають дані мапи встановлених пакетів (map/ або maps/ планети).',
      'No points yet: they come with the installed packs\' map data (map/ or the planet\'s maps/).'))
  end
  local st = index.stats()
  if st.busy then
    im.TextColored(theme.accent, string.format(L('Індексую: %s (%d з %d)', 'Indexing: %s (%d of %d)'), st.busy, st.done, st.total))
  else
    im.TextColored(theme.muted, string.format(L('Точок: %d · каталогів: %d', 'Points: %d · catalogs: %d'), st.points, st.total))
  end
end

local function drawPick(api, view)
  local im, L, theme = api.im, api.L, api.theme()
  local p = S.pick
  if not p then return end
  if S.pickCard ~= p or S.pickLang ~= api.lang() then
    if p.article then p.title = api.L(p.article.title.uk, p.article.title.en) end
    S.pickCard, S.pickLang, S.pickLines = p, api.lang(), M.card(api, p)
  end
  im.Separator()
  for k, l in ipairs(S.pickLines) do
    if k == 1 then im.TextColored(theme.accent, l[1])
    elseif l[2] == 'muted' then im.TextColored(theme.muted, l[1])
    else im.TextWrapped(l[1]) end
  end
  if p.article and im.SetClipboardText and im.SmallButton(L('Копіювати посилання', 'Copy source link')) then
    im.SetClipboardText(p.article.url)
  end
  local lat, lon = p.lat, p.lon
  if p.e then lat, lon = index.position(p.e, p.i) end
  if api.canNavigate() and im.Button(L('Вести сюди', 'Navigate here') .. '##wnav', im.ImVec2(150, 0)) then
    if api.navigate(lat, lon) then api.close() else S.navFailed = p end
  end
  -- with a route in hand the point can be one more on it: the destination becomes a stop on the way
  if api.canNavigate() and api.addStop and api.route and api.route() then
    im.SameLine()
    if im.Button(L('Додати зупинку', 'Add as a stop') .. '##wstop', im.ImVec2(150, 0)) then
      local added = api.addStop(lat, lon)
      if added == true then api.close()
      elseif added == 'full' then S.stopsFull = p
      else S.navFailed = p end
    end
    if S.stopsFull == p then im.TextColored(theme.warn, L('На маршруті вже найбільше зупинок', 'The route has its most stops already')) end
  end
  if S.navFailed == p then im.TextColored(theme.warn, L('Маршрут лише в межах поточного пакета', 'Routes stay within the current pack')) end
  local country = api.canLand(lat, lon)
  if country then
    if im.Button(L('Висадитися тут', 'Land here') .. '##wland', im.ImVec2(150, 0)) then api.land(lat, lon) end
  end
  if im.Button(L('Показати', 'Show') .. '##wshow', im.ImVec2(100, 0)) then
    view.follow = false
    motion.flyTo(view, lat, lon, max(view.zoom, 16), S.mapW, S.mapH)
  end
  im.SameLine()
  if im.Button(L('Скинути вибір', 'Clear selection') .. '##wclear') then S.pick = nil end
end

-- --- the layout (docs/MAP.md «Карта на M») ---------------------------------------------------
-- A bar on top (EarthNG, the tabs, where the car is, close), the map under it on the whole width,
-- a floating card on the left that folds away, the map's own controls on the right.
M.TOP = 46                 -- px: the bar
M.CARD = 344               -- px: the card (320-360 on an ordinary screen)
M.EDGE = 12                -- px: the card's gap from the bar and the screen's edge
local TABS = {{'places', 'Місця', 'Places'}, {'missions', 'Місії', 'Missions'}, {'route', 'Маршрут', 'Route'},
  {'layers', 'Шари', 'Layers'}}
S.tab, S.cardOpen = 'places', true

-- the look's ImGui colours round the atlas's windows (maptheme.style), on top of api.pushTheme
local function pushLook(api)
  local style = api.mapStyle and api.mapStyle()
  if not style then return 0, nil end
  local im = api.im
  for _, c in ipairs(style.colors) do im.PushStyleColor2(c[1], c[2]) end
  return #style.colors, style
end

local function themeOf(api, style)
  local theme = api.theme()
  if not style then return theme end
  S.themeCopy = S.themeCopy or {}
  local t = S.themeCopy
  for k, v in pairs(theme) do t[k] = v end
  t.accent, t.muted, t.warn, t.green, t.selected = style.accent, style.muted, style.warn, style.good, style.selected
  return t
end

-- a tab or a choice as a button, filled while it is the one in force
local function choice(api, label, active, width)
  local im, style = api.im, S.style
  local pushed = 0
  if active and style then
    im.PushStyleColor2(im.Col_Button, style.action)
    im.PushStyleColor2(im.Col_ButtonHovered, style.action)
    im.PushStyleColor2(im.Col_Text, style.actionText)
    pushed = 3
  end
  local hit = im.Button(label, width and im.ImVec2(width, 0) or nil)
  if pushed > 0 then im.PopStyleColor(pushed) end
  return hit
end
M.choice = choice

-- mercator in units of the world's width (0..1), for fitting a box in the view
local function mercY(lat)
  local s = math.sin(math.rad(math.max(-85, math.min(85, lat))))
  return .5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)
end
local function unmercY(y) return math.deg(math.atan(math.sinh(math.pi * (1 - 2 * y)))) end

-- The box (south, west, north, east) in the map's free space: between the card (when it is
-- open) and the controls on the right, under the bar, over the scale. Eased by mapmotion.
function M.fitBox(view, south, west, north, east, width, height)
  local left = S.cardOpen and (M.CARD + 2 * M.EDGE) or M.EDGE
  local right, top, bottom = 64, 24, 40
  local freeW, freeH = max(80, width - left - right), max(80, height - top - bottom)
  local x0, x1 = (west + 180) / 360, (east + 180) / 360
  local y0, y1 = mercY(north), mercY(south)
  local dx, dy = max(1e-9, x1 - x0), max(1e-9, y1 - y0)
  local zoom = math.log(math.min(freeW / (dx * 256), freeH / (dy * 256))) / math.log(2)
  zoom = max(3, min(17.5, zoom))
  local scale = 256 * 2 ^ zoom
  -- the box's middle sits in the free space's middle: the view's centre is shifted by the insets
  local cx = (x0 + x1) / 2 - ((left - right) / 2) / scale
  local cy = (y0 + y1) / 2 - ((top - bottom) / 2) / scale
  motion.flyTo(view, unmercY(cy), cx * 360 - 180, zoom, width, height)
end

local function topBar(api, view, w)
  local im, L = api.im, api.L
  local style = S.style
  im.BeginChild1('##worldtop', im.ImVec2(w, M.TOP), false, im.WindowFlags_NoScrollbar + im.WindowFlags_NoScrollWithMouse)
  im.SetCursorPos(im.ImVec2(16, 9))
  im.SetWindowFontScale(1.25)
  im.TextColored(style and style.accent or im.ImVec4(.45, .7, 1, 1), 'EarthNG')
  im.SetWindowFontScale(1)
  im.SameLine(0, 22)
  im.SetCursorPosY(im.GetCursorPosY() - 2)
  for _, t in ipairs(TABS) do
    local label = L(t[2], t[3])
    if t[1] == 'missions' and api.missions then
      local n = api.missions.offerCount and api.missions.offerCount() or 0
      if n > 0 then label = label .. ' · ' .. n end
    end
    if choice(api, label .. '##wtab' .. t[1], S.tab == t[1]) then
      if S.tab == t[1] then S.cardOpen = not S.cardOpen else S.tab, S.cardOpen = t[1], true end
    end
    im.SameLine(0, 4)
  end
  -- where the car is, then close at the right
  local place = api.place and api.place(true)
  local closeW = 30
  if place and place ~= '' then
    local tw = im.CalcTextSize(place).x
    local x = w - closeW - 16 - tw
    if x > im.GetCursorPosX() + 20 then
      im.SameLine(x)
      im.TextColored(style and style.muted or im.ImVec4(.7, .7, .7, 1), place)
    end
  end
  im.SameLine(w - closeW - 4)
  if im.Button('×##wclose', im.ImVec2(closeW, 0)) then api.close() end
  if im.IsItemHovered() then im.SetTooltip(L('Закрити (M, Esc)', 'Close (M, Esc)')) end
  im.EndChild()
end

local function drawRouteTab(api, view, theme)
  local im, L = api.im, api.L
  local st = api.routeState and api.routeState()
  if not st or st.state == 'none' then
    im.TextWrapped(L('Маршруту немає. Виберіть місце на мапі або в «Місцях» і натисніть «Вести сюди».',
      'No route. Pick a place on the map or in Places and press Navigate here.'))
  else
    local lines = api.route and api.route()
    if lines then
      im.TextColored(theme.accent, lines[1] or '')
      if lines[2] then im.TextWrapped(lines[2]) end
    end
    if st.leftM then
      im.TextColored(theme.muted, string.format(L('Шлях %s · ~%d хв', 'Route %s · ~%d min'), api.distance(st.leftM),
        max(1, floor(st.leftS / 60 + .5))))
    end
    -- the stops: numbered, each can move up or go
    local stops = api.routeStops and api.routeStops() or {}
    if #stops > 0 then
      im.Separator()
      for k, stop in ipairs(stops) do
        im.TextColored(theme.accent, tostring(k))
        im.SameLine()
        im.TextUnformatted(stop.name or string.format('%.5f, %.5f', stop.lat or 0, stop.lon or 0))
        if #stops > 1 and api.editStops and st.owner == nil then
          im.SameLine(max(im.GetCursorPosX(), M.CARD - 92))
          if k > 1 and im.SmallButton('↑##wup' .. k) then api.editStops('up', k) end
          im.SameLine(M.CARD - 62)
          if im.SmallButton('×##wdel' .. k) then api.editStops('remove', k) end
        end
      end
    end
    if S.stopsBusy then im.TextColored(theme.muted, L('Перевіряю новий шлях…', 'Checking the new route…')) end
    if S.stopsFailed then im.TextColored(theme.warn, L('Новий шлях не знайдено, лишаю попередній', 'No new route found; the old one stays')) end
    im.Separator()
    if im.Button(L('Показати весь шлях', 'Show the whole route') .. '##wfitroute') and view.onFit then view.onFit(S.mapW, S.mapH, 'route') end
    im.SameLine()
    if im.Button(L('Скасувати маршрут', 'Cancel the route') .. '##wroute') then api.clearRoute() end
  end
  -- what a route keeps away from (the same switch as the setting of the pause menu)
  if api.avoidMotorways and api.canNavigate() then
    S.avoidPtr = S.avoidPtr or im.BoolPtr(false)
    S.avoidPtr[0] = api.avoidMotorways() and true or false
    if im.Checkbox(L('Маршрут без автомагістралей', 'Routes avoid motorways') .. '##wavoid', S.avoidPtr) then
      api.setAvoidMotorways(S.avoidPtr[0])
    end
  end
  local driven = api.driven and api.driven()
  if driven and driven.edges > 0 then
    im.TextColored(theme.muted, string.format(L('Проїхано доріг: %.1f км', 'Roads driven: %.1f km'), driven.metres / 1000))
  end
end

-- three samples of the same crossroads, one per theme; a click puts it on (options.set)
local function swatch(api, name, x, y, w, h, selected)
  local im = api.im
  local dl = im.GetWindowDrawList()
  local c = api.themeColours(name)
  local function rect(ax, ay, bx, by, colour, r) im.ImDrawList_AddRectFilled(dl, im.ImVec2(x + ax * w, y + ay * h), im.ImVec2(x + bx * w, y + by * h), colour, r or 0) end
  rect(0, 0, 1, 1, c.land, 4)
  rect(.05, .07, .36, .4, c.built, 2)
  rect(.64, .6, .95, .93, c.green, 2)
  rect(.64, .07, .95, .4, c.water, 2)
  im.ImDrawList_AddLine(dl, im.ImVec2(x, y + h * .5), im.ImVec2(x + w, y + h * .5), c.street, h * .12)
  im.ImDrawList_AddLine(dl, im.ImVec2(x + w * .5, y), im.ImVec2(x + w * .5, y + h), c.street, h * .12)
  for pass = 1, 2 do
    local colour, width = pass == 1 and c.routeRim or c.route, pass == 1 and h * .14 or h * .075
    im.ImDrawList_AddLine(dl, im.ImVec2(x + w * .5, y + h), im.ImVec2(x + w * .5, y + h * .5), colour, width)
    im.ImDrawList_AddLine(dl, im.ImVec2(x + w * .5, y + h * .5), im.ImVec2(x + w * .92, y + h * .5), colour, width)
  end
  im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x + w * .5, y + h * .62), im.ImVec2(x + w * .44, y + h * .8),
    im.ImVec2(x + w * .56, y + h * .8), c.car)
  im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x + w * .92, y + h * .5), h * .07, c.dest)
  im.ImDrawList_AddRect(dl, im.ImVec2(x - 2, y - 2), im.ImVec2(x + w + 2, y + h + 2), selected and c.accent or c.rule, 5, 0,
    selected and 2.5 or 1)
end

local function drawLook(api, theme)
  local im, L = api.im, api.L
  if not api.option then return end
  -- four in a row with their short names (maptheme.lua M.SHORT)
  local themes = {{'site', 'EarthNG', 'EarthNG'}, {'night', 'Ніч', 'Night'}, {'day', 'День', 'Day'}, {'contrast', 'Контраст', 'Contrast'}}
  local current = api.option('mapTheme')
  local gap = 8
  local w = (M.CARD - 32 - (#themes - 1) * gap) / #themes
  local h = w * .66
  local at = im.GetCursorScreenPos()
  for k, t in ipairs(themes) do
    local x = at.x + (k - 1) * (w + gap)
    im.SetCursorScreenPos(im.ImVec2(x, at.y))
    if im.InvisibleButton('##wlook' .. t[1], im.ImVec2(w, h + 22)) then api.setOption('mapTheme', t[1]) end
    swatch(api, t[1], x, at.y, w, h, current == t[1])
    local label = L(t[2], t[3])
    local tw = im.CalcTextSize(label).x
    local scale = min(1, w / max(1, tw))
    im.ImDrawList_AddText1(im.GetWindowDrawList(), im.ImVec2(x + max(0, (w - tw) / 2), at.y + h + 4),
      api.col(1, 1, 1, current == t[1] and 1 or .7), scale < 1 and (label:sub(1, 12) .. '…') or label)
  end
  im.SetCursorScreenPos(im.ImVec2(at.x, at.y + h + 26))
  -- the panel's own theme, the panel or the game's minimap, the photo
  local mini = api.option('minimapTheme')
  im.TextColored(theme.muted, L('Мінікарта', 'Minimap'))
  local function pick(key, value, label)
    -- (five choices of the panel's theme do not fit one row of the card)
    if im.GetCursorPosX() + im.CalcTextSize(label).x + 20 > M.CARD - 12 then im.NewLine() end
    if choice(api, label .. '##wmini' .. key .. value, api.option(key) == value) then api.setOption(key, value) end
    im.SameLine(0, 4)
  end
  pick('minimapTheme', 'inherit', L('Як карта', 'As the map'))
  for _, t in ipairs(themes) do pick('minimapTheme', t[1], L(t[2], t[3]):match('^(%S+)')) end
  im.NewLine()
  pick('earthngMinimap', 'styled', L('Панель EarthNG', "EarthNG's panel"))
  pick('earthngMinimap', 'stock', L('Стокова', "The game's own"))
  im.NewLine()
  if mini == nil then im.NewLine() end
  if api.photo and im.Checkbox(L('Фотопідкладка', 'Map imagery') .. '##wphoto', ptr(im, 'photo', api.photo())) then
    api.setPhoto(S.ptr.photo[0])
  end
  if im.Button(L('Скинути оформлення', 'Reset the look') .. '##wlookreset') and api.resetLook then api.resetLook() end
end

local function drawLayersTab(api, view, theme)
  local im, L = api.im, api.L
  im.TextColored(theme.accent, L('Вигляд', 'Look'))
  drawLook(api, theme)
  im.Separator()
  if im.Checkbox(L('Точки інтересу', 'Points of interest') .. '##wpts', ptr(im, 'points', S.points)) then
    S.points = S.ptr.points[0] and true or false
  end
  if im.Checkbox(L('Де можна висадитися', 'Where you can land') .. '##wcov', ptr(im, 'coverage', S.coverage)) then
    S.coverage = S.ptr.coverage[0] and true or false
  end
  if api.missions and im.Checkbox(L('Місії на мапі', 'Missions on the map') .. '##wmis', ptr(im, 'missions', not S.missionsOff)) then
    S.missionsOff = not S.ptr.missions[0]
  end
  if api.showDriven and im.Checkbox(L('Проїхані дороги', 'Roads driven') .. '##wdriven', ptr(im, 'driven', api.showDriven())) then
    api.setShowDriven(S.ptr.driven[0])
  end
  if im.Checkbox(L('Пауза, поки відкрита мапа', 'Pause while the map is open') .. '##wpause', ptr(im, 'pause', S.pause)) then
    S.pause = S.ptr.pause[0] and true or false
    M.setPause(S.pause)
  end
  if S.points and im.CollapsingHeader1(L('Категорії позначок', 'Marker categories') .. '##wfilter') then drawFilters(api) end
end

-- the floating card: the tab's content, a header to fold it
local function drawCardWindow(api, view, x, y, height)
  local im, L = api.im, api.L
  local theme = themeOf(api, S.style)
  im.SetNextWindowPos(im.ImVec2(x, y), im.Cond_Always)
  local open = S.cardOpen
  -- a short tab's card is as tall as what it says (missions, route); the long lists keep the height
  local fits = open and (S.tab == 'missions' or S.tab == 'route') and im.SetNextWindowSizeConstraints
    and im.WindowFlags_AlwaysAutoResize
  if fits then
    im.SetNextWindowSizeConstraints(im.ImVec2(M.CARD, 60), im.ImVec2(M.CARD, height))
  else
    im.SetNextWindowSize(im.ImVec2(open and M.CARD or 44, open and height or 44), im.Cond_Always)
  end
  local vp = im.GetMainViewport and im.GetMainViewport()
  if vp and im.SetNextWindowViewport then im.SetNextWindowViewport(vp.ID) end
  local flags = im.WindowFlags_NoTitleBar + im.WindowFlags_NoResize + im.WindowFlags_NoMove + im.WindowFlags_NoCollapse
    + im.WindowFlags_NoSavedSettings + (im.WindowFlags_NoDocking or 0) + (fits and im.WindowFlags_AlwaysAutoResize or 0)
  im.Begin('EarthNG##worldcard', nil, flags)
  if not open then
    if im.Button('›##wunfold', im.ImVec2(28, 28)) then S.cardOpen = true end
    if im.IsItemHovered() then im.SetTooltip(L('Розгорнути картку', 'Unfold the card')) end
    im.End()
    return
  end
  if S.tab ~= S.lastTab then im.SetScrollY(0); S.lastTab = S.tab end
  -- the header: the tab's name and fold
  local title
  for _, t in ipairs(TABS) do if t[1] == S.tab then title = L(t[2], t[3]) end end
  if S.tab == 'places' and S.pick then title = L('Картка місця', 'Place card') end
  im.TextColored(theme.accent, title or '')
  im.SameLine(M.CARD - 44)
  if im.SmallButton('‹##wfold') then S.cardOpen = false end
  if im.IsItemHovered() then im.SetTooltip(L('Згорнути картку', 'Fold the card')) end
  im.Separator()
  if S.tab == 'places' then
    if S.pick then
      if im.SmallButton(L('← До списку', '← Back to the list') .. '##wback') then S.pick = nil end
      if S.pick then drawPick(api, view) end
    elseif api.packs then
      M.drawBrowser(api, view, S.browser, function(p) pickPoint(view, p, p.zoom); S.tab = 'places' end)
    end
  elseif S.tab == 'missions' then
    if api.missions and api.missions.drawTab then api.missions.drawTab(api, view, theme, M)
    else im.TextWrapped(L('Місії недоступні', 'Missions are not available')) end
  elseif S.tab == 'route' then
    drawRouteTab(api, view, theme)
  elseif S.tab == 'layers' then
    drawLayersTab(api, view, theme)
  end
  im.End()
end

-- --- the game's pause -----------------------------------------------------------------------
-- taken only when the game ran: a game the player paused stays paused after the map
function M.setPause(on)
  local sta = rawget(_G, 'simTimeAuthority')
  if type(sta) ~= 'table' or type(sta.pause) ~= 'function' then return end
  if on and not S.paused then
    local ok, already = pcall(function() return sta.getPause and sta.getPause() end)
    if ok and already then return end
    if pcall(sta.pause, true) then S.paused = true end
  elseif not on and S.paused then
    pcall(sta.pause, false)
    S.paused = false
  end
end

-- The atlas covers the whole window, so the world behind it is not rendered while it is open
-- (the engine's own switch; its editor's views use it): in the centre of Kyiv a frame is 5 ms
-- instead of 16-35, and that is what makes the map move like a map (24.11). Put back when the
-- map shuts, the level ends or the mod unloads (world.lua).
function M.worldRender(on)
  local set = rawget(_G, 'setRenderWorldMain')
  if type(set) ~= 'function' then return end
  if not on and not S.renderOff then
    if pcall(set, false) then S.renderOff = true end
  elseif on and S.renderOff then
    pcall(set, true)
    S.renderOff = false
  end
end

-- the map is shut (world.lua, every frame it is not open): give the game back
function M.closed()
  M.worldRender(true)
  if S.shown then
    S.shown = false
    M.setPause(false)
  end
end

-- Streamed scenes can carry points even when this area has no map sidecar. Keep
-- them as a fallback under the atlas filters; the shared layout removes duplicates.
local function acceptsPin(poi)
  if not S.points then return false end
  local cat = poi.cat or (poi.kind == 'fuel' and 'service_map' or 'shop_map')
  local style = pins and pins.STYLE[cat]
  if poi.lat and poi.lon and poi.mapCategoryRevision ~= index.revision then
    local e, i = index.find(poi.lat, poi.lon, cat)
    poi.mapCategory = e and index.category(e, i) or cat
    poi.mapCategoryRevision = index.revision
  end
  local category = S.browser.category or 'all'
  return style and not S.off[cat] and not S.off[poi.mapCategory or cat]
    and (not S.browser.pack or (S.packAt and S.packAt(poi.lat, poi.lon) == S.browser.pack))
    and (category == 'all' or category == 'poi' or style.group == category)
end

-- --- the screen -----------------------------------------------------------------------------
-- api (world.lua LIMIT.worldApi): im, col, L, lang(), theme(), pushTheme, popTheme, winguard,
-- planetMap, drawMap(w, h, view), car(), start() -> center, zoom, canLand(lat, lon) -> pack or nil,
-- land(lat, lon), canNavigate(), navigate(lat, lon) -> true when routed, close()
function M.draw(api)
  local im = api.im
  S.packAt = api.packAt
  index.step()
  local view = S.view
  if not view then
    local center, zoom = api.start()
    view = {center = {lat = center.lat, lon = center.lon}, zoom = zoom or 12, follow = false, world = true}
    view.overlay = function(...) overlay(api, ...) end
    view.acceptPin = acceptsPin
    view.onClick = function(lat, lon, place)
      S.tab, S.cardOpen = 'places', true
      if place then
        S.pick = {lat = lat, lon = lon, title = place.name, article = place.article, context = place.context}
      elseif S.hoverE then
        local plat, plon = index.position(S.hoverE, S.hoverI)
        S.pick = {e = S.hoverE, i = S.hoverI, lat = plat, lon = plon}
      elseif api.missions and api.missions.pickAt and api.missions.pickAt(lat, lon, view) then
        S.tab = 'missions'
      else
        S.pick = {lat = lat, lon = lon, title = api.L('Точка на мапі', 'A point on the map')}
      end
    end
    -- the button with the corners: the job's plan, the route, the selection, in that order
    view.onFit = function(w, h, what)
      local box = (what == nil or what == 'plan') and api.missions and api.missions.planBox and api.missions.planBox()
      if not box and what ~= 'plan' then box = api.routeBox and api.routeBox() end
      if box then
        M.fitBox(view, box[1], box[2], box[3], box[4], w or S.mapW, h or S.mapH)
      elseif S.pick then
        local lat, lon = S.pick.lat, S.pick.lon
        if S.pick.e then lat, lon = index.position(S.pick.e, S.pick.i) end
        view.follow = false
        motion.flyTo(view, lat, lon, max(view.zoom, 16), w or S.mapW, h or S.mapH)
      end
    end
    -- the card and the bar keep the names and the markers off the map's covered part
    view.reserve = function(place)
      if S.cardOpen and S.cardBox then place.reserve(S.cardBox[1], S.cardBox[2], S.cardBox[3], S.cardBox[4]) end
    end
    view.planDraw = function(...)
      if api.missions and api.missions.drawPlan and not S.missionsOff then api.missions.drawPlan(api, ...) end
    end
    -- the plan's numbered stops and names, over the points
    view.planTop = function(...)
      if api.missions and api.missions.drawStops and not S.missionsOff then api.missions.drawStops(api, ...) end
    end
    S.view = view
  end
  view.coverage = S.coverage
  view.noPins = not S.points
  view.fitTip = api.L('Показати вибране або весь шлях', 'Show the selection or the whole route')
  if not S.shown then
    S.shown = true
    -- the car's place when the map opens while driving
    -- a job under way or its summary: the Missions tab (M is the mission control)
    if api.missions and api.missions.wantsTab and api.missions.wantsTab() then S.tab, S.cardOpen = 'missions', true end
    -- the car's street at 100 m a bar (zoom 16), or, with a job's plan or a route, all of it
    local car = api.car()
    if car then
      view.center, view.zoom = {lat = car.lat, lon = car.lon}, 16
      S.fitOnOpen = true
    end
    if S.pause then M.setPause(true) end
  end
  M.worldRender(false)
  -- the theme: the map's colours (drawMap), the markers' card, the windows' style
  local look = api.mapLook and api.mapLook() or nil
  view.look = look
  if not colours or colours.look ~= look then M.look = look; makeColours(api.col) end
  local io = im.GetIO()
  local w, h = io.DisplaySize.x, io.DisplaySize.y
  local viewport = im.GetMainViewport and im.GetMainViewport()
  local origin = viewport and viewport.Pos
  if viewport and viewport.Size.x > 0 and viewport.Size.y > 0 then w, h = viewport.Size.x, viewport.Size.y end
  local ox, oy = origin and origin.x or 0, origin and origin.y or 0
  api.pushTheme()
  local pushed, style = pushLook(api)
  S.style = style
  if api.atlasTheme then api.atlasTheme(nil); api.atlasTheme(themeOf(api, style)) end
  im.PushStyleVar2(im.StyleVar_WindowPadding, im.ImVec2(0, 0))
  im.SetNextWindowPos(im.ImVec2(ox, oy), im.Cond_Always)
  im.SetNextWindowSize(im.ImVec2(w, h), im.Cond_Always)
  -- the map's window stays behind the card (it never comes to the front when clicked)
  local flags = im.WindowFlags_NoTitleBar + im.WindowFlags_NoResize + im.WindowFlags_NoMove + im.WindowFlags_NoCollapse
    + im.WindowFlags_NoBringToFrontOnFocus + im.WindowFlags_NoScrollbar + im.WindowFlags_NoScrollWithMouse
  api.winguard.begin(im, 'EarthNG##worldmap', flags)
  im.PopStyleVar()
  local avail = im.GetContentRegionAvail()
  topBar(api, view, avail.x)
  local mapW, mapH = max(1, avail.x), max(1, h - M.TOP - 4)
  S.mapW, S.mapH = mapW, mapH
  if S.fitOnOpen then
    S.fitOnOpen = nil
    local box = api.missions and api.missions.planBox and api.missions.planBox() or (api.routeBox and api.routeBox())
    if box then
      M.fitBox(view, box[1], box[2], box[3], box[4], mapW, mapH)
      motion.finish(view)
      if view.zoom > 16.5 then view.zoom, view.zoomTo, view.zoomSeen = 16.5, 16.5, 16.5 end
    end
  end
  im.SetCursorScreenPos(im.ImVec2(ox, oy + M.TOP))
  local r0x, r0y = ox, oy + M.TOP
  local cardH = mapH - 2 * M.EDGE - 34
  S.cardBox = {r0x + M.EDGE, r0y + M.EDGE, r0x + M.EDGE + (S.cardOpen and M.CARD or 44), r0y + M.EDGE + (S.cardOpen and cardH or 44)}
  view.scaleLeft = 10
  api.drawMap(w, mapH, view)
  local lines = hoverCard(api)
  if lines then
    drawCard(im, im.GetWindowDrawList(), lines, S.hoverX + 18, S.hoverY + 14, r0x + 4, r0y + 4, r0x + w - 4, r0y + mapH - 4)
  end
  -- keys: Esc clears the search first, then shuts; C - to the car; PageUp/PageDown - zoom
  local typing = io.WantTextInput
  if S.browser.escaped then
    S.browser.escaped = false
  elseif im.IsKeyPressed(im.GetKeyIndex(im.Key_Escape)) then
    api.close()
  elseif not typing then
    local car = api.car()
    if car and im.Key_C and im.IsKeyPressed(im.GetKeyIndex(im.Key_C)) then
      view.follow = false
      motion.flyTo(view, car.lat, car.lon, view.zoom, mapW, mapH)
    end
    if im.Key_PageUp and im.IsKeyPressed(im.GetKeyIndex(im.Key_PageUp)) then motion.zoomBy(view, 1) end
    if im.Key_PageDown and im.IsKeyPressed(im.GetKeyIndex(im.Key_PageDown)) then motion.zoomBy(view, -1) end
  end
  im.End()
  drawCardWindow(api, view, r0x + M.EDGE, r0y + M.EDGE, cardH)
  if pushed > 0 then im.PopStyleColor(pushed) end
  if api.atlasTheme then api.atlasTheme(nil) end
  api.popTheme()
end

return M
