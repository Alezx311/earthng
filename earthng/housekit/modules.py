"""The modules a house is put together from: a wall with its openings, a window with its reveal, frame
and sill, doors, roofs with eaves, gutters and ridge, porches, railings, chimneys, fittings.

Every module draws into a geo.Mesh and knows its three levels of detail: 0 from the pavement, 1 from
the next street, 2 from the hill. Numbers are metres off real parts: a PVC frame shows 55 mm and a
sash 50, a sill hangs 40 mm over the wall, a gutter is 125 mm wide.
"""
import math

from .geo import Frame, add, clip, cross, dot, facade, mul, newell, sub, unit

INF = 1e9


def quiet(fn):
    """A fitting that leaves the light baked into the walls alone (geo.Mesh.soft)."""
    def draw(m, *a, **k):
        with m(quiet=True):
            return fn(m, *a, **k)
    draw.__doc__ = fn.__doc__
    return draw


def pick(items, seed):
    return items[seed % len(items)]


# --- walls ------------------------------------------------------------------------------------
def cuts(a, b, fixed, step):
    """Lines across [a, b]: the fixed ones and between them none further apart than step."""
    xs = [a]
    for v in sorted(min(b, max(a, v)) for v in (*fixed, b)):
        if v - xs[-1] < 1e-4:
            continue
        n = max(1, math.ceil((v - xs[-1]) / step - 1e-6))
        x0 = xs[-1]
        xs += [x0 + (v - x0) * k / n for k in range(1, n + 1)]
    return xs


def wall(m, f, outline, mat, openings=(), panels=(), step=1.1, rows=()):
    """A wall in the frame f: a convex outline [(u, v)] with rectangular openings and panels of
    another cladding that stand proud of it.

    openings: {'u', 'v', 'w', 'h', 'draw': fn(m, f, u, v, w, h, base material)}
    panels:   {'u', 'v', 'w', 'h', 'mat', 'd': how far proud}"""
    us, vs = [p[0] for p in outline], [p[1] for p in outline]
    u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
    near = m.detail == 0
    holes = [(o['u'], o['v'], o['u'] + o['w'], o['v'] + o['h']) for o in openings] if near else []
    boards = [(p['u'], p['v'], p['u'] + p['w'], p['v'] + p['h'], p['mat'], p.get('d', .035) if near else 0.) for p in panels]
    fu = [x for h in holes for x in (h[0], h[2])] + [x for b in boards for x in (b[0], b[2])]
    fv = [y for h in holes for y in (h[1], h[3])] + [y for b in boards for y in (b[1], b[3])]
    if near:
        fu += [u0 + .35, u1 - .35]
        fv += [v0 + .4, *rows]
    fu += [p[0] for p in outline]
    fv += [p[1] for p in outline]
    grid_u, grid_v = cuts(u0, u1, fu, step if near else INF), cuts(v0, v1, fv, step if near else INF)
    edges = []
    for k, p in enumerate(outline):
        q = outline[(k + 1) % len(outline)]
        n = (-(q[1] - p[1]), q[0] - p[0])               # inward of a counter-clockwise outline
        edges.append((n[0], n[1], 0., n[0] * p[0] + n[1] * p[1]))
    for i in range(len(grid_u) - 1):
        a, b = grid_u[i], grid_u[i + 1]
        for j in range(len(grid_v) - 1):
            c, d = grid_v[j], grid_v[j + 1]
            cu, cv = (a + b) / 2, (c + d) / 2
            if any(h[0] < cu < h[2] and h[1] < cv < h[3] for h in holes):
                continue
            kind, depth = mat, 0.
            for x0, y0, x1, y1, other, proud in boards:
                if x0 < cu < x1 and y0 < cv < y1:
                    kind, depth = other, proud
            cell = [(a, c, 0.), (b, c, 0.), (b, d, 0.), (a, d, 0.)]
            for e in edges:
                cell = clip(cell, e) if cell else cell
            if cell:
                m.poly(kind, [f.at(p[0], depth, p[1]) for p in cell], [(p[0], p[1]) for p in cell])
    if near:
        for x0, y0, x1, y1, other, proud in boards:
            if proud > 0:
                m.box(other, f, x0, x1, 0, proud, y0, y1, skip='fb')
    for o in openings:
        cu, cv = o['u'] + o['w'] / 2, o['v'] + o['h'] / 2
        kind, depth = mat, 0.
        for x0, y0, x1, y1, other, proud in boards:
            if x0 < cu < x1 and y0 < cv < y1:
                kind, depth = other, proud
        o['draw'](m, f.moved(0, depth, 0), o['u'], o['v'], o['w'], o['h'], kind)


def ringface(m, mat, f, u0, v0, u1, v1, w, front, back, outside=None):
    """A frame of bars: mitred fronts and the inner sides back to the pane (outside: a depth its
    outer sides go back to as well)."""
    a, b = (u0, v0, u1, v1), (u0 + w, v0 + w, u1 - w, v1 - w)
    O = [(a[0], a[1]), (a[2], a[1]), (a[2], a[3]), (a[0], a[3])]
    I = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
    for k in range(4):
        n = (k + 1) % 4
        m.quad(mat, f.at(O[k][0], front, O[k][1]), f.at(O[n][0], front, O[n][1]), f.at(I[n][0], front, I[n][1]), f.at(I[k][0], front, I[k][1]))
        m.quad(mat, f.at(I[k][0], front, I[k][1]), f.at(I[n][0], front, I[n][1]), f.at(I[n][0], back, I[n][1]), f.at(I[k][0], back, I[k][1]))
        if outside is not None:
            m.quad(mat, f.at(O[k][0], outside, O[k][1]), f.at(O[n][0], outside, O[n][1]), f.at(O[n][0], front, O[n][1]), f.at(O[k][0], front, O[k][1]))


def reveal(m, mat, f, u, v, w, h, depth, floor=True):
    p = f.at
    m.quad(mat, p(u, 0, v), p(u, -depth, v), p(u, -depth, v + h), p(u, 0, v + h))
    m.quad(mat, p(u + w, -depth, v), p(u + w, 0, v), p(u + w, 0, v + h), p(u + w, -depth, v + h))
    m.quad(mat, p(u, -depth, v + h), p(u + w, -depth, v + h), p(u + w, 0, v + h), p(u, 0, v + h))
    if floor:
        m.quad(mat, p(u, 0, v), p(u + w, 0, v), p(u + w, -depth, v), p(u, -depth, v))


def pane(m, cell, f, u0, v0, u1, v1, d, whole):
    """Glass with what is behind it: the sheet's picture spans the whole window, unstretched."""
    U0, V0, U1, V1 = whole
    size = max(U1 - U0, V1 - V0, 1.1)
    cu, cv = (U0 + U1) / 2, V0
    s = lambda u: .5 + (u - cu) / size
    t = lambda v: (v - cv) / size
    m.quad(cell, f.at(u0, d, v0), f.at(u1, d, v0), f.at(u1, d, v1), f.at(u0, d, v1),
           [(s(u0), t(v0)), (s(u1), t(v0)), (s(u1), t(v1)), (s(u0), t(v1))])


