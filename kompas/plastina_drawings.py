# -*- coding: utf-8 -*-
"""
Пластина — чертежи в КОМПАС-3D v24.

создаёт рядом со скриптом:
  1) "<обозначение> Пластина.cdw"               — А4, М 2:1: разрез А–А по ряду отверстий, местный разрез
                                                   Б–Б по мелкому отверстию, вид сверху, размеры, шероховатость, технические требования, штамп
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
R5, CH = K.R5, P.CH                                     # под штифты: Ø5; фаска 1×45° на Ø5 и Ø7
X_EX, RB = P.X_EXTRA, P.D_BUSH / 2                      # Ø7 под втулки
Z_SMALL, RSM = P.SMALL_Z, P.D_SMALL / 2                 # Ø5 под мелкие втулки

# ================= штамп =================
NAME, MARKING, MATERIAL = P.NAME, P.MARKING, P.MATERIAL
SCALE_TXT = "2:1"
MASS = "0,14"                  # кг, посчитано по размерам, плотность 7,85 г/см3
FIT_ROUGH = "Ra 1,6"           # Ø7 и оба Ø5: туда запрессованы втулки и штифты; убрать знаки — FIT_ROUGH = ""
SPEC_ROUGH = "Ra 6,3"          # остальные поверхности, как на корпусе; не нужно — поставь SPEC_ROUGH = ""
TT = ["Общие допуски по ГОСТ 30893.1: H14, h14, ±IT14/2.",
      "Отв. Ø5 под штифты обработать совместно с корпусом."]

# ================= компоновка (мм листа, А4 вертикальный) =================
SCALE = 2.0
SX, SY = 67.0, 223.0           # разрез А–А: x=0, низ пластины
BX, BY = 22.0, 81.0            # местный разрез Б–Б: x=0, низ пластины (слева внизу, как на листе)
TX, TY = 67.0, 155.0           # вид сверху: x=0, ось (z=0)
TT_BOX = (70.0, 62.0, 204.0, 79.0)      # куда на листе встают ТТ: справа внизу, слева там разрез Б–Б
SIGN_W = 11.0                  # место под знак шероховатости между надписью и отверстием, мм детали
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
def section_regions(y0=0.0, rcl=RCL, rb=RB, ch=CH):
    """куски сечения плоскостью z=15, слева направо. y0 — высота низа пластины; rcl — радиус отверстия под
    стержень винта: в сборке зазор 0,3 мм не показываем (ГОСТ 2.109), там стенка идёт по винту. rb — радиус
    отверстия под втулку: в сборке он чуть меньше, чтобы край втулки не слился с уступом корпуса.
    ch — фаски на Ø7 и Ø5: в сборке их не показывают (ГОСТ 2.109), там ch=0."""
    y1 = y0 + T_

    def step(xc, r, rc, h, side):                    # стенка ступенчатого отверстия, снизу вверх
        return [(xc + side * r, y0), (xc + side * r, y1 - h), (xc + side * rc, y1 - h), (xc + side * rc, y1)]

    def plain(xc, r, side):                          # стенка гладкого отверстия с фаской
        return [(xc + side * r, y0), (xc + side * r, y1 - ch)] + ([(xc + side * (r + ch), y1)] if ch else [])

    left = [(0, y1), (0, y0)]
    res = []
    for wall_l, wall_r in (
            (plain(X_EX, rb, -1), plain(X_EX, rb, 1)),
            (step(X_M6[0], rcl, RCB, HCB, -1), step(X_M6[0], rcl, RCB, HCB, 1)),
            (plain(X_D5, R5, -1), plain(X_D5, R5, 1)),
            (step(X_M6[1], rcl, RCB, HCB, -1), step(X_M6[1], rcl, RCB, HCB, 1))):
        res.append(left + wall_l)
        left = wall_r[::-1]
    return res + [left + [(L, y0), (L, y1)]]


def outline_top(d2):
    """контур сверху, левые углы скруглены."""
    K.poly(d2, [(RP, -W), (L, -W), (L, W), (RP, W)], closed=False)
    d2.ksLineSeg(0, -W + RP, 0, W - RP, 1)
    K.arc3(d2, RP, W - RP, RP, 90, 180)
    K.arc3(d2, RP, -W + RP, RP, 180, 270)


def left_holes_top(d2, T=None, ch=CH):
    """отверстия под втулки у левого края сверху: Ø7 и Ø5, вокруг — фаска. в сборке эти же круги — наружный край
    втулок, фасок там нет (ch=0)."""
    for rows, r in ((ROW, RB), (Z_SMALL, RSM)):
        for vy in (rows, -rows):
            d2.ksCircle(X_EX, vy, r, 1)
            if ch:
                d2.ksCircle(X_EX, vy, r + ch, 1)
            O.put_centre(T, d2, X_EX, vy, r + ch + 0.6)


# ---------------------------------------------------------------------------
def section_view(d2, T=None):
    """разрез А–А по ближнему ряду отверстий (z=+15)."""
    regs = section_regions()
    K.hatch(d2, regs, step=1.5)
    for r in regs:
        K.poly(d2, r, 1)
    for x in X_M6:
        for y, r in ((0, RCL), (T_ - HCB, RCL), (T_, RCB)):
            d2.ksLineSeg(x - r, y, x + r, y, 1)
    for xc, r in ((X_EX, RB), (X_D5, R5)):           # гладкие отверстия: низ, кромка фаски, верх
        for y, rr in ((0, r), (T_ - CH, r), (T_, r + CH)):
            d2.ksLineSeg(xc - rr, y, xc + rr, y, 1)
    for x in (X_EX, X_D5) + X_M6:
        O.put_axis(T, d2, x, -0.5, x, T_ + 2)
    d2.ksText(20.0, T_ + 13.0, 0, O.H_POS, 1, 0, "А–А")
    # отверстия — обычными размерами: диаметры сверху и снизу, глубина цековки — размерной линией справа.
    # Ø7 и Ø5: надпись, за ней знак шероховатости, дальше само отверстие — как на листе; знак стоит на размерной линии
    up, dn = T_ + 7, -6.5
    sh7, sh5 = X_EX - RB - SIGN_W, X_D5 - R5 - SIGN_W
    if FIT_ROUGH:
        for x, y in ((sh7, up), (sh5, dn)):
            O.put_rough(T, d2, x - 1.5, y, FIT_ROUGH)
    return [
        ("Ø7", X_EX - RB, T_ - CH, X_EX + RB, T_ - CH, X_EX, up, K.H,
         {"diam": True, "under": "2 отв.", "shelf": (sh7, up), "right": False}),
        ("Ø11", X_M6[0] - RCB, T_, X_M6[0] + RCB, T_, X_M6[0], up, K.H, {"diam": True}),
        # фаски — боком, на продолжении размерной линии: у Ø7 слева, у Ø5 справа, перед 6 и 10
        ("1x45 (Ø5)", X_D5 + R5, T_ - CH, L, T_, L + 4.5, T_, K.V,
         {"suffix": "×45°", "under": "2 фаски", "aside": 1}),
        ("1x45 (Ø7)", X_EX - RB, T_ - CH, 0, T_, -5, T_, K.V,
         {"suffix": "×45°", "under": "2 фаски", "aside": -1}),
        ("Ø5", X_D5 - R5, 0, X_D5 + R5, 0, X_D5, dn, K.H,
         {"diam": True, "under": "2 отв.", "shelf": (sh5, dn), "right": False}),
        ("Ø6,6", X_M6[1] - RCL, 0, X_M6[1] + RCL, 0, X_M6[1], dn, K.H,
         {"diam": True, "under": "4 отв.", "shelf": (X_M6[1] + RCL + 3, dn), "right": True}),
        ("6", X_M6[1] + RCB, T_ - HCB, L, T_, L + 9.5, T_ - HCB / 2, K.V, {}),
        ("10", L, 0, L, T_, L + 14.5, T_ / 2, K.V, {}),
    ]


def local_view(d2, T=None):
    """местный разрез Б–Б по мелкому отверстию (z=−6,5): кусок пластины у левого торца, справа обрыв."""
    wave = K.break_line([(11.5, 0), (11.5, T_)])
    xl, xr = X_EX - RSM, X_EX + RSM
    left = [(0, 0), (xl, 0), (xl, T_ - CH), (xl - CH, T_), (0, T_)]
    K.hatch(d2, [left, [(xr + CH, T_), (xr, T_ - CH), (xr, 0)] + wave], step=1.5)       # та же деталь — штриховка как на А–А
    K.poly(d2, left, 1)
    K.poly(d2, [(wave[-1][0], T_), (xr + CH, T_), (xr, T_ - CH), (xr, 0), (wave[0][0], 0)], 1, closed=False)
    K.poly(d2, wave, 2, closed=False)
    for y, r in ((0, RSM), (T_ - CH, RSM), (T_, RSM + CH)):
        d2.ksLineSeg(X_EX - r, y, X_EX + r, y, 1)
    O.put_axis(T, d2, X_EX, -2, X_EX, T_ + 1.5)
    d2.ksText(X_EX + 1.3, T_ + 2.0, 0, O.H_POS, 1, 0, "Б–Б")
    dn, sh = -6.0, xr + 3
    if FIT_ROUGH:                                    # знак — на продолжении полки, за надписью
        d2.ksLineSeg(sh + 5.0, dn, sh + 18.0, dn, 2)
        O.put_rough(T, d2, sh + 6.5, dn, FIT_ROUGH)
    return [("Ø5 под втулки", xl, 0, xr, 0, X_EX, dn, K.H,
             {"diam": True, "under": "2 отв.", "shelf": (sh, dn), "right": True}),
            ("1x45 (Ø5 под втулки)", xr, T_ - CH, xr + CH, T_, 16.2, T_ - 8, K.V,
             {"suffix": "×45°", "along": True})]


def top_view(d2, T=None):
    """вид сверху: x вправо, вверх на листе — назад (−z)."""
    outline_top(d2)
    left_holes_top(d2, T)
    for vy in (ROW, -ROW):
        for x, r, rc in ((X_M6[0], RCL, RCB), (X_D5, R5, R5 + CH), (X_M6[1], RCL, RCB)):
            d2.ksCircle(x, vy, r, 1)
            d2.ksCircle(x, vy, rc, 1)
            O.put_centre(T, d2, x, vy, rc + 1.0)
    O.put_axis(T, d2, -1.5, 0, L + 1, 0)

    # надписи — по одной: если какая-то не вышла, размеры вида всё равно встанут
    for what, put in (
            ("R5", lambda: O.put_radius(T, d2, RP, W - RP, RP, 135, (-3.0, 23.5), under="2 места", right=False)),
            ("линия разреза А–А", lambda: O.put_cut(T, d2, (-12.5, -ROW), (59.7, -ROW), "А")),
            ("линия разреза Б–Б", lambda: O.put_cut(T, d2, (-12.5, Z_SMALL), (17.5, Z_SMALL), "Б"))):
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
        ("30", X_M6[1], ROW, X_M6[1], -ROW, 54.5, 0, K.V, {}),
        ("44", L, W, L, -W, 58.6, 0, K.V, {}),
    ]


# ---------------------------------------------------------------------------
def stamp_cols():
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: SCALE_TXT,
            9: K.GROUP, 110: K.DEVELOPER, 111: K.CHECKER}


def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = K.new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    views = (SX, SY, "А-А", section_view), (BX, BY, "Б-Б", local_view), (TX, TY, "Вид сверху", top_view)
    for number, (x, y, name, func) in enumerate(views, 1):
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
        O.spec_rough(api7, doc, SPEC_ROUGH, warn, add_sign=bool(FIT_ROUGH))
    if TT:
        O.tech_demand(api7, doc, TT, warn, numbered=len(TT) > 1, box=TT_BOX)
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
