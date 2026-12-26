"""Read-only diagnostic health check (`python3 main.py doctor`).

Reuses the target registry, token validator, upstream verifier, deployment
journal classifier, JetBrains inspector, and compatibility metadata without
duplicating status logic or modifying any file/setting on the host.
"""
import hashlib
import shutil
import subprocess
from pathlib import Path

from adapters import QT_PLUGIN, render
from adapters.jetbrains import status as jetbrains_status
from adapters.registry import RELOAD_MESSAGES, REGISTRY, SPECS
from adapters.versions import describe_compatibility
from design import config
from deployment import IMPORT, MARK, _orphaned_markers, journal_summary, read, xdg
from theme.m3e.upstream import M3E_REFS, verify_upstream_repo
from theme.tokens import ROOT, load_tokens

SEVERITIES = ('OK', 'INFO', 'WARNING', 'ERROR', 'UNKNOWN', 'NOT APPLICABLE')


def _sha256(data):
    return hashlib.sha256(data).hexdigest()[:12]


class Report:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.items = []

    def add(self, severity, area, message, detail=None):
        self.items.append((severity, area, message, detail))

    def has_errors(self):
        return any(sev == 'ERROR' for sev, _, _, _ in self.items)

    def format(self):
        lines = []
        counts = {}
        for sev, area, msg, detail in self.items:
            counts[sev] = counts.get(sev, 0) + 1
            lines.append(f'[{sev:14s}] {area}: {msg}')
            if self.verbose and detail:
                for dline in (detail if isinstance(detail, (list, tuple)) else [detail]):
                    lines.append(f'                 {dline}')
        summary = ', '.join(f'{k}={counts[k]}' for k in SEVERITIES if counts.get(k))
        lines.append(f'Summary: {summary or "no checks run"}')
        return '\n'.join(lines)


def _check_config_and_tokens(rep):
    try:
        tokens = load_tokens()
        c = config()
        rep.add('OK', 'config', f'config.json and theme/tokens.json valid (schema v{tokens["schema_version"]})')
        return c, tokens
    except Exception as exc:
        rep.add('ERROR', 'config', f'Invalid configuration or tokens: {exc}')
        return None, None


def _check_upstream_refs(rep):
    for name, info in M3E_REFS.items():
        repo_dir = info['dir']
        sha = info['commit']
        try:
            verify_upstream_repo(repo_dir, name, sha)
            rep.add('OK', f'ref:{name}', f'Pinned checkout verified ({sha[:12]})', str(repo_dir))
        except FileNotFoundError:
            rep.add('ERROR', f'ref:{name}', f'Missing upstream checkout; run: sh tools/fetch_references.sh', str(repo_dir))
        except RuntimeError as exc:
            rep.add('WARNING', f'ref:{name}', str(exc), str(repo_dir))


def _check_tools(rep):
    for tool, role in (
        ('git', 'required for upstream bootstrap'),
        ('qmake6', 'optional: qt6-wayland build'),
        ('make', 'optional: qt6-wayland build'),
        ('gjs', 'optional: headless JS tests'),
        ('javac', 'optional: JetBrains/Swing compilation'),
        ('gnome-extensions', 'optional: extension enabled-state query'),
    ):
        path = shutil.which(tool)
        if path:
            rep.add('OK', f'tool:{tool}', 'available', path)
        else:
            sev = 'WARNING' if tool == 'git' else 'INFO'
            rep.add(sev, f'tool:{tool}', f'absent ({role})')


def _ext_enabled_state(uuid):
    cli = shutil.which('gnome-extensions')
    if not cli:
        return 'UNKNOWN', 'gnome-extensions CLI unavailable'
    try:
        res = subprocess.run([cli, 'info', uuid], capture_output=True, text=True, check=False)
    except OSError as exc:
        return 'UNKNOWN', str(exc)
    if res.returncode != 0:
        return 'INFO', 'not discovered in current GNOME Shell session'
    text = res.stdout
    for line in text.splitlines():
        if line.strip().startswith('State:'):
            state = line.split(':', 1)[1].strip()
            return ('OK' if state.upper() == 'ACTIVE' else 'INFO'), f'state={state}'
        if line.strip().startswith('Enabled:'):
            val = line.split(':', 1)[1].strip()
            return ('OK' if val.lower() == 'yes' else 'INFO'), f'enabled={val}'
    return 'UNKNOWN', 'could not parse gnome-extensions info output'


def _check_merged_css_import(path, rep, area):
    data = read(path)
    if data is None:
        rep.add('INFO', area, f'Not present ({path.name})')
        return
    if MARK in data and IMPORT in data:
        rep.add('OK', area, f'Managed @import intact in {path.name} (semantic check)', str(path))
    else:
        rep.add('WARNING', area, f'Managed @import missing or altered in {path.name}', str(path))


