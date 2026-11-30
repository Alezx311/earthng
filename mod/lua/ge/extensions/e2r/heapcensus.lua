-- What the GE Lua heap holds, by path (automation only: test_world.py --heap-census, at the end of
-- the drive; research/perf/p_heap.lua is the same in a probe).
-- out/perf p40-user-a (the user's 993 / 3056 m, 410 walkers): the heap 450 MB at the landing, 750-820
-- MB from 4 to 7 minutes into the drive, the collector's cycles every 2 s there (gc.lua: its room
-- under the engine's 4/3 gone), 2.2 ms of every frame. A cycle marks what is live: its objects.
-- Walks from the roots given breadth first (one visited set: a shared object counts under the
-- shortest path, the first root's on a tie; depth first, p44-census put 444 MB of tables under
-- S.*.W, the walkers' state, which a synthetic drive holds at 2 MB) and
-- tells for each path (root.k1.k2.k3, a numeric or a many-keyed table's key as *): tables, their
-- slots, strings and their bytes, functions, userdata / cdata, and bytes as LuaJIT lays them out (a
-- table 56 + 8 an array slot + 24 a hash node; a string 24 + its length; a closure 40 + 8 an upvalue).
-- Field names (a record's string keys) are not walked: the same few strings in every table. Strings
-- are counted once each up to STRINGS of them, then every time they are met.
local M = {DEPTH = 4, MIN_BYTES = 256 * 1024, MIN_TABLES = 2000, ROWS = 80, STRINGS = 30000000, BIG = 40}

function M.run(roots)
  -- one visited set a type: a single one overflowed (LuaJIT's 2^26 hash slots: tens of millions of
  -- strings, tables and closures in the landed heap, probe p_heap 29.11)
  local seen = {table = {}, ['function'] = {}, userdata = {}, thread = {}, string = {}, cdata = {}}
  local stack, by = {}, {}
  local head, tail = 0, 0   -- the FIFO in stack: entries head+1 .. tail
  local objects, strings = 0, 0
  -- the biggest single tables by slots, {slots, label, array part, a sample value's type}: a table
  -- written with a new object while the collector marks is traversed again whole in its atomic
  -- step (the driving atomic step 25-41 ms against 3-8 ms with nothing written, out/perf p50)
  local big, bigMin = {}, 0
  local depthMax = M.DEPTH
  local function row(label)
    local r = by[label]
    if not r then r = {0, 0, 0, 0, 0, 0, 0}; by[label] = r end   -- tables slots strings strBytes funcs udata bytes
    return r
  end
  local function push(v, label, depth)
    local tv = type(v)
    local set = seen[tv]
    if set and not set[v] then
      if tv == 'string' then
        strings = strings + 1
        if strings <= M.STRINGS then set[v] = true end
      else
        set[v] = true
      end
      local n = tail
      stack[n + 1], stack[n + 2], stack[n + 3] = v, label, depth
      tail = n + 3
    end
  end
  seen.table[seen], seen.table[stack], seen.table[by] = true, true, true
  for _, set in pairs(seen) do seen.table[set] = true end
  for _, r in ipairs(roots) do push(r[1], r[2], 1) end
  while head < tail do
    local v, label, depth = stack[head + 1], stack[head + 2], stack[head + 3]
    stack[head + 1], stack[head + 2], stack[head + 3] = nil, nil, nil
    head = head + 3
    local tv = type(v)
    local r = row(label)
    objects = objects + 1
    if tv == 'string' then
      r[3], r[4], r[7] = r[3] + 1, r[4] + #v, r[7] + 24 + #v
    elseif tv == 'table' then
      local count, arr, strKeys = 0, #v, 0
      if depth < depthMax then
        for k in pairs(v) do if type(k) == 'string' then strKeys = strKeys + 1; if strKeys > 64 then break end end end
      end
      local many = strKeys > 64
      for k, val in pairs(v) do
        count = count + 1
        local cl = label
        if depth < depthMax then cl = (type(k) == 'string' and not many) and (label .. '.' .. k) or (label .. '.*') end
        if type(k) ~= 'string' or many then push(k, cl, depth + 1) end
        push(val, cl, depth + 1)
      end
      local mt = getmetatable(v)
      if type(mt) == 'table' then push(mt, label .. '.<mt>', depth + 1) end
      r[1], r[2] = r[1] + 1, r[2] + count
      if count > bigMin or #big < M.BIG then
        local sample = arr > 0 and type(v[1]) or type(next(v) ~= nil and select(2, next(v)) or nil)
        if #big < M.BIG then
          big[#big + 1] = {count, label, arr, sample}
        else
          local at = 1
          for k = 2, #big do if big[k][1] < big[at][1] then at = k end end
          big[at] = {count, label, arr, sample}
        end
        bigMin = math.huge
        for k = 1, #big do if big[k][1] < bigMin then bigMin = big[k][1] end end
        if #big < M.BIG then bigMin = 0 end
      end
      r[7] = r[7] + 56 + 8 * arr + 24 * math.max(0, count - arr)
    elseif tv == 'function' then
      r[5] = r[5] + 1
      local ups = 0
      for i = 1, 255 do
        local name, val = debug.getupvalue(v, i)
        if not name then break end
        ups = ups + 1
        push(val, label, depth)
      end
      r[7] = r[7] + 40 + 8 * ups
    else
      r[6], r[7] = r[6] + 1, r[7] + 32
    end
  end
  local list, counted = {}, 0
  for label, r in pairs(by) do
    counted = counted + r[7]
    if r[7] > M.MIN_BYTES or r[1] > M.MIN_TABLES then list[#list + 1] = {label, r} end
  end
  table.sort(list, function(a, b) return a[2][7] > b[2][7] end)
  local rows = {}
  for k = 1, math.min(#list, M.ROWS) do
    local label, r = list[k][1], list[k][2]
    rows[k] = string.format('%-46s %7.1f MB tables %8d slots %9d strings %8d (%6.1f MB) funcs %6d ud %6d',
      label, r[7] / 1048576, r[1], r[2], r[3], r[4] / 1048576, r[5], r[6])
  end
  table.sort(big, function(a, b) return a[1] > b[1] end)
  local bigRows = {}
  for k, b in ipairs(big) do bigRows[k] = string.format('%9d slots (array %9d, %s) %s', b[1], b[3], tostring(b[4]), b[2]) end
  return {heapMB = collectgarbage('count') / 1024, countedMB = counted / 1048576, objects = objects, strings = strings,
    rows = rows, big = bigRows}
end

-- Which userdata die while driving, by kind (automation only: test_world.py --udata-census). The
-- collector's atomic step walks every userdata in the heap and moves the dead ones with a __gc to be
-- finalized (lj_gc_separateudata): 200 000 dead ColorF / MatrixF / Box3F took the step 2-5 -> 28-32
-- ms, FFI vec3 and tables nothing (probe-p52 p_udata). Every __gc found in the registry's metatables
-- (two levels down) is wrapped with a counter for the window; the kinds are named by a sample of each
-- the game makes, else by the metatable's own name fields. A proxy that makes itself again counts the
-- collector's cycles.
function M.udataStart()
  local names = {}
  local function sample(name, make)
    local ok, o = pcall(make)
    if ok and o ~= nil then
      local mt = getmetatable(o)
      if type(mt) == 'table' and not names[mt] then names[mt] = name .. ':' .. type(o) end
    end
  end
  sample('ColorF', function() return ColorF(0, 0, 0, 0) end)
  sample('ColorI', function() return ColorI(0, 0, 0, 0) end)
  sample('MatrixF', function() return MatrixF(true) end)
  sample('Box3F', function() return Box3F() end)
  sample('QuatF', function() return QuatF(0, 0, 0, 1) end)
  sample('Point4F', function() return Point4F(0, 0, 0, 0) end)
  sample('Point2F', function() return Point2F(0, 0) end)
  sample('hptimer', function() return hptimer() end)
  sample('vehicle', function() return getPlayerVehicle(0) end)
  sample('MissionGroup', function() return scenetree.findObject('MissionGroup') end)
  sample('getTransform', function() return getPlayerVehicle(0):getTransform() end)
  sample('getRotation', function() return getPlayerVehicle(0):getRotation() end)
  sample('getWorldBox', function() return getPlayerVehicle(0):getWorldBox() end)
  sample('asLinear4F', function() return ColorF(1, 1, 1, 1):asLinear4F() end)
  local C = {counts = {}, wrapped = {}, cycles = 0, t = hptimer(), kb = collectgarbage('count')}
  local seen = {}
  local function label(mt, key)
    if names[mt] then return names[mt] end
    for _, f in ipairs({'___type', '__name', '__type', '___class', 'className'}) do
      local v = rawget(mt, f)
      if type(v) == 'string' then return v end
    end
    return type(key) == 'string' and key or tostring(mt)
  end
  local function consider(mt, key)
    if type(mt) ~= 'table' or seen[mt] then return end
    seen[mt] = true
    local gc = rawget(mt, '__gc')
    if type(gc) ~= 'function' then return end
    local c = {name = label(mt, key), n = 0}
    C.counts[#C.counts + 1] = c
    C.wrapped[#C.wrapped + 1] = {mt, gc}
    rawset(mt, '__gc', function(u)
      c.n = c.n + 1
      return gc(u)
    end)
  end
  for mt in pairs(names) do consider(mt, nil) end
  for k, v in pairs(debug.getregistry()) do
    if type(v) == 'table' then
      consider(v, k)
      for k2, v2 in pairs(v) do
        if type(v2) == 'table' then consider(v2, k2) end
      end
    end
  end
  local function proxy()
    local u = newproxy(true)
    getmetatable(u).__gc = function()
      if C.on ~= false then C.cycles = C.cycles + 1; proxy() end
    end
  end
  proxy()
  M.udata = C
  return #C.wrapped
end

function M.udataStop()
  local C = M.udata
  if not C then return nil end
  C.on = false
  for _, w in ipairs(C.wrapped) do rawset(w[1], '__gc', w[2]) end
  local s = C.t:stop() / 1000
  table.sort(C.counts, function(a, b) return a.n > b.n end)
  local rows = {}
  for k = 1, math.min(#C.counts, 40) do
    local c = C.counts[k]
    if c.n == 0 then break end
    rows[k] = string.format('%9d (%8.0f a s) %s', c.n, c.n / s, c.name)
  end
  M.udata = nil
  return {s = s, cycles = C.cycles, kinds = #C.wrapped, rows = rows,
    heapMB = {C.kb / 1024, collectgarbage('count') / 1024}}
end

return M
