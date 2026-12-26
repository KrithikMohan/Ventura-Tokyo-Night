"""Phase 1 engineering reliability regression and fault-injection tests.

Covers:
  - F-03: Recoverable multi-file deployment transactions & rollback guards
  - F-02: Scoped JetBrains target identification & multi-target restoration
  - F-16: Quarantine of legacy/suspended GNOME Shell targets
  - F-01/F-14: Authoritative M3E_REFS verification (missing, wrong SHA, dirty)
  - F-05: Qt6 rebuild.sh repo-root resolution from any cwd or generated layout
  - F-12: JetBrains build script integrity check + curl timeout/retry flags
  - F-08: Hardened battery.js percentage guards and actor-destroy lifecycle
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import deployment
import main
from adapters import LEGACY_TARGETS, SUSPENDED_TARGETS, jetbrains
from design import ROOT
from theme import m3e_compiler


class Phase1ReliabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'generated'
        self.env = {
            'HOME': str(self.root),
            'XDG_CONFIG_HOME': str(self.root / 'config'),
            'XDG_DATA_HOME': str(self.root / 'data'),
            'XDG_STATE_HOME': str(self.root / 'state'),
            'GSETTINGS_BACKEND': 'memory',
            'DBUS_SESSION_BUS_ADDRESS': 'disabled:',
        }
        for p in (patch.dict(os.environ, self.env, clear=True), patch.object(main, 'OUTPUT', self.out)):
            p.start()
            self.addCleanup(p.stop)

    def _cli(self, *args):
        buf = io.StringIO()
        with patch.object(sys, 'argv', ['main.py', *args]), contextlib.redirect_stdout(buf):
            main.run()
        return buf.getvalue()

    def _state_dir(self):
        return self.root / 'state' / 'ventura-tokyo-night'

    # ── F-03: Recoverable deployment transactions ─────────────────────────────

    def test_f03_prevalidation_rejects_before_any_mutation(self):
        f1 = self.root / 'a.txt'
        f2 = self.root / 'b.txt'
        f2.write_bytes(b'modified-on-disk')
        changes = [
            ('file', str(f1), None, b'new-a', 0o600),
            ('file', str(f2), b'stale-expected', b'new-b', 0o600),
        ]
        with self.assertRaisesRegex(ValueError, 'Changed since backup'):
            deployment.commit(changes)
        self.assertFalse(f1.exists())
        self.assertEqual(f2.read_bytes(), b'modified-on-disk')
        self.assertFalse(deployment.journals())

    def test_f03_fail_first_op_rolls_back_cleanly(self):
        f1 = self.root / 'first.txt'
        changes = [('file', str(f1), None, b'hello', 0o600)]
        real_atomic = deployment.atomic

        def fail_first(path, data, mode=0o600):
            if Path(path) == f1:
                raise OSError('disk full on first op')
            real_atomic(path, data, mode)

        with patch.object(deployment, 'atomic', fail_first):
            with self.assertRaisesRegex(RuntimeError, 'Automatically rolled back 0/0'):
                deployment.commit(changes)
        self.assertFalse(f1.exists())
        self.assertFalse(deployment.journals())
        self.assertEqual(len(list(self._state_dir().glob('*.rolledback'))), 1)

    def test_f03_mid_batch_mixed_ops_reverse_rollback(self):
        f_create = self.root / 'create.txt'
        f_replace = self.root / 'replace.txt'
        f_merge = self.root / 'gtk.css'
        f_remove = self.root / 'remove.txt'
        f_boom = self.root / 'boom.txt'

        f_replace.write_bytes(b'old-replace')
        f_merge.write_bytes(b'/* old */\n')
        f_remove.write_bytes(b'old-remove')

        changes = [
            ('file', str(f_create), None, b'new-create', 0o600),
            ('file', str(f_replace), b'old-replace', b'new-replace', 0o600),
            ('file', str(f_merge), b'/* old */\n', b'/* old */\n/* new */\n', 0o644),
            ('file', str(f_remove), b'old-remove', None, 0o600),
            ('file', str(f_boom), None, b'never', 0o600),
        ]
        real_atomic = deployment.atomic

        def fail_boom(path, data, mode=0o600):
            if Path(path) == f_boom:
                raise OSError('simulated failure on op 5')
            real_atomic(path, data, mode)

        with patch.object(deployment, 'atomic', fail_boom):
            with self.assertRaisesRegex(RuntimeError, 'Automatically rolled back 4/4'):
                deployment.commit(changes)

        self.assertFalse(f_create.exists())
        self.assertEqual(f_replace.read_bytes(), b'old-replace')
        self.assertEqual(f_merge.read_bytes(), b'/* old */\n')
        self.assertEqual(f_remove.read_bytes(), b'old-remove')
        self.assertFalse(f_boom.exists())
        self.assertFalse(deployment.journals())
        self.assertEqual(len(list(self._state_dir().glob('*.rolledback'))), 1)

    def test_f03_rollback_skips_concurrent_user_edit_and_keeps_journal(self):
        f1 = self.root / 'one.txt'
        f2 = self.root / 'two.txt'
        f3 = self.root / 'three.txt'
        f1.write_bytes(b'orig-1')
        f2.write_bytes(b'orig-2')

        changes = [
            ('file', str(f1), b'orig-1', b'new-1', 0o600),
            ('file', str(f2), b'orig-2', b'new-2', 0o600),
            ('file', str(f3), None, b'new-3', 0o600),
        ]
        real_atomic = deployment.atomic

        def fail_with_concurrent_edit(path, data, mode=0o600):
            if Path(path) == f3:
                # User edits f1 concurrently right before f3 fails.
                f1.write_bytes(b'user-concurrent-edit')
                raise OSError('boom on f3')
            real_atomic(path, data, mode)

        with patch.object(deployment, 'atomic', fail_with_concurrent_edit):
            with self.assertRaisesRegex(RuntimeError, 'concurrent modification detected') as ctx:
                deployment.commit(changes)
        self.assertIn('Recovery journal preserved', str(ctx.exception))
        # f2 was safely rolled back; f1 was NOT clobbered.
        self.assertEqual(f1.read_bytes(), b'user-concurrent-edit')
        self.assertEqual(f2.read_bytes(), b'orig-2')
        self.assertEqual(len(deployment.journals()), 1)

    def test_f03_rollback_io_error_preserves_pending_journal(self):
        f1 = self.root / 'one.txt'
        f2 = self.root / 'two.txt'
        f1.write_bytes(b'orig-1')
        changes = [
            ('file', str(f1), b'orig-1', b'new-1', 0o600),
            ('file', str(f2), None, b'new-2', 0o600),
        ]
        real_atomic = deployment.atomic

        def fail_forward_and_rollback(path, data, mode=0o600):
            if Path(path) == f2:
                raise OSError('forward fail')
            if Path(path) == f1 and data == b'orig-1':
                raise OSError('rollback I/O fail')
            real_atomic(path, data, mode)

        with patch.object(deployment, 'atomic', fail_forward_and_rollback):
            with self.assertRaisesRegex(RuntimeError, 'rollback failed') as ctx:
                deployment.commit(changes)
        self.assertIn('Recovery journal preserved', str(ctx.exception))
        self.assertEqual(len(deployment.journals()), 1)

    def test_f03_interrupted_pending_journal_recovers_via_restore(self):
        f1 = self.root / 'one.txt'
        f2 = self.root / 'two.txt'
        f1.write_bytes(b'new-1')  # op 1 finished before hard crash
        # f2 never got written before crash
        journal = self._state_dir() / '20261225T000000.000000Z.pending'
        rows = [
            ['file', str(f1), deployment.encode(b'orig-1'), deployment.encode(b'new-1'), 0o600],
            ['file', str(f2), None, deployment.encode(b'new-2'), 0o600],
        ]
        deployment.atomic(journal, json.dumps(rows).encode())
        # Restore handles already-at-old f2 and rolls back f1.
        deployment.restore()
        self.assertEqual(f1.read_bytes(), b'orig-1')
        self.assertFalse(f2.exists())
        self.assertFalse(deployment.journals())

    # ── F-02: Scoped JetBrains target identification & restore ───────────────

    def test_f02_group_label_and_multitarget_restore(self):
        jb_file = self.root / 'data/JetBrains/PyCharm2026.3/ventura-tokyo-night-jetbrains/lib/plugin.jar'
        gtk_file = self.root / 'config/gtk-4.0/ventura-tokyo-night/buttons.css'
        ff_file = self.root / 'ff/ventura-tokyo-night/buttons.css'

        self.assertEqual(deployment._group_label('file', str(jb_file)), 'jetbrains-plugin')
        self.assertNotEqual(deployment._group_label('file', str(gtk_file)), 'jetbrains-plugin')
        self.assertNotEqual(deployment._group_label('file', str(ff_file)), 'jetbrains-plugin')

        gtk_file.parent.mkdir(parents=True, exist_ok=True)
        ff_file.parent.mkdir(parents=True, exist_ok=True)
        gtk_file.write_bytes(b'old-gtk')
        ff_file.write_bytes(b'old-ff')

        deployment.commit([
            ('file', str(jb_file), None, b'jar-v1', 0o644),
            ('file', str(gtk_file), b'old-gtk', b'new-gtk', 0o644),
            ('file', str(ff_file), b'old-ff', b'new-ff', 0o644),
        ])

        # `jetbrains restore` must restore ONLY jetbrains-plugin.
        self._cli('jetbrains', 'restore')
        self.assertFalse(jb_file.exists())
        self.assertEqual(gtk_file.read_bytes(), b'new-gtk')
        self.assertEqual(ff_file.read_bytes(), b'new-ff')
        self.assertEqual(len(deployment.journals()), 1)

        # Remaining targets can still be restored cleanly afterwards.
        self._cli('jetbrains', 'restore', '--all')
        self.assertEqual(gtk_file.read_bytes(), b'old-gtk')
        self.assertEqual(ff_file.read_bytes(), b'old-ff')
        self.assertFalse(deployment.journals())

    # ── F-16: Legacy & suspended target quarantine ───────────────────────────

    def test_f16_quarantine_excludes_legacy_and_blocks_suspended_apply(self):
        listing = self._cli('list-targets')
        self.assertIn('[SUSPENDED]', listing)
        self.assertIn('[LEGACY]', listing)

        with patch.object(main, 'render', return_value=[('ok.txt', b'ok')]) as mock_render:
            self._cli('generate', '--all')
            rendered_targets = {call.args[1] for call in mock_render.call_args_list}
        for legacy in LEGACY_TARGETS:
            self.assertNotIn(legacy, rendered_targets)
        self.assertIn('gnome-shell', rendered_targets)

        for susp in SUSPENDED_TARGETS:
            with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()) as err:
                self._cli('apply', '--target', susp)
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn('SUSPENDED', err.getvalue())

        # Historical restore for suspended extension still works.
        ext_file = self.root / 'data/gnome-shell/extensions/ventura-tokyo-night-shell@krithikmohan.github.io/extension.js'
        deployment.commit([('file', str(ext_file), None, b'legacy-js', 0o644)])
        self._cli('restore', '--target', 'gnome-shell-ext')
        self.assertFalse(ext_file.exists())

    # ── F-01 / F-14: Upstream reference SHA/dirty verification ───────────────

    def test_f01_f14_verify_upstream_repo_rejects_missing_wrong_sha_and_dirty(self):
        missing = self.root / 'does-not-exist'
        with self.assertRaisesRegex(FileNotFoundError, 'fetch_references.sh'):
            m3e_compiler._verify_upstream_repo(missing, 'gnome-shell', 'deadbeef')

        repo = self.root / 'fake-m3e'
        repo.mkdir()
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        subprocess.run(['git', '-C', str(repo), 'config', 'user.email', 'test@example.com'], check=True)
        subprocess.run(['git', '-C', str(repo), 'config', 'user.name', 'Test'], check=True)
        (repo / 'README.md').write_text('hello\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(repo), 'add', 'README.md'], check=True)
        subprocess.run(['git', '-C', str(repo), 'commit', '-q', '-m', 'init'], check=True)
        sha = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()

        # Exact clean SHA passes.
        m3e_compiler._verify_upstream_repo(repo, 'gnome-shell', sha)

        # Mismatched SHA rejected.
        with self.assertRaisesRegex(RuntimeError, 'expected pinned'):
            m3e_compiler._verify_upstream_repo(repo, 'gnome-shell', '0' * 40)

        # Explicit opt-in bypass works.
        with patch.dict(os.environ, {'VENTURA_ALLOW_UNVERIFIED_REFS': '1'}):
            m3e_compiler._verify_upstream_repo(repo, 'gnome-shell', '0' * 40)

        # Dirty checkout rejected.
        (repo / 'README.md').write_text('dirty\n', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'uncommitted local modifications'):
            m3e_compiler._verify_upstream_repo(repo, 'gnome-shell', sha)

    # ── F-05: Qt6 rebuild.sh repo-root resolution ────────────────────────────

    def test_f05_qt_rebuild_resolves_repo_root_from_any_cwd_and_layout(self):
        fake_repo = self.root / 'repo'
        tpl_dir = fake_repo / 'templates' / 'qt-wayland-plugin'
        gen_dir = fake_repo / 'generated' / 'qt6-wayland' / 'src'
        tpl_dir.mkdir(parents=True)
        gen_dir.mkdir(parents=True)
        (fake_repo / 'main.py').write_text('# stub\n', encoding='utf-8')

        src_script = ROOT / 'templates' / 'qt-wayland-plugin' / 'rebuild.sh'
        for dest in (tpl_dir / 'rebuild.sh', gen_dir / 'rebuild.sh'):
            shutil.copy2(src_script, dest)
            dest.chmod(0o755)

        log_file = self.root / 'calls.log'
        fake_bin = self.root / 'bin'
        fake_bin.mkdir()
        stub_py = fake_bin / 'python3'
        stub_py.write_text(f'#!/bin/sh\necho "$PWD|$*" >> "{log_file}"\n', encoding='utf-8')
        stub_py.chmod(0o755)
        env = {'PATH': f'{fake_bin}:{os.environ.get("PATH", "/usr/bin:/bin")}', 'HOME': str(self.root)}

        for script in (tpl_dir / 'rebuild.sh', gen_dir / 'rebuild.sh'):
            log_file.unlink(missing_ok=True)
            subprocess.run(['sh', str(script)], cwd=str(self.root), env=env, check=True)
            lines = log_file.read_text(encoding='utf-8').splitlines()
            self.assertEqual(lines, [f'{fake_repo}|main.py generate --target qt6-wayland'])

    # ── F-12: JetBrains build script integrity & curl hardening ──────────────

    def test_f12_build_script_curl_hardening_and_tamper_rejection(self):
        tpl = ROOT / 'templates' / 'jetbrains-plugin' / 'build-with-jbr.sh'
        txt = tpl.read_text(encoding='utf-8')
        self.assertIn('--connect-timeout 15', txt)
        self.assertIn('--max-time 180', txt)
        self.assertIn('--retry 3', txt)
        self.assertIn('--retry-delay 2', txt)
        self.assertIn('sha256sum', txt)

        plugin_dir = self.root / 'jb-plugin'
        plugin_dir.mkdir()
        (plugin_dir / 'build-with-jbr.sh').write_text('#!/bin/sh\necho tampered\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'differs from trusted template'):
            jetbrains.build_plugin(plugin_dir, template_script=tpl)

    # ── F-08: Hardened battery.js numeric & actor-destroy lifecycle ──────────

    def test_f08_battery_patch_numeric_guards_and_destroy_lifecycle(self):
        src = m3e_compiler.M3E_EXT_REPO / 'extensions' / 'status-bar@maximeallanic.github.io' / 'battery.js'
        if not src.is_file():
            self.skipTest('m3e-gnome-extensions reference checkout absent')
        patched = m3e_compiler._patch_status_bar_battery(src.read_text(encoding='utf-8'))
        self.assertIn('Number.isFinite(num)', patched)
        self.assertIn("'--'", patched)
        self.assertIn('powerToggleAlive', patched)
        self.assertIn('batteryAlive', patched)
        self.assertIn('qsBatteryAlive', patched)

        gjs = shutil.which('gjs')
        if not gjs:
            self.skipTest('gjs unavailable')

        # Exercise the real patched refresh() and disable() logic in headless GJS.
        harness = self.root / 'test_battery.mjs'
        stripped = (
            patched
            .replace("import Clutter from 'gi://Clutter';", 'const Clutter = {ActorAlign: {CENTER: 1}};')
            .replace("import GObject from 'gi://GObject';", 'const GObject = {registerClass: (_meta, c) => c};')
            .replace("import St from 'gi://St';", '''
class FakeWidget {
    constructor(...args) {
        this._handlers = new Map();
        this._nextId = 1;
        this._classes = new Set();
        this._child = null;
        this.destroyed = false;
        this.visible = true;
        this.relayouts = 0;
        this.repaints = 0;
        if (this._init) this._init(...args);
    }
    _init(props = {}) {
        this.props = props;
    }
    connect(sig, fn) {
        const id = this._nextId++;
        this._handlers.set(id, {sig, fn});
        return id;
    }
    disconnect(id) {
        if (this.destroyed) throw new Error('Disconnected on destroyed actor');
        this._handlers.delete(id);
    }
    emit(sig) {
        for (const h of [...this._handlers.values()]) if (h.sig === sig) h.fn();
    }
    destroy() {
        if (this.destroyed) throw new Error('Double destroy');
        this.emit('destroy');
        this.destroyed = true;
        this._handlers.clear();
    }
    add_style_class_name(c) { this._classes.add(c); }
    remove_style_class_name(c) { this._classes.delete(c); }
    get_child() { return this._child; }
    set_child(c) { this._child = c; }
    queue_relayout() { this.relayouts++; }
    queue_repaint() { this.repaints++; }
    show() { this.visible = true; }
    hide() { this.visible = false; }
    get_theme_node() { return {get_length: () => 15, get_color: () => ({red: 0, green: 0, blue: 0, alpha: 255})}; }
}
const St = {DrawingArea: FakeWidget};
''')
            .replace("import UPower from 'gi://UPowerGlib';", 'const UPower = {Client: {new_async: () => {}}};')
            .replace("import Gio from 'gi://Gio';", 'const Gio = {Cancellable: class {}, IOErrorEnum: {CANCELLED: 19}};')
            .replace("import Pango from 'gi://Pango';", 'const Pango = {SCALE: 1024};')
            .replace("import PangoCairo from 'gi://PangoCairo';", 'const PangoCairo = {};')
            .replace("import Rsvg from 'gi://Rsvg';", 'const Rsvg = {};')
            .replace("import cairo from 'cairo';", 'const cairo = {};')
            .replace("import {whenIndicator} from './quick-settings.js';", 'const whenIndicator = () => () => {};')
        )
        # Re-export internal helpers by appending test driver.
        harness.write_text(stripped + '''
function assertEq(actual, expected, msg) {
    if (actual !== expected)
        throw new Error(`${msg}: expected ${expected}, got ${actual}`);
}

const b = new Battery('status-bar-battery');
b._percentage = undefined;
b._plugged = undefined;

for (const [input, plugged, expPct, expPlug] of [
    [NaN, false, null, false],
    [Infinity, false, null, false],
    [-Infinity, true, null, true],
    ['oops', false, null, false],
    [undefined, false, null, false],
    [-5, false, 0, false],
    [0, false, 0, false],
    [20, false, 20, false],
    [21, false, 21, false],
    [57.4, false, 57, false],
    [15, true, 15, true],
    [100, false, 100, false],
    [150, false, 100, false],
]) {
    b.refresh(input, plugged);
    assertEq(b._percentage, expPct, `pct(${String(input)})`);
    assertEq(b._plugged, expPlug, `plugged(${String(input)})`);
}

// Change-gating: repeated identical refresh must not trigger extra repaint.
const beforeRepaints = b.repaints;
b.refresh(100, false);
assertEq(b.repaints, beforeRepaints, 'redundant refresh must skip repaint');

// Destroy lifecycle: simulate powerToggle destroyed before disable().
const origChild = new St.DrawingArea();
const powerToggle = new St.DrawingArea();
powerToggle.set_child(origChild);
powerToggle._proxy = new St.DrawingArea();
powerToggle._proxy.Percentage = 57;
const system = new St.DrawingArea();
system._systemItem = {powerToggle};
system._indicator = new St.DrawingArea();
system._percentageLabel = new St.DrawingArea();
system.add_child = (c) => { system._added = c; };
system._sync = () => {};
system._syncIndicatorsVisible = () => {};
const client = new St.DrawingArea();
client.on_battery = true;

install(system, client);
assertEq(system._added._percentage, 57, 'top-bar initial pct');
assertEq(powerToggle.get_child()._percentage, 57, 'qs initial pct');
powerToggle._proxy.Percentage = NaN;
apply();
assertEq(system._added._percentage, null, 'NaN fallback top-bar');
assertEq(powerToggle.get_child()._percentage, null, 'NaN fallback qs');

// Cycle 1: normal disable restores origChild cleanly.
disable();
assertEq(powerToggle.get_child(), origChild, 'origChild restored');
assertEq(powerToggle._classes.has('ventura-qs-battery-btn'), false, 'class removed');

// Cycle 2: powerToggle destroyed before disable() must not throw or double-disconnect.
install(system, client);
powerToggle.destroy();
disable();
if (state !== null) throw new Error('state not cleared after destroy teardown');
print('BATTERY_GJS_OK');
''', encoding='utf-8')
        res = subprocess.run([gjs, '-m', str(harness)], capture_output=True, text=True)
        if res.returncode != 0:
            self.fail(f'GJS battery test failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}')
        self.assertIn('BATTERY_GJS_OK', res.stdout)


if __name__ == '__main__':
    unittest.main()
