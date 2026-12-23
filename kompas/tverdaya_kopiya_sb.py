# -*- coding: utf-8 -*-
"""
tverdaya_kopiya_sb.py — листы «твёрдая копия» на сборки, как листы на детали: А4, посередине вид с модели
в изометрии, оси X, Y, Z со стрелками, текст «Твёрдая копия ...», штамп.

сборка на листе — обычный ассоциативный вид КОМПАСа (Вставка → Вид с модели), не картинка:
поменялась сборка — вид перестроится. закраски у видов в чертеже КОМПАСа нет, поэтому он линиями.

создаёт рядом с собой, другие файлы не трогает:
  61: "04.061.000 МСЕ Кондуктор - твёрдая копия.cdw"
  54: "04.054.000 МСЕ Кондуктор - твёрдая копия.cdw"
нужны сборки "04.061.000 Кондуктор.a3d" и "04.054.000 Кондуктор.a3d" (вторую делает sborka.py), у каждой
в папке должны лежать её детали .m3d. скрипт ищет сборки рядом с собой, в «Загрузках» и на рабочем столе,
там же в папке konduktor_3D. не нашёл — спросит, где файл.

запуск:
  python tverdaya_kopiya_sb.py          — обе
  python tverdaya_kopiya_sb.py 61       — только одна (или 54)
  python tverdaya_kopiya_sb.py 61 "C:\\папка\\04.061.000 Кондуктор.a3d"   — если сборка лежит в другом месте
"""
import glob
import math
import os
import sys
import time
import traceback

# ================= сборки =================
# origin — точка модели, из которой выходят оси (середина сборки)
# main — нужный ракурс, plain — запасной: стандартная изометрия КОМПАСа, если вид повернуть не дали
#   iso — какие оси модели смотрят влево-вниз, вправо-вниз (обе к зрителю) и вверх, минус — наоборот
#   frame — габарит вида от точки origin, мм: слева, снизу, справа, сверху; по нему вид ставится на место
#   axes — длина осей X, Y, Z, мм: на 28 мм дальше сборки, но не короче 55
ASSEMBLIES = {
    "61": dict(
        marking="04.061.000", name="Кондуктор", origin=(48.5, 25.0, 26.5),
        main=dict(iso=("+y", "-x", "+z"), frame=(-51.97, -39.40, 51.97, 36.24), axes=(70.0, 88.0, 55.0)),
        plain=dict(iso=("+x", "+y", "+z"), frame=(-37.83, -51.64, 30.76, 48.48), axes=(71.5, 55.0, 55.0),
                   standard="#Изометрия XYZ"),
        developer="Дуцев А.В.", checker="Иващенко В.И.", group="ИДЭУ гр.2210",
        models=("04.061.001 Корпус.m3d", "04.061.002 Плита кондукторная.m3d", "04.061.003 Оправка.m3d",
                "04.061.004 Болт специальный.m3d", "04.061.005 Рукоятка.m3d",
                "Винт М6x12 ГОСТ 1491-80.m3d", "Втулка 7051-5081-4 ГОСТ 26232-84.m3d",
                "Штифт 4x18 ГОСТ 3128-70.m3d", "Штифт 6x20 ГОСТ 3128-70.m3d")),
    "54": dict(
        marking="04.054.000", name="Кондуктор", origin=(10.0, 30.0, 0.0),
        main=dict(iso=("-x", "+z", "+y"), frame=(-36.77, -42.87, 53.03, 49.81), axes=(70.5, 81.0, 70.5)),
        plain=dict(iso=("+z", "+x", "+y"), frame=(-36.77, -55.11, 53.03, 36.36), axes=(55.0, 85.0, 60.5),
                   standard="#Изометрия ZXY"),
        developer="Овчаренко Т.Д.", checker="Савченко Н.В.", group="ИДЭУ Гр. 2210",
        models=("04.054.001 Корпус.m3d", "04.054.002 Винт.m3d", "04.054.003 Зажим.m3d",
                "04.054.004 Пластина.m3d", "Винт М6х10 ГОСТ 1491-80.m3d", "Штифт 5х18 ГОСТ 3128-70.m3d")),
}
SECOND_LINE = "Модель сборочной единицы"    # вторая строка наименования, как в спецификации; убрать — поставь ""
SCALE_TXT = "1:1"               # масса и материал в штампе пустые

