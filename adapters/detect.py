"""Read-only local discovery of installed applications and configuration roots.

Principles:
1. Never treat an existing configuration directory alone as proof that an
   application is installed.
2. Distinguish clearly between:
   - installed applications with existing config (eligible for --auto-detect)
   - installed applications missing a config dir (never created automatically)
   - stale/leftover config directories for uninstalled apps (never targeted)
3. Respect XDG_CONFIG_HOME / XDG_DATA_HOME / HOME / PATH so unit tests run
   completely isolated in temporary directories and never probe the live desktop.
"""
import configparser
import json
import os
import shutil
import subprocess
from pathlib import Path


def _home():
    return Path.home()


def _config_home():
    val = os.environ.get('XDG_CONFIG_HOME', '')
    p = Path(val)
    return p if p.is_absolute() else _home() / '.config'


def _data_home():
    val = os.environ.get('XDG_DATA_HOME', '')
    p = Path(val)
    return p if p.is_absolute() else _home() / '.local' / 'share'


def _flatpak_inventory():
    """Query installed Flatpak application IDs via `flatpak list`.

    Returns (status, installed_ids_set, error_message_or_None).
    status is one of: 'ok', 'missing_binary', 'error'.
    """
    if not shutil.which('flatpak'):
        return 'missing_binary', set(), None
    try:
        proc = subprocess.run(
            ['flatpak', 'list', '--app', '--columns=application'],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except FileNotFoundError:
        return 'missing_binary', set(), None
    except (OSError, subprocess.SubprocessError) as exc:
        return 'error', set(), str(exc)
    ids = {ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and '.' in ln.strip()}
    return 'ok', ids, None


def _desktop_entry_dirs():
    """Return candidate .desktop application directories respecting env overrides."""
    dirs = [_data_home() / 'applications']
    extra = os.environ.get('XDG_DATA_DIRS')
    if extra:
        for part in extra.split(os.pathsep):
            if part and Path(part).is_absolute():
                dirs.append(Path(part) / 'applications')
    else:
        dirs.extend([
            Path('/usr/local/share/applications'),
            Path('/usr/share/applications'),
            Path('/var/lib/snapd/desktop/applications'),
        ])
    return dirs


def _desktop_ids():
    ids = set()
    for d in _desktop_entry_dirs():
        if not d.is_dir():
            continue
        try:
            for entry in d.glob('*.desktop'):
                ids.add(entry.stem.lower())
        except OSError:
            pass
    return ids


def _is_native_installed(executables, desktop_hints=(), flatpak_ids=(), installed_flatpaks=()):
    """Check whether an app is actually installed by executable, .desktop, or Flatpak ID."""
    if any(shutil.which(exe) for exe in executables):
        return True
    if installed_flatpaks and any(fid in installed_flatpaks for fid in flatpak_ids):
        return True
    if desktop_hints:
        present = _desktop_ids()
        for hint in desktop_hints:
            h = hint.lower()
            if h in present or any(h in stem for stem in present):
                return True
    return False


def _gecko_profiles(base_dir):
    profiles = []
    if not base_dir.is_dir():
        return profiles
    ini = base_dir / 'profiles.ini'
    if ini.is_file():
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read(ini, encoding='utf-8')
            for sec in cp.sections():
                if not sec.startswith('Profile'):
                    continue
                rel = cp.get(sec, 'IsRelative', fallback='1') == '1'
                raw = cp.get(sec, 'Path', fallback='')
                if not raw:
                    continue
                p = (base_dir / raw) if rel else Path(raw)
                if p.is_dir() and p not in profiles:
                    profiles.append(p)
        except (configparser.Error, OSError):
            pass
    if not profiles:
        for child in sorted(base_dir.iterdir()):
            if child.is_dir() and (child / 'prefs.js').is_file():
                profiles.append(child)
    return profiles


# App installation indicators (executables, .desktop hints, Flatpak IDs).
GECKO_SPECS = {
    'firefox': (
        ['firefox', 'firefox-esr'],
        ['firefox'],
        ['org.mozilla.firefox'],
        lambda home, cfg: [home / '.mozilla' / 'firefox', cfg / 'mozilla' / 'firefox'],
    ),
    'thunderbird': (
        ['thunderbird'],
        ['thunderbird'],
        ['org.mozilla.Thunderbird'],
        lambda home, cfg: [home / '.thunderbird', cfg / 'thunderbird'],
    ),
    'librewolf': (
        ['librewolf'],
        ['librewolf'],
        ['io.gitlab.librewolf-community'],
        lambda home, cfg: [home / '.librewolf', cfg / 'librewolf'],
    ),
    'waterfox': (
        ['waterfox'],
        ['waterfox'],
        ['net.waterfox.waterfox'],
        lambda home, cfg: [home / '.waterfox', cfg / 'waterfox'],
    ),
    'floorp': (
        ['floorp'],
        ['floorp'],
        ['one.ablaze.floorp'],
        lambda home, cfg: [home / '.floorp', cfg / 'floorp'],
    ),
    'zen': (
        ['zen-browser', 'zen'],
        ['zen-browser', 'app.zen_browser.zen'],
        ['app.zen_browser.zen'],
        lambda home, cfg: [home / '.zen', cfg / 'zen'],
    ),
}

VSCODE_SPECS = {
    'Code': (['code'], ['code.desktop', 'visual-studio-code'], ['com.visualstudio.code']),
    'VSCodium': (['codium', 'vscodium'], ['codium', 'vscodium'], ['com.vscodium.codium']),
    'Code - OSS': (['code-oss'], ['code-oss'], []),
    'Code - Insiders': (['code-insiders'], ['code-insiders'], ['com.visualstudio.code.insiders']),
    'Cursor': (['cursor'], ['cursor'], []),
}

CHROMIUM_SPECS = {
    'brave-flags': (
        'brave-flags.conf',
        'brave',
        ['brave', 'brave-browser'],
        ['brave-browser', 'com.brave.Browser'],
        ['com.brave.Browser'],
        ['BraveSoftware/Brave-Browser/Default'],
    ),
    'chromium-flags': (
        'chromium-flags.conf',
        'chromium',
        ['chromium', 'chromium-browser'],
        ['chromium'],
        ['org.chromium.Chromium'],
        ['chromium/Default'],
    ),
    'chrome-flags': (
        'chrome-flags.conf',
        'chrome',
        ['google-chrome-stable', 'google-chrome'],
        ['google-chrome'],
        ['com.google.Chrome'],
        ['google-chrome/Default'],
    ),
}

EXTRA_CHROMIUM_SPECS = {
    'edge': (['microsoft-edge-stable', 'microsoft-edge'], ['microsoft-edge'], ['com.microsoft.Edge'], 'microsoft-edge/Default'),
    'vivaldi': (['vivaldi-stable', 'vivaldi'], ['vivaldi'], ['com.vivaldi.Vivaldi'], 'vivaldi/Default'),
    'opera': (['opera'], ['opera'], ['com.opera.Opera'], 'opera/Default'),
}

ELECTRON_SPECS = {
    'slack': (['slack'], ['slack'], ['com.slack.Slack'], 'Slack'),
    'discord': (['discord'], ['discord'], ['com.discordapp.Discord'], 'discord'),
    'signal': (['signal-desktop'], ['signal-desktop', 'org.signal.Signal'], ['org.signal.Signal'], 'Signal'),
    'github-desktop': (['github-desktop'], ['github-desktop', 'io.github.shiftey.Desktop'], ['io.github.shiftey.Desktop'], 'GitHub Desktop'),
}

JETBRAINS_SPECS = (
    ('PyCharm', ['pycharm', 'pycharm-professional', 'pycharm-community'], ['jetbrains-pycharm', 'pycharm']),
    ('IntelliJIdea', ['idea', 'intellij-idea-ultimate-edition', 'intellij-idea-community-edition'], ['jetbrains-idea', 'intellij']),
    ('AndroidStudio', ['android-studio', 'studio'], ['android-studio', 'jetbrains-studio']),
    ('CLion', ['clion'], ['jetbrains-clion', 'clion']),
    ('WebStorm', ['webstorm'], ['jetbrains-webstorm', 'webstorm']),
    ('GoLand', ['goland'], ['jetbrains-goland', 'goland']),
    ('Rider', ['rider'], ['jetbrains-rider', 'rider']),
    ('RustRover', ['rustrover'], ['jetbrains-rustrover', 'rustrover']),
    ('DataGrip', ['datagrip'], ['jetbrains-datagrip', 'datagrip']),
    ('PhpStorm', ['phpstorm'], ['jetbrains-phpstorm', 'phpstorm']),
    ('RubyMine', ['rubymine'], ['jetbrains-rubymine', 'rubymine']),
)


def discover():
    """Return a dict describing detected installed apps, stale configs, and
    installed apps lacking a config directory. Strictly read-only.
    """
    home = _home()
    cfg = _config_home()
    data = _data_home()

    fp_status, fp_installed, fp_error = _flatpak_inventory()
    fp_info = {'status': fp_status, 'installed_count': len(fp_installed)}
    if fp_error:
        fp_info['error'] = fp_error

    found = {
        'gtk': [],
        'flatpak': [],
        'gecko': {},
        'vscode': [],
        'obsidian': [],
        'chromium_flags': {},
        'chromium_profiles': {},
        'jetbrains': [],
        'electron': {},
        'extensions': {},
        'inventory': {'flatpak': fp_info},
        'stale': {
            'flatpak': [],
            'gecko': {},
            'vscode': [],
            'obsidian': [],
            'chromium_flags': {},
            'chromium_profiles': {},
            'jetbrains': [],
            'electron': {},
        },
        'installed_without_config': {
            'flatpak': [],
            'chromium_flags': [],
        },
    }

    if cfg.is_dir():
        found['gtk'].append(str(cfg))

    # Flatpak: ONLY apps confirmed in `flatpak list --app --columns=application`.
    flatpak_root = home / '.var' / 'app'
    seen_fp_dirs = set()
    if flatpak_root.is_dir():
        for app_dir in sorted(flatpak_root.iterdir()):
            if not app_dir.is_dir() or '.' not in app_dir.name:
                continue
            app_cfg = app_dir / 'config'
            if not app_cfg.is_dir():
                continue
            app_id = app_dir.name
            seen_fp_dirs.add(app_id)
            if app_id in fp_installed:
                found['flatpak'].append(app_id)
            else:
                found['stale']['flatpak'].append(app_id)
    for app_id in sorted(fp_installed):
        if app_id not in seen_fp_dirs:
            found['installed_without_config']['flatpak'].append(app_id)

    # Gecko browsers/mail
    for name, (exes, hints, fp_ids, roots_fn) in GECKO_SPECS.items():
        profs = []
        for root in roots_fn(home, cfg):
            for p in _gecko_profiles(root):
                if str(p) not in profs:
                    profs.append(str(p))
        if not profs:
            continue
        if _is_native_installed(exes, hints, fp_ids, fp_installed):
            found['gecko'][name] = profs
        else:
            found['stale']['gecko'][name] = profs

    # VS Code family
    for editor, (exes, hints, fp_ids) in VSCODE_SPECS.items():
        user_dir = cfg / editor / 'User'
        if not (user_dir / 'settings.json').is_file():
            continue
        if _is_native_installed(exes, hints, fp_ids, fp_installed):
            found['vscode'].append(str(user_dir))
        else:
            found['stale']['vscode'].append(str(user_dir))

    # Obsidian
    obs_json = cfg / 'obsidian' / 'obsidian.json'
    if obs_json.is_file():
        obs_vaults = []
        try:
            obs_data = json.loads(obs_json.read_text(encoding='utf-8'))
            vaults = obs_data.get('vaults', {}) if isinstance(obs_data, dict) else {}
            for entry in vaults.values():
                if isinstance(entry, dict) and isinstance(entry.get('path'), str):
                    vdir = Path(entry['path']) / '.obsidian'
                    if vdir.is_dir():
                        obs_vaults.append(str(vdir))
        except (OSError, ValueError):
            pass
        if obs_vaults:
            if _is_native_installed(['obsidian'], ['obsidian'], ['md.obsidian.Obsidian'], fp_installed):
                found['obsidian'].extend(obs_vaults)
            else:
                found['stale']['obsidian'].extend(obs_vaults)

    # Chromium browsers (flags + profiles)
    for target, (flag_name, prof_key, exes, hints, fp_ids, rel_profs) in CHROMIUM_SPECS.items():
        flag_path = cfg / flag_name
        existing_profs = [str(cfg / rel) for rel in rel_profs if (cfg / rel / 'Preferences').is_file()]
        installed = _is_native_installed(exes, hints, fp_ids, fp_installed)
        if installed:
            if flag_path.is_file() or existing_profs:
                found['chromium_flags'][target] = str(flag_path)
            else:
                found['installed_without_config']['chromium_flags'].append(target)
            if existing_profs:
                found['chromium_profiles'][prof_key] = existing_profs
        else:
            if flag_path.is_file():
                found['stale']['chromium_flags'][target] = str(flag_path)
            if existing_profs:
                found['stale']['chromium_profiles'][prof_key] = existing_profs

    for extra_browser, (exes, hints, fp_ids, rel) in EXTRA_CHROMIUM_SPECS.items():
        prof = cfg / rel
        if not (prof / 'Preferences').is_file():
            continue
        if _is_native_installed(exes, hints, fp_ids, fp_installed):
            found['chromium_profiles'][extra_browser] = [str(prof)]
        else:
            found['stale']['chromium_profiles'][extra_browser] = [str(prof)]

    # JetBrains IDEs
    for parent in (cfg / 'JetBrains', cfg / 'Google'):
        if not parent.is_dir():
            continue
        for child in sorted(parent.iterdir()):
            if not child.is_dir():
                continue
            for prefix, exes, hints in JETBRAINS_SPECS:
                if child.name.startswith(prefix):
                    if _is_native_installed(exes, hints, (), ()):
                        found['jetbrains'].append(str(child))
                    else:
                        found['stale']['jetbrains'].append(str(child))
                    break

    # Electron apps
    for app, (exes, hints, fp_ids, rel) in ELECTRON_SPECS.items():
        app_dir = cfg / rel
        if not app_dir.is_dir():
            continue
        if _is_native_installed(exes, hints, fp_ids, fp_installed):
            found['electron'][app] = str(app_dir)
        else:
            found['stale']['electron'][app] = str(app_dir)

    rwc_dir = data / 'gnome-shell' / 'extensions' / 'rounded-window-corners@ztrahmet.github.io'
    if rwc_dir.is_dir():
        found['extensions']['rounding'] = str(rwc_dir)

    return found
