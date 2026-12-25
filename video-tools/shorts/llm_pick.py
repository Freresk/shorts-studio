"""ИИ-отбор лучших моментов через OpenAI-совместимый чат-API (DeepSeek по умолчанию).

Ключ и настройки — в video-tools/shorts/ai_settings.json (редактируются в GUI)
или в переменных окружения SHORTS_AI_API_KEY / SHORTS_AI_BASE_URL / SHORTS_AI_MODEL.
Без ключа модуль не вызывается: auto_shorts автоматически использует обычный отбор.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import requests

import shorts_config as sc

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_SETTINGS = {
    "api_key": "",
    "base_url": DEFAULT_BASE_URL,
    "model": DEFAULT_MODEL,
}
MAX_TRANSCRIPT_CHARS = 100_000
LAST_PICK_REPORT: dict = {}


class LLMError(RuntimeError):
    pass


# --------------------------------------------------------------------------- settings
def load_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    try:
        if sc.AI_SETTINGS_PATH.exists():
            raw = json.loads(sc.AI_SETTINGS_PATH.read_text(encoding="utf-8"))
            for k in ("api_key", "base_url", "model"):
                if isinstance(raw.get(k), str) and raw.get(k).strip():
                    data[k] = raw[k].strip()
    except Exception:
        pass
    for env_name, key in (("SHORTS_AI_API_KEY", "api_key"),
                          ("SHORTS_AI_BASE_URL", "base_url"),
                          ("SHORTS_AI_MODEL", "model")):
        v = os.environ.get(env_name)
        if v and v.strip():
            data[key] = v.strip()
    return data


def save_settings(data: dict) -> None:
    clean = {
        "api_key": (data.get("api_key") or "").strip(),
        "base_url": (data.get("base_url") or DEFAULT_BASE_URL).strip(),
        "model": (data.get("model") or DEFAULT_MODEL).strip(),
    }
    sc.AI_SETTINGS_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")


def has_key(settings: dict | None = None) -> bool:
    s = settings or load_settings()
    return bool((s.get("api_key") or "").strip())


def _redact(text: str) -> str:
    return re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", str(text))[:700]


def _endpoint(base_url: str) -> str:
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def chat_completion(messages: list[dict], settings: dict | None = None, *, timeout: float = 180.0,
                    max_tokens: int = 2500, temperature: float = 0.3, json_mode: bool = True) -> str:
    """Return assistant text content from an OpenAI-compatible /chat/completions endpoint."""
    s = settings or load_settings()
    key = (s.get("api_key") or "").strip()
    if not key:
        raise LLMError("не задан API-ключ (Настройки ИИ…)")
    url = _endpoint(s.get("base_url", DEFAULT_BASE_URL))
    payload = {
        "model": (s.get("model") or DEFAULT_MODEL).strip(),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    r = None
    try:
        for attempt in range(2):
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if attempt == 0 and r.status_code == 400 and json_mode:
                # некоторые совместимые API не понимают response_format — повторяем без него
                payload.pop("response_format", None)
                continue
            break
    except requests.RequestException as e:
        raise LLMError("сетевая ошибка: %s" % _redact(str(e))) from e
    if r is None:
        raise LLMError("нет ответа от API")
    if r.status_code != 200:
        raise LLMError("API HTTP %s: %s" % (r.status_code, _redact(r.text)))
    try:
        data = r.json()
        content = data["choices"][0]["message"]["content"]
    except Exception as e:
        raise LLMError("неожиданный ответ API: %s" % _redact(r.text[:500])) from e
    if isinstance(content, list):
        # некоторые совместимые API возвращают content блоками
        content = "".join(str(b.get("text", "")) if isinstance(b, dict) else str(b) for b in content)
    if not isinstance(content, str) or not content.strip():
        raise LLMError("API вернул пустой текст")
    return content.strip()


def test_connection(settings: dict | None = None) -> str:
    s = settings or load_settings()
    txt = chat_completion(
        [{"role": "user", "content": "Ответь ровно одним словом: OK"}],
        s, timeout=60, max_tokens=10, temperature=0, json_mode=False,
    )
    return txt[:100]


# --------------------------------------------------------------------------- prompt helpers
def _ts(sec: float) -> str:
    sec = max(0, int(round(float(sec))))
    m, s = divmod(sec, 60)
    return f"{m}:{s:02d}"


def _transcript_lines(transcript_path: str):
    import smart_pick
    sentences = smart_pick.build_sentences(smart_pick.load_words(str(transcript_path)))
    lines = []
    for i, s in enumerate(sentences):
        txt = re.sub(r"\s+", " ", s.text or "").strip()
        if not txt:
            continue
        lines.append(f"[{i}] {_ts(s.start)}–{_ts(s.end)}: {txt}")
    return sentences, "\n".join(lines)


def _prompt(count: int, length: float, tolerance: float, n_lines: int, transcript: str) -> list[dict]:
    min_len = max(6.0, length - tolerance - 2.0)
    max_len = length + tolerance + 2.0
    system = (
        "Ты — опытный редактор вирусных вертикальных Shorts. Твоя работа — выбрать из полной расшифровки "
        "самые интересные, смешные или эмоциональные моменты, которые можно выложить отдельным роликом. "
        "Возвращай только валидный JSON, без пояснений."
    )
    user = f"""Ниже расшифровка видео: каждая реплика имеет индекс [N], время и текст.

