"""Areas requested on the site: the contract shared with the Worker, the readiness manifest, the queue
intake, and the release builder kept apart from the orchestration code."""
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import area_requests
import cloud_queue
import pack_manifest
import release_area

PIN = area_requests.pin()


def marker(bounds, minute=0, **change):
    key = area_requests.build_key(bounds, release=PIN['release'], profile=PIN['profile']['id'])
    checked = area_requests.check_area(bounds)
    doc = {'schema': 'earthng-area-request-v1', 'kind': 'area', 'id': 'area-' + key, 'key': key,
           'bounds': checked['bounds'], 'parts': checked['parts'], 'km2': checked['km2'], 'target': 'beamng',
           'release': PIN['release'], 'profile': PIN['profile']['id'], 'inputs': 'geofabrik-daily',
           'sources': ['ukraine'], 'submitted': f'2026-12-10T00:{minute:02d}:00.000Z'}
    doc.update(change)
    return doc


class Pin(unittest.TestCase):
    """cloud/release-pin.json names one release, and its add-on is the one EarthNG.exe installs."""

    def test_the_pin_names_one_release_with_whole_hashes(self):
        version = PIN['release'].removeprefix('v')
        self.assertEqual((PIN['app']['version'], PIN['profile']['id']), (version, 'release-default-' + PIN['release']))
        self.assertTrue(PIN['builderCommit'].startswith(PIN['builderRevision']))
        for commit in (PIN['builderCommit'], PIN['tagCommit']):
            self.assertRegex(commit, r'^[0-9a-f]{40}$')
        for part in (PIN['planet'], PIN['app'], *PIN['addons']):
            self.assertRegex(part['sha256'], r'^[0-9a-f]{64}$')
        for url in (PIN['planet']['url'], PIN['app']['manifest']):
            self.assertIn(f"/download/{PIN['release']}/", url)

    def test_the_add_ons_are_those_of_the_catalogue(self):
        catalogue = json.loads((area_requests.ROOT / 'earthng' / 'addons.json').read_text(encoding='utf-8'))
        known = {a['id']: a for a in catalogue['addons']}
        for addon in PIN['addons']:
            for field in ('file', 'url', 'size', 'sha256'):
                self.assertEqual(addon[field], known[addon['id']][field], f"{addon['id']} {field}")

    def test_the_profile_is_the_builders_default(self):
        import looks
        self.assertEqual(PIN['profile']['layers'], {key: default for key, _label, default in looks.LAYERS})


class Contract(unittest.TestCase):
    def test_bounds_are_normalised_and_problems_are_named(self):
        area = area_requests.check_area(['30.5', 50.44, 30.53, '50.46'])
        self.assertEqual(area['bounds'], [30.5, 50.44, 30.53, 50.46])
        self.assertEqual(len(area['parts']), 1)
        for bounds, problem in (([1, 2, 3], 'invalid'), ([1, 2, 'x', 4], 'invalid'), ([float('nan'), 1, 2, 3], 'invalid'),
                                ([0, 5, 1, 4], 'invalid'), ([10, 50, 10, 51], 'empty'), ([10, 85, 11, 85.5], 'polar'),
                                ([0, 0, 0.0005, 1], 'too-small'), ([0, 0, 10, 10], 'too-large'), ([True, 1, 2, 3], 'invalid')):
            with self.assertRaises(area_requests.AreaError, msg=bounds) as caught:
                area_requests.check_area(bounds)
            self.assertEqual(caught.exception.problem, problem, bounds)

    def test_the_antimeridian_gives_two_parts(self):
        area = area_requests.check_area([539.9, -17, 180.1, -16.9])
        self.assertTrue(area['crosses_antimeridian'])
        self.assertEqual([p['bounds'] for p in area['parts']], [[179.9, -17, 180.0, -16.9], [-180.0, -17, -179.9, -16.9]])

    def test_keys_match_the_site_byte_for_byte(self):
        # The same values printed by EarthNG-site src/selection.ts buildKey (node, 10.12 and 22.12).
        for release, bounds, key in (('v1.2.0', [30.3601, 50.4521, 30.3802, 50.4642], '0548205324ae1c8c1941b4bc'),
                                     ('v1.2.0', [179.9, -17, -179.9, -16.9], '55267b4ddd49262f9a4eb5f3'),
                                     ('v1.2.0', [2, 48, 2.01, 48.01], 'b2f41a64234a647f62eecfab'),
                                     ('v1.4.2', [30.3601, 50.4521, 30.3802, 50.4642], '00f2e33c8bdc0e741fdc1fdf'),
                                     ('v1.4.2', [179.9, -17, -179.9, -16.9], '8ede065378a11f15955db277'),
                                     ('v1.4.2', [2, 48, 2.01, 48.01], '8ae023432f184888839a5187')):
            self.assertEqual(area_requests.build_key(bounds, release=release, profile='release-default-' + release), key)
        self.assertEqual(area_requests.canonical_json({'b': 1.0, 'a': [1.5, 'x'], 'c': None}), '{"a":[1.5,"x"],"b":1}')

    def test_a_marker_is_read_only_when_its_key_names_its_area_and_release(self):
        good = marker([30.3601, 50.4521, 30.3802, 50.4642])
        self.assertEqual(area_requests.read_marker(good)['key'], '00f2e33c8bdc0e741fdc1fdf')
        for change in ({'key': '0' * 24}, {'bounds': [30.36, 50.45, 30.38, 50.47]}, {'release': 'v1.2.0'},
                       {'target': 'godot'}, {'submitted': 'yesterday'}, {'sources': ['../etc']}, {'kind': 'pack'}):
            with self.assertRaises(ValueError, msg=change):
                area_requests.read_marker(dict(good, **change))


