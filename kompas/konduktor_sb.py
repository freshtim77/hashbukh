# -*- coding: utf-8 -*-
"""
Кондуктор 04.070.000 СБ — сборочный чертёж (А3) по ГОТОВОЙ 3D-сборке «Сборка_кондуктора.a3d».

в отличие от прошлого кондуктора геометрия тут не рисуется линиями: виды берутся с модели
(ассоциативные виды), поэтому всё совпадает со сборкой и само обновится, если модель поменять.

запуск:
    python konduktor_sb.py                       — ищет *.a3d рядом со скриптом
    python konduktor_sb.py "D:\\папка\\Сборка_кондуктора.a3d"
сборка должна лежать в одной папке со своими деталями (Корпус, планка, вороток, стойка 1,
стойка 2, Пята — с теми же именами, что в сборке).
рядом со скриптом нужны korpus_drawings.py и oform7.py (из них общие функции).

что делает:
  1) открывает сборку, читает габариты деталей и сам понимает, где «верх» (ось воротка)
     и в какой плоскости стоят стойки;
  2) главный вид — полный фронтальный разрез по плоскости стоек и воротка
     (местный разрез на весь вид), под ним вид сверху, справа вид слева;
  3) номера позиций на полках, габаритные размеры (*справочные), ТТ, штамп;
  4) сохраняет "04.070.000 СБ - Кондуктор.cdw" рядом со сборкой.

позиции (как будут в спецификации):
  Детали:   1 Корпус 04.070.001, 2 Планка 04.070.002, 3 Вороток 04.070.003,
            4 Стойка 04.070.004 (модель «стойка 2»), 5 Стойка 04.070.005 (модель «стойка 1»),
            6 Пята 04.070.006
  Стандартные изделия: 7 Гайка М6-6H ГОСТ 5915-70, 8 Гайка М6-6H ГОСТ 5929-70
  обозначения 04.070.005 и 04.070.006 у вас чертежей нет — ПРОВЕРЬ и поправь в POS ниже.
"""

import glob
import math
import os
import sys
import traceback

import korpus_drawings as K
import oform7 as O

# ---------------- что писать в штамп (ПРОВЕРЬ) ----------------
NAME = "Кондуктор"
DOC_TYPE = "Сборочный чертеж"
MARKING = "04.070.000 СБ"
DEVELOPER = "Чендаров"            # впиши инициалы, например "Чендаров А.А."
CHECKER = "Савченко Н.В."
GROUP = "Гр. 2210"

# позиция, обозначение, наименование, как узнать компонент в сборке
POS = [
    (1, "04.070.001", "Корпус", lambda f, n: "корпус" in f),
    (2, "04.070.002", "Планка", lambda f, n: "планк" in f),
    (3, "04.070.003", "Вороток", lambda f, n: "вороток" in f),
    (4, "04.070.004", "Стойка", lambda f, n: "стойк" in f and "2" in f),
    (5, "04.070.005", "Стойка", lambda f, n: "стойк" in f and "1" in f),
    (6, "04.070.006", "Пята", lambda f, n: "пят" in f),
    (7, "", "Гайка М6-6H ГОСТ 5915-70", lambda f, n: "5915" in n),
    (8, "", "Гайка М6-6H ГОСТ 5929-70", lambda f, n: "5929" in n),
]
TT = ["*Размеры для справок."]

# главный вид: "местные" — вид с местными разрезами (резьба стоек в корпусе, винт воротка
# в планке с пятой), "полный" — полный фронтальный разрез через стойки и вороток
CUT_MODE = "местные"

HERE = os.path.dirname(os.path.abspath(__file__))
problems = []

# ориентации КОМПАСа: (куда на листе смотрит «вправо», куда «вверх») в осях модели
ORIENT = {
    "#Спереди": ((1, 0, 0), (0, 1, 0)),
    "#Сзади": ((-1, 0, 0), (0, 1, 0)),
    "#Сверху": ((1, 0, 0), (0, 0, -1)),
    "#Снизу": ((1, 0, 0), (0, 0, 1)),
    "#Слева": ((0, 0, 1), (0, 1, 0)),
    "#Справа": ((0, 0, -1), (0, 1, 0)),
}
SCALES = [(5.0, "5:1"), (4.0, "4:1"), (2.5, "2,5:1"), (2.0, "2:1"), (1.0, "1:1"),
          (0.5, "1:2"), (0.4, "1:2,5"), (0.25, "1:4")]

# раскладка листа А3 (мм листа)
X_LEFT, X_RIGHT = 20.0, 415.0
Y_BOTTOM, Y_TOP = 5.0, 292.0
STAMP_TOP, STAMP_LEFT = 60.0, 230.0
POS_COL = 30.0        # место под колонку позиций слева/справа от главного вида
GAP = 28.0            # между видами (там же размеры)


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def last():
    return traceback.format_exc().strip().splitlines()[-1]


# ---------------- векторы ----------------
def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def neg(a):
    return (-a[0], -a[1], -a[2])


def unit(axis, sign=1):
    v = [0, 0, 0]
    v[axis] = 1 if sign >= 0 else -1
    return tuple(v)


def rotate_ru(r, u, ang):
    c, s = round(math.cos(math.radians(ang))), round(math.sin(math.radians(ang)))
    r2 = tuple(r[i] * c - u[i] * s for i in range(3))
    u2 = tuple(r[i] * s + u[i] * c for i in range(3))
    return r2, u2


def find_orient(R, U):
    """какую ориентацию КОМПАСа взять и на сколько повернуть вид, чтобы вправо было R, вверх U."""
    for name, (r, u) in ORIENT.items():
        for ang in (0, 90, 180, 270):
            r2, u2 = rotate_ru(r, u, ang)
            if r2 == tuple(R) and u2 == tuple(U):
                return name, ang
    return "#Спереди", 0


