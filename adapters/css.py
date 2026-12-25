import math

from design import BUTTONS, color


def _hex_to_rgba0(hex_color):
    """Return same-RGB zero-alpha rgba() so GTK4 radial-gradients never fade
    toward transparent black (rgba(0,0,0,0)), which produces dark edge halos.
    """
    h = hex_color.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f'rgba({r}, {g}, {b}, 0)'


def _radial_circle(fill, radius, center_x=None, center_y=None):
    """Anti-aliased fixed-diameter circle via CSS radial-gradient.

    Uses a symmetric 1.0 px linear AA ramp centered on `radius`
    (`[radius - 0.5, radius, radius + 0.5]`) fading to same-RGB alpha=0:
      - avoids the harsh 0.5 px step that causes flat-sided edges at scale 1
      - avoids non-premultiplied dark edge halos from CSS `transparent`
      - keeps visual diameter exact even when Chromium forces
        `kNavButtonIconSize = 16` on the child `image` node
    """
    inner = max(0.0, radius - 0.5)
    outer = radius + 0.5
    h = fill.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    mid = f'rgba({r}, {g}, {b}, 0.5)'
    fade = f'rgba({r}, {g}, {b}, 0)'
    pos = f' at {center_x:g}px {center_y:g}px' if center_x is not None and center_y is not None else ''
    return f'radial-gradient(circle{pos}, {fill} 0, {fill} {inner:.1f}px, {mid} {radius:.1f}px, {fade} {outer:.1f}px)'


def _chromium_metrics(c, header_pad_left=6):
    """Compute button margins and sub-pixel shift for Chromium's
    `ui/gtk/nav_button_provider_gtk.cc` pipeline:
      - browser windows (`kBrowser`): `headerbar.header-bar.titlebar` (`hpad_l = 6` in Adwaita)
      - app/Electron windows (`kDefault`, e.g. Slack): `headerbar.default-decoration.titlebar` (`hpad_l = 4` in Adwaita)
      - child container: `windowcontrols` (NO `.start`, NO `box.left`)
      - `kHeaderSpacing = 6` px (hardcoded in Chromium C++)
    """
    g, align = c['geometry'], c['alignment']
    w = g['hitbox_width']
    k_header_spacing = 6
    hitbox_left = align['first_button_center'] - w / 2.0
    close_margin_left = int(math.floor(hitbox_left)) - header_pad_left
    subpixel_x = hitbox_left - (header_pad_left + close_margin_left)
    inter_margin_left = (g['center_spacing'] - w) - k_header_spacing
    return close_margin_left, inter_margin_left, subpixel_x


