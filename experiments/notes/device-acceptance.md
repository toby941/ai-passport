English · [简体中文](device-acceptance.zh_CN.md)

# Device acceptance record

Evidence gathered on the real board. Each entry names the exact image, so a
regression can be compared against a known-good flash.

Environment: Windows 10 (10.0.26100), ESP-IDF v5.5.3 at `D:\esp`, esptool 4.14.0,
board on USB-Serial/JTAG (`303A:1001`).

## Image A - upstream baseline

| Field | Value |
| --- | --- |
| File | `build/FoloToy-AI-Passport-full.bin` |
| Size | 1,590,880 bytes |
| SHA-256 | `7a4222d0492d38afe9591168fbf8010e14ef3fd512491976958572cd612538c0` |
| Archive | `build/firmware/7a4222d0.../` (verify: PASS) |
| Write | `0x0`, merged image, esptool self-check PASS |

Observed:

- Boot log: I2C finds ES8311 (0x18) and CW2017 (0x63); display 240x320; LVGL task;
  buttons; audio ready; battery `SOC=100% 4180 mV`; `Display=1 Button=1 Audio=1 Battery=1`.
- Screen shows the test menu; UP/DOWN move the selection, OK enters, long OK exits.
- Battery page matches the log reading.
- Audio: OK plays the 1 kHz tone; UP records 3 s and plays the clip back audibly.
- Wi-Fi: OK scans and lists nearby access points.
- BLE: OK starts advertising; `FoloPassport` is visible from a phone.
- Low power: light sleep wakes on its 2 s timer; deep sleep wakes on a key press and
  the application restarts.

Result: PASS for every baseline hardware capability.

## Image B - experiment 001 (voice bridge, echo host)

| Field | Value |
| --- | --- |
| File | `experiments/001-dsh-voice/build/dsh-voice-full.bin` |
| Size | 1,355,280 bytes |
| SHA-256 | `7f79cbd09e14a22d...` (full value in the build log) |
| Write | `0x0`, merged image, esptool self-check PASS |

Observed with `python bridge.py --echo` (fake STT and fake answer, so the wire is
tested without a model or API key):

- Device joins a WPA2-Personal hotspot and connects to port 8765; the host logs
  `hello` with `proto: 1`, `fw: 001-dsh-voice`, `rate: 16000`.
- Push-to-talk uploads exactly the recorded length: 3.0 s -> 96,000 bytes,
  3.6 s -> 115,200 bytes, 9.6 s -> 307,200 bytes. No dropped chunks over Wi-Fi.
- The host renders the answer and sends a full 38,400-byte page; the device paints
  it with correct Chinese text, no colour inversion, no tearing.
- Paging: a 9.6 s clip produced 5 pages; UP/DOWN requested pages 1..5 in order and
  stopped at both ends instead of wrapping. The user confirmed the display is correct.

Result: PASS for the wire, the layout and the panel path.

## Not verified

- Real speech recognition and a real DSH answer: `faster-whisper` and
  `deepseek-harness-sdk` could not be installed here because the corporate proxy
  answers PyPI with `407 Proxy Authentication Required`.
- Audio playback of a DSH answer (TTS) - not implemented yet.
- Long recordings beyond 30 s are truncated by the host by design and were not
  exercised.
