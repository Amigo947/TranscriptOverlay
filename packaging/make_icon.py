"""Draws the app icon (packaging/app.ico): a dark rounded square with a red record dot
and three transcript lines. Needs only numpy. Run: python packaging/make_icon.py"""
import struct
import zlib
from pathlib import Path

import numpy as np

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SUPERSAMPLE = 4

BG = (32, 36, 44)
DOT = (235, 64, 52)
TEXT = (230, 232, 236)


def _rounded_rect(x, y, x0, y0, x1, y1, r):
    cx = np.clip(x, x0 + r, x1 - r)
    cy = np.clip(y, y0 + r, y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _capsule(x, y, x0, x1, yc, half):
    cx = np.clip(x, x0, x1)
    return (x - cx) ** 2 + (y - yc) ** 2 <= half * half


def draw(size):
    n = size * SUPERSAMPLE
    c = (np.arange(n) + 0.5) / n
    x, y = np.meshgrid(c, c)
    rgba = np.zeros((n, n, 4), np.float32)

    def paint(mask, color):
        rgba[mask, :3] = color
        rgba[mask, 3] = 255

    paint(_rounded_rect(x, y, 0.04, 0.04, 0.96, 0.96, 0.2), BG)
    paint((x - 0.28) ** 2 + (y - 0.30) ** 2 <= 0.095 ** 2, DOT)
    half = 0.05
    paint(_capsule(x, y, 0.47, 0.78, 0.30, half), TEXT)
    paint(_capsule(x, y, 0.22, 0.78, 0.50, half), TEXT)
    paint(_capsule(x, y, 0.22, 0.60, 0.70, half), TEXT)

    # Average each SUPERSAMPLE x SUPERSAMPLE block (colour weighted by alpha).
    blocks = rgba.reshape(size, SUPERSAMPLE, size, SUPERSAMPLE, 4)
    alpha = blocks[..., 3].mean(axis=(1, 3))
    color = (blocks[..., :3] * blocks[..., 3:4]).sum(axis=(1, 3)) / np.maximum(
        blocks[..., 3].sum(axis=(1, 3)), 1e-6)[..., None]
    out = np.dstack([color, alpha])
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def png(pixels):
    h, w, _ = pixels.shape
    raw = b"".join(b"\x00" + pixels[row].tobytes() for row in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(path):
    images = [png(draw(s)) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, data = b"", b""
    for size, img in zip(SIZES, images):
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(img), offset + len(data))
        data += img
    Path(path).write_bytes(header + entries + data)


if __name__ == "__main__":
    out = Path(__file__).with_name("app.ico")
    ico(out)
    print(f"Wrote {out}")
