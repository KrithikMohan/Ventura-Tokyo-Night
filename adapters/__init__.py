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
from .registry import REGISTRY, SPECS, TARGETS, TARGET_TIERS, ids_for_family

GTK = ids_for_family('gtk')
GECKO = ids_for_family('gecko')
FILES = GTK + GECKO
FLAGS = ids_for_family('flags')
APPS = ids_for_family('app')
SETTINGS = ids_for_family('settings')
QT_PLUGIN = ids_for_family('qt_plugin')
SHELL_TARGETS = ids_for_family('shell')
SUSPENDED_TARGETS = tuple(s.id for s in SPECS if s.suspended)
LEGACY_TARGETS = tuple(s.id for s in SPECS if s.legacy)
COMPONENTS = ids_for_family('component')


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
