// Display layer.
//
// Status text and errors go through LVGL with the built-in Montserrat font, so
// they stay ASCII. Answer pages arrive as LV_COLOR_FORMAT_I4 bitmaps and are
// converted to RGB565 strips and written straight to the panel: the board has no
// PSRAM, so a full 240x320 RGB565 framebuffer (153,600 bytes) is not an option,
// while one 20-row strip costs 9,600 bytes.
//
// Two details come from the BSP, not from guesswork:
//   - components/bsp/src/bsp_display_lvgl.c sets swap_bytes = true because LVGL
//     emits little-endian RGB565 and ST7789 over SPI wants big-endian, so raw
//     values must be byte-swapped here too;
//   - the panel runs with INVON, which the BSP already applies, so no manual
//     inversion is needed.
#include "ui.h"

#include <string.h>

#include "app_config.h"
#include "bsp_display.h"
#include "esp_lcd_panel_ops.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lvgl.h"

static const char *TAG = "ui";

// Hiding the status screen invalidates the whole panel; LVGL needs a couple of
// frames to repaint that as background. Waiting here keeps our first strip from
// being overwritten by that repaint. Verify on the device (see the README).
#define UI_QUIESCE_MS 80

#define UI_BG 0x101014
#define UI_INK 0xF2EDE4
#define UI_MUTED 0x8F8F9E
#define UI_ALERT 0xFF8A8A

static lv_obj_t *s_screen;
static lv_obj_t *s_title;
static lv_obj_t *s_detail;
static bool s_in_answer;

// Gray ramp pre-converted to byte-swapped RGB565 for the panel.
static uint16_t s_gray_lut[16];
static uint16_t s_strip[EXP_PANEL_W * EXP_STRIP_ROWS];

static void build_gray_lut(void)
{
    for (int level = 0; level < 16; level++) {
        const uint16_t gray = (uint16_t)(level * 17);
        const uint16_t rgb565 = (uint16_t)(((gray & 0xF8) << 8) | ((gray & 0xFC) << 3) | (gray >> 3));
        s_gray_lut[level] = (uint16_t)((rgb565 >> 8) | (rgb565 << 8));
    }
}

void ui_init(void)
{
    build_gray_lut();
    if (!bsp_lvgl_lock(1000)) {
        ESP_LOGE(TAG, "cannot lock LVGL during init");
        return;
    }

    s_screen = lv_obj_create(NULL);
    lv_obj_set_style_bg_color(s_screen, lv_color_hex(UI_BG), 0);
    lv_obj_remove_flag(s_screen, LV_OBJ_FLAG_SCROLLABLE);

    s_title = lv_label_create(s_screen);
    lv_obj_set_style_text_color(s_title, lv_color_hex(UI_INK), 0);
    lv_label_set_text(s_title, "STARTING");
    lv_obj_align(s_title, LV_ALIGN_TOP_MID, 0, 96);

    s_detail = lv_label_create(s_screen);
    lv_obj_set_style_text_color(s_detail, lv_color_hex(UI_MUTED), 0);
    lv_obj_set_style_text_align(s_detail, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_width(s_detail, EXP_PANEL_W - 32);
    lv_label_set_text(s_detail, "");
    lv_obj_align(s_detail, LV_ALIGN_TOP_MID, 0, 132);

    lv_screen_load(s_screen);
    bsp_lvgl_unlock();
    ESP_LOGI(TAG, "status screen ready");
}

static void set_texts(const char *title, const char *detail, uint32_t title_color)
{
    if (s_screen == NULL) {
        return;
    }
    if (!bsp_lvgl_lock(500)) {
        return;
    }
    if (s_in_answer) {
        lv_obj_remove_flag(s_screen, LV_OBJ_FLAG_HIDDEN);
        s_in_answer = false;
    }
    lv_obj_set_style_text_color(s_title, lv_color_hex(title_color), 0);
    lv_label_set_text(s_title, title);
    lv_label_set_text(s_detail, detail != NULL ? detail : "");
    lv_obj_invalidate(s_screen);
    bsp_lvgl_unlock();
}

void ui_show_status(const char *title, const char *detail)
{
    set_texts(title, detail, UI_INK);
}

void ui_show_error(const char *text)
{
    set_texts("ERROR", text, UI_ALERT);
}

void ui_begin_answer(uint16_t width, uint16_t height, uint8_t page, uint16_t pages)
{
    if (width != EXP_PANEL_W || height != EXP_PANEL_H) {
        ESP_LOGE(TAG, "unexpected page size %ux%u", width, height);
        return;
    }
    if (!s_in_answer && s_screen != NULL) {
        if (bsp_lvgl_lock(500)) {
            lv_obj_add_flag(s_screen, LV_OBJ_FLAG_HIDDEN);
            s_in_answer = true;
            bsp_lvgl_unlock();
        }
        // Let LVGL repaint the now-empty panel before the first raw strip lands.
        vTaskDelay(pdMS_TO_TICKS(UI_QUIESCE_MS));
    }
    ESP_LOGI(TAG, "answer page %u/%u", (unsigned)page + 1, (unsigned)pages);
}

void ui_draw_strip(int y, const uint8_t *i4, int rows)
{
    if (i4 == NULL || rows <= 0) {
        return;
    }
    if (rows > EXP_STRIP_ROWS) {
        rows = EXP_STRIP_ROWS;
    }
    for (int row = 0; row < rows; row++) {
        const uint8_t *source = i4 + row * (EXP_PANEL_W / 2);
        uint16_t *target = &s_strip[row * EXP_PANEL_W];
        for (int x = 0; x < EXP_PANEL_W; x += 2) {
            const uint8_t packed = source[x >> 1];
            target[x] = s_gray_lut[packed >> 4];
            target[x + 1] = s_gray_lut[packed & 0x0F];
        }
    }

    esp_lcd_panel_handle_t panel = bsp_display_panel();
    if (panel == NULL) {
        return;
    }
    if (!bsp_lvgl_lock(500)) {
        return;
    }
    const esp_err_t err = esp_lcd_panel_draw_bitmap(panel, 0, y, EXP_PANEL_W, y + rows, s_strip);
    bsp_lvgl_unlock();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "strip blit at y=%d failed: %s", y, esp_err_to_name(err));
    }
}