# ================= лист =================
TEXT_H = 5.0                    # шрифт текста над штампом и букв у осей, мм
TEXT_X, TEXT_Y = 28.0, 75.0     # начало первой строки «Твёрдая копия ...», мм листа
TEXT_STEP = 7.0                 # шаг строк
ARROW_L, ARROW_W = 5.0, 1.6     # стрелка оси, мм
CENTER = (112.5, 172.0)         # куда ставится середина вида вместе с осями, мм листа
STANDARD = "#Изометрия XYZ"     # с этой ориентации вид начинается, потом поворачивается как надо
ORIENT = "Твёрдая копия"        # имя ориентации, если её придётся сохранить в модели
S2, S3, S6 = math.sqrt(2.0), math.sqrt(3.0), math.sqrt(6.0)

HERE = os.path.dirname(os.path.abspath(__file__))
problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def _last():
    return traceback.format_exc().splitlines()[-1]


# ---------------------------------------------------------------------------
#  КОМПАС: подключение, новый лист, штамп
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


def fill_stamp(doc, columns, second_line=None):
    """графы штампа; second_line — вторая строка наименования."""
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        for col, txt in columns.items():
            stamp.Text(col).Str = txt
        if second_line:
            t = stamp.Text(1)
            try:
                t.Add().Str = second_line
            except Exception:
                t.Str = columns[1] + " " + second_line
        stamp.Update()
    except Exception:
        warn("штамп ({}) — заполни графы руками".format(_last()))


# ---------------------------------------------------------------------------
#  где лежит сборка
# ---------------------------------------------------------------------------
def find_model(asm, path=""):
    """путь к .a3d: из командной строки, рядом со скриптом, в «Загрузках», на рабочем столе или от пользователя."""
    if path:
        path = os.path.abspath(path.strip().strip('"'))
        if os.path.isfile(path):
            return path
        print("  нет такого файла:", path)
    home, found = os.path.expanduser("~"), []
    for root in (HERE, os.path.join(home, "Downloads"), os.path.join(home, "Desktop"),
                 os.path.join(home, "OneDrive", "Desktop")):
        for folder in (root, os.path.join(root, "konduktor_3D")):
            found += sorted(glob.glob(os.path.join(glob.escape(folder), asm["marking"] + "*.a3d")))
    if found:                                               # сначала та, у которой детали лежат рядом
        return ([p for p in found if not missing(asm, p)] or found)[0]
    path = input("  не нашёл сборку {} {}.a3d. перетащи её файл сюда и нажми Enter (просто Enter — пропустить): ".format(
        asm["marking"], asm["name"])).strip().strip('"')
    return os.path.abspath(path) if os.path.isfile(path) else None


def missing(asm, model):
    """каких деталей нет в папке сборки."""
    return [m for m in asm["models"] if not os.path.exists(os.path.join(os.path.dirname(model), m))]


# ---------------------------------------------------------------------------
#  вид с модели
# ---------------------------------------------------------------------------
def project(p, iso):
    """точка модели -> (вправо, вверх, к зрителю) в мм изометрии; ноль = начало координат модели."""
    a, b, c = [(p["xyz".index(v[1])] if v[0] == "+" else -p["xyz".index(v[1])]) for v in iso]
    return (b - a) / S2, (2.0 * c - a - b) / S6, (a + b + c) / S3


def screen_axes(iso):
    """куда в координатах модели смотрят «вправо», «вверх» и «к зрителю» выбранного ракурса."""
    e = [project([1.0 if i == j else 0.0 for j in range(3)], iso) for i in range(3)]
    return [[e[i][r] for i in range(3)] for r in range(3)]


