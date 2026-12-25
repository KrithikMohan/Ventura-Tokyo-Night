import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

/**
 * Minimal companion loader for Ventura Tokyo Night GNOME Shell styling.
 *
 * - Loads/unloads build-time-generated `gnome-shell.css` via `St.Theme`
 *   without disturbing any pre-existing custom stylesheets.
 * - Replaces matching top-bar system status `St.Icon` actors strictly inside
 *   GNOME Shell using `Gio.FileIcon` pointing to `~/.local/share/ventura-tokyo-night/shell-icons/`.
 *   Never modifies `org.gnome.desktop.interface icon-theme`, application icons,
 *   or unrelated symbolic icons.
 * - Zero runtime theme translation, zero polling, zero timers.
 * - Completely restores original stylesheet and every tracked icon on disable().
 */
export default class VenturaTokyoNightShellExtension extends Extension {
    _enabled = false;
    _stylesheetFile = null;
    _stylesheetLoadedByUs = false;
    _theme = null;
    _iconFiles = new Map();
    _trackedIcons = new Map();
    _containerSignals = [];
    _applying = new Set();

    _userPath(parts) {
        return GLib.build_filenamev([GLib.get_user_data_dir(), ...parts]);
    }

    _resolveStylesheet() {
        const p = this._userPath(['themes', 'Ventura-Tokyo-Night', 'gnome-shell', 'gnome-shell.css']);
        const file = Gio.File.new_for_path(p);
        return file.query_exists(null) ? file : null;
    }

    _loadIconManifest() {
        this._iconFiles.clear();
        const dir = this._userPath(['ventura-tokyo-night', 'shell-icons']);
        const manifestFile = Gio.File.new_for_path(GLib.build_filenamev([dir, 'manifest.json']));
        if (!manifestFile.query_exists(null))
            return;
        try {
            const [ok, bytes] = manifestFile.load_contents(null);
            if (!ok)
                return;
            const text = new TextDecoder('utf-8').decode(bytes);
            const manifest = JSON.parse(text);
            const icons = manifest?.icons ?? {};
            for (const name of Object.keys(icons)) {
                const svgPath = GLib.build_filenamev([dir, `${name}.svg`]);
                const svgFile = Gio.File.new_for_path(svgPath);
                if (svgFile.query_exists(null))
                    this._iconFiles.set(name, svgFile);
            }
        } catch (_e) {
            // Leave icons untouched if manifest cannot be parsed.
        }
    }

    _getEffectiveIconName(icon) {
        if (icon.icon_name)
            return icon.icon_name;
        const gicon = icon.gicon;
        if (gicon instanceof Gio.ThemedIcon) {
            const names = gicon.get_names?.() ?? [];
            return names.find(n => this._iconFiles.has(n)) ?? names[0] ?? null;
        }
        return null;
    }

    _isOurFileIcon(gicon) {
        if (!(gicon instanceof Gio.FileIcon))
            return false;
        const path = gicon.get_file?.()?.get_path?.();
        if (!path)
            return false;
        for (const f of this._iconFiles.values()) {
            if (f.get_path?.() === path)
                return true;
        }
        return false;
    }

    _applyIcon(icon) {
        if (!this._enabled || this._applying.has(icon))
            return;
        const entry = this._trackedIcons.get(icon);
        if (!entry)
            return;
        // Record native state updates (e.g. battery switching Gio.ThemedIcon levels)
        // before applying our Shell-scoped replacement so disable() restores current state.
        if (!this._isOurFileIcon(icon.gicon)) {
            entry.origGicon = icon.gicon;
            entry.origIconName = icon.icon_name;
        }
        const iconName = this._getEffectiveIconName(icon);
        const replacement = iconName ? this._iconFiles.get(iconName) : null;

        this._applying.add(icon);
        try {
            if (replacement) {
                if (!this._isOurFileIcon(icon.gicon) || entry.lastAppliedName !== iconName) {
                    icon.gicon = Gio.FileIcon.new(replacement);
                    entry.lastAppliedName = iconName;
                }
            } else if (this._isOurFileIcon(icon.gicon)) {
                // Restore native state when an indicator transitions to an unbundled icon.
                if (entry.origGicon !== null) {
                    icon.gicon = entry.origGicon;
                } else {
                    icon.gicon = null;
                    icon.icon_name = entry.origIconName;
                }
                entry.lastAppliedName = null;
            }
        } finally {
            this._applying.delete(icon);
        }
    }

