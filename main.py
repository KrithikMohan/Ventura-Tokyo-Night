import argparse
import json
import os
import re
import subprocess
from pathlib import Path

from adapters import (
    TARGETS,
    TARGET_TIERS,
    GTK,
    GECKO,
    SETTINGS,
    APPS,
    FLAGS,
    QT_PLUGIN,
    SHELL_TARGETS,
    LEGACY_TARGETS,
    SUSPENDED_TARGETS,
    COMPONENTS,
    build_qt6_wayland_plugin,
    render,
)
from adapters.detect import discover
from adapters.registry import SPECS
from adapters.jetbrains import (
    build_plugin as build_jetbrains_plugin,
    find_latest_artifact as find_jetbrains_artifact,
    plan_plugin_install as plan_jetbrains_install,
    status as jetbrains_status,
)
from adapters.versions import compatible
from design import ROOT, config
from deployment import atomic, read, xdg, journals, incomplete_journals, journal_state, journal_summary, plan, commit, restore
from doctor import run_doctor

OUTPUT = ROOT / 'generated'


def _expected_files(c, target):
    folder = OUTPUT / target
    expected = dict(render(c, target))
    if target in QT_PLUGIN:
        so_path = folder / 'libventura-tokyo-night.so'
        if so_path.is_file():
            expected['libventura-tokyo-night.so'] = read(so_path)
    return expected


