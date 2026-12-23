# -*- coding: utf-8 -*-
"""
Кондуктор 04.061.000 — сборочный чертёж (А3, М 1:1) и спецификация в КОМПАС-3D.

создаёт рядом со скриптом:
  1) "04.061.000 СБ Кондуктор.cdw" — сборочный чертёж по рукописному листу:
     А-А (ступенчатый), вид сверху, Б-Б, В-В, вид Д (плита снизу), Г (проушина корпуса)
  2) "04.061.000 Кондуктор.spw"    — спецификация (ГОСТ 2.106, форма 1)

размеры деталей сняты с готовых чертежей 04.061.001 ... 04.061.005, положение в сборке — с рукописного листа.

запуск:
  python konduktor61.py        — оба документа
  python konduktor61.py sb     — только сборочный чертёж
  python konduktor61.py spec   — только спецификация
рядом нужен только oform61.py (инструменты оформления).

оси сборки: x — вправо, y — вверх по виду сверху, z — вверх по разрезу А-А; ноль — левый нижний угол корпуса.
"""

import math
import os
import sys
import traceback

import oform61 as O

# ================= то, что можно менять =================
MARK = "04.061.000"
NAME = "Кондуктор"
DEVELOPER = "Дуцев А.В."
CHECKER = "Иващенко В.И."
GROUP = "ИДЭУ гр.2210"
MASS = "0,81"                 # кг: все детали и крепёж по размерам, сталь 7,85 г/см3
SCALE_TXT = "1:1"
TT = ["Размеры для справок."]  # все размеры на листе справочные, поэтому без звёздочек (ГОСТ 2.307)
BUSH_L = 10.0                 # длина втулки поз. 9: на листе она заподлицо с плитой. если взять 12 — выйдет вниз на 2 мм
BUSHING = "Втулка 7051-5081/4* ГОСТ 26232-84"

# ================= размеры деталей (мм) =================
LX, RX = 8.0, 89.0            # оси болтов по x
LY, RY = 10.0, 40.0           # оси болтов по y
BASE_H = 16.0                 # корпус
OPR_X = (20.0, 55.0)          # оправка 35 x 24 x 8, заподлицо с левым и дальним краем
OPR_Y = (26.0, 50.0)
Z_PL, Z_TOP = 24.0, 34.0      # плита: низ и верх
Z_BOSS = 12.0                 # низ прилива плиты (входит в карман корпуса глубиной 4)
AXIS_Z = 8.0                  # ось пальца (штифт 6х20)
Z_TIP = AXIS_Z + 45.0         # конец болта
Z_THR = Z_TIP - 24.0          # начало резьбы М8
PINS = ((35.0, 33.0), (50.0, 43.0))      # штифты 4х18
SCREWS = ((50.0, 33.0), (35.0, 43.0))    # винты М6х12
BUSH = (32.0, 8.0)            # втулка 8/4
HOLE = (72.0, 40.0)           # второе отверстие диам. 8 (без втулки)
R8 = 6.647 / 2                # М8, внутренний диаметр
R_HEAD, H_HEAD, R_CB = 5.0, 3.9, 5.5     # головка винта и её гнездо в оправке

# ================= положение видов на листе А3 (мм) =================
AA_AT = (58.0, 178.0)         # А-А: x = 0, z = 0
TOP_AT = (58.0, 78.0)         # вид сверху: x = 0, y = 0 (ровно под А-А)
BB_AT = (338.0, 78.0)         # Б-Б: z = 0, y = 0 (в проекционной связи с видом сверху)
D_AT = (257.0, 190.0)         # Д: x = 0 (вид снизу, x идёт влево), y = 0
G_AT = (292.0, 208.0)         # Г: ось отверстий проушины, край проушины
VV_AT = (337.0, 190.0)        # В-В: x = 20, z = 0

HERE = os.path.dirname(os.path.abspath(__file__))
SB_PATH = os.path.join(HERE, "{} СБ {}.cdw".format(MARK, NAME))
SPEC_PATH = os.path.join(HERE, "{} {}.spw".format(MARK, NAME))

# стили линий КОМПАСа: 1 — основная, 2 — тонкая, 3 — осевая
MAIN, THIN = 1, 2
problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def last_error():
    return traceback.format_exc().splitlines()[-1]


# ---------------------------------------------------------------------------
# рисовалка вида: отрезки, дуги, штриховка + инструменты оформления
class Pen(object):
    def __init__(self, kompas, c, d2, T):
        self.kompas, self.c, self.d2, self.T = kompas, c, d2, T

    def seg(self, x1, y1, x2, y2, style=MAIN):
        if abs(x1 - x2) > 1e-6 or abs(y1 - y2) > 1e-6:
            self.d2.ksLineSeg(x1, y1, x2, y2, style)

    def line(self, pts, style=MAIN, closed=False):
        for a, b in zip(pts, pts[1:] + (pts[:1] if closed else [])):
            self.seg(a[0], a[1], b[0], b[1], style)

    def circle(self, x, y, r, style=MAIN):
        self.d2.ksCircle(x, y, r, style)

    def arc(self, x, y, r, a1, a2, style=MAIN):
        """дуга от a1 до a2 (градусы) против часовой."""
        self.d2.ksArcByAngle(x, y, r, a1, a2, 1, style)

    def ellipse(self, x, y, a, b, style=MAIN):
        try:
            p = self.kompas.GetParamStruct(self.c.ko_EllipseParam)
            p.Init()
            for names, value in ((("xc",), x), (("yc",), y), (("A", "a"), a), (("B", "b"), b), (("angle",), 0.0),
                                 (("style",), style)):
                if not any([O._put(p, n, value) for n in names]):    # полуоси в разных версиях зовут A, B или a, b
                    raise RuntimeError("нет свойства " + names[0])
            if self.d2.ksEllipse(p):
                return
        except Exception:
            pass
        n = 60
        self.line([(x + a * math.cos(2 * math.pi * i / n), y + b * math.sin(2 * math.pi * i / n))
                   for i in range(n)], style, closed=True)

    def hatch(self, regions, angle, step):
        """каждая область — отдельная штриховка по замкнутому контуру."""
        for pts in regions:
            try:
                self.d2.ksHatch(0, angle, step, 0, 0, 0)
                self.line(list(pts), MAIN, closed=True)
                self.d2.ksEndObj()
            except Exception:
                warn("штриховка ({})".format(last_error()))
                return

    def cut(self, regions, angle, step):
        """рассечённые куски детали: штриховка и контур."""
        self.hatch(regions, angle, step)
        for pts in regions:
            self.line(list(pts), MAIN, closed=True)

    def text(self, x, y, s, h=O.H_POS):
        self.d2.ksText(x, y, 0, h, 1, 0, s)

    def axis(self, x1, y1, x2, y2):
        O.put_axis(self.T, self.d2, x1, y1, x2, y2)

    def centre(self, x, y, semi):
        O.put_centre(self.T, self.d2, x, y, semi)

    def pos(self, px, py, sx, sy, num, right=True):
        O.put_position(self.T, self.d2, px, py, sx, sy, num, right)


