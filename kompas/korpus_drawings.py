# -*- coding: utf-8 -*-
"""
Корпус — чертежи в КОМПАС-3D v24.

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

пластина сверху — отдельная деталь, её чертёж делает plastina_drawings.py.
"""

import math
import os
import sys
import traceback

import oform7 as O
# обозначение и размеры отверстий под крепёж — одни на все скрипты, меняются в korpus.py
from korpus import CONE_X, M6_THREAD, MARKING, V_DEPTH

# ================= размеры (как в korpus.py) =================
L = 50.0                       # длина основания
BASE_H = 10.0
ZB, ZF = 35.0, 35.0            # основание симметрично оси: 13 + 44 + 13 = 70
GB, GT, GH = 22.0, 16.0, 6.0   # паз: полуширина низа, полуширина верха, глубина
W = 22.0                       # полуширина корпуса (44)
X0, XS = 5.0, 10.0             # дно выборки под зажим, начало верхней части корпуса
ZR = 10.0                      # выборка под зажим идёт от z=-22 до z=+10; правее (к нам) корпус
                               # заподлицо с торцом основания, x=0 (вертикаль от уступа к Ø20 на виде слева)
STEP_H, BODY_H = 35.0, 50.0
AY = 20.0                      # ось расточки
RB = 10.0                      # Ø20
XB = 37.0                      # конец Ø20 (5 + 32)
XK = CONE_X                    # конец конуса от сверла, дальше Ø8 до резьбы
XM = 46.0                      # начало M8 (50 - 4)
# резьба: тонкая линия — по наружному диаметру, основная — на 0,8 мм ближе к оси. по-настоящему там 0,6 у M8
# и 0,5 у M6, но ГОСТ 2.311 требует на листе не меньше 0,8 (и не больше шага), иначе линии сливаются
RM, RM_MAJ = 3.2, 4.0          # M8
R6, R6_MAJ = 2.2, 3.0          # M6
THREAD_TOL = ""                # поле допуска резьбы в отверстиях: на листе просто M6 и M8; нужно — поставь "-6H"
HY = 40.0                      # ось отверстия Ø5
R5, R10 = 2.5, 5.0             # Ø5 насквозь, Ø10 справа
RS, X2 = 1.0, 13.0             # сквозной поперёк паз 2x3: полуширина и дно (10 + 3)
XCB = 43.0                     # начало Ø10 (50 - 7)
XC5 = XCB - (R10 - R5)         # конец Ø5 (переход к Ø10 под 45°, как на листе)
ROW = 15.0
X_M6, X_D5 = (19.0, 41.0), 30.0
V_BOT = BODY_H - V_DEPTH        # дно вертикальных отверстий
TIP = 2.5 / math.tan(math.radians(59))      # конус от сверла Ø5
M6_END = BODY_H - M6_THREAD    # граница резьбы M6
CH6 = 1.0                      # фаска 1x45 на M6 (карандашная пометка на листе)
CUT_HALF = 5.3                 # полуширина местных разрезов у отверстий на виде слева

# ================= штамп =================
NAME = "Корпус"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "1:1"
DEVELOPER = "Овчаренко Т.Д."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"
MASS = "0,69"                  # кг, посчитано по размерам, плотность 7,85 г/см3
PIN_ROUGH = "Ra 1,6"           # отверстия Ø5: в них забивают штифты
BORE_ROUGH = "Ra 3,2"          # Ø20: в нём ходит зажим. 3,2 здесь и ниже — типовые, на листе их не было;
THREAD_ROUGH = "Ra 3,2"        # резьба M6; у M8 знака нет, как на листе. не нужен — поставь ""
BASE_ROUGH = "Ra 3,2"          # низ основания: на нём корпус стоит
SPEC_ROUGH = "Ra 6,3"          # остальные поверхности, правый верхний угол с «(√)». НА ЛИСТЕ КОРПУСА ЕГО НЕТ,
                               # взято с листа зажима; не нужно — поставь SPEC_ROUGH = ""
TT = ["Общие допуски по ГОСТ 30893.1: H14, h14, ±IT14/2.",      # типовой пункт, на листе его не было
      "Отверстия Ø5 обработать совместно с пластиной 04.054.004."]

# ================= компоновка (мм листа, А3 горизонтальный — как твой лист) =================
FX, FY = 90.0, 188.0           # фронтальный разрез: точка x=0, y=0 детали
LX, LY = 295.0, 188.0          # вид слева: ось детали (z=0), низ (y=0)
TX, TY = 90.0, 96.0            # вид сверху: x=0, ось детали (z=0)
SCALE = 1.0

