"""The feet and the balconies of blocks of flats: pieces the generator hangs on the walls it draws
(blockkit.lua). An entrance with its steps, canopy and door, a shop's front with a real window box
behind its glass, a flat turned office with its own stair, a cafe's tables, what stands along a wall,
a balcony a storey tall.

A piece stands against a wall that runs along x, its outside at -y (geo.facade), its middle at x = 0.
The ground is z = 0 for what stands on it; for a balcony z = 0 is its floor. Nothing is cut out of the
wall: a front has its own depth (a shop's glass stands .45 m before the wall, the goods at it).

m.anchors: 'sign' {x0, x1, z0, z1, out, ink} the face a name is lettered on by the generator, in the
place's own language; 'no' the same for an entrance's number; 'door' {x}: where people go in.
"""
import math

from .geo import Frame, add, dot, facade, mul, newell, sub, unit
from .modules import covering, gable_roof, pane, pick, quiet, ringface

FOOT = -1.3                      # how far a base goes down: the street leans


def F(w):
    return facade((-w / 2, 0.), (w / 2, 0.))


def anchor(m, kind, f, u0, u1, z0, z1, out, **more):
    a, b = f.at(u0, out, z0), f.at(u1, out, z1)
    m.anchors.append(dict({'kind': kind, 'x': a[0], 'y': a[1], 'x0': a[0], 'x1': b[0], 'z0': z0, 'z1': z1, 'out': out, 'yaw': 0.}, **more))


def solid(m, f, u0, u1, y0, y1, z):
    """A box a car meets: the piece's own mesh is only seen."""
    a, b = f.at(u0, y1, 0), f.at(u1, y0, 0)
    m.anchors.append({'kind': 'col', 'x': 0., 'y': 0., 'z': 0., 'yaw': 0., 'box': [a[0], a[1], b[0], b[1], z]})


