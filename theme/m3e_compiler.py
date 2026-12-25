"""Adapter compiling upstream MIT M3E-GNOME Shell CSS modules with Ventura Tokyo Night tokens.

Replaces matugen / Node.js / material-sync daemon with build-time pure-Python
token rendering from `theme/tokens.json`. Never modifies `references/`.
"""
import re
from pathlib import Path

from theme.compiler import ROOT, load_tokens

M3E_SHELL_DIR = ROOT / 'references' / 'm3e-gnome' / 'theme' / 'shell' / 'm3e-shell'
M3E_EXT_TEMPLATE = ROOT / 'references' / 'm3e-gnome' / 'theme' / 'shell' / 'm3e-extensions-template.css'
M3E_EXT_REPO = ROOT / 'references' / 'm3e-gnome-extensions'

M3E_GNOME_COMMIT = '177be7d4d2846451b80b215dde23e095200bdefc'
M3E_EXT_COMMIT = 'b7e7c2af0caf970f9bb41ee09ea3ca36695558b7'

M3E_EXT_UUIDS = {
    'm3e-status-bar': 'status-bar@maximeallanic.github.io',
    'm3e-motion': 'm3e-motion@maximeallanic.github.io',
    'm3e-extensions': 'm3e-extensions@maximeallanic.github.io',
}

# Excluded upstream modules:
# - 99-no-bold.css: strips all bold globally (conflicts with desktop readability requirement).
EXCLUDED_PARTS = {'00-base.css', '99-no-bold.css'}

COND_RE = re.compile(r'<\*\s*if\s*\{\{\s*is_dark_mode\s*\}\}\s*\*>(.*?)(?:<\*\s*else\s*\*>(.*?))?<\*\s*endif\s*\*>', re.S)
TOKEN_RE = re.compile(r'\{\{\s*colors\.([a-z0-9_]+)\.(?:default|dark)\.(hex|red|green|blue|opacity)\s*\}\}')


def _hex_to_rgb(h):
    h = h.lstrip('#')
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _shell_palette(tokens):
    """Return rose-dominant neutral-graphite Shell palette, falling back to legacy palette."""
    if 'shell_palette' in tokens:
        return tokens['shell_palette']
    p = tokens['palette']
    return {
        'primary': p['accent'],
        'secondary': p['accent'],
        'tertiary': p['accent_secondary'],
        'bg_deep': p['bg_deep'],
        'panel_surface': p['bg'],
        'inactive': p['inactive'],
        'slider_track': p['inactive'],
        'surface_elevated': p['surface_elevated'],
        'fg': p['fg'],
        'fg_secondary': p['fg_secondary'],
        'success': p['success'],
        'error': p['error'],
        'outline': '#565F89',
        'primary_container': '#3B3258',
        'surface_container_highest': '#343B58',
        'shadow': '#0D0E14',
    }


def build_m3e_color_map(tokens):
    """Map Material 3 role names to centralized Ventura Shell palette tokens."""
    sp = _shell_palette(tokens)
    roles = {
        'primary': (sp['primary'], 1.0),
        'on_primary': (sp['bg_deep'], 1.0),
        'primary_container': (sp['primary_container'], 1.0),
        'on_primary_container': (sp['fg'], 1.0),
        'primary_fixed': (sp['primary'], 1.0),
        'secondary': (sp['tertiary'], 1.0),
        'on_secondary': (sp['bg_deep'], 1.0),
        'secondary_container': (sp['surface_elevated'], 1.0),
        'on_secondary_container': (sp['fg'], 1.0),
        'surface': (sp['panel_surface'], 1.0),
        'surface_dim': (sp['bg_deep'], 1.0),
        'surface_bright': (sp['surface_elevated'], 1.0),
        'surface_container_low': (sp['inactive'], 1.0),
        'surface_container': (sp['panel_surface'], 1.0),
        'surface_container_high': (sp['surface_elevated'], 1.0),
        'surface_container_highest': (sp['surface_container_highest'], 1.0),
        'surface_variant': (sp['surface_elevated'], 1.0),
        'surface_effect_1': (sp['inactive'], 0.82),
        'surface_effect_2': (sp['slider_track'], 0.72),
        'surface_effect_3': (sp['surface_elevated'], 0.78),
        'on_surface': (sp['fg'], 1.0),
        'on_surface_variant': (sp['fg_secondary'], 1.0),
        'outline': (sp['outline'], 1.0),
        'outline_variant': (sp['slider_track'], 1.0),
        'inverse_surface': (sp['fg'], 1.0),
        'inverse_on_surface': (sp['bg_deep'], 1.0),
        'error': (sp['error'], 1.0),
        'on_error': (sp['bg_deep'], 1.0),
        'error_container': ('#4B2030', 1.0),
        'on_error_container': (sp['error'], 1.0),
        'scrim': (sp['bg_deep'], 1.0),
        'shadow': (sp['shadow'], 1.0),
    }
    return roles


def render_template(text, roles):
    """Resolve M3E dark-mode conditionals and `{{colors.*}}` placeholders."""
    # Always dark mode for Tokyo Night.
    text = COND_RE.sub(lambda m: m.group(1), text)

    def repl(m):
        role, prop = m.group(1), m.group(2)
        if role not in roles:
            raise ValueError(f'Unmapped M3E color role: {role!r}')
        hex_col, op = roles[role]
        if prop == 'hex':
            return hex_col
        if prop == 'opacity':
            return f'{op:.2f}'
        r, g, b = _hex_to_rgb(hex_col)
        return str({'red': r, 'green': g, 'blue': b}[prop])

    rendered = TOKEN_RE.sub(repl, text)
    leftover = re.findall(r'\{\{[^}]+\}\}|<\*[^*]+\*>', rendered)
    if leftover:
        raise ValueError(f'Unresolved template placeholders: {leftover[:5]}')
    return rendered


def _strip_provisional_panel_bg(css):
    """Remove M3E's opaque 85% top-bar background and min-height override in 90-extensions-provisional.css."""
    css = re.sub(
        r'#panel,\s*#m3e-panel-background\s*\{[^}]*\}',
        '/* #panel background kept transparent by Ventura Tokyo Night override below */',
        css,
        flags=re.S,
    )
    css = re.sub(
        r'#panel\s*\{\s*height:\s*auto;\s*min-height:\s*34px;[^}]*\}',
        '/* #panel native height (2.2em) preserved */',
        css,
        flags=re.S,
    )
    return css


