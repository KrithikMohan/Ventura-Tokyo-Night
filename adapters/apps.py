"""Application-owned settings and Obsidian snippet generation."""
import base64
import json
import re

from design import assets


def _svg_data_url(svg_bytes):
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg_bytes).decode()


def obsidian(c, left_placement=False):
    images = dict(assets(c, False))
    g, b = c['geometry'], c['behavior']
    w, h = g['hitbox_width'], g['hitbox_height']
    gap = g['center_spacing'] - w
    offset = g['group_offset']
    t = b['duration_ms']
    rules = [
        '/* Ventura Tokyo Night — Obsidian Linux window controls */',
        '/* Enable in Settings -> Appearance -> CSS snippets. */',
    ]
    parent = 'body.mod-linux .titlebar-button-container'
    rules.append(f'''{parent}:has(> .titlebar-button.mod-close) {{
  display: flex !important;
  align-items: center !important;
  gap: {gap}px !important;
  padding: 0 {offset}px !important;
}}''')
    if left_placement:
        rules.append(f'''body.mod-linux .titlebar-button-container.mod-right:has(> .titlebar-button.mod-close) {{
  left: 0 !important;
  right: auto !important;
  flex-direction: row-reverse !important;
  padding-inline-start: {offset}px !important;
}}''')
    for order, role in enumerate(('close', 'minimize', 'maximize')):
        btn = '.titlebar-button.mod-' + role
        selector = f'{parent} > {btn}'
        extra_order = f'\n  order: {order} !important;' if left_placement else ''
        rules.append(f'''{selector} {{
  box-sizing: border-box !important;
  width: {w}px !important; min-width: {w}px !important; max-width: {w}px !important;
  height: {h}px !important; min-height: {h}px !important; max-height: {h}px !important;
  align-self: center !important;
  margin: 0 !important; padding: 0 !important; border: none !important;
  border-radius: 0 !important; box-shadow: none !important;
  -webkit-app-region: no-drag !important;
  transition: opacity {t}ms ease-out !important;{extra_order}
}}
{selector} svg {{
  opacity: 0 !important;
  pointer-events: none !important;
}}''')
        for inactive in (False, True):
            focus_prefix = 'body.mod-linux:not(.is-focused) .titlebar-button-container' if inactive else parent
            stem = role + ('-inactive' if inactive else '')
            for state, suffix in [('', ''), (':hover', '-hover'), (':hover', '-pressed')]:
                url = _svg_data_url(images[f'assets/{stem}{suffix}.svg'])
                active = ':active' if suffix == '-pressed' else ''
                rules.append(
                    f'{focus_prefix}{state} > {btn}{active} {{ '
                    f'background: transparent url("{url}") center / {w}px {h}px no-repeat !important; }}'
                )
        if role == 'maximize':
            # Distinct restore glyph when Obsidian window is maximized.
            for inactive in (False, True):
                focus_prefix = 'body.mod-linux.is-maximized:not(.is-focused) .titlebar-button-container' if inactive else 'body.mod-linux.is-maximized .titlebar-button-container'
                stem = 'restore' + ('-inactive' if inactive else '')
                for state, suffix in [('', ''), (':hover', '-hover'), (':hover', '-pressed')]:
                    url = _svg_data_url(images[f'assets/{stem}{suffix}.svg'])
                    active = ':active' if suffix == '-pressed' else ''
                    sel = f'{focus_prefix}{state} > .titlebar-button.mod-maximize{active}'
                    sel_restore = f'{focus_prefix}{state} > .titlebar-button.mod-restore{active}'
                    rules.append(
                        f'{sel},\n{sel_restore} {{ '
                        f'background: transparent url("{url}") center / {w}px {h}px no-repeat !important; }}'
                    )
    return ('\n'.join(rules) + '\n').encode()


# Preserve comments, whitespace, trailing commas and unrelated values byte for byte.
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\r\n]*|/\*.*?\*/|\s+|.', re.S)


def vscode(old, fragment):
    key, value = next(iter(json.loads(fragment).items()))
    if (key, value) != ('window.titleBarStyle', 'native'):
        raise ValueError('Unexpected editor setting')
    text = old.decode('utf-8')
    tokens = [
        t for t in TOKEN.finditer(text)
        if not t[0].isspace() and not t[0].startswith(('//', '/*', '\ufeff'))
    ]
    cleaned = ''.join(
        t[0] if not t[0].startswith(('//', '/*', '\ufeff')) else ' '
        for t in TOKEN.finditer(text)
    )
    # Strip trailing commas outside strings only for the validation pass.
    matches = list(TOKEN.finditer(cleaned))
    pieces = []
    for t in matches:
        if t[0] == ',' and cleaned[t.end():].lstrip().startswith(('}', ']')):
            continue
        pieces.append(t[0])
    if not isinstance(json.loads(''.join(pieces)), dict):
        raise ValueError('Expected a settings object')
    depth = 0
    found = []
    for i, t in enumerate(tokens):
        if t[0] in ('{', '['):
            depth += 1
        elif t[0] in ('}', ']'):
            depth -= 1
        elif depth == 1 and t[0] == ':' and json.loads(tokens[i - 1][0]) == key:
            found.append(tokens[i + 1])
    if len(found) > 1:
        raise ValueError('Duplicate titleBarStyle setting')
    if found:
        token = found[0]
        if not token[0].startswith('"'):
            raise ValueError('Expected titleBarStyle string')
        return (text[:token.start()] + json.dumps(value) + text[token.end():]).encode()
    pos = tokens[0].end()
    comma = ',' if len(tokens) > 2 else ''
    return (text[:pos] + f'\n    "{key}": "{value}"' + comma + text[pos:]).encode()
