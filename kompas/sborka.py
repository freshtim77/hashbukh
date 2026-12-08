# -*- coding: utf-8 -*-
"""
Кондуктор — 3D-сборка в КОМПАС-3D v24.

что делает:
  1) строит недостающие мелкие детали (если их ещё нет рядом со скриптом):
       "<ВТУЛКА_1> Втулка.m3d"  — втулка Ø7/Ø4 x 10   (поз. 4, 2 шт.)
       "<ВТУЛКА_2> Втулка.m3d"  — втулка Ø5/Ø3 x 10   (поз. 5, 2 шт.)
       "Штифт 5x18.m3d"         — штифт Ø5 x 18      (поз. 6, 2 шт.)
  2) собирает "<обозначение> Кондуктор.a3d":
       корпус (с приваренной пластиной), зажим, винт, 2 втулки Ø7, 2 втулки Ø5, 2 штифта.

перед запуском рядом со скриптом должны лежать модели (их делают прошлые скрипты):
  "05.054.001 Корпус.m3d"  (korpus.py)
  "04.054.003 Зажим.m3d"   (zazhim.py)
  "04.054.002 Винт.m3d"    (vint.py)

запуск:  python sborka.py

как стоят детали (координаты корпуса: x — ось расточки, y — вверх, z — к нам):
  зажим вставлен в расточку до упора: его торец с крюком на x = -6, крюк вверх,
        внутренняя грань крюка прижата к торцу корпуса x = 5;
  винт  головкой влево, конец резьбы на x = 50 (заподлицо с правым торцом),
        буртик упирается в торец зажима;
  втулки — в отверстиях пластины у левого края (x = 6), заподлицо сверху;
  штифты — в средних отверстиях Ø5 (x = 30), торец заподлицо с пластиной.
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))

ASM_NAME = "Кондуктор"
ASM_MARKING = "04.054.000"        # ПРОВЕРЬ обозначение сборки
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
DENSITY = 7.85

KORPUS = os.path.join(HERE, "05.054.001 Корпус.m3d")
ZAZHIM = os.path.join(HERE, "04.054.003 Зажим.m3d")
VINT = os.path.join(HERE, "04.054.002 Винт.m3d")

BUSH1 = ("Втулка", "04.054.004", 7.0, 4.0, 10.0)    # имя, обозначение, Dнар, Dвн, длина
BUSH2 = ("Втулка", "04.054.005", 5.0, 3.0, 10.0)
PIN = ("Штифт 5x18", "", 5.0, 18.0)

# положение деталей в сборке
PLATE_BOTTOM, TOP = 50.0, 60.0
X_EX, ROW, Z_SMALL, X_D5 = 6.0, 15.0, 6.5, 30.0
PIN_BOTTOM = TOP - PIN[3]          # 42

problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    const_3d = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(
            api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, app, api7, const_3d


def poly(d2, pts, style=1):
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d2.ksLineSeg(x1, y1, x2, y2, style)


# ---------------------------------------------------------------------------
def make_rev_part(kompas, c3, profile, name, marking, path):
    """деталь-тело вращения вокруг оси Y (профиль в плоскости XOY, x — радиус, y — высота)."""
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)
    sketch = part.NewEntity(c3.o3d_sketch)
    sk = sketch.GetDefinition()
    sk.SetPlane(part.GetDefaultEntity(c3.o3d_planeXOY))
    sketch.Create()
    d2 = sk.BeginEdit()
    ys = [p[1] for p in profile]
    d2.ksLineSeg(0, min(ys) - 3, 0, max(ys) + 3, 3)
    poly(d2, profile)
    sk.EndEdit()
    rot = part.NewEntity(c3.o3d_bossRotated)
    rd = rot.GetDefinition()
    rd.directionType = c3.dtNormal
    rd.SetSideParam(True, 360)
    rd.SetSketch(sketch)
    rot.Create()
    part.name = name
    part.marking = marking
    try:
        part.SetMaterial(MATERIAL, DENSITY)
    except Exception:
        pass
    part.Update()
    doc.SaveAs(path)
    try:
        doc.close()
    except Exception:
        pass
    print("  сделал деталь:", os.path.basename(path))


def bush_path(b):
    return os.path.join(HERE, "{} {} Ø{:g}x{:g}.m3d".format(b[1], b[0], b[2], b[3]))


def pin_path():
    return os.path.join(HERE, "{}.m3d".format(PIN[0]))


def make_small_parts(kompas, c3):
    for b in (BUSH1, BUSH2):
        path = bush_path(b)
        if os.path.exists(path):
            continue
        name, marking, dn, dv, h = b
        rn, rv, ch = dn / 2, dv / 2, 0.3
        prof = [(rv, 0), (rn - ch, 0), (rn, ch), (rn, h), (rv, h)]
        try:
            make_rev_part(kompas, c3, prof, name, marking, path)
        except Exception:
            warn("деталь {} — {}".format(os.path.basename(path), traceback.format_exc().splitlines()[-1]))
    path = pin_path()
    if not os.path.exists(path):
        name, marking, d, h = PIN
        r, ch = d / 2, 0.5
        prof = [(0, 0), (r - ch, 0), (r, ch), (r, h - ch), (r - ch, h), (0, h)]
        try:
            make_rev_part(kompas, c3, prof, name, marking, path)
        except Exception:
            warn("деталь {} — {}".format(os.path.basename(path), traceback.format_exc().splitlines()[-1]))


# ---------------------------------------------------------------------------
def insert(kompas, app, api7, c3, adoc, path, origin, ax_x=(1, 0, 0), ax_y=(0, 1, 0)):
    """вставить компонент из файла и поставить: origin — куда встаёт начало координат детали,
    ax_x / ax_y — куда смотрят оси X и Y детали в координатах сборки."""
    name = os.path.basename(path)
    if not os.path.exists(path):
        warn("нет файла {} — сначала запусти скрипт этой детали".format(name))
        return
    top = adoc.GetPart(c3.pTop_Part)
    if not adoc.SetPartFromFile(path, top, True):
        warn("вставка " + name)
        return

    # способ 1: API5 — последний компонент в коллекции
    try:
        coll = adoc.PartCollection(True)
        comp = coll.GetByIndex(coll.GetCount() - 1)
        pl = comp.GetPlacement()
        pl.SetOrigin(*origin)
        pl.SetAxes(ax_x[0], ax_x[1], ax_x[2], ax_y[0], ax_y[1], ax_y[2])
        comp.SetPlacement(pl)
        comp.UpdatePlacement()
        return
    except Exception:
        err1 = traceback.format_exc().splitlines()[-1]

    # способ 2: API7 — IPart7.Placement
    try:
        d7 = api7.IKompasDocument3D(app.ActiveDocument)
        parts = d7.TopPart.Parts
        p7 = parts.Part(parts.Count - 1)
        pl = p7.Placement
        pl.SetOrigin(*origin)
        pl.SetAxes(ax_x[0], ax_x[1], ax_x[2], ax_y[0], ax_y[1], ax_y[2])
        p7.Placement = pl
        p7.UpdatePlacement(True)
        p7.Update()
        return
    except Exception:
        err2 = traceback.format_exc().splitlines()[-1]
    warn("положение {} (поставь сопряжениями руками) — {} / {}".format(name, err1, err2))


def build_assembly(kompas, app, api7, c3):
    adoc = kompas.Document3D()
    adoc.Create(False, False)          # False = сборка

    # 1 корпус — первым, он фиксируется в начале координат
    insert(kompas, app, api7, c3, adoc, KORPUS, (0, 0, 0))
    # 2 зажим: торец с крюком на x = -6, ось на y = 20, крюк вверх
    insert(kompas, app, api7, c3, adoc, ZAZHIM, (-6, 20, 0))
    # 3 винт: его ось X смотрит от конца резьбы к головке -> в сборке влево (-X), конец на x = 50
    insert(kompas, app, api7, c3, adoc, VINT, (50, 20, 0), ax_x=(-1, 0, 0), ax_y=(0, 1, 0))
    # 4 втулки Ø7/Ø4 — в рядах z = ±15
    for z in (ROW, -ROW):
        insert(kompas, app, api7, c3, adoc, bush_path(BUSH1), (X_EX, PLATE_BOTTOM, z))
    # 5 втулки Ø5/Ø3 — z = ±6,5
    for z in (Z_SMALL, -Z_SMALL):
        insert(kompas, app, api7, c3, adoc, bush_path(BUSH2), (X_EX, PLATE_BOTTOM, z))
    # 6 штифты в средних отверстиях Ø5
    for z in (ROW, -ROW):
        insert(kompas, app, api7, c3, adoc, pin_path(), (X_D5, PIN_BOTTOM, z))

    try:
        top = adoc.GetPart(c3.pTop_Part)
        top.name = ASM_NAME
        top.marking = ASM_MARKING
        top.Update()
    except Exception:
        warn("имя/обозначение сборки — задай руками")
    try:
        adoc.RebuildDocument()
    except Exception:
        pass
    path = os.path.join(HERE, "{} {}.a3d".format(ASM_MARKING, ASM_NAME))
    try:
        adoc.SaveAs(path)
        print("сохранено:", path)
    except Exception:
        warn("сохранение сборки (сохрани руками)")


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    print("мелкие детали (втулки, штифт)...")
    make_small_parts(kompas, c3)

    print("собираю {} {}...".format(ASM_MARKING, ASM_NAME))
    try:
        build_assembly(kompas, app, api7, c3)
    except Exception:
        print("\nошибка при сборке (скинь этот текст в чат):\n")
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