def _ventura_override_css(tokens, *, solid_fallback=False):
    """Authoritative Ventura overrides layered cleanly after adapted M3E modules."""
    sp = _shell_palette(tokens)
    surf = tokens['surfaces']
    ps_r, ps_g, ps_b = _hex_to_rgb(sp['panel_surface'])
    tb_fg = sp.get('topbar_fg', '#A5E5FF')
    tb_pill_hex = sp.get('topbar_pill_bg', sp['bg_deep'])
    bat_bolt = sp.get('battery_bolt', '#FFFFFF')
    geom = tokens.get('geometry', {})
    bat_tb_h = int(geom.get('battery_topbar_height_px', 15))
    bat_qs_h = int(geom.get('battery_qs_height_px', 21))
    tb_r, tb_g, tb_b = _hex_to_rgb(tb_pill_hex)
    tg_r, tg_g, tg_b = _hex_to_rgb(tb_fg)
    fg_r, fg_g, fg_b = _hex_to_rgb(sp['fg'])
    bd_r, bd_g, bd_b = _hex_to_rgb(sp['bg_deep'])
    tr_r, tr_g, tr_b = _hex_to_rgb(sp['slider_track'])
    tb_op = float(surf.get('topbar_pill_opacity', 0.85))
    qs_op = float(surf['quick_settings_opacity'])
    fr_op = float(surf['frosted_surface_opacity'])
    cal_op = float(surf.get('calendar_opacity', fr_op))
    bd_op = float(surf['border_opacity'])

    tb_pill_bg = tb_pill_hex if solid_fallback else f'rgba({tb_r}, {tb_g}, {tb_b}, {tb_op:.2f})'
    tb_pill_hover_bg = '#232A32' if solid_fallback else 'rgba(35, 42, 50, 0.92)'
    tb_pill_hover_ring = f'rgba({tg_r}, {tg_g}, {tg_b}, 0.34)'
    tb_pill_focus_ring = f'rgba({tg_r}, {tg_g}, {tg_b}, 0.48)'

    qs_bg = sp['panel_surface'] if solid_fallback else f'rgba({ps_r}, {ps_g}, {ps_b}, {qs_op:.2f})'
    frost_bg = sp['panel_surface'] if solid_fallback else f'rgba({ps_r}, {ps_g}, {ps_b}, {fr_op:.2f})'
    cal_bg = sp['panel_surface'] if solid_fallback else f'rgba({ps_r}, {ps_g}, {ps_b}, {cal_op:.2f})'
    # Opaque card surface matches the floating notification banner so stacked
    # notifications (:second-in-stack) never bleed through the front card's text.
    card_bg = sp['surface_elevated']
    inactive_tile_bg = sp['inactive']
    slider_track_bg = sp['slider_track']
    border = f'rgba({fg_r}, {fg_g}, {fg_b}, {bd_op:.2f})'
    active_badge_bg = f'rgba({bd_r}, {bd_g}, {bd_b}, 0.16)'
    inactive_badge_bg = f'rgba({tr_r}, {tr_g}, {tr_b}, 0.72)'

    return f"""
/* ==========================================================================
 * Ventura authoritative overrides (adapted M3E-GNOME Shell 51.2, rose-dominant)
 * - Top bar: 100% transparent, 3 independent charcoal pills ({tb_pill_hex} @ {int(tb_op * 100)}%)
 *   with Ice Cyan ({tb_fg}) foreground, native height/typography, Medium 500 clock
 * - Quick Settings: {int(qs_op * 100)}% neutral graphite tint ({sp['panel_surface']}), 2-column layout
 * - Calendar panel: {int(cal_op * 100)}% neutral graphite tint (high legibility over text)
 * - Other frosted surfaces: {int(fr_op * 100)}% neutral graphite tint, thin low-opacity border
 * - Cards: opaque {sp['surface_elevated']} with 22px rounded corners (zero stacked bleed-through)
 * - Accents: Rose primary ({sp['primary']}), Lavender secondary ({sp['secondary']}), Cyan tertiary ({sp['tertiary']})
 * - Typography: Roboto (direct family name avoids StThemeNode parse warnings)
 * ========================================================================== */

stage {{
  font-family: Roboto;
  color: {sp['fg']};
}}

/* Fully transparent top bar across all modes; space between the three pill groups stays transparent. */
#panel,
#panel:overview,
#panel.unlock-screen,
#panel.login-screen,
#panel.lock-screen,
#panel.m3e-on-overview {{
  background-color: transparent;
  background-gradient-direction: none;
  background-gradient-start: transparent;
  background-gradient-end: transparent;
  border: none;
  box-shadow: none;
  height: 2.2em;
  padding: 0 6px;
  font-family: Roboto;
  color: {tb_fg};
}}

/* Keep .clock-display container transparent so the pill lives strictly on .clock (no nested pills). */
#panel .panel-button.clock-display,
#panel .panel-button.clock-display:hover,
#panel .panel-button.clock-display:focus,
#panel .panel-button.clock-display:active,
#panel .panel-button.clock-display:checked,
#panel .panel-button.clock-display:active:hover,
#panel .panel-button.clock-display:checked:hover,
#panel:overview .panel-button.clock-display,
#panel:overview .panel-button.clock-display:hover,
#panel:overview .panel-button.clock-display:focus,
#panel:overview .panel-button.clock-display:active,
#panel:overview .panel-button.clock-display:checked,
#panel:overview .panel-button.clock-display:active:hover,
#panel:overview .panel-button.clock-display:checked:hover {{
  background-color: transparent;
  box-shadow: none;
  color: {tb_fg};
  margin: 0;
  padding: 0;
  -natural-hpadding: 0;
  -minimum-hpadding: 0;
}}

/* Left pill (workspaces) & right pill (system indicators): independent floating charcoal pills. */
#panel #panelLeft .panel-button,
#panel #panelRight .panel-button,
#panel:overview #panelLeft .panel-button,
#panel:overview #panelRight .panel-button,
#panel.m3e-on-overview #panelLeft .panel-button,
#panel.m3e-on-overview #panelRight .panel-button,
#panel .panel-button.clock-display .clock,
#panel:overview .panel-button.clock-display .clock,
#panel.m3e-on-overview .panel-button.clock-display .clock {{
  background-color: {tb_pill_bg};
  color: {tb_fg};
  border-radius: 9999px;
  box-shadow: none;
  font-family: Roboto;
  height: 28px;
  min-height: 28px;
  margin: 3px 2px;
}}

#panel #panelLeft .panel-button,
#panel:overview #panelLeft .panel-button {{
  -natural-hpadding: 14px;
  -minimum-hpadding: 12px;
}}

#panel #panelRight .panel-button,
#panel:overview #panelRight .panel-button {{
  -natural-hpadding: 14px;
  -minimum-hpadding: 12px;
}}

#panel #panelRight .panel-button .panel-status-indicators-box,
#panel:overview #panelRight .panel-button .panel-status-indicators-box {{
  spacing: 12px;
}}

#panel #panelRight .panel-button .power-status.panel-status-indicators-box,
#panel:overview #panelRight .panel-button .power-status.panel-status-indicators-box {{
  spacing: 0;
}}

#panel .panel-button.clock-display .clock,
#panel:overview .panel-button.clock-display .clock {{
  font-weight: 500;
  padding: 0 14px;
}}

#panel .panel-button.clock-display .messages-indicator,
#panel:overview .panel-button.clock-display .messages-indicator {{
  color: {tb_fg};
  background-color: transparent;
}}

/* Hover: slightly brightened charcoal with subtle Ice Cyan ring (zero nested boxes). */
#panel #panelLeft .panel-button:hover,
#panel #panelRight .panel-button:hover,
#panel:overview #panelLeft .panel-button:hover,
#panel:overview #panelRight .panel-button:hover,
#panel.m3e-on-overview #panelLeft .panel-button:hover,
#panel.m3e-on-overview #panelRight .panel-button:hover,
#panel .panel-button.clock-display:hover .clock,
#panel:overview .panel-button.clock-display:hover .clock,
#panel.m3e-on-overview .panel-button.clock-display:hover .clock {{
  background-color: {tb_pill_hover_bg};
  box-shadow: inset 0 0 0 1px {tb_pill_hover_ring};
  color: {tb_fg};
}}

/* Keyboard focus ring matching Ice Cyan pill palette. */
#panel #panelLeft .panel-button:focus,
#panel #panelRight .panel-button:focus,
#panel:overview #panelLeft .panel-button:focus,
#panel:overview #panelRight .panel-button:focus,
#panel .panel-button.clock-display:focus .clock,
#panel:overview .panel-button.clock-display:focus .clock {{
  background-color: {tb_pill_hover_bg};
  box-shadow: inset 0 0 0 1px {tb_pill_focus_ring};
  color: {tb_fg};
}}

/* Active / checked / menu open:
 * - Left & center pills invert cleanly to Ice Cyan (#A5E5FF) with charcoal fg (#16161E).
 * - Right pill stays deep charcoal with a crisp 1.5px Ice Cyan ring so the battery pill's
 *   cutout percentage digits (drawn via cairo CLEAR over Lavender/Cyan/Rose fills) keep high contrast! */
#panel #panelLeft .panel-button:active,
#panel #panelLeft .panel-button:active:focus,
#panel #panelLeft .panel-button:active:hover,
#panel #panelLeft .panel-button:checked,
#panel #panelLeft .panel-button:checked:focus,
#panel #panelLeft .panel-button:checked:hover,
#panel:overview #panelLeft .panel-button:active,
#panel:overview #panelLeft .panel-button:checked,
#panel:overview #panelLeft .panel-button:checked:hover,
#panel.m3e-on-overview #panelLeft .panel-button:active,
#panel.m3e-on-overview #panelLeft .panel-button:checked,
#panel .panel-button.clock-display:active .clock,
#panel .panel-button.clock-display:active:focus .clock,
#panel .panel-button.clock-display:active .clock:hover,
#panel .panel-button.clock-display:checked .clock,
#panel .panel-button.clock-display:checked:focus .clock,
#panel .panel-button.clock-display:checked .clock:hover,
#panel:overview .panel-button.clock-display:active .clock,
#panel:overview .panel-button.clock-display:checked .clock,
#panel.m3e-on-overview .panel-button.clock-display:active .clock,
#panel.m3e-on-overview .panel-button.clock-display:checked .clock {{
  background-color: {tb_fg};
  color: {tb_pill_hex};
  box-shadow: none;
}}

#panel #panelRight .panel-button:active,
#panel #panelRight .panel-button:active:focus,
#panel #panelRight .panel-button:active:hover,
#panel #panelRight .panel-button:checked,
#panel #panelRight .panel-button:checked:focus,
#panel #panelRight .panel-button:checked:hover,
#panel:overview #panelRight .panel-button:active,
#panel:overview #panelRight .panel-button:checked,
#panel:overview #panelRight .panel-button:checked:hover,
#panel.m3e-on-overview #panelRight .panel-button:active,
#panel.m3e-on-overview #panelRight .panel-button:checked {{
  background-color: rgba({tb_r}, {tb_g}, {tb_b}, 0.94);
  box-shadow: inset 0 0 0 1.5px {tb_fg};
  color: {tb_fg};
}}

#panel .panel-button#panelActivities .workspace-dot,
#panel:overview .panel-button#panelActivities .workspace-dot {{
  background-color: {tb_fg};
  min-width: 0.5455em;
  min-height: 0.5455em;
}}

#panel .panel-button#panelActivities:active .workspace-dot,
#panel .panel-button#panelActivities:checked .workspace-dot,
#panel:overview .panel-button#panelActivities:active .workspace-dot,
#panel:overview .panel-button#panelActivities:checked .workspace-dot {{
  background-color: {tb_pill_hex};
}}

#panel .panel-button .system-status-icon {{
  icon-size: 16px;
  padding: 0 2px;
  margin: 0;
  color: {tb_fg};
}}

#panel .panel-button:active .system-status-icon,
#panel .panel-button:checked .system-status-icon,
#panel:overview .panel-button:active .system-status-icon,
#panel:overview .panel-button:checked .system-status-icon {{
  color: {tb_fg};
}}

/* Horizontal Android 16 battery pill (reused from m3e-gnome-extensions/status-bar)
 * Shared state colors are declared in status-bar's stylesheet.css so st_sheet passes cleanly. */
#panel .status-bar-battery {{
  -status-bar-height: {bat_tb_h}px;
  -status-bar-low: {sp['error']};
  color: {sp['fg']};
  font-weight: 600;
  margin-left: 4px;
}}

.quick-settings-system-item .power-item.ventura-qs-battery-btn,
.quick-settings-system-item .power-item.ventura-qs-battery-btn:hover,
.quick-settings-system-item .power-item.ventura-qs-battery-btn:focus,
.quick-settings-system-item .power-item.ventura-qs-battery-btn:active {{
  background-color: transparent;
  padding: 0;
  margin: 0;
  min-width: 0;
  min-height: 0;
  border-radius: 9999px;
  box-shadow: none;
}}

.quick-settings-system-item .power-item.ventura-qs-battery-btn:hover {{
  box-shadow: 0 0 0 2px rgba({fg_r}, {fg_g}, {fg_b}, 0.22);
}}

.quick-settings-system-item .power-item.ventura-qs-battery-btn:focus {{
  box-shadow: 0 0 0 2px rgba({tg_r}, {tg_g}, {tg_b}, 0.55);
}}

.qs-status-bar-battery {{
  -status-bar-height: {bat_qs_h}px;
  -status-bar-low: {sp['error']};
  color: {sp['fg']};
  font-weight: 700;
}}

/* Quick Settings: {int(qs_op * 100)}% neutral graphite tint, native 2-column desktop proportions */
.popup-menu-content.quick-settings {{
  background-color: {qs_bg};
  border: 1px solid {border};
  border-radius: 26px;
  padding: 18px;
  box-shadow: 0 8px 24px rgba(13, 14, 20, 0.45);
}}

.quick-settings-grid {{
  spacing-rows: 10px;
  spacing-columns: 10px;
}}

.quick-toggle,
.quick-toggle-has-menu {{
  min-height: 54px;
}}

.quick-settings-grid > .quick-toggle,
.quick-settings-grid > .quick-toggle-has-menu {{
  min-width: 186px;
  max-width: 186px;
}}

.quick-toggle > StBoxLayout,
.quick-toggle:ltr > StBoxLayout,
.quick-toggle:rtl > StBoxLayout {{
  padding: 0 12px 0 8px;
  spacing: 8px;
}}

.quick-toggle .quick-toggle-icon {{
  icon-size: 20px;
  padding: 10px;
}}

.quick-toggle .quick-toggle-title {{
  font-size: 10.5pt;
  font-weight: 500;
}}

.quick-toggle .quick-toggle-subtitle {{
  font-size: 9pt;
}}

/* Active tiles: noticeably flatter rounded rectangles (Rose primary, Lavender secondary, Cyan tertiary);
 * Inactive tiles: graphite #292A33 fully rounded pills clearly separated from #1C1D25 panel. */
.quick-toggle,
.quick-toggle-has-menu {{
  background-color: {inactive_tile_bg};
  color: {sp['fg']};
  border-radius: 9999px;
}}

.quick-toggle:hover,
.quick-toggle:focus:hover {{
  background-color: {inactive_tile_bg};
  box-shadow: inset 0 0 0 100px rgba({fg_r}, {fg_g}, {fg_b}, 0.08);
  color: {sp['fg']};
}}

.quick-toggle:checked,
.quick-toggle:checked:hover,
.quick-toggle:checked:focus {{
  background-color: {sp['primary']};
  color: {sp['bg_deep']};
  border-radius: 16px;
}}

.quick-toggle-has-menu:checked {{
  background-color: {sp['primary']};
  color: {sp['bg_deep']};
  border-radius: 16px;
}}

/* Semantic secondary (Lavender) & tertiary (Cyan) accents tagged by m3e-motion semantic-accents.js */
.quick-toggle.ventura-accent-secondary:checked,
.quick-toggle.ventura-accent-secondary:checked:hover,
.quick-toggle.ventura-accent-secondary:checked:focus,
.quick-toggle-has-menu.ventura-accent-secondary:checked {{
  background-color: {sp['secondary']};
  color: {sp['bg_deep']};
}}

.quick-toggle.ventura-accent-tertiary:checked,
.quick-toggle.ventura-accent-tertiary:checked:hover,
.quick-toggle.ventura-accent-tertiary:checked:focus,
.quick-toggle-has-menu.ventura-accent-tertiary:checked {{
  background-color: {sp['tertiary']};
  color: {sp['bg_deep']};
}}

.quick-toggle-has-menu .quick-toggle .quick-toggle-icon {{
  background-color: {inactive_badge_bg};
  color: {sp['fg']};
  border-radius: 9999px;
}}

.quick-toggle-has-menu:checked .quick-toggle,
.quick-toggle-has-menu:checked .quick-toggle:hover,
.quick-toggle-has-menu:checked .quick-toggle:checked,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button:hover,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button:focus,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button:checked,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button:checked:hover {{
  color: {sp['bg_deep']};
}}

.quick-toggle-has-menu .quick-toggle:ltr:checked,
.quick-toggle-has-menu .quick-toggle:ltr:checked:hover,
.quick-toggle-has-menu .quick-toggle:ltr:checked:active {{
  border-radius: 16px 0 0 16px;
}}

.quick-toggle-has-menu .quick-toggle:rtl:checked,
.quick-toggle-has-menu .quick-toggle:rtl:checked:hover,
.quick-toggle-has-menu .quick-toggle:rtl:checked:active {{
  border-radius: 0 16px 16px 0;
}}

.quick-settings .quick-toggle-has-menu .quick-toggle-menu-button:ltr:checked,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button:ltr {{
  border-radius: 0 16px 16px 0;
}}

.quick-settings .quick-toggle-has-menu .quick-toggle-menu-button:rtl:checked,
.quick-settings .quick-toggle-has-menu:checked .quick-toggle-menu-button:rtl {{
  border-radius: 16px 0 0 16px;
}}

.quick-toggle-has-menu .quick-toggle:ltr:checked:last-child,
.quick-toggle-has-menu .quick-toggle:rtl:checked:last-child {{
  border-radius: 16px;
}}

.quick-toggle-has-menu .quick-toggle:checked .quick-toggle-icon {{
  background-color: {active_badge_bg};
  color: {sp['bg_deep']};
  border-radius: 12px;
}}

.quick-settings .quick-toggle-has-menu .quick-toggle-menu-button StIcon {{
  icon-size: 18px;
}}

.quick-settings-system-item .power-item,
.quick-settings-system-item .icon-button,
.quick-settings-system-item .icon-button:focus,
.quick-settings-system-item .icon-button:focus:hover {{
  background-color: {inactive_tile_bg};
  color: {sp['fg']};
}}

.quick-settings-system-item .icon-button:hover,
.quick-settings-system-item .power-item:hover {{
  background-color: {inactive_tile_bg};
  box-shadow: inset 0 0 0 100px rgba({fg_r}, {fg_g}, {fg_b}, 0.08);
  color: {sp['fg']};
}}

.quick-settings-system-item .icon-button StIcon {{
  icon-size: 20px;
}}

/* Quick Settings submenus:
 * - Container horizontal padding (6px) creates the rounded highlight inset without
 *   shifting individual row boxes with margins.
 * - min-height: 0 + padding: 8px 10px overrides upstream 33-tile-menu.css's
 *   48px / padding: 0 rule, restoring clean single-line vertical alignment for
 *   Wi-Fi and Bluetooth icon+label rows while keeping 10px rounded highlights. */
.quick-toggle-menu,
.quick-toggle-menu:hover,
.quick-toggle-menu:active,
.quick-toggle-menu:active:hover,
.quick-toggle-menu:active:focus,
.quick-toggle-menu:focus,
.quick-toggle-menu:focus:hover,
.quick-toggle-menu:insensitive {{
  padding: 12px 6px;
}}

.quick-toggle-menu .header {{
  padding-left: 10px;
  padding-right: 10px;
}}

.quick-toggle-menu .header .icon.active {{
  background-color: {sp['primary']};
  color: {sp['bg_deep']};
}}

.quick-toggle-menu.ventura-accent-secondary .header .icon.active {{
  background-color: {sp['secondary']};
  color: {sp['bg_deep']};
}}

.quick-toggle-menu.ventura-accent-tertiary .header .icon.active {{
  background-color: {sp['tertiary']};
  color: {sp['bg_deep']};
}}

.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-item .slider,
.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-item .slider:hover,
.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-item .slider:active,
.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-item .slider:focus {{
  -barlevel-active-background-color: {sp['secondary']};
  color: {sp['secondary']};
}}

.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-level .icon-button:checked,
.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-level .icon-button:checked:hover,
.quick-toggle-menu.ventura-accent-secondary .keyboard-brightness-level .icon-button:checked:focus {{
  background-color: {sp['secondary']};
  color: {sp['bg_deep']};
}}

.quick-toggle-menu .popup-menu-item,
.quick-toggle-menu .popup-menu-item:hover,
.quick-toggle-menu .popup-menu-item:focus,
.quick-toggle-menu .popup-menu-item:selected,
.quick-toggle-menu .popup-menu-item:active,
.quick-toggle-menu .popup-menu-item:active:hover,
.quick-toggle-menu .popup-menu-item:active:focus {{
  min-height: 0;
  margin: 0;
  padding: 8px 10px;
  border-radius: 10px;
}}

.quick-toggle-menu .popup-menu-item.popup-separator-menu-item {{
  min-height: auto;
  margin: 0;
  padding: 0;
  border-radius: 0;
}}

.quick-toggle-menu .popup-separator-menu-item .popup-separator-menu-item-separator {{
  margin: 2px 10px;
}}

/* Consistent rounded highlights across generic popup menus and nested submenus
 * (.popup-menu-content already carries 4px padding, so 2px margin = 6px total inset). */
.popup-menu-content > .popup-menu-item,
.popup-menu-content > .popup-menu-section > .popup-menu-item {{
  margin: 0 2px;
  padding: 0 14px;
  border-radius: 10px;
}}

.popup-sub-menu .popup-menu-item,
.popup-sub-menu .popup-menu-item:last-child,
.popup-sub-menu .popup-menu-section:last-child .popup-menu-item:last-child,
.popup-menu-content > .popup-sub-menu:last-child .popup-menu-item:last-child {{
  margin: 0 6px;
  padding: 0 10px;
  border-radius: 10px;
}}

.popup-menu-item.popup-submenu-menu-item:checked,
.popup-menu-content > .popup-menu-item.popup-submenu-menu-item:checked:first-child,
.popup-menu-content > .popup-menu-section:first-child > .popup-menu-item.popup-submenu-menu-item:checked:first-child {{
  border-radius: 10px 10px 0 0 !important;
}}

.popup-menu-content > .popup-menu-item.popup-separator-menu-item,
.popup-menu-content > .popup-menu-section > .popup-menu-item.popup-separator-menu-item,
.popup-sub-menu .popup-menu-item.popup-separator-menu-item {{
  margin: 0;
  padding: 0;
  border-radius: 0;
}}

/* Desktop-proportioned M3 Expressive segmented sliders:
 * - Unfilled track: #363743 (clearly visible against #1C1D25 panel & #292A33 inactive pills)
 * - Volume / default: Rose (#F7768E) filled track + matching handle (`color`)
 * - Brightness (.ventura-accent-secondary): Lavender (#BB9AF7) filled track + matching handle */
.slider,
.slider:hover,
.slider:active,
.slider:focus {{
  -barlevel-height: 28px;
  -barlevel-background-color: {slider_track_bg};
  -barlevel-active-background-color: {sp['primary']};
  -barlevel-overdrive-color: {sp['error']};
  -slider-handle-radius: 2px;
  color: {sp['primary']};
}}

.quick-slider .slider,
.quick-slider .slider:hover,
.quick-slider .slider:active,
.quick-slider .slider:focus {{
  -barlevel-background-color: {slider_track_bg};
}}

.quick-slider.ventura-accent-secondary .slider,
.quick-slider.ventura-accent-secondary .slider:hover,
.quick-slider.ventura-accent-secondary .slider:active,
.quick-slider.ventura-accent-secondary .slider:focus {{
  -barlevel-active-background-color: {sp['secondary']};
  color: {sp['secondary']};
}}

.quick-slider .icon-button.flat:first-child:ltr {{
  margin-left: 4px;
}}

/* Monochrome brightness/volume icons in Quick Settings */
.quick-slider .icon-button StIcon {{
  icon-size: 20px;
  color: {sp['fg']};
  -st-icon-style: symbolic;
}}

/* Other frosted surfaces: {int(fr_op * 100)}% dark tint, thin low-opacity border.
 * Reuse the notification banner's 22px rounded-rectangle card geometry across
 * calendar notifications and comparable cards (never 3px welded seams or ellipses). */
.popup-menu-content,
.popup-menu-content.datemenu-popover,
.modal-dialog,
.osd-window,
.switcher-list,
.workspace-switcher-container,
.screenshot-ui-panel {{
  background-color: {frost_bg};
  border: 1px solid {border};
}}

.popup-menu-content.datemenu-popover {{
  background-color: {cal_bg};
  border-radius: 22px;
  padding: 14px;
}}

.datemenu-calendar-column .datemenu-displays-box,
.message-list-sections,
.message-list-section-list {{
  spacing: 8px;
}}

.message,
.message:focus,
.message-view .message,
.message:m3e-first,
.message:m3e-last,
.message:m3e-first:m3e-last,
.message-view .message:m3e-first,
.message-view .message:m3e-last,
.message-view .message:m3e-first:m3e-last,
.message:second-in-stack,
.message:lower-in-stack,
.events-button,
.events-button:focus,
.events-button:m3e-first,
.events-button:m3e-last,
.events-button:m3e-first:m3e-last,
.world-clocks-button,
.world-clocks-button:focus,
.world-clocks-button:m3e-first,
.world-clocks-button:m3e-last,
.world-clocks-button:m3e-first:m3e-last,
.weather-button,
.weather-button:focus,
.weather-button:m3e-first,
.weather-button:m3e-last,
.weather-button:m3e-first:m3e-last {{
  background-color: {card_bg};
  border: 1px solid {border};
  border-radius: 22px;
}}

.message:hover,
.events-button:hover,
.world-clocks-button:hover,
.weather-button:hover {{
  background-color: {card_bg};
  box-shadow: inset 0 0 0 100px rgba({fg_r}, {fg_g}, {fg_b}, 0.08);
}}

/* Restore native GNOME Screenshot UI geometry (remove upstream M3E's 9999px stadium ellipse). */
.screenshot-ui-panel {{
  border-radius: 32px;
  padding: 18px;
  padding-bottom: 12px;
  margin-bottom: 4em;
  spacing: 12px;
}}

.screenshot-ui-type-button,
.screenshot-ui-type-button:first-child,
.screenshot-ui-type-button:last-child,
.screenshot-ui-type-button:first-child:rtl,
.screenshot-ui-type-button:last-child:rtl,
.screenshot-ui-type-button:active,
.screenshot-ui-type-button:first-child:active,
.screenshot-ui-type-button:last-child:active,
.screenshot-ui-type-button:first-child:active:rtl,
.screenshot-ui-type-button:last-child:active:rtl,
.screenshot-ui-type-button:checked,
.screenshot-ui-type-button:checked:hover,
.screenshot-ui-type-button:checked:active,
.screenshot-ui-type-button:checked:focus,
.screenshot-ui-type-button:checked:rtl,
.screenshot-ui-type-button:checked:hover:rtl,
.screenshot-ui-type-button:checked:active:rtl,
.screenshot-ui-type-button:checked:focus:rtl {{
  min-width: 48px;
  padding: 12px 18px;
  border-radius: 14px;
}}

.screenshot-ui-type-button .icon-label-button-container > StIcon {{
  icon-size: 32px;
}}

.calendar .calendar-day-heading {{
  color: {sp['fg_secondary']};
}}

.calendar .calendar-day.calendar-today {{
  background-color: {sp['primary']};
  color: {sp['bg_deep']};
  font-weight: 600;
}}
"""


