"""Native in-game smoke/benchmark in a disposable BeamNG profile.

python earthng/test_world.py --out out/nyc --lat 40.758 --lon -73.9855 --mod out/native-packs/earthng_new-york.zip
The user's normal profile is never changed. Requires requirements-dev.txt and BeamNG.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
# --lang: EarthNG's language -> the game's own (settings.json userLanguage)
# (the game has no Ukrainian translation: its own UI stays English either way)
GAME_LANG = {'en': 'en-US', 'uk': 'en-US'}
sys.path.insert(0, str(HERE))
from game_bench import game_exe, log_metrics, memory
import build_mod  # noqa: E402


def geo_point(point):
    """'lat,lon,agl' or [lat, lon, agl] -> [lat, lon, z]: z in the game's frame (DEM height + the world's lift).
    A height ending in 'a' is metres above sea level instead (a photo's camera altitude)."""
    import fast_dem
    from fast_sources import LIFT
    lat, lon, h = (point.split(',') if isinstance(point, str) else point)
    lat, lon = float(lat), float(lon)
    if isinstance(h, str) and h.endswith('a'):
        return [lat, lon, round(float(h[:-1]) + LIFT, 2)]
    ground = fast_dem.height(lat, lon, HERE.parent / 'out' / 'world' / 'cache')
    return [lat, lon, round(ground + float(h) + LIFT, 2)]


def above_ground(point):
    """The height over the game's surface a view corrects to, or None for a sea-level altitude."""
    h = point.split(',')[2]
    return None if h.endswith('a') else float(h)


class Recorder:
    """The game's own window to an H.264 file while its e2r-rec.json says 'start' (Windows
    Graphics Capture + NVENC, so the game keeps the CPU). The window, not the monitor: a desktop
    capture recorded whatever was on top of a game the player had covered."""

    def __init__(self, out, fps):
        self.out, self.fps, self.state, self.proc, self.clips = out, fps, None, None, []

    def poll(self, marker):
        try:
            rec = json.loads(marker.read_text(encoding='utf8')) if marker.exists() else {}
        except (OSError, ValueError):
            return
        state = rec.get('rec')
        if state == self.state:
            return
        self.state = state
        if state == 'start' and self.proc is None:
            clip = self.out / f"{rec.get('clip') or 'clip'}-{len(self.clips) + 1:02d}.mp4"
            self.clips.append(clip.name)
            self.proc = subprocess.Popen(
                [shutil.which('ffmpeg') or 'ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                 '-i', f'gfxcapture=window_exe=BeamNG.drive.x64.exe:window_title=^BeamNG:max_framerate={self.fps}:capture_cursor=0',
                 '-c:v', 'h264_nvenc', '-preset', 'p5', '-rc', 'vbr', '-cq', '18', '-b:v', '0', str(clip)],
                stdin=subprocess.PIPE)
        elif state == 'stop':
            self.stop()

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.communicate(b'q', timeout=30)
            except (subprocess.TimeoutExpired, OSError):
                self.proc.kill()
            self.proc = None


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--lat', type=float, help='landing point; with --replay the route start by default')
    p.add_argument('--lon', type=float)
    p.add_argument('--timeout', type=int, default=420)
    p.add_argument('--route', type=Path, help='route.json (earthng/route.py) for the autopilot')
    p.add_argument('--speed', type=float, default=13.0, help='autopilot cruise speed, m/s')
    p.add_argument('--drive-seconds', type=float, default=8)
    p.add_argument('--packs', action='store_true', help='after the drive: an overview shot in every texture pack')
    p.add_argument('--gallery', action='store_true', help='after the drive: fixed views round the car (e2r-g*.png)')
    p.add_argument('--pack', help='texture pack to land and drive in (default real)')
    p.add_argument('--pack-gallery', help='comma list of packs: the gallery once in each (implies --gallery)')
    p.add_argument('--gallery-wait', type=float, default=1, help='seconds before the gallery (far tiles keep loading)')
    p.add_argument('--view', action='append', default=[], help='extra gallery view name:x,y,z:tx,ty,tz (world metres)')
    p.add_argument('--geo-view', action='append', default=[], metavar='NAME:LAT,LON,AGL:LAT,LON,AGL[:FOV]',
                   help='extra gallery view by coordinates, heights in metres above the ground (or 123a: above sea level), optional FOV')
    p.add_argument('--only-views', action='store_true', help='the gallery is only --view/--geo-view, not the views round the car')
    p.add_argument('--view-settle', type=float, help='each view waits until loading stops, at most this many seconds')
    p.add_argument('--tod', type=float, help="time of day after landing (the game's 0..1, 0 noon, 0.25 dusk)")
    p.add_argument('--clean', action='store_true', help='no EarthNG window on screen (recorded video)')
    p.add_argument('--fog', type=float, help='fog density after landing (the level: 0.00015)')
    p.add_argument('--cook-flora', action='store_true',
                   help="load every shape of the flora pack at the landing (earthng/flora_cook.py harvests what the game cooks)")
    p.add_argument('--gen-budget', type=float, help='ms a frame for generation and spawning (stills; the game uses 4)')
    p.add_argument('--lights', type=int, help='street lights of night packs (stills; the game uses 24 within 400 m)')
    p.add_argument('--flight', type=Path, help='camera flight after the drive: {"speed", "keys": [{"cam": [lat, lon, agl], "at": [...]}]}')
    p.add_argument('--record', action='store_true', help='record the flight (and the drive with --record-drive) to MP4 in --out')
    p.add_argument('--record-drive', action='store_true', help='with --record: the drive is a clip too')
    p.add_argument('--record-fps', type=int, default=60)
    p.add_argument('--resolution', default='1280x720', help='game window, WxH')
    p.add_argument('--graphics', default='Normal', help="the game's preset: Lowest, Low, Normal, High, Ultra")
    p.add_argument('--renderer', choices=('D3D12', 'Vulkan'),
                   help="the game's renderer ($pref::Video::displayDevice in settings/game-settings.json); a new "
                        "profile starts on D3D12, a player's may be on Vulkan")
    p.add_argument('--display', default='Window', choices=('Window', 'Borderless', 'Fullscreen'))
    p.add_argument('--manual', action='store_true', help='land, then hand the car to the player; runs until the game is closed')
    p.add_argument('--probe', action='store_true', help='add the e2rprobe mod (earthng/probe.py runs Lua in the game)')
    p.add_argument('--dev', action='store_true',
                   help="the developer's loop (earthng/dev/dev.py): --out is a profile that stays, the repository's "
                        'mod/lua and mod/ui go in as an unpacked mod over the planet, with --manual and --probe')
    p.add_argument('--mcp', action='store_true', help="the game's own MCP server (-enablemcp, http://127.0.0.1:29292/mcp)")
    p.add_argument('--game-arg', action='append', default=[], metavar='ARG',
                   help="another argument of the game's exe, as --game-arg=-noui (may repeat)")
    p.add_argument('--sound', action='store_true', help='keep the master volume (manual play; tests run muted)')
    p.add_argument('--seed-editor-objects', type=Path,
                   help='copy a saved EarthNG editor-object file into this new test profile before landing')
    p.add_argument('--min-distance', type=float, default=20, help='physics test fails below this, m')
    p.add_argument('--native', action='store_true', default=True, help='native mode (default; retained for existing commands)')
    p.add_argument('--planet', type=Path, help='test an existing planet ZIP (for repeatable before/after runs)')
    p.add_argument('--quality', type=int, choices=range(101), metavar='0..100', help='native world quality preset')
    p.add_argument('--near-m', type=int, help='near world reach in m over the preset (400..4000)')
    p.add_argument('--far-m', type=int, help='far world reach in m over the preset (800..8000)')
    p.add_argument('--mode', choices=('auto', 'extreme', 'screenshot'),
                   help="the generator's mode (world.lua M.setMode; the game's own default is auto)")
    p.add_argument('--prop-spacing', type=float, help='street props every this many metres of sidewalk (0: none)')
    p.add_argument('--quality-cycle', action='store_true', help='after driving, verify Potato/OASIS changes keep the road')
    p.add_argument('--picker-only', action='store_true', help='verify native picker without landing')
    p.add_argument('--expected-countries', type=int, default=0, help='country count for --picker-only')
    p.add_argument('--picker-zoom', type=int, help='--picker-only: centre the map on --lat/--lon at this zoom')
    p.add_argument('--picker-hold', type=float, default=4, help='--picker-only: seconds the picker stays open')
    p.add_argument('--replay', action='store_true', help='camera/pose replay at constant speed; not a physics test')
    p.add_argument('--replay-eye', type=float, help="with --replay: the camera this many m over the ground, a driver's view")
    p.add_argument('--no-pace', action='store_true', help='no frame gate while driving (pace.lua; A/B)')
    p.add_argument('--pace-quiet', type=int, help='calm frames between two scene-changing frames (pace.lua QUIET; A/B)')
    p.add_argument('--burst-ms', type=float, help="with --pace-quiet: the spawn queue's ms in an open frame (A/B)")
    p.add_argument('--traffic', type=int, help="after landing: the game's AI traffic, this many cars")
    p.add_argument('--parked', type=int, help='parked cars of the game (parking.lua: 0, 8, 16; default: what the quality sets)')
    p.add_argument('--flow', type=int, help='after landing: this many flow cars without physics (flow.lua)')
    p.add_argument('--flow-real', type=int, help='of them round the player this many real cars (handoff.lua, default 8)')
    p.add_argument('--sample', action='store_true', help="the landing's Lua by function, sampled every 5 ms (result.samples)")
    p.add_argument('--sample-drive', action='store_true', help="the drive's GE Lua by function, sampled every 1 ms (result.driveSamples)")
    p.add_argument('--heap-census', type=int, help='s into the drive: the GE Lua heap by path (result.heapCensus; one long frame)')
    p.add_argument('--udata-census', type=int, help='s into the drive: the userdata that die in the next 60 s, by kind (result.udataCensus)')
    p.add_argument('--late-arrival', action='store_true',
                   help='wait for the whole landing square before leaving the old place (no early arrival; A/B)')
    p.add_argument('--gc-cycle', help='the collector step of the landing changes every 2 s among these (10,1,400,-10,100)')
    p.add_argument('--walkers', type=int, help='after landing: this many pedestrians (walkers.lua)')
    p.add_argument('--pool', type=int, help='tile workers: near tiles are built in this many vehicle VMs (workers.lua; the mod uses 6; 0: none)')
    p.add_argument('--no-far-turn', action='store_true', help="far tiles' shapes through the spawn queue alone, without their own turn (A/B)")
    p.add_argument('--no-bundle', action='store_true', help="one shape file a frame while driving, no bundles (world.lua LIMIT.bundles, A/B)")
    p.add_argument('--no-dynamic', action='store_true', help="tile shapes as static TSStatics, not 'dynamic' (world.lua LIMIT.dynamicShapes, A/B)")
    p.add_argument('--lang', choices=sorted(GAME_LANG), default='en',
                   help="the test profile's language, the game's UI and EarthNG's (English: the user's rule of 30.11.2026)")
    p.add_argument('--turf-warm', action='store_true',
                   help="make the grass's terrain block before the landing (turf.lua M.warm): its textures are built then")
    p.add_argument('--ground-physics', action='store_true',
                   help="with --ground-block: the block is the ground the wheels stand on, the lattice's proxy a net under it")
    p.add_argument('--terrain-detail', action='store_true',
                   help="with --ground-block: the ground's fine relief on the block's squares (terrain.lua, terrainlab)")
    p.add_argument('--ground-block', action='store_true',
                   help="the land on the engine's terrain block (turf.lua M.GROUND, the prototype of 29.11); use with --near-m 250")
    p.add_argument('--no-ground-block', action='store_true',
                   help="the land as lattice meshes, as before 3.12 (the engine's ground is the player's default since then; A/B)")
    p.add_argument('--relief', metavar='STRENGTH,FORMS',
                   help="the relief settings in per cent (world.lua reliefStrength, reliefForms; the default is 200,200)")
    p.add_argument('--no-pool', action='store_true', help='no tile workers: every tile is built on the game thread, as before (A/B)')
    p.add_argument('--no-park', action='store_true', help="a worker builds a tile to its end, its grass at once, as until 24.11 (A/B)")
    p.add_argument('--no-site', action='store_true', help="the real pack's land and woods without the place's description (site.lua, A/B)")
    p.add_argument('--no-demfix', action='store_true', help='no local DEM patch even where one is mounted (demfix.lua, A/B)')
    p.add_argument('--cliff', action='store_true', help="walls of bare rock in the cliff's stone (generator.lua VEG.CLIFF, off by default; A/B)")
    p.add_argument('--ground-form', action='store_true',
                   help="the shared decision of open ground (groundrule.lua: relief, layer, surface); on by default, kept for old scripts")
    p.add_argument('--ground-plants', action='store_true',
                   help="open ground's plants by the same decision (groundrule.lua plantsOf); on by default, kept for old scripts")
    p.add_argument('--no-ground-form', action='store_true', help='the shared decision of open ground off (A/B)')
    p.add_argument('--no-ground-plants', action='store_true', help="open ground's plants as before the decision (A/B)")
    p.add_argument('--ground-brink', action='store_true',
                   help="site.lua's brink: the wall under a plateau's edge (off by default: its cost, options.groundBrink)")
    p.add_argument('--no-ground-brink', action='store_true', help="the land without site.lua's brink (A/B)")
    p.add_argument('--ground-kit', action='store_true',
                   help="the game's own stones, boulders and rock sheets laid over the land (groundkit.lua, off by default; A/B)")
    p.add_argument('--glade', action='store_true', help="a mountain wood's glades as grass (generator.lua VEG.GLADE, off by default; A/B)")
    p.add_argument('--workers', help='JSON of workers.lua fields for an A/B, e.g. \'{"ADAPT": {"on": false}}\'')
    p.add_argument('--collision', help='JSON of collision.lua fields for an A/B, e.g. \'{"KEEP_RING": 2}\'')
    p.add_argument('--slices', help="the workers' ms a frame by need (far ring only, near owed, road due): 2,4,6 in the mod (A/B)")
    p.add_argument('--boost', help="the workers' longer slice before a long step at any speed: the share of the step and "
                   "its cap in ms, 0.7,24 (the mod: by the car's speed, none under 54 km/h; A/B)")
    p.add_argument('--no-boost', action='store_true',
                   help="the workers' slice does not grow the frame before a long step of the game thread (A/B)")
    p.add_argument('--no-shell', action='store_true',
                   help="a building's own meshes collide and proxies are kept one cell round the car, as until 24.11 (A/B)")
    p.add_argument('--no-batches', action='store_true',
                   help='flow cars and walkers as a TSStatic each, not DynamicShapeBatch copies (A/B)')
    p.add_argument('--walk-bodies', type=int, help='physical bodies for walkers about to be hit (pedhit.lua, default 24)')
    p.add_argument('--knock', action='store_true',
                   help='after landing: a car through rows of knockable props (earthng/probe/knock_row.lua) -> knock.json')
    p.add_argument('--traffic-kind', choices=('simple', 'full', 'agent'), default='simple',
                   help="--traffic cars: the game's simple_traffic, its full vehicles, or Agent Traffic's")
    p.add_argument('--rain', type=int, help="after landing: the game's own rain (core_environment numOfDrops)")
    p.add_argument('--mod', action='append', default=[], type=Path, help='another mod ZIP for the test profile (e.g. Agent Traffic)')
    p.add_argument('--stream-cache', type=Path, help='copy an earlier e2r_stream folder in (warm tiles)')
    p.add_argument('--shader-cache', type=Path,
                   help="copy an earlier temp/shaders folder in: a player's game has its shaders compiled, a new profile compiles each at its first draw")
    p.add_argument('--forest-kinds', type=Path, action='append', default=[],
                   help="the Forest kinds and shape materials a player's profile has met (world.lua forestWarm, "
                        "matWarmShape): an e2r_world/forest_kinds.json, or an earlier run's report.json (its metKinds "
                        "and metMats); repeatable, merged")
    p.add_argument('--hop', action='append', default=[], metavar='LAT,LON[,STAGE]',
                   help='after landing, teleport here (from driving, or STAGE spawning/warmup mid-descent); repeatable')
    a = p.parse_args()
    native_route = a.route and 'geo' in json.loads(a.route.read_text(encoding='utf8'))
    if a.route and not native_route:
        p.error('--route requires a native route with geo coordinates')
    if native_route and a.lat is None:
        a.lat, a.lon = json.loads(a.route.read_text(encoding='utf8'))['geo'][0]
    if a.picker_only:
        a.lat, a.lon = a.lat or 0, a.lon or 0
    if a.lat is None or a.lon is None:
        p.error('--lat and --lon are required')
    out = a.out.resolve()
    if a.knock:
        a.probe = True   # the row test runs through the probe
    if a.dev:
        a.manual = a.probe = True
    if out.exists() and not a.dev:
        raise SystemExit(f'{out} exists')
    user = out / 'user'
    profile = user / 'current'
    (profile / 'mods').mkdir(parents=True, exist_ok=a.dev)
    planet, installed = a.planet or build_mod.build(out / 'mod'), profile / 'mods' / build_mod.ZIP
    # (a profile that stays keeps its planet while it is the same file: half a gigabyte a start)
    same = installed.exists() and (installed.stat().st_size, installed.stat().st_mtime_ns) == (
        Path(planet).stat().st_size, Path(planet).stat().st_mtime_ns)
    if not same:
        build_mod.install(planet, installed)
    if a.probe:
        # the development probe (earthng/probe.py): Lua commands into the running game
        shutil.copytree(HERE / 'probe', profile / 'mods' / 'unpacked' / 'e2rprobe', dirs_exist_ok=a.dev)
    if a.dev:
        # the repository's Lua and UI over the planet's, and the developer's extension (mirror.py)
        sys.path.insert(0, str(HERE / 'dev'))
        import mirror
        mirror.sync(user)
        # what the start before this one left: its result reads as a landing, its commands would run
        for stale in ('e2r-world-result.json', 'e2r_probe/cmd.txt', 'e2r_probe/out.txt'):
            (profile / stale).unlink(missing_ok=True)
    for extra in a.mod:
        placed = profile / 'mods' / extra.name
        if a.dev and placed.exists():
            # the session's pack stays while it is the same file; a pack built again since takes
            # its place (1.12: a rebuilt proving ground was not seen in the game, the session kept
            # the one it had started with)
            was, now = placed.stat(), extra.stat()
            if (was.st_size, was.st_mtime_ns) == (now.st_size, now.st_mtime_ns):
                continue
            placed.unlink()
        try:
            # big country packs: a hard link on the same drive, not gigabytes of copies
            os.link(extra, profile / 'mods' / extra.name)
        except OSError:
            shutil.copy2(extra, profile / 'mods' / extra.name)
    (profile / 'settings').mkdir(exist_ok=a.dev)
    # A second isolated test run can replay the first run's saved objects.  The
    # game's first-start cleanup may remove unknown settings, so restore a
    # missing seed until landing, just like e2r-world-test.json below.
    seed_path = profile / 'settings' / 'earthng-editor-objects.json'
    seed_text = a.seed_editor_objects.read_text(encoding='utf8') if a.seed_editor_objects else None
    if seed_text is not None:
        json.loads(seed_text)  # reject a malformed fixture before launching the game

    def ensure_editor_seed():
        if seed_text is not None and not seed_path.exists():
            seed_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = seed_path.with_suffix('.json.seed-tmp')
            tmp.write_text(seed_text, encoding='utf8')
            tmp.replace(seed_path)

    ensure_editor_seed()
    width, height = (int(v) for v in a.resolution.lower().split('x'))
    # (a profile that stays keeps the game's settings as they were left)
    fresh_settings = not (a.dev and (profile / 'settings/settings.json').exists())
    game_settings = {
        'GraphicDisplayResolutions': f'{width} {height}', 'GraphicDisplayModes': a.display,
        'GraphicFullscreen': a.display == 'Fullscreen', 'GraphicOverallQuality': a.graphics,
        **({} if a.sound else {'AudioMasterVol': 0}), 'fpsLimitBackgroundEnabled': False, 'onlineFeatures': 'disable', 'telemetry': 'disable', 'PostFXMotionBlurEnabled': False,
        # the first-run "Input Changes" page pauses the simulation (fast-game-02 never moved under it)
        'showedInputLayoutPopupV37': True,
        # the game's own UI: a new profile takes the OS language otherwise (ru-RU on this machine)
        'userLanguage': GAME_LANG[a.lang]}
    if fresh_settings:
        (profile / 'settings/settings.json').write_text(json.dumps(game_settings), encoding='utf8')
    else:
        # A game update turns the mods of a profile off (core_modmanager, disableModsAfterUpdate):
        # the session's own mods never loaded and the landing never came (15.12, the first start on
        # 0.41 sat in the main menu for its 600 s). The profile is the test's own: they stay on.
        kept_path = profile / 'settings/settings.json'
        try:
            kept = json.loads(kept_path.read_text(encoding='utf8'))
        except ValueError:
            kept = None
        if isinstance(kept, dict) and kept.get('disableModsAfterUpdate'):
            kept['disableModsAfterUpdate'] = False
            kept_path.write_text(json.dumps(kept), encoding='utf8')
    # EarthNG's UI language, whatever the planet was built with (world.lua loadLang)
    earthng_settings = {}
    if a.dev and (profile / 'settings/earthng.json').exists():
        try:
            earthng_settings = json.loads((profile / 'settings/earthng.json').read_text(encoding='utf8'))
        except ValueError:
            earthng_settings = {}
    earthng_settings['lang'] = a.lang
    # the uneven ground (on by default since 3.12, world.lua LIMIT.reliefMigrate): off or other per cents
    relief = dict(earthng_settings.get('relief') or {}, rev=2)
    if a.no_ground_block:
        relief['block'] = False
    if a.relief:
        relief['strength'], relief['forms'] = (int(v) for v in a.relief.split(','))
    if a.no_ground_block or a.relief:
        earthng_settings['relief'] = relief
    (profile / 'settings/earthng.json').write_text(json.dumps(earthng_settings), encoding='utf8')
    if a.renderer and fresh_settings:
        (profile / 'settings/game-settings.json').write_text(json.dumps({'$pref': {'Video': {'displayDevice': a.renderer}}}),
                                                            encoding='utf8')
    test = {'lat': a.lat, 'lon': a.lon, 'driveSeconds': a.drive_seconds, 'skipMap': True, 'minDistance': a.min_distance}
    if a.quality is not None:
        test['quality'] = a.quality
    if a.near_m:
        test['nearM'] = a.near_m
    if a.far_m:
        test['farM'] = a.far_m
    if a.mode:
        test['mode'] = a.mode
    if a.prop_spacing is not None:
        test['propSpacing'] = a.prop_spacing
    if a.quality_cycle:
        test['qualityCycle'] = [0, 100]
    if a.picker_only:
        test.update(pickerOnly=True, expectedCountries=a.expected_countries, pickerHold=a.picker_hold)
        if a.picker_zoom:
            test['pickerZoom'] = a.picker_zoom
    if a.hop:
        hops = []
        for h in a.hop:
            parts = h.split(',')
            hops.append([float(parts[0]), float(parts[1])] + ([parts[2]] if len(parts) > 2 else []))
        test['hops'] = hops
    if a.route:
        shutil.copy2(a.route, profile / 'e2r-route.json')
        test.update(route='/e2r-route.json', speed=a.speed)
    if a.replay:
        if not native_route:
            p.error('--replay requires a native geo route')
        test['replay'] = True
        if a.replay_eye:
            test['replayEye'] = a.replay_eye
    if a.packs:
        test['packs'] = True
    if a.pack:
        test['pack'] = a.pack
    if a.pack_gallery or a.geo_view:
        a.gallery = True
    if a.pack_gallery:
        test['packGallery'] = [s for s in a.pack_gallery.split(',') if s]
    if a.gallery:
        test['gallery'] = True
        test['galleryWait'] = a.gallery_wait
        test['views'] = [{'name': v.split(':')[0], 'cam': [float(c) for c in v.split(':')[1].split(',')],
                          'at': [float(c) for c in v.split(':')[2].split(',')]} for v in a.view]
        for v in a.geo_view:
            # the DEM height places the camera while the place loads; the game corrects it to
            # its own surface (camAgl/atAgl) before the shot
            # name:cam:target[:fov] - fov in degrees (the game's camera), to match a photo's lens
            name, cam, look, *fov = v.split(':')
            view = {'name': name, 'camGeo': geo_point(cam), 'atGeo': geo_point(look),
                    'camAgl': above_ground(cam), 'atAgl': above_ground(look)}
            if fov:
                view['fov'] = float(fov[0])
            test['views'].append(view)
        if a.only_views:
            test['onlyViews'] = True
        if a.view_settle:
            test['viewSettle'] = a.view_settle
    if a.tod is not None:
        test['tod'] = a.tod
    if a.clean:
        test['clean'] = True
    if a.fog is not None:
        test['fog'] = a.fog
    if a.gen_budget is not None:
        test['genBudget'] = a.gen_budget
    if a.cook_flora:
        test['floraAll'] = True
    if a.no_pace:
        test['pace'] = False
    if a.pace_quiet is not None:
        test['paceQuiet'] = a.pace_quiet
        if a.burst_ms:
            test['burstMs'] = a.burst_ms
    if a.lights is not None:
        test['lights'] = a.lights
    if a.flight:
        plan = json.loads(a.flight.read_text(encoding='utf8'))
        test['flight'] = {'keys': [{'cam': geo_point(k['cam']), 'at': geo_point(k['at'])} for k in plan['keys']],
                          'speed': plan.get('speed', 30), 'settle': plan.get('settle', 90),
                          'warmup': plan.get('warmup', True),
                          'clip': plan.get('clip', a.flight.stem)}
    if a.record_drive:
        test['recordDrive'] = True
    if a.flow is not None:
        test['flow'] = a.flow
    if a.flow_real is not None:
        test['flowReal'] = a.flow_real
    if a.sample:
        test['sample'] = True
    if a.sample_drive:
        test['sampleDrive'] = True
    if a.heap_census:
        test['heapCensus'] = a.heap_census
    if a.udata_census:
        test['udataCensus'] = a.udata_census
    if a.late_arrival:
        test['lateArrival'] = True
    if a.gc_cycle:
        test['gcCycle'] = [int(v) for v in a.gc_cycle.split(',')]
    if a.walkers is not None:
        test['walkers'] = a.walkers
    if a.walk_bodies is not None:
        test['walkBodies'] = a.walk_bodies
    if a.no_batches:
        test['batches'] = False
    if a.no_far_turn:
        test['farTurn'] = False
    if a.no_bundle:
        test['bundle'] = False
    if a.no_dynamic:
        test['dynamic'] = False
    if a.ground_block:
        test['groundBlock'] = True
    if a.ground_physics:
        test['groundBlock'] = test['groundPhysics'] = True
    if a.terrain_detail:
        test['groundBlock'] = test['terrainDetail'] = True
    if a.turf_warm:
        test['turfWarm'] = True
    if a.no_park:
        test['park'] = False
    if a.no_site:
        test['site'] = False
    if a.no_demfix:
        test['demFix'] = False
    if a.cliff:
        test['cliff'] = True
    if a.glade:
        test['glade'] = True
    if a.ground_brink:
        test['groundBrink'] = True
    if a.no_ground_brink:
        test['groundBrink'] = False
    if a.ground_kit:
        test['groundKit'] = True
    if a.ground_form:
        test['groundForm'] = True
    if a.ground_plants:
        test['groundPlants'] = True
    if a.no_ground_form:
        test['groundForm'] = False
    if a.no_ground_plants:
        test['groundPlants'] = False
    if a.no_boost:
        test['boost'] = False
    if a.slices:
        test['slices'] = [float(v) for v in a.slices.split(',')]
    if a.boost:
        test['boostBy'] = [float(v) for v in a.boost.split(',')]
    if a.workers:
        test['workers'] = json.loads(a.workers)
    if a.collision:
        test['collision'] = json.loads(a.collision)
    if a.no_shell:
        test['shell'] = False
    if a.no_pool:
        test['pool'] = 0
    elif a.pool is not None:
        test['pool'] = a.pool
    if a.parked is not None:
        test['parked'] = a.parked
    if a.traffic is not None:
        test['traffic'] = a.traffic
        test['trafficKind'] = a.traffic_kind
    if a.rain is not None:
        test['rain'] = a.rain
    if a.knock:
        # the row test drives its own cars through the probe; the player's car stands
        test['manual'] = True
    if a.manual:
        test['manual'] = True
        a.timeout = 10**9
    if a.stream_cache and not (a.dev and (profile / 'e2r_stream').exists()):
        shutil.copytree(a.stream_cache, profile / 'e2r_stream')
    if a.shader_cache and not (a.dev and (profile / 'temp' / 'shaders').exists()):
        # (a profile that stays has its own shaders from its first start on)
        shutil.copytree(a.shader_cache, profile / 'temp' / 'shaders', dirs_exist_ok=True)
    if a.forest_kinds:
        # (and the tile shapes' materials it has met, mats: world.lua matWarmShape)
        kinds, mats = {}, {}
        for source in a.forest_kinds:
            data = json.loads(source.read_text(encoding='utf8'))
            if 'kinds' in data:
                for name, n in data['kinds'].items():
                    kinds[name] = kinds.get(name, 0) + n
                for name, n in (data.get('mats') or {}).items():
                    mats[name] = mats.get(name, 0) + n
            else:
                game = data.get('game') or data
                for name in game.get('metKinds') or []:
                    kinds[name] = kinds.get(name, 0) + 1
                for name in game.get('metMats') or []:
                    mats[name] = mats.get(name, 0) + 1
        forest_kinds = json.dumps({'kinds': kinds, 'mats': mats})
    else:
        forest_kinds = None

    def write_forest_kinds():
        # (the game's first start in a new profile moves it to a backup like any unknown file: put
        # back until the landing, which reads it when the descent begins)
        path = profile / 'e2r_world' / 'forest_kinds.json'
        if forest_kinds and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(forest_kinds, encoding='utf8')
    if a.native:
        test['skipMap'] = True  # native picker has an offline vector map instead of downloaded textures

    def write_test():
        # world.lua takes the file only while its stamp is fresh (M.testFresh): one left behind in
        # a folder a player starts the game from is then not a request to land and to set quality
        (profile / 'e2r-world-test.json').write_text(json.dumps(dict(test, stamp=int(time.time()))), encoding='utf8')

    write_test()
    write_forest_kinds()
    EXE = game_exe()
    started = time.perf_counter()
    game = subprocess.Popen([str(EXE), '-userpath', str(user), '-level', build_mod.LEVEL, '-nosteam']
                            + (['-enablemcp'] if a.mcp else [])
                            + (['-gfx', 'vk'] if a.renderer == 'Vulkan' else []) + a.game_arg, cwd=str(EXE.parent))
    peak = 0
    recorder = Recorder(out, a.record_fps) if a.record else None
    try:
        test_file = profile / 'e2r-world-test.json'
        res_path = profile / 'e2r-world-result.json'
        finished = None
        knock_at = None
        while game.poll() is None and time.perf_counter() - started < a.timeout:
            # the test ends with the game's shutdown(), which sometimes leaves the game open
            # (native-final-kyiv, native-hops-03): a final status 15 s old ends it from here
            try:
                progress = json.loads(res_path.read_text(encoding='utf8')) if res_path.exists() else {}
            except (OSError, ValueError):
                progress = {}
            status = progress.get('status')
            if status in ('passed', 'failed'):
                finished = finished or time.perf_counter()
                if time.perf_counter() - finished > 15:
                    break
            else:
                finished = None
            # the game's first start in a new profile removes unknown files; keep putting it back
            if not progress.get('landedAt'):
                write_forest_kinds()
            if not test_file.exists() and not res_path.exists():
                write_test()
                if a.route and not (profile / 'e2r-route.json').exists():
                    shutil.copy2(a.route, profile / 'e2r-route.json')
            if not progress.get('landedAt'):
                ensure_editor_seed()
            elif a.knock and knock_at is None:
                knock_at = time.perf_counter() + 12   # far tiles and the flow settle first
            elif a.knock and time.perf_counter() > knock_at:
                import probe
                text = probe.run(user, (HERE / 'probe' / 'knock_row.lua').read_text(encoding='utf8'), timeout=420)
                (out / 'knock.txt').write_text(text, encoding='utf8')
                for png in (profile / 'e2r_probe').glob('knock_*.png'):
                    shutil.copy2(png, out / png.name)
                print(text)
                break
            m = memory(game.pid)
            if m:
                peak = max(peak, m[0])
            if recorder:
                recorder.poll(profile / 'e2r-rec.json')
            time.sleep(0.2 if recorder else 0.5)
        if game.poll() is None:
            game.kill()
    finally:
        if recorder:
            recorder.stop()
        if game.poll() is None:
            game.kill()
        game.wait(timeout=30)
    res_path = profile / 'e2r-world-result.json'
    result = json.loads(res_path.read_text(encoding='utf8')) if res_path.exists() else {'status': 'no_result'}
    for png in sorted((profile / 'screenshots').rglob('e2r-*.png')):
        shutil.copy2(png, out / png.name)
    if (profile / 'beamng.log').exists():
        shutil.copy2(profile / 'beamng.log', out / 'beamng.log')
    report = {'status': result.get('status'), 'exit_code': game.returncode,
              'native': a.native, 'physics_test': not a.replay and not a.picker_only,
              'clips': recorder.clips if recorder else [],
              'total_s': round(time.perf_counter() - started, 1), 'peak_private_mb': round(peak / 2**20),
              'game': result, 'log': log_metrics(out / 'beamng.log')}
    if 'failures' in result:
        functional = [f for f in result['failures'] if f != 'frame_over_100ms']
        report['functional_status'] = 'failed' if functional else 'passed'
        report['performance_status'] = 'failed' if 'frame_over_100ms' in result['failures'] else 'passed'
    (out / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    print(json.dumps({k: v for k, v in report.items() if k != 'game'}, indent=2))
    print('status', report['status'], 'failures', result.get('failures'), 'travelled_m', result.get('travelledM'),
          'drive_frames', result.get('driveFrames'))
    sys.exit(0 if report['status'] == 'passed' else 1)


if __name__ == '__main__':
    main()
