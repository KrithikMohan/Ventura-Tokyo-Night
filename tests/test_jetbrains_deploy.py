import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import deployment
from adapters import jetbrains


def _make_plugin_zip(path, version='0.2.3-experimental', since='243', until=None):
    until_attr = f' until-build="{until}"' if until else ''
    plugin_xml = f'''<idea-plugin>
  <idea-version since-build="{since}"{until_attr}/>
  <version>{version}</version>
  <id>{jetbrains.PLUGIN_ID}</id>
  <name>Ventura Tokyo Night Window Controls</name>
</idea-plugin>
'''.encode('utf-8')
    jar_buf = io.BytesIO()
    with zipfile.ZipFile(jar_buf, 'w') as jz:
        jz.writestr('META-INF/plugin.xml', plugin_xml)
        jz.writestr('io/github/krithikmohan/ventura/Marker.class', b'\xca\xfe\xba\xbe')
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr(f'{jetbrains.PLUGIN_DIR_NAME}/lib/ventura-tokyo-night-jetbrains-{version}.jar', jar_buf.getvalue())
    return path


def _make_ide(apps_root, slug, name, version, build, data_dir, with_jbr=True):
    ide_dir = apps_root / slug
    ide_dir.mkdir(parents=True, exist_ok=True)
    (ide_dir / 'product-info.json').write_text(json.dumps({
        'name': name,
        'version': version,
        'buildNumber': build,
        'dataDirectoryName': data_dir,
    }), encoding='utf-8')
    if with_jbr:
        jbr_bin = ide_dir / 'jbr' / 'bin'
        jbr_bin.mkdir(parents=True, exist_ok=True)
        for tool in ('java', 'javac'):
            p = jbr_bin / tool
            p.write_text('#!/bin/sh\n', encoding='utf-8')
            p.chmod(0o755)
    return ide_dir


class JetBrainsDeploymentTests(unittest.TestCase):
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
        self.apps = self.root / 'data' / 'JetBrains' / 'Toolbox' / 'apps'
        self.plugin_dir = self.root / 'generated' / 'jetbrains-plugin'

    def test_detect_compatibility_and_status_states(self):
        _make_ide(self.apps, 'pycharm', 'PyCharm', '2026.3', '263.7307.329', 'PyCharm2026.3')
        _make_ide(self.apps, 'intellij-idea', 'IntelliJ IDEA', '2026.3', '263.7307.200', 'IntelliJIdea2026.3')
        _make_ide(self.apps, 'android-studio', 'Android Studio', '2026.2', 'AI-262.10968.63', 'AndroidStudio2026.2.2', with_jbr=False)
        _make_ide(self.apps, 'old-ide', 'Old IDE', '2023.1', '231.9000.1', 'OldIde2023.1', with_jbr=False)

        zip_path = _make_plugin_zip(self.plugin_dir / 'build/distributions/ventura-tokyo-night-jetbrains-0.2.2-experimental.zip', version='0.2.2-experimental')
        # Install into PyCharm (enabled) and IntelliJ (disabled).
        rep0 = jetbrains.status(self.plugin_dir)
        by_slug = {i['slug']: i for i in rep0['ides']}
        self.assertTrue(by_slug['pycharm']['compatible'])
        self.assertTrue(by_slug['android-studio']['compatible'])
        self.assertFalse(by_slug['old-ide']['compatible'])
        self.assertFalse(by_slug['pycharm']['installed'])

        deployment.commit(jetbrains.plan_plugin_install(by_slug['pycharm'], zip_path, deployment.read))
        deployment.commit(jetbrains.plan_plugin_install(by_slug['intellij-idea'], zip_path, deployment.read))
        ij_cfg = Path(by_slug['intellij-idea']['config_dir'])
        ij_cfg.mkdir(parents=True, exist_ok=True)
        (ij_cfg / 'disabled_plugins.txt').write_text(jetbrains.PLUGIN_ID + '\n', encoding='utf-8')

        rep = jetbrains.status(self.plugin_dir)
        by_slug = {i['slug']: i for i in rep['ides']}
        self.assertTrue(by_slug['pycharm']['installed'])
        self.assertTrue(by_slug['pycharm']['enabled'])
        self.assertTrue(by_slug['pycharm']['runtime_verified'])
        self.assertTrue(by_slug['intellij-idea']['installed'])
        self.assertFalse(by_slug['intellij-idea']['enabled'])
        self.assertFalse(by_slug['android-studio']['installed'])
        self.assertFalse(by_slug['android-studio']['has_jbr'])

        # Incompatible IDE install must be refused.
        with self.assertRaisesRegex(ValueError, 'Incompatible artifact'):
            jetbrains.plan_plugin_install(by_slug['old-ide'], zip_path, deployment.read)

    def test_install_update_idempotency_unrelated_preservation_and_restore(self):
        _make_ide(self.apps, 'pycharm', 'PyCharm', '2026.3', '263.7307.329', 'PyCharm2026.3')
        plugins_dir = self.root / 'data' / 'JetBrains' / 'PyCharm2026.3'
        unrelated = plugins_dir / 'other-plugin' / 'lib' / 'other.jar'
        unrelated.parent.mkdir(parents=True, exist_ok=True)
        unrelated.write_bytes(b'keep-me')

        z_old = _make_plugin_zip(self.plugin_dir / 'build/distributions/ventura-tokyo-night-jetbrains-0.2.2-experimental.zip', version='0.2.2-experimental')
        ide = jetbrains.discover_ides()[0]
        changes1 = jetbrains.plan_plugin_install(ide, z_old, deployment.read)
        self.assertTrue(changes1)
        deployment.commit(changes1)

        # Idempotent repeat yields no operations.
        self.assertEqual(jetbrains.plan_plugin_install(ide, z_old, deployment.read), [])
        self.assertEqual(unrelated.read_bytes(), b'keep-me')

        # Upgrade to 0.2.4-experimental removes stale 0.2.2 JAR cleanly and preserves unrelated plugin.
        z_new = _make_plugin_zip(self.plugin_dir / 'build/distributions/ventura-tokyo-night-jetbrains-0.2.4-experimental.zip', version='0.2.4-experimental')
        changes2 = jetbrains.plan_plugin_install(ide, z_new, deployment.read)
        self.assertTrue(any(new is None for _, _, _, new, _ in changes2))
        deployment.commit(changes2)
        jars = sorted(p.name for p in (plugins_dir / jetbrains.PLUGIN_DIR_NAME / 'lib').glob('*.jar'))
        self.assertEqual(jars, ['ventura-tokyo-night-jetbrains-0.2.4-experimental.jar'])
        self.assertEqual(unrelated.read_bytes(), b'keep-me')

        # Status marks 0.2.4-experimental as unverified until live-checked (0.2.2 & 0.2.3 are verified).
        st = jetbrains.status(self.plugin_dir)['ides'][0]
        self.assertEqual(st['installed_version'], '0.2.4-experimental')
        self.assertFalse(st['runtime_verified'])
        self.assertIn('0.2.3-experimental', jetbrains.RUNTIME_VERIFIED_VERSIONS)

        # Restoring latest journal rolls back 0.2.4 -> 0.2.2 verbatim.
        deployment.restore()
        jars_after_restore = sorted(p.name for p in (plugins_dir / jetbrains.PLUGIN_DIR_NAME / 'lib').glob('*.jar'))
        self.assertEqual(jars_after_restore, ['ventura-tokyo-night-jetbrains-0.2.2-experimental.jar'])
        self.assertEqual(unrelated.read_bytes(), b'keep-me')


if __name__ == '__main__':
    unittest.main()
