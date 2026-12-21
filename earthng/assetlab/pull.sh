#!/bin/bash
# Copies what the rented machine has made and this PC lacks: pictures by name, manifests whole.
#   bash pull.sh "-p 41128 root@84.68.6.50" [/c/js/EarthNG/data/library2d/raw]
# Safe to run again and again; a picture half-written on the machine is taken at the next run
# (only names with a manifest line are asked for).
set -e
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20 $1"
DEST=${2:-/c/js/EarthNG/data/library2d/raw}
mkdir -p "$DEST"
cd "$DEST"
$SSH 'cd /workspace/lib && cat manifest-*.jsonl 2>/dev/null' > manifest.jsonl.new
mv manifest.jsonl.new manifest.jsonl
python - <<'EOF' > want.txt
import json, os
for line in open('manifest.jsonl', encoding='utf8'):
    if line.strip():
        j = json.loads(line)
        path = f"{j['class']}/{j['id']}.png"
        if not os.path.exists(path):
            print(path)
EOF
n=$(wc -l < want.txt)
if [ "$n" -gt 0 ]; then
  tr -d '\r' < want.txt | $SSH 'cd /workspace/lib && tar -cf - -T -' 2> /dev/null | tar -xf -   # Windows Python ends lines with CR LF
fi
echo "pulled $n, have $(find . -name '*.png' | wc -l)"
