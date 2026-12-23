# -*- coding: utf-8 -*-
"""
Пластина — чертежи в КОМПАС-3D v24.

создаёт рядом со скриптом:
  1) "<обозначение> Пластина.cdw"               — А4, М 2:1: разрез А–А по ряду отверстий, вид сверху,
                                                   размеры, шероховатость, технические требования, штамп
  2) "<обозначение> Пластина - аксонометрия.cdw" — изометрия из модели с осями x, y, z

для аксонометрии нужна модель (её делает plastina.py).
рядом со скриптом должны лежать oform7.py, korpus.py, korpus_drawings.py (общие функции) и plastina.py (размеры).

запуск:
  python plastina_drawings.py        — оба файла
  python plastina_drawings.py main   — только чертёж
  python plastina_drawings.py iso    — только аксонометрия
"""

import math
import os
import sys
import traceback

import korpus_drawings as K
import oform7 as O
import plastina as P

# ================= размеры — из plastina.py и korpus.py =================
L, W, T_ = P.PLATE_L, P.PLATE_W / 2, P.PLATE_T
RP = P.PLATE_R
ROW, X_M6, X_D5 = K.ROW, K.X_M6, K.X_D5
RCB, HCB, RCL = P.CB_D / 2, P.CB_H, P.CL_D / 2          # под винты: цековка Ø11 глубиной 6, дальше Ø6,6
R5, RPC, HPC = K.R5, P.PIN_CB_D / 2, P.PIN_CB_H         # под штифты: Ø5, цековка Ø9 глубиной 3
X_EX, R4, CSK = P.X_EXTRA, P.D_CSK / 2, P.CSK           # Ø4 с зенковкой 1,5x45
RB, HB = P.BOSS_D / 2, P.BOSS_H                         # выступы Ø7 вокруг Ø4, вниз на 8
Z_SMALL, R3 = P.SMALL_Z, P.D_SMALL / 2                  # Ø3

# ================= штамп =================
NAME, MARKING, MATERIAL = P.NAME, P.MARKING, P.MATERIAL
SCALE_TXT = "2:1"
MASS = "0,14"                  # кг, посчитано по размерам, плотность 7,85 г/см3
SPEC_ROUGH = "Ra 6,3"          # как на корпусе; не нужно — поставь SPEC_ROUGH = ""
TT = ["Общие допуски по ГОСТ 30893.1: H14, h14, ±IT14/2.",
      "Отверстия Ø5H7 обработать совместно с корпусом {}, Ra 1,6.".format(K.MARKING)]

# ================= компоновка (мм листа, А4 вертикальный) =================
SCALE = 2.0
SX, SY = 60.0, 233.0           # разрез А–А: x=0, низ пластины
TX, TY = 60.0, 152.0           # вид сверху: x=0, ось (z=0)
ISO_X, ISO_Y = 75.0, 165.0     # изометрия: начало координат модели
ISO_AXES = (52.0, 100.0, 45.0) # длины осей на изометрии

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))

warn, problems = K.warn, K.problems


def num(v):
    """число для надписи: 6.6 -> «6,6», 5.0 -> «5»."""
    return "{:g}".format(v).replace(".", ",")


# ---------------------------------------------------------------------------
# сечение и вид сверху — общие для детали и сборки
def section_regions(y0=0.0, rcl=RCL, rb=RB):
    """куски сечения плоскостью z=15, слева направо. y0 — высота низа пластины; rcl — радиус отверстия под
    стержень винта: в сборке зазор 0,3 мм не показываем (ГОСТ 2.109), там стенка идёт по винту. rb — радиус
    выступа: в сборке он чуть меньше, чтобы его линия не слилась с уступом корпуса."""
    y1 = y0 + T_

    def step(xc, r, rc, h, side):                    # стенка ступенчатого отверстия, снизу вверх
        return [(xc + side * r, y0), (xc + side * r, y1 - h), (xc + side * rc, y1 - h), (xc + side * rc, y1)]

    left = [(0, y1), (0, y0)]
    res = []
    for wall_l, wall_r in (
            ([(X_EX - rb, y0), (X_EX - rb, y0 - HB), (X_EX - R4, y0 - HB), (X_EX - R4, y1 - CSK), (X_EX - R4 - CSK, y1)],
             [(X_EX + rb, y0), (X_EX + rb, y0 - HB), (X_EX + R4, y0 - HB), (X_EX + R4, y1 - CSK),
              (X_EX + R4 + CSK, y1)]),
            (step(X_M6[0], rcl, RCB, HCB, -1), step(X_M6[0], rcl, RCB, HCB, 1)),
            (step(X_D5, R5, RPC, HPC, -1), step(X_D5, R5, RPC, HPC, 1)),
            (step(X_M6[1], rcl, RCB, HCB, -1), step(X_M6[1], rcl, RCB, HCB, 1))):
        res.append(left + wall_l)
        left = wall_r[::-1]
    return res + [left + [(L, y0), (L, y1)]]