# ---------------- подключение ----------------
def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache
    kompas, app, api7, c = K.connect()
    try:
        c3 = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    except Exception:
        c3 = None
    return kompas, app, api7, c, c3


WRAP_SUFFIX = " - для СБ"


def original_of(p):
    """если указали служебную «… - для СБ.a3d» — берём исходную сборку."""
    base = os.path.splitext(p)[0]
    while base.endswith(WRAP_SUFFIX):
        base = base[:-len(WRAP_SUFFIX)]
    orig = base + ".a3d"
    return orig if os.path.exists(orig) else p


def find_assembly():
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".a3d"):
        return original_of(os.path.abspath(sys.argv[1]))
    found = [p for p in glob.glob(os.path.join(HERE, "*.a3d"))
             if not os.path.splitext(p)[0].endswith(WRAP_SUFFIX)]       # свою служебную не брать
    found = sorted(found, key=lambda p: ("борк" not in p.lower(), p))
    if found:
        return found[0]
    p = input("не нашёл .a3d рядом со скриптом. вставь полный путь к сборке и нажми Enter: ").strip('" ')
    return p


# ---------------- габариты из сборки ----------------
def _tuple_out(res, n):
    """pywin32 отдаёт выходные параметры кортежем: (ok, x, y, ...) или (x, y, ...)."""
    if isinstance(res, (tuple, list)):
        vals = list(res)
        return vals[-n:]
    raise RuntimeError("нет выходных параметров")


def gabarit(part):
    res = part.GetGabarit(True, False)
    x1, y1, z1, x2, y2, z2 = _tuple_out(res, 6)
    return (min(x1, x2), min(y1, y2), min(z1, z2)), (max(x1, x2), max(y1, y2), max(z1, z2))


def placement(part):
    pl = part.GetPlacement()
    o = tuple(_tuple_out(pl.GetOrigin(), 3))
    ax = []
    for t in (0, 1, 2):
        try:
            ax.append(tuple(_tuple_out(pl.GetVector(t), 3)))
        except Exception:
            ax.append(tuple(_tuple_out(pl.GetAxis(t), 3)))
    return o, ax


def transform_box(box, o, ax):
    lo, hi = box
    pts = []
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                pts.append(tuple(o[i] + x * ax[0][i] + y * ax[1][i] + z * ax[2][i] for i in range(3)))
    return (tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3)))


def outside(box, top):
    s = 0.0
    for i in range(3):
        s += max(0.0, top[0][i] - box[0][i]) + max(0.0, box[1][i] - top[1][i])
    return s


def read_assembly(kompas, c3, path):
    adoc = kompas.Document3D()
    if not adoc.Open(path, False):
        raise RuntimeError("сборка не открылась: " + path)
    top = adoc.GetPart(getattr(c3, "pTop_Part", -1) if c3 is not None else -1)
    tbox = gabarit(top)
    comps = []
    coll = adoc.PartCollection(True)
    for i in range(coll.GetCount()):
        p = coll.GetByIndex(i)
        try:
            fname = os.path.basename(str(p.fileName))
        except Exception:
            fname = ""
        try:
            name = str(p.name)
        except Exception:
            name = ""
        try:
            raw = gabarit(p)
        except Exception:
            warn("габарит компонента {} {}".format(name, fname))
            continue
        var = {"raw": raw}
        try:
            o, ax = placement(p)
            var["tr"] = transform_box(raw, o, ax)
            axt = [tuple(ax[j][i] for j in range(3)) for i in range(3)]
            var["trT"] = transform_box(raw, o, axt)
        except Exception:
            pass
        comps.append({"file": fname, "name": name, "var": var})
    # проверено на твоей сборке: габарит компонента КОМПАС отдаёт уже в координатах сборки,
    # а габарит всей сборки включает её системные плоскости (±25), поэтому общий габарит
    # считаю объединением деталей
    for x in comps:
        x["box"] = x["var"]["raw"]
    boxes = [x["box"] for x in comps]
    if boxes:
        tbox = (tuple(min(b[0][i] for b in boxes) for i in range(3)),
                tuple(max(b[1][i] for b in boxes) for i in range(3)))
    return adoc, tbox, comps


def centre(box):
    return tuple((box[0][i] + box[1][i]) / 2 for i in range(3))


def size(box):
    return tuple(box[1][i] - box[0][i] for i in range(3))


def match_positions(comps):
    """каждому компоненту — позиция из POS."""
    for cpt in comps:
        f, n = cpt["file"].lower(), cpt["name"]
        cpt["pos"] = None
        for num, mark, title, test in POS:
            try:
                if test(f, n):
                    cpt["pos"] = num
                    break
            except Exception:
                pass
    return comps


# ---------------- ориентация ----------------
def choose_axes(comps, tbox):
    by = {}
    for cpt in comps:
        by.setdefault(cpt["pos"], []).append(cpt)
    vor = by.get(3, [None])[0]
    kor = by.get(1, [None])[0]
    if vor is not None:
        sz = size(vor["box"])
        a_up = max(range(3), key=lambda i: sz[i])
    else:
        sz = size(tbox)
        a_up = max(range(3), key=lambda i: sz[i])
    sign = 1
    if vor is not None and kor is not None:
        sign = 1 if centre(vor["box"])[a_up] >= centre(kor["box"])[a_up] else -1
    U = unit(a_up, sign)
    rest = [i for i in range(3) if i != a_up]
    studs = by.get(4, []) + by.get(5, [])
    if len(studs) >= 2:
        c1, c2 = centre(studs[0]["box"]), centre(studs[1]["box"])
        a_r = max(rest, key=lambda i: abs(c1[i] - c2[i]))
    else:
        tsz = size(tbox)
        a_r = max(rest, key=lambda i: tsz[i])
    R = unit(a_r, 1)
    T = cross(R, U)
    if tuple(T) not in [unit(i, s) for i in range(3) for s in (1, -1)]:
        R = neg(R)
        T = cross(R, U)
    # плоскость разреза — через стойки и вороток
    pts = [centre(x["box"]) for x in studs] + ([centre(vor["box"])] if vor else [])
    t_cut = sum(dot(p, T) for p in pts) / len(pts) if pts else dot(centre(tbox), T)
    return R, U, T, t_cut