def compile_m3e_shell_css(tokens=None, *, solid_fallback=None):
    """Compile adapted upstream M3E Shell 51 CSS modules with Tokyo Night tokens."""
    if tokens is None:
        tokens = load_tokens()
    if solid_fallback is None:
        solid_fallback = bool(tokens['surfaces'].get('solid_fallback', False))
    if not M3E_SHELL_DIR.is_dir():
        raise FileNotFoundError(
            f'Target gnome-shell requires upstream m3e-gnome at {M3E_SHELL_DIR}. '
            f'Clone with: git clone https://github.com/maximeallanic/m3e-gnome.git references/m3e-gnome'
        )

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
            rendered = _strip_provisional_panel_bg(rendered)
        chunks.append(f'/* --- upstream: {css_file.name} --- */\n{rendered}\n')

    chunks.append(_ventura_override_css(tokens, solid_fallback=solid_fallback))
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
            f'Clone with: git clone https://github.com/maximeallanic/m3e-gnome.git references/m3e-gnome'
        )
    roles = build_m3e_color_map(tokens)
    raw = M3E_EXT_TEMPLATE.read_text(encoding='utf-8')
    # Strip the upstream `* { font-weight: normal !important; }` rule.
    raw = re.sub(r'\*\s*\{\s*font-weight:\s*normal\s*!important;\s*\}', '/* no-bold rule excluded */', raw)
    rendered = render_template(raw, roles)
    # Tighten upstream bottom-dock floating gap from 16px to 6px so the dock
    # sits neatly near the bottom edge instead of floating high over windows.
    rendered = rendered.replace(
        'margin: 0 0 16px 0 !important;',
        'margin: 0 0 6px 0 !important;',
    ).replace(
        'padding: 4px 0 20px 0 !important;',
        'padding: 4px 0 10px 0 !important;',
    ).replace(
        'margin: 0 4px 16px 4px !important;',
        'margin: 0 4px 6px 4px !important;',
    )
    return (
        '/* Ventura Tokyo Night — extension stylesheet (adapted from MIT m3e-gnome) */\n'
        + rendered
    )


