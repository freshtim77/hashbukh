# -*- coding: utf-8 -*-
"""
tverdaya_kopiya.py — листы «твёрдая копия» на корпус, винт, зажим и пластину (как образец «Планка» 04.070.002):
А4, посередине вид с модели в изометрии, оси X, Y, Z со стрелками, текст «Твёрдая копия ...», штамп.

деталь на листе — обычный ассоциативный вид КОМПАСа (Вставка → Вид с модели), не картинка:
поменялась модель — вид перестроится. закраски у видов в чертеже КОМПАСа нет, поэтому он линиями.

отдельный скрипт: другие скрипты, чертежи и старые листы «- аксонометрия» он не трогает. создаёт рядом:
  "04.054.001 Корпус - твёрдая копия.cdw"
  "04.054.002 Винт - твёрдая копия.cdw"
  "04.054.003 Зажим - твёрдая копия.cdw"
  "04.054.004 Пластина - твёрдая копия.cdw"
нужны только модели "04.054.00N Имя.m3d" в этой же папке (их делают korpus.py, vint.py, zazhim.py, plastina.py).

запуск:
  python tverdaya_kopiya.py          — все четыре листа
  python tverdaya_kopiya.py korpus   — только корпус (ещё можно vint, zazhim, plastina)
"""
import math
import os
import sys
import time
import traceback

# ================= детали =================
# iso — ракурс: какие оси модели смотрят влево-вниз, вправо-вниз (обе к зрителю) и вверх, минус — наоборот
# origin — точка модели, из которой выходят оси (середина детали)
# frame — габарит вида от этой точки, мм: слева, снизу, справа, сверху; по нему вид ставится на место
# axes — длина осей X, Y, Z, мм: на 28 мм дальше детали, но не короче 55
PARTS = {
    "korpus": dict(name="Корпус", marking="04.054.001", source="korpus.py",
                   iso=("-x", "+z", "+y"), origin=(25.0, 25.0, 0.0),
                   frame=(-42.43, -44.91, 42.43, 39.60), axes=(69.0, 77.0, 66.5)),
    "vint": dict(name="Винт", marking="04.054.002", source="vint.py",
                 iso=("-x", "-y", "+z"), origin=(40.0, 0.0, 0.0),
                 frame=(-30.41, -19.57, 36.77, 27.79), axes=(62.0, 55.0, 55.0)),
    "zazhim": dict(name="Зажим", marking="04.054.003", source="zazhim.py",
                   iso=("+x", "-z", "+y"), origin=(21.5, 0.0, 0.0),
                   frame=(-21.57, -17.50, 22.27, 32.45), axes=(55.0, 55.0, 57.0)),
    "plastina": dict(name="Пластина", marking="04.054.004", source="plastina.py",
                     iso=("-x", "+z", "+y"), origin=(25.0, 5.0, 0.0),
                     frame=(-31.16, -26.52, 33.23, 23.27), axes=(56.5, 55.0, 55.0)),
}
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "1:1"
DEVELOPER = "Овчаренко Т.Д."
CHECKER = "Савченко Н.В."
GROUP = "ИДЭУ Гр. 2210"         # графа 9; масса на образце пустая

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
answer = []                     # ответ, можно ли сохранить ракурс в модели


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
    v.X, v.Y, v.Scale, v.Name = x, y, 1.0, "Изометрия"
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
            raise RuntimeError("модель не открылась")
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
            raise RuntimeError("ориентация в модель не сохранилась")
    finally:
        doc = opened()
        if was is None and doc is not None:
            doc.Close(0)


def make_view(kompas, app, api7, c, doc, doc2d7, d2, model, part, x0, y0):
    """ассоциативный вид детали в нужном ракурсе, точка origin — в точке (x0, y0) листа."""
    import pythoncom
    from win32com.client import VARIANT
    sheet, errs, now = (kompas, c, d2), [], None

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
        if not answer:                                      # спрашиваем один раз на все детали
            answer.append(input("  сохранить ракурс в саму модель? добавится ориентация «{}», деталь не изменится. "
                                "д/н: ".format(ORIENT)).strip().lower())
        name = STANDARD
        if answer[0] in ("д", "да", "y", "yes", "l"):       # l — это «д» в английской раскладке
            try:
                save_orientation(kompas, app, model, part["iso"])
                name = ORIENT
            except Exception:
                warn("ориентация в модели — " + _last())
            doc.Active = True
        v.Delete()
        v, av = new_view(api7, c, doc2d7, model, x0, y0, name)
        v.Update()
        good = is_right(sheet, v, av, part)
        if not good:
            warn("ракурс — вид стоит не тем боком. руками: Вид с модели → окно модели → повернуть → "
                 "«Зафиксировать пользовательскую ориентацию»")

    settle(sheet, v, av, part, x0, y0, good)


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
            warn("вид {:.1f}×{:.1f} мм, а должен быть {:.1f}×{:.1f} — возможно, модель не та, что делает {}".format(
                rect[2] - rect[0], rect[3] - rect[1], f[2] - f[0], f[3] - f[1], part["source"]))
        elif known:
            print("  вид с модели стоит, ракурс проверен")
            return
    if not known or off is not None:
        warn("место вида — подвинь его, чтобы оси шли из середины детали")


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


def make_sheet(kompas, app, api7, c, part):
    """один лист «твёрдая копия»."""
    name, marking = part["name"], part["marking"]
    model = os.path.join(HERE, "{} {}.m3d".format(marking, name))
    path = os.path.join(HERE, "{} {} - твёрдая копия.cdw".format(marking, name))
    print("{} {}...".format(marking, name))
    if not os.path.exists(model):
        warn("нет модели {} — сначала запусти {}".format(model, part["source"]))
        return
    doc, doc2d7 = new_drawing(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    axes, x0, y0 = place(part)
    try:
        make_view(kompas, app, api7, c, doc, doc2d7, d2, model, part, x0, y0)
    except Exception:
        warn("вид с модели — " + _last())
    try:
        d2.ksOpenView(0)
        draw_axes(d2, x0, y0, axes)
        for i, s in enumerate(("Твёрдая копия {} МД соответствует электронной модели".format(marking),
                               "изделия {} ЭМД.".format(marking))):
            d2.ksText(TEXT_X, TEXT_Y - i * TEXT_STEP, 0, TEXT_H, 1, 0, s)
    except Exception:
        warn("оси или текст «Твёрдая копия» — " + _last())
    fill_stamp(kompas, doc, c, {1: name, 2: marking, 3: MATERIAL, 5: "", 6: SCALE_TXT, 9: GROUP,
                                110: DEVELOPER, 111: CHECKER})
    try:
        if doc.SaveAs(path) is False:
            raise RuntimeError("SaveAs = False")
        print("  сохранено:", path)
    except Exception:
        warn("сохранение листа (закрой старый файл и запусти ещё раз, или сохрани руками)")


def main():
    names = [a.lower() for a in sys.argv[1:]] or list(PARTS)
    wrong = [n for n in names if n not in PARTS]
    if wrong:
        print("не знаю деталь «{}», есть: {}".format(wrong[0], ", ".join(PARTS)))
        return 1
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    for n in names:
        try:
            make_sheet(kompas, app, api7, c, PARTS[n])
        except Exception:
            problems.append("лист «{}» не сделан, текст ошибки выше".format(PARTS[n]["name"]))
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
