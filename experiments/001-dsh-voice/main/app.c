// Entry point and state machine for the DSH voice bridge.
//
// Flow: hold OK to talk -> audio task streams 100 ms PCM chunks -> release sends
// rec_end -> host answers with bitmap pages -> UP/DOWN page through them, a short
// OK returns to the status screen.
#include <stdio.h>
#include <string.h>

#include "app_config.h"
#include "bsp_audio.h"
#include "bsp_button.h"
#include "bsp_display.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "link.h"
#include "ui.h"
#include "wifi_sta.h"

static const char *TAG = "app";

#define INPUT_QUEUE_DEPTH 8
#define APP_TASK_STACK 5120
#define APP_TASK_PRIORITY 5
#define AUDIO_TASK_STACK 4096
#define AUDIO_TASK_PRIORITY 6
#define LINK_RETRY_MS 3000
#define WIFI_RETRY_MS 10000

typedef enum {
    ST_CONNECTING,
    ST_READY,
    ST_RECORDING,
    ST_THINKING,
    ST_ANSWER,
    ST_ERROR,
} app_state_t;

typedef struct {
    bsp_btn_t btn;
    bsp_btn_ev_t ev;
} input_t;

static QueueHandle_t s_input;
static SemaphoreHandle_t s_lock;
static volatile app_state_t s_state = ST_CONNECTING;
static volatile bool s_recording;
static volatile uint32_t s_rec_bytes;
static int s_page;
static int s_page_count;
static int64_t s_last_link_attempt_ms;
static int64_t s_last_wifi_attempt_ms;

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

// ---------------------------------------------------------------------------
// Recording
// ---------------------------------------------------------------------------

static void start_recording(void)
{
    if (xSemaphoreTake(s_lock, pdMS_TO_TICKS(200)) != pdTRUE) {
        return;
    }
    const bool allowed = s_state == ST_READY && link_connected() && !s_recording;
    if (allowed) {
        s_rec_bytes = 0;
        s_recording = true;
        s_state = ST_RECORDING;
    }
    xSemaphoreGive(s_lock);
    if (!allowed) {
        return;
    }
    ESP_LOGI(TAG, "recording started");
    ui_show_status("LISTENING", "RELEASE OK TO SEND");
}

// Safe from both the app task (key release) and the audio task (duration cap).
static void stop_recording(void)
{
    if (xSemaphoreTake(s_lock, pdMS_TO_TICKS(200)) != pdTRUE) {
        return;
    }
    if (!s_recording) {
        xSemaphoreGive(s_lock);
        return;
    }
    s_recording = false;
    const uint32_t bytes = s_rec_bytes;
    s_state = ST_THINKING;
    xSemaphoreGive(s_lock);

    char message[48];
    snprintf(message, sizeof(message), "{\"t\":\"rec_end\",\"bytes\":%u}", (unsigned)bytes);
    if (link_send_json(message) != ESP_OK) {
        ESP_LOGW(TAG, "could not send rec_end");
    }
    ESP_LOGI(TAG, "recording stopped after %u bytes (%.1f s)", (unsigned)bytes,
             (double)bytes / 2.0 / EXP_AUDIO_RATE);
    ui_show_status("THINKING", "WAITING FOR DSH");
}