def _require_m3e_ext_src(target):
    uuid = M3E_EXT_UUIDS[target]
    src = M3E_EXT_REPO / 'extensions' / uuid
    if not src.is_dir():
        raise FileNotFoundError(
            f'Target {target} requires upstream m3e-gnome-extensions at {src}. '
            f'Clone with: git clone https://github.com/maximeallanic/m3e-gnome-extensions.git references/m3e-gnome-extensions'
        )
    return src, uuid


def _patch_m3e_motion_menus(src_text):
    """GNOME Shell 51.2 compatibility patch for upstream m3e-motion/components/menus.js.

    In GNOME Shell 51.2 (boxpointer.js), `_muteKeys` and `_muteInput` are
    Clutter.KeyController and Clutter.ClickGesture objects toggled via `.enabled`,
    not booleans. Upstream 0.2.0 still assigns booleans directly, which breaks
    Quick Settings opening after disabling m3e-motion with:
      TypeError: can't assign to property "enabled" on true: not an object
    """
    patched = src_text
    for obj in ('box', 'this'):
        for prop in ('_muteKeys', '_muteInput'):
            for val in ('true', 'false'):
                patched = patched.replace(f'{obj}.{prop} = {val};', f'{obj}.{prop}.enabled = {val};')
    if patched == src_text:
        raise RuntimeError(
            'Target m3e-motion: expected _muteKeys/_muteInput boolean assignments not found in '
            'components/menus.js; review upstream revision before applying Shell 51.2 patch.'
        )
    return patched


