"""Restricted operations. No desktop queries during generation."""
import base64
import hashlib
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
from adapters.registry import RELOAD_MESSAGES, SHELL_EXT_UUIDS, reload_requirement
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
        rows = _load_journal_rows(journal)
        if rows is None:
            continue
        known = [decode(row[3]) for row in rows if row[1] == str(path)]
        if known:
            if known[0] != before:
                raise ValueError(f'Locally edited managed file {path}')
            return
    raise ValueError(f'No backup history for {path}')


def is_owned_unmodified(path, before):
    """True only when `path` appears in a valid journal and matches its latest recorded content."""
    try:
        verify_owned(path, before)
        return True
    except ValueError:
        return False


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


def _plan_settings(target, files):
    for key, value in json.loads(files['settings.json']).items():
        before = settings(target, key)
        after = (repr(value) if isinstance(value, str) else json.dumps(value)).encode()
        if before != after:
            yield target, key, before, after, None


def _plan_component(target, files, root):
    for name, after in sorted(files.items()):
        path = root / 'ventura-tokyo-night' / target / name
        before = read(path)
        if before == after:
            continue
        if before is not None:
            verify_owned(path, before)
        mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
        yield 'file', str(path), before, after, mode


def _plan_flags(target, files, root):
    filename = CHROMIUM_FLAGS_FILES[target]
    path = (root or xdg('CONFIG', '.config')) / filename
    before = read(path)
    desired = [ln.strip() for ln in files[filename].decode('utf-8').splitlines() if ln.strip()]
    after = merge_kv_lines(before, desired)
    if before != after:
        mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
        yield 'file', str(path), before, after, mode


def _plan_shell(target, files):
    data_home = xdg('DATA', '.local/share')
    config_home = xdg('CONFIG', '.config')
    if target == 'gnome-shell':
        base = data_home / 'themes' / 'Ventura-Tokyo-Night' / 'gnome-shell'
    elif target == 'gnome-shell-icons':
        base = data_home / 'ventura-tokyo-night' / 'shell-icons'
    else:
        base = data_home / 'gnome-shell' / 'extensions' / SHELL_EXT_UUIDS[target]
    desired_paths = set()
    for rel, after in sorted(files.items()):
        if target == 'm3e-extensions' and rel == 'm3e-extensions.css':
            path = config_home / 'm3e-gnome' / 'm3e-extensions.css'
        else:
            path = base / rel
        desired_paths.add(str(path))
        before = read(path)
        if before == after:
            continue
        if before is not None:
            verify_owned(path, before)
        mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o644
        yield 'file', str(path), before, after, mode
    # Safely remove previously installed project-owned obsolete files inside
    # managed extension directories when strict journal ownership is proven.
    # Unknown or externally modified files are always preserved untouched.
    if target in SHELL_EXT_UUIDS and base.is_dir():
        for existing in sorted(base.rglob('*')):
            if str(existing) in desired_paths or existing.is_symlink() or not existing.is_file():
                continue
            try:
                before = read(existing)
            except ValueError:
                continue
            if before is not None and is_owned_unmodified(existing, before):
                mode = stat.S_IMODE(existing.stat().st_mode)
                yield 'file', str(existing), before, None, mode


def _plan_qt_plugin(files):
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


def _plan_app(target, files, root):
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


def _plan_css_injection(target, files, root):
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


def plan(target, files, root):
    if target in SETTINGS:
        yield from _plan_settings(target, files)
    elif target in COMPONENTS:
        yield from _plan_component(target, files, root)
    elif target in FLAGS:
        yield from _plan_flags(target, files, root)
    elif target in SHELL_TARGETS:
        yield from _plan_shell(target, files)
    elif target in QT_PLUGIN:
        yield from _plan_qt_plugin(files)
    elif target in APPS:
        yield from _plan_app(target, files, root)
    else:
        yield from _plan_css_injection(target, files, root)


def encode(data):
    return None if data is None else base64.b64encode(data).decode()


def decode(data):
    return None if data is None else base64.b64decode(data)


