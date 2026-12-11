# -*- coding: utf-8 -*-
"""
Втулка подшипника АБВ.27 — 3D-модель в КОМПАС-3D v24 (по оригинальному чертежу).

запуск:  python vtulka.py
сохраняет "АБВ.27 Втулка подшипника.m3d" рядом со скриптом.
нужен рядом vtulka_geom.py (там вся геометрия контура фланца).

ось втулки — Z, фланец посередине (z = -1,5 .. +1,5), втулка z = -9,5 .. +9,5.
с какой стороны окажется донышко Ø65, скрипт проверяет сам и ориентирует эскиз фланца так,
чтобы ушки, Ø9 и M6 стояли как на виде сверху исходного чертежа (не зеркально).
"""

import math
import os
import sys
import traceback

import vtulka_geom as G

NAME = "Втулка подшипника"
MARKING = "АБВ.27"
MATERIAL = "13Х3НВМ2Ф"
DENSITY = 7.85

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "{} {}.m3d".format(MARKING, NAME))

HALF = G.L / 2           # 9,5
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
def count_faces(part, c3, x, y, z):
    col = part.EntityCollection(c3.o3d_face)
    col.SelectByPoint(x, y, z)
    return col.GetCount()


def pick(part, kind, x, y, z):
    col = part.EntityCollection(kind)
    col.SelectByPoint(x, y, z)
    if col.GetCount() < 1:
        raise RuntimeError("по точке ({:.2f}, {:.2f}, {:.2f}) ничего нет".format(x, y, z))
    return col.First()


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


def extrude_both(part, c3, sketch, each, cut=False):
    """выдавливание в обе стороны на each — так не важно, куда смотрит «вперёд»."""
    ent = part.NewEntity(c3.o3d_cutExtrusion if cut else c3.o3d_bossExtrusion)
    ed = ent.GetDefinition()
    ed.directionType = c3.dtBoth
    ed.SetSideParam(True, c3.etBlind, each, 0, False)
    ed.SetSideParam(False, c3.etBlind, each, 0, False)
    ed.SetSketch(sketch)
    if not ent.Create():
        raise RuntimeError("выдавливание не создалось")
    return ent


def ring_sketch(part, c3, plane, r1, r2):
    sketch, sk = sketch_on(part, c3, plane)
    d2 = sk.BeginEdit()
    d2.ksCircle(0, 0, r1, 1)
    d2.ksCircle(0, 0, r2, 1)
    sk.EndEdit()
    return sketch


def draw_element(d2, e, mx):
    """элемент контура фланца в эскиз (mx = 1 или -1 — зеркалим x)."""
    if e[0] == "line":
        (x1, y1), (x2, y2) = e[1], e[2]
        d2.ksLineSeg(x1 * mx, y1, x2 * mx, y2, 1)
        return
    _, c, r, p1, p2, ccw = e
    pm = G.arc_mid(c, r, p1, p2, ccw)
    d2.ksArcBy3Points(p1[0] * mx, p1[1], pm[0] * mx, pm[1], p2[0] * mx, p2[1], 1)


def edge_op(part, c3, kind, points, setup, what):
    """фаска / скругление по рёбрам, найденным по точкам."""
    try:
        ent = part.NewEntity(kind)
        df = ent.GetDefinition()
        setup(df)
        try:
            arr = df.array()
        except Exception:
            arr = df.GetArray()
        for p in points:
            arr.Add(pick(part, c3.o3d_edge, *p))
        if not ent.Create():
            raise RuntimeError("Create() = False")
    except Exception as e:
        warn("{} ({}) — сделай руками".format(what, e))


