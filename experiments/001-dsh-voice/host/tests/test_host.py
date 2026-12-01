"""Host tests for the bridge protocol and layout helpers.

Runs with the standard library only:

    python tests/test_host.py

Pillow-dependent checks skip themselves when Pillow is absent, so the wire codec
stays testable on a bare Python install.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import protocol  # noqa: E402
import render  # noqa: E402

CASES: list[tuple[str, callable]] = []


def case(function):
    CASES.append((function.__name__, function))
    return function


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


# ---- framing -----------------------------------------------------------

@case
def frames_round_trip():
    payload = protocol.encode_json({"t": "hello", "proto": 1})
    decoder = protocol.FrameDecoder()
    frames = decoder.feed(payload)
    expect(len(frames) == 1, "one complete frame expected")
    expect(frames[0].kind == protocol.TYPE_JSON, "type must survive the round trip")
    expect(frames[0].as_json() == {"t": "hello", "proto": 1}, "JSON must survive")


@case
def decoder_accepts_byte_at_a_time():
    payload = protocol.encode_json({"t": "rec_end", "bytes": 3200})
    decoder = protocol.FrameDecoder()
    produced = []
    for index in range(len(payload)):
        produced.extend(decoder.feed(payload[index:index + 1]))
    expect(len(produced) == 1, "byte-wise feed must still yield exactly one frame")
    expect(decoder.pending == 0, "decoder must not retain bytes after a full frame")


@case
def decoder_splits_a_coalesced_stream():
    stream = protocol.encode_json({"t": "page", "n": 2}) + protocol.encode_pcm(b"\x01\x02" * 8)
    frames = protocol.FrameDecoder().feed(stream)
    expect([frame.kind for frame in frames] == [protocol.TYPE_JSON, protocol.TYPE_PCM],
           f"frame order lost: {[f.kind for f in frames]}")
    expect(len(frames[1].payload) == 16, "PCM length lost")


@case
def decoder_rejects_absurd_length():
    bogus = protocol.HEADER.pack(protocol.TYPE_PCM, protocol.MAX_FRAME + 1)
    try:
        protocol.FrameDecoder().feed(bogus)
    except protocol.ProtocolError:
        return
    raise AssertionError("a declared length above MAX_FRAME must be rejected")


@case
def encoder_refuses_oversized_payload():
    try:
        protocol.encode_pcm(b"\x00" * (protocol.MAX_FRAME + 1))
    except protocol.ProtocolError:
        return
    raise AssertionError("encoder must refuse a payload above MAX_FRAME")


@case
def image_header_round_trip():
    pixels = bytes([0x12] * (240 * 320 // 2))
    frame = protocol.encode_image(240, 320, 4, 3, 7, pixels)
    decoded = protocol.FrameDecoder().feed(frame)
    expect(len(decoded) == 1 and decoded[0].kind == protocol.TYPE_IMAGE, "image frame expected")
    width, height, fmt, page, count, data = protocol.decode_image(decoded[0].payload)
    expect((width, height, fmt, page, count) == (240, 320, 4, 3, 7), "image header fields")
    expect(data == pixels, "image pixels must survive the frame")


@case
def image_decoder_rejects_short_payload():
    try:
        protocol.decode_image(b"\x00\x00")
    except protocol.ProtocolError:
        return
    raise AssertionError("a truncated image payload must be rejected")


# ---- markdown and layout ----------------------------------------------

@case
def markdown_is_flattened_without_losing_words():
    source = (
        "# 设备端回答\n\n"
        "- **要点一**：先给结论\n"
        "- 见 [文档](https://example.com/doc)\n\n"
        "```c\nint main(void) { return 0; }\n```\n"
        "还有 `inline` 代码与 [图片](a.png)。\n"
    )
    cleaned = render.clean_markdown(source)
    expect("#" not in cleaned, f"heading marker leaked: {cleaned!r}")
    expect("**" not in cleaned, "emphasis markers leaked")
    expect("```" not in cleaned, "code fence leaked")
    expect("要点一：先给结论" in cleaned, "bold text must keep its words")
    expect("文档" in cleaned and "https://example.com" not in cleaned,
           "links must keep the label and drop the URL")
    expect("int main(void) { return 0; }" in cleaned, "fenced code body must survive")
    expect("· " in cleaned, "bullets must become a dot")
    expect(cleaned.startswith("设备端回答"), f"unexpected leading line: {cleaned[:16]!r}")


@case
def wrapping_breaks_cjk_without_spaces():
    text = "这是一段没有空格的中文回答用来验证按字符断行是否生效"
    lines = render.wrap_text(text, len, 10)
    expect(all(len(line) <= 10 for line in lines), f"line exceeded width: {[len(l) for l in lines]}")
    expect("".join(lines) == text, "wrapping must not drop characters")


@case
def wrapping_keeps_paragraphs():
    lines = render.wrap_text("第一段\n\n第二段", lambda value: len(value), 40)
    expect(lines.count("") == 1, f"blank separator lost: {lines}")


@case
def pagination_respects_capacity():
    capacity = render.body_capacity()
    expect(capacity >= 10, f"panel must fit at least ten lines, got {capacity}")
    lines = [f"line {index}" for index in range(capacity * 2 + 3)]
    pages = render.paginate(lines)
    expect(len(pages) == 3, f"expected 3 pages, got {len(pages)}")
    expect(len(pages[-1]) == 3, "last page must keep the remainder")


@case
def pagination_of_empty_answer_still_yields_one_page():
    expect(render.paginate([]) == [[""]], "an empty answer must still be displayable")


@case
def palette_is_a_monotonic_ramp():
    palette = render.gray_palette()
    expect(len(palette) == 16, "I4 needs exactly 16 palette entries")
    values = [entry[0] for entry in palette]
    expect(values == sorted(values) and values[0] == 0 and values[-1] == 255,
           f"palette must ramp 0..255, got {values}")


# ---- Pillow-dependent --------------------------------------------------

@case
def i4_packing_matches_panel_bytes():
    try:
        from PIL import Image
    except ImportError:
        print("    (skipped: Pillow is not installed)")
        return
    image = Image.new("L", (render.PANEL_W, render.PANEL_H), 255)
    packed = render.pack_i4(image)
    expect(len(packed) == render.PANEL_W * render.PANEL_H // 2,
           f"I4 frame must be {render.PANEL_W * render.PANEL_H // 2} bytes, got {len(packed)}")
    expect(packed[0] == 0xFF, "white must pack as 0xF in both nibbles")


@case
def page_rendering_produces_a_full_panel():
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        print("    (skipped: Pillow is not installed)")
        return
    try:
        render.find_font_path()
    except FileNotFoundError:
        print("    (skipped: no CJK font on this host)")
        return
    pages = [["第一行", "第二行"]]
    width, height, pixels = render.render_page(pages, 0)
    expect((width, height) == (render.PANEL_W, render.PANEL_H), "panel geometry")
    expect(len(pixels) == render.PANEL_W * render.PANEL_H // 2, "packed I4 size")


@case
def body_band_arithmetic_keeps_text_off_the_bottom_bar():
    bottom_of_last_line = render.BODY_TOP + render.body_capacity() * render.LINE_HEIGHT
    expect(bottom_of_last_line <= render.BODY_BOTTOM,
           f"body overflows into the bottom bar: {bottom_of_last_line} > {render.BODY_BOTTOM}")


@case
def long_answer_splits_into_full_pages():
    long_text = "。".join(f"第{index}条要点" for index in range(120))
    try:
        pages = render.layout_answer(long_text)
    except (ImportError, FileNotFoundError) as error:
        print(f"    (skipped: {error})")
        return
    capacity = render.body_capacity()
    expect(len(pages) > 1, f"long answer must paginate, got {len(pages)} page(s)")
    for index, page in enumerate(pages[:-1]):
        expect(len(page) == capacity, f"page {index} is not full: {len(page)}/{capacity}")


@case
def wire_sizes_match_the_firmware_constants():
    """The C side hard-codes these; a drift here is a silent black screen."""
    expect(protocol.IMAGE_HEADER.size == 8, f"image header must be 8 bytes, got {protocol.IMAGE_HEADER.size}")
    pixels = 240 * 320 // 2
    frame = protocol.encode_image(240, 320, 4, 0, 1, bytes(pixels))
    # 5-byte frame header + 8-byte image header + pixels
    expect(len(frame) == 5 + 8 + pixels, f"unexpected frame size {len(frame)}")
    strip_rows = 20
    strip_bytes = 240 // 2 * strip_rows
    expect(pixels == 16 * strip_bytes, "the firmware reads 16 strips of 2,400 bytes")


def run() -> int:
    failures = 0
    for name, function in CASES:
        try:
            function()
        except Exception:
            failures += 1
            print(f"FAIL {name}")
            traceback.print_exc()
        else:
            print(f"ok   {name}")
    print(f"\n{len(CASES) - failures}/{len(CASES)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run())
