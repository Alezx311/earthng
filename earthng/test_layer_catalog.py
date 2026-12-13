"""The catalogue of shared edit layers (layer_catalog.py): rows, checks, install.

python -m unittest discover -s earthng -p test_layer_catalog.py
"""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import uuid
import zipfile

import layer_catalog as C


TARGET = {'kind': 'buildings', 'id': '20:0', 'at': [50.0, 30.0], 'box': [50.0, 30.0, 50.001, 30.001]}


def layer_zip(folder, ident, edits=1, extra=None):
    path = Path(folder) / f'earthng_edits_{ident}.zip'
    doc = {'schema': 'earthng-edits-v1', 'layer': ident,
           'edits': [{'id': str(uuid.uuid4()), 'op': 'hide', 'target': TARGET} for _ in range(edits)]}
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr(f'earthng/edits/{ident}/edits.json', json.dumps(doc))
        if extra:
            z.writestr(extra, 'x')
    return path


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def row(self, **more):
        path = layer_zip(self.tmp, 'kyiv-yards', 3)
        row = C.entry_for(path, 'https://github.com/someone/layers/releases/download/v1/earthng_edits_kyiv-yards.zip',
                          'Kyiv yards', 'someone', 'Courtyards redrawn')
        row.update(more)
        return row, path

    def test_a_row_of_a_layer_zip(self):
        row, _ = self.row()
        self.assertEqual((row['id'], row['edits'], row['author']), ('kyiv-yards', 3, 'someone'))
        self.assertEqual(len(row['sha256']), 64)
        with self.assertRaises(ValueError):
            C.entry_for(layer_zip(self.tmp, 'Bad Name'), 'https://github.com/x', 'x')

    def test_bad_rows_are_left_out(self):
        row, _ = self.row()
        bad = [dict(row, url='http://github.com/x'), dict(row, url='https://example.com/x.zip'),
               dict(row, size=C.MAX_SIZE + 1), dict(row, sha256='x'), dict(row, id='../up'),
               dict(row, area=[50, 30, 49, 31]), {k: v for k, v in row.items() if k != 'title'}]
        got = C.parse({'schema': C.SCHEMA, 'layers': bad + [row, dict(row, title='again')]})
        self.assertEqual([r['title'] for r in got], ['Kyiv yards'], 'only the good row, once')
        self.assertEqual(C.parse({'schema': 'other', 'layers': [row]}), [])

    def test_install_checks_the_file_and_puts_it_into_mods(self):
        row, path = self.row()
        row = C.check_entry(row)
        mods = self.tmp / 'game'
        self.assertEqual(C.state(row, mods), 'missing')

        def fetch(url, dest, size):
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, dest)
            return Path(dest)
        got = C.install(row, self.tmp / 'home', mods, fetch=fetch)
        self.assertEqual(got.name, 'earthng_edits_kyiv-yards.zip')
        self.assertEqual(C.state(row, mods), 'installed')
        self.assertFalse((self.tmp / 'home' / 'downloads' / got.name).exists(), 'the download is dropped')
        self.assertTrue(C.remove(row, mods))
        self.assertEqual(C.state(row, mods), 'missing')

    def test_a_zip_with_anything_else_or_another_file_is_refused(self):
        row, _ = self.row()
        row = C.check_entry(row)
        (self.tmp / 'o').mkdir()
        other = layer_zip(self.tmp / 'o', 'kyiv-yards', 3, extra='lua/ge/extensions/evil.lua')
        with self.assertRaises(ValueError):
            C.check_zip(row, other)
        bigger = dict(row, size=other.stat().st_size, sha256=C.file_sha256(other))
        with self.assertRaises(ValueError):
            C.check_zip(bigger, other)

    def as_row(self, path):
        return {'id': 'kyiv-yards', 'size': path.stat().st_size, 'sha256': C.file_sha256(path)}

    def test_an_entry_named_like_a_folder_still_counts(self):
        # a name ending in "/" can carry bytes: the game mounts the zip, so nothing but the layer goes in
        path = layer_zip(self.tmp, 'kyiv-yards', 1, extra='scripts/evil/modScript.lua/')
        with self.assertRaisesRegex(ValueError, 'holds only'):
            C.check_zip(self.as_row(path), path)
        with zipfile.ZipFile(path, 'a') as z:
            z.writestr('earthng/', '')
        with self.assertRaisesRegex(ValueError, 'holds only'):
            C.check_zip(self.as_row(path), path)

    def test_a_layer_the_game_would_drop_is_not_installed(self):
        path = self.tmp / 'earthng_edits_kyiv-yards.zip'
        edit = {'id': str(uuid.uuid4()), 'op': 'tag', 'target': TARGET, 'set': {'': 'x'}}        # a tag with no key
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('earthng/edits/kyiv-yards/edits.json', json.dumps({'schema': 'earthng-edits-v1', 'edits': [edit]}))
        with self.assertRaisesRegex(ValueError, 'edit 1.*no key'):
            C.check_zip(self.as_row(path), path)
        with zipfile.ZipFile(path, 'w') as z:                                                   # nested 100000 deep
            z.writestr('earthng/edits/kyiv-yards/edits.json', '[' * 100000 + ']' * 100000)
        with self.assertRaises(ValueError):
            C.check_zip(self.as_row(path), path)

    def test_the_committed_catalogue_reads(self):
        self.assertIsInstance(C.load(), list)
        self.assertEqual(json.loads(C.CATALOG.read_text(encoding='utf-8'))['schema'], C.SCHEMA)

    def test_the_live_list_falls_back_to_the_carried_copy(self):
        rows, where = C.fetch_list(url='http://not-allowed.example/x.json', fallback=C.CATALOG)
        self.assertEqual(where, 'local')
        self.assertIsInstance(rows, list)


if __name__ == '__main__':
    unittest.main()
