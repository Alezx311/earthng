"""Polygons of a house: a list of flat faces with materials, and the primitives the modules draw with.

No Blender here: the same code builds a house for a preview, for the exporter and for a test.
Metres; z up; the ground is z = 0; a face runs counter-clockwise seen from its front.

A material is a word:
  'w:brick_clinker', 'r:metal_tile:graphite'       a wall, a roof of the library (styles.py): UV in metres
  'trim:anthracite'                                a cell of the trim sheet (prep.py TRIM)
  'open:glass_03'                                  a cell of the openings sheet: UV 0..1 over the cell
"""
import math

EPS = 1e-6


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(a):
    n = math.sqrt(dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0., 0., 1.)


def lerp(a, b, t): return tuple(p + (q - p) * t for p, q in zip(a, b))


def newell(pts):
    n = [0., 0., 0.]
    for k, p in enumerate(pts):
        q = pts[(k + 1) % len(pts)]
        n[0] += (p[1] - q[1]) * (p[2] + q[2])
        n[1] += (p[2] - q[2]) * (p[0] + q[0])
        n[2] += (p[0] - q[0]) * (p[1] + q[1])
    return n


def area(pts):
    n = newell(pts)
    return math.sqrt(dot(n, n)) / 2


class Frame:
    """An origin and three axes. facade(): x to the right seen from outside, y out of the wall, z up."""

    def __init__(self, o=(0., 0., 0.), x=(1., 0., 0.), y=(0., 1., 0.), z=(0., 0., 1.)):
        self.o, self.x, self.y, self.z = o, x, y, z
        self.right = dot(cross(x, y), z) > 0

    def at(self, a, b, c):
        o, x, y, z = self.o, self.x, self.y, self.z
        return (o[0] + x[0] * a + y[0] * b + z[0] * c, o[1] + x[1] * a + y[1] * b + z[1] * c,
                o[2] + x[2] * a + y[2] * b + z[2] * c)

    def moved(self, a, b, c):
        return Frame(self.at(a, b, c), self.x, self.y, self.z)


def facade(p, q, z=0.):
    """The frame of a wall that runs from p to q (plan points) with its outside on the right hand of
    that way (a ring walked counter-clockwise): x along the wall, y out, z up."""
    d = unit((q[0] - p[0], q[1] - p[1], 0.))
    return Frame((p[0], p[1], z), d, (d[1], -d[0], 0.), (0., 0., 1.))


def clip(pts, plane):
    """The part of a convex polygon on the positive side of a plane (nx, ny, nz, d): n.p >= d."""
    out = []
    n, d = plane[:3], plane[3]
    for k, p in enumerate(pts):
        q = pts[(k + 1) % len(pts)]
        a, b = dot(n, p) - d, dot(n, q) - d
        if a >= -EPS:
            out.append(p)
        if (a > EPS and b < -EPS) or (a < -EPS and b > EPS):
            out.append(lerp(p, q, a / (a - b)))
    clean = []
    for p in out:
        if not clean or max(abs(u - v) for u, v in zip(p, clean[-1])) > 1e-5:
            clean.append(p)
    if len(clean) > 1 and max(abs(u - v) for u, v in zip(clean[0], clean[-1])) <= 1e-5:
        clean.pop()
    return clean if len(clean) >= 3 and area(clean) > 1e-6 else []


def plane_of(pts):
    n = unit(newell(pts))
    return (*n, dot(n, pts[0]))