def _check_target(rep, c, target, output_dir):
    spec = REGISTRY[target]
    compat = describe_compatibility(target)
    if spec.suspended:
        rep.add('NOT APPLICABLE', f'target:{target}', 'SUSPENDED legacy target (excluded from normal deployment)', compat['tested'])
        return
    if spec.legacy:
        rep.add('NOT APPLICABLE', f'target:{target}', 'LEGACY target superseded by m3e-status-bar', compat['tested'])
        return

    rep.add('INFO', f'compat:{target}', f'evidence={compat["tier"]}', f'tested: {compat["tested"]} | expected: {compat["expected"]}')

    # Generated artifact health
    gen_dir = output_dir / target
    if not gen_dir.is_dir():
        rep.add('INFO', f'gen:{target}', f'Not generated ({gen_dir}); run: python3 main.py generate --target {target}')
        return
    try:
        expected = dict(render(c, target))
    except Exception as exc:
        rep.add('ERROR', f'gen:{target}', f'Generation failed: {exc}')
        return
    mismatched = []
    missing = []
    for rel, exp_bytes in expected.items():
        fpath = gen_dir / rel
        if not fpath.is_file():
            missing.append(rel)
        elif fpath.read_bytes() != exp_bytes:
            mismatched.append((rel, _sha256(exp_bytes), _sha256(fpath.read_bytes())))
    if missing or mismatched:
        details = [f'missing: {m}' for m in missing[:5]] + [f'diff: {r} exp={e} act={a}' for r, e, a in mismatched[:5]]
        rep.add('WARNING', f'gen:{target}', f'Stale/incomplete generated output ({len(missing)} missing, {len(mismatched)} changed)', details)
    else:
        rep.add('OK', f'gen:{target}', f'Generated artifacts match source ({len(expected)} file(s))', str(gen_dir))

    # Installation & runtime health
    data_home = xdg('DATA', '.local/share')
    config_home = xdg('CONFIG', '.config')
    if spec.family == 'gtk':
        v = target[-1]
        base = config_home / f'gtk-{v}.0'
        _check_merged_css_import(base / 'gtk.css', rep, f'install:{target}')
        btn = base / 'ventura-tokyo-night' / 'buttons.css'
        if btn.is_file():
            exp_btn = expected.get('buttons.css', b'')
            actual_btn = btn.read_bytes()
            if actual_btn == exp_btn:
                rep.add('OK', f'install:{target}', 'Installed buttons.css matches generated', f'sha256={_sha256(actual_btn)}')
            else:
                rep.add('WARNING', f'install:{target}', 'Installed buttons.css differs from generated', f'exp={_sha256(exp_btn)} act={_sha256(actual_btn)}')
            rep.add('UNKNOWN', f'runtime:{target}', f'Loaded app state unknown. {RELOAD_MESSAGES[spec.reload_mode]}')
        else:
            rep.add('INFO', f'install:{target}', 'Not installed')
    elif spec.family == 'shell':
        if target == 'gnome-shell':
            dest = data_home / spec.status_rel
            if dest.is_file():
                exp = expected.get('gnome-shell.css', b'')
                act = dest.read_bytes()
                sev = 'OK' if act == exp else 'WARNING'
                msg = 'Installed gnome-shell.css matches generated' if act == exp else 'Installed gnome-shell.css differs from generated'
                rep.add(sev, f'install:{target}', msg, f'exp={_sha256(exp)} act={_sha256(act)}')
                rep.add('UNKNOWN', f'runtime:{target}', f'Loaded stylesheet state unknown. {RELOAD_MESSAGES[spec.reload_mode]}')
            else:
                rep.add('INFO', f'install:{target}', 'Not installed')
        elif spec.extension_uuid:
            ext_dir = data_home / 'gnome-shell' / 'extensions' / spec.extension_uuid
            if ext_dir.is_dir():
                diffs = []
                for rel, exp_bytes in expected.items():
                    inst_path = (config_home / 'm3e-gnome' / 'm3e-extensions.css') if (target == 'm3e-extensions' and rel == 'm3e-extensions.css') else (ext_dir / rel)
                    if not inst_path.is_file() or inst_path.read_bytes() != exp_bytes:
                        diffs.append(rel)
                if diffs:
                    rep.add('WARNING', f'install:{target}', f'{len(diffs)} installed file(s) differ or missing', diffs[:6])
                else:
                    rep.add('OK', f'install:{target}', f'Installed files match generated ({len(expected)} file(s))', str(ext_dir))
                en_sev, en_msg = _ext_enabled_state(spec.extension_uuid)
                rep.add(en_sev, f'enabled:{target}', en_msg, spec.extension_uuid)
                rep.add('UNKNOWN', f'runtime:{target}', f'Loaded GJS module state cannot be verified from disk hashes. {RELOAD_MESSAGES[spec.reload_mode]}')
            else:
                rep.add('INFO', f'install:{target}', 'Not installed')
    elif target in QT_PLUGIN:
        so_path = Path.home() / '.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so'
        if so_path.is_file():
            rep.add('OK', f'install:{target}', 'Qt6 Wayland plugin binary present', str(so_path))
            rep.add('UNKNOWN', f'runtime:{target}', f'Loaded plugin state unknown. {RELOAD_MESSAGES[spec.reload_mode]}')
        else:
            rep.add('INFO', f'install:{target}', 'Not installed (optional)')
    elif target == 'jetbrains-plugin':
        jb = jetbrains_status(output_dir / 'jetbrains-plugin')
        if not jb['ides']:
            rep.add('INFO', f'install:{target}', 'No JetBrains Toolbox IDEs detected')
        for ide in jb['ides']:
            st = 'installed' if ide['installed'] else 'absent'
            rv = 'verified' if ide['runtime_verified'] else 'unverified'
            sev = 'OK' if (ide['installed'] and ide['enabled']) else 'INFO'
            rep.add(sev, f'install:jetbrains:{ide["slug"]}', f'{st} v={ide["installed_version"] or "-"} enabled={ide["enabled"]} compat={ide["compatible"]} {rv}')


