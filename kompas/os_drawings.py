# -*- coding: utf-8 -*-
"""
Ось АБВ.15 — чертежи в КОМПАС-3D v24 (по оригинальному чертежу).

создаёт рядом со скриптом:
  1) "АБВ.15 Ось.cdw"                — А3, М 1:1: разрез, вид А, схема цементации,
                                       все размеры, допуски, базы, шероховатость, тех. требования, штамп
  2) "АБВ.15 Ось - аксонометрия.cdw" — изометрия из модели с осями x, y, z (нужна модель от os_model.py)

нужны рядом: os_geom.py, korpus_drawings.py (подключение/штамп) и vtulka_drawings.py + vtulka_geom.py
(оттуда берутся готовые значки: стрелки, выноски, шероховатость, рамки допусков).

запуск:
  python os_drawings.py        — оба файла
  python os_drawings.py main   — только чертёж
  python os_drawings.py iso    — только аксонометрия

старые обозначения оригинала переведены в нынешние:
  80С5(-0,4) -> 80-0,4;  29,7С4(-0,14) -> 29,7-0,14;  Ø26С1(-0,014) -> Ø26-0,014;
  Ø20Н1 -> Ø20+0,012/+0,002;  Ø20П1 -> Ø20+0,006/-0,003;  «√2,5» -> Ra2,5, «√0,63» -> Ra0,63;
  «Вид А» -> «А» (ГОСТ 2.305-2008); фаски «1 / 30°» и «1,5 / 30°» — линейный + угловой размер, как в оригинале.
"""

import math
import os
import sys
import traceback

import korpus_drawings as K
import os_geom as G
import vtulka_drawings as V

NAME = "Ось"
MARKING = "АБВ.15"
MATERIAL = "13Х3НВМ2Ф"     # см. os_model.py: в копии ВТ20, но это сталь (масса, цементация, магн. контроль)
MASS = "0,13"
SCALE_TXT = "1:1"
DEVELOPER, GROUP = K.DEVELOPER, K.GROUP
CHECKER = "Фирсин А.О."   # преподаватель по дисциплине

# компоновка листа А3 (мм листа) — как на оригинале
MX, MY = 100.0, 222.0      # разрез: левый торец фланца на оси
AX, AY = 80.0, 85.0        # вид А: ось детали
CX, CY = 262.0, 222.0      # схема цементации: левый торец фланца на оси
H_TXT = V.H_TXT
H_DEV = 2.2

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))
ISO_X, ISO_Y, ISO_SCALE, ISO_SCALE_TXT = 105.0, 165.0, 2.0, "2:1"
AXIS_LEN = 85.0

poly, warn, problems = K.poly, K.warn, K.problems
H, Vd = K.H, K.V
text, tlen, arrow, leader, rough = V.text, V.tlen, V.arrow, V.leader, V.rough
tol_frame, runout_sym, position_sym, box_rot = V.tol_frame, V.runout_sym, V.position_sym, V.box_rot

NOTES = [
    "1. Штамповка III группы по ТУ01.1048. КИМ не менее 0,4.",
    "2. Неуказанные предельные отклонения размеров",
    "    необрабатываемых поверхностей по ОСТ1.41187-78 кл.5.",
    "3. HRCэ 36,5...44,5, кроме места, обозначенного особо.",
    "    Группа контроля 3-2Ц.",
    "4. *Проверить обработкой.",
    "5. Контроль магнитопорошковый.",
    "6. Покрытие Хим. Фос. унив. гфж.",
    "7. Остальные ТТ по 156.180.000 ТУ.",
    "8. Паспорт.",
]


# ---------------------------------------------------------------------------
# свои мелочи (остальное — из vtulka_drawings)
def draw_el(d2, e, style=1):
    if e[0] == "line":
        d2.ksLineSeg(e[1][0], e[1][1], e[2][0], e[2][1], style)
        return
    _, c, r, p1, p2, ccw = e
    pm = G.arc_mid(c, r, p1, p2, ccw)
    d2.ksArcBy3Points(p1[0], p1[1], pm[0], pm[1], p2[0], p2[1], style)


