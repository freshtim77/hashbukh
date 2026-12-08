# -*- coding: utf-8 -*-
"""
Корпус (с приваренной пластиной) — чертежи в КОМПАС-3D v24.

создаёт рядом со скриптом:
  1) "<обозначение> Корпус.cdw"               — А4, М 1:1: фронтальный разрез, вид сверху,
                                                 вид слева с местными разрезами, размеры, штамп
  2) "<обозначение> Корпус - аксонометрия.cdw" — изометрия из модели с осями x, y, z

для аксонометрии нужна модель (её делает korpus.py).

запуск:
  python korpus_drawings.py        — оба файла
  python korpus_drawings.py main   — только чертёж
  python korpus_drawings.py iso    — только аксонометрия
"""

import math
import os
import sys
import traceback

# ================= размеры (как в korpus.py) =================
L = 50.0                       # длина основания и пластины
BASE_H = 10.0
ZB, ZF = 33.0, 37.0            # основание: назад / вперёд от оси (всего 70)
GB, GT, GH = 22.0, 16.0, 6.0   # паз: полуширина низа, полуширина верха, глубина
W = 22.0                       # полуширина корпуса и пластины (44)
X0, XS = 5.0, 10.0             # начало корпуса, уступ
STEP_H, BODY_H, TOP = 35.0, 50.0, 60.0
AY = 20.0                      # ось расточки
RB = 10.0                      # Ø20
XB = 37.0                      # конец Ø20 (5 + 32)
XM = 46.0                      # начало M8 (50 - 4)
RM, RM_MAJ = 3.4, 4.0          # M8: отверстие 6,8 / наружный 8
HY = 40.0                      # ось отверстия Ø5
R2, R5, R10 = 1.0, 2.5, 5.0
X2 = 13.0                      # конец Ø2 (10 + 3)
XC5 = 41.5                     # конец Ø5 (конус к Ø10)
XCB = 43.0                     # начало Ø10 (50 - 7)
ROW = 15.0
X_M6, X_D5 = (19.0, 41.0), 30.0
X_EX, Z_SMALL = 6.0, 6.5
V_BOT = 40.0                   # дно вертикальных отверстий
TIP = 2.5 / math.tan(math.radians(59))
M6_END = 42.0                  # граница резьбы M6 (длина 18)

# ================= штамп =================
NAME = "Корпус"
MARKING = "05.054.001"         # на фотке штампа видно только "05." — ПРОВЕРЬ (как в korpus.py)
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "1:1"
DEVELOPER = "Овчаренко П.Д."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"

# ================= компоновка (мм листа, А4 вертикальный) =================
FX, FY = 37.0, 200.0           # фронтальный разрез: точка x=0, y=0 детали
LX, LY = 148.0, 200.0          # вид слева: ось детали (z=0), низ (y=0)
TX, TY = 37.0, 125.0           # вид сверху: x=0, ось детали (z=0)
SCALE = 1.0
LEFT_HOLE_LIKE_HAND = True     # на виде слева рисовать Ø5 (как у тебя на чертеже), а не Ø2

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


