"""Create a one-image overview of the three finished clips."""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from design import font

THUMB_W, THUMB_H = 351, 624
GAP, MARGIN, TOP = 26, 40, 92
lab_font = font("ExtraBold", 30)
small = font("SemiBold", 18)

items = [
    ("video-tools/shorts/out/qa/c1_048.0.png", "ЧАСТЬ 1", "МОДЫ И ИНВЕНТАРЬ"),
    ("video-tools/shorts/out/qa/c2_60,8.png", "ЧАСТЬ 2", "НАСТРОЙКИ И ИНТЕРФЕЙС"),
    ("video-tools/shorts/out/qa/c3_46.png", "ЧАСТЬ 3", "РОКОВОЙ КОКТЕЙЛЬ"),
]
w = MARGIN * 2 + THUMB_W * 3 + GAP * 2
h = TOP + THUMB_H + 60
out = Image.new("RGB", (w, h), (7, 16, 39))
d = ImageDraw.Draw(out)
for i, (path, part, topic) in enumerate(items):
    x = MARGIN + i * (THUMB_W + GAP)
    img = Image.open(path).convert("RGB").resize((THUMB_W, THUMB_H), Image.Resampling.LANCZOS)
    out.paste(img, (x, TOP))
    d.rounded_rectangle((x, TOP - 2, x + THUMB_W - 1, TOP + THUMB_H + 1), radius=8, outline=(91, 137, 241), width=2)
    d.text((MARGIN, 22), "ПАПИЧ × PROJECT ZOMBOID — НАРЕЗКА ДЛЯ SHORTS", font=small, fill=(180, 200, 250))
    # label under thumb
    d.text((x + THUMB_W / 2, TOP + THUMB_H + 26), f"{part}  •  {topic}", font=small, fill=(255, 222, 100), anchor="mm")
os.makedirs("shorts-output", exist_ok=True)
out_path = "shorts-output/превью_клипов.jpg"
out.save(out_path, quality=92)
print("saved", out_path, out.size)
