-- Where the player's edits live (edits.lua is what they mean).
--
-- A layer is one earthng-edits-v1 document:
--   settings/earthng/edits/<name>.json      the player's own layers (the editor writes 'mine')
--   /earthng/edits/<name>/edits.json        a shared layer: a zip in mods (earthng_edits_<name>.zip)
-- settings/earthng/edits/layers.json keeps their order and which are off:
--   {"schema": "earthng-edit-layers-v1", "order": ["kyiv-fixes", "mine"], "off": {"kyiv-fixes": true}}
-- A layer not in the order goes after those in it (shared ones first, by name; 'mine' last), so the
-- player's own edits win over a shared layer's edit of the same feature.
local M = {}
local edits = require('ge/extensions/e2r/edits')

M.DIR = 'settings/earthng/edits/'
M.SHARED = '/earthng/edits/'
M.MINE = 'mine'
M.SETTINGS = M.DIR .. 'layers.json'
M.SETTINGS_SCHEMA = 'earthng-edit-layers-v1'

local function name(s) return type(s) == 'string' and s:match('^[%w][%w%-_]*$') ~= nil and #s <= 64 end
M.validName = name

local function exists(path)
  local ok, yes = pcall(function() return FS:fileExists(path) end)
  return ok and yes
end

-- A layer's document. Strict (what the store saves into, restores, shares): any bad edit refuses
-- the document. lenient (what the game loads: a shared layer, a pack's, the player's own made by an
-- older or a newer version): the valid edits are kept and the others left out, so one edit this
-- version cannot read does not cost the player the whole layer. Returns the document (with the kept
-- edits only), nil, and {n, why} when edits were left out: how many and why the first one.
local function readDoc(path, lenient)
  if not exists(path) then return nil, nil end
  local ok, doc = pcall(jsonReadFile, path)
  if not ok or type(doc) ~= 'table' then return nil, 'cannot read ' .. path end
  if lenient then
    local kept, skipped, first = edits.sift(doc)
    if not kept then return nil, path .. ': ' .. tostring(skipped) end
    if skipped == 0 then return doc end
    local out = {}
    for k, v in pairs(doc) do out[k] = v end
    out.edits = kept
    return out, nil, {n = skipped, why = first}
  end
  local list, err = edits.validate(doc)
  if not list then return nil, path .. ': ' .. err end
  return doc
end
M.readDoc = readDoc
-- the line that tells of the edits a layer's file holds and the game left out
function M.skippedText(path, skipped)
  return string.format('%s: %d edit%s left out (the first: %s)', tostring(path), skipped.n, skipped.n == 1 and '' or 's',
    tostring(skipped.why))
end

function M.settings()
  if not exists(M.SETTINGS) then return {schema = M.SETTINGS_SCHEMA, order = {}, off = {}} end
  local ok, doc = pcall(jsonReadFile, M.SETTINGS)
  if not ok or type(doc) ~= 'table' or doc.schema ~= M.SETTINGS_SCHEMA then
    return {schema = M.SETTINGS_SCHEMA, order = {}, off = {}}
  end
  doc.order = type(doc.order) == 'table' and doc.order or {}
  doc.off = type(doc.off) == 'table' and doc.off or {}
  return doc
end

function M.saveSettings(doc)
  doc.schema = M.SETTINGS_SCHEMA
  local ok, saved = pcall(jsonWriteFile, M.SETTINGS, doc, true, nil, true)
  return ok and saved ~= false
end

