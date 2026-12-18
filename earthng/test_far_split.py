"""A far tile's lattice square split along the diagonal nearer the smooth surface
(generator.lua VEG.farSplit, red rocks 18.12): a mesa's cap and a ridge keep their crest, a gully its
floor, a plain the old south-west to north-east split.

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_far_split.py"
"""
import unittest
from pathlib import Path

try:
    from lupa.luajit21 import LuaRuntime
except ImportError:
    LuaRuntime = None

MOD = Path(__file__).resolve().parent.parent / 'mod/lua'
STEP = 12.5


@unittest.skipIf(LuaRuntime is None, 'lupa')
class FarSplitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True, encoding='latin-1')
        cls.lua.execute(f"package.path = '{MOD.as_posix()}/?.lua;' .. package.path")
        cls.lua.globals().jsonReadFile = lambda path: None
        cls.S = cls.lua.eval('dofile')((MOD / 'ge/extensions/e2r/generator.lua').as_posix()).FAR_SPLIT

    def swne(self, z):
        """z(i, j) on the lattice (i east, j north); the square from node (0, 0) to (1, 1)"""
        return self.S.swne(lambda x, y: float(z(round(x / STEP), round(y / STEP))), 0.0, 0.0, STEP, STEP)

    def test_a_plain_keeps_the_old_split(self):
        self.assertTrue(self.swne(lambda i, j: 100 + .3 * i - .2 * j))
        self.assertTrue(self.swne(lambda i, j: 100 + (i * 7 + j * 3) % 2))      # under `flat` m

    def test_a_ridge_across_the_old_diagonal_keeps_its_crest(self):
        # a crest running north-west to south-east through the square's other two corners
        ridge = lambda i, j: 200 if i + j == 1 else 120
        self.assertFalse(self.swne(ridge))

    def test_a_gully_keeps_its_floor(self):
        gully = lambda i, j: 80 if i + j == 1 else 140
        self.assertFalse(self.swne(gully))
        # and one along the old diagonal keeps it as well
        self.assertTrue(self.swne(lambda i, j: 80 if i == j else 140))

    def test_a_caps_corner_stays_whole(self):
        # a flat cap over three corners, the wall's foot at the north-east one: the cap's corner kept
        cap = lambda i, j: 60 if (i >= 1 and j >= 1) else 300
        self.assertFalse(self.swne(cap))

    def test_no_height_round_it_is_the_old_split(self):
        self.assertTrue(self.S.swne(lambda x, y: None, 0.0, 0.0, STEP, STEP))

    def test_a_near_tiles_nodes_split_as_the_far_tile_does(self):
        # build's nodes: key k = 4096 * (gx - n0x) + (gy - n0y); the square's south-west node at (1, 1)
        shapes = [lambda i, j: 100 + .3 * i - .2 * j, lambda i, j: 200 if i + j == 3 else 120,
                  lambda i, j: 80 if i + j == 3 else 140, lambda i, j: 80 if i == j else 140,
                  lambda i, j: 60 if (i >= 2 and j >= 2) else 300,
                  lambda i, j: 1500 + 37 * ((i * 5 + j * 11) % 7) + 3 * i * j]
        for z in shapes:
            nodes = self.lua.table_from({4096 * i + j: float(z(i, j)) for i in range(4) for j in range(4)})
            far = self.S.swne(lambda x, y: float(z(round(x / STEP), round(y / STEP))), STEP, STEP, 2 * STEP, 2 * STEP)
            self.assertEqual(self.S.swneAt(nodes, 4096 + 1), far)
        # a node missing round it: the old split
        nodes = self.lua.table_from({4096 * i + j: 200.0 if i + j == 3 else 120.0 for i in range(4) for j in range(4) if i or j})
        self.assertTrue(self.S.swneAt(nodes, 4096 + 1))

    def test_only_the_real_look_splits(self):
        on = self.S.on
        self.assertTrue(on(self.lua.table_from({'realStyle': True})))
        self.assertTrue(on(self.lua.table_from({})))
        self.assertFalse(on(self.lua.table_from({'realStyle': False})))
        self.assertFalse(on(self.lua.table_from({'cellSplit': False})))


if __name__ == '__main__':
    unittest.main()

