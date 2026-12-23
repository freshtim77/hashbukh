# -*- coding: utf-8 -*-
"""
Стандартные изделия кондуктора (крепёж пластины) — 3D-модели в КОМПАС-3D v24.

запуск:  python standart.py
сохраняет рядом со скриптом две модели:
  "Винт М6х10 ГОСТ 1491-80.m3d"    — 4 шт. в сборке, тянут пластину к корпусу
  "Штифт 5х18 ГОСТ 3128-70.m3d"    — 2 шт., держат её от сдвига

отсюда же названия, количество и места установки берут sborka.py, sborka_drawing.py и specifikaciya.py.
ось каждой модели — вертикальная (Y). ноль: у винта — плоскость под головкой, у штифта — нижний торец.
"""

import math
import os
import sys
import traceback

import korpus as K
import plastina as P

HERE = os.path.dirname(os.path.abspath(__file__))

# ================= винт М6×10, ГОСТ 1491-80 (мм) =================
V_D = 6.0             # резьба М6, шаг 1; стержень короче нормальной длины резьбы (18), поэтому резьба на весь
V_L = 10.0            # 4 мм проходят пластину, 6 мм (один диаметр) — в корпусе
V_HEAD_D = 10.0       # головка
V_HEAD_H = 3.9
V_CH = 1.0            # фаска на конце
SLOT_B, SLOT_T = 1.6, 2.0      # шлиц: ширина 1,6; глубина 1,8…2,3 (ГОСТ 24669-81)

# ================= штифт 5×18, ГОСТ 3128-70, исполнение 1 (мм) =================
S_D = 5.0             # поле допуска m6, в отверстиях H7
S_L = 18.0            # 9 мм в пластине, 9 мм в корпусе
S_SUNK = 1.0          # верх штифта ниже верха пластины (утоплен в цековке, как на кондукторе)
S_A = 0.63            # высота сферического торца (сверху)
S_C = 0.8             # заходная фаска 15° (снизу)
# =================================================================

SEAT_Y = K.BODY_H + P.PLATE_T - P.CB_H      # дно цековки в сборке — сюда садится головка винта
PIN_Y = K.BODY_H + P.PLATE_T - S_SUNK - S_L # низ штифта в сборке
ROWS_Z = (K.HOLE_ROW_Z, -K.HOLE_ROW_Z)


class Item(object):
    """стандартное изделие: название для спецификации, файл модели, места в сборке, материал."""

    def __init__(self, name, places, material, profile):
        self.name, self.places, self.material, self.profile = name, places, material, profile
        self.path = os.path.join(HERE, name + ".m3d")
        self.count = len(places)


def screw_profile():
    """половина сечения: (радиус, высота)."""
    r, rh = V_D / 2, V_HEAD_D / 2
    return [(0, V_HEAD_H), (rh, V_HEAD_H), (rh, 0), (r, 0), (r, V_CH - V_L), (r - V_CH, -V_L), (0, -V_L)]


def dome(r, a, x):
    """высота сферического торца (выпуклость a на радиусе r) на расстоянии x от оси."""
    big = (r * r + a * a) / (2 * a)
    return math.sqrt(big * big - x * x) - (big - a)


def pin_profile():
    """тройка — средняя точка дуги."""
    r = S_D / 2
    return [(0, 0), (r - S_C * math.tan(math.radians(15)), 0), (r, S_C), (r, S_L - S_A),
            (r / 2, S_L - S_A + dome(r, S_A, r / 2), "дуга"), (0, S_L)]


SCREW = Item("Винт М6х10 ГОСТ 1491-80",       # «х» — буквой: знак × шрифт КОМПАСа в таблице может не показать
             [(x, SEAT_Y, z) for z in ROWS_Z for x in K.X_M6], "Сталь 35 ГОСТ 1050-2013", screw_profile())
PIN = Item("Штифт 5х18 ГОСТ 3128-70",
           [(K.X_D5, PIN_Y, z) for z in ROWS_Z], "Сталь 45 ГОСТ 1050-2013", pin_profile())
ITEMS = (SCREW, PIN)                          # порядок — как в спецификации (по алфавиту)

warn, problems = K.warn, K.problems


# ---------------------------------------------------------------------------
def revolved(part, c3, pts):
    """тело вращения вокруг вертикальной оси по точкам (радиус, высота)."""
    sketch, sk = K.sketch_on(part, c3, part.GetDefaultEntity(c3.o3d_planeXOY))
    d2 = sk.BeginEdit()
    d2.ksLineSeg(0, min(p[1] for p in pts) - 5, 0, max(p[1] for p in pts) + 5, 3)
    for i, p in enumerate(pts):
        q, q2 = pts[(i + 1) % len(pts)], pts[(i + 2) % len(pts)]
        if len(p) == 3:                       # середина дуги — уже нарисована от предыдущей точки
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
    if item is SCREW:
        slot(part, c3)
        thread(part, c3)
    part.name = item.name                     # обозначения у стандартных изделий нет — всё в наименовании
    try:
        part.SetMaterial(item.material, K.DENSITY)
    except Exception:
        warn("материал «{}» — задай руками".format(item.name))
    part.Update()
    try:
        doc.SaveAs(item.path)
        print("сохранено:", item.path)
    except Exception:
        warn("сохранение «{}» (сохрани руками Ctrl+S)".format(item.name))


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
