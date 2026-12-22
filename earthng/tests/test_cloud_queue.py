"""The server's queue: the order jobs are taken in, what a failure and a dead worker leave behind."""
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

import cloud_queue


class Clock:
    def __init__(self, now=1_800_000_000):
        self.now = now

    def __call__(self):
        self.now += 1
        return self.now


class Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.queue = cloud_queue.Queue(Path(self.temp.name) / 'queue', Clock())

    def names(self, state):
        return [job['name'] for job in self.queue.jobs(state)]


class Order(Case):
    def test_jobs_are_taken_in_the_order_added_and_a_first_one_goes_ahead(self):
        self.queue.add('pack', place='monaco')
        self.queue.add('pack', place='malta')
        self.queue.add('update', first=True)
        taken = [self.queue.take()['name'].split('-', 3)[3] for _ in range(3)]
        self.assertEqual(taken, ['update', 'pack-monaco', 'pack-malta'])
        self.assertIsNone(self.queue.take())

    def test_two_jobs_added_in_one_second_get_two_names(self):
        queue = cloud_queue.Queue(Path(self.temp.name) / 'same', lambda: 1_800_000_000)
        names = {queue.add('pack', place='monaco')['name'], queue.add('pack', place='monaco')['name'],
                 queue.add('fleet')['name']}
        self.assertEqual(len(names), 3)
        self.assertEqual(len(queue.jobs('pending')), 3)

    def test_a_job_is_named_by_a_part_only_it_has(self):
        self.queue.add('pack', place='us/new-york')
        self.queue.add('pack', place='us/nevada')
        self.assertEqual(self.queue.find('new-york')[1]['place'], 'us/new-york')
        with self.assertRaises(cloud_queue.JobError):
            self.queue.find('pack-us')
        with self.assertRaises(cloud_queue.JobError):
            self.queue.find('berlin')

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(cloud_queue.JobError):
            self.queue.add('dance')


