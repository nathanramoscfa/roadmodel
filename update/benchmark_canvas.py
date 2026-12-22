"""Rasterize the synthetic boards with a small, fixed 5×7 alphabet and indexed PNG."""

from __future__ import annotations

import struct
import zlib

# Each column uses seven bits, with the least significant bit at the top.
GLYPHS = {
    "0": "3e5149453e",
    "1": "00427f4000",
    "2": "4261514946",
    "3": "2141454b31",
    "4": "1814127f10",
    "5": "2745454539",
    "6": "3c4a494930",
    "7": "0109710503",
    "8": "3649494936",
    "9": "064949291e",
    " ": "0000000000",
    "A": "7e1111117e",
    "B": "7f49494936",
    "C": "3e41414122",
    "D": "7f4141221c",
    "E": "7f49494941",
    "F": "7f09090901",
    "G": "3e4149497a",
    "H": "7f0808087f",
    "I": "00417f4100",
    "J": "2040413f01",
    "K": "7f08142241",
    "L": "7f40404040",
    "M": "7f020c027f",
    "N": "7f0408107f",
    "O": "3e4141413e",
    "P": "7f09090906",
    "Q": "3e4151215e",
    "R": "7f09192946",
    "S": "4649494931",
    "T": "01017f0101",
    "U": "3f4040403f",
    "V": "1f2040201f",
    "W": "7f2018207f",
    "X": "6314081463",
    "Y": "0304780403",
    "Z": "6151494543",
}


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


class Canvas:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.palette = ["ffffff"]
        self.rows = [bytearray(width) for _ in range(height)]

    def fill(self, x: int, y: int, w: int, h: int, color: str) -> None:
        if not (0 <= x < x + w <= self.width and 0 <= y < y + h <= self.height):
            raise ValueError("Board content out of bounds")
        if color not in self.palette:
            self.palette.append(color)
        line = bytes([self.palette.index(color)]) * w
        for row in self.rows[y : y + h]:
            row[x : x + w] = line

    def label(self, x: int, y: int, value: object, color: str = "12323f") -> None:
        s = str(value).upper()
        x -= (len(s) * 18 - 3) // 2
        for letter in s:
            for j, col in enumerate(bytes.fromhex(GLYPHS[letter])):
                for i in range(7):
                    if col & (1 << i):
                        self.fill(x + 3 * j, y + 3 * i - 10, 3, 3, color)
            x += 18

    def arrow(self, x: int, y: int, dx: int, dy: int, color: str) -> None:
        for k in range(-12, 15):
            radius = 2 if k < 3 else 14 - k
            if dx:
                self.fill(x + k * dx, y - radius, 1, 2 * radius + 1, color)
            else:
                self.fill(x - radius, y + k * dy, 2 * radius + 1, 1, color)

    def png(self) -> bytes:
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 3, 0, 0, 0)
        palette = bytes.fromhex("".join(self.palette))
        pixels = b"".join(b"\0" + r for r in self.rows)
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"PLTE", palette)
            + chunk(b"IDAT", zlib.compress(pixels, 9))
            + chunk(b"IEND", b"")
        )