class Mesh:
    """polys: (material, points, uvs, normals or None). `detail` 0 near, 1 middle, 2 far: modules
    leave out what a level does not show."""

    def __init__(self, detail=0):
        self.detail = detail
        self.polys = []
        self.soft = set()          # polygons that shade nothing in the baked light (a gutter, a hood):
                                   # a wall's corners stand a metre apart and would smear their shadow
        self.anchors = []          # places for the game's own things: {'kind', 'x', 'y', 'z', 'yaw'}

    quiet = False

    def __call__(self, quiet=True):
        self.quiet = quiet
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.quiet = False

    # --- one face -----------------------------------------------------------------------------
    def poly(self, mat, pts, uvs=None, normals=None):
        if len(pts) < 3 or area(pts) < 1e-7:
            return
        if uvs is None:
            uvs = self.planar(mat, pts)
        if self.quiet or mat == 'guard':
            self.soft.add(len(self.polys))
        self.polys.append((mat, [tuple(map(float, p)) for p in pts], [tuple(map(float, u)) for u in uvs], normals))

    @staticmethod
    def planar(mat, pts):
        """UV in metres on the face's own plane: up the wall, or along the eave and down from the
        ridge on a slope; a trim cell takes the face's own long side as its grain."""
        n = unit(newell(pts))
        if mat.startswith('trim:'):
            best = max(range(len(pts)), key=lambda k: sum((a - b) ** 2 for a, b in zip(pts[k], pts[(k + 1) % len(pts)])))
            u = unit(sub(pts[(best + 1) % len(pts)], pts[best]))
            v = cross(n, u)
            us, vs = [dot(p, u) for p in pts], [dot(p, v) for p in pts]
            u0, v0 = min(us), min(vs)
            return [(a - u0, b - v0) for a, b in zip(us, vs)]
        if abs(n[2]) > .999:
            return [(p[0], p[1]) for p in pts]
        u = unit(cross((0., 0., 1.), n))
        v = cross(n, u)
        return [(dot(p, u), dot(p, v)) for p in pts]

    def quad(self, mat, a, b, c, d, uvs=None, normals=None):
        self.poly(mat, [a, b, c, d], uvs, normals)

    def card(self, mat, f, u0, v0, u1, v1, d, flip=False):
        """A rectangle on a facade frame at depth d with the whole cell of a sheet on it."""
        uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
        if flip:
            uv = [(1, 0), (0, 0), (0, 1), (1, 1)]
        self.poly(mat, [f.at(u0, d, v0), f.at(u1, d, v0), f.at(u1, d, v1), f.at(u0, d, v1)], uv)

    # --- solids -------------------------------------------------------------------------------
    def box(self, mat, f, x0, x1, y0, y1, z0, z1, skip='', mats=None):
        """A box in a frame. skip: faces left out, letters of 'lrfbtd' (x0, x1, y1 the front, y0 the
        back, top, down). mats: another material for a face, by its letter."""
        if x1 - x0 < 1e-5 or y1 - y0 < 1e-5 or z1 - z0 < 1e-5:
            return
        p = f.at
        faces = {'l': [p(x0, y0, z0), p(x0, y0, z1), p(x0, y1, z1), p(x0, y1, z0)],
                 'r': [p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), p(x1, y0, z1)],
                 'b': [p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1)],
                 'f': [p(x0, y1, z0), p(x0, y1, z1), p(x1, y1, z1), p(x1, y1, z0)],
                 't': [p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)],
                 'd': [p(x0, y0, z0), p(x0, y1, z0), p(x1, y1, z0), p(x1, y0, z0)]}
        for key, pts in faces.items():
            if key in skip:
                continue
            self.poly((mats or {}).get(key, mat), pts if f.right else pts[::-1])

    def prism(self, mat, ring, z0, z1, top=None, bottom=None, sides=True):
        """An upright prism over a plan ring (counter-clockwise)."""
        if sides:
            for k, a in enumerate(ring):
                b = ring[(k + 1) % len(ring)]
                self.quad(mat, (a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1))
        if top is not False:
            self.poly(top or mat, [(p[0], p[1], z1) for p in ring])
        if bottom:
            self.poly(bottom, [(p[0], p[1], z0) for p in reversed(ring)])

    def tube(self, mat, path, r, sides=6, caps=True, closed=False):
        """A round pipe along a path of points, its shading round."""
        if self.detail:
            sides = min(sides, 4)
        rings, n = [], len(path)
        side = None
        for k, p in enumerate(path):
            a = path[k - 1] if k else (path[-1] if closed else None)
            b = path[(k + 1) % n] if k < n - 1 or closed else None
            d = unit(sub(b or p, a or p))
            if a and b:
                d = unit(add(unit(sub(p, a)), unit(sub(b, p))))
            if side is None or abs(dot(side, d)) > .95:
                side = (0., 0., 1.) if abs(d[2]) < .9 else (1., 0., 0.)
            s = unit(cross(d, side))
            t = cross(s, d)
            side = t
            # a mitre keeps the pipe's width in a bend
            k2 = 1.
            if a and b:
                k2 = 1 / max(.5, abs(dot(d, unit(sub(b, p)))))
            rings.append([(add(p, add(mul(s, math.cos(w) * r), mul(t, math.sin(w) * r * k2))),
                           unit(add(mul(s, math.cos(w)), mul(t, math.sin(w)))))
                          for w in (2 * math.pi * j / sides for j in range(sides))])
        run, count = 0., n if closed else n - 1
        for k in range(count):
            A, B = rings[k], rings[(k + 1) % n]
            step = math.sqrt(sum((x - y) ** 2 for x, y in zip(path[k], path[(k + 1) % n])))
            for j in range(sides):
                i = (j + 1) % sides
                pts = [A[j][0], A[i][0], B[i][0], B[j][0]]
                nrm = [A[j][1], A[i][1], B[i][1], B[j][1]]
                if dot(newell(pts), add(nrm[0], nrm[1])) < 0:
                    pts, nrm = pts[::-1], nrm[::-1]
                self.poly(mat, pts, [(run, 0), (run, .1), (run + step, .1), (run + step, 0)], nrm)
            run += step
        if caps and not closed:
            for ring, d in ((rings[0], sub(path[0], path[1])), (rings[-1], sub(path[-1], path[-2]))):
                pts = [q[0] for q in ring]
                if dot(newell(pts), d) < 0:
                    pts = pts[::-1]
                self.poly(mat, pts)

    # --- the whole -----------------------------------------------------------------------------
    def bounds(self):
        every = [p for _, pts, _, _ in self.polys for p in pts]
        return [min(p[k] for p in every) for k in range(3)] + [max(p[k] for p in every) for k in range(3)]

    def triangles(self):
        return sum(len(pts) - 2 for _, pts, _, _ in self.polys)

    def turned(self, mirror=False):
        """The mesh mirrored across x (the left-hand twin of a house)."""
        if not mirror:
            return self
        out = Mesh(self.detail)
        for mat, pts, uvs, normals in self.polys:
            out.polys.append((mat, [(-p[0], p[1], p[2]) for p in reversed(pts)], uvs[::-1],
                              [(-n[0], n[1], n[2]) for n in reversed(normals)] if normals else None))
        out.anchors = [dict(a, x=-a['x'], yaw=-a['yaw']) for a in self.anchors]
        return out
