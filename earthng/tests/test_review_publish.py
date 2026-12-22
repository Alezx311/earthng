"""review_publish.py on an in-memory bucket: real section zips (pack_sections.Writer), real layer zips
laid out as the hub writes them (EarthNG-site src/edits-layer.ts layerZip: one stored entry)."""
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cloud_publish  # noqa: E402
import pack_sections  # noqa: E402
import review_publish  # noqa: E402

KYIV = [30.0, 50.0, 31.5, 51.0]
LVIV = [24.0, 49.0, 25.5, 50.0]


class Bucket:
    def __init__(self):
        self.objects, self.writes = {}, []

    def fetch(self, key):
        return self.objects.get(key)

    def put(self, key, source, cache):
        data = bytes(source) if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
        self.objects[key] = data
        self.writes.append(key)
        return len(data)


def section_zip(path, sid, cells=b'cells of ' * 50):
    writer = pack_sections.Writer(path)
    folder = f'earthng/countries/ukraine/sections/{sid}'
    writer.add(f'{folder}/section.json', pack_sections.encode({'kind': 'earthng-section', 'id': sid}))
    writer.add(f'earthng/countries/ukraine/sections/{sid}/regions/{sid}/cells.bin', cells + sid.encode())
    writer.close()
    return Path(path).read_bytes()


