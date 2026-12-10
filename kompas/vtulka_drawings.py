# -*- coding: utf-8 -*-
"""
Втулка подшипника АБВ.27 — чертежи в КОМПАС-3D v24 (по оригинальному чертежу).

создаёт рядом со скриптом:
  1) "АБВ.27 Втулка подшипника.cdw"               — А3, М 1:1: главный вид + разрез, все размеры,
                                                     допуски, шероховатость, базы, тех. требования, штамп
     допуски формы/расположения, базы, шероховатость, неуказанная шероховатость и ТТ ставятся
     инструментами КОМПАСа (oform7.py), а не линиями; если какой-то не встал — в консоли будет
     предупреждение, и он нарисован по-старому (его тогда лучше заменить руками)
  2) "АБВ.27 Втулка подшипника - аксонометрия.cdw" — изометрия из модели с осями x, y, z
     (нужна модель от vtulka.py)

нужны рядом: vtulka_geom.py, oform7.py и korpus_drawings.py (общие функции подключения/штампа).

запуск:
  python vtulka_drawings.py        — оба файла
  python vtulka_drawings.py main   — только чертёж
  python vtulka_drawings.py iso    — только аксонометрия

старые обозначения оригинала переведены в нынешние:
  ▽4 -> Rz40, ▽5 -> Rz20, ▽6 -> Ra2,5, ▽7 -> Ra1,25;
  19C5(-0,28) -> 19-0,28;  11C4(-0,12) -> 11-0,12;  17A3a(+0,07) -> 17+0,07;
  Ø78C(-0,02) -> Ø78-0,02;  Ø72П(+0,02/-0,01) -> Ø72+0,02/-0,01.
"""

import math
import os
import sys
import traceback

import korpus_drawings as K
import oform7 as O
import vtulka_geom as G

NAME = "Втулка подшипника"
MARKING = "АБВ.27"
MATERIAL = "13Х3НВМ2Ф"
MASS = "0,155"
SCALE_TXT = "1:1"
DEVELOPER = K.DEVELOPER
CHECKER = "Фирсин А.О."   # преподаватель по дисциплине (не Савченко)
GROUP = K.GROUP

# компоновка листа А3 (мм листа)
MX, MY = 135.0, 190.0      # центр главного вида
SX, SY = 310.0, 205.0      # разрез: s = 0 (торец с донышком), r = 0 (ось); выше — под ним место для ТТ
H_TXT = 3.5                # текст размеров/выносок
H_NOTE = 5.0               # тех. требования
H_RGH = 2.5                # текст у знаков шероховатости

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))
ISO_X, ISO_Y = 105.0, 165.0
AXIS_Z, AXIS_X, AXIS_Y = 95.0, 85.0, 85.0

poly, warn, problems = K.poly, K.warn, K.problems
H, V = K.H, K.V

# технические требования: номера пунктов КОМПАС ставит сам (Оформление → Технические требования)
TT = [
    "Штамповка III группы по ТУ01.1048. КИМ не менее 0,4.",
    "HRCэ 36,5...44,5, кроме мест, указанных особо. Группа контроля 3-2Ц.",
    "Отклонение размеров необрабатываемых поверхностей по ОСТ1.41187-78 кл.5.",
    "Покрытие Хим. Фос. унив. гфж.",
    "Контроль магнитопорошковый.",
    "Допускается цементация поверхностей А и В.",
    "Остальные ТТ по 156.180.000 ТУ.",
    "Паспорт.",
    "*Проверить обработкой.",
]
SPEC_ROUGH = "Rz 20"       # неуказанная шероховатость (▽5 оригинала) + (√)


# ---------------------------------------------------------------------------
# мелкие построения (всё обычными отрезками/дугами/текстом — так надёжнее, чем API значков)
def rot(px, py, a_deg):
    a = math.radians(a_deg)
    return (px * math.cos(a) - py * math.sin(a), px * math.sin(a) + py * math.cos(a))


def text(d2, x, y, s, h=H_TXT, ang=0.0):
    d2.ksText(x, y, ang, h, 1, 0, s)


def tlen(s, h=H_TXT):
    return len(s) * h * 0.52


def arrow(d2, x, y, ang_deg, ln=3.5, w=1.0):
    """закрашенная стрелка, остриё в (x, y), смотрит в направлении ang_deg."""
    a = math.radians(ang_deg)
    bx, by = x - ln * math.cos(a), y - ln * math.sin(a)
    nx, ny = -math.sin(a) * w / 2, math.cos(a) * w / 2
    tri = [(x, y), (bx + nx, by + ny), (bx - nx, by - ny)]
    try:
        d2.ksHatch(0, 0, 0.2, 0, 0, 0)
        poly(d2, tri, 2)
        d2.ksEndObj()
    except Exception:
        pass
    poly(d2, tri, 2)