ISO_X, ISO_Y = 95.0, 150.0     # привязка изометрии (начало координат модели), мм листа
ISO_SCALE = 1.0
SCALE_ISO_TXT = "1:1"
AXIS_Z, AXIS_X, AXIS_Y = 95.0, 70.0, 95.0
AXIS_TEXT_H = 5.0

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))

problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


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
    L1 = [(0, GH), (L, GH), (L, AY - RM), (XM, AY - RM), (XM, AY - RM_MAJ), (XK, AY - RM_MAJ), (XB, AY - RB), (0, AY - RB)]
    M = [(X0, AY + RB), (XB, AY + RB), (XK, AY + RM_MAJ), (XM, AY + RM_MAJ), (XM, AY + RM), (L, AY + RM), (L, HY - R10),
         (XCB, HY - R10), (XC5, HY - R5), (XS, HY - R5), (XS, STEP_H), (X0, STEP_H)]
    U = [(XS, HY + R5), (XC5, HY + R5), (XCB, HY + R10), (L, HY + R10), (L, BODY_H), (XS, BODY_H)]
    hatch(d2, [L1, M, U])
    for pts in (L1, M, U):               # контуры сечения (граница штриховки сама не рисуется)
        poly(d2, pts, 1)

    # видимые линии за плоскостью разреза
    d2.ksLineSeg(0, 0, L, 0, 1)            # низ основания (за пазом)
    d2.ksLineSeg(0, 0, 0, GH, 1)
    d2.ksLineSeg(L, 0, L, GH, 1)
    d2.ksLineSeg(X0, AY - RB, X0, AY + RB, 1)    # кромка расточки на дне выборки
    d2.ksLineSeg(XB, AY - RB, XB, AY + RB, 1)    # переход Ø20 -> конус
    d2.ksLineSeg(XK, AY - RM_MAJ, XK, AY + RM_MAJ, 1)   # конус -> Ø8
    d2.ksLineSeg(XM, AY - RM_MAJ, XM, AY + RM_MAJ, 1)   # граница резьбы M8
    d2.ksText(XM + 0.2, -10.5, 0, 5.0, 0.65, 0, "4")    # длина резьбы: КОМПАС сам уводит число из узкого зазора
    d2.ksLineSeg(XM, AY - RM_MAJ, L, AY - RM_MAJ, 2)    # наружный диаметр M8 — тонкая
    d2.ksLineSeg(XM, AY + RM_MAJ, L, AY + RM_MAJ, 2)
    d2.ksLineSeg(L, AY - RM, L, AY + RM, 1)      # край M8 на правом торце
    slot_front(d2)

    # осевые
    O.put_axis(T, d2, -3, AY, L + 3, AY)
    O.put_axis(T, d2, XS - 3, HY, L + 3, HY)

    d2.ksText(L + 11.2, HY - 3.85, 90, 5.0, 0.75, 0, "@2~10")       # числа к размерам Ø10 и M8
    d2.ksText(L + 11.2, AY - 2.6, 90, 5.0, 0.65, 0, "M8" + THREAD_TOL)

    # шероховатость: Ø20 — на его стенке
    if BORE_ROUGH:
        O.put_rough(T, d2, 11, AY - RB, BORE_ROUGH)

    return [
        # сверху: нижний ряд — паз, верхний — уступ и Ø10. переход Ø5-Ø10 (2,5x45) на листе не проставлен
        ("3", XS, HY + RS, X2, HY + RS, X2 + 1, BODY_H + 10, H, {}),
        ("7", XCB, HY + R10, L, HY + R10, (XCB + L) / 2, BODY_H + 20, H, {}),
        ("10 (уступ)", 0, BASE_H, XS, BODY_H, XS / 2, BODY_H + 20, H, {}),
        # слева
        # высота паза 2 — на виде слева, как на листе: второй раз её не ставят (ГОСТ 2.307)
        ("Ø5", XS, HY - R5, XS, HY + R5, -14, HY, V, {"diam": True}),
        ("Ø20", X0, AY - RB, X0, AY + RB, -12, AY, V, {"diam": True}),
        # справа: число вдоль размерной линии (ниже, через ksText: КОМПАС сам его из зазора уводит).
        # надписи на полках она на листе пометила вопросами
        ("Ø10", L, HY - R10, L, HY + R10, L + 12, HY, V, {"blank": True, "fit": True}),
        ("M8", L, AY - RM_MAJ, L, AY + RM_MAJ, L + 12, AY, V, {"blank": True, "fit": True}),
        # снизу
        ("5", 0, 0, X0, AY - RB, X0 / 2, -12, H, {}),
        ("32", X0, AY - RB, XB, AY - RB, (X0 + XB) / 2, -12, H, {}),
        ("4", XM, AY - RM_MAJ, L, 0, (XM + L) / 2, -12, H, {"fit": True, "blank": True}),      # число — между выносными, см. выше: справа его зачеркнули
    ]


