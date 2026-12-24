"""Автоматический отбор ярких моментов по всей расшифровке видео.

Работает полностью локально, без LLM и API: считает эмоциональность речи по
тексту (смех, мат, восклицания, вопросы, «хук» в начале), плотность речи,
длительность, а также громкость/пики звука. Кандидаты — окна примерно заданной
длины, начинающиеся и заканчивающиеся на границах предложений/пауз.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import wave
from dataclasses import dataclass, field

import numpy as np

# ---------- regex/lexicon ----------
# Сильные/эмоциональные слова и типичные «зацепки» для стримов.
STRONG_PATTERNS = [
    (r"бля(?:ть|дь)?", 1.6), (r"нахуй|на хуй", 1.6), (r"хуй|хуя|хуи|хуёв|хуев", 1.5),
    (r"пизд\w*", 1.6), (r"ебат\w*|ебан\w*|ебуч\w*|ебу\b|уеб\w*", 1.5),
    (r"оху\w*|аху\w*|хуяк\w*", 1.3), (r"нихуя|нифига|ни хрена", 1.2),
    (r"жест[ьк]\w*|жёстк\w*", 1.0), (r"смешн\w*|прикол\w*|порж\w*|ржу\w*", 1.1),
    (r"смех|ахах\w*|хаха\w*|ха-ха|хех\w*|лол\b", 1.2),
    (r"имба|топ\b|гений|легенд\w*|эпик\w*|шедевр\w*", 0.8),
    (r"сдох\w*|умер\w*|смерт\w*|убил\w*|взорв\w*|сломал\w*|пробил\w*", 0.8),
    (r"побед\w*|проиграл\w*|рекорд\w*|впервые", 0.6),
    (r"секрет\w*|главное|самое важное|смотри(?:те)?\b|представь\w*", 0.6),
    (r"неожидан\w*|внезапн\w*|реально\b|на самом деле|оказывается", 0.7),
    (r"проблем\w*|решени\w*|ошибк\w*|совет\w*|лайфхак\w*", 0.6),
    (r"да ладно|ничего себе|обалдеть|кошмар|ужас\b|восторг\w*", 0.8),
    (r"ненавиж\w*|бесит\w*|достал\w*|зачем\b|почему\b|что будет|что это", 0.5),
]
STRONG_RE = [(re.compile(p, re.IGNORECASE), w) for p, w in STRONG_PATTERNS]
LAUGH_RE = re.compile(r"(?:а?х[аеио]){2,}|лол\b|ржу\w*|порж\w*|смех", re.IGNORECASE)
HOOK_START_RE = re.compile(
    r"^(?:ну\s+|а\s+|вот\s+|так\s+|короче\s+|смотри(?:те)?\s+|представь(?:те)?\s+)?"
    r"(?:почему|как|что|кто|зачем|где|когда|правда ли|вы знали|а что если|самое|главное|никто|все|ни один)",
    re.IGNORECASE,
)
AD_STRONG_RE = re.compile(
    r"промокод|промо\s*код|k[\s-]?crop|розыгрыш|пополни\w*\s+баланс|спонсор|"
    r"ссылк\w*\s+(?:на|под)\s+(?:ролик|видео|описан)|в\s+описании|подпис\w*\s+на\s+канал|"
    r"постав\w*\s+лайк|рекламн\w*\s+(?:интеграц|ролик)",
    re.IGNORECASE,
)
AD_SOFT_RE = re.compile(
    r"долларов|руб(?:ль|лей|ля)|кошел[её]к|баланс|бонус|депозит|регистрац|телеграм|"
    r"лайк\w*|коммент\w*|выигрыш|ставк[аи]|ссылка под|ссылка в описан",
    re.IGNORECASE,
)


@dataclass
class Sentence:
    start: float
    end: float
    text: str
    words: list = field(default_factory=list)
    hard_start: bool = True
    hard_end: bool = True


def _word_text(w) -> str:
    return str(w.get("word", w.get("text", ""))).strip()


def load_words(transcript_path: str) -> list[dict]:
    with open(transcript_path, encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for seg in data.get("segments", []):
        for w in seg.get("words") or []:
            txt = _word_text(w)
            if not txt or txt in {"...", "…"}:
                continue
            out.append({"start": float(w["start"]), "end": float(w["end"]), "word": txt})
    out.sort(key=lambda x: x["start"])
    return out


def build_sentences(words: list[dict]) -> list[Sentence]:
    sentences: list[Sentence] = []
    cur: list[dict] = []
    next_hard_start = True

    def finish(hard_end: bool):
        nonlocal cur, next_hard_start
        if not cur:
            return
        text = " ".join(_word_text(w) for w in cur)
        text = re.sub(r"\s+([,.!?;:])", r"\1", text).strip()
        sentences.append(Sentence(cur[0]["start"], cur[-1]["end"], text, list(cur),
                                  hard_start=next_hard_start, hard_end=hard_end))
        next_hard_start = hard_end
        cur = []

    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        txt = _word_text(w)
        gap = (nxt["start"] - w["end"]) if nxt else 999.0
        end_punct = bool(re.search(r"[.!?…][\"»)]?$", txt))
        if end_punct or gap > 0.9:
            finish(True)
        elif len(cur) >= 30:
            finish(False)
    # последняя фраза считается жёсткой, если закончилась знаком или паузой
    last_hard = bool(cur and re.search(r"[.!?…][\"»)]?$", _word_text(cur[-1])))
    finish(last_hard)
    return sentences


def load_audio_rms(wav_path: str | None) -> tuple[np.ndarray, float] | None:
    """RMS envelope at 20 frames/s, normalised to its median."""
    if not wav_path or not wav_path.lower().endswith(".wav"):
        return None
    try:
        with wave.open(wav_path, "rb") as w:
            sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
            if sw != 2:
                return None
            data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            data = data.reshape(-1, ch).mean(axis=1)
        fps = 20.0
        win = int(sr / fps)
        count = len(data) // win
        if count < 10:
            return None
        arr = data[:count * win].reshape(count, win)
        rms = np.sqrt(np.mean(arr * arr, axis=1) + 1e-12)
        # сгладим и нормируем на медиану ненулевых значений
        kernel = np.ones(3, dtype=np.float32) / 3.0
        rms = np.convolve(rms, kernel, mode="same")
        med = float(np.median(rms[rms > 1e-4])) if np.any(rms > 1e-4) else 1.0
        return (rms / max(med, 1e-6)).astype(np.float32), fps
    except Exception:
        return None


def make_candidates(sentences: list[Sentence], length: float, tolerance: float):
    """Return candidate sentence spans (i, j, start, end, hard_start, hard_end)."""
    n = len(sentences)
    lo, hi = length - tolerance, length + tolerance
    out = []
    seen = set()
    for i in range(n):
        s = sentences[i].start
        # ends at sentence boundaries inside the allowed window
        got = False
        for j in range(i + 1, n + 1):
            e = sentences[j - 1].end
            dur = e - s
            if dur < lo:
                continue
            if dur > hi:
                break
            key = (round(s, 2), round(e, 2))
            if key not in seen:
                seen.add(key)
                out.append((i, j, s, e, sentences[i].hard_start, sentences[j - 1].hard_end))
                got = True
        if not got:
            # fallback: trim at a word boundary nearest to target length
            best = None
            for j in range(i + 1, n + 1):
                for k in range(len(sentences[j - 1].words), 0, -1):
                    w = sentences[j - 1].words[k - 1]
                    dur = w["end"] - s
                    if dur < lo - 1.5:
                        break
                    if dur > hi + 1.5:
                        continue
                    score = abs(dur - length)
                    if best is None or score < best[0]:
                        best = (score, j, k, w["end"])
            if best is not None:
                _, j, k, e = best
                key = (round(s, 2), round(e, 2))
                if key not in seen:
                    seen.add(key)
                    out.append((i, j, s, e, sentences[i].hard_start, False))
    return out


def candidate_features(cand, sentences, rms_data, length):
    i, j, s, e, hard_start, hard_end = cand
    dur = max(0.001, e - s)
    text = " ".join(sentences[t].text for t in range(i, j))
    low = text.lower()
    words = [w for t in range(i, j) for w in sentences[t].words]
    nwords = len(words)

    strong = 0.0
    for rx, weight in STRONG_RE:
        strong += len(rx.findall(low)) * weight
    laughs = len(LAUGH_RE.findall(low))
    excl = text.count("!")
    quest = text.count("?")
    per_min = 60.0 / dur
    first_sent = sentences[i].text
    last_sent = sentences[j - 1].text
    hook = 1.0 if HOOK_START_RE.search(first_sent.strip()) else 0.0
    if first_sent.count("?") or first_sent.count("!"):
        hook += 0.5

    # паузы и плотность речи
    speech = sum(max(0.0, w["end"] - w["start"]) for w in words)
    gaps = 0.0
    for a, b in zip(words, words[1:]):
        gaps += max(0.0, b["start"] - a["end"])
    coverage = min(1.0, speech / dur)
    wps = nwords / dur
    long_gap = 0.0
    for a, b in zip(words, words[1:]):
        g = b["start"] - a["end"]
        if g > 1.2:
            long_gap += g - 1.2

    f = {
        "duration": dur,
        "nwords": nwords,
        "strong_pm": strong * per_min,
        "laugh_pm": laughs * per_min,
        "excl_pm": excl * per_min,
        "quest_pm": quest * per_min,
        "hook": hook,
        "coverage": coverage,
        "wps": wps,
        "silence_s": long_gap,
        "ends_excl": 1.0 if last_sent.rstrip().endswith(("!", "?")) else 0.0,
        "soft_boundary": (0.0 if hard_start else 1.0) + (0.0 if hard_end else 1.0),
        "ad_flag": 1.0 if AD_STRONG_RE.search(low) else 0.0,
        "ad_soft_pm": len(AD_SOFT_RE.findall(low)) * per_min,
    }

    if rms_data is not None:
        rms, fps = rms_data
        a = max(0, int(s * fps))
        b = min(len(rms), max(a + 1, int(e * fps)))
        win = rms[a:b]
        if len(win):
            f["energy"] = float(np.mean(win))
            f["energy_peak"] = float(np.quantile(win, 0.90))
            f["energy_std"] = float(np.std(win))
        else:
            f["energy"] = f["energy_peak"] = f["energy_std"] = 0.0
    else:
        f["energy"] = f["energy_peak"] = f["energy_std"] = 0.0
    return f, text


# веса признаков (после z-нормализации по всем кандидатам)
WEIGHTS = {
    "strong_pm": 1.7,
    "laugh_pm": 1.1,
    "excl_pm": 0.6,
    "quest_pm": 0.4,
    "hook": 0.6,
    "coverage": 0.8,
    "wps": 0.35,
    "energy": 0.9,
    "energy_peak": 0.35,
    "energy_std": 0.15,
    "silence_s": -0.7,
    "abs_len": -0.45,
    "ends_excl": 0.25,
    "min_words": -1.3,
    "soft_boundary": -0.9,
    "ad_soft_pm": -1.5,
}


def score_candidates(cands, sentences, rms_data, length):
    rows = []
    for c in cands:
        f, text = candidate_features(c, sentences, rms_data, length)
        rows.append((c, f, text))
    if not rows:
        return []
    # z-нормализация по каждому признаку
    keys = ["strong_pm", "laugh_pm", "excl_pm", "quest_pm", "energy",
            "energy_peak", "energy_std", "coverage", "wps", "silence_s", "ad_soft_pm"]
    stats = {}
    for k in keys:
        vals = np.array([f[k] for _, f, _ in rows], dtype=np.float64)
        std = float(vals.std())
        mean = float(vals.mean())
        stats[k] = (mean, std if std > 1e-9 else 1.0)
    out = []
    for c, f, text in rows:
        z = {k: float((f[k] - stats[k][0]) / stats[k][1]) for k in keys}
        z = {k: max(-3.0, min(3.0, v)) for k, v in z.items()}
        z["hook"] = f["hook"]
        z["ends_excl"] = f["ends_excl"]
        z["abs_len"] = abs(f["duration"] - length) / 4.0
        z["min_words"] = max(0.0, (1.3 - f["wps"]) / 1.3)
        z["soft_boundary"] = f["soft_boundary"]
        # min_words is mostly a safety net against very sparse windows
        score = sum(WEIGHTS[k] * z[k] for k in WEIGHTS)
        reasons = []
        if z["strong_pm"] > 1.0:
            reasons.append("много эмоциональных слов/мата")
        if z["laugh_pm"] > 1.0 or f["laugh_pm"] > 0.6:
            reasons.append("смех/приколы")
        if z["energy"] > 0.8:
            reasons.append("громкий энергичный участок")
        if z["excl_pm"] > 0.8:
            reasons.append("много восклицаний")
        if z["quest_pm"] > 0.8:
            reasons.append("вопросы")
        if f["hook"] >= 1.0:
            reasons.append("цепляющее начало")
        if f["ends_excl"] >= 1.0:
            reasons.append("сильная концовка")
        if f["silence_s"] < 1.0 and f["coverage"] > 0.55:
            reasons.append("плотная речь без провалов")
        out.append({
            "start": round(c[2], 3), "end": round(c[3], 3), "duration": round(f["duration"], 2),
            "score": round(float(score), 3), "features": {k: round(float(v), 3) for k, v in f.items()},
            "reasons": reasons, "text": text, "first": sentences[c[0]].text,
            "last": sentences[c[1] - 1].text, "i": c[0], "j": c[1],
        })
    out.sort(key=lambda r: (-r["score"], r["start"]))
    return out


def pick_highlights(transcript_path: str, audio_wav: str | None = None, count: int = 3,
                    length: float = 60.0, tolerance: float = 4.5, min_gap: float = 0.5):
    words = load_words(transcript_path)
    if not words:
        raise RuntimeError("в расшифровке нет слов")
    sentences = build_sentences(words)
    rms_data = load_audio_rms(audio_wav)
    cands = make_candidates(sentences, length, tolerance)
    if not cands:
        raise RuntimeError("не удалось найти окна нужной длины; попробуй другую длину/допуск")
    rows = score_candidates(cands, sentences, rms_data, length)
    selected = []
    # Сначала берём только окна, начинающиеся и заканчивающиеся на настоящей
    # границе предложения/паузы. Резать фразу посередине — только если без этого
    # совсем не набрать clip'ов.
    for allow_soft in (False, True):
        for row in rows:
            if len(selected) >= count:
                break
            if row["features"].get("ad_flag", 0.0) > 0:
                continue
            if not allow_soft and row["features"].get("soft_boundary", 0.0) > 0:
                continue
            if any(row is s for s in selected):
                continue
            if any(not (row["end"] + min_gap <= s["start"] or row["start"] - min_gap >= s["end"]) for s in selected):
                continue
            selected.append(row)
        if len(selected) >= count:
            break
    if len(selected) < count:
        # если видео короче, чем count×length — сообщаем, сколько получилось
        pass
    return selected, rows, sentences


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript")
    ap.add_argument("--audio-wav", default=None)
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--length", type=float, default=60.0)
    ap.add_argument("--tolerance", type=float, default=4.5)
    ap.add_argument("--json", default=None)
    ap.add_argument("--top", type=int, default=8)
    args = ap.parse_args()
    selected, rows, sentences = pick_highlights(args.transcript, args.audio_wav, args.count, args.length, args.tolerance)
    print(f"sentence groups: {len(sentences)}, candidates: {len(rows)}, selected: {len(selected)}")
    print("=== SELECTED ===")
    for k, r in enumerate(selected, 1):
        print(f"\n#{k} {r['start']:.1f}–{r['end']:.1f}s  ({r['duration']:.1f}s)  score={r['score']}")
        print("  reasons:", ", ".join(r["reasons"]) or "—")
        print("  first:", r["first"][:180])
        print("  last: ", r["last"][:180])
        print("  features:", r["features"])
    print("\n=== TOP CANDIDATES ===")
    for k, r in enumerate(rows[:args.top], 1):
        print(f"{k:2d}. {r['start']:7.1f}–{r['end']:7.1f}  {r['score']:6.2f}  {r['first'][:100]!r}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"selected": selected, "candidates": rows[:100]}, f, ensure_ascii=False, indent=1)
        print("saved", args.json)


if __name__ == "__main__":
    main()
