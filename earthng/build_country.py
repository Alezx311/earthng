"""Compile source features into an ordinary native BeamNG country ZIP.

    python earthng/build_country.py --id ua --title Ukraine --version 0.1.0 \
        --region out/work/fast-index/<id> --bbox -1500 -1500 1500 1500 --out out/mods

Repeat --region for independently centred source indexes. --bbox is an optional
local-metre export window; complete intersecting cells are exported. Without it,
all fully covered cells of each index are exported. To prepare an index first use
--sources <OSM package> --dem <DEM cache> --lat 50.45 --lon 30.52 --work out/author.

The ZIP contains road centre lines/profiles, OSM polygons/tags and elevation grids,
not finished meshes. BeamNG's Lua runtime creates geometry while playing. No
Python, SQLite, OSM PBF, launcher, server or generated mesh is shipped to players.
"""
import argparse
from datetime import date
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import zipfile
import zlib

import numpy as np
import shapely

import country_format as binary
import fast_sources as sources
import looks
import nature
import venues


FORMAT = 'earthng-features-v2'
# EARTHNG_CELLS_V3=1 writes fixed-width blocks (EGB3, country_format.transcode_cell) that the game
# copies with one ffi.copy. They decode 2.9 times faster, but in the game the landing in central
# Kyiv was the same (generator 7.17 s against 7.29 s, out/egb-01..04) and a pack 15 % larger; driving
# in Manhattan at 40 m/s built as many tiles with the same road lead (out/egb-ab-1116), so packs
# stay v2 (docs/RUST_IN_MOD.md, "EGB3 у паках"; docs/PERFORMANCE.md, "Їзда: EGB2 проти EGB3").
FIXED_CELLS = os.environ.get('EARTHNG_CELLS_V3', '').strip() in ('1', 'yes', 'on', 'true')
CELL = 1000
HALO = 100
GRID = 25
GRID_FINE = 10       # metres of a cell's elevation grid over a local ~10 m DEM (z13, est_dem)
MARGIN = 4000             # metres a region exports beyond its core box: driving room
GRID_STEP = (1.5, 1.0)    # degrees of a region core: ~105 x 111 km in Ukraine
PAD = (0.12, 0.08)        # source window beyond the core: MARGIN + HALO + tile buffer
ID = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,94}[a-z0-9])?\Z')
SOURCE_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,95}\Z')


def _identifier(value, label):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f'{label} must use lowercase letters, digits or hyphens')
    return value


def _json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as exc:
        raise ValueError(f'cannot read JSON {path}: {exc}') from exc


def _finite(values, size, label):
    if not isinstance(values, (list, tuple)) or len(values) != size or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
        raise ValueError(f'{label} must contain {size} finite numbers')
    return values


def _bounds(values, label):
    _finite(values, 4, label)
    if values[0] >= values[2] or values[1] >= values[3]:
        raise ValueError(f'{label} must have positive width and height')
    return values


def _encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(',', ':')).encode('utf8')


def _xyz(store, xy, height=None, pending=None):
    """[[x, y, z]] of xy on the terrain (or at height). With pending, terrain points are
    queued: the returned list is filled by _sample_pending, one DEM lookup for a whole cell."""
    xy = np.asarray(xy, dtype=float)[:, :2]
    if height is None and pending is not None:
        result = []
        pending.append((xy, result))
        return result
    z = store.terrain.sample(xy) if height is None else np.full(len(xy), height)
    result = np.column_stack([xy, z])
    if not np.isfinite(result).all():
        raise ValueError('source geometry contains non-finite coordinates or elevations')
    return result.tolist()


def _sample_pending(store, pending):
    if not pending:
        return
    xy = np.concatenate([part for part, _ in pending])
    result = np.column_stack([xy, store.terrain.sample(xy)])
    if not np.isfinite(result).all():
        raise ValueError('source geometry contains non-finite coordinates or elevations')
    at = 0
    for part, out in pending:
        out.extend(result[at:at + len(part)].tolist())
        at += len(part)


def _parts(geometry, kind):
    if geometry.geom_type == kind:
        yield geometry
    elif hasattr(geometry, 'geoms'):
        for part in geometry.geoms:
            yield from _parts(part, kind)


def _rings(store, polygon, height=None, pending=None):
    # Preserve the full outer boundary and every hole. Lua performs triangulation.
    return [_xyz(store, ring.coords, height, pending) for ring in [polygon.exterior, *polygon.interiors]]


def road_feature(fid, data):
    """Preserve every bend/profile knot, adding samples along long segments."""
    xy = np.asarray(data['xy'], dtype=float)[:, :2]
    profile = np.asarray(data['prof'], dtype=float)
    if len(xy) < 2 or profile.ndim != 2 or profile.shape[0] != 2 or profile.shape[1] < 2:
        raise ValueError(f'road {fid}: invalid centre line or height profile')
    if not np.isfinite(xy).all() or not np.isfinite(profile).all():
        raise ValueError(f'road {fid}: non-finite centre line or height profile')
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    if distance[-1] <= 0 or np.any(np.diff(profile[0]) < 0):
        raise ValueError(f'road {fid}: invalid profile distances')
    knots = np.unique(np.r_[distance, profile[0], np.arange(0., distance[-1], 20.)])
    knots = knots[(knots >= 0.) & (knots <= distance[-1])]
    points = np.column_stack([np.interp(knots, distance, xy[:, 0]),
                              np.interp(knots, distance, xy[:, 1]),
                              np.interp(knots, profile[0], profile[1])]).tolist()
    width = float(data['width'])
    if not math.isfinite(width) or width <= 0:
        raise ValueError(f'road {fid}: invalid width')
    tags = data['tags']
    way = data.get('way')
    if type(way) is int and way > 0:      # the OSM way (edits find a road by it; the record's layout stays)
        tags = dict(tags, e2r_way=str(way))
    return {'id': str(fid), 'points': points, 'width': width,
            'tags': tags, 'nodes': [str(n) for n in data['nodes']]}