def mirror(el):
    out = []
    for e in el:
        if e[0] == "line":
            out.append(("line", (e[1][0], -e[1][1]), (e[2][0], -e[2][1])))
        else:
            _, c, r, p1, p2, ccw = e
            out.append(("arc", (c[0], -c[1]), r, (p1[0], -p1[1]), (p2[0], -p2[1]), not ccw))
    return out


def el_mid(e):
    if e[0] == "line":
        return ((e[1][0] + e[2][0]) / 2, (e[1][1] + e[2][1]) / 2)
    return G.arc_mid(e[1], e[2], e[3], e[4], e[5])


def filled(d2, pts):
    try:
        d2.ksHatch(0, 0, 0.2, 0, 0, 0)
        poly(d2, pts, 2)
        d2.ksEndObj()
    except Exception:
        pass
    poly(d2, pts, 2)


def dot(d2, x, y, r=0.6):
    filled(d2, [(x + r * math.cos(a * math.pi / 4), y + r * math.sin(a * math.pi / 4)) for a in range(8)])


def datum_down(d2, x, y, letter, stem=10.0, h=H_TXT):
    """база: зачернённый треугольник основанием на линии (x, y), вершиной вниз; ниже — рамка с буквой."""
    filled(d2, [(x - 2.0, y), (x + 2.0, y), (x, y - 3.5)])
    d2.ksLineSeg(x, y - 3.5, x, y - stem, 2)
    b = 6.0
    poly(d2, [(x - b / 2, y - stem), (x + b / 2, y - stem), (x + b / 2, y - stem - b), (x - b / 2, y - stem - b)], 2)
    text(d2, x - 1.3, y - stem - b + 1.2, letter, h)


def cyl_sym(d2, x, y, s=5.0):
    """значок цилиндричности: кружок и две наклонные параллельные."""
    cx, cy = x + s / 2, y + s / 2
    r = s * 0.27
    d2.ksCircle(cx, cy, r, 2)
    a = math.radians(60)
    ux, uy = math.cos(a), math.sin(a)
    ln = s * 0.45
    for off in (-r - 0.25, r + 0.25):
        ox, oy = off * math.sin(a), -off * math.cos(a)
        d2.ksLineSeg(cx + ox - ln * ux, cy + oy - ln * uy, cx + ox + ln * ux, cy + oy + ln * uy, 2)


def dev_text(d2, x, y, base, hi, lo, ang=0.0, h=H_TXT, hd=H_DEV):
    """размерное число с отклонениями мелким шрифтом (верхнее над нижним)."""
    a = math.radians(ang)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    text(d2, x, y, base, h, ang)
    s = tlen(base, h) + 0.4
    for val, t in ((hi, h * 0.55), (lo, -0.5)):
        if val:
            text(d2, x + s * ux + t * nx, y + s * uy + t * ny, val, hd, ang)


def arc_dim(d2, c, r, a1, a2, label, tx, ty):
    """угловой размер дугой с центром c от a1 до a2 (градусы, a1 < a2), стрелки на концах."""
    p = [(c[0] + r * math.cos(math.radians(a)), c[1] + r * math.sin(math.radians(a))) for a in (a1, (a1 + a2) / 2, a2)]
    d2.ksArcBy3Points(p[0][0], p[0][1], p[1][0], p[1][1], p[2][0], p[2][1], 2)
    arrow(d2, p[0][0], p[0][1], a1 - 90, ln=2.5, w=0.8)
    arrow(d2, p[2][0], p[2][1], a2 + 90, ln=2.5, w=0.8)
    text(d2, tx, ty, label)


def small_dim_h(d2, x1, x2, y, label, tx, x_from, x_to):
    """короткий горизонтальный размер, стрелки снаружи, линия от x_from до x_to."""
    d2.ksLineSeg(x_from, y, x_to, y, 2)
    arrow(d2, x1, y, 0)
    arrow(d2, x2, y, 180)
    text(d2, tx, y + 0.8, label)


def rough_forged(d2, x, y, ang=0.0, h=2.5):
    """знак «поверхность без удаления слоя» (√ с кружком), остриё в (x, y)."""
    k = h / 2.5
    loc = [(0, 0), (-1.6 * k, 2.8 * k), (3.5 * k, 6.1 * k)]
    p = [(x + a, y + b) for a, b in (V.rot(px, py, ang) for px, py in loc)]
    d2.ksLineSeg(p[1][0], p[1][1], p[0][0], p[0][1], 2)
    d2.ksLineSeg(p[0][0], p[0][1], p[2][0], p[2][1], 2)
    c = V.rot(0.25 * k, 2.6 * k, ang)
    d2.ksCircle(x + c[0], y + c[1], 0.95 * k, 2)


