"""Qwen3-VL-4B (llama.cpp server, CPU, 8 threads) labels roofs from orthophoto crops.

Runs on the build server in /dev/shm/ai-probe (llama/ and the two .gguf files beside this
script, crops in vlm_in/). Writes roofs-vlm.json as it goes; one answer per crop:
building (a roof inside the magenta outline), kind, shape, material, colour, storeys guess.

    python3 vlm_roofs.py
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
SCHEMA = {'type': 'object', 'properties': {
    'building': {'type': 'boolean'},
    'kind': {'type': 'string', 'enum': ['house', 'garage', 'shed', 'apartments', 'shop', 'school', 'industrial', 'greenhouse', 'kiosk', 'church', 'other']},
    'shape': {'type': 'string', 'enum': ['flat', 'gabled', 'hipped', 'pyramidal', 'skillion', 'half-hipped', 'dome', 'complex']},
    'material': {'type': 'string', 'enum': ['metal_tile', 'corrugated_metal', 'asbestos_slate', 'clay_tile', 'bitumen_shingle', 'roofing_felt', 'concrete', 'glass', 'gravel']},
    'colour': {'type': 'string', 'enum': ['red', 'brown', 'green', 'grey', 'dark_grey', 'blue', 'white', 'black', 'silver', 'beige']}},
    'required': ['building', 'kind', 'shape', 'material', 'colour']}
PROMPT = ('Aerial orthophoto, about 19 cm per pixel, early spring in Kyiv, Ukraine. The magenta line outlines one building '
          '(it may be offset by a metre or two). Is there a building roof inside the outline (false if bare ground, trees, '
          'cars or a car park)? What kind of building is it, what is the roof shape (flat; gabled = two slopes and a ridge; '
          'hipped = four slopes; pyramidal = four slopes to a point; skillion = one slope; half-hipped; dome; complex), '
          'the roof covering (metal_tile = profiled metal imitating tiles, corrugated_metal, asbestos_slate = grey '
          'wavy cement sheets, clay_tile, bitumen_shingle, roofing_felt = flat dark membrane, concrete, glass, gravel) and its colour? JSON only.')
STOP = []
signal.signal(signal.SIGTERM, lambda *a: STOP.append(1))


def main():
    srv = subprocess.Popen([B + 'llama-server', '-m', 'Qwen3VL-4B-Instruct-Q4_K_M.gguf', '--mmproj', 'mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf',
                            '-t', '8', '-c', '8192', '-np', '1', '--host', '127.0.0.1', '--port', '18080', '--no-webui',
                            '--reasoning', 'off', '--image-max-tokens', '512'],
                           stdout=open('roofs-srv.log', 'w'), stderr=subprocess.STDOUT, env=dict(os.environ, LD_LIBRARY_PATH=B))
    rows = json.load(open('roofs-vlm.json')) if os.path.exists('roofs-vlm.json') else {}
    try:
        while True:
            try:
                urllib.request.urlopen('http://127.0.0.1:18080/health', timeout=2)
                break
            except Exception:
                time.sleep(1)
        for f in sorted(glob.glob('vlm_in/*.jpg')):
            key = os.path.basename(f)[:-4]
            if key in rows:
                continue
            if STOP:
                break
            b64 = base64.b64encode(open(f, 'rb').read()).decode()
            body = {'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
                                                              {'type': 'text', 'text': PROMPT}]}],
                    'temperature': 0, 'max_tokens': 120,
                    'response_format': {'type': 'json_schema', 'json_schema': {'name': 'roof', 'schema': SCHEMA}}}
            t = time.time()
            r = json.load(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18080/v1/chat/completions', json.dumps(body).encode(),
                                                                        {'Content-Type': 'application/json'}), timeout=1800))
            try:
                a = json.loads(r['choices'][0]['message']['content'])
            except Exception:
                a = {'raw': r['choices'][0]['message']['content'][:200]}
            rows[key] = {'s': round(time.time() - t, 1), 'a': a}
            json.dump(rows, open('roofs-vlm.json', 'w'), indent=1)
    finally:
        srv.terminate()
        srv.wait()
    print('ALLDONE', len(rows))


if __name__ == '__main__':
    main()
