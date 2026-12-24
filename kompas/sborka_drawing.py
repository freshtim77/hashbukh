# -*- coding: utf-8 -*-
"""
Кондуктор — сборочный чертёж (А3, М 1:1) и модель сборочной единицы (А4) в КОМПАС-3D v24.
создаёт рядом со скриптом:
  1) "04.054.000 СБ Кондуктор.cdw"   — сборочный чертёж
  2) "04.054.000 МСЕ Кондуктор.cdw"  — изометрия сборки с осями x, y, z (нужна модель .a3d от sborka.py)

раскладка: слева сверху фронтальный разрез, под ним вид сверху, справа вид слева, разрезы А-А и Б-Б.
пластина — отдельная деталь: сидит на корпусе на 4 винтах М6 и 2 штифтах Ø5 (видно на А-А и сверху).
у левого края в неё запрессованы 4 кондукторные втулки: 2 большие (торчат вниз) и 2 мелкие между ними.

позиции — как в спецификации (ГОСТ 2.106: детали по обозначению, стандартные изделия по алфавиту):
  1 Корпус            04.054.001
  2 Винт              04.054.002
  3 Зажим             04.054.003
  4 Пластина          04.054.004
  5 Винт М6х10        ГОСТ 1491-80
  6 Втулка П 2,5х9    ГОСТ 26238-93
  7 Втулка П 4х16     ГОСТ 26238-93
  8 Штифт 5х18        ГОСТ 3128-70

запуск:
  python sborka_drawing.py        — оба файла
  python sborka_drawing.py main   — только сборочный чертёж
  python sborka_drawing.py iso    — только модель сборочной единицы
нужны рядом korpus_drawings.py и plastina_drawings.py (общие функции), oform7.py (инструменты оформления),
korpus.py, plastina.py, standart.py и sborka.py (размеры и обозначения), vint_drawings.py (разрез головки винта).
"""

import math
import os
import sys
import traceback

import korpus_drawings as K
import oform7 as O
import plastina_drawings as PD
import sborka as S
import standart as N
import vint_drawings as VD

NAME = "Кондуктор"
DOC_TYPE = "Сборочный чертеж"
MARKING = S.ASM_MARKING + " СБ"    # само обозначение — в sborka.py
ISO_TYPE = "Модель сборочной единицы"
ISO_MARKING = S.ASM_MARKING + " МСЕ"
POS_KORPUS, POS_VINT, POS_ZAZHIM, POS_PLASTINA = 1, 2, 3, 4
POS_SCREW, POS_SMALL, POS_SLEEVE, POS_PIN = 5, 6, 7, 8
SCALE_TXT = "1:1"
MASS = "1,04"      # кг: корпус 0,685 + пластина 0,137 + зажим 0,108 + винт 0,079 + крепёж 0,023 + втулки 0,008 (по размерам)
TT = ["* Размеры для справок."]    # габаритные размеры на СБ — справочные, помечены звёздочкой

# ---- положение деталей (как в sborka.py) ----
CL_X0 = -6.0          # торец зажима с крюком
VT_TIP = 50.0         # конец резьбы винта
AY, HY = K.AY, K.HY
ROW, X_D5, X_M6, TIP = K.ROW, K.X_D5, K.X_M6, K.TIP
X_EX, Z_SMALL = PD.X_EX, PD.Z_SMALL
PY = K.BODY_H         # пластина лежит на верху корпуса
TOP = PY + PD.T_      # верх пластины
XCONE4 = K.XK         # где конус корпуса сужается до Ø8 винта

# зазор между головкой М6 и цековкой — 0,5 мм; на бумаге рисуем 0,8, иначе две линии сольются (ГОСТ 2.303, 2.305)
R_HEAD = PD.RCB - 0.8
# то же у втулок: до уступа корпуса 0,5 мм, рисуем 0,8
R_SL = K.XS - 0.8 - X_EX
SL_Y = N.SLEEVE_Y      # низ втулок; фаски по 1 мм на них не показываем (ГОСТ 2.109)