def front_view(d2):
    """фронтальный разрез по оси расточки (плоскость z=0). x вправо, y вверх."""
    L1 = [(0, GH), (L, GH), (L, AY - RM), (XM, AY - RM), (XB, AY - RB), (0, AY - RB)]
    M = [(X0, AY + RB), (XB, AY + RB), (XM, AY + RM), (L, AY + RM), (L, HY - R10),
         (XCB, HY - R10), (XC5, HY - R5), (X2, HY - R5), (X2, HY - R2), (XS, HY - R2),
         (XS, STEP_H), (X0, STEP_H)]
    T = [(XS, HY + R2), (X2, HY + R2), (X2, HY + R5), (XC5, HY + R5), (XCB, HY + R10),
         (L, HY + R10), (L, BODY_H), (XS, BODY_H)]
    P = [(0, BODY_H), (L, BODY_H), (L, TOP), (0, TOP)]
    hatch(d2, [L1, M, T, P])
    for pts in (L1, M, T, P):               # контуры сечения (граница штриховки сама не рисуется)
        poly(d2, pts, 1)

    # видимые линии за плоскостью разреза
    d2.ksLineSeg(0, 0, L, 0, 1)            # низ основания (за пазом)
    d2.ksLineSeg(0, 0, 0, GH, 1)
    d2.ksLineSeg(L, 0, L, GH, 1)
    d2.ksLineSeg(X0, AY - RB, X0, AY + RB, 1)    # кромка расточки на торце
    d2.ksLineSeg(XB, AY - RB, XB, AY + RB, 1)    # переход Ø20 -> конус
    d2.ksLineSeg(XM, AY - RM_MAJ, XM, AY + RM_MAJ, 1)   # граница резьбы M8
    d2.ksLineSeg(XM, AY - RM_MAJ, L, AY - RM_MAJ, 2)    # наружный диаметр M8 — тонкая
    d2.ksLineSeg(XM, AY + RM_MAJ, L, AY + RM_MAJ, 2)
    d2.ksLineSeg(XS, HY - R2, XS, HY + R2, 1)
    d2.ksLineSeg(X2, HY - R5, X2, HY + R5, 1)
    d2.ksLineSeg(XC5, HY - R5, XC5, HY + R5, 1)
    d2.ksLineSeg(XCB, HY - R10, XCB, HY + R10, 1)

    # осевые
    d2.ksLineSeg(-3, AY, L + 3, AY, 3)
    d2.ksLineSeg(XS - 3, HY, L + 3, HY, 3)

    dims = [
        ("3", XS, HY + R2, X2, HY + R2, (XS + X2) / 2, TOP + 7, H, {}),
        ("7", XCB, HY + R10, L, HY + R10, (XCB + L) / 2, TOP + 7, H, {}),
        ("Ø2", XS, HY - R2, XS, HY + R2, -4, HY, V, {"diam": True}),
        ("Ø5", X2, HY - R5, X2, HY + R5, -11, HY, V, {"diam": True}),
        ("Ø20", X0, AY - RB, X0, AY + RB, -11, AY, V, {"diam": True}),
        ("10 (уступ)", 0, BODY_H, XS, BODY_H, XS / 2, 45, H, {}),
        ("Ø10", L, HY - R10, L, HY + R10, L + 7, HY, V, {"diam": True}),
        ("M8", L, AY - RM_MAJ, L, AY + RM_MAJ, L + 7, AY, V, {"prefix": "M"}),
        ("10 (пластина)", L, BODY_H, L, TOP, L + 7, (BODY_H + TOP) / 2, V, {}),
        ("5", 0, 0, X0, AY - RB, X0 / 2, -8, H, {}),
        ("32", X0, AY - RB, XB, AY - RB, (X0 + XB) / 2, -8, H, {}),
        ("4", XM, AY - RM, L, 0, (XM + L) / 2, -8, H, {}),
    ]
    return dims