def _committed_marker(journal_path):
    """Sibling completion marker proving every row of a .pending journal finished."""
    return Path(journal_path).with_name(Path(journal_path).name + '.committed')


def _mark_committed(journal_path):
    data = read(Path(journal_path))
    digest = hashlib.sha256(data).hexdigest() if data is not None else ''
    atomic(_committed_marker(journal_path), (digest + '\n').encode('utf-8'), 0o600)


def _has_valid_committed_marker(journal_path):
    """True only when a sibling .committed marker matches this journal's SHA-256
    (or equals the Phase 3 literal `committed\\n` token). Stale/mismatched markers
    never promote an uncommitted/corrupted journal to committed.
    """
    marker = _committed_marker(journal_path)
    if not marker.is_file():
        return False
    try:
        mval = read(marker)
        jbytes = read(Path(journal_path))
    except (OSError, ValueError):
        return False
    if mval is None or jbytes is None:
        return False
    text = mval.decode('utf-8', 'replace').strip()
    if text == 'committed':
        return True
    return text == hashlib.sha256(jbytes).hexdigest()


def _clear_committed_marker(journal_path):
    _committed_marker(journal_path).unlink(missing_ok=True)


def journals():
    return sorted((xdg('STATE', '.local/state') / 'ventura-tokyo-night').glob('*.pending'))


def _orphaned_markers():
    state_dir = xdg('STATE', '.local/state') / 'ventura-tokyo-night'
    if not state_dir.is_dir():
        return []
    out = []
    for m in sorted(state_dir.glob('*.pending.committed')):
        jp = m.with_name(m.name.removesuffix('.committed'))
        if not jp.is_file() or not _has_valid_committed_marker(jp):
            out.append(m)
    return out


def _load_journal_rows(path):
    try:
        rows = json.loads(read(path))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, list) or len(row) != 5:
            return None
    return rows


def _chain_superseded_keys(idx, all_rows, target_rows):
    """Return `(chained, modern_superseded)` sets of `(kind, key)` for journal at `idx`.

    `chained`: a subsequent journal `j > idx` explicitly recorded `old_j == new_i`
    (or identical up to manual `@import` reordering), proving row `i`'s write landed
    before `j` began — even without a `.committed` marker.
    `modern_superseded`: a subsequent journal with a valid `.committed` marker
    touched `(kind, key)` (used for already-committed modern journals).
    """
    chained = set()
    modern_superseded = set()
    for kind, key, _old_enc, new_enc, _mode in target_rows:
        new_val = decode(new_enc)
        for jrows, jcommitted in all_rows[idx + 1:]:
            if jrows is None:
                continue
            for jkind, jkey, jold_enc, _jnew_enc, _jmode in jrows:
                if jkind != kind or jkey != key:
                    continue
                jold_val = decode(jold_enc)
                if jold_val == new_val or (kind == 'file' and _same_except_import_position(jold_val, new_val)):
                    chained.add((kind, key))
                if jcommitted:
                    modern_superseded.add((kind, key))
                break
            if (kind, key) in chained:
                break
    return chained, modern_superseded


