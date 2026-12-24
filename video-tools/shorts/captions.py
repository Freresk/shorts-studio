"""Kinetic word-by-word captions.

Builds caption chunks from Whisper word timestamps and renders cached caption state
images (one per active word) as RGBA overlays for a 1080-wide canvas.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import W, font, GOLD, WHITE, CAPTION_CENTER_Y, CAPTION_MAX_WIDTH

CAP_TOP = 1200
CAP_HEIGHT = 300
STROKE = 9
ACTIVE_SCALE = 1.06


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Caption:
    words: list[Word]
    start: float  # absolute source time
    end: float

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


# ---------------------------------------------------------------------------
# Text clean-up for display
# ---------------------------------------------------------------------------
def clean_word(word: str) -> str:
    w = word.strip()
    # drop decorative punctuation that looks bad in big caps, keep ? ! and inner hyphens/quotes
    w = w.replace("…", "...")
    w = w.replace("—", "-").replace("–", "-")
    # join hyphenated split tokens such as "какой" + "-нибудь" happens before this call
    return w.upper()


def merge_split_hyphens(raw_words: list[dict]) -> list[dict]:
    out: list[dict] = []
    for w in raw_words:
        token = w["word"].strip()
        if token.startswith("-") and out and not token.startswith("--"):
            prev = out[-1]
            prev["word"] = prev["word"].rstrip() + token
            prev["end"] = w["end"]
            continue
        out.append(dict(w))
    return out


def normalize_display(tokens: list[dict]) -> list[Word]:
    """Convert raw Whisper words to cleaned uppercase display tokens."""
    fixes = {
        "ДРОПОИДЕ": "ЗОМБОИДЕ",
        "ОБУЗ": "АБУЗ",
        "ПОПУТЧИ": "ПОПУТЧИКА",
        "АРТИСА": "АРТАСА",
        "2К": "2K",
    }
    result: list[Word] = []
    for w in tokens:
        text = w["word"].strip()
        # conservative spelling fixes for clearly recognised speech-to-text mistakes
        text = text.replace("ядреного", "ядрёного")
        low = text.lower()
        if low.startswith("зомбоид"):
            pass
        # "из -за" etc. are already merged; "по -моему" too
        clean = clean_word(text)
        core = clean.strip(".,!?;:")
        if core in fixes:
            suffix = clean[len(clean.rstrip(".,!?;:")):]
            clean = fixes[core] + suffix
        if not clean or clean in {"..."}:
            continue
        result.append(Word(clean, float(w["start"]), float(w["end"])))
    return result


# ---------------------------------------------------------------------------
# Build chunks
# ---------------------------------------------------------------------------
WEAK_END = {
    "И", "А", "НО", "С", "СО", "В", "ВО", "НА", "ЗА", "К", "КО", "О", "ОБ", "ОТ", "ДО",
    "ПО", "ПОД", "НАД", "ИЗ", "У", "ДЛЯ", "БЕЗ", "ПРИ", "ПРО", "ЧТО", "ЧТОБЫ", "КАК",
    "КОГДА", "ЕСЛИ", "ЧЕМ", "ТЕМ", "НЕ", "НИ", "ЖЕ", "ЛИ", "БЫ", "ТО", "ТАК", "ТАМ",
    "ВОТ", "ЕЩЁ", "УЖЕ", "ТОЛЬКО", "ПОТОМУ", "ТАКЖЕ", "ТОЖЕ", "ВЕДЬ", "ДАЖЕ", "ИЛИ",
    "Я", "ТЫ", "ОН", "ОНА", "ОНО", "ОНИ", "МЫ", "ВЫ", "ЕГО", "ЕЁ", "ИХ", "МНЕ",
    "ТЕБЕ", "НАМ", "ВАМ", "ИМ", "ЕМУ", "ЕЙ", "ЭТОТ", "ЭТА", "ЭТО", "ЭТИ", "ТОТ",
    "ТА", "ТАКОЙ", "КАКОЙ", "МОЙ", "ТВОЙ", "СВОЙ", "НАШ", "ВАШ",
    "БЫЛ", "БЫЛА", "БЫЛО", "БЫЛИ", "БЫТЬ",
    "КОТОРЫЙ", "КОТОРАЯ", "КОТОРОЕ", "КОТОРЫЕ", "КОТОРОГО", "КОТОРОМ", "КОТОРЫМИ",
    "ПОЧЕМУ", "ГДЕ", "КУДА", "ЗАЧЕМ", "КТО",
}
WEAK_START = {"БЫ", "ЖЕ", "ЛИ", "ТО"}


def _core(text: str) -> str:
    return text.strip(".,!?;:«»\"'()")


def build_chunks_from_words(words: list[Word], seg_ranges: list[tuple[float, float]]) -> list[Caption]:
    """Group words into natural short phrases (2–5 words) with a small dynamic-programming pass."""
    # split the flat word list back into Whisper segments
    segments: list[list[Word]] = []
    for a, b in seg_ranges:
        seg = [w for w in words if w.start >= a - 0.02 and w.end <= b + 0.02]
        if seg:
            segments.append(seg)

    chunks: list[Caption] = []
    for seg in segments:
        n = len(seg)
        if n == 0:
            continue
        INF = 1e9
        dp = [INF] * (n + 1)
        prev = [-1] * (n + 1)
        dp[0] = 0.0
        for j in range(1, n + 1):
            dur_total = None
            for i in range(j - 1, -1, -1):
                k = j - i
                if k > 6:
                    break
                chars = sum(len(w.text) for w in seg[i:j]) + (k - 1)
                dur = seg[j - 1].end - seg[i].start
                if k > 1 and (chars > 35 or dur > 3.35):
                    continue
                # never let one caption chunk span across the end of a sentence
                if j - i > 1 and any(seg[t].text.endswith((".", "?", "!")) for t in range(i, j - 1)):
                    continue
                last = seg[j - 1].text
                last_core = _core(last)
                # cost: number of chunks matters, but avoid choppy single-word chunks and hanging endings
                cost = 2.0
                if k == 1 and n > 1:
                    cost += 7.0
                if k == 2:
                    cost += 0.8
                if k > 5:
                    cost += 2.0
                if dur > 2.9:
                    cost += (dur - 2.9) * 2.5
                if chars > 30:
                    cost += 0.8
                if dur < 0.75 and n > 1:
                    cost += 3.0
                if j < n and last_core in WEAK_END:
                    cost += 7.0
                if i > 0 and _core(seg[i].text) in WEAK_START:
                    cost += 5.0
                # a break after punctuation is natural; an exclamation/question end is even better
                if last.endswith((",", ";", ":")):
                    cost -= 0.7
                elif last.endswith(("?", "!", ".")):
                    cost -= 1.2
                # respect clear pauses between words
                if j < n and (seg[j].start - seg[j - 1].end) > 0.45:
                    cost -= 0.5
                cand = dp[i] + cost
                if cand < dp[j]:
                    dp[j] = cand
                    prev[j] = i
        # reconstruct
        cuts = []
        j = n
        while j > 0:
            i = prev[j]
            cuts.append((i, j))
            j = i
        cuts.reverse()
        # safety: if DP somehow failed, fall back to greedy
        if not cuts or cuts[-1][1] != n:
            cuts = [(i, min(n, i + 4)) for i in range(0, n, 4)]
        for i, j in cuts:
            part = seg[i:j]
            if part:
                chunks.append(Caption(list(part), part[0].start, part[-1].end))
    return chunks


def load_source_words(transcript_path: str, clip_start: float, clip_end: float) -> tuple[list[Word], list[tuple[float, float]]]:
    data = json.load(open(transcript_path, encoding="utf-8"))
    words: list[Word] = []
    seg_ranges: list[tuple[float, float]] = []
    for seg in data["segments"]:
        if seg["end"] < clip_start or seg["start"] > clip_end:
            continue
        merged = merge_split_hyphens(seg.get("words") or [])
        norm = normalize_display(merged)
        if not norm:
            continue
        seg_ranges.append((norm[0].start, norm[-1].end))
        words.extend(norm)
    return words, seg_ranges


# Manual text tweaks where Whisper clearly misheard something or where display reads better.
# Keys are approximate character positions/words - handled by replacing a display token sequence.
MANUAL_WORD_FIXES: dict[str, str] = {
    # placeholders: no automatic replacements beyond hyphen merging and ё
}


def clip_chunks(transcript_path: str, clip_start: float, clip_end: float) -> list[Caption]:
    words, seg_ranges = load_source_words(transcript_path, clip_start, clip_end)
    # Drop words that fall outside the clip's actual playing interval
    words = [w for w in words if w.end > clip_start + 0.01 and w.start < clip_end - 0.01]
    for w in words:
        w.start = max(0.0, w.start - clip_start)
        w.end = max(0.0, min(clip_end - clip_start, w.end - clip_start))
    seg_ranges = [(max(0.0, a - clip_start), min(clip_end - clip_start, b - clip_start)) for a, b in seg_ranges]
    return build_chunks_from_words(words, seg_ranges)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def _word_image(word: str, fnt: ImageFont.FreeTypeFont, fill, stroke: int) -> tuple[Image.Image, tuple[int, int, int, int]]:
    bbox = fnt.getbbox(word, anchor="ls", stroke_width=stroke)
    left, top, right, bottom = bbox
    # bbox may have zero width for weird inputs; guard
    width, height = max(1, right - left), max(1, bottom - top)
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((-left, -top), word, font=fnt, fill=fill, anchor="ls", stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    return img, bbox


class CaptionRenderer:
    """Lays out caption chunks and renders RGBA state overlays lazily."""

    def __init__(self, chunks: list[Caption], max_width: int = CAPTION_MAX_WIDTH,
                 center_y: float = CAPTION_CENTER_Y, top: int = CAP_TOP, height: int = CAP_HEIGHT):
        self.chunks = chunks
        self.max_width = max_width
        self.center_y = center_y
        self.top = top
        self.height = height
        self._states: dict[tuple[int, int], Image.Image] = {}
        self._layouts = [self._layout(c) for c in chunks]

    def _pick_font(self, cap: Caption):
        size = 78
        while size >= 40:
            fnt = font("ExtraBold", size)
            lines = self._wrap(cap.words, fnt)
            if len(lines) <= 2 and all(self._line_width(line, fnt) <= self.max_width for line in lines):
                return fnt, lines
            size -= 2
        fnt = font("ExtraBold", 40)
        return fnt, self._wrap(cap.words, fnt)[:2]

    @staticmethod
    def _gap(fnt: ImageFont.FreeTypeFont) -> float:
        return fnt.getlength(" ") + 5

    def _line_width(self, line: list[Word], fnt) -> float:
        return sum(fnt.getlength(w.text) for w in line) + self._gap(fnt) * max(0, len(line) - 1)

    def _wrap(self, words: list[Word], fnt) -> list[list[Word]]:
        lines: list[list[Word]] = []
        cur: list[Word] = []
        for w in words:
            candidate = cur + [w]
            if cur and self._line_width(candidate, fnt) > self.max_width:
                lines.append(cur)
                cur = [w]
            else:
                cur = candidate
        if cur:
            lines.append(cur)
        return lines

    def _layout(self, cap: Caption):
        fnt, lines = self._pick_font(cap)
        ascent, descent = fnt.getmetrics()
        line_height = max(ascent + descent + 6, round(fnt.size * 1.13))
        total_h = line_height * len(lines)
        top = self.center_y - total_h / 2
        # per-word layout: (word, center_x, baseline_y, width)
        positions = []
        for li, line in enumerate(lines):
            line_w = self._line_width(line, fnt)
            x = (W - line_w) / 2
            baseline = top + li * line_height + ascent
            for wi, word in enumerate(line):
                wlen = fnt.getlength(word.text)
                positions.append((word, x + wlen / 2, baseline, wlen))
                x += wlen + self._gap(fnt)
        return {"font": fnt, "lines": lines, "line_height": line_height, "positions": positions}

    def active_index(self, ci: int, t: float) -> int:
        cap = self.chunks[ci]
        idx = -1
        for i, w in enumerate(cap.words):
            if w.start <= t + 0.0001:
                idx = i
            else:
                break
        # after the last word ends + short linger there is no active word
        if idx >= 0 and t > cap.words[idx].end + 0.12:
            # if the next word hasn't started yet, keep the previous one highlighted until the next word
            if idx == len(cap.words) - 1:
                idx = -1
        return idx

    def state_image(self, ci: int, active: int) -> Image.Image:
        key = (ci, active)
        if key in self._states:
            return self._states[key]
        cap = self.chunks[ci]
        lay = self._layouts[ci]
        fnt: ImageFont.FreeTypeFont = lay["font"]
        canvas = Image.new("RGBA", (W, self.height), (0, 0, 0, 0))
        d = ImageDraw.Draw(canvas)
        # First pass: all words in white
        for wi, (word, cx, baseline, wlen) in enumerate(lay["positions"]):
            if wi == active:
                continue
            img, bbox = _word_image(word.text, fnt, WHITE + (255,), STROKE)
            left, top, right, bottom = bbox
            paste_x = int(round(cx - (right - left) / 2 - left))
            paste_y = int(round(baseline + top - self.top))
            canvas.alpha_composite(img, (paste_x, paste_y))
        # Active word: slightly larger, yellow
        if 0 <= active < len(cap.words):
            word, cx, baseline, wlen = lay["positions"][active]
            # vertical center of the base word, to keep the pop anchored visually
            base_bbox = fnt.getbbox(word.text, anchor="ls", stroke_width=STROKE)
            base_center_y = baseline + (base_bbox[1] + base_bbox[3]) / 2
            af = font("ExtraBold", int(round(fnt.size * ACTIVE_SCALE)))
            img, bbox = _word_image(word.text, af, GOLD + (255,), STROKE + 1)
            a_left, a_top, a_right, a_bottom = bbox
            paste_x = int(round(cx - (a_right - a_left) / 2 - a_left))
            paste_y = int(round(base_center_y - (a_top + a_bottom) / 2 + a_top - self.top))
            canvas.alpha_composite(img, (paste_x, paste_y))
        # cache (memory grows only with number of distinct states actually used)
        self._states[key] = canvas
        return canvas

    def visible_state(self, t: float) -> tuple[int, int] | None:
        """Return (chunk_index, active_index) visible at clip-relative time t, or None."""
        best = None
        for ci, cap in enumerate(self.chunks):
            # visibility: from 80 ms before the first word until 240 ms after the last word,
            # but never into the next chunk's visible interval
            start = max(0.0, cap.start - 0.08)
            end = cap.end + 0.24
            if ci + 1 < len(self.chunks):
                end = min(end, max(start + 0.05, self.chunks[ci + 1].start - 0.08))
            if start <= t <= end:
                best = (ci, self.active_index(ci, t))
                break
            # short gaps: keep the previous caption's final state up to 0.24s
        return best


def serialize_chunks(chunks: list[Caption], path: str):
    data = []
    for c in chunks:
        data.append({
            "start": round(c.start, 3),
            "end": round(c.end, 3),
            "text": c.text,
            "words": [{"text": w.text, "start": round(w.start, 3), "end": round(w.end, 3)} for w in c.words],
        })
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    # Debug: dump chunks for the whole 0-180 s to check grouping
    transcript = r"video-tools/inspect/source/transcript_turbo_0_180.json"
    cs = clip_chunks(transcript, 0.0, 180.0)
    for i, c in enumerate(cs):
        print(f"{i:3d} {c.start:6.2f}-{c.end:6.2f} ({len(c.words)}w) {c.text}")
