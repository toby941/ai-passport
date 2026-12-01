// experiments/_template/main/app.c
//
// Minimal experiment entry point: one screen, three keys, no menu and no demo
// pages. Copy this folder, rename it to NNN-your-idea, then replace build_ui()
// and the body of ui_task() with the experiment.
//
// Contract kept from the repository rules:
//   - button callbacks run on the shared esp_timer task: enqueue only, never
//     block and never touch LVGL from there;
//   - everything outside the LVGL task calls lv_* under bsp_lvgl_lock();
//   - hardware access goes through components/bsp, never through raw pins.

#include "bsp_button.h"
#include "bsp_display.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "lvgl.h"

static const char *TAG = "exp";

typedef struct {
    bsp_btn_t btn;
    bsp_btn_ev_t ev;
} input_t;

static QueueHandle_t s_queue;
static lv_obj_t *s_label;

static const char *key_name(bsp_btn_t btn)
{
    switch (btn) {
    case BSP_BTN_UP:   return "UP";
    case BSP_BTN_DOWN: return "DOWN";
    case BSP_BTN_OK:   return "OK";
    default:           return "?";
    }
}

static const char *event_name(bsp_btn_ev_t ev)
{
    switch (ev) {
    case BSP_BTN_PRESS:   return "press";
    case BSP_BTN_CLICK:   return "click";
    case BSP_BTN_DOUBLE:  return "double";
    case BSP_BTN_LONG:    return "long";
    case BSP_BTN_RELEASE: return "release";
    default:              return "?";
    }
}

// Runs on the shared esp_timer task: copied into the queue and nothing else.
static void on_key(bsp_btn_t btn, bsp_btn_ev_t ev, void *user)
{
    (void)user;
    const input_t input = { .btn = btn, .ev = ev };
    if (s_queue != NULL) {
        (void)xQueueSend(s_queue, &input, 0);
    }
}

static void build_ui(void)
{
    lv_obj_t *scr = lv_obj_create(NULL);
    lv_obj_set_style_bg_color(scr, lv_color_hex(0xF2EDE4), 0);
    lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);

    lv_obj_t *title = lv_label_create(scr);
    lv_label_set_text(title, "EXPERIMENT");
    lv_obj_align(title, LV_ALIGN_TOP_MID, 0, 24);

    s_label = lv_label_create(scr);
    lv_label_set_text(s_label, "press any key");
    lv_obj_align(s_label, LV_ALIGN_CENTER, 0, 0);

    lv_screen_load(scr);
}

static void ui_task(void *arg)
{
    (void)arg;
    input_t input;
    for (;;) {
        if (xQueueReceive(s_queue, &input, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        // This is not the LVGL task, so every lv_* call needs the lock.
        if (!bsp_lvgl_lock(500)) {
            continue;
        }
        lv_label_set_text_fmt(s_label, "%s %s", key_name(input.btn), event_name(input.ev));
        bsp_lvgl_unlock();

        // Long OK is the conventional "back / settings" gesture on this device.
        if (input.btn == BSP_BTN_OK && input.ev == BSP_BTN_LONG) {
            ESP_LOGI(TAG, "long OK: replace this with the experiment action");
        }
    }
}

void app_main(void)
{
    if (bsp_display_init() != ESP_OK || bsp_lvgl_init() == NULL) {
        ESP_LOGE(TAG, "display or LVGL init failed, experiment aborted");
        return;
    }
    bsp_display_backlight(80);

    s_queue = xQueueCreate(8, sizeof(input_t));
    if (s_queue == NULL) {
        ESP_LOGE(TAG, "input queue allocation failed");
        return;
    }
    if (bsp_button_init(on_key, NULL) != ESP_OK) {
        ESP_LOGE(TAG, "button init failed");
        return;
    }
    if (xTaskCreate(ui_task, "exp_ui", 4096, NULL, 5, NULL) != pdPASS) {
        ESP_LOGE(TAG, "UI task creation failed");
        return;
    }
    if (bsp_lvgl_lock(1000)) {
        build_ui();
        bsp_lvgl_unlock();
    }

    ESP_LOGI(TAG, "ready");
}
