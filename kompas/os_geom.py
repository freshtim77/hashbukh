# -*- coding: utf-8 -*-
"""
Ось АБВ.15 — общая геометрия (по оригинальному чертежу), её берут os_model.py и os_drawings.py.

главный вид (разрез): x — вдоль оси (0 — левый торец фланца), r — радиус (вверх).
вид А (фланец со стороны левого торца): u — вправо, v — вверх; центр — ось детали.

размеры с оригинала (старые посадки переведены в отклонения):
  80С5(-0,4) -> 80-0,4;  29,7С4(-0,14) -> 29,7-0,14;  Ø26С1(-0,014) -> Ø26-0,014;
  Ø20Н1(+0,012/+0,002) -> Ø20+0,012/+0,002;  Ø20П1(+0,006/-0,003) -> Ø20+0,006/-0,003.
"""

import math

# ---------------- тело вращения ----------------
L = 80.0            # общая длина (от левого торца фланца)
FL = 3.0            # толщина фланца
X_STEP = FL + 29.7  # уступ Ø26 -> Ø20 (цепочка 3 + 29,7)
X_CAV = 28.0        # конец внутренней полости Ø21
X_OPEN = 2.5        # от торца до начала полости Ø21 (горловина Ø18)
X_ZONE = L - 18.0   # граница двух зон Ø20 (18±2 от правого торца)

R_HUB = 13.0        # Ø26
R_SH = 10.0         # Ø20
R_CAV = 10.5        # Ø21
R_OPEN = 9.0        # Ø18
R_IN = 7.5          # Ø15

CH_IN = 1.0         # внутренние фаски 1 x 30° (2 места)
CH_OUT = 1.5        # наружная фаска 1,5 x 30° на правом конце
CH_ANG = 30.0       # угол фасок к оси
CH_STEP = 0.6       # фаска 0,6 x 45° на Ø26 у уступа
R_STEP = 0.6        # R0,6-0,3 — скругление в углу уступа
R_FL = 1.0          # R1-0,5 — переход фланец / Ø26
R_CAVF = 2.0        # R2 — углы полости Ø21

T30 = math.tan(math.radians(CH_ANG))
R_IN_CH = R_IN + CH_IN * T30          # Ø15 на торце после фаски (r 8,077)
R_OPEN_CH = R_OPEN + CH_IN * T30      # Ø18 на торце после фаски (r 9,577)
R_OUT_CH = R_SH - CH_OUT * T30        # Ø20 на торце после фаски (r 9,134)

# ---------------- фланец (вид А) ----------------
HOLE_V = 21.0       # Ø42 — отверстия Ø9 на вертикальной оси (v = ±21)
D_HOLE = 9.0
R_EAR = 9.0         # R9 — ушки вокруг Ø9
R_MID = 16.5        # R16,5 — середина фланца слева
FLAT_U = 14.5       # 14,5-0,4* — лыска справа
FLANK = 18.0        # 18°* — правые грани к вертикали
D_SMALL = 4.5       # Ø4,5, 2 отв. на Ø32
R_SMALL = 16.0
DIST_SMALL = 9.0    # [9] — от центра Ø9 до центра Ø4,5


def small_holes():
    """центры Ø4,5: на окружности Ø32 и в 9 мм от центров Ø9, справа (u > 0)."""
    v = (DIST_SMALL ** 2 - R_SMALL ** 2 - HOLE_V ** 2) / (2 * HOLE_V)
    u = math.sqrt(R_SMALL ** 2 - v ** 2)
    return [(u, -v), (u, v)]          # верхнее, нижнее (v < 0 у второго)


def _arc_mid(c, r, p1, p2, ccw):
    a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
    a2 = math.atan2(p2[1] - c[1], p2[0] - c[0])
    if ccw:
        while a2 <= a1:
            a2 += 2 * math.pi
    else:
        while a2 >= a1:
            a2 -= 2 * math.pi
    am = (a1 + a2) / 2
    return (c[0] + r * math.cos(am), c[1] + r * math.sin(am))


