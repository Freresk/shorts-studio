"""Кэш залипалок: разовая подготовка библиотеки из сырых записей генератора.

Готовая библиотека — это ролики 1080×1312 @ 30 fps (центральная полоса кадра
генератора 1080×1920). При каждом запуске генератор заново не запускается.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys

FFMPEG = os.path.join("video-tools", "bin", "ffmpeg.exe")
FFPROBE = os.path.join("video-tools", "bin", "ffprobe.exe")
RAW_DIR = os.path.join("video-tools", "zalipalki", "raw")
LIB_DIR = os.path.join("video-tools", "zalipalki", "library")
MANIFEST = os.path.join(LIB_DIR, "library.json")

# (id, название, категория)
PRESETS = [
    ("rings", "Побег из колец", "rings"),
    ("traps", "Ловушки-размножители", "multiply"),
    ("shaft", "Шахта с шипами", "multiply"),
    ("multi", "Множители x1-x4", "multiply"),
    ("smash", "Разбивалка", "battle"),
    ("comet", "Комета в кольцах", "rings"),
    ("lasers", "Лазерные битвы", "battle"),
    ("hero", "Шарик в кольцах", "rings"),
    ("plinko", "Плинко", "multiply"),
    ("polygon", "Растущий шарик", "rings"),
    ("chain", "Цепная реакция", "multiply"),
    ("race", "Гонка шариков", "battle"),
    ("paint", "Битва красок", "battle"),
    ("neon", "Неоновый калейдоскоп", "art"),
    ("spiro", "Спирограф", "art"),
    ("pendulum", "Волна маятников", "art"),
    ("sand", "Песочные часы", "art"),
    ("dvd", "DVD-логотип", "art"),
]
PRESET_TITLES = {pid: title for pid, title, _ in PRESETS}
PRESET_CATS = {pid: cat for pid, _, cat in PRESETS}


def run(cmd, **kw):
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        raise RuntimeError("command failed (%s): %s" % (r.returncode, " ".join(cmd)))
    return r


def probe(path):
    r = run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True)
    try:
        dur = float(r.stdout.strip())
    except ValueError:
        dur = 0.0
    r = run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
             "stream=nb_read_frames,width,height,r_frame_rate", "-of", "json", path], capture_output=True, text=True)
    st = json.loads(r.stdout)["streams"][0]
    return {"duration": dur, "nframes": int(st.get("nb_read_frames") or 0),
            "width": int(st.get("width") or 0), "height": int(st.get("height") or 0),
            "r_frame_rate": st.get("r_frame_rate")}


def load_manifest():
    if os.path.exists(MANIFEST):
        with open(MANIFEST, encoding="utf-8") as f:
            return json.load(f)
    return {"presets": []}


def prepare_library(force=False, only=None):
    """Convert available raw generator recordings into the fast cache."""
    os.makedirs(LIB_DIR, exist_ok=True)
    entries = []
    for pid, title, cat in PRESETS:
        raw = os.path.join(RAW_DIR, pid + ".mp4")
        if not os.path.exists(raw):
            print(f"[library] нет сырья: {pid}")
            continue
        if only and pid not in only:
            continue
        info = probe(raw)
        out = os.path.join(LIB_DIR, pid + ".mp4")
        need = force or not os.path.exists(out)
        if not need:
            oi = probe(out)
            if oi["width"] != 1080 or oi["height"] != 1312 or oi["r_frame_rate"] != "30/1":
                need = True
        if need:
            # нормализуем 30 fps CFR и обрезаем центральную полосу 1080×1312
            vf = "fps=30,crop=1080:1312:0:304,setpts=N/30/TB"
            run([FFMPEG, "-v", "error", "-y", "-i", raw, "-an", "-vf", vf,
                 "-r", "30", "-c:v", "libx264", "-preset", "fast", "-crf", "12",
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart", out])
            print(f"[library] готово: {pid} — {title}")
        oi = probe(out)
        entries.append({
            "id": pid, "title": title, "category": cat, "file": out,
            "duration": round(oi["duration"], 3), "nframes": oi["nframes"],
            "raw": raw,
        })
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump({"presets": entries}, f, ensure_ascii=False, indent=1)
    print(f"[library] в кэше {len(entries)} залипалок -> {LIB_DIR}")
    return entries


def get_library(rebuild=False):
    if rebuild or not os.path.exists(MANIFEST):
        return prepare_library(force=rebuild)
    data = load_manifest()
    entries = [e for e in data.get("presets", []) if os.path.exists(e["file"])]
    if not entries:
        return prepare_library()
    return entries


def choose(entries, count, names=None, seed=None):
    """Return a list of library entries (dicts) for the clips."""
    by_id = {e["id"]: e for e in entries}
    by_title = {e["title"].lower(): e for e in entries}
    pool = entries
    if names:
        if isinstance(names, str):
            names = [n.strip() for n in names.split(",") if n.strip()]
        chosen = []
        for n in names:
            e = by_id.get(n) or by_title.get(n.lower())
            if not e:
                raise ValueError("Неизвестная залипалка: %r. Доступны: %s" %
                                 (n, ", ".join(e["id"] for e in entries)))
            chosen.append(e)
        # если передали меньше имён, чем клипов — добираем случайными без повторов
        used = {e["id"] for e in chosen}
        rest = [e for e in pool if e["id"] not in used]
        rng = random.Random(seed)
        rng.shuffle(rest)
        while len(chosen) < count:
            if not rest:
                rest = list(pool)
            chosen.append(rest.pop())
        return chosen[:count]
    rng = random.Random(seed)
    candidates = list(pool)
    rng.shuffle(candidates)
    out = []
    while len(out) < count:
        if not candidates:
            candidates = list(pool)
            rng.shuffle(candidates)
        out.append(candidates.pop())
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    prepare_library(force=args.force, only=args.only)