def thick_dashdot(d2, x1, y1, x2, y2):
    """утолщённая штрихпунктирная (зона цементации); если стиля нет — обычная осевая."""
    try:
        d2.ksLineSeg(x1, y1, x2, y2, 10)
    except Exception:
        d2.ksLineSeg(x1, y1, x2, y2, 3)


# ---------------------------------------------------------------------------
def section_body(d2, lower=True):
    """контур разреза (через отверстия Ø9) со штриховкой; lower=False — только верхняя половина."""
    up = G.check(G.profile(G.HOLE_V - G.D_HOLE / 2))
    ear = [(0.0, G.HOLE_V + G.D_HOLE / 2), (G.FL, G.HOLE_V + G.D_HOLE / 2),
           (G.FL, G.HOLE_V + G.R_EAR), (0.0, G.HOLE_V + G.R_EAR)]
    parts = [(up, ear)]
    if lower:
        parts.append((mirror(up), [(x, -y) for x, y in ear]))
    K.hatch(d2, [p for el, e in parts for p in (G.points(el, 8), e)], angle=45, step=1.5)
    for el, e in parts:
        for x in el:
            draw_el(d2, x)
        poly(d2, e, 1)
    # кромки внутри отверстия, видимые за плоскостью разреза
    lo = -1 if lower else 0
    for x, r in ((0.0, G.R_OPEN_CH), (G.CH_IN, G.R_OPEN), (G.X_OPEN, G.R_OPEN),
                 (G.X_CAV, G.R_IN), (G.L - G.CH_IN, G.R_IN), (G.L, G.R_IN_CH)):
        d2.ksLineSeg(x, lo * r, x, r, 1)
    # граница зон Ø20 (18±2 от торца)
    for sg in ((1, -1) if lower else (1,)):
        d2.ksLineSeg(G.X_ZONE, sg * G.R_IN, G.X_ZONE, sg * G.R_SH, 2)
    # оси
    d2.ksLineSeg(-6.0, 0, G.L + 6.0, 0, 3)
    for sg in ((1, -1) if lower else (1,)):
        d2.ksLineSeg(-3.0, sg * G.HOLE_V, G.FL + 3.0, sg * G.HOLE_V, 3)
    return up