class Despiked:
    """DEM without single-spot spikes and pits. Terrarium has void artefacts of a few pixels
    (Zanzibar: +254 m and -66 m beside 20 m ground; a green cone in the game). A sample more
    than SPIKE metres from the median of its 5 x 5 neighbourhood (25 m steps) takes the median.
    The result depends on the world point alone, so neighbouring cells keep identical seams."""
    SPIKE = 40.
    OFFSETS = np.array([(dx, dy) for dy in range(-2, 3) for dx in range(-2, 3)], dtype=float) * GRID

    def __init__(self, terrain):
        self.terrain = terrain

    def native(self):
        native = getattr(self.terrain, 'native', None)
        return native() if native is not None else None

    def sample(self, xy):
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        if not len(xy):
            return np.array([])
        native = self.native()
        if native is not None:
            return native.despiked(xy, GRID, self.SPIKE)
        around = (xy[:, None, :] + self.OFFSETS[None, :, :]).reshape(-1, 2)
        heights = np.asarray(self.terrain.sample(around), dtype=float).reshape(len(xy), len(self.OFFSETS))
        centre, median = heights[:, len(self.OFFSETS) // 2], np.median(heights, axis=1)
        return np.where(np.abs(centre - median) > self.SPIKE, median, centre)

    def grid(self, xs, ys):
        """sample() of the lattice ys x xs (GRID steps, row-major), each raw height read once:
        the 5 x 5 neighbourhoods of lattice points are lattice points too."""
        native = self.native()
        if native is not None:
            return native.grid(xs, ys, GRID, self.SPIKE)
        step = xs[1] - xs[0] if len(xs) > 1 else GRID
        ex = np.r_[xs[0] - 2*step, xs[0] - step, xs, xs[-1] + step, xs[-1] + 2*step]
        ey = np.r_[ys[0] - 2*step, ys[0] - step, ys, ys[-1] + step, ys[-1] + 2*step]
        raw = np.asarray(self.terrain.sample(np.array([(x, y) for y in ey for x in ex])),
                         dtype=float).reshape(len(ey), len(ex))
        windows = np.lib.stride_tricks.sliding_window_view(raw, (5, 5)).reshape(len(ys), len(xs), 25)
        centre, median = raw[2:-2, 2:-2], np.median(windows, axis=2)
        return np.where(np.abs(centre - median) > self.SPIKE, median, centre).ravel()


def _scenery(store, rect, depth=0):
    """Scenery under rect. A padded cell at a package's ragged edge (coast, border) may lie in
    no single OSM tile; its quarters are read from whichever tiles hold them, and a quarter
    held by none (open sea outside the package) has no scenery. Callers drop duplicate ids."""
    try:
        return store.scenery(rect)
    except ValueError as exc:
        if 'no_osm' not in str(exc):
            raise
        if depth >= 3:
            return []
    mx, my = (rect[0]+rect[2])/2, (rect[1]+rect[3])/2
    return [record for part in ([rect[0], rect[1], mx, my], [mx, rect[1], rect[2], my],
                                [rect[0], my, mx, rect[3]], [mx, my, rect[2], rect[3]])
            for record in _scenery(store, part, depth + 1)]


def _on_ground(store, line):
    """The runs of a power line's poles that have ground under them: the line itself, but where it
    leaves the downloaded DEM. It is kept whole (compile_cell) and can run on for tens of km past a
    small map (Truro, Nova Scotia: 17 km); one far pole without elevation took every cell the line
    crosses with it. A run ends at a pole, and depends on the DEM alone: the same in every cell."""
    def known(xy):
        try:
            store.terrain.sample(xy)
        except FileNotFoundError as exc:
            if 'no_dem' not in str(exc):
                raise
            return False
        return True

    poles = np.asarray(line.coords, dtype=float)[:, :2]
    if known(poles):
        return [line]
    runs, run = [], []
    for pole in poles:
        if known(pole[None]):
            run.append(pole)
        else:
            runs, run = runs + [run], []
    return [shapely.LineString(run) for run in runs + [run] if len(run) > 1]


def compile_cell(store, rect, include=None):
    """Source records with a halo; all XY and Z share the source index's frame."""
    padded = [rect[0]-HALO, rect[1]-HALO, rect[2]+HALO, rect[3]+HALO]
    cell = {name: [] for name in ('roads', 'junctions', 'buildings', 'areas', 'lines', 'points')}
    seen = set()
    for fid, kind, data, geometry in store.query(padded):
        identity = (kind, fid)
        if identity in seen:
            continue
        seen.add(identity)
        if kind == 'road':
            cell['roads'].append(road_feature(fid, data))
        elif kind == 'junction':
            # The source's solved node h includes the old surface lift. Lua adds
            # its own road lift, so export the same underlying road datum here.
            height = float(data['h']) - sources.ROAD_LIFT
            for n, part in enumerate(_parts(geometry, 'Polygon')):
                cell['junctions'].append({'id': f'{fid}:{n}',
                                          'rings': _rings(store, part, height), 'height': height})
    seen.clear()
    pending, points, tidal = [], [], []
    for fid, kind, data, geometry in _scenery(store, padded):
        if kind == 'coastline' or (kind, fid) in seen or not looks.keep_scenery(kind, include):
            continue
        seen.add((kind, fid))
        tags = data.get('tags', {})
        if kind == 'water' and tags.get('water') == 'harbour' and _at_sea_level(store, geometry):
            tidal.append(geometry)
        # a power line stays whole: its nodes are its poles, a cut end would be a wire to nowhere
        if kind not in ('building', 'power') and not shapely.box(*padded).contains(geometry):
            # A forest or field spans dozens of cells; whole, it was copied into each of them
            # (4/5 of a rural cell). Lua clips to the tile anyway, and the tile lies inside
            # this padded cell, so the cut 100 m outside the cell never shows.
            geometry = shapely.clip_by_rect(geometry, *padded)
        for n, part in enumerate(_parts(geometry, 'Polygon')):
            feature = {'id': f'{fid}:{n}', 'kind': kind, 'rings': _rings(store, part, None, pending), 'tags': tags}
            if kind == 'building':
                height = max(2.5, min(850., sources.number(tags.get('height'),
                             sources.number(tags.get('building:levels'), 3) * 3)))
                feature.update(height=height, minHeight=max(0., sources.number(tags.get('min_height'),
                               sources.number(tags.get('building:min_level'), 0.) * 3)))
                cell['buildings'].append(feature)
            else:
                cell['areas'].append(feature)
        lines = _parts(geometry, 'LineString')
        if kind == 'power':
            lines = [run for part in lines for run in _on_ground(store, part)]
        for n, part in enumerate(lines):
            cell['lines'].append({'id': f'{fid}:{n}', 'kind': kind,
                                  'points': _xyz(store, part.coords, None, pending), 'tags': tags})
        for n, part in enumerate(_parts(geometry, 'Point')):
            feature = {'id': f'{fid}:{n}', 'kind': kind, 'pos': _xyz(store, [[part.x, part.y]], None, pending),
                       'tags': tags}
            points.append(feature)
            cell['points'].append(feature)
    _sample_pending(store, pending)
    for feature in points:
        feature['pos'] = feature['pos'][0]
    cell['areas'] = nature.partition(cell['areas'])
    cover = getattr(store, 'landcover', None)
    if cover is not None and (not include or include.get('cover', True) or include.get('water', True)):
        # Detailed mapped footprints win over satellite classes. Raster areas
        # carry no sampled Z: runtime drapes them on the shared final surface.
        overrides = [shapely.Polygon(f['rings'][0], f['rings'][1:])
                     for f in cell['areas'] + cell['buildings']
                     if f.get('rings') and f.get('kind') not in ('fuel_site', 'grocery_site', 'fast_food_site', 'post_site', 'service_site', 'pin_site', 'pier')]
        for n, (kind, geometry, tags) in enumerate(cover.areas(rect, overrides)):
            if not looks.keep_scenery(kind, include):
                continue
            for k, part in enumerate(_parts(geometry, 'Polygon')):
                rings = [[[float(p[0]), float(p[1]), 0.] for p in ring.coords]
                         for ring in [part.exterior, *part.interiors]]
                cell['areas'].append({'id': f'wc:{int(rect[0])}:{int(rect[1])}:{n}:{k}',
                                      'kind': kind, 'tags': tags, 'rings': rings})
    for features in cell.values():
        features.sort(key=lambda feature: feature['id'])
    step = grid_step(store)
    xs = np.arange(rect[0], rect[2]+step, step, dtype=float)
    ys = np.arange(rect[1], rect[3]+step, step, dtype=float)
    if isinstance(store.terrain, Despiked):
        heights = store.terrain.grid(xs, ys)
    else:
        heights = np.asarray(store.terrain.sample(np.array([(x, y) for y in ys for x in xs])), dtype=float)
    if not np.isfinite(heights).all():
        raise ValueError('non-finite terrain grid')
    heights = _flood(xs, ys, _coast(store, rect, xs, ys, heights), tidal)
    cell['terrain'] ={'rect': list(rect), 'nx': len(xs), 'ny': len(ys), 'heights': heights.tolist()}
    return cell


def grid_step(store):
    """GRID, or GRID_FINE when the store reads a finer local DEM."""
    terrain = getattr(store.terrain, 'terrain', store.terrain)
    zoom = getattr(terrain, 'zoom', 12)
    return GRID_FINE if isinstance(zoom, int) and zoom > 12 else GRID


def _coastlines(store, box):
    """natural=coastline ways (local frame) under box. A source store reads them once per OSM tile:
    a full scenery read of the window cost a dense Manhattan cell ~80 s. Other stores (tests)
    give them through scenery."""
    tiles = getattr(store, 'source_index', {}).get('tiles')
    if not tiles or not hasattr(store, 'meta'):
        return [geometry for _fid, kind, _data, geometry in _scenery(store, box) if kind == 'coastline']
    from osmium_compat import osmium
    # Every tile of an island holds the island's whole coastline, and a worker visits hundreds of
    # tiles: each way is kept once, as an array (16 bytes a vertex, not ~110 in a list of tuples),
    # and a tile only remembers which ways it holds.
    cache = store.__dict__.setdefault('_coast_tiles', {})
    shore = store.__dict__.setdefault('_coast_ways', {})
    w, s, e, n = store.frame.geo_bbox(box)
    ways = {}
    for key, entry in tiles.items():
        cw, cs, ce, cn = entry['coverage']
        if ce < w or cw > e or cn < s or cs > n:
            continue
        if key not in cache:
            held = []
            for obj in osmium.FileProcessor(str(Path(store.meta['source']) / entry['file'])).with_locations()                     .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.TagFilter(('natural', 'coastline'))):
                try:
                    coords = [(nd.lon, nd.lat) for nd in obj.nodes]
                except osmium.InvalidLocationError:
                    continue
                if len(coords) >= 2:
                    held.append(obj.id)
                    if obj.id not in shore:
                        shore[obj.id] = np.array(coords, dtype=float)
            cache[key] = held
        for way in cache[key]:
            ways[way] = shore[way]
    if not ways:
        return []
    lines = [shapely.LineString(ways[k]) for k in sorted(ways)]
    return list(shapely.transform(lines, store.frame.local, interleaved=False))


COAST_BAND = 1500.  # metres from an OSM coastline within which its side overrides the DEM's sea
COAST_DRY = 300.    # land this close to the coastline stays above the sea plane


def _coast(store, rect, xs, ys, heights):
    """Terrarium blurs the shore over several hundred metres: off Copacabana the sea was +3 m
    ground 650 m out, so the sea plane stopped short and a forest grew on the water. An OSM
    coastline has the land on its left. The nearest coastline within COAST_BAND decides each
    grid point: on its right the ground sinks under the sea plane (deeper with distance), on its
    left within COAST_DRY it stays above it. The nearest shore, not a band per shore, so the sea
    beside a narrow cape is still sea. Depends on the world point and the coastline alone (all
    of it within reach is read), so cell seams stay identical."""
    if float(np.min(heights)) > sources.LIFT + 60:
        return heights      # no sea in reach of this cell's DEM: the shore fix cannot apply
    # the nearest coastline point of any grid point within the band lies in this window
    reach = COAST_BAND + 50
    wide = [rect[0] - reach, rect[1] - reach, rect[2] + reach, rect[3] + reach]
    pieces = [part for line in _coastlines(store, wide)
              for part in _parts(shapely.clip_by_rect(line, *wide), 'LineString') if part.length > 0]
    if not pieces:
        return heights
    lines = list(_parts(shapely.line_merge(shapely.MultiLineString(pieces), directed=True), 'LineString'))
    gx, gy = np.meshgrid(xs, ys)
    px, py = gx.ravel(), gy.ravel()
    points = shapely.points(px, py)
    distances = np.stack([shapely.distance(line, points) for line in lines])
    nearest, distance = distances.argmin(axis=0), distances.min(axis=0)
    side = np.zeros(len(px))
    for k, line in enumerate(lines):
        mask = (nearest == k) & (distance <= COAST_BAND)
        if not mask.any():
            continue
        # the side of the coastline's local direction at the nearest point (1 m either way)
        along = shapely.line_locate_point(line, points[mask])
        a = shapely.line_interpolate_point(line, np.maximum(along - 1, 0))
        b = shapely.line_interpolate_point(line, np.minimum(along + 1, line.length))
        ax, ay, bx, by = shapely.get_x(a), shapely.get_y(a), shapely.get_x(b), shapely.get_y(b)
        side[mask] = np.sign((bx - ax) * (py[mask] - ay) - (by - ay) * (px[mask] - ax))
    level = sources.LIFT
    out = np.asarray(heights, dtype=float).copy()
    wet = side < 0
    dry = (side > 0) & (distance <= COAST_DRY)
    out[wet] = np.minimum(out[wet], level - 1.0 - 0.01 * np.minimum(distance[wet], 600))
    out[dry] = np.maximum(out[dry], level + 0.6)
    return out


HARBOUR_RISE = 12.  # a water=harbour is the sea's when the DEM keeps it this close to sea level
HARBOUR_FLOOR = 2.  # metres its ground lies under the sea plane


def _at_sea_level(store, geometry):
    """An inland river port is water=harbour too: its own level, no pit under it. The polygon's
    one inner point answers, so every cell of it agrees."""
    point = geometry.representative_point()
    return float(np.ravel(store.terrain.sample(np.array([(point.x, point.y)])))[0]) <= sources.LIFT + HARBOUR_RISE


def _flood(xs, ys, heights, waters):
    """Port Jackson: the coastline stops at the Heads and the harbour is natural=water, so _coast
    does not reach it and the water lay on the DEM's blur, a hump over the Opera House."""
    if not waters:
        return heights
    gx, gy = np.meshgrid(xs, ys)
    wet = shapely.contains_xy(shapely.union_all(waters), gx.ravel(), gy.ravel())
    out = np.asarray(heights, dtype=float).copy()
    out[wet] = np.minimum(out[wet], sources.LIFT - HARBOUR_FLOOR)
    return out


