"""What the developer's loop does with each Lua file of the mod when it changes (dev.py push).

Every file of mod/lua/ge/extensions/e2r has an entry (test_dev_modules.py holds that), so a new
module is classified when it is added, not when its reload first goes wrong.

tier
  A     the file runs over the loaded module's table (hotswap.lua); nothing else to do
  B     the same, and a recipe: fields of the table to carry over, Lua to run before and after
  C     the module holds the running world (scene objects, a build in flight, engine hooks):
        a restart of the world, not a swap
  data  the file is only `return {...}`: required again, then its holders are reloaded
worker  the module also runs in the tile workers' VMs (reachable from tileworker.lua)
carry   fields the module keeps on its own table at run time
before, after
        Lua run in GE Lua round the swap; `mod` is the module, `W` is e2r_world
holders modules reloaded after this one, in order (they copied its data or its functions)
note    what a swap does not cover

The first classification is from reading the code (30.11.2026); a module moved here from C to B
needs its own look at what state it holds.
"""

A, B, C, DATA = 'A', 'B', 'C', 'data'


def _m(tier, worker=False, **more):
    return dict(tier=tier, worker=worker, **more)


LAB = 'if W and W.labBind then W.labBind() end'

MODULES = {
    'api': _m(B, carry=['host', 'seen'], note='the hooks tell of the state again after a swap'),
    'biome': _m(A, True),
    'breakaway': _m(B, True, carry=['ready', 'signalsReady'],
                    note='knock.lua copied KINDS at load: a changed kind needs a restart'),
    'bridge_codec': _m(B, True, after='mod.viewSets(4)', note='not while a part is being decoded'),
    'cdae': _m(A, True),
    'cellformat': _m(A, True),
    'demfix': _m(B, True, carry=['found'], note='the generator keeps the table (ROADS.DEMFIX); patches already read stay with the old table'),
    'city3d': _m(A, True),
    'collision': _m(B, True, note="the world's collision object keeps the methods it was made with: only the constants change"),
    'compass': _m(A),
    'coordinates': _m(A),
    'countries': _m(C, note='the catalogue of mounted packs'),
    'detail': _m(C, note='the grass stream is made of its closures'),
    'driven': _m(A, note="the record itself is the world's (S.driven): a swap keeps it"),
    'far': _m(C, note='scene objects of the far view; native.lua copied mapAt, mapUV, liftAt'),
    'farmap': _m(A, True),
    'edits': _m(A, True, note='the generator required it: a swap over its table reaches the workers too'),
    'editstore': _m(A),
    'stylepack': _m(A, True, note='the styles it installed into houses.lua stay until the next landing'),
    'edittool': _m(A, note='the editor window (editor/earthngEdit.lua) requires it each frame'),
    'editui': _m(A, note='the edit window (editor/earthngEdit.lua, editplay.lua) is this table; a swap keeps M.state'),
    'editplay': _m(A, note='the edit tool in the game (Edit this place): its host and undo stack; leave it before a swap (the stack goes)'),
    'fifo': _m(A),
    'flag_lib': _m(DATA, True, holders=['generator']),
    'tour_names_lib': _m(DATA, True, holders=['generator']),
    'type_lib': _m(DATA, True, holders=['generator']),
    'shop_lib': _m(DATA, True, holders=['generator']),
    'sign_lib': _m(DATA, True, holders=['generator']),
    'bits_lib': _m(DATA, True, holders=['generator']),
    'volumes': _m(A, True, holders=['kit', 'generator'], note='which files are there is asked once: a volume added to the planet is seen after a restart'),
    'warmset': _m(A, note='read at a landing: a swap is seen at the next one'),
    'paving_lib': _m(DATA, True, holders=['generator']),
    'fence_lib': _m(DATA, True, holders=['generator']),
    'plant_lib': _m(DATA, True, holders=['generator']),
    'expo': _m(A, True, note='native and the generator keep the module itself: a swap is seen at once'),
    'facade_lib': _m(DATA, True, holders=['kit']),
    'wall_lib': _m(DATA, True, holders=['kit', 'houses', 'generator']),
    'flora': _m(A, True),
    'flow': _m(A),
    'gc': _m(B, before='mod.step(false)', note="the collector's step is the game's until the next landing"),
    'generator': _m(B, True,
                    after='if W then W.brandStyles = mod.BRANDS; W.stockFor = nil end ' + LAB,
                    note='builds in flight are given up first (native.cancelBuilds)'),
    'handoff': _m(A),
    'heapcensus': _m(A),
    'hotswap': _m(A, True),
    'house_lib': _m(DATA, True, holders=['houses', 'generator']),
    'home_deco': _m(DATA, True, holders=['homes', 'generator']),
    'homes': _m(A, True, holders=['generator']),
    'houses': _m(A, True),
    'kit': _m(A, True),
    'housekit': _m(A, True),
    'housekit_lib': _m(DATA, True, holders=['housekit']),
    'blockkit': _m(A, True),
    'frontkit_lib': _m(DATA, True, holders=['blockkit']),
    'kit_cells': _m(DATA, True, holders=['kit', 'houses']),
    'knock': _m(C, True, note='its serial restarts under live debris; breakaway kinds are copied at load'),
    'lab': _m(B, carry=['storage'], after=LAB),
    'live': _m(C, note='the downloaded region lives on the module'),
    'osmrules': _m(A, True, note='live.lua copied its tables at load: a changed rule reaches live after a restart'),
    'location': _m(A),
    'manual': _m(A),
    'manual_editor': _m(A),
    'mapCatalog': _m(A),
    'map_icons': _m(DATA, holders=['pins']),
    'mapmotion': _m(A, holders=['worldmap']),
    'maptheme': _m(B, after='if W and W.options then W.options.restore(nil, true) end',
                   note="the themes chosen are read again from the settings after a swap"),
    'maproads': _m(A),
    'minimap': _m(B, before='mod.restore()', note="the game's minimap functions are wrapped again when the world next draws"),
    'native': _m(C, note='the scheduler and every tile built'),
    'navigation': _m(A),
    'navigator': _m(B, carry=['source'], note='the route in hand is lost'),
    'missions': _m(B, before='mod.stop()', note='a job under way and the offers are dropped; the totals are read again'),
    'missionoffers': _m(A, holders=['missions']),
    'navpanel': _m(B, carry=['mode'], before='mod.restore()',
                   note="the game's minimap app is shown again, then hidden when the world next steps"),

    'options': _m(C, note="the settings' registry and its listeners"),
    'pace': _m(C, note="the world's gate keeps the old metatable"),
    'palette': _m(B, carry=['where', 'BLOCK', 'lawnPaint'], before='mod.restore()',
                  note="the planet's colours are put back first; the palette is chosen again at the next look"),
    'palette_lib': _m(DATA, holders=['palette']),
    'parking': _m(A),
    'pedhit': _m(A),
    'pins': _m(A),
    'planetMap': _m(A),
    'poi': _m(A, True),
    'pin_lib': _m(DATA, True, holders=['generator']),
    'poi_lib': _m(DATA, True, holders=['poi']),
    'poicard': _m(A),
    'origin': _m(A, True, note='signstyle and the generator (ROADS.ORIGIN) keep the module itself: a swap is seen at once'),
    'poiindex': _m(C, note='worldmap.lua attaches the catalogue at load'),
    'predict': _m(A),
    'quality': _m(A),
    'groundcolour': _m(A, True, note='the generator keeps the table (VEG.GROUNDCOLOUR) and world.lua M.groundcolour: a swap '
                                     'over it reaches the workers too; its layers are read again (the cache is a local)'),
    'groundkit': _m(A, True, note='the generator keeps the table (VEG.KIT): a swap over it reaches the workers too'),
    'groundrule': _m(A, True, note='the generator keeps the table (VEG.RULE): a swap over it reaches the workers too'),
    'roadside': _m(A, True, note='the generator keeps the table (ROADS.KIT): a swap over it reaches the workers too'),
    'routing': _m(A),
    's2': _m(B, carry=['enabled']),
    'services': _m(A, note='the card on screen stays the old code until the car moves off'),
    'shapebatch': _m(B, carry=['PRIME_FRAMES']),
    'shore': _m(A, True),
    'site': _m(A, True, note='the generator keeps the table (VEG.SITE): a swap over it reaches the workers too'),
    'signals': _m(C, note='lens meshes and timers of the built tiles'),
    'signstyle': _m(A, True),
    'supporters': _m(DATA, True, holders=['generator']),
    'terrain': _m(A, True, note='the generator keeps the module itself (VEG.terrain): a swap is seen at once'),
    'terrain_lib': _m(DATA, True, holders=['terrain']),
    'tileshapes': _m(A, True),
    'tileworker': _m(C, True, note="runs in the workers' VMs only: the pool again"),
    'translit': _m(B, carry=['rule']),
    'tour': _m(A, True, note='biome, native and the generator keep the module itself: a swap is seen at once'),
    'turf': _m(C, note='GroundCover objects and the hidden terrain block'),
    'universe': _m(B, after=LAB),
    'walkers': _m(A),
    'waterfx': _m(C, note='the water objects it follows live on the module'),
    'winguard': _m(A),
    'workers': _m(C, note="the pool's vehicles and jobs"),
    'world': _m(C, note='the extension itself'),
    'worldmap': _m(B, note='the atlas closes and forgets its view'),
}


def plan(names):
    """The order to reload `names` in: each once, a data file before its holders, a holder after
    what it copies from. Returns (entries for hotswap.reloadAll with before/after, blocked), where
    blocked = {name: note} for the tier C modules among them and their holders."""
    order, seen, blocked = [], set(), {}

    def add(name):
        if name in seen:
            return
        seen.add(name)
        spec = MODULES.get(name)
        if spec is None:
            blocked[name] = 'not in earthng/dev/modules.py'
            return
        if spec['tier'] == C:
            blocked[name] = spec.get('note') or 'holds the running world'
            return
        order.append(name)
        for holder in spec.get('holders', []):
            # (a holder asked for by name earlier moves after what it holds)
            if holder in order:
                order.remove(holder)
            seen.discard(holder)
            add(holder)

    for name in names:
        add(name)
    entries = []
    for name in order:
        spec = MODULES[name]
        entry = {'name': name, 'worker': bool(spec['worker'])}
        if spec['tier'] == DATA:
            entry['data'] = True
        for key in ('carry', 'before', 'after'):
            if spec.get(key):
                entry[key] = spec[key]
        entries.append(entry)
    return entries, blocked
