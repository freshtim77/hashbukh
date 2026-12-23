# -*- coding: utf-8 -*-
"""
skrin_detali.py — листы «твёрдая копия» на детали кондуктора 04.054.000 (как образец «Планка» 04.070.002):
А4, посередине закрашенный снимок модели, оси X, Y, Z со стрелками, текст «Твёрдая копия ...», штамп.
такой же лист на всю сборку делает skrin_sborki.py.

создаёт рядом с собой, другие файлы не трогает:
  "04.054.001 Корпус - твёрдая копия со снимком.cdw"
  "04.054.002 Винт - твёрдая копия со снимком.cdw"
  "04.054.003 Зажим - твёрдая копия со снимком.cdw"
  "04.054.004 Пластина - твёрдая копия со снимком.cdw"
нужны только модели "04.054.00N Имя.m3d" в этой же папке (их делают korpus.py, vint.py, zazhim.py, plastina.py).

запуск:
  python skrin_detali.py            — все четыре листа
  python skrin_detali.py plastina   — только один (ещё можно korpus, vint, zazhim)

откуда картинка: в чертеже КОМПАСа вид полутоновым не бывает, поэтому делается как руками —
модель открывается, плоскости прячутся, ставится изометрия, и этот вид идёт на лист рисунком.
масштаб и место рисунка скрипт считает по сетке самой модели (экспорт в STL). если снимок из окна
КОМПАСа не подошёл (не та ориентация, в кадре лишнее) — картинка рисуется по этой же сетке.
"""
import math
import os
import shutil
import struct
import sys
import tempfile
import time
import traceback
import zlib

# ================= детали =================
# iso — ракурс: какие оси модели смотрят влево-вниз, вправо-вниз (обе к зрителю) и вверх, минус — наоборот
# box — габарит детали в модели, мм; origin — точка модели, из которой выходят оси (середина детали)
PARTS = {
    "korpus": dict(name="Корпус", marking="04.054.001", source="korpus.py", iso=("-x", "+z", "+y"),
                   box=((0.0, 0.0, -35.0), (50.0, 50.0, 35.0)), origin=(25.0, 25.0, 0.0)),
    "vint": dict(name="Винт", marking="04.054.002", source="vint.py", iso=("-x", "-y", "+z"),
                 box=((0.0, -13.0, -13.0), (80.0, 13.0, 13.0)), origin=(40.0, 0.0, 0.0)),
    "zazhim": dict(name="Зажим", marking="04.054.003", source="zazhim.py", iso=("+x", "-z", "+y"),
                   box=((0.0, -10.0, -10.0), (43.0, 26.0, 10.0)), origin=(21.5, 0.0, 0.0)),
    "plastina": dict(name="Пластина", marking="04.054.004", source="plastina.py", iso=("-x", "+z", "+y"),
                     box=((0.0, -8.0, -22.0), (50.0, 10.0, 22.0)), origin=(25.0, 5.0, 0.0)),
}
MATERIAL = "Сталь 10 ГОСТ 1050-2013"
SCALE_TXT = "1:1"
MD = " МД"                      # код после обозначения в штампе, как МСЕ у сборки
SECOND_LINE = "Модель детали"   # вторая строка наименования; убрать — поставь ""
DEVELOPER = "Овчаренко Т.Д."
CHECKER = "Савченко Н.В."
GROUP = "ИДЭУ Гр. 2210"         # графа 9; масса на образце пустая — не заполняется

# ================= лист =================
TEXT_H = 5.0                    # шрифт текста над штампом и букв у осей, мм
TEXT_X, TEXT_Y = 28.0, 75.0     # начало первой строки «Твёрдая копия ...», мм листа
TEXT_STEP = 7.0                 # шаг строк
AXIS_OUT = 28.0                 # на сколько ось вылезает за деталь, мм
AXIS_MIN = 55.0                 # короче этого оси не делаются, мм
ARROW_L, ARROW_W = 5.0, 1.6     # стрелка оси, мм
CENTER = (112.5, 172.0)         # куда ставится середина картинки вместе с осями, мм листа
FIELD = (25.0, 85.0, 200.0, 274.0)      # куда всё это должно влезть: x1, y1, x2, y2, мм листа

SHOT_DPI = 300                  # чёткость снимка окна (КОМПАС снимает модель в масштабе 1:1)
SAME = 0.95                     # насколько силуэт снимка должен совпасть с расчётным. у верного ракурса
                                # 0,96…0,99 (мешает обводка в 1 точку, у тонкого винта сильнее), у чужих до 0,93
SS = 2                          # сглаживание своего рендера
PX_MM = 10.0                    # точек на мм у своего рендера (254 точки на дюйм)
LINE_MM = 0.18                  # толщина рёбер на картинке

# ракурс задаётся тремя осями модели: что смотрит на 210° (влево-вниз, к зрителю), что на 330°
# (вправо-вниз, к зрителю) и что вверх. минус — ось смотрит в обратную сторону.
# ("+x", "+y", "+z") — обычная изометрия КОМПАСа, ("-x", "-y", "+z") — та же, но деталь повёрнута на 180°
SCHEME = {("+x", "+y", "+z"): 1, ("+z", "+x", "+y"): 2, ("+y", "+z", "+x"): 3}      # Z-, Y-, X-аксонометрия
ISOMETRIC = 7                                   # ksVPIsometric — ориентация «Изометрия»
STL, BMP, SHADED = 6, 0, 3                      # format_STL, ksRasterFormatBMP, vm_Shaded
S2, S3, S6 = math.sqrt(2.0), math.sqrt(3.0), math.sqrt(6.0)


