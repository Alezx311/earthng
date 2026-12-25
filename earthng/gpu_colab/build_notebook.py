"""Write EarthNG_GPU_Colab.ipynb from colab_worker.py, so the notebook always carries the same worker.

  python earthng/gpu_colab/build_notebook.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'EarthNG_GPU_Colab.ipynb'


def md(text):
    return {'cell_type': 'markdown', 'metadata': {}, 'source': text.strip('\n').splitlines(keepends=True)}


def code(text, title=None):
    meta = {'cellView': 'form'} if title else {}
    src = (f'#@title {title}\n' if title else '') + text.strip('\n')
    return {'cell_type': 'code', 'execution_count': None, 'metadata': meta, 'outputs': [],
            'source': src.splitlines(keepends=True)}


INTRO = '''
# EarthNG GPU у Colab

Цей ноутбук робить з Colab відеокарту для домашнього ПК. Зв'язок іде через теку **EarthNG GPU** у твоєму Google Drive: ПК кладе туди задачу, Colab її рахує й кладе результат поруч. Ні сервера, ні ключів, ні тунелів.

**Як запустити**
1. Середовище виконання → Змінити тип середовища виконання → **L4 GPU** → Зберегти.
2. Середовище виконання → **Виконати все**.
3. Коли спитає доступ до Google Drive, дозволь.

Поки вкладка відкрита, Colab бере задачі. Закрив вкладку або зупинив останню клітинку, і він зупиняється; незакінчена задача повертається в чергу.
'''

GPU = '''
import subprocess, sys
smi = subprocess.run(['nvidia-smi'], capture_output=True, text=True).stdout
print(smi or 'nvidia-smi не знайдено')
import torch
if not torch.cuda.is_available():
    raise RuntimeError('Немає GPU. Середовище виконання → Змінити тип середовища виконання → L4 GPU, тоді знову «Виконати все».')
p = torch.cuda.get_device_properties(0)
print(f'GPU: {p.name}, {p.total_memory / 2**30:.1f} GB, torch {torch.__version__}, CUDA {torch.version.cuda}')
'''

DRIVE = '''
import os
from google.colab import drive
drive.mount('/content/drive')
ROOT = '/content/drive/MyDrive/EarthNG GPU'
for f in ('inbox', 'running', 'done', 'failed', 'workers', 'cache'):
    os.makedirs(os.path.join(ROOT, f), exist_ok=True)
print('Тека черги:', ROOT)
'''

TEST = '''
import importlib, json, os, sys, time, uuid
sys.path.insert(0, '/content')
import colab_worker; importlib.reload(colab_worker)
jid = f'probe-colab-{time.strftime("%Y%m%d-%H%M%S")}-{uuid.uuid4().hex[:4]}'
os.makedirs(f'{ROOT}/inbox/{jid}')
with open(f'{ROOT}/inbox/{jid}/job.json', 'w') as f:
    json.dump({'id': jid, 'kind': 'probe', 'files': {}, 'priority': 0}, f)
colab_worker.main(ROOT, once=True)
r = json.load(open(f'{ROOT}/done/{jid}/out/result.json'))
print(f"Тест пройдено: {r['info'].get('gpu')}, {r['info'].get('vram_gb')} GB, fp16 {r.get('fp16_tflops')} TFLOPS")
'''

RUN = '''
colab_worker.main(ROOT)
'''


def build():
    worker = (HERE / 'colab_worker.py').read_text(encoding='utf-8')
    cells = [
        md(INTRO),
        code(GPU, '1. Перевірка відеокарти'),
        code(DRIVE, '2. Тека черги в Google Drive'),
        code('%%writefile /content/colab_worker.py\n' + worker),
        code(TEST, '3. Тестова задача'),
        md('**4. Робота.** Ця клітинка працює, доки відкрита вкладка. Зупинити: кнопка ■ біля клітинки.'),
        code(RUN, '4. Брати задачі з ПК'),
    ]
    nb = {'cells': cells, 'nbformat': 4, 'nbformat_minor': 0,
          'metadata': {'accelerator': 'GPU', 'colab': {'provenance': [], 'gpuType': 'L4', 'name': OUT.name},
                       'kernelspec': {'display_name': 'Python 3', 'name': 'python3'},
                       'language_info': {'name': 'python'}}}
    OUT.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    return OUT


if __name__ == '__main__':
    print(build())
