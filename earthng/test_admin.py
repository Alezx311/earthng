"""admin.py without the network: caps measured from canned sections, the cache, the page's guard."""
import datetime
import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

import admin

TODAY = '2026-12-10'
NOON = datetime.datetime(2026, 12, 10, 12, tzinfo=datetime.timezone.utc).timestamp()


def server_data():
    gib = admin.GIB
    return {'host': 'vmi', 'cpus': 12, 'load': [1, 2, 3], 'uptime_s': 3600, 'cpu_busy': 50.0,
            'mem': {'MemTotal': 47 * gib, 'MemAvailable': 40 * gib, 'SwapTotal': 16 * gib, 'SwapFree': 16 * gib},
            'oom_kill': 0, 'disk': {'total': 387 * gib, 'free': 300 * gib}, 'du': {'out': 5 * gib},
            'net': {'rx': 10 ** 9, 'tx': 4.5 * 10 ** 11},
            'service': {'ActiveState': 'active', 'MemoryPeak': str(45 * gib)},
            'queue': {'pending': [{'name': 'a', 'kind': 'pack'}] * 10,
                      'last': [{'ok': True, 'kind': 'pack', 'seconds': s, 'result': {'megabytes': mb}}
                               for s, mb in ((600, 1000), (1200, 3000), (900, 2000))]}}


def cloud_raw():
    return {'buckets': {'earthng-packs': {'bytes': 75 * 10 ** 9, 'objects': 1000}},
            'r2ops': [{'dimensions': {'actionType': 'PutObject', 'bucketName': 'p'}, 'sum': {'requests': 100}},
                      {'dimensions': {'actionType': 'UploadPart', 'bucketName': 'p'}, 'sum': {'requests': 50}},
                      {'dimensions': {'actionType': 'GetObject', 'bucketName': 'p'}, 'sum': {'requests': 700}},
                      {'dimensions': {'actionType': 'DeleteObject', 'bucketName': 'p'}, 'sum': {'requests': 3}}],
            'workers': [{'dimensions': {'date': TODAY, 'scriptName': 's'}, 'sum': {'requests': 90, 'errors': 1, 'subrequests': 0},
                         'quantiles': {'cpuTimeP50': 2000, 'cpuTimeP99': 9800}},
                        {'dimensions': {'date': '2026-12-09', 'scriptName': 's'}, 'sum': {'requests': 10, 'errors': 0, 'subrequests': 0},
                         'quantiles': {'cpuTimeP50': 1, 'cpuTimeP99': 1}}],
            'd1': [{'dimensions': {'date': TODAY}, 'sum': {'rowsRead': 600, 'rowsWritten': 66}}],
            'do': [{'dimensions': {'date': TODAY}, 'sum': {'requests': 3}}],
            'objects': {'packs/ua/0123456789abcdef/earthng_ua.zip': 4_120_000_000, 'packs/ua/index.1.json': 100,
                        'packs/pt/0123456789abcdef/earthng_pt_r-1.zip': 600_000_000},
            'd1_size': 184320, 'token': {'status': 'active', 'expires_on': '2027-03-09T23:59:59Z'}}


def sections(**data):
    return {name: {'ok': True, 'data': value, 'at': 0} for name, value in data.items()}


class CloudSummary(unittest.TestCase):
    def test_operations_are_billed_by_class(self):
        doc = admin.summarize_cloud(cloud_raw(), TODAY)
        self.assertEqual(doc['r2_ops'], {'a': 150, 'b': 700, 'free': 3})
        self.assertEqual(admin.r2_class('ListObjects'), 'a')
        self.assertEqual(admin.r2_class('HeadObject'), 'b')

    def test_today_only_for_daily_caps(self):
        doc = admin.summarize_cloud(cloud_raw(), TODAY)
        self.assertEqual(doc['workers']['today'], 90)
        self.assertEqual(doc['workers']['month'], 100)
        self.assertAlmostEqual(doc['workers']['cpu_p99_ms'], 9.8)

    def test_largest_objects_and_countries(self):
        doc = admin.summarize_cloud(cloud_raw(), TODAY)
        self.assertEqual(doc['largest'][0]['bytes'], 4_120_000_000)
        self.assertEqual(doc['over_cache'], 2)
        self.assertEqual(doc['countries'], 2)