def window(spec, seed=0):
    """A window by its spec, to be put into a wall's opening.

    frame: the bars' paint; sashes: how many side by side, or their widths; hung: the sashes slide
    one over the other; bars: (columns, rows) of glazing bars a sash; reveal; sill: its paint or
    None; casing: {'mat', 'w', 'd', 'head'} boards round it; shutters: {'mat', 'w'}; box: a
    roller shutter's box, its paint; lintel / surround: {'mat', 'h'}; glass: cells to draw from."""
    def draw(m, f, u, v, w, h, base):
        s = spec
        glass = 'open:' + pick(s.get('glass') or GLASS, seed)
        frame = s['frame']
        r = s.get('reveal', .14)
        sashes = s.get('sashes', 2)
        widths = [1 / sashes] * sashes if isinstance(sashes, int) else [x / sum(sashes) for x in sashes]
        if m.detail == 2:
            m.card(glass, f, u, v, u + w, v + h, .02)
            return
        if m.detail == 1:
            m.quad(frame, f.at(u, .02, v), f.at(u + w, .02, v), f.at(u + w, .02, v + h), f.at(u, .02, v + h))
            x = u
            for share in widths:
                pane(m, glass, f, x + .07, v + .08, x + w * share - .05, v + h - .08, .035, (u, v, u + w, v + h))
                x += w * share
        else:
            reveal(m, s.get('revealmat') or base, f, u, v, w, h, r, floor=True)
            fw, sw = s.get('fw', .055), s.get('sw', .05)
            ringface(m, frame, f, u, v, u + w, v + h, fw, -r, -r - .03)
            x0, x1, y0, y1 = u + fw, u + w - fw, v + fw, v + h - fw
            if s.get('hung'):
                mid = y0 + (y1 - y0) * .5
                for lo, hi, d in ((y0, mid + sw / 2, -r - .05), (mid - sw / 2, y1, -r - .015)):
                    ringface(m, frame, f, x0, lo, x1, hi, sw, d, d - .025)
                    pane(m, glass, f, x0 + sw, lo + sw, x1 - sw, hi - sw, d - .02, (u, v, u + w, v + h))
                    muntins(m, frame, f, x0 + sw, lo + sw, x1 - sw, hi - sw, d - .004, s.get('bars'))
            else:
                x = x0
                for share in widths:
                    e = x + (x1 - x0) * share
                    ringface(m, frame, f, x, y0, e, y1, sw, -r - .015, -r - .045)
                    pane(m, glass, f, x + sw, y0 + sw, e - sw, y1 - sw, -r - .04, (u, v, u + w, v + h))
                    muntins(m, frame, f, x + sw, y0 + sw, e - sw, y1 - sw, -r - .022, s.get('bars'))
                    x = e
            if s.get('rail'):                                   # a French window's glass guard
                m.box('guard', f, u + .02, u + w - .02, -.05, -.035, v, v + .95, skip='lrd')
                m.box(s['rail'], f, u, u + w, -.065, -.02, v + .95, v + .99)
        sill = s.get('sill', frame)
        if sill and not s.get('floor'):
            over = .05 if m.detail == 0 else 0
            t = s.get('sillh', .025)
            m.box(sill, f, u - over, u + w + over, -r * (m.detail == 0), s.get('silld', .045), v - t, v + .004, skip='b')
        c = s.get('casing')
        if c:
            cw, d, head = c.get('w', .1), c.get('d', .025), c.get('head', 0)
            low = v if sill else v - cw
            m.box(c['mat'], f, u - cw, u, 0, d, low, v + h, skip='bt')
            m.box(c['mat'], f, u + w, u + w + cw, 0, d, low, v + h, skip='bt')
            m.box(c['mat'], f, u - cw - head, u + w + cw + head, 0, d + (.02 if head else 0), v + h, v + h + cw + (.03 if head else 0), skip='b')
            if not sill:
                m.box(c['mat'], f, u - cw, u + w + cw, 0, d, v - cw, v, skip='b')
        l = s.get('lintel')
        if l:
            m.box(l['mat'], f, u - l.get('over', .12), u + w + l.get('over', .12), 0, l.get('d', .015), v + h, v + h + l.get('h', .2), skip='b')
        sh = s.get('shutters')
        if sh:
            sw_ = sh.get('w') or w / 2
            gap = (s.get('casing') or {}).get('w', 0) + .02
            for a in (u - gap - sw_, u + w + gap):
                m.box(sh['mat'], f, a, a + sw_, .015, .05, v - .02, v + h + .02, skip='b')
        g = s.get('grille')
        if g and m.detail == 0:                                 # bars before the pane
            for k in range(1, max(3, round(w / .13))):
                x = u + w * k / max(3, round(w / .13))
                m.box(g, f, x - .008, x + .008, -.03, -.014, v, v + h, skip='btd')
            for k in (.2, .8):
                m.box(g, f, u, u + w, -.035, -.012, v + h * k - .012, v + h * k + .012, skip='lr')
        hood = s.get('hood')
        if hood:                                                # a slab against the sun and the rains
            with m(quiet=True):
                m.box(hood['mat'], f, u - .18, u + w + .18, 0, hood.get('d', .45), v + h + .1, v + h + .19, skip='b')
        b = s.get('box')
        if b and m.detail == 0:
            m.box(b, f, u, u + w, -r - .01, -.02, v + h - .17, v + h, skip='bt')
            m.box(b, f, u, u + .04, -r - .01, -.03, v, v + h - .17, skip='bt')
            m.box(b, f, u + w - .04, u + w, -r - .01, -.03, v, v + h - .17, skip='bt')
    return draw


def muntins(m, mat, f, x0, y0, x1, y1, d, bars, w=.022):
    if not bars:
        return
    nx, ny = bars
    for k in range(1, nx):
        x = x0 + (x1 - x0) * k / nx
        m.box(mat, f, x - w / 2, x + w / 2, d - .014, d, y0, y1, skip='btd')
    for k in range(1, ny):
        y = y0 + (y1 - y0) * k / ny
        m.box(mat, f, x0, x1, d - .014, d + .001, y - w / 2, y + w / 2, skip='blr')