def leader(d2, px, py, kx, ky, lines, shelf=None, right=True, h=H_TXT, with_arrow=True):
    """выноска: стрелка в (px,py) -> излом (kx,ky) -> полка; строки текста над/под полкой."""
    d2.ksLineSeg(px, py, kx, ky, 2)
    if with_arrow:
        arrow(d2, px, py, math.degrees(math.atan2(py - ky, px - kx)))
    if shelf is None:
        shelf = max(tlen(s, h) for s in lines) + 2
    ex = kx + shelf if right else kx - shelf
    d2.ksLineSeg(kx, ky, ex, ky, 2)
    x0 = min(kx, ex) + 1
    if lines:
        text(d2, x0, ky + 0.8, lines[0], h)
    for i, s in enumerate(lines[1:], start=1):
        text(d2, x0, ky - 0.8 - h * i - 0.5 * (i - 1), s, h)


def rough(d2, x, y, s, ang=0.0, h=H_RGH):
    """знак шероховатости: остриё в (x,y) на поверхности/выносной, значение под полкой справа.
    ang — поворот знака (0: знак над линией; 90: слева от вертикальной линии)."""
    k = h / 2.5
    loc = [(0, 0), (-1.6 * k, 2.8 * k), (3.5 * k, 6.1 * k)]
    w = tlen(s, h) + 1.0
    pts = [rot(px, py, ang) for px, py in loc]
    p = [(x + a, y + b) for a, b in pts]
    d2.ksLineSeg(p[1][0], p[1][1], p[0][0], p[0][1], 2)
    d2.ksLineSeg(p[0][0], p[0][1], p[2][0], p[2][1], 2)
    e = rot(3.5 * k + w, 6.1 * k, ang)
    d2.ksLineSeg(p[2][0], p[2][1], x + e[0], y + e[1], 2)
    t = rot(3.5 * k + 0.5, 6.1 * k - h - 0.8, ang)
    text(d2, x + t[0], y + t[1], s, h, ang)


def rough_corner(d2, x, y, main, h=3.5):
    """общая шероховатость в правом верхнем углу: «√Rz20 (√)»."""
    k = h / 2.5
    d2.ksLineSeg(x - 1.6 * k, y + 2.8 * k, x, y, 2)
    d2.ksLineSeg(x, y, x + 3.5 * k, y + 6.1 * k, 2)
    text(d2, x + 3.5 * k + 0.5, y + 0.5, main, h * 1.4)
    bx = x + 3.5 * k + tlen(main, h * 1.4) + 3
    text(d2, bx, y + 0.5, "(", h * 1.4)
    sx = bx + 4.5
    d2.ksLineSeg(sx - 1.2, y + 4.0, sx, y + 1.5, 2)
    d2.ksLineSeg(sx, y + 1.5, sx + 2.6, y + 6.5, 2)
    text(d2, sx + 3.5, y + 0.5, ")", h * 1.4)


def box_rot(d2, x, y, w, hgt, ang):
    pts = [(0, 0), (w, 0), (w, hgt), (0, hgt)]
    pts = [rot(a, b, ang) for a, b in pts]
    poly(d2, [(x + a, y + b) for a, b in pts], 2)


def runout_sym(d2, x, y, s=5.0):
    """значок биения ↗ в клетке s x s с левым нижним углом (x, y)."""
    ax, ay = x + 1.2, y + 1.2
    bx, by = x + s - 1.2, y + s - 1.2
    d2.ksLineSeg(ax, ay, bx, by, 2)
    arrow(d2, bx, by, 45, ln=1.8, w=0.8)


def position_sym(d2, x, y, s=5.0):
    """значок позиционного допуска ⊕."""
    cx, cy = x + s / 2, y + s / 2
    d2.ksCircle(cx, cy, s * 0.3, 2)
    d2.ksLineSeg(cx - s * 0.42, cy, cx + s * 0.42, cy, 2)
    d2.ksLineSeg(cx, cy - s * 0.42, cx, cy + s * 0.42, 2)


