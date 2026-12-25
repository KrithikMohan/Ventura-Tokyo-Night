"""Simulated CSS specificity/cascade tests for Firefox + Firefox GNOME Theme,
plus isolated upgrade/import-order/restore regression tests.

NOTE: This is a pure-Python CSS cascade simulation using the actual conflicting
selectors reported from Firefox GNOME Theme. It verifies specificity, shorthand
overrides, fullscreen scoping, and child-icon suppression in isolation; it does
not replace live visual verification inside Firefox Gecko.
"""
import re
import unittest
from unittest.mock import patch

import deployment
import main
import test_project
from adapters import render
from design import config

# Exact conflicting selectors reported from Firefox GNOME Theme theme/parts/csd.css and icons.css.
GNOME_THEME_CSS = """
:root[customtitlebar]:not([inFullscreen]) .titlebar-button {
    background: var(--gnome-button-background) !important;
    border-radius: 100% !important;
    height: 24px !important;
    width: 24px !important;
}
:root[customtitlebar]:not([inFullscreen]) .titlebar-button:not([disabled]):hover {
    background: var(--gnome-button-hover-background) !important;
}
:root[customtitlebar]:not([inFullscreen]) .titlebar-button:not([disabled]):active {
    background: var(--gnome-button-active-background) !important;
}
:root[customtitlebar] .titlebar-buttonbox .titlebar-button .toolbarbutton-icon:-moz-window-inactive {
    opacity: 0.5 !important;
}
:root[inFullscreen] .titlebar-buttonbox .titlebar-button.titlebar-close {
    display: none !important;
}
"""

_PSEUDO_RE = re.compile(r':not\(([^()]*)\)|:is\(([^()]*)\)|::?[a-zA-Z-]+|\[[^\]]+\]|\.[a-zA-Z0-9_-]+|#[a-zA-Z0-9_-]+|[a-zA-Z][a-zA-Z0-9_-]*')
_BG_SUBPROPS = ('background-color', 'background-image', 'background-position', 'background-size', 'background-repeat')


def _strip_comments(css):
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def _unwrap_doc_and_media(css, doc_url=None, reversed_placement=True):
    """Flatten @-moz-document and @media blocks matching the simulated environment."""
    out = []
    i = 0
    n = len(css)
    while i < n:
        if css[i] == '@' and (css[i:].startswith('@-moz-document') or css[i:].startswith('@media')):
            brace = css.find('{', i)
            header = css[i:brace].strip()
            depth = 1
            j = brace + 1
            while j < n and depth > 0:
                if css[j] == '{':
                    depth += 1
                elif css[j] == '}':
                    depth -= 1
                j += 1
            inner = css[brace + 1:j - 1]
            if header.startswith('@-moz-document'):
                m = re.search(r'url\("([^"]+)"\)', header)
                if not m or (doc_url and m.group(1) == doc_url):
                    out.append(_unwrap_doc_and_media(inner, doc_url, reversed_placement))
            elif header.startswith('@media'):
                if 'reversed-placement' in header and not reversed_placement:
                    pass
                else:
                    out.append(_unwrap_doc_and_media(inner, doc_url, reversed_placement))
            i = j
        else:
            out.append(css[i])
            i += 1
    return ''.join(out)


def _parse_rules(css, doc_url='chrome://browser/content/browser.xhtml', order_offset=0):
    flat = _unwrap_doc_and_media(_strip_comments(css), doc_url=doc_url)
    rules = []
    order = order_offset
    for m in re.finditer(r'([^{}]+)\{([^{}]+)\}', flat):
        sel_list = [s.strip() for s in m.group(1).split(',') if s.strip()]
        decls = []
        for item in m.group(2).split(';'):
            item = item.strip()
            if not item or ':' not in item:
                continue
            prop, val = item.split(':', 1)
            prop, val = prop.strip().lower(), val.strip()
            important = False
            if val.endswith('!important'):
                important = True
                val = val[:-10].strip()
            decls.append((prop, val, important))
        for sel in sel_list:
            rules.append((sel, _specificity(sel), order, decls))
            order += 1
    return rules


