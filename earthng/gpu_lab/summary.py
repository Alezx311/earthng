"""The lab's report: wall time, the time the GPU was busy, and each model's results."""
import csv
import json
import sys
from pathlib import Path

run = Path(sys.argv[1])
started = int((run / 'started').read_text()) if (run / 'started').exists() else 0
finished = int((run / 'finished').read_text()) if (run / 'finished').exists() else 0
busy = samples = 0
if (run / 'gpu.csv').exists():
    for row in csv.reader((run / 'gpu.csv').open()):
        try:
            samples += 1
            busy += int(row[1].strip()) > 10
        except (ValueError, IndexError):
            pass
report = {'wall_hours': round((finished - started) / 3600, 3), 'gpu_busy_hours': round(busy * 5 / 3600, 3),
          'gpu_samples': samples, 'stages': json.loads((run / 'stages.json').read_text()) if (run / 'stages.json').exists() else {}}
for name in ('flux', 'trellis', 'hunyuan'):
    p = run / 'results' / f'{name}.json'
    if p.exists():
        report[name] = json.loads(p.read_text())
print(json.dumps(report, indent=1))
