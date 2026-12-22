"""LAN IPv4 discovery and zero-dependency ISO/IEC 18004 QR-Code SVG generator.

Supports QR Versions 1..6 (Byte mode, ECC Level L, up to 154 bytes), which
comfortably covers every local LAN URL such as:
  http://192.168.31.128:18765/mobile
"""

from __future__ import annotations

import ipaddress
import socket
import subprocess
import sys
from typing import Any


# ==================== LAN IP DISCOVERY ====================

def _primary_outbound_ip() -> str:
    for target in ("223.5.5.5", "8.8.8.8", "192.168.1.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(0.2)
                s.connect((target, 80))
                ip = s.getsockname()[0]
                if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                    return ip
        except OSError:
            continue
    return ""


def _ip_priority(ip: str, primary: str) -> tuple[int, str]:
    if ip == primary:
        return (0, ip)
    try:
        addr = ipaddress.IPv4Address(ip)
    except ValueError:
        return (9, ip)
    if ip.startswith("192.168."):
        return (1, ip)
    if ip.startswith("10."):
        return (2, ip)
    if addr.is_private:
        return (3, ip)
    return (5, ip)


def discover_lan_ips() -> list[str]:
    """Return likely LAN IPv4 addresses sorted with the primary LAN IP first."""
    primary = _primary_outbound_ip()
    found: set[str] = set()
    if primary:
        found.add(primary)

    # Standard hostname resolution
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                try:
                    if ipaddress.IPv4Address(ip).is_private:
                        found.add(ip)
                except ValueError:
                    pass
    except OSError:
        pass

    # Filter out common virtual hypervisor/WSL/Docker bridge prefixes unless it's the only option
    non_virtual = [
        ip for ip in found
        if not (ip.startswith("172.") and ip != primary and any(x.startswith(("192.168.", "10.")) for x in found))
    ]
    candidates = non_virtual or list(found)
    candidates.sort(key=lambda x: _ip_priority(x, primary))
    return candidates


# ==================== ISO/IEC 18004 QR CODE (BYTE, ECC-L, V1..V6) ====================
# Exact table for Versions 1..6, Error Correction Level L (1 single RS block):
#   version: (size, total_data_codewords, ec_codewords, alignment_centers)
_QR_SPECS: dict[int, tuple[int, int, int, tuple[int, ...]]] = {
    1: (21, 19, 7, ()),
    2: (25, 34, 10, (6, 18)),
    3: (29, 55, 15, (6, 22)),
    4: (33, 80, 20, (6, 26)),
    5: (37, 108, 26, (6, 30)),
    6: (41, 136, 18, (6, 34)),  # V6-L uses 2 blocks; we keep V1..V5 (up to 106 bytes) single-block!
}
# Single-block ECC-L versions V1..V5 hold up to 106 UTF-8 bytes — plenty for any LAN URL!
_SINGLE_BLOCK_VERSIONS = (1, 2, 3, 4, 5)

# GF(256) with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    rem = [0] * ec_count
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(ec_count):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def _encode_codewords(payload: bytes) -> tuple[int, list[int]]:
    n = len(payload)
    ver = None
    for v in _SINGLE_BLOCK_VERSIONS:
        _, data_cw, _, _ = _QR_SPECS[v]
        # 4 bits mode (0100) + 8 bits len + 8*n data bits <= data_cw * 8
        if 4 + 8 + 8 * n <= data_cw * 8:
            ver = v
            break
    if ver is None:
        raise ValueError("URL 过长，超出 QR 编码容量")

    _, data_cw, ec_cw, _ = _QR_SPECS[ver]
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)  # Byte mode
    push(n, 8)
    for b in payload:
        push(b, 8)

    cap_bits = data_cw * 8
    term = min(4, cap_bits - len(bits))
    push(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_bytes = []
    for i in range(0, len(bits), 8):
        byte = 0
        for b in bits[i : i + 8]:
            byte = (byte << 1) | b
        data_bytes.append(byte)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(data_bytes) < data_cw:
        data_bytes.append(pad_bytes[pad_idx])
        pad_idx ^= 1

    ec_bytes = _rs_remainder(data_bytes, ec_cw)
    return ver, data_bytes + ec_bytes


def _format_bits(ecc_format_bits: int, mask_id: int) -> int:
    data = (ecc_format_bits << 3) | mask_id
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _build_matrix(text: str) -> list[list[bool]]:
    ver, codewords = _encode_codewords(text.encode("utf-8"))
    size, _, _, align = _QR_SPECS[ver]

    modules: list[list[bool]] = [[False] * size for _ in range(size)]
    is_func: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, dark: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            modules[r][c] = dark
            is_func[r][c] = True

    # Finder patterns + separators
    def draw_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, in_outer and (on_border or in_center))

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        dark = (i % 2) == 0
        set_func(6, i, dark)
        set_func(i, 6, dark)

    # Alignment patterns
    for ar in align:
        for ac in align:
            if (ar == 6 and ac == 6) or (ar == 6 and ac == size - 7) or (ar == size - 7 and ac == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_func(ar + dr, ac + dc, dark)

    # Reserve format info areas + dark module
    for i in range(9):
        if i != 6:
            set_func(8, i, False)
            set_func(i, 8, False)
    for i in range(8):
        set_func(8, size - 1 - i, False)
        set_func(size - 1 - i, 8, False)
    set_func(size - 8, 8, True)

    # Place data bits in upward/downward 2-column zig-zag
    bit_stream = [(cw >> shift) & 1 for cw in codewords for shift in range(7, -1, -1)]
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    bit = bit_stream[bit_idx] if bit_idx < len(bit_stream) else 0
                    bit_idx += 1
                    modules[row][c] = bool(bit)
        upward = not upward
        col -= 2

    def mask_cond(m: int, r: int, c: int) -> bool:
        if m == 0:
            return (r + c) % 2 == 0
        if m == 1:
            return r % 2 == 0
        if m == 2:
            return c % 3 == 0
        if m == 3:
            return (r + c) % 3 == 0
        if m == 4:
            return (r // 2 + c // 3) % 2 == 0
        if m == 5:
            return (r * c) % 2 + (r * c) % 3 == 0
        if m == 6:
            return ((r * c) % 2 + (r * c) % 3) % 2 == 0
        return ((r + c) % 2 + (r * c) % 3) % 2 == 0

    def apply_format(mat: list[list[bool]], mask_id: int) -> None:
        # ECC Level L format bits = 0b01
        bits = _format_bits(0b01, mask_id)
        for i in range(6):
            mat[8][i] = bool((bits >> (14 - i)) & 1)
        mat[8][7] = bool((bits >> 8) & 1)
        mat[8][8] = bool((bits >> 7) & 1)
        mat[7][8] = bool((bits >> 6) & 1)
        for i in range(6):
            mat[5 - i][8] = bool((bits >> (5 - i)) & 1)
        for i in range(8):
            mat[8][size - 8 + i] = bool((bits >> (7 - i)) & 1)
        for i in range(7):
            mat[size - 1 - i][8] = bool((bits >> (14 - i)) & 1)
        mat[size - 8][8] = True

    def penalty(mat: list[list[bool]]) -> int:
        score = 0
        # Rule 1: runs in rows & cols
        for r in range(size):
            run = 1
            for c in range(1, size):
                if mat[r][c] == mat[r][c - 1]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
        for c in range(size):
            run = 1
            for r in range(1, size):
                if mat[r][c] == mat[r - 1][c]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
        # Rule 2: 2x2 blocks
        for r in range(size - 1):
            for c in range(size - 1):
                v = mat[r][c]
                if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                    score += 3
        # Rule 4: balance
        dark = sum(1 for r in range(size) for c in range(size) if mat[r][c])
        score += abs(dark * 20 - size * size * 10) // (size * size) * 10
        return score

    best_mat = None
    best_score = 10**9
    for mask_id in range(8):
        cand = [
            [
                (not modules[r][c]) if (not is_func[r][c] and mask_cond(mask_id, r, c)) else modules[r][c]
                for c in range(size)
            ]
            for r in range(size)
        ]
        apply_format(cand, mask_id)
        sc = penalty(cand)
        if sc < best_score:
            best_score = sc
            best_mat = cand

    assert best_mat is not None
    return best_mat


def render_qr_svg(text: str, *, quiet: int = 3) -> str:
    """Render text into a crisp, high-contrast standalone SVG QR code."""
    mat = _build_matrix(text)
    n = len(mat)
    total = n + quiet * 2
    rects: list[str] = []
    for r in range(n):
        c = 0
        while c < n:
            if mat[r][c]:
                start = c
                while c < n and mat[r][c]:
                    c += 1
                rects.append(f'<rect x="{start + quiet}" y="{r + quiet}" width="{c - start}" height="1"/>')
            else:
                c += 1
    body = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'shape-rendering="crispEdges" role="img" aria-label="局域网手机访问二维码">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<g fill="#080a0f">{body}</g></svg>'
    )
