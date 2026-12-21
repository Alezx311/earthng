"""Qwen3-VL-4B reads street photos of the area: each building's kind, height, wall family and
colours with a box round its facade, and the fences, trees and ground the camera sees.

Runs on the build server in /dev/shm/ai-probe (llama/ and the .gguf files there, photos in
photos/). Writes photos-vlm.json as it goes. Boxes are Qwen's 0..1000 image coordinates.

    python3 vlm_photos.py
"""
import base64
import glob
import json
import os
import signal
import subprocess
import time
import urllib.request

B = glob.glob('/dev/shm/ai-probe/llama/*/')[0]
COLOURS = ['white', 'light_grey', 'grey', 'dark_grey', 'beige', 'cream', 'yellow', 'orange', 'peach', 'pink', 'red',
           'brown', 'green', 'light_blue', 'blue', 'black']
BUILDING = {'type': 'object', 'properties': {
    'kind': {'type': 'string', 'enum': ['apartment_tower', 'apartment_block', 'house', 'school_or_kindergarten', 'shop_or_office',
                                        'garage', 'kiosk_or_booth', 'industrial', 'church']},
    'floors': {'type': 'integer'},
    'wall': {'type': 'string', 'enum': ['concrete_panels', 'panels_with_loggias', 'brick', 'silicate_brick', 'render', 'tiles',
                                        'glass', 'metal_sheet', 'wood']},
    'wall_colour': {'type': 'string', 'enum': COLOURS},
    'accent_colour': {'type': 'string', 'enum': COLOURS + ['none']},
    'balconies': {'type': 'string', 'enum': ['none', 'loggia_rows', 'glazed_mixed', 'open']},
    'windows': {'type': 'string', 'enum': ['white_pvc', 'old_wood', 'mixed', 'dark_glass']},
    'box': {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 4, 'maxItems': 4}},
    'required': ['kind', 'floors', 'wall', 'wall_colour', 'accent_colour', 'balconies', 'windows', 'box']}
SCHEMA = {'type': 'object', 'properties': {
    'buildings': {'type': 'array', 'items': BUILDING, 'maxItems': 3},
    'fences': {'type': 'array', 'maxItems': 3, 'items': {'type': 'string', 'enum': [
        'green_wire_mesh', 'metal_bars', 'decorative_metal', 'concrete_slabs', 'corrugated_sheet', 'brick_pillars', 'wood_planks', 'chain_link_grey']}},
    'trees': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'enum': [
        'poplar', 'willow', 'birch', 'chestnut', 'linden', 'maple', 'pine', 'spruce', 'acacia', 'fruit_tree', 'other_broadleaf']}},
    'ground': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'enum': [
        'fresh_asphalt', 'worn_asphalt', 'patched_asphalt', 'concrete_slabs', 'paving_tiles', 'lawn', 'worn_grass_and_dirt', 'bare_soil', 'gravel']}},
    'kerb': {'type': 'string', 'enum': ['high_concrete', 'low', 'none']}},
    'required': ['buildings', 'fences', 'trees', 'ground', 'kerb']}
PROMPT = ('Street photo from the Borshchahivka district of Kyiv, Ukraine. Describe what a driver sees, for a 3D model of the street. '
          'For up to three prominent buildings: kind, floors above ground, wall (concrete_panels = large precast panels; '
          'panels_with_loggias = a panel block whose facade is rows of loggias; brick; silicate_brick = white sand-lime brick; render = '
          'painted plaster; tiles; glass; metal_sheet; wood), the main wall colour, the accent colour (balcony fronts, stripes, trim) '
          'or none, balconies, windows, and box = [x0, y0, x1, y1] of its facade in 0..1000 image coordinates. Then the fences, the tree '
          'species, the ground surfaces and the kerb seen. JSON only.')
STOP = []
signal.signal(signal.SIGTERM, lambda *a: STOP.append(1))


def main():
    srv = subprocess.Popen([B + 'llama-server', '-m', 'Qwen3VL-4B-Instruct-Q4_K_M.gguf', '--mmproj', 'mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf',
                            '-t', '8', '-c', '8192', '-np', '1', '--host', '127.0.0.1', '--port', '18080', '--no-webui',
                            '--reasoning', 'off', '--image-max-tokens', '768'],
                           stdout=open('photos-srv.log', 'w'), stderr=subprocess.STDOUT, env=dict(os.environ, LD_LIBRARY_PATH=B))
    rows = json.load(open('photos-vlm.json')) if os.path.exists('photos-vlm.json') else {}
    try:
        while True:
            try:
                urllib.request.urlopen('http://127.0.0.1:18080/health', timeout=2)
                break
            except Exception:
                time.sleep(1)
        for f in sorted(glob.glob('photos/p*.jpg')):
            key = os.path.basename(f)[:-4]
            if key in rows or STOP:
                continue
            b64 = base64.b64encode(open(f, 'rb').read()).decode()
            body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                              {'type': 'text', 'text': PROMPT}]}],
                    'temperature': 0, 'max_tokens': 700,
                    'response_format': {'type': 'json_schema', 'json_schema': {'name': 'street', 'schema': SCHEMA}}}
            t = time.time()
            r = json.load(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18080/v1/chat/completions', json.dumps(body).encode(),
                                                                        {'Content-Type': 'application/json'}), timeout=1800))
            try:
                a = json.loads(r['choices'][0]['message']['content'])
            except Exception:
                a = {'raw': r['choices'][0]['message']['content'][:400]}
            rows[key] = {'s': round(time.time() - t, 1), 'a': a}
            json.dump(rows, open('photos-vlm.json', 'w'), indent=1)
    finally:
        srv.terminate()
        srv.wait()
    print('ALLDONE', len(rows))


if __name__ == '__main__':
    main()
