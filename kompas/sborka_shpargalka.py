# -*- coding: utf-8 -*-
"""шпаргалка для черчения сборки от руки: те же виды, что в sborka_drawing.py, крупно и по шагам, со всеми размерами.
КОМПАС не нужен. запуск: python sborka_shpargalka.py папка — положит туда shpargalka.html, дальше его печатает браузер.
синее — размеры только для черчения, на чистовик они не идут (там остаются 80*, 60*, 70*)."""
import html
import math
import os
import sys

import korpus_drawings as K
import oform7 as O
import plastina_drawings as PD
import sborka_drawing as A
import standart as N

PW, PH = 1480.0, 900.0                      # поле рисунка на странице, px
BLACK, GREY, BLUE = "#111", "#c4c4c4", "#0b4fd6"


def fmt(v):
    return ("%.1f" % v).rstrip("0").rstrip(".").replace(".", ",")


class Pen:
    """вместо d2 КОМПАСа: собирает линии вида в svg."""

    def __init__(self, page, dx=0.0, dy=0.0, color=BLACK, hatch=True):
        self.p, self.dx, self.dy, self.color, self.hatch_on = page, dx, dy, color, hatch

    def _st(self, style):
        w = {1: 2.6, 2: 1.0, 3: 1.0}.get(style, 1.0)
        dash = ' stroke-dasharray="16 4 3 4"' if style == 3 else ""
        return 'stroke="{}" stroke-width="{}" fill="none" stroke-linecap="round"{}'.format(self.color, w, dash)

    def ksLineSeg(self, x1, y1, x2, y2, style=1):
        a, b = self.p.xy(x1 + self.dx, y1 + self.dy), self.p.xy(x2 + self.dx, y2 + self.dy)
        self.p.out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" %s/>' % (a + b + (self._st(style),)))

    def ksCircle(self, x, y, r, style=1):
        c = self.p.xy(x + self.dx, y + self.dy)
        self.p.out.append('<circle cx="%.2f" cy="%.2f" r="%.2f" %s/>' % (c + (r * self.p.k, self._st(style))))

    def ksArcBy3Points(self, x1, y1, x2, y2, x3, y3, style=1):
        d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
        s1, s2, s3 = x1 * x1 + y1 * y1, x2 * x2 + y2 * y2, x3 * x3 + y3 * y3
        ux = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / d
        uy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / d
        r = math.hypot(x1 - ux, y1 - uy)
        a = [math.atan2(y - uy, x - ux) for x, y in ((x1, y1), (x2, y2), (x3, y3))]
        full = (a[2] - a[0]) % (2 * math.pi)
        if (a[1] - a[0]) % (2 * math.pi) > full:
            full -= 2 * math.pi
        pts = [(ux + r * math.cos(a[0] + full * i / 24), uy + r * math.sin(a[0] + full * i / 24)) for i in range(25)]
        for p, q in zip(pts, pts[1:]):
            self.ksLineSeg(p[0], p[1], q[0], q[1], style)

    def ksText(self, *a):
        pass


def fake_hatch(d2, regions, angle=45, step=2.0):
    if not d2.hatch_on:
        return
    for pts in regions:
        d2.p.n += 1
        s, i = step * d2.p.k, "h%d_%d" % (id(d2.p) % 99999, d2.p.n)
        d2.p.out.append('<pattern id="%s" width="%.2f" height="%.2f" patternUnits="userSpaceOnUse" patternTransform="rotate(%d)">'
                        '<line x1="0" y1="0" x2="0" y2="%.2f" stroke="#9a9a9a" stroke-width="1"/></pattern>'
                        % (i, s, s, 45 if angle == 45 else -45, s))
        d2.p.out.append('<polygon points="%s" fill="url(#%s)"/>' % (
            " ".join("%.2f,%.2f" % d2.p.xy(x + d2.dx, y + d2.dy) for x, y in pts), i))


def axis(T, d2, x1, y1, x2, y2):
    d2.ksLineSeg(x1, y1, x2, y2, 3)


