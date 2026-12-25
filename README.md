# Ventura Tokyo Night

An independent [KrithikMohan project](https://github.com/KrithikMohan/Ventura-Tokyo-Night) that reproduces macOS Ventura-inspired window controls and rounded corners using a custom Tokyo Night palette across Linux applications on CachyOS GNOME Wayland.

See [STATUS.md](STATUS.md), [COMPATIBILITY.md](COMPATIBILITY.md), [docs/M3E_SHELL.md](docs/M3E_SHELL.md), [LICENSE](LICENSE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and [docs/TESTING.md](docs/TESTING.md).

## Screenshots

All captures below are rendered directly from this repository in isolated GNOME Shell 51.2 (`nested.sh`) and from the generated SVG assets.

### Window controls (all interaction states)
![Window controls states](docs/screenshots/window-controls.png)

### Top bar — Ice Cyan `#A5E5FF` floating charcoal pills
![Top bar states](docs/screenshots/top-bar.png)

### Battery pill — Top bar (`36×15 px`) & Quick Settings (`50×21 px`)
![Battery states](docs/screenshots/battery-states.png)

### Quick Settings & Desktop
![Quick Settings](docs/screenshots/quick-settings.png)

### Quick Settings submenus
| Power Off | Wi-Fi | Bluetooth |
| --- | --- | --- |
| ![Power Off submenu](docs/screenshots/submenu-power.png) | ![Wi-Fi submenu](docs/screenshots/submenu-wifi.png) | ![Bluetooth submenu](docs/screenshots/submenu-bluetooth.png) |

### Calendar, Overview, App Grid & Screenshot UI
| Calendar | Overview & Dock |
| --- | --- |
| ![Calendar](docs/screenshots/calendar.png) | ![Overview](docs/screenshots/overview.png) |

| App Grid | Screenshot UI |
| --- | --- |
| ![App Grid](docs/screenshots/app-grid.png) | ![Screenshot UI](docs/screenshots/screenshot-ui.png) |

## Visual specification

All adapters derive colors, dimensions, spacing, symbols, hover behavior, inactive state, pressed opacity, and timing from the single source of truth: [config.json](config.json).

- **Colors**: Close `#F7768E`, Minimize `#BB9AF7`, Maximize/Restore `#7DCFFF`, Inactive `#656575`, Hover symbol `#24283B`.
- **Geometry**: 13 px circle diameter, 20 × 20 px minimum hitbox, 25 px center-to-center spacing (12 px visible gap), 8 px symbol, 5 px group offset, left-side order `close, minimize, maximize`.
- **Timing**: 120 ms transitions, pressed opacity `0.78` with zero geometry shift.
- **Brave/Chromium fix**: GTK4 renders the circle using a fixed-diameter `radial-gradient` on `button` rather than `border-radius` + `background-color` on `image`, preventing Chromium's hardcoded `kNavButtonIconSize = 16` from inflating the circles to ~16 px.

## Quick start (Fish / Bash)

Requires Python 3.10+ (standard library). Building the Qt6 Wayland decoration plugin additionally uses `qmake6`, `make`, `g++`, and Qt6WaylandClient headers.

```fish
# 1. Inspect targets, compatibility, and what exists on your machine (read-only)
python3 main.py list-targets
python3 main.py compatibility
python3 main.py detect
python3 main.py status

# 2. Generate all assets, stylesheets, configs, and compile qt6-wayland plugin
python3 main.py generate --all

# 3. Validate locally BEFORE modifying anything (read-only)
python3 tools/local_validate.py

# 4. Preview changes (summarized dry-run; add --verbose for every individual file path)
python3 main.py apply --all-compatible --dry-run
python3 main.py apply --all-compatible --auto-detect --include qt6-wayland --dry-run
python3 main.py apply --all-compatible --auto-detect --include qt6-wayland --dry-run --verbose

# 5. Apply compatible targets with automatic timestamped backup
python3 main.py apply --all-compatible --auto-detect --include qt6-wayland

# 6. Restore cleanly (most recent pending backup)
python3 main.py restore --dry-run
python3 main.py restore
```

## Key targets

### Shared end-user providers
- `gtk4` — GTK 4, Libadwaita, Mutter `mutter-x11-frames` (XWayland SSD), Chromium GTK4 (fixed-diameter `radial-gradient`).
- `gtk3` — GTK 3.24, Libhandy, `libdecor-gtk` (SDL/GLFW/FLTK Wayland), Chromium GTK3.
- `qt6-wayland` — **Compiled Qt6 `QWaylandDecorationPlugin`** (`libventura-tokyo-night.so`) installed user-locally under `~/.local/lib/qt6/plugins/wayland-decoration-client/` with `~/.config/environment.d/60-ventura-tokyo-night-qt.conf`. Covers existing compiled Qt6 Widgets, Qt Quick, PyQt6, PySide6, and KDE apps on GNOME Wayland without `sudo`.
- `layout` — Opt-in GNOME `button-layout` (`close,minimize,maximize:`).
- `rounding` — Opt-in 5-key adapter for `rounded-window-corners@ztrahmet.github.io` (preserves unrelated settings).

### Application end-user adapters
- `firefox`, `thunderbird`, `librewolf`, `waterfox`, `floorp`, `zen` — Scoped `userChrome.css` preserving unrelated themes (e.g. Firefox GNOME Theme). Manually enable `toolkit.legacyUserProfileCustomizations.stylesheets`.
- `brave-flags`, `chromium-flags`, `chrome-flags`, `electron-flags`, `code-flags` — Safe, idempotent `*-flags.conf` merger for Arch/CachyOS launchers.
- `chromium-prefs` — Safe `Preferences` JSON patch (`extensions.theme.system_theme = 1`, optional `browser.custom_chrome_frame`). Close the browser first.
- `obsidian` — Self-contained CSS snippet with embedded SVGs, active/inactive `#656575`, distinct restore glyph, group hover, and drag-region safety. Enable in Settings → Appearance → CSS snippets.
- `vscode` — Byte-preserving JSONC patch setting `window.titleBarStyle: "native"` for VS Code, VSCodium, Code - OSS, Insiders, or Cursor.
- `jetbrains-vmoptions` — Safe `*.vmoptions` patch adding `-Dawt.toolkit.name=XToolkit` so Mutter GTK4 frames render canonical controls when "Merge main menu with window title" is disabled.

### Experimental / developer source targets
- `jetbrains-plugin` — Gradle + Kotlin IntelliJ Platform plugin source (JBR 25 `WindowDecorations`) under `generated/jetbrains-plugin/`.
- `qt`, `java`, `electron`, `graphics`, `assets` — Supplementary developer components and launchers (never counted as end-user coverage).

## Individual target examples

```fish
python3 main.py apply --target firefox --profile /path/to/profile --dry-run
python3 main.py apply --target brave-flags --dry-run
python3 main.py apply --target chromium-prefs --app-config ~/.config/BraveSoftware/Brave-Browser/Default --dry-run
python3 main.py apply --target obsidian --app-config /path/to/vault/.obsidian --dry-run
python3 main.py apply --target vscode --app-config ~/.config/Code/User --dry-run
python3 main.py apply --target jetbrains-vmoptions --app-config ~/.config/JetBrains/PyCharm2026.1 --dry-run
python3 main.py apply --target qt6-wayland --dry-run
python3 main.py apply --target layout --dry-run
python3 main.py apply --target rounding --version 51.4 --dry-run
```

Add `--auto-detect` to `--all-compatible` to target confirmed **installed** Gecko profiles, VS Code/VSCodium/Cursor User dirs, Obsidian vaults, Chromium flag files, and Flatpak apps (via `flatpak list --app --columns=application`) that already have an existing configuration directory. Leftover config dirs for uninstalled apps are reported separately under `stale` in `python3 main.py detect` and are never targeted or created. No sudo, no package installs, no sandbox weakening, and no automatic app restarts.

## Recovery & safety

Every modifying `apply` writes a single private timestamped backup journal under `$XDG_STATE_HOME/ventura-tokyo-night/` (default `~/.local/state/ventura-tokyo-night/`). Symlinks and hard-linked files are rejected. Unrelated comments, CSS imports, JSON keys, and GSettings values are preserved. `restore` verifies file contents before rolling back and refuses to overwrite conflicting local edits.

## Testing

```fish
python3 main.py generate --all
python3 -m unittest discover -s tests -v
python3 tests/demo.py   # Isolated GTK3 + GTK4 Broadway pixel verification
```
