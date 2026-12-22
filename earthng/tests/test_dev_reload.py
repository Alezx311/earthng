"""hotswap.lua: a loaded module of the mod takes its file anew over its own table (earthng/dev).

The real generator.lua is swapped under LuaJIT too: what it builds after a swap is what a fresh
load builds, and a file of every module the manifest calls swappable can be rewritten.
"""
from pathlib import Path
import sys
import unittest

from lupa.luajit21 import LuaRuntime

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'dev'))
import modules  # noqa: E402  (earthng/dev/modules.py)

E2R = HERE.parent / 'mod/lua/ge/extensions/e2r'


def runtime():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.globals().hotswapSource = (E2R / 'hotswap.lua').read_text(encoding='utf8')
    lua.execute('''
      sources = {}
      readFile = function(path) return sources[path] end
      hotswap = assert(loadstring(hotswapSource, '@hotswap.lua'))()
      package.loaded['ge/extensions/e2r/hotswap'] = hotswap
      -- a module of the mod, required as the game requires it
      function define(name, src)
        sources['/lua/ge/extensions/e2r/' .. name .. '.lua'] = src
        package.preload['ge/extensions/e2r/' .. name] = function(...)
          return assert(loadstring(sources['/lua/ge/extensions/e2r/' .. name .. '.lua'], '@' .. name))(...)
        end
      end
    ''')
    return lua


class SwapTests(unittest.TestCase):
    def test_the_new_functions_are_called_through_the_same_table(self):
        lua = runtime()
        lua.execute('''
          define('toy', 'local M = {}\\nlocal calls = 0\\nfunction M.f() calls = calls + 1; return "old" .. calls end\\nM.T = {1}\\nreturn M')
          local toy = require('ge/extensions/e2r/toy')
          local held, copied = toy, toy.f
          assert(toy.f() == 'old1')
          sources['/lua/ge/extensions/e2r/toy.lua'] = 'local M = {}\\nfunction M.f() return "new" end\\nM.T = {2}\\nM.g = true\\nreturn M'
          assert(hotswap.reload({name = 'toy'}) == 'swapped')
          assert(require('ge/extensions/e2r/toy') == held, 'the same table')
          assert(held.f() == 'new' and held.T[1] == 2 and held.g == true)
          -- what a caller copied out stays the old one: the caller's rebind (modules.py `after`)
          assert(copied() == 'old2')
        ''')

    def test_a_field_removed_from_the_file_is_gone_and_a_carried_one_stays(self):
        lua = runtime()
        lua.execute('''
          define('toy', 'local M = {}\\nM.gone = 1\\nM.ready = false\\nreturn M')
          local toy = require('ge/extensions/e2r/toy')
          toy.ready, toy.session = true, 'abc'
          assert(hotswap.reload({name = 'toy', carry = {'ready'}}) == 'swapped')
          assert(toy.ready == true, 'carried over the file own default')
          assert(toy.session == nil, 'not carried: set by the old run, not by the file')
          sources['/lua/ge/extensions/e2r/toy.lua'] = 'local M = {}\\nM.ready = false\\nreturn M'
          assert(hotswap.reload({name = 'toy', carry = {'ready'}}) == 'swapped')
          assert(toy.gone == nil and toy.ready == true)
        ''')

    def test_a_module_whose_table_starts_as_a_literal(self):
        # collision.lua, gc.lua, options.lua, winguard.lua, mapCatalog.lua, heapcensus.lua
        lua = runtime()
        lua.execute('''
          define('lit', '-- a comment\\nlocal M = {A = 1,\\n  B = {x = "b"}}\\nfunction M.sum() return M.A + 1 end\\nreturn M')
          local lit = require('ge/extensions/e2r/lit')
          assert(lit.sum() == 2)
          sources['/lua/ge/extensions/e2r/lit.lua'] = '-- a comment\\nlocal M = {A = 5,\\n  B = {x = "b"}}\\nfunction M.sum() return M.A + 2 end\\nerror_line = debug.getinfo(1, "l").currentline\\nreturn M'
          assert(hotswap.reload({name = 'lit'}) == 'swapped')
          assert(lit.A == 5 and lit.B.x == 'b' and lit.sum() == 7)
          assert(error_line == 5, 'line numbers stay: ' .. tostring(error_line))
        ''')

    def test_a_file_that_fails_leaves_the_module_as_it_was(self):
        lua = runtime()
        lua.execute('''
          define('toy', 'local M = {}\\nfunction M.f() return 1 end\\nreturn M')
          local toy = require('ge/extensions/e2r/toy')
          for _, bad in ipairs({
            'local M = {}\\nfunction M.f( return 2 end\\nreturn M',          -- does not compile
            'local M = {}\\nM.f = function() return 2 end\\nerror("boom")',  -- fails while loading
            'local N = {}\\nreturn N',                                        -- no module table line
            'local M = {}\\nM.f = function() return 2 end\\nreturn {}',      -- returns another table
          }) do
            sources['/lua/ge/extensions/e2r/toy.lua'] = bad
            local res, why = hotswap.reload({name = 'toy'})
            assert(res == nil and type(why) == 'string', bad)
            assert(toy.f() == 1, bad)
          end
        ''')

    def test_a_data_module_is_required_again_and_its_holder_after_it(self):
        lua = runtime()
        lua.execute('''
          define('lib', 'return {metres = 3}')
          define('user', 'local M = {}\\nlocal LIB = require("ge/extensions/e2r/lib")\\nfunction M.metres() return LIB.metres end\\nreturn M')
          local user = require('ge/extensions/e2r/user')
          assert(user.metres() == 3)
          sources['/lua/ge/extensions/e2r/lib.lua'] = 'return {metres = 4}'
          local out, failed = hotswap.reloadAll({{name = 'lib', data = true}, {name = 'user'}, {name = 'never'}})
          assert(failed == 0 and out.lib == 'data' and out.user == 'swapped' and out.never == 'absent')
          assert(user.metres() == 4)
        ''')