def no(*a, **k):
    pass


K.hatch = A.hatch = PD.K.hatch = fake_hatch
O.put_axis = axis
O.put_axis_gaps = lambda T, d2, y, xs: d2.ksLineSeg(xs[0], y, xs[-1], y, 3)
O.put_centre = lambda T, d2, x, y, s: (d2.ksLineSeg(x - s, y, x + s, y, 2), d2.ksLineSeg(x, y - s, x, y + s, 2))
O.put_position = no


def cut(T, d2, p0, p1, letter, up=True):
    for (x, y), s in ((p0, 1), (p1, -1)):
        d2.ksLineSeg(x, y, x + s * 12.0, y, 1)
        d2.ksLineSeg(x + s * 3.0, y, x + s * 3.0, y - 10, 2)
        d2.p.text(d2.dx + x + s * 3.0 - s * 4.0, d2.dy + y - 8, letter, BLACK, 30 if d2.p.k > 5 else 20)


O.put_cut = cut


class Page:
    def __init__(self, title, box, notes, fs=22):
        self.title, self.notes, self.out, self.over, self.n, self.fs = title, notes, [], [], 0, fs
        x0, y0, x1, y1 = box
        self.k = min(PW / (x1 - x0), PH / (y1 - y0))
        self.ox = (PW - self.k * (x1 - x0)) / 2 - self.k * x0
        self.oy = (PH + self.k * (y1 - y0)) / 2 + self.k * y0

    def xy(self, x, y):
        return self.ox + self.k * x, self.oy - self.k * y

    def pen(self, dx=0.0, dy=0.0, color=BLACK, hatch=True):
        return Pen(self, dx, dy, color, hatch)

    def text(self, x, y, s, color=BLUE, size=None, anchor="middle", rot=0):
        px, py = self.xy(x, y)
        self._label(px, py, s, color, size or self.fs, anchor, rot)

    def _label(self, px, py, s, color, size, anchor="middle", rot=0):
        self.over.append('<text x="%.1f" y="%.1f" font-size="%.1f" fill="%s" text-anchor="%s" font-weight="600" '
                         'stroke="#fff" stroke-width="5" paint-order="stroke" transform="rotate(%d %.1f %.1f)">%s</text>'
                         % (px, py + size * 0.35, size, color, anchor, rot, px, py, html.escape(s)))

    def _seg(self, x1, y1, x2, y2, w=1.3):
        self.over.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%.1f"/>'
                         % (x1, y1, x2, y2, BLUE, w))

    def _arrow(self, x, y, ax, ay):
        """стрелка остриём в (x, y), хвост в сторону (ax, ay)."""
        a, b = 13, 4
        self.over.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>' % (
            x, y, x + ax * a - ay * b, y + ay * a + ax * b, x + ax * a + ay * b, y + ay * a - ax * b, BLUE))

    def _dim(self, p, q, horiz, s, side):
        gap = abs(q[0] - p[0]) if horiz else abs(q[1] - p[1])
        w = len(s) * self.fs * 0.56
        ux, uy = (1, 0) if horiz else (0, 1)
        inside = gap > 34
        if inside:
            self._seg(p[0], p[1], q[0], q[1])
        else:
            self._seg(p[0] - ux * 22, p[1] - uy * 22, q[0] + ux * 22, q[1] + uy * 22)
        sg = 1 if inside else -1
        self._arrow(p[0], p[1], ux * sg, uy * sg)
        self._arrow(q[0], q[1], -ux * sg, -uy * sg)
        off = self.fs * 0.62
        if gap > w + 6:
            c = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        elif side > 0:
            c = (q[0] + ux * (26 + w / 2), q[1] + uy * (26 + w / 2))
        else:
            c = (p[0] - ux * (26 + w / 2), p[1] - uy * (26 + w / 2))
        if horiz:
            self._label(c[0], c[1] - (off if gap > w + 6 else 0), s, BLUE, self.fs)
        else:
            self._label(c[0] - (off if gap > w + 6 else 0), c[1], s, BLUE, self.fs, rot=-90)

    def h(self, x1, x2, y, f1, f2=None, s=None, side=1):
        """размер по горизонтали: линия на высоте y, выносные от высот f1 и f2. side — куда число, если тесно."""
        f2 = f1 if f2 is None else f2
        p, q = self.xy(x1, y), self.xy(x2, y)
        for x, f in ((x1, f1), (x2, f2)):
            if abs(f - y) > 0.01:
                a, b = self.xy(x, f), self.xy(x, y)
                self._seg(a[0], a[1], b[0], b[1] + (8 if b[1] > a[1] else -8), 0.9)
        self._dim(p, q, True, s or fmt(abs(x2 - x1)), side)

    def v(self, y1, y2, x, f1, f2=None, s=None, side=1):
        """размер по вертикали: линия на x, выносные от f1 и f2. side=1 — число выше, если тесно."""
        f2 = f1 if f2 is None else f2
        p, q = self.xy(x, max(y1, y2)), self.xy(x, min(y1, y2))
        for y, f in ((y1, f1), (y2, f2)):
            if abs(f - x) > 0.01:
                a, b = self.xy(f, y), self.xy(x, y)
                self._seg(a[0], a[1], b[0] + (8 if b[0] > a[0] else -8), b[1], 0.9)
        self._dim(p, q, False, s or fmt(abs(y2 - y1)), -side)

    def lead(self, x, y, tx, ty, s, anchor="start", size=None):
        """выноска: стрелка в (x, y), надпись у (tx, ty)."""
        a, b = self.xy(x, y), self.xy(tx, ty)
        self._seg(a[0], a[1], b[0], b[1])
        d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        self._arrow(a[0], a[1], (b[0] - a[0]) / d, (b[1] - a[1]) / d)
        self._label(b[0] + (6 if anchor == "start" else -6), b[1], s, BLUE, size or self.fs, anchor)

    def html(self, i, total):
        return ('<section><h1>%d/%d. %s</h1><svg width="%d" height="%d" font-family="Arial">%s%s</svg><ul>%s</ul></section>'
                % (i, total, html.escape(self.title), PW, PH, "".join(self.out), "".join(self.over),
                   "".join("<li>%s</li>" % html.escape(t) for t in self.notes)))