def pack_zip(path, include=None, detail=True, extra=()):
    country = {'kind': 'earthng-country', 'id': 'ukraine', 'coverage': [[30.3, 50.4, 30.4, 50.5]],
               'include': include if include is not None else dict(PIN['profile']['layers']),
               'credits': [{'source': 'OpenStreetMap contributors', 'license': 'ODbL-1.0'}],
               'regions': [{'id': 'ukraine-area-1'}]}
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('earthng/countries/ukraine/manifest.json', json.dumps(country))
        archive.writestr('earthng/countries/ukraine/CREDITS.txt', 'OSM')
        if detail:
            archive.writestr('earthng/countries/ukraine/map/index.json', '{}')
        for name in extra:
            archive.writestr(name, 'x')
    return path


class Manifest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_a_complete_pack_gets_a_manifest_with_hashes_and_the_pinned_release(self):
        path = pack_zip(self.dir / 'earthng_ukraine_area-1.zip')
        doc = pack_manifest.make([path], bounds=[30.36, 50.45, 30.38, 50.46], pin=PIN, builder=PIN['builderCommit'],
                                 sources=[{'kind': 'osm', 'id': 'ukraine', 'date': '2026-12-09'}])
        self.assertEqual(doc['schema'], 'earthng-pack-manifest-v1')
        self.assertEqual((doc['release'], doc['planet'], doc['minimumPlanet']), ('v1.4.2', '1.4.2', '1.4.2'))
        self.assertTrue(doc['profile']['complete'])
        self.assertEqual(doc['files'][0]['sha256'], pack_manifest.sha256(path))
        self.assertIsNone(doc['parity'], 'parity is only set by a reference comparison')
        self.assertEqual([d['id'] for d in doc['dependencies']], ['planet', 'flora'])
        for need in doc['dependencies']:
            self.assertRegex(need['sha256'], r'^[0-9a-f]{64}$', need['id'])
            self.assertTrue(need['url'].endswith('/' + need['file']) and need['size'] > 0, need['id'])

    def test_missing_layers_or_map_detail_leave_the_profile_incomplete(self):
        without_detail = pack_zip(self.dir / 'a.zip', detail=False)
        no_water = pack_zip(self.dir / 'b.zip', include=dict(PIN['profile']['layers'], water=False))
        for path in (without_detail, no_water):
            doc = pack_manifest.make([path], bounds=[0, 0, 1, 1], pin=PIN, builder='x', sources=[])
            self.assertFalse(doc['profile']['complete'], path.name)

    def test_broken_or_foreign_archives_are_refused(self):
        (self.dir / 'bad.zip').write_bytes(b'not a zip')
        lua = pack_zip(self.dir / 'lua.zip', extra=['earthng/countries/ukraine/x.lua'])
        stray = pack_zip(self.dir / 'stray.zip', extra=['levels/west_coast_usa/info.json'])
        for path in (self.dir / 'bad.zip', lua, stray):
            with self.assertRaises(pack_manifest.PackProblem, msg=path.name):
                pack_manifest.inspect(path)