def tol_frame(d2, x, y, sym, cells, hgt=6.0, h=H_TXT):
    """рамка допуска: [значок][значение][база...]; (x, y) — левый нижний угол. возвращает ширину."""
    xs = [x, x + hgt]
    for s in cells:
        xs.append(xs[-1] + tlen(s, h) + 2.5)
    for a in xs:
        d2.ksLineSeg(a, y, a, y + hgt, 2)
    d2.ksLineSeg(xs[0], y, xs[-1], y, 2)
    d2.ksLineSeg(xs[0], y + hgt, xs[-1], y + hgt, 2)
    sym(d2, x + 0.5, y + 0.5, hgt - 1.0)
    for i, s in enumerate(cells):
        text(d2, xs[i + 1] + 1.2, y + (hgt - h) / 2, s, h)
    return xs[-1] - x


def datum(d2, x, y, letter, stem=7.0, h=H_TXT):
    """обозначение базы: зачернённый треугольник основанием на линии в (x, y), вверх — рамка с буквой."""
    tri = [(x - 2.0, y), (x + 2.0, y), (x, y + 3.5)]
    try:
        d2.ksHatch(0, 0, 0.2, 0, 0, 0)
        poly(d2, tri, 2)
        d2.ksEndObj()
    except Exception:
        pass
    poly(d2, tri, 2)
    d2.ksLineSeg(x, y + 3.5, x, y + stem, 2)
    b = 6.0
    poly(d2, [(x - b / 2, y + stem), (x + b / 2, y + stem), (x + b / 2, y + stem + b), (x - b / 2, y + stem + b)], 2)
    text(d2, x - 1.3, y + stem + 1.2, letter, h)


def diam_line(d2, r, ang_deg, label, text_r0, boxed=False, outside=False, extra=0.0):
    """размер диаметра по оси: линия через центр, стрелки на окружности, текст вдоль линии
    (если линия смотрит влево — текст переворачиваем, чтобы читался слева направо)."""
    a = math.radians(ang_deg)
    ux, uy = math.cos(a), math.sin(a)
    ln = tlen(label)
    far = text_r0 + ln + 2 + extra if outside else r
    d2.ksLineSeg(-r * ux, -r * uy, far * ux, far * uy, 2)
    arrow(d2, r * ux, r * uy, ang_deg)
    arrow(d2, -r * ux, -r * uy, ang_deg + 180)
    flip = 90.0 < (ang_deg % 360.0) < 270.0
    t_ang = ang_deg - 180.0 if flip else ang_deg
    dx, dy = math.cos(math.radians(t_ang)), math.sin(math.radians(t_ang))
    nx, ny = -dy, dx
    r_start = text_r0 + ln if flip else text_r0
    sx, sy = r_start * ux, r_start * uy
    text(d2, sx + 0.9 * nx, sy + 0.9 * ny, label, H_TXT, t_ang)
    if boxed:
        box_rot(d2, sx - 0.8 * dx + 0.2 * nx, sy - 0.8 * dy + 0.2 * ny, ln + 1.6, H_TXT + 1.4, t_ang)


def arc3(d2, c, r, p1, p2, ccw, style=1):
    pm = G.arc_mid(c, r, p1, p2, ccw)
    d2.ksArcBy3Points(p1[0], p1[1], pm[0], pm[1], p2[0], p2[1], style)


def arc_pts(cx, cy, r, a1, a2, n=6):
    return [(cx + r * math.cos(math.radians(a1 + (a2 - a1) * i / n)),
             cy + r * math.sin(math.radians(a1 + (a2 - a1) * i / n))) for i in range(n + 1)]


# ---------------------------------------------------------------------------
# обозначения: инструментом КОМПАСа (T — oform7.Tools текущего вида), запасной вариант — линиями
def tol_width(cells, hgt=6.0):
    return hgt + sum(tlen(s) + 2.5 for s in cells)


def put_rough(T, d2, x, y, value, ang=0.0):
    """value пишем как в КОМПАСе: «Ra 1,25» (в ручном варианте пробел убираем)."""
    def manual():
        rough(d2, x, y, value.replace(" ", ""), ang)
    if T is None:
        manual()
    else:
        T.rough(x, y, value, ang, manual_args=manual)


