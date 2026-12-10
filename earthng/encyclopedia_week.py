"""The weekly update of the encyclopedia: players' approved suggestions go out to the packs.

Players suggest on earthng.com/encyclopedia/ (the hub, EarthNG-site worker/encyclopedia.ts); a
moderator approves. Once a week (cloud/server/earthng-encyclopedia.timer queues this as a job of
the build queue, so it never publishes beside a build) this:

  1. reads every approved and shipped suggestion from the hub (a moderator's key);
  2. articles: puts each into the guide.json of the pack sections whose coverage holds the place
     (pack_sections.cut `guide`) and publishes the country again with cloud_publish. A section
     whose articles did not change keeps its bytes and its key, so only the sections that gained
     an article are sent and only they need downloading again. The country's recipe is kept, so
     the fleet still sees the pack as current. The whole-country zip keeps its bytes; it gets the
     articles at its next fleet build (cloud_fleet.py attaches the cached ones);
  3. marks: writes encyclopedia/marks.json beside index.json (the approved names and two sentences
     of each mark, the latest per field) and data/encyclopedia/marks.json in this checkout, which
     the next planet release takes into poi_types (the card reads poi_lib.lua, built from it);
  4. tells the hub what went out (POST encyclopedia/shipped), so the site says since when.

In the bucket (https://dl.earthng.com/):

    encyclopedia/articles.json   every players' article, as the game's guide.json entries
    encyclopedia/marks.json      the approved words of the marks, by key=value
    encyclopedia/state.json      what each country was last published with (a digest of its articles)

    python earthng/encyclopedia_week.py plan            what would change (reads the hub and the bucket)
    python earthng/encyclopedia_week.py run [--dry]     publish it and mark it shipped

The moderator's key: EARTHNG_HUB_MODERATOR_KEY, else ~/.earthng/hub-moderator.key.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

import cloud
import cloud_publish
import pack_sections

ROOT = Path(__file__).resolve().parent.parent
HUB = os.environ.get('EARTHNG_HUB', 'https://earthng.com/api/hub/v1/')
DOWNLOADS = os.environ.get('EARTHNG_DOWNLOADS', 'https://dl.earthng.com/')
CACHE = ROOT / 'out' / 'encyclopedia'
MARKS_FILE = ROOT / 'data' / 'encyclopedia' / 'marks.json'
AGENT = 'EarthNG encyclopedia update'
SUGGESTION = re.compile(r'e-[0-9a-f]{10}\Z')
TAG = re.compile(r'[a-z][a-z0-9_:]{0,40}=[a-z0-9][a-z0-9_;:.-]{0,60}\Z')
MARK_FIELDS = ('uk', 'en', 'textUk', 'textEn')
LICENCE = 'CC-BY-4.0'


def moderator_key(environ=None):
    environ = os.environ if environ is None else environ
    key = environ.get('EARTHNG_HUB_MODERATOR_KEY', '').strip()
    if not key:
        path = Path.home() / '.earthng' / 'hub-moderator.key'
        key = path.read_text(encoding='utf-8').strip() if path.is_file() else ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', key):
        raise SystemExit('no moderator key: set EARTHNG_HUB_MODERATOR_KEY or write ~/.earthng/hub-moderator.key')
    return key


def hub_call(method, path, key, body=None, hub=HUB):
    data = None if body is None else json.dumps(body).encode('utf-8')
    headers = {'User-Agent': AGENT, 'Accept': 'application/json', 'Authorization': f'Bearer {key}'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(hub.rstrip('/') + '/' + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as answer:
        return json.loads(answer.read() or b'{}')


# --- what the suggestions become ----------------------------------------------------------------

LANGS = ('uk', 'en')
# a suggestion's words, written in one language, go to the game's field for that language
MARK_FIELD = {('name', 'uk'): 'uk', ('name', 'en'): 'en', ('text', 'uk'): 'textUk', ('text', 'en'): 'textEn'}


def _pair(value):
    """The game's {uk, en} of a text: a suggestion is written in one language (both fields carry it
    until a locale set translates it); one sent before the site spoke one language kept both."""
    if isinstance(value, str) and value:
        return {lang: value for lang in LANGS}
    if isinstance(value, dict):
        return {lang: str(value.get(lang, '')) for lang in LANGS}
    return None


def articles_of(suggestions):
    """The approved articles as the game's guide.json entries (planetMap.lua), oldest first."""
    out = []
    for s in sorted(suggestions, key=lambda s: s.get('created', '')):
        a = s.get('suggestion') or {}
        if s.get('kind') != 'article' or s.get('status') not in ('approved', 'shipped') or not SUGGESTION.match(str(s.get('id', ''))):
            continue
        lat, lon = a.get('lat'), a.get('lon')
        title, area, summary = _pair(a.get('title')), _pair(a.get('area')), _pair(a.get('summary'))
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or not (title and area and summary):
            continue
        entry = {'id': s['id'], 'lat': lat, 'lon': lon, 'minZoom': 12, 'title': title, 'area': area, 'summary': summary,
                 'source': str(a.get('source', '')), 'url': str(a.get('url', '')), 'credit': str(s.get('author', '')),
                 'licence': LICENCE}
        if a.get('lang') in LANGS:
            entry['lang'] = a['lang']
        out.append(entry)
    return out


