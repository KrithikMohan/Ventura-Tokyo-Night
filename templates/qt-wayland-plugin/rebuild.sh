#!/bin/sh
# Rebuild and reinstall the Ventura Tokyo Night Qt6 Wayland decoration plugin
# after a Qt6 minor/patch upgrade on CachyOS/Arch.
set -eu
# Walk upward from this script's directory to locate the repository root
# (works from templates/qt-wayland-plugin/, generated/qt6-wayland/src/, or any cwd).
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT="$DIR"
while [ ! -f "$ROOT/main.py" ]; do
    PARENT=$(dirname "$ROOT")
    if [ "$PARENT" = "$ROOT" ]; then
        echo "ERROR: Could not locate repository root (main.py) above $DIR." >&2
        exit 1
    fi
    ROOT="$PARENT"
done
cd "$ROOT"

if ! command -v qmake6 >/dev/null 2>&1 || ! command -v make >/dev/null 2>&1; then
    echo "ERROR: qmake6 and make are required to rebuild the Qt6 Wayland plugin." >&2
    exit 1
fi

INST_QT=$(qmake6 -query QT_VERSION)
echo "Installed Qt6 version: $INST_QT"

python3 main.py generate --target qt6-wayland
echo "Built plugin successfully for Qt6 $INST_QT."
echo ""
echo "Preview reinstall: python3 main.py apply --target qt6-wayland --dry-run"
echo "Apply reinstall:   python3 main.py apply --target qt6-wayland"
echo "After applying, log out and back in (or restart Qt6 apps) to load the updated plugin."
