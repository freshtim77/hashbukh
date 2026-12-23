# -*- coding: utf-8 -*-
"""
skrin_sborki.py — листы «твёрдая копия» на сборки, такие же, как на детали (корпус, винт, зажим):
А4, посередине закрашенный снимок сборки из окна КОМПАСа, оси X, Y, Z со стрелками, текст
«Твёрдая копия ...», штамп.

создаёт рядом с собой, другие файлы не трогает:
  61: "04.061.000 МСЕ Кондуктор - твёрдая копия со снимком.cdw"
  54: "04.054.000 МСЕ Кондуктор - твёрдая копия со снимком.cdw"

запуск:
  python skrin_sborki.py          — обе сборки
  python skrin_sborki.py 61       — только одна (или 54)
  python skrin_sborki.py 61 "C:\\папка\\04.061.000 Кондуктор.a3d"   — если сборка лежит в другом месте

откуда картинка: скрипт открывает .a3d, прячет плоскости, резьбу и эскизы, ставит ракурс и снимает окно.
сборку ищет рядом с собой, в «Загрузках» и на рабочем столе, там же в папке konduktor_3D. снимок сверяется
с эталоном в конце файла (сборка, отрисованная по размерам её деталей). если сборки нет или снимок не
подошёл, на лист ставится сам эталон — лист получится в любом случае.
"""
import base64
import glob
import lzma
import math
import os
import shutil
import struct
import sys
import tempfile
import time
import traceback
import zlib

# ================= сборки =================
# origin — точка модели, из которой выходят оси (середина сборки)
# iso — ракурс: какие оси модели смотрят влево-вниз, вправо-вниз (обе к зрителю) и вверх, минус — наоборот
# axes — длина осей X, Y, Z на листе, мм: на 28 мм дальше сборки, но не короче 55
ASSEMBLIES = {
    "61": dict(marking="04.061.000", name="Кондуктор", iso=("+y", "-x", "+z"), origin=(48.5, 25.0, 26.5),
               axes=(70.0, 88.0, 55.0),
               developer="Дуцев А.В.", checker="Иващенко В.И.", group="ИДЭУ гр.2210"),
    "54": dict(marking="04.054.000", name="Кондуктор", iso=("-x", "+z", "+y"), origin=(10.0, 30.0, 0.0),
               axes=(70.5, 81.0, 70.5),
               developer="Овчаренко Т.Д.", checker="Савченко Н.В.", group="ИДЭУ Гр. 2210"),
}
SECOND_LINE = "Модель сборочной единицы"    # вторая строка наименования, как в спецификации; убрать — поставь ""
SCALE_TXT = "1:1"               # масса и материал в штампе пустые

# ================= лист =================
TEXT_H = 5.0                    # шрифт текста над штампом и букв у осей, мм
TEXT_X, TEXT_Y = 28.0, 75.0     # начало первой строки «Твёрдая копия ...», мм листа
TEXT_STEP = 7.0                 # шаг строк
ARROW_L, ARROW_W = 5.0, 1.6     # стрелка оси, мм
CENTER = (112.5, 172.0)         # куда ставится середина картинки вместе с осями, мм листа

SHOT_DPI = 300                  # чёткость снимка окна (КОМПАС снимает модель в масштабе 1:1)
SAME = 0.95                     # насколько силуэт снимка должен совпасть с эталоном
LINE_MM = 0.18                  # толщина осей на картинке
BMP, SHADED = 0, 3              # ksRasterFormatBMP, vm_Shaded
S2, S3, S6 = math.sqrt(2.0), math.sqrt(3.0), math.sqrt(6.0)

HERE = os.path.dirname(os.path.abspath(__file__))
problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def _last():
    return traceback.format_exc().splitlines()[-1]


# ---------------------------------------------------------------------------
#  картинка
# ---------------------------------------------------------------------------
def project(p, iso):
    """точка модели -> (вправо, вверх, к зрителю) в мм изометрии; ноль = начало координат модели."""
    a, b, c = [(p["xyz".index(v[1])] if v[0] == "+" else -p["xyz".index(v[1])]) for v in iso]
    return (b - a) / S2, (2.0 * c - a - b) / S6, (a + b + c) / S3


def screen_axes(iso):
    """куда в координатах модели смотрят «вправо», «вверх» и «к зрителю» выбранного ракурса."""
    e = [project([1.0 if i == j else 0.0 for j in range(3)], iso) for i in range(3)]
    return [[e[i][r] for i in range(3)] for r in range(3)]


class Picture(object):
    """серая картинка: rows — строки сверху вниз, (x0, y0) — левый нижний угол в мм от точки,
    откуда идут оси, k — точек на мм, mask — где сборка (1), где фон (0)."""

    def __init__(self, w, h, pix, mask, x0, y0, k):
        self.w, self.h, self.pix, self.mask = w, h, pix, mask
        self.x0, self.y0, self.k = x0, y0, k

    def size(self):
        return self.w / self.k, self.h / self.k

    def line(self, x1, y1, x2, y2, tone=0, width=LINE_MM):
        """тонкая линия поверх картинки, координаты в мм от начала осей."""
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


def etalon(key):
    """эталон из конца файла: сборка, отрисованная по размерам деталей. фон в нём — 255."""
    w, h, x0, y0, k, data = PICTURES[key]
    pix = bytearray(lzma.decompress(base64.b85decode("".join(data.split()))))
    return Picture(w, h, pix, pix.translate(bytes(255 * [1] + [0])), x0, y0, k)