def put_tol(T, d2, sign, cells, x, y, target=None, branch_from=O.TP_BOTTOM_CENTER):
    """рамка допуска, левый нижний угол (x, y); target — куда стрелка (None — рамка без ответвления,
    например под полкой выноски). возвращает ширину рамки (примерно, для соседнего текста)."""
    w = tol_width(cells)

    def manual():
        sym = {O.SIGN_RUNOUT: runout_sym, O.SIGN_POSITION: position_sym}[sign]
        ww = tol_frame(d2, x, y, sym, cells)
        if target is not None:
            bx, by = {O.TP_BOTTOM_CENTER: (x + ww / 2, y), O.TP_LEFT_CENTER: (x, y + 3.0),
                      O.TP_UP_CENTER: (x + ww / 2, y + 6.0)}[branch_from]
            d2.ksLineSeg(bx, by, target[0], target[1], 2)
            arrow(d2, target[0], target[1], math.degrees(math.atan2(target[1] - by, target[0] - bx)))
    if T is None:
        manual()
    else:
        T.tolerance(sign, cells, x, y, target, branch_from, manual_args=manual)
    return w


def put_base(T, d2, letter, x0, y0, bx, by):
    """база: треугольник на линии в (x0, y0), рамка с буквой в (bx, by) (над треугольником)."""
    def manual():
        datum(d2, x0, y0, letter, stem=by - y0 - 3.0)
    if T is None:
        manual()
    else:
        T.base(letter, x0, y0, bx, by, manual_args=manual)


# ---------------------------------------------------------------------------
def element_mid(e):
    if e[0] == "line":
        return ((e[1][0] + e[2][0]) / 2, (e[1][1] + e[2][1]) / 2)
    _, c, r, p1, p2, ccw = e
    return G.arc_mid(c, r, p1, p2, ccw)