def door(spec, seed=0):
    """An entrance: a leaf photographed in the library in a real frame, with side lights and a
    fanlight where the spec has them. {'leaf': cells, 'frame', 'reveal', 'side': width of a side
    light, 'top': height of a fanlight, 'casing', 'step'}"""
    def draw(m, f, u, v, w, h, base):
        leaf = 'open:' + pick(spec['leaf'], seed)
        frame, r = spec['frame'], spec.get('reveal', .14)
        side, top = spec.get('side', 0), spec.get('top', 0)
        glass = 'open:' + pick(spec.get('glass') or DARK, seed)
        if m.detail == 2:
            m.card(leaf, f, u + side, v, u + w, v + h, .02)
            return
        near = m.detail == 0
        d = -r if near else .02
        if near:
            reveal(m, spec.get('revealmat') or base, f, u, v, w, h, r, floor=False)
            m.box('trim:stone', f, u, u + w, -r, .03, v - .02, v + .015, skip='bd')
        fw = .06
        x0, x1, y1 = u + side, u + w, v + h - top
        if near:
            ringface(m, frame, f, x0, v - fw, x1, y1, fw, d, d - .03)
        else:
            m.quad(frame, f.at(u, d - .01, v), f.at(u + w, d - .01, v), f.at(u + w, d - .01, v + h), f.at(u, d - .01, v + h))
        m.card(leaf, f, x0 + fw, v, x1 - fw, y1 - fw, d - (.025 if near else -.01), flip=spec.get('flip', False))
        if side:
            if near:
                ringface(m, frame, f, u, v, x0, y1, .05, d, d - .03)
            pane(m, glass, f, u + .05, v + .05, x0 - .05, y1 - .05, d - (.025 if near else -.01), (u, v, x0, y1))
        if top:
            if near:
                ringface(m, frame, f, u, y1, u + w, v + h, .05, d, d - .03)
            pane(m, glass, f, u + .05, y1 + .05, u + w - .05, v + h - .05, d - (.025 if near else -.01), (u, y1, u + w, v + h))
        if near and spec.get('bar'):
            x = x1 - fw - .12
            m.tube('trim:steel', [f.at(x, d + .05, v + .45), f.at(x, d + .05, v + 1.75)], .016, 6)
            for y in (v + .6, v + 1.6):
                m.tube('trim:steel', [f.at(x, d - .02, y), f.at(x, d + .05, y)], .01, 4, caps=False)
        c = spec.get('casing')
        if c:
            cw, cd = c.get('w', .1), c.get('d', .03)
            m.box(c['mat'], f, u - cw, u, 0, cd, v, v + h, skip='bt')
            m.box(c['mat'], f, u + w, u + w + cw, 0, cd, v, v + h, skip='bt')
            m.box(c['mat'], f, u - cw - .03, u + w + cw + .03, 0, cd + .03, v + h, v + h + cw + .04, skip='b')
        s = spec.get('surround')
        if s:                                                   # a portal: pilasters and a lintel
            m.box(s, f, u - .16, u, 0, .05, v, v + h, skip='b')
            m.box(s, f, u + w, u + w + .16, 0, .05, v, v + h, skip='b')
            m.box(s, f, u - .22, u + w + .22, 0, .08, v + h, v + h + .22, skip='b')
    return draw


def garage(spec, seed=0):
    """A garage door: sections with a groove between them, or a photographed leaf (spec['leaf'])."""
    def draw(m, f, u, v, w, h, base):
        mat, r = spec.get('mat', 'trim:anthracite'), spec.get('reveal', .16)
        near = m.detail == 0
        d = -r if near else .02
        if near:
            reveal(m, spec.get('revealmat') or base, f, u, v, w, h, r, floor=False)
        if spec.get('leaf'):
            m.card('open:' + pick(spec['leaf'], seed), f, u, v, u + w, v + h, d)
            return
        if not near:
            m.quad(mat, f.at(u, d, v), f.at(u + w, d, v), f.at(u + w, d, v + h), f.at(u, d, v + h))
            return
        n = spec.get('rows', 5)
        for k in range(n):
            a, b = v + h * k / n, v + h * (k + 1) / n
            m.box(mat, f, u, u + w, d - .02, d, a + .008, b - .008, skip='blr')
        m.quad('trim:black', f.at(u, d - .02, v), f.at(u + w, d - .02, v), f.at(u + w, d - .02, v + h), f.at(u, d - .02, v + h))
    return draw


def sheet(cell, d=.02):
    """A picture of the openings sheet laid on the wall as it is (a hatch, a grille)."""
    def draw(m, f, u, v, w, h, base):
        m.card('open:' + cell, f, u, v, u + w, v + h, d)
    return draw


# what is behind the panes (prep.py GLASS): mostly dark rooms, as by day
DARK = ['glass_dark1', 'glass_dark2', 'glass_sky1', 'glass_sky2']
GLASS = ['glass_dark1', 'glass_net1', 'glass_dark2', 'glass_grey', 'glass_net2', 'glass_sky1', 'glass_plant1',
         'glass_blind', 'glass_net3', 'glass_dark1', 'glass_plant2', 'glass_sky2']


def opening(u, v, w, h, draw):
    return {'u': u, 'v': v, 'w': w, 'h': h, 'draw': draw}


# --- roofs ------------------------------------------------------------------------------------
def slope_uv(pts, n=None):
    """UV of a slope: along the eave, and down from the ridge."""
    n = n or unit(newell(pts))
    if n[2] < 0:
        n = mul(n, -1)
    if n[2] > .9995:
        return [(p[0], p[1]) for p in pts]
    u = unit(cross((0., 0., 1.), n))
    v = cross(n, u)
    top = max(dot(p, v) for p in pts)
    return [(dot(p, u), dot(p, v) - top) for p in pts]


# The relief a covering has in the round: (kind of profile, metres a wave or a rib, its height).
# The wave of a tile is the one its picture shows (prep.py measures it: TILE in the cells' file).
PROFILE = {'seam': ('rib', .5, .028), 'tile': ('wave', .2, .022), 'sheet': ('wave', .19, .018), 'pan': ('wave', .22, .035)}


def covering(m, mat, pts, profile=None, wave=None):
    """The top of one slope (counter-clockwise from above) with its covering's relief."""
    n = unit(newell(pts))
    uv = slope_uv(pts, n)
    if m.detail or not profile or n[2] > .995:
        m.poly(mat, pts, uv)
        return
    kind, pitch, amp = PROFILE[profile]
    if wave:
        pitch = wave[0]
    u = unit(cross((0., 0., 1.), n))
    v = cross(n, u)
    us = [dot(p, u) for p in pts]
    a, b = min(us), max(us)
    if kind == 'rib':
        m.poly(mat, pts, uv)
        count = max(1, round((b - a) / pitch))
        step = (b - a) / count
        for k in range(count + 1):
            x = a + step * k
            x = min(b - .012, max(a + .012, x))
            strip = clip(clip(pts, (*u, x - .011)), (*mul(u, -1), -(x + .011)))
            if not strip:
                continue
            lo, hi = min(dot(p, v) for p in strip), max(dot(p, v) for p in strip)
            d = dot(pts[0], n)
            P = lambda s, h, t: add(add(mul(u, s), mul(v, t)), mul(n, d + h))
            for s0, h0, s1, h1 in ((x - .011, 0, x - .011, amp), (x - .011, amp, x + .011, amp), (x + .011, amp, x + .011, 0)):
                m.quad(mat, P(s0, h0, lo), P(s1, h1, lo), P(s1, h1, hi), P(s0, h0, hi), [(s0, lo), (s1, lo), (s1, hi), (s0, hi)])
            m.quad(mat, P(x + .011, 0, lo), P(x + .011, amp, lo), P(x - .011, amp, lo), P(x - .011, 0, lo))
        return
    seg = 4
    phase = (wave[1] if wave else 0.)
    k0, k1 = math.floor((a - phase) / pitch * seg), math.ceil((b - phase) / pitch * seg)
    high = lambda x: amp * (.5 + .5 * math.cos(2 * math.pi * (x - phase) / pitch))
    tilt = lambda x: amp * math.pi / pitch * math.sin(2 * math.pi * (x - phase) / pitch)
    top = max(dot(p, v) for p in pts)
    for k in range(k0, k1):
        x0, x1 = phase + k * pitch / seg, phase + (k + 1) * pitch / seg
        strip = clip(clip(pts, (*u, x0)), (*mul(u, -1), -x1))
        if not strip:
            continue
        out, uvs, nrm = [], [], []
        for p in strip:
            x = dot(p, u)
            out.append(add(p, mul(n, high(x))))
            uvs.append((x, dot(p, v) - top))
            nrm.append(unit(add(n, mul(u, tilt(x)))))
        m.poly(mat, out, uvs, nrm)