def layout():
    p = Page("раскладка на А3: куда ставить виды", (0, -8, 420, 300),
             ["все расстояния от внутренней рамки (слева 20 мм от края листа, с остальных сторон 5 мм). масштаб 1:1",
              "полки номеров позиций — на 78 мм выше низа видов, буквы А–А и Б–Б — на 90 мм выше",
              "синие размеры только чтобы чертить. на чистовике оставь лишь 80*, 60*, 70* и номера позиций"])
    pen = p.pen()
    K.poly(pen, [(0, 0), (420, 0), (420, 297), (0, 297)], 2)
    K.poly(pen, [(20, 5), (415, 5), (415, 292), (20, 292)], 1)
    K.poly(pen, [(230, 5), (415, 5), (415, 60), (230, 60)], 1)
    K.poly(pen, [(20, 292), (90, 292), (90, 278), (20, 278)], 1)
    p.text(322, 32, "штамп 185×55", BLACK)
    for f, x, y in ((A.front_view, A.FX, A.FY), (A.top_view, A.TX, A.TY), (A.left_view, A.LX, A.LY),
                    (A.section_aa, A.AX, A.AYS), (A.section_bb, A.BX, A.BYS)):
        f(p.pen(x, y))
    p.text(A.AX + 25, A.AYS + 93, "А–А", BLACK, 30)
    p.text(A.BX + 7, A.BYS + 93, "Б–Б", BLACK, 30)
    F = 20
    p.h(F, A.FX, 152, A.FY, A.FY)
    p.h(F, A.LX, 163, A.FY, A.FY)
    p.h(F, A.AX, 174, A.FY, A.FY)
    p.h(F, A.BX, 141, A.FY, A.BYS + 60)
    p.v(5, A.FY, 32, A.FX, A.FX)
    p.v(5, A.TY, 45, A.TX, A.TX)
    p.h(230, 415, 66, 60)
    return p


