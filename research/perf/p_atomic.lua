-- What the GE collector's long single steps are (out/perf p48/p49 spikeLog: engine LuaGC steps of
-- 20-66 ms every few seconds, most with the heap unchanged across them): the atomic step, one big
-- table, or a big free? (test_world.py --manual --probe [--walkers N], landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_atomic.lua
-- A cycle is run here in small steps (setstepmul STEPMUL, collectgarbage('step', 0) each), every
-- step timed with the heap after it. The atomic step is the one between the marking (the heap
-- does not fall) and the sweep (it falls). Per cycle: steps, ms, the longest steps
-- {index, ms, heap change KB, phase guess}, the index where the sweep starts.
-- Phases: base (as landed) x CYCLES, then walkers off (world.walkersSet 0) x CYCLES, then they are
-- set back.
local W = extensions.e2r_world
local CYCLES, STEPMUL, WAIT = 2, 400, 300
local out = {base = {}, nowalk = {}}
local function cycle()
  local old = collectgarbage('setstepmul', STEPMUL)
  -- finish the cycle in progress first
  for _ = 1, 4000000 do if collectgarbage('step', 0) then break end end
  local t, steps, top = hptimer(), 0, {}
  local kb = collectgarbage('count')
  local startKb, sweepAt, fell = kb, nil, 0
  for i = 1, 4000000 do
    local t0 = t:stop()
    local ended = collectgarbage('step', 0)
    local ms = t:stop() - t0
    local now = collectgarbage('count')
    local delta = now - kb
    kb = now
    steps = i
    -- (nothing is freed while marking: the first step the heap falls in is the atomic one, which
    -- runs on into the sweep of the strings)
    if delta < -0.5 and not sweepAt then sweepAt = i end
    if delta < -64 then fell = fell + 1 end
    if ms >= 2 then
      top[#top + 1] = {i, math.floor(ms * 10) / 10, math.floor(delta)}
      if #top > 40 then
        table.sort(top, function(a, b) return a[2] > b[2] end)
        top[#top] = nil
      end
    end
    if ended then break end
  end
  local total = t:stop()
  collectgarbage('setstepmul', old)
  table.sort(top, function(a, b) return a[2] > b[2] end)
  local rows = {}
  for k = 1, math.min(10, #top) do
    local r = top[k]
    local phase = not sweepAt and '?' or (r[1] < sweepAt and 'mark') or (r[1] == sweepAt and 'atomic') or 'sweep'
    rows[k] = string.format('#%d %.1f ms %+d KB %s', r[1], r[2], r[3], phase)
  end
  return {steps = steps, ms = math.floor(total), sweepAt = sweepAt, bigFalls = fell, heapMB = math.floor(startKb / 1024),
    endMB = math.floor(collectgarbage('count') / 1024), top = rows}
end
local phase, n, wait = 'base', 0, 30
return P.task(function()
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'base' then
    out.base[#out.base + 1] = cycle()
    n, wait = n + 1, 60
    if n >= CYCLES then
      phase, n, wait = 'nowalk', 0, WAIT
      local okG, walkers = pcall(W.walkersGet)
      out.walkersBefore = okG and walkers or nil
      pcall(W.walkersSet, 0, os.clock())
    end
    return nil
  end
  if phase == 'nowalk' then
    out.nowalk[#out.nowalk + 1] = cycle()
    n, wait = n + 1, 60
    if n >= CYCLES then
      if out.walkersBefore and out.walkersBefore > 0 then pcall(W.walkersSet, out.walkersBefore, os.clock()) end
      return out
    end
    return nil
  end
end)