SEMANTIC_ACCENTS_JS = """// Minimal event-driven semantic accent tagger for Ventura Quick Settings.
// Identifies controls by iconName / GObject class (locale-independent), adds
// standard CSS classes so Rose / Lavender / Cyan roles apply cleanly without
// polling, timers, or background services. Fully reverted on disable().
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export const NAME = 'semantic-accents';

const SECONDARY_CLASS = 'ventura-accent-secondary'; // Lavender #BB9AF7
const TERTIARY_CLASS = 'ventura-accent-tertiary';   // Cyan #7DCFFF

let grid = null;
let childAddedId = 0;
const tagged = new Map();

function tag(actor, cls) {
    if (!actor || tagged.has(actor))
        return;
    actor.add_style_class_name(cls);
    const destroyId = actor.connect('destroy', () => tagged.delete(actor));
    tagged.set(actor, {cls, destroyId});
}

function classify(actor) {
    const icon = actor?.iconName ?? actor?.icon_name ?? actor?.gicon?.get_names?.()?.[0] ?? '';
    const name = actor?.constructor?.name ?? '';
    let cls = null;
    if (name === 'BrightnessItem' || name === 'KeyboardBrightnessToggle' || icon.includes('brightness'))
        cls = SECONDARY_CLASS;
    else if (name === 'DarkModeToggle' || name === 'NightLightToggle' ||
             icon.includes('dark-mode') || icon.includes('night-light'))
        cls = SECONDARY_CLASS;
    else if (name === 'BluetoothToggle' || icon.startsWith('bluetooth-'))
        cls = TERTIARY_CLASS;
    if (cls) {
        tag(actor, cls);
        if (actor?.menu?.box)
            tag(actor.menu.box, cls);
    }
}

export function enable() {
    const qs = Main.panel.statusArea.quickSettings;
    if (!qs)
        return;
    grid = qs.menu?._grid ?? null;
    if (grid) {
        for (const child of grid.get_children())
            classify(child);
        childAddedId = grid.connect('child-added', (_g, child) => classify(child));
    }
    if (qs._brightness)
        classify(qs._brightness);
    for (const item of qs._indicators?.get_children?.() ?? [])
        classify(item);
}

export function disable() {
    if (grid && childAddedId) {
        grid.disconnect(childAddedId);
        childAddedId = 0;
    }
    grid = null;
    for (const [actor, {cls, destroyId}] of tagged) {
        try {
            actor.disconnect(destroyId);
            actor.remove_style_class_name(cls);
        } catch (_e) {
            // Actor already disposed during Shell teardown.
        }
    }
    tagged.clear();
}
"""


