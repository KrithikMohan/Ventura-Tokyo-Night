"""Phase 4 regression tests: historical journal compatibility, marker safety,
F-10 pruned M3E import closures, and F-18 obsolete config cleanup.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import deployment
import doctor
from design import config
from theme.m3e.extensions import reachable_js_modules
from theme.tokens import ROOT


def _write_journal(state_dir, stamp, rows, committed=False, marker_bytes=None):
    jp = state_dir / f'{stamp}.pending'
    data = json.dumps(rows).encode('utf-8')
    deployment.atomic(jp, data, 0o600)
    if committed:
        deployment._mark_committed(jp)
    if marker_bytes is not None:
        deployment.atomic(deployment._committed_marker(jp), marker_bytes, 0o600)
    return jp


def _commit_quiet(*args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return deployment.commit(*args, **kwargs)


class Phase4QualityTests(unittest.TestCase):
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
        self.sdir = self.root / 'state/ventura-tokyo-night'

    # ── Priority Correction: historical legacy journals without markers ──────

    def test_legacy_chain_abcd_without_markers_is_superseded_not_incomplete(self):
        f = self.root / 'buttons.css'
        f.write_bytes(b'D')
        j1 = _write_journal(self.sdir, '20261201T000001.000000Z', [['file', str(f), deployment.encode(b'A'), deployment.encode(b'B'), 0o644]])
        j2 = _write_journal(self.sdir, '20261202T000001.000000Z', [['file', str(f), deployment.encode(b'B'), deployment.encode(b'C'), 0o644]])
        j3 = _write_journal(self.sdir, '20261203T000001.000000Z', [['file', str(f), deployment.encode(b'C'), deployment.encode(b'D'), 0o644]])

        self.assertEqual(deployment.journal_state(j1), 'superseded')
        self.assertEqual(deployment.journal_state(j2), 'superseded')
        self.assertEqual(deployment.journal_state(j3), 'complete')
        self.assertEqual(deployment.incomplete_journals(), [])

        # Future deployment D -> E must succeed cleanly.
        _commit_quiet([('file', str(f), b'D', b'E', 0o644)])
        self.assertEqual(f.read_bytes(), b'E')
        self.assertEqual(deployment.incomplete_journals(), [])

    def test_legacy_overlapping_multitarget_and_modern_handoff(self):
        gtk = self.root / 'config/gtk-4.0/ventura-tokyo-night/buttons.css'
        jar_old = self.root / 'data/JetBrains/PyCharm/ventura-tokyo-night-jetbrains/lib/0.2.2.jar'
        jar_new = self.root / 'data/JetBrains/PyCharm/ventura-tokyo-night-jetbrains/lib/0.2.3.jar'
        gtk.parent.mkdir(parents=True, exist_ok=True)
        jar_new.parent.mkdir(parents=True, exist_ok=True)
        gtk.write_bytes(b'css-v2')
        jar_new.write_bytes(b'jar-023')

        j_legacy_css = _write_journal(self.sdir, '20261210T000001.000000Z', [
            ['file', str(gtk), deployment.encode(b'css-v0'), deployment.encode(b'css-v1'), 0o644],
        ])
        j_legacy_jb = _write_journal(self.sdir, '20261211T000001.000000Z', [
            ['file', str(jar_old), None, deployment.encode(b'jar-022'), 0o644],
        ])
        # Modern committed update supersedes both legacy journals.
        j_modern = _write_journal(self.sdir, '20261225T000001.000000Z', [
            ['file', str(gtk), deployment.encode(b'css-v1'), deployment.encode(b'css-v2'), 0o644],
            ['file', str(jar_old), deployment.encode(b'jar-022'), None, 0o644],
            ['file', str(jar_new), None, deployment.encode(b'jar-023'), 0o644],
        ], committed=True)

        self.assertEqual(deployment.journal_state(j_legacy_css), 'superseded')
        self.assertEqual(deployment.journal_state(j_legacy_jb), 'superseded')
        self.assertEqual(deployment.journal_state(j_modern), 'complete')
        self.assertEqual(deployment.incomplete_journals(), [])

    def test_ambiguous_legacy_and_genuinely_interrupted_legacy(self):
        # Ambiguous: unchained external edit on legacy journal (cannot prove pass/fail).
        fa = self.root / 'ambig.css'
        fa.write_bytes(b'external-edit')
        ja = _write_journal(self.sdir, '20261201T000001.000000Z', [
            ['file', str(fa), deployment.encode(b'old'), deployment.encode(b'new'), 0o644],
        ])
        self.assertEqual(deployment.journal_state(ja), 'ambiguous')
        # Ambiguous warns in doctor (not ERROR, does not recommend blind restore!).
        rep, code = doctor.run_doctor(target='gnome-shell-ext', output_dir=self.root / 'gen')
        self.assertEqual(code, 0)
        self.assertIn('Ambiguous legacy journal', rep.format())
        self.assertIn('do not blindly restore', rep.format())

        # Interrupted legacy: row 1 landed, row 2 still at old -> confirmed 'incomplete' (ERROR).
        f1 = self.root / 'i1.css'
        f2 = self.root / 'i2.css'
        f1.write_bytes(b'new1')
        f2.write_bytes(b'old2')
        ji = _write_journal(self.sdir, '20261202T000001.000000Z', [
            ['file', str(f1), deployment.encode(b'old1'), deployment.encode(b'new1'), 0o644],
            ['file', str(f2), deployment.encode(b'old2'), deployment.encode(b'new2'), 0o644],
        ])
        self.assertEqual(deployment.journal_state(ji), 'incomplete')
        self.assertIn(ji, deployment.incomplete_journals())

    def test_orphaned_and_mismatched_completion_markers_ignored(self):
        f1 = self.root / 'm1.txt'
        f2 = self.root / 'm2.txt'
        f1.write_bytes(b'new1')
        f2.write_bytes(b'old2')
        # Mismatched SHA-256 marker must NEVER promote an interrupted tx to committed.
        jm = _write_journal(
            self.sdir,
            '20261225T000002.000000Z',
            [
                ['file', str(f1), deployment.encode(b'old1'), deployment.encode(b'new1'), 0o600],
                ['file', str(f2), deployment.encode(b'old2'), deployment.encode(b'new2'), 0o600],
            ],
            marker_bytes=b'0' * 64 + b'\n',
        )
        self.assertEqual(deployment.journal_state(jm), 'incomplete')
        self.assertIn(jm, deployment.incomplete_journals())

        # Orphaned marker without a .pending file is flagged as WARNING in doctor.
        orphan = self.sdir / '20261220T000000.000000Z.pending.committed'
        deployment.atomic(orphan, b'deadbeef\n', 0o600)
        self.assertIn(orphan, deployment._orphaned_markers())

    def test_marker_write_failure_and_partial_multitarget_restore(self):
        f = self.root / 'ok.txt'
        f.write_bytes(b'old')
        with patch.object(deployment, '_mark_committed', side_effect=OSError('marker disk full')):
            with self.assertRaisesRegex(RuntimeError, 'completion marker failed'):
                _commit_quiet([('file', str(f), b'old', b'new', 0o600)])
        self.assertEqual(f.read_bytes(), b'new')
        self.assertEqual(len(deployment.journals()), 1)

        # Fresh multi-target committed journal: partial restore keeps valid marker on remaining rows.
        jb = self.root / 'data/JetBrains/PyCharm/ventura-tokyo-night-jetbrains/lib/p.jar'
        gtk = self.root / 'config/gtk-4.0/ventura-tokyo-night/buttons.css'
        gtk.parent.mkdir(parents=True, exist_ok=True)
        gtk.write_bytes(b'old-gtk')
        _commit_quiet([
            ('file', str(jb), None, b'jar-v1', 0o644),
            ('file', str(gtk), b'old-gtk', b'new-gtk', 0o644),
        ])
        jp = deployment.journals()[-1]
        self.assertTrue(deployment._has_valid_committed_marker(jp))
        with contextlib.redirect_stdout(io.StringIO()):
            deployment.restore(target='jetbrains-plugin')
        self.assertFalse(jb.exists())
        self.assertEqual(gtk.read_bytes(), b'new-gtk')
        self.assertTrue(deployment._has_valid_committed_marker(jp))
        self.assertEqual(deployment.journal_state(jp), 'complete')

    # ── F-10: Pruned M3E packages contain zero unreachable JS ────────────────

    def test_pruned_m3e_extensions_have_zero_unreachable_js(self):
        for target in ('m3e-status-bar', 'm3e-motion', 'm3e-extensions'):
            root = ROOT / 'generated' / target
            if not root.is_dir():
                self.skipTest(f'{root} not generated')
            files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}
            all_js = {k for k in files if k.endswith('.js')}
            reach = reachable_js_modules(files)
            self.assertEqual(all_js - reach, set(), f'Unreachable JS left in {target}')
        self.assertFalse((ROOT / 'generated/m3e-status-bar/volume.js').exists())
        self.assertFalse((ROOT / 'generated/m3e-motion/components/menus.js').exists())
        self.assertFalse((ROOT / 'generated/m3e-extensions/m3e/pattern.js').exists())

    # ── Final closeout: partial chain, same-file guard & obsolete cleanup ────

    def test_partial_legacy_chain_stays_incomplete_and_same_file_protected(self):
        fa = self.root / 'a.css'
        fb = self.root / 'b.css'
        fa.write_bytes(b'A2')
        fb.write_bytes(b'B0')  # row b never landed!
        j1 = _write_journal(self.sdir, '20261201T000001.000000Z', [
            ['file', str(fa), deployment.encode(b'A0'), deployment.encode(b'A1'), 0o644],
            ['file', str(fb), deployment.encode(b'B0'), deployment.encode(b'B1'), 0o644],
        ])
        _write_journal(self.sdir, '20261202T000001.000000Z', [
            ['file', str(fa), deployment.encode(b'A1'), deployment.encode(b'A2'), 0o644],
        ], committed=True)
        # Row a is chained, row b is still at old -> confirmed 'incomplete' (must block!).
        self.assertEqual(deployment.journal_state(j1), 'incomplete')
        self.assertIn(j1, deployment.incomplete_journals())
        with self.assertRaisesRegex(RuntimeError, 'Incomplete transaction detected'):
            _commit_quiet([('file', str(self.root / 'c.css'), None, b'C1', 0o644)])

    def test_ambiguous_legacy_still_protects_same_managed_file(self):
        ext_dir = self.root / 'data/gnome-shell/extensions/status-bar@maximeallanic.github.io'
        ext_file = ext_dir / 'extension.js'
        ext_dir.mkdir(parents=True, exist_ok=True)
        ext_file.write_bytes(b'user-edited-ext')
        ja = _write_journal(self.sdir, '20261201T000001.000000Z', [
            ['file', str(ext_file), deployment.encode(b'orig'), deployment.encode(b'v1'), 0o644],
        ])
        self.assertEqual(deployment.journal_state(ja), 'ambiguous')
        # Same-file overwrite MUST be rejected by verify_owned().
        with self.assertRaisesRegex(ValueError, 'Locally edited managed file'):
            list(deployment.plan('m3e-status-bar', {'extension.js': b'v2'}, None))
        # Unrelated file deploy is NOT falsely blocked.
        other = self.root / 'unrelated.txt'
        _commit_quiet([('file', str(other), None, b'ok', 0o644)])
        self.assertEqual(other.read_bytes(), b'ok')

    def test_obsolete_shell_file_cleanup_preserves_unknown_and_edited(self):
        ext_dir = self.root / 'data/gnome-shell/extensions/status-bar@maximeallanic.github.io'
        old_owned = ext_dir / 'volume.js'
        old_edited = ext_dir / 'edited-old.js'
        unknown = ext_dir / 'user-note.txt'
        kept = ext_dir / 'extension.js'

        # Initial journaled install of extension.js + volume.js + edited-old.js.
        _commit_quiet([
            ('file', str(kept), None, b'ext-v1', 0o644),
            ('file', str(old_owned), None, b'vol-v1', 0o644),
            ('file', str(old_edited), None, b'ed-v1', 0o644),
        ])
        # User edits edited-old.js externally and drops an unknown file.
        old_edited.write_bytes(b'user-modified')
        unknown.write_bytes(b'keep-me')

        # Updated package omits volume.js and edited-old.js.
        ops = list(deployment.plan('m3e-status-bar', {'extension.js': b'ext-v2'}, None))
        removed = {key for kind, key, _old, new, _mode in ops if new is None}
        self.assertEqual(removed, {str(old_owned)})

        # Dry-run shows removal without deleting.
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            deployment.commit(ops, dry=True)
        self.assertIn('remove', buf.getvalue())
        self.assertTrue(old_owned.exists())

        # Apply removes ONLY the owned unmodified obsolete file; preserves unknown & edited.
        _commit_quiet(ops)
        self.assertFalse(old_owned.exists())
        self.assertEqual(old_edited.read_bytes(), b'user-modified')
        self.assertEqual(unknown.read_bytes(), b'keep-me')
        self.assertEqual(kept.read_bytes(), b'ext-v2')

        # Restore brings back volume.js and reverts extension.js cleanly.
        with contextlib.redirect_stdout(io.StringIO()):
            deployment.restore(target='m3e-status-bar')
        self.assertEqual(old_owned.read_bytes(), b'vol-v1')
        self.assertEqual(kept.read_bytes(), b'ext-v1')
        self.assertEqual(old_edited.read_bytes(), b'user-modified')
        self.assertEqual(unknown.read_bytes(), b'keep-me')

    # ── F-18: Removed obsolete chromium_margin_left_adjust key ───────────────

    def test_obsolete_chromium_margin_left_adjust_removed(self):
        c = config()
        self.assertNotIn('chromium_margin_left_adjust', c['alignment'])


if __name__ == '__main__':
    unittest.main()