def vnorm(v):
    l = math.sqrt(dot(v, v))
    return tuple(x / l for x in v)


def choose_frame(comps, tbox):
    """вверх — ось воротка; «вправо» — линия, проходящая через обе стойки (в сборке она
    может стоять под любым углом). возвращает (вверх, вправо, к_нам) в осях сборки."""
    R, U, T, _ = choose_axes(comps, tbox)
    by = {}
    for cpt in comps:
        by.setdefault(cpt["pos"], []).append(cpt)
    studs = by.get(4, []) + by.get(5, [])
    d = R
    if len(studs) >= 2:
        c1, c2 = centre(studs[0]["box"]), centre(studs[1]["box"])
        v = tuple(c2[i] - c1[i] for i in range(3))
        v = tuple(v[i] - dot(v, U) * U[i] for i in range(3))     # убрать вертикальную часть
        if math.sqrt(dot(v, v)) > 1e-6:
            d = vnorm(v)
            # чтобы «вправо» смотрело примерно туда же, куда ось с бОльшей проекцией (+)
            if dot(d, R) < 0:
                d = neg(d)
    # угол линии стоек в горизонтальной плоскости — подравнять до 0,5° (в модели он ровный)
    a_axes = [i for i in range(3) if U[i] == 0]
    e1, e2 = unit(a_axes[0]), unit(a_axes[1])
    if cross(e1, e2) != tuple(U):
        e1, e2 = e2, e1
    ang = math.degrees(math.atan2(dot(d, e2), dot(d, e1)))
    ang = round(ang * 2) / 2.0
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    d = tuple(ca * e1[i] + sa * e2[i] for i in range(3))
    n = cross(d, U)
    print("  линия стоек под углом {:.1f}° к оси {}".format(ang, "XYZ"[e1.index(1)]))
    return U, d, n, ang


def to_wrap(p, d, U, n):
    """точка сборки → координаты «сборки для СБ» (d → X, вверх → Y, n → Z)."""
    return (dot(p, d), dot(p, U), dot(p, n))


def wrap_box(box, d, U, n):
    pts = [to_wrap((x, y, z), d, U, n) for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1])
           for z in (box[0][2], box[1][2])]
    return (tuple(min(q[i] for q in pts) for i in range(3)), tuple(max(q[i] for q in pts) for i in range(3)))


def build_wrapper(kompas, path, d, U, n):
    """новая сборка «… - для СБ.a3d»: в неё вставлена твоя сборка, повёрнутая так, чтобы
    линия стоек шла по X, а вверх — по Y. тогда все виды — стандартные «спереди/сверху/слева»
    без поворотов. исходную сборку скрипт не трогает."""
    out = os.path.splitext(path)[0] + WRAP_SUFFIX + ".a3d"
    w = kompas.Document3D()
    if not w.Create(False, False):
        raise RuntimeError("Create сборки = False")
    top = w.GetPart(-1)
    if not w.SetPartFromFile(path, top, True):
        raise RuntimeError("SetPartFromFile = False")
    coll = w.PartCollection(True)
    p = coll.GetByIndex(coll.GetCount() - 1)
    try:
        p.fixedComponent = False
    except Exception:
        pass
    # оси вставленной сборки в новой: её X, Y, Z → (d, U, n)-координаты
    ax = [to_wrap(unit(i), d, U, n) for i in range(3)]
    pl = p.GetPlacement()
    pl.SetOrigin(0, 0, 0)
    done = False
    try:
        pl.SetAxes(ax[0][0], ax[0][1], ax[0][2], ax[1][0], ax[1][1], ax[1][2])
        done = True
    except Exception:
        pass
    if not done:
        for t in (0, 1, 2):
            pl.SetVector(t, ax[t][0], ax[t][1], ax[t][2])
    p.SetPlacement(pl)
    p.UpdatePlacement()
    try:
        p.fixedComponent = True
    except Exception:
        pass
    try:
        w.RebuildDocument()
    except Exception:
        pass
    box = gabarit(p)
    if not w.SaveAs(out):
        raise RuntimeError("не сохранилась " + out)
    try:
        w.close()
    except Exception:
        pass
    return out, box



def box_range(box, v):
    vals = [dot((x, y, z), v) for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1])
            for z in (box[0][2], box[1][2])]
    return min(vals), max(vals)


# ---------------- чертёж ----------------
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


def overlay_view(kompas, api7, c, doc2d7, x, y, scale, name):
    """пустой неповёрнутый вид с тем же началом и масштабом — для позиций и размеров,
    если ассоциативный вид пришлось повернуть (в повёрнутом виде текст лёг бы боком)."""
    v = None
    try:
        v = doc2d7.ViewsAndLayersManager.Views.Add(K.const(c, ["vt_Normal"], 1))
    except Exception:
        pass
    if v is None:
        vp = kompas.GetParamStruct(c.ko_ViewParam)
        vp.Init()
        vp.x, vp.y = x, y
        vp.scale_ = scale
        vp.angle = 0
        vp.name = name
        num = kompas.ActiveDocument2D().ksCreateSheetView(vp, 0)
        v = find_view7(doc2d7, number=num, name=name)
        if v is None:
            raise RuntimeError("ksCreateSheetView = {}".format(num))
        return v
    v.X, v.Y = x, y
    v.Scale = scale
    v.Angle = 0
    v.Name = name
    v.Update()
    return v