def _rect(kompas, c, d2, ref):
    rp = kompas.GetParamStruct(c.ko_RectParam)
    if not d2.ksGetObjGabaritRect(ref, rp):
        raise RuntimeError("ksGetObjGabaritRect = 0")
    b, t = rp.GetpBot(), rp.GetpTop()
    if not hasattr(b, "x"):
        from win32com.client import Dispatch
        b, t = Dispatch(b), Dispatch(t)
    return min(b.x, t.x), min(b.y, t.y), max(b.x, t.x), max(b.y, t.y)


def points(av, base):
    """где на виде точка base и точки в 40 мм от неё по осям X, Y, Z модели (GetProjectionPoint, с КОМПАС v22)."""
    got = []
    for i in range(-1, 3):
        p = [base[j] + (40.0 if i == j else 0.0) for j in range(3)]
        try:
            r = av.GetProjectionPoint(p[0], p[1], p[2])
        except TypeError:
            r = av.GetProjectionPoint(p[0], p[1], p[2], 0.0, 0.0)
        if not r[0]:
            raise RuntimeError("GetProjectionPoint = False")
        got.append((float(r[-2]), float(r[-1])))
    return got


def turned(av, part):
    """стоит ли вид в нужном ракурсе: КОМПАС сам говорит, куда попали точки модели. None — не говорит."""
    try:
        got = points(av, part["origin"])
    except Exception:
        return None
    for i in range(3):
        u, v, _ = project([40.0 if i == j else 0.0 for j in range(3)], part["iso"])
        if abs(got[i + 1][0] - got[0][0] - u) > 0.5 or abs(got[i + 1][1] - got[0][1] - v) > 0.5:
            return False
    return True


def same_size(rect, part):
    f = part["frame"]
    return abs((rect[2] - rect[0]) - (f[2] - f[0])) < 1.5 and abs((rect[3] - rect[1]) - (f[3] - f[1])) < 1.5


def is_right(sheet, v, av, part):
    """ракурс верный? по точкам модели, а если их не спросить — по размеру вида на листе."""
    t = turned(av, part)
    if t is None:
        return same_size(_rect(*sheet, ref=v.Reference), part)
    return t


def matrices(iso, now):
    """как записать ракурс матрицей 4×4. now — матрица вида, пока он стоит в обычной изометрии XYZ:
    по ней видно, как КОМПАС раскладывает оси; не видно — пробуются оба порядка, строками и столбцами."""
    def mul(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]

    def turn(a):
        return [list(r) for r in zip(*a)]

    def plain(a):                                           # только перестановка осей и знаки
        return all(min(abs(x), abs(abs(x) - 1.0)) < 1e-3 for r in a for x in r)

    m, res = screen_axes(iso), []
    base = [1.0 if i % 5 == 0 else 0.0 for i in range(16)]
    if now is not None and len(now) == 16:
        base = [float(x) for x in now]
        r = [base[4 * i:4 * i + 3] for i in range(3)]
        e = screen_axes(("+x", "+y", "+z"))
        if plain(mul(r, turn(e))):
            res.append(mul(mul(r, turn(e)), m))
        if plain(mul(e, r)):
            res.append(mul(turn(m), mul(e, r)))
    res += [m, turn(m)]
    out = []
    for a in res:
        flat = list(base)
        for i in range(3):
            flat[4 * i:4 * i + 3] = a[i]
        if not any(max(abs(x - y) for x, y in zip(flat, o)) < 1e-6 for o in out):
            out.append(flat)
    return out


def new_view(api7, c, doc2d7, model, x, y, projection):
    v = doc2d7.ViewsAndLayersManager.Views.Add(const(c, ["vt_Arbitrary"], 2))
    av = api7.IAssociationView(v)
    av.SourceFileName = model
    if projection:
        av.ProjectionName = projection
    for name, val in (("HiddenLinesVisible", False), ("BreakLinesVisible", True)):
        try:
            setattr(av, name, val)
        except Exception:
            pass
    try:                                                    # осевые в изометрии не нужны
        el = api7.IAssociationViewElements(av)
        for name in ("CreateAxis", "CreateCentresMarkers", "CreateCircularCentres", "CreateLinearCentres",
                     "ProjectAxis"):
            setattr(el, name, False)
    except Exception:
        pass
    v.X, v.Y, v.Scale, v.Name = x, y, 1.0, "Твёрдая копия"
    return v, av


