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

всё сверено с исходным чертежом преподавателя (диск, «Создание 3D модели типовой детали по рабочему
чертежу.pdf»): неуказанная шероховатость Rz40 (√); 19-0,14; 11-0,12; 3-0,06; 17+0,07; Ø72+0,02/-0,01;
Ø78 (база Б); размеры 5 — от расточки Ø72 до дна выемок R38; клеймо «Кзи» (треугольник) и знак
маркирования (окружность) — инструментами «Обозначения»; место испытания твердости — выноской с точкой;
R1-0,3 — радиальные размеры с нижним отклонением; фаски 1×45° — линейными размерами.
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
DEVELOPER = "Овчаренко Т.Д."      # Овчаренко Тимофей Денисович
CHECKER = "Фирсин А.О."   # преподаватель по дисциплине (не Савченко)
GROUP = K.GROUP

# компоновка листа А3 (мм листа)
MX, MY = 135.0, 190.0      # центр главного вида
SX, SY = 310.0, 200.0      # разрез: s = 0 (торец с донышком), r = 0 (ось); выше — под ним место для ТТ
H_TXT = 3.5                # текст размеров/выносок
H_NOTE = 5.0               # тех. требования
H_RGH = 2.5                # текст у знаков шероховатости
HK = 5.0                   # высота текста, которую КОМПАС ставит у размеров/обозначений по умолчанию
                           # (так на компе, где сдаётся чертёж) — под неё и разложены все надписи

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))
ISO_X, ISO_Y = 105.0, 165.0
AXIS_Z, AXIS_X, AXIS_Y = 95.0, 85.0, 85.0

poly, warn, problems = K.poly, K.warn, K.problems
H, V = K.H, K.V
P = "P"                    # размер, параллельный отрезку между точками (ksLinDParallel)
D96_ANG, D90_ANG = 255.0, 300.0      # направления размерных линий Ø96 и Ø90 (надписи снаружи)

# технические требования: номера пунктов КОМПАС ставит сам (Оформление → Технические требования)
TT = [
    "Штамповка III группы по ТУ01.1048. КИМ не менее 0,4.",
    "HRCэ 36,5...44,5, кроме мест, указанных особо. Группа контроля 3-2Ц.",
    "Отклонение размеров необрабатываемых поверхностей по ОСТ1.41187-78. кл.5.",
    "Покрытие Хим. Фос. унив. гфж.",
    "Контроль магнитопорошковый.",
    "Допускается цементация поверхностей А и В.",
    "Паспорт.",
    "*Проверить обработкой.",
]
SPEC_ROUGH = "Rz 40"       # неуказанная шероховатость «√Rz 40 (√)» — как в исходном чертеже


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


arrow_fn = arrow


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
    """общая шероховатость в правом верхнем углу: «√Rz40 (√)»."""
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
def tl5(s):
    """длина надписи шрифтом КОМПАСа 5 мм (с запасом)."""
    return len(s) * HK * 0.6


def tol_width(cells, hgt=10.0):
    return hgt + sum(tl5(s) + 4.0 for s in cells)


def put_rough(T, d2, x, y, value, ang=0.0, leader_to=None):
    """value пишем как в КОМПАСе: «Ra 1,25».
    leader_to — точка на поверхности: тогда знак стоит на полке, полка от (x, y) вправо."""
    def manual():
        v = value.replace(" ", "")
        if leader_to is not None:
            d2.ksLineSeg(leader_to[0], leader_to[1], x, y, 2)
            arrow(d2, leader_to[0], leader_to[1],
                  math.degrees(math.atan2(leader_to[1] - y, leader_to[0] - x)))
            d2.ksLineSeg(x, y, x + tlen(v, 4.0) + 8.0, y, 2)
            rough(d2, x + 3.0, y, v, h=4.0)
        else:
            rough(d2, x, y, v, ang, h=4.0)
    if T is None:
        manual()
    else:
        T.rough(x, y, value, ang, leader_to=leader_to, manual_args=manual)