def gtk(c, version):
    g, b = c['geometry'], c['behavior']
    w, h, d, s, t = (
        g['hitbox_width'],
        g['hitbox_height'],
        g['diameter'],
        g['symbol_size'],
        b['duration_ms'],
    )
    r = d / 2
    offset = g['group_offset']
    ink = c['colors']['symbol']
    normal = 'transparent' if b['symbols_on_hover'] else ink
    opacity = b['pressed_opacity']
    close_ml, inter_ml, subpixel_x = _chromium_metrics(c, header_pad_left=6)
    default_close_ml, default_inter_ml, default_subpixel_x = _chromium_metrics(c, header_pad_left=4)
    rules = []
    if version == 4:
        # Even integer background-size strictly smaller than button hitbox (20px)
        # keeps gradient origin integer-aligned and ensures Chromium's
        # BackgroundImageFillsButton() returns false (no forced background-size: contain).
        edge = r + 0.5
        bg_size = min(w, int(math.ceil(edge)) * 2 + 2)
        # Center strictly on integer pixel grid intersection (bg_size / 2 = 8.0)
        # rather than +0.5px pixel center (8.5). At 1x scale, pixel-center radial
        # gradients produce single-pixel cardinal tips (odd 13px cross/diamond);
        # grid-intersection centering yields balanced 2-pixel caps matching the
        # approved Firefox/GTK3 SVG circle (cx=10, cy=10, r=6.5 in 20x20).
        cx_shift = bg_size / 2.0
        cy_shift = bg_size / 2.0
        dcx_shift = bg_size / 2.0
        dcy_shift = bg_size / 2.0
        # Spacing and left-edge alignment match the canonical GNOME Settings reference.
        rules.append(f"""windowcontrols {{
    border-spacing: {g['gtk4_border_spacing']}px;
}}
windowcontrols.start {{
    margin-left: {offset}px;
}}""")
        for name in BUTTONS:
            btn = f'windowcontrols > button.{name}:not(.raised)'
            circle = _radial_circle(color(c, name), r)
            inactive_circle = _radial_circle(color(c, name, True), r)
            rules.append(f"""{btn} {{
    min-width: {w}px; min-height: {h}px;
    padding: 0; margin: 0; border: none; box-shadow: none;
    background-color: transparent;
    background-image: {circle};
    background-repeat: no-repeat;
    background-position: center;
    background-size: {bg_size}px {bg_size}px;
    transition: opacity {t}ms ease-out;
}}
{btn}:backdrop {{
    background-image: {inactive_circle};
    opacity: 1;
}}
{btn}:active {{
    opacity: {opacity};
}}
{btn} > image {{
    min-width: {s}px; min-height: {s}px; padding: 0;
    border-radius: 0; background: none; background-color: transparent;
    color: {normal};
    -gtk-icon-size: {s}px; -gtk-icon-shadow: none;
    transition: color {t}ms ease-out;
}}
{btn.replace('windowcontrols', 'windowcontrols:hover')} > image {{
    color: {ink};
}}
{btn}:backdrop:hover > image,
{btn.replace('windowcontrols', 'windowcontrols:hover')}:backdrop > image {{
    color: {ink};
}}""")
        # Exact Chromium GTK4 selectors (`nav_button_provider_gtk.cc`):
        # Chromium creates `windowcontrols` with NO `.start`/`.end` class, ignores
        # `border-spacing` (hardcoding kHeaderSpacing = 6), and reads `headerbar`
        # padding (`6` px for `header-bar`, `4` px for `default-decoration`) +
        # individual `button.titlebutton` margins. Scoping to `:not(.start):not(.end)`
        # leaves ordinary GTK4/Libadwaita apps untouched.
        for hdr_cls, c_ml, i_ml, cx_s, cy_s in (
            ('header-bar', close_ml, inter_ml, cx_shift, cy_shift),
            ('default-decoration', default_close_ml, default_inter_ml, dcx_shift, dcy_shift),
        ):
            # Measured live at 1x vs PyCharm (cy=19.00): Chromium GTK4 header-bar
            # with 8x8 grid-aligned circle sits at cy=17.00 (2px too high).
            top_shift = ' margin-top: 2px;' if hdr_cls == 'header-bar' else ''
            chrom_root = f'window.background.csd headerbar.{hdr_cls}.titlebar > windowcontrols:not(.start):not(.end)'
            for name in BUTTONS:
                ml = c_ml if name == 'close' else i_ml
                circle_c = _radial_circle(color(c, name), r, cx_s, cy_s)
                inactive_c = _radial_circle(color(c, name, True), r, cx_s, cy_s)
                btn = f'{chrom_root} > button.titlebutton.{name}:not(.raised)'
                rules.append(f"""{btn} {{
    margin-left: {ml}px;{top_shift}
    background-image: {circle_c};
    background-size: {bg_size}px {bg_size}px;
}}
{btn}:backdrop {{
    background-image: {inactive_c};
}}""")
        # Fallback for hosts (e.g. synthetic button contexts without a full
        # windowcontrols parent). Guarded with :not(.raised) so regular raised
        # headerbar buttons are untouched.
        for name in BUTTONS:
            circle = _radial_circle(color(c, name), r)
            inactive_circle = _radial_circle(color(c, name, True), r)
            btn = f'headerbar button.titlebutton.{name}:not(.raised)'
            rules.append(f"""{btn} {{
    min-width: {w}px; min-height: {h}px;
    padding: 0; margin: 0; border: none; box-shadow: none;
    background-color: transparent;
    background-image: {circle};
    background-repeat: no-repeat;
    background-position: center;
    background-size: {bg_size}px {bg_size}px;
}}
{btn}:backdrop {{
    background-image: {inactive_circle};
    opacity: 1;
}}
{btn}:active {{
    opacity: {opacity};
}}
{btn} > image {{
    min-width: {s}px; min-height: {s}px;
    background: none; color: {normal};
    -gtk-icon-size: {s}px; -gtk-icon-shadow: none;
}}
{btn}:hover > image {{
    color: {ink};
}}""")
    else:
        for name in BUTTONS:
            btn = 'button.titlebutton.' + name
            rules.append(f"""{btn} {{
    min-width: {w}px; min-height: {h}px; padding: 0; margin: 0;
    border: none; box-shadow: none; background-color: transparent;
    background-repeat: no-repeat; background-position: center;
    background-size: {w}px {h}px; color: transparent; -gtk-icon-shadow: none;
    transition: opacity {t}ms ease-out;
}}
{btn}:backdrop {{ opacity: 1; }}
{btn}:hover, {btn} > image {{ color: transparent; }}
button.titlebutton + {btn} {{ margin-left: {g['gtk3_adjacent']}px; }}
headerbar > box.left > {btn}:first-child {{ margin-left: {offset}px; }}""")
            for inactive in (False, True):
                base = btn + (':backdrop' if inactive else '')
                stem = 'assets/' + name + ('-inactive' if inactive else '')
                for state, suffix in [('', ''), (':hover', '-hover'), (':active', '-pressed')]:
                    selectors = [base + state]
                    if state == ':hover':
                        selectors += [f'headerbar > box.{side}:hover > {base}' for side in ('left', 'right')]
                    if state == ':active':
                        selectors += [f'headerbar > box.{side}:hover > {base}:active' for side in ('left', 'right')]
                    rules.append(',\n'.join(selectors) + ' { background-image: url("' + stem + suffix + '.svg"); }')
        # Exact Chromium/Electron GTK3 selectors:
        #   - Browser windows (`kBrowser`, e.g. Brave/Chrome): `headerbar.header-bar.titlebar` (`hpad_l = 6`)
        #   - App/Electron windows (`kDefault`, e.g. Slack): `headerbar.default-decoration.titlebar` (`hpad_l = 4`)
        # Both use `windowcontrols > button.titlebutton.<type>` (NOT `box.left`),
        # ignore adjacent-sibling selectors, and hardcode kHeaderSpacing = 6.
        for hdr_cls, c_ml, i_ml in (
            ('header-bar', close_ml, inter_ml),
            ('default-decoration', default_close_ml, default_inter_ml),
        ):
            # Measured live at 1x vs PyCharm (cy=19.00): Electron/Slack GTK3
            # default-decoration sits at cy=17.00 (2px too high; Adwaita stock
            # button min-height is 26px vs Ventura's 20px).
            mt = ' margin-top: 2px;' if hdr_cls == 'default-decoration' else ''
            chrom_gtk3 = f'window.background.csd headerbar.{hdr_cls}.titlebar > windowcontrols'
            rules.append(
                f'{chrom_gtk3} > button.titlebutton.close {{ margin-left: {c_ml}px;{mt} }}\n'
                f'{chrom_gtk3} > button.titlebutton.minimize {{ margin-left: {i_ml}px;{mt} }}\n'
                f'{chrom_gtk3} > button.titlebutton.maximize {{ margin-left: {i_ml}px;{mt} }}\n'
                f'{chrom_gtk3} > button.titlebutton.restore {{ margin-left: {i_ml}px;{mt} }}'
            )
    result = '\n\n'.join(rules) + '\n'
    if version == 3:
        # GTK3 keeps the maximize class when maximized.
        for rule in list(rules):
            if 'assets/maximize' in rule:
                selectors, body = rule.split(' {', 1)
                result += ',\n'.join('window.maximized ' + sel for sel in selectors.split(',\n'))
                result += ' {' + body.replace('assets/maximize', 'assets/restore') + '\n'
        # Outrank older unqualified titlebutton rules (including libdecor-gtk
        # and Adwaita/HdyHeaderBar defaults) without editing user CSS.
        result = '\n'.join(
            'window ' + line if line.startswith(('button.', 'headerbar ')) else line
            for line in result.split('\n')
        )
    return result


