-- A loaded module takes its file anew without a restart (the developer's loop, earthng/dev).
--
-- The new source runs over the table the module already is: its first `local M = {}` becomes
-- `local M = (...)` and the chunk is called with the loaded table, emptied. Every file that
-- required the module keeps its reference and calls the new functions. What does not follow:
-- the module's own file-level locals start empty (caches, handles), and a function or a table
-- another file copied out of the module at load stays the old one (the caller's own business:
-- earthng/dev/modules.py names what to bind again for each module).
--
-- Runs in GE Lua and in a tile worker's VM alike (tileworker.lua M.reload). A worker's VM is
-- sandboxed: the debug library's upvalue calls are refused there, which is why the swap is done
-- through the module's table and not through the locals that hold it (research/devloop, 30.11).
local M = {}
M.PREFIX = 'ge/extensions/e2r/'

local function slurp(path)
  local reader = rawget(_G, 'readFile')
  local text = type(reader) == 'function' and reader(path) or nil
  if text then return text end
  local f = io.open(path, 'r')
  if not f then return nil end
  text = f:read('*a')
  f:close()
  return text
end
M.read = slurp

-- The source with its module table taken from the chunk's first argument, or nil when the file
-- has no such line. Two shapes: `local M = {}` and `local M = {fields}` at the start of a line;
-- the second copies its fields into the argument (no new local: world.lua stands at LuaJIT's
-- limit of 200). Line numbers stay as they were. The literal is found by its balanced braces: a
-- brace inside a string or a comment of it is not understood (test_dev_reload.py compiles the
-- rewritten source of every module the loop swaps).
function M.rewrite(src)
  local text, n = ('\n' .. src):gsub('\nlocal M = (%b{})', function(literal)
    if literal:match('^{%s*}$') then return '\nlocal M = (...)' end
    return '\nlocal M = (function(t, l) for k, v in pairs(l) do t[k] = v end return t end)((...), ' .. literal .. ')'
  end, 1)
  if n ~= 1 then return nil end
  return text:sub(2)
end

-- swap(name, src, carry): the module `name` (its file's name in e2r/) runs `src` over its table.
-- carry: fields of the table that keep their values (state the module holds on itself).
-- Returns true and the source's size, or false and why; a module that fails keeps what it was.
function M.swap(name, src, carry)
  local modName = M.PREFIX .. name
  local old = package.loaded[modName]
  if type(old) ~= 'table' then return false, 'not loaded' end
  local text = M.rewrite(src)
  if not text then return false, 'no "local M = {...}" line' end
  local chunk, err = loadstring(text, '@/lua/' .. modName .. '.lua')
  if not chunk then return false, tostring(err) end
  local saved = {}
  for k, v in pairs(old) do saved[k] = v end
  for k in pairs(saved) do old[k] = nil end
  local ok, res = pcall(chunk, old)
  if ok and res ~= old then ok, res = false, 'the file does not return its M' end
  if not ok then
    for k in pairs(old) do old[k] = nil end
    for k, v in pairs(saved) do old[k] = v end
    return false, tostring(res)
  end
  for _, k in ipairs(carry or {}) do
    if saved[k] ~= nil then old[k] = saved[k] end
  end
  return true, #src
end

-- reload(entry): entry = {name, data = true for a file that is only `return {...}`, carry}.
-- A data module is forgotten and required again (who holds its table is reloaded after it, in the
-- caller's order). Returns 'swapped' | 'data' | 'absent' (never loaded here: the next require
-- reads the new file), or nil and why.
function M.reload(entry)
  local modName = M.PREFIX .. entry.name
  if package.loaded[modName] == nil then return 'absent' end
  if entry.data then
    local old = package.loaded[modName]
    package.loaded[modName] = nil
    local ok, err = pcall(require, modName)
    if not ok then
      package.loaded[modName] = old
      return nil, tostring(err)
    end
    return 'data'
  end
  local src = slurp('/lua/' .. modName .. '.lua')
  if not src then return nil, 'no file /lua/' .. modName .. '.lua' end
  local ok, why = M.swap(entry.name, src, entry.carry)
  if not ok then return nil, why end
  return 'swapped'
end

-- reloadAll(list): each entry in order. Returns {name = result or 'ERROR why'} and how many failed.
function M.reloadAll(list)
  local out, failed = {}, 0
  for _, entry in ipairs(list or {}) do
    local res, why = M.reload(entry)
    if not res then failed = failed + 1 end
    out[entry.name] = res or ('ERROR ' .. tostring(why))
  end
  return out, failed
end

return M