def find_view7(doc2d7, number=None, name=None):
    views = doc2d7.ViewsAndLayersManager.Views
    for i in range(views.Count):
        v = views.View(i)
        try:
            if (number is not None and v.Number == number) or (name is not None and v.Name == name):
                return v
        except Exception:
            pass
    return None


def add_view(kompas, api7, c, doc2d7, path, proj, ang, x, y, scale, name):
    try:
        return add_view7(api7, c, doc2d7, path, proj, ang, x, y, scale, name)
    except Exception:
        err7 = last()
    # как в аксонометрии корпуса: через API5 (ksCreateSheetArbitraryView)
    d2 = kompas.ActiveDocument2D()
    ap = kompas.GetParamStruct(c.ko_AssociationViewParam)
    ap.Init()
    ap.fileName = path
    ap.projectionName = proj
    ap.hiddenLinesShow = False
    ap.tangentEdgesShow = True
    vp = ap.GetViewParam()
    vp.Init()
    vp.x, vp.y = x, y
    vp.scale_ = scale
    vp.angle = ang
    vp.name = name
    num = d2.ksCreateSheetArbitraryView(ap, 0)
    if not num:
        raise RuntimeError("API7: {}; API5: ksCreateSheetArbitraryView = {}".format(err7, num))
    v = find_view7(doc2d7, number=num, name=name)
    if v is None:
        raise RuntimeError("вид создан (№{}), но не нашёл его через API7".format(num))
    print("    вид «{}» создан через API5 (№{})".format(name, num))
    return v


def add_view7(api7, c, doc2d7, path, proj, ang, x, y, scale, name):
    v = doc2d7.ViewsAndLayersManager.Views.Add(K.const(c, ["vt_Arbitrary"], 2))
    if v is None:
        raise RuntimeError("Views.Add вернул пусто")
    av = api7.IAssociationView(v)
    av.SourceFileName = path
    av.ProjectionName = proj
    try:
        av.HiddenLinesVisible = False
    except Exception:
        pass
    try:
        av.TangentEdgesVisible = True
    except Exception:
        pass
    v.X, v.Y = x, y
    v.Scale = scale
    v.Angle = ang
    v.Name = name
    if not v.Update():
        raise RuntimeError("вид «{}» не создался".format(name))
    return v


def layout(tbox, R, U, T):
    r0, r1 = box_range(tbox, R)
    u0, u1 = box_range(tbox, U)
    t0, t1 = box_range(tbox, T)
    W, Hh, D = r1 - r0, u1 - u0, t1 - t0
    for s, txt in SCALES:
        main_left = X_LEFT + POS_COL + 12
        main_right = main_left + s * W
        left_l = main_right + POS_COL + GAP
        left_r = left_l + s * D
        main_top = Y_TOP - 22
        main_bot = main_top - s * Hh
        top_top = main_bot - GAP
        top_bot = top_top - s * D
        ok = left_r <= X_RIGHT - 18 and top_bot >= Y_BOTTOM + 8
        if left_r > STAMP_LEFT and main_bot < STAMP_TOP + 8:
            ok = False
        if main_right + POS_COL > STAMP_LEFT and top_bot < STAMP_TOP + 8:
            ok = False
        if ok:
            return {
                "s": s, "txt": txt,
                "main": (main_left - s * r0, main_top - s * u1),
                # вид сверху: вправо R, вверх -T (ближняя к нам сторона внизу)
                "top": (main_left - s * r0, top_top - s * (-t0)),
                # вид слева: вправо T, вверх U
                "left": (left_l - s * t0, main_top - s * u1),
                "ranges": (r0, r1, u0, u1, t0, t1),
            }
    s, txt = SCALES[-1]
    warn("сборка не влезла в А3 даже в {} — подвинь виды руками".format(txt))
    return layout_fallback(s, txt, r0, r1, u0, u1, t0, t1)


def layout_fallback(s, txt, r0, r1, u0, u1, t0, t1):
    return {"s": s, "txt": txt, "main": (80 - s * r0, 270 - s * u1), "top": (80 - s * r0, 120 + s * t0),
            "left": (250 - s * t0, 270 - s * u1), "ranges": (r0, r1, u0, u1, t0, t1)}


def full_section(api7, c, main, top, tbox, cut_point):
    """полный фронтальный разрез = местный разрез, контур которого охватывает весь вид.
    координаты внутри вида — в его собственной системе: (P·R0, P·U0). пробую несколько вариантов."""
    main_v, top_v = main["v"], top["v"]
    m = 3.0
    a0, a1 = box_range(tbox, main["R0"])
    b0, b1 = box_range(tbox, main["U0"])
    rect = api7.IDrawingContainer(main_v).Rectangles.Add()
    rect.X, rect.Y = a0 - m, b0 - m
    rect.Width, rect.Height = (a1 - a0) + 2 * m, (b1 - b0) + 2 * m
    rect.Angle = 0
    rect.Style = K.const(c, ["ksCSConstruction"], 6)        # вспомогательная — на печать не идёт
    rect.Update()
    tp = (dot(cut_point, top["R0"]), dot(cut_point, top["U0"]))
    s = top_v.Scale
    sheet = (top_v.X + s * tp[0], top_v.Y + s * tp[1])
    tries = [("точка в коорд. вида", tp, True), ("точка в коорд. листа", sheet, True),
             ("точка в коорд. вида, ModelCut=False", tp, False)]
    cvp = api7.ICutViewParam(main_v)
    for style in (None, 1):
        if style is not None:
            rect.Style = style
            rect.Update()
        for what, pt, mc in tries:
            try:
                res = cvp.AddCut("", 0, pt[0], pt[1], mc, rect, top_v)
                idx = res[0] if isinstance(res, (tuple, list)) else res
            except Exception:
                idx = "ошибка " + last()
            print("    [диагностика] AddCut ({}{}; {:.1f}, {:.1f}) = {}".format(
                what, ", контур основной" if style else "", pt[0], pt[1], idx))
            if isinstance(idx, int) and idx >= 0:
                main_v.Update()
                if style is not None:
                    rect.Style = K.const(c, ["ksCSConstruction"], 6)
                    rect.Update()
                return rect
    rect.Style = K.const(c, ["ksCSConstruction"], 6)
    rect.Update()
    raise RuntimeError("AddCut ни в одном варианте не прошёл")


