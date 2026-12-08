-- EarthNG edit: change the generated world in the World Editor (F11).
--
-- Window > EarthNG edit (or the edit mode of the same name) opens the tool. Click the world: the
-- tool picks the pack's feature there (a building, a road, an area, a fence or path, a point) and
-- the window shows its tags. Change them with the quick fields or the tag list and press Apply,
-- or Hide it. Every change is written at once into the player's edit layer
-- (settings/earthng/edits/mine.json, editstore.lua) and the tiles it touches are built again in
-- place; Ctrl+Z / Ctrl+Y undo and redo it. Nothing in the pack changes.
--
-- The logic is edittool.lua (tests run it without the game); this file is the window and the clicks.
local M = {}
local tool = require('ge/extensions/e2r/edittool')
local store = require('ge/extensions/e2r/editstore')
local native = require('ge/extensions/e2r/native')
local LEVEL = 'e2r_world'
local WINDOW = 'earthngEdit'
local MODE = 'earthngEdit'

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
  hover = nil,
  mode = 'pick',     -- pick | zone (and the modes of later stages: ground, draw)
  ring = {},         -- the zone's points so far, {x, y, z}
  preset = 1,        -- which of edittool.PRESETS the zone takes
  force = false,     -- the zone's tags over the features' own
  styles = nil,      -- the styles of houses, for the Style field
  ground = {mode = 1, level = nil, dz = 1, falloff = 10, kind = 'meadow', roads = true}, -- the Ground panel
  draw = {choice = 1, levels = nil}, -- the Draw panel: which of edittool.DRAW, the levels of a building
  moving = nil,      -- the hit a Move waits a click for
  redraw = nil,      -- the hit the Redraw mode draws again
}
M.state = S

local function inLevel()
  return type(getCurrentLevelIdentifier) == 'function' and getCurrentLevelIdentifier() == LEVEL
end
local function clock() return os.clock and os.clock() or 0 end
local function say(text)
  S.message, S.messageAt = text, clock()
  if editor and editor.showNotification then editor.showNotification('EarthNG: ' .. text) end
  if type(log) == 'function' then log('I', 'editor_earthngEdit', text) end
end

local function world() return extensions and extensions.e2r_world end
local function toGeo(x, y) return native.toGeo(x, y) end
local function project(lat, lon) return native.localPoint(lat, lon) end

-- Write changes ({put, remove}) into the player's layer and build the tiles they touch again.
local function write(changes)
  local ok, err = store.apply(changes)
  if not ok then say('not saved: ' .. tostring(err)); return false end
  local w = world()
  local n = w and w.editsChanged and w.editsChanged() or 0
  return true, n
end
M.write = write

-- A change with its undo in the editor's history (it runs at once).
local function commit(name, put, old, removeOnly)
  local doChange = removeOnly and {remove = {removeOnly.id}} or {put = {put}}
  local undoChange = removeOnly and {put = {removeOnly}} or tool.undoOf(put, old)
  local function redo() write(doChange); M.refresh() end
  local function undo() write(undoChange); M.refresh() end
  if editor and editor.history and editor.history.commitAction then
    editor.history:commitAction('EarthNG: ' .. name, {}, undo, redo)
  else
    redo()
  end
end
M.commit = commit

-- The features at a point of the world: the inspector shows the first.
function M.pickAt(x, y, z)
  local hits, err = native.featuresAt(x, y, 4)
  if not hits then say('cannot read the map here: ' .. tostring(err)); return nil end
  S.hits, S.at, S.chosen = hits, {x, y, z}, 1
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
end

-- Read the same point again (after a change was written: the tile there is being built again).
function M.refresh()
  if S.at then
    local keep = S.hits and S.hits[S.chosen]
    local kind, id = keep and keep.kind, keep and tostring(keep.feature.id)
    local hits = native.featuresAt(S.at[1], S.at[2], 4)
    if hits then
      S.hits = hits
      local n = 1
      for k, h in ipairs(hits) do if h.kind == kind and tostring(h.feature.id) == id then n = k end end
      M.choose(n)
    end
  end
end