@quiet
def gutter(m, mat, a, b, out, r=.062):
    """A half-round gutter from a to b (the eave's edge), hung on its outer side."""
    if m.detail:
        return
    d = unit(sub(b, a))
    c0, c1 = add(add(a, mul(out, r)), (0, 0, -.015)), add(add(b, mul(out, r)), (0, 0, -.015))
    seg = 5
    ring = [(math.cos(math.pi + math.pi * k / seg), math.sin(math.pi + math.pi * k / seg)) for k in range(seg + 1)]
    pt = lambda c, q, k=1.: add(c, add(mul(out, q[0] * r * k), (0, 0, q[1] * r * k)))
    flip = dot(cross(d, out), (0, 0, 1)) > 0
    for k in range(seg):
        p, q = ring[k], ring[k + 1]
        for scale, inward in ((1., False), (.93, True)):
            face = [pt(c0, p, scale), pt(c1, p, scale), pt(c1, q, scale), pt(c0, q, scale)]
            n0, n1 = add(mul(out, p[0]), (0, 0, p[1])), add(mul(out, q[0]), (0, 0, q[1]))
            normals = [n0, n0, n1, n1]
            if inward:
                normals = [mul(n, -1) for n in normals]
            if dot(newell(face), normals[0]) + dot(newell(face), normals[2]) < 0:
                face, normals = face[::-1], normals[::-1]
            m.poly(mat, face, None, normals)
    for c, way in ((c0, -1), (c1, 1)):
        face = [pt(c, q) for q in ring]
        if dot(newell(face), mul(d, way)) < 0:
            face = face[::-1]
        m.poly(mat, face)
    del flip


@quiet
def downpipe(m, mat, top, wallpoint, ground, r=.04):
    """From a gutter's end in to the wall and down it."""
    if m.detail == 2:
        return
    x, y = wallpoint
    kick = unit((top[0] - x, top[1] - y, 0))
    foot = (x + kick[0] * .22, y + kick[1] * .22, ground + .08)
    m.tube(mat, [top, (top[0], top[1], top[2] - .12), (x, y, top[2] - .55), (x, y, ground + .28), foot], r, 6)


@quiet
def ridge(m, mat, a, b, w=.13, h=.045, round_=False):
    """A cap over a ridge or a hip from a to b."""
    if m.detail == 2:
        return
    d = unit(sub(b, a))
    s = unit(cross(d, (0., 0., 1.)))
    up = cross(s, d)
    drop = w * .55 if abs(d[2]) < .05 else w * .42
    prof = [(-w, -drop), (-w * .5, h * .4), (0, h), (w * .5, h * .4), (w, -drop)] if round_ else [(-w, -drop), (0, h), (w, -drop)]
    at = lambda p, q: add(p, add(mul(s, q[0]), mul(up, q[1])))
    for k in range(len(prof) - 1):
        p, q = prof[k], prof[k + 1]
        face = [at(a, p), at(b, p), at(b, q), at(a, q)]
        if newell(face)[2] < 0:
            face = face[::-1]
        m.poly(mat, face)
    for c, way in ((a, -1), (b, 1)):
        face = [at(c, q) for q in prof]
        if dot(newell(face), mul(d, way)) < 0:
            face = face[::-1]
        m.poly(mat, face)


class Roof:
    """What a roof leaves for the things on it: z_at(x, y) of its top, its slopes' frames, the
    height of its ridge and of its eave's edge."""

    def __init__(self):
        self.slopes = []            # (frame, width, height up the slope, plane)
        self.ridge = self.eave = 0.

    def z_at(self, x, y):
        best = INF
        for _, _, _, p in self.slopes:
            best = min(best, (p[3] - p[0] * x - p[1] * y) / p[2])
        return best


def _slope(m, look, roof, pts, eave=None, t=.16, edges=()):
    """One slope: covering, boarded underside, and its open edges as boards.
    pts: the top surface counter-clockwise from above, its eave from pts[0] to pts[1]."""
    n = unit(newell(pts))
    roof.slopes.append((Frame(pts[0], unit(sub(pts[1], pts[0])), n, unit(cross(n, unit(sub(pts[1], pts[0]))))),
                        math.sqrt(sum((a - b) ** 2 for a, b in zip(pts[0], pts[1]))), None, (*n, dot(n, pts[0]))))
    covering(m, look['roof'], pts, look.get('profile'), look.get('wave'))
    under = [(p[0], p[1], p[2] - t / n[2]) for p in pts]
    if m.detail < 2:
        m.poly(look.get('soffit', 'trim:white'), under[::-1])
    for k, mat in edges:
        a, b, c, d = under[k], under[(k + 1) % len(pts)], pts[(k + 1) % len(pts)], pts[k]
        m.quad(mat, a, b, c, d)


