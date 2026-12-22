# -*- coding: utf-8 -*-
"""
Кондуктор — сборочный чертёж (А3, М 1:1) и модель сборочной единицы (А4) в КОМПАС-3D v24.
создаёт рядом со скриптом:
  1) "04.054.000 СБ Кондуктор.cdw"   — сборочный чертёж
  2) "04.054.000 МСЕ Кондуктор.cdw"  — изометрия сборки с осями x, y, z (нужна модель .a3d от sborka.py)

раскладка как на ручном СБ: слева сверху фронтальный разрез, под ним вид сверху,
справа вид слева, разрезы А-А и Б-Б. корпус — уже с приваренной пластиной (одна деталь).
в пластине стоят винты М6 и кондукторные втулки (standart.py); штифтов нет — пластина приварена,
отверстия Ø5 пустые.

позиции — как в спецификации (ГОСТ 2.106: детали по обозначению, стандартные изделия по алфавиту):
  1 Корпус (с пластиной)        04.054.001
  2 Винт                        04.054.002
  3 Зажим                       04.054.003
  4 Винт М6×12                  ГОСТ 1491-80
  5 Втулка 7051-0038 (Ø2,5)     ГОСТ 18429-73
  6 Втулка 7051-0054 (Ø3,6)     ГОСТ 18429-73

запуск:
  python sborka_drawing.py        — оба файла
  python sborka_drawing.py main   — только сборочный чертёж
  python sborka_drawing.py iso    — только модель сборочной единицы
нужны рядом korpus_drawings.py (общие функции), oform7.py (инструменты оформления), korpus.py, sborka.py
и standart.py (обозначения и размеры).
"""

import math
import os
import sys
import traceback

import korpus_drawings as K
import oform7 as O
import sborka as S
import standart as N

NAME = "Кондуктор"
DOC_TYPE = "Сборочный чертеж"
MARKING = S.ASM_MARKING + " СБ"    # само обозначение — в sborka.py
ISO_TYPE = "Модель сборочной единицы"
ISO_MARKING = S.ASM_MARKING + " МСЕ"
POS_KORPUS, POS_VINT, POS_ZAZHIM = 1, 2, 3
POS_SCREW, POS_BUSH_SMALL, POS_BUSH_BIG = 4, 5, 6
SCALE_TXT = "1:1"
MASS = "1,03"                      # кг: корпус 0,82 + зажим 0,11 + винт 0,08 + стандартные 0,02 (по размерам, 7,85 г/см3)
TT = ["* Размеры для справок."]    # габаритные размеры на СБ — справочные, помечены звёздочкой

# ---- положение деталей (как в sborka.py) ----
CL_X0 = -6.0          # торец зажима с крюком
VT_TIP = 50.0         # конец резьбы винта
AY, HY = K.AY, K.HY
ROW, X_EX, Z_SMALL, X_D5, X_M6, TIP = K.ROW, K.X_EX, K.Z_SMALL, K.X_D5, K.X_M6, K.TIP
XCONE4 = 37.0 + (10.0 - 4.0) / (6.6 / 9.0)    # где конус корпуса сужается до Ø8 винта (~45,2)