class RealFilesTests(unittest.TestCase):
    def test_every_swappable_module_has_one_table_line(self):
        lua = runtime()
        rewrite = lua.eval('hotswap.rewrite')
        for name, spec in sorted(modules.MODULES.items()):
            src = (E2R / f'{name}.lua').read_text(encoding='utf8')
            if spec['tier'] in ('A', 'B'):
                text = rewrite(src)
                self.assertIsNotNone(text, f'{name}.lua: no "local M = {{...}}" line at the start of a line')
                self.assertEqual(text.count('\n'), src.count('\n'), name)
                self.assertEqual(lua.eval('function(s) return (loadstring(s)) ~= nil end')(text), True, name)
            elif spec['tier'] == 'data':
                self.assertIsNone(rewrite(src), f'{name}.lua has a module table: not a data file')

    def test_the_generator_swapped_builds_what_a_fresh_one_builds(self):
        source = (E2R / 'generator.lua').read_text(encoding='utf8')
        lua = runtime()
        lua.globals().generatorSource = source
        table = lua.eval('''function()
          -- one cell: a street and a house beside it
          local road = {id = 'r', width = 8, tags = {highway = 'residential'}, points = {}}
          for k = 0, 5 do road.points[#road.points + 1] = {k * 20, 50, 20} end
          local house = {id = 'b', tags = {building = 'yes'}, rings = {{{40, 70, 20}, {60, 70, 20}, {60, 85, 20}, {40, 85, 20}}}}
          return {{roads = {road}, buildings = {house}}}
        end''')
        built = lua.eval('''function(generator, cells)
          local out = {}
          for n, layer in ipairs({generator.build(cells, 0, 0, {tileSize = 100, relief = false})}) do
            for _, item in ipairs(type(layer) == 'table' and layer.items or {}) do
              out[#out + 1] = n .. ' ' .. tostring(item.name) .. ' ' .. tostring(item.triangles)
            end
          end
          table.sort(out)
          return table.concat(out, ';')
        end''')
        generator = lua.execute(source)
        lua.eval("function(g) package.loaded['ge/extensions/e2r/generator'] = g end")(generator)
        fresh = built(generator, table())
        self.assertIn('e2rl_', fresh)
        swap = lua.eval('function(src) return hotswap.swap("generator", src) end')
        for _ in range(2):
            ok, why = swap(source)
            self.assertTrue(ok, why)
        self.assertEqual(built(generator, table()), fresh)
        # and a changed file is what the same table runs from then on
        changed = source.replace('sidewalk = 2, curb = .25,', 'sidewalk = 2, curb = .5,')
        self.assertNotEqual(changed, source)
        ok, why = swap(changed)
        self.assertTrue(ok, why)
        self.assertEqual(generator.TUNE.curb, .5)


if __name__ == '__main__':
    unittest.main()