def break_line(corners, amp=0.45, period=5.0, r=2.0):
    """линия обрыва одной волной вдоль ломаной corners: углы скруглены, волна не рвётся, концы — ровно в крайних точках."""
    path = [corners[0]]
    for (ax, ay), (bx, by), (cx, cy) in zip(corners, corners[1:], corners[2:]):
        u, v = math.hypot(ax - bx, ay - by), math.hypot(cx - bx, cy - by)
        p, q = ((ax - bx) / u, (ay - by) / u), ((cx - bx) / v, (cy - by) / v)      # из угла назад и вперёд
        for i in range(13):                                                       # четверть окружности
            t = math.radians(90.0 * i / 12)
            k1, k2 = r * (1 - math.sin(t)), r * (1 - math.cos(t))
            path.append((bx + p[0] * k1 + q[0] * k2, by + p[1] * k1 + q[1] * k2))
    path.append(corners[-1])
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])]
    total = sum(seg)
    waves, n = max(1, round(total / period)), max(8, int(total / 0.35))
    res, i, done = [], 0, 0.0
    for k in range(n + 1):
        s = total * k / n
        while i < len(seg) - 1 and s > done + seg[i]:
            done += seg[i]
            i += 1
        (x1, y1), (x2, y2), ln = path[i], path[i + 1], seg[i]
        t, off = (s - done) / ln, amp * math.sin(2 * math.pi * waves * k / n)
        res.append((x1 + (x2 - x1) * t - (y2 - y1) / ln * off, y1 + (y2 - y1) * t + (x2 - x1) / ln * off))
    return res


def crossings(line, y):
    """где линия обрыва проходит на высоте y (слева направо)."""
    return sorted(x1 + (x2 - x1) * (y - y1) / (y2 - y1) for (x1, y1), (x2, y2) in zip(line, line[1:])
                  if (y1 - y) * (y2 - y) <= 0 and y1 != y2)


def cut_border(zc):
    """граница местного разреза вокруг вертикального отверстия (ось z=zc): вниз, вдоль y=37 и снова вверх.
    до контура корпуса остаётся больше 1 мм, чтобы линии не сливались."""
    return break_line([(zc - CUT_HALF, BODY_H), (zc - CUT_HALF, 37), (zc + CUT_HALF, 37), (zc + CUT_HALF, BODY_H)])


def local_cut(d2, zc, hole):
    """местный разрез вокруг вертикального отверстия (ось z=zc). hole — контур отверстия справа налево."""
    border = cut_border(zc)
    hatch(d2, [border + hole])
    poly(d2, border, 2, closed=False)
    poly(d2, hole, 1, closed=False)


def m6_hole(c):
    """контур отверстия M6 с фаской на оси c, справа налево."""
    r, tip = R6, TIP * R6 / 2.5
    return [(c + r + CH6, BODY_H), (c + r, BODY_H - CH6), (c + r, V_BOT), (c, V_BOT - tip), (c - r, V_BOT),
            (c - r, BODY_H - CH6), (c - r - CH6, BODY_H)]


def d5_hole(c):
    """контур отверстия Ø5 под штифт на оси c, справа налево."""
    return [(c + 2.5, BODY_H), (c + 2.5, V_BOT), (c, V_BOT - TIP), (c - 2.5, V_BOT), (c - 2.5, BODY_H)]


def m6_lines(d2, c):
    """видимые кромки и резьба внутри отверстия M6 на оси c."""
    r, top = R6_MAJ, BODY_H - (R6 + CH6 - R6_MAJ)               # тонкая линия — до скоса фаски
    d2.ksLineSeg(c - R6, BODY_H - CH6, c + R6, BODY_H - CH6, 1)
    d2.ksLineSeg(c - R6, V_BOT, c + R6, V_BOT, 1)               # кромка дна сверления
    d2.ksLineSeg(c - r, M6_END, c - r, top, 2)                  # наружный диаметр M6 — тонкая
    d2.ksLineSeg(c + r, M6_END, c + r, top, 2)
    d2.ksLineSeg(c - r, M6_END, c + r, M6_END, 1)               # граница резьбы


