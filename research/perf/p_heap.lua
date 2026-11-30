-- What the GE Lua heap holds (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 900 -f research/perf/p_heap.lua
-- p40-user-a (the user's 993 / 3056 m, 410 walkers): the heap 430-820 MB, 121 cycles of the collector
-- in the drive, its pace 2.2 ms of every frame: a cycle marks what is live, so the live heap's objects
-- are its cost. Walks from the world's S and the e2r modules (one visited set: a shared object counts
-- under the first path met), a few thousand objects a frame, and tells for each path (S.<k1>.<k2>.<k3>,
-- a numeric or a many-keyed table's key as *): tables, their slots, strings and their bytes, functions,
-- userdata / cdata, and bytes as LuaJIT lays them out (a table 56 + 8 an array slot + 24 a hash node;
-- a string 24 + its length; a closure 40 + 8 an upvalue).
local W = extensions.e2r_world
local S = W.dbg().S
local BUDGET_MS, DEPTH = 8, 3
local seen = {}
local stack = {}
local by = {}
local total = {objects = 0, bytes = 0}
local function row(label)
  local r = by[label]
  if not r then r = {tables = 0, slots = 0, strings = 0, strBytes = 0, funcs = 0, udata = 0, bytes = 0}; by[label] = r end
  return r
end
local function push(v, label, depth)
  local t = type(v)
  if t == 'table' or t == 'function' or t == 'userdata' or t == 'thread' or t == 'string' or t == 'cdata' then
    if seen[v] then return end
    seen[v] = true
    stack[#stack + 1] = {v, label, depth}
  end
end
local function childLabel(label, depth, k, many)
  if depth >= DEPTH then return label end
  if type(k) == 'string' and not many then return label .. '.' .. k end
  return label .. '.*'
end
local roots = {{S, 'S'}}
for name, mod in pairs(package.loaded) do
  if type(name) == 'string' and name:find('e2r', 1, true) and type(mod) == 'table' then
    roots[#roots + 1] = {mod, 'mod:' .. name:gsub('^.*/', '')}
  end
end
for _, r in ipairs(roots) do push(r[1], r[2], 1) end
local heapStart = collectgarbage('count')
local frames = 0
return P.task(function()
  frames = frames + 1
  local t = hptimer()
  while #stack > 0 do
    if t:stop() > BUDGET_MS then return nil end
    local top = stack[#stack]
    stack[#stack] = nil
    local v, label, depth = top[1], top[2], top[3]
    local tv = type(v)
    local r = row(label)
    total.objects = total.objects + 1
    if tv == 'string' then
      r.strings, r.strBytes = r.strings + 1, r.strBytes + #v
      r.bytes = r.bytes + 24 + #v
    elseif tv == 'table' then
      local n, arr = 0, #v
      local strKeys = 0
      if depth < DEPTH then
        for k in pairs(v) do if type(k) == 'string' then strKeys = strKeys + 1; if strKeys > 64 then break end end end
      end
      local many = strKeys > 64
      for k, val in pairs(v) do
        n = n + 1
        local cl = childLabel(label, depth, k, many)
        push(k, cl, depth + 1)
        push(val, cl, depth + 1)
      end
      local mt = getmetatable(v)
      if type(mt) == 'table' then push(mt, label .. '.<mt>', depth + 1) end
      r.tables, r.slots = r.tables + 1, r.slots + n
      local hash = math.max(0, n - arr)
      r.bytes = r.bytes + 56 + 8 * arr + 24 * hash
    elseif tv == 'function' then
      r.funcs = r.funcs + 1
      local ups = 0
      for i = 1, 255 do
        local name, val = debug.getupvalue(v, i)
        if not name then break end
        ups = ups + 1
        push(val, label, depth)
      end
      r.bytes = r.bytes + 40 + 8 * ups
    else
      r.udata = r.udata + 1
      r.bytes = r.bytes + 32
    end
  end
  local list = {}
  local counted = 0
  for label, r in pairs(by) do
    counted = counted + r.bytes
    if r.bytes > 256 * 1024 or r.tables > 2000 then
      list[#list + 1] = string.format('%-48s %8.1f MB  tables %8d slots %9d  strings %8d (%7.1f MB) funcs %6d ud %6d',
        label, r.bytes / 1048576, r.tables, r.slots, r.strings, r.strBytes / 1048576, r.funcs, r.udata)
    end
  end
  table.sort(list, function(a, b)
    return tonumber(a:match('(%d+%.%d) MB')) > tonumber(b:match('(%d+%.%d) MB'))
  end)
  return {heapStartMB = heapStart / 1024, heapNowMB = collectgarbage('count') / 1024, countedMB = counted / 1048576,
    objects = total.objects, frames = frames, rows = list}
end)
