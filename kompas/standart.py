# -*- coding: utf-8 -*-
"""
Стандартные изделия кондуктора — 3D-модели в КОМПАС-3D v24.

запуск:  python standart.py
сохраняет рядом со скриптом три модели:
  "Винт М6х12 ГОСТ 1491-80.m3d"          — 4 шт. в сборке
  "Втулка 7051-0038 ГОСТ 18429-73.m3d"   — 2 шт., отверстие Ø2,5 (наружный Ø5, высота 10)
  "Втулка 7051-0054 ГОСТ 18429-73.m3d"   — 2 шт., отверстие Ø3,6 (наружный Ø7,1, высота 10)

отсюда же названия, количество и места установки берут sborka.py, sborka_drawing.py и specifikaciya.py.
штифтов нет: пластина приварена. отверстия Ø5 под них в корпусе остаются пустыми.

ось каждой модели — вертикальная (Y). ноль: у винта — плоскость под головкой, у втулки — нижний торец.
"""

import math
import os
import sys
import traceback

import korpus as K

HERE = os.path.dirname(os.path.abspath(__file__))

# ================= винт М6×12, ГОСТ 1491-80 (мм) =================
V_D = 6.0             # резьба М6, шаг 1; длина 12 меньше нормальной длины резьбы, поэтому она на весь стержень
V_L = 12.0
V_HEAD_D = 10.0       # головка
V_HEAD_H = 3.9
V_CH = 1.0            # фаска на конце
SLOT_B, SLOT_T = 1.6, 2.0      # шлиц: ширина 1,6; глубина 1,8…2,3 (ГОСТ 24669-81)

# ================= втулки, ГОСТ 18429-73, исполнение 1 (мм) =================
BUSH_H = 10.0         # высота — ровно толщина пластины
BUSH_GUIDE = 1.2      # заходный поясок снизу, 5°
D_IN_BIG, D_IN_SMALL = 3.6, 2.5        # отверстия: «Ф3,6» набито на пластине, «Ф2,5» читается хуже — ПРОВЕРЬ
R_BIG, R_SMALL = 0.6, 0.4              # скругление входа
# ==================================================================

SEAT_Y = K.TOP - K.CB_H        # дно цековки — сюда садится головка винта
ROWS_Z = (K.HOLE_ROW_Z, -K.HOLE_ROW_Z)


class Item(object):
    """стандартное изделие: название для спецификации, файл модели, места в сборке, материал."""

    def __init__(self, name, places, material, profile, file=None):
        self.name, self.file, self.places = name, file or name, places
        self.material, self.profile = material, profile
        self.path = os.path.join(HERE, self.file + ".m3d")
        self.count = len(places)


def screw_profile():
    r, rh = V_D / 2, V_HEAD_D / 2
    return [(0, V_HEAD_H), (rh, V_HEAD_H), (rh, 0), (r, 0), (r, V_CH - V_L), (r - V_CH, -V_L), (0, -V_L)]


def bush_profile(d, d_out, r_in):
    """половина сечения втулки: (радиус, высота от нижнего торца). тройка — средняя точка дуги."""
    r, ro, h = d / 2, d_out / 2, BUSH_H
    k = r_in * (1 - math.sqrt(0.5))
    low = ro - BUSH_GUIDE * math.tan(math.radians(5))
    return [(r, 0), (r, h - r_in), (r + k, h - k, "дуга"), (r + r_in, h), (ro, h), (ro, BUSH_GUIDE), (low, 0)]


VINT = Item("Винт М6х12 ГОСТ 1491-80",      # «х» — буквой: знак × шрифт КОМПАСа в таблице может не показать
            [(x, SEAT_Y, z) for z in ROWS_Z for x in K.X_M6], "Сталь 35 ГОСТ 1050-2013", screw_profile())
