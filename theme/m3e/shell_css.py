"""GNOME Shell and Dash-to-Dock CSS compilation backed by `theme/shell/ventura-overrides.css.in`."""
import re

from theme.tokens import ROOT, hex_to_rgb, load_tokens
from .palette import build_m3e_color_map, render_template, shell_palette, strip_provisional_panel_bg
from .patches import patch_m3e_extensions_css_raw, patch_m3e_extensions_dock_gap
from .upstream import (
    EXCLUDED_PARTS,
    M3E_EXT_TEMPLATE,
    M3E_GNOME_COMMIT,
    M3E_REFS,
    M3E_SHELL_DIR,
    verify_upstream_repo,
)

OVERRIDE_TEMPLATE = ROOT / 'theme' / 'shell' / 'ventura-overrides.css.in'
_PLACEHOLDER_RE = re.compile(r'@@([a-z0-9_]+)@@')


def ventura_override_css(tokens, *, solid_fallback=False):
    """Render `theme/shell/ventura-overrides.css.in` using centralized tokens."""
    sp = shell_palette(tokens)
    surf = tokens['surfaces']
    geom = tokens.get('geometry', {})

    ps_r, ps_g, ps_b = hex_to_rgb(sp['panel_surface'])
    tb_fg = sp.get('topbar_fg', '#A5E5FF')
    tb_pill_hex = sp.get('topbar_pill_bg', sp['bg_deep'])
    tb_r, tb_g, tb_b = hex_to_rgb(tb_pill_hex)
    tg_r, tg_g, tg_b = hex_to_rgb(tb_fg)
    fg_r, fg_g, fg_b = hex_to_rgb(sp['fg'])
    bd_r, bd_g, bd_b = hex_to_rgb(sp['bg_deep'])
    tr_r, tr_g, tr_b = hex_to_rgb(sp['slider_track'])

    tb_op = float(surf.get('topbar_pill_opacity', 0.85))
    qs_op = float(surf['quick_settings_opacity'])
    fr_op = float(surf['frosted_surface_opacity'])
    cal_op = float(surf.get('calendar_opacity', fr_op))
    bd_op = float(surf['border_opacity'])

    values = {
        'primary': sp['primary'],
        'secondary': sp['secondary'],
        'tertiary': sp['tertiary'],
        'bg_deep': sp['bg_deep'],
        'panel_surface': sp['panel_surface'],
        'surface_elevated': sp['surface_elevated'],
        'fg': sp['fg'],
        'fg_secondary': sp['fg_secondary'],
        'error': sp['error'],
        'tb_fg': tb_fg,
        'tb_pill_hex': tb_pill_hex,
        'tb_r': tb_r,
        'tb_g': tb_g,
        'tb_b': tb_b,
        'tg_r': tg_r,
        'tg_g': tg_g,
        'tg_b': tg_b,
        'fg_r': fg_r,
        'fg_g': fg_g,
        'fg_b': fg_b,
        'bat_tb_h': int(geom.get('battery_topbar_height_px', 15)),
        'bat_qs_h': int(geom.get('battery_qs_height_px', 21)),
        'tb_op_pct': int(tb_op * 100),
        'qs_op_pct': int(qs_op * 100),
        'fr_op_pct': int(fr_op * 100),
        'cal_op_pct': int(cal_op * 100),
        'tb_pill_bg': tb_pill_hex if solid_fallback else f'rgba({tb_r}, {tb_g}, {tb_b}, {tb_op:.2f})',
        'tb_pill_hover_bg': '#232A32' if solid_fallback else 'rgba(35, 42, 50, 0.92)',
        'tb_pill_hover_ring': f'rgba({tg_r}, {tg_g}, {tg_b}, 0.34)',
        'tb_pill_focus_ring': f'rgba({tg_r}, {tg_g}, {tg_b}, 0.48)',
        'qs_bg': sp['panel_surface'] if solid_fallback else f'rgba({ps_r}, {ps_g}, {ps_b}, {qs_op:.2f})',
        'frost_bg': sp['panel_surface'] if solid_fallback else f'rgba({ps_r}, {ps_g}, {ps_b}, {fr_op:.2f})',
        'cal_bg': sp['panel_surface'] if solid_fallback else f'rgba({ps_r}, {ps_g}, {ps_b}, {cal_op:.2f})',
        'card_bg': sp['surface_elevated'],
        'inactive_tile_bg': sp['inactive'],
        'slider_track_bg': sp['slider_track'],
        'border': f'rgba({fg_r}, {fg_g}, {fg_b}, {bd_op:.2f})',
        'active_badge_bg': f'rgba({bd_r}, {bd_g}, {bd_b}, 0.16)',
        'inactive_badge_bg': f'rgba({tr_r}, {tr_g}, {tr_b}, 0.72)',
    }

    template = OVERRIDE_TEMPLATE.read_text(encoding='utf-8')

    def repl(match):
        key = match.group(1)
        if key not in values:
            raise ValueError(f'Unknown placeholder @@{key}@@ in {OVERRIDE_TEMPLATE}')
        return str(values[key])

    return _PLACEHOLDER_RE.sub(repl, template)


