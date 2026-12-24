"""The Kyiv street pavilions as the game loads them: compiled shapes and textures for the planet's ZIP.

    python earthng/kyiv3d_cook.py [--check]        # cook them and say what came out

The models of mod/art/shapes/earthng/kyiv3d are kept in Git as Collada files of 8-18 MB (53-78
thousand triangles) with PNG maps. The game compiles such a file the first time an object asks for
it, inside the call that makes the object: 0.6-1.9 s in one frame, while the car drives up to the
kiosks of Pryluzhna Street (24.12.2026). It also turned each PNG into a DDS then, and every
copy of a pavilion brought all its drawn triangles into the static collision.

So the planet carries what the game would have made of them (build_mod.py):

  <name>.cdae    the same vertices, triangles and level of detail (cdae.py), and a mesh to drive
                 into: the outside of the drawn one welded on a CELL grid, 'Collision-1' /
                 'Colmesh-1' as in the game's own shapes (collisionType 'Collision Mesh')
  *.dds          the maps in the formats the game's own cooker picks: BC7 colours, BC4 greys,
                 BC5 normals

The Collada and the PNG files stay out of the ZIP. A result is kept in data/kyiv3d by the hash of
its source and of this code: the first build after a change takes about a minute, the others none.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cdae  # noqa: E402
import fast_dds  # noqa: E402

FOLDER = 'art/shapes/earthng/kyiv3d'
SOURCE = HERE.parent / 'mod' / FOLDER
CACHE = HERE.parent / 'data' / 'kyiv3d'
VERSION = '1'                # change whenever a cooked file changes
CELL, CELLS = .2, 9          # m: what a car meets of a pavilion is its drawn mesh welded on this grid;
                             # a small thing's grid is finer, CELLS to its shortest side (a flower
                             # rack 70 cm deep lost its legs and shelves on 20 cm)
DETAIL = 100                 # px, the only level of detail of the sources (node <name>_a100)


def collada(path):
    """(positions, normals, uvs as the engine reads them, faces, material) of one of our DAE files."""
    text = Path(path).read_text(encoding='utf8')
    if text.count('<geometry ') != 1 or text.count('<triangles ') != 1:
        raise ValueError(f'{path}: one geometry of one material expected (fal_mesh.collada)')

    def array(name, width):
        body = re.search(rf'id="g0-{name}-array"[^>]*>([^<]*)<', text).group(1)
        return np.array(body.split(), np.float32).reshape(-1, width)

    material = re.search(r'<triangles material="([^"]+)"', text).group(1)
    index = np.array(re.search(r'<p>([^<]*)</p>', text).group(1).split(), np.int64).reshape(-1, 3)
    if (index != index[:, :1]).any():
        raise ValueError(f'{path}: a corner takes its position, normal and uv from one index')
    uv = array('uv', 2)
    uv[:, 1] = 1 - uv[:, 1]
    return array('pos', 3), array('nrm', 3), uv, index[:, 0].reshape(-1, 3), material


def tangents(P, N, T, F):
    """(tangent, hand) of every vertex along its map's u, the triangles round it summed."""
    p, t = P[F].astype(np.float64), T[F].astype(np.float64)
    e1, e2, d1, d2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.divide(1., det, out=np.zeros_like(det), where=np.abs(det) > 1e-14)[:, None]
    along, down = (e1 * d2[:, 1:] - e2 * d1[:, 1:]) * r, (e2 * d1[:, :1] - e1 * d2[:, :1]) * r
    sums = []
    for part in (along, down):
        total = np.zeros_like(P, np.float64)
        for corner in range(3):
            np.add.at(total, F[:, corner], part)
        sums.append(total)
    S, D = sums
    S -= N * (S * N).sum(1, keepdims=True)
    size = np.linalg.norm(S, axis=1, keepdims=True)
    other = np.cross(N, np.where(np.abs(N[:, :1]) < .9, [[1., 0, 0]], [[0, 1., 0]]))
    other /= np.maximum(np.linalg.norm(other, axis=1, keepdims=True), 1e-9)
    S = np.where(size > 1e-9, S / np.maximum(size, 1e-9), other)
    hand = np.where((np.cross(N, S) * D).sum(1) < 0, -1., 1.)
    return np.concatenate([S, hand[:, None]], 1).astype(np.float32)


