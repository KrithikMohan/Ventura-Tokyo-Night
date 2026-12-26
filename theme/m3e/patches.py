"""Subsystem-organized upstream compatibility patches for pinned M3E sources.

Uses focused, precondition-checked transformation functions rather than
external patch(1) diffs so builds stay pure-Python, cross-platform, and fail
with clear diagnostics if an upstream revision drifts.
"""
import re


def _apply_exact_replacements(target, label, src_text, replacements):
    txt = src_text
    for old, new in replacements:
        if old not in txt:
            raise RuntimeError(f'Target {target}: expected snippet not found in {label}: {old[:60]!r}')
        txt = txt.replace(old, new, 1)
    return txt


# ── m3e-extensions CSS subsystem ──────────────────────────────────────────────

def patch_m3e_extensions_css_raw(raw_css):
    """Strip upstream global no-bold rule before template rendering."""
    return re.sub(r'\*\s*\{\s*font-weight:\s*normal\s*!important;\s*\}', '/* no-bold rule excluded */', raw_css)


def patch_m3e_extensions_dock_gap(rendered_css, bottom_gap_px=6):
    """Tighten upstream bottom-dock floating gap from 16px to `bottom_gap_px`."""
    pad_bottom = bottom_gap_px + 4
    return rendered_css.replace(
        'margin: 0 0 16px 0 !important;',
        f'margin: 0 0 {bottom_gap_px}px 0 !important;',
    ).replace(
        'padding: 4px 0 20px 0 !important;',
        f'padding: 4px 0 {pad_bottom}px 0 !important;',
    ).replace(
        'margin: 0 4px 16px 4px !important;',
        f'margin: 0 4px {bottom_gap_px}px 4px !important;',
    )


# ── m3e-motion subsystem ──────────────────────────────────────────────────────

def patch_m3e_motion_menus(src_text):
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


def patch_m3e_motion_extension_js(src_text):
    """Keep UI components only (exclude window/workspace/overview and Menus), strip unused imports, and register SemanticAccents."""
    new_txt = src_text
    for unused_import in (
        "import * as Gestures from './motion/gestures.js';\n",
        "import * as Windows from './motion/windows.js';\n",
        "import * as Workspaces from './motion/workspaces.js';\n",
        "import * as Overview from './motion/overview.js';\n",
        "import * as Surfaces from './motion/surfaces.js';\n",
        "import * as System from './motion/system.js';\n",
        "import * as Menus from './components/menus.js';\n",
        "import * as View from './components/view.js';\n",
    ):
        if unused_import not in new_txt:
            raise RuntimeError(f'Target m3e-motion: expected import not found in extension.js: {unused_import.strip()!r}')
        new_txt = new_txt.replace(unused_import, '', 1)
    new_txt = new_txt.replace(
        "import * as Search from './components/search.js';",
        "import * as Search from './components/search.js';\nimport * as SemanticAccents from './components/semantic-accents.js';",
    )
    new_txt = new_txt.replace(
        'const MODULES = [\n    Gestures, Windows, Workspaces, Overview, Surfaces, System, Notifications,\n    Switch, Slider, Menus, Tiles, View, Search,\n];',
        'const MODULES = [\n    Notifications, Switch, Slider, Tiles, Search, SemanticAccents,\n];',
    )
    if 'SemanticAccents' not in new_txt or 'Windows, Workspaces' in new_txt:
        raise RuntimeError('Target m3e-motion: expected imports/MODULES block not found in extension.js')
    return new_txt


def patch_m3e_motion_slider_js(src_text, handle_height_px=36):
    """Adjust upstream slider handle height for the compact desktop segmented track."""
    return _apply_exact_replacements(
        'm3e-motion',
        'components/slider.js',
        src_text,
        [('const HANDLE_HEIGHT = 40;', f'const HANDLE_HEIGHT = {int(handle_height_px)};')],
    )


# ── m3e-status-bar subsystem ──────────────────────────────────────────────────

def patch_status_bar_extension_js(src_text):
    """Exclude upstream Volume module and its import so the native speaker icon stays visible."""
    return _apply_exact_replacements(
        'm3e-status-bar',
        'extension.js',
        src_text,
        [
            ("import * as Volume from './volume.js';\n", ''),
            ('const MODULES = [InkWidth, Volume, Battery];', 'const MODULES = [InkWidth, Battery];'),
        ],
    )


