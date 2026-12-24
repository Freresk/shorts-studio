"""Build the three vertical quiz clips from the source video.

Stages (per clip):
  assets   backgrounds, audio, scaled video, captions, visualizer clip
  render   compose every frame in Python and pipe raw RGB frames to ffmpeg
  preview  single-frame PNG preview at a given relative time

Examples:
  python video-tools/shorts/build_clip.py preview --clip 1 --time 3.0
  python video-tools/shorts/build_clip.py assets --clip 1
  python video-tools/shorts/build_clip.py render --clip 1
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import wave

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D
from captions import CaptionRenderer, clip_chunks, serialize_chunks
from visualizer import FPS as VIZ_FPS, SIZE as VIZ_SIZE, load_features, render_clip, render_frame

FFMPEG = os.path.join("video-tools", "bin", "ffmpeg.exe")
FFPROBE = os.path.join("video-tools", "bin", "ffprobe.exe")
PLAN_PATH = os.path.join("video-tools", "shorts", "plan.json")
OUT_ROOT = os.path.join("video-tools", "shorts", "out")
ASSET_ROOT = os.path.join(OUT_ROOT, "assets")
FINAL_ROOT = "shorts-output"
FPS = 30

FINAL_NAMES = {
    "clip_01": "01_моды_и_инвентарь.mp4",
    "clip_02": "02_настройки_и_интерфейс.mp4",
    "clip_03": "03_роковой_коктейль.mp4",
}


def load_plan() -> dict:
    with open(PLAN_PATH, encoding="utf-8") as f:
        return json.load(f)


def clip_info(plan: dict, number: int) -> dict:
    clip = plan["clips"][number - 1]
    sf, ef = clip["start_frame"], clip["end_frame"]
    clip["start"] = sf / plan["fps"]
    clip["end"] = ef / plan["fps"]
    clip["duration"] = (ef - sf) / plan["fps"]
    clip["nframes"] = ef - sf
    clip["asset_dir"] = os.path.join(ASSET_ROOT, clip["id"])
    return clip


def run(cmd: list[str], **kw):
    result = subprocess.run(cmd, **kw)
    if result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(cmd)}")
    return result


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
def make_backgrounds(clip: dict, plan: dict):
    os.makedirs(clip["asset_dir"], exist_ok=True)
    for revealed, name in ((False, "bg_before.png"), (True, "bg_after.png")):
        img = D.render_background(clip["quiz"], clip["part"], len(plan["clips"]), revealed)
        img.save(os.path.join(clip["asset_dir"], name))
    print("  backgrounds ready", flush=True)


def ensure_stereo_source(plan: dict):
    path = os.path.join("video-tools", "inspect", "source", "audio", "source_0_180_stereo.wav")
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    run([FFMPEG, "-v", "error", "-y", "-t", "180", "-i", plan["source"], "-vn", "-ac", "2", "-ar", "48000",
         "-c:a", "pcm_s16le", path])
    return path


def make_audio(clip: dict, plan: dict):
    stereo = ensure_stereo_source(plan)
    out = os.path.join(clip["asset_dir"], "audio.wav")
    dur = clip["duration"]
    fade_out = max(0.0, dur - 0.07)
    af = (f"atrim=start={clip['start']:.6f}:end={clip['end']:.6f},asetpts=PTS-STARTPTS,"
          f"afade=t=in:st=0:d=0.025,afade=t=out:st={fade_out:.6f}:d=0.07,volume=-1.0dB")
    run([FFMPEG, "-v", "error", "-y", "-i", stereo, "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out])
    print("  audio ready", flush=True)


def make_scaled_source(clip: dict, plan: dict):
    out = os.path.join(clip["asset_dir"], "source_scaled.mp4")
    vf = (f"trim=start_frame={clip['start_frame']}:end_frame={clip['end_frame']},setpts=PTS-STARTPTS,"
          f"scale={D.VIDEO_W}:{D.VIDEO_H}:flags=lanczos,unsharp=5:5:0.45:5:5:0")
    run([FFMPEG, "-v", "error", "-y", "-i", plan["source"], "-an", "-vf", vf, "-r", "30",
         "-frames:v", str(clip["nframes"]), "-c:v", "libx264", "-preset", "fast", "-crf", "12",
         "-pix_fmt", "yuv420p", out])
    print("  scaled source ready", flush=True)


def make_captions(clip: dict, plan: dict):
    chunks = clip_chunks(os.path.join(os.getcwd(), plan["transcript"]), clip["start"], clip["end"])
    serialize_chunks(chunks, os.path.join(clip["asset_dir"], "captions.json"))
    with open(os.path.join(clip["asset_dir"], "captions.txt"), "w", encoding="utf-8") as f:
        for i, c in enumerate(chunks):
            f.write(f"{i:3d}  {c.start:6.2f}-{c.end:6.2f}  {c.text}\n")
    print(f"  captions ready ({len(chunks)} chunks)", flush=True)
    return chunks


def make_viz(clip: dict, plan: dict):
    out = os.path.join(clip["asset_dir"], "viz.mp4")
    feats = load_features(plan["source_wav"], clip["start"], clip["duration"], clip["nframes"])
    render_clip(feats, out)
    return out


def build_assets(clip: dict, plan: dict):
    os.makedirs(clip["asset_dir"], exist_ok=True)
    make_backgrounds(clip, plan)
    make_captions(clip, plan)
    make_audio(clip, plan)
    make_scaled_source(clip, plan)
    make_viz(clip, plan)


# ---------------------------------------------------------------------------
# Composition
# ---------------------------------------------------------------------------
def compose_frame(frame: Image.Image, t: float, clip: dict, video, viz, renderer: CaptionRenderer,
                  bg_before: Image.Image, bg_after: Image.Image, video_mask, reveal_frame: float, vid_frame: int):
    # frame is modified in place (it has already been initialized to the right background by caller)
    frame.paste(video, (D.VIDEO_X, D.VIDEO_Y), video_mask)
    state = renderer.visible_state(t)
    if state is not None:
        cap = renderer.state_image(*state)
        frame.paste(cap, (0, 1200), cap)
    region = frame.crop((D.VIZ_X, D.VIZ_Y, D.VIZ_X + VIZ_SIZE, D.VIZ_Y + VIZ_SIZE))
    frame.paste(ImageChops.screen(region, viz), (D.VIZ_X, D.VIZ_Y))
    # progress bar
    pd = ImageDraw.Draw(frame, "RGBA")
    frac = min(1.0, (vid_frame + 1) / clip["nframes"])
    xe = 24 + (D.W - 49) * frac
    if xe > 31:
        pd.rounded_rectangle((24, D.PROGRESS_Y, int(round(xe)), D.PROGRESS_Y + 6), radius=3, fill=D.GOLD + (255,))
        # little glowing cap
        pd.ellipse((int(round(xe)) - 5, D.PROGRESS_Y - 2, int(round(xe)) + 5, D.PROGRESS_Y + 8), fill=(255, 245, 196, 255))
    return frame


class RawVideo:
    def __init__(self, path: str, w: int, h: int):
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


def render_clip_final(clip: dict, plan: dict):
    adir = clip["asset_dir"]
    print(f"[{clip['id']}] loading assets", flush=True)
    bg_before = Image.open(os.path.join(adir, "bg_before.png")).convert("RGB")
    bg_after = Image.open(os.path.join(adir, "bg_after.png")).convert("RGB")
    chunks = clip_chunks(os.path.join(os.getcwd(), plan["transcript"]), clip["start"], clip["end"])
    renderer = CaptionRenderer(chunks)
    video_mask = D.rounded_mask((D.VIDEO_W, D.VIDEO_H), D.VIDEO_RADIUS)
    reveal = clip["quiz"]["reveal"]

    os.makedirs(FINAL_ROOT, exist_ok=True)
    out_path = os.path.join(FINAL_ROOT, FINAL_NAMES[clip["id"]])
    tmp_out = os.path.join(adir, "final_render.mp4")

    enc_cmd = [
        FFMPEG, "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{D.W}x{D.H}", "-r", "30", "-i", "-",
        "-i", os.path.join(adir, "audio.wav"),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.2", "-g", "60", "-keyint_min", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-frames:v", str(clip["nframes"]),
        "-shortest", "-movflags", "+faststart", tmp_out,
    ]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    video_reader = RawVideo(os.path.join(adir, "source_scaled.mp4"), D.VIDEO_W, D.VIDEO_H)
    viz_reader = RawVideo(os.path.join(adir, "viz.mp4"), VIZ_SIZE, VIZ_SIZE)

    t0 = time.time()
    try:
        for i in range(clip["nframes"]):
            t = i / FPS
            video = video_reader.read()
            viz = viz_reader.read()
            if video is None or viz is None:
                raise RuntimeError(f"frame reader ended early at frame {i}/{clip['nframes']}")
            frame = (bg_after if t >= reveal else bg_before).copy()
            compose_frame(frame, t, clip, video, viz, renderer, bg_before, bg_after, video_mask, reveal, i)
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
        for p in (enc,):
            if p.poll() is None:
                p.kill()
        vc = video_reader.close()
        zc = viz_reader.close()
    if vc != 0 or zc != 0:
        raise RuntimeError(f"frame reader ffmpeg exit codes: video={vc}, viz={zc}")
    os.replace(tmp_out, out_path)
    print(f"[{clip['id']}] rendered in {time.time() - t0:.0f}s -> {out_path}", flush=True)
    return out_path


# ---------------------------------------------------------------------------
# Preview one frame
# ---------------------------------------------------------------------------
def preview(clip: dict, plan: dict, t: float, out_path: str):
    t = max(0.0, min(clip["duration"] - 0.001, t))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    os.makedirs(clip["asset_dir"], exist_ok=True)
    bg_path = os.path.join(clip["asset_dir"], "bg_after.png" if t >= clip["quiz"]["reveal"] else "bg_before.png")
    if not os.path.exists(bg_path):
        make_backgrounds(clip, plan)
    bg = Image.open(bg_path).convert("RGB")
    # source frame
    tmp_frame = os.path.join(clip["asset_dir"], "_preview_source.png")
    abs_t = clip["start"] + t
    vf = f"scale={D.VIDEO_W}:{D.VIDEO_H}:flags=lanczos,unsharp=5:5:0.45:5:5:0"
    run([FFMPEG, "-v", "error", "-y", "-ss", f"{abs_t:.6f}", "-i", plan["source"], "-frames:v", "1", "-vf", vf, tmp_frame])
    video = Image.open(tmp_frame).convert("RGB")
    chunks = clip_chunks(os.path.join(os.getcwd(), plan["transcript"]), clip["start"], clip["end"])
    renderer = CaptionRenderer(chunks)
    feats = load_features(plan["source_wav"], clip["start"], clip["duration"], clip["nframes"])
    fi = min(clip["nframes"] - 1, int(round(t * FPS)))
    viz = render_frame(fi / FPS, float(feats[fi]))
    frame = bg.copy()
    mask = D.rounded_mask((D.VIDEO_W, D.VIDEO_H), D.VIDEO_RADIUS)
    compose_frame(frame, t, clip, video, viz, renderer, bg, bg, mask, clip["quiz"]["reveal"], fi)
    frame.save(out_path)
    print("preview saved:", out_path, "caption:", getattr(renderer, "visible_state")(t))
    return out_path


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["assets", "render", "preview", "backgrounds", "captions", "audio", "video", "viz"])
    ap.add_argument("--clip", type=int, required=True)
    ap.add_argument("--time", type=float, default=5.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    plan = load_plan()
    clip = clip_info(plan, args.clip)
    if args.stage == "preview":
        out = args.out or os.path.join(OUT_ROOT, "preview", f"{clip['id']}_t{args.time:.1f}.png")
        preview(clip, plan, args.time, out)
    elif args.stage == "assets":
        build_assets(clip, plan)
    elif args.stage == "render":
        render_clip_final(clip, plan)
    elif args.stage == "backgrounds":
        make_backgrounds(clip, plan)
    elif args.stage == "captions":
        make_captions(clip, plan)
    elif args.stage == "audio":
        make_audio(clip, plan)
    elif args.stage == "video":
        make_scaled_source(clip, plan)
    elif args.stage == "viz":
        make_viz(clip, plan)


if __name__ == "__main__":
    main()
