# Engineering Refinement Closeout

Final record of the Phase 1–4 engineering refinement baseline for **Ventura Tokyo Night** on CachyOS Linux (GNOME Shell `51.2`, Mutter `51.2-2`, GTK3 `3.24.52`, GTK4 `4.24.2`, Qt6 `6.12.1`, Python `3.14.10`, JBR `25`).

## Host Verification & Live Acceptance (Dec 25, 2026)

- **Clean-clone reproducibility (`F-01`, `F-14`):** Both pinned upstream repositories fetched directly from GitHub into a clean temporary working tree via `sh tools/fetch_references.sh`. All active generation targets succeeded, and freshly generated source artifacts matched existing artifacts byte-for-byte (excluding legacy directories, build caches, demo artifacts, and compiled binaries).
- **Swing compilation (`F-24`):** Passed on the host using automatic Toolbox JBR discovery (`javac 25.0.4.1`) inside `Offline.setUpClass()` while preserving full environment isolation during generation and compilation.
- **Live deployment & cleanup (`F-08`, `F-10`):** Applied exactly **26 planned operations**: **3 replacements** and **23 journal-verified obsolete managed file removals**. All three M3E extensions are enabled and their installed files match generated outputs.
- **Post-deployment diagnostics (`F-15`):** `python3 main.py doctor -v` reported:
  `OK=32, INFO=11, WARNING=2, ERROR=0, UNKNOWN=7, NOT APPLICABLE=2`.
  - The **2 `WARNING`s** correspond to **2 ambiguous historical `.pending` journals** lacking pre-Phase-3 completion markers whose completion cannot be conclusively proven from chain history alone. Per policy, they were **preserved unmodified** (no fabricated markers, no deletions, no blind restore).
  - The **7 `UNKNOWN`s** reflect loaded runtime states (GJS ESM modules / app / plugin loads) that cannot be proven solely from matching on-disk hashes.
- **Live visual acceptance (`F-22`):** Logout/login succeeded with unchanged approved visuals. Live screenshots confirmed top bar, battery styling, Quick Settings, Bluetooth submenu, power submenu, and PyCharm window controls.

## Before / After Engineering Metrics

| Metric | Baseline | Refined | Change |
| --- | ---: | ---: | --- |
| M3E compiler (`theme/m3e_compiler.py`) | 1 file, 1,395 lines (inline CSS & JS) | `theme/tokens.py` (119 L) + `theme/m3e/` (6 modules, 768 L) + `ventura-overrides.css.in` (680 L) + `semantic-accents.js` (73 L) + 44 L facade | Cohesive Python, real CSS/JS sources |
| Packaged M3E extension files | 57 files | 34 files | `-23 files (-40.4%)` |
| Packaged M3E extension JS lines | 10,527 lines | 5,260 lines | `-5,267 lines (-50.0%)` |
| Packaged M3E extension disk size | 422,969 B | 200,933 B | `-222,036 B (-52.5%)` |
| Third-party Python runtime imports | 0 | 0 | 100% Python stdlib |
| Automated unit tests | 54 (53 pass, 1 skip) | 95 (94 pass, 1 skip in sandbox; JBR pass on host) | `+41 tests` |
| Host `doctor` errors | 33 (false legacy journal errors) | 0 (`WARNING=2` ambiguous historical journals preserved) | `-33 errors` |
| Isolated `nested.sh` 10s idle (`stock` vs `full-pruned`) | — | `347.2 / 148.3 MB` & `1.30%` CPU vs `360.0 / 160.7 MB` & `1.40%` CPU | `+12.4 MB` PSS, `+0.10%` CPU *(short single-run sample)* |

**Owned source sizes (excluding `references/`, `generated/`, `.venv/`, caches):** Python `41 files / 8,484 L`, Kotlin/Java `7 files / 1,711 L`, C++/Qt `5 files / 576 L`, JS/CSS templates `13 files / 1,328 L`, Shell `7 files / 263 L`.

