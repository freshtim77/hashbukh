# -*- coding: utf-8 -*-
"""
Винт 04.054.002 — чертежи в КОМПАС-3D v24.

создаёт рядом со скриптом:
  1) "04.054.002 Винт.cdw"               — А4, М 2:1: главный вид с местным разрезом головки,
                                            резьба, рифление, размеры, шероховатость, ТТ, штамп
  2) "04.054.002 Винт - аксонометрия.cdw" — изометрия из модели с осями x, y, z

для аксонометрии нужна модель "04.054.002 Винт.m3d" (её делает vint.py).
рядом со скриптом должен лежать oform7.py — инструменты оформления.

запуск:
  python vint_drawings.py        — оба файла
  python vint_drawings.py main   — только чертёж
  python vint_drawings.py iso    — только аксонометрия
"""

import math
import os
import sys
import traceback

import oform7 as O

# ================= размеры детали (как в vint.py) =================
L = 80.0
R_S = 4.0           # стержень M8
R_MINOR = 3.4       # тонкая линия резьбы (внутренний диаметр M8 ~ 6,8)
THREAD_L = 44.0
X_C = 56.0          # начало буртика
R_C = 8.0           # буртик Ø16
X_H = 66.0          # начало головки
R_H = 13.0          # головка Ø26
R_R = 11.0          # выточка Ø22
RECESS_DEPTH = 5.0
CH = 1.0
# линия обрыва местного разреза: от торца головки у буртика наискосок к правому торцу, чуть ниже оси — как на листе
CUT = ((66.0, -10.6), (69.0, -7.6), (72.5, -5.4), (76.0, -3.4), (80.0, -1.6))
KNURL_Y = 5.0       # рифление показываем не на всей головке, а у образующей (ГОСТ 2.305 так разрешает)

# ================= штамп =================
NAME = "Винт"
MARKING = "04.054.002"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "2:1"
DEVELOPER = "Овчаренко Т.Д."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"
MASS = "0,08"                  # кг, посчитано по размерам, плотность 7,85 г/см3

# ================= надписи =================
KNURL_1 = "Рифление косое 1,0"      # шаг 1 — по правке препода на листе (было 0,1)
KNURL_2 = "ГОСТ 21474-75"
THREAD_ROUGH = "Ra 1,6"             # на резьбе, как на листе
SPEC_ROUGH = "Ra 6,3"               # остальное, в правом верхнем углу с «(√)». НА ЛИСТЕ ВИНТА ЕГО НЕТ,
                                    # взято с листа зажима; не нужно — поставь SPEC_ROUGH = ""
TT = ["Общие допуски по ГОСТ 30893.1: H14, h14, ±IT14/2."]   # типовой пункт, на листе его не было

# ================= компоновка =================
VIEW_X, VIEW_Y = 30.0, 170.0   # где на листе лежит левый торец винта (на оси), мм листа
VIEW_SCALE = 2.0

