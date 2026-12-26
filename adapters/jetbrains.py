"""JetBrains IDE plugin detection, compatibility checks, build, and journaled deployment.

Reuses a single compatible plugin ZIP across installed JetBrains IDEs (PyCharm,
IntelliJ IDEA, Android Studio, CLion, WebStorm, etc.) using each IDE's bundled
data/plugins directory without modifying the IDE installation tree, downloading
additional IDEs/JDKs, or touching unrelated plugins and user settings.
"""
import io
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

PLUGIN_ID = 'io.github.krithikmohan.ventura-tokyo-night'
PLUGIN_DIR_NAME = 'ventura-tokyo-night-jetbrains'
# Versions previously reported live-verified by the desktop owner.
RUNTIME_VERIFIED_VERSIONS = frozenset({'0.2.2-experimental', '0.2.3-experimental'})


def _xdg(name, default):
    val = os.environ.get(f'XDG_{name}_HOME', '')
    p = Path(val)
    return p if p.is_absolute() else Path.home() / default


def _extract_branch(build_str):
    """Extract numeric IntelliJ Platform branch (e.g. '263', '262') from a build string."""
    if not build_str:
        return None
    m = re.search(r'(\d{3})', str(build_str))
    return int(m.group(1)) if m else None


def _parse_plugin_xml(xml_bytes):
    root = ET.fromstring(xml_bytes)
    idea_ver = root.find('idea-version')
    return {
        'id': (root.findtext('id') or '').strip() or None,
        'name': (root.findtext('name') or '').strip() or None,
        'version': (root.findtext('version') or '').strip() or None,
        'since_build': idea_ver.get('since-build') if idea_ver is not None else None,
        'until_build': idea_ver.get('until-build') if idea_ver is not None else None,
    }


def read_artifact_metadata(zip_path):
    """Inspect a built JetBrains plugin ZIP and return its META-INF/plugin.xml metadata."""
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        return None
    with zipfile.ZipFile(zip_path) as zf:
        jars = [n for n in zf.namelist() if n.endswith('.jar') and '/lib/' in n]
        for jar_name in sorted(jars):
            with zipfile.ZipFile(io.BytesIO(zf.read(jar_name))) as jz:
                if 'META-INF/plugin.xml' in jz.namelist():
                    meta = _parse_plugin_xml(jz.read('META-INF/plugin.xml'))
                    meta['artifact_path'] = str(zip_path)
                    meta['artifact_size'] = zip_path.stat().st_size
                    return meta
    return None


