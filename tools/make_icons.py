"""Draws app/icon-192.png and app/icon-512.png (blue square, white tick) with no image library.

    python tools/make_icons.py
"""
import struct, zlib
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
BLUE = (0xA9, 0x4E, 0x2B)                     # --pen in app/index.html (terracotta; the name is historical)
TICK = [(150, 262), (228, 340), (372, 186)]   # polyline in 512-pixel space


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5


def png(size):
    k = 512 / size
    rows = []
    for y in range(size):
        row = bytearray([0])  # filter byte: none
        for x in range(size):
            px, py = (x + 0.5) * k, (y + 0.5) * k
            d = min(seg_dist(px, py, *TICK[i], *TICK[i + 1]) for i in range(2))
            w = max(0.0, min(1.0, (36 - d) / k))  # stroke 36 wide, one output pixel of anti-aliasing
            row += bytes(round(b + (255 - b) * w) for b in BLUE)
        rows.append(bytes(row))

    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def splash(w, h):
    """Cream picture w x h with the terracotta tick in the middle (the launch screen on Android 11 and older)."""
    BG, side = (0xFB, 0xF6, 0xEF), min(w, h) * 0.5
    k, ox, oy = 512 / side, (w - side) / 2, (h - side) / 2
    rows = []
    for y in range(h):
        row = bytearray([0])
        for x in range(w):
            px, py = (x + 0.5 - ox) * k, (y + 0.5 - oy) * k
            d = min(seg_dist(px, py, *TICK[i], *TICK[i + 1]) for i in range(2))
            wgt = max(0.0, min(1.0, (36 - d) / k))
            row += bytes(round(b + (f - b) * wgt) for b, f in zip(BG, BLUE))
        rows.append(bytes(row))

    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    for n in (192, 512):
        (APP / f"icon-{n}.png").write_bytes(png(n))
        print("wrote", APP / f"icon-{n}.png")


# Android launcher icons for the Capacitor project:  python tools/make_icons.py android
if __name__ == "__main__" and len(__import__("sys").argv) > 1 and __import__("sys").argv[1] == "android":
    RES = APP.parent / "android" / "app" / "src" / "main" / "res"
    for dpi, n in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
        d = RES / f"mipmap-{dpi}"
        if not d.exists():
            continue
        (d / "ic_launcher.png").write_bytes(png(n))
        (d / "ic_launcher_round.png").write_bytes(png(n))
        # foreground layer is 108 dp with the picture in the middle 72 dp: draw the tick smaller
        fg = round(n * 108 / 48)
        TICK_SMALL = [(256 + (x - 256) * 0.62, 256 + (y - 256) * 0.62) for x, y in TICK]
        saved = TICK[:]
        TICK[:] = TICK_SMALL
        (d / "ic_launcher_foreground.png").write_bytes(png(fg))
        TICK[:] = saved
        print("wrote", d)
    for f in sorted(RES.glob("drawable*/splash.png")):  # keep each file's own size
        w, h = struct.unpack(">II", f.read_bytes()[16:24])
        f.write_bytes(splash(w, h))
        print("wrote", f.relative_to(RES), w, h)