Выбери РОВНО {count} лучших неперекрывающихся момента длительностью примерно {length:g} секунд
(допустимо от {min_len:.0f} до {max_len:.0f} секунд; длиннее {max_len:.0f} секунд — нельзя).

ДЛИНА — ОБЯЗАТЕЛЬНОЕ ТРЕБОВАНИЕ. Если источник — нарезка из коротких роликов/сюжетов, которые сами
по себе короче {min_len:.0f} секунд, НЕ возвращай каждый короткий ролик отдельно: объедини несколько
соседних по времени коротких сюжетов в один непрерывный момент длиной ~{length:g} секунд.
Один момент = один непрерывный диапазон start..end; внутри него может быть несколько коротких сюжетов.
Не добавляй в момент длинные паузы. Не возвращай диапазон длиннее {max_len:.0f} секунд:
если история не помещается, сократи её до самой яркой части ~{length:g} секунд.

Как выбирать:
- момент должен быть понятен без контекста и иметь мини-сюжет: цепкое начало → развитие → яркая концовка/панчлайн;
- приоритет: смех, неожиданность, конфликт, живая эмоция, удачная фраза, «золотой» вопрос или реакция;
- избегай рекламы и спонсорских вставок (промокоды, K-Crop, розыгрыши, «ссылка в описании»), донатов, служебных фраз и технических объяснений без эмоций;
- не включай длинные паузы и воду; но не жертвуй смыслом ради плотности слов;
- начинай и заканчивай на границах реплик; реплики внутри момента должны идти подряд без пропусков;
- не пересекай моменты между собой;
- не придумывай факты — опирайся только на текст.

Верни ТОЛЬКО JSON такого вида (start и end — индексы реплик из квадратных скобок, включительно):
{{"clips":[{{"start": первый_индекс, "end": последний_индекс, "title": "короткий цепляющий заголовок", "reason": "почему этот момент зайдёт"}}]}}

Расшифровка:
{transcript}
"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _parse_json_object(text: str) -> dict:
    text = text.strip()
    # убери возможные markdown-ограждения
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            raise LLMError("ответ ИИ не JSON: " + _redact(text[:300]))
        try:
            obj = json.loads(text[a:b + 1])
        except Exception as e:
            raise LLMError("ответ ИИ не JSON: " + _redact(text[:300])) from e
    if isinstance(obj, list):
        return {"clips": obj}
    if not isinstance(obj, dict):
        raise LLMError("ответ ИИ не объект JSON")
    return obj


def _to_indices(item: dict, sentences) -> tuple[int, int] | None:
    def get(*names):
        for n in names:
            if n in item:
                return item[n]
        return None
    a = get("start", "start_idx", "from", "begin")
    b = get("end", "end_idx", "to", "finish")
    if a is None or b is None:
        return None
    try:
        af, bf = float(a), float(b)
    except Exception:
        return None
    n = len(sentences)
    # обычно это именно индексы; если оба значения похожи на таймкоды (секунды) — переводим по времени
    looks_idx = (abs(af - round(af)) < 1e-6 and abs(bf - round(bf)) < 1e-6 and
                 0 <= af <= n - 1 and 0 <= bf <= n - 1)
    if looks_idx:
        si, ei = int(round(af)), int(round(bf))
    else:
        # время в секундах: ближайшая реплика к началу/концу
        si = min(range(n), key=lambda i: abs(sentences[i].start - af))
        ei = min(range(n), key=lambda i: abs(sentences[i].end - bf))
    if si > ei:
        si, ei = ei, si
    if si < 0 or ei >= n:
        return None
    return si, ei


