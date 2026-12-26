"""Authoritative declarative target registry and reload-requirement metadata.

Single source of truth for target identifiers, descriptions, tiers, adapter
families, GNOME extension UUIDs, quarantine flags, status paths, and reload
requirements. Keeps all deployment and CLI code free of duplicated tables.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from theme.m3e.upstream import M3E_EXT_UUIDS

# Ordered from least disruptive to most disruptive.
RELOAD_ORDER = ('none', 'stylesheet', 'app-restart', 'extension-reload', 'session-restart')


@dataclass(frozen=True)
class TargetSpec:
    id: str
    description: str
    tier: str
    family: str
    extension_uuid: Optional[str] = None
    legacy: bool = False
    suspended: bool = False
    reload_mode: str = 'app-restart'
    status_rel: Optional[str] = None
    status_note: str = ''


SPECS = (
    # Core window-control providers
    TargetSpec('gtk3', 'GTK 3.24 header bars, libhandy, libdecor-gtk, Chromium GTK3', 'core', 'gtk', reload_mode='app-restart'),
    TargetSpec('gtk4', 'GTK 4 window controls, libadwaita, mutter-x11-frames, Chromium GTK4', 'core', 'gtk', reload_mode='app-restart'),
    TargetSpec('layout', 'GNOME button order (opt-in)', 'core', 'settings', reload_mode='none'),
    # Gecko browsers / mail
    TargetSpec('firefox', 'Firefox / ESR browser.xhtml userChrome.css', 'adapter', 'gecko', reload_mode='app-restart'),
    TargetSpec('thunderbird', 'Thunderbird messenger.xhtml userChrome.css', 'adapter', 'gecko', reload_mode='app-restart'),
    TargetSpec('librewolf', 'LibreWolf browser.xhtml userChrome.css', 'adapter', 'gecko', reload_mode='app-restart'),
    TargetSpec('waterfox', 'Waterfox browser.xhtml userChrome.css', 'adapter', 'gecko', reload_mode='app-restart'),
    TargetSpec('floorp', 'Floorp browser.xhtml userChrome.css', 'adapter', 'gecko', reload_mode='app-restart'),
    TargetSpec('zen', 'Zen Browser browser.xhtml userChrome.css', 'adapter', 'gecko', reload_mode='app-restart'),
    # App config adapters
    TargetSpec('obsidian', 'Obsidian Linux CSS snippet (active, inactive, restore)', 'adapter', 'app', reload_mode='stylesheet'),
    TargetSpec('vscode', 'VS Code / VSCodium / Cursor native frame setting (JSONC)', 'adapter', 'app', reload_mode='app-restart'),
    TargetSpec('brave-flags', 'Brave Arch/CachyOS brave-flags.conf (--gtk-version=4)', 'adapter', 'flags', reload_mode='app-restart'),
    TargetSpec('chromium-flags', 'Chromium Arch/CachyOS chromium-flags.conf (--gtk-version=4)', 'adapter', 'flags', reload_mode='app-restart'),
    TargetSpec('chrome-flags', 'Google Chrome Arch/CachyOS chrome-flags.conf (--gtk-version=4)', 'adapter', 'flags', reload_mode='app-restart'),
    TargetSpec('electron-flags', 'Electron Arch/CachyOS electron-flags.conf (--ozone-platform-hint)', 'adapter', 'flags', reload_mode='app-restart'),
    TargetSpec('code-flags', 'VS Code Arch/CachyOS code-flags.conf (--ozone-platform-hint)', 'adapter', 'flags', reload_mode='app-restart'),
    TargetSpec('chromium-prefs', 'Chromium/Brave/Chrome Preferences JSON (GTK system theme)', 'adapter', 'app', reload_mode='app-restart'),
    TargetSpec('rounding', 'Rounded Window Corners Native (opt-in)', 'adapter', 'settings', reload_mode='none'),
    # Optional native plugins & GNOME Shell (M3E-adapted)
    TargetSpec('qt6-wayland', 'Compiled Qt6 Wayland decoration plugin (opt-in build)', 'optional', 'qt_plugin', reload_mode='session-restart'),
    TargetSpec(
        'gnome-shell',
        'GNOME Shell 51.2 stylesheet (adapted MIT m3e-gnome + Tokyo Night tokens)',
        'adapter',
        'shell',
        reload_mode='stylesheet',
        status_rel='themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css',
        status_note=' (M3E adapted; requires user-theme)',
    ),
    TargetSpec(
        'm3e-status-bar',
        'Upstream M3E status-bar extension (InkWidth + dual top-bar/QS Battery pill, no Volume override)',
        'optional',
        'shell',
        extension_uuid=M3E_EXT_UUIDS['m3e-status-bar'],
        reload_mode='session-restart',
        status_rel=f"gnome-shell/extensions/{M3E_EXT_UUIDS['m3e-status-bar']}/extension.js",
        status_note=' (InkWidth + Battery pill)',
    ),
    TargetSpec(
        'm3e-motion',
        'Upstream M3E motion extension (UI components only, Menus excluded, HANDLE_HEIGHT=36, Shell 51.2 patch, semantic-accents.js)',
        'optional',
        'shell',
        extension_uuid=M3E_EXT_UUIDS['m3e-motion'],
        reload_mode='session-restart',
        status_rel=f"gnome-shell/extensions/{M3E_EXT_UUIDS['m3e-motion']}/extension.js",
        status_note=' (UI-only; Shell 51.2 patched)',
    ),
    TargetSpec(
        'm3e-extensions',
        'Upstream M3E extensions loader + Dash to Dock springs (6px bottom gap) + m3e-extensions.css',
        'optional',
        'shell',
        extension_uuid=M3E_EXT_UUIDS['m3e-extensions'],
        reload_mode='session-restart',
        status_rel=f"gnome-shell/extensions/{M3E_EXT_UUIDS['m3e-extensions']}/extension.js",
        status_note=' (Dash to Dock springs + CSS)',
    ),
    # Quarantined legacy / suspended targets
    TargetSpec(
        'gnome-shell-icons',
        'LEGACY Phase 2 symbolic status icon overlay (superseded by m3e-status-bar; excluded from --all)',
        'adapter',
        'shell',
        legacy=True,
        reload_mode='extension-reload',
        status_rel='ventura-tokyo-night/shell-icons/manifest.json',
        status_note=' (legacy Phase 2)',
    ),
    TargetSpec(
        'gnome-shell-ext',
        'SUSPENDED custom Shell loader extension (do not deploy or re-enable; excluded from --all)',
        'experimental',
        'shell',
        extension_uuid='ventura-tokyo-night-shell@krithikmohan.github.io',
        legacy=True,
        suspended=True,
        reload_mode='session-restart',
        status_rel='gnome-shell/extensions/ventura-tokyo-night-shell@krithikmohan.github.io/extension.js',
        status_note=' (SUSPENDED — do not enable)',
    ),
    # Experimental JetBrains
    TargetSpec('jetbrains-vmoptions', 'JetBrains *.vmoptions optional XToolkit fallback (opt-in)', 'experimental', 'app', reload_mode='app-restart'),
    TargetSpec('jetbrains-plugin', 'IntelliJ Platform JBR 25 plugin source (experimental)', 'experimental', 'component', reload_mode='app-restart'),
    # Developer templates
    TargetSpec('qt', 'Qt Quick and Qt Widgets developer source', 'developer', 'component', reload_mode='none'),
    TargetSpec('java', 'Swing and JavaFX developer source', 'developer', 'component', reload_mode='none'),
    TargetSpec('electron', 'Web controls for app developers', 'developer', 'component', reload_mode='none'),
    TargetSpec('graphics', 'SDL launcher and GLFW initialization fragment', 'developer', 'component', reload_mode='none'),
    TargetSpec('assets', 'SVG and PNG asset pack', 'developer', 'component', reload_mode='none'),
)

REGISTRY = {s.id: s for s in SPECS}
TARGETS = {s.id: s.description for s in SPECS}
TARGET_TIERS = {s.id: s.tier for s in SPECS}
SHELL_EXT_UUIDS = {s.id: s.extension_uuid for s in SPECS if s.family == 'shell' and s.extension_uuid}


def ids_for_family(family):
    return tuple(s.id for s in SPECS if s.family == family)


def reload_for_operation(kind, key):
    """Classify reload requirement from an actual changed file/setting path."""
    if kind != 'file':
        return 'none'
    p = Path(key)
    parts = p.parts
    name = p.name
    if name == '60-ventura-tokyo-night-qt.conf':
        return 'session-restart'
    if name == 'libventura-tokyo-night.so':
        return 'app-restart'
    if 'gnome-shell' in parts and 'extensions' in parts:
        if name.endswith('.js') or name == 'metadata.json':
            return 'session-restart'
        if name.endswith('.css'):
            return 'extension-reload'
        return 'session-restart'
    if name == 'gnome-shell.css' or (name == 'm3e-extensions.css' and 'm3e-gnome' in parts):
        return 'stylesheet'
    if 'ventura-tokyo-night' in parts and 'snippets' in parts and name.endswith('.css'):
        return 'stylesheet'
    if name.endswith(('.css', '.svg', '.png', '.jar', '.json', '-flags.conf', '.vmoptions')) or name == 'Preferences':
        return 'app-restart'
    return 'none'


def reload_requirement(changes):
    """Compute the highest required reload level across a list of change operations."""
    if not changes:
        return 'none'
    best_idx = 0
    for kind, key, *_ in changes:
        mode = reload_for_operation(kind, key)
        idx = RELOAD_ORDER.index(mode)
        if idx > best_idx:
            best_idx = idx
    return RELOAD_ORDER[best_idx]


RELOAD_MESSAGES = {
    'none': 'Reload: none required.',
    'stylesheet': 'Reload: stylesheet reload (toggle User Themes or reload the affected CSS).',
    'app-restart': 'Reload: restart affected application(s) to pick up updated styling/config.',
    'extension-reload': 'Reload: disable/re-enable affected GNOME extension(s) (CSS-only change).',
    'session-restart': 'Reload: log out and back in on Wayland so updated JS modules or environment config take effect.',
}
