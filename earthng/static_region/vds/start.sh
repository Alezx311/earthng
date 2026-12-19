#!/usr/bin/env bash
# Started over SSH by .github/workflows/static-region.yml as the user `earthng`, the FAL key on stdin.
# Puts the job in the background (nohup) and returns at once; run.sh writes log.txt and, at the end, exit.
set -euo pipefail
SHA=$1
BASE=/srv/earthng/static
CODE=$BASE/code/$SHA
RUN=$BASE/runs/$SHA
read -r FAL_KEY || true
mkdir -p "$RUN" "$BASE/secrets"
chmod 700 "$BASE/secrets"
umask 077
# the key lives only in this run's environment file, readable by `earthng` alone, removed at the end
printf 'FAL_KEY=%s\n' "$FAL_KEY" > "$BASE/secrets/$SHA.env"
umask 022
rm -f "$RUN/exit"
nohup bash "$CODE/earthng/static_region/vds/run.sh" "$SHA" > "$RUN/log.txt" 2>&1 < /dev/null &
echo "started $SHA in $RUN (pid $!)"
