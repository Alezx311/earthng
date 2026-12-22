"""A shop's name in a proportional face (type_art.py, type_lib.lua, generator.lua BLD.TYPE)."""
import unittest
from pathlib import Path

import fast_style
import test_pins
import type_art

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
STREET = test_pins.STREET
QUAD = 6
BLOCK = {'id': 'block', 'rings': [[[40, 60, 0], [100, 60, 0], [100, 84, 0], [40, 84, 0]]],
         'tags': {'building': 'apartments', 'building:levels': '5'}}


def shop(name, x=70, **tags):
    return {'id': 'shop', 'kind': 'pin', 'pos': [x, 82, 0], 'tags': {'e2r_cat': 'shop_map', 'shop': 'bakery', 'name': name, **tags}}


class TypeLibrary(unittest.TestCase):
    def test_the_glyphs_go_on_from_the_plates_and_hold_the_letters_of_more(self):
        chars = type_art.glyphs()
        self.assertTrue(chars.startswith(fast_style.GLYPHS[:fast_style.GLYPHS.index('z') + 1]))
        self.assertEqual(set(type_art.MORE) - set(chars), set('ĂăşȘșȚț'), 'the last ones, set as their base letters')
        self.assertEqual(len(chars), len(set(chars)))
        self.assertLessEqual(len(chars), type_art.PER ** 2)
        for ch in 'ÄÖÜßŁŻÉÑťőğ&':
            self.assertIn(ch, chars)

    def test_every_face_has_its_two_inks(self):
        for face in type_art.FACES:
            for kind in (f'type_{face}', f'type_{face}_dark'):
                m = fast_style.MATERIALS['e2rf_' + kind]
                self.assertTrue(m['alphaTest'] and not m['castShadows'], kind)
                self.assertIn(f'type_{face}_o.data', m['Stages'][0]['opacityMap'])
        self.assertLess(sum(fast_style.KINDS['type_slab_dark'][1][:3]), .3)
        self.assertEqual(set(type_art.NARROWER.values()), {'cond'})

    @unittest.skipUnless(type_art.ready(), 'the fonts of the BeamNG install')
    def test_the_library_in_git_is_what_the_fonts_give(self):
        self.assertEqual((LUA / 'type_lib.lua').read_text(encoding='utf8'), type_art.lua_text(),
                         'run earthng/type_art.py --lua')
        for face in type_art.FACES:
            atlas, table = type_art.face_art(face)
            self.assertEqual(atlas.size, (type_art.PER * type_art.CELL,) * 2)
            self.assertEqual(len(table['advance']), len(type_art.glyphs()), face)
            self.assertTrue(.45 < table['cap'] < .6 and .15 < table['base'] < .3, face)
            self.assertLess(table['advance']['і'], table['advance']['Щ'], 'a letter has its own width')
            # no ink within 5 px of a cell's edge: a neighbour's mips stay out of a letter's quad
            ink = atlas.point(lambda v: 255 if v > 40 else 0)
            for k in range(type_art.PER):
                for band in ((k * type_art.CELL, 0, k * type_art.CELL + 5, atlas.height), (0, k * type_art.CELL, atlas.width, k * type_art.CELL + 5)):
                    self.assertIsNone(ink.crop(band).getbbox(), (face, band))


class TypeScene(test_pins.PinScene):
    """generator.lua with the type library, as the game requires it."""
    def setUp(self):
        from lupa.luajit21 import LuaRuntime
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        for name in ('pin_lib', 'type_lib'):
            self.lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            self.lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
        self.lib = self.lua.eval("package.loaded['ge/extensions/e2r/type_lib']")
        self.g = self.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

    def scene(self, name, **options):
        return self.build([{'roads': [STREET], 'buildings': [BLOCK], 'points': [shop(name)]}], pinArt=True, **options)

    def letters(self, scene):
        return {kind: self.corners(scene, 'e2rf_' + kind) for kind in fast_style.TYPE_KINDS if self.corners(scene, 'e2rf_' + kind)}

    def test_a_name_is_set_in_one_face_by_its_letters_widths(self):
        chars, size = self.g.signFit('Хліб', 8, .48)
        face = chars.face
        self.assertIn(face, list(self.g.TYPE.faces.values()))
        adv = self.lib.faces[face].adv
        index = {ch: k for k, ch in enumerate(self.lib.glyphs)}
        want = sum(adv[index[ch] + 1] for ch in 'Хліб') + 3 * self.g.TYPE.track
        self.assertAlmostEqual(chars.width, want, places=6)
        self.assertAlmostEqual(self.g.signWidth(chars, size), want * .48, places=6)
        self.assertLess(want, 4 * .6, 'tighter than the plates\' fixed step')
        self.assertEqual(self.g.signFit('Хліб', 8, .48)[0].face, face, 'the same name, the same face')

    def test_the_wall_shows_the_name_in_that_face(self):
        found = self.letters(self.scene('Litera'))
        self.assertEqual(len(found), 1, found.keys())
        (kind, points), = found.items()
        self.assertEqual(kind, 'type_' + self.g.signFit('Litera', 8, .48)[0].face)
        self.assertEqual(len(points), QUAD * len('Litera'))
        self.assertFalse(self.corners(self.scene('Litera'), 'e2rf_glyphs'))
        xs = [p[0] for p in points]
        self.assertLess(max(xs) - min(xs), 6 * .6 * .6 + .5, 'letters stand close, not a cell apart')
        self.assertTrue(all(p[1] > 83.9 for p in points), 'before the wall to the street')

    def test_a_long_name_takes_the_narrow_face_before_it_shrinks(self):
        name = 'Продукти Біля Дому'
        wide = None
        for face in ('sans', 'display', 'slab'):
            chars, size = self.g.signFit(name, 100, .48, face)
            self.assertEqual((chars.face, size), (face, .48))
            wide = max(wide or 0, self.g.signWidth(chars, size))
            room = self.g.signWidth(chars, size) - .2
            chars, size = self.g.signFit(name, room, .48, face)
            self.assertEqual(chars.face, 'cond')
            self.assertEqual(size, .48, 'the narrow face fits at the full letter')
        chars, size = self.g.signFit(name, 2.5, .48, 'cond')
        self.assertTrue(.2 <= size < .48)
        self.assertIsNone(self.g.signFit(name, 1.0, .48))
        self.assertIsNone(self.g.signFit('Дуже довга назва магазину без кінця і краю', 100, .48))

    def test_letters_of_european_names_are_their_own_and_others_fold(self):
        index = {ch: k for k, ch in enumerate(self.lib.glyphs)}
        chars, _ = self.g.signFit('Łódź', 8, .48)
        self.assertEqual(list(chars.values())[:4], [index[c] for c in 'Łódź'])
        chars, _ = self.g.signFit('Rīga', 8, .48)                  # ī is outside the atlas
        self.assertEqual(list(chars.values())[:4], [index[c] for c in 'Riga'])
        self.assertIsNone(self.g.signFit('★★★★', 8, .48))
        chars, _ = self.g.signFit('A B', 8, .48)
        self.assertEqual(list(chars.values())[:3][1], -1, 'a space keeps its place and draws nothing')

    def test_without_the_atlases_the_plates_glyphs_stay(self):
        plain = self.scene('Litera', typeArt=False)
        self.assertFalse(self.letters(plain))
        self.assertEqual(len(self.near(self.corners(plain, 'e2rf_glyphs'), 70, 84, 8)), QUAD * len('Litera'))
        self.assertTrue(self.letters(self.scene('Litera', typeArt=True)))


if __name__ == '__main__':
    unittest.main()
