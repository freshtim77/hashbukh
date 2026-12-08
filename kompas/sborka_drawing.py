# -*- coding: utf-8 -*-
"""
Кондуктор — сборочный чертёж (А3, М 1:1) в КОМПАС-3D v24.

раскладка как на ручном СБ: слева сверху фронтальный разрез, под ним вид сверху,
справа вид слева, разрезы А-А и Б-Б. корпус — уже с приваренной пластиной (одна деталь),
поэтому отдельной плиты, винтов и штифтов её крепления нет; втулки тоже не ставим —
на разрезах отверстия в пластине пустые (как на фото).

позиции (новая нумерация):
  1 Корпус (с пластиной)        05.054.001
  2 Зажим                       04.054.003
  3 Винт                        04.054.002

запуск:  python sborka_drawing.py
нужен рядом korpus_drawings.py (из него берутся общие функции).
"""

import math
import os
import sys
import traceback

import korpus_drawings as K

NAME = "Кондуктор"
DOC_TYPE = "Сборочный чертеж"
MARKING = "04.054.000 СБ"          # ПРОВЕРЬ обозначение
SCALE_TXT = "1:1"

# ---- положение деталей (как в sborka.py) ----
CL_X0 = -6.0          # торец зажима с крюком
VT_TIP = 50.0         # конец резьбы винта
AY, HY = K.AY, K.HY
ROW, X_EX, Z_SMALL, X_D5, X_M6 = K.ROW, K.X_EX, K.Z_SMALL, K.X_D5, K.X_M6
XCONE4 = 37.0 + (10.0 - 4.0) / (6.6 / 9.0)    # где конус корпуса сужается до Ø8 винта (~45,2)

# ---- компоновка на листе А3 (мм листа) ----
FX, FY = 95.0, 185.0      # фронтальный разрез: x=0, y=0
TX, TY = 95.0, 95.0       # вид сверху: x=0, ось (z=0)
LX, LY = 215.0, 185.0     # вид слева: z=0, y=0
AX, AYS = 290.0, 185.0    # разрез А-А: x=0, y=0
BX, BYS = 368.0, 185.0    # разрез Б-Б: x=0, y=0
POS_H = 7.0               # высота номеров позиций

HERE = os.path.dirname(os.path.abspath(__file__))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))

poly, hatch, wave_v, wave_h, cross, thread_arc = K.poly, K.hatch, K.wave_v, K.wave_h, K.cross, K.thread_arc
warn, problems = K.warn, K.problems


# ---------------------------------------------------------------------------
# винт: профиль (l, r), l — от конца резьбы. в сборке x = VT_TIP - l
VINT_UP = [(0, 3), (1, 4), (56, 4), (56, 7), (57, 8), (66, 8), (66, 12), (67, 13), (79, 13), (80, 12)]


def vx(l):
    return VT_TIP - l


def pos(d2, px, py, sx, sy, num, shelf=8.0):
    """позиция: точка на детали, линия-выноска, полка, номер над полкой."""
    d2.ksCircle(px, py, 0.5, 1)
    d2.ksLineSeg(px, py, sx, sy, 2)
    d2.ksLineSeg(sx, sy, sx + shelf, sy, 2)
    d2.ksText(sx + shelf / 2 - POS_H * 0.3, sy + 0.8, 0, POS_H, 1, 0, str(num))


def clamp_regions():
    """сечение зажима плоскостью z=0, в координатах сборки."""
    def t(pts):
        return [(x + CL_X0, y + AY) for x, y in pts]
    xc = 28 - 3 / math.tan(math.radians(60))
    up = [(0, 5), (0, 15), (4.004, 26), (14, 26), (14, 18), (11, 18), (11, 10), (42, 10), (43, 9),
          (43, 7), (28, 7), (xc, 4), (1, 4)]
    lo = [(0, -5), (0, -10), (42, -10), (43, -9), (43, -7), (28, -7), (xc, -4), (1, -4)]
    return t(up), t(lo)


