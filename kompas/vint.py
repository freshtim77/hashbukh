# -*- coding: utf-8 -*-
"""
Винт 04.054.002 — 3D-модель в КОМПАС-3D v24 по чертежу.

запуск:  python vint.py
сохраняет "04.054.002 Винт.m3d" рядом со скриптом.

ось X — ось винта (левый торец резьбы x=0, торец головки x=80).
"""

import math
import os
import sys
import traceback

# ================= размеры по чертежу (мм) =================
L = 80.0            # общая длина
D_SHAFT = 8.0       # стержень (резьба M8)
THREAD_L = 44.0     # длина резьбы от левого торца
THREAD_P = 1.25     # шаг M8 (крупный)
D_COLLAR = 16.0     # буртик
X_COLLAR = L - 24.0 # начало буртика (80-24 = 56)
COLLAR_L = 10.0
D_HEAD = 26.0       # головка с рифлением
RECESS_D = 22.0     # выточка в торце головки (на чертеже не проставлена, взято по пропорциям)
RECESS_DEPTH = 5.0
CH = 1.0            # все фаски 1x45°

# рифление косое на головке (настоящая геометрия: винтовые канавки по кругу)
KNURL = True
KNURL_N = 40        # число канавок по окружности (вдоль оси между ними ~1,2 — как линии на чертеже)
KNURL_ANGLE = 60.0  # угол наклона канавок к оси винта, ° (как наклонные линии на чертеже)
KNURL_DEPTH = 0.6   # глубина канавки
KNURL_HALF_W = 0.6  # полуширина треугольного профиля канавки (вдоль оси, на r = R+0,6)

NAME = "Винт"
MARKING = "04.054.002"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
DENSITY = 7.85
SAVE = True
# ===========================================================


def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    const = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    const_3d = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, const, const_3d


def profile():
    """половина профиля тела вращения (x, r) — с фасками и выточкой."""
    r_s, r_c, r_h, r_r = D_SHAFT / 2, D_COLLAR / 2, D_HEAD / 2, RECESS_D / 2
    x_c, x_h = X_COLLAR, X_COLLAR + COLLAR_L
    return [
        (0, 0),
        (0, r_s - CH), (CH, r_s),                 # фаска на конце резьбы
        (x_c, r_s),
        (x_c, r_c - CH), (x_c + CH, r_c),         # фаска буртика
        (x_h, r_c),
        (x_h, r_h - CH), (x_h + CH, r_h),         # фаска головки слева
        (L - CH, r_h), (L, r_h - CH),             # фаска головки справа
        (L, r_r),
        (L - RECESS_DEPTH, r_r),                  # выточка
        (L - RECESS_DEPTH, 0),
    ]


def pick(part, c3, kind, x, y, z):
    """найти ровно одну грань/ребро, проходящее через точку (x, y, z)."""
    col = part.EntityCollection(kind)
    col.SelectByPoint(x, y, z)
    n = col.GetCount()
    if n != 1:
        raise RuntimeError("по точке ({}, {}, {}) найдено объектов: {}".format(x, y, z, n))
    return col.First()


def thread_params(td):
    td.allLength = False
    td.autoDefinDr = False
    td.dr = D_SHAFT
    td.p = THREAD_P


def make_thread(part, c3):
    r = D_SHAFT / 2

    # способ 1: база — цилиндрическая грань стержня, начало — левый торец, длина 44 от торца
    try:
        face = pick(part, c3, c3.o3d_face, THREAD_L / 2, r, 0)      # точка на стержне в зоне резьбы
        begin = pick(part, c3, c3.o3d_face, 0, (r - CH) / 2, 0)     # левый торец (круг Ø6)
        thr = part.NewEntity(c3.o3d_thread)
        td = thr.GetDefinition()
        td.SetBaseObject(face)
        td.SetFaceBegin(begin)
        thread_params(td)
        td.length = THREAD_L
        if thr.Create():
            print("резьба: способ 1, длина", td.length, "мм от левого торца")
            return True
        print("  резьба способом 1 не создалась, пробую способ 2")
    except Exception as e:
        print("  резьба способом 1 не вышла:", e)

    # способ 2: база — левая кромка цилиндра (конец фаски), длина 43 (+1 мм фаски = 44)
    try:
        edge = pick(part, c3, c3.o3d_edge, CH, r, 0)
        thr = part.NewEntity(c3.o3d_thread)
        td = thr.GetDefinition()
        td.SetBaseObject(edge)
        thread_params(td)
        td.length = THREAD_L - CH
        if thr.Create():
            print("резьба: способ 2, длина", td.length, "мм от кромки фаски")
            return True
    except Exception as e:
        print("  резьба способом 2 не вышла:", e)
    return False


# ---------------------------------------------------------------------------
# рифление: одна винтовая канавка (профиль-треугольник протягивается по 3D-кривой),
# потом массив по окружности. траекторию задаём точками сами, чтобы точно знать, где она начинается.
def _add_vertex(defn, x, y, z):
    for args in ((x, y, z, 1.0), (x, y, z), (x, y, z, 1.0, 0.0)):
        try:
            r = defn.AddVertex(*args)
            if r is None or r:
                return True
        except Exception:
            continue
    return False


