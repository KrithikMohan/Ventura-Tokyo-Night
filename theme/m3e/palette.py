"""Material 3 role mapping and upstream M3E template rendering."""
import re

from theme.tokens import hex_to_rgb

COND_RE = re.compile(r'<\*\s*if\s*\{\{\s*is_dark_mode\s*\}\}\s*\*>(.*?)(?:<\*\s*else\s*\*>(.*?))?<\*\s*endif\s*\*>', re.S)
TOKEN_RE = re.compile(r'\{\{\s*colors\.([a-z0-9_]+)\.(?:default|dark)\.(hex|red|green|blue|opacity)\s*\}\}')


def shell_palette(tokens):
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
    sp = shell_palette(tokens)
    return {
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


def render_template(text, roles):
    """Resolve M3E dark-mode conditionals and `{{colors.*}}` placeholders."""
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
        r, g, b = hex_to_rgb(hex_col)
        return str({'red': r, 'green': g, 'blue': b}[prop])

    rendered = TOKEN_RE.sub(repl, text)
    leftover = re.findall(r'\{\{[^}]+\}\}|<\*[^*]+\*>', rendered)
    if leftover:
        raise ValueError(f'Unresolved template placeholders: {leftover[:5]}')
    return rendered


def strip_provisional_panel_bg(css):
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
