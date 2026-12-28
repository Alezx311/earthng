"""The fleet: what a run builds, in what order, and what a failure leaves behind."""
import json
import tempfile
import unittest
from pathlib import Path

import cloud_fleet

FLEET = {'schema': 'earthng-fleet-v1', 'revision': 3, 'packs': [
    {'place': 'liechtenstein'},
    {'place': 'us/nevada', 'revision': 1, 'options': {'block': 'north-america', 'local_dem': True}},
    {'place': 'moldova'}]}


def index(**recipes):
    return {'countries': [{'id': ident, 'recipe': recipe} if recipe else {'id': ident}
                          for ident, recipe in recipes.items()]}


class Declared(unittest.TestCase):
    def test_a_recipe_is_the_fleet_revision_with_the_packs_own_and_its_options(self):
        packs = cloud_fleet.wanted(FLEET)
        self.assertEqual([p['id'] for p in packs], ['liechtenstein', 'us-nevada', 'moldova'])
        self.assertEqual(packs[0]['recipe'], {'revision': 3, 'options': {}})
        self.assertEqual(packs[1]['recipe'], {'revision': 4, 'options': {'block': 'north-america', 'local_dem': True}})

    def test_an_unknown_option_and_a_pack_twice_are_refused(self):
        with self.assertRaises(ValueError):
            cloud_fleet.wanted({'revision': 1, 'packs': [{'place': 'moldova', 'options': {'colour': 'red'}}]})
        with self.assertRaises(ValueError):
            cloud_fleet.wanted({'revision': 1, 'packs': [{'place': 'moldova'}, {'place': 'moldova'}]})

    def test_the_repository_fleet_reads_and_names_each_pack_once(self):
        packs = cloud_fleet.wanted(cloud_fleet.load())
        self.assertIn('ukraine', [p['id'] for p in packs])
        self.assertIn('us-california', [p['id'] for p in packs])

    def test_great_britain_is_kept_in_small_packs_not_whole(self):
        ids = {p['id'] for p in cloud_fleet.wanted(cloud_fleet.load())}
        self.assertLessEqual({'scotland', 'wales', 'greater-london', 'kent', 'ireland-and-northern-ireland'}, ids)
        self.assertFalse(ids & {'great-britain', 'britain-and-ireland', 'united-kingdom', 'england'})


class Plan(unittest.TestCase):
    def rows(self, published):
        return {row['id']: row for row in cloud_fleet.plan(FLEET, published)}

    def test_missing_stale_current_and_undeclared(self):
        rows = self.rows(index(**{'liechtenstein': {'revision': 3, 'options': {}, 'built': '2026-12-09'},
                                  'us-nevada': {'revision': 3, 'options': {'block': 'north-america', 'local_dem': True}},
                                  'ontario': None}))
        self.assertEqual({k: v['state'] for k, v in rows.items()},
                         {'liechtenstein': 'current', 'us-nevada': 'stale', 'moldova': 'missing', 'ontario': 'undeclared'})
        self.assertEqual(rows['us-nevada']['why'], 'revision 3 -> 4')

    def test_changed_options_and_a_publication_without_a_recipe_are_stale(self):
        rows = self.rows(index(**{'us-nevada': {'revision': 4, 'options': {'block': 'western'}}, 'moldova': None}))
        self.assertEqual((rows['us-nevada']['state'], rows['us-nevada']['why']), ('stale', 'options changed'))
        self.assertEqual((rows['moldova']['state'], rows['moldova']['why']), ('stale', 'published without a recipe'))

    def test_an_empty_server_wants_everything(self):
        self.assertEqual({r['state'] for r in cloud_fleet.plan(FLEET, None)}, {'missing'})

    def test_a_raised_revision_makes_every_pack_stale(self):
        published = index(**{p['id']: p['recipe'] for p in cloud_fleet.wanted(FLEET)})
        self.assertEqual({r['state'] for r in cloud_fleet.plan(FLEET, published)}, {'current'})
        self.assertEqual({r['state'] for r in cloud_fleet.plan(dict(FLEET, revision=4), published)}, {'stale'})


