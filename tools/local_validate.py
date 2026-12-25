#!/usr/bin/env python3
"""Read-only local validation tool for CachyOS GNOME Wayland.

Run on the target desktop BEFORE applying changes. Makes zero modifications.
Reports:
- GTK3 and GTK4 CSS validation of generated stylesheets
- GNOME button-layout preference
- Rounded Window Corners Native extension version & effective keys
- Detected application configuration roots
- Available libdecor and Qt6 Wayland decoration plugins
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import detected_qt6_version, qt6_built_version, qt6_version_compatible  # noqa: E402
from adapters.detect import discover  # noqa: E402
from adapters.jetbrains import status as jetbrains_status  # noqa: E402
from deployment import SCHEMA, UUID, xdg  # noqa: E402


def _gsettings(args):
    try:
        out = subprocess.check_output(['gsettings', *args], stderr=subprocess.DEVNULL)
        return out.decode('utf-8').strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main():
    report = {'gtk_css': {}, 'gnome': {}, 'rounding': {}, 'plugins': {}, 'detected': discover()}

    for v in ('3', '4'):
        css = ROOT / 'generated' / f'gtk{v}' / 'buttons.css'
        if not css.is_file():
            report['gtk_css'][f'gtk{v}'] = 'not generated (run: python3 main.py generate --all)'
            continue
        res = subprocess.run([sys.executable, str(ROOT / 'tests' / 'validate.py'), v, str(css)],
                             capture_output=True, text=True)
        if res.returncode == 0:
            report['gtk_css'][f'gtk{v}'] = 'valid'
        elif res.returncode == 77:
            report['gtk_css'][f'gtk{v}'] = 'skipped (library unavailable)'
        else:
            report['gtk_css'][f'gtk{v}'] = f'ERROR: {res.stderr.strip() or res.stdout.strip()}'

    report['gnome']['button-layout'] = _gsettings(['get', 'org.gnome.desktop.wm.preferences', 'button-layout'])

    rwc_dir = xdg('DATA', '.local/share') / 'gnome-shell/extensions' / UUID
    meta = rwc_dir / 'metadata.json'
    schemas = rwc_dir / 'schemas'
    if meta.is_file():
        report['rounding']['metadata'] = json.loads(meta.read_text(encoding='utf-8'))
    if (schemas / 'gschemas.compiled').is_file():
        keys = ('custom-style', 'corner-radius', 'round-maximized', 'round-libadwaita-apps',
                'round-libhandy-apps', 'round-overview', 'border-method')
        report['rounding']['settings'] = {
            k: _gsettings(['--schemadir', str(schemas), 'get', SCHEMA, k]) for k in keys
        }

    for label, path in (
        ('libdecor', Path('/usr/lib/libdecor/plugins-1')),
        ('qt6_system', Path('/usr/lib/qt6/plugins/wayland-decoration-client')),
        ('qt6_user', Path.home() / '.local/lib/qt6/plugins/wayland-decoration-client'),
    ):
        report['plugins'][label] = sorted(p.name for p in path.glob('*.so')) if path.is_dir() else []

    inst_qt6 = detected_qt6_version()
    built_qt6 = qt6_built_version(
        so_path=Path.home() / '.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so',
        fallback_metadata_path=ROOT / 'generated' / 'qt6-wayland' / 'src' / 'metadata.json',
    )
    report['qt6_compat'] = {
        'installed': inst_qt6,
        'built': built_qt6,
        'compatible': qt6_version_compatible(built_qt6, inst_qt6),
    }
    report['jetbrains'] = jetbrains_status(ROOT / 'generated' / 'jetbrains-plugin')

    report['env'] = {
        k: os.environ.get(k) for k in ('XDG_SESSION_TYPE', 'QT_QPA_PLATFORM', 'QT_WAYLAND_DECORATION', 'LIBDECOR_PLUGIN_DIR')
    }

    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