def _expand_short_seed(sentences, si: int, ei: int, *, prev_end: float,
                       next_seed_start: float, target: float, min_len: float,
                       max_len: float) -> tuple[int, int] | None:
    """Расширить короткий выбор ИИ соседними репликами до ~target секунд.

    Расширение идёт по границам реплик, не пересекает уже собранные окна
    (prev_end) и не заходит на следующий выбор ИИ (next_seed_start).
    """
    l, r = si, ei
    start, end = sentences[l].start, sentences[r].end
    dur = end - start
    if dur > max_len + 1e-6:
        return None
    while dur < target:
        candidates = []
        if l > 0:
            ns = sentences[l - 1].start
            nd = end - ns
            if ns >= prev_end - 1e-6 and nd <= max_len + 1e-6:
                candidates.append((abs(nd - target), nd, "left"))
        if r + 1 < len(sentences):
            ne = sentences[r + 1].end
            nd = ne - start
            if ne <= next_seed_start + 1e-6 and nd <= max_len + 1e-6:
                candidates.append((abs(nd - target), nd, "right"))
        if not candidates:
            break
        candidates.sort(key=lambda x: (x[0], x[1]))
        _, _nd, side = candidates[0]
        if side == "left":
            l -= 1
            start = sentences[l].start
        else:
            r += 1
            end = sentences[r].end
        dur = end - start
    if dur < min_len - 1e-6:
        return None
    return l, r


def _trim_long_seed(sentences, si: int, ei: int, *, target: float,
                    min_len: float, max_len: float) -> tuple[int, int] | None:
    """Сократить слишком длинный выбор ИИ по границам реплик до ~target секунд."""
    l, r = si, ei
    while sentences[r].end - sentences[l].start > max_len + 1e-6:
        candidates = []
        if l < r:
            nd = sentences[r].end - sentences[l + 1].start
            if nd >= min_len - 1e-6:
                candidates.append((abs(nd - target), nd, "left"))
            nd = sentences[r - 1].end - sentences[l].start
            if nd >= min_len - 1e-6:
                candidates.append((abs(nd - target), nd, "right"))
        if not candidates:
            return None
        candidates.sort(key=lambda x: (x[0], x[1]))
        _, _nd, side = candidates[0]
        if side == "left":
            l += 1
        else:
            r -= 1
    dur = sentences[r].end - sentences[l].start
    if dur < min_len - 1e-6 or dur > max_len + 1e-6:
        return None
    return l, r