def _source_meta(directory):
    meta = _json(Path(directory) / 'region.json')
    raw_id = meta.get('id')
    if not isinstance(raw_id, str) or not SOURCE_ID.fullmatch(raw_id):
        raise ValueError('source region id must use lowercase letters, digits, underscores or hyphens')
    if meta.get('generator') != sources.VERSION:
        raise ValueError(f'{raw_id}: unsupported source index; expected {sources.VERSION}')
    _bounds(meta.get('bbox'), f'{raw_id}: source bbox')
    spec = meta.get('frame')
    if not isinstance(spec, dict) or not isinstance(spec.get('crs'), str):
        raise ValueError(f'{raw_id}: source index needs its geographic frame')
    _finite(spec.get('origin'), 2, f'{raw_id}: frame origin')
    return meta


def _local_bbox(frame, bbox):
    x, y = frame.local([bbox[0], bbox[0], bbox[2], bbox[2]], [bbox[1], bbox[3], bbox[1], bbox[3]])
    return [float(min(x)), float(min(y)), float(max(x)), float(max(y))]


def _provenance(meta, index):
    """Keep the source snapshot identity and attribution, without authoring paths."""
    original = index.get('source') or meta.get('source') or meta['id']
    basename = str(original).replace('\\', '/').rstrip('/').rsplit('/', 1)[-1]
    source_id = re.sub(r'(?i)(?:\.osm)?\.pbf$', '', basename)
    result = {'source': 'OpenStreetMap contributors', 'license': 'ODbL-1.0', 'sourceId': source_id}
    match = re.search(r'(?:^|-)(\d{2})(\d{2})(\d{2})$', source_id)
    if match:
        try:
            result['sourceDate'] = date(2000 + int(match[1]), int(match[2]), int(match[3])).isoformat()
        except ValueError:
            pass  # A package name is evidence of a date only when it is valid.
    return result


def _deflate(data, level=9):
    """Raw deflate of one zip member. Same compressor zipfile uses at this level, so a block
    compressed in a worker is byte-for-byte the member writestr used to write on one thread."""
    compressor = zlib.compressobj(level, zlib.DEFLATED, -15)
    blob = compressor.compress(data) + compressor.flush()
    return zlib.crc32(data) & 0xffffffff, len(data), blob


def _write_map(archive, directory, prefix):
    """build_map.write_archive with the PNGs deflated side by side (zlib lets go of the GIL):
    a city's 64 MB of map tiles took 3 s on one thread. Same members, same compression level."""
    from concurrent.futures import ThreadPoolExecutor
    paths = [p for p in sorted(Path(directory).iterdir()) if p.suffix in ('.json', '.png', '.tsv')]

    def deflate(path):
        return _deflate(path.read_bytes(), zlib.Z_DEFAULT_COMPRESSION)
    with ThreadPoolExecutor(8) as threads:
        for path, (crc, size, blob) in zip(paths, threads.map(deflate, paths)):
            info = zipfile.ZipInfo.from_file(path, prefix.rstrip('/') + '/' + path.name)
            _write_deflated(archive, info.filename, crc, size, blob, info=info, level=zlib.Z_DEFAULT_COMPRESSION)


def _write_deflated(archive, path, crc, size, blob, info=None, level=9):
    """Append a member that is already deflated. ZipFile.writestr compresses on the calling
    thread; a country is hundreds of thousands of blocks, and that one thread was the export.
    info: the member's own ZipInfo (date and mode), else a fixed date."""
    if info is None:
        info = zipfile.ZipInfo(path, date_time=(2020, 1, 1, 0, 0, 0))
        info.external_attr = 0o600 << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    info.compress_level = level
    info.CRC = crc
    info.file_size = size
    info.compress_size = len(blob)
    archive._writecheck(info)
    archive._didModify = True
    if archive._seekable:
        archive.fp.seek(archive.start_dir)
    info.header_offset = archive.fp.tell()
    archive.fp.write(info.FileHeader(False))
    archive.fp.write(blob)
    archive.filelist.append(info)
    archive.NameToInfo[info.filename] = info
    archive.start_dir = archive.fp.tell()


def _write(archive, path, data):
    # Stable member timestamps make the same sources produce the same archive.
    _write_deflated(archive, path, *_deflate(data))


def _write_json(archive, path, value):
    _write(archive, path, _encode(value))


# The data every pack is built from; build_country(credits=) adds the optional sources
# (est_dem.credit, est_roads.CREDIT). A pack shared without this repo still names them.
CREDITS = ({'source': 'OpenStreetMap contributors', 'data': 'map data', 'license': 'ODbL-1.0',
            'url': 'https://www.openstreetmap.org/copyright'},
           {'source': 'Terrarium elevation tiles (AWS Terrain Tiles)', 'data': 'elevation',
            'url': 'https://registry.opendata.aws/terrain-tiles/'})


def _credits_text(title, credits):
    lines = [f'EarthNG map pack: {title}', '', 'Built from:']
    for c in credits:
        lines.append('- ' + ', '.join(v for v in (c['source'], c.get('data'), c.get('license')) if v))
        lines.append('  ' + c['url'])
    return ('\n'.join(lines) + '\n').encode('utf-8')


def _scenery_plan(store, rect, depth=0):
    """The (rect, OSM tile key) reads _scenery(store, rect) makes, in its order."""
    import osm_tiles
    hit = osm_tiles.tile_for(store.source_index, store.frame.geo_bbox(rect))
    if hit:
        return [(*rect, hit[0])]
    if depth >= 3:
        return []
    mx, my = (rect[0]+rect[2])/2, (rect[1]+rect[3])/2
    return [leaf for part in ([rect[0], rect[1], mx, my], [mx, rect[1], rect[2], my],
                              [rect[0], my, mx, rect[3]], [mx, my, rect[2], rect[3]])
            for leaf in _scenery_plan(store, part, depth + 1)]


def _coast_tiles(store, rect):
    """The OSM tiles _coastlines(store, ...) reads for _coast(store, rect, ...), in their order."""
    reach = COAST_BAND + 50
    w, s, e, n = store.frame.geo_bbox([rect[0] - reach, rect[1] - reach, rect[2] + reach, rect[3] + reach])
    # the index's coverages as one array, kept on the store: a loop over every tile of the index
    # for each cell was a third of a native country cell's time (6.5 ms of the cell's 19)
    tiles = getattr(store, 'source_index', {}).get('tiles', {})
    cached = getattr(store, '_coast_index', None)
    if cached is None or cached[0] is not tiles:
        keys = list(tiles)
        cover = np.array([tiles[key]['coverage'] for key in keys], dtype=float).reshape(-1, 4)
        cached = store._coast_index = (tiles, keys, cover)
    _, keys, cover = cached
    near = ~((cover[:, 2] < w) | (cover[:, 0] > e) | (cover[:, 3] < s) | (cover[:, 1] > n))
    return [keys[k] for k in np.flatnonzero(near)]


def _native_cells(store, cells, include):
    """{(i, j): (payload, roads)} of the cells earthng-mapbuilder compiles (rust/crates/cells:
    compile_cell through shapely's GEOS, the same bytes); {} where it cannot run. It reads the
    scenes from Store.scene_dir, so only a build with shared scenes uses it; the cells it leaves
    (landcover, any error) compile here. A cell by the sea reads the coastlines of the tiles round
    it from their scenes: those not read yet are read here and the cell is asked again."""
    import native_tool
    terrain = getattr(store.terrain, 'terrain', None)
    if (getattr(store, 'scene_dir', None) is None or getattr(store, 'landcover', None) is not None
            or not isinstance(store.terrain, Despiked) or terrain is None or terrain.native() is None
            or native_tool.tool() is None):
        return {}
    code = str(store.frame.crs).upper()
    tasks = []
    for i, j in cells:
        padded = [i*CELL-HALO, j*CELL-HALO, (i+1)*CELL+HALO, (j+1)*CELL+HALO]
        leaves = _scenery_plan(store, padded)
        for leaf in leaves:
            store.save_scene(leaf[4])
        tasks.append((i, j, leaves, _coast_tiles(store, [i*CELL, j*CELL, (i+1)*CELL, (j+1)*CELL])))
    config = {'index': str(store.directory / 'sources.sqlite'), 'scenes': str(store.scene_dir),
              'dem': {'cache': str(terrain.cache), 'zoom': terrain.zoom, 'epsg': int(code[5:]),
                      'cx': store.frame.cx, 'cy': store.frame.cy, 'lift': sources.LIFT},
              'step': grid_step(store), 'include': include}
    try:
        found = native_tool.compile_cells(config, tasks)
        if not found:
            return {}
        done, left = found
        again = [task for task in tasks if left.get((task[0], task[1])) == native_tool.COAST_SCENES]
        if again:
            for key in sorted({key for task in again for key in task[3]}):
                store.save_scene(key)
            more = native_tool.compile_cells(config, again)
            if more:
                done.update(more[0])
    except (OSError, RuntimeError, ValueError):
        return {}
    return done


def compile_block(store, cells, include=None):
    """Encoded payloads {slot: bytes} and road counts {slot: n} of the given (i, j) cells."""
    payloads, roads = {}, {}
    native = _native_cells(store, cells, include)
    for i, j in cells:
        if (i, j) in native:
            slot = binary.slot(i, j)
            payloads[slot], roads[slot] = native[i, j]
            continue
        rect = [i*CELL, j*CELL, (i+1)*CELL, (j+1)*CELL]
        try:
            cell = compile_cell(store, rect, include)
        except FileNotFoundError as exc:
            if 'no_dem' not in str(exc):
                raise
            continue    # no elevation there (a border sliver): the cell is absent, not flat
        slot = binary.slot(i, j)
        payloads[slot] = binary.encode_cell(cell, rect[:2])
        roads[slot] = len(cell['roads'])
    return payloads, roads


def _finish_block(store, cells, include):
    """A block ready for the zip: deflated bytes and the presence mask, or None when every
    cell lacked elevation. Deflate runs here so each worker compresses its own blocks."""
    payloads, counts = compile_block(store, cells, include)
    try:
        return _pack(payloads, counts)
    except ValueError as exc:
        if FIXED_CELLS and 'cell relief over the u16 range' in str(exc):
            for i, j in cells:
                payload = payloads.get(binary.slot(i, j))
                if payload is not None:
                    try:
                        binary.transcode_cell(payload)
                    except ValueError as cause:
                        raise ValueError(f'{cause}: {store.directory}, cell ({i}, {j})') from cause
        raise


