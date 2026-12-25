import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from design import assets, ROOT
from theme import compile_gnome_shell_css, load_tokens, render_symbolic_icon_theme
from theme.m3e_compiler import M3E_EXT_UUIDS, compile_m3e_shell_css, render_m3e_extension
from .apps import obsidian
from .config_files import (
    CHROMIUM_FLAGS_FILES,
    render_chromium_flags,
    render_chromium_prefs_fragment,
    render_vmoptions_fragment,
)
from .css import gtk, gecko

# Tiered registry: core | adapter | optional | experimental | developer
TARGET_TIERS = {
    'gtk3': 'core',
    'gtk4': 'core',
    'layout': 'core',
    'firefox': 'adapter',
    'thunderbird': 'adapter',
    'librewolf': 'adapter',
    'waterfox': 'adapter',
    'floorp': 'adapter',
    'zen': 'adapter',
    'obsidian': 'adapter',
    'vscode': 'adapter',
    'brave-flags': 'adapter',
    'chromium-flags': 'adapter',
    'chrome-flags': 'adapter',
    'electron-flags': 'adapter',
    'code-flags': 'adapter',
    'chromium-prefs': 'adapter',
    'rounding': 'adapter',
    'qt6-wayland': 'optional',
    'gnome-shell': 'adapter',
    'm3e-status-bar': 'optional',
    'm3e-motion': 'optional',
    'm3e-extensions': 'optional',
    'gnome-shell-icons': 'adapter',
    'gnome-shell-ext': 'experimental',
    'jetbrains-vmoptions': 'experimental',
    'jetbrains-plugin': 'experimental',
    'qt': 'developer',
    'java': 'developer',
    'electron': 'developer',
    'graphics': 'developer',
    'assets': 'developer',
}

TARGETS = {
    'gtk3': 'GTK 3.24 header bars, libhandy, libdecor-gtk, Chromium GTK3',
    'gtk4': 'GTK 4 window controls, libadwaita, mutter-x11-frames, Chromium GTK4',
    'layout': 'GNOME button order (opt-in)',
    'firefox': 'Firefox / ESR browser.xhtml userChrome.css',
    'thunderbird': 'Thunderbird messenger.xhtml userChrome.css',
    'librewolf': 'LibreWolf browser.xhtml userChrome.css',
    'waterfox': 'Waterfox browser.xhtml userChrome.css',
    'floorp': 'Floorp browser.xhtml userChrome.css',
    'zen': 'Zen Browser browser.xhtml userChrome.css',
    'obsidian': 'Obsidian Linux CSS snippet (active, inactive, restore)',
    'vscode': 'VS Code / VSCodium / Cursor native frame setting (JSONC)',
    'brave-flags': 'Brave Arch/CachyOS brave-flags.conf (--gtk-version=4)',
    'chromium-flags': 'Chromium Arch/CachyOS chromium-flags.conf (--gtk-version=4)',
    'chrome-flags': 'Google Chrome Arch/CachyOS chrome-flags.conf (--gtk-version=4)',
    'electron-flags': 'Electron Arch/CachyOS electron-flags.conf (--ozone-platform-hint)',
    'code-flags': 'VS Code Arch/CachyOS code-flags.conf (--ozone-platform-hint)',
    'chromium-prefs': 'Chromium/Brave/Chrome Preferences JSON (GTK system theme)',
    'rounding': 'Rounded Window Corners Native (opt-in)',
    'qt6-wayland': 'Compiled Qt6 Wayland decoration plugin (opt-in build)',
    'gnome-shell': 'GNOME Shell 51.2 stylesheet (adapted MIT m3e-gnome + Tokyo Night tokens)',
    'm3e-status-bar': 'Upstream M3E status-bar extension (InkWidth + horizontal Battery pill, no Volume override)',
    'm3e-motion': 'Upstream M3E motion extension (UI components only, HANDLE_HEIGHT=26, Shell 51.2 patch)',
    'm3e-extensions': 'Upstream M3E extensions loader + Dash to Dock springs + m3e-extensions.css',
    'gnome-shell-icons': 'Legacy Phase 2 symbolic status icon overlay (superseded by m3e-status-bar)',
    'gnome-shell-ext': 'SUSPENDED custom Shell loader extension (do not deploy or re-enable)',
    'jetbrains-vmoptions': 'JetBrains *.vmoptions optional XToolkit fallback (opt-in)',
    'jetbrains-plugin': 'IntelliJ Platform JBR 25 plugin source (experimental)',
    'qt': 'Qt Quick and Qt Widgets developer source',
    'java': 'Swing and JavaFX developer source',
    'electron': 'Web controls for app developers',
    'graphics': 'SDL launcher and GLFW initialization fragment',
    'assets': 'SVG and PNG asset pack',
}

