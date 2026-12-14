# -*- coding: utf-8 -*-
"""
Втулка подшипника АБВ.27 — картинки «разрез 1/2» и «разрез 1/4» для отчёта (рисунок 1.9).

запуск:  python vtulka_sections.py
нужно:   рядом vtulka.py, vtulka_geom.py и уже построенная модель "АБВ.27 Втулка подшипника.m3d"
         (её делает python vtulka.py).

что делает:
  - копирует модель во временный файл (оригинал НЕ меняется);
  - в копии вырезает выдавливанием половину / четверть детали; плоскость разреза идёт
    через ось и отверстие Ø9 ушка, вырез повёрнут к зрителю в изометрии;
  - ставит изометрию XYZ, прячет плоскости/оси, сохраняет картинку:
        "сечение 1-2.png", "сечение 1-4.png" рядом со скриптом;
  - если сохранить картинку через API не вышло — оставляет разрез на экране и ждёт,
    пока ты сделаешь скрин сам (Win+Shift+S), потом Enter.
"""

import math
import os
import shutil
import sys
import traceback

import vtulka as V

HERE = V.HERE
R_BIG = 120.0          # «бесконечный» прямоугольник выреза, мм (деталь до Ø112)
CUT_EACH = 30.0        # выдавливание выреза в обе стороны (деталь по Z ±9,5)
U_ANG = -30.0          # направление на отверстие Ø9 ушка (ушки на 90°, -30°, -150°)

MODES = (
    ("1-2", "половина", ((-R_BIG, 0.0), (R_BIG, 0.0), (R_BIG, R_BIG), (-R_BIG, R_BIG))),
    ("1-4", "четверть", ((0.0, 0.0), (R_BIG, 0.0), (R_BIG, R_BIG), (0.0, R_BIG))),
)


def to_xy(t, s):
    """точка в осях (u — на ушко Ø9, n — u, повёрнутая на +90° = в сторону зрителя изометрии)."""
    a = math.radians(U_ANG)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    return t * ux + s * nx, t * uy + s * ny


def try_all(what, *funcs):
    for f in funcs:
        try:
            r = f()
            if r is not False:
                return True
        except Exception:
            pass
    print("  (не вышло: {})".format(what))
    return False


def prepare_view(doc, c, c3):
    # прячем плоскости, оси, эскизы, начало координат
    for prop in ("hideAllPlanes", "hideAllAxis", "hideAllSketches", "hideAllPlaces",
                 "hideAllSurfaces", "hideAllControlPoints", "hideAllDimensions",
                 "hideAllDesignations", "hideAllThreads"):
        try:
            setattr(doc, prop, True)
        except Exception:
            pass
    # полутоновое с каркасом
    mode = None
    for src in (c3, c):
        mode = getattr(src, "vm_ShadedWithEdges", None)
        if mode is not None:
            break
    try:
        doc.drawMode = mode if mode is not None else 4
    except Exception:
        pass
    # изометрия XYZ
    def iso():
        coll = doc.GetViewProjectionCollection()
        for i in range(coll.GetCount()):
            vp = coll.GetByIndex(i)
            if "зометри" in str(vp.name) and "XYZ" in str(vp.name).upper():
                vp.SetCurrent()
                return True
        for i in range(coll.GetCount()):
            vp = coll.GetByIndex(i)
            if "зометри" in str(vp.name):
                vp.SetCurrent()
                return True
        return False
    try_all("изометрия — поставь руками: Ориентация → Изометрия XYZ", iso)
    # показать всё
    zoom_all = getattr(c, "ZOOM_ALL", 2)
    try_all("«показать всё» — нажми F9 / кнопку «Показать всё»",
            lambda: doc.ZoomPrevNextOrAll(zoom_all),
            lambda: doc.ZoomEntireModel())
    try:
        doc.RebuildDocument()
    except Exception:
        pass


def save_png(doc, c, path):
    try:
        rp = doc.RasterFormatParam()
        rp.format = getattr(c, "FORMAT_PNG", 3)
        for name, val in (("colorBPP", 24), ("greyScale", False), ("extResolution", 200),
                          ("extScale", 1.0), ("colorType", getattr(c, "COLOROBJECT", 3)),
                          ("onlyThinLine", False)):
            try:
                setattr(rp, name, val)
            except Exception:
                pass
        if os.path.exists(path):
            os.remove(path)
        ok = doc.SaveAsToRasterFormat(path, rp)
        return bool(ok) and os.path.exists(path) and os.path.getsize(path) > 1000
    except Exception:
        return False


def one_section(kompas, c, c3, tag, title, quad):
    tmp = os.path.join(HERE, "_tmp_сечение_{}.m3d".format(tag))
    png = os.path.join(HERE, "сечение {}.png".format(tag))
    shutil.copyfile(V.MODEL_PATH, tmp)
    doc = kompas.Document3D()
    if not doc.Open(tmp, False):
        raise RuntimeError("не открылась копия модели " + tmp)
    try:
        part = doc.GetPart(c3.pTop_Part)
        xoy = part.GetDefaultEntity(c3.o3d_planeXOY)
        sketch, sk = V.sketch_on(part, c3, xoy)
        d2 = sk.BeginEdit()
        pts = [to_xy(t, s) for t, s in quad]
        for i in range(len(pts)):
            (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % len(pts)]
            d2.ksLineSeg(x1, y1, x2, y2, 1)
        sk.EndEdit()
        V.extrude_both(part, c3, sketch, CUT_EACH, cut=True)
        part.Update()
        prepare_view(doc, c, c3)
        if save_png(doc, c, png):
            print("  {}: сохранено «{}»".format(title, os.path.basename(png)))
        else:
            print("\n  {}: картинку через API сохранить не вышло.".format(title))
            print("  разрез сейчас на экране: сделай скрин Win+Shift+S (только деталь),")
            print("  сохрани как «сечение {}.png» и нажми Enter...".format(tag))
            input()
        try:
            doc.Save()
        except Exception:
            pass
    finally:
        try:
            doc.close()
        except Exception:
            pass
        try:
            os.remove(tmp)
        except Exception:
            pass


def main():
    if not os.path.exists(V.MODEL_PATH):
        print("нет модели:", V.MODEL_PATH)
        print("сначала построй её: python vtulka.py")
        return 1
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, c, c3 = V.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    code = 0
    for tag, title, quad in MODES:
        print("делаю {} ...".format(title))
        try:
            one_section(kompas, c, c3, tag, title, quad)
        except Exception:
            print("\nошибка ({}), скинь этот текст в чат:\n".format(title))
            traceback.print_exc()
            code = 1
    print("\nготово! картинки «сечение 1-2.png» и «сечение 1-4.png» лежат в", HERE)
    return code


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