def marks_of(suggestions):
    """The approved words of each mark: {key: {field: text, 'credits': [...], 'ids': [...]}}, the fields
    those of poi_types (uk, en, textUk, textEn); a later suggestion's field takes the place of an earlier one's."""
    out = {}
    for s in sorted(suggestions, key=lambda s: s.get('created', '')):
        t = s.get('suggestion') or {}
        key = str(t.get('key', ''))
        if s.get('kind') != 'type' or s.get('status') not in ('approved', 'shipped') or not TAG.match(key):
            continue
        entry = out.setdefault(key, {'new': bool(t.get('isNew')), 'credits': [], 'ids': []})
        words = {field: t[field] for field in MARK_FIELDS if isinstance(t.get(field), str) and t[field]}
        for part in ('name', 'text'):
            if t.get('lang') in LANGS and isinstance(t.get(part), str) and t[part]:
                words[MARK_FIELD[part, t['lang']]] = t[part]
        entry.update(words)
        if s.get('author') and s['author'] not in entry['credits']:
            entry['credits'].append(s['author'])
        entry['ids'].append(s['id'])
    return out


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')


def digest(articles):
    return hashlib.sha256(encode(articles)).hexdigest()[:16]


def by_country(index, articles):
    """{country: its articles} for every published country whose sections' boxes hold an article.
    A country's boxes come from its own index (sections' bounds); an article may fall in two."""
    out = {}
    for country, sections in index.items():
        boxes = [s['bounds'] for s in sections]
        mine = [a for a in articles if pack_sections.inside(a, boxes)]
        out[country] = mine
    return out


def changed(countries, state):
    """The countries whose articles differ from what they were last published with."""
    return sorted(c for c, mine in countries.items() if digest(mine) != (state.get(c) or digest([])))


# --- the cache a fleet build reads ------------------------------------------------------------------