GTK = ('gtk3', 'gtk4')
GECKO = ('firefox', 'thunderbird', 'librewolf', 'waterfox', 'floorp', 'zen')
FILES = GTK + GECKO
FLAGS = tuple(CHROMIUM_FLAGS_FILES.keys())
APPS = ('obsidian', 'vscode', 'chromium-prefs', 'jetbrains-vmoptions')
SETTINGS = ('layout', 'rounding')
QT_PLUGIN = ('qt6-wayland',)
SHELL_TARGETS = (
    'gnome-shell',
    'm3e-status-bar',
    'm3e-motion',
    'm3e-extensions',
    'gnome-shell-icons',
    'gnome-shell-ext',
)
COMPONENTS = ('qt', 'java', 'electron', 'graphics', 'assets', 'jetbrains-plugin')


def detected_qt6_version():
    """Return installed Qt6 version string (e.g. '6.12.1') via qmake6 or pkg-config, or None."""
    for cmd in (['qmake6', '-query', 'QT_VERSION'], ['pkg-config', '--modversion', 'Qt6Core']):
        if shutil.which(cmd[0]):
            try:
                out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL).decode('utf-8').strip()
                if out:
                    return out
            except (OSError, subprocess.CalledProcessError):
                pass
    return None


def qt6_version_compatible(built_version, installed_version):
    """QtWayland private headers require matching major.minor versions."""
    if not built_version or not installed_version or built_version == 'unknown':
        return None
    return built_version.split('.')[:2] == installed_version.split('.')[:2]


def qt6_built_version(so_path=None, fallback_metadata_path=None):
    """Read BuiltQtVersion directly from the compiled .so metadata via qtplugininfo6
    when available, falling back to src/metadata.json.
    """
    if so_path and Path(so_path).is_file() and shutil.which('qtplugininfo6'):
        try:
            out = subprocess.check_output(
                ['qtplugininfo6', str(so_path)], stderr=subprocess.DEVNULL
            ).decode('utf-8', 'replace')
            data = json.loads(out)
            ver = data.get('MetaData', {}).get('BuiltQtVersion')
            if ver:
                return ver
        except (OSError, subprocess.CalledProcessError, ValueError):
            pass
    if fallback_metadata_path and Path(fallback_metadata_path).is_file():
        try:
            return json.loads(Path(fallback_metadata_path).read_text(encoding='utf-8')).get('BuiltQtVersion')
        except (OSError, ValueError):
            pass
    return None


def _template_values(c):
    g, b, r, col, align = c['geometry'], c['behavior'], c['rounding'], c['colors'], c['alignment']
    return {
        **g,
        **b,
        'gap': g['center_spacing'] - g['hitbox_width'],
        'corner_radius': r['corner-radius'],
        'first_button_center': align['first_button_center'],
        'firefox_offset_x': align['firefox_offset_x'],
        'chromium_margin_left_adjust': align['chromium_margin_left_adjust'],
        'color_close': col['close'],
        'color_minimize': col['minimize'],
        'color_maximize': col['maximize'],
        'color_inactive': col['inactive'],
        'color_symbol': col['symbol'],
        'symbols_on_hover_cpp': 'true' if b['symbols_on_hover'] else 'false',
        'inactive_muted_cpp': 'true' if b['inactive_muted'] else 'false',
        'qt_version': detected_qt6_version() or 'unknown',
    }


def _render_template_tree(base_dir, values):
    for path in sorted(base_dir.rglob('*')):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(base_dir).as_posix().removesuffix('.in')
        data = path.read_text(encoding='utf-8')
        for key, value in values.items():
            data = data.replace('@' + key + '@', str(value))
        yield rel, data.encode('utf-8')


