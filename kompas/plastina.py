# -*- coding: utf-8 -*-
"""
Пластина — 3D-модель в КОМПАС-3D v24.

запуск:  python plastina.py
сохраняет "<обозначение> Пластина.m3d" рядом со скриптом.

пластина лежит на корпусе сверху: к нему её тянут 4 винта М6, а от сдвига держат 2 штифта Ø5.
ряды отверстий те же, что в корпусе, поэтому их размеры берутся из korpus.py — он должен лежать рядом.

система координат модели: ось X — вдоль пластины (x=0 — левый торец со скруглениями),
ось Y — вверх (y=0 — низ, он ложится на корпус, y=10 — верх, выступы уходят вниз до y=-8), ось Z — поперёк, z=0 — середина.
"""

import os
import sys
import traceback

import korpus as K

# ================= размеры (мм): сняты по фоткам кондуктора 54 =================
PLATE_L = 50.0            # длина (замер штангенциркулем: 50,0)
PLATE_W = 44.0            # ширина, заподлицо с корпусом
PLATE_T = 10.0            # толщина
PLATE_R = 5.0             # скругление двух левых углов

# отверстия над резьбой M6 корпуса — под винты ГОСТ 1491-80
CB_D, CB_H = 11.0, 6.0    # цековка: головка винта М6 — Ø10, под неё Ø11 (ГОСТ 12876-67)
CL_D = 6.6                # сквозное под стержень М6 (ГОСТ 11284-75, средний ряд)
# отверстия под штифты — Ø5, как в корпусе (K.PIN_D), сверху цековка: штифты на кондукторе утоплены
PIN_CB_D = 9.0            # по фотке
PIN_CB_H = 3.0            # глубина: по фотке точно не снять, при случае проверь глубиномером

# отверстия у левого края, над уступом корпуса
X_EXTRA = 6.0             # от левого торца
D_CSK = 4.0               # Ø4 с зенковкой, 2 отв. (в тех же рядах ±15)
CSK = 1.5                 # зенковка 1,5x45 -> Ø7 сверху
BOSS_D = 7.0              # эти отверстия вытянуты вниз: под пластиной вокруг них трубчатые выступы
BOSS_H = 8.0              # на сколько торчат; снято с фоток, точность около 1 мм — проверь штангенциркулем
D_SMALL = 3.0             # Ø3, 2 отв.
SMALL_Z = 6.5             # ±6,5 (между ними 13)

NAME = "Пластина"
MARKING = "04.054.004"    # отсюда обозначение берут чертёж, сборка, СБ и спецификация
MATERIAL = K.MATERIAL
# ===============================================================================

warn, problems = K.warn, K.problems


def build(kompas, c, c3, ax):
    doc = kompas.Document3D()
    doc.Create(False, True)
    part = doc.GetPart(c3.pTop_Part)

    # ---------- 1. плита 50 x 44 x 10 ----------
    sketch, sk = K.sketch_on(part, c3, part.GetDefaultEntity(c3.o3d_planeXOY))
    d2 = sk.BeginEdit()
    K.poly(d2, [(0, 0), (PLATE_L, 0), (PLATE_L, PLATE_T), (0, PLATE_T)])
    sk.EndEdit()
    K.extrude(part, c3, sketch, PLATE_W / 2, PLATE_W / 2)

    # ---------- 2. скругление левых углов ----------
    try:
        ent = part.NewEntity(c3.o3d_fillet)
        fd = ent.GetDefinition()
        fd.radius = PLATE_R
        fd.tangent = False
        edges = fd.array()
        for z in (PLATE_W / 2, -PLATE_W / 2):
            col = part.EntityCollection(c3.o3d_edge)
            col.SelectByPoint(0, PLATE_T / 2, z)
            if col.GetCount() != 1:
                raise RuntimeError("не нашёл ребро")
            edges.Add(col.First())
        if not ent.Create():
            raise RuntimeError("Create() = False")
    except Exception as e:
        warn("скругление R{:g} углов пластины ({}) — сделай руками".format(PLATE_R, e))

    # ---------- 3. трубчатые выступы снизу (пока сплошные, отверстие просверлится на шаге 4) ----------
    rb = BOSS_D / 2
    boss = [(X_EXTRA, [(X_EXTRA, 1), (X_EXTRA + rb, 1), (X_EXTRA + rb, -BOSS_H), (X_EXTRA, -BOSS_H)])]
    for z in (K.HOLE_ROW_Z, -K.HOLE_ROW_Z):                 # на 1 мм заходят в пластину, чтобы срослись
        try:
            K.drill(part, c3, ax, z, boss, -BOSS_H - 5, 5, cut=False)
            if not K.count_faces(part, c3, X_EXTRA + rb, -BOSS_H / 2, z):
                raise RuntimeError("выступа нет на месте")
        except Exception:
            warn("выступ Ø{:g} на z={} — {}".format(BOSS_D, z, traceback.format_exc().splitlines()[-1]))

    # ---------- 4. отверстия ----------
    up, low = PLATE_T + 1, -1.0             # контуры чуть длиннее пластины, чтобы срез был чистый

    def screw(xc):
        r, rc = CL_D / 2, CB_D / 2
        return xc, [(xc, up), (xc + rc, up), (xc + rc, PLATE_T - CB_H), (xc + r, PLATE_T - CB_H), (xc + r, low), (xc, low)]

    def pin(xc):
        r, rc = K.PIN_D / 2, PIN_CB_D / 2
        return xc, [(xc, up), (xc + rc, up), (xc + rc, PLATE_T - PIN_CB_H), (xc + r, PLATE_T - PIN_CB_H), (xc + r, low), (xc, low)]

    def plain(xc, d):
        return xc, [(xc, up), (xc + d / 2, up), (xc + d / 2, low), (xc, low)]

    def csk(xc):
        r = D_CSK / 2
        end = -BOSS_H - 1                   # сквозь пластину и выступ
        return xc, [(xc, up), (xc + r + CSK + 1, up), (xc + r, PLATE_T - CSK), (xc + r, end), (xc, end)]

    row = [csk(X_EXTRA), screw(K.X_M6[0]), pin(K.X_D5), screw(K.X_M6[1])]
    for z, items in ((K.HOLE_ROW_Z, row), (-K.HOLE_ROW_Z, row),
                     (SMALL_Z, [plain(X_EXTRA, D_SMALL)]), (-SMALL_Z, [plain(X_EXTRA, D_SMALL)])):
        try:
            K.drill(part, c3, ax, z, items, -BOSS_H - 5, PLATE_T + 5)
            x, d = (X_EXTRA, D_SMALL) if abs(z) == SMALL_Z else (K.X_D5, K.PIN_D)
            if K.count_faces(part, c3, x + d / 2, PLATE_T / 2, z) != 1:
                warn("отверстия на z={} — проверь, что встали на свои места".format(z))
        except Exception:
            warn("отверстия на z={} — {}".format(z, traceback.format_exc().splitlines()[-1]))

    # ---------- свойства ----------
    part.name = NAME
    part.marking = MARKING
    try:
        part.SetMaterial(MATERIAL, K.DENSITY)
    except Exception:
        warn("материал — задай руками")
    part.Update()
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "{} {}.m3d".format(MARKING, NAME))
        doc.SaveAs(path)
        print("сохранено:", path)
    except Exception:
        warn("сохранение (сохрани руками Ctrl+S)")


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, c, c3 = K.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    print("проверяю оси эскизов (временная деталь, сама закроется)...")
    ax = K.detect_axes(kompas, c3)

    print("строю пластину {}...".format(MARKING))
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