def gable_roof(m, look, x0, x1, y0, y1, ze, pitch, eave=.5, verge=.4, axis='x', t=.16, gutters=True, pipes=True,
               cap=True, ground=0., only=None):
    """A roof of two slopes over the walls' rectangle; the underside meets the walls' tops at ze.
    axis: the way of its ridge. Returns the Roof."""
    roof = Roof()
    k = math.tan(math.radians(pitch))
    c = math.cos(math.radians(pitch))
    turn = (lambda a, b, z: (a, b, z)) if axis == 'x' else (lambda a, b, z: (-b, a, z))
    if axis == 'y':
        # the ridge along y: work in the frame turned a quarter
        x0, x1, y0, y1 = y0, y1, -x1, -x0
    mid, half = (y0 + y1) / 2, (y1 - y0) / 2
    lift = t / c
    zr = ze + half * k + lift
    zo = ze - eave * k + lift
    A, B = x0 - verge, x1 + verge
    trim, board = look['trim'], look.get('verge', look['trim'])
    front = [turn(A, y0 - eave, zo), turn(B, y0 - eave, zo), turn(B, mid, zr), turn(A, mid, zr)]
    back = [turn(B, y1 + eave, zo), turn(A, y1 + eave, zo), turn(A, mid, zr), turn(B, mid, zr)]
    for name, pts in (('front', front), ('back', back)):
        if only and name != only:
            continue
        _slope(m, look, roof, pts, t=t, edges=((0, trim), (1, board), (3, board)))
        if gutters and not look.get('nogutter'):
            o = turn(0, -1 if name == 'front' else 1, 0)
            gutter(m, look.get('gutter', trim), pts[0], pts[1], o)
            if pipes and m.detail < 2:
                ends = ((pts[0], x0 + .12 if name == 'front' else x1 - .12), (pts[1], x1 - .12 if name == 'front' else x0 + .12))
                for e, wx in ends[:1 if m.detail else 2]:
                    wy = y0 - .06 if name == 'front' else y1 + .06
                    gx = turn(wx, (y0 - eave - .06) if name == 'front' else (y1 + eave + .06), zo - .07)
                    downpipe(m, look.get('gutter', trim), gx, turn(wx, wy, 0)[:2], ground)
    if cap:
        # (over the crest of the covering's own waves)
        rise = .02 if look.get('profile') in ('tile', 'pan', 'sheet') and not m.detail else 0
        ridge(m, look.get('ridge', look['roof']), turn(A - .01, mid, zr + rise), turn(B + .01, mid, zr + rise), round_=look.get('roundridge', False))
    roof.ridge, roof.eave = zr, zo
    return roof


def hip_roof(m, look, x0, x1, y0, y1, ze, pitch, eave=.6, t=.18, gutters=True, pipes=True, ground=0., boxed=True, gablet=0.):
    """A roof of four slopes with one pitch. boxed: a level soffit between the wall and the eave's
    board, as over most new houses. gablet: the share of the end slopes' rise that is a small gable
    (a half-hip keeps its lower part, `gablet` .5 gives the Dutch-looking halves)."""
    roof = Roof()
    k = math.tan(math.radians(pitch))
    turned = (y1 - y0) > (x1 - x0)
    turn = (lambda a, b, z: (a, b, z)) if not turned else (lambda a, b, z: (-b, a, z))
    if turned:
        x0, x1, y0, y1 = y0, y1, -x1, -x0
    X0, X1, Y0, Y1 = x0 - eave, x1 + eave, y0 - eave, y1 + eave
    half = (Y1 - Y0) / 2
    zo = ze + .02 + t * .0
    zr = zo + half * k
    mid = (Y0 + Y1) / 2
    r0, r1 = X0 + half, X1 - half
    P = turn
    trim = look['trim']
    faces = [('front', [P(X0, Y0, zo), P(X1, Y0, zo), P(r1, mid, zr), P(r0, mid, zr)]),
             ('back', [P(X1, Y1, zo), P(X0, Y1, zo), P(r0, mid, zr), P(r1, mid, zr)]),
             ('left', [P(X0, Y1, zo), P(X0, Y0, zo), P(r0, mid, zr)]),
             ('right', [P(X1, Y0, zo), P(X1, Y1, zo), P(r1, mid, zr)])]
    outs = {'front': P(0, -1, 0), 'back': P(0, 1, 0), 'left': P(-1, 0, 0), 'right': P(1, 0, 0)}
    for name, pts in faces:
        clean = [p for i, p in enumerate(pts) if max(abs(a - b) for a, b in zip(p, pts[i - 1])) > 1e-4]
        n = unit(newell(clean))
        roof.slopes.append((Frame(clean[0], unit(sub(clean[1], clean[0])), n, unit(cross(n, unit(sub(clean[1], clean[0]))))), 0, None, (*n, dot(n, clean[0]))))
        covering(m, look['roof'], clean, look.get('profile'), look.get('wave'))
        a, b = clean[0], clean[1]
        m.quad(trim, (a[0], a[1], a[2] - t), (b[0], b[1], b[2] - t), b, a)
        if gutters and not look.get('nogutter'):
            gutter(m, look.get('gutter', trim), a, b, outs[name])
    if m.detail < 2:
        z = zo - t
        ring = [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)]
        inner = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for i in range(4):
            j = (i + 1) % 4
            m.poly(look.get('soffit', 'trim:white'), [P(*ring[j], z), P(*ring[i], z), P(*inner[i], z), P(*inner[j], z)])
    if pipes and m.detail < 2 and not look.get('nogutter'):
        for wx, wy, sx, sy in ((x0 + .15, y0 - .06, 0, -1), (x1 - .15, y0 - .06, 0, -1), (x0 + .15, y1 + .06, 0, 1), (x1 - .15, y1 + .06, 0, 1))[:2 if m.detail else 4]:
            top = P(wx, (Y0 - .06) if sy < 0 else (Y1 + .06), zo - .08)
            downpipe(m, look.get('gutter', trim), top, P(wx, wy, 0)[:2], ground)
    cap = look.get('ridge', look['roof'])
    rise = .02 if look.get('profile') in ('tile', 'pan', 'sheet') and not m.detail else 0
    up = lambda p, dz=rise: (p[0], p[1], p[2] + dz)
    if r1 - r0 > .05:
        ridge(m, cap, up(P(r0, mid, zr)), up(P(r1, mid, zr)), round_=look.get('roundridge', False))
    for c, e in (((X0, Y0), r0), ((X0, Y1), r0), ((X1, Y0), r1), ((X1, Y1), r1)):
        ridge(m, cap, up(P(*c, zo)), up(P(e, mid, zr)), w=.11, round_=look.get('roundridge', False))
    roof.ridge, roof.eave = zr, zo
    return roof


def shed_roof(m, look, x0, x1, y0, y1, z_low, z_high, low='front', over=.35, t=.14, gutters=True):
    """One slope over a rectangle; low: the side it falls to (front, back, left, right)."""
    roof = Roof()
    turn = {'front': lambda a, b, z: (a, b, z), 'back': lambda a, b, z: (-a, -b, z),
            'left': lambda a, b, z: (b, -a, z), 'right': lambda a, b, z: (-b, a, z)}[low]
    box = {'front': (x0, x1, y0, y1), 'back': (-x1, -x0, -y1, -y0), 'left': (-y1, -y0, x0, x1), 'right': (y0, y1, -x1, -x0)}[low]
    a0, a1, b0, b1 = box
    k = (z_high - z_low) / (b1 - b0)
    lift = t * math.sqrt(1 + k * k)
    lo, hi = z_low - over * k + lift, z_high + over * k + lift
    pts = [turn(a0 - over, b0 - over, lo), turn(a1 + over, b0 - over, lo), turn(a1 + over, b1 + over, hi), turn(a0 - over, b1 + over, hi)]
    trim = look['trim']
    _slope(m, look, roof, pts, t=t, edges=((0, trim), (1, trim), (2, trim), (3, trim)))
    if gutters:
        gutter(m, look.get('gutter', trim), pts[0], pts[1], turn(0, -1, 0))
    roof.ridge, roof.eave = hi, lo
    return roof