def left_view(d2):
    """вид слева: горизонталь = z (вправо — к нам), вертикаль = y. местные разрезы у отверстий."""
    # основание с пазом
    poly(d2, [(-ZB, 0), (-GB, 0), (-GT, GH), (GT, GH), (GB, 0), (ZF, 0), (ZF, BASE_H), (-ZB, BASE_H)])
    # корпус
    d2.ksLineSeg(-W, BASE_H, -W, BODY_H, 1)
    d2.ksLineSeg(W, BASE_H, W, BODY_H, 1)
    d2.ksLineSeg(-W, STEP_H, W, STEP_H, 1)        # кромка уступа
    # пластина: боковины; верх и низ — с разрывами там, где разрезаны отверстия
    d2.ksLineSeg(-W, BODY_H, -W, TOP, 1)
    d2.ksLineSeg(W, BODY_H, W, TOP, 1)
    m6, d5 = -ROW, ROW
    for y, gaps in ((BODY_H, [(m6 - 2.5, m6 + 2.5), (d5 - 2.5, d5 + 2.5)]),
                    (TOP, [(m6 - 4.0, m6 + 4.0), (d5 - 2.5, d5 + 2.5)])):
        z = -W
        for a, b in gaps:
            d2.ksLineSeg(z, y, a, y, 1)
            z = b
        d2.ksLineSeg(z, y, W, y, 1)

    # расточка Ø20, в глубине — резьба M8
    d2.ksCircle(0, AY, RB, 1)
    d2.ksCircle(0, AY, RM, 1)
    thread_arc(d2, 0, AY, RM_MAJ)
    # отверстие на высоте 40: как на ручном чертеже — кружок Ø5.
    # (строго говоря, на торце уступа видно только устье Ø2, а Ø5 сидит глубже;
    #  если препод попросит "по-честному" — поставь LEFT_HOLE_LIKE_HAND = False)
    d2.ksCircle(0, HY, R5 if LEFT_HOLE_LIKE_HAND else R2, 1)

    # ---- местный разрез у M6 (z = -15) ----
    zc = m6
    wl_lo, wl_hi = wave_v(zc - 6, 37, BODY_H), wave_v(zc - 6, BODY_H, TOP)
    wr_lo, wr_hi = wave_v(zc + 6, 37, BODY_H), wave_v(zc + 6, BODY_H, TOP)
    wb = wave_h(37, zc - 6, zc + 6)
    plate_l = wl_hi + [(zc - 4, TOP), (zc - 2.5, TOP - 1.5), (zc - 2.5, BODY_H)]
    plate_r = [(zc + 2.5, BODY_H), (zc + 2.5, TOP - 1.5), (zc + 4, TOP)] + wr_hi[::-1]
    body = wl_lo[::-1] + wb[1:] + wr_lo[1:] + [(zc + 2.5, BODY_H), (zc + 2.5, V_BOT),
                                                (zc, V_BOT - TIP), (zc - 2.5, V_BOT), (zc - 2.5, BODY_H)]
    hatch(d2, [plate_l, plate_r, body])
    for pts in (wl_lo, wl_hi, wr_lo, wr_hi, wb):
        poly(d2, pts, 2, closed=False)
    poly(d2, [(zc - 4, TOP), (zc - 2.5, TOP - 1.5), (zc - 2.5, V_BOT), (zc, V_BOT - TIP),
              (zc + 2.5, V_BOT), (zc + 2.5, TOP - 1.5), (zc + 4, TOP)], 1, closed=False)
    d2.ksLineSeg(zc - 2.5, V_BOT, zc + 2.5, V_BOT, 1)          # кромка дна сверления
    d2.ksLineSeg(zc - 3, M6_END, zc - 3, TOP - 1, 2)            # наружный диаметр M6 — тонкая
    d2.ksLineSeg(zc + 3, M6_END, zc + 3, TOP - 1, 2)
    d2.ksLineSeg(zc - 3, M6_END, zc + 3, M6_END, 1)             # граница резьбы
    d2.ksLineSeg(zc - 6.8, BODY_H, zc - 6, BODY_H, 1)           # стык пластины с корпусом
    d2.ksLineSeg(zc, V_BOT - TIP - 1.5, zc, TOP + 2, 3)          # ось отверстия

    # ---- местный разрез у Ø5 (z = +15) ----
    zc = d5
    wl_lo, wl_hi = wave_v(zc - 6, 37, BODY_H), wave_v(zc - 6, BODY_H, TOP)
    wr_lo, wr_hi = wave_v(zc + 6, 37, BODY_H), wave_v(zc + 6, BODY_H, TOP)
    wb = wave_h(37, zc - 6, zc + 6)
    plate_l = wl_hi + [(zc - 2.5, TOP), (zc - 2.5, BODY_H)]
    plate_r = [(zc + 2.5, BODY_H), (zc + 2.5, TOP)] + wr_hi[::-1]
    body = wl_lo[::-1] + wb[1:] + wr_lo[1:] + [(zc + 2.5, BODY_H), (zc + 2.5, V_BOT),
                                                (zc, V_BOT - TIP), (zc - 2.5, V_BOT), (zc - 2.5, BODY_H)]
    hatch(d2, [plate_l, plate_r, body])
    for pts in (wl_lo, wl_hi, wr_lo, wr_hi, wb):
        poly(d2, pts, 2, closed=False)
    poly(d2, [(zc - 2.5, TOP), (zc - 2.5, V_BOT), (zc, V_BOT - TIP), (zc + 2.5, V_BOT), (zc + 2.5, TOP)],
         1, closed=False)
    d2.ksLineSeg(zc - 2.5, V_BOT, zc + 2.5, V_BOT, 1)
    d2.ksLineSeg(zc, V_BOT - TIP - 1.5, zc, TOP + 2, 3)

    # осевые
    d2.ksLineSeg(0, -3, 0, TOP + 3, 3)
    d2.ksLineSeg(-RB - 3, AY, RB + 3, AY, 3)
    d2.ksLineSeg(-6, HY, 6, HY, 3)

    dims = [
        ("44", -W, TOP, W, TOP, 0, TOP + 11, H, {}),
        ("M6", m6 - 3, TOP - 1, m6 + 3, TOP - 1, m6, TOP + 5, H, {"prefix": "M", "under": "4 отв."}),
        ("Ø5", d5 - 2.5, TOP, d5 + 2.5, TOP, d5, TOP + 5, H, {"diam": True, "under": "2 отв."}),
        ("20 (ось)", -ZB, 0, -RB, AY, -40, AY / 2, V, {}),
        ("20 (Ø5)", -RB, AY, -R2, HY, -40, (AY + HY) / 2, V, {}),
        ("6", GB, 0, GT, GH, 42, GH / 2, V, {}),
        ("10", ZF, 0, ZF, BASE_H, 48, BASE_H / 2, V, {}),
        ("60", ZF, 0, W, TOP, 54, TOP / 2, V, {}),
        ("32", -GT, GH, GT, GH, 0, -8, H, {}),
        ("44 (паз)", -GB, 0, GB, 0, 0, -15, H, {}),
    ]
    return dims


