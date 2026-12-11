"""Packs published on earthng.com in EarthNG.exe: the catalogue's shape, which packs cover a
selection, the download, its checks and the install, offline (published.py, app_service.py; no
network)."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

import app_service
import prepare_release
import published
from test_app_service import Recorder, planet_zip

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://dl.earthng.com/'


def pack(path, country, region=None, extra=()):
    """A country pack (region None) or one region of it, as cloud_publish writes them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    root = f'earthng/countries/{country}/'
    with zipfile.ZipFile(path, 'w') as archive:
        if region is None:
            archive.writestr(root + 'manifest.json', json.dumps({'id': country}))
        else:
            archive.writestr(root + f'sections/{region}/section.json', json.dumps({'id': region}))
            archive.writestr(root + f'regions/{region}/cells.bin', region * 40)
        for name in extra:
            archive.writestr(name, '-- not a country file')
    return path


def entry(path, country, region=None):
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    return {'file': Path(path).name, 'key': f'packs/{country}/{sha[:16]}/{Path(path).name}', 'size': len(data), 'sha256': sha}


class Server:
    """dl.earthng.com in a folder: index.json, the countries' indexes and their files by key."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.files, self.countries, self.indexes = {}, [], {}
        self.offline = False
        self.asked = []

    def add(self, country, title, bounds, regions, whole=True):
        sections = []
        for region, box, name in regions:
            path = pack(self.folder / f'earthng_{country}_{region}.zip', country, region)
            row = entry(path, country, region)
            self.files[row['key']] = path
            sections.append({'id': region, 'title': name, 'bounds': box, **row})
        index_key = f'packs/{country}/index.{hashlib.sha256(country.encode()).hexdigest()[:16]}.json'
        self.indexes[index_key] = {'schema': published.COUNTRY_SCHEMA, 'id': country, 'title': title, 'sections': sections}
        row = {'id': country, 'title': title, 'bounds': bounds, 'index': index_key, 'sections': len(sections),
               'size': sum(s['size'] for s in sections), 'version': '0.4.0'}
        if whole:
            path = pack(self.folder / f'earthng_{country}.zip', country)
            row['whole'] = entry(path, country)
            self.files[row['whole']['key']] = path
        self.countries.append(row)

    def fetch_json(self, address, *a, **kw):
        self.asked.append(address)
        if self.offline:
            raise urllib.error.URLError('getaddrinfo failed')
        key = address[len(BASE):]
        if key == 'index.json':
            return {'schema': published.SCHEMA, 'countries': self.countries}
        return self.indexes[key]

    def download(self, address, dest, emit=print, cancel=None, progress=None):
        if self.offline:
            raise urllib.error.URLError('getaddrinfo failed')
        data = self.files[address[len(BASE):]].read_bytes()
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(data)
        if progress:
            progress(len(data) // 2)
            progress(len(data))
        return dest


def albania(server):
    server.add('albania', 'Albania', [19.0, 39.6, 21.1, 42.7], [
        ('r-e0190-n410', [19.5, 41.0, 20.0, 41.5], 'Albania: Tirana'),
        ('r-e0195-n410', [20.0, 41.0, 20.5, 41.5], 'Albania: Elbasan'),
        ('r-e0190-n400', [19.5, 40.0, 20.0, 40.5], 'Albania: Vlorë')])


class CatalogueTests(unittest.TestCase):
    def test_index_rows_that_do_not_check_out_are_left_out(self):
        good = {'id': 'albania', 'title': 'Albania', 'bounds': [19, 39.6, 21.1, 42.7], 'sections': 11, 'size': 5,
                'index': 'packs/albania/index.d22743c5dde1750b.json',
                'whole': {'file': 'earthng_albania.zip', 'key': 'packs/albania/8203c4c07ada9fea/earthng_albania.zip',
                          'size': 303637425, 'sha256': '8203c4c07ada9feaf09e3cc16415473eaa4a6a68c1e3d8736e84509be02f3584'}}
        regions_only = {'id': 'ontario', 'title': 'Ontario', 'index': 'packs/ontario/index.0123456789abcdef.json'}
        bad = [dict(good, id='../x'), dict(good, id='Kyiv'),
               dict(good, id='bosnia', index='packs/albania/index.d22743c5dde1750b.json'),
               dict(good, id='chile', index='packs/chile/index.d22743c5dde1750b.json',
                    whole=dict(good['whole'], file='earthng_chile.zip', key='https://evil.example/earthng_chile.zip')),
               dict(good, id='peru', index='packs/peru/index.d22743c5dde1750b.json',
                    whole={**good['whole'], 'file': 'earthng_peru.zip', 'key': 'packs/peru/8203c4c07ada9fea/earthng_peru.zip',
                           'size': -1}),
               'not a row']
        rows = published.parse_index({'schema': published.SCHEMA, 'countries': [good, regions_only, *bad, dict(good)]})
        self.assertEqual([r['id'] for r in rows], ['albania', 'ontario'])
        self.assertEqual(rows[0]['whole']['size'], 303637425)
        self.assertIsNone(rows[1]['whole'])
        with self.assertRaises(ValueError):
            published.parse_index({'schema': 'other', 'countries': []})

    def test_a_country_index_gives_its_regions_by_their_own_names_only(self):
        sha = 'ab' * 32
        row = {'id': 'r-e0180-n390', 'file': 'earthng_albania_r-e0180-n390.zip', 'size': 478049, 'sha256': sha,
               'key': f'packs/albania/{sha[:16]}/earthng_albania_r-e0180-n390.zip', 'bounds': [18.9, 39.6, 19.5, 40.0],
               'title': 'Albania (39.794, 19.199)'}
        payload = {'schema': published.COUNTRY_SCHEMA, 'id': 'albania', 'sections': [
            row, dict(row, id='e0180-n390'), dict(row, id='r-e0185-n390', file='earthng_albania_r-e0180-n390.zip'),
            dict(row, id='r-e0190-n390', file='earthng_albania_r-e0190-n390.zip', key='packs/albania/x/earthng_albania_r-e0190-n390.zip'),
            dict(row, id='r-e0195-n390', file='earthng_albania_r-e0195-n390.zip',
                 key=f'packs/albania/{sha[:16]}/earthng_albania_r-e0195-n390.zip', sha256=None, bounds=[1, 2])]}
        regions = published.parse_country(payload, 'albania')
        self.assertEqual([r['id'] for r in regions], ['r-e0180-n390', 'r-e0195-n390'])
        self.assertIsNone(regions[1]['sha256'], 'a region without a sha256 is checked by its size')
        self.assertIsNone(regions[1]['bounds'])
        with self.assertRaises(ValueError):
            published.parse_country(payload, 'kosovo')

    def test_urls_are_built_on_the_catalogue_host_only(self):
        self.assertEqual(published.url('packs/a/0123456789abcdef/earthng_a.zip'),
                         'https://dl.earthng.com/packs/a/0123456789abcdef/earthng_a.zip')
        for key in ('../index.json', '/etc/passwd'):
            with self.assertRaises(ValueError):
                published.url(key)
        with self.assertRaises(ValueError):
            published.url('index.json', base='http://dl.earthng.com/')
        self.assertFalse(published.allowed('https://evil.example/index.json'))

    def test_the_runtime_carries_the_module(self):
        names = [p.relative_to(ROOT).as_posix() for p in (ROOT / 'earthng').glob('*.py')]
        names += ['earthng/addons.json', 'earthng/layer_catalog.json', 'earthng/fast_tree_materials.json', 'earthng/area_land.wkb.gz',
                  'requirements-fast.txt', 'LICENSE', 'THIRD_PARTY_NOTICES.md']
        files = {name: (ROOT / name).read_bytes() for name in names}
        self.assertIn('earthng/published.py', prepare_release.builder_files(files, start=('app_service',)))


class CoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(self.tmp.name)
        albania(self.server)
        self.server.add('germany-bayern', 'Bayern', [8.9, 47.2, 13.9, 50.6],
                        [('r-e0110-n480', [11.0, 48.0, 11.5, 48.5], 'Bayern: München')], whole=False)
        self.countries = {c['id']: c for c in published.parse_index(self.server.fetch_json(BASE + 'index.json'))}
        self.regions = {c: published.parse_country(self.server.indexes[self.countries[c]['index']], c) for c in self.countries}
        self.by_id = {'albania': {'name': 'Albania', 'parent': 'europe'}, 'europe': {'name': 'Europe'},
                      'kosovo': {'name': 'Kosovo', 'parent': 'europe'},
                      'germany/bayern': {'name': 'Bayern', 'parent': 'germany'}, 'germany': {'name': 'Germany', 'parent': 'europe'},
                      'germany/bayern/oberbayern': {'name': 'Oberbayern', 'parent': 'germany/bayern'}}

    def tearDown(self):
        self.tmp.cleanup()

    def cover(self, parts):
        return published.cover(parts, self.by_id, self.countries, self.regions.get)

    def test_a_box_takes_the_regions_it_meets(self):
        found = self.cover([('albania', [19.7, 41.2, 19.9, 41.4])])
        self.assertTrue(found['covered'])
        self.assertEqual([i['region'] for i in found['items']], ['r-e0190-n410'])
        across = self.cover([('albania', [19.9, 41.2, 20.1, 41.4])])
        self.assertEqual([i['region'] for i in across['items']], ['r-e0190-n410', 'r-e0195-n410'])
        edge = self.cover([('albania', [20.5, 41.0, 20.7, 41.2])])
        self.assertEqual(edge['items'], [], 'touching a region is not meeting it')

    def test_a_whole_place_takes_the_whole_pack_or_every_region(self):
        self.assertEqual(self.cover([('albania', None)])['items'],
                         [{'country': 'albania', 'region': None, 'size': self.countries['albania']['whole']['size'], 'title': 'Albania'}])
        bayern = self.cover([('germany/bayern', None)])
        self.assertEqual([i['region'] for i in bayern['items']], ['r-e0110-n480'])

    def test_a_smaller_place_is_found_in_its_published_ancestor(self):
        found = self.cover([('germany/bayern/oberbayern', [11.2, 48.1, 11.3, 48.2])])
        self.assertEqual((found['covered'], found['countries']), (True, ['germany-bayern']))

    def test_a_part_of_an_unpublished_place_is_reported_missing(self):
        found = self.cover([('albania', [19.7, 41.2, 19.9, 41.4]), ('kosovo', [20.6, 42.0, 21.0, 42.4])])
        self.assertFalse(found['covered'])
        self.assertEqual(found['missing'], ['kosovo'])
        self.assertEqual(len(found['items']), 1)
        nothing = self.cover([('kosovo', None)])
        self.assertEqual((nothing['covered'], nothing['items']), (False, []))

    def test_a_whole_pack_makes_its_regions_redundant(self):
        found = self.cover([('albania', [19.7, 41.2, 19.9, 41.4]), ('albania', None)])
        self.assertEqual([i['region'] for i in found['items']], [None])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.game = self.root / 'BeamNG' / 'current'
        (self.game / 'mods').mkdir(parents=True)
        self.server = Server(self.root / 'served')
        albania(self.server)
        self.out = Recorder()
        with patch.object(app_service.country_fetch, 'default_mods', return_value=self.game):
            self.service = app_service.Service(out=self.out, root=self.root / 'home')
        self.service.addons_path = self.root / 'no-addons.json'
        self.service.catalog = published.Catalog(self.service.root, fetch=self.server.fetch_json)
        self.service.places = [{'id': k, 'name': v['name']} for k, v in self.by_id().items()]
        self.service.by_id = self.by_id()
        planet_zip(self.game / 'mods' / app_service.PLANET, '1.1.0')

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def by_id():
        return {'albania': {'id': 'albania', 'name': 'Albania'}, 'kosovo': {'id': 'kosovo', 'name': 'Kosovo'}}

    def ask(self, **request):
        self.service.handle({'id': 7, **request})
        return self.out.messages()[-1]

    def run_job(self, **request):
        answer = self.ask(**request)
        self.assertTrue(answer['ok'], answer)
        self.service.job.join(30)
        return [m for m in self.out.messages() if m.get('event') == 'done'][-1]

    def reload(self):
        """The test changed a country index under the same key (a real key never changes): read it anew."""
        shutil.rmtree(self.service.root / 'downloads' / 'published' / 'packs', ignore_errors=True)
        self.service.catalog = published.Catalog(self.service.root, fetch=self.server.fetch_json)

    def serve(self):
        return patch.object(published.country_fetch, 'download', side_effect=self.server.download)

    def plan(self, *parts):
        return patch.object(self.service, 'selection_plan', return_value={'parts': [
            {'place': place, 'section': {'box': box}} for place, box in parts]})

    def test_the_list_and_the_regions_carry_their_state_in_mods(self):
        countries = self.ask(cmd='published')['countries']
        self.assertEqual([(c['id'], c['whole']['state']) for c in countries], [('albania', 'missing')])
        regions = self.ask(cmd='published_regions', country='albania')['regions']
        self.assertEqual(len(regions), 3)
        (self.game / 'mods' / 'earthng_albania.zip').write_bytes(b'a local build')
        self.assertEqual(self.ask(cmd='published')['countries'][0]['whole']['state'], 'other')
        self.assertFalse(self.ask(cmd='published_regions', country='kosovo')['ok'])

    def test_an_offer_downloads_checks_and_installs_the_regions_of_a_selection(self):
        with self.plan(('albania', [19.7, 41.2, 20.1, 41.4])):
            offer = self.ask(cmd='published_offer', selection={'box': [19.7, 41.2, 20.1, 41.4]})
        self.assertTrue(offer['available'] and offer['covered'], offer)
        self.assertEqual([i['region'] for i in offer['items']], ['r-e0190-n410', 'r-e0195-n410'])
        self.assertEqual(offer['stages'], ['Download'])
        self.assertEqual(offer['whole'][0]['country'], 'albania')
        items = [{'country': i['country'], 'region': i['region']} for i in offer['items']]
        with self.serve():
            done = self.run_job(cmd='install_published', items=items)
        self.assertEqual(done['result'], 'complete', done)
        for item in offer['items']:
            name = f"earthng_albania_{item['region']}.zip"
            self.assertEqual((self.game / 'mods' / name).read_bytes(), (self.server.folder / name).read_bytes())
        progress = [m for m in self.out.messages() if m.get('event') == 'bytes']
        self.assertEqual(progress[-1]['done'], progress[-1]['total'])
        self.assertEqual(progress[-1]['total'], offer['size'])
        self.assertEqual(list((self.service.root / 'downloads' / 'published').rglob('*.zip')), [], 'downloads are dropped')
        with self.plan(('albania', [19.7, 41.2, 20.1, 41.4])):
            again = self.ask(cmd='published_offer', selection={'box': [19.7, 41.2, 20.1, 41.4]})
        self.assertTrue(again['installed'])
        self.assertEqual(again['size'], 0)

    def test_a_whole_place_installs_its_pack_and_the_planet_first(self):
        (self.game / 'mods' / app_service.PLANET).unlink()
        offer = self.ask(cmd='published_offer', place='albania')
        self.assertEqual(offer['stages'], ['Planet', 'Download'])
        self.assertEqual([i['region'] for i in offer['items']], [None])
        with self.serve(), patch.object(self.service, 'fetch_planet',
                                        side_effect=lambda mods, cancel: planet_zip(Path(mods) / 'mods' / app_service.PLANET)):
            done = self.run_job(cmd='install_published', items=[{'country': 'albania', 'region': None}])
        self.assertEqual(done['result'], 'complete', done)
        stages = [m['name'] for m in self.out.messages() if m.get('event') == 'stage' and m['seconds'] is None]
        self.assertEqual(stages, ['Planet', 'Download'])
        self.assertTrue((self.game / 'mods' / 'earthng_albania.zip').is_file())
        self.assertTrue((self.game / 'mods' / app_service.PLANET).is_file())

    def test_a_pack_already_installed_is_kept_and_another_build_replaced(self):
        installed = self.game / 'mods' / 'earthng_albania_r-e0190-n410.zip'
        installed.write_bytes((self.server.folder / installed.name).read_bytes())
        other = self.game / 'mods' / 'earthng_albania.zip'
        other.write_bytes(b'built here')
        with self.serve():
            done = self.run_job(cmd='install_published', items=[{'country': 'albania', 'region': 'r-e0190-n410'},
                                                                {'country': 'albania', 'region': None}])
        self.assertEqual(done['result'], 'complete', done)
        logs = [m['text'] for m in self.out.messages() if m.get('event') == 'log']
        self.assertIn('earthng_albania_r-e0190-n410.zip is already installed', logs)
        self.assertEqual(other.read_bytes(), (self.server.folder / other.name).read_bytes())

    def test_a_download_that_is_not_the_catalogues_is_not_installed(self):
        served = self.server.folder / 'earthng_albania_r-e0190-n410.zip'
        cases = {'sha256': lambda: served.write_bytes(served.read_bytes()[:-1] + b'!'),
                 'size': lambda: served.write_bytes(served.read_bytes() + b'!'),
                 'a country pack does not': lambda: pack(served, 'albania', 'r-e0190-n410',
                                                         extra=['lua/ge/extensions/evil.lua'])}
        for reason, spoil in cases.items():
            with self.subTest(reason):
                original = served.read_bytes()
                spoil()
                if reason == 'a country pack does not':     # the catalogue states this file: only its contents are wrong
                    row = self.server.indexes[self.server.countries[0]['index']]['sections'][0]
                    row.update(size=served.stat().st_size, sha256=None)
                    self.reload()
                with self.serve():
                    done = self.run_job(cmd='install_published', items=[{'country': 'albania', 'region': 'r-e0190-n410'}])
                self.assertEqual(done['result'], 'failed')
                if reason != 'size':
                    self.assertIn(reason, done['error'])
                self.assertFalse((self.game / 'mods' / served.name).exists())
                self.assertEqual(list((self.service.root / 'downloads' / 'published').rglob('*.zip')), [])
                served.write_bytes(original)
                row = self.server.indexes[self.server.countries[0]['index']]['sections'][0]
                row.update(entry(served, 'albania', 'r-e0190-n410'))
                self.reload()

    def test_offline_the_offer_says_so_and_a_download_fails_cleanly(self):
        self.server.offline = True
        self.assertEqual(self.ask(cmd='published_offer', place='albania')['reason'], 'offline')
        listing = self.ask(cmd='published')
        self.assertFalse(listing['ok'])
        self.assertIn('not reachable', listing['error'])
        done = self.run_job(cmd='install_published', items=[{'country': 'albania', 'region': None}])
        self.assertEqual(done['result'], 'failed')
        self.assertIn('not reachable', done['error'])
        # the catalogue answered, the file server did not
        self.server.offline = False
        self.ask(cmd='published')
        self.server.offline = True
        self.service.catalog.read_at = self.service.catalog.clock()
        with self.serve():
            done = self.run_job(cmd='install_published', items=[{'country': 'albania', 'region': None}])
        self.assertEqual(done['result'], 'failed')
        self.assertIn('could not be downloaded', done['error'])
        self.assertFalse((self.game / 'mods' / 'earthng_albania.zip').exists())

    def test_the_page_names_packs_and_nothing_else(self):
        for items in ([], [{'country': '../x', 'region': None}], [{'country': 'albania', 'region': 'e0190-n410'}],
                      [{'country': 'albania', 'region': '../../x'}], 'albania', [None]):
            self.assertFalse(self.ask(cmd='install_published', items=items)['ok'], items)
        done = self.run_job(cmd='install_published', items=[{'country': 'albania', 'region': 'r-e9999-n999'}])
        self.assertIn('no published region', done['error'])

    def test_the_catalogue_is_read_once_a_few_minutes_and_a_country_index_once(self):
        self.ask(cmd='published')
        self.ask(cmd='published_regions', country='albania')
        self.ask(cmd='published')
        self.ask(cmd='published_regions', country='albania')
        self.assertEqual(len(self.server.asked), 2, self.server.asked)
        fresh = published.Catalog(self.service.root, fetch=self.server.fetch_json)
        fresh.regions('albania')
        self.assertEqual(len(self.server.asked), 3, 'the country index comes from the disk cache')


if __name__ == '__main__':
    unittest.main()
