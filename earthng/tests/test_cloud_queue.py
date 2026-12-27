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


class SiteAreas(Case):
    """An area asked for on the site does not wait for the fleet: it goes after what was added with
    --first and before every pack, in the order the areas were asked for, however it came to wait."""

    def area(self, letter):
        return self.queue.add('area', place='area-' + letter * 24, title=f'Area {letter}', web_request=True)

    def waiting(self):
        """'a' for the area of a's, the place or the kind for the rest."""
        return [job['place'][-1] if job['kind'] == 'area' else job.get('place') or job['kind']
                for job in self.queue.jobs('pending')]

    def broken(self, *letters, places=(), seen=None):
        def do(job, queue, emit):
            name = job['place'][-1] if job['kind'] == 'area' else job['place']
            if seen is not None:
                seen.append(name)
            if name in letters or name in places:
                raise OSError('Connection reset by peer')
            return {}
        return {'pack': do, 'area': do, 'command': lambda job, queue, emit: {}}

    def work(self, doers):
        said = []
        cloud_queue.work(self.queue, once=True, sleep=lambda _: None, doers=doers, say=said.append)
        return said

    def test_an_area_goes_before_the_packs_and_after_what_was_put_first(self):
        self.queue.add('pack', place='poland')
        self.queue.add('pack', place='spain', order='5-20270115T080000-0001')     # as a fleet queues its packs
        self.area('a')
        self.queue.add('pack', place='andorra', web_request=True)                 # a place without a map: before the rebuilds
        self.queue.add('update', first=True)
        self.area('b')
        self.queue.add('command', first=True, argv=['x'])
        self.assertEqual(self.waiting(), ['update', 'command', 'a', 'b', 'andorra', 'spain', 'poland'])

    def test_places_without_a_map_go_before_the_rebuilds_in_the_order_they_were_asked_for(self):
        self.queue.add('pack', place='poland')
        for place in ('quebec', 'brazil'):
            self.queue.add('pack', place=place, web_request=True)
        self.queue.add('pack', place='spain')
        self.area('a')
        self.assertEqual(self.waiting(), ['a', 'quebec', 'brazil', 'poland', 'spain'])
        seen = []
        said = self.work(self.broken(places=('quebec',), seen=seen))
        self.assertEqual(seen, ['a', 'quebec', 'brazil', 'quebec', 'quebec', 'poland', 'spain'])
        self.assertTrue(any('retry 1 of 2 from the end of the new maps' in line for line in said))

    def test_the_running_job_is_left_alone_and_the_area_is_next(self):
        self.queue.add('pack', place='poland')
        self.queue.add('pack', place='spain')
        seen = []

        def pack(job, queue, emit):
            if job['place'] == 'poland':
                self.area('a')
            seen.append(job['place'])
        self.work({'pack': pack, 'area': lambda job, queue, emit: seen.append(job['place'][-1])})
        self.assertEqual(seen, ['poland', 'a', 'spain'])

    def test_an_area_queued_by_hand_waits_its_turn(self):
        self.queue.add('pack', place='poland')
        self.queue.add('area', place='area-' + 'a' * 24)
        self.assertEqual(self.waiting(), ['poland', 'a'])

    def test_a_failed_area_is_tried_again_after_the_other_areas_and_before_the_packs(self):
        self.queue.add('pack', place='poland')
        for letter in 'abc':
            self.area(letter)
        seen = []
        said = self.work(self.broken('a', seen=seen))
        self.assertEqual(seen, ['a', 'b', 'c', 'a', 'a', 'poland'])
        dropped = self.queue.jobs('failed')
        self.assertEqual([(job['place'][-1], job['retries'], job['dropped']) for job in dropped], [('a', 2, True)])
        log = self.queue.log_path(dropped[0]['name']).read_text(encoding='utf-8')
        self.assertIn("back at the end of the site's areas: retry 1 of 2", log)
        self.assertTrue(any("retry 1 of 2 from the end of the site's areas" in line for line in said))

    def test_a_failed_pack_stays_behind_the_areas(self):
        self.queue.add('pack', place='poland')
        self.queue.add('pack', place='spain')
        taken = self.queue.take()
        self.area('a')
        cloud_queue.run_job(taken, self.queue, self.broken(places=['poland']))
        self.assertEqual(self.waiting(), ['a', 'spain', 'poland'])

    def test_a_retry_by_hand_keeps_an_area_before_the_packs(self):
        self.area('a')
        self.work(self.broken('a'))
        self.queue.add('pack', place='poland')
        self.area('b')
        self.queue.add('update', first=True)
        self.queue.retry('aaa')
        self.assertEqual(self.waiting(), ['update', 'b', 'a', 'poland'])
        self.area('c')
        self.assertEqual(self.waiting(), ['update', 'b', 'a', 'c', 'poland'])
        self.queue.cancel('aaa')
        self.queue.retry('aaa', first=True)
        self.assertEqual(self.waiting(), ['update', 'a', 'b', 'c', 'poland'])

    def test_an_area_put_first_by_hand_that_fails_again_is_an_area_like_the_others(self):
        self.queue.add('pack', place='poland')
        self.area('b')
        self.area('a')
        self.queue.cancel('aaa')
        self.queue.retry('aaa', first=True)
        self.assertEqual(self.waiting(), ['a', 'b', 'poland'])
        cloud_queue.run_job(self.queue.take(), self.queue, self.broken('a'))
        self.assertEqual(self.waiting(), ['b', 'a', 'poland'])

    def test_every_failed_job_put_back_at_once_keeps_the_areas_first_and_in_order(self):
        self.queue.add('pack', place='malta')
        for letter in 'cab':                    # the order they were asked for, not that of their keys
            self.area(letter)
        self.queue.add('pack', place='andorra')
        self.work(self.broken('a', 'b', 'c', places=['malta', 'andorra']))
        self.assertEqual(len(self.names('failed')), 5)
        self.queue.add('pack', place='poland')
        self.queue.clock = lambda: 1_800_009_000        # all of them in one second
        self.assertEqual(len(self.queue.retry()), 5)
        self.assertEqual(self.waiting(), ['c', 'a', 'b', 'poland', 'malta', 'andorra'])

    def test_an_area_the_worker_died_on_comes_back_ahead(self):
        self.queue.add('pack', place='poland')
        self.area('a')
        self.area('b')
        self.assertEqual(self.queue.take()['place'][-1], 'a')
        self.queue.recover()
        self.assertEqual(self.waiting(), ['a', 'b', 'poland'])

    def test_the_public_status_and_the_operators_show_the_order_they_are_taken_in(self):
        self.queue.add('pack', place='poland')
        self.queue.add('pack', place='spain')
        self.area('a')
        self.area('b')
        public = [row['place'] for row in cloud_queue.public_status(self.queue, web_requests=True)['waiting']]
        shown = [line.split()[1] for line in cloud_queue.describe(cloud_queue.status(self.queue)).splitlines()
                 if line.startswith('  wait')]
        taken = [self.queue.take() for _ in range(4)]
        self.assertEqual(public, ['area-' + 'a' * 24, 'area-' + 'b' * 24, 'poland', 'spain'])
        self.assertEqual(public, [job['place'] for job in taken])
        self.assertEqual(shown, [job['name'] for job in taken])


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

    def test_the_lane_steps_aside_for_an_area_and_goes_on_after_it(self):
        import threading
        lane = self.lane()
        self.queue.add('pack', place='monaco')
        whole, started, order = lane.fetch, threading.Event(), []

        def slow(url, dest, emit):          # as country_fetch.download stops: InterruptedError, the part left
            started.set()
            self.assertTrue(lane.halt.wait(5))
            order.append('stopped')
            raise InterruptedError('download stopped')
        lane.fetch = slow
        thread = threading.Thread(target=lane.once)
        thread.start()
        self.assertTrue(started.wait(5))
        with lane.aside():
            order.append('area')
            self.assertIsNone(lane.current)
            self.assertFalse(lane.once())   # monaco still waits for its source, and is left alone
        thread.join(5)
        self.assertEqual(order, ['stopped', 'area'])
        self.assertEqual(lane.failed, {}, 'a stop for an area is not a failure of the source')
        lane.fetch = whole
        self.assertTrue(lane.once())
        self.assertEqual(self.fetched, ['https://x/monaco.osm.pbf'])

    def test_the_lanes_own_download_is_the_one_that_can_be_stopped(self):
        import country_fetch
        lane = self.lane()
        lane.fetch = None
        self.queue.add('pack', place='monaco')

        def download(url, dest, emit, cancel=None):
            self.assertIs(cancel, lane.halt)
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b'osm')
        with patch.object(country_fetch, 'download', download):
            self.assertTrue(lane.once(), self.said)

    def test_an_area_is_built_with_the_lane_aside(self):
        import cloud
        import release_area
        lane, held = self.lane(), []

        def build(marker, root, emit=print):
            held.append(lane.halt.is_set())
            raise release_area.AreaRefused('no single regional source covers this area')
        with patch.object(cloud_queue, 'AHEAD', lane), patch.object(cloud, 'store', lambda: None), \
                patch.object(cloud, 'resources', lambda: {'buckets': [{'name': 'packs'}]}), \
                patch.object(release_area, 'published', lambda *a: False), patch.object(release_area, 'build', build):
            with self.assertRaises(cloud_queue.Refused):
                cloud_queue.do_area({'place': 'area-x', 'area': {'key': 'x'}}, self.queue, lambda _: None)
        self.assertEqual(held, [True])
        self.assertFalse(lane.halt.is_set(), 'the lane goes on after an area that failed too')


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

    def left(self, *paths):
        root = Path(self.temp.name) / 'root'
        for path in paths:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text('x', encoding='utf-8')
        return root

    def files(self, root):
        return sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())

    def test_a_published_pack_leaves_no_half_written_zip_of_an_earlier_try(self):
        root = self.left('out/country-setup/earthng_ireland-_t3q4bxz.zip.tmp', 'out/country-setup/.earthng_ireland.parts/1.bin',
                         'data/osm_tiles/ireland-user.work/1.bin', 'data/osm_tiles/ireland-user-cells-ad8a04a6/1.bin',
                         'out/country-setup/earthng_ireland-northern-jywzuqfi.zip.tmp')
        self.assertEqual({k: len(v) for k, v in cloud_queue.leftovers(root).items()}, {'ireland': 3, 'ireland-northern': 1})
        cloud_queue.cleanup(root, 'ireland', emit=lambda _: None, floor=0)
        self.assertEqual(self.files(root), ['data/osm_tiles/ireland-user-cells-ad8a04a6/1.bin',
                                            'out/country-setup/earthng_ireland-northern-jywzuqfi.zip.tmp'])

    def test_over_the_cap_the_least_downloaded_leftovers_go_until_there_is_room(self):
        root = self.left('data/osm_tiles/poland-user/1', 'data/osm_tiles/malta-user/1', 'data/pbf/malta.osm.pbf',
                         'data/osm_tiles/nunavut-user.work/1', 'data/osm_tiles/monaco-user/1', 'out/world/cache/1.png',
                         'data/osm_tiles/monaco-user-cells-5471eb0e/1')
        self.queue.add('pack', place='monaco')              # waits: its cut stays, though nobody downloads it
        used = lambda _: 100 * len([p for p in self.files(root) if '-user' in p])   # five cuts: 500
        said = []
        go = dict(cap=300, counts={'poland': 32.9, 'malta': 2}, used=used)
        self.assertEqual(cloud_queue.sweep(root, self.queue, said.append, dry=True, **go), ['nunavut', 'malta', 'poland'])
        self.assertEqual(len(self.files(root)), 7)          # a dry run only tells
        self.assertEqual(cloud_queue.sweep(root, self.queue, said.append, **go), ['nunavut', 'malta'])
        self.assertEqual(self.files(root), ['data/osm_tiles/monaco-user-cells-5471eb0e/1', 'data/osm_tiles/monaco-user/1',
                                            'data/osm_tiles/poland-user/1', 'out/world/cache/1.png'])
        self.assertEqual(cloud_queue.sweep(root, self.queue, said.append, **go), [])       # under the cap: nothing
        self.assertEqual(cloud_queue.sweep(root, self.queue, said.append, **dict(go, cap=0)), [])  # no cap

    def test_what_a_running_build_holds_is_never_swept_even_over_the_cap(self):
        root = self.left('data/osm_tiles/malta-user/1')
        self.queue.add('pack', place='malta')
        self.queue.take()
        said = []
        self.assertEqual(cloud_queue.sweep(root, self.queue, said.append, cap=1, counts={}, used=lambda _: 9), [])
        self.assertEqual(self.files(root), ['data/osm_tiles/malta-user/1'])
        self.assertIn('still over the cap', said[-1])

    def test_the_worker_sweeps_after_a_job_that_failed(self):
        self.queue.add('pack', place='malta')
        swept = []

        def fail(job, queue, emit):
            swept.append('build')
            raise cloud_queue.Refused('no')
        with patch.object(cloud_queue, 'CAP_GB', 300), patch.object(cloud_queue, 'sweep_due', lambda *_: swept.append('sweep')):
            cloud_queue.work(self.queue, once=True, doers={'pack': fail}, say=lambda _: None)
        self.assertEqual(swept, ['sweep', 'build', 'sweep'])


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
            self.assertEqual([job['place'] for job in self.queue.jobs('pending')], ['switzerland', 'andorra', 'malta'])   # no map of the first two yet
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