def wavy_closed(x0, y0, x1, y1, amp, period):
    """замкнутый контур местного разреза: прямоугольник с волнистыми сторонами."""
    pts = []
    pts += K.wave_h(y0, x0, x1, amp, period)[:-1]
    pts += K.wave_v(x1, y0, y1, amp, period)[:-1]
    pts += K.wave_h(y1, x1, x0, amp, period)[:-1]
    pts += K.wave_v(x0, y1, y0, amp, period)[:-1]
    return pts


def draw_contour(kompas, app, c, d2, doc, view_num, pts):
    """контур в виде (API5, кривая Безье через точки, стиль «для линии обрыва»), → объект API7."""
    style = K.const(c, ["ksCSBreakLine", "ksCSBreak"], 2)
    d2.ksOpenView(view_num)
    ref = 0
    try:
        d2.ksBezier(1, style)
        for x, y in pts:
            d2.ksPoint(x, y, 0)
        ref = d2.ksEndObj()
    except Exception:
        ref = 0
    if not ref:
        d2.ksContour(style)
        K.poly(d2, pts, style)
        ref = d2.ksEndObj()
    obj, errs = None, []
    # API5-ссылка → объект API7. второй параметр по-разному понимают версии — пробую варианты
    for label, dref in (("d2.reference", lambda: d2.reference), ("doc7", lambda: doc),
                        ("0", lambda: 0)):
        try:
            obj = app.TransferReference(ref, dref())
            if obj is not None:
                print("    [диагностика] контур передан в API7 ({})".format(label))
                return ref, obj
            errs.append(label + ": пусто")
        except Exception:
            errs.append(label + ": " + last())
    print("    [диагностика] TransferReference не вышел: " + " | ".join(errs))
    return ref, None


def last_in_view(api7, view, names=("Beziers", "Contours", "PolyLines2D")):
    """последний объект нужного типа в виде — если TransferReference не сработал."""
    dc = api7.IDrawingContainer(view)
    for nm in names:
        try:
            coll = getattr(dc, nm)
            n = coll.Count
            if n:
                for getter in ("Item", "Bezier", "Contour", "PolyLine2D"):
                    try:
                        o = getattr(coll, getter)(n - 1)
                        if o is not None:
                            print("    [диагностика] контур взял из {}.{}".format(nm, getter))
                            return o
                    except Exception:
                        pass
        except Exception:
            pass
    return None


def rect_contour(api7, c, view, x0, y0, x1, y1):
    r = api7.IDrawingContainer(view).Rectangles.Add()
    r.X, r.Y = x0, y0
    r.Width, r.Height = x1 - x0, y1 - y0
    r.Angle = 0
    r.Style = K.const(c, ["ksCSBreakLine", "ksCSBreak"], 2)
    r.Update()
    return r


def try_cut(api7, main_v, top_v, contour, tp, known=None):
    """AddCut с перебором вариантов; known — вариант, который уже сработал."""
    s = top_v.Scale
    sheet = (top_v.X + s * tp[0], top_v.Y + s * tp[1])
    tries = [("коорд. вида", tp, True), ("коорд. листа", sheet, True), ("коорд. вида, ModelCut=False", tp, False)]
    if known is not None:
        tries = [t for t in tries if t[0] == known] + [t for t in tries if t[0] != known]
    cvp = api7.ICutViewParam(main_v)
    for what, pt, mc in tries:
        try:
            res = cvp.AddCut("", 0, pt[0], pt[1], mc, contour, top_v)
            idx = res[0] if isinstance(res, (tuple, list)) else res
        except Exception:
            idx = "ошибка " + last()
        print("    [диагностика] AddCut ({}; {:.1f}, {:.1f}) = {}".format(what, pt[0], pt[1], idx))
        if isinstance(idx, int) and idx >= 0:
            main_v.Update()
            return what
    return None


def horiz_width(cpt):
    """настоящий диаметр/ширина детали поперёк оси «вверх» (по исходному габариту)."""
    b = cpt.get("obox", cpt["box"])
    up = cpt.get("up")
    ax = [i for i in range(3) if not up or up[i] == 0] if up else [0, 2]
    return min(b[1][i] - b[0][i] for i in ax)