def main_view(d2, T=None):
    """главный вид — со стороны открытого торца (центр вида = ось втулки)."""
    el = G.check()
    for e in el:
        if e[0] == "line":
            d2.ksLineSeg(e[1][0], e[1][1], e[2][0], e[2][1], 1)
        else:
            arc3(d2, e[1], e[2], e[3], e[4], e[5])
    # кольцо втулки: Ø65 (донышко), Ø72, фаска Ø74, Ø78
    for r in (G.R_LIP, G.R_BORE, G.R_BORE + G.CH, G.R_OUT):
        d2.ksCircle(0, 0, r, 1)
    # отверстия
    for hc, mc in G.holes():
        d2.ksCircle(hc[0], hc[1], G.D_HOLE / 2, 1)
        K.cross(d2, hc[0], hc[1], G.D_HOLE / 2, over=2.0, style=3)
        d2.ksCircle(mc[0], mc[1], G.D_M6_DRILL / 2, 1)
        K.thread_arc(d2, mc[0], mc[1], G.D_M6 / 2)
        K.cross(d2, mc[0], mc[1], G.D_M6 / 2, over=2.0, style=3)
    d2.ksCircle(0, 0, G.R_HOLES, 3)            # Ø96 — окружность центров
    d2.ksCircle(0, 0, G.R_TURN, 2)             # Ø112 — габарит концов ушков (тонкой, как на оригинале)
    d2.ksLineSeg(-95, 0, 62, 0, 3)
    d2.ksLineSeg(0, -62, 0, 62, 3)

    # ---- зоны клеймения (два раза по 5) ----
    for x1, x2, ya, yb in ((-36.0, -31.0, 12.0, 38.0), (36.0, 41.0, -1.0, 20.0)):
        d2.ksLineSeg(x1, ya, x1, yb, 2)
        d2.ksLineSeg(x2, ya, x2, yb, 2)
    leader(d2, 38.5, 14.0, 55.0, 27.0, ["Нзи Чзи"])
    leader(d2, 38.5, 4.0, 60.0, 9.0, ["Кзи"])
    tx0 = 60.0 + tlen("Кзи") + 2.5                               # треугольник клейма в конце полки
    poly(d2, [(tx0, 9.0), (tx0 + 7.0, 9.0), (tx0 + 3.5, 15.1)], 1)

    # ---- место испытания твердости (овал внизу) ----
    pc = (8.0, -41.5)
    tang = math.degrees(math.atan2(pc[1], pc[0])) + 90
    ux, uy = math.cos(math.radians(tang)), math.sin(math.radians(tang))
    hl, rr = 4.0, 1.6
    a1 = (pc[0] + hl * ux, pc[1] + hl * uy)
    a2 = (pc[0] - hl * ux, pc[1] - hl * uy)
    nx, ny = -uy * rr, ux * rr
    d2.ksLineSeg(a1[0] + nx, a1[1] + ny, a2[0] + nx, a2[1] + ny, 1)
    d2.ksLineSeg(a1[0] - nx, a1[1] - ny, a2[0] - nx, a2[1] - ny, 1)
    d2.ksArcBy3Points(a1[0] + nx, a1[1] + ny, a1[0] + rr * ux, a1[1] + rr * uy, a1[0] - nx, a1[1] - ny, 1)
    d2.ksArcBy3Points(a2[0] - nx, a2[1] - ny, a2[0] - rr * ux, a2[1] - rr * uy, a2[0] + nx, a2[1] + ny, 1)
    leader(d2, pc[0] - 3.5, pc[1] - 1.0, -55.0, -68.0, ["Место испытания", "твердости"], right=False)

    # ---- выноски с радиусами / резьбой ----
    (h0, m0), (h1, m1), (h2, m2) = G.holes()
    # Ø9, позиционный допуск 0,2, 3 отв.
    p = (h0[0] + 4.5 * math.cos(math.radians(135)), h0[1] + 4.5 * math.sin(math.radians(135)))
    d2.ksLineSeg(p[0], p[1], -22.0, 70.0, 2)
    arrow(d2, p[0], p[1], math.degrees(math.atan2(p[1] - 70.0, p[0] + 22.0)))
    d2.ksLineSeg(-22.0, 70.0, -66.0, 70.0, 2)
    text(d2, -64.0, 70.8, "Ø9")
    put_rough(T, d2, -52.0, 70.0, "Rz 40")
    w = put_tol(T, d2, O.SIGN_POSITION, ["0,2"], -66.0, 63.0)     # рамка под полкой, без стрелки
    text(d2, -66.0 + w + 2.0, 64.2, "3 отв.")
    # R15 4 места — правый переход верхнего ушка
    leader(d2, *element_mid(el[1]), 40.0, 76.0, ["R15", "4 места"])
    # R8 и R7 — нижнее правое ушко
    e_h2 = [e for e in el if e[0] == "arc" and e[2] == G.EAR_9 and e[1] == h2][0]
    e_m2 = [e for e in el if e[0] == "arc" and e[2] == G.EAR_M6 and e[1] == m2][0]
    leader(d2, *element_mid(e_h2), 66.0, -30.0, ["R8"])
    leader(d2, *element_mid(e_m2), 52.0, -52.0, ["R7"])
    # M6-5H6H 3 отв. — нижнее левое ушко
    a = math.radians(150)
    leader(d2, m1[0] + 3.0 * math.cos(a), m1[1] + 3.0 * math.sin(a), -66.0, -40.0,
           ["M6-5H6H", "3 отв."], right=False)
    # R38±5 (левый — центр на 11 выше оси, правый — на оси; оба касаются Ø90)
    cl, cr = G.notch_centers()
    for c, txt_left in ((cl, True), (cr, False)):
        if txt_left:
            pt = G.notch_touch(c)                       # левый — в точку касания с Ø90
        else:
            pt = (c[0] + G.NOTCH_R * math.cos(math.radians(200.0)),   # правый — не по оси симметрии,
                  c[1] + G.NOTCH_R * math.sin(math.radians(200.0)))   # чтобы не лечь на осевую
        d2.ksLineSeg(c[0], c[1], pt[0], pt[1], 2)
        arrow(d2, pt[0], pt[1], math.degrees(math.atan2(pt[1] - c[1], pt[0] - c[0])))
        d2.ksLineSeg(c[0] - 1.5, c[1], c[0] + 1.5, c[1], 2)
        d2.ksLineSeg(c[0], c[1] - 1.5, c[0], c[1] + 1.5, 2)
        ang = math.degrees(math.atan2(pt[1] - c[1], pt[0] - c[0]))
        if not txt_left:
            ang += 180
        base = c if txt_left else pt
        off = 3.0 if txt_left else 3.0
        u = (math.cos(math.radians(ang)), math.sin(math.radians(ang)))
        tx, ty = base[0] + off * u[0] - 0.9 * u[1], base[1] + off * u[1] + 0.9 * u[0]
        text(d2, tx, ty, "R38±5", H_TXT, ang)
        rx = tx + (tlen("R38±5") + 2.0) * u[0] - 0.9 * u[1]
        ry = ty + (tlen("R38±5") + 2.0) * u[1] + 0.9 * u[0]
        put_rough(T, d2, rx, ry, "Rz 40", ang)
    # диаметры: Ø112-0,5* (Rz40* — знак на продолжении размерной линии), Ø96 и Ø90 в рамке
    lab = "Ø112-0,5*"
    diam_line(d2, G.R_TURN, 38.0, lab, G.R_TURN + 2.0, outside=True, extra=tlen("Rz40*", H_RGH) + 6.0)
    pr = G.pol(G.R_TURN + 2.0 + tlen(lab) + 1.5, 38.0)
    put_rough(T, d2, pr[0], pr[1], "Rz 40*", 38.0)
    diam_line(d2, G.R_HOLES, 66.0, "Ø96", 15.0, boxed=True)
    diam_line(d2, G.R_BODY, 50.0, "Ø90", 15.0, boxed=True)

    # обычные размеры: 9 (от оси до M6), 11 (центр левого R38 над осью), зоны 5
    return [
        ("9", h0[0], h0[1], m0[0], m0[1], m0[0] / 2, 66.0, H, {}),
        ("11", cl[0], cl[1], -62.0, 0.0, -92.0, 5.0, V, {}),
        ("5", -36.0, 38.0, -31.0, 38.0, -33.5, 43.0, H, {}),
        ("5", 36.0, 20.0, 41.0, 20.0, 38.5, 24.0, H, {}),
    ]