def main_view(d2):
    """разрез по оси через отверстия Ø9 (x — вдоль оси от левого торца, r — вверх)."""
    up = section_body(d2)
    R_HO_LO, R_HO_HI = G.HOLE_V - G.D_HOLE / 2, G.HOLE_V + G.D_HOLE / 2

    # ---- слева: Ø9 (на полке), Ø42 в рамке, база Б, вид А ----
    for y in (R_HO_LO, R_HO_HI):
        d2.ksLineSeg(0.0, y, -58.0, y, 2)
    d2.ksLineSeg(-55.0, R_HO_LO, -55.0, 46.0, 2)
    arrow(d2, -55.0, R_HO_LO, -90)
    arrow(d2, -55.0, R_HO_HI, 90)
    d2.ksLineSeg(-55.0, 46.0, -22.0, 46.0, 2)
    text(d2, -54.0, 46.8, "Ø9")
    text(d2, -54.0, 40.5, "2 отв.")
    tol_frame(d2, -41.0, 39.0, position_sym, ["0,2", "Б"])
    rough(d2, -30.0, R_HO_HI, "Rz40")

    for sg in (1, -1):
        d2.ksLineSeg(-3.0, sg * G.HOLE_V, -51.0, sg * G.HOLE_V, 2)
    d2.ksLineSeg(-48.0, -G.HOLE_V, -48.0, G.HOLE_V, 2)
    arrow(d2, -48.0, G.HOLE_V, 90)
    arrow(d2, -48.0, -G.HOLE_V, -90)
    ln = tlen("Ø42")
    text(d2, -49.0, -ln / 2, "Ø42", H_TXT, 90)
    box_rot(d2, -48.4, -ln / 2 - 0.8, ln + 1.6, H_TXT + 1.4, 90)

    datum_down(d2, -37.0, -G.R_HUB, "Б", stem=25.0)

    d2.ksLineSeg(-75.0, 4.0, -62.0, 4.0, 2)              # направление взгляда для вида А
    arrow(d2, -62.0, 4.0, 0, ln=5.0, w=1.6)
    text(d2, -74.0, 5.5, "А", 5.0)

    # ---- горловина слева: 1 и 2,5, угол фаски 30° ----
    small_dim_h(d2, 0.0, G.CH_IN, 4.5, "1", -9.0, -12.0, 5.0)
    small_dim_h(d2, 0.0, G.X_OPEN, -1.5, "2,5", -11.0, -13.0, 6.5)
    d2.ksLineSeg(0.0, -G.R_OPEN, -12.0, -G.R_OPEN, 2)
    a = math.radians(G.CH_ANG)
    d2.ksLineSeg(0.0, -G.R_OPEN_CH, G.CH_IN - 13 * math.cos(a), -G.R_OPEN - 13 * math.sin(a), 2)
    arc_dim(d2, (G.CH_IN, -G.R_OPEN), 10.0, 180.0, 180.0 + G.CH_ANG, "30°", -9.0, -19.5)

    # ---- выноски радиусов и фасок ----
    cav = [e for e in up if e[0] == "arc" and e[2] == G.R_CAVF]
    m1, m2 = el_mid(cav[1]), el_mid(cav[0])           # левый и правый R2
    d2.ksLineSeg(m1[0], m1[1], 10.0, 4.0, 2)
    arrow(d2, m1[0], m1[1], math.degrees(math.atan2(m1[1] - 4.0, m1[0] - 10.0)))
    d2.ksLineSeg(m2[0], m2[1], 20.0, 4.0, 2)
    arrow(d2, m2[0], m2[1], math.degrees(math.atan2(m2[1] - 4.0, m2[0] - 20.0)))
    d2.ksLineSeg(10.0, 4.0, 20.0, 4.0, 2)
    text(d2, 13.0, 4.8, "R2")

    fil_step = [e for e in up if e[0] == "arc" and e[2] == G.R_STEP][0]
    leader(d2, *el_mid(fil_step), 35.0, 28.0, ["R0,6-0,3"])
    fil_fl = [e for e in up if e[0] == "arc" and e[2] == G.R_FL][0]
    p = el_mid(fil_fl)
    leader(d2, p[0], -p[1], 12.0, -20.0, ["R1-0,5"])
    leader(d2, G.X_STEP - G.CH_STEP / 2, -(G.R_HUB - G.CH_STEP / 2), 30.0, -28.0, ["0,6×45°"], right=False)

    # ---- шероховатость ----
    rough(d2, 15.0, G.R_HUB, "Ra2,5")                     # Ø26
    rough(d2, 40.0, G.R_SH, "Ra0,63")                     # Ø20 (зона у уступа)
    rough(d2, 66.0, G.R_SH, "Ra0,63")                     # Ø20 (зона 18±2)
    d2.ksLineSeg(G.FL, -G.HOLE_V - G.R_EAR, G.FL, -70.0, 2)          # выносная правого торца фланца
    d2.ksLineSeg(G.X_STEP, -(G.R_HUB - G.CH_STEP), G.X_STEP, -58.0, 2)  # выносная торца уступа
    rough(d2, G.FL, -34.0, "Ra2,5", -90)                  # правый торец фланца
    rough(d2, G.X_STEP, -34.0, "Ra2,5", -90)              # торец уступа

    # ---- Ø20 (зона у уступа) через деталь, база Г ----
    xd = 57.0
    d2.ksLineSeg(xd, -G.R_SH, xd, 33.0, 2)
    arrow(d2, xd, G.R_SH, 90)
    arrow(d2, xd, -G.R_SH, -90)
    dev_text(d2, xd - 0.8, 12.0, "Ø20", "+0,012", "+0,002", 90)
    datum_down(d2, xd, -G.R_SH, "Г", stem=13.0)

    # ---- допуски формы и расположения ----
    tol_frame(d2, 46.0, -38.0, runout_sym, ["0,02", "Д"])
    tol_frame(d2, 46.0, -44.0, cyl_sym, ["0,006"])
    d2.ksLineSeg(46.0, -35.0, 44.0, -35.0, 2)
    d2.ksLineSeg(44.0, -35.0, 44.0, -G.R_SH, 2)
    arrow(d2, 44.0, -G.R_SH, 90)
    tol_frame(d2, 44.0, -58.0, runout_sym, ["0,02", "Г"])
    d2.ksLineSeg(44.0, -55.0, G.X_STEP, -55.0, 2)
    arrow(d2, G.X_STEP, -55.0, 180)
    tol_frame(d2, 12.0, -70.0, runout_sym, ["0,02", "Б"])
    d2.ksLineSeg(12.0, -67.0, G.FL, -67.0, 2)
    arrow(d2, G.FL, -67.0, 180)
    tol_frame(d2, 94.0, -30.0, runout_sym, ["0,02", "Б"])
    d2.ksLineSeg(99.0, -24.0, 99.0, -G.R_SH, 2)
    arrow(d2, 99.0, -G.R_SH, 90)
    datum_down(d2, 120.0, -G.R_SH, "Д", stem=24.0)

    # ---- правый конец: 1,5 и 30° (наружная фаска), 1 и 30° (внутренняя) ----
    x_ch = G.L - G.CH_OUT
    d2.ksLineSeg(x_ch, G.R_SH, x_ch, 29.0, 2)
    d2.ksLineSeg(G.L, G.R_OUT_CH, G.L, 29.0, 2)
    small_dim_h(d2, x_ch, G.L, 27.0, "1,5", 84.0, 72.0, 91.0)
    d2.ksLineSeg(x_ch, G.R_SH, 92.0, G.R_SH, 2)
    d2.ksLineSeg(G.L, G.R_OUT_CH, x_ch + 13 * math.cos(a), G.R_SH - 13 * math.sin(a), 2)
    arc_dim(d2, (x_ch, G.R_SH), 10.0, -G.CH_ANG, 0.0, "30°", 90.5, 1.0)

    x_ci = G.L - G.CH_IN
    small_dim_h(d2, x_ci, G.L, -3.4, "1", 85.5, 74.0, 90.0)
    d2.ksLineSeg(x_ci, -G.R_IN, 92.0, -G.R_IN, 2)
    d2.ksLineSeg(G.L, -G.R_IN_CH, x_ci + 13 * math.cos(a), -G.R_IN - 13 * math.sin(a), 2)
    arc_dim(d2, (x_ci, -G.R_IN), 10.0, -G.CH_ANG, 0.0, "30°", 90.5, -17.5)

    return [
        ("28", 0.0, G.HOLE_V + G.R_EAR, G.X_CAV, G.R_CAV - G.R_CAVF, 14.0, 42.0, H, {}),
        ("18", G.X_ZONE, G.R_SH, G.L, G.R_OUT_CH, 71.0, 38.0, H, {"suffix": "±2"}),
        ("3", 0.0, -(G.HOLE_V + G.R_EAR), G.FL, -(G.HOLE_V + G.R_EAR), 1.5, -48.0, H, {}),
        ("29,7", G.FL, -(G.HOLE_V + G.R_EAR), G.X_STEP, -(G.R_HUB - G.CH_STEP), 18.0, -48.0, H,
         {"dev": (None, "-0,14")}),
        ("80", 0.0, -(G.HOLE_V + G.R_EAR), G.L, -G.R_OUT_CH, 40.0, -78.0, H, {"dev": (None, "-0,4")}),
        ("Ø26", 5.0, G.R_HUB, 5.0, -G.R_HUB, -37.0, 0.0, Vd, {"diam": True, "dev": (None, "-0,014")}),
        ("Ø21", 10.0, G.R_CAV, 10.0, -G.R_CAV, -28.0, 0.0, Vd, {"diam": True}),
        ("Ø18", 2.0, G.R_OPEN, 2.0, -G.R_OPEN, -19.0, 0.0, Vd, {"diam": True}),
        ("Ø15", x_ci, G.R_IN, x_ci, -G.R_IN, 110.0, 0.0, Vd, {"diam": True}),
        ("Ø20", x_ch, G.R_SH, x_ch, -G.R_SH, 120.0, 0.0, Vd, {"diam": True, "dev": ("+0,006", "-0,003")}),
    ]


