import gzip
import struct
import unittest

import numpy as np

import source_probe as sp


def varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def field(num, wt, payload):
    key = varint(num << 3 | wt)
    if wt == 0:
        return key + varint(payload)
    return key + varint(len(payload)) + payload


def zz(v):
    return (v << 1) ^ (v >> 31)


def packed(values):
    return b''.join(varint(v) for v in values)


class TileIds(unittest.TestCase):
    def test_pmtiles_ids_follow_the_spec(self):
        self.assertEqual(sp.zxy_to_tileid(0, 0, 0), 0)
        self.assertEqual([sp.zxy_to_tileid(1, x, y) for x, y in ((0, 0), (0, 1), (1, 1), (1, 0))], [1, 2, 3, 4])
        self.assertEqual(sp.zxy_to_tileid(2, 0, 0), 5)

    def test_quadkey_of_a_point(self):
        self.assertEqual(sp._quadkey(-179.9, 85.0, 3), '000')
        self.assertEqual(sp._quadkey(179.9, -85.0, 2), '33')

    def test_plot_box_is_100_m(self):
        w, s, e, n = sp.plot_box({'lat': 50.0, 'lon': 30.0})
        self.assertAlmostEqual((n - s) * 111320, 100, places=3)
        self.assertAlmostEqual((e - w) * 111320 * np.cos(np.radians(50.0)), 100, places=3)


class Directories(unittest.TestCase):
    def test_directory_offsets_run_on(self):
        class Fake(sp.PMTiles):
            def __init__(self):
                self.internal = 2
        raw = varint(3) + packed([5, 1, 1]) + packed([1, 1, 0]) + packed([10, 20, 30]) + packed([1, 0, 101])
        entries = Fake()._dir(gzip.compress(raw))
        self.assertEqual(entries, [(5, 1, 10, 0), (6, 1, 20, 10), (7, 0, 30, 100)])


class VectorTiles(unittest.TestCase):
    def tile(self):
        # one layer 'building', two polygons: one in the tile's top-left corner, one at the bottom right
        def poly(x, y, size):
            cmds = [1 << 3 | 1, zz(x), zz(y), 3 << 3 | 2, zz(size), 0, 0, zz(size), zz(-size), 0, 1 << 3 | 7]
            return cmds
        value = field(1, 2, b'house')
        feats = [field(1, 0, 1) + field(2, 2, packed([0, 0])) + field(3, 0, 3) + field(4, 2, packed(poly(10, 10, 20))),
                 field(1, 0, 2) + field(3, 0, 3) + field(4, 2, packed(poly(4000, 4000, 50)))]
        layer = field(15, 0, 2) + field(1, 2, b'building') + b''.join(field(2, 2, f) for f in feats) + \
            field(3, 2, b'class') + field(4, 2, value) + field(5, 0, 4096)
        return field(3, 2, layer)

    def test_features_and_their_properties(self):
        layers = sp.mvt_features(self.tile())
        self.assertEqual(len(layers['building']), 2)
        props, gtype, bb = layers['building'][0]
        self.assertEqual(props, {'class': 'house'})
        self.assertEqual(gtype, 3)
        self.assertAlmostEqual(bb[0], 10 / 4096)
        self.assertAlmostEqual(bb[2], 30 / 4096)

    def test_only_features_meeting_the_box(self):
        layers = sp.mvt_features(self.tile(), (0.0, 0.0, 0.1, 0.1))
        self.assertEqual(len(layers['building']), 1)

    def test_float_values(self):
        self.assertAlmostEqual(sp._value(field(2, 5, b'') [:1] + struct.pack('<f', 2.5)), 2.5)


class Summaries(unittest.TestCase):
    def test_categorical_shares(self):
        s = sp._summary(np.array([[1, 1, 2, 255]]), nodata=255, categorical=True)
        self.assertEqual(s['valid'], 3)
        self.assertEqual(s['classes'], {'1': 0.667, '2': 0.333})

    def test_values_with_nodata(self):
        s = sp._summary(np.array([[-9999.0, 10.0, 20.0]]), nodata=-9999.0)
        self.assertEqual((s['min'], s['mean'], s['max']), (10.0, 15.0, 20.0))


class Crowns(unittest.TestCase):
    def test_two_trees_on_flat_plateaus(self):
        h = np.zeros((40, 40))
        h[5:10, 5:10] = 12          # whole metres: every pixel of a crown is the same height
        h[25:31, 25:31] = 8
        h[0:2, 38:40] = 2           # a hedge under the least height
        self.assertEqual(sp.crowns(h, 1.0), 2)

    def test_closed_canopy_gives_trees_by_spacing_not_pixels(self):
        rng = np.random.default_rng(1)
        h = np.round(15 + rng.random((100, 100)) * 3)
        n = sp.crowns(h, 1.0)
        self.assertGreater(n, 50)
        self.assertLess(n, 1000)


class ItemClass(unittest.TestCase):
    def test_names_lose_tile_prefix_and_numbers(self):
        for name, want in [('e2rl_0_-4_tree_forest_1126001911636168', 'tree_forest'), ('lawn_-1008_-2184', 'lawn'),
                           ('flower_1.1257055591695e+15', 'flower'), ('streetlamp_10645_60_-1', 'streetlamp'),
                           ('point_', 'point'), ('', 'static')]:
            self.assertEqual(sp.item_class('static', name), want)


class Dictionary(unittest.TestCase):
    def test_every_provider_has_its_terms(self):
        ids = [p['id'] for p in sp.PROVIDERS]
        self.assertEqual(len(ids), len(set(ids)))
        for p in sp.PROVIDERS:
            self.assertTrue(p['field'] and p['coverage'] and p['licence'] and p['access'], p['id'])
            if p['fetch'] is None:
                self.assertNotEqual(p['access'], 'open', p['id'])

    def test_regional_providers_skip_other_plots(self):
        dep = next(p for p in sp.PROVIDERS if p['id'] == 'usgs_3dep')
        self.assertTrue(sp.applies(dep, {'tags': ['us', 'america']}))
        self.assertFalse(sp.applies(dep, {'tags': ['ua', 'europe']}))

    def test_plots_are_unique_and_have_a_source(self):
        self.assertEqual(len({p['id'] for p in sp.PLOTS}), 10)
        for p in sp.PLOTS:
            self.assertTrue(p['pbf'].endswith('.osm.pbf'))


if __name__ == '__main__':
    unittest.main()