arc_mid = _arc_mid


def flange_outline():
    """замкнутый контур фланца против часовой: ("arc", c, r, p1, p2, ccw) / ("line", p1, p2)."""
    cu, cd = (0.0, HOLE_V), (0.0, -HOLE_V)
    # слева: общие касательные ушек R9 и середины R16,5
    sn = (R_MID - R_EAR) / HOLE_V
    cs = math.sqrt(1 - sn * sn)
    n_up, n_dn = (-cs, sn), (-cs, -sn)
    t_ear_up = (cu[0] + R_EAR * n_up[0], cu[1] + R_EAR * n_up[1])
    t_mid_up = (R_MID * n_up[0], R_MID * n_up[1])
    t_mid_dn = (R_MID * n_dn[0], R_MID * n_dn[1])
    t_ear_dn = (cd[0] + R_EAR * n_dn[0], cd[1] + R_EAR * n_dn[1])
    # справа: грани под 18° к вертикали, касательные к ушкам, и лыска u = 14,5
    a = math.radians(FLANK)
    m_up, m_dn = (math.cos(a), math.sin(a)), (math.cos(a), -math.sin(a))
    f_ear_up = (cu[0] + R_EAR * m_up[0], cu[1] + R_EAR * m_up[1])
    f_ear_dn = (cd[0] + R_EAR * m_dn[0], cd[1] + R_EAR * m_dn[1])
    d = m_up[0] * cu[0] + m_up[1] * cu[1] + R_EAR
    v_flat = (d - m_up[0] * FLAT_U) / m_up[1]
    flat_up, flat_dn = (FLAT_U, v_flat), (FLAT_U, -v_flat)
    return [
        ("line", flat_dn, flat_up),
        ("line", flat_up, f_ear_up),
        ("arc", cu, R_EAR, f_ear_up, t_ear_up, True),
        ("line", t_ear_up, t_mid_up),
        ("arc", (0.0, 0.0), R_MID, t_mid_up, t_mid_dn, True),
        ("line", t_mid_dn, t_ear_dn),
        ("arc", cd, R_EAR, t_ear_dn, f_ear_dn, True),
        ("line", f_ear_dn, flat_dn),
    ]


def flank_line():
    """нижняя правая грань: (точка на лыске, точка касания ушка, нормаль наружу)."""
    el = flange_outline()
    a = math.radians(FLANK)
    return el[7][2], el[7][1], (math.cos(a), -math.sin(a))


# ---------------- профиль тела вращения (верхняя половина, x, r) ----------------
def cav_left():
    """левый R2 полости: центр так, чтобы дуга выходила на Ø18 ровно в x = 2,5."""
    dy = R_CAV - R_CAVF - R_OPEN               # 10,5 - 2 - 9 = -0,5
    cx = X_OPEN + math.sqrt(R_CAVF ** 2 - dy ** 2)
    return (cx, R_CAV - R_CAVF)


