"""Generate the PWA icons (no image libraries needed). Run: python tools/make_icons.py"""
import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "flsongs" / "web" / "static"


def png(size: int) -> bytes:
    rows = []
    c = size / 2
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            # background gradient (maskable-safe: full bleed)
            t = (x + y) / (2 * size)
            r, g, b = int(255), int(95 + (179 - 95) * t), int(126 + (107 - 126) * t)
            d = math.hypot(x - c, y - c) / size
            # white disc with a note-like inner dot
            if 0.17 < d < 0.23 or d < 0.07:
                r, g, b = 255, 255, 255
            row += bytes((r, g, b))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


for s in (192, 512):
    (OUT / f"icon-{s}.png").write_bytes(png(s))
    print("wrote", OUT / f"icon-{s}.png")
