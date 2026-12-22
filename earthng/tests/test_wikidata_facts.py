"""wikidata_facts.py: Wikidata's facts of the map's points, added to poi_tags.tsv at pack build."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import build_map
import wikidata_facts as wf


def claim(prop, value, rank='normal', kind='value'):
    return {'rank': rank, 'mainsnak': {'snaktype': kind, 'property': prop, 'datavalue': {'value': value}}}


CHURCH = {
    'id': 'Q1', 'descriptions': {'uk': {'value': 'церква в  Києві'}, 'en': {'value': 'church in Kyiv'}},
    'claims': {
        'P571': [claim('P571', {'time': '+1754-00-00T00:00:00Z', 'precision': 9})],
        'P84': [claim('P84', {'id': 'Q10'})],
        'P149': [claim('P149', {'id': 'Q11'}), claim('P149', {'id': 'Q12'}, rank='deprecated')],
        'P1435': [claim('P1435', {'id': 'Q13'})],
        'P2048': [claim('P2048', {'amount': '+165', 'unit': 'http://www.wikidata.org/entity/Q3710'}),   # feet
                  claim('P2048', {'amount': '+50.30', 'unit': wf.METRE}, rank='preferred')],
    }}
LABELS = {'Q10': {'labels': {'uk': {'value': 'Бартоломео Растреллі'}, 'en': {'value': 'Francesco Bartolomeo Rastrelli'}}},
          'Q11': {'labels': {'uk': {'value': 'бароко'}, 'en': {'value': 'Baroque'}}},
          'Q13': {'labels': {'uk': {'value': "пам'ятка архітектури"}}}}


class FakeWikidata:
    def __init__(self, entities, offline_after=None):
        self.entities, self.calls, self.offline_after = entities, [], offline_after

    def __call__(self, params):
        if self.offline_after is not None and len(self.calls) >= self.offline_after:
            raise wf.Offline('no network')
        self.calls.append(params)
        ids = params['ids'].split('|')
        return {'entities': {q: self.entities.get(q, {'id': q, 'missing': ''}) for q in ids}}


class FactsTests(unittest.TestCase):
    def test_what_an_item_says_of_itself(self):
        facts = wf.facts_of(CHURCH)
        self.assertEqual(facts['about'], {'uk': 'церква в Києві', 'en': 'church in Kyiv'})
        self.assertEqual(facts['inception'], '1754')
        self.assertEqual(facts['height'], '50.3', 'the preferred value in metres; feet are left out')
        self.assertEqual(facts['style'], ['Q11'], 'a deprecated value is left out')
        self.assertEqual((facts['architect'], facts['heritage']), (['Q10'], ['Q13']))

    def test_years_by_their_precision(self):
        self.assertEqual(wf.year({'time': '+1037-00-00T00:00:00Z', 'precision': 9}), '1037')
        self.assertEqual(wf.year({'time': '+1930-00-00T00:00:00Z', 'precision': 8}), '~1930')
        self.assertEqual(wf.year({'time': '-0500-00-00T00:00:00Z', 'precision': 9}), '-500')
        self.assertIsNone(wf.year({'time': 'nonsense'}))

    def test_only_a_wikidata_id_is_asked_for(self):
        self.assertEqual(wf.qid('Q42;Q43'), 'Q42')
        for value in ('', None, 'q42', 'Q0', 'P31', 'Q42 extra'):
            self.assertIsNone(wf.qid(value), value)

    def test_a_request_trusts_the_builders_roots(self):
        # the Windows root store alone failed with CERTIFICATE_VERIFY_FAILED (issue #50)
        seen = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return b'{"entities": {}}'

        def urlopen(request, timeout, context):
            seen.append(context)
            return Response()
        with mock.patch.object(wf.urllib.request, 'urlopen', urlopen):
            self.assertEqual(wf.fetch_json({'action': 'wbgetentities', 'ids': 'Q1'}), {'entities': {}})
        self.assertEqual(seen, [wf.tls.context()])


class EnrichTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.map = self.root / 'map'
        self.map.mkdir()
        lines = ['osm=w1\tamenity=place_of_worship\twikidata=Q1', 'osm=n2\tshop=bakery', '',
                 'osm=n3\ttourism=museum\twikidata=Q99', 'osm=n4\thistoric=castle\twikidata=Q1;Q5']
        (self.map / 'poi_tags.tsv').write_text(''.join(line + '\n' for line in lines), encoding='utf8')
        self.fetch = FakeWikidata(dict({'Q1': CHURCH}, **LABELS))

    def tearDown(self):
        self.tmp.cleanup()

    def enrich(self, fetch=None):
        return wf.enrich(self.map, store=wf.Store(self.root / 'cache'), fetch=fetch or self.fetch, emit=lambda _: None, pause=0)

    def rows(self):
        return [dict(f.split('=', 1) for f in line.split('\t') if f) for line in
                (self.map / 'poi_tags.tsv').read_text(encoding='utf8').split('\n')[:-1]]

    def test_points_get_their_facts_line_for_line(self):
        self.assertEqual(self.enrich(), 2)
        rows = self.rows()
        self.assertEqual(len(rows), 5, 'the lines stay aligned with pois.tsv')
        church = rows[0]
        self.assertEqual(church['wd:about'], 'церква в Києві')
        self.assertEqual(church['wd:about:en'], 'church in Kyiv')
        self.assertEqual(church['wd:inception'], '1754')
        self.assertEqual(church['wd:architect'], 'Бартоломео Растреллі')
        self.assertEqual(church['wd:architect:en'], 'Francesco Bartolomeo Rastrelli')
        self.assertEqual((church['wd:style'], church['wd:style:en']), ('бароко', 'Baroque'))
        self.assertEqual(church['wd:heritage'], "пам'ятка архітектури")
        self.assertNotIn('wd:heritage:en', church, 'one name in both languages is written once')
        self.assertEqual(church['wd:height'], '50.3')
        self.assertEqual(rows[1], {'osm': 'n2', 'shop': 'bakery'})
        self.assertEqual(rows[2], {})
        self.assertFalse([k for k in rows[3] if k.startswith('wd:')], 'a missing item adds nothing')
        self.assertEqual(rows[4]['wd:inception'], '1754', 'the first of several ids')
        # two requests: the points, then the names they refer to
        self.assertEqual([c['props'] for c in self.fetch.calls], ['descriptions|claims', 'labels'])
        self.assertEqual(self.fetch.calls[0]['ids'], 'Q1|Q99')
        self.assertFalse([c for c in self.fetch.calls if 'Q12' in c['ids']], 'no label of a deprecated value')

    def test_a_rebuild_asks_only_for_what_the_cache_lacks_and_is_the_same(self):
        self.enrich()
        first = (self.map / 'poi_tags.tsv').read_bytes()
        again = FakeWikidata({})
        self.assertEqual(self.enrich(again), 2)
        self.assertEqual(again.calls, [])
        self.assertEqual((self.map / 'poi_tags.tsv').read_bytes(), first, 'old wd: keys replaced, not doubled')

    def test_offline_the_map_is_left_as_it_was(self):
        before = (self.map / 'poi_tags.tsv').read_bytes()
        self.assertIsNone(self.enrich(FakeWikidata({}, offline_after=0)))
        self.assertEqual((self.map / 'poi_tags.tsv').read_bytes(), before)

    def test_many_points_go_fifty_a_request(self):
        lines = [f'osm=n{i}\twikidata=Q{i}' for i in range(1, 121)]
        (self.map / 'poi_tags.tsv').write_text(''.join(line + '\n' for line in lines), encoding='utf8')
        fetch = FakeWikidata({})
        self.enrich(fetch)
        self.assertEqual([len(c['ids'].split('|')) for c in fetch.calls], [50, 50, 20])


class BuildMapTests(unittest.TestCase):
    def test_the_index_says_how_many_got_facts_and_offline_it_asks_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = {}
            with mock.patch.dict(os.environ, {'EARTHNG_WIKIDATA': '1'}), \
                    mock.patch('wikidata_facts.enrich', return_value=None):
                build_map.wikidata(Path(tmp), index, emit=lambda _: None)
            self.assertNotIn('wikidata', index)
            with mock.patch.dict(os.environ, {'EARTHNG_WIKIDATA': '1'}), \
                    mock.patch('wikidata_facts.enrich', return_value=7):
                build_map.wikidata(Path(tmp), index, emit=lambda _: None)
            self.assertEqual((index['wikidata'], index['wikidataLicense']), (7, 'CC0-1.0'))
            with mock.patch.dict(os.environ, {'EARTHNG_WIKIDATA': '0'}), \
                    mock.patch('wikidata_facts.enrich', side_effect=AssertionError('asked')):
                self.assertEqual(build_map.wikidata(Path(tmp), {}, emit=lambda _: None), {})

    def test_the_worldmap_labels_every_key_it_is_given(self):
        text = (Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/worldmap.lua').read_text(encoding='utf8')
        for key in wf.KEYS:
            if not key.endswith(':en'):
                self.assertIn(f"['{key}']", text, key)


if __name__ == '__main__':
    unittest.main()
