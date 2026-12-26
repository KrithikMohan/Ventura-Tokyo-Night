"""Phase 3 tests: journal lifecycle, doctor diagnostics, reload, compat, and GJS behavior."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import deployment
import doctor
from adapters import render
from adapters.registry import SHELL_EXT_UUIDS, reload_requirement
from adapters.versions import compatible, describe_compatibility
from design import config
from theme.m3e import patches
from theme.m3e.upstream import M3E_EXT_REPO, M3E_EXT_UUIDS
from theme.tokens import ROOT


def _commit_quiet(*args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return deployment.commit(*args, **kwargs)


class Phase3DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {
            'HOME': str(self.root),
            'XDG_CONFIG_HOME': str(self.root / 'config'),
            'XDG_DATA_HOME': str(self.root / 'data'),
            'XDG_STATE_HOME': str(self.root / 'state'),
        }
        p = patch.dict(os.environ, self.env, clear=True)
        p.start()
        self.addCleanup(p.stop)

    # ── Section 0: Transaction journal lifecycle ─────────────────────────────

    def test_superseded_transactions_do_not_block_later_deployments(self):
        f = self.root / 'file.txt'
        f.write_bytes(b'A')
        _commit_quiet([('file', str(f), b'A', b'B', 0o600)])
        tx1 = deployment.journals()[0]
        self.assertEqual(deployment.journal_state(tx1), 'complete')

        _commit_quiet([('file', str(f), b'B', b'C', 0o600)])
        tx2 = deployment.journals()[1]
        self.assertEqual(deployment.journal_state(tx1), 'superseded')
        self.assertEqual(deployment.journal_state(tx2), 'complete')
        self.assertEqual(deployment.incomplete_journals(), [])

        # Transaction 3 (C -> D) must succeed cleanly!
        _commit_quiet([('file', str(f), b'C', b'D', 0o600)])
        self.assertEqual(f.read_bytes(), b'D')
        self.assertEqual(deployment.journal_state(tx1), 'superseded')
        self.assertEqual(deployment.journal_state(tx2), 'superseded')

    def test_overlapping_transactions_and_manual_edit_drift(self):
        a = self.root / 'a.txt'
        b = self.root / 'b.txt'
        c = self.root / 'c.txt'
        a.write_bytes(b'a0')
        b.write_bytes(b'b0')
        c.write_bytes(b'c0')

        _commit_quiet([
            ('file', str(a), b'a0', b'a1', 0o600),
            ('file', str(b), b'b0', b'b1', 0o600),
        ])
        _commit_quiet([
            ('file', str(b), b'b1', b'b2', 0o600),
            ('file', str(c), b'c0', b'c1', 0o600),
        ])
        tx1, tx2 = deployment.journals()
        self.assertEqual(deployment.journal_state(tx1), 'superseded')
        self.assertEqual(deployment.journal_state(tx2), 'complete')

        # Legitimate manual edit on a committed file -> 'drifted', NOT 'incomplete'.
        a.write_bytes(b'user-custom-a')
        self.assertEqual(deployment.journal_state(tx1), 'drifted')
        self.assertEqual(deployment.incomplete_journals(), [])

    def test_interrupted_tx_after_committed_tx_blocks_until_recovered(self):
        a = self.root / 'a.txt'
        b = self.root / 'b.txt'
        c = self.root / 'c.txt'
        a.write_bytes(b'a0')
        _commit_quiet([('file', str(a), b'a0', b'a1', 0o600)])
        tx1 = deployment.journals()[0]

        # Simulate interrupted pre-commit journal (no .committed marker, mixed states).
        b.write_bytes(b'b1')  # wrote b, never wrote c
        tx2 = self.root / 'state/ventura-tokyo-night/20990101T000000.000000Z.pending'
        rows = [
            ['file', str(b), None, deployment.encode(b'b1'), 0o600],
            ['file', str(c), None, deployment.encode(b'c1'), 0o600],
        ]
        deployment.atomic(tx2, json.dumps(rows).encode())
        self.assertEqual(deployment.journal_state(tx1), 'complete')
        self.assertEqual(deployment.journal_state(tx2), 'incomplete')
        self.assertEqual(deployment.incomplete_journals(), [tx2])

        with self.assertRaisesRegex(RuntimeError, 'Incomplete transaction detected'):
            _commit_quiet([('file', str(self.root / 'd.txt'), None, b'd1', 0o600)])

        with contextlib.redirect_stdout(io.StringIO()):
            deployment.restore()
        self.assertFalse(b.exists())
        self.assertEqual(a.read_bytes(), b'a1')
        self.assertEqual(deployment.incomplete_journals(), [])

    def test_legacy_pre_phase1_journal_classification(self):
        f1 = self.root / 'l1.txt'
        f2 = self.root / 'l2.txt'
        sdir = self.root / 'state/ventura-tokyo-night'
        rows = [
            ['file', str(f1), deployment.encode(b'old1'), deployment.encode(b'new1'), 0o600],
            ['file', str(f2), deployment.encode(b'old2'), deployment.encode(b'new2'), 0o600],
        ]
        jp = sdir / '20250101T000000.000000Z.pending'
        deployment.atomic(jp, json.dumps(rows).encode())

        f1.write_bytes(b'new1')
        f2.write_bytes(b'new2')
        self.assertEqual(deployment.journal_state(jp), 'complete')

        f1.write_bytes(b'old1')
        f2.write_bytes(b'old2')
        self.assertEqual(deployment.journal_state(jp), 'reverted')

        f1.write_bytes(b'new1')
        self.assertEqual(deployment.journal_state(jp), 'incomplete')

    # ── Registry UUID ownership ──────────────────────────────────────────────

    def test_registry_shares_upstream_m3e_uuids(self):
        for k, uuid in M3E_EXT_UUIDS.items():
            self.assertEqual(SHELL_EXT_UUIDS[k], uuid)

    # ── Reload requirement reporting (all artifact types + dry-run) ──────────

    def test_reload_matrix_and_dry_run_output(self):
        cases = [
            ([('layout', 'button-layout', b'', b'', None)], 'none'),
            ([('file', '/u/.local/share/themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css', None, b'', 0o644)], 'stylesheet'),
            ([('file', '/u/.config/m3e-gnome/m3e-extensions.css', None, b'', 0o644)], 'stylesheet'),
            ([('file', '/u/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/stylesheet.css', None, b'', 0o644)], 'extension-reload'),
            ([('file', '/u/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/metadata.json', None, b'', 0o644)], 'session-restart'),
            ([('file', '/u/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/battery.js', None, b'', 0o644)], 'session-restart'),
            ([('file', '/u/.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so', None, b'', 0o755)], 'app-restart'),
            ([('file', '/u/.config/environment.d/60-ventura-tokyo-night-qt.conf', None, b'', 0o644)], 'session-restart'),
            ([('file', '/u/.config/gtk-4.0/ventura-tokyo-night/buttons.css', None, b'', 0o644)], 'app-restart'),
            ([('file', '/u/.mozilla/firefox/p/chrome/userChrome.css', None, b'', 0o644)], 'app-restart'),
            ([('file', '/u/.local/share/JetBrains/PyCharm/ventura-tokyo-night-jetbrains/lib/p.jar', None, b'', 0o644)], 'app-restart'),
        ]
        for ops, expected in cases:
            self.assertEqual(reload_requirement(ops), expected, ops)

        # Mixed set reports highest required reload level.
        mixed = cases[1][0] + cases[3][0] + cases[5][0]
        self.assertEqual(reload_requirement(mixed), 'session-restart')

        # Dry-run output prints reload guidance without mutating disk.
        buf = io.StringIO()
        p = self.root / 'dry.css'
        with contextlib.redirect_stdout(buf):
            deployment.commit([('file', str(p), None, b'x', 0o644)], dry=True)
        self.assertIn('Reload:', buf.getvalue())
        self.assertFalse(p.exists())

    # ── Compatibility evidence tiers (F-20) ──────────────────────────────────

    def test_compatibility_evidence_tiers(self):
        self.assertEqual(describe_compatibility('gtk4')['tier'], 'live-verified')
        self.assertEqual(describe_compatibility('m3e-status-bar')['tier'], 'isolated-verified')
        self.assertEqual(describe_compatibility('obsidian')['tier'], 'build-verified')
        self.assertEqual(describe_compatibility('thunderbird')['tier'], 'expected-unverified')
        self.assertEqual(describe_compatibility('gnome-shell-ext')['tier'], 'unsupported')
        self.assertTrue(compatible('gnome-shell', '51.2'))
        self.assertFalse(compatible('gnome-shell', '46.0'))

    # ── doctor command (healthy, degraded, failed, semantic checks) ──────────

    def test_doctor_healthy_degraded_and_failed_scenarios(self):
        out = self.root / 'generated'
        c = config()
        for rel, data in render(c, 'gtk4'):
            deployment.atomic(out / 'gtk4' / rel, data, 0o644)

        # Semantic check: user-owned gtk.css with custom comments + managed @import passes!
        gtk_dir = self.root / 'config/gtk-4.0'
        deployment.atomic(gtk_dir / 'gtk.css', b'/* user */\n' + deployment.IMPORT + b'/* more */\n', 0o644)
        exp_btn = dict(render(c, 'gtk4'))['buttons.css']
        deployment.atomic(gtk_dir / 'ventura-tokyo-night/buttons.css', exp_btn, 0o644)

        rep, code = doctor.run_doctor(target='gtk4', verbose=True, output_dir=out)
        self.assertEqual(code, 0)
        text = rep.format()
        self.assertIn('[OK', text)
        self.assertIn('semantic check', text)
        self.assertIn('[UNKNOWN', text)

        # Degraded: external modification to managed buttons.css -> WARNING (exit 0).
        deployment.atomic(gtk_dir / 'ventura-tokyo-night/buttons.css', b'edited', 0o644)
        rep_deg, code_deg = doctor.run_doctor(target='gtk4', verbose=True, output_dir=out)
        self.assertEqual(code_deg, 0)
        self.assertIn('differs from generated', rep_deg.format())

        # Optional suspended target -> NOT APPLICABLE, never ERROR.
        rep_susp, code_susp = doctor.run_doctor(target='gnome-shell-ext', output_dir=out)
        self.assertEqual(code_susp, 0)
        self.assertIn('NOT APPLICABLE', rep_susp.format())

        # Failed: incomplete transaction -> ERROR (exit 1).
        tx = self.root / 'state/ventura-tokyo-night/20990102T000000.000000Z.pending'
        deployment.atomic(tx, b'not-valid-json')
        rep_fail, code_fail = doctor.run_doctor(target='gtk4', output_dir=out)
        self.assertEqual(code_fail, 1)
        self.assertIn('Malformed journal', rep_fail.format())

    # ── GJS runtime behavioral tests: semantic-accents.js & battery style ────

    def test_gjs_semantic_accents_lifecycle_and_cleanup(self):
        gjs = shutil.which('gjs')
        if not gjs:
            self.skipTest('gjs unavailable')
        src = (ROOT / 'theme/shell/js/semantic-accents.js').read_text(encoding='utf-8')
        harness = self.root / 'test_semantic_accents.mjs'
        harness.write_text(
            src.replace(
                "import * as Main from 'resource:///org/gnome/shell/ui/main.js';",
                '''
class Actor {
    constructor(name, iconName = '', hasMenu = false) {
        this._name = name;
        Object.defineProperty(this, 'constructor', {value: {name}});
        this.iconName = iconName;
        this.classes = new Set();
        this.handlers = new Map();
        this.nextId = 1;
        this.menu = hasMenu ? {box: new Actor(name + 'MenuBox')} : null;
    }
    add_style_class_name(c) { this.classes.add(c); }
    remove_style_class_name(c) { this.classes.delete(c); }
    connect(sig, fn) {
        const id = this.nextId++;
        this.handlers.set(id, {sig, fn});
        return id;
    }
    disconnect(id) { this.handlers.delete(id); }
    emit(sig, ...args) {
        for (const h of [...this.handlers.values()]) if (h.sig === sig) h.fn(this, ...args);
    }
}
const wifi = new Actor('WifiToggle', 'network-wireless-signal-good-symbolic', true);
const bt = new Actor('BluetoothToggle', 'bluetooth-active-symbolic', true);
const dark = new Actor('DarkModeToggle', 'dark-mode-symbolic', false);
const kbd = new Actor('KeyboardBrightnessToggle', 'display-brightness-symbolic', true);
const fakeGrid = new Actor('Grid');
fakeGrid._children = [wifi, bt, dark];
fakeGrid.get_children = () => fakeGrid._children;
const brightness = new Actor('BrightnessItem', 'display-brightness-symbolic', false);
const Main = {panel: {statusArea: {quickSettings: {menu: {_grid: fakeGrid}, _brightness: brightness, _indicators: {get_children: () => []}}}}};
''',
            ) + '''
function assert(cond, msg) { if (!cond) throw new Error(msg); }

for (let cycle = 0; cycle < 3; cycle++) {
    enable();
    assert(!wifi.classes.has('ventura-accent-secondary') && !wifi.classes.has('ventura-accent-tertiary'), 'wifi stays primary');
    assert(bt.classes.has('ventura-accent-tertiary'), 'bt tertiary');
    assert(bt.menu.box.classes.has('ventura-accent-tertiary'), 'bt menu box tertiary');
    assert(dark.classes.has('ventura-accent-secondary'), 'dark secondary');
    assert(brightness.classes.has('ventura-accent-secondary'), 'brightness secondary');

    // Dynamic child added after enable().
    fakeGrid.emit('child-added', kbd);
    assert(kbd.classes.has('ventura-accent-secondary'), 'kbd secondary');
    assert(kbd.menu.box.classes.has('ventura-accent-secondary'), 'kbd menu box secondary');

    disable();
    assert(fakeGrid.handlers.size === 0, 'grid listener leaked on cycle ' + cycle);
    for (const a of [bt, bt.menu.box, dark, brightness, kbd, kbd.menu.box]) {
        assert(a.classes.size === 0, 'class leaked on ' + a._name);
        assert(a.handlers.size === 0, 'destroy handler leaked on ' + a._name);
    }
}
print('SEMANTIC_ACCENTS_GJS_OK');
''',
            encoding='utf-8',
        )
        res = subprocess.run([gjs, '-m', str(harness)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('SEMANTIC_ACCENTS_GJS_OK', res.stdout)

    def test_gjs_battery_style_changed_repaints_same_percentage(self):
        src = M3E_EXT_REPO / 'extensions' / 'status-bar@maximeallanic.github.io' / 'battery.js'
        gjs = shutil.which('gjs')
        if not src.is_file() or not gjs:
            self.skipTest('battery.js or gjs unavailable')
        patched = patches.patch_status_bar_battery(src.read_text(encoding='utf-8'))
        harness = self.root / 'test_bat_style.mjs'
        harness.write_text(
            patched
            .replace("import Clutter from 'gi://Clutter';", 'const Clutter = {ActorAlign: {CENTER: 1}};')
            .replace("import GObject from 'gi://GObject';", 'const GObject = {registerClass: (_m, c) => c};')
            .replace("import UPower from 'gi://UPowerGlib';", 'const UPower = {Client: {new_async: () => {}}};')
            .replace("import Gio from 'gi://Gio';", 'const Gio = {Cancellable: class {}, IOErrorEnum: {CANCELLED: 19}};')
            .replace("import Pango from 'gi://Pango';", 'const Pango = {SCALE: 1024};')
            .replace("import PangoCairo from 'gi://PangoCairo';", 'const PangoCairo = {};')
            .replace("import Rsvg from 'gi://Rsvg';", 'const Rsvg = {};')
            .replace("import cairo from 'cairo';", 'const cairo = {};')
            .replace("import {whenIndicator} from './quick-settings.js';", 'const whenIndicator = () => () => {};')
            .replace("import St from 'gi://St';", '''
class FakeArea {
    constructor(...args) { this.h = new Map(); this.n = 1; this.relayouts = 0; this.repaints = 0; if (this._init) this._init(...args); }
    _init() {}
    connect(sig, fn) { const id = this.n++; this.h.set(id, {sig, fn}); return id; }
    emit(sig) { for (const x of this.h.values()) if (x.sig === sig) x.fn(); }
    queue_relayout() { this.relayouts++; }
    queue_repaint() { this.repaints++; }
}
const St = {DrawingArea: FakeArea};
''') + '''
const b = new Battery('status-bar-battery');
b.refresh(57, false);
const r0 = b.repaints;
const l0 = b.relayouts;
b.emit('style-changed');
if (b.repaints !== r0 + 1 || b.relayouts !== l0 + 1)
    throw new Error('style-changed must trigger both relayout and repaint');
print('BAT_STYLE_REPAINT_OK');
''',
            encoding='utf-8',
        )
        res = subprocess.run([gjs, '-m', str(harness)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('BAT_STYLE_REPAINT_OK', res.stdout)


if __name__ == '__main__':
    unittest.main()