def _specificity(sel):
    ids = classes = types = 0
    for m in _PSEUDO_RE.finditer(sel):
        tok = m.group(0)
        if m.group(1) is not None:
            a, b, c = _specificity(m.group(1))
            ids += a; classes += b; types += c
        elif m.group(2) is not None:
            best = max((_specificity(p.strip()) for p in m.group(2).split(',')), default=(0, 0, 0))
            ids += best[0]; classes += best[1]; types += best[2]
        elif tok.startswith('#'):
            ids += 1
        elif tok.startswith(('.', '[', ':')):
            classes += 1
        else:
            types += 1
    return (ids, classes, types)


def _match_simple(node, simple):
    for m in _PSEUDO_RE.finditer(simple):
        tok = m.group(0)
        if m.group(1) is not None:
            if _match_simple(node, m.group(1)):
                return False
        elif m.group(2) is not None:
            if not any(_match_simple(node, p.strip()) for p in m.group(2).split(',')):
                return False
        elif tok.startswith('.'):
            if tok[1:] not in node['classes']:
                return False
        elif tok.startswith('#'):
            if node.get('id') != tok[1:]:
                return False
        elif tok.startswith('['):
            inner = tok[1:-1]
            if '=' in inner:
                k, v = inner.split('=', 1)
                if node['attrs'].get(k.strip()) != v.strip().strip('"\''):
                    return False
            else:
                if inner.strip() not in node['attrs']:
                    return False
        elif tok.startswith(':'):
            if tok not in node['pseudos']:
                return False
        else:
            if node['tag'] != tok:
                return False
    return True


def _matches_selector(chain, sel):
    """Match selector against ancestor-to-target node chain."""
    tokens = re.findall(r'>|[^\s>]+', sel.strip())
    # Split into [(simple, combinator_before)] from right to left.
    parts = []
    comb = None
    for tok in reversed(tokens):
        if tok == '>':
            comb = '>'
        else:
            parts.append((tok, comb))
            comb = ' '
    if not parts or not _match_simple(chain[-1], parts[0][0]):
        return False
    idx = len(chain) - 1
    for simple, rel in parts[1:]:
        if rel == '>':
            idx -= 1
            if idx < 0 or not _match_simple(chain[idx], simple):
                return False
        else:
            found = False
            while idx > 0:
                idx -= 1
                if _match_simple(chain[idx], simple):
                    found = True
                    break
            if not found:
                return False
    return True


def _resolve(rules, chain):
    """Resolve winning CSS declarations including shorthand `background` resets."""
    winners = {}  # prop -> ((important, spec, order), val)
    for sel, spec, order, decls in rules:
        if not _matches_selector(chain, sel):
            continue
        for prop, val, important in decls:
            rank = (1 if important else 0, spec, order)
            if prop == 'background':
                # Expand shorthand reset semantics just like Gecko.
                url_m = re.search(r'url\("([^"]+)"\)', val)
                expanded = {
                    'background': val,
                    'background-image': f'url("{url_m.group(1)}")' if url_m else 'none',
                    'background-color': 'transparent' if 'transparent' in val else val,
                }
                for k, v in expanded.items():
                    if k not in winners or rank >= winners[k][0]:
                        winners[k] = (rank, v)
            else:
                if prop not in winners or rank >= winners[prop][0]:
                    winners[prop] = (rank, val)
    return {k: v for k, (_, v) in winners.items()}


