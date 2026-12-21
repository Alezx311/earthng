"""Publishing a pack: what is sent, what is kept, and the order the indexes are written in."""
import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path

import cloud
import cloud_publish
from test_pack_sections import EAST, WEST, country_pack


class Bucket:
    """An Api whose calls land in a dict: enough of R2 for listing, put and fetch."""

    def __init__(self):
        self.objects, self.headers, self.puts = {}, {}, []
        self.now, self.written, self.deleted = '2026-12-09T19:00:00Z', {}, []

    def call(self, method, path, body=None, data=None, headers=None, timeout=120, plain=False, whole=False):
        tail = path.split('/objects', 1)[1]
        if method == 'GET' and tail.startswith('?'):
            prefix = urllib.parse.parse_qs(tail[1:]).get('prefix', [''])[0]
            return {'result': [{'key': k, 'size': len(v), 'uploaded': self.written[k]}
                               for k, v in sorted(self.objects.items()) if k.startswith(prefix)],
                    'result_info': {'is_truncated': False}}
        key = urllib.parse.unquote(tail[1:])
        if method == 'PUT':
            self.objects[key] = data if isinstance(data, bytes) else data.read()
            self.headers[key] = headers
            self.written[key] = self.now
            self.puts.append(key)
            return {}
        if method == 'DELETE':
            if key not in self.objects:
                raise cloud.CloudError('no such object', status=404)
            del self.objects[key]
            self.deleted.append(key)
            return {}
        if key not in self.objects:
            raise cloud.CloudError('no such object', status=404)
        return self.objects[key]


