// Minimal event-driven semantic accent tagger for Ventura Quick Settings.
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