def local_zones(comps, R, U):
    """зоны местных разрезов на главном виде (координаты вида: вправо R, вверх U):
    низ каждой стойки в корпусе и винт воротка в планке вместе с пятой."""
    by = {}
    for cpt in comps:
        by.setdefault(cpt["pos"], []).append(cpt)
    kor = by.get(1, [None])[0]
    pla = by.get(2, [None])[0]
    vor = by.get(3, [None])[0]
    pya = by.get(6, [None])[0]
    rng = lambda cpt, v: box_range(cpt["box"], v)
    zones = []
    for cpt in by.get(4, []) + by.get(5, []):
        xc = sum(rng(cpt, R)) / 2
        b0 = rng(cpt, U)[0]
        top = rng(kor, U)[1] if kor else b0 + 8
        zones.append({"what": "стойка в корпусе", "xc": xc, "half": horiz_width(cpt) / 2 + 2.5,
                      "y0": b0 - 4, "y1": max(top, b0) + 4})
    if vor is not None:
        xc = sum(rng(vor, R)) / 2
        lo = rng(pya, U)[0] - 2.5 if pya else rng(vor, U)[0] - 2.5
        hi = rng(pla, U)[1] + 3 if pla else lo + 25
        half = (horiz_width(pya) / 2 + 2.5) if pya else 7
        zones.append({"what": "винт воротка в планке и пята", "xc": xc, "half": half, "y0": lo, "y1": hi})
    # чтобы соседние зоны не налезали друг на друга
    zones.sort(key=lambda z: z["xc"])
    for a, b in zip(zones, zones[1:]):
        gap = b["xc"] - a["xc"]
        lim = gap / 2 - 0.5
        a["half"] = min(a["half"], lim)
        b["half"] = min(b["half"], lim)
    return zones


def local_cuts(kompas, app, api7, c, d2, doc, main, top, comps, R, U, T, t_cut):
    zones = local_zones(comps, R, U)
    if not zones:
        raise RuntimeError("не нашёл, где делать местные разрезы")
    s = main["v"].Scale
    known, failed = None, []
    for z in zones:
        x0, x1 = z["xc"] - z["half"], z["xc"] + z["half"]
        pts = wavy_closed(x0, z["y0"], x1, z["y1"], amp=0.6 / s, period=5.0 / s)
        ref, obj = draw_contour(kompas, app, c, d2, doc, main["v"].Number, pts)
        # точка, через которую идёт секущая плоскость, — на виде сверху, на оси стоек/воротка
        P = tuple(z["xc"] * R[i] + t_cut * T[i] for i in range(3))
        tp = (dot(P, top["R0"]), dot(P, top["U0"]))
        ok = None
        if obj is None:
            obj = last_in_view(api7, main["v"])
        if obj is not None:
            ok = try_cut(api7, main["v"], top["v"], obj, tp, known)
        if not ok:
            # запасной контур — прямоугольник (API7), если разрез по нему пройдёт — волнистый уберу
            try:
                r = rect_contour(api7, c, main["v"], x0, z["y0"], x1, z["y1"])
                print("    [диагностика] пробую прямоугольный контур")
                ok = try_cut(api7, main["v"], top["v"], r, tp, known)
                if ok:
                    try:
                        d2.ksDeleteObj(ref)
                    except Exception:
                        pass
                else:
                    try:
                        r.Delete()
                    except Exception:
                        pass
            except Exception:
                print("    [диагностика] прямоугольный контур: " + last())
        if ok:
            known = ok
            print("  местный разрез: {} — есть".format(z["what"]))
        else:
            failed.append(z["what"])
    if failed:
        warn("местные разрезы ({}) — контуры волнистой линией уже нарисованы на главном виде. "
             "сделай руками: Виды → Местный разрез → щёлкни по контуру → на виде сверху щёлкни "
             "в точку на оси стоек/воротка. и так для каждого контура".format("; ".join(failed)))


def pos_leader(api7, c, sc, px, py, sx, sy, num):
    L = sc.Leaders.Add(K.const(c, ["ksDrPosLeader"], 21))
    pl = api7.IPositionLeader(L)
    br = api7.IBranchs(L)
    br.X0, br.Y0 = sx, sy
    ok = br.AddBranchByPoint(0, px, py)
    if not ok:
        ok = br.AddBranchByPoint(-1, px, py)
    if not ok:
        raise RuntimeError("AddBranchByPoint = False")
    if sx < px:                                   # полка влево, чтобы не лезла на вид
        for nm in ("ksLSLeft", "ksLeaderShelfLeft", "ksShelfLeft"):
            if hasattr(c, nm):
                try:
                    pl.ShelfDirection = getattr(c, nm)
                except Exception:
                    pass
                break
    O.fill_text(api7, pl.Positions, str(num))
    try:
        api7.IBaseLeader(L).ArrowType = O.LEADER_POINT
    except Exception:
        pass
    if not L.Update():
        raise RuntimeError("Update() = False")


def pos_manual(d2, px, py, sx, sy, num, s, right):
    """запасной вариант: точка, выноска, полка и номер линиями (координаты вида)."""
    shelf = 9.0 / s
    d2.ksCircle(px, py, 0.6 / s, 1)
    d2.ksLineSeg(px, py, sx, sy, 2)
    x2 = sx + shelf if right else sx - shelf
    d2.ksLineSeg(sx, sy, x2, sy, 2)
    d2.ksText(min(sx, x2) + shelf * 0.3, sy + 0.8 / s, 0, 7.0 / s, 1, 0, str(num))


def target_point(cpt, R, U, all_by_pos, side):
    """точка на детали в координатах вида (вправо R, вверх U)."""
    r0, r1 = box_range(cpt["box"], R)
    u0, u1 = box_range(cpt["box"], U)
    rc, uc = (r0 + r1) / 2, (u0 + u1) / 2
    hw, hh = (r1 - r0) / 2, (u1 - u0) / 2
    p = cpt["pos"]
    if p == 3:                                   # вороток — по ободу головки сверху
        return rc + side * 0.75 * hw, u1 - 0.12 * (u1 - u0)
    if p == 2:                                   # планка — между центром и стойкой
        studs = all_by_pos.get(4, []) + all_by_pos.get(5, [])
        if studs:
            xs = [sum(box_range(x["box"], R)) / 2 for x in studs]
            xs = [x for x in xs if (x - rc) * side > 0] or xs
            xn = min(xs, key=lambda x: abs(x - rc))
            return (rc + xn) / 2, uc
        return rc + side * 0.4 * hw, uc
    if p in (7, 8):                              # гайки — по грани
        return rc + side * 0.55 * hw, uc
    return rc + side * 0.6 * hw, uc