def front_1():
    p = Page("вид спереди, шаг 1: корпус и пластина", (-34, -27, 92, 83),
             ["корпус 50×50, сверху на нём пластина 50×10. линия на высоте 6 — низ штриховки (паз снизу)",
              "под пластиной слева торчит втулка (2,8 и 9,2 от края, вниз на 6): левая её линия идёт только до верха зажима",
              "штриховка корпуса и пластины в разные стороны. Ø10 → Ø5 и Ø20 → Ø8 соединяются косыми линиями"])
    A.front_view(p.pen(color=GREY, hatch=False))
    d = p.pen()
    x4 = K.XK
    L1 = [(0, 6), (50, 6), (50, 16), (x4, 16), (37, 10), (0, 10)]
    M = [(5, 30), (37, 30), (x4, 24), (50, 24), (50, 35), (K.XCB, 35), (K.XC5, 37.5), (10, 37.5), (10, 35), (5, 35)]
    U = [(10, 42.5), (K.XC5, 42.5), (K.XCB, 45), (50, 45), (50, 50), (10, 50)]
    P = [(0, 50), (50, 50), (50, 60), (0, 60)]
    fake_hatch(d, [L1, M, U]); fake_hatch(d, [P], 135)
    for q in (L1, M, U, P, [(0, 0), (50, 0), (50, 6), (0, 6)]):
        K.poly(d, q)
    K.slot_front(d)
    axis(None, d, -3, 20, 54, 20); axis(None, d, 7, 40, 54, 40)
    for a in ((2.8, 50, 2.8, 46), (9.2, 50, 9.2, 44), (8, 44, 9.2, 44)):      # большая втулка за плоскостью разреза
        d.ksLineSeg(*a)
    p.h(0, 2.8, 72, 50, 60, side=-1); p.h(0, 9.2, 79, 50, 60); p.v(44, 50, -11, 9.2, 0)
    p.h(0, 5, -5, 30, 30, side=-1)
    p.h(x4, 50, -5, 16, 0)
    p.h(0, 37, -12, 10, 10)
    p.h(0, 50, -20, 0)
    p.h(0, 10, 65, 60, 50)
    p.h(K.XCB, 50, 65, 45, 60, side=-1)
    p.h(K.XC5, 50, 72, 42.5, 60)
    p.h(10, 13, 72, 41, 41)
    p.v(0, 6, 55, 50, side=-1)
    p.v(16, 24, 55, 50, s="Ø8")
    p.v(35, 45, 55, 50, s="Ø10")
    p.v(50, 60, 55, 50)
    p.v(0, 20, 62, 50, 54); p.v(0, 40, 69, 50, 54); p.v(0, 50, 76, 50); p.v(0, 60, 83, 50)
    p.v(0, 10, -11, 0); p.v(0, 30, -18, 0, 5); p.v(0, 35, -25, 0, 5)
    p.v(37.5, 42.5, -11, 10, s="Ø5"); p.v(39, 41, -18, 10, side=1)
    return p


