"""Edits on the 2D map of EarthNG.exe: the game's layers, the features of an installed pack to pick,
a JOSM change file (.osc) as edits, a layer shared as one zip.

The same layer format as the game (earthng-edits-v1, edits.lua): the exe writes a layer straight
into the game's settings/earthng/edits/<name>.json, the game reads it at the next landing (or at
once, from the pause menu's Edits tab). pack_edits.py bakes a layer into a pack.
"""
import json
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pack_edits
import pack_read

EDITS_DIR = Path('settings') / 'earthng' / 'edits'
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
# the features of a box sent to the page, at most, by kind (a city centre's 3 km holds thousands)
MOST = {'buildings': 4000, 'roads': 3000, 'areas': 1500, 'lines': 2000}
# points (trees, lamps, benches) are not drawn on the 2D map: "Clear here" takes them by area
PAGE_KINDS = ('buildings', 'roads', 'areas', 'lines')


def layers_dir(user):
    return Path(user) / EDITS_DIR


def list_layers(user):
    """The player's own layers in the game's user folder: [{name, title, count, error?}]."""
    out = []
    for path in sorted(layers_dir(user).glob('*.json')):
        name = path.stem
        if not NAME.match(name):
            continue
        entry = {'name': name, 'title': name, 'count': 0}
        try:
            doc = pack_edits.read_layer(path)
            entry.update(title=doc.get('title') or name, count=len(doc['edits']))
        except (OSError, ValueError) as exc:
            entry['error'] = str(exc)
        out.append(entry)
    return out


def load_layer(user, name):
    if not NAME.match(str(name)):
        raise ValueError('bad layer name')
    path = layers_dir(user) / f'{name}.json'
    if not path.is_file():
        return {'schema': pack_edits.SCHEMA, 'title': name, 'edits': []}
    return pack_edits.read_layer(path)


def save_layer(user, name, doc):
    """Write a layer the game reads (atomically); the old file stays as <name>.json.bak."""
    if not NAME.match(str(name)):
        raise ValueError('a layer name is letters, digits, - and _')
    pack_edits.check(doc)
    folder = layers_dir(user)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{name}.json'
    tmp = folder / f'{name}.json.part'
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    if path.is_file():
        path.replace(folder / f'{name}.json.bak')
    tmp.replace(path)
    return path


def share_layer(user, name, out_dir):
    """The layer as a mod zip (earthng/edits/<name>/edits.json inside): drop it into mods/ to have
    it, or send it. Returns its path."""
    doc = load_layer(user, name)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'earthng_edits_{name}.zip'
    data = json.dumps(dict(doc, layer=name), ensure_ascii=False, indent=1).encode('utf-8')
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(pack_edits.ENTRY.format(name=name), data)
    return path


def installed_packs(user):
    """The country packs in the game's mods folder, an area pack (one region, no country manifest)
    too: [{file, path, id, title, coverage}], coverage the [lon0, lat0, lon1, lat1] boxes it knows."""
    out = []
    for path in sorted((Path(user) / 'mods').glob('*.zip')):
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                top = next((n for n in names if n.count('/') == 3 and n.startswith('earthng/countries/')
                            and n.endswith('/manifest.json')), None)
                if top:
                    m = json.loads(z.read(top))
                    if m.get('kind') != 'earthng-country':
                        continue
                    cover = [b for r in m.get('regions') or [] for b in (r.get('coverage') or [])] or m.get('coverage') or []
                    out.append({'file': path.name, 'path': str(path), 'id': m.get('id'),
                                'title': m.get('title') or m.get('id'), 'coverage': cover[:64]})
                    continue
                regions = [n for n in names if n.startswith('earthng/countries/') and n.count('/') == 5
                           and '/regions/' in n and n.endswith('/manifest.json')]
                if regions:
                    country = regions[0].split('/')[2]
                    out.append({'file': path.name, 'path': str(path), 'id': country,
                                'title': f'{country} · {regions[0].split("/")[-2]}', 'coverage': []})
        except (OSError, ValueError, zipfile.BadZipFile):
            continue
    return out


def target_of(kind, f):
    """An edit's target for a pack feature read by pack_read (edits.lua M.targetOf)."""
    geo = f['geo']
    lats = [p[0] for p in geo]
    lons = [p[1] for p in geo]
    t = {'kind': kind, 'at': list(f['at']), 'box': [min(lats), min(lons), max(lats), max(lons)]}
    if kind == 'roads' and f.get('nodes'):
        t['nodes'] = [str(f['nodes'][0]), str(f['nodes'][-1])]
    else:
        fid = str(f['id'])
        if kind in ('areas', 'lines'):       # the whole OSM id: every part in every cell (edits.lua targetOf)
            fid = re.sub(r':\d+$', '', fid)
        if len(fid) <= 64:
            t['id'] = fid
    way = str((f.get('tags') or {}).get('e2r_way', '')) if kind == 'roads' else ''
    if way.isdigit() and len(way) <= 20:
        t['way'] = way
    if kind in ('roads', 'lines') and len(geo) >= 2:
        t['ends'] = [list(geo[0]), list(geo[-1])]
    return t


