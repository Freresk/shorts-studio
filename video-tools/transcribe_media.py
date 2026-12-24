"""Transcribe any media file locally with word-level timestamps.

Usage:
  python video-tools/transcribe_media.py --input SRC --start 0 --end 180 --model MODELS/... --device cuda --compute-type float16 --out OUT.json
"""
import argparse
import json
import os
import subprocess
import sys
import time
import wave

import numpy as np
from faster_whisper import WhisperModel

sys.stdout.reconfigure(encoding="utf-8")
FFMPEG = os.path.join("video-tools", "bin", "ffmpeg.exe")


def extract_wav(src: str, dst: str, start: float, end: float | None) -> None:
    if os.path.exists(dst) and os.path.getsize(dst) > 44:
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    cmd = [FFMPEG, "-v", "error", "-y", "-ss", str(start)]
    if end:
        cmd += ["-to", str(end)]
    cmd += ["-i", src, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", dst]
    subprocess.run(cmd, check=True)


def load_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as wf:
        assert wf.getnchannels() == 1 and wf.getframerate() == 16000 and wf.getsampwidth() == 2
        data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--model", default=os.path.join("video-tools", "models", "faster-whisper-small"))
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--compute-type", default="int8")
    ap.add_argument("--out", required=True)
    ap.add_argument("--wav", required=True)
    ap.add_argument("--language", default="ru")
    ap.add_argument("--vad", action="store_true")
    ap.add_argument("--initial-prompt", default=None)
    args = ap.parse_args()

    extract_wav(args.input, args.wav, args.start, args.end)
    audio = load_wav(args.wav)
    print(f"audio: {len(audio) / 16000:.1f}s", flush=True)

    t0 = time.time()
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    print(f"model loaded on {args.device} in {time.time() - t0:.1f}s", flush=True)

    t1 = time.time()
    segments, info = model.transcribe(
        audio,
        language=args.language,
        word_timestamps=True,
        vad_filter=args.vad,
        condition_on_previous_text=False,
        initial_prompt=args.initial_prompt,
        beam_size=5,
    )
    result = {
        "input": args.input,
        "start": args.start,
        "end": args.end,
        "model": args.model,
        "device": args.device,
        "compute_type": args.compute_type,
        "duration": info.duration,
        "language": info.language,
        "language_probability": info.language_probability,
        "segments": [],
    }
    for seg in segments:
        words = [
            {"start": w.start, "end": w.end, "word": w.word, "probability": w.probability}
            for w in (seg.words or [])
        ]
        result["segments"].append({"start": seg.start, "end": seg.end, "text": seg.text, "words": words})
        print(f"{args.start + seg.start:7.2f}–{args.start + seg.end:7.2f}  {seg.text.strip()}", flush=True)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"transcribed in {time.time() - t1:.1f}s -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
