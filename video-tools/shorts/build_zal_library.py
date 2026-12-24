"""Record all zalipalki presets once into the reusable local library (raw 1080x1920 clips).

Skips presets whose raw clip already exists with a usable duration.
Run with the host Python 3.13 environment (needs websockets + Chrome outside sandbox).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zalibrowser import ZalipalkiBrowser

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.abspath(".")
RAW = os.path.join(ROOT, "video-tools", "zalipalki", "raw")
RAW_SECONDS = 62.0
MIN_EXISTING_SECONDS = 61.0

PRESETS = [
    ("rings", "Побег из колец"),
    ("traps", "Ловушки-размножители"),
    ("shaft", "Шахта с шипами"),
    ("multi", "Множители x1-x4"),
    ("smash", "Разбивалка"),
    ("comet", "Комета в кольцах"),
    ("lasers", "Лазерные битвы"),
    ("hero", "Шарик в кольцах"),
    ("plinko", "Плинко"),
    ("polygon", "Растущий шарик"),
    ("chain", "Цепная реакция"),
    ("race", "Гонка шариков"),
    ("paint", "Битва красок"),
    ("neon", "Неоновый калейдоскоп"),
    ("spiro", "Спирограф"),
    ("pendulum", "Волна маятников"),
    ("sand", "Песочные часы"),
    ("dvd", "DVD-логотип"),
]
FFPROBE = os.path.join(ROOT, "video-tools", "bin", "ffprobe.exe")


def duration_of(path):
    if not os.path.exists(path):
        return 0.0
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0)
    except Exception:
        return 0.0


def main():
    os.makedirs(RAW, exist_ok=True)
    todo = []
    for preset, title in PRESETS:
        p = os.path.join(RAW, preset + ".mp4")
        d = duration_of(p)
        if d >= MIN_EXISTING_SECONDS:
            print(f"skip existing {preset}: {d:.2f}s", flush=True)
        else:
            todo.append((preset, title))
    print("todo:", [p for p, _ in todo], flush=True)
    if not todo:
        return
    profile = os.path.join(ROOT, "video-tools", "shorts", "out", "zalibrowser", "profile")
    downloads = os.path.join(ROOT, "video-tools", "shorts", "out", "zalibrowser", "downloads")
    with ZalipalkiBrowser(profile, downloads) as b:
        for i, (preset, title) in enumerate(todo, 1):
            p = os.path.join(RAW, preset + ".mp4")
            print(f"=== [{i}/{len(todo)}] {preset} — {title} ({RAW_SECONDS:.0f}s) ===", flush=True)
            try:
                b.select_preset(preset)
                time.sleep(0.4)
                res = b.record(RAW_SECONDS, p)
                print("recorded", preset, "->", os.path.getsize(p), "bytes", flush=True)
                with open(os.path.join(RAW, "library_record.json"), "a", encoding="utf-8") as f:
                    f.write(json.dumps({"preset": preset, "title": title, "duration": duration_of(p),
                                        "size": os.path.getsize(p), "time": time.time()}, ensure_ascii=False) + "\n")
            except Exception as e:
                print("FAILED", preset, repr(e), flush=True)
    print("library recording done", flush=True)


if __name__ == "__main__":
    main()