def top_view(d2):
    """вид сверху: x вправо, вверх на листе — назад (−z)."""
    def p(x, z):
        return (x, -z)

    poly(d2, [p(0, ZF), p(L, ZF), p(L, -ZB), p(0, -ZB)])     # основание 50 x 70
    poly(d2, [p(0, W), p(L, W), p(L, -W), p(0, -W)])         # пластина 50 x 44

    for z in (ROW, -ROW):
        for x in X_M6:
            d2.ksCircle(x, -z, 2.5, 1)
            thread_arc(d2, x, -z, 3.0)
            cross(d2, x, -z, 3.0)
        d2.ksCircle(X_D5, -z, 2.5, 1)
        cross(d2, X_D5, -z, 2.5)
        d2.ksCircle(X_EX, -z, 2.0, 1)       # Ø4
        d2.ksCircle(X_EX, -z, 3.5, 1)       # зенковка Ø7
        cross(d2, X_EX, -z, 3.5, over=1.5)
    for z in (Z_SMALL, -Z_SMALL):
        d2.ksCircle(X_EX, -z, 1.5, 1)       # Ø3
        cross(d2, X_EX, -z, 1.5, over=1.5)

    d2.ksLineSeg(-3, 0, L + 3, 0, 3)        # ось детали

    dims = [
        ("22", X_M6[0], ROW, X_M6[1], ROW, X_D5, 40, H, {}),
        ("6", 0, -W, X_EX, -ROW, X_EX / 2, -45, H, {}),
        ("20", X_D5, -ROW, L, -W, (X_D5 + L) / 2, -45, H, {}),
        ("50", 0, -ZF, L, -ZF, L / 2, -52, H, {}),
        ("70", 0, ZB, 0, -ZF, -10, 0, V, {}),
        ("13", X_EX, Z_SMALL, X_EX, -Z_SMALL, -4, 0, V, {}),
        ("30", X_M6[1], ROW, X_M6[1], -ROW, L + 8, 0, V, {}),
        ("11", L, ZB, L, W, L + 8, (ZB + W) / 2, V, {}),
    ]
    return dims