function M.applyTags()
  local hit = S.hits and S.hits[S.chosen]
  if not hit then return end
  local doc, err = store.read()
  if not doc then say(err); return end
  local drawAs = (hit.kind == 'areas' or hit.kind == 'lines' or hit.kind == 'points') and S.drawAs or nil
  local own = tool.ownEdit(doc, hit.feature)
  if own then
    local put, why = tool.ownTagEdit(own, S.tags, drawAs ~= hit.feature.kind and drawAs or nil)
    if not put then say(why); return end
    commit('change new ' .. tool.KIND_NAMES[hit.kind]:lower(), put, own)
    say(tool.describe(put))
    return
  end
  local put, old, why = tool.tagEdit(doc, hit.kind, hit.feature, S.tags, toGeo, drawAs)
  if why then say(why); return end
  if not put then say('nothing changed'); return end
  commit('change ' .. tool.KIND_NAMES[hit.kind]:lower(), put, old)
  say(tool.describe(put))
end

function M.hide()
  local hit = S.hits and S.hits[S.chosen]
  if not hit then return end
  local doc, err = store.read()
  if not doc then say(err); return end
  local own = tool.ownEdit(doc, hit.feature)
  if own then M.removeEdit(own); return end
  local put, why = tool.hideEdit(doc, hit.kind, hit.feature, toGeo)
  if not put then say(why); return end
  commit('hide ' .. tool.KIND_NAMES[hit.kind]:lower(), put, nil)
  say(tool.describe(put))
end

function M.removeEdit(e)
  commit('remove edit', nil, nil, e)
  say('removed: ' .. tool.describe(e))
end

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

local function edits_ring(kind) return kind == 'buildings' or kind == 'areas' end

local function drawOutline(kind, feature, colour)
  if not (debugDrawer and vec3 and ColorF) then return end
  local c = ColorF(colour[1], colour[2], colour[3], colour[4])
  for _, line in ipairs(tool.outline(kind, feature)) do
    for k = 1, #line - 1 do
      local a, b = line[k], line[k + 1]
      debugDrawer:drawLine(vec3(a[1], a[2], a[3]), vec3(b[1], b[2], b[3]), c)
    end
  end
end

