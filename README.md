# Cutlery

A Swiss army knife for Adobe Premiere Pro editing: small tools for repetitive
tasks and common Premiere problems. Runs on Windows and macOS.

## Download

Ready-made builds for Windows and macOS (Apple Silicon) are on the
[Releases page](https://github.com/Cikappa2904/Cutlery/releases).

## Run it

Needs Python 3.10 or newer (python.org, or `brew install python@3.12` on macOS).

```
python -m venv .venv
.venv\Scripts\activate          (macOS: source .venv/bin/activate)
pip install -r requirements.txt
python src/main.py
```

## Build the app

```
pip install -r build/requirements.txt     (also installs requirements.txt)
python build/build.py
```

Windows: `build/dist/Cutlery.exe` (single file). macOS: `build/dist/Cutlery.app` and `Cutlery.dmg`, to be built on a Mac.
The app is not signed: on first launch Windows SmartScreen asks for "More info > Run anyway",
macOS asks to confirm in System Settings > Privacy & Security.

### On GitHub

`.github/workflows/build.yml` builds both versions on GitHub's machines (Windows
and a Mac). Pushing a tag that starts with `v` also publishes them as a release
(a pre-release when the tag has a `-`, like `v0.1.0-alpha.1`):

```
git tag v0.1.0-alpha.2
git push origin v0.1.0-alpha.2
```

The text of the release is in `.github/release-notes.md`.

## Tests

```
python -m unittest discover -s tests
```

## Project layout

```
src/               the app
  main.py            main window
  core/              shared pieces (tool base class, loader, worker, settings, translations)
  tools/             one file per tool, loaded automatically
  locales/           app translations (en.json, it.json)
build/             building Cutlery.exe / Cutlery.app
  build.py           run this to build
  cutlery.spec       what goes in the build
  requirements.txt   what the build needs (PyInstaller)
  dist/              the finished app (created by the build, not in git)
tests/             automatic tests
```

## Add a tool

1. Create `src/tools/my_tool.py` with a class that extends `core.base_tool.Tool`
   (see the example at the top of `src/core/base_tool.py`).
2. Give it an `id`, its `options` and a `run(values, ctx)` method, and add its texts
   to `src/locales/en.json` and `src/locales/it.json`.
3. Restart the app: the tool appears in the list.

Inside `run`, use `ctx.log(...)` instead of `print`, `ctx.progress(n, total)` for
the progress bar, stop when `ctx.cancelled` is True, and change nothing when
`ctx.dry_run` is True (Preview).

## Tools

| Tool | What it does |
| --- | --- |
| `strip_c2pa` | Removes Content Credentials (C2PA) from PNG images and MP4/MOV videos without recompressing: in a folder, or every one imported in a project |
| `version_converter` | Saves a copy of a project that an older Premiere (2026 back to 2020) can open |
| `project_collector` | "Project Manager": in the destination, copies the project as it is and puts all its media in a "File di montaggio" folder, with its masks ("<Project> Masks" folder) next to it; can also remove Content Credentials from the copies |
| `clean_cache` | Empties Premiere's media cache and peak files, and After Effects' disk cache, with the size of each version (only their contents, never anything else) |

## Option types

`FolderOption`, `FileOption`, `CheckOption`, `ChoiceOption` and `FileListOption`
(a list of files with checkboxes, filled by the tool's `analyze()` method), all in
`src/core/base_tool.py`.

## Reading Premiere projects

`src/core/prproj.py` reads `.prproj` files (gzip XML) and lists the media they use,
telling which are used in a sequence. The notes at the top of the file describe
what is known of the format.

`src/core/prproj_downgrade.py` converts a project to an older version. It follows the
approach of [prem-down](https://github.com/lucuma13/prem-down) by Luis Gómez Gutiérrez
(MIT license): lower the project version and, for projects saved by Premiere 2026+,
add back the effect parameter bounds that older versions require.

## License

[MIT](LICENSE): free to use, change and fork, with no warranty.
Not affiliated with Adobe. Keep a copy of your projects and media before using
any tool on them.
