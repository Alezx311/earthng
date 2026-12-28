"""Road heights for the whole graph at once (fast generator, index time).

Per-segment profiles from a 24 m DEM gave 112 % ramps and 3.5 m pits on short pieces
(docs/PERFORMANCE.md). Here every road is sampled into stations (shared at graph
nodes) and the heights minimise

    sum w*m*(h - target)^2 + ALPHA * sum (dh)^2/l + BETA * sum (d2h)^2/l^3

(data, grade, change of grade), solved by Jacobi-preconditioned conjugate gradients. A node
has one height for every road that meets there, so tiles and junction mouths agree by
construction. Bridges pull up and real tunnels pull down only softly; their approaches become
ramps. A bridge spans the height of its abutments: it does not follow the river bed under
the span. Where it crosses a road in plan, the deck and the road under it share the
CLEARANCE: the deck rises and the lower road dips into a cutting. A 24 m DEM has no cuttings,
and the soft pull alone left Juri's overpasses 1.3 m over the ring road. Letting only the deck
rise made an 11 m hill of every short overpass, and a dual carriageway's two bridges (their
ribbons overlap, their roads are joined) lifted each other 800 m on the Tallinna ringtee.
tunnel=building_passage is an arch through a house, at ground level.

A bridge mapped in pieces is one span (chains): over its whole length the deck never dips
between two higher parts of itself. The pull to BRIDGE_CLEAR over the ground alone drew the
letter M: up over each bank, down to the chord over the water (Kyiv's Paton bridge sagged 5.7 m
between its banks, Bern's Felsenau viaduct 17 m into its valley). A tunnel runs straight
between its mouths and only dives under ground that is lower than that line: pulled to
TUNNEL_DEPTH under the surface everywhere it climbed the hill it passes under, and where it was
mapped in pieces every split came up to the surface. The change of grade is smoothed through a
node where one road only carries on as another (a bridge's abutment, a tunnel's mouth, a way
split for its name): held inside a segment alone, the road broke at each of them.
"""
import math
import os

import numpy as np

STEP = 20.0            # station spacing, m
ALPHA = 40.0 ** 2      # grade smoothing length 40 m
BETA = 50.0 ** 4       # grade-change smoothing length 50 m
# ... 10 m on a yard's ways alone (YARD_WAYS, no other road at any of the three stations): a loop
# round a market or a block, both ends at one junction, was as smooth as a main road, the
# straightest profile between two ends at one height is level, and it hung 2 m over the slope it
# runs down and up again with the yard's ground drawn up to it over the houses (19.12, the Ilis
# market by Irpinska street, the user: the house is all under the ground).
BETA_YARD = 10.0 ** 4
ALPHA_YARD = 10.0 ** 2  # and the grade's: 40 m flattened its two 45 m legs as much
# ... half of both where a LiDAR ground was burnt in (est_dem, canada_lidar): the lengths above are
# for a 24 m DEM and its noise. On the 1 m scan they only pulled the road off its real hills: in
# Saint John 1.7 m at the 90th percentile, 1.0 m with these; Whitehorse .77 and .45. The road bends
# no harder for it (99th percentile 4.4 % a station before, 4.7 % after; the ground itself 8.7 %).
ALPHA_FINE = 20.0 ** 2
BETA_FINE = 25.0 ** 4
BRIDGE_CLEAR, TUNNEL_DEPTH, SOFT, FIRM = 6.5, 7.0, 0.5, 4.0
MOUTH = 60.            # m from a tunnel's mouth the ground over it is the slope it enters
REAL_TUNNEL, YARD_WAYS = 100., ('service', 'living_street', 'track')
LOW_STEP = 1.0         # ground this far over the line between a span's abutments is cleared in full
# Grade weight on the first station gap out of a junction (3+ roads): roads leave it level, so
# roads that overlap near it in plan are at one height. With free grades a link and the main
# road diverged by 0.78 m over the main road's sidewalk, and junction polygons tilted 24 %.
JUNCTION_FLAT = 10.0
# Ground roads whose surfaces touch in plan (two carriageways of a divided road, a lane beside
# a street) are tied to one height: on Khreshchatyk the carriageways overlapped by 1 m with
# profiles up to 1.02 m apart.
COUPLE = 1000.0
# A deck over a road: 4.5 m headroom + the deepest girder (ROADS.deckDepth of a
# main road, 1.5 m), per layer. A street slab is 1 m and keeps a little more air.
CLEARANCE, CLEAR_WEIGHT, CLEAR_PASSES = 6.0, 1e4, 12
# A foot bridge (foot_decks): stations every FOOT_STEP m, the slab's FOOT_CLEAR over a road
# (generator DECK_CLEAR.gap and its slack), a ramp of FOOT_GRADE up to it.
FOOT_STEP, FOOT_LIFT, FOOT_CLEAR, FOOT_GRADE = 5., .3, 6.1, .12
# The most a bank's street lifts a foot bridge's end over the DEM, whose 25 m blur fills a quay in
FOOT_BANK = 6.
# Reserve the possible sidewalks of the rendered deck; clearance is measured at its
# soffit over the whole lower carriageway, including skew crossings. Numerical slack
# stays above the 4.5 m headroom rather than silently accepting a shortfall from it.
DECK_OVERHANG, CLEAR_SLACK, CLEAR_TOL = 2., .1, .05
CLEAR_EXTRA = 6.
# A tunnel's floor under the street it passes under: generator ROADS.portal's head (5.2 m)
# and the ground over its roof.
UNDERPASS = 6.
# Steepest grade the solve may make by class, where the ground itself is gentler. The clearance
# springs alone raised a deck over 50-80 m: Kyiv's Borshchahivska bridge 14 %, the Povitrianykh
# Syl overpass 11 %. An edge over its limit gets a stiffer grade weight and the solve runs again,
# so the rise spreads over a longer approach (real urban overpasses: 4-6 %).
GRADE_MAX = {'motorway': .05, 'trunk': .05, 'primary': .06, 'secondary': .06, 'tertiary': .07,
             'motorway_link': .07, 'trunk_link': .07, 'primary_link': .07, 'secondary_link': .07}
GRADE_DEFAULT, GRADE_PASSES, STIFF_MAX = .08, 4, 30.
# A deck dipping this far between two higher parts of itself is filled to their level (brim) and
# the solve runs again, SAG_PASSES times at most, the weight of a sagging station SAG_WEIGHT.
SAG_TOL, SAG_PASSES, SAG_WEIGHT = .3, 3, 30.
# The system solved exactly (sparse Cholesky in earthng_native.dll) rather than by conjugate gradients
# to tol; EARTHNG_PROFILE_EXACT=0 keeps CG (the heights of packs before 5.12.2026).
EXACT = os.environ.get('EARTHNG_PROFILE_EXACT', '1').strip() not in ('0', 'no', 'off', 'false')


def crossings(pos, seg_of, same, upper, lower, widths, levels):
    """Vertices of the overlap between upper deck and lower road station ribbons.

    Heights vary affinely along each straight station edge, so their least separation
    over the common polygon occurs at a vertex. Centre-line intersections alone missed
    a wide road's edges and bridges that overlap a road without their axes crossing.
    Returns edge starts (a, b) and longitudinal parameters (u, t) at each vertex.
    """
    import native_tool
    native = native_tool.kernels()
    if native is not None and native.has_crossings:
        # the same arithmetic and order in earthng_native.dll (15 of Tokyo's 117 s index here)
        return native.crossings(pos, seg_of, same, upper, lower, widths, levels)
    return python_crossings(pos, seg_of, same, upper, lower, widths, levels)


