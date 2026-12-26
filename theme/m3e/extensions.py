"""Packaging for independent M3E GNOME Shell extension targets."""
import posixpath
import re

from theme.tokens import ROOT, load_tokens
from .palette import shell_palette
from .patches import (
    patch_m3e_motion_extension_js,
    patch_m3e_motion_menus,
    patch_m3e_motion_slider_js,
    patch_status_bar_battery,
    patch_status_bar_extension_js,
)
from .shell_css import compile_m3e_extensions_css
from .upstream import M3E_EXT_REPO, require_ext_src

SEMANTIC_ACCENTS_PATH = ROOT / 'theme' / 'shell' / 'js' / 'semantic-accents.js'
SEMANTIC_ACCENTS_JS = SEMANTIC_ACCENTS_PATH.read_text(encoding='utf-8')


def render_status_bar_stylesheet(tokens):
    sp = shell_palette(tokens)
    geom = tokens.get('geometry', {})
    bat_tb_h = int(geom.get('battery_topbar_height_px', 15))
    bat_qs_h = int(geom.get('battery_qs_height_px', 21))
    bat_bolt = sp.get('battery_bolt', '#FFFFFF')
    return (
        '/* Ventura Tokyo Night battery pill tokens (adapted from MIT status-bar):\n'
        f' *   charging -> cyan ({sp["tertiary"]}) + white bolt ({bat_bolt}),\n'
        f' *   normal -> lavender ({sp["secondary"]}),\n'
        f' *   low (<=20%) -> rose ({sp["error"]}),\n'
        f' *   track -> graphite ({sp["slider_track"]}).\n'
        ' */\n'
        '#panel .status-bar-battery,\n'
        '.qs-status-bar-battery {\n'
        f'  -status-bar-charging: {sp["tertiary"]};\n'
        f'  -status-bar-charging-text: {sp["bg_deep"]};\n'
        f'  -status-bar-normal: {sp["secondary"]};\n'
        f'  -status-bar-low: {sp["error"]};\n'
        f'  -status-bar-track: {sp["slider_track"]};\n'
        f'  -status-bar-bolt: {bat_bolt};\n'
        f'  color: {sp["fg"]};\n'
        '}\n'
        '#panel .status-bar-battery {\n'
        f'  -status-bar-height: {bat_tb_h}px;\n'
        '  font-weight: 600;\n'
        '}\n'
        '.qs-status-bar-battery {\n'
        f'  -status-bar-height: {bat_qs_h}px;\n'
        '  font-weight: 700;\n'
        '}\n'
    )


_REL_IMPORT_RE = re.compile(r'''(?:import|export)\s+(?:[^'"`;]*?\s+from\s+)?['"](\.[^'"]+)['"]''')


def reachable_js_modules(files, entry='extension.js'):
    """Return the transitive relative-JS import closure starting from `entry`."""
    js_files = {rel: data for rel, data in files.items() if rel.endswith('.js')}
    seen = set()
    stack = [entry]
    while stack:
        cur = stack.pop()
        if cur in seen or cur not in js_files:
            continue
        seen.add(cur)
        base_dir = posixpath.dirname(cur)
        text = js_files[cur].decode('utf-8')
        for rel_imp in _REL_IMPORT_RE.findall(text):
            resolved = posixpath.normpath(posixpath.join(base_dir, rel_imp))
            if resolved in js_files and resolved not in seen:
                stack.append(resolved)
    return seen


def render_m3e_extension(target, tokens=None):
    """Yield `(relative_path, bytes)` for an independent M3E extension target.

    Prunes unreachable upstream JS modules (e.g. excluded motion/volume modules
    and unused `shared/m3e/` helpers) based on the actual static import graph.
    """
    if tokens is None:
        tokens = load_tokens()
    src, _ = require_ext_src(target)
    shared = M3E_EXT_REPO / 'shared' / 'm3e'
    handle_height = int(tokens.get('geometry', {}).get('slider_handle_height_px', 36))

    staged = {}
    for path in sorted(src.rglob('*')):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(src).as_posix()
        raw = path.read_bytes()
        if target == 'm3e-status-bar' and rel == 'extension.js':
            raw = patch_status_bar_extension_js(raw.decode('utf-8')).encode('utf-8')
        elif target == 'm3e-status-bar' and rel == 'battery.js':
            raw = patch_status_bar_battery(raw.decode('utf-8')).encode('utf-8')
        elif target == 'm3e-status-bar' and rel == 'stylesheet.css':
            raw = render_status_bar_stylesheet(tokens).encode('utf-8')
        elif target == 'm3e-motion' and rel == 'extension.js':
            raw = patch_m3e_motion_extension_js(raw.decode('utf-8')).encode('utf-8')
        elif target == 'm3e-motion' and rel == 'components/slider.js':
            raw = patch_m3e_motion_slider_js(raw.decode('utf-8'), handle_height_px=handle_height).encode('utf-8')
        elif target == 'm3e-motion' and rel == 'components/menus.js':
            # Keep validating the Shell 51.2 patch if menus.js is ever re-enabled upstream.
            patch_m3e_motion_menus(raw.decode('utf-8'))
            continue
        staged[rel] = raw

    if target == 'm3e-motion':
        staged['components/semantic-accents.js'] = SEMANTIC_ACCENTS_PATH.read_bytes()

    if target in ('m3e-motion', 'm3e-extensions'):
        if not shared.is_dir():
            raise FileNotFoundError(f'Target {target} requires upstream shared toolkit at {shared}')
        for path in sorted(shared.glob('*.js')):
            staged[f'm3e/{path.name}'] = path.read_bytes()

    if target == 'm3e-extensions':
        staged['m3e-extensions.css'] = compile_m3e_extensions_css(tokens).encode('utf-8')

    keep_js = reachable_js_modules(staged)
    for rel, raw in sorted(staged.items()):
        if rel.endswith('.js') and rel not in keep_js:
            continue
        yield rel, raw
