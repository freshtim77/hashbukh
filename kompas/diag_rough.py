# -*- coding: utf-8 -*-
"""
диагностика знака шероховатости с выноской в КОМПАС 23 (какие свойства что делают).
создаёт новый лист А3, ставит пачку знаков с разными параметрами в клетки сетки и печатает,
что КОМПАС с ними сделал. запуск:  py -V:3.12 diag_rough.py
нужно прислать: вывод консоли + скрин листа (файл diag_rough.cdw рядом со скриптом).

в каждой клетке: кружок — точка на «поверхности» P (куда должна прийти стрелка выноски),
крестик — точка S (где должна начинаться полка со знаком), номер опыта — в левом нижнем углу.
"""
import os
import sys
import traceback

import korpus_drawings as K
import oform7 as O
import vtulka_drawings as VD

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "diag_rough.cdw")
CELL_W, CELL_H, COLS = 62.0, 52.0, 6


def props(r, rp):
    out = []
    for obj, names in ((r, ("BranchX0", "BranchY0", "ShelfX", "ShelfY")),
                       (rp, ("ShelfDirection", "LeaderAngle", "LeaderLength", "ArrowInside", "ArrowType"))):
        for n in names:
            try:
                v = getattr(obj, n)
                out.append("{}={}".format(n, round(v, 2) if isinstance(v, float) else v))
            except Exception:
                out.append("{}=?".format(n))
    return " ".join(out)


def main():
    kompas, app, api7, c = K.connect()
    doc, doc2d7 = VD.new_drawing_a3(app, api7, c)
    d2 = kompas.ActiveDocument2D()
    K.make_view(kompas, c, d2, 25.0, 25.0, "diag", 1)
    view7 = doc2d7.ViewsAndLayersManager.Views.ActiveView
    T = O.Tools(kompas, api7, c, d2, view7, print, None)
    sc = T.sc

    exps = []
    # A: свойства BranchX0/Y0 = P, ShelfX/Y = S, разные ShelfDirection
    for sd in (0, 1, 2, 3, 4, -1, -2):
        exps.append(("A sd={} Branch=P Shelf=S".format(sd), dict(sd=sd, mode="props")))
    # B: то же, но сначала Shelf, потом Branch
    for sd in (1, 2, 3):
        exps.append(("B sd={} Shelf=S, потом Branch=P".format(sd), dict(sd=sd, mode="props_rev")))
    # C: Branch=P + длина/угол ножки (без ShelfX/Y)
    for sd in (0, 1, 2):
        exps.append(("C sd={} Branch=P + LeaderLength/Angle".format(sd), dict(sd=sd, mode="len")))
    # D: Branch = S, ножка до P через длину/угол «наоборот»
    for sd in (0, 1):
        exps.append(("D sd={} Branch=S + LeaderLength/Angle к P".format(sd), dict(sd=sd, mode="len_rev")))
    # E: IBranchs X0/Y0 = S, AddBranchByPoint(P) при разных ShelfDirection
    for sd in (0, 1, 2, 3, 4):
        exps.append(("E sd={} IBranchs X0=S + AddBranchByPoint(P)".format(sd), dict(sd=sd, mode="branch")))
    # F: только ShelfX/Y без Branch
    for sd in (1, 2):
        exps.append(("F sd={} только Shelf=S".format(sd), dict(sd=sd, mode="shelf_only")))

    import math
    for i, (name, e) in enumerate(exps, start=1):
        col, row = (i - 1) % COLS, (i - 1) // COLS
        ox, oy = col * CELL_W, 240.0 - row * CELL_H - CELL_H
        P = (ox + 8.0, oy + 10.0)
        S = (ox + 22.0, oy + 30.0)
        d2.ksCircle(P[0], P[1], 1.0, 1)
        d2.ksLineSeg(S[0] - 1.5, S[1], S[0] + 1.5, S[1], 1)
        d2.ksLineSeg(S[0], S[1] - 1.5, S[0], S[1] + 1.5, 1)
        d2.ksText(ox + 1.0, oy + 1.0, 0, 3.5, 0, 0, str(i))
        r = None
        res = ""
        try:
            r = sc.Roughs.Add()
            rp = api7.IRoughParams(r)
            rp.RoughParamText.Str = "Rz 40"
            try:
                rp.ShelfDirection = e["sd"]
            except Exception:
                res += " [ShelfDirection не принял]"
            m = e["mode"]
            if m == "props":
                r.BranchX0, r.BranchY0 = P
                r.ShelfX, r.ShelfY = S
            elif m == "props_rev":
                r.ShelfX, r.ShelfY = S
                r.BranchX0, r.BranchY0 = P
            elif m == "len":
                r.BranchX0, r.BranchY0 = P
                rp.LeaderLength = math.hypot(S[0] - P[0], S[1] - P[1])
                rp.LeaderAngle = math.degrees(math.atan2(S[1] - P[1], S[0] - P[0]))
            elif m == "len_rev":
                r.BranchX0, r.BranchY0 = S
                rp.LeaderLength = math.hypot(S[0] - P[0], S[1] - P[1])
                rp.LeaderAngle = math.degrees(math.atan2(P[1] - S[1], P[0] - S[0])) % 360.0
            elif m == "branch":
                br = api7.IBranchs(r)
                br.X0, br.Y0 = S
                ok = br.AddBranchByPoint(0, P[0], P[1])
                ok2 = None if ok else br.AddBranchByPoint(-1, P[0], P[1])
                res += " AddBranchByPoint(0)={} (-1)={}".format(ok, ok2)
                try:
                    res += " BranchesCount={}".format(br.BranchesCount)
                except Exception:
                    pass
            elif m == "shelf_only":
                r.ShelfX, r.ShelfY = S
            upd = r.Update()
            res += " Update={}".format(upd)
            if m == "branch" and not upd:
                pass
            try:
                x1, y1, x2, y2 = T._view_rect(r)
                res += " габарит x {:.1f}..{:.1f} y {:.1f}..{:.1f} (P={:.0f},{:.0f} S={:.0f},{:.0f})".format(
                    x1, x2, y1, y2, P[0], P[1], S[0], S[1])
            except Exception:
                res += " габарит=?"
            res += " | после: " + props(r, rp)
        except Exception:
            res += " ОШИБКА " + traceback.format_exc().splitlines()[-1]
        print("{:2d}. {}:{}".format(i, name, res))

    try:
        doc.SaveAs(OUT)
        print("\nсохранено:", OUT)
    except Exception:
        print("\nсохрани лист руками")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