class Outcome(Case):
    def work(self, doers):
        return cloud_queue.work(self.queue, once=True, sleep=lambda _: None, doers=doers, say=lambda _: None)

    def test_a_done_job_keeps_its_result_and_a_failed_one_its_error_and_the_queue_goes_on(self):
        self.queue.add('pack', place='monaco')
        self.queue.add('pack', place='malta')
        self.queue.add('pack', place='andorra')

        def pack(job, queue, emit):
            emit(f'building {job["place"]}')
            if job['place'] == 'malta':
                raise cloud_queue.JobError('the build ended with 1')
            return {'megabytes': 12.5}

        self.work({'pack': pack})
        done, failed = self.queue.jobs('done'), self.queue.jobs('failed')
        self.assertEqual([j['place'] for j in done], ['monaco', 'andorra'])
        self.assertEqual(done[0]['result'], {'megabytes': 12.5})
        self.assertEqual([(j['place'], j['error'], j['ok']) for j in failed], [('malta', 'the build ended with 1', False)])
        self.assertEqual(self.names('pending') + self.names('running'), [])
        log = self.queue.log_path(failed[0]['name']).read_text(encoding='utf-8')
        self.assertIn('building malta', log)
        self.assertIn('FAILED: the build ended with 1', log)

    def test_an_error_nobody_expected_is_a_failed_job_too(self):
        self.queue.add('command', argv=['x'])

        def command(job, queue, emit):
            raise KeyError('place')

        self.work({'command': command})
        self.assertEqual(self.queue.jobs('failed')[0]['error'], "KeyError: 'place'")

    def test_the_worker_ends_after_an_update_and_leaves_the_rest_waiting(self):
        self.queue.add('update')
        self.queue.add('pack', place='monaco')
        ran = []
        self.work({'update': lambda job, queue, emit: {'restart': True},
                   'pack': lambda job, queue, emit: ran.append(job['place'])})
        self.assertEqual(ran, [])
        self.assertEqual(len(self.names('pending')), 1)

    def test_retry_puts_a_failed_job_back_clean(self):
        self.queue.add('pack', place='malta')

        def fail(job, queue, emit):
            raise cloud_queue.JobError('no')

        self.work({'pack': fail})
        back = self.queue.retry('malta')
        self.assertEqual(len(back), 1)
        job = self.queue.jobs('pending')[0]
        self.assertNotIn('error', job)
        self.assertEqual(job['attempts'], 0)

    def test_a_failed_pack_goes_to_the_end_of_the_queue_with_its_retry_counted(self):
        self.queue.add('pack', place='iceland', first=True)
        self.queue.add('pack', place='malta')
        self.queue.add('pack', place='andorra')
        order, said = [], []

        def pack(job, queue, emit):
            order.append((job['place'], job.get('retries', 0)))
            if job['place'] == 'iceland' and not job.get('retries'):
                self.assertEqual([j['place'] for j in queue.jobs('pending')], ['malta', 'andorra'])
                raise OSError('Connection reset by peer')
            return {}

        cloud_queue.work(self.queue, once=True, sleep=lambda _: None, doers={'pack': pack}, say=said.append)
        self.assertEqual(order, [('iceland', 0), ('malta', 0), ('andorra', 0), ('iceland', 1)])
        done = {job['place']: job for job in self.queue.jobs('done')}
        self.assertEqual(sorted(done), ['andorra', 'iceland', 'malta'])
        self.assertEqual(done['iceland']['retries'], 1)
        self.assertEqual([f['error'] for f in done['iceland']['failures']], ['OSError: Connection reset by peer'])
        self.assertEqual(self.names('failed'), [])
        self.assertFalse((self.queue.folder / 'dropped.log').exists())
        log = self.queue.log_path(done['iceland']['name']).read_text(encoding='utf-8')
        self.assertIn('back at the end of the queue: retry 1 of 2', log)
        self.assertIn(', retry 1 of 2', log)
        self.assertTrue(any('retry 1 of 2 from the end of the queue' in line for line in said))

    def test_a_pack_that_fails_after_two_retries_is_dropped_with_a_line_in_the_log(self):
        self.queue.add('pack', place='iceland')
        self.queue.add('pack', place='malta')
        tries, said = [], []

        def pack(job, queue, emit):
            tries.append(job['place'])
            if job['place'] == 'iceland':
                raise cloud_queue.JobError(f'the download broke, try {len(tries)}')
            return {}

        cloud_queue.work(self.queue, once=True, sleep=lambda _: None, doers={'pack': pack}, say=said.append)
        self.assertEqual(tries, ['iceland', 'malta', 'iceland', 'iceland'])
        self.assertEqual(self.names('pending') + self.names('running'), [])
        failed = self.queue.jobs('failed')
        self.assertEqual([(j['place'], j['retries'], j['dropped'], len(j['failures'])) for j in failed], [('iceland', 2, True, 2)])
        self.assertEqual(failed[0]['error'], 'the download broke, try 4')
        lines = self.queue.dropped()
        self.assertEqual(len(lines), 1)
        self.assertIn('iceland', lines[0])
        self.assertIn(failed[0]['name'], lines[0])
        self.assertIn('failed 3 times, the last one: the download broke, try 4', lines[0])
        self.assertIn('dropped from the queue: it failed 3 times', self.queue.log_path(failed[0]['name']).read_text(encoding='utf-8'))
        self.assertTrue(any('DROPPED after 2 retries' in line for line in said))
        self.assertIn('(dropped)', cloud_queue.describe(cloud_queue.status(self.queue)))

    def test_a_refused_pack_and_a_job_of_another_kind_are_not_tried_again(self):
        self.queue.add('pack', place='monaco')
        self.queue.add('command', argv=['x'])
        tries = []

        def pack(job, queue, emit):
            tries.append('pack')
            raise cloud_queue.Refused('the requested extract is no longer available')

        def command(job, queue, emit):
            tries.append('command')
            raise cloud_queue.JobError('x ended with 1')

        self.work({'pack': pack, 'command': command})
        self.assertEqual(tries, ['pack', 'command'])
        self.assertEqual(len(self.names('failed')), 2)
        self.assertFalse(any(job.get('dropped') for job in self.queue.jobs('failed')))
        self.assertEqual(self.queue.dropped(), [])

    def test_a_retry_by_hand_goes_to_the_end_with_its_counts_at_zero_or_ahead_of_all(self):
        self.queue.add('pack', place='iceland')

        def fail(job, queue, emit):
            raise cloud_queue.JobError('no')

        self.work({'pack': fail})
        self.queue.add('pack', place='malta')
        self.queue.add('pack', place='andorra')
        self.queue.retry('iceland')
        waiting = self.queue.jobs('pending')
        self.assertEqual([j['place'] for j in waiting], ['malta', 'andorra', 'iceland'])
        self.assertEqual({k: waiting[2].get(k) for k in ('retries', 'failures', 'dropped', 'error', 'attempts')},
                         {'retries': None, 'failures': None, 'dropped': None, 'error': None, 'attempts': 0})
        self.queue.cancel('iceland')
        self.queue.retry('iceland', first=True)
        self.assertEqual([j['place'] for j in self.queue.jobs('pending')], ['iceland', 'malta', 'andorra'])
        self.assertEqual(self.queue.take()['place'], 'iceland')

    def test_a_paused_queue_takes_nothing(self):
        self.queue.add('pack', place='monaco')
        self.queue.pause()
        self.work({'pack': lambda job, queue, emit: {}})
        self.assertEqual(len(self.names('pending')), 1)
        self.queue.pause(False)
        self.work({'pack': lambda job, queue, emit: {}})
        self.assertEqual(len(self.names('done')), 1)