def flat_roof(m, look, ring, z, parapet=.45, t=.28, over=.04):
    """A deck behind a parapet with a metal cap; ring: the walls' outline, counter-clockwise, and z
    the top of the parapet (the walls are drawn up to it)."""
    inner = inset(ring, t)
    deck = z - parapet
    m.poly(look.get('deck', 'r:membrane'), [(p[0], p[1], deck) for p in inner])
    if m.detail < 2:
        for k in range(len(ring)):
            a, b = inner[k], inner[(k + 1) % len(ring)]
            m.quad(look.get('parapet', look['trim']), (b[0], b[1], deck), (a[0], a[1], deck), (a[0], a[1], z), (b[0], b[1], z))
    out = inset(ring, -over)
    inn = inset(ring, t + .02)
    h = .05
    for k in range(len(ring)):
        a, b, c, d = out[k], out[(k + 1) % len(ring)], inn[(k + 1) % len(ring)], inn[k]
        m.quad(look['trim'], (a[0], a[1], z + h), (b[0], b[1], z + h), (c[0], c[1], z + h), (d[0], d[1], z + h))
        if m.detail < 2:
            m.quad(look['trim'], (a[0], a[1], z - .06), (b[0], b[1], z - .06), (b[0], b[1], z + h), (a[0], a[1], z + h))
            m.quad(look['trim'], (c[0], c[1], z - .02), (d[0], d[1], z - .02), (d[0], d[1], z + h), (c[0], c[1], z + h))
    roof = Roof()
    roof.slopes.append((Frame((ring[0][0], ring[0][1], deck)), 0, None, (0., 0., 1., deck)))
    roof.ridge = roof.eave = z
    return roof


def inset(ring, d):
    """A counter-clockwise ring moved inwards by d."""
    out, n = [], len(ring)
    for k in range(n):
        a, b, c = ring[k - 1], ring[k], ring[(k + 1) % n]
        u, v = unit((b[0] - a[0], b[1] - a[1], 0)), unit((c[0] - b[0], c[1] - b[1], 0))
        n0, n1 = (-u[1], u[0]), (-v[1], v[0])
        k2 = 1 + n0[0] * n1[0] + n0[1] * n1[1]
        out.append((b[0] + (n0[0] + n1[0]) * d / k2, b[1] + (n0[1] + n1[1]) * d / k2))
    return out


def cross_gable(m, look, main, x0, x1, yw, ze, pitch, eave=.45, verge=.45, t=.16, zlow=None, wallmat=None, openings=(), panels=(), to=None):
    """A gable that stands on the front wall (y = yw, facing -y) and runs back into the front slope
    of the roof `main`. Draws its two slopes cut where they meet the main roof, and the wall under
    them from zlow. Returns its Roof."""
    k = math.tan(math.radians(pitch))
    mid, half = (x0 + x1) / 2, (x1 - x0) / 2
    lift = t / math.cos(math.radians(pitch))
    zr, zo = ze + half * k + lift, ze - eave * k + lift
    back = to if to is not None else yw + 30
    front = yw - verge
    cut = main.slopes[0][3] if main else None
    keep = (*cut[:3], cut[3] + .0) if cut else None
    roof = Roof()
    left = [(x0 - eave, back, zo), (x0 - eave, front, zo), (mid, front, zr), (mid, back, zr)]
    right = [(x1 + eave, front, zo), (x1 + eave, back, zo), (mid, back, zr), (mid, front, zr)]
    trim, board = look['trim'], look.get('verge', look['trim'])
    for pts, side in ((left, -1), (right, 1)):
        top = clip(pts, keep) if keep else pts
        if not top:
            continue
        n = unit(newell(pts))
        roof.slopes.append((Frame(pts[0], unit(sub(pts[1], pts[0])), n, unit(cross(n, unit(sub(pts[1], pts[0]))))), 0, None, (*n, dot(n, pts[0]))))
        covering(m, look['roof'], top, look.get('profile'), look.get('wave'))
        under = [(p[0], p[1], p[2] - lift) for p in top]
        if m.detail < 2:
            m.poly(look.get('soffit', 'trim:white'), under[::-1])
        # its verge at the front and its eave
        a, b = ((x0 - eave, front, zo), (mid, front, zr)) if side < 0 else ((mid, front, zr), (x1 + eave, front, zo))
        m.quad(board, (a[0], a[1], a[2] - lift), (b[0], b[1], b[2] - lift), b, a)
        low = [p for p in top if abs(p[2] - zo) < 1e-3]
        if len(low) >= 2:
            low.sort(key=lambda p: p[1] * -side)
            e0, e1 = low[0], low[-1]
            face = [(e0[0], e0[1], e0[2] - lift), (e1[0], e1[1], e1[2] - lift), e1, e0]
            if newell(face)[0] * side < 0:
                face = face[::-1]
            m.poly(trim, face)
            gutter(m, look.get('gutter', trim), e0, e1, (side, 0, 0))
    peak = [p for p in clip([(mid - .001, front, zr), (mid + .001, front, zr), (mid + .001, back, zr), (mid - .001, back, zr)], keep)] if keep else None
    end = max(p[1] for p in peak) if peak else back
    ridge(m, look.get('ridge', look['roof']), (mid, front - .01, zr + .01), (mid, end, zr + .01), round_=look.get('roundridge', False))
    if wallmat:
        z0 = ze if zlow is None else zlow
        f = facade((x0, yw), (x1, yw), 0)
        w = x1 - x0
        wall(m, f, [(0, z0), (w, z0), (w, ze), (w / 2, ze + half * k), (0, ze)], wallmat, openings, panels)
    roof.ridge, roof.eave = zr, zo
    return roof