# ---------------------------------------------------------------------------
def view_a(d2):
    """вид А — фланец со стороны левого торца (u вправо, v вверх)."""
    el = G.check(G.flange_outline())
    for e in el:
        draw_el(d2, e)
    for r in (G.R_OPEN_CH, G.R_OPEN, G.R_IN):
        d2.ksCircle(0, 0, r, 1)
    for v in (G.HOLE_V, -G.HOLE_V):
        d2.ksCircle(0, v, G.D_HOLE / 2, 1)
        K.cross(d2, 0, v, G.D_HOLE / 2, over=2.0, style=3)
    sh = G.small_holes()
    for u, v in sh:
        d2.ksCircle(u, v, G.D_SMALL / 2, 1)
        K.cross(d2, u, v, G.D_SMALL / 2, over=1.5, style=3)
    d2.ksCircle(0, 0, G.R_SMALL, 3)                      # Ø32
    d2.ksLineSeg(0, -34.0, 0, 34.0, 3)
    d2.ksLineSeg(-21.0, 0, 21.0, 0, 3)
    text(d2, -1.8, 41.0, "А", 5.0)

    # ---- лыска 14,5-0,4* и её шероховатость ----
    d2.ksLineSeg(G.FLAT_U, el[0][2][1], G.FLAT_U, 38.0, 2)
    rough(d2, G.FLAT_U, 29.0, "Rz40*", -90)

    # ---- Ø32, R16,5, R9 ----
    V.diam_line(d2, G.R_SMALL, 125.0, "Ø32", 26.0, outside=True)
    a = math.radians(200.0)
    d2.ksLineSeg(0, 0, 30.0 * math.cos(a), 30.0 * math.sin(a), 2)
    arrow(d2, G.R_MID * math.cos(a), G.R_MID * math.sin(a), 200.0)
    lr = tlen("R16,5")
    b = math.radians(20.0)                                # текст читается слева направо
    text(d2, (19.0 + lr) * math.cos(a) - 0.9 * math.sin(b), (19.0 + lr) * math.sin(a) + 0.9 * math.cos(b),
         "R16,5", H_TXT, 20.0)
    cu = (0.0, G.HOLE_V)                                  # R9 — на верхнем ушке (внизу тесно)
    a = math.radians(135.0)
    pe = (cu[0] + G.R_EAR * math.cos(a), cu[1] + G.R_EAR * math.sin(a))
    kn = (cu[0] + 21.0 * math.cos(a), cu[1] + 21.0 * math.sin(a))
    d2.ksLineSeg(cu[0], cu[1], kn[0], kn[1], 2)
    arrow(d2, pe[0], pe[1], 135.0)
    c = (0.0, -G.HOLE_V)
    d2.ksLineSeg(kn[0], kn[1], kn[0] - 9.0, kn[1], 2)
    text(d2, kn[0] - 8.0, kn[1] + 0.8, "R9")

    # ---- Ø4,5 2 отв. ⊕0,3, Rz40 ----
    u, v = sh[0] if sh[0][1] < 0 else sh[1]
    p = (u + 2.25 * math.cos(math.radians(10)), v + 2.25 * math.sin(math.radians(10)))
    kx, ky = 30.0, -12.0
    d2.ksLineSeg(p[0], p[1], kx, ky, 2)
    arrow(d2, p[0], p[1], math.degrees(math.atan2(p[1] - ky, p[0] - kx)))
    x_r = kx + tlen("Ø4,5") + 3.0
    d2.ksLineSeg(kx, ky, x_r + 3.5 + tlen("Rz40", 2.5) + 1.5, ky, 2)
    text(d2, kx + 1.0, ky + 0.8, "Ø4,5")
    rough(d2, x_r, ky, "Rz40")
    text(d2, kx + 1.0, ky - 4.5, "2 отв.")
    tol_frame(d2, kx + 2.5 + tlen("2 отв."), ky - 6.8, position_sym, ["0,3"])

    # ---- [9] — от центра Ø9 до центра Ø4,5 ----
    A, B = c, (u, v)
    dx, dy = (B[0] - A[0]) / G.DIST_SMALL, (B[1] - A[1]) / G.DIST_SMALL
    nx, ny = dy, -dx                                      # вправо-вниз
    for P in (A, B):
        d2.ksLineSeg(P[0] + 2.5 * nx, P[1] + 2.5 * ny, P[0] + 24.0 * nx, P[1] + 24.0 * ny, 2)
    a1 = (A[0] + 22.0 * nx, A[1] + 22.0 * ny)
    b1 = (B[0] + 22.0 * nx, B[1] + 22.0 * ny)
    d2.ksLineSeg(a1[0], a1[1], b1[0], b1[1], 2)
    ang = math.degrees(math.atan2(dy, dx))
    arrow(d2, a1[0], a1[1], ang + 180)
    arrow(d2, b1[0], b1[1], ang)
    mx_, my_ = (a1[0] + b1[0]) / 2, (a1[1] + b1[1]) / 2
    tx, ty = mx_ - 1.0 * dx - 0.9 * nx, my_ - 1.0 * dy - 0.9 * ny
    text(d2, tx, ty, "9", H_TXT, ang)
    box_rot(d2, tx - 0.8 * dx - 0.3 * nx, ty - 0.8 * dy - 0.3 * ny, tlen("9") + 1.6, H_TXT + 1.4, ang)

    # ---- 18°* и 4,6-0,8* у нижней правой грани ----
    flat_dn, ear_pt, n = G.flank_line()
    t = (-math.sin(math.radians(G.FLANK)), -math.cos(math.radians(G.FLANK)))   # вдоль грани вниз-влево
    d2.ksLineSeg(flat_dn[0], flat_dn[1], flat_dn[0], -47.5, 2)
    d2.ksLineSeg(ear_pt[0], ear_pt[1], flat_dn[0] + 42.0 * t[0], flat_dn[1] + 42.0 * t[1], 2)
    a0 = math.degrees(math.atan2(t[1], t[0])) % 360.0
    arc_dim(d2, flat_dn, 40.0, a0, 270.0, "18°*", 5.5, -51.0)
    p_h = (c[0] + (G.R_EAR - 4.5) * n[0], c[1] + (G.R_EAR - 4.5) * n[1])   # касательная к Ø9
    d2.ksLineSeg(p_h[0], p_h[1], p_h[0] + 14.0 * t[0], p_h[1] + 14.0 * t[1], 2)
    q1 = (ear_pt[0] + 12.0 * t[0], ear_pt[1] + 12.0 * t[1])
    q2 = (p_h[0] + 12.0 * t[0], p_h[1] + 12.0 * t[1])
    ang_n = math.degrees(math.atan2(n[1], n[0]))
    arrow(d2, q1[0], q1[1], ang_n + 180)
    arrow(d2, q2[0], q2[1], ang_n)
    lab = "4,6-0,8*"
    far = 4.0 + tlen(lab) + 2.0
    q3 = (q2[0] - far * n[0], q2[1] - far * n[1])
    d2.ksLineSeg(q1[0] + 4.0 * n[0], q1[1] + 4.0 * n[1], q3[0], q3[1], 2)
    text(d2, q3[0] - 0.9 * n[1], q3[1] + 0.9 * n[0], lab, H_TXT, ang_n)

    # ---- клеймение: Кзи (справа), Чзи Нзи (слева), знак необработанной грани ----
    dot(d2, 11.0, -2.0)
    leader(d2, 11.0, -2.0, 32.0, 6.0, ["Кзи"], with_arrow=False)
    x0 = 32.0 + tlen("Кзи") + 2.5
    poly(d2, [(x0, 6.0), (x0 + 7.0, 6.0), (x0 + 3.5, 12.1)], 1)
    cc, rc = (-40.0, 22.0), 5.5
    p0 = (-12.0, 4.0)
    dot(d2, *p0)
    ang_l = math.atan2(cc[1] - p0[1], cc[0] - p0[0])
    pe = (cc[0] - rc * math.cos(ang_l), cc[1] - rc * math.sin(ang_l))
    d2.ksLineSeg(p0[0], p0[1], pe[0], pe[1], 2)
    d2.ksCircle(cc[0], cc[1], rc, 1)
    t_ang = math.degrees(ang_l) - 180.0
    ux, uy = math.cos(math.radians(t_ang)), math.sin(math.radians(t_ang))
    st = (pe[0] + 2.0 * ux - 0.9 * uy, pe[1] + 2.0 * uy + 0.9 * ux)
    text(d2, st[0], st[1], "Чзи Нзи", H_TXT, t_ang)
    fl = el[3]                                           # верхняя левая грань
    fm = el_mid(fl)
    rough_forged(d2, fm[0], fm[1], math.degrees(math.atan2(fl[2][1] - fl[1][1], fl[2][0] - fl[1][0])) - 180.0)

    return [
        ("14,5", 0.0, G.HOLE_V + G.R_EAR, G.FLAT_U, el[0][2][1], 7.25, 36.0, H,
         {"dev": (None, "-0,4"), "suffix": "*"}),
    ]


