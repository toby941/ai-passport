// Wi-Fi STA join. Kept deliberately small: this experiment needs one AP, no
// provisioning UI, and no persistence — credentials come from secrets.h.
#include "wifi_sta.h"

#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "esp_wifi_default.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "nvs_flash.h"

static const char *TAG = "wifi_sta";

#define BIT_CONNECTED BIT0

static EventGroupHandle_t s_events;
static bool s_netif_ready;
static bool s_wifi_ready;
static bool s_started;
static int s_retries;

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        if (s_events) {
            xEventGroupClearBits(s_events, BIT_CONNECTED);
        }
        // The driver does not retry by itself. Bounded so a wrong password or a
        // sleeping AP does not spin forever; the app task reports the failure.
        if (s_retries++ < 40) {
            esp_wifi_connect();
        } else if (s_retries == 41) {
            ESP_LOGE(TAG, "giving up after 40 reconnect attempts");
        }
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = (const ip_event_got_ip_t *)data;
        ESP_LOGI(TAG, "got ip " IPSTR, IP2STR(&event->ip_info.ip));
        s_retries = 0;
        if (s_events) {
            xEventGroupSetBits(s_events, BIT_CONNECTED);
        }
    }
}

static esp_err_t prepare_stack(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        err = nvs_flash_erase();
        if (err == ESP_OK) {
            err = nvs_flash_init();
        }
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs init failed: %s", esp_err_to_name(err));
        return err;
    }

    if (!s_netif_ready) {
        err = esp_netif_init();
        if (err != ESP_OK) {
            return err;
        }
        err = esp_event_loop_create_default();
        if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
            return err;
        }
        s_netif_ready = true;
    }

    if (!s_wifi_ready) {
        if (esp_netif_create_default_wifi_sta() == NULL) {
            return ESP_ERR_NO_MEM;
        }
        wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
        err = esp_wifi_init(&cfg);
        if (err != ESP_OK) {
            return err;
        }
        err = esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL, NULL);
        if (err != ESP_OK) {
            return err;
        }
        err = esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL, NULL);
        if (err != ESP_OK) {
            return err;
        }
        err = esp_wifi_set_storage(WIFI_STORAGE_RAM);
        if (err != ESP_OK) {
            return err;
        }
        err = esp_wifi_set_mode(WIFI_MODE_STA);
        if (err != ESP_OK) {
            return err;
        }
        s_wifi_ready = true;
    }
    return ESP_OK;
}

esp_err_t wifi_sta_connect(const char *ssid, const char *password, int timeout_ms)
{
    if (ssid == NULL || ssid[0] == '\0') {
        ESP_LOGE(TAG, "no SSID: fill in main/secrets.h (copy secrets.h.example)");
        return ESP_ERR_INVALID_ARG;
    }
    esp_err_t err = prepare_stack();
    if (err != ESP_OK) {
        return err;
    }
    if (s_events == NULL) {
        s_events = xEventGroupCreate();
        if (s_events == NULL) {
            return ESP_ERR_NO_MEM;
        }
    }

    wifi_config_t config = { 0 };
    strncpy((char *)config.sta.ssid, ssid, sizeof(config.sta.ssid) - 1);
    strncpy((char *)config.sta.password, password ? password : "", sizeof(config.sta.password) - 1);
    config.sta.threshold.authmode = (password && password[0]) ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;

    err = esp_wifi_set_config(WIFI_IF_STA, &config);
    if (err != ESP_OK) {
        return err;
    }
    if (!s_started) {
        // esp_wifi_start() is not idempotent across retries; start once and use
        // esp_wifi_connect() for every later attempt.
        err = esp_wifi_start();
        if (err != ESP_OK) {
            return err;
        }
        s_started = true;
    } else {
        esp_wifi_connect();
    }

    ESP_LOGI(TAG, "joining %s", ssid);
    const EventBits_t bits = xEventGroupWaitBits(
        s_events, BIT_CONNECTED, pdFALSE, pdTRUE, pdMS_TO_TICKS(timeout_ms));
    if ((bits & BIT_CONNECTED) != 0) {
        return ESP_OK;
    }
    ESP_LOGE(TAG, "join timed out after %d ms", timeout_ms);
    return ESP_ERR_TIMEOUT;
}

bool wifi_sta_connected(void)
{
    if (s_events == NULL) {
        return false;
    }
    return (xEventGroupGetBits(s_events) & BIT_CONNECTED) != 0;
}