class Chosen(unittest.TestCase):
    def setUp(self):
        self.rows = cloud_fleet.plan(FLEET, index(**{'liechtenstein': {'revision': 3, 'options': {}}, 'ontario': None}))

    def test_a_run_takes_what_is_not_current_and_never_the_undeclared(self):
        self.assertEqual([r['id'] for r in cloud_fleet.chosen(self.rows)], ['us-nevada', 'moldova'])

    def test_force_takes_the_current_too(self):
        self.assertEqual([r['id'] for r in cloud_fleet.chosen(self.rows, force=True)],
                         ['liechtenstein', 'us-nevada', 'moldova'])

    def test_only_narrows_by_id_or_place_and_refuses_a_stranger(self):
        self.assertEqual([r['id'] for r in cloud_fleet.chosen(self.rows, ['us/nevada'])], ['us-nevada'])
        self.assertEqual(cloud_fleet.chosen(self.rows, ['liechtenstein']), [])
        self.assertEqual([r['id'] for r in cloud_fleet.chosen(self.rows, ['liechtenstein'], force=True)], ['liechtenstein'])
        with self.assertRaises(ValueError):
            cloud_fleet.chosen(self.rows, ['ontario'])


class Build(unittest.TestCase):
    def test_the_command_carries_the_place_the_staging_folder_and_the_options(self):
        item = cloud_fleet.wanted(FLEET)[1]
        command = cloud_fleet.build_command(item, Path('stage'), 'python')
        self.assertEqual(command[:2] + command[2:7], ['python', command[1], 'build', '--place', 'us/nevada', '--mods', 'stage'])
        self.assertTrue(command[1].endswith('country_fetch.py'))
        self.assertEqual(command[7:], ['--block', 'north-america', '--local-dem'])

    def test_a_build_that_ends_badly_says_so_with_the_end_of_its_log(self):
        def failing(command, cwd, stdout, stderr, env):
            stdout.write('cutting\nout of memory\n')
            return 3
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(RuntimeError) as raised:
                cloud_fleet.build(cloud_fleet.wanted(FLEET)[0], Path(folder), run=failing)
        self.assertIn('ended with 3', str(raised.exception))
        self.assertIn('out of memory', str(raised.exception))