# ---------------------------------------------------------------------------
def section_view(d2, T=None):
    """разрез по оси (вертикальная плоскость через центр): вверху — через ушко с Ø9, внизу — между ушками.
    координаты вида: s — вдоль оси (0 — торец с донышком), r — радиус (вверх)."""
    L, R0, RB, RL, BT = G.L, G.R_OUT, G.R_BORE, G.R_LIP, G.BOTTOM
    s0, s1 = G.FL_S0, G.FL_S1
    R_EAR, HOLE_LO, HOLE_HI = G.R_TURN, G.R_HOLES - G.D_HOLE / 2, G.R_HOLES + G.D_HOLE / 2   # ушко до Ø112

    def half(sg, top):
        """контур половины (sg = +1 верх, -1 низ)."""
        pts = [(0, sg * RL), (BT, sg * RL), (BT, sg * (RB - 1))]
        pts += [(x, sg * y) for x, y in arc_pts(BT + 1, RB - 1, 1, 180, 90, 4)[1:]]
        pts += [(L - G.CH, sg * RB), (L, sg * (RB + G.CH)), (L, sg * R0), (s1 + 1, sg * R0)]
        pts += [(x, sg * y) for x, y in arc_pts(s1 + 1, R0 + 1, 1, 270, 180, 4)[1:]]
        top_r = HOLE_LO if top else G.R_BODY
        pts += [(s1, sg * top_r), (s0, sg * top_r), (s0, sg * (R0 + 1))]
        pts += [(x, sg * y) for x, y in arc_pts(s0 - 1, R0 + 1, 1, 0, -90, 4)[1:]]
        pts += [(G.CH, sg * R0), (0, sg * (R0 - G.CH))]          # фаска 1x45 на Ø78 у торца с донышком
        return pts

    up = half(1, True)
    lo = half(-1, False)
    lug = [(s0, HOLE_HI), (s1, HOLE_HI), (s1, R_EAR), (s0, R_EAR)]
    K.hatch(d2, [up, lo, lug], angle=45, step=1.5)
    for pts in (up, lo, lug):
        poly(d2, pts, 1)
    # видимые за плоскостью разреза кромки (в т.ч. стенки отверстия Ø9 в ушке)
    d2.ksLineSeg(s0, HOLE_LO, s0, HOLE_HI, 1)
    d2.ksLineSeg(s1, HOLE_LO, s1, HOLE_HI, 1)
    d2.ksLineSeg(0, -RL, 0, RL, 1)
    d2.ksLineSeg(BT, -(RB - 1), BT, RB - 1, 1)
    d2.ksLineSeg(L - G.CH, -RB, L - G.CH, RB, 1)
    d2.ksLineSeg(L, -(RB + G.CH), L, RB + G.CH, 1)
    # оси
    d2.ksLineSeg(-3, 0, L + 3, 0, 3)
    d2.ksLineSeg(s0 - 3, G.R_HOLES, s1 + 3, G.R_HOLES, 3)
    # граница цементации (штрихпунктир внутри)
    cz = 0.7
    d2.ksLineSeg(BT + cz, -(RB - cz), BT + cz, RB - cz, 3)
    d2.ksLineSeg(BT + cz, RB - cz, 17.0, RB - cz, 3)
    d2.ksLineSeg(BT + cz, -(RB - cz), 17.0, -(RB - cz), 3)
    d2.ksLineSeg(17.0, -(RB - cz), 17.0, RB - cz, 3)

    # ---- база Б (ось Ø78: знак на размерной линии Ø78), биения, шероховатость ----
    put_base(T, d2, "Б", -28.0, R0, -28.0, R0 + 10.0)
    w = tol_width(["0,02"])
    put_tol(T, d2, O.SIGN_RUNOUT, ["0,02"], -23.0 - w / 2, 55.0, (-23.0, R0), O.TP_BOTTOM_CENTER)
    put_rough(T, d2, -20.0, R0, "Ra 1,25")                       # Ø78
    put_tol(T, d2, O.SIGN_RUNOUT, ["0,03", "Б"], 30.0, 24.0, (34.0, RB), O.TP_UP_CENTER)
    put_rough(T, d2, 44.0, RB, "Ra 1,25")                        # Ø72
    put_tol(T, d2, O.SIGN_RUNOUT, ["0,02"], 30.0, -12.0, (BT, -9.0), O.TP_LEFT_CENTER)
    put_rough(T, d2, s0, 58.0, "Ra 2,5", 90)                     # торец фланца
    put_rough(T, d2, BT, -22.0, "Ra 2,5", -90)                   # дно (внутренний торец)

    # ---- выноски ----
    leader(d2, 0.5, R0 - 0.5, -2.0, 48.0, ["1×45°"], right=False)      # фаска на Ø78
    leader(d2, L - 0.5, -(RB + 0.5), 22.0, -46.0, ["1×45°"])
    leader(d2, BT + 0.3, RB - 0.3, 5.0, 27.0, ["R1-0,3"])
    leader(d2, s1 + 0.3, -(R0 + 0.3), 14.0, -54.0, ["R1"])
    leader(d2, s0 - 0.3, -(R0 + 0.3), -2.0, -52.0, ["R1-0,3"], right=False)
    leader(d2, s1, 50.0, 24.0, 58.0, ["А"])
    leader(d2, 1.0, RL, 8.0, 18.0, ["В"])
    leader(d2, 0.6, -(R0 - 0.6), -10.0, -56.0,
           ["Цементировать h0,4...0,7 после", "шлифовки h0,2 min, HRCэ ≥ 55"], right=False)

    return [
        ("3", s0, R_EAR, s1, R_EAR, (s0 + s1) / 2, 62.0, H, {}),
        ("11", s0, R_EAR, L, R0, 15.0, 68.0, H, {"dev": (None, "-0,12")}),
        ("19", 0, R0 - G.CH, L, R0, 9.5, 76.0, H, {"dev": (None, "-0,28")}),
        ("Ø65", 0, RL, 0, -RL, -8.0, 0.0, V, {"diam": True}),
        ("Ø78", G.CH, R0, G.CH, -R0, -28.0, 0.0, V, {"diam": True, "dev": (None, "-0,02")}),
        ("Ø78 справа", L, R0, L, -R0, 26.0, 0.0, V, {"diam": True}),
        ("Ø72", L - G.CH, RB, L - G.CH, -RB, 52.0, 0.0, V, {"diam": True, "dev": ("+0,02", "-0,01")}),
        ("17", BT, 10.0, L, 10.0, 10.0, 10.0, H, {"dev": ("+0,07", None)}),
        ("2max", 17.0, -15.0, L, -15.0, 18.0, -27.0, H, {"suffix": "max"}),
    ]