def _dot2(a, b):
    """a0*b0 + a1*b1 in plain doubles. numpy hands a dot of two 2-vectors (and norm) to BLAS,
    whose kernel fuses it into an FMA on some CPUs and not on others (the Linux CI runner and
    this PC differed in the last bits), and the native kernel is checked against this bit for bit."""
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1])


def python_crossings(pos, seg_of, same, upper, lower, widths, levels):
    """crossings in numpy (and the reference for the native one)."""
    e0 = np.flatnonzero(same)
    top, bottom = e0[upper[e0]], e0[lower[e0]]
    if not len(top) or not len(bottom):
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0), np.zeros(0)
    cell = 32.0
    mid = (pos[bottom] + pos[bottom + 1]) / 2
    key = np.floor(mid / cell).astype(np.int64)
    bins = {}
    for k, (x, y) in enumerate(key.tolist()):
        bins.setdefault((x, y), []).append(k)
    # A midpoint hash keeps country-sized indexes compact. Every lower edge is at
    # most STEP long; expand a deck's query by the largest lower half width and length.
    reach = float(np.max(widths[bottom])) / 2 + STEP / 2

    def ribbon(p, r, half):
        normal = np.array([-r[1], r[0]]) * (half / max(math.sqrt(_dot2(r, r)), 1e-9))
        return [p - normal, p + r - normal, p + r + normal, p + normal]

    def clip(poly, q, d, half):
        length = math.sqrt(_dot2(d, d))
        if length < 1e-9:
            return []
        axis = d / length
        normal = np.array([-axis[1], axis[0]])
        # dot(p-q, n) >= bound: longitudinal ends and both lateral edges.
        for n, bound in ((axis, 0.), (-axis, -length), (normal, -half), (-normal, -half)):
            if not poly:
                break
            result = []
            a = poly[-1]; da = _dot2(a - q, n) - bound
            for b in poly:
                db = _dot2(b - q, n) - bound
                if (da >= 0) != (db >= 0):
                    result.append(a + (b - a) * (da / (da - db)))
                if db >= 0:
                    result.append(b)
                a, da = b, db
            poly = result
        return poly

    out = ([], [], [], [])
    for a in top.tolist():
        p, r = pos[a], pos[a + 1] - pos[a]
        poly = ribbon(p, r, widths[a] / 2 + DECK_OVERHANG)
        low = np.min(poly, axis=0); high = np.max(poly, axis=0)
        lo = np.floor((low - reach) / cell).astype(int)
        hi = np.floor((high + reach) / cell).astype(int)
        near = [k for x in range(lo[0], hi[0] + 1) for y in range(lo[1], hi[1] + 1)
                for k in bins.get((x, y), ())]
        if not near:
            continue
        b = bottom[near]
        b = b[(seg_of[a] != seg_of[b]) & (levels[a] > levels[b])]
        q, d = pos[b], pos[b + 1] - pos[b]
        half = widths[b] / 2
        hit = np.all(np.maximum(q, q + d) + half[:, None] >= low, axis=1)
        hit &= np.all(np.minimum(q, q + d) - half[:, None] <= high, axis=1)
        for k in np.flatnonzero(hit).tolist():
            overlap = clip(poly, q[k], d[k], half[k])
            for point in overlap:
                u = np.clip(_dot2(point - p, r) / max(_dot2(r, r), 1e-9), 0, 1)
                t = np.clip(_dot2(point - q[k], d[k]) / max(_dot2(d[k], d[k]), 1e-9), 0, 1)
                out[0].append(a); out[1].append(int(b[k])); out[2].append(u); out[3].append(t)
    return (np.array(out[0], int), np.array(out[1], int), np.array(out[2]), np.array(out[3]))


def underpasses(pos, seg_of, same, tunnel, ground):
    """Where a ground road's centre line crosses a tunnel's in plan: the road's edge start, the
    tunnel's edge start (edge = e, e+1) and the crossing's parameter along each. A tunnel is
    known by its tag; what it passes under is found here."""
    e0 = np.flatnonzero(same)
    tube, road = e0[tunnel[e0]], e0[ground[e0]]
    none = (np.zeros(0, int), np.zeros(0, int), np.zeros(0), np.zeros(0))
    if not len(tube) or not len(road):
        return none
    cell, M = 32.0, 1 << 21

    def keys(xy, dx=0, dy=0):
        return (np.floor(xy[:, 0] / cell).astype(np.int64) + dx + M) * (2 * M) + np.floor(xy[:, 1] / cell).astype(np.int64) + dy + M
    # every edge is at most STEP long: a crossing lies within a cell of both midpoints
    tube_keys = np.unique(np.concatenate([keys((pos[tube] + pos[tube + 1]) / 2, dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]))
    road_key = keys((pos[road] + pos[road + 1]) / 2)
    keep = np.isin(road_key, tube_keys)
    road, road_key = road[keep], road_key[keep]
    if not len(road):
        return none
    order = np.argsort(road_key, kind='stable')
    road, road_key = road[order], road_key[order]
    out = ([], [], [], [])
    for a in tube.tolist():
        mid = (pos[a:a + 1] + pos[a + 1:a + 2]) / 2
        near = [road[lo:hi] for lo, hi in ((np.searchsorted(road_key, k, 'left'), np.searchsorted(road_key, k, 'right'))
                                           for k in (int(keys(mid, dx, dy)[0]) for dx in (-1, 0, 1) for dy in (-1, 0, 1))) if hi > lo]
        if not near:
            continue
        b = np.concatenate(near)
        b = b[seg_of[b] != seg_of[a]]
        p, r = pos[a], pos[a + 1] - pos[a]
        q, d = pos[b], pos[b + 1] - pos[b]
        cross = r[0] * d[:, 1] - r[1] * d[:, 0]
        w = q - p
        with np.errstate(divide='ignore', invalid='ignore'):
            t = (w[:, 0] * d[:, 1] - w[:, 1] * d[:, 0]) / cross
            u = (w[:, 0] * r[1] - w[:, 1] * r[0]) / cross
        # (a crossing at a station of both is on the end of four edges: none may miss it by rounding)
        hit = (np.abs(cross) > 1e-9) & (t >= -1e-6) & (t <= 1 + 1e-6) & (u >= -1e-6) & (u <= 1 + 1e-6)
        for k in np.flatnonzero(hit).tolist():
            out[0].append(int(b[k])); out[1].append(a)
            out[2].append(min(max(float(u[k]), 0.), 1.)); out[3].append(min(max(float(t[k]), 0.), 1.))
    return (np.array(out[0], int), np.array(out[1], int), np.array(out[2]), np.array(out[3]))


def close_pairs(pos, seg_of, width, ground, same):
    """Station -> nearby edge of another ground segment whose strip touches it: lateral
    distance to the edge < half widths + 0.5 m. Returns station rows a, edge start rows e
    (edge = e, e+1) and the parameter t of the closest point. Grid hashing, no SciPy."""
    import native_tool
    native = native_tool.kernels()
    if native is not None and native.has_solve:
        # the same arithmetic and order in earthng_native.dll (rust/crates/kernels solve.rs)
        return native.close_pairs(pos, seg_of, width, ground, same)
    return python_close_pairs(pos, seg_of, width, ground, same)


def python_close_pairs(pos, seg_of, width, ground, same):
    """close_pairs in numpy (and the reference for the native one)."""
    cell = 24.0
    e0 = np.flatnonzero(same)                     # edge e0 -> e0+1, both of one segment
    mid = (pos[e0] + pos[e0 + 1]) / 2
    M = 1 << 21
    def keys(xy, dx=0, dy=0):
        return (np.floor(xy[:, 0] / cell).astype(np.int64) + dx + M) * (2 * M) + np.floor(xy[:, 1] / cell).astype(np.int64) + dy + M
    ekey = keys(mid); order = np.argsort(ekey, kind='stable'); skey = ekey[order]
    out = ([], [], [])
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            nk = keys(pos, dx, dy)
            lo = np.searchsorted(skey, nk, 'left'); hi = np.searchsorted(skey, nk, 'right')
            cnt = hi - lo
            if not cnt.sum():
                continue
            ia = np.repeat(np.arange(len(pos)), cnt)
            ie = e0[order[lo[ia] + (np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt))]]
            keep = (seg_of[ia] != seg_of[ie]) & ground[ia] & ground[ie]
            ia, ie = ia[keep], ie[keep]
            a, b = pos[ie], pos[ie + 1]
            ab = b - a; L2 = np.maximum((ab ** 2).sum(1), 1e-9)
            t = np.clip(((pos[ia] - a) * ab).sum(1) / L2, 0, 1)
            d = np.linalg.norm(pos[ia] - (a + ab * t[:, None]), axis=1)
            keep = d < (width[ia] + width[ie]) / 2 + .5
            out[0].append(ia[keep]); out[1].append(ie[keep]); out[2].append(t[keep])
    if not out[0]:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    return tuple(np.concatenate(v) for v in out)