def journal_state(path, all_journals=None, _parsed=None):
    """Conservatively classify a `.pending` journal without fabricating markers.

    Distinguishes:
      - 'complete': every row currently matches its recorded `new` value.
      - 'superseded': every non-current row is proven overwritten by a subsequent
        chained transaction (`old_j == new_i`) or modern committed transaction.
      - 'drifted': committed transaction whose file(s) were later edited externally.
      - 'reverted': every row currently matches its recorded `old` value.
      - 'incomplete': mixed `old` and (`new` or `chained`) without a valid
        `.committed` marker (genuinely interrupted mid-transaction).
      - 'ambiguous': legacy journal without a `.committed` marker whose current
        disk state cannot prove completion or failure (never blocks unrelated deploys).
      - 'unreadable': journal JSON or row structure is malformed.
    """
    all_j = all_journals if all_journals is not None else journals()
    rows = _load_journal_rows(path)
    if rows is None:
        return 'unreadable'
    if not rows:
        return 'complete'
    committed = _has_valid_committed_marker(path)
    if _parsed is None:
        _parsed = [(_load_journal_rows(jp), _has_valid_committed_marker(jp)) for jp in all_j]
    try:
        idx = all_j.index(path)
    except ValueError:
        idx = len(all_j) - 1
    chained, modern_superseded = _chain_superseded_keys(idx, _parsed, rows)

    saw_old = False
    saw_new = False
    saw_superseded = False
    saw_other = False
    for kind, key, old_enc, new_enc, _mode in rows:
        try:
            actual = current(kind, key)
        except (OSError, ValueError, subprocess.CalledProcessError):
            return 'ambiguous' if not committed else 'drifted'
        old_val, new_val = decode(old_enc), decode(new_enc)
        if actual == new_val or (kind == 'file' and _same_except_import_position(actual, new_val)):
            saw_new = True
        elif (kind, key) in chained or (committed and (kind, key) in modern_superseded):
            saw_superseded = True
        elif actual == old_val:
            saw_old = True
        else:
            saw_other = True
    if committed:
        if saw_other or saw_old:
            return 'drifted'
        if saw_superseded:
            return 'superseded'
        return 'complete'
    # Legacy journal without valid `.committed` marker: infer conservatively via chain proof.
    if saw_old and (saw_new or saw_superseded):
        return 'incomplete'
    if saw_other:
        return 'ambiguous'
    if saw_superseded:
        return 'superseded'
    if saw_new:
        return 'complete'
    return 'reverted'


def incomplete_journals():
    """Return `.pending` journals confirmed interrupted or unreadable."""
    all_j = journals()
    parsed = [(_load_journal_rows(jp), _has_valid_committed_marker(jp)) for jp in all_j]
    return [p for p in all_j if journal_state(p, all_j, parsed) in ('incomplete', 'unreadable')]


def journal_summary():
    """Return list of `(path, state)` for all `.pending` journals."""
    all_j = journals()
    parsed = [(_load_journal_rows(jp), _has_valid_committed_marker(jp)) for jp in all_j]
    return [(p, journal_state(p, all_j, parsed)) for p in all_j]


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
    if 'ventura-tokyo-night-jetbrains' in parts:
        return 'jetbrains-plugin'
    for target_id, uuid in SHELL_EXT_UUIDS.items():
        if uuid in parts:
            return target_id
    if 'shell-icons' in parts and 'ventura-tokyo-night' in parts:
        return 'gnome-shell-icons'
    if 'm3e-gnome' in parts and p.name == 'm3e-extensions.css':
        return 'm3e-extensions'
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


def _apply_one(kind, key, new, mode):
    if kind != 'file':
        if settings(kind, key, new) != new:
            raise ValueError(f'Failed to set {key}')
    elif new is None:
        Path(key).unlink(missing_ok=True)
    else:
        atomic(Path(key), new, mode)


