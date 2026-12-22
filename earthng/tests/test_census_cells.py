"""The offline censuses read a tile's cells as the game does: its own cells first."""
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TOOLS = ['biome_census', 'ground_census', 'scatter_census', 'shore_census', 'site_census', 'tree_census', 'road_quality']


class OwnCellsFirst(unittest.TestCase):
    # an area is clipped to each cell (100 m past it) under one id, and generator.lua collect keeps
    # the first copy it reads: a neighbour's copy first cut the tile's heath at the neighbour's edge
    def test_every_census_adds_the_tiles_own_cells_before_the_padded_ring(self):
        for name in TOOLS:
            with self.subTest(name):
                text = (HERE / 'tools' / f'{name}.py').read_text(encoding='utf8')
                own = re.search(r'for ci = math\.floor\(x0 / cellSize\)', text)
                padded = re.search(r'for ci = math\.floor\(\(x0 - (40|pad)\) / cellSize\)', text)
                self.assertIsNotNone(own)
                self.assertIsNotNone(padded)
                self.assertLess(own.start(), padded.start())

    def test_the_game_reads_its_own_cells_first_too(self):
        lua = HERE.parent / 'mod/lua/ge/extensions/e2r'
        for name, pattern in (('native.lua', r'for i = math\.floor\(x0 / s\)'), ('tileworker.lua', r'for i = math\.floor\(x0 / s\)')):
            with self.subTest(name):
                text = (lua / name).read_text(encoding='utf8')
                own = re.search(pattern, text)
                padded = re.search(r'for i = math\.floor\(\(x0 - pad\) / s\)', text)
                self.assertIsNotNone(own)
                self.assertIsNotNone(padded)
                self.assertLess(own.start(), padded.start())


if __name__ == '__main__':
    unittest.main()
