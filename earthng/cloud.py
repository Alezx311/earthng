"""The Cloudflare side of EarthNG: the site, the downloads and the hub of edits.

What exists there is written down in cloud/: resources.json names the buckets, their download
domains and the databases, and cloud/hub holds the hub's Wrangler project. Nothing is made by
hand in the dashboard: `ensure` creates what resources.json names and is missing, and running it
again changes nothing.

The token never lives in the repository. It is read from the environment (CI) or from
~/.earthng/cloudflare.env (EARTHNG_CLOUD_ENV names another file):

    CLOUDFLARE_API_TOKEN=...
    CLOUDFLARE_ACCOUNT_ID=...

A build server holds no token of the account. It gets a key of R2's S3 API that reaches the objects
of the download bucket and nothing else (R2 > Manage API tokens > Object Read & Write, that one
bucket), in ~/.earthng/r2.env (EARTHNG_R2_ENV names another file):

    R2_ACCESS_KEY_ID=...
    R2_SECRET_ACCESS_KEY=...
    CLOUDFLARE_ACCOUNT_ID=...

`store()` gives whichever of the two this machine has: the bucket key first, the token otherwise.
put, fetch and listing work with both.

python earthng/cloud.py check                     what this machine reaches the bucket with, tried
python earthng/cloud.py status                    what is declared and what exists
python earthng/cloud.py ensure [--dry]            create what is missing
python earthng/cloud.py put FILE KEY [--cache immutable|index|SECONDS] [--bucket NAME]
python earthng/cloud.py wrangler hub d1 list      wrangler in cloud/hub with the token set
"""
import argparse
import datetime
import hashlib
import hmac
import json
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
CLOUD = ROOT / 'cloud'
API = 'https://api.cloudflare.com/client/v4'
ENV_FILE = Path.home() / '.earthng' / 'cloudflare.env'
KEYS = ('CLOUDFLARE_API_TOKEN', 'CLOUDFLARE_ACCOUNT_ID')
R2_ENV_FILE = Path.home() / '.earthng' / 'r2.env'
R2_KEYS = ('R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'CLOUDFLARE_ACCOUNT_ID')
R2_HOST = '{account}.r2.cloudflarestorage.com'
EMPTY_SHA256 = hashlib.sha256(b'').hexdigest()
# A file above PART goes up in parts of that size (S3 multipart): one request holds 5 GB at most, a
# country can be more, and a part that failed is sent again alone.
PART = 64 << 20
TRIES = 4
AGENT = 'earthng-cloud/1'
# A file whose name carries its hash never changes: a year, and no revalidation. The index is the
# one name that is rewritten, so it is the one that must stay fresh.
CACHE = {'immutable': 'public, max-age=31536000, immutable', 'index': 'public, max-age=60'}
# By default the edge caches by file extension, and .json is not on its list: without a rule every
# read of the index would go to the bucket.
CACHE_PHASE = 'http_request_cache_settings'
NO_RULESET = 10003
RULE_KEYS = ('ref', 'expression', 'description', 'action', 'action_parameters', 'enabled')
AUTH = 10000
PERMISSION = {'bucket': 'Account, Workers R2 Storage, Edit', 'domain': 'Account, Workers R2 Storage, Edit',
              'database': 'Account, D1, Edit', 'cache': 'Zone, Cache Rules, Edit',
              'cors': 'Account, Workers R2 Storage, Edit'}
TYPES = {'.zip': 'application/zip', '.json': 'application/json', '.txt': 'text/plain; charset=utf-8'}


class CloudError(Exception):
    def __init__(self, text, codes=(), status=None):
        super().__init__(text)
        self.codes = tuple(codes)
        self.status = status


def parse_env(text):
    """NAME=value lines of an env file. Blank lines and # comments are skipped, quotes dropped."""
    found = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        name, value = line.split('=', 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        found[name.strip()] = value
    return found


def _read(keys, environ, path):
    found = {}
    if path.is_file():
        found = parse_env(path.read_text(encoding='utf-8-sig'))
    for key in keys:
        if environ.get(key):
            found[key] = environ[key]
    return {key: found[key] for key in keys if found.get(key)}


def credentials(environ=None, path=None):
    """The token and the account: the environment first, then the env file."""
    environ = os.environ if environ is None else environ
    path = Path(path or environ.get('EARTHNG_CLOUD_ENV') or ENV_FILE)
    found = _read(KEYS, environ, path)
    missing = [key for key in KEYS if key not in found]
    if missing:
        raise CloudError(f'{", ".join(missing)} not set: put them in {path} or in the environment')
    return found


def bucket_key(environ=None, path=None):
    """The bucket key of a build server, or None where there is none. Half a key is an error: a
    server must not fall back to a token it should not hold."""
    environ = os.environ if environ is None else environ
    path = Path(path or environ.get('EARTHNG_R2_ENV') or R2_ENV_FILE)
    found = _read(R2_KEYS, environ, path)
    if not any(key in found for key in R2_KEYS[:2]):
        return None
    missing = [key for key in R2_KEYS if key not in found]
    if missing:
        raise CloudError(f'{", ".join(missing)} not set: put them in {path} or in the environment')
    return found


def store(environ=None, path=None, token_path=None):
    """What reads and writes the download bucket on this machine: S3 with the bucket key of a build
    server when there is one, the account's Api with a developer's token otherwise."""
    key = bucket_key(environ, path)
    return S3(key) if key else Api(credentials(environ, token_path))


class Api:
    def __init__(self, creds, opener=None):
        self.token = creds['CLOUDFLARE_API_TOKEN']
        self.account = creds['CLOUDFLARE_ACCOUNT_ID']
        self.open = opener or urllib.request.urlopen

    def call(self, method, path, body=None, data=None, headers=None, timeout=120, plain=False, whole=False):
        """One request. `path` starts at the API root; {account} is filled in. A JSON `body` or
        raw `data` (bytes or an open file, with Content-Length in `headers`). `plain` returns the
        answer's bytes (an object's content), `whole` the answer with its paging beside the result."""
        url = API + path.format(account=self.account)
        head = {'Authorization': f'Bearer {self.token}', 'User-Agent': AGENT}
        if body is not None:
            data = json.dumps(body).encode()
            head['Content-Type'] = 'application/json'
        head.update(headers or {})
        request = urllib.request.Request(url, data=data, method=method, headers=head)
        try:
            with self.open(request, timeout=timeout) as answer:
                text = answer.read()
        except urllib.error.HTTPError as error:
            text = error.read()
            raise CloudError(f'{method} {path}: HTTP {error.code}: {_errors(text)}', _codes(text), error.code) from None
        if plain:
            return text
        doc = json.loads(text) if text else {}
        if isinstance(doc, dict) and doc.get('success') is False:
            raise CloudError(f'{method} {path}: {_errors(text)}', _codes(text))
        if whole:
            return doc
        return doc.get('result') if isinstance(doc, dict) else doc


class S3:
    """R2 through its S3 API, signed with a bucket key (AWS Signature Version 4, region `auto`).
    Only what publishing needs: one object in, one object out, the keys under a prefix."""

    def __init__(self, creds, opener=None, clock=None, host=None, region='auto'):
        self.key = creds['R2_ACCESS_KEY_ID']
        self.secret = creds['R2_SECRET_ACCESS_KEY']
        self.host = host or R2_HOST.format(account=creds['CLOUDFLARE_ACCOUNT_ID'])
        self.region = region
        self.open = opener or urllib.request.urlopen
        self.clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))

    def signed(self, method, path, query, headers, digest):
        """The headers of one request with its Authorization. `path` and `query` are already
        percent-encoded, `headers` are the ones to sign beside host and the two x-amz ones."""
        now = self.clock()
        stamp, day = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
        head = {name.lower(): ' '.join(str(value).split()) for name, value in headers.items()}
        head.update({'host': self.host, 'x-amz-content-sha256': digest, 'x-amz-date': stamp})
        names = ';'.join(sorted(head))
        request = '\n'.join([method, path, query, ''.join(f'{name}:{head[name]}\n' for name in sorted(head)),
                             names, digest])
        scope = f'{day}/{self.region}/s3/aws4_request'
        text = '\n'.join(['AWS4-HMAC-SHA256', stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
        key = ('AWS4' + self.secret).encode()
        for part in (day, self.region, 's3', 'aws4_request'):
            key = hmac.new(key, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
        head['authorization'] = (f'AWS4-HMAC-SHA256 Credential={self.key}/{scope}, SignedHeaders={names}, '
                                 f'Signature={signature}')
        del head['host']   # urllib writes it from the address
        return head

    def call(self, method, bucket, key='', query=None, data=None, headers=None, digest=EMPTY_SHA256,
             length=None, timeout=120, head=False):
        """One request; the answer's bytes (`head`: the bytes and the answer's headers). `data` is
        bytes or an open file with its `length` and the sha256 of what it holds in `digest`."""
        path = '/' + urllib.parse.quote(bucket, safe='') + ('/' + urllib.parse.quote(key, safe='/-_.~') if key else '')
        asked = '&'.join(f'{urllib.parse.quote(str(k), safe="-_.~")}={urllib.parse.quote(str(v), safe="-_.~")}'
                         for k, v in sorted((query or {}).items()))
        sent = self.signed(method, path, asked, headers or {}, digest)
        sent['User-Agent'] = AGENT
        if length is not None:
            sent['Content-Length'] = str(length)
        url = f'https://{self.host}{path}' + (f'?{asked}' if asked else '')
        request = urllib.request.Request(url, data=data, method=method, headers=sent)
        what = f'{method} s3://{bucket}/{key}'
        try:
            with self.open(request, timeout=timeout) as answer:
                text = answer.read()
                return (text, dict(answer.headers.items())) if head else text
        except urllib.error.HTTPError as error:
            raise CloudError(f'{what}: HTTP {error.code}: {_s3_error(error.read())}', (), error.code) from None

    def put(self, bucket, key, source, headers):
        if isinstance(source, (bytes, bytearray)):
            data = bytes(source)
            self.call('PUT', bucket, key, data=data, headers=headers, digest=hashlib.sha256(data).hexdigest(),
                      length=len(data))
            return len(data)
        path = Path(source)
        size, digest = path.stat().st_size, hashlib.sha256()
        if size > PART:
            return self.put_parts(bucket, key, path, headers)
        with open(path, 'rb') as handle:
            for block in iter(lambda: handle.read(1 << 20), b''):
                digest.update(block)
            handle.seek(0)
            self.call('PUT', bucket, key, data=handle, headers=headers, digest=digest.hexdigest(), length=size,
                      timeout=3600)
        return size

    def put_parts(self, bucket, key, path, headers, part=None, sleep=time.sleep):
        """A large file in parts. A part that fails is tried again; an upload that cannot be
        finished is called off, so the bucket keeps no half of it."""
        part = part or PART
        opened = ElementTree.fromstring(self.call('POST', bucket, key, query={'uploads': ''}, headers=headers))
        upload = next(node.text for node in opened if node.tag.rsplit('}', 1)[-1] == 'UploadId')
        size, done = Path(path).stat().st_size, []
        try:
            with open(path, 'rb') as handle:
                number = 0
                while True:
                    data = handle.read(part)
                    if not data:
                        break
                    number += 1
                    for attempt in range(TRIES):
                        try:
                            _, answer = self.call('PUT', bucket, key, query={'partNumber': number, 'uploadId': upload},
                                                  data=data, digest=hashlib.sha256(data).hexdigest(),
                                                  length=len(data), timeout=1800, head=True)
                            break
                        except (CloudError, OSError) as error:
                            status = getattr(error, 'status', None)
                            if attempt == TRIES - 1 or (status is not None and status < 500 and status != 429):
                                raise
                            sleep(5 * (attempt + 1))
                    tag = next((value for name, value in answer.items() if name.lower() == 'etag'), '')
                    done.append((number, tag))
            body = ('<CompleteMultipartUpload>' + ''.join(
                f'<Part><PartNumber>{n}</PartNumber><ETag>{tag}</ETag></Part>' for n, tag in done)
                + '</CompleteMultipartUpload>').encode()
            self.call('POST', bucket, key, query={'uploadId': upload}, data=body,
                      digest=hashlib.sha256(body).hexdigest(), length=len(body), timeout=600)
        except BaseException:
            try:
                self.call('DELETE', bucket, key, query={'uploadId': upload})
            except (CloudError, OSError):
                pass
            raise
        return size

    def fetch(self, bucket, key):
        try:
            return self.call('GET', bucket, key, timeout=600)
        except CloudError as error:
            if error.status == 404:
                return None
            raise

    def listing(self, bucket, prefix=''):
        found, token = {}, None
        while True:
            query = {'list-type': '2', 'prefix': prefix, 'max-keys': '1000'}
            if token:
                query['continuation-token'] = token
            root = ElementTree.fromstring(self.call('GET', bucket, query=query))
            tag = lambda node, name: next((child.text or '' for child in node if child.tag.rsplit('}', 1)[-1] == name), '')
            for node in root:
                if node.tag.rsplit('}', 1)[-1] == 'Contents':
                    found[tag(node, 'Key')] = int(tag(node, 'Size') or 0)
            token = tag(root, 'NextContinuationToken')
            if tag(root, 'IsTruncated') != 'true' or not token:
                return found


def _s3_error(text):
    """Code and message of an S3 error document; never anything of the request."""
    try:
        root = ElementTree.fromstring(text)
        parts = {child.tag.rsplit('}', 1)[-1]: (child.text or '') for child in root}
        return f'{parts.get("Code", "")} {parts.get("Message", "")}'.strip()[:300]
    except ElementTree.ParseError:
        return text[:200].decode('utf-8', 'replace') if isinstance(text, bytes) else str(text)[:200]


def _errors(text):
    try:
        doc = json.loads(text)
        return '; '.join(f'{e.get("code")} {e.get("message")}' for e in doc.get('errors') or []) or text[:300]
    except (ValueError, AttributeError):
        return (text[:300].decode('utf-8', 'replace') if isinstance(text, bytes) else str(text)[:300])


def _codes(text):
    try:
        return [e.get('code') for e in json.loads(text).get('errors') or []]
    except (ValueError, AttributeError):
        return []


def resources(path=None):
    return json.loads(Path(path or CLOUD / 'resources.json').read_text(encoding='utf-8'))


def state(api, wanted):
    """What of the declared resources exists now."""
    zones = api.call('GET', '/zones?name=' + urllib.parse.quote(wanted['zone'])) or []
    buckets = {b['name'] for b in (api.call('GET', '/accounts/{account}/r2/buckets') or {}).get('buckets', [])}
    domains = {}
    for bucket in wanted.get('buckets', []):
        if bucket['name'] in buckets:
            listed = api.call('GET', f'/accounts/{{account}}/r2/buckets/{bucket["name"]}/domains/custom') or {}
            domains[bucket['name']] = {d['domain']: d for d in listed.get('domains', [])}
    databases = {d['name']: d['uuid'] for d in api.call('GET', '/accounts/{account}/d1/database?per_page=100') or []}
    cors = {}
    for bucket in wanted.get('buckets', []):
        if bucket.get('cors') and bucket['name'] in buckets:
            try:
                cors[bucket['name']] = (api.call('GET', f'/accounts/{{account}}/r2/buckets/{bucket["name"]}/cors')
                                        or {}).get('rules') or []
            except CloudError as error:
                if error.status != 404:   # a bucket that never had a policy
                    raise
                cors[bucket['name']] = []
    zone = zones[0]['id'] if zones else None
    rules = []
    if zone and any(b.get('cache') for b in wanted.get('buckets', [])):
        try:
            rules = (api.call('GET', f'/zones/{zone}/rulesets/phases/{CACHE_PHASE}/entrypoint') or {}).get('rules') or []
        except CloudError as error:
            if NO_RULESET not in error.codes:  # a zone that never had a cache rule has no ruleset yet
                raise
    return {'zone': zone, 'buckets': buckets, 'domains': domains, 'databases': databases, 'rules': rules,
            'cors': cors}


def cors_rules(origins):
    """Any page of these origins may read the bucket's files: the downloads are public, and the
    site lists them from index.json."""
    return [{'allowed': {'origins': list(origins), 'methods': ['GET', 'HEAD'], 'headers': ['range']},
             'exposeHeaders': ['Content-Length', 'Content-Range', 'ETag'], 'maxAgeSeconds': 86400}]


def cache_ref(domain):
    return 'earthng_cache_' + domain.replace('.', '_').replace('-', '_')


def cache_rule(domain):
    """Every file of the domain is kept at the edge and in a browser for as long as the file itself
    says. Both are named: left out, the zone's own browser time (four hours) replaces any shorter
    one, and a page would read an index that is hours old (seen 10.12)."""
    return {'ref': cache_ref(domain), 'expression': f'(http.host eq "{domain}")',
            'description': f'EarthNG: cache every download of {domain} for as long as the file says',
            'action': 'set_cache_settings', 'enabled': True,
            'action_parameters': {'cache': True, 'edge_ttl': {'mode': 'respect_origin'},
                                  'browser_ttl': {'mode': 'respect_origin'}}}


def plan(wanted, have):
    """The steps from what exists to what is declared, in the order to run them. Nothing here
    deletes: a resource that is no longer declared is left for a person to remove."""
    steps = []
    if not have.get('zone'):
        raise CloudError(f'zone {wanted["zone"]} is not in this account')
    for bucket in wanted.get('buckets', []):
        name = bucket['name']
        if name not in have['buckets']:
            steps.append({'do': 'bucket', 'name': name, 'location': bucket.get('location')})
        domain = bucket.get('domain')
        if domain and domain not in have['domains'].get(name, {}):
            steps.append({'do': 'domain', 'bucket': name, 'domain': domain, 'zone': have['zone']})
        if domain and bucket.get('cache'):
            mine = next((r for r in have.get('rules', []) if r.get('ref') == cache_ref(domain)), None)
            if not mine or mine.get('action_parameters') != cache_rule(domain)['action_parameters']:
                steps.append({'do': 'cache', 'domain': domain, 'zone': have['zone'], 'rules': have.get('rules', [])})
        if bucket.get('cors') and (have.get('cors') or {}).get(name) != cors_rules(bucket['cors']):
            steps.append({'do': 'cors', 'bucket': name, 'rules': cors_rules(bucket['cors'])})
    for database in wanted.get('databases', []):
        if database['name'] not in have['databases']:
            steps.append({'do': 'database', 'name': database['name'], 'location': database.get('location')})
    return steps


def apply(api, step):
    if step['do'] == 'bucket':
        body = {'name': step['name']}
        if step.get('location'):
            body['locationHint'] = step['location']
        api.call('POST', '/accounts/{account}/r2/buckets', body)
    elif step['do'] == 'domain':
        api.call('POST', f'/accounts/{{account}}/r2/buckets/{step["bucket"]}/domains/custom',
                 {'domain': step['domain'], 'zoneId': step['zone'], 'enabled': True, 'minTLS': '1.2'})
    elif step['do'] == 'cache':
        # The phase holds one list of rules and a write replaces it whole: the rules already there
        # (ours for another domain, or one made by hand) go back in front of the new one.
        rule = cache_rule(step['domain'])
        kept = [{k: r[k] for k in RULE_KEYS if k in r} for r in step['rules'] if r.get('ref') != rule['ref']]
        api.call('PUT', f'/zones/{step["zone"]}/rulesets/phases/{CACHE_PHASE}/entrypoint', {'rules': kept + [rule]})
    elif step['do'] == 'cors':
        api.call('PUT', f'/accounts/{{account}}/r2/buckets/{step["bucket"]}/cors', {'rules': step['rules']})
    elif step['do'] == 'database':
        body = {'name': step['name']}
        if step.get('location'):
            body['primary_location_hint'] = step['location']
        api.call('POST', '/accounts/{account}/d1/database', body)
    else:
        raise CloudError(f'unknown step {step["do"]!r}')


def describe(step):
    if step['do'] == 'bucket':
        return f'create bucket {step["name"]} ({step.get("location") or "automatic"})'
    if step['do'] == 'domain':
        return f'serve bucket {step["bucket"]} at {step["domain"]}'
    if step['do'] == 'cache':
        return f'cache every file of {step["domain"]} at the edge'
    if step['do'] == 'cors':
        return f'let pages of {", ".join(step["rules"][0]["allowed"]["origins"])} read bucket {step["bucket"]}'
    return f'create database {step["name"]} ({step.get("location") or "automatic"})'


def cache_control(value):
    """`immutable`, `index` or a number of seconds."""
    if value in CACHE:
        return CACHE[value]
    seconds = int(value)
    if seconds < 0:
        raise ValueError('cache seconds must not be negative')
    return f'public, max-age={seconds}'


def as_s3(api):
    """A developer's token as a key of the S3 API (its id, and the sha256 of its value: so R2
    derives one from the other), for what the REST API does not take: a file in parts."""
    if isinstance(api, S3):
        return api
    if not getattr(api, '_s3', None):
        ident = api.call('GET', '/user/tokens/verify')['id']
        api._s3 = S3({'R2_ACCESS_KEY_ID': ident, 'R2_SECRET_ACCESS_KEY': hashlib.sha256(api.token.encode()).hexdigest(),
                      'CLOUDFLARE_ACCOUNT_ID': api.account})
    return api._s3


def content_type(key):
    suffix = Path(key).suffix.lower()
    return TYPES.get(suffix) or mimetypes.guess_type(key)[0] or 'application/octet-stream'


def put(api, bucket, key, source, cache):
    """One file (a path) or bytes into a bucket under `key`, with the cache rule the download
    domain will serve."""
    headers = {'Content-Type': content_type(key), 'Cache-Control': cache_control(cache)}
    if isinstance(api, S3):
        return api.put(bucket, key, source, headers)
    target = f'/accounts/{{account}}/r2/buckets/{bucket}/objects/{urllib.parse.quote(key)}'
    if isinstance(source, (bytes, bytearray)):
        api.call('PUT', target, data=bytes(source), headers=dict(headers, **{'Content-Length': str(len(source))}))
        return len(source)
    path = Path(source)
    size = path.stat().st_size
    if size > PART and isinstance(api, Api):
        return as_s3(api).put(bucket, key, path, headers)
    with open(path, 'rb') as handle:
        api.call('PUT', target, data=handle, headers=dict(headers, **{'Content-Length': str(size)}), timeout=3600)
    return size


def fetch(api, bucket, key):
    """An object's bytes, or None when the bucket has no such key. Read through the API, not the
    download domain: the edge may still hold the copy from a minute ago."""
    if isinstance(api, S3):
        return api.fetch(bucket, key)
    try:
        return api.call('GET', f'/accounts/{{account}}/r2/buckets/{bucket}/objects/{urllib.parse.quote(key)}',
                        plain=True, timeout=600)
    except CloudError as error:
        if error.status == 404:
            return None
        raise


def _epoch(text):
    """Seconds since the epoch of a store's time stamp ('2026-12-10T12:00:00.000Z'); None when unreadable."""
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(text).strip().replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def uploaded(api, bucket, prefix=''):
    """{key: seconds since the epoch when the object was written} of the objects under a prefix;
    None for an object whose time the store did not say."""
    found = {}
    if isinstance(api, S3):
        token = None
        while True:
            query = {'list-type': '2', 'prefix': prefix, 'max-keys': '1000'}
            if token:
                query['continuation-token'] = token
            root = ElementTree.fromstring(api.call('GET', bucket, query=query))
            tag = lambda node, name: next((child.text or '' for child in node if child.tag.rsplit('}', 1)[-1] == name), '')
            for node in root:
                if node.tag.rsplit('}', 1)[-1] == 'Contents':
                    found[tag(node, 'Key')] = _epoch(tag(node, 'LastModified'))
            token = tag(root, 'NextContinuationToken')
            if tag(root, 'IsTruncated') != 'true' or not token:
                return found
    cursor = None
    while True:
        query = {'prefix': prefix, 'per_page': '1000'}
        if cursor:
            query['cursor'] = cursor
        doc = api.call('GET', f'/accounts/{{account}}/r2/buckets/{bucket}/objects?' + urllib.parse.urlencode(query),
                       whole=True)
        for item in doc.get('result') or []:
            found[item['key']] = _epoch(item.get('uploaded') or item.get('last_modified') or '')
        info = doc.get('result_info') or {}
        cursor = info.get('cursor')
        if not cursor or not info.get('is_truncated'):
            return found


def delete(api, bucket, key):
    """One object out of a bucket. A key that is not there is not an error: a prune that broke
    off is run again."""
    try:
        if isinstance(api, S3):
            api.call('DELETE', bucket, key)
        else:
            api.call('DELETE', f'/accounts/{{account}}/r2/buckets/{bucket}/objects/{urllib.parse.quote(key)}')
    except CloudError as error:
        if error.status != 404:
            raise


def listing(api, bucket, prefix=''):
    """{key: size} of the objects under a prefix."""
    if isinstance(api, S3):
        return api.listing(bucket, prefix)
    found, cursor = {}, None
    while True:
        query = {'prefix': prefix, 'per_page': '1000'}
        if cursor:
            query['cursor'] = cursor
        doc = api.call('GET', f'/accounts/{{account}}/r2/buckets/{bucket}/objects?' + urllib.parse.urlencode(query),
                       whole=True)
        for item in doc.get('result') or []:
            found[item['key']] = item.get('size')
        info = doc.get('result_info') or {}
        cursor = info.get('cursor')
        if not cursor or not info.get('is_truncated'):
            return found


def d1_rows(api, name, sql):
    """The rows one statement gives in the database called `name`."""
    found = {d['name']: d['uuid'] for d in api.call('GET', '/accounts/{account}/d1/database?per_page=100') or []}
    if name not in found:
        raise CloudError(f'no database {name}')
    answer = api.call('POST', f'/accounts/{{account}}/d1/database/{found[name]}/query', {'sql': sql}) or []
    return (answer[0].get('results') or []) if answer else []


def check(environ=None):
    """What this machine reaches the download bucket with, tried: the index read, the packs counted.
    Nothing is written."""
    api = store(environ)
    bucket = resources()['buckets'][0]['name']
    index = fetch(api, bucket, 'index.json')
    count = len(json.loads(index).get('countries') or []) if index else 0
    held = len(listing(api, bucket, 'packs/'))
    kind = 'the bucket key' if isinstance(api, S3) else "the account's token"
    return f'{bucket} through {kind}: the index names {count} maps, {held} objects under packs/'


def wrangler(creds, project, args):
    """wrangler from cloud/node_modules, run inside cloud/<project> with the token in its environment."""
    folder = CLOUD / project
    if not folder.is_dir():
        raise CloudError(f'no project {folder}')
    tool = CLOUD / 'node_modules' / '.bin' / ('wrangler.cmd' if os.name == 'nt' else 'wrangler')
    if not tool.exists():
        raise CloudError(f'{tool} is missing: run "npm ci" in {CLOUD}')
    environ = dict(os.environ, **creds)
    return subprocess.call([str(tool), *args], cwd=folder, env=environ)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    sub.add_parser('check')
    ensure = sub.add_parser('ensure')
    ensure.add_argument('--dry', action='store_true')
    upload = sub.add_parser('put')
    upload.add_argument('file')
    upload.add_argument('key')
    upload.add_argument('--bucket')
    upload.add_argument('--cache', default='immutable')
    tool = sub.add_parser('wrangler')
    tool.add_argument('project')
    tool.add_argument('args', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    try:
        if args.command == 'check':
            print(check())
            return 0
        creds = credentials()
        if args.command == 'wrangler':
            return wrangler(creds, args.project, args.args)
        api = Api(creds)
        wanted = resources()
        if args.command == 'put':
            bucket = args.bucket or wanted['buckets'][0]['name']
            size = put(api, bucket, args.key, args.file, args.cache)
            print(f'{bucket}/{args.key}: {size} bytes')
            return 0
        have = state(api, wanted)
        steps = plan(wanted, have)
        if args.command == 'status':
            print(json.dumps({'zone': have['zone'], 'buckets': sorted(have['buckets']),
                              'domains': {b: {d: v.get('status') for d, v in ds.items()}
                                          for b, ds in have['domains'].items()},
                              'databases': have['databases'],
                              'missing': [describe(s) for s in steps]}, indent=2))
            return 0
        failed = 0
        for step in steps:
            print(('would ' if args.dry else '') + describe(step))
            if not args.dry:
                try:
                    apply(api, step)
                except CloudError as error:
                    # One step the token may not do must not hide the others: say why and go on.
                    failed += 1
                    hint = f' (the token lacks: {PERMISSION[step["do"]]})' if AUTH in error.codes else ''
                    print(f'  failed: {error}{hint}', file=sys.stderr)
        if not steps:
            print('nothing to do')
        return 1 if failed else 0
    except CloudError as error:
        print(f'cloud: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
