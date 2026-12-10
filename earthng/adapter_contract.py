"""The game-neutral contract every EarthNG game adapter follows (earthng-adapter-v1).

An adapter takes a request (an area, the identity of the data it is built from) and returns one
file plus a report. Before it builds, it checks what the request needs against what it declares it
can do and lists every unsupported feature (docs/ADAPTERS.md):

    request  := {contract, area: {bounds: [west, south, east, north], crs: EPSG:4326}, identity, target}
    identity := pack id and sha256, release, planet version, OSM and DEM dates (null when the pack
                does not record them), the ordered sha256 list of the edit layers
    check    := {required, supported, partial, unsupported, complete}: printed before the build
    report   := output file, sha256, size, dependencies, install instructions, the game version it
                was confirmed in (null until a real engine ran it), status technical | supported

A technical adapter (adapter_glb.py) proves the data is portable; only a run of the level in the
real engine makes an adapter 'supported'. The BeamNG adapter (adapter_beamng.py) delegates to the
native release builder.

python earthng/adapter_contract.py check REPORT.json
"""
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import pack_edits

CONTRACT = 'earthng-adapter-v1'
STATUSES = ('technical', 'supported')
# what a game target may have to carry; each adapter declares 'yes', 'partial' or 'no' for each
FEATURES = ('operations', 'collision', 'height_edits', 'road_graph', 'assets', 'water', 'lighting', 'navigation')
LEVELS = ('yes', 'partial', 'no')
EDIT_OPS = tuple(sorted(pack_edits.OPS))
# the edit operations that change the ground's height (they need the height_edits feature)
HEIGHT_OPS = ('ground',)
HEX64 = re.compile(r'^[0-9a-f]{64}$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}([T ][0-9:.+Z-]*)?$')
IDENTITY_KEYS = ('pack_id', 'pack_sha256', 'release', 'planet_version', 'osm_date', 'dem_date', 'edit_layers')


class ContractError(ValueError):
    pass


def validate_bounds(bounds):
    """[west, south, east, north] in WGS84 degrees as floats, or ContractError. An area across the
    antimeridian (west > east) is refused in v1, an empty one too."""
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 4:
        raise ContractError('bounds are four numbers [west, south, east, north]')
    try:
        w, s, e, n = (float(v) for v in bounds)
    except (TypeError, ValueError):
        raise ContractError('bounds are four numbers [west, south, east, north]') from None
    if not all(math.isfinite(v) for v in (w, s, e, n)):
        raise ContractError('bounds must be finite')
    if not (-180 <= w <= 180 and -180 <= e <= 180):
        raise ContractError('longitude outside -180..180')
    if not (-90 <= s <= 90 and -90 <= n <= 90):
        raise ContractError('latitude outside -90..90')
    if w > e:
        raise ContractError('west > east: an area across the antimeridian is not supported by earthng-adapter-v1')
    if w == e or s >= n:
        raise ContractError('empty area: west < east and south < north are needed')
    return [w, s, e, n]


def reader_box(bounds):
    """The contract's [west, south, east, north] as the pack reader's box [lat0, lon0, lat1, lon1]
    (pack_read.features_in, edit_layers.features): the order differs, so it is converted here only."""
    w, s, e, n = validate_bounds(bounds)
    return [s, w, n, e]


def validate_identity(identity):
    """The identity of a snapshot, or ContractError: every key is present; pack id, release and
    planet version are text; the sha256 values are 64 lowercase hex; a date is ISO or null."""
    if not isinstance(identity, dict):
        raise ContractError('identity is an object')
    missing = [k for k in IDENTITY_KEYS if k not in identity]
    if missing:
        raise ContractError(f'identity misses {", ".join(missing)}')
    for key in ('pack_id', 'release', 'planet_version'):
        if not isinstance(identity[key], str) or not identity[key].strip():
            raise ContractError(f'identity.{key} must be non-empty text')
    if not isinstance(identity['pack_sha256'], str) or not HEX64.match(identity['pack_sha256']):
        raise ContractError('identity.pack_sha256 must be 64 lowercase hex digits')
    for key in ('osm_date', 'dem_date'):
        value = identity[key]
        if value is not None and (not isinstance(value, str) or not DATE.match(value)):
            raise ContractError(f'identity.{key} must be an ISO date or null')
    layers = identity['edit_layers']
    if not isinstance(layers, list):
        raise ContractError('identity.edit_layers is an ordered list')
    for n, layer in enumerate(layers):
        if not isinstance(layer, dict) or not isinstance(layer.get('sha256'), str) or not HEX64.match(layer['sha256']):
            raise ContractError(f'identity.edit_layers[{n}] needs a sha256')
    return identity


def make_request(bounds, identity, target, ops=()):
    """A checked request: the area, the snapshot identity, the target and the edit operations its
    layers use (in the order they first appear)."""
    ops = list(dict.fromkeys(ops))
    unknown = [op for op in ops if op not in EDIT_OPS]
    if unknown:
        raise ContractError(f'unknown edit operations {unknown}')
    return {'contract': CONTRACT,
            'area': {'bounds': validate_bounds(bounds), 'crs': 'EPSG:4326', 'order': 'west,south,east,north'},
            'identity': validate_identity(dict(identity)), 'target': str(target), 'ops': ops}


