#!/bin/sh
# Explicit, idempotent bootstrap for pinned upstream M3E references.
# Reads repository URLs and pinned commit SHAs directly from theme/m3e_compiler.py
# so there is a single authoritative source. Never overwrites local modifications.
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$DIR/.." && pwd)
cd "$ROOT"

if ! command -v git >/dev/null 2>&1; then
    echo "ERROR: git is required to fetch pinned upstream references." >&2
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 is required to read pinned reference metadata." >&2
    exit 1
fi

python3 - <<'PY'
import subprocess
import sys
from pathlib import Path
from theme.m3e_compiler import M3E_REFS

for name, spec in M3E_REFS.items():
    url = spec['url']
    commit = spec['commit']
    dest = Path(spec['dir'])

    if dest.exists():
        if not (dest / '.git').exists():
            sys.exit(
                f'ERROR: {dest} exists but is not a git repository. '
                f'Move or inspect it manually; refusing to overwrite.'
            )
        dirty = subprocess.check_output(
            ['git', '-C', str(dest), 'status', '--porcelain'], text=True
        ).strip()
        if dirty:
            sys.exit(
                f'ERROR: {dest} has local modifications. '
                f'Refusing to overwrite; clean or inspect it manually.'
            )
        head = subprocess.check_output(
            ['git', '-C', str(dest), 'rev-parse', 'HEAD'], text=True
        ).strip()
        if head == commit:
            print(f'OK {name}: already at pinned {commit}')
            continue
        sys.exit(
            f'ERROR: {dest} is at {head}, expected pinned {commit}. '
            f'Refusing to silently overwrite an existing checkout.'
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f'Fetching {name} @ {commit} from {url} ...')
    subprocess.run(['git', 'init', str(dest)], check=True)
    subprocess.run(['git', '-C', str(dest), 'remote', 'add', 'origin', url], check=True)
    try:
        # Try direct commit fetch first (works when remote allows SHA fetch).
        r = subprocess.run(
            ['git', '-C', str(dest), 'fetch', '--depth', '1', 'origin', commit],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            # Fallback to full fetch if server rejects shallow SHA fetch.
            subprocess.run(['git', '-C', str(dest), 'fetch', 'origin'], check=True)
            subprocess.run(['git', '-C', str(dest), 'checkout', '--detach', commit], check=True)
        else:
            subprocess.run(['git', '-C', str(dest), 'checkout', '--detach', 'FETCH_HEAD'], check=True)
        actual = subprocess.check_output(
            ['git', '-C', str(dest), 'rev-parse', 'HEAD'], text=True
        ).strip()
        if actual != commit:
            sys.exit(f'ERROR: fetched {actual}, expected {commit} for {name}')
        print(f'OK {name}: checked out pinned {commit}')
    except Exception:
        # Clean up partial checkout created by this invocation.
        import shutil
        shutil.rmtree(dest, ignore_errors=True)
        raise
PY