def run():
    metadata = json.loads((ROOT / 'project.json').read_text())
    parser = argparse.ArgumentParser(
        description=metadata['title'] + ' — GNOME window decorations',
        epilog=metadata['repository'],
    )
    sub = parser.add_subparsers(dest='cmd', required=True)
    for cmd in ('list-targets', 'compatibility', 'status', 'detect'):
        sub.add_parser(cmd)
    doc = sub.add_parser('doctor', help='Run read-only health diagnostics for sources, installs, runtime, and recovery')
    doc.add_argument('--target', choices=TARGETS, help='Limit installation checks to a single target')
    doc.add_argument('-v', '--verbose', action='store_true', help='Show file paths, hashes, and diagnostic details')
    gen = sub.add_parser('generate')
    group = gen.add_mutually_exclusive_group(required=True)
    group.add_argument('--all', action='store_true')
    group.add_argument('--target', choices=TARGETS)
    gen.add_argument(
        '--build-optional',
        action='store_true',
        help='Compile optional native plugins during --all (e.g. qt6-wayland)',
    )
    gen.add_argument(
        '--skip-build',
        action='store_true',
        help='Skip compiling native plugins even when targeting them directly',
    )
    apply = sub.add_parser('apply')
    group = apply.add_mutually_exclusive_group()
    group.add_argument('--target', choices=TARGETS)
    group.add_argument('--all-compatible', action='store_true')
    apply.add_argument(
        '--version',
        help='Check an explicit toolkit, GNOME Shell or extension version',
    )
    apply.add_argument(
        '--auto-detect',
        action='store_true',
        help='Extend --all-compatible with detected installed profiles/configs',
    )
    apply.add_argument(
        '--also',
        action='append',
        default=[],
        metavar='TARGET=DIR',
        help='Extend --all-compatible with selected profiles, app configs or gtk=DIR',
    )
    apply.add_argument(
        '--include',
        choices=SETTINGS + QT_PLUGIN,
        action='append',
        default=[],
        help='Opt into desktop settings or qt6-wayland plugin with --all-compatible',
    )
    apply.add_argument(
        '--flatpak',
        action='append',
        default=[],
        metavar='APP_ID',
        help='Add both GTK styles in an existing app-private config directory',
    )
    paths = apply.add_mutually_exclusive_group()
    paths.add_argument('--app-config', type=Path)
    paths.add_argument('--component-dir', type=Path, help='Copy developer components into a chosen source tree')
    paths.add_argument('--profile', type=Path)
    paths.add_argument('--config-root', type=Path)
    rest = sub.add_parser('restore')
    rest.add_argument('--target', choices=TARGETS, help='Restore only the latest pending backup for a specific target')
    for p in (apply, rest):
        p.add_argument('--dry-run', action='store_true')
        p.add_argument('-v', '--verbose', action='store_true', help='List every individual file path')
    jb = sub.add_parser('jetbrains', help='Detect, build, install, update, or report status of the JetBrains plugin')
    jb.add_argument('action', choices=('status', 'build', 'install', 'restore'))
    jb.add_argument('--ide-path', type=Path, help='Local JetBrains IDE path with bundled JBR JDK (for build)')
    jb.add_argument('--ide', action='append', default=[], help='Limit install to specific IDE slug/name (repeatable)')
    jb.add_argument('--all', action='store_true', help='With restore, restore the entire latest backup instead of only jetbrains-plugin')
    jb.add_argument('--dry-run', action='store_true')
    jb.add_argument('-v', '--verbose', action='store_true', help='List every individual file path')
    a = parser.parse_args()

    if a.cmd == 'jetbrains':
        plugin_dir = OUTPUT / 'jetbrains-plugin'
        if a.action == 'status':
            print(json.dumps(jetbrains_status(plugin_dir), indent=2))
            return
        if a.action == 'restore':
            restore(a.dry_run, verbose=a.verbose, target=None if a.all else 'jetbrains-plugin')
            return
        if a.action == 'build':
            zip_path, meta = build_jetbrains_plugin(plugin_dir, ide_path=a.ide_path)
            print(f'Built {zip_path} (version={meta.get("version")}, since={meta.get("since_build")})')
            return
        # install / update
        zip_path, meta = find_jetbrains_artifact(plugin_dir)
        if zip_path is None:
            parser.error(
                'No built JetBrains plugin ZIP found. Run: '
                'python3 main.py generate --target jetbrains-plugin && python3 main.py jetbrains build'
            )
        rep = jetbrains_status(plugin_dir)
        wanted = {x.lower() for x in a.ide}
        selected = [
            ide for ide in rep['ides']
            if not wanted or ide['slug'].lower() in wanted or ide['name'].lower() in wanted
        ]
        if not selected:
            parser.error('No matching JetBrains IDEs detected.')
        changes = []
        for ide in selected:
            if ide['compatible'] is False and not wanted:
                print(f"Skipping incompatible {ide['name']} build {ide['build']}")
                continue
            changes.extend(plan_jetbrains_install(ide, zip_path, read))
        commit(changes, a.dry_run, verbose=a.verbose)
        return

    if a.cmd == 'list-targets':
        for name, desc in TARGETS.items():
            tier = TARGET_TIERS.get(name, 'adapter')
            tag = ' [SUSPENDED]' if name in SUSPENDED_TARGETS else (' [LEGACY]' if name in LEGACY_TARGETS else '')
            print(f'{name} {desc} [{tier}]{tag}')
        return
    if a.cmd == 'compatibility':
        print((ROOT / 'COMPATIBILITY.md').read_text())
        return
    if a.cmd == 'doctor':
        rep, code = run_doctor(target=a.target, verbose=a.verbose, output_dir=OUTPUT)
        print(rep.format())
        if code:
            raise SystemExit(code)
        return
    if a.cmd == 'status':
        incomplete = incomplete_journals()
        if incomplete:
            print('WARNING: incomplete/interrupted transaction(s) detected. Recover with `python3 main.py restore` before applying new changes.')
        for path, st in journal_summary():
            print(f'Pending backup ({st})', path)
        for v in ('3', '4'):
            path = xdg('CONFIG', '.config') / f'gtk-{v}.0/ventura-tokyo-night/buttons.css'
            print(path, 'present' if path.is_file() else 'absent')
        qt_so = Path.home() / '.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so'
        print(qt_so, 'present' if qt_so.is_file() else 'absent')
        data_home = xdg('DATA', '.local/share')
        config_home = xdg('CONFIG', '.config')
        for spec in SPECS:
            if spec.status_rel:
                p = data_home / spec.status_rel
                print(f'{spec.id}: {p}', 'present' if p.is_file() else 'absent', spec.status_note)
        ext_css = config_home / 'm3e-gnome/m3e-extensions.css'
        print(f'm3e-extensions-css: {ext_css}', 'present' if ext_css.is_file() else 'absent')
        jb_rep = jetbrains_status(OUTPUT / 'jetbrains-plugin')
        for ide in jb_rep['ides']:
            state = 'installed' if ide['installed'] else 'absent'
            ver = ide['installed_version'] or '-'
            en = 'enabled' if ide['enabled'] else ('disabled' if ide['installed'] else '-')
            cmp_s = 'compat' if ide['compatible'] else ('incompat' if ide['compatible'] is False else 'unknown')
            rv = 'verified' if ide['runtime_verified'] else 'unverified'
            print(f"jetbrains:{ide['slug']} {state} version={ver} {en} {cmp_s} {rv}")
        return
    if a.cmd == 'detect':
        print(json.dumps(discover(), indent=2))
        return
    if a.cmd == 'restore':
        restore(a.dry_run, verbose=a.verbose, target=a.target)
        return

    c = config()
    if a.cmd == 'generate':
        gen_targets = [a.target] if a.target else [t for t in TARGETS if t not in LEGACY_TARGETS]
        for target in gen_targets:
            should_build = (
                target in QT_PLUGIN
                and not a.skip_build
                and (a.target in QT_PLUGIN or a.build_optional)
            )
            if should_build:
                so_bytes, sources = build_qt6_wayland_plugin(c)
                for name, data in sources.items():
                    atomic(OUTPUT / target / 'src' / name, data, 0o644)
                for name, data in render(c, target):
                    if name == '60-ventura-tokyo-night-qt.conf':
                        atomic(OUTPUT / target / name, data, 0o644)
                if so_bytes is not None:
                    atomic(OUTPUT / target / 'libventura-tokyo-night.so', so_bytes, 0o755)
            else:
                for name, data in render(c, target):
                    atomic(OUTPUT / target / name, data, 0o644)
            print(OUTPUT / target)
        return

    if not (a.target or a.all_compatible or a.dry_run):
        parser.error('Choose --target or --all-compatible')
    if a.target in SUSPENDED_TARGETS:
        parser.error(
            f'Target {a.target} is SUSPENDED and excluded from normal deployment. '
            f'Use `python3 main.py restore --target {a.target}` only for historical recovery.'
        )
    if a.version:
        if not a.target:
            parser.error('--version needs a single target')
        support = compatible(a.target, a.version)
        if support is False:
            parser.error('Outside the targeted version range')
        if support is None:
            print('Application-specific integration requires matching controls. Version alone is inconclusive.')
    if (a.also or a.include or a.flatpak or a.auto_detect) and not a.all_compatible:
        parser.error('Batch extras require --all-compatible')
    if bool(a.component_dir) != (a.target in COMPONENTS):
        parser.error('Developer targets require --component-dir')
    if bool(a.profile) != (a.target in GECKO) or bool(a.app_config) != (a.target in APPS):
        parser.error('Gecko requires --profile and obsidian/vscode/chromium-prefs/jetbrains-vmoptions require --app-config')
    if a.config_root and a.target and a.target not in (*GTK, *FLAGS):
        parser.error('--config-root only applies to GTK or *-flags targets')

    jobs = []

    def add(target, path=None):
        if path is not None:
            path = Path(os.path.abspath(path))
            if not (path.is_dir() or (target == 'jetbrains-vmoptions' and path.is_file())):
                parser.error(f'Missing selected directory {path}')
        if target in ('gtk', *GTK):
            root = path or xdg('CONFIG', '.config')
            for name in (GTK if target == 'gtk' else [target]):
                jobs.append((name, root / f'gtk-{name[-1]}.0'))
        elif target in GECKO:
            jobs.append((target, path / 'chrome'))
        elif target in FLAGS:
            jobs.append((target, path or xdg('CONFIG', '.config')))
        elif target in SETTINGS + QT_PLUGIN + SHELL_TARGETS + APPS + COMPONENTS:
            jobs.append((target, path))
        else:
            parser.error(f'No install adapter for {target}')

    add(a.target or 'gtk', a.profile or a.config_root or a.app_config or a.component_dir)
    if a.auto_detect:
        found = discover()
        for app_name, profs in found['gecko'].items():
            for prof in profs:
                add(app_name, prof)
        for editor_dir in found['vscode']:
            add('vscode', editor_dir)
        for vault_dir in found['obsidian']:
            add('obsidian', vault_dir)
        for flag_target in found['chromium_flags']:
            add(flag_target, xdg('CONFIG', '.config'))
        for app_id in found['flatpak']:
            add('gtk', Path.home() / '.var/app' / app_id / 'config')
    for entry in a.also:
        name, sep, path = entry.partition('=')
        if not sep or not path or name in SETTINGS:
            parser.error('Expected --also TARGET=DIR (settings use --include)')
        add(name, path)
    for app in a.flatpak:
        if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_-]*(?:[.][a-zA-Z_][a-zA-Z0-9_-]*){2,}', app):
            parser.error('Expected a Flatpak application ID')
        add('gtk', Path.home() / '.var/app' / app / 'config')
    for setting in a.include:
        add(setting)

    changes = []
    reviewed = {}
    for target, root in dict.fromkeys(jobs):
        if target not in reviewed:
            expected = _expected_files(c, target)
            folder = OUTPUT / target
            actual = {str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file()}
            if expected.keys() != actual or any(read(folder / name) != data for name, data in expected.items()):
                parser.error(f'Missing or stale output. Run generate --target {target} and review')
            reviewed[target] = expected
        changes.extend(plan(target, reviewed[target], root))
    if len({(kind, key) for kind, key, *_ in changes}) != len(changes):
        parser.error('Overlapping installation destinations')
    commit(changes, a.dry_run, verbose=a.verbose)


if __name__ == '__main__':
    try:
        run()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as e:
        raise SystemExit(f'{e}. Check status and restore if interrupted.')
