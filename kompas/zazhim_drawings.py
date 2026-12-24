# -*- coding: utf-8 -*-
"""
Зажим 04.054.003 — чертежи в КОМПАС-3D v24.

создаёт два файла рядом со скриптом:
  1) "04.054.003 Зажим.cdw"               — чертёж А4, М 2:1: главный вид (фронтальный разрез) + вид слева,
                                            размеры, шероховатость, технические требования, штамп
  2) "04.054.003 Зажим - аксонометрия.cdw" — лист А4 с изометрией (ассоциативный вид из модели)

для изометрии нужна модель "04.054.003 Зажим.m3d" рядом со скриптом
(её создаёт zazhim.py). рядом со скриптом должен лежать oform7.py — инструменты оформления.

запуск:  python zazhim_drawings.py
"""

import math
import os
import sys
import traceback

import oform7 as O

# ================= размеры детали (как в zazhim.py) =================
L = 43.0
R = 10.0
CH = 1.0
R_HOLE = 4.0
R_BORE = 7.0
BORE_DEPTH = 15.0
CONE_ANGLE = 120.0
H_TOP = 26.0
H_BEVEL = 15.0
BEVEL_ANGLE = 20.0
X_INNER = L - 32.0
TOOTH_W = 3.0
TOOTH_H = 8.0

# ================= штамп =================
NAME = "Зажим"
MARKING = "04.054.003"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "2:1"
DEVELOPER = "Овчаренко Т.Д."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"
MASS = "0,11"                 # кг, посчитано по размерам, плотность 7,85 г/см3

# ================= то, что над штампом и в углу =================
SPEC_ROUGH = "Ra 6,3"         # правый верхний угол, как на листе; других знаков нет — поэтому без «(√)»
TT = ["Общие допуски по ГОСТ 30893.1: H14, h14, ±IT14/2."]   # типовой пункт, на листе его не было

# ================= компоновка листа =================
VIEW_X, VIEW_Y = 32.0, 165.0  # где на листе лежит начало координат главного вида (мм листа)
VIEW_SCALE = 2.0
CX = 68.0                     # центр вида слева (в мм модели, в той же системе вида)

ISO_X, ISO_Y = 105.0, 165.0   # точка привязки изометрии на листе (= начало осей x, y, z)
ISO_SCALE = 2.0
AXIS_LEN_Z = 75.0             # длина оси z на листе, мм
AXIS_LEN_XY = 80.0            # длина осей x и y на листе, мм
AXIS_TEXT_H = 5.0             # высота подписей осей, мм

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))
DRAWING_PATH = os.path.join(HERE, "{} {}.cdw".format(MARKING, NAME))
ISO_PATH = os.path.join(HERE, "{} {} - аксонометрия.cdw".format(MARKING, NAME))

problems = []  # что не получилось сделать автоматически


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