# --- small things ------------------------------------------------------------------------------
def disc(m, mat, c, r, z0, z1, n=10, top=True, bottom=False):
    n = n if m.detail == 0 else max(5, n // 2)
    ring = [(c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    m.prism(mat, ring, c[2] + z0, c[2] + z1, top=None if top else False, bottom=mat if bottom else None)


def ball(m, mat, c, r, squash=1., n=9):
    """A clipped bush, a globe lamp."""
    n = {0: n, 1: 6, 2: 4}[m.detail]
    rows = {0: 5, 1: 3, 2: 2}[m.detail]
    def at(i, j):
        a, b = 2 * math.pi * i / n, math.pi * j / rows - math.pi / 2
        d = (math.cos(b) * math.cos(a), math.cos(b) * math.sin(a), math.sin(b))
        return (c[0] + d[0] * r, c[1] + d[1] * r, c[2] + d[2] * r * squash), d
    for j in range(rows):
        for i in range(n):
            q = [at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)]
            pts = [p for p, _ in q]
            if j == 0:
                q, pts = q[1:], pts[1:]
            elif j == rows - 1:
                q, pts = q[:3], pts[:3]
            m.poly(mat, pts, [(.1 + .2 * (i + s), .1 + .2 * (j + t)) for s, t in ((0, 0), (1, 0), (1, 1), (0, 1))][:len(pts)], [d for _, d in q])


def tubes(m, mat, paths, r, sides=6):
    if m.detail == 2:
        return
    for p in paths:
        m.tube(mat, p, r, sides, caps=False)


@quiet
def rails(m, path, h=.92, mat='trim:steel', mid=1, r=.021):
    """A handrail of pipes along the feet of a path."""
    if m.detail == 2:
        return
    top = [add(p, (0, 0, h)) for p in path]
    m.tube(mat, top, r, 7, caps=True)
    for k in range(1, mid + 1):
        m.tube(mat, [add(p, (0, 0, h * k / (mid + 1))) for p in path], r * .62, 5, caps=False)
    for p in path:
        m.tube(mat, [add(p, (0, 0, -.05)), add(p, (0, 0, h))], r * .9, 6, caps=False)


def flight(m, mat, f, u0, u1, d, L, n, tread=.32, edge=None):
    """A landing `d` deep at height L and n steps before it, down into the ground."""
    m.box(mat, f, u0, u1, 0, d, FOOT, L, skip='bd')
    rise = L / (n + 1)
    for k in range(n):
        m.box(mat, f, u0, u1, d + tread * k, d + tread * (k + 1), FOOT, L - rise * (k + 1), skip='bd')
    if edge and m.detail == 0:
        for k in range(n + 1):
            z = L - rise * k
            y = d + tread * k
            m.box(edge, f, u0 + .02, u1 - .02, y - .055, y + .004, z - .03, z + .004, skip='bd')
    return d + tread * n


def ramp(m, mat, f, u0, u1, y0, y1, L, rail='trim:steel', low='l'):
    """A ramp along the wall from the landing's side down to the ground."""
    a, b = (0, L) if low == 'l' else (L, 0)
    p = f.at
    m.quad(mat, p(u0, y1, a + .01), p(u1, y1, b + .01), p(u1, y0, b + .01), p(u0, y0, a + .01))
    m.quad(mat, p(u0, y1, FOOT), p(u1, y1, FOOT), p(u1, y1, b + .01), p(u0, y1, a + .01))
    if rail:
        for y in (y0 + .06, y1 - .06):
            path = [p(u0 + .1, y, a + (b - a) * .1 / (u1 - u0)), p((u0 + u1) / 2, y, (a + b) / 2), p(u1 - .05, y, b)]
            rails(m, path, .88, rail)


def lampbox(m, f, u, z, d, w=.3, mat='trim:lamp'):
    m.box(mat, f, u - w / 2, u + w / 2, d - .02, d + .04, z, z + .07, skip='b')


@quiet
def fan(m, f, u, z, old=False, d=.34):
    """An air conditioner's box on its brackets."""
    if m.detail == 2:
        return
    m.box('trim:white', f, u, u + .84, d - .26, d, z, z + .56, skip='b')
    m.card('shop:acold' if old else 'open:ac', f, u + .01, z + .01, u + .83, z + .55, d + .003)
    if m.detail == 0:
        for x in (u + .12, u + .7):
            m.box('trim:graphite', f, x, x + .04, 0, d - .04, z - .05, z, skip='b')


def framed(m, picture, f, u0, z0, u1, z1, d, frame='trim:alu', t=.04, flip=False):
    """A picture in a frame: a poster's case, a plate, a slate."""
    if m.detail == 0:
        m.box(frame, f, u0 - t, u1 + t, 0 if d < .2 else d - .06, d, z0 - t, z1 + t, skip='b')
    m.card(picture, f, u0, z0, u1, z1, d + .004, flip=flip)


def tub(m, f, u, y, w=.5, h=.5, mat='trim:anthracite', kind='ball', r=.34):
    """A planter with clipped box in it."""
    m.box(mat, f, u - w / 2, u + w / 2, y - w / 2, y + w / 2, -.05, h, skip='d')
    if m.detail == 0:
        m.box('trim:soil', f, u - w / 2 + .03, u + w / 2 - .03, y - w / 2 + .03, y + w / 2 - .03, h - .01, h + .006, skip='lrfbd')
    c = f.at(u, y, h)
    if kind == 'ball':
        if m.detail == 0:
            m.tube('trim:wood_dark', [c, add(c, (0, 0, .4))], .025, 5, caps=False)
        ball(m, 'trim:plant', add(c, (0, 0, .3 + r)), r)
    elif kind == 'low':
        ball(m, 'trim:plant', add(c, (0, 0, .06)), w * .56, .62)
    else:                                                       # a cone
        n = 9 if m.detail == 0 else 5
        ring = [(c[0] + w * .46 * math.cos(2 * math.pi * k / n), c[1] + w * .46 * math.sin(2 * math.pi * k / n), c[2]) for k in range(n)]
        for k in range(n):
            a, b = ring[k], ring[(k + 1) % n]
            m.poly('trim:plant', [a, b, (c[0], c[1], c[2] + 1.15)], [(0, 0), (.3, 0), (.15, 1)])


def trough(m, f, u0, u1, y0, y1, h=.45, mat='trim:anthracite'):
    """A long planter with a hedge."""
    m.box(mat, f, u0, u1, y0, y1, -.05, h, skip='d')
    n = max(1, round((u1 - u0) / .55)) if m.detail == 0 else 1
    for k in range(n):
        a, b = u0 + .04 + (u1 - u0 - .08) * k / n, u0 + .04 + (u1 - u0 - .08) * (k + 1) / n
        t = .34 + .06 * ((k * 7) % 3)
        m.box('trim:plant', f, a - .01, b + .01, y0 + .03 - .02 * (k % 2), y1 - .03 + .02 * ((k + 1) % 2), h, h + t, skip='d')


def bench(m, f, u0, u1, y, back=True, wood='trim:wood', leg='trim:graphite'):
    """A bench with its back to the wall, its seat's middle at y."""
    n = 4 if m.detail == 0 else 1
    for k in range(n):
        a = y - .2 + .42 * k / n
        m.box(wood, f, u0, u1, a, a + .42 / n - (.02 if n > 1 else 0), .42, .455, skip='')
    if back:
        for k in range(2 if m.detail == 0 else 1):
            m.box(wood, f, u0, u1, y - .27 - .02 * k, y - .24 - .02 * k, .58 + .15 * k, .69 + .15 * k + (.13 if m.detail else 0))
    if m.detail < 2:
        for u in (u0 + .15, u1 - .15):
            m.box(leg, f, u - .03, u + .03, y - .2, y + .2, 0, .42, skip='d')
            if back:
                m.box(leg, f, u - .03, u + .03, y - .29, y - .24, 0, .86, skip='d')


def bin_(m, f, u, y, mat='trim:graphite', h=.85, r=.2):
    disc(m, mat, f.at(u, y, 0), r, .04, h, 9)
    if m.detail == 0:
        disc(m, 'trim:steel', f.at(u, y, 0), r + .02, h, h + .04, 9)


# --- doors and glass ----------------------------------------------------------------------------
def leafset(m, f, u, z, w, h, d, leaf, frame, double=False, side=0., top=0., glass='open:glass_dark1', pull=False, flip=False, fw=.07):
    """A door in its frame standing `d` out of the wall: one or two leaves, a light beside, one over."""
    p = f.at
    if m.detail == 2:
        m.card(leaf, f, u, z, u + w, z + h, d + .02)
        return
    near = m.detail == 0
    x0, x1, y1 = u + side, u + w, z + h - top
    if near:
        ringface(m, frame, f, u, z - fw, u + w, z + h, fw, d + .06, d, 0)
    else:
        m.box(frame, f, u, u + w, 0, d + .015, z, z + h, skip='bd')
    a, b = x0 + (fw if not side else fw * .5), x1 - fw
    t = y1 - (fw if not top else 0)
    if double:
        mid = (a + b) / 2
        m.card(leaf, f, a, z, mid - .005, t, d + .02, flip=not flip)
        m.card(leaf, f, mid + .005, z, b, t, d + .02, flip=flip)
        if near:
            m.box(frame, f, mid - .02, mid + .02, d + .02, d + .035, z, t, skip='bdt')
    else:
        m.card(leaf, f, a, z, b, t, d + .02, flip=flip)
    if side:
        if near:
            m.box(frame, f, x0 - fw * .5, x0 + fw * .5, d, d + .055, z, z + h - fw, skip='bdt')
        pane(m, glass, f, u + fw, z + .02, x0 - fw * .5, y1 - .03, d + .018, (u, z, x0, y1))
        if near:
            m.box(frame, f, u + fw, x0 - fw * .5, d + .018, d + .05, z, z + .22, skip='bdlr')
    if top:
        if near:
            m.box(frame, f, u + fw, u + w - fw, d, d + .055, y1 - .03, y1 + .03, skip='blr')
        pane(m, glass, f, u + fw, y1 + .03, u + w - fw, z + h - fw, d + .018, (u, y1, u + w, z + h))
    if pull and near:
        for x in ([(a + b) / 2 - .1, (a + b) / 2 + .1] if double else [b - .12 if not flip else a + .12]):
            m.tube('trim:steel', [p(x, d + .09, z + .75), p(x, d + .09, z + 1.45)], .016, 6)
            for q in (z + .82, z + 1.38):
                m.tube('trim:steel', [p(x, d + .02, q), p(x, d + .09, q)], .01, 4, caps=False)


def fill(m, picture, f, u0, z0, u1, z1, d, aspect=4 / 3):
    """A picture of goods over an opening, cut to its shape and not drawn out; its foot stays."""
    a = (u1 - u0) / (z1 - z0)
    du, dv = min(1., a / aspect), min(1., aspect / a)
    s0, s1 = .5 - du / 2, .5 + du / 2
    m.quad(picture, f.at(u0, d, z0), f.at(u1, d, z0), f.at(u1, d, z1), f.at(u0, d, z1), [(s0, 0), (s1, 0), (s1, dv), (s0, dv)])


def vitrine(m, f, u0, u1, z0, z1, front, picture, frame, back=.04, bars=1, transom=0., inside='trim:cream', sill='trim:wood', fw=.055):
    """A shop's window: a frame at `front`, and behind it a box as deep as the front stands out of
    the wall, the goods at its back. Bars: the panes side by side."""
    if m.detail == 2:
        fill(m, picture, f, u0, z0, u1, z1, front)
        return
    p = f.at
    if m.detail == 1:
        fill(m, picture, f, u0, z0, u1, z1, front - .06)
        for a, b, c, d in ((u0, u1, z0, z0 + fw), (u0, u1, z1 - fw, z1), (u0, u0 + fw, z0, z1), (u1 - fw, u1, z0, z1)):
            m.quad(frame, p(a, front, c), p(b, front, c), p(b, front, d), p(a, front, d))
        return
    fill(m, picture, f, u0, z0, u1, z1, back)
    m.quad(inside, p(u0, front, z0), p(u0, back, z0), p(u0, back, z1), p(u0, front, z1))
    m.quad(inside, p(u1, back, z0), p(u1, front, z0), p(u1, front, z1), p(u1, back, z1))
    m.quad(inside, p(u0, back, z1), p(u1, back, z1), p(u1, front, z1), p(u0, front, z1))
    m.quad(sill, p(u0, front, z0), p(u1, front, z0), p(u1, back, z0), p(u0, back, z0))
    ringface(m, frame, f, u0, z0, u1, z1, fw, front, front - .05)
    for k in range(1, bars):
        x = u0 + (u1 - u0) * k / bars
        m.box(frame, f, x - .025, x + .025, front - .05, front - .004, z0 + fw, z1 - fw, skip='td')
    if transom:
        m.box(frame, f, u0 + fw, u1 - fw, front - .05, front - .003, z1 - transom - .025, z1 - transom + .025, skip='lr')


@quiet
def awning(m, f, u0, u1, z, y, reach=1.0, drop=.42, colours=('trim:awn_red', 'trim:awn_beige'), step=.28, valance=.2, rods=True):
    """A cloth on arms, striped, with a scalloped edge."""
    p = f.at
    n = max(1, round((u1 - u0) / step)) if m.detail < 2 else 1
    for k in range(n):
        a, b = u0 + (u1 - u0) * k / n, u0 + (u1 - u0) * (k + 1) / n
        mat = colours[k % len(colours)]
        top = [p(a, y + reach, z - drop), p(b, y + reach, z - drop), p(b, y, z), p(a, y, z)]
        m.poly(mat, top)
        if m.detail < 2:
            m.poly(mat, [add(q, (0, 0, -.012)) for q in reversed(top)])
        lip = [p(a, y + reach, z - drop - valance * .72), p((a + b) / 2, y + reach, z - drop - valance), p(b, y + reach, z - drop - valance * .72),
               p(b, y + reach, z - drop), p(a, y + reach, z - drop)]
        if m.detail:
            lip = [lip[0], lip[2], lip[3], lip[4]]
        m.poly(mat, lip)
        if m.detail == 0:
            m.poly(mat, [add(q, mul(f.y, -.01)) for q in reversed(lip)])
    if rods and m.detail == 0:
        for u in (u0 + .04, u1 - .04):
            m.tube('trim:alu', [p(u, y, z - drop - .1), p(u, y + reach - .02, z - drop - .02)], .014, 5)
    for u, face in ((u0, -1), (u1, 1)):
        if m.detail == 2:
            break
        tri = [p(u, y, z), p(u, y, z - drop), p(u, y + reach, z - drop)]
        for q in (tri, tri[::-1]):
            m.poly(colours[0], q)


@quiet
def blade(m, f, u, z, sign, y0=.1, size=.62, t=.13, frame='trim:black', arm=True):
    """A sign that stands out of the wall across the footpath, the same on both its faces."""
    if arm and m.detail == 0:
        m.box(frame, f, u - .02, u + .02, 0, y0 + size, z + size + .04, z + size + .08, skip='b')
        for y in (y0 + .1, y0 + size - .1):
            m.box(frame, f, u - .012, u + .012, y - .012, y + .012, z + size, z + size + .05, skip='td')
    m.box(frame, f, u - t / 2, u + t / 2, y0, y0 + size, z, z + size, skip='')
    p = f.at
    for s in (-1, 1):
        x = u + s * (t / 2 + .004)
        q = [p(x, y0 + .025, z + .025), p(x, y0 + size - .025, z + .025), p(x, y0 + size - .025, z + size - .025), p(x, y0 + .025, z + size - .025)]
        uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
        n = mul(f.x, s)
        if dot(newell(q), n) < 0:
            q, uv = q[::-1], uv[::-1]
        if s < 0:                                               # the picture reads the right way from either side
            uv = [(1 - a, b) for a, b in uv]
        m.poly(sign, q, uv)


@quiet
def crossign(m, f, u, z, y0=.12, size=.72, t=.16):
    """A pharmacy's green cross on its arm."""
    m.box('trim:steel', f, u - .02, u + .02, 0, y0 + .1, z + size * .45, z + size * .55, skip='b')
    a, b = size * .34, size * .66
    for y1, y2, z1, z2 in ((a, b, 0, size), (0, a, a, b), (b, size, a, b)):
        m.box('trim:sign_green', f, u - t / 2, u + t / 2, y0 + y1, y0 + y2, z + z1, z + z2, skip='')
    if m.detail == 0:
        for s in (-1, 1):
            x0, x1 = (u + t / 2, u + t / 2 + .012) if s > 0 else (u - t / 2 - .012, u - t / 2)
            for y1, y2, z1, z2 in ((a + .05, b - .05, .06, size - .06), (.06, a + .05, a + .05, b - .05), (b - .05, size - .06, a + .05, b - .05)):
                m.box('trim:lamp', f, x0, x1, y0 + y1, y0 + y2, z + z1, z + z2)


@quiet
def goosenecks(m, f, u0, u1, z, y, n, mat='trim:black'):
    if m.detail == 2:
        return
    for k in range(n):
        u = u0 + (u1 - u0) * (k + .5) / n
        p = f.at
        m.tube(mat, [p(u, y - .02, z), p(u, y + .12, z + .2), p(u, y + .34, z + .22), p(u, y + .46, z + .1)], .012, 5, caps=False)
        c = p(u, y + .48, 0)
        ring = lambda r, h: [(c[0] + r * math.cos(2 * math.pi * j / 8), c[1] + r * math.sin(2 * math.pi * j / 8), h) for j in range(8)]
        a, b = ring(.12, z + .02), ring(.035, z + .12)
        for j in range(8):
            i = (j + 1) % 8
            m.quad(mat, a[j], a[i], b[i], b[j])
        m.poly('trim:lamp', a[::-1])


# --- canopies -----------------------------------------------------------------------------------
def slabcanopy(m, f, u0, u1, z, d, t=.18, mat='trim:concrete', lip=None, soffit=None):
    m.box(mat, f, u0, u1, 0, d, z, z + t, skip='b', mats={'d': soffit} if soffit else None)
    if lip and m.detail < 2:
        m.box(lip, f, u0 - .03, u1 + .03, d, d + .035, z - .03, z + t + .05, skip='b')
        m.box(lip, f, u0 - .035, u0, 0, d + .03, z - .03, z + t + .05, skip='b')
        m.box(lip, f, u1, u1 + .035, 0, d + .03, z - .03, z + t + .05, skip='b')


def boxcanopy(m, f, u0, u1, z, d, t=.3, skin='trim:anthracite', soffit='trim:soffit_wood', light=True):
    """A flat box of panels, boarded and lit under."""
    m.box(skin, f, u0, u1, 0, d, z, z + t, skip='b', mats={'d': soffit})
    if light and m.detail == 0:
        with m(quiet=True):
            for a in (.3, .7):
                y = d * a
                m.box('trim:lamp', f, u0 + .25, u1 - .25, y - .025, y + .025, z - .008, z + .01, skip='tb')


def gablecanopy(m, f, w, u0, u1, z, d, cover='r:metal_tile:choco', trim='trim:brown', post=False, pitch=28):
    """A little roof of its own over a door, on struts or posts."""
    look = {'roof': cover, 'trim': trim, 'verge': trim, 'soffit': 'trim:soffit_wood', 'profile': None, 'nogutter': True, 'ridge': cover}
    x0, x1 = u0 - w / 2, u1 - w / 2
    gable_roof(m, look, x0, x1, -d, 0., z, pitch, eave=.12, verge=.04, axis='y', t=.09, gutters=False, pipes=False)
    front = [(x0, -d, z), (x1, -d, z), ((x0 + x1) / 2, -d, z + (x1 - x0) / 2 * math.tan(math.radians(pitch)))]
    m.poly('trim:soffit_wood', front)
    m.poly('trim:soffit_wood', front[::-1])
    for u in (u0 + .06, u1 - .06):
        m.box(trim, f, u - .05, u + .05, 0, d, z - .1, z, skip='b')
        if post:
            m.box(trim, f, u - .05, u + .05, d - .12, d - .02, -.1, z - .1, skip='td')
        elif m.detail < 2:
            m.tube(trim, [f.at(u, .03, z - .85), f.at(u, d - .15, z - .08)], .035, 4, caps=False)


def arccanopy(m, f, u0, u1, z, d, rise=.38, sheet='guard', mat='trim:graphite'):
    """Bent polycarbonate on steel ribs."""
    n = 8 if m.detail == 0 else 4
    mid, half = (u0 + u1) / 2, (u1 - u0) / 2
    at = lambda k, y, o=0.: f.at(mid - half * math.cos(math.pi * k / n), y, z + rise * math.sin(math.pi * k / n) + o)
    for k in range(n):
        q = [at(k, d), at(k + 1, d), at(k + 1, 0), at(k, 0)]
        m.poly(sheet, q)
        m.poly(sheet, [add(p, (0, 0, -.01)) for p in reversed(q)])
    if m.detail < 2:
        for y in (.05, d * .5, d - .02):
            m.tube(mat, [at(k, y, -.02) for k in range(n + 1)], .02, 5)
        for u in (u0, u1):
            m.tube(mat, [f.at(u, 0, z - .01), f.at(u, d, z - .01)], .025, 5)
            m.tube(mat, [f.at(u, .02, z - .6), f.at(u, d * .8, z - .02)], .016, 4, caps=False)


# --- an entrance ----------------------------------------------------------------------------------
def entrance(m, s):
    """A stair's way in. s: w the piece's width, L the door's floor over the ground, n steps, deep the
    landing; leaf, frame, dw, dh, double, side, top: the door; portal {'mat', 'w', 'd', 'h'} the
    cladding round it; canopy (kind, more); cheeks: side walls; rail, ramp ('l' / 'r'); fittings: words."""
    w = s['w']
    f = F(w)
    c = w / 2
    L, n, deep = s.get('L', .32), s.get('n', 1), s.get('deep', 1.5)
    dw, dh = s.get('dw', 1.25), s.get('dh', 2.25)
    stone = s.get('step', 'trim:concrete')
    fit = s.get('fit', '')
    half = s.get('land', w) / 2                                 # of the landing
    if s.get('flat'):
        L, n = .05, 0
        m.box(stone, f, c - dw / 2 - .25, c + dw / 2 + .25, 0, .42, FOOT, L, skip='bd')
        out = .42
    else:
        out = flight(m, stone, f, c - half, c + half, deep, L, n, edge=s.get('edge'))
    if L > .1:
        solid(m, f, c - half, c + half, 0, deep, L)
        if n > 1:
            solid(m, f, c - half, c + half, deep, out - .32, L - L / (n + 1))
    # the cladding round the door
    P = s.get('portal')
    d = .05
    if P:
        pw, pd, ph = P.get('w', .4), P.get('d', .16), P.get('h', dh + L + .45)
        a, b = c - dw / 2 - pw, c + dw / 2 + pw
        m.box(P['mat'], f, a, c - dw / 2, 0, pd, FOOT, ph, skip='bd')
        m.box(P['mat'], f, c + dw / 2, b, 0, pd, FOOT, ph, skip='bd')
        m.box(P['mat'], f, c - dw / 2, c + dw / 2, 0, pd, L + dh, ph, skip='bt')
        if P.get('cap'):
            m.box(P['cap'], f, a - .06, b + .06, 0, pd + .08, ph, ph + .1, skip='b')
        if P.get('pediment'):
            z, t = ph + .1, P['pediment']
            tri = [f.at(a - .06, pd + .06, z), f.at(b + .06, pd + .06, z), f.at(c, pd + .06, z + t)]
            m.poly(P['mat'], tri)
            for p, q in ((tri[1], tri[2]), (tri[2], tri[0])):
                m.quad(P['cap'] or P['mat'], add(p, mul(f.y, .05)), add(q, mul(f.y, .05)), add(q, mul(f.y, -pd - .06)), add(p, mul(f.y, -pd - .06)))
        if P.get('columns') and m.detail < 2:
            for u in (a + pw / 2, b - pw / 2):
                disc(m, P['columns'], f.at(u, deep - .25, 0), .14, L, ph - .02, 12, top=False)
                m.box(P['columns'], f, u - .2, u + .2, deep - .45, deep - .05, L, L + .12, skip='d')
                m.box(P['columns'], f, u - .19, u + .19, deep - .44, deep - .06, ph - .14, ph, skip='t')
    if s.get('arch'):                                           # a round head of stone over the door
        r, z, k0 = dw / 2, L + dh, 9 if m.detail == 0 else 5
        for k in range(k0):
            a0, a1 = math.pi * k / k0, math.pi * (k + 1) / k0
            at = lambda a, q, y: f.at(c - q * math.cos(a), y, z + q * math.sin(a))
            m.quad(s['arch'], at(a0, r + .3, .16), at(a0, r, .16), at(a1, r, .16), at(a1, r + .3, .16))
            m.quad(s['arch'], at(a1, r + .3, 0), at(a0, r + .3, 0), at(a0, r + .3, .16), at(a1, r + .3, .16))
            m.quad(s['arch'], at(a0, r, 0), at(a1, r, 0), at(a1, r, .16), at(a0, r, .16))
            m.poly('open:glass_dark1', [f.at(c, .05, z), at(a1, r, .05), at(a0, r, .05)], [(.5, 0), (.5 - .5 * math.cos(a1), .5 * math.sin(a1)), (.5 - .5 * math.cos(a0), .5 * math.sin(a0))])
        for u in (c - r - .3, c + r):
            m.box(s['arch'], f, u, u + .3, 0, .16, FOOT, z, skip='bd')
    leafset(m, f, c - dw / 2, L, dw, dh, d, 'shop:' + s['leaf'] if ':' not in s['leaf'] else s['leaf'], s['frame'], s.get('double', False), s.get('sidelight', 0),
            s.get('top', 0), glass=s.get('glass', 'open:glass_dark1'), pull=s.get('pull', False), flip=s.get('flip', False))
    # the cheeks: walls at both sides of the landing
    K = s.get('cheeks')
    if K:
        kh = K.get('h', 2.6 + L)
        for u in (c - half - K['t'], c + half):
            m.box(K['mat'], f, u, u + K['t'], 0, K.get('d', deep), FOOT, kh, skip='bd')
            solid(m, f, u, u + K['t'], 0, K.get('d', deep), 2.5)
            if K.get('cap'):
                m.box(K['cap'], f, u - .03, u + K['t'] + .03, 0, K.get('d', deep) + .04, kh, kh + .05, skip='b')
    # the canopy
    kind, *more = s.get('canopy', ('none',))
    o = dict(more[0]) if more else {}
    z, reach, cw = o.pop('z', L + dh + .3), o.pop('d', deep + .1), o.pop('w', w) / 2
    if kind == 'slab':
        slabcanopy(m, f, c - cw, c + cw, z, reach, **o)
    elif kind == 'box':
        boxcanopy(m, f, c - cw, c + cw, z, reach, **o)
        if not o.get('light') is False:
            anchor(m, 'no', f, c - .5, c + .5, z + .04, z + .26, reach + .012, ink='light')
    elif kind == 'gable':
        gablecanopy(m, f, w, c - cw, c + cw, z, reach, **o)
    elif kind == 'arc':
        arccanopy(m, f, c - cw, c + cw, z, reach, **o)
    elif kind == 'glass':
        m.box('guard', f, c - cw, c + cw, .03, reach, z, z + .025)
        m.box('trim:steel', f, c - cw, c + cw, reach - .02, reach + .015, z - .02, z + .045)
        if m.detail < 2:
            for u in (c - cw + .2, c + cw - .2):
                m.tube('trim:steel', [f.at(u, .02, z + .7), f.at(u, reach - .15, z + .03)], .013, 5, caps=False)
                m.box('trim:steel', f, u - .015, u + .015, .02, reach - .02, z - .05, z, skip='b')
    elif kind == 'tunnel':                                      # a New York awning down to the kerb's side
        mat = o.get('mat', 'trim:awn_green')
        p = f.at
        ridge, eave = z + .55, z
        for a, b, za, zb in ((c - cw, c, eave, ridge), (c, c + cw, ridge, eave)):
            q = [p(a, reach, za), p(b, reach, zb), p(b, 0, zb), p(a, 0, za)]
            m.poly(mat, q)
            m.poly(mat, [add(t, (0, 0, -.015)) for t in reversed(q)])
        for y, side in ((reach, 1),):
            q = [p(c - cw, y, eave - .22), p(c + cw, y, eave - .22), p(c + cw, y, eave), p(c, y, ridge), p(c - cw, y, eave)]
            m.poly(mat, q)
            m.poly(mat, [add(t, mul(f.y, -.01)) for t in reversed(q)])
        for u, r in ((c - cw, 1), (c + cw, -1)):
            q = [p(u, 0, eave - .22), p(u, reach, eave - .22), p(u, reach, eave), p(u, 0, eave)]
            m.poly(mat, q)
            m.poly(mat, q[::-1])
            m.tube('trim:brass', [p(u + r * .04, reach - .06, -.05), p(u + r * .04, reach - .06, eave)], .028, 7, caps=False)
        anchor(m, 'no', f, c - .5, c + .5, eave - .02, eave + .3, reach + .012, ink='light')
    if s.get('posts') and m.detail < 2:
        for u in (c - cw + .12, c + cw - .12):
            m.tube(s['posts'], [f.at(u, reach - .14, -.1), f.at(u, reach - .14, z)], .045, 8, caps=False)
    # rails and a ramp
    if s.get('rail') and L > .1 and not s.get('flat'):
        for u, side in ((c - half + .06, 'l'), (c + half - .06, 'r')):
            if s.get('ramp') == side:
                continue
            rails(m, [f.at(u, .12, L), f.at(u, deep - .05, L)] + ([f.at(u, out - .05, L / (n + 1))] if n else []), .92, s['rail'], s.get('mid', 1))
    if s.get('ramp') and not s.get('flat'):
        long = max(1.4, L * 7)
        a, b = (c - half - long, c - half) if s['ramp'] == 'l' else (c + half, c + half + long)
        ramp(m, stone, f, a, b, .25, 1.3, L, s.get('rail') or 'trim:steel', s['ramp'])
    # fittings
    if 'intercom' in fit:
        u = c + dw / 2 + .12
        m.box('trim:steel', f, u, u + .16, 0, (P['d'] if P else 0) + .03, L + 1.3, L + 1.62, skip='b')
        m.card('shop:intercom', f, u + .01, L + 1.31, u + .15, L + 1.61, (P['d'] if P else 0) + .034)
    if 'lamp' in fit:
        lampbox(m, f, c, L + dh + .12, (P['d'] if P else 0) + .03)
    if 'lantern' in fit and m.detail < 2:
        for u in ((c - dw / 2 - .34, c + dw / 2 + .34) if 'lanterns' in fit else (c + dw / 2 + .34,)):
            z0 = L + 1.95
            y = (P['d'] if P else 0)
            m.box('trim:black', f, u - .02, u + .02, y, y + .12, z0 + .1, z0 + .14, skip='b')
            m.box('trim:lamp', f, u - .06, u + .06, y + .06, y + .18, z0 - .04, z0 + .18, skip='')
            m.box('trim:black', f, u - .08, u + .08, y + .04, y + .2, z0 + .18, z0 + .22, skip='')
    if 'number' in fit:
        on = P and P.get('w', .4) >= .5
        u = c - dw / 2 - (P.get('w', .4) / 2 + .14 if on else (P.get('w', .4) if P else .1) + .42)
        y = P['d'] if on else 0
        m.box('trim:sign_blue', f, u - .05, u + .33, 0, y + .02, L + 1.75, L + 2.0, skip='b')
        anchor(m, 'no', f, u - .04, u + .32, L + 1.77, L + 1.98, y + .026, ink='light')
    if 'board' in fit:                                          # the notices of the house
        u = c - half + .08 if half > dw / 2 + 1 else c - dw / 2 - 1.05
        framed(m, 'shop:mail1' if 'mail' in fit else 'trim:cream', f, u, L + 1.05, u + .62, L + 1.75, .06)
        if 'mail' not in fit and m.detail == 0:
            for k, (x, y, a, b) in enumerate(((.05, .38, .2, .27), (.29, .3, .28, .34), (.08, .05, .18, .25), (.34, .06, .22, .16))):
                m.box(('trim:white', 'trim:sign_yellow', 'trim:white', 'trim:mint')[k], f, u + x, u + x + a, .062, .068, L + 1.08 + y, L + 1.08 + y + b, skip='b')
    if 'cctv' in fit and m.detail == 0:
        u = c + cw - .3 if kind == 'box' else c + dw / 2 + .5
        m.box('trim:white', f, u - .04, u + .04, .02, .28, L + dh + .1, L + dh + .18, skip='')
    if 'bench' in fit:
        for u in ((c - half - 1.75, c + half + .35) if 'benches' in fit else (c + half + .35,)):
            if s.get('ramp') and ((u < c) == (s['ramp'] == 'l')):
                continue
            bench(m, f, u, u + 1.4, .75 if s.get('flat') else 1.0)
    if 'bin' in fit:
        bin_(m, f, c + half + .15 if s.get('ramp') != 'r' else c - half - .2, deep * .9)
    if 'tubs' in fit:
        for u in (c - half - .35, c + half + .35):
            if not (s.get('ramp') and ((u < c) == (s['ramp'] == 'l'))):
                tub(m, f, u, .42, .5, .52, s.get('tub', 'trim:anthracite'), s.get('topiary', 'ball'))
    if 'grate' in fit and m.detail == 0 and not s.get('flat'):
        m.box('trim:rubber', f, c - dw / 2, c + dw / 2, .2, .8, L, L + .012, skip='bd')
    anchor(m, 'door', f, c, c, L, L, out)


def vestibule(m, s):
    """A glazed box before the stair's door: renewed blocks and new ones have it."""
    w, d, L = s['w'], s.get('d', 1.7), s.get('L', .32)
    f = F(w)
    frame, H = s.get('frame', 'trim:anthracite'), s.get('h', 2.55)
    out = flight(m, s.get('step', 'trim:stone'), f, -.25, w + .25, d + .75, L, s.get('n', 1), edge=s.get('edge'))
    z = L + H
    solid(m, f, 0, w, 0, d, 2.5)
    solid(m, f, -.25, w + .25, d, d + .75, L)
    # three glazed sides
    sides = [(Frame(f.at(0, 0, 0), f.y, mul(f.x, -1)), d), (Frame(f.at(0, d, 0), f.x, f.y), w), (Frame(f.at(w, d, 0), mul(f.y, -1), f.x), d)]
    dw = 1.5 if w > 2.8 else 1.1
    for k, (g, n) in enumerate(sides):
        if k == 1:
            a, b = (n - dw) / 2, (n + dw) / 2
            spans = [(0, a), (b, n)]
            leafset(m, g, a, L, dw, H, 0., 'shop:alu2', frame, double=dw > 1.3, top=.35, pull=True, glass='open:glass_office')
        else:
            spans = [(0, n)] if k == 0 else [(0, n)]
        for a, b in spans:
            if b - a < .15:
                continue
            x0, x1 = (a, b)
            if k == 0:
                x0, x1 = n - b, n - a
            if m.detail == 0:
                ringface(m, frame, g, x0, L, x1, z, .055, .05, 0, -.02)
                m.box(frame, g, x0 + .05, x1 - .05, 0, .045, L + .85, L + .9, skip='blr')
            pane(m, 'open:glass_office', g, x0 + (.05 if m.detail == 0 else 0), L + (.05 if m.detail == 0 else 0), x1 - (.05 if m.detail == 0 else 0), z - (.05 if m.detail == 0 else 0), .012, (x0, L, x1, z))
    m.box(s.get('roof', 'trim:anthracite'), f, -.15, w + .15, 0, d + .5, z, z + .26, skip='b', mats={'d': 'trim:soffit_wood'})
    if m.detail == 0:
        with m(quiet=True):
            m.box('trim:lamp', f, .3, w - .3, d + .2, d + .25, z - .008, z + .01, skip='tb')
    anchor(m, 'no', f, w / 2 - .5, w / 2 + .5, z + .03, z + .23, d + .512, ink='light')
    for u in (-.05, w + .05):
        if s.get('rail'):
            rails(m, [f.at(u, .1, L), f.at(u, d + .7, L), f.at(u, out - .05, L / 2)], .92, s['rail'])
    if 'tubs' in s.get('fit', ''):
        for u in (-.65, w + .65):
            tub(m, f, u, d * .7, .55, .55, 'trim:anthracite', 'ball')
    anchor(m, 'door', f, w / 2, w / 2, L, L, out)


def stoop(m, s):
    """A flight of stone up to a raised door between iron rails, the cellar's area beside it."""
    w, L, n = s['w'], s['L'], s['n']
    f = F(w)
    c = s.get('at', w / 2)
    sw = s.get('sw', 1.7) / 2
    d = s.get('deep', 1.0)
    stone, iron = s.get('step', 'trim:stone'), s.get('rail', 'trim:black')
    out = flight(m, stone, f, c - sw, c + sw, d, L, n, tread=.29)
    solid(m, f, c - sw - .16, c + sw + .16, 0, d, L)
    solid(m, f, c - sw - .16, c + sw + .16, d, d + .29 * n * .55, L * .55)
    for u in (c - sw - .16, c + sw):                            # the string walls
        m.box(stone, f, u, u + .16, 0, d, FOOT, L + .1, skip='bd')
        for k in range(n):
            y = d + .29 * k
            m.box(stone, f, u, u + .16, y, y + .29, FOOT, L - L / (n + 1) * k + .02, skip='bd')
    if m.detail < 2:
        for u in (c - sw - .08, c + sw + .08):
            a, b, e = f.at(u, .05, L + .1), f.at(u, d, L + .1), f.at(u, out - .1, L / (n + 1) + .05)
            with m(quiet=True):
                m.tube(iron, [add(p, (0, 0, .85)) for p in (a, b, e)], .024, 7)
                if m.detail == 0:
                    for p, q in ((a, b), (b, e)):
                        k0 = max(1, round(math.dist(p, q) / .16))
                        for k in range(k0 + 1):
                            x = add(p, mul(sub(q, p), k / k0))
                            m.tube(iron, [x, add(x, (0, 0, .85))], .009, 4, caps=False)
                    disc(m, iron, e, .05, 0, 1.02, 7)
    dw, dh = s.get('dw', 1.25), s.get('dh', 2.55)
    P = s['portal']
    for u in (c - dw / 2 - .26, c + dw / 2):
        m.box(P, f, u, u + .26, 0, .16, L, L + dh, skip='b')
        if m.detail == 0:
            m.box(P, f, u - .03, u + .29, 0, .22, L, L + .18, skip='b')
            m.box(P, f, u - .03, u + .29, 0, .24, L + dh - .16, L + dh, skip='b')
    m.box(P, f, c - dw / 2 - .32, c + dw / 2 + .32, 0, .3, L + dh, L + dh + .26, skip='b')
    m.box(P, f, c - dw / 2 - .4, c + dw / 2 + .4, 0, .42, L + dh + .26, L + dh + .36, skip='b')
    leafset(m, f, c - dw / 2, L, dw, dh, .03, 'shop:' + s['leaf'] if ':' not in s['leaf'] else s['leaf'], s.get('frame', 'trim:brown'), top=s.get('top', .45))
    if s.get('area'):                                           # the well of the cellar's windows, railed off
        for a, b in ((0, c - sw - .2), (c + sw + .2, w)):
            if b - a < .7:
                continue
            m.box(stone, f, a, b, 1.0, 1.14, FOOT, .16, skip='bd')
            if m.detail < 2:
                with m(quiet=True):
                    for z in (.24, .98):
                        m.tube(iron, [f.at(a + .04, 1.07, z), f.at(b - .04, 1.07, z)], .014, 5)
                    for k in range(max(2, round((b - a) / (.13 if m.detail == 0 else .5))) + 1):
                        x = a + .04 + (b - a - .08) * k / max(2, round((b - a) / (.13 if m.detail == 0 else .5)))
                        m.tube(iron, [f.at(x, 1.07, .16), f.at(x, 1.07, 1.1)], .008, 4, caps=False)
        tub(m, f, .3 if c > w / 2 else w - .3, 1.45, .36, .36, 'trim:clay', 'low')
    if m.detail < 2:
        for u in (c - dw / 2 - .13, c + dw / 2 + .13):
            m.box('trim:black', f, u - .05, u + .05, .16, .28, L + 1.8, L + 1.84, skip='b')
            m.box('trim:lamp', f, u - .05, u + .05, .2, .3, L + 1.84, L + 2.02, skip='')
    m.box('trim:brass', f, c + dw / 2 + .05, c + dw / 2 + .21, .16, .175, L + 1.3, L + 1.52, skip='b')
    anchor(m, 'no', f, c - .25, c + .25, L + dh + .03, L + dh + .23, .312, ink='dark')
    anchor(m, 'door', f, c, c, L, L, out)


# --- a shop -------------------------------------------------------------------------------------
FASCIA = {'cafe': 'brown', 'restaurant': 'burgundy', 'bakery': 'sign_orange', 'grocery': 'sign_green', 'supermarket': 'sign_red', 'pharmacy': 'sign_green',
          'chemist': 'sign_blue', 'flowers': 'sign_plum', 'hairdresser': 'black', 'clothes': 'black', 'shoes': 'brown', 'electronics': 'sign_blue',
          'hardware': 'sign_orange', 'alcohol': 'burgundy', 'optician': 'sign_teal', 'pet': 'sign_yellow', 'books': 'green', 'furniture': 'brown',
          'jewellery': 'sign_navy', 'toys': 'sign_red', 'post': 'sign_yellow', 'greengrocer': 'sign_green', 'butcher': 'burgundy', 'bank': 'sign_blue',
          'dentist': 'sign_teal', 'beauty': 'sign_plum', 'office': 'graphite'}
AWNING = {'cafe': ('awn_green', 'awn_beige'), 'restaurant': ('awn_red', 'awn_beige'), 'bakery': ('awn_orange', 'awn_beige'), 'flowers': ('awn_green', 'awn_green'),
          'greengrocer': ('awn_green', 'awn_beige'), 'grocery': ('awn_red', 'awn_beige'), 'butcher': ('awn_red', 'awn_beige'), 'clothes': ('awn_navy', 'awn_navy'),
          'alcohol': ('awn_red', 'awn_red'), 'books': ('awn_navy', 'awn_beige'), 'jewellery': ('awn_navy', 'awn_navy'), 'toys': ('awn_orange', 'awn_beige')}
INSIDE = {'dentist': ('open:glass_office', 'open:glass_blind'), 'office': ('open:glass_office', 'open:glass_blind2'), 'beauty': ('shop:in_hairdresser1',),
          'bank': ('open:glass_office', 'open:glass_grey')}
POSTER = {'cafe': 'coffee', 'bakery': 'coffee', 'restaurant': 'food', 'grocery': 'food', 'supermarket': 'food', 'clothes': 'fashion', 'shoes': 'fashion',
          'electronics': 'phone', 'post': 'travel'}
# trade -> takes: windows without a person or a word in them (sign_art.py REJECT, NO_KEEPER)
DISPLAYS = {
    'cafe': (0, 2, 3), 'restaurant': (0, 2), 'bakery': (2, 3), 'grocery': (0, 2), 'supermarket': (0, 2), 'pharmacy': (0, 3), 'chemist': (1, 3),
    'flowers': (2, 3), 'hairdresser': (5,), 'clothes': (0, 1, 3), 'shoes': (3,), 'electronics': (1, 2), 'hardware': (0, 3), 'alcohol': (0, 3),
    'optician': (2,), 'pet': (0, 3), 'books': (0,), 'furniture': (0, 3), 'jewellery': (0,), 'toys': (0,), 'post': (0, 1), 'greengrocer': (0,),
    'butcher': (0,),
}
TAKES = {t: tuple(f'shop:in_{t}{k + 1}' for k in range(len(v))) for t, v in DISPLAYS.items()}


def insides(trade):
    if trade in INSIDE:
        return INSIDE[trade]
    return TAKES[trade]


def shop(m, s):
    """A shop's front: a door and one to three windows between piers, a board for its name over them.
    s: trade, w; frame, pier, riser, board (or None: the trade's colour), inside; L the floor, low the
    glass's foot over it, high its head, board height, front the glass's distance from the wall."""
    trade, w, seed = s['trade'], s['w'], s.get('seed', 0)
    f = F(w)
    L, low, high = s.get('L', .16), s.get('low', .42), s.get('high', 2.5)
    front, bh = s.get('front', .42), s.get('bh', .62)
    frame, pier, riser = s['frame'], s['pier'], s.get('riser', s['pier'])
    pw = s.get('pw', .28)
    z0, z1 = L + low, L + high
    dw = 1.7 if w > 8 else 1.05
    pics = insides(trade)
    n = 1 if w < 4.9 else 2 if w < 8 else 3
    # where the door stands among the windows
    order = s.get('door', ('l', 'r')[seed % 2] if n == 1 else 'm')
    free = w - 2 * pw - dw - .1 * (n)
    glass = [free / n] * n
    if n == 3:
        glass = [free * .3, free * .3, free * .4]
    at = 0 if order == 'l' else n if order == 'r' else (1 if n < 3 else 1)
    u, spans, door = pw, [], None
    for k in range(n + 1):
        if k == at:
            door = u
            u += dw + .1
        if k < n:
            spans.append((u, u + glass[k]))
            u += glass[k] + .1
    top = z1 + bh
    solid(m, f, 0, w, 0, front, 2.5)
    # the piers and the wall under the glass
    for a in (0, w - pw):
        m.box(pier, f, a, a + pw, 0, front + .07, FOOT, z1 + (.0 if m.detail else .01), skip='bdt')
        if s.get('console') and m.detail == 0:
            m.box(frame, f, a + .03, a + pw - .03, front + .07, front + .2, z1 - .28, z1, skip='b')
            m.box(frame, f, a - .02, a + pw + .02, 0, front + .12, FOOT, L + .26, skip='bd')
    for k, (a, b) in enumerate(spans):
        m.box(riser, f, a - .1, b + .1, 0, front + (.02 if m.detail == 0 else 0), FOOT, z0, skip='bd')
        if s.get('panel') and m.detail == 0:
            q = .08
            m.box(frame, f, a + q, b - q, front + .02, front + .04, L + .1, z0 - .08, skip='b')
        vitrine(m, f, a, b, z0, z1, front, pick(pics, seed + k), frame, bars=max(1, round((b - a) / s.get('pane', 1.3))), transom=s.get('transom', 0), inside=s.get('inside', 'trim:cream'),
                sill=s.get('sill', 'trim:wood'))
    # the door in its recess between the windows
    recess = s.get('recess', .3)
    d = max(.04, front - recess)
    a, b = door, door + dw
    if m.detail < 2:
        p = f.at
        for x, turn in ((a - .001, 0), (b + .001, 1)):
            q = [p(x, d, L), p(x, front, L), p(x, front, z1), p(x, d, z1)]
            m.poly(frame, q if turn == 0 else q[::-1])
        m.quad(frame, p(a, d, z1), p(b, d, z1), p(b, front, z1), p(a, front, z1))
    leafset(m, f, a, L, dw, high, d, 'shop:' + s.get('leaf', 'alu1'), frame, double=dw > 1.4, top=high - 2.12, glass=pics[0] if s.get('seethrough') else 'open:glass_dark1',
            pull=s.get('pull', True))
    stone = s.get('step', 'trim:stone')
    if L > .02:
        reach = front + s.get('landing', .55)
        steps_ = max(0, round(L / .17) - 1)
        out = flight(m, stone, f, a - .2, b + .2, reach, L, steps_, edge=s.get('edge'))
        if steps_ >= 2 and s.get('rail'):
            for x in (a - .14, b + .14):
                rails(m, [f.at(x, front + .1, L), f.at(x, reach - .05, L), f.at(x, out - .05, L / (steps_ + 1))], .9, s['rail'])
    # the board
    colour = s.get('board') or 'trim:' + FASCIA[trade]
    y = front + s.get('proud', .14)
    m.box(colour, f, -.03 if s.get('wide', True) else pw, w + (.03 if s.get('wide', True) else -pw), 0, y, z1, top, skip='b')
    if m.detail < 2:
        cap = s.get('cap', 'trim:anthracite')
        m.box(cap, f, -.06, w + .06, 0, y + s.get('over', .05), top, top + s.get('capt', .05), skip='b')
        if s.get('strip') and m.detail == 0:
            m.box(s['strip'], f, -.03, w + .03, y, y + .012, z1, z1 + .05, skip='b')
        if s.get('glow', True) and m.detail == 0:
            with m(quiet=True):
                m.box('trim:lamp', f, .3, w - .3, y - .07, y - .03, z1 - .012, z1 + .01, skip='tb')
    ink = s.get('ink', 'dark' if colour in ('trim:white', 'trim:cream', 'trim:sign_yellow', 'trim:wood', 'trim:tile_white', 'trim:lightgrey') else 'light')
    logo = 0
    if s.get('logo', True):
        t = bh - .14
        m.box('trim:white' if ink == 'light' and s.get('rim') else 'trim:black', f, .18, .18 + t, y, y + .05, z1 + .07, z1 + .07 + t, skip='b')
        m.card('shop:sign_' + (trade if trade != 'office' else 'office'), f, .19, z1 + .08, .17 + t, z1 + .06 + t, y + .054)
        logo = t + .18
    anchor(m, 'sign', f, .22 + logo, w - .22, z1 + .07, top - .07, y + .018, ink=ink)
    # what hangs over the footpath
    if s.get('awning'):
        cols = tuple('trim:' + c for c in s['awning']) if isinstance(s['awning'], (list, tuple)) else tuple('trim:' + c for c in AWNING.get(trade, ('awn_grey', 'awn_grey')))
        cut = [(pw, w - pw)] if s.get('long') else [(a - .06, b + .06) for a, b in spans]
        for a_, b_ in cut:
            awning(m, f, a_, b_, z1 + .02, front + .03, s.get('reach', .95), s.get('drop', .38), cols, valance=s.get('valance', .2))
    if s.get('goose'):
        goosenecks(m, f, .3, w - .3, top + .04, y, max(2, round(w / 1.8)))
    if trade == 'pharmacy':
        crossign(m, f, w - .14, z1 + bh * .1, y0=y + .04)
    elif s.get('blade', True):
        blade(m, f, w - .12, z1 + (bh - .62) / 2, 'shop:sign_' + trade, y0=y + .06, frame=s.get('bladeframe', 'trim:black'))
    if s.get('ac'):
        fan(m, f, w * .62, top + .1, old=s['ac'] == 'old', d=.38)
    if s.get('shutter') and m.detail == 0:
        for a_, b_ in spans:
            m.box('trim:lightgrey', f, a_, b_, front - .02, front + .1, z1 - .24, z1 - .01, skip='b')
    # on the piers and before the front
    fit = s.get('fit', '')
    if 'poster' in fit:
        name = POSTER.get(trade, 'travel')
        a_, b_ = spans[-1]
        if m.detail < 2:
            u = b_ - .62
            m.card(f'shop:{name}{seed % 2 + 1}', f, u, z0 + .35, u + .5, z0 + 1.02, front + .004)
    if 'sale' in fit and m.detail < 2:
        a_, b_ = spans[0]
        m.card('shop:sign_sale', f, a_ + .12, z0 + .12, a_ + .57, z0 + .57, front + .004)
    if 'day' in fit and m.detail < 2:
        m.card('shop:sign_day', f, spans[-1][0] + .1, z1 - .42, spans[-1][0] + .4, z1 - .12, front + .004)
    if 'aframe' in fit:
        a_, _ = spans[0]
        slate(m, f, a_ + .3, front + .75, seed)
    if 'menu' in fit and m.detail < 2:
        framed(m, f'shop:chalk{seed % 4 + 1}', f, door + dw + .13 if at < n else door - .1 - .3, L + 1.15, door + dw + .13 + .34 if at < n else door - .1 + .04, L + 1.6, front + .09, 'trim:wood_dark', .03)
    if 'tubs' in fit:
        for u in (door - .5, door + dw + .5):
            tub(m, f, min(w - .3, max(.3, u)), front + .42, .42, .46, s.get('tub', 'trim:anthracite'), s.get('topiary', 'ball'), .27)
    if 'crates' in fit:
        a_, b_ = spans[-1] if at == 0 else spans[0]
        crates(m, f, a_ + .1, b_ - .1, front + .05, seed)
    if 'buckets' in fit:
        a_, b_ = spans[0]
        for k in range(3 if b_ - a_ < 2.2 else 5):
            u = a_ + .25 + k * .4
            c = f.at(u, front + .3 + .18 * (k % 2), 0)
            disc(m, ('trim:zinc', 'trim:clay', 'trim:zinc')[k % 3], c, .13, 0, .3, 8)
            ball(m, 'trim:plant', add(c, (0, 0, .46)), .2, .9, 7)
            if m.detail == 0:
                for j in range(5):
                    q = j * 2.4 + k
                    ball(m, ('trim:sign_red', 'trim:sign_yellow', 'trim:white', 'trim:sign_plum', 'trim:sign_orange')[(k + j) % 5],
                         add(c, (.15 * math.cos(q), .15 * math.sin(q), .5 + .1 * (j % 3))), .05, 1., 5)
    if 'trolleys' in fit and m.detail < 2:
        for k in range(4):
            u = .6 + k * .24
            m.box('trim:steel', f, u, u + .02, front + .2, front + .8, .3, .95, skip='')
            m.box('trim:steel', f, u, u + .5, front + .2, front + .22, .45, .95, skip='')
            m.box('trim:sign_red', f, u, u + .04, front + .18, front + .82, .95, .99, skip='')
    if 'atm' in fit:
        u = .1
        m.box('trim:sign_blue', f, u, u + .1, 0, front + .1, L, L + 2, skip='b')
    anchor(m, 'door', f, door + dw / 2, door + dw / 2, L, L, front + .8)


def slate(m, f, u, y, seed=0, mat='trim:wood_dark'):
    """An A-frame on the footpath with a cafe's slate on both sides."""
    if m.detail == 2:
        return
    p = f.at
    for s in (1, -1):
        q = [p(u, y + s * .27, 0), p(u + .58, y + s * .27, 0), p(u + .58, y + s * .02, 1.05), p(u, y + s * .02, 1.05)]
        if s < 0:
            q = [q[1], q[0], q[3], q[2]]
        m.poly(mat, q)
        c = [add(add(mul(sub(a, q[0]), 1), q[0]), mul(f.y, s * .008)) for a in q]
        mid = mul(add(add(c[0], c[1]), add(c[2], c[3])), .25)
        m.poly(f'shop:chalk{(seed + (s < 0)) % 4 + 1}', [add(mid, mul(sub(a, mid), .86)) for a in c], [(0, 0), (1, 0), (1, 1), (0, 1)])
        m.poly('trim:black', q[::-1])


def crates(m, f, u0, u1, y, seed=0):
    """A greengrocer's stall: sloping boxes of fruit under the window."""
    n = max(1, round((u1 - u0) / .52))
    p = f.at
    colours = ['trim:sign_orange', 'trim:sign_red', 'trim:sign_yellow', 'trim:sign_green', 'trim:awn_green', 'trim:clay']
    for row, (yy, z) in enumerate(((y + .02, .62), (y + .45, .36))):
        for k in range(n):
            a, b = u0 + (u1 - u0) * k / n + .01, u0 + (u1 - u0) * (k + 1) / n - .01
            m.quad('trim:wood', p(a, yy + .43, 0 if row else z - .3), p(b, yy + .43, 0 if row else z - .3), p(b, yy + .43, z), p(a, yy + .43, z))
            m.quad('trim:wood', p(a, yy + .43, z), p(b, yy + .43, z), p(b, yy, z + .16), p(a, yy, z + .16))
            if m.detail == 0:
                col = colours[(k * 5 + row * 3 + seed) % 6]
                for i in range(4):
                    for j in range(3):
                        c = p(a + (b - a) * (i + .5 + .2 * (j % 2 - .5)) / 4, yy + .43 * (j + .5) / 3, z + .16 * (1 - (j + .5) / 3) + .02)
                        ball(m, col, c, .065, 1., 5)
            else:
                col = colours[(k * 5 + row * 3 + seed) % 6]
                m.quad(col, p(a + .03, yy + .4, z + .05), p(b - .03, yy + .4, z + .05), p(b - .03, yy + .03, z + .19), p(a + .03, yy + .03, z + .19))
    for u, face in ((u0, 0), (u1, 1)):
        q = [p(u, y, 0), p(u, y + .88, 0), p(u, y + .88, .36), p(u, y + .45, .52), p(u, y + .45, .62), p(u, y, .78)]
        m.poly('trim:wood', q if face else q[::-1])


# --- a flat turned office --------------------------------------------------------------------------
def annex(m, s):
    """A ground-floor flat with its own way in: a stair of steel or stone along the wall up to a
    door cut where a window was, a canopy and a board over it, the flat's windows beside."""
    w, L, trade, seed = s['w'], s.get('L', 1.05), s['trade'], s.get('seed', 0)
    f = F(w)
    n = max(2, round(L / .17) - 1)
    run = n * .29
    dw, deep = 1.05, 1.25
    a = s.get('at', w * .36)                                    # the landing's left edge
    land = (a, a + 1.75)
    skin = s.get('skin', 'w:ceramic_granite:grey')
    frame, rail = s.get('frame', 'trim:anthracite'), s.get('rail', 'trim:steel')
    step = s.get('step', 'w:granite:grey')
    H = 2.25
    z1 = L + H + .28
    # the wall of the office: its own cladding, proud of the block's
    m.box(skin, f, 0, w, 0, .07, FOOT, z1, skip='bd')
    m.box('trim:anthracite', f, -.02, w + .02, 0, .1, z1, z1 + .04, skip='b')
    solid(m, f, *land, 0, deep, L)
    # its stair: straight out from the landing, or along the wall
    m.box(step, f, *land, 0, deep, FOOT, L, skip='bd')
    rise = L / (n + 1)
    if s.get('along', True):
        for k in range(n):
            x = land[0] - .29 * (k + 1)
            m.box(step, f, x, x + .29, .12, deep, FOOT, L - rise * (k + 1), skip='bd')
        end = land[0] - run
        solid(m, f, land[0] - run * .6, land[0], .12, deep, L * .6)
        rails(m, [f.at(land[1] - .05, .12, L), f.at(land[1] - .05, deep - .06, L), f.at(land[0], deep - .06, L), f.at(end + .15, deep - .06, rise)], .95, rail, 2)
    else:
        for k in range(n):
            y = deep + .29 * k
            m.box(step, f, *land, y, y + .29, FOOT, L - rise * (k + 1), skip='bd')
        for u in (land[0] + .05, land[1] - .05):
            rails(m, [f.at(u, .12, L), f.at(u, deep, L), f.at(u, deep + run - .1, rise)], .95, rail, 2)
        end = land[0]
        solid(m, f, *land, deep, deep + run * .6, L * .6)
    door = (land[0] + land[1]) / 2 - dw / 2
    leafset(m, f, door, L, dw, H, .08, 'shop:' + s.get('leaf', 'frost1'), frame, top=.2, pull=True)
    boxcanopy(m, f, land[0] - .1, land[1] + .1, L + H + .12, deep + .05, .2, s.get('canopy', 'trim:anthracite'), 'trim:soffit_white')
    # its windows
    pics = insides(trade)
    k = 0
    for u0, u1 in ((.25, land[0] - .25), (land[1] + .25, w - .25)):
        if u1 - u0 < .8:
            continue
        wn = max(1, round((u1 - u0) / 1.7))
        for j in range(wn):
            x0, x1 = u0 + (u1 - u0) * j / wn + .08, u0 + (u1 - u0) * (j + 1) / wn - .08
            vitrine(m, f, x0, x1, L + .75, L + H, .2, pick(pics, seed + k), frame, back=.08, bars=2 if x1 - x0 > 1.2 else 1, inside=frame, sill=frame)
            if m.detail == 0:
                ringface(m, frame, f, x0 - .05, L + .7, x1 + .05, L + H + .05, .05, .205, .19, .07)
            k += 1
    colour = 'trim:' + (s.get('board') or FASCIA[trade])
    b0, b1 = land[1] + .25, w - .2
    if b1 - b0 < 1.4:
        b0, b1 = .2, land[0] - .2
    zb = L + H + .1
    m.box(colour, f, b0, b1, .07, .19, zb, zb + .5, skip='b')
    m.card('shop:sign_' + trade, f, b0 + .04, zb + .04, b0 + .46, zb + .46, .194)
    anchor(m, 'sign', f, b0 + .54, b1 - .08, zb + .06, zb + .44, .2, ink='dark' if colour in ('trim:white', 'trim:cream', 'trim:sign_yellow') else 'light')
    blade(m, f, w - .08, L + 1.5, 'shop:sign_' + trade, y0=.12, size=.55)
    if s.get('ac', True):
        fan(m, f, .3 if b0 > w / 2 else w - 1.3, z1 + .12, d=.36)
    framed(m, 'shop:plaque', f, land[1] - .3, L + 1.35, land[1] - .06, L + 1.65, .09, 'trim:steel', .012)
    anchor(m, 'door', f, (land[0] + land[1]) / 2, (land[0] + land[1]) / 2, L, L, deep if s.get('along', True) else deep + run)


# --- tables on the footpath --------------------------------------------------------------------------
def chair(m, c, yaw, mat, leg):
    x, y = math.cos(yaw), math.sin(yaw)
    g = Frame(c, (x, y, 0.), (y, -x, 0.))
    if m.detail == 2:
        m.box(mat, g, -.2, .2, -.2, .2, .3, .46, skip='d')
        return
    m.box(mat, g, -.21, .21, -.2, .22, .43, .47)
    if m.detail == 1:
        m.box(mat, g, -.2, .2, -.22, -.18, .47, .86)
        m.box(leg, g, -.19, .19, -.18, .19, 0, .43, skip='td')
        return
    for u in (-.19, .19):
        m.tube(leg, [g.at(u, .19, 0), g.at(u, .18, .43)], .012, 4, caps=False)
        m.tube(leg, [g.at(u, -.23, 0), g.at(u, -.19, .43), g.at(u, -.24, .88)], .012, 4, caps=False)
    m.box(mat, g, -.2, .2, -.245, -.215, .58, .87)
    m.box(mat, g, -.2, .2, -.225, -.2, .47, .52)


def table(m, c, r=.36, top='trim:wood', leg='trim:black', square=False):
    if square:
        m.box(top, Frame(c), -r, r, -r, r, .72, .75)
    else:
        disc(m, top, c, r, .72, .75, 12, bottom=m.detail == 0)
    if m.detail < 2:
        m.tube(leg, [add(c, (0, 0, .02)), add(c, (0, 0, .72))], .03, 6, caps=False)
        disc(m, leg, c, .22, 0, .03, 8)
    if m.detail == 0:                                           # a cup, a vase
        disc(m, 'trim:white', add(c, (.12, .05, 0)), .035, .75, .82, 7)
        disc(m, 'trim:sign_teal', add(c, (-.06, -.1, 0)), .03, .75, .88, 6)
        ball(m, 'trim:plant', add(c, (-.06, -.1, .93)), .06, 1., 5)


@quiet
def umbrella(m, c, r=1.45, z=2.25, cloth=('trim:awn_beige', 'trim:awn_beige'), n=8, square=False):
    if m.detail == 2:
        n = 4
    ring = [(c[0] + r * math.cos(2 * math.pi * (k + .5) / n), c[1] + r * math.sin(2 * math.pi * (k + .5) / n), c[2] + z) for k in range(n)]
    top = (c[0], c[1], c[2] + z + .5)
    for k in range(n):
        a, b = ring[k], ring[(k + 1) % n]
        mat = cloth[k % len(cloth)]
        m.poly(mat, [a, b, top], [(0, 0), (1, 0), (.5, 1)])
        if m.detail < 2:
            m.poly(mat, [(p[0], p[1], p[2] - .012) for p in (top, b, a)], [(.5, 1), (1, 0), (0, 0)])
            lip = [(a[0], a[1], a[2] - .16), (b[0], b[1], b[2] - .16), b, a]
            m.poly(mat, lip)
            m.poly(mat, lip[::-1])
    if m.detail < 2:
        m.tube('trim:wood', [add(c, (0, 0, .05)), add(top, (0, 0, .05))], .026, 6)
        m.box('trim:concrete', Frame(c), -.28, .28, -.28, .28, 0, .09, skip='d')


def terrace(m, s):
    """A cafe's tables before its front: chairs, umbrellas, a deck or a hedge round them."""
    w, d, seed = s['w'], s.get('d', 2.1), s.get('seed', 0)
    f = F(w)
    y0 = s.get('from', .75)
    z = 0
    if s.get('deck'):
        z = .1
        m.box('trim:deck', f, 0, w, y0 - .1, y0 + d, FOOT, z, skip='d', mats={k: 'trim:anthracite' for k in 'lrfb'})
    n = max(1, round(w / 2.05))
    for k in range(n):
        u = w * (k + .5) / n
        c = f.at(u, y0 + d * .5, z)
        table(m, c, .36, s.get('top', 'trim:wood'), s.get('leg', 'trim:black'), s.get('square', False))
        for a in ((0, math.pi) if (seed + k) % 3 else (0, math.pi, math.pi / 2)):
            t = a + .12 * (((seed + k) * 5) % 3 - 1)
            r = .62
            # a chair looks at the table: its own front is +y of its frame
            p = add(c, (r * math.cos(t), r * math.sin(t), 0))
            chair(m, p, t + math.pi / 2, s.get('seat', 'trim:wicker'), s.get('leg', 'trim:black'))
        if s.get('umbrella') and (n < 3 or k % 2 == 0):
            q = f.at(u + (w / n / 2 if n > 1 else 0), y0 + d * .5, z)
            umbrella(m, q, s.get('ur', 1.35), 2.2, tuple('trim:' + x for x in s['umbrella']))
    if s.get('hedge'):
        trough(m, f, 0, w, y0 + d - .3, y0 + d, .42, s.get('tub', 'trim:anthracite'))
        solid(m, f, 0, w, y0 + d - .3, y0 + d, .7)
        for u in (0, w - .3):
            trough(m, f, u, u + .3, y0 + .5, y0 + d - .3, .42, s.get('tub', 'trim:anthracite'))
    elif s.get('screen'):
        for u in (0, w):
            for a, b in ((y0 + .1, y0 + d * .5), (y0 + d * .5, y0 + d - .05)):
                p, q = f.at(u, a, z), f.at(u, b, z)
                m.poly('guard', [p, q, add(q, (0, 0, 1)), add(p, (0, 0, 1))])
                m.poly('guard', [add(p, (0, 0, 1)), add(q, (0, 0, 1)), q, p])
            rails(m, [f.at(u, y0 + .1, z), f.at(u, y0 + d - .05, z)], 1.02, 'trim:anthracite', 0)
    elif s.get('tubs'):
        for u in (.28, w - .28):
            tub(m, f, u, y0 + d - .25, .46, .48, s.get('tub', 'trim:clay'), 'low')


# --- along a wall -----------------------------------------------------------------------------------
def foot(m, s):
    """What stands or hangs along the foot of a wall. s: w, what."""
    w, what, seed = s['w'], s['what'], s.get('seed', 0)
    f = F(w)
    body = {'locker': (.62, 2.05), 'vending': (.74, 1.9), 'atm': (.34, 2.3), 'cellar': (1.3, 1.), 'bench': (.8, .5), 'tubs': (.65, .5), 'hedge': (.62, .7)}.get(what)
    if body:
        solid(m, f, 0 if what != 'tubs' else w / 2 - .25, w if what != 'tubs' else w / 2 + .25, 0, *body)
    p = f.at
    if what == 'locker':                                        # parcel lockers under their own light roof
        m.box('trim:sign_red' if seed % 2 == 0 else 'trim:sign_yellow', f, 0, w, 0, .62, 0, 2.05, skip='bd')
        n = max(1, round(w / 1.15))
        for k in range(n):
            m.card(f'shop:locker{(seed + k) % 2 + 1}', f, w * k / n + .03, .12, w * (k + 1) / n - .03, 1.95, .625)
        m.box('trim:black', f, w / 2 - .24, w / 2 + .24, .62, .66, 1.05, 1.55, skip='b')
        m.card('open:glass_sky2', f, w / 2 - .2, 1.2, w / 2 + .2, 1.5, .664)
        slabcanopy(m, f, -.1, w + .1, 2.05, 1.05, .1, 'trim:anthracite', soffit='trim:soffit_white')
        lampbox(m, f, w / 2, 2.0, .7, w * .6)
    elif what == 'vending':
        for k, x in enumerate((0, 1.0)[:max(1, int(w))]):
            m.box(('trim:sign_blue', 'trim:sign_red')[(seed + k) % 2], f, x, x + .92, 0, .74, .05, 1.88, skip='bd')
            m.card('shop:vending', f, x + .02, .07, x + .9, 1.86, .744)
    elif what == 'atm':
        m.box('trim:sign_blue', f, 0, w, 0, .34, FOOT, 2.35, skip='bd')
        m.card('shop:atm', f, w / 2 - .42, .72, w / 2 + .42, 2.0, .344)
        m.box('trim:lamp', f, .1, w - .1, .34, .38, 2.1, 2.25, skip='b')
        m.box('trim:stone', f, 0, w, 0, .9, FOOT, .1, skip='bd')
    elif what == 'cellar':                                      # steps down behind a parapet, a sheet roof
        m.box('trim:concrete', f, 0, w, 0, .16, FOOT, .95, skip='bd')
        m.box('trim:concrete', f, 0, w, 1.15, 1.3, FOOT, .95, skip='bd')
        m.box('trim:concrete', f, 0, .15, 0, 1.3, FOOT, .95, skip='bd')
        m.quad('trim:black', p(.15, 1.15, .05), p(w, 1.15, .05), p(w, .16, .05), p(.15, .16, .05))
        for k in range(3):
            m.box('trim:concrete', f, w - .3 * (k + 1), w - .3 * k, .16, 1.15, 0, .04 + .0 * k, skip='bd')
        m.card('shop:cellar', f, .2, .1, .2 + .85, 1.75, .17)
        top = [p(-.1, 1.45, 1.75), p(w + .05, 1.45, 1.75), p(w + .05, 0, 2.15), p(-.1, 0, 2.15)]
        covering(m, 'r:profiled:graphite', top)
        m.poly('trim:graphite', [add(q, (0, 0, -.03)) for q in reversed(top)])
        tubes(m, 'trim:graphite', [[p(u, 1.22, .9), p(u, 1.22, 1.8)] for u in (.08, w - .06)], .03, 6)
    elif what == 'cabinets':                                    # a gas and an electric box, their pipes
        m.box('trim:sign_yellow', f, .1, .62, 0, .26, .75, 1.6, skip='b')
        m.card('shop:gas', f, .11, .76, .61, 1.59, .264)
        tubes(m, 'trim:sign_yellow', [[p(.36, .12, -.1), p(.36, .12, .75)], [p(.36, .08, 1.6), p(.36, .08, 2.7), p(w, .08, 2.7)]], .022, 6)
        m.box('trim:lightgrey', f, .85, 1.4, 0, .22, .7, 1.55, skip='b')
        m.card('shop:electric', f, .86, .71, 1.39, 1.54, .224)
        tubes(m, 'trim:graphite', [[p(1.12, .06, -.1), p(1.12, .06, .7)], [p(1.12, .06, 1.55), p(1.12, .06, 2.4)]], .02, 5)
    elif what == 'fans':                                        # a shop's or an office's coolers on the wall
        for k in range(max(1, int(w / 1.05))):
            fan(m, f, k * 1.05 + .05, 2.35 + .06 * ((seed + k) % 2), old=(seed + k) % 3 == 0)
        tubes(m, 'trim:white', [[p(.1, .05, 2.3), p(w - .1, .05, 2.3), p(w - .1, .05, .3)]], .025, 5)
    elif what == 'bikes':
        n = max(2, round(w / .75))
        for k in range(n):
            u = (k + .5) * w / n
            tubes(m, 'trim:steel', [[p(u, .5, 0), p(u, .5, .62), p(u, .62, .8), p(u, 1.0, .8), p(u, 1.12, .62), p(u, 1.12, 0)]], .024, 7)
            if (seed + k) % 2 == 0:
                bicycle(m, f, u + .12, .78, ('trim:sign_red', 'trim:sign_teal', 'trim:black')[k % 3])
    elif what == 'bench':
        bench(m, f, .1, w - .55, .55, wood=('trim:wood', 'trim:green', 'trim:wood_dark')[seed % 3])
        bin_(m, f, w - .22, .55)
    elif what == 'tubs':
        n = max(1, round(w / 1.6))
        for k in range(n):
            tub(m, f, w * (k + .5) / n, .4, .5, .5, ('trim:anthracite', 'trim:concrete', 'trim:clay')[seed % 3], ('ball', 'cone', 'low')[seed % 3])
    elif what == 'hedge':
        trough(m, f, 0, w, .15, .62, .4, ('trim:concrete', 'trim:anthracite')[seed % 2])
    elif what == 'poster':                                      # a lit case with a bill in it
        names = ('concert', 'travel1', 'mountain', 'phone1', 'fashion2', 'food2', 'coffee2', 'travel2')
        framed(m, 'shop:' + names[seed % 8], f, .08, .75, w - .08, .75 + (w - .16) * 4 / 3, .1, 'trim:alu', .06)
    elif what == 'grille':                                      # the well of a cellar's window
        m.box('trim:concrete', f, 0, w, .5, .62, FOOT, .2, skip='bd')
        for u in (0, w - .12):
            m.box('trim:concrete', f, u, u + .12, 0, .5, FOOT, .2, skip='bd')
        m.quad('trim:black', p(.12, .5, .02), p(w - .12, .5, .02), p(w - .12, 0, .02), p(.12, 0, .02))
        if m.detail == 0:
            for k in range(1, int(w / .1)):
                m.box('trim:graphite', f, k * .1 - .006, k * .1 + .006, 0, .55, .17, .185, skip='bd')
        m.card('shop:cellarvent', f, .2, .06, w - .2, .5, .02)
    elif what == 'mail':
        framed(m, 'shop:mail2', f, .1, .9, w - .1, 1.75, .14, 'trim:graphite', .04)
        slabcanopy(m, f, 0, w, 1.95, .42, .05, 'trim:graphite')
    elif what == 'pipe':                                        # a rainwater pipe down the whole ground floor
        tubes(m, s.get('mat', 'trim:zinc'), [[p(w / 2, .1, 3.6), p(w / 2, .1, .32), p(w / 2, .3, .1)]], .055, 8)
        for z in (.7, 2.2, 3.3):
            m.box('trim:graphite', f, w / 2 - .08, w / 2 + .08, 0, .17, z, z + .03, skip='b')


def bicycle(m, f, u, y, mat):
    if m.detail == 2:
        return
    p = f.at
    def wheel(c, r):
        k0 = 14 if m.detail == 0 else 7
        m.tube('trim:rubber', [add(c, add(mul(f.y, r * math.cos(2 * math.pi * k / k0)), (0, 0, r * math.sin(2 * math.pi * k / k0)))) for k in range(k0)], .016, 4, closed=True)
    a, b = p(u, y - .5, .33), p(u, y + .52, .33)
    wheel(a, .31), wheel(b, .31)
    s, h, pedal = p(u, y - .22, .8), p(u, y + .36, .84), p(u, y - .08, .3)
    tubes(m, mat, [[s, pedal, h], [s, h], [a, pedal], [a, s], [b, h, add(h, (0, 0, .12))]], .015, 5)
    if m.detail == 0:
        m.box('trim:black', Frame(add(s, (0, 0, .06))), -.06, .06, -.12, .12, 0, .05)
        m.tube('trim:black', [add(add(h, (0, 0, .13)), mul(f.x, -.24)), add(add(h, (0, 0, .13)), mul(f.x, .24))], .013, 5)


# --- a balcony -------------------------------------------------------------------------------------
STOREY = 2.8


def balcony(m, s):
    """A balcony a storey tall, its floor at z = 0: the slab, its guard, what a flat has made of it.
    s: w, d; guard: solid / bars / glass / iron; skin; glazed: {'frame', 'bars', 'glass', 'low'}."""
    w, d, seed = s['w'], s.get('d', 1.1), s.get('seed', 0)
    f = F(w)
    p = f.at
    H = STOREY
    slab, gh = s.get('slab', 'trim:concrete'), s.get('gh', 1.0)
    t = .16
    m.box(slab, f, 0, w, 0, d, -t, 0, skip='b')
    guard, skin = s.get('guard', 'solid'), s.get('skin', 'trim:lightgrey')
    G = s.get('glazed')
    sides = [(Frame(p(0, 0, 0), f.y, mul(f.x, -1)), d), (Frame(p(0, d, 0), f.x, f.y), w), (Frame(p(w, d, 0), mul(f.y, -1), f.x), d)]
    if G and G.get('low'):                                      # glass from the floor up
        gh = .0
    elif guard == 'solid':
        o = s.get('over', .03)
        m.box(skin, f, -o, w + o, d - .05, d + o, -t - .03, gh, skip='')
        for u in (-o, w - .05):
            m.box(skin, f, u, u + .05 + o, 0, d - .05, -t - .03, gh, skip='bf')
        if m.detail == 0 and s.get('rib'):
            for k in range(1, round(w / s['rib'])):
                x = w * k / round(w / s['rib'])
                m.box(skin, f, x - .02, x + .02, d + o, d + o + .02, -t, gh - .03, skip='b')
        if m.detail < 2:
            m.box(s.get('rail', 'trim:zinc'), f, -o - .02, w + o + .02, d - .07, d + o + .02, gh, gh + .035, skip='d')
    elif m.detail < 2:
        mat = s.get('rail', 'trim:black')
        with m(quiet=True):
            for g, n in sides:
                if guard == 'glass':
                    for q in ([g.at(.02, -.02, .06), g.at(n - .02, -.02, .06), g.at(n - .02, -.02, gh - .04), g.at(.02, -.02, gh - .04)],):
                        m.poly(s.get('pane', 'guard'), q, [(0, 0), (1, 0), (1, 1), (0, 1)])
                        m.poly(s.get('pane', 'guard'), [add(x, mul(g.y, -.012)) for x in reversed(q)], [(0, 0), (1, 0), (1, 1), (0, 1)])
                    m.box(mat, g, 0, n, -.045, 0, gh - .04, gh, skip='')
                    if m.detail == 0:
                        for k in range(max(1, round(n / 1.1)) + 1):
                            x = min(n - .02, max(.02, n * k / max(1, round(n / 1.1))))
                            m.box(mat, g, x - .02, x + .02, -.05, -.005, -.05, gh - .04, skip='td')
                else:
                    m.box(mat, g, 0, n, -.045, 0, gh - .04, gh, skip='')
                    m.box(mat, g, 0, n, -.035, -.01, .06, .09, skip='')
                    if m.detail == 0:
                        k0 = max(2, round(n / .125))
                        for k in range(k0 + 1):
                            x = n * k / k0
                            if guard == 'iron':                 # bellied bars
                                m.tube(mat, [g.at(x, -.02, .08), g.at(x, .1, .3), g.at(x, .05, .55), g.at(x, -.02, gh - .03)], .008, 4, caps=False)
                            else:
                                m.box(mat, g, x - .008, x + .008, -.03, -.014, .09, gh - .04, skip='td')
    else:
        g, n = sides[1]
        m.quad(s.get('rail', 'trim:black') if guard != 'glass' else s.get('pane', 'guard'), g.at(0, 0, .1), g.at(n, 0, .1), g.at(n, 0, gh * .55), g.at(0, 0, gh * .55))
    top = H - t
    if G:
        frame = G['frame']
        low = gh + (.035 if gh else 0)
        glasses = G.get('glass') or ('open:glass_sky2', 'open:glass_dark1', 'open:glass_net2', 'open:glass_sky3')
        for g, n in sides:
            k0 = max(1, round(n / G.get('pane', .75)))
            if m.detail == 2:
                m.card(pick(glasses, seed), g, 0, low, n, top, -.01)
                continue
            if m.detail == 1:
                m.quad(frame, g.at(0, -.02, low), g.at(n, -.02, low), g.at(n, -.02, top), g.at(0, -.02, top))
                m.card(pick(glasses, seed), g, .06, low + .06, n - .06, top - .06, -.012)
                continue
            ringface(m, frame, g, 0, low, n, top, .055, 0, -.05)
            for k in range(k0):
                a, b = n * k / k0, n * (k + 1) / k0
                a, b = max(a, .05), min(b, n - .05)
                z = low
                if G.get('kick') and gh == 0:
                    z = low + G['kick']
                    m.quad(G.get('kickmat', frame), g.at(a, -.03, low), g.at(b, -.03, low), g.at(b, -.03, z), g.at(a, -.03, z))
                    m.box(frame, g, a, b, -.05, -.003, z - .025, z + .025, skip='blr')
                pane(m, pick(glasses, seed + k), g, a, z + .04, b, top - .04, -.035, (0, z, n, top))
                if k:
                    m.box(frame, g, a - .03, a + .03, -.05, -.004, low + .04, top - .04, skip='btd')
    # what is over the last floor of a stack, a sheet of tin on some
    if s.get('roof'):
        q = [p(-.1, d + .16, top - .02), p(w + .1, d + .16, top - .02), p(w + .1, 0, top + .16), p(-.1, 0, top + .16)]
        covering(m, s['roof'], q)
        m.poly('trim:zinc', [add(a, (0, 0, -.03)) for a in reversed(q)])
    # on it
    fit = s.get('fit', '')
    if m.detail < 2:
        if 'laundry' in fit:
            m.tube('trim:white', [p(.15, d + .25, gh + .1), p(w - .15, d + .25, gh + .1)], .006, 4, caps=False)
            for u in (.2, w - .2):
                m.tube('trim:steel', [p(u, d, gh), p(u, d + .27, gh + .1)], .01, 4, caps=False)
            x = .25
            for k in range(6):
                ww = (.34, .2, .5, .26, .42, .3)[(k + seed) % 6]
                if x + ww > w - .2:
                    break
                hh = (.55, .4, .7, .5, .62, .3)[(k * 2 + seed) % 6]
                q = [p(x, d + .25, gh + .09 - hh), p(x + ww, d + .25, gh + .09 - hh), p(x + ww, d + .25, gh + .1), p(x, d + .25, gh + .1)]
                mat = ('trim:white', 'trim:sky' if False else 'trim:blue', 'trim:cream', 'trim:awn_red', 'trim:mint', 'trim:white')[(k + seed * 2) % 6]
                m.poly(mat, q)
                m.poly(mat, q[::-1])
                x += ww + .06
        if 'bike' in fit and m.detail == 0:
            g = Frame(p(w * .55, d * .45, 0), f.y, mul(f.x, -1))
            bicycle(m, Frame(g.o, f.y, f.x), 0, 0, 'trim:sign_teal')
        if 'boxes' in fit:
            m.box('trim:wood', f, .12, .6, .15, .6, 0, 1.35, skip='bd')
            m.box('trim:sign_blue', f, w - .7, w - .2, .2, .7, 0, .55, skip='bd')
        if 'pots' in fit:
            for k in range(3 if w > 2 else 2):
                u = w * (k + .5) / (3 if w > 2 else 2)
                m.box('trim:clay', f, u - .24, u + .24, d + .02, d + .2, gh - .2, gh, skip='b')
                ball(m, 'trim:plant', p(u, d + .12, gh + .08), .2, .8, 7)
                if m.detail == 0:
                    for j in range(5):
                        ball(m, ('trim:sign_red', 'trim:sign_plum', 'trim:sign_red')[(k + j) % 3], p(u - .16 + .08 * j, d + .2 + .03 * (j % 2), gh + .1 + .06 * (j % 3)), .035, 1., 5)
        if 'chairs' in fit:
            chair(m, p(w * .3, d * .5, 0), .4, 'trim:wood', 'trim:black')
            table(m, p(w * .55, d * .5, 0), .27, 'trim:wood', 'trim:black')
        if 'tree' in fit:
            tub(m, f, w - .3, d * .5, .34, .36, 'trim:clay', 'cone')
        if 'dish' in fit:
            c = p(w * .8, d + .2, gh + .1)
            n = 10
            ring = [add(c, add(mul(f.x, .3 * math.cos(2 * math.pi * k / n)), add((0, 0, .3 * math.sin(2 * math.pi * k / n)), mul(f.y, .1 * math.sin(2 * math.pi * k / n))))) for k in range(n)]
            m.poly('trim:lightgrey', ring)
            m.poly('trim:lightgrey', ring[::-1])
            m.tube('trim:graphite', [p(w * .8, d, gh - .2), c], .015, 4)
        if 'blind' in fit:                                      # a cloth let down from the slab over it
            z = top
            awning(m, f, .06, w - .06, z - .02, .3, d - .1, .55, s.get('cloth', ('trim:awn_green', 'trim:awn_beige')), valance=.16)
        if 'fan' in fit:
            m.box('trim:white', f, -.0, .0 + .8, d + .03, d + .3, .12, .66, skip='b')
            m.card('open:ac', f, .01, .13, .79, .65, d + .304)


def loggia(m, s):
    """A balcony between two walls: the flat's cheeks stand out with it."""
    w = s['w']
    f = F(w)
    d = s.get('d', 1.1)
    for u in (-.14, w):
        m.box(s.get('wall', 'trim:concrete'), f, u, u + .14, 0, d + .06, -.16, STOREY - .16, skip='b')
    balcony(m, s)


# --- the catalogue ------------------------------------------------------------------------------------
PLANS = {'entrance': entrance, 'vestibule': vestibule, 'stoop': stoop, 'shop': shop, 'annex': annex, 'terrace': terrace, 'foot': foot, 'balcony': balcony, 'loggia': loggia}

GRANITE, TILES = 'w:granite:grey', 'w:ceramic_granite:grey'
DARKP, WOODP = 'w:fibre_panel:dark', 'w:hpl_wood'


def entrances():
    """region -> [(name, of which styles of kit.lua, builder, spec)]"""
    steel = {'rail': 'trim:steel'}
    return {
        'eeu': [
            # a panel block's stair made over: porcelain round the door, a boarded box with light over it
            ('new1', 'panel brick', 'entrance', dict(steel, w=3.4, L=.48, n=2, deep=1.6, leaf='alu2', frame='trim:anthracite', dw=1.75, double=True, top=.3, step=GRANITE, edge='trim:sign_yellow',
             portal={'mat': DARKP, 'w': .55, 'd': .18}, canopy=('box', {'d': 1.9, 'w': 3.4}), pull=True, ramp='l', fit='intercom number tubs cctv grate')),
            ('new2', 'panel brick', 'entrance', dict(steel, w=3.2, L=.32, n=1, deep=1.5, leaf='alu4', frame='trim:anthracite', dw=1.5, sidelight=.45, top=.3, step=TILES,
             portal={'mat': WOODP, 'w': .6, 'd': .2}, canopy=('box', {'d': 1.7, 'soffit': 'trim:soffit_white'}), pull=True, fit='intercom number benches bin cctv grate')),
            ('tambour1', 'panel brick modern', 'vestibule', dict(w=3.1, d=1.7, L=.32, n=1, step=GRANITE, rail='trim:steel', fit='tubs')),
            ('slab1', 'panel', 'entrance', dict(steel, w=3.6, land=3.0, L=.48, n=2, deep=1.8, leaf='bars2', frame='trim:graphite', dw=1.2, sidelight=0, top=0, dh=2.1, step='trim:concrete',
             cheeks={'mat': 'w:plaster_smooth:ochre', 't': .2, 'd': 1.9, 'h': 2.85}, canopy=('slab', {'z': 2.85, 'd': 2.15, 'w': 3.7, 'lip': 'trim:brown'}), ramp='r', fit='intercom lamp number board bench grate')),
            ('slab2', 'panel brick', 'entrance', dict(steel, w=3.2, land=2.6, L=.32, n=1, deep=1.6, leaf='steel1', frame='trim:brown', dw=1.15, dh=2.1, step='trim:concrete',
             canopy=('slab', {'z': 2.75, 'd': 1.85, 'w': 3.0, 'lip': 'trim:green'}), posts='trim:graphite', fit='intercom lamp number board benches bin')),
            ('gable1', 'brick low', 'entrance', dict(steel, w=2.7, land=2.2, L=.32, n=1, deep=1.35, leaf='steel2', frame='trim:brown', dw=1.1, dh=2.1, step='trim:stone',
             portal={'mat': 'w:brick_clinker', 'w': .32, 'd': .12, 'h': 2.62}, canopy=('gable', {'z': 2.66, 'd': 1.4, 'w': 2.5}), fit='intercom lamp number bench bin')),
            ('arc1', 'brick low', 'entrance', dict(steel, w=2.6, land=2.3, L=.48, n=2, deep=1.4, leaf='frost2', frame='trim:white', dw=1.45, sidelight=.4, dh=2.15, step=TILES, edge='trim:sign_yellow',
             canopy=('arc', {'z': 2.72, 'd': 1.55, 'w': 2.3}), ramp='l', fit='intercom number board')),
            ('portal1', 'stalin oldtown', 'entrance', dict(w=3.4, land=2.8, L=.48, n=2, deep=1.1, leaf='old1', frame='trim:brown', dw=1.6, dh=2.75, step='w:granite:grey',
             portal={'mat': 'w:rustic:sand', 'w': .62, 'd': .3, 'h': 3.55, 'cap': 'trim:limestone', 'pediment': .7}, fit='lanterns intercom grate')),
            ('portal2', 'stalin oldtown', 'entrance', dict(w=3.0, land=2.4, L=.32, n=1, deep=.95, leaf='old3', frame='trim:wood_dark', dw=1.5, dh=2.6, double=False, step='trim:stone',
             portal={'mat': 'w:limestone', 'w': .42, 'd': .22, 'h': 3.3, 'cap': 'trim:limestone'}, canopy=('glass', {'z': 3.45, 'd': 1.3, 'w': 2.6}), fit='lanterns intercom number')),
            ('arch1', 'stalin oldtown', 'entrance', dict(w=3.0, land=2.3, L=.32, n=1, deep=.9, leaf='old2', frame='trim:wood_dark', dw=1.5, dh=2.35, step='trim:stone', arch='trim:limestone', fit='lantern intercom')),
            ('lobby1', 'modern', 'entrance', dict(w=5.4, land=5.0, L=.16, n=0, deep=1.9, leaf='alu1', frame='trim:anthracite', dw=3.4, dh=2.6, double=True, sidelight=1.4, top=.4, step=GRANITE,
             portal={'mat': WOODP, 'w': .7, 'd': .35, 'h': 3.2}, canopy=('box', {'z': 2.9, 'd': 2.3, 'w': 5.4, 't': .34}), pull=True, glass='open:glass_office', fit='tubs intercom cctv')),
            ('lobby2', 'modern', 'entrance', dict(w=4.6, land=4.2, L=.16, n=0, deep=1.6, leaf='alu3', frame='trim:black', dw=2.9, dh=2.6, double=True, sidelight=1.1, top=.4, step=TILES,
             portal={'mat': 'w:travertine', 'w': .6, 'd': .45, 'h': 3.25, 'cap': 'trim:black'}, pull=True, glass='open:glass_warm', fit='tubs intercom lamp', topiary='cone')),
            ('flat1', 'panel brick low flat', 'entrance', dict(flat=True, w=2.7, leaf='bars1', frame='trim:graphite', dw=1.2, dh=2.15, step='trim:concrete', portal={'mat': DARKP, 'w': .45, 'd': .12, 'h': 2.6},
             canopy=('slab', {'z': 2.62, 'd': .6, 'w': 2.5, 't': .12, 'mat': 'trim:anthracite'}), fit='intercom lamp number')),
            ('flat2', 'panel brick modern flat', 'entrance', dict(flat=True, w=2.9, leaf='alu2', frame='trim:anthracite', dw=1.5, dh=2.25, top=.0, double=True, step=TILES, portal={'mat': WOODP, 'w': .5, 'd': .14, 'h': 2.7},
             canopy=('box', {'z': 2.72, 'd': .6, 'w': 2.7, 't': .2, 'soffit': 'trim:soffit_white'}), pull=True, fit='intercom cctv')),
            ('flat3', 'stalin oldtown flat', 'entrance', dict(flat=True, w=2.8, leaf='old1', frame='trim:brown', dw=1.5, dh=2.7, step='trim:stone', portal={'mat': 'w:limestone', 'w': .4, 'd': .2, 'h': 3.2, 'cap': 'trim:limestone'}, fit='lantern intercom')),
        ],
        'ceu': [
            ('town1', 'euro oldtown low', 'entrance', dict(w=2.8, land=2.0, L=.32, n=1, deep=.7, leaf='town1', frame='trim:wood_dark', dw=1.25, dh=2.75, top=.55, step='trim:stone',
             portal={'mat': 'w:sandstone', 'w': .36, 'd': .16, 'h': 3.35, 'cap': 'trim:limestone'}, fit='lanterns intercom')),
            ('town2', 'euro oldtown', 'entrance', dict(w=3.0, land=2.2, L=.16, n=0, deep=.6, leaf='french', frame='trim:blue', dw=1.6, dh=2.8, step='w:granite:grey', arch=None,
             portal={'mat': 'w:limestone', 'w': .4, 'd': .2, 'h': 3.4, 'cap': 'trim:limestone'}, fit='intercom lantern')),
            ('arch1', 'euro oldtown', 'entrance', dict(w=3.0, land=2.2, L=.16, n=0, deep=.55, leaf='town2', frame='trim:wood_dark', dw=1.5, dh=2.4, step='trim:stone', arch='trim:sand', fit='lantern intercom')),
            ('glass1', 'euro low panel brick', 'entrance', dict(w=3.0, land=2.4, L=.32, n=1, deep=1.3, leaf='alu2', frame='trim:anthracite', dw=1.6, sidelight=.55, dh=2.25, step=GRANITE, rail='trim:steel',
             portal={'mat': 'w:ceramic_granite:cream', 'w': .5, 'd': .1}, canopy=('glass', {'z': 2.85, 'd': 1.4, 'w': 2.8}), pull=True, fit='intercom number board mail tubs', topiary='low')),
            ('block1', 'panel low brick', 'entrance', dict(w=3.2, land=2.8, L=.48, n=2, deep=1.6, leaf='frost2', frame='trim:white', dw=1.6, sidelight=.5, dh=2.2, step='trim:concrete', rail='trim:steel',
             canopy=('slab', {'z': 2.85, 'd': 1.8, 'w': 3.2, 'lip': 'trim:white', 't': .16}), ramp='r', fit='intercom number board mail lamp bin')),
            ('lobby1', 'modern', 'entrance', dict(w=4.6, land=4.2, L=.05, n=0, deep=1.5, leaf='alu1', frame='trim:black', dw=2.9, dh=2.6, double=True, sidelight=1.1, top=.35, step=TILES,
             portal={'mat': DARKP, 'w': .65, 'd': .4, 'h': 3.2}, pull=True, glass='open:glass_office', canopy=('box', {'z': 2.85, 'd': 1.6, 'w': 4.4, 't': .22}), fit='intercom tubs')),
            ('flat1', 'euro oldtown low flat', 'entrance', dict(flat=True, w=2.4, leaf='town1', frame='trim:wood_dark', dw=1.2, dh=2.7, top=.5, step='trim:stone', portal={'mat': 'w:limestone', 'w': .32, 'd': .14, 'h': 3.2, 'cap': 'trim:limestone'}, fit='lantern intercom')),
            ('flat2', 'modern panel brick flat', 'entrance', dict(flat=True, w=2.7, leaf='alu2', frame='trim:anthracite', dw=1.5, dh=2.25, sidelight=.45, step=TILES, portal={'mat': 'w:ceramic_granite:grey', 'w': .45, 'd': .1, 'h': 2.6},
             canopy=('box', {'z': 2.62, 'd': .6, 'w': 2.5, 't': .16, 'soffit': 'trim:soffit_white'}), pull=True, fit='intercom')),
        ],
        'brit': [
            ('portico1', 'british', 'entrance', dict(w=3.0, land=2.7, L=.48, n=2, deep=1.35, leaf='open:door_brit_blue', frame='trim:white', dw=1.15, dh=2.6, top=.5, step='trim:stone', rail='trim:black', mid=0,
             portal={'mat': 'w:plaster_smooth:white', 'w': .42, 'd': .12, 'h': 3.25, 'columns': 'trim:white'}, canopy=('slab', {'z': 3.25, 'd': 1.45, 'w': 2.7, 't': .34, 'mat': 'trim:white', 'lip': 'trim:white'}), fit='lantern intercom')),
            ('area1', 'british', 'stoop', dict(w=4.6, L=.5, n=2, at=2.9, sw=1.5, deep=.9, leaf='open:door_brit_red', portal='trim:white', frame='trim:white', step='trim:stone', area=True, dh=2.6)),
            ('brick1', 'british brick', 'entrance', dict(w=2.6, land=2.0, L=.16, n=0, deep=1.0, leaf='pub', frame='trim:white', dw=1.15, dh=2.35, step='trim:stone',
             portal={'mat': 'w:brick_red_brit', 'w': .3, 'd': .14, 'h': 2.75, 'cap': 'trim:stone'}, canopy=('gable', {'z': 2.85, 'd': 1.1, 'w': 2.3, 'cover': 'r:slate:slate', 'trim': 'trim:white', 'pitch': 35}), fit='lantern intercom tubs', tub='trim:clay')),
            ('block1', 'modern low brick panel', 'entrance', dict(w=3.2, land=2.8, L=.32, n=1, deep=1.6, leaf='upvc', frame='trim:white', dw=1.6, sidelight=.5, dh=2.2, step='trim:concrete', rail='trim:steel',
             cheeks={'mat': 'w:brick_red_brit', 't': .22, 'd': 1.7, 'h': 2.8, 'cap': 'trim:stone'}, canopy=('slab', {'z': 2.85, 'd': 1.9, 'w': 3.4, 't': .16}), ramp='r', fit='intercom number lamp mail board bin')),
            ('lobby1', 'modern', 'entrance', dict(w=4.4, land=4.0, L=.05, n=0, deep=1.5, leaf='alu1', frame='trim:anthracite', dw=2.8, dh=2.6, double=True, sidelight=1.0, top=.35, step=TILES,
             portal={'mat': 'w:brick_clinker', 'w': .65, 'd': .35, 'h': 3.2}, canopy=('box', {'z': 2.85, 'd': 1.7, 'w': 4.2, 't': .24}), pull=True, glass='open:glass_office', fit='intercom tubs')),
            ('flat1', 'british brick low flat', 'entrance', dict(flat=True, w=2.3, leaf='open:door_brit_green', frame='trim:white', dw=1.1, dh=2.6, top=.5, step='trim:stone', portal={'mat': 'w:plaster_smooth:white', 'w': .3, 'd': .12, 'h': 3.1, 'cap': 'trim:white'}, fit='lantern intercom')),
            ('flat2', 'modern panel flat', 'entrance', dict(flat=True, w=2.7, leaf='alu2', frame='trim:anthracite', dw=1.5, dh=2.25, sidelight=.45, step=TILES, portal={'mat': 'w:brick_clinker', 'w': .45, 'd': .1, 'h': 2.6},
             canopy=('box', {'z': 2.62, 'd': .6, 'w': 2.5, 't': .16}), pull=True, fit='intercom')),
        ],
        'usa': [
            ('stoop1', 'american', 'stoop', dict(w=3.4, L=1.15, n=6, leaf='brown', portal='trim:clay', step='w:brownstone', dh=2.55)),
            ('stoop2', 'american', 'stoop', dict(w=4.4, L=.95, n=5, at=1.6, leaf='brown2', portal='trim:limestone', step='trim:stone', area=True, dh=2.55)),
            ('awning1', 'american modern', 'entrance', dict(w=3.4, land=2.6, L=.16, n=0, deep=1.0, leaf='alu1', frame='trim:brass', dw=1.9, dh=2.5, double=True, top=.35, step=GRANITE,
             portal={'mat': 'w:limestone', 'w': .5, 'd': .2, 'h': 3.2, 'cap': 'trim:limestone'}, canopy=('tunnel', {'z': 2.65, 'd': 2.9, 'w': 2.3}), pull=True, fit='lanterns tubs', topiary='cone')),
            ('steel1', 'american low brick', 'entrance', dict(w=2.8, land=2.1, L=.48, n=2, deep=1.2, leaf='open:door_us_black', frame='trim:black', dw=1.15, dh=2.6, top=.5, step='trim:concrete', rail='trim:black',
             portal={'mat': 'w:brick_us', 'w': .36, 'd': .14, 'h': 3.2, 'cap': 'trim:limestone'}, fit='lantern intercom number')),
            ('lobby1', 'modern', 'entrance', dict(w=5.0, land=4.6, L=.05, n=0, deep=1.8, leaf='alu3', frame='trim:black', dw=3.2, dh=2.7, double=True, sidelight=1.2, top=.4, step=GRANITE,
             portal={'mat': 'w:brick_clinker', 'w': .7, 'd': .4, 'h': 3.3}, canopy=('box', {'z': 2.95, 'd': 2.2, 'w': 5.0, 't': .28, 'skin': 'trim:black'}), pull=True, glass='open:glass_warm', fit='tubs intercom')),
            ('flat1', 'american modern low brick flat', 'entrance', dict(flat=True, w=2.5, leaf='open:door_us_wood', frame='trim:black', dw=1.2, dh=2.6, top=.5, step='trim:stone', portal={'mat': 'w:limestone', 'w': .35, 'd': .14, 'h': 3.1, 'cap': 'trim:limestone'}, fit='lantern intercom')),
        ],
        'med': [
            ('arch1', 'med low', 'entrance', dict(w=3.0, land=2.2, L=.32, n=1, deep=.7, leaf='medwood', frame='trim:wood_dark', dw=1.4, dh=2.3, step='w:travertine', arch='trim:limestone', fit='lantern intercom')),
            ('marble1', 'med low euro', 'entrance', dict(w=2.9, land=2.2, L=.16, n=0, deep=.8, leaf='bars3', frame='trim:black', dw=1.6, sidelight=.45, dh=2.55, top=.4, step='w:travertine',
             portal={'mat': 'w:travertine', 'w': .42, 'd': .14, 'h': 3.1, 'cap': 'trim:limestone'}, fit='intercom number lamp tubs', tub='trim:terracotta')),
            ('awn1', 'med', 'entrance', dict(w=2.9, land=2.3, L=.32, n=1, deep=.95, leaf='medmetal', frame='trim:graphite', dw=1.3, dh=2.5, top=.4, step='trim:stone',
             portal={'mat': 'w:azulejo', 'w': .4, 'd': .1, 'h': 2.95}, canopy=('glass', {'z': 3.1, 'd': 1.0, 'w': 2.4}), fit='intercom lantern')),
            ('lobby1', 'modern', 'entrance', dict(w=4.6, land=4.2, L=.16, n=0, deep=1.7, leaf='alu1', frame='trim:anthracite', dw=2.9, dh=2.6, double=True, sidelight=1.1, top=.35, step='w:travertine',
             portal={'mat': 'w:travertine', 'w': .65, 'd': .4, 'h': 3.2}, canopy=('box', {'z': 2.9, 'd': 1.9, 'w': 4.6, 't': .26, 'skin': 'trim:white', 'soffit': 'trim:soffit_white'}), pull=True, glass='open:glass_office', fit='tubs intercom', tub='trim:white')),
            ('flat1', 'med low euro modern flat', 'entrance', dict(flat=True, w=2.5, leaf='medwood', frame='trim:wood_dark', dw=1.3, dh=2.55, top=.4, step='trim:limestone', portal={'mat': 'w:travertine', 'w': .35, 'd': .12, 'h': 3.0, 'cap': 'trim:limestone'}, fit='lantern intercom')),
        ],
        'gen': [
            ('slab1', 'panel low brick med', 'entrance', dict(w=3.2, land=2.7, L=.32, n=1, deep=1.6, leaf='bars3', frame='trim:graphite', dw=1.7, sidelight=.5, dh=2.3, step=TILES, rail='trim:steel',
             cheeks={'mat': 'trim:tile_beige', 't': .24, 'd': .4, 'h': 2.9}, canopy=('slab', {'z': 2.9, 'd': 1.8, 'w': 3.3, 'lip': 'trim:terracotta', 't': .16}), posts='trim:lightgrey', fit='intercom number mail board tubs lamp', topiary='low', tub='trim:clay')),
            ('steel1', 'low panel med', 'entrance', dict(w=2.8, land=2.2, L=.16, n=0, deep=1.1, leaf='steel3', frame='trim:green', dw=1.3, dh=2.2, step='trim:concrete',
             portal={'mat': 'trim:tile_green', 'w': .4, 'd': .1, 'h': 2.7}, canopy=('arc', {'z': 2.8, 'd': 1.2, 'w': 2.4}), fit='intercom number lamp bin')),
            ('lobby1', 'modern', 'entrance', dict(w=5.0, land=4.6, L=.32, n=1, deep=2.0, leaf='alu3', frame='trim:black', dw=3.2, dh=2.6, double=True, sidelight=1.2, top=.4, step=GRANITE, rail='trim:steel',
             portal={'mat': 'w:granite:stone', 'w': .7, 'd': .4, 'h': 3.35}, canopy=('box', {'z': 3.05, 'd': 2.4, 'w': 5.0, 't': .3}), pull=True, glass='open:glass_warm', fit='tubs intercom cctv', topiary='cone')),
            ('flat1', 'low panel med modern brick flat', 'entrance', dict(flat=True, w=2.7, leaf='bars3', frame='trim:graphite', dw=1.4, dh=2.3, step=TILES, portal={'mat': 'w:granite:stone', 'w': .4, 'd': .1, 'h': 2.7},
             canopy=('slab', {'z': 2.72, 'd': .6, 'w': 2.5, 't': .12, 'mat': 'trim:anthracite'}), fit='intercom number lamp')),
        ],
    }


# The shops of a region: its joinery, and the trades every street has (the second number: how many
# of ten such places are of it, for a front the map knows nothing about; 0: only where it does)
TRADES = {'cafe': 9, 'grocery': 9, 'pharmacy': 7, 'bakery': 6, 'flowers': 5, 'hairdresser': 7, 'clothes': 5, 'electronics': 4, 'hardware': 3, 'alcohol': 3, 'optician': 3,
          'pet': 3, 'post': 3, 'restaurant': 5, 'beauty': 5, 'dentist': 3, 'books': 2, 'furniture': 1, 'jewellery': 1, 'shoes': 2, 'toys': 1, 'supermarket': 1, 'chemist': 1,
          'greengrocer': 3, 'butcher': 2, 'bank': 2}
WIDE = {'cafe': 6.2, 'grocery': 6.2, 'pharmacy': 6.2, 'bakery': 4.4, 'flowers': 4.4, 'hairdresser': 4.6, 'clothes': 6.6, 'electronics': 4.8, 'hardware': 6.2, 'alcohol': 4.6,
        'optician': 4.8, 'pet': 5.2, 'post': 5.0, 'restaurant': 7.4, 'beauty': 4.4, 'dentist': 5.0, 'books': 5.0, 'furniture': 8.6, 'jewellery': 4.4, 'shoes': 5.4, 'toys': 5.0,
        'supermarket': 9.6, 'chemist': 6.4, 'greengrocer': 5.0, 'butcher': 4.6, 'bank': 6.6}
SMALL = ('cafe', 'grocery', 'pharmacy', 'flowers', 'clothes')          # these come in a narrow front too


def eeu(trade, k):
    calm = k % 3 != 1                                           # the calm boards of a city's own rules, or the trade's colour
    look = [dict(frame='trim:anthracite', pier='w:ceramic_granite:grey', step=GRANITE), dict(frame='trim:white', pier='w:ceramic_granite:cream', step=TILES),
            dict(frame='trim:anthracite', pier=DARKP, step=GRANITE), dict(frame='trim:black', pier=WOODP, step=TILES)][k % 4]
    board = {0: 'trim:anthracite', 2: 'trim:graphite', 3: 'trim:black'}.get(k % 4) if calm else None
    s = dict(look, board=board, L=(.16, .48, .32)[k % 3], edge='trim:sign_yellow' if k % 3 == 1 else None, rail='trim:steel', ac=(None, 'new', None, 'old')[(k * 3) % 4], low=.12 if k % 4 == 2 else .4)
    if trade in ('cafe', 'bakery', 'flowers', 'restaurant'):
        s.update(board='trim:black' if k % 2 else 'trim:green', pier=WOODP, frame='trim:black', awning=True, reach=.9, low=.3, L=.16, inside='trim:wood', goose=trade != 'flowers', ac=None)
    if trade == 'pharmacy':
        s.update(board='trim:white', frame='trim:white', pier='w:ceramic_granite:cream', strip='trim:sign_green', ink='dark')
    if trade in ('dentist', 'beauty', 'optician'):
        s.update(board='trim:white', ink='dark', low=.12, frame='trim:anthracite')
    return s


def ceu(trade, k):
    s = [dict(frame='trim:anthracite', pier='w:sandstone'), dict(frame='trim:black', pier='w:plaster_smooth:white'), dict(frame='trim:green', pier='w:limestone', leaf='wood4'),
         dict(frame='trim:brown', pier='w:plaster_smooth:cream', leaf='wood2')][k % 4]
    s = dict(s, board=('trim:anthracite', 'trim:white', 'trim:green', 'trim:brown')[k % 4], L=.12, low=(.15, .45)[k % 2], step='trim:stone', transom=.45 if k % 2 else 0, bh=.54, goose=k % 3 == 0)
    if trade in AWNING:
        s.update(awning=True, long=k % 2 == 0, reach=1.15)
    return s


def brit(trade, k):
    paint = ('trim:green', 'trim:sign_navy', 'trim:burgundy', 'trim:black', 'trim:cream', 'trim:sign_teal')[k % 6]
    return dict(frame=paint, pier=paint, riser=paint, board=paint, console=True, panel=True, L=.12, low=.55, transom=.42, bh=.55, cap=paint, capt=.1, over=.14, front=.36, step='trim:stone',
                leaf=('wood3', 'pub', 'wood4')[k % 3], pane=.95, awning=trade in AWNING and k % 2 == 0, goose=k % 2 == 1, pull=False, glow=False, bladeframe=paint if paint != 'trim:cream' else 'trim:black')


def usa(trade, k):
    s = dict(frame=('trim:black', 'trim:alu', 'trim:green')[k % 3], pier=('w:brick_us', 'w:brick_red', 'w:limestone')[k % 3], board=('trim:black', None, 'trim:green')[k % 3], L=.1, low=(.5, .3)[k % 2],
             transom=.5, bh=.7, goose=k % 2 == 0, step='trim:concrete', cap='trim:limestone', capt=.1, over=.1, pw=.4)
    if k % 2 or trade in AWNING:
        s.update(awning=True, long=True, reach=1.2, drop=.6, valance=.24)
    return s


def med(trade, k):
    s = dict(frame=('trim:alu', 'trim:brown', 'trim:black')[k % 3], pier=('w:travertine', 'w:stucco_warm:sand', 'w:travertine')[k % 3], board=(None, 'trim:cream', 'trim:black')[k % 3], L=.12, low=(.35, .12)[k % 2],
             bh=.6, step='w:travertine', shutter=True, ac=(None, 'new')[k % 2], cap='trim:limestone')
    if k % 3 != 2 or trade in AWNING:
        s.update(awning=True, long=True, reach=1.3, drop=.5)
    return s


def gen(trade, k):
    return dict(frame=('trim:alu', 'trim:black')[k % 2], pier=('trim:tile_white', 'trim:tile_beige', 'w:granite:stone')[k % 3], board=None if k % 4 else 'trim:white', L=.16, low=(.4, .12)[k % 2], bh=.85, step=TILES,
                shutter=True, ac=('new', 'old')[k % 2], rim=True, high=2.4, awning=trade in AWNING and k % 2 == 0)


REGIONS = {'eeu': eeu, 'ceu': ceu, 'brit': brit, 'usa': usa, 'med': med, 'gen': gen}
FITS = {'cafe': 'aframe menu tubs', 'restaurant': 'menu tubs aframe', 'bakery': 'aframe poster', 'grocery': 'poster sale day', 'supermarket': 'poster sale trolleys', 'pharmacy': 'day',
        'flowers': 'buckets', 'clothes': 'poster sale', 'shoes': 'poster sale', 'electronics': 'poster sale', 'greengrocer': 'crates', 'post': 'day', 'hardware': 'sale', 'alcohol': 'day', 'toys': 'sale',
        'beauty': 'aframe', 'furniture': 'sale'}


def models(region=None):
    """[(name, region, group, styles, builder, spec)]; the name is the file's."""
    out = []
    for reg, rows in entrances().items():
        for name, styles, plan, spec in rows:
            out.append((f'{reg}_ent_{name}', reg, 'ent', styles, plan, spec))
    for reg, look in REGIONS.items():
        for k, trade in enumerate(TRADES):
            j = k + list(REGIONS).index(reg)
            s = dict(look(trade, j), trade=trade, w=WIDE[trade], seed=j, fit=FITS.get(trade, ''))
            out.append((f'{reg}_shop_{trade}', reg, 'shop', trade, 'shop', s))
            if trade in SMALL:
                s = dict(look(trade, j + 1), trade=trade, w=4.0 if trade != 'cafe' else 3.6, seed=j + 1, fit=FITS.get(trade, '').replace('tubs', ''))
                out.append((f'{reg}_shop_{trade}_s', reg, 'shop', trade, 'shop', s))
    for k, (trade, w, along, skin, board) in enumerate((('dentist', 6.0, True, 'w:ceramic_granite:cream', None), ('beauty', 5.6, False, 'w:ceramic_granite:grey', None), ('office', 6.2, True, DARKP, None),
                                                        ('hairdresser', 5.8, False, 'w:hpl_wood', None), ('grocery', 6.6, True, 'w:ceramic_granite:grey', None))):
        out.append((f'eeu_annex_{trade}', 'eeu', 'annex', trade, 'annex', dict(trade=trade, w=w, along=along, skin=skin, seed=k, at=w * (.42 if along else .34), L=(1.05, .88, 1.22)[k % 3], leaf=('frost1', 'alu3', 'alu1')[k % 3])))
    for name, spec in {'deck': dict(w=5.2, deck=True, umbrella=('awn_beige',), hedge=True, d=2.3), 'plain': dict(w=4.2, umbrella=('awn_red', 'awn_beige'), tubs=True, seat='trim:wood', d=1.9),
                       'steel': dict(w=4.4, top='trim:white', seat='trim:anthracite', leg='trim:steel', tubs=True, d=1.8), 'dark': dict(w=5.0, umbrella=('awn_navy',), screen=True, square=True, top='trim:wood_dark', d=2.0),
                       'bistro': dict(w=3.6, seat='trim:awn_red', top='trim:stone', d=1.5, **{'from': .7}), 'green': dict(w=5.0, umbrella=('awn_green',), tubs=True, d=2.0)}.items():
        out.append((f'all_terrace_{name}', 'all', 'terrace', '', 'terrace', dict(spec, seed=len(out))))
    for name, what, w, seed in (('locker', 'locker', 3.4, 0), ('locker2', 'locker', 2.3, 1), ('vending', 'vending', 2.0, 0), ('atm', 'atm', 1.2, 0), ('cellar', 'cellar', 2.6, 0), ('cabinets', 'cabinets', 1.6, 0),
                                ('fans', 'fans', 2.2, 0), ('fan', 'fans', 1.1, 1), ('bikes', 'bikes', 3.0, 0), ('bench', 'bench', 2.2, 0), ('bench2', 'bench', 2.2, 1), ('tubs', 'tubs', 1.6, 0), ('cones', 'tubs', 1.6, 1),
                                ('pots', 'tubs', 1.6, 2), ('hedge', 'hedge', 2.4, 0), ('hedge2', 'hedge', 2.4, 1), ('poster1', 'poster', 1.3, 0), ('poster2', 'poster', 1.3, 1), ('poster3', 'poster', 1.3, 4),
                                ('poster4', 'poster', 1.3, 2), ('well', 'grille', 1.5, 0), ('mail', 'mail', 1.4, 0)):
        out.append((f'all_foot_{name}', 'all', 'foot', what, 'foot', dict(w=w, what=what, seed=seed)))
    out += balconies()
    return [r for r in out if not region or r[1] == region]


def balconies():
    """What hangs on the bays of a style of kit.lua (its letter B): a storey tall, stacked."""
    white, brown, dark = {'frame': 'trim:white'}, {'frame': 'trim:brown', 'pane': .6}, {'frame': 'trim:anthracite'}
    warm = ('open:glass_net1', 'open:glass_dark1', 'open:glass_sky2', 'open:glass_plant1')
    rows = {
        'panel': [
            ('pvc', 'glazed', dict(skin='trim:lightgrey', rib=.42, glazed=white)), ('pvc2', 'glazed', dict(skin='trim:cream', glazed=dict(white, glass=warm), fit='fan')),
            ('wood', 'glazed', dict(skin='trim:lightgrey', rib=.3, glazed=brown, seed=1)), ('tall', 'glazed', dict(glazed=dict(white, low=True, kick=.9, kickmat='trim:sign_teal'), seed=2)),
            ('dark', 'glazed', dict(skin='trim:anthracite', glazed=dict(dark, glass=warm), seed=3)),
            ('open', 'open', dict(skin='trim:lightgrey', rib=.42, fit='laundry boxes')), ('open2', 'open', dict(skin='trim:mint', rib=.3, fit='boxes dish bike')), ('open3', 'open', dict(skin='trim:cream', fit='pots chairs')),
        ],
        'brick': [
            ('pvc', 'glazed', dict(skin='trim:lightgrey', rib=.3, glazed=white, d=.95)), ('wood', 'glazed', dict(skin='trim:mint', rib=.3, glazed=brown, d=.95, seed=2)),
            ('tin', 'glazed', dict(skin='trim:zinc', rib=.16, glazed=dict(white, glass=warm), d=.95, seed=1)),
            ('open', 'open', dict(guard='bars', rail='trim:graphite', d=.95, fit='laundry boxes')), ('open2', 'open', dict(skin='trim:zinc', rib=.16, d=.95, fit='dish boxes')), ('open3', 'open', dict(guard='bars', rail='trim:green', d=.95, fit='pots chairs bike')),
        ],
        'stalin': [
            ('stone', 'open', dict(guard='solid', skin='trim:limestone', slab='trim:limestone', over=.05, d=1.0, fit='pots')), ('iron', 'open', dict(guard='iron', rail='trim:black', slab='trim:limestone', d=1.0, fit='chairs')),
        ],
        'modern': [
            ('glass', 'open', dict(guard='glass', rail='trim:steel', slab='trim:white', d=1.35, fit='chairs tree')), ('glass2', 'open', dict(guard='glass', rail='trim:anthracite', slab='trim:lightgrey', d=1.35, seed=1, fit='tree')),
            ('bars', 'open', dict(guard='bars', rail='trim:anthracite', slab='trim:anthracite', d=1.3, fit='chairs bike')), ('pano', 'glazed', dict(glazed=dict(dark, low=True, kick=.0, pane=.95), slab='trim:anthracite', d=1.3)),
            ('pano2', 'glazed', dict(glazed=dict(dark, low=True, kick=.95, kickmat='trim:wood', glass=warm), slab='trim:white', d=1.3, seed=1)),
        ],
        'euro': [
            ('iron', 'open', dict(guard='iron', rail='trim:black', slab='trim:limestone', d=.7, gh=.98, fit='pots')), ('iron2', 'open', dict(guard='bars', rail='trim:black', slab='trim:limestone', d=.7, seed=1, fit='tree')),
            ('solid', 'open', dict(guard='solid', skin='trim:white', slab='trim:white', d=1.1, fit='pots chairs', over=.02)),
        ],
        'med': [
            ('iron', 'open', dict(guard='iron', rail='trim:black', slab='trim:limestone', d=.8, fit='pots')), ('blind', 'open', dict(guard='bars', rail='trim:black', slab='trim:white', d=.95, fit='blind chairs')),
            ('blind2', 'open', dict(guard='solid', skin='trim:white', slab='trim:white', d=1.1, over=.02, fit='blind pots', cloth=('trim:awn_orange', 'trim:awn_beige'), seed=1)), ('laundry', 'open', dict(guard='bars', rail='trim:black', slab='trim:limestone', d=.8, seed=2, fit='laundry fan')),
        ],
    }
    out = []
    for style, list_ in rows.items():
        for name, kind, spec in list_:
            out.append((f'bal_{style}_{name}', style, 'bal', kind, 'balcony', dict(dict(w={'panel': 2.75, 'brick': 2.65, 'stalin': 2.5, 'modern': 2.9, 'euro': 2.0, 'med': 2.1}[style]), **spec)))
    return out


def words(x):
    from . import styles
    return styles.words(x)


def kinds():
    """The material words the pieces need beside the sheets: their pictures and gains (prep.py)."""
    found = {'r:metal_tile:choco', 'r:slate:slate', 'r:profiled:graphite'}
    for row in models():
        found.update(words(row[5]))
    return found


def build(row, detail):
    from .geo import Mesh
    m = Mesh(detail)
    PLANS[row[4]](m, row[5])
    return m


del unit
