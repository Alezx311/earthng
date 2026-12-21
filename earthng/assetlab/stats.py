"""What the 2D asset library holds so far, as the site's library/index.json (earthng-library-v1).

    python earthng/assetlab/stats.py                 # data/library2d/index.json + samples + a look sheet
    python earthng/assetlab/stats.py --publish       # the same, then to dl.earthng.com/library/
    python earthng/assetlab/stats.py --publish --done

Counts come from the manifest pulled beside the pictures (pull.sh), the plan from spec.jobs().
Samples are small copies of a few pictures a class, from different subjects; a picture of an object
whose corners are not the magenta it was asked on (a frame, a wall) is not taken as a sample.
"""
import argparse
import colorsys
import datetime
import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import spec  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / 'data' / 'library2d'
PUBLIC = 'https://dl.earthng.com/'
CLASS_TITLES = {'window': 'Windows', 'window_night': 'Windows at night', 'door': 'Doors', 'gate': 'Gates and garage doors',
                'front': 'Shop fronts', 'shopwindow': 'Shop window displays', 'signbody': 'Blank signs',
                'balcony': 'Balconies', 'detail': 'Facade details', 'fence': 'Fences', 'wall': 'Wall materials',
                'roof': 'Roof materials', 'ground': 'Ground and paving', 'mark': 'Stains and cracks',
                'cover': 'Manhole covers and drains', 'plant': 'Plants', 'picture': 'Murals and posters',
                'scatter': 'Small things on the ground', 'street': 'Street and yard surfaces'}
REGION_TITLES = {'eeu': 'Eastern Europe', 'ceu': 'Central and Western Europe', 'brit': 'Britain',
                 'nordic': 'Nordic countries', 'med': 'Mediterranean', 'usa': 'North America',
                 'swahili': 'East Africa', 'modern': 'Modern buildings', 'any': 'Anywhere'}
SAMPLES = 4          # a class
THUMB = 256


def magenta(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return .78 <= h <= .95 and s > .3 and v > .4


def clean(path, kind):
    """An object's picture with the asked background in all four corners."""
    if kind != 'object':
        return True
    with Image.open(path) as im:
        im = im.convert('RGB')
        w, h = im.size
        return all(magenta(im.getpixel(p)) for p in ((4, 4), (w - 5, 4), (4, h - 5), (w - 5, h - 5)))


def build(done=False):
    made = {}
    manifest = LIB / 'raw' / 'manifest.jsonl'
    if manifest.exists():
        for line in manifest.read_text(encoding='utf8').splitlines():
            if line.strip():
                j = json.loads(line)
                if (LIB / 'raw' / j['class'] / f"{j['id']}.png").exists():
                    made[j['id']] = j
    plan = spec.jobs()
    classes, regions = [], {}
    samples_dir = LIB / 'samples'
    samples_dir.mkdir(parents=True, exist_ok=True)
    samples = []
    for name, c in spec.CLASSES.items():
        mine = [j for j in made.values() if j['class'] == name]
        classes.append({'id': name, 'title': CLASS_TITLES[name], 'made': len(mine),
                        'planned': sum(1 for j in plan if j['class'] == name), 'subjects': len(c['subjects'])})
        for j in mine:
            regions[j['region']] = regions.get(j['region'], 0) + 1
        seen, n = set(), 0
        for j in sorted(mine, key=lambda j: (j['k'], j['seed'])):
            if n == SAMPLES:
                break
            source = LIB / 'raw' / name / f"{j['id']}.png"
            if j['key'] in seen or not clean(source, j['kind']):
                continue
            seen.add(j['key'])
            with Image.open(source) as im:
                im = im.convert('RGB')
                im.thumbnail((THUMB, THUMB), Image.LANCZOS)
                file = f'{name}-{n}.webp'
                im.save(samples_dir / file, quality=82, method=6)
                samples.append({'class': name, 'url': f'{PUBLIC}library/samples/{file}', 'w': im.width, 'h': im.height,
                                'file': file})
            n += 1
    first = next(iter(made.values()), {})
    doc = {'schema': 'earthng-library-v1',
           'updated': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'state': 'done' if done or len(made) >= len(plan) else 'generating',
           'pictures': len(made), 'planned': len(plan),
           'subjects': sum(len(c['subjects']) for c in spec.CLASSES.values()),
           'gpu_seconds': round(sum(j.get('seconds', 0) for j in made.values())),
           'gpu': '2 × RTX 4090', 'model': 'Z-Image Turbo' if 'Z-Image' in first.get('model', 'Z-Image') else first.get('model'),
           'classes': classes,
           'regions': [{'id': k, 'title': REGION_TITLES.get(k, k), 'made': v}
                       for k, v in sorted(regions.items(), key=lambda kv: -kv[1])],
           'samples': [{k: s[k] for k in ('class', 'url', 'w', 'h')} for s in samples]}
    (LIB / 'index.json').write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf8')
    sheet = Image.new('RGB', (SAMPLES * 2 * (THUMB + 8), ((len(classes) + 1) // 2) * (THUMB + 8)), (30, 30, 30))
    for s in samples:
        row = list(spec.CLASSES).index(s['class'])
        col = int(s['file'].rsplit('-', 1)[1].split('.')[0]) + (row % 2) * SAMPLES
        with Image.open(samples_dir / s['file']) as im:
            sheet.paste(im, (col * (THUMB + 8), (row // 2) * (THUMB + 8)))
    sheet.save(LIB / 'samples-look.jpg', quality=85)
    return doc, samples


def publish(doc, samples):
    import cloud
    api = cloud.store()
    bucket = cloud.resources()['buckets'][0]['name']
    for s in samples:
        cloud.put(api, bucket, f"library/samples/{s['file']}", LIB / 'samples' / s['file'], 600)
    cloud.put(api, bucket, 'library/index.json', json.dumps(doc, ensure_ascii=False).encode(), 60)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--publish', action='store_true')
    p.add_argument('--done', action='store_true')
    a = p.parse_args()
    doc, samples = build(a.done)
    print(doc['pictures'], 'of', doc['planned'], 'pictures,', round(doc['gpu_seconds'] / 3600, 1), 'GPU hours,', len(samples), 'samples')
    for c in doc['classes']:
        print(f"  {c['id']:14} {c['made']:5} / {c['planned']}")
    if a.publish:
        publish(doc, samples)
        print('published', PUBLIC + 'library/index.json')
