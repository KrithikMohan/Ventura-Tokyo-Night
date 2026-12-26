"""Shared semantic token loading, reference resolution, and validation.

Kept free of any dependency on `design.py` or adapters so `design.config()`
can resolve palette references directly without circular imports.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKENS_PATH = ROOT / 'theme' / 'tokens.json'
HEX_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
REF_RE = re.compile(r'\$([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)+)')
ALPHA_RE = re.compile(r'^alpha\(([^,]+),\s*([^)]+)\)$')

REQUIRED_PALETTE_KEYS = (
    'bg', 'bg_deep', 'surface', 'surface_elevated', 'inactive', 'inactive_control',
    'accent', 'accent_secondary', 'fg', 'fg_secondary', 'error', 'success',
)

NUMERIC_GEOMETRY_BOUNDS = {
    'battery_topbar_height_px': (8, 64),
    'battery_qs_height_px': (8, 64),
    'slider_handle_height_px': (12, 80),
    'dock_bottom_gap_px': (0, 64),
}


def hex_to_rgb(hex_color):
    h = hex_color.lstrip('#')
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lookup(tokens, dotted_path):
    cur = tokens
    for part in dotted_path.split('.'):
        if not isinstance(cur, dict) or part not in cur:
            raise ValueError(f'Unknown semantic token reference: ${dotted_path}')
        cur = cur[part]
    return cur


def resolve_value(tokens, raw, _visiting=()):
    """Resolve `$a.b` references and `alpha(color, opacity)` with explicit cycle detection.

    Returns `(resolved_value, trace_label)`.
    """
    if not isinstance(raw, str):
        return raw, str(raw)
    s = raw.strip()
    m_alpha = ALPHA_RE.match(s)
    if m_alpha:
        color_expr, op_expr = m_alpha.group(1).strip(), m_alpha.group(2).strip()
        color_val, color_trace = resolve_value(tokens, color_expr, _visiting)
        op_val, op_trace = resolve_value(tokens, op_expr, _visiting)
        if not isinstance(color_val, str) or not HEX_RE.match(color_val):
            raise ValueError(f'Expected #RRGGBB inside alpha(), got {color_val!r}')
        op = float(op_val)
        if not 0.0 <= op <= 1.0:
            raise ValueError(f'Alpha opacity out of range [0, 1]: {op}')
        r, g, b = hex_to_rgb(color_val)
        return f'rgba({r}, {g}, {b}, {op:.2f})', f'alpha({color_trace}, {op_trace})'
    if s.startswith('$') and REF_RE.fullmatch(s):
        ref = s[1:]
        if ref in _visiting:
            chain = ' -> '.join((*_visiting, ref))
            raise ValueError(f'Cyclic token reference detected: {chain}')
        target = _lookup(tokens, ref)
        val, inner_trace = resolve_value(tokens, target, (*_visiting, ref))
        trace = ref if inner_trace == str(val) else f'{ref}->{inner_trace}'
        return val, trace
    return s, s


def validate_tokens(tokens):
    for key in ('schema_version', 'name', 'palette', 'typography', 'surfaces', 'geometry', 'components', 'overrides'):
        if key not in tokens:
            raise ValueError(f'Missing required token section: {key}')
    pal = tokens['palette']
    for k in REQUIRED_PALETTE_KEYS:
        if k not in pal or not HEX_RE.match(str(pal[k])):
            raise ValueError(f'Invalid palette color {k!r}: {pal.get(k)!r}')
    if 'shell_palette' in tokens:
        sp = tokens['shell_palette']
        if not isinstance(sp, dict):
            raise ValueError('shell_palette must be an object')
        for k, v in sp.items():
            if not HEX_RE.match(str(v)):
                raise ValueError(f'Invalid shell_palette color {k!r}: {v!r}')
    surf = tokens['surfaces']
    for k in ('panel_opacity', 'quick_settings_opacity', 'frosted_surface_opacity', 'border_opacity'):
        v = surf.get(k)
        if not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0:
            raise ValueError(f'Invalid surface opacity {k!r}: {v!r}')
    geom = tokens['geometry']
    for k, (lo, hi) in NUMERIC_GEOMETRY_BOUNDS.items():
        if k in geom:
            v = geom[k]
            if type(v) is not int or not lo <= v <= hi:
                raise ValueError(f'Invalid geometry value {k!r}: {v!r} (expected int in [{lo}, {hi}])')
    if not isinstance(tokens['typography'].get('shell_font_stack'), list) or not tokens['typography']['shell_font_stack']:
        raise ValueError('shell_font_stack must be a non-empty list')
    for comp_name, comp in tokens['components'].items():
        if not isinstance(comp, dict):
            raise ValueError(f'Component {comp_name!r} must be an object')
        for prop, raw in comp.items():
            resolve_value(tokens, raw)
    return tokens


def load_tokens(path=TOKENS_PATH):
    return validate_tokens(json.loads(Path(path).read_text(encoding='utf-8')))


def font_family_css(tokens):
    return ', '.join(
        f'"{f}"' if ' ' in f else f
        for f in tokens['typography']['shell_font_stack']
    )