def _pack(payloads, counts):
    if not payloads:
        return None, counts
    data, mask = binary.encode_block(payloads, FIXED_CELLS)
    crc, size, blob = _deflate(data)
    return (crc, size, blob, mask), counts


_WORKER = {}


def _despike(store):
    if not isinstance(store.terrain, Despiked):
        store.terrain = Despiked(store.terrain)
    return store


def _worker_init(landcover=(), include=None):
    """One export worker serves every region of the country: it opens each region's store when
    that region's first block arrives and closes the region before it."""
    _WORKER.update(landcover=tuple(landcover or ()), include=include, directory=None, store=None)


def _worker_store(directory):
    if _WORKER.get('directory') != directory:
        old = _WORKER.get('store')
        if old is not None:
            if getattr(old, 'landcover', None) is not None:
                old.landcover.close()
            old.db.close()
        store = _despike(sources.Store(directory))
        if _WORKER.get('landcover'):
            from landcover import WorldCover
            store.landcover = WorldCover(_WORKER['landcover'], store.frame)
        _WORKER.update(directory=directory, store=store)
    return _WORKER['store']


def _worker_block(task):
    directory, key, cells, *scenes = task
    store = _worker_store(directory)
    store.scene_dir = scenes[0] if scenes else None
    return key, _finish_block(store, cells, _WORKER.get('include'))


# EARTHNG_COUNTRY_SCENES=0 keeps a country's blocks in Python (the reference for the native ones).
COUNTRY_SCENES = os.environ.get('EARTHNG_COUNTRY_SCENES', '1').strip() not in ('0', 'no', 'off', 'false')


def _country_scenes():
    """A new scene folder for a region of a whole-country export, or None where its blocks stay
    in Python. Native cells read their raw OSM tiles from scenes on disk (Store.scene_dir): a
    country's cells went to Python only because its workers kept the scenes in memory, ~3 times
    slower a cell (docs/MAPBUILDER_RS.md, "Клітинки нативно")."""
    import native_tool
    if not COUNTRY_SCENES or native_tool.tool() is None:
        return None
    return tempfile.mkdtemp(prefix='earthng-scenes-')


def _worker_part(task):
    """Part of a block, not yet packed: a city has too few blocks to keep every worker busy."""
    directory, key, cells, scenes = task
    store = _worker_store(directory)
    store.scene_dir = scenes
    return key, compile_block(store, cells, _WORKER.get('include'))


def _worker_scene(task):
    directory, key, scenes = task
    store = _worker_store(directory)
    store.scene_dir = scenes
    store.save_scene(key)
    return key


def _shared_scenes(executor, store, directory, parts, emit=print):
    """Read every raw OSM tile the parts' cells need once, side by side, into a new folder
    (Store.scene_dir): split between all workers, a city's tiles were each read by most of them."""
    import osm_tiles
    keys = set()
    for _key, cells in parts:
        for i, j in cells:
            padded = [i*CELL-HALO, j*CELL-HALO, (i+1)*CELL+HALO, (j+1)*CELL+HALO]
            hit = osm_tiles.tile_for(store.source_index, store.frame.geo_bbox(padded))
            if hit:
                keys.add(hit[0])
    folder = tempfile.mkdtemp(prefix='earthng-scenes-')
    tiles = store.source_index['tiles']
    order = sorted(keys, key=lambda k: -tiles[k].get('bytes', 0))     # the heaviest first
    # Queued ahead of the parts, not waited for: a part starts as soon as a worker is free and
    # waits only for the scenes it needs (Store.save_scene); the cells overlap the last reads.
    for key in order:
        executor.submit(_worker_scene, (str(directory), key, folder))
    emit(f'scenes: {len(order)} OSM tiles queued')
    return folder