# ---------------------------------------------------------------------------
def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    c = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    c3 = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)

    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(
            api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, app, api7, c, c3


def const(c, names, default=None):
    for n in names:
        if hasattr(c, n):
            return getattr(c, n)
    return default


def new_drawing(app, api7, c):
    doc = app.Documents.AddWithDefaultSettings(const(c, ["ksDocumentDrawing"], 1), True)
    doc2d7 = api7.IKompasDocument2D(doc)
    # лист А4 вертикально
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
    """columns: {номер графы: текст}"""
    # способ 1: API7
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        for col, txt in columns.items():
            stamp.Text(col).Str = txt
        stamp.Update()
        return
    except Exception:
        pass
    # способ 2: API5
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


def stamp_cols():
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: SCALE_TXT,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


# ---------------------------------------------------------------------------
def poly(d2, pts, style=1, closed=True):
    n = len(pts)
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d2.ksLineSeg(x1, y1, x2, y2, style)


def hatch(d2, pts):
    # штриховка «металл», 45°, шаг 1.5 мм (в масштабе вида)
    d2.ksHatch(0, 45, 1.5, 0, 0, 0)
    poly(d2, pts, 1)
    d2.ksEndObj()


def geometry_main_and_left(d2, T=None):
    x_bev = (H_TOP - H_BEVEL) * math.tan(math.radians(BEVEL_ANGLE))
    x_bore = L - BORE_DEPTH
    x_cone = x_bore - (R_BORE - R_HOLE) / math.tan(math.radians(CONE_ANGLE / 2))

    # ---- главный вид: фронтальный разрез по плоскости симметрии ----
    upper = [
        (0, R_HOLE + CH), (0, H_BEVEL), (x_bev, H_TOP),
        (X_INNER + TOOTH_W, H_TOP), (X_INNER + TOOTH_W, H_TOP - TOOTH_H),
        (X_INNER, H_TOP - TOOTH_H), (X_INNER, R),
        (L - CH, R), (L, R - CH), (L, R_BORE),
        (x_bore, R_BORE), (x_cone, R_HOLE), (CH, R_HOLE),
    ]
    lower = [
        (0, -(R_HOLE + CH)), (0, -R), (L - CH, -R), (L, -(R - CH)), (L, -R_BORE),
        (x_bore, -R_BORE), (x_cone, -R_HOLE), (CH, -R_HOLE),
    ]
    for reg in (upper, lower):
        try:
            hatch(d2, reg)
        except Exception:
            warn("штриховка разреза")
            break
    poly(d2, upper, 1)
    poly(d2, lower, 1)

    # видимые кромки за секущей плоскостью
    d2.ksLineSeg(0, -(R_HOLE + CH), 0, R_HOLE + CH, 1)      # кромка фаски на торце
    d2.ksLineSeg(CH, -R_HOLE, CH, R_HOLE, 1)                # конец фаски
    d2.ksLineSeg(x_cone, -R_HOLE, x_cone, R_HOLE, 1)        # начало конуса
    d2.ksLineSeg(x_bore, -R_BORE, x_bore, R_BORE, 1)        # начало расточки
    d2.ksLineSeg(L, -R_BORE, L, R_BORE, 1)                  # кромка расточки на торце

    O.put_axis_gaps(T, d2, 0, (-3, 11, 16, 35, 40, L + 1.5))      # разрывы под числами Ø8 и Ø14

    # ---- вид слева ----
    d2.ksLineSeg(CX - R, 0, CX - R, H_TOP, 1)
    d2.ksLineSeg(CX - R, H_TOP, CX + R, H_TOP, 1)
    d2.ksLineSeg(CX + R, H_TOP, CX + R, 0, 1)
    d2.ksArcBy3Points(CX - R, 0, CX, -R, CX + R, 0, 1)     # R10
    d2.ksLineSeg(CX - R, H_BEVEL, CX + R, H_BEVEL, 1)       # кромка скоса
    d2.ksCircle(CX, 0, R_HOLE, 1)                           # Ø8
    d2.ksCircle(CX, 0, R_HOLE + CH, 1)                      # фаска
    O.put_axis(T, d2, CX - R - 2, 0, CX + R + 2, 0)
    O.put_axis(T, d2, CX, -R - 3, CX, H_TOP + 3)

    return x_bev, x_bore


# ---------------------------------------------------------------------------
def dim_list(x_bore):
    H, V, deg = "H", "V", {"suffix": "×45°"}
    return [
        ("43", 0, -R, L, -(R - CH), L / 2, -22, H, {}),
        # надписи фасок — внутрь, как на листе (слева до рамки мало места)
        ("1x45 (отверстие)", 0, -(R_HOLE + CH), CH, -R_HOLE, 7, -15, H, deg),
        ("1x45 (наружная)", L - CH, -R, L, -(R - CH), L - 8, -15, H, deg),
        ("32", X_INNER, H_TOP - TOOTH_H, L, R - CH, (X_INNER + L) / 2, 32, H, {}),
        ("15 (расточка)", x_bore, R_BORE, L, R_BORE, (x_bore + L) / 2, 14, H, {}),
        ("3", X_INNER, H_TOP - TOOTH_H, X_INNER + TOOTH_W, H_TOP - TOOTH_H, X_INNER + 1.5, 13, H, {}),
        ("8", X_INNER + TOOTH_W, H_TOP, X_INNER + TOOTH_W, H_TOP - TOOTH_H, X_INNER + TOOTH_W + 7, 22, V, {}),
        ("Ø20", L - CH, R, L - CH, -R, 48, 0, V, {"diam": True}),
        ("Ø14", 39, R_BORE, 39, -R_BORE, 39, 0, V, {"diam": True}),
        ("Ø8", 15, R_HOLE, 15, -R_HOLE, 15, 0, V, {"diam": True}),
        ("26", CX - R, H_TOP, CX - R, 0, CX - R - 5, H_TOP / 2, V, {}),
        ("15 (вид слева)", CX + R, H_BEVEL, CX + R, 0, CX + R + 6, H_BEVEL / 2, V, {}),
    ]


def radius_10(d2, T):
    a = math.radians(-60)
    px, py = CX + R * math.cos(a), R * math.sin(a)
    shelf = (CX + 8.0, -15.0)                               # полка снаружи, как на листе

    def manual():
        O.line_leader(d2, px, py, shelf[0], shelf[1], "R10", k=1.0 / VIEW_SCALE)
    if T is None:
        manual()
    else:
        T.radial(CX, 0, R, -60, shelf=shelf, manual_args=manual)


def angle_20(kompas, c, d2):
    """угловой размер 20° через API5: вершина (0, 15), между скосом и вертикалью."""
    p = kompas.GetParamStruct(c.ko_ADimParam)            # у самого ksADimParam метода Init() нет
    s = p.GetSPar()
    s.Init()
    s.xc, s.yc = 0.0, H_BEVEL
    s.ang1 = 90.0 - BEVEL_ANGLE
    s.ang2 = 90.0
    s.rad = 20.0
    try:
        s.dir = 1
    except Exception:
        pass
    p.GetDPar().Init()
    tp = p.GetTPar()
    try:
        tp.Init(False)
    except Exception:
        tp.Init()
    flag = getattr(c, "_AUTONOMINAL", None)
    if flag is not None:
        tp.SetBitFlagValue(flag, True)
    if not d2.ksAngDimension(p):
        raise RuntimeError("ksAngDimension вернул 0")


# ---------------------------------------------------------------------------
def make_drawing(kompas, app, api7, c):
    print("1) чертёж...")
    doc, doc2d7 = new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()

    vp = kompas.GetParamStruct(c.ko_ViewParam)
    vp.Init()
    vp.x, vp.y = VIEW_X, VIEW_Y
    vp.scale_ = VIEW_SCALE
    vp.angle = 0
    vp.name = "Вид 1"
    d2.ksCreateSheetView(vp, 1)

    T = None
    try:
        view = doc2d7.ViewsAndLayersManager.Views.ActiveView
        T = O.Tools(kompas, api7, c, d2, view, warn, None, scale=VIEW_SCALE)
    except Exception:
        warn("инструменты оформления — " + traceback.format_exc().splitlines()[-1])

    x_bev, x_bore = geometry_main_and_left(d2, T)

    try:
        O.put_dims(api7, c, view, dim_list(x_bore), warn, scale=VIEW_SCALE)
        radius_10(d2, T)
    except Exception:
        warn("размеры (все) — " + traceback.format_exc().splitlines()[-1])

    try:
        angle_20(kompas, c, d2)
    except Exception:
        warn("угловой размер 20° (запусти add_angle_20.py и скинь вывод) — "
             + traceback.format_exc().splitlines()[-1])

    fill_stamp(kompas, doc, c, stamp_cols())
    if SPEC_ROUGH:
        O.spec_rough(api7, doc, SPEC_ROUGH, warn, add_sign=False)
    if TT:
        O.tech_demand(api7, doc, TT, warn, numbered=len(TT) > 1)

    try:
        doc.SaveAs(DRAWING_PATH)
        print("  сохранено:", DRAWING_PATH)
    except Exception:
        warn("сохранение чертежа (сохрани руками)")


def iso_axes(d2):
    """аксонометрические оси по ГОСТ 2.317 (изометрия): z — вверх, x — 210°, y — 330°.
    рисуются тонкими линиями из точки привязки вида (начало координат модели)
    на листе, в мм листа, с подписями x, y, z на концах."""
    d2.ksOpenView(0)  # системный вид = координаты листа
    ox, oy = ISO_X, ISO_Y
    axes = [
        ("z", 90.0, AXIS_LEN_Z),
        ("x", 210.0, AXIS_LEN_XY),
        ("y", 330.0, AXIS_LEN_XY),
    ]
    for label, ang, length in axes:
        a = math.radians(ang)
        ex, ey = ox + length * math.cos(a), oy + length * math.sin(a)
        d2.ksLineSeg(ox, oy, ex, ey, 2)  # стиль 2 = тонкая
        # подпись чуть дальше конца оси
        tx = ox + (length + 4) * math.cos(a) - 1.5
        ty = oy + (length + 4) * math.sin(a) - 2.5
        d2.ksText(tx, ty, 0, AXIS_TEXT_H, 1, 0, label)


def make_iso(kompas, app, api7, c):
    print("2) аксонометрия...")
    if not os.path.exists(MODEL_PATH):
        warn("нет модели {} — сначала запусти zazhim.py".format(MODEL_PATH))
        return
    doc, doc2d7 = new_drawing(app, api7, c)

    try:
        views = doc2d7.ViewsAndLayersManager.Views
        v = views.Add(const(c, ["vt_Arbitrary"]))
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
        # запасной путь через API5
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
        warn("оси x, y, z на аксонометрии — " + traceback.format_exc().splitlines()[-1])

    fill_stamp(kompas, doc, c, stamp_cols())

    try:
        doc.SaveAs(ISO_PATH)
        print("  сохранено:", ISO_PATH)
    except Exception:
        warn("сохранение аксонометрии (сохрани руками)")


def main():
    print("материал в скрипте:", MATERIAL)
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    # python zazhim_drawings.py iso   -> только аксонометрия
    # python zazhim_drawings.py main  -> только основной чертёж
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
