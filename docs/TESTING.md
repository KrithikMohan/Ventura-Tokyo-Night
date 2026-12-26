# Integration and testing

## Offline tests

From the repository root run

```fish
sh tools/fetch_references.sh          # clean clones only (verified against GitHub)
python3 main.py generate --all
python3 main.py doctor -v             # read-only health & recovery diagnostics
python3 -m unittest discover -s tests -v
python3 tests/test_chromium_sim.py    # isolated GTK3/GTK4 Chromium simulation & exact C probe
```

The suite covers generation, transaction rollback/chain-proof recovery (`tests/test_phase1_reliability.py`, `tests/test_phase2_architecture.py`, `tests/test_phase3_diagnostics.py`, `tests/test_phase4_quality.py`), `doctor` diagnostics, M3E pruning & GJS lifecycle tests (`battery.js`, `semantic-accents.js`), and temporary-directory installer tests. Optional `GtkCssProvider` tests load `libgtk-3.so.0` and `libgtk-4.so.1` in separate processes with no display.

`test_compile_swing` discovers `javac` once in `Offline.setUpClass()` against the original host environment (preferring `PATH`, falling back to bundled JetBrains Toolbox JBR installations) before `setUp()` isolates `os.environ` and `-J-Duser.home=<temp>`. On the host it passes with JBR 25; in restricted sandboxes without `javac`/JBR access it skips cleanly.

For GNOME Shell CSS checks with the pinned upstream bench tool:

```fish
python3 references/m3e-gnome/dev/m3e-bench-shell/st_sheet.py generated/gnome-shell/gnome-shell.css
```

## Source components

Use only in applications you develop with an existing titlebar slot. Preserve the window's capabilities, menus, resize borders, drag and double-click regions, existing close veto and keyboard handling. Mount one control group on the left and retain its reference. Do not place components on top of native controls. Preview programs display the component as content for comparison.

* **Qt Quick** requires Qt 5.15 or 6 with Quick and Quick Controls 2. Run `qml generated/qt/Preview.qml` with the Qt 6 QML runner or `qmlscene generated/qt/Preview.qml` with Qt 5. Use the Basic controls style on Qt 6 if the platform style disallows custom delegates. Copy Ventura.qml and assets together. Bind host to your Window and canMaximize to its capabilities.
* **Qt Widgets** requires PySide6, PyQt6, PySide2 or PyQt5 with scoped enum support. Copy ventura.py and assets into the app. Import QtCore, QtGui and QtWidgets from the same binding as the app, then `from ventura import controls` and `header.addWidget(controls(window, QtCore, QtGui, QtWidgets))`. The host must implement the normal top-level QWidget actions. Disable unsupported actions using the returned group's buttons.
* **Swing** requires a JDK with java.desktop. Keep assets next to compiled classes on the classpath. From the root run `javac generated/java/Ventura.java generated/java/Preview.java` then `java -cp generated/java Preview`. Embed `new Ventura(frame)` on the Swing event thread. Closing dispatches WINDOW_CLOSING to the frame.
* **JavaFX** requires matching JDK and OpenJFX controls modules, for example version 25. Use `javac --module-path /path/to/javafx-sdk/lib --add-modules javafx.controls generated/java/VenturaFX.java`. Place assets on the classpath next to VenturaFX.class and use `new VenturaFX(stage)` on the FX thread. The group dispatches WINDOW_CLOSE_REQUEST. Neither component is an IDE plugin.
* **Web hosts** require an existing trusted renderer, module support and an existing secure window API. Load generated/electron/controls.css and import mount from controls.js beside assets. Pass an empty container, callbacks and current state. Call the returned function on focus, blur, maximize and restore events. Keep privileged operations in the host. Never expose arbitrary IPC or Node access. For example, given existing host methods

```js
const refresh = mount(group, {
  close: () => host.close(),
  minimize: () => host.minimize(),
  maximize: () => host.maximize(),
  restore: () => host.restore()
}, host.windowState())
host.onWindowStateChanged(refresh)
```

Keep the group's no-drag area separate from the draggable header. Native Electron frames and Window Controls Overlay are distinct paths. The module does not alter installed Electron bundles.