local function drawRing(ring, colour, closed)
  if not (debugDrawer and vec3 and ColorF) or #ring == 0 then return end
  local c = ColorF(colour[1], colour[2], colour[3], colour[4])
  for k = 1, #ring - (closed and 0 or 1) do
    local a, b = ring[k], ring[k % #ring + 1]
    debugDrawer:drawLine(vec3(a[1], a[2], a[3] + .5), vec3(b[1], b[2], b[3] + .5), c)
  end
  for _, q in ipairs(ring) do debugDrawer:drawSphere(vec3(q[1], q[2], q[3] + .5), .6, c) end
end
M.drawRing = drawRing

-- What a click does in each mode of the tool, and what it draws every frame.
M.modes = {}
M.modes.pick = {
  click = function(x, y, z)
    if S.moving then M.moveTo(x, y) else M.pickAt(x, y, z) end
  end,
  draw = function()
    local hit = S.hits and S.hits[S.chosen]
    if hit then drawOutline(hit.kind, hit.feature, {1, .55, .1, 1}) end
  end,
}
M.modes.zone = {
  click = function(x, y, z) S.ring[#S.ring + 1] = {x, y, z} end,
  draw = function() drawRing(S.ring, {.2, .8, 1, 1}, #S.ring >= 3) end,
}

M.modes.ground = {
  click = M.modes.zone.click,
  draw = function() drawRing(S.ring, {.55, .9, .3, 1}, #S.ring >= 3) end,
}

-- Save the ground edit drawn so far with the Ground panel's fields.
function M.saveGround()
  local g = S.ground
  local spec = {mode = tool.GROUND_MODES[g.mode][1], level = g.level, dz = g.dz, falloff = g.falloff,
    kind = g.kind, roads = g.roads}
  local e, err = tool.groundEdit(S.ring, spec, toGeo)
  if not e then say(err); return end
  commit('ground', e, nil)
  S.ring = {}
  say(tool.describe(e))
end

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
    drawRing(S.ring, {1, .85, .2, 1}, d[4] == 'ring' and #S.ring >= 3)
  end,
}
M.modes.redraw = {
  click = M.modes.zone.click,
  draw = function()
    local hit = S.redraw
    if hit then drawOutline(hit.kind, hit.feature, {1, .55, .1, .6}) end
    drawRing(S.ring, {1, .4, .9, 1}, hit and edits_ring(hit.kind) and #S.ring >= 3)
  end,
}

-- Save what the Draw mode drew (pts: the drawn points, or a planted point's own list).
function M.saveDraw(pts)
  local d = tool.DRAW[S.draw.choice]
  local extra = d[3] == 'buildings' and S.draw.levels and {['building:levels'] = tostring(S.draw.levels)} or nil
  if d[1] == 'model' then extra = {['e2r:shape'] = S.draw.shape or ''} end
  local e, err = tool.addEdit(d, pts or S.ring, toGeo, extra)
  if not e then say(err); return end
  commit('new ' .. d[2]:lower(), e, nil)
  if not pts then S.ring = {} end
  say(tool.describe(e))
  return e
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

-- Write a feature's new geometry (a move or a redraw).
function M.saveShape(hit, pts)
  local doc, err = store.read()
  if not doc then say(err); return end
  local put, old, why = tool.shapeEdit(doc, hit.kind, hit.feature, pts, toGeo)
  if not put then say(why); return end
  commit('reshape ' .. tool.KIND_NAMES[hit.kind]:lower(), put, old)
  say(tool.describe(put))
end

-- Save the zone drawn so far with the chosen preset.
function M.saveZone(name)
  local preset = (tool.presetList()[S.preset] or tool.PRESETS[1])
  local e, err = tool.zoneEdit(S.ring, preset, toGeo, name, S.force)
  if not e then say(err); return end
  commit('zone', e, nil)
  S.ring = {}
  say(tool.describe(e))
end

-- The edit mode's frame: a click does what the mode says (picks, adds a zone's point).
local function update()
  if not inLevel() or not im then return end
  local free = not im.GetIO().WantCaptureMouse
  local handler = M.modes[S.mode] or M.modes.pick
  if free and im.IsMouseClicked(0) then
    local x, y, z = mousePoint()
    if x then handler.click(x, y, z) end
  end
  if handler.draw then handler.draw() end
end
M.update = update

local function buffer(key, value)
  local b = S.fields[key]
  if not b then
    b = im.ArrayChar(256, value or '')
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

local function inspector(hit)
  local f = hit.feature
  im.Text(tool.KIND_NAMES[hit.kind] .. '  ' .. tostring(f.id) .. (f.kind and ('  (' .. tostring(f.kind) .. ')') or ''))
  if hit.kind == 'buildings' and f.height then im.Text(string.format('Height %.1f m', f.height)) end
  if hit.kind == 'roads' and f.width then im.Text(string.format('Width %.1f m', f.width)) end
  im.Separator()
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
  im.Text('Tags')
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
  if im.Button('Add tag') then
    local k, v = ffi.string(S.newKey), ffi.string(S.newValue)
    if k ~= '' and v ~= '' then
      S.tags[k] = v
      S.fields['q' .. k], S.fields['t' .. k] = nil, nil
      S.newKey, S.newValue = nil, nil
    end
  end
  im.Separator()
  if im.Button('Apply') then M.applyTags() end
  im.SameLine()
  if im.Button('Hide') then M.hide() end
  im.SameLine()
  if im.Button('Reset fields') then M.choose(S.chosen) end
  if hit.kind ~= 'roads' then
    if im.Button(S.moving and 'Click the new place...' or 'Move') then S.moving = hit end
    im.SameLine()
  end
  if im.Button('Redraw') then
    S.redraw, S.ring, S.mode = hit, {}, 'redraw'
  end
  if hit.kind == 'buildings' then
    im.SameLine()
    if im.Button('New variant') then
      S.tags['e2r:seed'] = tostring(math.random(1, 999999))
      S.fields['qe2r:seed'], S.fields['te2r:seed'] = nil, nil
    end
  end
end

local function zonePanel()
  im.TextWrapped('Click the corners of the district in the world, then save the zone. Features inside take '
    .. "the preset's tags where they have none of their own.")
  local preset = (tool.presetList()[S.preset] or tool.PRESETS[1])
  if im.BeginCombo('Preset##preset', preset.name) then
    for n, p in ipairs(tool.presetList()) do
      if im.Selectable1(p.name, n == S.preset) then S.preset = n end
    end
    im.EndCombo()
  end
  S.forceBox = S.forceBox or im.BoolPtr(false)
  if im.Checkbox("Over the features' own tags##force", S.forceBox) then S.force = S.forceBox[0] end
  im.Text(#S.ring .. ' point(s)')
  if #S.ring >= 3 and im.Button('Save zone') then M.saveZone() end
  if #S.ring > 0 then
    im.SameLine()
    if im.Button('Undo point') then S.ring[#S.ring] = nil end
    im.SameLine()
    if im.Button('Clear') then S.ring = {} end
  end
end
-- a number field of the Ground panel: value or nil (blank)
local function numberField(label, key, value)
  local b = buffer('g' .. key, value and string.format('%g', value) or '')
  if im.InputText(label .. '##g' .. key, b, 32) then
    return tonumber(ffi.string(b)), true
  end
  return value, false
end

local function groundPanel()
  local g = S.ground
  im.TextWrapped('Click the corners of the patch of ground in the world, then save. The ground and what '
    .. 'stands on it follow; a cover draws the patch as another kind of ground.')
  if im.BeginCombo('Do##gmode', tool.GROUND_MODES[g.mode][2]) then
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
      g.level = numberField("Height (m, blank: the points' mean)", 'level', g.level)
    else
      g.dz = numberField('By (m)', 'dz', g.dz) or g.dz
    end
    g.falloff = numberField('Soft edge (m)', 'falloff', g.falloff) or g.falloff
    S.roadsBox = S.roadsBox or im.BoolPtr(true)
    if im.Checkbox('Roads follow the ground##groads', S.roadsBox) then g.roads = S.roadsBox[0] end
  end
  im.Text(#S.ring .. ' point(s)')
  if #S.ring >= 3 and im.Button('Save ground') then M.saveGround() end
  if #S.ring > 0 then
    im.SameLine()
    if im.Button('Undo point##g') then S.ring[#S.ring] = nil end
    im.SameLine()
    if im.Button('Clear##g') then S.ring = {} end
  end
end

local function drawPanel()
  local d = tool.DRAW[S.draw.choice]
  im.TextWrapped('Choose what to draw and click its corners (or its line) in the world. A tree, lamp or '
    .. "bench is planted where you click. A road's ends join the roads they touch.")
  if im.BeginCombo('Draw##dkind', d[2]) then
    for n, c in ipairs(tool.DRAW) do
      if im.Selectable1(c[2], n == S.draw.choice) then S.draw.choice, S.ring = n, {} end
    end
    im.EndCombo()
  end
  if d[3] == 'buildings' then
    S.draw.levels = numberField('Levels', 'dlevels', S.draw.levels)
  end
  if d[1] == 'model' then
    local b = buffer('dshape', S.draw.shape or '')
    if im.InputText('Shape file##dshape', b, 256) then S.draw.shape = ffi.string(b) end
    im.TextWrapped('A .dae, .cdae or .dts of a mounted mod, e.g. /art/shapes/.../thing.dae. Turn and scale it '
      .. 'in Pick afterwards.')
  end
  if d[4] ~= 'pos' then
    im.Text(#S.ring .. ' point(s)')
    local enough = #S.ring >= (d[4] == 'ring' and 3 or 2)
    if enough and im.Button('Save##draw') then M.saveDraw() end
    if #S.ring > 0 then
      im.SameLine()
      if im.Button('Undo point##d') then S.ring[#S.ring] = nil end
      im.SameLine()
      if im.Button('Clear##d') then S.ring = {} end
    end
  end
end

local function redrawPanel()
  local hit = S.redraw
  if not hit then S.mode = 'pick'; return end
  im.TextWrapped(tool.KIND_NAMES[hit.kind] .. ' ' .. tostring(hit.feature.id) .. ': click its new '
    .. (edits_ring(hit.kind) and 'corners' or 'line') .. (hit.kind == 'roads' and ' (its two ends stay where they are)' or '')
    .. ', then save.')
  im.Text(#S.ring .. ' point(s)')
  local enough = #S.ring >= (edits_ring(hit.kind) and 3 or (hit.kind == 'points' and 1 or 2))
  if enough and im.Button('Save shape') then
    M.saveShape(hit, S.ring)
    S.ring, S.redraw, S.mode = {}, nil, 'pick'
  end
  im.SameLine()
  if im.Button('Cancel##redraw') then S.ring, S.redraw, S.mode = {}, nil, 'pick' end
end

M.MODE_NAMES = {{'pick', 'Pick'}, {'zone', 'Zone'}, {'ground', 'Ground'}, {'draw', 'Draw'}}
M.panels = {zone = zonePanel, ground = groundPanel, draw = drawPanel, redraw = redrawPanel}

local function onEditorGui()
  if not inLevel() or not editor.beginWindow then return end
  if editor.beginWindow(WINDOW, 'EarthNG edit') then
    im = im or ui_imgui
    if editor.editMode ~= editor.editModes[MODE] then
      if im.Button('Pick in the world (edit mode)') then editor.selectEditMode(editor.editModes[MODE]) end
    else
      im.TextWrapped('Click a building, road, area, fence or point in the world.')
    end
    for n, m in ipairs(M.MODE_NAMES) do
      if n > 1 then im.SameLine() end
      if im.Button((S.mode == m[1] and '[' .. m[2] .. ']' or m[2]) .. '##mode' .. m[1]) then S.mode = m[1] end
    end
    if S.message and clock() - S.messageAt < 8 then im.TextWrapped(S.message) end
    if M.panels[S.mode] then
      M.panels[S.mode]()
    elseif S.hits and #S.hits > 0 then
      if #S.hits > 1 then
        local cur = S.hits[S.chosen]
        if im.BeginCombo('Here##hits', tool.KIND_NAMES[cur.kind] .. ' ' .. tostring(cur.feature.id)) then
          for n, h in ipairs(S.hits) do
            local label = string.format('%s %s (%.1f m)', tool.KIND_NAMES[h.kind], tostring(h.feature.id), h.distance)
            if im.Selectable1(label, n == S.chosen) then M.choose(n) end
          end
          im.EndCombo()
        end
      end
      inspector(S.hits[S.chosen])
    elseif S.hits then
      im.Text('Nothing of the map here.')
    end
    if S.at then
      local doc = store.read()
      local near = doc and tool.near(doc, S.at[1], S.at[2], 60, project) or {}
      if #near > 0 then
        im.Separator()
        im.Text('Your edits here')
        for n, e in ipairs(near) do
          im.PushID1('edit' .. n)
          if im.Button('Remove') then M.removeEdit(e) end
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
  editor.endWindow()
end

local function show()
  if editor.showWindow then editor.showWindow(WINDOW) end
end

local function onEditorInitialized()
  im, ffi = ui_imgui, require('ffi')
  if editor.registerWindow and im then editor.registerWindow(WINDOW, im.ImVec2(420, 560)) end
  editor.addWindowMenuItem('EarthNG edit', function()
    show()
    if editor.editModes[MODE] then editor.selectEditMode(editor.editModes[MODE]) end
  end)
  editor.editModes[MODE] = {
    displayName = 'EarthNG edit',
    onUpdate = update,
    onActivate = show,
    auxShortcuts = {},
    icon = editor.icons and (editor.icons.edit or editor.icons.create) or nil,
    iconTooltip = 'EarthNG edit',
    hideObjectIcons = true,
  }
  if editor.AuxControl_LMB then editor.editModes[MODE].auxShortcuts[editor.AuxControl_LMB] = 'Pick' end
end

M.onEditorInitialized = onEditorInitialized
M.onEditorGui = onEditorGui
return M