def front_view(d2):
    """фронтальный разрез по оси (z=0)."""
    # ---- корпус (поз. 1), штриховка 45° ----
    L1 = [(0, 6), (50, 6), (50, AY - 4), (XCONE4, AY - 4), (37, 10), (0, 10)]
    M = [(5, 30), (37, 30), (XCONE4, AY + 4), (50, AY + 4), (50, 35), (43, 35), (41.5, 37.5),
         (13, 37.5), (13, 39), (10, 39), (10, 35), (5, 35)]
    T = [(10, 41), (13, 41), (13, 42.5), (41.5, 42.5), (43, 45), (50, 45), (50, 50), (10, 50)]
    P = [(0, 50), (50, 50), (50, 60), (0, 60)]
    hatch(d2, [L1, M, T, P], angle=45, step=2.0)
    for pts in (L1, M, T, P):
        poly(d2, pts, 1)
    d2.ksLineSeg(0, 0, 50, 0, 1)
    d2.ksLineSeg(0, 0, 0, 6, 1)
    d2.ksLineSeg(50, 0, 50, 6, 1)
    for x, r in ((10, 1), (13, 2.5), (41.5, 2.5), (43, 5)):
        d2.ksLineSeg(x, HY - r, x, HY + r, 1)

    # ---- зажим (поз. 2), штриховка 135° ----
    up, lo = clamp_regions()
    hatch(d2, [up, lo], angle=135, step=2.0)
    poly(d2, up, 1)
    poly(d2, lo, 1)
    x28 = CL_X0 + 28
    d2.ksLineSeg(x28, AY + 4, x28, AY + 7, 1)       # переход к расточке Ø14 (видимые кромки)
    d2.ksLineSeg(x28, AY - 7, x28, AY - 4, 1)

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
    d2.ksLineSeg(vx(80), AY, vx(80), AY + 11, 1)    # торец головки (в виде выточка не видна)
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
    d2.ksLineSeg(vx(80) - 3, AY, 53, AY, 3)
    d2.ksLineSeg(7, HY, 53, HY, 3)

    # позиции
    pos(d2, vx(71), AY + 8, -44, 78, 3)
    pos(d2, CL_X0 + 3, AY + 18, -18, 78, 2)
    pos(d2, 24, 55, 10, 78, 1)

    return [("80", vx(80), AY - 12, 50, 0, 10, -9, K.H, {})]


def left_view(d2):
    """вид слева (по горизонтали z, вправо — к нам)."""
    zb = math.sqrt(13 ** 2 - 10 ** 2)               # головка винта Ø26 закрывает верх основания при |z| < 8,3
    poly(d2, [(-zb, 10), (-33, 10), (-33, 0), (-22, 0), (-16, 6), (16, 6), (22, 0),
              (37, 0), (37, 10), (zb, 10)], 1, closed=False)
    # корпус и пластина
    d2.ksLineSeg(-22, 10, -22, 60, 1)
    d2.ksLineSeg(22, 10, 22, 60, 1)
    d2.ksLineSeg(-22, 50, 22, 50, 1)
    d2.ksLineSeg(-22, 60, 22, 60, 1)
    d2.ksLineSeg(-22, 35, -10, 35, 1)               # кромка уступа (середину закрывает крюк)
    d2.ksLineSeg(10, 35, 22, 35, 1)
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
    d2.ksLineSeg(0, -3, 0, 63, 3)
    d2.ksLineSeg(-16, AY, 16, AY, 3)
    return [("60", 37, 0, 22, 60, 45, 30, K.V, {}),
            ("70", -33, 0, 37, 0, 2, -10, K.H, {})]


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


def section_mark(d2, x_in, x_out, y, letter, arrow_len=10.0):
    """обозначение разреза как в образце: утолщённый штрих, на ВНЕШНЕМ его конце — стрелка
    перпендикулярно штриху (со стороны наблюдателя, остриём к штриху: смотрим вверх = назад),
    буква — снаружи у хвоста стрелки."""
    d2.ksLineSeg(x_in, y, x_out, y, 1)              # штрих (утолщённый — две основные рядом)
    d2.ksLineSeg(x_in, y + 0.3, x_out, y + 0.3, 1)
    d2.ksLineSeg(x_out, y - arrow_len, x_out, y, 2)          # стрелка
    d2.ksLineSeg(x_out, y, x_out - 1.0, y - 3.5, 2)
    d2.ksLineSeg(x_out, y, x_out + 1.0, y - 3.5, 2)
    tx = x_out + 1.5 if x_out > x_in else x_out - 5.0        # буква снаружи
    d2.ksText(tx, y - arrow_len - 2.0, 0, 5, 1, 0, letter)


