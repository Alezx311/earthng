"""Natural source classes shared by the country compiler and material builder.

These are ordinary v2 area kinds: the binary layout does not change. WorldCover
is a fallback, never a replacement for explicitly mapped OSM land use.
"""
VERSION = 1
NATURAL = ('meadow', 'farmland', 'orchard', 'vineyard', 'scrub', 'heath',
           'bare_rock', 'scree', 'beach', 'wetland', 'glacier', 'bare_ground')
WORLD_COVER = {10: 'forest', 20: 'scrub', 30: 'meadow', 40: 'farmland',
               60: 'bare_ground', 70: 'glacier', 80: 'water', 90: 'wetland',
               95: 'wetland', 100: 'heath'}
# Built-up (50) has no natural fallback. Class 60 does not distinguish rock/sand.
PRIORITY = ('paved', 'water', 'glacier', 'bare_rock', 'scree', 'beach', 'wetland',
            'orchard', 'vineyard', 'farmland', 'meadow', 'heath', 'scrub', 'forest', 'park', 'bare_ground', 'residential')


def partition(areas):
    """Disjoint mapped footprints prevent coplanar natural overlays in new packs.

    Clip in authoring, not in the game's frame loop. Keep original feature ids
    where possible and preserve holes. Unknown future classes pass through.
    """
    import shapely
    rank = {kind: n for n, kind in enumerate(PRIORITY)}
    claimed, result = [], []

    def first(f):
        # A pitch claims its ground before everything else: a running track mapped as a filled
        # oval (paved, the first of the kinds) took the grass pitch inside it whole, and a stadium
        # was one slab of tartan.
        # A railway platform likewise: a slab cut round the station's paved yard keeps its outline
        # (generator.lua SCATTER.platform raises it whole).
        tags = f.get('tags') or {}
        return 0 if tags.get('leisure') == 'pitch' or tags.get('railway') == 'platform' else 1
    for feature in sorted(areas, key=lambda f: (first(f), rank.get(f['kind'], 100), f['id'])):
        if feature['kind'] not in rank:
            result.append(feature)
            continue
        rings = feature['rings']
        original = shapely.make_valid(shapely.Polygon(rings[0], rings[1:]))
        # only what is near: a union of the whole cell for each of its hundreds of footprints
        # was a seventh of a cell's export
        x0, y0, x1, y1 = box = original.bounds
        near = [g for b, g in claimed if b[0] <= x1 and b[2] >= x0 and b[1] <= y1 and b[3] >= y0]
        geometry = shapely.difference(original, shapely.union_all(near)) if near else original
        claimed.append((box, original))
        def parts(g):
            if g.geom_type == 'Polygon':
                yield g
            elif hasattr(g, 'geoms'):
                for child in g.geoms:
                    yield from parts(child)
        if geometry.equals(original):
            result.append(feature)
            continue
        for n, part in enumerate(parts(geometry)):
            if part.is_empty or part.area < .01:
                continue
            # Heights on area boundaries are unused by the runtime; sampling
            # the final ground also avoids invalid interpolated Z at intersections.
            output = [[[float(p[0]), float(p[1]), 0.] for p in ring.coords]
                      for ring in [part.exterior, *part.interiors]]
            result.append(dict(feature, id=f"{feature['id']}:cover:{n}", rings=output))
    return result


def ground_kind(tags):
    land, natural = tags.get('landuse'), tags.get('natural')
    if natural in ('bare_rock', 'scree', 'beach', 'wetland', 'glacier', 'scrub', 'heath'):
        return natural
    if natural == 'shingle':
        return 'scree'
    if natural in ('sand', 'bare_ground'):
        return 'beach' if natural == 'sand' else 'bare_ground'
    if natural in ('grassland', 'fell') or land in ('meadow', 'grass'):
        return 'meadow'
    if land in ('farmland', 'farmyard', 'orchard', 'vineyard'):
        return 'bare_ground' if land == 'farmyard' else land
    return None