HERE = os.path.dirname(os.path.abspath(__file__))
problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def _last():
    return traceback.format_exc().splitlines()[-1]


# ---------------------------------------------------------------------------
#  сетка модели и свой рендер (чистый питон, без доп. библиотек)
# ---------------------------------------------------------------------------
def read_stl(path):
    """треугольники из STL, двоичного или текстового: [((x, y, z), (x, y, z), (x, y, z)), ...]"""
    with open(path, "rb") as f:
        data = f.read()
    n = struct.unpack("<I", data[80:84])[0] if len(data) >= 84 else -1
    if n > 0 and len(data) >= 84 + 50 * n:
        return [(v[3:6], v[6:9], v[9:12]) for v in struct.iter_unpack("<12fH", data[84:84 + 50 * n])]
    pts = []
    for line in data.decode("latin-1").splitlines():
        w = line.split()
        if len(w) == 4 and w[0].lower() == "vertex":
            pts.append((float(w[1]), float(w[2]), float(w[3])))
    return [tuple(pts[i:i + 3]) for i in range(0, len(pts) - 2, 3)]


def bounds(tris):
    xs = [[p[i] for t in tris for p in t] for i in range(3)]
    return tuple(min(v) for v in xs), tuple(max(v) for v in xs)


def fit_mesh(tris, box):
    """экспорт бывает не в мм или сдвинут в плюс — приводим к габариту детали box = (min, max).
    возвращает (треугольники, замечание)."""
    lo, hi = bounds(tris)
    want = max(b - a for a, b in zip(*box))
    k = want / max(b - a for a, b in zip(lo, hi))
    if abs(k - 1.0) > 0.02:
        tris = [tuple(tuple(v * k for v in p) for p in t) for t in tris]
        lo, hi = bounds(tris)
    d = [a - b for a, b in zip(box[0], lo)]
    if max(abs(v) for v in d) > 0.05:
        tris = [tuple(tuple(v + s for v, s in zip(p, d)) for p in t) for t in tris]
        lo, hi = bounds(tris)
    note = ""
    if max(abs(a - b) for a, b in zip(lo + hi, tuple(box[0]) + tuple(box[1]))) > 0.5:
        note = "габарит модели {} … {}, а по чертежу {} … {}: модель старая, перестрой её".format(
            [round(v, 1) for v in lo], [round(v, 1) for v in hi], list(box[0]), list(box[1]))
    return tris, note


def project(p, iso):
    """точка модели -> (вправо, вверх, к зрителю) в мм изометрии; ноль = начало координат модели."""
    a, b, c = [(p["xyz".index(v[1])] if v[0] == "+" else -p["xyz".index(v[1])]) for v in iso]
    return (b - a) / S2, (2.0 * c - a - b) / S6, (a + b + c) / S3


class Picture(object):
    """серая картинка: rows — строки сверху вниз, (x0, y0) — левый нижний угол в мм от начала
    координат модели, k — точек на мм, mask — где деталь (1), где фон (0)."""

    def __init__(self, w, h, pix, mask, x0, y0, k):
        self.w, self.h, self.pix, self.mask = w, h, pix, mask
        self.x0, self.y0, self.k = x0, y0, k

    def size(self):
        return self.w / self.k, self.h / self.k

    def line(self, x1, y1, x2, y2, tone=0, width=LINE_MM):
        """тонкая линия поверх картинки, координаты в мм от начала координат модели."""
        n = int(max(abs(x2 - x1), abs(y2 - y1)) * self.k * 2) + 1
        pen = max(1, int(round(width * self.k)))
        for s in range(n + 1):
            x = (x1 + (x2 - x1) * s / n - self.x0) * self.k - pen / 2.0
            y = self.h - (y1 + (y2 - y1) * s / n - self.y0) * self.k - pen / 2.0
            for yy in range(int(round(y)), int(round(y)) + pen):
                for xx in range(int(round(x)), int(round(x)) + pen):
                    if 0 <= xx < self.w and 0 <= yy < self.h:
                        self.pix[yy * self.w + xx] = tone

    def save_png(self, path):
        raw = bytearray()
        for y in range(self.h):
            raw.append(0)
            row = self.pix[y * self.w:(y + 1) * self.w]
            rgb = bytearray(3 * self.w)
            rgb[0::3] = rgb[1::3] = rgb[2::3] = row
            raw += rgb
        ppm = int(round(self.k * 1000))

        def chunk(tag, body):
            return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xffffffff)
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)) +
                    chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)) +
                    chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def _normal(t):
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t
    ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
    n = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
    d = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
    return (n[0] / d, n[1] / d, n[2] / d) if d > 1e-12 else None


def _shade(n):
    """яркость грани (нормаль уже в осях листа): тёмно-серая сталь, свет слева-сверху от зрителя."""
    d = -0.35 * n[0] + 0.62 * n[1] + 0.70 * n[2]
    return 62.0 + 98.0 * max(0.0, d)


