"""Загрузка исходников для автоматического пайплайна.

- Twitch VOD: yt-dlp берёт метаданные и Audio_Only (для расшифровки), затем
  собственный HLS-загрузчик скачивает только сегменты выбранных моментов.
  Полный VOD видео не скачивается.
- Прочие ссылки: запасной вариант — полное скачивание через yt-dlp.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parents[2]
YTDLP = str(ROOT / "video-tools" / "bin" / "yt-dlp.exe")
FFMPEG = str(ROOT / "video-tools" / "bin" / "ffmpeg.exe")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


class SourceError(RuntimeError):
    pass


def is_url(text: str) -> bool:
    return bool(re.match(r"^https?://", text.strip(), re.I))


def _ytdlp_env(work_dir: Path) -> dict:
    env = os.environ.copy()
    tmp = Path(work_dir).resolve() / "_sys_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env["TEMP"] = str(tmp)
    env["TMP"] = str(tmp)
    return env


def _run(cmd, env=None, timeout=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=timeout)
    if r.returncode != 0:
        raise SourceError("команда не удалась (%s): %s\n%s" % (r.returncode, " ".join(str(c) for c in cmd[:8]), (r.stderr or "")[-1200:]))
    return r


def ytdlp_info(url: str, work_dir: Path) -> dict:
    env = _ytdlp_env(work_dir)
    out = work_dir / "meta.json"
    r = subprocess.run([YTDLP, "--no-warnings", "--skip-download", "--dump-single-json", url],
                       capture_output=True, env=env, timeout=180)
    if r.returncode != 0:
        raise SourceError("yt-dlp не смог прочитать ссылку: " + r.stderr.decode("utf-8", "replace")[-1000:])
    # yt-dlp prints UTF-8 JSON to stdout
    text = r.stdout.decode("utf-8", "replace")
    try:
        info = json.loads(text)
    except Exception as e:
        out.write_bytes(r.stdout)
        raise SourceError("не удалось разобрать ответ yt-dlp: %s" % e)
    out.write_text(text, encoding="utf-8")
    return info


def _select_vod_format(info: dict) -> dict:
    formats = info.get("formats") or []
    cands = []
    for f in formats:
        if f.get("ext") != "mp4":
            continue
        if f.get("vcodec") in (None, "none") or f.get("acodec") in (None, "none"):
            continue
        h = f.get("height") or 0
        if h <= 1080 and f.get("url"):
            cands.append(f)
    if not cands:
        raise SourceError("Twitch не отдал подходящих mp4-форматов (возможно, запись приватная или удалена)")
    # максимальное разрешение, затем битрейт (Source-вариант)
    cands.sort(key=lambda f: (f.get("height") or 0, f.get("fps") or 0, f.get("tbr") or 0))
    return cands[-1]


def download_audio_only(info: dict, url: str, work_dir: Path, out_wav_16k: Path) -> None:
    """Скачать аудио всего VOD через нативный HLS-загрузчик yt-dlp и сделать 16кГц WAV."""
    env = _ytdlp_env(work_dir)
    audio_id = None
    for f in info.get("formats") or []:
        if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none"):
            if f.get("format_id") == "Audio_Only":
                audio_id = f["format_id"]
                break
            if audio_id is None:
                audio_id = f["format_id"]
    if not audio_id:
        raise SourceError("Twitch не отдал аудиодорожку для расшифровки")
    pattern = str(work_dir / "audio_only.%(ext)s")
    cmd = [YTDLP, "--no-warnings", "--no-progress", "--downloader", "native", "-f", audio_id,
           "-o", pattern, url]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=1800)
    if r.returncode != 0:
        raise SourceError("не удалось скачать аудио VOD: " + (r.stderr or r.stdout)[-1200:])
    files = sorted(work_dir.glob("audio_only.*"))
    files = [p for p in files if p.suffix != ".part"]
    if not files:
        raise SourceError("yt-dlp не создал файл аудио VOD")
    src = files[0]
    _run([FFMPEG, "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav_16k)])
    return None


# --------------------------- Twitch HLS selective download ---------------------------

def _parse_hls(text: str, base_url: str):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if any(l.startswith("#EXT-X-STREAM-INF") for l in lines):
        # master playlist — выбрать вариант с максимальным BANDWIDTH
        variants = []
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF"):
                m = re.search(r"BANDWIDTH=(\d+)", line)
                bw = int(m.group(1)) if m else 0
                if i + 1 < len(lines):
                    variants.append((bw, urljoin(base_url, lines[i + 1])))
        if not variants:
            raise SourceError("пустой master-playlist Twitch")
        variants.sort()
        return ("master", variants[-1][1])
    segs = []
    dur = None
    for line in lines:
        if line.startswith("#EXTINF:"):
            dur = float(line.split(":", 1)[1].split(",")[0])
        elif line.startswith("#"):
            continue
        else:
            segs.append((urljoin(base_url, line), float(dur or 0.0)))
            dur = None
    if not segs:
        raise SourceError("в Twitch-плейлисте нет сегментов")
    return ("media", segs)


def fetch_media_playlist(url: str, headers: dict, work_dir: Path, timeout: float = 40.0):
    r = requests.get(url, headers=headers, timeout=timeout)
    if r.status_code != 200:
        raise SourceError("плейлист Twitch вернул HTTP %s" % r.status_code)
    kind, data = _parse_hls(r.text, r.url)
    if kind == "master":
        r2 = requests.get(data, headers=headers, timeout=timeout)
        if r2.status_code != 200:
            raise SourceError("вариант плейлиста Twitch вернул HTTP %s" % r2.status_code)
        kind, data = _parse_hls(r2.text, r2.url)
        if kind != "media":
            raise SourceError("не удалось дойти до media-playlist Twitch")
    (work_dir / "twitch_manifest.m3u8").write_text(r.text, encoding="utf-8")
    return data  # list[(url, duration)]


def download_vod_range(segs, start: float, end: float, headers: dict, out_ts: Path, workers: int = 8):
    """Download only HLS segments covering [start, end] and return (path, local_start, duration)."""
    starts = [0.0]
    for _, dur in segs:
        starts.append(starts[-1] + dur)
    total = starts[-1]
    if end > total + 1.0:
        raise SourceError("запрошенный момент %.1f–%.1f выходит за длительность записи %.1f" % (start, end, total))
    end = min(end, total)
    first = next(i for i in range(len(segs)) if starts[i + 1] > start + 1e-6)
    last = next(i for i in range(len(segs) - 1, -1, -1) if starts[i] < end - 1e-6)
    indexes = list(range(first, last + 1))
    results = {}

    def get(i):
        url, dur = segs[i]
        r = requests.get(url, headers=headers, timeout=90)
        if r.status_code != 200:
            raise SourceError("сегмент Twitch %d вернул HTTP %s" % (i, r.status_code))
        return i, r.content

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(get, i) for i in indexes]
        for fut in futs:
            i, content = fut.result()
            results[i] = content
    ts_data = b"".join(results[i] for i in indexes)
    # ffmpeg читает склеенный MPEG-TS; сохраняем с .ts
    out_ts.parent.mkdir(parents=True, exist_ok=True)
    out_ts.write_bytes(ts_data)
    seg_start = starts[first]
    local_start = max(0.0, start - seg_start)
    return str(out_ts), local_start, min(end, starts[last + 1]) - seg_start


class TwitchVod:
    def __init__(self, url: str, work_dir: Path):
        self.url = url
        self.work_dir = Path(work_dir)
        self.info = ytdlp_info(url, self.work_dir)
        self.title = self.info.get("title") or "twitch_vod"
        self.duration = float(self.info.get("duration") or 0)
        self.uploader = self.info.get("uploader") or ""
        self.live_status = self.info.get("live_status")
        if self.live_status in ("is_live", "is_upcoming"):
            raise SourceError("это прямой эфир, а не запись. Для автоматического поиска моментов нужна запись (VOD); ссылка вида twitch.tv/videos/<id>")
        if self.duration <= 0:
            raise SourceError("Twitch-запись пустая или недоступна")
        self.fmt = _select_vod_format(self.info)
        headers = dict(self.fmt.get("http_headers") or {})
        headers.setdefault("User-Agent", UA)
        self.headers = headers
        self.segs = fetch_media_playlist(self.fmt["url"], self.headers, self.work_dir)
        self.total = sum(d for _, d in self.segs)
        if abs(self.total - self.duration) > 5:
            # длительность из EXTINF надёжнее для расчёта сегментов
            self.duration = self.total
        self._audio_done = False

    def extract_audio_16k(self, out_wav: Path):
        download_audio_only(self.info, self.url, self.work_dir, out_wav)
        self._audio_done = True

    def get_clip_sources(self, ranges: list[tuple[float, float]]):
        """Download only chosen ranges; return list of (ts_path, local_start, nframes_duration)."""
        out = []
        for i, (s, e) in enumerate(ranges, 1):
            ts = self.work_dir / f"source_part_{i:02d}.ts"
            path, local_start, seg_dur = download_vod_range(self.segs, s, e, self.headers, ts)
            out.append({"path": path, "local_start": local_start, "part_duration": seg_dur,
                        "orig_start": s, "orig_end": e})
        return out


def download_generic_url_video(url: str, work_dir: Path, out_mp4: Path) -> dict:
    """Fallback для не-Twitch ссылок: полное скачивание лучшего mp4 (<=1080p) через yt-dlp."""
    info = ytdlp_info(url, work_dir)
    if info.get("live_status") in ("is_live", "is_upcoming"):
        raise SourceError("прямые эфиры в этой версии не поддерживаются; пришли запись (VOD)")
    env = _ytdlp_env(work_dir)
    fmt = "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]/best"
    cmd = [YTDLP, "--no-warnings", "--no-progress", "-f", fmt, "--merge-output-format", "mp4",
           "-o", str(work_dir / "source_full.%(ext)s"), url]
    # merge requires ffmpeg; yt-dlp will find our ffmpeg through --ffmpeg-location
    cmd[1:1] = ["--ffmpeg-location", str(ROOT / "video-tools" / "bin")]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=3600)
    files = sorted(work_dir.glob("source_full.*"))
    files = [p for p in files if p.suffix not in (".part", ".ytdl")]
    if r.returncode != 0 or not files:
        raise SourceError("не удалось скачать видео по ссылке: " + (r.stderr or r.stdout or "")[-1200:])
    shutil.copyfile(files[0], out_mp4)
    return {"title": info.get("title") or out_mp4.stem, "duration": float(info.get("duration") or 0),
            "uploader": info.get("uploader") or "", "info": info}