def _make_chain(
    btn_cls='titlebar-close',
    *,
    customtitlebar=True,
    fullscreen=False,
    maximized=False,
    box_hover=False,
    btn_hover=False,
    btn_active=False,
    inactive=False,
    disabled=False,
    mail=False,
    target_icon=False,
):
    root_attrs = {}
    if customtitlebar:
        root_attrs['customtitlebar'] = ''
    if fullscreen:
        root_attrs['inFullscreen'] = ''
    if maximized:
        root_attrs['sizemode'] = 'maximized'
    root_pseudos = {':root'}
    if inactive:
        root_pseudos.add(':-moz-window-inactive')

    box_classes = {'titlebar-buttonbox'}
    if mail:
        box_classes.add('titlebar-color')
    box_pseudos = {':hover'} if box_hover else set()

    btn_classes = {'titlebar-button', btn_cls}
    btn_attrs = {'disabled': 'true'} if disabled else {}
    btn_pseudos = set()
    if btn_hover:
        btn_pseudos.add(':hover')
    if btn_active:
        btn_pseudos.add(':active')
    if inactive:
        btn_pseudos.add(':-moz-window-inactive')

    chain = [
        {'tag': 'html', 'classes': set(), 'attrs': root_attrs, 'pseudos': root_pseudos},
        {'tag': 'body', 'classes': set(), 'attrs': {}, 'pseudos': set()},
        {'tag': 'div', 'id': 'nav-bar', 'classes': set(), 'attrs': {}, 'pseudos': set()},
        {'tag': 'hbox', 'classes': {'titlebar-buttonbox-container'}, 'attrs': {}, 'pseudos': set()},
        {'tag': 'hbox', 'classes': box_classes, 'attrs': {}, 'pseudos': box_pseudos},
        {'tag': 'toolbarbutton', 'classes': btn_classes, 'attrs': btn_attrs, 'pseudos': btn_pseudos},
    ]
    if target_icon:
        icon_pseudos = {':-moz-window-inactive'} if inactive else set()
        chain.append({'tag': 'image', 'classes': {'toolbarbutton-icon'}, 'attrs': {}, 'pseudos': icon_pseudos})
    return chain