# ---- компоновка на листе А3 (мм листа) ----
FX, FY = 95.0, 185.0      # фронтальный разрез: x=0, y=0
TX, TY = 95.0, 95.0       # вид сверху: x=0, ось (z=0)
LX, LY = 215.0, 185.0     # вид слева: z=0, y=0
AX, AYS = 290.0, 185.0    # разрез А-А: x=0, y=0
BX, BYS = 380.0, 185.0    # разрез Б-Б: x=0, y=0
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
    P = [(0, 50), (50, 50), (50, 60), (0, 60)]
    hatch(d2, [L1, M, U, P], angle=45, step=2.0)
    for pts in (L1, M, U, P):
        poly(d2, pts, 1)
    d2.ksLineSeg(0, 0, 50, 0, 1)
    d2.ksLineSeg(0, 0, 0, 6, 1)
    d2.ksLineSeg(50, 0, 50, 6, 1)
    K.slot_front(d2)                                # Ø5 и паз 2x3 за плоскостью разреза

    # ---- зажим (поз. 2), штриховка 135° ----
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

    # ---- винт (поз. 3): нерассечённый, головка — местный разрез с выточкой ----
    # контур: верх и низ отдельно (торец головки не замыкаем — там выточка, она в местном разрезе)
    for sgn in (1, -1):
        poly(d2, [(vx(l), AY + sgn * r) for l, r in VINT_UP], 1, closed=False)
        d2.ksLineSeg(vx(80), AY + sgn * 11, vx(80), AY + sgn * 12, 1)
    d2.ksLineSeg(vx(0), AY - 3, vx(0), AY + 3, 1)
    for l, r in ((1, 4), (56, 7), (57, 8), (66, 12), (67, 13)):
        d2.ksLineSeg(vx(l), AY - r, vx(l), AY + r, 1)
    # резьба M8 на винте (44 от конца): внутренний диаметр — тонкая, граница — основная
    d2.ksLineSeg(vx(0), AY + 3.4, vx(44), AY + 3.4, 2)
    d2.ksLineSeg(vx(0), AY - 3.4, vx(44), AY - 3.4, 2)
    d2.ksLineSeg(vx(44), AY - 4, vx(44), AY + 4, 1)
    # головка: верхняя половина — вид с косым рифлением, нижняя — местный разрез (видна выточка Ø22 x 5)
    d2.ksLineSeg(vx(80), AY - 11, vx(80), AY + 11, 1)    # торец головки, снизу — край выточки
    d2.ksLineSeg(vx(79), AY, vx(79), AY + 13, 1)    # кромка фаски
    knurl(d2, vx(79), vx(67), AY, AY + 13)
    xw = vx(68)
    wave = wave_v(xw, AY, AY - 13, amp=0.5, period=5)
    head = wave + [(vx(79), AY - 13), (vx(80), AY - 12), (vx(80), AY - 11), (vx(75), AY - 11),
                   (vx(75), AY)]
    hatch(d2, [head], angle=45, step=2.0)
    poly(d2, wave, 2, closed=False)
    poly(d2, [(vx(80), AY - 11), (vx(75), AY - 11), (vx(75), AY)], 1, closed=False)

    # осевые
    O.put_axis(T, d2, vx(80) - 3, AY, 53, AY)
    O.put_axis(T, d2, 7, HY, 53, HY)

    # позиции — на одной высоте, в строчку (ГОСТ 2.109)
    O.put_position(T, d2, vx(71), AY + 8, -44, 78, POS_VINT)
    O.put_position(T, d2, CL_X0 + 3, AY + 18, -18, 78, POS_ZAZHIM)
    O.put_position(T, d2, 24, 55, 10, 78, POS_KORPUS)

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
    r, b = N.V_HEAD_D / 2, N.SLOT_B / 2
    d2.ksCircle(x, vy, r, 1)
    h, q = math.sqrt(r * r - b * b), math.sqrt(0.5)
    for s in (b, -b):
        d2.ksLineSeg(x + (-h - s) * q, vy + (-h + s) * q, x + (h - s) * q, vy + (h + s) * q, 1)


def top_view(d2, T=None):
    """вид сверху: x вправо, вверх — назад (vy = -z)."""
    K.top_geometry(d2, T, screws=screw_top)         # основание, пластина, винты М6 и пустые отверстия Ø5
    for vy in (ROW, -ROW):                          # втулки: наружный контур = отверстие в пластине
        d2.ksCircle(X_EX, vy, N.D_IN_BIG / 2, 1)
    for vy in (Z_SMALL, -Z_SMALL):
        d2.ksCircle(X_EX, vy, N.D_IN_SMALL / 2, 1)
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
    # Б-Б — местный: правый штрих внутри пластины, сразу за малой втулкой (как в образце)
    O.put_cut(T, d2, (-45.0, -ROW), (62.0, -ROW), "А")
    O.put_cut(T, d2, (-45.0, Z_SMALL), (19.0, Z_SMALL), "Б")
    return []




