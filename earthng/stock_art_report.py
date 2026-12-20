"""Where the release generator leans on stock BeamNG art: by role and call site.

    python earthng/stock_art_report.py                       # markdown to stdout
    python earthng/stock_art_report.py --out docs/STOCK_ART.md --json out/stock_art.json

Reads the planet's Lua (mod/lua/ge/extensions/e2r/*.lua), the Python modules that write materials
(earthng/*.py) and earthng/fast_tree_materials.json. Each dependency is one of:

- runtime-reference: the output names a path of the player's installed game (VFS); nothing of the
  game is copied. The planet works this way (AGENTS.md: stock shapes stay in the player's game).
- would-be-packed: a builder copies or writes the game's data into an output: material definitions
  copied from a stock level, pixels decoded from the game's zips, a font rendered into an atlas.

Nothing here runs the game or reads its files: the report is made from the source alone.
"""
import argparse
import ast
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LUA_DIR = Path('mod/lua/ge/extensions/e2r')
SCHEMA = 'earthng-stock-art-report-v1'

VFS = re.compile(r'^/(levels|art|assets|vehicles|core)/', re.I)
# EarthNG's own trees in the game's VFS: the planet, its level, its packs and the in-game kit
OWN = ('/art/shapes/earthng/', '/levels/e2r_', '/vehicles/e2r_', '/e2r_stream/', '/earthng/', '/temp/')

# role by the path, first match wins
ROLES = (
    (r'/core/art/water/', 'water-texture'),
    (r'/assets/materials/decalroad/', 'road-decal-texture'),
    (r'/assets/materials/tree/', 'tree-material-texture'),
    (r'/assets/materials/terrain/', 'terrain-texture'),
    (r'/assets/materials/', 'surface-texture'),
    (r'vegetation/.*items\.level\.json$', 'groundcover-set'),
    (r'busstop', 'bus-stop'),
    (r'lamp\d*\.dae$', 'street-light'),
    (r'power_lines|electric_pole', 'utility-pole'),
    (r'traf_sign|/signs?/', 'traffic-sign'),
    (r'/trees?(_library)?/|/trees_|tree_|hedge', 'tree'),
    (r'foliage/bushes|bush', 'shrub'),
    (r'groundcover|grass', 'groundcover'),
    (r'/rocks?/', 'rock'),
    (r'/buildings?/|_bld_', 'building'),
    (r'clutter|/objects/|garage_and_dealership', 'street-furniture'),
    (r'^/levels/[^/]+/?$|^/levels/[^/]+/\*$', 'level-root'),
)

# Builders that copy or write the game's data into an output. (file, function, role, artifact, what)
COPY_SITES = (
    ('earthng/static_bake.py', 'stock_materials', 'material-definitions', 'static level',
     "copies the stock levels' definitions of every material a placed stock model names into "
     'levels/<name>/art/main.materials.json (the textures stay in the game)'),
    ('earthng/static_bake.py', 'shared_names', 'material-definitions', 'static level',
     "the materials of /assets/meshes models (tree library) defined from the planet's copies "
     '(fast_tree_materials.json), written into the level'),
    ('earthng/turf_art.py', 'stock_materials', 'terrain-material', 'planet',
     "copies East Coast USA terrain material fields (detail and macro map paths) into the planet's "
     'e2rLand* definitions when the game is installed on the build machine'),
    ('earthng/fast_art.py', 'game_texture', 'surface-texture', 'local art build (data/art, user folder)',
     "decodes the game's wall and chain-link maps from tileable.zip/terrain.zip and draws over them; "
     'only the non-distributable build, the planet ZIP takes data/art-distributable'),
    ('earthng/fast_art.py', 'glyph_art', 'font', 'planet (e2r_stream/fast-art/*/real/glyphs.*)',
     "renders address-plate letters from the game's ui/common/Noto_Sans_Mono font (OFL, shipped with "
     'the game) into an atlas that the distributable planet carries'),
    ('earthng/type_art.py', 'build', 'font', 'planet (e2r_stream/fast-art/*/real/type_*)',
     "renders shop-sign letters from the game's ui/common Noto Sans, Roboto Condensed, Roboto Slab and "
     'Russo One fonts (OFL / Apache 2.0, shipped with the game) into atlases that the distributable planet carries'),
)
# Where a Python module's stock paths end up. (artifact, note)
PY_TARGETS = {
    'earthng/fast_style.py': ('planet', 'planet materials.json names the game texture by VFS path'),
    'earthng/build_mod.py': ('planet', 'planet level material names the game texture by VFS path'),
    'earthng/static_bake.py': ('static level', 'written into the new level as a VFS path'),
    'earthng/fast_tree_materials.json': ('planet', "EarthNG's definitions of the tree library's material "
                                         'names, maps by VFS path'),
}

