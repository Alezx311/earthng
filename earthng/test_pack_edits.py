"""A layer of edits baked into a pack (pack_edits.py) and taken into a project (app_service.py).

python -m unittest discover -s earthng -p test_pack_edits.py
"""
import json
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

import app_service
import pack_edits
from test_app_service import Recorder, planet_zip


def edit(op='hide'):
    return {'id': str(uuid.uuid4()), 'op': op,
            'target': {'kind': 'buildings', 'id': '100:0', 'at': [50.0, 30.0], 'box': [50.0, 30.0, 50.001, 30.001]}}


def layer(*edits):
    return {'schema': pack_edits.SCHEMA, 'edits': list(edits)}


class PackEditsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pack = self.dir / 'earthng_ukraine_kyiv.zip'
        with zipfile.ZipFile(self.pack, 'w') as archive:
            archive.writestr('earthng/countries/ukraine/manifest.json', '{}')

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_refuses_what_the_game_would(self):
        pack_edits.check(layer(edit(), edit('tag')))
        same = edit()
        for bad in ({'schema': 'nope', 'edits': []}, {'schema': pack_edits.SCHEMA},
                    layer(dict(edit(), id='x')), layer(same, same), layer(dict(edit(), op='melt')), layer(42)):
            with self.assertRaises(ValueError, msg=bad):
                pack_edits.check(bad)

    def test_bake_adds_the_layer_and_replaces_it_again(self):
        first = layer(edit())
        name = pack_edits.bake(self.pack, first)
        self.assertEqual(name, 'earthng_ukraine_kyiv')
        carried = pack_edits.baked(self.pack)
        self.assertEqual(list(carried), [name])
        self.assertEqual(carried[name]['layer'], name)
        second = layer(edit(), edit())
        pack_edits.bake(self.pack, second)
        carried = pack_edits.baked(self.pack)
        self.assertEqual(len(carried[name]['edits']), 2, 'the entry is replaced, not added twice')
        with zipfile.ZipFile(self.pack) as archive:
            names = archive.namelist()
        self.assertEqual(names.count(f'earthng/edits/{name}/edits.json'), 1)
        self.assertIn('earthng/countries/ukraine/manifest.json', names)
        self.assertEqual(list(self.dir.glob('*.zip')), [self.pack], 'no temporary zip left')

    def test_layer_names_are_what_the_game_takes(self):
        self.assertEqual(pack_edits.layer_name('earthng ukraine (kyiv).zip'), 'earthng-ukraine-kyiv')
        self.assertEqual(pack_edits.layer_name('_x.zip'), 'x')
        with self.assertRaises(ValueError):
            pack_edits.bake(self.pack, layer(edit()), name='../x')

    def test_command_line(self):
        path = self.dir / 'mine.json'
        path.write_text(json.dumps(layer(edit())), encoding='utf-8')
        self.assertEqual(pack_edits.main(['check', str(path)]), 0)
        self.assertEqual(pack_edits.main(['bake', str(path), str(self.pack), '--name', 'kyiv-fixes']), 0)
        self.assertIn('kyiv-fixes', pack_edits.baked(self.pack))


class ProjectEditsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        game = self.root / 'BeamNG' / 'current'
        (game / 'mods').mkdir(parents=True)
        self.out = Recorder()
        with patch.object(app_service.country_fetch, 'default_mods', return_value=game):
            self.service = app_service.Service(out=self.out, root=self.root / 'home')

    def tearDown(self):
        self.tmp.cleanup()

    def ask(self, **request):
        self.service.handle({'id': 7, **request})
        return self.out.messages()[-1]

    def test_a_layer_file_goes_into_a_project_and_out_as_the_build_layer(self):
        project = {'schema': app_service.PROJECT_SCHEMA, 'id': 'kyiv-yard', 'title': 'Kyiv yard',
                   'selection': {'place': 'ukraine', 'box': [30.4, 50.4, 30.45, 50.43]}}
        self.assertTrue(self.ask(cmd='project_save', project=project)['ok'])
        self.assertIsNone(self.service.project_layer('kyiv-yard'), 'no edits: nothing to bake')
        path = self.root / 'mine.json'
        path.write_text(json.dumps(layer(edit(), edit('tag'))), encoding='utf-8')
        answer = self.ask(cmd='project_edits', name='kyiv-yard', path=str(path))
        self.assertTrue(answer['ok'], answer)
        self.assertEqual(answer['edits'], 2)
        built = self.service.project_layer('kyiv-yard')
        self.assertEqual(built['schema'], pack_edits.SCHEMA)
        self.assertEqual(built['title'], 'Kyiv yard')
        self.assertEqual(len(built['edits']), 2)
        path.write_text(json.dumps({'schema': 'nope'}), encoding='utf-8')
        self.assertFalse(self.ask(cmd='project_edits', name='kyiv-yard', path=str(path))['ok'])


    def test_a_build_of_the_project_bakes_its_edits_into_the_pack(self):
        self.service.addons_path = self.root / 'no-addons.json'
        self.service.places = [{'id': 'albania', 'name': 'Albania', 'pbf': 'https://x/albania.osm.pbf'}]
        self.service.by_id = {'albania': self.service.places[0]}
        self.service.boundaries = {}
        game = Path(self.service.mods)
        planet_zip(game / 'mods' / app_service.PLANET, '0.7.0')
        project = {'schema': app_service.PROJECT_SCHEMA, 'id': 'tirana', 'edits': [edit()],
                   'selection': {'place': 'albania', 'box': [19.8, 41.3, 19.85, 41.34]}}
        self.assertTrue(self.ask(cmd='project_save', project=project)['ok'])

        def fake_build(place, mods, **kw):
            pack = Path(mods) / 'mods' / 'earthng_albania.zip'
            with zipfile.ZipFile(pack, 'w') as archive:
                archive.writestr('earthng/countries/albania/manifest.json', '{}')
            return pack
        with patch.object(app_service, 'build_info', return_value={'planetVersion': '0.7.0'}),                 patch.object(app_service.country_fetch, 'build_place', side_effect=fake_build):
            self.assertTrue(self.ask(cmd='build', place='albania', box=[19.8, 41.3, 19.85, 41.34], project='tirana')['ok'])
            self.service.job.join(30)
        done = [m for m in self.out.messages() if m.get('event') == 'done'][-1]
        self.assertEqual(done['result'], 'complete', done)
        carried = pack_edits.baked(game / 'mods' / 'earthng_albania.zip')
        self.assertEqual(len(carried['earthng_albania']['edits']), 1)


if __name__ == '__main__':
    unittest.main()
