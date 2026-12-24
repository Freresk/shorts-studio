"""Automated QA checks for the final clips."""
import json
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
FFPROBE = os.path.join("video-tools", "bin", "ffprobe.exe")
PLAN = json.load(open("video-tools/shorts/plan.json", encoding="utf-8"))


def read_wav_mono(path):
    with wave.open(path, "rb") as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return sr, data


sr, full = read_wav_mono("video-tools/inspect/source/audio/source_0_180_stereo.wav")
print("source wav", sr, len(full) / sr)
names = {
    "clip_01": "01_моды_и_инвентарь.mp4",
    "clip_02": "02_настройки_и_интерфейс.mp4",
    "clip_03": "03_роковой_коктейль.mp4",
}
for c in PLAN["clips"]:
    adir = os.path.join("video-tools/shorts/out/assets", c["id"])
    asr, a = read_wav_mono(os.path.join(adir, "audio.wav"))
    expected = int(round(c["start_frame"] / PLAN["fps"] * sr))
    n = min(len(a), 48000 * 5)
    # find best lag in +-200 ms around expected
    best = (-1, 0)
    for lag in range(-9600, 9601, 2):
        pos = expected + lag
        if pos < 0 or pos + n > len(full):
            continue
        seg = full[pos:pos + n]
        aa = a[:n]
        denom = np.sqrt(np.sum(seg * seg) * np.sum(aa * aa)) + 1e-12
        corr = float(np.sum(seg * aa) / denom)
        if corr > best[0]:
            best = (corr, lag)
    print(f"{c['id']}: clip audio {len(a)/sr:.4f}s, expected start {expected/sr:.4f}s, lag {best[1]/sr*1000:.1f} ms, corr={best[0]:.4f}")
    final = os.path.join("shorts-output", names[c["id"]])
    # decode errors
    p = subprocess.run([FFPROBE.replace("ffprobe", "ffmpeg"), "-v", "error", "-i", final, "-f", "null", "-"],
                       capture_output=True, text=True)
    print(f"   decode-check exit={p.returncode}, stderr={p.stderr.strip()[:200]!r}")

# screenshot contact sheets
for i in (1, 2, 3):
    sheet = f"video-tools/shorts/out/qa/clip{i}_sheet.jpg"
    print("sheet", i, os.path.getsize(sheet), Image.open(sheet).size)
