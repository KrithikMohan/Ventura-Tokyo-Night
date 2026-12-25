# Decoration compatibility on CachyOS GNOME Wayland

Target baseline (owner snapshot, Dec 24 2026): CachyOS Linux x86_64, Kernel `7.4.0-2-cachyos`, GNOME Shell `51.2`, Mutter `51.2-2`, Wayland `1.26.0`, XWayland `26.1.0`, GTK3 `3.24.52`, GTK4 `4.24.2`, Libadwaita `1.10.0`, Libhandy `1.8.3`, Qt6 Base `6.12.1`, libdecor `0.2.5`, Firefox `162.0.2`, Brave `159.1.101.68`, PyCharm/IntelliJ JBR `25.0.4.1+1-b635.79`, Android Studio JBR `25.0.4+-16339643-b508.27`, Python `3.14.10`, display scale `1.0`, dark mode.

## Classification taxonomy

| Classification | Meaning |
|---|---|
| **End-user implementation** | Can customize an existing, already-compiled application without source changes |
| **Conditional implementation** | Works through a particular supported decoration path (e.g. GTK frame, XWayland/Mutter, system titlebar toggle) |
| **Manual implementation** | Works, but requires explicit user action or per-launch invocation |
| **Experimental** | Implemented in code, but not yet sufficiently validated or compiled on target runtime |
| **Developer component** | Requires integration into application source code (not counted as end-user coverage) |
| **Research only** | Investigated against upstream documentation/source, no safe end-user implementation built |
| **Unsupported** | No acceptable end-user decoration customization mechanism identified |

Legend: `Y` = implemented, `~` = conditional, `?` = unverified live, `—` = unavailable. `L` = requires GNOME `button-layout` (`layout`) or app setting. `R` = independent rounding via Rounded Window Corners Native (`rounding`). Tests: `B` = compiled binary verified, `W` = loaded in headless Mutter 51.2 Wayland, `D` = Broadway pixel demo verified, `P` = `GtkCssProvider` parsed, `G` = generation verified, `U` = unit tested, `S` = upstream source reviewed, `LV` = live visual verified on CachyOS GNOME 51.2.

## Decoration provider matrix

| Provider / Route | Target | Classification | Colors | Geometry | Left | Group hover | Inactive | Max corners | Tests |
|---|---|---|---|---|---|---|---|---|---|
| **G4** GTK4 `windowcontrols` (fixed-diameter `radial-gradient`) | `gtk4` | End-user implementation | Y | Y | L | Y | Y | R | P D U LV |
| **G3** GTK3.24 `button.titlebutton` (SVG states, `-1px` spacing) | `gtk3` | End-user implementation | Y | Y | L | Y | Y | R | P D U LV |
| **Q6W** Qt6 `QWaylandDecorationPlugin` (`libventura-tokyo-night.so`) | `qt6-wayland` | End-user implementation | Y | Y | Y | Y | Y | R | B W G U LV |
| **X** Mutter `mutter-x11-frames` GTK4 helper (XWayland SSD) | `gtk4` | Conditional implementation | ~ | Y (glxgears) | L | ~ | ~ | R | S LV |
| **D** `libdecor-gtk.so` (libdecor 0.2.5 GTK3 plugin) | `gtk3` | Conditional implementation | ~ | Y (eglgears_wayland) | ~ | ? | ? | R | S LV |
| **B** Chromium/Electron `nav_button_provider_gtk.cc` (GTK3 or GTK4) | `gtk4`/`gtk3`, `*-flags`, `chromium-prefs` | Conditional implementation | Y | ~ (minor offset pending) | ~ | ~ | ~ | R | D U S LV |
| **F** Gecko `userChrome.css` (`browser.xhtml` / `messenger.xhtml`) | `firefox`, `thunderbird` | End-user implementation | Y | Y | L | Y | Y | R | G U S LV |
| **F-fork** Gecko fork `userChrome.css` | `librewolf`, `waterfox`, `floorp`, `zen` | Experimental | Y | Y | L | Y | Y | R | G U |
| **OB** Obsidian Linux DOM CSS snippet | `obsidian` | End-user implementation | Y | Y | ~ (opt-in) | Y | Y | R | G U |
| **VSC** VS Code `window.titleBarStyle: "native"` | `vscode`, `code-flags` | End-user implementation | ~ | ~ | L | ~ | ~ | R | G U |
| **JB-P** IntelliJ Platform in-place Swing plugin (`0.2.2` verified; `0.2.3` early-hook built) | `jetbrains-plugin` | End-user implementation (experimental `0.2.3` pending live check) | Y | Y | Y | Y | Y | R | B G U LV (`0.2.2`) |
| **JB-X** JetBrains `*.vmoptions` optional `XToolkit` fallback | `jetbrains-vmoptions` | Conditional implementation (opt-in) | ~ | ? | L | ~ | ~ | R | G U S |
| **R** Rounded Window Corners Native 51.4 v13 | `rounding` | Conditional implementation | — | — | — | — | — | ~ | U S |
| **DEV-Q** Qt Quick / Widgets source widgets | `qt` | Developer component | Y | Y | Y | Y | Y | R | G |
| **DEV-J** Swing / JavaFX source widgets | `java` | Developer component | Y | Y | Y | Y | Y | R | G |
| **DEV-W** Web/Tauri/NW.js DOM control source | `electron` | Developer component | Y | Y | Y | Y | Y | R | G |
| **GFX** SDL libdecor launcher / GLFW 3.4 hint | `graphics` | Manual implementation | ~ | ? | ~ | ? | ? | R | U |

