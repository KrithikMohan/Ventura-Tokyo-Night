#!/bin/sh
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$DIR"
qmake6 ventura-tokyo-night.pro
make -j"$(nproc 2>/dev/null || echo 1)"
echo "Built: $DIR/libventura-tokyo-night.so"