# ---- компоновка на листе А3 (мм листа) ----
FX, FY = 95.0, 185.0      # фронтальный разрез: x=0, y=0
TX, TY = 95.0, 95.0       # вид сверху: x=0, ось (z=0)
LX, LY = 215.0, 185.0     # вид слева: z=0, y=0
AX, AYS = 290.0, 185.0    # разрез А-А: x=0, y=0
BX, BYS = 368.0, 185.0    # разрез Б-Б: x=0, y=0
MARK_H = O.H_POS          # высота надписей «А–А», «Б–Б» и номеров позиций (7 мм)

HERE = os.path.dirname(os.path.abspath(__file__))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {}.cdw".format(ISO_MARKING, NAME))
MODEL_PATH = os.path.join(HERE, "{} {}.a3d".format(S.ASM_MARKING, S.ASM_NAME))

poly, hatch, wave_v, wave_h, thread_arc = K.poly, K.hatch, K.wave_v, K.wave_h, K.thread_arc
warn, problems = K.warn, K.problems


# ---------------------------------------------------------------------------
# винт: профиль (l, r), l — от конца резьбы. в сборке x = VT_TIP - l
VINT_UP = [(0, 3), (1, 4), (56, 4), (56, 7), (57, 8), (66, 8), (66, 12), (67, 13), (79, 13), (80, 12)]


def vx(l):
    return VT_TIP - l


def clamp_regions():
    """сечение зажима плоскостью z=0, в координатах сборки."""
    def t(pts):
        return [(x + CL_X0, y + AY) for x, y in pts]
    xc = 28 - 3 / math.tan(math.radians(60))
    up = [(0, 5), (0, 15), (4.004, 26), (14, 26), (14, 18), (11, 18), (11, 10), (42, 10), (43, 9),
          (43, 7), (28, 7), (xc, 4), (1, 4)]
    lo = [(0, -5), (0, -10), (42, -10), (43, -9), (43, -7), (28, -7), (xc, -4), (1, -4)]
    return t(up), t(lo)


