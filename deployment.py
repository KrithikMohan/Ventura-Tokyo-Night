"""Restricted operations. No desktop queries during generation."""
import base64
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import stat
import subprocess
import tempfile

from adapters import (
    SETTINGS,
    APPS,
    COMPONENTS,
    FLAGS,
    GECKO,
    QT_PLUGIN,
    SHELL_TARGETS,
    detected_qt6_version,
    qt6_built_version,
    qt6_version_compatible,
)
from adapters.apps import vscode
from adapters.config_files import (
    CHROMIUM_FLAGS_FILES,
    VMOPTIONS_FILES,
    chromium_preferences,
    merge_kv_lines,
)

MARK = b'/* ventura-tokyo-night:managed */'
IMPORT = b'@import url("ventura-tokyo-night/buttons.css"); ' + MARK + b'\n'
SCHEMA = 'org.gnome.shell.extensions.rounded-window-corners-native'
UUID = 'rounded-window-corners@ztrahmet.github.io'


def xdg(name, default):
    path = Path(os.environ.get('XDG_' + name + '_HOME', ''))
    return path if path.is_absolute() else Path.home() / default


def check(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f'Refusing symbolic link in {path}')
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError(f'Expected regular file at {path}')


def atomic(path, data, mode=0o600):
    check(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def read(path):
    check(path)
    return path.read_bytes() if path.exists() else None


def settings(target, key, value=None):
    args = ['gsettings']
    schema = 'org.gnome.desktop.wm.preferences'
    if target == 'rounding':
        schema = SCHEMA
        folder = xdg('DATA', '.local/share') / 'gnome-shell/extensions' / UUID / 'schemas'
        metadata = folder.parent / 'metadata.json'
        if metadata.is_file():
            info = json.loads(metadata.read_bytes())
            if info.get('uuid') != UUID or info.get('version-name') != '51.4' or info.get('version', 13) != 13:
                raise ValueError('Review the extension schema for this version before applying rounding')
        if not (folder / 'gschemas.compiled').is_file():
            raise ValueError(f'Missing extension schema in {folder}')
        args += ['--schemadir', str(folder)]

    def call(op, *extra):
        return subprocess.run([*args, op, schema, key, *extra], check=True, capture_output=True).stdout.strip()

    if value is not None:
        call('set', value.decode())
    elif call('writable') != b'true':
        raise ValueError(f'Locked setting {schema} {key}')
    return call('get')


def _import_insert_pos(old):
    """Find the insertion offset after leading BOM, @charset, comments, and @import lines.

    Keeping existing theme @import rules before Ventura preserves valid CSS
    @import ordering (before @namespace or style rules) and matches user expectations.
    """
    n = len(old)
    pos = 3 if old.startswith(b'\xef\xbb\xbf') else 0
    last_import_end = pos
    while pos < n:
        # Skip ASCII whitespace
        while pos < n and old[pos] in b' \t\r\n\f':
            pos += 1
        if old[pos:pos + 2] == b'/*':
            end = old.find(b'*/', pos + 2)
            if end == -1:
                break
            pos = end + 2
            continue
        if old[pos:].startswith(b'@charset'):
            semi = old.find(b';', pos)
            if semi == -1:
                raise ValueError('Invalid charset')
            pos = semi + 1
            last_import_end = pos
            continue
        if old[pos:].startswith(b'@import'):
            in_quote = None
            i = pos + 7
            while i < n:
                ch = old[i]
                if in_quote:
                    if ch == 92:  # backslash
                        i += 2
                        continue
                    if ch == in_quote:
                        in_quote = None
                elif ch in (34, 39):  # " or '
                    in_quote = ch
                elif ch == 59:  # ;
                    pos = i + 1
                    # Include the import line's own trailing newline so we don't insert a blank line.
                    if pos < n and old[pos:pos + 2] == b'\r\n':
                        pos += 2
                    elif pos < n and old[pos:pos + 1] == b'\n':
                        pos += 1
                    last_import_end = pos
                    break
                i += 1
            else:
                raise ValueError('Invalid @import statement')
            continue
        break
    return last_import_end


def _same_except_import_position(actual, expected):
    """True when `actual` and `expected` differ only by where the single managed IMPORT sits."""
    if actual is None or expected is None:
        return False
    if actual.count(MARK) != 1 or IMPORT not in actual or expected.count(MARK) != 1 or IMPORT not in expected:
        return False
    def strip_import(data):
        removed = data.replace(IMPORT, b'', 1)
        return re.sub(rb'\n+', b'\n', removed.replace(b'\r\n', b'\n')).strip(b'\n')
    return strip_import(actual) == strip_import(expected)


def merge(old):
    old = old or b''
    if b'/* macos-titlebar:managed */' in old:
        raise ValueError('Restore the previous project import before switching installations')
    if MARK in old:
        if old.count(MARK) != 1 or IMPORT not in old:
            raise ValueError('Modified managed import')
        return old
    if b'ventura-tokyo-night/buttons.css' in old:
        raise ValueError('Existing unmanaged import')
    pos = _import_insert_pos(old)
    before, after = old[:pos], old[pos:]
    if before and not before.endswith(b'\n') and not before.startswith(b'\xef\xbb\xbf'):
        return before + b'\n' + IMPORT + after
    return before + IMPORT + after


def verify_owned(path, before):
    for journal in reversed(journals()):
        known = [decode(row[3]) for row in json.loads(read(journal)) if row[1] == str(path)]
        if known:
            if known[0] != before:
                raise ValueError(f'Locally edited managed file {path}')
            return
    raise ValueError(f'No backup history for {path}')


def _resolve_vmoptions(root):
    if root.is_file():
        return root
    # Match an existing *.vmoptions file or infer from the JetBrains config directory name.
    existing = sorted(root.glob('*.vmoptions'))
    if len(existing) == 1:
        return existing[0]
    lower = root.name.lower()
    for key, filename in VMOPTIONS_FILES.items():
        if key.replace('-', '') in lower.replace('-', ''):
            return root / filename
    raise ValueError(f'Could not infer *.vmoptions filename for {root}; pass an explicit file or IDE config dir')


def plan(target, files, root):
    if target in SETTINGS:
        for key, value in json.loads(files['settings.json']).items():
            before = settings(target, key)
            after = (repr(value) if isinstance(value, str) else json.dumps(value)).encode()
            if before != after:
                yield target, key, before, after, None
        return
    if target in COMPONENTS:
        for name, after in sorted(files.items()):
            path = root / 'ventura-tokyo-night' / target / name
            before = read(path)
            if before == after:
                continue
            if before is not None:
                verify_owned(path, before)
            mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
            yield 'file', str(path), before, after, mode
        return
    if target in FLAGS:
        filename = CHROMIUM_FLAGS_FILES[target]
        path = (root or xdg('CONFIG', '.config')) / filename
        before = read(path)
        desired = [ln.strip() for ln in files[filename].decode('utf-8').splitlines() if ln.strip()]
        after = merge_kv_lines(before, desired)
        if before != after:
            mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
            yield 'file', str(path), before, after, mode
        return
    if target in SHELL_TARGETS:
        data_home = xdg('DATA', '.local/share')
        config_home = xdg('CONFIG', '.config')
        m3e_ext_map = {
            'm3e-status-bar': 'status-bar@maximeallanic.github.io',
            'm3e-motion': 'm3e-motion@maximeallanic.github.io',
            'm3e-extensions': 'm3e-extensions@maximeallanic.github.io',
        }
        if target == 'gnome-shell':
            base = data_home / 'themes' / 'Ventura-Tokyo-Night' / 'gnome-shell'
        elif target == 'gnome-shell-icons':
            base = data_home / 'ventura-tokyo-night' / 'shell-icons'
        elif target in m3e_ext_map:
            base = data_home / 'gnome-shell' / 'extensions' / m3e_ext_map[target]
        else:
            base = data_home / 'gnome-shell' / 'extensions' / 'ventura-tokyo-night-shell@krithikmohan.github.io'
        for rel, after in sorted(files.items()):
            if target == 'm3e-extensions' and rel == 'm3e-extensions.css':
                path = config_home / 'm3e-gnome' / 'm3e-extensions.css'
            else:
                path = base / rel
            before = read(path)
            if before == after:
                continue
            if before is not None:
                verify_owned(path, before)
            mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
            yield 'file', str(path), before, after, mode
        return
    if target in QT_PLUGIN:
        plugin_data = files.get('libventura-tokyo-night.so')
        if plugin_data is None:
            raise ValueError('Qt6 Wayland plugin binary not built; run generate --target qt6-wayland with qmake6 and make')
        built_ver = None
        meta_raw = files.get('src/metadata.json')
        if meta_raw:
            built_ver = json.loads(meta_raw.decode('utf-8')).get('BuiltQtVersion')
        if built_ver is None:
            built_ver = qt6_built_version()
        if built_ver:
            inst_ver = detected_qt6_version()
            if qt6_version_compatible(built_ver, inst_ver) is False:
                raise ValueError(
                    f'Qt6 version mismatch: plugin built for {built_ver}, installed Qt6 is {inst_ver}. '
                    f'Rebuild with: sh templates/qt-wayland-plugin/rebuild.sh'
                )
        plugin_path = Path.home() / '.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so'
        before = read(plugin_path)
        if before != plugin_data:
            if before is not None:
                verify_owned(plugin_path, before)
            yield 'file', str(plugin_path), before, plugin_data, 0o755
        env_data = files['60-ventura-tokyo-night-qt.conf']
        env_path = xdg('CONFIG', '.config') / 'environment.d/60-ventura-tokyo-night-qt.conf'
        env_before = read(env_path)
        if env_before != env_data:
            if env_before is not None:
                verify_owned(env_path, env_before)
            yield 'file', str(env_path), env_before, env_data, 0o644
        return
    if target in APPS:
        if target == 'vscode':
            path = root / 'settings.json'
            before = read(path)
            if before is None:
                raise ValueError(f'Expected an existing editor settings file at {path}')
            after = vscode(before, files['vscode.json'])
        elif target == 'chromium-prefs':
            path = root / 'Preferences'
            before = read(path)
            if before is None:
                raise ValueError(f'Expected an existing Chromium Preferences file at {path}')
            opts = json.loads(files['chromium-prefs.json'].decode('utf-8'))
            after = chromium_preferences(
                before,
                custom_chrome_frame=opts.get('custom_chrome_frame'),
                use_gtk_theme=opts.get('use_gtk_theme', True),
            )
        elif target == 'jetbrains-vmoptions':
            path = _resolve_vmoptions(root)
            before = read(path)
            desired = [ln.strip() for ln in files['jetbrains.vmoptions'].decode('utf-8').splitlines() if ln.strip()]
            after = merge_kv_lines(before, desired)
        else:
            path = root / 'snippets/ventura-tokyo-night.css'
            before = read(path)
            after = files[path.name]
            if before not in (None, after):
                verify_owned(path, before)
        if before != after:
            mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o600
            yield 'file', str(path), before, after, mode
        return
    main = root / ('userChrome.css' if target in GECKO else 'gtk.css')
    old = read(main)
    merged = merge(old)
    dest = root / 'ventura-tokyo-night'
    check(dest / 'buttons.css')
    if dest.exists() and (old is None or MARK not in old) and any(dest.iterdir()):
        raise ValueError(f'Unmanaged directory {dest}')
    for relative, after in sorted(files.items()):
        path = dest / relative
        before = read(path)
        if before == after:
            continue
        if before is not None:
            verify_owned(path, before)
        mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o600
        yield 'file', str(path), before, after, mode
    if old != merged:
        yield 'file', str(main), old, merged, stat.S_IMODE(main.stat().st_mode) if old is not None else 0o600


def encode(data):
    return None if data is None else base64.b64encode(data).decode()


def decode(data):
    return None if data is None else base64.b64decode(data)


def journals():
    return sorted((xdg('STATE', '.local/state') / 'ventura-tokyo-night').glob('*.pending'))


def current(kind, key):
    return read(Path(key)) if kind == 'file' else settings(kind, key)


def _action_label(kind, key, old, new):
    """Classify an operation as create, merge, replace, or remove."""
    if new is None:
        return 'remove'
    if kind != 'file':
        return 'merge'
    if old is None:
        return 'create'
    name = Path(key).name
    if name in (
        'gtk.css',
        'userChrome.css',
        'settings.json',
        'Preferences',
    ) or name.endswith(('-flags.conf', '.vmoptions')):
        return 'merge'
    return 'replace'


def _group_label(kind, key):
    """Derive a concise application/target label for grouped summary output."""
    if kind != 'file':
        return kind
    p = Path(key)
    parts = p.parts
    if 'ventura-tokyo-night' in parts:
        idx = parts.index('ventura-tokyo-night')
        return str(Path(*parts[:idx])) if idx > 0 else p.parent.name
    if p.name in ('gtk.css', 'userChrome.css', 'settings.json', 'Preferences') or p.name.endswith('.vmoptions'):
        return str(p.parent)
    if p.name.endswith('-flags.conf'):
        return f'{p.name.removesuffix(".conf")} ({p.parent})'
    if p.name == 'libventura-tokyo-night.so':
        return 'qt6-wayland plugin'
    if p.name == '60-ventura-tokyo-night-qt.conf':
        return 'qt6-wayland env'
    if 'shell-icons' in parts and 'ventura-tokyo-night' in parts:
        return 'gnome-shell-icons'
    if 'status-bar@maximeallanic.github.io' in parts:
        return 'm3e-status-bar'
    if 'm3e-motion@maximeallanic.github.io' in parts:
        return 'm3e-motion'
    if 'm3e-extensions@maximeallanic.github.io' in parts or ('m3e-gnome' in parts and p.name == 'm3e-extensions.css'):
        return 'm3e-extensions'
    if 'ventura-tokyo-night-shell@krithikmohan.github.io' in parts:
        return 'gnome-shell-ext'
    if 'Ventura-Tokyo-Night' in parts and 'gnome-shell' in parts:
        return 'gnome-shell'
    return str(p.parent)


def summarize_changes(changes, dry=False, verbose=False):
    """Format a concise summary grouped by application/destination, or full paths if verbose."""
    if not changes:
        print('No changes')
        return
    counts = {'merge': 0, 'replace': 0, 'create': 0, 'remove': 0}
    grouped = {}
    for kind, key, old, new, mode in changes:
        action = _action_label(kind, key, old, new)
        counts[action] += 1
        grp = _group_label(kind, key)
        grouped.setdefault(grp, []).append((action, kind, key, new))

    if verbose:
        for kind, key, old, new, mode in changes:
            action = _action_label(kind, key, old, new)
            extra = f' {new!r}' if kind != 'file' else ''
            print(f'{action:7s} {kind} {key}{extra}')
    else:
        header = 'Planned changes (dry-run):' if dry else 'Applying changes:'
        print(header)
        for grp, items in grouped.items():
            per_action = {}
            merged_files = []
            for action, kind, key, _ in items:
                per_action[action] = per_action.get(action, 0) + 1
                if action == 'merge':
                    merged_files.append(key if kind != 'file' else Path(key).name)
            parts = []
            for act in ('merge', 'replace', 'create', 'remove'):
                n = per_action.get(act, 0)
                if not n:
                    continue
                if act == 'merge' and merged_files:
                    names = ', '.join(merged_files[:4])
                    if len(merged_files) > 4:
                        names += ', ...'
                    parts.append(f'{n} merge ({names})')
                else:
                    parts.append(f'{n} {act}')
            print(f'  {grp}: ' + ', '.join(parts))

    total = sum(counts.values())
    print(
        f'Total: {total} operation(s) '
        f'({counts["merge"]} merge, {counts["replace"]} replace, '
        f'{counts["create"]} create, {counts["remove"]} remove)'
    )
    if dry and not verbose and total > len(grouped):
        print('Re-run with --verbose to list every individual file path.')


def commit(changes, dry=False, backup=None, verbose=False, *, record_backup=True):
    for kind, key, old, new, mode in changes:
        if current(kind, key) != old:
            raise ValueError(f'Changed since backup or preview: {key}')
    summarize_changes(changes, dry=dry, verbose=verbose)
    if dry or not changes:
        return
    if backup is None and record_backup:
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        path = xdg('STATE', '.local/state') / 'ventura-tokyo-night' / (stamp + '.pending')
        rows = [[k, p, encode(a), encode(b), m] for k, p, a, b, m in changes]
        atomic(path, json.dumps(rows).encode())
        print('Backup', path)
    for kind, key, old, new, mode in changes:
        if current(kind, key) != old:
            raise ValueError(f'Concurrent edit: {key}')
        if kind != 'file':
            if settings(kind, key, new) != new:
                raise ValueError(f'Failed to set {key}')
        elif new is None:
            Path(key).unlink()
        else:
            atomic(Path(key), new, mode)
    if backup:
        backup.rename(backup.with_suffix('.restored'))


def restore(dry=False, verbose=False, target=None):
    history = journals()
    if target:
        matched = [
            p for p in history
            if any(_group_label(kind, key) == target for kind, key, *_ in json.loads(read(p)))
        ]
        if not matched:
            print(f'No pending backup for target {target}')
            return
        path = matched[-1]
    else:
        if not history:
            print('No pending backup')
            return
        path = history[-1]
    rows = json.loads(read(path))
    selected_rows = (
        [row for row in rows if _group_label(row[0], row[1]) == target]
        if target else rows
    )
    remaining_rows = (
        [row for row in rows if _group_label(row[0], row[1]) != target]
        if target else []
    )
    changes = []
    for kind, key, old, new, mode in reversed(selected_rows):
        expected_new = decode(new)
        actual = current(kind, key)
        if actual != decode(old):
            # Tolerate a manually reordered managed @import line (e.g. moved below
            # firefox-gnome-theme/userChrome.css) as long as zero other bytes changed.
            if kind == 'file' and actual != expected_new and _same_except_import_position(actual, expected_new):
                expected_new = actual
            changes.append((kind, key, expected_new, decode(old), mode))
    if changes:
        commit(changes, dry, None if remaining_rows else path, verbose=verbose, record_backup=False)
        if remaining_rows and not dry:
            atomic(path, json.dumps(remaining_rows).encode())
    elif not dry:
        if remaining_rows:
            atomic(path, json.dumps(remaining_rows).encode())
        else:
            path.rename(path.with_suffix('.restored'))