def commit(changes, dry=False, backup=None, verbose=False, *, record_backup=True):
    """Apply planned operations as a recoverable multi-file transaction.

    Note: Individual file writes are atomic via os.replace(); multi-file commits
    are NOT filesystem-wide atomic. On an ordinary failure mid-batch, completed
    operations (including an in-flight op whose mutation landed before raising)
    are automatically reversed in reverse order without overwriting unexpected
    concurrent user modifications. If rollback itself fails, the `.pending`
    journal is preserved with explicit recovery diagnostics.
    """
    # Refuse new forward deployments while an interrupted transaction is unresolved.
    if backup is None and record_backup and changes and not dry:
        broken = incomplete_journals()
        if broken:
            names = ', '.join(str(p) for p in broken)
            raise RuntimeError(
                f'Incomplete transaction detected: {names}. '
                f'Inspect with `python3 main.py status` and recover with `python3 main.py restore` before applying new changes.'
            )
    # Pre-validate the complete operation plan before mutating any destination.
    for kind, key, old, new, mode in changes:
        if kind == 'file':
            check(Path(key))
        if current(kind, key) != old:
            raise ValueError(f'Changed since backup or preview: {key}')
    summarize_changes(changes, dry=dry, verbose=verbose)
    if dry:
        if changes:
            print(RELOAD_MESSAGES[reload_requirement(changes)])
        return
    if not changes:
        return

    journal_path = backup
    if journal_path is None and record_backup:
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        journal_path = xdg('STATE', '.local/state') / 'ventura-tokyo-night' / (stamp + '.pending')
        rows = [[k, p, encode(a), encode(b), m] for k, p, a, b, m in changes]
        atomic(journal_path, json.dumps(rows).encode())
        print('Backup', journal_path)

    applied = []
    in_flight = None
    try:
        for op in changes:
            kind, key, old, new, mode = op
            if current(kind, key) != old:
                raise ValueError(f'Concurrent edit: {key}')
            in_flight = op
            _apply_one(kind, key, new, mode)
            applied.append(op)
            in_flight = None
    except Exception as exc:
        rolled_back = 0
        rollback_errors = []
        to_revert = list(reversed(applied))
        # If the in-flight op actually mutated disk before raising, roll it back too.
        if in_flight is not None:
            ikind, ikey, iold, inew, imode = in_flight
            try:
                iactual = current(ikind, ikey)
                if iactual == inew:
                    to_revert.insert(0, in_flight)
                elif iactual != iold:
                    rollback_errors.append(f'{ikey}: skipped (concurrent modification detected on in-flight op)')
            except Exception as chk_exc:
                rollback_errors.append(f'{ikey}: in-flight state check failed ({chk_exc})')
        total_revert = len(to_revert)
        for kind, key, old, new, mode in to_revert:
            try:
                actual = current(kind, key)
                if actual != new:
                    rollback_errors.append(f'{key}: skipped (concurrent modification detected)')
                    continue
                _apply_one(kind, key, old, mode)
                rolled_back += 1
            except Exception as rb_exc:
                rollback_errors.append(f'{key}: rollback failed ({rb_exc})')
        if not rollback_errors and journal_path is not None and backup is None and record_backup:
            try:
                journal_path.rename(journal_path.with_suffix('.rolledback'))
            except OSError:
                pass
            raise RuntimeError(
                f'Deployment failed ({exc}). Automatically rolled back {rolled_back}/{total_revert} '
                f'completed operation(s); no changes remain applied.'
            ) from exc
        if rollback_errors:
            details = '; '.join(rollback_errors)
            jmsg = f' Recovery journal preserved at {journal_path}.' if journal_path else ''
            raise RuntimeError(
                f'Deployment failed ({exc}). Rolled back {rolled_back}/{total_revert} operation(s), '
                f'but rollback encountered errors: {details}.{jmsg} '
                f'Inspect with `python3 main.py status` and recover carefully with `python3 main.py restore`.'
            ) from exc
        raise

    if backup:
        _clear_committed_marker(backup)
        backup.rename(backup.with_suffix('.restored'))
    elif changes and not dry:
        if journal_path is not None and record_backup:
            try:
                _mark_committed(journal_path)
            except Exception as mk_exc:
                raise RuntimeError(
                    f'All {len(applied)} operation(s) were written, but recording the completion '
                    f'marker failed ({mk_exc}). Journal preserved at {journal_path}; inspect with '
                    f'`python3 main.py doctor -v` (do not blindly run restore unless needed).'
                ) from mk_exc
        mode = reload_requirement(changes)
        print(RELOAD_MESSAGES[mode])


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
            was_committed = _has_valid_committed_marker(path)
            atomic(path, json.dumps(remaining_rows).encode())
            if was_committed:
                _mark_committed(path)
    elif not dry:
        if remaining_rows:
            was_committed = _has_valid_committed_marker(path)
            atomic(path, json.dumps(remaining_rows).encode())
            if was_committed:
                _mark_committed(path)
        else:
            _clear_committed_marker(path)
            path.rename(path.with_suffix('.restored'))
