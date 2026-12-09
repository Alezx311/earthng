-- EarthNG edit in the World Editor (F11): Window > EarthNG edit, or the edit mode of the same
-- name. The tool itself is e2r/editui.lua (the same window opens in the game without the editor:
-- e2r/editplay.lua); this file is its host here: the editor's window, its history (Ctrl+Z /
-- Ctrl+Y), its notices, the mode's toolbar and keys (Delete, Ctrl+C / Ctrl+V / Ctrl+D go through
-- the editor; the rest through the EarthNGEdit action map, lua/ge/extensions/core/input/actions/
-- earthng_edit.json, pushed while the mode is on).
local M = require('ge/extensions/e2r/editui')
local WINDOW = 'earthngEdit'
local MODE = 'earthngEdit'

M.editorHost = {
  name = 'editor',
  history = function(name, undo, redo)
    if editor and editor.history and editor.history.commitAction then
      M.state.actions = M.state.actions + 1
      editor.history:commitAction(name, {n = M.state.actions}, undo, redo)
    else
      redo()
    end
  end,
  notify = function(text) if editor and editor.showNotification then editor.showNotification('EarthNG: ' .. text) end end,
  begin = function(title) return editor.beginWindow(WINDOW, title) end,
  finish = function() editor.endWindow() end,
}

local function inMode() return editor and editor.editModes and editor.editMode == editor.editModes[MODE] end

local function onEditorGui()
  if not M.inLevel() or not editor.beginWindow then return end
  M.host = M.editorHost
  M.window(function()
    local im = ui_imgui
    if not inMode() then
      if im.Button(M.L('Pick in the world (edit mode)')) then editor.selectEditMode(editor.editModes[MODE]) end
    end
  end)
end

local function show()
  if editor.showWindow then editor.showWindow(WINDOW) end
end

-- the mode's buttons on the editor's tool bar
local function toolbar()
  local im = ui_imgui
  for n, m in ipairs(M.MODE_NAMES) do
    if n > 1 then im.SameLine() end
    if im.Button(M.L(m[2]) .. '##tb' .. m[1]) then M.state.mode, M.state.ring = m[1], {} end
  end
end

local function onEditorInitialized()
  M.setup()
  local im = ui_imgui
  if editor.registerWindow and im then editor.registerWindow(WINDOW, im.ImVec2(440, 620)) end
  editor.addWindowMenuItem('EarthNG edit', function()
    show()
    if editor.editModes[MODE] then editor.selectEditMode(editor.editModes[MODE]) end
  end)
  editor.editModes[MODE] = {
    displayName = 'EarthNG edit',
    onUpdate = function(dtReal) M.host = M.editorHost; M.update(dtReal) end,
    onActivate = show,
    onToolbar = toolbar,
    actionMap = 'EarthNGEdit',
    onDeleteSelection = function() M.key('delete') end,
    onCopy = function() M.key('copy') end,
    onPaste = function() M.key('paste') end,
    onDuplicate = function() M.key('duplicate') end,
    auxShortcuts = {},
    icon = editor.icons and (editor.icons.edit or editor.icons.create) or nil,
    iconTooltip = 'EarthNG edit',
    hideObjectIcons = true,
  }
  local aux = editor.editModes[MODE].auxShortcuts
  if editor.AuxControl_LMB then aux[editor.AuxControl_LMB] = 'Pick, drag a point' end
  if editor.AuxControl_RMB then aux[editor.AuxControl_RMB] = 'Remove a point' end
  if editor.AuxControl_Delete then aux[editor.AuxControl_Delete] = 'Hide' end
end

-- the editor closes (F11): the changes collected in it are built (the game's own host does the
-- same when it leaves: editplay.lua M.stop)
local function onEditorDeactivated()
  if M.host == M.editorHost and (M.state.pending or 0) > 0 then M.flush() end
end

M.onEditorInitialized = onEditorInitialized
M.onEditorGui = onEditorGui
M.onEditorDeactivated = onEditorDeactivated
return M