class DeadWorker(Case):
    def test_a_job_left_running_goes_back_and_fails_after_three_tries(self):
        self.queue.add('pack', place='germany')
        for attempt in range(1, cloud_queue.ATTEMPTS + 1):
            self.assertEqual(self.queue.take()['attempts'], attempt)   # and the worker dies here
            back = self.queue.recover()
            self.assertEqual(len(back), 1 if attempt < cloud_queue.ATTEMPTS else 0)
        self.assertEqual(self.names('pending') + self.names('running'), [])
        self.assertIn('died on it', self.queue.jobs('failed')[0]['error'])

    def test_a_cancelled_running_job_does_not_come_back(self):
        self.queue.add('pack', place='germany')
        self.queue.take()
        job, running = self.queue.cancel('germany')
        self.assertTrue(running)
        self.assertEqual(self.queue.recover(), [])
        self.assertEqual(self.queue.jobs('failed')[0]['error'], 'cancelled')

    def test_a_cancelled_pending_job_is_failed_at_once(self):
        self.queue.add('pack', place='monaco')
        job, running = self.queue.cancel('monaco')
        self.assertFalse(running)
        self.assertEqual(self.names('pending'), [])
        self.assertEqual(self.queue.jobs('failed')[0]['error'], 'cancelled')


class Ahead(Case):
    def lane(self, **more):
        self.root = Path(self.temp.name) / 'root'
        self.root.mkdir(exist_ok=True)
        self.fetched, self.said = [], []
        places = {'monaco': {'id': 'monaco', 'pbf': 'https://x/monaco.osm.pbf'},
                  'us/nevada': {'id': 'us/nevada', 'pbf': 'https://x/nevada.osm.pbf'},
                  'malta': {'id': 'malta', 'pbf': 'https://x/malta.osm.pbf'}}

        def fetch(url, dest, emit):
            self.fetched.append(url)
            emit('1 / 2 MB')
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b'osm')
        return cloud_queue.Prefetch(self.queue, self.root, self.said.append, ahead=2, fetch=fetch, floor=0,
                                    lookup=places.get, **more)

    def test_the_sources_of_the_first_waiting_packs_are_fetched_and_no_further(self):
        lane = self.lane()
        for place in ('monaco', 'us/nevada', 'malta'):
            self.queue.add('pack', place=place)
        self.queue.add('update')
        self.assertTrue(lane.once())
        self.assertTrue(lane.once())
        self.assertFalse(lane.once())       # malta is the third: not yet
        self.assertEqual(self.fetched, ['https://x/monaco.osm.pbf', 'https://x/nevada.osm.pbf'])
        self.assertTrue((self.root / 'data' / 'pbf' / 'us-nevada.osm.pbf').is_file())
        self.assertNotIn('1 / 2 MB', ' '.join(self.said))
        self.queue.take()                   # monaco is built: malta comes within reach
        self.assertTrue(lane.once())
        self.assertEqual(self.fetched[-1], 'https://x/malta.osm.pbf')

    def test_a_paused_queue_a_review_job_and_a_source_that_fails_three_times_are_left(self):
        lane = self.lane()
        self.queue.add('pack', place='monaco', review_build={'id': 1})
        self.assertFalse(lane.once())
        self.queue.add('pack', place='malta')

        def broken(url, dest, emit):
            raise OSError('HTTP 503')
        lane.fetch = broken
        self.assertEqual([lane.once() for _ in range(4)], [False] * 4)
        self.assertEqual(len([line for line in self.said if line.startswith('not fetched ahead')]), 3)
        lane.failed.clear()
        (self.queue.folder / 'paused').write_text('x', encoding='utf-8')
        self.assertTrue(self.queue.paused)
        self.assertIsNone(lane.next())

    def test_a_build_waits_for_its_source_while_it_is_coming(self):
        import threading
        lane = self.lane()
        self.queue.add('pack', place='monaco')
        started, release, order = threading.Event(), threading.Event(), []

        def slow(url, dest, emit):
            started.set()
            release.wait(5)
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b'osm')
            order.append('fetched')
        lane.fetch = slow
        thread = threading.Thread(target=lane.once)
        thread.start()
        self.assertTrue(started.wait(5))
        waiter = threading.Thread(target=lambda: (lane.wait('monaco', lambda _: None), order.append('build')))
        waiter.start()
        lane.wait('malta', lambda _: None)      # another pack's build does not wait
        release.set()
        thread.join(5)
        waiter.join(5)
        self.assertEqual(order, ['fetched', 'build'])