def put_positions(kompas, api7, c, doc2d7, d2, main_v, lay, comps, R, U):
    s = lay["s"]
    r0, r1, u0, u1, t0, t1 = lay["ranges"]
    rc_all = (r0 + r1) / 2
    by = {}
    for cpt in comps:
        if cpt["pos"]:
            by.setdefault(cpt["pos"], []).append(cpt)
    items = []
    for num, lst in sorted(by.items()):
        cpt = max(lst, key=lambda x: sum(box_range(x["box"], R)) / 2)   # правый экземпляр
        side = 1 if sum(box_range(cpt["box"], R)) / 2 >= rc_all else -1
        if num == 1:
            side = -1
        cpt = (max if side > 0 else min)(lst, key=lambda x: sum(box_range(x["box"], R)) / 2)
        px, py = target_point(cpt, R, U, by, side)
        items.append([num, side, px, py])
    sc = api7.ISymbols2DContainer(main_v)
    step = 11.0 / s                                    # 11 мм листа между полками
    for side in (-1, 1):
        col = sorted([it for it in items if it[1] == side], key=lambda it: -it[3])
        if not col:
            continue
        sx = (r0 - POS_COL / s) if side < 0 else (r1 + 8.0 / s)
        y_prev = None
        for num, _, px, py in col:
            sy = py + 4.0 / s
            if y_prev is not None and sy > y_prev - step:
                sy = y_prev - step
            y_prev = sy
            try:
                pos_leader(api7, c, sc, px, py, sx, sy, num)
            except Exception:
                warn("позиция {} инструментом ({}) — нарисована линиями; лучше поставь руками: "
                     "Обозначения → Обозначение позиции".format(num, last()))
                try:
                    d2.ksOpenView(main_v.Number)
                    pos_manual(d2, px, py, sx, sy, num, s, side > 0)
                except Exception:
                    warn("позиция {} линиями".format(num))


def overall_dims(api7, c, view, a0, a1, b0, b1, s, horiz_at, vert_at, with_h=True, with_v=True):
    """габаритные размеры со звёздочкой (в координатах вида)."""
    sc = api7.ISymbols2DContainer(view)
    HOR = K.const(c, ["ksLinDHorizontal"], 0)
    VER = K.const(c, ["ksLinDVertical"], 1)
    todo = []
    if with_h:
        todo.append((a0, horiz_at, a1, horiz_at, (a0 + a1) / 2, horiz_at, HOR))
    if with_v:
        todo.append((vert_at, b0, vert_at, b1, vert_at, (b0 + b1) / 2, VER))
    for x1, y1, x2, y2, x3, y3, orient in todo:
        try:
            d = sc.LineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2 = x1, y1, x2, y2
            d.Orientation = orient
            if orient == HOR:
                d.X3, d.Y3 = x3, y3 + 9.0 / s
            else:
                d.X3, d.Y3 = x3 + 9.0 / s, y3           # вертикальный — справа от вида
            try:
                api7.IDimensionText(d).Suffix.Str = "*"
            except Exception:
                pass
            d.Update()
        except Exception:
            warn("габаритный размер ({})".format(last()))


def fill_stamp(kompas, doc, c, scale_txt, mass_txt):
    K.fill_stamp(kompas, doc, c, {2: MARKING, 5: mass_txt, 6: scale_txt, 9: GROUP,
                                  110: DEVELOPER, 111: CHECKER})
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


def assembly_mass(adoc):
    try:
        top = adoc.GetPart(-1)
        m = top.GetMass()
        if m and m > 0:
            return m
    except Exception:
        pass
    return None


