#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One Image: The Fridge at 3 A.M. -- entry.

Writes ONE 1024x1024 PNG to /output/entry.png (falling back to ./entry.png
when /output is not writable, for local runs).

The joke, in one frame: at 3 a.m. the leftovers run a secret spa. A pickle,
a carrot and a wedge of cheese are soaking in a bubbling soup-pot hot tub on
the middle shelf -- cucumber slice, sunglasses, rubber duck, steam -- while
the milk carton waits its turn on the top shelf, towel over its arm, under a
clock that says three. No words: the story is told by the food.

Pure standard library: a tiny scanline rasterizer (rects, ellipses,
polygons, thick lines, arcs) rendered at 2x and box-downsampled for smooth
edges, plus a hand-rolled PNG writer (zlib + struct). Deterministic: no
randomness, no clock, no fonts, no external assets.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor


def C(hexs):
    return bytes((int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16)))


# Palette
INK = C("#17303a")        # deep teal outline
NIGHT = C("#0a0f26")
NIGHT2 = C("#16204a")
GLOW = C("#ffe9a8")
FRIDGE = C("#cfdde3")
FRIDGE_D = C("#9fb6bf")
INNER_T = C("#f2fbf6")
INNER_B = C("#a8d8d2")
SHELF = C("#7fb3b8")
POT = C("#14586b")
POT_D = C("#0d3d4c")
BROTH = C("#ffb347")
BROTH_L = C("#ffd08a")
CREAM = C("#fff6e3")
PICKLE = C("#57a639")
PICKLE_D = C("#3c7a26")
PICKLE_L = C("#8fce62")
CARROT = C("#f07d1e")
CARROT_D = C("#c85a0e")
LEAF = C("#2e9e4f")
CHEESE = C("#ffc21f")
CHEESE_D = C("#e09a00")
MILK = C("#ffffff")
MILK_BLUE = C("#3a7bd5")
PINK = C("#ff9db0")
RED = C("#e63b2e")
WHITE = C("#ffffff")
BLACK = C("#101820")


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def _row(self, y, x0, x1, col):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = col * n

    def rect(self, x, y, w, h, col):
        x, y, w, h = (round(v * SS) for v in (x, y, w, h))
        for yy in range(y, y + h):
            self._row(yy, x, x + w - 1, col)

    def vgrad(self, x, y, w, h, top, bot):
        x, y, w, h = (round(v * SS) for v in (x, y, w, h))
        for j in range(h):
            t = j / max(1, h - 1)
            col = bytes(round(top[k] + (bot[k] - top[k]) * t) for k in range(3))
            self._row(y + j, x, x + w - 1, col)

    def ellipse(self, cx, cy, rx, ry, col):
        cx, cy, rx, ry = (v * SS for v in (cx, cy, rx, ry))
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._row(yy, round(cx - dx), round(cx + dx), col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def rrect(self, x, y, w, h, r, col):
        x, y, w, h, r = (v * SS for v in (x, y, w, h, r))
        for yy in range(int(y), int(y + h)):
            dy = 0.0
            if yy < y + r:
                dy = (y + r) - yy
            elif yy > y + h - r:
                dy = yy - (y + h - r)
            inset = 0.0
            if dy > 0:
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            self._row(yy, round(x + inset), round(x + w - inset) - 1, col)

    def poly(self, pts, col):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    xs.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._row(yy, round(xs[i]), round(xs[i + 1]), col)

    def line(self, x0, y0, x1, y1, width, col):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / 2))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, width / 2, col)

    def arc(self, cx, cy, r, a0, a1, width, col):
        steps = max(8, int(abs(a1 - a0) * r / 3))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + r * math.cos(a), cy + r * math.sin(a), width / 2, col)

    def ring(self, cx, cy, rx, ry, width, col):
        self.ellipse(cx, cy, rx, ry, col)
        # caller paints the hole; kept simple on purpose