def dormer(m, look, main, slope, x, w, sill, h, spec, seed, wallmat, kind='gable', cheek=None):
    """A dormer window on the front (slope 0) or the back (1) slope of a gable roof. sill: height of
    its window's foot over the slope there; x: its middle."""
    p = main.slopes[slope][3]
    sy = -1 if slope == 0 else 1
    # where the slope is at the height of the sill
    y = lambda z: (p[3] - p[2] * z - p[0] * x) / p[1]
    zs = sill
    yw = y(zs)
    top = zs + h + .18
    a, b = x - w / 2 - .14, x + w / 2 + .14
    f = facade((a, yw), (b, yw)) if slope == 0 else facade((b, yw), (a, yw))
    width = b - a
    draw = window(spec, seed)
    wall(m, f, [(0, zs - .12), (width, zs - .12), (width, top), (0, top)] if kind != 'gable' else
         [(0, zs - .12), (width, zs - .12), (width, top), (width / 2, top + width / 2 * .8), (0, top)], wallmat, [opening(.14, zs + .04, w, h, draw)])
    yb = y(top)
    for cx, face in ((a, -1), (b, 1)):
        tri = [(cx, yw, zs - .12), (cx, yw, top), (cx, yb, top)]
        if newell(tri)[0] * face < 0:
            tri = tri[::-1]
        m.poly(cheek or wallmat, tri)
    if kind == 'gable':
        k = .8
        o = .16
        zr = top + width / 2 * k + .08
        ze = top - o * k + .08
        yr, ye = y(zr), y(ze)
        fy = yw + sy * .22
        for side in (-1, 1):
            ex = (a - o) if side < 0 else (b + o)
            pts = [(ex, fy, ze), (x, fy, zr), (x, yr, zr), (ex, ye, ze)]
            if newell(pts)[2] < 0:
                pts = pts[::-1]
            covering(m, look['roof'], pts, None)
            brd = [(ex, fy, ze - .1), (x, fy, zr - .1), (x, fy, zr), (ex, fy, ze)]
            if newell(brd)[1] * sy < 0:
                brd = brd[::-1]
            m.poly(look.get('verge', look['trim']), brd)
            m.poly(look.get('soffit', 'trim:white'), [(q[0], q[1], q[2] - .09) for q in reversed(pts)])
        ridge(m, look.get('ridge', look['roof']), (x, fy, zr), (x, yr, zr), w=.1)
    else:
        z0, z1 = top + .1, top + .1 + (0 if kind == 'flat' else .28)
        fy = yw + sy * .2
        yk = y(z1)
        pts = [(a - .15, fy, z0), (b + .15, fy, z0), (b + .15, yk, z1), (a - .15, yk, z1)]
        if newell(pts)[2] < 0:
            pts = pts[::-1]
        m.poly('trim:zinc' if kind == 'flat' else look['roof'], pts, slope_uv(pts))
        fr = facade((a - .15, fy), (b + .15, fy)) if slope == 0 else facade((b + .15, fy), (a - .15, fy))
        m.box(look['trim'], fr, 0, width + .3, -.03, .01, top - .02, z0 + .01, skip='b')
        for cx, face in ((a - .15, -1), (b + .15, 1)):
            q = [(cx, fy, top), (cx, fy, z0), (cx, yk, z1), (cx, yk, z1 - .1)]
            if newell(q)[0] * face < 0:
                q = q[::-1]
            m.poly(look['trim'], q)


def on_slope(roof, slope, x, up, out=0.):
    """A frame on a slope of a roof: at plan x (along its eave from its left end, seen from outside)
    and `up` metres up the slope; its y is the slope's normal."""
    f = roof.slopes[slope][0]
    return Frame(f.at(x, out, up), f.x, f.y, f.z)


def roof_window(m, f, w=.78, h=1.18, frame='trim:anthracite', seed=0):
    if m.detail == 2:
        return
    m.box(frame, f, -w / 2 - .07, w / 2 + .07, 0, .07, 0, h + .14, skip='bd')
    pane(m, 'open:' + pick(DARK, seed), f, -w / 2, .07, w / 2, h + .07, .075, (-w / 2, .07, w / 2, h + .07))


@quiet
def solar(m, f, cols=4, rows=2, w=1.05, h=1.7):
    if m.detail == 2:
        return
    for i in range(cols):
        for j in range(rows):
            x, y = i * (w + .03), j * (h + .03)
            m.box('trim:alu', f, x, x + w, .09, .125, y, y + h, skip='bf' if m.detail == 0 else 'bflrtd')
            m.card('open:solar', f, x, y, x + w, y + h, .126)


# --- what is built on ---------------------------------------------------------------------------
def slab(m, mat, x0, x1, y0, y1, z0, z1):
    m.box(mat, Frame(), x0, x1, y0, y1, z0, z1, skip='d')


def steps(m, mat, f, u0, u1, top, n, d0=0., tread=.3):
    """A flight down from a landing's edge at depth d0 of a facade's frame."""
    rise = top / (n + 1)
    for k in range(n):
        z = top - rise * (k + 1)
        m.box(mat, f, u0, u1, d0 + tread * k, d0 + tread * (k + 1), 0 if m.detail else -.05, z, skip='bd')


@quiet
def railing(m, path, h=1., kind='bars', mat='trim:anthracite', post=1.4):
    """A guard along a path of points at the feet of it."""
    for a, b in zip(path, path[1:]):
        d = sub(b, a)
        n = math.sqrt(dot(d, d))
        if n < .05:
            continue
        x = unit((d[0], d[1], 0.))
        f = Frame(a, x, (x[1], -x[0], 0.), (0., 0., 1.))
        slope = d[2] / n
        if m.detail == 2:
            continue
        if kind == 'glass':
            m.quad('guard', f.at(.02, .004, .06), f.at(n - .02, .004, .06), f.at(n - .02, .004, h - .04), f.at(.02, .004, h - .04))
            m.quad('guard', f.at(n - .02, -.004, .06), f.at(.02, -.004, .06), f.at(.02, -.004, h - .04), f.at(n - .02, -.004, h - .04))
            m.box('trim:steel', f, 0, n, -.02, .02, h - .04, h)
            m.box('trim:steel', f, 0, n, -.025, .025, 0, .07)
            continue
        if m.detail == 1:
            m.box(mat, f, 0, n, -.02, .02, h - .05, h)
            m.box(mat, f, 0, n, -.015, .015, .08, .12)
            continue
        if kind == 'solid':
            m.box(mat, f, 0, n, -.05, .05, 0, h)
            continue
        m.box(mat, f, 0, n, -.025, .025, h - .045, h)
        if kind == 'slats':                                         # level boards on posts
            for k in range(4):
                z = .1 + (h - .22) * k / 3.4
                m.box(mat, f, 0, n, -.012, .012, z, z + .12)
        else:
            m.box(mat, f, 0, n, -.015, .015, .08, .11, skip='')
            count = max(1, round(n / (.13 if kind == 'bars' else .12)))
            w = .008 if kind == 'bars' else .02
            for k in range(1, count):
                x_ = n * k / count
                m.box(mat, f, x_ - w, x_ + w, -w, w, .11, h - .045, skip='td')
        count = max(1, round(n / post))
        p = .02 if kind in ('bars', 'slats') else .05
        for k in range(count + 1):
            x_ = min(n - p, max(p, n * k / count))
            m.box(mat, f, x_ - p, x_ + p, -p, p, 0, h + (.03 if p > .03 else 0), skip='d')
        del slope


def post(m, mat, x, y, z0, z1, w=.14, base=None, cap=None):
    m.box(mat, Frame((x, y, 0.)), -w / 2, w / 2, -w / 2, w / 2, z0, z1, skip='td')
    if m.detail == 0:
        if base:
            m.box(base, Frame((x, y, 0.)), -w * .85, w * .85, -w * .85, w * .85, z0, z0 + .16, skip='d')
        if cap:
            m.box(cap, Frame((x, y, 0.)), -w * .8, w * .8, -w * .8, w * .8, z1 - .12, z1, skip='t')