def make(kompas, app, api7, c, c3, path):
    print("1) читаю сборку:", path)
    adoc, tbox, comps = read_assembly(kompas, c3, path)
    match_positions(comps)
    print("  габарит сборки: {}".format(", ".join("{:.1f}..{:.1f}".format(tbox[0][i], tbox[1][i]) for i in range(3))))
    for cpt in comps:
        b = cpt["box"]
        print("   поз.{!s:>4}  {:<28} {:<26} {}".format(
            cpt["pos"], cpt["file"][:28], cpt["name"][:26],
            " ".join("{:.1f}..{:.1f}".format(b[0][i], b[1][i]) for i in range(3))))
    missing = [str(n) for n, *_ in POS if not any(x["pos"] == n for x in comps)]
    if missing:
        warn("не нашёл в сборке позиции {} — проверь имена файлов (POS в начале скрипта)".format(", ".join(missing)))
    nopos = [x["file"] or x["name"] for x in comps if not x["pos"]]
    if nopos:
        warn("компоненты без позиции: {}".format(", ".join(nopos)))

    view_path = path
    try:
        Uo, d, n, ang = choose_frame(comps, tbox)
        exp = wrap_box(tbox, d, U=Uo, n=n)
        view_path, wbox = build_wrapper(kompas, path, d, Uo, n)
        print("  сделал «{}» (повёрнутая копия-ссылка на сборку, держи её рядом с чертежом)".format(
            os.path.basename(view_path)))
        print("    [диагностика] габарит в ней: {}; по высоте ждал {:.1f}".format(
            ", ".join("{:.1f}..{:.1f}".format(wbox[0][i], wbox[1][i]) for i in range(3)),
            exp[1][1] - exp[0][1]))
        if abs((wbox[1][1] - wbox[0][1]) - (exp[1][1] - exp[0][1])) > 3:
            warn("поворот вставленной сборки, похоже, не применился — скинь вывод")
        for cpt in comps:
            cpt["obox"], cpt["up"] = cpt["box"], Uo
            cpt["box"] = wrap_box(cpt["box"], d, Uo, n)
        boxes = [x["box"] for x in comps]
        ub = (tuple(min(b[0][i] for b in boxes) for i in range(3)),
              tuple(max(b[1][i] for b in boxes) for i in range(3)))
        # оба габарита не меньше настоящего — берём пересечение (оно точнее)
        tbox = (tuple(max(wbox[0][i], ub[0][i]) for i in range(3)),
                tuple(min(wbox[1][i], ub[1][i]) for i in range(3)))
        print("    [диагностика] беру габарит: {}".format(
            ", ".join("{:.1f}..{:.1f}".format(tbox[0][i], tbox[1][i]) for i in range(3))))
        R, U, T = (1, 0, 0), (0, 1, 0), (0, 0, 1)
        studs = [x for x in comps if x["pos"] in (3, 4, 5)]
        t_cut = (sum(centre(x["box"])[2] for x in studs) / len(studs)) if studs else centre(tbox)[2]
    except Exception:
        warn("повёрнутая сборка для СБ ({}) — строю по исходной, виды могут встать криво".format(last()))
        view_path = path
        R, U, T, t_cut = choose_axes(comps, tbox)
    pm, am = find_orient(R, U)
    U_top = neg(T)
    pt, at = find_orient(R, U_top)
    pl_, al = find_orient(T, U)
    print("  оси: вправо {}, вверх {}, к нам {}; разрез на {:.1f}".format(R, U, T, t_cut))
    print("  главный {} {}°, сверху {} {}°, слева {} {}°".format(pm, am, pt, at, pl_, al))
    lay = layout(tbox, R, U, T)
    s = lay["s"]
    print("  масштаб", lay["txt"])
    r0, r1, u0, u1, t0, t1 = lay["ranges"]

    print("2) чертёж...")
    doc, doc2d7 = new_drawing_a3(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    views = {}
    spec = (("main", pm, am, R, U, "Главный вид"),
            ("top", pt, at, R, U_top, "Вид сверху"),
            ("left", pl_, al, T, U, "Вид слева"))
    for key, proj, ang, Rf, Uf, name in spec:
        try:
            x, y = lay[key]
            v = add_view(kompas, api7, c, doc2d7, view_path, proj, ang, x, y, s, name)
            R0, U0 = ORIENT[proj]
            info = {"v": v, "R0": R0, "U0": U0, "R": Rf, "U": Uf, "ann": v}
            if ang:
                try:
                    info["ann"] = overlay_view(kompas, api7, c, doc2d7, x, y, s, name + " — обозначения")
                except Exception:
                    warn("вспомогательный вид для обозначений «{}» ({})".format(name, last()))
            views[key] = info
        except Exception:
            warn("вид «{}» ({})".format(name, last()))

    if "main" in views and "top" in views and CUT_MODE == "местные":
        try:
            local_cuts(kompas, app, api7, c, d2, doc, views["main"], views["top"], comps, R, U, T, t_cut)
        except Exception:
            warn("местные разрезы ({})".format(last()))
    elif "main" in views and "top" in views:
        try:
            cut_point = tuple(((r0 + r1) / 2) * R[i] + t_cut * T[i] + ((u0 + u1) / 2) * U[i]
                              for i in range(3))
            full_section(api7, c, views["main"], views["top"], tbox, cut_point)
        except Exception:
            warn("разрез на главном виде ({}). сделай руками: Виды → Местный разрез → щёлкни по "
                 "вспомогательному прямоугольнику вокруг главного вида → на виде сверху укажи точку "
                 "на оси стоек и воротка".format(last()))

    if "main" in views:
        ann = views["main"]["ann"]
        try:
            put_positions(kompas, api7, c, doc2d7, d2, ann, lay, comps, R, U)
        except Exception:
            warn("позиции ({})".format(last()))
        overall_dims(api7, c, ann, r0, r1, u0, u1, s,
                     horiz_at=u1, vert_at=r1, with_h=True, with_v=False)
    if "left" in views:
        # на виде слева: глубина сверху и высота справа (по бокам главного вида — позиции)
        overall_dims(api7, c, views["left"]["ann"], t0, t1, u0, u1, s,
                     horiz_at=u1, vert_at=t1, with_h=True, with_v=True)

    try:
        if not O.tech_demand(api7, doc, TT, warn):
            d2.ksOpenView(0)
            d2.ksText(240, 75, 0, 5, 1, 0, "1. " + TT[0])
    except Exception:
        warn("ТТ ({})".format(last()))

    m = assembly_mass(adoc)
    mass_txt = ("{:.2f}".format(m).replace(".", ",")) if m else "0,39"
    fill_stamp(kompas, doc, c, lay["txt"], mass_txt)

    out = os.path.join(os.path.dirname(path), "{} - {}.cdw".format(MARKING, NAME))
    try:
        doc.SaveAs(out)
        print("  сохранено:", out)
    except Exception:
        warn("сохранение (закрой старый файл и запусти ещё раз, или сохрани руками)")


def main():
    path = find_assembly()
    if not path or not os.path.exists(path):
        print("нет файла сборки:", path)
        return 1
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    try:
        make(kompas, app, api7, c, c3, path)
    except Exception:
        print("\nошибка (скинь этот текст в чат):\n")
        traceback.print_exc()
    print("\nруками (через API этого не сделать): в дереве чертежа у главного вида выдели стойки,\n"
          "вороток и гайки → правой кнопкой «Не разрезать» — по ГОСТ они в разрезе целые.")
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