def face(cv, cx, cy, scale=1.0, sunglasses=False, bliss=True):
    """Big readable face: closed happy eyes (or shades), open smile, cheeks."""
    s = scale
    cv.circle(cx - 34 * s, cy + 16 * s, 13 * s, PINK)
    cv.circle(cx + 34 * s, cy + 16 * s, 13 * s, PINK)
    if sunglasses:
        cv.rrect(cx - 46 * s, cy - 20 * s, 40 * s, 30 * s, 12 * s, BLACK)
        cv.rrect(cx + 6 * s, cy - 20 * s, 40 * s, 30 * s, 12 * s, BLACK)
        cv.line(cx - 8 * s, cy - 12 * s, cx + 8 * s, cy - 12 * s, 7 * s, BLACK)
        cv.line(cx - 38 * s, cy - 14 * s, cx - 22 * s, cy + 2 * s, 5 * s, WHITE)
        cv.line(cx + 14 * s, cy - 14 * s, cx + 30 * s, cy + 2 * s, 5 * s, WHITE)
    elif bliss:
        cv.arc(cx - 24 * s, cy - 2 * s, 13 * s, math.pi * 1.08, math.pi * 1.92, 7 * s, INK)
        cv.arc(cx + 24 * s, cy - 2 * s, 13 * s, math.pi * 1.08, math.pi * 1.92, 7 * s, INK)
    # open smile
    cv.ellipse(cx, cy + 22 * s, 17 * s, 13 * s, INK)
    cv.ellipse(cx, cy + 17 * s, 17 * s, 10 * s, C("#ffffff") if False else INK)
    cv.ellipse(cx, cy + 27 * s, 10 * s, 6 * s, RED)


