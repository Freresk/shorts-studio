"""Однокнопочная автоматическая нарезка Shorts.

Что делает:
  1. принимает локальный видеофайл или ссылку (Twitch VOD — оптимально, другие ссылки — через yt-dlp);
  2. расшифровывает речь по словам (faster-whisper на GPU) и ищет лучшие моменты по ВСЕМУ видео;
  3. берёт залипалки из локального кэша (без повторной записи);
  4. накладывает кинетические субтитры, собирает видео «сверху видео + снизу залипалка»;
  5. рендерит N клипов параллельно;
  6. сам убирает весь временный мусор (сырьё, лишние моменты, промежуточные рендеры).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import wave
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ORIG_CWD = Path.cwd()
os.chdir(ROOT)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import shorts_config as sc
from caption_positions import normalize as normalize_subtitle_pos
from video_zoom import (normalize as normalize_zoom, removes_blur as zoom_removes_blur,
                        progress as zoom_progress)

FFMPEG = str(ROOT / "video-tools" / "bin" / "ffmpeg.exe")
FFPROBE = str(ROOT / "video-tools" / "bin" / "ffprobe.exe")
OUTPUT_ROOT = sc.OUTPUT_ROOT
TEMP_ROOT = ROOT / "shorts-temp"
DEFAULT_MODEL = ROOT / "video-tools" / "models" / "faster-whisper-large-v3-turbo"
SMALL_MODEL = ROOT / "video-tools" / "models" / "faster-whisper-small"
FPS = 30
LAYOUT_TITLES = {
    "classic": "25 на 75 + залипалка: видео сверху + залипалка снизу",
    "split": "50/50: видео и залипалка поровну",
    "blur": "без залипалки: видео в центре на размытом фоне",
    "streamer": "стример: вебка сверху + экран стримера снизу",
}


def say(msg=""):
    print(msg, flush=True)


def fmt_time(sec):
    sec = max(0, int(round(float(sec))))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def run(cmd, env=None, timeout=None, text=False):
    r = subprocess.run(cmd, capture_output=True, text=text, encoding="utf-8" if text else None,
                       errors="replace" if text else None, env=env, timeout=timeout)
    if r.returncode != 0:
        out = r.stderr if r.stderr is not None else b""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        raise RuntimeError("команда не удалась: %s\n%s" % (" ".join(str(x) for x in cmd[:8]), out[-1500:]))
    return r


def probe_local(path: Path, require_audio: bool = True) -> dict:
    r = run([FFPROBE, "-v", "error", "-show_entries",
             "format=duration:stream=index,codec_type,width,height,r_frame_rate,duration", "-of", "json", str(path)], text=True)
    info = json.loads(r.stdout)
    dur = float(info.get("format", {}).get("duration") or 0)
    v = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not v:
        raise RuntimeError("в файле нет видеодорожки: " + str(path))
    if require_audio and not a:
        raise RuntimeError("в файле нет аудиодорожки (без речи субтитры и поиск моментов не работают): " + str(path))
    return {"duration": dur, "width": v[0].get("width"), "height": v[0].get("height"),
            "r_frame_rate": v[0].get("r_frame_rate")}


def extract_audio_16k(source: Path, out_wav: Path):
    run([FFMPEG, "-v", "error", "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(out_wav)])
    return out_wav


def prepare_gpu_env():
    """ctranslate2 ищет cuBLAS/cuDNN в PATH — добавляем наши локальные DLL."""
    parts = str(Path(ROOT / "video-tools" / "cuda" / "bin")) + ";" + \
            str(Path(ROOT / ".python313" / "Lib" / "site-packages" / "ctranslate2"))
    os.environ["PATH"] = parts + ";" + os.environ.get("PATH", "")


def transcribe_wav(audio_wav: Path, out_json: Path, language="ru", initial_prompt=None, verbose=True) -> dict:
    """faster-whisper large-v3-turbo на GPU (fallback — small на CPU)."""
    prepare_gpu_env()
    import numpy as np
    from faster_whisper import WhisperModel

    with wave.open(str(audio_wav), "rb") as w:
        assert w.getnchannels() == 1 and w.getframerate() == 16000 and w.getsampwidth() == 2
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    total = len(audio) / 16000.0

    t0 = time.time()
    device = "cuda"
    compute_type = "float16"
    model_path = DEFAULT_MODEL
    try:
        model = WhisperModel(str(model_path), device="cuda", compute_type="float16")
    except Exception as e:
        if verbose:
            say("  ! GPU-расшифровка недоступна (%s), переключаюсь на CPU small" % str(e)[:150])
        model = WhisperModel(str(SMALL_MODEL), device="cpu", compute_type="int8",
                             cpu_threads=max(4, (os.cpu_count() or 8) - 2))
        device, compute_type = "cpu", "int8"
    if verbose:
        say(f"  модель загружена за {time.time() - t0:.1f} с ({device}/{compute_type}); расшифровываю {fmt_time(total)}...")

    lang = None if language in (None, "", "auto") else language
    t1 = time.time()
    segments, info = model.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True,
                                      condition_on_previous_text=False, beam_size=5,
                                      initial_prompt=initial_prompt)
    result = {"segments": [], "language": info.language, "duration": info.duration,
              "model": str(model_path if device == "cuda" else SMALL_MODEL), "device": device}
    last_print = -1.0
    for seg in segments:
        words = [{"start": round(float(w.start), 3), "end": round(float(w.end), 3),
                  "word": w.word, "probability": round(float(w.probability), 3)} for w in (seg.words or [])]
        result["segments"].append({"start": round(float(seg.start), 3), "end": round(float(seg.end), 3),
                                   "text": seg.text, "words": words})
        if verbose and seg.end - last_print >= 20:
            last_print = seg.end
            say(f"    ... {fmt_time(seg.end)} / {fmt_time(total)}")
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    result["_elapsed"] = round(time.time() - t1, 1)
    if verbose:
        say(f"  расшифровка готова: {len(result['segments'])} сегментов, {len(result['segments']) and sum(len(s['words']) for s in result['segments']) or 0} слов, {result['_elapsed']:.1f} с")
    return result


# ---------------------------------------------------------------------------
#  выбор моментов
# ---------------------------------------------------------------------------
def parse_ts(text: str) -> float:
    text = text.strip().replace(",", ".")
    parts = text.split(":")
    if len(parts) == 1:
        return float(parts[0])
    sec = 0.0
    for p in parts:
        sec = sec * 60 + float(p)
    return sec


def parse_ranges(spec: str):
    out = []
    for piece in spec.split(","):
        piece = piece.strip().replace("–", "-").replace("—", "-")
        if not piece:
            continue
        m = re.match(r"^(.+?)\s*-\s*(.+)$", piece)
        if not m:
            raise ValueError("не понимаю диапазон: " + piece)
        a, b = parse_ts(m.group(1)), parse_ts(m.group(2))
        if b <= a:
            raise ValueError("конец раньше начала: " + piece)
        out.append((a, b))
    return out


def fallback_equal_ranges(duration: float, count: int, length: float):
    """Если умный отбор не смог набрать count окон (обычно очень короткое видео)."""
    fit = int(math.floor(duration / length + 1e-6))
    actual = max(1, min(count, fit if fit > 0 else 1))
    step = duration / actual
    if actual == 1:
        return [(0.0, min(duration, length))], 1
    ranges = []
    for k in range(actual):
        s = k * step
        e = min(duration, s + length) if step >= length else (k + 1) * step
        ranges.append((round(s, 3), round(e, 3)))
    return ranges, actual


def choose_ranges(smart_mod, transcript_path: Path, audio_wav: Path, duration: float,
                  count: int, length: float, tolerance: float, range_spec=None):
    if range_spec:
        rr = parse_ranges(range_spec)
        if not rr:
            raise ValueError("не указаны моменты для ручной нарезки")
        for a, b in rr:
            if a >= duration:
                raise ValueError(
                    f"момент {fmt_time(a)}–{fmt_time(b)} начинается за пределами видео "
                    f"({fmt_time(duration)})"
                )
        selected = [{"start": a, "end": b, "score": None, "reasons": ["указано вручную"],
                     "first": "", "last": "", "features": {}, "manual": True} for a, b in rr]
        # Тот же формат, что и у умного отбора: список моментов + кандидаты + реплики.
        return selected, [], []
    selected, rows, sentences = smart_mod.pick_highlights(str(transcript_path), str(audio_wav), count=count,
                                                          length=length, tolerance=tolerance)
    if len(selected) < count:
        # Видео короткое для count полноценных окон. Пытаемся уменьшить count, затем равные куски.
        fit = int(math.floor(duration / max(1.0, length - tolerance) + 1e-6))
        target = max(1, min(count, fit))
        if target >= 1 and (target < count or len(selected) < target):
            if target < count:
                say(f"  ! Видео короткое: смогу сделать {target} клип(а) вместо {count}.")
            selected2, rows, sentences = smart_mod.pick_highlights(str(transcript_path), str(audio_wav), count=target,
                                                                    length=length, tolerance=tolerance)
            if len(selected2) >= target:
                selected, count = selected2, target
            else:
                ranges, actual = fallback_equal_ranges(duration, target, length)
                selected = [{"start": a, "end": b, "score": 0.0, "reasons": ["запасной режим: равные части"],
                             "first": "", "last": "", "features": {}} for a, b in ranges]
                count = actual
                rows = []
        else:
            ranges, actual = fallback_equal_ranges(duration, count, length)
            selected = [{"start": a, "end": b, "score": 0.0, "reasons": ["запасной режим: равные части"],
                         "first": "", "last": "", "features": {}} for a, b in ranges]
            count = actual
            rows = []
    if not selected:
        raise RuntimeError("не удалось подобрать ни одного момента")
    return selected, rows, sentences


def align_selections(selected, duration: float):
    """Добавить небольшие паузы по краям и выровнять границы по кадрам 30 fps."""
    out = []
    max_frame = int(math.floor(duration * FPS + 1e-6))
    for r in selected:
        fallback = ("запасной режим: равные части" in (r.get("reasons") or [])) or bool(r.get("manual"))
        if fallback:
            s0, e0 = max(0.0, float(r["start"])), min(duration, float(r["end"]))
        else:
            s0 = max(0.0, float(r["start"]) - 0.15)
            e0 = min(duration, float(r["end"]) + 0.30)
        sf = max(0, int(math.floor(s0 * FPS + 1e-6)))
        ef = min(max_frame, int(math.ceil(e0 * FPS - 1e-6)))
        if ef - sf < FPS:  # меньше секунды — бессмысленно
            continue
        r2 = dict(r)
        r2.update({"start_frame": sf, "end_frame": ef, "clip_start": sf / FPS, "clip_end": ef / FPS,
                   "nframes": ef - sf, "duration": round((ef - sf) / FPS, 3)})
        out.append(r2)
    return out


# ---------------------------------------------------------------------------
#  подготовка/рендер и склейка результата
# ---------------------------------------------------------------------------
def _prep_one(args):
    from short_renderer import make_top_clip, make_clip_audio
    i, src, local_start, nframes, cdir, layout, webcam, webcam_start, zoom = args
    cdir = Path(cdir)
    cdir.mkdir(parents=True, exist_ok=True)
    top = cdir / "top.mp4"
    audio = cdir / "audio.wav"
    make_top_clip(str(src), float(local_start), int(nframes), str(top), layout=layout,
                  webcam=webcam, webcam_start=webcam_start, zoom=zoom)
    make_clip_audio(str(src), float(local_start), int(nframes), str(audio))
    return i, str(top), str(audio)


def _render_one(spec):
    from short_renderer import render_worker
    return render_worker(spec)


def make_preview_frame(clips, out_path: Path):
    """Одна картинка-превью: по одному кадру из каждого клипа."""
    from PIL import Image, ImageDraw
    try:
        from design import font
    except Exception:
        font = lambda style, size: None
    frames = []
    for c in clips:
        out = c["file"]
        # берём кадр на 40% длительности
        t = max(0.1, c["duration"] * 0.4)
        tmp = out.parent / f"_thumb_{c['index']}.png"
        r = subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(out), "-frames:v", "1", str(tmp)],
                           capture_output=True)
        if r.returncode != 0 or not tmp.exists():
            continue
        frames.append((Image.open(tmp).convert("RGB"), c))
    if not frames:
        return None
    tw, th = 351, 624
    gap, margin, top = 26, 30, 68
    n = len(frames)
    cols = min(n, 4)
    rows = (n + cols - 1) // cols
    cell_h = th + 96
    W = margin * 2 + tw * cols + gap * (cols - 1)
    H = top + rows * cell_h + 8
    canvas = Image.new("RGB", (W, H), (7, 16, 39))
    d = ImageDraw.Draw(canvas)
    headline = "АВТОНАРЕЗКА SHORTS  •  ПРЕВЬЮ" if W >= 700 else "SHORTS  •  ПРЕВЬЮ"
    d.text((margin, 18), headline, font=font("Bold", 22), fill=(190, 207, 255))
    def wrap_title(text, fnt, max_w, max_lines=2):
        out, cur = [], ""
        for word in str(text).split():
            cand = (cur + " " + word).strip()
            if cur and d.textlength(cand, font=fnt) > max_w:
                out.append(cur)
                cur = word
                if len(out) >= max_lines:
                    break
            else:
                cur = cand
        if cur and len(out) < max_lines:
            out.append(cur)
        if out and len(out) == max_lines and len(" ".join(out).split()) < len(str(text).split()):
            out[-1] = out[-1].rstrip(" .,;:—-") + "…"
        return out

    for i, (im, c) in enumerate(frames):
        row, col = divmod(i, cols)
        x = margin + col * (tw + gap)
        y = top + row * cell_h
        im = im.resize((tw, th), Image.Resampling.LANCZOS)
        canvas.paste(im, (x, y))
        d.rounded_rectangle((x - 2, y - 2, x + tw + 1, y + th + 1), radius=8, outline=(91, 137, 241), width=2)
        title = str(c.get("title") or f"Клип #{c['index']}").strip()
        f_title = font("Bold", 17)
        for li, line in enumerate(wrap_title(title, f_title, tw - 16, 2)):
            d.text((x + tw // 2, y + th + 18 + li * 22), line, font=f_title,
                   fill=(239, 244, 255), anchor="mm")
        label = f"#{c['index']}  •  {fmt_time(c['clip_start'])}–{fmt_time(c['clip_end'])}"
        d.text((x + tw // 2, y + th + 72), label, font=font("Medium", 14), fill=(255, 222, 100), anchor="mm")
        try:
            (out.parent / f"_thumb_{c['index']}.png").unlink()
        except Exception:
            pass
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, quality=92)
    return out_path


def write_job_readme(out_dir: Path, source_meta: dict, clips: list[dict], layout: str = "classic"):
    lines = ["# Автоматическая нарезка Shorts", ""]
    lines.append("**Источник:** " + str(source_meta.get("title") or source_meta.get("path") or ""))
    if source_meta.get("url"):
        lines.append("**Ссылка:** " + source_meta["url"])
    lines.append("**Длительность источника:** " + fmt_time(source_meta["duration"]))
    lines.append("**Раскладка:** " + LAYOUT_TITLES.get(layout, layout))
    lines.append("")
    if layout == "blur":
        lines.append("Клипы ищутся автоматически по всей расшифровке. Видео — по центру, сверху и снизу — размытый фон из этого же видео; без залипалки.")
    elif layout == "split":
        lines.append("Клипы ищутся автоматически по всей расшифровке. Экран разделён 50/50: верхняя половина — видео (в размытой подложке), нижняя — залипалка; субтитры у стыка.")
    elif layout == "streamer":
        lines.append("Клипы ищутся автоматически по всей расшифровке. Формат стримера: сверху — вебка (второй файл), снизу — экран стримера (основной источник); без залипалки. Звук — из основного источника.")
    else:
        lines.append("Клипы ищутся автоматически по всей расшифровке; границы — по паузам и предложениям. "
                     "Верх — исходное видео, низ — залипалка из локального кэша, на стыке — кинетические субтитры.")
    lines += ["", "| № | Файл | Время в источнике | Длина | Залипалка | Чем зацепил |", "|---|---|---|---|---|---|"]
    for c in clips:
        reasons = ", ".join(c.get("reasons") or []) or "—"
        lines.append(f"| {c['index']} | `{c['file'].name}` | {fmt_time(c['clip_start'])}–{fmt_time(c['clip_end'])} | "
                     f"{c['duration']:.1f} с | {c['zalipalka_title']} | {reasons} |")
    lines += ["", "## Начало каждого момента", ""]
    for c in clips:
        if c.get("first"):
            lines.append(f"- **#{c['index']}:** {c['first']}")
    lines += ["", "## Название, описание и хэштеги", ""]
    for c in clips:
        if not c.get("title"):
            continue
        lines += [f"### #{c['index']} — {c['title']}", "", "**Описание:**", "", str(c.get("description") or ""), "",
                  "**Хэштеги:** " + " ".join(c.get("hashtags") or []), ""]
        if c.get("preview_file"):
            lines.append("**Превью с названием:** `" + str(c["preview_file"]) + "`")
            lines.append("")
    lines += ["", "Формат: 1080×1920, 30 fps, H.264/AAC. Звук — оригинальный. "
              "Временные файлы, лишние кандидаты и промежуточные рендеры после работы удалены."]
    (out_dir / "описание.md").write_text("\n".join(lines), encoding="utf-8")


def cleanup_temp_root(except_dir: Path | None = None):
    if not TEMP_ROOT.exists():
        return
    for p in TEMP_ROOT.iterdir():
        if except_dir is not None and p.resolve() == except_dir.resolve():
            continue
        try:
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink()
        except Exception:
            pass


def job_slug(title: str, fallback: str) -> str:
    s = (title or fallback or "video").strip()
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s)
    s = re.sub(r"\s+", "_", s)
    s = s.strip(" ._")
    return (s[:48] or "video")


def run_job(args) -> int:
    from remote_sources import is_url, TwitchVod, download_generic_url_video, SourceError
    import smart_pick
    import short_library

    layout = (getattr(args, "layout", None) or "classic").lower()
    if layout not in ("classic", "split", "blur", "streamer"):
        raise RuntimeError("неизвестная раскладка: " + str(layout))
    subtitle_pos = normalize_subtitle_pos(getattr(args, "subtitle_pos", None))
    zoom = normalize_zoom(getattr(args, "zoom", 1.0))
    webcam_path = None
    if layout == "streamer":
        raw_webcam = (getattr(args, "webcam", None) or "").strip().strip('"').strip("'")
        if not raw_webcam:
            raise RuntimeError("Для раскладки «Стример» выбери файл вебки (--webcam).")
        wp = Path(raw_webcam).expanduser()
        if not wp.is_absolute():
            wp = ORIG_CWD / wp
        wp = wp.resolve()
        if not wp.exists() or not wp.is_file():
            raise RuntimeError("Файл вебки не найден: " + str(wp))
        webcam_path = wp
    say("  раскладка: " + LAYOUT_TITLES.get(layout, layout))
    say("  субтитры: " + subtitle_pos)
    say("  приближение исходного видео: " + str(int(round(zoom * 100))) + "%")
    if layout in ("split", "blur") and zoom > 1.0001:
        if zoom_removes_blur(layout, zoom):
            say("  блюр убран приближением: " + ("видео заполняет верхнюю половину" if layout == "split" else "видео заполняет весь кадр"))
        else:
            say(f"  блюр исчезает постепенно: {int(round(zoom_progress(zoom) * 100))}% пути (100% → 300%)")

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    cleanup_temp_root()
    if getattr(args, "output_dir", None):
        out_root = Path(args.output_dir).expanduser()
        if not out_root.is_absolute():
            out_root = ORIG_CWD / out_root
        out_root = Path(os.path.abspath(str(out_root)))
        out_root.mkdir(parents=True, exist_ok=True)
    else:
        sc.ensure_desktop_dirs()
        out_root = sc.OUTPUT_ROOT
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    tmp = TEMP_ROOT / f"{stamp}_{os.getpid()}"
    tmp.mkdir(parents=True, exist_ok=True)
    t_start = time.time()
    keep = bool(args.keep_temp)
    success = False
    try:
        raw_input = (args.input or "").strip().strip('"').strip("'")
        if not raw_input:
            raise RuntimeError("не указан файл или ссылка")
        twitch = None
        generic_url_info = None
        source_meta = {}
        local_source = None
        if is_url(raw_input):
            say("[1/7] Ссылка: читаю информацию...")
            if "twitch.tv" in raw_input.lower():
                twitch = TwitchVod(raw_input, tmp / "twitch")
                source_meta = {"title": twitch.title, "uploader": twitch.uploader, "duration": twitch.duration,
                               "url": raw_input, "kind": "twitch_vod", "format": twitch.fmt.get("format_id")}
                say(f"  Twitch VOD: {twitch.title} • {twitch.uploader} • {fmt_time(twitch.duration)} • формат {twitch.fmt.get('format_id')}")
                audio_wav = tmp / "audio16.wav"
                say("  скачиваю только аудио для расшифровки (видео — позже и только нужные куски)...")
                twitch.extract_audio_16k(audio_wav)
            else:
                full = tmp / "source_full.mp4"
                info = download_generic_url_video(raw_input, tmp, full)
                local_source = full
                source_meta = {"title": info.get("title") or "video", "uploader": info.get("uploader", ""),
                               "duration": info.get("duration") or probe_local(full)["duration"], "url": raw_input,
                               "kind": "url"}
                audio_wav = tmp / "audio16.wav"
                say("  скачано видео по ссылке; извлекаю аудио...")
                extract_audio_16k(full, audio_wav)
        else:
            p = Path(raw_input).expanduser()
            if not p.is_absolute():
                # относительно папки, откуда пользователь запустил .cmd (до chdir)
                p = (ORIG_CWD / p)
            p = p.resolve()
            if not p.exists():
                raise RuntimeError("файл не найден: " + str(p))
            local_source = p
            pinfo = probe_local(p)
            source_meta = {"title": p.stem, "uploader": "", "duration": pinfo["duration"],
                           "url": None, "kind": "local", "path": str(p)}
            say(f"[1/7] Файл: {p.name} • {fmt_time(pinfo['duration'])} • {pinfo['width']}×{pinfo['height']}")
            audio_wav = tmp / "audio16.wav"
            extract_audio_16k(p, audio_wav)
        duration = float(source_meta["duration"])
        if duration < 5:
            raise RuntimeError("слишком короткое видео")

        say("[2/7] Расшифровка речи и таймкоды слов...")
        transcript_path = tmp / "transcript.json"
        tr = transcribe_wav(audio_wav, transcript_path, language=args.language, initial_prompt=args.prompt)
        if not tr["segments"]:
            raise RuntimeError("в видео не найдено речи — субтитры и поиск моментов невозможны")

        say("[3/7] Ищу лучшие моменты по всему видео...")
        t_sel = time.time()
        selected, rows, sentences = choose_ranges(
            smart_pick, transcript_path, audio_wav, duration, args.clips, args.length, args.tolerance,
            range_spec=args.ranges,
        )
        ai_used = False
        if getattr(args, "ai", False) and not args.ranges:
            has_fallback = any("запасной режим" in (r.get("reasons") or []) for r in selected)
            if has_fallback:
                say("  ИИ-отбор пропущен: видео короткое, используется запасной режим.")
            else:
                try:
                    import llm_pick
                    if not llm_pick.has_key():
                        say("  ! ИИ-отбор включён, но API-ключ не задан — использую обычный отбор.")
                    else:
                        say("  ИИ-отбор моментов через API (это может занять до минуты)...")
                        t_ai = time.time()
                        ai_selected = llm_pick.pick_with_ai(
                            str(transcript_path), str(audio_wav), count=args.clips,
                            length=args.length, tolerance=args.tolerance,
                        )
                        if ai_selected:
                            ai_count = sum(1 for r in ai_selected if r.get("ai"))
                            fallback_count = len(ai_selected) - ai_count
                            rep = getattr(llm_pick, "LAST_PICK_REPORT", {}) or {}
                            if ai_count:
                                selected = ai_selected
                                ai_used = True
                                if fallback_count:
                                    say(f"  ИИ выбрал {ai_count} из {args.clips}; ещё {fallback_count} — добор обычным отбором.")
                                elif ai_count < args.clips:
                                    say(f"  ИИ выбрал {ai_count} из {args.clips} запрошенных; больше неперекрывающихся моментов не нашлось.")
                                else:
                                    say(f"  ИИ выбрал {ai_count} из {args.clips} (все запрошенные) за {time.time() - t_ai:.1f} с.")
                                ai_durs = [float(r["end"]) - float(r["start"]) for r in ai_selected if r.get("ai")]
                                if ai_durs:
                                    say(f"  Длительность выбора ИИ: {min(ai_durs):.1f}–{max(ai_durs):.1f} с.")
                                if rep.get("expanded"):
                                    say(f"  Короткие моменты ИИ расширены соседними фрагментами до ~{args.length:g} с: {rep['expanded']}.")
                                if rep.get("trimmed"):
                                    say(f"  Длинные моменты ИИ сокращены до ~{args.length:g} с: {rep['trimmed']}.")
                                if rep.get("rejected"):
                                    say("  Отклонено ИИ-вариантов: " + "; ".join(rep["rejected"][:3]))
                            else:
                                say(f"  ИИ не выбрал подходящих моментов за {time.time() - t_ai:.1f} с — работаю обычным отбором.")
                                if rep.get("rejected"):
                                    say("  Причины: " + "; ".join(rep["rejected"][:3]))
                                elif rep.get("returned") == 0:
                                    say("  ИИ вернул пустой список clips.")
                except Exception as e:
                    say("  ! ИИ-отбор недоступен: " + str(e)[:500])
                    say("    Использую обычный отбор.")
        selected = align_selections(selected, duration)
        if not selected:
            raise RuntimeError("не удалось получить пригодные окна для клипов")
        if webcam_path is not None:
            wmeta = probe_local(webcam_path, require_audio=False)
            need = max(float(r["clip_end"]) for r in selected)
            if float(wmeta["duration"]) + 0.25 < need:
                raise RuntimeError(
                    "Файл вебки короче выбранных моментов: вебка "
                    f"{fmt_time(wmeta['duration'])}, нужен момент до {fmt_time(need)}."
                )
            say(f"  вебка: {webcam_path.name} • {fmt_time(wmeta['duration'])} • синхронизация по времени источника")
        if twitch is not None:
            say(f"  скачиваю только выбранные сегменты Twitch: {len(selected)} шт. ...")
            parts = twitch.get_clip_sources([(r["clip_start"], r["clip_end"]) for r in selected])
        else:
            parts = None
        if args.ranges:
            count = len(selected)
        say("  выбрано:")
        for i, r in enumerate(selected, 1):
            reasons = ", ".join(r.get("reasons") or []) or "—"
            first = (r.get("first") or "").replace("\n", " ")[:140]
            score = r.get("score")
            if r.get("ai"):
                score_txt = "ИИ-отбор"
            elif score is not None:
                score_txt = f"score={score}"
            else:
                score_txt = "вручную"
            say(f"   #{i}  {fmt_time(r['clip_start'])}–{fmt_time(r['clip_end'])}  ({r['duration']:.1f} с)  {score_txt}")
            if first:
                say(f"       {first}")
            if reasons and reasons != "—":
                say(f"       зацеп: {reasons}")
        if args.show_candidates and rows:
            say("  ТОП кандидатов (для отладки):")
            for k, r in enumerate(rows[:args.show_candidates], 1):
                say(f"    {k:2d}. {fmt_time(r['start'])}–{fmt_time(r['end'])}  {r['score']:6.2f}  {(r.get('first') or '')[:90]}")

        if layout in ("blur", "streamer"):
            zalis = [None] * len(selected)
            if layout == "blur":
                say("[4/7] Раскладка без залипалки (видео в центре + блюр) — выбирать нечего.")
            else:
                say("[4/7] Формат стримера (вебка + экран) — залипалка не используется.")
        else:
            say("[4/7] Беру залипалки из кэша...")
            entries = short_library.get_library()
            zalis = short_library.choose(entries, len(selected), names=args.zalipalki, seed=args.seed)
            for i, z in enumerate(zalis, 1):
                say(f"   #{i}: {z['title']} ({z['id']}, {z['duration']:.1f} с)")

        # ---- source pieces for each clip
        say("[5/7] Готовлю видео/звук клипов и субтитры...")
        prep = []
        for i, (r, z) in enumerate(zip(selected, zalis), 1):
            cdir = tmp / f"clip_{i:02d}"
            if twitch is not None:
                src = parts[i - 1]["path"]
                local_start = parts[i - 1]["local_start"]
            else:
                src = str(local_source)
                local_start = r["clip_start"]
            prep.append((i, src, local_start, r["nframes"], cdir, layout,
                         str(webcam_path) if webcam_path is not None else None,
                         float(r["clip_start"]) if webcam_path is not None else 0.0,
                         zoom))
        prepared = {}
        with ThreadPoolExecutor(max_workers=min(len(prep), 3)) as ex:
            futs = [ex.submit(_prep_one, p) for p in prep]
            for fut in as_completed(futs):
                i, top, aud = fut.result()
                prepared[i] = (top, aud)
        say("  рендерю клипы (параллельно)...")
        specs = []
        for i, (r, z) in enumerate(zip(selected, zalis), 1):
            top, aud = prepared[i]
            out = tmp / "result" / f"{i:02d}.mp4"
            specs.append({
                "out_path": str(out), "nframes": r["nframes"], "clip_start": r["clip_start"],
                "clip_end": r["clip_end"], "transcript_path": str(transcript_path.resolve()),
                "top_path": top, "audio_path": aud,
                "zali_path": str(Path(z["file"]).resolve()) if z else "",
                "label": f"#{i}", "layout": layout, "subtitle_pos": subtitle_pos,
            })
        t_r = time.time()
        workers = max(1, min(len(specs), args.jobs or 3))
        results = {}
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_render_one, spec): spec for spec in specs}
            for fut in as_completed(futs):
                res = fut.result()
                spec = futs[fut]
                # находим номер клипа
                idx = int(Path(res["out_path"]).stem)
                results[idx] = res
                say(f"   готов клип #{idx}: {res['nframes']} кадров, {res['chunks']} фраз субтитров, {res['seconds']:.0f} с")
        say(f"  рендер занял {time.time() - t_r:.0f} с (параллельно {workers} проц.)")

        # ---- result folder (создаётся только после успешного рендера)
        result_dir = tmp / "result"
        clips_meta = []
        for i, (r, z) in enumerate(zip(selected, zalis), 1):
            clips_meta.append({
                "index": i, "file": result_dir / f"{i:02d}.mp4",
                "clip_start": r["clip_start"], "clip_end": r["clip_end"], "duration": r["duration"],
                "score": r.get("score"), "reasons": r.get("reasons") or [],
                "first": r.get("first") or "", "last": r.get("last") or "",
                "features": r.get("features") or {},
                "zalipalka": z["id"] if z else None,
                "zalipalka_title": z["title"] if z else "— (без залипалки)",
                "ai": bool(r.get("ai")), "llm_title": r.get("llm_title") or "",
                "ai_expanded": bool(r.get("ai_expanded")), "ai_trimmed": bool(r.get("ai_trimmed")),
                "ai_original_duration": r.get("ai_original_duration"),
                "text": r.get("text") or "",
            })
        try:
            import publish_meta
            pub_lines, pub_note = publish_meta.generate_metadata(clips_meta, source_meta)
            say("  " + pub_note)
            for pline in pub_lines:
                say(pline)
            publish_meta.write_publication_files(clips_meta, result_dir)
        except Exception as e:
            say("  (названия/описания/превью с названием не сделаны: %s)" % str(e)[:250])
        try:
            make_preview_frame(clips_meta, result_dir / "превью.jpg")
        except Exception as e:
            say("  (превью не сделано: %s)" % e)
        # manifest
        manifest = {
            "created": datetime.now().isoformat(timespec="seconds"),
            "source": source_meta,
            "layout": layout,
            "subtitle_pos": subtitle_pos,
            "zoom": zoom,
            "zoom_percent": int(round(zoom * 100)),
            "blur_removed": bool(zoom_removes_blur(layout, zoom)),
            "blur_fade": round(zoom_progress(zoom) if layout in ("split", "blur") else 0.0, 4),
            "webcam": webcam_path.name if webcam_path is not None else None,
            "publish_meta_ai": any(bool(c.get("meta_ai")) for c in clips_meta),
            "selection_mode": "manual" if args.ranges else ("auto-llm" if ai_used else "auto-smart"),
            "ai_used": ai_used,
            "clips": [{**{k: v for k, v in c.items() if k not in ("file", "text")}, "file": c["file"].name}
                      for c in clips_meta],
            "subtitles": "word-level captions, yellow active word; position: " + subtitle_pos,
            "zalipalki_library_license": "MIT — yurchik228336/zalipalki",
        }
        (result_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        write_job_readme(result_dir, source_meta, clips_meta, layout=layout)

        say("[6/7] Сохраняю результат...")
        out_root.mkdir(parents=True, exist_ok=True)
        slug = job_slug(source_meta.get("title", ""), local_source.stem if local_source and source_meta.get("kind") == "local" else "video")
        base_name = f"{slug}_{stamp}"
        final_dir = out_root / base_name
        n = 2
        while final_dir.exists():
            final_dir = out_root / f"{base_name}_{n}"
            n += 1
        shutil.move(str(result_dir), str(final_dir))
        success = True

        say("[7/7] " + ("Оставляю временные файлы (--keep-temp)." if keep else "Убираю временные файлы..."))
        say("")
        say("ГОТОВО!  " + str(final_dir))
        for i in range(len(clips_meta)):
            say("   " + final_dir.name + "\\" + f"{i+1:02d}.mp4")
        say(f"Всего: {time.time() - t_start:.0f} с (расшифровка+поиск+рендер+очистка).")
        return 0
    finally:
        if not success:
            say("")
            say("Не получилось. Временные файлы " + ("оставлены: " + str(tmp) if keep else "удалены."))
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)
            if TEMP_ROOT.exists() and not any(TEMP_ROOT.iterdir()):
                try:
                    TEMP_ROOT.rmdir()
                except Exception:
                    pass
        else:
            say("Временные файлы оставлены (--keep-temp): " + str(tmp))


def ask_interactive(args):
    say("=" * 62)
    say("  АВТОНАРЕЗКА SHORTS  —  видео + залипалка + субтитры")
    say("=" * 62)
    say("Перетащи видео или вставь ссылку Twitch VOD (Enter — выход).")
    try:
        value = input("Видео или ссылка: ").strip().strip('"').strip("'")
    except EOFError:
        value = ""
    if not value:
        return False
    args.input = value
    try:
        c = input(f"Сколько клипов? [{args.clips}]: ").strip()
        if c:
            args.clips = max(1, int(c))
    except Exception:
        pass
    try:
        l = input(f"Длина клипа в секундах? [{args.length:g}]: ").strip().replace(",", ".")
        if l:
            args.length = max(10.0, min(60.0, float(l)))
    except Exception:
        pass
    return True


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Автонарезка Shorts: лучшие моменты по всему видео + залипалки + субтитры")
    ap.add_argument("input", nargs="?", help="видеофайл или ссылка (Twitch VOD и др.)")
    ap.add_argument("--clips", type=int, default=3, help="сколько клипов (по умолчанию 3)")
    ap.add_argument("--length", type=float, default=60.0, help="желаемая длина клипа, сек (по умолчанию 60)")
    ap.add_argument("--tolerance", type=float, default=4.5, help="допуск длины при поиске границ предложений")
    ap.add_argument("--zalipalki", default=None, help="через запятую id/названия залипалок; по умолчанию случайные разные")
    ap.add_argument("--seed", type=int, default=None, help="сид случайного выбора залипалок")
    ap.add_argument("--ranges", default=None, help='ручные диапазоны: "0:30-1:30, 10:00-11:00"')
    ap.add_argument("--layout", choices=["classic", "split", "blur", "streamer"], default="classic",
                    help="раскладка: classic — 25/75 видео+залипалка; split — 50/50; blur — без залипалки, видео в центре на блюре; streamer — вебка сверху + экран стримера снизу (нужен --webcam)")
    ap.add_argument("--webcam", default=None,
                    help="файл вебки для раскладки streamer; синхронизируется с основным видео по времени источника")
    ap.add_argument("--subtitle-pos", choices=["bottom", "below_middle", "middle"], default="below_middle",
                    help="вертикальное положение субтитров: bottom — снизу; below_middle — ниже середины; middle — посередине")
    ap.add_argument("--zoom", type=float, default=1.0,
                    help="приближение исходного видео: 1.0 = 100%%, 1.25 = 125%%; от 1.0 до 3.0 (центр кадра)")
    ap.add_argument("--ai", action="store_true", help="ИИ-отбор моментов через OpenAI-совместимый API (настройки в ai_settings.json)")
    ap.add_argument("--output-dir", default=None, help="куда сохранять готовые клипы (по умолчанию — Рабочий стол\\Shorts\\Готовые)")
    ap.add_argument("--keep-temp", action="store_true", help="не удалять временные файлы (для отладки)")
    ap.add_argument("--jobs", type=int, default=3, help="сколько клипов рендерить параллельно")
    ap.add_argument("--language", default="ru", help="язык речи (ru по умолчанию; auto — определить)")
    ap.add_argument("--prompt", default=None, help="подсказка распознаванию (имена, термины)")
    ap.add_argument("--show-candidates", type=int, default=0, help="показать ТОП-N кандидатов")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()
    if not args.input:
        if not sys.stdin.isatty():
            ap.print_help()
            return 2
        if not ask_interactive(args):
            return 0
    try:
        return run_job(args)
    except Exception as e:
        say("")
        say("ОШИБКА: " + str(e))
        if args.debug:
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
