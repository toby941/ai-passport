// TCP link to the PC bridge.
//
// Framing (see notes/protocol.md): 1 byte type, 4 bytes little-endian length,
// then the payload. The receive task owns the socket read side, so answers are
// parsed and handed to UI callbacks while the audio task keeps writing.
#include "link.h"

#include <errno.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "app_config.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

static const char *TAG = "link";

#define LINK_TYPE_JSON 1
#define LINK_TYPE_PCM 2
#define LINK_TYPE_IMAGE 3

#define LINK_HEADER_BYTES 5
// struct "<HHBBH" from protocol.py: width, height, format, page, page_count.
#define LINK_IMAGE_HEADER_BYTES 8
#define LINK_MAX_FRAME (256 * 1024)
#define LINK_TEXT_MAX 512
#define LINK_RX_STACK 4096
#define LINK_RX_PRIORITY 5

static int s_sock = -1;
static SemaphoreHandle_t s_tx_lock;
static TaskHandle_t s_rx_task;
static volatile bool s_connected;
static link_callbacks_t s_callbacks;
static void *s_ctx;

// ---------------------------------------------------------------------------
// Sending
// ---------------------------------------------------------------------------

static bool send_all(const uint8_t *data, size_t length)
{
    size_t sent = 0;
    while (sent < length) {
        const int result = send(s_sock, data + sent, length - sent, 0);
        if (result < 0) {
            ESP_LOGW(TAG, "send failed: errno %d", errno);
            return false;
        }
        sent += (size_t)result;
    }
    return true;
}

static esp_err_t send_frame(uint8_t type, const uint8_t *payload, size_t length)
{
    if (!s_connected || s_sock < 0) {
        return ESP_ERR_INVALID_STATE;
    }
    if (length > LINK_MAX_FRAME) {
        return ESP_ERR_INVALID_SIZE;
    }
    const uint8_t header[LINK_HEADER_BYTES] = {
        type,
        (uint8_t)(length & 0xFF),
        (uint8_t)((length >> 8) & 0xFF),
        (uint8_t)((length >> 16) & 0xFF),
        (uint8_t)((length >> 24) & 0xFF),
    };

    if (s_tx_lock == NULL || xSemaphoreTake(s_tx_lock, pdMS_TO_TICKS(2000)) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }
    const bool ok = send_all(header, sizeof(header)) && send_all(payload, length);
    xSemaphoreGive(s_tx_lock);
    if (!ok) {
        s_connected = false;
        return ESP_FAIL;
    }
    return ESP_OK;
}

