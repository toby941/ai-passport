// TCP link to the PC bridge: framing, sending PCM, and dispatching answers.
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

typedef struct {
    void (*on_status)(const char *text, void *ctx);
    void (*on_error)(const char *text, void *ctx);
    void (*on_image_begin)(uint16_t width, uint16_t height, uint8_t page, uint16_t pages, void *ctx);
    void (*on_image_strip)(int y, const uint8_t *i4, int rows, void *ctx);
    void (*on_disconnect)(void *ctx);
} link_callbacks_t;

// Connects to the bridge and starts the receive task. Blocking, ~seconds.
esp_err_t link_connect(const char *host, uint16_t port, const link_callbacks_t *callbacks, void *ctx);

// Sends one JSON control message (compact form, see notes/protocol.md).
esp_err_t link_send_json(const char *json);

// Sends one PCM frame; safe to call from the audio task.
esp_err_t link_send_pcm(const void *pcm, size_t bytes);

// Asks the host to render and send page `page`.
esp_err_t link_request_page(int page);

void link_disconnect(void);
bool link_connected(void);
