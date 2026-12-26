#!/bin/sh
# Reproducible local build script for the experimental JetBrains plugin.
# Uses the installed IDE's bundled JBR 25 (no separate JDK or global Gradle install)
# and verifies the pinned Gradle 9.1.0 distribution against its SHA-256 checksum
# from gradle/wrapper/gradle-wrapper.properties.
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
IDE_PATH=${1:?Usage: sh build-with-jbr.sh /path/to/pycharm}
JBR_HOME=${JAVA_HOME:-"$IDE_PATH/jbr"}

if [ ! -x "$JBR_HOME/bin/java" ] || [ ! -x "$JBR_HOME/bin/javac" ]; then
    echo "ERROR: Expected java and javac under $JBR_HOME/bin" >&2
    exit 1
fi
if [ ! -d "$IDE_PATH" ]; then
    echo "ERROR: IDE directory not found: $IDE_PATH" >&2
    exit 1
fi

PROPS="$DIR/gradle/wrapper/gradle-wrapper.properties"
DIST_URL=$(grep '^distributionUrl=' "$PROPS" | cut -d= -f2- | sed 's/\\:/:/g')
EXPECTED_SHA=$(grep '^distributionSha256Sum=' "$PROPS" | cut -d= -f2- | tr -d '[:space:]')
DIST_FILE=$(basename "$DIST_URL")
VER_DIR=$(basename "$DIST_FILE" -bin.zip)

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/ventura-tokyo-night/gradle"
mkdir -p "$CACHE_DIR"
ZIP_PATH="$CACHE_DIR/$DIST_FILE"
GRADLE_BIN="$CACHE_DIR/$VER_DIR/bin/gradle"

if [ ! -x "$GRADLE_BIN" ]; then
    if [ ! -f "$ZIP_PATH" ]; then
        echo "Downloading $DIST_URL ..."
        curl -fL --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 180 --retry 3 --retry-delay 2 -o "$ZIP_PATH" "$DIST_URL"
    fi
    if ! echo "$EXPECTED_SHA  $ZIP_PATH" | sha256sum --check -; then
        rm -f "$ZIP_PATH"
        echo "ERROR: Checksum verification failed; removed $ZIP_PATH" >&2
        exit 1
    fi
    if command -v unzip >/dev/null 2>&1; then
        unzip -q -o "$ZIP_PATH" -d "$CACHE_DIR"
    else
        python3 -m zipfile -e "$ZIP_PATH" "$CACHE_DIR"
    fi
    chmod +x "$GRADLE_BIN"
fi

echo "Running Gradle ($VER_DIR) with bundled JBR: $JBR_HOME"
echo "Target local IDE (no IDE download): $IDE_PATH"
JAVA_HOME="$JBR_HOME" exec "$GRADLE_BIN" \
    -p "$DIR" \
    --no-daemon \
    "-Dorg.gradle.java.home=$JBR_HOME" \
    "-PidePath=$IDE_PATH" \
    buildPlugin