esp_err_t link_send_json(const char *json)
{
    if (json == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    return send_frame(LINK_TYPE_JSON, (const uint8_t *)json, strlen(json));
}

esp_err_t link_send_pcm(const void *pcm, size_t bytes)
{
    return send_frame(LINK_TYPE_PCM, (const uint8_t *)pcm, bytes);
}

esp_err_t link_request_page(int page)
{
    char message[48];
    snprintf(message, sizeof(message), "{\"t\":\"page\",\"n\":%d}", page);
    return link_send_json(message);
}

bool link_connected(void)
{
    return s_connected;
}

// ---------------------------------------------------------------------------
// Receiving
// ---------------------------------------------------------------------------

static bool recv_all(uint8_t *data, size_t length)
{
    size_t got = 0;
    while (got < length) {
        const int result = recv(s_sock, data + got, length - got, 0);
        if (result <= 0) {
            if (result < 0) {
                ESP_LOGW(TAG, "recv failed: errno %d", errno);
            }
            return false;
        }
        got += (size_t)result;
    }
    return true;
}

// Extracts a flat string field from the compact JSON the bridge emits. The
// protocol never nests objects, so this avoids pulling a JSON parser into the
// firmware; escaped quotes inside values are not supported.
static bool extract_string(const char *json, const char *key, char *out, size_t capacity)
{
    char pattern[32];
    snprintf(pattern, sizeof(pattern), "\"%s\":\"", key);
    const char *start = strstr(json, pattern);
    if (start == NULL) {
        return false;
    }
    start += strlen(pattern);
    size_t index = 0;
    while (start[index] != '\0' && start[index] != '"' && index + 1 < capacity) {
        out[index] = start[index];
        index++;
    }
    out[index] = '\0';
    return true;
}

static void dispatch_json(const char *json)
{
    char type[24];
    if (!extract_string(json, "t", type, sizeof(type))) {
        return;
    }
    char text[LINK_TEXT_MAX];
    if (strcmp(type, "status") == 0) {
        if (extract_string(json, "text", text, sizeof(text)) && s_callbacks.on_status != NULL) {
            s_callbacks.on_status(text, s_ctx);
        }
    } else if (strcmp(type, "error") == 0) {
        if (extract_string(json, "text", text, sizeof(text)) && s_callbacks.on_error != NULL) {
            s_callbacks.on_error(text, s_ctx);
        }
    }
}

// Streams one bitmap frame straight into strips, so the device never holds a
// full 38,400-byte page: only one 2,400-byte strip at a time.
static bool handle_image(uint32_t frame_length)
{
    uint8_t header[LINK_IMAGE_HEADER_BYTES];
    if (frame_length < LINK_IMAGE_HEADER_BYTES || !recv_all(header, sizeof(header))) {
        return false;
    }
    const uint16_t width = (uint16_t)(header[0] | (header[1] << 8));
    const uint16_t height = (uint16_t)(header[2] | (header[3] << 8));
    const uint8_t format = header[4];
    const uint8_t page = header[5];
    const uint16_t pages = (uint16_t)(header[6] | (header[7] << 8));

    const uint32_t expected = (uint32_t)width * height / 2;
    if (width != EXP_PANEL_W || height != EXP_PANEL_H || format != 4 ||
        frame_length != LINK_IMAGE_HEADER_BYTES + expected) {
        ESP_LOGE(TAG, "bad image frame: %ux%u fmt=%u len=%u", width, height, format,
                 (unsigned)frame_length);
        return false;
    }

    if (s_callbacks.on_image_begin != NULL) {
        s_callbacks.on_image_begin(width, height, page, pages, s_ctx);
    }

    static uint8_t strip[EXP_I4_STRIP_BYTES];
    for (int y = 0; y < EXP_PANEL_H; y += EXP_STRIP_ROWS) {
        if (!recv_all(strip, sizeof(strip))) {
            return false;
        }
        if (s_callbacks.on_image_strip != NULL) {
            s_callbacks.on_image_strip(y, strip, EXP_STRIP_ROWS, s_ctx);
        }
    }
    return true;
}

static void rx_task(void *arg)
{
    (void)arg;
    uint8_t header[LINK_HEADER_BYTES];
    static uint8_t text[LINK_TEXT_MAX];

    while (s_connected && recv_all(header, sizeof(header))) {
        const uint8_t type = header[0];
        const uint32_t length = (uint32_t)header[1] | ((uint32_t)header[2] << 8) |
                                ((uint32_t)header[3] << 16) | ((uint32_t)header[4] << 24);
        if (length > LINK_MAX_FRAME) {
            ESP_LOGE(TAG, "frame too large: %u", (unsigned)length);
            break;
        }
        if (type == LINK_TYPE_JSON) {
            const size_t keep = length < sizeof(text) - 1 ? length : sizeof(text) - 1;
            if (!recv_all(text, keep)) {
                break;
            }
            text[keep] = '\0';
            if (keep < length) {
                uint8_t scrap[64];
                uint32_t left = length - (uint32_t)keep;
                while (left > 0) {
                    const size_t piece = left < sizeof(scrap) ? left : sizeof(scrap);
                    if (!recv_all(scrap, piece)) {
                        return;
                    }
                    left -= (uint32_t)piece;
                }
            }
            dispatch_json((const char *)text);
        } else if (type == LINK_TYPE_IMAGE) {
            if (!handle_image(length)) {
                break;
            }
        } else {
            uint8_t scrap[64];
            uint32_t left = length;
            while (left > 0) {
                const size_t piece = left < sizeof(scrap) ? left : sizeof(scrap);
                if (!recv_all(scrap, piece)) {
                    return;
                }
                left -= (uint32_t)piece;
            }
        }
    }

    s_connected = false;
    if (s_callbacks.on_disconnect != NULL) {
        s_callbacks.on_disconnect(s_ctx);
    }
    s_rx_task = NULL;
    vTaskDelete(NULL);
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

esp_err_t link_connect(const char *host, uint16_t port, const link_callbacks_t *callbacks,
                       void *ctx)
{
    if (host == NULL || callbacks == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    if (s_connected) {
        return ESP_OK;
    }
    if (s_rx_task != NULL) {
        // The previous receive task is still unwinding; retry on the next pass.
        return ESP_ERR_INVALID_STATE;
    }
    if (s_tx_lock == NULL) {
        s_tx_lock = xSemaphoreCreateMutex();
        if (s_tx_lock == NULL) {
            return ESP_ERR_NO_MEM;
        }
    }

    struct sockaddr_in destination = { 0 };
    destination.sin_family = AF_INET;
    destination.sin_port = htons(port);
    if (inet_pton(AF_INET, host, &destination.sin_addr) != 1) {
        ESP_LOGE(TAG, "bad host address: %s", host);
        return ESP_ERR_INVALID_ARG;
    }

    const int sock = socket(AF_INET, SOCK_STREAM, IPPROTO_IP);
    if (sock < 0) {
        ESP_LOGE(TAG, "socket failed: errno %d", errno);
        return ESP_FAIL;
    }
    const int nodelay = 1;
    setsockopt(sock, IPPROTO_TCP, TCP_NODELAY, &nodelay, sizeof(nodelay));

    if (connect(sock, (struct sockaddr *)&destination, sizeof(destination)) != 0) {
        ESP_LOGW(TAG, "connect %s:%u failed: errno %d", host, (unsigned)port, errno);
        close(sock);
        return ESP_FAIL;
    }

    s_sock = sock;
    s_connected = true;
    s_callbacks = *callbacks;
    s_ctx = ctx;

    if (xTaskCreate(rx_task, "link_rx", LINK_RX_STACK, NULL, LINK_RX_PRIORITY, &s_rx_task) != pdPASS) {
        s_connected = false;
        close(s_sock);
        s_sock = -1;
        s_rx_task = NULL;
        return ESP_ERR_NO_MEM;
    }

    char hello[96];
    snprintf(hello, sizeof(hello), "{\"t\":\"hello\",\"proto\":1,\"fw\":\"001-dsh-voice\",\"rate\":%d}",
             EXP_AUDIO_RATE);
    (void)link_send_json(hello);
    ESP_LOGI(TAG, "connected to %s:%u", host, (unsigned)port);
    return ESP_OK;
}

void link_disconnect(void)
{
    if (!s_connected && s_sock < 0) {
        return;
    }
    s_connected = false;
    if (s_sock >= 0) {
        // Closing the socket makes the receiver's recv() return and unwind.
        shutdown(s_sock, SHUT_RDWR);
        close(s_sock);
        s_sock = -1;
    }
    ESP_LOGI(TAG, "disconnected");
}
