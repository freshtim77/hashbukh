# -*- coding: utf-8 -*-
"""
Корпус (с приваренной пластиной) — чертежи в КОМПАС-3D v24.

создаёт рядом со скриптом:
  1) "<обозначение> Корпус.cdw"               — А3, М 1:1: фронтальный разрез, вид сверху,
                                                 вид слева с местными разрезами, размеры, шероховатость,
                                                 технические требования, штамп
  2) "<обозначение> Корпус - аксонометрия.cdw" — изометрия из модели с осями x, y, z

для аксонометрии нужна модель (её делает korpus.py).
рядом со скриптом должны лежать oform7.py (инструменты оформления) и korpus.py (обозначение).

запуск:
  python korpus_drawings.py        — оба файла
  python korpus_drawings.py main   — только чертёж
  python korpus_drawings.py iso    — только аксонометрия
"""

import math
import os
import sys
import traceback

import oform7 as O
# обозначение и размеры отверстий пластины — одни на все скрипты, меняются в korpus.py
from korpus import CB_D, CB_H, CL_D, D_BIG, D_SMALL, M6_DEPTH, M6_THREAD, MARKING

# ================= размеры (как в korpus.py) =================
L = 50.0                       # длина основания и пластины
BASE_H = 10.0
ZB, ZF = 35.0, 35.0            # основание симметрично оси: 13 + 44 + 13 = 70
GB, GT, GH = 22.0, 16.0, 6.0   # паз: полуширина низа, полуширина верха, глубина
W = 22.0                       # полуширина корпуса и пластины (44)
X0, XS = 5.0, 10.0             # дно выборки под зажим, начало верхней части корпуса
ZR = 10.0                      # выборка под зажим идёт от z=-22 до z=+10; правее (к нам) корпус
                               # заподлицо с торцом основания, x=0 (вертикаль от уступа к Ø20 на виде слева)
STEP_H, BODY_H, TOP = 35.0, 50.0, 60.0
AY = 20.0                      # ось расточки
RB = 10.0                      # Ø20
XB = 37.0                      # конец Ø20 (5 + 32)
XM = 46.0                      # начало M8 (50 - 4)
RM, RM_MAJ = 3.4, 4.0          # M8: отверстие 6,8 / наружный 8
HY = 40.0                      # ось отверстия Ø5
R5, R10 = 2.5, 5.0             # Ø5 насквозь, Ø10 справа
RS, X2 = 1.0, 13.0             # сквозной поперёк паз 2x3: полуширина и дно (10 + 3)
XCB = 43.0                     # начало Ø10 (50 - 7)
XC5 = XCB - (R10 - R5)         # конец Ø5 (переход к Ø10 под 45°, как на листе)
ROW = 15.0
X_M6, X_D5 = (19.0, 41.0), 30.0
X_EX, Z_SMALL = 6.0, 6.5
V_BOT = 40.0                   # дно отверстий Ø5
TIP = 2.5 / math.tan(math.radians(59))
M6_BOT = BODY_H - M6_DEPTH     # дно сверления под M6
M6_END = BODY_H - M6_THREAD    # граница резьбы M6
CH6 = 1.0                      # фаска 1x45 на M6 (карандашная пометка на листе)
# пластина (снята по фоткам и по ручной СБ): над M6 — ступенчатые отверстия, слева скруглённые углы
RCB, HCB, RCL = CB_D / 2, CB_H, CL_D / 2   # цековка Ø11 глубиной 6, дальше Ø7
R_BIG, R_SMALL = D_BIG / 2, D_SMALL / 2    # отверстия под втулки
RP = 5.0                       # радиус двух левых углов пластины

# ================= штамп =================
NAME = "Корпус"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "1:1"
DEVELOPER = "Овчаренко Т.Д."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"
MASS = "0,82"                  # кг, посчитано по размерам, плотность 7,85 г/см3
SPEC_ROUGH = "Ra 6,3"          # правый верхний угол, одна на всю деталь. НА ЛИСТЕ КОРПУСА ЕГО НЕТ,
                               # взято с листа зажима; не нужно — поставь SPEC_ROUGH = ""