**Screenshot asset analysis (originals preserved untouched in `docs/screenshots/`):** `11 PNGs = 9,103,934 B`; lossless PNG recompression (`-5.5%`), lossless WebP (`-35.4%`, `-3.22 MB`).

## Original Audit Findings Disposition (`F-01`–`F-24`)

| ID | Summary | Disposition |
| --- | --- | --- |
| F-01 | Pinned upstream bootstrap (`tools/fetch_references.sh`) | **Resolved** (direct GitHub clean-clone fetch verified on host) |
| F-02 | Scoped `jetbrains-plugin` restore (`restore --target` & `jetbrains restore`) | **Resolved** |
| F-03 | Recoverable transactions, in-flight rollback, SHA-256 `.committed` markers, conservative legacy chain proof | **Resolved** |
| F-04 | Factual documentation drift | **Resolved** |
| F-05 | Qt6 `rebuild.sh` repo-root resolution | **Resolved** |
| F-06 | M3E compiler decomposition & CSS/JS source separation | **Resolved** |
| F-07 | Design-token ownership & circular import removal | **Resolved** |
| F-08 | `battery.js` numeric guards, destroy tracking, `style-changed` repaint | **Resolved** (live accepted) |
| F-09 | Centralized `adapters/registry.py` + shared `M3E_EXT_UUIDS` | **Resolved** |
| F-10 | Pruned unreachable packaged M3E JS + journal-verified obsolete file removal | **Resolved** (23 obsolete files removed live) |
| F-11 | Behavioral tests (GJS `battery.js`, `semantic-accents.js`, journals, `doctor`) | **Resolved** |
| F-12 | `build-with-jbr.sh` timeouts/retries + template integrity check | **Resolved** |
| F-13 | `VenturaTitleBarActivity.kt` split | **Deferred with justification** (live-verified `0.2.3`; no compiler inside sandbox; deferred until warranted) |
| F-14 | Strict upstream revision/dirty-tree checks + precondition-checked patches | **Resolved** |
| F-15 | Read-only `python3 main.py doctor` | **Resolved** (live `ERROR=0`) |
| F-16 | Quarantined legacy/suspended Shell targets | **Resolved** |
| F-17 | Event-driven `Gio.FileMonitor` | **Intentionally preserved** |
| F-18 | Removed obsolete `chromium_margin_left_adjust` | **Resolved** |
| F-19 | Ordered cycle detection & numeric bounds validation | **Resolved** |
| F-20 | Evidence-based compatibility tiers | **Resolved** |
| F-21 | Repo hygiene, developer guide, screenshot compression analysis | **Resolved** |
| F-22 | Final live acceptance testing | **Resolved** (host acceptance succeeded) |
| F-23 | Docs updated; unittest stdout noise cleanup | **Partially resolved / deferred** (docs updated; older tests still print `Applying changes:` / Qt stub lines) |
| F-24 | Host-side Swing compilation discovery | **Resolved** (fixed `setUpClass` isolation boundary; verified on host with JBR `25.0.4.1`) |

## Untested Behavior, Deferred Work & Known Limitations

- **Untested:** Qt6 dark-mode palette inheritance, GNOME Shell versions other than `51.2`, JetBrains IDE builds outside Platform `262–263`, Gecko forks (`librewolf`/`waterfox`/`floorp`/`zen`), Thunderbird live, and multi-monitor fractional scaling.
- **Performance caveats:** Isolated `nested.sh` figures are single-run **10-second idle samples** plus 5× Quick Settings open/close cycles. They do **not** establish long-term memory stability, leak absence over extended sessions, or battery-life improvements.
- **Historical journals:** The 2 ambiguous historical `.pending` journals on the host remain untouched and emit `WARNING` in `doctor`. They do not block unrelated deployments and must not be blindly restored or fabricated as committed.
- **Deferred work:** `F-13` (`VenturaTitleBarActivity.kt` decomposition) and `F-23` (silencing stdout noise in older test modules).
- **README images on GitHub:** `docs/screenshots/` must be staged, committed, and pushed for images to display on GitHub.
