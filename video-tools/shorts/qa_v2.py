"""Sanity checks specific to v2: bottom zalipalka animates, top video stays in sync."""
import json
import os
import subprocess
import sys

import numpy as np

FFMPEG = "video-tools/bin/ffmpeg.exe"
OUT = "shorts-output"
NAMES = ["01_моды_и_инвентарь.mp4", "02_настройки_и_интерфейс.mp4", "03_роковой_коктейль.mp4"]
W, H = 1080, 1920
TOP_H, ZAL_H = 608, 1312


def frame(path, t):
    raw = subprocess.check_output([
        FFMPEG, "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    arr = np.frombuffer(raw, dtype=np.uint8)
    assert arr.size == W * H * 3, arr.size
    return arr.reshape(H, W, 3).astype(np.float32)


for i, name in enumerate(NAMES, start=1):
    p = os.path.join(OUT, name)
    a, b = frame(p, 2.0), frame(p, 12.0)
    top_diff = float(np.mean(np.abs(a[:TOP_H] - b[:TOP_H])))
    bot_diff = float(np.mean(np.abs(a[TOP_H:] - b[TOP_H:])))
    print(f"clip {i}: top mean |diff| 2s vs 12s = {top_diff:.2f}, zalipalka mean |diff| = {bot_diff:.2f}")
    assert bot_diff > 0.5, "bottom panel looks static"
    assert top_diff > 0.5, "top panel looks static"
    # exact first/last frame sizes via ffprobe
    info = json.loads(subprocess.check_output([
        "video-tools/bin/ffprobe.exe", "-v", "error", "-count_frames", "-show_entries",
        "format=duration:stream=codec_name,width,height,r_frame_rate,nb_read_frames", "-of", "json", p,
    ]))
    v = [s for s in info["streams"] if s["codec_name"] == "h264"][0]
    print("   ", info["format"]["duration"], v["width"], v["height"], v["r_frame_rate"], v["nb_read_frames"])
print("v2 QA passed")
