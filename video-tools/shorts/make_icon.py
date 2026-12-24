"""Icon for the Shorts Studio desktop shortcut."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

SIZE = 512
ASSET = Path("video-tools/shorts/assets")
ASSET.mkdir(parents=True, exist_ok=True)

# opaque diagonal gradient background in a rounded square
grad = Image.new("RGB", (SIZE, SIZE))
gd = grad.load()
for y in range(SIZE):
    for x in range(SIZE):
        t = (x * 0.35 + y * 0.65) / SIZE
        gd[x, y] = (int(23 + (105 - 23) * t), int(63 + (37 - 63) * t), int(190 + (112 - 190) * t))
mask = Image.new("L", (SIZE, SIZE), 0)
ImageDraw.Draw(mask).rounded_rectangle((18, 18, SIZE - 18, SIZE - 18), radius=108, fill=255)
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
img.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(img)

# subtle top glass highlight (opaque color blended manually by a gradient strip)
hi = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
hd = ImageDraw.Draw(hi)
hd.ellipse((40, -260, 470, 210), fill=(140, 190, 255, 46))
hi.putalpha(Image.composite(hi.getchannel("A"), Image.new("L", (SIZE, SIZE), 0), mask))
img = Image.alpha_composite(img, hi)
d = ImageDraw.Draw(img)

# white play triangle with a soft shadow
cx, cy = SIZE * 0.51, SIZE * 0.48
tri = [(cx - 95, cy - 122), (cx - 95, cy + 122), (cx + 128, cy)]
shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
ImageDraw.Draw(shadow).polygon([(x + 10, y + 14) for x, y in tri], fill=(0, 0, 0, 120))
shadow = shadow.filter(ImageFilter.GaussianBlur(13))
img = Image.alpha_composite(img, shadow)
d = ImageDraw.Draw(img)
d.polygon(tri, fill=(255, 255, 255, 255))
tri_in = [(cx - 33, cy - 55), (cx - 33, cy + 55), (cx + 60, cy)]
d.polygon(tri_in, fill=(255, 208, 58, 255))

# two small golden caption bars (Short captions motif)
d.rounded_rectangle((288, 365, 440, 392), radius=13, fill=(255, 215, 73, 255))
d.rounded_rectangle((330, 405, 458, 430), radius=12, fill=(255, 215, 73, 235))

# clip to rounded square so highlights never spill outside
out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
out.paste(img, (0, 0), mask)
out.save(ASSET / "shorts_studio.png")
out.save(ASSET / "shorts_studio.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("saved", ASSET / "shorts_studio.png", ASSET / "shorts_studio.ico")
