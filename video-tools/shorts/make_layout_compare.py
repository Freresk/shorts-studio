"""Build a comparison image of the three Shorts layouts from the layout test clips."""
import os
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
BIN = "video-tools/bin/ffmpeg.exe"
FONTS = Path("video-tools/fonts")
ASSETS = Path("video-tools/shorts/assets")

items = [
    ("classic", "КАК СЕЙЧАС", "видео сверху  ·  залипалка снизу"),
    ("split", "50 / 50", "половина видео  ·  половина залипалка"),
    ("blur", "ЦЕНТР + БЛЮР", "без залипалки  ·  видео по центру"),
]

def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)

frames = []
with tempfile.TemporaryDirectory() as td:
    for i, (layout, title, sub) in enumerate(items):
        jobs = sorted(Path(f"shorts-output/_layouttest_{layout}").glob("*/01.mp4"))
        if not jobs:
            raise SystemExit("no layout test output for " + layout)
        frame = Path(td) / f"{layout}.png"
        subprocess.run([BIN, "-v", "error", "-y", "-ss", "7.5", "-i", str(jobs[0]), "-frames:v", "1", str(frame)], check=True)
        frames.append(Image.open(frame).convert("RGB"))

W, H = 1440, 900
canvas = Image.new("RGB", (W, H), (7, 16, 39))
d = ImageDraw.Draw(canvas)
d.text((50, 28), "SHORTS СТУДИЯ  ·  ТРИ РАСКЛАДКИ", font=font("Montserrat-Black.ttf", 32), fill=(255, 255, 255))
d.text((52, 74), "Один и тот же момент · одна версия звука и субтитров · разные способы занять вертикальный экран",
       font=font("Montserrat-Medium.ttf", 15), fill=(147, 170, 207))

for i, ((layout, title, sub), frame) in enumerate(zip(items, frames)):
    x = 50 + i * 470
    y = 124
    outer_w, outer_h = 410, 704
    # phone-like outer body
    d.rounded_rectangle((x, y, x + outer_w, y + outer_h), radius=38, fill=(16, 31, 62), outline=(55, 90, 150), width=2)
    fw, fh = 382, 679
    thumb = frame.resize((fw, fh), Image.Resampling.LANCZOS)
    # rounded mask for the screenshot
    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=26, fill=255)
    fx, fy = x + (outer_w - fw) // 2, y + (outer_h - fh) // 2
    canvas.paste(thumb, (fx, fy), mask)
    d.rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=26, outline=(72, 115, 190), width=2)
    # notch
    d.rounded_rectangle((x + outer_w // 2 - 42, y + 16, x + outer_w // 2 + 42, y + 27), radius=6, fill=(5, 12, 25))
    d.text((x + outer_w // 2, y + outer_h + 24), title, font=font("Montserrat-ExtraBold.ttf", 22), fill=(255, 213, 76), anchor="ma")
    d.text((x + outer_w // 2, y + outer_h + 55), sub, font=font("Montserrat-Medium.ttf", 13), fill=(190, 207, 235), anchor="ma")

out = ASSETS / "layouts_compare.jpg"
canvas.save(out, quality=93)
print("saved", out)
