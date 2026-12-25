"""Unified semantic theme compiler for Ventura Tokyo Night.

Reads `theme/tokens.json` (palette, typography, surfaces, geometry, components,
and toolkit overrides) together with `config.json` (existing Ventura window
decoration geometry/alignment) and emits native toolkit stylesheets at build
time with source-token traceability comments. Zero runtime translation.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKENS_PATH = ROOT / 'theme' / 'tokens.json'
ICONS_DIR = ROOT / 'assets' / 'icons'
HEX_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
REF_RE = re.compile(r'\$([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)+)')
ALPHA_RE = re.compile(r'^alpha\(([^,]+),\s*([^)]+)\)$')

REQUIRED_PALETTE_KEYS = (
    'bg', 'bg_deep', 'surface', 'surface_elevated', 'inactive', 'inactive_control',
    'accent', 'accent_secondary', 'fg', 'fg_secondary', 'error', 'success',
)


def _lookup(tokens, dotted_path):
    cur = tokens
    for part in dotted_path.split('.'):
        if not isinstance(cur, dict) or part not in cur:
            raise ValueError(f'Unknown semantic token reference: ${dotted_path}')
        cur = cur[part]
    return cur


def _hex_to_rgb(hex_color):
    h = hex_color.lstrip('#')
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def resolve_value(tokens, raw, _depth=0):
    """Resolve a token value (supporting `$a.b` refs and `alpha(color, op)`).

    Returns (resolved_str, trace_label).
    """
    if _depth > 8:
        raise ValueError(f'Cyclic token reference in {raw!r}')
    if not isinstance(raw, str):
        return raw, str(raw)
    s = raw.strip()
    m_alpha = ALPHA_RE.match(s)
    if m_alpha:
        color_expr, op_expr = m_alpha.group(1).strip(), m_alpha.group(2).strip()
        color_val, color_trace = resolve_value(tokens, color_expr, _depth + 1)
        op_val, op_trace = resolve_value(tokens, op_expr, _depth + 1)
        if not isinstance(color_val, str) or not HEX_RE.match(color_val):
            raise ValueError(f'Expected #RRGGBB inside alpha(), got {color_val!r}')
        op = float(op_val)
        if not 0.0 <= op <= 1.0:
            raise ValueError(f'Alpha opacity out of range [0, 1]: {op}')
        r, g, b = _hex_to_rgb(color_val)
        return f'rgba({r}, {g}, {b}, {op:.2f})', f'alpha({color_trace}, {op_trace})'
    if s.startswith('$') and REF_RE.fullmatch(s):
        ref = s[1:]
        target = _lookup(tokens, ref)
        val, inner_trace = resolve_value(tokens, target, _depth + 1)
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
    surf = tokens['surfaces']
    for k in ('panel_opacity', 'quick_settings_opacity', 'frosted_surface_opacity', 'border_opacity'):
        v = surf.get(k)
        if not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0:
            raise ValueError(f'Invalid surface opacity {k!r}: {v!r}')
    if not isinstance(tokens['typography'].get('shell_font_stack'), list) or not tokens['typography']['shell_font_stack']:
        raise ValueError('shell_font_stack must be a non-empty list')
    # Ensure every component value resolves cleanly without cycles.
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


def _format_rule(selector, props, trace=None, include_trace=True):
    lines = []
    if include_trace and trace:
        lines.append(f'/* src: {trace} */')
    lines.append(f'{selector} {{')
    for k, v in props:
        lines.append(f'  {k}: {v};')
    lines.append('}')
    return '\n'.join(lines)


def compile_gnome_shell_css(tokens, *, solid_fallback=None, include_trace=True):
    """Compile minimal Phase 2 GNOME Shell CSS.

    Preserves GNOME Shell 51.2 foreground colors (#ffffff / #fafafb), opacity,
    workspace indicator contrast/animation, panel height, padding, spacing,
    font size, and native icon-size (1.091em). Only adjusts:
      1. Panel background to fully transparent (across all panel modes).
      2. Font family directly to Roboto (avoiding StThemeNode fallback-list parse errors).
      3. Clock font-weight to medium (500) rather than bold.
    Status icon artwork is replaced separately by the Shell-scoped companion
    extension (`gnome-shell-icons`).
    """
    validate_tokens(tokens)
    if solid_fallback is None:
        solid_fallback = bool(tokens['surfaces'].get('solid_fallback', False))

    font_css = font_family_css(tokens)

    def tok(section, key):
        raw = tokens['components'][section][key]
        return resolve_value(tokens, raw)

    # Solid fallback token metadata stays emitted for Phase 3 surfaces.
    qs_bg_key = 'bg_solid' if solid_fallback else 'bg'
    qs_bg, qs_bg_src = tok('quick_settings', qs_bg_key)
    frost_bg_key = 'bg_solid' if solid_fallback else 'bg'
    frost_bg, frost_bg_src = tok('frosted_surface', frost_bg_key)

    header = [
        '/* Ventura Tokyo Night — GNOME Shell stylesheet (Phase 2: Minimal Transparent Top Bar) */',
        f'/* Generated from theme/tokens.json (schema v{tokens["schema_version"]}) — do not edit by hand. */',
        '/* Native GNOME Shell 51.2 white foreground, opacity, workspace dots, panel height, */',
        '/* padding, spacing, font size, and icon sizes are left untouched. */',
        f'/* mode: {"solid-fallback" if solid_fallback else "frosted-tint"} | qs={qs_bg} ({qs_bg_src}) | frosted={frost_bg} ({frost_bg_src}) */',
        '/* NOTE: Disable gradienttopbar@pshow.org for a fully transparent top bar. */',
        '',
    ]

    rules = [
        _format_rule(
            'stage, #panel',
            [
                ('font-family', font_css),
            ],
            trace='typography.shell_font_stack',
            include_trace=include_trace,
        ),
        _format_rule(
            '#panel,\n#panel:overview,\n#panel.unlock-screen,\n#panel.login-screen,\n#panel.lock-screen',
            [
                ('background-color', 'transparent'),
                ('background-gradient-direction', 'none'),
                ('background-gradient-start', 'transparent'),
                ('background-gradient-end', 'transparent'),
                ('border', 'none'),
                ('box-shadow', 'none'),
            ],
            trace='surfaces.panel_opacity (0.0)',
            include_trace=include_trace,
        ),
        _format_rule(
            '#panel .panel-button.clock-display,\n#panel .panel-button.clock-display .clock',
            [
                ('font-weight', '500'),
            ],
            trace='typography.clock_font_weight (medium)',
            include_trace=include_trace,
        ),
    ]

    # Toolkit-specific overrides from tokens.json (applied last for traceability).
    overrides = tokens.get('overrides', {}).get('gnome-shell', {})
    for selector, props in overrides.items():
        if isinstance(props, dict) and props:
            resolved_props = [(k, str(resolve_value(tokens, v)[0])) for k, v in props.items()]
            rules.append(_format_rule(selector, resolved_props, trace=f'overrides.gnome-shell.{selector}', include_trace=include_trace))

    return '\n'.join(header) + '\n\n'.join(rules) + '\n'


def render_symbolic_icon_theme():
    """Yield `(relative_path, bytes)` for the offline Shell-scoped symbolic icons.

    Installed strictly under `~/.local/share/ventura-tokyo-night/shell-icons/`
    (NOT `~/.local/share/icons/`), so global desktop icon themes and all
    application / unrelated symbolic icons are never modified.
    """
    manifest_path = ICONS_DIR / 'manifest.json'
    if not manifest_path.is_file():
        raise ValueError(f'Missing vendored icon manifest at {manifest_path}')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    yield 'manifest.json', manifest_path.read_bytes()
    for sym_name in sorted(manifest.get('icons', {})):
        svg_path = ICONS_DIR / f'{sym_name}.svg'
        if svg_path.is_file():
            yield f'{sym_name}.svg', svg_path.read_bytes()