## Brave and Chromium verification (`ui/gtk/nav_button_provider_gtk.cc`)

Chromium's [`ui/gtk/nav_button_provider_gtk.cc`](https://chromium.googlesource.com/chromium/src/+/main/ui/gtk/nav_button_provider_gtk.cc) uses `const int kNavButtonIconSize = 16; // Specified in GtkHeaderBar spec` and builds synthetic `GtkCssContext` hierarchies via `AppendCssNodeToStyleContext`.

### GTK4 vs GTK3 paths
- **GTK4 path (`--gtk-version=4`):** Paints `button` and `> image` via snapshot APIs. The previous stylesheet painted circles via `border-radius: 999px; background-color:` on `> image`, so forcing `image` to `16×16` inflated the circles. Our fixed-diameter `radial-gradient(circle, ...)` sits on `button`, keeping the circle fixed at 13 px. The fallback selector `headerbar button.titlebutton.<name>:not(.raised)` is guarded so raised headerbar buttons are untouched.
- **GTK3 path (`--gtk-version=3`):** Uses `button.titlebutton.<name>` with `background-image: url("assets/*.svg")` and `background-size: 20px 20px`, which is already immune to icon-size inflation. Uses `-1px` adjacent margin correction for GTK3's 6 px intrinsic spacing.

### Isolated simulation proof (`tests/test_chromium_sim.py`)
```text
normal    close: w=12 h=12 cx=20.5
fixed-16  close: w=12 h=12 cx=20.5
legacy-16 close: w=14 h=14 cx=20.5   <-- previous CSS inflated when image = 16x16
fixed-16  pitch: [25.0, 25.0]
inactive  gray_present=True pink_present=False
raised    right_pink_pixels=0
```
Live visual verification in Brave (`--gtk-version=4 --ozone-platform-hint=auto`) and Slack (`/usr/share/applications/slack.desktop` launches with `--gtk-version=3`) confirmed correct Tokyo Night colors with minor horizontal offset discrepancies. Note: live `~/.config/gtk-4.0/gtk.css` and `~/.config/gtk-3.0/gtk.css` also retain unmanaged legacy rules appended after the managed `@import`. GTK3 output now includes a scoped `headerbar.header-bar > box.left > button.titlebutton.{close,minimize}:first-child` alignment adjustment (`10px`) for Chromium/Electron GTK3 without altering ordinary GTK3 apps; live re-verification of Brave and Slack horizontal centers against `[20.5, 45.5, 70.5]` remains pending.

## Qt6 Wayland decoration plugin (`qt6-wayland`)

- **Verified loading in headless Mutter 51.2** (`mutter --wayland --headless --no-x11 --virtual-monitor 1024x768@2`):
  - **Unmodified Qt6 Widgets** (`/usr/lib/qt6/bin/designer`): discovered `Keys: ["ventura-tokyo-night"]` and loaded `libventura-tokyo-night.so` cleanly with zero crashes or asserts.
  - **Unmodified Qt6 Quick** (`/usr/lib/qt6/bin/qml`): discovered and loaded `libventura-tokyo-night.so` cleanly with zero crashes or asserts.
  - **HiDPI (DPR=2):** `paint()` divides backing-store dimensions by `device->devicePixelRatioF()` so titlebar height, rounded corners, circles, and titles render in logical coordinates.
  - **Window flags:** Honors `Qt::WindowCloseButtonHint`, `Qt::WindowMinimizeButtonHint`, and `Qt::WindowMaximizeButtonHint`.