BUSH_SMALL = Item("Втулка 7051-0038/02500 F7 ГОСТ 18429-73",
                  [(K.X_EXTRA, K.BODY_H, z) for z in (K.SMALL_Z, -K.SMALL_Z)], "Сталь 9ХС ГОСТ 5950-2000",
                  bush_profile(D_IN_SMALL, K.D_SMALL, R_SMALL), file="Втулка 7051-0038 ГОСТ 18429-73")
BUSH_BIG = Item("Втулка 7051-0054/03600 F7 ГОСТ 18429-73",
                [(K.X_EXTRA, K.BODY_H, z) for z in ROWS_Z], "Сталь 9ХС ГОСТ 5950-2000",
                bush_profile(D_IN_BIG, K.D_BIG, R_BIG), file="Втулка 7051-0054 ГОСТ 18429-73")
ITEMS = (VINT, BUSH_SMALL, BUSH_BIG)       # порядок — как в спецификации (по алфавиту и по обозначению)

warn, problems = K.warn, K.problems


# ---------------------------------------------------------------------------
def revolved(part, c3, pts):
    """тело вращения вокруг вертикальной оси по точкам (радиус, высота)."""
    sketch, sk = K.sketch_on(part, c3, part.GetDefaultEntity(c3.o3d_planeXOY))
    d2 = sk.BeginEdit()
    d2.ksLineSeg(0, -V_L - 5, 0, BUSH_H + 5, 3)
    for i, p in enumerate(pts):
        q, q2 = pts[(i + 1) % len(pts)], pts[(i + 2) % len(pts)]
        if len(p) == 3:                    # середина дуги — уже нарисована от предыдущей точки
            continue
        if len(q) == 3:
            d2.ksArcBy3Points(p[0], p[1], q[0], q[1], q2[0], q2[1], 1)
        else:
            d2.ksLineSeg(p[0], p[1], q[0], q[1], 1)
    sk.EndEdit()
    if not K.revolve(part, c3, sketch, cut=False):
        raise RuntimeError("тело вращения не построилось")


def slot(part, c3):
    """шлиц на головке винта: паз насквозь вдоль Z."""
    sketch, sk = K.sketch_on(part, c3, part.GetDefaultEntity(c3.o3d_planeXOY))
    d2 = sk.BeginEdit()
    b, y = SLOT_B / 2, V_HEAD_H
    K.poly(d2, [(-b, y - SLOT_T), (b, y - SLOT_T), (b, y + 1), (-b, y + 1)])
    sk.EndEdit()
    if not K.extrude(part, c3, sketch, V_HEAD_D, V_HEAD_D, cut=True):
        warn("шлиц на винте")


def thread(part, c3):
    """условная резьба М6 на весь стержень."""
    try:
        col = part.EntityCollection(c3.o3d_face)
        col.SelectByPoint(V_D / 2, -V_L / 2, 0)
        if col.GetCount() != 1:
            raise RuntimeError("не нашёл грань стержня")
        thr = part.NewEntity(c3.o3d_thread)
        td = thr.GetDefinition()
        td.SetBaseObject(col.First())
        td.allLength = True
        td.autoDefinDr = False
        td.dr = V_D
        td.p = 1.0
        if not thr.Create():
            raise RuntimeError("Create() = False")
    except Exception as e:
        warn("резьба М6 на винте ({}) — поставь руками: Условное изображение резьбы".format(e))


def build(kompas, c3, item):
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)
    revolved(part, c3, item.profile)
    if item is VINT:
        slot(part, c3)
        thread(part, c3)
    part.name = item.name              # обозначения у стандартных изделий нет — всё в наименовании
    try:
        part.SetMaterial(item.material, K.DENSITY)
    except Exception:
        warn("материал «{}» — задай руками".format(item.file))
    part.Update()
    try:
        doc.SaveAs(item.path)
        print("сохранено:", item.path)
    except Exception:
        warn("сохранение «{}» (сохрани руками Ctrl+S)".format(item.file))


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, _, c3 = K.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    for item in ITEMS:
        print("строю: {} ({} шт. в сборке)".format(item.name, item.count))
        try:
            build(kompas, c3, item)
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
