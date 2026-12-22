# -*- coding: utf-8 -*-
"""
Корпус (с приваренной сверху пластиной) — 3D-модель в КОМПАС-3D v24.

запуск:  python korpus.py
сохраняет "<обозначение> Корпус.m3d" рядом со скриптом.

система координат модели:
  ось X — ось расточки Ø20 (x=0 — левый торец основания, x=50 — правый торец с M8),
  ось Y — вверх (y=0 — низ основания, y=50 — верх корпуса, y=60 — верх пластины),
  ось Z — поперёк (z=0 — ось расточки, +Z — к нам, на виде спереди).

строится только сам корпус + пластина. винты М6 и кондукторные втулки — отдельные модели (standart.py),
их вставляет в сборку sborka.py; отверстия под них здесь.
"""

import math
import os
import sys
import traceback

# ================= размеры по чертежу (мм) =================
# основание
BASE_L = 50.0             # длина основания вдоль оси (вид сверху: 50)
BASE_H = 10.0             # толщина основания
BASE_Z = 35.0             # основание симметрично оси: 13 + 44 + 13 = 70
GROOVE_B = 44.0           # паз снизу: ширина по низу
GROOVE_T = 32.0           # ширина по верху
GROOVE_H = 6.0            # глубина паза

# корпус (над основанием)
BODY_W = 44.0             # ширина корпуса (вид слева: 44)
BODY_X0 = 5.0             # дно выборки под зажим: 5 мм от левого торца
RECESS_Z = 10.0           # выборка идёт от заднего края до z=+10 (по касательной к Ø20),
                          # ближе к нам корпус заподлицо с торцом основания (x=0)
STEP_X = 10.0             # верхняя часть корпуса начинается с x=10 (уступ)
STEP_H = 35.0             # высота уступа
BODY_H = 50.0             # верх корпуса (как на чертеже: 50)

# приваренная пластина (её нет на старом чертеже — снята по фоткам)
PLATE_T = 10.0            # толщина пластины
PLATE_L = 50.0            # длина вдоль оси (замер штангенциркулем: 50,0)
PLATE_W = 44.0            # ширина (замер ~45, взял заподлицо с корпусом 44)
PLATE_R = 5.0             # скругление двух левых углов пластины
TOP = BODY_H + PLATE_T    # верх детали = 60

# расточка вдоль оси (вид спереди, разрез)
AXIS_Y = 20.0             # ось расточки от низа
BORE_D = 20.0
BORE_X1 = BODY_X0 + 32.0  # Ø20 глубиной 32 -> x = 37
M8_L = 4.0                # резьба M8 в стенке, длина 4
M8_D = 8.0
M8_DMINOR = 6.8           # отверстие под резьбу M8 (сверло 6,8)

# отверстие вдоль оси на высоте 40 и паз поперёк него
HOLE2_Y = 40.0
SLOT_H = 2.0              # паз 2x3 на всю ширину корпуса, на торце над уступом
SLOT_L = 3.0
D2_MID = 5.0              # Ø5 насквозь
D2_CB = 10.0              # Ø10 с правого торца
D2_CB_L = 7.0             # глубина Ø10

# вертикальные отверстия (сверху, через пластину в корпус)
HOLE_ROW_Z = 15.0         # ряды ±15 (между рядами 30)
X_M6 = (19.0, 41.0)       # M6 4 отв. (между ними 22)
X_D5 = 30.0               # Ø5 2 отв. (20 от правого торца)
V_DEPTH = 20.0            # Ø5: глубина от верха пластины (10 пластина + 10 корпус)
M6_D = 6.0                # резьба — в корпусе
M6_DRILL = 5.0
M6_DEPTH = 12.0           # глубина сверления под M6 в корпусе
M6_THREAD = 10.0          # глубина резьбы: винт М6×12 заходит на 8, запас 2 (как на ручной СБ)
M6_CH = 1.0               # фаска 1x45 на входе в корпус
CB_D, CB_H = 11.0, 6.0    # в пластине над M6: цековка Ø11 под головку Ø10 (ГОСТ 12876-67), глубина 6 — с ручной СБ
CL_D = 7.0                # и дальше Ø7 насквозь

# отверстия под кондукторные втулки (только в пластине, насквозь). диаметры — наружные D втулок, см. standart.py
X_EXTRA = 6.0             # от левого торца
D_BIG = 7.1               # Ø7,1H7, 2 отв. (в рядах ±15) — втулка с отверстием 3,6
D_SMALL = 5.0             # Ø5H7, 2 отв. — втулка с отверстием 2,5
SMALL_Z = 6.5             # ±6,5 (между ними 13)

