"""Phase 2 architecture, modularity, token validation, and Section 0 tests."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import deployment
from adapters import TARGETS, TARGET_TIERS
from adapters.registry import REGISTRY, SHELL_EXT_UUIDS, reload_requirement
from design import ROOT
from theme import m3e_compiler
from theme.m3e import patches
from theme.tokens import load_tokens, resolve_value, validate_tokens


class Phase2ArchitectureTests(unittest.TestCase):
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

    # ── Section 0: Phase 1 verification closure ──────────────────────────────

    def test_in_flight_mutation_before_exception_is_rolled_back(self):
        import contextlib, io
        target = self.root / 'mutated.txt'
        target.write_bytes(b'orig')
        changes = [('file', str(target), b'orig', b'new', 0o600)]
        real_apply = deployment._apply_one

        def mutate_then_raise(kind, key, new, mode):
            real_apply(kind, key, new, mode)
            if new == b'new':
                raise OSError('post-replace failure')

        with patch.object(deployment, '_apply_one', mutate_then_raise), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'Automatically rolled back 1/1'):
                deployment.commit(changes)
        self.assertEqual(target.read_bytes(), b'orig')
        self.assertFalse(deployment.journals())
        rolled = list((self.root / 'state/ventura-tokyo-night').glob('*.rolledback'))
        self.assertEqual(len(rolled), 1)

    def test_journal_state_and_block_new_commit_when_incomplete(self):
        f1 = self.root / 'a.txt'
        f2 = self.root / 'b.txt'
        f1.write_bytes(b'orig-a')
        f2.write_bytes(b'orig-b')
        deployment.commit([
            ('file', str(f1), b'orig-a', b'new-a', 0o600),
            ('file', str(f2), b'orig-b', b'new-b', 0o600),
        ])
        jpath = deployment.journals()[0]
        self.assertEqual(deployment.journal_state(jpath), 'complete')
        self.assertEqual(deployment.incomplete_journals(), [])

        # Simulate an interrupted (uncommitted) transaction (no .committed marker, mixed states).
        deployment._clear_committed_marker(jpath)
        f2.write_bytes(b'orig-b')
        self.assertEqual(deployment.journal_state(jpath), 'incomplete')
        self.assertEqual(deployment.incomplete_journals(), [jpath])

        # New forward deployment must be refused until incomplete transaction is recovered.
        f3 = self.root / 'c.txt'
        with self.assertRaisesRegex(RuntimeError, 'Incomplete transaction detected'):
            deployment.commit([('file', str(f3), None, b'new-c', 0o600)])
        self.assertFalse(f3.exists())

        # Recovery via restore succeeds and clears the incomplete journal.
        deployment.restore()
        self.assertEqual(f1.read_bytes(), b'orig-a')
        self.assertEqual(f2.read_bytes(), b'orig-b')
        self.assertFalse(deployment.journals())

    def test_battery_repaints_on_style_changed_without_percentage_change(self):
        src = m3e_compiler.M3E_EXT_REPO / 'extensions' / 'status-bar@maximeallanic.github.io' / 'battery.js'
        if not src.is_file():
            self.skipTest('m3e-gnome-extensions reference checkout absent')
        patched = patches.patch_status_bar_battery(src.read_text(encoding='utf-8'))
        self.assertIn("this.connect('style-changed', () => { this.queue_relayout(); this.queue_repaint(); });", patched)

    # ── F-06 / F-14: Modular M3E compiler & source assets ────────────────────

    def test_extracted_css_and_js_source_assets_and_patch_preconditions(self):
        self.assertTrue((ROOT / 'theme/shell/ventura-overrides.css.in').is_file())
        self.assertTrue((ROOT / 'theme/shell/js/semantic-accents.js').is_file())
        self.assertIn('export function enable()', m3e_compiler.SEMANTIC_ACCENTS_JS)
        with self.assertRaisesRegex(RuntimeError, 'components/menus.js'):
            patches.patch_m3e_motion_menus('/* drifted upstream */')
        with self.assertRaisesRegex(RuntimeError, 'components/slider.js'):
            patches.patch_m3e_motion_slider_js('/* drifted */')
        with self.assertRaisesRegex(RuntimeError, 'extension.js'):
            patches.patch_status_bar_extension_js('/* drifted */')
        with self.assertRaisesRegex(RuntimeError, 'battery.js'):
            patches.patch_status_bar_battery('/* drifted */')

    def test_patch_parameter_propagation(self):
        self.assertIn(
            'const HANDLE_HEIGHT = 32;',
            patches.patch_m3e_motion_slider_js('const HANDLE_HEIGHT = 40;', handle_height_px=32),
        )
        css = 'margin: 0 0 16px 0 !important; padding: 4px 0 20px 0 !important; margin: 0 4px 16px 4px !important;'
        out = patches.patch_m3e_extensions_dock_gap(css, bottom_gap_px=8)
        self.assertIn('margin: 0 0 8px 0 !important;', out)
        self.assertIn('padding: 4px 0 12px 0 !important;', out)
        self.assertIn('margin: 0 4px 8px 4px !important;', out)

    # ── F-09 & Section 8: Registry & dynamic reload requirements ─────────────

    def test_central_registry_consistency(self):
        self.assertEqual(set(REGISTRY), set(TARGETS))
        self.assertEqual(set(REGISTRY), set(TARGET_TIERS))
        for k, uuid in m3e_compiler.M3E_EXT_UUIDS.items():
            self.assertEqual(SHELL_EXT_UUIDS[k], uuid)

    def test_reload_requirement_from_changed_artifacts(self):
        self.assertEqual(reload_requirement([]), 'none')
        self.assertEqual(reload_requirement([('layout', 'button-layout', b'', b'', None)]), 'none')
        self.assertEqual(
            reload_requirement([('file', '/home/u/.local/share/themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css', None, b'', 0o644)]),
            'stylesheet',
        )
        self.assertEqual(
            reload_requirement([('file', '/home/u/.config/m3e-gnome/m3e-extensions.css', None, b'', 0o644)]),
            'stylesheet',
        )
        self.assertEqual(
            reload_requirement([('file', '/home/u/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/stylesheet.css', None, b'', 0o644)]),
            'extension-reload',
        )
        self.assertEqual(
            reload_requirement([('file', '/home/u/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/battery.js', None, b'', 0o644)]),
            'session-restart',
        )
        self.assertEqual(
            reload_requirement([('file', '/home/u/.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so', None, b'', 0o755)]),
            'app-restart',
        )
        self.assertEqual(
            reload_requirement([('file', '/home/u/.config/environment.d/60-ventura-tokyo-night-qt.conf', None, b'', 0o644)]),
            'session-restart',
        )
        self.assertEqual(
            reload_requirement([('file', '/home/u/.config/gtk-4.0/ventura-tokyo-night/buttons.css', None, b'', 0o644)]),
            'app-restart',
        )

    # ── F-07 / F-18 / F-19: Token validation & cycle detection ───────────────

    def test_token_cycle_and_bounds_validation(self):
        cyclic = {'palette': {'a': '$palette.b', 'b': '$palette.a'}}
        with self.assertRaisesRegex(ValueError, r'palette\.a -> palette\.b -> palette\.a'):
            resolve_value(cyclic, '$palette.a')

        bad_geom = load_tokens()
        bad_geom['geometry']['slider_handle_height_px'] = 999
        with self.assertRaisesRegex(ValueError, 'slider_handle_height_px'):
            validate_tokens(bad_geom)

        bad_shell_pal = load_tokens()
        bad_shell_pal['shell_palette']['primary'] = 'not-a-hex'
        with self.assertRaisesRegex(ValueError, 'shell_palette'):
            validate_tokens(bad_shell_pal)


if __name__ == '__main__':
    unittest.main()