* **Graphics** uses opt-in examples only. For a windowed SDL build supporting the [libdecor hint](https://wiki.libsdl.org/SDL2/SDL_HINT_VIDEO_WAYLAND_PREFER_LIBDECOR), compare one normal launch with `env SDL_VIDEO_WAYLAND_PREFER_LIBDECOR=1 /path/to/application`. For GLFW 3.4 use generated/graphics/glfw.inc after including GLFW/glfw3.h and before glfwInit in an editable host. Neither setting chooses a particular libdecor plugin. Skip these for games where backend selection matters. No shell startup file, launch option or prefix is modified.

## Visual checks on the target desktop

Use the original GTK4 Nautilus or Settings appearance as the reference. For the manual demo install nothing through this project. With matching PyGObject and GTK introspection bindings available, run `python3 tests/gtk4_test.py 4` and `python3 tests/gtk4_test.py 3` separately. Record actual engine version, backend, package, frame owner, scale, state, screenshot and differences for each case.

- [ ] Check normal, maximized and restored windows, left and right tiles, and true application fullscreen separately. Record when controls disappear. Verify exit and restoration without guessing the fullscreen radius.
- [ ] In dark and light mode check the 13 px solid circles, 20 px minimum targets, 25 px center spacing, 12 px gap and left offset relative to the reference. Compare 100%, fractional scaling and 200% across monitors.
- [ ] Hover each control and the intervening gaps. Check all symbols appear together where supported. Press, cancel by moving away and release. Check for geometry shifts. Compare maximize and restore symbols.
- [ ] Focus another window. Check neutral gray and functional controls, including inactive hover. Check keyboard focus, accessible names, tooltips, drag, double-click, resize corners, menu and close confirmation.
- [ ] Check dialogs, fixed-size windows and missing actions. Do not add forbidden controls. Check tab dragging, browser navigation, IDE menus and project switching.
- [ ] Compare native Wayland, XWayland, GTK-backed libdecor, bundled runtimes and a sandboxed application. Check for decoration duplication, transparent fringes, shadow clipping and tiled seams. Test on a second workspace and in overview.
- [ ] Restore in reverse order, reopen apps manually and compare to the original. Confirm unrelated CSS, imports, gestures, dock and Shell behavior remain intact.

## Isolated rendering demo

After generation, run `python3 tests/demo.py` with PyGObject, Pycairo, GTK 3 and 4 introspection, broadwayd and gtk4-broadwayd available. It uses temporary private Unix sockets and a disposable home, applies both GTK styles there, then restores them. See generated/demo/gtk{3,4}-{normal,hover,pressed,inactive}.png. The demo sets left placement explicitly and simulates widget state flags with animations disabled. It checks colors, spacing, hover changes, pressed response and inactive centers for the supplied palette. It cannot establish GNOME placement, pointer behavior, Wayland rendering or compositor rounding.

## Additional source integrations

- Qt Widgets 5.15 or 6 developers can include VenturaControls.hpp and add `new VenturaControls(window, QDir(assetPath))` to a left titlebar layout. Pass the actual asset directory. The class needs Qt Widgets and no moc step. For a compile check run `c++ -std=c++17 -fPIC -fsyntax-only -x c++ generated/qt/VenturaControls.hpp (pkg-config --cflags Qt6Widgets)` in Fish. For Qt5 substitute Qt5Widgets. Use only for windows supporting all three actions.
- For [Tauri 2](https://v2.tauri.app/reference/javascript/api/namespacewindow/) import attachTauri from generated/electron/tauri.js in an existing trusted frontend with @tauri-apps/api. Await attachTauri(emptyGroup) and retain its returned cleanup function. Use only with existing permissions for the referenced window operations.
- For [NW.js](https://docs.nwjs.io/References/Window/) use attachNW(emptyGroup, initialMaximized) from nwjs.js. Test maximize and minimize restoration independently. Both hosts require controls.css, controls.js and the assets directory. Preserve relative URLs through the frontend build.
- Run `sh generated/graphics/sdl-launch.sh /path/to/application` for a single launch in place of manually setting the SDL hint. It only affects the launched process. Test with a windowed demo first.