def put_tol(T, d2, sign, cells, x, y, target=None, branch_from=O.TP_BOTTOM_CENTER, anchor="lb"):
    """рамка допуска, (x, y) — левый нижний угол (anchor="lt" — левый верхний); target — куда
    стрелка (None — рамка без ответвления, например под полкой выноски)."""
    w = tol_width(cells)
    y0 = y - 10.0 if anchor == "lt" else y

    def manual():
        sym = {O.SIGN_RUNOUT: runout_sym, O.SIGN_POSITION: position_sym}[sign]
        ww = tol_frame(d2, x, y0, sym, cells, hgt=10.0, h=HK)
        if target is not None:
            bx, by = {O.TP_BOTTOM_CENTER: (x + ww / 2, y0), O.TP_LEFT_CENTER: (x, y0 + 5.0),
                      O.TP_UP_CENTER: (x + ww / 2, y0 + 10.0)}[branch_from]
            d2.ksLineSeg(bx, by, target[0], target[1], 2)
            arrow(d2, target[0], target[1], math.degrees(math.atan2(target[1] - by, target[0] - bx)))
    if T is None:
        manual()
    else:
        T.tolerance(sign, cells, x, y, target, branch_from, manual_args=manual, anchor=anchor)
    return w


def put_base(T, d2, letter, x0, y0, bx, by):
    """база: треугольник на линии в (x0, y0), рамка с буквой в (bx, by)."""
    def manual():
        if by >= y0:
            datum(d2, x0, y0, letter, stem=by - y0 - 5.0, h=HK)
        else:
            datum(d2, x0, y0, letter, stem=7.0, h=HK)
    if T is None:
        manual()
    else:
        T.base(letter, x0, y0, bx, by, manual_args=manual)


def put_leader(T, d2, px, py, kx, ky, on, under=None, right=True, arrow=True):
    """линия-выноска инструментом: стрелка в (px, py), полка от (kx, ky); under — строка или список.
    arrow=O.LEADER_POINT — вместо стрелки точка (выноска к поверхности внутри контура)."""
    unders = [] if not under else ([under] if isinstance(under, str) else list(under))

    def manual():
        leader(d2, px, py, kx, ky, [on] + unders, right=right, h=HK, with_arrow=(arrow is True))
        if arrow == O.LEADER_POINT:
            d2.ksCircle(px, py, 0.5, 1)
    if T is None:
        manual()
    else:
        T.leader(px, py, kx, ky, on, unders or None, right, arrow=arrow, manual_args=manual)


SIGN_SIZE = 12.0           # знаки клеймения/маркирования, ГОСТ 2.314: 10…15 мм


def put_sign(T, d2, kind, pt, at, on_branch=None, arrow=O.LEADER_POINT):
    """знак клеймения (kind="brand", равносторонний треугольник) или маркирования ("mark", окружность):
    точка/стрелка в pt на детали, линия-выноска к знаку, который стоит в точке at (справа от неё);
    on_branch — текст над наклонной ножкой."""
    def manual():
        d2.ksLineSeg(pt[0], pt[1], at[0], at[1], 2)
        if arrow == O.LEADER_POINT:
            d2.ksCircle(pt[0], pt[1], 0.5, 1)
        else:
            arrow_fn(d2, pt[0], pt[1], math.degrees(math.atan2(pt[1] - at[1], pt[0] - at[0])))
        a = SIGN_SIZE
        if kind == "brand":
            poly(d2, [at, (at[0] + a, at[1]), (at[0] + a / 2, at[1] + a * math.sqrt(3) / 2), at], 1)
        else:
            d2.ksCircle(at[0] + a / 2, at[1], a / 2, 1)
        if on_branch:
            mx, my = (pt[0] + at[0]) / 2, (pt[1] + at[1]) / 2
            ang = math.degrees(math.atan2(at[1] - pt[1], at[0] - pt[0]))
            text(d2, mx - tl5(on_branch) / 2, my + 1.0, on_branch, HK, ang)
    if T is None:
        manual()
    else:
        T.sign_leader(kind, pt[0], pt[1], at[0], at[1], on_branch, True, arrow, manual_args=manual)


