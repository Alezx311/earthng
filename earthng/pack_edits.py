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
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

SCHEMA = 'earthng-edits-v1'
MAX = 20000
OPS = {'tag', 'hide', 'zone', 'ground', 'shape', 'add', 'node', 'rule'}
UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
ENTRY = 'earthng/edits/{name}/edits.json'


def check(doc):
    """The layer's edits, or ValueError: the outline the game also checks (edits.lua M.validate
    checks every field; a layer it refuses is reported in game and not applied)."""
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA:
        raise ValueError(f'a layer needs "schema": "{SCHEMA}"')
    edits = doc.get('edits')
    if not isinstance(edits, list):
        raise ValueError('a layer needs a list "edits"')
    if len(edits) > MAX:
        raise ValueError(f'a layer holds at most {MAX} edits')
    seen = set()
    for n, e in enumerate(edits):
        if not isinstance(e, dict):
            raise ValueError(f'edit {n + 1} is not an object')
        ident = str(e.get('id', ''))
        if not UUID.match(ident):
            raise ValueError(f'edit {n + 1}: id is not a uuid')
        if ident in seen:
            raise ValueError(f'edit {n + 1}: id {ident} twice')
        seen.add(ident)
        if e.get('op') not in OPS:
            raise ValueError(f'edit {n + 1}: unknown op {e.get("op")!r}')
    return edits


def layer_name(text):
    """A layer's name from a pack's file name: letters, digits, - and _ (editstore.lua validName)."""
    name = re.sub(r'[^A-Za-z0-9_-]+', '-', Path(str(text)).stem).strip('-_')[:64] or 'pack'
    if not name[0].isalnum():
        name = 'p' + name[:63]
    return name


def read_layer(path):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    check(doc)
    return doc


def bake(pack, doc, name=None):
    """Write the layer into the pack zip as earthng/edits/<name>/edits.json (an entry already
    there is replaced; the zip is written anew beside it and moved over it only when complete).
    Returns the layer's name."""
    pack = Path(pack)
    check(doc)
    name = name or layer_name(pack)
    if not NAME.match(name):
        raise ValueError(f'bad layer name {name!r}')
    entry = ENTRY.format(name=name)
    layer = dict(doc, layer=name)
    data = json.dumps(layer, ensure_ascii=False, indent=1).encode('utf-8')
    with zipfile.ZipFile(pack) as source:
        names = source.namelist()
    if entry not in names:
        with zipfile.ZipFile(pack, 'a', compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            archive.writestr(entry, data)
        return name
    fd, temporary = tempfile.mkstemp(suffix='.zip', dir=pack.parent)
    os.close(fd)
    Path(temporary).unlink()
    try:
        with zipfile.ZipFile(pack) as source, zipfile.ZipFile(temporary, 'w', allowZip64=True) as dest:
            for info in source.infolist():
                if info.filename == entry:
                    continue
                with source.open(info) as src, dest.open(info, 'w') as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            dest.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
        Path(temporary).replace(pack)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()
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
