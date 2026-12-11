import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

import cloud


class Answer:
    def __init__(self, doc):
        self.text = json.dumps(doc).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.text


class Fake:
    """An opener that records the requests and answers each from a list."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.seen = []

    def __call__(self, request, timeout=None):
        self.seen.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Answer(answer)


CREDS = {'CLOUDFLARE_API_TOKEN': 'secret-token', 'CLOUDFLARE_ACCOUNT_ID': 'acc'}
WANTED = {'zone': 'example.org',
          'buckets': [{'name': 'packs', 'location': 'weur', 'domain': 'dl.example.org'}],
          'databases': [{'name': 'hub', 'location': 'weur'}]}


class EnvFile(unittest.TestCase):
    def test_lines_comments_quotes_and_windows_endings(self):
        text = '# the token\r\nCLOUDFLARE_API_TOKEN="abc=def"\r\n\r\nCLOUDFLARE_ACCOUNT_ID = 123 \r\nnoise\r\n'
        self.assertEqual(cloud.parse_env(text), {'CLOUDFLARE_API_TOKEN': 'abc=def', 'CLOUDFLARE_ACCOUNT_ID': '123'})

    def test_the_environment_wins_over_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cloudflare.env'
            path.write_text('CLOUDFLARE_API_TOKEN=file\nCLOUDFLARE_ACCOUNT_ID=acc\n', encoding='utf-8')
            found = cloud.credentials({'CLOUDFLARE_API_TOKEN': 'ci'}, path)
        self.assertEqual(found, {'CLOUDFLARE_API_TOKEN': 'ci', 'CLOUDFLARE_ACCOUNT_ID': 'acc'})

    def test_a_missing_key_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(cloud.CloudError) as raised:
                cloud.credentials({}, Path(folder) / 'none.env')
        self.assertIn('CLOUDFLARE_API_TOKEN', str(raised.exception))


class Plan(unittest.TestCase):
    def test_an_empty_account_gets_everything_in_order(self):
        have = {'zone': 'z1', 'buckets': set(), 'domains': {}, 'databases': {}}
        steps = cloud.plan(WANTED, have)
        self.assertEqual([s['do'] for s in steps], ['bucket', 'domain', 'database'])
        self.assertEqual(steps[1], {'do': 'domain', 'bucket': 'packs', 'domain': 'dl.example.org', 'zone': 'z1'})

    def test_what_exists_is_left_alone(self):
        have = {'zone': 'z1', 'buckets': {'packs', 'someone-elses'},
                'domains': {'packs': {'dl.example.org': {}}}, 'databases': {'hub': 'uuid', 'other': 'u2'}}
        self.assertEqual(cloud.plan(WANTED, have), [])

    def test_a_bucket_without_its_domain_gets_only_the_domain(self):
        have = {'zone': 'z1', 'buckets': {'packs'}, 'domains': {'packs': {}}, 'databases': {'hub': 'uuid'}}
        self.assertEqual([s['do'] for s in cloud.plan(WANTED, have)], ['domain'])

    def test_a_cached_domain_gets_its_rule_once_and_keeps_the_rules_already_there(self):
        wanted = {'zone': 'example.org', 'buckets': [{'name': 'packs', 'domain': 'dl.example.org', 'cache': True}]}
        mine = {'id': 'r1', 'version': '3', 'ref': 'by_hand', 'expression': 'true', 'action': 'set_cache_settings',
                'action_parameters': {'cache': False}}
        have = {'zone': 'z1', 'buckets': {'packs'}, 'domains': {'packs': {'dl.example.org': {}}}, 'databases': {},
                'rules': [mine]}
        steps = cloud.plan(wanted, have)
        self.assertEqual([s['do'] for s in steps], ['cache'])
        fake = Fake([{'success': True, 'result': {}}])
        cloud.apply(cloud.Api(CREDS, fake), steps[0])
        sent = json.loads(fake.seen[0].data)
        self.assertEqual(fake.seen[0].get_method(), 'PUT')
        self.assertTrue(fake.seen[0].full_url.endswith('/zones/z1/rulesets/phases/http_request_cache_settings/entrypoint'))
        self.assertEqual([r['ref'] for r in sent['rules']], ['by_hand', 'earthng_cache_dl_example_org'])
        self.assertNotIn('id', sent['rules'][0])
        self.assertEqual(sent['rules'][1]['expression'], '(http.host eq "dl.example.org")')
        self.assertEqual(sent['rules'][1]['action_parameters'], {
            'cache': True, 'edge_ttl': {'mode': 'respect_origin'}, 'browser_ttl': {'mode': 'respect_origin'}})
        have['rules'].append(sent['rules'][1])
        self.assertEqual(cloud.plan(wanted, have), [])
        # a rule of ours written before the times were named is replaced, not doubled
        have['rules'][1] = dict(sent['rules'][1], action_parameters={'cache': True})
        steps = cloud.plan(wanted, have)
        self.assertEqual([s['do'] for s in steps], ['cache'])
        fake = Fake([{'success': True, 'result': {}}])
        cloud.apply(cloud.Api(CREDS, fake), steps[0])
        again = json.loads(fake.seen[0].data)['rules']
        self.assertEqual([r['ref'] for r in again], ['by_hand', 'earthng_cache_dl_example_org'])
        self.assertIn('browser_ttl', again[1]['action_parameters'])

    def test_a_bucket_pages_may_read_gets_its_policy_once(self):
        wanted = {'zone': 'example.org', 'buckets': [{'name': 'packs', 'cors': ['*']}]}
        have = {'zone': 'z1', 'buckets': {'packs'}, 'domains': {}, 'databases': {}, 'cors': {'packs': []}}
        steps = cloud.plan(wanted, have)
        self.assertEqual([s['do'] for s in steps], ['cors'])
        self.assertEqual(steps[0]['rules'][0]['allowed'], {'origins': ['*'], 'methods': ['GET', 'HEAD'], 'headers': ['range']})
        fake = Fake([{'success': True, 'result': {}}])
        cloud.apply(cloud.Api(CREDS, fake), steps[0])
        self.assertEqual(fake.seen[0].get_method(), 'PUT')
        self.assertTrue(fake.seen[0].full_url.endswith('/accounts/acc/r2/buckets/packs/cors'))
        self.assertEqual(json.loads(fake.seen[0].data), {'rules': steps[0]['rules']})
        self.assertIn('packs', cloud.describe(steps[0]))
        have['cors']['packs'] = cloud.cors_rules(['*'])
        self.assertEqual(cloud.plan(wanted, have), [])

    def test_a_zone_without_a_cache_ruleset_reads_as_no_rules(self):
        wanted = {'zone': 'example.org', 'buckets': [{'name': 'packs', 'domain': 'dl.example.org', 'cache': True}]}
        body = io.BytesIO(json.dumps({'success': False, 'errors': [{'code': 10003, 'message': 'no entrypoint'}]}).encode())
        fake = Fake([
            {'success': True, 'result': [{'id': 'z1'}]},
            {'success': True, 'result': {'buckets': []}},
            {'success': True, 'result': []},
            urllib.error.HTTPError('https://x', 404, 'Not Found', {}, body),
        ])
        self.assertEqual(cloud.state(cloud.Api(CREDS, fake), wanted)['rules'], [])

    def test_a_zone_in_another_account_stops_the_plan(self):
        with self.assertRaises(cloud.CloudError):
            cloud.plan(WANTED, {'zone': None, 'buckets': set(), 'domains': {}, 'databases': {}})


class Calls(unittest.TestCase):
    def test_state_reads_zone_buckets_domains_and_databases(self):
        fake = Fake([
            {'success': True, 'result': [{'id': 'z1'}]},
            {'success': True, 'result': {'buckets': [{'name': 'packs'}]}},
            {'success': True, 'result': {'domains': [{'domain': 'dl.example.org', 'status': {'ssl': 'active'}}]}},
            {'success': True, 'result': [{'name': 'hub', 'uuid': 'u1'}]},
        ])
        have = cloud.state(cloud.Api(CREDS, fake), WANTED)
        self.assertEqual(have['zone'], 'z1')
        self.assertEqual(have['buckets'], {'packs'})
        self.assertIn('dl.example.org', have['domains']['packs'])
        self.assertEqual(have['databases'], {'hub': 'u1'})
        self.assertTrue(fake.seen[1].full_url.endswith('/accounts/acc/r2/buckets'))
        self.assertEqual(fake.seen[0].get_header('Authorization'), 'Bearer secret-token')

    def test_an_error_names_the_call_and_never_the_token(self):
        body = io.BytesIO(json.dumps({'success': False, 'errors': [{'code': 10000, 'message': 'Authentication error'}]}).encode())
        fake = Fake([urllib.error.HTTPError('https://x', 403, 'Forbidden', {}, body)])
        with self.assertRaises(cloud.CloudError) as raised:
            cloud.Api(CREDS, fake).call('GET', '/accounts/{account}/r2/buckets')
        text = str(raised.exception)
        self.assertIn('10000 Authentication error', text)
        self.assertIn('HTTP 403', text)
        self.assertNotIn('secret-token', text)

    def test_put_sends_the_file_with_its_type_and_cache_rule(self):
        fake = Fake([{'success': True, 'result': {}}])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'region.zip'
            path.write_bytes(b'PK' + b'\0' * 98)
            size = cloud.put(cloud.Api(CREDS, fake), 'packs', 'packs/uk/e0300-n500.abc.zip', path, 'immutable')
        request = fake.seen[0]
        self.assertEqual(size, 100)
        self.assertEqual(request.get_method(), 'PUT')
        self.assertTrue(request.full_url.endswith('/r2/buckets/packs/objects/packs/uk/e0300-n500.abc.zip'))
        self.assertEqual(request.get_header('Content-type'), 'application/zip')
        self.assertEqual(request.get_header('Cache-control'), 'public, max-age=31536000, immutable')
        self.assertEqual(request.get_header('Content-length'), '100')

    def test_cache_rules(self):
        self.assertEqual(cloud.cache_control('index'), 'public, max-age=60')
        self.assertEqual(cloud.cache_control('3600'), 'public, max-age=3600')
        with self.assertRaises(ValueError):
            cloud.cache_control('-1')


class BucketKey(unittest.TestCase):
    """A build server's key: R2's S3 API, signed as AWS documents it."""
    AWS = {'R2_ACCESS_KEY_ID': 'AKIAIOSFODNN7EXAMPLE', 'R2_SECRET_ACCESS_KEY': 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY',
           'CLOUDFLARE_ACCOUNT_ID': 'acc'}

    def s3(self, opener=None, **more):
        import datetime
        clock = lambda: datetime.datetime(2013, 5, 24, tzinfo=datetime.timezone.utc)
        return cloud.S3(self.AWS, opener=opener, clock=clock, **more)

    def test_signatures_match_the_examples_of_the_s3_reference(self):
        s3 = self.s3(host='examplebucket.s3.amazonaws.com', region='us-east-1')
        head = s3.signed('GET', '/test.txt', '', {'Range': 'bytes=0-9'}, cloud.EMPTY_SHA256)
        self.assertTrue(head['authorization'].endswith(
            'SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, '
            'Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41'), head['authorization'])
        head = s3.signed('GET', '/', 'max-keys=2&prefix=J', {}, cloud.EMPTY_SHA256)
        self.assertTrue(head['authorization'].endswith(
            'Signature=34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7'), head['authorization'])

    def test_put_fetch_and_listing_go_to_the_bucket_of_the_account(self):
        asked = []

        class Answer:
            def __init__(self, data):
                self.data = data

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return self.data

        pages = [b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>true</IsTruncated>'
                 b'<NextContinuationToken>t/2=</NextContinuationToken>'
                 b'<Contents><Key>packs/a/1.zip</Key><Size>7</Size></Contents></ListBucketResult>',
                 b'<ListBucketResult><IsTruncated>false</IsTruncated>'
                 b'<Contents><Key>packs/a/2 b.zip</Key><Size>9</Size></Contents></ListBucketResult>']

        def opener(request, timeout=None):
            body = request.data if isinstance(request.data, (bytes, type(None))) else request.data.read()
            asked.append((request.get_method(), request.full_url, dict(request.header_items()), body))
            if request.get_method() == 'GET' and 'list-type' in request.full_url:
                return Answer(pages.pop(0))
            if request.get_method() == 'GET':
                raise urllib.error.HTTPError(request.full_url, 404, 'Not Found', {}, io.BytesIO(
                    b'<Error><Code>NoSuchKey</Code><Message>The specified key does not exist.</Message></Error>'))
            return Answer(b'')

        s3 = self.s3(opener)
        with tempfile.TemporaryDirectory() as folder:
            pack = Path(folder) / 'p.zip'
            pack.write_bytes(b'zipzip')
            self.assertEqual(cloud.put(s3, 'packs', 'packs/a/p q.zip', pack, 'immutable'), 6)
        method, url, head, body = asked[0]
        self.assertEqual((method, url, body), ('PUT', 'https://acc.r2.cloudflarestorage.com/packs/packs/a/p%20q.zip', b'zipzip'))
        self.assertEqual(head['X-amz-content-sha256'], hashlib.sha256(b'zipzip').hexdigest())
        self.assertEqual((head['Content-type'], head['Cache-control'], head['Content-length']),
                         ('application/zip', 'public, max-age=31536000, immutable', '6'))
        self.assertIn('SignedHeaders=cache-control;content-type;host;x-amz-content-sha256;x-amz-date', head['Authorization'])
        self.assertIsNone(cloud.fetch(s3, 'packs', 'index.json'))
        self.assertEqual(cloud.listing(s3, 'packs', 'packs/a/'), {'packs/a/1.zip': 7, 'packs/a/2 b.zip': 9})
        self.assertIn('continuation-token=t%2F2%3D&list-type=2&max-keys=1000&prefix=packs%2Fa%2F', asked[-1][1])

    def test_a_large_file_goes_up_in_parts_and_a_failed_part_is_sent_again(self):
        asked, fails = [], [True]

        class Answer:
            def __init__(self, data, headers=None):
                self.data, self.headers = data, headers or {}

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return self.data

        def opener(request, timeout=None):
            url, method = request.full_url, request.get_method()
            body = request.data if isinstance(request.data, (bytes, type(None))) else request.data.read()
            asked.append((method, url.split('/', 3)[3], body))
            if method == 'POST' and url.endswith('?uploads='):
                return Answer(b'<InitiateMultipartUploadResult><UploadId>up1</UploadId></InitiateMultipartUploadResult>')
            if method == 'PUT' and 'partNumber=2' in url and fails and fails.pop():
                raise urllib.error.HTTPError(url, 503, 'Busy', {}, io.BytesIO(b'<Error><Code>SlowDown</Code></Error>'))
            if method == 'PUT':
                return Answer(b'', {'ETag': '"tag%s"' % url.split('partNumber=')[1].split('&')[0]})
            return Answer(b'<CompleteMultipartUploadResult/>')

        s3 = self.s3(opener)
        with tempfile.TemporaryDirectory() as folder:
            pack = Path(folder) / 'big.zip'
            pack.write_bytes(b'a' * 10 + b'b' * 10 + b'c' * 4)
            size = s3.put_parts('packs', 'packs/a/big.zip', pack, {'Content-Type': 'application/zip'}, part=10,
                                sleep=lambda _: None)
        self.assertEqual(size, 24)
        self.assertEqual([(m, u) for m, u, _ in asked], [
            ('POST', 'packs/packs/a/big.zip?uploads='),
            ('PUT', 'packs/packs/a/big.zip?partNumber=1&uploadId=up1'),
            ('PUT', 'packs/packs/a/big.zip?partNumber=2&uploadId=up1'),
            ('PUT', 'packs/packs/a/big.zip?partNumber=2&uploadId=up1'),
            ('PUT', 'packs/packs/a/big.zip?partNumber=3&uploadId=up1'),
            ('POST', 'packs/packs/a/big.zip?uploadId=up1')])
        self.assertEqual([b for _, _, b in asked[1:5]], [b'a' * 10, b'b' * 10, b'b' * 10, b'c' * 4])
        self.assertIn(b'<Part><PartNumber>3</PartNumber><ETag>"tag3"</ETag></Part>', asked[-1][2])

    def test_an_upload_that_cannot_be_finished_is_called_off(self):
        asked = []

        def opener(request, timeout=None):
            asked.append(request.get_method())
            if request.get_method() == 'POST':
                class Answer:
                    headers = {}
                    __enter__ = lambda self: self
                    __exit__ = lambda self, *_: False
                    read = lambda self: b'<R><UploadId>up1</UploadId></R>'
                return Answer()
            if request.get_method() == 'DELETE':
                raise urllib.error.HTTPError(request.full_url, 204, 'gone', {}, io.BytesIO(b''))
            raise urllib.error.HTTPError(request.full_url, 403, 'Forbidden', {}, io.BytesIO(
                b'<Error><Code>AccessDenied</Code><Message>no</Message></Error>'))

        with tempfile.TemporaryDirectory() as folder:
            pack = Path(folder) / 'big.zip'
            pack.write_bytes(b'x' * 30)
            with self.assertRaises(cloud.CloudError):
                self.s3(opener).put_parts('packs', 'k.zip', pack, {}, part=10, sleep=lambda _: None)
        self.assertEqual(asked, ['POST', 'PUT', 'DELETE'])

    def test_an_error_names_the_object_and_never_the_key(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 403, 'Forbidden', {}, io.BytesIO(
                b'<Error><Code>AccessDenied</Code><Message>Access Denied</Message></Error>'))

        with self.assertRaises(cloud.CloudError) as caught:
            cloud.put(self.s3(opener), 'packs', 'index.json', b'{}', 'index')
        self.assertIn('PUT s3://packs/index.json: HTTP 403: AccessDenied Access Denied', str(caught.exception))
        self.assertNotIn('wJalr', str(caught.exception))
        self.assertNotIn('AKIA', str(caught.exception))

    def test_a_machine_with_a_bucket_key_uses_it_and_never_looks_for_the_token(self):
        with tempfile.TemporaryDirectory() as folder:
            key = Path(folder) / 'r2.env'
            none = Path(folder) / 'none.env'
            self.assertIsNone(cloud.bucket_key({}, none))
            key.write_text('R2_ACCESS_KEY_ID=a\nR2_SECRET_ACCESS_KEY=b\nCLOUDFLARE_ACCOUNT_ID=c\n', encoding='utf-8')
            self.assertIsInstance(cloud.store({}, key, none), cloud.S3)
            token = Path(folder) / 'cloudflare.env'
            token.write_text('CLOUDFLARE_API_TOKEN=t\nCLOUDFLARE_ACCOUNT_ID=c\n', encoding='utf-8')
            self.assertIsInstance(cloud.store({}, none, token), cloud.Api)
            key.write_text('R2_ACCESS_KEY_ID=a\n', encoding='utf-8')
            with self.assertRaisesRegex(cloud.CloudError, 'R2_SECRET_ACCESS_KEY'):
                cloud.store({}, key, token)


class Declared(unittest.TestCase):
    def test_the_repository_declares_a_download_bucket_and_the_hub(self):
        wanted = cloud.resources()
        self.assertEqual(wanted['zone'], 'earthng.com')
        public = [b for b in wanted['buckets'] if 'domain' in b]
        self.assertTrue(public)
        self.assertTrue(all(b['domain'].endswith('.' + wanted['zone']) for b in public))
        # the hub's bucket is private: served only through the site's API, with no domain of its own
        hub = next(b for b in wanted['buckets'] if b['name'] == 'earthng-hub')
        self.assertNotIn('domain', hub)
        self.assertIn('earthng-hub', [d['name'] for d in wanted['databases']])


if __name__ == '__main__':
    unittest.main()