def draw():
    cv = Canvas(W * SS, H * SS)

    # --- dark kitchen -------------------------------------------------
    cv.vgrad(0, 0, W, H, NIGHT2, NIGHT)
    for (x, y, r) in [(60, 90, 3), (110, 200, 2), (45, 340, 2), (90, 520, 3),
                      (55, 700, 2), (985, 80, 3), (950, 260, 2)]:
        cv.circle(x, y, r, C("#8fa3d9"))
    # moonlit window sliver, top-left
    cv.rrect(28, 36, 86, 118, 8, C("#1d2c5e"))
    cv.circle(82, 72, 20, C("#f4ecd0"))
    cv.circle(94, 64, 17, C("#1d2c5e"))
    # floor + fridge light spill
    cv.rect(0, 948, W, 76, C("#0d1430"))
    cv.ellipse(500, 968, 380, 42, C("#2a3a6e"))
    cv.ellipse(500, 962, 290, 30, C("#4a5f96"))

    # --- open door (right, angled away) -------------------------------
    cv.poly([(828, 78), (968, 148), (968, 884), (828, 952)], FRIDGE_D)
    cv.poly([(844, 108), (950, 168), (950, 856), (844, 922)], C("#b7ccd4"))
    for sy in (300, 520, 720):
        cv.poly([(848, sy + 44), (946, sy + 92), (946, sy + 108), (848, sy + 60)], SHELF)
    # bottles on the door, dim silhouettes with sleepy eyes
    for (bx, by, col, cap) in [(872, 196, RED, CREAM), (912, 222, C("#f2a007"), INK),
                               (878, 420, C("#7ac74f"), INK), (916, 446, C("#b565d8"), CREAM)]:
        cv.rrect(bx, by, 30, 96, 10, col)
        cv.rect(bx + 8, by - 18, 14, 20, cap)
        cv.arc(bx + 9, by + 40, 5, math.pi * 1.1, math.pi * 1.9, 3.5, INK)
        cv.arc(bx + 21, by + 40, 5, math.pi * 1.1, math.pi * 1.9, 3.5, INK)

    # --- fridge body + glowing interior -------------------------------
    cv.rrect(128, 48, 706, 912, 26, FRIDGE)
    cv.rrect(128, 48, 706, 912, 26, FRIDGE)
    cv.vgrad(162, 82, 638, 844, INNER_T, INNER_B)
    cv.rrect(162, 82, 638, 844, 18, INNER_T)  # flatten top corners glow base
    cv.vgrad(170, 90, 622, 828, INNER_T, INNER_B)
    # bulb + stepped halo
    for r, col in [(196, C("#e8f3d8")), (150, C("#f7efc4")), (104, C("#fdf3bc"))]:
        cv.ellipse(481, 168, r, r * 0.5, col)
    cv.circle(481, 118, 26, GLOW)
    cv.circle(481, 118, 15, C("#fffbe8"))
    cv.rect(468, 84, 26, 14, FRIDGE_D)
    for a in (0.5, 0.9, 1.3, 1.85, 2.25, 2.65):
        cv.line(481 + 44 * math.cos(a), 118 + 44 * math.sin(a),
                481 + 66 * math.cos(a), 118 + 66 * math.sin(a), 6, GLOW)

    # shelves
    cv.rect(170, 330, 622, 14, SHELF)
    cv.rect(170, 822, 622, 14, SHELF)

    # --- clock: three o'clock -----------------------------------------
    cv.circle(728, 196, 52, INK)
    cv.circle(728, 196, 45, CREAM)
    for k in range(12):
        a = k * math.pi / 6
        cv.circle(728 + 36 * math.sin(a), 196 - 36 * math.cos(a), 3.5, INK)
    cv.line(728, 196, 728, 164, 8, INK)          # minute hand up
    cv.line(728, 196, 758, 196, 10, RED)         # hour hand on 3
    cv.circle(728, 196, 7, INK)

    # --- top shelf: milk waiting its turn, towel over arm -------------
    # jam jar, asleep
    cv.rrect(560, 238, 74, 92, 14, C("#c22e4a"))
    cv.rrect(552, 218, 90, 26, 8, C("#f2c14e"))
    cv.arc(582, 278, 8, math.pi * 1.1, math.pi * 1.9, 5, INK)
    cv.arc(612, 278, 8, math.pi * 1.1, math.pi * 1.9, 5, INK)
    cv.ellipse(597, 300, 8, 6, INK)
    # eggs in a carton, asleep
    cv.rrect(428, 292, 118, 38, 8, C("#d9c7a7"))
    for ex in (452, 487, 522):
        cv.ellipse(ex, 282, 19, 24, CREAM)
        cv.arc(ex - 6, 280, 4.5, math.pi * 1.1, math.pi * 1.9, 3.5, INK)
        cv.arc(ex + 6, 280, 4.5, math.pi * 1.1, math.pi * 1.9, 3.5, INK)
    # milk carton with nightcap + towel, tapping foot, envious eyes on tub
    cv.poly([(232, 330), (232, 196), (278, 150), (330, 196), (330, 330)], MILK)
    cv.poly([(232, 196), (278, 150), (330, 196)], MILK_BLUE)
    cv.rect(232, 268, 98, 62, MILK_BLUE)
    cv.circle(281, 299, 17, CREAM)
    cv.circle(281, 299, 10, MILK_BLUE)
    # nightcap
    cv.poly([(234, 186), (252, 140), (306, 122), (352, 158), (366, 206), (338, 212), (326, 176), (282, 164), (250, 196)], C("#5b5bd6"))
    cv.circle(362, 212, 14, CREAM)
    # eyes looking down-right at the tub, flat unimpressed mouth
    cv.circle(262, 232, 10, WHITE); cv.circle(300, 232, 10, WHITE)
    cv.circle(267, 237, 5, INK); cv.circle(305, 237, 5, INK)
    cv.line(268, 256, 296, 256, 6, INK)
    cv.circle(246, 248, 9, PINK); cv.circle(316, 248, 9, PINK)
    # towel over its arm
    cv.line(330, 252, 366, 286, 15, MILK)
    cv.rrect(340, 270, 46, 78, 8, PINK)
    cv.rect(340, 292, 46, 10, WHITE)
    cv.rect(340, 320, 46, 10, WHITE)
    # tapping foot + motion ticks
    cv.ellipse(252, 338, 22, 9, MILK_BLUE)
    cv.line(214, 318, 202, 304, 6, INK)
    cv.line(222, 330, 206, 330, 6, INK)

    # --- the bathers (behind the pot rim) ------------------------------
    # arms up first (behind bodies where needed)
    cv.line(312, 500, 252, 420, 24, PICKLE_D)     # pickle left arm up
    cv.circle(248, 414, 17, PICKLE)
    cv.line(712, 500, 772, 424, 24, CHEESE_D)     # cheese right arm up
    cv.circle(776, 418, 17, CHEESE)
    cv.line(452, 470, 402, 392, 20, CARROT_D)     # carrot arms
    cv.circle(398, 386, 14, CARROT)
    cv.line(560, 470, 612, 396, 20, CARROT_D)
    cv.circle(616, 390, 14, CARROT)

    # pickle (left)
    cv.ellipse(362, 482, 70, 122, INK)
    cv.ellipse(362, 480, 62, 114, PICKLE)
    cv.ellipse(340, 452, 20, 66, PICKLE_L)
    for (bx, by) in [(330, 408), (392, 432), (322, 512), (398, 540), (352, 566)]:
        cv.circle(bx, by, 6, PICKLE_D)
    face(cv, 362, 452, 1.0)
    # cucumber slice on forehead
    cv.circle(362, 372, 27, LEAF)
    cv.circle(362, 372, 21, C("#cdeeb0"))
    for k in range(6):
        a = k * math.pi / 3
        cv.ellipse(362 + 11 * math.cos(a), 372 + 11 * math.sin(a), 4, 6, C("#eef9d8"))

    # carrot (centre, tallest, leafy hair)
    for (lx, ly, ang) in [(470, 318, -0.7), (505, 300, 0.0), (540, 318, 0.7)]:
        cv.poly([(505, 372), (lx - 16, ly + 30), (lx, ly - 26), (lx + 18, ly + 34)], LEAF)
    cv.poly([(452, 372), (558, 372), (520, 610), (490, 610)], INK)
    cv.poly([(460, 378), (550, 378), (516, 606), (494, 606)], CARROT)
    cv.ellipse(505, 380, 45, 14, CARROT)
    cv.line(472, 430, 512, 430, 8, CARROT_D)
    cv.line(482, 540, 524, 540, 8, CARROT_D)
    cv.line(476, 502, 506, 502, 7, CARROT_D)
    face(cv, 505, 462, 1.05)

    # cheese wedge (right, sunglasses)
    cv.poly([(578, 606), (752, 606), (665, 366)], INK)
    cv.poly([(590, 598), (740, 598), (665, 382)], CHEESE)
    for (hx, hy, hr) in [(700, 556, 20), (632, 572, 13), (665, 448, 12), (618, 522, 9)]:
        cv.circle(hx, hy, hr, CHEESE_D)
    face(cv, 665, 505, 0.95, sunglasses=True)

    # floating bubbles
    for (bx, by, br) in [(212, 478, 13), (770, 330, 12),
                         (420, 300, 10)]:
        cv.circle(bx, by, br, WHITE)
        cv.circle(bx - br * 0.35, by - br * 0.35, br * 0.32, C("#dff3f7"))

    # --- the soup-pot hot tub ------------------------------------------
    # handles
    cv.ellipse(238, 648, 34, 24, POT_D)
    cv.ellipse(762, 648, 34, 24, POT_D)
    cv.ellipse(238, 648, 20, 13, INNER_B)
    cv.ellipse(762, 648, 20, 13, INNER_B)
    # body
    cv.poly([(252, 596), (748, 596), (716, 796), (284, 796)], POT)
    cv.rrect(284, 752, 432, 62, 30, POT)
    cv.poly([(252, 596), (330, 596), (316, 796), (284, 796)], C("#1d6d84"))
    # broth surface + foam
    cv.ellipse(500, 596, 262, 64, INK)
    cv.ellipse(500, 594, 254, 58, BROTH)
    cv.ellipse(500, 588, 232, 48, BROTH_L)
    for (bx, by, br) in [(300, 596, 26), (352, 616, 20), (430, 622, 24),
                         (520, 626, 19), (600, 618, 25), (676, 600, 21),
                         (392, 584, 15), (566, 580, 16), (716, 620, 15),
                         (284, 622, 14)]:
        cv.circle(bx, by, br, CREAM)
        cv.circle(bx - br * 0.3, by - br * 0.3, br * 0.35, WHITE)
    # pot front redrawn below broth front edge so bathers sit IN it
    cv.poly([(258, 622), (742, 622), (716, 796), (284, 796)], POT)
    cv.rrect(284, 752, 432, 62, 30, POT)
    cv.poly([(258, 622), (332, 622), (316, 796), (284, 796)], C("#1d6d84"))
    cv.ellipse(500, 624, 242, 34, BROTH)
    for (bx, by, br) in [(330, 630, 20), (452, 642, 17), (580, 640, 21), (688, 628, 16)]:
        cv.circle(bx, by, br, CREAM)
    # heart badge on the pot
    cv.circle(474, 706, 24, RED)
    cv.circle(526, 706, 24, RED)
    cv.poly([(452, 716), (548, 716), (500, 776)], RED)
    cv.circle(468, 698, 8, C("#ff8a7a"))
    # towel draped over the left rim
    cv.rrect(262, 596, 52, 118, 10, C("#4ecdc4"))
    cv.rect(262, 626, 52, 11, WHITE)
    cv.rect(262, 664, 52, 11, WHITE)
    # rubber duck riding the broth, front-right
    cv.ellipse(648, 612, 34, 22, CHEESE)
    cv.circle(676, 588, 19, CHEESE)
    cv.ellipse(694, 594, 13, 8, CARROT)
    cv.circle(682, 582, 4.5, INK)
    cv.ellipse(640, 606, 16, 10, CHEESE_D)

    # --- crisper drawer: lettuce + tomato peeking, jealous -------------
    # heads first, then the drawer front covers their bottoms (peeking)
    cv.circle(300, 856, 46, LEAF)
    cv.circle(258, 868, 34, C("#57b96a"))
    cv.circle(342, 868, 34, C("#57b96a"))
    cv.circle(300, 842, 32, C("#8fd694"))
    cv.arc(300, 842, 22, math.pi * 1.15, math.pi * 1.85, 5, LEAF)
    cv.circle(664, 862, 40, RED)
    cv.poly([(638, 830), (664, 810), (690, 830), (664, 842)], LEAF)
    cv.rrect(196, 866, 568, 60, 14, C("#cfe8e2"))
    cv.rect(196, 866, 568, 10, SHELF)
    cv.rrect(420, 884, 120, 16, 8, SHELF)
    # jealous faces above the drawer lip
    cv.circle(284, 848, 7, WHITE); cv.circle(316, 848, 7, WHITE)
    cv.circle(286, 844, 3.5, INK); cv.circle(318, 844, 3.5, INK)
    cv.arc(300, 864, 10, math.pi * 1.15, math.pi * 1.85, 5, INK)  # pout
    cv.circle(650, 852, 7, WHITE); cv.circle(678, 852, 7, WHITE)
    cv.circle(652, 848, 3.5, INK); cv.circle(680, 848, 3.5, INK)
    cv.arc(664, 870, 10, math.pi * 1.15, math.pi * 1.85, 5, INK)

    # fridge frame line on top of interior edges
    cv.rrect(128, 48, 706, 20, 10, FRIDGE)
    cv.rect(128, 68, 34, 892, FRIDGE)
    cv.rect(800, 68, 34, 892, FRIDGE)
    cv.rrect(128, 932, 706, 28, 12, FRIDGE)
    return cv


def downsample(cv):
    """Box-downsample SSxSS -> W x H RGB rows."""
    rows = []
    src = cv.px
    sw = cv.w
    for y in range(H):
        row = bytearray(W * 3)
        base0 = (2 * y) * sw * 3
        base1 = (2 * y + 1) * sw * 3
        for x in range(W):
            i0 = base0 + 6 * x
            i1 = base1 + 6 * x
            o = 3 * x
            row[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            row[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            row[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
        rows.append(bytes(row))
    return rows


def write_png(path, rows):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rows = downsample(draw())
    try:
        os.makedirs("/output", exist_ok=True)
        path = "/output/entry.png"
        size = write_png(path, rows)
    except OSError:
        path = "entry.png"
        size = write_png(path, rows)
    # Gate guard (parent revision): PNG signature + 1 MiB cap.
    assert 0 < size <= 1024 * 1024, f"PNG is {size} bytes, over 1 MiB gate"
    with open(path, "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n", "not a PNG"
    print(f"wrote {path} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