def _patch_status_bar_battery(src_text):
    """Extend upstream status-bar battery.js with Ventura proportions, solid
    graphite track, unified filled/unfilled text contrast, white charging bolt,
    and a second instance reusing the same Battery widget and UPower state
    inside Quick Settings' native powerToggle button.
    """
    txt = src_text
    replacements = [
        (
            'const WIDTH = 1.84;                     // pill width',
            'const WIDTH = 2.4;                      // ~36px @ 15px (top bar), ~67px @ 28px (Quick Settings)',
        ),
        (
            'const DIGITS = 0.67;                    // ink height of the digits',
            'const DIGITS = 0.65;                    // ink height of the digits',
        ),
        (
            'const DIGITS_MARGIN = 0.7;              // max ink width of the digits / pill (stops before the bolt)',
            'const DIGITS_MARGIN = 0.74;             // max ink width of the digits / pill ("100" fits cleanly)',
        ),
        (
            "    _init() {\n        super._init({style_class: 'status-bar-battery', y_align: Clutter.ActorAlign.CENTER});",
            "    _init(styleClass = 'status-bar-battery') {\n        super._init({style_class: styleClass, y_align: Clutter.ActorAlign.CENTER});",
        ),
        (
            "        const fill = this._plugged ? this._color('-status-bar-charging')\n            : low ? this._color('-status-bar-low') : text;",
            "        const fill = this._plugged ? this._color('-status-bar-charging')\n            : low ? this._color('-status-bar-low') : this._color('-status-bar-normal');\n        const track = this._color('-status-bar-track');\n        const filledText = this._color('-status-bar-charging-text');\n        const boltColor = this._color('-status-bar-bolt');",
        ),
        (
            '        rgba(text, TRACK);\n        cr.paint();',
            '        rgba(track);\n        cr.paint();',
        ),
        (
            "        if (this._plugged) {\n            rgba(this._color('-status-bar-charging-text'));\n        } else {\n            cr.setOperator(cairo.Operator.DEST_OUT);\n            cr.setSourceRGBA(0, 0, 0, 1);\n        }",
            '        rgba(filledText);',
        ),
        (
            '        rgba(text);\n        cr.mask(shape);',
            '        rgba(boltColor);\n        cr.mask(shape);',
        ),
        (
            """function apply() {
    const {system, battery, client} = state;
    const {powerToggle} = system._systemItem;
    const present = powerToggle.visible;
    const proxy = powerToggle._proxy;
    if (present)
        battery.refresh(proxy.Percentage, !client.on_battery);
    battery.visible = present;""",
            """function apply() {
    const {system, battery, qsBattery, client} = state;
    const {powerToggle} = system._systemItem;
    const present = powerToggle.visible;
    const proxy = powerToggle._proxy;
    if (present) {
        battery.refresh(proxy.Percentage, !client.on_battery);
        qsBattery.refresh(proxy.Percentage, !client.on_battery);
    }
    battery.visible = present;
    qsBattery.visible = present;""",
        ),
        (
            """function install(system, client) {
    const battery = new Battery();
    const {powerToggle} = system._systemItem;
    state = {system, battery, client};
    state.ids = [
        [client, client.connect('notify::on-battery', apply)],
        [powerToggle._proxy, powerToggle._proxy.connect('g-properties-changed', apply)],
        [powerToggle, powerToggle.connect('notify::visible', apply)],
        [system._indicator, system._indicator.connect('notify::visible', apply)],
        [system._percentageLabel, system._percentageLabel.connect('notify::visible', apply)],
        [battery, battery.connect('notify::visible', () => system._syncIndicatorsVisible())],
    ];
    system.add_child(battery);
    apply();
}""",
            """function install(system, client) {
    const battery = new Battery('status-bar-battery');
    const qsBattery = new Battery('qs-status-bar-battery');
    const {powerToggle} = system._systemItem;
    const origChild = powerToggle.get_child();
    state = {system, battery, qsBattery, origChild, client};
    powerToggle.add_style_class_name('ventura-qs-battery-btn');
    powerToggle.set_child(qsBattery);
    state.ids = [
        [client, client.connect('notify::on-battery', apply)],
        [powerToggle._proxy, powerToggle._proxy.connect('g-properties-changed', apply)],
        [powerToggle, powerToggle.connect('notify::visible', apply)],
        [system._indicator, system._indicator.connect('notify::visible', apply)],
        [system._percentageLabel, system._percentageLabel.connect('notify::visible', apply)],
        [battery, battery.connect('notify::visible', () => system._syncIndicatorsVisible())],
    ];
    system.add_child(battery);
    apply();
}""",
        ),
        (
            """    const {system, battery} = state;
    for (const [object, id] of state.ids)
        object.disconnect(id);
    battery.destroy();""",
            """    const {system, battery, qsBattery, origChild} = state;
    for (const [object, id] of state.ids)
        object.disconnect(id);
    const {powerToggle} = system._systemItem;
    if (powerToggle && origChild) {
        powerToggle.remove_style_class_name('ventura-qs-battery-btn');
        powerToggle.set_child(origChild);
    }
    qsBattery.destroy();
    battery.destroy();""",
        ),
    ]
    for old, new in replacements:
        if old not in txt:
            raise RuntimeError(f'Target m3e-status-bar: expected snippet not found in battery.js: {old[:60]!r}')
        txt = txt.replace(old, new, 1)
    return txt