def outside(P, F, cell):
    """Which faces the air round the model touches: the shelves and the loaves behind a shop's
    window are drawn, and no car meets them. By a grid of `cell`: the cells a face lies in are
    full, the empty ones are filled from the border inwards, and a face counts when one of its
    cells has such a neighbour."""
    a, b, c = (P[F[:, k]].astype(np.float64) for k in range(3))
    size = np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - a, axis=1))
    size = np.maximum(size, np.linalg.norm(c - b, axis=1))
    steps = np.clip(np.ceil(size / (cell / 2)), 1, 200).astype(int)
    low = P.min(0) - 1.5 * cell
    full = np.zeros(np.ceil((P.max(0) - low) / cell + 1.5).astype(int), bool)
    spots = []                                           # (face, its cells)
    for n in np.unique(steps):
        which = np.flatnonzero(steps == n)
        u, v = np.meshgrid(np.arange(n + 1) / n, np.arange(n + 1) / n, indexing='ij')
        u, v = u[u + v <= 1 + 1e-9], v[u + v <= 1 + 1e-9]
        points = a[which, None] + (b - a)[which, None] * u[None, :, None] + (c - a)[which, None] * v[None, :, None]
        cells = np.floor((points - low) / cell).astype(int).reshape(-1, 3)
        full[tuple(cells.T)] = True
        spots.append((np.repeat(which, len(u)), cells))
    air = np.zeros_like(full)
    air[[0, -1]] = air[:, [0, -1]] = air[:, :, -1] = True
    air &= ~full
    while True:
        grown = _spread(air) & ~full
        if (grown == air).all():
            break
        air = grown
    near, keep = _spread(air), np.zeros(len(F), bool)
    for which, cells in spots:
        keep[which[near[tuple(cells.T)]]] = True
    return keep


def _spread(mask):
    """The cells of a mask and their six neighbours."""
    out = mask.copy()
    for axis in range(3):
        m, o = np.moveaxis(mask, axis, 0), np.moveaxis(out, axis, 0)
        o[1:] |= m[:-1]
        o[:-1] |= m[1:]
    return out


def collision(P, F, cell):
    """The mesh a car meets: the faces of the outside, every vertex moved to the mean of its grid
    cell's (a flat wall stays where it is), and the triangles that shrank to a line or came twice
    left out. (positions, faces)"""
    F = F[outside(P, F, cell)]
    index = np.floor((P[F.ravel()] - P.min(0)) / cell + 1e-6).astype(np.int64)
    _, index = np.unique(index, axis=0, return_inverse=True)
    index = index.ravel()
    n = index.max() + 1
    corners, count = P[F.ravel()].astype(np.float64), np.bincount(index, minlength=n)[:, None]
    points = np.stack([np.bincount(index, corners[:, k], n) for k in range(3)], 1) / count
    faces = index.reshape(-1, 3)
    a, b, c = faces.T
    faces = faces[(a != b) & (b != c) & (a != c)]
    turn = np.argmin(faces, 1)
    faces = np.stack([faces[np.arange(len(faces)), (turn + k) % 3] for k in range(3)], 1)
    faces = np.unique(faces, axis=0)
    edge = np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]])
    faces = faces[np.linalg.norm(edge, axis=1) > 1e-4]
    used, faces = np.unique(faces, return_inverse=True)
    return points[used].astype(np.float32), faces.reshape(-1, 3)


def pieces(P, F, most=cdae.MESH_VERTICES):
    """The faces in runs, each over at most `most` vertices (the engine's 16-bit indices)."""
    if len(P) <= most:
        return [F]
    out, rest = [], F[np.argsort(F.min(1), kind='stable')]
    while len(rest):
        new = np.zeros(rest.size, bool)
        _, first = np.unique(rest.ravel(), return_index=True)
        new[first] = True
        reach = np.cumsum(new.reshape(-1, 3).sum(1))
        take = int(np.searchsorted(reach, most, 'right'))
        out.append(rest[:take])
        rest = rest[take:]
    return out


