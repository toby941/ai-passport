"""PC-side bridge: AI Passport audio in, DSH answer out as bitmap pages.

    python bridge.py --port 8765 --dsh-home C:/work/dsh-voice --workspace C:/work/scratch

Bring-up without the heavy pieces:

    python bridge.py --echo          # fake STT and fake answer, exercises the wire

Architecture notes:
    - One device connection at a time; a reconnect replaces the previous session.
    - STT, DSH and page rasterisation are blocking, so they run in worker threads
      and never stall the asyncio loop that owns the socket.
    - The answer is paginated once and cached; page requests re-render one page.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Any

import protocol
import render
from dsh_link import DshLink, EchoLink, LinkError, TranscriptLink
from stt import EchoTranscriber, Transcriber, TranscriptionError

LOG = logging.getLogger("dsh-voice")

MAX_RECORDING_BYTES = 16000 * 2 * 30  # 30 s of 16 kHz mono S16
MIN_TAP_BYTES = int(0.4 * 16000) * 2  # below 0.4 s it is a stray tap, not a question
DSH_TIMEOUT_SECONDS = 180.0


class Config:
    def __init__(self, args: argparse.Namespace) -> None:
        self.host: str = args.host
        self.port: int = args.port
        self.echo: bool = args.echo
        self.stt_only: bool = args.stt_only
        self.model_size: str = args.model
        self.language: str = args.language
        self.stt_device: str = args.stt_device
        self.compute_type: str = args.compute_type
        self.dsh_home: str | None = args.dsh_home
        self.workspace: str | None = args.workspace
        self.dsh_profile: str = args.dsh_profile
        self.dsh_model: str = args.dsh_model
        self.dsh_provider: str = args.dsh_provider
        self.system_prompt: str = args.system_prompt


def build_stt(config: Config):
    if config.echo:
        return EchoTranscriber()
    return Transcriber(
        model_size=config.model_size,
        language=config.language,
        device=config.stt_device,
        compute_type=config.compute_type,
    )


def build_link(config: Config):
    if config.echo:
        return EchoLink()
    if config.stt_only:
        return TranscriptLink()
    return DshLink(
        provider=config.dsh_provider,
        model=config.dsh_model,
        dsh_home=config.dsh_home,
        cwd=config.workspace,
        profile=config.dsh_profile,
        system_prompt=config.system_prompt,
    )


class DeviceSession:
    """Serves one AI Passport connection."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                 config: Config, stt, link) -> None:
        self.reader = reader
        self.writer = writer
        self.config = config
        self.stt = stt
        self.link = link
        self.decoder = protocol.FrameDecoder()
        self.pcm = bytearray()
        self.recording = False
        self.pages: list[list[str]] = []
        self.session_id = f"device-{int(time.time())}"
        self.closed = False

    # ---- transport -----------------------------------------------------
    def send(self, payload: bytes) -> None:
        if self.closed:
            return
        self.writer.write(payload)

    async def send_status(self, text: str) -> None:
        self.send(protocol.encode_json({"t": "status", "text": text}))
        await self.writer.drain()

    async def send_error(self, text: str) -> None:
        LOG.warning("reporting error to device: %s", text)
        self.send(protocol.encode_json({"t": "error", "text": text[:200]}))
        await self.writer.drain()

    async def send_page(self, index: int) -> None:
        if not self.pages:
            await self.send_error("no answer to page through")
            return
        index = max(0, min(index, len(self.pages) - 1))
        width, height, pixels = await asyncio.to_thread(render.render_page, self.pages, index)
        self.send(protocol.encode_image(width, height, 4, index, len(self.pages), pixels))
        await self.writer.drain()
        LOG.info("sent page %d/%d (%d bytes)", index + 1, len(self.pages), len(pixels))

    # ---- interaction ---------------------------------------------------
    async def handle_answer(self, pcm: bytes) -> None:
        started = time.monotonic()
        try:
            await self.send_status("thinking")
            text = await asyncio.to_thread(self.stt.transcribe, pcm)
        except TranscriptionError as error:
            await self.send_error(f"语音识别失败：{error}")
            return
        LOG.info("asr %.2fs -> %r", time.monotonic() - started, text)
        if not text:
            await self.send_error("没有听清，请再说一次")
            return

        try:
            answer = await asyncio.wait_for(
                asyncio.to_thread(self.link.ask, text, self.session_id),
                timeout=DSH_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            await self.send_error("DSH 超过 180 秒没有返回")
            return
        except LinkError as error:
            await self.send_error(str(error))
            return

        LOG.info("answer %.2fs, %d chars", time.monotonic() - started, len(answer))
        pages = await asyncio.to_thread(render.layout_answer, answer)
        self.pages = pages
        LOG.info("pagination -> %d page(s)", len(pages))
        await self.send_page(0)

    async def handle_control(self, message: dict[str, Any]) -> None:
        kind = message.get("t")
        if kind == "hello":
            LOG.info("device hello: %s", message)
            await self.send_status("ready")
        elif kind == "rec_end":
            self.recording = False
            pcm = bytes(self.pcm)
            self.pcm.clear()
            LOG.info("recording finished: %d bytes (%.1fs)", len(pcm), len(pcm) / 2 / 16000)
            if len(pcm) < MIN_TAP_BYTES:
                # A stray tap on OK; stay silent instead of flashing an error.
                LOG.info("ignoring a %.2fs tap", len(pcm) / 2 / 16000)
                await self.send_status("ready")
                return
            await self.handle_answer(pcm)
        elif kind == "page":
            await self.send_page(int(message.get("n", 0)))
        else:
            LOG.debug("ignoring control message %r", message)

    async def handle_frame(self, frame: protocol.Frame) -> None:
        if frame.kind == protocol.TYPE_PCM:
            if not self.recording:
                self.recording = True
                self.pcm.clear()
            if len(self.pcm) + len(frame.payload) > MAX_RECORDING_BYTES:
                LOG.warning("recording exceeded the 30 s cap; truncating")
                return
            self.pcm.extend(frame.payload)
        elif frame.kind == protocol.TYPE_JSON:
            await self.handle_control(frame.as_json())
        else:
            LOG.debug("ignoring frame type %d", frame.kind)

    async def run(self) -> None:
        peer = self.writer.get_extra_info("peername")
        LOG.info("device connected: %s", peer)
        try:
            while True:
                chunk = await self.reader.read(4096)
                if not chunk:
                    break
                for frame in self.decoder.feed(chunk):
                    await self.handle_frame(frame)
        except (ConnectionResetError, asyncio.IncompleteReadError):
            LOG.info("device reset the connection")
        except protocol.ProtocolError as error:
            LOG.error("protocol error: %s", error)
        finally:
            self.closed = True
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except (ConnectionError, asyncio.CancelledError):
                pass
            LOG.info("device disconnected: %s", peer)


class Bridge:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.stt = build_stt(config)
        self.link = build_link(config)

    async def serve(self) -> None:
        server = await asyncio.start_server(self._on_client, self.config.host, self.config.port)
        addresses = ", ".join(str(sock.getsockname()) for sock in server.sockets or [])
        LOG.info("listening on %s (echo=%s, stt_only=%s)", addresses, self.config.echo,
                 self.config.stt_only)
        async with server:
            await server.serve_forever()

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        session = DeviceSession(reader, writer, self.config, self.stt, self.link)
        await session.run()

    def close(self) -> None:
        self.link.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Passport to DSH voice bridge")
    parser.add_argument("--host", default="0.0.0.0", help="listen address")
    parser.add_argument("--port", type=int, default=8765, help="listen port")
    parser.add_argument("--echo", action="store_true",
                        help="fake STT and fake answer; exercises the wire only")
    parser.add_argument("--stt-only", action="store_true",
                        help="real STT, transcript echoed as the answer; no SDK, no API key")
    parser.add_argument("--model", default=os.environ.get("DSH_VOICE_WHISPER_MODEL", "small"),
                        help="faster-whisper model size or path")
    parser.add_argument("--language", default="zh", help="spoken language code")
    parser.add_argument("--stt-device", default="cpu", help="faster-whisper device")
    parser.add_argument("--compute-type", default="int8", help="faster-whisper compute type")
    parser.add_argument("--dsh-home", default=os.environ.get("DSH_VOICE_HOME"),
                        help="isolated DSH home for the SDK profile")
    parser.add_argument("--workspace", default=os.environ.get("DSH_VOICE_WORKSPACE"),
                        help="working directory the agent runs in")
    parser.add_argument("--dsh-profile", default="sdk-minimal", help="SDK profile name")
    parser.add_argument("--dsh-model", default=os.environ.get("DSH_VOICE_MODEL", "deepseek-v4-flash"))
    parser.add_argument("--dsh-provider", default="deepseek-official")
    parser.add_argument("--system-prompt", default=(
        "你在一个 240x320 的可穿戴设备上回答用户。"
        "回答必须简短：先给结论，再给不超过三条要点，总长度不超过 200 个汉字。"
        "不要使用 Markdown 表格和多级标题。"
    ))
    parser.add_argument("--verbose", "-v", action="count", default=0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if not (args.echo or args.stt_only):
        missing = [name for name in ("dsh_home", "workspace") if not getattr(args, name)]
        if missing:
            LOG.error("missing --%s (or set DSH_VOICE_HOME / DSH_VOICE_WORKSPACE)",
                      " / --".join(missing))
            return 2
        if not os.environ.get("DEEPSEEK_API_KEY"):
            LOG.warning("DEEPSEEK_API_KEY is unset; the SDK profile will not reach a model")
        Path(args.dsh_home).mkdir(parents=True, exist_ok=True)

    bridge = Bridge(Config(args))
    try:
        asyncio.run(bridge.serve())
    except KeyboardInterrupt:
        LOG.info("interrupted")
    finally:
        bridge.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