TT = ["Общие допуски по ГОСТ 30893.1: H14, h14, ±IT14/2.",      # типовой пункт, на листе его не было
      "Отверстия M6: глубина резьбы {:g}, сверления {:g}, фаска 1×45°.".format(M6_THREAD, M6_DEPTH)]

# ================= компоновка (мм листа, А3 горизонтальный — как твой лист) =================
FX, FY = 90.0, 188.0           # фронтальный разрез: точка x=0, y=0 детали
LX, LY = 295.0, 188.0          # вид слева: ось детали (z=0), низ (y=0)
TX, TY = 90.0, 96.0            # вид сверху: x=0, ось детали (z=0)
SCALE = 1.0

ISO_X, ISO_Y = 95.0, 150.0     # привязка изометрии (начало координат модели), мм листа
ISO_SCALE = 1.0
SCALE_ISO_TXT = "1:1"
AXIS_Z, AXIS_X, AXIS_Y = 105.0, 70.0, 95.0
AXIS_TEXT_H = 5.0

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))

problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def num(v):
    """число для надписи: 7.1 -> «7,1», 5.0 -> «5»."""
    return "{:g}".format(v).replace(".", ",")


# ---------------------------------------------------------------------------
def poly(d2, pts, style=1, closed=True):
    n = len(pts)
    for i in range(n if closed else n - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d2.ksLineSeg(x1, y1, x2, y2, style)


def hatch(d2, regions, angle=45, step=2.0):
    for pts in regions:
        try:
            d2.ksHatch(0, angle, step, 0, 0, 0)
            poly(d2, pts, 1)
            d2.ksEndObj()
        except Exception:
            warn("штриховка")
            return


def wave_v(z0, y1, y2, amp=0.6, period=6.0):
    """волнистая линия вдоль y (z колеблется вокруг z0), общая фаза — чтобы куски стыковались."""
    n = max(2, int(abs(y2 - y1) / 0.75))
    return [(z0 + amp * math.sin(2 * math.pi * (y1 + (y2 - y1) * i / n) / period),
             y1 + (y2 - y1) * i / n) for i in range(n + 1)]


def wave_h(y0, z1, z2, amp=0.6, period=6.0):
    n = max(2, int(abs(z2 - z1) / 0.75))
    return [(z1 + (z2 - z1) * i / n,
             y0 + amp * math.sin(2 * math.pi * (z1 + (z2 - z1) * i / n) / period)) for i in range(n + 1)]


def cross(d2, x, y, r, over=2.0, style=2):
    d2.ksLineSeg(x - r - over, y, x + r + over, y, style)
    d2.ksLineSeg(x, y - r - over, x, y + r + over, style)


def thread_arc(d2, x, y, r):
    """тонкая дуга 3/4 окружности (наружный диаметр внутренней резьбы на виде с торца)."""
    try:
        d2.ksArcByAngle(x, y, r, 0, 270, 1, 2)
    except Exception:
        a = [math.radians(t) for t in (0, 135, 270)]
        d2.ksArcBy3Points(x + r * math.cos(a[0]), y + r * math.sin(a[0]),
                          x + r * math.cos(a[1]), y + r * math.sin(a[1]),
                          x + r * math.cos(a[2]), y + r * math.sin(a[2]), 2)


# ---------------------------------------------------------------------------
# размеры: копим описания, потом ставим через API7 в активный вид
H, V = "H", "V"


def arc3(d2, xc, yc, r, a0, a1, style=1):
    """дуга окружности от угла a0 до a1 (градусы, против часовой)."""
    p = [(xc + r * math.cos(math.radians(a)), yc + r * math.sin(math.radians(a))) for a in (a0, (a0 + a1) / 2, a1)]
    d2.ksArcBy3Points(p[0][0], p[0][1], p[1][0], p[1][1], p[2][0], p[2][1], style)


def slot_front(d2):
    """то, что видно за плоскостью z=0 в отверстии Ø5 у уступа: устье отверстия и паз 2x3 в его стенке."""
    d2.ksLineSeg(XS, HY - R5, XS, HY - RS, 1)
    d2.ksLineSeg(XS, HY + RS, XS, HY + R5, 1)
    d2.ksLineSeg(XS, HY - RS, X2, HY - RS, 1)
    d2.ksLineSeg(XS, HY + RS, X2, HY + RS, 1)
    d2.ksLineSeg(X2, HY - RS, X2, HY + RS, 1)
    d2.ksLineSeg(XC5, HY - R5, XC5, HY + R5, 1)
    d2.ksLineSeg(XCB, HY - R10, XCB, HY + R10, 1)
    d2.ksLineSeg(L, HY - R10, L, HY + R10, 1)    # край Ø10 на правом торце


def front_view(d2, T=None):
    """фронтальный разрез по оси расточки (плоскость z=0). x вправо, y вверх."""
    L1 = [(0, GH), (L, GH), (L, AY - RM), (XM, AY - RM), (XB, AY - RB), (0, AY - RB)]
    M = [(X0, AY + RB), (XB, AY + RB), (XM, AY + RM), (L, AY + RM), (L, HY - R10),
         (XCB, HY - R10), (XC5, HY - R5), (XS, HY - R5), (XS, STEP_H), (X0, STEP_H)]
    U = [(XS, HY + R5), (XC5, HY + R5), (XCB, HY + R10), (L, HY + R10), (L, BODY_H), (XS, BODY_H)]
    P = [(0, BODY_H), (L, BODY_H), (L, TOP), (0, TOP)]
    hatch(d2, [L1, M, U, P])
    for pts in (L1, M, U, P):               # контуры сечения (граница штриховки сама не рисуется)
        poly(d2, pts, 1)

    # видимые линии за плоскостью разреза
    d2.ksLineSeg(0, 0, L, 0, 1)            # низ основания (за пазом)
    d2.ksLineSeg(0, 0, 0, GH, 1)
    d2.ksLineSeg(L, 0, L, GH, 1)
    d2.ksLineSeg(X0, AY - RB, X0, AY + RB, 1)    # кромка расточки на дне выборки
    d2.ksLineSeg(XB, AY - RB, XB, AY + RB, 1)    # переход Ø20 -> конус
    d2.ksLineSeg(XM, AY - RM_MAJ, XM, AY + RM_MAJ, 1)   # граница резьбы M8
    d2.ksLineSeg(XM, AY - RM_MAJ, L, AY - RM_MAJ, 2)    # наружный диаметр M8 — тонкая
    d2.ksLineSeg(XM, AY + RM_MAJ, L, AY + RM_MAJ, 2)
    d2.ksLineSeg(L, AY - RM, L, AY + RM, 1)      # край M8 на правом торце
    slot_front(d2)

    # осевые
    O.put_axis(T, d2, -3, AY, L + 3, AY)
    O.put_axis(T, d2, XS - 3, HY, L + 3, HY)

    return [
        # сверху: два ряда, нижний — мелкие, верхний — уступ
        ("3", XS, HY + RS, X2, HY + RS, X2 + 1, TOP + 10, H, {}),
        ("7", XCB, HY + R10, L, HY + R10, (XCB + L) / 2, TOP + 10, H, {}),
        ("10 (уступ)", 0, TOP, XS, BODY_H, XS / 2, TOP + 20, H, {}),
        # слева
        ("Ø5", XS, HY - R5, XS, HY + R5, -12, HY, V, {"diam": True}),
        ("Ø20", X0, AY - RB, X0, AY + RB, -12, AY, V, {"diam": True}),
        # справа
        ("10 (пластина)", L, BODY_H, L, TOP, L + 12, (BODY_H + TOP) / 2, V, {}),
        ("Ø10", L, HY - R10, L, HY + R10, L + 12, HY, V, {"diam": True}),
        ("M8", L, AY - RM_MAJ, L, AY + RM_MAJ, L + 12, AY, V, {"prefix": "M"}),
        # снизу
        ("5", 0, 0, X0, AY - RB, X0 / 2, -12, H, {}),
        ("32", X0, AY - RB, XB, AY - RB, (X0 + XB) / 2, -12, H, {}),
        ("4", XM, AY - RM_MAJ, L, 0, L, -12, H, {}),
    ]


def wave_z(z0, y, amp=0.6, period=6.0):
    """где волнистая линия wave_v проходит на высоте y."""
    return z0 + amp * math.sin(2 * math.pi * y / period)


def local_cut(d2, zc, zl, zr, plate_l, plate_r, hole, y0=37.0, bot=V_BOT, edge=None):
    """местный разрез вокруг вертикального отверстия (ось z=zc) от y0 до верха пластины,
    линии обрыва — около z=zl и z=zr.
    plate_l / plate_r — стенки отверстия в пластине слева и справа, сверху вниз;
    hole — контур отверстия в корпусе справа налево, от стыка до стыка; bot — дно сверления;
    edge=(z, y1, y2) — выше y2 обрыва слева нет, разрез идёт до контура z (рядом с ним волну не втиснуть)."""
    wr_lo, wr_hi = wave_v(zr, y0, BODY_H), wave_v(zr, BODY_H, TOP)
    if edge:
        z, y1, y2 = edge
        wl_lo = wave_v(zl, y0, y1) + [(z, y2)]
        wl_hi, left_lo, left_hi = [], wl_lo + [(z, BODY_H)], [(z, BODY_H), (z, TOP)]
    else:
        wl_lo, wl_hi = wave_v(zl, y0, BODY_H), wave_v(zl, BODY_H, TOP)
        left_lo, left_hi = wl_lo, wl_hi
    wb = wave_h(y0, zl, zr)
    wb[0], wb[-1] = wl_lo[0], wr_lo[0]                         # углы обрыва — без щелей
    hatch(d2, [left_hi + plate_l, wr_hi + plate_r, left_lo[::-1] + wb[1:] + wr_lo[1:] + hole])
    for pts in (wl_lo, wl_hi, wr_lo, wr_hi, wb):
        poly(d2, pts, 2, closed=False)
    for pts in (plate_l, plate_r, hole):
        poly(d2, pts, 1, closed=False)
    d2.ksLineSeg(zc - 2.5, bot, zc + 2.5, bot, 1)              # кромка дна сверления


def m6_walls(c):
    """стенки ступенчатого отверстия под M6 на оси c: (пластина слева, пластина справа, отверстие в корпусе)."""
    def side(k):
        return [(c + k * RCB, TOP), (c + k * RCB, TOP - HCB), (c + k * RCL, TOP - HCB), (c + k * RCL, BODY_H)]
    r = 2.5
    hole = [(c + RCL, BODY_H), (c + r, BODY_H - CH6), (c + r, M6_BOT), (c, M6_BOT - TIP), (c - r, M6_BOT),
            (c - r, BODY_H - CH6), (c - RCL, BODY_H)]
    return side(-1), side(1), hole


def m6_lines(d2, c):
    """видимые кромки и резьба внутри ступенчатого отверстия M6 на оси c."""
    d2.ksLineSeg(c - RCB, TOP, c + RCB, TOP, 1)                 # край цековки на верху пластины
    d2.ksLineSeg(c - RCL, TOP - HCB, c + RCL, TOP - HCB, 1)     # дно цековки
    d2.ksLineSeg(c - RCL, BODY_H, c + RCL, BODY_H, 1)           # стык с корпусом, он же верх фаски
    d2.ksLineSeg(c - 2.5, BODY_H - CH6, c + 2.5, BODY_H - CH6, 1)
    d2.ksLineSeg(c - 3, M6_END, c - 3, BODY_H - CH6 / 2, 2)     # наружный диаметр M6 — тонкая
    d2.ksLineSeg(c + 3, M6_END, c + 3, BODY_H - CH6 / 2, 2)
    d2.ksLineSeg(c - 3, M6_END, c + 3, M6_END, 1)               # граница резьбы


def left_view(d2, T=None):
    """вид слева: горизонталь = z (вправо — к нам), вертикаль = y. местные разрезы у отверстий."""
    m6, d5 = -ROW, ROW
    zl6, zr6, y6 = m6 - 5.2, m6 + 7.0, 33.5        # обрывы местного разреза у M6: слева, справа, снизу
    zl5, zr5 = d5 - 5.5, d5 + 5.5                  # и у Ø5
    # основание с пазом. между z=0 и z=22 линии на y=10 нет: там корпус заподлицо с торцом основания
    poly(d2, [(0, BASE_H), (-ZB, BASE_H), (-ZB, 0), (-GB, 0), (-GT, GH), (GT, GH), (GB, 0),
              (ZF, 0), (ZF, BASE_H), (W, BASE_H)], closed=False)
    d2.ksLineSeg(-W, BASE_H, -W, TOP, 1)
    d2.ksLineSeg(W, BASE_H, W, TOP, 1)
    d2.ksLineSeg(-W, STEP_H, wave_z(zl6, STEP_H), STEP_H, 1)      # верх уступа (на местном разрезе его нет)
    d2.ksLineSeg(wave_z(zr6, STEP_H), STEP_H, W, STEP_H, 1)
    d2.ksLineSeg(ZR, AY, ZR, STEP_H, 1)           # стенка выборки под зажим, касается Ø20
    # стык пластины с корпусом и верх пластины — сплошные: за разрезом видна дальняя стенка отверстий
    # (кусок над M6 рисует m6_lines)
    for y, r6 in ((BODY_H, RCL), (TOP, RCB)):
        d2.ksLineSeg(-W, y, m6 - r6, y, 1)
        d2.ksLineSeg(m6 + r6, y, W, y, 1)
    # расточка Ø20, в глубине — резьба M8
    d2.ksCircle(0, AY, RB, 1)
    d2.ksCircle(0, AY, RM, 1)
    thread_arc(d2, 0, AY, RM_MAJ)
    # отверстие Ø5 и паз 2x3 на всю ширину корпуса (на местных разрезах паза нет — он ближе к нам)
    d2.ksCircle(0, HY, R5, 1)
    zh = math.sqrt(R5 ** 2 - RS ** 2)
    for y in (HY - RS, HY + RS):
        for a, b in ((-W, wave_z(zl6, y)), (wave_z(zr6, y), -zh), (zh, wave_z(zl5, y)), (wave_z(zr5, y), W)):
            d2.ksLineSeg(a, y, b, y, 1)

    # местный разрез у M6: в пластине Ø11/Ø7, резьба в корпусе. сверху доходит до края пластины
    local_cut(d2, m6, zl6, zr6, *m6_walls(m6), y0=y6, bot=M6_BOT, edge=(-W, 43.5, 46.5))
    m6_lines(d2, m6)
    O.put_axis(T, d2, m6, M6_BOT - TIP - 1.5, m6, TOP + 3)
    # местный разрез у Ø5
    r = 2.5
    local_cut(d2, d5, zl5, zr5, [(d5 - r, TOP), (d5 - r, BODY_H)], [(d5 + r, TOP), (d5 + r, BODY_H)],
              [(d5 + r, BODY_H), (d5 + r, V_BOT), (d5, V_BOT - TIP), (d5 - r, V_BOT), (d5 - r, BODY_H)])
    O.put_axis(T, d2, d5, V_BOT - TIP - 1.5, d5, TOP + 3)

    # осевые
    O.put_axis(T, d2, 0, -4, 0, TOP + 4)
    O.put_axis(T, d2, -RB - 3, AY, RB + 3, AY)
    O.put_axis(T, d2, -5, HY, 5, HY)

    # M6 — выноской на резьбу
    O.put_leader(T, d2, m6 - 3, 46, -28, 51, "M6", "4 отв.", right=False)

    return [
        ("44", -W, TOP, W, TOP, 0, TOP + 24, H, {}),
        ("Ø5", d5 - r, TOP, d5 + r, TOP, d5, TOP + 12, H,
         {"diam": True, "under": "2 отв., глубина 20", "shelf": (W + 4.0, TOP + 12), "right": True}),
        # слева — уступ и паз, справа — цепочка 20+20, чтобы выносные не пересекали размерные линии
        ("35", -ZB, 0, -W, STEP_H, -44, STEP_H / 2, V, {}),
        ("2", -W, HY - RS, -W, HY + RS, -54, HY, V, {}),
        ("20 (ось)", ZF, 0, RB + 3, AY, 66, AY / 2, V, {}),
        ("20 (Ø5)", RB + 3, AY, W, HY, 66, (AY + HY) / 2, V, {}),
        ("6", GB, 0, GT, GH, 44, GH / 2, V, {}),
        ("10", ZF, 0, ZF, BASE_H, 55, BASE_H / 2, V, {}),
        ("60", ZF, 0, W, TOP, 77, TOP / 2, V, {}),
        ("32", -GT, GH, GT, GH, 0, -14, H, {}),
        ("44 (паз)", -GB, 0, GB, 0, 0, -24, H, {}),
    ]


def top_geometry(d2, T=None, screws=None):
    """основание и пластина с отверстиями сверху (вверх на листе — назад). общее для детали и сборки:
    screws(d2, x, vy) — нарисовать винт поверх отверстия M6 вместо пустого отверстия."""
    poly(d2, [(0, -ZF), (L, -ZF), (L, ZB), (0, ZB)])         # основание 50 x 70
    # пластина 50 x 44, левые углы скруглены
    d2.ksLineSeg(0, -W, L, -W, 1)       # к нам: под скруглением видна кромка корпуса, он тут заподлицо с x=0
    d2.ksLineSeg(RP, W, L, W, 1)        # сзади корпус начинается с x=5, под скруглением его нет
    arc3(d2, RP, W - RP, RP, 90, 180)
    arc3(d2, RP, -W + RP, RP, 180, 270)

    for vy in (ROW, -ROW):
        for x in X_M6:                                        # цековка Ø11, отв. Ø7, в глубине M6
            d2.ksCircle(x, vy, RCB, 1)
            if screws:
                screws(d2, x, vy)
            else:
                d2.ksCircle(x, vy, RCL, 1)
                d2.ksCircle(x, vy, 2.5, 1)
                thread_arc(d2, x, vy, 3.0)
            O.put_centre(T, d2, x, vy, 6.4)
        d2.ksCircle(X_D5, vy, 2.5, 1)                         # Ø5
        O.put_centre(T, d2, X_D5, vy, 4.5)
        d2.ksCircle(X_EX, vy, R_BIG, 1)                       # под втулки
        O.put_centre(T, d2, X_EX, vy, 4.9)
    for vy in (Z_SMALL, -Z_SMALL):
        d2.ksCircle(X_EX, vy, R_SMALL, 1)
        O.put_centre(T, d2, X_EX, vy, 3.4)


def top_view(d2, T=None):
    """вид сверху: x вправо, вверх на листе — назад (−z)."""
    top_geometry(d2, T)
    O.put_axis(T, d2, -3, 0, L + 3, 0)      # ось детали
    return [
        ("22", X_M6[0], ROW, X_M6[1], ROW, X_D5, ZB + 10, H, {}),
        ("6", 0, -ZF, X_EX, -ROW, X_EX / 2, -ZF - 11, H, {}),
        ("20", X_D5, -ROW, L, -ZF, (X_D5 + L) / 2, -ZF - 11, H, {}),
        ("50", 0, -ZF, L, -ZF, L / 2, -ZF - 21, H, {}),
        ("70", 0, ZB, 0, -ZF, -36, 0, V, {}),
        ("13", X_EX, Z_SMALL, X_EX, -Z_SMALL, -10, 0, V, {}),
        ("30", X_M6[1], ROW, X_M6[1], -ROW, L + 14, 0, V, {}),
    ]


def top_leaders(d2, T=None):
    """выноски для отверстий и скруглений пластины (в системе вида сверху, вверх = назад)."""
    def on_circle(x, y, r, ang):
        return x + r * math.cos(math.radians(ang)), y + r * math.sin(math.radians(ang))

    px, py = on_circle(X_EX, ROW, R_BIG, 100)                 # под большую втулку — вверх и влево
    O.put_leader(T, d2, px, py, 2.0, ZB + 16, "Ø{}H7 2 отв.".format(num(D_BIG)), right=False)
    px, py = on_circle(X_M6[1], ROW, RCB, 70)                 # ступенчатые под M6 — вверх и вправо
    O.put_leader(T, d2, px, py, 52.0, ZB + 16, "Ø{} 4 отв.".format(num(CL_D)),
                 "цековка Ø{}, глубина {}".format(num(CB_D), num(CB_H)))
    px, py = on_circle(X_EX, -Z_SMALL, R_SMALL, 0)            # под малую — между рядами, там пусто
    O.put_leader(T, d2, px, py, 13.0, -7.4, "Ø{}H7 2 отв.".format(num(D_SMALL)))
    O.put_radius(T, d2, RP, -W + RP, RP, 225, (-9.0, -28.0), under="2 места", right=False)


# ---------------------------------------------------------------------------
def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    c = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(
            api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, app, api7, c


def const(c, names, default=None):
    for n in names:
        if hasattr(c, n):
            return getattr(c, n)
    return default


def new_drawing(app, api7, c, a3=False):
    """новый чертёж: А4 вертикальный или А3 горизонтальный."""
    doc = app.Documents.AddWithDefaultSettings(const(c, ["ksDocumentDrawing"], 1), True)
    doc2d7 = api7.IKompasDocument2D(doc)
    try:
        sheet = doc.LayoutSheets.Item(0)
        sheet.Format.Format = const(c, ["ksFormatA3"], 3) if a3 else const(c, ["ksFormatA4"], 4)
        sheet.Format.FormatMultiplicity = 1
        sheet.Format.VerticalOrientation = not a3
        sheet.Update()
    except Exception:
        warn("формат листа (проверь: должен быть {})".format("А3 горизонтальный" if a3 else "А4 вертикальный"))
    return doc, doc2d7


def fill_stamp(kompas, doc, c, columns):
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        for col, txt in columns.items():
            stamp.Text(col).Str = txt
        stamp.Update()
        return
    except Exception:
        pass
    try:
        d2 = kompas.ActiveDocument2D()
        st = d2.GetStamp()
        st.ksOpenStamp()
        for col, txt in columns.items():
            st.ksColumnNumber(col)
            itp = kompas.GetParamStruct(c.ko_TextItemParam)
            itp.Init()
            itp.s = txt
            st.ksTextLine(itp)
        st.ksCloseStamp()
    except Exception:
        warn("штамп (заполни графы руками)")


def stamp_cols(scale_txt):
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: scale_txt,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


def put_dims(api7, c, view, dims):
    O.put_dims(api7, c, view, dims, warn, scale=SCALE)


def make_view(kompas, c, d2, x, y, name, number):
    vp = kompas.GetParamStruct(c.ko_ViewParam)
    vp.Init()
    vp.x, vp.y = x, y
    vp.scale_ = SCALE
    vp.angle = 0
    vp.name = name
    d2.ksCreateSheetView(vp, number)


def make_tools(kompas, api7, c, d2, doc2d7):
    """инструменты оформления для текущего вида; None — если не завелись (тогда всё рисуется линиями)."""
    try:
        return O.Tools(kompas, api7, c, d2, doc2d7.ViewsAndLayersManager.Views.ActiveView, warn, None, scale=SCALE)
    except Exception:
        warn("инструменты оформления — " + traceback.format_exc().splitlines()[-1])
        return None


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = new_drawing(app, api7, c, a3=True)
    d2 = kompas.ActiveDocument2D()

    for number, (x, y, name, func, extra) in enumerate((
            (FX, FY, "Разрез", front_view, None),
            (LX, LY, "Вид слева", left_view, None),
            (TX, TY, "Вид сверху", top_view, top_leaders)), start=1):
        try:
            make_view(kompas, c, d2, x, y, name, number)
            T = make_tools(kompas, api7, c, d2, doc2d7)
            dims = func(d2, T)
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        if extra:
            try:
                extra(d2, T)
            except Exception:
                warn("выноски на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
        try:
            put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims)
        except Exception:
            warn("размеры на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))

    fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))
    if SPEC_ROUGH:
        O.spec_rough(api7, doc, SPEC_ROUGH, warn, add_sign=False)
    if TT:
        O.tech_demand(api7, doc, TT, warn, numbered=len(TT) > 1)

    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение чертежа (закрой старый файл и запусти ещё раз, или сохрани руками)")


def iso_axes(d2, x0=ISO_X, y0=ISO_Y, lengths=(AXIS_X, AXIS_Y, AXIS_Z)):
    d2.ksOpenView(0)
    for label, ang, length in (("z", 90.0, lengths[2]), ("x", 210.0, lengths[0]), ("y", 330.0, lengths[1])):
        a = math.radians(ang)
        ex, ey = x0 + length * math.cos(a), y0 + length * math.sin(a)
        d2.ksLineSeg(x0, y0, ex, ey, 2)
        tx = x0 + (length + 4) * math.cos(a) - 1.5
        ty = y0 + (length + 4) * math.sin(a) - 2.5
        d2.ksText(tx, ty, 0, AXIS_TEXT_H, 1, 0, label)


def make_iso(kompas, app, api7, c, model=MODEL_PATH, path=ISO_PATH, source="korpus.py",
             x0=ISO_X, y0=ISO_Y, lengths=(AXIS_X, AXIS_Y, AXIS_Z), stamp=None):
    """лист А4 с изометрией модели и осями x, y, z. stamp(doc) — своё заполнение штампа (для сборки)."""
    print("2) аксонометрия...")
    if not os.path.exists(model):
        warn("нет модели {} — сначала запусти {}".format(model, source))
        return
    doc, doc2d7 = new_drawing(app, api7, c)

    try:
        v = doc2d7.ViewsAndLayersManager.Views.Add(const(c, ["vt_Arbitrary"]))
        av = api7.IAssociationView(v)
        av.SourceFileName = model
        av.ProjectionName = "#Изометрия XYZ"
        try:
            av.HiddenLinesVisible = False
            av.TangentEdgesVisible = True
        except Exception:
            pass
        v.X, v.Y = x0, y0
        v.Scale = ISO_SCALE
        v.Name = "Изометрия"
        v.Update()
    except Exception:
        try:
            d2 = kompas.ActiveDocument2D()
            ap = kompas.GetParamStruct(c.ko_AssociationViewParam)
            ap.Init()
            ap.fileName = model
            ap.projectionName = "#Изометрия XYZ"
            ap.hiddenLinesShow = False
            ap.tangentEdgesShow = True
            vp = ap.GetViewParam()
            vp.Init()
            vp.x, vp.y = x0, y0
            vp.scale_ = ISO_SCALE
            vp.name = "Изометрия"
            d2.ksCreateSheetArbitraryView(ap, 0)
        except Exception:
            warn("ассоциативный вид изометрии — " + traceback.format_exc().splitlines()[-1])

    try:
        iso_axes(kompas.ActiveDocument2D(), x0, y0, lengths)
    except Exception:
        warn("оси x, y, z — " + traceback.format_exc().splitlines()[-1])

    if stamp is not None:
        stamp(doc)
    else:
        fill_stamp(kompas, doc, c, stamp_cols(SCALE_ISO_TXT))

    try:
        doc.SaveAs(path)
        print("  сохранено:", path)
    except Exception:
        warn("сохранение аксонометрии (закрой старый файл и запусти ещё раз, или сохрани руками)")


def main():
    print("материал в скрипте:", MATERIAL)
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = connect()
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
