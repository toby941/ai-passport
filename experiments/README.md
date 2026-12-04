English · [简体中文](README.zh_CN.md)

# Experiments

A personal lab for AI Passport firmware experiments: one folder per idea, each
buildable, flashable and throwaway on its own.

This directory belongs to the fork only. It is not part of the upstream
template, it is not covered by the repository gate, and it must never be sent
back to `FoloToy/ai-passport`.

## Layout

```text
experiments/
  _template/        scaffold: copy this folder to start a new experiment
  001-<slug>/       one experiment per folder
  notes/            cross-experiment records, such as device acceptance runs
  tools/            helpers for this lab
  README.md         this file
```

Each experiment folder is a standalone ESP-IDF project, so nothing here touches
the root `main/` application or the root build:

```text
001-<slug>/
  CMakeLists.txt    IDF project; reuses ../../components and ../../sdkconfig.defaults
  partitions.csv    copy of the root layout (the partition path is project-relative)
  main/
    CMakeLists.txt
    app.c           entry point: app_main()
  README.md         what it does, controls, acceptance
  README.zh_CN.md   Chinese peer (the repository language rule applies)
  notes/            optional, create when needed: design notes, logs, screenshots
```

## Rules

- One experiment per folder, named `NNN-kebab-slug` (`001-face-dice`).
- Start from `_template`, not from `main/`: experiments must not reuse the demo
  test menu or its pages.
- Reuse `components/bsp` for hardware access; never copy pin constants, and do
  not edit `main/` or `components/bsp` from inside an experiment.
- Keep hardware facts in `components/bsp/include/bsp_pins.h`. If an experiment
  needs a new pin, address or bus, stop and raise it before writing code.
- Every experiment ships `README.md` plus `README.zh_CN.md`, with the language
  links on the first line, because `tools/check_repo.py` enforces that pair for
  every committed Markdown file.
- Chinese UI strings need the font work described in
  [the Chinese font guide](../docs/development/engineering/lvgl-chinese-fonts.zh_CN.md).
  The default Montserrat font has no CJK glyphs.
- No credentials, device QR secrets, private keys, personal data or unredacted
  logs. See [the repository agent rules](../AGENTS.zh_CN.md).

## Build and flash

Activate ESP-IDF 5.5.3 first, then point `idf.py` at one experiment:

```bash
idf.py -C experiments/_template build
idf.py -C experiments/_template -p COM5 flash monitor
```

`-C` keeps the repository root build (`build/`, root `sdkconfig`) untouched, so
the upstream gate and the personal experiments never share artefacts.

## Gate coverage

`tools/validate.sh` only builds the root project and runs the host tests under
`tests/`. It says nothing about these experiments:

- `check_glyphs.py` scans `main/` and `assets/fonts/` by default, not
  `experiments/`.
- host tests under `tests/` do not cover experiment code.

Treat every experiment as unverified until it has run on a device, and record
the result in its own README.

### Before committing

`tools/check_repo.py` already covers tracked *and* untracked files, but it walks
the whole repository. This scoped mirror fails fast on just this tree while you
edit:

```bash
python experiments/tools/check_markdown.py
```

## Managed components

Each experiment project resolves `lvgl`, `esp_lvgl_port`, `button` and
`esp_codec_dev` on its own from `components/bsp/idf_component.yml`, and writes a
local `dependencies.lock` plus `managed_components/`. Both are generated
artefacts here: `dependencies.lock` is ignored, and the authoritative pins stay
in the repository root [`dependencies.lock`](../dependencies.lock). To reproduce
an old build exactly, copy the root lock file into the experiment folder before
configuring.

## Index

Add one row per experiment as it lands.

| # | Experiment | Idea | State |
| --- | --- | --- | --- |
| _none yet_ | | | |
