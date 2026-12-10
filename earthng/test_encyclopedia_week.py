"""The weekly encyclopedia update: players' articles go into the sections that hold them, and nothing else changes."""
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

import cloud_publish
import encyclopedia_week
import pack_sections
from test_cloud_publish import Bucket
from test_pack_sections import BOXES, EAST, ROOT, WEST, country_pack


def article(ident, lat, lon, status='approved', created='2026-12-01T10:00:00Z'):
    return {'id': ident, 'kind': 'article', 'status': status, 'created': created, 'author': 'Oksana', 'suggestion': {
        'kind': 'article', 'lang': 'en', 'lat': lat, 'lon': lon, 'title': 'Place', 'area': 'Land',
        'summary': 'Two sentences.', 'source': 'Atlas', 'url': 'https://example.org/place'}}


def mark(ident, key, created, **words):
    return {'id': ident, 'kind': 'type', 'status': 'approved', 'created': created, 'author': 'Taras',
            'suggestion': dict({'kind': 'type', 'key': key, 'isNew': False}, **words)}


class Suggestions(unittest.TestCase):
    def test_only_approved_articles_become_guide_entries_in_the_game_form(self):
        got = encyclopedia_week.articles_of([article('e-00000000a1', 50.5, 12.0), article('e-00000000a2', 50.5, 12.0, 'pending'),
                                             {'id': 'x', 'kind': 'article', 'status': 'approved', 'suggestion': {}}])
        self.assertEqual([a['id'] for a in got], ['e-00000000a1'])
        self.assertEqual(set(got[0]), {'id', 'lat', 'lon', 'minZoom', 'title', 'area', 'summary', 'source', 'url', 'credit', 'licence', 'lang'})
        self.assertEqual(got[0]['credit'], 'Oksana')
        # written in one language: the game's both fields carry it until a locale set translates it
        self.assertEqual(got[0]['title'], {'uk': 'Place', 'en': 'Place'})

    def test_an_article_sent_with_both_languages_keeps_them(self):
        old = article('e-00000000a3', 50.5, 12.0)
        old['suggestion'].update(title={'uk': 'Місце', 'en': 'Place'}, area={'uk': 'Край', 'en': 'Land'},
                                 summary={'uk': 'Два речення.', 'en': 'Two sentences.'})
        del old['suggestion']['lang']
        got = encyclopedia_week.articles_of([old])[0]
        self.assertEqual(got['title'], {'uk': 'Місце', 'en': 'Place'})
        self.assertNotIn('lang', got)

    def test_a_later_suggestion_takes_the_place_of_an_earlier_field_by_field(self):
        marks = encyclopedia_week.marks_of([
            mark('e-00000000b2', 'historic=castle', '2026-12-03', lang='en', text='New.'),
            mark('e-00000000b3', 'historic=castle', '2026-12-04', lang='uk', text='Нове.'),
            mark('e-00000000b1', 'historic=castle', '2026-12-01', lang='en', name='Castle ruin', text='Old.'),
        ])
        castle = marks['historic=castle']
        self.assertEqual((castle['en'], castle['textEn'], castle['textUk']), ('Castle ruin', 'New.', 'Нове.'))
        self.assertNotIn('uk', castle)
        self.assertEqual(castle['ids'], ['e-00000000b1', 'e-00000000b2', 'e-00000000b3'])