GECKO_DOCS = {
    'firefox': 'chrome://browser/content/browser.xhtml',
    'librewolf': 'chrome://browser/content/browser.xhtml',
    'waterfox': 'chrome://browser/content/browser.xhtml',
    'floorp': 'chrome://browser/content/browser.xhtml',
    'zen': 'chrome://browser/content/browser.xhtml',
    'thunderbird': 'chrome://messenger/content/messenger.xhtml',
}


def gecko(c, app='firefox'):
    if isinstance(app, bool):
        app = 'thunderbird' if app else 'firefox'
    mail = app == 'thunderbird'
    g, b, align = c['geometry'], c['behavior'], c['alignment']
    w, h = g['hitbox_width'], g['hitbox_height']
    gap = g['center_spacing'] - w
    offset = g['group_offset']
    # Measured live: Firefox 162 places .titlebar-buttonbox-container in flex flow
    # inside #nav-bar where `left:` is ignored and margin-inline-start: 0 yielded
    # centers [13, 38, 63] px. Shift .titlebar-buttonbox by +firefox_offset_x (7.5 px)
    # to reach the canonical centers [20.5, 45.5, 70.5] px.
    firefox_offset_x = align['firefox_offset_x']
    box_cls = '.titlebar-buttonbox' + ('.titlebar-color' if mail else '')
    root_doc = GECKO_DOCS.get(app, GECKO_DOCS['firefox'])
    # `:root:not([inFullscreen]) body .titlebar-buttonbox-container > .titlebar-buttonbox`
    # yields (0, 6, 1) on the button itself (strictly beating Firefox GNOME Theme's
    # (0, 4, 0) base and (0, 6, 0) `:not([disabled]):hover` / `:active` rules regardless
    # of import order) while leaving fullscreen visibility untouched and matching stock
    # Firefox without requiring `[customtitlebar]`.
    root_scope = ':root:not([inFullscreen]) body'
    container = f'{root_scope} .titlebar-buttonbox-container'
    box = f'{container} > {box_cls}'
    max_root = ':root[sizemode="maximized"]:not([inFullscreen]) body'
    max_box = f'{max_root} .titlebar-buttonbox-container > {box_cls}'

    rules = [
        f'@-moz-document url("{root_doc}") {{',
        f"""/* Ventura Tokyo Night — Gecko window controls ({app}) */
/* Scoped strictly to titlebar window control buttons to preserve unrelated theme styles. */
{container} {{
  display: flex !important;
  align-items: center !important;
  padding: 0 !important;
  margin: 0 !important;
}}
{box} {{
  display: flex !important;
  align-items: center !important;
  gap: {gap}px !important;
  margin-inline-start: {offset}px !important;
  padding: 0 !important;
}}""",
    ]
    if not mail:
        rules.append(f"""@media (-moz-gtk-csd-reversed-placement) {{
  {root_scope} #nav-bar .titlebar-buttonbox-container,
  {root_scope} #titlebar .titlebar-buttonbox-container {{
    padding: 0 !important;
    margin: 0 !important;
  }}
  {box} {{
    margin-inline-start: {firefox_offset_x}px !important;
  }}
}}""")

    for i, (name, cls) in enumerate(zip(BUTTONS, ('close', 'min', 'max', 'restore'))):
        btn = f'{box} > .titlebar-button.titlebar-{cls}'
        rules.append(f"""{btn} {{
  appearance: none !important;
  width: {w}px !important; min-width: {w}px !important; max-width: {w}px !important;
  height: {h}px !important; min-height: {h}px !important; max-height: {h}px !important;
  align-self: center !important;
  padding: 0 !important; margin: 0 !important; border: none !important;
  border-radius: 0 !important;
  box-shadow: none !important; order: {min(i, 2)} !important;
  --inactive-titlebar-opacity: 1 !important;
  transition: opacity {b['duration_ms']}ms ease-out !important;
}}
{btn} > .toolbarbutton-icon,
{btn} > .toolbarbutton-icon:-moz-window-inactive,
{btn}:-moz-window-inactive > .toolbarbutton-icon {{
  opacity: 0 !important;
  visibility: hidden !important;
  appearance: none !important;
  width: 0 !important; height: 0 !important;
  min-width: 0 !important; min-height: 0 !important;
  padding: 0 !important; margin: 0 !important;
}}""")
        for inactive in (False, True):
            inact = ':-moz-window-inactive' if inactive else ''
            stem = 'assets/' + name + ('-inactive' if inactive else '')
            base_sel = f'{btn}{inact}'
            group_hover_sel = base_sel.replace(f'{box_cls} >', f'{box_cls}:hover >')
            direct_hover_sel = f'{base_sel}:hover'
            group_active_sel = f'{group_hover_sel}:active'
            direct_active_sel = f'{base_sel}:active'

            normal_sels = [base_sel]
            hover_sels = [group_hover_sel, direct_hover_sel]
            active_sels = [group_active_sel, direct_active_sel]

            if name == 'restore' and not mail:
                max_base = f'{max_box} > .titlebar-button.titlebar-max{inact}'
                max_group_hover = max_base.replace(f'{box_cls} >', f'{box_cls}:hover >')
                normal_sels.append(max_base)
                hover_sels.extend([max_group_hover, f'{max_base}:hover'])
                active_sels.extend([f'{max_group_hover}:active', f'{max_base}:active'])

            # Full `background` shorthand prevents competing theme shorthands
            # (e.g. `background: var(--gnome-button-hover-background) !important`)
            # from overriding or painting behind the SVG asset.
            bg = lambda svg: f'background: transparent url("{svg}") center / {w}px {h}px no-repeat !important;'
            rules.append(',\n'.join(normal_sels) + ' { ' + bg(f'{stem}.svg') + ' }')
            rules.append(',\n'.join(hover_sels) + ' { ' + bg(f'{stem}-hover.svg') + ' }')
            rules.append(',\n'.join(active_sels) + ' { ' + bg(f'{stem}-pressed.svg') + ' }')
    return '\n'.join(rules) + '\n}\n'
