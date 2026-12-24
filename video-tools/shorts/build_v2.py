"""Corrected version (v2): top = source video, bottom = real "залипалка" from the
open-source zalipalki generator. No quiz, no header, no progress bar, no synthetic
ring visualizer. Captions are still the kinetic word-by-word captions from v1.

Layout (1080x1920):
  y = 0..607      source video, full 16:9 width (1080x608)
  y = 608..1919   zalipalka (zalipalki full-canvas export cropped to 1080x1312)
  captions        overlaid across the seam, exactly like the reference Shorts
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from captions import CaptionRenderer, clip_chunks, serialize_chunks

FFMPEG = os.path.join("video-tools", "bin", "ffmpeg.exe")
FFPROBE = os.path.join("video-tools", "bin", "ffprobe.exe")
PLAN_PATH = os.path.join("video-tools", "shorts", "plan.json")
V2_ROOT = os.path.join("video-tools", "shorts", "out", "v2")
FINAL_ROOT = "shorts-output-v2"

W, H, FPS = 1080, 1920, 30
TOP_H = 608
ZAL_H = 1312
ZAL_CROP_Y = 304            # center band of the 1080x1920 generator canvas: y=304..1616
CAP_CENTER_Y = 648.0        # subtitle block is centered on the video/zalipalka seam
CAP_TOP = 440
CAP_HEIGHT = 410

# Which generated zalipalka goes under each clip. Three different kinds of action.
ZALIPALKI = {
    "clip_01": {"preset": "plinko", "title": "Плинко", "file": "video-tools/zalipalki/raw/plinko.mp4"},
    "clip_02": {"preset": "sand", "title": "Песочные часы", "file": "video-tools/zalipalki/raw/sand.mp4"},
    "clip_03": {"preset": "race", "title": "Гонка шариков", "file": "video-tools/zalipalki/raw/race.mp4"},
}

FINAL_NAMES = {
    "clip_01": "01_моды_и_инвентарь.mp4",
    "clip_02": "02_настройки_и_интерфейс.mp4",
    "clip_03": "03_роковой_коктейль.mp4",
}


def load_plan():
    with open(PLAN_PATH, encoding="utf-8") as f:
        return json.load(f)


def clip_info(plan, number):
    c = dict(plan["clips"][number - 1])
    sf, ef = c["start_frame"], c["end_frame"]
    c["start"] = sf / plan["fps"]
    c["end"] = ef / plan["fps"]
    c["duration"] = (ef - sf) / plan["fps"]
    c["nframes"] = ef - sf
    c["asset_dir"] = os.path.join(V2_ROOT, c["id"])
    return c


def run(cmd, **kw):
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        raise RuntimeError("command failed (%s): %s" % (r.returncode, " ".join(cmd)))
    return r


def ffprobe_json(path, args):
    r = run([FFPROBE, "-v", "error"] + args + ["-of", "json", path], capture_output=True, text=True)
    return json.loads(r.stdout)


def frame_count(path):
    j = ffprobe_json(path, ["-select_streams", "v:0", "-count_frames", "-show_entries", "stream=nb_read_frames"])
    return int(j["streams"][0]["nb_read_frames"])


def ensure_source_top(clip, plan):
    os.makedirs(clip["asset_dir"], exist_ok=True)
    out = os.path.join(clip["asset_dir"], "source_top.mp4")
    vf = (
        f"trim=start_frame={clip['start_frame']}:end_frame={clip['end_frame']},setpts=PTS-STARTPTS,"
        f"scale={W}:{TOP_H}:flags=lanczos,unsharp=5:5:0.45:5:5:0"
    )
    run([FFMPEG, "-v", "error", "-y", "-i", plan["source"], "-an", "-vf", vf, "-r", "30",
         "-frames:v", str(clip["nframes"]), "-c:v", "libx264", "-preset", "fast", "-crf", "12",
         "-pix_fmt", "yuv420p", "-an", out])
    n = frame_count(out)
    if n != clip["nframes"]:
        raise RuntimeError(f"source_top frame count {n} != {clip['nframes']}")
    print(f"  source_top ready: {n} frames, {W}x{TOP_H}", flush=True)
    return out


def ensure_zal(clip):
    os.makedirs(clip["asset_dir"], exist_ok=True)
    z = ZALIPALKI[clip["id"]]
    raw = z["file"]
    if not os.path.exists(raw):
        raise FileNotFoundError(raw)
    out = os.path.join(clip["asset_dir"], "zalipalka.mp4")
    # resample the MediaRecorder export to exact 30 fps CFR, crop the central band, exact frame count
    vf = f"fps=30,crop={W}:{ZAL_H}:0:{ZAL_CROP_Y},setpts=N/30/TB"
    run([FFMPEG, "-v", "error", "-y", "-i", raw, "-an", "-vf", vf, "-frames:v", str(clip["nframes"]),
         "-r", "30", "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", out])
    n = frame_count(out)
    if n != clip["nframes"]:
        raise RuntimeError(f"zal frame count {n} != {clip['nframes']}")
    info = ffprobe_json(out, ["-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate"])
    st = info["streams"][0]
    print(f"  zalipalka ready ({z['title']}): {n} frames, {st['width']}x{st['height']} @ {st['r_frame_rate']}", flush=True)
    return out


def audio_path(clip):
    a = os.path.join(clip["asset_dir"], "audio.wav")
    if os.path.exists(a):
        return a
    src = os.path.join("video-tools", "shorts", "out", "assets", clip["id"], "audio.wav")
    if not os.path.exists(src):
        raise FileNotFoundError("audio.wav not found for " + clip["id"])
    os.makedirs(clip["asset_dir"], exist_ok=True)
    shutil.copyfile(src, a)
    return a


def assets(clip, plan):
    ensure_source_top(clip, plan)
    ensure_zal(clip)
    audio_path(clip)
    chunks = clip_chunks(plan["transcript"], clip["start"], clip["end"])
    serialize_chunks(chunks, os.path.join(clip["asset_dir"], "captions.json"))
    print(f"  captions: {len(chunks)} chunks", flush=True)
    return chunks


class RawVideo:
    def __init__(self, path, w, h):
        self.w, self.h = w, h
        self.nbytes = w * h * 3
        self.proc = subprocess.Popen(
            [FFMPEG, "-v", "error", "-i", path, "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE,
        )

    def read(self):
        data = self.proc.stdout.read(self.nbytes)
        if len(data) != self.nbytes:
            return None
        return Image.frombytes("RGB", (self.w, self.h), data)

    def close(self):
        if self.proc.stdout:
            self.proc.stdout.close()
        return self.proc.wait()


def caption_renderer(plan, clip):
    chunks = clip_chunks(plan["transcript"], clip["start"], clip["end"])
    return CaptionRenderer(chunks, center_y=CAP_CENTER_Y, top=CAP_TOP, height=CAP_HEIGHT)


def compose(frame: Image.Image, t: float, renderer: CaptionRenderer):
    state = renderer.visible_state(t)
    if state is not None:
        cap = renderer.state_image(*state)
        frame.paste(cap, (0, CAP_TOP), cap)
    return frame


def make_preview(clip, plan, t, out_path):
    os.makedirs(clip["asset_dir"], exist_ok=True)
    src_top = os.path.join(clip["asset_dir"], "source_top.mp4")
    src_zal = os.path.join(clip["asset_dir"], "zalipalka.mp4")
    if not os.path.exists(src_top) or not os.path.exists(src_zal):
        assets(clip, plan)
    tmp_top = os.path.join(clip["asset_dir"], "_preview_top.png")
    tmp_zal = os.path.join(clip["asset_dir"], "_preview_zal.png")
    run([FFMPEG, "-v", "error", "-y", "-ss", f"{t:.4f}", "-i", src_top, "-frames:v", "1", tmp_top])
    run([FFMPEG, "-v", "error", "-y", "-ss", f"{t:.4f}", "-i", src_zal, "-frames:v", "1", tmp_zal])
    frame = Image.new("RGB", (W, H), (0, 0, 0))
    frame.paste(Image.open(tmp_top).convert("RGB"), (0, 0))
    frame.paste(Image.open(tmp_zal).convert("RGB"), (0, TOP_H))
    renderer = caption_renderer(plan, clip)
    compose(frame, t, renderer)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    frame.save(out_path)
    print("preview:", out_path, "caption state:", renderer.visible_state(t), flush=True)
    return out_path


def render(clip, plan):
    os.makedirs(FINAL_ROOT, exist_ok=True)
    adir = clip["asset_dir"]
    src_top = os.path.join(adir, "source_top.mp4")
    src_zal = os.path.join(adir, "zalipalka.mp4")
    audio = audio_path(clip)
    for p in (src_top, src_zal, audio):
        if not os.path.exists(p):
            assets(clip, plan)
            break
    renderer = caption_renderer(plan, clip)
    out_path = os.path.join(FINAL_ROOT, FINAL_NAMES[clip["id"]])
    tmp_out = os.path.join(adir, "final_v2.mp4")

    enc_cmd = [
        FFMPEG, "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
        "-i", audio,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.2", "-g", "60", "-keyint_min", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-frames:v", str(clip["nframes"]),
        "-shortest", "-movflags", "+faststart", tmp_out,
    ]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    top_reader = RawVideo(src_top, W, TOP_H)
    zal_reader = RawVideo(src_zal, W, ZAL_H)
    t0 = time.time()
    try:
        for i in range(clip["nframes"]):
            t = i / FPS
            top = top_reader.read()
            zal = zal_reader.read()
            if top is None or zal is None:
                raise RuntimeError(f"frame reader ended early at {i}/{clip['nframes']}")
            frame = Image.new("RGB", (W, H), (0, 0, 0))
            frame.paste(top, (0, 0))
            frame.paste(zal, (0, TOP_H))
            compose(frame, t, renderer)
            enc.stdin.write(frame.tobytes())
            if i and i % 300 == 0:
                el = time.time() - t0
                print(f"  [{clip['id']}] {i}/{clip['nframes']} frames, {el:.0f}s ({i/el:.1f} fps)", flush=True)
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        code = enc.wait()
        if code != 0:
            raise RuntimeError("final ffmpeg failed: " + err[-2000:])
    finally:
        if enc.poll() is None:
            enc.kill()
        vc = top_reader.close()
        zc = zal_reader.close()
    if vc != 0 or zc != 0:
        raise RuntimeError(f"reader exit codes: top={vc} zal={zc}")
    os.replace(tmp_out, out_path)
    print(f"[{clip['id']}] rendered in {time.time() - t0:.0f}s -> {out_path}", flush=True)
    return out_path


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["assets", "preview", "render"])
    ap.add_argument("--clip", type=int, required=True)
    ap.add_argument("--time", type=float, default=12.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    plan = load_plan()
    clip = clip_info(plan, args.clip)
    if args.stage == "assets":
        assets(clip, plan)
    elif args.stage == "preview":
        out = args.out or os.path.join("video-tools", "shorts", "out", "v2_preview", f"v2_{clip['id']}_t{args.time:.1f}.png")
        make_preview(clip, plan, args.time, out)
    elif args.stage == "render":
        render(clip, plan)


if __name__ == "__main__":
    main()