def layer(tags):
    try:
        value = abs(float(str(tags.get('layer', 1)).split(';')[0]))
        return value if math.isfinite(value) else 1.
    except (TypeError, ValueError):
        return 1.


def kind(tags):
    if tags.get('bridge') not in (None, 'no'):
        return 'bridge'
    if tags.get('tunnel') not in (None, 'no', 'building_passage'):
        return 'tunnel'
    return 'road'


def stations(segments, node_index):
    """All segments' stations at once (162k segments: a Python loop cost 12 s).

    Returns per-station arc length s, variable id, position, owning segment and the start of
    each segment's run; ends map to their graph node, interior stations get fresh ids."""
    n_seg = len(segments)
    lens = np.array([len(seg['xy']) for seg in segments])
    xy = np.concatenate([np.asarray(seg['xy'], dtype=float) for seg in segments])
    first = np.r_[0, np.cumsum(lens)[:-1]]
    step = np.r_[0., np.linalg.norm(np.diff(xy, axis=0), axis=1)]
    step[first] = 1.                       # a 1 m gap keeps the global arc length increasing
    cum = np.cumsum(step)
    base = cum[first]                      # each segment's start on the global arc length
    length = cum[first + lens - 1] - base
    n = np.maximum(1, np.ceil(length / STEP)).astype(np.int64)
    count = n + 1
    run = np.r_[0, np.cumsum(count)[:-1]]
    seg_of = np.repeat(np.arange(n_seg), count)
    k = np.arange(count.sum()) - run[seg_of]
    s = length[seg_of] * k / n[seg_of]
    g = base[seg_of] + s
    pos = np.column_stack([np.interp(g, cum, xy[:, 0]), np.interp(g, cum, xy[:, 1])])
    a = np.array([node_index[seg['nodes'][0]] for seg in segments])
    b = np.array([node_index[seg['nodes'][1]] for seg in segments])
    inner_run = len(node_index) + np.r_[0, np.cumsum(n - 1)[:-1]]
    ids = inner_run[seg_of] + k - 1
    ids[k == 0] = a[seg_of[k == 0]]
    ends = k == n[seg_of]
    ids[ends] = b[seg_of[ends]]
    nvar = len(node_index) + int((n - 1).sum())
    return s, ids, pos, seg_of, run, nvar


def csr(rows, cols, vals, n):
    """COO -> CSR with duplicates summed (no SciPy here)."""
    import native_tool
    native = native_tool.kernels()
    if native is not None and native.has_solve:
        # stable sort and np.add.reduceat's sums in earthng_native.dll, the same bits
        return native.csr(rows, cols, vals, n)
    return python_csr(rows, cols, vals, n)


def python_csr(rows, cols, vals, n):
    """csr in numpy (and the reference for the native one)."""
    key = rows * n + cols
    order = np.argsort(key, kind='stable')
    key, vals = key[order], vals[order]
    uniq, start = np.unique(key, return_index=True)
    data = np.add.reduceat(vals, start)
    r, c = uniq // n, uniq % n
    ptr = np.r_[0, np.cumsum(np.bincount(r, minlength=n))]
    return ptr, c, data


def spans(segments, node_index, kinds, dem):
    """{node variable: height} of the nodes inside a bridge mapped in pieces.

    Only an end on the ground is an abutment: a node where nothing but bridges meet is a split
    of the way, and the DEM under it is the water (the Golden Gate's deck, split at its north
    tower, dived to the sea). Between the abutments the heights run linearly along the deck."""
    ends = [(k, node_index[seg['nodes'][0]], node_index[seg['nodes'][1]]) for k, seg in enumerate(segments)]
    ground = {n for k, a, b in ends if kinds[k] <= 0 for n in (a, b)}
    links = {}
    for k, a, b in ends:
        if kinds[k] > 0 and a != b:
            xy = np.asarray(segments[k]['xy'], dtype=float)
            weight = 1. / max(float(np.linalg.norm(np.diff(xy, axis=0), axis=1).sum()), .5)
            links.setdefault(a, []).append((b, weight))
            links.setdefault(b, []).append((a, weight))
    inside = {n for n, near in links.items() if n not in ground and len(near) >= 2}
    heights, seen = {}, set()
    for start in inside:
        if start in seen:
            continue
        part, stack = [], [start]
        seen.add(start)
        while stack:
            n = stack.pop()
            part.append(n)
            for m, _ in links[n]:
                if m in inside and m not in seen:
                    seen.add(m)
                    stack.append(m)
        where = {n: i for i, n in enumerate(part)}
        system, values, anchored = np.zeros((len(part), len(part))), np.zeros(len(part)), False
        for n, i in where.items():
            for m, weight in links[n]:
                system[i, i] += weight
                if m in where:
                    system[i, where[m]] -= weight
                else:
                    values[i] += weight * dem[m]
                    anchored = True
        if anchored:                       # a ring of bridges with no way down keeps its DEM
            heights.update(zip(part, np.linalg.solve(system, values).tolist()))
    return heights


