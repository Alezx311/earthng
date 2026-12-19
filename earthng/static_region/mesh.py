"""Triangles by material, built in plain numpy: no Blender, no GPU.

Everything is made counter-clockwise from the front (the usual way) and turned for the engine
only when written (cdae.write wants clockwise from the front). UV are in metres divided by the
material's tile, so one texture repeats seamlessly over a whole street.
"""
import math

import numpy as np
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon, MultiPolygon, GeometryCollection


class Part:
    __slots__ = ('pos', 'nrm', 'uv', 'tri', 'count')

    def __init__(self):
        self.pos, self.nrm, self.uv, self.tri = [], [], [], []
        self.count = 0


class Mesh:
    """{material: triangles}. add_* take world (or local) metres; UV come from the caller or from
    the position by a projection."""

    def __init__(self):
        self.parts = {}

    def part(self, material):
        p = self.parts.get(material)
        if p is None:
            p = self.parts[material] = Part()
        return p

    def triangles(self):
        return sum(len(p.tri) for p in self.parts.values())

    def add(self, material, pos, nrm, uv, tri):
        """Raw arrays: pos (n,3), nrm (n,3), uv (n,2), tri (m,3) indices into these."""
        p = self.part(material)
        base = p.count
        pos = np.asarray(pos, dtype=np.float32)
        p.count += len(pos)
        p.pos.append(pos)
        p.nrm.append(np.asarray(nrm, dtype=np.float32))
        p.uv.append(np.asarray(uv, dtype=np.float32))
        p.tri.extend((np.asarray(tri, dtype=np.int64) + base).tolist())

    def quad(self, material, a, b, c, d, uv=None, tile=(1.0, 1.0)):
        """a b c d counter-clockwise seen from the front. uv: 4 pairs, or by the quad's own size."""
        pos = np.array([a, b, c, d], dtype=np.float64)
        n = np.cross(pos[1] - pos[0], pos[3] - pos[0])
        length = np.linalg.norm(n)
        if length < 1e-9:
            return
        n = n / length
        if uv is None:
            w = np.linalg.norm(pos[1] - pos[0]) / tile[0]
            h = np.linalg.norm(pos[3] - pos[0]) / tile[1]
            uv = [(0, 0), (w, 0), (w, h), (0, h)]
        self.add(material, pos, [n] * 4, uv, [(0, 1, 2), (0, 2, 3)])

    def wall(self, material, p0, p1, z0, z1, tile=(3.0, 3.0), u0=0.0, v0=None):
        """A vertical wall from p0 to p1 (x, y), seen from the right side of the direction of travel
        when the ring is counter-clockwise (outward for a footprint). u from u0 in metres / tile."""
        (x0, y0), (x1, y1) = p0, p1
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-3 or z1 <= z0:
            return
        ua, ub = u0 / tile[0], (u0 + length) / tile[0]
        va = (z0 if v0 is None else v0) / tile[1]
        vb = va + (z1 - z0) / tile[1]
        # outward of a counter-clockwise ring is the right side; seen from there p0 is on the left
        self.quad(material, (x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z1),
                  uv=[(ua, va), (ub, va), (ub, vb), (ua, vb)])

    def flat(self, material, polygon, z, tile=4.0, up=True, offset=(0.0, 0.0), grid=None):
        """A horizontal polygon (shapely, holes allowed) at height z; UV planar in metres / tile.
        grid: cut it into cells of that many metres first, so it can follow the ground's relief."""
        pieces = polygons(polygon)
        if grid and pieces:
            import shapely
            from shapely.geometry import box as sbox
            out = []
            for poly in pieces:
                x0, y0, x1, y1 = poly.bounds
                xs = np.arange(math.floor(x0 / grid) * grid, x1, grid)
                ys = np.arange(math.floor(y0 / grid) * grid, y1, grid)
                cells = shapely.box(*[a.ravel() for a in np.meshgrid(xs, ys)], *[a.ravel() + grid for a in np.meshgrid(xs, ys)])
                cut = shapely.intersection(cells, poly)
                for g in cut:
                    out.extend(polygons(g))
            pieces = out
        for poly in pieces:
            if poly.area < 0.01:
                continue
            tris = constrained_delaunay_triangles(poly)
            coords = []
            for t in tris.geoms:
                ring = list(t.exterior.coords)[:3]
                coords.append(ring)
            if not coords:
                continue
            arr = np.array(coords, dtype=np.float64)            # (m, 3, 2)
            # each triangle counter-clockwise from above
            cross = ((arr[:, 1, 0] - arr[:, 0, 0]) * (arr[:, 2, 1] - arr[:, 0, 1])
                     - (arr[:, 1, 1] - arr[:, 0, 1]) * (arr[:, 2, 0] - arr[:, 0, 0]))
            flip = cross < 0 if up else cross > 0
            arr[flip] = arr[flip][:, ::-1]
            pts = arr.reshape(-1, 2)
            pos = np.column_stack([pts, np.full(len(pts), z)])
            nrm = np.tile([0, 0, 1 if up else -1], (len(pts), 1))
            uv = (pts + np.asarray(offset)) / tile
            self.add(material, pos, nrm, uv, np.arange(len(pts)).reshape(-1, 3))

    def box(self, material, cx, cy, z0, sx, sy, sz, yaw=0.0, tile=1.0, top=True, bottom=False):
        """A box centred on (cx, cy), from z0 up by sz, turned by yaw (radians)."""
        c, s = math.cos(yaw), math.sin(yaw)
        hx, hy = sx / 2, sy / 2
        corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        ring = [(cx + x * c - y * s, cy + x * s + y * c) for x, y in corners]
        for i in range(4):
            self.wall(material, ring[i], ring[(i + 1) % 4], z0, z0 + sz, tile=(tile, tile))
        if top:
            a, b, c_, d = ((x, y, z0 + sz) for x, y in ring)
            self.quad(material, a, b, c_, d, uv=[(p[0] / tile, p[1] / tile) for p in ring])
        if bottom:
            a, b, c_, d = ((x, y, z0) for x, y in ring)
            self.quad(material, d, c_, b, a, uv=[(p[0] / tile, p[1] / tile) for p in ring[::-1]])

    def prism(self, material, cx, cy, z0, z1, radius, sides=8, tile=1.0, top=True, radius_top=None):
        """An upright n-sided cylinder (a pole, a trunk); radius_top makes it taper."""
        rt = radius if radius_top is None else radius_top
        circumference = 2 * math.pi * radius
        for i in range(sides):
            a0, a1 = 2 * math.pi * i / sides, 2 * math.pi * (i + 1) / sides
            p0b = (cx + radius * math.cos(a0), cy + radius * math.sin(a0), z0)
            p1b = (cx + radius * math.cos(a1), cy + radius * math.sin(a1), z0)
            p1t = (cx + rt * math.cos(a1), cy + rt * math.sin(a1), z1)
            p0t = (cx + rt * math.cos(a0), cy + rt * math.sin(a0), z1)
            u0, u1 = circumference * i / sides / tile, circumference * (i + 1) / sides / tile
            self.quad(material, p0b, p1b, p1t, p0t, uv=[(u0, z0 / tile), (u1, z0 / tile), (u1, z1 / tile), (u0, z1 / tile)])
        if top and rt > 0:
            ring = [(cx + rt * math.cos(2 * math.pi * i / sides), cy + rt * math.sin(2 * math.pi * i / sides))
                    for i in range(sides)]
            self.flat(material, Polygon(ring), z1, tile=tile)

    def tube(self, material, a, b, radius, sides=4, tile=1.0):
        """A thin tube between two 3D points (a wire, an arm, a rail)."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        axis = b - a
        length = np.linalg.norm(axis)
        if length < 1e-6:
            return
        axis /= length
        helper = np.array([0, 0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0, 0])
        u = np.cross(axis, helper)
        u /= np.linalg.norm(u)
        v = np.cross(axis, u)
        for i in range(sides):
            t0, t1 = 2 * math.pi * i / sides, 2 * math.pi * (i + 1) / sides
            d0 = (math.cos(t0) * u + math.sin(t0) * v) * radius
            d1 = (math.cos(t1) * u + math.sin(t1) * v) * radius
            self.quad(material, a + d0, a + d1, b + d1, b + d0,
                      uv=[(i / sides, 0), ((i + 1) / sides, 0), ((i + 1) / sides, length / tile), (i / sides, length / tile)])

    def blob(self, material, cx, cy, cz, rx, ry, rz, detail=1, seed=0, tile=2.0):
        """A lumpy ellipsoid (a tree crown, a bush): an icosphere pushed in and out a little."""
        verts, faces = icosphere(detail)
        rng = np.random.default_rng(seed)
        bump = 1 + (rng.random(len(verts)) - 0.5) * 0.35
        v = verts * bump[:, None] * np.array([rx, ry, rz]) + np.array([cx, cy, cz])
        n = verts / np.linalg.norm(verts, axis=1, keepdims=True)
        # spherical UV would seam; planar in metres reads well on foliage
        uv = np.column_stack([(v[:, 0] + v[:, 2] * 0.5) / tile, (v[:, 1] + v[:, 2] * 0.5) / tile])
        self.add(material, v, n, uv, faces)

    def drape(self, height):
        """Lift every vertex by the ground's height under it (height: f(x, y) -> z, vectorised)."""
        for part in self.parts.values():
            for a in part.pos:
                a[:, 2] += height(a[:, 0], a[:, 1]).astype(np.float32)

    def merge(self, other, offset=(0, 0, 0), yaw=0.0, scale=1.0):
        """Another mesh (a kit piece made at the origin) placed here: turned, scaled, moved."""
        c, s = math.cos(yaw), math.sin(yaw)
        rot = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        for material, part in other.parts.items():
            if not part.pos:
                continue
            pos = np.concatenate(part.pos) * scale @ rot.T + np.asarray(offset)
            nrm = np.concatenate(part.nrm) @ rot.T
            uv = np.concatenate(part.uv)
            self.add(material, pos, nrm, uv, np.asarray(part.tri))

    def arrays(self):
        """{material: (pos, nrm, uv, tri)} as numpy arrays."""
        out = {}
        for material, p in self.parts.items():
            if p.tri:
                out[material] = (np.concatenate(p.pos), np.concatenate(p.nrm), np.concatenate(p.uv),
                                 np.asarray(p.tri, dtype=np.int64))
        return out


def polygons(geometry):
    if geometry is None or geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry]
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        return [g for g in geometry.geoms if isinstance(g, Polygon)]
    return []


_ICO = {}


def icosphere(detail):
    if detail in _ICO:
        return _ICO[detail]
    t = (1 + 5 ** 0.5) / 2
    verts = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
             (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
             (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11),
             (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    verts = [np.array(v, float) / np.linalg.norm(v) for v in verts]
    for _ in range(detail):
        cache, new = {}, []

        def mid(i, j):
            key = (min(i, j), max(i, j))
            if key not in cache:
                m = verts[i] + verts[j]
                verts.append(m / np.linalg.norm(m))
                cache[key] = len(verts) - 1
            return cache[key]
        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = new
    _ICO[detail] = (np.array(verts), np.array(faces))
    return _ICO[detail]