def render(tris, iso):
    """затенённая изометрия с рёбрами по сетке модели."""
    k = PX_MM * SS
    P = [tuple(project(p, iso) for p in t) for t in tris]
    x0 = min(p[0] for t in P for p in t) - 0.5
    y0 = min(p[1] for t in P for p in t) - 0.5
    w = int(math.ceil((max(p[0] for t in P for p in t) + 0.5 - x0) * PX_MM)) * SS
    h = int(math.ceil((max(p[1] for t in P for p in t) + 0.5 - y0) * PX_MM)) * SS

    faces, near, edges = [], {}, {}
    for t in P:
        n = _normal(t)
        if n is None:
            continue
        keys = [(round(p[0], 3), round(p[1], 3), round(p[2], 3)) for p in t]
        i = len(faces)
        faces.append((t, n, keys))
        for a in range(3):
            near.setdefault(keys[a], []).append(n)
            e = (keys[a], keys[(a + 1) % 3])
            edges.setdefault(e if e[0] < e[1] else (e[1], e[0]), []).append(i)

    # заливка граней с z-буфером; яркость сглаживается по соседним граням (цилиндры без полосок)
    zb, pix = [-1e9] * (w * h), bytearray(b"\xff") * (w * h)
    soft = {}
    for t, n, keys in faces:
        if n[2] <= 1e-6:
            continue
        V = []
        for p, q in zip(t, keys):
            s = soft.get((q, n))
            if s is None:
                m = [v for v in near[q] if v[0] * n[0] + v[1] * n[1] + v[2] * n[2] > 0.85]
                s = soft[(q, n)] = sum(_shade(v) for v in set(m)) / len(set(m))
            V.append(((p[0] - x0) * k, h - (p[1] - y0) * k, p[2], s))
        (ax, ay, az, as_), (bx, by, bz, bs), (cx, cy, cz, cs) = V
        det = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        if abs(det) < 1e-9:
            continue
        zx = ((bz - az) * (cy - ay) - (cz - az) * (by - ay)) / det
        zy = ((cz - az) * (bx - ax) - (bz - az) * (cx - ax)) / det
        sx = ((bs - as_) * (cy - ay) - (cs - as_) * (by - ay)) / det
        sy = ((cs - as_) * (bx - ax) - (bs - as_) * (cx - ax)) / det
        smin, smax = min(as_, bs, cs), max(as_, bs, cs)
        E = ((ax, ay, bx, by), (bx, by, cx, cy), (cx, cy, ax, ay))
        for y in range(max(0, int(math.ceil(min(ay, by, cy) - 0.5))), min(h, int(max(ay, by, cy) + 0.5) + 1)):
            yc = y + 0.5
            xs = [x1 + (yc - y1) * (x2 - x1) / (y2 - y1) for x1, y1, x2, y2 in E if (y1 <= yc) != (y2 <= yc)]
            if len(xs) < 2:
                continue
            xa, xb = max(0, int(math.ceil(min(xs) - 0.5))), min(w, int(math.floor(max(xs) - 0.5)) + 1)
            z = az + (xa + 0.5 - ax) * zx + (yc - ay) * zy
            s = as_ + (xa + 0.5 - ax) * sx + (yc - ay) * sy
            i = y * w + xa
            for i in range(i, i + xb - xa):
                if z > zb[i]:
                    zb[i] = z
                    pix[i] = int(smin if s < smin else smax if s > smax else s)
                z += zx
                s += sx
    mask = bytearray(1 if z > -1e8 else 0 for z in zb)

    # рёбра: излом больше 25°, край сетки, очерк
    pen = max(1, int(round(LINE_MM * k)))
    for (p, q), who in edges.items():
        n1, n2 = faces[who[0]][1], faces[who[-1]][1]
        if len(who) == 2:
            bend = n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2] < 0.906
            if not bend and (n1[2] > 1e-6) == (n2[2] > 1e-6):
                continue
        if n1[2] <= 1e-6 and n2[2] <= 1e-6:
            continue
        m = int(max(abs(p[0] - q[0]), abs(p[1] - q[1])) * k * 1.5) + 1
        for s in range(m + 1):
            f = s / float(m)
            x, y = (p[0] + (q[0] - p[0]) * f - x0) * k, h - (p[1] + (q[1] - p[1]) * f - y0) * k
            z = p[2] + (q[2] - p[2]) * f + 0.12
            xi, yi = int(x), int(y)
            if not (0 <= xi < w and 0 <= yi < h):
                continue
            i = yi * w + xi
            if z < zb[i] and z < zb[max(0, i - 1)] and z < zb[min(w * h - 1, i + 1)]:
                continue
            xi, yi = int(round(x - pen / 2.0)), int(round(y - pen / 2.0))
            for yy in range(max(0, yi), min(h, yi + pen)):
                a = yy * w + max(0, xi)
                b = yy * w + min(w, xi + pen)
                pix[a:b] = b"\x14" * (b - a)

    # уменьшаем в SS раз — края гладкие
    W, H = w // SS, h // SS
    out, om = bytearray(W * H), bytearray(W * H)
    for y in range(H):
        rows = [pix[(y * SS + r) * w:(y * SS + r + 1) * w] for r in range(SS)]
        cols = [r[c::SS] for r in rows for c in range(SS)]
        out[y * W:(y + 1) * W] = bytes(sum(v) // len(v) for v in zip(*cols))
        om[y * W:(y + 1) * W] = mask[(y * SS + SS // 2) * w + SS // 2:(y * SS + SS // 2 + 1) * w:SS][:W]
    return Picture(W, H, out, om, x0, y0, PX_MM)


# ---------------------------------------------------------------------------
#  снимок из окна КОМПАСа: плоскости спрятаны, изометрия, полутоновое с каркасом
# ---------------------------------------------------------------------------
def read_bmp(path):
    """BMP 24/32 бита -> (ширина, высота, строки сверху вниз по 3 байтовых канала)."""
    with open(path, "rb") as f:
        d = f.read()
    if d[:2] != b"BM":
        raise RuntimeError("это не BMP")
    start, = struct.unpack("<I", d[10:14])
    w, h, _, bpp, pack = struct.unpack("<iiHHI", d[18:34])
    if bpp not in (24, 32) or pack not in (0, 3):
        raise RuntimeError("BMP не 24/32 бита")
    n, step = bpp // 8, (w * bpp + 31) // 32 * 4
    rows = []
    for y in range(abs(h)):
        a = start + (y if h < 0 else abs(h) - 1 - y) * step
        r = d[a:a + w * n]
        rows.append((r[0::n], r[1::n], r[2::n]))
    return w, abs(h), rows


def _islands(rows, w):
    """самое большое пятно, не похожее на фон: {строка: [(x1, x2), ...]}. фон — цвет левого края
    строки (у КОМПАСа он ровный или градиентом сверху вниз)."""
    tables, up, spans, prev = {}, [], [], []

    def table(v):
        if v not in tables:
            tables[v] = bytes(1 if abs(q - v) > 6 else 0 for q in range(256))
        return tables[v]

    def root(a):
        while up[a] != a:
            up[a] = up[up[a]]
            a = up[a]
        return a
    for y, ch in enumerate(rows):
        m = 0
        for c in ch:
            m |= int.from_bytes(c.translate(table(c[2])), "big")
        line = m.to_bytes(w, "big")
        cur, x = [], line.find(1)
        while x >= 0:
            e = line.find(0, x)
            e = w if e < 0 else e
            i = len(up)
            up.append(i)
            for a, b, j in prev:
                if a < e and b > x:
                    up[root(j)] = root(i)
            cur.append((x, e, i))
            spans.append((y, x, e, i))
            x = line.find(1, e)
        prev = cur
    area = {}
    for y, x, e, i in spans:
        area[root(i)] = area.get(root(i), 0) + e - x
    if not area:
        raise RuntimeError("на снимке пусто")
    best, out = max(area, key=area.get), {}
    for y, x, e, i in spans:
        if root(i) == best:
            out.setdefault(y, []).append((x, e))
    return out


def cut_part(path, want):
    """вырезает деталь из снимка окна и сверяет её с тем, что должно быть (want — свой рендер):
    другая ориентация, плоскости или значки в кадре сразу видны по силуэту."""
    w, h, rows = read_bmp(path)
    isl = _islands(rows, w)
    x1, x2 = min(s[0][0] for s in isl.values()), max(s[-1][1] for s in isl.values())
    y1, y2 = min(isl), max(isl) + 1
    ww, hh = _mask_size(want)
    kx, ky = (x2 - x1 - 1) / ww, (y2 - y1 - 1) / hh
    if abs(kx / ky - 1.0) > 0.012:
        raise RuntimeError("силуэт на снимке другой ({:.0f}×{:.0f} точек)".format(x2 - x1, y2 - y1))
    if kx < 2.5:
        raise RuntimeError("деталь на снимке слишком мелкая")
    k, W, H = (kx + ky) / 2.0, x2 - x1, y2 - y1
    mask = bytearray(W * H)
    for y, s in isl.items():
        for a, b in s:
            mask[(y - y1) * W + a - x1:(y - y1) * W + b - x1] = b"\x01" * (b - a)
    # центр силуэта на снимке = центр силуэта рендера
    cx, cy = want.center
    x0, y0 = cx - W / k / 2.0, cy - H / k / 2.0
    both = any_ = 0
    for y in range(0, H, 3):
        v = int((want.y0 + want.h / want.k - (y0 + (H - y - 0.5) / k)) * want.k)
        for x in range(0, W, 3):
            u = int((x0 + (x + 0.5) / k - want.x0) * want.k)
            a = mask[y * W + x]
            b = want.mask[v * want.w + u] if 0 <= u < want.w and 0 <= v < want.h else 0
            both += a & b
            any_ += a | b
    if both < SAME * any_:
        raise RuntimeError("силуэт на снимке совпал только на {:.0f}%".format(100.0 * both / max(1, any_)))
    pix = bytearray(b"\xff") * (W * H)
    for y, s in isl.items():
        r, g, b = rows[y][2], rows[y][1], rows[y][0]
        for a, e in s:
            pix[(y - y1) * W + a - x1:(y - y1) * W + e - x1] = bytes(
                (77 * i + 150 * j + 29 * q) >> 8 for i, j, q in zip(r[a:e], g[a:e], b[a:e]))
    return Picture(W, H, pix, mask, x0, y0, k)


def _mask_size(pic):
    """точный размер силуэта рендера в мм (и его центр — в pic.center)."""
    lines = [y for y in range(pic.h) if pic.mask.find(1, y * pic.w, (y + 1) * pic.w) >= 0]
    xs1 = min(pic.mask.find(1, y * pic.w, (y + 1) * pic.w) - y * pic.w for y in lines)
    xs2 = max(pic.mask.rfind(1, y * pic.w, (y + 1) * pic.w) - y * pic.w for y in lines) + 1
    pic.center = (pic.x0 + (xs1 + xs2) / 2.0 / pic.k, pic.y0 + (pic.h - (lines[0] + lines[-1] + 1) / 2.0) / pic.k)
    return (xs2 - xs1) / pic.k, (lines[-1] + 1 - lines[0]) / pic.k


VIEW_FLAGS = (("hideAllPlanes", True), ("hideAllAxis", True), ("hideAllSketches", True), ("hideAllPlaces", True),
              ("hideAllThreads", True), ("hideAllDesignations", True), ("hideAllDimensions", True), ("perspective", False),
              ("drawMode", SHADED), ("shadedWireframe", True))


def screen_axes(iso):
    """куда в координатах модели смотрят «вправо», «вверх» и «к зрителю» выбранного ракурса."""
    e = [project([1.0 if i == j else 0.0 for j in range(3)], iso) for i in range(3)]
    return [[e[i][r] for i in range(3)] for r in range(3)]


def _by_scheme(views, iso):
    """обычная изометрия: какая ось вверх, решает схема ориентаций документа."""
    views.viewProjectionScheme = SCHEME[iso]
    views.Refresh()
    for i in range(views.GetCount()):
        vp = views.GetByIndex(i)
        if vp.GetViewProjectonType() == ISOMETRIC:
            return vp.SetCurrent()
    return False


def _by_axes(views, m):
    """свой ракурс через систему координат вида (ось X — вправо, Y — вверх)."""
    vp = views.NewViewProjection()
    pl = vp.GetPlacement()
    pl.SetOrigin(0.0, 0.0, 0.0)
    pl.SetAxes(*(m[0] + m[1]))
    return vp.SetPlacement(pl) and vp.SetCurrent()


def _by_matrix(views, m):
    """то же через матрицу 4×4."""
    import pythoncom
    from win32com.client import VARIANT
    vp = views.NewViewProjection()
    flat = [v for row in m for v in row + [0.0]] + [0.0, 0.0, 0.0, 1.0]
    return vp.SetMatrix3D(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, flat)) and vp.SetCurrent()


def snapshot(d3, iso, want, folder):
    """то же, что руками: спрятать плоскости, повернуть модель, показать всё, снять картинку.
    каждый снимок сверяется с расчётным силуэтом: не сошёлся — ракурс ставится другим способом."""
    for name, val in VIEW_FLAGS:
        try:
            setattr(d3, name, val)
        except Exception:
            pass

    def shoot():
        shots.append(1)
        path = os.path.join(folder, "okno_{}.bmp".format(len(shots)))
        rp = d3.RasterFormatParam()
        rp.Init()
        rp.format, rp.colorBPP, rp.greyScale = BMP, 24, False
        rp.extResolution, rp.extScale = SHOT_DPI, 1.0
        if not d3.SaveAsToRasterFormat(path, rp) or not os.path.exists(path):
            raise RuntimeError("КОМПАС не сохранил снимок")
        return cut_part(path, want)

    views, errs, shots = d3.GetViewProjectionCollection(), [], []
    m = screen_axes(iso)
    back = [list(r) for r in zip(*m)]                       # если КОМПАС понимает оси наоборот
    ways = [lambda: _by_scheme(views, iso)] if iso in SCHEME else []
    ways += [lambda: _by_axes(views, m), lambda: _by_axes(views, back),
             lambda: _by_matrix(views, m), lambda: _by_matrix(views, back)]
    for way in ways:
        try:
            if not way():
                raise RuntimeError("ракурс не поставился")
            d3.ZoomPrevNextOrAll(2)
        except Exception:
            errs.append(_last().split(": ", 1)[-1])
            continue
        for pause in (0.7, 1.5):                            # поворот вида в КОМПАСе плавный — ждём
            time.sleep(pause)
            try:
                return shoot()
            except Exception:
                err = _last().split(": ", 1)[-1]
        errs.append(err)
    raise RuntimeError("; ".join(errs))


def export_stl(d3, path):
    """сетка модели. сначала настройки КОМПАСа как есть, потом явный шаг 1 мм."""
    for own in (False, True):
        try:
            ap = d3.AdditionFormatParam()
            if own:
                ap.Init()
                ap.stepType, ap.length = 4, 1.0             # ksMetricStep — шаг по длине
            ap.format, ap.formatBinary, ap.lengthUnits = STL, True, 1       # 1 = мм
            if d3.SaveAsToAdditionFormat(path, ap) and os.path.exists(path):
                tris = read_stl(path)
                if tris:
                    return tris
        except Exception:
            if own:
                raise
    raise RuntimeError("КОМПАС не отдал сетку модели (STL)")


def take_picture(kompas, app, model, iso, box, folder):
    """картинка детали. если модель уже была открыта, она остаётся открытой, а спрятанное
    (плоскости, эскизы) возвращается как было."""
    was = None
    for i in range(app.Documents.Count):
        doc = app.Documents.Item(i)
        if os.path.normcase(str(doc.PathName)) == os.path.normcase(model):
            was = doc
    old, scheme = {}, None
    if was is not None:
        was.Active = True
        d3 = kompas.ActiveDocument3D()
        for name, _ in VIEW_FLAGS:
            try:
                old[name] = getattr(d3, name)
            except Exception:
                pass
        try:
            scheme = d3.GetViewProjectionCollection().viewProjectionScheme
        except Exception:
            pass
    else:
        d3 = kompas.Document3D()
        if not d3.Open(model, False):
            raise RuntimeError("модель не открылась: " + model)
    try:
        tris, note = fit_mesh(export_stl(d3, os.path.join(folder, "setka.stl")), box)
        if note:
            warn(note)
        own = render(tris, iso)
        try:
            pic = snapshot(d3, iso, own, folder)
            print("  картинка: снимок из окна КОМПАСа, {:.0f} точек на дюйм".format(pic.k * 25.4))
        except Exception:
            print("  снимок окна не подошёл ({}) — картинка нарисована по сетке модели".format(
                _last().split(": ", 1)[-1]))
            pic = own
        pic.solid = own
        return pic
    finally:
        try:
            if was is not None:
                for name, val in old.items():
                    setattr(d3, name, val)
                if scheme is not None:
                    d3.GetViewProjectionCollection().viewProjectionScheme = scheme
            else:
                doc = app.ActiveDocument
                if os.path.normcase(str(doc.PathName)) == os.path.normcase(model):
                    doc.Close(0)                            # kdDoNotSaveChanges: модель не меняем
        except Exception:
            pass


# ---------------------------------------------------------------------------
#  КОМПАС: подключение, новый лист, штамп
# ---------------------------------------------------------------------------
def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    c = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(
            api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, app, api7, c


def const(c, names, default=None):
    for n in names:
        if hasattr(c, n):
            return getattr(c, n)
    return default


def new_drawing(app, api7, c):
    doc = app.Documents.AddWithDefaultSettings(const(c, ["ksDocumentDrawing"], 1), True)
    doc2d7 = api7.IKompasDocument2D(doc)
    try:
        sheet = doc.LayoutSheets.Item(0)
        sheet.Format.Format = const(c, ["ksFormatA4"], 4)
        sheet.Format.FormatMultiplicity = 1
        sheet.Format.VerticalOrientation = True
        sheet.Update()
    except Exception:
        warn("формат листа А4 (проверь, что лист А4 вертикальный)")
    return doc, doc2d7


def fill_stamp(kompas, doc, c, columns, second_line=""):
    """графы штампа; second_line — вторая строка наименования."""
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        for col, txt in columns.items():
            stamp.Text(col).Str = txt
        if second_line:
            t = stamp.Text(1)
            try:
                t.Add().Str = second_line
            except Exception:
                t.Str = columns[1] + " " + second_line
        stamp.Update()
        return
    except Exception:
        pass
    try:
        d2 = kompas.ActiveDocument2D()
        st = d2.GetStamp()
        st.ksOpenStamp()
        for col, txt in columns.items():
            st.ksColumnNumber(col)
            itp = kompas.GetParamStruct(c.ko_TextItemParam)
            itp.Init()
            itp.s = txt
            st.ksTextLine(itp)
        st.ksCloseStamp()
    except Exception:
        warn("штамп (заполни графы руками)")


# ---------------------------------------------------------------------------
#  лист
# ---------------------------------------------------------------------------
def axes_of(pic):
    """[(буква, cos, sin, длина), ...]: ось выходит за силуэт детали на AXIS_OUT.
    оси на листе всегда стоят как на образце: X влево-вниз, Y вправо-вниз, Z вверх (ГОСТ 2.317)."""
    m, res = pic.solid, []
    for letter, ang in zip("XYZ", (210.0, 330.0, 90.0)):
        c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        out, r = 0.0, 0.0
        while r < 200.0:
            x, y = int((r * c - m.x0) * m.k), int(m.h - (r * s - m.y0) * m.k)
            if 0 <= x < m.w and 0 <= y < m.h and m.mask[y * m.w + x]:
                out = r
            r += 0.5
        res.append((letter, c, s, max(AXIS_MIN, out + AXIS_OUT)))
    return res


def label_at(ang_cos, ang_sin, length):
    """где стоит буква оси относительно начала координат (левый низ буквы) — как на образце."""
    ex, ey = length * ang_cos, length * ang_sin
    if ang_sin > 0.9:
        return ex + 4.0, ey - 0.5                           # вертикальная ось — справа от стрелки
    return (ex + 5.0 if ang_cos < 0 else ex - 5.5), ey - 5.0


def place(pic, axes):
    """точка листа для начала координат: всё вместе по середине поля; None — если не влезло."""
    xs, ys = [pic.x0, pic.x0 + pic.w / pic.k], [pic.y0, pic.y0 + pic.h / pic.k]
    for _, c, s, r in axes:
        lx, ly = label_at(c, s, r)
        xs += [r * c, lx, lx + 4.0]
        ys += [r * s, ly, ly + TEXT_H]
    ox, oy = CENTER[0] - (min(xs) + max(xs)) / 2.0, CENTER[1] - (min(ys) + max(ys)) / 2.0
    fits = (ox + min(xs) >= FIELD[0] and ox + max(xs) <= FIELD[2] and
            oy + min(ys) >= FIELD[1] and oy + max(ys) <= FIELD[3])
    return ox, oy, fits


def draw_axes(d2, x0, y0, axes):
    """оси тонкими линиями, стрелки залиты штрихами из острия, буквы — на листе (вид 0)."""
    for letter, c, s, r in axes:
        ex, ey = x0 + r * c, y0 + r * s
        d2.ksLineSeg(x0, y0, ex, ey, 2)
        bx, by = ex - ARROW_L * c, ey - ARROW_L * s
        n = 10
        for i in range(n + 1):
            t = ARROW_W * (i / float(n) - 0.5)
            d2.ksLineSeg(ex, ey, bx - s * t, by + c * t, 2)
        d2.ksLineSeg(bx - s * ARROW_W / 2, by + c * ARROW_W / 2, bx + s * ARROW_W / 2, by - c * ARROW_W / 2, 2)
        lx, ly = label_at(c, s, r)
        d2.ksText(x0 + lx, y0 + ly, 0, TEXT_H, 1, 0, letter)


def _rect(kompas, c, d2, ref):
    rp = kompas.GetParamStruct(c.ko_RectParam)
    if not d2.ksGetObjGabaritRect(ref, rp):
        raise RuntimeError("ksGetObjGabaritRect = 0")
    b, t = rp.GetpBot(), rp.GetpTop()
    if not hasattr(b, "x"):
        from win32com.client import Dispatch
        b, t = Dispatch(b), Dispatch(t)
    return min(b.x, t.x), min(b.y, t.y), max(b.x, t.x), max(b.y, t.y)


def insert_picture(kompas, api7, c, d2, doc2d7, path, x, y, w, h):
    """рисунок внедряется в чертёж (файл потом не нужен), левый нижний угол в (x, y), размер w×h мм.
    ставится, меряется и, если КОМПАС понял размер или точку привязки по-своему, переставляется."""
    def by_api5(px, py, scale):
        rp = kompas.GetParamStruct(c.ko_RasterParam)
        rp.Init()
        rp.fileName, rp.embeded = path, True
        pl = rp.GetPlace()
        pl.xBase, pl.yBase, pl.angle, pl.scale_ = px, py, 0.0, scale
        rp.SetPlace(pl)
        ref = d2.ksInsertRaster(rp)
        if not ref:
            raise RuntimeError("ksInsertRaster = 0")
        return ref

    def by_api7(px, py, scale):
        box = api7.IDrawingContainer(doc2d7.ViewsAndLayersManager.Views.ActiveView)
        r = api7.IRaster(box.Rasters.Add())
        r.FileName, r.InsertionType, r.Scale = path, True, scale
        r.SetPlacement(px, py, 0.0, False)
        if not r.Update():
            raise RuntimeError("IRaster.Update = False")
        return r.Reference

    probe = d2.ksLineSeg(x, y, x + w, y + h, 2)             # эталон: где рисунок должен оказаться
    want = _rect(kompas, c, d2, probe)
    d2.ksDeleteObj(probe)
    err = ""
    for put in (by_api5, by_api7):
        px, py, scale, ref = x, y, 1.0, 0
        try:
            for step in range(4):
                ref = put(px, py, scale)
                got = _rect(kompas, c, d2, ref)
                k = (want[2] - want[0]) / (got[2] - got[0])
                dx, dy = want[0] - got[0], want[1] - got[1]
                if abs(k - 1.0) < 0.004 and max(abs(dx), abs(dy)) < 0.15:
                    if abs((want[3] - want[1]) / (got[3] - got[1]) - 1.0) > 0.03:
                        warn("рисунок детали вытянут — проверь пропорции")
                    return True
                if step == 3:
                    break
                d2.ksDeleteObj(ref)
                ref = 0
                if abs(k - 1.0) >= 0.004:
                    scale *= k                              # сначала размер, место — на следующем шаге
                else:
                    px, py = px + dx, py + dy
            warn("рисунок детали встал со сдвигом {:.1f}; {:.1f} мм, размер ×{:.3f} — поправь мышкой".format(
                -dx, -dy, 1.0 / k))
            return True
        except Exception:
            err = _last()
            if ref:
                d2.ksDeleteObj(ref)
    raise RuntimeError(err)


def line_view(kompas, api7, c, doc2d7, model, x, y, scale):
    """запасной вариант: обычный ассоциативный вид изометрии линиями (без полутонов)."""
    name = "#Изометрия XYZ"
    try:
        v = doc2d7.ViewsAndLayersManager.Views.Add(getattr(c, "vt_Arbitrary"))
        av = api7.IAssociationView(v)
        av.SourceFileName = model
        av.ProjectionName = name
        try:
            av.HiddenLinesVisible = False
            av.TangentEdgesVisible = True
        except Exception:
            pass
        v.X, v.Y, v.Scale, v.Name = x, y, scale, "Изометрия"
        v.Update()
    except Exception:
        try:
            ap = kompas.GetParamStruct(c.ko_AssociationViewParam)
            ap.Init()
            ap.fileName, ap.projectionName = model, name
            ap.hiddenLinesShow, ap.tangentEdgesShow = False, True
            vp = ap.GetViewParam()
            vp.Init()
            vp.x, vp.y, vp.scale_, vp.name = x, y, scale, "Изометрия"
            kompas.ActiveDocument2D().ksCreateSheetArbitraryView(ap, 0)
        except Exception:
            warn("ассоциативный вид изометрии — " + _last())


def make_sheet(kompas, app, api7, c, part):
    """один лист «твёрдая копия»."""
    name, marking, iso = part["name"], part["marking"], part["iso"]
    model = os.path.join(HERE, "{} {}.m3d".format(marking, name))
    path = os.path.join(HERE, "{} {} - твёрдая копия со снимком.cdw".format(marking, name))
    print("{} {}...".format(marking, name))
    if not os.path.exists(model):
        warn("нет модели {} — сначала запусти {}".format(model, part["source"]))
        return
    folder = tempfile.mkdtemp(prefix="_kopiya_", dir=HERE)
    try:
        pic = None
        try:
            pic = take_picture(kompas, app, model, iso, part["box"], folder)
        except Exception:
            warn("затенённая картинка — {}. на листе будет вид линиями; руками: открой модель, спрячь плоскости, "
                 "поверни её как надо, сделай снимок и вставь: Вставка → Рисунок".format(_last()))
        doc, doc2d7 = new_drawing(app, api7, c)
        d2 = kompas.ActiveDocument2D()
        axes, x0, y0 = None, 105.0, 165.0
        if pic is not None:
            u, v, _ = project(part["origin"], iso)                  # дальше всё считается от точки, откуда идут оси
            for q in {id(pic): pic, id(pic.solid): pic.solid}.values():
                q.x0, q.y0 = q.x0 - u, q.y0 - v
            axes = axes_of(pic)
            x0, y0, fits = place(pic, axes)
            if not fits:
                warn("деталь с осями не влезла в поле листа — уменьши AXIS_OUT")
            for _, cs, sn, r in axes:                       # оси и на самой картинке: рисунок их не закроет
                pic.line(0, 0, r * cs, r * sn)
            png = os.path.join(folder, "kopiya.png")
            pic.save_png(png)
            d2.ksOpenView(0)
            try:
                w, h = pic.size()
                insert_picture(kompas, api7, c, d2, doc2d7, png, x0 + pic.x0, y0 + pic.y0, w, h)
            except Exception:
                keep = os.path.splitext(path)[0] + ".png"
                shutil.copy(png, keep)
                warn("рисунок не вставился ({}) — вставь руками: Вставка → Рисунок, файл {}, "
                     "масштаб 1, угол в точку {:.1f}; {:.1f}".format(_last(), keep, x0 + pic.x0, y0 + pic.y0))
        else:
            line_view(kompas, api7, c, doc2d7, model, x0, y0, 1.0)
            axes = [(v, math.cos(math.radians(a)), math.sin(math.radians(a)), 75.0)
                    for v, a in zip("XYZ", (210.0, 330.0, 90.0))]
        try:
            d2.ksOpenView(0)
            draw_axes(d2, x0, y0, axes)
            for i, s in enumerate(("Твёрдая копия {} МД соответствует электронной модели".format(marking),
                                   "изделия {} ЭМД.".format(marking))):
                d2.ksText(TEXT_X, TEXT_Y - i * TEXT_STEP, 0, TEXT_H, 1, 0, s)
        except Exception:
            warn("оси или текст «Твёрдая копия» — " + _last())
        fill_stamp(kompas, doc, c, {1: name, 2: marking + MD, 3: MATERIAL, 6: SCALE_TXT, 9: GROUP,
                                    110: DEVELOPER, 111: CHECKER}, SECOND_LINE)
        try:
            if doc.SaveAs(path) is False:
                raise RuntimeError("SaveAs = False")
            print("  сохранено:", path)
        except Exception:
            warn("сохранение твёрдой копии (закрой старый файл и запусти ещё раз, или сохрани руками)")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main():
    names = [a.lower() for a in sys.argv[1:]] or list(PARTS)
    wrong = [n for n in names if n not in PARTS]
    if wrong:
        print("не знаю деталь «{}», есть: {}".format(wrong[0], ", ".join(PARTS)))
        return 1
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    for n in names:
        try:
            make_sheet(kompas, app, api7, c, PARTS[n])
        except Exception:
            problems.append("лист «{}» не сделан, текст ошибки выше".format(PARTS[n]["name"]))
            print("\nошибка (скинь этот текст в чат):\n")
            traceback.print_exc()
    if problems:
        print("\nготово, но вот что надо доделать руками / скинуть мне:")
        for p in problems:
            print("  -", p)
    else:
        print("\nготово, всё построилось!")
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
