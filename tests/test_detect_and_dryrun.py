"""Regression tests for Flatpak/native app detection and summarized dry-run output."""
import json
import os
from pathlib import Path
import stat
import subprocess
import unittest
from unittest.mock import patch

import deployment
import main
import test_project
from adapters.detect import discover

STALE_FLATPAKS = (
    'com.google.Chrome',
    'com.google.ChromeDev',
    'com.microsoft.Edge',
    'io.github.ungoogled_software.ungoogled_chromium',
    'org.chromium.Chromium',
)


def _fake_exe(bin_dir, name):
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / name
    path.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    path.chmod(0o755)
    return path


class DetectAndDryRun(unittest.TestCase):
    setUp = test_project.Offline.setUp
    cli = test_project.Offline.cli

    def _isolated_env(self, bin_dir):
        data_dirs = self.root / 'empty-data'
        data_dirs.mkdir(exist_ok=True)
        return patch.dict(os.environ, {
            'PATH': str(bin_dir),
            'XDG_DATA_DIRS': str(data_dirs),
        })

    def test_empty_flatpak_inventory_ignores_stale_dirs(self):
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        for app_id in STALE_FLATPAKS:
            (self.root / '.var/app' / app_id / 'config').mkdir(parents=True)

        fake_proc = subprocess.CompletedProcess(
            args=['flatpak', 'list', '--app', '--columns=application'],
            returncode=0,
            stdout='',
            stderr='',
        )
        _fake_exe(bin_dir, 'flatpak')
        with self._isolated_env(bin_dir), patch('adapters.detect.subprocess.run', return_value=fake_proc):
            found = discover()
            self.assertEqual(found['inventory']['flatpak']['status'], 'ok')
            self.assertEqual(found['inventory']['flatpak']['installed_count'], 0)
            self.assertEqual(found['flatpak'], [])
            self.assertEqual(sorted(found['stale']['flatpak']), sorted(STALE_FLATPAKS))

            # Ensure --auto-detect dry-run does NOT target any stale Flatpak directory.
            self.cli('generate', '--target', 'gtk3', '--target', 'gtk4') if False else None
            self.cli('generate', '--target', 'gtk3')
            self.cli('generate', '--target', 'gtk4')
            out = self.cli('apply', '--all-compatible', '--auto-detect', '--dry-run')
            for app_id in STALE_FLATPAKS:
                self.assertNotIn(app_id, out)
                self.assertFalse((self.root / '.var/app' / app_id / 'config/gtk-4.0').exists())

    def test_missing_flatpak_executable(self):
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        for app_id in STALE_FLATPAKS[:2]:
            (self.root / '.var/app' / app_id / 'config').mkdir(parents=True)

        with self._isolated_env(bin_dir):
            found = discover()
            self.assertEqual(found['inventory']['flatpak']['status'], 'missing_binary')
            self.assertEqual(found['flatpak'], [])
            self.assertEqual(len(found['stale']['flatpak']), 2)

    def test_flatpak_command_error(self):
        bin_dir = self.root / 'bin'
        _fake_exe(bin_dir, 'flatpak')
        (self.root / '.var/app/org.example.App/config').mkdir(parents=True)

        with self._isolated_env(bin_dir), patch(
            'adapters.detect.subprocess.run',
            side_effect=subprocess.CalledProcessError(1, 'flatpak'),
        ):
            found = discover()
            self.assertEqual(found['inventory']['flatpak']['status'], 'error')
            self.assertEqual(found['flatpak'], [])
            self.assertEqual(found['stale']['flatpak'], ['org.example.App'])

    def test_installed_flatpak_with_and_without_config_dir(self):
        bin_dir = self.root / 'bin'
        _fake_exe(bin_dir, 'flatpak')
        (self.root / '.var/app/org.installed.WithCfg/config').mkdir(parents=True)
        (self.root / '.var/app/org.stale.Leftover/config').mkdir(parents=True)
        # org.installed.NoCfg has NO ~/.var/app/.../config directory.

        fake_proc = subprocess.CompletedProcess(
            args=['flatpak', 'list', '--app', '--columns=application'],
            returncode=0,
            stdout='org.installed.WithCfg\norg.installed.NoCfg\n',
            stderr='',
        )
        with self._isolated_env(bin_dir), patch('adapters.detect.subprocess.run', return_value=fake_proc):
            found = discover()
            self.assertEqual(found['flatpak'], ['org.installed.WithCfg'])
            self.assertEqual(found['stale']['flatpak'], ['org.stale.Leftover'])
            self.assertEqual(found['installed_without_config']['flatpak'], ['org.installed.NoCfg'])

            # Apply --auto-detect must NOT create config dir for org.installed.NoCfg.
            self.cli('generate', '--target', 'gtk3')
            self.cli('generate', '--target', 'gtk4')
            self.cli('apply', '--all-compatible', '--auto-detect')
            self.assertTrue((self.root / '.var/app/org.installed.WithCfg/config/gtk-4.0/gtk.css').is_file())
            self.assertFalse((self.root / '.var/app/org.installed.NoCfg').exists())
            self.assertFalse((self.root / '.var/app/org.stale.Leftover/config/gtk-4.0').exists())
            self.cli('restore')

    def test_native_stale_vs_installed(self):
        bin_dir = self.root / 'bin'
        _fake_exe(bin_dir, 'firefox')
        _fake_exe(bin_dir, 'code')

        # Installed apps with configs
        ff_prof = self.root / '.mozilla/firefox/abc.default'
        ff_prof.mkdir(parents=True)
        (ff_prof / 'prefs.js').write_text('')
        (self.root / 'config/Code/User').mkdir(parents=True)
        (self.root / 'config/Code/User/settings.json').write_text('{}')

        # Uninstalled apps with leftover configs
        (self.root / 'config/google-chrome/Default').mkdir(parents=True)
        (self.root / 'config/google-chrome/Default/Preferences').write_text('{}')
        (self.root / 'config/discord').mkdir(parents=True)
        (self.root / 'config/JetBrains/PyCharm2026.1').mkdir(parents=True)
        (self.root / 'config/VSCodium/User').mkdir(parents=True)
        (self.root / 'config/VSCodium/User/settings.json').write_text('{}')

        with self._isolated_env(bin_dir):
            found = discover()
            self.assertEqual(found['gecko']['firefox'], [str(ff_prof)])
            self.assertEqual(found['vscode'], [str(self.root / 'config/Code/User')])
            self.assertEqual(found['chromium_flags'], {})
            self.assertIn('chrome', found['stale']['chromium_profiles'])
            self.assertIn('discord', found['stale']['electron'])
            self.assertIn(str(self.root / 'config/VSCodium/User'), found['stale']['vscode'])
            self.assertIn(str(self.root / 'config/JetBrains/PyCharm2026.1'), found['stale']['jetbrains'])

    def test_dry_run_summary_and_verbose(self):
        self.cli('generate', '--target', 'gtk3')
        self.cli('generate', '--target', 'gtk4')
        gtk4_css = self.root / 'config/gtk-4.0/gtk.css'
        gtk4_css.parent.mkdir(parents=True)
        gtk4_css.write_text('/* existing */\n')

        summary = self.cli('apply', '--all-compatible', '--dry-run')
        self.assertIn('Planned changes (dry-run):', summary)
        self.assertIn('1 merge (gtk.css)', summary)
        self.assertIn('create', summary)
        self.assertIn('--verbose', summary)
        # Individual SVG asset paths must NOT spam default dry-run output.
        self.assertNotIn('close-inactive-pressed.svg', summary)

        verbose = self.cli('apply', '--all-compatible', '--dry-run', '--verbose')
        self.assertIn('merge   file', verbose)
        self.assertIn('create  file', verbose)
        self.assertIn('close-inactive-pressed.svg', verbose)
        self.assertEqual(deployment.journals(), [])

        # Verify 'replace' classification on re-apply after a content change.
        self.cli('apply', '--target', 'gtk4')
        from design import config
        c = config()
        c['colors']['close'] = '#112233'
        with patch.object(main, 'config', return_value=c):
            self.cli('generate', '--target', 'gtk4')
            reapply_dry = self.cli('apply', '--target', 'gtk4', '--dry-run')
            self.assertIn('1 replace', reapply_dry)
        self.cli('restore')