def edges_d4(d2, y0=0.0):
    """кромки Ø4 с зенковкой на дальней стенке."""
    y1 = y0 + T_
    for y, r in ((y0 - HB, R4), (y1 - CSK, R4), (y1, R4 + CSK)):
        d2.ksLineSeg(X_EX - r, y, X_EX + r, y, 1)


def outline_top(d2):
    """контур сверху, левые углы скруглены."""
    K.poly(d2, [(RP, -W), (L, -W), (L, W), (RP, W)], closed=False)
    d2.ksLineSeg(0, -W + RP, 0, W - RP, 1)
    K.arc3(d2, RP, W - RP, RP, 90, 180)
    K.arc3(d2, RP, -W + RP, RP, 180, 270)


def free_holes_top(d2, T=None):
    """отверстия у левого края сверху — в сборке они остаются пустыми."""
    for vy in (ROW, -ROW):                           # Ø4 с зенковкой Ø7
        d2.ksCircle(X_EX, vy, R4, 1)
        d2.ksCircle(X_EX, vy, R4 + CSK, 1)
        O.put_centre(T, d2, X_EX, vy, 5.0)
    for vy in (Z_SMALL, -Z_SMALL):                   # Ø3
        d2.ksCircle(X_EX, vy, R3, 1)
        O.put_centre(T, d2, X_EX, vy, 3.0)


# ---------------------------------------------------------------------------
def section_view(d2, T=None):
    """разрез А–А по ближнему ряду отверстий (z=+15)."""
    regs = section_regions()
    K.hatch(d2, regs, step=1.5)
    for r in regs:
        K.poly(d2, r, 1)
    edges_d4(d2)
    for x in X_M6:
        for y, r in ((0, RCL), (T_ - HCB, RCL), (T_, RCB)):
            d2.ksLineSeg(x - r, y, x + r, y, 1)
    for y, r in ((0, R5), (T_ - HPC, R5), (T_, RPC)):
        d2.ksLineSeg(X_D5 - r, y, X_D5 + r, y, 1)
    O.put_axis(T, d2, X_EX, -HB - 2, X_EX, T_ + 2)
    for x in (X_D5,) + X_M6:
        O.put_axis(T, d2, x, -2, x, T_ + 2)
    d2.ksText(20.0, T_ + 11.0, 0, O.H_POS, 1, 0, "А–А")
    # отверстия — обычными размерами: диаметры сверху и снизу, глубины цековок — размерными линиями справа
    up, dn = T_ + 7, -5
    return [
        ("Ø4", X_EX - R4, T_ - CSK, X_EX + R4, T_ - CSK, X_EX, up, K.H,
         {"diam": True, "under": "2 отв.", "shelf": (X_EX - R4 - 4, up), "right": False}),
        ("Ø11", X_M6[0] - RCB, T_, X_M6[0] + RCB, T_, X_M6[0], up, K.H, {"diam": True}),
        ("Ø9", X_D5 - RPC, T_, X_D5 + RPC, T_, X_D5, up, K.H, {"diam": True}),
        ("Ø5", X_D5 - R5, 0, X_D5 + R5, 0, X_D5, dn, K.H,
         {"diam": True, "suffix": "H7", "under": "2 отв.", "shelf": (X_D5 - R5 - 3, dn), "right": False}),
        ("Ø6,6", X_M6[1] - RCL, 0, X_M6[1] + RCL, 0, X_M6[1], dn, K.H,
         {"diam": True, "under": "4 отв.", "shelf": (X_M6[1] + RCL + 3, dn), "right": True}),
        ("1,5x45", X_EX - R4, T_ - CSK, 0, T_, -4, T_ - CSK / 2, K.V,
         {"suffix": "×45°", "shelf": (-6.5, T_ - CSK / 2), "right": False}),
        ("3", X_D5 + RPC, T_ - HPC, L, T_, L + 5, T_ - HPC / 2, K.V, {}),
        ("6", X_M6[1] + RCB, T_ - HCB, L, T_, L + 10, T_ - HCB / 2, K.V, {}),
        ("10", L, 0, L, T_, L + 15, T_ / 2, K.V, {}),
        ("8", 0, 0, X_EX - RB, -HB, -5, -HB / 2, K.V, {}),
        ("Ø7", X_EX - RB, -HB, X_EX + RB, -HB, X_EX, -HB - 4.5, K.H,
         {"diam": True, "under": "2 места", "shelf": (X_EX + RB + 5, -HB - 4.5), "right": True}),
    ]