class Run(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.folder = Path(self.work.name)
        self.rows = cloud_fleet.chosen(cloud_fleet.plan(FLEET, None))
        self.built, self.published = [], []

    def tearDown(self):
        self.work.cleanup()

    def builder(self, item, work, fresh, emit):
        self.built.append((item['id'], fresh))
        if item['id'] == 'us-nevada':
            raise RuntimeError('the build ended with 1')
        pack = work / 'staging' / 'mods' / f'earthng_{item["id"]}.zip'
        pack.parent.mkdir(parents=True, exist_ok=True)
        pack.write_bytes(b'PK')
        return pack

    def publisher(self, api, bucket, pack, work, recipe=None, emit=print):
        self.published.append((Path(pack).name, recipe, Path(pack).is_file()))
        work.mkdir(parents=True, exist_ok=True)
        return {'sent': ['a', 'b'], 'kept': [], 'bytes': 5_000_000, 'stale': [], 'index': 'packs/x/index.json'}

    def run_fleet(self, **more):
        return cloud_fleet.run(None, 'packs', self.rows, self.folder, emit=lambda *_: None, builder=self.builder,
                               publisher=self.publisher, **more)

    def test_one_at_a_time_in_order_and_a_failure_does_not_stop_the_rest(self):
        results = self.run_fleet()
        self.assertEqual([b[0] for b in self.built], ['liechtenstein', 'us-nevada', 'moldova'])
        self.assertEqual([r['ok'] for r in results], [True, False, True])
        self.assertIn('ended with 1', results[1]['error'])
        self.assertEqual([p[0] for p in self.published], ['earthng_liechtenstein.zip', 'earthng_moldova.zip'])
        lines = (self.folder / 'log.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual([json.loads(line)['id'] for line in lines], ['liechtenstein', 'us-nevada', 'moldova'])

    def test_the_publication_records_the_recipe_and_the_day_it_was_built(self):
        self.run_fleet()
        recipe = self.published[0][1]
        self.assertEqual((recipe['revision'], recipe['options']), (3, {}))
        self.assertRegex(recipe['built'], r'^\d{4}-\d\d-\d\d$')

    def test_the_recipe_names_the_version_of_earthng_that_built_the_pack(self):
        self.run_fleet()
        self.assertEqual(self.published[0][1]['earthng'], cloud_fleet.version())
        self.assertRegex(cloud_fleet.version(), r'^\d+\.\d+\.\d+$')

    def test_the_built_zip_and_the_cut_are_removed_unless_kept(self):
        self.run_fleet()
        self.assertFalse((self.folder / 'staging' / 'mods' / 'earthng_moldova.zip').exists())
        self.assertFalse((self.folder / 'cut' / 'moldova').exists())
        self.run_fleet(keep=True)
        self.assertTrue((self.folder / 'staging' / 'mods' / 'earthng_moldova.zip').exists())

    def test_a_ready_zip_is_published_without_a_build_and_left_where_it_was(self):
        ready = self.folder / 'ready'
        ready.mkdir()
        (ready / 'earthng_moldova.zip').write_bytes(b'PK')
        self.run_fleet(source=ready)
        self.assertEqual([b[0] for b in self.built], ['liechtenstein', 'us-nevada'])
        self.assertIn('earthng_moldova.zip', [p[0] for p in self.published])
        self.assertTrue((ready / 'earthng_moldova.zip').exists())

    def test_fresh_reaches_the_builder(self):
        self.run_fleet(fresh=True)
        self.assertEqual({b[1] for b in self.built}, {True})


class Demand(unittest.TestCase):
    def test_the_most_downloaded_go_first_and_the_rest_keep_the_fleets_order(self):
        rows = cloud_fleet.plan(FLEET, None)
        ids = [row['id'] for row in rows]
        first = cloud_fleet.by_demand(rows, {ids[2]: 40, ids[1]: 7, 'not-in-the-fleet': 900})
        self.assertEqual([row['id'] for row in first], [ids[2], ids[1], ids[0]] + ids[3:])
        self.assertEqual(cloud_fleet.by_demand(rows, {}), rows)

    def test_the_file_is_read_back_and_a_missing_one_is_no_demand(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'demand.json'
            self.assertEqual(cloud_fleet.demand(path), {})
            cloud_fleet.write_demand({'malta': 3, 'ukraine': 120, 'monaco': 0}, 'a test', 30, path, now=1_800_000_000)
            self.assertEqual(cloud_fleet.demand(path), {'ukraine': 120, 'malta': 3})
            doc = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual((doc['schema'], doc['days'], list(doc['downloads'])[0]), ('earthng-demand-v1', 30, 'ukraine'))

    def test_downloads_are_bytes_served_over_size_so_a_download_in_parts_counts_once(self):
        index = {'countries': [
            {'id': 'malta', 'size': 1000, 'whole': {'key': 'packs/malta/ab/earthng_malta.zip', 'size': 800}},
            {'id': 'monaco', 'size': 50, 'whole': {'key': 'packs/monaco/cd/earthng_monaco.zip', 'size': 40}},
            {'id': 'ontario', 'size': 400}]}
        got = cloud_fleet.downloads(index, {
            'packs/malta/ab/earthng_malta.zip': 2400, 'packs/malta/s1/a.zip': 300, 'packs/malta/s2/b.zip': 200,
            'packs/malta/index.123.json': 99999, 'packs/ontario/s/x.zip': 100, 'index.json': 5, None: 7})
        self.assertEqual(got, {'malta': 3.5, 'ontario': .2})

    def test_the_store_is_asked_a_few_days_at_a_time_and_only_whole_answers_count(self):
        import datetime
        asked = []

        class Api:
            account = 'acc'

            def call(self, method, path, body=None, whole=False):
                asked.append((body['variables']['s'], body['variables']['e']))
                rows = [{'sum': {'responseBytes': 10}, 'dimensions': {'objectName': 'packs/a/x.zip', 'responseStatusCode': 206}},
                        {'sum': {'responseBytes': 99}, 'dimensions': {'objectName': 'packs/a/x.zip', 'responseStatusCode': 404}}]
                return {'data': {'viewer': {'accounts': [{'rows': rows}]}}}
        got = cloud_fleet.served(Api(), 'packs', 7, today=datetime.date(2026, 12, 21))
        self.assertEqual(asked, [('2026-12-15', '2026-12-17'), ('2026-12-18', '2026-12-20'), ('2026-12-21', '2026-12-21')])
        self.assertEqual(got, {'packs/a/x.zip': 30})

    def test_the_repository_file_names_only_whole_numbers(self):
        for ident, count in cloud_fleet.demand().items():
            self.assertIsInstance(ident, str)
            self.assertGreater(count, 0)


class Generations(unittest.TestCase):
    def test_the_site_is_told_the_revision_and_what_each_build_brought(self):
        fleet = dict(FLEET, builds={'2': {'earthng': '1.4.0', 'since': '2026-12-21', 'brings': ['pools'], 'note': 'x'},
                                    '1': {'earthng': '1.2.0'}})
        told = cloud_fleet.generations(fleet)
        self.assertEqual(told['revision'], FLEET['revision'])
        self.assertEqual(list(told['builds']), ['1', '2'])
        self.assertEqual(told['builds']['2'], {'earthng': '1.4.0', 'since': '2026-12-21', 'brings': ['pools']})

    def test_the_repository_fleet_has_notes_for_the_revision_it_builds(self):
        fleet = cloud_fleet.load()
        notes = (fleet.get('builds') or {}).get(str(fleet['revision']))
        self.assertTrue(notes and notes.get('earthng') and notes.get('brings'))


if __name__ == '__main__':
    unittest.main()
