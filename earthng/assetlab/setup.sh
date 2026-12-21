#!/bin/bash
# Makes a fresh rented machine ready and starts the workers on the pilot: the libraries, the model
# on the disk, the job list, a queue of four pictures a class. Its log is setup.log.
#   setsid nohup bash setup.sh > setup.log 2>&1 < /dev/null &
# After a look at the pilot: cp jobs.jsonl queue.jsonl (the workers read the queue again by themselves).
set -e
cd "$(dirname "$0")"
export HF_HOME=/workspace/hf
pip install -q --root-user-action=ignore diffusers transformers accelerate sentencepiece protobuf
hf download Tongyi-MAI/Z-Image-Turbo > download.log 2>&1
python3 spec.py > jobs.jsonl
python3 - <<'EOF'
import json
jobs = [json.loads(line) for line in open('jobs.jsonl', encoding='utf8')]
first = [j for j in jobs if j['k'] == 0]
out = []
for name in dict.fromkeys(j['class'] for j in first):
    mine = [j for j in first if j['class'] == name]
    out += mine[::max(1, len(mine) // 4)][:4]
open('queue.jsonl', 'w', encoding='utf8').write(''.join(json.dumps(j, ensure_ascii=False) + '\n' for j in out))
print(len(out), 'pilot jobs')
EOF
bash run.sh queue.jsonl /workspace/lib
echo SETUP_DONE
