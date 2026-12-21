-- Offline base map of the picker: Natural Earth 1:10m (public domain) as 256 px tiles made by
-- earthng/build_basemap.py, and city/country labels drawn here (crisp, in the UI language).
-- No network or companion is required. Without the tiles (a dev build) the 1:110m coastline
-- is drawn as lines instead.
local M = {}
local imguiUtils = require('ui/imguiUtils')
local catalog = require('ge/extensions/e2r/mapCatalog')
local location = require('ge/extensions/e2r/location')

local ROOT = '/earthng/planet/basemap/'
local TEX_MAX, LOADS_PER_FRAME = 400, 6
M.SEA = {170 / 255, 211 / 255, 223 / 255}

local index        -- {maxZoom, tiles = {['z/x/y'] = file}} or false
local labels       -- {places, countries} with buckets
local baseLabels, labelRevision = nil, -1
local guide
local tex, texN, frame, loads = {}, 0, 0, 0
local coast
local photoRoot = '/earthng/planet/photos/'
local sheets, photoTex = nil, {}
local packSheets, photoSignature = {}, ''
-- where a photograph was drawn this frame (screen rectangles): the names over it are light
local photoRects, photoCount = {}, 0

-- --- tiles ---------------------------------------------------------------------------------------
local function loadIndex()
  if index ~= nil then return index end
  index = false
  if FS:fileExists(ROOT .. 'index.json') then
    local ok, d = pcall(jsonReadFile, ROOT .. 'index.json')
    if ok and type(d) == 'table' and type(d.tiles) == 'table' then
      index = d
      if type(d.sea) == 'table' then M.SEA = {d.sea[1] / 255, d.sea[2] / 255, d.sea[3] / 255} end
    end
  end
  return index
end

function M.available() return loadIndex() and true or false end

