// Compile-time configuration for the DSH voice bridge experiment.
//
// Wi-Fi credentials and the host address never enter the repository: copy
// secrets.h.example to secrets.h next to this file, fill it in, and keep it out
// of git (the experiment's .gitignore already excludes it).
#pragma once

#if defined(__has_include)
#  if __has_include("secrets.h")
#    include "secrets.h"
#  endif
#endif

#ifndef EXP_WIFI_SSID
#  define EXP_WIFI_SSID "CHANGE_ME"
#endif
#ifndef EXP_WIFI_PASSWORD
#  define EXP_WIFI_PASSWORD "CHANGE_ME"
#endif
#ifndef EXP_HOST_IP
#  define EXP_HOST_IP "192.168.1.100"
#endif
#ifndef EXP_HOST_PORT
#  define EXP_HOST_PORT 8765
#endif

// Audio format sent to the host; must match protocol.md and the bridge.
#define EXP_AUDIO_RATE 16000
#define EXP_AUDIO_BITS 16
#define EXP_AUDIO_CHANNELS 1

// One PCM frame per 100 ms: small enough to hide the Wi-Fi TX burst between
// reads, large enough to keep the socket overhead irrelevant.
#define EXP_CHUNK_MS 100
#define EXP_CHUNK_BYTES (EXP_AUDIO_RATE / 1000 * EXP_CHUNK_MS * 2)

// Hard cap so a stuck key cannot stream forever; the host caps at 30 s too.
#define EXP_MAX_RECORD_MS 20000

// Panel geometry and the strip height used for raw bitmap blits.
#define EXP_PANEL_W 240
#define EXP_PANEL_H 320
#define EXP_STRIP_ROWS 20
#define EXP_I4_STRIP_BYTES (EXP_PANEL_W / 2 * EXP_STRIP_ROWS)