class Publish(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.folder = Path(self.work.name)
        self.pack = self.folder / 'earthng_testland.zip'
        country_pack(self.pack)
        self.bucket = Bucket()
        self.quiet = lambda *_: None

    def tearDown(self):
        self.work.cleanup()

    def publish(self, pack=None, when='2026-12-09T20:00:00Z', **more):
        return cloud_publish.publish(self.bucket, 'packs', pack or self.pack, self.folder / 'cut', published=when,
                                     emit=self.quiet, **more)

    def test_sections_then_the_country_then_the_index_last(self):
        done = self.publish()
        self.assertEqual(len(done['sent']), 2)
        self.assertEqual(self.bucket.puts[-1], 'index.json')
        self.assertEqual(self.bucket.puts[-2], done['index'])
        self.assertTrue(all(key.endswith('.zip') for key in self.bucket.puts[:-2]))
        index = json.loads(self.bucket.objects['index.json'])
        self.assertEqual(index['schema'], 'earthng-index-v1')
        entry = index['countries'][0]
        self.assertEqual((entry['id'], entry['sections'], entry['index']), ('testland', 2, done['index']))
        self.assertEqual(entry['bounds'], [10.0, 50.0, 13.0, 51.0])
        country = json.loads(self.bucket.objects[done['index']])
        for section in country['sections']:
            self.assertEqual(len(self.bucket.objects[section['key']]), section['size'])
            self.assertEqual(section['key'], f'packs/testland/{section["sha256"][:16]}/{section["file"]}')
        self.assertEqual(entry['size'], sum(s['size'] for s in country['sections']))

    def test_what_changes_never_is_cached_for_a_year_and_the_index_for_a_minute(self):
        done = self.publish()
        self.assertIn('immutable', self.bucket.headers[done['sent'][0]]['Cache-Control'])
        self.assertIn('immutable', self.bucket.headers[done['index']]['Cache-Control'])
        self.assertEqual(self.bucket.headers['index.json']['Cache-Control'], 'public, max-age=60')
        self.assertEqual(self.bucket.headers[done['sent'][0]]['Content-Type'], 'application/zip')

    def test_the_same_pack_again_sends_no_section(self):
        first = self.publish()
        self.bucket.puts.clear()
        again = self.publish(when='2026-12-10T08:00:00Z')
        self.assertEqual((again['sent'], sorted(again['kept'])), ([], sorted(first['sent'])))
        self.assertEqual(again['bytes'], 0)
        # nothing changed: no index is written, the country keeps its date and nothing goes stale
        self.assertEqual((self.bucket.puts, again['changed'], again['stale']), ([], False, []))
        self.assertEqual(again['index'], first['index'])
        self.assertEqual(json.loads(self.bucket.objects['index.json'])['updated'], '2026-12-09T20:00:00Z')

    def test_a_changed_region_is_sent_alone_and_the_old_one_is_named_stale(self):
        first = self.publish()
        files = country_pack(self.folder / 'unused.zip')
        changed = self.folder / 'changed' / 'earthng_testland.zip'
        changed.parent.mkdir()
        root = 'earthng/countries/testland/'
        country_pack(changed, {f'{root}regions/{EAST}/blocks/0_0.bin': b'a new street' * 300})
        self.assertNotEqual(files[f'{root}regions/{EAST}/blocks/0_0.bin'], b'a new street' * 300)
        again = self.publish(changed, when='2026-12-11T08:00:00Z')
        self.assertEqual(len(again['sent']), 1)
        self.assertIn(EAST, again['sent'][0])
        self.assertEqual(len(again['kept']), 1)
        self.assertIn(WEST, again['kept'][0])
        self.assertEqual(sorted(again['stale']),
                         sorted([first['index'], first['whole']] + [k for k in first['sent'] if EAST in k]))
        self.assertIn(again['stale'][0], self.bucket.objects)   # stale is named, not deleted

    def changed_pack(self):
        changed = self.folder / 'changed' / 'earthng_testland.zip'
        changed.parent.mkdir()
        country_pack(changed, {f'earthng/countries/testland/regions/{EAST}/blocks/0_0.bin': b'a new street' * 300})
        return changed

    def test_an_incomplete_upload_does_not_replace_the_published_country(self):
        from unittest.mock import patch
        self.publish()
        before = self.bucket.objects['index.json']
        with patch.object(cloud, 'listing', return_value={}):
            with self.assertRaisesRegex(ValueError, 'incomplete upload'):
                self.publish(self.changed_pack())
        self.assertEqual(before, self.bucket.objects['index.json'])

    def test_a_prune_deletes_what_the_new_publication_replaced_once_it_is_old_enough(self):
        first = self.publish()
        self.bucket.now = '2026-12-11T07:50:00Z'
        again = self.publish(self.changed_pack(), when='2026-12-11T08:00:00Z')
        at = lambda hour: cloud_publish.age_s('2026-12-11T08:00:00Z', 0) * -1 + hour * 3600
        # two hours after the publication a prune of six hours leaves the old files for the downloads in flight
        self.assertEqual(cloud_publish.prune(self.bucket, 'packs', 6, emit=self.quiet, now=at(2)), {})
        self.assertEqual(self.bucket.deleted, [])
        # a dry run names them and deletes nothing
        dry = cloud_publish.prune(self.bucket, 'packs', 6, dry=True, emit=self.quiet, now=at(7))
        self.assertEqual((dry['testland']['deleted'], self.bucket.deleted), (sorted(again['stale']), []))
        done = cloud_publish.prune(self.bucket, 'packs', 6, emit=self.quiet, now=at(7))
        self.assertEqual(sorted(self.bucket.deleted), sorted(again['stale']))
        self.assertGreater(done['testland']['bytes'], 0)
        # what the index names is all there, and the top index was not touched
        country = json.loads(self.bucket.objects[again['index']])
        for section in country['sections']:
            self.assertIn(section['key'], self.bucket.objects)
        self.assertIn(country['whole']['key'], self.bucket.objects)
        self.assertNotIn(first['index'], self.bucket.objects)
        self.assertEqual(self.bucket.puts[-1], 'index.json')
        self.assertEqual(cloud_publish.prune(self.bucket, 'packs', 6, emit=self.quiet, now=at(8)), {})

    def test_a_prune_leaves_the_files_of_a_publication_that_has_no_index_yet(self):
        self.publish()
        # the next publication's sections are in the bucket, its index is not written yet
        self.bucket.now = '2026-12-12T10:00:00Z'
        self.bucket.call('PUT', '/accounts/{account}/r2/buckets/packs/objects/packs/testland/0123456789abcdef/'
                         'earthng_testland_r-new.zip', data=b'half a publication')
        at = cloud_publish.age_s('2026-12-12T11:00:00Z', 0) * -1
        self.assertEqual(cloud_publish.prune(self.bucket, 'packs', 6, emit=self.quiet, now=at), {})
        self.assertEqual(self.bucket.deleted, [])

    def test_a_prune_touches_nothing_when_the_bucket_lacks_a_file_the_index_names(self):
        self.publish()
        self.bucket.now = '2026-12-11T07:50:00Z'
        again = self.publish(self.changed_pack(), when='2026-12-11T08:00:00Z')
        country = json.loads(self.bucket.objects[again['index']])
        del self.bucket.objects[country['sections'][0]['key']]
        said = []
        at = cloud_publish.age_s('2026-12-12T08:00:00Z', 0) * -1
        self.assertEqual(cloud_publish.prune(self.bucket, 'packs', 6, emit=said.append, now=at), {})
        self.assertEqual(self.bucket.deleted, [])
        self.assertIn('nothing pruned', said[0])

    def test_a_dry_run_sends_nothing(self):
        done = self.publish(dry=True)
        self.assertEqual(len(done['sent']), 2)
        self.assertEqual(self.bucket.objects, {})

    def test_the_country_goes_up_whole_too_and_both_indexes_name_it(self):
        done = self.publish()
        country = json.loads(self.bucket.objects[done['index']])
        whole = country['whole']
        self.assertEqual(done['whole'], whole['key'])
        self.assertEqual(self.bucket.objects[whole['key']], self.pack.read_bytes())
        self.assertEqual((whole['file'], whole['size']), ('earthng_testland.zip', self.pack.stat().st_size))
        self.assertEqual(whole['key'], f'packs/testland/{whole["sha256"][:16]}/earthng_testland.zip')
        self.assertIn('immutable', self.bucket.headers[whole['key']]['Cache-Control'])
        self.assertEqual(json.loads(self.bucket.objects['index.json'])['countries'][0]['whole'], whole)
        self.assertEqual(done['bytes'], whole['size'] + sum(s['size'] for s in country['sections']))
        before = list(self.bucket.puts)
        again = self.publish(when='2026-12-12T00:00:00Z')
        self.assertEqual((self.bucket.puts, again['changed'], again['stale']), (before, False, []))

    def test_sections_alone_when_asked_or_when_only_some_regions_go(self):
        done = self.publish(whole=False)
        self.assertEqual(done['whole'], '')
        self.assertNotIn('whole', json.loads(self.bucket.objects[done['index']]))
        self.assertNotIn('whole', json.loads(self.bucket.objects['index.json'])['countries'][0])
        self.assertEqual(self.publish(only={EAST})['whole'], '')

    def test_a_recount_gives_new_numbers_and_touches_no_file(self):
        first = self.publish()
        country = json.loads(self.bucket.objects[first['index']])
        for section in country['sections']:                 # as an older pack_stats left them
            section['stats'] = {'cells': 1, 'roads': 1}
        old = cloud_publish.index_key('testland', cloud_publish.encode(country))
        self.bucket.objects[old] = cloud_publish.encode(country)
        top = json.loads(self.bucket.objects['index.json'])
        top['countries'][0]['index'] = old
        self.bucket.objects['index.json'] = cloud_publish.encode(top)
        self.bucket.puts.clear()
        # the test pack's blocks are not real ones: the counting itself is pack_stats' own test
        count = lambda path: cloud_publish.pack_stats.rounded(dict(cloud_publish.pack_stats.empty(), roads=7))
        done = cloud_publish.recount(self.bucket, 'packs', self.folder / 'again', emit=self.quiet, count=count,
                                     now='2026-12-10T08:00:00Z')
        self.assertEqual(done, {'testland': 2})
        self.assertEqual([key.rsplit('.', 1)[1] for key in self.bucket.puts], ['json', 'json'])   # no zip sent
        top = json.loads(self.bucket.objects['index.json'])
        entry = top['countries'][0]
        self.assertEqual(top['updated'], '2026-12-10T08:00:00Z')
        self.assertEqual(entry['published'], '2026-12-09T20:00:00Z')
        self.assertEqual((entry['stats']['v'], entry['stats']['roads']), (cloud_publish.pack_stats.VERSION, 14))
        after = json.loads(self.bucket.objects[entry['index']])
        self.assertEqual([s['key'] for s in after['sections']], [s['key'] for s in country['sections']])
        self.assertEqual(after['whole'], country['whole'])
        self.assertTrue(all(s['stats']['v'] == cloud_publish.pack_stats.VERSION for s in after['sections']))
        self.assertEqual(list((self.folder / 'again').iterdir()), [])
        # counted once: a second pass finds nothing to do
        self.bucket.puts.clear()
        self.assertEqual(cloud_publish.recount(self.bucket, 'packs', self.folder / 'again', emit=self.quiet,
                                               count=count), {})
        self.assertEqual(self.bucket.puts, [])

    def test_a_recount_leaves_a_section_that_is_not_the_file_the_index_names(self):
        first = self.publish()
        country = json.loads(self.bucket.objects[first['index']])
        country['sections'][0]['stats'] = {'cells': 1}
        broken = country['sections'][0]['key']
        self.bucket.objects[first['index']] = cloud_publish.encode(country)
        self.bucket.objects[broken] = b'not the zip'
        said = []
        done = cloud_publish.recount(self.bucket, 'packs', self.folder / 'again', emit=said.append)
        self.assertEqual(done, {'testland': 0})
        self.assertTrue(any('left as it is' in line for line in said))
        self.assertEqual(json.loads(self.bucket.objects['index.json'])['countries'][0]['index'], first['index'])

    def test_another_country_keeps_its_place_in_the_index(self):
        self.bucket.objects['index.json'] = json.dumps({'schema': 'earthng-index-v1', 'countries': [
            {'id': 'zanzibar', 'title': 'Zanzibar', 'index': 'packs/zanzibar/index.abc.json'}]}).encode()
        self.publish()
        index = json.loads(self.bucket.objects['index.json'])
        self.assertEqual([c['id'] for c in index['countries']], ['testland', 'zanzibar'])
        self.assertEqual(index['countries'][1]['index'], 'packs/zanzibar/index.abc.json')


if __name__ == '__main__':
    unittest.main()