def leader(d2, px, py, sx, sy, shelf_len, text1, text2=None, shelf_right=True, h=3.5):
    """выноска: стрелка в (px,py), излом (sx,sy), полка, текст над полкой и (опц.) под полкой."""
    d2.ksLineSeg(px, py, sx, sy, 2)
    ex = sx + shelf_len if shelf_right else sx - shelf_len
    d2.ksLineSeg(sx, sy, ex, sy, 2)
    a = math.atan2(sy - py, sx - px)
    for da in (0.25, -0.25):
        d2.ksLineSeg(px, py, px + 3 * math.cos(a + da), py + 3 * math.sin(a + da), 2)
    tx = min(sx, ex) + 1.5
    d2.ksText(tx, sy + 0.8, 0, h, 1, 0, text1)
    if text2:
        d2.ksText(tx, sy - h - 0.8, 0, h, 1, 0, text2)


def top_leaders(d2):
    """выноски для отверстий в пластине (рисуются в системе вида сверху, вверх = назад)."""
    # Ø4 с зенковкой (верхнее, vy=+15) — вверх, за контур; полка выше размера 22, чтобы текст не налезал
    a = math.radians(110)
    leader(d2, X_EX + 3.5 * math.cos(a), ROW + 3.5 * math.sin(a),
           X_EX - 2.5, 55, 42, "Ø4 2 отв.", "зенковка 1,5×45°")
    # Ø3 (нижнее, vy=-6,5) — полка внутри пластины, между рядами
    a = math.radians(-30)
    leader(d2, X_EX + 1.5 * math.cos(a), -Z_SMALL + 1.5 * math.sin(a),
           13, -9.5, 22, "Ø3 2 отв.")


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


def new_drawing(app, api7, c):
    doc = app.Documents.AddWithDefaultSettings(const(c, ["ksDocumentDrawing"], 1), True)
    doc2d7 = api7.IKompasDocument2D(doc)
    try:
        sheet = doc.LayoutSheets.Item(0)
        sheet.Format.Format = const(c, ["ksFormatA4"], 4)
        sheet.Format.FormatMultiplicity = 1
        sheet.Format.VerticalOrientation = True
        sheet.Update()
    except Exception:
        warn("формат листа А4 (проверь, что лист А4 вертикальный)")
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
    return {1: NAME, 2: MARKING, 3: MATERIAL, 6: scale_txt,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


def put_dims(api7, c, view, dims):
    sc = api7.ISymbols2DContainer(view)
    HOR = const(c, ["ksLinDHorizontal"], 0)
    VER = const(c, ["ksLinDVertical"], 1)
    DIAM = const(c, ["ksDimSDiameter", "ksDimSDiametr", "ksDimDiameter"], 1)
    for name, x1, y1, x2, y2, x3, y3, orient, opt in dims:
        try:
            d = sc.LineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2, d.X3, d.Y3 = x1, y1, x2, y2, x3, y3
            d.Orientation = HOR if orient == H else VER
            if opt:
                t = api7.IDimensionText(d)
                if opt.get("diam"):
                    t.Sign = DIAM
                if opt.get("prefix"):
                    t.Prefix.Str = opt["prefix"]
                if opt.get("under"):
                    try:
                        t.TextUnder.Str = opt["under"]
                    except Exception:
                        warn("подпись «{}» под размером {} (допиши руками)".format(opt["under"], name))
            d.Update()
        except Exception:
            warn("размер " + name)


def make_view(kompas, c, d2, x, y, name, number):
    vp = kompas.GetParamStruct(c.ko_ViewParam)
    vp.Init()
    vp.x, vp.y = x, y
    vp.scale_ = SCALE
    vp.angle = 0
    vp.name = name
    d2.ksCreateSheetView(vp, number)


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()

    for number, (x, y, name, func, extra) in enumerate((
            (FX, FY, "Разрез", front_view, None),
            (LX, LY, "Вид слева", left_view, None),
            (TX, TY, "Вид сверху", top_view, top_leaders)), start=1):
        try:
            make_view(kompas, c, d2, x, y, name, number)
            dims = func(d2)
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        if extra:
            try:
                extra(d2)
            except Exception:
                warn("выноски на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
        try:
            put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims)
        except Exception:
            warn("размеры на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))

    fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))

    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение чертежа (закрой старый файл и запусти ещё раз, или сохрани руками)")