def rough_below(T, d2, px, py, x, y, value):
    """шероховатость поверхности, которая смотрит вниз: стрелка в (px, py), знак на полке от (x, y) влево
    (ГОСТ 2.309, черт. 19)."""
    def manual():
        a = math.atan2(y - py, x - px)
        for da in (0.2, -0.2):                        # стрелка
            d2.ksLineSeg(px, py, px + 4 * math.cos(a + da), py + 4 * math.sin(a + da), 2)
        d2.ksLineSeg(px, py, x, y, 2)
        d2.ksLineSeg(x, y, x - 24.0, y, 2)
        O.line_rough(d2, x - 21.0, y, value)
    if T is None:
        manual()
    else:
        try:
            T.rough(x, y, value, leader_to=(px, py), manual_args=manual, shelf_right=False)
        except TypeError:                             # рядом лежит старый oform7.py: полку влево он не умеет
            manual()


def left_view(d2, T=None):
    """вид слева: горизонталь = z (вправо — к нам), вертикаль = y. местные разрезы у отверстий."""
    m6, d5 = -ROW, ROW
    y_m6, y_d5 = BODY_H + 13, BODY_H + 23             # размерные линии M6 и Ø5, как на листе: Ø5 выше
    # основание с пазом. между z=0 и z=22 линии на y=10 нет: там корпус заподлицо с торцом основания
    poly(d2, [(0, BASE_H), (-ZB, BASE_H), (-ZB, 0), (-GB, 0), (-GT, GH), (GT, GH), (GB, 0),
              (ZF, 0), (ZF, BASE_H), (W, BASE_H)], closed=False)
    d2.ksLineSeg(-W, BASE_H, -W, BODY_H, 1)
    d2.ksLineSeg(W, BASE_H, W, BODY_H, 1)
    d2.ksLineSeg(-W, STEP_H, W, STEP_H, 1)        # верх уступа
    d2.ksLineSeg(ZR, AY, ZR, STEP_H, 1)           # стенка выборки под зажим, касается Ø20
    d2.ksLineSeg(-W, BODY_H, W, BODY_H, 1)        # верх корпуса (над отверстиями видна дальняя стенка)
    # расточка Ø20, в глубине — резьба M8
    d2.ksCircle(0, AY, RB, 1)
    d2.ksCircle(0, AY, RM, 1)
    thread_arc(d2, 0, AY, RM_MAJ)
    # отверстие Ø5 и паз 2x3 на всю ширину корпуса (на местных разрезах паза нет — он ближе к нам)
    d2.ksCircle(0, HY, R5, 1)
    zh = math.sqrt(R5 ** 2 - RS ** 2)
    for y in (HY - RS, HY + RS):
        (z1, z2), (z3, z4) = [(q[0], q[-1]) for q in (crossings(cut_border(z), y) for z in (m6, d5))]
        for a, b in ((-W, z1), (z2, -zh), (zh, z3), (z4, W)):
            d2.ksLineSeg(a, y, b, y, 1)

    # местные разрезы: у резьбы M6 и у отверстия Ø5 под штифт
    local_cut(d2, m6, m6_hole(m6))
    m6_lines(d2, m6)
    O.put_axis(T, d2, m6, V_BOT - TIP - 1.5, m6, BODY_H + 3)
    r = 2.5
    local_cut(d2, d5, d5_hole(d5))
    d2.ksLineSeg(d5 - r, V_BOT, d5 + r, V_BOT, 1)               # кромка дна сверления
    O.put_axis(T, d2, d5, V_BOT - TIP - 1.5, d5, BODY_H + 3)

    # осевые
    O.put_axis(T, d2, 0, -4, 0, BODY_H + 2.5)
    O.put_axis(T, d2, -RB - 3, AY, RB + 3, AY)
    O.put_axis(T, d2, -5, HY, 5, HY)

    # шероховатость отверстия под штифт — на продолжении размерной линии Ø5: на стенке знаку нет места (ГОСТ 2.309, 2.1)
    if PIN_ROUGH:
        d2.ksLineSeg(W + 12.0, y_d5, W + 42.0, y_d5, 2)
        O.put_rough(T, d2, W + 18.0, y_d5, PIN_ROUGH)
    # M6: вся надпись прямо над отверстием, как на листе: «4 отв.» слева от выносных, M6 между ними, Ra справа.
    # шрифтом 5 она наезжает на выносные Ø5, поэтому 3,5 и своими линиями
    d2.ksLineSeg(m6 - R6_MAJ, y_m6, m6 - 14.5, y_m6, 2)
    d2.ksLineSeg(m6 + R6_MAJ, y_m6, m6 + (24.0 if THREAD_ROUGH else 10.0), y_m6, 2)
    d2.ksText(m6 - 14.0, y_m6 + 1.4, 0, 3.5, 1, 0, "4 отв. M6" + THREAD_TOL)
    if THREAD_ROUGH:
        x = m6 + 10.0
        d2.ksText(x + 4.6, y_m6 + 1.4, 0, 3.5, 1, 0, THREAD_ROUGH)
        for a, b, e, f in ((0, 0, -1.6, 2.8), (0, 0, 3.8, 6.5), (3.8, 6.5, 15.5, 6.5)):
            d2.ksLineSeg(x + a, y_m6 + b, x + e, y_m6 + f, 2)
    d2.ksLineSeg(-33, BODY_H, -33, BODY_H + 22, 2)     # фаска M6: надпись вдоль продолжения размерной линии
    d2.ksText(-35.3, BODY_H + 7.5, 90, 5.0, 1, 0, "1@4~45°")
    d2.ksText(-41.9, HY - 1.5, 90, 5.0, 0.6, 0, "2")  # высота паза: КОМПАС сам уводит число из узкого зазора
    O.put_radius(T, d2, 0, AY, RB, -45, (40.0, AY - 40.0))      # выборка под зажим, полка справа внизу
    if BASE_ROUGH:
        rough_below(T, d2, -30.0, 0, -37.0, -13.0, BASE_ROUGH)

    return [
        ("44", -W, BODY_H, W, BODY_H, 0, BODY_H + 34, H, {}),
        # глубины — размерными линиями от верхней плоскости: резьба, сверление; конус от сверла в глубину не входит
        ("4 отв. M6", m6 - R6_MAJ, BODY_H, m6 + R6_MAJ, BODY_H, m6, y_m6, H,
         {"fit": True, "blank": True}),                               # надпись — выше, своими линиями
        # слева по порядку листа: фаска, паз, резьба, сверление
        ("1x45 (фаска M6)", m6 - R6, BODY_H - CH6, -W, BODY_H, -33, BODY_H, V, {"fit": True, "blank": True}),
        ("2 (паз)", -W, HY - RS, -W, HY + RS, -41, HY, V, {"fit": True, "blank": True}),      # число — ниже, через ksText
        ("8 (резьба M6)", m6 - R6_MAJ, M6_END, -W, BODY_H, -52, BODY_H - M6_THREAD / 2, V, {"inside": True}),
        ("10 (сверление M6)", m6 - R6, V_BOT, -W, BODY_H, -61, BODY_H - V_DEPTH / 2, V, {}),
        ("Ø5", d5 - r, BODY_H, d5 + r, BODY_H, d5, y_d5, H,
         {"diam": True, "under": "2 отв.", "shelf": (W + 4.0, y_d5), "right": True}),
        ("10 (глубина Ø5)", d5 + r, V_BOT, W, BODY_H, 34, BODY_H - V_DEPTH / 2, V, {}),
        # слева — уступ, справа — цепочка 20+20, чтобы выносные не пересекали размерные линии
        ("35", -ZB, 0, -W, STEP_H, -46, STEP_H / 2, V, {}),
        ("20 (ось)", ZF, 0, RB + 3, AY, 66, AY / 2, V, {}),
        ("20 (Ø5)", RB + 3, AY, W, HY, 66, (AY + HY) / 2, V, {}),
        ("6", GB, 0, GT, GH, 44, GH / 2, V, {}),
        ("10", ZF, 0, ZF, BASE_H, 55, BASE_H / 2, V, {}),
        ("50", ZF, 0, W, BODY_H, 77, BODY_H / 2, V, {}),
        ("32", -GT, GH, GT, GH, 0, -14, H, {}),
        ("44 (паз)", -GB, 0, GB, 0, 0, -24, H, {}),
    ]