def profile(r_left_top=R_HUB + R_FL):
    """замкнутый профиль сечения стенки (верхняя половина) — отрезки и дуги.
    r_left_top — до какого радиуса идёт левый торец (для модели 14, для разреза — до отверстия Ø9)."""
    cl = cav_left()
    p_cl_end = (X_OPEN, R_OPEN)
    p_cl_beg = (cl[0], R_CAV)
    cr = (X_CAV - R_CAVF, R_CAV - R_CAVF)
    el = [
        ("line", (0.0, R_OPEN_CH), (0.0, r_left_top)),
    ]
    if r_left_top > R_HUB + R_FL:
        el.append(("line", (0.0, r_left_top), (FL, r_left_top)))
        el.append(("line", (FL, r_left_top), (FL, R_HUB + R_FL)))
    else:
        el.append(("line", (0.0, r_left_top), (FL, R_HUB + R_FL)))
    el += [
        ("arc", (FL + R_FL, R_HUB + R_FL), R_FL, (FL, R_HUB + R_FL), (FL + R_FL, R_HUB), True),
        ("line", (FL + R_FL, R_HUB), (X_STEP - CH_STEP, R_HUB)),
        ("line", (X_STEP - CH_STEP, R_HUB), (X_STEP, R_HUB - CH_STEP)),
        ("line", (X_STEP, R_HUB - CH_STEP), (X_STEP, R_SH + R_STEP)),
        ("arc", (X_STEP + R_STEP, R_SH + R_STEP), R_STEP, (X_STEP, R_SH + R_STEP), (X_STEP + R_STEP, R_SH), True),
        ("line", (X_STEP + R_STEP, R_SH), (L - CH_OUT, R_SH)),
        ("line", (L - CH_OUT, R_SH), (L, R_OUT_CH)),
        ("line", (L, R_OUT_CH), (L, R_IN_CH)),
        ("line", (L, R_IN_CH), (L - CH_IN, R_IN)),
        ("line", (L - CH_IN, R_IN), (X_CAV, R_IN)),
        ("line", (X_CAV, R_IN), (X_CAV, cr[1])),
        ("arc", cr, R_CAVF, (X_CAV, cr[1]), (cr[0], R_CAV), True),
        ("line", (cr[0], R_CAV), p_cl_beg),
        ("arc", cl, R_CAVF, p_cl_beg, p_cl_end, True),
        ("line", p_cl_end, (CH_IN, R_OPEN)),
        ("line", (CH_IN, R_OPEN), (0.0, R_OPEN_CH)),
    ]
    return el


def ends(e):
    return (e[1], e[2]) if e[0] == "line" else (e[3], e[4])


def check(el):
    for i, e in enumerate(el):
        a = ends(e)[1]
        b = ends(el[(i + 1) % len(el)])[0]
        if math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-6:
            raise ValueError("контур не замкнут после элемента {}: {} -> {}".format(i, a, b))
    return el


def points(el, n_arc=12):
    pts = []
    for e in el:
        if e[0] == "line":
            pts.append(e[1])
        else:
            _, c, r, p1, p2, ccw = e
            a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
            a2 = math.atan2(p2[1] - c[1], p2[0] - c[0])
            if ccw:
                while a2 <= a1:
                    a2 += 2 * math.pi
            else:
                while a2 >= a1:
                    a2 -= 2 * math.pi
            for i in range(n_arc):
                a = a1 + (a2 - a1) * i / n_arc
                pts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a)))
    return pts


def area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def volume():
    """объём, мм³: тело вращения (Паппа–Гульдин) + фланец минус то, что уже в теле вращения."""
    prof = points(check(profile()), 40)
    a = area(prof)
    cy = sum((prof[i][0] * prof[(i + 1) % len(prof)][1] - prof[(i + 1) % len(prof)][0] * prof[i][1])
             * (prof[i][1] + prof[(i + 1) % len(prof)][1]) for i in range(len(prof))) / (6 * a)
    v_rev = 2 * math.pi * cy * abs(a)
    fl = abs(area(points(check(flange_outline()), 60)))
    fl -= 2 * math.pi * (D_HOLE / 2) ** 2 + 2 * math.pi * (D_SMALL / 2) ** 2
    fl -= math.pi * (R_HUB + R_FL) ** 2                       # середину даёт тело вращения
    return v_rev + fl * FL


if __name__ == "__main__":
    check(profile()); check(flange_outline())
    print("Ø4,5:", [tuple(round(c, 3) for c in p) for p in small_holes()])
    for e in flange_outline():
        print(e[0], [tuple(round(c, 3) for c in p) if isinstance(p, tuple) else p for p in e[1:]])
    v = volume()
    print("объём {:.0f} мм³; масса: сталь {:.3f} кг, титан ВТ20 {:.3f} кг".format(v, v * 7.85e-6, v * 4.45e-6))
