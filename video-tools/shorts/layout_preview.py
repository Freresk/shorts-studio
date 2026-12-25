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
import caption_positions as cap_pos
from video_zoom import (normalize as normalize_zoom, removes_blur as zoom_removes_blur,
                        progress as zoom_progress, viewport_height as zoom_viewport_height,
                        zoom_for_viewport)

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
    "streamer": "СТРИМЕР: ВЕБКА + ЭКРАН",
}
DESCRIPTIONS = {
    "classic": "Видео сверху, залипалка снизу.\nСубтитры крупно на стыке.",
    "split": "Экран поровну: сверху видео 16:9 на размытой подложке,\nснизу залипалка. Субтитры на стыке.",
    "blur": "Без залипалки: видео по центру,\nсверху и снизу — размытый фон из него же.\nСубтитры под видео.",
    "streamer": "Вебка сверху, экран стримера снизу.\nЗалипалка не используется; звук — из основного видео.",
}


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


def ensure_demo_webcam() -> Path:
    """Neutral placeholder for the webcam panel until a webcam file is selected."""
    out = ASSETS / "demo_webcam.jpg"
    if out.exists():
        return out
    ASSETS.mkdir(parents=True, exist_ok=True)
    w, h = 960, 540
    im = Image.new("RGB", (w, h), (11, 24, 48))
    d = ImageDraw.Draw(im)
    for y in range(h):
        k = y / h
        d.line([(0, y), (w, y)], fill=(int(16 + 15 * k), int(33 + 22 * k), int(68 + 32 * k)))
    d.ellipse((w // 2 - 95, 115, w // 2 + 95, 305), fill=(28, 53, 96), outline=(91, 128, 190), width=5)
    d.ellipse((w // 2 - 43, 170, w // 2 - 11, 203), fill=(160, 187, 236))
    d.ellipse((w // 2 + 11, 170, w // 2 + 43, 203), fill=(160, 187, 236))
    d.arc((w // 2 - 46, 200, w // 2 + 46, 270), 15, 165, fill=(160, 187, 236), width=7)
    d.rounded_rectangle((w // 2 - 175, 318, w // 2 + 175, 510), radius=80, fill=(28, 53, 96),
                        outline=(91, 128, 190), width=5)
    try:
        f_big = ImageFont.truetype(str(FONTS / "Montserrat-Black.ttf"), 32)
    except Exception:
        f_big = ImageFont.load_default()
    d.text((w // 2, 472), "ВЕБКА · ПРИМЕР", font=f_big, fill=(255, 211, 64), anchor="mm")
    im.save(out, quality=90)
    return out


def _blur_cover(im: Image.Image, size: tuple[int, int], dim: float = 0.78) -> Image.Image:
    bg = ImageOps.fit(im, size, method=Image.Resampling.BILINEAR)
    # blur on a smaller copy — much faster and smooth enough for a preview
    small = bg.resize((max(1, size[0] // 4), max(1, size[1] // 4)), Image.Resampling.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(radius=6.0))
    bg = small.resize(size, Image.Resampling.BICUBIC)
    return Image.blend(Image.new("RGB", size, (0, 0, 0)), bg, dim)


def _center_zoom(im: Image.Image, zoom: float = 1.0) -> Image.Image:
    z = normalize_zoom(zoom)
    if z <= 1.0001:
        return im
    w, h = im.size
    cw, ch = max(1, int(round(w / z))), max(1, int(round(h / z)))
    left, top = (w - cw) // 2, (h - ch) // 2
    return im.crop((left, top, left + cw, top + ch)).resize((w, h), Image.Resampling.LANCZOS)


def _draw_sample_caption(img: Image.Image, layout: str, subtitle_pos: str = cap_pos.DEFAULT_SUBTITLE_POS):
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
    cy = cap_pos.geometry(subtitle_pos)["center_y"] * (H / 1920.0)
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
                        frame_cache: dict | None = None,
                        webcam_path: str | Path | None = None,
                        subtitle_pos: str = cap_pos.DEFAULT_SUBTITLE_POS,
                        zoom: float = 1.0) -> dict:
    """Render a 540×960 example of `layout` and return info for the GUI.

    Returns {"path": Path, "used_source": bool, "used_zali": bool, "title": ..., "description": ...}.
    """
    layout = (layout or "classic").lower()
    if layout not in TITLES:
        layout = "classic"
    zoom = normalize_zoom(zoom)
    blur_removed = zoom_removes_blur(layout, zoom)
    blur_progress = zoom_progress(zoom) if layout in ("split", "blur") else 0.0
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
    if layout in ("classic", "split"):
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

    frame_orig = Image.open(frame_path).convert("RGB")
    zali = Image.open(zp).convert("RGB") if zp is not None else None

    webcam_used = False
    webcam_img = None
    if layout == "streamer":
        wpath = ensure_demo_webcam()
        if webcam_path:
            wpp = Path(webcam_path)
            if wpp.exists() and wpp.is_file():
                key = ("webcam", str(wpp), wpp.stat().st_mtime_ns)
                if frame_cache is not None and key in frame_cache:
                    wpath = frame_cache[key]
                else:
                    tmpc = CACHE / "webcam_frame.jpg"
                    if _extract_frame(wpp, tmpc, 2.5, (960, 540)):
                        wpath = tmpc
                        webcam_used = True
                        if frame_cache is not None:
                            frame_cache[key] = tmpc
        try:
            webcam_img = Image.open(wpath).convert("RGB")
        except Exception:
            webcam_img = Image.open(ensure_demo_webcam()).convert("RGB")

    canvas = Image.new("RGB", (W, H), (5, 10, 22))
    if layout == "classic":
        fg = _center_zoom(ImageOps.fit(frame_orig, (W, VIDEO_H), method=Image.Resampling.LANCZOS), zoom)
        z = ImageOps.fit(zali, (W, H - VIDEO_H), method=Image.Resampling.LANCZOS)
        canvas.paste(fg, (0, 0))
        canvas.paste(z, (0, VIDEO_H))
    elif layout == "split":
        if zoom <= 1.0001:
            t, h_prev, alpha = 0.0, VIDEO_H, 1.0
        else:
            t = blur_progress
            h_prev = zoom_viewport_height(VIDEO_H, SPLIT_TOP, zoom)
            alpha = zoom_for_viewport(zoom, h_prev, VIDEO_H)
        dim = 0.04 + (0.80 - 0.04) * (1 - t)
        bg = _blur_cover(frame_orig, (W, SPLIT_TOP), dim)
        fg = _center_zoom(ImageOps.fit(frame_orig, (W, h_prev), method=Image.Resampling.LANCZOS), alpha)
        canvas.paste(bg, (0, 0))
        canvas.paste(fg, (0, (SPLIT_TOP - h_prev) // 2))
        z = ImageOps.fit(zali, (W, SPLIT_TOP), method=Image.Resampling.LANCZOS)
        canvas.paste(z, (0, SPLIT_TOP))
    elif layout == "blur":
        if zoom <= 1.0001:
            t, h_prev, alpha = 0.0, VIDEO_H, 1.0
        else:
            t = blur_progress
            h_prev = zoom_viewport_height(VIDEO_H, H, zoom)
            alpha = zoom_for_viewport(zoom, h_prev, VIDEO_H)
        dim = 0.04 + (0.74 - 0.04) * (1 - t)
        bg = _blur_cover(frame_orig, (W, H), dim)
        fg = _center_zoom(ImageOps.fit(frame_orig, (W, h_prev), method=Image.Resampling.LANCZOS), alpha)
        canvas.paste(bg, (0, 0))
        canvas.paste(fg, (0, (H - h_prev) // 2))

    if layout == "streamer":
        top = ImageOps.fit(webcam_img, (W, SPLIT_TOP), method=Image.Resampling.LANCZOS)
        bottom = _center_zoom(ImageOps.fit(frame_orig, (W, H - SPLIT_TOP), method=Image.Resampling.LANCZOS), zoom)
        canvas.paste(top, (0, 0))
        canvas.paste(bottom, (0, SPLIT_TOP))

    _draw_sample_caption(canvas, layout, subtitle_pos)

    # rounded phone-like corners + thin bezel + little notch
    rgba = canvas.convert("RGBA")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=30, fill=255)
    rgba.putalpha(mask)
    d = ImageDraw.Draw(rgba)
    d.rounded_rectangle((1, 1, W - 2, H - 2), radius=30, outline=(70, 112, 184, 255), width=2)
    d.rounded_rectangle((W // 2 - 38, 8, W // 2 + 38, 18), radius=5, fill=(6, 13, 26, 255))
    rgba.save(out)
    info_title, info_desc = TITLES[layout], DESCRIPTIONS[layout]
    if layout in ("split", "blur") and zoom > 1.0001:
        if blur_removed:
            if layout == "split":
                info_title = "50 / 50 · БЕЗ БЛЮРА"
                info_desc = "Приближение убрало блюр: видео заполняет верхнюю половину,\nснизу залипалка. Субтитры — по выбранному положению."
            else:
                info_title = "ПРИБЛИЖЕНИЕ · БЕЗ БЛЮРА"
                info_desc = "Приближение убрало блюр: видео занимает весь кадр.\nСубтитры — по выбранному положению."
        else:
            info_title = "50 / 50 · БЛЮР УХОДИТ" if layout == "split" else "ПРИБЛИЖЕНИЕ · БЛЮР УХОДИТ"
            tail = "Снизу залипалка; субтитры — по выбранному положению." if layout == "split" else "Субтитры — по выбранному положению."
            info_desc = "Приближение: видео растёт, а блюр постепенно исчезает.\n" + tail
    return {
        "path": out, "used_source": used_source, "used_zali": zali_used,
        "used_webcam": webcam_used,
        "zoom": zoom, "blur_removed": blur_removed, "blur_progress": round(blur_progress, 4),
        "title": info_title, "description": info_desc,
    }


if __name__ == "__main__":
    os.chdir(ROOT)
    for lay in ("classic", "split", "blur", "streamer"):
        info = make_layout_preview(lay, out_path=CACHE / f"layout_{lay}.png")
        print(lay, info["path"], info["used_source"], info["used_zali"])