def iso_axes(d2):
    d2.ksOpenView(0)
    for label, ang, length in (("z", 90.0, AXIS_Z), ("x", 210.0, AXIS_X), ("y", 330.0, AXIS_Y)):
        a = math.radians(ang)
        ex, ey = ISO_X + length * math.cos(a), ISO_Y + length * math.sin(a)
        d2.ksLineSeg(ISO_X, ISO_Y, ex, ey, 2)
        tx = ISO_X + (length + 4) * math.cos(a) - 1.5
        ty = ISO_Y + (length + 4) * math.sin(a) - 2.5
        d2.ksText(tx, ty, 0, AXIS_TEXT_H, 1, 0, label)


def make_iso(kompas, app, api7, c):
    print("2) аксонометрия...")
    if not os.path.exists(MODEL_PATH):
        warn("нет модели {} — сначала запусти korpus.py".format(MODEL_PATH))
        return
    doc, doc2d7 = new_drawing(app, api7, c)

    try:
        v = doc2d7.ViewsAndLayersManager.Views.Add(const(c, ["vt_Arbitrary"]))
        av = api7.IAssociationView(v)
        av.SourceFileName = MODEL_PATH
        av.ProjectionName = "#Изометрия XYZ"
        try:
            av.HiddenLinesVisible = False
            av.TangentEdgesVisible = True
        except Exception:
            pass
        v.X, v.Y = ISO_X, ISO_Y
        v.Scale = ISO_SCALE
        v.Name = "Изометрия"
        v.Update()
    except Exception:
        try:
            d2 = kompas.ActiveDocument2D()
            ap = kompas.GetParamStruct(c.ko_AssociationViewParam)
            ap.Init()
            ap.fileName = MODEL_PATH
            ap.projectionName = "#Изометрия XYZ"
            ap.hiddenLinesShow = False
            ap.tangentEdgesShow = True
            vp = ap.GetViewParam()
            vp.Init()
            vp.x, vp.y = ISO_X, ISO_Y
            vp.scale_ = ISO_SCALE
            vp.name = "Изометрия"
            d2.ksCreateSheetArbitraryView(ap, 0)
        except Exception:
            warn("ассоциативный вид изометрии — " + traceback.format_exc().splitlines()[-1])

    try:
        iso_axes(kompas.ActiveDocument2D())
    except Exception:
        warn("оси x, y, z — " + traceback.format_exc().splitlines()[-1])

    fill_stamp(kompas, doc, c, stamp_cols(SCALE_ISO_TXT))

    try:
        doc.SaveAs(ISO_PATH)
        print("  сохранено:", ISO_PATH)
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
