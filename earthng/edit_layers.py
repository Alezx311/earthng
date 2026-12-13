"""Edits on the 2D map of EarthNG.exe: the game's layers, the features of an installed pack to pick,
a JOSM change file (.osc) as edits, a layer shared as one zip.

The same layer format as the game (earthng-edits-v1, edits.lua): the exe writes a layer straight
into the game's settings/earthng/edits/<name>.json, the game reads it at the next landing (or at
once, from the pause menu's Edits tab). pack_edits.py bakes a layer into a pack.
"""
import hashlib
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


# settings/earthng/edits/layers.json is the game's own file there: the order of the layers and
# which are off (editstore.lua), not a layer
RESERVED = ('layers',)
# the names every player has a layer under: shared under one of them, a layer would hide behind
# the receiver's own (editstore.lua: an own layer stands before a shared one of its name)
LOCAL = ('mine', 'osm-update')
BACKUPS = 5
# what a layer document carries beside its edits (edits.lua M.validate)
META = ('layer', 'title', 'author', 'license', 'note', 'assets', 'styles')


def layers_dir(user):
    return Path(user) / EDITS_DIR


def valid_name(name):
    return isinstance(name, str) and bool(NAME.match(name)) and name.lower() not in RESERVED


def name_for(title):
    """A layer's file name from a title in any script: its letters, digits, - and _ when it has
    some ("Kyiv yard" -> Kyiv-yard), else a name made of the title itself, the same each time
    ("Мій двір" -> layer-1f0c9a2b). The title stays in the document as written."""
    title = str(title or '').strip()
    name = re.sub(r'[^A-Za-z0-9_-]+', '-', title).strip('-_')[:64].strip('-_')
    if len(re.sub(r'[^A-Za-z0-9]', '', name)) < 2 or name.lower() in RESERVED:
        if not title:
            raise ValueError('a layer needs a name')
        name = 'layer-' + hashlib.sha1(title.encode('utf-8')).hexdigest()[:8]
    return name


def public_name(name, title=None):
    """The name a layer leaves this PC under (a shared zip, the hub): its own, but never "mine" or
    "osm-update". Such a layer takes its name from the title given for it."""
    if not valid_name(name):
        raise ValueError('bad layer name')
    if name.lower() not in LOCAL:
        return name
    wanted = name_for(title) if str(title or '').strip() else None
    if not wanted or wanted.lower() in LOCAL:
        raise ValueError(f'Give this layer a title of its own first: shared as "{name}" it would hide behind '
                         f'the layer "{name}" that every player has.')
    return wanted


def list_layers(user):
    """The player's own layers in the game's user folder: [{name, title, count, skipped?, error?}],
    count the edits the game takes, skipped those it leaves out."""
    out = []
    for path in sorted(layers_dir(user).glob('*.json')):
        name = path.stem
        if not valid_name(name):
            continue
        entry = {'name': name, 'title': name, 'count': 0}
        try:
            doc, skipped = pack_edits.read_sifted(path)
            entry.update(title=doc.get('title') or name, count=len(doc['edits']))
            if skipped:
                entry['skipped'] = len(skipped)
        except (OSError, ValueError) as exc:
            entry['error'] = str(exc)
        out.append(entry)
    return out


def read(user, name):
    """A layer as the game loads it (pack_edits.sift): (the layer with the edits the game takes,
    why each of the others is left out). An edit of another version or a slip of the hand does not
    close the rest of the layer to the page."""
    if not valid_name(name):
        raise ValueError('bad layer name')
    path = layers_dir(user) / f'{name}.json'
    if not path.is_file():
        return {'schema': pack_edits.SCHEMA, 'title': name, 'edits': []}, []
    return pack_edits.read_sifted(path)


def load_layer(user, name):
    return read(user, name)[0]


def merge(old, doc, baseline=None):
    """The layer to write: the file as it is now (old, or None) with what the page sends (doc).

    baseline: the ids of the edits the page read from the file. An edit of the file that is not
    among them was made since (in the game, or the page never opened this layer): it stays. One
    that is among them and that the page no longer sends was removed on the page: it goes. An edit
    of the page stands for the file's edit of its id. The file's title, author, licence and note
    stay unless the page sends its own."""
    base = set(baseline or ())
    sent = {e.get('id'): e for e in doc.get('edits') or [] if isinstance(e, dict)}
    edits, kept = [], set()
    for e in (old or {}).get('edits') or []:
        if e['id'] in sent:
            edits.append(sent[e['id']])
            kept.add(e['id'])
        elif e['id'] not in base:
            edits.append(e)
    edits += [e for e in doc.get('edits') or [] if not isinstance(e, dict) or e.get('id') not in kept]
    out = {'schema': pack_edits.SCHEMA}
    for key in META:
        value = doc.get(key) if doc.get(key) is not None else (old or {}).get(key)
        if value is not None:
            out[key] = value
    out['edits'] = edits
    return out


