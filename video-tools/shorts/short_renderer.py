"""Рендер одного короткого клипа по выбранному фрагменту: видео сверху + залипалка снизу.

Используется автоматическим пайплайном. Для ручного управления оставлен build_v2.py.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from captions import CaptionRenderer, clip_chunks
from caption_positions import geometry as subtitle_geometry
from video_zoom import (normalize as normalize_zoom, progress as zoom_progress,
                        viewport_height as zoom_viewport_height, zoom_for_viewport)

FFMPEG = os.path.join("video-tools", "bin", "ffmpeg.exe")
W, H, FPS = 1080, 1920, 30
TOP_H = 608
ZAL_H = 1312
TOP_W = W
CAP_CENTER_Y = 648.0
CAP_TOP = 440
CAP_HEIGHT = 410
FINAL_CRF = "18"
FINAL_PRESET = "medium"
LAYOUTS = ("classic", "split", "blur", "streamer")
SPLIT_H = 960
ZAL_CROP_TOP = (ZAL_H - SPLIT_H) // 2
BLUR_TOP = (H - TOP_H) // 2
STREAMER_TOP = 960
STREAMER_BOTTOM = 960
CAPTION_GEOMETRY = {
    "classic": {"center_y": float(CAP_CENTER_Y), "top": CAP_TOP, "height": CAP_HEIGHT},
    # подписи у стыка панелей 50/50
    "split": {"center_y": 980.0, "top": 775, "height": CAP_HEIGHT},
    # подписи под центральным видео, поверх нижнего блюра
    "blur": {"center_y": 1304.0, "top": 1099, "height": CAP_HEIGHT},
}


def run(cmd, **kw):
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        err = ""
        if r.stderr is not None:
            try:
                err = (r.stderr if isinstance(r.stderr, str) else r.stderr.decode("utf-8", "replace"))[-1000:]
            except Exception:
                pass
        raise RuntimeError("command failed (%s): %s %s" % (r.returncode, " ".join(cmd), err))
    return r


def _fill_filter(w: int, h: int, zoom: float = 1.0, sharpen: float = 0.45) -> str:
    """Fill w×h without distortion, then optionally zoom into the centre."""
    z = normalize_zoom(zoom)
    parts = [
        f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={w}:{h}",
    ]
    if z > 1.0001:
        zw = max(w, int(round(w * z)))
        zh = max(h, int(round(h * z)))
        parts += [f"scale={zw}:{zh}:flags=lanczos", f"crop={w}:{h}"]
    parts += ["setsar=1", f"unsharp=5:5:0.{int(round(sharpen * 100))}:5:5:0"]
    return ",".join(parts)


def make_streamer_clip(screen_source: str, screen_start: float, webcam_source: str,
                       webcam_start: float, nframes: int, out_path: str, zoom: float = 1.0):
    """1080×1920 base: webcam fills the top half, streamer's screen fills the bottom."""
    dur = nframes / FPS
    tail = ["-r", "30", "-frames:v", str(nframes),
            "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p", out_path]
    top_filter = ("scale=1080:960:force_original_aspect_ratio=increase:flags=lanczos,"
                  "crop=1080:960,setsar=1,unsharp=5:5:0.35:5:5:0")
    bottom_filter = _fill_filter(1080, 960, zoom, 0.35)
    fc = (f"[0:v]fps=30,{top_filter}[top];"
          f"[1:v]fps=30,{bottom_filter}[bottom];"
          "[top][bottom]vstack=inputs=2,format=yuv420p[v]")
    cmd = [FFMPEG, "-v", "error", "-y",
           "-ss", f"{webcam_start:.6f}", "-t", f"{dur + 0.2:.6f}", "-i", webcam_source,
           "-ss", f"{screen_start:.6f}", "-t", f"{dur + 0.2:.6f}", "-i", screen_source,
           "-an", "-filter_complex", fc, "-map", "[v]"] + tail
    run(cmd)
    return out_path