def layer_ops(docs):
    """The edit operations a list of earthng-edits-v1 documents use, in first-seen order."""
    out = []
    for doc in docs:
        for e in pack_edits.check(doc):
            if e['op'] not in out:
                out.append(e['op'])
    return out


def required_features(request, wanted=FEATURES):
    """What a full result for the request needs: the features asked for (by default every one, a
    playable level) and 'operations' / 'height_edits' when the layers carry edits."""
    need = [f for f in wanted if f not in ('operations', 'height_edits')]
    if request.get('ops'):
        need.insert(0, 'operations')
        if any(op in HEIGHT_OPS for op in request['ops']):
            need.insert(1, 'height_edits')
    return need


class Adapter:
    """What every adapter declares. A subclass sets the class fields and implements build()."""
    name = 'abstract'
    target = 'none'
    output_format = 'none'
    status = 'technical'
    capabilities = {f: 'no' for f in FEATURES}
    ops = ()                      # the edit operations it applies itself
    substitutes = {}              # feature -> what it does instead (for 'partial' and 'no')
    # what the adapter accepts as input: 'snapshot' (geometry already taken) or 'primary'
    # (regional OSM/DEM sources and pinned dependencies)
    accepts = ('snapshot',)

    def declaration(self):
        caps = {f: self.capabilities.get(f, 'no') for f in FEATURES}
        bad = [f for f, v in caps.items() if v not in LEVELS]
        if bad:
            raise ContractError(f'{self.name}: capability levels must be {LEVELS}: {bad}')
        return {'contract': CONTRACT, 'adapter': self.name, 'target': self.target, 'output': self.output_format,
                'status': self.status, 'accepts': list(self.accepts), 'capabilities': caps, 'ops': list(self.ops)}

    def check(self, request, wanted=FEATURES, source='snapshot'):
        """The capability report, made before anything is built: the features the request needs,
        which of them the adapter does fully, partly (with its substitute) or not at all, and the
        edit operations it would drop. complete is True only when nothing is partial or missing."""
        decl = self.declaration()
        unsupported, partial, supported = [], [], []
        if source not in self.accepts:
            unsupported.append({'feature': 'input', 'reason': f'{self.name} builds from {", ".join(self.accepts)}, not {source}',
                                'substitute': None})
        for f in required_features(request, wanted):
            level = decl['capabilities'][f]
            entry = {'feature': f, 'substitute': self.substitutes.get(f)}
            if f == 'operations':
                dropped = [op for op in request.get('ops', ()) if op not in self.ops]
                if dropped:
                    entry['ops'] = dropped
                    level = 'no' if len(dropped) == len(request['ops']) else 'partial'
                else:
                    level = 'yes'
            if level == 'yes':
                supported.append(f)
            elif level == 'partial':
                partial.append(entry)
            else:
                unsupported.append(dict(entry, reason=f'{self.name} does not carry {f}'))
        return {'contract': CONTRACT, 'adapter': self.name, 'target': self.target, 'status': self.status,
                'required': required_features(request, wanted), 'supported': supported, 'partial': partial,
                'unsupported': unsupported, 'complete': not partial and not unsupported,
                'edits_complete': not any(u['feature'] in ('operations', 'height_edits') for u in partial + unsupported)}

    def build(self, *args, **kwargs):
        raise NotImplementedError


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def make_report(adapter, output, request, check, dependencies=(), install='', confirmed_game_version=None,
                status=None, extra=None):
    """The report of a built file. 'supported' needs the game version it was confirmed in."""
    path = Path(output)
    report = {'contract': CONTRACT, 'adapter': adapter.name, 'target': adapter.target, 'format': adapter.output_format,
              'output': {'file': path.name, 'sha256': sha256_file(path), 'size': path.stat().st_size},
              'identity': request['identity'], 'area': request['area'],
              'dependencies': list(dependencies), 'install': install,
              'confirmed_game_version': confirmed_game_version, 'status': status or adapter.status,
              'capabilities': check}
    if extra:
        report.update(extra)
    return validate_report(report)


def validate_report(report):
    if report.get('contract') != CONTRACT:
        raise ContractError(f'a report needs "contract": "{CONTRACT}"')
    out = report.get('output') or {}
    if not out.get('file') or not HEX64.match(str(out.get('sha256', ''))) or not isinstance(out.get('size'), int):
        raise ContractError('a report needs output.file, output.sha256 and output.size')
    if report.get('status') not in STATUSES:
        raise ContractError(f'status is one of {STATUSES}')
    if report['status'] == 'supported' and not report.get('confirmed_game_version'):
        raise ContractError('status supported needs confirmed_game_version (a real run of the level in the game)')
    if not isinstance(report.get('dependencies'), list):
        raise ContractError('dependencies is a list')
    validate_identity(report.get('identity'))
    validate_bounds((report.get('area') or {}).get('bounds'))
    return report


def dump(doc):
    """Canonical JSON bytes (sorted keys, UTF-8): equal documents give equal bytes and hashes."""
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def write_json(doc, path):
    path = Path(path)
    path.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=1), encoding='utf-8')
    return path


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if len(a) != 2 or a[0] != 'check':
        print(__doc__)
        return 2
    report = json.loads(Path(a[1]).read_text(encoding='utf-8'))
    validate_report(report)
    print(f"{a[1]}: {report['adapter']} {report['status']} {report['output']['file']} {report['output']['size']} bytes")
    return 0


if __name__ == '__main__':
    sys.exit(main())