def front_2():
    p = Page("вид спереди, шаг 2: зажим", (-46, -14, 72, 62),
             ["зажим торчит влево на 6 мм от корпуса. высоты даны от оси винта (она на 20 мм выше низа)",
              "штриховка в ту же сторону, что у пластины. линии корпуса, которые попали под зажим, не рисуются"], fs=22)
    A.front_view(p.pen(color=GREY, hatch=False))
    d = p.pen()
    up, lo = A.clamp_regions()
    fake_hatch(d, [up, lo], 135)
    K.poly(d, up); K.poly(d, lo)
    for a, b in ((24, 27), (13, 16)):
        d.ksLineSeg(22, a, 22, b, 1); d.ksLineSeg(37, a, 37, b, 1)
    axis(None, d, -33, 20, 53, 20)
    p.h(-6, 0, 3, 10, 10, s="6 до корпуса", side=-1)
    p.h(-6, 22, -4, 10, 13)
    p.h(-6, 37, -11, 10, 13)
    p.h(-6, -2, 50, 35, 46, side=-1)
    p.h(-6, 5, 55, 35, 38)
    p.h(-6, 8, 60, 35, 46)
    p.v(20, 35, -34, -33, -6); p.v(20, 46, -41, -33, -2); p.v(10, 20, -34, -6, -33)
    p.v(13, 27, 56, 37, s="Ø14"); p.v(10, 30, 62, 36, s="Ø20"); p.v(20, 38, 69, 53, 8, s="18")
    p.lead(36.5, 29.5, 42, 55, "фаска 1×45°")
    p.lead(-5.5, 15.5, -22, 2, "фаска 1×45°", "end")
    p.h(20.27, 22, 34, 24, 27, s="1,7")
    return p


def front_3():
    p = Page("вид спереди, шаг 3: винт", (-52, -16, 62, 50),
             ["винт не режется и не штрихуется, кроме уголка головки с выточкой: там обрыв волной от руки",
              "конец винта вровень с правым торцом корпуса, поэтому откладывай всё справа налево",
              "тонкие линии резьбы — на 0,8 мм внутрь от края, на длине 44"])
    A.front_view(p.pen(color=GREY, hatch=False))
    d = p.pen()
    vx = A.vx
    for s in (1, -1):
        K.poly(d, [(vx(l), 20 + s * r) for l, r in A.VINT_UP], 1, closed=False)
        d.ksLineSeg(vx(80), 20 + s * 11, vx(80), 20 + s * 12, 1)
        d.ksLineSeg(vx(0), 20 + s * 3.2, vx(44), 20 + s * 3.2, 2)
    for l, r in ((0, 3), (1, 4), (44, 4), (56, 7), (57, 8), (66, 12), (80, 11)):
        d.ksLineSeg(vx(l), 20 - r, vx(l), 20 + r, 1)
    wave = A.VD.wave_points()
    metal, yr = A.VD.cut_split(wave)
    for l in (67, 79):
        d.ksLineSeg(vx(l), 20 + A.VD.cut_y(wave, l), vx(l), 33, 1)
    head = [(vx(l), 20 + y) for l, y in metal + [(75, -11), (80, -11), (80, -12), (79, -13), (67, -13), (66, -12)]]
    fake_hatch(d, [head])
    K.poly(d, [(vx(l), 20 + y) for l, y in wave], 2, closed=False)
    K.poly(d, [(-30, 9), (-25, 9), (-25, 20 + yr)], 1, closed=False)
    A.knurl(d, vx(79), vx(67), 25, 33)
    axis(None, d, -34, 20, 54, 20)
    p.h(-30, -25, 3, 8, 9, side=-1)
    p.h(-30, -16, -4, 8, 8); p.h(-16, -6, -4, 8, 13); p.h(-6, 6, -4, 13, 16); p.h(6, 50, -4, 16, 0)
    p.h(-30, 50, -12, 8, 0)
    p.v(9, 31, -36, -30, s="Ø22"); p.v(7, 33, -43, -29, s="Ø26")
    p.v(12, 28, -10.5, -10.5, s="Ø16"); p.v(16, 24, 2, 2, s="Ø8"); p.v(16, 24, 30, 30, s="M8")
    p.lead(-29.5, 32.5, -27, 45, "фаски 1×45° (все)")
    p.lead(-22, 31, -8, 39, "рифление под 60°, 8 мм от края вниз")
    return p