def make_top_clip(source: str, start: float, nframes: int, out_path: str,
                  start_pad: float = 0.0, layout: str = "classic",
                  webcam: str | None = None, webcam_start: float | None = None,
                  zoom: float = 1.0):
    """Prepare the video/base for the selected layout.

    classic: 1080×608 top panel (as before).
    split:   1080×960 top panel = blurred cover background + 1080×608 video centered.
    blur:    1080×1920 full base = strong blurred cover background + 1080×608 video centered.

    При приближении (zoom > 1.0) в split и blur видео плавно увеличивается
    от 1080×608 до всей доступной области, а блюр постепенно затухает; на 300 %
    он исчезает полностью.
    """
    layout = (layout or "classic").lower()
    if layout not in LAYOUTS:
        raise ValueError("unknown layout: %r" % layout)
    zoom = normalize_zoom(zoom)
    if layout == "streamer":
        if not webcam:
            raise ValueError("для раскладки «Стример» нужен файл вебки")
        return make_streamer_clip(source, start, webcam,
                                  start if webcam_start is None else float(webcam_start),
                                  nframes, out_path, zoom=zoom)
    dur = nframes / FPS
    base = [FFMPEG, "-v", "error", "-y", "-ss", f"{start:.6f}", "-t", f"{dur + 0.2:.6f}", "-i", source, "-an"]
    tail = ["-r", "30", "-frames:v", str(nframes),
            "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p", out_path]
    if layout == "classic":
        cmd = base + ["-vf", "fps=30," + _fill_filter(TOP_W, TOP_H, zoom, 0.45)] + tail
    elif layout in ("split", "blur"):
        avail = SPLIT_H if layout == "split" else H
        small_h = 120 if layout == "split" else 240
        base_b = -0.18 if layout == "split" else -0.20
        base_s = 1.05 if layout == "split" else 1.06
        base_sig = 9.0 if layout == "split" else 10.0
        if zoom <= 1.0001:
            # 100 %: привычная размытая подложка и видео 1080×608 по центру.
            t, h, alpha = 0.0, TOP_H, 1.0
        else:
            t = zoom_progress(zoom)
            h = zoom_viewport_height(TOP_H, avail, zoom)
            alpha = zoom_for_viewport(zoom, h, TOP_H)
            if h >= avail:
                # 300 %: блюр полностью ушёл, видео занимает всю доступную область.
                cmd = base + ["-vf", "fps=30," + _fill_filter(W, avail, alpha, 0.45)] + tail
                run(cmd)
                return out_path
        y = (avail - h) // 2
        # Полосы блюра сужаются вместе с ростом видео и постепенно темнеют.
        b = base_b - 0.72 * t
        sat = max(0.25, base_s * (1 - 0.70 * t))
        sig = max(0.8, base_sig * (1 - 0.85 * t))
        bg = (f"[bg]scale=135:{small_h}:force_original_aspect_ratio=increase:flags=bicubic,crop=135:{small_h},"
              f"gblur=sigma={sig:.2f},scale=1080:{avail}:flags=bicubic,"
              f"eq=brightness={b:.3f}:saturation={sat:.3f}[bgv];")
        fg_filter = "[fg]" + _fill_filter(W, h, alpha, 0.45) + "[fgv];"
        fc = "[0:v]fps=30,split=2[bg][fg];" + bg + fg_filter + \
             f"[bgv][fgv]overlay=0:{y}:shortest=1,format=yuv420p[v]"
        cmd = base + ["-filter_complex", fc, "-map", "[v]"] + tail
    run(cmd)
    return out_path


def make_clip_audio(source: str, start: float, nframes: int, out_path: str):
    """Extract and soften (fade in/out) the original audio for the clip."""
    dur = nframes / FPS
    fade_out = max(0.0, dur - 0.08)
    af = (f"afade=t=in:st=0:d=0.025,afade=t=out:st={fade_out:.4f}:d=0.08,volume=-1.0dB")
    run([FFMPEG, "-v", "error", "-y", "-ss", f"{start:.6f}", "-t", f"{dur:.6f}", "-i", source,
         "-vn", "-ac", "2", "-ar", "48000", "-af", af, "-c:a", "pcm_s16le", out_path])
    return out_path