def base_top(d2):
    """основание сверху (вверх на листе — назад). общее для детали и сборки."""
    poly(d2, [(0, -ZF), (L, -ZF), (L, ZB), (0, ZB)])         # 50 x 70


def top_view(d2, T=None):
    """вид сверху: x вправо, вверх на листе — назад (−z)."""
    base_top(d2)
    # корпус: к нам он идёт от торца основания (x=0), сзади — от дна выборки под зажим (x=5)
    poly(d2, [(L, -W), (0, -W)], closed=False)
    poly(d2, [(0, -ZR), (X0, -ZR), (X0, W), (L, W)], closed=False)
    d2.ksLineSeg(XS, -W, XS, W, 1)                            # верхняя часть корпуса начинается с x=10
    for vy in (ROW, -ROW):
        for x in X_M6:                                        # M6: фаску на виде с торца не показывают (ГОСТ 2.311)
            d2.ksCircle(x, vy, R6, 1)
            thread_arc(d2, x, vy, R6_MAJ)
            O.put_centre(T, d2, x, vy, 5.0)
        d2.ksCircle(X_D5, vy, 2.5, 1)                         # Ø5 под штифт
        O.put_centre(T, d2, X_D5, vy, 4.5)
    O.put_axis(T, d2, -3, 0, L + 3, 0)      # ось детали
    return [
        ("11", X_M6[0], ROW, X_D5, ROW, (X_M6[0] + X_D5) / 2, ZB + 9, H, {}),
        ("22", X_M6[0], ROW, X_M6[1], ROW, X_D5, ZB + 18, H, {}),
        # 5 и 10 есть и на разрезе, но на листе они стоят на обоих видах. 12 с листа стёрт: край выборки задаёт R10
        ("5", 0, ZB, X0, W, X0 / 2, ZB + 9, H, {}),
        ("10", 0, -ZF, XS, -W, XS / 2, -ZF - 11, H, {"outside": True}),
        ("20", X_D5, -ROW, L, -ZF, (X_D5 + L) / 2, -ZF - 11, H, {}),
        ("50", 0, -ZF, L, -ZF, L / 2, -ZF - 21, H, {}),
        ("70", 0, ZB, 0, -ZF, -14, 0, V, {}),
        ("30", X_M6[1], ROW, X_M6[1], -ROW, L + 14, 0, V, {}),
    ]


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


