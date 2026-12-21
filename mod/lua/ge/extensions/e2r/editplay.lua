-- Editing in the game itself, no F11: "Edit this place" (the pause menu's EarthNG tab, or Alt+E)
-- turns on the free camera, shows the edit tool's window (editui.lua) and its keys; Esc with
-- nothing to cancel, or the window's close button, brings the car's camera back.
--
-- This is the tool's second host. The World Editor gives the first one its window and its
-- history; here the window is the game's own ImGui window and the history a stack of our own
-- (Ctrl+Z, Ctrl+Y). Free camera: the right mouse button turns it, WASD moves it; the left button
-- is the tool's.
local M = {}
local ui = require('ge/extensions/e2r/editui')

local S = {on = false, undo = {}, redo = {}, wasFree = nil, open = nil, mapOn = false}
M.state = S
M.MOST = 200      -- steps of undo kept

local function im() return ui_imgui end

local function notify(text)
  if guihooks and guihooks.trigger then
    guihooks.trigger('Message', {ttl = 4, msg = 'EarthNG: ' .. tostring(text), category = 'e2r_edit', icon = 'edit'})
  end
end

-- the game host's history: a step done now, kept for Ctrl+Z
local function history(name, undo, redo)
  redo()
  S.undo[#S.undo + 1] = {name = name, undo = undo, redo = redo}
  if #S.undo > M.MOST then table.remove(S.undo, 1) end
  S.redo = {}
end

function M.undo()
  local step = table.remove(S.undo)
  if not step then return false end
  step.undo()
  S.redo[#S.redo + 1] = step
  notify('undo: ' .. step.name)
  return true
end

function M.redo()
  local step = table.remove(S.redo)
  if not step then return false end
  step.redo()
  S.undo[#S.undo + 1] = step
  notify('redo: ' .. step.name)
  return true
end

local function begin(title)
  local g = im()
  if not g then return false end
  S.open = S.open or g.BoolPtr(true)
  g.SetNextWindowSize(g.ImVec2(420, 640), g.Cond_FirstUseEver)
  g.SetNextWindowPos(g.ImVec2(20, 80), g.Cond_FirstUseEver)
  local shown = g.Begin(title .. '##e2rEditPlay', S.open)
  return shown
end

local function finish()
  local g = im()
  if g then g.End() end
end

M.host = {name = 'game', history = history, notify = notify, begin = begin, finish = finish,
  undo = function() return M.undo() end, redo = function() return M.redo() end,
  exit = function() M.stop() end}

-- (the world editor has the tool already: there "Edit this place" opens its window)
local function editorOn() return editor and editor.active end

function M.start()
  if S.on then return true end
  if not ui.inLevel() then return false, 'not in the EarthNG world' end
  if editorOn() then
    if editor.showWindow then editor.showWindow('earthngEdit') end
    if editor.selectEditMode and editor.editModes and editor.editModes.earthngEdit then
      editor.selectEditMode(editor.editModes.earthngEdit)
    end
    return true, 'editor'
  end
  S.on = true
  S.open = nil
  ui.setup()
  S.wasFree = commands and commands.isFreeCamera and commands.isFreeCamera() or false
  if commands and commands.setFreeCamera and not S.wasFree then commands.setFreeCamera() end
  -- (the push answers nothing: `S.mapOn = push(...) and true` stayed nil, the map was never popped,
  -- and Esc went to the edit tool instead of the pause menu for good, issue #73)
  if type(pushActionMapHighestPriority) == 'function' then
    pushActionMapHighestPriority('EarthNGEdit')
    S.mapOn = true
  end
  ui.host = M.host
  ui.state.mode = 'pick'
  notify('editing this place: Esc leaves, the right mouse button turns the camera')
  return true
end

function M.stop()
  if not S.on then return false end
  S.on = false
  if ui.state.rebuildAt or (ui.state.pending or 0) > 0 then ui.flush() end
  if S.mapOn and type(popActionMap) == 'function' then popActionMap('EarthNGEdit') end
  S.mapOn = false
  if commands and commands.setGameCamera and not S.wasFree then commands.setGameCamera() end
  if ui.host == M.host then ui.host = nil end
  ui.state.hover, ui.state.ghost, ui.state.press, ui.state.drag = nil, nil, nil, nil
  return true
end

function M.toggle()
  if S.on then return M.stop() end
  return M.start()
end

function M.isOn() return S.on end

function M.onUpdate(dtReal)
  if not S.on then return end
  if not ui.inLevel() or editorOn() then M.stop(); return end
  ui.host = M.host
  ui.update(dtReal)
  ui.window()
  if S.open and not S.open[0] then M.stop() end
end

function M.onClientEndMission() M.stop() end
function M.onEditorActivated() M.stop() end

return M