def chains(segments, node_index, kinds, which):
    """Segments of one kind (kinds == which) joined end to end: [[(segment, reversed)]], each in
    the order it is driven through. Two of the kind meeting at a node are one span through it,
    whatever else joins there; where three meet (a deck that forks) each goes on alone."""
    at = {}
    picked = [k for k in range(len(segments)) if kinds[k] == which]
    for k in picked:
        a, b = (node_index[n] for n in segments[k]['nodes'])
        if a != b:
            at.setdefault(a, []).append(k)
            at.setdefault(b, []).append(k)

    def beyond(k, node):
        """The piece the span runs on as past this node of piece k, or None."""
        here = at.get(node, ())
        if len(here) != 2 or here[0] == here[1]:
            return None
        return here[1] if here[0] == k else here[0]

    def ends(k):
        return node_index[segments[k]['nodes'][0]], node_index[segments[k]['nodes'][1]]
    seen, out = set(), []
    for k in picked:
        if k in seen or ends(k)[0] == ends(k)[1]:
            continue
        # back to the first piece, then forward through the span
        first, node, guard = k, ends(k)[0], 0
        while guard < len(picked):
            prev = beyond(first, node)
            if prev is None or prev == k:
                break
            a, b = ends(prev)
            first, node, guard = prev, (a if b == node else b), guard + 1
        chain, cur = [], first
        while cur is not None and cur not in seen:
            seen.add(cur)
            a, b = ends(cur)
            flip = a != node
            chain.append((cur, flip))
            node = a if flip else b
            cur = beyond(cur, node)
        out.append(chain)
    return out


def majorant(s, z):
    """The least concave line over the points (s, z), s increasing: a string pulled tight over
    them. A deck on it has no dip between two higher parts of itself."""
    hull = []
    for k in range(len(s)):
        while len(hull) >= 2:
            a, b = hull[-2], hull[-1]
            if (z[b] - z[a]) * (s[k] - s[a]) <= (z[k] - z[a]) * (s[b] - s[a]):
                hull.pop()
            else:
                break
        hull.append(k)
    return np.interp(s, s[hull], z[hull])


def brim(z):
    """The profile with its hollows filled to their brims: at each point the lower of the highest
    point before it and the highest after it. What it adds is a dip between two higher parts
    of the line, the letter M; a ramp's own curve up to the deck is left as it is."""
    z = np.asarray(z, dtype=float)
    return np.minimum(np.maximum.accumulate(z), np.maximum.accumulate(z[::-1])[::-1])