def qt6_wayland_env_conf():
    # environment.d(5) supports POSIX ${VAR:+alt} expansion.
    # Only wayland-decoration-client/libventura-tokyo-night.so lives in this dir,
    # so existing platform/style/imageformat plugins are never shadowed.
    return (
        '# ventura-tokyo-night:managed\n'
        'QT_PLUGIN_PATH=${HOME}/.local/lib/qt6/plugins${QT_PLUGIN_PATH:+:${QT_PLUGIN_PATH}}\n'
        'QT_WAYLAND_DECORATION=ventura-tokyo-night\n'
    ).encode('utf-8')


def build_qt6_wayland_plugin(c):
    """Render and compile the optional Qt6 Wayland decoration plugin if qmake6/make exist.
    Returns (so_bytes_or_None, source_files_dict).
    """
    values = _template_values(c)
    sources = dict(_render_template_tree(ROOT / 'templates' / 'qt-wayland-plugin', values))
    if not (shutil.which('qmake6') and shutil.which('make')):
        return None, sources
    with tempfile.TemporaryDirectory() as tmp:
        build_dir = Path(tmp)
        for rel, data in sources.items():
            dest = build_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        subprocess.run(['qmake6', 'ventura-tokyo-night.pro'], cwd=build_dir, check=True, capture_output=True)
        subprocess.run(['make', f'-j{os.cpu_count() or 1}'], cwd=build_dir, check=True, capture_output=True)
        so_path = build_dir / 'libventura-tokyo-night.so'
        if not so_path.is_file():
            raise ValueError('Qt6 Wayland plugin build did not produce libventura-tokyo-night.so')
        return so_path.read_bytes(), sources


def render(c, target):
    if target == 'obsidian':
        yield 'ventura-tokyo-night.css', obsidian(c)
        return
    if target == 'vscode':
        yield 'vscode.json', (ROOT / 'templates/electron/vscode.json').read_bytes()
        return
    if target in FLAGS:
        yield CHROMIUM_FLAGS_FILES[target], render_chromium_flags(4, 'auto')
        return
    if target == 'chromium-prefs':
        yield 'chromium-prefs.json', render_chromium_prefs_fragment(custom_chrome_frame=None, use_gtk_theme=True)
        return
    if target == 'jetbrains-vmoptions':
        yield 'jetbrains.vmoptions', render_vmoptions_fragment('XToolkit')
        return
    if target == 'gnome-shell':
        yield 'gnome-shell.css', compile_m3e_shell_css(load_tokens()).encode('utf-8')
        return
    if target in M3E_EXT_UUIDS:
        yield from render_m3e_extension(target, load_tokens())
        return
    if target == 'gnome-shell-icons':
        yield from render_symbolic_icon_theme()
        return
    if target == 'gnome-shell-ext':
        for path in sorted((ROOT / 'templates' / 'gnome-shell-ext').rglob('*')):
            if path.is_file() and not path.is_symlink():
                yield path.relative_to(ROOT / 'templates' / 'gnome-shell-ext').as_posix(), path.read_bytes()
        return
    if target == 'qt6-wayland':
        values = _template_values(c)
        for rel, data in _render_template_tree(ROOT / 'templates' / 'qt-wayland-plugin', values):
            yield 'src/' + rel, data
        yield '60-ventura-tokyo-night-qt.conf', qt6_wayland_env_conf()
        return
    if target in FILES:
        css = gtk(c, int(target[-1])) if target.startswith('gtk') else gecko(c, target)
        yield 'buttons.css', css.encode()
    elif target in SETTINGS:
        settings = c['rounding'] if target == 'rounding' else {'button-layout': 'close,minimize,maximize:'}
        yield 'settings.json', (json.dumps(settings, indent=2) + '\n').encode()
        return
    elif target == 'graphics':
        yield 'sdl-launch.sh', b'#!/bin/sh\nset -eu\n: "${1:?Supply an SDL application and its arguments}"\nexport SDL_VIDEO_WAYLAND_PREFER_LIBDECOR=1\nexec "$@"\n'
        yield 'sdl.env', b'SDL_VIDEO_WAYLAND_PREFER_LIBDECOR=1\n'
        yield 'glfw.inc', b'// Before glfwInit(), GLFW 3.4+\nglfwInitHint(GLFW_WAYLAND_LIBDECOR, GLFW_WAYLAND_PREFER_LIBDECOR);\n'
        return
    elif target != 'assets':
        yield from _render_template_tree(ROOT / 'templates' / target, _template_values(c))
    if target != 'gtk4':
        yield from assets(c, target in ('assets', 'java', 'qt'))
