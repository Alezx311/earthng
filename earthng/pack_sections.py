"""A country pack cut into sections: one zip a region, each a pack on its own.

The game refuses a country manifest when one of the regions it lists is not mounted, so a part of
earthng_<country>.zip is not a pack. A section is (countries.lua `sectionsOf`): one region with
sections/<id>/section.json, its own map and photos, and the game joins every mounted section of a
country into that country. So a region published as a section can be downloaded alone, dropped
into mods and driven, and any number of them make the country.

For each region of the pack this writes earthng_<country>_r-<region>.zip:

    sections/r-<region>/section.json, CREDITS.txt   the country's fields and this one region
    sections/r-<region>/map/                        the world map cut to the region (build_map.subset)
    sections/r-<region>/photos/                     the photo sheets that touch the region
    sections/r-<region>/guide.json                  the field-guide articles inside the region, if any
    regions/r-<region>/                             manifest and blocks, the blocks byte for byte
    far/r-<region>.*, routing/r-<region>.bin        byte for byte

The section's id is the region's with r- in front. A whole-country pack and a section of the same
region can then lie in mods together: with the same id the game would refuse the country
("duplicate region id"), with its own id the section simply answers first.

Cells, far maps and graphs are copied as they lie in the pack, not inflated and packed again, and
every entry keeps the pack's fixed date: the same pack gives the same bytes, so a region that did
not change keeps its hash between two publications.

python earthng/pack_sections.py PACK.zip OUT [--only REGION ...]
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

PREFIX = 'r-'
DATE = (2020, 1, 1, 0, 0, 0)      # build_country's own: stable member dates, stable archives
LIMIT = 0xFFFFFFFF
STORED_AS_IS = ('.png', '.dds')   # already packed: deflate gains nothing
COUNTRY = re.compile(r'earthng/countries/([a-z0-9-]+)/manifest\.json\Z')


class Writer:
    """A zip written entry by entry, where an entry may be bytes already compressed elsewhere.
    zipfile cannot take those without inflating them. No zip64: a section is far below 4 GB."""

    def __init__(self, path):
        self.file = open(path, 'wb')
        self.entries = []
        self.names = set()

    def raw(self, name, data, method, crc, size, date=DATE):
        """An entry whose `data` is already in its stored form (`method` 0 or 8)."""
        if name in self.names:
            raise ValueError(f'{name} twice')
        offset = self.file.tell()
        encoded = name.encode('utf-8')
        flags = 0 if encoded.isascii() else 0x800
        stamp = ((date[3] << 11) | (date[4] << 5) | (date[5] // 2),
                 ((date[0] - 1980) << 9) | (date[1] << 5) | date[2])
        if max(offset, len(data), size) > LIMIT:
            raise ValueError(f'{name}: past 4 GB, a section must stay below it')
        self.file.write(struct.pack('<4sHHHHHIIIHH', b'PK\x03\x04', 20, flags, method, *stamp, crc,
                                    len(data), size, len(encoded), 0))
        self.file.write(encoded)
        self.file.write(data)
        self.entries.append((encoded, flags, method, stamp, crc, len(data), size, offset))
        self.names.add(name)

    def add(self, name, data, date=DATE):
        """An entry from plain bytes: deflated, or stored when its kind is already packed."""
        crc = zlib.crc32(data)
        if name.endswith(STORED_AS_IS):
            return self.raw(name, data, 0, crc, len(data), date)
        packer = zlib.compressobj(6, zlib.DEFLATED, -15)
        self.raw(name, packer.compress(data) + packer.flush(), 8, crc, len(data), date)

    def close(self):
        start = self.file.tell()
        if len(self.entries) >= 0xFFFF:
            raise ValueError('too many entries for a plain zip')
        for encoded, flags, method, stamp, crc, packed, size, offset in self.entries:
            self.file.write(struct.pack('<4sHHHHHHIIIHHHHHII', b'PK\x01\x02', 20, 20, flags, method, *stamp,
                                        crc, packed, size, len(encoded), 0, 0, 0, 0, 0, offset))
            self.file.write(encoded)
        end = self.file.tell()
        if end > LIMIT:
            raise ValueError('past 4 GB, a section must stay below it')
        self.file.write(struct.pack('<4sHHHHIIH', b'PK\x05\x06', 0, 0, len(self.entries), len(self.entries),
                                    end - start, start, 0))
        self.file.close()

    def abort(self):
        self.file.close()


def stored(pack, info):
    """The bytes of an entry as they lie in the zip, still compressed."""
    handle = pack.fp
    handle.seek(info.header_offset)
    head = handle.read(30)
    if head[:4] != b'PK\x03\x04':
        raise ValueError(f'{info.filename}: no local header where the directory says')
    name, extra = struct.unpack('<HH', head[26:30])
    handle.seek(info.header_offset + 30 + name + extra)
    data = handle.read(info.compress_size)
    if len(data) != info.compress_size or info.flag_bits & 1:
        raise ValueError(f'{info.filename}: cut short or encrypted')
    return data


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'), sort_keys=True).encode('utf-8')


def inside(point, coverage):
    """Does the point ({'lat', 'lon'}) lie in one of the coverage boxes [west, south, east, north]?"""
    lat, lon = point.get('lat'), point.get('lon')
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    return any(w <= lon <= e and s <= lat <= n for w, s, e, n in coverage)


def bounds(coverage):
    return [min(b[0] for b in coverage), min(b[1] for b in coverage),
            max(b[2] for b in coverage), max(b[3] for b in coverage)]


def mercator(box):
    """(west, south, east, north) in degrees as the photo index keeps boxes: 0..1, y down."""
    def y(lat):
        lat = math.radians(max(-85.0511, min(85.0511, lat)))
        return (1 - math.log(math.tan(lat) + 1 / math.cos(lat)) / math.pi) / 2
    return [(box[0] + 180) / 360, y(box[3]), (box[2] + 180) / 360, y(box[1])]


def sheets_for(sheets, box):
    """The photo sheets that touch a region. A coarse sheet covers many regions and goes with each:
    a section must show its place on the world map with no other section mounted."""
    w, n, e, s = mercator(box)
    return [sheet for sheet in sheets
            if sheet['box'][0] < e and sheet['box'][2] > w and sheet['box'][1] < s and sheet['box'][3] > n]


def title_of(country_title, places, box):
    """A name a player knows the region by: its largest settlement, else its middle."""
    w, s, e, n = box
    inside = [p for p in places if s <= p[0] <= n and w <= p[1] <= e]
    if inside:
        # zoom is the settlement's class (a city shows first), then a capital, then people
        best = min(inside, key=lambda p: (p[2], -p[5], -p[6], p[3]))
        return f'{country_title}: {best[3]}'
    return f'{country_title} ({(s + n) / 2:.3f}, {(w + e) / 2:.3f})'


def credits_text(title, credits):
    lines = [f'EarthNG map pack: {title}', '', 'Built from:']
    for c in credits:
        lines.append('- ' + ', '.join(v for v in (c['source'], c.get('data'), c.get('license')) if v))
        lines.append('  ' + c['url'])
    return ('\n'.join(lines) + '\n').encode('utf-8')


def renamed(text, root, old, new):
    """A path of the region under its section id."""
    for folder in ('regions', 'far', 'routing'):
        head = f'{root}{folder}/{old}'
        if text.startswith(head) or text.startswith('/' + head):
            cut = text.index(head) + len(head)
            return text[:cut - len(old)] + new + text[cut:]
    return text


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


COMMUNITY = re.compile(r'e-[0-9a-f]{10}\Z')   # the id of a players' article (earthng.com/encyclopedia/)


def cut(pack, out, only=None, emit=print, guide=None):
    """Write a section zip for every region of the country pack `pack` into `out`.

    Returns {'country', 'title', 'version', 'sections': [...], 'left': [...]}: a section is its id,
    region, title, file, size, sha256, bounds and coverage; `left` names what the pack holds and no
    section took, so that nothing drops out unseen."""
    import build_map
    pack, out = Path(pack), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pack) as archive, tempfile.TemporaryDirectory(prefix='earthng-sections-') as work:
        work = Path(work)
        infos = {info.filename: info for info in archive.infolist() if not info.is_dir()}
        found = [m for m in map(COUNTRY.match, infos) if m]
        if len(found) != 1:
            raise ValueError(f'{pack.name}: a country pack has one manifest.json, this has {len(found)} '
                             '(a section pack is already cut)')
        country = found[0].group(1)
        root = f'earthng/countries/{country}/'
        manifest = json.loads(archive.read(root + 'manifest.json'))
        regions = manifest.get('regions') or []
        if not regions:
            raise ValueError(f'{pack.name}: the manifest lists no regions')
        used = {root + 'manifest.json', root + 'CREDITS.txt'}

        map_dir, places = None, []
        if root + 'map/index.json' in infos:
            map_dir = work / 'map'
            map_dir.mkdir()
            for name in infos:
                if name.startswith(root + 'map/') and '/' not in name[len(root) + 4:]:
                    (map_dir / name[len(root) + 4:]).write_bytes(archive.read(name))
                    used.add(name)
            places = json.loads((map_dir / 'places.json').read_text(encoding='utf8'))
        sheets = []
        if root + 'photos/index.json' in infos:
            sheets = json.loads(archive.read(root + 'photos/index.json'))
            used.add(root + 'photos/index.json')
            used.update(root + 'photos/' + sheet['file'] for sheet in sheets)
        venues = None
        if root + 'venues.json' in infos:
            venues = json.loads(archive.read(root + 'venues.json'))
            used.add(root + 'venues.json')
        # the field guide (planetMap.lua reads guide.json in a section's root too): each article goes
        # to the sections whose coverage holds it, so a new article changes only those sections
        own = []
        if root + 'guide.json' in infos:
            own = json.loads(archive.read(root + 'guide.json'))
            used.add(root + 'guide.json')
        if guide is not None:
            # players' articles of this week (encyclopedia_week.py) take the place of those the pack had
            own = [a for a in own if not (isinstance(a, dict) and COMMUNITY.match(str(a.get('id', ''))))] + list(guide)
        guide = own

        sections = []
        for n, region in enumerate(regions):
            rid = region['id']
            parts = [name for name in infos
                     if name.startswith(f'{root}regions/{rid}/') or name == f'{root}routing/{rid}.bin'
                     or re.match(re.escape(f'{root}far/{rid}') + r'[._]', name)]
            used.update(parts)
            if only and rid not in only:
                continue
            sid = PREFIX + rid
            box = bounds(region['coverage'])
            title = title_of(manifest['title'], places, box)
            target = out / f'earthng_{country}_{sid}.zip'
            temporary = target.with_suffix('.zip.part')
            writer = Writer(temporary)
            try:
                folder = f'{root}sections/{sid}'
                entry = dict(region, id=sid, title=title, manifest=renamed(region['manifest'], root, rid, sid))
                section = {k: v for k, v in manifest.items() if k not in ('regions', 'venues')}
                section.update(kind='earthng-section', country=country, id=sid, sectionTitle=title,
                               region=entry, coverage=region['coverage'])
                local = None
                if venues is not None:
                    local = [v for v in venues if any(w <= v['lon'] <= e and s <= v['lat'] <= nn
                                                      for w, s, e, nn in region['coverage'])]
                    if local:
                        section['venues'] = len(local)
                writer.add(f'{folder}/section.json', encode(section))
                writer.add(f'{folder}/CREDITS.txt', credits_text(f'{manifest["title"]} - {title}',
                                                                manifest.get('credits') or []))
                if local:
                    writer.add(f'{folder}/venues.json', encode(local))
                articles = [a for a in guide or [] if isinstance(a, dict) and inside(a, region['coverage'])]
                if articles:
                    writer.add(f'{folder}/guide.json', encode(articles))
                if map_dir is not None:
                    selected = build_map.subset(map_dir, work / f'map-{n}', region['coverage'])
                    for path in sorted(selected.iterdir()):
                        if path.suffix in ('.json', '.png', '.tsv'):
                            writer.add(f'{folder}/map/{path.name}', path.read_bytes())
                    shutil.rmtree(selected)
                mine = sheets_for(sheets, box)
                if mine:
                    writer.add(f'{folder}/photos/index.json', json.dumps(mine, separators=(',', ':')).encode('utf-8'))
                    for sheet in mine:
                        info = infos[f'{root}photos/{sheet["file"]}']
                        writer.raw(f'{folder}/photos/{sheet["file"]}', stored(archive, info), info.compress_type,
                                   info.CRC, info.file_size, info.date_time)
                for name in sorted(parts):
                    info = infos[name]
                    new = renamed(name, root, rid, sid)
                    if name == f'{root}regions/{rid}/manifest.json':
                        own = json.loads(archive.read(name))
                        own['id'] = sid
                        for block in (own.get('blocks') or {}).values():
                            if isinstance(block, dict) and isinstance(block.get('path'), str):
                                block['path'] = renamed(block['path'], root, rid, sid)
                        writer.add(new, encode(own), info.date_time)
                    else:
                        writer.raw(new, stored(archive, info), info.compress_type, info.CRC, info.file_size,
                                   info.date_time)
                writer.close()
            except BaseException:
                writer.abort()
                temporary.unlink(missing_ok=True)
                raise
            temporary.replace(target)
            sections.append({'id': sid, 'region': rid, 'title': title, 'file': target.name,
                             'size': target.stat().st_size, 'sha256': sha256(target), 'bounds': box,
                             'coverage': region['coverage']})
            emit(f'{n + 1}/{len(regions)} {target.name} {sections[-1]["size"] / 1e6:.1f} MB {title}')
        return {'country': country, 'title': manifest['title'], 'version': manifest.get('version'),
                'sections': sections, 'left': sorted(set(infos) - used)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('pack', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--only', nargs='*', help='region ids to cut (all when absent)')
    args = parser.parse_args(argv)
    result = cut(args.pack, args.out, set(args.only) if args.only else None)
    (args.out / f'{result["country"]}.sections.json').write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                                                encoding='utf-8')
    if result['left']:
        print(f'{len(result["left"])} entries of the pack went into no section:', file=sys.stderr)
        for name in result['left'][:20]:
            print('  ' + name, file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
