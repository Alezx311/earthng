"""Wikidata facts of the map's points for the encyclopedia card (docs/POI.md "Енциклопедія").

A point whose OSM tags name its Wikidata item (wikidata=Q123) gets what Wikidata says of it,
appended to its poi_tags.tsv line as wd:* keys:

  wd:about, wd:about:en         its one-line description (Ukrainian, else English; and English)
  wd:inception                  the year it was built or founded ('~1930' when known only roughly)
  wd:architect, wd:architect:en its architects' names
  wd:style, wd:style:en         its architectural style
  wd:heritage, wd:heritage:en   the heritage lists it is on
  wd:height                     its height in metres

Wikidata is CC0, so these facts can ship in a pack (Wikipedia's text is CC BY-SA and does not).
They are read at pack build, 50 items a request, one request at a time, and cached under
data/wikidata/ so a rebuild asks again only for new items. Offline, or when Wikidata does not
answer, the map is built without them and asks again on its next build.

python earthng/wikidata_facts.py out/map-data/ukraine     (adds them to a built map in place)
"""
import json
import os
from pathlib import Path
import re
import time
import urllib.parse
import urllib.request

import tls

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'data' / 'wikidata'
API = 'https://www.wikidata.org/w/api.php'
AGENT = 'EarthNG/1.1 (https://github.com/alezx311/EarthNG; map point facts at pack build)'
BATCH = 50            # ids a wbgetentities request (the API's most for anonymous clients)
PAUSE = .2            # s between requests
VALUE = 160           # characters of a value kept (build_map.POI_VALUE)
LANGS = ('uk', 'en')
METRE = 'http://www.wikidata.org/entity/Q11573'
QID = re.compile(r'^Q[1-9][0-9]{0,11}$')
# the claims read: inception, architect, architectural style, heritage designation, height
INCEPTION, ARCHITECT, STYLE, HERITAGE, HEIGHT = 'P571', 'P84', 'P149', 'P1435', 'P2048'
NAMED = (('architect', ARCHITECT), ('style', STYLE), ('heritage', HERITAGE))
# the keys a poi_tags.tsv line gets, in order (worldmap.lua DETAIL, poicard.lua)
KEYS = ('wd:about', 'wd:about:en', 'wd:inception', 'wd:architect', 'wd:architect:en', 'wd:style', 'wd:style:en',
        'wd:heritage', 'wd:heritage:en', 'wd:height')


class Offline(Exception):
    """Wikidata did not answer: the facts wait for the next build."""


def fetch_json(params, timeout=30):
    """One API request; its JSON. Raises Offline on any network or HTTP failure."""
    query = urllib.parse.urlencode(dict(params, format='json', maxlag=5))
    request = urllib.request.Request(f'{API}?{query}', headers={'User-Agent': AGENT, 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=tls.context()) as response:
            data = json.loads(response.read().decode('utf8'))
    except (OSError, ValueError) as error:
        raise Offline(str(error)) from error
    if isinstance(data, dict) and data.get('error'):
        raise Offline(str(data['error'].get('code') or data['error']))
    return data


def qid(value):
    """The first Wikidata id of an OSM wikidata= value ('Q123;Q456' -> 'Q123'), else None."""
    first = str(value or '').split(';')[0].strip()
    return first if QID.match(first) else None


def _text(entity, field, lang):
    value = (entity.get(field) or {}).get(lang)
    return ' '.join(str(value.get('value', '')).split()) if isinstance(value, dict) else ''


def _values(entity, prop):
    """The values of a claim, preferred rank first and deprecated ones left out."""
    claims = [c for c in (entity.get('claims') or {}).get(prop, ()) if c.get('rank') != 'deprecated']
    claims.sort(key=lambda c: c.get('rank') != 'preferred')
    out = []
    for claim in claims:
        snak = claim.get('mainsnak') or {}
        if snak.get('snaktype') == 'value':
            out.append((snak.get('datavalue') or {}).get('value'))
    return out


def year(value):
    """A Wikidata time as a year: '1037', '-500', or '~1930' when its precision is coarser than a year."""
    if not isinstance(value, dict):
        return None
    match = re.match(r'^([+-])0*(\d+)-', str(value.get('time', '')))
    if not match or match.group(2) == '':
        return None
    number = int(match.group(2)) * (-1 if match.group(1) == '-' else 1)
    if number == 0:
        return None
    return str(number) if int(value.get('precision') or 0) >= 9 else f'~{number}'


def metres(value):
    """A Wikidata quantity in metres as text ('96', '12.5'), else None (other units are left out)."""
    if not isinstance(value, dict) or value.get('unit') != METRE:
        return None
    try:
        amount = float(value.get('amount'))
    except (TypeError, ValueError):
        return None
    if not 0 < amount < 10000:
        return None
    return f'{amount:.1f}'.rstrip('0').rstrip('.')


def facts_of(entity):
    """What the card needs of one entity: {'about': {lang: text}, 'inception', 'height',
    'architect' / 'style' / 'heritage': [Q-ids]}; the named items still to be labelled."""
    out = {'about': {lang: _text(entity, 'descriptions', lang) for lang in LANGS if _text(entity, 'descriptions', lang)}}
    for value in _values(entity, INCEPTION):
        if year(value):
            out['inception'] = year(value)
            break
    for value in _values(entity, HEIGHT):
        if metres(value):
            out['height'] = metres(value)
            break
    for name, prop in NAMED:
        ids = []
        for value in _values(entity, prop):
            ref = value.get('id') if isinstance(value, dict) else None
            if ref and QID.match(ref) and ref not in ids:
                ids.append(ref)
        if ids:
            out[name] = ids[:4]
    return out


class Store:
    """The cache: entities' facts and items' labels by Q-id, in data/wikidata/."""

    def __init__(self, directory=CACHE):
        self.directory = Path(directory)
        self.entities = self._read('entities.json')
        self.labels = self._read('labels.json')

    def _read(self, name):
        try:
            data = json.loads((self.directory / name).read_text(encoding='utf8'))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self):
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            for name, data in (('entities.json', self.entities), ('labels.json', self.labels)):
                temp = self.directory / (name + '.tmp')
                temp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')), encoding='utf8')
                os.replace(temp, self.directory / name)
        except OSError:
            pass   # an unwritable cache only costs the next build its requests