def bushing(d2, d, d_out, r_in):
    """втулка в разрезе на оси x=X_EX: высотой с пластину, скругление на входе, штриховка навстречу пластине."""
    r, ro, y0, y1 = d / 2, d_out / 2, K.BODY_H, K.TOP
    arc = [(r + r_in * (1 - math.sin(a)), y1 - r_in * (1 - math.cos(a)))
           for a in (math.radians(90 - 15 * i) for i in range(7))]
    walls = [[(X_EX + s * x, y) for x, y in [(r, y0)] + arc + [(ro, y1), (ro, y0)]] for s in (-1, 1)]
    hatch(d2, walls, angle=135, step=1.5)
    for w in walls:
        poly(d2, w, 1)
    d2.ksLineSeg(X_EX - r, y0, X_EX + r, y0, 1)                     # кромки отверстия на дальней стенке
    d2.ksLineSeg(X_EX - r - r_in, y1, X_EX + r + r_in, y1, 1)


def screw_hole(c):
    """контур отверстия M6 в корпусе с завёрнутым винтом, справа налево: до конца винта штриховка идёт
    до его наружного диаметра, ниже — до отверстия под резьбу."""
    r, r5, end, ch = N.V_D / 2, 2.5, N.SEAT_Y - N.V_L, K.RCL - N.V_D / 2
    half = [(K.RCL, 50), (r, 50 - ch), (r, end), (r5, end), (r5, K.M6_BOT)]
    return [(c + x, y) for x, y in half] + [(c, K.M6_BOT - TIP)] + [(c - x, y) for x, y in half[::-1]]


def screw(d2, c):
    """винт М6 в разрезе (не рассекается, ГОСТ 2.305) и видимые кромки отверстия вокруг него."""
    r, r5, rh, b = N.V_D / 2, 2.5, N.V_HEAD_D / 2, N.SLOT_B / 2
    y0, end, top = N.SEAT_Y, N.SEAT_Y - N.V_L, N.SEAT_Y + N.V_HEAD_H
    # головка со шлицем, стержень с фаской
    poly(d2, [(c - rh, y0), (c - rh, top), (c - b, top), (c - b, top - N.SLOT_T), (c + b, top - N.SLOT_T), (c + b, top),
              (c + rh, top), (c + rh, y0)], 1)
    poly(d2, [(c - r, y0), (c - r, end + N.V_CH), (c - r5, end), (c + r5, end), (c + r, end + N.V_CH), (c + r, y0)], 1,
         closed=False)
    d2.ksLineSeg(c - r, end + N.V_CH, c + r, end + N.V_CH, 1)
    for s in (-1, 1):
        d2.ksLineSeg(c + s * r5, y0, c + s * r5, end, 2)            # внутренний диаметр резьбы винта
        d2.ksLineSeg(c + s * r, end, c + s * r, K.M6_END, 2)        # наружный диаметр резьбы отверстия под винтом
        d2.ksLineSeg(c + s * r, 50, c + s * K.RCL, 50, 1)           # низ Ø7 на дальней стенке
    d2.ksLineSeg(c - K.RCB, K.TOP, c + K.RCB, K.TOP, 1)             # край цековки
    d2.ksLineSeg(c - r, K.M6_END, c + r, K.M6_END, 1)               # граница резьбы
    d2.ksLineSeg(c - r5, K.M6_BOT, c + r5, K.M6_BOT, 1)             # цилиндр и конус сверла


def fit(d):
    """посадка втулки в пластину над разрезом: размер с полкой влево."""
    return ("Ø" + K.num(d), X_EX - d / 2, K.TOP, X_EX + d / 2, K.TOP, X_EX, K.TOP + 6, K.H,
            {"diam": True, "suffix": "H7/n6", "shelf": (-4.0, K.TOP + 12), "right": False})