def knurl_path(part, c3, x0, x1, r):
    """винтовая линия на радиусе r от x0 до x1 (угол KNURL_ANGLE к оси), сплайн или ломаная."""
    tan_a = math.tan(math.radians(KNURL_ANGLE))
    pts = []
    n = int((x1 - x0) / 0.5)
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / n
        th = -(x - x0) * tan_a / r                 # знак — чтобы на виде спереди (с +Z) линии шли как на чертеже
        pts.append((x, r * math.cos(th), r * math.sin(th)))
    errors = []
    for kind_name in ("o3d_spline", "o3d_polyline"):
        kind = getattr(c3, kind_name, None)
        if kind is None:
            continue
        try:
            ent = part.NewEntity(kind)
            defn = ent.GetDefinition()
            try:
                defn.closed = False
            except Exception:
                pass
            if not all(_add_vertex(defn, *p) for p in pts):
                errors.append(kind_name + ": AddVertex")
                continue
            if ent.Create():
                return ent
            errors.append(kind_name + ": Create")
        except Exception as e:
            errors.append("{}: {}".format(kind_name, e))
    raise RuntimeError("траектория рифления не построилась ({})".format("; ".join(errors)))


def make_knurl(part, c3):
    r = D_HEAD / 2
    x0, x1 = X_COLLAR + COLLAR_L - 2.0, L + 2.0      # с запасом за обе стороны головки
    path = knurl_path(part, c3, x0, x1, r)

    # профиль канавки в плоскости XOY (она проходит через начало траектории (x0, r, 0))
    sketch = part.NewEntity(c3.o3d_sketch)
    sk = sketch.GetDefinition()
    sk.SetPlane(part.GetDefaultEntity(c3.o3d_planeXOY))
    sketch.Create()
    d2 = sk.BeginEdit()
    tri = [(x0 - KNURL_HALF_W, r + 0.6), (x0 + KNURL_HALF_W, r + 0.6), (x0, r - KNURL_DEPTH)]
    for i in range(3):
        a, b = tri[i], tri[(i + 1) % 3]
        d2.ksLineSeg(a[0], a[1], b[0], b[1], 1)
    sk.EndEdit()

    cut = part.NewEntity(c3.o3d_cutEvolution)
    cd = cut.GetDefinition()
    try:
        cd.cut = True
    except Exception:
        pass
    cd.SetSketch(sketch)
    arr = cd.PathPartArray()
    arr.Add(path)
    if not cut.Create():
        raise RuntimeError("кинематический вырез канавки не создался")
    try:                                             # траекторию прячем: иначе торчит тонкой дугой через буртик
        path.hidden = True
        path.Update()
    except Exception as e:
        print("! спрячь руками в дереве «Сплайн:1»:", e)

    # массив по окружности вокруг оси винта (ось X)
    cc = part.NewEntity(c3.o3d_circularCopy)
    ccd = cc.GetDefinition()
    ccd.SetAxis(part.GetDefaultEntity(c3.o3d_axisOX))
    step = 360.0 / KNURL_N
    try:
        ccd.SetCopyParamAlongDir(KNURL_N, step, False, False)
    except Exception:
        ccd.count2, ccd.step2, ccd.factor2 = KNURL_N, step, False
    try:
        ops = ccd.GetOperationArray()
    except Exception:
        ops = ccd.OperationArray()
    ops.Add(cut)
    if not cc.Create():
        raise RuntimeError("массив канавок по окружности не создался (одна канавка есть)")
    print("рифление: {} канавок под {:g}°".format(KNURL_N, KNURL_ANGLE))


def build(kompas, c, c3):
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)

    # ---------- тело вращения ----------
    sketch = part.NewEntity(c3.o3d_sketch)
    sk = sketch.GetDefinition()
    sk.SetPlane(part.GetDefaultEntity(c3.o3d_planeXOY))
    sketch.Create()
    d2 = sk.BeginEdit()
    d2.ksLineSeg(-5, 0, L + 5, 0, 3)  # ось вращения
    pts = profile()
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        d2.ksLineSeg(x1, y1, x2, y2, 1)
    sk.EndEdit()

    rot = part.NewEntity(c3.o3d_bossRotated)
    rd = rot.GetDefinition()
    rd.directionType = c3.dtNormal
    rd.SetSideParam(True, 360)
    rd.SetSketch(sketch)
    rot.Create()

    # ---------- условная резьба M8: ТОЛЬКО от левого торца на 44 мм ----------
    if not make_thread(part, c3):
        print("! резьба не наложилась автоматически — поставь руками:")
        print("  Элементы оформления → Условное изображение резьбы →")
        print("  кликни ЛЕВУЮ кромку стержня (у фаски), длина 44, M8x1,25")

    # ---------- рифление косое на головке ----------
    if KNURL:
        try:
            make_knurl(part, c3)
        except Exception as e:
            print("! рифление не получилось:", e)
            print("  (скинь этот текст в чат; винт без рифления всё равно сохранится)")

    # ---------- свойства ----------
    part.name = NAME
    part.marking = MARKING
    try:
        part.SetMaterial(MATERIAL, DENSITY)
    except Exception:
        print("! материал не проставился, задай руками")
    part.Update()

    if SAVE:
        try:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "{} {}.m3d".format(MARKING, NAME))
            doc.SaveAs(path)
            print("сохранено:", path)
        except Exception:
            print("! не получилось сохранить, сохрани руками (Ctrl+S)")


def main():
    print("материал в скрипте:", MATERIAL)
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, c, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    print("строю винт 04.054.002...")
    try:
        build(kompas, c, c3)
    except Exception:
        print("\nошибка при построении (скинь этот текст в чат):\n")
        traceback.print_exc()
        return 1

    print("\nготово!")
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