class Intake(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.queue = cloud_queue.Queue(Path(self.temp.name) / 'queue')

    def test_area_markers_become_area_jobs_in_submission_order_once(self):
        import queue_web_requests as web
        a = marker([30.3601, 50.4521, 30.3802, 50.4642], minute=5)
        b = marker([30.5, 50.44, 30.52, 50.45], minute=1)
        forged = dict(marker([30.6, 50.44, 30.62, 50.45], minute=0), key='0' * 24, id='area-' + '0' * 24)
        objects = {web.PREFIX + d['id'] + '.json': json.dumps(d).encode() for d in (a, b, forged)}
        published = {'areas/' + b['key'] + '/manifest.json'}
        with (patch.object(web.cloud, 'listing', return_value={k: len(v) for k, v in objects.items()}),
              patch.object(web.cloud, 'fetch', side_effect=lambda api, bucket, key: b'{}' if key in published else objects.get(key))):
            self.assertEqual(web.pull(self.queue, None, 'packs', area_requests.ROOT, lambda _: None), 1)
            self.assertEqual(web.pull(self.queue, None, 'packs', area_requests.ROOT, lambda _: None), 0)
        jobs = self.queue.jobs('pending')
        self.assertEqual([(j['kind'], j['place']) for j in jobs], [('area', a['id'])])
        status = cloud_queue.public_status(self.queue, web_requests=True)
        self.assertEqual(status['waiting'], [{'place': a['id'], 'title': jobs[0]['title']}])
        self.assertFalse(status['blocked'])

    def test_areas_from_the_site_are_built_before_the_fleet_in_submission_order(self):
        import queue_web_requests as web
        for place in ('poland', 'spain'):
            self.queue.add('pack', place=place)
        docs = [marker([30.3601 + n / 10, 50.4521, 30.3802 + n / 10, 50.4642], minute=minute) for n, minute in enumerate((7, 3, 5))]
        objects = {web.PREFIX + d['id'] + '.json': json.dumps(d).encode() for d in docs}
        with (patch.object(web.cloud, 'listing', return_value={k: len(v) for k, v in objects.items()}),
              patch.object(web.cloud, 'fetch', side_effect=lambda api, bucket, key: objects.get(key))):
            self.assertEqual(web.pull(self.queue, None, 'packs', area_requests.ROOT, lambda _: None), 3)
            late = marker([31.3601, 50.4521, 31.3802, 50.4642], minute=9)       # comes with the next look
            objects[web.PREFIX + late['id'] + '.json'] = json.dumps(late).encode()
            web.cloud.listing.return_value = {k: len(v) for k, v in objects.items()}
            self.assertEqual(web.pull(self.queue, None, 'packs', area_requests.ROOT, lambda _: None), 1)
        wanted = [docs[1]['id'], docs[2]['id'], docs[0]['id'], late['id'], 'poland', 'spain']
        waiting = cloud_queue.public_status(self.queue, web_requests=True)['waiting']
        self.assertEqual([row['place'] for row in waiting], wanted)
        self.assertEqual([self.queue.take()['place'] for _ in wanted], wanted)

    def test_a_refused_area_fails_without_retry(self):
        job = self.queue.add('area', place='area-' + 'a' * 24, area=marker([30.36, 50.45, 30.38, 50.46]), web_request=True)
        taken = self.queue.take()

        def refuse(job, queue, emit):
            raise cloud_queue.Refused('no single regional source covers this area')
        done = cloud_queue.run_job(taken, self.queue, doers={'area': refuse})
        self.assertFalse(done['ok'])
        self.assertEqual(self.queue.jobs('pending'), [])
        self.assertEqual(cloud_queue.public_status(self.queue, web_requests=True)['failed_requests'], [job['place']])


class ReleaseBuilder(unittest.TestCase):
    """The driver imports the builder from the release worktree only, never from this checkout."""

    def test_the_driver_uses_only_the_release_modules(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp)
            code = release / 'earthng'
            code.mkdir()
            stubs = {
                'places.py': '''
                    def load_index(root, refresh=False, emit=print): return [{'id': 'ukraine', 'pbf': 'u'}]
                    def by_id(rows): return {r['id']: r for r in rows}
                    def load_boundaries(root): return {}
                    def slug(key): return key
                ''',
                'area_plan.py': '''
                    def plan(boundaries, by_id, box=None):
                        return {'parts': [{'place': 'ukraine', 'section': {'id': 'area-1'}}], 'km2': 1.0, 'uncovered_km2': 0}
                ''',
                'country_fetch.py': '''
                    from pathlib import Path
                    def pbf_size(place): return 10
                    def pbf_path(root, slug): return Path(root) / 'none.pbf'
                ''',
                'selection_build.py': '''
                    from pathlib import Path
                    def build(plan, by_id, mods, root, allow_pbf=False, emit=print):
                        assert allow_pbf
                        path = Path(mods) / 'mods' / 'earthng_ukraine_area-1.zip'
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(b'zip')
                        emit('built from the release stub')
                        return [path]
                ''',
            }
            for name, text in stubs.items():
                (code / name).write_text(textwrap.dedent(text), encoding='utf-8')
            mods = release / 'user'
            lines = []
            with self.assertRaisesRegex(RuntimeError, 'native Map Builder'):
                release_area.run_driver(release, {'bounds': [30.36, 50.45, 30.38, 50.46]}, mods, lines.append)
            (release / 'bin').mkdir()
            (release / 'bin' / 'earthng-mapbuilder.exe').write_bytes(b'')
            result = release_area.run_driver(release, {'bounds': [30.36, 50.45, 30.38, 50.46]}, mods, lines.append)
            self.assertIn('built from the release stub', lines)
            self.assertEqual([Path(p).name for p in result['paths']], ['earthng_ukraine_area-1.zip'])
            self.assertEqual(result['sources'][0]['place'], 'ukraine')
            # A release without the modules fails instead of falling back to this checkout.
            (code / 'selection_build.py').unlink()
            with self.assertRaises(RuntimeError):
                release_area.run_driver(release, {'bounds': [30.36, 50.45, 30.38, 50.46]}, mods, lambda _: None)


class EditLayers(unittest.TestCase):
    REF = 'kyiv-yards@1d3efcf06dea:' + 'a' * 64

    def test_edit_layers_need_a_pinned_release_that_applies_them(self):
        bounds = [30.36, 50.45, 30.38, 50.46]
        key = area_requests.build_key(bounds, release=PIN['release'], profile=PIN['profile']['id'], edits=[self.REF])
        doc = marker(bounds, key=key, id='area-' + key, edits=[self.REF])
        self.assertNotEqual(key, marker(bounds)['key'], 'the layers are part of the build key')
        self.assertEqual(area_requests.read_marker(doc)['edits'], [self.REF])
        with self.assertRaisesRegex(ValueError, 'bad edits'):
            area_requests.read_marker(dict(doc, edits=[self.REF, self.REF]))
        without = json.loads(json.dumps(PIN))
        without['minimum']['editsLayer']['planet'] = None
        with patch.object(area_requests, 'pin', return_value=without):
            with self.assertRaisesRegex(ValueError, 'does not apply edit layers'):
                area_requests.read_marker(doc)

    def test_layers_are_baked_in_order_and_checked_against_the_request(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            pack = pack_zip(temp / 'earthng_ukraine_area-1.zip')
            layer = {'schema': 'earthng-edits-v1', 'layer': 'kyiv-yards', 'edits': [
                {'id': '00000000-0000-4000-8000-000000000001', 'op': 'hide',
                 'target': {'kind': 'buildings', 'id': '8:0', 'at': [50.455, 30.37], 'box': [50.4549, 30.3699, 50.4551, 30.3701]}}]}
            got = temp / 'earthng_edits_kyiv-yards.zip'
            with zipfile.ZipFile(got, 'w') as z:
                z.writestr('earthng/edits/kyiv-yards/edits.json', json.dumps(layer))
            sha = pack_manifest.sha256(got)
            with patch('hub_client.install', return_value=got):
                baked = release_area.bake_edits([f'kyiv-yards@1d3efcf06dea:{sha}'], [pack], temp, lambda _: None)
                self.assertEqual(baked[0]['edits'], 1)
                import pack_edits
                self.assertIn('kyiv-yards', pack_edits.baked(pack))
                with self.assertRaises(release_area.AreaRefused):
                    release_area.bake_edits([f'kyiv-yards@1d3efcf06dea:{"0" * 64}'], [pack], temp, lambda _: None)


if __name__ == '__main__':
    unittest.main()
