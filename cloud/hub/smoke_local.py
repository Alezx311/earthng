"""The edits hub end to end against a local `wrangler dev` of the site (D1 and R2 simulated):
publish, retry, conflict, read, download and install, catalogue review, report, withdrawal.

    cd <EarthNG-site>; npx wrangler d1 execute earthng-hub --local --file <EarthNG>/cloud/hub/migrations/0001_edits.sql
    (and 0002_revisions.sql), then npx wrangler dev --local --port 8790
    python cloud/hub/smoke_local.py <EarthNG-site>

Never point it at the live hub: it makes authors, layers and a moderator.
"""
import json, os, subprocess, sys, tempfile, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'earthng'))
import hub_client as hc

HUB = os.environ.get('EARTHNG_LOCAL_HUB', 'http://127.0.0.1:8790/api/hub/v1/')
assert HUB.startswith('http://127.0.0.1') or HUB.startswith('http://localhost'), 'a local hub only'
SITE = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[3] / 'EarthNG-site')
tmp = Path(tempfile.mkdtemp())
keys = tmp / 'author.json'

def d1(sql):
    out = subprocess.run(f'npx wrangler d1 execute earthng-hub --local --json --command "{sql}"', cwd=SITE, shell=True,
                         capture_output=True, text=True, encoding='utf-8')
    assert out.returncode == 0, out.stderr[-800:]
    return json.loads(out.stdout)[0]['results']

def expect(status, fn, *a, **k):
    try:
        fn(*a, **k)
    except hc.HubError as e:
        assert e.status == status, (e.status, str(e))
        return e
    raise AssertionError(f'expected {status}')

slug = 'smoke-' + uuid.uuid4().hex[:8]
alias = hc.register('Smoke Tester', hub=HUB, path=keys)
key = hc.author_key(keys)
box = lambda lat, lon: [lat, lon, lat + 0.0001, lon + 0.0001]
layer = {'schema': 'earthng-edits-v1', 'title': 'Smoke', 'edits': [
    {'id': str(uuid.uuid4()), 'op': 'tag', 'target': {'kind': 'buildings', 'id': '200:0', 'at': [50.46, 30.345], 'box': box(50.46, 30.345)}, 'set': {'building:levels': '9'}},
    {'id': str(uuid.uuid4()), 'op': 'add', 'kind': 'buildings', 'tags': {'building': 'kiosk'},
     'ring': [[50.461, 30.346], [50.461, 30.3461], [50.4611, 30.3461]]},
    {'id': str(uuid.uuid4()), 'op': 'hide', 'target': {'kind': 'buildings', 'id': '8:0', 'at': [50.5, 31.49999], 'box': [50.4999, 31.4999, 50.5001, 31.50001]}},
]}
first = hc.publish(layer, slug, title='Smoke test', rights_confirmed=True, hub=HUB, key=key, base={'pack': 'ukraine'})
print('published', first)
again = hc.publish(layer, slug, title='Smoke test', rights_confirmed=True, hub=HUB, key=key)
assert again['revision'] == first['revision'] and again['again'], again
layer2 = dict(layer, edits=layer['edits'][:2])
e = expect(409, hc.publish, layer2, slug, title='Smoke test 2', rights_confirmed=True, hub=HUB, key=key, parent=None)
assert e.body.get('current') == first['revision']
second = hc.publish(layer2, slug, title='Smoke test 2', rights_confirmed=True, hub=HUB, key=key, parent=first['revision'])
print('second', second)
shown = hc.show(slug, hub=HUB)
assert shown['manifest']['revision'] == second['revision'] and shown['current']
assert len(shown['history']) == 2
m1 = hc.show(slug, first['revision'], hub=HUB)['manifest']
assert m1['coverage']['regions'] == ['e0300-n500', 'e0315-n500'], m1['coverage']
assert m1['coordinateOrder']['bounds'] == '[west, south, east, north]'
installed = hc.install(slug, first['revision'], tmp / 'user', hub=HUB)
print('installed', installed, installed.stat().st_size)
rows = d1(f"SELECT COUNT(*) AS n FROM revision_edits re JOIN revisions r ON r.id = re.revision_id JOIN layers l ON l.id = r.layer_id WHERE l.slug = '{slug}'")
assert rows[0]['n'] == 5, rows   # 3 + 2: the same edit uuids kept in both revisions
regions = d1(f"SELECT COUNT(*) AS n FROM edit_regions er JOIN revisions r ON r.id = er.revision_id WHERE r.public_id = '{first['revision']}'")
assert regions[0]['n'] == 4, regions  # the border edit is indexed under two regions
# another author cannot write this layer
other = tmp / 'other.json'
hc.register('Other Author', hub=HUB, path=other)
expect(403, hc.publish, layer, slug, title='Hijack', rights_confirmed=True, hub=HUB, key=hc.author_key(other), parent=second['revision'])
# the catalogue lists only reviewed layers
search = lambda: hc._call('GET', 'search?bbox=30.3,50.4,30.4,50.5', hub=HUB)['layers']
assert slug not in [l['slug'] for l in search()]
hc._call('POST', f'layers/{slug}/revisions/{second["revision"]}/visibility', {'visibility': 'catalog'}, key=key, hub=HUB)
expect(403, hc._call, 'POST', f'layers/{slug}/revisions/{second["revision"]}/moderate', {'decision': 'approve'}, key=key, hub=HUB)
d1(f"UPDATE authors SET role = 'moderator' WHERE id = (SELECT author_id FROM layers WHERE slug = '{slug}')")
queue = hc._call('GET', 'moderation', key=key, hub=HUB)['queue']
assert any(q['slug'] == slug for q in queue), queue
hc._call('POST', f'layers/{slug}/revisions/{second["revision"]}/moderate', {'decision': 'approve'}, key=key, hub=HUB)
assert slug in [l['slug'] for l in search()], search()
hc._call('POST', f'layers/{slug}/revisions/{second["revision"]}/report', {'reason': 'wrong-place', 'note': 'test'}, hub=HUB)
# revoking the current revision falls back to the previous one and stops its downloads
hc._call('POST', f'layers/{slug}/revisions/{second["revision"]}/revoke', {'reason': 'smoke test'}, key=key, hub=HUB)
expect(410, hc.show, slug, second['revision'], hub=HUB)
expect(410, hc._call, 'GET', f'layers/{slug}/revisions/{second["revision"]}/earthng_edits_{slug}.zip', hub=HUB, raw=True)
assert hc.show(slug, hub=HUB)['manifest']['revision'] == first['revision']
assert slug not in [l['slug'] for l in search()]
log = d1(f"SELECT action FROM moderation_log m JOIN revisions r ON r.id = m.revision_id JOIN layers l ON l.id = r.layer_id WHERE l.slug = '{slug}' ORDER BY m.id")
print('log', [r['action'] for r in log])
# bad layers are refused with the reason
bad = dict(layer, edits=[dict(layer['edits'][1], tags={'building': 'yes', 'e2r:shape': '/art/shapes/garage/kiosk.dae'})])
e = expect(400, hc._call, 'POST', f'layers/{slug}-bad/revisions', {'layer': bad, 'title': 'Bad', 'rightsConfirmed': True}, key=key, hub=HUB)
print('refused:', e)
print('HUB SMOKE OK', slug)
