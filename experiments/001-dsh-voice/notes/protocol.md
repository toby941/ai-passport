English · [简体中文](protocol.zh_CN.md)

# Voice bridge wire protocol

Version 1. The device is a dumb terminal: it records audio, forwards it, and
paints whatever bitmap the host renders. All text layout, speech recognition and
agent work happen on the PC.

## Transport

Plain TCP over the local network. The device is the client; the host listens
(default port 8765). One device at a time — a reconnect replaces the previous
connection. No TLS: the link carries voice only on a trusted LAN.

## Framing

Every frame is:

| Field | Size | Meaning |
| --- | --- | --- |
| type | 1 byte | 1 JSON, 2 PCM, 3 image |
| length | 4 bytes | payload length, little endian |
| payload | length bytes | type-specific body |

Maximum payload is 256 KiB in both directions; a larger declared length is a
protocol error and the connection must be dropped.

## Message flow

```text
device                                   host
  |  hello (JSON)                          |
  |--------------------------------------->|
  |                               ready (JSON status)
  |<---------------------------------------|
  |  PCM frames while OK is held           |
  |--------------------------------------->|
  |  rec_end (JSON, byte count)            |
  |--------------------------------------->|
  |                        thinking (JSON status)
  |<---------------------------------------|
  |                     image page 0 (binary)
  |<---------------------------------------|
  |  page n (JSON)                         |
  |--------------------------------------->|
  |                     image page n (binary)
  |<---------------------------------------|
```

The device opens with `hello` so the host learns the protocol version before any
audio arrives. Errors are reported as an `error` status; the device returns to
idle and keeps the socket open.

## JSON messages

Device to host:

| `t` | Fields | Meaning |
| --- | --- | --- |
| `hello` | `proto` int, `fw` string, `rate` int | protocol version and audio format |
| `rec_end` | `bytes` int | the press-to-talk recording finished |
| `page` | `n` int | render and send page `n` of the current answer |

Host to device:

| `t` | Fields | Meaning |
| --- | --- | --- |
| `status` | `text` string | `ready`, `thinking`; ASCII only, device font has no CJK |
| `error` | `text` string | human-readable failure, already localized by the host |

`status.text` is deliberately ASCII: the device draws it with the built-in
Montserrat font, which has no Chinese glyphs.

## PCM frames

Signed 16-bit little endian, mono, 16 kHz. One frame carries 100 ms (3,200 bytes)
in the reference firmware. The host accepts any chunking and caps a recording at
30 seconds (960,000 bytes) by dropping the excess.

## Image frames

Payload begins with a header, then packed pixels:

| Field | Size | Meaning |
| --- | --- | --- |
| width | 2 bytes LE | 240 |
| height | 2 bytes LE | 320 |
| format | 1 byte | 4 = 4 bits per pixel grayscale |
| page | 1 byte | zero-based page index |
| page_count | 2 bytes LE | total pages in this answer |
| pixels | rest | 240 * 320 / 2 = 38,400 bytes |

Pixel packing matches LVGL `LV_COLOR_FORMAT_I4`: two pixels per byte, the left
pixel in the high nibble, values 0..15 indexing a 16-entry gray ramp where 0 is
black and 15 is white. The device installs `(value * 17, value * 17, value * 17)`
as the palette.

The device therefore needs exactly one 38,400-byte buffer per visible page and no
font subset, which is why Chinese rendering fits in a board without PSRAM.

## Limits and failure behaviour

| Situation | Expected behaviour |
| --- | --- |
| No `hello` before audio | host still accepts PCM and treats it as a recording |
| Recording longer than 30 s | host truncates and answers the first 30 s |
| Recording shorter than 0.4 s | host treats it as a stray tap: replies `status ready`, no error |
| Empty recording | same as a stray tap |
| Host disconnects mid-answer | device shows `error` and retries the TCP connection |
| Unknown frame type | both ends ignore it and keep the connection |
| Declared length above 256 KiB | receiver drops the connection |

## Versioning

`proto` is incremented only for incompatible framing changes. Adding a JSON
message type or a new image format value is backward compatible: unknown values
must be ignored, not rejected.
