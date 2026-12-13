-- The EarthNG edit tool: the window, the mouse and the keys. Its host is the World Editor
-- (editor/earthngEdit.lua: Window > EarthNG edit, an edit mode) or the game itself
-- (editplay.lua: "Edit this place" from the pause menu, no F11). The host gives a window, a
-- history for Ctrl+Z and a notice; the rest is here, the same in both.
--
-- Click the world: the tool picks the pack's feature there and the window shows its tags. Drag a
-- handle on its points (a road's ends stay: they are junctions), Alt+click its edge for a new
-- point, right-click a point to take it away, drag the feature's body to move it. A ready set
-- ("what should be here") or the quick fields change its look; Apply writes. Every change goes at
-- once into the player's layer (editstore.lua). The tiles it touches are built again together when
-- the player says ("Build the changes", Ctrl+Enter): "Collect changes" is on from the start, and
-- until then every change stands in the world as an outline (the staged layer, below). With it off
-- they are built a moment after the last change (DEBOUNCE).
--
-- The logic is edittool.lua (tests run it without the game).
local M = {}
local tool = require('ge/extensions/e2r/edittool')
local store = require('ge/extensions/e2r/editstore')
local native = require('ge/extensions/e2r/native')
local edits = require('ge/extensions/e2r/edits')
local LEVEL = 'e2r_world'

local im
local ffi
local S = {
  hits = nil,        -- what the last click found: edits.pick's list
  at = nil,          -- {x, y, z} of the click
  chosen = 1,        -- which of the hits the inspector shows
  fields = {},       -- key -> imgui text buffer of the quick fields and tag rows
  tags = nil,        -- the tags the inspector edits (a copy of the shown feature's)
  drawAs = nil,      -- an area's or line's kind chosen in 'Draw as'
  newKey = nil, newValue = nil,
  message = nil, messageAt = 0,
  hover = nil,       -- the feature under the mouse (drawn thin before a click)
  hoverAt = 0,
  mode = 'pick',     -- pick | zone | ground | draw | brush | paint (and redraw, from Pick)
  ring = {},         -- the points drawn so far, {x, y, z}
  preset = 1,        -- which of edittool.PRESETS the zone takes
  force = false,     -- the zone's tags over the features' own
  styles = nil,      -- the styles of houses, for the Style field
  ground = {mode = 1, level = nil, dz = 1, falloff = 10, kind = 'meadow', roads = true}, -- the Ground panel
  grade = {za = nil, zb = nil, width = 8, falloff = 6, roads = true}, -- Level a road
  clear = {trees = true, props = true}, -- Clear here: what goes
  draw = {choice = 1, levels = nil}, -- the Draw panel: which of edittool.DRAW, the levels of a building
  moving = nil,      -- the hit a Move waits a click for
  redraw = nil,      -- the hit the Redraw mode draws again
  handles = nil,     -- the chosen feature's handles ({x, y, z, fixed}), closed = a ring
  closed = false,
  hoverHandle = nil, -- the handle under the mouse
  press = nil,       -- the left button's press: {sx, sy, x, y, z, handle, body, alt, ctrl, shift}
  drag = nil,        -- what a drag moves: {what = 'handle'|'body'|'box'|'brush'|'paint', ...}
  ghost = nil,       -- the outline a drag would leave (drawn until it is written)
  brush = {mode = 1, radius = tool.BRUSH.radius, softness = tool.BRUSH.softness, rate = tool.BRUSH.rate},
  stroke = nil,      -- the brush stroke being laid
  paint = nil,       -- the paint brush's set and what it has painted so far
  search = nil,      -- the ready sets' search text buffer
  recent = {},       -- the ids of the ready sets used last
  clip = nil,        -- a copied look: {kind, look}
  selection = nil,   -- more than one feature: {hits}
  hold = true,       -- collect changes, build the tiles when the player says
  pending = 0,       -- changes written since the tiles were last built again
  staged = {},       -- the changes not standing in the world yet, by edit id (the staged layer)
  shapes = {},       -- the outline of every edit written in this session, by id
  building = nil,    -- {at, n, left}: the tiles of the last build that are not standing yet
  rebuildAt = nil,   -- when the tiles go to be built again (DEBOUNCE after the last change)
  updating = nil,    -- {n, at}: tiles sent to be built again
  framed = false,    -- the host runs the tool every frame (else a change builds at once: tests)
  actions = 0,
}
M.state = S
M.DEBOUNCE = .3
M.HOVER_EVERY = .12

-- the host: {name, history(name, undo, redo), notify(text), begin(title) -> open, finish()}
M.host = nil

local function inLevel()
  return type(getCurrentLevelIdentifier) == 'function' and getCurrentLevelIdentifier() == LEVEL
end
M.inLevel = inLevel
local function clock() return os.clock and os.clock() or 0 end

local function world() return extensions and extensions.e2r_world end

-- --- the language of the window (the mod's: world.lang) ---------------------------------------
local UK = {
  ['Pick'] = 'Вибір', ['Zone'] = 'Зона', ['Ground'] = 'Земля', ['Draw'] = 'Малювати', ['Brush'] = 'Пензель',
  ['Paint'] = 'Стиль пензлем',
  ['Click a building, road, area, fence or point in the world.'] = 'Клацніть будинок, дорогу, ділянку, паркан чи точку у світі.',
  ['Pick in the world (edit mode)'] = 'Вибирати у світі (режим редагування)',
  ['Apply'] = 'Застосувати', ['Hide'] = 'Сховати', ['Reset fields'] = 'Скинути поля', ['Move'] = 'Перенести',
  ['Click the new place...'] = 'Клацніть нове місце...', ['Redraw'] = 'Перемалювати', ['New variant'] = 'Інший варіант',
  ['Tags'] = 'Теги', ['Add tag'] = 'Додати тег', ['Details'] = 'Докладно', ['What should be here'] = 'Що тут має бути',
  ['Search'] = 'Пошук', ['Turn left'] = 'Повернути ліворуч', ['Turn right'] = 'Повернути праворуч',
  ['Levels +'] = 'Поверх +', ['Levels -'] = 'Поверх -', ['Copy look'] = 'Копіювати вигляд', ['Paste look'] = 'Вставити вигляд',
  ['Select similar nearby'] = 'Вибрати схожі поруч', ['Your edits here'] = 'Ваші правки тут', ['Remove'] = 'Прибрати',
  ['Nothing of the map here.'] = 'Тут нічого з карти.', ['Here'] = 'Тут',
  ['Collect changes, build them together'] = 'Накопичувати зміни й застосувати разом',
  ['Build the changes now'] = 'Застосувати зміни зараз', ['Updating tiles: '] = 'Оновлюю тайли: ',
  ['The changes stand as outlines until they are built.'] = 'До застосування зміни показано контурами.',
  ['Building tiles: '] = 'Перебудовую тайли: ',
  ['Only for (key=value, * any, empty none)'] = 'Лише для (ключ=значення, * будь-яке, порожньо — немає)',
  ['For the whole map (a rule)'] = 'Для всієї карти (правило)',
  ['Save zone'] = 'Зберегти зону', ['Undo point'] = 'Прибрати точку', ['Clear'] = 'Очистити', ['Preset'] = 'Набір',
  ["Over the features' own tags"] = 'Поверх власних тегів об\'єктів', [' point(s)'] = ' точ.',
  ['Save ground'] = 'Зберегти землю', ['Do'] = 'Дія', ['Soft edge (m)'] = 'М\'який край (м)', ['By (m)'] = 'На (м)',
  ['Set kept: %s (%d items)'] = 'Набір збережено: %s (%d об’єктів)', [', %d not drawn by you left out'] = ', %d не ваших пропущено',
  ['Placed: %s'] = 'Поставлено: %s', ['Set name'] = 'Назва набору', ['Keep as a set'] = 'Зберегти як набір',
  ['No object sets yet: select what you drew in Pick and keep it as a set.'] = 'Наборів ще немає: виділіть намальоване у «Вибрати» і збережіть як набір.',
  ['Object set'] = 'Набір об’єктів', ['Turn, degrees'] = 'Поворот, градуси', ['Place it'] = 'Поставити',
  ['Click where %s goes. Ctrl+wheel turns it.'] = 'Клацніть, де стоятиме %s. Ctrl+коліщатко повертає.', ['Done'] = 'Готово',
  ['Roads follow the ground'] = 'Дороги йдуть за землею', ['Fine (a 6 m lattice)'] = 'Дрібно (ґратка 6 м)', ["Height (m, blank: the points' mean)"] = 'Висота (м, порожньо: середня точок)',
  ['Width, m'] = 'Ширина, м', ['Depth by the bank, m'] = 'Глибина біля берега, м',
  ['Water level over the sea, m (empty: from the ground)'] = 'Рівень води над морем, м (порожньо: за землею)',
  ['Save'] = 'Зберегти', ['Levels'] = 'Поверхи', ['Shape file'] = 'Файл моделі', ['Save shape'] = 'Зберегти форму',
  ['Cancel'] = 'Скасувати', ['Radius (m)'] = 'Радіус (м)', ['Softness'] = 'М\'якість', ['Strength'] = 'Сила',
  ['Selected: '] = 'Вибрано: ', ['Apply to all'] = 'Застосувати до всіх', ['Hide all'] = 'Сховати всі',
  ['Clear selection'] = 'Зняти вибір',
  ['Click the corners of the district in the world, then save the zone.'] = 'Клацніть кути району у світі й збережіть зону.',
  ['Click the corners of the patch of ground in the world, then save.'] = 'Клацніть кути ділянки землі у світі й збережіть.',
  ['Choose what to draw and click its corners (or its line) in the world.'] = 'Виберіть, що малювати, і клацніть кути (чи лінію) у світі.',
  ['Hold the left button over the ground: each stroke is one edit.'] = 'Ведіть із затиснутою лівою кнопкою по землі: кожен мазок — одна правка.',
  ['Choose a set and sweep over the buildings with the left button held.'] = 'Виберіть набір і ведіть по будинках із затиснутою лівою кнопкою.',
  ['Drag a point to move it, Alt+click an edge for a new one, right-click a point to take it away; drag the body to move it.']
    = 'Тягніть точку, Alt+клік по краю додає точку, правий клік прибирає; тягніть сам об\'єкт, щоб перенести.',
  ['Level a road'] = 'Вирівняти дорогу', ['Clear here'] = 'Очистити тут',
  ['Click the two ends of the stretch of road, then save: an even slope between them.']
    = 'Клацніть два кінці відрізка дороги й збережіть: між ними буде рівний ухил.',
  ['Height at the first end (m)'] = 'Висота на першому кінці (м)', ['Height at the second end (m)'] = 'Висота на другому кінці (м)',
  ['Width (m)'] = 'Ширина (м)', ['Save the slope'] = 'Зберегти ухил',
  ['Click the corners of the place to clear, choose what goes, then save.']
    = 'Клацніть кути місця, виберіть, що прибрати, і збережіть.',
  ['Trees, bushes, grass'] = 'Дерева, кущі, трава', ['Props and poles'] = 'Дрібниці й стовпи', ['Fences'] = 'Паркани',
  ['Buildings'] = 'Будинки', ['Save the clearing'] = 'Зберегти очищення',
  ['Open this place in the OSM editor'] = 'Відкрити це місце в редакторі OSM',
  ['Shift+wheel: width or levels, Ctrl+wheel: class or roof'] = 'Shift+колесо: ширина чи поверхи, Ctrl+колесо: клас чи дах',
}
local function lang()
  local w = world()
  local ok, l = pcall(function() return w and w.lang and w.lang() end)
  return ok and l or 'en'
end
local function L(text)
  if lang() == 'uk' then return UK[text] or text end
  return text
end
M.L = L

local function say(text)
  S.message, S.messageAt = text, clock()
  local host = M.host
  if host and host.notify then host.notify(text)
  elseif editor and editor.showNotification then editor.showNotification('EarthNG: ' .. text) end
  if type(log) == 'function' then log('I', 'e2r_editui', text) end
end
M.say = say

local function toGeo(x, y) return native.toGeo(x, y) end
local function project(lat, lon) return native.localPoint(lat, lon) end

-- --- writing and building again ----------------------------------------------------------------

-- The staged layer (9.12, the user: a change should be seen at once, not after its tiles are built
-- again; collect the changes, then build them with one button). Every change written and not yet
-- standing in the world is drawn as an outline over it: amber while it waits for the build, blue
-- while its tiles are being built again, red for an edit taken away. Until 9.12 a dragged shape's
-- outline went in the frame it was written (M.refresh), seconds before its tile changed.
M.STAGED = {waiting = {1, .78, .1, .95}, building = {.3, .75, 1, .9}, removed = {1, .3, .2, .9},
  most = 90,         -- s a build's outlines stay at the most (a tile nobody is near is never built)
  plain = 4}         -- s they stay when the world cannot say what is still being built
-- Pure but for the ground's height: the outline of an edit in the frame, a list of {pts, closed};
-- nil for an edit that has no place (a rule).
function M.stagedParts(e, heightAt)
  local prep = type(e) == 'table' and edits.prep[e.op]
  if not prep then return nil end
  local out = {}
  if not pcall(prep, e, out, project) or out.rule then return nil end
  local parts = {}
  local function add(pts, closed)
    local ring = {}
    for k, p in ipairs(pts) do ring[k] = {p[1], p[2], heightAt and heightAt(p[1], p[2]) or 0} end
    parts[#parts + 1] = {pts = ring, closed = closed}
  end
  if out.ring then add(out.ring, #out.ring >= 3) end
  if out.line then add(out.line, false) end
  if out.pos then
    local ring = {}
    for k = 0, 11 do
      local a = k / 12 * 2 * math.pi
      ring[#ring + 1] = {out.pos[1] + math.cos(a) * 1.5, out.pos[2] + math.sin(a) * 1.5}
    end
    add(ring, true)
  end
  if out.from and out.to then add({out.from, out.to}, false) end
  -- (a change of tags, a hidden feature: the box of what it changes)
  if #parts == 0 and out.box then
    local b = out.box
    add({{b[1], b[2]}, {b[3], b[2]}, {b[3], b[4]}, {b[1], b[4]}}, true)
  end
  return #parts > 0 and parts or nil
end

local function stage(changes)
  for _, e in ipairs(changes.put or {}) do
    if e.id then
      local parts = M.stagedParts(e, M.groundAt) or S.shapes[e.id]
      S.shapes[e.id] = parts
      S.staged[e.id] = parts and {parts = parts, state = 'waiting'} or nil
    end
  end
  for _, id in ipairs(changes.remove or {}) do
    local parts = S.shapes[id]
    S.staged[id] = parts and {parts = parts, state = 'waiting', removed = true} or nil
  end
end

-- how many changes stand as outlines (the window's line, tests)
function M.stagedCount()
  local n = 0
  for _ in pairs(S.staged) do n = n + 1 end
  return n
end

-- every frame: the outlines of a build go once its tiles stand
local function stagedStep()
  local B = S.building
  if not B then return end
  local w = world()
  local age = clock() - B.at
  local over
  if w and w.editsBuilding then
    B.left = w.editsBuilding()
    over = B.left == 0 or age > M.STAGED.most
  else
    over = age > M.STAGED.plain
  end
  if not over then return end
  for id, st in pairs(S.staged) do
    if st.state == 'building' then S.staged[id] = nil end
  end
  S.building = nil
end
M.stagedStep = stagedStep

-- the tiles the written changes touch built again now
function M.flush()
  S.rebuildAt = nil
  if S.pending == 0 then return 0 end
  S.pending = 0
  local w = world()
  local n = w and w.editsChanged and w.editsChanged() or 0
  if n > 0 then
    S.updating = {n = n, at = clock()}
    S.building = {at = clock(), n = n, left = n}
    for _, st in pairs(S.staged) do st.state = 'building' end
  else
    -- (nothing built reaches them, or the changes undid each other)
    S.staged, S.building = {}, nil
  end
  M.refresh()
  return n
end

-- Write changes ({put, remove}) into the player's layer; the tiles they touch are built again at
-- once (no frame loop: tests), when the player says (hold), or DEBOUNCE s after the last change.
-- Until then the game reads them (native.stageEdits: what the tool picks is the map with them) and
-- they stand as outlines.
local function write(changes)
  local ok, err = store.apply(changes)
  if not ok then say('not saved: ' .. tostring(err)); return false end
  S.pending = S.pending + 1
  if not S.framed then return true, M.flush() end
  stage(changes)
  if native.stageEdits then pcall(native.stageEdits) end
  if not S.hold then S.rebuildAt = clock() + M.DEBOUNCE end
  return true, 0
end
M.write = write

-- A change with its undo in the host's history (it runs at once). changes may be a list of puts
-- (one undo for all of them: a multi-selection, a paint stroke).
local function history(name, undo, redo)
  S.actions = S.actions + 1
  local host = M.host
  if host and host.history then return host.history('EarthNG: ' .. name, undo, redo) end
  if editor and editor.history and editor.history.commitAction then
    -- (data that differs every time: the history drops an action equal to the one before it)
    editor.history:commitAction('EarthNG: ' .. name, {n = S.actions}, undo, redo)
  else
    redo()
  end
end
-- A change the store will not take is said so and is not a step of the history: commit and
-- commitMany return false, and the caller says nothing more. (Until 13.12 the refused change still
-- made an undo step, and the caller's "New street" came over "not saved" at once.)
local function refused(change)
  if not store.check then return false end
  local ok, why = store.check(change)
  if ok then return false end
  say('not saved: ' .. tostring(why))
  return true
end
local function commit(name, put, old, removeOnly)
  local doChange = removeOnly and {remove = {removeOnly.id}} or {put = {put}}
  local undoChange = removeOnly and {put = {removeOnly}} or tool.undoOf(put, old)
  if refused(doChange) then return false end
  local wrote
  history(name, function() write(undoChange); M.refresh() end, function() wrote = write(doChange); M.refresh() end)
  return wrote ~= false
end
M.commit = commit
-- many edits as one change: puts {edit}, olds {edit or nil} in the same order
local function commitMany(name, puts, olds)
  if #puts == 0 then return false end
  local undoPut, undoRemove = {}, {}
  for k, p in ipairs(puts) do
    if olds[k] then undoPut[#undoPut + 1] = olds[k] else undoRemove[#undoRemove + 1] = p.id end
  end
  if refused({put = puts}) then return false end
  local wrote
  history(name, function() write({put = undoPut, remove = undoRemove}); M.refresh() end,
    function() wrote = write({put = puts}); M.refresh() end)
  return wrote ~= false
end
M.commitMany = commitMany

-- --- picking -----------------------------------------------------------------------------------

local function setHandles(hit)
  if hit and hit.feature then S.handles, S.closed = tool.handlesOf(hit.kind, hit.feature)
  else S.handles, S.closed = nil, false end
end

function M.pickAt(x, y, z)
  local hits, err = native.featuresAt(x, y, 4)
  if not hits then say('cannot read the map here: ' .. tostring(err)); return nil end
  S.hits, S.at, S.chosen, S.selection = hits, {x, y, z}, 1, nil
  M.choose(1)
  return hits
end

function M.choose(n)
  S.chosen = n
  local hit = S.hits and S.hits[n]
  S.tags, S.drawAs, S.fields = {}, nil, {}
  if hit then
    for k, v in pairs(hit.feature.tags or {}) do S.tags[k] = v end
    S.drawAs = hit.feature.kind
  end
  setHandles(hit)
end

local function chosen() return S.hits and S.hits[S.chosen] end
M.chosen = chosen

-- Read the same point again (after a change was written: the tile there is being built again).
function M.refresh()
  if S.at then
    local keep = chosen()
    local kind, id = keep and keep.kind, keep and tostring(keep.feature.id)
    local hits = native.featuresAt(S.at[1], S.at[2], 4)
    if hits then
      S.hits = hits
      local n = 1
      for k, h in ipairs(hits) do if h.kind == kind and tostring(h.feature.id) == id then n = k end end
      M.choose(n)
    end
  end
  S.ghost = nil
end

-- The extent of the whole area or line a hit is a part of (the pack cuts them at its cells'
-- edges: edits.CLIP), in the frame; nil for anything else. The parts near the click come with the
-- hit (hit.whole); while the box ends on a line the cells are cut along, the next cell is read for
-- its parts, WHOLE_CELLS cells at the most.
M.WHOLE_CELLS = 24
function M.wholeBox(hit)
  local id = edits.wholeId(hit.kind, hit.feature)
  if not id or not hit.whole then return nil end
  local box = {hit.whole[1], hit.whole[2], hit.whole[3], hit.whole[4]}
  if not edits.clipped(box) or not native.featuresIn then return box end
  local key, s = hit.kind .. '|' .. id, edits.CLIP.cell
  local seen, left, grew = {}, M.WHOLE_CELLS, true
  while grew and left > 0 do
    grew = false
    local i0, i1, j0, j1 = math.floor(box[1] / s), math.floor(box[3] / s), math.floor(box[2] / s), math.floor(box[4] / s)
    for i = i0, i1 do
      for j = j0, j1 do
        local k = i .. '_' .. j
        if not seen[k] and left > 0 then
          seen[k], left = true, left - 1
          -- (a window inside the cell: with the map's own 60 m round it, this cell alone is read)
          local hits = native.featuresIn({i * s + 60, j * s + 60, i * s + s - 60.5, j * s + s - 60.5})
          local w = hits and edits.wholes(hits)
          w = w and w[key]
          if w and (w[1] < box[1] or w[2] < box[2] or w[3] > box[3] or w[4] > box[4]) then
            box = {math.min(box[1], w[1]), math.min(box[2], w[2]), math.max(box[3], w[3]), math.max(box[4], w[4])}
            grew = true
          end
        end
      end
    end
  end
  return box
end
-- An edit of a whole area or line (its tags, hiding it) with the box of all its parts, so every
-- tile that holds one takes the edit. (Until 13.12 the box was the clicked part's: a wood made a
-- meadow stayed a wood in the next cell's tiles.) old: the edit it replaces; its tiles stay in.
local function widen(put, old, hit)
  local t = put and put.target
  if not t or not hit or not (hit.kind == 'areas' or hit.kind == 'lines') or not t.id or t.id:find(':', 1, true) then
    return put
  end
  local box = {t.box[1], t.box[2], t.box[3], t.box[4]}
  local function take(la0, lo0, la1, lo1)
    box = {math.min(box[1], la0, la1), math.min(box[2], lo0, lo1), math.max(box[3], la0, la1), math.max(box[4], lo0, lo1)}
  end
  local b = M.wholeBox(hit)
  if b then
    local la0, lo0 = toGeo(b[1], b[2])
    local la1, lo1 = toGeo(b[3], b[4])
    if la0 and la1 then take(la0, lo0, la1, lo1) end
  end
  local ob = old and old.target and old.target.box
  if ob then take(ob[1], ob[2], ob[3], ob[4]) end
  -- (a target's box is under 0.2 x 0.3 degrees: of a larger feature, what lies round the click)
  box[1], box[3] = math.max(box[1], t.at[1] - .099), math.min(box[3], t.at[1] + .099)
  box[2], box[4] = math.max(box[2], t.at[2] - .149), math.min(box[4], t.at[2] + .149)
  t.box = box
  return put
end
M.widen = widen

-- the tag edit of one hit with the tags now (nil when nothing changed), and the edit it replaces
local function tagPut(doc, hit, now, drawAs)
  local own = tool.ownEdit(doc, hit.feature)
  if own then
    local put, why = tool.ownTagEdit(own, now, drawAs ~= hit.feature.kind and drawAs or nil)
    return put, own, why
  end
  local put, old, why = tool.tagEdit(doc, hit.kind, hit.feature, now, toGeo, drawAs)
  return widen(put, old, hit), old, why
end

function M.applyTags()
  local hit = chosen()
  if not hit then return end
  local doc, err = store.read()
  if not doc then say(err); return end
  local drawAs = (hit.kind == 'areas' or hit.kind == 'lines' or hit.kind == 'points') and S.drawAs or nil
  local put, old, why = tagPut(doc, hit, S.tags, drawAs)
  if why then say(why); return end
  if not put then say('nothing changed'); return end
  if commit('change ' .. tool.KIND_NAMES[hit.kind]:lower(), put, old) then say(tool.describe(put)) end
end

function M.hide()
  local hit = chosen()
  if not hit then return end
  local doc, err = store.read()
  if not doc then say(err); return end
  local own = tool.ownEdit(doc, hit.feature)
  if own then M.removeEdit(own); return end
  local put, why = tool.hideEdit(doc, hit.kind, hit.feature, toGeo)
  if not put then say(why); return end
  if commit('hide ' .. tool.KIND_NAMES[hit.kind]:lower(), widen(put, nil, hit), nil) then say(tool.describe(put)) end
end

function M.removeEdit(e)
  if commit('remove edit', nil, nil, e) then say('removed: ' .. tool.describe(e)) end
end

-- a ready set laid on the chosen feature (or on every selected one) and applied
function M.applyChoice(choice)
  S.recent = tool.remember(S.recent, choice.id)
  if S.selection then
    -- (a set is for one kind: of a selection of several kinds, the features of that kind take it.
    -- Until 13.12 a road's set went onto the selected buildings too.)
    M.applyToSelection(function(tags, kind) return kind == choice.kind and tool.withChoice(tags, choice) or nil end,
      'set ' .. choice.en:lower())
    return
  end
  local hit = chosen()
  if not hit or hit.kind ~= choice.kind then return end
  S.tags = tool.withChoice(S.tags, choice)
  S.fields = {}
  M.applyTags()
end

-- levels of the chosen building one up or down, written at once
function M.levels(delta)
  local hit = chosen()
  if not hit or hit.kind ~= 'buildings' then return end
  S.tags['building:levels'] = tool.levelsBy(S.tags, hit.feature.height, delta)
  S.tags.height = nil
  S.fields = {}
  M.applyTags()
end

function M.newVariant()
  local hit = chosen()
  if not hit or hit.kind ~= 'buildings' then return end
  S.tags['e2r:seed'] = tostring(math.random(1, 999999))
  S.fields = {}
  M.applyTags()
end

-- Ctrl+C / Ctrl+V: the chosen feature's look copied, and laid on another of its kind
function M.copyLook()
  local hit = chosen()
  if not hit then return end
  S.clip = {kind = hit.kind, look = tool.lookOf(hit.kind, hit.feature.tags)}
  say('look copied')
end
function M.pasteLook()
  local clip = S.clip
  if not clip then return end
  if S.selection then
    M.applyToSelection(function(tags, kind) return kind == clip.kind and tool.withLook(kind, tags, clip.look) or nil end, 'paste look')
    return
  end
  local hit = chosen()
  if not hit or hit.kind ~= clip.kind then say('the copied look is of another kind'); return end
  S.tags = tool.withLook(hit.kind, S.tags, clip.look)
  S.fields = {}
  M.applyTags()
end

-- Ctrl+D: a copy of a feature the player drew, 10 m along x
function M.duplicate()
  local hit = chosen()
  if not hit then return end
  local doc = store.read()
  local own = doc and tool.ownEdit(doc, hit.feature)
  if not own or own.op ~= 'add' or own.kind == 'roads' then say('only a feature you drew can be copied'); return end
  -- beside the feature, not over it: its own width along x and 2 m more (10 m lay a copy of a
  -- 20 m house half inside the house: in game, 13.12)
  local f = hit.feature
  local x0, x1 = math.huge, -math.huge
  for _, q in ipairs((f.rings and f.rings[1]) or f.points or (f.pos and {f.pos}) or {}) do
    x0, x1 = math.min(x0, q[1]), math.max(x1, q[1])
  end
  local pts = tool.moved(hit.kind, f, math.max(10, x1 > x0 and x1 - x0 + 2 or 0), 0)
  if not pts then return end
  local e = tool.deepCopy(own)
  e.id = tool.uuid()
  local put = select(1, tool.shapeEdit({edits = {e}}, hit.kind, {tags = {['e2r:edit'] = e.id}}, pts, toGeo))
  if put and commit('copy ' .. tool.KIND_NAMES[hit.kind]:lower(), put, nil) then say(tool.describe(put)) end
end

-- --- object sets (edittool makeSet/placeSet, editstore listSets/saveSet) ------------------------

function M.saveSet(name)
  local doc = store.read()
  local set, n = tool.makeSet(doc, S.selection and S.selection.hits or (chosen() and {chosen()}), name, project)
  if not set then say(n); return end
  local path, why = store.saveSet(set)
  if not path then say(why); return end
  S.sets = nil
  say(string.format(L('Set kept: %s (%d items)'), set.name, #set.items) .. (n > 0 and string.format(L(', %d not drawn by you left out'), n) or ''))
end

function M.sets()
  if not S.sets then S.sets = store.listSets(native.packSets and native.packSets()) end
  return S.sets
end

function M.placeSet(x, y)
  local P = S.place
  if not (P and P.set) then return end
  local puts, why = tool.placeSet(P.set, x, y, P.yaw or 0, toGeo)
  if not puts then say(why); return end
  if commitMany('place ' .. P.set.name, puts, {}) then say(string.format(L('Placed: %s'), P.set.name)) end
end

-- --- the multi-selection ----------------------------------------------------------------------

-- the features whose middle lies in the box (x0, y0)-(x1, y1), of the kind given or any
function M.selectBox(x0, y0, x1, y1, kind)
  local lx, hx, ly, hy = math.min(x0, x1), math.max(x0, x1), math.min(y0, y1), math.max(y0, y1)
  local hits, err = native.featuresIn({lx, ly, hx, hy})
  if not hits then say(tostring(err)); hits = {} end
  local out = {}
  for _, h in ipairs(hits) do
    -- (areas are left out of a box of any kind: the land under everything would come with it)
    if (kind and h.kind == kind) or (not kind and h.kind ~= 'areas') then out[#out + 1] = h end
  end
  S.selection = #out > 0 and {hits = out} or nil
  return out
end

-- the features near the chosen one of its kind and type (building=*, highway=*...)
M.SIMILAR = {buildings = 'building', roads = 'highway', areas = 'landuse', lines = 'barrier', points = 'natural'}
function M.selectSimilar(radius)
  local hit = chosen()
  if not hit then return {} end
  local key = M.SIMILAR[hit.kind]
  local want = hit.feature.tags and hit.feature.tags[key]
  local cx, cy = tool.middle(hit.kind, hit.feature)
  -- (the features whose middle lies within the radius. Until 13.12 this asked what lies AT the
  -- middle within the radius, and an area lies at a point only when it holds it: no other area
  -- was ever similar.)
  local r = math.min(radius or 100, 500)
  local hits = native.featuresIn and native.featuresIn({cx - r, cy - r, cx + r, cy + r}) or native.featuresAt(cx, cy, r) or {}
  local out = {}
  for _, h in ipairs(hits) do
    local have = (h.feature.tags or {})[key]
    -- (a feature without that tag, a wood by natural=wood, a park: those the generator draws as
    -- the same kind. Until 13.12 "similar" to it was every feature without the tag: a pond, a
    -- beach and a car park with the wood.)
    local same = have == want and (want ~= nil or h.feature.kind == hit.feature.kind)
    if h.kind == hit.kind and same then out[#out + 1] = h end
  end
  S.selection = #out > 0 and {hits = out} or nil
  return out
end

-- every selected feature changed by f(tags, kind) -> new tags (nil: that one stays), one undo
function M.applyToSelection(f, name)
  local sel = S.selection
  if not sel then return 0 end
  local doc, err = store.read()
  if not doc then say(err); return 0 end
  local puts, olds = {}, {}
  for _, h in ipairs(sel.hits) do
    local now = f(h.feature.tags or {}, h.kind)
    if now then
      local put, old = tagPut(doc, h, now, nil)
      if put then puts[#puts + 1] = put; olds[#puts] = old or false end
    end
  end
  for k = 1, #puts do if olds[k] == false then olds[k] = nil end end
  if #puts == 0 then say('0 changed'); return 0 end
  if not commitMany(name or 'change many', puts, olds) then return 0 end
  say(#puts .. ' changed')
  return #puts
end

function M.hideSelection()
  local sel = S.selection
  if not sel then return 0 end
  local doc, err = store.read()
  if not doc then say(err); return 0 end
  local puts = {}
  for _, h in ipairs(sel.hits) do
    if not tool.ownEdit(doc, h.feature) then
      local put = tool.hideEdit(doc, h.kind, h.feature, toGeo)
      if put then puts[#puts + 1] = widen(put, nil, h) end
    end
  end
  if #puts == 0 then say('0 hidden'); return 0 end
  if not commitMany('hide many', puts, {}) then return 0 end
  say(#puts .. ' hidden')
  return #puts
end

-- --- geometry: handles, move, turn -------------------------------------------------------------

-- Write a feature's new geometry (a move, a redraw, a handle's drag).
function M.saveShape(hit, pts)
  local doc, err = store.read()
  if not doc then say(err); return end
  local put, old, why = tool.shapeEdit(doc, hit.kind, hit.feature, pts, toGeo)
  if not put then say(why); return false end
  S.ghost = {pts = pts, closed = S.closed}
  if not commit('reshape ' .. tool.KIND_NAMES[hit.kind]:lower(), put, old) then S.ghost = nil; return false end
  say(tool.describe(put))
  return true
end

-- handle k of the chosen feature to (x, y, z)
function M.moveHandle(k, x, y, z)
  local hit = chosen()
  if not hit or not S.handles then return end
  if hit.kind == 'roads' and S.handles[k] and S.handles[k].fixed then
    -- a road's end. A junction of the map moves, every road with that end follows; the end of a
    -- road the player drew goes to the new place and joins what is there (tool.endEdit).
    local doc, err = store.read()
    if not doc then say(err); return end
    local own = tool.ownEdit(doc, hit.feature)
    local snap
    if own then
      local others = {}
      for _, h in ipairs(native.featuresAt(x, y, tool.SNAP.node + 2) or {}) do
        if not (h.feature.tags and h.feature.tags['e2r:edit'] == own.id) then others[#others + 1] = h end
      end
      snap = tool.snapRoad(others, x, y)
    end
    local put, old, why, name = tool.endEdit(doc, hit.feature, S.handles, k, x, y, z, toGeo, snap)
    if not put then say(why); return end
    if commit(name, put, old) then say(tool.describe(put)) end
    return
  end
  local pts, why = tool.handleMoved(S.handles, k, x, y, z)
  if not pts then say(why); return end
  M.saveShape(hit, pts)
end
-- a new point on the chosen feature's edge nearest (x, y)
function M.insertHandle(x, y)
  local hit = chosen()
  if not hit or not S.handles or hit.kind == 'points' then return end
  local k, p = tool.segmentNear(S.handles, S.closed, x, y, 4)
  if not k then return false end
  M.saveShape(hit, tool.handleAdded(S.handles, k, p))
  return true
end
function M.removeHandle(k)
  local hit = chosen()
  if not hit or not S.handles then return end
  local pts, why = tool.handleRemoved(S.handles, k, S.closed)
  if not pts then say(why); return end
  M.saveShape(hit, pts)
end

-- Move the waiting feature so its middle comes to (x, y).
function M.moveTo(x, y)
  local hit = S.moving
  S.moving = nil
  if not hit then return end
  local f = hit.feature
  local cx, cy = tool.middle(hit.kind, f)
  local pts, why = tool.moved(hit.kind, f, x - cx, y - cy)
  if not pts then say(why); return end
  M.saveShape(hit, pts)
end

function M.turn(deg)
  local hit = chosen()
  if not hit then return end
  if (hit.kind == 'points' or hit.kind == 'buildings') and (hit.feature.tags or {})['e2r:shape'] then
    -- an own model turns by its tag (a building that stands as a model too: its outline is not
    -- what is drawn). With no turn of its own a building's model faces along its longest wall.
    local base = tonumber(S.tags['e2r:yaw'])
    if not base and hit.kind == 'buildings' and hit.feature.rings and hit.feature.rings[1] then
      base = math.deg(edits.longestYaw(hit.feature.rings[1]))
    end
    local yaw = math.floor(((base or 0) + deg) * 100 + .5) / 100
    S.tags['e2r:yaw'] = tostring((yaw % 360 + 360) % 360)
    S.fields = {}
    M.applyTags()
    return
  end
  local pts, why = tool.rotated(hit.kind, hit.feature, deg)
  if not pts then say(why); return end
  M.saveShape(hit, pts)
end

-- --- the other modes' saves --------------------------------------------------------------------

function M.saveGround()
  local g = S.ground
  local spec = {mode = tool.GROUND_MODES[g.mode][1], level = g.level, dz = g.dz, falloff = g.falloff,
    kind = g.kind, roads = g.roads, fine = g.fine}
  local e, err = tool.groundEdit(S.ring, spec, toGeo)
  if not e then say(err); return end
  if not commit('ground', e, nil) then return end
  S.ring = {}
  say(tool.describe(e))
end

function M.saveDraw(pts)
  local d = tool.DRAW[S.draw.choice]
  local extra = d[3] == 'buildings' and S.draw.levels and {['building:levels'] = tostring(S.draw.levels)} or nil
  if d[1] == 'model' then extra = {['e2r:shape'] = S.draw.shape or ''} end
  if d.band then
    extra = {band = S.draw.band and tostring(S.draw.band) or nil,
      ['e2r:depth'] = S.draw.depth and tostring(S.draw.depth) or nil,
      ['e2r:level'] = S.draw.level and tostring(S.draw.level) or nil}
  end
  local e, err = tool.addEdit(d, pts or S.ring, toGeo, extra)
  if not e then say(err); return end
  if not commit('new ' .. d[2]:lower(), e, nil) then return end
  if not pts then S.ring = {} end
  say(tool.describe(e))
  return e
end

-- Level a road: S.ring holds its two ends; S.grade the heights, width and soft edge
function M.saveGrade()
  local g = S.grade
  local a, b = S.ring[1], S.ring[2]
  local levels = {g.za or (a and a[3]), g.zb or (b and b[3])}
  local e, err = tool.gradeEdit(a, b, levels, g.width, g.falloff, toGeo, g.roads)
  if not e then say(err); return end
  if not commit('level road', e, nil) then return end
  S.ring, g.za, g.zb = {}, nil, nil
  say(tool.describe(e))
  return e
end

-- Clear here: S.ring the corners, S.clear the kinds
function M.saveClear()
  local e, err = tool.clearEdit(S.ring, S.clear, toGeo)
  if not e then say(err); return end
  if not commit('clear here', e, nil) then return end
  S.ring = {}
  say(tool.describe(e))
  return e
end

-- the wheel with Shift (width, levels) or Ctrl (class, roof) on the chosen road or building
function M.wheel(by, shift, ctrl)
  local hit = chosen()
  if not hit or by == 0 or not (shift or ctrl) then return false end
  local t = tool.wheeled(hit.kind, hit.feature, S.tags, by, shift, ctrl)
  if not t then return false end
  S.tags = t
  S.fields = {}
  M.applyTags()
  return true
end

-- the place in the OpenStreetMap editor, in the system's browser
function M.openOsm()
  local p = S.at
  if not p then return end
  local la, lo = toGeo(p[1], p[2])
  if not la then return end
  local url = tool.osmUrl(la, lo)
  if type(openWebBrowser) == 'function' then openWebBrowser(url) end
  say(url)
  return url
end

function M.saveZone(name)
  local preset = (tool.presetList()[S.preset] or tool.PRESETS[1])
  local e, err = tool.zoneEdit(S.ring, preset, toGeo, name, S.force, tool.whereOf(S.where))
  if not e then say(err); return end
  if not commit('zone', e, nil) then return end
  S.ring = {}
  say(tool.describe(e))
end

-- the preset's tags for every feature of the whole map that the filter takes (edits.lua rule)
function M.saveRule()
  local preset = (tool.presetList()[S.preset] or tool.PRESETS[1])
  local puts, err = tool.ruleEdits(preset, tool.whereOf(S.where), S.force)
  if not puts then say(err); return end
  if commitMany('rule', puts, {}) then say(tool.describe(puts[1])) end
end

-- the ground under (x, y): a ray down onto what stands there, or nil
local function groundAt(x, y)
  if type(castRayStatic) == 'function' and vec3 then
    local ok, d = pcall(castRayStatic, vec3(x, y, 3000), vec3(0, 0, -1), 6000)
    if ok and d and d < 6000 then return 3000 - d end
  end
  if native.groundAt then
    local ok, z = pcall(native.groundAt, x, y)
    if ok then return z end
  end
end
M.groundAt = groundAt

-- the brush: a stroke begins, takes dabs, and is written as one edit
function M.brushBegin() S.stroke = tool.newStroke() end
function M.brushDab(x, y, dt, ground)
  if not S.stroke then M.brushBegin() end
  local b = S.brush
  local mode = tool.BRUSH.modes[b.mode][1]
  local amount = (mode == 'raise' or mode == 'lower') and b.rate * (dt or .05) or math.min(1, b.rate * (dt or .05))
  return tool.dab(S.stroke, mode, x, y, b.radius, b.softness, amount, ground or groundAt)
end
function M.brushEnd()
  local stroke = S.stroke
  S.stroke = nil
  if not stroke then return end
  local e, why = tool.strokeEdit(stroke, toGeo)
  if not e then say(why); return end
  if not commit('ground brush', e, nil) then return end
  say(tool.describe(e))
  return e
end

-- the paint brush: every building it passes takes the chosen set (one undo for the stroke)
function M.paintAt(x, y)
  local p = S.paint
  if not p or not p.choice then return end
  local hits = native.featuresAt(x, y, 2) or {}
  for _, h in ipairs(hits) do
    if h.kind == p.choice.kind then
      local key = h.kind .. '|' .. tostring(h.feature.id)
      if not p.done[key] then p.done[key] = true; p.hits[#p.hits + 1] = h end
      break
    end
  end
end
function M.paintEnd()
  local p = S.paint
  if not p or #p.hits == 0 then return 0 end
  S.selection = {hits = p.hits}
  local n = M.applyToSelection(function(tags, kind) return kind == p.choice.kind and tool.withChoice(tags, p.choice) or nil end,
    'paint ' .. p.choice.en:lower())
  S.selection = nil
  p.hits, p.done = {}, {}
  S.recent = tool.remember(S.recent, p.choice.id)
  return n
end

-- --- the world under the mouse ----------------------------------------------------------------

-- The ray under the mouse: the point of the world it meets (our tiles' collision), or nil.
local function mousePoint()
  if type(cameraMouseRayCast) == 'function' then
    local ok, hit = pcall(cameraMouseRayCast, false)
    if ok and hit and hit.pos then return hit.pos.x, hit.pos.y, hit.pos.z end
  end
  if type(getCameraMouseRay) == 'function' and type(castRayStatic) == 'function' then
    local ray = getCameraMouseRay()
    local ok, d = pcall(castRayStatic, ray.pos, ray.dir, 3000)
    if ok and d and d < 3000 then
      local p = ray.pos + ray.dir * d
      return p.x, p.y, p.z
    end
  end
end
M.mousePoint = mousePoint

local function mouseRay()
  if type(getCameraMouseRay) ~= 'function' then return nil end
  local ok, ray = pcall(getCameraMouseRay)
  if not ok or not ray then return nil end
  return {ray.pos.x, ray.pos.y, ray.pos.z}, {ray.dir.x, ray.dir.y, ray.dir.z}
end

local function edits_ring(kind) return kind == 'buildings' or kind == 'areas' end

local function colourOf(c) return ColorF(c[1], c[2], c[3], c[4]) end
-- a line of width px (screen-space, debugDrawer:drawLineInstance) or a plain one
local function line(a, b, c, width)
  local p, q = vec3(a[1], a[2], a[3]), vec3(b[1], b[2], b[3])
  if width and width > 1 and debugDrawer.drawLineInstance then
    local ok = pcall(debugDrawer.drawLineInstance, debugDrawer, p, q, width, c, width, c, c, c, 0, true)
    if ok then return end
  end
  debugDrawer:drawLine(p, q, c)
end

local function drawOutline(kind, feature, colour, width)
  if not (debugDrawer and vec3 and ColorF) then return end
  local c = colourOf(colour)
  for _, pts in ipairs(tool.outline(kind, feature)) do
    for k = 1, #pts - 1 do line(pts[k], pts[k + 1], c, width) end
  end
end

local function drawRing(ring, colour, closed, width)
  if not (debugDrawer and vec3 and ColorF) or #ring == 0 then return end
  local c = colourOf(colour)
  for k = 1, #ring - (closed and 0 or 1) do
    local a, b = ring[k], ring[k % #ring + 1]
    line({a[1], a[2], (a[3] or 0) + .5}, {b[1], b[2], (b[3] or 0) + .5}, c, width)
  end
  for _, q in ipairs(ring) do debugDrawer:drawSphere(vec3(q[1], q[2], (q[3] or 0) + .5), .6, c) end
end
M.drawRing = drawRing

local function drawHandles()
  if not (S.handles and debugDrawer and vec3 and ColorF) then return end
  local cam = type(getCameraPosition) == 'function' and getCameraPosition() or nil
  for k, h in ipairs(S.handles) do
    local d = cam and math.sqrt((h[1] - cam.x) ^ 2 + (h[2] - cam.y) ^ 2 + ((h[3] or 0) - cam.z) ^ 2) or 30
    local r = math.max(tool.HANDLE.least, d * tool.HANDLE.size)
    local c = h.fixed and {.6, .6, .6, .9} or (k == S.hoverHandle and {1, 1, .2, 1} or {1, .55, .1, .9})
    debugDrawer:drawSphere(vec3(h[1], h[2], (h[3] or 0) + .4), r, colourOf(c))
  end
end

-- a circle on the ground (the brush): segments set on what stands under them
local function drawCircle(x, y, z, radius, colour)
  if not (debugDrawer and vec3 and ColorF) then return end
  local c, n, prev = colourOf(colour), 40, nil
  for k = 0, n do
    local a = k / n * 2 * math.pi
    local px, py = x + math.cos(a) * radius, y + math.sin(a) * radius
    local pz = groundAt(px, py) or z
    local q = {px, py, pz + .3}
    if prev then line(prev, q, c, 3) end
    prev = q
  end
end

-- --- what a click and a drag do in each mode --------------------------------------------------
M.modes = {}
M.modes.pick = {
  click = function(x, y, z, press)
    if S.moving then M.moveTo(x, y); return end
    if press and press.alt and chosen() and M.insertHandle(x, y) then return end
    M.pickAt(x, y, z)
  end,
  draw = function()
    if S.hover and not (chosen() and S.hover.feature == chosen().feature) then
      drawOutline(S.hover.kind, S.hover.feature, {1, 1, 1, .5}, 2)
    end
    for _, h in ipairs(S.selection and S.selection.hits or {}) do drawOutline(h.kind, h.feature, {.3, .8, 1, .9}, 3) end
    local hit = chosen()
    if hit then drawOutline(hit.kind, hit.feature, {1, .55, .1, 1}, 4) end
    drawHandles()
  end,
}
M.modes.zone = {
  click = function(x, y, z) S.ring[#S.ring + 1] = {x, y, z} end,
  draw = function() drawRing(S.ring, {.2, .8, 1, 1}, #S.ring >= 3, 3) end,
}
M.modes.ground = {
  click = M.modes.zone.click,
  draw = function() drawRing(S.ring, {.55, .9, .3, 1}, #S.ring >= 3, 3) end,
}
-- Level a road: two clicks, the ends of the slope (a third starts again)
M.modes.grade = {
  click = function(x, y, z)
    if #S.ring >= 2 then S.ring = {} end
    if #S.ring == 0 then S.grade.za, S.grade.zb = nil, nil end
    S.ring[#S.ring + 1] = {x, y, z}
  end,
  draw = function()
    drawRing(S.ring, {.95, .75, .2, 1}, false, S.grade.width * 4)
    for _, p in ipairs(S.ring) do drawCircle(p[1], p[2], p[3], S.grade.width / 2, {.95, .75, .2, .9}) end
  end,
}
M.modes.clear = {
  click = M.modes.zone.click,
  draw = function() drawRing(S.ring, {1, .35, .3, 1}, #S.ring >= 3, 3) end,
}
-- Draw: a click adds a point of the new feature; a tree or lamp is planted at once. A road's
-- first and last points join a road there (its end node, or its middle: a tee).
M.modes.draw = {
  click = function(x, y, z)
    local d = tool.DRAW[S.draw.choice]
    local q = {x, y, z}
    if d[3] == 'roads' then
      local snap = tool.snapRoad(native.featuresAt(x, y, tool.SNAP.node + 2), x, y)
      if snap then q = snap end
    end
    if d[4] == 'pos' then
      M.saveDraw({q})
    else
      S.ring[#S.ring + 1] = q
    end
  end,
  draw = function()
    local d = tool.DRAW[S.draw.choice]
    drawRing(S.ring, {1, .85, .2, 1}, d[4] == 'ring' and #S.ring >= 3, 3)
  end,
}
-- an object set placed where the mouse clicks, turned S.place.yaw degrees (the wheel turns it)
local function setGhost(x, y, z)
  local P = S.place
  local set = P and P.set
  if not set then return end
  local a = math.rad(P.yaw or 0)
  local c, s = math.cos(a), math.sin(a)
  for _, it in ipairs(set.items) do
    local pts = {}
    for k, q in ipairs(it.pts) do pts[k] = {x + q[1] * c - q[2] * s, y + q[1] * s + q[2] * c, z + .3} end
    if #pts == 1 then drawCircle(pts[1][1], pts[1][2], pts[1][3], 1, {.6, 1, .5, .9})
    else drawRing(pts, {.6, 1, .5, .9}, edits_ring(it.kind), 2) end
  end
end
M.modes.set = {
  click = function(x, y, z) M.placeSet(x, y) end,
  draw = function()
    local x, y, z = mousePoint()
    if x then setGhost(x, y, z or 0) end
  end,
}
M.modes.redraw = {
  click = M.modes.zone.click,
  draw = function()
    local hit = S.redraw
    if hit then drawOutline(hit.kind, hit.feature, {1, .55, .1, .6}, 2) end
    drawRing(S.ring, {1, .4, .9, 1}, hit and edits_ring(hit.kind) and #S.ring >= 3, 3)
  end,
}
M.modes.brush = {
  click = function() end,
  draw = function()
    local x, y, z = mousePoint()
    if x then drawCircle(x, y, z, S.brush.radius, {.55, .9, .3, .9}) end
  end,
}
M.modes.paint = {
  click = function(x, y) S.paint = S.paint or {done = {}, hits = {}}; M.paintAt(x, y); M.paintEnd() end,
  draw = function()
    for _, h in ipairs(S.paint and S.paint.hits or {}) do drawOutline(h.kind, h.feature, {.9, .4, 1, 1}, 3) end
    local x, y, z = mousePoint()
    if x then drawCircle(x, y, z, 2, {.9, .4, 1, .9}) end
  end,
}

-- --- the frame ----------------------------------------------------------------------------------

local function mouseScreen()
  local ok, p = pcall(im.GetMousePos)
  if ok and p then return p.x, p.y end
  return 0, 0
end

-- what a press turns into when the mouse moves with the button held
local function startDrag(p)
  if S.mode == 'brush' then M.brushBegin(); return {what = 'brush'} end
  if S.mode == 'paint' then S.paint = S.paint or {done = {}, hits = {}}; return {what = 'paint'} end
  if S.mode ~= 'pick' then return nil end
  if p.ctrl and p.shift then return {what = 'box', x0 = p.x, y0 = p.y} end
  if p.handle then return {what = 'handle', k = p.handle} end
  local hit = chosen()
  if p.body and hit and hit.kind ~= 'roads' then
    return {what = 'body', x0 = p.x, y0 = p.y, hit = hit}
  end
end

local function dragMove(d, x, y, z, dt)
  if d.what == 'handle' then
    local pts = tool.handleMoved(S.handles, d.k, x, y, z)
    if pts then S.ghost = {pts = pts, closed = S.closed} end
  elseif d.what == 'body' then
    local pts = tool.moved(d.hit.kind, d.hit.feature, x - d.x0, y - d.y0)
    if pts then S.ghost = {pts = pts, closed = S.closed} end
  elseif d.what == 'box' then
    d.x1, d.y1 = x, y
  elseif d.what == 'brush' then
    M.brushDab(x, y, dt)
  elseif d.what == 'paint' then
    M.paintAt(x, y)
  end
end

local function dragEnd(d, x, y, z)
  if d.what == 'handle' then
    if x then M.moveHandle(d.k, x, y, z) end
  elseif d.what == 'body' then
    if x then
      local pts, why = tool.moved(d.hit.kind, d.hit.feature, x - d.x0, y - d.y0)
      if pts then M.saveShape(d.hit, pts) else say(why) end
    end
  elseif d.what == 'box' then
    if d.x1 then M.selectBox(d.x0, d.y0, d.x1, d.y1) end
  elseif d.what == 'brush' then
    M.brushEnd()
  elseif d.what == 'paint' then
    M.paintEnd()
  end
end

-- The tool's frame (the host calls it while the tool is on): the mouse, the drags, the drawing,
-- the debounced rebuild.
local function update(dtReal)
  if not inLevel() or not im then return end
  S.framed = true
  local dt = tonumber(dtReal) or .016
  local io = im.GetIO()
  local free = not io.WantCaptureMouse
  local handler = M.modes[S.mode] or M.modes.pick
  local sx, sy = mouseScreen()
  local x, y, z
  local function at()
    if not x then x, y, z = mousePoint() end
    return x
  end
  -- the handle under the mouse (a ball's ray test, as the road editor's nodes)
  S.hoverHandle = nil
  if free and S.mode == 'pick' and S.handles and not (S.drag and S.drag.what == 'handle') then
    local cam, dir = mouseRay()
    if cam then S.hoverHandle = tool.handleUnder(S.handles, cam, dir) end
  end
  -- what is under the mouse, a few times a second, while no button is held
  if free and S.mode == 'pick' and not S.press and clock() - S.hoverAt >= M.HOVER_EVERY then
    S.hoverAt = clock()
    if at() then
      local hits = native.featuresAt(x, y, 4)
      S.hover = hits and hits[1] or nil
    end
  end
  if free and im.IsMouseClicked(0) and at() then
    local hit = chosen()
    local body = false
    if hit and S.hover and S.hover.feature == hit.feature then body = true end
    S.press = {sx = sx, sy = sy, x = x, y = y, z = z, handle = S.hoverHandle, body = body,
      alt = io.KeyAlt, ctrl = io.KeyCtrl, shift = io.KeyShift}
    if S.mode == 'brush' then S.drag = startDrag(S.press) end
  end
  local p = S.press
  if p and im.IsMouseDown(0) then
    if not S.drag and math.sqrt((sx - p.sx) ^ 2 + (sy - p.sy) ^ 2) > tool.HANDLE.pixels then
      S.drag = startDrag(p)
    end
    if S.drag and at() then dragMove(S.drag, x, y, z, dt) end
  end
  if p and im.IsMouseReleased(0) then
    local d = S.drag
    S.press, S.drag = nil, nil
    if d then
      at()
      dragEnd(d, x, y, z)
    else
      handler.click(p.x, p.y, p.z, p)
    end
  end
  -- the wheel with Shift or Ctrl on the chosen road or building (the mouse over the world)
  if free and S.mode == 'pick' and (io.KeyShift or io.KeyCtrl) and io.MouseWheel and io.MouseWheel ~= 0 then
    M.wheel(io.MouseWheel, io.KeyShift, io.KeyCtrl)
  end
  if free and S.mode == 'set' and S.place and io.KeyCtrl and io.MouseWheel and io.MouseWheel ~= 0 then
    S.place.yaw = ((S.place.yaw or 0) + (io.MouseWheel > 0 and 15 or -15)) % 360
  end
  -- right click on a handle: that point goes
  if free and S.mode == 'pick' and S.hoverHandle and im.IsMouseClicked(1) then M.removeHandle(S.hoverHandle) end
  if handler.draw then handler.draw() end
  if S.ghost and debugDrawer then drawRing(S.ghost.pts, {1, 1, .3, .9}, S.ghost.closed, 3) end
  -- the staged layer: what is written and not standing yet
  stagedStep()
  if debugDrawer then
    for _, st in pairs(S.staged) do
      local c = st.removed and M.STAGED.removed or M.STAGED[st.state]
      for _, part in ipairs(st.parts) do drawRing(part.pts, c, part.closed, 3) end
    end
  end
  if S.drag and S.drag.what == 'box' and S.drag.x1 and debugDrawer then
    local d = S.drag
    local zz = z or 0
    drawRing({{d.x0, d.y0, zz}, {d.x1, d.y0, zz}, {d.x1, d.y1, zz}, {d.x0, d.y1, zz}}, {.3, .8, 1, 1}, true, 2)
  end
  if S.rebuildAt and clock() >= S.rebuildAt then M.flush() end
end
M.update = update

-- --- keys (lua/ge/extensions/core/input/actions/earthng_edit.json: world.editKey) ---------------
M.MODE_NAMES = {{'pick', 'Pick'}, {'zone', 'Zone'}, {'ground', 'Ground'}, {'draw', 'Draw'}, {'brush', 'Brush'},
  {'paint', 'Paint'}}
function M.key(name)
  local n = tonumber(tostring(name):match('^mode(%d)$'))
  if n and M.MODE_NAMES[n] then S.mode, S.ring = M.MODE_NAMES[n][1], {}; return true end
  if name == 'save' then
    if S.mode == 'zone' and #S.ring >= 3 then M.saveZone()
    elseif S.mode == 'ground' and #S.ring >= 3 then M.saveGround()
    elseif S.mode == 'grade' and #S.ring >= 2 then M.saveGrade()
    elseif S.mode == 'clear' and #S.ring >= 3 then M.saveClear()
    elseif S.mode == 'draw' then M.saveDraw()
    elseif S.mode == 'redraw' and S.redraw then
      -- (Enter before a click: nothing to save yet. Until 13.12 it threw on the empty ring and
      -- left the mode.)
      local kind = S.redraw.kind
      if #S.ring < (edits_ring(kind) and 3 or (kind == 'points' and 1 or 2)) then
        say(kind == 'points' and 'click its new place first' or 'click its new shape first')
      else
        M.saveShape(S.redraw, S.ring)
        S.ring, S.redraw, S.mode = {}, nil, 'pick'
      end
    elseif S.mode == 'pick' then M.applyTags() end
  elseif name == 'cancel' then
    if #S.ring > 0 then S.ring = {}
    elseif S.mode == 'redraw' then S.redraw, S.mode = nil, 'pick'
    elseif S.hits or S.selection or S.moving then S.hits, S.handles, S.selection, S.moving = nil, nil, nil, nil
    elseif M.host and M.host.exit then M.host.exit() end
  elseif name == 'undo' or name == 'redo' then
    local host = M.host
    if host and host[name] then host[name]()
    elseif editor and editor.history then
      if name == 'undo' then editor.history:undo() else editor.history:redo() end
    end
  elseif name == 'undoPoint' then
    if #S.ring > 0 then S.ring[#S.ring] = nil end
  elseif name == 'build' then M.flush()
  elseif name == 'variant' then M.newVariant()
  elseif name == 'levelsUp' then M.levels(1)
  elseif name == 'levelsDown' then M.levels(-1)
  elseif name == 'turnLeft' then M.turn(15)
  elseif name == 'turnRight' then M.turn(-15)
  elseif name == 'brushBigger' then S.brush.radius = math.min(100, S.brush.radius * 1.25)
  elseif name == 'brushSmaller' then S.brush.radius = math.max(2, S.brush.radius / 1.25)
  elseif name == 'hide' then if S.selection then M.hideSelection() else M.hide() end
  elseif name == 'delete' then M.delete()
  elseif name == 'copy' then M.copyLook()
  elseif name == 'paste' then M.pasteLook()
  elseif name == 'duplicate' then M.duplicate()
  else return false end
  return true
end
-- Delete: the point under the mouse goes, or the chosen feature hides
function M.delete()
  if S.mode == 'pick' and S.hoverHandle then M.removeHandle(S.hoverHandle); return end
  if S.selection then M.hideSelection() else M.hide() end
end

-- --- the window ---------------------------------------------------------------------------------

local function buffer(key, value, size)
  local b = S.fields[key]
  if not b then
    b = im.ArrayChar(size or 256, value or '')
    S.fields[key] = b
  end
  return b
end

local function quickField(spec)
  local key, label, choices = spec[1], spec[2], spec[3]
  if choices == 'styles' then
    S.styles = S.styles or tool.styleNames()
    choices = S.styles
  end
  local value = S.tags[key] or ''
  if choices then
    if im.BeginCombo(label .. '##q' .. key, value == '' and '-' or value) then
      for _, c in ipairs(choices) do
        if im.Selectable1(c == '' and '-' or c, c == value) then
          S.tags[key] = c ~= '' and c or nil
          S.fields['t' .. key] = nil
        end
      end
      im.EndCombo()
    end
  else
    local b = buffer('q' .. key, value)
    if im.InputText(label .. '##q' .. key, b, 256) then
      local v = ffi.string(b)
      S.tags[key] = v ~= '' and v or nil
      S.fields['t' .. key] = nil
    end
  end
end

-- the ready sets of a kind, searched by name; a click lays one on the feature (or the selection)
local function choicePanel(kind)
  S.search = S.search or im.ArrayChar(64, '')
  im.Text(L('What should be here'))
  im.InputText(L('Search') .. '##choice', S.search, 64)
  local list = tool.findChoices(kind, ffi.string(S.search), S.recent)
  local uk = lang() == 'uk'
  for n, c in ipairs(list) do
    if n > 1 and (n - 1) % 3 ~= 0 then im.SameLine() end
    if im.Button((uk and c.uk or c.en) .. '##c' .. c.id) then M.applyChoice(c) end
  end
end

local function inspector(hit)
  local f = hit.feature
  im.Text(tool.KIND_NAMES[hit.kind] .. '  ' .. tostring(f.id) .. (f.kind and ('  (' .. tostring(f.kind) .. ')') or ''))
  if hit.kind == 'buildings' and f.height then im.Text(string.format('Height %.1f m', f.height)) end
  if hit.kind == 'roads' and f.width then im.Text(string.format('Width %.1f m', f.width)) end
  if hit.kind ~= 'points' then
    im.TextWrapped(L('Drag a point to move it, Alt+click an edge for a new one, right-click a point to take it away; drag the body to move it.'))
  end
  im.Separator()
  choicePanel(hit.kind)
  im.Separator()
  if hit.kind == 'buildings' then
    if im.Button(L('Levels -')) then M.levels(-1) end
    im.SameLine()
    if im.Button(L('Levels +')) then M.levels(1) end
    im.SameLine()
    if im.Button(L('New variant')) then M.newVariant() end
  end
  if hit.kind == 'buildings' or hit.kind == 'areas' or (hit.kind == 'points' and S.tags['e2r:shape']) then
    if im.Button(L('Turn left')) then M.turn(15) end
    im.SameLine()
    if im.Button(L('Turn right')) then M.turn(-15) end
  end
  if im.Button(L('Copy look')) then M.copyLook() end
  if S.clip and S.clip.kind == hit.kind then
    im.SameLine()
    if im.Button(L('Paste look')) then M.pasteLook() end
  end
  im.SameLine()
  if im.Button(L('Select similar nearby')) then M.selectSimilar(100) end
  if hit.kind == 'roads' or hit.kind == 'buildings' then
    im.TextDisabled(L('Shift+wheel: width or levels, Ctrl+wheel: class or roof'))
  end
  if im.CollapsingHeader1 and im.CollapsingHeader1(L('Details')) or not im.CollapsingHeader1 then
    for _, spec in ipairs(tool.QUICK[hit.kind] or {}) do quickField(spec) end
    if hit.kind == 'areas' then
      if im.BeginCombo('Draw as##drawAs', S.drawAs or '-') then
        for _, k in ipairs(tool.AREA_KINDS) do
          if im.Selectable1(k, k == S.drawAs) then S.drawAs = k end
        end
        im.EndCombo()
      end
    end
    im.Separator()
    im.Text(L('Tags'))
    local keys = {}
    for k in pairs(S.tags) do keys[#keys + 1] = k end
    table.sort(keys)
    for _, k in ipairs(keys) do
      local b = buffer('t' .. k, S.tags[k])
      if im.InputText(k .. '##t' .. k, b, 256) then
        local v = ffi.string(b)
        S.tags[k] = v ~= '' and v or nil
        S.fields['q' .. k] = nil
      end
    end
    S.newKey = S.newKey or im.ArrayChar(64, '')
    S.newValue = S.newValue or im.ArrayChar(256, '')
    im.InputText('##newKey', S.newKey, 64)
    im.SameLine()
    im.InputText('##newValue', S.newValue, 256)
    im.SameLine()
    if im.Button(L('Add tag')) then
      local k, v = ffi.string(S.newKey), ffi.string(S.newValue)
      if k ~= '' and v ~= '' then
        S.tags[k] = v
        S.fields['q' .. k], S.fields['t' .. k] = nil, nil
        S.newKey, S.newValue = nil, nil
      end
    end
  end
  im.Separator()
  if im.Button(L('Apply')) then M.applyTags() end
  im.SameLine()
  if im.Button(L('Hide')) then M.hide() end
  im.SameLine()
  if im.Button(L('Reset fields')) then M.choose(S.chosen) end
  if hit.kind ~= 'roads' then
    if im.Button(S.moving and L('Click the new place...') or L('Move')) then S.moving = hit end
    im.SameLine()
  end
  if im.Button(L('Redraw')) then
    S.redraw, S.ring, S.mode = hit, {}, 'redraw'
  end
  if hit.kind == 'roads' then
    im.SameLine()
    if im.Button(L('Level a road')) then S.mode, S.ring = 'grade', {} end
  end
  if im.Button(L('Open this place in the OSM editor')) then M.openOsm() end
end

local function selectionPanel()
  local sel = S.selection
  im.Text(L('Selected: ') .. #sel.hits)
  local kinds = {}
  for _, h in ipairs(sel.hits) do kinds[h.kind] = true end
  for kind in pairs(kinds) do choicePanel(kind) end
  if S.clip and im.Button(L('Paste look')) then M.pasteLook() end
  if im.Button(L('Hide all')) then M.hideSelection() end
  im.SameLine()
  if im.Button(L('Clear selection')) then S.selection = nil end
  -- the drawn ones among them kept as an object set, to place again (Draw: Sets)
  local b = buffer('setname', S.setName or '', 80)
  if im.InputText(L('Set name') .. '##setname', b, 80) then S.setName = ffi.string(b) end
  im.SameLine()
  if im.Button(L('Keep as a set')) and (S.setName or '') ~= '' then M.saveSet(S.setName) end
end

local function pointsBar(saveLabel, enough, save)
  im.Text(#S.ring .. L(' point(s)'))
  if enough and im.Button(L(saveLabel)) then save() end
  if #S.ring > 0 then
    im.SameLine()
    if im.Button(L('Undo point') .. '##u' .. saveLabel) then S.ring[#S.ring] = nil end
    im.SameLine()
    if im.Button(L('Clear') .. '##c' .. saveLabel) then S.ring = {} end
  end
end

local function zonePanel()
  im.TextWrapped(L('Click the corners of the district in the world, then save the zone.'))
  local preset = (tool.presetList()[S.preset] or tool.PRESETS[1])
  if im.BeginCombo(L('Preset') .. '##preset', preset.name) then
    for n, p in ipairs(tool.presetList()) do
      if im.Selectable1(p.name, n == S.preset) then S.preset = n end
    end
    im.EndCombo()
  end
  S.forceBox = S.forceBox or im.BoolPtr(false)
  if im.Checkbox(L("Over the features' own tags") .. '##force', S.forceBox) then S.force = S.forceBox[0] end
  -- only the features with these tags (building=* roof:shape= : the houses without a roof shape)
  local b = buffer('zwhere', S.where or '', 256)
  if im.InputText(L('Only for (key=value, * any, empty none)') .. '##zwhere', b, 256) then S.where = ffi.string(b) end
  pointsBar('Save zone', #S.ring >= 3, function() M.saveZone() end)
  if (S.where or ''):match('%S') and im.Button(L('For the whole map (a rule)') .. '##zrule') then M.saveRule() end
end

-- a number field: value or nil (blank)
local function numberField(label, key, value)
  local b = buffer('g' .. key, value and string.format('%g', value) or '', 32)
  if im.InputText(label .. '##g' .. key, b, 32) then
    return tonumber(ffi.string(b)), true
  end
  return value, false
end

local function groundPanel()
  local g = S.ground
  im.TextWrapped(L('Click the corners of the patch of ground in the world, then save.'))
  if im.BeginCombo(L('Do') .. '##gmode', tool.GROUND_MODES[g.mode][2]) then
    for n, m in ipairs(tool.GROUND_MODES) do
      if im.Selectable1(m[2], n == g.mode) then g.mode = n end
    end
    im.EndCombo()
  end
  local mode = tool.GROUND_MODES[g.mode][1]
  if mode == 'cover' then
    if im.BeginCombo('Ground##gkind', g.kind) then
      for _, k in ipairs(tool.COVER_KINDS) do
        if im.Selectable1(k, k == g.kind) then g.kind = k end
      end
      im.EndCombo()
    end
  else
    if mode == 'flat' then
      g.level = numberField(L("Height (m, blank: the points' mean)"), 'level', g.level)
    else
      g.dz = numberField(L('By (m)'), 'dz', g.dz) or g.dz
    end
    g.falloff = numberField(L('Soft edge (m)'), 'falloff', g.falloff) or g.falloff
    S.roadsBox = S.roadsBox or im.BoolPtr(true)
    if im.Checkbox(L('Roads follow the ground') .. '##groads', S.roadsBox) then g.roads = S.roadsBox[0] end
    -- the tiles under it on a 6.25 m lattice (a ditch, a mound): more triangles there
    S.fineBox = S.fineBox or im.BoolPtr(false)
    if im.Checkbox(L('Fine (a 6 m lattice)') .. '##gfine', S.fineBox) then g.fine = S.fineBox[0] end
  end
  pointsBar('Save ground', #S.ring >= 3, function() M.saveGround() end)
  im.Separator()
  if im.Button(L('Level a road')) then S.mode, S.ring = 'grade', {} end
  im.SameLine()
  if im.Button(L('Clear here')) then S.mode, S.ring = 'clear', {} end
end

local function gradePanel()
  local g = S.grade
  im.TextWrapped(L('Click the two ends of the stretch of road, then save: an even slope between them.'))
  local a, b = S.ring[1], S.ring[2]
  -- (blank until typed: the height of the clicked point; a new point shows its own)
  local ka, kb = 'za' .. (a and string.format('%.1f', a[3]) or ''), 'zb' .. (b and string.format('%.1f', b[3]) or '')
  local v, typed = numberField(L('Height at the first end (m)'), ka, g.za or (a and math.floor(a[3] * 10 + .5) / 10))
  if typed then g.za = v end
  v, typed = numberField(L('Height at the second end (m)'), kb, g.zb or (b and math.floor(b[3] * 10 + .5) / 10))
  if typed then g.zb = v end
  g.width = numberField(L('Width (m)'), 'gwidth', g.width) or g.width
  g.falloff = numberField(L('Soft edge (m)'), 'gfall', g.falloff) or g.falloff
  S.gradeRoads = S.gradeRoads or im.BoolPtr(true)
  if im.Checkbox(L('Roads follow the ground') .. '##graderoads', S.gradeRoads) then g.roads = S.gradeRoads[0] end
  pointsBar('Save the slope', #S.ring >= 2, function() M.saveGrade() end)
end

local function clearPanel()
  im.TextWrapped(L('Click the corners of the place to clear, choose what goes, then save.'))
  S.clearBoxes = S.clearBoxes or {}
  for _, k in ipairs(tool.CLEAR_KINDS) do
    local box = S.clearBoxes[k[1]]
    if not box then box = im.BoolPtr(S.clear[k[1]] == true); S.clearBoxes[k[1]] = box end
    if im.Checkbox(L(k[2]) .. '##clr' .. k[1], box) then S.clear[k[1]] = box[0] or nil end
  end
  pointsBar('Save the clearing', #S.ring >= 3, function() M.saveClear() end)
end

local function drawPanel()
  local d = tool.DRAW[S.draw.choice]
  im.TextWrapped(L('Choose what to draw and click its corners (or its line) in the world.'))
  if im.BeginCombo(L('Draw') .. '##dkind', d[2]) then
    for n, c in ipairs(tool.DRAW) do
      if im.Selectable1(c[2], n == S.draw.choice) then S.draw.choice, S.ring = n, {} end
    end
    im.EndCombo()
  end
  if d[3] == 'buildings' then
    S.draw.levels = numberField(L('Levels'), 'dlevels', S.draw.levels)
  end
  if d.band then
    S.draw.band = numberField(L('Width, m') .. ' (' .. d.band .. ')', 'dband', S.draw.band)
    S.draw.depth = numberField(L('Depth by the bank, m'), 'ddepth', S.draw.depth)
    S.draw.level = numberField(L('Water level over the sea, m (empty: from the ground)'), 'dlevel', S.draw.level)
  end
  if d[1] == 'model' then
    local b = buffer('dshape', S.draw.shape or '')
    if im.InputText(L('Shape file') .. '##dshape', b, 256) then S.draw.shape = ffi.string(b) end
    im.TextWrapped('A .dae, .cdae or .dts of a mounted mod, e.g. /art/shapes/.../thing.dae. Turn and scale it '
      .. 'in Pick afterwards.')
  end
  if d[4] ~= 'pos' then
    pointsBar('Save', #S.ring >= (d[4] == 'ring' and 3 or 2), function() M.saveDraw() end)
  end
  im.Separator()
  -- object sets: what the player kept (Pick: select, Keep as a set) and the style packs bring
  local sets = M.sets()
  if #sets == 0 then
    im.TextWrapped(L('No object sets yet: select what you drew in Pick and keep it as a set.'))
    return
  end
  S.place = S.place or {n = 1, yaw = 0}
  local cur = sets[S.place.n] or sets[1]
  if im.BeginCombo(L('Object set') .. '##setpick', cur.set.name) then
    for n, e in ipairs(sets) do
      if im.Selectable1(e.set.name .. ' (' .. #e.set.items .. ')##set' .. n, n == S.place.n) then S.place.n = n end
    end
    im.EndCombo()
  end
  S.place.yaw = numberField(L('Turn, degrees'), 'setyaw', S.place.yaw) or 0
  if im.Button(L('Place it') .. '##setgo') then
    S.place.set = (sets[S.place.n] or sets[1]).set
    S.mode = 'set'
  end
end

local function setPanel()
  local P = S.place
  im.TextWrapped(string.format(L('Click where %s goes. Ctrl+wheel turns it.'), P and P.set and P.set.name or '?'))
  S.place.yaw = numberField(L('Turn, degrees'), 'setyaw', S.place.yaw) or 0
  if im.Button(L('Done') .. '##setdone') then S.mode = 'draw' end
end

local function redrawPanel()
  local hit = S.redraw
  if not hit then S.mode = 'pick'; return end
  im.TextWrapped(tool.KIND_NAMES[hit.kind] .. ' ' .. tostring(hit.feature.id) .. ': click its new '
    .. (edits_ring(hit.kind) and 'corners' or 'line') .. (hit.kind == 'roads' and ' (its two ends stay where they are)' or '')
    .. ', then save.')
  im.Text(#S.ring .. L(' point(s)'))
  local enough = #S.ring >= (edits_ring(hit.kind) and 3 or (hit.kind == 'points' and 1 or 2))
  if enough and im.Button(L('Save shape')) then
    M.saveShape(hit, S.ring)
    S.ring, S.redraw, S.mode = {}, nil, 'pick'
  end
  im.SameLine()
  if im.Button(L('Cancel') .. '##redraw') then S.ring, S.redraw, S.mode = {}, nil, 'pick' end
end

local function brushPanel()
  local b = S.brush
  im.TextWrapped(L('Hold the left button over the ground: each stroke is one edit.'))
  for n, m in ipairs(tool.BRUSH.modes) do
    if n > 1 then im.SameLine() end
    if im.Button((b.mode == n and '[' .. m[2] .. ']' or m[2]) .. '##bm' .. n) then b.mode = n end
  end
  b.radius = numberField(L('Radius (m)'), 'bradius', b.radius) or b.radius
  b.softness = math.max(0, math.min(1, numberField(L('Softness'), 'bsoft', b.softness) or b.softness))
  b.rate = math.max(.05, numberField(L('Strength'), 'brate', b.rate) or b.rate)
  im.TextWrapped('[ ] radius')
end

local function paintPanel()
  im.TextWrapped(L('Choose a set and sweep over the buildings with the left button held.'))
  S.paint = S.paint or {done = {}, hits = {}}
  local uk = lang() == 'uk'
  for n, c in ipairs(tool.findChoices('buildings', '', S.recent)) do
    if n > 1 and (n - 1) % 3 ~= 0 then im.SameLine() end
    local on = S.paint.choice == c
    if im.Button((on and '[' or '') .. (uk and c.uk or c.en) .. (on and ']' or '') .. '##p' .. c.id) then S.paint.choice = c end
  end
end

M.panels = {zone = zonePanel, ground = groundPanel, draw = drawPanel, redraw = redrawPanel, brush = brushPanel,
  paint = paintPanel, grade = gradePanel, clear = clearPanel, set = setPanel}

-- the window's body (the host opens and closes the window round it)
function M.body(hint)
  im = im or ui_imgui
  ffi = ffi or require('ffi')
  if hint then hint() end
  for n, m in ipairs(M.MODE_NAMES) do
    if n > 1 then im.SameLine() end
    local label = L(m[2])
    if im.Button((S.mode == m[1] and '[' .. label .. ']' or label) .. '##mode' .. m[1]) then S.mode, S.ring = m[1], {} end
  end
  S.holdBox = S.holdBox or im.BoolPtr(S.hold)
  if im.Checkbox(L('Collect changes, build them together') .. '##hold', S.holdBox) then
    S.hold = S.holdBox[0]
    if not S.hold and S.pending > 0 then S.rebuildAt = clock() end
  end
  if S.hold and S.pending > 0 then
    if im.Button(L('Build the changes now') .. ' (' .. S.pending .. ')  Ctrl+Enter') then M.flush() end
    im.TextWrapped(L('The changes stand as outlines until they are built.'))
  end
  if S.building then
    im.Text(L('Building tiles: ') .. (S.building.n - (S.building.left or S.building.n)) .. ' / ' .. S.building.n)
  elseif S.updating and clock() - S.updating.at < 4 then im.Text(L('Updating tiles: ') .. S.updating.n) end
  if S.message and clock() - S.messageAt < 8 then im.TextWrapped(S.message) end
  if M.panels[S.mode] then
    M.panels[S.mode]()
  elseif S.selection then
    selectionPanel()
  elseif S.hits and #S.hits > 0 then
    if #S.hits > 1 then
      local cur = chosen()
      if im.BeginCombo(L('Here') .. '##hits', tool.KIND_NAMES[cur.kind] .. ' ' .. tostring(cur.feature.id)) then
        for n, h in ipairs(S.hits) do
          local label = string.format('%s %s (%.1f m)', tool.KIND_NAMES[h.kind], tostring(h.feature.id), h.distance)
          if im.Selectable1(label, n == S.chosen) then M.choose(n) end
        end
        im.EndCombo()
      end
    end
    inspector(chosen())
  elseif S.hits then
    im.Text(L('Nothing of the map here.'))
  else
    im.TextWrapped(L('Click a building, road, area, fence or point in the world.'))
  end
  if S.at then
    local doc = store.read()
    local near = doc and tool.near(doc, S.at[1], S.at[2], 60, project) or {}
    if #near > 0 then
      im.Separator()
      im.Text(L('Your edits here'))
      for n, e in ipairs(near) do
        im.PushID1('edit' .. n)
        if im.Button(L('Remove')) then M.removeEdit(e) end
        im.SameLine()
        im.TextWrapped(tool.describe(e))
        im.PopID()
      end
    end
  end
  local s = native.status and native.status().stream
  if s and s.editErrors then
    im.Separator()
    for _, err in ipairs(s.editErrors) do im.TextColored(im.ImVec4(1, .5, .3, 1), err) end
  end
end

-- the host's window round the body: host.begin(title) -> open, host.finish()
function M.window(hint)
  local host = M.host
  if not (host and host.begin) then return end
  im = im or ui_imgui
  if host.begin('EarthNG edit') then M.body(hint) end
  if host.finish then host.finish() end
end

function M.setup()
  im, ffi = ui_imgui, require('ffi')
end

return M
