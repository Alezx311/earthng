"""What a map point looks like with the planet's fal-made art (pin_art.py, pin_lib.lua): a monument
as a shape of the planet, fronts from the atlas, posters on billboards, surfaces on the tall, a
shop's front by what it sells, an engraving on an info stand, the wells and shrines of a village."""
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import fal_mesh
import pin_art
import poi_types
import test_pins

ROOT = Path(__file__).resolve().parents[1]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
STREET = test_pins.STREET
QUAD = 6        # the corners PinScene.corners counts for one quad: two triangles


def pin(ident, x, cat, y=70, **tags):
    return {'id': ident, 'kind': 'pin', 'pos': [x, y, 0], 'tags': {'e2r_cat': cat, **{k.replace('__', ':'): v for k, v in tags.items()}}}


class PinArtRules(unittest.TestCase):
    def test_every_pick_names_a_model_and_nothing_is_both_picked_and_skipped(self):
        for key, names in pin_art.PICK.items():
            self.assertNotIn(key, pin_art.SKIP)
            for name in names:
                self.assertIn(name, pin_art.MODELS, key)
        # nobody's likeness, no writing, no symbol: the pictures are asked for without them
        for word in ('No text', 'no inscriptions', 'no emblems', 'no flags'):
            self.assertIn(word, pin_art.MODEL_STYLE)

    def test_the_atlases_hold_what_the_library_says(self):
        cells = pin_art.skin_cells()
        self.assertEqual(len(cells), sum(c * r for c, r, _, _, _ in pin_art.SKINS.values()))
        self.assertEqual(len({name for name, _, _ in cells}), len(cells), 'a cell a name')
        text = pin_art.lua_text()
        for name, _, _ in cells:
            self.assertIn(f'    {name} = {{', text)
        self.assertIn(f'count = {len(pin_art.POSTERS) * 4}', text)
        for name in pin_art.MATERIALS:
            self.assertIn(f'    {name} = ', text)

    def test_every_class_of_fronts_has_its_tags_and_its_fascia(self):
        classes = pin_art.front_classes()
        self.assertEqual(len(classes), len(set(classes)))
        self.assertEqual(set(classes), set(pin_art.FRONT_TAGS))
        self.assertEqual(set(classes), set(pin_art.FRONT_BANDS))
        values = [value for name in classes for value in pin_art.FRONT_TAGS[name]]
        self.assertEqual(len(values), len(set(values)), 'a value of shop= has one class')
        # the fronts carry no words, whatever the country
        for word in ('no text', 'no letters', 'no logos', 'no signs'):
            self.assertIn(word, pin_art.FRONT_STYLE)

    def test_every_picture_is_of_a_mark_and_nothing_military_is_drawn(self):
        marks = pin_art.picture_marks()
        self.assertEqual(len(marks), len(set(marks)))
        self.assertTrue(set(marks) <= set(poi_types.marks()))
        self.assertNotIn('tank', marks)
        asked = ' '.join(prompt for _, prompt in pin_art.PICTURES.values()).lower()
        for word in ('soldier', 'weapon', 'cannon', 'army', 'military', 'war'):
            self.assertNotRegex(asked, rf'\b{word}\b')
        for word in ('no text', 'no letters', 'no captions'):
            self.assertIn(word, pin_art.PICTURE_STYLE)

    def test_the_rural_models_are_models_of_their_categories(self):
        for cat, names in pin_art.CATS.items():
            for name in names:
                self.assertIn(name, pin_art.MODELS, cat)
        for name in pin_art.RURAL:
            self.assertIn(name, pin_art.YAW)

    def test_the_library_in_the_mod_is_the_one_pin_art_writes(self):
        if not pin_art.manifest():
            self.skipTest('the models are not cooked here (data/pin-art)')
        self.assertEqual((LUA / 'pin_lib.lua').read_text(encoding='utf8').replace('\r\n', '\n'), pin_art.lua_text(),
                         'run: python earthng/pin_art.py --lua')

    def test_a_sheet_is_cut_into_its_objects_and_a_pick_names_them(self):
        sheet = np.zeros((400, 900, 3), dtype=np.uint8)
        sheet[...] = (255, 0, 255)
        boxes = [(40, 30, 200, 170, (200, 60, 40)), (260, 40, 330, 160, (40, 160, 60)), (380, 30, 560, 170, (40, 60, 200)),
                 (620, 30, 860, 170, (120, 120, 120)),
                 (40, 230, 300, 370, (230, 200, 40)), (360, 230, 560, 370, (90, 90, 90)), (620, 240, 860, 360, (20, 20, 20))]
        for x0, y0, x1, y1, colour in boxes:
            sheet[y0:y1, x0:x1] = colour
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sheet.png'
            Image.fromarray(sheet).save(path)
            # the three widest of each row, in reading order
            pieces = pin_art.cut(path, 3, 2)
            self.assertEqual([tuple(p[p.shape[0] // 2, p.shape[1] // 2]) for p in pieces],
                             [(200, 60, 40), (40, 60, 200), (120, 120, 120), (230, 200, 40), (90, 90, 90), (20, 20, 20)])
            self.assertFalse(any((p[..., 0] > 240).all() and (p[..., 1] < 20).all() for p in pieces), 'no magenta left')
            # a row that came with more: the pick says which
            pieces = pin_art.cut(path, 3, 2, pick={0: (4, (0, 1, 2))})
            self.assertEqual(tuple(pieces[1][5, 5]), (40, 160, 60))
            with self.assertRaises(ValueError):
                pin_art.cut(path, 3, 2, pick={0: (5, (0, 1, 2))})

    def test_a_shape_carries_its_collision_box_round_the_plinth(self):
        # a 2 m plinth under a thin 6 m shaft: the box is the plinth's plan, as tall as the whole
        pos = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0), (-1, -1, 1), (1, 1, 1),
                        (-.2, -.2, 1), (.2, .2, 6), (.2, -.2, 6)], dtype=float)
        q = fal_mesh.Primitive(pos, np.tile((0., 0, 1), (len(pos), 1)), np.zeros((len(pos), 2)), np.array([(0, 1, 2), (6, 7, 8)]), 0)
        positions, faces = pin_art.foot_box(q)
        self.assertAlmostEqual(float(positions[:, 0].max()), 1.02)
        self.assertAlmostEqual(float(positions[:, 2].max()), 6.)
        self.assertEqual(len(faces), 12)
        text = fal_mesh.collada([q], {0: 'm'}, 'thing', collision=(positions, faces)).decode()
        self.assertIn('Colmesh-1', text)
        self.assertNotIn('Colmesh-1', fal_mesh.collada([q], {0: 'm'}, 'thing').decode())