def left():
    p = Page("вид слева", (-72, -26, 84, 84),
             ["всё симметрично относительно вертикальной оси. головка винта — три круга из одного центра",
              "справа от оси линии на высоте 10 нет до самого края корпуса (22 мм): там корпус вровень с основанием"])
    A.left_view(p.pen())
    p.h(-16, 16, -6, 6); p.h(-22, 22, -13, 0); p.h(-35, 35, -21, 0)
    p.v(0, 10, 41, 35); p.v(0, 20, 48, 35, 16); p.v(0, 35, 55, 35, 22); p.v(0, 50, 62, 35, 22); p.v(0, 60, 69, 35, 22)
    p.v(0, 6, -41, -35, -16, side=1); p.v(0, 39, -48, -35, -22); p.v(39, 41, -41, -22, side=1)
    p.v(0, 46, -55, -35, -10); p.v(44, 50, -29, -18.5, -22, side=1)
    p.h(11.5, 18.5, 65, 50, s="Ø7"); p.h(-10, 10, 65, 46); p.h(-15, 15, 73, 50)
    p.lead(9.2, 29.2, 25, 28, "Ø26, Ø24, Ø22")
    return p


def top_1():
    p = Page("вид сверху, шаг 1: корпус, пластина и центры отверстий", (-36, -56, 90, 42),
             ["от левого края и от горизонтальной оси. центры сверху и снизу зеркальные"])
    A.top_view(p.pen(color=GREY))
    d = p.pen()
    K.base_top(d); PD.outline_top(d)
    axis(None, d, -4, 0, 54, 0)
    for y in (15, -15):
        for x in (6, 19, 30, 41):
            O.put_centre(None, d, x, y, 3)
    for y in (6.5, -6.5):
        O.put_centre(None, d, 6, y, 3)
    for a, b in ((0, 6), (6, 19), (19, 30), (30, 41), (41, 50)):
        p.h(a, b, -41, -35 if a == 0 else -18, -35 if b == 50 else -18)
    p.h(0, 50, -49, -35)
    p.v(-6.5, 6.5, 56, 9); p.v(-15, 15, 63, 44); p.v(-22, 22, 70, 50); p.v(-35, 35, 78, 50)
    p.lead(1.5, 20.5, -16, 32, "R5", "end")
    return p


def top_2():
    p = Page("вид сверху, шаг 2: круги, зажим и винт", (-56, -30, 80, 34),
             ["головки М6 на деле Ø10, но рисуем 9,4: иначе зазор с Ø11 сольётся в одну линию",
              "шлиц — две линии под 45°, между ними 1,6 мм. перекрестия у всех кругов тонкие",
              "линия А–А идёт по нижнему ряду (15 от оси), Б–Б — по верхней мелкой втулке (6,5 от оси)"])
    A.top_view(p.pen())
    p.h(-30, -16, 17, 13, 12); p.h(-16, -6, 17, 12, 10); p.h(-6, 0, 17, 10, 10); p.h(-30, 0, 24, 13, 10)
    p.h(-6, -2, -14, -10, side=-1)
    p.v(-13, 13, -36, -29, s="Ø26"); p.v(-8, 8, -11, -11, s="Ø16"); p.v(-10, 10, -4, -4, s="20")
    p.lead(8.4, 17.6, 6, 30, "Ø7 и Ø4", "end"); p.lead(8.5, -6.5, 12, -6.5, "Ø5 и Ø2,5")
    p.lead(44.5, 19.2, 56, 26, "Ø11 и Ø9,4"); p.lead(32.2, 13.8, 56, 6, "Ø5 (штифт)")
    p.lead(41.6, -15.2, 56, -9, "шлиц 1,6")
    p.h(-45, 0, -26, -15, -22); p.h(50, 62, -26, -22, -15)
    return p