def top_view(d2):
    """вид сверху: x вправо, вверх — назад (vy = -z)."""
    poly(d2, [(0, -37), (50, -37), (50, 33), (0, 33)])         # основание
    poly(d2, [(0, -22), (50, -22), (50, 22), (0, 22)])         # пластина
    for vy in (ROW, -ROW):
        for x in X_M6:                                            # резьбовые M6 (пустые)
            d2.ksCircle(x, vy, 2.5, 1)
            thread_arc(d2, x, vy, 3.0)
            cross(d2, x, vy, 3.0)
        d2.ksCircle(X_D5, vy, 2.5, 1)                           # Ø5 (пустое)
        cross(d2, X_D5, vy, 2.5)
        d2.ksCircle(X_EX, vy, 2.0, 1)                           # Ø4 с зенковкой Ø7
        d2.ksCircle(X_EX, vy, 3.5, 1)
        cross(d2, X_EX, vy, 3.5, over=1.5)
    for vy in (Z_SMALL, -Z_SMALL):                              # Ø3
        d2.ksCircle(X_EX, vy, 1.5, 1)
        cross(d2, X_EX, vy, 1.5, over=1.5)
    # крюк зажима (виден только левее пластины)
    d2.ksLineSeg(CL_X0, -10, CL_X0, 10, 1)
    d2.ksLineSeg(CL_X0, 10, 0, 10, 1)
    d2.ksLineSeg(CL_X0, -10, 0, -10, 1)
    d2.ksLineSeg(CL_X0 + 4, -10, CL_X0 + 4, 10, 1)              # кромка скоса
    # винт: буртик и головка
    pts = [(56, 7), (57, 8), (66, 8), (66, 12), (67, 13), (79, 13), (80, 12)]
    out = [(vx(l), r) for l, r in pts] + [(vx(l), -r) for l, r in pts][::-1]
    poly(d2, out, 1)
    for l, r in ((57, 8), (67, 13), (79, 13)):
        d2.ksLineSeg(vx(l), -r, vx(l), r, 1)
    knurl(d2, vx(78), vx(68), -12, 12)
    d2.ksLineSeg(vx(80) - 3, 0, 53, 0, 3)
    # линии сечений: А-А — по всему ряду (штрихи снаружи детали),
    # Б-Б — местный: правый штрих внутри пластины, сразу за отверстием Ø3 (как в образце)
    section_mark(d2, -38, -46, -ROW, "А")
    section_mark(d2, 56, 64, -ROW, "А")
    section_mark(d2, -38, -46, Z_SMALL, "Б")
    section_mark(d2, 12, 20, Z_SMALL, "Б")
    return []


TIP = 2.5 / math.tan(math.radians(59))


def m6_hole(d2, x):
    """пустое резьбовое отверстие M6 в разрезе: сверление Ø5 с конусом, резьба 18, фаска до Ø8."""
    d2.ksLineSeg(x - 2.5, 40, x + 2.5, 40, 1)       # граница цилиндра и конуса сверла
    d2.ksLineSeg(x - 3, 42, x - 3, 59, 2)           # наружный диаметр резьбы — тонкая
    d2.ksLineSeg(x + 3, 42, x + 3, 59, 2)
    d2.ksLineSeg(x - 3, 42, x + 3, 42, 1)           # граница резьбы
    d2.ksLineSeg(x, 36, x, 62, 3)