class PinArtScene(test_pins.PinScene):
    def setUp(self):
        from lupa.luajit21 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().source = (LUA / 'pin_lib.lua').read_text(encoding='utf8')
        self.lua.execute("package.loaded['ge/extensions/e2r/pin_lib'] = assert(loadstring(source, 'pin_lib'))()")
        self.lib = self.lua.eval("package.loaded['ge/extensions/e2r/pin_lib']")
        self.g = self.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
        self.pins = self.lua.execute((LUA / 'pins.lua').read_text(encoding='utf8'))

    def props(self, scene):
        return [it for it in scene['items'].values() if '_pin_' in str(it.name)]

    def test_a_blocks_stair_doors_and_plinth_are_pictures_of_the_atlas(self):
        # (19.12, the user: entrances missing, the foot of the houses bare) two mapped stair doors on a
        # block's yard wall: a steel door's picture over each landing (pin_lib fronts.doors), a plinth
        # strip between and beyond them (fronts.plinths) and none in front of a door
        cells = [{'buildings': [{'id': 'flats', 'height': 27, 'tags': {'building': 'apartments'},
                                 'rings': [[[40, 60], [54, 60], [54, 140], [40, 140]]]}],
                  'points': [{'id': f'door{n}', 'kind': 'entrance', 'tags': {'entrance': 'staircase'},
                              'pos': [54, 60 + dy, 10]} for n, dy in enumerate((22, 57))]}]
        pictures = self.corners(self.build(cells, propSpacing=12), 'e2rf_pin_front')
        self.assertTrue(pictures)
        for dy in (22, 57):
            door = [p for p in pictures if abs(p[0] - 54) < .1 and abs(p[1] - 60 - dy) < .8]
            self.assertTrue(door, dy)
            self.assertFalse([p for p in pictures if abs(p[0] - 54.07) < .02 and abs(p[1] - 60 - dy) < 1.7], dy)
        plinth = [p for p in pictures if abs(p[0] - 54.07) < .02]
        self.assertTrue([p for p in plinth if 85 < p[1] < 115])
        self.assertTrue(all(p[2] < 10 + 1.2 for p in plinth))

    def test_a_monument_is_a_shape_of_the_planet_by_its_kind(self):
        if not list(self.lib.shapes.keys()):
            self.skipTest('pin_lib.lua has no models yet')
        points = [pin('bust', 60, 'monument', historic='memorial', memorial='bust', name='Taras'),
                  pin('obelisk', 120, 'monument', man_made='obelisk'),
                  pin('plaque', 180, 'monument', historic='memorial', memorial='plaque'),
                  pin('tank', 210, 'monument', historic='memorial', memorial='tank'),
                  pin('art', 260, 'sight', tourism='artwork', artwork_type='sculpture'),
                  pin('museum', 320, 'sight', tourism='museum'),
                  pin('road', 150, 'monument', y=90, historic='monument'),
                  pin('kerb', 400, 'monument', y=85, historic='monument')]
        scene = self.build([{'roads': [STREET], 'points': points}], pinModels=True)
        props = self.props(scene)
        shapes = {round(float(it.pos[1])): str(it.shape) for it in props}
        self.assertEqual(sorted(shapes), [60, 120, 260, 400], 'none for a plaque, a tank, a museum, one on the asphalt')
        self.assertRegex(shapes[60], r'/art/pins/bust_(bronze|stone)\.dae$')
        self.assertTrue(shapes[120].endswith('/art/pins/obelisk.dae'))
        self.assertRegex(shapes[260], r'/art/pins/(abstract_steel|abstract_bronze|statue_woman)\.dae$')
        # the one mapped a metre from the kerb has moved back until its plan is clear of the 8 m
        # street (BLD.pinRoom); every one is a solid prop
        moved = next(it for it in props if round(float(it.pos[1])) == 400)
        size = self.lib.shapes[str(moved.shape).rsplit('/', 1)[1][:-4]]
        self.assertGreaterEqual(90 - float(moved.pos[2]), 4 + max(size.w, size.d) / 2)
        self.assertLess(90 - float(moved.pos[2]), 4 + max(size.w, size.d) / 2 + 1.5, 'no further than it needs')
        for it in props:
            self.assertTrue(it.prop)
            self.assertEqual(it.collision, 'Collision Mesh')
        # its front (the shape's -y) to the street at y = 90: the frame's angle is pi, the item's -pi
        bust = next(it for it in props if round(float(it.pos[1])) == 60)
        self.assertAlmostEqual(abs(float(bust.rot[3])), 1, places=5)
        # a planet without the models stands nothing there
        self.assertFalse(self.props(self.build([{'roads': [STREET], 'points': points}], pinModels=False)))

    def test_a_bust_without_its_pedestal_stands_on_a_drawn_one(self):
        foot = self.lib.shapes.bust_bronze
        if not foot or not foot.lift:
            self.skipTest('no model with a drawn pedestal')
        # every bust of a row: the bronze ones are lifted by their pedestal, which is drawn under them
        points = [pin(f'bust{k}', 40 + k * 20, 'monument', historic='memorial', memorial='bust') for k in range(16)]
        scene = self.build([{'roads': [STREET], 'points': points}], pinModels=True, pinArt=True)
        bronze = [it for it in self.props(scene) if str(it.shape).endswith('bust_bronze.dae')]
        stone = [it for it in self.props(scene) if str(it.shape).endswith('bust_stone.dae')]
        self.assertTrue(bronze and stone)
        concrete = self.corners(scene, 'e2rf_pin_concrete')
        for it in bronze:
            under = self.near(concrete, float(it.pos[1]), float(it.pos[2]), 1)
            self.assertTrue(under)
            self.assertAlmostEqual(max(p[2] for p in under), float(it.pos[3]), places=2)
            self.assertAlmostEqual(float(it.pos[3]) - min(p[2] for p in under), foot.lift, places=2)
        for it in stone:
            self.assertFalse(self.near(concrete, float(it.pos[1]), float(it.pos[2]), 1))

    def test_posters_on_two_billboards_of_three_and_the_request_on_the_third(self):
        points = [pin(f'board{k}', 30 + k * 30, 'billboard') for k in range(12)]
        scene = self.build([{'roads': [STREET], 'points': points}], pinArt=True)
        posters, letters = self.corners(scene, 'e2rf_pin_poster'), self.corners(scene, 'e2rf_glyphs_dark')
        shown = [k for k in range(12) if self.near(posters, 30 + k * 30, 70, 4)]
        asking = [k for k in range(12) if self.near(letters, 30 + k * 30, 70, 4)]
        self.assertEqual(sorted(shown + asking), list(range(12)), 'a board shows a poster or asks, never both')
        self.assertTrue(shown and asking)
        self.assertGreater(len(shown), len(asking))
        k = shown[0]
        board = self.near(posters, 30 + k * 30, 70, 4)
        self.assertEqual(len(board), 2 * QUAD, 'a poster a face')
        self.assertGreater(min(p[2] for p in board), 3, 'on the board, over the heads')
        # without the planet's art every board asks
        plain = self.build([{'roads': [STREET], 'points': points}], pinArt=False)
        self.assertFalse(self.corners(plain, 'e2rf_pin_poster'))

    def test_fronts_from_the_atlas_and_surfaces_on_the_tall(self):
        points = [pin('kiosk', 60, 'kiosk'), pin('atm', 120, 'atm'), pin('booth', 160, 'water_vending'),
                  pin('wc', 200, 'toilets'), pin('locker', 240, 'parcel_locker'), pin('column', 280, 'ad_column'),
                  pin('tower', 340, 'water_tower', y=40, height='20'), pin('well', 30, 'well', y=40)]
        scene = self.build([{'roads': [STREET], 'points': points}], pinArt=True)
        skin = self.corners(scene, 'e2rf_pin_skin')
        self.assertEqual(len(self.near(skin, 60, 70, 3)), 4 * QUAD, 'a kiosk: its four walls')
        for x, what in ((120, 'the cash machine'), (160, 'the water booth'), (200, 'the toilet booth'), (240, 'the locker')):
            self.assertEqual(len(self.near(skin, x, 70, 2.5)), QUAD, what)
        self.assertEqual(len(self.near(skin, 280, 70, 2)), 16 * QUAD, 'the posters round the column')
        rust = self.near(self.corners(scene, 'e2rf_pin_rust'), 340, 40, 5)
        self.assertGreater(max(p[2] for p in rust), 19, 'the tank of the tower')
        self.assertTrue(self.near(self.corners(scene, 'e2rf_pin_stone'), 30, 40, 2), "the well's shaft")
        self.assertTrue(self.near(self.corners(scene, 'e2rf_pin_wood'), 30, 40, 2), "the well's posts")
        # a planet without the art: the same things in the yard's colours, a locker too
        plain = self.build([{'roads': [STREET], 'points': points}], pinArt=False)
        self.assertFalse(self.corners(plain, 'e2rf_pin_skin') or self.corners(plain, 'e2rf_pin_rust'))
        yard = self.corners(plain, 'e2rf_yard')
        for x in (60, 120, 160, 200, 240, 280):
            self.assertTrue(self.near(yard, x, 70, 3), x)

    def test_a_village_well_a_shrine_and_a_spring_are_shapes_by_their_category(self):
        cats = self.lib.cats
        if not cats or not cats.well:
            self.skipTest('pin_lib.lua has no rural models yet')
        points = [pin('shrine', 60, 'shrine'), pin('well', 120, 'well'), pin('spring', 180, 'spring')]
        points += [pin(f'cross{k}', 220 + k * 12, 'cross') for k in range(14)]
        scene = self.build([{'roads': [STREET], 'points': points}], pinModels=True, pinArt=True)
        shapes = {round(float(it.pos[1])): str(it.shape).rsplit('/', 1)[1][:-4] for it in self.props(scene)}
        self.assertIn(shapes[60], list(cats.shrine.values()))
        self.assertIn(shapes[120], list(cats.well.values()))
        self.assertIn(shapes[180], list(cats.spring.values()))
        # a cross in three is the stone one, the others stay the drawn wooden ones: never both
        wood = self.corners(scene, 'e2rf_pin_wood')
        stone = [k for k in range(14) if shapes.get(220 + k * 12) == 'stone_cross']
        drawn = [k for k in range(14) if self.near(wood, 220 + k * 12, 70, 2)]
        self.assertEqual(sorted(stone + drawn), list(range(14)))
        self.assertTrue(stone and len(drawn) > len(stone))
        # a model takes the place of the drawn thing
        self.assertFalse(self.near(self.corners(scene, 'e2rf_pin_white'), 60, 70, 2), 'no drawn shrine under the model')
        # a planet without the models draws them all as before
        plain = self.build([{'roads': [STREET], 'points': points}], pinModels=False, pinArt=True)
        self.assertFalse(self.props(plain))
        self.assertTrue(self.near(self.corners(plain, 'e2rf_pin_white'), 60, 70, 2))
        self.assertTrue(self.near(self.corners(plain, 'e2rf_pin_stone'), 120, 70, 2))

    def test_a_well_with_no_room_for_its_model_is_drawn_where_it_is_mapped(self):
        if not self.lib.cats or not self.lib.cats.well:
            self.skipTest('pin_lib.lua has no rural models yet')
        # a 2 m strip between two streets: the model's plan fits nowhere within its reach
        second = {'id': 'second', 'nodes': ['c', 'd'], 'width': 8, 'tags': {'highway': 'residential'},
                  'points': [[0, 80, 0], [400, 80, 0]]}
        scene = self.build([{'roads': [STREET, second], 'points': [pin('well', 120, 'well', y=85)]}], pinModels=True, pinArt=True)
        self.assertFalse(self.props(scene))
        shaft = self.near(self.corners(scene, 'e2rf_pin_stone'), 120, 85, 1.5)
        self.assertTrue(shaft, 'the drawn well, in its place')
        # a monument there is left to its stand, as before
        scene = self.build([{'roads': [STREET, second], 'points': [pin('m', 120, 'monument', y=85, historic='monument')]}],
                           pinModels=True, pinArt=True)
        self.assertFalse(self.props(scene))

    def test_a_shop_has_the_front_of_what_it_sells(self):
        fronts = self.lib.fronts
        # what the planet's art adds, and what it leaves to the drawn fronts
        self.build([{'roads': [STREET], 'points': []}], pinArt=True)
        more = self.g.FRONT.more
        self.assertEqual(self.g.shopClass(self.table({'shop': 'florist'})), more + fronts.classes.florist)
        self.assertEqual(self.g.shopClass(self.table({'shop': 'hairdresser'})), more + fronts.classes.beauty)
        self.assertEqual(self.g.shopClass(self.table({'amenity': 'pharmacy'})), self.g.FRONT.classes.pharmacy)
        self.assertEqual(self.g.shopClass(self.table({'shop': 'kiosk'})), 0)
        # its window and its door from the planet's atlas: two bays, the door first
        calls = []
        scene = self.lua.table_from({'polygon': lambda *a: calls.append(a)})
        wall = self.table([0, 0]), self.table([10, 0])
        k = fronts.classes.florist
        self.g.shopFront_(scene, *wall, 10, 2, 8, 0, 3.2, 0, more + k)
        self.assertEqual([c[0] for c in calls], ['pin_front', 'pin_front'])
        cells = []
        for c in calls:
            us, vs = [p[4] for p in c[1].values()], [p[5] for p in c[1].values()]
            cells.append((int(min(us) * fronts.cols), int(min(vs) * fronts.rows)))
            self.assertLess(max(us) - min(us), 1 / fronts.cols)
            self.assertLess(max(vs) - min(vs), 1 / fronts.rows)
        door, window = 2 * k + 1, 2 * k
        self.assertEqual(cells, [(door % fronts.cols, door // fronts.cols), (window % fronts.cols, window // fronts.cols)])
        # a planet without the art knows no such class
        self.build([{'roads': [STREET], 'points': []}], pinArt=False)
        self.assertEqual(self.g.shopClass(self.table({'shop': 'florist'})), 0)

    def test_a_mapped_shop_in_a_building_dresses_the_wall_nearest_it(self):
        block = {'id': 'block', 'rings': [[[40, 60, 0], [100, 60, 0], [100, 84, 0], [40, 84, 0]]],
                 'tags': {'building': 'apartments', 'building:levels': '5'}}
        points = [pin('flowers', 55, 'shop_map', y=82, shop='florist'),
                  pin('books', 85, 'shop_map', y=82, shop='books', name='Litera'),
                  pin('stall', 70, 'shop_map', y=82, shop='kiosk'),
                  pin('deep', 70, 'shop_map', y=70, shop='toys', e2r_in='yes')]
        scene = self.build([{'roads': [STREET], 'buildings': [block], 'points': points}], pinArt=True)
        glass = self.corners(scene, 'e2rf_pin_front')
        # a shop holds a unit of the ground floor (BLD.SHOP.part.unit: 9-16 m), three to five 3 m bays
        florist, books = len(self.near(glass, 55, 84, 9)) // QUAD, len(self.near(glass, 85, 84, 9)) // QUAD
        self.assertTrue(3 <= florist <= 5, f'the florist: a door and its windows ({florist})')
        self.assertTrue(3 <= books <= 5, f'the bookshop ({books})')
        self.assertEqual(len(glass), (florist + books) * QUAD, 'none for a kiosk, none for a shop inside a mall')
        self.assertTrue(all(p[1] > 83.9 for p in glass), 'on the wall to the street')
        # the named one writes its name over its front; the nameless one keeps the wall
        letters = self.corners(scene, 'e2rf_glyphs')
        self.assertEqual(len(self.near(letters, 85, 84, 6)), QUAD * len('Litera'))
        self.assertFalse(self.near(letters, 55, 84, 5))
        self.assertFalse(self.corners(scene, 'e2rf_storefront'))
        # a planet without the art leaves the wall alone
        plain = self.build([{'roads': [STREET], 'buildings': [block], 'points': points}], pinArt=False)
        self.assertFalse(self.corners(plain, 'e2rf_pin_front') or self.corners(plain, 'e2rf_glyphs'))

    def test_a_cell_and_a_poster_lie_inside_their_atlas(self):
        for name in ('atm', 'kiosk_side', 'cabinet_b'):
            u0, v0, u1, v1 = self.g.pinCell(name)
            self.assertTrue(0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1, name)
            self.assertAlmostEqual(u1 - u0, (1 - 2 * 6.5 / 512) / 4)
        seen = {tuple(round(v, 4) for v in self.g.pinPoster(k)) for k in range(40)}
        self.assertEqual(len(seen), 16)


class PinArtStands(test_pins.PinScene):
    """generator.lua with the points' types and the planet's art, as the game requires them."""
    def setUp(self):
        from lupa.luajit21 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        for name in ('pin_lib', 'poi_lib', 'poi'):
            self.lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            self.lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
        self.lib = self.lua.eval("package.loaded['ge/extensions/e2r/pin_lib']")
        self.g = self.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

    def corners(self, scene, material):
        out = []
        for item in scene['items'].values():
            for mesh in (item.meshes or self.lua.table()).values():
                if mesh.material == material:
                    for face in mesh.faces.values():
                        p, uv = mesh.verts[face.v + 1], mesh.uvs[face.u + 1]
                        out.append((p.x + item.pos[1], p.y + item.pos[2], p.z + item.pos[3], uv.u, uv.v))
        return out

    def test_a_stand_shows_an_engraving_of_its_type_and_a_tank_keeps_its_pictogram(self):
        P = self.lib.pictures
        points = [pin('castle', 100, 'castle', name='Olesko', start_date='1327'),
                  pin('falls', 200, 'waterfall'),
                  pin('tank', 300, 'monument', historic='memorial', memorial='tank', name='T')]
        scene = self.build([{'roads': [STREET], 'points': points}], pinArt=True)
        cards, marks = self.corners(scene, 'e2rf_pin_picture'), self.corners(scene, 'e2rf_poi_marks_dark')
        for x in (100, 200):
            card = self.near(cards, x, 70, 1.5)
            self.assertEqual(len(card), QUAD, x)
            self.assertFalse(self.near(marks, x, 70, 1.5), 'the card takes the place of the pictogram')
            wide = max(p[0] for p in card) - min(p[0] for p in card)
            tall = max(p[2] for p in card) - min(p[2] for p in card)
            self.assertAlmostEqual(wide / tall, P.aspect, places=2)
            board = self.near(self.corners(scene, 'e2rf_sign_white'), x, 70, 1.5)
            self.assertGreater(min(p[2] for p in card), min(p[2] for p in board))
            self.assertLess(max(p[2] for p in card), max(p[2] for p in board))
            self.assertGreater(min(p[1] for p in card), max(p[1] for p in board), 'on the face to the street (y = 90)')
        # the castle's card in the atlas: the cell its mark names
        k = P.cards[poi_types.marks().index('castle')]
        card = self.near(cards, 100, 70, 1.5)
        self.assertEqual((int(min(p[3] for p in card) * P.cols), int(min(p[4] for p in card) * P.rows)), (k % P.cols, k // P.cols))
        # nothing military is drawn: the tank's stand keeps its mark
        self.assertFalse(self.near(cards, 300, 70, 1.5))
        self.assertEqual(len(self.near(marks, 300, 70, 1.5)), QUAD)
        # a planet without the art: pictograms on every stand
        plain = self.build([{'roads': [STREET], 'points': points}], pinArt=False)
        self.assertFalse(self.corners(plain, 'e2rf_pin_picture'))
        self.assertEqual(len(self.corners(plain, 'e2rf_poi_marks_dark')), 3 * QUAD)


if __name__ == '__main__':
    unittest.main()