def aa_1():
    p = Page("разрез А–А, шаг 1: контур и оси", (-34, -16, 84, 78),
             ["корпус тут сплошной, внутри только отверстия под крепёж (они на следующей странице)",
              "штриховка корпуса и пластины в разные стороны, как на виде спереди"])
    A.section_aa(p.pen())
    p.h(0, 50, -8, 0)
    for a, b in ((0, 6), (6, 19), (19, 30), (30, 41), (41, 50)):
        p.h(a, b, 66, 62 if a else 60, 62 if b < 50 else 60)
    p.h(0, 10, 28, 35, 35); p.h(10, 13, 32, 39, 39, side=1)
    p.v(0, 6, 56, 50, side=1); p.v(50, 60, 56, 50); p.v(0, 50, 64, 50); p.v(0, 60, 72, 50)
    p.v(0, 35, -7, 0); p.v(0, 39, -14, 0, 10); p.v(39, 41, -21, 10, side=1); p.v(44, 60, -7, 3, 0)
    return p


def aa_2():
    p = Page("разрез А–А, шаг 2: втулка, винты М6 и штифт крупно", (-12, 33.5, 66, 67.5),
             ["винты и штифт не штрихуются, втулка штрихуется часто (через 1 мм)",
              "втулка на деле Ø7, рисуем 6,4; головка винта на деле Ø10, рисуем 9,4: так видно зазоры",
              "оба винта одинаковые. внизу у отверстий конус 1,5 мм"], fs=21)
    A.section_aa(p.pen())
    p.h(2.8, 9.2, 62.5, 60, s="6,4"); p.h(4, 8, 41.5, 44, s="Ø4"); p.v(44, 60, -3, 2.8, 0)
    p.h(13.5, 24.5, 62.5, 60, s="Ø11"); p.h(14.3, 23.7, 65.5, 57.9, s="9,4")
    p.h(40.2, 41.8, 62.5, 57.9, s="шлиц 1,6"); p.h(16, 22, 36.5, 45, s="Ø6"); p.h(38.8, 43.2, 36.5, 40, s="4,4")
    p.h(27.5, 32.5, 62.5, 59, s="Ø5")
    p.v(57.9, 60, 52.5, 45.7, 50, side=1); p.v(54, 60, 55.5, 45.7, 50); p.v(44, 54, 58.5, 44, 45.7)
    p.v(42, 44, 52.5, 44, side=1); p.v(40, 44, 62, 43.2, 44, side=-1)
    p.v(55.9, 57.9, 48, 41.8, side=1)
    p.v(59, 60, 26, 29, 27, side=1); p.v(41, 59, 26, 27.8, 29); p.v(40, 41, 34, 32.5, side=-1)
    return p


def bb():
    p = Page("разрез Б–Б крупно", (-14, 43.5, 34, 65),
             ["маленький кусок с обрывом: справа и снизу волнистая линия от руки",
              "внизу под мелкой втулкой видна большая втулка (6,4), она уходит в обрыв"])
    A.section_bb(p.pen())
    p.h(0, 6, 61.6, 60, 60); p.h(3.5, 8.5, 63.4, 60, s="Ø5"); p.h(4.75, 7.25, 50.2, 51, s="Ø2,5", side=-1)
    p.v(50, 60, -2, 0); p.v(51, 60, 20, 8.5, s="9"); p.v(47, 50, 20, 16, 10, side=-1)
    p.h(2.8, 9.2, 45.6, 47, s="6,4"); p.h(0, 10, 44.2, 50, 47); p.h(10, 16, 44.2, 47, s="6")
    return p


CSS = """@page{size:1600px 1131px;margin:0}body{margin:0;font-family:Arial;color:#111}
section{width:1600px;height:1131px;box-sizing:border-box;padding:26px 60px;page-break-after:always;overflow:hidden}
h1{font-size:30px;margin:0 0 6px}ul{margin:4px 0 0;padding-left:24px;font-size:21px;line-height:1.35}svg{display:block}"""

if __name__ == "__main__":
    pages = [f() for f in (layout, front_1, front_2, front_3, left, top_1, top_2, aa_1, aa_2, bb)]
    out = os.path.join(sys.argv[1] if len(sys.argv) > 1 else ".", "shpargalka.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html><meta charset='utf-8'><style>%s</style>%s" % (
            CSS, "".join(p.html(i, len(pages)) for i, p in enumerate(pages, 1))))
    print(out)