- **`environment.d` safety:** `QT_PLUGIN_PATH=${HOME}/.local/lib/qt6/plugins${QT_PLUGIN_PATH:+:${QT_PLUGIN_PATH}}` uses POSIX `:+` expansion supported by `environment.d(5)`. The user directory contains only `wayland-decoration-client/libventura-tokyo-night.so`, so no system platform, style, or imageformat plugins are shadowed (confirmed via `QT_DEBUG_PLUGINS=1`).
- **Qt version compatibility check:** `BuiltQtVersion` is embedded in `metadata.json` and read directly from the compiled `.so` via `qtplugininfo6` when available. `deployment.plan()` refuses to install if installed `major.minor` disagrees with the built plugin, and `tools/local_validate.py` reports compatibility.
- **Titlebar palette inheritance:** `venturadecoration.cpp` inherits active/inactive `QPalette::Window` and `QPalette::WindowText` from `QGuiApplication::palette()` (with blended divider border), falling back to Tokyo Night dark constants if unset/transparent, while preserving canonical button colors (`#F7768E`, `#BB9AF7`, `#7DCFFF`, `#656575`, `#24283B`).
- **Rebuild after Qt upgrades:** Run `sh templates/qt-wayland-plugin/rebuild.sh` (or `python3 main.py generate --target qt6-wayland && python3 main.py apply --target qt6-wayland`).
- **Live verification status:** Visual appearance and automatic `environment.d` activation after logout/login are **live verified** on CachyOS GNOME 51.2. Palette inheritance in the rebuilt plugin and comprehensive interactive checks (multi-monitor fractional scaling, right-click window menu, edge resize across diverse Qt6 apps) remain pending live check.

## Electron applications (individual assessment)

No invasive ASAR modification, preload injection, or sandbox weakening is used.

| Application | Native titlebar toggle / config | Decoration mechanism | Classification |
|---|---|---|---|
| **Slack** | Launches with `--gtk-version=3` on this machine (`/usr/share/applications/slack.desktop`). No built-in user-facing `useSystemTitlebar` preference in Slack settings. | Chromium/Electron GTK3 `nav_button_provider_gtk.cc` (live colors verified; minor horizontal offset pending re-check with `.header-bar` GTK3 alignment rule). | Conditional implementation (when launched with `--gtk-version=3`) |
| **Discord** | **None in official client.** `~/.config/discord/settings.json` covers `SKIP_HOST_UPDATE`/bounds, not frame style. *(Note: community client **Vesktop** exposes a native/custom titlebar toggle in settings.)* | Electron client-side/compositor-dependent frame; official updates periodically alter double-titlebar behavior. | Research only / Unsupported (official); Conditional (Vesktop) |
| **Signal Desktop** | **None.** No `title-bar-style` / `system-titlebar` key in `config.json` (`ephemeral.json` tracks window bounds only). | Default Electron Linux window frame / compositor behavior. | Conditional implementation (native WM frame when provided) |
| **GitHub Desktop (`shiftkey/desktop`)** | **None.** Uses `titleBarStyle: 'hidden'` / `frame: false` with no built-in system-titlebar toggle. | Custom HTML header bar. Launcher flags `--ozone-platform=wayland --enable-features=WaylandWindowDecorations` may affect decoration negotiation (version-dependent). | Research only |
| **VS Code, VSCodium, Code - OSS, Insiders, Cursor** | **Yes:** `window.titleBarStyle: "native"` in `settings.json`. | Supported JSONC adapter (`vscode`) + `code-flags`. | End-user implementation |
| **Obsidian** | **Yes:** Official CSS snippets API (`Settings -> Appearance -> CSS snippets`). | Self-contained snippet (`obsidian`) targeting `body.mod-linux .titlebar-button-container` with active/inactive `#656575`, distinct restore icon, `-webkit-app-region: no-drag`, and optional left placement. | End-user implementation |

## JetBrains (PyCharm, IntelliJ IDEA, Android Studio, CLion, WebStorm)