def render_m3e_extension(target, tokens=None):
    """Yield `(relative_path, bytes)` for an independent M3E extension target.

    Applies only the minimal documented Ventura adaptations:
      - m3e-status-bar: excludes Volume module (keeps speaker visible); charging colors from shell_palette.
      - m3e-motion: UI components only (preserves native window/overview/workspace animations
        and excludes Menus/panel-shade.js which caused Quick Settings submenu overlap in Shell 51.2),
        HANDLE_HEIGHT=36 for 28px desktop segmented track, Shell 51.2 BoxPointer .enabled patch,
        and minimal semantic-accents.js class tagger (tags toggles + menu.box; zero polling/timers).
      - m3e-extensions: upstream unmodified + compiled m3e-extensions.css.
    """
    if tokens is None:
        tokens = load_tokens()
    src, _ = _require_m3e_ext_src(target)
    shared = M3E_EXT_REPO / 'shared' / 'm3e'
    sp = _shell_palette(tokens)
    geom = tokens.get('geometry', {})
    bat_tb_h = int(geom.get('battery_topbar_height_px', 15))
    bat_qs_h = int(geom.get('battery_qs_height_px', 21))
    bat_bolt = sp.get('battery_bolt', '#FFFFFF')

    for path in sorted(src.rglob('*')):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(src).as_posix()
        raw = path.read_bytes()
        if target == 'm3e-status-bar' and rel == 'extension.js':
            txt = raw.decode('utf-8')
            new_txt = txt.replace(
                'const MODULES = [InkWidth, Volume, Battery];',
                'const MODULES = [InkWidth, Battery];',
            )
            if new_txt == txt:
                raise RuntimeError('Target m3e-status-bar: expected MODULES line not found in extension.js')
            raw = new_txt.encode('utf-8')
        elif target == 'm3e-status-bar' and rel == 'battery.js':
            raw = _patch_status_bar_battery(raw.decode('utf-8')).encode('utf-8')
        elif target == 'm3e-status-bar' and rel == 'stylesheet.css':
            raw = (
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
            ).encode('utf-8')
        elif target == 'm3e-motion' and rel == 'extension.js':
            txt = raw.decode('utf-8')
            new_txt = txt.replace(
                "import * as Search from './components/search.js';",
                "import * as Search from './components/search.js';\nimport * as SemanticAccents from './components/semantic-accents.js';",
            )
            new_txt = new_txt.replace(
                'const MODULES = [\n    Gestures, Windows, Workspaces, Overview, Surfaces, System, Notifications,\n    Switch, Slider, Menus, Tiles, View, Search,\n];',
                'const MODULES = [\n    Notifications, Switch, Slider, Tiles, Search, SemanticAccents,\n];',
            )
            if 'SemanticAccents' not in new_txt or 'Windows, Workspaces' in new_txt:
                raise RuntimeError('Target m3e-motion: expected imports/MODULES block not found in extension.js')
            raw = new_txt.encode('utf-8')
        elif target == 'm3e-motion' and rel == 'components/slider.js':
            txt = raw.decode('utf-8')
            new_txt = txt.replace('const HANDLE_HEIGHT = 40;', 'const HANDLE_HEIGHT = 36;', 1)
            if new_txt == txt:
                raise RuntimeError('Target m3e-motion: expected HANDLE_HEIGHT = 40 not found in components/slider.js')
            raw = new_txt.encode('utf-8')
        elif target == 'm3e-motion' and rel == 'components/menus.js':
            raw = _patch_m3e_motion_menus(raw.decode('utf-8')).encode('utf-8')
        yield rel, raw

    if target == 'm3e-motion':
        yield 'components/semantic-accents.js', SEMANTIC_ACCENTS_JS.encode('utf-8')

    # Upstream build step embeds shared/m3e/*.js inside m3e-motion and m3e-extensions.
    if target in ('m3e-motion', 'm3e-extensions'):
        if not shared.is_dir():
            raise FileNotFoundError(f'Target {target} requires upstream shared toolkit at {shared}')
        for path in sorted(shared.glob('*.js')):
            yield f'm3e/{path.name}', path.read_bytes()

    if target == 'm3e-extensions':
        yield 'm3e-extensions.css', compile_m3e_extensions_css(tokens).encode('utf-8')
