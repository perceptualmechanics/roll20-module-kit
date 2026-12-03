"""A tiny grid-map painter that writes PNG with the standard library (zlib + struct).

The source drew its maps with Pillow; the kit stays on the standard library, so this paints flat shapes only:
filled rectangles, discs, rings and the grid. Coordinates are in squares, (0, 0) the top-left corner; one square is
70 px, Roll20's default. Enough for a placeholder battle map you replace with real art later.
"""
import struct
import zlib

SQ = 70


class Canvas:
    def __init__(self, cols, rows, bg=(0, 0, 0), px=SQ):
        self.px, self.w, self.h = px, cols * px, rows * px
        self.rows = [bytearray(bytes(bg) * self.w) for _ in range(self.h)]

    def _span(self, y, x0, x1, rgb):
        if 0 <= y < self.h:
            x0, x1 = max(0, x0), min(self.w, x1)
            if x1 > x0:
                self.rows[y][x0 * 3:x1 * 3] = bytes(rgb) * (x1 - x0)

    def rect(self, x0, y0, x1, y1, rgb):
        """Fill squares x0..x1, y0..y1 (floats allowed: edges in squares)."""
        p = self.px
        for y in range(int(y0 * p), int(y1 * p)):
            self._span(y, int(x0 * p), int(x1 * p), rgb)

    def disc(self, cx, cy, r, rgb, inner=0.0):
        """A disc (or a ring, with inner > 0) centred at (cx, cy) squares, radius r squares."""
        p = self.px
        cx, cy, r, ri = cx * p, cy * p, r * p, inner * p
        for y in range(int(cy - r), int(cy + r) + 1):
            dy = y + 0.5 - cy
            if dy * dy > r * r:
                continue
            half = (r * r - dy * dy) ** 0.5
            if ri and dy * dy < ri * ri:
                hi = (ri * ri - dy * dy) ** 0.5
                self._span(y, int(cx - half), int(cx - hi), rgb)
                self._span(y, int(cx + hi), int(cx + half), rgb)
            else:
                self._span(y, int(cx - half), int(cx + half), rgb)

    def grid(self, rgb, every=1):
        p = self.px * every
        for y in range(0, self.h, p):
            self._span(y, 0, self.w, rgb)
        for row in self.rows:
            for x in range(0, self.w, p):
                row[x * 3:x * 3 + 3] = bytes(rgb)

    def png(self):
        raw = b''.join(b'\x00' + bytes(r) for r in self.rows)

        def chunk(tag, data):
            return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
        return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', self.w, self.h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.png())
