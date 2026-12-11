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
        self.assertEqual(names[0], mine['name'], 'a player\'s request keeps its place')
        self.assertEqual(len(names), 3)
        self.assertEqual(self.queue.take()['name'], mine['name'])

    def test_rows_that_are_not_pending_rebuilds_are_ignored(self):
        rows = [build('ukraine', 1, 'a', status='superseded'), build('ukraine', 2, 'b', status='running'),
                dict(build('ukraine', 3, 'c'), fingerprint='nope'), dict(build('ukraine', 4, 'd'), pack='../etc'),
                dict(build('ukraine', 5, 'e'), generation=0), 'junk', None]
        self.assertEqual(review_builds.pull(self.queue, rows, self.quiet), ([], []))


if __name__ == '__main__':
    unittest.main()