def solve(segments, sample, iterations=400, tol=1e-3, emit=None, fine=None):
    """Heights for every segment's stations. sample(xy) -> DEM height (vectorised, NaN outside).
    fine(xy) -> where that height is a LiDAR ground's (Mosaic.fine); None: nowhere.

    Returns a list of (s, h) per segment and {node id: h}."""
    nodes = sorted({n for seg in segments for n in seg['nodes']})
    node_index = {n: k for k, n in enumerate(nodes)}
    s, ids, pos_st, seg_of, run, nvar = stations(segments, node_index)
    pos = np.zeros((nvar, 2)); pos[ids] = pos_st
    same = seg_of[1:] == seg_of[:-1]                       # consecutive stations of one segment
    ds = np.diff(s)
    ea, eb, el = ids[:-1][same], ids[1:][same], np.maximum(ds[same], .5)
    mass = np.bincount(ea, el / 2, nvar) + np.bincount(eb, el / 2, nvar)
    tri = same[:-1] & same[1:]
    ta, tb, tc = ids[:-2][tri], ids[1:-1][tri], ids[2:][tri]
    tl = np.maximum((ds[:-1][tri] + ds[1:][tri]) / 2, .5)
    # ... and through a node where one road only carries on as another: the station before it,
    # the node, the station after it
    bounds = np.r_[run, len(s)]
    seg_a = np.array([node_index[seg['nodes'][0]] for seg in segments])
    seg_b = np.array([node_index[seg['nodes'][1]] for seg in segments])
    meets = np.bincount(np.r_[seg_a, seg_b], minlength=len(node_index))
    # per segment end: its node, the station next to it and the gap between the two
    end_node = np.r_[seg_a, seg_b]
    end_next = np.r_[ids[bounds[:-1] + 1], ids[bounds[1:] - 2]]
    end_gap = np.r_[s[bounds[:-1] + 1] - s[bounds[:-1]], s[bounds[1:] - 1] - s[bounds[1:] - 2]]
    through = np.flatnonzero((meets[end_node] == 2) & np.r_[seg_a != seg_b, seg_a != seg_b])
    through = through[np.argsort(end_node[through], kind='stable')]
    pair = through.reshape(-1, 2)          # a node of two ends, neither a loop's: its two ends
    ja, jb, jc = end_next[pair[:, 0]], end_node[pair[:, 0]], end_next[pair[:, 1]]
    distinct = (end_node[pair[:, 0]] == end_node[pair[:, 1]]) & (ja != jc) & (ja != jb) & (jc != jb)
    ta, tb, tc = np.r_[ta, ja[distinct]], np.r_[tb, jb[distinct]], np.r_[tc, jc[distinct]]
    tl = np.r_[tl, np.maximum((end_gap[pair[:, 0]] + end_gap[pair[:, 1]])[distinct] / 2, .5)]
    dem = sample(pos)
    # whole OSM ways reach past the downloaded DEM (their tiles fail no_dem anyway): there the
    # height only follows the neighbours
    known = np.isfinite(dem)
    dem[~known] = np.median(dem[known]) if known.any() else 0.
    target = dem.copy(); weight = np.where(known, 1., 1e-3)
    kinds = np.array([{'road': 0, 'bridge': 1, 'tunnel': -1}[kind(seg['tags'])] for seg in segments])
    layers = np.array([max(1., layer(seg['tags'])) for seg in segments])
    k_st = kinds[seg_of]
    # A tunnel runs straight between its mouths and dives only under ground lower than that
    # line. A node where nothing but tunnels meet is a split of the way, no mouth: the DEM
    # there is the mountain's top. Within MOUTH m of a mouth (a quarter of a short tunnel) the
    # ground over it is the hillside it enters: nothing to dive under, though it lies less than
    # TUNNEL_DEPTH over the floor there (a tunnel into a hill dived 5 m inside each mouth and
    # climbed back under the summit). Where it has to dive (under level ground, under a river)
    # the pull is firm: pulled softly a tunnel 200 m long got 6 m under a river whose bed lay
    # 5 m down, its roof in the water.
    tube = spans(segments, node_index, -kinds, dem) if (kinds < 0).any() else {}
    for chain in chains(segments, node_index, kinds, -1) if (kinds < 0).any() else ():
        cv_, cs_, at_, level, yard = [], [], 0., 1., False
        for k, flip in chain:
            sid, ss = ids[int(bounds[k]):int(bounds[k + 1])], s[int(bounds[k]):int(bounds[k + 1])]
            if flip:
                sid, ss = sid[::-1], ss[-1] - ss[::-1]
            skip = 1 if cv_ else 0
            cv_ += sid[skip:].tolist(); cs_ += (at_ + ss[skip:]).tolist()
            at_ += float(ss[-1])
            level = max(level, float(layers[k]))
            yard = yard or segments[k]['tags'].get('highway') in YARD_WAYS
        cv_, cs_ = np.array(cv_), np.array(cs_)
        if len(cv_) < 3 or len(set(cv_.tolist())) != len(cv_) or at_ < 1e-6:
            continue
        z0, z1 = tube.get(int(cv_[0]), dem[cv_[0]]), tube.get(int(cv_[-1]), dem[cv_[-1]])
        chord = z0 + (z1 - z0) * cs_ / at_
        # an end where the tunnel forks is no mouth (spans): the reach is counted from real ones
        reach = min(MOUTH, at_ / 4)
        inside = np.ones(len(cv_), bool)
        if int(cv_[0]) not in tube:
            inside &= cs_ >= reach
        if int(cv_[-1]) not in tube:
            inside &= at_ - cs_ >= reach
        want = np.where(inside, np.minimum(chord, dem[cv_] - TUNNEL_DEPTH * level), chord)
        # An arch through a house is tagged tunnel=yes as often as building_passage (254 of
        # Kyiv's 303 tunnels) and the houses are not known here: a yard's way, or a tunnel
        # shorter than REAL_TUNNEL, is pulled softly, as all were, and the generator levels it.
        real = at_ >= REAL_TUNNEL and not yard
        firm = np.where(real & (want < chord - 1.), FIRM, SOFT)
        inner = slice(1, -1)
        target[cv_[inner]] = want[inner]
        weight[cv_[inner]] = np.where(known[cv_[inner]], firm[inner], 1e-3)
        for e in (0, -1):
            n = int(cv_[e])
            if n in tube:
                target[n] = min(tube[n], dem[n] - TUNNEL_DEPTH * level)
                weight[n] = SOFT if known[n] else 1e-3
    # A span keeps the chord between its abutments. The river bed is not a target, or the
    # deck sags into the valley. What it crosses lies at the lowest ground under it: the deck
    # stands BRIDGE_CLEAR over that, so a flat overpass (over rails the graph does not have)
    # rises by all of it, a river bridge by what its banks lack, a viaduct not at all. Pulled
    # to BRIDGE_CLEAR over the ground under every station, the deck rose over each bank and
    # fell back over the water. Ground that stands over the chord inside the span (LOW_STEP) is
    # cleared like any other, and the target is the line over its own high points.
    deck = spans(segments, node_index, kinds, dem) if (kinds > 0).any() else {}
    decks = []                              # a span's stations: (variables, metres along)
    for chain in chains(segments, node_index, kinds, 1) if (kinds > 0).any() else ():
        cv_, cs_, at_, level = [], [], 0., 1.
        for k, flip in chain:
            sid, ss = ids[int(bounds[k]):int(bounds[k + 1])], s[int(bounds[k]):int(bounds[k + 1])]
            if flip:
                sid, ss = sid[::-1], ss[-1] - ss[::-1]
            skip = 1 if cv_ else 0
            cv_ += sid[skip:].tolist(); cs_ += (at_ + ss[skip:]).tolist()
            at_ += float(ss[-1])
            level = max(level, float(layers[k]))
        cv_, cs_ = np.array(cv_), np.array(cs_)
        if len(set(cv_.tolist())) != len(cv_) or at_ < 1e-6:
            continue                        # a ring of bridges keeps its DEM
        # an end where the span forks or ends on another bridge is no abutment (spans)
        z0, z1 = deck.get(int(cv_[0]), dem[cv_[0]]), deck.get(int(cv_[-1]), dem[cv_[-1]])
        chord = z0 + (z1 - z0) * cs_ / at_
        rise = max(0., BRIDGE_CLEAR * level - float(np.max(chord - dem[cv_])))
        over = np.clip((dem[cv_] - chord) / LOW_STEP, 0., 1.)
        want = np.maximum(chord + rise, dem[cv_] + BRIDGE_CLEAR * level * over)
        want[0], want[-1] = z0, z1
        for e in (0, -1):
            n = int(cv_[e])
            if n in deck:
                want[e] = max(deck[n], dem[n] + BRIDGE_CLEAR * level * float(np.clip((dem[n] - deck[n]) / LOW_STEP, 0., 1.)))
                target[n] = max(target[n], want[e]) if weight[n] == SOFT else want[e]
                weight[n] = SOFT if known[n] else 1e-3
        if len(cv_) >= 3:
            inner = cv_[1:-1]
            target[inner] = majorant(cs_, want)[1:-1]
            weight[inner] = np.where(known[inner], SOFT, 1e-3)
            decks.append((cv_, cs_))
    mw = weight * np.maximum(mass, .5)
    degree = np.bincount(np.array([node_index[n] for seg in segments for n in seg['nodes']]), minlength=nvar)
    # (on the ground and not up to a bridge or a tunnel: a yard's arch tagged a tunnel and the way
    # into it keep their stiff line over the soft pull down)
    spanned = {n for seg, k in zip(segments, kinds) if k != 0 for n in seg['nodes']}
    yard_seg = np.array([seg['tags'].get('highway') in YARD_WAYS and k == 0 and not spanned.intersection(seg['nodes'])
                         for seg, k in zip(segments, kinds)], bool)
    on_main = np.zeros(nvar, bool)
    np.logical_or.at(on_main, ids, ~yard_seg[seg_of])
    yard_tri = ~(on_main[ta] | on_main[tb] | on_main[tc])
    yard_edge = yard_seg[seg_of[:-1][same]]
    # a yard's way leaves a junction of yard ways alone as it likes (their surfaces are narrow);
    # out of a street it leaves level as every road does
    junction = ((degree[ea] >= 3) & (on_main[ea] | ~yard_edge)) | ((degree[eb] >= 3) & (on_main[eb] | ~yard_edge))
    flat = np.where(junction, JUNCTION_FLAT, 1.)
    scanned = np.zeros(nvar, bool) if fine is None else np.asarray(fine(pos), bool)
    alpha = np.where(scanned[ea] & scanned[eb], ALPHA_FINE, ALPHA)
    beta = np.where(scanned[ta] & scanned[tb] & scanned[tc], BETA_FINE, BETA)
    ce = np.where(yard_edge, ALPHA_YARD, alpha) * flat / el
    ct = np.where(yard_tri, BETA_YARD, beta) / tl ** 3
    edge_max = np.array([GRADE_MAX.get(segments[k]['tags'].get('highway'), GRADE_DEFAULT) for k in seg_of[:-1][same]])
    edge_max = np.maximum(edge_max, np.abs(dem[eb] - dem[ea]) / el + .01)   # a hill street keeps its hill
    stiff = np.ones(len(ea))
    widths = np.clip(np.array([seg.get('width', 4.) for seg in segments]), .5, 80.)
    pa, pe, pt = close_pairs(pos_st, seg_of, widths[seg_of], k_st == 0, same)
    va, vb1, vb2 = ids[pa], ids[pe], ids[pe + 1]
    keep = (va != vb1) & (va != vb2)
    va, vb1, vb2, pt = va[keep], vb1[keep], vb2[keep], pt[keep]
    # a bridge over a road: the deck (not the road under it) reaches clear above that road.
    # A lower road may itself be a bridge (stacked motorway interchanges).
    # Compare vertical levels, not just bridge versus non-bridge: short spans
    # have no interior station and their soft DEM offset alone can be zero.
    levels = kinds * layers
    xa, xb, xu, xt = crossings(pos_st, seg_of, same, k_st > 0, np.ones(len(k_st), bool),
                               widths[seg_of], levels[seg_of])
    xv = (ids[xa], ids[xa + 1], ids[xb], ids[xb + 1])
    apart = levels[seg_of[xa]] > levels[seg_of[xb]]
    for i in range(2):
        for j in range(2, 4):
            apart &= xv[i] != xv[j]                # not a ramp leaving the bridge's own node
    xa, xb, xu, xt = xa[apart], xb[apart], xu[apart], xt[apart]
    # A dual carriageway's two bridges run side by side: each one's deck ribbon overlaps the other
    # direction's approach, whose road is joined to the first by the carriageway's own nodes. Lifting
    # that road to clear the deck lifts the deck again (a feedback of 800 m on the Tallinna ringtee).
    # Only a pair whose centre lines really cross in plan is an overpass.
    if len(xa):
        def centre_lines_cross(u, w):
            a, b = np.asarray(segments[u]['xy'], float), np.asarray(segments[w]['xy'], float)
            p, r = a[:-1, None, :], (a[1:] - a[:-1])[:, None, :]
            q, t = b[None, :-1, :], (b[1:] - b[:-1])[None, :, :]
            cross = r[..., 0] * t[..., 1] - r[..., 1] * t[..., 0]
            d = q - p
            with np.errstate(divide='ignore', invalid='ignore'):
                su = (d[..., 0] * t[..., 1] - d[..., 1] * t[..., 0]) / cross
                sv = (d[..., 0] * r[..., 1] - d[..., 1] * r[..., 0]) / cross
            return bool(np.any((np.abs(cross) > 1e-9) & (su >= 0) & (su <= 1) & (sv >= 0) & (sv <= 1)))
        verdict = {}
        for u, w in set(zip(seg_of[xa].tolist(), seg_of[xb].tolist())):
            verdict[u, w] = centre_lines_cross(u, w)
        genuine = np.array([verdict[u, w] for u, w in zip(seg_of[xa].tolist(), seg_of[xb].tolist())], bool)
        xa, xb, xu, xt = xa[genuine], xb[genuine], xu[genuine], xt[genuine]
    # The deck and the road under it share the clearance, each taking its part: a deck alone
    # lifted the full 6 m over a 24 m DEM that has no cutting (an 11 m hill at every short
    # overpass of the Tartu mnt), and a lower road tied to its own deck then raised it again.
    separation = CLEARANCE * (levels[seg_of[xa]] - levels[seg_of[xb]]) + CLEAR_SLACK
    decked = len(xa)
    # A tunnel under a road is what a deck over one is, but for who moves: the street stays
    # where it is and the tunnel takes the whole of UNDERPASS under it. Short of that an
    # underpass with no station of its own inside (the soft pull to TUNNEL_DEPTH is theirs)
    # stayed level with the street it should have passed under.
    ua, ub, uu, ut = underpasses(pos_st, seg_of, same, k_st < 0, k_st == 0)
    if len(ua):
        joined = np.zeros(len(ua), bool)
        for i in (ids[ua], ids[ua + 1]):
            for j in (ids[ub], ids[ub + 1]):
                joined |= i == j                   # the street the tunnel comes up to at its mouth
        ua, ub, uu, ut = ua[~joined], ub[~joined], uu[~joined], ut[~joined]
    xa, xb, xu, xt = np.r_[xa, ua], np.r_[xb, ub], np.r_[xu, uu], np.r_[xt, ut]
    xv = (ids[xa], ids[xa + 1], ids[xb], ids[xb + 1])
    held = np.r_[np.ones(decked), np.zeros(len(ua))]     # 0: the upper road is not moved by its spring
    xc = ((1 - xu) * held, xu * held, -(1 - xt), -xt)
    def clearance(h):
        # an underpass's is measured from the street as solved, which its own spring leaves alone
        street = (1 - xu) * h[xv[0]] + xu * h[xv[1]]
        return np.r_[separation, UNDERPASS - street[decked:]]
    clear = clearance(target)
    # the road under a bridge passes close to the bridge's approaches in plan: they are not
    # one surface, so no coupling ties them (it dragged the trunk down to the underpass)
    if len(xa):
        touching = {}
        for k, seg in enumerate(segments):
            for n in seg['nodes']:
                touching.setdefault(n, set()).add(k)
        def approach(u, hops=2):
            near = {u}
            for _ in range(hops):
                near |= {m for k in near for n in segments[k]['nodes'] for m in touching[n]}
            return near
        apart_of = {}
        for u, w in set(zip(seg_of[xa].tolist(), seg_of[xb].tolist())):
            over, below = approach(u), approach(w) - {u}
            for k in over - below:
                apart_of.setdefault(k, set()).update(below - over)
            for k in below - over:
                apart_of.setdefault(k, set()).update(over - below)
        sa, sb = seg_of[pa[keep]], seg_of[pe[keep]]
        free = np.array([b not in apart_of.get(a, ()) for a, b in zip(sa.tolist(), sb.tolist())], bool)
        va, vb1, vb2, pt = va[free], vb1[free], vb2[free], pt[free]
    # residual h_a - (1-t) h_b1 - t h_b2, weight COUPLE
    cv, cw = (va, vb1, vb2), (np.ones(len(va)), -(1 - pt), -pt)
    trip, coef = (ta, tb, tc), (1., -2., 1.)

    # Every assemble has the same entries (only their values change with the grade and sag
    # passes): the first sorts them, the rest sum the new values in that order (python_csr's
    # stable order and reduceat, so the same bits as csr gives; Kyiv sorted 20 M entries 20 times)
    pattern = {}

    def assemble():
        g = ce * stiff
        vals = [mw, g, g, -g, -g]
        for i in range(3):
            for j in range(3):
                vals.append(COUPLE * cw[i] * cw[j])
        for i in range(3):
            for j in range(3):
                vals.append(ct * coef[i] * coef[j])
        vals = np.concatenate(vals)
        if not pattern:
            rows = [np.arange(nvar), ea, eb, ea, eb]
            cols = [np.arange(nvar), ea, eb, eb, ea]
            for i in range(3):
                for j in range(3):
                    rows.append(cv[i]); cols.append(cv[j])
            for i in range(3):
                for j in range(3):
                    rows.append(trip[i]); cols.append(trip[j])
            rows, cols = np.concatenate(rows), np.concatenate(cols)
            ptr, col, data = csr(rows, cols, vals, nvar)
            key = rows * nvar + cols
            order = np.argsort(key, kind='stable')
            key = key[order]
            rowof = np.repeat(np.arange(nvar), np.diff(ptr))
            pattern.update(order=order, start=np.flatnonzero(np.r_[True, key[1:] != key[:-1]]), ptr=ptr, col=col,
                           rowof=rowof, diagonal=col == rowof)
        else:
            ptr, col = pattern['ptr'], pattern['col']
            data = np.add.reduceat(vals[pattern['order']], pattern['start'])
        diag0 = np.bincount(pattern['rowof'], np.where(pattern['diagonal'], data, 0.), nvar)
        return ptr, col, data, diag0
    ptr, col, data, diag0 = assemble()

    # the clearance springs act only where a deck would be too low (a lower bound): on a
    # crossing in an active set, outside the CSR matrix
    active = np.zeros(len(xa))
    work = np.empty(len(col))
    # the same product and conjugate gradients in earthng_native.dll when it is built (rust/):
    # 85 of the 96 s of Kyiv's solve were these two in numpy
    import native_tool
    native = native_tool.kernels()

    def gap(h):
        return sum(c * h[v] for c, v in zip(xc, xv))

    def matvec(h, springs=True):
        if native is not None:
            return native.matvec(native.system(ptr, col, data, diag0, xv, xc, active, CLEAR_WEIGHT), h, springs)
        # 3000 times a solve over millions of entries: the same sums in buffers kept between calls
        if len(work) != len(col):
            work.resize(len(col), refcheck=False)
        np.take(h, col, out=work, mode='clip')
        np.multiply(work, data, work)
        out = np.add.reduceat(work, ptr[:-1])
        if springs and active.any():
            g = CLEAR_WEIGHT * active * gap(h)
            for c, v in zip(xc, xv):
                out += np.bincount(v, g * c, nvar)
        return out

    # The exact minimum by sparse Cholesky (direct.rs) where the library has it: conjugate gradients
    # from zero to a residual of tol stopped short of it, the heights depending on the start (a warm
    # start moved them by up to 9.4 m). One analysis serves every pass; CG stays the fallback.
    direct = [None if native is None or not EXACT else False]

    def cg(b):
        if native is not None:
            system = native.system(ptr, col, data, diag0, xv, xc, active, CLEAR_WEIGHT)
            if direct[0] is False:
                direct[0] = native.direct(system)
            if direct[0] is not None:
                solved = direct[0].solve(system, b)
                if solved is not None:
                    return solved[0], 0, solved[1]
                direct[0] = None
            return native.cg(system, b, iterations, tol)
        diag = diag0 + sum(np.bincount(v, CLEAR_WEIGHT * active * c * c, nvar) for c, v in zip(xc, xv))
        x = np.zeros(nvar); r = b.copy(); z = r / diag; p = z.copy(); rz = r @ z
        step = np.empty(nvar)
        norm0 = math.sqrt(b @ b) or 1.
        it = 0
        for it in range(iterations):
            if math.sqrt(r @ r) < tol * norm0 or rz <= 0:
                break                              # e.g. a flat DEM is already the answer
            ap = matvec(p)
            alpha = rz / (p @ ap)
            np.multiply(p, alpha, step); x += step
            np.multiply(ap, alpha, step); r -= step
            if math.sqrt(r @ r) < tol * norm0:
                break
            np.divide(r, diag, z); rz2 = r @ z
            p *= rz2 / rz; p += z; rz = rz2
        return x, it + 1, math.sqrt(r @ r) / norm0

    # solve for the offset from the DEM: the start residual is small and well scaled. A spring
    # gives part of the clearance only: its target is raised by the shortfall and solved again.
    base = mw * target
    aim = clear.copy()
    ceiling = aim + CLEAR_EXTRA
    steep = sagging = 0
    for sag_pass in range(SAG_PASSES + 1):
        for grade_pass in range(GRADE_PASSES + 1):
            for _ in range(CLEAR_PASSES + 1):
                b = base - matvec(dem)
                for c, v in zip(xc, xv):
                    b += np.bincount(v, CLEAR_WEIGHT * active * aim * c, nvar)
                x, its, residual = cg(b)
                # A lower bridge can itself have risen in this solve. Its DEM target is
                # no longer the road below us: measure the solved surfaces every pass.
                clear = clearance(dem + x)
                short = clear - gap(dem + x)
                if not len(xa) or short.max() < CLEAR_TOL:
                    break
                # a low crossing joins the set; an active one aims higher by what it still lacks
                # The aim stops CLEAR_EXTRA m over the first one: a crossing whose lower road is tied to
                # the deck (an interchange's ramps) would otherwise chase it up a hill.
                was_aim, was_active = aim, active
                aim = np.minimum(np.where(active > 0, aim + np.maximum(short, 0), clear), ceiling)
                active = np.where(short > CLEAR_TOL, 1., active)
                # The next pass would solve the same system (the same springs aiming at the same
                # heights; an idle spring's aim is taken afresh when it joins) and so give the same
                # heights: the passes left change nothing. Kyiv's 12 crossings that never get
                # their clearance ran all 13 passes in each of 20 grade and sag passes.
                if np.array_equal(active, was_active) and np.array_equal(aim[active > 0], was_aim[active > 0]):
                    break
            h = dem + x
            grade = np.abs(h[eb] - h[ea]) / el
            over = grade > edge_max + .002
            steep = int(over.sum())
            if not steep or grade_pass == GRADE_PASSES:
                break
            # the grade weight goes with the square of the excess; neighbours take the rest next pass
            # capped, so the clearance springs (CLEAR_WEIGHT) still win where both cannot hold
            stiff[over] = np.minimum(stiff[over] * np.clip(3 * (grade[over] / edge_max[over]) ** 2, 2, 30), STIFF_MAX)
            ptr, col, data, diag0 = assemble()
        # A deck risen over one road and again over the next sags between them: what still dips
        # between two higher parts of the solved deck is filled to their level.
        h = dem + x
        sagging, lifted = 0, False
        for cv_, cs_ in decks:
            line = brim(h[cv_])
            low = line - h[cv_] > SAG_TOL
            low[0] = low[-1] = False
            if low.any():
                sagging += 1
                if sag_pass < SAG_PASSES:
                    at = cv_[low]
                    target[at] = np.maximum(target[at], line[low])
                    weight[at] = np.where(known[at], SAG_WEIGHT, 1e-3)
                    lifted = True
        if not lifted:
            break
        mw = weight * np.maximum(mass, .5)
        base = mw * target
        ptr, col, data, diag0 = assemble()
    if emit:
        low = int((short > .5).sum()) if len(xa) else 0
        worst = f', worst {short.max():.2f} m' if low else ''
        emit(f'profile: {nvar} stations, {len(va)} close station-edge pairs, {decked} bridge crossings and {len(xa) - decked} underpasses '
             f'({low} short of clearance{worst}), {steep} edges over their grade after {grade_pass} grade passes, '
             f'{sagging} of {len(decks)} bridges sagging after {sag_pass} passes, '
             f'{f"{its} CG iterations" if its else "exact solve"}, residual {residual:.1e}')
    h = dem + x
    hs = h[ids]
    bounds = np.r_[run, len(s)]
    profiles = [(s[bounds[k]:bounds[k + 1]], hs[bounds[k]:bounds[k + 1]]) for k in range(len(segments))]
    return profiles, {n: float(h[k]) for n, k in node_index.items()}


