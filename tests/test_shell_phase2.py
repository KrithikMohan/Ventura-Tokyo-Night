import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import deployment
import main
from adapters import render
from design import ROOT, config
from theme import ICONS_DIR, compile_gnome_shell_css, load_tokens, resolve_value, validate_tokens


class ShellPhase2Tests(unittest.TestCase):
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

    def test_single_authoritative_palette(self):
        # config.json must reference theme/tokens.json instead of duplicating hex values.
        raw_cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        for role, val in raw_cfg['colors'].items():
            self.assertTrue(val.startswith('$palette.'), f'config.json colors.{role} must reference $palette.*')
        resolved = config()
        tokens = load_tokens()
        self.assertEqual(resolved['colors']['close'], tokens['palette']['error'])
        self.assertEqual(resolved['colors']['minimize'], tokens['palette']['accent'])
        self.assertEqual(resolved['colors']['maximize'], tokens['palette']['accent_secondary'])
        self.assertEqual(resolved['colors']['inactive'], tokens['palette']['inactive_control'])
        self.assertEqual(resolved['colors']['symbol'], tokens['palette']['surface'])

    def test_semantic_tokens_and_traceability(self):
        tokens = load_tokens()
        val, trace = resolve_value(tokens, '$components.quick_settings.bg')
        self.assertEqual(val, 'rgba(26, 27, 38, 0.88)')
        self.assertIn('palette.bg', trace)
        val_frost, _ = resolve_value(tokens, '$components.frosted_surface.bg')
        self.assertEqual(val_frost, 'rgba(26, 27, 38, 0.86)')

        bad = json.loads(json.dumps(tokens))
        bad['palette']['accent'] = 'purple'
        with self.assertRaises(ValueError):
            validate_tokens(bad)

        cyc = json.loads(json.dumps(tokens))
        cyc['components']['panel']['fg'] = '$components.panel.fg'
        with self.assertRaises(ValueError):
            validate_tokens(cyc)

    def test_top_bar_css_and_solid_fallback(self):
        tokens = load_tokens()
        css = compile_gnome_shell_css(tokens)
        self.assertIn('/* src:', css)
        self.assertIn('font-family: Roboto;', css)
        self.assertIn('background-color: transparent;', css)
        self.assertIn('background-gradient-direction: none;', css)
        self.assertIn('qs=rgba(26, 27, 38, 0.88)', css)
        self.assertIn('frosted=rgba(26, 27, 38, 0.86)', css)
        self.assertIn('gradienttopbar@pshow.org', css)
        # Phase 2 only touches panel background, font-family: Roboto, and clock weight (500);
        # native colors, opacity, height, padding, spacing, dots, and icon-size stay untouched.
        self.assertIn('font-weight: 500;', css)
        code_lines = [ln for ln in css.splitlines() if not ln.lstrip().startswith('/*')]
        code = '\n'.join(code_lines)
        for forbidden in (
            'color: #', 'color: rgba', 'font-size:', 'icon-size:',
            'padding:', 'margin:', 'height:', 'spacing:',
            '-natural-hpadding:', '-minimum-hpadding:', '.workspace-dot',
            '.system-status-icon', '.messages-indicator',
        ):
            self.assertNotIn(forbidden, code, f'Phase 2 CSS must not override {forbidden!r}')

        solid_css = compile_gnome_shell_css(tokens, solid_fallback=True)
        self.assertIn('mode: solid-fallback', solid_css)
        self.assertIn('qs=#1A1B26', solid_css)
        self.assertIn('frosted=#24283B', solid_css)

        ov = json.loads(json.dumps(tokens))
        ov['overrides']['gnome-shell'] = {'#panel .clock': {'letter-spacing': '0.2px'}}
        ov_css = compile_gnome_shell_css(ov)
        self.assertIn('/* src: overrides.gnome-shell.#panel .clock */', ov_css)
        self.assertIn('letter-spacing: 0.2px;', ov_css)

    def test_shell_scoped_icons_offline_and_valid(self):
        manifest = json.loads((ICONS_DIR / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['aosp_tag'], 'android-16.0.0_r4')
        self.assertGreaterEqual(len(manifest['icons']), 30)
        files = dict(render({}, 'gnome-shell-icons'))
        # Must NOT ship a desktop icon theme index.theme or any app icons.
        self.assertIn('manifest.json', files)
        self.assertNotIn('index.theme', files)
        self.assertFalse(any('/apps/' in k for k in files))
        for name in manifest['icons']:
            key = f'{name}.svg'
            self.assertIn(key, files, f'Missing vendored SVG {key}')
            ET.fromstring(files[key])

    def test_companion_extension_shell_scoped_and_reversible(self):
        files = dict(render({}, 'gnome-shell-ext'))
        meta = json.loads(files['metadata.json'].decode('utf-8'))
        self.assertIn('51', meta['shell-version'])
        self.assertIn('tested: GNOME 51.2', meta['description'])
        ext_js = files['extension.js'].decode('utf-8')
        # Stylesheet lifecycle + preservation of pre-existing custom stylesheets.
        self.assertIn('get_custom_stylesheets', ext_js)
        self.assertIn('load_stylesheet', ext_js)
        self.assertIn('unload_stylesheet', ext_js)
        self.assertIn('_stylesheetLoadedByUs', ext_js)
        # Shell-scoped St.Icon replacement (handles both icon-name and Gio.ThemedIcon gicon)
        # & complete restoration on disable().
        self.assertIn('Gio.FileIcon.new', ext_js)
        self.assertIn('notify::gicon', ext_js)
        self.assertIn('notify::icon-name', ext_js)
        self.assertIn('Gio.ThemedIcon', ext_js)
        self.assertIn('notifyNameId', ext_js)
        self.assertIn('notifyGiconId', ext_js)
        self.assertIn('_trackedIcons', ext_js)
        self.assertIn('_applying', ext_js)
        self.assertIn('origGicon', ext_js)
        self.assertIn('origIconName', ext_js)
        self.assertIn('icon.disconnect', ext_js)
        code_only = '\n'.join(ln for ln in ext_js.splitlines() if not ln.lstrip().startswith(('*', '//', '/*')))
        self.assertNotIn('org.gnome.desktop.interface', code_only)
        self.assertNotIn('setInterval', code_only)
        self.assertNotIn('timeout_add', code_only)

    def test_deploy_restore_preserves_existing_user_state(self):
        # Simulate user's own unrelated icon theme directory and previous CSS/extension file.
        user_icons = self.root / 'data/icons/breeze-custom/index.theme'
        user_icons.parent.mkdir(parents=True, exist_ok=True)
        user_icons.write_text('[Icon Theme]\nName=UserCustom\n', encoding='utf-8')

        for target in ('gnome-shell', 'gnome-shell-icons'):
            self.cli('generate', '--target', target)
            self.cli('apply', '--target', target, '--dry-run')
            self.cli('apply', '--target', target)
            self.assertIn('No changes', self.cli('apply', '--target', target))

        # Suspended legacy extension can still generate for inspection, but apply must be refused.
        self.cli('generate', '--target', 'gnome-shell-ext')
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()) as err:
            self.cli('apply', '--target', 'gnome-shell-ext')
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn('SUSPENDED', err.getvalue())

        css_dest = self.root / 'data/themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css'
        icon_dest = self.root / 'data/ventura-tokyo-night/shell-icons/manifest.json'
        ext_dest = self.root / 'data/gnome-shell/extensions/ventura-tokyo-night-shell@krithikmohan.github.io/extension.js'
        self.assertTrue(css_dest.is_file())
        self.assertTrue(icon_dest.is_file())
        self.assertFalse(ext_dest.exists())
        # Never wrote into ~/.local/share/icons/.
        self.assertFalse((self.root / 'data/icons/Ventura-Tokyo-Night-Symbols').exists())
        self.assertEqual(user_icons.read_text(encoding='utf-8'), '[Icon Theme]\nName=UserCustom\n')

        # Update CSS from changed token and verify restore reverts to exact previous version (NOT deleted/default).
        orig_css = css_dest.read_bytes()
        tokens_copy = load_tokens()
        tokens_copy['overrides']['gnome-shell'] = {'#panel .clock': {'letter-spacing': '0.5px'}}
        with patch('adapters.load_tokens', return_value=tokens_copy):
            self.cli('generate', '--target', 'gnome-shell')
            self.cli('apply', '--target', 'gnome-shell')
        self.assertNotEqual(css_dest.read_bytes(), orig_css)
        self.cli('restore')
        self.assertEqual(css_dest.read_bytes(), orig_css)

        # Roll back initial installs cleanly; user's custom icon theme remains untouched.
        for _ in range(2):
            self.cli('restore')
        self.assertFalse(css_dest.exists())
        self.assertFalse(icon_dest.exists())
        self.assertEqual(user_icons.read_text(encoding='utf-8'), '[Icon Theme]\nName=UserCustom\n')
        self.assertEqual(deployment.journals(), [])


if __name__ == '__main__':
    unittest.main()