def front_view(d2, T=None):
    """фронтальный разрез по оси (z=0)."""
    # ---- корпус (поз. 1), штриховка 45° ----
    L1 = [(0, 6), (50, 6), (50, AY - 4), (XCONE4, AY - 4), (37, 10), (0, 10)]
    M = [(5, 30), (37, 30), (XCONE4, AY + 4), (50, AY + 4), (50, 35), (K.XCB, 35), (K.XC5, 37.5),
         (10, 37.5), (10, 35), (5, 35)]
    U = [(10, 42.5), (K.XC5, 42.5), (K.XCB, 45), (50, 45), (50, 50), (10, 50)]
    # ---- пластина (поз. 4), штриховка навстречу корпусу ----
    P = [(0, PY), (50, PY), (50, TOP), (0, TOP)]
    # дальняя втулка (за плоскостью разреза): низ и левый край до верха крюка закрывает зажим
    xl, xr, hook_x, hook_y = X_EX - R_SL, X_EX + R_SL, CL_X0 + 14, AY + 26
    d2.ksLineSeg(xl, PY, xl, hook_y, 1)
    d2.ksLineSeg(xr, PY, xr, SL_Y, 1)
    d2.ksLineSeg(hook_x, SL_Y, xr, SL_Y, 1)
    hatch(d2, [L1, M, U], angle=45, step=2.0)
    hatch(d2, [P], angle=135, step=2.0)
    for pts in (L1, M, U, P):
        poly(d2, pts, 1)
    d2.ksLineSeg(0, 0, 50, 0, 1)
    d2.ksLineSeg(0, 0, 0, 6, 1)
    d2.ksLineSeg(50, 0, 50, 6, 1)
    K.slot_front(d2)                                # Ø5 и паз 2x3 за плоскостью разреза

    # ---- зажим (поз. 3), штриховка 135° ----
    up, lo = clamp_regions()
    hatch(d2, [up, lo], angle=135, step=2.0)
    poly(d2, up, 1)
    poly(d2, lo, 1)
    x28 = CL_X0 + 28
    d2.ksLineSeg(x28, AY + 4, x28, AY + 7, 1)       # переход к расточке Ø14 (видимые кромки)
    d2.ksLineSeg(x28, AY - 7, x28, AY - 4, 1)
    for sgn in (1, -1):
        d2.ksLineSeg(CL_X0 + 43, AY + sgn * 4, CL_X0 + 43, AY + sgn * 7, 1)     # край расточки Ø14
        d2.ksLineSeg(50, AY + sgn * 3, 50, AY + sgn * 4, 1)                     # край M8 в корпусе

    # ---- винт (поз. 2): нерассечённый, головка — местный разрез с выточкой ----
    # контур: верх и низ отдельно (торец головки не замыкаем — там выточка, она в местном разрезе)
    for sgn in (1, -1):
        poly(d2, [(vx(l), AY + sgn * r) for l, r in VINT_UP], 1, closed=False)
        d2.ksLineSeg(vx(80), AY + sgn * 11, vx(80), AY + sgn * 12, 1)
    d2.ksLineSeg(vx(0), AY - 3, vx(0), AY + 3, 1)
    for l, r in ((1, 4), (56, 7), (57, 8)):
        d2.ksLineSeg(vx(l), AY - r, vx(l), AY + r, 1)
    # резьба M8 на винте (44 от конца): внутренний диаметр — тонкая, граница — основная
    for sgn in (1, -1):                             # от скоса фаски на конце; зазор 0,8 мм — см. korpus_drawings.py
        d2.ksLineSeg(vx(K.RM - 3), AY + sgn * K.RM, vx(44), AY + sgn * K.RM, 2)
    d2.ksLineSeg(vx(44), AY - 4, vx(44), AY + 4, 1)
    # головка: вид с косым рифлением, внизу — местный разрез по выточке Ø22 x 5, граница та же, что на чертеже винта
    wave = VD.wave_points()
    metal, y_rec = VD.cut_split(wave)
    d2.ksLineSeg(vx(80), AY - 11, vx(80), AY + 11, 1)    # торец головки
    d2.ksLineSeg(vx(66), AY - 12, vx(66), AY + 12, 1)    # торец у буртика
    for l in (67, 79):                              # кромки фасок — до линии обрыва
        d2.ksLineSeg(vx(l), AY + VD.cut_y(wave, l), vx(l), AY + 13, 1)
    knurl(d2, vx(79), vx(67), AY + VD.KNURL_Y, AY + 13)
    head = [(vx(l), AY + y) for l, y in metal + [(75, -11), (80, -11), (80, -12), (79, -13), (67, -13), (66, -12)]]
    hatch(d2, [head], angle=45, step=2.0)
    poly(d2, [(vx(l), AY + y) for l, y in wave], 2, closed=False)
    poly(d2, [(vx(80), AY - 11), (vx(75), AY - 11), (vx(75), AY + y_rec)], 1, closed=False)

    # осевые
    O.put_axis(T, d2, vx(80) - 3, AY, 53, AY)
    O.put_axis(T, d2, 7, HY, 53, HY)

    # позиции — на одной высоте, в строчку (ГОСТ 2.109)
    O.put_position(T, d2, vx(71), AY + 8, -44, 78, POS_VINT)
    O.put_position(T, d2, CL_X0 + 3, AY + 18, -18, 78, POS_ZAZHIM)
    O.put_position(T, d2, 22, 46.5, 8, 78, POS_KORPUS)
    O.put_position(T, d2, 40, 55, 32, 78, POS_PLASTINA)

    return [("80", vx(80), AY - 12, 50, 0, 10, -9, K.H, {"suffix": "*"})]


