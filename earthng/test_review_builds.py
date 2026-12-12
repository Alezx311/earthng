import tempfile
import unittest
from pathlib import Path

import cloud_queue
import review_builds


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        self.now += 1
        return self.now


def build(pack, generation, fp, status='pending', layers=1):
    return {'id': generation, 'pack': pack, 'generation': generation, 'fingerprint': fp * 64, 'status': status,
            'window_id': 'w' * 16, 'sections': ['r-e0300-n500'],
            'layers': [{'slug': f'l{i}', 'revision': 'a' * 12, 'zipSha256': 'b' * 64} for i in range(layers)]}


class Pull(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.queue = cloud_queue.Queue(Path(self.temp.name) / 'queue', Clock())
        self.quiet = lambda line: None

    def test_one_job_per_fingerprint_in_any_state(self):
        added, _ = review_builds.pull(self.queue, [build('ukraine', 1, 'a')], self.quiet)
        self.assertEqual(len(added), 1)
        job = self.queue.jobs('pending')[0]
        self.assertEqual((job['kind'], job['place'], job.get('web_request')), ('pack', 'ukraine', None))
        self.assertEqual(job['review_build']['fingerprint'], 'a' * 64)
        self.assertEqual(review_builds.pull(self.queue, [build('ukraine', 1, 'a')], self.quiet), ([], []))
        taken = self.queue.take()
        self.queue.finish(taken, True)
        self.assertEqual(review_builds.pull(self.queue, [build('ukraine', 1, 'a')], self.quiet), ([], []), 'done is done')

    def test_a_newer_generation_replaces_unstarted_work_and_waits_for_running(self):
        review_builds.pull(self.queue, [build('monaco', 1, 'a')], self.quiet)
        added, cancelled = review_builds.pull(self.queue, [build('monaco', 2, 'b')], self.quiet)
        self.assertEqual((len(added), len(cancelled)), (1, 1))
        self.assertEqual([j['review_build']['generation'] for j in self.queue.jobs('pending')], [2])
        self.assertEqual(self.queue.jobs('failed')[0]['error'], 'cancelled')
        running = self.queue.take()
        added, cancelled = review_builds.pull(self.queue, [build('monaco', 3, 'c')], self.quiet)
        self.assertEqual((len(added), cancelled), (1, []))
        self.assertEqual([j['name'] for j in self.queue.jobs('running')], [running['name']])

    def test_an_older_generation_never_follows_a_newer_one(self):
        review_builds.pull(self.queue, [build('austria', 4, 'd')], self.quiet)
        added, _ = review_builds.pull(self.queue, [build('austria', 3, 'c')], self.quiet)
        self.assertEqual(added, [])

    def test_two_packs_two_jobs_and_other_jobs_untouched(self):
        mine = self.queue.add('pack', place='ukraine', web_request=True)
        added, cancelled = review_builds.pull(self.queue, [build('liechtenstein', 1, 'e'), build('switzerland', 1, 'f')], self.quiet)
        self.assertEqual((len(added), cancelled), (2, []))
        names = [j['name'] for j in self.queue.jobs('pending')]
        self.assertEqual(len(names), 3)
        self.assertIn(mine['name'], names, 'a player\'s request stays in the queue, untouched')
        taken = [self.queue.take()['place'] for _ in range(3)]
        self.assertEqual(taken, ['liechtenstein', 'switzerland', 'ukraine'],
                         'the rebuilds take minutes and go first; the request follows them')

    def test_rows_that_are_not_pending_rebuilds_are_ignored(self):
        rows = [build('ukraine', 1, 'a', status='superseded'), build('ukraine', 2, 'b', status='running'),
                dict(build('ukraine', 3, 'c'), fingerprint='nope'), dict(build('ukraine', 4, 'd'), pack='../etc'),
                dict(build('ukraine', 5, 'e'), generation=0), 'junk', None]
        self.assertEqual(review_builds.pull(self.queue, rows, self.quiet), ([], []))


if __name__ == '__main__':
    unittest.main()

    def test_a_job_keeps_each_layers_bounds_and_drops_bad_ones(self):
        row = build('ukraine', 1, 'c', layers=3)
        row['layers'][0].update(bounds=[30.3, 50.4, 30.4, 50.5])
        row['layers'][1].update(bounds=[30.3, 95, 30.4, 96], **{'global': 'yes'})
        row['layers'][2].update(bounds=None, **{'global': True})
        review_builds.pull(self.queue, [row], self.quiet)
        layers = self.queue.jobs('pending')[0]['review_build']['layers']
        self.assertEqual([(l['bounds'], l['global']) for l in layers],
                         [([30.3, 50.4, 30.4, 50.5], False), (None, False), (None, True)])


class Order(unittest.TestCase):
    def test_a_review_job_goes_ahead_of_the_country_builds_that_wait(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        queue = cloud_queue.Queue(Path(temp.name) / 'queue', Clock())
        queue.add('pack', place='us-texas')
        queue.add('pack', place='norway')
        review_builds.pull(queue, [build('ukraine', 1, 'f')], lambda line: None)
        taken = queue.take()
        self.assertEqual((taken['place'], taken.get('why')), ('ukraine', 'edits'))


class Wired(unittest.TestCase):
    """cloud_queue sends a review job to review_publish with the hub's fleet key, never to a build."""

    def test_a_review_job_reports_to_the_hub_and_builds_nothing(self):
        from unittest import mock
        import hub_client
        import review_publish
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        queue = cloud_queue.Queue(Path(temp.name) / 'queue', Clock())
        review_builds.pull(queue, [build('ukraine', 1, 'd')], lambda line: None)
        job = queue.take()
        reports = []
        def publish(store, row, work, layer_zip, report, emit):
            report('running')
            report('published', index='packs/ukraine/index.0123456789abcdef.json')
            return {'index': 'packs/ukraine/index.0123456789abcdef.json', 'sent': ['a'], 'kept': [], 'changed': True}
        with mock.patch.object(cloud_queue, 'ROOT', Path(temp.name)), \
                mock.patch('cloud.store', return_value=object()), \
                mock.patch('cloud.resources', return_value={'buckets': [{'name': 'earthng-packs'}]}), \
                mock.patch.object(hub_client, 'fleet_key', return_value='k'), \
                mock.patch.object(hub_client, 'report_build', side_effect=lambda b, status, key, **extra: reports.append((status, key, extra))), \
                mock.patch.object(review_publish, 'publish', side_effect=publish), \
                mock.patch('cloud_fleet.run', side_effect=AssertionError('a review job must not build')):
            result = cloud_queue.do_pack(job, queue, lambda line: None)
        self.assertEqual(result, {'id': 'ukraine', 'generation': 1, 'sent': 1, 'kept': 0, 'index': 'packs/ukraine/index.0123456789abcdef.json'})
        self.assertEqual([r[:2] for r in reports], [('running', 'k'), ('published', 'k')])

    def test_a_refused_layer_fails_the_job_with_the_reason(self):
        from unittest import mock
        import hub_client
        import review_publish
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        queue = cloud_queue.Queue(Path(temp.name) / 'queue', Clock())
        review_builds.pull(queue, [build('ukraine', 1, 'e')], lambda line: None)
        job = queue.take()
        with mock.patch.object(cloud_queue, 'ROOT', Path(temp.name)), \
                mock.patch('cloud.store', return_value=object()), \
                mock.patch('cloud.resources', return_value={'buckets': [{'name': 'earthng-packs'}]}), \
                mock.patch.object(hub_client, 'fleet_key', return_value='k'), \
                mock.patch.object(review_publish, 'publish', side_effect=review_publish.BuildError('a layer zip holds 2 files')):
            with self.assertRaisesRegex(cloud_queue.JobError, 'holds 2 files'):
                cloud_queue.do_pack(job, queue, lambda line: None)


class Intake(unittest.TestCase):
    """The worker asks the hub for builds every few minutes, only with the fleet key."""

    def setUp(self):
        from unittest import mock
        import hub_client
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.queue = cloud_queue.Queue(Path(temp.name) / 'queue', Clock())
        self.hub_client, self.mock = hub_client, mock
        self.now = [0.0]
        self.calls = []

    def run_intake(self, key='k', rows=None, error=None):
        def fetch(key):
            self.calls.append(key)
            if error:
                raise error
            return rows or []
        keyed = self.mock.patch.object(self.hub_client, 'fleet_key', return_value=key) if key else \
            self.mock.patch.object(self.hub_client, 'fleet_key', side_effect=ValueError('no fleet key'))
        lines = []
        with keyed:
            run = review_builds.intake(self.queue, lines.append, every=300, clock=lambda: self.now[0], fetch=fetch)
            first = run()
            self.now[0] += 10
            second = run()
            self.now[0] += 300
            third = run()
        return first, second, third, lines

    def test_without_the_key_nothing_is_asked(self):
        self.assertEqual(self.run_intake(key=None)[:3], (0, 0, 0))
        self.assertEqual(self.calls, [])

    def test_builds_come_in_once_every_five_minutes_and_only_once(self):
        first, second, third, _ = self.run_intake(rows=[build('ukraine', 1, 'a')])
        self.assertEqual((first, second, third), (1, 0, 0))
        self.assertEqual(len(self.calls), 2, 'asked at 0 s and 310 s, not at 10 s')
        self.assertEqual(len(self.queue.jobs('pending')), 1)

    def test_an_unreachable_hub_is_said_once_and_the_queue_goes_on(self):
        first, second, third, lines = self.run_intake(error=self.hub_client.HubError(502, 'Bad gateway'))
        self.assertEqual((first, second, third), (0, 0, 0))
        self.assertEqual(len(lines), 1)


class Lane(unittest.TestCase):
    """Rebuilds for shared edits run beside a country build, never for the pack being built."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.queue = cloud_queue.Queue(Path(temp.name) / 'queue', Clock())
        self.ran = []

    def doers(self, fail=()):
        def pack(job, queue, emit):
            self.ran.append(job['place'])
            if job['place'] in fail:
                raise cloud_queue.JobError('hub down')
            return {}
        return {'pack': pack}

    def test_the_lane_runs_edits_beside_a_build_but_not_for_the_pack_being_built(self):
        self.queue.add('pack', place='us-texas')
        review_builds.pull(self.queue, [build('ukraine', 1, 'a'), build('monaco', 1, 'b')], lambda line: None)
        cloud_queue.review_lane(self.queue, self.doers(), say=lambda line: None)(lambda: 'ukraine')
        self.assertEqual(self.ran, ['monaco'])
        waiting = sorted(j['place'] for j in self.queue.jobs('pending'))
        self.assertEqual(waiting, ['ukraine', 'us-texas'], 'the country build and the busy pack wait')
        cloud_queue.review_lane(self.queue, self.doers(), say=lambda line: None)(lambda: None)
        self.assertEqual(self.ran, ['monaco', 'ukraine'])

    def test_a_failed_rebuild_is_tried_once_per_look(self):
        review_builds.pull(self.queue, [build('monaco', 1, 'c')], lambda line: None)
        lane = cloud_queue.review_lane(self.queue, self.doers(fail=('monaco',)), say=lambda line: None)
        lane(lambda: None)
        self.assertEqual(self.ran, ['monaco'])
        lane(lambda: None)
        self.assertEqual(self.ran, ['monaco', 'monaco'])

    def test_the_worker_leaves_rebuilds_to_the_lane(self):
        review_builds.pull(self.queue, [build('monaco', 1, 'd')], lambda line: None)
        self.queue.add('pack', place='us-texas')
        cloud_queue.work(self.queue, once=True, doers=self.doers(), say=lambda line: None, lane=lambda busy: None)
        self.assertEqual(self.ran, ['us-texas'])
        self.assertEqual([j['place'] for j in self.queue.jobs('pending')], ['monaco'])


class Reapply(unittest.TestCase):
    """After a full build, the shared layers go back into every section of the pack."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.queue = cloud_queue.Queue(Path(temp.name) / 'queue', Clock())

    def rows(self):
        old = dict(build('ukraine', 1, 'a', status='published', layers=1))
        new = dict(build('ukraine', 2, 'b', status='published', layers=2))
        gone = dict(build('ukraine', 3, 'c', status='superseded', layers=5))
        other = dict(build('monaco', 1, 'd', status='published'))
        return [old, new, gone, other]

    def test_the_newest_live_set_of_layers_goes_into_every_section(self):
        job = review_builds.reapply(self.queue, 'ukraine', self.rows(), lambda line: None)
        review = job['review_build']
        self.assertEqual((review['generation'], len(review['layers']), review['sections'], review['reapply']), (2, 2, [], True))
        self.assertEqual(self.queue.take()['name'], job['name'], 'ahead of what waits')

    def test_once_per_pack_and_nothing_without_shared_edits(self):
        self.assertIsNotNone(review_builds.reapply(self.queue, 'ukraine', self.rows(), lambda line: None))
        self.assertIsNone(review_builds.reapply(self.queue, 'ukraine', self.rows(), lambda line: None))
        self.assertIsNone(review_builds.reapply(self.queue, 'poland', self.rows(), lambda line: None))

    def test_a_reapply_job_hides_no_build_of_the_hub_and_is_never_cancelled(self):
        review_builds.reapply(self.queue, 'ukraine', [build('ukraine', 1, 'e', status='pending')], lambda line: None)
        added, cancelled = review_builds.pull(self.queue, [build('ukraine', 1, 'e'), build('ukraine', 2, 'f')], lambda line: None)
        self.assertEqual((len(added), cancelled[:0]), (2, []), 'the hub\'s own build still gets its job')
        self.assertTrue(any(j['review_build'].get('reapply') for j in self.queue.jobs('pending')))

    def test_a_full_build_queues_the_edits_back_only_on_a_build_server(self):
        from unittest import mock
        import hub_client
        with mock.patch.object(hub_client, 'fleet_key', side_effect=ValueError('none')):
            self.assertIsNone(cloud_queue.edits_back(self.queue, 'ukraine', lambda line: None))
        with mock.patch.object(hub_client, 'fleet_key', return_value='k'), \
                mock.patch.object(hub_client, 'builds', return_value=self.rows()):
            self.assertIsNotNone(cloud_queue.edits_back(self.queue, 'ukraine', lambda line: None))
        lines = []
        with mock.patch.object(hub_client, 'fleet_key', return_value='k'), \
                mock.patch.object(hub_client, 'builds', side_effect=hub_client.HubError(502, 'down')):
            self.assertIsNone(cloud_queue.edits_back(self.queue, 'poland', lines.append))
        self.assertEqual(len(lines), 1)