def foot_decks(segments, sample, crossings, banks=None):
    """(s, h) per foot bridge, solved alone: roads are never moved for one.

    Ends lie on the ground, or level with the street of the bank where it stands higher (banks(xy):
    the height of the street by each point, nan without one), and pieces of one bridge share their
    nodes (spans). Between them the
    deck runs straight, FOOT_LIFT over the ground at least, so that a little bridge over a stream
    shows, and climbs at FOOT_GRADE to clear a road under it, its ends staying where they are
    however short the climb. crossings[k]: (s along the deck, the road's height, its half width).
    A road well over the deck's line passes above it."""
    nodes = sorted({n for seg in segments for n in seg['nodes']})
    node_index = {n: k for k, n in enumerate(nodes)}
    at = np.zeros((len(nodes), 2))
    for seg in segments:
        at[node_index[seg['nodes'][0]]], at[node_index[seg['nodes'][1]]] = seg['xy'][0], seg['xy'][-1]

    def known(heights):
        return np.where(np.isfinite(heights), heights, np.nanmedian(heights) if np.isfinite(heights).any() else 0.)

    dem = known(np.asarray(sample(at), dtype=float))
    if banks is not None:
        dem = np.minimum(np.fmax(dem, banks(at)), dem + FOOT_BANK)
    deck = spans(segments, node_index, np.ones(len(segments)), dem)
    out = []
    for seg, over in zip(segments, crossings):
        xy = np.asarray(seg['xy'], dtype=float)
        cum = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        s = np.unique(np.r_[cum, np.linspace(0., cum[-1], max(2, int(math.ceil(cum[-1] / FOOT_STEP)) + 1))])
        a, b = (node_index[n] for n in seg['nodes'])
        z0, z1 = deck.get(a, dem[a]), deck.get(b, dem[b])
        chord = z0 + (z1 - z0) * s / max(cum[-1], 1e-6)
        ground = known(np.asarray(sample(np.column_stack([np.interp(s, cum, xy[:, 0]), np.interp(s, cum, xy[:, 1])])), dtype=float))
        # a bank's height may stand in for the DEM's at an end: the slope to it stays in the deck
        h = np.maximum(chord, ground + FOOT_LIFT)
        for sc, road, half in over:
            top = road + FOOT_CLEAR
            if road < np.interp(sc, s, chord) + 2.:
                before = max(FOOT_GRADE, (top - z0) / max(sc - half, 1.))
                after = max(FOOT_GRADE, (top - z1) / max(cum[-1] - sc - half, 1.))
                h = np.maximum(h, top - np.where(s < sc, before * np.maximum(sc - s - half, 0.), after * np.maximum(s - sc - half, 0.)))
        h[0], h[-1] = z0, z1
        out.append((s, h))
    return out