# ---------------------------------------------------------------------------
def scheme_view(d2):
    """схема цементации: верхняя половина разреза, зона цементации — утолщённой штрихпунктирной."""
    section_body(d2, lower=False)
    off = 0.8
    thick_dashdot(d2, G.FL + G.R_FL, G.R_HUB + off, G.FL + 29.7 - 3.0, G.R_HUB + off)
    thick_dashdot(d2, G.X_STEP + G.R_STEP, G.R_SH + off, G.L - 2.0, G.R_SH + off)
    # 3 max — у уступа, 2 max — у правого торца
    x1, x2 = G.X_STEP - 3.0, G.X_STEP
    d2.ksLineSeg(x1, G.R_HUB, x1, 19.5, 2)
    d2.ksLineSeg(x2, G.R_HUB - G.CH_STEP, x2, 19.5, 2)
    small_dim_h(d2, x1, x2, 17.5, "", 0, x1 - 12.0, x2 + 4.0)
    text(d2, x1 - 11.0, 18.3, "3 max")
    x1, x2 = G.L - 2.0, G.L
    d2.ksLineSeg(x1, G.R_SH, x1, 16.5, 2)
    d2.ksLineSeg(x2, G.R_OUT_CH, x2, 16.5, 2)
    small_dim_h(d2, x1, x2, 14.5, "", 0, x1 - 4.0, x2 + 12.0)
    text(d2, x2 + 1.5, 15.3, "2 max")
    leader(d2, 55.0, G.R_SH + off, 16.0, 40.0,
           ["Цементировать h0,4...0,7,", "после шлифовки h0,2 min; HRCэ ≥ 55"])
    leader(d2, 74.0, G.R_SH + off, 47.0, 30.0, ["Места испытания твердости", "Выступание зачистить"])
    text(d2, 12.0, 54.0, "Схема цементации", 5.0)
    return []