class GeckoCascade(unittest.TestCase):
    setUp = test_project.Offline.setUp
    cli = test_project.Offline.cli

    def _combined_rules(self, ventura_after=True, app='firefox'):
        doc = 'chrome://messenger/content/messenger.xhtml' if app == 'thunderbird' else 'chrome://browser/content/browser.xhtml'
        ventura_css = dict(render(config(), app))['buttons.css'].decode()
        if ventura_after:
            return _parse_rules(GNOME_THEME_CSS, doc, 0) + _parse_rules(ventura_css, doc, 1000)
        return _parse_rules(ventura_css, doc, 0) + _parse_rules(GNOME_THEME_CSS, doc, 1000)

    def test_cascade_beats_gnome_theme_in_both_import_orders(self):
        for ventura_after in (True, False):
            rules = self._combined_rules(ventura_after=ventura_after)
            # 1. Focused normal state for all three buttons
            for cls, svg in (
                ('titlebar-close', 'assets/close.svg'),
                ('titlebar-min', 'assets/minimize.svg'),
                ('titlebar-max', 'assets/maximize.svg'),
            ):
                res = _resolve(rules, _make_chain(cls))
                self.assertEqual(res['width'], '20px', (ventura_after, cls))
                self.assertEqual(res['height'], '20px', (ventura_after, cls))
                self.assertEqual(res['border-radius'], '0', (ventura_after, cls))
                self.assertEqual(res['background-image'], f'url("{svg}")', (ventura_after, cls, res))

            # 2. Group hover: BOTH unhovered sibling AND directly hovered button show Ventura hover SVG
            for cls, svg in (
                ('titlebar-close', 'assets/close-hover.svg'),
                ('titlebar-min', 'assets/minimize-hover.svg'),
                ('titlebar-max', 'assets/maximize-hover.svg'),
            ):
                sibling = _resolve(rules, _make_chain(cls, box_hover=True, btn_hover=False))
                direct = _resolve(rules, _make_chain(cls, box_hover=True, btn_hover=True))
                solo = _resolve(rules, _make_chain(cls, box_hover=False, btn_hover=True))
                for state_name, res in (('sibling', sibling), ('direct', direct), ('solo', solo)):
                    self.assertEqual(res['background-image'], f'url("{svg}")', (ventura_after, cls, state_name, res))
                    self.assertNotIn('--gnome-button', res.get('background', ''), (ventura_after, cls, state_name))

            # 3. Pressed state (active inside hovered group and direct)
            pressed = _resolve(rules, _make_chain('titlebar-close', box_hover=True, btn_hover=True, btn_active=True))
            self.assertEqual(pressed['background-image'], 'url("assets/close-pressed.svg")', (ventura_after, pressed))

            # 4. Inactive normal, hover, pressed
            inact = _resolve(rules, _make_chain('titlebar-close', inactive=True))
            inact_h = _resolve(rules, _make_chain('titlebar-min', inactive=True, box_hover=True, btn_hover=True))
            inact_p = _resolve(rules, _make_chain('titlebar-max', inactive=True, box_hover=True, btn_hover=True, btn_active=True))
            self.assertEqual(inact['background-image'], 'url("assets/close-inactive.svg")')
            self.assertEqual(inact_h['background-image'], 'url("assets/minimize-inactive-hover.svg")')
            self.assertEqual(inact_p['background-image'], 'url("assets/maximize-inactive-pressed.svg")')

            # 5. Maximized restore icon on titlebar-max
            max_n = _resolve(rules, _make_chain('titlebar-max', maximized=True))
            max_h = _resolve(rules, _make_chain('titlebar-max', maximized=True, box_hover=True, btn_hover=True))
            max_i = _resolve(rules, _make_chain('titlebar-max', maximized=True, inactive=True))
            self.assertEqual(max_n['background-image'], 'url("assets/restore.svg")')
            self.assertEqual(max_h['background-image'], 'url("assets/restore-hover.svg")')
            self.assertEqual(max_i['background-image'], 'url("assets/restore-inactive.svg")')

            # 6. Child icon suppression including GNOME Theme inactive opacity: 0.5 !important
            icon_active = _resolve(rules, _make_chain('titlebar-close', target_icon=True))
            icon_inact = _resolve(rules, _make_chain('titlebar-close', inactive=True, target_icon=True))
            self.assertEqual(icon_active['opacity'], '0')
            self.assertEqual(icon_inact['opacity'], '0')
            self.assertEqual(icon_inact['visibility'], 'hidden')

            # 7. Fullscreen visibility owned by GNOME Theme is preserved untouched
            fs = _resolve(rules, _make_chain('titlebar-close', fullscreen=True))
            self.assertEqual(fs['display'], 'none')
            self.assertNotIn('background-image', fs)

            # 8. Stock Firefox (without [customtitlebar]) still matches
            stock = _resolve(rules, _make_chain('titlebar-close', customtitlebar=False))
            self.assertEqual(stock['background-image'], 'url("assets/close.svg")')
            self.assertEqual(stock['width'], '20px')

            # 9. Horizontal alignment offset (live baseline [13, 38, 63] + 7.5 px = [20.5, 45.5, 70.5])
            box_chain = _make_chain('titlebar-close')[:-1]
            box_res = _resolve(rules, box_chain)
            expected_offset = config()['alignment']['firefox_offset_x']
            self.assertEqual(box_res['margin-inline-start'], f'{expected_offset}px')
            # Simulated absolute centers using live baseline (3 px intrinsic inset + 10 px half-hitbox = 13 px)
            sim_centers = [13.0 + expected_offset + i * config()['geometry']['center_spacing'] for i in range(3)]
            self.assertEqual(sim_centers, [20.5, 45.5, 70.5])

    def test_thunderbird_cascade(self):
        rules = self._combined_rules(ventura_after=True, app='thunderbird')
        res = _resolve(rules, _make_chain('titlebar-close', mail=True, box_hover=True, btn_hover=True))
        self.assertEqual(res['background-image'], 'url("assets/close-hover.svg")')
        icon = _resolve(rules, _make_chain('titlebar-close', mail=True, inactive=True, target_icon=True))
        self.assertEqual(icon['opacity'], '0')

    def test_import_placement_after_existing_imports(self):
        old = (
            b'@charset "UTF-8";\n'
            b'/* header comment */\n'
            b'@import "firefox-gnome-theme/userChrome.css";\n'
            b'@namespace url("http://www.mozilla.org/keymaster/gatekeeper/there.is.only.xul");\n'
            b'/* user rule */\n'
        )
        merged = deployment.merge(old)
        gnome_pos = merged.index(b'@import "firefox-gnome-theme/userChrome.css";')
        ventura_pos = merged.index(deployment.IMPORT)
        ns_pos = merged.index(b'@namespace')
        self.assertLess(gnome_pos, ventura_pos)
        self.assertLess(ventura_pos, ns_pos)
        # Idempotent
        self.assertEqual(deployment.merge(merged), merged)

    def test_independent_firefox_update_with_manual_import_reorder(self):
        prof = self.root / 'ff-profile'
        chrome = prof / 'chrome'
        chrome.mkdir(parents=True)
        uc = chrome / 'userChrome.css'
        orig_userchrome = b'@import "firefox-gnome-theme/userChrome.css";\n/* unrelated user tweak */\n'
        uc.write_bytes(orig_userchrome)

        # Simulate initial install from the previous version (prepended import stored in journal)
        self.cli('generate', '--target', 'firefox')
        self.cli('apply', '--target', 'firefox', '--profile', str(prof))
        self.assertEqual(len(deployment.journals()), 1)

        # Rewrite the simulated journal's `new` entry to reflect the old prepended layout
        import json
        jpath = deployment.journals()[0]
        rows = json.loads(jpath.read_text())
        for row in rows:
            if row[1] == str(uc):
                row[3] = deployment.encode(deployment.IMPORT + orig_userchrome)
        jpath.write_text(json.dumps(rows))

        # Simulate user manually moving managed import below firefox-gnome-theme import
        reordered = (
            b'@import "firefox-gnome-theme/userChrome.css";\n'
            + deployment.IMPORT
            + b'/* unrelated user tweak */\n'
        )
        uc.write_bytes(reordered)

        # Regenerate with a simulated updated buttons.css (without touching GTK/Qt6)
        c = config()
        c['geometry']['group_offset'] = 6
        with patch.object(main, 'config', return_value=c):
            self.cli('generate', '--target', 'firefox')
            dry = self.cli('apply', '--target', 'firefox', '--profile', str(prof), '--dry-run')
            self.assertIn('1 replace', dry)
            self.assertNotIn('userChrome.css', dry)
            self.cli('apply', '--target', 'firefox', '--profile', str(prof))

        # No duplicate managed imports; unrelated comment preserved; both pending journals intact
        self.assertEqual(uc.read_bytes().count(deployment.MARK), 1)
        self.assertEqual(uc.read_bytes(), reordered)
        self.assertEqual(len(deployment.journals()), 2)

        # Restore #1 reverts updated buttons.css; Restore #2 reverts original userChrome.css cleanly!
        self.cli('restore')
        self.assertEqual(len(deployment.journals()), 1)
        self.cli('restore')
        self.assertEqual(len(deployment.journals()), 0)
        self.assertEqual(uc.read_bytes(), orig_userchrome)

    def test_restore_still_rejects_real_user_edits(self):
        prof = self.root / 'ff-profile'
        chrome = prof / 'chrome'
        chrome.mkdir(parents=True)
        uc = chrome / 'userChrome.css'
        uc.write_bytes(b'@import "firefox-gnome-theme/userChrome.css";\n')
        self.cli('generate', '--target', 'firefox')
        self.cli('apply', '--target', 'firefox', '--profile', str(prof))
        # Genuine unrelated edit must still be refused by restore()
        uc.write_bytes(uc.read_bytes() + b'/* added real rule */\n')
        with self.assertRaises(ValueError):
            self.cli('restore')