def features(pack, box):
    """The features of a pack in box [lat0, lon0, lat1, lon1] for the page: {kind: [{id, kind, tags,
    geo, target}]}, the closing point of a ring left out, coordinates to 7 places."""
    found = pack_read.features_in(pack, *box, kinds=PAGE_KINDS)
    out, cut = {}, {}
    for kind, items in found['features'].items():
        keep = []
        for f in items[:MOST.get(kind, 1000)]:
            geo = [[round(p[0], 7), round(p[1], 7)] for p in f['geo']]
            if kind in ('buildings', 'areas') and len(geo) > 3 and geo[0] == geo[-1]:
                geo = geo[:-1]
            keep.append({'id': f['id'], 'kind': f.get('kind'), 'tags': f.get('tags') or {}, 'geo': geo,
                         'width': f.get('width'), 'target': target_of(kind, f)})
        out[kind] = keep
        if len(items) > len(keep):
            cut[kind] = len(items)
    return {'region': found['region'], 'features': out, 'cut': cut}


# ---------------------------------------------------------------- a JOSM change file
BUILDING_KEYS = ('building', 'building:part')


def _kind_of(tags):
    if any(k in tags for k in BUILDING_KEYS):
        return 'buildings'
    if 'highway' in tags:
        return 'roads' if tags['highway'] not in ('footway', 'path', 'cycleway', 'steps', 'pedestrian', 'bridleway') else 'lines'
    if any(k in tags for k in ('landuse', 'natural', 'leisure', 'amenity')) and tags.get('natural') != 'tree':
        return 'areas'
    if 'barrier' in tags:
        return 'lines'
    return None


def import_osc(text):
    """The edits of a JOSM change file: a new closed way with a building, land or a new road is an
    add; a modified building way (its tags) is a tag edit of the pack's building (2 x way id), a
    deleted one a hide. Ways whose nodes the file does not hold are skipped: their place is not
    known. Returns (edits, stats)."""
    root = ET.fromstring(text)
    nodes = {}
    for n in root.iter('node'):
        if n.get('lat') and n.get('lon'):
            nodes[n.get('id')] = [float(n.get('lat')), float(n.get('lon'))]
    edits = []
    stats = {'add': 0, 'tag': 0, 'hide': 0, 'skipped': 0}
    for action in root:
        what = action.tag
        for way in action.findall('way'):
            tags = {t.get('k'): t.get('v') for t in way.findall('tag')}
            refs = [nd.get('ref') for nd in way.findall('nd')]
            pts = [nodes[r] for r in refs if r in nodes]
            kind = _kind_of(tags)
            if not kind or (refs and len(pts) < len(refs)) or len(pts) < 2:
                stats['skipped'] += 1
                continue
            closed = len(refs) > 3 and refs[0] == refs[-1]
            ring = pts[:-1] if closed else pts
            wid = int(way.get('id'))
            if what == 'create':
                e = {'id': str(uuid.uuid4()), 'op': 'add', 'kind': kind, 'tags': tags}
                if kind in ('buildings', 'areas'):
                    if not closed:
                        stats['skipped'] += 1
                        continue
                    e['ring'] = ring
                else:
                    e['line'] = pts
                edits.append(e)
                stats['add'] += 1
            elif kind == 'buildings' and closed and wid > 0:
                lats = [p[0] for p in ring]
                lons = [p[1] for p in ring]
                t = {'kind': 'buildings', 'id': f'{2 * wid}:0', 'at': [sum(lats) / len(lats), sum(lons) / len(lons)],
                     'box': [min(lats), min(lons), max(lats), max(lons)]}
                if what == 'delete':
                    edits.append({'id': str(uuid.uuid4()), 'op': 'hide', 'target': t})
                    stats['hide'] += 1
                else:
                    edits.append({'id': str(uuid.uuid4()), 'op': 'tag', 'target': t, 'set': tags})
                    edits.append({'id': str(uuid.uuid4()), 'op': 'shape', 'target': t, 'ring': ring})
                    stats['tag'] += 1
            else:
                stats['skipped'] += 1
    pack_edits.check({'schema': pack_edits.SCHEMA, 'edits': edits})
    return edits, stats
