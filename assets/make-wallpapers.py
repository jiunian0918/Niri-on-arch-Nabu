#!/usr/bin/env python3
"""生成平板壁纸（2560x1600 物理像素 = 1280x800 逻辑 @2x）。

不依赖 PIL：直接手写 PNG（zlib + zlib 流）。每张是斜向双色渐变 + 柔和光斑。
用法：python3 assets/make-wallpapers.py
"""
import math
import struct
import zlib
from pathlib import Path

W, H = 1280, 800  # 逻辑像素，输出时按 2x 放大一次

PALETTES = {
    "aurora":   ((24, 8, 40), (255, 110, 199), (109, 40, 217)),
    "midnight": ((8, 10, 28), (56, 189, 248), (30, 64, 175)),
    "mint":     ((6, 26, 24), (110, 231, 183), (16, 185, 129)),
    "sunset":   ((40, 10, 20), (251, 146, 60), (219, 39, 119)),
    "graphite": ((14, 14, 16), (148, 163, 184), (51, 65, 85)),
    "sakura":   ((30, 12, 24), (251, 207, 232), (219, 39, 119)),
}


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def render(name, base, c1, c2, scale=2):
    w, h = W * scale, H * scale
    rows = []
    cx, cy = 0.72, 0.18          # 光斑中心（右上）
    for y in range(h):
        row = bytearray()
        v = y / h
        for x in range(w):
            u = x / w
            t = min(1.0, max(0.0, 0.55 * u + 0.45 * v))
            col = lerp(base, lerp(c1, c2, v), t ** 0.85)
            d = math.hypot(u - cx, (v - cy) * 1.6)
            glow = max(0.0, 1.0 - d / 0.55) ** 2
            col = tuple(min(255, int(col[i] + c1[i] * glow * 0.35)) for i in range(3))
            vig = 0.82 + 0.18 * (1.0 - math.hypot(u - 0.5, v - 0.5))
            col = tuple(int(c * vig) for c in col)
            row += bytes(col)
        rows.append(b"\x00" + bytes(row))

    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", raw)
    png += chunk(b"IEND", b"")
    out = Path(__file__).parent / "wallpapers" / f"{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)
    print(f"{out} {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    for name, (base, c1, c2) in PALETTES.items():
        render(name, base, c1, c2)
