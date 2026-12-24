"""The share of conifers in the woods round a place: build_woods.py's grid, and the trees planted by it."""
import struct
import unittest

import numpy as np

import build_woods as woods
from test_biome import BiomeTests, climate
from test_flora import load

CONIFER = ('scots_pine', 'pine', 'fir', 'spruce')


class GridTests(unittest.TestCase):
    def test_a_cell_counts_its_known_woods_and_a_mixed_one_as_half(self):
        types = np.full((40, 40), 255, np.uint8)
        types[:20, :20] = 1                     # evergreen needleleaf
        types[:20, 20:] = 4                     # deciduous broadleaf
        types[20:, :20] = 5                     # mixed
        types[20:, 20:] = 0                     # a wood nobody could name
        halves, wood = woods.counts(types, 2)
        self.assertEqual(wood.tolist(), [[400, 400], [400, 0]])
        self.assertEqual(halves.tolist(), [[800, 0], [400, 0]])

    def test_uneven_cells_count_every_pixel_once(self):
        halves, wood = woods.counts(np.full((84, 84), 3, np.uint8), 5)      # 16.8 pixels a cell, as the source has
        self.assertEqual((wood.sum(), halves.sum()), (84 * 84, 2 * 84 * 84))

    def test_a_cell_without_woods_asks_the_nearest_ones(self):
        halves, wood = np.zeros((20, 20), int), np.zeros((20, 20), int)
        halves[5, 5], wood[5, 5] = 200, 100     # all conifers
        found = woods.codes(halves, wood)
        self.assertEqual(found[5, 5], 18)       # .85: no forest type is pure
        self.assertEqual(found[5, 10], 18)
        self.assertEqual(found[5, 11], 0)       # over 5 cells away: the climate's guess stands
        wood[5, 8] = 100                        # broadleaves
        self.assertEqual(woods.codes(halves, wood)[5, 7:9].tolist(), [3, 3])

    def test_a_block_reads_its_own_ground_south_up(self):
        import rasterio
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin
        types = np.full((1200, 1200), 255, np.uint8)
        types[:300], types[900:] = 4, 1         # broadleaves in the north, conifers in the south
        with MemoryFile() as held:
            with held.open(driver='GTiff', height=1200, width=1200, count=1, dtype='uint8', crs='EPSG:4326',
                           transform=from_origin(20, 50, 1 / 120, 1 / 120)) as image:
                image.write(types, 1)
            with held.open() as image, rasterio.Env():
                found = woods.block(image, 20, 13)
                self.assertIsNone(woods.block(image, 3, 13))
        self.assertEqual(found.shape, (600, 600))
        self.assertEqual((found[20, 300], found[-20, 300], found[300, 300]), (18, 3, 0))    # its few pixels with their neighbours'


class StandTests(unittest.TestCase):
    def test_the_measured_share_decides_a_wood_the_map_does_not_describe(self):
        lua, flora = load()
        q = lua.eval('function(share, needle, mixed) return {zone = "temperate", e = 100, lon = -63, share = share, '
                     'needle = needle, mixed = mixed} end')

        def conifers(*a):
            stands = [flora.stand(q(*a), x * 97.3, y * 131.7) for x in range(50) for y in range(50)]
            return sum(s.conifer for s in stands) / len(stands)
        self.assertAlmostEqual(conifers(), .2, delta=.06)               # the climate's usual share
        for share in (0, .35, .7, 1):
            self.assertAlmostEqual(conifers(share), share, delta=.08)           # (the noise's own evenness)
        self.assertEqual(conifers(0, True), 1)                          # what the map says always wins
        self.assertEqual(conifers(1, False), 0)
        self.assertAlmostEqual(conifers(1, None, True), .5, delta=.06)


class TileTests(BiomeTests):
    def planted(self, share, cls=26, tags=None, **options):
        """The share of conifers among a wood's trees; share None: a planet without the grid."""
        climate(self.root, cls)
        lua, gen = self.generator()
        biome = lua.eval('require')('ge/extensions/e2r/biome')
        biome.WOODS = self.root.as_posix() + '/woods/'
        (self.root / 'woods').mkdir(exist_ok=True)
        path = self.root / 'woods/20_13.bin'
        path.unlink(missing_ok=True)
        if share is not None:
            path.write_bytes(b'EKG1' + struct.pack('<HH', 600, 600) + bytes([1 + round(20 * share)]) * 360000)
        wood = {'id': 'w', 'kind': 'forest', 'tags': tags or {}, 'rings': [[[0, 0], [500, 0], [500, 500], [0, 500]]]}
        plants = self.build(lua, gen, areas=[wood], **options)[1]
        trees = {k: v for k, v in plants.items() if k.startswith('tree_') or any(c in k for c in CONIFER)}
        self.assertGreater(sum(trees.values()), 100)
        return sum(v for k, v in trees.items() if any(c in k for c in CONIFER)) / sum(trees.values())

    def test_a_wood_is_planted_by_its_measured_share(self):
        for cls in (26, 27):                                            # temperate and boreal
            for share in (0, .5, 1):
                with self.subTest(cls=cls, share=share):
                    self.assertAlmostEqual(self.planted(share, cls), share, delta=.12)

    def test_the_maps_own_word_and_the_other_packs_stay(self):
        self.assertGreater(self.planted(0, tags={'leaf_type': 'needleleaved'}), .9)
        self.assertLess(self.planted(1, tags={'leaf_type': 'broadleaved'}), .1)
        self.assertEqual(self.planted(1, realStyle=False), self.planted(None, realStyle=False))


    def test_the_regions_own_survey_comes_before_the_worlds(self):
        lua = self.generator()[0]
        module = lua.eval('require')('ge/extensions/e2r/biome')
        path = self.root / 'woods.bin'
        squares = bytearray(20 * 10)
        squares[3 * 20 + 7] = 1 + 13            # .65 at the eighth square east, the fourth north
        path.write_bytes(b'EWG1' + struct.pack('<iiHHH', -1000, 200000, 100, 20, 10) + squares)
        grid = module.regionWoods(path.as_posix())
        self.assertAlmostEqual(module.regionConifers(grid, -250, 200350), .65)
        self.assertIsNone(module.regionConifers(grid, -350, 200350))        # no wood known there
        self.assertIsNone(module.regionConifers(grid, -1001, 200350))       # outside it
        path.write_bytes(path.read_bytes()[:-1])
        self.assertIsNone(module.regionWoods(path.as_posix()))
        self.assertIsNone(module.regionWoods((self.root / 'none.bin').as_posix()))
        # the world says broadleaves, the region's survey conifers
        self.assertGreater(self.planted(0, woods=dict(x=-1000, y=-1000, step=100, w=30, h=30, data=b'\x15' * 900)), .9)


for name in [n for n in dir(BiomeTests) if n.startswith('test_')]:       # its helpers, not its tests again
    setattr(TileTests, name, None)
del BiomeTests


if __name__ == '__main__':
    unittest.main()
