import json
import os
from pathlib import Path
import shutil
import unittest

import deployment
import main
import test_project
from adapters import (
    build_qt6_wayland_plugin,
    qt6_version_compatible,
    qt6_wayland_env_conf,
    render,
)
from adapters.apps import obsidian
from adapters.config_files import chromium_preferences, merge_kv_lines
from adapters.detect import discover
from design import config


class NewAdapters(unittest.TestCase):
    setUp = test_project.Offline.setUp
    cli = test_project.Offline.cli

    def test_gtk4_chromium_size_immunity(self):
        c = config()
        css = dict(render(c, 'gtk4'))['buttons.css'].decode()
        # Circle must be painted via fixed-size radial-gradient on button,
        # NOT border-radius + background-color on image (which swells to 16px
        # in Chromium's nav_button_provider_gtk.cc).
        self.assertIn('radial-gradient(circle,', css)
        self.assertIn('6.5px', css)
        self.assertIn('background-color: transparent;', css)
        self.assertIn('border-radius: 0; background: none; background-color: transparent;', css)
        self.assertIn('headerbar button.titlebutton.close', css)

    def test_obsidian_inactive_and_restore(self):
        c = config()
        css = obsidian(c).decode()
        self.assertIn('body.mod-linux:not(.is-focused) .titlebar-button-container', css)
        self.assertIn('body.mod-linux.is-maximized .titlebar-button-container', css)
        self.assertIn('.titlebar-button.mod-restore', css)
        self.assertIn('-webkit-app-region: no-drag', css)
        css_left = obsidian(c, left_placement=True).decode()
        self.assertIn('flex-direction: row-reverse', css_left)
        self.assertIn('order: 0', css_left)

    def test_gecko_forks(self):
        c = config()
        for fork in ('firefox', 'librewolf', 'waterfox', 'floorp', 'zen'):
            files = dict(render(c, fork))
            css = files['buttons.css'].decode()
            self.assertIn('browser.xhtml', css)
            self.assertIn(':root[sizemode="maximized"]', css)
            self.assertIn('@media (-moz-gtk-csd-reversed-placement)', css)
            self.assertIn(':-moz-window-inactive', css)
            self.assertIn('assets/restore.svg', css)

    def test_chromium_flags_merge_and_restore(self):
        old = b'# user comment\n--enable-webgl\n--gtk-version=3\n'
        updated = merge_kv_lines(old, ['--gtk-version=4', '--ozone-platform-hint=auto'])
        self.assertIn(b'# user comment', updated)
        self.assertIn(b'--enable-webgl', updated)
        self.assertIn(b'--gtk-version=4', updated)
        self.assertNotIn(b'--gtk-version=3', updated)
        self.assertIn(b'--ozone-platform-hint=auto', updated)
        # Idempotent
        self.assertEqual(merge_kv_lines(updated, ['--gtk-version=4', '--ozone-platform-hint=auto']), updated)

        # Full CLI apply + restore round-trip
        self.cli('generate', '--target', 'brave-flags')
        flag_path = self.root / 'config' / 'brave-flags.conf'
        flag_path.parent.mkdir(parents=True, exist_ok=True)
        flag_path.write_bytes(old)
        self.cli('apply', '--target', 'brave-flags')
        self.assertIn(b'--gtk-version=4', flag_path.read_bytes())
        self.cli('restore')
        self.assertEqual(flag_path.read_bytes(), old)

    def test_chromium_preferences_patch(self):
        old = json.dumps({
            'profile': {'name': 'Work'},
            'extensions': {'theme': {'id': ''}},
            'browser': {'custom_chrome_frame': True},
        }).encode()
        updated = chromium_preferences(old, custom_chrome_frame=False, use_gtk_theme=True)
        parsed = json.loads(updated)
        self.assertEqual(parsed['profile']['name'], 'Work')
        self.assertEqual(parsed['extensions']['theme']['system_theme'], 1)
        self.assertTrue(parsed['extensions']['theme']['use_system'])
        self.assertFalse(parsed['browser']['custom_chrome_frame'])
        # Idempotent
        self.assertEqual(chromium_preferences(updated, custom_chrome_frame=False, use_gtk_theme=True), updated)

    def test_jetbrains_vmoptions_merge_and_restore(self):
        old = b'-Xmx2048m\n# custom GC\n-XX:+UseG1GC\n-Dawt.toolkit.name=WLToolkit\n'
        updated = merge_kv_lines(old, ['-Dawt.toolkit.name=XToolkit'])
        self.assertIn(b'-Xmx2048m', updated)
        self.assertIn(b'-XX:+UseG1GC', updated)
        self.assertIn(b'-Dawt.toolkit.name=XToolkit', updated)
        self.assertNotIn(b'WLToolkit', updated)
        self.assertEqual(merge_kv_lines(updated, ['-Dawt.toolkit.name=XToolkit']), updated)

        # CLI apply + restore round-trip
        self.cli('generate', '--target', 'jetbrains-vmoptions')
        ide_dir = self.root / 'config' / 'JetBrains' / 'PyCharm2026.1'
        ide_dir.mkdir(parents=True)
        vm = ide_dir / 'pycharm64.vmoptions'
        vm.write_bytes(old)
        self.cli('apply', '--target', 'jetbrains-vmoptions', '--app-config', str(ide_dir))
        self.assertIn(b'-Dawt.toolkit.name=XToolkit', vm.read_bytes())
        self.cli('restore')
        self.assertEqual(vm.read_bytes(), old)

    def test_qt6_wayland_plugin_build_and_deploy(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {'PATH': '/usr/bin:/bin'}):
            if not (shutil.which('qmake6') and shutil.which('make')):
                self.skipTest('qmake6/make unavailable')
            c = config()
            so_bytes, sources = build_qt6_wayland_plugin(c)
            self.assertIsNotNone(so_bytes)
            self.assertGreater(len(so_bytes), 10000)
            self.assertIn('ventura_config.h', sources)
            self.assertIn(c['colors']['close'].encode(), sources['ventura_config.h'])

            # Full CLI generate + apply + restore in isolated HOME
            self.cli('generate', '--target', 'qt6-wayland')
            plugin_path = self.root / '.local/lib/qt6/plugins/wayland-decoration-client/libventura-tokyo-night.so'
            env_path = self.root / 'config/environment.d/60-ventura-tokyo-night-qt.conf'
            self.cli('apply', '--target', 'qt6-wayland', '--dry-run')
            self.assertFalse(plugin_path.exists())
            self.cli('apply', '--target', 'qt6-wayland')
            self.assertTrue(plugin_path.is_file())
            self.assertEqual(plugin_path.read_bytes()[:4], b'\x7fELF')
            self.assertIn(b'QT_WAYLAND_DECORATION=ventura-tokyo-night', env_path.read_bytes())
            self.cli('restore')
            self.assertFalse(plugin_path.exists())
            self.assertFalse(env_path.exists())

    def test_discover_isolated(self):
        from unittest.mock import patch
        import subprocess
        bin_dir = self.root / 'bin'
        bin_dir.mkdir(parents=True)
        for exe in ('flatpak', 'code', 'brave', 'firefox', 'pycharm'):
            p = bin_dir / exe
            p.write_text('#!/bin/sh\nexit 0\n')
            p.chmod(0o755)
        data_dirs = self.root / 'empty-data'
        data_dirs.mkdir()
        fake_fp = subprocess.CompletedProcess(
            args=['flatpak', 'list', '--app', '--columns=application'],
            returncode=0,
            stdout='org.example.App\n',
            stderr='',
        )
        # Populate a fake isolated HOME and confirm read-only discovery finds installed apps only
        (self.root / 'config/Code/User').mkdir(parents=True)
        (self.root / 'config/Code/User/settings.json').write_text('{}')
        (self.root / 'config/BraveSoftware/Brave-Browser/Default').mkdir(parents=True)
        (self.root / 'config/BraveSoftware/Brave-Browser/Default/Preferences').write_text('{}')
        ff_prof = self.root / '.mozilla/firefox/abc123.default-release'
        ff_prof.mkdir(parents=True)
        (ff_prof / 'prefs.js').write_text('')
        (self.root / 'config/JetBrains/PyCharm2026.1').mkdir(parents=True)
        (self.root / '.var/app/org.example.App/config').mkdir(parents=True)

        with patch.dict(os.environ, {'PATH': str(bin_dir), 'XDG_DATA_DIRS': str(data_dirs)}), \
                patch('adapters.detect.subprocess.run', return_value=fake_fp):
            found = discover()
        self.assertIn(str(self.root / 'config/Code/User'), found['vscode'])
        self.assertIn('brave-flags', found['chromium_flags'])
        self.assertIn(str(ff_prof), found['gecko']['firefox'])
        self.assertIn(str(self.root / 'config/JetBrains/PyCharm2026.1'), found['jetbrains'])
        self.assertIn('org.example.App', found['flatpak'])
        self.assertEqual(deployment.journals(), [])

    def test_jetbrains_plugin_template(self):
        files = dict(render(config(), 'jetbrains-plugin'))
        self.assertIn('build.gradle.kts', files)
        self.assertIn('gradle/wrapper/gradle-wrapper.properties', files)
        self.assertIn('build-with-jbr.sh', files)
        self.assertIn('src/main/resources/META-INF/plugin.xml', files)
        props = files['gradle/wrapper/gradle-wrapper.properties'].decode()
        self.assertIn('gradle-9.1.0-bin.zip', props)
        self.assertIn('distributionSha256Sum=a17ddd85a26b6a7f5ddb71ff8b05fc5104c0202c6e64782429790c933686c806', props)
        gradle = files['build.gradle.kts'].decode()
        self.assertIn('version "2.3.0"', gradle)
        self.assertIn('version "2.20.1"', gradle)
        self.assertIn('JvmTarget.JVM_21', gradle)
        self.assertIn('options.release.set(21)', gradle)
        self.assertIn('tasks.withType<KotlinCompile>().configureEach', gradle)
        self.assertNotIn('validation.mode', gradle)
        code_only = '\n'.join(ln for ln in gradle.splitlines() if not ln.strip().startswith('//'))
        self.assertNotIn('jvmToolchain(21)', code_only)
        self.assertNotIn('intellijIdeaCommunity(', gradle)
        self.assertIn('version = "0.2.3-experimental"', gradle)
        self.assertIn('local(idePath)', gradle)
        xml = files['src/main/resources/META-INF/plugin.xml'].decode()
        self.assertIn('VenturaAppLifecycleListener', xml)
        self.assertIn('VenturaWindowManagerListener', xml)
        cfg = files['src/main/kotlin/io/github/krithikmohan/ventura/VenturaConfig.kt'].decode()
        self.assertIn(config()['colors']['close'], cfg)
        self.assertIn('FIRST_BUTTON_CENTER: Double = 20.5', cfg)
        self.assertNotRegex(cfg, r'@[a-z_]+@')
        act = files['src/main/kotlin/io/github/krithikmohan/ventura/VenturaTitleBarActivity.kt'].decode()
        self.assertIn('ToolbarFrameHeader', act)
        self.assertIn('CustomHeader', act)
        self.assertIn('TitleButtonsPanel', act)
        self.assertIn('VenturaWindowMonitor', act)
        self.assertIn('styledBeforeFirstPaint', act)
        self.assertIn('CONTAINER_EVENT_MASK', act)
        self.assertNotIn('import com.jetbrains.JBR', act)
        self.assertNotIn('JBR.isWindowDecorationsSupported()', act)
        self.assertIn('SwingUtilities.isEventDispatchThread()', act)
        self.assertIn('ControlRole.RESTORE', act)
        self.assertIn('PropertyChangeListener', act)
        self.assertIn('applyingButtons', act)
        self.assertIn('removePropertyChangeListener', act)
        self.assertIn('removeComponentListener', act)
        self.assertIn('Leaving toolbar unchanged.', act)
        self.assertIn('VenturaControlIcon', act)
        self.assertIn('WindowStateListener', act)
        self.assertNotIn('existingBar.add(controls, 0)', act)

    def test_qt6_version_gate_and_env_safety(self):
        self.assertTrue(qt6_version_compatible('6.12.1', '6.12.2'))
        self.assertFalse(qt6_version_compatible('6.12.1', '6.11.4'))
        self.assertIsNone(qt6_version_compatible('unknown', '6.12.1'))
        env = qt6_wayland_env_conf().decode()
        self.assertIn('QT_PLUGIN_PATH=${HOME}/.local/lib/qt6/plugins${QT_PLUGIN_PATH:+:${QT_PLUGIN_PATH}}', env)
        self.assertIn('QT_WAYLAND_DECORATION=ventura-tokyo-night', env)

        # Confirm deployment refuses mismatched Qt6 minor version.
        from unittest.mock import patch
        fake_files = {
            'libventura-tokyo-night.so': b'\x7fELFfake',
            'src/metadata.json': json.dumps({'Keys': ['ventura-tokyo-night'], 'BuiltQtVersion': '6.10.0'}).encode(),
            '60-ventura-tokyo-night-qt.conf': qt6_wayland_env_conf(),
        }
        with patch.object(deployment, 'detected_qt6_version', return_value='6.12.1'):
            with self.assertRaisesRegex(ValueError, 'Qt6 version mismatch'):
                list(deployment.plan('qt6-wayland', fake_files, None))

    def test_gtk4_chromium_selector_safety(self):
        css = dict(render(config(), 'gtk4'))['buttons.css'].decode()
        self.assertIn('headerbar button.titlebutton.close:not(.raised)', css)
        self.assertNotIn('headerbar button.titlebutton.close {', css)

    def test_optional_plugin_not_compiled_on_generate_all(self):
        from unittest.mock import patch
        with patch.object(main, 'build_qt6_wayland_plugin', side_effect=AssertionError('must not compile')) as mock_build:
            self.cli('generate', '--all')
            mock_build.assert_not_called()
        listing = self.cli('list-targets')
        self.assertIn('gtk4 ', listing)
        self.assertIn('[core]', listing)
        self.assertIn('[adapter]', listing)
        self.assertIn('[optional]', listing)
        self.assertIn('[experimental]', listing)
        self.assertIn('[developer]', listing)
