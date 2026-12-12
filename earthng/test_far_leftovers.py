"""A far tile's coarse buildings, tree cards and crowns never outlive every tile that held them.

1.2.0.1 report: after ~5 minutes of driving, coarse copies of houses and trees stood beside the
real ones, off their places, and no reload took them away. The far tile's buildings (E2RB_) and
cards (E2RC_) are groups of their own, and its crowns pass to the near tile (farItems); paths
that dropped a tile and forgot them left them with no owner.
"""
import unittest

import test_forest_queue


class FarLeftoverTests(unittest.TestCase):
    setUp = test_forest_queue.ForestQueueTests.setUp
    world = test_forest_queue.ForestQueueTests.world

    def groups(self):
        """A scene tree that knows named groups and the graves they go to."""
        self.world()
        self.lua.execute('''
          groups = {}
          local function group(name)
            local g = {name = name}
            function g:setName(n) groups[self.name] = nil; self.name = n end
            function g:getCount() return 0 end
            function g:delete() self.deleted = true end
            groups[name] = g
            return g
          end
          makeGroup = group
          local find = scenetree.findObject
          scenetree.findObject = function(name)
            if groups[name] then return groups[name] end
            if name:find('^E2R') then return nil end
            return find(name)
          end
          LIMIT = findUp(world.tick, 'LIMIT')
          assert(LIMIT and LIMIT.sweepDeco, 'LIMIT.sweepDeco')
          S.tiles, S.far = {}, {}
        ''')

    def test_near_tile_gone_before_its_scene_takes_the_far_crowns_with_it(self):
        self.world()
        self.lua.execute('''
          local shape = '/art/shapes/trees/birch/birch_a.dae'
          local a, b = item(1, 100, 100), item(2, 200, 200)
          -- a near tile holding its far tile's crowns, its own scene not planted (no forestId)
          local near = {i = 0, j = 0, farItems = {[shape] = {a, b}}}
          retire(near)
          assert(near.farItems == nil)
          local q = S.forestQ[shape]
          assert(q and fifo.size(q.removes) == 2, 'far crowns queued for removal')
          commit()
          assert(removed[1] and removed[2], 'far crowns removed from the Forest')
        ''')

    def test_near_tile_with_its_own_crowns_removes_each_far_crown_once(self):
        self.world()
        self.lua.execute('''
          local shape = '/art/shapes/trees/birch/birch_a.dae'
          shapes.birch = shape
          kind = {getName = function() return 'birch' end}
          local a = item(1, 100, 100)
          items = {a}
          -- the far crown is in the tile's rectangle too: found by the box and by the list
          retire({forestId = 1, i = 0, j = 0, farItems = {[shape] = {a}}})
          assert(fifo.size(S.forestQ[shape].removes) == 1, 'queued once')
          commit()
          assert(removed[1])
        ''')

    def test_sweep_buries_far_buildings_and_cards_no_tile_holds(self):
        self.groups()
        self.lua.execute('''
          for _, name in ipairs({'E2RB_0_0_1', 'E2RC_0_0_2', 'E2RB_1_0_3', 'E2RC_2_0_4'}) do
            makeGroup(name); LIMIT.noteDeco(name)
          end
          S.tiles['0_0'] = {skinName = 'E2RB_0_0_1'}          -- a near tile holds the buildings
          S.far['2_0'] = {cardsName = 'E2RC_2_0_4'}           -- a far tile its cards
          -- E2RC_0_0_2 and E2RB_1_0_3: nobody
          assert(LIMIT.sweepDeco(true) == 2)
          assert(groups['E2RB_0_0_1'] and groups['E2RC_2_0_4'])
          assert(not groups['E2RC_0_0_2'] and not groups['E2RB_1_0_3'])
          assert(#S.graves == 2)
          -- not again before its time, and nothing left to bury once the holders go
          S.tiles['0_0'] = nil
          assert(LIMIT.sweepDeco() == 0, 'waits LIMIT.decoSweepS')
          S.now = S.now + LIMIT.decoSweepS
          assert(LIMIT.sweepDeco() == 1 and not groups['E2RB_0_0_1'])
          assert(next(S.decoNames) == 'E2RC_2_0_4' and next(S.decoNames, 'E2RC_2_0_4') == nil)
        ''')

    def test_bury_deco_takes_a_dropped_far_tiles_groups(self):
        self.groups()
        self.lua.execute('''
          makeGroup('E2RB_5_5_1'); makeGroup('E2RC_5_5_2')
          local far = {skinName = 'E2RB_5_5_1', cardsName = 'E2RC_5_5_2', cardsDue = 3}
          LIMIT.buryDeco(far)
          assert(far.skinName == nil and far.cardsName == nil and far.cardsDue == nil)
          assert(not groups['E2RB_5_5_1'] and not groups['E2RC_5_5_2'] and #S.graves == 2)
        ''')

    def test_every_path_that_drops_far_tiles_buries_their_groups(self):
        """The reload (tileAgain) and a tune rebuild (applyTune) drop S.far whole."""
        from pathlib import Path
        src = (Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r/world.lua').read_text(encoding='utf8')
        drop_far = src[src.index('local function dropFar(k, far)'):]
        self.assertIn('LIMIT.buryDeco(far)', drop_far[:drop_far.index('\n  end')])
        tune = src[src.index('for key, far in pairs(S.far) do\n      retireForest(far); buryGroup'):]
        self.assertIn('LIMIT.buryDeco(far)', tune[:tune.index('S.far = {}')])
        again = src[src.index('function M.tileAgain(key)'):]
        self.assertIn('LIMIT.sweepDeco(true)', again[:again.index('native.rebuild(key)')])
        for name in ("far.cardsName = 'E2RC_'", "far.skinName = 'E2RB_'"):
            at = src.index(name)
            self.assertIn('LIMIT.noteDeco(', src[at:at + 200])


if __name__ == '__main__':
    unittest.main()
