"""Audio-reactive circular ring visualizer rendered to a small looping clip."""
from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
import time
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 480
SS = 2  # supersampling factor
FPS = 30
N_RINGS = 20


def smooth_curve(values: np.ndarray, attack: float = 0.50, release: float = 0.12) -> np.ndarray:
    out = np.empty_like(values)
    s = 0.0
    for i, v in enumerate(values):
        s = s + (v - s) * (attack if v > s else release)
        out[i] = s
    return out


def load_features(wav_path: str, clip_start: float, duration: float, frames: int) -> np.ndarray:
    with wave.open(wav_path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    a = int(round(clip_start * 16000))
    b = min(len(x), int(round((clip_start + duration) * 16000)))
    x = x[a:b]
    win = int(0.045 * 16000)
    hop = 16000 / FPS
    vals = np.zeros(frames, dtype=np.float32)
    for i in range(frames):
        center = int(i * hop) + int(hop / 2)
        s = max(0, center - win // 2)
        e = min(len(x), s + win)
        if e <= s:
            continue
        chunk = x[s:e]
        vals[i] = float(np.sqrt(np.mean(chunk * chunk) + 1e-10))
    # normalise by a robust loudness quantile
    ref = float(np.percentile(vals, 92)) or 1e-6
    vals = np.clip(vals / ref, 0.0, 1.35) / 1.35
    vals = smooth_curve(vals)
    return vals


def render_frame(t: float, amp: float) -> Image.Image:
    big = SIZE * SS
    c = big / 2
    img = Image.new("RGB", (big, big), (0, 0, 0))
    d = ImageDraw.Draw(img)
    R_out = 190.0 * SS
    R_in = 0.40 * R_out
    rot = 18.0 * t
    for j in range(N_RINGS):
        f = j / (N_RINGS - 1)
        r = R_in + (R_out - R_in) * f
        # each ring lives its own life; outer rings respond a bit more strongly
        wob = 0.5 + 0.5 * math.sin(t * (0.9 + 0.07 * j) + j * 1.37)
        a = max(0.0, min(1.0, amp * (0.72 + 0.36 * f) * (0.78 + 0.22 * wob)))
        gap = 22.0 + 105.0 * (1.0 - a)
        start = rot * (0.7 + 0.35 * f) + j * 2.1 + 13.0 * math.sin(t * 0.55 + j * 0.31)
        # color: inner mint -> outer electric cyan/blue
        col = (
            int(round(47 + (31 - 47) * f)),
            int(round(236 + (158 - 236) * f)),
            int(round(202 + (255 - 202) * f)),
        )
        w = max(2, int(round((2.3 + 0.9 * a) * SS)))
        d.arc((c - r, c - r, c + r, c + r), start=start, end=start + 360.0 - gap, fill=col, width=w)
    # orb travelling around the grooves
    ang = math.radians(t * 78.0 + 20.0)
    orb_r = R_out * 0.59
    ox = c + orb_r * math.cos(ang)
    oy = c + orb_r * math.sin(ang)
    glow = Image.new("RGB", (big, big), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    rr = (10 + 8 * amp) * SS
    gd.ellipse((ox - rr * 2.2, oy - rr * 2.2, ox + rr * 2.2, oy + rr * 2.2), fill=(38, 72, 40))
    gd.ellipse((ox - rr * 1.5, oy - rr * 1.5, ox + rr * 1.5, oy + rr * 1.5), fill=(118, 125, 40))
    glow = glow.filter(ImageFilter.GaussianBlur(10 * SS / 2))
    img = Image.blend(img, Image.fromarray(np.maximum(np.asarray(img), np.asarray(glow)), "RGB"), 0.55)
    d = ImageDraw.Draw(img)
    rr = (6 + 3 * amp) * SS
    d.ellipse((ox - rr, oy - rr, ox + rr, oy + rr), fill=(255, 226, 92))
    d.ellipse((ox - rr * 0.45, oy - rr * 0.45, ox + rr * 0.45, oy + rr * 0.45), fill=(255, 250, 222))
    # little centre dot
    cr = (3.2 + 3.5 * amp) * SS
    d.ellipse((c - cr, c - cr, c + cr, c + cr), fill=(110, 243, 228))
    return img.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def render_clip(features: np.ndarray, out_path: str, fps: int = FPS, preview_every: int = 0):
    n = len(features)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    cmd = [
        "video-tools/bin/ffmpeg.exe", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SIZE}x{SIZE}", "-r", str(fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    try:
        for i in range(n):
            frame = render_frame(i / fps, float(features[i]))
            proc.stdin.write(frame.tobytes())
            if preview_every and i % preview_every == 0:
                os.makedirs("video-tools/shorts/out/preview", exist_ok=True)
                frame.save(f"video-tools/shorts/out/preview/viz_{i:05d}.png")
            if i and i % 300 == 0:
                elapsed = time.time() - t0
                print(f"  viz {i}/{n} frames ({elapsed:.1f}s, {i/elapsed:.1f} fps)", flush=True)
    finally:
        proc.stdin.close()
        code = proc.wait()
    print(f"  viz done: {n} frames in {time.time() - t0:.1f}s -> {out_path} (ffmpeg exit {code})", flush=True)
    if code != 0:
        raise RuntimeError("visualizer ffmpeg failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", default="video-tools/inspect/source/audio/source_0_180.wav")
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview-every", type=int, default=0)
    args = ap.parse_args()
    dur = args.end - args.start
    frames = int(round(dur * FPS))
    feats = load_features(args.wav, args.start, dur, frames)
    render_clip(feats, args.out, preview_every=args.preview_every)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