def cached_articles(cache=CACHE):
    """The articles of the last weekly update, or [] (cloud_fleet.py puts them in the packs it builds)."""
    try:
        data = json.loads((Path(cache) / 'articles.json').read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def attach(pack, articles):
    """Add guide.json with the articles inside the pack's coverage to a freshly built pack that has none."""
    with zipfile.ZipFile(pack) as archive:
        names = set(archive.namelist())
        root = next((n[:-len('manifest.json')] for n in names if pack_sections.COUNTRY.match(n)), None)
        if root is None or root + 'guide.json' in names:
            return 0
        manifest = json.loads(archive.read(root + 'manifest.json'))
    boxes = [box for region in manifest.get('regions') or [] for box in region.get('coverage') or []]
    mine = [a for a in articles if pack_sections.inside(a, boxes)]
    if mine:
        with zipfile.ZipFile(pack, 'a', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(zipfile.ZipInfo(root + 'guide.json', date_time=pack_sections.DATE), encode(mine),
                             compress_type=zipfile.ZIP_DEFLATED)
    return len(mine)


# --- the update -----------------------------------------------------------------------------------

def published_countries(api, bucket):
    """{country: (top index entry, its own index)} of what the bucket serves now."""
    top = cloud.fetch(api, bucket, 'index.json')
    entries = (json.loads(top) if top else {}).get('countries') or []
    out = {}
    for entry in entries:
        own = cloud.fetch(api, bucket, entry['index']) if entry.get('index') else None
        if own:
            out[entry['id']] = (entry, json.loads(own))
    return out


def download(key, target, base=DOWNLOADS):
    request = urllib.request.Request(base.rstrip('/') + '/' + key, headers={'User-Agent': AGENT})
    target.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(request, timeout=120) as answer, open(target, 'wb') as out:
        shutil.copyfileobj(answer, out, 1 << 20)
    return target


def update(api, bucket, suggestions, work, dry=False, emit=print, publisher=cloud_publish.publish, fetch_pack=download,
           today=None):
    """Publish what the approved suggestions change. Returns {'countries', 'published', 'failed', 'shipped', 'marks'}."""
    today = today or datetime.date.today().isoformat()
    work = Path(work)
    articles, marks = articles_of(suggestions), marks_of(suggestions)
    countries = published_countries(api, bucket)
    raw_state = cloud.fetch(api, bucket, 'encyclopedia/state.json')
    state = json.loads(raw_state) if raw_state else {}
    placed = by_country({c: own['sections'] for c, (_, own) in countries.items()}, articles)
    todo = changed(placed, state)
    emit(f'{len(articles)} articles, {len(marks)} marks; {len(todo)} countries to publish again: {", ".join(todo) or "none"}')
    published, failed = [], []
    for country in todo:
        entry, own = countries[country]
        whole = own.get('whole')
        if not whole:
            emit(f'{country}: no whole-country zip published, left for its next fleet build')
            failed.append(country)
            continue
        emit(f'{country}: {len(placed[country])} articles -> {"would publish" if dry else "publishing"} {whole["key"]}')
        if dry:
            continue
        pack = work / 'packs' / whole['file']
        try:
            fetch_pack(whole['key'], pack)
            publisher(api, bucket, pack, work / 'cut' / country, recipe=own.get('recipe'), guide=placed[country],
                      emit=lambda line: emit('  ' + line))
            state[country] = digest(placed[country])
            published.append(country)
        except Exception as error:   # noqa: BLE001 - one country must not stop the others
            emit(f'  FAILED: {type(error).__name__}: {error}')
            failed.append(country)
        finally:
            pack.unlink(missing_ok=True)
            shutil.rmtree(work / 'cut' / country, ignore_errors=True)
    # what went out: articles in every country that now holds them, and every approved mark
    out_ids = {a['id'] for c, mine in placed.items() if c not in failed and (c in published or c not in todo) for a in mine}
    out_ids |= {i for entry in marks.values() for i in entry['ids']}
    shipped = sorted(s['id'] for s in suggestions if s.get('status') == 'approved' and s['id'] in out_ids)
    if not dry:
        cloud.put(api, bucket, 'encyclopedia/articles.json', encode(articles), 'index')
        cloud.put(api, bucket, 'encyclopedia/marks.json', encode({'schema': 'earthng-encyclopedia-marks-v1', 'updated': today,
                                                                   'licence': LICENCE, 'marks': marks}), 'index')
        cloud.put(api, bucket, 'encyclopedia/state.json', encode(state), 'index')
        CACHE.mkdir(parents=True, exist_ok=True)
        (CACHE / 'articles.json').write_text(json.dumps(articles, ensure_ascii=False, indent=1), encoding='utf-8')
        MARKS_FILE.parent.mkdir(parents=True, exist_ok=True)
        MARKS_FILE.write_text(json.dumps(marks, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return {'countries': todo, 'published': published, 'failed': failed, 'shipped': shipped, 'marks': len(marks)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', choices=('plan', 'run'))
    parser.add_argument('--dry', action='store_true', help='with run: say what would be published, change nothing')
    parser.add_argument('--work', type=Path, default=ROOT / 'out' / 'encyclopedia' / 'work')
    args = parser.parse_args(argv)
    key = moderator_key()
    suggestions = hub_call('GET', 'encyclopedia/release', key).get('suggestions') or []
    api, bucket = cloud.store(), cloud.resources()['buckets'][0]['name']
    dry = args.dry or args.what == 'plan'
    result = update(api, bucket, suggestions, args.work, dry=dry)
    if not dry and result['shipped']:
        answer = hub_call('POST', 'encyclopedia/shipped', key, {'ids': result['shipped'], 'update': datetime.date.today().isoformat()})
        print(f'hub: {answer.get("shipped", 0)} suggestions marked shipped')
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result['failed'] and not result['published'] else 0


if __name__ == '__main__':
    sys.exit(main())