def compile_m3e_shell_css(tokens=None, *, solid_fallback=None):
    """Compile adapted upstream M3E Shell 51 CSS modules with Tokyo Night tokens."""
    if tokens is None:
        tokens = load_tokens()
    if solid_fallback is None:
        solid_fallback = bool(tokens['surfaces'].get('solid_fallback', False))
    if not M3E_SHELL_DIR.is_dir():
        raise FileNotFoundError(
            f'Target gnome-shell requires upstream m3e-gnome at {M3E_SHELL_DIR}. '
            f'Run: sh tools/fetch_references.sh (or git clone {M3E_REFS["m3e-gnome"]["url"]} references/m3e-gnome)'
        )
    verify_upstream_repo(M3E_SHELL_DIR.parents[2], 'gnome-shell', M3E_GNOME_COMMIT)

    roles = build_m3e_color_map(tokens)
    chunks = [
        '/* Ventura Tokyo Night — GNOME Shell 51.2 stylesheet (adapted from MIT m3e-gnome) */',
        '/* Source: references/m3e-gnome/theme/shell/m3e-shell/ (Copyright (c) 2026 Maxime Allanic, MIT) */',
        '/* Rendered at build time from theme/tokens.json (zero matugen, zero Node.js, zero daemons). */',
        f'/* mode: {"solid-fallback" if solid_fallback else "frosted-tint"} */',
        '',
    ]
    for css_file in sorted(M3E_SHELL_DIR.glob('*.css')):
        if css_file.name in EXCLUDED_PARTS:
            continue
        raw = css_file.read_text(encoding='utf-8')
        rendered = render_template(raw, roles)
        if css_file.name == '90-extensions-provisional.css':
            rendered = strip_provisional_panel_bg(rendered)
        chunks.append(f'/* --- upstream: {css_file.name} --- */\n{rendered}\n')

    chunks.append(ventura_override_css(tokens, solid_fallback=solid_fallback))
    overrides = tokens.get('overrides', {}).get('gnome-shell', {})
    for selector, props in overrides.items():
        if isinstance(props, dict) and props:
            body = '\n'.join(f'  {k}: {v};' for k, v in props.items())
            chunks.append(f'/* src: overrides.gnome-shell.{selector} */\n{selector} {{\n{body}\n}}\n')
    return '\n'.join(chunks)


def compile_m3e_extensions_css(tokens=None):
    """Compile adapted Dash to Dock / extension stylesheet without no-bold override."""
    if tokens is None:
        tokens = load_tokens()
    if not M3E_EXT_TEMPLATE.is_file():
        raise FileNotFoundError(
            f'Target m3e-extensions requires upstream template at {M3E_EXT_TEMPLATE}. '
            f'Run: sh tools/fetch_references.sh (or git clone {M3E_REFS["m3e-gnome"]["url"]} references/m3e-gnome)'
        )
    verify_upstream_repo(M3E_EXT_TEMPLATE.parents[2], 'm3e-extensions', M3E_GNOME_COMMIT)
    roles = build_m3e_color_map(tokens)
    raw = patch_m3e_extensions_css_raw(M3E_EXT_TEMPLATE.read_text(encoding='utf-8'))
    rendered = render_template(raw, roles)
    dock_gap = int(tokens.get('geometry', {}).get('dock_bottom_gap_px', 6))
    rendered = patch_m3e_extensions_dock_gap(rendered, bottom_gap_px=dock_gap)
    return '/* Ventura Tokyo Night — extension stylesheet (adapted from MIT m3e-gnome) */\n' + rendered
