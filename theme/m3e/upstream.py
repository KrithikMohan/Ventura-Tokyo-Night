"""Authoritative pinned upstream references and checkout verification."""
import os
import subprocess

from theme.tokens import ROOT

M3E_REFS = {
    'm3e-gnome': {
        'url': 'https://github.com/maximeallanic/m3e-gnome.git',
        'commit': '177be7d4d2846451b80b215dde23e095200bdefc',
        'dir': ROOT / 'references' / 'm3e-gnome',
    },
    'm3e-gnome-extensions': {
        'url': 'https://github.com/maximeallanic/m3e-gnome-extensions.git',
        'commit': 'b7e7c2af0caf970f9bb41ee09ea3ca36695558b7',
        'dir': ROOT / 'references' / 'm3e-gnome-extensions',
    },
}

M3E_SHELL_DIR = M3E_REFS['m3e-gnome']['dir'] / 'theme' / 'shell' / 'm3e-shell'
M3E_EXT_TEMPLATE = M3E_REFS['m3e-gnome']['dir'] / 'theme' / 'shell' / 'm3e-extensions-template.css'
M3E_EXT_REPO = M3E_REFS['m3e-gnome-extensions']['dir']

M3E_GNOME_COMMIT = M3E_REFS['m3e-gnome']['commit']
M3E_EXT_COMMIT = M3E_REFS['m3e-gnome-extensions']['commit']

M3E_EXT_UUIDS = {
    'm3e-status-bar': 'status-bar@maximeallanic.github.io',
    'm3e-motion': 'm3e-motion@maximeallanic.github.io',
    'm3e-extensions': 'm3e-extensions@maximeallanic.github.io',
}

# Excluded upstream modules:
# - 00-base.css: replaced by Ventura tokens / native Shell typography base.
# - 99-no-bold.css: strips all bold globally (conflicts with desktop readability).
EXCLUDED_PARTS = {'00-base.css', '99-no-bold.css'}


def verify_upstream_repo(repo_dir, target, expected_sha):
    """Reject missing, mismatched, or locally modified upstream checkouts by default."""
    if not repo_dir.is_dir():
        raise FileNotFoundError(
            f'Target {target} requires upstream reference checkout at {repo_dir}. '
            f'Run: sh tools/fetch_references.sh'
        )
    if os.environ.get('VENTURA_ALLOW_UNVERIFIED_REFS') == '1':
        return
    if not (repo_dir / '.git').exists():
        return
    try:
        head = subprocess.check_output(
            ['git', '-C', str(repo_dir), 'rev-parse', 'HEAD'],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        dirty = subprocess.check_output(
            ['git', '-C', str(repo_dir), 'status', '--porcelain'],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(
            f'Target {target}: unable to verify upstream checkout at {repo_dir} ({exc}). '
            f'Run: sh tools/fetch_references.sh'
        ) from exc
    if head != expected_sha:
        raise RuntimeError(
            f'Target {target}: upstream {repo_dir.name} is at {head}, expected pinned {expected_sha}. '
            f'Refusing to apply patches to an unverified revision. '
            f'Set VENTURA_ALLOW_UNVERIFIED_REFS=1 only to test a new revision intentionally.'
        )
    if dirty:
        raise RuntimeError(
            f'Target {target}: upstream {repo_dir.name} has uncommitted local modifications. '
            f'Clean or inspect {repo_dir} before generating.'
        )


def require_ext_src(target):
    uuid = M3E_EXT_UUIDS[target]
    src = M3E_EXT_REPO / 'extensions' / uuid
    if not src.is_dir():
        raise FileNotFoundError(
            f'Target {target} requires upstream m3e-gnome-extensions at {src}. '
            f'Run: sh tools/fetch_references.sh (or git clone {M3E_REFS["m3e-gnome-extensions"]["url"]} references/m3e-gnome-extensions)'
        )
    verify_upstream_repo(M3E_EXT_REPO, target, M3E_EXT_COMMIT)
    return src, uuid