class Fleet(Case):
    def test_a_declared_place_brings_its_options_and_an_undeclared_one_the_fleet_revision(self):
        import cloud_fleet
        revision = cloud_fleet.load()['revision']
        declared = cloud_queue.fleet_item('ukraine')
        self.assertEqual(declared['id'], 'ukraine')
        other = cloud_queue.fleet_item('antarctica')
        self.assertEqual(other, {'place': 'antarctica', 'id': 'antarctica', 'options': {},
                                 'recipe': {'revision': revision, 'options': {}}})

    def fleet_job(self, **fields):
        import cloud
        import cloud_fleet
        rows = [{'place': f'p{n:03d}', 'id': f'p{n:03d}', 'state': 'stale', 'why': 'revision 1 -> 2',
                 'options': {}, 'recipe': {}} for n in range(130)]
        said = []
        with patch.object(cloud, 'store', lambda: None), patch.object(cloud, 'fetch', lambda *a: None), \
                patch.object(cloud, 'resources', lambda: {'buckets': [{'name': 'packs'}]}), \
                patch.object(cloud_fleet, 'plan', lambda fleet, index: rows), \
                patch.object(cloud_fleet, 'demand', lambda: {'p129': 50, 'p007': 9}):
            done = cloud_queue.do_fleet(dict(fields, kind='fleet', name='x'), self.queue, said.append)
        return done, [job['place'] for job in self.queue.jobs('pending')]

    def test_a_fleet_of_over_a_hundred_packs_is_taken_in_the_order_it_was_queued(self):
        done, places = self.fleet_job()
        self.assertEqual(len(done['queued']), 130)
        self.assertEqual(places, [f'p{n:03d}' for n in range(130)])

    def test_a_fleet_by_demand_queues_the_most_downloaded_first(self):
        done, places = self.fleet_job(by='demand')
        self.assertEqual(places[:4], ['p129', 'p007', 'p000', 'p001'])
        self.assertEqual(len(places), 130)

    def test_pruning_waits_for_the_grace_period_and_retries_a_refusal_even_when_idle(self):
        import cloud
        import cloud_publish
        queue, said = self.queue, []
        cloud_queue.schedule_prune(queue, 'malta')
        marker = queue.folder / 'replaced' / 'malta'
        queue.clock.now = marker.stat().st_mtime
        with patch.object(cloud_queue, 'PRUNE_HOURS', 6), patch.object(cloud, 'store', return_value=None), \
                patch.object(cloud, 'resources', return_value={'buckets': [{'name': 'packs'}]}), \
                patch.object(cloud_publish, 'prune', side_effect=[cloud.CloudError('HTTP 403'), {'malta': {}}]) as prune:
            cloud_queue.prune_due(queue, said.append)
            prune.assert_not_called()
            queue.clock.now += 6 * 3600
            cloud_queue.prune_due(queue, said.append)
            self.assertIn('not pruned', said[0])
            self.assertTrue(marker.exists())
            cloud_queue.prune_due(queue, said.append)
            self.assertEqual(prune.call_args.kwargs['only'], {'malta'})
            self.assertFalse(marker.exists())

    def test_cleanup_drops_the_sources_of_one_pack_and_leaves_its_neighbours(self):
        root = Path(self.temp.name) / 'root'
        for path in ('data/pbf/malta.osm.pbf', 'data/pbf/monaco.osm.pbf', 'data/osm_tiles/malta-user/index.json',
                     'data/osm_tiles/monaco-user/index.json', 'out/map-data/malta/ab/index.json',
                     'out/country-setup/earthng_malta.zip', 'out/country-setup/earthng_monaco.zip',
                     'out/world/cache/dem/1.png', 'out/world/fast-index/fast-34-ab/region.json',
                     'out/world/builds/malta-user.json'):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text('x', encoding='utf-8')
        cloud_queue.cleanup(root, 'malta', emit=lambda _: None, floor=0)
        left = sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())
        self.assertEqual(left, ['data/osm_tiles/monaco-user/index.json', 'data/pbf/monaco.osm.pbf',
                                'out/country-setup/earthng_monaco.zip', 'out/world/cache/dem/1.png'])
        cloud_queue.cleanup(root, 'monaco', emit=lambda _: None, floor=10**9)   # no disk left: the cache goes too
        self.assertEqual([p for p in root.rglob('*') if p.is_file()], [])