NAME = "Корпус"
# обозначение берётся отсюда во все скрипты (чертёж, сборка, СБ, спецификация) — менять только здесь.
# у зажима и винта 04.054.003 и 04.054.002, на кондукторе краской «54», поэтому корпус — 04.054.001
MARKING = "04.054.001"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
DENSITY = 7.85
SAVE = True
# ===========================================================

problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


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


# ---------------------------------------------------------------------------
def poly(d2, pts, style=1):
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d2.ksLineSeg(x1, y1, x2, y2, style)


def count_faces(part, c3, x, y, z):
    col = part.EntityCollection(c3.o3d_face)
    col.SelectByPoint(x, y, z)
    return col.GetCount()


def sketch_on(part, c3, plane):
    sketch = part.NewEntity(c3.o3d_sketch)
    sk = sketch.GetDefinition()
    sk.SetPlane(plane)
    sketch.Create()
    return sketch, sk


def offset_plane(part, c3, base, dist, forward):
    pl = part.NewEntity(c3.o3d_planeOffset)
    pd = pl.GetDefinition()
    pd.SetPlane(base)
    pd.offset = dist
    pd.direction = forward
    try:
        pl.hidden = True
    except Exception:
        pass
    pl.Create()
    return pl


def extrude(part, c3, sketch, fwd, back, cut=False):
    ent = part.NewEntity(c3.o3d_cutExtrusion if cut else c3.o3d_bossExtrusion)
    ed = ent.GetDefinition()
    if back > 0 and fwd > 0:
        ed.directionType = c3.dtBoth
        ed.SetSideParam(True, c3.etBlind, fwd, 0, False)
        ed.SetSideParam(False, c3.etBlind, back, 0, False)
    elif fwd > 0:
        ed.directionType = c3.dtNormal
        ed.SetSideParam(True, c3.etBlind, fwd, 0, False)
    else:
        ed.directionType = c3.dtReverse
        ed.SetSideParam(False, c3.etBlind, back, 0, False)
    ed.SetSketch(sketch)
    return ent.Create()


def revolve(part, c3, sketch, cut=True):
    ent = part.NewEntity(c3.o3d_cutRotated if cut else c3.o3d_bossRotated)
    rd = ent.GetDefinition()
    rd.directionType = c3.dtNormal
    rd.SetSideParam(True, 360)
    rd.SetSketch(sketch)
    return ent.Create()