- **Native Wayland (`WLToolkit`):** Default in modern JBR 25 IDEs (`25.0.4.1+1-b635.79` PyCharm/IntelliJ, `25.0.4+-16339643-b508.27` Android Studio). The redesigned in-place plugin does **not** depend on `com.jetbrains.JBR` / `WindowDecorations` at all and styles existing `LinuxFrameButton` instances inside `TitleButtonsPanel` directly on `WLToolkit`.
- **In-place plugin (`jetbrains-plugin`):** Gradle + Kotlin plugin source built locally with bundled JBR 25 (`python3 main.py jetbrains build`), deployed across PyCharm, IntelliJ IDEA, and Android Studio from a single compatible ZIP (`python3 main.py jetbrains status|install|restore`). **`0.2.2-experimental` is live verified** on PyCharm, IntelliJ IDEA, and Android Studio (distinct `MAXIMIZE`/`RESTORE` slots, reentrancy-guarded `PropertyChangeListener` preventing `LinuxFrameButton.updateStyle()` icon overwrites, canonical `[20.5, 45.5, 70.5]` geometry). **`0.2.3-experimental`** adds early `AppLifecycleListener` + `WindowManagerListener` + `AWTEventListener` (`CONTAINER_EVENT_MASK`) initialization and timing telemetry to minimize/eliminate startup decoration flash; compiled and Swing regression tested, pending live re-check.
- **GNOME Shell unified theming (Phase 2):**
  - `gnome-shell` (build-time CSS from `theme/tokens.json` via `theme/compiler.py`; `theme/tokens.json` is the single authoritative palette referenced by `config.json`), `gnome-shell-icons` (38 pinned Apache 2.0 Android 16 SystemUI / Material Symbols Rounded symbolic status SVGs installed strictly to `~/.local/share/ventura-tokyo-night/shell-icons/`), and `gnome-shell-ext` (minimal `St.Theme` + Shell-scoped `St.Icon` loader; zero runtime theme translation, zero polling/timers, **zero global `icon-theme` changes**, full restoration on `disable()`).
  - **Version compatibility:** Declared API compatibility: GNOME Shell `48–51` (`St.Theme` / `Extension` ESM APIs). **Tested:** GNOME Shell `51.2` (CachyOS Wayland; Phase 2 build/unit verified, live visual check pending).
  - **Known conflict — `gradienttopbar@pshow.org` v26:** Applies `rgba(0,0,0,1 → 0)` (normal) and `rgba(0,0,0,1 → 0.8)` (maximized) gradients directly over `#panel`, overriding the fully transparent top bar. Ventura never disables or modifies existing extensions automatically; disable it manually (`gnome-extensions disable gradienttopbar@pshow.org`) before testing the transparent top bar.
  - **Font:** Uses `Roboto` with fallback stack `'Roboto', 'Adwaita Sans', 'Noto Sans', sans-serif` for GNOME Shell only (application fonts untouched).
  - **Note on `libst-51.so`:** GNOME Shell `51.2` does not support CSS `backdrop-filter`; frosted blur behind Quick Settings / popups will use a single top-level `Shell.BlurEffect` in Phase 3 with a solid/translucent CSS fallback.

- **Optional fallback (`jetbrains-vmoptions`):** `XToolkit` (`-Dawt.toolkit.name=XToolkit`) is **explicitly opt-in**, never applied automatically by `--auto-detect`. Preserved as a compatibility fallback for environments where the in-place plugin is not used.

## Complete toolkit and framework audit

