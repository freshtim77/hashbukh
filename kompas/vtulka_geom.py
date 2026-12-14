# -*- coding: utf-8 -*-
"""
Втулка подшипника — геометрия (общая для модели vtulka.py и чертежа vtulka_drawings.py).

ось втулки — Z. на виде спереди (главный вид, смотрим со стороны открытого торца) x — вправо, y — вверх.
вдоль оси: s = 0 — торец с донышком (Ø65), s = 19 — открытый торец. фланец s = 8..11.

контур фланца собран из дуг (как на оригинале):
  - 3 ушка: дуга R8 вокруг отверстия Ø9 и дуга R7 вокруг резьбового M6, сверху — общая касательная;
    отверстия Ø9 на Ø96 под 90°, 210°, 330°; M6 тоже на Ø96, смещено на 9 мм по хорде (у верхнего — вправо);
  - тело фланца между ушками — окружность Ø90 (размер в рамке; на разрезе снизу выступ над Ø78 = 6 мм);
  - слева и справа — вогнутые выемки R38: дно выемки отстоит от расточки Ø72 на 5 мм (размер 5 на
    виде, как в исходном чертеже), т.е. центр R38 на расстоянии 36 + 5 + 38 = 79 от оси
    (левый — на 11 выше горизонтальной оси, правый — на оси). выемка врезается в тело Ø90
    (острые углы на Ø90), наружу R38 идёт до габарита Ø112, там острый угол, дальше дуга Ø112;
  - переходы ушко → тело: R15, 4 места (оба бока верхнего ушка и низ нижних);
  - габарит Ø112-0,5*: Ø96 + 2·R8 = 112 — концы ушков R8 как раз касаются Ø112 изнутри,
    поэтому никакой отдельной проточки (и «лишнего» эскиза) не нужно, контур фланца сразу
    строится по Ø112.
"""

import math

# ---------------- втулка (вдоль оси) ----------------
L = 19.0            # 19-0,14
FL_S0, FL_S1 = 8.0, 11.0   # фланец толщиной 3, от него до открытого торца 11
R_OUT = 39.0        # Ø78 (база Б)
R_BORE = 36.0       # Ø72 П (+0,02 / -0,01)
R_LIP = 32.5        # Ø65 (донышко)
BOTTOM = 2.0        # 19 - 17
CH = 1.0            # фаски 1x45
R_FIL = 1.0         # R1

# ---------------- фланец ----------------
R_BODY = 45.0       # Ø90 (в рамке) — тело фланца между ушками (теоретический контур штамповки)
R_HOLES = 48.0      # Ø96 (размер в рамке)
R_TURN = 56.0       # Ø112-0,5* — габарит фланца (= R_HOLES + EAR_9, концы ушков R8)
D_HOLE = 9.0        # Ø9, 3 отв.
D_M6, D_M6_DRILL = 6.0, 5.0
EAR_9, EAR_M6 = 8.0, 7.0    # R8, R7
FIL = 15.0          # R15
NOTCH_R = 38.0      # R38±5
NOTCH_WALL = 5.0    # размер 5: от расточки Ø72 до дна выемки R38 (по линии центров)
NOTCH_D = R_BORE + NOTCH_WALL + NOTCH_R   # 79 — расстояние от оси до центра R38
NOTCH_L_Y = 11.0    # левый R38: центр на 11 выше горизонтальной оси (размер 11 на виде)
NOTCH_R_Y = 0.0     # правый R38: центр на горизонтальной оси
CHORD = 9.0         # M6 смещено от Ø9 на 9 мм
ANG_9 = (90.0, 210.0, 330.0)


def pol(r, a_deg):
    a = math.radians(a_deg)
    return (r * math.cos(a), r * math.sin(a))


def ang(p, c=(0.0, 0.0)):
    return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def norm(a):
    return math.hypot(a[0], a[1])


# угол между Ø9 и M6: у верхнего ушка M6 правее оси на 9 мм (размер 9 на виде)
D_ANG = math.degrees(math.asin(CHORD / R_HOLES))


def holes():
    """[(центр Ø9, центр M6), ...] для трёх ушков."""
    out = []
    for a in ANG_9:
        out.append((pol(R_HOLES, a), pol(R_HOLES, a - D_ANG)))
    return out