# ---------------------------------------------------------------------------
def stamp_cols(scale_txt):
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: scale_txt,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


def sheet_texts(d2):
    d2.ksOpenView(0)
    V.rough_corner(d2, 362.0, 278.0, "Rz20")
    y = 200.0
    for s in NOTES:
        text(d2, 245.0, y, s, 5.0)
        y -= 7.5


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = V.new_drawing_a3(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    for number, (x, y, name, func) in enumerate((
            (MX, MY, "Разрез", main_view),
            (AX, AY, "Вид А", view_a),
            (CX, CY, "Схема цементации", scheme_view)), start=1):
        try:
            K.make_view(kompas, c, d2, x, y, name, number)
            dims = func(d2)
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        if dims:
            try:
                V.put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims)
            except Exception:
                warn("размеры на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
    try:
        sheet_texts(d2)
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
        warn("нет модели {} — сначала запусти os_model.py".format(MODEL_PATH))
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
        v.Scale = ISO_SCALE
        v.Name = "Изометрия"
        v.Update()
    except Exception:
        warn("ассоциативный вид изометрии — " + traceback.format_exc().splitlines()[-1])
    try:
        d2 = kompas.ActiveDocument2D()
        d2.ksOpenView(0)
        for label, ang_d in (("z", 90.0), ("x", 210.0), ("y", 330.0)):
            a = math.radians(ang_d)
            d2.ksLineSeg(ISO_X, ISO_Y, ISO_X + AXIS_LEN * math.cos(a), ISO_Y + AXIS_LEN * math.sin(a), 2)
            text(d2, ISO_X + (AXIS_LEN + 4) * math.cos(a) - 1.5, ISO_Y + (AXIS_LEN + 4) * math.sin(a) - 2.5, label, 5.0)
    except Exception:
        warn("оси x, y, z — " + traceback.format_exc().splitlines()[-1])
    K.fill_stamp(kompas, doc, c, stamp_cols(ISO_SCALE_TXT))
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
