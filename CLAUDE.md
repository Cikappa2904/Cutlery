# Cutlery — notes for working on this repo

Cutlery is a Python + PySide6 desktop app with small tools for Adobe Premiere Pro
editors, for Windows and macOS. README.md explains how to run, build and add a tool:
read it first. This file holds the rules and decisions that are not obvious from
the code.

The owner is an Italian video editor: talk to them in Italian, write code,
comments, commit messages and README in English.

## Rules

- **Readable code first.** The owner reads and edits the code. Clear names, short
  functions, comments that say *why*. No clever abstractions for their own sake.
- **One place for each kind of thing.** Tools are not self-contained plugins:
  every text shown to the user (tools included) goes in `src/locales/en.json` and
  `src/locales/it.json`, never inside a tool's `.py`. Add a key to both files.
- **Never change the user's originals unless that is the tool's job**, and never
  rewrite paths inside `.prproj` files. Premiere relinks media by itself when they
  sit in one folder next to the project (e.g. a "File di montaggio" subfolder):
  the owner confirmed this from daily use, so don't propose path rewriting.
- Tools that modify files work on a temporary copy and replace the original only at
  the end (see `strip_c2pa.clean_file`), and keep a backup when the option is on.
- Don't send the built exe/app to the owner unless asked.

## Layout and mechanisms worth knowing

- `src/core/base_tool.py`: option types. `depends_on="backup"` shows a row only when
  that checkbox is ticked; `depends_on="source=project"` when that choice has that
  value. A dropped file/folder fills its field and reveals it if hidden.
- `Tool.option_note(key, values)`: grey text under an option, refreshed on every
  change (clean_cache uses it to show the full paths it will empty).
- `src/core/progress_window.py`: the small progress window shown while a tool runs
  (the main window has no progress bar or status line).
- `src/core/updater.py` + `src/core/version.py`: self-update from GitHub releases.
  `VERSION = "dev"` in the repo (dev builds never check); the Action writes the tag
  into it when building a release. Windows: the running exe is renamed to
  `.old.exe` and the new one started. macOS: the .dmg is mounted hidden, the app
  copied with `ditto` and swapped (old one: hidden `.Cutlery-old.app`). Alphas are
  offered only to alpha users. The About window (`src/core/about_window.py`, button
  under the tool list) has "Check for updates", which ends in the same question.
- `src/core/prproj.py` reads projects (gzip XML); `prproj_downgrade.py` converts to
  older versions (project versions: 46 = 2027, 45 = 2026, 43 = 2025).
- `src/core/c2pa.py`: removing C2PA, used by the `strip_c2pa` tool and by Project
  Manager (on its copies only). PNG = drop the C2PA chunks; MP4/MOV = the top-level
  C2PA `uuid` box becomes a `free` box of the same size (nothing moves, offsets
  stay valid).

## Checking your work

- Tests: `python -m unittest discover -s tests` (from the repo root, in the venv:
  `.venv\Scripts\python.exe` on Windows).
- Built app self-test: run it with `CUTLERY_SELFTEST=<file>` (writes tools, errors,
  version, certificates and exits); add `CUTLERY_SELFTEST_UPDATE=<old version>` to
  also ask GitHub what that version would update to.
- For UI changes, look at the real window (a screenshot of `MainWindow`), and
  remember macOS lays forms out differently (labels, checkbox heights).
- Never test a tool that deletes or rewrites files on the owner's real data: use
  copies in a temporary folder.

## Releases

- `.github/workflows/build.yml` builds Windows (.exe) and macOS (.dmg, Apple
  Silicon) on GitHub, runs the tests and self-tests, and on macOS really installs
  the new .dmg over a copy of the app (`build/check_mac_update.py`).
- Pushing a tag `vX.Y.Z-alpha.N` publishes a pre-release with both files; the text
  is `.github/release-notes.md`. Publish only when the owner says so.
- To try a build without publishing: Actions > Build > Run workflow
  (`gh workflow run build.yml --ref main`).
