// Minimal Wi-Fi STA join for the voice bridge experiment.
#pragma once

#include <stdbool.h>

#include "esp_err.h"

// Joins the given AP and returns once an IP address is assigned.
// timeout_ms bounds the whole join; on timeout the radio stays started so a
// later call can retry without re-initialising the stack.
esp_err_t wifi_sta_connect(const char *ssid, const char *password, int timeout_ms);

// True while an IP address is assigned.
bool wifi_sta_connected(void);
