"""프로그램 아이콘 생성 (assets/icon.png, icon.ico, icon.icns)."""
import os

from PIL import Image, ImageDraw

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([40, 40, S - 40, S - 40], radius=200, fill=(26, 115, 232, 255))
d.rounded_rectangle([230, 150, 794, 874], radius=40, fill=(255, 255, 255, 255))  # 문서
for y in (270, 350, 430):
    d.rounded_rectangle([310, y, 714, y + 28], radius=14, fill=(200, 212, 228, 255))
pts = [(310, 700), (390, 590), (450, 720), (530, 600), (600, 700), (714, 640)]  # 서명 획
d.line(pts, fill=(20, 40, 140, 255), width=34, joint="curve")
for x, y in (pts[0], pts[-1]):
    d.ellipse([x - 17, y - 17, x + 17, y + 17], fill=(20, 40, 140, 255))
os.makedirs("assets", exist_ok=True)
img.resize((256, 256), Image.LANCZOS).save("assets/icon.png")
img.save("assets/icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save("assets/icon.icns")