TOKEN = re.compile(r"""
 (?P<comment>--\[(?P<eq>=*)\[.*?\](?P=eq)\]|--[^\n]*)
|(?P<long>\[(?P<eq2>=*)\[.*?\](?P=eq2)\])
|(?P<str>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*")
|(?P<concat>\.\.(?!\.))
|(?P<num>\d[\w.]*)
|(?P<name>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)
|(?P<nl>\n)
|(?P<ws>[ \t\r]+)
|(?P<op>.)
""", re.S | re.X)
CONSTANT = re.compile(r'^(?:[A-Z][A-Z0-9_]*|\w+\.[\w.]+)$')
OWNER = re.compile(r'^(?:local\s+)?(?:function\s+)?([A-Za-z_][\w.:\[\]\'"]*)')


def is_stock(path):
    """A stock path of the game; a bare root ('/levels/', '/assets/') is a prefix test, not a dependency."""
    low = path.lower()
    return bool(VFS.match(path)) and low.strip('/*').count('/') >= 1 and not any(low.startswith(p) for p in OWN)


def role_of(path):
    low = path.lower()
    for pattern, role in ROLES:
        if re.search(pattern, low):
            return role
    return 'other'


def kind_of(path):
    low = path.lower().rstrip('*')
    if low.endswith(('.dae', '.cdae', '.dts')):
        return 'shape'
    if low.endswith('materials.json'):
        return 'material-definitions'
    if low.endswith(('.dds', '.png', '.jpg', '.jpeg')):
        return 'texture'
    if low.endswith('.json'):
        return 'level-data'
    if not low.endswith('/') and '/shapes/' in low and '.' not in low.rsplit('/', 1)[-1]:
        return 'shape-stem'
    return 'folder'


def tokens(text):
    line, out = 1, []
    for m in TOKEN.finditer(text):
        kind = m.lastgroup
        value = m.group(kind)
        if kind in ('str', 'name', 'concat', 'op', 'num'):
            if kind == 'str':
                value = re.sub(r'\\(.)', r'\1', value[1:-1])
            out.append((kind, value, line))
        line += m.group(0).count('\n')
    return out


def chain(toks, i, consts):
    """The operands joined by '..' from toks[i]: (value, partial, has_literal, next index)."""
    parts, literal, partial = [], False, False
    while i < len(toks) and toks[i][0] in ('str', 'name'):
        kind, value = toks[i][:2]
        if kind == 'str':
            literal = True
            if not partial:
                parts.append(value)
        elif value in consts and not partial:
            parts.append(consts[value])
        else:
            partial = True
        if i + 2 < len(toks) and toks[i + 1][0] == 'concat':
            i += 2
            continue
        i += 1
        break
    value = ''.join(parts) + ('*' if partial else '')
    return value, partial, literal, i


def owner_at(lines, lineno):
    for k in range(lineno - 1, -1, -1):
        text = lines[k]
        if text and not text[0].isspace() and not text.startswith(('--', '}', ')', 'end')):
            m = OWNER.match(text)
            if m:
                return m.group(1).rstrip('=').strip()
    return None


