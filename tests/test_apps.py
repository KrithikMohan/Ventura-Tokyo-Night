import contextlib
import io
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import deployment
import test_project
from adapters.apps import vscode
from publish_tree import export, FILES


class Integrations(unittest.TestCase):
    setUp=test_project.Offline.setUp
    cli=test_project.Offline.cli

    def test_mixed_batch(self):
        self.cli('generate','--all','--skip-build')
        editor=self.root/'Code/User'
        browser=self.root/'profile'
        mail=self.root/'mail'
        vault=self.root/'vault/.obsidian'
        flat=self.root/'.var/app/org.example.Test/config'
        for path in [editor,browser,mail,vault,flat]:
            path.mkdir(parents=True)
        settings=editor/'settings.json'
        before=b'{ // local\n "other": {"window.titleBarStyle":"custom"},\n "window.titleBarStyle": "custom",\n}'
        settings.write_bytes(before)
        args=['apply','--all-compatible','--flatpak','org.example.Test']
        for key,path in [('firefox',browser),('thunderbird',mail),('obsidian',vault),('vscode',editor),
                         ('qt',self.root),('java',self.root),('electron',self.root),('graphics',self.root)]:
            args.extend(['--also',f'{key}={path}'])
        self.cli(*args,'--dry-run')
        self.assertFalse(deployment.journals())
        self.assertEqual(settings.read_bytes(),before)
        self.cli(*args)
        self.assertEqual(settings.read_bytes(),before.replace(b': "custom"',b': "native"'))
        self.assertIn('No changes',self.cli(*args))
        self.assertEqual(len(deployment.journals()),1)
        source=self.root/'ventura-tokyo-night'
        files=[flat/'gtk-4.0/gtk.css',flat/'gtk-3.0/gtk.css',browser/'chrome/userChrome.css',
               mail/'chrome/userChrome.css',vault/'snippets/ventura-tokyo-night.css',
               source/'qt/VenturaControls.hpp',source/'java/Ventura.java',source/'electron/tauri.js',
               source/'graphics/sdl-launch.sh']
        for path in files:
            self.assertTrue(path.is_file(),path)
        self.cli('restore')
        for path in files:
            self.assertFalse(path.exists())
        self.assertEqual(settings.read_bytes(),before)

    def test_editor_jsonc(self):
        fragment=b'{"window.titleBarStyle":"native"}'
        for text in (b'{}',b'\xef\xbb\xbf{/* comments */}',b'{"url":"https://example.org", "a":[1,],}'):
            updated=vscode(text,fragment)
            self.assertEqual(vscode(updated,fragment),updated)
            self.assertIn(b'"native"',updated)
        for text in (b'[]',b'{"bad":}',b'{"window.titleBarStyle":null}',
                     b'{"window.titleBarStyle":"a","window.titleBarStyle":"b"}'):
            with self.assertRaises(ValueError):
                vscode(text,fragment)

    def test_unsafe_destinations(self):
        with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
            self.cli('apply','--all-compatible','--flatpak','../../other')
        with self.assertRaises(ValueError):
            deployment.merge(b'/* macos-titlebar:managed */')
        self.cli('generate','--target','obsidian')
        path=self.root/'snippets/ventura-tokyo-night.css'
        path.parent.mkdir()
        path.write_bytes(b'personal')
        with self.assertRaises(ValueError):
            self.cli('apply','--target','obsidian','--app-config',str(self.root))
        self.assertEqual(path.read_bytes(),b'personal')

    def test_sdl_launcher(self):
        self.cli('generate','--target','graphics')
        out=subprocess.check_output(['/bin/sh',str(self.out/'graphics/sdl-launch.sh'),
            '/bin/sh','-c','echo "$SDL_VIDEO_WAYLAND_PREFER_LIBDECOR:$1"','demo','test arg'])
        self.assertEqual(out,b'1:test arg\n')

    def test_publication(self):
        dest=self.root/'export'
        with contextlib.redirect_stdout(io.StringIO()):
            export(dest)
        self.assertEqual({p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file()},set(FILES))
        self.assertFalse((dest/'.git').exists())
        with self.assertRaises(FileExistsError):
            export(dest)