class Sections(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.folder = Path(self.work.name)
        self.pack = self.folder / 'earthng_testland.zip'
        country_pack(self.pack)

    def tearDown(self):
        self.work.cleanup()

    def test_an_article_goes_into_its_section_only_and_the_other_keeps_its_bytes(self):
        plain = pack_sections.cut(self.pack, self.folder / 'plain', emit=lambda *_: None)
        east = encyclopedia_week.articles_of([article('e-00000000c1', 50.5, 12.0)])
        guided = pack_sections.cut(self.pack, self.folder / 'guided', emit=lambda *_: None, guide=east)
        sha = lambda result: {s['region']: s['sha256'] for s in result['sections']}
        self.assertEqual(sha(plain)[WEST], sha(guided)[WEST])
        self.assertNotEqual(sha(plain)[EAST], sha(guided)[EAST])
        with zipfile.ZipFile(self.folder / 'guided' / f'earthng_testland_r-{EAST}.zip') as z:
            self.assertEqual(json.loads(z.read(f'{ROOT}sections/r-{EAST}/guide.json')), east)
        self.assertEqual(guided['left'], plain['left'])

    def test_attach_adds_the_guide_to_a_fresh_build_once(self):
        articles = encyclopedia_week.articles_of([article('e-00000000d1', 50.5, 10.5), article('e-00000000d2', 10.0, 10.0)])
        self.assertEqual(encyclopedia_week.attach(self.pack, articles), 1)
        self.assertEqual(encyclopedia_week.attach(self.pack, articles), 0)
        with zipfile.ZipFile(self.pack) as z:
            self.assertEqual([a['id'] for a in json.loads(z.read(ROOT + 'guide.json'))], ['e-00000000d1'])
        # the root guide splits into the sections like any other
        result = pack_sections.cut(self.pack, self.folder / 'cut', emit=lambda *_: None)
        self.assertEqual(result['left'], [])


class Update(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.folder = Path(self.work.name)
        self.pack = self.folder / 'earthng_testland.zip'
        country_pack(self.pack)
        self.bucket = Bucket()
        self.recipe = {'revision': 3, 'options': {}}
        cloud_publish.publish(self.bucket, 'packs', self.pack, self.folder / 'first', published='2026-12-01T00:00:00Z',
                              emit=lambda *_: None, recipe=self.recipe)
        self.fetched = []
        self.kept = encyclopedia_week.CACHE, encyclopedia_week.MARKS_FILE
        encyclopedia_week.CACHE = self.folder / 'cache'
        encyclopedia_week.MARKS_FILE = self.folder / 'marks.json'

    def tearDown(self):
        encyclopedia_week.CACHE, encyclopedia_week.MARKS_FILE = self.kept
        self.work.cleanup()

    def fetch(self, key, target):
        self.fetched.append(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.pack, target)

    def run_update(self, suggestions, dry=False):
        self.bucket.puts.clear()
        return encyclopedia_week.update(self.bucket, 'packs', suggestions, self.folder / 'work', dry=dry, emit=lambda *_: None,
                                        fetch_pack=self.fetch, today='2026-12-13')

    def test_the_country_is_published_again_with_only_the_section_that_gained_an_article(self):
        suggestions = [article('e-00000000e1', 50.5, 12.0), article('e-00000000e2', -33.9, 18.4),
                       mark('e-00000000e3', 'historic=castle', '2026-12-02', lang='en', text='New.')]
        dry = self.run_update(suggestions, dry=True)
        self.assertEqual((dry['countries'], dry['published'], self.fetched), (['testland'], [], []))
        done = self.run_update(suggestions)
        self.assertEqual(done['published'], ['testland'])
        sent = [k for k in self.bucket.puts if k.endswith('.zip')]
        self.assertEqual(len(sent), 1)
        self.assertIn(f'r-{EAST}', sent[0])
        country = json.loads(self.bucket.objects[json.loads(self.bucket.objects['index.json'])['countries'][0]['index']])
        self.assertEqual(country['recipe'], self.recipe)   # the fleet still sees it as current
        # the article in no published pack waits; the mark goes out with the update
        self.assertEqual(done['shipped'], ['e-00000000e1', 'e-00000000e3'])
        self.assertEqual(json.loads(self.bucket.objects['encyclopedia/marks.json'])['marks']['historic=castle']['textEn'], 'New.')
        self.assertEqual(len(encyclopedia_week.cached_articles(self.folder / 'cache')), 2)
        # a second week with nothing new publishes nothing
        again = self.run_update(suggestions)
        self.assertEqual((again['countries'], [k for k in self.bucket.puts if k.endswith('.zip')]), ([], []))


if __name__ == '__main__':
    unittest.main()