def patch_status_bar_battery(src_text):
    """Adapt upstream status-bar/battery.js with Ventura proportions, solid
    graphite track, unified filled/unfilled text contrast, white charging bolt,
    safe non-finite percentage clamping, repaint on style-changed, and explicit
    actor-destroy lifecycle tracking across top-bar and Quick Settings widgets.
    """
    replacements = [
        (
            "        this.connect('style-changed', () => this.queue_relayout());",
            "        this.connect('style-changed', () => { this.queue_relayout(); this.queue_repaint(); });",
        ),
        (
            'const WIDTH = 1.84;                     // pill width',
            'const WIDTH = 2.4;                      // ~36px @ 15px (top bar), ~50px @ 21px (Quick Settings)',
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
            '    refresh(percentage, plugged) {\n        this._percentage = Math.round(Math.max(0, Math.min(100, percentage)));\n        if (plugged !== this._plugged) {\n            this._plugged = plugged;\n            this.queue_relayout();\n        }\n        this.queue_repaint();\n    }',
            '    refresh(percentage, plugged) {\n        const num = Number(percentage);\n        const nextPct = Number.isFinite(num) ? Math.round(Math.max(0, Math.min(100, num))) : null;\n        const nextPlugged = Boolean(plugged);\n        let changed = false;\n        if (nextPct !== this._percentage) {\n            this._percentage = nextPct;\n            changed = true;\n        }\n        if (nextPlugged !== this._plugged) {\n            this._plugged = nextPlugged;\n            this.queue_relayout();\n            changed = true;\n        }\n        if (changed)\n            this.queue_repaint();\n    }',
        ),
        (
            "        const fill = this._plugged ? this._color('-status-bar-charging')\n            : low ? this._color('-status-bar-low') : text;",
            "        const fill = this._plugged ? this._color('-status-bar-charging')\n            : low ? this._color('-status-bar-low') : this._color('-status-bar-normal');\n        const track = this._color('-status-bar-track');\n        const filledText = this._color('-status-bar-charging-text');\n        const boltColor = this._color('-status-bar-bolt');",
        ),
        (
            '        const low = this._percentage <= 20 && !this._plugged;',
            '        const available = this._percentage !== null;\n        const low = available && this._percentage <= 20 && !this._plugged;',
        ),
        (
            '        const chargedWidth = w * this._percentage / 100;',
            '        const chargedWidth = available ? w * this._percentage / 100 : 0;',
        ),
        (
            '        layout.set_text(this._format.format(this._percentage), -1);',
            "        layout.set_text(available ? this._format.format(this._percentage) : '--', -1);",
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
    if (!state || !state.powerToggleAlive || !state.powerToggle)
        return;
    const {system, battery, qsBattery, client, powerToggle} = state;
    const present = powerToggle.visible;
    const proxy = powerToggle._proxy;
    if (present) {
        const pct = proxy ? proxy.Percentage : undefined;
        const plugged = Boolean(client && !client.on_battery);
        if (state.batteryAlive)
            battery.refresh(pct, plugged);
        if (state.qsBatteryAlive)
            qsBattery.refresh(pct, plugged);
    }
    if (state.batteryAlive)
        battery.visible = present;
    if (state.qsBatteryAlive)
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
    const {powerToggle} = system._systemItem;
    if (!powerToggle)
        return;
    const battery = new Battery('status-bar-battery');
    const qsBattery = new Battery('qs-status-bar-battery');
    const origChild = powerToggle.get_child();
    state = {
        system,
        powerToggle,
        battery,
        qsBattery,
        origChild,
        client,
        powerToggleAlive: true,
        batteryAlive: true,
        qsBatteryAlive: true,
        ids: [],
    };
    const track = (obj, sig, fn, aliveKey = null) => {
        if (obj)
            state.ids.push([obj, obj.connect(sig, fn), aliveKey]);
    };
    track(powerToggle, 'destroy', () => {
        if (!state)
            return;
        state.powerToggleAlive = false;
        state.origChild = null;
    }, 'powerToggleAlive');
    track(battery, 'destroy', () => {
        if (state)
            state.batteryAlive = false;
    }, 'batteryAlive');
    track(qsBattery, 'destroy', () => {
        if (state)
            state.qsBatteryAlive = false;
    }, 'qsBatteryAlive');
    powerToggle.add_style_class_name('ventura-qs-battery-btn');
    powerToggle.set_child(qsBattery);
    track(client, 'notify::on-battery', apply);
    track(powerToggle._proxy, 'g-properties-changed', apply);
    track(powerToggle, 'notify::visible', apply, 'powerToggleAlive');
    track(system._indicator, 'notify::visible', apply);
    track(system._percentageLabel, 'notify::visible', apply);
    track(battery, 'notify::visible', () => system._syncIndicatorsVisible(), 'batteryAlive');
    system.add_child(battery);
    apply();
}""",
        ),
        (
            """    const {system, battery} = state;
    for (const [object, id] of state.ids)
        object.disconnect(id);
    battery.destroy();
    system._indicator.show();
    system._sync();                      // restores the percentage label according to the GNOME setting
    system._syncIndicatorsVisible();
    state = null;""",
            """    const cur = state;
    state = null;
    for (const [object, id, aliveKey] of cur.ids) {
        if (aliveKey && !cur[aliveKey])
            continue;
        object.disconnect(id);
    }
    cur.ids = [];
    if (cur.powerToggleAlive && cur.powerToggle && cur.origChild) {
        cur.powerToggle.remove_style_class_name('ventura-qs-battery-btn');
        cur.powerToggle.set_child(cur.origChild);
    }
    if (cur.qsBatteryAlive && cur.qsBattery)
        cur.qsBattery.destroy();
    if (cur.batteryAlive && cur.battery)
        cur.battery.destroy();
    cur.origChild = null;
    cur.powerToggle = null;
    cur.qsBattery = null;
    cur.battery = null;
    cur.client = null;
    cur.system._indicator.show();
    cur.system._sync();                  // restores the percentage label according to the GNOME setting
    cur.system._syncIndicatorsVisible();""",
        ),
    ]
    return _apply_exact_replacements('m3e-status-bar', 'battery.js', src_text, replacements)