# ---------------------------------------------------------------------------
def put_dims(api7, c, view, dims):
    sc = api7.ISymbols2DContainer(view)
    HOR = K.const(c, ["ksLinDHorizontal"], 0)
    VER = K.const(c, ["ksLinDVertical"], 1)
    DIAM = K.const(c, ["ksDimSDiameter", "ksDimSDiametr", "ksDimDiameter"], 1)
    for name, x1, y1, x2, y2, x3, y3, orient, opt in dims:
        try:
            d = sc.LineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2, d.X3, d.Y3 = x1, y1, x2, y2, x3, y3
            d.Orientation = HOR if orient == H else VER
            t = api7.IDimensionText(d)
            if opt.get("diam"):
                t.Sign = DIAM
            if opt.get("suffix"):
                t.Suffix.Str = opt["suffix"]
            if opt.get("dev"):
                hi, lo = opt["dev"]
                try:
                    t.DeviationOn = True
                    if hi:
                        t.HighDeviation.Str = hi
                    if lo:
                        t.LowDeviation.Str = lo
                except Exception:
                    t.Suffix.Str = " " + "/".join(s for s in (hi, lo) if s)
                    warn("отклонения у размера {} записаны просто текстом (поправь вид руками)".format(name))
            d.Update()
        except Exception:
            warn("размер " + name)