def write_layer(user, name, doc, baseline=None, dropped=None):
    """Write a layer the game reads: merged with the file as it is now (merge), atomically, the
    last BACKUPS files kept beside it as <name>.json.bak (the newest), .bak2 ... The edits of the
    file that the game leaves out (pack_edits.sift) are not written again: the backup keeps the
    file as it was, and dropped (a list) takes why each went. Returns (path, the layer as written)."""
    if not valid_name(name):
        raise ValueError('a layer name is letters, digits, - and _ ("layers" is the game\'s own file)')
    if not Path(user).is_dir():
        raise ValueError(f'{user} is not a BeamNG user folder: choose it in Settings')
    pack_edits.check(doc)
    folder = layers_dir(user)
    path = folder / f'{name}.json'
    old = None
    if path.is_file():
        try:
            old, skipped = pack_edits.read_sifted(path)
        except (OSError, ValueError) as error:
            # (not a layer document at all: there is nothing to merge with, and written over, what
            # it holds would be gone; the player mends or moves it first)
            raise ValueError(f'the layer file {path.name} in the game folder is not a layer document '
                             f'({error}): save under another name, or mend or remove that file') from None
        if dropped is not None:
            dropped.extend(skipped)
    merged = merge(old, doc, baseline)
    pack_edits.check(merged)
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(merged, ensure_ascii=False, indent=1)
    if old is not None and path.read_text(encoding='utf-8') == text:
        return path, merged
    tmp = folder / f'{name}.json.part'
    tmp.write_text(text, encoding='utf-8')
    if path.is_file():
        backups = [folder / f'{name}.json.bak'] + [folder / f'{name}.json.bak{n}' for n in range(2, BACKUPS + 1)]
        for older, newer in zip(reversed(backups), reversed(backups[:-1])):
            if newer.is_file():
                newer.replace(older)
        path.replace(backups[0])
    tmp.replace(path)
    return path, merged


def save_layer(user, name, doc, baseline=None):
    """write_layer, for its path."""
    return write_layer(user, name, doc, baseline)[0]


def share_layer(user, name, out_dir, title=None):
    """The layer as a mod zip (earthng/edits/<name>/edits.json inside): drop it into mods/ to have
    it, or send it. The name inside is the layer's public one (public_name), never "mine". Returns
    its path."""
    doc = load_layer(user, name)
    shared = public_name(name, title or (doc.get('title') if doc.get('title') != name else None))
    if title:
        doc = dict(doc, title=str(title).strip())
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'earthng_edits_{shared}.zip'
    data = json.dumps(dict(doc, layer=shared), ensure_ascii=False, indent=1).encode('utf-8')
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(pack_edits.ENTRY.format(name=shared), data)
    return path


def _boxes(*sources):
    """The [lon0, lat0, lon1, lat1] boxes of the first source that has some: a list of boxes, or one box."""
    for source in sources:
        if isinstance(source, list) and len(source) == 4 and all(isinstance(v, (int, float)) for v in source):
            source = [source]
        boxes = [[round(float(v), 5) for v in b] for b in source or []
                 if isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)]
        if boxes:
            return boxes
    return []


