// Display layer: ASCII status screens through LVGL, answer pages as raw blits.
#pragma once

#include <stdint.h>

// Builds the status screen. Call once after bsp_display_init() and bsp_lvgl_init().
void ui_init(void);

// Shows a status title/detail. Both strings must be ASCII: the built-in font has
// no CJK glyphs, and Chinese answers travel as bitmaps instead.
void ui_show_status(const char *title, const char *detail);

// Leaves bitmap mode and shows a red-ish error screen.
void ui_show_error(const char *text);

// Enters bitmap mode: hides the status screen and lets LVGL quiesce so the raw
// blit is not painted over.
void ui_begin_answer(uint16_t width, uint16_t height, uint8_t page, uint16_t pages);

// Blits one horizontal strip of 4-bit grayscale pixels at row `y`.
void ui_draw_strip(int y, const uint8_t *i4, int rows);
