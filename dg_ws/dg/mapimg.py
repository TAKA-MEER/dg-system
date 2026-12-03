"""OccupancyGrid を灰色の PNG にする（詳細設計 §3）。標準ライブラリだけで書く。"""
from __future__ import annotations

import struct
import zlib
from typing import Sequence

UNKNOWN, FREE, OCCUPIED = 205, 255, 0


def cell_to_gray(v: int) -> int:
    if v < 0:
        return UNKNOWN
    if v >= 100:
        return OCCUPIED
    return int(round(FREE - (FREE - OCCUPIED) * v / 100.0))


def grid_to_png(width: int, height: int, data: Sequence[int]) -> bytes:
    """ROS の行（下から上）を、画像の行（上から下）に返して PNG にする。"""
    if width <= 0 or height <= 0 or len(data) != width * height:
        raise ValueError("bad grid size")
    lut = bytes(cell_to_gray(v) for v in range(-128, 128))
    raw = bytearray()
    for row in range(height - 1, -1, -1):
        raw.append(0)  # フィルタ無し
        start = row * width
        raw += bytes(lut[(v + 128) & 0xFF] for v in data[start:start + width])
    return _png(width, height, bytes(raw))


def _png(width: int, height: int, raw: bytes) -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # 8 bit 灰色
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