def lua_refs(path, rel):
    """Stock VFS paths a Lua file names: [(line, path, partial, owner)]."""
    text = path.read_text(encoding='utf8', errors='replace')
    lines = text.splitlines()
    toks = tokens(text)
    consts, refs, i = {}, [], 0
    while i < len(toks):
        kind, value, line = toks[i]
        if kind == 'op' and value == '=' and i + 1 < len(toks) and toks[i + 1][1] != '=' \
                and (i == 0 or toks[i - 1][1] not in ('=', '~', '<', '>')):
            # left side: names separated by commas
            lhs, k = [], i - 1
            while k >= 0 and toks[k][0] == 'name':
                lhs.insert(0, toks[k][1])
                if k >= 1 and toks[k - 1][1] == ',':
                    k -= 2
                else:
                    break
            j, n = i + 1, 0
            while j < len(toks) and toks[j][0] in ('str', 'name'):
                start = toks[j][2]
                val, partial, literal, j = chain(toks, j, consts)
                target = lhs[n] if n < len(lhs) else None
                if target and not partial and val.startswith('/') and CONSTANT.match(target):
                    consts[target] = val
                val = val.split('#', 1)[0]
                if literal and is_stock(val) and not val.endswith('/'):
                    refs.append((start, val, partial, owner_at(lines, start)))
                n += 1
                if j < len(toks) and toks[j][1] == ',' and n < max(len(lhs), 1):
                    j += 1
                    continue
                break
            i = max(j, i + 1)
            continue
        if kind in ('str', 'name'):
            val, partial, literal, j = chain(toks, i, consts)
            val = val.split('#', 1)[0]
            if literal and is_stock(val):
                refs.append((line, val, partial, owner_at(lines, line)))
            i = max(j, i + 1)
            continue
        i += 1
    return refs


def py_refs(path):
    """Stock VFS path literals of a Python module: [(line, path, owner)]."""
    tree = ast.parse(path.read_text(encoding='utf8'))
    # the pieces of an f-string are EarthNG's own paths with a level or root in front
    pieces = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    out = []
    for top in tree.body:
        owner = getattr(top, 'name', None)
        if owner is None and isinstance(top, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            target = top.targets[0] if isinstance(top, ast.Assign) else top.target
            owner = ast.unparse(target)
        for node in ast.walk(top):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in pieces \
                    and is_stock(node.value):
                out.append((node.lineno, node.value, owner))
    return out


def json_refs(path):
    out = []

    def walk(value, where):
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, where or k)
        elif isinstance(value, list):
            for v in value:
                walk(v, where)
        elif isinstance(value, str) and is_stock(value):
            out.append((None, value, 'definitions'))

    walk(json.loads(path.read_text(encoding='utf8')), None)
    return out


def def_line(path, name):
    for k, text in enumerate(path.read_text(encoding='utf8').splitlines(), 1):
        if re.match(rf'\s*def {re.escape(name)}\(', text):
            return k
    return None


def collect(root=ROOT):
    """Every dependency on stock art, as rows (sorted, deterministic)."""
    root = Path(root)
    rows = []
    for path in sorted((root / LUA_DIR).glob('*.lua')):
        rel = path.relative_to(root).as_posix()
        for line, value, partial, owner in lua_refs(path, rel):
            rows.append({'file': rel, 'line': line, 'owner': owner, 'path': value, 'role': role_of(value),
                         'kind': kind_of(value), 'class': 'runtime-reference', 'artifact': 'planet (runtime)',
                         'note': 'generator/runtime names a stock path; static_bake keeps it in the level'
                         if kind_of(value) == 'shape' else ''})
    for rel, (artifact, note) in sorted(PY_TARGETS.items()):
        path = root / rel
        if not path.exists():
            continue
        refs = json_refs(path) if rel.endswith('.json') else py_refs(path)
        for line, value, owner in refs:
            rows.append({'file': rel, 'line': line, 'owner': owner or '(module)', 'path': value, 'role': role_of(value),
                         'kind': kind_of(value), 'class': 'runtime-reference', 'artifact': artifact, 'note': note})
    for rel, function, role, artifact, what in COPY_SITES:
        path = root / rel
        line = def_line(path, function) if path.exists() else None
        rows.append({'file': rel, 'line': line, 'owner': function, 'path': None, 'role': role,
                     'kind': 'copy-site', 'class': 'would-be-packed', 'artifact': artifact,
                     'note': what if line else 'MOVED: function not found, ' + what})
    rows.sort(key=lambda r: (r['class'], r['file'], r['line'] or 0, r['path'] or ''))
    return rows


def stock_levels(rows):
    """The stock level folders the release names."""
    names = set()
    for r in rows:
        m = re.match(r'^/levels/([^/*]+)/', r['path'] or '')
        if m:
            names.add(m.group(1))
    return sorted(names, key=str.lower)


