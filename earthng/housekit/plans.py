"""Whole houses out of the modules: how the volumes stand, where the openings go, what is built on.

The street is at -y; a house stands on the middle of its footprint L x W (its eaves included, as
OSM's outlines are traced off roofs), the ground is z = 0 and the walls go on below it.

  classic   one to three storeys under a gable or a hip: most of the world's private houses, from
            the renovated Ukrainian one-storey house to a British pair and an American colonial
  barn      a long volume under a steep roof with no eaves, its end glazed: the new house near Kyiv
  cube      flat roofs on volumes that slide over each other: the modern villa; with small openings
            and a stair to the roof, the houses of the dry south
  bungalow  one storey under a wide low hip, a terrace cut out of its corner: ranch and new cottage

`s` is a style (styles.py): its materials and its windows. `o` are the plan's own options.
"""
import math

from .geo import Frame, facade, newell
from . import modules as M
from .modules import opening


def rect(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


SIDES = ('front', 'right', 'back', 'left')


def volume(m, ring, z0, z1, mat, openings=None, panels=None, gables=None, mats=None, skip=()):
    """The walls of a ring from z0 to z1. openings, panels: side -> list, u from the wall's left end
    seen from outside, v above the ground. gables: side -> the height its middle rises over z1."""
    names = SIDES if len(ring) == 4 else range(len(ring))
    for k, side in enumerate(names):
        if side in skip:
            continue
        a, b = ring[k], ring[(k + 1) % len(ring)]
        n = math.dist(a, b)
        up = (gables or {}).get(side, 0)
        outline = [(0, z0), (n, z0), (n, z1), (n / 2, z1 + up), (0, z1)] if up else [(0, z0), (n, z0), (n, z1), (0, z1)]
        M.wall(m, facade(a, b), outline, (mats or {}).get(side, mat), (openings or {}).get(side, ()), (panels or {}).get(side, ()), rows=(z1 - .35,))


def side_frame(ring, k):
    a, b = ring[k], ring[(k + 1) % len(ring)]
    return facade(a, b), math.dist(a, b)


def middle(n, count, k):
    """The middle of bay k of `count` over a length n."""
    return n * (k + .5) / count


class Bays:
    """The openings of one house: windows by name from the style, the seeds dealt in turn."""

    def __init__(self, s, seed):
        self.s, self.seed = s, seed

    def next(self):
        self.seed += 1
        return (self.seed * 7919 + 13) % 1009

    def window(self, name, u, zf, n=None):
        """A window of the style centred at u on the floor zf (its head at the style's height)."""
        w, h, spec = self.s['win'].get(name) or self.s['win']['std']
        if n:
            w = min(w, n)
        head = zf + self.s.get('head', 2.35)
        if spec.get('floor'):
            h = head - zf - .02
        if spec.get('sillat'):
            return opening(u - w / 2, zf + spec['sillat'], w, h, M.window(spec, self.next()))
        return opening(u - w / 2, head - h, w, h, M.window(spec, self.next()))

    def door(self, u, zf, spec=None):
        spec = spec or self.s['door']
        w = spec.get('w', 1.0) + spec.get('side', 0)
        h = spec.get('h', 2.15) + spec.get('top', 0)
        return opening(u - w / 2, zf, w, h, M.door(spec, self.next()))

    def garage(self, u, z, w=2.6, h=2.25):
        return opening(u - w / 2, z, w, h, M.garage(self.s['garage'], self.next()))


def column(ops, n, z0, z1, mat, pad=.0, d=.035):
    """A strip of cladding behind openings one over another, from z0 to z1."""
    a = min(o['u'] for o in ops) - pad
    b = max(o['u'] + o['w'] for o in ops) + pad
    return {'u': max(.02, a), 'v': z0, 'w': min(n - .02, b) - max(.02, a), 'h': z1 - z0, 'mat': mat, 'd': d}


def between(ops, mat, d=.035):
    """Cladding between neighbouring windows of one row."""
    ops = sorted(ops, key=lambda o: o['u'])
    out = []
    for a, b in zip(ops, ops[1:]):
        if b['u'] - a['u'] - a['w'] > .15 and abs(a['v'] - b['v']) < .3:
            v, top = max(a['v'], b['v']), min(a['v'] + a['h'], b['v'] + b['h'])
            out.append({'u': a['u'] + a['w'], 'v': v, 'w': b['u'] - a['u'] - a['w'], 'h': top - v, 'mat': mat, 'd': d})
    return out


# --- the way in -------------------------------------------------------------------------------
def gable_porch(m, look, f, u0, u1, z, d, pitch=30, over=.25):
    """A small roof of two slopes over a porch, its ridge out of the wall."""
    k = math.tan(math.radians(pitch))
    mid, half = (u0 + u1) / 2, (u1 - u0) / 2
    t = .12
    zr, ze = z + half * k + t, z - over * k + t
    for side in (-1, 1):
        e = u0 - over if side < 0 else u1 + over
        pts = [f.at(e, 0, ze), f.at(e, d + over, ze), f.at(mid, d + over, zr), f.at(mid, 0, zr)]
        if newell(pts)[2] < 0:
            pts = pts[::-1]
        M.covering(m, look['roof'], pts, look.get('profile'), look.get('wave'))
        m.poly(look.get('soffit', 'trim:white'), [(p[0], p[1], p[2] - t) for p in reversed(pts)])
        lo, hi = (e, mid) if side < 0 else (mid, e)
        zl, zh = (ze, zr) if side < 0 else (zr, ze)
        m.quad(look.get('verge', look['trim']), f.at(lo, d + over, zl - t), f.at(hi, d + over, zh - t), f.at(hi, d + over, zh), f.at(lo, d + over, zl))
        a, b = f.at(e, 0, ze - t), f.at(e, d + over, ze - t)
        q = [a, b, f.at(e, d + over, ze), f.at(e, 0, ze)]
        m.poly(look['trim'], q if side < 0 else q[::-1])
    M.ridge(m, look.get('ridge', look['roof']), f.at(mid, d + over, zr + .01), f.at(mid, 0, zr + .01), w=.1, round_=look.get('roundridge', False))
    face = look.get('porchface')
    if face:
        m.poly(face, [f.at(u0, d, z), f.at(u1, d, z), f.at(mid, d, z + half * k)])


def porch(m, s, f, u, zf, kind, seed=0, width=2.2, depth=1.4, wall=None, length=None):
    """The way in at u of a facade: a landing with its steps and what is over the door."""
    look, t = s['look'], s['trim']
    pave = s.get('porch', 'trim:stone')
    u0, u1 = u - width / 2, u + width / 2
    head = zf + s.get('head', 2.35) + .18
    if kind == 'none':
        depth = .5
        u0, u1 = u - .7, u + .7
    if kind == 'veranda':
        u0, u1 = wall or (u0, u1)
        depth = max(depth, 1.9)
    if zf > .1:
        m.box(pave, f, u0, u1, 0, depth, -1.2, zf - .01, skip='bd')
        n = max(1, round(zf / .165) - 1)
        w = min(width, 1.9) / 2
        M.steps(m, pave, f, max(u0, u - w), min(u1, u + w), zf - .01, n, d0=depth)
    if kind == 'slab':
        M.canopy(m, f, u0 - .1, u1 + .1, head, depth + .15, look.get('canopy', t), t=.16)
        if s.get('blade'):                              # a wall that carries the slab on one side
            m.box(s['blade'], f, u1 + .1 - .2, u1 + .1, 0, depth + .05, -.4, head, skip='bd')
        else:
            for a in (u0 + .08, u1 - .08):
                p = f.at(a, depth - .08, 0)
                M.post(m, s.get('postmat', t), p[0], p[1], zf - .02, head, .12)
        M.lamp(m, f, u + .95, zf + 1.9)
    elif kind == 'glass':
        M.canopy(m, f, u0 + .1, u1 - .1, head, depth - .1, t, 'glass')
        M.lamp(m, f, u + .8, zf + 1.9)
    elif kind == 'portico':
        m.box(s.get('casing', 'trim:white'), f, u - .85, u + .85, 0, .75, head, head + .13, skip='b')
        for a in (u - .75, u + .67):
            m.box(s.get('casing', 'trim:white'), f, a, a + .08, 0, .55, head - .35, head, skip='bt')
    elif kind in ('gabled', 'pillars'):
        w = s.get('postw', .16) if kind == 'gabled' else .34
        for a in (u0 + .12, u1 - .12):
            p = f.at(a, depth - .14, 0)
            M.post(m, s.get('postmat', t), p[0], p[1], zf - .02, head, w, base=s.get('postbase'), cap=s.get('postbase'))
        m.box(s.get('postmat', t), f, u0 + .02, u1 - .02, depth - .24, depth - .04, head - .18, head, skip='')
        for a in (u0 + .02, u1 - .18):
            m.box(s.get('postmat', t), f, a, a + .16, 0, depth - .24, head - .18, head, skip='bf')
        gable_porch(m, look, f, u0, u1, head, depth, s.get('porchpitch', 32))
        if s.get('porchguard') and zf > .3:
            for a in (u0 + .06, u1 - .06):
                M.railing(m, [f.at(a, .02, zf), f.at(a, depth - .1, zf)], .95, s['porchguard'], s.get('railmat', t))
    elif kind == 'veranda':
        # a lean-to roof on posts along the wall, a guard between the posts, open before the steps
        n = max(2, round((u1 - u0) / 2.6))
        top = s.get('verandatop', head + .75)
        g = f
        z0 = head
        k = (top - z0) / depth
        o = .3
        pts = [g.at(u0 - .2, depth + o, z0 - o * k + .12), g.at(u1 + .2, depth + o, z0 - o * k + .12), g.at(u1 + .2, 0, top + .12), g.at(u0 - .2, 0, top + .12)]
        M.covering(m, look['roof'], pts, look.get('profile'), look.get('wave'))
        m.poly(look.get('soffit', 'trim:white'), [(p[0], p[1], p[2] - .12) for p in reversed(pts)])
        a, b = pts[0], pts[1]
        m.quad(look['trim'], (a[0], a[1], a[2] - .14), (b[0], b[1], b[2] - .14), b, a)
        out = f.y
        M.gutter(m, look.get('gutter', look['trim']), a, b, out)
        for q0, q1 in ((pts[3], pts[0]), (pts[1], pts[2])):
            q = [(q0[0], q0[1], q0[2] - .13), (q1[0], q1[1], q1[2] - .13), q1, q0]
            m.poly(look['trim'], q)
        m.box(s.get('postmat', t), f, u0, u1, depth - .22, depth - .06, z0 - .16, z0 + .02, skip='')
        xs = [u0 + .1 + (u1 - u0 - .2) * k / n for k in range(n + 1)]
        for a in xs:
            p = f.at(a, depth - .14, 0)
            M.post(m, s.get('postmat', t), p[0], p[1], zf - .02, z0 - .14, s.get('postw', .14), base=s.get('postbase'), cap=s.get('postbase'))
        if s.get('porchguard'):
            for a, b in zip(xs, xs[1:]):
                if a - .1 < u < b + .1:
                    continue
                M.railing(m, [f.at(a, depth - .14, zf), f.at(b, depth - .14, zf)], .9, s['porchguard'], s.get('railmat', t))
            for a in (u0 + .1, u1 - .1):
                M.railing(m, [f.at(a, .02, zf), f.at(a, depth - .14, zf)], .9, s['porchguard'], s.get('railmat', t))


def terrace(m, s, f, u0, u1, zf, d=2.6, pergola=False):
    """A deck before the garden's glazing, with a pergola of slats where the plan says."""
    m.box(s.get('deck', 'w:boards_vertical:deck'), f, u0, u1, 0, d, -1.2, max(.12, zf - .02), skip='bd')
    if zf > .3:
        M.steps(m, s.get('porch', 'trim:stone'), f, (u0 + u1) / 2 - .9, (u0 + u1) / 2 + .9, zf - .02, max(1, round(zf / .17) - 1), d0=d)
    if pergola and m.detail < 2:
        mat = s.get('pergola', s['trim'])
        z = zf + 2.55
        for a in (u0 + .08, u1 - .08):
            p = f.at(a, d - .1, 0)
            M.post(m, mat, p[0], p[1], zf, z, .12)
        m.box(mat, f, u0, u1, d - .17, d - .03, z, z + .16, skip='')
        m.box(mat, f, u0, u1, 0, .08, z, z + .16, skip='b')
        n = max(4, int((u1 - u0) / (.35 if m.detail == 0 else .9)))
        for k in range(n + 1):
            x = u0 + (u1 - u0 - .06) * k / n
            m.box(mat, f, x, x + .06, .08, d - .17, z + .02, z + .14, skip='fb')


# --- classic ----------------------------------------------------------------------------------
def classic(m, L, W, s, seed, o):
    look, B = s['look'], Bays(s, seed)
    floors, pitch, hip = o.get('floors', 1), o.get('pitch', 35), o.get('roof') == 'hip'
    eave, verge = o.get('eave', .5), o.get('verge', .4)
    if hip:
        verge = eave
    zp, H = s.get('plinth_h', .45), o.get('storey', 2.85)
    knee = o.get('knee', 0)
    ze = zp + floors * H + knee
    gw = o.get('garage', 0)
    x0, x1 = -L / 2 + verge, L / 2 - verge
    y0, y1 = -W / 2 + eave, W / 2 - eave
    bump = 0
    fg = o.get('frontgable')
    if fg:
        bump = fg.get('bump', eave + .16)                   # past the eave and its gutter
        y0 += bump
    gx = x0
    if gw:
        x0 = x0 + gw + (0 if hip else verge * 0)
    A, D = x1 - x0, y1 - y0
    ring = rect(x0, x1, y0, y1)
    n = o.get('bays') or max(2, round(A / 3.05))
    e = o.get('entry', 1 if n > 2 else 0) % n
    doors = [e] + [b % n for b in o.get('more', ())]        # a house of two or four families
    glazed = o.get('bay') if isinstance(o.get('bay'), tuple) else (o.get('bay'),)
    turn = bool(o.get('gablefront')) and not hip           # the ridge runs from the street to the garden
    span = A if turn else D
    rise = span / 2 * math.tan(math.radians(pitch))
    ends = ('front', 'back') if turn else ('left', 'right')
    ops = {k: [] for k in SIDES}
    pans = {k: [] for k in SIDES}
    acc = s.get('accent')
    mode = o.get('accent', 'column')
    # the front
    ue = middle(A, n, e)
    tambour = o.get('porch') == 'tambour'
    rows, bays = [], []
    for k in range(floors):
        zf = zp + k * H
        row = []
        for b in range(n):
            u = middle(A, n, b)
            if fg and abs(u - fg.get('at', .5) * A) < fg['w'] / 2 + .3 and k > 0 and fg.get('own', True):
                continue
            if k == 0 and b in doors:
                if not tambour:
                    ops['front'].append(B.door(u, zf))
                continue
            name = o.get('front', ('std',))[(b + k * 2) % len(o.get('front', ('std',)))]
            if k > 0 and b in doors:
                name = o.get('over', 'small')
            if k == 0 and b in glazed:
                bays.append((u, zf))
                continue
            if name:
                row.append(B.window(name, u, zf, A / n - .3))
        ops['front'] += row
        rows.append(row)
        if acc and mode == 'between':
            pans['front'] += between(row, acc)
        # the garden side
        back = o.get('back', ('slider', 'std') if k == 0 else ('std',))
        nb = max(2, round(A / 3.3))
        for b in range(nb):
            name = back[b % len(back)]
            if k > 0 and name == 'slider':
                name = 'std'
            if name:
                ops['back'].append(B.window(name, middle(A, nb, b), zf, A / nb - .3))
        # the ends
        for side in ('left', 'right'):
            if side == 'left' and gw and k == 0:
                continue
            ns = o.get('ends', 2 if D > 6.6 else 1)
            for b in range(ns):
                if s.get('blindend') and side == s['blindend']:
                    continue
                name = 'small' if (b + k + (side == 'left')) % 3 == 2 else o.get('end', 'std')
                ops[side].append(B.window(name, middle(D, ns, b), zf, D / ns - .3))
    # the attic's windows in the gables
    if not hip and rise + knee > 2.3 and o.get('attic', True):
        zf = zp + floors * H
        for side in ends:
            name = o.get('atticwin', 'std')
            two = span > 8.4 and o.get('attictwo', True)
            for u in ((span / 2 - .95, span / 2 + .95) if two else (span / 2,)):
                w, h, spec = s['win'].get(name) or s['win']['std']
                w = min(w, 1.2) if two else w
                lift = zf + (.75 if not spec.get('floor') else .02)
                top = ze + (min(u - w / 2, span - u - w / 2)) * math.tan(math.radians(pitch)) - .25
                h = min(h, top - lift)
                if h > .7:
                    ops[side].append(opening(u - w / 2, lift, w, h, M.window(spec, B.next())))
    if acc and mode == 'column' and n > 2:
        side = n - 1 if e < n - 1 else 0
        col = [r_ for r in rows for r_ in r if abs(r_['u'] + r_['w'] / 2 - middle(A, n, side)) < .2]
        if col:
            pans['front'].append(column(col, A, zp + .02, ze - (.02 if hip else .06), acc, pad=.35))
    if acc and mode == 'entry':
        d = [q for q in ops['front'] if abs(q['u'] + q['w'] / 2 - ue) < .3]
        pans['front'].append(column(d, A, zp + .02, zp + H if not hip or floors > 1 else ze - .02, acc, pad=.55))
    mats = {}
    upper = o.get('upper')
    gables = None if hip else {side: rise for side in ends}
    if acc and mode == 'gables' and not hip:
        # the gable's triangle in boards: a wall of its own over the storey
        gables = None
        for k, side in ((0, 'front'), (2, 'back')) if turn else ((1, 'right'), (3, 'left')):
            f, ln = side_frame(ring, k)
            up = [q for q in ops[side] if q['v'] > ze - .3 - knee]
            ops[side] = [q for q in ops[side] if q not in up]
            zg = ze - knee if knee else ze
            outline = [(0, zg), (ln, zg), (ln, ze), (ln / 2, ze + rise), (0, ze)] if knee else [(0, ze), (ln, ze), (ln / 2, ze + rise)]
            M.wall(m, f.moved(0, .03, 0), outline, acc, up)
        volume(m, ring, zp, ze - knee, s['wall'], ops, pans)
        if knee:
            volume(m, ring, ze - knee, ze, s['wall'], None, None, skip=ends)
    elif upper and floors > 1:
        zu = zp + (floors - 1) * H
        lo = {k: [q for q in v if q['v'] < zu] for k, v in ops.items()}
        hi = {k: [q for q in v if q['v'] >= zu] for k, v in ops.items()}
        volume(m, ring, zp, zu, s['wall'], lo, pans)
        j = o.get('jetty', .0)
        ring2 = M.inset(ring, -.03 - j)
        shift = .03 + j
        for v in hi.values():
            for q in v:
                q['u'] += shift
        up2 = (span + 2 * shift) / 2 * math.tan(math.radians(pitch))
        volume(m, ring2, zu, ze, upper, hi, None, gables and {side: up2 for side in ends})
        if m.detail == 0:
            for k in range(4):
                f, ln = side_frame(ring2, k)
                m.box(s.get('band', s['trim']), f, -.02, ln + .02, -.03 - j, .02, zu - .06, zu + .05, skip='b')
    else:
        volume(m, ring, zp, ze, s['wall'], ops, pans, gables, mats)
    M.plinth(m, s['plinth'], ring, zp, cap=s.get('plinthcap', s['trim']))
    if s.get('corner'):
        M.boards(m, s['corner'], ring, zp, ze)
    if s.get('quoins'):
        M.quoins(m, s['quoins'], ring, zp, ze)
    if s.get('course') and floors > 1 and m.detail < 2:
        for k in range(1, floors):
            for j in range(4):
                f, ln = side_frame(ring, j)
                m.box(s['course'], f, -.03, ln + .03, 0, .03, zp + k * H - .12, zp + k * H + .04, skip='b')
    # the roof
    if hip:
        roof = M.hip_roof(m, look, x0, x1, y0, y1, ze, pitch, eave=eave)
    else:
        roof = M.gable_roof(m, look, x0, x1, y0, y1, ze, pitch, eave=eave, verge=verge, axis='y' if turn else 'x')
    # the gable over the way in
    if fg:
        w, mid = fg['w'], x0 + fg.get('at', .5) * A
        yw = y0 - bump
        p2 = fg.get('pitch', pitch)
        z2 = fg.get('ze', ze)
        zf = zp + floors * H - (H if floors > 1 and fg.get('own', True) else 0)
        up, u0 = [], w / 2
        for k in range(1 if not fg.get('storeys') else 0, floors):
            up.append(B.window(fg.get('win', 'std'), u0, zp + k * H, w - .8))
        if knee or p2 > 30:
            spec = s['win'].get(fg.get('top', 'std'))
            if spec and fg.get('top', 'std'):
                zt = zp + floors * H
                up.append(opening(u0 - spec[0] / 2, zt + (.02 if spec[2].get('floor') else .7), spec[0], min(spec[1], z2 + w / 2 * math.tan(math.radians(p2)) * (1 - spec[0] / w) - zt - .95), M.window(spec[2], B.next())))
        fr = facade((mid - w / 2, yw), (mid + w / 2, yw))
        low = zp if fg.get('storeys') or bump > 0 else ze
        door = []
        if low == zp and abs(mid - (x0 + ue)) < w / 2:
            door = [B.door(u0, zp)]
            ops['front'] = [q for q in ops['front'] if abs(q['u'] + q['w'] / 2 - ue) > .3]
        M.cross_gable(m, look, roof if not hip else roof, mid - w / 2, mid + w / 2, yw, z2, p2, eave=min(eave, .35), verge=min(verge, .4) or .3, zlow=low,
                      wallmat=fg.get('mat') or s['wall'], openings=up + door,
                      panels=[column(up + door, w, low + .02, min(z2, max(q['v'] + q['h'] for q in up + door) + .05), acc, pad=.18)] if acc and fg.get('accent') and up + door else [])
        if bump > 0:
            for a, b in (((mid - w / 2, y0), (mid - w / 2, yw)), ((mid + w / 2, yw), (mid + w / 2, y0))):
                M.wall(m, facade(a, b), [(0, zp), (bump, zp), (bump, z2), (0, z2)], fg.get('mat') or s['wall'])
                f = facade(a, b)
                m.quad(s['plinth'], f.at(-.03, .03, -2.5), f.at(bump + .03, .03, -2.5), f.at(bump + .03, .03, zp), f.at(-.03, .03, zp), [(0, -2.5), (bump, -2.5), (bump, zp), (0, zp)])
            m.quad(s['plinth'], fr.at(-.03, .03, -2.5), fr.at(w + .03, .03, -2.5), fr.at(w + .03, .03, zp), fr.at(-.03, .03, zp), [(0, -2.5), (w, -2.5), (w, zp), (0, zp)])
        if fg.get('balcony') and m.detail < 2:
            M.balcony(m, fr, w / 2 - 1.3, w / 2 + 1.3, zp + floors * H, 1.15, 'trim:concrete', s.get('guard', 'glass'), s.get('railmat', s['trim']))
        if door:
            porch(m, s, fr, u0, zp, o.get('porch', 'slab'), seed, min(w - .3, 2.8), 1.35)
    f0, _ = side_frame(ring, 0)
    for u, zf in bays:
        w = min(2.7, A / n - .3)
        M.bay(m, look, f0, u - w / 2, u + w / 2, zf, zf + H - .3, .75, s.get('baymat') or s['wall'], s.get('casing', s['trim']), s['win']['std'][2], B.next(), s['plinth'])
    if not (fg and bump > 0 and abs(fg.get('at', .5) * A - ue) < fg['w'] / 2):
        if tambour:
            vestibule(m, s, B, f0, ue, zp, o)
        else:
            for b in doors:
                porch(m, s, f0, middle(A, n, b), zp, o.get('porch', 'slab'), seed, o.get('porchw', 2.6), o.get('porchd', 1.4),
                      wall=(o.get('verandafrom', 0) * A, o.get('verandato', 1) * A))
    if o.get('balcony') == 'wide':                      # along the whole front, on its beams (a chalet)
        for k in range(1, floors + (1 if o.get('atticbalcony') else 0)):
            zf = zp + k * H
            cut = 0 if k < floors else A * .22
            M.balcony(m, f0, .15 + cut, A - .15 - cut, zf, 1.1, s.get('balconymat', 'trim:wood'), s.get('guard', 'wood'), s.get('railmat', s['trim']))
            for j in range(4):
                u = .4 + cut + (A - .8 - 2 * cut) * j / 3
                m.box(s.get('balconymat', 'trim:wood'), f0, u - .07, u + .07, 0, 1.0, zf - .34, zf - .18, skip='bt')
    elif o.get('balcony') and floors > 1:
        zf = zp + H
        M.balcony(m, f0, ue - 1.35, ue + 1.35, zf, 1.35, 'trim:concrete', s.get('guard', 'glass'), s.get('railmat', s['trim']))
    # the garage beside the house
    if gw:
        gd = min(D - .6, 6.2)
        g0, g1 = gx, x0
        gr = rect(g0, g1, y0 + o.get('garageback', .5), y0 + o.get('garageback', .5) + gd)
        gz = 2.75
        kind = o.get('garageroof', 'flat')
        z_top = 3.25 if kind == 'flat' else gz
        width = g1 - g0
        door = B.garage(width / 2, .06, min(width - .7, 5.0 if width > 5.2 else 2.7), 2.2)
        gm = o.get('garagemat') or s['wall']
        slope = 0 if kind == 'flat' else width * math.tan(math.radians(o.get('garagepitch', 12)))
        volume(m, gr, .0, z_top, gm, {'front': [door], 'back': [B.window('small', width / 2, .4)]}, None, None, skip=('right',) if kind == 'flat' else ('right', 'left'))
        M.plinth(m, s['plinth'], gr, .04, cap=None)
        if kind == 'flat':
            M.flat_roof(m, look, gr, z_top, parapet=.35)
        else:
            f, ln = side_frame(gr, 3)
            M.wall(m, f, [(0, 0), (ln, 0), (ln, gz), (0, gz)], gm)
            for k in (0, 2):
                f, ln = side_frame(gr, k)
                tri = [(0, gz), (ln, gz), (ln, gz + slope)] if k == 0 else [(0, gz), (ln, gz), (0, gz + slope)]
                M.wall(m, f, tri, acc or gm)
            M.shed_roof(m, look, g0, g1, gr[0][1], gr[2][1], gz, gz + slope, 'left', over=.3)
        slabmat = s.get('pave', 'p:pave_square')
        m.box(slabmat, Frame(), g0 - .1, g1 + .1, gr[0][1] - 3.2, gr[0][1], -1.2, .05, skip='d')
        m.anchors.append({'kind': 'car', 'x': (g0 + g1) / 2, 'y': gr[0][1] - 2.9, 'z': .05, 'yaw': -90})
    # what stands on the roof
    ch = o.get('chimney', 1)
    cm = s.get('chimney', 'w:brick_clinker')
    if ch and ch != 'flue':
        for k in range(ch if isinstance(ch, int) else 1):
            where = o.get('chimneyat', 'ridge')
            if where == 'end':
                cx, cy = (x1 - .3 if k == 0 else x0 + .3), (y0 + y1) / 2
            else:
                cx, cy = x0 + A * (.34 if k == 0 else .72), (y0 + y1) / 2 + D * .12
            zc = roof.z_at(cx, cy)
            M.chimney(m, cm, cx, cy, s.get('chimneyw', .62), .52 if where != 'end' else 1.0, zc - .6, roof.ridge + s.get('chimneyh', .75), s.get('chimneycap', 'trim:concrete'),
                      pots=s.get('pots', 1), pot=s.get('pot', 'trim:steel'))
    elif ch == 'flue':
        cx, cy = x0 + A * .3, (y0 + y1) / 2 + D * .15
        M.flue(m, cx, cy, roof.z_at(cx, cy) - .1, roof.ridge + .6, mat='trim:black')
    if not hip and not turn:
        up = rise / math.sin(math.radians(pitch)) if pitch else 1
        count = o.get('roofwindows', 0)
        for k in range(count):
            slope = 0 if o.get('roofwinfront') else 1
            f = M.on_slope(roof, slope, verge + A * (k + 1) / (count + 1), eave / math.cos(math.radians(pitch)) + up * .42)
            M.roof_window(m, f, seed=B.next(), frame=s.get('roofwin', 'trim:anthracite'))
        nd = o.get('dormers', 0)
        for k in range(nd):
            dx = x0 + A * (k + .5) / nd if nd > 1 else x0 + A * o.get('dormerat', .5)
            w, h, spec = s['win'].get('dormer') or s['win']['small']
            zs = ze + max(.75 - knee, .25) + .3
            M.dormer(m, look, roof, o.get('dormerside', 0), dx, w, zs, h, spec, B.next(), s.get('dormermat') or s['wall'], o.get('dormerkind', 'gable'), s.get('dormercheek'))
        if o.get('solar'):
            f = M.on_slope(roof, o.get('solarside', 0), verge + A * .5 - o['solar'] * .54, eave / math.cos(math.radians(pitch)) + up * .3)
            M.solar(m, f, o['solar'], 2)
    # the garden side: a terrace before its glazed door
    if o.get('terrace', True):
        f, ln = side_frame(ring, 2)
        nb = max(2, round(A / 3.3))
        c = middle(A, nb, 0)
        terrace(m, s, f, max(.2, c - 2.2), min(ln - .2, c + 2.4), zp, 2.0, o.get('pergola', False))
    fr, ln = side_frame(ring, 1)
    if s.get('ac'):
        M.ac(m, fr, ln * .5 - .4, zp + (H if floors > 1 else 0) + 1.7 - (H * .0))
    M.apron(m, ring, s.get('apron', .7), s.get('pave', 'p:pave_square'))
    return roof


def vestibule(m, s, B, f, u, zf, o):
    """An enclosed porch: the small room before the door of a one-storey house."""
    look = s['look']
    w, d, h = o.get('tw', 2.3), o.get('td', 1.7), 2.45
    a, b = f.at(u - w / 2, 0, 0), f.at(u + w / 2, 0, 0)
    c, e = f.at(u + w / 2, d, 0), f.at(u - w / 2, d, 0)
    mat = o.get('tmat') or s.get('accent') or s['wall']
    M.wall(m, facade(e[:2], c[:2]), [(0, zf), (w, zf), (w, zf + h), (0, zf + h)], mat, [B.door(w / 2, zf)])
    M.wall(m, facade(c[:2], b[:2]), [(0, zf), (d, zf), (d, zf + h + .4), (0, zf + h)], mat, [B.window('small', d / 2, zf)])
    M.wall(m, facade(a[:2], e[:2]), [(0, zf), (d, zf), (d, zf + h), (0, zf + h + .4)], mat, [B.window('small', d / 2, zf)])
    for p, q in ((e, c), (c, b), (a, e)):
        g, ln = facade(p[:2], q[:2]), math.dist(p[:2], q[:2])
        m.quad(s['plinth'], g.at(-.03, .03, -2.5), g.at(ln + .03, .03, -2.5), g.at(ln + .03, .03, zf), g.at(-.03, .03, zf), [(0, -2.5), (ln, -2.5), (ln, zf), (0, zf)])
    ox = .3
    pts = [f.at(u - w / 2 - ox, d + ox + .15, zf + h - .02), f.at(u + w / 2 + ox, d + ox + .15, zf + h - .02), f.at(u + w / 2 + ox, 0, zf + h + .52), f.at(u - w / 2 - ox, 0, zf + h + .52)]
    M.covering(m, look['roof'], pts, look.get('profile'), look.get('wave'))
    m.poly(look.get('soffit', 'trim:white'), [(p[0], p[1], p[2] - .1) for p in reversed(pts)])
    for k in (0, 1, 3):
        p, q = pts[k], pts[(k + 1) % 4]
        m.quad(look['trim'], (p[0], p[1], p[2] - .12), (q[0], q[1], q[2] - .12), q, p)
    M.gutter(m, look.get('gutter', look['trim']), pts[0], pts[1], f.y)
    front = facade(e[:2], c[:2])
    m.box(s.get('porch', 'trim:stone'), front, w / 2 - .9, w / 2 + .9, 0, 1.0, -.4, zf - .01, skip='bd')
    M.steps(m, s.get('porch', 'trim:stone'), front, w / 2 - .9, w / 2 + .9, zf - .01, max(1, round(zf / .165) - 1), d0=1.0)
    M.lamp(m, front, w / 2 + .7, zf + 1.9)


# --- barn -------------------------------------------------------------------------------------
def barn(m, L, W, s, seed, o):
    """A long house under a steep roof cut flush with its walls; its right end is glazed."""
    look, B = s['look'], Bays(s, seed)
    pitch, zp, H = o.get('pitch', 42), s.get('plinth_h', .2), o.get('storey', 3.0)
    e = .1
    x0, x1, y0, y1 = -L / 2 + e, L / 2 - e, -W / 2 + e, W / 2 - e
    A, D = x1 - x0, y1 - y0
    k = math.tan(math.radians(pitch))
    ze, rise = zp + H + o.get('knee', 0), D / 2 * k
    ring = rect(x0, x1, y0, y1)
    ops = {q: [] for q in SIDES}
    acc = s['accent']
    n = max(3, round(A / 2.9))
    entry = o.get('entry', 1) % n
    ue = middle(A, n, entry)
    ops['front'].append(B.door(ue, zp))
    for b in range(n):
        if b == entry:
            continue
        ops['front'].append(B.window(('tall', 'tall', 'strip')[(b + seed) % 3], middle(A, n, b), zp, A / n - .4))
    for b in range(n):
        ops['back'].append(B.window(('slider', 'tall')[b % 2], middle(A, n, b), zp, A / n - .4))
    # the end wall: a wide glazed front below, another under the ridge
    big = s['win']['wall']
    gw = min(D - 1.6, big[0])
    ops['right'].append(opening(D / 2 - gw / 2, zp + .02, gw, 2.45, M.window(big[2], B.next())))
    if rise > 2.2:
        w2 = min(gw * .62, (rise - 1.1) / k * 1.3)
        ops['right'].append(opening(D / 2 - w2 / 2, zp + H + .25, w2, max(.9, rise - w2 / 2 * k - .75), M.window(dict(big[2], sashes=2), B.next())))
        ops['left'].append(opening(D / 2 - .5, zp + H + .35, 1.0, max(.9, rise - .5 * k - .95), M.window(s['win']['tall'][2], B.next())))
    ops['left'].append(B.window('strip', D * .3, zp))
    pan = {'front': [{'u': ue - 1.5, 'v': zp + .02, 'w': 2.9, 'h': ze - zp - .06, 'mat': acc, 'd': .04}]}
    mats = {'right': o.get('endmat') or acc}
    volume(m, ring, zp, ze, s['wall'], ops, pan, {'left': rise, 'right': rise}, mats)
    M.plinth(m, s['plinth'], ring, zp, d=.015, cap=None)
    roof = M.gable_roof(m, dict(look, nogutter=o.get('hidden', True)), x0, x1, y0, y1, ze, pitch, eave=.1, verge=.1, t=.22)
    if o.get('hidden', True):
        # the pipe goes down in the wall's own colour at the corners
        for wx in (x0 + .12, x1 - .12):
            M.downpipe(m, look['trim'], (wx, y0 - .1, ze - .02), (wx, y0 - .05), 0, r=.035)
    # the entrance
    f0, _ = side_frame(ring, 0)
    m.box(s.get('porch', 'trim:stone'), f0, ue - 1.3, ue + 1.2, 0, 1.5, -1.2, zp - .01, skip='bd')
    M.canopy(m, f0, ue - 1.5, ue + 1.4, zp + 2.6, 1.2, look['trim'], t=.1)
    M.lamp(m, f0, ue + .8, zp + 1.9)
    # the terrace before the glazed end
    f1, ln = side_frame(ring, 1)
    m.box(s.get('deck', 'w:boards_vertical:deck'), f1, .0, ln, 0, 1.8, -.8, zp - .02, skip='bd')
    if o.get('carport'):
        # a flat roof on posts beside the closed end
        f3, ln = side_frame(ring, 3)
        z = 2.75
        w = min(5.6, ln)
        for a in (ln / 2 - w / 2 + .1, ln / 2 + w / 2 - .1):
            for q in (3.1,):
                p = f3.at(a, q, 0)
                M.post(m, look['trim'], p[0], p[1], 0, z, .14)
        m.box(look['trim'], f3, ln / 2 - w / 2, ln / 2 + w / 2, 0, 3.3, z, z + .22, skip='b', mats={'d': 'trim:soffit_wood', 't': 'r:membrane'})
        m.box(s.get('pave', 'p:pave_square'), f3, ln / 2 - w / 2, ln / 2 + w / 2, 0, 3.4, -1.2, .05, skip='bd')
        p = f3.at(ln / 2, 1.7, .05)
        m.anchors.append({'kind': 'car', 'x': p[0], 'y': p[1], 'z': .05, 'yaw': 90})
    M.flue(m, x0 + A * .35, y1 - D * .32, roof.z_at(x0 + A * .35, y1 - D * .32) - .1, roof.ridge + .7, r=.12, mat='trim:black')
    up = rise / math.sin(math.radians(pitch))
    for q in range(o.get('roofwindows', 2)):
        f = M.on_slope(roof, 0 if o.get('roofwinfront', True) else 1, .1 + A * (q + 1.3) / (o.get('roofwindows', 2) + 1.6), up * .4)
        M.roof_window(m, f, seed=B.next())
    if o.get('solar'):
        M.solar(m, M.on_slope(roof, 1, A * .5 - o['solar'] * .54, up * .3), o['solar'], 2)
    M.apron(m, ring, .55, s.get('pave', 'p:pave_square'))
    return roof


# --- cube -------------------------------------------------------------------------------------
def cube(m, L, W, s, seed, o):
    """Flat-roofed volumes: the ground floor over the whole plan, the upper one slid along it."""
    look, B = s['look'], Bays(s, seed)
    zp, H = s.get('plinth_h', .2), o.get('storey', 3.05)
    floors, par = o.get('floors', 2), o.get('parapet', .5)
    acc = s.get('accent') or s['wall']
    hang = o.get('hang', .9) if floors > 1 else 0
    x0, x1, y0, y1 = -L / 2 + .05, L / 2 - .05, -W / 2 + .05 + hang, W / 2 - .05
    A, D = x1 - x0, y1 - y0
    ring = rect(x0, x1, y0, y1)
    share = o.get('upper', .64)
    left = o.get('upperleft', False)
    ops = {q: [] for q in SIDES}
    gw = o.get('garage', 0)
    # the ground floor: garage, the door, the living room's glazing
    rest0 = gw + .2 if gw else 0
    if gw:
        ops['front'].append(B.garage(gw / 2 + .15, .08, gw - .7, 2.3))
        m.anchors.append({'kind': 'car', 'x': x0 + gw / 2 + .15, 'y': y0 - hang - 3.0, 'z': .05, 'yaw': -90})
        m.box(s.get('pave', 'p:pave_square'), Frame(), x0, x0 + gw + .3, y0 - 3.4, y0, -1.2, .05, skip='d')
    room = A - rest0
    ue = rest0 + (1.35 if room > 5 else room * .3)
    ops['front'].append(B.door(ue, zp))
    names = o.get('front', ('wall',))
    a = ue + 1.0
    n = max(1, int((A - a - .3) // (s['win'][names[0]][0] + (1.7 if s['win'][names[0]][2].get('shutters') else .7))))
    for b in range(n):
        ops['front'].append(B.window(names[b % len(names)], a + (A - a) * (b + .5) / n, zp, (A - a) / n - .4))
    nb = max(2, round(A / 3.6))
    for b in range(nb):
        ops['back'].append(B.window(o.get('back', ('slider', 'tall'))[b % 2], middle(A, nb, b), zp, A / nb - .4))
    for side in ('left', 'right'):
        for b in range(2 if D > 7 else 1):
            if side == 'left' and gw:
                continue
            ops[side].append(B.window(o.get('end', 'strip'), middle(D, 2 if D > 7 else 1, b), zp))
    top = zp + H
    z1 = top + (par if floors == 1 or share < .98 else 0)
    pans = {'front': []}
    if o.get('entrywood', True):
        pans['front'].append({'u': ue - 1.0, 'v': zp + .02, 'w': 2.0, 'h': top - zp - .05, 'mat': acc, 'd': .03})
    volume(m, ring, zp, z1, s['wall'], ops, pans)
    M.plinth(m, s['plinth'], ring, zp, d=.015, cap=None)
    M.flat_roof(m, look, ring, z1, parapet=par + .12)
    f0, _ = side_frame(ring, 0)
    m.box(s.get('porch', 'trim:stone'), f0, ue - 1.1, ue + 1.1, 0, 1.5 + hang * .4, -1.2, zp - .01, skip='bd')
    if floors > 1:
        ln = A * share
        ux0, ux1 = (x0, x0 + ln) if left else (x1 - ln, x1)
        uy0, uy1 = y0 - hang, y1 - o.get('setback', 1.2)
        zt = zp + floors * H + par
        up = rect(ux0, ux1, uy0, uy1)
        UA, UD = ux1 - ux0, uy1 - uy0
        uo = {q: [] for q in SIDES}
        for fl in range(1, floors):
            zf = zp + fl * H
            nf = max(2, round(UA / 3.4))
            for b in range(nf):
                uo['front'].append(B.window(o.get('upfront', ('french', 'std'))[(b + fl) % len(o.get('upfront', ('french', 'std')))], middle(UA, nf, b), zf, UA / nf - .4))
                uo['back'].append(B.window('std', middle(UA, nf, b), zf, UA / nf - .4))
            for side in ('left', 'right'):
                uo[side].append(B.window(o.get('end', 'strip'), UD * .3, zf))
                if (side == 'left') != left and share < .9:
                    uo[side].append(B.window('slider', UD * .68, zf))      # out to the roof terrace
        volume(m, up, top + (0.0), zt, o.get('uppermat') or acc, uo)
        if hang:
            m.poly(look.get('soffit', 'trim:soffit_wood'), [(ux0, uy0, top), (ux0, y0, top), (ux1, y0, top), (ux1, uy0, top)])
        M.flat_roof(m, look, up, zt, parapet=par + .1)
        # the terrace on what the upper floor leaves free
        if share < .9 and o.get('roofterrace', True):
            t0, t1 = (ux1, x1) if left else (x0, ux0)
            g = [(t0 + .12, y0 + .12, z1 + .05), (t1 - .12, y0 + .12, z1 + .05)]
            M.railing(m, g, .75, s.get('guard', 'glass'), s['trim'])
            side = [(t1 - .12, y0 + .12, z1 + .05), (t1 - .12, y1 - .12, z1 + .05)] if left else [(t0 + .12, y1 - .12, z1 + .05), (t0 + .12, y0 + .12, z1 + .05)]
            M.railing(m, side, .75, s.get('guard', 'glass'), s['trim'])
        ring_top, zr = up, zt
    else:
        ring_top, zr = ring, z1
        M.canopy(m, f0, ue - 1.2, ue + 1.2, zp + 2.55, 1.1, look['trim'], t=.12)
    if o.get('tank'):                                   # the south's roofs: a tank, a stair's box, bars
        cx, cy = (ring_top[0][0] + ring_top[1][0]) / 2, (ring_top[1][1] + ring_top[2][1]) / 2
        if m.detail < 2:
            m.box(s['wall'], Frame(), cx - 1.3, cx + 1.3, cy + .2, cy + 2.4, zr - par - .1, zr + 1.9, skip='d')
            m.box(look['trim'], Frame(), cx - 1.45, cx + 1.45, cy + .05, cy + 2.55, zr + 1.9, zr + 2.02, skip='')
            m.tube(o['tank'], [(cx + 2.4, cy - .6, zr - par), (cx + 2.4, cy - .6, zr + .9)], .55, 10)
    if s.get('ac'):
        f, ln = side_frame(ring, 1)
        M.ac(m, f, ln * .5 - .4, zp + 2.2)
    if o.get('solar'):
        x, y = ring_top[0][0] + 1, ring_top[0][1] + 1.6
        M.solar(m, Frame((x, y, zr - par + .1), (1, 0, 0), (0, -math.sin(math.radians(20)), math.cos(math.radians(20))), (0, math.cos(math.radians(20)), math.sin(math.radians(20)))), o['solar'], 1)
    M.apron(m, ring, .7, s.get('pave', 'p:pave_square'))
    f2, ln = side_frame(ring, 2)
    terrace(m, s, f2, .3, min(ln - .3, 6.5), zp, 2.0, o.get('pergola', False))


# --- bungalow ---------------------------------------------------------------------------------
def bungalow(m, L, W, s, seed, o):
    """One storey under a wide roof; a corner of the plan is a covered terrace, another a garage."""
    look, B = s['look'], Bays(s, seed)
    eave, pitch, zp, H = o.get('eave', .8), o.get('pitch', 22), s.get('plinth_h', .3), o.get('storey', 2.95)
    x0, x1, y0, y1 = -L / 2 + eave, L / 2 - eave, -W / 2 + eave, W / 2 - eave
    A, D = x1 - x0, y1 - y0
    ze = zp + H
    tw, td = min(o.get('tw', 4.2), A * .36), min(o.get('td', 2.4), D * .32)
    # the plan without its corner: a ring of six, the terrace at the front right
    ring = [(x0, y0), (x1 - tw, y0), (x1 - tw, y0 + td), (x1, y0 + td), (x1, y1), (x0, y1)]
    acc = s.get('accent') or s['wall']
    F = A - tw
    gw = o.get('garage', 0)
    ops = {k: [] for k in range(6)}
    pan = {k: [] for k in range(6)}
    if gw:
        ops[0].append(B.garage(gw / 2 + .2, .1, gw - .8, 2.25))
        m.anchors.append({'kind': 'car', 'x': x0 + gw / 2 + .2, 'y': y0 - 3.0, 'z': .05, 'yaw': -90})
        m.box(s.get('pave', 'p:pave_square'), Frame(), x0 + .1, x0 + gw + .3, y0 - 3.4, y0, -1.2, .05, skip='d')
    free = F - gw
    n = max(1, round(free / 2.9))
    entry = 0 if o.get('entry') is None else o['entry'] % n
    for b in range(n):
        u = gw + free * (b + .5) / n
        if b == entry:
            ops[0].append(B.door(u, zp))
            ue = u
        else:
            ops[0].append(B.window(o.get('front', ('std',))[b % len(o.get('front', ('std',)))], u, zp, free / n - .3))
    pan[0].append({'u': max(.05, ue - 1.25), 'v': zp + .02, 'w': 2.5, 'h': H - .05, 'mat': acc, 'd': .035})
    ops[1].append(B.window('tall', td / 2, zp, td - .5))
    ops[2].append(B.window('slider', tw / 2, zp, tw - .6))
    pan[2].append({'u': .02, 'v': zp + .02, 'w': tw - .04, 'h': H - .04, 'mat': acc, 'd': .03})
    for b in range(2):
        ops[3].append(B.window('std', middle(D - td, 2, b), zp, (D - td) / 2 - .3))
        ops[5].append(B.window('small' if gw else 'std', middle(D, 2, b), zp, D / 2 - .3))
    nb = max(2, round(A / 3.3))
    for b in range(nb):
        ops[4].append(B.window(('std', 'slider')[b == 1], middle(A, nb, b), zp, A / nb - .3))
    volume(m, ring, zp, ze, s['wall'], ops, pan)
    M.plinth(m, s['plinth'], ring, zp, cap=s.get('plinthcap', s['trim']))
    if o.get('roof', 'hip') == 'hip':
        roof = M.hip_roof(m, look, x0, x1, y0, y1, ze, pitch, eave=eave)
        lid = ze + .02 - .18
    else:
        roof = M.gable_roof(m, look, x0, x1, y0, y1, ze, pitch, eave=eave, verge=.5)
        lid = ze
        rise = D / 2 * math.tan(math.radians(pitch))
        for a, b in (((x1, y0), (x1, y1)), ((x0, y1), (x0, y0))):
            M.wall(m, facade(a, b), [(0, ze), (D, ze), (D / 2, ze + rise)], o.get('gablemat') or acc)
    # the terrace under the roof's corner
    m.poly(look.get('soffit', 'trim:white'), [(x1 - tw, y0, lid + .001), (x1 - tw, y0 + td, lid + .001), (x1, y0 + td, lid + .001), (x1, y0, lid + .001)])
    m.box(s.get('deck', 'w:boards_vertical:deck'), Frame(), x1 - tw, x1, y0, y0 + td, -.4, zp - .015, skip='d')
    for px, py in ((x1 - .12, y0 + .12), (x1 - tw / 2, y0 + .12)):
        M.post(m, s.get('postmat', s['trim']), px, py, zp - .02, lid + .01, s.get('postw', .22), base=s.get('postbase'))
    m.box(s.get('postmat', s['trim']), Frame(), x1 - tw, x1 - .01, y0 + .02, y0 + .22, lid - .2, lid, skip='t')
    m.box(s.get('postmat', s['trim']), Frame(), x1 - .22, x1 - .02, y0 + .22, y0 + td, lid - .2, lid, skip='t')
    f0 = facade((x0, y0), (x1, y0))
    m.box(s.get('porch', 'trim:stone'), f0, ue - 1.1, ue + 1.1, 0, eave + .5, -1.2, zp - .01, skip='bd')
    M.steps(m, s.get('porch', 'trim:stone'), f0, ue - .9, ue + .9, zp - .01, max(1, round(zp / .165) - 1), d0=eave + .5)
    cx, cy = x0 + A * .4, y1 - D * .35
    if o.get('chimney', 1):
        M.chimney(m, s.get('chimney', 'w:brick_clinker'), cx, cy, .7, .55, roof.z_at(cx, cy) - .5, roof.ridge + .55, pot='trim:steel')
    if o.get('solar') and o.get('roof', 'hip') == 'hip':
        pass
    if s.get('ac'):
        f, ln = side_frame(ring, 3)
        M.ac(m, f, ln * .5 - .4, zp + 2.0)
    M.apron(m, ring, eave * .9, s.get('pave', 'p:pave_square'))
    return roof


PLANS = {'classic': classic, 'barn': barn, 'cube': cube, 'bungalow': bungalow}