def circ_x(c1, r1, c2, r2):
    """точки пересечения двух окружностей."""
    d = norm(sub(c2, c1))
    if d < 1e-9 or d > r1 + r2 + 1e-9 or d < abs(r1 - r2) - 1e-9:
        raise ValueError("окружности не пересекаются")
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, r1 * r1 - a * a))
    ux, uy = (c2[0] - c1[0]) / d, (c2[1] - c1[1]) / d
    px, py = c1[0] + a * ux, c1[1] + a * uy
    return [(px - h * uy, py + h * ux), (px + h * uy, py - h * ux)]


def sweep(c, p_from, p_to, ccw):
    """угол (0..360) прохода по окружности с центром c от p_from до p_to."""
    a1, a2 = ang(p_from, c), ang(p_to, c)
    d = (a2 - a1) % 360.0 if ccw else (a1 - a2) % 360.0
    return d


def first_hit(c, r, p_from, ccw, others):
    """идём по окружности (c, r) от p_from; первая точка пересечения с окружностью others=(c2, r2)."""
    pts = circ_x(c, r, others[0], others[1])
    return min(pts, key=lambda p: sweep(c, p_from, p, ccw) if sweep(c, p_from, p, ccw) > 1e-6 else 999)


def fillet(c_ear, r_ear, side):
    """вогнутый R15 между телом (0, R_BODY) и окружностью ушка. side=+1 — со стороны большего угла.
    возвращает (центр, точка на ушке, точка на теле)."""
    cands = circ_x((0.0, 0.0), R_BODY + FIL, c_ear, r_ear + FIL)
    a_ear = ang(c_ear)

    def rel(p):
        return ((ang(p) - a_ear + 180.0) % 360.0) - 180.0
    f = max(cands, key=rel) if side > 0 else min(cands, key=rel)
    t_ear = (c_ear[0] + (f[0] - c_ear[0]) * r_ear / (r_ear + FIL), c_ear[1] + (f[1] - c_ear[1]) * r_ear / (r_ear + FIL))
    t_body = (f[0] * R_BODY / (R_BODY + FIL), f[1] * R_BODY / (R_BODY + FIL))
    return f, t_ear, t_body


def outer_tangent(c1, r1, c2, r2):
    """общая внешняя касательная со стороны от оси детали. возвращает (точка на 1, точка на 2)."""
    d = sub(c2, c1)
    ln = norm(d)
    ux, uy = d[0] / ln, d[1] / ln
    a = (r1 - r2) / ln
    b = math.sqrt(1 - a * a)
    best = None
    for s in (1, -1):
        n = (a * ux - s * b * uy, a * uy + s * b * ux)
        mid = ((c1[0] + c2[0]) / 2, (c1[1] + c2[1]) / 2)
        if n[0] * mid[0] + n[1] * mid[1] > 0:
            best = n
    n = best
    return (c1[0] + r1 * n[0], c1[1] + r1 * n[1]), (c2[0] + r2 * n[0], c2[1] + r2 * n[1])


def notch_centers():
    yl = NOTCH_L_Y
    cl = (-math.sqrt(NOTCH_D ** 2 - yl ** 2), yl)
    cr = (math.sqrt(NOTCH_D ** 2 - NOTCH_R_Y ** 2), NOTCH_R_Y)
    return cl, cr


def notch_bottom(c, r=None):
    """точка на линии «ось втулки — центр R38» на расстоянии r от оси (по умолчанию — дно выемки)."""
    d = norm(c)
    r = d - NOTCH_R if r is None else r
    return (c[0] * r / d, c[1] * r / d)


def notch_body(c):
    """верхняя точка пересечения выемки R38 с телом Ø90 (выемка врезается в тело)."""
    return max(circ_x((0.0, 0.0), R_BODY, c, NOTCH_R), key=lambda p: p[1])