ISO_X, ISO_Y = 50.0, 205.0     # точка привязки изометрии (левый торец винта), мм листа
ISO_SCALE = 2.0
SCALE_ISO_TXT = "2:1"
AXIS_Z = 50.0                  # длины осей на листе, мм
AXIS_X = 20.0                  # ось x (влево-вниз, 210°)
AXIS_Y = 150.0                 # ось y (вправо-вниз, 330°) — вдоль винта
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
    return {1: NAME, 2: MARKING, 3: MATERIAL, 5: MASS, 6: scale_txt,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


def poly(d2, pts, style=1, closed=True):
    n = len(pts)
    for i in range(n if closed else n - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d2.ksLineSeg(x1, y1, x2, y2, style)


# ---------------------------------------------------------------------------
def wave_points(amp=0.35, waves=2.5):
    """линия обрыва местного разреза на головке: плавная кривая через точки CUT с небольшой волной."""
    pts = [CUT[0]] + list(CUT) + [CUT[-1]]
    path = []
    for (x0, y0), (x1, y1), (x2, y2), (x3, y3) in zip(pts, pts[1:], pts[2:], pts[3:]):
        for i in range(12):
            t = i / 12.0
            path.append(tuple(0.5 * (2 * b1 + (c - a0) * t + (2 * a0 - 5 * b1 + 4 * c - d) * t * t
                                     + (3 * b1 - a0 - 3 * c + d) * t ** 3)
                              for a0, b1, c, d in ((x0, x1, x2, x3), (y0, y1, y2, y3))))
    path.append(CUT[-1])
    res, n = [path[0]], len(path) - 1
    for i in range(1, n):
        (xa, ya), (xb, yb) = path[i - 1], path[i + 1]
        ln, off = math.hypot(xb - xa, yb - ya), amp * math.sin(2 * math.pi * waves * i / n)
        res.append((path[i][0] - (yb - ya) / ln * off, path[i][1] + (xb - xa) / ln * off))
    return res + [path[-1]]


def cut_split(wave):
    """линия обрыва до дна выточки и её высота на этом дне: дальше вправо металла в разрезе нет."""
    xr = L - RECESS_DEPTH
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(wave, wave[1:])):
        if x1 <= xr <= x2:
            y = y1 + (y2 - y1) * (xr - x1) / (x2 - x1)
            return wave[:i + 1] + [(xr, y)], y
    raise ValueError("линия обрыва не доходит до выточки")


def cut_y(wave, x):
    """высота линии обрыва на данном x."""
    for (x1, y1), (x2, y2) in zip(wave, wave[1:]):
        if x1 <= x <= x2:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    raise ValueError("x вне линии обрыва")


def clip_segment(x0, y0, dx, dy, xmin, xmax, ymin, ymax):
    """обрезка бесконечной прямой (x0,y0)+t(dx,dy) прямоугольником; None если не пересекает."""
    t0, t1 = -1e9, 1e9
    for p, q in ((-dx, x0 - xmin), (dx, xmax - x0), (-dy, y0 - ymin), (dy, ymax - y0)):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
    if t0 >= t1:
        return None
    return (x0 + t0 * dx, y0 + t0 * dy, x0 + t1 * dx, y0 + t1 * dy)


def geometry(d2, T=None):
    # ---- наружный контур: снизу и сверху одинаковый ----
    half = [(0, 0), (0, R_S - CH), (CH, R_S), (X_C, R_S), (X_C, R_C - CH), (X_C + CH, R_C), (X_H, R_C),
            (X_H, R_H - CH), (X_H + CH, R_H), (L - CH, R_H), (L, R_H - CH), (L, 0)]
    poly(d2, half, 1, closed=False)
    poly(d2, [(x, -y) for x, y in half], 1, closed=False)

    # ---- местный разрез головки: видно выточку Ø22 ----
    wave = wave_points()
    metal, y_rec = cut_split(wave)
    xr = L - RECESS_DEPTH
    poly(d2, [(L, -R_R), (xr, -R_R), (xr, y_rec)], 1, closed=False)
    poly(d2, wave, 2, closed=False)
    region = metal + [(xr, -R_R), (L, -R_R), (L, -(R_H - CH)), (L - CH, -R_H), (X_H + CH, -R_H), (X_H, -(R_H - CH))]
    try:
        d2.ksHatch(0, 45, 1.5, 0, 0, 0)
        poly(d2, region, 1, closed=True)
        d2.ksEndObj()
    except Exception:
        warn("штриховка разреза")

    # кромки фасок и торцы (видимые); на головке — до линии обрыва
    d2.ksLineSeg(CH, -R_S, CH, R_S, 1)                 # фаска стержня
    d2.ksLineSeg(X_C, -R_S, X_C, R_S, 1)               # торец буртика перед стержнем
    d2.ksLineSeg(X_C + CH, -R_C, X_C + CH, R_C, 1)     # фаска буртика
    d2.ksLineSeg(X_H, -R_C, X_H, R_C, 1)               # торец головки перед буртиком
    for x in (X_H + CH, L - CH):                       # фаски головки
        d2.ksLineSeg(x, cut_y(wave, x), x, R_H, 1)

    # резьба M8: граница — сплошная основная, внутренний диаметр — тонкая
    d2.ksLineSeg(THREAD_L, -R_S, THREAD_L, R_S, 1)
    x0 = CH - (R_S - R_MINOR)                          # от скоса фаски, а не от торца
    d2.ksLineSeg(x0, R_MINOR, THREAD_L, R_MINOR, 2)
    d2.ksLineSeg(x0, -R_MINOR, THREAD_L, -R_MINOR, 2)

    # рифление косое: тонкие наклонные линии между кромками фасок
    try:
        xmin, xmax, ymin, ymax = X_H + CH, L - CH, KNURL_Y, R_H
        dx, dy = math.cos(math.radians(60)), math.sin(math.radians(60))
        step = 1.2
        for k in range(-40, 41):
            seg = clip_segment(xmin + k * step, ymin, dx, dy, xmin, xmax, ymin, ymax)
            if seg:
                d2.ksLineSeg(seg[0], seg[1], seg[2], seg[3], 2)
    except Exception:
        warn("линии рифления")

    O.put_axis_gaps(T, d2, 0, (-3, 26, 31, 46, 51.5, L + 2))      # разрывы под числами M8 и Ø16


# ---------------------------------------------------------------------------
def dim_list():
    H, V, deg = "H", "V", "×45°"
    return [
        ("80", 0, -(R_S - CH), L, -(R_H - CH), L / 2, -27, H, {}),
        ("24", X_C, -(R_C - CH), L, -(R_H - CH), (X_C + L) / 2, -22, H, {}),
        ("10", X_C, -(R_C - CH), X_H, -R_C, X_C + 5, -17.5, H, {}),
        ("5", L - RECESS_DEPTH, -R_R, L, -R_R, L - 2.5, -17.5, H, {}),
        ("44", 0, R_S - CH, THREAD_L, R_S, THREAD_L / 2, 17, H, {}),
        ("M8", 30, R_S, 30, -R_S, 30, 0, V, {"prefix": "M"}),
        ("Ø16", X_C + CH, R_C, X_C + CH, -R_C, 51, 0, V, {"diam": True}),
        ("Ø26", X_H + CH, R_H, X_H + CH, -R_H, X_H - 4.0, 0, V, {"diam": True}),
        # фасок 1×45° на детали четыре: одна на стержне, одна на буртике и две на головке
        ("1x45 (стержень)", 0, -(R_S - CH), CH, -R_S, 6, -10, H, {"suffix": deg}),
        ("1x45 (буртик)", X_C, -(R_C - CH), X_C + CH, -R_C, X_C - 5, -12.5, H, {"suffix": deg}),
        ("1x45 (головка)", L - CH, R_H, L, R_H - CH, L - 6, 23, H, {"suffix": deg, "under": "2 фаски"}),
    ]


def signs(d2, T=None):
    """выноска рифления и шероховатость резьбы — инструментами из меню «Обозначения»."""
    O.put_half_diam(T, d2, L + 5.0, -R_R, 2.0, 2 * R_R, base=L)           # Ø22 выточки: видна только в разрезе — размер с обрывом, сбоку
    O.put_leader(T, d2, 67.5, R_H, 58.0, 26.5, KNURL_1, KNURL_2, right=False)
    if THREAD_ROUGH:
        O.put_rough(T, d2, 10.0, R_S, THREAD_ROUGH)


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

    geometry(d2, T)

    try:
        O.put_dims(api7, c, view, dim_list(), warn, scale=VIEW_SCALE)
    except Exception:
        warn("размеры (все) — " + traceback.format_exc().splitlines()[-1])

    try:
        signs(d2, T)
    except Exception:
        warn("выноска рифления и шероховатость — " + traceback.format_exc().splitlines()[-1])

    fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))
    if SPEC_ROUGH:
        O.spec_rough(api7, doc, SPEC_ROUGH, warn, add_sign=bool(THREAD_ROUGH))
    if TT:
        O.tech_demand(api7, doc, TT, warn, numbered=len(TT) > 1)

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
        warn("нет модели {} — сначала запусти vint.py".format(MODEL_PATH))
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