def wave(p0, p1, amp=0.6, waves=3):
    """волнистая линия обрыва от p0 до p1; концы лежат точно в p0 и p1."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    n = math.hypot(dx, dy)
    k = max(12, int(n / 0.6))
    res = []
    for i in range(k + 1):
        t = i / float(k)
        s = amp * math.sin(2 * math.pi * waves * t)
        res.append((p0[0] + dx * t - dy / n * s, p0[1] + dy * t + dx / n * s))
    return res


def upto(pts, y_max):
    """кусок ломаной (y растёт) до высоты y_max включительно."""
    res = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        if b[1] >= y_max:
            t = (y_max - a[1]) / (b[1] - a[1]) if b[1] > a[1] else 0.0
            res.append((a[0] + (b[0] - a[0]) * t, y_max))
            return res
        res.append(b)
    return res


def between(pts, y_min, y_max):
    """кусок ломаной между высотами y_min и y_max."""
    top = upto(pts, y_max)
    back = upto([(x, -y) for x, y in reversed(top)], -y_min)
    return [(x, -y) for x, y in reversed(back)]


# ---------------------------------------------------------------------------
# линия разреза (ломаная) и стрелка взгляда — инструментами КОМПАСа, запасной вариант отрезками
def cut_line(pen, pts, letter, look):
    """линия разреза по точкам pts; look = (0, 1) — смотрим вверх по листу, (-1, 0) — влево.
    стрелки стоят с той стороны, откуда смотрим, и упираются в штрихи (ГОСТ 2.305)."""
    T, d2 = pen.T, pen.d2
    d = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    from_left = (-d[1]) * (-look[0]) + d[0] * (-look[1]) > 0         # стрелки слева по ходу ломаной?
    cl = None
    if T is not None:
        try:
            cl = T.sc.CutLines.Add()
            T._set_points(cl, [float(v) for p in pts for v in p])
            O._put(cl, "AutoSorted", False)          # иначе букву задать нельзя — так в справке SDK
            O._put(cl, "ArrowPos", from_left)
            O.fill_text(T.api7, T._itext(cl, "Text"), letter)
            if not cl.Update():
                raise RuntimeError("Update() = False")
            for nx, ny, p, q in (("X1", "Y1", pts[0], pts[1]), ("X2", "Y2", pts[-1], pts[-2])):
                try:                                 # буква в нуле или дальше 30 мм от своего конца — ставим сами
                    tx, ty = getattr(cl, nx), getattr(cl, ny)
                    if (tx == 0 and ty == 0) or math.hypot(tx - p[0], ty - p[1]) > 30.0:
                        bx, by = letter_place(p, q, look)
                        setattr(cl, nx, bx)
                        setattr(cl, ny, by)
                        cl.Update()
                except Exception:
                    pass
            if arrow_side(T, cl, pts, look) < 0:
                cl.ArrowPos = not bool(cl.ArrowPos)  # стрелки не с той стороны — переворачиваем
                cl.Update()
                if arrow_side(T, cl, pts, look) < 0:
                    warn("разрез {0}–{0}: проверь, куда смотрят стрелки".format(letter))
            r = T._view_rect(cl)
            if not all(r[0] - 3 <= x <= r[2] + 3 and r[1] - 3 <= y <= r[3] + 3 for x, y in pts):
                raise RuntimeError("линия встала не туда: габарит {:.1f},{:.1f}..{:.1f},{:.1f}".format(*r))
            return
        except Exception:
            warn("линия разреза {0}–{0} через инструмент не вышла ({1}) — нарисована отрезками".format(
                letter, last_error()))
            T._drop(cl)
    # отрезками: штрихи по концам и на перегибах, стрелки, буквы
    n = len(pts)
    for i in range(n - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        ln = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
        a = 8.0 if i == 0 else 3.0
        b = 8.0 if i == n - 2 else 3.0
        if a + b >= ln:
            pen.seg(x1, y1, x2, y2)
        else:
            pen.seg(x1, y1, x1 + ux * a, y1 + uy * a)
            pen.seg(x2 - ux * b, y2 - uy * b, x2, y2)
    for p, q in ((pts[0], pts[1]), (pts[-1], pts[-2])):
        ln = math.hypot(q[0] - p[0], q[1] - p[1])
        ax, ay = p[0] + (q[0] - p[0]) / ln * 2.5, p[1] + (q[1] - p[1]) / ln * 2.5
        line_arrow(pen, ax, ay, ax - look[0] * 10.0, ay - look[1] * 10.0)
        bx, by = letter_place(p, q, look)
        pen.text(bx, by, letter)


def letter_place(p, q, look):
    """левый нижний угол буквы у конца p (сосед по ломаной q): снаружи от стрелки."""
    if look[0] == 0:                                 # штрих горизонтальный, стрелка вертикальная
        out = -1.0 if q[0] > p[0] else 1.0
        return (p[0] - 6.0 if out < 0 else p[0] + 1.0), p[1] - 10.0
    out = 1.0 if q[1] < p[1] else -1.0               # штрих вертикальный: верхний конец — буква выше стрелки
    return p[0] + 3.0, (p[1] - 1.0 if out > 0 else p[1] - 6.5)


def arrow_side(T, cl, pts, look):
    """> 0 — обозначение торчит в ту сторону, откуда смотрим (так и надо)."""
    r = T._view_rect(cl)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if look[0] == 0:
        low, high = min(ys) - r[1], r[3] - max(ys)
        return (low - high) * look[1]
    left, right = min(xs) - r[0], r[2] - max(xs)
    return (left - right) * look[0]


def line_arrow(pen, x1, y1, x2, y2):
    """стрелка отрезками: остриё в (x1, y1), хвост в (x2, y2)."""
    pen.seg(x1, y1, x2, y2, THIN)
    a = math.atan2(y2 - y1, x2 - x1)
    for da in (0.2, -0.2):
        pen.seg(x1, y1, x1 + 4.0 * math.cos(a + da), y1 + 4.0 * math.sin(a + da), THIN)


def view_arrow(pen, tip, tail, text_at, letter):
    """стрелка направления взгляда с буквой (Обозначения → Стрелка взгляда)."""
    try:
        p = pen.kompas.GetParamStruct(pen.c.ko_ViewPointerParam)
        p.Init()
        p.x1, p.y1 = tip                             # остриё
        p.x2, p.y2 = tail
        p.xt, p.yt = text_at
        p.type = 0
        p.str = letter
        if pen.d2.ksViewPointer(p):
            return
        raise RuntimeError("ksViewPointer = 0")
    except Exception:
        warn("стрелка взгляда {} через инструмент не вышла ({}) — нарисована отрезками".format(letter, last_error()))
    line_arrow(pen, tip[0], tip[1], tail[0], tail[1])
    pen.text(text_at[0], text_at[1], letter)


# ---------------------------------------------------------------------------
# куски, которые повторяются
def handle_section(pen, xc):
    """рукоятка (поз. 5) в разрезе на болте с осью x = xc."""
    z = Z_TOP
    half = [(4.924, 0), (7.5, 0), (7.5, 4), (12.5, 4), (12.5, 15), (11.5, 16), (7.5, 16), (7.5, 8), (4, 8), (4, 0.924)]
    regs = [[(xc + s * r, z + h) for r, h in half] for s in (-1, 1)]
    pen.cut(regs, 45, 2.0)
    for s in (-1, 1):
        pen.seg(xc + s * 4, z + 16, xc + s * 7.5, z + 16)         # дальний край расточки


def bolt_front(pen, xc):
    """болт специальный (поз. 4) на А-А: смотрим вдоль пальца, болт не рассечён; палец — в разрезе."""
    z0 = AXIS_Z
    top = [(xc - 4, Z_TIP - 1.6), (xc - 2.4, Z_TIP), (xc + 2.4, Z_TIP), (xc + 4, Z_TIP - 1.6)]
    zs = z0 + math.sqrt(7.5 ** 2 - 4 ** 2)
    pen.line([(xc - 4, zs)] + top + [(xc + 4, zs)])
    pen.seg(xc - 4, Z_TIP - 1.6, xc + 4, Z_TIP - 1.6)
    pen.seg(xc - 4, Z_THR, xc + 4, Z_THR)
    for s in (-1, 1):
        pen.seg(xc + s * R8, Z_THR, xc + s * R8, Z_TIP - (R8 - 2.4), THIN)
    a = math.degrees(math.asin(5.0 / 7.5))                         # сфера диам. 15, снизу срезана на 5 мм от оси
    b = math.degrees(math.atan2(zs - z0, 4.0))
    pen.arc(xc, z0, 7.5, -a, b)
    pen.arc(xc, z0, 7.5, 180 - b, 180 + a)
    rf = math.sqrt(7.5 ** 2 - 5 ** 2)                              # плоский торец головки
    pen.seg(xc - rf, z0 - 5, xc + rf, z0 - 5)
    g = math.degrees(math.asin(5.0 / rf))
    pen.arc(xc, z0, rf, -g, 180 + g)
    pen.circle(xc, z0, 3.5)
    pin_section(pen, xc, z0, 3.0)
    pen.axis(xc, -3, xc, Z_TIP + 3)
    pen.axis(xc - 10.0, z0, xc + 10.0, z0)


def pin_section(pen, x, y, r):
    n = 36
    pen.hatch([[(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]],
              135, 1.0)
    pen.circle(x, y, r)


def knurl(pen, x1, x2, y1, y2, step=1.6):
    """сетчатое рифление: два семейства тонких линий под 60° в прямоугольнике."""
    for sg in (1, -1):
        dx, dy = math.cos(math.radians(60)), sg * math.sin(math.radians(60))
        w = (y2 - y1) / math.tan(math.radians(60))
        x0 = x1 - w
        while x0 < x2 + w:
            y0 = y1 if sg > 0 else y2
            t0, t1 = 0.0, (y2 - y1) / abs(dy)
            t0, t1 = max(t0, (x1 - x0) / dx), min(t1, (x2 - x0) / dx)
            if t1 - t0 > 0.3:
                pen.seg(x0 + t0 * dx, y0 + t0 * dy, x0 + t1 * dx, y0 + t1 * dy, THIN)
            x0 += step


# ---------------------------------------------------------------------------
# виды: каждая функция рисует вид в своих координатах и возвращает список размеров для oform61.put_dims
def view_aa(pen):
    """разрез А-А, ступенчатый: ось левого болта - ось втулки - между оправкой и приливом - ось правого болта."""
    bx, hx = BUSH[0], HOLE[0]
    # корпус (поз. 1)
    pen.cut([[(17, 0), (bx - 4, 0), (bx - 4, BASE_H), (17, BASE_H)],
             [(bx + 4, 0), (hx - 4, 0), (hx - 4, BASE_H), (bx + 4, BASE_H)],
             [(hx + 4, 0), (80, 0), (80, BASE_H), (hx + 4, BASE_H)]], 45, 3.0)
    for x in (bx, hx):
        pen.seg(x - 4, 0, x + 4, 0)
        pen.seg(x - 4, BASE_H, x + 4, BASE_H)
        pen.axis(x, -3, x, BASE_H + 3)
    # проушины за плоскостью разреза
    pen.line([(LX - 4, BASE_H), (0, BASE_H), (0, 0), (17, 0)])
    pen.seg(LX + 4, BASE_H, 17, BASE_H)
    pen.line([(RX + 4, BASE_H), (97, BASE_H), (97, 0), (80, 0)])
    pen.seg(80, BASE_H, RX - 4, BASE_H)
    # оправка (поз. 3) — за плоскостью разреза
    for x in OPR_X:
        pen.seg(x, BASE_H, x, Z_PL)
    # плита (поз. 2): пазы под болты с фаской 1х45 сверху
    pen.cut([[(12, Z_PL), (bx - 4, Z_PL), (bx - 4, Z_TOP), (13, Z_TOP), (12, Z_TOP - 1)],
             [(bx + 4, Z_PL), (hx - 4, Z_PL), (hx - 4, Z_TOP), (bx + 4, Z_TOP)],
             [(hx + 4, Z_PL), (85, Z_PL), (85, Z_TOP - 1), (84, Z_TOP), (hx + 4, Z_TOP)]], 135, 3.0)
    for z in (Z_PL, Z_TOP):
        pen.seg(hx - 4, z, hx + 4, z)
        pen.seg(0, z, LX - 4, z)
        pen.seg(RX + 4, z, 97, z)
    pen.seg(0, Z_PL, 0, Z_TOP)
    pen.seg(97, Z_PL, 97, Z_TOP)
    pen.axis(hx, Z_PL - 3, hx, Z_TOP + 3)
    # втулка (поз. 9)
    zb = Z_TOP - BUSH_L
    pen.cut([[(bx + s * 2, zb), (bx + s * 4, zb), (bx + s * 4, Z_TOP), (bx + s * 2, Z_TOP)] for s in (-1, 1)], 45, 1.0)
    pen.seg(bx - 2, zb, bx + 2, zb)
    pen.seg(bx - 2, Z_TOP, bx + 2, Z_TOP)
    pen.axis(bx, zb - 2, bx, Z_TOP + 3)
    # болты с рукоятками
    for xc in (LX, RX):
        handle_section(pen, xc)
        bolt_front(pen, xc)
    # позиции: 5, 9, 2, 4 — в строчку над видом, 1 — под ним (как на листе)
    zp = 68.0
    pen.pos(LX - 10, 46, LX - 15, zp, 5, right=False)
    pen.pos(bx + 3, 31, bx + 7, zp, 9)
    pen.pos(60, 29, 57, zp, 2)
    pen.pos(RX + 2, 45, RX + 10, zp, 4)
    pen.pos(62, 5, 66, -13, 1)
    view_arrow(pen, (RX, Z_TIP + 9), (RX, Z_TIP + 24), (RX + 2.5, Z_TIP + 18), "Г")
    pen.text(41, 83, "А–А")
    return [("53", 97, 0, RX + 2.4, Z_TIP, 110, 26, "V", {})]


def view_top(pen):
    """вид сверху. рукоятки закрывают проушины (наружу торчат только кончики углов на 0,3 мм — не рисуем)."""
    dx = math.sqrt(12.5 ** 2 - 10.0 ** 2)
    pen.line([(LX + dx, 0), (56, 0), (75, 19), (75, 30), (RX - dx, 30)])
    pen.line([(LX + dx, 20), (20, 20), (20, 50), (RX - dx, 50)])
    for x, y in ((LX, LY), (RX, RY)):
        for r in (12.5, 11.5, 7.5, 4.0):
            pen.circle(x, y, r)
        pen.arc(x, y, R8, 0, 270, THIN)
        pen.centre(x, y, 15.0)
    for x, y in SCREWS:                                            # резьба М6 насквозь
        pen.circle(x, y, 2.5)
        pen.arc(x, y, 3.0, 0, 270, THIN)
        pen.centre(x, y, 5.0)
    for x, y in PINS:
        pen.circle(x, y, 2.0)
        pen.centre(x, y, 4.0)
    pen.circle(BUSH[0], BUSH[1], 4.0)
    pen.circle(BUSH[0], BUSH[1], 2.0)
    pen.centre(BUSH[0], BUSH[1], 6.5)
    pen.circle(HOLE[0], HOLE[1], 4.0)
    pen.axis(HOLE[0], HOLE[1] - 6.5, HOLE[0], HOLE[1] + 6.5)
    pen.axis(HOLE[0] - 6.5, HOLE[1], HOLE[0] + 2.0, HOLE[1])      # дальше — осевая рукоятки
    # А-А: втулка на 2 мм ниже оси болта, потом между приливом плиты и оправкой, потом ось правого болта
    cut_line(pen, [(-20, LY), (24, LY), (24, BUSH[1]), (45, BUSH[1]), (45, 25), (59, 25), (59, RY), (124, RY)],
             "А", (0, 1))
    cut_line(pen, [(RX, 73), (RX, 6)], "Б", (-1, 0))
    cut_line(pen, [(-16, 33), (114, 33)], "В", (0, 1))
    return [("81", LX, LY, RX, RY, 48, 61, "H", {}),
            ("106", LX - 12.5, LY, RX + 12.5, RY, 48, -14, "H", {})]


def view_bb(pen):
    """разрез Б-Б через ось правого болта, взгляд влево: по горизонтали -z, по вертикали y.
    верхние болт и рукоятка срезаны обрывом, как на листе."""
    def P(z, y):
        return (-z, y)

    def L(*pts, **kw):
        pen.line([P(*p) for p in pts], kw.get("style", MAIN))

    # корпус (поз. 1): две щеки проушины, между ними головка болта, насквозь — штифт
    zp0, zp1 = AXIS_Z - 3, AXIS_Z + 3
    pen.cut([[P(a, y1), P(b, y1), P(b, y2), P(a, y2)] for y1, y2 in ((30, 35), (45, 50))
             for a, b in ((0, zp0), (zp1, BASE_H))], 45, 2.0)
    L((zp0, 30), (zp1, 30))
    L((zp0, 50), (zp1, 50))
    L((0, 35), (0, 45))
    L((BASE_H, 35), (BASE_H, 36))
    L((BASE_H, 44), (BASE_H, 45))
    # корпус за плоскостью: торец, скос, карман под прилив
    L((0, 30), (0, 0), (Z_TOP, 0))
    L((Z_BOSS, 0), (Z_BOSS, 26))
    L((BASE_H, 24), (BASE_H, 30))
    L((0, 19), (Z_TOP, 19))                                        # ребро скоса 45°
    # оправка (поз. 3) видна в зазоре
    L((Z_BOSS, 26), (Z_PL, 26))
    L((BASE_H, 50), (Z_PL, 50))
    # плита (поз. 2) с приливом; справа — рассечённые щёки паза до линии обрыва
    brk = wave(P(Z_TOP, 26), P(28.5, 32), 0.25, 1) + wave(P(28.5, 32), P(26.5, 50), 0.5, 2)[1:]
    L((Z_BOSS, 24), (Z_PL, 24), (Z_PL, 30))
    L((Z_TOP, 0), (Z_TOP, 26))
    ys = math.sqrt(5.0 ** 2 - 1.0)                                 # полуширина паза R5 в секущей плоскости
    for y1, y2 in ((30, RY - ys), (RY + ys, 50)):
        w = between(brk, y1, y2)
        pen.hatch([[P(Z_PL, y1)] + w + [P(Z_PL, y2)]], 135, 2.0)
        pen.line([w[0], P(Z_PL, y1), P(Z_PL, y2), w[-1]])
    L((Z_PL, RY - ys), (Z_PL, 36))
    L((Z_PL, 44), (Z_PL, RY + ys))
    # болт (поз. 4): местный разрез у пальца, дальше — вид
    z = AXIS_Z
    neck = [(5.59, 5), (5.95, 4.57), (6.2, 4.22), (6.38, 4.06), (6.614, 4)]
    wz = [P(z + 9 + 0.4 * math.sin(math.pi * i / 4), RY - 4 + i * 0.5) for i in range(17)]
    lo = [P(z + a, RY - b) for a, b in neck]
    hi = [P(z + a, RY + b) for a, b in neck]
    pen.hatch([[P(z - 5, 35), P(z - 3.5, 35), P(z - 3.5, 45), P(z - 5, 45)],
               [P(z + 3.5, 35)] + lo + wz + hi[::-1] + [P(z + 3.5, 45)]], 135, 1.5)
    pen.line(wz, THIN)
    L((z - 5, 35), (z - 5, 45))
    L((z - 3.5, 35), (z - 3.5, 45))
    L((z + 3.5, 35), (z + 3.5, 45))
    for pts, y in ((lo, RY - 4), (hi, RY + 4)):
        pen.line(pts + [upto(brk, y)[-1]])
    # штифт (поз. 8)
    L((zp0 + 1, 30), (zp0, 31), (zp0, 49), (zp0 + 1, 50))
    L((zp1 - 1, 30), (zp1, 31), (zp1, 49), (zp1 - 1, 50))
    L((zp0, 31), (zp1, 31))
    L((zp0, 49), (zp1, 49))
    pen.line(brk, THIN)
    # отверстие М8 в скосе прилива (ось под 45°, поэтому эллипсы)
    c45 = math.sqrt(0.5)
    pen.ellipse(-18, 9.5, R8 + 1.6, (R8 + 1.6) * c45)
    pen.ellipse(-18, 9.5 + 1.6 * c45, R8, R8 * c45)
    pen.axis(-25, 9.5, -11, 9.5)
    pen.axis(-18, 4, -18, 15)
    # дальняя рукоятка (поз. 5) с концом болта
    y0 = LY
    L((Z_TOP, y0 - 7.5), (Z_TOP + 4, y0 - 7.5))
    L((Z_TOP, y0 + 7.5), (Z_TOP + 4, y0 + 7.5))
    L((38, y0 - 12.5), (49, y0 - 12.5), (50, y0 - 11.5), (50, y0 + 11.5), (49, y0 + 12.5), (38, y0 + 12.5),
      (38, y0 - 12.5))
    L((49, y0 - 12.5), (49, y0 + 12.5))
    knurl(pen, -49, -38, y0 - 12.5, y0 + 12.5)
    L((50, y0 - 4), (Z_TIP - 1.6, y0 - 4), (Z_TIP, y0 - 2.4), (Z_TIP, y0 + 2.4), (Z_TIP - 1.6, y0 + 4), (50, y0 + 4))
    L((Z_TIP - 1.6, y0 - 4), (Z_TIP - 1.6, y0 + 4))
    for s in (-1, 1):
        L((50, y0 + s * R8), (Z_TIP - (R8 - 2.4), y0 + s * R8), style=THIN)
    # осевые
    pen.axis(-Z_TIP - 3, y0, -Z_TOP + 3, y0)
    pen.axis(-29, RY, 3, RY)
    pen.axis(-AXIS_Z, 27.5, -AXIS_Z, 52.5)
    pen.pos(-AXIS_Z + 1, 46.5, 2, 63, 8)
    pen.text(-32, 63, "Б–Б")
    view_arrow(pen, (17, 13), (32, 13), (27, 14.5), "Д")
    return [("50", 0, 0, 0, 50, 11, 25, "V", {}),
            ("30", -Z_TIP - 3, LY, -29, RY, -65, 25, "V", {})]


def view_d(pen):
    """вид Д: плита с оправкой снизу (корпус не показан). по горизонтали -x."""
    def L(*pts, **kw):
        pen.line([(-x, y) for x, y in pts], kw.get("style", MAIN))

    xl, xr = 59.0, 15.0                                            # обрывы слева и справа (по x)
    wl = wave((-xl, xl - 56), (-xl, 50), 0.6, 4)
    wr = wave((-xr, 0), (-xr, 20), 0.5, 2)
    pen.line(wl, THIN)
    pen.line(wr, THIN)
    # плита
    L((xl, 50), (20, 50), (20, 20), (xr, 20))
    L((xr, 0), (56, 0), (xl, xl - 56))
    # прилив — до линии обрыва
    end = None
    for a, b in zip(wl, wl[1:]):                                   # где грань прилива x - y = 37,615 встречает обрыв
        fa, fb = -a[0] - a[1] - 37.615, -b[0] - b[1] - 37.615
        if fa * fb <= 0 and a[1] > 5:
            t = fa / (fa - fb) if fa != fb else 0.0
            end = (-(a[0] + (b[0] - a[0]) * t), a[1] + (b[1] - a[1]) * t)
    L((51, 0), (51, 13.385), end or (xl, xl - 37.615))
    # оправка (поз. 3). гнездо головки диам. 11 чуть выходит за её край, поэтому край прерывается
    x2, y1 = OPR_X[1], OPR_Y[0]
    sx, sy = SCREWS[0]
    h = math.sqrt(R_CB ** 2 - (x2 - sx) ** 2)
    L((20, y1), (x2, y1), (x2, sy - h))
    L((x2, sy + h), (x2, 50))
    a = math.degrees(math.asin(h / R_CB))
    pen.arc(-sx, sy, R_CB, 180 + a, 180 - a + 360)
    pen.circle(-SCREWS[1][0], SCREWS[1][1], R_CB)
    for x, y in SCREWS:                                            # головки винтов (поз. 6), шлиц под 45°
        pen.circle(-x, y, R_HEAD)
        t = math.sqrt(R_HEAD ** 2 - 0.8 ** 2)
        k = math.sqrt(0.5)
        for s in (-0.8, 0.8):
            pen.seg(-x + (-t - s) * k, y + (-t + s) * k, -x + (t - s) * k, y + (t + s) * k)
        pen.centre(-x, y, 7.5)
    for x, y in PINS:                                              # штифты (поз. 7), фаска 0,6
        pen.circle(-x, y, 2.0)
        pen.circle(-x, y, 1.4)
        pen.centre(-x, y, 4.0)
    pen.circle(-BUSH[0], BUSH[1], 4.0)                             # втулка (поз. 9)
    pen.circle(-BUSH[0], BUSH[1], 2.0)
    pen.centre(-BUSH[0], BUSH[1], 6.5)
    pen.text(-42, 74, "Д")
    pen.text(-58, 67, "(поз. 1 не показана)", O.H_DIM)
    return [("15", -50, 43, -35, 43, -42, 59, "H", {}),
            ("10", -35, 33, -35, 43, -8, 38, "V", {})]


def view_g(pen):
    """вид Г: проушина корпуса сверху с местными разрезами по отверстиям. ноль — ось отверстий, край проушины."""
    x0, x1, xw = -9.0, 8.0, -14.0                                  # дно паза, торец проушины, обрыв (от оси отверстий)
    for y1, y2 in ((0, 5), (15, 20)):
        w = [(-8 + 0.5 * math.sin(2 * math.pi * i / 10), y1 + (y2 - y1) * i / 10.0) for i in range(11)]
        pen.hatch([w + [(-3, y2), (-3, y1)], [(3, y1), (x1, y1), (x1, y2), (3, y2)]], 45, 2.0)
        pen.line(w, THIN)
        for x in (-3, 3):
            pen.seg(x, y1, x, y2)
        pen.axis(0, y1 - 2.5, 0, y2 + 2.5)
    wl = wave((xw, 0), (xw, 20), 0.6, 2)
    pen.line(wl, THIN)
    pen.line([(xw, 0), (x1, 0), (x1, 5), (x0, 5), (x0, 15), (x1, 15), (x1, 20), (xw, 20)])
    pen.text(-17, 42, "Г")
    pen.text(-11.5, 42, "Дет. поз. 1", O.H_DIM)
    return [("2 отв. 6", -3, 20, 3, 20, 0, 29, "H", {"diam": True, "prefix": "2 отв. ", "shelf": (-9.5, 29), "right": False})]


def view_vv(pen):
    """разрез В-В по нижнему ряду отверстий. ноль — левый край плиты (x = 20)."""
    X = OPR_X[0]
    e = 62.0 - X                                                   # обрыв справа
    px, sx = PINS[0][0] - X, SCREWS[0][0] - X
    xo = OPR_X[1] - X
    # корпус (поз. 1)
    wb = wave((e, 0), (e, BASE_H), 0.5, 1)
    pen.hatch([[(0, 0)] + wb + [(0, BASE_H)]], 45, 3.0)
    pen.line([(e, 0), (0, 0), (0, BASE_H), (e, BASE_H)])
    pen.line(wb, THIN)
    # оправка (поз. 3): справа от винта стенка гнезда не доходит до низа
    zh = BASE_H + H_HEAD
    pen.cut([[(0, BASE_H), (px - 2, BASE_H), (px - 2, Z_PL), (0, Z_PL)],
             [(px + 2, BASE_H), (sx - R_CB, BASE_H), (sx - R_CB, zh), (sx - 3.3, zh), (sx - 3.3, Z_PL), (px + 2, Z_PL)],
             [(sx + 3.3, zh), (xo, zh), (xo, Z_PL), (sx + 3.3, Z_PL)]], 45, 1.5)
    pen.seg(xo, BASE_H, xo, zh)
    pen.seg(sx - R_CB, BASE_H, xo, BASE_H)
    pen.seg(xo, Z_PL, e, Z_PL)
    # плита (поз. 2) с резьбой М6
    ze = zh + 12.0                                                 # конец винта
    zc = ze - 0.5
    wp = wave((e, Z_PL), (e, Z_TOP), 0.5, 1)
    regs = [[(0, Z_PL), (px - 2, Z_PL), (px - 2, Z_TOP), (0, Z_TOP)],
            [(px + 2, Z_PL), (sx - 3.5, Z_PL), (sx - 3, Z_PL + 0.5), (sx - 3, zc), (sx - 2.5, zc), (sx - 2.5, Z_TOP),
             (px + 2, Z_TOP)]]
    pen.cut(regs, 135, 3.0)
    pen.hatch([[(sx + 3.5, Z_PL)] + wp + [(sx + 2.5, Z_TOP), (sx + 2.5, zc), (sx + 3, zc), (sx + 3, Z_PL + 0.5)]], 135, 3.0)
    pen.line([(e, Z_PL), (sx + 3.5, Z_PL), (sx + 3, Z_PL + 0.5), (sx + 3, zc), (sx + 2.5, zc), (sx + 2.5, Z_TOP),
              (e, Z_TOP)])
    pen.line(wp, THIN)
    pen.seg(sx - 2.5, Z_TOP, sx + 2.5, Z_TOP)
    pen.seg(sx - 3.5, Z_PL, sx + 3.5, Z_PL)
    for s in (-1, 1):
        pen.seg(sx + s * 3, zc, sx + s * 3, Z_TOP, THIN)          # резьба в плите выше винта
        pen.seg(sx + s * 2.5, zh, sx + s * 2.5, zc, THIN)         # резьба винта
        pen.seg(sx + s * 3, zh, sx + s * 3, Z_PL + 0.5)
        pen.seg(sx + s * 3, zc, sx + s * 2.5, ze)                 # фаска конца
    pen.seg(sx - 3, zc, sx + 3, zc)
    pen.seg(sx - 2.5, ze, sx + 2.5, ze)
    # головка винта (поз. 6) со шлицем
    pen.line([(sx - R_HEAD, BASE_H), (sx - R_HEAD, zh), (sx + R_HEAD, zh)])
    pen.line([(sx - 0.8, BASE_H), (sx - 0.8, BASE_H + 1.9), (sx + 0.8, BASE_H + 1.9), (sx + 0.8, BASE_H)])
    # штифт (поз. 7)
    f = 0.6
    pen.line([(px - 2, BASE_H + f), (px - 2 + f, BASE_H), (px + 2 - f, BASE_H), (px + 2, BASE_H + f)])
    pen.line([(px - 2, Z_TOP - f), (px - 2 + f, Z_TOP), (px + 2 - f, Z_TOP), (px + 2, Z_TOP - f)])
    pen.seg(px - 2, BASE_H + f, px + 2, BASE_H + f)
    pen.seg(px - 2, Z_TOP - f, px + 2, Z_TOP - f)
    pen.seg(px - 2, Z_TOP, px + 2, Z_TOP)
    pen.seg(px - 2, BASE_H, px + 2, BASE_H)
    pen.axis(px, BASE_H - 2, px, Z_TOP + 3)
    pen.axis(sx, BASE_H - 2, sx, Z_TOP + 3)
    zs = Z_TOP + 15
    pen.pos(6, 20, -3, zs, 3, right=False)
    pen.pos(px - 1, 30, 11, zs, 7, right=False)
    pen.pos(sx + 1, 28, 36, zs, 6)
    pen.text(14, zs + 15, "В–В")
    return []


VIEWS = (("А-А", AA_AT, view_aa), ("Вид сверху", TOP_AT, view_top), ("Б-Б", BB_AT, view_bb),
         ("Д", D_AT, view_d), ("Г", G_AT, view_g), ("В-В", VV_AT, view_vv))


# ---------------------------------------------------------------------------
def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    c = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, app, api7, c


def const(c, name, default):
    return getattr(c, name) if hasattr(c, name) else default


def new_drawing(app, api7, c, a3=True):
    doc = app.Documents.AddWithDefaultSettings(const(c, "ksDocumentDrawing", 1), True)
    doc2d7 = api7.IKompasDocument2D(doc)
    try:
        sheet = doc.LayoutSheets.Item(0)
        sheet.Format.Format = const(c, "ksFormatA3", 3) if a3 else const(c, "ksFormatA4", 4)
        sheet.Format.FormatMultiplicity = 1
        sheet.Format.VerticalOrientation = not a3
        sheet.Update()
    except Exception:
        warn("формат листа (должен быть {})".format("А3 горизонтальный" if a3 else "А4 вертикальный"))
    return doc, doc2d7


def fill_stamp(doc, columns, second_line=None):
    """графы штампа; second_line — вторая строка наименования («Сборочный чертеж»)."""
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        for col, txt in columns.items():
            stamp.Text(col).Str = txt
        if second_line:
            t = stamp.Text(1)
            try:
                t.Add().Str = second_line
            except Exception:
                t.Str = columns[1] + " " + second_line
        stamp.Update()
    except Exception:
        warn("штамп ({}) — заполни графы руками".format(last_error()))


def save(doc, path):
    try:
        doc.SaveAs(path)
        print("  сохранено:", path)
    except Exception:
        warn("сохранение (закрой старый файл и запусти ещё раз, или сохрани руками)")


def make_drawing(kompas, app, api7, c):
    print("сборочный чертёж...")
    doc, doc2d7 = new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    for number, (name, at, func) in enumerate(VIEWS, start=1):
        try:
            vp = kompas.GetParamStruct(c.ko_ViewParam)
            vp.Init()
            vp.x, vp.y = at
            vp.scale_, vp.angle, vp.name = 1.0, 0, name
            d2.ksCreateSheetView(vp, number)
            view7 = doc2d7.ViewsAndLayersManager.Views.ActiveView
            try:
                T = O.Tools(kompas, api7, c, d2, view7, warn, None)
            except Exception:
                warn("инструменты оформления ({}) — вид «{}» нарисован линиями".format(last_error(), name))
                T = None
            dims = func(Pen(kompas, c, d2, T))
            if dims:
                O.put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims, warn)
        except Exception:
            warn("вид «{}» — {}".format(name, last_error()))
    fill_stamp(doc, {1: NAME, 2: MARK + " СБ", 5: MASS, 6: SCALE_TXT, 9: GROUP, 110: DEVELOPER, 111: CHECKER},
               "Сборочный чертеж")
    O.tech_demand(api7, doc, TT, warn, numbered=False)
    save(doc, SB_PATH)


# ---------------------------------------------------------------------------
# спецификация
DOCS, PARTS, STD = "Документация", "Детали", "Стандартные изделия"
SECTIONS = {DOCS: 5, PARTS: 20, STD: 25}         # номера разделов в стандартном стиле; ниже сверяются с самим стилем
# раздел, формат, позиция, обозначение, наименование, количество, примечание
ROWS = [
    (DOCS, "А4", "", MARK + " МСЕ", "Модель сборочной единицы", "", ""),
    (DOCS, "*)", "", MARK + " СБ", "Сборочный чертеж", "", "*) А3"),
    (PARTS, "*)", "1", "04.061.001", "Корпус", "1", "*) А4, А4"),
    (PARTS, "*)", "2", "04.061.002", "Плита кондукторная", "1", "*) А4, А4"),
    (PARTS, "*)", "3", "04.061.003", "Оправка", "1", "*) А4, А4"),
    (PARTS, "*)", "4", "04.061.004", "Болт специальный", "2", "*) А4, А4"),
    (PARTS, "*)", "5", "04.061.005", "Рукоятка", "2", "*) А4, А4"),
    (STD, "", "6", "", "Винт М6х12 ГОСТ 1491-80", "2", ""),
    (STD, "", "7", "", "Штифт 4х18 ГОСТ 3128-70", "2", ""),
    (STD, "", "8", "", "Штифт 6х20 ГОСТ 3128-70", "2", ""),
    (STD, "", "9", "", BUSHING, "1", ""),
]
SPEC_STAMP = {1: NAME, 2: MARK, 9: GROUP, 110: DEVELOPER, 111: CHECKER}
# типы колонок (ksSpecificationColumnTypeEnum)
C_FORMAT, C_POS, C_MARK, C_NAME, C_COUNT, C_NOTE = COLUMNS = (1, 3, 4, 5, 6, 7)
# графы бланка по ГОСТ 2.106, форма 1 (ширина, мм) — только для запасного варианта линиями
GRID = [("Формат", 6), ("Зона", 6), ("Поз.", 8), ("Обозначение", 70), ("Наименование", 63), ("Кол.", 10),
        ("Примечание", 22)]
HEAD_H, ROW_H = 15.0, 8.0


def cells(row):
    """что писать в колонки: [(тип колонки, текст), ...] — пустые пропускаем."""
    return [(t, s) for t, s in zip(COLUMNS, row[1:]) if s]


def section_numbers(descr):
    """номера разделов по их именам из стиля спецификации; если стиль не прочитался — стандартные."""
    res = dict(SECTIONS)
    try:
        secs = descr.SpecificationStyle.Sections
        for i in range(secs.Count):
            sec = secs.Item(i)
            if str(sec.Name).strip() in res:
                res[str(sec.Name).strip()] = int(sec.Number)
    except Exception:
        pass
    return res


def spc_object(api7, obj):
    """строка спецификации как ISpecificationObject: у него колонки и Update()."""
    try:
        return api7.ISpecificationObject(obj)
    except Exception:
        return obj


def fill_api7(api7, doc):
    descr = doc.SpecificationDescriptions.Active
    base = descr.BaseObjects
    nums = section_numbers(descr)
    done = []
    try:
        for row in ROWS:
            obj = base.Add(nums[row[0]], 0)
            if obj is None:
                raise RuntimeError("раздел «{}» ({}) не дал создать строку".format(row[0], nums[row[0]]))
            so = spc_object(api7, obj)
            done.append(so)
            for typ, text in cells(row):
                so.Columns.Column(typ, 1, 0).Text.Str = text
            if row[2]:
                try:
                    so.IncrementPosition = True          # следующая строка — следующая позиция
                except Exception:
                    pass
            if not so.Update():
                raise RuntimeError("Update() = False на строке «{}»".format(row[4]))
    except Exception:
        for so in done:                                  # не оставлять половину таблицы для способа 2
            try:
                so.Delete()
            except Exception:
                pass
        raise


def fill_api5(kompas):
    spc = kompas.SpcActiveDocument().GetSpecification()
    for row in ROWS:
        if not spc.ksSpcObjectCreate("", 0, SECTIONS[row[0]], 0, 0, 0):
            raise RuntimeError("ksSpcObjectCreate = 0 на строке «{}»".format(row[4]))
        for typ, text in cells(row):
            spc.ksSetSpcObjectColumnText(typ, 1, 0, text)
        if not spc.ksSpcObjectEnd():
            raise RuntimeError("ksSpcObjectEnd = 0 на строке «{}»".format(row[4]))


def check_spec(api7, doc):
    """прочитать строки обратно из документа и сверить с ROWS."""
    try:
        base = doc.SpecificationDescriptions.Active.BaseObjects
        got = {}
        for i in range(base.Count):
            so = spc_object(api7, base.Item(i))
            line = {}
            for typ in COLUMNS:
                try:
                    line[typ] = " ".join(str(so.Columns.Column(typ, 1, 0).Text.Str or "").split())   # перенос = пробел
                except Exception:
                    line[typ] = ""
            got[line[C_NAME]] = line
    except Exception:
        warn("прочитать строки обратно ({}) — глянь таблицу глазами".format(last_error()))
        return
    print("  в спецификации:")
    for line in got.values():
        print("    {:3} {:2} {:15} {:36} {:2} {}".format(*[line[t] for t in COLUMNS]))
    for row in ROWS:
        line = got.get(row[4])
        if line is None:
            warn("в таблице нет строки «{}»".format(row[4]))
            continue
        for typ, text in cells(row):
            if line[typ] != text:
                warn("строка «{}»: должно быть «{}», а стоит «{}»".format(row[4], text, line[typ]))


def split_name(s, width):
    """наименование в две строки, если не влезает в графу: перенос перед «ГОСТ»."""
    if O.text_w(s, 5.0) <= width or " ГОСТ" not in s:
        return [s]
    a, b = s.split(" ГОСТ", 1)
    return [a, "ГОСТ" + b]


def draw_table(d2, x0, top, bottom):
    """бланк ГОСТ 2.106 форма 1 отрезками: x0, top — левый верхний угол, bottom — до какой высоты тянуть строки."""
    xs = [x0]
    for _, w in GRID:
        xs.append(xs[-1] + w)
    y = top - HEAD_H
    d2.ksLineSeg(xs[0], y, xs[-1], y, MAIN)
    n = int((y - bottom) / ROW_H + 1e-6)
    for i in range(1, n + 1):
        d2.ksLineSeg(xs[0], y - i * ROW_H, xs[-1], y - i * ROW_H, THIN)
    for x in xs[1:-1]:
        d2.ksLineSeg(x, top, x, y - n * ROW_H, MAIN)
    for (title, w), x in zip(GRID, xs):
        if w < 9:                                         # узкие графы — заголовок вертикально
            d2.ksText(x + w / 2 + 1.2, top - HEAD_H + 1, 90, 3.5, 1, 0, title)
        else:
            d2.ksText(x + max(0.8, (w - len(title) * 2.3) / 2), top - HEAD_H / 2 - 1.7, 0, 3.5, 1, 0, title)

    def put(line, col, s, h=5.0):
        narrow = min(1.0, (GRID[col][1] - 1.6) / O.text_w(s, h))     # длинное сужаем, чтобы не вылезло за графу
        d2.ksText(xs[col] + 0.8, y - line * ROW_H + 1.6, 0, h, narrow, 0, s)

    line, section = 0, None
    for sec, fmt, pos, mark, name, count, note in ROWS:
        if sec != section:                                # пустая строка, заголовок раздела, пустая строка
            section = sec
            line += 2
            w = O.text_w(sec, 5.0)
            tx, ty = xs[4] + (GRID[4][1] - w) / 2, y - line * ROW_H
            d2.ksText(tx, ty + 1.6, 0, 5.0, 1, 0, sec)
            d2.ksLineSeg(tx, ty + 1.0, tx + w, ty + 1.0, THIN)
            line += 1
        line += 1
        for col, s, h in ((0, fmt, 3.5), (2, pos, 5.0), (3, mark, 5.0), (5, count, 5.0), (6, note, 3.5)):
            if s:
                put(line, col, s, h)
        for i, s in enumerate(split_name(name, GRID[4][1] - 1.6)):
            line += 1 if i else 0
            put(line, 4, s)


def make_spec(kompas, app, api7, c):
    print("спецификация...")
    doc = None
    try:
        doc = app.Documents.AddWithDefaultSettings(const(c, "ksDocumentSpecification", 3), True)
        if doc is None:
            raise RuntimeError("документ не создался")
        try:
            fill_api7(api7, doc)
        except Exception:
            print("  (через API7 не вышло: {} — пробую через API5)".format(last_error()))
            fill_api5(kompas)
    except Exception:
        warn("таблица инструментом КОМПАСа ({}) — рисую бланк линиями на А4".format(last_error()))
        if doc is not None:
            try:
                doc.Close(0)                              # пустую не сохраняем
            except Exception:
                pass
        doc, _ = new_drawing(app, api7, c, a3=False)
        draw_table(kompas.ActiveDocument2D(), 20.0, 292.0, 62.0)
        fill_stamp(doc, SPEC_STAMP)
        save(doc, SPEC_PATH[:-4] + " - спецификация.cdw")
        return
    check_spec(api7, doc)
    fill_stamp(doc, SPEC_STAMP)
    save(doc, SPEC_PATH)


# ---------------------------------------------------------------------------
def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    for step in {"sb": (make_drawing,), "spec": (make_spec,)}.get(arg, (make_drawing, make_spec)):
        try:
            step(kompas, app, api7, c)
        except Exception:
            problems.append("документ не доделан: " + last_error())
            print("\nошибка (скинь этот текст в чат):\n")
            traceback.print_exc()
    if problems:
        print("\nготово, но вот что надо доделать руками / скинуть мне:")
        for p in problems:
            print("  -", p)
    else:
        print("\nготово, всё построилось!")
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