def left_view(d2, T=None):
    """вид слева (по горизонтали z, вправо — к нам)."""
    zb = math.sqrt(13 ** 2 - 10 ** 2)               # головка винта Ø26 закрывает верх основания при |z| < 8,3
    # справа от оси корпус заподлицо с торцом основания (x=0), поэтому линии на y=10 до z=22 нет
    poly(d2, [(-zb, 10), (-K.ZB, 10), (-K.ZB, 0), (-22, 0), (-16, 6), (16, 6), (22, 0),
              (K.ZF, 0), (K.ZF, 10), (22, 10)], 1, closed=False)
    # корпус и пластина
    d2.ksLineSeg(-22, 10, -22, 60, 1)
    d2.ksLineSeg(22, 10, 22, 60, 1)
    d2.ksLineSeg(-22, 50, 22, 50, 1)
    d2.ksLineSeg(-22, 60, 22, 60, 1)
    d2.ksLineSeg(-22, 35, -10, 35, 1)               # кромка уступа (середину закрывает крюк)
    d2.ksLineSeg(10, 35, 22, 35, 1)
    for y in (HY - K.RS, HY + K.RS):                # паз 2x3 — по бокам от крюка
        d2.ksLineSeg(-22, y, -10, y, 1)
        d2.ksLineSeg(10, y, 22, y, 1)
    for z in (-ROW, ROW):                           # втулки по бокам от крюка
        poly(d2, [(z - PD.RB, PY), (z - PD.RB, SL_Y), (z + PD.RB, SL_Y), (z + PD.RB, PY)], 1, closed=False)
    # крюк зажима (торец x = -6)
    y_hook = AY + math.sqrt(13 ** 2 - 10 ** 2)      # ниже — закрыт головкой винта
    d2.ksLineSeg(-10, 46, 10, 46, 1)
    d2.ksLineSeg(-10, 35, 10, 35, 1)                # переход к скосу 20°
    d2.ksLineSeg(-10, y_hook, -10, 46, 1)
    d2.ksLineSeg(10, y_hook, 10, 46, 1)
    # головка винта с торца: Ø26, фаска, выточка Ø22
    d2.ksCircle(0, AY, 13, 1)
    d2.ksCircle(0, AY, 12, 1)
    d2.ksCircle(0, AY, 11, 1)
    # осевые
    O.put_axis(T, d2, 0, -3, 0, 63)
    O.put_axis(T, d2, -16, AY, 16, AY)
    return [("60", K.ZF, 0, 22, 60, 45, 30, K.V, {"suffix": "*"}),
            ("70", -K.ZB, 0, K.ZF, 0, 0, -12, K.H, {"suffix": "*"})]


def knurl(d2, x1, x2, y1, y2):
    """косое рифление на головке (тонкие линии под 60°)."""
    dx, dy = math.cos(math.radians(60)), math.sin(math.radians(60))
    k = -40
    while k <= 40:
        x0 = x1 + k * 1.4
        t0, t1 = -1e9, 1e9
        for p, q in ((-dx, x0 - x1), (dx, x2 - x0), (-dy, 0), (dy, y2 - y1)):
            if abs(p) < 1e-12:
                continue
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if t0 < t1:
            d2.ksLineSeg(x0 + t0 * dx, y1 + t0 * dy, x0 + t1 * dx, y1 + t1 * dy, 2)
        k += 1


def screw_top(d2, x, vy):
    """винт М6 сверху: головка и шлиц (условно под 45°, ГОСТ 2.315)."""
    r, b = R_HEAD, N.SLOT_B / 2
    d2.ksCircle(x, vy, r, 1)
    h, q = math.sqrt(r * r - b * b), math.sqrt(0.5)
    for s in (b, -b):
        d2.ksLineSeg(x + (-h - s) * q, vy + (-h + s) * q, x + (h - s) * q, vy + (h + s) * q, 1)