def section_aa(d2, T=None):
    """разрез А-А: плоскость z = +15 (винты М6, большая втулка и пустое Ø5), вид спереди.
    в этой плоскости корпус до уступа доходит до торца основания (x=0): выборка под зажим кончается на z=+10."""
    m1, m2 = X_M6
    t = 40 - TIP
    d5 = [(X_D5 + 2.5, 50), (X_D5 + 2.5, 40), (X_D5, t), (X_D5 - 2.5, 40), (X_D5 - 2.5, 50)]
    (l1, r1, _), (l2, r2, _) = K.m6_walls(m1), K.m6_walls(m2)
    h1, h2 = screw_hole(m1), screw_hole(m2)
    xl, xr = X_EX - K.R_BIG, X_EX + K.R_BIG
    body = ([(0, 6), (50, 6), (50, 50)] + h2 + d5 + h1 +
            [(10, 50), (10, HY + K.RS), (K.X2, HY + K.RS), (K.X2, HY - K.RS), (10, HY - K.RS), (10, 35), (0, 35)])
    # пластина (приварена): втулка у края, ступенчатые Ø11/Ø7 над M6, Ø5 насквозь
    p0 = [(0, 50), (xl, 50), (xl, 60), (0, 60)]
    p1 = [(xr, 60), (xr, 50)] + l1[::-1]
    p2 = r1 + [(X_D5 - 2.5, 50), (X_D5 - 2.5, 60)]
    p3 = [(X_D5 + 2.5, 60), (X_D5 + 2.5, 50)] + l2[::-1]
    p4 = r2 + [(50, 50), (50, 60)]
    regs = [body, p0, p1, p2, p3, p4]
    hatch(d2, regs, angle=45, step=2.0)
    for r in regs:
        poly(d2, r, 1)
    d2.ksLineSeg(0, 0, 50, 0, 1)                    # видимый за плоскостью низ основания
    d2.ksLineSeg(0, 0, 0, 6, 1)
    d2.ksLineSeg(50, 0, 50, 6, 1)
    for x in X_M6:
        screw(d2, x)
        O.put_axis(T, d2, x, 34.5, x, 62)
    bushing(d2, N.D_IN_BIG, K.D_BIG, N.R_BIG)
    d2.ksLineSeg(X_D5 - 2.5, 40, X_D5 + 2.5, 40, 1)
    # кромки отверстий на дальней стенке, за плоскостью разреза: без них куски пластины «висят»
    for y in (50, 60):
        d2.ksLineSeg(X_D5 - 2.5, y, X_D5 + 2.5, y, 1)
    O.put_axis(T, d2, X_D5, 36, X_D5, 62)
    O.put_axis(T, d2, X_EX, 47, X_EX, 62)
    d2.ksText(18, 80, 0, MARK_H, 1, 0, "А–А")
    O.put_position(T, d2, m2 + 2.5, 56.5, 47, 78, POS_SCREW)
    O.put_position(T, d2, 3.3, 52.5, -5, 42, POS_BUSH_BIG, right=False)
    return [fit(K.D_BIG)]


def section_bb(d2, T=None):
    """разрез Б-Б: плоскость z = -6,5 через малую втулку у края пластины, местный (с обрывом)."""
    wb = wave_h(44, 10, 16, amp=0.5, period=5)
    wr = wave_v(16, 44, 60, amp=0.5, period=5)
    xl, xr = X_EX - K.R_SMALL, X_EX + K.R_SMALL
    c0 = [(0, 50), (xl, 50), (xl, 60), (0, 60)]
    c1 = [(xr, 60), (xr, 50), (10, 50)] + wb + wr[1:]
    hatch(d2, [c0, c1], angle=45, step=2.0)
    poly(d2, c0, 1)
    poly(d2, [(wr[-1][0], 60), (xr, 60), (xr, 50), (10, 50), (10, 44)], 1, closed=False)
    d2.ksLineSeg(10, 50, 16, 50, 1)                 # стык пластины с корпусом (шов)
    bushing(d2, N.D_IN_SMALL, K.D_SMALL, N.R_SMALL)
    poly(d2, wb, 2, closed=False)
    poly(d2, wr, 2, closed=False)
    O.put_axis(T, d2, X_EX, 47, X_EX, 63)
    d2.ksText(0, 80, 0, MARK_H, 1, 0, "Б–Б")
    O.put_position(T, d2, 4.1, 52.5, -5, 42, POS_BUSH_SMALL, right=False)
    return [fit(K.D_SMALL)]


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