def shape(name, source=SOURCE):
    """The compiled shape's bytes, and what is in it."""
    P, N, T, F, material = collada(source / name / f'{name}.dae')
    G = tangents(P, N, T, F)
    meshes = []
    for k, faces in enumerate(pieces(P, F)):
        used, index = np.unique(faces, return_inverse=True)
        index = index.reshape(-1, 3)[:, ::-1]                   # clockwise from the front, as the game turns them
        meshes.append({'name': f'{name}_a' if k == 0 else f'{name}_{k}_a',
                       'positions': P[used].ravel().tolist(), 'normals': N[used].ravel().tolist(),
                       'uvs': T[used].ravel().tolist(), 'tangents': G[used].ravel().tolist(),
                       'parts': [(material, index.ravel().tolist())]})
    points, faces = collision(P, F, min(CELL, float((P.max(0) - P.min(0)).min()) / CELLS))
    data = cdae.write(None, meshes, DETAIL, collision=(points.ravel().tolist(), faces[:, ::-1].ravel().tolist()))
    return data, {'vertices': len(P), 'triangles': len(F), 'meshes': len(meshes), 'collision': len(faces)}


def texture(path):
    """One PNG map as the game's cooker writes it: the format goes by the name's ending."""
    image = Image.open(path)
    kind = 'bc7' if '.color.' in path.name else 'bc5' if '.normal.' in path.name else 'bc4'
    return fast_dds.pack(image, kind)


def _digest(*paths):
    h = hashlib.sha256(VERSION.encode())
    for path in (Path(__file__), HERE / 'cdae.py', HERE / 'fast_dds.py', *paths):
        h.update(path.read_bytes().replace(b'\r\n', b'\n') if path.suffix == '.py' else path.read_bytes())
    return h.hexdigest()[:20]


def _one(job):
    """(name in the ZIP's folder, the cached file) of one source; cooked when it is not there yet."""
    source, name, cache = job
    end = '.cdae' if source.suffix == '.dae' else '.dds'
    kept = cache / f'{source.stem}-{_digest(source)}{end}'
    if not kept.is_file():
        data = shape(name, source.parent.parent)[0] if end == '.cdae' else texture(source)
        cache.mkdir(parents=True, exist_ok=True)
        temporary = kept.with_name(f'{kept.name}.{os.getpid()}.tmp')
        temporary.write_bytes(data)
        os.replace(temporary, kept)
    return f'{name}/{source.stem}{end}', kept


def files(source=SOURCE, cache=CACHE, workers=6):
    """What the planet carries of the pavilions, {path in the ZIP: bytes}: the cooked files, the
    materials with their maps' new names, and where the models came from."""
    source = Path(source)
    names = sorted(p.name for p in source.glob('*') if (p / f'{p.name}.dae').is_file())
    if not names:
        return {}
    jobs = [(f, name, Path(cache)) for name in names for f in sorted((source / name).iterdir()) if f.suffix in ('.dae', '.png')]
    with ProcessPoolExecutor(max(1, min(workers, len(jobs)))) as pool:
        out = {f'{FOLDER}/{name}': kept.read_bytes() for name, kept in pool.map(_one, jobs)}
    for path in sorted(source.rglob('*.json')):
        text = path.read_text(encoding='utf8')
        if path.name == 'main.materials.json':
            text = re.sub(rf'("/{FOLDER}/[^"]*)\.png"', r'\1.dds"', text)
        out[f'{FOLDER}/{path.relative_to(source).as_posix()}'] = text.encode('utf8')
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--check', action='store_true', help='cook nothing, only say what each shape would be')
    a = p.parse_args(argv)
    if not a.check:
        done = files()
        print(f'{len(done)} files, {sum(map(len, done.values())) / 1e6:.0f} MB')
    for folder in sorted(SOURCE.iterdir()):
        if (folder / f'{folder.name}.dae').is_file():
            data, info = shape(folder.name)
            print(f'{folder.name}: {len(data) / 1e6:.1f} MB', json.dumps(info))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
