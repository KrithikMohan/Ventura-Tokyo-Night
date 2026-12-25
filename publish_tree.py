"""Export only reviewed distribution paths. Never copy Git metadata or local state."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
FILES = """
.gitignore README.md LICENSE THIRD_PARTY_NOTICES.md COMPATIBILITY.md STATUS.md
licenses/macos-titlebar.txt licenses/Adwaita-MacButton.txt licenses/WhiteSur.txt
main.py project.json config.json deployment.py design.py publish_tree.py install.sh uninstall.sh
adapters/__init__.py adapters/css.py adapters/versions.py adapters/apps.py
adapters/config_files.py adapters/detect.py
assets/close.svg assets/minimize.svg assets/maximize.svg gtk3/buttons.css gtk4/buttons.css
docs/TESTING.md docs/PUBLISH.md
tools/local_validate.py
templates/electron/nwjs.js templates/electron/tauri.js templates/electron/controls.css templates/electron/controls.js templates/electron/vscode.json
templates/java/Preview.java templates/java/Ventura.java templates/java/VenturaFX.java
templates/jetbrains-plugin/settings.gradle.kts templates/jetbrains-plugin/build.gradle.kts
templates/jetbrains-plugin/gradle/wrapper/gradle-wrapper.properties
templates/jetbrains-plugin/build-with-jbr.sh
templates/jetbrains-plugin/src/main/resources/META-INF/plugin.xml
templates/jetbrains-plugin/src/main/kotlin/io/github/krithikmohan/ventura/VenturaConfig.kt.in
templates/jetbrains-plugin/src/main/kotlin/io/github/krithikmohan/ventura/VenturaTitleBarActivity.kt
templates/qt/Preview.qml templates/qt/Ventura.qml templates/qt/ventura.py.in
templates/qt/VenturaControls.hpp
templates/qt-wayland-plugin/ventura-tokyo-night.pro templates/qt-wayland-plugin/metadata.json.in
templates/qt-wayland-plugin/ventura_config.h.in templates/qt-wayland-plugin/venturadecoration.h
templates/qt-wayland-plugin/venturadecoration.cpp templates/qt-wayland-plugin/main.cpp
templates/qt-wayland-plugin/build.sh templates/qt-wayland-plugin/rebuild.sh
tests/demo.py tests/gtk4_test.py tests/test_project.py tests/validate.py tests/test_apps.py
tests/test_new_adapters.py tests/test_chromium_sim.py tests/test_detect_and_dryrun.py
tests/test_gecko_cascade.py
""".split()


def export(dest):
    for name in FILES:
        file = ROOT / name
        if not file.is_file() or file.resolve() != file:
            raise ValueError(f'Expected regular distribution file {name}')
    if dest.resolve() != dest:
        raise ValueError('Refusing linked export path')
    dest.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        (dest / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest / name)
        (dest / name).chmod(0o755 if name.endswith('.sh') else 0o644)
    print(dest)


if __name__ == '__main__':
    export(ROOT / 'dist/ventura-tokyo-night')
