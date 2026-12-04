English · [简体中文](README.zh_CN.md)

# 001 - DSH voice bridge

Hold OK on the passport, speak, release: the clip goes over Wi-Fi to a PC bridge,
local faster-whisper turns it into text, a dedicated DeepSeek Harness instance
answers, and the answer appears on the 240x320 screen as paginated gray pages.

```text
AI Passport                    PC bridge (Python)                DSH
+--------------+   Wi-Fi/TCP   +---------------------+   Python SDK   +-----------+
| hold OK: mic | --- PCM --->  | faster-whisper STT  | -------------> | harness   |
| 240x320 page | <-- I4 -----  | Pillow layout + DSH | <------------- |  .run()   |
+--------------+               +---------------------+                +-----------+
```

Chinese text is rendered on the host, not on the device: the board has no CJK
font and no PSRAM for a framebuffer, so it receives one 4-bit gray page per screen
(38,400 bytes, streamed as 16 strips of 2,400 bytes). Wire format:
[notes/protocol.md](notes/protocol.md).

## Why this shape

| Decision | Reason |
| --- | --- |
| Wi-Fi + TCP, not BLE | raw 16 kHz PCM is 32 KB/s; BLE measured around 3 KB/s on this board |
| push-to-talk, no VAD | three keys, no touch, no on-device model: hold to talk is the cheapest reliable gate |
| host-side rendering | correct Chinese typography, Markdown structure, and zero font flash cost |
| raw panel blits, not LVGL images | one 9,600-byte strip buffer instead of a 153,600-byte RGB565 frame |

## Requirements

- ESP-IDF 5.5.3 for the firmware
- Python 3.10+ on the PC, same LAN as the device
- `DEEPSEEK_API_KEY` for the SDK profile (a DeepSeek-compatible endpoint)

## Host setup

```powershell
cd experiments/001-dsh-voice/host
python -m pip install -r requirements.txt
$env:DEEPSEEK_API_KEY = "sk-..."
python bridge.py --dsh-home C:/work/dsh-voice --workspace C:/work/scratch
```

`--echo` needs neither the model nor the SDK: it fakes STT and the answer so the
whole wire can be exercised first.

```powershell
python bridge.py --echo
python tests/test_host.py
python tests/test_loopback.py
```

## Device setup

```powershell
# 1. credentials stay out of git
Copy-Item main/secrets.h.example main/secrets.h
# 2. fill in SSID, password, and the PC's LAN address, then build
idf.py -C experiments/001-dsh-voice build
idf.py -C experiments/001-dsh-voice -p COM5 flash monitor
```

`main/secrets.h` is gitignored. Without it the firmware still builds and shows
`WIFI FAILED`.

## Controls

| Key | Gesture | Action |
| --- | --- | --- |
| OK | hold (in READY) | record; release to send |
| OK | click (in ANSWER) | back to the status screen |
| UP | click (in ANSWER) | previous page |
| DOWN | click (in ANSWER) | next page |

Long OK is not used: it fires 500 ms into a push-to-talk hold, so the button is
driven by press/release instead.

## Bring-up order

Run these in order; each stage isolates one variable.

1. **Wire only** — host `--echo`, device flashed. Hold OK, speak 2 s, release.
   Expect `THINKING`, then an answer page you can page through. No model, no key.
2. **Real STT** — host `--stt-only`. The transcript comes back as the "answer", so
   recognition quality and Chinese layout are checked together, still without a
   key. The console `asr 0.8s -> "..."` line shows what was heard.
3. **Real DSH** — set `DEEPSEEK_API_KEY` and drop both flags. Ask something short.
   Expect `asr ... -> answer ..., N page(s)` in the console and pages on screen.

## Device acceptance

Record the result of each item on the real board.

- [ ] Status screen appears and is readable; no white screen, no stale demo menu.
- [ ] `READY` appears once Wi-Fi and the bridge connect.
- [ ] Holding OK shows `LISTENING`; releasing shows `THINKING`.
- [ ] A stray tap produces `READY` again, not an error.
- [ ] An answer page fills the panel, is not cut off, and the page counter matches.
- [ ] UP/DOWN change pages; the first and last page clamp instead of wrapping.
- [ ] A short OK returns to `READY`; holding OK then starts a new question.
- [ ] Killing the host shows `OFFLINE` and the device reconnects within ~3 s.
- [ ] 10 minutes of repeated questions: no watchdog reset, no heap allocation
      failure, no growing free-heap decline.

## Known risks

| Risk | Symptom | What to check first |
| --- | --- | --- |
| Wi-Fi TX bursts starve I2S reads | crackle or dropped words in the transcript | raise `EXP_CHUNK_MS`, or record without streaming and upload after release |
| LVGL repaint beats the first strip | first page flashes white then appears | `UI_QUIESCE_MS` in `main/ui.c` |
| SPI byte order | gray levels look wrong or inverted | the `swap_bytes` reasoning in `main/ui.c` |
| Heap exhaustion | page never appears, `strip blit` warnings | NimBLE is already off in `sdkconfig.defaults` |
| Long answers | wait feels dead for many seconds | keep the short-answer system prompt, or stream status later |

## Status

- Host side: compiled, unit tested (18 cases) and exercised end to end over a real
  socket with `--echo`.
- Firmware: builds clean with ESP-IDF v5.5.3 - zero warnings, image 1,290,736 bytes,
  DRAM 145,032 of 321,296 bytes (45%), 85% of the 7.9 MB app partition free.
- Firmware on a board: **never run**. Every item in the acceptance list above is
  unverified; only the compile stage is proven.