def new_drawing_a3(app, api7, c):
    doc = app.Documents.AddWithDefaultSettings(K.const(c, ["ksDocumentDrawing"], 1), True)
    doc2d7 = api7.IKompasDocument2D(doc)
    try:
        sheet = doc.LayoutSheets.Item(0)
        sheet.Format.Format = K.const(c, ["ksFormatA3"], 3)
        sheet.Format.FormatMultiplicity = 1
        sheet.Format.VerticalOrientation = False
        sheet.Update()
    except Exception:
        warn("формат листа А3 горизонтальный (поставь руками)")
    return doc, doc2d7


def stamp_cols(scale_txt):
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: scale_txt,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


def sheet_texts(kompas, api7, doc, d2):
    """неуказанная шероховатость и тех. требования — инструментами «Оформление»."""
    if not O.spec_rough(api7, doc, SPEC_ROUGH, warn):
        d2.ksOpenView(0)
        rough_corner(d2, 362.0, 278.0, SPEC_ROUGH.replace(" ", ""))
    if not O.tech_demand(api7, doc, TT, warn):
        d2.ksOpenView(0)
        y = 110.0
        for i, s in enumerate(TT, start=1):
            text(d2, 30.0, y, "{}. {}".format(i, s), H_NOTE)
            y -= 8.0


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = new_drawing_a3(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    for number, (x, y, name, func) in enumerate((
            (MX, MY, "Главный вид", main_view),
            (SX, SY, "Разрез", section_view)), start=1):
        try:
            K.make_view(kompas, c, d2, x, y, name, number)
            view7 = doc2d7.ViewsAndLayersManager.Views.ActiveView
            try:
                T = O.Tools(kompas, api7, c, d2, view7, warn, None)
            except Exception:
                T = None
                warn("инструменты обозначений на виде «{}» не подключились ({}) — допуски/базы/"
                     "шероховатость нарисованы линиями".format(name, traceback.format_exc().splitlines()[-1]))
            dims = func(d2, T)
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        try:
            put_dims(api7, c, view7, dims)
        except Exception:
            warn("размеры на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
    try:
        sheet_texts(kompas, api7, doc, d2)
    except Exception:
        warn("тех. требования / общая шероховатость — " + traceback.format_exc().splitlines()[-1])
    K.fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))
    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение чертежа (закрой старый файл и запусти ещё раз, или сохрани руками)")


def make_iso(kompas, app, api7, c):
    print("2) аксонометрия...")
    if not os.path.exists(MODEL_PATH):
        warn("нет модели {} — сначала запусти vtulka.py".format(MODEL_PATH))
        return
    doc, doc2d7 = K.new_drawing(app, api7, c)
    try:
        v = doc2d7.ViewsAndLayersManager.Views.Add(K.const(c, ["vt_Arbitrary"]))
        av = api7.IAssociationView(v)
        av.SourceFileName = MODEL_PATH
        av.ProjectionName = "#Изометрия XYZ"
        try:
            av.HiddenLinesVisible = False
            av.TangentEdgesVisible = True
        except Exception:
            pass
        v.X, v.Y = ISO_X, ISO_Y
        v.Scale = 1.0
        v.Name = "Изометрия"
        v.Update()
    except Exception:
        warn("ассоциативный вид изометрии — " + traceback.format_exc().splitlines()[-1])
    try:
        d2 = kompas.ActiveDocument2D()
        d2.ksOpenView(0)
        for label, ang_d, length in (("z", 90.0, AXIS_Z), ("x", 210.0, AXIS_X), ("y", 330.0, AXIS_Y)):
            a = math.radians(ang_d)
            d2.ksLineSeg(ISO_X, ISO_Y, ISO_X + length * math.cos(a), ISO_Y + length * math.sin(a), 2)
            text(d2, ISO_X + (length + 4) * math.cos(a) - 1.5, ISO_Y + (length + 4) * math.sin(a) - 2.5, label, 5.0)
    except Exception:
        warn("оси x, y, z — " + traceback.format_exc().splitlines()[-1])
    K.fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))
    try:
        doc.SaveAs(ISO_PATH)
        print("  сохранено:", ISO_PATH)
    except Exception:
        warn("сохранение аксонометрии (сохрани руками)")


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = K.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    steps = {"iso": (make_iso,), "main": (make_drawing,)}.get(arg, (make_drawing, make_iso))
    for step in steps:
        try:
            step(kompas, app, api7, c)
        except Exception:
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
