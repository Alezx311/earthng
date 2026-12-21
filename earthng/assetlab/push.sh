#!/bin/bash
# The pictures on this PC that the build server lacks, to the build server:  bash push.sh [host] [source]
# From the PC only: the rented machine never holds a key of the build server.
host=${1:-earthng-build}
src=${2:-/c/js/EarthNG/data/library2d/raw}
dest=/srv/earthng/library2d/raw
cd "$src" || exit 1
ssh -o BatchMode=yes "$host" "mkdir -p $dest && cd $dest && find . -name '*.png' -printf '%P\n'" | tr -d '\r' | sort > ../have-vds.txt || exit 1
find . -name '*.png' -printf '%P\n' | tr -d '\r' | sort > ../have-pc.txt
comm -23 ../have-pc.txt ../have-vds.txt > ../send.txt
n=$(wc -l < ../send.txt)
if [ "$n" -gt 0 ]; then
    tar -cf - -T ../send.txt manifest.jsonl | ssh -o BatchMode=yes "$host" "cd $dest && tar -xf -" || exit 1
fi
echo "pushed $n, the server has $(( $(wc -l < ../have-vds.txt) + n ))"
