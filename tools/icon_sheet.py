"""Build an enlarged (4x) contact sheet of icons, for checking them visually.

Usage: python3 tools/icon_sheet.py out.png mapicons/tent.png mapicons/axe.png ...
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pngio as png

def sheet(out, files, S=4, cols=6):
    cols = min(cols, len(files)); rows = (len(files) + cols - 1) // cols
    W, H = cols * (32 * S + 8), rows * (37 * S + 8)
    img = [[(235, 235, 235, 255)] * W for _ in range(H)]
    for i, f in enumerate(files):
        w, h, px = png.read(f)
        ox = (i % cols) * (32 * S + 8) + 4; oy = (i // cols) * (37 * S + 8) + 4
        for y in range(h * S):
            for x in range(w * S):
                r, g, b, a = px[y // S][x // S]; k = a / 255
                br, bg, bb, _ = img[oy + y][ox + x]
                img[oy + y][ox + x] = (round(r * k + br * (1 - k)), round(g * k + bg * (1 - k)), round(b * k + bb * (1 - k)), 255)
    png.write(out, W, H, img)

if __name__ == '__main__':
    sheet(sys.argv[1], sys.argv[2:])