@quiet
def canopy(m, f, u0, u1, v, d, mat='trim:anthracite', kind='slab', t=.14):
    """A roof over a door: a slab, a glass sheet on rods."""
    if kind == 'glass':
        m.box('guard', f, u0, u1, .02, d, v, v + .02)
        m.box('trim:steel', f, u0, u1, d - .02, d + .01, v - .015, v + .035)
        if m.detail == 0:
            for u in (u0 + .15, u1 - .15):
                m.tube('trim:steel', [f.at(u, .02, v + .75), f.at(u, d - .12, v + .02)], .012, 5)
        return
    m.box(mat, f, u0, u1, 0, d, v, v + t, skip='b', mats={'d': 'trim:white'} if kind == 'slab' else None)


def balcony(m, f, u0, u1, v, d=1.2, floor='trim:concrete', guard='glass', mat='trim:anthracite', h=1.05, t=.18):
    m.box(floor, f, u0, u1, 0, d, v - t, v, skip='b')
    p = [f.at(u0 + .04, 0, v), f.at(u0 + .04, d - .04, v), f.at(u1 - .04, d - .04, v), f.at(u1 - .04, 0, v)]
    railing(m, p, h, guard, mat)


def bay(m, look, f, u0, u1, v0, v1, d, wallmat, trim, spec, seed, plinth_=None, roof=True):
    """A bay window: a body out of the wall, glazed on its three sides, under a roof of its own."""
    k = d * .8
    ring = [(u0, 0.), (u0 + k, d), (u1 - k, d), (u1, 0.)]
    for i in range(3):
        a, b = f.at(*ring[i], 0), f.at(*ring[i + 1], 0)
        g, n = facade(a, b), math.dist(a[:2], b[:2])
        h = min(1.35, v1 - v0 - 1.05)
        win = window(dict(spec, sashes=max(1, round(n / .75)), sill=spec.get('sill', spec['frame'])), seed + i)
        wall(m, g, [(0, v0), (n, v0), (n, v1), (0, v1)], wallmat, [opening(.12, v0 + .75, n - .24, h, win)])
        if plinth_:
            m.quad(plinth_, g.at(-.02, .03, -2.5), g.at(n + .02, .03, -2.5), g.at(n + .02, .03, v0), g.at(-.02, .03, v0), [(0, -2.5), (n, -2.5), (n, v0), (0, v0)])
        m.box(trim, g, -.04, n + .04, 0, .06, v1 - .14, v1 + .02, skip='b')
        if roof:
            top = [f.at(u0, 0, v1 + .5), f.at(u0 + k * .6, 0, v1 + .5), f.at(u1 - k * .6, 0, v1 + .5), f.at(u1, 0, v1 + .5)]
            e0, e1 = g.at(-.1, .14, v1), g.at(n + .1, .14, v1)
            pts = [e0, e1, top[i + 1], top[i]] if i == 1 else ([e0, e1, top[1]] if i == 0 else [e0, e1, top[2]])
            covering(m, look['roof'], pts)
            m.quad(trim, (*e0[:2], e0[2] - .08), (*e1[:2], e1[2] - .08), e1, e0)
        else:
            m.poly(look['roof'], [f.at(u0, 0, v1 + .03), g.at(0, 0, v1 + .03), g.at(n, 0, v1 + .03), f.at(u1, 0, v1 + .03)][::1])


def chimney(m, mat, x, y, w, d, z0, z1, cap='trim:concrete', pots=1, pot='trim:clay'):
    f = Frame((x, y, 0.))
    m.box(mat, f, -w / 2, w / 2, -d / 2, d / 2, z0, z1, skip='td')
    m.box(cap, f, -w / 2 - .05, w / 2 + .05, -d / 2 - .05, d / 2 + .05, z1, z1 + .08, skip='' if m.detail == 0 else 'd')
    if m.detail == 0:
        for k in range(pots):
            px = x + (k - (pots - 1) / 2) * w / pots
            m.tube(pot, [(px, y, z1 + .06), (px, y, z1 + .38)], .1, 8)


@quiet
def flue(m, x, y, z0, z1, r=.1, mat='trim:steel'):
    m.tube(mat, [(x, y, z0), (x, y, z1)], r, 8)
    if m.detail == 0:
        m.tube(mat, [(x, y, z1 + .06), (x, y, z1 + .1)], r * 1.7, 8)


@quiet
def ac(m, f, u, v):
    if m.detail == 2:
        return
    m.box('trim:white', f, u, u + .82, .1, .4, v, v + .56, skip='b')
    m.card('open:ac', f, u, v, u + .82, v + .56, .402)


@quiet
def lamp(m, f, u, v, mat='trim:black'):
    if m.detail == 0:
        m.box(mat, f, u - .05, u + .05, 0, .1, v, v + .22, skip='b')


def boards(m, mat, ring, z0, z1, w=.12, d=.025):
    """Corner boards round a ring of walls."""
    n = len(ring)
    for k in range(n):
        a, b = ring[k], ring[(k + 1) % n]
        f = facade(a, b)
        length = math.dist(a, b)
        m.box(mat, f, -d, w, 0, d, z0, z1, skip='bd')
        m.box(mat, f, length - w, length + d, 0, d, z0, z1, skip='bd')


def quoins(m, mat, ring, z0, z1, h=.3, d=.02):
    if m.detail:
        return
    for k in range(len(ring)):
        a, b = ring[k], ring[(k + 1) % len(ring)]
        f, length = facade(a, b), math.dist(a, b)
        z, i = z0, 0
        while z + h <= z1:
            w = .38 if (i + k) % 2 else .24
            m.box(mat, f, -d, w, 0, d, z + .01, z + h - .01, skip='b')
            m.box(mat, f, length - (.62 - w), length + d, 0, d, z + .01, z + h - .01, skip='b')
            z, i = z + h, i + 1


def plinth(m, mat, ring, z1, d=.03, z0=-2.5, cap='trim:anthracite', gaps=()):
    """The foot of the walls, down past the ground (a slope shows it), its flashing on top."""
    n = len(ring)
    for k in range(n):
        a, b = ring[k], ring[(k + 1) % n]
        f, length = facade(a, b), math.dist(a, b)
        m.quad(mat, f.at(-d, d, z0), f.at(length + d, d, z0), f.at(length + d, d, z1), f.at(-d, d, z1),
               [(0, z0), (length, z0), (length, z1), (0, z1)])
        if m.detail == 0 and cap:
            m.box(cap, f, -d - .02, length + d + .02, 0, d + .02, z1 - .012, z1 + .012, skip='b')


def apron(m, ring, w=.75, mat='trim:paving', h=.06):
    """The paved strip round the walls: a house stands on something, not in the grass."""
    out = inset(ring, -w)
    n = len(ring)
    for k in range(n):
        j = (k + 1) % n
        a, b, c, d = out[k], out[j], ring[j], ring[k]
        m.quad(mat, (a[0], a[1], h), (b[0], b[1], h), (c[0], c[1], h), (d[0], d[1], h))
        if m.detail < 2:
            m.quad(mat, (a[0], a[1], -1.2), (b[0], b[1], -1.2), (b[0], b[1], h), (a[0], a[1], h))