# --------------------------------------------------------------------------- public entry point
def pick_with_ai(transcript_path: str, audio_wav: str | None, count: int = 3,
                 length: float = 60.0, tolerance: float = 4.5, settings: dict | None = None):
    """Ask the LLM for moments; returns selected rows compatible with auto_shorts."""
    import smart_pick

    report = {"requested": count, "returned": 0, "ai_count": 0, "fallback_count": 0, "rejected": []}
    LAST_PICK_REPORT.clear()
    LAST_PICK_REPORT.update(report)
    s = settings or load_settings()
    if not has_key(s):
        raise LLMError("не задан API-ключ")
    sentences, transcript = _transcript_lines(transcript_path)
    if not sentences:
        raise LLMError("пустая расшифровка")
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        raise LLMError("расшифровка слишком длинная для одного запроса (%d символов)" % len(transcript))

    messages = _prompt(count, length, tolerance, len(sentences), transcript)
    text = chat_completion(messages, s, timeout=180, max_tokens=2500, temperature=0.25, json_mode=True)
    obj = _parse_json_object(text)
    clips = obj.get("clips") or obj.get("moments") or obj.get("results") or []
    if not isinstance(clips, list):
        raise LLMError("в ответе ИИ нет списка clips")
    report["returned"] = len(clips)

    min_len = max(6.0, length - tolerance - 2.0)
    max_len = length + tolerance + 2.0
    min_seed_len = 2.0
    max_seed_len = max(max_len * 4.0, max_len + 120.0)
    raw = []
    skipped = 0
    for item in clips:
        if not isinstance(item, dict):
            skipped += 1
            report["rejected"].append("элемент не объект")
            continue
        idx = _to_indices(item, sentences)
        if idx is None:
            skipped += 1
            report["rejected"].append("не указаны корректные start/end")
            continue
        si, ei = idx
        s0, e0 = sentences[si], sentences[ei]
        dur = e0.end - s0.start
        if dur < min_seed_len or dur > max_seed_len:
            skipped += 1
            report["rejected"].append(
                f"{_ts(s0.start)}–{_ts(e0.end)}: {dur:.1f} с (цель ~{length:g} с, допустимый диапазон ответа "
                f"{min_seed_len:.0f}–{max_seed_len:.0f} с)"
            )
            continue
        if any(not (e0.end + 0.5 <= x["start"] or s0.start - 0.5 >= x["end"]) for x in raw):
            skipped += 1
            report["rejected"].append(f"{_ts(s0.start)}–{_ts(e0.end)}: пересекается с другим моментом")
            continue
        title = str(item.get("title") or "").strip()[:160]
        reason = str(item.get("reason") or "").strip()[:400]
        raw.append({
            "si": si, "ei": ei, "start": s0.start, "end": e0.end, "dur": dur,
            "title": title, "reason": reason,
        })
        if len(raw) >= count:
            break

    # Короткие выборы ИИ расширяем соседними репликами до ~length с.
    raw.sort(key=lambda x: x["start"])
    selected = []
    expanded_count = 0
    trimmed_count = 0
    prev_end = 0.0
    for k, seed in enumerate(raw):
        next_seed_start = raw[k + 1]["start"] if k + 1 < len(raw) else 1e12
        si, ei = seed["si"], seed["ei"]
        expanded = False
        trimmed = False
        if seed["dur"] > max_len + 1e-6:
            res = _trim_long_seed(sentences, si, ei, target=float(length),
                                  min_len=min_len, max_len=max_len)
            if res is None:
                skipped += 1
                report["rejected"].append(
                    f"{_ts(seed['start'])}–{_ts(seed['end'])}: не удалось сократить "
                    f"{seed['dur']:.1f} с до {min_len:.0f}–{max_len:.0f} с"
                )
                continue
            si, ei = res
            trimmed = True
        elif seed["dur"] < min_len - 1e-6:
            res = _expand_short_seed(
                sentences, si, ei, prev_end=prev_end, next_seed_start=next_seed_start,
                target=float(length), min_len=min_len, max_len=max_len,
            )
            if res is None:
                skipped += 1
                report["rejected"].append(
                    f"{_ts(seed['start'])}–{_ts(seed['end'])}: не удалось расширить "
                    f"{seed['dur']:.1f} с до {min_len:.0f}–{max_len:.0f} с"
                )
                continue
            si, ei = res
            expanded = True
        s0, e0 = sentences[si], sentences[ei]
        start, end = s0.start, e0.end
        if start < prev_end - 1e-6:
            skipped += 1
            report["rejected"].append(f"{_ts(start)}–{_ts(end)}: пересекается с другим моментом")
            continue
        suffix = ""
        if expanded:
            expanded_count += 1
            suffix = f"; расширено соседними фрагментами с {seed['dur']:.1f} до {end - start:.1f} с"
        elif trimmed:
            trimmed_count += 1
            suffix = f"; сокращено с {seed['dur']:.1f} до {end - start:.1f} с"
        selected.append({
            "start": start, "end": end, "score": None,
            "ai": True, "llm_title": seed["title"],
            "reasons": ["ИИ" + (": " + seed["reason"] if seed["reason"] else "") + suffix],
            "first": s0.text, "last": e0.text, "features": {},
            "ai_expanded": expanded, "ai_trimmed": trimmed,
            "ai_original_duration": round(seed["dur"], 1),
        })
        prev_end = end

    report["ai_count"] = len(selected)
    report["expanded"] = expanded_count
    report["trimmed"] = trimmed_count
    # Если модель вернула меньше или часть ответа оказалась невалидной — добираем эвристикой.
    if len(selected) < count:
        try:
            hsel, _rows, _sents = smart_pick.pick_highlights(
                str(transcript_path), str(audio_wav) if audio_wav else None,
                count=count, length=length, tolerance=tolerance,
            )
            for hr in hsel:
                if any(not (hr["end"] + 0.5 <= x["start"] or hr["start"] - 0.5 >= x["end"]) for x in selected):
                    continue
                # копия строки, чтобы не менять то, что вернул smart_pick
                r = dict(hr)
                r["ai"] = False
                r["reasons"] = list(r.get("reasons") or []) + ["добор обычным отбором (ИИ не выбрал)"]
                selected.append(r)
                if len(selected) >= count:
                    break
            report["fallback_count"] = len(selected) - report["ai_count"]
        except Exception:
            pass
    LAST_PICK_REPORT.clear()
    LAST_PICK_REPORT.update(report)
    if not selected:
        raise LLMError("ИИ не вернул валидных моментов (пропущено: %d)" % skipped)
    selected.sort(key=lambda x: x["start"])
    return selected