    _trackIcon(icon) {
        if (!(icon instanceof St.Icon) || this._trackedIcons.has(icon))
            return;
        const entry = {
            origIconName: icon.icon_name,
            origGicon: icon.gicon,
            lastAppliedName: null,
            notifyNameId: 0,
            notifyGiconId: 0,
            destroyId: 0,
        };
        entry.notifyNameId = icon.connect('notify::icon-name', () => {
            if (!this._enabled || this._applying.has(icon))
                return;
            this._applyIcon(icon);
        });
        entry.notifyGiconId = icon.connect('notify::gicon', () => {
            if (!this._enabled || this._applying.has(icon))
                return;
            this._applyIcon(icon);
        });
        entry.destroyId = icon.connect('destroy', () => {
            this._trackedIcons.delete(icon);
            this._applying.delete(icon);
        });
        this._trackedIcons.set(icon, entry);
        this._applyIcon(icon);
    }

    _walkActor(actor) {
        if (!actor)
            return;
        if (actor instanceof St.Icon) {
            this._trackIcon(actor);
            return;
        }
        if (typeof actor.get_children !== 'function')
            return;
        const sigId = actor.connect('child-added', (_parent, child) => {
            if (this._enabled)
                this._walkActor(child);
        });
        this._containerSignals.push({actor, sigId});
        for (const child of actor.get_children())
            this._walkActor(child);
    }

    _attachStatusIcons() {
        if (this._iconFiles.size === 0)
            return;
        const qs = Main.panel?.statusArea?.quickSettings;
        const root = qs?._indicators ?? qs?.container ?? null;
        if (!root)
            return;
        this._walkActor(root);
        // Single one-shot diagnostic line (zero polling) to inspect real Shell actors.
        const summary = [];
        for (const [icon, entry] of this._trackedIcons.entries()) {
            const name = this._getEffectiveIconName(icon) ?? 'none';
            const [w, h] = icon.get_size?.() ?? [0, 0];
            summary.push(`${name}(vis=${icon.visible},sz=${Math.round(w)}x${Math.round(h)},rep=${Boolean(entry.lastAppliedName)})`);
        }
        console.log(`[Ventura-Tokyo-Night] icons=${summary.join(', ')}`);
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;

        const file = this._resolveStylesheet();
        const theme = St.ThemeContext.get_for_stage(global.stage)?.get_theme();
        if (file && theme) {
            const existing = theme.get_custom_stylesheets?.() ?? [];
            const alreadyLoaded = existing.some(f => f.get_path?.() === file.get_path());
            if (!alreadyLoaded) {
                theme.load_stylesheet(file);
                this._stylesheetLoadedByUs = true;
            }
            this._theme = theme;
            this._stylesheetFile = file;
        }

        this._loadIconManifest();
        this._attachStatusIcons();
    }

    disable() {
        this._enabled = false;

        for (const {actor, sigId} of this._containerSignals) {
            try {
                actor.disconnect(sigId);
            } catch (_e) {
                // Actor may already be destroyed during shutdown.
            }
        }
        this._containerSignals = [];

        for (const [icon, entry] of this._trackedIcons.entries()) {
            try {
                if (entry.notifyNameId)
                    icon.disconnect(entry.notifyNameId);
                if (entry.notifyGiconId)
                    icon.disconnect(entry.notifyGiconId);
                if (entry.destroyId)
                    icon.disconnect(entry.destroyId);
                if (entry.origGicon !== null) {
                    icon.gicon = entry.origGicon;
                } else {
                    icon.gicon = null;
                    icon.icon_name = entry.origIconName;
                }
            } catch (_e) {
                // Actor may already be destroyed during shutdown.
            }
        }
        this._trackedIcons.clear();
        this._applying.clear();
        this._iconFiles.clear();

        if (this._theme && this._stylesheetFile && this._stylesheetLoadedByUs) {
            try {
                this._theme.unload_stylesheet(this._stylesheetFile);
            } catch (_e) {
                // Ignore if stage theme was already replaced during shutdown.
            }
        }
        this._stylesheetLoadedByUs = false;
        this._stylesheetFile = null;
        this._theme = null;
    }
}
