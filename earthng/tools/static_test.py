"""A baked level (static_bake.py) in the real game, alone: no planet, no pack.

    python earthng/tools/static_test.py --zip out/static/kyiv/earthng_static_e2r_kyiv_centre.zip
        --level e2r_kyiv_centre --out out/static/kyiv/game

A new profile gets the level's zip and the development probe (earthng/probe.py), the game starts
on the level, and the probe says what stands there: whether the car rests on the ground, the
frame times, the objects, the materials that did not load. Screenshots go to --out.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import probe  # noqa: E402
from game_bench import game_exe  # noqa: E402

READY = '''
local veh = be and be:getPlayerVehicle(0)
if not veh or not scenetree or not scenetree.MissionGroup then return {ready = false} end
local p = veh:getPosition()
return {ready = true, x = p.x, y = p.y, z = p.z}
'''

LOOK = '''
local veh = be:getPlayerVehicle(0)
local p = veh:getPosition()
local v = veh:getVelocity()
local out = {x = p.x, y = p.y, z = p.z, speed = v:length(), frames = P.frames(600)}
local function count(class)
  local names = scenetree.findClassObjects(class)
  return names and #names or 0
end
out.tsstatic, out.water, out.forest = count('TSStatic'), count('WaterBlock'), count('Forest')
local forest = scenetree.findObject('theForest')
if forest then
  local ok, data = pcall(function() return forest:getData() end)
  if ok and data then
    local okN, items = pcall(function() return data:getItems() end)
    if okN and items then out.forestItems = #items end
  end
end
-- the ground under the car: a ray from above
local hit = be:getSurfaceHeightBelow(vec3(p.x, p.y, p.z + 2))
out.groundBelow = hit
return out
'''

SHOT = '''
local name, dx, dy, dz, tx, ty, tz = %s
local veh = be:getPlayerVehicle(0)
local p = veh:getPosition()
commands.setFreeCamera()
local eye = vec3(p.x + dx, p.y + dy, p.z + dz)
local at = vec3(p.x + tx, p.y + ty, p.z + tz)
local dir = (at - eye):normalized()
core_camera.setPosRot(0, eye.x, eye.y, eye.z, 0, 0, 0, 1)
local q = quatFromDir(dir, vec3(0, 0, 1))
core_camera.setPosRot(0, eye.x, eye.y, eye.z, q.x, q.y, q.z, q.w)
local wait = 0
return P.task(function(dt)
  wait = wait + 1
  if wait == 45 then createScreenshot2({filename = 'screenshots/' .. name, writeJPG = false, superSampling = 1}) end
  if wait > 90 then return name end
end)
'''

DRIVE = '''
local veh = be:getPlayerVehicle(0)
local start = veh:getPosition()
veh:queueLuaCommand('input.event("throttle", 0.6, 1); input.event("parkingbrake", 0, 1)')
local t = 0
return P.task(function(dt)
  t = t + (dt or 0)
  if t > 8 then
    veh:queueLuaCommand('input.event("throttle", 0, 1); input.event("brake", 1, 1)')
    local p = veh:getPosition()
    return {moved = (p - start):length(), z0 = start.z, z1 = p.z}
  end
end)
'''


def parse(text):
    """The probe's Lua-table text as far as this test needs it: numbers and booleans by name."""
    found = {}
    for key, value in re.findall(r'\["(\w+)"\]=(-?[\d.e+-]+|true|false)', text or ''):
        found[key] = value == 'true' if value in ('true', 'false') else float(value)
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--zip', type=Path, required=True)
    parser.add_argument('--level', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=420)
    parser.add_argument('--resolution', default='1280x720')
    parser.add_argument('--graphics', default='Normal')
    parser.add_argument('--keep-open', action='store_true', help='leave the game running after the checks')
    args = parser.parse_args(argv)
    # (absolute: the game starts in its own folder and would make a relative profile there)
    args.out, args.zip = args.out.resolve(), args.zip.resolve()
    if args.out.exists():
        raise SystemExit(f'{args.out} exists')
    user = args.out / 'user'
    profile = user / 'current'
    (profile / 'mods' / 'unpacked').mkdir(parents=True)
    shutil.copy2(args.zip, profile / 'mods' / args.zip.name)
    shutil.copytree(HERE / 'probe', profile / 'mods' / 'unpacked' / 'e2rprobe')
    (profile / 'settings').mkdir()
    width, height = (int(v) for v in args.resolution.lower().split('x'))
    (profile / 'settings' / 'settings.json').write_text(json.dumps({
        'GraphicDisplayResolutions': f'{width} {height}', 'GraphicDisplayModes': 'Window', 'GraphicFullscreen': False,
        'GraphicOverallQuality': args.graphics, 'AudioMasterVol': 0, 'fpsLimitBackgroundEnabled': False,
        'onlineFeatures': 'disable', 'telemetry': 'disable', 'PostFXMotionBlurEnabled': False,
        'showedInputLayoutPopupV37': True, 'userLanguage': 'en-US'}), encoding='utf8')
    exe = game_exe()
    started = time.perf_counter()
    game = subprocess.Popen([str(exe), '-userpath', str(user), '-level', args.level, '-nosteam'], cwd=str(exe.parent))
    report = {'zip': str(args.zip), 'zipMB': round(args.zip.stat().st_size / 1e6, 1)}
    try:
        loaded = None
        while game.poll() is None and time.perf_counter() - started < args.timeout:
            state = parse(probe.run(user, READY, timeout=5))
            if state.get('ready'):
                loaded = time.perf_counter() - started
                break
            time.sleep(1)
        if loaded is None:
            report['error'] = 'the level did not load: no player vehicle'
        else:
            report['loadSeconds'] = round(loaded, 1)
            time.sleep(12)     # the car settles, the first frames' shaders compile
            look = probe.run(user, LOOK, timeout=30)
            report['look'] = parse(look)
            report['lookText'] = look[:1500]
            report['drive'] = parse(probe.run(user, DRIVE, timeout=40))
            for shot in (("'static-street'", 0, -9, 2.2, 0, 30, 1.5), ("'static-above'", -60, -60, 70, 30, 30, 0),
                         ("'static-far'", 0, 0, 220, 300, 300, 0)):
                probe.run(user, SHOT % ', '.join(str(v) for v in shot), timeout=30)
            time.sleep(1)
            report['frames'] = parse(probe.run(user, 'return P.frames(300)', timeout=10))
    finally:
        log = profile / 'beamng.log'
        if log.is_file():
            text = log.read_text(encoding='utf8', errors='replace')
            report['logErrors'] = sum(1 for line in text.splitlines() if '|E|' in line)
            missing = sorted(set(re.findall(r"material '?([\w.-]+)'? (?:not found|could not be found)", text, re.I)))
            report['missingMaterials'] = missing[:60]
            nomat = [line for line in text.splitlines() if 'no material' in line.lower() or 'failed to load' in line.lower()
                     or 'unable to' in line.lower()]
            report['logSamples'] = nomat[:40]
            shutil.copy2(log, args.out / 'beamng.log')
        if not args.keep_open:
            game.terminate()
            try:
                game.wait(20)
            except subprocess.TimeoutExpired:
                game.kill()
        shots = profile / 'screenshots'
        if shots.is_dir():
            for path in shots.glob('static-*'):
                shutil.copy2(path, args.out / path.name)
        (args.out / 'report.json').write_text(json.dumps(report, indent=1), encoding='utf8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('logSamples', 'lookText')}, indent=1))
    return 0 if 'error' not in report else 1


if __name__ == '__main__':
    sys.exit(main())