def put_dims(api7, c, view, dims, scale=SCALE):
    O.put_dims(api7, c, view, dims, warn, scale=scale)


def make_view(kompas, c, d2, x, y, name, number, scale=SCALE):
    vp = kompas.GetParamStruct(c.ko_ViewParam)
    vp.Init()
    vp.x, vp.y = x, y
    vp.scale_ = scale
    vp.angle = 0
    vp.name = name
    d2.ksCreateSheetView(vp, number)


def make_tools(kompas, api7, c, d2, doc2d7, scale=SCALE):
    """инструменты оформления для текущего вида; None — если не завелись (тогда всё рисуется линиями)."""
    try:
        return O.Tools(kompas, api7, c, d2, doc2d7.ViewsAndLayersManager.Views.ActiveView, warn, None, scale=scale)
    except Exception:
        warn("инструменты оформления — " + traceback.format_exc().splitlines()[-1])
        return None


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = new_drawing(app, api7, c, a3=True)
    d2 = kompas.ActiveDocument2D()

    for number, (x, y, name, func) in enumerate((
            (FX, FY, "Разрез", front_view),
            (LX, LY, "Вид слева", left_view),
            (TX, TY, "Вид сверху", top_view)), start=1):
        try:
            make_view(kompas, c, d2, x, y, name, number)
            T = make_tools(kompas, api7, c, d2, doc2d7)
            dims = func(d2, T)
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        try:
            put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims)
        except Exception:
            warn("размеры на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))

    fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))
    if SPEC_ROUGH:
        O.spec_rough(api7, doc, SPEC_ROUGH, warn, add_sign=bool(PIN_ROUGH or BORE_ROUGH or THREAD_ROUGH or BASE_ROUGH))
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
             x0=ISO_X, y0=ISO_Y, lengths=(AXIS_X, AXIS_Y, AXIS_Z), stamp=None, scale=ISO_SCALE):
    """лист А4 с изометрией модели и осями x, y, z. stamp(doc) — своё заполнение штампа (для сборки и пластины)."""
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
        v.Scale = scale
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
            vp.scale_ = scale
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
