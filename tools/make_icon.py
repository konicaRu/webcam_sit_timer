"""Рисует assets/app.ico для ярлыков: оранжевый квадрат со звёздочкой ✻."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "app.ico"

img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((0, 0, 255, 255), radius=52, fill="#1F1E1C")
d.rounded_rectangle((6, 6, 249, 249), radius=48, outline="#D97757", width=10)
font = ImageFont.truetype("seguisym.ttf", 190)
d.text((128, 136), "✻", font=font, fill="#D97757", anchor="mm")

OUT.parent.mkdir(exist_ok=True)
img.save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
img.save(OUT.with_suffix(".png"))
print(OUT)