class Words(Case):
    def test_status_says_who_works_what_waits_and_how_the_last_ones_ended(self):
        self.queue.add('pack', place='monaco')
        self.queue.add('pack', place='malta')
        cloud_queue.run_job(self.queue.take(), self.queue, {'pack': lambda job, queue, emit: {'megabytes': 3.0}})
        self.queue.beat()
        doc = cloud_queue.status(self.queue)
        self.assertTrue(doc['worker']['alive'])
        self.assertEqual((len(doc['pending']), doc['done'], doc['failed']), (1, 1, 0))
        text = cloud_queue.describe(doc)
        self.assertIn('worker: alive', text)
        self.assertIn('pack-malta', text)
        self.assertIn('3.0 MB sent', text)
        json.dumps(doc)

    def test_the_public_status_names_packs_and_times_and_no_error_text(self):
        self.queue.add('pack', place='monaco')
        self.queue.add('pack', place='us/new-york')
        self.queue.add('pack', place='isle-of-man')
        self.queue.add('update')
        cloud_queue.run_job(self.queue.take(), self.queue, {'pack': lambda job, queue, emit: {'megabytes': 3.0}})

        def fail(job, queue, emit):
            raise cloud_queue.JobError('/srv/earthng/app/secret/path broke')

        cloud_queue.run_job(self.queue.take(), self.queue, {'pack': fail})
        self.queue.take()
        doc = cloud_queue.public_status(self.queue, declared=['monaco', 'malta'], hub={'edits': 4, 'authors': 2, 'layers': 1})
        self.assertEqual([b['title'] for b in doc['building']], ['Isle of Man'])
        # the pack that failed waits for its retry behind the rest; the site sees a waiting map
        self.assertEqual(doc['waiting'], [{'place': 'us/new-york', 'title': 'New York'}])
        self.assertEqual((doc['built'], doc['failed'], doc['declared'], doc['planned']), (1, 0, 2, ['monaco', 'malta']))
        self.queue.finish(self.queue.jobs('running')[0], True, result={})
        self.queue.take()   # the update
        for _ in range(cloud_queue.RETRIES):
            cloud_queue.run_job(self.queue.take(), self.queue, {'pack': fail})
        later = cloud_queue.public_status(self.queue)
        self.assertEqual((later['waiting'], later['failed']), ([], 1))
        self.assertNotIn('secret', json.dumps(later))
        self.assertEqual(doc['recent'][0]['title'], 'Monaco')
        self.assertEqual(doc['recent'][0]['megabytes'], 3.0)
        self.assertEqual(doc['hub']['edits'], 4)
        self.assertNotIn('secret', json.dumps(doc))

    def test_the_worker_tells_when_it_starts_a_job_and_when_it_runs_dry(self):
        self.queue.add('pack', place='monaco')
        self.queue.add('pack', place='malta')
        told = []
        cloud_queue.work(self.queue, once=True, sleep=lambda _: None, say=lambda _: None,
                         doers={'pack': lambda job, queue, emit: {}},
                         tell=lambda: told.append((len(self.queue.jobs('running')), len(self.queue.jobs('done')))))
        self.assertEqual(told, [(1, 0), (1, 1), (0, 2)])

    def test_a_worker_that_stopped_beating_is_not_running(self):
        self.queue.beat()
        self.queue.clock.now += 600
        self.assertFalse(cloud_queue.status(self.queue)['worker']['alive'])
        self.assertIn('NOT RUNNING', cloud_queue.describe(cloud_queue.status(self.queue)))

    def test_the_remote_form_quotes_its_words_for_the_server_shell(self):
        server = {'ssh': 'earthng-build', 'app': '/srv/earthng/app', 'git': '/srv/earthng/repo.git', 'queue': '/srv/earthng/queue'}
        command = cloud_queue.remote_command(server, ['add', 'command', '--', 'echo', 'a b; rm'])
        self.assertEqual(command[:4], ['ssh', '-o', 'BatchMode=yes', 'earthng-build'])
        self.assertEqual(command[4], "cd /srv/earthng/app && EARTHNG_QUEUE=/srv/earthng/queue .venv/bin/python earthng/cloud_queue.py "
                         "add command -- echo 'a b; rm'")

    def test_deploy_pushes_head_then_queues_an_update_first(self):
        server = {'ssh': 'earthng-build', 'app': '/srv/earthng/app', 'git': '/srv/earthng/repo.git', 'queue': '/srv/earthng/queue'}
        calls = []
        self.assertEqual(cloud_queue.deploy(server, run=lambda argv, **kw: calls.append(argv) or 0), 0)
        self.assertEqual(calls[0], ['git', 'push', '--force', 'earthng-build:/srv/earthng/repo.git', 'HEAD:refs/heads/deploy'])
        self.assertIn('add update --first', calls[1][-1])
        calls.clear()
        self.assertEqual(cloud_queue.deploy(server, run=lambda argv, **kw: calls.append(argv) or 7), 7)
        self.assertEqual(len(calls), 1)


