"""Loopback test: a fake device drives the real bridge over its real socket.

    python tests/test_loopback.py

The bridge runs in this process with --echo (fake STT, fake answer), so the test
covers the asyncio server, framing, pagination and bitmap transfer without any
hardware, model download or SDK install.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import protocol  # noqa: E402
from bridge import Bridge, Config, parse_args  # noqa: E402

TIMEOUT = 10.0


async def read_frame(reader: asyncio.StreamReader) -> protocol.Frame:
    decoder = protocol.FrameDecoder()
    while True:
        chunk = await asyncio.wait_for(reader.read(4096), timeout=TIMEOUT)
        if not chunk:
            raise AssertionError("bridge closed the connection unexpectedly")
        frames = decoder.feed(chunk)
        if frames:
            return frames[0]


async def expect_status(reader, expected: str) -> None:
    frame = await read_frame(reader)
    if frame.kind != protocol.TYPE_JSON:
        raise AssertionError(f"expected a status JSON frame, got type {frame.kind}")
    message = frame.as_json()
    if message.get("t") != "status" or message.get("text") != expected:
        raise AssertionError(f"expected status {expected!r}, got {message!r}")


async def expect_page(reader, expected_page: int) -> int:
    frame = await read_frame(reader)
    if frame.kind != protocol.TYPE_IMAGE:
        raise AssertionError(f"expected an image frame, got type {frame.kind} ({frame.payload[:40]!r})")
    width, height, fmt, page, count, pixels = protocol.decode_image(frame.payload)
    if (width, height) != (240, 320):
        raise AssertionError(f"unexpected panel geometry {width}x{height}")
    if fmt != 4:
        raise AssertionError(f"expected 4-bit grayscale, got format {fmt}")
    if page != expected_page:
        raise AssertionError(f"expected page {expected_page}, got {page}")
    if len(pixels) != 240 * 320 // 2:
        raise AssertionError(f"I4 payload must be 38400 bytes, got {len(pixels)}")
    return count


async def scenario(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    # The device opens the conversation so the host learns the framing version.
    writer.write(protocol.encode_json({"t": "hello", "proto": 1, "fw": "test", "rate": 16000}))
    await writer.drain()
    await expect_status(reader, "ready")
    print("ok   handshake")

    # Half a second of 16 kHz mono S16 silence, split across two frames.
    pcm = b"\x00\x00" * 8000
    writer.write(protocol.encode_pcm(pcm[:16000]))
    writer.write(protocol.encode_pcm(pcm[16000:]))
    writer.write(protocol.encode_json({"t": "rec_end", "bytes": len(pcm)}))
    await writer.drain()

    await expect_status(reader, "thinking")
    print("ok   thinking status")

    page_count = await expect_page(reader, 0)
    if page_count < 1:
        raise AssertionError("answer must produce at least one page")
    print(f"ok   first page streamed ({page_count} page(s))")

    writer.write(protocol.encode_json({"t": "page", "n": 0}))
    await writer.drain()
    await expect_page(reader, 0)
    print("ok   page request honoured")

    writer.close()
    await writer.wait_closed()


async def main() -> int:
    args = parse_args(["--echo"])
    bridge = Bridge(Config(args))
    server = await asyncio.start_server(bridge._on_client, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    print(f"bridge listening on 127.0.0.1:{port}")
    async with server:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            await scenario(reader, writer)
        finally:
            writer.close()
        await asyncio.sleep(0.2)
    bridge.close()
    print("\nloopback passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