static void audio_task(void *arg)
{
    (void)arg;
    static int16_t chunk[EXP_CHUNK_BYTES / 2];
    for (;;) {
        if (!s_recording) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
        if (bsp_audio_read(chunk, sizeof(chunk)) != ESP_OK) {
            ESP_LOGW(TAG, "audio read failed");
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        if (!s_recording) {
            // Released while the read was in flight; this chunk is dropped.
            continue;
        }
        if (link_send_pcm(chunk, sizeof(chunk)) != ESP_OK) {
            ESP_LOGW(TAG, "upload failed, stopping recording");
            stop_recording();
            continue;
        }
        s_rec_bytes += sizeof(chunk);
        if (s_rec_bytes >= (uint32_t)EXP_MAX_RECORD_MS * EXP_AUDIO_RATE * 2 / 1000) {
            ESP_LOGW(TAG, "recording hit the %d ms cap", EXP_MAX_RECORD_MS);
            stop_recording();
        }
    }
}

// ---------------------------------------------------------------------------
// Link callbacks (run in the link receive task)
// ---------------------------------------------------------------------------

static void on_status(const char *text, void *ctx)
{
    (void)ctx;
    if (strcmp(text, "ready") == 0) {
        s_state = ST_READY;
        ui_show_status("READY", "HOLD OK TO TALK");
    } else if (strcmp(text, "thinking") == 0) {
        s_state = ST_THINKING;
        ui_show_status("THINKING", "WAITING FOR DSH");
    }
}

static void on_error(const char *text, void *ctx)
{
    (void)ctx;
    s_state = ST_ERROR;
    ESP_LOGW(TAG, "host error: %s", text);
    ui_show_error(text);
}

static void on_image_begin(uint16_t width, uint16_t height, uint8_t page, uint16_t pages, void *ctx)
{
    (void)ctx;
    s_state = ST_ANSWER;
    s_page = page;
    s_page_count = pages;
    ui_begin_answer(width, height, page, pages);
}

static void on_image_strip(int y, const uint8_t *i4, int rows, void *ctx)
{
    (void)ctx;
    ui_draw_strip(y, i4, rows);
}

static void on_disconnect(void *ctx)
{
    (void)ctx;
    s_state = ST_CONNECTING;
    ui_show_status("OFFLINE", "RECONNECTING TO PC");
    ESP_LOGW(TAG, "link lost");
}

static const link_callbacks_t CALLBACKS = {
    .on_status = on_status,
    .on_error = on_error,
    .on_image_begin = on_image_begin,
    .on_image_strip = on_image_strip,
    .on_disconnect = on_disconnect,
};

// ---------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------

static void on_key(bsp_btn_t btn, bsp_btn_ev_t ev, void *user)
{
    (void)user;
    if (s_input == NULL) {
        return;
    }
    const input_t input = { .btn = btn, .ev = ev };
    (void)xQueueSend(s_input, &input, 0);
}

static void handle_page(int delta)
{
    if (s_state != ST_ANSWER || s_page_count <= 0) {
        return;
    }
    const int next = s_page + delta;
    if (next < 0 || next >= s_page_count) {
        return;
    }
    s_page = next;
    (void)link_request_page(next);
}

static void process_input(const input_t *input)
{
    if (input->btn == BSP_BTN_OK) {
        if (input->ev == BSP_BTN_PRESS) {
            start_recording();
        } else if (input->ev == BSP_BTN_RELEASE) {
            stop_recording();
        } else if (input->ev == BSP_BTN_CLICK && s_state == ST_ANSWER) {
            s_state = ST_READY;
            ui_show_status("READY", "HOLD OK TO TALK");
        }
        return;
    }
    if (input->ev != BSP_BTN_CLICK) {
        return;
    }
    if (input->btn == BSP_BTN_UP) {
        handle_page(-1);
    } else if (input->btn == BSP_BTN_DOWN) {
        handle_page(+1);
    }
}

// ---------------------------------------------------------------------------
// Connection maintenance
// ---------------------------------------------------------------------------

static void keep_alive(void)
{
    const int64_t now = now_ms();
    if (!wifi_sta_connected()) {
        if (now - s_last_wifi_attempt_ms < WIFI_RETRY_MS) {
            return;
        }
        s_last_wifi_attempt_ms = now;
        ui_show_status("WIFI", "REJOINING NETWORK");
        if (wifi_sta_connect(EXP_WIFI_SSID, EXP_WIFI_PASSWORD, 15000) != ESP_OK) {
            ui_show_status("WIFI FAILED", "CHECK main/secrets.h");
        }
        return;
    }
    if (link_connected()) {
        return;
    }
    if (now - s_last_link_attempt_ms < LINK_RETRY_MS) {
        return;
    }
    s_last_link_attempt_ms = now;
    if (s_state != ST_CONNECTING) {
        s_state = ST_CONNECTING;
        ui_show_status("LINK", "CONNECTING TO PC");
    }
    if (link_connect(EXP_HOST_IP, EXP_HOST_PORT, &CALLBACKS, NULL) != ESP_OK) {
        ESP_LOGW(TAG, "bridge unreachable, retrying in %d ms", LINK_RETRY_MS);
    }
}

static void app_task(void *arg)
{
    (void)arg;
    ui_show_status("WIFI", "JOINING NETWORK");
    s_last_wifi_attempt_ms = now_ms();
    if (wifi_sta_connect(EXP_WIFI_SSID, EXP_WIFI_PASSWORD, 15000) != ESP_OK) {
        ui_show_status("WIFI FAILED", "CHECK main/secrets.h");
    } else {
        s_last_link_attempt_ms = now_ms();
        ui_show_status("LINK", "CONNECTING TO PC");
        if (link_connect(EXP_HOST_IP, EXP_HOST_PORT, &CALLBACKS, NULL) != ESP_OK) {
            ESP_LOGW(TAG, "bridge unreachable at %s:%d", EXP_HOST_IP, EXP_HOST_PORT);
        }
    }

    input_t input;
    for (;;) {
        if (xQueueReceive(s_input, &input, pdMS_TO_TICKS(500)) == pdTRUE) {
            process_input(&input);
        }
        keep_alive();
    }
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

void app_main(void)
{
    ESP_LOGI(TAG, "001-dsh-voice starting");

    if (bsp_display_init() != ESP_OK || bsp_lvgl_init() == NULL) {
        ESP_LOGE(TAG, "display init failed, cannot continue");
        return;
    }
    bsp_display_backlight(85);
    ui_init();
    ui_show_status("BOOT", "PREPARING AUDIO");

    s_lock = xSemaphoreCreateMutex();
    s_input = xQueueCreate(INPUT_QUEUE_DEPTH, sizeof(input_t));
    if (s_lock == NULL || s_input == NULL) {
        ESP_LOGE(TAG, "synchronisation allocation failed");
        ui_show_error("OUT OF MEMORY");
        return;
    }

    esp_err_t err = bsp_audio_init();
    if (err == ESP_OK) {
        err = bsp_audio_set_format(EXP_AUDIO_RATE, EXP_AUDIO_BITS, EXP_AUDIO_CHANNELS);
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "audio init failed: %s", esp_err_to_name(err));
        ui_show_error("AUDIO INIT FAILED");
        return;
    }
    bsp_audio_set_volume(85);

    if (bsp_button_init(on_key, NULL) != ESP_OK) {
        ESP_LOGE(TAG, "button init failed");
        ui_show_error("BUTTON INIT FAILED");
        return;
    }

    if (xTaskCreate(audio_task, "audio_tx", AUDIO_TASK_STACK, NULL, AUDIO_TASK_PRIORITY, NULL) != pdPASS) {
        ESP_LOGE(TAG, "audio task creation failed");
        ui_show_error("TASK FAILED");
        return;
    }
    if (xTaskCreate(app_task, "app", APP_TASK_STACK, NULL, APP_TASK_PRIORITY, NULL) != pdPASS) {
        ESP_LOGE(TAG, "app task creation failed");
        ui_show_error("TASK FAILED");
        return;
    }
    ESP_LOGI(TAG, "boot complete");
}
