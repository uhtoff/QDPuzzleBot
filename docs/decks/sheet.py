"""Contact sheets of the screenshots shoot.mjs took, six slides to a sheet, for a quick look.

    tools-python docs/decks/sheet.py <folder of sNN.png> [slides per sheet]

Needs Pillow. Writes sheet1.jpg, sheet2.jpg, ... into the same folder.
"""
import glob
import sys

from PIL import Image

folder = sys.argv[1]
per = int(sys.argv[2]) if len(sys.argv) > 2 else 6
files = sorted(glob.glob(folder + "/s[0-9][0-9].png"))
W, H = 760, 428
for k in range(0, len(files), per):
    chunk = files[k:k + per]
    rows = (len(chunk) + 1) // 2
    sheet = Image.new("RGB", (W * 2 + 6, rows * (H + 6)), "#888")
    for i, f in enumerate(chunk):
        small = Image.open(f).convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
        sheet.paste(small, ((i % 2) * (W + 6), (i // 2) * (H + 6)))
    sheet.save(f"{folder}/sheet{k // per + 1}.jpg", quality=84)
print(len(files), "slides")