def section_aa(d2):
    """разрез А-А: плоскость z = +15 (ряд M6, Ø5 и Ø4 с зенковкой), вид спереди. все отверстия пустые."""
    m1, m2 = X_M6
    t = 40 - TIP

    def notch(x):                                   # отверстие сверху в теле (от y=50 вниз)
        return [(x - 2.5, 50), (x - 2.5, 40), (x, t), (x + 2.5, 40), (x + 2.5, 50)]
    body = ([(0, 6), (50, 6), (50, 50)] + notch(m2)[::-1] + notch(X_D5)[::-1] + notch(m1)[::-1] +
            [(10, 50), (10, 35), (5, 35), (5, 10), (0, 10)])
    # пластина (приварена): Ø4 с зенковкой 1,5x45 у края, M6 с фаской, Ø5 насквозь
    p0 = [(0, 50), (4, 50), (4, 58.5), (2.5, 60), (0, 60)]
    p1 = [(8, 50), (m1 - 2.5, 50), (m1 - 2.5, 58.5), (m1 - 4, 60), (9.5, 60), (8, 58.5)]
    p2 = [(m1 + 2.5, 50), (X_D5 - 2.5, 50), (X_D5 - 2.5, 60), (m1 + 4, 60), (m1 + 2.5, 58.5)]
    p3 = [(X_D5 + 2.5, 50), (m2 - 2.5, 50), (m2 - 2.5, 58.5), (m2 - 4, 60), (X_D5 + 2.5, 60)]
    p4 = [(m2 + 2.5, 50), (50, 50), (50, 60), (m2 + 4, 60), (m2 + 2.5, 58.5)]
    regs = [body, p0, p1, p2, p3, p4]
    hatch(d2, regs, angle=45, step=2.0)
    for r in regs:
        poly(d2, r, 1)
    d2.ksLineSeg(0, 0, 50, 0, 1)                    # видимый за плоскостью низ основания
    d2.ksLineSeg(0, 0, 0, 6, 1)
    d2.ksLineSeg(50, 0, 50, 6, 1)
    m6_hole(d2, m1)
    m6_hole(d2, m2)
    d2.ksLineSeg(X_D5 - 2.5, 40, X_D5 + 2.5, 40, 1)
    d2.ksLineSeg(X_D5, 36, X_D5, 62, 3)
    d2.ksLineSeg(X_EX, 47, X_EX, 62, 3)
    d2.ksText(18, 66, 0, 5, 1, 0, "А–А")
    return []


def section_bb(d2):
    """разрез Б-Б: плоскость z = -6,5 через отверстие Ø3 у края пластины, местный (с обрывом)."""
    wb = wave_h(44, 10, 16, amp=0.5, period=5)
    wr = wave_v(16, 44, 60, amp=0.5, period=5)
    c0 = [(0, 50), (4.5, 50), (4.5, 60), (0, 60)]
    c1 = [(7.5, 60), (7.5, 50), (10, 50)] + wb + wr[1:]
    hatch(d2, [c0, c1], angle=45, step=2.0)
    poly(d2, c0, 1)
    poly(d2, [(wr[-1][0], 60), (7.5, 60), (7.5, 50), (10, 50), (10, 44)], 1, closed=False)
    d2.ksLineSeg(10, 50, 16, 50, 1)                 # стык пластины с корпусом (шов)
    poly(d2, wb, 2, closed=False)
    poly(d2, wr, 2, closed=False)
    d2.ksLineSeg(X_EX, 47, X_EX, 63, 3)
    d2.ksText(1, 66, 0, 5, 1, 0, "Б–Б")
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


def fill_stamp(kompas, doc, c):
    K.fill_stamp(kompas, doc, c, {2: MARKING, 6: SCALE_TXT, 9: K.GROUP,
                                  110: K.DEVELOPER, 111: K.CHECKER})
    # наименование в две строки: "Кондуктор" / "Сборочный чертеж"
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        t = stamp.Text(1)
        t.Str = NAME
        try:
            line = t.Add()
            line.Str = DOC_TYPE
        except Exception:
            t.Str = NAME + " " + DOC_TYPE
        stamp.Update()
    except Exception:
        warn("наименование в штампе (впиши: {} / {})".format(NAME, DOC_TYPE))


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
            dims = func(d2)
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        if dims:
            try:
                K.put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims)
            except Exception:
                warn("размеры на виде «{}»".format(name))

    fill_stamp(kompas, doc, c)
    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение (закрой старый файл и запусти ещё раз, или сохрани руками)")


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = K.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    try:
        make_drawing(kompas, app, api7, c)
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