# ---------------------------------------------------------------------------
#  снимок из окна КОМПАСа: плоскости спрятаны, свой ракурс, полутоновое с каркасом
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
    """вырезает сборку из снимка окна и сверяет её с тем, что должно быть (want — эталон):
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
        raise RuntimeError("сборка на снимке слишком мелкая")
    k, W, H = (kx + ky) / 2.0, x2 - x1, y2 - y1
    mask = bytearray(W * H)
    for y, s in isl.items():
        for a, b in s:
            mask[(y - y1) * W + a - x1:(y - y1) * W + b - x1] = b"\x01" * (b - a)
    # центр силуэта на снимке = центр силуэта эталона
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
    """точный размер силуэта эталона в мм (и его центр — в pic.center)."""
    lines = [y for y in range(pic.h) if pic.mask.find(1, y * pic.w, (y + 1) * pic.w) >= 0]
    xs1 = min(pic.mask.find(1, y * pic.w, (y + 1) * pic.w) - y * pic.w for y in lines)
    xs2 = max(pic.mask.rfind(1, y * pic.w, (y + 1) * pic.w) - y * pic.w for y in lines) + 1
    pic.center = (pic.x0 + (xs1 + xs2) / 2.0 / pic.k, pic.y0 + (pic.h - (lines[0] + lines[-1] + 1) / 2.0) / pic.k)
    return (xs2 - xs1) / pic.k, (lines[-1] + 1 - lines[0]) / pic.k


VIEW_FLAGS = (("hideAllPlanes", True), ("hideAllAxis", True), ("hideAllSketches", True), ("hideAllPlaces", True),
              ("hideAllThreads", True), ("hideAllDesignations", True), ("hideAllDimensions", True),
              ("perspective", False), ("drawMode", SHADED), ("shadedWireframe", True))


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
    каждый снимок сверяется с эталоном: не сошёлся — ракурс ставится другим способом."""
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
    ways = [lambda: _by_axes(views, m), lambda: _by_axes(views, back),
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


def take_picture(kompas, app, model, iso, want, folder):
    """снимок сборки. если она уже была открыта, то остаётся открытой, а спрятанное (плоскости, эскизы)
    возвращается как было. сама сборка не меняется и не сохраняется."""
    def opened():
        for i in range(app.Documents.Count):
            doc = app.Documents.Item(i)
            if os.path.normcase(str(doc.PathName)) == os.path.normcase(model):
                return doc
        return None

    was, old = opened(), {}
    if was is not None:
        was.Active = True
        d3 = kompas.ActiveDocument3D()
        for name, _ in VIEW_FLAGS:
            try:
                old[name] = getattr(d3, name)
            except Exception:
                pass
    else:
        d3 = kompas.Document3D()
        if not d3.Open(model, False):
            raise RuntimeError("сборка не открылась")
    try:
        return snapshot(d3, iso, want, folder)
    finally:
        try:
            for name, val in old.items():
                setattr(d3, name, val)
            doc = opened()
            if was is None and doc is not None:
                doc.Close(0)                                # kdDoNotSaveChanges: сборку не меняем
        except Exception:
            pass


def find_model(marking, path=""):
    """путь к .a3d: из командной строки, рядом со скриптом, в «Загрузках» или на рабочем столе. None — нет."""
    if path:
        path = os.path.abspath(path.strip().strip('"'))
        if os.path.isfile(path):
            return path
        print("  нет такого файла:", path)
    home = os.path.expanduser("~")
    for root in (HERE, os.path.join(home, "Downloads"), os.path.join(home, "Desktop"),
                 os.path.join(home, "OneDrive", "Desktop")):
        for folder in (os.path.join(root, "konduktor_3D"), root):       # в konduktor_3D рядом лежат и детали
            for p in sorted(glob.glob(os.path.join(glob.escape(folder), marking + "*.a3d"))):
                return p
    return None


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


def fill_stamp(doc, columns, second_line=None):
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
    except Exception:
        warn("штамп ({}) — заполни графы руками".format(_last()))


# ---------------------------------------------------------------------------
#  лист
# ---------------------------------------------------------------------------
def label_at(ang_cos, ang_sin, length):
    """где стоит буква оси относительно начала координат (левый низ буквы) — как на образце."""
    ex, ey = length * ang_cos, length * ang_sin
    if ang_sin > 0.9:
        return ex + 4.0, ey - 0.5                           # вертикальная ось — справа от стрелки
    return (ex + 5.0 if ang_cos < 0 else ex - 5.5), ey - 5.0


def place(pic, axes):
    """точка листа, откуда идут оси: картинка вместе с осями — по середине поля."""
    xs, ys = [pic.x0, pic.x0 + pic.w / pic.k], [pic.y0, pic.y0 + pic.h / pic.k]
    for _, c, s, r in axes:
        lx, ly = label_at(c, s, r)
        xs += [r * c, lx, lx + 4.0]
        ys += [r * s, ly, ly + TEXT_H]
    return CENTER[0] - (min(xs) + max(xs)) / 2.0, CENTER[1] - (min(ys) + max(ys)) / 2.0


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
                        warn("рисунок сборки вытянут — проверь пропорции")
                    return True
                if step == 3:
                    break
                d2.ksDeleteObj(ref)
                ref = 0
                if abs(k - 1.0) >= 0.004:
                    scale *= k                              # сначала размер, место — на следующем шаге
                else:
                    px, py = px + dx, py + dy
            warn("рисунок сборки встал со сдвигом {:.1f}; {:.1f} мм, размер ×{:.3f} — поправь мышкой".format(
                -dx, -dy, 1.0 / k))
            return True
        except Exception:
            err = _last()
            if ref:
                d2.ksDeleteObj(ref)
    raise RuntimeError(err)


def make_sheet(kompas, app, api7, c, key, given=""):
    """один лист «твёрдая копия» со снимком."""
    asm = ASSEMBLIES[key]
    marking = asm["marking"]
    path = os.path.join(HERE, "{} МСЕ {} - твёрдая копия со снимком.cdw".format(marking, asm["name"]))
    print("{} {}...".format(marking, asm["name"]))
    folder = tempfile.mkdtemp(prefix="_skrin_", dir=HERE)
    try:
        want = pic = etalon(key)
        model = find_model(marking, given)
        if model:
            print("  сборка:", model)
            try:
                pic = take_picture(kompas, app, model, asm["iso"], want, folder)
                print("  картинка: снимок из окна КОМПАСа, {:.0f} точек на дюйм".format(pic.k * 25.4))
            except Exception:
                print("  снимок окна не подошёл ({}) — на листе готовая картинка из скрипта".format(
                    _last().split(": ", 1)[-1]))
        else:
            print("  файла сборки рядом нет — на листе готовая картинка из скрипта")
        axes = [(n, math.cos(math.radians(a)), math.sin(math.radians(a)), r)
                for n, a, r in zip("XYZ", (210.0, 330.0, 90.0), asm["axes"])]
        x0, y0 = place(want, axes)
        for _, cs, sn, r in axes:                           # оси и на самой картинке: рисунок их не закроет
            pic.line(0, 0, r * cs, r * sn)
        png = os.path.join(folder, "skrin.png")
        pic.save_png(png)
        doc, doc2d7 = new_drawing(app, api7, c)
        d2 = kompas.ActiveDocument2D()
        d2.ksOpenView(0)
        try:
            w, h = pic.size()
            insert_picture(kompas, api7, c, d2, doc2d7, png, x0 + pic.x0, y0 + pic.y0, w, h)
        except Exception:
            keep = os.path.splitext(path)[0] + ".png"
            shutil.copy(png, keep)
            warn("рисунок не вставился ({}) — вставь руками: Вставка → Рисунок, файл {}, "
                 "масштаб 1, угол в точку {:.1f}; {:.1f}".format(_last(), keep, x0 + pic.x0, y0 + pic.y0))
        try:
            draw_axes(d2, x0, y0, axes)
            for i, s in enumerate(("Твёрдая копия {} МСЕ соответствует электронной модели".format(marking),
                                   "изделия {} ЭМСЕ.".format(marking))):
                d2.ksText(TEXT_X, TEXT_Y - i * TEXT_STEP, 0, TEXT_H, 1, 0, s)
        except Exception:
            warn("оси или текст «Твёрдая копия» — " + _last())
        fill_stamp(doc, {1: asm["name"], 2: marking + " МСЕ", 6: SCALE_TXT, 9: asm["group"],
                         110: asm["developer"], 111: asm["checker"]}, SECOND_LINE)
        try:
            if doc.SaveAs(path) is False:
                raise RuntimeError("SaveAs = False")
            print("  сохранено:", path)
        except Exception:
            warn("сохранение листа (закрой старый файл и запусти ещё раз, или сохрани руками)")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main():
    keys = [a for a in sys.argv[1:] if a in ASSEMBLIES] or list(ASSEMBLIES)
    paths = [a for a in sys.argv[1:] if a not in ASSEMBLIES]
    if paths and len(keys) != 1:                            # чей это файл — видно по обозначению в имени
        keys = [k for k in keys if os.path.basename(paths[0]).startswith(ASSEMBLIES[k]["marking"])]
        if not keys:
            print("не понял «{}». запуск: python skrin_sborki.py 61 (или 54), потом можно путь к .a3d".format(paths[0]))
            return 1
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    for k in keys:
        try:
            make_sheet(kompas, app, api7, c, k, paths[0] if paths else "")
        except Exception:
            problems.append("лист {} не сделан, текст ошибки выше".format(ASSEMBLIES[k]["marking"]))
            print("\nошибка (скинь этот текст в чат):\n")
            traceback.print_exc()
    if problems:
        print("\nготово, но вот что надо доделать руками / скинуть мне:")
        for p in problems:
            print("  -", p)
    else:
        print("\nготово, всё построилось!")
    return 0


# ================= эталоны =================
# готовые картинки сборок без осей: ширина и высота в точках, левый нижний угол от начала осей (мм),
# точек на мм, серые точки (lzma + base85). руками не править
PICTURES = {
    "61": (1050, 767, -52.4723, -39.8960, 10.0, """
{Wp48S^xk9=GL@E0stWa8~^|S5YJf5>`CQx)?EO9@B6?0qp@D)_&>6$CRO-oa6xbt4~_jEOdE<qwFJpuo@v|aR{)5L`%0+f1iA`Xy@nMtld+O7n)xSs
zyV4EZnLE%^Qe#iNT;ClOnbq8Dsudpu2m#L>$z0>Qu5^-nBveQsC!pJU^9mabMs7mAml$o@IT|WV-rlG|GW11P6M8)saCbRBF{024r{ZkAp!P9HRy3`
K&<5)m=`$=n->Fkg5pIPL}jI?xb+UEG&f|p?;biys>BzYcv7VS5-?^ST6hgO5j2Xci)Db{S5dO7Dq5;$Hk?mQ>3s5G%nNmEd|`%J{BTln5gw>x1#aAc
kNur=uBg(I?pSW}klm`4B=Tzfa{i4q;0))Xb0nFq;`@}C^I<~EK2k<FW{U07frZmR>aNdg3}onJW#4Kd&2a!h6Ql%YAymT}C;EG&1bXK9jXySLG*0ia
C)e-lyDIAEf*TfHn4G+N+WQh!vZP4_^IYQFo5Lx7Xhsw@4qna?wu)Smg&i*zy=f#^E*WROwQszGOO;q$ulGNj#vUO2_O;VO<?T^g$b@rcU!SK#I7mL!
z^p(5JBL@L{qB(8D}U{YDa)Rk^ZBsyuji3O))MFXd%G-_$rx?36&0Nk6>I_q|FGSziX{p$$|b1F!}~|>%{OwDT95f+p-RbnGaQY0syy~@Zli%IQWJYg
CW1!yOygjwgG6-q=Ifk!NkOgrFRk18;@?`ey(&pgV!CynF*DS~QvNp*Uff`ZG$m?A3<}4J*y)#+UbD29oU2<Cvq<lGsdf`T-T`N35i<4){nzGXl`EZ3
lM*v?XfCCA&MRT?PSh<U(os)M+v_|r=q*~&G$^ZKE2PyWS&1jvbW&1|qmck$XxprkZQZ9>bwN;h?Sk`evm_#kDp+O(ucWc5`J3{@Vn;p(!|zSdj-3tx
l!2t-=Ccgk3cFO0Brh*XJjz}G^Qi(7FFJ#VtO{vaQRg9vd6;!-j<=Iibu6$CHC=#M>g8CN0;wgAgs4IGA{p9Xgy88>QY*wA=Z&7iQ4?MSdxI`<dP|HH
UAy=6kz12|u|rNzUN$<TE<8rK*oK)+kVFD(w&KB&p^L6fWi3L=r>WImYHohVvAk9%mpJ>!Wq6Fr3DSy82yuLaWX+NLvSy@$`pg`Mt5LeY@6xr#WD3Pc
IVrtAf9N)pd5?#?Fi`NmstzyN;bU_9uPuv|Vvx^%53{iW*B%7(x>6etj*}U&1|WbsrS~(o&2+kpAQvgfb25(d9`@Ps8g}v}dk?fcHy6<yu@*sy8G{?E
)Qv3sX0*y++<@>JEFyLy#;g#Nt$EKdYI&*gowN2&olu`q#LVKdC2DsRrq^QNTHsFGufEe`Z}0+#D8DkZMi7wK4}R;B-k6;_z~>W9Xk)Q_a_SNHxgEa!
4yRYt!teiBZ(uAi2zt^8R86pSNjmaG8<Ueexk;kmu=5|nW7y0WvL&fdBcypl7Q|zqVjk#Dj^MBZ=pBwjA7&u|VQj)(M@gYcdQWq`=T$2Ke10>wtplQt
r4M@_P<wB22_Yg&=9Al}HoJzw%c-d1Lm-a8Sfv;CK@|e%JK_)GWpBHNCfYH9=vR&N=@~!?n4W%2vxcXGo6KRK&njz#n@=^ktMfT5i_(t%I$Y84Bf}pL
*3?-}D^(glRT0QUW=6agh&M`LgALX4IS4^<j&Sex#cpUESTU&)DTFLQFesbkz^BnmHf|eQtm#;H-B1E>PSEP7s-zjtzKq<zrO*z)FhWJ7sfiOSZDG+X
T9|%S=S99n!tSId{-yrpZMmia@u53nAvnz{&wG-DaUSki<VS$fb<=DRqF$uaUE|8$&XNJg$|jK^Pa_FM?%8UOENCNH*h8NR=n|yYp005UA|H2$65$Go
qwj$Tiw0!jE0XvZiD5_oFplt?It+pK!U4s9wE*rdUwLzU04X`H=~jc)Z@1Y!oLwrjM`~B?n{t=;W4y94j#rPj*B{C`Qze?gBN`T1sEWv1fjcNK=nX!>
47@36xtY(da^5!X_-F_j7&vm4>y0mf;5y(&E1EHj?0`ub{JU~1mvz=6yG_Mxe04Y~5EW*b>YDAz>HW)kSJvK%eZb%pmvRonwEK%p6$Q!Ry6E)bdbX<&
Fo$m7aX{b-i(<aFh{B_l_6Lybw5D*4kGt8<_~O+JFjWLIdtv+b^jU?y2IslKMKqvYF1R3dvBqp2sWR3ElG~mEzdaY^kck<`OIySXL_`AyJ&n(bHVz**
u;$vviF=!v^m-qBz8H$4J8;U$v6M^LUWk=BJ0b)|d{>`M!2R~Z2uXv`*~NX^=lVYTTa(Mh6_$Wg6z;ySYXyg=IdvUThiQ%@>r<G$t$#{xG+YK&Mfb|>
;PHcE^L69en+{cF+B0_$7=}>0f<nz8raxY2Cl0O|_=IBc;-dq@KBO~-eXHjgD)?q|g<Zk6loX`lW!gwZR?^EkB8R2w%>Ra7rccruVw1C@*nSV{OhNX!
j!{$|m$K9PMhqm*^<g_N&6?F-rhnhOq?z#*Pi0uXn-&7+t@O*9GeM!Y;^XV@n&2&$W-LCo0KLHWT7n26VJ31fz0dCjH_kEd3>kOd{-^b=PeZfjz$A{;
kxB~a-)9dM_Anl*TM+MX5-B^mI2z|^j*3QU*Hf(K#qo*39$|ENsUVZR2JtH+beC`ya>%<Ur}eIwn5EI%E05^ZLg^goh~F|!?en#QZeV|z+hv-xVg!sC
QUb?Zh6L#mXDw4qgV10u=umG->xWTROyR^0gwz8W&ezR&_fl~?{V>(+!T50C+XiBo<dFh8nJMgMl2ddy3?wa{35w2cGF#j&JG5g_8;tX`qIB9s{khFO
^CGNq437r`DU2NtDPZYXC(~PyU)jNkSx&Ys?_tSyHotml-QGtC5-Hd~gBxr8K1-C+CYY*Z4l;@0w|k{<M$gHBuYi#2{qb&JI2D^sb>-k&LT|)ka{UMk
>u`NcG2swgL-Gnl6H>Y|eanoqH1<SAwCo@tgHzlXI~WSI5&4BSuSaLy>LNs_qOCF7gCzES_uW+@8}q>{&s-@?#Np1&b!~U9nr||$-CoHq6;PBqI+du(
X6k7IfGf!+NBh*{?b+n+1I3Utt0CmVw;bzIL4c8k=|~2($sa4IiH-Gj1BintFr=2|EdpaFCch@04SL23!lSBw=-#DA^AA~rM@dbzD5Xie-iHm)<Zd08
99h=Ac?`t1!0rxOJbi{2d%kY)8_CYQ=W(@|@Hq&;!JB56sZ?_kj9e*_)Yz|Q9`XxT_+&H{$p&57OsNUWE8vAnD3G_pU2(-)wR4%09d*T{(*w!vbEC2G
s1E16PKox3yv<#ze!iwPFh@>ra#{Ijp>DT7<*XWv^ec>T_U7Re@iPoBts4vwRC1PhR2C{({nL-va1x}-SXRHaNLxa>EOUFs5Hvf9%}7_I8VEFQ`+whz
5x14OcrLt6DwXbQFBZ(FEC?$YtgcT$;5PsqP|D?+Ra!hMjh@9ODn?KM)l#yl3pd36-R&bbR<%tK<}8b;!4DQL^4?Hk2SKK0%_U}NISV&x-h73JQV271
M;9BTz_pK~OXEK-?^{=V+MTda&XjfhyGoTu6t!2mSRPBw*CJXM;_??ZKOcyLNG>c0C5Z(x2b!n+Ty8fVvzk94YcWyy$&aaTz0g%H%(AHu><|LiG2oeN
*T@rWnT$Gr?{Txfe<tWrSzY5M>|MOwB6ESL_>i$cwOKEKp4rq3awxAvkaP-pyDou5ru|zGqovz#_A$8Ks=&oJej<a%JScc>fdy0>zk8aBJJPdoj#igJ
(^RM>yKhs|ywlhRipEKS_!nNItv9jDPwjyb-}Y2`P?yEg`@~ECKW-AX?J2q9a|%b?NbZONb<N7GyL}2!-)`=OJlLe`m=H!-9h=zZAGI?0*qxp=<RVim
S4~Tntqr9{g?<gv*t_C@)+2W|R-Thp1%?j1Sxqfgi><2Ja;ubrM=XX;)b_rH@2JwkJNT;_D;9@+(V66jEDx%Ege@V`?Tt4YkqHwM6NhJQSK)b9pD^#`
<om;%|EGH4>2Ae%2|VB;77rJ68EhZztNHMFiB;|!_}D)?3w~A_np8B?`$Qa!;>sT(mkrx028yq%E`Pvm2RYa1rlz=sE|w<hZ0ue4ok%I{X6m1{1f#bB
dVQ%^uyka?KtWLc3h%x#SgHI*R+f&P_;-8Dm<m#ca9{H^EYbZai~)iVV2$4z`<xVhN($}l^kD88<gSLI?Km$nY)l!yfO$`txv~_q@U9Z}QO2=ZI)H-l
`cek}h-6Ut%yBK#w*jngO(44PK&x#_wVdukN+0c%Zh$&K-K{e%u!g|**tdfD%#%2d_<ZPBh-EP0#&FcE<%!Ft2GC8OiVH>&+4Y^VUiOQd>4&Bc&dYtt
R4A?T`0e(47a)}G<9M3qZ?>z@ODHQFHhb+TD~C2KCgKo%`MX|@z7VHojPT>7DHUXsnw?cO-5#K@TBY0arC3&%E=hF+4_w+=co$exyg?`6CCl1GTML_g
qT3&2X34)}s^A1D0ASdkq}K94;Fo!0F(;9SKj7+-Z2p{@DZ(2dUwqHdT6woCP%JTFg{oU6)CO$olWDDZtDl@N^}rt{X3_Ycra5e*@9Bs;5@E2th^&^p
JX9S9t;DhMuVUmgfQE0Sy1NU{Mgy(1(mSEpdf<wYm(nR58?Wzd_4vGE?|(JDJ!u4LI#1eSAO^WmHGdC6Ud6bdp<xPPf)(sf&xI6oC-;Vy_t+d!sxI$P
Q)7)Q-YKvdZlnBm^&yvMaRkEo4QYo!t$H-Fo9-NM&($|cFfP3>BiFv)Yo>!z5QMZ|0E+Af_ZEkj*dtkhcodU9WZ)qu$|8x(p6S`-$*f>1ve{D$?~|Kx
8?t6-EXv!?GwArn!XekKUu^**bA&PK6l~bti3W^;bTbpB&p`7_r)7;O!>gq=`aY<;O2uh5@&##lsKoc(gh*N9@_#eqQUpyF4B?|k;pqFFgxPtVBEA)X
JL^JqxSV4$4;|M|HHpd4<4O+(C$K*7<~UB=g%lR@EQ>Vt$weG*D%`N(B3)5Z_{0@SbG!`rHYc^u=xu*B)a-2YwElFJ&eN-lc~ok~(xurLH(`J<VmBx!
U)nqzeKo%X#=R78QUtcoL}aT~%KL<dSOTk6lKV;g#;`|j{A|U14Bfj%Cg<nQVdYZ6g&itV2V*^BFjpPE6QN<0D_;@^EA!_~+~9r?%X#VYcBT^VbM9E?
dP!WN<_L5H%%0L&T;p6(!SY1f*Na1nKY-xRyHg~073&h;&P&k<qWL08Vxt<{hPNi?XBy-ToAAqYArO@q@B~wLF+f{^E|x?Xn4>`yeSGO#*S`G$9*-Vt
_{<<@b1zSKq;lUUYYsK+kYVGsBn`z(4R5p=@JE1F8f|$hn+T1Ju(i6xiGr_bTilT~rq2<C>7JW;SNGY*MFE{42Qk(tq@0Q^l>`lfb09F@Z;pWXrMO@#
5t*oaDj&c77~ixt)aTGTX_1cHXv+>tbKHx>;K}7@2G1_O?S6?2`0zZuN<d6?%4W-;<nxj;82@Y^TqbnVxl~tyYvliE1o2}APU~1My}CmT{v1ZS`FzMv
vbr$AvJq*nnrw{aySk>WnFV2>_t!@j1^kCeE=PXLAI$Q?U=d~HOsX6>2j9}U$mItvR!P^}*rk#Gl;MVvFvR<6X#bhn^oz%d7s~YblWfHH`ynMZl~DF+
1KZb>%rWH?iF#?RvMISB1HGNLc9gOny>EhCR_dSwpZCjx)D*Hzpo+8X`DVawsR@<uZP1rC%q67WXeN<QzOuQfeZmd7#NPlD#(?5!(&KDCygj(K{_U)t
^-((mk3kOg#SK%xT9r6~Burvi(kXFM%jyF@9`?@EjFxY#U8}#3;gMiX=Ova9(5kyf|H$&`fu!EkpGW~Dcfz1!VC}HW;=tYWZ69Y|&{H9@*@p5OXUURh
Pfl;AJEiQ*@@!wWgyc~IMm|p3@eQtDhTmQvMDn4DU!<NOo@QYtDf?WL*s^_Pp?D~oAH8e2W$=c;SxMsKh9%134278c6i%9cjX&%Xl7=V|kJ`iRybdJH
UnD)e7YU&6n4mUcUCj{eeG@&L2X3UbHLR&U-7fly(V>C<yB(v(f;-@(Xgin%rL!@kFmbzu>sUJAp5H)rHIGuiiNrc5=<{brIB^X|z!71Qh<ruw^)ZWo
(>Ec_d8TKr?k}|ykNNMgAT9z1zE)n4^00;DQdVN?ZaNmJ+ej7Uw5SU2IMEzh6>}Q}5h*SlI@&*6w0O_htsAsa^Dtir?&+3#@+2@j6y%AR^}e$UMaW#=
7Ch{D`1QmXuG&v0{#^VyUJ`BY*nBdttY$whV&!d3vAFc!mwP*wFgExC{QC8?L&NH_SGB+6$dzJngr}QXJi4)6E-t)mjR+)D8k#mc1BTOw-V6|wxb=2l
6@B6IAqtap&ejMY@K->@OjVVHo2?RCq7FfsY!+*gy<Ei|Bl5BqnvYxsL2}Y6g<7%efkHSjNWo`P)U=VYx_ToY?JLAIXcn(}kIjf0Q6c_cModK-P2RWl
Z$?H*ty{*3oq>;AXOFuy{e#Q)6-ZDvejxPXxE&#VvlJ_Y6BmMcE6Va05xCE}t<%Yhb^<!qiBjGs?d@2p!cs^V`EvBy$7ch>>q0fF8?~<@E-1L!jti^(
-1J<u=R|7B8%3DCGhjVUh+K;tX;u=qJ*;9k{aC|4+AQ*b;ZEH7p{@H4a0|VGqCXL?pgNM@o=!4@bNZ>08ziJ5Q6&wv_D(*XBKkc*<(a3#W+nlqf0eks
+t^zRCTKw)9YsIdA^Ne#(#WW?Gq45<<S>0PXt~a;$ZHBfl_c0*>0LdHLTPwAKST%Z45RIdMdPJ+OdH<&?j{5Gg_&#-z)yT-&KUUtoYZ#AN_|eD6fqQy
_A8=0`kUq_AgqtZqmrAi&Af=NiWP98pxsk(^8<GDC+ZaHTQPBFIGC}W&_R`6i2K}Ftzm4oSZu@{XBJo>S>C;UZxJDvdx+0cj0;yFX#GP0o_OVq)=Ic+
cB4|PZg6Z;Gl>p+O2&thKBZG#KXL0-)=@XVf?FS`nq(g7+$J+Zf^z?Vif<XD8cQ&p10!?wT*of$zI-r_xUvpi5=Xil%{aH>{vQh#Posd@tV#6v$%q&j
wbu<H?~Rgq8+#XHofoy;_r6^KDVr6!00yvx0($R#1X+}rzq9y^2UqX}#d-eol_-p?Thq<C&Rowy{z(6FG`~utGv?K!t*@>63e`&noZ<r^08S||-Ek}%
7BCC3$uj1xJFo0A^lk+jCo0l7z0{4>?OT8`@R@mJw_WNR_Wgmx%;_YdI2J5f<Ts<gwdkf`|0n{d%OZ)2MLi-7jZHNXVoeUz=Fh9>5<z)r<Gfe6Myw7+
r=Nlj(VWBmA(so?6${Fi|Bu5>da^j~TO=K!rNcMhH1YP+GTu{?AO991EacInGdlEq&%hKag)ta1AR6yZMocfHm28%tOh$F8{Aeau?Fc=1`Gc^2yf4PR
Q`!gz{cyh0)K6WpljUsV)LVEzHjU2|o_!bLv5Ev>E&p(k+1s6%trL(^zN#3~cqoxJ>3Tl_rtAsrH-gbtb?rs#vx9i=LF4&;f=feh@JitqK6-vfcW&lB
aCR=@tNGu9Fd}<7%#eKRJ^GxVdHxFjsnGG&MH{Rdjp8@CkkICF4{$|&Bml~Kmhy%M_af<JDelxtAlmOxRXB6ynnvsjQ~kpdD;;CQIUPo=$`BkhF5g$-
w5lOxX*<gVhYE6P6%Zx4hi{Cb6*zBm`}_r|-?1)IaR-H>+4{=|oK|5!V}r9nRXZY7#}k!eIu4MZC`s1+&;fWz20puDPIL+zn~qDX<F;I#5UX!bA=UF(
uM|sLa@C4wJ~HoOhEHK61*z$FTL|gHrzl2Teon}P7V~Qwv;vYBDa7Iqj611%Z7p4w?m5S}8l_KXFuAK;CZr}=k4};}C&sn8S(j}}ne?{e^t00d{ptvD
WoG0>gFOt!C+1QsUBp|bCQeZOinqVL9(wj6gtBoRdh1pAw}~l4MA28<1n@_cKxwXLqga=h2CW%?)GH-{v@7~MAmdJL8I&!pwA~My-ty|hgxSIUFc)y*
mkmDvIKsnUqmNjZds=f={G!7j5A)Ef%xFj7g?!p5OkY=oP)?K#^|B~+j+C_hUIb^?0mO%VuIWDr<z9Wx!@@avy*ikZwF}hMFAu9hCA{*Vu+b5X(mq-u
r=cayA7{=)1nJ-7NgB2XDama2EB^UFGfXub-j=U3+N(vxg}snVZz8TX9Y<!!U6{$-vcBSpCY9jwyvb=1g0XdhxCfbLIYUA<e>}R7DEO*S3Y2}rZis;6
&b;5vyf_XrQrLB@g4Gd#>p<H*({~#*#D$C-k5n&}UCTJEH22w)X56(B#*|$YlCsG%zb3W4AfMxhZyd4H3NAh+(quDg?tCVUK0!z-_FcTu?OxA33=m8?
$#U7+f!zlmw5{mxMoT5htSEVGqo-U&M?S2#;l+xGtHT(~cLb8?$^_!y&^euK>8ND!;;fC-o?qOhSlhL!7s=PX0vbPj(iczciR82i&bHT5-y<<*_HeJZ
ORlF6heHFJf!uav{RnPfCDnKY*o$KBZY-yGB&@5JUZK`O#M(Yp+LB4pJp@yvefR6yfY}v|z^elrO~-EDiA!26H+Cq_@<H<}E~(z4GjyHMK`@n{^5|-N
gk#&9x50Bnp-G3%n_An>WU^wiXwWB>Vb`toKHV92K~{O9Ed!KLfg$o->J#-hHznPLd928+XQi|X8GW8@oSyVE1qtV0v`M!tW_O**j<y{(zj6)-iF^dv
i0XJ}F8d8}ywG1b878@eOMOALf{z=nu-JFMrBePUs|bf7cODjf2C3(b$&c;-8#!rpXcZlOuS5c^L(fHlHy-S3mj<mZimV-0#72Ipkr_$;kU`1LiQ32x
WYRS7r)ym>F-&SoE*Uc*E-V)glG&9SzS$f{yYkpt(#;xQFDBH84nap+zFBNlB{&1$`%hYtuH{1kx0-Y0$haYFkWD5*aC@<u%r_$2k~dhg&Tt6yWvXPj
ES};df8bc5#@KbDoQ(6pC0uPlZlWNHUw(NsBZqf2u_jXJ+xVXA5$Lw)8Rn4wr=?gSow=Rl04JtGilz#bbA}UL5kb74OrqzX$H+%$PW$2&`7fFE3n>A=
ZH^UU41IXzP^RfdBgL!*7;wi)#KytruWkfC=;ph41je_CS)Ml{@{=K23`b!(On=Bu{}(!1aG@J@7%6l)5i2M&9*+vwOSs|h7GjD692!o>IH`KAC={mu
T*j|zQUT_iby#X@xKf~_#SjL&@S>$5DN>`2ck6z<OJIsg{GI|5ALc%cu^ZqK0^>15_AJks{a|cF>9#02Eb<?TKXwGE4UYz<)mRiLsyRppzcdVoW;hi`
6L6|fbYYGO=3x}12PIK0`xjLA&Xmc|5C-k`tj{<a-^qREL;&C=cWuRsT-i-R&t$RT%xHu<oy_;0xKUj6q)zhXF(t4Y9&>v%?&!FwgHbhkt110;i=H1r
=5hyXMjlNJp_Y!XeS5mbk=YS*ria`Qv=(sPFP?%C3#5Sd#BB~jv&<<jBuNiR`5JZj4ua^StWV|UdR#zy1LaD?tJlYr#mb2?`Sa^=B<;KwaYu-MI5@x$
eKWL%oyL*a!yOwyu0@Ad@jgWj*)R09xdPBeJ!fKYmH!h>@l4RcWB{g@e<IVqj}nKrc3jfosF3~`fG?IGVt`^=0?-ITiR%LTE651EIt<EZ9FvZxeG_Co
=ZW1fo74E<0=HkwFO|L`dkRkLZd1WMm1gxn<`i1-`~aiAJ!AwmjmC%>S7AjP0d*4~r>c8$iAt~pTOgKT*wt`<U&Z&zjJlr@_G}p1b@kIc(qx633amx~
bP66ln#nT{zV)R=Q^+u7)Hc<If_rJw6EZt-WjIR}#N>~ppbj<@F$``Btqd-IxZbICtuJ1+(gibT`%+{(xv_j}u?sH}Mu)BP{tYGg6xxLQ&k33w>DL@r
W|W&!U;KjUd$BEiw7gEKN4GH8ZE6o7I7>gRj*FDwy(HG~evHURXpB@=&J7_s8ZDNq{i^}-X;}j5rA_Xd2c3#V|DVka6}}J-mfGBn*(+xlkPG`yRc)YW
lV4V>PHXIHpq9uXjiXKN{@eg01eYHq^CrL_fP@MMOaX`6vH`P?@J5GC-1}p9cpaq$<a(FMaQ%fsOu`rbY@39ch?9KAsHkF+0X1kG1;~V@q9k%D*Ps+Y
NRbpEa4+Li_l)BnnaIyek81*S%09Pk4uxt&Jwc#{0QSmF{k*JekmcGisSGw0yp>{AcWP3VX%8?1ck2ttFtynJM1LdogJUk?+m7S%IfUznS!+irMimbU
DF5zd8*=A)b^GGzSM~WJ14hVd?ad(}9d6ZH+HsT5u{UqHsezIm-BZu#R4DeU5|QKYqzLQvX=qTCD?N?;jzV!D@s2i5X{=}z=*}UzUP$gcsA`@mS0@`k
SF9hT?{H$|dfypml{WSQvhL?MUKPo^ink*n_4Rv3-?P7J>^-IW4s0jNf$4fMZ?~^JXlAb@FXwSo#G{AeHJ4Y<L%bI)N~Qf<c6Mn@$$6bu^H}dLo_hHM
USp8#?we#_>c%iMEtYTr`<P6({YzH8!1hSn`8!p7bx$c4TYYybbmUYb`bX0(Tj?79!tyL<0=qKsw^1@M2|wwQlBz1tJw@wO(+fR^FQ1Zl7_?26LHTN7
>8=wrUuRhzzBJ^*1y8qnn|X3;?5H51feJ7KFi(S`SD(3SgKLDt92R#In7l9XAa_WLZDp+~N%Xyl8Acxqdo?T>vrd_03a5yWi1Y?;*FLN4pN~gG7-TPy
hoJj31~*VpQgfDq1U)mRT(BpVbFqlnDxXM8t%2iXUg(4~d6pUEqGsV+8Zu2?dlS5D)(jI*!E66mQ5`O97uP}VzdaU%uyb9Q<#|dFx2WGz>~jx&(+npU
y?hc5w?EAx!j)j%^H^9;aSHbvL)+!JW4@n_>V!g${|7?(mWO4!gIQ!qE$T-kYVq)cDhlwoxV6Fxcj#~Jd*kdn1^W~nTCBiez(5+F6%!+hyl;ROQVfpP
IrGP)IdtSq(Y*g(<S64$5mEE^ULk!ups~ukN@6x(A=s`_-Q<t^l(YZ^k4c@Ch$!)O$BE;=C0nzz6FD2Q5GrS-nh!ZiQvHNir;3fL>cBvXD7k!wIaif+
s)Ju<5!fM58yg9Y*@4Fq?Zz^>Wlal5@DqtHZTs72)oYn5V&p@teaZJY>;wgPjIvxkX3@UdZ6Ya<Le?THw2tv5!(<`!*KhgKl3sS{s<?n<L=@i()>J5|
gvnsrAcVKQ6@*9wlUvli9`{LGMmTjwB^(1rzYb0FU<vvxc(LM-_wiH_TM{Mrr$3d#5}r6QOouT2(JFPh)IGj!B0^H!>$=uW#2VG(W+j15TveYfXx@!h
tV&@UDDi^sn~Kw0OI|4rJ(Yy5qZlWSK+KAmq>O`}o&A_onqfZdiAHQiY1<bcl0g^%f!lSY7Vh=mO2qWQ#)%7?B9IP2Fi(&J8nbL^6iI5xHDr5BWJ6WW
u7L?r>5d|#G2AZF21gXKIA|{W={8)pa&R4&A^WFuFnFEngLXDJY|Hen9_Y0Lfp%`4`jmT2Q#>w%AM+U<^n!(5*X~7|4UJE?F?dYa<0Eu=81XU{iMqBV
trf6ybv+DDjdAvf#mgVo%b(m~MSAl$>b&Mo#3_Am_mjTMe-SvCQtE=8^@GWGuOHc&Q|r8zrGGZBH)w#7mw(B*y~y%u&O15TrFE6w7=B2o6oe+(*gfCg
KF6wRDYEgIiHUk9NA#0CHkJH>Mqi-al|r7*2{R6b9FW1$9J{_eIDycdl19zM_t}_a(d6!|0B(ZH^2kvy0DkCgxg>S8AaK1#UsTo0#i=cG=@$@)HFna0
!F|ckxyxMzO_NMzxJfoiFRIK?2Y<a3OrGl|qg=O#SH{rYq)E6DoA4hV{uDi>A~NnW>g1G#n?mDcNDt@QieYq)z0JSBD)U><qe$oJDm=i}Zb_BQ`7&0-
3ldc!EaZv(nD8J+bU9P6k2*aR!>R&3LKq6t^@PHAsX|S9Xg^rbB3BXSmw`63L@*p<2D2Fw%P#cVRxf|}_qNk53K`~nO_8P&BUxbTA=`0KoS{mFi-L!9
5h!bWnL}9UH%jpJ<T{haOw7|5i`R7DjIPLMa?Gn#vtg{PCjP${1&PLQ-iNO6??{c8{cxTMg$DO3G+Ylq*m}c_P&Zn><s4q*xLa}oo_ffK!frTjy}zvb
sUy0ShJES(uu>`W_F~vfFQYgI8ZHE-;$RM4Jxf_)Tk5D5hWn>t^DjHHMfWxD=p)mMh?6^%X_U<|I$sA`d``kx@olW&(IApj`nIbk6wJPQOVf=zEhc^7
yqeYz!=CKZ=wSi>nV7pRqf5ETZk;TI4<M-lh24z#_+@U-%7^WFZ?4nFUog*#&ZFg(Nckx%PJk;P4=s_${|u);IUJTlPLv(OdxN`c6xvpk_Guh>96$hz
)Xk{{f2hj@$eiN@j0XAkYnw$>$@;R?g|=PQveaQ!lPWHd!x`R1kPq`23G{_l55P)HHn+s|Ci$+;x^uJt*mH?sl*h=VSp1}}USn!!TcYX2_!Cic_D~`I
+?GRAo9&m7jQaDvq)g|=7MR&@-%>_dcl?pQ_j~Ab7T8d&!rBZNeAlyUctISefVesal$tW348hO`M?ip}A&KI5+N^f)i92?v^F6C;@l!Vym!9W6n6T=S
rW&JvSCLyP&zOvo2Jtcq8JbC?_LMMe*8RO05%-z73~ZK1TJ|=v>i0r7b^6^1&L=^ZDCQho{XdEB^-g2oIDNw)w|$?FTYdI0pdPs(riL3?W)!k0p^#R}
9iuC?q0UbuJ@x~GMAp$W{wkC-Enj3OLKdLoYWKmBt<x}$B{CX3_}C#-nD>IixxfhG#(h8f_NfWwKtc(>m>vnDyn7(K>?&`p7AYPQmruDMwL;=usEan)
zq=H0{C*Un3YyF>UCnIHaSq|3*-X|7{V`}WGqR>0%99Np>Ou||d7(5i&0Cd2u?o(jU|_=J8>)z-;7H1zDv0EYjM%DZ9IG@17f@uoVS+?ACH`AfsuiWG
&Iy8Quxl0VNAV8`ApKw|>Q^&Qj<g3m8fWthzSI#rT)|SoyF%U_y7Nmm3jpmYD`-L{hUw?Y!#Fr67l!gLuXQ})&WT5Ibd2m#K=uTh3n9xKd}V7gVfJ*y
`n-0QA@@js7#+*lt%mLx>?vdiKeOW_UGP|^ZNFYO*MR1?DKebVN1ap3U$67fo?Obx|1!#7!{%?ByI_<k4sIu&p>;owJHz#r1B+v9f{9PZl`#gfq2t;y
tmIIS+~evNxqyR<DtqBQw^5TsXse{q+NMIj1-6>F%Z98XLIWZ`z86h)d#%!2hBN^bvPR`zz76Ynxz#%r`BI>6O?wT1KDXkp`8JnNdLI8MNf$fR?}Oco
-RC7Ygq%uscGlSrlgs;XOH$(7gSBr>+M>6(k6jo`cY~fpLlLqs5uX%E|5vKB-FQMsK;xzl%$>1_`&4tDPVKwDg6kqxkkDpNG79m*l?JeMsZp_U8X-#|
rN`bR$YcaN9CV2ZW!DcAw>{N?sYqIiVmK=vw;-}j5nvpA$p-vQtFdMvy~XWN^3!HyXGc6%&xtysFg|nERZZ_H`u4E98Ou_A4yBPp)4NzK_L$+5-ep!x
{4C}V5kox+A~zu@OjphE=rU_d8KhH$dK&Q`@?vUh=q6cI3wx9fvP4+o;CF3sbF&@SMVYNB&jAEgD|!K6W^C0@j;WNCx|HQ*e-n?{m!`dti<g7LP_$4l
lccewJ0Y7#6PK@F4hYD3I#3R8Q-5y&R_dEVW=jrNN?=yyP{qv?#V1h0A-3k+{%i}%#Qk9QmL9W>wtg4|oBZ+KyPPXcL12nF4tkvd;fr;T-=^`wuTw6(
TY@9uY@JOvzJ|(bWjdL=df-8D=Ac%&O4jkgQa@_N1o+~%#y3}=1HhFXcx!#<#8#~j1s0w$dc{Av|1~5J-9x!-zOJPxXgqF8f?Mq>=H&=3bM%@GnQWwd
jW3=7WZH;#@gR918Vo4iB=_Qp2><Ib2TBpl{1M>C-T)+D?<jbB%c^q11!uil)fB?_8QTJS2*HFVV|>d}@-JDv@;o1*FSg}lP^@;^1+xs1u>6X~nab%9
tePP)EcdJQQk07$uRf3k7^e1ICDv5;Ktk;oWa0T`UnFPCoOmM<f8a!&KweBi-?72&|JxhEOtStIRH^F%n!8w|rMtM&%eRHRtDR@#BVwSg9(CMYk_RP`
=d^!QaBeD47uU|P%GyEuw#x)-xb?4ls#$G*Y*YJih!(n1`+QdcBHMeg!hD&z3{ixA0+ktGS7UP8p7_udr3=EU*=J>DxR6BtWf$5IC2r%q+IRPbP0alS
8EUcY!18OLH9%KNI{=<su5=gx34tvAN@M@Ts3B)__}9XaOGJo6sQyLkcef72|J5l<o>R)b!72YeY!U`mjPXnA6@F`_bf3}3kYFI%JSlk<LuPdS4L}($
4vCF>L#WxA8b71PT-vyb^~D8AKQKI#Iq$16kH_@bwhQJ;)E?dDo!qd{ExIub80`ZiZ9RS50DKI4#=&8QpId)t1nfR&${gA8uLOLm?PDvg;3>qudnGXu
l7WJ@$EazZ2gKpp>z7JBwIwV+^nWY~tV}lD?zMD7-GCk-%g#n&uJoHJhOTcEIueLn6G2q4S|u7j0qEfZGK_G*Q<E@opxl($C;%x$eF0IFQqTAkt1-IU
12)T}l{Mi*odLs<`YUg6sI+@4!koqc>to`kx$4;IP(<cs(MFJTYTFAfz@*(h&LT;V)hP7!tF?A2z_vNhRF6J+gwGLst!V!)n{&{LBe)}!eEvcP%FrWV
(;uGHfI>{7QdU{H{DYy_?%jbC4p)-ip3DqIlnykiQ|<wed;cKDUlXZoE_^jfk+;3JI8JQz)@Bl#I88b<cEP}JVjDdIQ2`|ueTi$7CbQ4U!}l{NVY7&(
tEHKMP(pv4?r-=@h1b6~Z;U&otn)K7a`p`<Gh*Z?3x#+{X-Au1&ep(P^4{bPp`H<!tprUY(8K04nglH9C|Wu2Ujq;mn7;2IVpd1_acPbmF_|gq54?y;
*qx7=-$#<<Uxnl~fk2yGT$-I4%z!#Z#-rM2zbg%M(7Txwe$Cc8F_0J$6Ejh&69UIKT^Wd#DSdkcq1%s4O%2c37f)Q=y#(}S8y+qaE3@|DbjT(Ui^&2l
kMiRhT{RZe0SEaqNDrx7X?f$RDOgNbq=-I#H_pe13uI*|R6MiTFT%V=^7=b$Om$RYkkq~3+fg^k`FT|xpiPU+Mm<kTR9^lD>!RfY(+)&p3`C!{)&B2(
JNY;bNk5H(*i@aB_duio_PN?@N=bFRxQs992J<`MG^m&M)KdWd*DTCl{2Q&2YgT?Ci!IQSlEmcz*FePCcG4a(kr!MH0IIw*9m!sN{jbQdT@9uSn=F?H
KYRgXem>JXN1;&$FNL}ZxccXMB_A@C$7K8TKFlIbXK1*1c8*X*+i0Qe8l|cxK6BJSKpExQW4p(re3y%cga@)aih(gJ4|JCvg-gnYrC?3$e->7Qon&5F
_BZ2Q=lr?prU>)4?Op|$0Ky$@zaqNN5MU{1Z;yo2!vRMcAg_wKTkH%F`pHE4@$wVf0Ea*)36T*Y(p(^@dV-(F3u{0)l-7}ccQa6r7g7cXdjb6=EYMfJ
6*EuNIRfQsle+R(XWrwJP;_?#8Bts<SC$4#>a7@knBRe4ePXq{X*-UWgv3U4m=W3vy~qj443xXyCQ>S33`}(`K1yI`|K~1&^@C$R5osvP0cObupi3;8
(~8KAVp+GX{Xg~idAJG9z}&oaBW#l30Ym6c+c%G5)U6#t>cL+d$3~AZT9>J4Y~w=pa$cj?g*9Nt`A8Qt8Qfcv$X#u5$b3`cuzi~e=u%P>di4}-6dvf~
EQd`d)n>-seaz>B1M!-sRS`_HKVqPiFpi3M5W?jkO?zMfoych#W}@&fkc28I1v=GAHt*Akd7@uGM=hBqsR;rY!8*%-^|VMdUsc|K5%Yn@JV&mNZP_cA
Im%ZqQQRSM+)+`Qd9&QT0H_mka7*E;@A&ko#IF~3CR(io$qf!8Yop5dd1N#Fc^2UNKj_kzi#~vd{bKW#6;w9HY&0HOFUY5gGe8r>?FLwsgM_R{A;H&X
Bb(Mk7n2<u9d$+PKU`#^0S1-1`Fao2gX6#!a@YlOGLR?0M#)Ky(897UUzB|F%cu?j@`*?K(yRs_U7fv+W_x|f9?7B>feZG0jN9(vcC^qUW&okY?y7-v
N1Y_~Tjwug<@6SFB#&k?k#%M&R12ih)WINIpbdA#m>hG-R1H!4<4TLc{gUk80xz;l+jGGW5%snH1nqz;6H_!WIHkNrsKRnTJq2W7z^V}!jUu;qnJG|m
&G2&w3+t28!fc9Z@!^6e$NjtY|B?<+iqvvkOyAnwTeNy&TZYj4J!qiyMbl?*v>a5l2%P_3fW`-Vy0-Q)`B9l23e@Lp0>g1TTNvA6M=4yY`OFV<y9Lcs
Pps%}IP;(tkXqMv;HO5{;eEz3e1_2JT4^sdn`c>L=F8FfAN2B+3>s(wfiG#w<CNGtU2*XvY#Q=yvtT|)_mqQ7`xGo>h$(V|Hp_V{*{Wmj#)PJq%Sv?(
{=pgIq3I042Gae`LjFn1jZl8cZS|D@JMtcuk{mUJ2c|v$&FNx?uGBV^k)PI4Od+>O328fBvKVUZXWD|G(v}6{oT@!Enftrjn&f3=T9QjT3t-EiHZbtk
>S)_BwxH<&Fj1;%YV|b3G@A9mHuVQPWCcTpz%n)<;j>qt_Mjj_7@+F5qdFM^j?sh=#8^6qUaLUweE-KN(}G1C%cXoW5CVFk`lCImt!dyY0{$W_VA9%(
r(E44F=&B+@W+C)9Twf!g5wrh#C~IUrc1rTr`;p?G|*FVP)WRA@iKEN_{H^6T7~a}rR<m=toeyjOSCKv<w>4EmA=1{vc)j_FgvC^a_(r5pv}zgreTRX
RsmPGkGD=ho}^K%^8~gnjSdh2uRwxZr~NJs6*EvEadLyXLbj@-rLR9~=hQ^nAi?>Val2$ZOIeJp7-g$3?Z9kXj54|NNt>pRKY&gWOH>3yU<e9?6&&X`
6cu`eE=eW@1yR>CNJ;#}nKoS!pM%nod_(}B2~_WbD7nFv({%p;+RIhafeSs1z?$nXFgREVYOI<fEbQxryefbdgUeOnW)S51Tv4!kdd7`OMMj@aI^TA?
lhGF+opA;mxz;hPli5%c8<iCiz{vY@+_qF4z3hUuE2~;|EA>knwk5g+rQA;a7TI8^mp|F)PUx4;C|VF#u|_}Q%!<*I;zJIu46J$Qi;5D6{Bk)a^M54P
es8)AKHZ;d%YM9cH(HreZq@-iegHlULD)*A4G;%t$m)7RG|f_@E&AsW<BiKEr}-dZ97MX1UJ%Al)Dl7Qva6kSgwDHmwVze(S(h~Q_jv{Ez_RMK)(Oya
#Fq^v9#BId)#^EGxfIiRG=Yk8L6Q)N-AkUl7Rw=a9CB4!<h)}YGNlbH?*Q$Kt5k+IE#kpriW4B8LQnl;?_4bod<zAr!41*+V{>E@*7e8_z?bfc+nC#$
%^oWbChCK<RkE6#I<seb=Tu$u;`G^_z@$mu=sWW+4rrNznNG4{7%?swZ$rg=(YvSQ-^QeTfkCqv^P-&*0NP|muWytuRVTLY)#%K+9s+elijw999#7w*
)CQdJy!1HwNyXTS)OJNOy$nea5Jxot!MCqfONEAh6AiPq+DoG>;QOo@W|7XF3z{R<AISstK_Ka7%rv#*c~zAFy8w<t!?i$5=s8(A9e-2VNElj}ddWY}
^ddEpe;6PBoNz@rgnQ9AtxTU`{}A-xjk13_unae7x!V;@qgO^DyKNOpPsc;s%#5nY7!q4;3#V*2NggOt52(Iv2FqQrk|i08gQW1tX(+`|-C;Uagk4IF
+}5nviI|gLrw4niM&+hgY;b@I3=M*S(nCwNZ|>o-+3-sd>-GZ&g^ixl45d-Q^0SmbuBVN8j0%1=oRs5WnSiy4xO9)8vpD%@0>d1-vY6(guL!PO&qJB#
cs4V|W*@q^H$g)Rkv++D2O}9k*>$S^`(3z~*IPU)oe|mJ7DAt%9rsU{t_Q&rjK&MZ*cNY-D${an9hG=9;cB7(wESyPwlqzEdAOM7v6$rSD2s4k|H%c2
jE5(e&Lrm1<~_>`(0y=hdG+XT!zJka6@RlZ`h1Ttg!xll)&00>K_`?H73;B?V8s*494;~x;4)x5jqj!V)DX$ODqYt9B%hY7o{U!&mGk`;?+fE8xW*Z`
d{T<Lc2w0p7<;H)v;pC!t0JWHPb^|ljHPE?0eZIaOy4Z_3TPlwnVD%cp(<Q(!^<N;;cy(eWB7ecPzz?5bGOojzGOH6=&|A5p=*oyt{(mQuv0lzwKQpg
`?@1#*-VIdd`)3-0nG#1yzd#AzjhdB5^7?fPT6+{NvI_CLMG3!1^;MjWJ6*6t>l~3$TkP18AC)Eu&B|V?tNe3Jq5iLdYZL_8NuHdy1%jR#(%#?fDCy|
CQ19dMs7)PrxF!OtOcFfA#}7O?O=FJM+gJ|L*2rf|FqB?Y*D!$OL5v$v4%<e-jKM{QAprV-fy71eo!fscuIcHCt_JYB|+nf{SkBBkhp}{?JTfzENsG+
4k!H%+28hgYItuMj_WU#!9WPk!ux*C(%8$&C~NJtL5$PS2ib?v?;;nuX+<@dax|xc%QBz=XhATk^u1CjH!+k^$?LE4Gr+@{i-#sa9`LT57@E_4tCxbt
Ch)iKRZ`h3J6u=}gzkE!JlnU`oG1<_mmz*>O1|o~D#2M)3KHy2ObU$~*T~P!dF~p}B}zeFpS67Nfwdc2nUEO-o%GWOT+AbmXU#&i!=b#w<bZ0#Za7Is
;=LO8nuIY@C00=8Tg{vcP99VTxw3uHbIm#(mV_(aH_zw&t8j$De1!LMZ&h+FaQ5uM9jm)na%ZkX3GB02p86X>b5<A0jn2jxM4)L}a?CG(<9<c)qLNen
$A|*cv}Mxi>XfntKIU?a`3Q8XTzdYQ645?*c!xFrIM+7?r+R5AwD*%{AJg`e=Bz6nAbF@Ob_HgKW~`vLW)CYaQ!v08-**W<3ixt0NH0ui)3p<SlZLC(
tyA?Q${C%e{IW!xpeZSelxo$CK+)NuF$X%LP$UWlqD=fM=T2D-sBWutbT_`ejtlIASUPkqyqGpdxw<;F`glBk)RgbLR_Lx)E(5NzNOoOI|H3%>D#u=U
2v>?9J8{J(%B*m7<U)xs1x9;lU=H<=bBQA3(ReR%fam^<R$@ljf@BWY42sMBSn)kU@e4`*@zSZ4OzrDJ;#e)cs1$0#n_i|rG|=HD?=rTrXW_pH)gYaA
B^j#|@9=4pP9YCd9;*C%PW!5-`O^zB9l_S{5igzH49X}25Xi24@wWrTDnPs%LWWNX#d9g3`vrK%uJb3SG!@8U$Pk*7q@l~;oJAteO^QZBje3roA<IOJ
;lQOLg@&t`wMyQ&16Oem)#<O9lq+5fTgO~t<xFA>0Z8pxSJ#ILQ7zaD)Bj+~oK_DceD&7F(|0VH{rzA1ISL7dTB8>)v6paY1tu)~1DNJ64L%*@Jt|}g
PMLK|wG}h~r4?j!y8qZ3+YK~ZH#K3BBRfqRwyPYizyta5@6MHXDkk}1pT98OZ6#?-K?E4+&yj5w<ldYEy;{Bfn&0e%V$2Cvoz;>!i4JYha|K4pZ{INJ
EEBj}&<zsSE&vm|ESZRsIS64H&n!8B1{7qS#nMC$KYD)Z=k5~he4g!aooAjrpRn5~`B%RiXps2(eECiq)tm2PQ@?l$bI0Ig<gS+w!~spVq4)3jylf*#
3X@3q5fQtJplPQ%!doyS@!7vS(9p?zXV`=ex!2#Mp1f2X&RiB^CP8ND`3CdS{3c!W8$zT5!=Or~HT?(c>k^|ZNNYwq&Xb@yFk^DnP^g`Y{}I2#lrE)p
4z91at*82rTf?%*6Wb?AUeJOH))bqY8k#^x5&gZ(K?5KjFnHQg)uqi$C40Ql=yb+8KmW(O0P8mgeMuHTiE&gq(J9~?oo*^iBI?){XvZYxFeQ*U%>zqj
F!Aow2AnbW2t)!H-zSR9WsaEN!M5URj+5;Zc2Akb^D~lWH9GbCq^i^lYT0kKS6W)wY&zLksw=7kncH(NqD@=Lc50h;B69+L#E<+-QT&OX31+fjp9AdB
$PZx9rUX^)b0@@$xdKoZ^1Jgz>EB7!gSff0z4p$4K@Oi-B^2f9Gh+33OVf_F$);AogMR*f`ad?9oqi%USl5<hUKV3RWp(4BA1}I4c=<r1UDR2M9kz)6
hYoUT@EUN6ebGaIo$T1^z3IeCSgtWeL;nR1pABcIi4yJ;%9TXSDR9>HUOv6tiSOdLWaYc<Zk<VG{Oa0NvJ<>iC05sPR>5e&)X*4Cr@0olrmO^^;wDjF
hD~lhH;v8+YG=7UHv~Ti;gR^ERi>$`YT+55<ylL_f;HHx5kxz<r~)@}g5d0{m0bTCuYmlgW0fsWEvWAEUiS+}&_S8xAB*S$({To+kPJXNl~HfM^YFmA
ZhKWYv<pdj#=)jpFNTZPi*LLeJH38tg^PC9oOE_c4=kmD$g<p!a16f57-m+d*Tqh#ll@jAdzF`9FXZ%j6P$b#wuUQCOt76q;@$6HP^IE815i$;mo2VZ
N;%VTBDtt43i18wT$iFHh)TzamA&>mHfg_C&R?jBl1<UkAgB1UD-h8BLd~cvcqs*Mxdi`}|K(NsFLz9OKJkBn0uI`HNJS>xi-TnFr6r*Mh+sRMqZ^(O
wkna>DOX;gSDf#2@fK`sy!!{M=tuNI{SZ^cFih~r(#A6OAt#dQFz%ZpzFM(CY0m4O@XL>$DYU}9ZS9{Pm_}$J`yNI9(+f#`QgSXkIpr&_duC{b&-WjA
;v=5Pj#D(lk~XAQ1jUahQpT`E^YX5WI6}b>yRQvqh>rw8l7e@6u#YsZ>lctUJXj?1t>dtj45iGhh1$4NS>0~&Q~{N6z4bc}YKWZ)=o|aUjS}uNc8~z!
-;1GGpliVsbnnh6n(0ZII87Peju$3^n-U&PliCU|6oxEy2wS<kdwAHtZU5Vcv{;hj3H@<w2GRl($qO$T=K$GMkLJ6R7DCNXRbEeqrMG?4$7K3*8Y=PY
7<esy`0$W5$4nMvpcl0y1F@E=_GQ0SgthQ3I3HH65a%7G+>Poo7@fMvKG-#3l?|hcUYRV*nvBch^bHPTrq2ndbhtK>b62^kmj;zt@x=hq^u~50ULw{k
J9oWDN5Ho%J13wKTiya&#GIVdryle}H!On$(NqYOLvO~J_B#IP_|7)yDT3`uHzF@5pkoEkq<02%bZQC<g?-(2J}G6(*sXl|#Ni#%i@YsjjSF&arDMCG
?&(-O_6H|kuV!TDj$N}#J-xxTc?LtJ;%xA0*7y_PFZhGzg3TeJuePb1k%*~tQm6Ahe!V8dMgMm)s}(-?s$a@s4{oHhu2QEo>d<Ju!h&O<#$iV``|19d
NV=eKuF1Lps+AvNhaN1Sbkn0Xs$kVopfG}T2^lWH{a{1P;*ddg$?9)bIv6%c+U40Qdif2Qc~Hm~M>O1A*h1CL06p|G>z!&aFRqP||3Gcr3Pz-t^d7l?
Kh#ZD(4pt7G>GS<c8F|I5AZG`O%u6yt4xxb=pl(UcRipvuvi2>0TcsAO^^KSv~#CnIOZ=fsHQdiE~gXirb%%M*({RN>+k&fIG&X0qHNYHf6vq1cqyqP
2TS1e*kX6i2~B%Sff{=jUvbrvDIDv>Ew<KkAkz*RX?Oa(JkjA}5uodXdRRpIj+MW1(-dO8?Le`tXFaGmZ1bZ#IvC~?kiigHX=u=))<GJ&?vk-;jDexZ
F5WF0m2V&>-GDQKlQ=+tjS`tOjnGB{*066UfJ06YC#=_9agQnS0ZsZ#6$pw;yPXn)*O!H$T9L!qLa#A4`??+XWd$Gre-|$SxRHF-6uk}DN&~Dk)eQ@>
d%62JCq%-ZPDeHXk&cRm4G#!^ksUUVkI}*!!*AcM{&y`r=~9@^4>@`?Fv4`Z@g{z|b=T)gZEd_!)kR%HciiQONk?LMQ!V#AsR;R;@b=@xHWqiCECMZp
Wr`<@xArU~^fL+=6QE7&spl+LLw{KH>zf~j2H#wN?*EkmgF9PaBcTd%j}WFqIGQ&=%`|G9c78h^O9^U~m?Ly4RpwA4!^p+m=&XY#MBfV{&}3_-2YA^C
CKs=A7P&vtoufc}P{sK|u|DAo!F7}71rHad_Na)?YEY)2tB1YOkJJGj-*;Ve(XFJkcA1JbxeA(6)Ql8=f|5Y(elSrKV&{`Qt*kriN?fg${3#68*-w&D
w4+_^V-;@%TpUaNUh?>ROnEi+T&+X(Lq?c|c=&ulbA7+1{ncA>2)x^sB~6)|HoG$9EU?R++z~e~85fZ8T*!R>Gq<89P9u}!N3UuXQr6+w@p^5_(B2Q{
(PQL>fSI!lFX!UJtt~e+US!p&K5r%o66?d<O-T+RGJJ)-s_i6h)5_saY`MmSf~yde3eJj+lDt)gwuPI>*58Bq>HtR+rzgKO;SR(eH+G#2%1#TYRGrsA
`D@1EXg7;}Kpm`g>GKK>zl<cUMHeI#PjY9&Gf{M#V$09=$Hs%?<I*nNVBc6iW)M%fGC2!FH}iB<Brr-c5c3HF)nzsxZsym^yS%_N?bs?QxN!aE%H8*&
?!{VXfACo%xoU2;=MC|12)yj1k3}IyrKVmBi<kK2gT7dvGSJQ!2f4%O9&B)waW2|S?2sLau@<o7c_D0%&<><k8#3%IP!BLz)J^Af)Q)YP5y4k$QC2+7
h+I8hhl{<0fSMExr!U3BjLUU=IuuRP#^NDKPs7RUD|jK<l@|CfvSJMO%M)u|3_LJi&!QR01?<<5Ud$IZ_ul#LYM}tNYVVpyfaZ9dHS%{JeCW=%nxnT*
<!4DiRDH>G1`$t6GvD&c(LM`S`h+I0dlwZa5+V|OZ)f8+2aap6Kqg13b1BO~qTf5F3BON=V#Ic`?D@rRSCHaa79f}pI7cxZi-eRVgw#DoKTNx{9}Gc(
`D9?bFMtbeg$wF<bF>*NPv!fSS<Ai8qJ5?nXifBkfG1R(4g3FyQ8_}~Y+E9ZZ=MuTigfpo?M0~Or0G4*Z}q#ZD9vGkjugiMSyil50Se4o&C4Au(*gFX
q?9g8+oWX>#y!drmFP5?yZxEPINDnztk$Au1s@`4{cmr2Tbv<WQbw!j=6>$=jlI8*vSdw}aH6>xNfYd{E^*L_W%2$>z<Cr&nos$aYd1oy*7A}8)2?()
=?Z0EsX4<)ihL!D!0*&ft@}3K@-ob<L6C)hNh=`}9V*oK*kFz(##5h#<uIbest~_wuS`L}$#znp(m3#P62lmliIrjeHPM%;JxrF-$@J7RZm1F#|Mc#O
#`c>>*RsC57s;%ng{W<D?}e#$Pu*MF<_g;}b7&y_kT#M*dGEasrMZ%u3Cjl}M7*wcw`da<dMS4?mm=N>DLY#Sj-EoeGub8j!nTcfY3%8@18oP+CAs<K
*V7gltuGaxoicH?d3|AHmV)yZ+WsZ3nal7i3TZZ%I3g%Y=kLbMJVcOacnW8>YCYima#a9QgyTnWxtNc)ckEaac-5A_^hI^nk!6=EDh^1wJNKAKNThPy
BSkDiAeoXUD#lzp-0zr)06n26K3%wpu<rMnaAss519U1ET)c$aLN=<LUR)<>sxb>T1}dtZMeD_%t(mn#KJAI}FAVWgG73qf*SNmk@N5A?jj~2S)5F$8
9(zpZzLy1|0~?bdK|hvnxx(*hyHhej6fsKm(vy>2l}}~R{R-ky`9`;lRLH|2<Z_~2oiXE;Hz^dPph9qEn=^*;wRS!iKI<T8s89FymbtvK%or?@hO9}B
8W}xGXZw0eH={2``?>=iN^0s45g*egXWaqGaPWL6KTykn^!ylj_@DX{aeMi*ppk_4P_A3yMl;=Svh0mBXoU_ryIysz>oVGjWB7@Wp&K#9rZn*|Iwcs1
WoX|aBZ~%QYux1CxnICiX)EbZV=%94?JcH}<pSw=W+nv$-)ACM0<(fT<L<h=D>1*h5^=q#R*6tQw3Rb%G%K^!C0trby8$Sh;(#nDzI~nbAAH6X2F!vX
RlfgNxRs~_K7IqG<v78qQ^R8jVF{GeIK2;m1gE+iWgBS&$!h&!oNvd)M}#|oe>}9;G(R%jNGOrHTTug|Tk8kP4&Q@qqRUmi2s__*&wF*UA=sVJrSPMa
pf+10p1q$w4QGGKT}=9N2U?fict6zwjR+rFhheHupp%W2AEtxFB{+<m`a0)P&VbzUXbW^xOqu<Tbyn){%M7fj?ezq95-VyCtHfYsd{i=_xK8{cR7xoj
VX`j6#BJvxl<;eBq-Jhep;%$E{CJOYxcog;B#mP)g(uq3(@Q-gCn<x=v;v)sekfC8g(kY<z=sd?Gfm5-opbP2GOqY>%e`U^Fh`%a{={+dfcagA7h2uM
RG&Kg_=P4D!LqxZ`-V7vau7Xp7<!ZbHN(dXMRlszJVfvwFfS0{D3SFU@K#NsozOyKL46%O`a5wV;%PLgoziigk2C66QRd~AUAZ@Ad?VJvHe$pDbZP!q
m4g1!#;D4QdnQ!K7-1v*zWxmJ*SDruT+~v`FIEdz*>pA+hwqzEAqJ*qPwlIbQ`gT~v$Bb{n>dR-fxBddkgvqd8DuvfD=osPUI~7`P|lNwq^kIlbR7Ey
tQ|5SuD$U^BZTSF>(YYY5F<H6QYk2>Ga+!b7lw(e+CzZ48s#Y^8F<b!|FZ$1PAS>5$Q)D{KIl1ZUh&b4PCbmzgSCIVc5B+|>AL+;E<dpjF%=GOe#79V
QC)|KdTe6di}UFuMNK0O85^3Z*hRj6B^|%CdP2D?*~fST^>5+b&EB_}Yo%ES(?_#WX6LkxQt$AFA=Jhlac9yHthRMRV4C6YQaIX@$N`W$?y<l-$Ur&Q
??Opvm8wqy9l#4B5fC^Ubf~`I_eN2-=({)g2u&EGRsAPUouEf{`M?4P5irlSC$ny=r^nWWk$RqVwv9Rc8QrHW((c2ImcC}3gNOfEZl`ZN+}Vdai3;Ez
nya`vf-?g4>a``5!aYiUn7X_19^u)bf<r}%l2ZHi2sbJpYF_)Dh12Kb6auJTmkr(a8X%Mw%SR**2=UE&Cg*$4ZKFF7d78zSfiY?$-H3BJBYBM(ydF8l
qH3fZECANxF*wbX+W9?bL5NrijiL!y)V5Mzl7rv!BYEtkce{~OsjZXOO7gROuNAYCT*>dZ*-sQC`<fkFp;+j>1AVKF1-yqA0$}7m(>~`=g`2VZ&q%Kt
TbsG|1+_R<6mNHBvAUiQV=cjvrJ5Pw3M9)=iIRGq&a0rhdvkjhuaw(ycSeJ4vTB!QkmCLl8G(>cZ79G@M>vJK_%u0&_G?k=ci?|4z)KP3U(y@B)IgV>
bgKs|oaDWj_v^Yl^1hc_EYk5wWmL920iO@U4xyTyKO>^$Shcf~Nri)_a&AmQf{`z#ycL;7A`|^WRO@ZUR5e#=x#xmik3!+fvzWgPQjjrYaPx>J>NKQo
i-eoj@{9W{0+s&L*Lp=lFaX#ke+h4X5J2vz!TCX`!A7L}oxK9|q(v}^RIh{s@VYKi8?_S^U~x37>lNnRRX;s2EzEQSjxKN5qBa2$=+-^$>uTG4(B7Rl
ZnSojUX2nS=c#kDoVXnwjQ(QT*nJ-ItTjWOIe!V*Jab;SBR)b3t?ei?BYGWBX~PN)QDEK*NI?!>zyq84ivuDbvz}L*3=>mK0S>oL26Mld5cJ;1&-R8&
Vc1K|t)XjFjQg+SD(LW&=%_s@MHQ2dLsSfrQ&Z}P!ArN1&U=Pg+KWK_a6K9G?bfr_40a5V*H4v)aH%>OyfCHT+)XEX>VO^_H1Jeh#{{GqbHthr8ga}l
J=?~0Kn>1<`G>u#5vNjU_7*iP{3;~hu#J(h=|@&I@fnVq)xm~g!j<Ed*z_&Z4VR{$_1gS2J61}0`O#!VK|gfDDC^62Ihkr+j4{rI$Jf5H&io&FP!e;Z
DqCrkSk-im-DrB%rW7?TVJOt`T_rmoD>!WabH0QssAx!A1hz=}?oBu{5Cn=QkJRqSl2?SZZrMK9pw7;p4*YsmyuPkv=C#Cp?Jl+GK|RL^rfx)rbDsiJ
=4X!D@nhQBKR8YY43T)d<~I7ZNtW~4BfvsO`A`fQIUWOocLL@{W{yby=1K3~2IXl(0-1EctdZ1aWif9zZl@-_&u<R!2vx*0n#RkBQT79GuPAONL`<u<
9~e|6rJ&;-;Z~s0DIj8e@5TM+d8%SwXp#?XJAw&f5?a|EwXp{@ihbTXfs{KHf&eE#B`*Y@^`ZGxtVU>aA||2Mq2xS6&OZlSwcJ7<328YMN;k%wH^Ltj
ZJgrwFv3qA6;IDMojLX*!;e2!ikUtA7K&Zl!$j@q^`|E%1o0mI*%vZFg<Ag2i6=JSWw>BtMLrs0uO~And`=Uj(g}`ZA=?<B&mA=k$H90RR{?Lvnq?88
K&&**Z?QjJS1a<q;8A4bKTR*D&`n3arJ30B5K;+})ydPxpJr>@s+LHOjyJcDfMCsUtBm1(i6!84yBoTnY#>uS+F}TAIAykOo}Zf6RA|fAdzCNgf>yq2
?W9of2uYnN7Y>bR3{vO@%C*Oo$e~{pGjawP+W<%0@>3P*Uw_oNHhA6hG8}{I08ju$kt{nX^tKSU#aSLc9Ao4oJ>MRc^Os~1u}(A+aUW?696NLk2Wp1L
R$QRw5bj~WJ|$A#EfWS&lBO^#VYDn*s<yb<I2`aoOJ!Q;kL%>6p5bx(0DxKm`%$Obf!_gWTYxBP1Sv1%N2k#BqoIJ>Xia5eGxTjBlmtQ`4k0eU50R@H
REj$7Qawpb1{uV$Nth&u)t(_&-J_zs!Q-#MEz9qtSSFwmtZD!MYldl^+&)ftRT%9JBXOShp{pW=hZTaP05%$NetIn|-k4<0&DRc_<%HwI9@>dOFA*C7
d2vge;{;kQ3DogG$}GL0{s2#6--(_I<wL9$NJdX`fsGL0O_bgo&}v*qE6>qP(V!&6SawZeLIn@t^$_#Jrw69orId<&3Xo1(txDziz4B$vapm#^=7&Yr
U7&pS#|0-ji-@Vg_*aB6+tQfpMdv-V$RkGzs5{+3X8<3}DcdAiyaNS;#oyW7PWFt>e=vgPuSa>^6T%Ag+fjzvMvJ@%a^w<5bVrm!i+N2%9>Jew0F1rx
YFy{mB%*R0!C=`6Yx<(`wQ^x)y@sx5BgHfQxpo!XO<r<x$wJpNQ*-Y7yP7H~-vJkM@xD~Pg)nkoO;fD7<2wSnor%v(qNLvPcZKa8r^Z>uoE)1)XHjtO
R%Cx78-18LiukI}rrV0-11=*P#|YR#W(V-+)?U8Vc4BS`u5V_jaZ0mqmSiZ*N51{CjL+)hTv9c}sGa8o;_aYPhj$dt3Je6?kFG?1UXF4Dq!6iz3St9o
aaaZi^365W@Ywrm;Q($_m*Mhh?z-m6)w{meH*^gv3VmpQmt^<}m%5}c)doXp7`X1@``ai;%sI+S%P#=mImv156k}CEKY5b2G<*F(!4QC@{)1QRwb6bt
G5tjpZR$AZKE|RBHnWpG{Yz2v29}di^;`787Lu66J^wK08u+HKS;ezLyQ5vpCx?9~ll=+(Pi*>J`o#qbKyB#r&THQPp1#kAv=L`rIvuvWgkNePTC~`^
?9cY+y^0kAv~$7B`-I-Kb&&ltoAi|}sK?_GkD9qhH9TdBzS%V65yodeX9?O4)l0M&K8pbm;yb(>=BCdcL*kog{qaAe-{PPC)z4CKQQd{GM(^hrL$pdH
1^&yxZ!=hnZ|wT;cu6oDhH*aX`wZ?_6vD9h2|huQi3Ypa!Uw;k?gw|HOHitK@_*fr*oXs6#3}2=UZ@G7>>AwTDdi8N#U$x-AwCGomfl*^Eoc55YTCLd
!t<x_OCJOW@<5*<LCv|VKcfgeSGW(<wXt$Q9G1*Y6>@>9Cn$i}$PWHmFA0u5T3eYq1g`(myZGR<#S}^f`)s1&U54{?oevt5YiAdDIFkuQGTZqB(OO}9
p~OV~oI&J&I3`5-SFC+ZYTD~`)632%|9TOg3jTv`!psUMnq4<*I(`u2FZ>5Qc*4;zcam4IC)Kk#i`hf&#_6uBn`s3^{&l4~!q<x{zNpz#hL$Be(S0_S
Wt6W^5X;JI(nXDq3{iI3%kJU^5Ajh2ip*}wngYuBz*9h_`LLLgyg=m8y_)L#=CLp8rW8BTC?+rH(ZFNYtuBE3uqXuF9eE*N2*4_(6%2i3o;y$i2dR?=
mt?~PEgO+tBBIP)!n=YviC=<CW?PeORn73WwX<iK4rkv2ky|hMw`Xe_K!RzHN;}h=Y5^%lz9WB(+ddVSlO@&A@ged%VHikZ@v#AQvO*`^_n)htLWA^a
Miv-T7vDn=KMk(EZbm~E>w<%P3d(hXYki<J+y-iJp}w}EF9Pg)U!W}Zdi?9h-yKVCjfBML8!kyC2S?=VT%bH4nY*3{=fARYfC(O`QNKS6OI~><EdwE2
<p8P!<Zien)?<jy*KA?F!+6F?{J#Y$51Y}1Sg#fY&VtwguiXv*;Sr$8sCGsD@_B>!B=pq0xQ~Wr$96F$m6n1N33c>S>!RffpHxKDW@h7vj#1rL4e{}H
8UD0Lefj;T$^^%>k`SQ|M_$XXoG@WPnyA2NhSA@)jBlBRw*`JA$NBbc%w|F3;ZsX+u)QMM>3+>csQ1)>WKlKbKI^Quyf2$rRSQP@ekEkda8Sapv0u+a
d1h`}Yls9(gq%y-smsW@%8}StkjvALBh_8{=a%Qb1MyI->~;4oxA-sAZ8WK?WWpYo#~~`#8;x`l37k_*`8bM@6+yetMYzzEP`d>wyxH)@ULQfrNeGFV
W)0SEte>$uWwY{yIB*m*=D_<~(v00{22I=ACK*4k5cY}BT|=$Neqh8~nR1gJ+vIt{k9A3*&CRO5NnnMo-GkX@UIfnIz^e-K<XEs=>nNa-hZJ>qDsYza
sT>^Y6byb%-LZ7yaHLPDbr~G7x~x_{a@^*El5TUB6)&~a0s(u;OQqIqFlljWr+5`x0evH;%<Wrp&VQ^gp;iXpnLfCJ;hX+k+RxysC%DLRO48si+AH$h
$d`q#{oW8v$I~7ep&Vo)iKG$MT548FrdZzV8_CWE3VTh?N`YngGnUR7W@mnw|EeI;T|SNV$Vb=+@UQlHuH5m7lMra;yPrG}$hH97k79KV!aw!cm?uDm
`H5%(@!|b4^!w-Yr8=<w&ePq2RLhz#I>mty%;HzI_7R1TRaSFxQ9oa*z&}^Aa#Wz%+BG)2j%xF5lb0d3Y_7i8CA2-3n|IC0oPkf^iTC(PHF$Y&W?AKc
l+z!0epRF&(ZrLbkN*ilaq`!vtVd>r#|kGYv8(t!hmVgDb8cm7zx=m?sRt0(N<p~0O_opHc_F23;bAZ6<u>C{3<BA>D9F{%*LP`7BE`40Xl$^6thH?w
zL3A2<Li!&`l;DF_TGeAdf1@=mPI9l6|CP!Bzt#Js?JV&JAMv^ZXnT{m1RS{cho(R-AQuW7Ayp@?CNpE!8gjX6FyYr`E|UdP17Eg-GYQF$?#l8haw!f
R@yt{+moQz_b}cRS|14cZ7KT|u0P$Ejr{qjOD=78Pnu}aWhZLPcH|f@9p-WWtlBviXREj&yH*ZXT6Hc-lIA8nC5$do1~}oV70yvW#Tr~KLdzN3Ga%g#
HEkgZJ_CHxli{#;nm!X#AJ^_Mb!0jvi6#~;%UYy*QTBGZfU2^10>K!B5R)!xe$UY%lBs2gYckcEM?lF22|y!Xm8=MWkNj(T)5Q+up5F2rUm0wreXw&C
_GlXFZG`wBpZvBIS{)CwoR8VmIhLEYRY_oQ`5Ub@pu3N*Fwwm|G7D8M59H70%N9fDE%b5S&%KnHLnG<$#_7yvZ4^Fuv24H0XC5^618x-};n6>?sP6U1
f*S+c%%xVA?7>Moz24f6(IC1=Poy{AxRLh=gu1kmRyo}`z8Qr0^6Chi^_XKZvQbkqY;sWBu-+oUsmo&3Ryk{F11{*2+#Q|z))VRPa%>ave*yI8*nQ*A
r>=iCXq7$`4tERYEHSKY%2FhQFOAW7dMUDh57ZVi4GU(oagu1fz77>>8s=u|b-qAa&UjMEkgGQL;wqBz>ReetU?+v3(Wztj+-_SK@Q=2|zdLPe*aE^$
0K9)or3v|VbjX0i??G}Y4%}4kb5kg}W#(Dt5eZ`^`I|D!0p6m9jY(f05W13IQ{-oSaxne2I?mI&KYa(_tb2Rx_l_*#-<$LvVnmPkmKsGRFXqY%UrUPN
ht<F^rwXqab*<gYR!;0xTA7rO$#N?ruoYS8R!k|!**tIN;75DZZx{i3yQk>&@fzn#WbP(O-OLa7KUq;spx+O}!?of{uV6~la}u@&XyP^p>oP3Q0XG10
w(rdzVu<dpLslR)lww|%RfvmGjB+B;x9J|#WXe0*{FzYWtq<2nr#3-3)`32C=tLWqKYuY>=aKycQDvK|1gx4T&8lHd$Dz;F-mtLlCd4gYi|ra!u4xx9
r+OV%>5@vh2<zEf<|qEqes240hlhULsK|=3%*VVMlP_pvV$ukMgt!Xie2R)tYXf_cc9%K5<AnXDZ4C?dA@EcglSL4HdcwcxR^3gMP5*svX1vnQK-83|
FpS11iQDtS8l9kHbE$yh^OM1&9gAV-)sk?O*(%dc=f*itW>gtv+9oul{WxhU10=I+`#hYJSRHMMgQjjf2$6lYy#ZWS`<Xna_0bQMX=mDiX?=C-U*{T9
+;Lyi7nZ;KddF^d6j0=BENE4IUmc8}d4?N)vh7)e1mpMrL36mMa3yv6gl{gS6AUiJEfi~KF+`_u1_35p<02=mIn7d0OE3rk<;@zLhN9Ys`q)lSw)0dq
lQ7!<J&<<L`ccaVwW)efahRC*8;9tQ1bv(i7WM>L0VDBGYI7I2F*=8PQLu-!fa`Pp>L#so8cJk?H=>a&ZO|_$Jkv@R`MmMl$Yy9&r3BL*iu|Mr%?`Z{
c0}+#oA<tCYrJm<!4i)=Q;{+B8zu<O`t3J{ekf*u=W1S}xiD?AjMW8IKJ!1Qj{M9S(xOczD<}HhB*MJSz5){pCty~&RP~FkQ4jha%Ib{dL7l)P5vs36
1-o_^r4mL?KqD}M($#5bguR`gDj`_>;Yv`6&=Du*k4vaXwoTn7)@~DEMPQLfIapD>^qov-aJO5;CG@67p^ZW83qhW2*<EQT8^=YQ-?{BIBn=T7r1R>c
_ZS#6&Bl)$Y4@a`qgfe-pA<yNiOA7heLkD!4?QP_;9y%1NQxJq>s14@j>niIQ$~+suw*C2=H1=(&c36v`GkLLOa%bkDoQ&mNEM_lCqV+9uTJ)ZAYy>B
A!qyFU4yNE;b(;YrHR2NKB^;=Sp04V;XpW}mLXT<z_=cAw#49Z;qypbpw&}iHoW_`Kiti%QLnu?>N!7$m?!+m-7xf)?Ci+wFM_~|BO`$cOSq?dHg}12
ko5Rq+o%x>haWnGtU*CIMf54~t8fJuI@7G{Y}Dl0i03`|`IWANEt&Y@a<t*Tf7=QJ=#u7Vf{_q+@{>#veFP2IiFvxe9AZM3z0c5CAoO{g9))W`mRp_w
X}<4s)1~tMn~H2Xl*En)uOW=*g#LvXgcOXoBh*IttLvWbf7Y^PT_!a!)UTW6$pDVzr)y`;HnP%`;|H1}a@|h6j1T|HQv11I7AV$5Rr<r=oh}OD&8R5k
b&haV`6DWcO6)AE3Jjuxdu?;~eED6%Hg?`{#2z+?3_vtiSxW$M!-~2i|IcZ!sI1kB_3G9_(9eWKqF>9cBcuMFMW7n<Vx%DWwD-ZjTB)%_nYmRqguF=p
pY|g!PWP>dk_s;Zx?31OaWd&jyEgN%W=qc6$kmr-sjS!@N&kjX`q>z!fTWL~@!actK{aKV=BA+|%G0xPMTJ-QA<A{QlYO6{Ewov{A5R@#*JLSPkPSc@
n23ZA?*72c>#%wjX3{@7^BMg2lLy+zfVzGbGD0hx8Lx$UE_JSuI;m`rRXeusEA<mpVGVHiK};!7WiuWHuF6ot!`57`u2A@~C8V+2TV?lpkBAMA^`TUa
V!>@$jAeMePZQ#{&$2^Xe?2WyW4F@tdut>feO)}l$-&iel8qvHjeDgN5OY-flB;OkIt$`Va*w2;@i>EvyvgnB8X`|>Igb@MQ~%{C(xdxd@fD+4(kX=Z
G}sLYl080F#P#blT!2dHV3)%0)9tvo)!fK}i`n;Z&nzpTkevnHF>m>Ik|^)M9?u~beSNJ;skXGP3ET^BKT8qHF+SRZ*ag2`ksB{&B<@{%4H!*92CbCY
(O_pQ5R4z2GxIfAhaHp;xW#%n29h3ltJ2er5r*^?mZ|%=SKddWqEc6#%h)(5$|Di=t)2@f%8GI+U*YBzghCI;Na8}m+uAhX3X|VA{0R~3oSLhsWhLX9
Tpnqko{PlKEdscRz^rG~VZZzR|IS9#$UlGX%iVff+{I(*oT?L@_jHtB;mI+<u$!=-9|EldhLqGnFs-jN*i7FiJ(1)rv$6X|rmH2v?KfEvSAc(XVYTp-
Y3m-@V#tk9ntK_7<SsU^+0B8QZv~tqBxHq%dY#G=kF1)j0zz5#7zUbE^QEu7ug-K6K3oE%p(`oEYRU)uApMqPK#n4>PjxdKf1py?QnWXgZZE;ewiY_`
Ix@Hpz|68ya@*XN@h?F7nP?7!!KJ08r0P_10Gn*qS~1s=C<akPq|0Va=690$8&}XSNq*(cQqFJyL<D4lFh>gtv*gfoD=36-<0Ry`XaUs0=8A6I@uP0E
yX!1Kd(dFueO8a7o)0TOR{*t8b`8^sc$MIEZ5wu$`fBO*UA9)AgzVu^8wM2wQDemMH5+X|k3%jcBi2*U*1@7}#gZ)F8wS)+frO`J!EgvAfJw3sq`ra!
dTsL`24nm1IW6?belWYy(Ez!;<xpbKH&KgOK!g<qYyJqTrQLb0KtW!?c$GRi(XPs2)UceN(R)G_NU<GFsd~P615Ic^`j)Ue)T8h-U8O<MY!+T@N-DRE
TVLz?;ivoq*cxw&qdqchP}t_iKg*olw6(q1CI@Z0tMC+eUC{>VM~H5nCR#BfVhK52js_T)b1?o3AaFCCLh*Z;xe)5X+R@d638q*i3aoORg?@V;QkMUB
4cYDjLhu9S0j)+A-u9AAjePk9L>o9EE`?JcLoJ8$XK0Gh=(!xGY6L~V>UW-Pb+pNi<6JOQbb9$`T1@z2R8{##wfMzc8ufRO04jnbv$>gDLR$&>YopO2
K4krI%2<Rk7C_Nrb8(zCI_@j%u%56D?2c&wyC&pTDHERrcAB#&x4g07TXP@3zFiYhgh(RY4_sh&(^tor_ge@63RF_%ffYgg>oVn7z)A}tp-FBM$x)Q`
7dT;pnV$%hxZ~x)WuG7MjFaXQhB8!e=JV<##bp@T1ZF{ew?@5&6MRX;uK;ZwKXKV-G<j+w^Kx<8nc#T8wCZS7(Ep0la7B+IGnac@9)JFw2)mt4Nkx8H
UalQeN-2*)FXN$&!FfmW!E63*4a2*OzTxW1?7&5bDeVE!#Q8HT#$^+GEXLQ|%G@<R8k{uOGrHjw<bU1;)i#k}2D;%L-d%V&2$4XzQ~lyfrBl^LjhAiE
IowV|Fy^w0s0Qdzb#F<^9MA=cpkA;H$eG>G`oeHmj8~?)_TZ7FF-GjytY6<lu%sh`LI%n;8aNFFNSTFgwAhx^u!fFZhl_>tRd9UgDHFz&K&kH}2Z!>R
S<R7AUxtnX7z*vXWpR<*=4+M*Ni%k>(0LK}@8qH<BhRRqE96-haJuo<C;2spxVYlZem7Lh6t`5E$0$ofE)>l}y;e@)h|Pb;KU)5ANdh~omWBTUoHfx-
L_%uH;v}y(N?9&2^MrGRC{CfHWeI=Mu0uSVbcFiMJqOV$x*(g@Kof9}Z+x<mmpDrjFNDd7+Q+L6OXGHLy{<A`k^VGF<&Nt6O$&9-$r#_7*7XPezCq=<
on>yz!OS?b=augZZ1A$S5&0wM?J?Zwf4D>v_+bnGk5Otp%2@cJgj`dF*!XolmpjgR^oF(d&6rGU^;Y-8z{Y|)8J}YM?(cx_ohGW@adSyAL*%@8?U(6q
kc5li6^hDE>uYJhSmt+Lif^P>3w7+cLM6K>>pH?NwoH*xrtdvhf9*+j7}S+gXyKG^S^n4UK(3G#)=rVgaX9aw!1(wMg0OH8M$m6n3-2QYquh?+wXAX~
Rt?Ijp%vB4ds1}87#RdxbQhQmmyC!kJNV)bJUpD9G%bY(PgaNla+~T&1ci0fgypgFB7BD7X@@+;zkq}ph@*ES#HZGlYs;Wx(Mv}=h=nH%2w&>!lw$uj
e@bmN?amG@6cNO+xHPhiDOskV{P6Os8G*%@w@e}4K<yqU?Chn**oH5F!F}#@4x$!54@c$kDUHe6bgM!sMPDH&2wy@d@&^)SRbzcU_NEMS12H*}FkUy=
wb4SXe^t(Ft;BF@c78(nk4)Mm>m+bCj}HDVF&^)_#JGJh_z$O96t<?MVLmk1$bG8dL}oVALr&e4E4T<6Gi{7!oiB?Z4CKV^Nh{!KJ}JP@idm{oY?F2o
=tk1=wB{RyPbWx;aOvFN^wZt14cKnab#lmVh<`PyaM<0?{f!sFP_VBpAvpBkV%QGbLTa7SYvfEKzWy-d*i_kQRYalTh(#AP%=q&$DL{_5&amG=J;v_t
8@^AopE@kA2^CsVGgt~3!rvSsgkiqB>+t~s|5tq}@+Vv+40s~Oh5=6FNNL!N>D-;c3rDksus}!i+apu{)~zcY<aWeS&Pm;^MtjOMODyo&kfzUisf;G4
n#Ntbu@U`PCKC$9FnW_d#{44V&my|8Ho8`sqp;P!H(!9Pq54gfU=SdPRdKYN_&^GNkc0urdz*qDmud-x`0{@TbcANe^>_^sKtq3!hExcZ{&{&X4a?nL
5#jjI^Ltb3@Hx?tZ2W|&CU$SXWP5&YgHi)`H~F4h*;gqRB_`TlCw2NE$Wyl!E={LoXJ_9fMYtW*d1p~=0qRbcm!O;;z_k~S8#<ytnpP9G(wxV|Pl{)l
lxA53OdE2n!z&5s>3!oi)y3W(0!%K96g;W+w!=qW?6XlKSkO%%p-B*M$OaoCN$(avE==!+l3B=RcE5|nCr%OjS8o1yjW(m7uC;>$G|S1I==0dT(T_2U
SCCeW9<dQ25GpuaS;<9|@SD$3Dmp+<G@Gq$v7aO81omx*#NcMcmN`D!0YBx5GhEiKDkkVcFsyzT@n-oV(Yi#m=vAM;jJ(^P&pqID|M1eYhLDN`wr6l#
c1zC$Y>3ll|AZY%MG0XcHo#Mdeu}?Fj0-(RRp625h~UX7Q$caeWz@?Rl;ow_u2&Jd=6hUy@we(g@4H>cJBMYAaOirSiiO$yXAq_MoAxqJeVE`KM=w#5
?MkjWtOqc+-x)8sdtG3-kSAKGB0|wE>U2(0`|k@e<!88HxUx-fn7QK_;Xe&1Z&@hp+Vwie)fuU-j?vg?vlE?Ev<c&@1cfUyBQ(I~<?()*&dLP8ksQ(#
$e3DY|0oRJ=X;j!dS2CH4<DL?{FO-(Yr>OZS_ZHTf3w;?KF&~3QI`K0^%AI-Oe3{Eb5?yy;XX)0z7MOuBX_Ow^JYZSsp}G9xR7_?%0MhK1)+6>u-nNx
065WGWwYW<hN~pvZBNiaa`}fOc~L~(H*@&p4cM_*l-q*-jW>(KWHqw-AM1f$XhmtGRdb6q6^2Gy2g((sCP-gU#Ru_VVXDm9@2f?+I|1~QDvtao4k0yu
YV5<1vyyv;jEExm<I_1O2fY#t(4GHvo5bD;Xsw8bX!5r{0G|1Mb9cN)BKydpnuUhk_+cZ4LCvMHxT6C&ROe97JZEqTUw|{(gs?Z9xUV)1<f2r4N%4xp
Y$B@W{I)FQkw7R4);?{a=qxBt@0_G7r$n*e9*Ta(9O3Td+E;C80<Sct*bg~Z7HV@TtIYtcS#^v)$I_aycpQC1-o8_h=ox_OIZew!Gt}sN$+$yb3ny&l
Exgf-qznIG5_E21BYNtDgGCpRXk+3lChxW<D2fZ_5Pykz!6}7o(P!@ZlDjcekk*R^i6N_<IF3d!1U0{I<p=4!O1pmMicllz|MV#xqC523-IE{pk|aYj
b~JgG)B!#tZ7dIB;o~TQGWC9~{*LN>6AmFG(<HkzpnyTVj~T`xb<Bx3%@hEj`Vzh~>JqELFaG+tosNy$XuAihq4EGou;3f@*tAvoy^dCA<PVLVX~ZrV
*zquM;7l71g&oiq<5Q}o=6ED2p`R|7gwm$6ibvRdZr9;yE5Jt2=eFfVgP3U8ix@!6xWvTjy0<;hVSBH1|B9zjn8ipDKWs9EoD}aR{asyg>=<q;0G^fe
;{Qc#OX@yJU<C~HJQS<1t)SuL^9W6@E^-|~+53O<<b4uwFE&%r-h~Ncl>=4C-Z%Kbr62G#^GD8x0{-O%s`#C-wc))<@UMU(&gAo4TpPrk`RTtP<3M(4
R9*r2G9c7y5UTyV)9u68+oC0S#ND&zWvO75k~0qrX_9m_b%4mu8vV;1(bk7ns=)innaH~Mz+-eFUPU;pp8tE5WLAYA3?zQ0YdHDB@jCqDME_MMuKgM&
%BJ7_kKwNO^7>Nwl`#=&$|SIRxY5{*B*=O2FI%+%hhzIHk5{L59Zsr`AHxe(wAPrQ_!sonzA)Q8#tX879`m&q-O2t?0Pp-k#tX!beJ>K#@n9&jxh^W4
I=fu8q=X?SzY21=PxMHF5ihRI`-eH8Tw5OJ$qc#NzouQ|h%HXXgeH|dZmAT82)skLdi!S<RzU(;NN4r%2)cZ!?lk*51}nWoq$nNnM6Tmw<t4+3QY>P}
26_{|g$CY^<-(G{=0!h>6Bwd7s$7Tt^zwBm5Tz(kD2&a(f&Uea*0~FwfaZ?$GJ=qH?iA6Y4GiH=%N|b|X*?7#)tS<yTLe^v11aT>5NT=A3@*gS5o*KG
-guf~dBCR3yDI9n(XexAMg?TgNFc?CGZ~F1cZR2~E7XF)8<rO&54$dutQKv)jlo^ilU+7F0i$(|p9cNq4Bjz2ih{{s%a}@MZfIQiFlH@v-~^>{=rEc=
>8oEG!-XiMRji%EJYA8lYX}q_up8~)2}u%>vfQo;9(0G9|J0>ZcpYSJW8t~K2I`Uzwi$5_@IB;kKE9*?GO-V<;Uc4jvXnz8T{t4-1uB0uEi9>$B%ya4
&7<LsT>X0#Sq&JZs^AFR)d^5Mt+dlba@4G4L#HJE({L#q(Zzw6_GlirYE>QG>cXeh>FCNFU1^Z|+C^z4FnU;1NcIxWP%v7u)S6Xda|d}ie&nC}tZUqS
-$!m){*jJ?3r_I6hm5=N=FHl;jeo;ucH8|B%VCjoaQ9)!qZxz?_`j+T0)BE7H^{Y2<9EO|_0!rn5v3(^jZPd(O!cEe)y*B^(s|FfEKZ`UTFp0gv=Gu&
D1lMsGMeIK<`w^eoGsog%T-I6{he7V;*<V%KPb~d%<ksZ10wac)6tMG+%va%o)K&;Bn;S<s^VSqMq-@TYwxZQTX388$HV>$-WoH}d#>7jKqg|s*;WDs
vp93ow#|RgNk4#rNeL&9U|LtAnzE}SeC7`QTH5VOp^L|X8&J8Df>7e10JjZ*e--teVdp5{jA+WqSkynt1tug(R{%HG3bZpq2dLd6D~Gkbdj+}?vkg{L
g|l7AMFbw5hzFPmX~Vyh?VvgHz50yc-#b{I17b&PRDl^5y8hZKsQbzjJWgBdZzW2}{NUiCP85BOnfMmOZ|@;UUs&vnAK?$;Q-<FW%k3qQQ+ay2lfg;n
-bNOOKCQA1Osauh-{a{PcGku-*kxefPH}M{xtdwteP3BG<-C4un50KHg)54h0rMOopCXJ7rQz4XkcMxj2HV^T@b$IO11Mnqr>ReN?+1%X>{@jiB`&_6
jT+6OO#z(t1Dr%CXrZ1wx+tJ;I#L|E)j*U?km!(M;-v`4IuK#QUmdI}B12-gJZ+9B<^r+YLsv-T>`x^^8}iMSFW44&_x6$`{jVS+sx15w26?ACry3d-
)4^gyI7Jfhag@cL^~LX9l0>O?7bG1oLEazZ0>i9Z0mn)LrQ^vq!iLu>$+^BX<|q1sv<OO6kQ8|4+lZzQGFiWTzDj};(_yq;I9Y`TW^9+<=dQEauiV+I
=J&htQ{yK}OxJA#PmF4Hrg4UN0$1%J=@byTd`fz-fkl*UQ-Spf3z!`LifjY_uIwgzPOL2O1lceVrio0sFsjvrJ}*C0VM#qQ#3;|A&Dc3@%2yoq7(PQ_
2aGa<Z$WaS$5@_qcSGm<jPpC%h*z^y&8a8!6OQ3>8>-tQK$>3AumC2i-7W%FfV;7&H++7w&Wb{{mMF`%TM_X)a3Nhzz@gtP@pv$tS(7L5`EUG(rHql@
BWTaR&*t7Ot%9pj&+nMo3O3SH^T4VTu(tDed@s2Nebf`rwd?!X?S|^(cyQnu?oZMmrJ&Mf$J*NZ#G8#*=r+nAs6e-l8y1puCK)lr6na2jUNUkDD8(i-
+n-oz#DtCTV~1NRJJr7y3vp}j{WM#8u@4pVmb5vAa+uF+0Q9&QA_f3JAqp>`9YAGHi5C8?z;eUcyzZvsd1V0hqIdq&gqf}fscgB~6<()jpxUDZ=373^
gzY<xzww<<<*0dDSw=9f)#&A6>P%4ABla$Mo+@EJ8va}=nMx_g00000Ch>E_pZ@Ed00Hvp0p^o2_1mhTvBYQl0ssI200dcD
"""),
    "54": (909, 937, -37.2696, -43.3661, 10.0, """
{Wp48S^xk9=GL@E0stWa8~^|S5YJf5?Ee&ms9gYm@B6?0qp@D)_&>6$CRO-oa6xbt4~_jEIAU9QxPWkgT3A&j!g6fU3uPFt%tqb*QQ0QnQ0f#ok7STz
fjU!N(J5Q{On8wh-*;y<V6w^80zI&V&4F}}IF7)!iKw?vC)FWc7*_I%Nc?I=27xAoJ)4mUCC<nl1FKCxz2nP|%MGtg-rd47MEHXlgZ}XCIVaa2k+)vz
P8=EccNnebL?~KFKIhdEOJ#sXL+RlQ$S+Jd{a~WDpmOanVpBz^{mp<=*_cofKr#uTou&oj0nWz1E#9%qnzV#VO5F!;a4}CTL7Cgfpg8bP1NpLc`C*q|
Do5*82;8*zAXw3jtb!V5oW&QJsYSlszcqtUrJ%S|h(s+uG2E`s)}osAAO*wJ5=d|RekRI%Ljq`shw2!Ffw3xWPT>PeALl|8i!=lO9TKWh6aa&VophR?
dkQZ1q?Z(y64z&X8oHRLNV4JL1dtK>dr$!Z5p{<)W~=Zewsz$#OfvGV?^s9|xQoox^$#&~GTKowkXONP^G8WaW{}qq|5+VuGr>(Kws|=rK)XCb9!ekz
N(hwnU#^6PBhzG!hV$lm_{4+C{gQcHETe|cXf_KN(E~oRNUBTZWyZRa{&2w3Q<A)izEl7Ss{FQKWpu@SR$^^H>Fj6kcXDUTLtF>jmy>R7KJ6i@&Mt_!
03MrXGw>YfKAptZy^uTmKYff)OvN@xM!jE3dYqmM|1LYU*i{by!V%tuK6frd1EWAjtArpXmu`puxPu1?qmz$TI_f3y4U|+_&%6M#HUQ2oDG}Z0{J-Rp
bhjs|Lkxif4-;hsCENRq-<nwtTmhq=`(ke9N6R>C&y#E~B%kM!KH1X&m1Kgc6cvN%&6t=Tnc@<?uzZyor1B^lsw_HosU3m;?@9Oxh43>cv_i5=CAX#0
Too>e&-SCVrHGqPA@JSGeUj2twP@^C*_rgkvv{lb+ZlAoJe0gkQH5r9-aKd@kH-{H(!tm!a=A|;StoOwFGPV))pB+iXvk?SqdM|=DMa#kEg4lT$USR}
82IL%t<ED*DKQ7nWpap#nOzVnO8`6IhVc{~S1XvC3+CWBK4EM0H7|QC{2ku=48Wx-CwxCi-i4s~N(0nHL^Wrlj5L=4#a1NgkMy-cTl=~A3r*NToGZ?{
^41U#u(qa3iMAg;yv!dw)+6zAtzh7csfj6ubX^^PTF!c5uNH2FBVHJdl&j(oj06L|$l`A!Jw}%4=fvQLWZ-v*sGJcaZgx9+mmi3SA*~x4u&R1!i~IO?
9fDTmoZ5?W0nE(oNbrHV!lzP9e0i>|U@mwB`?WVoZ7Qwb^b46QXMy;$5h}ja%H`g4wqII)=A|Kq&44ephk*!LC(td-_eyB~-k@>t9Jo;-%p|a7DxUfF
a&#W1rkeS5+^-RHaZ4yCDkBGiwT#>tx-(Vn`;im5b!pFwF54UOg(nSN-PNJjQT@B4hcXYFq5r@vPqPK*n{eU;3u#6VqZCgTBA}uCrAV8GaJx_%vu-TP
Y!akB>6;1nadw!0(Pniz;u<93kY0y3=&utK{Wf+L4#S9V{<<s>;t~G+TpQePrVGWCP5ytz1}7MJ&%SJljMw|#U+BvkLmZ`f`Q$=LDJ$yoWUK}MjSB+u
JmrSK3fhR%U2|~TNjyVg&g!htNI1z^MDw6xOHSJ#I(@8dygPz--B=`PgP$TWM)rWPmH;>u+EfbNi3#-lrU)B(0cZtc`J~r1vJ=|!zahWM4X5#n?gaUn
#n{D^qVF0rbR)kGH_CHAI7x@mM27PJ(wqo00g(j-$0Lk@hqF>~$o;5)C$&HX78pty&&wF&COiU98tm|9XK2TjOe}?nKWSKCdVB#in?AT_Hh%h`;XYs5
(-LXOLJVnkzC2DtvZMk)J78ZIV~tobQMRN%644Pnai>~hosch1Tc7C4oBfs(oVvkf2$WA0yfKsa#>U~0fgBh1#ds2Mcd*IIX_>u9G~VhTBXY}(QSJYS
MjMoQ7UmX)zoYrD#GGr{CU_amk<A2+@29F6{Z7`o-6N8u?-j{!6Y#cL42IaqCO6u87wrWc)~ugQM*2n;m71h*>EcWi%CB}c1{nE*R?)VIZex0>+TE1i
c)-)Hh`#FA_>g*K3-oEfi`>OCf45^vxV%r!ISCOHNFjKs6ro3ykH3k6W>Q|gVNUMU0rjGCR*DrG54m2QY}yJA|37^xrWx1pR1bm-HLaA#1oOaMg-j(x
B~up7V1-1G)aF?2R#ky|ToaQ12F+w$+vf6c3^!<!EK7%DbwB<yZhM+kW?97j|H@XJ;MF88+#tI0BC>12*C5-pCT|fl?XFcENp;S$OHl#>Es{n{!IJ{h
#|vduA|Uw8cyxA4<N_%7Oia2NbHgBkk1)KyX*pO#n+oTB)fsD7LRv)m0`iL4PYfe^l#iRp=SsibLAQiNJHDY$JshebXOmo*(lSj)=+BJk$EWm4r&IhQ
Occ!L?*w^&p;)4dUPR~<xFWn{;E7)>`x9bs!)%D+)dA69kA&QzgMw(O_re<Rb5e7fMsnv3eePg-54=|0`evj%+`+%K)}~6-^=b=kzViUKdQdVvwgYUV
Z7Urg=@2Z~_rw0_+aT`Zxo8UQq8@klMx^2EBQVGfPxs=4z!@)b)GN!z5xUXP`!=+IEzp5hm77y$h}9Fpn`9bo*P<kZCEp%#ZOiY%jh|QHlcqAK+5G-Z
Mo@qDMuwkSr-lBz@PCjH=tTq8Ta1I78(7HD|DlI*ZX#mda(r-?`vN)xa$uLDf^@5z?-4*bEA7sKbq0=-enQ%&+65B90_3)rYZm>ljCfh8x3-c_?n?;^
7%)1V|4eWzcKLIh+Ok?+3<CQft<|!C?}%jqMtRxYos|RyR|MBrHBKcPO~0h73dw)haM|di(!(ALP4FgUvoy#vk~ME`5@)KrlF@SBSJRU^KEW$5nC*lR
3ER?Hy|@G&7ut|zd*sV<x;RNKRtR2--BJT^7}Hz%)izf#1h_CzaC&}=##4b5wfuRhASR8ZCtF6IE<UXeDB^!Ka=^9uLdJMMSX}tQ9iVMf^CRihN`8zn
LmOvbR%g!>-A1G}Y-zJ9R%KO&!ow_eZ^n*s2Bx3;ZH1MD2>^!8q}_Rkyd)?5(Lhy)er@*`W9&lJZ?bHyMYgG>nm)Kfg@)hZu4s#R`e@Ske~szP-O;i;
z}PMOvfPcX^Zpal;j~JmlNuCxjd-aW0+fl!G8PIm)7DPb!(0Bd@4mbo{V}OEgxVC`@MC#*8OkazmR|YCNUcyD;3{hcirk;4ggpl9Rg_#AaV|B|BS8<^
2zPTvza|y`2KkLHd)p~oII&cz0X51-=L?HKE)@L%CcS$P=amS4MmGj*A<B)<XB_cR0d|^Znc4h_XyBhT7e3j-C72A}=h8QyAb-umOjd17!(IW2f}@`d
wy>GVZCIyMNR-ZGt9!Gfpn%c9$*_H3t!03aiyxMPcS_O2y{d$^!W0~exJA_sc@Uo@Xs$kHp9bu6K1%sc%C0i-x8&)B^eK|rLBn8O43tNMW0I|8ISvue
SsymX!A_`iE!g<uh!{Gd=6AlwA#8S#VVH46m$W?B|E6lzs(#5k(a|r(_DuW4VKt4i`Vi0Bch|M%ZKw7fMDR0WS4@*Z_H;xlL`uG-XkM*@La}02p2bb)
c7?T@-S5B`7qz93E<gQNDT5orz9^p^qfHOS9V$I6l5<@6GhmGlWUB|)dF)=d?S5iAnoZMPM8=$F?%+#}Z{%e(nK1Ay=6jV_CJu=1-WS-!N2ppLDNa;Q
y$OUyNct>sA{wihC$@k8lBJI1qCt9{oYth_{rP@m`7I-aH2OtVDaIc2nw~(=EkK{XzMf;vh`yOJw@*T&tjTy{S}1pd^_{ncXfUL{f=)ON98eV5UC~k0
Dvhtri=75(oC4;OOnb-0Kr%}a&hdgmA{>rd!ab*8VycRwRed3(4@z1L1QtN-ff8=6DkbR}4JMNP6>gbHAWwdSjZG9~l@@8B@nCg%x5@iFXS=7Dh$#Yi
FW)#@WMpf<ms-TvU_<oh`->~GG;(7NH<+7elQ+)kUTSn$3*$G>3AxM^vFYOWLq{|L<M{NG{{>ezCMG5lAQcYefMM^tF{Y(8N)igHxZ|HHx6RE*cvbx(
ncshPFbT_jRqYS<zHg?S<6It)SaKo@2ww2Zp{6}FrJZ)D!eK2*!YlS!7$b?HyUC|;UG7O?bk&&@+ASdnSD7Yp+K<@@TOE45$^r8;I4~_FOn3JsALd;W
zP$ZMj@?}l6Go2=*+OvpEBTPA!@|=|bUOCc$P<F_`{znPi^yS4p+a@MAhYt76dDg|y%@BZq7^)k$s|7eGl&V$mB1vpi_e4Fh+e{P`JXam-``qYv&Lj8
66cmy%rHJJ1$H@Qt<N3KHKfW5xWE3RZ2(Y=Fdzd-=A33sB->BT==AcQC_rN+(U~ueuoKXLv!YVY)ivz(9}L@0^7GBRldz9RX<RvncijhpDvOE}jMGm4
;o806oNh)+Z<SDNrR}=zO}HwdR*KU5F1hJ|UpAO&DlOY=YCl8$lm*shzD;q@bGtF`!D5`841ok<8~9HQ221MuNoSI#rkwJ>k~Ghmt&+9nhXN;cb78}X
ict;Vv#-!t5?nS->}rB2c*tp}ZIG$W9TM5e)&NSuSx0J8IVLBJkF1h@S>4*}1LeTIlArsH)1ZOflxOkSDRp;Bal9~|03mQ1BzG@_AiA6@ZQ8*~$`{2*
il<!e$FjaIL7Z5%AesF>Jp1yP(-m&WkT08WF$RkAEwMRyFeIMm&9lAB6hO^#%$BT{_Nr)1I+pgN3zgS^+RC77T>WjeEC)isnybZ<&#~jH81LI4WEm{Z
yPi<p0Q3A(co%r`Dhw#F>xhn~gx0t~xD)3DaEUFc!tnF^tvHe0i!3`XNXbYvKg~2JLPTr6ETV}9gyN!s8}#MY-oY$$%4JMOu)BkV^GdkjW53cGf!$OL
btvA92dF%S!pX`uI(Jz7fFKAb=F~p6vCQw~-={PHK<v>q7$r<BtP$F6NF_^9)Dfj^vY`RRGY1n$F<1}BvWA6WxXzJ|C2ZH1JFzqDF|l=Adl0o)K{hv6
)l@8p!_9X3>T^s4vka(iHOI{SUf?$*zuyCBWo<BW%+N0G>T*QtssQ&(ipix`K3@P}G$3m#Hf$wj&d_euB}hCzW+`}#0+P`SjQ0iYzg=rh?y~-+U7vq=
hk>Q6YuJ8<un&yQ&I~(OvHATn#PZ=$FDV$>kgq*N?KUXte<8)z8v9;L^6{6d{8W^rGOJN4BRbQ%yXY-X!s>TydZqpg1;T}~uv4eGi(J037~t8+MQHog
v{i3V$;<KuF*Dc#x}aCuS%q?q<r4wgaz}+k(n;rT>&jk3r5k4&l3MXP7%nP`v_v!FD5TOzbB_0kL&G>a0jNQCQ2u!K0yAZX)WW>I+tu3<Ll}nEn1vXk
M<nfc`D;joRCeAZ<*fuq-8q%jV!PaOd{X}5%AABxY3QW(0c?*jOmege$*8<{0<rs{>-XzF$IW?_>^ONPtc&=F!$IdbY08*A7XzU&4jEaAFyHX=Uhjo-
1EL++NKk$Azm!*GEX$%n*8!r006o)o0d;)7&109-gzFvW9eYFItjK_F9Fct*<e?0*An+Ybu%`;jgBAK~F?I|Xv-qq}bUXu_KGEQK;5X#e-^}u6>Opn;
0fbCd{6h=Rtx_jg7WlU=K1|hu@uKKy2O0)}6n1~JApX;D$v<?4)>5V;XvY-YBfKZCke!Ji$@KdQ!oC4ona=#tfxvCeb@fOqBf;0%IV<)Nt_K9f07)0G
DK{}Wmsh&I2<B2SqdtFxg*M&LP1362(Z&K{C?!F>O6aNJuI{YnRf3}O7Nm+|Gi9DHMe^cLYTAR^^RhOeb_{~nPdA}9Xgns9wOaD5d-6u<A{Royp=3A8
v}`9KXA7tI7RrCnUPEK~m;9ey9T5S32z3ndhxYgzisB!&MwK|e2!ZzZOT}%1?$_?|Fg?*@RO&8q9ayY?oDn{BFQ@j4LJT{B1qYKTci#a;V{6Mh9@^Y3
n5b^R!-7P9bt;#qhAlgC6GoN!Z~$q^3nhW^)xJ)XR#;}nfjocP11cq-U}F{Gs<`7-L572%hE%GA(dt~j6Nd}!Zi9(%5e3LvBaLoHW3ezB4m%8%aQA^T
Qd6-allUVOgWrL$wGE|`=3G5fH+JK8y&;eNC=d2&eNqv}Y`6KpdT8}odYe?EZy7E$)bCc!K?q2UP!&6bp;9egSj2fU39+J*FIg>$H>!ksO%4yb#~We?
U{z{>@rPTeLc?cpzi)4!)a?f$(5M42B2g2cp53wt7yOWE=-04I5kXd)K>ds;p7nEJlliILhph{q4t}XAg~$A!aFSw0WQJ2s?DVbo58yNS!Tk_K7)wmU
pzVE^O*)Kozt83p-V^m0H_{k@U1Mg5=4wE>hc59fe7VlD0hqpYClZuJ4G+T@$Jw!zutCYEIuU>q#^+~pB$^9~o~;D-2;a_6`t({!l{-bYkfcd{@r&Jw
-UM8{4bXwSv43)mMJ1y~&<X)lWA+k4ONjsWVKNd4RjGqJuzT~!>9~&2%IqbJjU@uoMHy6gOh;&3(=|WEY4&Ibw|K~?MvRFrCPJpaRwO$+)TT9rGpYm9
%RJfP&***z{hi*;t8NTlhUeVF!8$#Fh1_X>!S~X6(CreKCYtNM>b6fJ`nWJX;zLe&4+4**?VSl4=VB9_sJ?~P=KPCqHxO1=0wS*_<WL2vx^HdMtaL;d
AfWVTYU2t0`hwk{1UjcF`_mDnloZlQf7^f7n=<uE;%r|bw?^1#>7G4qI=6ag07AX8Do9VZLU*8@n7x=HMj63@J|{_iJPT(^%=GkK2Y$R)4T=k16x(e^
q@3%4x+|nG4>3DD9Vf@JEbQ;Uv6w0)B38~jtaMQ%)Fa|0KlRUc>Zt|j4jr3y95UF>vj<Y!`fL?~M{C%cY{W96d+}5xH?YbMs%rRPA4VS|aKExMiS{2e
wN4`8Q;c=D_5mB=12b04pNH6aIO5Hq3k!=2LuZFIn20p=UiCKDbit8MQlb{A)Lo9-TU@l^4=o%s;nH?*Y9`5G3gT&IO&Ho5@i9d^ooF#oq`jVN4zqhv
fny^W6OXjpr$s#lvm6k@PBt$&kz<ElKdC<aGCXehIJ-f57SGb!Z~-%GYcA>DiqhG}3PEmHWNi%N+;^I;U9fPPh!eEsmbHO+N41%1t_a9Svd$IQRpRz|
hc57KZ+$z-rbEqV(Uv_=$Om_%R%fNocBOLw>2bEE_BG&qt0OZpjgG6hQDJ>L$1v@d0E@_`%>Rcuyk^RMm!REEOoUg2Aq)Pnb3;(rAz08B8=#W_dc1wl
Z%9fC;<C{xv0aZEaHuui@7oHG_TjJBr1VCzePb!%%!iM!CW*y6X#U%rNo^^RqcY#uGulGvLqnMuqQPR1W0?9ne?gEWsmr5bsdr`)N9vw!$JB#1cg6{D
;Z!Q9v+`5sQz6H^CPb@E96a%zRQ&4*4xP@~9*^c(H-~krIB>x};GAh6<aw#oklwZYX*?Uv>&GSKg;EktWQaq`C&6bXkK;3ofY3RPdez?}y^Hn0q5R0$
SNEkkr2`v?Lv*^df4l5Gld4>Hr&7YMMioH=jA92YBsnh{;Z4P3lN{@`JI&&Z(llg-SCc@){M4RUPs;W?&$<;ztR0iVF&~Le5-x^`D^k-;%W?qZ9{XeD
>zR8wAi?Jm=d6ermsqZS;1pf_X9O=;T0KUGFIP|Z`9)-QZxUsI7Ikf6F?06($PH>~Efog`%o<I~fYVa6Q8ZzdtA`m<*{-k|s5&)BHru$HBGSyD`G!h_
*N@^cKslk&oE8Ri#OsE2RJ2`v!g(W^tI>@2w8T~2Hk09#=@l(w<&|Md5`20!Av*4_@hlRiE(Iv8hfh`Dcj(FAC#Oe(Sil)7u=N*y%@?Ny7BfJ2wE@^#
f;}+J#v!$pr18E#yioZ;mH7Gd3N5Gwd~!Dxi@=HpGG!sbt53;JR9i12@u%uiPE~S}8aH=MCeVmDhye&dS2*6Bz)TF{qF49r35xt%t3&8KGzM|ofbQ$g
chQWF?g)D{TWdALzwHaW*A7FbkGvG<Ld}$bC0(?&IYs?3pxoE(<IV@w`Ted4NuaaFo`lsbx7+Sj0mAyX`d^DrmS{|HU?I6lDXKt8$LS4Lh+E&3>eBFL
pK41c+jvr1B-Lc&j^F^{&P=mZlcZx-zqVb<25EL6=#1Qgwx)`9qee2rmtV`!yaB*mLM0vt&?SBdZ*V!J1{PWmZcv54Ku?554>l2m1H?~kV;Sx{^~C|C
Zw)(EvdPCnVU{P;swJ)8dj>p-3z=66qj;Du8yGntFvndVa&m^pr(TK>O|E_^5TWn6J%ncfh;KX`hP*xUs0Mjn*KO*5yW!$ox}V4!N1P*X4|@@mj6ljj
pb`*1S{qV&ramQZMsXXw1v3$o4u~?5-l6l2812k(Mss7lEu?74o5}Mj{TK^hK2!RI(&)Pt%*TnRZ=UPai!akW#n|K01tj>>jH(99H<!xY^*Yr;yH;=i
?CSRI64_AoxcDw-mOQ)o{W1NEobu#;lz&x4rx4vVa2=yryK|m;BYh21o9t=M4vcIHfRa~mUt!7?LnmGBhR5UtVK}>307^Zd;C45nx2wo3lzaw?5$zvT
{3g(bS*g0}LE&d$<R;aSthym4PJ&dC;w=|XnS7AZb|^L?`!Hv<dZXaPzr^O90+4i+l2z_HWM!7{NRK-l^Vg`9An+pKHTIBXmdQ0nhh_Bw|9_@chwEwB
fx@M(;{DZ>JX7CvU$VR|-zPDvSX{D1c!?GUyIu4k-smPI2|M>E7(|UuReho%*4UAj(=hi<szZG4gFiNEp~_nswLH%LTzl3oiIx4IZyCzH8RA2*U-(hF
&YG<bL40qje%yf*^h1)!oltZ}JS7y?Yas`tyVDMqk?G2G-f%zSuh`QUGuG+~y{+2#8?P<C*Y31dSM73>@%Nw+4_Uw@6X661or=outv2eTl=c;Uxsifn
a(SW8sl{p4fyAq|B3?dxpMtvSI~$a{`i|w{kQT(dItUSV#v{;V(c50bPQ)H^`D>Vh-E4`5fz53&E?r9qEdExUiNNKjR|UxWxWlUm$!{@+k`8V+Vos4}
x5`!k5#!k1fASx~!=ndZ`>CS_Pf|Rq_9-tM$Mu&JM!oO2x)c5%U#SMjW~}-~GE_MHa$qX>$}B|<J$SWOV7v~ud?QD$e<)_elB5@0E>jGg&3081cFs#n
CJHQw7S#P*|2MIzX_?3#^XmyV{aCNi`4Ncb0kBcc<rG+#J%s+bA9sP*epN;>!KLJ69rSKZ>(`oxiQkQ+E1w(#YBmLH=UA=M`FN3RJAX2LjG9yT&kVv{
WQ6|$y7%6LDl(<7(%KB-OkfR>45JevdE8@!B;*zd?bLGjiN>Gi?|R2+;p3TS$M+7bkNv!t0IML+D9cgYQ3ebBN4sH15K@j@h>}eMm?l>^B?1Al%nZ6P
yATVIEfMrim36W?{yxVZfr+eA;yLp-rk3N#M<5*ru)mz&IBi9!S04|-5}_f7vYcS6pJvZ|evuaU5-g9_Hf}PA>02nbH+grn1JyJ}2>QlotzGrH_TZc`
lG8N(t15&rK0#<j;xOM#UyxEtLr%eI*mZCRj^?wzZ6~m46f4oF1#`oe==jnjB;zjrEOZ#~VR>x`Ck)#O_O|tHBLhtXF%llF4+aNBBUct6@19JxA-A?Y
7WtHfLUyimOC4`NgicZ+K4g74bl<%?G3Isra`<`Tqbs5yTs=v?VYI1PC}Wx`4$ZT#3^n@LuDMiPH#vpc&QT38&NPC@y7ALeLI_V8Ln|CxP~a@WPqbQE
^I4TWulX_>RtTeADQ}vJFbd<;M&@2*yrm>|Epg`rdq=cU-t%Ub)`6gCYd*aYOH$)u^HR=Re#suu#`et%(G&JMD09&k(!%?fP6D)<OtcD<`&@3Q;o)U9
nhGKmGYH*tx;?qvdMA=Ucc!N*184|*eO`g3k=rmm2+pHY?lj$(K`7fcjPq2kSXlr>qGXt$m#7NI#o7JvJ~)_4;EIlMQYfLC8N-M6WGq$;m`_^#r@5;7
`W7cYzgrsE>qDq<%6&fb@7_8CTdwvx9L=@RKT(qc`wnc_-vce2cjc~GC(bBB3}>ccE`Us(^@17x`!kt+WwT%5<|=kg$j0N(IdfJSUE~PTB-n=)dJ^dK
*+WtaT;A0Re3$t|ls^;1N#>pXa`#tIQFL5sQ!YDnr>Kol%w<0mqS2zV=3M1dy5Nxv4LV@%($!NEzM@6GX+~iGLN#b(N8zyYF&n!Tak39<-=S)CD)qB_
J}zc>$_tx57F>D?7s7oDhVOI2gGC+8n38y~PVr4Rk9Wyuy(?fAq8p5U2+sZoCwHC^pz_5}IAj@#=ss#3?42Fjqm1D(|2+4FjF-kelN5emvf=8KKHx1H
c+cYz>l!TB$t`$8X#KK8D4+9WsoOK$2iw_G;Pz0s{2Mg?4i2WQYA!Rw7p&EZD6TA=7e{cOD|tO%<8(Bh;*ZAdrs;t|BK;3~#Q$b}>qJrYA50sgQra+0
H^E(_3^{;+n3@xed)A5v*1c&S*cS@mx@MXp;1x4~sX0KihN=Tp7O^f5VQ?e6b>7)q+q^6_Bc(~S7p1V+j?Ot=SS>rzd2HGOiRrN2iO4H*Ac;-#r*<v4
yQ|$r>B7(ZQ^2@B=z$r|QB}`7T;xd+Qn=tkS-!4RuN4DC*3`A)^JHW8v3PwUFB<R3I-}*HXJ+IoS;&6pyK$!#IVqrTr94(hrA0y!l>UQrtwU^EIu(C)
b-<}nP8+{1we`9^S(=e;LN~ISzO}~50_Wa9$@FV5TSXPM?(|1QrrN@prgMDin9sIFvPxZHi#fI=aLHzv+C3!xHr;beFbDf~{Y#e|2^X4W$t+xYngsIT
$w&DV&30zqHnXUwDWwnfYCh%bM+^2%!c<iWwqka*U((a7IUC`mDQ1+?7Io*#_^SZ%CJNQpD_F!V!iuc}nyv=D?k{QSYJ7U0FHT?;1{@W^V&90r29Y%z
WIs%$IZ<%U=ekZCk=`<CQ13Mv-3Jr)UzKF|gTjyJf@hDSX>lyM*ld=lv2G4Ejt_ck{k?-9>j`n0FKOuyR(3=!4~IUi<5+b@o?+WOh}aZUGmZe3u2XzO
-gI9m{d(OBjxuFkb6KJ<|Jz<3BT*~WhLQ9Mq|e&x24n!+BHzS=_0Apr+;uG+d-bIs!LjqhwP|agX(Yu`@k&x$B7&hry|=k89#ZaNE$q8dS&!9o*x2QO
R$6%AH|$}%s(#c;EhFRPbs>bSQmLR92M9MUm%u7;Ln%?h=4mWuJF*qD7i~jrX+8~&Og{q|KOMC}qlJr^dy3ofQ=ry6v?nx^bfiKxy|V_&P5Rk4dfYR_
bbh=a-z;%WQjRh*`<ZfqBmSgSb(ZdKH(fr{Y20t|gKalP=GJSmD;r1QDVip67)dswgXS53dF-3eTd{rP>AqSRs_4DnDekpsD^s%QzupoK<ji8x2Olwb
qbN|O??8CG!Uw*VEJGE@I}O@>OdO}UTD8I`HKN(D5*VNlRF3KP^Iszrc>u>dsF77lvLgW%zQ^!A5!kfROiAz*_!yH3=T<fR6pcxt<^uB7@Q#jrQWiko
ZC#rY^vd|bXyJh-?S%`J-!?6Ilga>?3NBS+|Mt}aR2=M;S(51+gd>A-7IN$$R?`i62e^xXa(ZLchD)&xSOM&fx)VY3%YTg7ic6Oxvp}m|czX3o_|n}r
smXr~%~aw33msS*Vtb(!r<jbk*7#%NH+y2n7BsavB1BR*2~VX#%M)IVZkK+xmwJL5XL(A(I-bNi-298wR!(cI@qe$?!cBs+Y$D74%1Rau4i!}d5`PK%
+8bk?0>Nv;b*e0r5vK6jKO`azQ<F+woz>TCxg^}bcNf&DXn5X?f4KR*O!U?~IcrzljJU2R2Txlszk6xS*nX44xKb2QgrOSSvi`v`E<0f=GOV{lN<-Xr
TP(iy9+4(%&1<vgq$N~-jhiBbz7^1G>6jVP%{c9>5#<^pKgGKZ8qkxw)O^~#_j{?_-u!Gd`?Dn>F--pGllf-*3tO$72OW!Z33W5a(x6^(PE|A_M6iBH
vyMF{j<8cL2@&nXuwJ?i?(B)v>@Z9IpK}E0og$@NV(SV~&O5~Uw{nX8na>H;O7DvuWr_IMC{y=Xidw*CVu5)ro5L63fA<r{<jYPI-(^php{!zmA4P#%
({$4<MD3XkVESPS)Al@>Ock4HbJSzb%NTnN(wU`eS>)e$KzFDxqm;f|)GP71q`aIG<WZS}|B1-dCK@QQw{vp{)9ewLFbpf2a-_-4X@MsDp1Cl>jGIs7
d+j2U&E|=5@&2Z)Br<+==Bzn{yH;q2*fl|1T|u<2hlAi=6C!oh7xq!xi)@F}YYX0(#P}J7irCIE{qgL!{QUmiR7XQ2Q&=eHkC~!pkv8Jb#By(V=w(1F
-1@l6E3g>$r$i%PR3Po4Z}(%<ex=1tnN(c-VUr+pd~aWot965o4PSooZk2DJyu?mXxb)o-{z<J$Ioa#lk;h&d@D7(6`!U=a;g)H}1bW1501|{-2eILn
YDe~+Y;G5yuwk?kQ+24FqrH?S+uuCSq7wa6ldga8>&OLo+q)hRoG!RwE%+4l(0z*ng0-oX%Gr$~h6VnWAcV3<fjtAYbxF-ay2Z-!MsY?j#C@P4vZCFQ
f+*e*)#N6oX0rU5ASj9Zoyik9{}>+t=8{91@zka1+thp9YfhyXENbEG!{h@%Xctt*vpCv3<Hl0F5YcijwWT}(4HfSz(4l_ZGe|A7+DaHoj)rhuMJEV&
Yrv((HbqQnrr2q~rRnOabv{Y%;0|}KHvJk^_v6G$-3Y6gD#?J9B-?(}F7$;3IfX%6<vHtgzmHgG5spwVgzLd<g`7y46}JQmJw$};eH$*t*_AaBG|H0P
e=_^aN^R=w=doS1biXFWd*-Z=Z2H-W4D+-RMvDXeQw10<r>$1#1b3&df;Ln5jzReK92~U$hWJ&a$B4C&U*P4QFs{UzWJZXWz<2nT_X4EQoJYTa%EuE2
oCO>ZM{dZg%&Q#(HWu+P+K9wHrx7W5!+Vqg+!ht&Y`TT2dl^Z@$xo&_Sb0r(p24EyKro^Kp!@Yx&<44r+UCY&eb!TJj=S>z*-*0Pg4S9OB9HJxm;f)B
DlwleY|TD{k6}0F1ziEkpmQm{G5_;@NAAkP6h~Prpk;!!I@l9VvrFS)a<ShO%p*t(m1>F=6=Vf;j~(epM!3Pg;Ftj->=!3%9kf9m3n0m-wT2VCHj|dc
(#wBaiKKctEsm~>K-*Z@B7Ooj!zhsc442sg?ZuWm3fHxa+9MHeOO}uJXqOE&tyPlfNLy2+m{-!Gb7(sGYe^}oG^0$Jv5dkHpn$8(!YrIaHt4?5;uxX`
i-Z2`L=hmdcRF+&^~i_hMz`3T*_vDSyx7I^`lfN{=Q}WT7^Ns^NO30cYbXV2wN|eLoad-BVf^q2^{T_6Y74FhjZAQi$fJID#&^!I<7e*wI|EN|M});f
f$U@?tVTo#f;MH@0$%{iCc@`tWFs0=B*lm$NG%6<JpK<^x4B4FfnB{}4Zu7~k&ug>w3v%+>ji_4RXE<%Db(d!`q+2<J*v5hnjut5vzT5CSxNlHzcO`w
&Iy|!B!3>1?c?Ko=K!NHXrescWu6J|_Qx2HvPk096lo=V4W(`sr7FeLIpbn^qAI`SX&((|CGUGN-#-4sk|BLd-WCrJHxS=pO8WBX^QkM4i(K)t@6<DY
mRr&ECik38gHgaTy4%aa5j|_{p14jHd<HegVSePQL?VJ?nM#^-=eyQ}|3uc<FiM)tgq6v$od?eZdI<dHAKSsd6W6<cTh(}8H4hc%6mS_IwPx~SXS$#T
9;f#;_(ZB?ZmXx=VA8>~KU-1+P2cm5QZj798!ZUWUk9V0l)qsiE?ji5Ok5U-fO5(xVvv}*S383-H_d!}t^e_`?8{fbGvhyy_Sg@drz*Vb2@)cfS4Ch`
NvPcoCRNq9C>Vi!+U48Y`$?3BCI$G&b&qRWSwm>0kc10|96s@r?h$^XAqrKCP)X<AVe1Gmp7}5~>p#uPHib_BU9kmy1}=zF?edT-Jq&?}UstL>z+^>d
{J5r?ElyOb_3i^(b}&({ezP^c9OrmAO(P9}#1HdD0yH%Y0`mg#z?T8~bS{$`1yRy+l<K-r*NARql%fdZ&Vkn7m{royw%Y=zTid=>(Aq#z0x7;9=<s0n
aB@qE{zvB3n?QcEBKL-}16(6D2c7Ylyt`pQD(49AV%qn<7((CH@o@T41D=`*mzwbdPX^+;hHiGThNJp9mL}Z-|MpE!OjTEXE%CfyVbXBDSI=6w9)*59
A~@64!oR6N7cQ}n4b2C-S!6S=0->(2c9Y<2l5@Ryu=5Yv@lak~mljVVv#|@$ZPF{;ve(kTkj9nXDzQbMy@KG0xy)($?dkl`!s>1=oheZuB{cjr*v50H
09%S`2BVEUFgbEx$%)Uka*gV{h>^>Dn7}B6drt5@-;K9!HSy*3#-pf{8R{udJb=AxCnv8?l}i1XR#!p2D}`UV7gEk(Y=1*@x#t14XOTZ#S19K0zr*K`
X6MSpM0HU`awns7-Le~*Z+&J>j*s)FEw+Uc72dXksqPBLat~~|!Bwkb{t7f+gf&7uh^Ykb*{Ym;jYMVpR0qehUe8W7Zcy#KH(8nQb>Q0h3-&mly9CIC
92RZ$bey&GyoG<lyC?_o9?!9OA=Z0(GR#-G0m*#b#SkVNd!c|HpSHB(mznWeeDP4cm5sO%S{8!ndiM}Mb?<X+WgUMa6*Y0Z90mI`+sARtryA0S(pyU!
hph9qwb;A{qKw7rjU7o#3(Ur>`>;iwE5Em@9z#E#r9_Isn&h8X2IyLn%~@#t*_-=ffeLcL{JyfMSdm*-JMb3^H!F0RbY;o#hFbL5fg=?TmA;j;!uc}5
_xaz=gKgWI!Y5DUh1FpVld&G<yOH*U+&CL08e>;LW)<eaOO<@7(!8SY-ko)x)Biumas0VTVUJ=xE9c87e{W-Y{jPVRonT)Qr6VK9H~3f-g`|-OJL}*F
Gf9l=gzl?VfHeX_GtVn1Hk#yR3GecQTyoh+1>^nX9*5}=#W&?v!LTn(d-p()?Zhrrb#4#Z;ceXgPMQ)~>K8rGQP4Y_KD8IBo4SWY>sDT^hM)>j9j1_$
{7ioZ2o>l~?_dNl{|h-;kSly~r@)TXa@yOJI1%BMwwh4Q!m6z=VM#)634eXfPH3v8tdUktEl4Za3VLddGGUn|JE>`&-%4|u#kFsMhU+L@$hZ3oUf(D|
K1fiQ<h`~Al?x~<yrnbhMCUdF{|sqm>dWd0Ak<%UP;|4>E{-BxUoH!r-e>)<x5l^DEF>4?vFs&&iSD@$d6%HUx}ZM`g#t}7cyuWctnn(4sqaR&s(LRX
g7MKNndS-)`20?jLs+7Qa_?djkzv61aq8{RfAxx`mwzN8v8P4Q<r~`oW@M>XAuyX;F$YX&Gt4xHwO=bof~G4`dy4j_PaA>W33Z_u(aGK)8mRo3<@)3w
4V16%Bw~dodE1E;vd(PuZXJav%u;1W90wbMS2b|JOG8PudP;n|fXSAW8?rp{6W^I&;S%5r9}FMhnmd;G=vIJGiFmcf!gZA+_m0Xu!FDdC%B3SCJvAlT
x13E(yyUeYz<xJ*fu4Zzv#QC_@kbQVD(H)_Kf#l#?h&?o{Y_?$3Q9&u)BV6<Radek3|g||I1?lakz{#|%z#ypE*`x0MhAA}=4^+A5B0FI*(wgE=D3R>
Q=kn#iyF6CM(9Dv#LCrY5n@1LwZXX>z)jLNXvkWY=i<wOQiLV*Sr*O1DU#(HPRC{qtd-z@<iQBjBd|l(DTM{A&-pW<rO$GCmvj}&&Wy^_>A#;33$Q}v
gMAei2dl=#|HF<*aL%?h@#xJny#Jyl(jyGx7cv9GM(iAM@_s?7Bb;kp)^n<tD4tQw4-GKIB<>*z?H^j*`d-C>{1|}qRpkG9%RhYX9;}Dlti*~;dOMi-
4seeoHFsX4S(oYWDb{A0<w{YGix!0qgO?oQI5>g4f>X_1t7<s5gZMKM82aml%D}0UQ1?5DQSe7y{nC_RE(%PyAddy^@2nZgYpA#VDemx+;3FAgx4hq8
(YEr11MaO)oAzV*J`&HG&0cpk*!IkUu1S-Nbzy$jZMBS|TU0xyPO4lhac%n1pj_eLQ0DYKuY91m=BR6+`SHDQyYP9)XudUX)P*C^$${w9>>YAvMqGbH
rgak>_&Pq9O^)7Mes((9;_a{zW%rvP=wn^H24*vE@#<&+J*dHgunU#8&#ODSdKvvA7a!Z5EUxozLQbPn{GCa%6$Iw|Y_d$FPdpxXDa5#3iz)JVEGQBZ
#qG3SRm^j+d2yc+su0N$hh|u_1-0+7O11VcvGh#@z(M9?pMlvIl7yea7(tVYm_^2<R@|t|$=<59J-M&H?|6DH(9OoBm;HCj`JBk%3}aaG{8>(=7KE7?
KT!M&az|N&C|FQIdljU~4|$_vYOM|eM`jDvsnCxFv4?bNbrf^Zi9A}0P6V0ZmQz1M{T}bn6cz<~pHO=5!b?xbr&ZCQ1Q*}|*e68R$taiOY<gc!oRaSy
YRj`^nsFp>#J=`S_&LCXO%b#aO~|>b7rXEVF*3AGQ)%K+79?3xZn>YfB7`d?eI;Gb<+^gd40w|p?M#Y-3$3q|5M$4gM1cs&D`vy#8_KWC3pqT|ga(A;
+o4as9b1+Vr2)qEQw3&biBk{7H|67|A~}V!%)PQ8LJ?!4<lDZXy4GMMW@bD+)-mHi&AzUdPIbELJPvLE+gU4^bhq@xx{Pw<&7nA4dmF0)U#5^9NT)_U
U%2lNVWlyqUuZs}tPfm|U=-k!(@nnFo@ppd<9IJ|iv?f^^SD{TO}+pSQ4lSjS_FBoz-Gf2lah*16(&*5Y#VyOnnF&nml2$)4)WT<CNtl~dX%ng1Tq%B
qqjrFBJnnVr5Ja3r}<3ob)AG#UmU(s>V<roMPEfe@b%;8`KpM@w9|c7o6yKYw&smc`)x_D67?JYPp-;YKJsI}R&be_a<%O+<^{669FU%JdE-aQ5k&aV
nG_660h+BI`O^UX#^1h^pJ#p?ghT}p>1I&xjNf-KjT)%u;H3QJ7J37hOLqzXII1Ixg0)%AZS@`g_7E1T2xfjOyYiZ(QzT&W?YFRyS;`=YS@&6R?<&I%
Dr|UQu2$%C>=5d)(v)dogJHAwI#`A2DGY}OYB3kzcTph3(YhV#=kLD7WR@3H85x<Z&6=aPtdxeDFfwOL6DAKiJn#fbucv4nLKjwLldCl*&NJS)W#h#P
82T%c3U?e`r`&P6CxqF#;XVNU2|;jCvd9{{BKZcfJ@q%F=_f18hvR^YDtH*uW4I+cU;$1m-4#o6Z1i40kca~JlmvQG^E}QC{*5?rV?>#N2vwgKdYQz;
Sme`M%aIABY}tK(r_DvaiB&t)U@DU=4U(@QQo&0-HOf6WZK_giq>7{4gzp&9t!bDMXT94+IEpUIN;>NhOM9naj@Q>W0H#u+pO)1oIFfHwF1S`$bQ4+W
Cwqjc-8)5`tM*eb`?8=74YW%viT<<8<hs*S<^J>2MP5;ew0)Pb4PH50mX}^!qwmk{i`gTIZ$n?dEkIBTd4v#l11q*{>ktHOIUMzk&?yPFNw9bm^>r2(
Do&VbMYVlG9ot+Ozh-D0rEM<9e&=IU?pCIj(P&mNv8Sx`B-7*tMweC&CXHQ2t7#mxCeVG|rn-ABYwaxlzvG0^Hf6{Dh)rjVGB8Q8?R?d&$<mX*1{Z?a
5J;l?>~oNDa`co6Z|dXsc4PN1MF*~qOBBdP5csY79f-{ko$vD9mg>F-m|;H&^Cl_AbpEpp&I^u?%m}p3CNfxKF_04d(bg5$Yq)3mjy2L|Lmr-imPGu|
qYazz5Ize57?X2>%A0;r6m~3CL}@RFS-s2I5T77(4?CLm5k5m9%xtdY`+5Ak=TI6=919bih12=@^=*arzgm(of6lfZl6Vrc`4jH<Y$_NcEbUNqO_V^_
1gtDdFp6N9odWmSB~MPNFmpK{%-rX_EL4a^_t}IAGJE8he8D_O6xkM91@_e)Szj%E{33Q#nepZF59_yfOpbq<I09G<DE!0qaNR8}sq-tZou==ufOHhM
4;=$i><IZf;XR{ExOV&WU?Qiww1TggqUuJ@AQb}B*&N50j9&`JG*q@QYQ@21HIeN?+-3odFCe`QLFxeVI}so{{Q<Nlz}9DLr&IpE4`!An2>G`{b-&T6
UHzM7c0r`i`@w&Dau*+d5hFA8V?l6l(xt3ls6K+1@`I5a=A)uhKK|=nU=~dsHQ@!D!p6p(;2j2+`Y~ark*3Z%mI&;=7*1`fQD2L;+9D&Nh`3fL6_rY^
r&0iaY&m|Bmm$%@FBZDKGttBOY1%C=B$A@s*5O1N%kVt<kQDE^O(;(besrGSBVU%38lC=tB(^-~4)Nl5%>T_d^;dG~R{fPR)RJqwyhS|@J^B7rDmm6f
_&~Zdmu&L189L2mB=RozMN*BA=iXznKM=DLQS>uG{EzcIM0g^=f7pd^0;r*M7;LK3P+9pD&mgxE@KFv>g|#dVT-rM)I-QB%;Y(i^uRkCn$N)8PIzCrj
rzfO@A%S_VJkye9d(X0~{HQuel^PHb2&*sKXb(mCGUiXIdaNIy2>IvA=)Zt*YR>s_<{Um-&>c|<R|0}~(=k<KCZi~(zNVC8Fi5tIG{(QC(pSE85i$hG
W*mmw8O3#hMpIZjJSD!HqpP%mNumk7%ua<-G!CA7lM2&&g)Rsp9fA&Bty{<d?1^($48kpX&@zN#UIusD6)lgYAPlsiMO^X<n(8F$h(}7LO3YcyX7??~
#sKv2pfZU1|L~Uyf<W(R;4i4beX@3AAqba=;OA)V0J`*T7}wjLbNusr0u$@k5MJwcHtsA=>crM{2xm9F7nY#?-Y_0!z_T!z0ShzL-P%N5wlC)UbaaXT
b}^ec>V-i5;LbI3k5Ww{9TkNoa)R!V8XFYp=IAU*Y!Y1{X?Dvl=KA!le%_2A5|C}3MwH-ImIN^6>|j{}#h&05d5?X_OoS-zkE+su8~jSx);&)cHxRV@
R9j~)dd3}0mY?)OyI0ud=TO^5G4`a;G!4#C!$edZp$AQ>eG=?7JpmMf1(o>iv?!0=2MF*BEuK^FGxqOOY9Dg3@3V^ypnGsq@k4Kt?9AmQ$}^celRDb9
e;c;>Uv?#iRXKV}?&(ID&euI7^{3rc@s>qOIiK(SXZ#UB2Wc>tzp!n;r$&E<%8v6?qjy3%$=u@y-s%uHDQ$tB8(-eaGCOa)2B$EQ8wV425z3k>XBkm=
!;tp;_DI;vDX65}`9C|uH$>$2OavVn!b;&(l3~;wMl_NOJTPS<=o3E-o+Nu_+Z{5BJmB3YiH%D%Z6Z$uEOry8K6tFs*d8n(IXVF%0JBfqSqvL-;M<g)
F<7lTY3ZP^$2=6L(W@fV(PLhiC1dJ0sh@`$mY;o2>+0OE1(Vsr6&P08)%5~Rm3g&Qb2r$wEh<+-c}=f=$|;(5J{cfBrNb+AUU*9!=>*S51$`eEav-#n
Pyw-2OZ}Gc#(}CYx#P#2Ht45zVLA%4?Z)&9SM`U1kwc@)hbcTqe?n~a4>ZJa{x*2{NnlI|SoB^uo>6OoE?nZLIfe$P1<*(B>a|QVmn*Ee?i!_@dhxy}
KA~H|D?Ir|ZnxlgT{nY@u<K(*9WlUz#X)PQLV7cug4;ea;yi|De8{$-B95{pTD?Mlri|$8gcUv9;!I!bQ=*g8pTJ$H*4^-S^|F4(*HDP%GDY<aqQ4TY
FX=iaP|Uvry0u1E;+1p#|CCMInJZ`j4kK?Xw~*4HGqt3@Mol#^KwrtwK2VARQgQ6mU_gxdmAqg)a-pz?*TtK%BqB(jsxlyh2;ol&Kh!HR4dSD-u}p99
;>AI&A%(&ts1-}zVjA^RPaQLI`F5{4=lRVG^8-Z=2RrXQhOROoh+14>`Gux+tj$#MBHS*6Ud@v+@sU}?UdTf4XkA~Pr6DIai2d3^I0+ma#7vEko>rW~
ZZ$7ROf=JG(1g20*=hg#3T=IOD>LCfF;SC}zRpd8O3_r7h1XR%RJckAz_+E%Z<Srp80p&vPX=mMXmotgb7y>#L^pbJ#NZ$FfRM+-`wF!S^yc$DJtYog
iX)%eKByU;)@C(o<7{Ybsw{@Eku4}@5cA@+yt~jv`jM&NF@pGCH1Wxh6Bb-j^>uiG7GYdH6_ws1Xp`z;sicZ1Ih~eIE8}f(swZ#FmnB=IRMOZHQGqBg
t+zDOpE1M{eNQsk<B`(CmHyyzE&Zcyd+z%|R$FK~`ucF<Ql*Ki>F$ynJ&>mVNstrSoqTN-o>N%F^B`{7<<ou$RI#(R)`%;65HzGJ$~B`z9elqR)G9t}
)%1=Lk|G*1e$P!ZaL?d!lsJs}y~GN5A3*A|dEen<&L0k~@M$%dp5g910wq4x)lWjSJ+F`F7#TkUeldDgJ<*5b;T3S<=i|4-fA%C}x^Aj6nGw@ZmLt}g
T(@iEZ=$3e^B;AT{>QV#?D;Az`n*@z1#>)*-*!9-ik@3+Mz<Xt8v3Xn_`fxE?p}tj#vyN{e1I!3TOh;peeCR8@1R^I2#R=_$Fc=cGb>f)^^4@YGhMZ9
DF#W%Px6Ho?26T9*lqirZH^u`zme~4@d(IYRc4bj`%moP;E&lEv$m2IaZPK$Wk9LMdKPl0*sq*aJPJc0b`yVSF`~ckd(eZvE=uZF@}|Mha?07|CO3<5
ykA5`Efq(5b8{mRk%i=*efs^?^Ol>}6jVVa%#J>;Ux}v0=|!8AmKQi?F37Hkyj$Y(cLRO@)Mt^4al8CfvD~!Ap+!xFGuZVYIUQ9~<b^vd*uIFXLp;4k
1+}O;195LPLewr2)ESDA=*aihGDVfK^vE6qyS5S=eMhw}iOZ13uIpsnL!!F?Q2Bvp$Z<AclJO(M3&!_-^G|>M1k`a72!%Z074=TV0B$X|enczT45V*>
B@S!OLtaT1jlAg(NP;>>3L(3{!b?W_$7{BR2uMcB^QBW6m5*sWQb`1e-!_53+U4_MP9+s<Q8$r~kv7dCg{dLyX{<Lv-Y4dza{3#)MT5=DNE@1Y9WUH@
L%PEOB>5%LUqaeg-mNshS27OVM#I`Vz1w75DJ>_;nD{<!)Ni9_&{2SPx@URqL*6K}c&2NQ9s+_^PcOzRL=`PC;|Pm}4k&%~Aa-tnZv6K0kY~&rX(*bz
L3^Rk8Ua749T4ijM`ZhC+qEDJVC2GswGoX00_5UK$2-Fu4f97oqQcyeECfm{uIM=ZuM*yUWi-*8n-ugReHPC$%mE2A`Sxu7!Ex%K%ZZj4G<TJpT)<56
a`=65DOTv?Ryf~xZQx@p;$;r)2`HDk3Ar03I8Drpm~%>DDpvPgg8bAtWypx_&|xShI{TZiHj5EaFmnOHBOUpGn}<Lftx5%n&7*=}aC_Y3*|-EhDc&XU
qD90gv<z`D`(dk44Lt9rJsfqUMurSlVn<AcSeJQQQQ#*MHZ!|styD<VZ;QP;t9?Izk1T}BKLI?|+_-yFS-s*ykMS%RaHF@6peAhc!|7inEi=g+D;dsE
FI`>fmA%*X8lcgPMYvT}8&YUGUIR?&dgflNAgnk#g?-yTk2~?I(z4EO4-QKWA{BSue~etD!G!5`llyK^YG9wG;1GUBot$rN8%#o}c#Qm!xngwb_{3qT
f+x$C(rBEd{Fk@&ub2yeB6rJbKg?{YuPv4cY8s~wXf&Pi(*uB=6~PjDSX8^w!s0@o<7wxle~<n8?k({zT7Y59BCg6|-c!L0rypR(p+0v&pVhMaT3VBQ
rAtapPdh@n6x%58a}fwRS*!%p^6XJ;ph*jjV2M97yI2T;ydF7Psl!*yv}<Oh4qcr5A^1|NjvX1dV1UhRCZpRUUx$~ep#u6?NtOiq8S%by%5B(xTZHj>
@gEw7e(m7yY0uNat$~|$dTukEA@x=s1&|j&x|LQJi>x>3&Luh<sEqcD-EaVg^=*9lvT`t5%2Zq!8*IVu_!nlE;S4M<BK$PlFms{ipBz(J@-n7{+y>6E
9w#vaS)!l#(>=pd-bSX5{-LZBzkr<%$gpW7bp#k-aR%06B*A6tDnH+GOeW2^-8(pU|B3jy66qmHoetuNt6UT5ar}u6=*ti}x-8e-Se8&U?kjIg|6Ju+
yj5WHb)P8_K8s{=4mY&-UBzO$^Kuz@Pko#MsQo3Y1Xs*1?w9$8v|Gcy^Qe!^u2{=}tjcJ0IB3UCFGEU7{D8m1ZY(t344txDhzPO~_t{v8VOVX3p{5rh
j-QiiH19K9KE$qj`gpIQa>-pe%2Yj3CV0aE`d_dR%0mn(OWn&z(vJ5c_p0~3C$`Hody72Y7UjoaM6Q_XBi(qIkdW|Tqrc_;&rZdJghdt<!K<nr_$*%T
$NM|fURzrg>@u;(C~W=3@CJiLZpX{E4{X`{n(i*Cjzt1uN3k^PEi)V7$lYR@h+Hm5o2{b*W&}6G8hnGAaekhPFEkJTg>n-kLwSi6ph=}SAL&BVy3f&s
=NzCEIR0M(F1tWuhV9e;&m0cv9t^1y;iz^OuxoZ}hTZ{S#l+YdQyXvs?+pvyC(HXbWw}l);*l0T(^SC1%N-fTDz|OzpeuY52?%pz6m-Nocru8YO^&2s
=PPBp-D9ye`5pZIk=@h&iQ{;}Cu85)!2~wlxg-MB!1d&)`c&KJg<jbb-tmemGcUeOPa@lSmR#^~WX1YS#yRv!$9v13)X>r}42OV4MYLHr%cimF;zC>6
>mHw&U4c>7!iEZ$vuGBC)Y0=8R#C))N5<8M>a+pf23T0A`Jm(AY?bx0>Y{LU{8#=JUSkUr8k-!^ub_E5INO7m0>*UA^Fvp@iM4j2Po=-<#UFmR>}TJB
dBxeYK}l>s5R=-GoZqZI*ljlW_f+4CSafL&$4~**xNv_Z5(>+Yf=#|qR-cSDbj6&haRiqQwYET>9qH*Q@Fnu06YGk$0d{o34=v6z<<ZcX^fNUEq>}L3
-m-DFGaTHQ9=x8N-$K!fX%XpJ`YZS5ayU3(LFn88>whwMpzrsW$!jlPxU|d`Ed$^M0Kdq8eO)?EUNp?i0J@<4A1K&!N+h}o4ei>kE_(9oySA=de3gBT
%rGb-2T{>X=Oy(EpT3b+;Slq{QfXUMt)_~l?ONzBYVfTn<4R;UV!<27&h-^b7a)PHoX^&-h_s#~ExqT$bv<G6V3gR3)S2TCZ_Oo6|6}MmjghP<9u!r{
1uXGx@rUJfKl(GaW(?Vy5k8e_{y-Csr!3c~R%Ep|#3JZ=eubS&s+o064cmSc#6I&d`}#QI5rU)7v1((ClZeAMx~`>P7GNxe$;>Q7S6yd_z)KYKop|MA
zP9<&(v?uB3QwM#F+B65r@7RI-{H*CRkTRFJzSC!<==IQ^473LZcLUE7YjB#%KtyL=Zvmc4KO(qIv<w^GKqV;$SKk#<H&WhokCdtR2*(6Y6bLuT^{hH
gDKj8@g1-qfTv2F0bzC+RsBHFO^P>6LTef_QNb7NG0-!3uV|Sb4u>E8{XTHjdSFPjXpDhF3+sr~)j>O*Ik}P=c&LrjqiXvQ9hB1<yCU-%EXIrp3}o~6
Sz0*}fdsXWT%i&kaLwFX&<?o{s+K%^A?ki;;)&Bi+Q1Jhj^U@?>*|li_u8*&gDikt{dpgK7jGg%T3_NSZzl2~9My<*pu0!X50wVN#m;Wq)|}B9uN9)$
8&gB!6xw@y2f$VBxZdBg5#vTbOq?U?t^n*IC`K7fwN8v8N)s%rHBDCdY@2Uewveu|_R00*L@wkqF<55}2V{x$ToQWW9|9%oJN-uNSmTQL{hx1Bi2Ksf
do*uGnMEOo#X$`3UtWcT@AZI)U+p|PRJn%oU01ZoPAT?fwJ)Qb3Rlg;LBe|lI{#vh#+pth@qD#IUqS_A>^a(ZZ-qrYPEZuHV6+JGsu#<Yx-@?m$TZY@
U@YI3Qr!svAgI@Mw>=EQNz01d#e7RUj_+ftwI_HyOoir0U%Xl@Sd*BIQ)8cXEWi>iRG@X+dk7N9ARwIe-7~AxgB>R|_OC7Wqel8;TSgLzr<#8lG(waP
$EZNG#zubXBM?1y>(MQA^8W8HQC}JoP}U<L;2w#zX3*>Rk%&|jqEwR->v};M^;46PR@4uPDGI)pRZb}b)vH96Jyd;1^zawvmFQ{9N^vLTd$~hZy;(~W
KsABXX_?eUfR925kQNZ)$TL)}e_@mrJxA5?)(&yV(Fx+vhQ9px95$BoU9HkeP~3L5_C~!6>l)M^HDWfH=FlKnlq{S5vK+NTHrO#~NGf$e-Crz$I8Au2
t`@nPfkr|_d9_xApAqPkhUhE{BY0NbnbO@qe?M6pL*;bqk}uaIUNcmRWwB9?Qad#?)<>CNCo5VQtRjsh$_KrHL*VwDg<R$f`#l()sA;0(&kWkja<-R8
1#IHV>>@N3D+{?qgxTyyBMY&Sf=5&MeCJ+nmQwrbSL0EolpFQLx}tnuPwWxvY3(s8H}D_OOMvW-28|H0`nHm9H3C2Fm%!LiVP9``y6sK`TZ3>~F%lNy
KGvJ0IH9dpM4h#r_ho#}YItx${sDxDT5{gB&<Dm1AU+kC1{bCsHiqqRPNUEr%z_bOkJz5y;`Yni=9A{I5A!N_ZUOJsl<!W8VIW{fp<2Q=*VNciE|jjI
LQ<`kxnv*f%eovJWUBG`Kkk2?4rk~rf#h{PzyoMsxk>K7ghcnggbb7{-Aoj>rGrx2DkX1m$|vnChEer8qoy2gU&q=aiFXfcJ4c<?B^%N`oO=aclS%Tj
7ghK%!#jj};rIYDpk`3<rVtb=c!K`$Ys3v=C{?>vWg3UKHuV2P>0xn~jIVvlus~q3b3gaSWmOF0Z{?wcTVfz>OCfMw-pA%-S-F0toaRl;_wk)X=m#UG
N_+AkB3P{TD^`Fc`++>uQl;Q^XG{4C>NzEDUw9Oh{$oWc6XmxT%Yd+Khl*+j$S-w)73F^rn;~bIg0K5CdJ5#)l_d;oCSdO}e(*}@yLEJ=SiW{A;T-fs
RoWbV%jow!Ef3!4Nj2!T`Fs+_dK*5vGOA?5G(&{JejAJ8MCkK|ISz67Qc{6N`$fb1vJ<UTgRD~1k~d<B7o{?hz)9_W&+5NaRU$LizZN3#tXJeKS%<ws
z{Aynd|l0_EH|j}t!FoyNBWxLcB|y0@3_*j!n6X3NiW|DV?Co$#*`EdtBDqV0^OuQXn$4AnXwdM%|^G)NnD!NgfKpt?&RBL7sa4;@SKS4%g9JC#Bn%B
Tw|}o&ZG!BdCFFVCrxG~8N3;`nbKM10918X{NOI6gGNOo&34NbGXBJ_UVJ&OUD`7(5NKiT%Z{uu`dD-S!A%V1Wzs)Y?fYRw5>nb|p<FRCHI;Z+c+|u6
os7GyMQw{HrnfI1x_R5)db2P^)gEK;b|8aY7BFHMRmJ?58UqD(${cYRL9Zwttg~quAPh=CavXd=w}@R=nzWEI&Pk9I=B&qSLYoxh7O6iMryULvEMIii
*ngvu)HY1MMl=P;c&ZDBA}$4PTwrgAc(1*q^6C$P^bFOL>rH2+%(ag{_Se*q!EbgzdM(cHQzaq1WWPs;xj<PYSi#1dHhes;?o8`TjMop^sGActM*?EM
+)NlCH$Z#!;N=`ra^l(G9lrtI3TiuI2Gza$m4}HsfZ4)uzDl}r$9?7qv|bqW(v{K#YihJHf+F4M6W@L%F`DbG46DAXie55z_bY{?yzA!0o6~j7fr>39
7g_hvI>UpTyPuI$+3aR){M{l(Wb88DQe*~fsQ#{ELPR{;cAMWw2aK3S>wM`?<$8K;PeGV%X|AS3%J2a(%=ZjQ61oAnXS;C~$V7NLOOIL*@+{Sbo5cYX
M1Sab8v}hvya$Mqjs3gU_~eC96pLlirqa33oc989djBUh&fUl{e4zsy_0|##Sm+e>Wj?pE{(%6uF9D`nr75>)T4Ay%>}ArF4|b@R0DC#~;ULyMu>f=o
T=5V451?~mXVbS&hQQJ964JKgy4gZV3`vk)G4~5{e*0p4*g|IS!6TS~MI(l!QoBD!4QLt5n>M#R)<To?lKCXTSQYgTtXZ<)IPf-#=EMVEWYgO|r0O*g
zgaM+;UXC>`O9l469k(hI|xIOLW|5++?uo8b;eNWkVBjjwv49S|Mg!614b)|S9ZLE)#}0Kd}&2|?3<@Gw-Ts_e8rs~Kl~p`3g#>QuY-@!Y|u4MDwNSz
oS_-ruu#3(%0&Icwnb+f(N;sA7G)`Ea3=axsCAjB$(Wiz!laYc;uDb3{%%pScr6aq){hlpwJOF~jBmM^W*0*YK(rLp*Otx!d|=PPo$TH$&v#{Kb;$L8
#^~D%&d?uuuJGUIR(M<fc5v}1#6vD-v;qTSl+qNT6u_3ZAXG?K7<r?Sg`<Thio3LM5~1{@m+p|7Zf`9cFQ=;ZHs<IX<i;tx6Lwu#)m%Nt3JNQqGw4Ru
9!s;>HQV<jtmdphS6i_0>3%CsD`Q~|eE1Oa<b#aH(#2Ohd;hK_5#U#bm2ytC+s2peo61U@f1YQ(pMA-b{`Rs2lsz1eD7EZ*qXTHuh2-r*cfYt&*)Y8(
x~ksHsQt_T%jKY;-{^HVm#d*v>;OO%9lwDFn40NwFD-cIA&FL{oZRr(BM;}5(vv458UcP1s0GrMyD(4ex3O?BkQP#F8@6c-ADhybLdIY`N4|RHZj1Xx
!xq{AFv@!Cl2N091xitMF9##t4SXwxI~--`Okcja7P;dnZm2(f-4fS+>l>4c(^hsT^s-Qu!k9G{qF6JcYR&^Q|HIrIjz2Ms`odY<vsjL7K4ngL3;h<g
GY;ISf9o3+HZ1q-FZpPg0bJb+0bR;~B)miC{+XZwZQ4Z{MLI^MGHCB-V#;wW0(wDveM)H>B)>w?sXEp+Pwwk7)Re0h(53Z1hLnv%S`NtL8#uf}rG*6Q
^)~7F1xiblA>0bhW+#j08vx0;@!LR?Xsw?EM+2YNyxyk7w%<8SvUO&#TVUUN?K4d`;j>IY3ehQs|4vXoiN}O5;edhLY)+IK^%zXSGyNmuvC?=#?1YQY
TZ;+U%H}ATa`rA#81KmW{8XRLwxR>zo}{ggcTd5^w1%M7dXjYwPaO+o48Xf+J6C>|-!8rPd*wxROE*{_$cUI<IWsf8)!%ty;=(uC<5MFHOy?lw`@aM7
I?>avbb7DF<|qRUlRjVBYj2WOB2$uTpa^mulWt>Jm6sqyj@<geI}s*yF+_F)V8*)@MoCL!K;|2Q8<=`NCK2=i0)5*FIMOS<`4>r-E6+VIty(_DEGINz
-qt@$Q-yZak5sx|1dl_^xt-bZ>beyb4cQzgaAY8I*x(j0q~X@0&2{7nU+xHn(lQ&XD?!Cq>sBbb@D%Ubl5AmKJCKPisKGWHD@!g)SdI+X;}HHi`9bu7
hw!(=goNRN39-3#nUP!O2P)e^)3qry1}b5aEj^FU3u#Y!z%t21vbUuk`c5?TJV|Lxd*7)#1@=oRDwDhl<Y|K|fBVuFj;k&zoLT*2><;kI>UCUBbQ*<;
SC9p5mw;XfUne8*h(|_~0UE`PoNS-<_0*&0BbCNQC;X@9D24Dv##va|iDHBjI1?`jS>l81<xopFs!EbwP^6|J&nU4bso7C<1jO8M-_|kAT{&y{fdn&u
C?roe;;*j_@n7qC?FCNJCp9t?H?M6GqKfifk=WfI-h0>6>QYzexX_56)92i5S`cm)Kq1pJlh%TAU=RL-&lloqz05nY?<z`Tpv(BvwMF5&wC{W(6VP+~
FAtpVbKHcwAsK($T7(#9!M~J1)(hTAu7+E90CuBXE0OM2A<tcVeW_Elltc0(gthXd)t_N&KF^W(4NV+p92^keCx1*ajivODnN25K7!7W!g+ex=r#I6f
ELXvBOV~?NF?xQQB5VDCk+@X*jmJ^p89lAk42Mx$L7*VQg8+202`shYPY(NU+}eKQc>+JLnEik6p)1cuL>Q5ro1h#VK@?WXr`8s~XG>*I+fKX&NzP41
xxaKNo<H*oMr&L@cs<)`#{@Ah0ja@Z25J~sOL((}Y<l1Sj$M1~MgsRCL+Mlkq>6e(=c<E_yc|v)&9F+nNFqL-MPTXfqn>16hWGMjp$t`4d>N+G=^^F?
zc%(af6DwM2f?h})-&>QKxcG$My3HEALI|QB+3lt@D(j5{CQ$2qnS_nT8PFhF%%%vjj-3&GOX6V?kW$5Iuvm6q^gcZk0xV{ElB>cLR3C{xQFO6@-u>n
d8Va9i=qU8tvrMm@<+wEV2!9<nZLW4pgJ(W$zQkJ&1E3$R2&E=K1DJ^w5#g1?GC}RnYCOWpS^GqKqLs~VkQ<W72Gd`P^eJA6cSitkKj|OR>-1i&olg%
O2T-r&uF_c6u-zufqoLF^xeZiDadj$mpY*wg)2Y2nHGG=pZmteee46^pfhNz%xTYG8A@X0=NE+sXg?Q9v7jh~UJVOWX&rv(N3)0DZf3&ea~!mQ9X+80
U!plx;>?Bq!6C1h6UMM$#MOzo<2+Lk18dm}sERtQ4|ZlU*nQ}=QA7VqCNMn4!I9u+8qlk6Buyot6KT!0PlaU3XT#1L$cG8M7IEy`<%iN?fP%lnt)2OC
(b=Z;g<@HzL4E&3V4)z3m0Je1L=NN6uk`A6)9u*vS4GpSR_t#F0=u=Lq1xys%d5hTnVPL)`X~H{_Q1yqNAZj<3gZt3Anz(3d?HgIVjH60pN{9-==GeW
)prD^!HJ(65hD#AR$!gOG$sNmMhEOto_n1~Hbn~aukP<GGmhEEWFKj<o6i<3pWfPD*#~kfur;Zv;EV94hJp~zQyP5r1sS!0y>fftsprImL2&rk*8ukD
lqDnf$wD;Q(N*U$4p`c(Ud1-ZQ(WNJaqwwL;rfr-QV<CQS-qC{Y=M#!$5&EbNT<}6o3?4GdHLL{jB&$trFbd$0#h0m5ijIR=A{&694M?8cDUm-JNPFO
Di#RkQeui!bgG>q>SOImY-w!NXy(^G@SMbvja!lK76&zH>TF@BpZqS*!w3>u{WE>4Z!mXK4o;YL<_S5bGqxydv;)ZD;Bd>X;^+tRYy#EI;p&j~d=|ed
95<rik9}V@Ie2k`D@Er&QjrIEXUd!KzPy^ry;bIvTE_@B$^)>KmTeLV4Ybg2p6u+CWv1Ki+ohSkKmV1;_I#S8-)fRm%juV>d49U~nSSQ(F4LkfLC_8D
zF8&2kRURPb2H8d8`T102gC8i+XzZ$(_il@vD8YVxvZSdAw#}5RlBc*Ui0h#bQe1r5WHEH=Vm(vyOVtcSk~wvwz!<G33DCU1OF&Ll}A;~Ic;ntRxnBH
tgv-!2?E%noP0NYeH2V`b*JR82@&}8jDy@b^C};b!ZgNl7jJEqqRpU~UR@Xx->A%fp*#aUB;ia{JVs-kP=GiF^zT-_2?QN?lRz<bBr)<~=(C&IpGH1|
rjvjaN{%5xXu|sckbT*d)0ebEE+%v!LXd0&PL8f;qxVDW+4o?<12j5|g$}f7m$9lWfWRuX+G3Htqc7)I4b-h{2`_Qm-v?VGjf9~LZ-JfEJu66ueqvv+
-v*A`kYKZ{Ef5e+1M25>7v-Rqrc9{mS)zIEx|<2sYMshrz42x5xXiGMT4C@j&M|Br(t9b@*ZpAH>x2x;O9L7C7c`)3n^Rho4gUMV;2DU_i=hQX1WCFv
Fsw+OfL-vlL0Sdto8a>}hVsJFm^2AoCwF-D2UV~!w(S;swd7EVgq-5PT}=Qr!Y5UBak7o@osG(d)6DY@?)+NfdzEE-?*vRCIVdqxu(uu44RXYX(B@}(
lozg?mA%8(mI2CK%AHZpzqm880a3vSC@}?p5GRuVYmbO|MdI+rp%w=|U5<YN7EPAJhs4~FkkocDQ>$SRhv=1Jt3{9RQ|ojd>u2_nf#IeXx5dFCa+jD<
`^fqW)aj!zo4f+Dj>Z4x7u+q2dT_MrqogY}*sH|Si57MHuc1^-A(#eFpQPOJ37!m?jb*Jq3n~N51qJF2vHL27w1-j7S*}7h@pGjD$XsqsJ7085Qh)EO
Ft`ZtiM#Zd5X?smLS2KnV>mF;lv+<Y3B1n;fb^_d@B>29;(Hd;M*M5&Aa|Ngy%M9MJ!Opv)`=VTo)(l#{u)3Xz6R6mNxlz9rZQ)l$JVbUju&;&m;Z1M
)T(~*TF309g-bc&ZZrr`SQ`6`);C4cg$tgjrl99ers*Lc71z+v!j-_%$8tD1e?`p5$~FcT*#s$qDjLUWeZ*enc8TQhP(7!=0ghkA#9|I~Bg?t^<PDp8
*w&&(OpUi7Vrn3Bkl(Yr_BEA{^@^b}?6sy+aOBr~$w-yI^>`T6sr_zgMqC*|>tW#j#<S=5aKW{<YL%|L(c?h=%pq&m&((CqxyJ>P!(3I`FN+2N#;eqf
;sTN8azMNdOh!|*Ggv(sFEE%wsGF6525F9@dUunKos@Fn8$Hb!TR8Hqmjr(1fk1ChENXpysqoJ2m1xwoiCLY>ZNj`dt?;=t0=&y|m@v-#Yx{^Fx8paH
6U`@<6HNoDAtlmsEXgo60W05@)DbYNjF?6w;6|A1H^clxTte)9Vu8dRJixrVRq{T&;-#oWJ}{Js^ESW7di&*&>ZAAF2E6SaZ*KA~r>)Lf)!pH{c*X*@
H99q~IcZk@$d(imcroGB#pxTBwBGp2xinzrvW$=HrY62^*Lnm8xhZ6}b=rVZ*?&aYCGo{sP*B2-pm?+MCj=rpse3$=n8sB@#bdvz&g8EElc6G<nkUn3
x!Q|46s#)*&bWK{OidaBeP!5ddsZ5u%IdUo7d66-+r7~X{Z}cei@4d}T2+dtfL$xw@R)2;QCQoQ&MWGKRaWROICi9Adqx0yPxTtezwyN%!8i|V%go;g
l@O`Y90`UTHTZKgX8<mi{`Wz*VYY2E_>la5q=Cnya}U~^+NfCSs-N!IVH*#ggYnPj#fg)py-_ocK})cN;M|$a((Wr(^_^GR4u@MiqGEjDAQr%`Vc4X;
%rF7B<1;Y|p56Z}Mr!7GGD!#@pS;!Sw48W!qOD3U;IvLWiJeW;gQNVI@l|aJ_UZQg+A^*dT%6QMF>^YetVPbsIA%<dW}sSks*N&bR$PM$#KB{8wUXzJ
|If%+NnmGkRz~DSik^6b@LA3!;ZnA1!kuN{`@W@KvL+S5g2%rp?is0$H-{thkM^uGTE)vmPtAgKEe}Wl&$RUxS)enbvn{JT9%Wrfl}2!^TEI83eMIXe
<U&<Nhza>7LCNCz5F2Kd<X$movA&vfB%uRX2FP|E?Z0^EpC_}1J?cwe8jv?luH4!0%hbiV-w<&zNfsmjXIOPq_pMq!)L~^5D)2xwsY?5}ojQA0SB0&;
ilGyN!=nM(POaP``+bs>9fH-TCE{lo;5N}y2B#SAR??vI_I6~YV_2MKe=tiz3g&Je9a*9Ly1RTD(rWt0;UZxuZ*TM!;9a_1ZD`pWCNHhSxsy{iz`56H
*5^DMK6zW>rQ93hX^hy~y;)HcBE=rPp2AGIJ<j_O?}8se6&63jiM<BmpWZ^B4@_*MePnLW4=tCuHFw^H6_iWM{4Xwd#g#Uje`___IA1b|iFCq2I&|7A
SAlg8HC7u&B%<Y-H0bSN3mfwc{=!wjWCK^BC*aNQjn1JxA|6puA>EZ(cb1sXC;AA26c@)F0@q@mu+>!c_`s~Yf&A^GAW~t*1z4_mh5?St6C%t3mij<Z
x{-gIBclPaR{|-ufk;`Sj%pjYS^yHW)!I^aQBd!PHt7jK>)0%}`t%oiY3Ux>=EM7J2qkjc69+_8e>0pShO0nTj3Lw))tj1#s|o9m1T?050?CB|U*xbd
F^n1`cJh!YL)vM@FN^vo@-2J)2x7+%gW2(?O$boEc{R!zXyt~oWAQ^=L6Fm>3v%WgAt?tslf@7RA?*sKv^Q!FPSxF?%{$Af`~cnj#+VJJZZw6}#dg-Y
Oa?>qNQOQFl$J<$&!8?C8%AWGim+Tc;`Nz}J>}iu2f)?jKUD$8++NF)+#zF)wKdq=qj09<blE5Dl|UJlX=qb)$`}@P_3Mk<<uB?BL<2*jDPx^fybhCf
6UuT@>WTMoj+U5HON!sy6Qw5KTb7)rF$F|aJ=8@O%g|foj9I=6T4iRq8F`KkcE;M-sK)^|UI!V<LG(tt5I_xqlh@-6YE$-yHo#~ompLoOB_0abb`$pN
b_5tU7BY7{vcpmd;Eg-{;HZpI_+kaah5FiJ`k%3h&_{(WVE{#x`!LTd&)ijvLLFchigO=xFyc2SVxsPdhM=8Fsxq*2+t%ZzR;Ug>LFh`od}FAlU(V=?
dk|v3j%FJmEq2vs>-4)PrOa@cCG`C>fHlt)IR1HkpF{a6at$eZ2i4j2pR5V!{$y@Acl_~7?~P!trmcN}oIVrv;&EtDh6pXFrbsnjuyx$9rt2O&2wR`U
wQ@wqMqjD~<FmvkSU<)JFHQ&J)BIhSXa2t&e0QuiXj{cz{)LTyy4;9p`Vz37Z69s4KY>>+JQRnW?x!Ut_jAvxkIp8KiTeN-i6;yfuf^3avnVnAP0xef
il`)VnW>A&$gB@VvYfyP*w@4`s9)rB3O*36YN)gRXi3tC^$9%7Y(1F#*z}w2Fi&NE^XJ(I6oOrXQtUPnsD*_*2<3g0)h|V(Y>y9)ST*jIRhLMn2%q{H
g4b@p^Y6KM%Sn;lHE?U=^DWC#2B<Fuulv8~xLuAQPV;@8Fs%zix_G)QSJ5IdE0nO`s{X4Zy%4naKmNqmaEm~f7>8(8kCL!EDwPsQZGFneo&T~!Mugo~
ZDvu*C#M@8B(+2<2Wiv4R{QW^D=NiD7;OuKVwdvL#xR*yy$cidaHnHPYYB78XMw)OS%gl*5r@diqsEimXtGlf!G%&|b!o(K4Z7PY`}|NOnsGQ<9pXO`
mm%@P_b@wgE+G2}i<J~Ti2S<cklcxn=Lsa`RKo=TO=Ap%P1ZzQ$AnV<7x=R;tE7kKjlza|+}w$bXz-&&#y@o0bPVHXM~QLs2kbIftEv%0@6^n@a%9oT
bwIQOEvJjuMBN~x8~Jeg4l$88CBDplk90tV7xZorK@!hUKH2RW=@44LLPc7xKNVkk?DqFxu%|6N9Kp6jWlJ#ox0l{7*jCL~n`q-P*$L#lY%PP+TryMd
Gu5Gx$&eCcO7uRT<$w%~&OSD^0Ct1r%{Z}>-5Vc*-23u{E2rQrODf%e9%vlA6EktM5~aK?Gx?Fk{bPlghQflq8&Lh=bnt9qJG6b^qYB6H&Wkq-Y-{M!
m35_TNk=LqfuoGe$Q^s?Q$^VsDi9grQD4~12}&}jx4Xc3e&wZrGZ=yjoY-A<8?`V0**0YlZ0H`kAu9>ovH{it^;xC@QY`G{9_8%ey=R%~0l)C<tQs(E
gp@1Y^k5Q<JTjksFcDXd&yn)c#`Y2m08GzcUsPFDI&Dm>L^VHs|Cumg9wM}#$F6M8zw~_*@;J8UBPMP3H9{nIv7#IyB(r`3Mp47ajfwVHrFuU?h%4-V
3JfTBJYISARqA$g5HiKLkr|q4t>`imbuytydWw^GTj;;H<7qrndKQ1>+?YQkwgtd5gPR;tCrsmjOiJ#Y(>35~zq{J&Q?3iUgvUtxBFOXwNCf4%1PN}7
+|sR=>oE(WE(9$mpk{eM9K)kQMKIe=Yl8>W=a)J`7aT8g@EE)MtWrVLB?KsLe7A~E&x=hDag@C5#Kpx&?snqsf7%IF?sG@aWD|q_+EJJ=;cia`PkzvD
VN&*$Eg$E-+x!`>HQLWOb+KDcT|&-Ox??}&SeDj&%imh+FxjLH5tl|#x0l|qgmZhb>(Q?}5iXjdWJ<3&jl$^t!nsZ)fuuv41lEpUA=jZzEYP?+bOy>}
EV72OWv+2oao}T$5`(C>*NrVlrf_xNP!C&<$0BHEFdJI+e<g83z-%CWp6rn2gp~tlG6F`f-qfa#PLwgW**UDz2X>gfW>rPO7`R~oR?$FHQqAoJr8u`I
l2&Ty7Ot`O&J@@BH0;!-kt>Z7GL){gy<fGkBl9GrmJB@Uaq&?g0dtAOm&HF7XlmWA!~6}iEB)^!Q+oz?6RCtcRO+QM*WsA*w0W>p!Q$x+h*W}-)7!1#
arFEOm`_|oL0ArfIvByikfM9+M@LzYyR9<OtM_6BaOO9bIPsTq0(^MSMA|3KCQwiyBt4P}!CU~myNC4L8?(_k3Rc4$Q?7~&dy7tGAIEH?bp2rKux%w6
Xghu=o*U`H>(V5vtQQ*;F}AZnK;0{nAJ0wtWe!CTUVw5ayh;mTQ)=*T-7JJP_{%S8W+R;tXJ#E+tvDXTIu0L`;|!J@DbBJRvjc?kCFBE%nVQDu3-AD;
lZgrDDMpe^v}dDm{ul>Eg=+`|G>Z@oxca6`;$C@p_l4~ROR+b&#~oUwdJ$Be0~^DH#^_G^9@Nhz1&W5r%h1{qmLiuQA87Q1(u)ZGnBS@b3GcK?@knpr
k7~#BE#gmWV><GBx1>2~24>01ghh>8p*{5jSMjpV28H;t7=2+k;7hw*<RQ!#re1RVu#Rjs2K3|8f*jh7^+xgZ(1dPj2#+r>Y+S;O6i(sDie71qqZ!CJ
06YF&bGGD-%^KXj5DDgtnuwHkt~d4|ryn)E`(TR{02`HZc;(m^dTZM{U!myURJSzqgRX^}jeTg$rVAu<A83j5G)(xQi6H!go)vBEtrtVq5$PonBV+af
v<tMMijGh%EH&j^#z)l&cO>$PW8A;$>}^XI<~l+8Yc}D1&sz3l8SS7u=w!_t=DPXd@n9@$euCI`SwraHM3QW8g1?5$QCU3NohqRV^&H9rnv)Bse_{N^
Fi1I}2OGxSE|{W`>~Gd6+K+}`V$Vht)Z<gxac%A+*dEc~kSlr|sa`PdqyB2PF-C<T)f$gLGjqMwStCQ^WtP|fF7?42T$`15;d(+T4!)hb@c2f;<|g1k
IVawx3(*V;X<LJWM`3M8z&@756UohEyxE|lWn0@PYv}=TNi&2~3hDP?#4|jpnOCb%|0fK*A&047^x~&1^k~+ML|S0~1ypj%6S<ZkKBBkEV}&5>6JJ$l
Mx?_X6+;l!@ZIlqT3XxrC$LOtxyozB?MF?yf8~1Qro&Co!(cg5w@~~ed2(0R2IDM$ZwxzW)((s+I|nNRlHW`2p~+rPe!111&S-~$J{tNltEM=P?_uKG
p@x)K1O&GDOptX^x}_N_l{52DUzj&D%dqH-%3Dm>T4)>2I_pxCz-*n6uY?#lI(@SO`D{RUjtFvtibFpWY;sU3Lu6hz*#K0&YIg_(UJWMK&><8TQ1;dL
Z(gbWwdAV3@wU&+3p|-l<DNfh@+kRu2Ej^WPyIzg?W-MwNNR=P2b2!PdAO@H_47X<@!WsE+8d5NFA_b{RUUSxX8uTA6#4=w2gmZFDAiB}(3K2QU#Lby
&Rv~dsSLLPbi?6VqM5Q{xZM^+@cGEhRh0;QxPp1=3Etgv3;{O>OggzM{D^XkGP&DjmJ^;X?qIAdGLG@kDaFx>F44QtC;NGdN_94W3El=XVL`uiIO8S5
`^6U;5>t>SSf_Fm|8CoXRZxo}Z>}oP4(FE*1)&BEt@~Necqo!lvc+*%(egwmCidw`+DP=VT0i}1es_%gsb7lf8~%7B6KZgbzS=sDp0wNr0VpN!yT@1E
Aw9ofSiZi}v{dbS66BRu_+M`XM9&EU;WXE#B68^FuQD!|Yf#uOgwYv;gmPQEQQ^rgZW!t~=&xYDo;bl8a5iH6YwqGmY;E)W%>q$V#$Qz=sA(F=t?+Vg
Ts80!e)x}H??+Vp6VRWldA?4PTtEXl2dSFG+>YGjgRBt`5ABZk&VwQ#T^tRWw3K{yLH*FZ*y7TL-;L{2pNVvj_Z!sZ|GVLmwE(h{9*+ZbJ&IG2=<^r|
Zn7Wtc?=sOARNsh>%+LI!i-E4$#&@eA9khtl4#EH=$Vaf3S8do^^~;r5)DD+jUICbua*-xu3tTa^*#CCp^e0N)IPWrO>;or6cVvhgcZ&0g3{J&kYotO
2Eu|7BL<j@d*hXaULoZ<pe{&>(kENvHFu2X*CoQKtyfX=!-$AcNS|HNKnyVu*Dc0di6dRmCWH6~$Go>GO6C(SqV~cL#{Y;G)GyUDvQHGBcs-u0nfb#a
C&FCG(f;NIn0a;10vx)-i8dQS@GJO2KS^NgZ!Ir@;cyJWG-rOW^pnY)<V2iD$c=Ow*>bT<Lgr>mXo*LJpjBCuNBdkA8BWS&_Y+oH$VO=jxM&Py<z8Fm
_PUv&3e<>!k?TsFBC{9x=jj4IS+l`7k4+!j#aH+uGs1b}CyZCioFUl;D<=o9e2-Ga-+R79--f}r6IGTCh^y5q2N0JJBSh#gHlYHO7kVf2xa3Faqdmh<
2x|Cvn(qK3(kxAH@JwI3W{d$dp#~WfbPC!sufc6X>t0R8com$W+C<{{1xmS`FJClxfIl%epWT^<A!w}77Eu9I{gq|ixASe24k;_8nas+HbmV+&1aOU=
PcN*&m;X?!E3t)Zryrn2S5s|8|1cP1?eLqeq1!=79Ua7-q3Gegbg(FB<l`OB|1Qb}prJNHRkL{i4$@5nhV1#MF95z8nE#(oV}exL2RS8R=BNuV`os2;
0>~xvS<22o;0TS$Is?nzrR$Nl+Sm!OJZRj>a8lCjUg8a<Y=wF#ZPV7T&7~J`vBSL^W_2goN65G};^gG-Ejtbzs->Tn9;=Ir(czV&OBJ~rj#+I;vItOk
0R@9WY1_wKD}okegk*&40ersPjROFbAn4tOKn`HA2Bjyk7g=Jt+hdOFCAbp~cLE#yLQ^}oH>CkeK=7ZwDVp*g;Hd=te>7+_GZo9ABC3YutuEh;x2-L$
=|O>+UK$yzw{P-*xO3ok_zPH=nXi<C)YW9_34(BuNYG~9=C&MC-`~D9($8`7dGqKBOXg|L^1_GAlh7TO|HW5qF6>i$t%n8#2^*ZFn<Q6)iQLpnfjd?V
Y*fg2^{pxA#}oZX>0C8pT16;;jfy`!^225Wy6xgvxNdYu*exte&cO|oj>dK$jMNzJ`khjuJnjI#1*@@@N6--1E4jYr>p-N2t7Q`u{@E}}`D}_mYpuHa
|3>+T@nm$-p3w>5T}7=W{vj<*+ikrXhK~N_yk)RrpB$%%HCUEeOMByRRAGp8nw#;);_|pgXqN_#w$I2~GnI7C(C`ACmzbE~XKfGX+iXN2DVdn3#TRYz
GCJUG9(hbDvZ5?X+{<{tY)6eGb_T#vyuwPIo1jy^+pN^6L9vJIcKRGD4ku?I?@o2>X$1^+w$H~~yOjp1YSSrXivGex!gnjWtP+-&O=JZ&T#iWzNY>SZ
!6DiTGW2j}|2-#FtC3JYJc@zd5K-tl2^32zJ=_&SNz{$9<zY?V!<dOF&C&f)k=#@c0`-P8!cr>)CSe=uz?k_E@)SU)nlH^Ixr*uyNT~eaq}{)Sdwe`U
6!Tb%sLKVJC-ys380+Wd4yaJG`g234P+sac30fT4`vM628;3U_nw&$_m1%Avs`JvwF<1(xjXB%m<#J)@dg8uwxUWX9tkXgh0Vj3coq0mfho8$UO5V-{
8M&(v9^K0YAn4i+*ASaR6!5elel@<q&8PS+GNS~wkU$$5O6s6YjeN2ivOaCJ6X;}qV%_8txROAWs;Q2LyGfcpSthhQ-)L#*<aZjFwj1}xW#JnfGD08<
fOs8+p#$SXYR9UFh7j4@s)^~W4XDvoo*G;i@X^R$#q@ctDiSFzy%%F2nrJlia~@cnyB&*?5>FPHjEKDG9t_dV-943gEiTROs!iNE;3%cpnW@Y#!5I%5
&K=RMDpykzY3($Q=&m7y@Oq6~0mE7z(18b7u$yjDRnA2em2l!pHi*2N|KuD`O|@%dk1qx1fVOY^yd$RR>t#%x8VzDcFuB{i>O1(=7&-}^k@~xr89aYJ
0w>C9*M=Yyc;4&fPOz$`3r|T>loTXH6?aq-9Ag{-oe+Kh6Tc1g5}<Da@MWiC`K@vT4baNFpBWn9$|Ah#6sj|I=Xo+GFwW!(-rZmL0>7B9ExgUW<0S$D
v)gt10a?>&7)A*(cT|p8CbDkqWZp|S3l8PFCQM1}X{Fa%ww2e}aZNqq@?v%*A3x+fU!Sk3Uvw;N?%V90yx2*oNCuPlK^$DS(|#EM)faudIc0hHlL9?3
S33sSZJ)y58r#=d{><j~v=yHK!A^v<JB-YwwDKqH7u*gxeiql|h6k-;f6qf~$a3iry{V${9Fc&v9a_aMGdj(mxa^R8fYOZxF7wI6GWgh#QWvrSe`-ZU
9R;X-R$c?$A0u<PPK}Ydz3=CuQ)v!spoL?i^_jBR7gFYkc9@0(Lx2Z6U~)nl*R?yY)KTXL1)?r1Q7~`|HQ0ebX)90?XTrJOIz;0#_BH|0ZR{)=rX{%o
?E{>sdXnHH)p(!?=l~S}IweQJA_Nmm?SUuv-E198UAPODF!6W;69vbfRTRCGN)8ouE6i;}kcyY3fzBT^@r6NGssOar#SQr9Z#toY>{p@2WC4H@xJ^XK
oq!IE1;|nDVtQBuyEYA+2qCv_^;~QM1&edXNIZvb@vY8B%7#l@UE>e6-;oh^AajGWj}zF5s;*8e3+@s$K9l9w6AZE&8&8$6Tm$r!sVU%*`uHrOFC%9I
SaZONxp<Gsz9)n|`Khiy9<t)eIWE~-Tzn7g2WL5NQ&+85styg7)kya0jFgDv(eS+!Lr2Q$4`YkjCO7BR4Mwj<T1doUa{@JfYXl)F$aKMKY9xzbne3T5
shsJ;mnJtQjKnWh=mnNZQ0*!|v~J%H#yr~bOW$Q-b`&>WT<^ZEr110r=bG~Q`>gpVrIi$J)k6^gx|EdZEb(eS@&#em`ot6ip6005Ve<0V=k(jK6Gjb+
<P!&GV9?jACuQyzA||7sd9IX~X}pgIp3CiMc=k@~DXq&^RV?uA@g3c~-A2?rfI{g@t&n#$@C~mLl~fVa$A3Rncx^azV+I8pf^du%aPTi^7YHWeyy}zK
iCBB#XF07@qJj95E<S|Hd#VIiy<mBN-mn*{61?TnzL%tD_O?3+T^dLPUPoOa#1j4zp@l27qCQ7+H05E8<!G?xJpQJd<iAmd#hs+tl8Q`F)N1D_@9nb9
cI;Qg&CgV7s=@x+U;iza9Q8|j1=4tp_5=>43VyVu5TNokoiM~enDR@<0cjuBHy`|wM!=ftQ6hf8*xiYe43wF+S=fh+-RvJR?Cm^&j7%VZ$Cr5@Y}Ico
#I@n;Jk!qvekf}G1+xdI;&zZZ1}zb7B5h!VU;X{`k?1VDMdn{_M2SyUM4fFE>13>h&X<M=VrjMaME~6)`)#Hj-ox7v{Xh5^&9tx-6G?^IJFSIU>BX5A
s+;YJ^Yr82mhvYZAgLp#48(hukQZE~^FbI7knK^~A}?@b*;WP5xr?(5^v#PHvOh#e<D>oeJM{5`<=heSc><{&g|4Vbp7TfW)`G9bI&-pq>`}1>Yg%Z#
`on-VC3_$$O0ag|*2yi;3T67NKfsED<ZBSH%u<uc+a(ofvwPrp6|;u*!X1Ld1{=;AHhPNrh_1qanDqz2cZWa5c^gC&q;hzKp+MRlC>NjCAV+A1g?5Pm
i=WX;8U7sv*NDJe@9*s*bhRXdNFCC3J+Lq6+bdv6xz>oS$cfkm{3Pp`(r18SogDIH24bmh9RIVsMZM&B3<UXqK*AwC3K1NI>Wa`o^?17a;u|IAdwhz=
$y$6?Kh=8qJz$p#H>3_iPKltf_AO3K%)R#B@7+BbE@}B0m$-pxj~>c4o)WNm`a0=6A5$(n`#`AINiS5u26S%fBu&#^4fC%;EQfiY<R#Tq|M*57F0@g_
_JtUjD0lD}NW%fwnMa<bK1Y?(Mp=R1LR<>~IWd=8;Q`<3!0?8Aa7}|D9#UXUe1(lo3ehFD0);4l^pR4qskMW+%B$zx=`#fq4FpoRU$8)zD(riL*zCtC
O-L9ea#6d=h)+ddHLR3(#{ncgp>MhMxOxG|X=;8&h)*<K!tm-~gyWLhirC`iRiT}1$68(iHGCh=Mn=bCoN^WO?(3vg<MR$#E3D60H8K>`Rj*>+VUT@g
yza{DA*zgl#!00yu9X^F5=1?;wFxlDg*UYJ-y9LQM1S};f0hvUA(sS-=UKNzbXxtVSK6gvoLTR#SU!SFn%Fqx7iZtA^!ikmCHdR1T^j5$0R4K}RA!;g
7W(#5HK#mkH-fT)N$#@xDF+Y33Ue@ZQRnZ9`fYGWh3R9M>#s|G1{>QS=H<5)Iu9!4?Q%z<Q@C`3;mA#8@c3~qiUY?Pd3xraY|`gyN=tS^1Rqs*)xabk
x@+~JC8?i%@hG(R$!!rt(;aNP%V`>urK3*HPBa@CxMvY0k2L`k3(t$^C1FWgH5KzmZG<{mKg3bk{cb~Mqx0guJQ-|j@cm%PX?&P4Y{YUvsg?X2Det8I
T5Vd*PFV+R25`?Xs!wYoL=9+!5_mq9g{qmf>#1Um_?G^&J|-{KY%?TWc!d@A+|QGbOY;i4rK!bE?D?WuqR*2;HE3t(nF#<EOa<#koV8!*Z+>mGggvfP
)=AO}L?~49c)t29+<Hv~Nv4ykm-&45pX5mapb&Is+i5X~+Ye0oUZ^1q9l!3RLw>*rBqD77z_M_)Ix#p8kDokd9}Dif9~{it2ek>I-ZD+NZ}1Y>9(Za;
ee+5btY&U=x+^ze`}W1^2H=atNGA6{R~?`^qVA`HNP~5EydN^vjwhBh2{<>5#tww3Zqnr)ps%#LWm(st;T~~xw3a2Z>fKuA_sfib-kgARQ6p457YQj>
hx;uVnFYZE!FiNulbL{&Hu(`*;2EaQ_L_O${qX>x-*b36=~XJ7mW{QA)iIKWKX7mm!JK0GUR&V(7r3O<l7>w3yq9EXUeK5snn2`Cdzli}>EXqe0rYNv
w-ib;TZ|O|8VCrV=d(J0JvYLR@S$}I!wLf&AAkses%3qm9r#gz*Q@pM<Pdc~S533UY7Q@MX89!r-(d=<lzsk&?{$j5*0oeXfODHCmXrKc3_(GQuI%j5
c){M%%D}|s=}f6Dxx4=RNkB~=vhZE!*iM?k>p^3p(>C?dgD)qzrlyqQr@=IU6&j**d7L(mvDE&U4q-p}kTRBkhs+;-B!jT>a-it|$cjqy$X)u(Wr`au
q*j&jOicgmdJ0Tt^G)$@P+K#7%3HJ>G5tFyf{(^Z1F*a`TT>GIM17NRI|DL5H%6fN0jBeT-^8TT5pR)1nH!qNu;z096l|?b(Ilt(5F-h@5dKX90o%4@
ptk6#2kB){cW=C1WJ=GX#Q0qYXdfXX)*q7$*e<y)()t{MAbPF_L8mjl&Fq}uw0Wr%5jgNXK?)Qx(8@p2s77a&!z78Lni*hFFcER+`YfSo9)~cJLd;pS
BoFZ_s#n=8yia&y)3dTq%$h!|S${Rj#~^pN@s=-P^39VT3}bS5)zZd4iyz{~(D)m~J^uf0mC6S%glraz`l7833rZ57CaoQIylig76*;7SbNH_by&*v=
rR*yKg*-s7ao=?zCxxHl+i>`FPN;@wlMSo)0PXI0<p>+E-C)Ph%^eCUt%JV({`qd@CkbmB-iP*ZJNF;Ap`7oA+^=0`#%6lGpaL+EzVW@XlJ(BIrZTZ)
xq}poPxF!$JpwK!G%z`!$}G7+@c7lxZ7TWAcJ2MpOtD(3r56>q6+InS)(Sg_A;xHQ<jwQp4c;iA0r(e)<c}fjsGgkRmYOjEO%WcX`Dos?v@ZtW#Z!2#
k;>%Za*IFNVWD}@l|?@@clJ=+2=wtRF=4E-$k^Z^3D23SknX#z4CY&sB6J=SRZz_eT+P#FXm5mP%zi!WYlUwh&8tL(Vnrtcu~J1%&3+EE=WC{qJhVBE
OnTjKs3;$hM9^ajJM3>{^X8<=#gLqBO>){`tyob`NxWoVh}B2l9NZd<aZM)R+yjdQABzZhQ$M~}{G~dQ_F)q%HYop|%rO$yPQm*^xW7xQ8tD>@M+dm1
8Mv>G@Tu2aSGM+M^s?Z!N>y-ybIJuMedzT55~D$&vo8SR_}DAey>Pk10V{l)P-lIvg)E_7zSm&bFl2Ej=aKnU3OxH8138HT8A3f%c6^*;svzQ~;e}dK
>|9})vf<3k+IZ<T6L}nu)}6W3$DrQ5eYQuxH<*MB%9Afv7}JKw#PITFR%wl4AH|n&Cp*cTC#^?0OYKVhR;PN<w4~&c2%OhT(z6XGJ|*+>eYrr>EmY+d
DU*aWv$t}y$TIRez0y$90G?g@hFBggLFDIK$}=80g$lw8W_+tfZXdmd0PP1l$TL9vQhu-$kUa|D0T{1!^O6{(+3**EeO+;GYVBXf&eM<JGs}ng>(9m4
s>n)JGbLLl>KV=(x|#uGQL`s`ztUju6?82PaQ&fn4%W32TF51<4^qLH{f|d^<`E!%&qd^Jo!eI4B@G#~YKqc3rq@)|(T4cB1f0tb*z+Kmv}K>`enP})
Ya?~rWt*Ux{pi!Y{sU$|sAqz@!ce37`g3?+fa#TMks!cFtmS=K1QlTZ62sKsqm&Lw+(PbYw!lIi7i$D3$-CGmMV!{6*1vY<onwOjluODs;j&2!7IA81
Zo{pjs$lM<c8QU=Nh>^uO8*~JJNk^`ZdJ-9o$@l>{=Vz6TJ@t47zCIUlI$-%W_!%LC(x4A6G9mZ*5i@yWs9sW=tyR>ra{j()=t@5GNG*k!am?(I>~C`
5aKikTsGt6?O-=6K`TqzvVr7M0a)n9rP@$h2R46idp;}9x6~!5a6?P69!Toy6bT!a%JAPXT(P&o=N+cpM0`k@cZx%+e>D&$%Eg2Ah6@+-ox+zTbk6AQ
`C`am#%>}RG-$k7qeAZ8?VzyXm6N?oKQdQ~ZmK$-3o-3$ci`}M)o!nyqL@=EOgv4@@lbV^H%Ws-CAFfyv7a?)<XTiWxbi{<2V;LYkKQ(UpWtZTpodCT
L@V_fEX!gj8bwL*4E|D!Qm-JhX-J0R(0sZ}?y|i|zR7B@ernj^Q3FKU$Oy+mPLW}IAMZ!?;6^lALr8OQ5RzCRQg$b+pfG20WB7xA+_~7LSs>NI7c>=a
Hwhu|qU|Z3NpDn&Ff?I~Lp??`zd<3O?^|cDb+!RB+=dZULzHUlxBbEtk=tb{FM+a&alxWL=S&xa-3rU)P^`RMuc2r9W!BRuljTI~*}($lz~ev^+|!zv
WDryr{x;M^d8E=mSXrlBiOJt<z+UJG!(?IRqr;PaTs2^XXk0c|+qEYHQU&v31LQt(b|G*&_AU|x(mq4`4YU*u4GNppfPn87idAi*PzUaGI<diYItE``
dxKCpK}T(0VUa>N#UzPjX}z<K<x^%mf4`0rD12P+3lDoJq|<&5uUvoCIv|p{H*ko;7q7Vq>-kQsPI>ui0CPTNB7RdqXo}h%-Ib%J?ZkkgP4>Mh$|198
s-05%ExGWU8rPel5X|Qn6qehL8ppP-m~?OZI-~>$+oF}Qy`ySG#f*FYHYy>rBm+HVf8>^p46_nfw~S?QP@tWQrhrWJ>D{qHZZHi&oy+I^`#~8PgT|3)
)-DyTx=R%3dUo6)3yV=W(o43>aK&q;LgpPK$z)P9cVx^9QIBYz>BfnEG`3M!g?sASJN5IIja$*cK}muCwE<n~lk}oDM}oA%&~=<F{6~$mwH&MFl3E3h
+bo(b*AXe+;)UsmCf^x$D9ZMfF{^_<C*}074g|&8gw}bWPs9#9boi=6j|aKg<dZx2DdLz4DTLqd6ZZp?<E>O+xbCS*Ooq?zh2=~#hAQ*>8@9F}<<^w=
XlIj`fsvS=v!Ohv|7X=l{Qrqp&WaDj+-7Q-cu+?{c(a|FBkhR&eJNgB;<GdF)9*g!wdqxYvr6BK!BXDn^DBhoSjz2|)BYE;P<(FaCG{Wm7y^_FK^$PL
M(>3p)KmurV<B*?KZh_Fug#Bgb^%&$vZ(3NQ8oXC2of8^o@nBOtgiq7oCT}=+^s~(00G2_0+s$VDMjRwvBYQl0ssI200dcD
"""),
}


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
