# GNOME Shell (M3E-Adapted Tokyo Night)

Adapts the MIT-licensed [m3e-gnome](https://github.com/maximeallanic/m3e-gnome) (`177be7d4d2846451b80b215dde23e095200bdefc`) and [m3e-gnome-extensions](https://github.com/maximeallanic/m3e-gnome-extensions) (`b7e7c2af0caf970f9bb41ee09ea3ca36695558b7`) onto Ventura Tokyo Night's centralized [theme/tokens.json](../theme/tokens.json) palette — **zero `matugen`, zero Node.js, zero background services**.

Before generating from a clean clone, fetch the pinned upstream references explicitly (no implicit network downloads during generation or deployment):

```fish
sh tools/fetch_references.sh
```

> Legacy targets `gnome-shell-icons` and the suspended custom `ventura-tokyo-night-shell@krithikmohan.github.io` (`gnome-shell-ext`) extension are quarantined: excluded from `generate --all`, and `apply --target gnome-shell-ext` is refused. Historical `restore --target` recovery remains intact.

## Independent targets & dependencies

| Target | Installed destination | Requires / notes |
|---|---|---|
| `gnome-shell` | `~/.local/share/themes/Ventura-Tokyo-Night/gnome-shell/gnome-shell.css` | Standalone stylesheet. Rose-dominant neutral-graphite palette (`#F7768E` / `#BB9AF7` / `#7DCFFF`, `#1C1D25` panel, `#292A33` inactive, `#363743` track), Ice Cyan `#A5E5FF` floating `28px` charcoal top-bar pills (`85%` opacity, `12px` spacing), `88%` Quick Settings, `94%` calendar, `86%` other frosted surfaces. Requires GNOME **User Themes** (`user-theme@gnome-shell-extensions.gcampax.github.io`) to activate `~/.local/share/themes/Ventura-Tokyo-Night` (not auto-installed). |
| `m3e-status-bar` | `~/.local/share/gnome-shell/extensions/status-bar@maximeallanic.github.io/` | Optional. Adapted `battery.js` (dual shared `Battery` widget + single UPower subscription: `36×15 px` top bar and `50×21 px` Quick Settings, `WIDTH=2.4`, `DIGITS=0.65`, `DIGITS_MARGIN=0.74`, solid `#363743` track, `#BB9AF7` discharging / `#7DCFFF` charging + `#FFFFFF` bolt / `#F7768E` low `<=20%`, safe `NaN`/non-finite fallback to `'--'`, explicit actor-destroy guards) + `ink-width.js`. Excludes `volume.js` so the speaker icon remains visible when unmuted. |
| `m3e-motion` | `~/.local/share/gnome-shell/extensions/m3e-motion@maximeallanic.github.io/` | Optional. UI components only (`Notifications`, `Switch`, `Slider`, `Tiles`, `Search`, plus custom `components/semantic-accents.js` class tagger for Quick Settings toggles and `menu.box`) — preserves native window, overview, and workspace animations. Excludes `Menus` (and `panel-shade.js`) to prevent Quick Settings submenu overlap on GNOME Shell `51.2`. `HANDLE_HEIGHT = 36` for the `28 px` segmented slider track. |
| `m3e-extensions` | `~/.local/share/gnome-shell/extensions/m3e-extensions@maximeallanic.github.io/` + `~/.config/m3e-gnome/m3e-extensions.css` | Optional. Restyles Dash to Dock (`dash-to-dock@micxgx.gmail.com`) with tightened `6px` bottom gap (down from upstream `16px`) and drives its slide/tooltip springs. Does **not** replace `user-theme` for `gnome-shell.css`. |

## Packaged JS pruning

`theme/m3e/extensions.py` removes unused module imports (`volume.js` in `m3e-status-bar`, excluded motion/menu/view modules in `m3e-motion`) and packages only the transitive static ESM import closure reachable from `extension.js`. This cuts packaged extension code from `57 files / 10,527 JS lines (423 KB)` to `34 files / 5,260 JS lines (201 KB)` (`-50%` JS lines, `-52.5%` disk size) without modifying `references/` or rewriting upstream modules.

## Source layout

- `theme/tokens.py` — Shared token loader, `$ref` / `alpha()` resolver with cycle detection, schema bounds.
- `theme/m3e/upstream.py` — Authoritative `M3E_REFS`, `M3E_EXT_UUIDS`, checkout verification.
- `theme/m3e/palette.py` — Material 3 role map and template rendering.
- `theme/m3e/patches.py` — Precondition-checked upstream transformation functions.
- `theme/m3e/shell_css.py` & `theme/shell/ventura-overrides.css.in` — GNOME Shell & dock CSS compilation.
- `theme/m3e/extensions.py` & `theme/shell/js/semantic-accents.js` — Extension packaging & runtime JS tagger.

## Runtime JS added & patched

- **`components/semantic-accents.js` (`m3e-motion`):** Small Ventura-owned helper (~75 lines) that tags Quick Settings toggles and their `menu.box` with semantic accent classes (`secondary` lavender for brightness/dark mode/night light/keyboard brightness, `tertiary` cyan for Bluetooth). Uses a single `child-added` listener on the Quick Settings grid plus `destroy` handlers — zero polling or timers.
- **`battery.js` (`m3e-status-bar`):** Patched from upstream to share a single `Battery` class and UPower subscription across both top-bar (`15px`) and Quick Settings (`21px`) indicators, apply solid track/text/bolt color tokens, clamp non-finite/out-of-range percentages safely, and track actor destruction explicitly during teardown.
- **GNOME Shell 51.2 compatibility patch (`_patch_m3e_motion_menus`):** Still applied to the unused `components/menus.js` file on disk so re-enabling `Menus` never throws `TypeError: can't assign to property "enabled" on true: not an object` on Shell `51.2` (`BoxPointer._muteKeys` / `_muteInput` are controller objects toggled via `.enabled`). `Menus` itself is excluded from `MODULES` in `extension.js`.

## Known conflict

- **`gradienttopbar@pshow.org` v26** paints a black gradient over `#panel`. Ventura never disables it automatically; disable it manually if you want the fully transparent top bar.

## Manual deployment order (Fish)

```fish
# 0. Clean clones only: fetch pinned upstream references
sh tools/fetch_references.sh

# 1. Generate all four targets locally (verifies pinned SHAs + clean checkouts; offline)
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