def layer_zip(name, edits=1, extra=None, path=None):
    doc = {'schema': 'earthng-edits-v1', 'layer': name, 'edits': [
        {'id': f'00000000-0000-4000-8000-{n:012d}', 'op': 'tag',
         'target': {'kind': 'buildings', 'id': f'{n}:0', 'at': [50.0, 30.0], 'box': [50.0, 30.0, 50.001, 30.001]},
         'set': {'building:levels': '9'}} for n in range(1, edits + 1)]}
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as archive:
        archive.writestr(zipfile.ZipInfo(path or f'earthng/edits/{name}/edits.json', (2026, 1, 1, 0, 0, 0)), json.dumps(doc))
        if extra:
            archive.writestr(extra, b'surprise')
    return out.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class World:
    """Ukraine published with two sections, Kyiv and Lviv, and two layers on the hub."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.bucket = Bucket()
        sections = []
        for sid, bounds in (('r-kyiv', KYIV), ('r-lviv', LVIV)):
            data = section_zip(self.folder / f'{sid}.zip', sid)
            section = {'id': sid, 'region': sid[2:], 'title': sid, 'file': f'earthng_ukraine_{sid}.zip', 'size': len(data),
                       'sha256': sha(data), 'bounds': bounds}
            section['key'] = cloud_publish.section_key('ukraine', section)
            self.bucket.objects[section['key']] = data
            sections.append(section)
        own = {'schema': 'earthng-country-index-v1', 'id': 'ukraine', 'title': 'Ukraine', 'published': '2026-12-01T00:00:00Z',
               'sections': sections, 'whole': {'key': 'packs/ukraine/abc/earthng_ukraine.zip'}}
        data = cloud_publish.encode(own)
        self.index = cloud_publish.index_key('ukraine', data)
        self.bucket.objects[self.index] = data
        self.bucket.objects['index.json'] = cloud_publish.encode(cloud_publish.merged(None, own, self.index, own['published']))
        self.original = {s['id']: s for s in sections}
        self.zips = {('kyiv-heights', 'r1'): layer_zip('kyiv-heights', 2), ('everywhere', 'g1'): layer_zip('everywhere')}
        self.bucket.writes.clear()
        self.reports = []

    def layer(self, slug, revision, bounds=None, is_global=False):
        return {'slug': slug, 'revision': revision, 'zipSha256': sha(self.zips[(slug, revision)]), 'bounds': bounds, 'global': is_global}

    def build(self, layers, sections=('r-kyiv',), generation=1):
        return {'id': generation, 'pack': 'ukraine', 'sections': list(sections), 'layers': layers,
                'fingerprint': f'{generation:064x}', 'generation': generation}

    def run(self, build):
        return review_publish.publish(self.bucket, build, self.folder / 'work', lambda s, r: self.zips[(s, r)],
                                      report=lambda status, **extra: self.reports.append((status, extra)), emit=lambda line: None,
                                      published='2026-12-12T06:00:00Z')

    def country(self):
        top = json.loads(self.bucket.objects['index.json'])
        entry = next(c for c in top['countries'] if c['id'] == 'ukraine')
        return entry, json.loads(self.bucket.objects[entry['index']])

    def section_files(self, sid):
        _, own = self.country()
        section = next(s for s in own['sections'] if s['id'] == sid)
        with zipfile.ZipFile(io.BytesIO(self.bucket.objects[section['key']])) as archive:
            return section, {name: archive.read(name) for name in archive.namelist()}


KYIV_LAYER = [30.345, 50.46, 30.346, 50.461]


class ReviewPublishTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.world = World(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_the_layer_goes_into_the_section_it_reaches_and_only_that_one_is_sent(self):
        w = self.world
        result = w.run(w.build([w.layer('kyiv-heights', 'r1', KYIV_LAYER)]))
        self.assertTrue(result['changed'])
        self.assertEqual(len(result['sent']), 1)
        section, files = w.section_files('r-kyiv')
        self.assertEqual(section['edits'], ['kyiv-heights'])
        self.assertIn('earthng/edits/kyiv-heights/edits.json', files)
        self.assertEqual(json.loads(files['earthng/countries/ukraine/sections/r-kyiv/shared-edits.json']),
                         [{'name': 'kyiv-heights', 'revision': 'r1', 'slug': 'kyiv-heights', 'zipSha256': sha(w.zips[('kyiv-heights', 'r1')])}])
        self.assertEqual(files['earthng/countries/ukraine/sections/r-kyiv/regions/r-kyiv/cells.bin'][-6:], b'r-kyiv', 'cells unchanged')
        lviv, _ = w.section_files('r-lviv')
        self.assertEqual(lviv, w.original['r-lviv'], 'the other section keeps its key')
        self.assertEqual(section['sha256'], pack_sections.sha256(_write(self.temp.name, w.bucket.objects[section['key']])))
        entry, own = w.country()
        self.assertEqual(entry['index'], result['index'])
        self.assertEqual(own['whole'], {'key': 'packs/ukraine/abc/earthng_ukraine.zip'})
        self.assertEqual(w.bucket.writes[-1], 'index.json', 'index.json is written last')
        self.assertEqual([r[0] for r in w.reports], ['running', 'published'])
        self.assertEqual(w.reports[-1][1], {'index': result['index']})

    def test_running_the_same_build_again_sends_nothing(self):
        w = self.world
        build = w.build([w.layer('kyiv-heights', 'r1', KYIV_LAYER)])
        first = w.run(build)
        writes = len(w.bucket.writes)
        again = w.run(build)
        self.assertFalse(again['changed'])
        self.assertEqual((again['sent'], again['index']), ([], first['index']))
        self.assertEqual(len(w.bucket.writes), writes)

    def test_withdrawal_gives_back_the_section_exactly_as_it_was_built(self):
        w = self.world
        w.run(w.build([w.layer('kyiv-heights', 'r1', KYIV_LAYER)]))
        w.run(w.build([], generation=2))
        section, files = w.section_files('r-kyiv')
        self.assertEqual(section, w.original['r-kyiv'])
        self.assertNotIn('earthng/edits/kyiv-heights/edits.json', files)

    def test_a_whole_map_rule_goes_into_every_reached_section(self):
        w = self.world
        w.run(w.build([w.layer('everywhere', 'g1', None, True), w.layer('kyiv-heights', 'r1', KYIV_LAYER)], ('r-kyiv', 'r-lviv')))
        self.assertEqual(w.section_files('r-kyiv')[0]['edits'], ['everywhere', 'kyiv-heights'])
        self.assertEqual(w.section_files('r-lviv')[0]['edits'], ['everywhere'])

    def test_after_a_full_build_the_layers_go_back_into_every_section_they_reach(self):
        w = self.world
        build = w.build([w.layer('everywhere', 'g1', None, True), w.layer('kyiv-heights', 'r1', KYIV_LAYER)], sections=())
        build['reapply'] = True
        result = w.run(build)
        self.assertEqual(len(result['sent']), 2)
        self.assertEqual(w.section_files('r-kyiv')[0]['edits'], ['everywhere', 'kyiv-heights'])
        self.assertEqual(w.section_files('r-lviv')[0]['edits'], ['everywhere'])

    def test_the_margin_reaches_a_section_59_m_away_but_not_61(self):
        w = self.world
        metres = lambda m: m / (111_320 * __import__('math').cos(__import__('math').radians(51.0)))
        near = [KYIV[0] - metres(59) - 0.0001, 50.5, KYIV[0] - metres(59), 50.5001]
        far = [KYIV[0] - metres(61) - 0.0001, 50.5, KYIV[0] - metres(61), 50.5001]
        self.assertEqual(len(review_publish.layers_for(KYIV, [{'bounds': near}])), 1)
        self.assertEqual(len(review_publish.layers_for(KYIV, [{'bounds': far}])), 0)

    def test_a_layer_zip_that_does_not_match_or_carries_other_files_publishes_nothing(self):
        w = self.world
        cases = {
            'sha256': (layer_zip('kyiv-heights', 2), 'f' * 64),
            'holds 2 files': (layer_zip('kyiv-heights', extra='earthng/countries/ukraine/manifest.json'), None),
            'not earthng/edits': (layer_zip('kyiv-heights', path='lua/ge/extensions/evil.lua'), None),
            'not earthng/edits/<name>': (layer_zip('kyiv-heights', path='earthng/edits/../../x/edits.json'), None),
        }
        for why, (data, expected) in cases.items():
            with self.subTest(why):
                w.zips[('kyiv-heights', 'r1')] = data
                layer = w.layer('kyiv-heights', 'r1', KYIV_LAYER)
                if expected:
                    layer['zipSha256'] = expected
                w.bucket.writes.clear()
                w.reports.clear()
                with self.assertRaises(review_publish.BuildError):
                    w.run(w.build([layer]))
                self.assertEqual(w.bucket.writes, [])
                self.assertEqual(w.reports[-1][0], 'failed')

    def test_a_section_that_does_not_match_its_index_is_not_touched(self):
        w = self.world
        key = w.original['r-kyiv']['key']
        w.bucket.objects[key] = w.bucket.objects[key][:-1] + b'x'
        with self.assertRaisesRegex(review_publish.BuildError, 'does not match its index'):
            w.run(w.build([w.layer('kyiv-heights', 'r1', KYIV_LAYER)]))
        self.assertEqual(w.bucket.writes, [])

    def test_a_country_published_again_meanwhile_wins(self):
        w = self.world
        fetch = w.bucket.fetch
        calls = {'n': 0}

        def racing(key):
            if key == 'index.json':
                calls['n'] += 1
                if calls['n'] == 2:   # a full rebuild lands while this build uploads
                    top = json.loads(fetch('index.json'))
                    top['countries'][0]['index'] = 'packs/ukraine/index.ffffffffffffffff.json'
                    return cloud_publish.encode(top)
            return fetch(key)
        w.bucket.fetch = racing
        with self.assertRaisesRegex(review_publish.BuildError, 'published again meanwhile'):
            w.run(w.build([w.layer('kyiv-heights', 'r1', KYIV_LAYER)]))
        self.assertNotIn('index.json', w.bucket.writes)
        self.assertEqual(w.reports[-1][0], 'failed')

    def test_a_layer_name_the_section_already_uses_is_refused(self):
        w = self.world
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / 'a.zip', Path(folder) / 'b.zip'
            section_zip(source, 'r-kyiv')
            with zipfile.ZipFile(source, 'a') as archive:
                archive.writestr('earthng/edits/kyiv-heights/edits.json', '{}')
            entry = review_publish.layer_entry(w.zips[('kyiv-heights', 'r1')], sha(w.zips[('kyiv-heights', 'r1')]))
            with self.assertRaisesRegex(review_publish.BuildError, 'of its own'):
                review_publish.rebake(source, target, [{'slug': 'kyiv-heights', 'revision': 'r1', 'zipSha256': '0' * 64, 'entry': entry}])
            self.assertFalse(target.exists())

    def test_reach_stays_on_the_map_at_the_poles_and_across_180(self):
        for bounds in ([179.9999, 10, 179.99995, 10.001], [-180, -89.9999, -179.9, -89.99], [10, 89.9999, 10.001, 90]):
            for box in review_publish.reach(bounds, False):
                self.assertTrue(-180 <= box[0] <= box[2] <= 180 and -90 <= box[1] <= box[3] <= 90, (bounds, box))
        self.assertEqual(len(review_publish.reach([179.9999, 10, 179.99995, 10.001], False)), 2)


def _write(folder, data):
    path = Path(folder) / 'check.zip'
    path.write_bytes(data)
    return path


if __name__ == '__main__':
    unittest.main()