def _block_parts(tasks, workers):
    """(key, cells) tasks split by cell rows into about 3 tasks a worker: Kyiv's 630 cells are
    16 blocks, four to a worker kept 4 of 12 processes busy for 170 s. None when the blocks
    alone are enough."""
    if not tasks or len(tasks) >= 4 * workers:
        return None
    split = min(binary.BLOCK, -(-3 * workers // len(tasks)))
    out = []
    for key, cells in tasks:
        rows = sorted({j for _, j in cells})
        size = -(-len(rows) // split)
        for k in range(0, len(rows), size):
            chosen = set(rows[k:k + size])
            out.append((key, [c for c in cells if c[1] in chosen]))
    return out


def _merged(futures, finished):
    """Packed blocks from futures of _worker_part results, as each block's last part arrives."""
    expected = {}
    for future in futures:
        expected[future.block] = expected.get(future.block, 0) + 1
    from concurrent.futures import ThreadPoolExecutor
    pending, packing = {}, []
    # deflate at level 9 is ~1 s a city block; zlib lets go of the GIL, so blocks pack side by side
    with ThreadPoolExecutor(4) as threads:
        for future in futures:
            for key, (payloads, counts) in finished(future):
                have = pending.setdefault(key, [{}, {}, 0])
                have[0].update(payloads)
                have[1].update(counts)
                have[2] += 1
                if have[2] == expected[key]:
                    del pending[key]
                    packing.append((key, threads.submit(_pack, have[0], have[1])))
            while packing and packing[0][1].done():
                key, job = packing.pop(0)
                yield key, job.result()
        for key, job in packing:
            yield key, job.result()


def _region_spec(region):
    """A region is a source-index directory, or {'dir', 'core', 'id'}: core is the lon/lat box
    this region answers landings for (neighbours share a few km of margin)."""
    if isinstance(region, dict):
        return Path(region['dir']), region.get('core'), region.get('id')
    return Path(region), None, None


def _runs(keys):
    """Rows of consecutive blocks, as (bj, bi0, bi1)."""
    rows = {}
    for bi, bj in keys:
        rows.setdefault(bj, []).append(bi)
    for bj in sorted(rows):
        xs = sorted(rows[bj])
        start = prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
                continue
            yield bj, start, prev
            start = prev = x
        yield bj, start, prev


def _clip(box, core):
    if core is None:
        return box
    out = [max(box[0], core[0]), max(box[1], core[1]), min(box[2], core[2]), min(box[3], core[3])]
    return out if out[0] < out[2] and out[1] < out[3] else None


def _landing(present, roads, frame, core):
    """The centre of a cell with roads whose whole 3 x 3 neighbourhood is exported, nearest
    the core's centre: a country button always lands on a road with full startup sources.
    A region without a single road (Everest's: trails only) lands in its most central cell
    with a full neighbourhood instead."""
    if core is not None:
        x, y = frame.local([(core[0]+core[2])/2], [(core[1]+core[3])/2])
        cx, cy = float(x[0]), float(y[0])
    else:
        cx = sum(i+.5 for i, _ in present)/len(present)*CELL
        cy = sum(j+.5 for _, j in present)/len(present)*CELL
    best = None
    wild = not any(roads.values())
    for (i, j) in sorted(present if wild else roads):
        if (wild or roads[(i, j)]) and all((i+a, j+b) in present for a in (-1, 0, 1) for b in (-1, 0, 1)):
            d = ((i+.5)*CELL-cx)**2 + ((j+.5)*CELL-cy)**2
            if best is None or d < best[0]:
                best = (d, [(i+.5)*CELL, (j+.5)*CELL])
    return best and best[1]


def _stopped(cancel):
    return cancel is not None and cancel.is_set()


def _region_begin(country_id, region, bbox, emit, landcover=(), include=None, cancel=None, executor=None):
    """Open a region and queue its blocks on executor (or none: _region_end compiles them).
    The next region is begun before this one ends, so the workers never wait on a region's tail."""
    directory, core, region_id = _region_spec(region)
    meta = _source_meta(directory)
    region_id = region_id or meta['id'].replace('_', '-')
    _identifier(region_id, 'region id')
    if core is not None:
        core = [float(v) for v in _bounds(list(core), f'{region_id}: core box')]
    store = _despike(sources.Store(directory))
    ok = False
    try:
        if landcover:
            from landcover import WorldCover
            store.landcover = WorldCover(landcover, store.frame)
        provenance = _provenance(meta, getattr(store, 'source_index', {}))
        frame = store.frame
        if bbox is not None:
            local = list(bbox)
        elif core is not None:
            c = _local_bbox(frame, core)
            local = [c[0]-MARGIN, c[1]-MARGIN, c[2]+MARGIN, c[3]+MARGIN]
        else:
            local = _local_bbox(frame, meta['bbox'])
        _bounds(local, 'local export bbox')
        base = f'earthng/countries/{country_id}/regions/{region_id}'
        outline = region.get('shape') if isinstance(region, dict) else None
        if outline is not None:
            import shapely
            shapely.prepare(outline)
        blocks = {}
        for j in range(math.floor(local[1]/CELL), math.ceil(local[3]/CELL)):
            for i in range(math.floor(local[0]/CELL), math.ceil(local[2]/CELL)):
                rect = [i*CELL, j*CELL, (i+1)*CELL, (j+1)*CELL]
                # a section exports the cells of its outline, not of its whole box
                if outline is not None and not outline.intersects(shapely.box(*frame.geo_bbox(rect))):
                    continue
                if store.covered(rect):
                    blocks.setdefault((i // binary.BLOCK, j // binary.BLOCK), []).append((i, j))
        if isinstance(region, dict) and region.get('shapeHalo'):
            # A one-kilometre corridor can be narrower than the required 3 x 3
            # startup neighbourhood. Keep one surrounding source cell for terrain.
            selected = {cell for cells in blocks.values() for cell in cells}
            for i, j in sorted({(i+a, j+b) for i, j in selected
                                for a in (-1, 0, 1) for b in (-1, 0, 1)} - selected):
                if store.covered([i*CELL, j*CELL, (i+1)*CELL, (j+1)*CELL]):
                    blocks.setdefault((i // binary.BLOCK, j // binary.BLOCK), []).append((i, j))
        if not blocks:
            raise EmptySelection(f'{region_id}: export contains no fully covered source cells')
        total = sum(len(v) for v in blocks.values())
        emit(f'export {region_id}: {total} cells in {len(blocks)} blocks')
        if _stopped(cancel):
            raise InterruptedError('build stopped')
        tasks = sorted(blocks.items())
        parts = None
        if executor is not None:
            parts = _block_parts(tasks, getattr(executor, '_max_workers', 1))
        scenes = None
        if parts is not None:
            scenes = _shared_scenes(executor, store, directory, parts, emit)
            futures = []
            for key, cells in parts:
                futures.append(executor.submit(_worker_part, (str(directory), key, cells, scenes)))
                futures[-1].block = key
        elif executor is not None:
            # four neighbouring blocks to a worker at a time: they share raw OSM tiles (SCENES).
            # With the native tool the tiles also go once into this region's scene folder, so the
            # blocks compile in Rust as a city's do (the same bytes)
            scenes = _country_scenes()
            futures = [executor.submit(_worker_run, [(str(directory), key, cells, scenes) for key, cells in tasks[k:k + 4]])
                       for k in range(0, len(tasks), 4)]
        else:
            futures = None
        ok = True
        return {'store': store, 'directory': directory, 'core': core, 'region_id': region_id, 'meta': meta,
                'provenance': provenance, 'frame': frame, 'base': base, 'blocks': blocks, 'total': total,
                'tasks': tasks, 'futures': futures, 'parts': parts is not None, 'scenes': scenes,
                'include': include}
    finally:
        if not ok:
            if getattr(store, 'landcover', None) is not None:
                store.landcover.close()
            store.db.close()


def _worker_run(tasks):
    return [_worker_block(task) for task in tasks]


def _region_end(archive, ctx, emit, cover_meta=None, vegetation=None, look=None, cancel=None, record=None,
                experiments=None):
    """Write a begun region's blocks as they finish, then its manifest. record (a list) also
    collects every written member, for _save_part."""
    store, core, region_id, frame, base = ctx['store'], ctx['core'], ctx['region_id'], ctx['frame'], ctx['base']
    blocks, total, provenance = ctx['blocks'], ctx['total'], ctx['provenance']
    try:
        def finished(future):
            # Stop is seen while a worker still compiles (a batch of dense blocks takes ~20 s)
            while True:
                try:
                    return future.result(timeout=.5)
                except TimeoutError:
                    if _stopped(cancel):
                        raise InterruptedError('build stopped') from None
        if ctx.get('parts'):
            results = _merged(ctx['futures'], lambda future: [finished(future)])
        elif ctx['futures'] is not None:
            results = (result for future in ctx['futures'] for result in finished(future))
        else:
            results = ((key, _finish_block(store, cells, ctx['include'])) for key, cells in ctx['tasks'])
        manifest_blocks, present, roads, done = {}, set(), {}, 0
        for (bi, bj), (packed, counts) in results:
            done += len(blocks[(bi, bj)])
            if _stopped(cancel):
                raise InterruptedError('build stopped')
            if not packed:
                continue
            crc, size, blob, mask = packed
            path = f'{base}/blocks/{bi}_{bj}.bin'
            _write_deflated(archive, path, crc, size, blob)
            if record is not None:
                record.append((path, crc, size, blob))
            manifest_blocks[f'{bi}_{bj}'] = {'path': '/' + path, 'mask': mask}
            for slot, n in counts.items():
                cell = (bi*binary.BLOCK + slot % binary.BLOCK, bj*binary.BLOCK + slot // binary.BLOCK)
                present.add(cell)
                roads[cell] = n
            if done == total or len(manifest_blocks) % 50 == 0:
                emit(f'export {region_id}: {done}/{total} cells')
        include = ctx['include']
        coverage = []
        if not present:
            raise ValueError(f'{region_id}: no cell exported (no_dem under every source cell)')
        exported = {}
        for i, j in present:
            exported.setdefault((i // binary.BLOCK, j // binary.BLOCK), []).append((i, j))
        for bj, bi0, bi1 in _runs(exported):
            cells = [c for bi in range(bi0, bi1 + 1) for c in exported[(bi, bj)]]
            rect = [min(i for i, _ in cells)*CELL, min(j for _, j in cells)*CELL,
                    (max(i for i, _ in cells)+1)*CELL, (max(j for _, j in cells)+1)*CELL]
            box = _clip(frame.geo_bbox(rect), core)
            if box:
                coverage.append(box)
        landing = _landing(present, roads, frame, core)
        if not coverage or (landing is None and core is not None):
            raise EmptySelection(f'{region_id}: no landable cells (roads with a complete neighbourhood) in its core')
        lon, lat = frame.geographic([0., 1., 0.], [0., 0., 1.])
        geo = [0., 0., float(lon[0]), float(lat[0]), float(lon[1]-lon[0]),
               float(lon[2]-lon[0]), float(lat[1]-lat[0]), float(lat[2]-lat[0])]
        _finite(geo, 8, 'geographic transform')
        boxes = [frame.geo_bbox([i*CELL, j*CELL, (i+1)*CELL, (j+1)*CELL]) for i, j in present
                 if not all((i+a, j+b) in present for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1)))]
        bounds = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                  max(b[2] for b in boxes), max(b[3] for b in boxes)]
        manifest = {'schemaVersion': 2, 'id': region_id, 'runtime': 'lua', 'sourceFormat': FORMAT,
                    'tileSize': sources.TILE, 'cellSize': CELL, 'blockCells': binary.BLOCK,
                    'frame': frame.spec(), 'geo': geo, 'bounds': bounds, 'coverage': coverage,
                    'seaLevel': sources.LIFT, 'cellCount': len(present), 'blocks': manifest_blocks, **provenance}
        if landing is not None:
            manifest['landing'] = landing
        manifest['natureVersion'] = nature.VERSION
        if vegetation:
            manifest['nature'] = vegetation
        if cover_meta:
            manifest['landcover'] = cover_meta
        if look:
            manifest['look'] = look
        if include:
            manifest['include'] = include
        if experiments:
            manifest['experiments'] = experiments
        kept = getattr(store, 'source_index', {}).get('woods')
        if kept:
            # the country's own survey of its woods (build_woods.py save): the trees of those OSM does not describe
            import build_woods
            grid = build_woods.region_file(Path(store.meta['source']) / kept, frame, sorted(present), CELL)
            if grid:
                manifest['woods'] = True
                member = (f'{base}/woods.bin', *_deflate(grid))
                _write_deflated(archive, *member)
                if record is not None:
                    record.append(member)
        path = f'{base}/manifest.json'
        _write_json(archive, path, manifest)
        if record is not None:
            record.append((path, manifest))
        return {'id': region_id, 'manifest': '/' + path, 'coverage': coverage, **provenance}
    finally:
        if getattr(store, 'landcover', None) is not None:
            store.landcover.close()
        store.db.close()
        if ctx.get('scenes'):
            shutil.rmtree(ctx['scenes'], ignore_errors=True)


# What a finished region of an export depends on besides its source index: the exporter's own code.
_PART_CODE = ('build_country', 'country_format', 'fast_sources', 'fast_style', 'retail', 'nature', 'looks', 'landcover')


def _part_key(region, *settings):
    """Name of a region's saved part: its source index, core and id, the export settings and the
    exporter's code. Anything else changed and the region is exported again."""
    import hashlib
    import importlib.util
    digest = hashlib.sha256()
    for name in _PART_CODE:
        spec = importlib.util.find_spec(name)
        if spec is not None and spec.origin:
            digest.update(Path(spec.origin).read_bytes())
    directory, core, region_id = _region_spec(region)
    digest.update(json.dumps([directory.name, core, region_id, FORMAT, FIXED_CELLS, nature.VERSION, *settings],
                             sort_keys=True, default=str).encode())
    outline = region.get('shape') if isinstance(region, dict) else None
    if outline is not None:
        if isinstance(outline, dict):
            outline = shapely.geometry.shape(outline)
        digest.update(shapely.to_wkb(outline, byte_order=1))
    label = re.sub(r'[^A-Za-z0-9-]+', '-', region_id or directory.name)
    return f'{label}-{digest.hexdigest()[:16]}.part'


def _save_part(path, result, members):
    import pickle
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    with open(temporary, 'wb') as f:
        pickle.dump({'result': result, 'members': members}, f, protocol=pickle.HIGHEST_PROTOCOL)
    temporary.replace(path)


def _load_part(path):
    import pickle
    try:
        with open(path, 'rb') as f:
            part = pickle.load(f)
        return part if isinstance(part, dict) and 'members' in part else None
    except (OSError, EOFError, ValueError, pickle.UnpicklingError, AttributeError):
        return None


def _replay_part(archive, part):
    for member in part['members']:
        if len(member) == 4:
            _write_deflated(archive, *member)
        else:
            _write_json(archive, *member)
    return part['result']


def _export_region(archive, country_id, region, bbox, emit, jobs=1, landcover=(), cover_meta=None, vegetation=None,
                   include=None, look=None, cancel=None):
    """One region on its own (tests, one-region builds without a shared pool)."""
    ctx = _region_begin(country_id, region, bbox, emit, landcover, include, cancel)
    return _region_end(archive, ctx, emit, cover_meta, vegetation, look, cancel)


def build_country(country_id, title, version, regions, out, bbox=None, emit=print, jobs=1, landing=None, landcover=(), vegetation=None,
                  look=None, include=None, cancel=None, map_data=None, section=None, credits=(), experiments=None,
                  photo_index=None, require_far=False, real_colour=False, extra=None):
    """Stream source blocks to ZIP64 and atomically replace the completed archive.
    real_colour: also the land's real colour from Sentinel-2 (s2_colour.py: the far map and the
    near sheets), read from the open archive while building; a build that cannot reach it keeps
    the drawn colours.
    section: {'id', 'title'}: one region, written as a section of the country
    (earthng_<country>_<section>.zip with sections/<id>/section.json and no country manifest),
    which the game joins with the country's other mounted sections.
    credits: the optional sources' credits ({source, data, license, url}), after CREDITS in the
    manifest and in CREDITS.txt beside it.
    extra: more top-level fields of the country manifest (the proving ground's plan); they never
    replace a field the exporter writes."""
    _identifier(country_id, 'country id')
    if not isinstance(title, str) or not title.strip() or not isinstance(version, str) or not version.strip():
        raise ValueError('country title and version must be nonempty strings')
    if not regions:
        raise ValueError('at least one --region or --sources package is required')
    for key, value in (vegetation or {}).items():
        if key not in ('treeLine', 'coniferStart') or not math.isfinite(value) or not 0 <= value <= 6000:
            raise ValueError('vegetation heights must be finite metres above sea level in 0..6000')
    if look is not None:
        look = looks.canonical(look)
    if include is not None:
        include = looks.canonical_include(include)
    cover_meta = None
    if landcover:
        from landcover import provenance
        landcover = tuple(str(Path(p).resolve()) for p in landcover)
        cover_meta = provenance(landcover)
    if bbox is not None:
        _bounds(bbox, 'local export bbox')
    stream = isinstance(regions, RegionStream)
    if stream and jobs <= 1:
        regions = grid_regions(regions.source, regions.dem, regions.work, emit=emit, cancel=cancel)
        stream = False
    identifiers = []
    for region in (() if stream else regions):
        directory, _, given = _region_spec(region)
        identifiers.append(given or _source_meta(directory)['id'].replace('_', '-'))
    if stream:
        identifiers = list(regions.ids)
    if len(identifiers) != len(set(identifiers)):
        raise ValueError('duplicate region id after slug normalization')
    if section is not None:
        _identifier(section['id'], 'section id')
        if len(regions) != 1 or identifiers[0] != section['id']:
            raise ValueError('a section is one region with the section id')
    output = Path(out)
    output.mkdir(parents=True, exist_ok=True)
    target = output / (f'earthng_{country_id}.zip' if section is None else f"earthng_{country_id}_{section['id']}.zip")
    handle, temporary = tempfile.mkstemp(prefix=target.stem + '-', suffix='.zip.tmp', dir=output)
    os.close(handle)
    try:
        executor = None
        if jobs > 1:
            # one pool for the whole country (it was one per region: 80 start-ups, and every
            # region's last blocks left most workers idle)
            from concurrent.futures import ProcessPoolExecutor
            import multiprocessing
            cores = os.cpu_count() or jobs
            # with the index beside it the export may grow to the cores once the index is done
            # (_Shared.end_index); a pool starts its processes only as tasks come
            workers = max(jobs, cores - 1) if stream else jobs
            executor = ProcessPoolExecutor(workers, multiprocessing.get_context('spawn'),
                                           initializer=_worker_init, initargs=(landcover, include))
            if stream:
                # the index in its own pool beside the export's, both under one count of cores
                index_pool, index_workers = regions.index_pool()
                executor = _Shared(executor, max(jobs, cores), index_pool, index_workers,
                                   export_slots=jobs, export_most=workers)
                regions.shared = executor
        with zipfile.ZipFile(temporary, 'w', allowZip64=True) as archive:
            entries = []

            def skipped(region, exc):
                # A grid box of open sea or a border sliver: the rest of the country stays.
                if len(regions) == 1 or not isinstance(region, dict) or 'no ' not in str(exc):
                    raise exc
                emit(f'skip region: {exc}')

            # Each finished region is kept beside the pack until the pack is complete: a stopped
            # or failed export (an hour and a half for Ukraine) resumes with the regions it lacks.
            parts = output / f'.{target.stem}.parts'
            # The point switch changes the actual data, even when the Python source and region
            # index did not change. Never resume a baseline part for a data-rich export.
            import fast_style
            settings = (bbox, look, include, cover_meta, vegetation, [str(p) for p in landcover or ()],
                        bool(fast_style.POIS), experiments)

            def end(region, ctx):
                part = parts / _part_key(region, *settings)
                members = []
                try:
                    result = _region_end(archive, ctx, emit, cover_meta, vegetation, look, cancel, members,
                                         experiments=experiments)
                except ValueError as exc:
                    skipped(region, exc)
                    _save_part(part, None, [('skip', str(exc))])
                    return
                entries.append(result)
                _save_part(part, result, members)
            begun, failed = None, True
            try:
                for region in regions:
                    if _stopped(cancel):
                        raise InterruptedError('build stopped')
                    if region is None:
                        # the next region's index is not ready yet: write the begun one meanwhile
                        if begun is not None:
                            previous, begun = begun, None
                            end(*previous)
                        continue
                    saved = _load_part(parts / _part_key(region, *settings))
                    if saved is not None:
                        if begun is not None:
                            previous, begun = begun, None
                            end(*previous)
                        if saved['result'] is None:
                            emit(f"skip region: {saved['members'][0][1]}")
                        else:
                            entries.append(_replay_part(archive, saved))
                            emit(f"export {saved['result']['id']}: kept from the interrupted build")
                        continue
                    try:
                        ctx = _region_begin(country_id, region, bbox, emit, landcover, include, cancel, executor)
                    except ValueError as exc:
                        skipped(region, exc)
                        continue
                    previous, begun = begun, (region, ctx)
                    if previous is not None:
                        end(*previous)
                if begun is not None:
                    region, ctx = begun
                    begun = None
                    end(region, ctx)
                failed = False
            finally:
                if begun is not None:     # stopped or failed while it was queued
                    store = begun[1]['store']
                    if getattr(store, 'landcover', None) is not None:
                        store.landcover.close()
                    store.db.close()
                if executor is not None:
                    if failed:
                        # Stop or an error: queued blocks are dropped and running ones killed, as
                        # Pool.terminate() did; waiting on them took 40 s after a Stop.
                        if isinstance(executor, _Shared):
                            executor.terminate()
                        for process in list((getattr(executor, '_processes', None) or {}).values()):
                            process.terminate()
                    executor.shutdown(wait=True, cancel_futures=True)
            if not entries:
                raise ValueError('no region has landable cells')
            if stream:
                # regions finish in any order: the pack lists them in grid order, as before
                entries.sort(key=lambda entry: regions.order.get(entry['id'], len(regions.order)))
            # the map and the photos are made beside the regions (build_place): waited for here
            if callable(map_data):
                map_data = map_data()
            if callable(photo_index):
                photo_index = photo_index()
            provenance = {'source': 'OpenStreetMap contributors', 'license': 'ODbL-1.0'}
            snapshots = {entry['sourceId']: {key: entry[key] for key in ('sourceId', 'sourceDate') if key in entry}
                         for entry in entries}
            if len(snapshots) == 1:
                provenance.update(next(iter(snapshots.values())))
            else:
                provenance['sources'] = [snapshots[key] for key in sorted(snapshots)]
            manifest = {'schemaVersion': 1, 'kind': 'earthng-country', 'id': country_id,
                        'title': title.strip(), 'version': version.strip(), 'runtime': 'native',
                        'sourceFormat': FORMAT, 'coverage': [b for r in entries for b in r['coverage']],
                        'regions': entries, **provenance}
            if landing is not None:
                manifest['landing'] = {'lat': float(landing[0]), 'lon': float(landing[1])}
            manifest['natureVersion'] = nature.VERSION
            if cover_meta:
                manifest['landcover'] = cover_meta
            if look:
                manifest['look'] = look
            if include:
                manifest['include'] = include
            manifest['credits'] = [*CREDITS, *(credits or ())]
            for key, value in (extra or {}).items():
                manifest.setdefault(key, value)
            if photo_index is not None:
                import build_area_photos
                manifest['credits'].append({'source': build_area_photos.ATTRIBUTION,
                    'license': 'CC-BY-4.0', 'url': 'https://esa-worldcover.org/en/data-access'})
            # the register's places in this pack, for missions and the map (docs/VENUES.md)
            places = venues.catalogue(manifest['coverage'])
            if places:
                manifest['venues'] = len(places)
                manifest['credits'].extend(venues.credits(places))
            if section is None:
                folder = f'earthng/countries/{country_id}'
                _write_json(archive, f'{folder}/manifest.json', manifest)
            else:
                region = dict(entries[0], title=section['title'])
                manifest.update(kind='earthng-section', country=country_id, id=section['id'],
                                sectionTitle=section['title'], region=region)
                del manifest['regions']
                folder = f"earthng/countries/{country_id}/sections/{section['id']}"
                _write_json(archive, f'{folder}/section.json', manifest)
            label = title.strip() + (f" - {section['title']}" if section else '')
            _write(archive, f'{folder}/CREDITS.txt', _credits_text(label, manifest['credits']))
            if places:
                _write_json(archive, f'{folder}/venues.json', places)
            # Sections must work on their own, without a parent country or planet sidecar.
            if map_data is not None:
                if section is not None:
                    import build_map
                    with tempfile.TemporaryDirectory(prefix='earthng-section-map-') as map_work:
                        selected = build_map.subset(map_data, Path(map_work) / 'map', manifest['coverage'])
                        _write_map(archive, selected, f'{folder}/map')
                else:
                    _write_map(archive, map_data, f'{folder}/map')
            if photo_index is not None:
                build_area_photos.write_archive(archive, photo_index, folder + '/photos')
        _add_routing(temporary, jobs, emit, cancel)
        _add_far(temporary, emit, cancel, required=require_far)
        if real_colour:
            _add_real_colour(temporary, emit, cancel)
        os.replace(temporary, target)
        shutil.rmtree(output / f'.{target.stem}.parts', ignore_errors=True)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return target


def _add_routing(pack, jobs, emit, cancel=None):
    """The navigation's graph of every region (docs/NAVIGATION.md), from the pack's own roads, so
    the route a player picks works in the pack as it comes. Ukraine: 101 regions, 3.5 min at 3 jobs."""
    import build_routing
    from concurrent.futures import ProcessPoolExecutor
    with zipfile.ZipFile(pack) as archive:
        regions = build_routing.regions_of(archive)
    tasks = [(str(pack), region, prefix) for region, prefix in sorted(regions.items())]
    if not tasks:
        return
    import native_tool
    try:
        built = native_tool.routing(pack, emit, cancel)
    except (RuntimeError, OSError, ValueError) as exc:
        emit(f'native routing failed ({exc}); routing in Python')
        built = None
    if built is not None:
        tasks = []
    else:
        built = []
    workers = min(jobs or 1, len(tasks))
    pool = ProcessPoolExecutor(workers) if workers > 1 else None
    try:
        for done, (region, data, info) in enumerate((pool.map if pool else map)(build_routing.build_region, tasks), 1):
            if _stopped(cancel):
                raise InterruptedError('build stopped')
            built.append((region, data))
            emit(f"routing {done}/{len(tasks)}: {region}, {info['nodes']} nodes")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    with zipfile.ZipFile(pack, 'a', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        for region, data in built:
            country = regions[region].split('/')[2]
            # no clock in the pack: the same sources give the same bytes
            info = zipfile.ZipInfo(f'earthng/countries/{country}/routing/{region}.bin', date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o600 << 16
            archive.writestr(info, data)


FAR_SUFFIXES = ('.bin', '.color.dds', '_r.data.dds')


def _add_far(pack, emit, cancel=None, required=False):
    """The far view of every region (docs/FAR_VIEW.md) in the pack's own far/ folder beside
    regions/. Player builds require it: the shared planet has no regional fallback.
    Developer exports can explicitly keep the Python-only path (there is no Python far stage)."""
    import build_routing
    import native_tool
    with zipfile.ZipFile(pack) as archive:
        regions = build_routing.regions_of(archive)
    if not regions:
        return
    with tempfile.TemporaryDirectory(prefix='earthng-far-') as folder:
        try:
            built = native_tool.far(pack, folder, emit, cancel)
        except (RuntimeError, OSError, ValueError) as exc:
            if required:
                raise RuntimeError(f'Could not build the regional far view: {exc}') from exc
            emit(f'far view not built ({exc}); the pack has no far view')
            return
        if built is None:
            if required:
                raise RuntimeError('The regional far view requires the native Map Builder. '
                                   'Use the complete EarthNG.exe and enable native tools.')
            emit('far view not built: no native Map Builder (cargo build --release in rust/)')
            return
        if required:
            missing = [region + suffix for region in regions for suffix in FAR_SUFFIXES
                       if region not in built or not (Path(folder) / (region + suffix)).is_file()]
            if missing:
                raise RuntimeError('Regional far view is incomplete: ' + ', '.join(missing))
        with zipfile.ZipFile(pack, 'a', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for region in built:
                if region not in regions:
                    continue
                root = regions[region][:-len(f'regions/{region}/')]
                for suffix in FAR_SUFFIXES:
                    path = Path(folder) / f'{region}{suffix}'
                    if not path.is_file():
                        continue   # a region without colour map (tex_step 0) has only its .bin
                    # no clock in the pack: the same sources give the same bytes
                    info = zipfile.ZipInfo(f'{root}far/{region}{suffix}', date_time=(2020, 1, 1, 0, 0, 0))
                    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o600 << 16
                    archive.writestr(info, path.read_bytes())


def _add_real_colour(pack, emit, cancel=None):
    """The land's real colour (Sentinel-2, s2_colour.py) beside the far view it draws over. It
    needs the network and the far rasters; without either the pack is whole as it is."""
    import s2_colour
    cache = Path(os.environ.get('EARTHNG_S2_CACHE') or Path(__file__).resolve().parent.parent / 'data' / 's2')
    try:
        files = s2_colour.build_pack(pack, cache, emit=emit, cancel=cancel)
    except InterruptedError:
        raise
    except Exception as exc:       # the network, the server, a raster library that is not there
        emit(f'real ground colour not built ({type(exc).__name__}: {exc}); the pack keeps its drawn colours')
        return
    if not files:
        return
    with zipfile.ZipFile(pack, 'a', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        s2_colour.write_archive(archive, files)
    emit(f'real ground colour: {len(files)} maps, {sum(map(len, files.values())) / 1e6:.0f} MB ({s2_colour.CREDIT})')


class EmptySelection(ValueError):
    """The source has no drivable coverage in this part of the requested area."""


def section_region(source, dem, work, core, region_id, outline=None, emit=print):
    """One region answering landings in core (a section's lon/lat box), however many tiles it
    holds; outline (lon/lat shape) limits the cells it exports."""
    window = [core[0]-PAD[0], core[1]-PAD[1], core[2]+PAD[0], core[3]+PAD[1]]
    try:
        directory, _ = sources.prepare(source, Path(work) / 'fast-index', dem, emit=emit, box=window)
    except ValueError as exc:
        if str(exc).startswith('no_osm:'):
            raise EmptySelection(str(exc)) from exc
        raise
    region = {'dir': directory, 'core': list(core), 'id': region_id}
    if outline is not None:
        region['shape'] = outline
    return region


def grid_regions(source, dem, work, step=None, emit=print, cancel=None, jobs=None):
    """Cover a whole OSM package: one source index per grid box of step degrees, with its own
    frame at the box centre, so the car stays within ~80 km of its origin. A package small
    enough to index whole stays one region."""
    if _stopped(cancel):
        raise InterruptedError('build stopped')
    name, cores, index = grid_plan(source, step)
    if cores is None:
        directory, _ = sources.prepare(source, Path(work) / 'fast-index', dem, emit=emit)
        return [{'dir': directory, 'core': index['package_box'], 'id': name}]
    # Each region's road profile is one single-threaded solve (Ukraine: 101 regions, ~1.5 h in a
    # row at a third of the CPU), so regions are indexed side by side; finished ones are cached.
    workers = jobs or index_jobs(len(cores))
    found = {}
    if workers > 1 and len(cores) > 1:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        order = _heavy_first(cores, index)
        with ProcessPoolExecutor(workers, initializer=_index_worker, initargs=(workers,)) as pool:
            futures = {pool.submit(_index_box, source, work, dem, cores[n]): n for n in order}
            for done, future in enumerate(as_completed(futures), 1):
                if _stopped(cancel):
                    for other in futures:
                        other.cancel()
                    raise InterruptedError('build stopped')
                n = futures[future]
                found[n], skipped = future.result()
                emit(f'index {done}/{len(cores)}: {cores[n]}' + (f' skipped: {skipped}' if skipped else ''))
    else:
        for n, core in enumerate(cores):
            if _stopped(cancel):
                raise InterruptedError('build stopped')
            emit(f'index {n+1}/{len(cores)}: {core}')
            found[n], skipped = _index_box(source, work, dem, core, emit)
            if skipped:
                emit(f'skip {core}: {skipped}')
    regions = []
    for n, core in enumerate(cores):
        if found.get(n) is None:
            continue
        regions.append({'dir': found[n], 'core': core, 'id': grid_id(core)})
    return regions


def grid_plan(source, step=None):
    """(name, cores, tile index) of an OSM package: its grid boxes of step degrees that hold
    ways, in grid order, or cores None for a package small enough to index whole."""
    step = step or GRID_STEP
    index = json.loads((Path(source) / 'index.json').read_bytes())
    name = re.sub(r'[^a-z0-9-]+', '-', Path(source).name.lower()).strip('-')
    if len(index['tiles']) <= sources.WINDOW_TILES:
        return name, None, index
    dx, dy = step
    boxes = set()
    for entry in index['tiles'].values():
        c = entry['cell']
        if not entry.get('ways'):
            continue
        for bx in range(math.floor((c[0]+1e-9)/dx), math.floor((c[2]-1e-9)/dx) + 1):
            for by in range(math.floor((c[1]+1e-9)/dy), math.floor((c[3]-1e-9)/dy) + 1):
                boxes.add((bx, by))
    return name, [[round(bx*dx, 6), round(by*dy, 6), round((bx+1)*dx, 6), round((by+1)*dy, 6)]
                  for bx, by in sorted(boxes)], index


def grid_id(core):
    lon, lat = core[0], core[1]
    return f"{'e' if lon >= 0 else 'w'}{abs(round(lon*10)):04d}-{'n' if lat >= 0 else 's'}{abs(round(lat*10)):03d}"


def _heavy_first(cores, index):
    """Positions of cores, the heaviest region first (Kyiv's took 7 min: started last, it alone
    kept the other workers idle). Weight: the ways of the tiles under the region's window."""
    def weight(core):
        w, s, e, n = core[0]-PAD[0], core[1]-PAD[1], core[2]+PAD[0], core[3]+PAD[1]
        return sum(t.get('ways', 0) for t in index['tiles'].values()
                   if t['cell'][0] < e and t['cell'][2] > w and t['cell'][1] < n and t['cell'][3] > s)
    return sorted(range(len(cores)), key=lambda n: -weight(cores[n]))


class _Shared:
    """One scheduler over the index pool and the export pool: at most `slots` tasks in the two
    together, index tasks first up to the index pool's size, export blocks in the rest, each
    queue in the order it was given. The export of a region starts as soon as its index is
    there, on the cores the index leaves (Ukraine 1.12: the index held 8 of 16 cores for 53 min
    and the export waited for all of it). submit(fn, *args) is the export's, as an executor's."""

    def __init__(self, export_pool, slots, index_pool=None, index_slots=0, export_slots=None, export_most=None):
        import collections
        import threading
        self.pools = {'export': export_pool, 'index': index_pool}
        # export_slots: the export's share while the index runs (sized to the memory free at the
        # start); export_most: the export pool's processes, which it may use all of once the index
        # is done and its processes are gone (Ukraine 5.12: 6 of 16 cores for the hour after an
        # index of 11 min, 17 GB free)
        self.caps = {'export': export_slots or slots, 'index': index_slots}
        self.export_most = export_most or self.caps['export']
        self.slots = slots
        self.queues = {'export': collections.deque(), 'index': collections.deque()}
        self.running = {'export': 0, 'index': 0}
        self.lock = threading.Lock()
        self.closed = False

    def submit(self, fn, *args, kind='export'):
        from concurrent.futures import Future
        future = Future()
        with self.lock:
            if self.closed:
                raise RuntimeError('the build pools are shut down')
            self.queues[kind].append((future, fn, args))
        self._pump()
        return future

    def _next(self):
        for kind in ('index', 'export'):
            while (self.queues[kind] and self.running[kind] < self.caps[kind]
                   and self.running['export'] + self.running['index'] < self.slots):
                future, fn, args = self.queues[kind].popleft()
                if future.set_running_or_notify_cancel():
                    self.running[kind] += 1
                    return kind, future, fn, args
        return None

    def _pump(self):
        import functools
        while True:
            with self.lock:
                item = None if self.closed else self._next()
            if item is None:
                return
            kind, future, fn, args = item
            try:
                real = self.pools[kind].submit(fn, *args)
            except BaseException as exc:      # noqa: BLE001 - handed to the future
                with self.lock:
                    self.running[kind] -= 1
                future.set_exception(exc)
                continue
            real.add_done_callback(functools.partial(self._done, future, kind))

    def _done(self, future, kind, real):
        with self.lock:
            self.running[kind] -= 1
            last = kind == 'index' and not self.running['index'] and not self.queues['index']
        if last:
            # the index's last region: its pool goes now, not when the export asks for the
            # last region (the stream hands them over one by one, an hour later)
            self.end_index()
        if real.cancelled():
            from concurrent.futures import CancelledError
            future.set_exception(CancelledError())
        elif real.exception() is not None:
            future.set_exception(real.exception())
        else:
            future.set_result(real.result())
        self._pump()

    def end_index(self):
        """The index is complete: its pool's processes go (their memory is the export's), and
        the export takes the cores the memory free now allows (an export worker peaks near 0.7 GB
        with its serve process)."""
        with self.lock:
            pool, self.pools['index'] = self.pools['index'], None
        if pool is None:
            return
        pool.shutdown(wait=False)
        import sysmem
        with self.lock:
            self.caps['export'] = max(self.caps['export'], min(self.export_most, sysmem.jobs(0.9)))
        self._pump()

    def terminate(self):
        for pool in self.pools.values():
            for process in list((getattr(pool, '_processes', None) or {}).values()):
                process.terminate()

    def shutdown(self, wait=True, cancel_futures=False):
        with self.lock:
            self.closed = True
            queued = [item[0] for queue in self.queues.values() for item in queue]
            for queue in self.queues.values():
                queue.clear()
        for future in queued:
            future.cancel()
        for pool in self.pools.values():
            if pool is not None:
                pool.shutdown(wait=wait, cancel_futures=cancel_futures)


class RegionStream:
    """The grid regions of an OSM package for build_country, each handed over as soon as its
    index is ready (in the order they finish; the pack keeps grid order). Iterating yields a
    region, or None once while the next one is still being indexed, so the export writes the
    region it has begun meanwhile. len() and ids are the planned regions."""

    def __init__(self, source, dem, work, emit=print, cancel=None, step=None):
        self.source, self.dem, self.work, self.emit, self.cancel = str(source), dem, work, emit, cancel
        self.name, self.cores, self.index = grid_plan(source, step)
        self.ids = [self.name] if self.cores is None else [grid_id(core) for core in self.cores]
        self.order = {rid: n for n, rid in enumerate(self.ids)}
        self.shared = None
        self.found = []

    def __len__(self):
        return len(self.ids)

    def index_pool(self):
        """(pool, workers) for the index, or (None, 0) for a package indexed whole."""
        if self.cores is None:
            return None, 0
        from concurrent.futures import ProcessPoolExecutor
        workers = index_jobs(len(self.cores))
        return ProcessPoolExecutor(workers, initializer=_index_worker, initargs=(workers,)), workers

    def __iter__(self):
        from concurrent.futures import FIRST_COMPLETED, wait
        if self.cores is None:
            directory, _ = sources.prepare(self.source, Path(self.work) / 'fast-index', self.dem, emit=self.emit)
            region = {'dir': directory, 'core': self.index['package_box'], 'id': self.name}
            self.found.append(region)
            yield region
            return
        import functools
        import threading
        shared = self.shared
        futures = {shared.submit(_index_box, self.source, self.work, self.dem, self.cores[n], kind='index'): n
                   for n in _heavy_first(self.cores, self.index)}
        # progress as each index finishes, not as the export takes its region (that lags the
        # index by up to the whole export, and the build's stage stayed 'Region index' meanwhile)
        count, lock = [0], threading.Lock()

        def finished(n, future):
            if future.cancelled() or future.exception() is not None:
                return
            with lock:
                count[0] += 1
                k = count[0]
            skipped = future.result()[1]
            self.emit(f'index {k}/{len(self.cores)}: {self.cores[n]}' + (f' skipped: {skipped}' if skipped else ''))
            if k == len(self.cores):
                self.emit('region index complete')
        for future, n in futures.items():
            future.add_done_callback(functools.partial(finished, n))
        pending = set(futures)
        try:
            while pending:
                ready, pending = wait(pending, timeout=.5, return_when=FIRST_COMPLETED)
                if _stopped(self.cancel):
                    raise InterruptedError('build stopped')
                if not ready:
                    yield None
                    continue
                for future in sorted(ready, key=lambda f: futures[f]):
                    n = futures[future]
                    directory, _ = future.result()
                    if directory is not None:
                        region = {'dir': directory, 'core': self.cores[n], 'id': self.ids[n]}
                        self.found.append(region)
                        yield region
        finally:
            for future in pending:
                future.cancel()
            shared.end_index()


def index_jobs(count):
    """Regions indexed at once: half the cores (a region's road profile is one thread; its tiles
    parse on two more for a few seconds), and 2 GB of free memory each (Ukraine: up to 1.4)."""
    import sysmem
    return min(count, sysmem.jobs(2, max(1, (os.cpu_count() or 2) // 2)))


def _index_worker(workers):
    sources.PARSE_WORKERS = max(2, min(6, (os.cpu_count() or 2) // workers))


def _index_box(source, work, dem, core, emit=None):
    """(index directory, None) of one grid region, or (None, why) when it has nothing to index."""
    window = [core[0]-PAD[0], core[1]-PAD[1], core[2]+PAD[0], core[3]+PAD[1]]
    try:
        directory, _ = sources.prepare(source, Path(work) / 'fast-index', dem,
                                       emit=emit or (lambda _: None), box=window)
    except ValueError as exc:
        return None, str(exc)
    return directory, None


def _region_record(region):
    """The index job's JSON. A section outline is GeoJSON; a grid region has none."""
    record = {'dir': str(region['dir']), 'core': region.get('core'), 'id': region.get('id')}
    if region.get('shapeHalo'):
        record['shapeHalo'] = True
    outline = region.get('shape')
    if outline is not None:
        record['shape'] = shapely.geometry.mapping(outline)
    return record


def _revive_region(region):
    """Turn a section outline written by the index job back into a geometry."""
    outline = region.get('shape') if isinstance(region, dict) else None
    if not isinstance(outline, dict):
        return region
    revived = dict(region)
    revived['shape'] = shapely.geometry.shape(outline)
    return revived


def run_job(path):
    """One GUI build step. The caller is python.exe started by country_fetch.run_step."""
    job = json.loads(Path(path).read_text(encoding='utf-8'))
    command = job['command']
    destination = Path(job['result'])
    destination.unlink(missing_ok=True)
    if command == 'index':
        spec = job.get('section')
        if spec:
            import sections
            regions = [section_region(job['sources'], job['dem'], job['work'], spec['box'], spec['id'],
                                      sections.shape(spec))]
            if spec.get('margin') == 0:
                regions[0]['shapeHalo'] = True
        else:
            regions = grid_regions(job['sources'], job['dem'], job['work'])
        destination.write_text(json.dumps([_region_record(region) for region in regions]), encoding='utf-8')
        return
    if command in ('export', 'pack'):
        import fast_style
        previous_pois = fast_style.POIS
        previous_env = os.environ.get('EARTHNG_POIS')
        try:
            if job.get('rich_data'):
                # Spawned export workers import fast_style afresh and inherit this environment.
                os.environ['EARTHNG_POIS'] = '1'
                fast_style.POIS = True
            if command == 'pack':
                # index and export in one job (RegionStream); the map and the photos come from
                # the caller's background work through the extras file, waited for at the end
                regions = RegionStream(job['sources'], job['dem'], job['work'])
                extras = _Extras(job.get('extras'))
                map_data, photo_index = (lambda: extras.get('map_data')), (lambda: extras.get('photo_index'))
            else:
                regions = [_revive_region(region) for region in job['regions']]
                map_data, photo_index = job.get('map_data'), job.get('photo_index')
            archive = build_country(
                job['id'], job['title'], job['version'], regions, job['out'],
                jobs=job.get('jobs') or 1, landing=job.get('landing'), look=job.get('look'),
                include=job.get('include'), map_data=map_data, section=job.get('section'),
                photo_index=photo_index, require_far=job.get('require_far', False),
                real_colour=job.get('real_colour', False),
                credits=job.get('credits') or (), experiments=job.get('experiments'))
        finally:
            fast_style.POIS = previous_pois
            if previous_env is None:
                os.environ.pop('EARTHNG_POIS', None)
            else:
                os.environ['EARTHNG_POIS'] = previous_env
        if command == 'pack':
            found = regions.found if isinstance(regions, RegionStream) else regions
            destination.write_text(json.dumps({'archive': str(archive),
                                               'regions': [_region_record(region) for region in found]}),
                                   encoding='utf-8')
        else:
            destination.write_text(str(archive), encoding='utf-8')
        return
    raise ValueError(f'unknown build job {command}')


class _Extras:
    """What a pack job waits for at its end: a JSON file {"map_data", "photo_index"} (or
    {"error"}) that the caller writes when its background work is done. No file named: none."""

    def __init__(self, path):
        self.path, self.value = (Path(path) if path else None), None

    def get(self, key):
        if self.path is None:
            return None
        while self.value is None:
            if self.path.is_file():
                try:
                    self.value = json.loads(self.path.read_text(encoding='utf-8'))
                except ValueError:
                    pass                        # being written
            if self.value is None:
                time.sleep(.5)
        if 'error' in self.value:
            raise RuntimeError(self.value['error'])
        return self.value.get(key)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--job', type=Path,
                        help='GUI step: index or export, as written by country_fetch.run_build_job')
    parser.add_argument('--id')
    parser.add_argument('--title')
    parser.add_argument('--version', default='0.2.0')
    parser.add_argument('--region', action='append', default=[], help='prepared source-index directory')
    parser.add_argument('--out')
    parser.add_argument('--bbox', type=float, nargs=4, metavar=('X0', 'Y0', 'X1', 'Y1'))
    parser.add_argument('--sources', help='OSM tile package: export all of it as a grid of regions')
    parser.add_argument('--dem', help='offline DEM cache for --sources')
    parser.add_argument('--work', help='authoring cache for --sources')
    parser.add_argument('--grid', type=float, nargs=2, default=GRID_STEP, metavar=('DLON', 'DLAT'))
    parser.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument('--landing', type=float, nargs=2, metavar=('LAT', 'LON'),
                        help='where the country button lands (inside the export)')
    parser.add_argument('--landcover', action='append', default=[], metavar='GEOTIFF',
                        help='local ESA WorldCover 2021 v200 Map GeoTIFF; repeat for adjacent tiles (optional)')
    parser.add_argument('--tree-line', type=float, help='regional forest limit in metres above sea level')
    parser.add_argument('--conifer-start', type=float, help='altitude at which untagged forest begins mixing conifers')
    parser.add_argument('--real-colour', action='store_true',
                        help="the land's real colour from Sentinel-2 (ESA WorldCover 2021 composite, CC BY 4.0; needs the network)")
    args = parser.parse_args()
    if args.job:
        try:
            run_job(args.job)
        except EmptySelection as exc:
            parser.exit(3, str(exc) + '\n')
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        return
    if not args.id or not args.title or not args.out:
        parser.error('the following arguments are required: --id, --title, --out')
    try:
        regions = list(args.region)
        if args.sources:
            if args.dem is None or args.work is None:
                parser.error('--sources requires --dem and --work')
            regions += grid_regions(args.sources, args.dem, args.work, args.grid)
        vegetation = {k: v for k, v in (('treeLine', args.tree_line), ('coniferStart', args.conifer_start)) if v is not None}
        result = build_country(args.id, args.title, args.version, regions, args.out, args.bbox,
                               jobs=args.jobs, landing=args.landing, landcover=args.landcover, vegetation=vegetation,
                               real_colour=args.real_colour)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(result)


if __name__ == '__main__':
    main()
