# -*- coding: utf-8 -*-
"""
Зажим 04.054.003 — построение 3D-модели в КОМПАС-3D v24 по чертежу.

запуск:  python zazhim.py

система координат модели:
  ось X — ось цилиндра (левый торец x=0, правый x=43),
  ось Y — вверх (в сторону крюка),
  ось Z — ширина крюка (симметрично, ±10).
"""

import math
import os
import sys
import traceback

# ================= размеры по чертежу (мм) =================
L = 43.0            # общая длина
D = 20.0            # наружный диаметр цилиндра
CH_OUT = 1.0        # фаска 1x45° на правом торце (наружная)

D_HOLE = 8.0        # сквозное отверстие
CH_HOLE = 1.0       # фаска 1x45° на отверстии, левый торец
D_BORE = 14.0       # расточка справа
BORE_DEPTH = 15.0   # глубина расточки от правого торца
CONE_ANGLE = 120.0  # угол конуса перехода Ø14 -> Ø8 (на чертеже не указан)

H_TOP = 26.0        # от оси до верха крюка
H_BEVEL = 15.0      # от оси до начала скоса 20°
BEVEL_ANGLE = 20.0  # угол скоса от вертикали
HOOK_INNER = L - 32.0   # внутренняя грань крюка от левого торца (43-32=11)
TOOTH_W = 3.0       # выступ зуба
TOOTH_H = 8.0       # высота зуба (на чертеже не проставлена, взято по пропорциям)
HOOK_W = 20.0       # ширина крюка (= диаметру, по виду слева)

NAME = "Зажим"
MARKING = "04.054.003"
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
DENSITY = 7.85
SAVE = True         # сохранить .m3d рядом со скриптом
# ===========================================================


def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    const = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    const_3d = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch
        )
    )
    kompas.Visible = True
    return kompas, const, const_3d


def polyline(doc2d, pts, style=1):
    """замкнутый контур из отрезков."""
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        doc2d.ksLineSeg(x1, y1, x2, y2, style)


def new_sketch(part, c3, plane_const):
    sketch = part.NewEntity(c3.o3d_sketch)
    sk_def = sketch.GetDefinition()
    sk_def.SetPlane(part.GetDefaultEntity(plane_const))
    sketch.Create()
    return sketch, sk_def


def build(kompas, c, c3):
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)
    R = D / 2

    # ---------- 1. цилиндр с наружной фаской справа (вращение) ----------
    sketch, sk = new_sketch(part, c3, c3.o3d_planeXOY)
    d2 = sk.BeginEdit()
    d2.ksLineSeg(-5, 0, L + 5, 0, 3)  # осевая линия = ось вращения
    polyline(d2, [
        (0, 0),
        (0, R),
        (L - CH_OUT, R),
        (L, R - CH_OUT),
        (L, 0),
    ])
    sk.EndEdit()

    rot = part.NewEntity(c3.o3d_bossRotated)
    rd = rot.GetDefinition()
    rd.directionType = c3.dtNormal
    rd.SetSideParam(True, 360)
    rd.SetSketch(sketch)
    rot.Create()

    # ---------- 2. крюк со скосом 20° и зубом (выдавливание в обе стороны) ----------
    x_bevel = (H_TOP - H_BEVEL) * math.tan(math.radians(BEVEL_ANGLE))
    sketch, sk = new_sketch(part, c3, c3.o3d_planeXOY)
    d2 = sk.BeginEdit()
    polyline(d2, [
        (0, 0),
        (0, H_BEVEL),
        (x_bevel, H_TOP),
        (HOOK_INNER + TOOTH_W, H_TOP),
        (HOOK_INNER + TOOTH_W, H_TOP - TOOTH_H),
        (HOOK_INNER, H_TOP - TOOTH_H),
        (HOOK_INNER, 0),
    ])
    sk.EndEdit()

    ext = part.NewEntity(c3.o3d_bossExtrusion)
    ed = ext.GetDefinition()
    ed.directionType = c3.dtBoth
    ed.SetSideParam(True, c3.etBlind, HOOK_W / 2, 0, False)
    ed.SetSideParam(False, c3.etBlind, HOOK_W / 2, 0, False)
    ed.SetSketch(sketch)
    ext.Create()

    # ---------- 3. отверстия: Ø8 с фаской, конус, расточка Ø14 (вырез вращением) ----------
    r_h = D_HOLE / 2
    r_b = D_BORE / 2
    x_bore = L - BORE_DEPTH
    x_cone = x_bore - (r_b - r_h) / math.tan(math.radians(CONE_ANGLE / 2))
    sketch, sk = new_sketch(part, c3, c3.o3d_planeXOY)
    d2 = sk.BeginEdit()
    d2.ksLineSeg(-5, 0, L + 5, 0, 3)  # ось
    polyline(d2, [
        (-1, 0),
        (-1, r_h + CH_HOLE + 1),   # продолжение фаски за торец, чтобы срез был чистый
        (CH_HOLE, r_h),
        (x_cone, r_h),
        (x_bore, r_b),
        (L + 1, r_b),
        (L + 1, 0),
    ])
    sk.EndEdit()

    cut = part.NewEntity(c3.o3d_cutRotated)
    cd = cut.GetDefinition()
    cd.directionType = c3.dtNormal
    cd.SetSideParam(True, 360)
    cd.SetSketch(sketch)
    cut.Create()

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
            folder = os.path.dirname(os.path.abspath(__file__))
            path = os.path.join(folder, "{} {}.m3d".format(MARKING, NAME))
            doc.SaveAs(path)
            print("сохранено:", path)
        except Exception:
            print("! не получилось сохранить, сохрани руками (Ctrl+S)")


def main():
    print("материал в скрипте:", MATERIAL)
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, c, c3 = connect()
    except ImportError:
        print("\nне найден pywin32:  python -m pip install pywin32\n")
        return 1
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    print("строю зажим 04.054.003...")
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