class WebRequests(Case):
    def test_intake_preserves_submission_order_and_ignores_duplicates_and_invalid_extracts(self):
        import queue_web_requests as web

        def request(place, minute):
            return json.dumps({'place': place, 'submitted': f'2026-12-10T00:{minute:02d}:00.000Z'}).encode()

        catalog = [{'id': place, 'parent': 'europe', 'pbf': f'https://download.geofabrik.de/europe/{place}-latest.osm.pbf'}
                   for place in ('andorra', 'switzerland', 'monaco', 'malta', 'liechtenstein', 'belarus')]
        objects = {
            'index.json': b'{"schema":"earthng-index-v1","countries":[{"id":"monaco"}]}',
            web.PREFIX + 'andorra.json': request('andorra', 2),
            web.PREFIX + 'switzerland.json': request('switzerland', 1),
            web.PREFIX + 'monaco.json': request('monaco', 0),
            web.PREFIX + 'malta.json': request('malta', 0),
            web.PREFIX + 'liechtenstein.json': request('malta', 0),
            web.PREFIX + 'belarus.json': request('belarus', 0),
        }
        self.queue.add('pack', place='malta')
        with (patch.object(web.cloud, 'listing', return_value={key: len(data) for key, data in objects.items()
                                                              if key.startswith(web.PREFIX)}),
              patch.object(web.cloud, 'fetch', side_effect=lambda api, bucket, key: objects.get(key)),
              patch.object(web.places, 'load_index', return_value=catalog)):
            self.assertEqual(web.pull(self.queue, None, 'packs', Path('.'), lambda _: None), 2)
            self.assertEqual(web.pull(self.queue, None, 'packs', Path('.'), lambda _: None), 0)
            self.assertEqual([job['place'] for job in self.queue.jobs('pending')], ['malta', 'switzerland', 'andorra'])
            self.queue.cancel('switzerland')
            self.assertEqual(web.pull(self.queue, None, 'packs', Path('.'), lambda _: None), 0)
        self.assertEqual(cloud_queue.public_status(self.queue, web_requests=True)['failed_requests'], ['switzerland'])


