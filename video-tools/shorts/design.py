"""Visual design for the three vertical quiz clips (1080x1920).

All coordinates are in final-video pixels.
"""
from __future__ import annotations

import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FONTS_DIR = os.path.join("video-tools", "fonts")
FONT_FILES = {
    "Black": "Montserrat-Black.ttf",
    "ExtraBold": "Montserrat-ExtraBold.ttf",
    "Bold": "Montserrat-Bold.ttf",
    "SemiBold": "Montserrat-SemiBold.ttf",
    "Medium": "Montserrat-Medium.ttf",
}

# palette
INK = (5, 10, 22)
NAVY_TOP = (8, 19, 48)
NAVY_BOTTOM = (4, 8, 19)
GOLD = (255, 215, 73)
GOLD_DEEP = (255, 171, 7)
WHITE = (246, 248, 255)
PALE = (218, 229, 255)
MUTED = (138, 163, 219)

# layout
HEADER_Y = 45
VIDEO_X, VIDEO_Y, VIDEO_W, VIDEO_H = 24, 86, 1032, 580
VIDEO_RADIUS = 24
QUIZ_X, QUIZ_Y, QUIZ_W, QUIZ_H = 24, 692, 1032, 522
QUIZ_RADIUS = 30
CAPTION_CENTER_Y = 1356
CAPTION_MAX_WIDTH = 1000
VIZ_CENTER = (W // 2, 1690)
VIZ_X, VIZ_Y, VIZ_SIZE = 300, 1440, 480
VIZ_BOX = (VIZ_X, VIZ_Y, VIZ_X + VIZ_SIZE, VIZ_Y + VIZ_SIZE)
PROGRESS_Y = 1906


@lru_cache(maxsize=256)
def font(style: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(os.path.join(FONTS_DIR, FONT_FILES[style]), size=size)


def rgb(color) -> tuple[int, int, int]:
    return tuple(int(c) for c in color)


def lerp_color(a, b, t: float) -> tuple[int, int, int]:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def gradient(w: int, h: int, top, bottom) -> Image.Image:
    """Vertical RGB gradient."""
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    a = np.array(top, dtype=np.float32)[None, None, :]
    b = np.array(bottom, dtype=np.float32)[None, None, :]
    arr = a + (b - a) * t
    arr = np.repeat(arr, w, axis=1)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return mask


def paste_gradient_round(base: Image.Image, box, radius: int, top, bottom, border=None, border_w=0):
    x, y, w, h = box
    grad = gradient(w, h, top, bottom)
    mask = rounded_mask((w, h), radius)
    base.paste(grad, (x, y), mask)
    if border is not None and border_w:
        ImageDraw.Draw(base, "RGBA").rounded_rectangle(
            (x, y, x + w - 1, y + h - 1), radius=radius, outline=rgb(border) + (255,), width=border_w
        )


def radial_glow(arr: np.ndarray, cx: float, cy: float, rx: float, ry: float, color, strength: float):
    """Add a soft radial glow to float RGB array in place."""
    h, w = arr.shape[:2]
    yy, xx = np.ogrid[0:h, 0:w]
    g = np.exp(-(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2))
    arr += g[:, :, None] * (np.array(color, dtype=np.float32) * strength)[None, None, :]


def tracked_text_width(text: str, fnt: ImageFont.FreeTypeFont, tracking: int) -> float:
    return sum(fnt.getlength(ch) for ch in text) + tracking * max(0, len(text) - 1)


def draw_tracked_center(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, fnt, *, fill, tracking=0, anchor_y="m"):
    total = tracked_text_width(text, fnt, tracking)
    x = cx - total / 2
    for ch in text:
        draw.text((x, cy), ch, font=fnt, fill=fill, anchor="l" + anchor_y)
        x += fnt.getlength(ch) + tracking


def wrap_text(text: str, fnt: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        cand = word if not cur else cur + " " + word
        if fnt.getlength(cand) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def fit_text_block(text: str, style: str, max_width: float, max_lines: int, max_size: int, min_size: int = 24,
                   line_gap: float = 0.0):
    """Pick the largest font size <= max_size such that the text fits max_lines."""
    size = max_size
    while size >= min_size:
        fnt = font(style, size)
        lines = wrap_text(text, fnt, max_width)
        if len(lines) <= max_lines and all(fnt.getlength(line) <= max_width for line in lines):
            return fnt, lines
        size -= 1
    fnt = font(style, min_size)
    lines = wrap_text(text, fnt, max_width)
    # Last resort: hard-truncate to max_lines keeping all words is preferable, but shouldn't be needed.
    return fnt, lines[:max_lines]


def draw_lines_centered(draw: ImageDraw.ImageDraw, cx: float, cy: float, lines: list[str], fnt, *,
                        line_height: float, fill, shadow=(0, 0, 0, 160), shadow_offset=(0, 4)):
    block_h = line_height * len(lines)
    y = cy - block_h / 2 + line_height / 2
    for line in lines:
        if shadow is not None:
            draw.text((cx, y + shadow_offset[1]), line, font=fnt, fill=shadow, anchor="mm")
        draw.text((cx, y), line, font=fnt, fill=fill, anchor="mm")
        y += line_height


# ---------------------------------------------------------------------------
# Background + quiz panel
# ---------------------------------------------------------------------------

def _base_background() -> Image.Image:
    base = gradient(W, H, (7, 16, 39), NAVY_BOTTOM)
    arr = np.asarray(base, dtype=np.float32).copy()
    # soft blue glow under the header/video/quiz area and a faint teal glow at the bottom
    radial_glow(arr, W * 0.5, 690, 470, 620, (34, 82, 180), 0.34)
    radial_glow(arr, W * 0.5, 1720, 360, 330, (10, 54, 80), 0.42)
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    base = Image.fromarray(arr, "RGB").convert("RGBA")

    # subtle diagonal texture
    tex = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(tex)
    for k in range(-H, W + H, 54):
        td.line([(k, 0), (k + H, H)], fill=(110, 145, 235, 8), width=1)
    base = Image.alpha_composite(base, tex)
    return base


def _draw_header(base: Image.Image, part: int, parts: int):
    draw = ImageDraw.Draw(base, "RGBA")
    title = "ПАПИЧ ПОРАЖЁН РЕАЛИЗМОМ В PROJECT ZOMBOID"
    # fit title into the space to the left of the part badge
    badge_w = 186
    max_title_w = W - 36 - 28 - badge_w - 22
    size = 27
    while size > 19 and font("SemiBold", size).getlength(title) > max_title_w:
        size -= 1
    fnt = font("SemiBold", size)
    draw.text((36, HEADER_Y), title, font=fnt, fill=(223, 232, 255, 255), anchor="lm")
    # left accent tick
    draw.rounded_rectangle((24, HEADER_Y - 18, 29, HEADER_Y + 17), radius=3, fill=rgb(GOLD) + (255,))

    bx = W - 28 - badge_w
    by = HEADER_Y - 25
    paste_gradient_round(base, (bx, by, badge_w, 50), 25, (255, 223, 96), (255, 171, 12), border=(255, 246, 191), border_w=1)
    draw = ImageDraw.Draw(base, "RGBA")
    draw_tracked_center(draw, bx + badge_w / 2, HEADER_Y, f"ЧАСТЬ {part}/{parts}", font("ExtraBold", 23), fill=(24, 27, 38, 255), tracking=1)


def _draw_video_frame(base: Image.Image):
    draw = ImageDraw.Draw(base, "RGBA")
    # dark panel under the rounded video so that corners look deliberate
    draw.rounded_rectangle((VIDEO_X - 2, VIDEO_Y - 2, VIDEO_X + VIDEO_W + 1, VIDEO_Y + VIDEO_H + 1),
                           radius=VIDEO_RADIUS + 2, fill=(11, 21, 46, 255))
    # faint accent line below the video, fading to both sides
    line = Image.new("RGBA", (VIDEO_W, 6), (0, 0, 0, 0))
    ld = ImageDraw.Draw(line)
    for x in range(VIDEO_W):
        a = int(120 * (1 - abs((x / (VIDEO_W - 1)) * 2 - 1)) ** 2)
        ld.point((x, 2), fill=rgb(GOLD) + (a,))
    base.alpha_composite(line, (VIDEO_X, VIDEO_Y + VIDEO_H + 10))


def _draw_option(panel: Image.Image, x: int, y: int, w: int, h: int, letter: str, text: str, mode: str):
    """mode: normal | correct | dim"""
    draw = ImageDraw.Draw(panel, "RGBA")
    radius = 18
    if mode == "correct":
        top, bottom, border, letter_color, text_color = (255, 226, 92), (255, 177, 10), (255, 248, 196), (20, 24, 38), (21, 25, 36)
        border_w = 3
    elif mode == "dim":
        top, bottom, border, letter_color, text_color = (8, 21, 54), (7, 18, 46), (36, 63, 119), (119, 105, 70), (125, 145, 190)
        border_w = 2
    else:
        top, bottom, border, letter_color, text_color = (20, 56, 132), (13, 39, 99), (96, 143, 247), rgb(GOLD), rgb(WHITE)
        border_w = 2
    paste_gradient_round(panel, (x, y, w, h), radius, top, bottom, border=border, border_w=border_w)

    # letter label
    f_letter = font("ExtraBold", 40)
    draw.text((x + 37, y + h / 2), letter, font=f_letter, fill=rgb(letter_color), anchor="mm")
    # vertical separator
    sep_color = (255, 255, 255, 70) if mode == "correct" else ((70, 96, 151, 120) if mode == "dim" else (130, 167, 255, 95))
    draw.line((x + 72, y + 27, x + 72, y + h - 27), fill=sep_color, width=2)

    # answer text (fit within 1-2 lines)
    right_pad = 54 if mode == "correct" else 20
    max_text_w = w - 72 - 18 - right_pad
    fnt, lines = fit_text_block(text.upper(), "Bold", max_text_w, 2, 35, 24)
    line_h = round(fnt.size * 1.14)
    block_h = line_h * len(lines)
    start_y = y + (h - block_h) / 2 + line_h / 2
    cx = x + 72 + 18 + max_text_w / 2
    for i, line in enumerate(lines):
        draw.text((cx, start_y + i * line_h), line, font=fnt, fill=rgb(text_color), anchor="mm")

    if mode == "correct":
        c_x = x + w - 37
        c_y = y + h / 2
        r = 20
        draw.ellipse((c_x - r, c_y - r, c_x + r, c_y + r), fill=(22, 27, 40, 255), outline=(255, 248, 196, 255), width=2)
        draw.line([(c_x - 9, c_y + 1), (c_x - 2, c_y + 8), (c_x + 10, c_y - 7)], fill=rgb(GOLD) + (255,), width=5, joint="curve")


def _draw_quiz(base: Image.Image, quiz: dict, revealed: bool):
    draw = ImageDraw.Draw(base, "RGBA")
    # drop shadow
    shadow = Image.new("RGBA", (QUIZ_W + 60, QUIZ_H + 60), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((30, 34, QUIZ_W + 29, QUIZ_H + 29), radius=QUIZ_RADIUS + 4, fill=(0, 0, 0, 125))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    base.alpha_composite(shadow, (QUIZ_X - 30, QUIZ_Y - 22))

    # gradient card with a soft top glow
    card = gradient(QUIZ_W, QUIZ_H, (14, 38, 96), (9, 24, 64))
    arr = np.asarray(card, dtype=np.float32).copy()
    radial_glow(arr, QUIZ_W * 0.5, 20, 440, 230, (72, 127, 255), 0.28)
    card = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    mask = rounded_mask((QUIZ_W, QUIZ_H), QUIZ_RADIUS)
    base.paste(card, (QUIZ_X, QUIZ_Y), mask)

    draw = ImageDraw.Draw(base, "RGBA")
    # double border
    draw.rounded_rectangle((QUIZ_X, QUIZ_Y, QUIZ_X + QUIZ_W - 1, QUIZ_Y + QUIZ_H - 1),
                           radius=QUIZ_RADIUS, outline=(91, 137, 241, 255), width=2)
    draw.rounded_rectangle((QUIZ_X + 7, QUIZ_Y + 7, QUIZ_X + QUIZ_W - 8, QUIZ_Y + QUIZ_H - 8),
                           radius=QUIZ_RADIUS - 6, outline=(91, 137, 241, 48), width=1)

    # little corner ticks (gold) for a game-show feel
    tick_len, tick_w = 38, 4
    c = rgb(GOLD) + (230,)
    x0, y0, x1, y1 = QUIZ_X + 18, QUIZ_Y + 18, QUIZ_X + QUIZ_W - 19, QUIZ_Y + QUIZ_H - 19
    draw.line((x0, y0 + tick_len, x0, y0, x0 + tick_len, y0), fill=c, width=tick_w)
    draw.line((x1, y0 + tick_len, x1, y0, x1 - tick_len, y0), fill=c, width=tick_w)
    draw.line((x0, y1 - tick_len, x0, y1, x0 + tick_len, y1), fill=c, width=tick_w)
    draw.line((x1, y1 - tick_len, x1, y1, x1 - tick_len, y1), fill=c, width=tick_w)

    # label
    label = "КВИЗ"
    f_label = font("ExtraBold", 24)
    draw_tracked_center(draw, W / 2, QUIZ_Y + 33, label, f_label, fill=rgb(GOLD) + (255,), tracking=5)
    lw = tracked_text_width(label, f_label, 5)
    for sign in (-1, 1):
        xs = W / 2 + sign * (lw / 2 + 26)
        xe = W / 2 + sign * (lw / 2 + 110)
        draw.line((xs, QUIZ_Y + 33, xe, QUIZ_Y + 33), fill=(255, 215, 73, 120), width=2)

    # question
    question = quiz["question"].upper()
    q_font, q_lines = fit_text_block(question, "ExtraBold", QUIZ_W - 104, 2, 47, 32)
    q_line_h = round(q_font.size * 1.13)
    q_cy = QUIZ_Y + 120
    draw_lines_centered(draw, W / 2, q_cy, q_lines, q_font, line_height=q_line_h, fill=rgb(WHITE),
                        shadow=(0, 0, 0, 160), shadow_offset=(0, 4))

    # options 2x2
    margin_x, col_gap, row_gap = 32, 18, 14
    ow = (QUIZ_W - 2 * margin_x - col_gap) // 2
    oh = 122
    oy = QUIZ_Y + 198
    letters = "ABCD"
    correct = quiz["correct"]
    for i, option in enumerate(quiz["options"]):
        col, row = i % 2, i // 2
        ox = QUIZ_X + margin_x + col * (ow + col_gap)
        oyy = oy + row * (oh + row_gap)
        if revealed:
            mode = "correct" if i == correct else "dim"
        else:
            mode = "normal"
        _draw_option(base, ox, oyy, ow, oh, letters[i], option, mode)

    # footer
    draw = ImageDraw.Draw(base, "RGBA")
    footer_y = QUIZ_Y + QUIZ_H - 38
    if revealed:
        correct_letter = letters[correct]
        text = f"ПРАВИЛЬНЫЙ ОТВЕТ — {correct_letter}"
        draw_tracked_center(draw, W / 2, footer_y, text, font("Bold", 23), fill=rgb(GOLD) + (255,), tracking=1)
    else:
        text = "ВЫБЕРИ ОТВЕТ"
        draw_tracked_center(draw, W / 2, footer_y, text, font("SemiBold", 23), fill=(159, 188, 255, 255), tracking=2)


def _draw_extra_decor(base: Image.Image):
    draw = ImageDraw.Draw(base, "RGBA")
    # thin separator between caption and visualizer zones
    y = 1474
    for x in range(90, W - 90, 4):
        dist = abs(x + 2 - W / 2) / (W / 2 - 90)
        a = int(70 * max(0.0, 1 - dist) ** 2)
        if a > 0:
            draw.rectangle((x, y, x + 1, y), fill=(158, 194, 255, a))
    # progress track (filled dynamically in the compositor)
    draw.rounded_rectangle((24, PROGRESS_Y, W - 25, PROGRESS_Y + 6), radius=3, fill=(28, 46, 86, 255))


def render_background(quiz: dict, part: int, parts: int, revealed: bool) -> Image.Image:
    base = _base_background()
    _draw_header(base, part, parts)
    _draw_video_frame(base)
    _draw_quiz(base, quiz, revealed)
    _draw_extra_decor(base)
    return base.convert("RGB")


if __name__ == "__main__":
    # quick sanity preview of just the background layers
    os.makedirs("video-tools/shorts/out/preview", exist_ok=True)
    q = {
        "question": "Почему Папич всё-таки установил моды?",
        "options": ["Из-за графики", "Ради сюжета", "Из-за неудобного инвентаря", "Из-за друзей"],
        "correct": 2,
    }
    render_background(q, 1, 3, False).save("video-tools/shorts/out/preview/bg_before.png")
    render_background(q, 1, 3, True).save("video-tools/shorts/out/preview/bg_after.png")
    print("saved preview backgrounds")
