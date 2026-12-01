"""Render DSH answers into 4-bit grayscale pages for the 240x320 panel.

The device has no CJK font and no memory for a framebuffer, so the host owns all
text layout: it wraps, paginates and rasterises each page, then ships a packed
LV_COLOR_FORMAT_I4 bitmap. Correct Chinese typography therefore costs the device
one 38,400-byte image buffer per visible page instead of a multi-hundred-kilobyte
font subset.

Pillow is imported lazily so the pure helpers stay testable without it.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

PANEL_W = 240
PANEL_H = 320
MARGIN_X = 12
TOP_BAR_H = 26
BOTTOM_BAR_H = 18
BODY_TOP = TOP_BAR_H + 6
BODY_BOTTOM = PANEL_H - BOTTOM_BAR_H - 6
LINE_HEIGHT = 20
FONT_SIZE = 15
SMALL_FONT_SIZE = 11

# Windows ships several CJK faces; the first readable one wins. Linux/macOS users
# point DSH_BRIDGE_FONT at a TTF/OTF with Chinese coverage.
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhl.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\Deng.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)

_FENCE = re.compile(r"^\s*```")
_INLINE_CODE = re.compile(r"`([^`]*)`")
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_EMPHASIS = re.compile(r"(\*\*|__|\*|_)(.+?)\1")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*")
_BULLET = re.compile(r"^\s*[-*+]\s+")
_ORDERED = re.compile(r"^\s*(\d+)[.)]\s+")


def clean_markdown(text: str) -> str:
    """Flatten Markdown into display text without losing wording."""
    kept: list[str] = []
    in_fence = False
    for raw in text.splitlines():
        if _FENCE.match(raw):
            in_fence = not in_fence
            continue
        line = raw.rstrip()
        if in_fence:
            kept.append(line)
            continue
        if not line.strip():
            kept.append("")
            continue
        line = _IMAGE.sub(r"\1", line)
        line = _LINK.sub(r"\1", line)
        line = _INLINE_CODE.sub(r"\1", line)
        line = _EMPHASIS.sub(r"\2", line)
        line = _HEADING.sub("", line)
        line = _ORDERED.sub(r"\1. ", line)
        line = _BULLET.sub("· ", line)
        kept.append(line.strip())
    while kept and not kept[0]:
        kept.pop(0)
    while kept and not kept[-1]:
        kept.pop()
    return "\n".join(kept)


def wrap_text(text: str, measure, max_width: int) -> list[str]:
    """Greedy wrap using a caller-supplied width function.

    CJK has no spaces, so a single over-long token is broken by character. The
    measure callback keeps this function testable without Pillow.
    """
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        current = ""
        for char in paragraph:
            candidate = current + char
            if current and measure(candidate) > max_width:
                lines.append(current.rstrip())
                current = char.lstrip()
            else:
                current = candidate
        if current:
            lines.append(current.rstrip())
    return lines


def body_capacity() -> int:
    return max(1, (BODY_BOTTOM - BODY_TOP) // LINE_HEIGHT)


def paginate(lines: list[str], capacity: int | None = None) -> list[list[str]]:
    cap = capacity or body_capacity()
    if not lines:
        return [[""]]
    return [lines[i:i + cap] for i in range(0, len(lines), cap)]


def find_font_path(explicit: str | None = None) -> str:
    candidate = explicit or os.environ.get("DSH_BRIDGE_FONT")
    if candidate:
        if not Path(candidate).exists():
            raise FileNotFoundError(f"DSH_BRIDGE_FONT does not exist: {candidate}")
        return candidate
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return path
    raise FileNotFoundError(
        "no CJK font found; set DSH_BRIDGE_FONT to a TTF/OTF with Chinese coverage"
    )


def _load_font(size: int):
    from PIL import ImageFont

    path = find_font_path()
    try:
        return ImageFont.truetype(path, size)
    except OSError as error:
        raise OSError(f"cannot load font {path}: {error}") from error


def layout_answer(text: str) -> list[list[str]]:
    """Clean, wrap and paginate an answer using the real font metrics."""
    from PIL import ImageDraw, Image

    font = _load_font(FONT_SIZE)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    max_width = PANEL_W - 2 * MARGIN_X

    def measure(candidate: str) -> float:
        return probe.textlength(candidate, font=font)

    return paginate(wrap_text(clean_markdown(text), measure, max_width))


def render_page(pages: list[list[str]], index: int) -> tuple[int, int, bytes]:
    """Render one page and return (width, height, packed I4 pixels)."""
    from PIL import Image, ImageDraw

    body_font = _load_font(FONT_SIZE)
    small_font = _load_font(SMALL_FONT_SIZE)

    image = Image.new("L", (PANEL_W, PANEL_H), 255)
    draw = ImageDraw.Draw(image)

    # Top bar: label on the left, page counter on the right.
    draw.rectangle([0, 0, PANEL_W, TOP_BAR_H - 1], fill=32)
    draw.text((MARGIN_X, 6), "DSH", font=small_font, fill=255)
    counter = f"{index + 1}/{len(pages)}"
    draw.text(
        (PANEL_W - MARGIN_X - draw.textlength(counter, font=small_font), 6),
        counter,
        font=small_font,
        fill=255,
    )

    y = BODY_TOP
    for line in pages[index] if pages else []:
        if line:
            draw.text((MARGIN_X, y), line, font=body_font, fill=20)
        y += LINE_HEIGHT

    # Bottom bar: how to leave the page.
    draw.line([MARGIN_X, PANEL_H - BOTTOM_BAR_H, PANEL_W - MARGIN_X, PANEL_H - BOTTOM_BAR_H], fill=200)
    hint = "UP / DOWN 翻页 · 长按 OK 回到待机"
    draw.text(
        ((PANEL_W - draw.textlength(hint, font=small_font)) / 2, PANEL_H - BOTTOM_BAR_H + 3),
        hint,
        font=small_font,
        fill=90,
    )

    return PANEL_W, PANEL_H, pack_i4(image)


def pack_i4(image) -> bytes:
    """Pack an L-mode image into LVGL I4 nibbles (high nibble = left pixel)."""
    if image.mode != "L":
        image = image.convert("L")
    width, height = image.size
    if width % 2 != 0:
        raise ValueError(f"I4 packing needs an even width, got {width}")
    raw = image.tobytes()
    out = bytearray(width * height // 2)
    position = 0
    for y in range(height):
        row = raw[y * width:(y + 1) * width]
        for x in range(0, width, 2):
            high = min(15, (row[x] * 15 + 127) // 255)
            low = min(15, (row[x + 1] * 15 + 127) // 255)
            out[position] = (high << 4) | low
            position += 1
    return bytes(out)


def gray_palette() -> list[tuple[int, int, int]]:
    """The 16-entry ramp the device must install for LV_COLOR_FORMAT_I4."""
    return [(value * 17, value * 17, value * 17) for value in range(16)]