def _batches(ids, size=BATCH):
    ids = list(ids)
    for i in range(0, len(ids), size):
        yield ids[i:i + size]


def fill(store, ids, fetch=fetch_json, emit=print, pause=PAUSE):
    """Fetch the facts of the ids the cache lacks, then the labels of the items they name. A
    missing item is cached as {} so it is not asked for again. Raises Offline (the cache keeps
    what came before it)."""
    wanted = sorted({q for q in ids if q not in store.entities})
    if wanted:
        emit(f'Wikidata: facts of {len(wanted)} points')
    for n, batch in enumerate(_batches(wanted)):
        if n and pause:
            time.sleep(pause)
        data = fetch({'action': 'wbgetentities', 'ids': '|'.join(batch), 'props': 'descriptions|claims',
                      'languages': '|'.join(LANGS)})
        entities = data.get('entities') or {}
        for q in batch:
            entity = entities.get(q) or {}
            # a redirect answers under the item it now is
            if 'missing' in entity or not entity:
                entity = next((e for e in entities.values() if isinstance(e, dict) and e.get('redirects', {}).get('from') == q), {})
            store.entities[q] = facts_of(entity) if entity and 'missing' not in entity else {}
    named = sorted({ref for q in ids for name, _ in NAMED for ref in store.entities.get(q, {}).get(name, ())
                    if ref not in store.labels})
    if named:
        emit(f'Wikidata: names of {len(named)} architects, styles and lists')
    for n, batch in enumerate(_batches(named)):
        if (n or wanted) and pause:
            time.sleep(pause)
        data = fetch({'action': 'wbgetentities', 'ids': '|'.join(batch), 'props': 'labels', 'languages': '|'.join(LANGS)})
        entities = data.get('entities') or {}
        for ref in batch:
            entity = entities.get(ref) or {}
            store.labels[ref] = {lang: _text(entity, 'labels', lang) for lang in LANGS if _text(entity, 'labels', lang)}


def _clean(text):
    return ' '.join(str(text).replace('\t', ' ').split())[:VALUE]


def keys_of(store, q):
    """The wd:* keys of an item, [(key, value)] in KEYS order, from the cache."""
    facts = store.entities.get(q) or {}
    out = {}
    about = facts.get('about') or {}
    if about.get('uk') or about.get('en'):
        out['wd:about'] = about.get('uk') or about['en']
        if about.get('en') and about.get('en') != out['wd:about']:
            out['wd:about:en'] = about['en']
    if facts.get('inception'):
        out['wd:inception'] = facts['inception']
    for name, _ in NAMED:
        uk, en = [], []
        for ref in facts.get(name, ()):
            label = store.labels.get(ref) or {}
            if label.get('uk') or label.get('en'):
                uk.append(label.get('uk') or label['en'])
                en.append(label.get('en') or label.get('uk'))
        if uk:
            out[f'wd:{name}'] = '; '.join(uk)
            if en != uk:
                out[f'wd:{name}:en'] = '; '.join(en)
    if facts.get('height'):
        out['wd:height'] = facts['height']
    return [(key, _clean(out[key])) for key in KEYS if out.get(key)]


def _line_qid(line):
    for field in line.rstrip('\n').split('\t'):
        if field.startswith('wikidata='):
            return qid(field[len('wikidata='):])
    return None


def enrich(directory, store=None, fetch=fetch_json, emit=print, pause=PAUSE):
    """Add the wd:* keys to a built map's poi_tags.tsv in place. Returns the number of points that
    got facts, or None when Wikidata did not answer (the file is left as it was)."""
    path = Path(directory) / 'poi_tags.tsv'
    if not path.exists():
        return 0
    lines = path.read_text(encoding='utf8').split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    ids = {q for q in map(_line_qid, lines) if q}
    if not ids:
        return 0
    store = store or Store()
    try:
        fill(store, ids, fetch=fetch, emit=emit, pause=pause)
    except Offline as error:
        store.save()
        emit(f'Wikidata: no answer ({error}); the map is built without its facts')
        return None
    store.save()
    count, out = 0, []
    for line in lines:
        fields = [f for f in line.split('\t') if f and not f.startswith('wd:')] if line else []
        q = _line_qid(line)
        extra = keys_of(store, q) if q else []
        if extra:
            count += 1
        out.append('\t'.join(fields + [f'{k}={v}' for k, v in extra]))
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(''.join(line + '\n' for line in out), encoding='utf8', newline='\n')
    os.replace(temp, path)
    emit(f'Wikidata: facts for {count} of {len(ids)} points')
    return count


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('map', type=Path, help='a built map directory (it holds poi_tags.tsv and index.json)')
    args = parser.parse_args()
    got = enrich(args.map)
    index = args.map / 'index.json'
    if got is not None and index.exists():
        data = json.loads(index.read_text(encoding='utf8'))
        data['wikidata'] = got
        index.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')), encoding='utf8')
