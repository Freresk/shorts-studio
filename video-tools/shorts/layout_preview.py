"""Живое фото-превью раскладки для правой панели Shorts Студии.

Берёт кадр из выбранного локального видео (или демо-кадр), выбранную залипалку
(или демо-залипалку) и рисует уменьшенную копию 540×960 выбранной раскладки.
Это именно пример внешнего вида, а не рендер клипа.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
FFMPEG = str(ROOT / "video-tools" / "bin" / "ffmpeg.exe")
ASSETS = Path(__file__).resolve().parent / "assets"
CACHE = Path(__file__).resolve().parent / "ui_cache"
FONTS = ROOT / "video-tools" / "fonts"
LIBRARY = ROOT / "video-tools" / "zalipalki" / "library"

W, H = 540, 960
VIDEO_W, VIDEO_H = 540, 304
SPLIT_TOP = 480
SPLIT_VIDEO_Y = (SPLIT_TOP - VIDEO_H) // 2
BLUR_VIDEO_Y = (H - VIDEO_H) // 2
ZALI_DEMO_ID = "hero"

TITLES = {
    "classic": "25 НА 75 + ЗАЛИПАЛКА",
    "split": "50 / 50",
    "blur": "ЦЕНТР + БЛЮР",
}
DESCRIPTIONS = {
    "classic": "Видео сверху, залипалка снизу.\nСубтитры крупно на стыке.",
    "split": "Экран поровну: сверху видео 16:9 на размытой подложке,\nснизу залипалка. Субтитры на стыке.",
    "blur": "Без залипалки: видео по центру,\nсверху и снизу — размытый фон из него же.\nСубтитры под видео.",
}
CAPTION_CENTERS = {"classic": 324, "split": 490, "blur": 652}


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode == 0


def _extract_frame(source: Path, out_path: Path, at: float, size: tuple[int, int]):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for t in (at, 0.0):
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass
        w, h = size
        ok = _run([FFMPEG, "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(source),
                   "-frames:v", "1", "-vf",
                   f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}",
                   "-q:v", "2", str(out_path)])
        if ok and out_path.exists() and out_path.stat().st_size > 0:
            return True
    return False


def ensure_demo_assets() -> tuple[Path, Path]:
    """Create demo frame/zalipalka images once (used before a source is chosen / for URLs)."""
    ASSETS.mkdir(parents=True, exist_ok=True)
    frame = ASSETS / "demo_frame.jpg"
    zali = ASSETS / "demo_zali.jpg"
    if not frame.exists():
        src = ROOT / "video-tools" / "source" / "source_papich_pz.mp4"
        if not _extract_frame(src, frame, 5.0, (960, 540)):
            # a neutral gradient if even the demo source is unavailable
            im = Image.new("RGB", (960, 540), (18, 34, 66))
            d = ImageDraw.Draw(im)
            d.text((480, 270), "EXAMPLE", anchor="mm", fill=(120, 150, 200))
            im.save(frame, quality=90)
    if not zali.exists():
        src = LIBRARY / f"{ZALI_DEMO_ID}.mp4"
        if not _extract_frame(src, zali, 1.5, (540, 656)):
            im = Image.new("RGB", (540, 656), (5, 12, 25))
            im.save(zali, quality=90)
    return frame, zali


def _blur_cover(im: Image.Image, size: tuple[int, int], dim: float = 0.78) -> Image.Image:
    bg = ImageOps.fit(im, size, method=Image.Resampling.BILINEAR)
    # blur on a smaller copy — much faster and smooth enough for a preview
    small = bg.resize((max(1, size[0] // 4), max(1, size[1] // 4)), Image.Resampling.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(radius=6.0))
    bg = small.resize(size, Image.Resampling.BICUBIC)
    return Image.blend(Image.new("RGB", size, (0, 0, 0)), bg, dim)


def _draw_sample_caption(img: Image.Image, layout: str):
    """Show the same style/position as real captions: white words + yellow active word."""
    font_path = FONTS / "Montserrat-Black.ttf"
    try:
        font = ImageFont.truetype(str(font_path), 34)
    except Exception:
        font = ImageFont.load_default()
    d = ImageDraw.Draw(img)
    stroke = 4
    white = (244, 246, 250)
    yellow = (255, 211, 64)
    lines = [
        [("ЗДЕСЬ ", white), ("БУДУТ", yellow)],
        [("СУБТИТРЫ", white)],
    ]
    line_h = 44
    cy = CAPTION_CENTERS.get(layout, 324)
    y = cy - line_h  # two lines
    for parts in lines:
        total = sum(d.textlength(t, font=font) for t, _ in parts)
        x = (W - total) / 2
        for txt, col in parts:
            d.text((x, y), txt, font=font, fill=col, stroke_width=stroke, stroke_fill=(0, 0, 0))
            x += d.textlength(txt, font=font)
        y += line_h


def make_layout_preview(layout: str, source_path: str | Path | None = None,
                        zali_path: str | Path | None = None,
                        out_path: str | Path | None = None,
                        frame_cache: dict | None = None) -> dict:
    """Render a 540×960 example of `layout` and return info for the GUI.

    Returns {"path": Path, "used_source": bool, "used_zali": bool, "title": ..., "description": ...}.
    """
    layout = (layout or "classic").lower()
    if layout not in TITLES:
        layout = "classic"
    CACHE.mkdir(parents=True, exist_ok=True)
    out = Path(out_path) if out_path else CACHE / "layout_preview.png"
    demo_frame, demo_zali = ensure_demo_assets()

    frame_path = None
    used_source = False
    if source_path:
        sp = Path(source_path)
        if sp.exists() and sp.is_file():
            # use a temp file; cache keyed by path+mtime if the GUI provides a dict
            key = ("frame", str(sp), sp.stat().st_mtime_ns)
            if frame_cache is not None and key in frame_cache:
                frame_path = frame_cache[key]
            else:
                tmp = CACHE / "source_frame.jpg"
                if _extract_frame(sp, tmp, 2.5, (960, 540)):
                    frame_path = tmp
                    used_source = True
                    if frame_cache is not None:
                        frame_cache[key] = tmp
    if frame_path is None or not Path(frame_path).exists():
        frame_path = demo_frame

    zali_used = False
    zp = None
    if layout != "blur":
        if zali_path:
            zpp = Path(zali_path)
            if zpp.exists() and zpp.is_file():
                if zpp.suffix.lower() in (".jpg", ".jpeg", ".png"):
                    zp = zpp
                    zali_used = True
                else:
                    # mp4 из кэша залипалок: берём один кадр и кладём рядом в ui_cache
                    tmp = CACHE / f"zali_{zpp.stem}.jpg"
                    if _extract_frame(zpp, tmp, 1.5, (540, 656)):
                        zp = tmp
                        zali_used = True
        if zp is None:
            zp = demo_zali

    frame = Image.open(frame_path).convert("RGB")
    zali = Image.open(zp).convert("RGB") if zp is not None else None

    canvas = Image.new("RGB", (W, H), (5, 10, 22))
    if layout == "classic":
        fg = ImageOps.fit(frame, (W, VIDEO_H), method=Image.Resampling.LANCZOS)
        z = ImageOps.fit(zali, (W, H - VIDEO_H), method=Image.Resampling.LANCZOS)
        canvas.paste(fg, (0, 0))
        canvas.paste(z, (0, VIDEO_H))
    elif layout == "split":
        bg = _blur_cover(frame, (W, SPLIT_TOP), 0.80)
        fg = ImageOps.fit(frame, (W, VIDEO_H), method=Image.Resampling.LANCZOS)
        z = ImageOps.fit(zali, (W, SPLIT_TOP), method=Image.Resampling.LANCZOS)
        canvas.paste(bg, (0, 0))
        canvas.paste(fg, (0, SPLIT_VIDEO_Y))
        canvas.paste(z, (0, SPLIT_TOP))
    else:
        bg = _blur_cover(frame, (W, H), 0.74)
        fg = ImageOps.fit(frame, (W, VIDEO_H), method=Image.Resampling.LANCZOS)
        canvas.paste(bg, (0, 0))
        canvas.paste(fg, (0, BLUR_VIDEO_Y))

    _draw_sample_caption(canvas, layout)

    # rounded phone-like corners + thin bezel + little notch
    rgba = canvas.convert("RGBA")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=30, fill=255)
    rgba.putalpha(mask)
    d = ImageDraw.Draw(rgba)
    d.rounded_rectangle((1, 1, W - 2, H - 2), radius=30, outline=(70, 112, 184, 255), width=2)
    d.rounded_rectangle((W // 2 - 38, 8, W // 2 + 38, 18), radius=5, fill=(6, 13, 26, 255))
    rgba.save(out)
    return {
        "path": out, "used_source": used_source, "used_zali": zali_used,
        "title": TITLES[layout], "description": DESCRIPTIONS[layout],
    }


if __name__ == "__main__":
    os.chdir(ROOT)
    for lay in ("classic", "split", "blur"):
        info = make_layout_preview(lay, out_path=CACHE / f"layout_{lay}.png")
        print(lay, info["path"], info["used_source"], info["used_zali"])