class Mosaic:
    """Terrain.sample for millions of points: the PNG tiles round them stitched, BLOCK x BLOCK
    tiles at a time. One grid over all the points' bounding box was 4.7 GiB for Estonia at z13
    (the sea and the empty bogs included), and the solve samples the DEM once."""
    BLOCK = 8

    def __init__(self, terrain, xy=None):
        self.zoom = getattr(terrain, 'zoom', 12)
        self.terrain = terrain

    def fine(self, xy):
        """Where a finer ground was burnt into the z13 tiles, by point."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        if self.zoom != 13 or not len(xy):
            return np.zeros(len(xy), bool)
        x, y = self._px(*self.terrain.frame.geographic(xy[:, 0], xy[:, 1]), 13)
        tiles, which = np.unique(np.stack([x // 256, y // 256], -1).astype(int), axis=0, return_inverse=True)
        folder = self.terrain.cache / 'terrain' / '13'
        return np.array([(folder / str(a) / f'{b}.png').exists() for a, b in tiles.tolist()], bool)[which.ravel()]

    def _grid(self, tx0, ty0, tx1, ty1, needed):
        """The pixels of tiles tx0..tx1, ty0..ty1, of those in `needed` only (NaN where a tile is
        missing or not asked for). The edge tiles of a downloaded DEM may be missing on disk, and
        z13 upsamples from z12 neighbours: reading just what the points reach keeps to the tiles
        a grid over them read."""
        # a z13 grid has four times the pixels: single precision (millimetres at 1000 m)
        grid = np.full(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256), np.nan,
                       dtype=np.float32 if self.zoom > 12 else float)
        for a, b in sorted(needed):
            if tx0 <= a <= tx1 and ty0 <= b <= ty1:
                if self.terrain.has(a, b):
                    ix = np.arange(a * 256, a * 256 + 256); iy = np.arange(b * 256, b * 256 + 256)
                    gx, gy = np.meshgrid(ix, iy)
                    grid[(b - ty0) * 256:(b - ty0 + 1) * 256,
                         (a - tx0) * 256:(a - tx0 + 1) * 256] = self.terrain.pixels(gx.ravel(), gy.ravel()).reshape(256, 256)
        return grid

    @staticmethod
    def _px(lon, lat, zoom=12):
        scale = 256 * 2 ** zoom
        return (np.asarray(lon) + 180) / 360 * scale, (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * scale

    def sample(self, xy, smooth=True, missing=False):
        """Same filter and result as Terrain.sample (smooth 5-tap bilinear)."""
        from fast_sources import LIFT
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        native = getattr(self.terrain, 'native', None)
        native = native() if native is not None else None
        if native is not None:
            # the same pixels without the grids (a foot bridge's few points filled 52 MB of NaN)
            out = native.sample(xy, smooth, missing=True, single=self.zoom > 12)
            if not missing and not np.isfinite(out).all():
                raise FileNotFoundError('no_dem: profile stations outside the downloaded DEM')
            return out
        lon, lat = self.terrain.frame.geographic(xy[:, 0], xy[:, 1])
        x, y = self._px(lon, lat, self.zoom)
        ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
        u, v = x - ix, y - iy
        offsets = [(0, 0, 1.)] if not smooth else [(0, 0, .5), (-1, 0, .125), (1, 0, .125), (0, -1, .125), (0, 1, .125)]
        z = np.zeros(len(x))
        # the points of one block of tiles at a time, in the order of their block key
        bx, by = ix // 256 // self.BLOCK, iy // 256 // self.BLOCK
        key = bx * 65536 + by
        order = np.argsort(key, kind='stable')
        starts = np.flatnonzero(np.r_[True, key[order][1:] != key[order][:-1]])
        for first, last in zip(starts, np.r_[starts[1:], len(order)]):
            at = order[first:last]
            # a tile of margin each side: the 5-tap filter and the bilinear corner reach one pixel out
            x0, y0 = int(bx[at[0]]) * self.BLOCK - 1, int(by[at[0]]) * self.BLOCK - 1
            # the pixels the filter reads: from one before (ix, iy) to two after, in 256 px tiles
            reach = np.unique(np.concatenate([((ix[at] + dx) // 256) * 65536 + (iy[at] + dy) // 256
                                              for dx in (-1, 2) for dy in (-1, 2)]))
            g = self._grid(x0, y0, x0 + self.BLOCK + 1, y0 + self.BLOCK + 1,
                           [divmod(int(k), 65536) for k in reach])
            gx, gy = ix[at] - x0 * 256, iy[at] - y0 * 256
            for dx, dy, w in offsets:
                a, b = gx + dx, gy + dy
                z[at] += w * ((g[b, a] * (1 - u[at]) + g[b, a + 1] * u[at]) * (1 - v[at])
                              + (g[b + 1, a] * (1 - u[at]) + g[b + 1, a + 1] * u[at]) * v[at])
        if not missing and not np.isfinite(z).all():
            raise FileNotFoundError('no_dem: profile stations outside the downloaded DEM')
        return z + LIFT