class Memory(Case):
    """The queue's memory watch: each job's peak, kept with the job; a dead worker's too."""

    def fake(self, used):
        samples = iter(used)
        last = [0]

        def read():
            last[0] = next(samples, last[0])
            return {'total': 47 * cloud_queue.GIB, 'used': last[0] * cloud_queue.GIB, 'swap': 0, 'anon': None}
        return read

    def test_a_finished_pack_keeps_its_memory_peak(self):
        self.queue.memory_reader = self.fake([3, 30, 12])
        self.queue.add('pack', place='monaco')

        def pack(job, queue, emit):
            watch_file = queue.memory_path(job['name'])
            for _ in range(200):   # the watch's thread takes its samples meanwhile
                if watch_file.is_file() and json.loads(watch_file.read_text())['peak_gib'] == 30:
                    break
                time.sleep(0.01)
            return {'megabytes': 1}

        with patch.object(cloud_queue, 'MEMORY_EVERY', 0.001):
            cloud_queue.work(self.queue, once=True, sleep=lambda _: None, doers={'pack': pack}, say=lambda _: None)
        done = self.queue.jobs('done')[0]
        self.assertEqual((done['memory']['peak_gib'], done['memory']['total_gib']), (30.0, 47.0))
        self.assertFalse(self.queue.memory_path(done['name']).exists(), 'the running peak file goes with the job')
        self.assertIn('30.0 GiB', cloud_queue.describe(cloud_queue.status(self.queue)))
        self.assertIn('memory 30.0 of 47.0 GiB', self.queue.log_path(done['name']).read_text(encoding='utf-8'))

    def test_a_failure_that_comes_back_keeps_the_memory_it_failed_at(self):
        self.queue.memory_reader = self.fake([41])
        self.queue.add('pack', place='italy')

        def pack(job, queue, emit):
            raise cloud_queue.JobError('killed')

        cloud_queue.run_job(self.queue.take(), self.queue, {'pack': pack})
        again = self.queue.jobs('pending')[0]
        self.assertEqual(again['failures'][0]['memory']['peak_gib'], 41.0)
        self.assertNotIn('memory', again)

    def test_a_worker_killed_by_its_job_leaves_the_peak_for_recover(self):
        self.queue.add('pack', place='spain')
        job = self.queue.take()
        self.queue.memory_path(job['name']).write_text(json.dumps({'peak_gib': 46.5, 'total_gib': 47.0}))
        self.assertEqual(self.queue.recover(), [job['name']])
        back = self.queue.jobs('pending')[0]
        self.assertEqual(back['deaths'][0]['peak_gib'], 46.5)
        self.assertFalse(self.queue.memory_path(job['name']).exists())

    def test_a_machine_without_proc_meminfo_writes_no_memory(self):
        self.queue.memory_reader = lambda: None
        self.queue.add('pack', place='monaco')
        cloud_queue.run_job(self.queue.take(), self.queue, {'pack': lambda job, queue, emit: {}})
        self.assertNotIn('memory', self.queue.jobs('done')[0])

    def test_the_cgroup_line_points_at_the_service_folder(self):
        read = lambda path: '0::/system.slice/earthng-queue.service\n'
        with patch.object(Path, 'is_file', return_value=True):
            self.assertEqual(cloud_queue.cgroup_folder(read).as_posix(), '/sys/fs/cgroup/system.slice/earthng-queue.service')


if __name__ == '__main__':
    unittest.main()