def save_orientation(kompas, app, model, iso):
    """запасной путь: сохранить ракурс в самой модели (Ориентация → «Твёрдая копия»). геометрия не меняется."""
    def opened():
        for i in range(app.Documents.Count):
            doc = app.Documents.Item(i)
            if os.path.normcase(str(doc.PathName)) == os.path.normcase(model):
                return doc
        return None

    was = opened()
    if was is not None:
        was.Active = True
        d3 = kompas.ActiveDocument3D()
    else:
        d3 = kompas.Document3D()
        if not d3.Open(model, False):
            raise RuntimeError("сборка не открылась")
    try:
        views = d3.GetViewProjectionCollection()
        views.DetachByName(ORIENT)
        m = screen_axes(iso)
        vp = views.NewViewProjection()
        vp.name = ORIENT
        pl = vp.GetPlacement()
        pl.SetOrigin(0.0, 0.0, 0.0)
        pl.SetAxes(*(m[0] + m[1]))
        if not (vp.SetPlacement(pl) and views.Add(vp) and d3.Save()):
            raise RuntimeError("ориентация в сборку не сохранилась")
    finally:
        doc = opened()
        if was is None and doc is not None:
            doc.Close(0)


def make_view(kompas, app, api7, c, doc, doc2d7, d2, model, asm):
    """ассоциативный вид сборки, точка origin — откуда идут оси. возвращает ракурс, который вышел: main или plain."""
    import pythoncom
    from win32com.client import VARIANT
    sheet, errs, now, part = (kompas, c, d2), [], None, dict(asm["main"], origin=asm["origin"])
    _, x0, y0 = place(part)

    def attempt(v, av, flat):
        try:
            av.ProjectionMatrix = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, flat)
            if v.Update() is False:
                raise RuntimeError("Update = False")
            if is_right(sheet, v, av, part):
                return True
            errs.append("ракурс не тот")
        except Exception:
            errs.append(_last())
        return False

    v, av = new_view(api7, c, doc2d7, model, x0, y0, STANDARD)
    if v.Update() is False:
        raise RuntimeError("вид с модели не создался")
    try:
        now = av.ProjectionMatrix
    except Exception:
        errs.append(_last())
    try:
        start = [(round(a, 2), round(b, 2)) for a, b in points(av, part["origin"])]
    except Exception:
        start = _last()
    flats = matrices(part["iso"], now)
    good = any(attempt(v, av, f) for f in flats)
    if not good:                                            # то же, но матрица — до появления вида на листе
        for f in flats:
            v.Delete()
            v, av = new_view(api7, c, doc2d7, model, x0, y0, "")
            good = attempt(v, av, f)
            if good:
                break
    if not good:
        print("  повернуть вид прямо в чертеже не вышло:", "; ".join(dict.fromkeys(errs)))
        print("  (для отладки) матрица изометрии XYZ:", now)
        print("  (для отладки) точки на виде:", start)
        reply = input("  сохранить ракурс в саму сборку? добавится ориентация «{}», модель не изменится. "
                      "«н» — вид останется в обычной изометрии. д/н: ".format(ORIENT)).strip().lower()
        if reply in ("д", "да", "y", "yes", "l"):           # l — это «д» в английской раскладке
            try:
                save_orientation(kompas, app, model, part["iso"])
                doc.Active = True
                v.Delete()
                v, av = new_view(api7, c, doc2d7, model, x0, y0, ORIENT)
                v.Update()
                good = is_right(sheet, v, av, part)
            except Exception:
                warn("ориентация в сборке — " + _last())
                doc.Active = True
    if not good:                                            # обычная изометрия: ракурс проще, но лист верный
        part = dict(asm["plain"], origin=asm["origin"])
        _, x0, y0 = place(part)
        try:
            v.Delete()
        except Exception:                                   # уже удалён
            pass
        v, av = new_view(api7, c, doc2d7, model, x0, y0, part["standard"])
        v.Update()
        good = is_right(sheet, v, av, part)
        print("  вид стоит в обычной изометрии")
        if not good:
            warn("ракурс — вид стоит не тем боком, скинь мне скрин")

    settle(sheet, v, av, part, x0, y0, good)
    return part


