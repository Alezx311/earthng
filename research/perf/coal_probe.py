"""Where abort 34 (NYICOAL) comes from (4.12): for each side trace that fails with it, the parent
trace (where it starts), the exit, how many numbers are live in the exit's snapshot (more than the
16 XMM registers is the usual cause: a lower frame's slots are all live at an exit, AGENTS.md) and
the parent's IR just before the snapshot. Game vehicle VM JIT limits.

  coal_probe.py --pack <zip> [--lat .. --lon .. [--tiles 3]] [--gen <file>] [--top 8]

With --lat/--lon: tiles in a row east of the landing's, built twice (the second build counted).
Without: the mesh collector alone on a 200 x 200 grid of ground and road triangles. The IR op
names follow LuaJIT 2.1's lj_ir.h (the game's jit.vmdef does not load; an unknown op prints its
number). lupa's LuaJIT segfaults now and then: a run that prints nothing has crashed."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import bench_native  # noqa: E402

PROBE = r'''
local util = package.loaded['jit.util'] or package.preload['jit.util']()
local OPS = {'LT','GE','LE','GT','ULT','UGE','ULE','UGT','EQ','NE','ABC','RETF','NOP','BASE','PVAL','GCSTEP','HIOP',
  'LOOP','USE','PHI','RENAME','PROF','KPRI','KINT','KGC','KPTR','KKPTR','KNULL','KNUM','KINT64','KSLOT','BNOT','BSWAP',
  'BAND','BOR','BXOR','BSHL','BSHR','BSAR','BROL','BROR','ADD','SUB','MUL','DIV','MOD','POW','NEG','ABS','LDEXP','MIN',
  'MAX','FPMATH','ADDOV','SUBOV','MULOV','AREF','HREFK','HREF','NEWREF','UREFO','UREFC','FREF','TMPREF','STRREF','LREF',
  'ALOAD','HLOAD','ULOAD','FLOAD','XLOAD','SLOAD','VLOAD','ALEN','ASTORE','HSTORE','USTORE','FSTORE','XSTORE','SNEW',
  'XSNEW','TNEW','TDUP','CNEW','CNEWI','BUFHDR','BUFPUT','BUFSTR','TBAR','OBAR','XBAR','CONV','TOBIT','TOSTR','STRTO',
  'CALLN','CALLA','CALLL','CALLS','CALLXS','CARG'}
local P = {starts = {}, found = {}, counts = {}, on = false}
local function loc(func, pc)
  local info = type(func) == 'function' and util.funcinfo(func, pc) or {}
  return tostring(info.loc or '?')
end
local function irline(tr, ref)
  local m, ot, op1, op2 = util.traceir(tr, ref)
  if not m then return '' end
  local op = OPS[math.floor(ot / 256) + 1] or ('op' .. math.floor(ot / 256))
  local function k(o)
    if o < 0 then local ok, v = pcall(util.tracek, tr, o); return ok and ('K' .. tostring(v)) or tostring(o) end
    return tostring(o)
  end
  return string.format('%04d %-6s t%-3d %10s %10s', ref, op, ot % 256, k(op1), k(op2))
end
jit.attach(function(what, tr, func, pc, a, b)
  if what == 'start' then
    P.starts[tr] = {parent = a, exit = b, at = loc(func, pc)}
  elseif what == 'abort' and P.on then
    local s = P.starts[tr]
    if a == 34 and s and s.parent and s.parent > 0 then
      local key = s.parent .. '/' .. s.exit .. ' ' .. s.at
      P.counts[key] = (P.counts[key] or 0) + 1
      if not P.found[key] then
        local info = util.traceinfo(s.parent)
        local lines = {string.format('exit %s of trace %d (starts %s, %d IR, %d exits), side trace at %s', s.exit, s.parent,
          P.starts[s.parent] and P.starts[s.parent].at or '?', info and info.nins or 0, info and info.nexit or 0, s.at)}
        local snap = util.tracesnap(s.parent, s.exit)
        if snap then
          local ref = snap[0]
          local nums, others, consts = {}, 0, 0
          for k = 1, #snap do
            local e = snap[k]
            local r = e % 65536 - 0x8000
            if r < 0 then consts = consts + 1 else
              local _, ot = util.traceir(s.parent, r)
              if ot and ot % 32 == 14 then nums[#nums + 1] = math.floor(e / 16777216) .. ':' .. r else others = others + 1 end
            end
          end
          lines[#lines + 1] = string.format('  snapshot at %d, %d slots: numbers %d (slot:ref %s), others %d, constants %d',
            ref, #snap, #nums, table.concat(nums, ' '), others, consts)
          for r = math.max(1, ref - 12), ref + 1 do lines[#lines + 1] = '  ' .. irline(s.parent, r) end
        end
        P.found[key] = table.concat(lines, string.char(10))
      end
    end
  end
end, 'trace')
return P
'''

GRID = r'''
local gen, P, n = ...
local collector
for k = 1, 200 do
  local name, v = debug.getupvalue(gen.build, k)
  if not name then break end
  if name == 'collector' then collector = v end
end
local c = collector({0, 0, 500, 500}, 'k', 'scene', function() end, nil)
local step = 500 / n
local function h(x, y) return math.sin(x * .05) * 3 + math.cos(y * .07) * 2 end
for pass = 1, 2 do
  P.on = pass == 2
  for iy = 0, n - 1 do
    for ix = 0, n - 1 do
      local x0, y0, x1, y1 = ix * step, iy * step, (ix + 1) * step, (iy + 1) * step
      local a, b = {x0, y0, h(x0, y0), nil, nil, 0, 0, 1}, {x1, y0, h(x1, y0), nil, nil, 0, 0, 1}
      local cc, d = {x1, y1, h(x1, y1), nil, nil, 0, 0, 1}, {x0, y1, h(x0, y1), nil, nil, 0, 0, 1}
      c.triangle('ground', a, b, cc, true)
      c.triangle('ground', a, cc, d, true)
      if (ix + iy) % 3 == 0 then
        local p, q, r, s = {x0, y0, 1}, {x1, y0, 1}, {x1, y1, 1.2}, {x0, y1, 1.2}
        c.triangle('road', p, q, r, true)
        c.triangle('road', p, r, s, true)
      end
    end
  end
end
'''

TILES = r'''
local native, gen, P, i0, j0, tiles = ...
local function upvalue(f, name)
  for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
end
local active = upvalue(native.update, 'active')
local d = active.region.data
local loadCell = upvalue(upvalue(native.update, 'buildTile'), 'loadCell')
local function run(fn)
  local co = coroutine.create(fn)
  while true do
    local ok, a1, a2, a3, a4, a5 = coroutine.resume(co)
    if not ok then error(a1) end
    if coroutine.status(co) == 'dead' then return a1, a2, a3, a4, a5 end
  end
end
local s = d.cellSize
collectgarbage('stop')
for pass = 1, 2 do
  P.on = pass == 2
  for t = 0, tiles - 1 do
    local i, j = i0 + t, j0
    local cells = {}
    for ci = math.floor((i * 500 - 40) / s), math.ceil(((i + 1) * 500 + 40) / s) - 1 do
      for cj = math.floor((j * 500 - 40) / s), math.ceil(((j + 1) * 500 + 40) / s) - 1 do
        local c = run(function() return loadCell(ci .. '_' .. cj, ci, cj, {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}) end)
        if c then cells[#cells + 1] = c end
      end
    end
    collectgarbage('collect'); collectgarbage('stop')
    run(function() return gen.build(cells, i, j, {tileSize = 500, pause = function() end,
      seaLevel = d.seaLevel, look = d.look, groundBlock = true, houseArt = true, ownArt = true}) end)
  end
end
collectgarbage('restart')
'''

REPORT = r'''
local P, top = ...
jit.attach(function() end)
local list = {}
for key, n in pairs(P.counts) do list[#list + 1] = {key, n} end
table.sort(list, function(x, y) return x[2] > y[2] end)
local text = {}
for k = 1, math.min(top, #list) do text[#text + 1] = list[k][2] .. ' aborts: ' .. P.found[list[k][1]] end
return #list == 0 and 'no abort 34' or table.concat(text, string.char(10))
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float)
    p.add_argument('--lon', type=float)
    p.add_argument('--tiles', type=int, default=3)
    p.add_argument('--gen', type=Path, default=ROOT / 'mod/lua/ge/extensions/e2r/generator.lua')
    p.add_argument('--top', type=int, default=8)
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, game_structs=True, houses=True, terrain=True, game_modules=True)
    lua.execute('jit.flush()')
    lua.execute("jit.opt.start('minstitch=10000000', 'maxtrace=2000', 'maxmcode=4000', 'maxside=10', 'hotexit=200')")
    gen = lua.eval('function(source) return assert(load(source, "@generator.lua"))() end')(a.gen.read_text(encoding='utf8'))
    probe = lua.execute(PROBE)
    if a.lat is None:
        lua.execute(GRID, gen, probe, 200)
    else:
        native = mods['native']
        native.refresh()
        job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
        if job.state == 'error':
            sys.exit(job.message)
        land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                        'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
        lua.execute(TILES, native, gen, probe, int(land[0] // 500), int(land[1] // 500), a.tiles)
    print(lua.execute(REPORT, probe, a.top))


if __name__ == '__main__':
    main()