# ---------------------------------------------------------------------------
def detect_axes(kompas, c3):
    """во временной детали смотрим, как оси эскизов ложатся на оси модели.
    так не надо гадать, куда смотрит эскиз на плоскости ZY и на смещённой плоскости."""
    res = {"xoy_fwd": 1, "yoz": ("z", 1, "y", 1), "off": {True: (1, 1, 1), False: (-1, 1, 1)}}
    doc = kompas.Document3D()
    doc.Create(True, True)
    try:
        part = doc.GetPart(c3.pTop_Part)

        # 1) XOY: куда идёт выдавливание "вперёд" (+Z или -Z)
        sketch, sk = sketch_on(part, c3, part.GetDefaultEntity(c3.o3d_planeXOY))
        d2 = sk.BeginEdit()
        poly(d2, [(30, 0), (32, 0), (32, 2), (30, 2)])
        sk.EndEdit()
        extrude(part, c3, sketch, 1, 0)
        if count_faces(part, c3, 31, 1, -1) and not count_faces(part, c3, 31, 1, 1):
            res["xoy_fwd"] = -1

        # 2) плоскость ZY: квадрат в эскизе (10..12, 20..22)
        sketch, sk = sketch_on(part, c3, part.GetDefaultEntity(c3.o3d_planeYOZ))
        d2 = sk.BeginEdit()
        poly(d2, [(10, 20), (12, 20), (12, 22), (10, 22)])
        sk.EndEdit()
        extrude(part, c3, sketch, 1, 1)   # в обе стороны, грань по x=+-1
        found = None
        for x in (1.0, -1.0):
            for (ax_x, sx, ax_y, sy) in (("z", 1, "y", 1), ("z", -1, "y", 1), ("z", 1, "y", -1), ("z", -1, "y", -1),
                                         ("y", 1, "z", 1), ("y", -1, "z", 1), ("y", 1, "z", -1), ("y", -1, "z", -1)):
                p = {"x": x, "y": 0.0, "z": 0.0}
                p[ax_x] = 11 * sx
                p[ax_y] = 21 * sy
                if count_faces(part, c3, p["x"], p["y"], p["z"]) == 1:
                    found = (ax_x, sx, ax_y, sy)
                    break
            if found:
                break
        if found:
            res["yoz"] = found
        else:
            print("  (не определил оси плоскости ZY, беру по умолчанию)")

        # 3) смещённые от XOY плоскости (direction True и False): знак z и оси эскиза
        for fwd, dist, (qx, qy) in ((True, 5.0, (61, 41)), (False, 8.0, (71, 51))):
            pl = offset_plane(part, c3, part.GetDefaultEntity(c3.o3d_planeXOY), dist, fwd)
            sketch, sk = sketch_on(part, c3, pl)
            d2 = sk.BeginEdit()
            poly(d2, [(qx - 1, qy - 1), (qx + 1, qy - 1), (qx + 1, qy + 1), (qx - 1, qy + 1)])
            sk.EndEdit()
            extrude(part, c3, sketch, 0.5, 0.5)
            found = None
            for zs in (1, -1):
                for xs in (1, -1):
                    for ys in (1, -1):
                        n = count_faces(part, c3, qx * xs, qy * ys, dist * zs + 0.5) + \
                            count_faces(part, c3, qx * xs, qy * ys, dist * zs - 0.5)
                        if n >= 1:
                            found = (zs, xs, ys)
                            break
                    if found:
                        break
                if found:
                    break
            if found:
                res["off"][fwd] = found
            else:
                print("  (не определил оси смещённой плоскости {}, беру по умолчанию)".format(fwd))
    except Exception:
        print("  (проверка осей эскизов не прошла, беру по умолчанию):",
              traceback.format_exc().splitlines()[-1])
    try:
        doc.close()
    except Exception:
        pass
    print("  оси эскизов:", res)
    return res