class Measure(unittest.TestCase):
    def rows(self, **data):
        doc = admin.measure(admin.load_limits(), sections(**data), clock=NOON)
        return {row['id']: row for row in doc['rows']}, doc['pace']

    def test_every_declared_cap_has_a_row(self):
        rows, _ = self.rows()
        self.assertEqual(set(rows), {item['id'] for item in admin.load_limits()['limits']})
        self.assertTrue(all(row['used'] is None for row in rows.values()), 'no section, no number')

    def test_server_memory_peak_against_the_machine(self):
        rows, _ = self.rows(server=server_data())
        ram = rows['server.ram']
        self.assertEqual((ram['used'], ram['cap']), (45.0, 47.0))
        self.assertEqual(ram['level'], 'critical')
        self.assertEqual(rows['server.disk']['level'], 'good')
        self.assertEqual(rows['server.oom']['level'], 'good')

    def test_the_biggest_measured_pack_wins_over_the_service_peak(self):
        data = server_data()
        data['queue']['last'][1]['memory'] = {'peak_gib': 31.0, 'total_gib': 47.0}
        data['queue']['last'][1]['place'] = 'greece'
        data['queue']['running'] = [{'name': 'r', 'place': 'portugal', 'memory': {'peak_gib': 22.0}}]
        rows, _ = self.rows(server=data)
        ram = rows['server.ram']
        self.assertEqual(ram['used'], 31.0)
        self.assertEqual(ram['level'], 'warning')
        self.assertIn('greece', ram['note'])
        self.assertIn('з кешем файлів 45.0', ram['note'])

    def test_a_worker_death_counts_as_a_peak(self):
        data = server_data()
        data['queue']['pending'] = [{'name': 'p', 'place': 'spain', 'deaths': [{'peak_gib': 46.5}]}]
        rows, _ = self.rows(server=data)
        self.assertEqual(rows['server.ram']['used'], 46.5)
        self.assertEqual(rows['server.ram']['level'], 'critical')

    def test_an_oom_kill_is_critical(self):
        data = server_data()
        data['oom_kill'] = 1
        rows, _ = self.rows(server=data)
        self.assertEqual(rows['server.oom']['level'], 'critical')

    def test_a_bill_over_the_free_tier_is_a_warning_not_a_wall(self):
        rows, _ = self.rows(cloud=admin.summarize_cloud(cloud_raw(), TODAY), server=server_data())
        storage = rows['r2.storage']
        self.assertEqual(storage['level'], 'warning')
        self.assertIn('після черги', storage['note'])
        self.assertEqual(rows['workers.cpu']['level'], 'critical')
        self.assertEqual(rows['cdn.cache_file']['level'], 'info')

    def test_token_days_left(self):
        rows, _ = self.rows(cloud=admin.summarize_cloud(cloud_raw(), TODAY))
        self.assertEqual(rows['token.days']['used'], 89)   # 89.5 days, rounded down by the second
        self.assertEqual(rows['token.days']['level'], 'good')

    def test_queue_pace_from_the_median(self):
        _, pace = self.rows(server=server_data())
        self.assertEqual(pace['waiting'], 10)
        self.assertEqual(pace['median_s'], 900)
        self.assertEqual(pace['eta_s'], 9000)
        self.assertAlmostEqual(pace['adds_gb'], 20.0)


class BoardCache(unittest.TestCase):
    def test_fresh_numbers_are_kept_and_a_failure_keeps_the_old_ones(self):
        calls, clock = [], [0.0]

        def good():
            calls.append(1)
            return {'n': len(calls)}
        board = admin.Board({'x': good}, {'x': 10}, clock=lambda: clock[0])
        self.assertEqual(board.section('x')['data'], {'n': 1})
        self.assertEqual(board.section('x')['data'], {'n': 1})
        clock[0] = 11
        self.assertEqual(board.section('x')['data'], {'n': 2})

        def bad():
            raise RuntimeError('ssh down')
        board.collect['x'] = bad
        held = board.section('x', fresh=True)
        self.assertFalse(held['ok'])
        self.assertIn('ssh down', held['error'])
        self.assertEqual(held['data'], {'n': 2})


class Page(unittest.TestCase):
    def test_only_local_host_names_are_served(self):
        admin.Handler.board = admin.Board({name: (lambda: {}) for name in admin.COLLECT})
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), admin.Handler)
        admin.Handler.port = httpd.server_port
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            base = f'http://127.0.0.1:{httpd.server_port}'
            with urllib.request.urlopen(base + '/api/state') as answer:
                doc = json.loads(answer.read())
            self.assertIn('limits', doc)
            forged = urllib.request.Request(base + '/api/state', headers={'Host': 'evil.example:80'})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(forged)
            self.assertEqual(caught.exception.code, 403)
        finally:
            httpd.shutdown()

    def test_github_names(self):
        self.assertEqual(admin.github_name('git@github.com:Alezx311/earthng.git'), 'Alezx311/earthng')
        self.assertEqual(admin.github_name('https://github.com/a/b'), 'a/b')
        self.assertIsNone(admin.github_name('/srv/earthng/repo.git'))


if __name__ == '__main__':
    unittest.main()