def settle(sheet, v, av, part, x0, y0, good):
    """ставит вид на место: точка origin модели — в (x0, y0) листа. сначала по точке модели, потом
    сверяется по габариту вида. вид может перестраиваться не сразу, поэтому несколько заходов."""
    f, known, rect, off = part["frame"], False, None, None
    try:
        u, w = points(av, part["origin"])[0]
        v.X, v.Y = x0 - u, y0 - w
        v.Update()
        known = True
    except Exception:
        pass
    if good:
        for i, pause in enumerate((0.0, 0.5, 1.0, 1.0, 0.0)):
            time.sleep(pause)
            try:
                rect = _rect(*sheet, ref=v.Reference)
            except Exception:
                break
            dx = x0 + (f[0] + f[2]) / 2.0 - (rect[0] + rect[2]) / 2.0
            dy = y0 + (f[1] + f[3]) / 2.0 - (rect[1] + rect[3]) / 2.0
            same = same_size(rect, part)
            off = max(abs(dx), abs(dy)) if same else None
            if same and off < 0.5:
                break
            if not same or known and i < 3:                 # на листе ещё старая картинка вида — перестроить
                try:
                    av.Rebuild()                            # есть с КОМПАС v24
                except Exception:
                    pass
                continue
            v.X, v.Y = v.X + dx, v.Y + dy
            v.Update()
        if not is_right(sheet, v, av, part):
            warn("после сдвига вид повернулся не так — скинь мне скрин")
        elif off is not None and off < 0.5:
            print("  вид с модели стоит, ракурс и место проверены")
            return
        elif rect is not None and not same_size(rect, part):
            warn("вид {:.1f}×{:.1f} мм, а должен быть {:.1f}×{:.1f} — похоже, КОМПАС не нашёл какие-то детали. открой "
                 "сборку: если в дереве есть красные восклицательные знаки, положи все .m3d в её папку".format(
                     rect[2] - rect[0], rect[3] - rect[1], f[2] - f[0], f[3] - f[1]))
        elif known:
            print("  вид с модели стоит, ракурс проверен")
            return
    if not known or off is not None:
        warn("место вида — подвинь его, чтобы оси шли из середины сборки")


# ---------------------------------------------------------------------------
#  лист
# ---------------------------------------------------------------------------
def label_at(ang_cos, ang_sin, length):
    """где стоит буква оси относительно начала координат (левый низ буквы) — как на образце."""
    ex, ey = length * ang_cos, length * ang_sin
    if ang_sin > 0.9:
        return ex + 4.0, ey - 0.5                           # вертикальная ось — справа от стрелки
    return (ex + 5.0 if ang_cos < 0 else ex - 5.5), ey - 5.0


def place(part):
    """[(буква, cos, sin, длина), ...] и точка листа, откуда идут оси: вид с осями — по середине поля.
    оси на листе всегда стоят как на образце: X влево-вниз, Y вправо-вниз, Z вверх (ГОСТ 2.317)."""
    axes = [(n, math.cos(math.radians(a)), math.sin(math.radians(a)), r)
            for n, a, r in zip("XYZ", (210.0, 330.0, 90.0), part["axes"])]
    f = part["frame"]
    xs, ys = [f[0], f[2]], [f[1], f[3]]
    for _, c, s, r in axes:
        lx, ly = label_at(c, s, r)
        xs += [r * c, lx, lx + 4.0]
        ys += [r * s, ly, ly + TEXT_H]
    return axes, CENTER[0] - (min(xs) + max(xs)) / 2.0, CENTER[1] - (min(ys) + max(ys)) / 2.0


