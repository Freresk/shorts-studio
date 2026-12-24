"""Grab a preview frame of every zalipalki preset to choose three for the clips."""
import base64
import os
import sys
import time

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from zalibrowser import ZalipalkiBrowser

sys.stdout.reconfigure(encoding="utf-8")
OUT = os.path.join("video-tools", "shorts", "out", "zal_preview", "presets")
os.makedirs(OUT, exist_ok=True)

with ZalipalkiBrowser("video-tools/shorts/out/zalibrowser/profile",
                      "video-tools/shorts/out/zalibrowser/downloads") as b:
    ids = b.evaluate("[...document.querySelectorAll('.card')].map(c => c.dataset.id)")
    titles = {}
    for i, pid in enumerate(ids):
        title = b.select_preset(pid)
        time.sleep(1.6)
        url = b.screenshot_dataurl()
        path = os.path.join(OUT, f"{pid}.png")
        with open(path, "wb") as f:
            f.write(base64.b64decode(url.split(",", 1)[1]))
        titles[pid] = title
        print(i, pid, title, flush=True)

# make a contact sheet: 6 columns x 3 rows, portrait frames from a centered crop
cols, cell_w, cell_h = 6, 240, 430
rows = (len(ids) + cols - 1) // cols
sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + 38)), (10, 12, 22))
d = ImageDraw.Draw(sheet)
try:
    from design import font
    f_title = font("Bold", 19)
    f_id = font("Medium", 13)
except Exception:
    f_title = f_id = None
for i, pid in enumerate(ids):
    im = Image.open(os.path.join(OUT, f"{pid}.png")).convert("RGB")
    # preview canvas is portrait 9:16; scale to cell
    im = im.resize((cell_w - 12, int((cell_w - 12) * im.height / im.width)), Image.Resampling.LANCZOS)
    x = (i % cols) * cell_w + 6
    y = (i // cols) * (cell_h + 38) + 4
    sheet.paste(im, (x, y))
    label = titles[pid]
    d.text((x + 6, y + cell_h - 2), label[:31], font=f_title, fill=(240, 242, 255))
    d.text((x + 6, y + cell_h + 16), pid, font=f_id, fill=(150, 170, 220))
sheet.save(os.path.join("video-tools", "shorts", "out", "zal_preview", "presets_sheet.jpg"), quality=90)
print("sheet saved")
