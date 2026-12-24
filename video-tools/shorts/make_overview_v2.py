"""Preview card for the corrected (v2) shorts."""
import os
import sys
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import font

THUMB_W, THUMB_H = 351, 624
GAP, MARGIN, TOP = 26, 40, 92
items = [
    ("video-tools/shorts/out/v2_qa/v2_c1_17.9.png", "ЧАСТЬ 1  •  ПЛИНКО"),
    ("video-tools/shorts/out/v2_qa/v2_c2_4.3.png", "ЧАСТЬ 2  •  ПЕСОЧНЫЕ ЧАСЫ"),
    ("video-tools/shorts/out/v2_qa/v2_c3_25.0.png", "ЧАСТЬ 3  •  ГОНКА ШАРИКОВ"),
]
w = MARGIN * 2 + THUMB_W * 3 + GAP * 2
h = TOP + THUMB_H + 60
out = Image.new("RGB", (w, h), (7, 16, 39))
d = ImageDraw.Draw(out)
d.text((MARGIN, 22), "ПАПИЧ × PROJECT ZOMBOID — ВЕРСИЯ 2: ВИДЕО + ЗАЛИПАЛКА", font=font("SemiBold", 19), fill=(180, 200, 250))
for i, (path, label) in enumerate(items):
    x = MARGIN + i * (THUMB_W + GAP)
    img = Image.open(path).convert("RGB").resize((THUMB_W, THUMB_H), Image.Resampling.LANCZOS)
    out.paste(img, (x, TOP))
    d.rounded_rectangle((x, TOP - 2, x + THUMB_W - 1, TOP + THUMB_H + 1), radius=8, outline=(91, 137, 241), width=2)
    d.text((x + THUMB_W / 2, TOP + THUMB_H + 28), label, font=font("Bold", 21), fill=(255, 222, 100), anchor="mm")
out_path = os.path.join("shorts-output", "превью_клипов.jpg")
out.save(out_path, quality=92)
print("saved", out_path, out.size)