def flange_outline():
    """замкнутый контур фланца против часовой стрелки.
    элементы: ("arc", центр, R, начало, конец, ccw) / ("line", начало, конец)."""
    O = (0.0, 0.0)
    (h0, m0), (h1, m1), (h2, m2) = holes()
    cl, cr = notch_centers()
    el = []

    # --- верхнее ушко (Ø9 на 90°, M6 правее) ---
    fa, fa_ear, fa_body = fillet(m0, EAR_M6, -1)        # справа от ушка
    fb, fb_ear, fb_body = fillet(h0, EAR_9, +1)         # слева от ушка
    t_m0, t_h0 = outer_tangent(m0, EAR_M6, h0, EAR_9)
    nr_body = notch_body(cr)                             # правый R38 врезается в тело
    el.append(("arc", O, R_BODY, nr_body, fa_body, True))
    el.append(("arc", fa, FIL, fa_body, fa_ear, False))
    el.append(("arc", m0, EAR_M6, fa_ear, t_m0, True))
    el.append(("line", t_m0, t_h0))
    el.append(("arc", h0, EAR_9, t_h0, fb_ear, True))
    el.append(("arc", fb, FIL, fb_ear, fb_body, False))

    # --- тело до пересечения с левым R38, R38 наружу до габарита Ø112 (острый угол) ---
    nl_body = notch_body(cl)
    el.append(("arc", O, R_BODY, fb_body, nl_body, True))
    nl_out = first_hit(cl, NOTCH_R, nl_body, False, (O, R_TURN))
    el.append(("arc", cl, NOTCH_R, nl_body, nl_out, False))

    # --- Ø112 до конца нижнего левого ушка, R8 вокруг Ø9 (210°), R15 к телу ---
    tip1 = pol(R_TURN, ANG_9[1])
    fc, fc_ear, fc_body = fillet(h1, EAR_9, +1)
    el.append(("arc", O, R_TURN, nl_out, tip1, True))
    el.append(("arc", h1, EAR_9, tip1, fc_ear, True))
    el.append(("arc", fc, FIL, fc_ear, fc_body, False))

    # --- низ: тело до нижнего правого ушка ---
    fd, fd_ear, fd_body = fillet(m2, EAR_M6, -1)
    el.append(("arc", O, R_BODY, fc_body, fd_body, True))
    el.append(("arc", fd, FIL, fd_body, fd_ear, False))

    # --- нижнее правое ушко (Ø9 на 330°): R7, касательная, R8 до Ø112, Ø112 до правого R38 ---
    t_m2, t_h2 = outer_tangent(m2, EAR_M6, h2, EAR_9)
    tip2 = pol(R_TURN, ANG_9[2])
    el.append(("arc", m2, EAR_M6, fd_ear, t_m2, True))
    el.append(("line", t_m2, t_h2))
    el.append(("arc", h2, EAR_9, t_h2, tip2, True))
    nr_out = first_hit(O, R_TURN, tip2, True, (cr, NOTCH_R))
    el.append(("arc", O, R_TURN, tip2, nr_out, True))
    el.append(("arc", cr, NOTCH_R, nr_out, nr_body, False))
    return el


def arc_mid(c, r, p1, p2, ccw):
    a1 = math.radians(ang(p1, c))
    sw = math.radians(sweep(c, p1, p2, ccw))
    am = a1 + (sw / 2 if ccw else -sw / 2)
    return (c[0] + r * math.cos(am), c[1] + r * math.sin(am))


def outline_points(step_deg=3.0):
    """контур ломаной (для превью / проверки)."""
    pts = []
    for e in flange_outline():
        if e[0] == "line":
            pts.append(e[1])
            continue
        _, c, r, p1, p2, ccw = e
        sw = sweep(c, p1, p2, ccw)
        n = max(1, int(sw / step_deg))
        a1 = ang(p1, c)
        for i in range(n):
            a = math.radians(a1 + (sw * i / n if ccw else -sw * i / n))
            pts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a)))
    return pts


def check():
    """самопроверка: контур замкнут, каждый элемент начинается там, где кончился предыдущий."""
    el = flange_outline()
    ends = []
    for e in el:
        if e[0] == "line":
            ends.append((e[1], e[2]))
        else:
            ends.append((e[3], e[4]))
    for i in range(len(ends)):
        a = ends[i][1]
        b = ends[(i + 1) % len(ends)][0]
        if norm(sub(a, b)) > 1e-6:
            raise RuntimeError("контур фланца не замкнулся на элементе {}".format(i))
    return el


if __name__ == "__main__":
    for e in check():
        if e[0] == "line":
            print("line", ["%.2f,%.2f" % p for p in e[1:]])
        else:
            _, c, r, p1, p2, ccw = e
            print("arc R%-4g c=(%.2f,%.2f) %s -> %s sweep %.1f" % (r, c[0], c[1], "%.2f,%.2f" % p1, "%.2f,%.2f" % p2,
                                                                  sweep(c, p1, p2, ccw)))
    print("max r контура: %.2f" % max(norm(p) for p in outline_points(0.5)))
