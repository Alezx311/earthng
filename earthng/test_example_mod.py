"""The example mod of the guide (example_mod.py): the game's own checks take its model and its
style pack."""
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import example_mod
import test_edits

NS = '{http://www.collada.org/2005/11/COLLADASchema}'


class ExampleModTests(test_edits.Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.zip = example_mod.build(cls.tmp.name)
        cls.root = Path(cls.tmp.name) / 'earthng_example_mod'

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_zip_holds_the_mod_from_its_root(self):
        with zipfile.ZipFile(self.zip) as z:
            names = set(z.namelist())
        for name in ('art/shapes/earthng_example/kiosk/kiosk.dae', 'art/shapes/earthng_example/kiosk/main.materials.json',
                     'art/shapes/earthng_example/kiosk/kiosk_b.color.png', 'earthng/styles/example.json',
                     'earthng/styles/example.materials.json', 'earthng/styles/example/tiles_b.color.png'):
            self.assertIn(name, names)

    def test_the_model_names_its_material_and_has_a_collision_mesh(self):
        shape = self.root / example_mod.SHAPE
        tree = ET.parse(shape / 'kiosk.dae').getroot()
        self.assertEqual(tree.find(f'{NS}asset/{NS}up_axis').text, 'Z_UP')
        nodes = [n.get('name') for n in tree.iter(f'{NS}node')]
        self.assertIn('Colmesh-1', nodes)
        self.assertIn('kiosk_a100', nodes)
        materials = json.loads((shape / 'main.materials.json').read_text(encoding='utf-8'))
        named = [m.get('name') for m in tree.iter(f'{NS}material')]
        self.assertEqual(named, list(materials))
        for m in materials.values():
            self.assertEqual(m['mapTo'], m['name'])
            self.assertTrue((self.root / m['Stages'][0]['baseColorMap'].lstrip('/')).is_file())
        # the ground at 0: nothing under it, the roof under 3 m
        zs = [float(v) for v in tree.find(f".//{NS}float_array[@id='g0-pos-array']").text.split()][2::3]
        self.assertEqual(min(zs), 0)
        self.assertLess(max(zs), 3)
        # and the path is one an edit may carry (edits.lua shapePath)
        self.assertTrue(self.edits.shapePath('/' + example_mod.SHAPE + '/kiosk.dae'))

    def test_the_style_pack_is_one_the_game_takes(self):
        pack = self.lua.eval("require('ge/extensions/e2r/stylepack')")
        houses = self.lua.table_from({'styles': self.table({
            'ua_brick': {'walls': 'silicate 5', 'roofs': 'sheet 5', 'shapes': 'gabled 5 hipped 4', 'pitch': [28, 38]}})})
        styles = self.root / example_mod.STYLES
        doc = json.loads((styles / 'example.json').read_text(encoding='utf-8'))
        defs = json.loads((styles / doc['materials']).read_text(encoding='utf-8'))
        prefix = pack.prefixOf('/earthng/styles/example.json')
        self.assertEqual(prefix, 'example')
        words, keep = pack.materialWords(self.table(defs), prefix)
        self.assertEqual(sorted(self.plain(words)['walls']), ['example_plaster', 'example_tiles'])
        self.assertEqual(sorted(self.plain(words)['roofs']), ['example_tin'])
        self.assertEqual(len(self.plain(keep)), len(defs), 'every material of the file is one the pack may bring')
        checked = pack.validate(self.table(doc), houses, self.edits.ZONE_OPTIONS, words)
        self.assertNotIsInstance(checked, tuple, checked)     # (nil, why) when the game refuses it
        self.assertIn('example_house', self.plain(checked)['styles'])
        self.assertEqual(self.plain(checked)['presets'][0]['id'], 'example_street')
        for m in defs.values():
            self.assertTrue((self.root / m['Stages'][0]['baseColorMap'].lstrip('/')).is_file())


if __name__ == '__main__':
    unittest.main()