def _pack_row(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        top = next((n for n in names if n.count('/') == 3 and n.startswith('earthng/countries/')
                    and n.endswith('/manifest.json')), None)
        if top:
            m = json.loads(z.read(top))
            if m.get('kind') != 'earthng-country':
                return None
            # every box of every region (Ukraine: 1447): cut short, the pack would not be found
            # under most of its own land
            cover = [b for r in m.get('regions') or [] for b in _boxes(r.get('coverage'), r.get('bounds'))]
            return {'file': path.name, 'path': str(path), 'id': m.get('id'),
                    'title': m.get('title') or m.get('id'), 'coverage': cover or _boxes(m.get('coverage'), m.get('bounds'))}
        regions = [n for n in names if n.startswith('earthng/countries/') and n.count('/') == 5
                   and '/regions/' in n and n.endswith('/manifest.json')]
        if not regions:
            return None
        # an area pack: the square is in its region's own manifest
        cover = []
        for entry in regions:
            m = json.loads(z.read(entry))
            cover += _boxes(m.get('coverage'), m.get('bounds'))
        country = regions[0].split('/')[2]
        return {'file': path.name, 'path': str(path), 'id': country,
                'title': f'{country} · {regions[0].split("/")[-2]}', 'coverage': cover}


_PACK_ROWS = {}


def installed_packs(user):
    """The country packs in the game's mods folder, an area pack (one region, no country manifest)
    too: [{file, path, id, title, coverage}], coverage all the [lon0, lat0, lon1, lat1] boxes it
    covers. (A pack's row is read once per file as it is: a country's manifests are megabytes.)"""
    out = []
    for path in sorted((Path(user) / 'mods').glob('*.zip')):
        try:
            stat = path.stat()
            key = (str(path), stat.st_mtime_ns, stat.st_size)
            if key not in _PACK_ROWS:
                for stale in [k for k in _PACK_ROWS if k[0] == key[0]]:
                    del _PACK_ROWS[stale]
                _PACK_ROWS[key] = _pack_row(path)
            if _PACK_ROWS[key]:
                out.append(dict(_PACK_ROWS[key]))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            continue
    return out


def pack_at(packs, lat, lon):
    """The first of installed_packs' rows that covers the point, or None (edit.js packHere does the same)."""
    for p in packs:
        if any(b[0] <= lon <= b[2] and b[1] <= lat <= b[3] for b in p['coverage']):
            return p
    return None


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
    reader = pack_read.PackReader(pack)
    try:
        found = pack_read.features_in(reader, *box, kinds=PAGE_KINDS)
    finally:
        reader.zip.close()          # (left to the collector, an open pack cannot be baked into)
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
    """The kind of feature the game would make of a way with these tags, or None: a road is a way the
    game drives (osmrules.lua drivable), a footway or a track a line; a road under construction, a
    closed one or a square (area=yes) is neither."""
    if any(k in tags for k in BUILDING_KEYS):
        return 'buildings'
    if 'highway' in tags:
        if pack_edits.drivable(tags):
            return 'roads'
        return 'lines' if pack_edits.path_line(tags) else None
    if any(k in tags for k in ('landuse', 'natural', 'leisure', 'amenity')) and tags.get('natural') != 'tree':
        return 'areas'
    if 'barrier' in tags:
        return 'lines'
    return None


def _float(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def import_osc(text, known=None):
    """The edits of a JOSM change file: a new closed way with a building, land or a new road is an
    add; a modified building way (its tags) is a tag edit of the pack's building (2 x way id), a
    deleted one a hide. JOSM writes a way it retagged or deleted without its nodes: its place is
    taken from known, {pack building id: target} of the pack's buildings on the map now (features);
    not found there, the way is counted as unplaced. Tags the game refuses (no value, over 255
    bytes) are left out, an edit it would refuse is skipped. Returns (edits, stats)."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f'not an OSM change file (.osc): {error}') from None
    known = known or {}
    nodes = {}
    for n in root.iter('node'):
        lat, lon = _float(n.get('lat')), _float(n.get('lon'))
        if lat is not None and lon is not None:
            nodes[n.get('id')] = [lat, lon]
    edits = []
    stats = {'add': 0, 'tag': 0, 'hide': 0, 'skipped': 0, 'unplaced': 0}

    def put(count, *made):
        if any(pack_edits.problem(e) for e in made):
            stats['skipped'] += 1
            return
        edits.extend(made)
        stats[count] += 1

    def new_id():
        return str(uuid.uuid4())

    for action in root:
        what = action.tag
        for way in action.findall('way'):
            tags, _ = pack_edits.clean_tags({t.get('k'): t.get('v') for t in way.findall('tag')})
            refs = [nd.get('ref') for nd in way.findall('nd')]
            pts = [nodes[r] for r in refs if r in nodes]
            placed = bool(refs) and len(pts) == len(refs) and len(pts) >= 2
            try:
                wid = int(way.get('id'))
            except (TypeError, ValueError):
                stats['skipped'] += 1
                continue
            if what != 'create' and not placed:
                # (a deleted way has no tags in the file: a building, if the pack has one of its id)
                t = known.get(f'{2 * wid}:0') if wid > 0 else None
                if t is None:
                    stats['unplaced' if (what == 'delete' or _kind_of(tags) == 'buildings') else 'skipped'] += 1
                elif what == 'delete':
                    put('hide', {'id': new_id(), 'op': 'hide', 'target': t})
                elif _kind_of(tags) == 'buildings':
                    put('tag', {'id': new_id(), 'op': 'tag', 'target': t, 'set': tags})
                else:
                    stats['skipped'] += 1
                continue
            kind = _kind_of(tags)
            if not kind or not placed:
                stats['skipped'] += 1
                continue
            closed = len(refs) > 3 and refs[0] == refs[-1]
            ring = pts[:-1] if closed else pts
            if what == 'create':
                e = {'id': new_id(), 'op': 'add', 'kind': kind, 'tags': tags}
                if kind in ('buildings', 'areas'):
                    if not closed:
                        stats['skipped'] += 1
                        continue
                    e['ring'] = ring
                else:
                    e['line'] = pts
                put('add', e)
            elif kind == 'buildings' and closed and wid > 0:
                lats = [p[0] for p in ring]
                lons = [p[1] for p in ring]
                t = {'kind': 'buildings', 'id': f'{2 * wid}:0', 'at': [sum(lats) / len(lats), sum(lons) / len(lons)],
                     'box': [min(lats), min(lons), max(lats), max(lons)]}
                if what == 'delete':
                    put('hide', {'id': new_id(), 'op': 'hide', 'target': t})
                else:
                    put('tag', {'id': new_id(), 'op': 'tag', 'target': t, 'set': tags},
                        {'id': new_id(), 'op': 'shape', 'target': t, 'ring': ring})
            else:
                stats['skipped'] += 1
    pack_edits.check({'schema': pack_edits.SCHEMA, 'edits': edits})
    return edits, stats
