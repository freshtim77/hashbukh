# -*- coding: utf-8 -*-
"""
Ось АБВ.15 — 3D-модель в КОМПАС-3D v24 (по оригинальному чертежу).

запуск:  python os_model.py
сохраняет "АБВ.15 Ось.m3d" рядом со скриптом.
нужен рядом os_geom.py (вся геометрия: профиль тела вращения и контур фланца).

ось детали — X модели. фланец толщиной 3 стоит симметрично плоскости YZ (x = -1,5 .. +1,5),
поэтому левый торец фланца на x = -1,5, правый торец оси на x = 78,5.
так выдавливание фланца идёт «в обе стороны» и не зависит от того, куда КОМПАС считает «вперёд».
"""

import os
import sys
import traceback

import os_geom as G

NAME = "Ось"
MARKING = "АБВ.15"
# в копии стоит «Титан. сплав ВТ20», но по оригиналу деталь цементуется (HRCэ ≥ 55),
# контроль магнитопорошковый, а масса 0,13 кг — это сталь (ВТ20 дал бы ~0,07 кг).
# поставил ту же цементуемую сталь, что у втулки этого узла. если у препода другое — поменяй тут.
MATERIAL = "13Х3НВМ2Ф"
DENSITY = 7.85

XS = -G.FL / 2              # сдвиг профиля: x модели = x чертежа - 1,5
HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))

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
def sketch_on(part, c3, plane):
    sketch = part.NewEntity(c3.o3d_sketch)
    sk = sketch.GetDefinition()
    sk.SetPlane(plane)
    sketch.Create()
    return sketch, sk


def draw_el(d2, e, dx=0.0, style=1):
    if e[0] == "line":
        (x1, y1), (x2, y2) = e[1], e[2]
        d2.ksLineSeg(x1 + dx, y1, x2 + dx, y2, style)
        return
    _, c, r, p1, p2, ccw = e
    pm = G.arc_mid(c, r, p1, p2, ccw)
    d2.ksArcBy3Points(p1[0] + dx, p1[1], pm[0] + dx, pm[1], p2[0] + dx, p2[1], style)


def extrude_both(part, c3, sketch, each, cut=False):
    ent = part.NewEntity(c3.o3d_cutExtrusion if cut else c3.o3d_bossExtrusion)
    ed = ent.GetDefinition()
    ed.directionType = c3.dtBoth
    ed.SetSideParam(True, c3.etBlind, each, 0, False)
    ed.SetSideParam(False, c3.etBlind, each, 0, False)
    ed.SetSketch(sketch)
    if not ent.Create():
        raise RuntimeError("выдавливание не создалось")
    return ent


def count_faces(part, c3, x, y, z):
    col = part.EntityCollection(c3.o3d_face)
    col.SelectByPoint(x, y, z)
    return col.GetCount()


# ---------------------------------------------------------------------------
def build(kompas, c, c3):
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)
    xoy = part.GetDefaultEntity(c3.o3d_planeXOY)
    yoz = part.GetDefaultEntity(c3.o3d_planeYOZ)

    # 1) тело вращения: Ø26 / Ø20 снаружи, горловина Ø18, полость Ø21 с R2, Ø15,
    #    все фаски (1x30°, 1,5x30°, 0,6x45°) и скругления (R1, R0,6) уже в профиле
    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    d2.ksLineSeg(XS - 5, 0, XS + G.L + 5, 0, 3)          # ось вращения
    for e in G.check(G.profile()):
        draw_el(d2, e, XS)
    sk.EndEdit()
    rot = part.NewEntity(c3.o3d_bossRotated)
    rd = rot.GetDefinition()
    rd.directionType = c3.dtNormal
    rd.SetSideParam(True, 360)
    rd.SetSketch(sketch)
    if not rot.Create():
        raise RuntimeError("тело вращения не создалось")

    # 2) фланец толщиной 3 (контур вида А), посередине круг — чтобы слился с телом вращения
    sketch, sk = sketch_on(part, c3, yoz)
    d2 = sk.BeginEdit()
    for e in G.check(G.flange_outline()):
        draw_el(d2, e)
    d2.ksCircle(0, 0, G.R_CAV + 1.0, 1)
    sk.EndEdit()
    extrude_both(part, c3, sketch, G.FL / 2)

    # 3) отверстия: 2 x Ø9 на Ø42 и 2 x Ø4,5 на Ø32 — насквозь
    try:
        sketch, sk = sketch_on(part, c3, yoz)
        d2 = sk.BeginEdit()
        for v in (G.HOLE_V, -G.HOLE_V):
            d2.ksCircle(0, v, G.D_HOLE / 2, 1)
        for u, v in G.small_holes():
            d2.ksCircle(u, v, G.D_SMALL / 2, 1)
        sk.EndEdit()
        extrude_both(part, c3, sketch, 10.0, cut=True)
    except Exception as e:
        warn("отверстия во фланце ({}) — сделай вырезом руками".format(e))

    # проверка: в торце правой части должна быть грань (значит тело вращения на месте)
    if count_faces(part, c3, XS + G.L, (G.R_IN_CH + G.R_OUT_CH) / 2, 0) < 1:
        warn("не нашёл правый торец оси — глянь модель")

    # свойства
    part.name = NAME
    part.marking = MARKING
    try:
        part.SetMaterial(MATERIAL, DENSITY)
    except Exception:
        warn("материал (задай руками: {})".format(MATERIAL))
    part.Update()
    print("  объём по расчёту {:.0f} мм³ -> {:.3f} кг (на чертеже 0,13)".format(G.volume(), G.volume() * DENSITY * 1e-6))
    try:
        doc.SaveAs(MODEL_PATH)
        print("сохранено:", MODEL_PATH)
    except Exception:
        warn("сохранение (сохрани руками Ctrl+S)")


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, c, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    print("строю ось {}...".format(MARKING))
    try:
        build(kompas, c, c3)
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