def draw_axes(d2, x0, y0, axes):
    """оси тонкими линиями, стрелки залиты штрихами из острия, буквы — на листе (вид 0)."""
    for letter, c, s, r in axes:
        ex, ey = x0 + r * c, y0 + r * s
        d2.ksLineSeg(x0, y0, ex, ey, 2)
        bx, by = ex - ARROW_L * c, ey - ARROW_L * s
        n = 10
        for i in range(n + 1):
            t = ARROW_W * (i / float(n) - 0.5)
            d2.ksLineSeg(ex, ey, bx - s * t, by + c * t, 2)
        d2.ksLineSeg(bx - s * ARROW_W / 2, by + c * ARROW_W / 2, bx + s * ARROW_W / 2, by - c * ARROW_W / 2, 2)
        lx, ly = label_at(c, s, r)
        d2.ksText(x0 + lx, y0 + ly, 0, TEXT_H, 1, 0, letter)


def make_sheet(kompas, app, api7, c, asm, model):
    """лист «твёрдая копия»."""
    marking = asm["marking"]
    path = os.path.join(HERE, "{} МСЕ {} - твёрдая копия.cdw".format(marking, asm["name"]))
    doc, doc2d7 = new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    part = dict(asm["main"], origin=asm["origin"])
    try:
        part = make_view(kompas, app, api7, c, doc, doc2d7, d2, model, asm)
    except Exception:
        warn("вид с модели — " + _last())
    try:
        d2.ksOpenView(0)
        axes, x0, y0 = place(part)
        draw_axes(d2, x0, y0, axes)
        for i, s in enumerate(("Твёрдая копия {} МСЕ соответствует электронной модели".format(marking),
                               "изделия {} ЭМСЕ.".format(marking))):
            d2.ksText(TEXT_X, TEXT_Y - i * TEXT_STEP, 0, TEXT_H, 1, 0, s)
    except Exception:
        warn("оси или текст «Твёрдая копия» — " + _last())
    fill_stamp(doc, {1: asm["name"], 2: marking + " МСЕ", 6: SCALE_TXT, 9: asm["group"],
                     110: asm["developer"], 111: asm["checker"]}, SECOND_LINE)
    try:
        if doc.SaveAs(path) is False:
            raise RuntimeError("SaveAs = False")
        print("  сохранено:", path)
    except Exception:
        warn("сохранение листа (закрой старый файл и запусти ещё раз, или сохрани руками)")


def main():
    args = sys.argv[1:]
    keys = [a for a in args if a in ASSEMBLIES] or list(ASSEMBLIES)
    paths = [a for a in args if a not in ASSEMBLIES]
    if paths and len(keys) != 1:                            # чей это файл — видно по обозначению в имени
        keys = [k for k in keys if os.path.basename(paths[0]).startswith(ASSEMBLIES[k]["marking"])]
        if not keys:
            print("не понял «{}». запуск: python tverdaya_kopiya_sb.py 61 (или 54), потом можно путь к .a3d".format(
                paths[0]))
            return 1
    jobs = []
    for k in keys:
        asm = ASSEMBLIES[k]
        print("{} {}:".format(asm["marking"], asm["name"]))
        model = find_model(asm, paths[0] if paths else "")
        if not model:
            warn("лист на {} — нет файла сборки".format(asm["marking"]))
            continue
        print("  сборка:", model)
        lost = missing(asm, model)
        if lost:
            print("  внимание: в её папке нет деталей: {}.".format(", ".join(lost)))
            print("  КОМПАС поищет их там, где они лежали при сборке; не найдёт — вид выйдет неполным")
        jobs.append((asm, model))
    if not jobs:
        return 1
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    for asm, model in jobs:
        print("лист {} МСЕ...".format(asm["marking"]))
        try:
            make_sheet(kompas, app, api7, c, asm, model)
        except Exception:
            problems.append("лист {} не сделан, текст ошибки выше".format(asm["marking"]))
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
