"""Qwen3-VL reads what lines a street in each photo: the trees by species (counted), the
surfaces from the carriageway to the verge, the fences, the poles and wires, the kerb.

The first pass (vlm_photos.py) asked for open lists of trees and ground and got repeats
('gravel', 'gravel', 'gravel') and one species for every crown. Here every item is its own
field: a count or a yes/no, a closed choice with 'none' or 'unsure' in it, so the model is not
pushed to fill a list. Two questions a photo, each with its own short prompt.

Runs on the build server in /dev/shm/ai-probe (llama/ and the .gguf files there, photos in
photos/). Writes street-vlm.json as it goes.

    python3 vlm_street.py [model.gguf mmproj.gguf out.json]
"""
import base64
import glob
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

B = glob.glob('/dev/shm/ai-probe/llama/*/')[0]
MODEL, MMPROJ, OUT = (sys.argv[1:4] if len(sys.argv) >= 4 else
                      ('Qwen3VL-4B-Instruct-Q4_K_M.gguf', 'mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf', 'street-vlm.json'))

N = {'type': 'integer', 'minimum': 0, 'maximum': 30}
YES = {'type': 'boolean'}


def one(*names):
    return {'type': 'string', 'enum': list(names)}


SPECIES = ['lombardy_poplar', 'black_poplar', 'birch', 'linden', 'horse_chestnut', 'maple', 'willow', 'ash', 'walnut',
           'fruit_tree', 'pine', 'spruce', 'thuja', 'unsure_broadleaf']
SURFACE = ['asphalt_smooth', 'asphalt_worn_patched', 'concrete_slabs', 'paving_tiles', 'packed_dirt', 'gravel', 'lawn_kept',
           'grass_long_weedy', 'grass_worn_with_dirt', 'bare_soil', 'not_visible']
GREEN = {
    'name': 'green',
    'prompt': ('Street photo from Kyiv, Ukraine. Count the trees and large shrubs you can clearly see, by species. '
               'lombardy_poplar = narrow column-shaped poplar; black_poplar = huge broad poplar with rough dark bark; birch = white '
               'bark; horse_chestnut = large palmate leaves or spiny nuts; fruit_tree = small apricot, cherry, apple; thuja = '
               'small conifer hedge tree. When you cannot tell the species, count it as unsure_broadleaf. Use 0 for species not '
               'seen. Then the season, and the ground surfaces in the strip next to the camera, from the carriageway to the '
               'farthest edge: what the road is, the sidewalk, the verge between them or behind, the yard or open ground. '
               'JSON only.'),
    'schema': {'type': 'object', 'properties': {
        'trees': {'type': 'object', 'properties': {s: N for s in SPECIES}, 'required': SPECIES},
        'shrubs': {'type': 'object', 'properties': {'lilac': N, 'clipped_hedge': N, 'wild_bushes': N},
                   'required': ['lilac', 'clipped_hedge', 'wild_bushes']},
        'season': one('summer_leaves', 'spring_fresh', 'autumn_yellow', 'bare_winter'),
        'road': one(*SURFACE), 'sidewalk': one(*SURFACE), 'verge': one(*SURFACE), 'open_ground': one(*SURFACE)},
        'required': ['trees', 'shrubs', 'season', 'road', 'sidewalk', 'verge', 'open_ground']}}
STREET = {
    'name': 'street',
    'prompt': ('Street photo from Kyiv, Ukraine. Describe the street furniture you can clearly see, for a 3D model of the '
               'street. fence_main is the fence or wall most visible; concrete_slab_wall = grey precast concrete panels with a '
               'pattern; corrugated_sheet = profiled metal sheets; brick_pillars_with_sheet = brick posts with metal infill; '
               'green_mesh = green welded wire mesh; low_metal_bars = knee-high painted metal railing round a lawn. Then '
               'the poles, the lamps, the overhead wires, the kerb and how many cars are parked. Use none when there is none. '
               'JSON only.'),
    'schema': {'type': 'object', 'properties': {
        'fence_main': one('none', 'concrete_slab_wall', 'corrugated_sheet', 'brick_pillars_with_sheet', 'brick_wall', 'green_mesh',
                          'grey_chain_link', 'metal_bars', 'decorative_metal', 'low_metal_bars', 'wood_planks'),
        'fence_colour': one('none', 'grey', 'green', 'blue', 'brown', 'red', 'black', 'white', 'yellow', 'natural_wood'),
        'fence_second': one('none', 'concrete_slab_wall', 'corrugated_sheet', 'brick_pillars_with_sheet', 'brick_wall', 'green_mesh',
                            'grey_chain_link', 'metal_bars', 'decorative_metal', 'low_metal_bars', 'wood_planks'),
        'poles': one('none', 'concrete', 'wooden', 'metal_round', 'metal_multi_arm'),
        'lamp_heads': one('none', 'cobra_on_arm', 'on_wire_over_road', 'park_globe', 'unsure'),
        'trolleybus_wires': YES, 'power_lines_on_poles': YES,
        'kerb': one('none', 'high_concrete', 'low_concrete', 'sunk_broken'),
        'parked_cars': N, 'kiosk_or_booth': YES, 'bench': YES, 'bus_stop': YES, 'garages_row': YES},
        'required': ['fence_main', 'fence_colour', 'fence_second', 'poles', 'lamp_heads', 'trolleybus_wires', 'power_lines_on_poles',
                     'kerb', 'parked_cars', 'kiosk_or_booth', 'bench', 'bus_stop', 'garages_row']}}
STOP = []
signal.signal(signal.SIGTERM, lambda *a: STOP.append(1))


def ask(b64, q):
    body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                      {'type': 'text', 'text': q['prompt']}]}],
            'temperature': 0, 'max_tokens': 600,
            'response_format': {'type': 'json_schema', 'json_schema': {'name': q['name'], 'schema': q['schema']}}}
    r = json.load(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18080/v1/chat/completions', json.dumps(body).encode(),
                                                                {'Content-Type': 'application/json'}), timeout=1800))
    try:
        return json.loads(r['choices'][0]['message']['content'])
    except Exception:
        return {'raw': r['choices'][0]['message']['content'][:400]}


def main():
    srv = subprocess.Popen([B + 'llama-server', '-m', MODEL, '--mmproj', MMPROJ,
                            '-t', '8', '-c', '8192', '-np', '1', '--host', '127.0.0.1', '--port', '18080', '--no-webui',
                            '--reasoning', 'off', '--image-max-tokens', '768'],
                           stdout=open(OUT + '.srv.log', 'w'), stderr=subprocess.STDOUT, env=dict(os.environ, LD_LIBRARY_PATH=B))
    rows = json.load(open(OUT)) if os.path.exists(OUT) else {}
    try:
        while True:
            try:
                urllib.request.urlopen('http://127.0.0.1:18080/health', timeout=2)
                break
            except Exception:
                if srv.poll() is not None:
                    raise SystemExit('server died')
                time.sleep(1)
        for f in sorted(glob.glob('photos/p*.jpg')):
            key = os.path.basename(f)[:-4]
            if key in rows or STOP:
                continue
            b64 = base64.b64encode(open(f, 'rb').read()).decode()
            row, t = {}, time.time()
            for q in (GREEN, STREET):
                row[q['name']] = ask(b64, q)
            row['s'] = round(time.time() - t, 1)
            rows[key] = row
            json.dump(rows, open(OUT, 'w'), indent=1)
    finally:
        srv.terminate()
        srv.wait()
    print('ALLDONE', len(rows))


if __name__ == '__main__':
    main()
