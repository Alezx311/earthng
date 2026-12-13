-- Style packs: styles of houses (houses.lua M.styles) and zone presets as data.
--
-- A style pack is one JSON document, from a mod (/earthng/styles/<name>.json) or the player's own
-- folder (settings/earthng/styles/<name>.json):
--   {"schema": "earthng-styles-v1", "title": "...",
--    "styles": {"kyiv_khrushchev_yard": {"walls": "silicate 5 h_brizolit_grey 2", "roofs": "sheet 3",
--                                        "shapes": "gabled 3 hipped 1", "pitch": [25, 35], ...}},
--    "presets": [{"id": "my_suburb", "name": "My suburb", "tags": {"buildings": {...}}, "options": {...}}]}
-- A style mixes the pieces the built-in styles use (every word of its lists is one a built-in
-- style of the same field names, so no material the game lacks is asked for); a pinned house
-- (e2r:style) or a zone's houseStyle names it like a built-in one. Presets join the zone presets
-- of the World Editor tool. The styles reach the tile workers as plain data (options.styles).
--
-- Own textures: "materials": "<file>.json" beside the pack names a materials file of the game's
-- format. Its materials named e2rf_hw_<pack>_<name> (walls) and e2rf_roof_<pack>_<name> (roofs),
-- <pack> the pack file's name, become the words <pack>_<name> of walls and roofs (a mesh's
-- material is 'e2rf_' .. kind, the kind 'hw_' .. word); other names in the file are left out.
local M = {}

M.SCHEMA = 'earthng-styles-v1'
M.MAX_STYLES = 200
M.MAX_PRESETS = 100

-- the fields of a style: 'words' = weighted words ('kind weight ...'), the rest by type
M.FIELDS = {walls = 'words', roofs = 'words', shapes = 'words', win = 'words', door = 'words', plinth = 'words',
  gable = 'word', flat = 'word', pitch = 'range', rim = 'range', chimney = 'share', two = 'share',
  cornice = 'flag', porch = 'flag', attic = 'flag', eave = 'metres'}
M.SHAPES = {gabled = true, hipped = true, ['half-hipped'] = true, flat = true}

local function finite(v) return type(v) == 'number' and v == v and v ~= math.huge and v ~= -math.huge end

