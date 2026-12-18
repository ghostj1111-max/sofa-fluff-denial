"""Sofa Fluff Denial.

Draws one 1024x1024 cartoon: a golden retriever sitting proudly in the middle of
an exploded sofa cushion, looking away as if nothing happened, with fluff on its
nose and head. Pure Python standard library, no network, fully deterministic.

Usage: python3 main.py [output_path]   (default /output/entry.png)
"""
import math
import os
import random
import struct
import sys
import zlib

W = H = 1024
SUB = (1.0 / 6.0, 0.5, 5.0 / 6.0)  # vertical sub-samples for anti-aliasing


# --------------------------------------------------------------------------
# Raster canvas
# --------------------------------------------------------------------------
class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    # -- low level -----------------------------------------------------------
    def _blend(self, i, col, t):
        px = self.px
        px[i] = int(px[i] + (col[0] - px[i]) * t + 0.5)
        px[i + 1] = int(px[i + 1] + (col[1] - px[i + 1]) * t + 0.5)
        px[i + 2] = int(px[i + 2] + (col[2] - px[i + 2]) * t + 0.5)

    def _solid(self, y, k0, k1, col, a):
        if k1 <= k0:
            return
        base = (y * W + k0) * 3
        if a >= 0.999:
            self.px[base:base + (k1 - k0) * 3] = bytes(col) * (k1 - k0)
        else:
            for k in range(k1 - k0):
                self._blend(base + 3 * k, col, a)

    def _row(self, y, subs, col, a):
        """Fill pixel row y; subs = one interval list per vertical sub-sample."""
        if y < 0 or y >= H:
            return
        n = len(subs)
        if all(len(s) == 1 for s in subs):
            xs0 = [s[0][0] for s in subs]
            xs1 = [s[0][1] for s in subs]
            lo, hi = min(xs0), max(xs1)
            if hi <= 0 or lo >= W:
                return
            l2, r1 = max(xs0), min(xs1)
            ks = int(math.ceil(l2))
            ke = int(math.floor(r1))
            if ke <= ks:
                ks = ke = int(math.floor(lo))
            ka = max(0, int(math.floor(lo)))
            kb = min(W, int(math.ceil(hi)))
            ks = min(max(ks, ka), kb)
            ke = min(max(ke, ks), kb)
            for k in list(range(ka, ks)) + list(range(ke, kb)):
                c = 0.0
                for j in range(n):
                    ov = min(xs1[j], k + 1) - max(xs0[j], k)
                    if ov > 0:
                        c += ov
                c /= n
                if c > 0.004:
                    self._blend((y * W + k) * 3, col, a * min(c, 1.0))
            self._solid(y, ks, ke, col, a)
            return
        # generic path (several or missing intervals)
        ivs = [iv for s in subs for iv in s]
        if not ivs:
            return
        lo = max(0, int(math.floor(min(iv[0] for iv in ivs))))
        hi = min(W, int(math.ceil(max(iv[1] for iv in ivs))) + 1)
        if hi <= lo:
            return
        span = hi - lo
        cov = [0.0] * (span + 1)
        dif = [0.0] * (span + 2)
        w = 1.0 / n
        for x0, x1 in ivs:
            x0 = max(x0, lo)
            x1 = min(x1, hi)
            if x1 <= x0:
                continue
            i0 = int(math.floor(x0))
            i1 = int(math.floor(x1))
            if i0 == i1:
                cov[i0 - lo] += (x1 - x0) * w
            else:
                cov[i0 - lo] += (i0 + 1 - x0) * w
                if i1 < hi:
                    cov[i1 - lo] += (x1 - i1) * w
                dif[i0 + 1 - lo] += w
                dif[i1 - lo] -= w
        run = 0.0
        start = -1
        for k in range(span):
            run += dif[k]
            c = cov[k] + run
            if c >= 0.996:
                if start < 0:
                    start = k
                continue
            if start >= 0:
                self._solid(y, lo + start, lo + k, col, a)
                start = -1
            if c > 0.004:
                self._blend((y * W + lo + k) * 3, col, a * min(c, 1.0))
        if start >= 0:
            self._solid(y, lo + start, lo + span, col, a)

    # -- shapes ---------------------------------------------------------------
    def ellipse(self, cx, cy, rx, ry, col, a=1.0, rot=0.0):
        if rx <= 0 or ry <= 0:
            return
        c, s = math.cos(rot), math.sin(rot)
        A = c * c / (rx * rx) + s * s / (ry * ry)
        B = 2 * c * s * (1 / (rx * rx) - 1 / (ry * ry))
        C = s * s / (rx * rx) + c * c / (ry * ry)
        ey = math.sqrt((rx * s) ** 2 + (ry * c) ** 2)
        for y in range(max(0, int(cy - ey) - 1), min(H, int(cy + ey) + 2)):
            subs = []
            for f in SUB:
                dy = y + f - cy
                b = B * dy
                disc = b * b - 4 * A * (C * dy * dy - 1)
                if disc < 0:
                    subs.append([])
                else:
                    r = math.sqrt(disc)
                    subs.append([(cx + (-b - r) / (2 * A), cx + (-b + r) / (2 * A))])
            if any(subs):
                self._row(y, subs, col, a)

    def circle(self, cx, cy, r, col, a=1.0):
        self.ellipse(cx, cy, r, r, col, a)

    def poly(self, pts, col, a=1.0):
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        edges = []
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            if y0 != y1:
                edges.append((x0, y0, x1, y1))
        for y in range(max(0, int(min(ys)) - 1), min(H, int(max(ys)) + 2)):
            subs = []
            for f in SUB:
                yy = y + f
                xs = []
                for x0, y0, x1, y1 in edges:
                    if (y0 <= yy < y1) or (y1 <= yy < y0):
                        xs.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
                xs.sort()
                subs.append([(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)])
            if any(subs):
                self._row(y, subs, col, a)

    def line(self, x0, y0, x1, y1, w, col, a=1.0, cap=True):
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        if L < 1e-6:
            if cap:
                self.circle(x0, y0, w / 2, col, a)
            return
        nx, ny = -dy / L * w / 2, dx / L * w / 2
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], col, a)
        if cap and w > 2.5:
            self.circle(x1, y1, w / 2, col, a)

    def polyline(self, pts, w, col, a=1.0):
        if w > 2.5:
            self.circle(pts[0][0], pts[0][1], w / 2, col, a)
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], w, col, a)

    def taper(self, pts, w0, w1, col, a=1.0):
        """A stroke whose width goes from w0 to w1 (one polygon, no seams)."""
        n = len(pts)
        left, right = [], []
        for i in range(n):
            xa, ya = pts[max(i - 1, 0)]
            xb, yb = pts[min(i + 1, n - 1)]
            L = math.hypot(xb - xa, yb - ya) or 1.0
            hw = (w0 + (w1 - w0) * i / max(n - 1, 1)) / 2
            nx, ny = -(yb - ya) / L * hw, (xb - xa) / L * hw
            left.append((pts[i][0] + nx, pts[i][1] + ny))
            right.append((pts[i][0] - nx, pts[i][1] - ny))
        self.poly(left + right[::-1], col, a)
        if w0 > 2.5:
            self.circle(pts[0][0], pts[0][1], w0 / 2, col, a)
        if w1 > 2.5:
            self.circle(pts[-1][0], pts[-1][1], w1 / 2, col, a)

    def hgrad(self, y0, y1, c0, c1, x0=0, x1=W):
        for y in range(max(0, y0), min(H, y1)):
            t = (y - y0) / max(1, (y1 - y0 - 1))
            self._solid(y, x0, x1, mix(c0, c1, t), 1.0)

    def save_png(self, path):
        raw = bytearray()
        stride = W * 3
        px = self.px
        for y in range(H):
            row = px[y * stride:(y + 1) * stride]
            sub = bytearray(stride)
            sub[0:3] = row[0:3]
            prev = row[:-3]
            cur = row[3:]
            sub[3:] = bytes((a - b) & 255 for a, b in zip(cur, prev))
            raw.append(1)
            raw += sub
        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data +
                    struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
               chunk(b"IEND", b""))
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "wb") as f:
            f.write(png)
        return len(png)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def mix(c0, c1, t):
    t = max(0.0, min(1.0, t))
    return (int(c0[0] + (c1[0] - c0[0]) * t + 0.5),
            int(c0[1] + (c1[1] - c0[1]) * t + 0.5),
            int(c0[2] + (c1[2] - c0[2]) * t + 0.5))