# ---------------------------------------------------------------------------
def build(kompas, c, c3, ax):
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)
    xoy = part.GetDefaultEntity(c3.o3d_planeXOY)

    # ---------- 1. основание 50 x 70 x 10 ----------
    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    poly(d2, [(0, 0), (BASE_L, 0), (BASE_L, BASE_H), (0, BASE_H)])
    sk.EndEdit()
    extrude(part, c3, sketch, BASE_Z, BASE_Z)

    # ---------- 2. корпус с уступом + приваренная пластина (одним контуром) ----------
    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    poly(d2, [
        (0, BASE_H), (BASE_L, BASE_H), (BASE_L, TOP), (BASE_L - PLATE_L, TOP),
        (BASE_L - PLATE_L, BODY_H), (STEP_X, BODY_H), (STEP_X, STEP_H), (0, STEP_H),
    ])
    sk.EndEdit()
    extrude(part, c3, sketch, BODY_W / 2, BODY_W / 2)
    if PLATE_W != BODY_W:
        warn("PLATE_W отличается от BODY_W — пластина построена шириной корпуса")

    # скругление левых углов пластины
    try:
        ent = part.NewEntity(c3.o3d_fillet)
        fd = ent.GetDefinition()
        fd.radius = PLATE_R
        fd.tangent = False
        edges = fd.array()
        for z in (BODY_W / 2, -BODY_W / 2):
            col = part.EntityCollection(c3.o3d_edge)
            col.SelectByPoint(BASE_L - PLATE_L, BODY_H + PLATE_T / 2, z)
            if col.GetCount() != 1:
                raise RuntimeError("не нашёл ребро пластины")
            edges.Add(col.First())
        if not ent.Create():
            raise RuntimeError("Create() = False")
    except Exception as e:
        warn("скругление R{:g} углов пластины ({}) — сделай руками".format(PLATE_R, e))

    # ---------- 3. паз снизу (трапеция 44/32, глубина 6), сквозной вдоль оси ----------
    yoz = part.GetDefaultEntity(c3.o3d_planeYOZ)
    ax_x, sx, ax_y, sy = ax["yoz"]

    def to_sk(y, z):
        v = {"y": y, "z": z}
        return v[ax_x] * sx, v[ax_y] * sy

    sketch, sk = sketch_on(part, c3, yoz)
    d2 = sk.BeginEdit()
    gb, gt = GROOVE_B / 2, GROOVE_T / 2
    k = GROOVE_H / (gb - gt)    # продлеваем боковины на 1 мм вниз, чтобы срез был чистый
    poly(d2, [to_sk(-1, -(gb + 1 / k)), to_sk(-1, gb + 1 / k), to_sk(GROOVE_H, gt), to_sk(GROOVE_H, -gt)])
    sk.EndEdit()
    extrude(part, c3, sketch, BASE_L + 10, BASE_L + 10, cut=True)
    zt = (gb + gt) / 2
    if count_faces(part, c3, BASE_L / 2, GROOVE_H / 2, zt) != 1:
        warn("паз снизу — проверь, что он трапецией 44/32 глубиной 6 вдоль оси")

    # ---------- 3а. выборка под зажим: x 0..5, от заднего края до z=+10, от основания до уступа ----------
    # правый нижний угол режем по хорде: остальное снимет расточка Ø20
    sketch, sk = sketch_on(part, c3, yoz)
    d2 = sk.BeginEdit()
    zb = -(BODY_W / 2 + 1)
    poly(d2, [to_sk(BASE_H, zb), to_sk(BASE_H, 0), to_sk(AXIS_Y, RECESS_Z), to_sk(STEP_H + 1, RECESS_Z),
              to_sk(STEP_H + 1, zb)])
    sk.EndEdit()
    extrude(part, c3, sketch, BODY_X0, BODY_X0, cut=True)       # в обе стороны: слева от x=0 пусто
    if not count_faces(part, c3, BODY_X0, 32, -15) or not count_faces(part, c3, 0, 32, 16):
        warn("выборка под зажим — проверь: сзади (z<10) дно на x=5, спереди корпус вровень с торцом основания")

    # ---------- 4. расточка Ø20 + конус + отверстие под M8 (вырез вращением) ----------
    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    d2.ksLineSeg(-5, AXIS_Y, BASE_L + 5, AXIS_Y, 3)
    rb, rm = BORE_D / 2, M8_DMINOR / 2
    x_m8 = BASE_L - M8_L
    poly(d2, [
        (-1, AXIS_Y), (-1, AXIS_Y + rb), (BORE_X1, AXIS_Y + rb),
        (x_m8, AXIS_Y + rm), (BASE_L + 1, AXIS_Y + rm), (BASE_L + 1, AXIS_Y),
    ])
    sk.EndEdit()
    revolve(part, c3, sketch)

    # ---------- 5. отверстие на высоте 40: Ø10x7 справа, Ø5 насквозь; паз 2x3 поперёк у уступа ----------
    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    y0 = HOLE2_Y
    d2.ksLineSeg(STEP_X - 3, y0, BASE_L + 3, y0, 3)
    r2, r3 = D2_MID / 2, D2_CB / 2
    x_cb = BASE_L - D2_CB_L
    x_cone = x_cb - (r3 - r2)                                # переход 45°, как на листе
    poly(d2, [
        (STEP_X - 1, y0), (STEP_X - 1, y0 + r2), (x_cone, y0 + r2), (x_cb, y0 + r3),
        (BASE_L + 1, y0 + r3), (BASE_L + 1, y0),
    ])
    sk.EndEdit()
    revolve(part, c3, sketch)

    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    h = SLOT_H / 2
    poly(d2, [(STEP_X - 1, y0 - h), (STEP_X + SLOT_L, y0 - h), (STEP_X + SLOT_L, y0 + h), (STEP_X - 1, y0 + h)])
    sk.EndEdit()
    extrude(part, c3, sketch, BODY_W / 2 + 1, BODY_W / 2 + 1, cut=True)

    # ---------- 6. вертикальные отверстия (через пластину в корпус) ----------
    tip = (M6_DRILL / 2) / math.tan(math.radians(59))
    y_bot = TOP - V_DEPTH                   # дно Ø5
    y_m6 = BODY_H - M6_DEPTH                # дно сверления под M6
    y_wall = (y_m6 + BODY_H) / 2            # точка на стенке отверстия под резьбу M6

    def hole_profile(xc, kind):
        if kind == "m6":
            r, r7, r9 = M6_DRILL / 2, CL_D / 2, CB_D / 2
            return [(xc, TOP + 1), (xc + r9, TOP + 1), (xc + r9, TOP - CB_H), (xc + r7, TOP - CB_H),
                    (xc + r7, BODY_H), (xc + r + M6_CH, BODY_H), (xc + r, BODY_H - M6_CH),
                    (xc + r, y_m6), (xc, y_m6 - tip)]
        if kind == "d5":
            r = 2.5
            return [(xc, TOP + 1), (xc + r, TOP + 1), (xc + r, y_bot), (xc, y_bot - tip)]
        r = {"big": D_BIG, "small": D_SMALL}[kind] / 2
        return [(xc, TOP + 1), (xc + r, TOP + 1), (xc + r, BODY_H - 1), (xc, BODY_H - 1)]

    def holes_in_plane(z_abs, items):
        # выбираем направление смещения так, чтобы плоскость встала на нужный z
        for forward in (True, False):
            zs, xs, ys = ax["off"][forward]
            if (z_abs > 0) == (zs > 0):
                break
        pl = offset_plane(part, c3, xoy, abs(z_abs), forward)
        # ВАЖНО: каждое отверстие — свой эскиз со своей осью. если в одном эскизе несколько осей,
        # компас крутит все профили вокруг одной из них и получаются кольцевые проточки по всему корпусу
        for xc, kind in items:
            sketch, sk = sketch_on(part, c3, pl)
            d2 = sk.BeginEdit()
            d2.ksLineSeg(xc * xs, (y_m6 - 5) * ys, xc * xs, (TOP + 5) * ys, 3)
            pts = hole_profile(xc, kind)
            pts = [p for i, p in enumerate(pts) if p != pts[i - 1]]      # без отрезков нулевой длины
            poly(d2, [(x * xs, y * ys) for x, y in pts])
            sk.EndEdit()
            revolve(part, c3, sketch)

    row = [(X_M6[0], "m6"), (X_D5, "d5"), (X_M6[1], "m6"), (X_EXTRA, "big")]
    for z in (HOLE_ROW_Z, -HOLE_ROW_Z):
        try:
            holes_in_plane(z, row)
            if count_faces(part, c3, X_M6[0] + M6_DRILL / 2, y_wall, z) != 1:
                warn("отверстия в ряду z={} — проверь, что встали на свои места".format(z))
        except Exception:
            warn("отверстия в ряду z={} — {}".format(z, traceback.format_exc().splitlines()[-1]))
    for z in (SMALL_Z, -SMALL_Z):
        try:
            holes_in_plane(z, [(X_EXTRA, "small")])
        except Exception:
            warn("отверстие под втулку Ø{:g} z={}".format(D_SMALL, z))

    # ---------- 7. условная резьба M6 (4 шт.) и M8 ----------
    def cosmetic_thread(point, d, p, what):
        try:
            col = part.EntityCollection(c3.o3d_face)
            col.SelectByPoint(*point)
            if col.GetCount() != 1:
                raise RuntimeError("не нашёл грань отверстия")
            thr = part.NewEntity(c3.o3d_thread)
            td = thr.GetDefinition()
            td.SetBaseObject(col.First())
            td.allLength = True
            td.autoDefinDr = False
            td.dr = d
            td.p = p
            if not thr.Create():
                raise RuntimeError("Create() = False")
        except Exception as e:
            warn("резьба {} ({}) — поставь руками: Условное изображение резьбы".format(what, e))

    for z in (HOLE_ROW_Z, -HOLE_ROW_Z):
        for xc in X_M6:
            cosmetic_thread((xc + M6_DRILL / 2, y_wall, z), M6_D, 1.0, "M6")
    cosmetic_thread((BASE_L - M8_L / 2, AXIS_Y + M8_DMINOR / 2, 0), M8_D, 1.25, "M8")

    # ---------- свойства ----------
    part.name = NAME
    part.marking = MARKING
    try:
        part.SetMaterial(MATERIAL, DENSITY)
    except Exception:
        warn("материал — задай руками")
    part.Update()

    if SAVE:
        try:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "{} {}.m3d".format(MARKING, NAME))
            doc.SaveAs(path)
            print("сохранено:", path)
        except Exception:
            warn("сохранение (сохрани руками Ctrl+S)")


def main():
    print("материал в скрипте:", MATERIAL)
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, c, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    print("проверяю оси эскизов (временная деталь, сама закроется)...")
    ax = detect_axes(kompas, c3)

    print("строю корпус {}...".format(MARKING))
    try:
        build(kompas, c, c3, ax)
    except Exception:
        print("\nошибка при построении (скинь этот текст в чат):\n")
        traceback.print_exc()
        return 1

    if problems:
        print("\nготово, но вот что проверить / скинуть мне:")
        for p in problems:
            print("  -", p)
    else:
        print("\nготово!")
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
