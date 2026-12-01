English · [简体中文](README.zh_CN.md)

# Experiment template

Copy this folder to `experiments/NNN-your-idea/`, rename `project()` in
`CMakeLists.txt`, then replace `build_ui()` and the body of `ui_task()` in
`main/app.c`. Keep the key-handling contract: the button callback only enqueues,
and every `lv_*` call outside the LVGL task happens under `bsp_lvgl_lock()`.

What the scaffold already does: initialises the display and LVGL, sets the
backlight to 80%, shows one label, and prints every key event as
`KEY EVENT` (`UP press`, `OK long`, ...).

## What it does

TODO: one paragraph, in user terms.

## Controls

| Key | Gesture | Action |
| --- | --- | --- |
| UP | click | TODO |
| DOWN | click | TODO |
| OK | click | TODO |
| OK | long | TODO |
| OK | double | TODO |

## Build and flash

```bash
idf.py -C experiments/NNN-your-idea build
idf.py -C experiments/NNN-your-idea -p COM5 flash monitor
```

## Device acceptance

- [ ] Boots to the experiment screen, no white screen or stale menu.
- [ ] Each gesture above does what the table says.
- [ ] Long OK always leaves a way back to the experiment's own home view.
- [ ] Runs 10 minutes without a watchdog reset or a frozen frame.
- [ ] Battery indicator (if shown) matches `bsp_battery_*` readings.

## Known limits

TODO: what this experiment deliberately does not do.
