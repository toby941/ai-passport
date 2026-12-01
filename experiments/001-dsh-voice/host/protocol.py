"""Wire protocol for the AI Passport <-> DSH voice bridge.

Both ends speak the same framing so the device stays dumb and the host owns all
text layout:

    +--------+------------------+------------------+
    | type:1 | length:4 (LE)    | payload: length  |
    +--------+------------------+------------------+

Frame types:
    1  JSON control message (UTF-8)
    2  PCM audio, signed 16-bit little-endian, mono, 16 kHz
    3  Grayscale page bitmap for the 240x320 panel

Image payload:
    struct "<HHBBH"  width, height, format, page_index, page_count
    followed by packed pixels; format 4 means 4 bits per pixel, two pixels per
    byte, high nibble first, values 0..15 indexing a 16-entry gray palette that
    matches LVGL's LV_COLOR_FORMAT_I4.

Device -> host JSON:
    {"t": "hello", "proto": 1, "fw": "001-dsh-voice", "rate": 16000}
    {"t": "rec_end", "bytes": <int>}
    {"t": "page", "n": <int>}          request page n of the current answer

Host -> device JSON:
    {"t": "ready"}
    {"t": "status", "text": "thinking"} status line, ASCII only
    {"t": "error", "text": "..."}
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

TYPE_JSON = 1
TYPE_PCM = 2
TYPE_IMAGE = 3

HEADER = struct.Struct("<BI")
IMAGE_HEADER = struct.Struct("<HHBBH")
MAX_FRAME = 256 * 1024
PROTO_VERSION = 1

SAMPLE_RATE = 16000
CHANNELS = 1
BITS = 16


class ProtocolError(Exception):
    """A frame could not be encoded or decoded."""


def encode_frame(kind: int, payload: bytes) -> bytes:
    if len(payload) > MAX_FRAME:
        raise ProtocolError(f"frame too large: {len(payload)} > {MAX_FRAME}")
    return HEADER.pack(kind, len(payload)) + payload


def encode_json(message: dict[str, Any]) -> bytes:
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return encode_frame(TYPE_JSON, body)


def encode_pcm(pcm: bytes) -> bytes:
    return encode_frame(TYPE_PCM, pcm)


def encode_image(width: int, height: int, fmt: int, page: int, page_count: int, data: bytes) -> bytes:
    if not 0 <= page <= 0xFF:
        raise ProtocolError(f"page index out of range: {page}")
    header = IMAGE_HEADER.pack(width, height, fmt, page, page_count)
    return encode_frame(TYPE_IMAGE, header + data)


def decode_image(payload: bytes) -> tuple[int, int, int, int, int, bytes]:
    if len(payload) < IMAGE_HEADER.size:
        raise ProtocolError("image payload shorter than its header")
    width, height, fmt, page, page_count = IMAGE_HEADER.unpack_from(payload)
    return width, height, fmt, page, page_count, payload[IMAGE_HEADER.size:]


@dataclass(frozen=True)
class Frame:
    kind: int
    payload: bytes

    def as_json(self) -> dict[str, Any]:
        if self.kind != TYPE_JSON:
            raise ProtocolError(f"frame type {self.kind} is not JSON")
        try:
            value = json.loads(self.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ProtocolError(f"invalid JSON frame: {error}") from error
        if not isinstance(value, dict):
            raise ProtocolError("JSON frame must be an object")
        return value


class FrameDecoder:
    """Incremental decoder: feed arbitrary chunks, receive complete frames."""

    def __init__(self, max_frame: int = MAX_FRAME) -> None:
        self._buffer = bytearray()
        self._max_frame = max_frame

    def feed(self, data: bytes) -> list[Frame]:
        self._buffer.extend(data)
        frames: list[Frame] = []
        while len(self._buffer) >= HEADER.size:
            kind, length = HEADER.unpack_from(self._buffer, 0)
            if length > self._max_frame:
                raise ProtocolError(f"declared frame too large: {length} > {self._max_frame}")
            end = HEADER.size + length
            if len(self._buffer) < end:
                break
            frames.append(Frame(kind, bytes(self._buffer[HEADER.size:end])))
            del self._buffer[:end]
        return frames

    @property
    def pending(self) -> int:
        return len(self._buffer)