| Toolkit / Framework | Decoration owner | Classification | Notes |
|---|---|---|---|
| **GTK4 4.24, Libadwaita 1.10, gtkmm 4, PyGObject, gtk-rs** | GTK4 `windowcontrols` | End-user implementation | `gtk4` target (verified P D U) |
| **GTK3 3.24, Libhandy 1.8, PyGObject GTK3** | GTK3 `button.titlebutton` | End-user implementation | `gtk3` target (verified P D U) |
| **GTK2, PyGTK** | WM / `mutter-x11-frames` (XWayland) | Conditional implementation | GTK2 has no CSS or CSD headerbar API; `gtkrc-2.0` cannot style WM titlebars |
| **Qt6 (Widgets, Quick/QML, PyQt6, PySide6, KDE apps on GNOME)** | QtWayland `QWaylandDecorationPlugin` | End-user implementation | `qt6-wayland` compiled plugin (verified B W G U) |
| **Qt5 (5.15 LTS)** | WM (`xcb`) or Qt5 Wayland plugin | Research only / Unsupported | Upstream Qt 5.15 LTS reached **EoL May 2025**; Qt5 libs/headers are absent here; `qadwaitadecorations-qt5` relies on frozen private headers |
| **Qt4** | WM (`xcb` / XWayland) | Conditional implementation | No Wayland CSD plugin; inherits Mutter XWayland frame if provided |
| **Tk / Tcl / Tkinter** | WM (`mutter-x11-frames` on XWayland) | Conditional implementation | Standard Tk windows request external X11 decorations; no toolkit CSD |
| **wxWidgets / wxPython** | GTK3/GTK4 header or XWayland WM | Conditional implementation | Inherits `gtk3` / `gtk4` depending on linked backend and XWayland frame |
| **FLTK (1.4)** | `libdecor-gtk` (Wayland) or XWayland WM | Conditional implementation | Inherits `gtk3` via `libdecor-gtk.so` on Wayland |
| **Motif / LessTif** | WM (XWayland) | Conditional implementation | Classic X11 client; external frame only |
| **Xlib / XCB** | WM (XWayland) | Conditional implementation | Standard managed windows use external frame; override-redirect windows have none |
| **EFL / Elementary** | Client-drawn CSD or XWayland WM | Research only | EFL internal CSD uses Edje themes, unimplemented |
| **libdecor 0.2.5 (`libdecor-gtk`)** | GTK3 widget frame | Conditional implementation | Inherits `gtk3`; `libdecor-plugin.h` is private/not installed on CachyOS |
| **libdecor 0.2.5 (`libdecor-cairo`)** | Built-in Cairo renderer | Unsupported | Ignores GTK CSS; no standalone plugin ABI header installed |
| **SDL 1.2 compat** | XWayland WM | Conditional implementation | No `SDL_VIDEO_WAYLAND_PREFER_LIBDECOR` hint |
| **SDL2 compat (2.32), SDL3 (3.4)** | `libdecor-gtk` or XWayland WM | Manual implementation | `graphics/sdl-launch.sh` sets `SDL_VIDEO_WAYLAND_PREFER_LIBDECOR=1` |
| **GLFW (3.4)** | `libdecor-gtk` or XWayland WM | Manual implementation | `graphics/glfw.inc` initialization hint (developer source) |
| **SFML, raylib, Dear ImGui, OpenGL, Vulkan** | Outer windowing library | Conditional implementation | Inherit outer window frame when windowed; borderless/fullscreen has none |
| **Godot 4, Blender, Unity, Unreal Engine** | Outer provider or internal chrome | Research only | Internal editor chrome is not externally skinnable |
| **Flutter Linux** | GTK3/GTK4 runner headerbar | Conditional implementation | Inherits `gtk3`/`gtk4` if runner uses `GtkHeaderBar`; custom Skia frames unsupported |
| **WebKitGTK** | Host GTK window | Conditional implementation | Inherits host GTK headerbar |
| **Avalonia, .NET desktop, Uno Platform** | XWayland WM or self-drawn CSD | Research only | Custom Skia/CSD chrome requires app source changes |
| **Tauri 2, NW.js, Wails, CEF, React Native desktop** | Host window or web DOM | Developer component / Conditional | `electron` target provides developer bindings only |
| **Rust `winit`** | `libdecor-gtk` / SCTK / XWayland WM | Conditional implementation | Custom SCTK drawing is unsupported; `libdecor-gtk` inherits `gtk3` |
| **Wine, Proton, launchers** | `winex11.drv` / WM or Win32 nonclient | Research only | Managed `winex11` windows use XWayland frame; Wine Wayland driver unimplemented; no prefix edits |
| **Packaging: Native Arch/CachyOS** | XDG config, `*-flags.conf`, `~/.local/lib/qt6/plugins/` | End-user implementation | Supported |
| **Packaging: Flatpak** | `--flatpak APP_ID` / `--auto-detect` | End-user implementation | No sandbox overrides granted |
| **Packaging: AppImage / Portable / Snap** | Explicit `--config-root DIR` | Manual implementation | No automatic mount discovery |
| **Packaging: JetBrains Toolbox** | Explicit `--app-config` | Conditional implementation | Never modifies IDE install tree |
| **Rounded Window Corners Native 51.4 v13** | GNOME Shell extension | Conditional implementation | `rounding` adapter (5 keys); `custom-style: false` leaves `corner-radius: 15` unverified as active override; true fullscreen unverified |
