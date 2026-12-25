# GNOME Shell (M3E-Adapted Tokyo Night)

Adapts the MIT-licensed [m3e-gnome](https://github.com/maximeallanic/m3e-gnome) (`177be7d4d2846451b80b215dde23e095200bdefc`) and [m3e-gnome-extensions](https://github.com/maximeallanic/m3e-gnome-extensions) (`b7e7c2af0caf970f9bb41ee09ea3ca36695558b7`) onto Ventura Tokyo Night's centralized [theme/tokens.json](../theme/tokens.json) palette — **zero `matugen`, zero Node.js, zero background services, zero custom runtime JavaScript**.

> The previous custom `ventura-tokyo-night-shell@krithikmohan.github.io` (`gnome-shell-ext`) extension remains **SUSPENDED**. Do not deploy or re-enable it.

## Independent targets & dependencies

| Target | Installed destination | Requires / notes |
|---|---|---|
| `gnome-shell` | `~/.local/share/themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css` | Standalone stylesheet. Requires GNOME **User Themes** (`user-theme@gnome-shell-extensions.gcampax.github.io`) to activate `~/.local/share/themes/Ventura-Tokyo-Night` (not auto-installed). |
| `m3e-status-bar` | `~/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/` | Optional. Horizontal Android 16 battery pill (`battery.js` unmodified) + `ink-width.js`. Excludes `volume.js` so the speaker icon remains visible when unmuted. Reads `-status-bar-height` / `-status-bar-low` from `gnome-shell`. |
| `m3e-motion` | `~/.local/share/gnome-shell/extensions/m3e-motion@maximeallanic.github.io/` | Optional. UI components only (`Notifications`, `Switch`, `Slider`, `Menus`, `Tiles`, `Search`) — preserves native window, overview, and workspace animations. `HANDLE_HEIGHT = 26` for the `16 px` desktop slider track. |
| `m3e-extensions` | `~/.local/share/gnome-shell/extensions/m3e-extensions@maximeallanic.github.io/` + `~/.config/m3e-gnome/m3e-extensions.css` | Optional. Restyles Dash to Dock (`dash-to-dock@micxgx.gmail.com`) and drives its slide/tooltip springs. Does **not** replace `user-theme` for `gnome-shell.css`. |

## GNOME Shell 51.2 compatibility patch

In GNOME Shell `51.2` (`boxpointer.js`), `BoxPointer._muteKeys` and `BoxPointer._muteInput` are `Clutter.KeyController` and `Clutter.ClickGesture` objects toggled via `.enabled`, not booleans. Upstream `m3e-motion` `0.2.0` (`components/menus.js`) still assigned booleans directly, which caused `quickSettings.menu.open()` to throw after disabling `m3e-motion`:

```text
TypeError: can't assign to property "enabled" on true: not an object
```

`theme/m3e_compiler.py` (`_patch_m3e_motion_menus`) rewrites those 8 assignments to `.enabled = true/false`. Verified across 3 full live disable/enable cycles in isolated `nested.sh` (`same_pid: true`, `0` errors).

## Known conflict

- **`gradienttopbar@pshow.org` v26** paints a black gradient over `#panel`. Ventura never disables it automatically; disable it manually if you want the fully transparent top bar.

## Manual deployment order (Fish)

```fish
# 1. Generate all four targets locally (reads references/m3e-gnome* — offline, no installers run)
python3 main.py generate --target gnome-shell
python3 main.py generate --target m3e-status-bar
python3 main.py generate --target m3e-motion
python3 main.py generate --target m3e-extensions

# 2. Preview (dry-run, read-only)
python3 main.py apply --target gnome-shell --dry-run
python3 main.py apply --target m3e-status-bar --dry-run
python3 main.py apply --target m3e-motion --dry-run
python3 main.py apply --target m3e-extensions --dry-run

# 3. Deploy in dependency order (theme CSS first, then optional extensions)
python3 main.py apply --target gnome-shell
python3 main.py apply --target m3e-status-bar
python3 main.py apply --target m3e-motion
python3 main.py apply --target m3e-extensions

# 4. Manual activation (requires GNOME User Themes for gnome-shell.css)
#    Log out and back in on Wayland so GNOME Shell discovers newly installed extensions.
gnome-extensions disable gradienttopbar@pshow.org          # optional: avoid panel gradient conflict
gnome-extensions enable user-theme@gnome-shell-extensions.gcampax.github.io
gsettings set org.gnome.shell.extensions.user-theme name 'Ventura-Tokyo-Night'
gnome-extensions enable status-bar@maximeallanic.github.io
gnome-extensions enable m3e-motion@maximeallanic.github.io
gnome-extensions enable m3e-extensions@maximeallanic.github.io
```

## Independent rollback (any order)

```fish
gnome-extensions disable m3e-extensions@maximeallanic.github.io
python3 main.py restore --target m3e-extensions

gnome-extensions disable m3e-motion@maximeallanic.github.io
python3 main.py restore --target m3e-motion

gnome-extensions disable status-bar@maximeallanic.github.io
python3 main.py restore --target m3e-status-bar

python3 main.py restore --target gnome-shell
```

## Isolated headless verification

Re-run the isolated `nested.sh` preview & enable/disable cycle check before deploying changes:

```fish
bash tools/m3e_preview/run.sh --mode full    # stock | css-only | css-status | full | cycle
```