def top_view(d2, T=None):
    """вид сверху: x вправо, вверх — назад (vy = -z)."""
    K.base_top(d2)                                  # основание
    d2.ksLineSeg(0, -K.W, PD.RP, -K.W, 1)           # кромка корпуса, видна под скруглением пластины
    PD.outline_top(d2)
    PD.left_holes_top(d2, T, ch=0)                  # Ø7 и Ø5 здесь — наружный край втулок
    for vy in (ROW, -ROW):
        d2.ksCircle(X_EX, vy, N.B_IN / 2, 1)        # отверстие втулки
        d2.ksCircle(X_EX, math.copysign(Z_SMALL, vy), N.M_IN / 2, 1)
        for x in X_M6:
            d2.ksCircle(x, vy, PD.RCB, 1)
            screw_top(d2, x, vy)
            O.put_centre(T, d2, x, vy, PD.RCB + 0.9)
        d2.ksCircle(X_D5, vy, N.S_D / 2, 1)         # штифт
        O.put_centre(T, d2, X_D5, vy, N.S_D / 2 + 1.5)
    # крюк зажима (виден только левее пластины)
    d2.ksLineSeg(CL_X0, -10, CL_X0, 10, 1)
    d2.ksLineSeg(CL_X0, 10, 0, 10, 1)
    d2.ksLineSeg(CL_X0, -10, 0, -10, 1)
    d2.ksLineSeg(CL_X0 + 4, -10, CL_X0 + 4, 10, 1)              # кромка скоса
    # винт: буртик и головка
    pts = [(56, 7), (57, 8), (66, 8), (66, 12), (67, 13), (79, 13), (80, 12)]
    out = [(vx(l), r) for l, r in pts] + [(vx(l), -r) for l, r in pts][::-1]
    poly(d2, out, 1)
    for l, r in ((57, 8), (66, 12), (67, 13), (79, 13)):
        d2.ksLineSeg(vx(l), -r, vx(l), r, 1)
    knurl(d2, vx(78), vx(68), -12, 12)
    O.put_axis_gaps(T, d2, 0, [vx(80) - 3, 15, 31, 53])      # разрыв под буквой «Б»
    # линии разрезов: А-А — по всему ряду (штрихи снаружи детали),
    # Б-Б — местный: правый штрих внутри пластины, сразу за мелкой втулкой
    O.put_cut(T, d2, (-45.0, -ROW), (62.0, -ROW), "А")
    O.put_cut(T, d2, (-45.0, Z_SMALL), (19.0, Z_SMALL), "Б")
    return []




def screw_hole(c):
    """контур отверстия M6 в корпусе с завёрнутым винтом, справа налево: до конца винта штриховка идёт
    до его наружного диаметра, ниже — до отверстия под резьбу."""
    r, r6, end, rc = N.V_D / 2, K.R6, N.SEAT_Y - N.V_L, 2.5 + K.CH6
    half = [(rc, PY), (r, PY - rc + r), (r, end), (r6, end), (r6, K.V_BOT)]
    return [(c + x, y) for x, y in half] + [(c, K.V_BOT - TIP * r6 / 2.5)] + [(c - x, y) for x, y in half[::-1]]


def screw(d2, c):
    """винт М6 в разрезе (не рассекается, ГОСТ 2.305) и видимые кромки отверстия под ним."""
    r, r5, r6, rh, b = N.V_D / 2, 2.5, K.R6, R_HEAD, N.SLOT_B / 2       # r5 — торец с фаской, r6 — внутренний Ø резьбы
    y0, end, top = N.SEAT_Y, N.SEAT_Y - N.V_L, N.SEAT_Y + N.V_HEAD_H
    # головка со шлицем, стержень с фаской
    poly(d2, [(c - rh, y0), (c - rh, top), (c - b, top), (c - b, top - N.SLOT_T), (c + b, top - N.SLOT_T), (c + b, top),
              (c + rh, top), (c + rh, y0)], 1)
    poly(d2, [(c - r, y0), (c - r, end + N.V_CH), (c - r5, end), (c + r5, end), (c + r, end + N.V_CH), (c + r, y0)], 1,
         closed=False)
    d2.ksLineSeg(c - r, end + N.V_CH, c + r, end + N.V_CH, 1)
    for s in (-1, 1):
        d2.ksLineSeg(c + s * r6, y0, c + s * r6, end, 2)            # внутренний диаметр резьбы винта
        d2.ksLineSeg(c + s * r, end, c + s * r, K.M6_END, 2)        # наружный диаметр резьбы отверстия под винтом
    d2.ksLineSeg(c - r, K.M6_END, c + r, K.M6_END, 1)               # граница резьбы
    d2.ksLineSeg(c - r6, K.V_BOT, c + r6, K.V_BOT, 1)               # цилиндр и конус сверла


def pin(d2, c):
    """штифт в разрезе (тоже не рассекается) и дно отверстия под ним."""
    r, y0, y1 = N.S_D / 2, N.PIN_Y, N.PIN_Y + N.S_L
    d2.ksLineSeg(c - r, y1 - N.S_A, c - r, y0 + N.S_C, 1)
    d2.ksLineSeg(c + r, y1 - N.S_A, c + r, y0 + N.S_C, 1)
    d2.ksArcBy3Points(c - r, y1 - N.S_A, c, y1, c + r, y1 - N.S_A, 1)       # сферический торец
    q = r - N.S_C * math.tan(math.radians(15))
    poly(d2, [(c - r, y0 + N.S_C), (c - q, y0), (c + q, y0), (c + r, y0 + N.S_C)], 1)
    d2.ksLineSeg(c - r, K.V_BOT, c + r, K.V_BOT, 1)


