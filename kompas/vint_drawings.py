# -*- coding: utf-8 -*-
"""
Винт 04.054.002 — чертежи в КОМПАС-3D v24.

создаёт рядом со скриптом:
  1) "04.054.002 Винт.cdw"               — А4, М 2:1: главный вид с местным разрезом головки,
                                            резьба, рифление, размеры, штамп
  2) "04.054.002 Винт - аксонометрия.cdw" — изометрия из модели с осями x, y, z

для аксонометрии нужна модель "04.054.002 Винт.m3d" (её делает vint.py).

запуск:
  python vint_drawings.py        — оба файла
  python vint_drawings.py main   — только чертёж
  python vint_drawings.py iso    — только аксонометрия
"""

import math
import os
import sys
import traceback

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
X_WAVE = 60.0       # где проходит волнистая линия местного разреза (в буртике)

# ================= штамп =================
NAME = "Винт"
MARKING = "04.054.002"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "2:1"
DEVELOPER = "Овчаренко П.Д."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"
KNURL_1 = "Рифление косое 0,1"
KNURL_2 = "ГОСТ 21474-75"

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
    return {1: NAME, 2: MARKING, 3: MATERIAL, 6: scale_txt,
            9: GROUP, 110: DEVELOPER, 111: CHECKER}


def poly(d2, pts, style=1, closed=True):
    n = len(pts)
    for i in range(n if closed else n - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d2.ksLineSeg(x1, y1, x2, y2, style)


# ---------------------------------------------------------------------------
def wave_points():
    """волнистая линия обрыва в буртике: от оси до нижней образующей."""
    pts = []
    n = 16
    for i in range(n + 1):
        y = -R_C * i / n
        x = X_WAVE + 0.7 * math.sin(math.pi * 2 * i / n)
        pts.append((x, y))
    return pts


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


def geometry(d2):
    # ---- верхняя половина: вид ----
    upper = [
        (0, 0), (0, R_S - CH), (CH, R_S), (X_C, R_S),
        (X_C, R_C - CH), (X_C + CH, R_C), (X_H, R_C),
        (X_H, R_H - CH), (X_H + CH, R_H), (L - CH, R_H), (L, R_H - CH), (L, 0),
    ]
    poly(d2, upper, 1, closed=False)

    # ---- нижняя половина: вид до волнистой линии, дальше разрез ----
    lower = [
        (0, 0), (0, -(R_S - CH)), (CH, -R_S), (X_C, -R_S),
        (X_C, -(R_C - CH)), (X_C + CH, -R_C), (X_H, -R_C),
        (X_H, -(R_H - CH)), (X_H + CH, -R_H), (L - CH, -R_H), (L, -(R_H - CH)), (L, -R_R),
        (L - RECESS_DEPTH, -R_R), (L - RECESS_DEPTH, 0),
    ]
    poly(d2, lower, 1, closed=False)

    # кромки фасок (видимые)
    d2.ksLineSeg(CH, -R_S, CH, R_S, 1)                 # фаска стержня
    d2.ksLineSeg(X_C + CH, -R_C, X_C + CH, R_C, 1)     # фаска буртика
    d2.ksLineSeg(X_H + CH, 0, X_H + CH, R_H, 1)        # фаска головки (слева), только в виде
    d2.ksLineSeg(L - CH, 0, L - CH, R_H, 1)            # фаска головки (справа), только в виде
    d2.ksLineSeg(L, -R_R, L, 0, 1)                     # кромка выточки на торце (видна в разрезе)

    # резьба M8: граница — сплошная основная, внутренний диаметр — тонкая
    d2.ksLineSeg(THREAD_L, -R_S, THREAD_L, R_S, 1)
    d2.ksLineSeg(0, R_MINOR, THREAD_L, R_MINOR, 2)
    d2.ksLineSeg(0, -R_MINOR, THREAD_L, -R_MINOR, 2)

    # волнистая линия местного разреза
    wave = wave_points()
    poly(d2, wave, 2, closed=False)

    # штриховка разреза (нижняя половина буртика справа от волны + головка с выточкой)
    region = wave + [
        (X_H, -R_C), (X_H, -(R_H - CH)), (X_H + CH, -R_H), (L - CH, -R_H),
        (L, -(R_H - CH)), (L, -R_R), (L - RECESS_DEPTH, -R_R), (L - RECESS_DEPTH, 0),
    ]
    try:
        d2.ksHatch(0, 45, 1.5, 0, 0, 0)
        poly(d2, region, 1, closed=True)
        d2.ksEndObj()
    except Exception:
        warn("штриховка разреза")

    # рифление косое: тонкие наклонные линии на головке (верхняя половина, нижняя — в разрезе)
    try:
        # на всю видимую (верхнюю) половину головки между кромками фасок
        xmin, xmax, ymin, ymax = X_H + CH, L - CH, 0.0, R_H
        dx, dy = math.cos(math.radians(60)), math.sin(math.radians(60))
        step = 1.2
        k = -40
        while k <= 40:
            seg = clip_segment(xmin + k * step, ymin, dx, dy, xmin, xmax, ymin, ymax)
            if seg:
                d2.ksLineSeg(seg[0], seg[1], seg[2], seg[3], 2)
            k += 1
    except Exception:
        warn("линии рифления")

    # осевая
    d2.ksLineSeg(-3, 0, L + 3, 0, 3)


# ---------------------------------------------------------------------------
def dims(api7, c, view):
    sc = api7.ISymbols2DContainer(view)
    H = const(c, ["ksLinDHorizontal"], 0)
    V = const(c, ["ksLinDVertical"], 1)
    DIAM = const(c, ["ksDimSDiameter", "ksDimSDiametr", "ksDimDiameter"], 1)

    def lin(name, x1, y1, x2, y2, x3, y3, orient, diam=False, prefix=None, suffix=None, under=None):
        try:
            d = sc.LineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2, d.X3, d.Y3 = x1, y1, x2, y2, x3, y3
            d.Orientation = orient
            if diam or prefix or suffix or under:
                t = api7.IDimensionText(d)
                if diam:
                    t.Sign = DIAM
                if prefix:
                    t.Prefix.Str = prefix
                if suffix:
                    t.Suffix.Str = suffix
                if under:
                    try:
                        t.TextUnder.Str = under
                    except Exception:
                        warn("подпись «{}» под размером {} (допиши руками)".format(under, name))
            d.Update()
        except Exception:
            warn("размер " + name)

    deg = "×45°"
    lin("80", 0, -(R_S - CH), L, -(R_H - CH), L / 2, -27, H)
    lin("24", X_C, -(R_C - CH), L, -(R_H - CH), (X_C + L) / 2, -22, H)
    lin("10", X_C, -(R_C - CH), X_H, -R_C, X_C + 5, -17.5, H)
    lin("5", L - RECESS_DEPTH, -R_R, L, -R_R, L - 2.5, -17.5, H)
    lin("44", 0, R_S - CH, THREAD_L, R_S, THREAD_L / 2, 17, H)
    lin("M8", 30, R_S, 30, -R_S, 30, 0, V, prefix="M")
    lin("Ø16", X_C + CH, R_C, X_C + CH, -R_C, 51, 0, V, diam=True)
    lin("Ø26", L - CH, R_H, L - CH, -R_H, 85, 0, V, diam=True)
    lin("1x45 (стержень)", 0, -(R_S - CH), CH, -R_S, 6, -10, H, suffix=deg, under="2 фаски")
    lin("1x45 (буртик)", X_C, -(R_C - CH), X_C + CH, -R_C, X_C - 5, -12.5, H, suffix=deg)
    lin("1x45 (головка)", L - CH, R_H, L, R_H - CH, L - 6, 17, H, suffix=deg, under="2 фаски")


def knurl_leader(d2):
    """выноска «Рифление косое ...» — рисуется на листе (системный вид)."""
    d2.ksOpenView(0)
    # точка на поверхности головки (модель x=68.5, y=13) -> лист
    px, py = VIEW_X + 68.5 * VIEW_SCALE, VIEW_Y + R_H * VIEW_SCALE
    sx, sy = px - 25, py + 32            # излом выноски
    shelf_end = sx - 52
    d2.ksLineSeg(px, py, sx, sy, 2)
    d2.ksLineSeg(sx, sy, shelf_end, sy, 2)
    # стрелка на поверхности
    a = math.atan2(sy - py, sx - px)
    for da in (0.25, -0.25):
        d2.ksLineSeg(px, py, px + 4 * math.cos(a + da), py + 4 * math.sin(a + da), 2)
    d2.ksText(shelf_end + 1, sy + 1, 0, 3.5, 1, 0, KNURL_1)
    d2.ksText(shelf_end + 1, sy - 5, 0, 3.5, 1, 0, KNURL_2)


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

    geometry(d2)

    try:
        dims(api7, c, doc2d7.ViewsAndLayersManager.Views.ActiveView)
    except Exception:
        warn("размеры (все) — " + traceback.format_exc().splitlines()[-1])

    try:
        knurl_leader(d2)
    except Exception:
        warn("выноска рифления — " + traceback.format_exc().splitlines()[-1])

    fill_stamp(kompas, doc, c, stamp_cols(SCALE_TXT))
    problems.append("знак шероховатости Ra 1,6 на резьбе — поставь руками (Оформление → Шероховатость)")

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
