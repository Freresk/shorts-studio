"""Preview how preset preview screenshots look inside the 1080x1312 bottom panel."""
import os
from PIL import Image, ImageDraw
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import font

ids = ["rings", "hero", "smash", "comet", "plinko", "polygon", "neon", "spiro", "pendulum", "sand", "multi", "lasers"]
labels = {"rings": "Побег из колец", "hero": "Шарик в кольцах", "smash": "Разбивалка", "comet": "Комета", "plinko": "Плинко",
          "polygon": "Растущий шарик", "neon": "Калейдоскоп", "spiro": "Спирограф", "pendulum": "Маятники", "sand": "Песочные часы",
          "multi": "Множители", "lasers": "Лазерные битвы"}
w, h = 300, 365
out = Image.new("RGB", (6 * w, 2 * (h + 36)), (10, 12, 22))
d = ImageDraw.Draw(out)
for i, pid in enumerate(ids):
    im = Image.open(f"video-tools/shorts/out/zal_preview/presets/{pid}.png").convert("RGB")
    # equivalent to world crop y=304..1616 for a 1080x1920 frame
    crop = im.crop((0, round(im.height * 304 / 1920), im.width, round(im.height * 1616 / 1920)))
    crop = crop.resize((w - 8, h - 8), Image.Resampling.LANCZOS)
    x = (i % 6) * w + 4
    y = (i // 6) * (h + 36) + 4
    out.paste(crop, (x, y))
    d.text((x + 4, y + h + 2), labels[pid], font=font("Bold", 21), fill=(240, 242, 255))
out.save("video-tools/shorts/out/zal_preview/crops_sheet.jpg", quality=90)
print("saved crops_sheet.jpg", out.size)