def summary(rows):
    by_role = defaultdict(lambda: {'paths': set(), 'sites': 0, 'classes': Counter(), 'files': set()})
    for r in rows:
        s = by_role[r['role']]
        if r['path']:
            s['paths'].add(r['path'].lower())
        s['sites'] += 1
        s['classes'][r['class']] += 1
        s['files'].add(Path(r['file']).name)
    out = {}
    for role in sorted(by_role):
        s = by_role[role]
        out[role] = {'paths': len(s['paths']), 'sites': s['sites'], 'classes': dict(sorted(s['classes'].items())),
                     'files': sorted(s['files'])}
    return out


def report(root=ROOT):
    rows = collect(root)
    return {'schema': SCHEMA, 'rows': rows, 'roles': summary(rows), 'stockLevels': stock_levels(rows),
            'totals': {'sites': len(rows), 'paths': len({r['path'].lower() for r in rows if r['path']}),
                       'classes': dict(sorted(Counter(r['class'] for r in rows).items()))}}


def markdown(data):
    t = data['totals']
    lines = [
        '# Stock BeamNG art in the release generator',
        '',
        'Generated by `python earthng/stock_art_report.py --out docs/STOCK_ART.md`; do not edit by hand.',
        '',
        "The planet does not ship BeamNG's meshes, textures or materials: the generator names them by "
        "their path in the player's installed game (VFS) and the game loads them. That is a "
        '**runtime-reference**. A builder that copies or writes the game\'s data into an output '
        '(material definitions taken from a stock level, decoded pixels, a font rendered into an atlas) '
        'is a **would-be-packed** dependency: a new output with it cannot be published. '
        'New outputs (web assets, static levels, new packs) are checked against the asset registry: '
        '`python earthng/asset_registry.py check ARTIFACT --channel web|beamng-pack`.',
        '',
        f"Totals: {t['sites']} call sites, {t['paths']} distinct stock paths; "
        + ', '.join(f'{k}: {v}' for k, v in t['classes'].items()) + '.',
        '',
        '## By role',
        '',
        '| Role | Stock paths | Call sites | Class | Files |',
        '| --- | ---: | ---: | --- | --- |',
    ]
    for role, s in data['roles'].items():
        classes = ', '.join(f'{k} {v}' for k, v in s['classes'].items())
        lines.append(f"| {role} | {s['paths']} | {s['sites']} | {classes} | {', '.join(s['files'])} |")
    lines += ['', '## Would-be-packed', '', '| Call site | Role | Output | What |', '| --- | --- | --- | --- |']
    for r in data['rows']:
        if r['class'] == 'would-be-packed':
            lines.append(f"| `{r['file']}:{r['line']}` `{r['owner']}` | {r['role']} | {r['artifact']} | {r['note']} |")
    lines += ['', '## Runtime references by call site', '',
              'One row per file and owner (the table, constant or function the path stands in); lines are the '
              'first few.', '', '| File | Owner | Role | Kind | Paths | Lines |', '| --- | --- | --- | --- | ---: | --- |']
    grouped = defaultdict(lambda: {'paths': set(), 'lines': []})
    for r in data['rows']:
        if r['class'] != 'runtime-reference':
            continue
        g = grouped[(r['file'], r['owner'] or '', r['role'], r['kind'])]
        g['paths'].add(r['path'])
        if r['line']:
            g['lines'].append(r['line'])
    for (file, owner, role, kind), g in sorted(grouped.items()):
        shown = sorted(set(g['lines']))
        text = ', '.join(map(str, shown[:4])) + (f' (+{len(shown) - 4})' if len(shown) > 4 else '')
        lines.append(f'| `{Path(file).name}` | `{owner}` | {role} | {kind} | {len(g["paths"])} | {text} |')
    lines += ['', '## Stock levels named', '', ', '.join(f'`{n}`' for n in data['stockLevels']) + '.', '']
    return '\n'.join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--out', type=Path, help='markdown file (default: stdout)')
    p.add_argument('--json', type=Path, help='also write the full JSON report here')
    p.add_argument('--format', choices=('markdown', 'json'), default='markdown', help='what stdout gets')
    a = p.parse_args(argv)
    data = report(a.root)
    text = markdown(data)
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf8')
    if a.out:
        a.out.write_text(text, encoding='utf8', newline='\n')
        t = data['totals']
        print(f"{a.out}: {t['sites']} call sites, {t['paths']} stock paths, {t['classes']}")
    elif a.format == 'json':
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=1) + '\n')
    else:
        sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
