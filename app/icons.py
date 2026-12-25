"""Vector icons drawn on a tkinter canvas (no emoji, no bitmap assets)."""
from __future__ import annotations

import math


def dot(canvas, cx, cy, r, fill, outline=""):
    return canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                              fill=fill, outline=outline)


def mic(canvas, cx, cy, size, color, width=2.0, fill=""):
    """Microphone: capsule body, arc cradle, stem and base."""
    h = size
    w = size * 0.46
    x0, y0 = cx - w / 2, cy - h / 2
    x1, y1 = cx + w / 2, cy + h / 2 - h * 0.28
    canvas.create_oval(x0, y0, x1, y1, outline=color, width=width, fill=fill)
    canvas.create_line(x0 + 1, y0 + w / 2, x0 + 1, y1 - w / 2,
                       fill=color, width=width)
    canvas.create_line(x1 - 1, y0 + w / 2, x1 - 1, y1 - w / 2,
                       fill=color, width=width)
    r = w * 0.95
    canvas.create_arc(cx - r, y1 - r, cx + r, y1 + r, start=180, extent=180,
                      style="arc", outline=color, width=width)
    canvas.create_line(cx, y1 + r, cx, cy + h / 2 - 1, fill=color, width=width)
    canvas.create_line(cx - w * 0.55, cy + h / 2 - 1, cx + w * 0.55,
                       cy + h / 2 - 1, fill=color, width=width)


def gear(canvas, cx, cy, size, color, width=2.0):
    r = size * 0.30
    canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=width)
    canvas.create_oval(cx - r * 0.34, cy - r * 0.34, cx + r * 0.34, cy + r * 0.34,
                       outline=color, width=max(1.0, width - 0.6))
    for i in range(8):
        angle = math.radians(i * 45)
        x1 = cx + math.cos(angle) * r
        y1 = cy + math.sin(angle) * r
        x2 = cx + math.cos(angle) * (r + size * 0.18)
        y2 = cy + math.sin(angle) * (r + size * 0.18)
        canvas.create_line(x1, y1, x2, y2, fill=color, width=width,
                           capstyle="round")


def lines(canvas, cx, cy, size, color, width=2.0):
    """Log/list icon: three rows with bullets."""
    gap = size * 0.26
    for i in (-1, 0, 1):
        y = cy + i * gap
        canvas.create_oval(cx - size * 0.44, y - 1.6, cx - size * 0.44 + 3.2,
                           y + 1.6, fill=color, outline="")
        canvas.create_line(cx - size * 0.24, y, cx + size * 0.44, y,
                           fill=color, width=width, capstyle="round")


def cross(canvas, cx, cy, size, color, width=2.0):
    s = size * 0.34
    canvas.create_line(cx - s, cy - s, cx + s, cy + s, fill=color, width=width,
                       capstyle="round")
    canvas.create_line(cx + s, cy - s, cx - s, cy + s, fill=color, width=width,
                       capstyle="round")


def spark(canvas, cx, cy, size, color, width=1.8):
    """Four-point star used for the AI toggle."""
    s = size * 0.45
    pts = [cx, cy - s, cx + s * 0.26, cy - s * 0.26, cx + s, cy,
           cx + s * 0.26, cy + s * 0.26, cx, cy + s, cx - s * 0.26,
           cy + s * 0.26, cx - s, cy, cx - s * 0.26, cy - s * 0.26]
    canvas.create_polygon(pts, outline=color, fill="", width=width)


def chevron(canvas, cx, cy, size, color, width=2.0, down=True):
    s = size * 0.32
    if down:
        canvas.create_line(cx - s, cy - s * 0.5, cx, cy + s * 0.5, cx + s,
                           cy - s * 0.5, fill=color, width=width,
                           capstyle="round", joinstyle="round")
    else:
        canvas.create_line(cx - s, cy + s * 0.5, cx, cy - s * 0.5, cx + s,
                           cy + s * 0.5, fill=color, width=width,
                           capstyle="round", joinstyle="round")


def rounded_rect(canvas, x0, y0, x1, y1, radius, **kwargs):
    pts = [x0 + radius, y0, x1 - radius, y0, x1, y0, x1, y0 + radius,
           x1, y1 - radius, x1, y1, x1 - radius, y1, x0 + radius, y1,
           x0, y1, x0, y1 - radius, x0, y0 + radius, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kwargs)


def app_image(size: int = 64):
    """PIL image for the window/tray icon: teal mic on navy rounded square."""
    from PIL import Image, ImageDraw
    scale = 4
    px = size * scale
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, px - 1, px - 1], radius=int(px * 0.24),
                        fill=(11, 18, 32, 255), outline=(20, 184, 166, 255),
                        width=max(2, int(px * 0.03)))
    cx = px / 2
    w = px * 0.20
    top = px * 0.22
    bottom = px * 0.58
    d.rounded_rectangle([cx - w / 2, top, cx + w / 2, bottom],
                        radius=int(w / 2), fill=(20, 184, 166, 255))
    d.arc([cx - px * 0.26, bottom - px * 0.22, cx + px * 0.26, bottom + px * 0.22],
          start=0, end=180, fill=(45, 212, 191, 255), width=int(px * 0.045))
    d.line([cx, bottom + px * 0.22, cx, px * 0.80], fill=(45, 212, 191, 255),
           width=int(px * 0.045))
    d.line([cx - px * 0.13, px * 0.80, cx + px * 0.13, px * 0.80],
           fill=(45, 212, 191, 255), width=int(px * 0.045))
    return img.resize((size, size), Image.LANCZOS)


def write_ico(path) -> bool:
    try:
        img = app_image(256)
        img.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return True
    except Exception:
        return False