# ---------------------------------------------------------------------------
def build(kompas, c, c3):
    G.check()
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)
    xoy = part.GetDefaultEntity(c3.o3d_planeXOY)

    # 1) стенка втулки Ø78 / Ø72, длина 19 (симметрично)
    extrude_both(part, c3, ring_sketch(part, c3, xoy, G.R_BORE, G.R_OUT), HALF)

    # 2) донышко Ø72 / Ø65, толщина 2 — у одного торца
    pl = offset_plane(part, c3, xoy, HALF - G.BOTTOM / 2, True)
    extrude_both(part, c3, ring_sketch(part, c3, pl, G.R_LIP, G.R_BORE + 0.5), G.BOTTOM / 2)
    rm = (G.R_LIP + G.R_BORE) / 2
    if count_faces(part, c3, rm, 0, HALF) >= 1:
        z_bot = HALF
    elif count_faces(part, c3, rm, 0, -HALF) >= 1:
        z_bot = -HALF
    else:
        z_bot = HALF
        warn("не понял, с какой стороны донышко (беру +Z)")
    z_open = -z_bot
    zs = 1 if z_bot > 0 else -1           # направление от открытого торца к донышку
    # ориентация ушков: в прошлой версии расположение проушин вышло зеркальным относительно
    # исходного чертежа (на чертеже вид сверху, а строилось как вид снизу) — поэтому знак обратный
    mx = 1 if z_bot > 0 else -1
    print("  донышко на z = {:+g}, открытый торец на z = {:+g}".format(z_bot, z_open))

    # 3) фланец толщиной 3 посередине, с отверстиями Ø9 и под резьбу M6 (Ø5)
    sketch, sk = sketch_on(part, c3, xoy)
    d2 = sk.BeginEdit()
    for e in G.flange_outline():
        draw_element(d2, e, mx)
    d2.ksCircle(0, 0, G.R_OUT - 0.5, 1)         # внутрь стенки — тело сольётся
    for h, m in G.holes():
        d2.ksCircle(h[0] * mx, h[1], G.D_HOLE / 2, 1)
        d2.ksCircle(m[0] * mx, m[1], G.D_M6_DRILL / 2, 1)
    sk.EndEdit()
    extrude_both(part, c3, sketch, (G.FL_S1 - G.FL_S0) / 2)

    # 4) отдельной проточки нет: габарит Ø112 заложен прямо в контур фланца (концы ушков R8
    #    на Ø96 дают ровно Ø112), так что лишнего эскиза «Ø111» больше нет.

    # 5) фаски 1x45: на входе в Ø72 (открытый торец) и на наружном Ø78 у торца с донышком
    def chamfer(df):
        df.SetChamferParam(True, G.CH, G.CH)
    edge_op(part, c3, c3.o3d_chamfer, [(G.R_BORE, 0, z_open)], chamfer, "фаска 1x45 на Ø72")
    edge_op(part, c3, c3.o3d_chamfer, [(G.R_OUT, 0, z_bot)], chamfer, "фаска 1x45 на Ø78")

    # скругления R1
    def fil(df):
        df.radius = G.R_FIL
        try:
            df.tangent = True
        except Exception:
            pass
    zf = (G.FL_S1 - G.FL_S0) / 2
    edge_op(part, c3, c3.o3d_fillet, [(0, -G.R_OUT, zf), (0, -G.R_OUT, -zf)], fil, "скругления R1 у фланца")
    z_in = z_bot - zs * G.BOTTOM
    edge_op(part, c3, c3.o3d_fillet, [(0, -G.R_BORE, z_in)], fil, "скругление R1 на дне Ø72")

    # 6) условная резьба M6 (3 отв.)
    for i, (h, m) in enumerate(G.holes(), start=1):
        try:
            ux, uy = m[0] / G.norm(m), m[1] / G.norm(m)
            face = pick(part, c3.o3d_face, (m[0] + ux * G.D_M6_DRILL / 2) * mx, m[1] + uy * G.D_M6_DRILL / 2, 0)
            thr = part.NewEntity(c3.o3d_thread)
            td = thr.GetDefinition()
            td.SetBaseObject(face)
            td.allLength = True
            td.autoDefinDr = False
            td.dr = G.D_M6
            td.p = 1.0
            if not thr.Create():
                raise RuntimeError("Create() = False")
        except Exception as e:
            warn("резьба M6 отв. {} ({}) — поставь руками".format(i, e))

    # свойства
    part.name = NAME
    part.marking = MARKING
    try:
        part.SetMaterial(MATERIAL, DENSITY)
    except Exception:
        warn("материал (задай руками: {})".format(MATERIAL))
    part.Update()
    try:
        mp = part.CalcMassInertiaProperties(c3.ST_MIX_KG) if hasattr(c3, "ST_MIX_KG") else None
        if mp is not None:
            print("  масса модели: {:.3f} кг (на чертеже 0,155)".format(mp.m))
    except Exception:
        pass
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
    print("строю втулку подшипника {}...".format(MARKING))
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
