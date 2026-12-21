"""Writes the rented machine's queue anew from spec.py: the jobs not made yet, the classes named first.
The workers read the queue again before every chunk, so the list may change under them:
    python3 requeue.py /workspace/lib queue.jsonl scatter street
A job is a worker's by its place in the list, and a worker knows only what it made itself, so the list
holds no job that is already made: otherwise the other worker would make it again."""
import glob
import json
import os
import sys

import spec

lib, queue, first = sys.argv[1], sys.argv[2], sys.argv[3:]
made = set()
for name in glob.glob(os.path.join(lib, 'manifest-*.jsonl')):
    with open(name, encoding='utf8') as f:
        made.update(json.loads(line)['id'] for line in f if line.strip())
left = [j for j in spec.jobs() if j['id'] not in made]
left.sort(key=lambda j: first.index(j['class']) if j['class'] in first else len(first))     # stable: rounds stay in order
with open(queue + '.new', 'w', encoding='utf8') as f:
    for j in left:
        f.write(json.dumps(j, ensure_ascii=False) + '\n')
os.replace(queue + '.new', queue)
print(len(made), 'made,', len(left), 'left,', sum(1 for j in left if j['class'] in first), 'of them first')
