"""Tests for the four independent M3E-adapted GNOME Shell targets."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import deployment
import main
from adapters import render
from theme.m3e_compiler import M3E_SHELL_DIR, compile_m3e_shell_css


class M3ETargetsTests(unittest.TestCase):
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

    def cli(self, *args):
        buf = io.StringIO()
        with patch.object(sys, 'argv', ['main.py', *args]), contextlib.redirect_stdout(buf):
            main.run()
        return buf.getvalue()

    def test_generate_all_four_m3e_targets_and_patches(self):
        css = compile_m3e_shell_css()
        self.assertNotIn('{{colors.', css)
        self.assertIn('font-family: Roboto;', css)
        self.assertIn('background-color: transparent;', css)
        # Rose-dominant neutral graphite Shell palette & tuned opacities
        self.assertIn('rgba(28, 29, 37, 0.88)', css)
        self.assertIn('rgba(28, 29, 37, 0.86)', css)
        self.assertIn('rgba(28, 29, 37, 0.94)', css)
        self.assertIn('.quick-toggle-menu .popup-menu-item', css)
        self.assertIn('padding: 12px 6px;', css)
        self.assertIn('min-height: 0;', css)
        self.assertIn('padding: 8px 10px;', css)
        self.assertIn('border-radius: 10px;', css)
        self.assertIn('.quick-toggle-menu.ventura-accent-tertiary .header .icon.active', css)
        self.assertIn('.quick-toggle-menu.ventura-accent-secondary .header .icon.active', css)
        self.assertIn('.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-item .slider', css)
        self.assertIn('.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-level .icon-button:checked', css)
        # Top bar stays 100% transparent with 3 independent charcoal pills (#16161E @ 85%)
        # and Ice Cyan foreground (#A5E5FF), zero nested pills on .clock-display.
        panel_block = css.split('#panel,', 1)[1].split('.status-bar-battery', 1)[0]
        self.assertIn('color: #A5E5FF;', panel_block)
        self.assertIn('background-color: rgba(22, 22, 30, 0.85);', panel_block)
        self.assertIn('rgba(165, 229, 255, 0.34)', panel_block)
        self.assertIn('rgba(165, 229, 255, 0.48)', panel_block)
        self.assertIn('inset 0 0 0 1.5px #A5E5FF;', panel_block)
        self.assertIn('border-radius: 9999px;', panel_block)
        self.assertIn('#panel #panelLeft .panel-button', panel_block)
        self.assertIn('#panel #panelRight .panel-button', panel_block)
        self.assertIn('#panel .panel-button.clock-display .clock', panel_block)
        self.assertNotIn('#E8CB98', css)
        self.assertNotIn('champagne', css.lower())
        self.assertNotIn('color: #F7768E;', panel_block)
        self.assertNotIn('color: #ffffff;', panel_block)
        self.assertIn('#F7768E', css)
        self.assertIn('#BB9AF7', css)
        self.assertIn('#7DCFFF', css)
        self.assertIn('-barlevel-background-color: #363743;', css)
        self.assertIn('background-color: #292A33;', css)
        self.assertIn('ventura-accent-secondary', css)
        self.assertIn('ventura-accent-tertiary', css)
        self.assertIn('border-radius: 14px;', css)
        self.assertIn('border-radius: 22px;', css)
        self.assertIn('.screenshot-ui-panel {\n  border-radius: 32px;', css)
        self.assertNotIn('99-no-bold.css', css)
        # Ensure Ventura overrides inherit upstream M3E stage (10.5pt) and clock (12pt) sizes
        # instead of clamping them down to 1em (10pt on Noto Sans 10 hosts).
        override_block = css.split('Ventura authoritative overrides', 1)[1]
        self.assertNotIn('font-size: 1em;', override_block.split('#panel,', 1)[0])
        self.assertNotIn('font-size: 1em;', override_block.split('#panel .panel-button#panelActivities', 1)[0])
        self.assertIn('font-size: 10.5pt;', css)
        self.assertIn('font-size: 12pt;', css)

        sb = dict(render({}, 'm3e-status-bar'))
        sb_ext = sb['extension.js'].decode('utf-8')
        self.assertIn('const MODULES = [InkWidth, Battery];', sb_ext)
        self.assertNotIn('const MODULES = [InkWidth, Volume, Battery];', sb_ext)
        sb_css = sb['stylesheet.css'].decode('utf-8')
        self.assertIn('-status-bar-charging: #7DCFFF;', sb_css)
        self.assertIn('-status-bar-normal: #BB9AF7;', sb_css)
        self.assertIn('-status-bar-low: #F7768E;', sb_css)
        self.assertIn('-status-bar-track: #363743;', sb_css)
        self.assertIn('-status-bar-bolt: #FFFFFF;', sb_css)
        self.assertIn('-status-bar-height: 15px;', sb_css)
        self.assertIn('-status-bar-height: 21px;', sb_css)
        self.assertIn('spacing: 12px;', panel_block)
        self.assertIn('height: 28px;', panel_block)
        self.assertIn('min-height: 28px;', panel_block)
        self.assertIn('.qs-status-bar-battery', sb_css)
        self.assertNotIn('#9ECE6A', sb_css)
        sb_bat = sb['battery.js'].decode('utf-8')
        self.assertIn("this._color('-status-bar-normal')", sb_bat)
        self.assertIn("this._color('-status-bar-track')", sb_bat)
        self.assertIn("this._color('-status-bar-bolt')", sb_bat)
        self.assertIn("new Battery('qs-status-bar-battery')", sb_bat)
        self.assertIn('cur.powerToggle.set_child(cur.origChild)', sb_bat)
        self.assertIn('.ventura-qs-battery-btn', css)
        self.assertIn('.qs-status-bar-battery', css)

        self.assertNotIn('volume.js', sb)
        mo = dict(render({}, 'm3e-motion'))
        mo_ext = mo['extension.js'].decode('utf-8')
        self.assertIn('Notifications, Switch, Slider, Tiles, Search, SemanticAccents', mo_ext)
        self.assertNotIn('Menus', mo_ext.split('const MODULES = [', 1)[1].split('];', 1)[0])
        self.assertNotIn('Windows, Workspaces', mo_ext)
        self.assertNotIn('components/menus.js', mo)
        self.assertNotIn('motion/windows.js', mo)
        self.assertIn('const HANDLE_HEIGHT = 36;', mo['components/slider.js'].decode('utf-8'))
        # Still verify Shell 51.2 BoxPointer compatibility patch directly against upstream menus.js.
        from theme.m3e.patches import patch_m3e_motion_menus
        from theme.m3e.upstream import M3E_EXT_REPO
        upstream_menus = (M3E_EXT_REPO / 'extensions/m3e-motion@maximeallanic.github.io/components/menus.js').read_text(encoding='utf-8')
        menus = patch_m3e_motion_menus(upstream_menus)
        self.assertIn('box._muteKeys.enabled = false;', menus)
        self.assertIn('box._muteInput.enabled = true;', menus)
        self.assertNotIn('box._muteKeys = false;', menus)
        self.assertNotIn('box._muteInput = true;', menus)
        self.assertIn('components/semantic-accents.js', mo)
        self.assertIn('SemanticAccents', mo_ext)
        sa = mo['components/semantic-accents.js'].decode('utf-8')
        self.assertIn('KeyboardBrightnessToggle', sa)
        self.assertIn('actor.menu.box', sa)
        self.assertNotIn('timeout_add', sa)
        self.assertIn('m3e/spring.js', mo)

        mx = dict(render({}, 'm3e-extensions'))
        self.assertIn('m3e-extensions.css', mx)
        mx_css = mx['m3e-extensions.css'].decode('utf-8')
        self.assertIn('margin: 0 0 6px 0 !important;', mx_css)
        self.assertIn('padding: 4px 0 10px 0 !important;', mx_css)
        self.assertIn('margin: 0 4px 6px 4px !important;', mx_css)
        self.assertNotIn('margin: 0 0 16px 0 !important;', mx_css)
        self.assertNotIn('{{colors.', mx_css)
        self.assertNotIn('font-weight: normal !important;', mx_css)
        self.assertIn('m3e/spring.js', mx)

    def test_missing_upstream_error_identifies_target(self):
        with patch('theme.m3e.shell_css.M3E_SHELL_DIR', self.root / 'missing'):
            with self.assertRaises(FileNotFoundError) as ctx:
                compile_m3e_shell_css()
            self.assertIn('gnome-shell', str(ctx.exception))
            self.assertIn('git clone', str(ctx.exception))

    def test_independent_deploy_idempotency_and_out_of_order_restore(self):
        if not M3E_SHELL_DIR.is_dir():
            self.skipTest('references/m3e-gnome not present')

        targets = ('gnome-shell', 'm3e-status-bar', 'm3e-motion', 'm3e-extensions')
        for t in targets:
            self.cli('generate', '--target', t)
            self.assertIn('dry-run', self.cli('apply', '--target', t, '--dry-run'))
            self.cli('apply', '--target', t)
            self.assertIn('No changes', self.cli('apply', '--target', t))

        p_css = self.root / 'data/themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css'
        p_sb = self.root / 'data/gnome-shell/extensions/status-bar@maximeallanic.github.io/extension.js'
        p_mo = self.root / 'data/gnome-shell/extensions/m3e-motion@maximeallanic.github.io/extension.js'
        p_mx = self.root / 'data/gnome-shell/extensions/m3e-extensions@maximeallanic.github.io/extension.js'
        p_mx_css = self.root / 'config/m3e-gnome/m3e-extensions.css'
        for p in (p_css, p_sb, p_mo, p_mx, p_mx_css):
            self.assertTrue(p.is_file(), f'Expected deployed file: {p}')

        # Roll back m3e-motion FIRST (out of order) — others must stay installed.
        self.cli('restore', '--target', 'm3e-motion')
        self.assertFalse(p_mo.exists())
        self.assertTrue(p_css.is_file())
        self.assertTrue(p_sb.is_file())
        self.assertTrue(p_mx.is_file())
        self.assertTrue(p_mx_css.is_file())

        # Roll back m3e-extensions — BOTH extension JS and m3e-extensions.css removed cleanly.
        self.cli('restore', '--target', 'm3e-extensions')
        self.assertFalse(p_mx.exists())
        self.assertFalse(p_mx_css.exists())
        self.assertTrue(p_css.is_file())
        self.assertTrue(p_sb.is_file())

        # Roll back remaining two independently.
        self.cli('restore', '--target', 'gnome-shell')
        self.assertFalse(p_css.exists())
        self.assertTrue(p_sb.is_file())

        self.cli('restore', '--target', 'm3e-status-bar')
        self.assertFalse(p_sb.exists())
        self.assertEqual(deployment.journals(), [])


if __name__ == '__main__':
    unittest.main()
