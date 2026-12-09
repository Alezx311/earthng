"""The unpacked mod of a development profile: the repository's Lua and UI, read live by the game.

mods/unpacked/earthng_dev holds a copy of mod/lua and mod/ui and the developer's own extension
(earthng/dev/mod). The game serves a file of an unpacked mod over the planet ZIP's copy of the
same path and reads it from the disk every time (research/devloop, 30.11), so a changed file is
what the next require, the next reload or the next start of the game runs: the planet ZIP is
built again only when its art or its level files change.
"""
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NAME = 'earthng_dev'
# (source folder, where it lies in the unpacked mod)
SOURCES = ((ROOT / 'mod/lua', 'lua'), (ROOT / 'mod/ui', 'ui'), (ROOT / 'mod/settings', 'settings'), (HERE / 'mod', ''))


def folder(user):
    return Path(user) / 'current/mods/unpacked' / NAME


def art_folder():
    """(the shared art build the planet ZIP is packed from, where it lies in the game's files)."""
    import sys
    sys.path.insert(0, str(HERE.parent))
    import fast_art
    return ROOT / 'data/art-distributable' / fast_art.VERSION, f'e2r_stream/fast-art/{fast_art.VERSION}'


def wanted(planet=None):
    """{path in the unpacked mod: source file}.

    planet: the session's planet ZIP. The art files written after it was built go in too (a sheet
    made again by its art script): the game then reads them over the ZIP's, and e2rdev.art has
    the materials that use them reload. The half gigabyte the planet already holds is not copied.
    """
    out = {}
    for source, prefix in SOURCES:
        for path in source.rglob('*'):
            if path.is_file():
                rel = path.relative_to(source).as_posix()
                out[f'{prefix}/{rel}' if prefix else rel] = path
    if planet and Path(planet).is_file():
        built = Path(planet).stat().st_mtime_ns
        source, prefix = art_folder()
        if source.is_dir():
            for path in source.rglob('*'):
                if path.is_file() and path.suffix in ('.dds', '.json') and path.stat().st_mtime_ns > built:
                    out[f'{prefix}/{path.relative_to(source).as_posix()}'] = path
    return out


def sync(user, planet=None):
    """Bring the unpacked mod up to the repository. Returns the paths written and removed."""
    target = folder(user)
    files = wanted(planet)
    changed, removed = [], []
    for rel, source in files.items():
        dest = target / rel
        stat = source.stat()
        if dest.exists():
            have = dest.stat()
            if have.st_size == stat.st_size and have.st_mtime_ns == stat.st_mtime_ns:
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + '.part')
        shutil.copy2(source, partial)   # (copy2: the time of the source, which the check above reads)
        partial.replace(dest)
        changed.append(rel)
    if target.exists():
        for path in sorted(target.rglob('*'), reverse=True):
            if path.is_file() and path.relative_to(target).as_posix() not in files:
                path.unlink()
                removed.append(path.relative_to(target).as_posix())
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
    return changed, removed


def module_of(rel):
    """The e2r module a path of the unpacked mod is, or None."""
    prefix = 'lua/ge/extensions/e2r/'
    if rel.startswith(prefix) and rel.endswith('.lua') and '/' not in rel[len(prefix):]:
        return rel[len(prefix):-4]
    return None