-- the words of a weighted list ('a 3 b 2' -> {a, b}), nil when it is not one
local function wordsOf(s)
  if type(s) ~= 'string' or #s > 4000 then return nil end
  local out, expect = {}, 'word'
  for token in s:gmatch('%S+') do
    if expect == 'word' then
      if tonumber(token) then return nil end
      out[#out + 1] = token
      expect = 'weight'
    else
      local w = tonumber(token)
      if not w or w <= 0 or w > 1000 then return nil end
      expect = 'word'
    end
  end
  if expect ~= 'word' or #out == 0 then return nil end
  return out
end
M.wordsOf = wordsOf

-- every word the built-in styles use, by field (and gable/flat's single words)
function M.vocabulary(houses)
  local voc = {}
  for field in pairs(M.FIELDS) do voc[field] = {} end
  for _, style in pairs(houses and houses.styles or {}) do
    if type(style) == 'table' and not rawget(style, 'e2rPack') then
      for field, how in pairs(M.FIELDS) do
        local v = style[field]
        if how == 'words' and type(v) == 'string' then
          for _, w in ipairs(wordsOf(v) or {}) do voc[field][w] = true end
        elseif how == 'word' and type(v) == 'string' then
          voc[field][v] = true
        end
      end
    end
  end
  for k in pairs(M.SHAPES) do voc.shapes[k] = true end
  voc.gable.wall, voc.gable.boards = true, true
  voc.plinth.none = true
  return voc
end

local function styleName(s) return type(s) == 'string' and s:match('^[%a][%w_]*$') ~= nil and #s <= 40 end
M.styleName = styleName

-- A pack's own prefix from its file name: lower-case letters, digits and _
function M.prefixOf(path)
  local stem = tostring(path or ''):match('([^/\\]+)%.json$') or ''
  stem = stem:lower():gsub('[^%w_]', '_')
  return stem ~= '' and stem or nil
end
M.MAX_MATERIALS = 200
-- The materials of a pack's file it may bring (defs: the file's table) and the words they give:
-- {walls = {word = true}, roofs = {...}}, {name = def}
function M.materialWords(defs, prefix)
  local words, keep, n = {walls = {}, roofs = {}}, {}, 0
  if type(defs) ~= 'table' or not prefix then return words, keep end
  for name, def in pairs(defs) do
    if type(name) == 'string' and type(def) == 'table' and n < M.MAX_MATERIALS then
      local wall = name:match('^e2rf_hw_(' .. prefix .. '_[%w_]+)$')
      local roof = name:match('^e2rf_roof_(' .. prefix .. '_[%w_]+)$')
      if wall or roof then
        n = n + 1
        if wall then words.walls[wall] = true else words.roofs[roof] = true end
        local copy = {}
        for k, v in pairs(def) do copy[k] = v end
        copy.name, copy.mapTo = name, name
        keep[name] = copy
      end
    end
  end
  return words, keep
end

-- one style checked against the vocabulary: the style (a copy), or nil and why
function M.checkStyle(def, voc)
  if type(def) ~= 'table' then return nil, 'not an object' end
  local out = {}
  for k, v in pairs(def) do
    local how = M.FIELDS[k]
    if not how then return nil, 'unknown field ' .. tostring(k) end
    if how == 'words' then
      local words = wordsOf(v)
      if not words then return nil, k .. ': not a weighted list' end
      for _, w in ipairs(words) do
        -- '=kind': a plinth of the wall kind named (houses.lua)
        local bare = k == 'plinth' and w:match('^=(.+)$')
        if not (voc[k][w] or (bare and (voc.walls[bare:gsub('^hw_', '')] or voc.plinth[w]))) then
          return nil, k .. ': unknown piece ' .. w
        end
      end
    elseif how == 'word' then
      if type(v) ~= 'string' or not voc[k][v] then return nil, k .. ': unknown piece ' .. tostring(v) end
    elseif how == 'range' then
      if type(v) ~= 'table' or not finite(v[1]) or not finite(v[2]) or v[1] > v[2] or v[1] < 0
          or v[2] > (k == 'pitch' and 70 or 3) then
        return nil, k .. ': bad range'
      end
      v = {v[1], v[2]}
    elseif how == 'share' then
      if not finite(v) or v < 0 or v > 1 then return nil, k .. ': not a share 0-1' end
    elseif how == 'metres' then
      if not finite(v) or v < 0 or v > 2 then return nil, k .. ': not 0-2 m' end
    elseif how == 'flag' then
      if type(v) ~= 'boolean' then return nil, k .. ': not true or false' end
    end
    out[k] = v
  end
  if not out.walls or not out.roofs then return nil, 'a style needs walls and roofs' end
  return out
end

local function plainTags(t)
  if type(t) ~= 'table' then return nil end
  local out, n = {}, 0
  for k, v in pairs(t) do
    n = n + 1
    if n > 100 or type(k) ~= 'string' or type(v) ~= 'string' or #k > 255 or #v > 255 then return nil end
    out[k] = v
  end
  return out
end

-- A document checked: {styles = {name = def}, presets = {...}} or nil and why. houses: houses.lua
-- (its built-in names are taken; their words are the vocabulary).
function M.validate(doc, houses, zoneOptions, own)
  if type(doc) ~= 'table' or doc.schema ~= M.SCHEMA then return nil, 'not an ' .. M.SCHEMA .. ' document' end
  if doc.materials ~= nil and not (type(doc.materials) == 'string' and doc.materials:match('^[%w_%-%.]+%.json$')) then
    return nil, 'materials: a file name beside the pack (.json)'
  end
  local voc = M.vocabulary(houses)
  -- the pack's own materials (M.materialWords) are words of its walls and roofs too
  for field, words in pairs(own or {}) do
    if voc[field] then for w in pairs(words) do voc[field][w] = true end end
  end
  local styles, n = {}, 0
  if doc.styles ~= nil and type(doc.styles) ~= 'table' then return nil, 'styles must be an object' end
  for name, def in pairs(doc.styles or {}) do
    n = n + 1
    if n > M.MAX_STYLES then return nil, 'too many styles' end
    if not styleName(name) then return nil, 'bad style name ' .. tostring(name) end
    local builtin = houses and houses.styles and houses.styles[name]
    if builtin and not rawget(builtin, 'e2rPack') then return nil, name .. ': a built-in style has that name' end
    local style, why = M.checkStyle(def, voc)
    if not style then return nil, name .. ': ' .. why end
    styles[name] = style
  end
  local presets = {}
  if doc.presets ~= nil and type(doc.presets) ~= 'table' then return nil, 'presets must be a list' end
  for i, p in ipairs(doc.presets or {}) do
    if i > M.MAX_PRESETS then return nil, 'too many presets' end
    if type(p) ~= 'table' or not styleName(p.id) or type(p.name) ~= 'string' or #p.name > 80 then
      return nil, 'preset ' .. i .. ': needs an id and a name'
    end
    local out = {id = p.id, name = p.name}
    if p.tags ~= nil then
      if type(p.tags) ~= 'table' then return nil, 'preset ' .. p.id .. ': bad tags' end
      out.tags = {}
      for kind, t in pairs(p.tags) do
        if kind ~= 'buildings' and kind ~= 'roads' and kind ~= 'areas' and kind ~= 'lines' and kind ~= 'points' then
          return nil, 'preset ' .. p.id .. ': bad kind ' .. tostring(kind)
        end
        out.tags[kind] = plainTags(t)
        if not out.tags[kind] then return nil, 'preset ' .. p.id .. ': bad tags' end
        -- (a preset's tags become a zone's or a rule's: the model and the numbers the generator
        -- reads as they are, checked here as in an edit; 'nan' is a number to tonumber)
        local okE, edits = pcall(require, 'ge/extensions/e2r/edits')
        if okE and type(edits) == 'table' and edits.shapeTags and not edits.shapeTags(out.tags[kind]) then
          return nil, 'preset ' .. p.id .. ': ' .. edits.BAD_MODEL
        end
      end
    end
    if p.options ~= nil then
      if type(p.options) ~= 'table' then return nil, 'preset ' .. p.id .. ': bad options' end
      out.options = {}
      for k, v in pairs(p.options) do
        local want = zoneOptions and zoneOptions[k]
        if not want or type(v) ~= want then return nil, 'preset ' .. p.id .. ': bad option ' .. tostring(k) end
        if k == 'houseStyle' and not (styles[v] or (houses and houses.styles and houses.styles[v])) then
          return nil, 'preset ' .. p.id .. ': no style ' .. v
        end
        out.options[k] = v
      end
    end
    if not out.tags and not out.options then return nil, 'preset ' .. p.id .. ': no tags and no options' end
    presets[#presets + 1] = out
  end
  return {styles = styles, presets = presets, title = type(doc.title) == 'string' and doc.title or nil}
end

-- The styles into houses.styles (a copy each, marked as a pack's: a later install replaces it,
-- a built-in style is never replaced). Returns how many went in.
function M.install(styles, houses)
  if type(styles) ~= 'table' or not houses or type(houses.styles) ~= 'table' then return 0 end
  local n = 0
  for name, def in pairs(styles) do
    local cur = houses.styles[name]
    if not cur or rawget(cur, 'e2rPack') then
      local copy = {e2rPack = true}
      for k, v in pairs(def) do copy[k] = v end
      houses.styles[name] = copy
      n = n + 1
    end
  end
  return n
end

return M
