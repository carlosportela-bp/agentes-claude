"""Folha de contato: 12 quadros do MP4 final nos tempos pedidos (4 x 3, com o tempo em cada um)."""
import os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

mp4, saida = sys.argv[1], sys.argv[2]
TEMPOS = [0.0, 1.3, 3.5, 7.4, 9.0, 12.9, 18.9, 22.9, 25.5, 29.6, 35.8, 42.6]
tmpd = os.path.join(os.path.dirname(saida), "work", "folha"); os.makedirs(tmpd, exist_ok=True)
tw, th, cols = 360, 640, 4
f = ImageFont.truetype(r"C:\GitHub\media_flow\video\vsl-mentoria\ferramentas\fonts\Montserrat-ExtraBold.ttf", 26)
folha = Image.new("RGB", (cols * tw + (cols + 1) * 12, 3 * (th + 44) + 12), (0x0F, 0x0D, 0x0E))
d = ImageDraw.Draw(folha)
for k, t in enumerate(TEMPOS):
    p = os.path.join(tmpd, f"q{k:02d}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", mp4, "-frames:v", "1", p], check=True)
    im = Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS)
    x = 12 + (k % cols) * (tw + 12); y = 12 + (k // cols) * (th + 44)
    folha.paste(im, (x, y))
    d.text((x + 4, y + th + 6), f"{t:.1f} s", font=f, fill=(255, 255, 255))
folha.save(saida)
print("ok ->", saida, folha.size)
