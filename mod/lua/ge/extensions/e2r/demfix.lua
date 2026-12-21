-- Local DEM patches (earthng/dem_patch.py): a finer elevation model laid over one region of a
-- country pack, as a delta on a world-anchored lattice of the region's frame (12.5 m).
--
-- A patch is a mod of its own (earthng_demfix_<name>.zip: earthng/demfix/<name>.json + .bin);
-- the planet carries only this code. GE finds the patches of the region it streams (M.forRegion)
-- and hands their paths to the build as options.demFix; the build (GE or a worker's VM) puts its
-- cells' grids through M.apply before anything reads a height, the real pack only. A grid the patch
-- reaches is resampled onto the patch's step, which divides the grid's own (25 m), so where the
-- delta is 0 the surface is the pack's exactly (bilinear on bilinear), and the delta is added at
-- each node. The new grid keeps the source's step (grid.step): the tile's lattice and the roads'
-- pull stay as they are. A patch names its region and, for every cell it reaches, the sum of that
-- cell's heights: a cell of other heights (another pack, a rebuilt one) is left as it is.
-- No patch, an unknown region or E2R_DEMFIX = false: the grids as they are.
local M = {}

M.SCHEMA = 'earthng-demfix-v1'
M.DIR = '/earthng/demfix/'
-- the sum of a cell's heights may differ in its last digits between Python and here
M.SUM_EPS = .05

local loaded = {}                                  -- path -> patch, or false
local sums = setmetatable({}, {__mode = 'k'})      -- source grid -> sum of its heights
local done = setmetatable({}, {__mode = 'k'})      -- source grid -> {[patch] = grid or false}
M.stats = {grids = 0, kept = 0, mismatched = 0}

-- File access, replaceable by the tests: a JSON table and a file's bytes, or nil.
M.readJson = function(path)
  local ok, d = pcall(jsonReadFile, path)
  return ok and type(d) == 'table' and d or nil
end
M.readBytes = function(path)
  local f = io.open(path, 'rb')
  if not f then return nil end
  local s = f:read('*a')
  f:close()
  return s
end

local function finite(v) return type(v) == 'number' and v == v and v > -math.huge and v < math.huge end

-- The patch at path, or nil: its header and its deltas in metres (row by row, y up).
function M.load(path)
  local hit = loaded[path]
  if hit ~= nil then return hit or nil end
  loaded[path] = false
  local d = M.readJson(path)
  if type(d) ~= 'table' or d.schema ~= M.SCHEMA or type(d.rect) ~= 'table' or not finite(d.step) or d.step <= 0
      or not finite(d.nx) or not finite(d.ny) or type(d.cells) ~= 'table' or type(d.data) ~= 'string' then
    return nil
  end
  -- the folder of a VFS path, or of a Windows one an offline census hands in (17.12)
  local dir = path:match('^(.*[/\\])') or ''
  local bytes = M.readBytes(dir .. d.data)
  local n = d.nx * d.ny
  if type(bytes) ~= 'string' or #bytes ~= 2 * n then return nil end
  local scale, delta, byte = d.scale or 10, {}, string.byte
  for k = 1, n do
    local lo, hi = byte(bytes, 2 * k - 1, 2 * k)
    local v = lo + hi * 256
    if v >= 32768 then v = v - 65536 end
    delta[k] = v / scale
  end
  d.delta = delta
  loaded[path] = d
  return d
end

-- forget what was read (a new session's patches, the tests)
function M.reset()
  loaded = {}
  sums = setmetatable({}, {__mode = 'k'})
  done = setmetatable({}, {__mode = 'k'})
  M.found = nil
  M.stats = {grids = 0, kept = 0, mismatched = 0}
end

local function sumOf(grid)
  local s = sums[grid]
  if s then return s end
  s = 0
  for _, h in ipairs(grid.heights) do s = s + h end
  sums[grid] = s
  return s
end

-- The delta of a patch at a node of its lattice (gi, gj from its rect's corner), 0 off it.
local function deltaAt(p, gi, gj)
  if gi < 0 or gj < 0 or gi > p.nx - 1 or gj > p.ny - 1 then return 0 end
  return p.delta[gj * p.nx + gi + 1] or 0
end

-- The grid resampled onto the patch with its delta, or nil when the patch does not take it.
function M.over(grid, p)
  if type(grid) ~= 'table' or grid.pack or type(grid.heights) ~= 'table' or type(grid.rect) ~= 'table' then return nil end
  local box, nx, ny = grid.rect, grid.nx or 0, grid.ny or 0
  if nx < 2 or ny < 2 or #grid.heights ~= nx * ny then return nil end
  local r = p.rect
  if box[3] < r[1] or box[1] > r[3] or box[4] < r[2] or box[2] > r[4] then return nil end
  local memo = done[grid]
  if memo and memo[p] ~= nil then return memo[p] or nil end
  memo = memo or {}
  done[grid] = memo
  memo[p] = false
  local cs, step = p.cellSize or (box[3] - box[1]), p.step
  local i, j = math.floor(box[1] / cs + .5), math.floor(box[2] / cs + .5)
  local entry = p.cells[i .. '_' .. j]
  local w, h = box[3] - box[1], box[4] - box[2]
  if type(entry) ~= 'table' or entry.nx ~= nx or entry.ny ~= ny or math.abs(w - cs) > 1e-6 or math.abs(h - cs) > 1e-6 then
    return nil
  end
  if not finite(entry.sum) or math.abs(sumOf(grid) - entry.sum) > M.SUM_EPS then
    M.stats.mismatched = M.stats.mismatched + 1
    return nil
  end
  -- the patch's nodes over the cell, on its own lattice: the grid's step a whole multiple of it
  local mx, my = w / step, h / step
  if math.abs(mx - math.floor(mx + .5)) > 1e-6 or math.abs(my - math.floor(my + .5)) > 1e-6 then return nil end
  mx, my = math.floor(mx + .5), math.floor(my + .5)
  local fx, fy = mx / (nx - 1), my / (ny - 1)
  if math.abs(fx - math.floor(fx + .5)) > 1e-9 or math.abs(fy - math.floor(fy + .5)) > 1e-9 then return nil end
  fx, fy = math.floor(fx + .5), math.floor(fy + .5)
  local oi, oj = (box[1] - r[1]) / step, (box[2] - r[2]) / step
  if math.abs(oi - math.floor(oi + .5)) > 1e-6 or math.abs(oj - math.floor(oj + .5)) > 1e-6 then return nil end
  oi, oj = math.floor(oi + .5), math.floor(oj + .5)
  local src, heights, k, any = grid.heights, {}, 0, false
  for gj = 0, my do
    local cy = math.min(ny - 2, math.floor(gj / fy))
    local ty = gj / fy - cy
    for gi = 0, mx do
      local cx = math.min(nx - 2, math.floor(gi / fx))
      local tx = gi / fx - cx
      local row = cy * nx + cx + 1
      local base = (src[row] * (1 - tx) + src[row + 1] * tx) * (1 - ty) + (src[row + nx] * (1 - tx) + src[row + nx + 1] * tx) * ty
      local d = deltaAt(p, oi + gi, oj + gj)
      if d ~= 0 then any = true end
      k = k + 1
      heights[k] = base + d
    end
  end
  if not any then M.stats.kept = M.stats.kept + 1; return nil end
  local out = {rect = box, nx = mx + 1, ny = my + 1, heights = heights,
    -- the source's own step: the tile's lattice and the roads' pull stay as they were
    step = grid.step or w / (nx - 1), demfix = p.name, source = grid}
  memo[p] = out
  M.stats.grids = M.stats.grids + 1
  return out
end

-- The terrain list with every grid a patch takes replaced (a new list), else the same list.
-- paths: options.demFix.
function M.apply(terrain, paths)
  if type(paths) ~= 'table' or #paths == 0 or type(terrain) ~= 'table' then return terrain end
  local patches = {}
  for _, path in ipairs(paths) do
    local p = type(path) == 'string' and M.load(path)
    if p then patches[#patches + 1] = p end
  end
  if #patches == 0 then return terrain end
  local out, changed = {}, false
  for k, grid in ipairs(terrain) do
    local g = grid
    for _, p in ipairs(patches) do g = M.over(g, p) or g end
    out[k] = g
    if g ~= grid then changed = true end
  end
  return changed and out or terrain
end

-- The patches mounted for a region (GE: they are listed once a session), or nil.
-- on: the player's switch (nil: the console's E2R_DEMFIX, else on).
function M.forRegion(regionId, on)
  if on == nil then on = rawget(_G, 'E2R_DEMFIX') end
  if on == false or type(regionId) ~= 'string' then return nil end
  if not M.found then
    M.found = {}
    local ok, files = pcall(function() return FS:findFiles(M.DIR, '*.json', 0, false, false) end)
    for _, path in ipairs(ok and type(files) == 'table' and files or {}) do
      local d = M.readJson(path)
      if type(d) == 'table' and d.schema == M.SCHEMA and type(d.region) == 'string' then
        local list = M.found[d.region] or {}
        list[#list + 1] = path
        M.found[d.region] = list
      end
    end
    for _, list in pairs(M.found) do table.sort(list) end
  end
  return M.found[regionId]
end

return M
