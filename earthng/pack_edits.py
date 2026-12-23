"""The player's edits (mod/lua/ge/extensions/e2r/edits.lua) carried with a pack.

A layer of edits is one earthng-edits-v1 document: the game reads it from
settings/earthng/edits/<name>.json (the player's own) or /earthng/edits/<name>/edits.json inside any
mounted zip (a shared layer). Baking puts a layer into a pack's own zip at that second path, so the
pack arrives with its fixes and the game applies them like any shared layer (the player can turn it
off in the pause menu, Edits). The cells of the pack are not rewritten: the edits stay anchored by
OSM ids and places, so they also survive the next rebuild of the pack.

python earthng/pack_edits.py check LAYER.json
python earthng/pack_edits.py bake LAYER.json PACK.zip [--name NAME]
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

SCHEMA = 'earthng-edits-v1'
MAX = 20000
OPS = {'tag', 'hide', 'zone', 'ground', 'shape', 'add', 'node', 'rule'}
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z')
ENTRY = 'earthng/edits/{name}/edits.json'

# ---------------------------------------------------------------- the game's check, in Python
# edits.lua M.validate, field by field. The game leaves an edit it refuses out of a layer it loads
# (M.sift) and does not save into a layer that holds one (M.validate, all or nothing), so nothing
# here writes such an edit. test_pack_edits.py runs the same documents through both; when the
# game's check changes, that test says where. Lengths are bytes, as Lua counts them.
KINDS = {'roads', 'buildings', 'areas', 'lines', 'points'}
DOC_KEYS = {'schema', 'layer', 'title', 'author', 'license', 'note', 'edits', 'assets', 'styles'}
# five groups of hex, 36 characters (the game's M.uuid; uuid4 is one of them)
UUID = re.compile(r'^(?=.{36}\Z)[0-9a-f]+-[0-9a-f]+-[0-9a-f]+-[0-9a-f]+-[0-9a-f]+\Z')
TAGS_MOST = 200             # tags of one feature
TEXT_MOST = 255             # bytes of a tag's key or value
DRIVABLE = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'residential', 'unclassified', 'service',
            'living_street', 'road', 'raceway'}
RAILS = {'rail', 'light_rail', 'tram', 'narrow_gauge'}
SHAPE_REACH = 5000          # metres past its own box a feature may be drawn again or moved
TEE_END = 30                # metres from a tee's place to the end of the new road that joins there
# what the game keeps as path lines, not roads (osmrules.lua PATHS)
PATHS = {'footway', 'path', 'pedestrian', 'cycleway', 'steps', 'bridleway', 'track'}
ZONE_OPTIONS = {'houseStyle': str, 'houseCountry': str, 'kitStyle': str, 'kitWall': str, 'floraZone': str,
                'climate': str, 'maxTrees': float, 'maxGrass': float, 'maxRocks': float, 'forestSpacing': float,
                'groundSpacing': float, 'propSpacing': float, 'parkedCars': float, 'block': str,
                'buildingsLook': str, 'treesLook': str}
CLEAR = {'trees', 'props', 'fences', 'buildings'}
GROUND_MODES = {'flat', 'raise', 'lower', 'cover', 'raster', 'grade'}
COVER_KINDS = {'meadow', 'forest', 'park', 'paved', 'residential', 'water', 'farmland', 'orchard', 'vineyard',
               'scrub', 'heath', 'wetland', 'beach', 'bare_ground', 'bare_rock', 'scree', 'playground', 'parking',
               'grass'}
RASTER = {'most': 40000, 'side': 400, 'stepLo': 1, 'stepHi': 25, 'cm': 20000}
GEOM_OF = {'buildings': 'ring', 'areas': 'ring', 'roads': 'line', 'lines': 'line', 'points': 'pos'}
SHAPE_NUMBERS = {'e2r:yaw': (-360, 360), 'e2r:scale': (.05, 50), 'e2r:height': (-50, 500), 'e2r:z': (-30, 80),
                 'e2r:level': (-500, 9000), 'e2r:depth': (.1, 30)}
NODE_REACH = 60
NUMBER = re.compile(r'^\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*\Z')      # as Lua's tonumber reads a tag
HEX = re.compile(r'^\s*[+-]?0[xX][0-9a-fA-F]+\s*\Z')
NODE = re.compile(r'^-?[A-Za-z0-9_]+\Z')


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _short(s, most=TEXT_MOST):
    return isinstance(s, str) and 0 < len(s.encode('utf-8')) <= most


def _list(v):
    """A JSON array ({}: the game writes an empty table as an object), or None."""
    if isinstance(v, list):
        return v
    return [] if v == {} and isinstance(v, dict) else None


def _table(v):
    if isinstance(v, dict):
        return v
    return {} if v == [] and isinstance(v, list) else None


def _keys(t, allowed):
    t = _table(t)
    return t is not None and all(k in allowed for k in t)


def _lat(v):
    return _finite(v) and -85 <= v <= 85


def _lon(v):
    return _finite(v) and -180 <= v <= 180


def _point(p):
    return isinstance(p, list) and len(p) == 2 and _lat(p[0]) and _lon(p[1])


def _box(b):
    return (isinstance(b, list) and len(b) == 4 and _lat(b[0]) and _lon(b[1]) and _lat(b[2]) and _lon(b[3])
            and b[0] <= b[2] and b[1] <= b[3] and b[2] - b[0] < .2 and b[3] - b[1] < .3)


def tag_problem(key, value):
    """Why the game refuses one tag, or None."""
    if not isinstance(key, str) or not key:
        return 'a tag has no key'
    if len(key.encode('utf-8')) > TEXT_MOST:
        return f'the tag key {key[:24]}... is longer than {TEXT_MOST} bytes'
    if not isinstance(value, str) or not value:
        return f'the tag {key} has no value'
    if len(value.encode('utf-8')) > TEXT_MOST:
        return f'the value of {key} is longer than {TEXT_MOST} bytes'
    return None


def _tags_problem(t, what='tags'):
    t = _table(t)
    if t is None:
        return f'{what} must be an object of tags'
    if len(t) > TAGS_MOST:
        return f'{what} holds more than {TAGS_MOST} tags'
    for k, v in t.items():
        why = tag_problem(k, v)
        if why:
            return why
    return None


def clean_tags(tags):
    """The tags the game takes (a map's own tags may have an empty value or a text over 255 bytes),
    and how many were left out."""
    keep = {}
    for k, v in (tags or {}).items():
        if tag_problem(k, v) is None and len(keep) < TAGS_MOST:
            keep[k] = v
    return keep, len(tags or {}) - len(keep)


def _key_list(t):
    t = _list(t)
    return t is not None and len(t) <= TAGS_MOST and all(_short(k) for k in t)


def shape_path(s):
    """A model of a mounted mod: /art/.../x.dae (.cdae, .dts), no .., no drive, no backslash."""
    return (isinstance(s, str) and len(s.encode('utf-8')) <= TEXT_MOST and s.startswith('/') and '..' not in s
            and not re.search(r'[\x00-\x1f\x7f\\:]', s) and s.endswith(('.dae', '.cdae', '.dts')))


def _number(v):
    if _finite(v):
        return float(v)
    if isinstance(v, str) and NUMBER.match(v):
        return float(v)
    if isinstance(v, str) and HEX.match(v):
        return float(int(v, 16))
    return None


def _shape_tags_problem(t):
    t = t or {}
    if 'e2r:shape' in t and not shape_path(t['e2r:shape']):
        return 'e2r:shape must be a model path like /art/shapes/.../x.dae'
    for key, (low, high) in SHAPE_NUMBERS.items():
        if key in t:
            v = _number(t[key])
            if v is None or not low <= v <= high:
                return f'{key} must be a number from {low} to {high}'
    return None


def closed(tags):
    """osmrules.lua closed: access=no, and not even a bus drives there."""
    return tags.get('access') == 'no' and not any(tags.get(k) in ('yes', 'designated') for k in ('bus', 'psv'))


def drivable(tags):
    """osmrules.lua drivable: what the game lays as a road."""
    h = tags.get('highway')
    if not isinstance(h, str) or tags.get('area') == 'yes' or closed(tags):
        return False
    return h in DRIVABLE or (h.endswith('_link') and h[:-5] in DRIVABLE)


def path_line(tags):
    """osmrules.lua lineKind(tags) == 'path': a footway, a track on the ground, which the game keeps as a line."""
    if tags.get('natural') == 'coastline':
        return False
    if (tags.get('railway') in RAILS and tags.get('tunnel') in (None, 'no') and tags.get('covered') in (None, 'no')
            and tags.get('area') != 'yes'):
        return False
    return (tags.get('highway') in PATHS and tags.get('area') != 'yes'
            and tags.get('footway') not in ('sidewalk', 'crossing')
            and tags.get('bridge') in (None, 'no') and tags.get('tunnel') in (None, 'no')
            and tags.get('layer') in (None, '0', ''))


def _metres2(a, b):
    dy = (a[0] - b[0]) * 111320
    dx = (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0]))
    return dx * dx + dy * dy


def _target_problem(t):
    if not _keys(t, {'kind', 'id', 'nodes', 'at', 'ends', 'box', 'way'}):
        return 'the target has an unknown field'
    way = t.get('way')
    if way is not None and not (isinstance(way, str) and way.isascii() and way.isdigit() and len(way) <= 20):
        return 'the target way must be an OSM way id'
    if t.get('kind') not in KINDS:
        return 'the target has no kind'
    if not _point(t.get('at')):
        return 'the target needs at: [lat, lon]'
    if not _box(t.get('box')):
        return 'the target needs box: [lat0, lon0, lat1, lon1], under 0.2 x 0.3 degrees'
    if t.get('id') is not None and not _short(t['id'], 64):
        return 'the target id must be a text of at most 64 bytes'
    nodes = t.get('nodes')
    if nodes is not None and not (isinstance(nodes, list) and len(nodes) == 2 and all(_short(n, 64) for n in nodes)):
        return 'the target nodes must be two node ids'
    ends = t.get('ends')
    if ends is not None and not (isinstance(ends, list) and len(ends) == 2 and all(_point(p) for p in ends)):
        return 'the target ends must be two points'
    if t.get('id') is None and nodes is None:
        return 'the target needs an id or its two end nodes'
    return None


def _ring_problem(r, least=3, what='ring'):
    """A ring or line of [lat, lon] points as the game takes it: least to 2000 points, under 0.3 x 0.45 degrees."""
    if not isinstance(r, list) or not least <= len(r) <= 2000:
        return f'{what} needs {least} to 2000 points'
    for p in r:
        if not _point(p):
            return f'{what} has a point that is not [lat, lon] (lat -85..85, lon -180..180)'
    if not (max(p[0] for p in r) - min(p[0] for p in r) < .3 and max(p[1] for p in r) - min(p[1] for p in r) < .45):
        return f'{what} is larger than 0.3 x 0.45 degrees (about 30 km)'
    return None


def _geometry_problem(e, kind):
    want = GEOM_OF[kind]
    for g in ('ring', 'line', 'pos'):
        if g != want and e.get(g) is not None:
            return f'a feature of {kind} is drawn by {want}, not {g}'
    if want == 'ring':
        return _ring_problem(e.get('ring'), 3)
    if want == 'line':
        return _ring_problem(e.get('line'), 2, 'line')
    return None if _point(e.get('pos')) else 'pos must be [lat, lon]'


def _where_problem(w):
    if w is None:
        return None
    if _tags_problem(w, 'where') or not w or len(w) > 20:
        return 'where must be 1 to 20 tags'
    return None


def _check_tag(e):
    if not _keys(e, {'id', 'op', 'target', 'set', 'unset', 'kind', 'note'}):
        return 'unknown field'
    why = _target_problem(e.get('target'))
    if why:
        return why
    if e.get('set') is not None and _tags_problem(e['set'], 'set'):
        return _tags_problem(e['set'], 'set')
    if e.get('unset') is not None and not _key_list(e['unset']):
        return 'unset must be a list of tag keys'
    if e.get('set') is None and e.get('unset') is None and e.get('kind') is None:
        return 'a tag edit needs set or unset'
    why = _shape_tags_problem(_table(e.get('set')))
    if why:
        return why
    if e.get('kind') is not None and not _short(e['kind'], 40):
        return 'bad kind'
    return None


def _check_hide(e):
    if not _keys(e, {'id', 'op', 'target', 'note'}):
        return 'unknown field'
    return _target_problem(e.get('target'))


def _check_zone(e):
    if not _keys(e, {'id', 'op', 'area', 'name', 'tags', 'force', 'options', 'preset', 'note', 'clear', 'where'}):
        return 'unknown field'
    why = _where_problem(e.get('where')) or _ring_problem(e.get('area'), 3, 'area')
    if why:
        return why
    if e.get('name') is not None and not _short(e['name'], 120):
        return 'bad name'
    if e.get('preset') is not None and not _short(e['preset'], 40):
        return 'bad preset'
    if e.get('force') is not None and not isinstance(e['force'], bool):
        return 'force must be true or false'
    if e.get('tags') is not None:
        if not _keys(e['tags'], KINDS):
            return 'the tags of a zone go by kind of feature'
        for t in _table(e['tags']).values():
            why = _tags_problem(t) or _shape_tags_problem(t)
            if why:
                return why
    if e.get('options') is not None:
        if _table(e['options']) is None:
            return 'bad options'
        for k, v in e['options'].items():
            want = ZONE_OPTIONS.get(k)
            if not want or (want is float and not _finite(v)) or (want is str and not _short(v, 64)):
                return f'bad option {k}'
    if e.get('clear') is not None:
        if not _key_list(e['clear']) or not e['clear'] or any(k not in CLEAR for k in e['clear']):
            return 'clear is a list of trees, props, fences, buildings'
    if e.get('tags') is None and e.get('options') is None and e.get('clear') is None:
        return 'a zone needs tags, options or clear'
    return None


def _check_rule(e):
    if not _keys(e, {'id', 'op', 'kind', 'where', 'tags', 'force', 'name', 'note'}):
        return 'unknown field'
    if e.get('kind') not in KINDS:
        return 'bad kind'
    if e.get('where') is None or _where_problem(e['where']):
        return 'a rule needs where'
    if _tags_problem(e.get('tags')) or not e['tags']:
        return 'a rule needs tags'
    if _shape_tags_problem(e['tags']):
        return _shape_tags_problem(e['tags'])
    if e.get('force') is not None and not isinstance(e['force'], bool):
        return 'force must be true or false'
    if e.get('name') is not None and not _short(e['name'], 120):
        return 'bad name'
    return None


def _whole(v):
    return _finite(v) and v % 1 == 0


def _check_raster(e):
    if not _point(e.get('origin')):
        return 'raster needs an origin'
    step, nx, ny = e.get('step'), e.get('nx'), e.get('ny')
    if not (_finite(step) and RASTER['stepLo'] <= step <= RASTER['stepHi']):
        return 'bad raster step'
    if not (_whole(nx) and _whole(ny) and 2 <= nx <= RASTER['side'] and 2 <= ny <= RASTER['side']
            and nx * ny <= RASTER['most']):
        return 'bad raster size'
    dz = e.get('dz')
    if not isinstance(dz, list) or len(dz) != nx * ny:
        return 'raster needs nx * ny heights'
    if not all(_whole(v) and abs(v) <= RASTER['cm'] for v in dz):
        return 'bad raster height'
    return None


def _check_grade(e):
    line = e.get('line')
    if _ring_problem(line, 2, 'line') or len(line) != 2:
        return 'grade needs a line of two points'
    levels = e.get('levels')
    if not (isinstance(levels, list) and len(levels) == 2 and all(_finite(v) and abs(v) <= 20000 for v in levels)):
        return 'grade needs two levels'
    if not (_finite(e.get('width')) and 0 < e['width'] <= 100):
        return 'bad grade width'
    return None


def _check_ground(e):
    if not _keys(e, {'id', 'op', 'area', 'mode', 'level', 'dz', 'falloff', 'kind', 'tags', 'name', 'note', 'roads',
                     'origin', 'step', 'nx', 'fine', 'ny', 'line', 'levels', 'width'}):
        return 'unknown field'
    mode = e.get('mode')
    if mode not in GROUND_MODES:
        return 'bad mode'
    if mode in ('raster', 'grade'):
        if e.get('area') is not None:
            return f'{mode} takes no area'
        why = _check_raster(e) if mode == 'raster' else _check_grade(e)
    else:
        why = _ring_problem(e.get('area'), 3, 'area')
    if why:
        return why
    if e.get('falloff') is not None and not (_finite(e['falloff']) and 0 <= e['falloff'] <= 200):
        return 'bad falloff'
    if mode == 'flat' and not (_finite(e.get('level')) and abs(e['level']) < 20000):
        return 'flat needs a level'
    if mode in ('raise', 'lower') and not (_finite(e.get('dz')) and 0 < e['dz'] <= 100):
        return 'raise and lower need dz (0-100 m)'
    if mode == 'cover' and e.get('kind') not in COVER_KINDS:
        return 'cover needs a ground kind'
    if e.get('tags') is not None and _tags_problem(e['tags']):
        return _tags_problem(e['tags'])
    for key in ('roads', 'fine'):
        if e.get(key) is not None and not isinstance(e[key], bool):
            return f'{key} must be true or false'
    return None


def _check_shape(e):
    if not _keys(e, {'id', 'op', 'target', 'ring', 'line', 'pos', 'note'}):
        return 'unknown field'
    why = _target_problem(e.get('target')) or _geometry_problem(e, e['target']['kind'])
    if why:
        return why
    # the new shape lies where the feature does
    box, at = e['target']['box'], e['target']['at']
    dlat = SHAPE_REACH / 111320
    dlon = SHAPE_REACH / (111320 * max(.05, math.cos(math.radians(at[0]))))
    for p in e.get('ring') or e.get('line') or [e['pos']]:
        if p[0] < box[0] - dlat or p[0] > box[2] + dlat or p[1] < box[1] - dlon or p[1] > box[3] + dlon:
            return f'the new shape lies further than {SHAPE_REACH // 1000} km from the feature'
    return None


def _tee(t):
    return (_keys(t, {'nodes', 'at', 'end'}) and isinstance(t.get('nodes'), list) and len(t['nodes']) == 2
            and all(_short(n, 64) for n in t['nodes']) and _point(t.get('at')) and t.get('end') in ('a', 'b'))


def _check_add(e):
    if not _keys(e, {'id', 'op', 'kind', 'fkind', 'tags', 'ring', 'line', 'pos', 'ends', 'tees', 'name', 'note'}):
        return 'unknown field'
    kind = e.get('kind')
    if kind not in KINDS:
        return 'bad kind'
    if _tags_problem(e.get('tags')) or not e['tags']:
        return _tags_problem(e.get('tags')) or 'a new feature needs tags'
    why = _shape_tags_problem(e['tags'])
    if why:
        return why
    if e.get('fkind') is not None and not _short(e['fkind'], 40):
        return 'bad fkind'
    why = _geometry_problem(e, kind)
    if why:
        return why
    # (a road of a path class, a track or a footway on the ground: the game stores it as a line)
    if kind == 'roads' and not drivable(e['tags']) and not path_line(e['tags']):
        return 'a road needs a drivable highway tag'
    ends = e.get('ends')
    if ends is not None:
        if kind != 'roads' or not _keys(ends, {'a', 'b'}) or any(v is not None and not _short(v, 64) for v in ends.values()):
            return 'bad ends'
    tees = e.get('tees')
    if tees is not None:
        tees = _list(tees)
        if kind != 'roads' or tees is None or len(tees) > 2 or not all(_tee(t) for t in tees):
            return 'bad tees'
        for t in tees:
            if _metres2(t['at'], e['line'][0 if t['end'] == 'a' else -1]) > TEE_END ** 2:
                return 'a tee lies at the end of the road it joins'
    return None


def _check_node(e):
    if not _keys(e, {'id', 'op', 'node', 'at', 'to', 'note'}):
        return 'unknown field'
    node = e.get('node')
    if not (isinstance(node, str) and NODE.match(node) and len(node) <= 32):
        return 'bad node'
    if not _point(e.get('at')) or not _point(e.get('to')):
        return 'a node edit needs at and to'
    dy = (e['to'][0] - e['at'][0]) * 111320
    dx = (e['to'][1] - e['at'][1]) * 111320 * math.cos(math.radians(e['at'][0]))
    if dx * dx + dy * dy > NODE_REACH ** 2:
        return f'a junction moves at most {NODE_REACH} m'
    return None


CHECKS = {'tag': _check_tag, 'hide': _check_hide, 'zone': _check_zone, 'rule': _check_rule, 'ground': _check_ground,
          'shape': _check_shape, 'add': _check_add, 'node': _check_node}


def problem(e):
    """Why the game would refuse this edit (and with it its whole layer), or None."""
    if not isinstance(e, dict):
        return 'not an object'
    if not isinstance(e.get('id'), str) or not UUID.match(e['id']):
        return 'id is not a uuid'
    check_op = CHECKS.get(e.get('op')) if isinstance(e.get('op'), str) else None
    if check_op is None:
        return f'unknown op {e.get("op")!r}'
    try:
        return check_op(e)
    except (TypeError, KeyError, AttributeError, ValueError):       # a field of another type than the check reads
        return 'a field has the wrong type'


def label(e):
    """A few words that name an edit in a message: its op, kind and target."""
    if not isinstance(e, dict):
        return ''
    t = e.get('target') if isinstance(e.get('target'), dict) else {}
    parts = [str(e.get('op') or ''), str(e.get('kind') or t.get('kind') or ''), str(t.get('id') or '')]
    return ' '.join(p for p in parts if p)


def _document(doc):
    """The list of edits of a layer document, or ValueError when the document itself is not a layer."""
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA:
        raise ValueError(f'a layer needs "schema": "{SCHEMA}"')
    unknown = sorted(k for k in doc if k not in DOC_KEYS)
    if unknown:
        raise ValueError(f'a layer has no field "{unknown[0]}"')
    if doc.get('title') is not None and not _short(doc['title'], 200):
        raise ValueError('the title of a layer is a text of at most 200 bytes')
    edits = _list(doc.get('edits'))
    if edits is None:
        raise ValueError('a layer needs a list "edits"')
    if len(edits) > MAX:
        raise ValueError(f'a layer holds at most {MAX} edits')
    return edits


def _refusals(edits):
    """(n, why) for each edit the game would leave out, n from 1, in order."""
    seen = set()
    for n, e in enumerate(edits, 1):
        why = problem(e)
        if why is None and e['id'] in seen:
            why = f'id {e["id"]} twice'
        if why:
            yield n, f'edit {n}{" (" + label(e) + ")" if label(e) else ""}: {why}'
        else:
            seen.add(e['id'])


def check(doc):
    """The layer's edits, or ValueError naming the first edit the game would refuse and why: what
    is written, shared, published or installed holds no such edit (edits.lua M.validate)."""
    edits = _document(doc)
    for _, why in _refusals(edits):
        raise ValueError(why)
    return edits


def sift(doc):
    """A layer as the game LOADS it (edits.lua M.sift): (the edits it takes, in order; why each of
    the others is left out). One bad edit does not cost the rest of the layer. ValueError only
    when the document itself is not a layer."""
    edits = _document(doc if not isinstance(doc, dict) or 'edits' in doc else dict(doc, edits=[]))
    refused = dict(_refusals(edits))
    return [e for n, e in enumerate(edits, 1) if n not in refused], list(refused.values())


def layer_name(text):
    """A layer's name from a pack's file name: letters, digits, - and _ (editstore.lua validName)."""
    name = re.sub(r'[^A-Za-z0-9_-]+', '-', Path(str(text)).stem).strip('-_')[:64] or 'pack'
    if not name[0].isalnum():
        name = 'p' + name[:63]
    return name


def read_layer(path):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    doc['edits'] = check(doc)
    return doc


def read_sifted(path):
    """A layer file as the game loads it: (the document with the edits it takes, why the others are left out)."""
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except RecursionError:
        raise ValueError('not a layer document') from None
    doc['edits'], skipped = sift(doc)
    return doc, skipped


def part_path(pack):
    """Where a pack is written anew before it replaces the old one. Not a .zip: the game mounts
    every zip in mods/, and one it cannot read unmounts them all."""
    pack = Path(pack)
    return pack.with_name(pack.name + '.part')


def bake(pack, doc, name=None):
    """Write the layer into the pack zip as earthng/edits/<name>/edits.json (an entry already there
    is replaced). The pack is written anew beside itself (<pack>.zip.part), read back, and moved over
    the old one only when complete: on any failure the installed pack is as it was. Returns the
    layer's name."""
    pack = Path(pack)
    check(doc)
    name = name or layer_name(pack)
    if not NAME.match(name):
        raise ValueError(f'bad layer name {name!r}')
    entry = ENTRY.format(name=name)
    data = json.dumps(dict(doc, layer=name), ensure_ascii=False, indent=1).encode('utf-8')
    with zipfile.ZipFile(pack) as source:
        names = source.namelist()
    size = pack.stat().st_size
    free = shutil.disk_usage(pack.parent).free
    if free < size + len(data) + 2**26:
        raise OSError(f'not enough free disk space to write {pack.name} anew: {size / 2**30:.1f} GB needed, '
                      f'{free / 2**30:.1f} GB free')
    temporary = part_path(pack)
    try:
        if entry not in names:
            # the pack's own bytes, then the layer as one more entry of the copy
            shutil.copyfile(pack, temporary)
            with zipfile.ZipFile(temporary, 'a', compression=zipfile.ZIP_DEFLATED, allowZip64=True) as dest:
                dest.writestr(entry, data)
        else:
            with zipfile.ZipFile(pack) as source, zipfile.ZipFile(temporary, 'w', allowZip64=True) as dest:
                for info in source.infolist():
                    if info.filename == entry:
                        continue
                    with source.open(info) as src, dest.open(info, 'w') as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                dest.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(temporary) as written:
            if sorted(written.namelist()) != sorted(set(names) | {entry}) or written.read(entry) != data:
                raise OSError(f'{pack.name}: the new copy did not read back; the pack is left as it was')
        try:
            os.replace(temporary, pack)
        except PermissionError as error:
            raise PermissionError(f'{pack.name} is in use: close the game, then bake again') from error
    finally:
        Path(temporary).unlink(missing_ok=True)
    return name


def baked(pack):
    """The layers a pack carries: {name: document}."""
    out = {}
    with zipfile.ZipFile(pack) as archive:
        for entry in archive.namelist():
            m = re.fullmatch(r'earthng/edits/([^/]+)/edits\.json', entry)
            if m:
                out[m.group(1)] = json.loads(archive.read(entry).decode('utf-8'))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    c = sub.add_parser('check', help='check a layer file')
    c.add_argument('layer')
    b = sub.add_parser('bake', help='put a layer into a pack zip')
    b.add_argument('layer')
    b.add_argument('pack')
    b.add_argument('--name')
    args = parser.parse_args(argv)
    doc = read_layer(args.layer)
    if args.command == 'check':
        print(f'{args.layer}: {len(doc["edits"])} edits')
        return 0
    name = bake(args.pack, doc, args.name)
    print(f'{args.pack}: layer {name} ({len(doc["edits"])} edits) in {ENTRY.format(name=name)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