def bez(p0, p1, p2, p3, n=24):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def rrect(x0, y0, x1, y1, r, n=8):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def rotate(pts, cx, cy, ang):
    c, s = math.cos(ang), math.sin(ang)
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]


def arc(cx, cy, rx, ry, t0, t1, n=20):
    return [(cx + rx * math.cos(t0 + (t1 - t0) * i / n),
             cy + ry * math.sin(t0 + (t1 - t0) * i / n)) for i in range(n + 1)]


# palette
OUT = (70, 40, 20)
FUR = (224, 166, 76)
FUR_D = (186, 122, 48)
FUR_DD = (150, 92, 36)
FUR_L = (244, 202, 128)
FUR_XL = (252, 230, 178)
SOFA = (50, 132, 142)
SOFA_D = (32, 96, 106)
SOFA_DD = (22, 64, 72)
SOFA_L = (96, 172, 178)
SOFA_OUT = (18, 44, 52)
FLUFF = (252, 252, 254)
FLUFF_S = (214, 218, 232)
FLUFF_O = (160, 166, 186)
INK = (40, 30, 30)


# --------------------------------------------------------------------------
# scene pieces
# --------------------------------------------------------------------------
def draw_room(cv, rng):
    # wall: warm gradient with soft wallpaper stripes and tiny diamonds
    cv.hgrad(0, 760, (250, 226, 196), (238, 198, 160))
    for x in range(0, W, 64):
        cv.poly([(x + 20, 0), (x + 44, 0), (x + 44, 760), (x + 20, 760)], (255, 236, 210), 0.35)
    for yy in range(40, 740, 64):
        for x in range(0, W + 64, 64):
            ox = x + (32 if (yy // 64) % 2 else 0)
            cv.poly([(ox, yy - 6), (ox + 5, yy), (ox, yy + 6), (ox - 5, yy)], (226, 176, 136), 0.55)
    # window with sky, clouds and frame
    cv.poly(rrect(52, 48, 318, 292, 10), (120, 82, 52))
    cv.hgrad(62, 282, (150, 205, 240), (214, 236, 250), 62, 308)
    for cx, cy, r in ((120, 120, 22), (146, 112, 28), (176, 124, 20), (240, 200, 16), (262, 194, 22), (284, 204, 14)):
        cv.circle(cx, cy, r, (255, 255, 255), 0.9)
    cv.poly([(180, 62), (186, 62), (186, 282), (180, 282)], (120, 82, 52))
    cv.poly([(62, 168), (308, 168), (308, 174), (62, 174)], (120, 82, 52))
    cv.poly([(40, 288), (330, 288), (336, 304), (34, 304)], (150, 108, 70))
    # little picture frame: a heart doodle titled "GOOD BOY"
    cv.poly(rrect(372, 70, 470, 168, 6), (120, 82, 52))
    cv.poly(rrect(382, 80, 460, 158, 4), (250, 244, 230))
    cv.circle(410, 108, 12, (214, 70, 80))
    cv.circle(432, 108, 12, (214, 70, 80))
    cv.poly([(398, 113), (444, 113), (421, 140)], (214, 70, 80))
    text(cv, "GOOD BOY", 421, 150, 9, 2.2, INK)
    # sunbeam from the window
    cv.poly([(318, 90), (318, 290), (720, 1024), (980, 1024)], (255, 250, 220), 0.10)
    # baseboard and wood floor
    cv.poly([(0, 748), (W, 748), (W, 772), (0, 772)], (250, 240, 226))
    cv.poly([(0, 770), (W, 770), (W, 774), (0, 774)], (190, 160, 130))
    cv.hgrad(774, H, (190, 128, 78), (156, 98, 56))
    y = 774
    i = 0
    while y < H:
        h = 34 + i * 4
        cv.poly([(0, y), (W, y), (W, y + 2), (0, y + 2)], (120, 74, 40), 0.8)
        off = rng.randint(0, 260)
        for x in range(off, W, 300):
            cv.line(x, y, x, y + h, 2, (120, 74, 40), 0.7, cap=False)
        for _ in range(7):
            gx = rng.randint(0, W)
            gy = y + rng.randint(6, max(7, h - 6))
            cv.line(gx, gy, gx + rng.randint(40, 140), gy + rng.uniform(-2, 2), 1.4,
                    (130, 82, 46), 0.35, cap=False)
        y += h
        i += 1


def stitches(cv, pts, col, a=0.8, dash=7, gap=6, w=2.2):
    acc = 0.0
    on = True
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        L = math.hypot(x1 - x0, y1 - y0)
        t = 0.0
        while t < L:
            step = min((dash if on else gap) - acc, L - t)
            if on:
                cv.line(x0 + (x1 - x0) * t / L, y0 + (y1 - y0) * t / L,
                        x0 + (x1 - x0) * (t + step) / L, y0 + (y1 - y0) * (t + step) / L,
                        w, col, a, cap=False)
            t += step
            acc += step
            if acc >= (dash if on else gap) - 1e-6:
                acc = 0.0
                on = not on


def outlined(cv, pts, col, outline=SOFA_OUT, w=6):
    cv.poly(pts, col)
    cv.polyline(pts + [pts[0]], w, outline)


def inset(pts, d):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        L = math.hypot(x - cx, y - cy) or 1
        out.append((x - (x - cx) / L * d, y - (y - cy) / L * d))
    return out


def draw_sofa(cv, rng):
    # floor shadow under sofa
    cv.ellipse(512, 790, 470, 26, (90, 50, 26), 0.35)
    # legs
    for lx in (88, 920):
        cv.poly([(lx, 770), (lx + 26, 770), (lx + 20, 800), (lx + 6, 800)], (96, 60, 32))
    # back frame
    outlined(cv, rrect(86, 286, 938, 776, 46), SOFA_D)
    # back cushions
    for x0, x1 in ((146, 506), (518, 878)):
        pts = rrect(x0, 306, x1, 612, 44)
        outlined(cv, pts, SOFA)
        cv.ellipse((x0 + x1) / 2, 360, (x1 - x0) / 2 - 30, 36, SOFA_L, 0.45)
        cv.ellipse((x0 + x1) / 2, 590, (x1 - x0) / 2 - 20, 22, SOFA_DD, 0.25)
        stitches(cv, inset(pts, 12) + [inset(pts, 12)[0]], SOFA_L, 0.7)
        for bx in (x0 + 90, (x0 + x1) / 2, x1 - 90):
            for ang in range(0, 360, 60):
                a = math.radians(ang + 30)
                cv.line(bx, 462, bx + 24 * math.cos(a), 462 + 18 * math.sin(a), 2.5, SOFA_DD, 0.5)
            cv.circle(bx, 462, 7, SOFA_DD)
            cv.circle(bx - 2, 460, 2.5, SOFA_L)
    # right seat cushion (left one is gone: it is the exploded one on the floor)
    outlined(cv, rrect(514, 600, 872, 700, 28), SOFA)
    cv.ellipse(693, 620, 150, 14, SOFA_L, 0.5)
    stitches(cv, [(530, 690), (856, 690)], SOFA_L, 0.7)
    # the empty seat: bare deck with springs showing
    outlined(cv, rrect(150, 612, 508, 706, 18), (28, 70, 78))
    for sy in (636, 664, 690):
        pts = [(170 + i * 16, sy + (6 if i % 2 else -6)) for i in range(21)]
        cv.polyline(pts, 3, (150, 160, 168), 0.9)
    cv.ellipse(330, 618, 160, 9, (10, 30, 36), 0.5)
    # front rail
    outlined(cv, rrect(140, 690, 884, 774, 22), SOFA_D)
    stitches(cv, [(160, 704), (864, 704)], SOFA_L, 0.6)
    # arms
    for x0, x1 in ((36, 176), (848, 988)):
        outlined(cv, rrect(x0, 420, x1, 790, 56), SOFA)
        cv.ellipse((x0 + x1) / 2, 452, 58, 30, SOFA_L, 0.5)
        cv.ellipse((x0 + x1) / 2, 760, 56, 22, SOFA_DD, 0.3)
        stitches(cv, [((x0 + x1) / 2 - 40, 490), ((x0 + x1) / 2 - 40, 750)], SOFA_L, 0.5)
    # woven fabric texture: darken a weave pattern on every sofa-coloured pixel
    px = cv.px
    for y in range(286, 800):
        for x in range(36, 990):
            i = (y * W + x) * 3
            r, g, b = px[i], px[i + 1], px[i + 2]
            if b > r + 40 and g > r + 30:
                m = (x + y) % 6
                n = (x - y) % 6
                d = 0
                if m == 0:
                    d = 14
                elif n == 0:
                    d = 9
                if d:
                    px[i] = max(0, r - d)
                    px[i + 1] = max(0, g - d)
                    px[i + 2] = max(0, b - d)


def jagged(cx, cy, rx, ry, rng, n=26, depth=0.35, rot=0.0):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        k = 1.0 if i % 2 == 0 else 1.0 - depth * rng.uniform(0.5, 1.0)
        pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
    return rotate(pts, cx, cy, rot)


def puff(cv, x, y, r, rng, a=1.0, wisps=True):
    """One tuft of cushion stuffing: a soft cluster of round lobes."""
    n = rng.randint(4, 7)
    lobes = [(x + rng.uniform(-0.55, 0.55) * r, y + rng.uniform(-0.45, 0.45) * r,
              r * rng.uniform(0.42, 0.68)) for _ in range(n)]
    for lx, ly, lr in lobes:
        cv.circle(lx, ly, lr + 1.8, FLUFF_O, a)
    for lx, ly, lr in lobes:
        cv.circle(lx, ly, lr, FLUFF_S, a)
    for lx, ly, lr in lobes:
        cv.circle(lx - lr * 0.18, ly - lr * 0.2, lr * 0.78, FLUFF, a)
    if wisps and r > 9:
        for _ in range(rng.randint(1, 3)):
            ang = rng.uniform(0, 2 * math.pi)
            sx, sy = x + math.cos(ang) * r * 0.8, y + math.sin(ang) * r * 0.7
            L = r * rng.uniform(0.4, 0.9)
            ex, ey = sx + math.cos(ang) * L, sy + math.sin(ang) * L
            mx, my = (sx + ex) / 2 + rng.uniform(-4, 4), (sy + ey) / 2 + rng.uniform(-4, 4)
            cv.polyline(bez((sx, sy), (mx, my), (mx, my), (ex, ey), 6), 1.6, FLUFF_O, 0.7 * a)


def speck(cv, x, y, r):
    cv.circle(x, y, r + 0.8, FLUFF_O, 0.8)
    cv.circle(x, y, r, FLUFF)


def burst_lines(cv, cx, cy, r0, r1, n, rng, col=INK, a=0.55, a0=0.0, a1=2 * math.pi):
    for i in range(n):
        ang = a0 + (a1 - a0) * (i + rng.uniform(0.2, 0.8)) / n
        rr0 = r0 * rng.uniform(0.9, 1.1)
        rr1 = r1 * rng.uniform(0.75, 1.1)
        cv.taper([(cx + math.cos(ang) * rr0, cy + math.sin(ang) * rr0),
                  (cx + math.cos(ang) * rr1, cy + math.sin(ang) * rr1)], 1.0, 5.0, col, a)


def draw_sofa_rip(cv, rng):
    """Torn back cushion with stuffing pouring out."""
    cx, cy = 770, 430
    cv.poly(jagged(cx, cy, 70, 46, rng, 24, 0.4, -0.2), (236, 236, 244))
    cv.poly(jagged(cx, cy, 58, 36, rng, 22, 0.35, -0.2), (40, 44, 56))
    # torn flaps folding outward
    for ang in (-2.4, -0.9, 0.6, 2.2):
        bx, by = cx + 62 * math.cos(ang), cy + 40 * math.sin(ang)
        tip = (cx + 104 * math.cos(ang + 0.15), cy + 72 * math.sin(ang + 0.15))
        side = (cx + 72 * math.cos(ang + 0.5), cy + 48 * math.sin(ang + 0.5))
        outlined(cv, [(bx, by), tip, side], SOFA_L, SOFA_OUT, 4)
        cv.polyline([(bx, by), tip], 2, (250, 250, 250), 0.8)
    for i in range(16):
        puff(cv, cx + rng.uniform(-50, 50), cy + rng.uniform(-30, 30), rng.uniform(14, 26), rng)
    # stuffing spilling down the cushion and onto the seat
    for i in range(22):
        t = i / 21
        puff(cv, cx - 10 + rng.uniform(-40, 40) + 30 * t, cy + 40 + 170 * t + rng.uniform(-10, 10),
             rng.uniform(14, 28), rng)
    for i in range(16):
        puff(cv, rng.uniform(560, 860), rng.uniform(592, 640), rng.uniform(14, 26), rng)
    burst_lines(cv, cx, cy, 92, 140, 9, rng, INK, 0.45, -2.9, -0.2)


def draw_floor_cushion(cv, rng):
    """The seat cushion, dragged off the sofa and burst wide open."""
    cx, cy, ang = 210, 878, -0.13
    cv.ellipse(cx + 10, cy + 70, 200, 28, (80, 44, 22), 0.4)
    side = rotate(rrect(cx - 175, cy - 40, cx + 175, cy + 62, 26), cx, cy, ang)
    outlined(cv, side, SOFA_D)
    top = rotate(rrect(cx - 175, cy - 70, cx + 175, cy + 30, 30), cx, cy, ang)
    outlined(cv, top, SOFA)
    piping = rotate(rrect(cx - 162, cy - 58, cx + 162, cy + 18, 22), cx, cy, ang)
    stitches(cv, piping + [piping[0]], SOFA_L, 0.75)
    # the gash
    gash = jagged(cx + 10, cy - 22, 130, 34, rng, 30, 0.45, ang)
    cv.poly(jagged(cx + 10, cy - 22, 140, 42, rng, 30, 0.35, ang), (236, 238, 246))
    cv.poly(gash, (38, 40, 52))
    # torn fabric flaps
    for t in (-0.8, -0.35, 0.15, 0.6, 0.95):
        bx = cx + 10 + 130 * t
        for sgn in (-1, 1):
            by = cy - 22 + sgn * 26
            p = rotate([(bx - 16, by), (bx + 16, by), (bx + rng.uniform(-6, 6), by + sgn * rng.uniform(16, 24))],
                       cx, cy, ang)
            outlined(cv, p, SOFA_L, SOFA_OUT, 3)
            cv.polyline(rotate([(bx - 10, by + sgn * 4), (bx + 10, by + sgn * 4)], cx, cy, ang), 2, FLUFF, 0.8)
    # cartoon explosion of stuffing rising from the gash
    burst_lines(cv, cx + 10, cy - 60, 170, 240, 14, rng, INK, 0.5, -3.0, -0.15)
    # a column of stuffing erupting up out of the gash (kept above it so the rip shows)
    for i in range(34):
        ry = rng.uniform(0.15, 1)
        x = cx + 10 + rng.uniform(-110, 110) * (1 - 0.4 * ry) + 30 * ry
        y = cy - 50 - ry * 150
        puff(cv, x, y, rng.uniform(16, 32) * (1 - 0.35 * ry), rng)
    for i in range(7):
        puff(cv, cx - 90 + 30 * i + rng.uniform(-8, 8), cy - 48 + rng.uniform(-8, 6), rng.uniform(14, 20), rng)


def text(cv, s, cx, cy, h, w, col, a=1.0):
    """Hand-lettered stroke font (only the glyphs this picture uses)."""
    pi = math.pi
    G = {
        "W": (0.8, [[(0, 0), (0.18, 1), (0.4, 0.38), (0.62, 1), (0.8, 0)]]),
        "H": (0.55, [[(0, 0), (0, 1)], [(0.55, 0), (0.55, 1)], [(0, 0.5), (0.55, 0.5)]]),
        "A": (0.62, [[(0, 1), (0.31, 0), (0.62, 1)], [(0.13, 0.64), (0.49, 0.64)]]),
        "T": (0.6, [[(0, 0), (0.6, 0)], [(0.3, 0), (0.3, 1)]]),
        "I": (0.24, [[(0.12, 0), (0.12, 1)], [(0, 0), (0.24, 0)], [(0, 1), (0.24, 1)]]),
        "C": (0.6, [arc(0.32, 0.5, 0.32, 0.5, -0.75, -2 * pi + 0.75)]),
        "O": (0.64, [arc(0.32, 0.5, 0.32, 0.5, 0, 2 * pi, 28)]),
        "U": (0.56, [[(0, 0)] + arc(0.28, 0.66, 0.28, 0.34, pi, 0) + [(0.56, 0)]]),
        "N": (0.55, [[(0, 1), (0, 0), (0.55, 1), (0.55, 0)]]),
        "S": (0.56, [arc(0.28, 0.26, 0.27, 0.25, -0.45, -1.5 * pi) +
                     arc(0.28, 0.755, 0.29, 0.245, -0.5 * pi, pi - 0.45)]),
        "?": (0.54, [arc(0.27, 0.27, 0.27, 0.26, -pi + 0.25, 0.5 * pi) + [(0.27, 0.72)]]),
        "G": (0.62, [arc(0.32, 0.5, 0.32, 0.5, -0.6, -2 * pi + 0.25) + [(0.62, 0.55), (0.36, 0.55)]]),
        "D": (0.58, [[(0, 0), (0, 1)] + arc(0.08, 0.5, 0.5, 0.5, 0.5 * pi, -0.5 * pi)[::-1][::-1] + [(0, 0)]]),
        "B": (0.55, [[(0, 0), (0, 1)], [(0, 0)] + arc(0.3, 0.25, 0.25, 0.25, -0.5 * pi, 0.5 * pi) + [(0, 0.5)],
                     [(0, 0.5)] + arc(0.28, 0.75, 0.27, 0.25, -0.5 * pi, 0.5 * pi) + [(0, 1)]]),
        "Y": (0.6, [[(0, 0), (0.3, 0.5), (0.6, 0)], [(0.3, 0.5), (0.3, 1)]]),
        " ": (0.35, []),
    }
    gap = 0.22
    total = sum(G[c][0] for c in s) + gap * (len(s) - 1)
    x = cx - total * h / 2
    top = cy - h / 2
    for c in s:
        gw, strokes = G[c]
        for st in strokes:
            cv.polyline([(x + px * h, top + py * h) for px, py in st], w, col, a)
        if c == "?":
            cv.circle(x + 0.27 * h, top + 0.95 * h, w * 0.75, col, a)
        x += (gw + gap) * h


def draw_dog(cv, rng):
    # contact shadow
    cv.ellipse(512, 930, 230, 34, (70, 38, 18), 0.4)

    # tail sweeping the floor on the right, half buried in stuffing
    tail = bez((640, 860), (720, 900), (790, 880), (850, 830), 20)
    cv.taper(tail, 54, 18, OUT)
    cv.taper(tail, 44, 10, FUR)
    for i in range(3, 20, 2):
        x, y = tail[i]
        for s in (-1, 1):
            cv.line(x, y, x + 10 * s - 6, y + 22 * (1 if s > 0 else -0.6), 3, FUR_D, 0.7)

    # back, haunches, chest: outline pass then fill pass
    body = [(512, 655, 168, 220, 0), (392, 832, 108, 88, 0.2), (632, 832, 108, 88, -0.2),
            (512, 490, 128, 92, 0)]
    for cx, cy, rx, ry, ro in body:
        cv.ellipse(cx, cy, rx + 5, ry + 5, OUT, 1.0, ro)
    for cx, cy, rx, ry, ro in body:
        cv.ellipse(cx, cy, rx, ry, FUR, 1.0, ro)
    # volume: shade the far side, light the near side
    cv.ellipse(600, 690, 90, 190, FUR_D, 0.45, -0.1)
    cv.ellipse(660, 850, 70, 60, FUR_D, 0.4)
    cv.ellipse(370, 812, 60, 50, FUR_L, 0.45)
    cv.ellipse(430, 640, 60, 160, FUR_L, 0.25, 0.1)
    # puffed proud chest bib with feathery bottom edge
    bib = [(430, 470), (594, 470)]
    for i in range(13):
        t = i / 12
        x = 594 - 164 * t
        y = 600 + 140 * math.sin(math.pi * t) * 0.55 + (26 if i % 2 else 0) + 70
        bib.append((x, y))
    cv.poly(bib, FUR_L)
    cv.ellipse(512, 560, 92, 110, FUR_XL, 0.65)
    for _ in range(60):
        x = rng.uniform(440, 584)
        y = rng.uniform(500, 720)
        cv.polyline(bez((x, y), (x + 4, y + 8), (x - 3, y + 14), (x + 2, y + 22), 6), 2.2,
                    FUR_D if rng.random() < 0.45 else (255, 240, 200), 0.55)
    # fur strokes over the body
    for _ in range(90):
        x = rng.uniform(370, 660)
        y = rng.uniform(560, 900)
        if abs(x - 512) < 95 and y < 720:
            continue
        s = 1 if x > 512 else -1
        cv.polyline(bez((x, y), (x + 5 * s, y + 8), (x + 8 * s, y + 14), (x + 6 * s, y + 22), 5), 2.0,
                    FUR_D, 0.5)
    # hind paws peeking forward
    for px_, s in ((330, -1), (694, 1)):
        cv.ellipse(px_, 912, 56, 26, OUT)
        cv.ellipse(px_, 910, 51, 21, FUR)
        cv.ellipse(px_ - 6 * s, 904, 30, 10, FUR_L, 0.7)

    # front legs, straight and dignified, with golden feathering behind
    for lx, s in ((470, -1), (554, 1)):
        for k in range(5):
            yy = 716 + k * 22
            cv.taper([(lx + 26 * s, yy), (lx + 50 * s, yy + 26)], 12, 2, OUT)
            cv.taper([(lx + 26 * s, yy), (lx + 47 * s, yy + 24)], 8, 1.2, FUR_L)
        leg = [(lx - 36, 696), (lx + 36, 696), (lx + 30, 898), (lx - 30, 898)]
        cv.poly(inset(leg, -5), OUT)
        cv.poly(leg, FUR)
        cv.poly([(lx - 30 * s, 700), (lx - 14 * s, 700), (lx - 14 * s, 894), (lx - 26 * s, 894)], FUR_L, 0.55)
        cv.poly([(lx + 12 * s, 712), (lx + 30 * s, 712), (lx + 26 * s, 894), (lx + 12 * s, 894)], FUR_D, 0.35)
        cv.ellipse(lx, 700, 40, 24, FUR)
    for lx in (468, 556):
        cv.ellipse(lx, 906, 54, 30, OUT)
        cv.ellipse(lx, 904, 49, 25, FUR)
        cv.ellipse(lx - 6, 897, 30, 11, FUR_L, 0.8)
        for t in (-18, 0, 18):
            cv.line(lx + t, 914, lx + t, 928, 3, OUT, 0.9)

    # collar and name tag
    collar = bez((396, 478), (440, 528), (584, 528), (628, 478), 24)
    cv.polyline(collar, 30, OUT)
    cv.polyline(collar, 22, (204, 46, 56))
    cv.polyline([(x, y - 5) for x, y in collar], 4, (240, 110, 110), 0.7)
    cv.circle(512, 544, 22, OUT)
    cv.circle(512, 544, 18, (236, 188, 60))
    cv.circle(506, 538, 6, (255, 236, 160))
    cv.polyline([(504, 548), (512, 556), (520, 548)], 2.5, (170, 120, 30), 0.8)

    draw_head(cv, rng)


def draw_head(cv, rng):
    hx, hy = 512, 340
    # ears behind the head
    for ex, ro, s in ((372, 0.38, -1), (652, -0.38, 1)):
        cv.ellipse(ex, 392, 60, 120, OUT, 1.0, ro)
        cv.ellipse(ex, 392, 55, 115, FUR_D, 1.0, ro)
        cv.ellipse(ex - 6 * s, 380, 30, 90, FUR_DD, 0.35, ro)
        # wavy golden-retriever feathering along the ear's lower edge
        c, sn = math.cos(ro), math.sin(ro)
        for k in range(9):
            t = 0.35 + k * 0.32
            lx, ly = 55 * math.cos(t), 115 * math.sin(t)
            bx, by = ex + lx * c - ly * sn, 392 + lx * sn + ly * c
            nx, ny = (bx - ex), (by - 392)
            L = math.hypot(nx, ny) or 1
            tip = (bx + nx / L * 18 + s * 3, by + ny / L * 15 + 7)
            cv.taper([(bx, by), tip], 18, 3, OUT)
            cv.taper([(bx - nx / L * 3, by - ny / L * 3), (tip[0] - nx / L * 3, tip[1] - ny / L * 3)],
                     11, 1.5, FUR_D)
        for k in range(4):
            yy = 420 + k * 16
            xx = ex + s * (4 + k * 6)
            cv.polyline(bez((xx, yy), (xx + 6 * s, yy + 8), (xx + 2 * s, yy + 16), (xx + 8 * s, yy + 26), 6),
                        2.5, FUR_DD, 0.55)
    # skull and cheeks, held high (chin up: proud)
    parts = [(hx, hy, 148, 126, -0.05), (424, 388, 74, 62, 0.2), (604, 386, 74, 62, -0.2)]
    for cx, cy, rx, ry, ro in parts:
        cv.ellipse(cx, cy, rx + 5, ry + 5, OUT, 1.0, ro)
    for cx, cy, rx, ry, ro in parts:
        cv.ellipse(cx, cy, rx, ry, FUR, 1.0, ro)
    cv.ellipse(hx - 10, 262, 90, 40, FUR_L, 0.55, -0.05)
    cv.ellipse(626, 330, 34, 70, FUR_D, 0.35)
    # cheek fluff tufts
    for cx, s in ((370, -1), (656, 1)):
        for k in range(4):
            yy = 372 + k * 16
            cv.taper([(cx, yy), (cx + 16 * s, yy + 10)], 7, 1.5, FUR, 1.0)
            cv.taper([(cx + 2 * s, yy + 2), (cx + 18 * s, yy + 12)], 2.5, 1, OUT, 0.8)
    # muzzle
    cv.ellipse(518, 412, 92, 64, OUT, 1.0, -0.04)
    cv.ellipse(518, 410, 87, 59, FUR_XL, 1.0, -0.04)
    cv.ellipse(450, 410, 20, 12, (255, 255, 255), 0.4)
    for wx, wy in ((470, 418), (488, 428), (548, 426), (566, 416), (480, 404), (558, 404)):
        cv.circle(wx, wy, 2.4, FUR_DD, 0.8)
    # rosy cheeks
    cv.ellipse(430, 392, 24, 13, (236, 120, 110), 0.3)
    cv.ellipse(606, 390, 24, 13, (236, 120, 110), 0.3)
    # nose
    nose = [(486, 380), (552, 378), (546, 404), (522, 414), (494, 404)]
    cv.ellipse(519, 393, 37, 26, (30, 22, 22))
    cv.ellipse(509, 384, 13, 7, (255, 255, 255), 0.8, -0.2)
    cv.ellipse(503, 400, 6, 4, (10, 8, 8))
    cv.ellipse(535, 400, 6, 4, (10, 8, 8))
    del nose
    # smug closed-mouth smile with an innocent curl at the corner
    cv.polyline([(519, 418), (519, 434)], 5, OUT)
    cv.polyline(bez((519, 434), (504, 446), (478, 446), (462, 432), 14), 5, OUT)
    cv.polyline(bez((519, 434), (540, 446), (566, 442), (582, 424), 14), 5, OUT)
    cv.polyline(bez((582, 424), (588, 420), (590, 414), (588, 408), 6), 4, OUT)
    # eyes: lids half lowered, pupils glancing up and away
    for ex, ey in ((452, 316), (576, 314)):
        cv.ellipse(ex, ey, 31, 25, OUT)
        cv.ellipse(ex, ey, 27, 21, (255, 255, 255))
        cv.circle(ex + 13, ey - 6, 15, (96, 56, 24))
        cv.circle(ex + 15, ey - 7, 8.5, (16, 12, 12))
        cv.circle(ex + 9, ey - 12, 4.2, (255, 255, 255))
        cv.circle(ex + 19, ey - 1, 2, (255, 255, 255), 0.9)
        # upper lid (fur coloured) with a lash line
        lid = arc(ex, ey - 2, 33, 30, math.pi, 2 * math.pi, 16) + [(ex + 33, ey - 6), (ex - 33, ey - 6)]
        cv.poly(arc(ex, ey - 30, 36, 30, 0, math.pi, 16)[::-1] + [(ex - 36, ey - 30), (ex + 36, ey - 30)], FUR)
        del lid
        cv.polyline(arc(ex, ey + 4, 31, 13, math.pi + 0.15, 2 * math.pi - 0.15, 14), 4.5, OUT)
        cv.polyline(bez((ex - 26, ey + 14), (ex - 8, ey + 24), (ex + 8, ey + 24), (ex + 26, ey + 14), 10),
                    2.5, OUT, 0.6)
    # raised innocent eyebrows
    cv.taper(bez((416, 272), (430, 262), (452, 256), (480, 246), 12), 6, 12, FUR_DD)
    cv.taper(bez((612, 270), (598, 260), (576, 254), (548, 244), 12), 6, 12, FUR_DD)
    # little lines of feigned nonchalance by the head
    for k in range(3):
        a0 = -0.95 + k * 0.28
        cv.polyline(arc(512, 300, 205 + k * 4, 180, a0, a0 + 0.16, 4), 3.5, INK, 0.5)

    # EVIDENCE: stuffing stuck on the dog
    puff(cv, 520, 366, 15, rng, wisps=False)   # right on the nose
    puff(cv, 498, 222, 28, rng)                # on top of the head
    puff(cv, 548, 230, 18, rng)
    puff(cv, 372, 300, 20, rng)                # on the left ear
    puff(cv, 596, 432, 12, rng, wisps=False)   # at the corner of the mouth
    cv.polyline(bez((596, 440), (602, 452), (594, 462), (600, 474), 8), 1.8, FLUFF_O, 0.9)
    puff(cv, 470, 896, 16, rng)                # on the paws
    puff(cv, 560, 892, 13, rng)
    puff(cv, 620, 560, 14, rng)                # on the chest fur
    # a scrap of teal sofa fabric caught on the right ear
    scrap = [(640, 436), (684, 446), (690, 470), (682, 476), (688, 488), (676, 492), (680, 504),
             (664, 498), (660, 508), (648, 496), (636, 500), (640, 482), (630, 470)]
    outlined(cv, scrap, SOFA, SOFA_OUT, 3.5)
    stitches(cv, [(642, 446), (682, 456)], SOFA_L, 0.9, 5, 4, 2)
    for x0 in (646, 662, 676):
        cv.polyline([(x0, 500), (x0 - 2, 512), (x0 + 2, 520)], 1.6, SOFA_OUT, 0.9)


def draw_bubble(cv):
    cx, cy = 806, 128
    tail = [(714, 186), (762, 200), (672, 252)]
    cv.ellipse(cx, cy, 200, 98, INK)
    cv.poly(inset(tail, -6), INK)
    cv.ellipse(cx, cy, 193, 91, (255, 255, 255))
    cv.poly(tail, (255, 255, 255))
    cv.ellipse(cx - 40, cy - 60, 90, 18, (235, 240, 250), 0.6)
    text(cv, "WHAT", cx, cy - 32, 50, 7.5, INK)
    text(cv, "CUSHION?", cx, cy + 38, 50, 7.5, INK)


def scatter_fluff(cv, rng, layer):
    """Airborne stuffing and floor drifts; layer 0 behind the dog, 1 in front."""
    head = (512, 360, 220, 200)
    bubble = (590, 20, 1020, 240)

    def free(x, y, r):
        dx, dy = (x - head[0]) / head[2], (y - head[1]) / head[3]
        if dx * dx + dy * dy < 1.0:
            return False
        if bubble[0] - r < x < bubble[2] + r and bubble[1] - r < y < bubble[3] + r:
            return False
        return True

    if layer == 0:
        # airborne tufts (bigger lower, smaller higher: falling and drifting)
        n = 0
        while n < 120:
            x = rng.uniform(10, 1014)
            y = rng.uniform(30, 760)
            r = rng.uniform(6, 13) + (y / 760) * 12
            if not free(x, y, r):
                continue
            n += 1
            puff(cv, x, y, r, rng)
            if rng.random() < 0.35:   # little fall trails
                cv.polyline(bez((x - 2, y - r - 4), (x + 4, y - r - 12), (x - 4, y - r - 20), (x + 2, y - r - 28), 6),
                            1.6, FLUFF_O, 0.55)
        for _ in range(260):
            x = rng.uniform(0, W)
            y = rng.uniform(0, 780)
            if free(x, y, 4):
                speck(cv, x, y, rng.uniform(1.4, 3.2))
        # drifts on the floor behind the dog
        for _ in range(110):
            x = rng.uniform(0, W)
            y = rng.uniform(780, 880)
            puff(cv, x, y, rng.uniform(14, 30), rng)
    else:
        legs = (300, 760, 730, 935)
        items = []
        for _ in range(150):
            x = rng.uniform(-20, W + 20)
            y = rng.uniform(900, 1040)
            if legs[0] < x < legs[2] and y < legs[3]:
                continue
            if x < 400 and y < 985:      # keep the torn cushion in view
                continue
            items.append((y, x, rng.uniform(16, 38)))
        for _ in range(26):   # heaps hugging the paws
            x = rng.uniform(320, 720)
            items.append((rng.uniform(936, 990), x, rng.uniform(16, 28)))
        items.sort()
        for y, x, r in items:
            puff(cv, x, y, r, rng)
        # a few tufts still floating in front of everything
        n = 0
        while n < 28:
            x = rng.uniform(20, 1004)
            y = rng.uniform(60, 760)
            r = rng.uniform(5, 11)
            if not free(x, y, r) or (330 < x < 700 and y > 440):
                continue
            n += 1
            puff(cv, x, y, r, rng)
        for _ in range(120):
            x = rng.uniform(0, W)
            y = rng.uniform(780, H)
            speck(cv, x, y, rng.uniform(1.2, 2.6))
        # scraps of torn teal fabric on the floor
        for _ in range(9):
            x = rng.uniform(40, 1000)
            y = rng.uniform(950, 1010)
            if 380 < x < 640:
                continue
            a = rng.uniform(0, math.pi)
            p = [(x + 18 * math.cos(a), y + 10 * math.sin(a)),
                 (x + 16 * math.cos(a + 2.2), y + 12 * math.sin(a + 2.2)),
                 (x + 20 * math.cos(a + 4.1), y + 9 * math.sin(a + 4.1))]
            outlined(cv, p, SOFA_L, SOFA_OUT, 3)


def vignette(cv):
    px = cv.px
    for y in range(H):
        dy = (y - 512) / 512.0
        for x in range(W):
            dx = (x - 512) / 512.0
            d = dx * dx + dy * dy
            if d > 0.55:
                f = 1.0 - min(0.28, (d - 0.55) * 0.3)
                i = (y * W + x) * 3
                px[i] = int(px[i] * f)
                px[i + 1] = int(px[i + 1] * f)
                px[i + 2] = int(px[i + 2] * f)


def render():
    rng = random.Random(20261216)
    cv = Canvas()
    draw_room(cv, rng)
    draw_sofa(cv, rng)
    draw_sofa_rip(cv, rng)
    scatter_fluff(cv, rng, 0)
    draw_dog(cv, rng)
    draw_floor_cushion(cv, rng)
    scatter_fluff(cv, rng, 1)
    draw_bubble(cv)
    vignette(cv)
    return cv


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    cv = render()
    size = cv.save_png(out)
    print("wrote %s (%d bytes)" % (out, size))


if __name__ == "__main__":
    main()