def put_radial(T, d2, c, r, ang, suffix=None, under=None, text_pos=None, knee=None, right=True,
               shelf=None, low=None):
    """радиальный размер инструментом; запасной вариант — выноска на дугу с полкой."""
    pt = (c[0] + r * math.cos(math.radians(ang)), c[1] + r * math.sin(math.radians(ang)))

    def manual():
        lab = "R{:g}{}{}".format(r, low or "", suffix or "")
        kx, ky = shelf or knee or (pt[0] + 10.0, pt[1] + 10.0)
        leader(d2, pt[0], pt[1], kx, ky, [lab] + ([under] if under else []), right=right, h=HK)
    if T is None:
        manual()
    else:
        T.radial(c[0], c[1], r, ang, suffix=suffix, under=under, text_pos=text_pos, manual_args=manual,
                 shelf=shelf, shelf_right=right, low=low)


def put_chamfer(T, d2, p1, p2, shelf, right=True):
    """фаска 45°: линейный размер катета с «×45°» на полке (вкладка «Размеры»)."""
    def manual():
        leader(d2, p2[0], p2[1], shelf[0], shelf[1], ["1×45°"], right=right, h=HK)
    if T is None:
        manual()
    else:
        T.chamfer(p1, p2, shelf, right, manual_args=manual)


def put_diam(T, d2, r, ang, low=None, suffix=None, rect=False, text_pos=None):
    """диаметральный размер окружности с центром в начале вида."""
    def manual():
        lab = "Ø{:g}{}{}".format(2 * r, low or "", suffix or "")
        diam_line(d2, r, ang, lab, r + 2.0 if text_pos == 1 else 15.0, boxed=rect, outside=(text_pos == 1))
    if T is None:
        manual()
    else:
        T.diametral(0.0, 0.0, r, ang, low=low, suffix=suffix, rect=rect, text_pos=text_pos, manual_args=manual)


def put_centre(T, d2, x, y, r, over=3.0):
    """обозначение центра (две оси) — инструментом; запасной вариант — крест линиями."""
    def manual():
        K.cross(d2, x, y, r, over=over, style=3)
    if T is None:
        manual()
    else:
        T.centre(x, y, r + over, manual_args=manual)


