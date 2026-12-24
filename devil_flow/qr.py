"""A QR code for a short link, as rows of 0 and 1, so that no outside service or library sees a sign-in code.

    rows("https://example.com/home#ABCD-EFGH-JKLM")   # -> ["111111100...", ...], without the white border of 4

Byte mode, error correction M (15% of the picture may be dirty or torn), versions 1 to 6: at most 106 bytes.
"""
from __future__ import annotations

# version: (blocks, data bytes in each, check bytes in each)
_BLOCKS = {1: (1, 16, 10), 2: (1, 28, 16), 3: (1, 44, 26), 4: (2, 32, 18), 5: (2, 43, 24), 6: (4, 27, 16)}
MOST = 106

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _EXP[_i + 255] = _x
    _LOG[_x] = _i
    _x = _x << 1 ^ (0x11D if _x & 128 else 0)


def _check_bytes(data: list[int], n: int) -> list[int]:
    """Reed-Solomon: what is left after dividing by the generator polynomial."""
    gen = [1]
    for i in range(n):
        gen = [a ^ (_EXP[_LOG[b] + i] if b else 0) for a, b in zip(gen + [0], [0] + gen)]
    rest = data + [0] * n
    for i in range(len(data)):
        first = rest[i]
        if first:
            for j, g in enumerate(gen):
                rest[i + j] ^= _EXP[_LOG[g] + _LOG[first]]
    return rest[len(data):]


def _bits(raw: bytes, version: int) -> str:
    blocks, size, check = _BLOCKS[version]
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw)
    bits += "0" * min(4, blocks * size * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC if i % 2 == 0 else 0x11 for i in range(blocks * size - len(data))]
    parts = [data[i * size:(i + 1) * size] for i in range(blocks)]
    checks = [_check_bytes(p, check) for p in parts]
    order = [p[i] for i in range(size) for p in parts] + [c[i] for i in range(check) for c in checks]
    return "".join(f"{b:08b}" for b in order) + "0" * (7 if version > 1 else 0)


_MASKS = [lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0, lambda r, c: (r + c) % 3 == 0,
          lambda r, c: (r // 2 + c // 3) % 2 == 0, lambda r, c: r * c % 2 + r * c % 3 == 0,
          lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0, lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0]


def _frame(version: int) -> list[list[int | None]]:
    """The fixed parts: corner squares, timing lines, the small square, and room for the format bits."""
    n = 17 + 4 * version
    m: list[list[int | None]] = [[None] * n for _ in range(n)]
    for top, left in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < n and 0 <= left + c < n:
                    m[top + r][left + c] = int(max(abs(r - 3), abs(c - 3)) in (0, 1, 3))
    if version > 1:
        for r in range(-2, 3):
            for c in range(-2, 3):
                m[n - 7 + r][n - 7 + c] = int(max(abs(r), abs(c)) != 1)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = 1 - i % 2
    return m


def _format_places(n: int) -> list[tuple]:
    """Where each of the 15 format bits goes, twice, the highest bit first."""
    one = [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(r, 8) for r in (7, 5, 4, 3, 2, 1, 0)]
    two = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    return list(zip(one, two))


def _format_bits(mask: int) -> int:
    data = 0b00 << 3 | mask  # 00 is level M
    rest = data << 10
    for i in range(4, -1, -1):
        if rest >> (i + 10) & 1:
            rest ^= 0b10100110111 << i
    return (data << 10 | rest) ^ 0b101010000010010


def _penalty(m: list[list[int]]) -> int:
    n, score = len(m), 0
    for lines in (m, list(zip(*m))):
        for line in lines:
            s = "".join(map(str, line))
            run = 1
            for a, b in zip(s, s[1:] + "x"):
                if a == b:
                    run += 1
                    continue
                score += run - 2 if run >= 5 else 0
                run = 1
            score += 40 * sum(s[i:i + 11] in ("10111010000", "00001011101") for i in range(n - 10))
    score += 3 * sum(m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    dark = sum(map(sum, m)) * 100 / n / n
    return score + 10 * int(abs(dark - 50) // 5)


def rows(text: str) -> list[str]:
    raw = text.encode()
    version = next((v for v, (blocks, size, _) in _BLOCKS.items() if len(raw) <= blocks * size - 2), None)
    if version is None:
        raise ValueError(f"a QR code here holds at most {MOST} bytes")
    frame, n = _frame(version), 17 + 4 * version
    places = _format_places(n)
    for pair in places:
        for r, c in pair:
            frame[r][c] = 0
    frame[n - 8][8] = 1
    free, up = [], True
    for right in [*range(n - 1, 6, -2), 5, 3, 1]:
        for r in range(n - 1, -1, -1) if up else range(n):
            free += [(r, c) for c in (right, right - 1) if frame[r][c] is None]
        up = not up
    bits, best = _bits(raw, version), None
    for i, mask in enumerate(_MASKS):
        m = [list(row) for row in frame]
        for (r, c), bit in zip(free, bits, strict=True):
            m[r][c] = int(bit) ^ mask(r, c)
        for k, pair in enumerate(places):
            for r, c in pair:
                m[r][c] = _format_bits(i) >> (14 - k) & 1
        score = _penalty(m)
        if best is None or score < best[0]:
            best = score, m
    return ["".join(map(str, row)) for row in best[1]]


def in_terminal(text: str) -> str:
    """The code drawn with half blocks, black on white, with its border."""
    wide = [("0" * 4 + r + "0" * 4) for r in rows(text)]
    blank = ["0" * len(wide[0])] * 4
    lines = blank + wide + blank
    lines += [blank[0]] * (len(lines) % 2)
    marks = {("0", "0"): " ", ("1", "0"): "▀", ("0", "1"): "▄", ("1", "1"): "█"}
    return "\n".join("\x1b[30;107m" + "".join(marks[p] for p in zip(a, b)) + "\x1b[0m" for a, b in zip(lines[::2], lines[1::2]))
