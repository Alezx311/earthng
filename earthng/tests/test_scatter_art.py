"""Small things on the ground and library covers (scatter_art.py, bits_lib.lua, generator.lua ROADS.BITS)."""
import sys
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paving_art  # noqa: E402
import scatter_art  # noqa: E402
import test_road_seat  # noqa: E402
from test_road_seat import ROADS, blocks, line  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r'
BITS = tuple('e2rf_' + row[0] for row in scatter_art.SETS)
COVERS = 'e2rf_street_covers'


class Atlas(unittest.TestCase):
    def test_the_sheets_fill_the_atlas_and_every_use_has_some(self):
        self.assertEqual(len(scatter_art.SHEETS), (scatter_art.SIZE // scatter_art.CELL) ** 2)
        uses = [use for use, _ in scatter_art.SHEETS]
        for use in ('kerb', 'walk', 'yard', 'road'):
            self.assertGreaterEqual(uses.count(use), 3, use)
        # every thing of a recipe has its size
        for _, recipe in scatter_art.SHEETS:
            for key, count in recipe:
                self.assertIn(key, scatter_art.METRES)
                self.assertGreater(count, 0)
        self.assertEqual(sum(count for _, _, count, _ in scatter_art.COVERS), (scatter_art.COVER_SIZE // scatter_art.COVER_CELL) ** 2)
        # a cover lies within its cell (a larger one is drawn smaller there), and none is a metre and a half
        self.assertLess(scatter_art.COVER_ROOM, .96)
        self.assertLess(max(metres for *_, metres in scatter_art.COVERS), 1.3)

    def test_the_cutter_takes_separate_things_off_a_flat_colour(self):
        try:
            import cv2
        except ImportError:
            self.skipTest('OpenCV is a developer dependency')
        import numpy as np
        import tempfile
        picture = np.zeros((400, 400, 3), np.uint8)
        picture[:] = (200, 0, 220)                                      # magenta (BGR)
        cv2.circle(picture, (100, 100), 30, (40, 120, 60), -1)
        cv2.rectangle(picture, (220, 200), (300, 260), (30, 60, 150), -1)
        cv2.circle(picture, (395, 200), 30, (40, 120, 60), -1)          # cut by the picture's edge: not taken
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'scatter-test-00.png'
            cv2.imwrite(str(path), picture)
            found = scatter_art.pieces(path)
        self.assertEqual(len(found), 2)
        sizes = sorted(p.size for p in found)
        self.assertTrue(55 <= sizes[0][0] <= 70 and 55 <= sizes[0][1] <= 70, sizes)
        for p in found:
            r, g, b, a = p.split()
            # no magenta left where the piece is seen
            inside = [(rr, gg, bb) for rr, gg, bb, aa in zip(r.getdata(), g.getdata(), b.getdata(), a.getdata()) if aa > 128]
            self.assertTrue(inside)
            self.assertFalse(any(rr > 180 and bb > 160 and gg < 60 for rr, gg, bb in inside))

    @unittest.skipUnless(scatter_art.ready(), 'the picture library is not on this machine')
    def test_the_table_in_the_mod_is_the_one_the_art_is_built_by(self):
        self.assertEqual((LUA / 'bits_lib.lua').read_text(encoding='utf8'), scatter_art.lua_text(),
                         'run earthng/scatter_art.py --lua')


def area_of(triangles):
    """Square metres of triangles seen from above."""
    return sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2 for a, b, c in triangles)


class OnTheStreet(test_road_seat.RoadSeatTests):
    """Runs none of the seat's own tests: only its helpers are used."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("package.loaded['ge/extensions/e2r/bits_lib'] = (function() "
                         + (LUA / 'bits_lib.lua').read_text(encoding='utf8') + " end)()")
        self.lib = self.lua.eval("package.loaded['ge/extensions/e2r/bits_lib']")
        self.generator = self.lua.execute(test_road_seat.SOURCE.read_text(encoding='utf8'))

    def town(self, **options):
        drive = self.road('d', 240, width=6, x0=-400, x1=900)
        street = {'id': 's', 'width': 7, 'points': line(-400, 264, 900, 264, 20.7),
                  'tags': {'highway': 'residential', 'sidewalk': 'both'}}
        return self.build([self.cell(drive, street, buildings=blocks(y0=(190, 300)))], tune={'crown': .02}, **options)[0]

    def uvs(self, manifest, material):
        out = []
        for item in (manifest['items'] or self.lua.table()).values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material in (material if isinstance(material, tuple) else (material,)):
                    out += [(mesh.uvs[mesh.faces[k].u + 1].u, mesh.uvs[mesh.faces[k].u + 1].v) for k in range(1, len(mesh.faces) + 1)]
        return out

    def test_a_street_has_things_at_its_kerbs_on_its_pavements_and_covers_in_both(self):
        road = self.town()
        asphalt = self.triangles(road, ROADS)
        bits, covers = self.triangles(road, BITS), self.triangles(road, (COVERS,))
        self.assertGreater(len(bits), 400)
        self.assertGreater(len(covers), 10)
        # the library's covers stand in for the game's sheet
        self.assertFalse(self.triangles(road, ('e2rf_manhole',)))
        # on the street's carriageway (y 260.5..267.5) they lie a little over the asphalt, on its
        # pavements (to 269.5 and from 258.5) over the kerb's height
        on_road, on_walk = 0, 0
        for tri in bits + covers:
            cx, cy = sum(p[0] for p in tri) / 3, sum(p[1] for p in tri) / 3
            if not 5 < cx < 495:
                continue
            under = self.surface(asphalt, cx, cy)
            z = sum(p[2] for p in tri) / 3
            if 260.6 < cy < 267.4 and under is not None:
                self.assertGreater(z - under, .003, (cx, cy))
                self.assertLess(z - under, .03, (cx, cy))
                on_road += 1
            elif 267.8 < cy < 269.5 or 258.5 < cy < 260.2:
                on_walk += 1
        self.assertGreater(on_road, 100)
        self.assertGreater(on_walk, 60)
        # a sheet's quad keeps to its sheet of the atlas, a cover's to its cell
        for u, v in self.uvs(road, BITS) + self.uvs(road, COVERS):
            self.assertTrue(-1e-6 <= u <= 1 + 1e-6 and -1e-6 <= v <= 1 + 1e-6, (u, v))

    def test_the_gutter_has_more_than_the_middle_of_the_road(self):
        road = self.town()
        # the street: its kerbs at 260.5 and 267.5
        near_kerb = mid = 0
        for tri in self.triangles(road, BITS):
            cy = sum(p[1] for p in tri) / 3
            if 260.5 < cy < 261.3 or 266.7 < cy < 267.5:
                near_kerb += 1
            elif 262 < cy < 266:
                mid += 1
        self.assertGreater(near_kerb, 2 * mid)
        self.assertGreater(mid, 0)

    def test_none_without_the_switch_in_another_style_or_far_away(self):
        for options in ({'streetBits': False}, {'realStyle': False}, {'far': True}):
            road = self.town(**options)
            self.assertFalse(self.triangles(road, (*BITS, COVERS)), options)
        # and the game's own manhole is back
        self.assertTrue(self.triangles(self.town(streetBits=False), ('e2rf_manhole',)))

    def test_a_footpath_and_the_foot_of_a_wall_have_things_lying_on_the_ground(self):
        drive = self.road('d', 240, width=6, x0=-400, x1=900)
        path = {'id': 'p', 'kind': 'path', 'points': [[50, 100, 20], [300, 140, 20]], 'tags': {'highway': 'footway', 'width': '2'}}
        cell = self.cell(drive, buildings=blocks(y0=(190, 300)), lines=[path])
        road = self.build([cell])[0]
        bits = self.triangles(road, BITS)
        on_path = [tri for tri in bits if all(90 < p[1] < 150 for p in tri)]
        at_walls = [tri for tri in bits if all(185 < p[1] < 236 or 244 < p[1] < 320 for p in tri)]
        # long strips of a row of the atlas, a quad each where the ground is flat: the measure is the
        # ground they cover, not their triangles
        self.assertGreater(area_of(on_path), 40)
        self.assertGreater(area_of(at_walls), 60)
        # draped: a little over the land (20 m, pulled a little under the road beside it), within the tile
        for tri in on_path + at_walls:
            for x, y, z in tri:
                self.assertTrue(19.6 < z < 20.2, (x, y, z))
                self.assertTrue(-1e-6 <= x <= 500 + 1e-6 and -1e-6 <= y <= 500 + 1e-6, (x, y))
        # a path's sheets keep to the path: within a metre and a bit of its line
        for tri in on_path:
            for x, y, _ in tri:
                off = abs((x - 50) * 40 - (y - 100) * 250) / (250 ** 2 + 40 ** 2) ** .5
                self.assertLess(off, 1.05, (x, y))
        # none inside a building: the blocks are 15 m deep from y = 190 and from y = 300
        within = 0
        for tri in at_walls:
            cx, cy = sum(p[0] for p in tri) / 3, sum(p[1] for p in tri) / 3
            within += 1.5 < (cx + 100) % 70 < 58.5 and (191.5 < cy < 203.5 or 301.5 < cy < 313.5)
        self.assertEqual(within, 0, (within, len(at_walls)))

    def test_a_square_and_a_car_park_have_things_lying_on_them(self):
        square = {'id': 'sq', 'kind': 'paved', 'tags': {'highway': 'pedestrian'},
                  'rings': [[[40, 40], [140, 40], [140, 110], [40, 110]]]}
        park = {'id': 'pk', 'kind': 'paved', 'tags': {'amenity': 'parking'},
                'rings': [[[300, 300], [380, 300], [380, 360], [300, 360]]]}
        road = self.build([self.cell(areas=[square, park])])[0]
        bits = self.triangles(road, BITS)
        on_square = [tri for tri in bits if all(40 <= p[0] <= 140 and 40 <= p[1] <= 110 for p in tri)]
        on_park = [tri for tri in bits if all(300 <= p[0] <= 380 and 300 <= p[1] <= 360 for p in tri)]
        # strips of up to eight metres on a lattice of six
        self.assertGreater(len(on_square), 60)
        self.assertGreater(len(on_park), 40)
        # and none of it outside its area
        self.assertEqual(len(bits), len(on_square) + len(on_park))
        area = area_of(on_square)
        self.assertGreater(area, .06 * 100 * 70)
        self.assertLess(area, .5 * 100 * 70)
        # a car park has the marks of tyres and sealed cracks: the road's sheets, the bottom row of the atlas
        low = sum(1 for u, v in self.uvs(road, BITS) if v < .25 + 1e-6)
        self.assertGreater(low, 40)

    def test_the_same_tile_twice_is_the_same(self):
        first, second = self.triangles(self.town(), (*BITS, COVERS)), self.triangles(self.town(), (*BITS, COVERS))
        self.assertEqual(first, second)


class Paving(test_road_seat.RoadSeatTests):
    """A region's own pavements (paving_art.py, paving_lib.lua, generator.lua ROADS.YARD.region)."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("package.loaded['ge/extensions/e2r/paving_lib'] = (function() "
                         + (LUA / 'paving_lib.lua').read_text(encoding='utf8') + " end)()")
        self.generator = self.lua.execute(test_road_seat.SOURCE.read_text(encoding='utf8'))

    def paving(self, highway, **options):
        street = {'id': 's', 'width': 7, 'points': line(-100, 250, 600, 250), 'tags': {'highway': highway, 'sidewalk': 'both'}}
        road = self.build([self.cell(street)], **options)[0]
        names = set()
        for item in road['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material.startswith(('e2rf_pave_', 'e2rf_sidewalk')):
                    names.add(mesh.material[5:])
        return names

    def test_a_post_soviet_towns_sidewalks_are_block_paving_and_old_asphalt(self):
        # (test_road_seat's, with the library: Britain has flagstones of its own, not the game's slab)
        self.assertEqual(self.paving('secondary', country='ukraine'), {'sidewalk_tile'})
        self.assertEqual(self.paving('residential', country='ukraine'), {'sidewalk_asphalt'})
        self.assertEqual(self.paving('secondary', country='united-kingdom'), {'pave_york'})
        self.assertEqual(self.paving('secondary', country='ukraine', realStyle=False), {'sidewalk'})

    def test_the_table_is_the_modules_and_names_only_its_kinds(self):
        self.assertEqual((LUA / 'paving_lib.lua').read_text(encoding='utf8'), paving_art.lua_text(),
                         'run earthng/paving_art.py --lua')
        for pair in list(paving_art.BLOCKS.values()) + list(paving_art.COUNTRIES.values()):
            for kind in pair:
                self.assertTrue(kind is None or kind in paving_art.MATERIALS, kind)
        # the snow universe covers each of them
        universe = (LUA / 'universe.lua').read_text(encoding='utf8')
        for kind in paving_art.MATERIALS:
            self.assertIn(f"{kind} = 'snow'", universe)

    def test_a_country_has_the_paving_of_its_streets(self):
        self.assertEqual(self.paving('primary', country='us-new-york'), {'pave_usa'})
        self.assertEqual(self.paving('primary', country='great-britain'), {'pave_york'})
        self.assertEqual(self.paving('residential', country='great-britain'), {'pave_flag'})
        self.assertEqual(self.paving('residential', country='portugal'), {'pave_calcada'})
        self.assertEqual(self.paving('primary', country='netherlands'), {'pave_brick'})
        self.assertEqual(self.paving('residential', country='germany'), {'pave_square'})
        # by the look's block where the pack has a look
        self.assertEqual(self.paving('primary', look={'block': 'north-america'}), {'pave_usa'})
        # a post-Soviet town keeps its own, an unknown land the game's slab; so does a tile with
        # the switch off or of another style
        self.assertEqual(self.paving('primary', country='ukraine'), {'sidewalk_tile'})
        self.assertEqual(self.paving('primary', country='nowhere'), {'sidewalk'})
        self.assertEqual(self.paving('primary', country='us', streetPaving=False), {'sidewalk'})
        self.assertEqual(self.paving('primary', country='us', realStyle=False), {'sidewalk'})

    def materials_of(self, part, x0, y0, x1, y1):
        """The materials of the triangles that lie wholly in a rectangle, and their top height."""
        names = {}
        for item in (part['items'] or self.lua.table()).values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                for k in range(1, len(mesh.faces) + 1, 3):
                    pts = [mesh.verts[mesh.faces[k + n].v + 1] for n in range(3)]
                    if all(x0 <= p.x + item.pos[1] <= x1 and y0 <= p.y + item.pos[2] <= y1 for p in pts):
                        names[mesh.material[5:]] = names.get(mesh.material[5:], 0) + 1
        return names

    def test_a_square_and_a_footpath_are_paved_with_the_regions_stones(self):
        square = {'id': 'sq', 'kind': 'paved', 'tags': {'highway': 'pedestrian'},
                  'rings': [[[40, 40], [140, 40], [140, 110], [40, 110]]]}
        park = {'id': 'pk', 'kind': 'paved', 'tags': {'amenity': 'parking'},
                'rings': [[[300, 300], [380, 300], [380, 360], [300, 360]]]}
        path = {'id': 'p', 'kind': 'path', 'points': [[200, 100, 20], [300, 130, 20]], 'tags': {'highway': 'footway', 'width': '3'}}
        earth = {'id': 'e', 'kind': 'path', 'points': [[200, 200, 20], [300, 230, 20]], 'tags': {'highway': 'path', 'width': '2'}}

        def kinds(**options):
            # Check the first paving in each region, independently of the way-id variants.
            options.setdefault('streetVariety', False)
            parts = self.build([self.cell(areas=[square, park], lines=[path, earth])], **options)
            seen = {}
            for part in parts[:2]:
                for name, n in self.materials_of(part, 45, 45, 135, 105).items():
                    seen[('square', name)] = n
                for name, n in self.materials_of(part, 305, 305, 375, 355).items():
                    seen[('park', name)] = n
                for name, n in self.materials_of(part, 195, 90, 305, 140).items():
                    seen[('path', name)] = n
                for name, n in self.materials_of(part, 195, 190, 305, 240).items():
                    seen[('earth', name)] = n
            return seen
        varied = kinds(country='ukraine', streetVariety=True)
        self.assertTrue(any(area == 'park' and kind.startswith('pave_') and n > 20
                            for (area, kind), n in varied.items()))
        town = kinds(country='ukraine')
        # a post-Soviet town: big worn plates over the square, hexagons along the path
        self.assertGreater(town.get(('square', 'pave_plate'), 0), 20)
        self.assertNotIn(('square', 'paved'), town)
        self.assertGreater(town.get(('path', 'pave_hex'), 0), 4)
        self.assertNotIn(('path', 'footway'), town)
        # a car park is asphalt with oil drops; other paved ground (an apron) concrete slabs; a path of earth stays
        self.assertGreater(town.get(('park', 'pave_lot'), 0), 20)
        self.assertNotIn(('park', 'paved'), town)
        self.assertNotIn(('park', 'pave_plate'), town)
        self.assertGreater(town.get(('earth', 'trodden'), 0), 4)
        works = {'id': 'w', 'kind': 'paved', 'tags': {'aeroway': 'apron'}, 'rings': park['rings']}
        platform = {'id': 'pl', 'kind': 'paved', 'tags': {'railway': 'platform'}, 'rings': park['rings']}
        for area, kind in ((works, 'pave_slabs'), (platform, 'paved')):
            seen = {}
            for part in self.build([self.cell(areas=[area])], country='ukraine', streetVariety=False)[:2]:
                seen.update(self.materials_of(part, 305, 305, 375, 355))
            self.assertGreater(seen.get(kind, 0), 20, (area['tags'], seen))
        self.assertGreater(kinds(country='california').get(('park', 'pave_lot'), 0), 20)
        # another land's own
        self.assertGreater(kinds(look={'block': 'central'}).get(('square', 'pave_tram'), 0), 20)
        self.assertGreater(kinds(country='netherlands').get(('path', 'pave_dutch'), 0), 4)
        # with the switch off, in another style and in a land the table has no word for: as before
        for options in ({'country': 'ukraine', 'streetPaving': False}, {'country': 'ukraine', 'realStyle': False}, {'country': 'nowhere'}):
            plain = kinds(**options)
            self.assertGreater(plain.get(('square', 'paved'), 0), 4, options)
            self.assertGreater(plain.get(('path', 'footway'), 0), 4, options)
            self.assertFalse([k for k in plain if k[1].startswith('pave_')], options)

    def test_the_paving_runs_along_its_street(self):
        # a street at 30 degrees: the slabs' joints follow the kerb (v is the distance from it)
        dx, dy = 3 ** .5 / 2, .5
        street = {'id': 's', 'width': 7, 'points': [[50, 100, 20], [50 + 400 * dx, 100 + 400 * dy, 20]],
                  'tags': {'highway': 'residential', 'sidewalk': 'both'}}
        road = self.build([self.cell(street)], country='us')[0]
        seen = 0
        for item in road['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material != 'e2rf_pave_usa':
                    continue
                for k in range(1, len(mesh.faces) + 1):
                    face = mesh.faces[k]
                    x, y, z = mesh.verts[face.v + 1].x + item.pos[1], mesh.verts[face.v + 1].y + item.pos[2], mesh.verts[face.v + 1].z + item.pos[3]
                    if z < 20.1:
                        continue                         # (a slab's side face, down to the road)
                    across = abs((x - 50) * dy - (y - 100) * dx)           # m from the centre line
                    if 3.7 < across < 5.6:
                        # v = metres from the kerb's outer edge over the sheet's 3 m
                        self.assertAlmostEqual(mesh.uvs[face.u + 1].v, (across - 3.75) / 3, delta=.02)
                        seen += 1
        self.assertGreaterEqual(seen, 8)


# (only this file's tests: the seat's own are test_road_seat's)
def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(Atlas))
    for case in (OnTheStreet, Paving):
        for name in loader.getTestCaseNames(case):
            if name not in loader.getTestCaseNames(test_road_seat.RoadSeatTests):
                suite.addTest(case(name))
    return suite


if __name__ == '__main__':
    unittest.main()