def find_latest_artifact(plugin_dir):
    """Return (zip_path, metadata) for the newest built plugin ZIP, or (None, None)."""
    dist_dir = Path(plugin_dir) / 'build' / 'distributions'
    if not dist_dir.is_dir():
        return None, None
    candidates = sorted(
        dist_dir.glob('ventura-tokyo-night-jetbrains-*.zip'),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    for zip_path in candidates:
        try:
            meta = read_artifact_metadata(zip_path)
        except (OSError, zipfile.BadZipFile, ET.ParseError):
            continue
        if meta and meta.get('id') == PLUGIN_ID:
            return zip_path, meta
    return None, None


def is_build_compatible(ide_build, since_build, until_build=None):
    """Compare an IDE build number against plugin since-build / until-build."""
    branch = _extract_branch(ide_build)
    since = _extract_branch(since_build)
    until = _extract_branch(until_build) if until_build else None
    if branch is None or since is None:
        return None
    if branch < since:
        return False
    if until is not None and branch > until:
        return False
    return True


def _vendor_subdir(data_dir_name):
    return 'Google' if (data_dir_name or '').startswith('AndroidStudio') else 'JetBrains'


def _read_installed_plugin_version(plugins_dir):
    target_dir = Path(plugins_dir) / PLUGIN_DIR_NAME / 'lib'
    if not target_dir.is_dir():
        return None
    for jar_path in sorted(target_dir.glob('*.jar')):
        try:
            with zipfile.ZipFile(jar_path) as jz:
                if 'META-INF/plugin.xml' in jz.namelist():
                    meta = _parse_plugin_xml(jz.read('META-INF/plugin.xml'))
                    if meta.get('id') == PLUGIN_ID:
                        return meta.get('version')
        except (OSError, zipfile.BadZipFile, ET.ParseError):
            continue
    return None


def _is_plugin_enabled(config_dir):
    disabled_file = Path(config_dir) / 'disabled_plugins.txt'
    if not disabled_file.is_file():
        return True
    try:
        entries = {ln.strip() for ln in disabled_file.read_text(encoding='utf-8').splitlines() if ln.strip()}
    except OSError:
        return None
    return PLUGIN_ID not in entries


def discover_ides(search_roots=None):
    """Discover installed JetBrains IDEs via product-info.json without modifying anything."""
    data_home = _xdg('DATA', '.local/share')
    config_home = _xdg('CONFIG', '.config')
    if search_roots is None:
        search_roots = [data_home / 'JetBrains' / 'Toolbox' / 'apps']

    ides = []
    seen = set()
    for root in search_roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            info_path = entry / 'product-info.json'
            if not entry.is_dir() or not info_path.is_file():
                continue
            resolved = str(entry.resolve())
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                info = json.loads(info_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            data_dir = info.get('dataDirectoryName') or ''
            vendor = _vendor_subdir(data_dir)
            plugins_dir = data_home / vendor / data_dir if data_dir else None
            config_dir = config_home / vendor / data_dir if data_dir else None
            jbr_dir = entry / 'jbr'
            has_jbr = (jbr_dir / 'bin' / 'java').is_file() and (jbr_dir / 'bin' / 'javac').is_file()
            ides.append({
                'slug': entry.name,
                'name': info.get('name') or entry.name,
                'version': info.get('version'),
                'build': info.get('buildNumber'),
                'data_dir': data_dir,
                'ide_path': str(entry),
                'has_jbr': has_jbr,
                'plugins_dir': str(plugins_dir) if plugins_dir else None,
                'config_dir': str(config_dir) if config_dir else None,
            })
    return ides


def status(plugin_dir, search_roots=None):
    """Build a structured status report distinguishing installed, enabled,
    compatible, and runtime-verified states for every detected IDE.
    """
    zip_path, art_meta = find_latest_artifact(plugin_dir)
    ides = []
    for ide in discover_ides(search_roots=search_roots):
        plugins_dir = Path(ide['plugins_dir']) if ide['plugins_dir'] else None
        config_dir = Path(ide['config_dir']) if ide['config_dir'] else None
        installed_version = _read_installed_plugin_version(plugins_dir) if plugins_dir else None
        installed = installed_version is not None
        enabled = (_is_plugin_enabled(config_dir) if config_dir else None) if installed else False
        compatible = (
            is_build_compatible(ide['build'], art_meta.get('since_build'), art_meta.get('until_build'))
            if art_meta
            else None
        )
        runtime_verified = bool(installed and installed_version in RUNTIME_VERIFIED_VERSIONS)
        ides.append({
            **ide,
            'installed': installed,
            'installed_version': installed_version,
            'enabled': enabled,
            'compatible': compatible,
            'runtime_verified': runtime_verified,
            'update_available': bool(
                installed and art_meta and art_meta.get('version') and installed_version != art_meta.get('version')
            ),
        })
    return {
        'artifact': art_meta,
        'artifact_path': str(zip_path) if zip_path else None,
        'ides': ides,
    }


def plan_plugin_install(ide, zip_path, read_fn):
    """Yield deployment.commit()-compatible operations for installing/updating
    a single plugin ZIP into one IDE's plugins directory without touching any
    unrelated plugin or user configuration file.
    """
    art_meta = read_artifact_metadata(zip_path)
    if not art_meta or art_meta.get('id') != PLUGIN_ID:
        raise ValueError(f'Invalid Ventura JetBrains plugin artifact: {zip_path}')
    compat = is_build_compatible(ide['build'], art_meta.get('since_build'), art_meta.get('until_build'))
    if compat is False:
        raise ValueError(
            f"Incompatible artifact {art_meta.get('version')} "
            f"(since={art_meta.get('since_build')}, until={art_meta.get('until_build')}) "
            f"for {ide['name']} build {ide['build']}"
        )
    if not ide.get('plugins_dir'):
        raise ValueError(f"Could not determine plugins directory for {ide['name']}")

    plugins_dir = Path(ide['plugins_dir'])
    plugin_root = plugins_dir / PLUGIN_DIR_NAME
    desired = {}
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = Path(info.filename)
            if '..' in rel.parts or rel.is_absolute():
                raise ValueError(f'Refusing unsafe path in plugin ZIP: {info.filename}')
            if rel.parts[0] != PLUGIN_DIR_NAME:
                raise ValueError(f'Unexpected plugin archive root {rel.parts[0]!r}; expected {PLUGIN_DIR_NAME!r}')
            dest = plugins_dir / rel
            desired[str(dest)] = (zf.read(info.filename), 0o644)

    changes = []
    # Remove stale files inside our own plugin directory (e.g. older versioned JAR)
    # while never touching sibling plugin directories.
    if plugin_root.is_dir():
        for existing in sorted(plugin_root.rglob('*')):
            if existing.is_file() and str(existing) not in desired:
                before = read_fn(existing)
                changes.append(('file', str(existing), before, None, 0o644))

    for dest_str, (after, mode) in sorted(desired.items()):
        dest = Path(dest_str)
        before = read_fn(dest)
        if before != after:
            changes.append(('file', dest_str, before, after, mode))
    return changes


def select_build_ide(ide_path=None, search_roots=None):
    """Select an explicit IDE path or the first detected IDE with a bundled JBR JDK."""
    if ide_path is not None:
        p = Path(ide_path)
        if not ((p / 'jbr' / 'bin' / 'java').is_file() and (p / 'jbr' / 'bin' / 'javac').is_file()):
            raise ValueError(f'Expected bundled JBR java/javac under {p / "jbr" / "bin"}')
        return p
    for ide in discover_ides(search_roots=search_roots):
        if ide['has_jbr']:
            return Path(ide['ide_path'])
    raise ValueError(
        'No installed JetBrains IDE with bundled JBR JDK (java + javac) found; '
        'pass --ide-path /path/to/pycharm.'
    )


def build_plugin(plugin_dir, ide_path=None, search_roots=None, template_script=None):
    """Run build-with-jbr.sh against a local installed IDE (never downloads IDEs/JDKs)."""
    script = Path(plugin_dir) / 'build-with-jbr.sh'
    if not script.is_file():
        raise ValueError(f'Missing {script}; run: python3 main.py generate --target jetbrains-plugin')
    if template_script is None:
        candidate = Path(__file__).resolve().parents[1] / 'templates' / 'jetbrains-plugin' / 'build-with-jbr.sh'
        if candidate.is_file():
            template_script = candidate
    if template_script is not None and script.read_bytes() != Path(template_script).read_bytes():
        raise ValueError(
            f'Generated build script {script} differs from trusted template {template_script}. '
            f'Regenerate with: python3 main.py generate --target jetbrains-plugin'
        )
    target_ide = select_build_ide(ide_path=ide_path, search_roots=search_roots)
    subprocess.run(['sh', str(script), str(target_ide)], check=True)
    zip_path, meta = find_latest_artifact(plugin_dir)
    if zip_path is None:
        raise ValueError('Plugin build finished without producing a ZIP artifact')
    return zip_path, meta