def sleeve_regions(r=N.B_IN / 2, ro=R_SL, y0=SL_Y):
    """две стенки втулки в разрезе: r — отверстие, ro — наружный радиус, y0 — низ."""
    return [[(X_EX + s * ro, y0), (X_EX + s * r, y0), (X_EX + s * r, TOP), (X_EX + s * ro, TOP)] for s in (-1, 1)]


def section_aa(d2, T=None):
    """разрез А-А: плоскость z = +15 (втулка, винты М6 и штифт), вид спереди.
    в этой плоскости корпус до уступа доходит до торца основания (x=0): выборка под зажим кончается на z=+10."""
    m1, m2 = X_M6
    body = ([(0, 6), (50, 6), (50, 50)] + screw_hole(m2) + K.d5_hole(X_D5) + screw_hole(m1) +
            [(10, 50), (10, HY + K.RS), (K.X2, HY + K.RS), (K.X2, HY - K.RS), (10, HY - K.RS), (10, 35), (0, 35)])
    plate, sleeve = PD.section_regions(PY, rcl=N.V_D / 2, rb=R_SL, ch=0), sleeve_regions()
    hatch(d2, [body], angle=45, step=2.0)
    hatch(d2, plate, angle=135, step=2.0)
    hatch(d2, sleeve, angle=45, step=1.0)           # навстречу пластине и чаще, чем у корпуса
    for r in [body] + plate + sleeve:
        poly(d2, r, 1)
    d2.ksLineSeg(0, 0, 50, 0, 1)                    # видимый за плоскостью низ основания
    d2.ksLineSeg(0, 0, 0, 6, 1)
    d2.ksLineSeg(50, 0, 50, 6, 1)
    # край отверстий на дальней стенке: без него куски пластины «висят»
    for x, r in ((m1, PD.RCB), (X_D5, PD.R5), (m2, PD.RCB)):
        d2.ksLineSeg(x - r, TOP, x + r, TOP, 1)
    for y in (SL_Y, TOP):                           # кромки отверстия втулки на дальней стенке
        d2.ksLineSeg(X_EX - N.B_IN / 2, y, X_EX + N.B_IN / 2, y, 1)
    for x in X_M6:
        screw(d2, x)
        O.put_axis(T, d2, x, 36, x, TOP + 2)
    pin(d2, X_D5)
    O.put_axis(T, d2, X_D5, 36, X_D5, TOP + 2)
    O.put_axis(T, d2, X_EX, SL_Y - 2, X_EX, TOP + 2)
    d2.ksText(18, 90, 0, MARK_H, 1, 0, "А–А")
    O.put_position(T, d2, m2 + 2.2, 56.0, 46, 78, POS_SCREW)
    O.put_position(T, d2, X_EX - 2.6, 57.0, -6, 78, POS_SLEEVE)
    O.put_position(T, d2, X_D5 - 1.0, 53.0, 20, 78, POS_PIN)
    return []


