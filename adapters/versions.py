"""Conservative compatibility gates and evidence-based verification metadata."""
import re

# Evidence tiers distinguishing what has actually been verified vs expected/unsupported.
COMPATIBILITY_EVIDENCE = {
    'gtk3': {
        'tier': 'live-verified',
        'tested': 'GTK 3.24.52 (CachyOS GNOME 51.2; Slack colors verified, live alignment previously approved)',
        'expected': 'GTK 3.24.x, Libhandy 1.8.x, libdecor-gtk',
        'unsupported': 'GTK < 3.24, GTK 2',
    },
    'gtk4': {
        'tier': 'live-verified',
        'tested': 'GTK 4.24.2 (CachyOS GNOME 51.2; Brave & XWayland glxgears verified)',
        'expected': 'GTK 4.x, Libadwaita 1.x',
        'unsupported': 'GTK 3.x and older',
    },
    'firefox': {
        'tier': 'live-verified',
        'tested': 'Firefox 162.0.2 (CachyOS GNOME 51.2)',
        'expected': 'Firefox / Firefox ESR with userChrome.css enabled',
        'unsupported': 'Profiles with legacyUserProfileCustomizations disabled',
    },
    'thunderbird': {
        'tier': 'expected-unverified',
        'tested': 'Generation and selector checks only',
        'expected': 'Thunderbird with userChrome.css enabled',
        'unsupported': 'None recorded',
    },
    'librewolf': {'tier': 'expected-unverified', 'tested': 'Generation checks only', 'expected': 'Gecko forks', 'unsupported': 'Fork-specific chrome changes possible'},
    'waterfox': {'tier': 'expected-unverified', 'tested': 'Generation checks only', 'expected': 'Gecko forks', 'unsupported': 'Fork-specific chrome changes possible'},
    'floorp': {'tier': 'expected-unverified', 'tested': 'Generation checks only', 'expected': 'Gecko forks', 'unsupported': 'Fork-specific chrome changes possible'},
    'zen': {'tier': 'expected-unverified', 'tested': 'Generation checks only', 'expected': 'Gecko forks', 'unsupported': 'Fork-specific chrome changes possible'},
    'qt6-wayland': {
        'tier': 'live-verified',
        'tested': 'Qt6 6.12.1 light mode (CachyOS GNOME 51.2 + headless Mutter DPR=2)',
        'expected': 'Qt6 matching compiled major.minor version',
        'unsupported': 'Qt5 (EoL May 2025), mismatched Qt6 major.minor',
    },
    'gnome-shell': {
        'tier': 'live-verified',
        'tested': 'GNOME Shell 51.2 (host User Themes + isolated nested.sh)',
        'expected': 'GNOME Shell 51.x',
        'unsupported': 'GNOME Shell < 48',
    },
    'm3e-status-bar': {
        'tier': 'isolated-verified',
        'tested': 'GNOME Shell 51.2 isolated nested.sh + headless GJS lifecycle tests',
        'expected': 'GNOME Shell 51.x',
        'unsupported': 'GNOME Shell < 48 (re-test after session restart for F-08/Phase 2 battery.js)',
    },
    'm3e-motion': {
        'tier': 'isolated-verified',
        'tested': 'GNOME Shell 51.2 isolated nested.sh (Menus excluded, shell 51.2 BoxPointer patched)',
        'expected': 'GNOME Shell 51.x',
        'unsupported': 'GNOME Shell < 48',
    },
    'm3e-extensions': {
        'tier': 'isolated-verified',
        'tested': 'GNOME Shell 51.2 isolated nested.sh + Dash to Dock CSS',
        'expected': 'GNOME Shell 51.x with Dash to Dock',
        'unsupported': 'GNOME Shell < 48',
    },
    'jetbrains-plugin': {
        'tier': 'live-verified',
        'tested': '0.2.2-experimental & 0.2.3-experimental on PyCharm/IntelliJ/Android Studio (Platform 262-263, JBR 25)',
        'expected': 'IntelliJ Platform >= 243',
        'unsupported': 'Builds < 243',
    },
    'layout': {
        'tier': 'isolated-verified',
        'tested': 'Simulated GSettings apply/restore',
        'expected': 'GNOME 51.x',
        'unsupported': 'Non-GNOME sessions',
    },
    'rounding': {
        'tier': 'isolated-verified',
        'tested': 'Simulated GSettings apply/restore against schema 51.4 v13',
        'expected': 'Rounded Window Corners Native 51.4 v13',
        'unsupported': 'Other extension versions/schemas without review',
    },
    'obsidian': {'tier': 'build-verified', 'tested': 'Generation & unit tests only', 'expected': 'Obsidian Linux with CSS snippet enabled', 'unsupported': 'None recorded'},
    'vscode': {'tier': 'build-verified', 'tested': 'JSONC patch & restore unit tests', 'expected': 'VS Code / VSCodium / Cursor native titlebar', 'unsupported': 'None recorded'},
    'chromium-prefs': {'tier': 'build-verified', 'tested': 'JSON patch unit tests', 'expected': 'Chromium-family Preferences JSON', 'unsupported': 'None recorded'},
    'jetbrains-vmoptions': {'tier': 'expected-unverified', 'tested': 'Merge/restore unit tests', 'expected': 'JetBrains IDEs with XToolkit fallback', 'unsupported': 'None recorded'},
    'gnome-shell-icons': {'tier': 'unsupported', 'tested': 'Legacy Phase 2 (superseded by m3e-status-bar)', 'expected': 'None', 'unsupported': 'Quarantined from --all'},
    'gnome-shell-ext': {'tier': 'unsupported', 'tested': 'SUSPENDED custom Shell loader', 'expected': 'None', 'unsupported': 'Do not deploy or re-enable'},
}


def describe_compatibility(target):
    """Return structured compatibility/evidence metadata for a target."""
    return COMPATIBILITY_EVIDENCE.get(target, {
        'tier': 'expected-unverified',
        'tested': 'No runtime verification recorded',
        'expected': 'See COMPATIBILITY.md',
        'unsupported': 'None recorded',
    })


def compatible(target, version):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,4}', version):
        raise ValueError('Expected dotted numeric version')
    major, minor, *_ = tuple(map(int, version.split('.'))) + (0,)
    if target == 'gtk3':
        return major == 3 and minor == 24
    if target == 'gtk4':
        return major == 4
    if target == 'rounding':
        return (major, minor) == (51, 4)
    if target == 'layout':
        return major == 51
    if target == 'qt6-wayland':
        return major == 6
    if target in ('gnome-shell', 'm3e-status-bar', 'm3e-motion', 'm3e-extensions'):
        return major == 51
    # DOM changes and IDE build numbers cannot be inferred safely from a release number alone.
    return None
