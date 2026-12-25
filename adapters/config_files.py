"""Shared declarative configuration-file adapters.

Consolidates byte-preserving key/value line merging (used by Chromium/Electron
`*-flags.conf` and JetBrains `*.vmoptions`) and Chromium `Preferences` JSON
updates into one small module with zero duplicated parsing logic.
"""
import json

MANAGED_MARK = '# ventura-tokyo-night:managed'

# Arch/CachyOS wrapper launcher flag file names inside XDG_CONFIG_HOME.
CHROMIUM_FLAGS_FILES = {
    'brave-flags': 'brave-flags.conf',
    'chromium-flags': 'chromium-flags.conf',
    'chrome-flags': 'chrome-flags.conf',
    'electron-flags': 'electron-flags.conf',
    'code-flags': 'code-flags.conf',
}

# Chromium system_theme enum values (ui/base/theme_provider / ThemeService):
#   0 = kDefault, 1 = kGtk, 2 = kQt (Linux)
SYSTEM_THEME_GTK = 1

# JetBrains config directory prefixes -> standard *.vmoptions basename.
VMOPTIONS_FILES = {
    'pycharm': 'pycharm64.vmoptions',
    'intellij': 'idea64.vmoptions',
    'android-studio': 'studio64.vmoptions',
    'clion': 'clion64.vmoptions',
    'webstorm': 'webstorm64.vmoptions',
    'goland': 'goland64.vmoptions',
    'rider': 'rider64.vmoptions',
    'rustrover': 'rustrover64.vmoptions',
    'datagrip': 'datagrip64.vmoptions',
    'phpstorm': 'phpstorm64.vmoptions',
    'rubymine': 'rubymine64.vmoptions',
}


def merge_kv_lines(old_bytes, desired_entries, mark=MANAGED_MARK):
    """Idempotently merge `key=value` lines into a line-oriented config file.

    Preserves all existing comments and unrelated lines verbatim. Previously
    managed entries matching a desired key are replaced cleanly.
    """
    text = (old_bytes or b'').decode('utf-8')
    lines = text.splitlines(keepends=True)
    keys = {entry.split('=', 1)[0]: entry for entry in desired_entries}

    kept = []
    skip_managed_next = False
    for line in lines:
        stripped = line.strip()
        if stripped == mark:
            skip_managed_next = True
            continue
        if skip_managed_next and stripped.split('=', 1)[0] in keys:
            continue
        skip_managed_next = False
        prop_key = stripped.split('=', 1)[0]
        if stripped and not stripped.startswith('#') and prop_key in keys:
            kept.append(mark + '\n')
            kept.append(keys.pop(prop_key) + '\n')
            continue
        kept.append(line)

    if kept and not kept[-1].endswith('\n'):
        kept[-1] += '\n'
    for entry in desired_entries:
        if entry.split('=', 1)[0] in keys:
            kept.append(mark + '\n')
            kept.append(entry + '\n')
    return ''.join(kept).encode('utf-8')


def chromium_preferences(old_bytes, custom_chrome_frame=None, use_gtk_theme=True):
    """Safely update GTK theme and optional system-titlebar preference in a
    closed Chromium/Brave/Chrome profile's Preferences JSON file.
    """
    if old_bytes is None:
        raise ValueError('Expected an existing Chromium Preferences JSON file')
    data = json.loads(old_bytes.decode('utf-8'))
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON object in Chromium Preferences')

    changed = False
    if use_gtk_theme:
        exts = data.setdefault('extensions', {})
        if not isinstance(exts, dict):
            raise ValueError('Unexpected extensions entry in Preferences')
        theme = exts.setdefault('theme', {})
        if not isinstance(theme, dict):
            raise ValueError('Unexpected extensions.theme entry in Preferences')
        if theme.get('system_theme') != SYSTEM_THEME_GTK:
            theme['system_theme'] = SYSTEM_THEME_GTK
            changed = True
        if theme.get('use_system') is not True:
            theme['use_system'] = True
            changed = True

    if custom_chrome_frame is not None:
        if not isinstance(custom_chrome_frame, bool):
            raise ValueError('custom_chrome_frame must be boolean')
        browser = data.setdefault('browser', {})
        if not isinstance(browser, dict):
            raise ValueError('Unexpected browser entry in Preferences')
        if browser.get('custom_chrome_frame') is not custom_chrome_frame:
            browser['custom_chrome_frame'] = custom_chrome_frame
            changed = True

    if not changed:
        return old_bytes
    return (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def render_chromium_flags(gtk_version=4, ozone_hint='auto'):
    flags = [f'--gtk-version={gtk_version}']
    if ozone_hint:
        flags.append(f'--ozone-platform-hint={ozone_hint}')
    return ('\n'.join(flags) + '\n').encode('utf-8')


def render_chromium_prefs_fragment(custom_chrome_frame=None, use_gtk_theme=True):
    payload = {'use_gtk_theme': use_gtk_theme}
    if custom_chrome_frame is not None:
        payload['custom_chrome_frame'] = custom_chrome_frame
    return (json.dumps(payload, indent=2) + '\n').encode('utf-8')


def render_vmoptions_fragment(toolkit='XToolkit'):
    if toolkit == 'XToolkit':
        lines = ['-Dawt.toolkit.name=XToolkit']
    elif toolkit == 'WLToolkit-server':
        lines = [
            '-Dawt.toolkit.name=WLToolkit',
            '-Dsun.awt.wl.WindowDecorationStyle=server',
        ]
    else:
        raise ValueError(f'Unsupported JetBrains toolkit mode: {toolkit}')
    return ('\n'.join(lines) + '\n').encode('utf-8')