def section_bb(d2, T=None):
    """разрез Б-Б: плоскость z = -6,5 через мелкую втулку у края пластины, местный (с обрывом)."""
    # обрыв на y=47, чуть выше крюка зажима: ниже он закрыл бы и втулку, и корпус
    low = AY + 27.0
    xb, xe = X_EX - R_SL, X_EX + R_SL               # дальняя втулка видна за плоскостью разреза
    w0 = wave_h(low, xb, xe, amp=0.5, period=5)
    wb = K.break_line([(10, low), (16, low), (16, TOP)], r=1.5)      # одна волна: под корпусом и вверх до верха пластины
    x1 = K.crossings(wb, PY)[-1]                    # здесь она пересекает стык пластины с корпусом
    w1 = [p for p in wb if p[1] < PY] + [(x1, PY)]
    w2 = [(x1, PY)] + [p for p in wb if p[1] > PY]
    xl, xr = X_EX - PD.RSM, X_EX + PD.RSM
    sleeve = sleeve_regions(N.M_IN / 2, PD.RSM, N.SMALL_Y)
    c0 = [(0, PY), (xl, PY), (xl, TOP), (0, TOP)]
    c1 = [(xr, TOP), (xr, PY)] + w2
    body = [(10, PY)] + w1
    hatch(d2, [c0, c1], angle=135, step=2.0)
    hatch(d2, [body], angle=45, step=2.0)
    hatch(d2, sleeve, angle=45, step=1.0)           # как у большой втулки на А–А
    for r in [c0] + sleeve:
        poly(d2, r, 1)
    poly(d2, [(w2[-1][0], TOP), (xr, TOP), (xr, PY), (w2[0][0], PY)], 1, closed=False)      # и стык с корпусом
    d2.ksLineSeg(10, PY, 10, wb[0][1], 1)
    for q in (w0[0], w0[-1]):
        d2.ksLineSeg(q[0], PY, q[0], q[1], 1)
    d2.ksLineSeg(xl, PY, xr, PY, 1)                 # кромки на дальней стенке: отверстие пластины и втулка
    for y in (N.SMALL_Y, TOP):
        d2.ksLineSeg(X_EX - N.M_IN / 2, y, X_EX + N.M_IN / 2, y, 1)
    for w in (w0, wb):
        poly(d2, w, 2, closed=False)
    O.put_axis(T, d2, X_EX, 47, X_EX, 63)
    d2.ksText(0, 90, 0, MARK_H, 1, 0, "Б–Б")
    O.put_position(T, d2, X_EX + 1.9, 56.0, 14, 78, POS_SMALL)
    return []


# ---------------------------------------------------------------------------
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


def fill_stamp(kompas, doc, c, marking=MARKING, doc_type=DOC_TYPE):
    K.fill_stamp(kompas, doc, c, {2: marking, 5: MASS, 6: SCALE_TXT, 9: K.GROUP,
                                  110: K.DEVELOPER, 111: K.CHECKER})
    # наименование в две строки: "Кондуктор" / "Сборочный чертеж"
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        t = stamp.Text(1)
        t.Str = NAME
        try:
            line = t.Add()
            line.Str = doc_type
        except Exception:
            t.Str = NAME + " " + doc_type
        stamp.Update()
    except Exception:
        warn("наименование в штампе (впиши: {} / {})".format(NAME, doc_type))


def make_drawing(kompas, app, api7, c):
    print("сборочный чертёж...")
    doc, doc2d7 = new_drawing_a3(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    views = (
        (FX, FY, "Разрез", front_view),
        (TX, TY, "Вид сверху", top_view),
        (LX, LY, "Вид слева", left_view),
        (AX, AYS, "А-А", section_aa),
        (BX, BYS, "Б-Б", section_bb),
    )
    for number, (x, y, name, func) in enumerate(views, start=1):
        try:
            K.make_view(kompas, c, d2, x, y, name, number)
            dims = func(d2, K.make_tools(kompas, api7, c, d2, doc2d7))
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        if dims:
            try:
                K.put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims)
            except Exception:
                warn("размеры на виде «{}»".format(name))

    fill_stamp(kompas, doc, c)
    O.tech_demand(api7, doc, TT, warn, numbered=len(TT) > 1)
    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение (закрой старый файл и запусти ещё раз, или сохрани руками)")


def make_iso(kompas, app, api7, c):
    """модель сборочной единицы: изометрия сборки на А4. точка (105, 160) подобрана так,
    чтобы сборка 80×70×60 влезла в лист, какой бы осью вверх КОМПАС её ни повернул."""
    K.make_iso(kompas, app, api7, c, model=MODEL_PATH, path=ISO_PATH, source="sborka.py",
               x0=105.0, y0=160.0, lengths=(70.0, 85.0, 95.0),
               stamp=lambda doc: fill_stamp(kompas, doc, c, ISO_MARKING, ISO_TYPE))


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = K.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    for step in {"iso": (make_iso,), "main": (make_drawing,)}.get(arg, (make_drawing, make_iso)):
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