def _check_recovery(rep):
    state_dir = xdg('STATE', '.local/state') / 'ventura-tokyo-night'
    rolled = sorted(state_dir.glob('*.rolledback')) if state_dir.is_dir() else []
    orphans = _orphaned_markers()
    summaries = journal_summary()
    if not summaries and not rolled and not orphans:
        rep.add('OK', 'recovery', 'No pending backups or interrupted transactions')
        return
    counts = {}
    for path, st in summaries:
        counts[st] = counts.get(st, 0) + 1
        if st == 'unreadable':
            rep.add('ERROR', 'recovery', f'Malformed journal: {path.name}. Inspect manually before removing or restoring.', str(path))
        elif st == 'incomplete':
            rep.add('ERROR', 'recovery', f'Confirmed interrupted transaction: {path.name}. Review with `python3 main.py restore --dry-run` before restoring.', str(path))
        elif st == 'drifted':
            rep.add('WARNING', 'recovery', f'Committed backup has external drift: {path.name} (review manual edits; do not blindly restore).', str(path))
        elif st == 'ambiguous':
            rep.add('WARNING', 'recovery', f'Ambiguous legacy journal (no completion marker): {path.name} (may be superseded or externally edited; do not blindly restore).', str(path))
    for m in orphans:
        rep.add('WARNING', 'recovery', f'Stale/orphaned completion marker ignored: {m.name}', str(m))
    if counts.get('complete'):
        rep.add('OK', 'recovery', f'{counts["complete"]} active completed backup(s) ready for restore')
    if counts.get('superseded'):
        rep.add('INFO', 'recovery', f'{counts["superseded"]} superseded historical backup(s) (verified via journal chain or later commit)')
    if counts.get('reverted'):
        rep.add('INFO', 'recovery', f'{counts["reverted"]} reverted legacy backup(s)')
    if counts.get('ambiguous'):
        rep.add('INFO', 'recovery', f'{counts["ambiguous"]} ambiguous historical journal(s) — preserved untouched; no automatic migration performed.')
    if rolled:
        rep.add('INFO', 'recovery', f'{len(rolled)} auto-rolled-back transaction record(s)')


def run_doctor(target=None, verbose=False, output_dir=None):
    """Run read-only diagnostics and return `(Report, exit_code)`."""
    if output_dir is None:
        output_dir = ROOT / 'generated'
    rep = Report(verbose=verbose)
    c, _tokens = _check_config_and_tokens(rep)
    _check_upstream_refs(rep)
    _check_tools(rep)
    if c is not None:
        targets = [target] if target else ['gtk3', 'gtk4', 'gnome-shell', 'm3e-status-bar', 'm3e-motion', 'm3e-extensions', 'qt6-wayland', 'jetbrains-plugin', 'gnome-shell-icons', 'gnome-shell-ext']
        for t in targets:
            if t in REGISTRY:
                _check_target(rep, c, t, output_dir)
    _check_recovery(rep)
    return rep, (1 if rep.has_errors() else 0)