def top_view(d2, T=None):
    """вид сверху: x вправо, вверх на листе — назад (−z)."""
    outline_top(d2)
    free_holes_top(d2, T)
    for vy in (ROW, -ROW):
        for x, r, rc in ((X_M6[0], RCL, RCB), (X_D5, R5, RPC), (X_M6[1], RCL, RCB)):
            d2.ksCircle(x, vy, r, 1)
            d2.ksCircle(x, vy, rc, 1)
            O.put_centre(T, d2, x, vy, rc + 1.0 if rc != RPC else rc + 0.8)
    O.put_axis(T, d2, -2, 0, L + 2, 0)

    def d3_note():
        args = (T, d2, X_EX, -Z_SMALL, 12.0, -3.5, "Ø{}".format(num(P.D_SMALL)), "2 отв.")
        try:
            O.put_leader(*args, arrow=False)
        except TypeError:                            # рядом лежит старый oform7.py — он умеет только со стрелкой
            O.put_leader(*args)
            print("  (oform7.py старый: выноска Ø3 вышла со стрелкой, возьми свежий файл из архива)")

    # надписи — по одной: если какая-то не вышла, размеры вида всё равно встанут
    for what, put in (
            ("Ø3", d3_note),
            ("R5", lambda: O.put_radius(T, d2, RP, W - RP, RP, 135, (-3.0, 23.5), under="2 места", right=False)),
            ("линия разреза А–А", lambda: O.put_cut(T, d2, (-12.5, -ROW), (66.0, -ROW), "А"))):
        try:
            put()
        except Exception:
            warn("{} на виде сверху — {}".format(what, traceback.format_exc().splitlines()[-1]))
    return [
        ("6", 0, -W + RP, X_EX, -ROW, X_EX / 2, -27, K.H, {}),
        ("11", X_M6[0], -ROW, X_D5, -ROW, (X_M6[0] + X_D5) / 2, -27, K.H, {}),
        ("11 (второй)", X_D5, -ROW, X_M6[1], -ROW, (X_D5 + X_M6[1]) / 2, -27, K.H, {}),
        ("20", X_D5, -ROW, L, -W, (X_D5 + L) / 2, -31.5, K.H, {}),
        ("50", 0, -W + RP, L, -W, L / 2, -36, K.H, {}),
        ("13", X_EX, Z_SMALL, X_EX, -Z_SMALL, -5, 0, K.V, {}),
        ("30", X_M6[1], ROW, X_M6[1], -ROW, 55, 0, K.V, {}),
        ("44", L, W, L, -W, 59.5, 0, K.V, {}),
    ]


# ---------------------------------------------------------------------------
def stamp_cols():
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: SCALE_TXT,
            9: K.GROUP, 110: K.DEVELOPER, 111: K.CHECKER}


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = K.new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    for number, (x, y, name, func) in enumerate(((SX, SY, "А-А", section_view), (TX, TY, "Вид сверху", top_view)), 1):
        try:
            K.make_view(kompas, c, d2, x, y, name, number, scale=SCALE)
            dims = func(d2, K.make_tools(kompas, api7, c, d2, doc2d7, scale=SCALE))
        except Exception:
            warn("вид «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))
            continue
        try:
            K.put_dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView, dims, scale=SCALE)
        except Exception:
            warn("размеры на виде «{}» — {}".format(name, traceback.format_exc().splitlines()[-1]))

    K.fill_stamp(kompas, doc, c, stamp_cols())
    if SPEC_ROUGH:
        O.spec_rough(api7, doc, SPEC_ROUGH, warn, add_sign=False)
    if TT:
        O.tech_demand(api7, doc, TT, warn, numbered=len(TT) > 1)
    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение чертежа (закрой старый файл и запусти ещё раз, или сохрани руками)")


def make_iso(kompas, app, api7, c):
    K.make_iso(kompas, app, api7, c, model=MODEL_PATH, path=ISO_PATH, source="plastina.py",
               x0=ISO_X, y0=ISO_Y, lengths=ISO_AXES, scale=SCALE,
               stamp=lambda doc: K.fill_stamp(kompas, doc, c, stamp_cols()))


def main():
    print("материал в скрипте:", MATERIAL)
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