class RawVideo:
    def __init__(self, path: str, w: int, h: int):
        self.path, self.w, self.h = path, w, h
        self.nbytes = w * h * 3
        self.proc = None
        self._open()

    def _open(self):
        self.proc = subprocess.Popen(
            [FFMPEG, "-v", "error", "-i", self.path, "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
        )

    def read(self):
        data = self.proc.stdout.read(self.nbytes)
        if len(data) != self.nbytes:
            return None
        return Image.frombytes("RGB", (self.w, self.h), data)

    def close(self):
        if self.proc is not None:
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
            except Exception:
                pass
            rc = self.proc.wait()
            self.proc = None
            return rc
        return 0


class LoopRawVideo:
    """Sequential raw frame reader that starts the library clip over when it ends."""

    def __init__(self, path: str, w: int, h: int):
        self.path, self.w, self.h = path, w, h
        self.reader = RawVideo(path, w, h)
        self.loops = 0

    def read(self):
        img = self.reader.read()
        if img is None:
            self.reader.close()
            self.loops += 1
            self.reader = RawVideo(self.path, self.w, self.h)
            img = self.reader.read()
        return img

    def close(self):
        return self.reader.close()


def render_worker(spec: dict) -> dict:
    """Render one clip; called in a subprocess by the auto pipeline."""
    out_path = spec["out_path"]
    nframes = int(spec["nframes"])
    clip_start = float(spec["clip_start"])
    clip_end = float(spec["clip_end"])
    transcript_path = spec["transcript_path"]
    top_path = spec["top_path"]
    audio_path = spec["audio_path"]
    zali_path = spec["zali_path"]
    layout = (spec.get("layout") or "classic").lower()
    if layout not in LAYOUTS:
        raise ValueError("unknown layout: %r" % layout)
    geom = subtitle_geometry(spec.get("subtitle_pos"))
    t0 = time.time()
    chunks = clip_chunks(transcript_path, clip_start, clip_end)
    renderer = CaptionRenderer(chunks, center_y=geom["center_y"], top=geom["top"], height=geom["height"])
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    enc_cmd = [
        FFMPEG, "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
        "-i", audio_path,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", FINAL_PRESET, "-crf", FINAL_CRF, "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.2", "-g", "60", "-keyint_min", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-frames:v", str(nframes), "-shortest", "-movflags", "+faststart", out_path,
    ]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    if layout == "classic":
        top_reader = RawVideo(top_path, W, TOP_H)
        zal_reader = LoopRawVideo(zali_path, W, ZAL_H)
    elif layout == "split":
        top_reader = RawVideo(top_path, W, SPLIT_H)
        zal_reader = LoopRawVideo(zali_path, W, ZAL_H)
    else:
        top_reader = RawVideo(top_path, W, H)
        zal_reader = None
    try:
        for i in range(nframes):
            t = i / FPS
            if layout == "classic":
                top = top_reader.read()
                zal = zal_reader.read()
                if top is None or zal is None:
                    raise RuntimeError(f"reader ended early at frame {i}/{nframes}: {spec.get('label', '')}")
                frame = Image.new("RGB", (W, H), (0, 0, 0))
                frame.paste(top, (0, 0))
                frame.paste(zal, (0, TOP_H))
            elif layout == "split":
                panel = top_reader.read()
                zal = zal_reader.read()
                if panel is None or zal is None:
                    raise RuntimeError(f"reader ended early at frame {i}/{nframes}: {spec.get('label', '')}")
                # 50/50: bottom half is the central 1080×960 part of the 1080×1312 library clip
                zcrop = zal.crop((0, ZAL_CROP_TOP, W, ZAL_CROP_TOP + SPLIT_H))
                frame = Image.new("RGB", (W, H), (0, 0, 0))
                frame.paste(panel, (0, 0))
                frame.paste(zcrop, (0, SPLIT_H))
            else:
                frame = top_reader.read()  # already a 1080×1920 base: blur + centered video
                if frame is None:
                    raise RuntimeError(f"reader ended early at frame {i}/{nframes}: {spec.get('label', '')}")
            state = renderer.visible_state(t)
            if state is not None:
                cap = renderer.state_image(*state)
                frame.paste(cap, (0, geom["top"]), cap)
            enc.stdin.write(frame.tobytes())
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        code = enc.wait()
        if code != 0:
            raise RuntimeError("final ffmpeg failed: " + err[-1200:])
    finally:
        if enc.poll() is None:
            enc.kill()
        top_reader.close()
        if zal_reader is not None:
            zal_reader.close()
    return {"out_path": out_path, "nframes": nframes, "chunks": len(chunks), "layout": layout,
            "seconds": round(time.time() - t0, 1), "label": spec.get("label", "")}