-- the texture of a tile; nil while not loaded, false for the open sea (no file)
local function texture(z, x, y, load)
  local file = index.tiles[z .. '/' .. x .. '/' .. y]
  if not file then return false end
  local t = tex[file]
  if t then t.used = frame; return t end
  if not load or loads >= LOADS_PER_FRAME then return nil end
  loads = loads + 1
  local ok, obj = pcall(imguiUtils.texObj, ROOT .. 't/' .. file .. '.png')
  if not ok or not obj then return false end
  obj.used = frame
  tex[file], texN = obj, texN + 1
  if texN > TEX_MAX then
    -- forget the least recently drawn half
    local list = {}
    for k, v in pairs(tex) do list[#list + 1] = {k, v.used} end
    table.sort(list, function(p, q) return p[2] < q[2] end)
    local drop = math.floor(#list / 2)
    for k = 1, drop do tex[list[k][1]] = nil end
    texN = #list - drop
  end
  return obj
end

-- Tiles of the whole level nearest the view's zoom (the deepest one past it) stretched to the
-- view: the zoom is a real number (mapmotion.lua), so a tile is 181 to 362 px on the screen, and
-- past the deepest level one tile covers several screen tiles. Edges are whole pixels, the same
-- for both neighbours, so no seam shows between them. A tile still loading shows the part of a
-- loaded ancestor.
local tileA, tileB, tileU, tileV
local function drawTiles(im, dl, r0, width, height, x0, y0, z, white)
  local zb = math.max(0, math.min(math.floor(z + .5), index.maxZoom or 7))
  local n = 2 ^ zb
  local ts = 256 * 2 ^ (z - zb)
  local floor = math.floor
  tileA, tileB = tileA or im.ImVec2(0, 0), tileB or im.ImVec2(0, 0)
  tileU, tileV = tileU or im.ImVec2(0, 0), tileV or im.ImVec2(1, 1)
  local a, b, u, v = tileA, tileB, tileU, tileV
  for tx = floor(x0 / ts), floor((x0 + width) / ts) do
    for ty = math.max(0, floor(y0 / ts)), math.min(n - 1, floor((y0 + height) / ts)) do
      a.x, a.y = floor(r0.x + tx * ts - x0 + .5), floor(r0.y + ty * ts - y0 + .5)
      b.x, b.y = floor(r0.x + (tx + 1) * ts - x0 + .5), floor(r0.y + (ty + 1) * ts - y0 + .5)
      local x = tx % n
      local t = texture(zb, x, ty, true)
      if t then
        u.x, u.y, v.x, v.y = 0, 0, 1, 1
        im.ImDrawList_AddImage(dl, t.texId, a, b, u, v, white)
      elseif t == nil then
        for k = 1, zb do
          local f = 2 ^ k
          local parent = texture(zb - k, floor(x / f), floor(ty / f), false)
          if parent then
            u.x, u.y = (x % f) / f, (ty % f) / f
            v.x, v.y = u.x + 1 / f, u.y + 1 / f
            im.ImDrawList_AddImage(dl, parent.texId, a, b, u, v, white)
            break
          elseif parent == false then break end
        end
      end
    end
  end
end

-- The offline photo sheets share the basemap's Web Mercator coordinates. Clip in
-- world pixels first: even a deep zoom only submits a viewport-sized quad, and
-- resizing a window changes the crop without moving or stretching the imagery.
local function drawPhotos(im, dl, r0, width, height, x0, y0, z, col)
  if not sheets then
    sheets = {}
    if FS:fileExists(photoRoot .. 'index.json') then
      local ok, data = pcall(jsonReadFile, photoRoot .. 'index.json')
      if ok and type(data) == 'table' then sheets = data end
    end
  end
  local world, x1, y1 = 256 * 2 ^ z, x0 + width, y0 + height
  local credits, lastCredit, reads = nil, nil, 0
  photoCount = 0
  for k = 1, #sheets + #packSheets do
    local sheet = k <= #sheets and sheets[k] or packSheets[k - #sheets]
    -- A sheet comes in over half a zoom level and stays a level past its last one, under the
    -- finer sheets that come in over it there: the picture never drops to the chart between
    -- two levels of a pyramid (build_area_photos.plan).
    local shade = math.min(1, z - sheet.minZoom + .5)
    if shade > 0 and z < sheet.maxZoom + 1.5 then
      local b = sheet.box
      local top, bottom = b[2] * world, b[4] * world
      local cy0, cy1 = math.max(top, y0), math.min(bottom, y1)
      if cy1 > cy0 and bottom - top >= 2 and (b[3] - b[1]) * world >= 2 then
        for wrap = math.floor(x0 / world), math.floor(x1 / world) do
          local left, right = (wrap + b[1]) * world, (wrap + b[3]) * world
          local cx0, cx1 = math.max(left, x0), math.min(right, x1)
          if cx1 > cx0 then
            local path = (sheet.root or photoRoot) .. sheet.file
            local t = photoTex[path]
            if t == nil and reads < 2 then
              reads = reads + 1
              local ok, obj = pcall(imguiUtils.texObj, path)
              t = ok and obj or false
              photoTex[path] = t
            end
            if t then
              t.used = frame
              -- a sheet stretched far past its pixels is a blur of blocks: from 5 screen pixels
              -- a texel it gives way to the chart under it, down to a third (a street map with
              -- the colour of the land), and the names over it are the chart's again
              local texel = (right - left) / (sheet.px or 512)
              local soft = texel <= 5 and 1 or math.max(.34, 1 - (texel - 5) / 16)
              local tint = col(1, 1, 1, .92 * shade * soft)
              if shade * soft > .6 then
                photoCount = photoCount + 1
                local rect = photoRects[photoCount]
                if not rect then rect = {}; photoRects[photoCount] = rect end
                rect[1], rect[2], rect[3], rect[4] = r0.x + cx0 - x0, r0.y + cy0 - y0, r0.x + cx1 - x0, r0.y + cy1 - y0
              end
              im.ImDrawList_AddImage(dl, t.texId,
                im.ImVec2(r0.x + cx0 - x0, r0.y + cy0 - y0), im.ImVec2(r0.x + cx1 - x0, r0.y + cy1 - y0),
                im.ImVec2((cx0 - left) / (right - left), (cy0 - top) / (bottom - top)),
                im.ImVec2((cx1 - left) / (right - left), (cy1 - top) / (bottom - top)), tint)
              if lastCredit ~= sheet.credit then
                credits = credits and credits .. ' / ' .. sheet.credit or sheet.credit
                lastCredit = sheet.credit
              end
            end
          end
        end
      end
    end
  end
  -- Large sheets from a previous area should not stay resident for the whole drive.
  for file, t in pairs(photoTex) do
    if t and frame - t.used > 120 then photoTex[file] = nil end
  end
  return credits
end

-- --- the coastline fallback ------------------------------------------------------------------
-- Rings as flat {lon, lat, ...} pieces with their bounds, prepared once.
local CHUNK = 64

local function prepare(raw)
  local out = {}
  for _, ring in ipairs(raw or {}) do
    local first = 1
    while first < #ring do
      local last = math.min(#ring, first + CHUNK)
      local flat, w, s, e, n = {}, math.huge, math.huge, -math.huge, -math.huge
      for k = first, last do
        local p = ring[k]
        flat[#flat + 1], flat[#flat + 2] = p[1], p[2]
        w, s, e, n = math.min(w, p[1]), math.min(s, p[2]), math.max(e, p[1]), math.max(n, p[2])
      end
      out[#out + 1] = {flat = flat, box = {w, s, e, n}}
      first = last
    end
  end
  return out
end

local function drawCoast(im, dl, r0, width, height, view, merc, col, x0, y0, north, south)
  if not coast then coast = prepare(jsonReadFile('/earthng/planet/coastline.json')) end
  local span = width / (256 * 2 ^ view.zoom) * 360
  local lo, hi = math.max(-180, view.center.lon - span), math.min(180, view.center.lon + span)
  local color = col(0.18, 0.3, 0.27, 0.85)
  for _, ring in ipairs(coast) do
    local b = ring.box
    if b[2] <= north and b[4] >= south and ((b[1] <= hi and b[3] >= lo) or b[3] - b[1] > 180) then
      local flat = ring.flat
      local px, py = merc(flat[2], flat[1], view.zoom)
      local plon = flat[1]
      for k = 3, #flat - 1, 2 do
        local lon = flat[k]
        local x, y = merc(flat[k + 1], lon, view.zoom)
        if math.abs(lon - plon) < 180 and math.max(px, x) >= x0 and math.min(px, x) <= x0 + width then
          im.ImDrawList_AddLine(dl, im.ImVec2(r0.x + px - x0, r0.y + py - y0), im.ImVec2(r0.x + x - x0, r0.y + y - y0), color, 1)
        end
        px, py, plon = x, y, lon
      end
    end
  end
end

-- --- labels --------------------------------------------------------------------------------------
-- labels.json: places [lat, lon, minZoom, en, uk, capital, population], countries [lat, lon,
-- minZoom, en, uk]. Places sit in 5-degree buckets so a view looks at its own few hundred.
local BUCKET = 5
local function bucketKey(lat, lon) return math.floor(lat / BUCKET) * 1000 + math.floor(lon / BUCKET) end

function M.articles()
  return guide or {}
end

local function loadLabels()
  if labels and labelRevision == catalog.revision then return labels end
  if not baseLabels and FS:fileExists(ROOT .. 'labels.json') then
    local ok, d = pcall(jsonReadFile, ROOT .. 'labels.json')
    if ok and type(d) == 'table' then baseLabels = d end
  end
  baseLabels = baseLabels or {places = {}, countries = {}}
  local places, buckets = catalog.places(), {}
  for _, p in ipairs(baseLabels.places or {}) do places[#places + 1] = p end
  for _, a in ipairs(M.articles()) do
    places[#places + 1] = {a.lat, a.lon, a.minZoom, a.title.en, a.title.uk, 0, 0, 'article', article = a}
  end
  table.sort(places, function(a, b)
    if a[3] ~= b[3] then return a[3] < b[3] end
    if (a[7] or 0) ~= (b[7] or 0) then return (a[7] or 0) > (b[7] or 0) end
    if a[1] ~= b[1] then return a[1] < b[1] end
    if a[2] ~= b[2] then return a[2] < b[2] end
    if a[4] ~= b[4] then return a[4] < b[4] end
    return (a.context or '') < (b.context or '')
  end)
  for k, p in ipairs(places) do
    p.order = k
    local key = bucketKey(p[1], p[2])
    buckets[key] = buckets[key] or {}
    table.insert(buckets[key], p)
  end
  labels = {places = places, countries = baseLabels.countries or {}, buckets = buckets}
  labelRevision = catalog.revision
  return labels
end

function M.update(countries)
  catalog.step(countries)
  local roots = {}
  for _, c in ipairs(countries or {}) do
    if c.available then
      local root = '/earthng/countries/' .. c.id .. '/'
      roots[#roots + 1] = root
      for _, r in ipairs(c.regions or {}) do
        if r.section then roots[#roots + 1] = root .. 'sections/' .. r.id .. '/' end
      end
    end
  end
  table.sort(roots)
  local signature = table.concat(roots, '|')
  if signature == photoSignature then return end
  photoSignature, packSheets, photoTex, guide = signature, {}, {}, {}
  labels, labelRevision = nil, nil
  for _, packRoot in ipairs(roots) do
    if FS:fileExists(packRoot .. 'guide.json') then
      local ok, data = pcall(jsonReadFile, packRoot .. 'guide.json')
      if ok and type(data) == 'table' then
        for _, article in ipairs(data) do
          if type(article) == 'table' and type(article.lat) == 'number' and type(article.lon) == 'number'
            and type(article.minZoom) == 'number' and type(article.title) == 'table' then
            guide[#guide + 1] = article
          end
        end
      end
    end
    local root = packRoot .. 'photos/'
    if FS:fileExists(root .. 'index.json') then
      local ok, data = pcall(jsonReadFile, root .. 'index.json')
      if ok and type(data) == 'table' then
        for _, sheet in ipairs(data) do
          if type(sheet) == 'table' and type(sheet.file) == 'string' and not sheet.file:find('[/\\]')
            and type(sheet.box) == 'table' and #sheet.box == 4 and type(sheet.minZoom) == 'number'
            and type(sheet.maxZoom) == 'number' then
            sheet.root = root
            packSheets[#packSheets + 1] = sheet
          end
        end
      end
    end
  end
  -- Coarse coverage first; a rebuilt county takes precedence over a country sheet.
  table.sort(packSheets, function(a, b)
    local aw, bw = a.box[3] - a.box[1], b.box[3] - b.box[1]
    if aw ~= bw then return aw > bw end
    return a.root .. a.file < b.root .. b.file
  end)
end

-- the settlements for the line of where the car is, indexed once for each set of labels
local settlements, settlementsOf
function M.settlements()
  local set = loadLabels()
  if settlementsOf ~= set then settlements, settlementsOf = location.index(set.places), set end
  return settlements
end

-- a country's name in the UI language: the labels know both, a pack has its title
local countryNames, countryNamesOf
-- packs titled in English that are no country of the planet's labels (proving_ground.TITLE)
local OWN_TITLES = {['Proving ground · Point Nemo'] = 'Полігон · точка Немо'}
function M.countryName(title, lang)
  if lang == 'en' then return title end
  if OWN_TITLES[title] then return OWN_TITLES[title] end
  local set = loadLabels()
  if countryNamesOf ~= set then
    countryNames, countryNamesOf = {}, set
    for _, c in ipairs(set.countries) do countryNames[c[4]] = c[5] end
  end
  return countryNames[title] or title
end
function M.revision() return catalog.revision end

-- lower case for Latin and Cyrillic (string.lower knows ASCII only): А-Я, Ѐ-Џ (Є, І, Ї), Ґ
local function cyrLower(c)
  local a, b = c:byte(1, 2)
  if a == 0xD0 and b >= 0x90 and b <= 0x9F then return string.char(0xD0, b + 0x20) end
  if a == 0xD0 and b >= 0xA0 and b <= 0xAF then return string.char(0xD1, b - 0x20) end
  if a == 0xD0 and b >= 0x80 and b <= 0x8F then return string.char(0xD1, b + 0x10) end
  if a == 0xD2 and b == 0x90 then return string.char(0xD2, 0x91) end
  return c
end
function M.lower(text)
  return (text:lower():gsub('[\208\210][\128-\191]', cyrLower))
end

local function normalize(text)
  return M.lower(text or ''):gsub('’', "'"):gsub('ʼ', "'"):gsub('`', "'"):gsub('%s+', ' '):gsub('^%s+', ''):gsub('%s+$', '')
end

-- the named points of the packs (pois.tsv) whose name contains the text, any case; the nearest
-- to `near` ({lat, lon}) first among equally good names
function M.searchPois(text, limit, near, pack, accepts)
  return catalog.searchPois(normalize(text), limit, near, pack, accepts)
end

function M.packPlaces(id) return catalog.packPlaces(id) end

-- places whose name contains the text (any case), the biggest first
local lastQuery, lastFound
function M.search(text, lang, limit, pack, settlements)
  local l = loadLabels()
  local needle = normalize(text)
  if needle == '' then return {} end
  local key = table.concat({needle, lang, tostring(limit), pack or '', tostring(settlements), labelRevision}, ':')
  if key == lastQuery then return lastFound end
  if not l.lowered then
    for _, list in ipairs({l.places, l.countries}) do
      for _, p in ipairs(list) do
        p.en, p.uk, p.aliases = normalize(p[4]), normalize(p[5]), normalize(p[9])
      end
    end
    l.lowered = true
  end
  local out = {}
  local places = pack and catalog.packPlaces(pack) or l.places
  for kind, list in ipairs({places, not pack and not settlements and l.countries or {}}) do
    for _, p in ipairs(list) do
      local score
      for _, value in ipairs({p.uk, p.en, p.aliases}) do
        local at = value:find(needle, 1, true)
        if at then score = math.min(score or 3, value == needle and 0 or at == 1 and 1 or 2) end
      end
      if score and (not settlements or not p.article) then
        out[#out + 1] = {name = lang == 'en' and p[4] or p[5], lat = p[1], lon = p[2], pop = p[7] or 0,
          kind = kind == 2 and 'country' or p[8] or 'city', context = p.context, score = score, article = p.article,
          zoom = p.article and 16 or kind == 2 and math.max(3, math.min(7, math.floor(p[3] + 2))) or p[8] == 'city' and 12 or 14}
      end
    end
  end
  table.sort(out, function(a, b)
    if a.score ~= b.score then return a.score < b.score end
    if (a.context ~= nil) ~= (b.context ~= nil) then return a.context ~= nil end
    if a.pop ~= b.pop then return a.pop > b.pop end
    if a.name ~= b.name then return a.name < b.name end
    if a.lat ~= b.lat then return a.lat < b.lat end
    return a.lon < b.lon
  end)
  local found = {}
  for _, p in ipairs(out) do
    local duplicate = false
    for _, q in ipairs(found) do
      if p.name == q.name and p.kind == q.kind and math.abs(p.lat - q.lat) < .08 and math.abs(p.lon - q.lon) < .08 then duplicate = true; break end
    end
    if not duplicate then found[#found + 1] = p end
    if #found >= (limit or 20) then break end
  end
  lastQuery, lastFound = key, found
  return found
end

local function onPhoto(x, y)
  for k = 1, photoCount do
    local r = photoRects[k]
    if x >= r[1] and x <= r[3] and y >= r[2] and y <= r[4] then return true end
  end
  return false
end
M.onPhoto = onPhoto

-- a name's width, measured once (every measure is a call into the engine)
local nameWidths, nameCount = {}, 0
local function nameWidth(im, text)
  local w = nameWidths[text]
  if not w then
    nameCount = nameCount + 1
    if nameCount > 6000 then nameWidths, nameCount = {}, 1 end
    w = im.CalcTextSize(text).x
    nameWidths[text] = w
  end
  return w
end

local placed, labelMin, labelMax = {}
local function free(x0, y0, x1, y1)
  if labelMin and (x0 < labelMin.x or y0 < labelMin.y or x1 > labelMax.x or y1 > labelMax.y) then return false end
  for _, r in ipairs(placed) do
    if x0 < r[3] and x1 > r[1] and y0 < r[4] and y1 > r[2] then return false end
  end
  placed[#placed + 1] = {x0, y0, x1, y1}
  return true
end

-- (the game's GetFont wrapper needs arguments it does not document: no font sizes here)
local HALO = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}}
local function haloText(im, dl, x, y, text, color, halo)
  for _, d in ipairs(HALO) do im.ImDrawList_AddText1(dl, im.ImVec2(x + d[1], y + d[2]), halo, text) end
  im.ImDrawList_AddText1(dl, im.ImVec2(x, y), color, text)
end

-- reserve screen areas (pins, the car, controls) before the labels are placed
function M.reserve(x0, y0, x1, y1) placed[#placed + 1] = {x0, y0, x1, y1} end
-- takes the area when nothing placed covers it yet
function M.place(x0, y0, x1, y1) return free(x0, y0, x1, y1) end
function M.beginLabels(r0, r1) placed, labelMin, labelMax = {}, r0, r1 end

-- A cell has the same winner wherever its pixels land in a window. Collect whole cells,
-- including the neighbours of the visible area, and reuse the plan during a short pan.
local function cityPlan(view, labels, z, x0, y0, width, height, merc, unmerc)
  local cw, ch = 96, 36
  local left, top = math.floor(x0 / cw) - 1, math.floor(y0 / ch) - 1
  local right, bottom = math.floor((x0 + width) / cw) + 1, math.floor((y0 + height) / ch) + 1
  local plan = view.cityPlan
  if plan and plan.rev == labelRevision and plan.z == z and left >= plan.left and top >= plan.top
    and right <= plan.right and bottom <= plan.bottom then return plan.list end
  left, right, top, bottom = left - 2, right + 2, top - 2, bottom + 2
  local north, west = unmerc(left * cw, top * ch, z)
  local south, east = unmerc((right + 1) * cw, (bottom + 1) * ch, z)
  local cells = {}
  for bl = math.floor(south / BUCKET), math.floor(north / BUCKET) do
    for bo = math.floor(math.max(-180, west) / BUCKET), math.floor(math.min(180, east) / BUCKET) do
      for _, p in ipairs(labels.buckets[bl * 1000 + bo] or {}) do
        if p[3] <= z + 0.6 and p[1] <= north and p[1] >= south and p[2] >= west and p[2] <= east then
          local x, y = merc(p[1], p[2], z)
          local key = math.floor(y / ch) * 2000000 + math.floor(x / cw)
          local prev = cells[key]
          if not prev or (p.article and not prev.p.article) or
            ((not p.article) == (not prev.p.article) and p.order < prev.p.order) then
            cells[key] = {p = p, x = x, y = y}
          end
        end
      end
    end
  end
  local list = {}
  for _, v in pairs(cells) do list[#list + 1] = v end
  table.sort(list, function(a, b)
    if (not a.p.article) ~= (not b.p.article) then return a.p.article ~= nil end
    return a.p.order < b.p.order
  end)
  view.cityPlan = {rev = labelRevision, z = z, left = left, top = top, right = right, bottom = bottom, list = list}
  return list
end

function M.drawLabels(im, dl, r0, width, height, view, merc, unmerc, col, lang, mouse)
  local l = loadLabels()
  -- the names are planned at the whole level nearest the zoom and stretched with the map
  -- (mapmotion.lua): a zoom on its way does not plan them anew every frame
  local z = math.floor(view.zoom + .5)
  local f = 2 ^ (view.zoom - z)
  local cx, cy = merc(view.center.lat, view.center.lon, z)
  local x0, y0 = cx - width / f / 2, cy - height / f / 2
  local name = lang == 'en' and 4 or 5
  local white, ink, inkCountry = col(1, 1, 1, 0.95), col(.10, .17, .20), col(.25, .23, .34)
  local dark = col(.03, .05, .06, .92)   -- the rim of a name on a photograph
  -- a theme's ink and halo for the names on the chart (view.labelInk/labelHalo, maptheme.lua)
  if view.labelInk then ink, inkCountry, white = view.labelInk, view.labelInk, view.labelHalo or white end
  if view.photo == false then photoCount = 0 end
  local fontSize = im.GetFontSize() or 13
  local hovered
  if z <= 7 then
    for _, c in ipairs(l.countries) do
      if c[3] <= z + 1.5 then
        local x, y = merc(c[1], c[2], z)
        x, y = r0.x + (x - x0) * f, r0.y + (y - y0) * f
        if x > r0.x - 100 and x < r0.x + width + 100 and y > r0.y and y < r0.y + height then
          local tw = nameWidth(im, c[name])
          if free(x - tw / 2 - 4, y - fontSize / 2 - 2, x + tw / 2 + 4, y + fontSize / 2 + 2) then
            if onPhoto(x, y) then haloText(im, dl, x - tw / 2, y - fontSize / 2, c[name], white, dark)
            else haloText(im, dl, x - tw / 2, y - fontSize / 2, c[name], inkCountry, white) end
          end
        end
      end
    end
  end
  for _, v in ipairs(cityPlan(view, l, z, x0, y0, width / f, height / f, merc, unmerc)) do
    local p = v.p
    local x, y = r0.x + (v.x - x0) * f, r0.y + (v.y - y0) * f
    if x >= r0.x and x < r0.x + width and y >= r0.y and y <= r0.y + height then
      local text = p[name]
      local tw, th = nameWidth(im, text), fontSize
      local r = p.article and 5 or p[6] == 1 and 4 or 2.5
      local lx, ly = x + (p.article and 17 or r + 6), y - th / 2
      local named = lx + tw + 3 <= r0.x + width and ly >= r0.y + 2 and ly + th + 2 <= r0.y + height
        and free(lx - 2, ly - 2, lx + tw + 3, ly + th + 2)
      local dot = free(x - r - 1.5, y - r - 1.5, x + r + 1.5, y + r + 1.5)
      if dot then
        im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), r + 1.5, white)
        if p[6] == 1 then
          im.ImDrawList_AddCircle(dl, im.ImVec2(x, y), r, ink, 12, 1.5)
        else
          im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y), r, p.article and col(.06, .40, .39) or ink)
        end
      end
      if named then
        if p.article then
          im.ImDrawList_AddRectFilled(dl, im.ImVec2(lx - 2, ly - 2), im.ImVec2(lx + tw + 3, ly + th + 2), col(.04, .24, .25, .94), 3)
          im.ImDrawList_AddText1(dl, im.ImVec2(lx, ly), white, text)
        elseif onPhoto(x, y) then
          haloText(im, dl, lx, ly, text, white, dark)
        else
          haloText(im, dl, lx, ly, text, ink, white)
        end
      end
      if mouse and (dot or named) and mouse.x >= (dot and x - r - 2 or lx - 2) and mouse.x <= (named and lx + tw or x + r + 2)
        and mouse.y >= ly - 2 and mouse.y <= ly + th + 2 then
        hovered = {name = text, lat = p[1], lon = p[2], article = p.article, context = p.context}
      end
    end
  end
  return hovered
end

-- the sea, then the land tiles (or the coastline fallback)
function M.draw(im, dl, r0, width, height, view, merc, unmerc, col)
  frame, loads = frame + 1, 0
  -- view.sea {r, g, b} and view.tint (an engine colour the chart's tiles are multiplied by): the
  -- atlas's theme (maptheme.lua); without them the chart's own colours
  local sea = view.sea or M.SEA
  im.ImDrawList_AddRectFilled(dl, r0, im.ImVec2(r0.x + width, r0.y + height), col(sea[1], sea[2], sea[3]))
  local cx, cy = merc(view.center.lat, view.center.lon, view.zoom)
  local x0, y0 = cx - width / 2, cy - height / 2
  if loadIndex() then
    drawTiles(im, dl, r0, width, height, x0, y0, view.zoom, view.tint or col(1, 1, 1))
  else
    local north = unmerc(x0, y0, view.zoom)
    local south = unmerc(x0, y0 + height, view.zoom)
    drawCoast(im, dl, r0, width, height, view, merc, col, x0, y0, north, south)
  end
  if view.photo ~= false then
    return drawPhotos(im, dl, r0, width, height, x0, y0, view.zoom, col)
  end
end

return M