-- every layer there is: {name, path, shared, doc, error, skipped}, in the order they apply. doc
-- holds the edits that are valid; skipped = {n, why} when the file holds others too.
function M.list()
  local found, out = {}, {}
  local function add(layerName, path, shared)
    if not name(layerName) or found[layerName] then return end
    local doc, err, skipped = readDoc(path, true)
    found[layerName] = {name = layerName, path = path, shared = shared, doc = doc, error = err, skipped = skipped}
  end
  local ok, files = pcall(function() return FS:findFiles(M.DIR, '*.json', 0, false, false) end)
  for _, path in ipairs(ok and files or {}) do
    local base = tostring(path):match('([^/\\]+)%.json$')
    if base and base ~= 'layers' then add(base, M.DIR .. base .. '.json', false) end
  end
  local okS, shared = pcall(function() return FS:findFiles(M.SHARED, 'edits.json', 1, false, false) end)
  for _, path in ipairs(okS and shared or {}) do
    local base = tostring(path):match('/earthng/edits/([^/]+)/edits%.json$')
    if base then add(base, M.SHARED .. base .. '/edits.json', true) end
  end
  local settings = M.settings()
  local placed = {}
  for _, n in ipairs(settings.order) do
    if found[n] and not placed[n] then out[#out + 1] = found[n]; placed[n] = true end
  end
  local rest = {}
  for n, layer in pairs(found) do if not placed[n] then rest[#rest + 1] = layer end end
  table.sort(rest, function(a, b)
    if (a.name == M.MINE) ~= (b.name == M.MINE) then return b.name == M.MINE end
    if a.shared ~= b.shared then return a.shared end
    return a.name < b.name
  end)
  for _, layer in ipairs(rest) do out[#out + 1] = layer end
  for _, layer in ipairs(out) do layer.off = settings.off[layer.name] == true end
  return out
end

-- the layers that apply: {{name, edits}, ...}, and what went wrong: the layers that cannot be read
-- and, for a layer read in part, how many of its edits were left out and why the first
function M.load()
  local layers, errors = {}, {}
  for _, layer in ipairs(M.list()) do
    if layer.error then errors[#errors + 1] = layer.error
    elseif layer.doc and not layer.off then
      layers[#layers + 1] = {name = layer.name, edits = layer.doc.edits or {}, title = layer.doc.title}
      if layer.skipped then errors[#errors + 1] = M.skippedText(layer.path, layer.skipped) end
    end
  end
  return layers, errors
end

function M.path(layerName) return M.DIR .. (layerName or M.MINE) .. '.json' end

-- Copies of a layer as it was: settings/earthng/edits-backup/<layer>-<n>.json, 1 the newest. A
-- save takes a copy of the file it replaces at most every BACKUP_EVERY s (an editing session of an
-- hour leaves the state of every ten minutes, not of every click); a restore takes one first, so
-- it can be undone the same way. A copy is {layer, savedAt, doc}: the folder is outside M.DIR,
-- the list of layers never sees it.
M.BACKUP_DIR = 'settings/earthng/edits-backup/'
M.BACKUPS = 5
M.BACKUP_EVERY = 600
local lastBackup = {}
local function backupPath(layerName, n) return M.BACKUP_DIR .. layerName .. '-' .. n .. '.json' end
function M.backup(layerName, force)
  layerName = layerName or M.MINE
  if not name(layerName) or not exists(M.path(layerName)) then return false end
  local now = os.time()
  if not force and lastBackup[layerName] and now - lastBackup[layerName] < M.BACKUP_EVERY then return false end
  local ok, doc = pcall(jsonReadFile, M.path(layerName))
  if not ok or type(doc) ~= 'table' then return false end
  pcall(function() FS:directoryCreate(M.BACKUP_DIR, true) end)
  for n = M.BACKUPS - 1, 1, -1 do
    local from = backupPath(layerName, n)
    if exists(from) then
      local okR, copy = pcall(jsonReadFile, from)
      if okR and type(copy) == 'table' then pcall(jsonWriteFile, backupPath(layerName, n + 1), copy, true, nil, true) end
    end
  end
  local called, saved = pcall(jsonWriteFile, backupPath(layerName, 1), {layer = layerName, savedAt = now, doc = doc},
    true, nil, true)
  if not called or saved == false then return false end
  lastBackup[layerName] = now
  return true
end

-- the copies there are: {{n, savedAt, count}, ...}, the newest first
function M.backups(layerName)
  layerName = layerName or M.MINE
  local out = {}
  if not name(layerName) then return out end
  for n = 1, M.BACKUPS do
    local path = backupPath(layerName, n)
    if exists(path) then
      local ok, copy = pcall(jsonReadFile, path)
      if ok and type(copy) == 'table' and type(copy.doc) == 'table' then
        out[#out + 1] = {n = n, savedAt = copy.savedAt, count = #(copy.doc.edits or {})}
      end
    end
  end
  return out
end

-- put copy n back in the layer's place (the layer as it is now becomes copy 1 first)
function M.restore(layerName, n)
  layerName = layerName or M.MINE
  if not name(layerName) then return nil, 'bad layer name' end
  local path = backupPath(layerName, tonumber(n) or 0)
  if not exists(path) then return nil, 'no such copy' end
  local ok, copy = pcall(jsonReadFile, path)
  if not ok or type(copy) ~= 'table' or type(copy.doc) ~= 'table' then return nil, 'cannot read ' .. path end
  local valid, why = edits.validate(copy.doc)
  if not valid then return nil, why end
  M.backup(layerName, true)
  pcall(function() FS:directoryCreate(M.DIR, true) end)
  local called, saved = pcall(jsonWriteFile, M.path(layerName), copy.doc, true, nil, true)
  if not called or saved == false then return nil, 'cannot write ' .. M.path(layerName) end
  return #(copy.doc.edits or {})
end

-- The player's layer as it is on disk (an empty one when there is none yet).
function M.read(layerName)
  local path = M.path(layerName)
  local doc, err = readDoc(path)
  if err then return nil, err end
  return doc or {schema = edits.SCHEMA, layer = layerName or M.MINE, edits = {}}
end

-- changes = {put = {edit...}, remove = {id...}}: an edit with an id already there replaces it (in
-- its place), a new one goes last. The whole new document is validated before the engine writes it
-- (a temporary file, then a rename): on any error the file stays as it was.
local function merged(changes, layerName)
  if type(changes) ~= 'table' then return nil, 'nothing to save' end
  local doc, err = M.read(layerName)
  if not doc then return nil, err end
  local list, at = {}, {}
  for i, e in ipairs(doc.edits or {}) do list[i] = e; at[e.id] = i end
  local removed = {}
  for _, id in ipairs(changes.remove or {}) do removed[id] = true end
  for _, e in ipairs(changes.put or {}) do
    if type(e) ~= 'table' then return nil, 'bad edit' end
    if at[e.id] then list[at[e.id]] = e else list[#list + 1] = e; at[e.id] = #list end
  end
  local kept = {}
  for _, e in ipairs(list) do if not removed[e.id] then kept[#kept + 1] = e end end
  doc.edits = kept
  doc.schema, doc.layer = edits.SCHEMA, doc.layer or layerName or M.MINE
  local ok, why = edits.validate(doc)
  if not ok then return nil, why end
  return doc
end
-- would M.apply take these changes: true, or nil and why. Writes nothing (the edit tool asks before
-- it puts a change into its history).
function M.check(changes, layerName)
  local doc, why = merged(changes, layerName)
  if not doc then return nil, why end
  return true
end
function M.apply(changes, layerName)
  local doc, why = merged(changes, layerName)
  if not doc then return nil, why end
  M.backup(layerName)
  pcall(function() FS:directoryCreate(M.DIR, true) end)
  local called, saved = pcall(jsonWriteFile, M.path(layerName), doc, true, nil, true)
  if not called or saved == false then return nil, 'cannot write ' .. M.path(layerName) end
  return #doc.edits
end

-- --- the layers tab (pause menu) -------------------------------------------------------------------

-- the order in force written out whole (a layer that was only placed by the default rule keeps
-- its place from now on)
local function orderNow()
  local names = {}
  for i, layer in ipairs(M.list()) do names[i] = layer.name end
  return names
end

-- turn a layer on or off (it stays on disk)
function M.setOff(layerName, off)
  if not name(layerName) then return nil, 'bad layer name' end
  local settings = M.settings()
  settings.off[layerName] = off and true or nil
  if not M.saveSettings(settings) then return nil, 'cannot write ' .. M.SETTINGS end
  return true
end

-- move a layer by delta places in the order (later layers win)
function M.move(layerName, delta)
  local names = orderNow()
  local at
  for i, n in ipairs(names) do if n == layerName then at = i end end
  if not at then return nil, 'no such layer' end
  local to = math.max(1, math.min(#names, at + (delta or 0)))
  table.remove(names, at)
  table.insert(names, to, layerName)
  local settings = M.settings()
  settings.order = names
  if not M.saveSettings(settings) then return nil, 'cannot write ' .. M.SETTINGS end
  return true
end

M.EXPORT = 'mods/unpacked/'
-- Share a layer of the player's own: its document as a mod folder
-- mods/unpacked/earthng_edits_<as>/earthng/edits/<as>/edits.json (zip that folder to give it to
-- someone: in their mods it is a shared layer). The game mounts it at its next start; the copy is
-- turned off here, where the player's own layer already holds the same edits.
function M.export(layerName, as)
  layerName = layerName or M.MINE
  as = as or layerName
  if not name(layerName) then return nil, 'bad layer name' end
  local title
  if not name(as) then
    -- a name in the player's own letters ("Мій двір"): the folder takes its Latin form
    -- (M.fileName), the layer keeps the name as its title. Nothing that could be a path.
    if type(as) ~= 'string' or #as > 120 or as:find('[/\\:%*%?"<>|%c]') or as:find('..', 1, true) then
      return nil, 'bad layer name'
    end
    title = as
    as = M.fileName(as)
    if not name(as) then return nil, 'bad layer name' end
  end
  local doc, err = readDoc(M.path(layerName))
  if not doc then return nil, err or ('no layer ' .. layerName) end
  local out = {}
  for k, v in pairs(doc) do out[k] = v end
  out.layer = as
  out.title = out.title or title
  local folder = M.EXPORT .. 'earthng_edits_' .. as .. '/earthng/edits/' .. as .. '/'
  pcall(function() FS:directoryCreate(folder, true) end)
  local called, saved = pcall(jsonWriteFile, folder .. 'edits.json', out, true, nil, true)
  if not called or saved == false then return nil, 'cannot write ' .. folder .. 'edits.json' end
  local settings = M.settings()
  settings.off[as] = true
  M.saveSettings(settings)
  return folder
end

-- what the layers tab shows: {name, shared, off, count, error, title} in the order they apply
function M.payload()
  local out = {}
  for i, layer in ipairs(M.list()) do
    out[i] = {name = layer.name, shared = layer.shared, off = layer.off, error = layer.error,
      count = layer.doc and #(layer.doc.edits or {}) or 0, title = layer.doc and layer.doc.title or nil,
      -- the edits of its file this version cannot read (left out; the others apply)
      skipped = layer.skipped and layer.skipped.n or nil, skippedWhy = layer.skipped and layer.skipped.why or nil,
      backups = not layer.shared and M.backups(layer.name) or nil}
  end
  return out
end

-- --- style packs (stylepack.lua) --------------------------------------------------------------------
M.STYLES = {'/earthng/styles/', 'settings/earthng/styles/'}

-- every style pack there is, checked: {styles = {name = def}, presets = {...}, errors = {...}}
function M.loadStyles(houses)
  local stylepack = require('ge/extensions/e2r/stylepack')
  local styles, presets, errors, n = {}, {}, {}, 0
  local materials, m = {}, 0
  local packSets = {}
  local function baseOf(path) return (tostring(path):match('([^/\\]+)$') or tostring(path)):lower() end
  for _, dir in ipairs(M.STYLES) do
    local ok, files = pcall(function() return FS:findFiles(dir, '*.json', 0, false, false) end)
    local list = ok and files or {}
    table.sort(list)
    -- A pack's materials file lies beside it and is a .json too: it is not a pack. (Until 13.12 the
    -- scan read it as one and every landing logged "example.materials.json: not an
    -- earthng-styles-v1 document".) Left out: the files a pack here names in "materials", and any
    -- *.materials.json.
    local docs, theirs = {}, {}
    for _, path in ipairs(list) do
      local okR, doc = pcall(jsonReadFile, path)
      docs[path] = {okR, doc}
      if okR and type(doc) == 'table' and doc.schema == stylepack.SCHEMA and type(doc.materials) == 'string' then
        theirs[doc.materials:lower()] = true
      end
    end
    for _, path in ipairs(list) do
     local base = baseOf(path)
     if not (theirs[base] or base:match('%.materials%.json$')) then
      local okR, doc = docs[path][1], docs[path][2]
      local got, why
      local own
      if okR and type(doc) == 'table' and type(doc.materials) == 'string' and doc.materials:match('^[%w_%-%.]+%.json$') then
        -- the pack's own textures: a materials file beside it (stylepack.materialWords)
        local file = tostring(path):match('^(.*)/[^/]+$') .. '/' .. doc.materials
        local okM, defs = pcall(jsonReadFile, file)
        local words, keep = stylepack.materialWords(okM and defs, stylepack.prefixOf(path))
        own = words
        for name, def in pairs(keep) do materials[name] = def; m = m + 1 end
        if not okM or type(defs) ~= 'table' then errors[#errors + 1] = tostring(file) .. ': cannot read' end
      end
      if okR and type(doc) == 'table' then got, why = stylepack.validate(doc, houses, edits.ZONE_OPTIONS, own)
      else why = 'cannot read' end
      if got then
        for name, def in pairs(got.styles) do styles[name] = def; n = n + 1 end
        for _, p in ipairs(got.presets) do presets[#presets + 1] = p end
        -- a pack's object sets (edits.checkSet), each named '<title or file>: <set>'
        for i, set in ipairs(type(doc.sets) == 'table' and doc.sets or {}) do
          local okSet, whySet = edits.checkSet(set)
          if okSet then packSets[#packSets + 1] = okSet
          else errors[#errors + 1] = tostring(path) .. ': set ' .. i .. ': ' .. tostring(whySet) end
        end
      else
        errors[#errors + 1] = tostring(path) .. ': ' .. tostring(why)
      end
     end
    end
  end
  return {styles = n > 0 and styles or nil, presets = presets, errors = errors, materials = m > 0 and materials or nil,
    sets = packSets}
end

-- Object sets (edits.checkSet): the player's in settings/earthng/sets/<name>.json, a mod's in
-- /earthng/sets/; and those of the style packs (loadStyles). {set, path, own} by name.
M.SETS = {'/earthng/sets/', 'settings/earthng/sets/'}
M.SETS_DIR = 'settings/earthng/sets/'
-- The file name of a set or a shared layer named s: Latin letters, digits, - and _. Cyrillic by its
-- Latin form (translit.lua: "Двір на Прилужній" -> dvir_na_pryluzhnii). A name with letters that
-- have no Latin form here (or none at all) takes six hex digits of the name's own hash as well, so
-- two such names are two files. (Until 13.12 every letter outside ASCII became '_': "Двір" had no
-- file name at all, "Двір 1" and "Сад 1" were both 1.json.)
function M.fileName(s)
  s = tostring(s or '')
  local okT, translit = pcall(require, 'ge/extensions/e2r/translit')
  local latin = s
  if okT and type(translit) == 'table' and translit.latin then
    local okL, text = pcall(translit.latin, s)
    if okL and type(text) == 'string' then latin = text end
  end
  local out = latin:lower():gsub('[^%w%-_]+', '_')
  out = out:gsub('^[_%-]+', '')
  out = out:gsub('_+$', '')
  out = out:sub(1, 52)
  if latin:find('[\128-\255]') then
    local h = 5381
    for k = 1, #s do h = (h * 33 + s:byte(k)) % 16777216 end
    out = (out ~= '' and out .. '_' or 'n_') .. string.format('%06x', h)
  end
  return out ~= '' and out or nil
end
function M.listSets(extra)
  local out = {}
  for _, dir in ipairs(M.SETS) do
    local ok, files = pcall(function() return FS:findFiles(dir, '*.json', 0, false, false) end)
    local list = ok and files or {}
    table.sort(list)
    for _, path in ipairs(list) do
      local okR, doc = pcall(jsonReadFile, path)
      local set = okR and edits.checkSet(doc)
      if set then out[#out + 1] = {set = set, path = path, own = dir == M.SETS_DIR} end
    end
  end
  for _, set in ipairs(extra or {}) do out[#out + 1] = {set = set} end
  return out
end
function M.saveSet(set)
  local ok, why = edits.checkSet(set)
  if not ok then return nil, why end
  local file = M.fileName(ok.name)
  if not file then return nil, 'a set needs a name' end
  local path = M.SETS_DIR .. file .. '.json'
  local okW, saved = pcall(jsonWriteFile, path, ok, true, nil, true)
  if not okW or saved == false then return nil, 'cannot write ' .. path end
  return path
end

return M