def put_axis(T, d2, x1, y1, x2, y2):
    def manual():
        d2.ksLineSeg(x1, y1, x2, y2, 3)
    if T is None:
        manual()
    else:
        T.axis(x1, y1, x2, y2, manual_args=manual)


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
    # отверстия; центры и оси — инструментами «Обозначение центра» / «Осевая линия»
    for hc, mc in G.holes():
        d2.ksCircle(hc[0], hc[1], G.D_HOLE / 2, 1)
        put_centre(T, d2, hc[0], hc[1], G.D_HOLE / 2, over=2.0)
        d2.ksCircle(mc[0], mc[1], G.D_M6_DRILL / 2, 1)
        K.thread_arc(d2, mc[0], mc[1], G.D_M6 / 2)
        put_centre(T, d2, mc[0], mc[1], G.D_M6 / 2, over=2.0)
    # Ø96 — окружность центров (штрихпунктир), с разрывом под надписью Ø90
    for g1, g2 in ((D90_ANG + 7.0, 360.0 + D90_ANG - 4.0),):
        p = [G.pol(G.R_HOLES, g1 + (g2 - g1) * k / 2.0) for k in range(3)]
        d2.ksArcBy3Points(p[0][0], p[0][1], p[1][0], p[1][1], p[2][0], p[2][1], 3)
    # Ø112 — габарит концов ушков, тонкой; с разрывами там, где через неё идут надписи Ø96 и Ø90
    gaps = sorted(((D90_ANG - 6.0, D90_ANG + 10.0), (D96_ANG - 7.0, D96_ANG + 10.0),
                   (-8.0 + 360.0, 22.0 + 360.0), (165.0, 178.0)))   # и под «Кзи» и надписями R38±5
    a0 = gaps[-1][1] - 360.0
    for g1, g2 in gaps:
        p = [G.pol(G.R_TURN, a0 + (g1 - a0) * k / 2.0) for k in range(3)]
        d2.ksArcBy3Points(p[0][0], p[0][1], p[1][0], p[1][1], p[2][0], p[2][1], 2)
        a0 = g2
    put_axis(T, d2, -62.0, 0.0, 88.0, 0.0)     # до центра правой выемки R38
    put_axis(T, d2, 0.0, -62.0, 0.0, 62.0)

    (h0, m0), (h1, m1), (h2, m2) = G.holes()
    cl, cr = G.notch_centers()

    def on_circle(c, r, a_deg):
        return (c[0] + r * math.cos(math.radians(a_deg)), c[1] + r * math.sin(math.radians(a_deg)))

    def ang_to(c, p):
        return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))

    def arc_of(c, r):
        return [e for e in el if e[0] == "arc" and e[2] == r and e[1] == c][0]

    # ---- клеймо и маркировка (ГОСТ 2.314), как в исходном чертеже ----
    # «Кзи» — знак клеймения (треугольник): точка на торце фланца между Ø78 и дном правой выемки
    kzi = (40.0, 8.0)
    put_sign(T, d2, "brand", kzi, (70.0, 17.0), "Кзи")
    # знак маркирования (окружность) — выноска со стрелкой на поверхность правой выемки R38
    # (знак держим левее x = 95 вида = 230 листа: правее — зона ТТ над штампом, иначе КОМПАС рвёт ТТ на столбцы)
    put_sign(T, d2, "mark", on_circle(cr, G.NOTCH_R, 200.0), (78.0, -32.0), arrow=O.ARROW)

    # ---- место испытания твердости: точка на торце фланца (выноска с точкой, без лишних контуров) ----
    put_leader(T, d2, -32.0, -27.5, -40.0, -82.0, "Место испытания", "твердости", right=False,
               arrow=O.LEADER_POINT)

    # ---- отверстия, радиусы, диаметры — всё инструментами «Размеры» / «Обозначения» ----
    # 3 отв. Ø9: выноска на верхнее отверстие, рамка позиционного допуска — сразу под полкой
    p9 = on_circle(h0, G.D_HOLE / 2, 115.0)
    k9 = (-16.0, 84.0)
    put_leader(T, d2, p9[0], p9[1], k9[0], k9[1], "3 отв. Ø9", right=False)
    put_tol(T, d2, O.SIGN_POSITION, ["0,2"], k9[0] - tl5("3 отв. Ø9") - 2.0, k9[1], anchor="lt")

    # R7 — верхнее ушко (вокруг M6), R15 4 места — правый переход верхнего ушка
    put_radial(T, d2, m0, G.EAR_M6, ang_to(m0, element_mid(arc_of(m0, G.EAR_M6))), shelf=(24.0, 80.0))
    put_radial(T, d2, el[1][1], G.FIL, ang_to(el[1][1], element_mid(el[1])), under="4 места",
               shelf=(52.0, 66.0))
    # M6-5H6H 3 отв. — нижнее правое ушко, R8 — там же (надпись за дугой, снаружи детали)
    p6 = on_circle(m2, G.D_M6 / 2, -45.0)
    put_leader(T, d2, p6[0], p6[1], 58.0, -64.0, "M6-5H6H", "3 отв.")
    put_radial(T, d2, h2, G.EAR_9, ang_to(h2, element_mid(arc_of(h2, G.EAR_9))), text_pos=1)

    # R38±5 — от центров (центры отмечены); шероховатость левой выемки — на выноске
    put_centre(T, d2, cl[0], cl[1], 2.0, over=0.0)
    put_centre(T, d2, cr[0], cr[1], 2.0, over=0.0)
    put_radial(T, d2, cl, G.NOTCH_R, -20.0, suffix="±5")
    put_radial(T, d2, cr, G.NOTCH_R, 172.0, suffix="±5")
    put_rough(T, d2, -104.0, -24.0, "Rz 40", leader_to=on_circle(cl, G.NOTCH_R, -32.0))

    # диаметры: Ø112-0,5* (надпись снаружи), Ø96 и Ø90 — надписи снаружи, чтобы не лезли друг на
    # друга в центре; Rz40* для Ø112 — на выноске к дуге Ø112 у нижнего левого ушка
    put_diam(T, d2, G.R_TURN, 35.0, low="-0,5", suffix="*", text_pos=1)
    put_rough(T, d2, -104.0, -50.0, "Rz 40*", leader_to=G.pol(G.R_TURN, 205.0))
    put_diam(T, d2, G.R_HOLES, D96_ANG, text_pos=1)
    put_diam(T, d2, G.R_BODY, D90_ANG, text_pos=1)

    # обычные размеры: 9 (от оси до M6), 11 (центр левого R38 над осью),
    # 5 и 5 — от расточки Ø72 до дна выемок R38 (по линии центров), как в исходном чертеже
    wl0, wl1 = G.notch_bottom(cl, G.R_BORE), G.notch_bottom(cl)
    u = (cl[0] / G.norm(cl), cl[1] / G.norm(cl))
    n = (-u[1], u[0])
    if n[1] < 0:                                                             # нормаль — вверх
        n = (u[1], -u[0])
    off = 48.0
    p3 = ((wl0[0] + wl1[0]) / 2 + off * n[0], (wl0[1] + wl1[1]) / 2 + off * n[1])
    return [
        ("9", h0[0], h0[1], m0[0], m0[1], m0[0] / 2, 66.0, H, {}),
        ("11", cl[0], cl[1], -62.0, 0.0, -94.0, 5.0, V, {}),
        ("5", G.R_BORE, 0.0, G.notch_bottom(cr)[0], 0.0, (G.R_BORE + G.notch_bottom(cr)[0]) / 2, 46.0, H, {}),
        ("5 слева", wl0[0], wl0[1], wl1[0], wl1[1], p3[0], p3[1], P, {}),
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
    # оси — инструментом «Осевая линия»
    put_axis(T, d2, -4.0, 0.0, L + 4.0, 0.0)
    put_axis(T, d2, s0 - 3.0, G.R_HOLES, s1 + 3.0, G.R_HOLES)
    # граница цементации (штрихпунктир внутри)
    cz = 0.7
    d2.ksLineSeg(BT + cz, -(RB - cz), BT + cz, RB - cz, 3)
    d2.ksLineSeg(BT + cz, RB - cz, 17.0, RB - cz, 3)
    d2.ksLineSeg(BT + cz, -(RB - cz), 17.0, -(RB - cz), 3)
    d2.ksLineSeg(17.0, -(RB - cz), 17.0, RB - cz, 3)

    # раскладка под шрифт 5 мм, по исходному чертежу (диск, «Создание 3D модели ... .pdf»):
    # размеры длины — сверху; слева — Ø78 (база Б), Ø65, «В»; справа — Ø72 и рамки биения.
    # ---- слева сверху: биение Ø78 (стрелка на выносную линию Ø78), Ra 2,5 левого торца (s = 0) ----
    put_tol(T, d2, O.SIGN_RUNOUT, ["0,02"], -70.0, 40.0, (-24.0, R0), O.TP_RIGHT_CENTER)
    put_rough(T, d2, -34.0, 50.0, "Ra 2,5", leader_to=(0.0, (RL + R0 - G.CH) / 2))   # торец с донышком
    put_leader(T, d2, 1.0, RL, -6.0, 24.0, "В", right=False)                # отверстие Ø65 — поверхность В
    # ---- слева снизу: база Б на размере Ø78, фаска на Ø78 — линейным размером «1×45°» ----
    put_base(T, d2, "Б", -30.0, -R0, -30.0, -R0 - 11.0)
    put_chamfer(T, d2, (0.0, -(R0 - G.CH)), (G.CH, -R0), (-6.0, -48.0), right=False)
    # ---- справа сверху: шероховатость Ø78 и Ø72 ----
    put_rough(T, d2, 24.0, 50.0, "Ra 1,25", leader_to=(15.0, R0))           # Ø78
    put_rough(T, d2, 64.0, 46.0, "Ra 1,25", leader_to=(14.0, RB))           # Ø72 (расточка)
    # ---- справа от торца L (внутри расточки) ----
    put_tol(T, d2, O.SIGN_RUNOUT, ["0,03", "Б"], 24.0, 24.0, (12.0, RB), O.TP_LEFT_CENTER)
    put_rough(T, d2, 24.0, 12.0, "Ra 2,5", leader_to=(BT, 26.0))            # дно (внутренний торец)
    put_tol(T, d2, O.SIGN_RUNOUT, ["0,02"], 24.0, -12.0, (BT, -7.0), O.TP_LEFT_CENTER)
    # R1-0,3 — радиальный размер с нижним отклонением (вкладка «Размеры»), дно — расточка
    put_radial(T, d2, (BT + 1.0, -(RB - 1.0)), 1.0, 225.0, low="-0,3", shelf=(22.0, -24.0))
    # ---- снизу: фаска Ø72, цементация, R1 фланца, поверхность А ----
    put_chamfer(T, d2, (L - G.CH, -RB), (L, -(RB + G.CH)), (26.0, -47.0))           # фаска на Ø72
    put_leader(T, d2, 14.0, -(RB - cz), 30.0, -54.0, "Цементовать h0,4...h0,7",
               ["после шлифовки h0,2min,", "HRCэ≥55"], arrow=O.LEADER_POINT)
    put_radial(T, d2, (s1 + 1.0, -(R0 + 1.0)), 1.0, 135.0, shelf=(22.0, -62.0))              # фланец s1
    put_radial(T, d2, (s0 - 1.0, -(R0 + 1.0)), 1.0, 45.0, low="-0,3", shelf=(-4.0, -64.0),
               right=False)                                                                  # фланец s0
    # поверхность А — наружная поверхность фланца Ø90 (торец нижнего выступа на разрезе)
    put_leader(T, d2, (s0 + s1) / 2 + 0.7, -G.R_BODY, 15.0, -74.0, "А")

    return [
        ("3", s0, R_EAR, s1, R_EAR, (s0 + s1) / 2, 62.0, H,
         {"dev": (None, "-0,06"), "text_right": True, "shelf_x": L + 3.0}),      # надпись за торцом, как в исходнике
        ("11", s0, R_EAR, L, R0, 13.5, 70.0, H, {"dev": (None, "-0,12")}),
        ("19", 0, R0 - G.CH, L, R0, 9.5, 78.0, H, {"dev": (None, "-0,14")}),
        ("Ø65", 0, RL, 0, -RL, -14.0, 0.0, V, {"diam": True}),
        ("Ø78", G.CH, R0, G.CH, -R0, -30.0, 0.0, V, {"diam": True}),
        ("Ø72", L - G.CH, RB, L - G.CH, -RB, 82.0, 0.0, V, {"diam": True, "dev": ("+0,02", "-0,01")}),
        ("17", BT, 3.0, L, 3.0, 10.0, 3.0, H, {"dev": ("+0,07", None), "text_right": True, "shelf_x": L + 3.0}),
        ("2max", 17.0, -30.0, L, -30.0, 18.0, -33.0, H, {"suffix": "max", "text_right": True, "shelf_x": L + 3.0}),
    ]


# ---------------------------------------------------------------------------
def put_dims(api7, c, view, dims):
    sc = api7.ISymbols2DContainer(view)
    HOR = K.const(c, ["ksLinDHorizontal"], 1)
    VER = K.const(c, ["ksLinDVertical"], 2)
    PAR = K.const(c, ["ksLinDParallel"], 0)
    DIAM = K.const(c, ["ksDimSDiameter", "ksDimSDiametr", "ksDimDiameter"], 1)
    for name, x1, y1, x2, y2, x3, y3, orient, opt in dims:
        try:
            d = sc.LineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2, d.X3, d.Y3 = x1, y1, x2, y2, x3, y3
            d.Orientation = {H: HOR, V: VER, P: PAR}[orient]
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
            if opt.get("text_right"):
                # маленький размер (2 и 3 мм): текст на полку справа, чтобы не лёг на линии детали
                try:
                    if "ShelfX" in getattr(type(d), "_prop_map_put_", {}):
                        dp = api7.IDimensionParams(d)
                        dp.TextType = 2              # ksDTPOnShelf
                        dp.ShelfDirection = 1
                        if opt.get("shelf_x") is not None:
                            d.ShelfX, d.ShelfY = opt["shelf_x"], y3
                        else:
                            d.ShelfX, d.ShelfY = max(x1, x2) + 6.0, y3 + 5.0
                except Exception:
                    pass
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
