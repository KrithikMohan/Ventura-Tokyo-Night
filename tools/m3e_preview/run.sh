#!/usr/bin/env bash
# Reproducible isolated headless GNOME Shell 51.2 preview & cycle harness.
# Reuses references/m3e-gnome-extensions/tests/bench/nested.sh directly.
# Usage: bash tools/m3e_preview/run.sh [--mode stock|css-only|css-status|full|cycle] [--out DIR]
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
MODE="full"
OUT=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --mode) MODE="${2:?}"; shift 2 ;;
        --out) OUT="${2:?}"; shift 2 ;;
        *) echo "Usage: $0 [--mode stock|css-only|css-status|full|cycle] [--out DIR]" >&2; exit 2 ;;
    esac
done

case "$MODE" in
    stock|css-only|css-status|full|cycle) ;;
    *) echo "Invalid --mode: $MODE" >&2; exit 2 ;;
esac

NESTED="$REPO/references/m3e-gnome-extensions/tests/bench/nested.sh"
SHOTS_SRC="$REPO/references/m3e-gnome/dev/screenshots/m3e-shots@maximeallanic.github.io"
BENCH_SRC="$REPO/references/m3e-gnome-extensions/tests/bench/bench-extension/m3e-bench@maximeallanic.github.io"
if [[ ! -f "$NESTED" || ! -d "$SHOTS_SRC" || ! -d "$BENCH_SRC" ]]; then
    echo "Missing references/m3e-gnome or references/m3e-gnome-extensions checkout." >&2
    exit 1
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
OUT="${OUT:-$REPO/diagnostics/m3e-preview-$MODE}"
mkdir -p "$OUT"

# Stage shot driver (never modifies references/).
cp -r "$SHOTS_SRC" "$WORK/ext-shots"
cp "$BENCH_SRC/logind-guard.js" "$BENCH_SRC/tools.js" "$WORK/ext-shots/"

STAGE="$WORK/stage"
mkdir -p "$STAGE/overlay/config/m3e-gnome"
if [[ "$MODE" == "stock" ]]; then
    echo 1 > "$STAGE/stock"
else
    python3 "$REPO/main.py" generate --target gnome-shell >/dev/null
    cp "$REPO/generated/gnome-shell/gnome-shell.css" "$STAGE/gnome-shell.css"
fi

EXT_ARGS=()
if [[ "$MODE" == "css-status" || "$MODE" == "full" || "$MODE" == "cycle" ]]; then
    python3 "$REPO/main.py" generate --target m3e-status-bar >/dev/null
    EXT_ARGS+=(--enable-ext "$REPO/generated/m3e-status-bar")
fi
if [[ "$MODE" == "full" || "$MODE" == "cycle" ]]; then
    python3 "$REPO/main.py" generate --target m3e-motion --target m3e-extensions >/dev/null || {
        python3 "$REPO/main.py" generate --target m3e-motion >/dev/null
        python3 "$REPO/main.py" generate --target m3e-extensions >/dev/null
    }
    cp "$REPO/generated/m3e-extensions/m3e-extensions.css" "$STAGE/overlay/config/m3e-gnome/m3e-extensions.css"
    EXT_ARGS+=(--enable-ext "$REPO/generated/m3e-motion")
    EXT_ARGS+=(--enable-ext "$REPO/generated/m3e-extensions")
fi

cat > "$WORK/settings.keyfile" <<KF
[org/gnome/desktop/interface]
color-scheme='prefer-dark'
font-name='Roboto 10'
enable-animations=true
KF

SCENARIO="measure"
[[ "$MODE" == "cycle" ]] && SCENARIO="cycle"

env M3E_SHOTS_STAGE="$STAGE" M3E_SHOTS_SCRIPTS="$HERE" \
    bash "$NESTED" --scenarios "$SCENARIO" --out "$OUT" --locale en_US.UTF-8 \
    --extension "$WORK/ext-shots" "${EXT_ARGS[@]}" --dconf-keyfile "$WORK/settings.keyfile"
echo "Preview output: $OUT"
