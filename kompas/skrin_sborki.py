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
{Wp48S^xk9=GL@E0stWa8~^|S5YJf5?Ee&(cwGR0@B6?0qp@D)_&>6$CRO-oa6xbt4~_jEIAU9QxPWkgT3A&j!g6fU3uPFt%tqb*QQ0QnQ0f#ok7STz
fjU!N(J5Q{On8wh-*;y<V6w^80zI&V&4F}}IF7)!iKw?vC)FWc7*_I%Nc?I=27xAoJ)4mUCC<nl1FKCxz2nP|%MGtg-rd47MEHXlgZ}XCIVaa2k+)vz
P8=EccNnebL?~KFKIhdEOJ#sXL+RlQ$S+Jd{a~WDpmOanVpBz^{mp<=*_cofKr#uTou&oj0nWz1E#9%qnzV#VO5F!;a4}CTL7Cgfpg8bP1NpLc`C*q|
Do5*82;8*zAXw3jtb!V5oW&QJsYSlszcqtUrJ%S|h(s+uG2E`s)}osAA0ETEwZtC10TN+@4F)Vo42D{d=1uM;VK<|T%!b&?<S<DC%@9BH50z@~L-@Ib
4k}pS1J0*OXO|L7bm9n3cC=jdFOUtu&Ri1fo0pMtu(f-hhyL?|tUZk$Cs0M6T2Og#0_qj!cDXNrLoI|m1yYoX5Cq9i<#W59G}^pb#KWzE8LCWp6--L3
5&X(~9GeG-B|;$X@nJ|Y#@2C}t$usbk%xd}aXnm?cqg}K2P|}<QVD0KCAqB3Eh3NUc^nx~y)h&~y@o_%5I~51`IIHhfdHp=qYK1mS_;26ElJVs;h<(#
5jv{a`MpK#$Wad?SNW^I^2mcbQrVwI$#EfmE4A;$?t)b<f*7^bGj{ddU@~6z;ThXar|A~EKc2VeUp9{O*EleFG~UTc@JbN#8t3L+g?mUvcEV%+3X<gy
?PQ^SE!&176=+r#PEkqJCWBwE&_d?HwpvNU5rd~s3@Kwe1zv)xBe`~<EtcR1tjEen9#b*!-&m%vMz#nyXvd%ViGf%(nlD}wtdP2n07+wqvlA`F^uFVk
|6cnjZ@q_V{^c$5Dc7f^u9}sFS@sGvMW_q07-RSxy`juQfFu0A7yaZW?S>vAse9@rYW8tgqKGz=RV8m5$N9*(eMqz6Q4b0Y2miXcO!j^Dv9x$s2c9eO
;rxf_KQ4xcp7t!T12h+)Au<IZS-BP4OY@(=`xZsKd8OVNXBsdLo11!4X9IoJSkixHr9>|mJdz`W2!f*CFS}sU$HV=7h2Fd5ZLzd^XiUCH+}s%b+;mrF
lh+@zL%L>?sF^crp+2a{5uMAyldPc!V1xej$gQuNmg^zjLiW?LYBYZ&Vt#;C_fEL%B)j3M2i6Biv`>I05FW}sC2&V{#Yj4}2`-?e_z^Z+#y3GS7%0lf
8dT~Q=NHyf+ToJU7+MV8sL^%t*2$fSMuyGy>I)*{X(w5k5y(vCWDviDc1Y!LU^RAQAt!C$I*kkEj=vHG_*dNx73Lj$W^;c1OJ^pM(x921V!~kqvH(qC
3B5<D%Fm1-Lo}IO2JM?_-K<?QW}z0Gz<+F1NJYQ5bG7~;X;e{&Rh9w4B6clzSyLBsOJOaZ1rC8$!;Yj!U!lXweQ+P$m}(g*D!`7bffW#@mwhd}8(_2m
mxYV>^1--HQ2c>&*MK$$fAKfB#4<|<V&y2j4qL135VE<btjgOsp&pmRo6aw2b=MCr)m3I(kD0AE_?5V0D$9j`mz&7uzs%-{1oEd)yt!dum`sxxLERoP
Y~37_a@nJ!&I?O$nyY9es_%TU+mOzv)h4fX@pRumTEPHQ$8_;ta10LTvNUcybz(VGavaZNO?|e4TNBO4DaqhnrOswRK=_yxN3UVS^zT~jq<NDsUG;Nf
FQs-w&WlZ1TFOjTyKM4EXgfe^YpE{y%!5P@5wq&`Gm+uDDDL={POtMUG|_ui9T5_?d-^`OF)|r{+u82Gl@^mdg?JiC0aojaE>@PaFN=UmErvsjC}HG9
a7H_E7W^hO5O1JtgPSfv4`T369J?^83V+ei#AMghE=8K-n+6f*zGn}zBkb@eGT3`;-v7tOWVN_`uN-0vYij(&J1;Ksomj@0ElJFJ+dJfQ0%mxHhln?C
@#%ogDQCq%SKg0=-<b!H6!!EC#6>yvsIxlw``Qga)r%@OxE{r|T>1WJwpf&Ts82*vIP!p+p0p_CPs9hn<%3FzeT#kbGUyQvxCl%B$UEL8_s{s^Cdy14
FV)V4yIFZ!!%whmuuk;27K$y4^Qt0S6oSn~<`NJ@dIf3Nu3wP?0xLkWt?}i{(Rp>rmAg#7HBaotjkBMKW=@IcLBYXNCL5R#qTR(^XUg?K@OZs=&y!Qk
`qf7d;lmiU(>{8|u33PypW-U2>Y~dW1>9M+<&06GVjh`PBOLIrQP1=sPRvyUY(ppv_&F03{_vx1arRuKSGVNUwZ~tMF1$cyOwCB4o1s<1*b17g&KQbb
oMK|(WawF5W5%FTgWkTGtZ6p#>NqAs(=5F47a)akr@BE}fUu=TYRIVM_%Q*PWL^dA^)h0i78PJ+KY>ph@@AQ}ULE!=(|XnydtX{XNG-k=+%6Wa9dk%C
$I^zzlX`~8H7z#145}{g;ahl&d5a9o>7TG#*F<@DD!Z4F#w-ob;xDn<mTIM|Dh(P$o#qH^)4v8wr9)iH$3Op*b|+@7U}PzdsXL%-ubW^0kZ?%Ogd&2(
CuZz_>~F=Guv<K2J#n!?m?!?T0nEKS(Eebp{g@^|i9ToYOG<gysgZC^iCM*vA1yQEZyt4;)<BNRc*rb#>Ttnvg9WM@8tAXkk#03Yf%G;(5`is$q|hNv
@G^ygdTMnGFFuUGBsyhdHxFI7C%23UR9jsC2TB8n?NGG8@LSDHIPnt3(a%x6x~${N4nFWsy~UdvM<j+dvJWY#Tl{-RLvIF2Jr5FBnbS6JG^;)+Ig9~W
Z;|8gqR7Xvu5WAgN(mTWuzC`?QoHT_-=mcKb|0^v4(S}lI!Ee7tV0lOYid`y>WO?tZ`W2#aVE}rR<4@)vQV^KAL$hcny`lbODh;BD!=I-ODkOWOc^^L
JcYs__oGjZ6<l6?q9=o39@1X7&BE*PqwvTa^{_)u>{ct;m~AT4AU-%0TI=NFw`b;74rlD^exF;7B|o<z;5w^k<++Ah<O-_z=OW8>C}kCl>KXatYS*;$
g?$5`S}_jW()je`yJ=t<RnPrXvsOa|p{vR{+UwaHeANiE;B5z4T1_ze%Mu&-4f`EqNO^$mj2{qN`x4pXC(H?`;Tx@Bi3ay!*8)|~wP9G?B6H!4=nx)a
*jnGx<zC<H<C`0NS-tTJb{?G$#O-cJP=(;2W+u30xB=xrr=@)~UoM<rublQM-}}YzcT#7(MW2+C;j6RGKcV^m9gojA@h=l`ov`1K5TRr)y3h)@b#d1c
d(1XaXw720>4NP9MFOzjKD3LCU#F}m2ebMJ{{RVaTOP@X7`-Uh|E|3w_~_7d4&V~Zom{>=2))gH3<*1-;?{+|jO`SxM>Uscje>m*#q?E3*>;R^3Mc|u
Syi6@{XVt%V)(!f;~N7ogsLDJh41{2bHm_8k%J0HQ%Pp~j(ugyIDpdw=wzdtYOZAzq=AhTPG)--@t!Cp0u++r`RBqKG~-C<<8G-pQ9GNjflnZzU0%1i
YhY+<1+KUzg#rylbz*;y<dgBg!Di+czTGgzubG*}Z$bLEQwqwkcK`2@P~V|jCUf_e&5s{(y#hm6hKlVz&Ma$y4{*I3d-8PTOHf&ZB2^(E4k@vEGHyw;
^S)%`eh7gf9=2jmC<%SkV~d`VH=?sI(pzO?@LR7zNWY$v96`IvkUzi+M)5*NxUTuX-ff=3<)VkRA}u%`^m-wv8(a1qB@v=m7G(f=VT%;V-<lYnDIBlq
xeZ(SP-v~`YHN6PAwF{vrXam$=vX&=CC1@T_=E9s{Fh02uistdQwR4p*>~Idb<)kezl_D}Q|sO{R%OYaM>0SC>Ug&0#+$<>;{afBo4O$#YZ~X*fJ#Ff
-y`O|h&(Hqq0>EonRqE6HlI2m6(UIj_!#CJHVDderOcV-@MVo5=wPEn^;lpkSx(Ab<g5^#s6>r(e1S08^!5S^OFz_M^wW-BvJBrnp9NtZEVB@?7ov{2
Wrxp_8Dg$m&G%Jx$+E12t~j|M8kRg>?)IjaJFJfM?Ut&7q-&Lc%5|l|q6rD)%B(Rq2MhVHP?ENlu?=B?N?!l3DQ3tKREloO@w2Zib&(|sw|mM18ft7H
mXKj;@Hd#qGiALZU%LRNmQsE$^St5U;}CV$4zI+&2uonp7(gR9fz}5L9FlAMQcI&Kb{cvo{0-aV)}ngk_v^w{{oF7!jqzXx-ST79rOQp~FUblm$u@|!
m;0qFVKEBAj0i<Afm>JPU$slYu-X6jV%@oVV1DbBuOLD3re#5l*okC(>}P3<-zI6eS-D-IKL~|(6b#1Eh#_9%Bhz_K*#tAfiREznr^YyyO;)OvJYleU
!iy_WKS7fZ$lRMN1xd7t|5fN^mRF}*57z)4l5{=4@a)2sB2Rvh$#ns)T}Z-Bv26zI;yo}{t9R??*WXF=m0q?D<PWf{y2oRN(DxnIZv`-10#`vJly>DK
39w&av?(Eb25kH3(!PIR;H=Eem+CwYSO@h7^`mQr7$;E<kw6t%A4Pei67D?~ddqNBPr5b`XnSxgjgQ+Mz#&tX%LHryi=61k?IWsn#y)2~tBSxx-B2Pp
;YSu}7@RBsx#5&4MKDYhkVG_}Gp4b<w!sPUfq}jF!4+111yfCEIg@o~Rn*ScZ+8H6r1=*0=lm5ogQ0V+oH$)I-L!KZXTT5&*bTEq7}1`l^gk_+lk_zj
DjqQC+z?TG5=6g|=B=oy4V7xNoTc?@`>VXGM%Hu!WqIam-O!gH(kFI&pM-_4)~>yTG;CgD-o`o1H9N{!dl`|n9!Ms;q`}h2Fw=Go-sUE}FG9d|tmyxm
1L7RV@*smaqfyC^6c^3>-(i_SuD<N8{0<=+;3u0%0m`14D<iRO6D_9Up-)5W3~z!bzN9LQct4DYLdB6inY|M&Cke9gN4^(4BD}4F#hv_4Fgo;NBQ_G$
UF}zIxIf4YI7E8Nw9g~{4@Z-X2nMx7VKO`>(4IWF@d)oD{}M`awp<xV(L+X0EysZM(&w_$tV^&i#A?_54Z1t%;S>a2otX9T*)yWEb+A!EY|u~sl+Gm8
N&+EI)7}W+#Iph0h$>zROzLOn*r!c#Z&~5#x3p#K0-Ckr-%#A*Y1d=pi3GFoY1k?F!p~wZzW8Ph|J1z4;aMyzoWz{4s1nbPq?&R#uJvg>&8eAS<Pp<R
bb0W&#aZ(|l0_yol>wEi*Y=}|6Jm+GFU^`wW2D01=wK7&m^bA0qNX;Ep?MmH4+QX}P8=E>^VtFVd|jGJ<c@#(lZnA36=u}LPPI{FZa`ok1;&9NT{e}H
udv4<LX%Ody%T;2vA!g0F^hLlZ6lA<XK{X#Q)2~?g?8z9$<wFGb*hP3<a$_?e9s`aJ%`#L3wN2jWhBnYSgADjqbr$6e~Ae{pHWXAPRZx&lJ&n_r4;oI
A@~?)rW{!=o!z8oWd|c<IT*}r0yCnTOjDIXo+4mHuzN#`b*V~(t>eWcteJ4Ry2Kv>z9Eh7fWX&fRS_IMd2$&!nNB~lFqe{5{l<@@KoMNKt})uYnG#jP
BgrETjDb+tkqC4m5N2OVE$Y{SU<l{ol;VWUJ*<WW5&vpY5VgR%`fM`nvyqI`*pF*~%2>vMhqm*q@!lqmDJdrq0e0sGLE#(Tw0qQJ*Gv(0Yup%}jr1!&
fG7*4WRis|DdAZjLZGwMi&lN=6aH@>8g|SHsWl?j6<gYj(Mo7V6iQH*s}NfVE(Mh1Q^8|aRytiNrK60^3q7WYnLifrLsC=p3H`N}U$}9dotK(fW)}94
D&bfa1{j=UgdnzY#O(V(Fay3Vu}YN*h6R7<d=x62<b;nQgbtQp9ldT!e`VpWe>;&l5rt8CN66%j$Vm6Y?%6i?tQP`h*+<u;TnG0h!luYNZwnY6R?>#K
`n|~Eh1N&~)|AmM?UXit+c~EwBZ@-8dlUl6ZIviA+@~mn-)?4sLXjK227r1@q`XHl#Vc~ljQ2wFj5gX>4PIy$dFqNRRmMgwiD&rS6>2Ru=+t8kL?8yL
M<BZI{Vgv}na*t`;t(n^_eF|Mww)o2X=z4SpKz%!fzVIWqmTUIh&?g??JDWy#`Y!=qj?r27$fr~faZWIPz9rYC*y)^KJwFqNC3%0-0<scQ94hOnpnZ_
GZoU>@@~46*3h)H|7g_vCP_t?ONh2fAQ^<x^8<A`GsimXjsvZFhk*jdpRAM<jh;nr&I1&V%+C}{O0L6rg|b~UoNa8U4BEb#^s0kHWgBo(8Dtuj;bQ^I
=%(6!t*GfYFiT$@WEOWx1(X}J-mlqu8F%&SZcT~g4XgE8igxbYtH(gC1tQhXzCRRWW-XQ_3@Su2@^<i*MmUCS6Nrbj)neStBXI^Q5m+Et!yuht9lBh$
U`zADbw*?Uo`8q44P<R~rCxvW6IY&9$K|Ax7L;gWn4)lZ`Md52jPG=0S;we3)uuG<`jmlpi0%o@b$`XAx?K}+&Q4-qr;cf$TXQBh@?`ETd|aSHj4GfB
`t}Bw!+DH6916Myt>Q2&kpb?y&$ysL1@XNo+JJY2Z&ncm-lQp0y$m4ezZe2$qhRnL-^k_-qSxf!v%++8jwrh24*b@NbXkTP5^Usi#|9l{l@6a@&vF|y
{4yLl^MU+I+jnqGH&r%rPIAy<pj0wMr5l~%jv`#9<_{6-q}{C8AVP)J`KAk1lI7XA^WlZq3jN*+9<tv-vTNhQHS<A*!x(=CLp<B`<8ONk>s{vUs&kJd
?<OF6MhS9kHgzR8Iv=%`)T`x}82LnZ2!4aK0~?z40`-c`t4S>Ar^ioQQY7E*@`k**<wCoq6s{@~6>}GuPLnEO)u1|KVD4}t#9_oP1pzeCR=9bgB9-;I
<LNVZ=(!ir*MK_*`K0&bWY^+_x$PGTvXgv2ZF}BU9IB<nD=jB;EHQPZH*znGfv!;39$sxGS%O=+S*qP1R4_(^+SV59+Ga^)qYb1SF<vb-#cXmMXi-IZ
TX0nQ5BnxM9Oo!~rH*MCHrvukk#{XB-VW=iA!}5wydc-SxU#<RGZg+cG^t}wEt^=T%f!XYeQwp#TMn@Ucw35wnY4=nhClTYHdqLuF}QGkUE@jkPccb5
H|Nj+r(hJW)y(%eW4QEE)r$&X@X!`w08CEoVJJBi3nC++mb7l`t1EpSc#_Z4fj~B?)1k0LIV6=`i`I!zM0BX&yI+#9Y!0U-8D?)sL-b|zdu-ZGs)Hgr
X_eQayg|MT2xO%Sh2DSgm%8(^jMokk$1_Z#OFW9*?_NEuw>PODBSNTW-)JO>(ccVlf2FN5nPw1*qu6yaX2jK~##dfXAs@!!R(XYJ3KpM((xq)9!V@BG
SWB;AUg^9eS+=QBP^6hpoz+4k(y%FgN~n?<7qH`N+v36rBXMk3I<icH!1kj5&_Q-mCEN2Qizq{=7Mp7_^JMkINF+(v9~!<ehZRV|f7j`;QkN+0{bNQB
^8DG#+_%OPMFIpEA1q#_JHo9Do6k-D2&;0NBOczGC6q_WdA)rIMVQPP#8qf~*<4pqkIndF+r_N#;%(~nj>{<FvqFGaaY9y+P)lZ814erQd3cUg#A%nx
Dd#<a<q|Yv5en*6#_Jl#rTr!s&@69etKHD=QuZYN;NdTK1?9TEv!s8n+(?-ovoEe}=QEQMll(_z)xWW~9UJA<SsPh>Rub#xbJseMP5(Fbc9n9!U--%f
m%T$HFRJa`OfxE{gDUaNGW`8KT&RWtrPiJy(<%;Ij+rbTMsz7!hcBt@7<UP3>DywMV>`z4kTu0*cimOW$-6j*;0*=qnwB?^(Cb}61opZ*97{UU8Bg5s
p3vk!>K?1)X`%02mRTz%Ca~Ph*UJXT@Ag$m7TY)*ixwy^MSzLwH#42zD>c)?1_2d(yKhyI2ESbOk(MJig!y(GjChzZahU!AUhA~;Megn>l7qQ_WZ97h
fVSNNZc@BG{p18R3!a<&>g^Z=itU!JlK)EMV@JIb=z5COJQj=L!X#a$_r(%NPN`Xi_&6n9Sl}){PuYwz(&~Fij7;!>@+0wjQF3AQT!l}}|3iip`4#W*
9EG}z-AYv|QeX_jzE>x6#!xvr5}h7{_$8jxAXBq)D>Qw>Z+sX$_iy8u-;!nu-q6!WsZG<OVZt)-XeRoXaa(^bjpk?9L}3bA#~Vw2{2mhVKS6{2%rZT3
juDL8JT^E0s~LV>+rn_)jVluB=}kCVbH+m0PX@_KdH+9J{Fg#B1qwrP5@G*qRK;i6Q0+CUG@kyi7)Cfd9oNU0%7V~P`31AyjU@|BrWM>Pz{n}@x3vUS
+E;xni_yxVOB#A|ROx3QKa(*)wH8k5<`$7fQXUxm#dKq1i))x>*Z=~o04qwt3U-!i@CkEt>a{>h(46UJ2EW~@zcDek%!j_S-|IbFzo`j{)%j>CLr<d6
)58D`8%ghTZF(-XrT%Ifv~h!+F<&4zhru<#ogWtq9p3^zqq{LKrwLHRpBEu#+#IzBPzA{3w2%S2qI@hA_bPr6mR9evmmgxoW(5RdN#8re#`Vex28<*;
v3Z_B&Hl~>)e2~%h0)tF8I5j@ubUWC7OK+I)f;TEvpRzzt)+*({bzn&3^NyL<}&#4r0r<XnO5@L`uRRJ76E_5U$^d%1stWb4k-`GJ&Bs<s|dmC;=%1;
+4}w>*0T;`kN*uv-FJmzeYs>O`nL5q&KQjlkC>I<oVc+Yr!+mAINBNb;s`ZIkIX|1tTDC%p@K2BrY?N3!hUgtZL5+Fl>LuE$jP4ru`HJ%x$;+qjccvU
HE!;);n^E|1X&1D4I~7T6<oSoezGx;SI|V2GdzsD(N+UCg?f_m9`ET0=HeWWM%1_~*wF2u61)N)7uZtPi$0+NZhTLl{&ElH!v)=?7fB}Uj#NZqr%w1r
exomO-Z-M}^Kw@FD-X=Qk{v@vG_WxcmfR<NhK5^ZmAKwck4ZN28_E$*6vmu#bWV&}3dUEa9(!Sewu_1cT2v$FJvcEd+FvEI^a0QMfn@pl0R@!p4MAiw
xYcFWKYxldW@SAmx>e4g8I+)MrC03wroZVEO{3Pyt?0C6$27S|5R9Kh^#GTCM{6wu<gkN7rw?i>%Wg3h<CDw8_gWM|*e(pm8|G?K$jPNN-RuI=7|?$q
Y(?xJ9j_IH@~`F@t1C{my$kZw!4!ySZaifNDo9Ap<VvT*tz`Teu7a*p(nA$O#j`WtM8foLi_ykKaQteAwnO1sH|6&`S+PQ)R%UV=7J9aJ?~kXnS_jN=
7!qW_z}ThUJG_nW{?dY2>^%MTjcS=_K$)zwLim{MJStkkbJKQ}F+%_8^!iC7zgV@PFAEt&_IV5X6zeI4oyULb-}NGwBjg|FKyzluYd3Q1XFNj42&a_N
m+?aM)6<f|Ho}da(|C<@p(L5|%ig%73BbJYbeHt?rdx)yFOKH%u1B}nqmO{<U2n-d9^O>ycHLh~BYi*oGakI!8pG(Gyd=s@#F9(?)DvZ`5(e*R=Q5Iz
y4K6^jrXu3PCv3Pr(-QYQ{4poW5GYRlv$t_Q(W-KvSs#8$!P8%AK#!u`3<eD>GfmVus6g@ddo0h)}@Cew3Jz4Cwmwp`t##mDgOYHQl&p0h7^p0h(j1X
b#B}nXre7-A9r<8c@0EWYlu=HAbc%5C;Wc-U)IH7SZwp%elrf*Z^ZUp7u&ZXxPEyGtvAE#Sl)yJ{zffZ@7W3^b-}I+k~W**Ha!AIqdA`2{zra@EGI2*
)TFMqSzx2xh}>;n>Loxc2?SLrL5V*~!0jG7Z6nkU0dT?h2|ef#5b>SToO7~jRQs5vNYuqaG0?5_XT20y#|w#JR``ZQ4in{iAUpiiV6<+%1mTijYanEw
5550_qEhKuWE4mDYy|svvf~2~*~s^Q9lNg%6xDI|j94lRtU}(AGYq?S)5zV{0CjsoBt?R;H2iO2qp(B(<3KBcA1SQ(mN=hN8W!zEGf0_hVG8~dOJOx)
?Kq)zU~d0wHCbgk6A1md)8Lle6(fW7r-M+|E^EQGe#mRV^=7lD=zQ7CDtP6kJ&gA^U*hbpTHnxo+Mc?YED6ei<_mgI^bkTsawW0OR?OpVVmBh#2@J`6
nhnpnD1_jUZC8G~QxPk;UImEEZ*o^U9J6WFlhf5ByPxac4+6}ul|pHqo9kL9xT6$#a)`~*WkDlLQg`Sa&c%>Y4>$@pv)B<2efKnH$8I-6Xu!!9qd={c
oJ<-n2mR$?$Ej4IMtj7F@Fk1k1W=z~9ujvYwMo-6|JUiNqYyPCgM5(pidN@g69XDveD%?hm0`C#SM<8V!mj1NLU0z|g5_$o72p3zH;;>X6}MS<F$j(!
d!t$0f&c2!^=;wU8mrciGvke^JuPa0xwI(W$S7LiT9fAi_<^Juh|(D{HNm;6qi&;s@|qcbb|4&&TYY%!dJuKEecbYra4q+&pmIY5zL+=wrFi{=lfa20
j_6S4r?Y?80O2QtHP1D*Wr23~+T2?iKwYd9V90vYQvm%sFzqg~P^PS@E!TPkg;mV$e?9O~vxXg)nY67SQYT6mSd&z=P`Kl{7ZwJnLvrD*M=JR%nE7>5
L3a>@YO-H!nQp&SzqEKPZaHLpE|)z1E%=wjHv`c-AzIr2am*3M0_zlWm7>WHiN%lOo-`~7v#?O_E(J;9qLE%fSn?L?nx(M(d|?xQ#&)-URo<-~?f!uR
f>rTZR9u=g6re>mMG97o(-9H&yCPv!-L1=Fk>O8gRTC5yU+eCCU>SspxM{bBp7dkn%YiKt@<pDTFiap`UT(kS-ADqvX*`!8!fMFU%nG)|ku5+Sa<$dJ
lWu|T{={(mbVb`}skC%h9C{E>2!zCGza|9=8sY>{>v0IqCi-?*F&uWCQKl}36~n3o`??ABVpRKCLnht!MM+uJeCMcnZJ<N?sU$uCB&kFw<@U96AOzzR
7o&j~Gdt<Z%|5)JjZ_+quJNSZKob{6;ge8}MEDp`AH8x%;TN3n;}WxmFjBbc!LwzHra@uZpFK2FzauECzp!^u6TZO9J0hj}D|`8&W(oD_jaz0wX$m6N
2MklFu-d<QJH+}5XEbNN3naPC_3*Beb3`mxsSKC2oELjY0@bwMFV;JU>+M9##q1qo-9Y=YTL?TyqMC)2`mdRY9uBHqYL$6i!hstbna)Hbb12mb6nSJ4
f97yBaty&KE{TH^W(Yx*!02nE^5ND1#$aZVkF8>DmWab-N!kkt6?wLEl*Ey7fd@&=7dr0~1A-toy9#)S!Kt1!MRY1q*F^zvmXC5hb!+-0LbSH1l@a2(
aD8kWe$<6ZqpJt7R#l8TG9hZk+&lMdXe+YA22~Ud1EPIv91JN4h7GQO^I=?=RO(zN37{#l{_Sye^)=+%bJC6$VYaW3#iG`=(EB|tvIsg24~q-io*ZEW
+Udi$4c5z53YPPsZ3cU!plJe8j4yB3jDANZ?oK(;2THYqVZn9<Bob6y2AfyIfZ>h;W~~8kE7E041h#shB5=r|QUstl9>zAto#X(g1WTG{|JVACqE-te
S1N5-xHc%1>LpFveqlW}is-!3OIjFN26tuVSr)ny2SojzIf+VyX0vLyeJD}iv;s1T_(!^`PN3?f7mx|#>?=YN4y~P@E}zn^(FEi}O4qRbBj0PwC|%z_
$6Em!#4~Y9ck9|&{f+!NWy?Xk70PV<Ig=8cbvY>`Y2Nqh-{2Dm6m_e2BCx?&d`6#r4em3X2$x&}@Layx*qS_@*9EkT5b1oFro&i?XiQ0awjWJxfpaW(
We%^h$*1dBjyc>ttqH#mS>HTvX$`tZRJem`F#Z_k3vY5>waVUrp@T~9f8ijn9s%n=U2|r6N39fWe^v`too>1Y(tDzjC8}Ye`ldf`7ajMr6LY_lDWCX8
UQD!yu$s%!fd>m3vOTH4zHAR4(-!z(ArPGGiQvj)FtZy18aTt-TqE;kI?}|IE2?^s_F6bCv@xtCC%p>p#?}041D+E(778)!&j}-|r&z4XPRm5t1b`0H
M0-&=G+tF|K07=|&7EEr#nzIkyQ&wv^k*CtwGFT^P&yVIJVS@~aW#bTljU0Om{xXIl*Tqw8_wK}GVgI{yb3tu4UJ4T=JhvJ*&FL_V#FO&3zTqZYMP$Y
D%`mopr(VR*HHT>`elMP6~zNQM!c^u*9NxtnXY0b*XG*gb=GNRz;RK@P5)&^mxM~9JxMGm7_P14zU?*${a5QYj;Ez^Pzdp6T(yC*AZCojK8kpdhby$_
u0&qsr`tbxH|(ftjR8;MqqvSBF9o~otP*r8XZ5WcvBw3nOn0Vde$6UT@WR)#BG(_+8QY~dr0U5`^h#IOC-^#Vm%TVEJdBp%oJniwI4RQl%gI$ay%d-s
JWJmbh;qoVDg>0xxTxdDF5SH87sMsj&Dl>m>+>+!pK>3bCga^Dah(?%Rw<hXhKDB@E?&M`fJ%Rpf$u9F3BsVyHWjM|zoEQ^wIFx<9{l1r$WG}G5|vRN
I@VLVWQG5*%d|>bOBulRK>%Ij{ejNpB3@_<Yf^BJ@szSa`Yyj?G#_K3N=4~Na2&(Is6l^f&+>Dn@_@i-(~^(jxU4vP<(RN`mbc@ePg_*vy%fc$ZZ#EB
8pPfNA6HCyByc;xm_}$&&X{pz?f@?2Y7n~%a^x%K35+w6#^72ELSFdXMWtCf%S#tLPhc2%NWk>yx>KrXe~d(F2ffaWZ;9aBUAS6uIr6}p;iUknN<?v^
7|U>Ff6!PrK}FEKVPDt63g50j14jNRrclC7uMY3_kc%FixOK6yXB*%~)+95v0(%wx$0<EU?&~7^yph!tHjm2mH7}I&6iiINlfFy6kr2`bdLRSGA<}pq
@8F?RWr0KuduqVZC6hEkUZ(Gvx?N<2jgjy6@)>`E>K?9cIO)x3dmFwCsB*}J;*wxp)KYT3&dVVgYg{c<FJ47_t?*0CS91StP~tyn=5QJaqRZn;vdRS`
C){P7Xe(GZ&B9?Dn8q3TnyfyigvBWb$ML*94ru#hq;kAOIV*BR8u!(YOLNMAP2S1nUleo9rfw>;x_U0^cyjt)d{6kgPkCP(fn0I|(KnbXsZCTstApYC
a%%6l0BRZ=Uj&B6W|8{5)&pM3OR*M`c603A;pcb?o`#e-;M;H*Sf9q;6v&C^BsZC^`Fb}z_OL&6eJ4!_vXmr!=tai#Xcg_)iJk_siXw+33hQ~GFo>yZ
30TehD6U=EyWYT@uGumlGGkIy<km|)lDz4U!QEBIEQmO+HnV1B3ok~(h9{ZGpWf8a^9skQVMjfVJ&HYMEknkUk!`3h)o&O1KL{q^xW$y<vEAm)!i)lw
GJ7;q0KHozx@2sGgf^y3EjMi0)`lmms{m8g?}Gwfp@F2JyuWbx1krv^prBs^{a*G24EUzHmw<>7)gIm<b~`V(bk2V}&>f1;T`vOtPl^fxRickP9JIV9
e<l@m&M*x!YYe)suuO`1YrGEAaE!fp2J=IFAu#$fZe1u#Np6walHd#f@$>vo;Z9;uW0bpjAy%xplEr9*tjQY~;2wD&E&oygz7=(1)MX&7>|Wg(#2R;U
ulF6Ni+f0sZmI-M&LTbjZARabaG6sFZ1_K|o~3t%Tz2H);EYHs-uBqSiif}}RrC)CM}~l_EP7}zXzHUi9QyYUNl3uPJUrdHT)()vuPMg}_Du4oMe!z7
9c&9CmuV8Dd5I%qLpHK-Y=#J%qlZb`Y@FdRU!sBm$Fzr$7x5je0OL?)0ee~X8CQvIvZE+^%5Cb68N}u!z758V2)woCs4orD2N+ji_Yn#U`1Gk)7*b8?
o;3rwQcbtaGB5_yWkzd`|A>w$_#%t|ql;zb(V(+5$xJ1JA^uo2EDTMqqn!xuq|Y=UGqXIGG;)CS_fMFNK|$|3;Vt!Xh7E8UOq~Y-`zzDsL4Nhn-|8z%
kOt#Mbs`svjs3uXK=F-r*%VWU(jD%p_jFD|=K$=^#GPFY^lQn6P09Wv2amF~GG>@jS}>lpqR>8TWJe@04u61E2=AUK{+pEVdQu1lC$i>aT)97P4^l5d
RGRM(fPgn#7;f&2vwosX2g8=#%0E&y5WNqg{_Z4jcv5)7msK0k;7D7R*ci`WA&U1$ilxVgQAqO*OEhNrm0qwL0bP;TUWH4|mSn&S1<ZQZZ<sw>BG&uP
C5MX>iaO##D4p%}9w^^K05s6tgRvkJtRRJI>kgdKO>f5C8l;b{R=Uj@ronsXr#gDZe-`a4L)RuOmSQ`&@pI<OGtO?iN@v)4At5oAFY5tN{)frnz3|7K
c_o*Z;@3}P@>1P`p%z1gVC~k&lcRrk_#j6gd?zXQnR_drf_j|a)x@{1HTT#Gk?*!~I-zW7g0-uI<eC5XxsSSl%*a+gQ@Dls`?631D4z?tE*#Xk!JL#p
)j?9ExK}Sfdx<m{#gf)q@G|Zebia+oSxEFcwrvhuJr^wHG>NazpY)12HpBCFc1dE=8u6U5u`Cx3AnZ!}Ai-+@M3T1B9Pa<^@2)s>UO#IRbeyt2<%M9Q
I+nm?)Y1<FSkLzm+wfVblq*vu`qJH}u`>#sF{cF?B_S|aA<b^<zbH_Ttcf;fEV+Qb30cAMl}V2k`NSgw(tY`M9=H`%>nVrG)46c|?Z`gFKeF5@!pP_$
=|HY1QX3KuL1;bV!@I7npl3N{U~ixDMo8DEM|O+yTR|o=Kc(a>{{00r3eddN*7(l_n3Sa%oLa{_pvel4!n)O8$<wdS<J3not7+>SPJS6B^sR$vhZHW9
Kq-BOgLUF{tx}FnB>V|`q2tqH12hs^@33~lz<4&2x$2Z8Q>T`G)^(M$rX$D{$LrD2{(%BS66CJ}bdOAiE$YjZBBSL{-t$bXO-C62nGA32VsPuoG0*(O
&58CO;qomm@vds1w2acoZc>&+2nc<(z%CUht(aAQzvmiU+uI35(nX_dy$Kl_F)NMhV!Rvj?<C8O|NdLOp3--J%oDJAL<{REW}FSEaE$2nwZLvHP~puP
hJ><Go|7lxU)TE_M&@Vf)j@Y2k6h-TE7Z<?9oNN{qp3NlLF~mg%VOX~3&p@%c?dD}a5zyCGu>6fh?9bNy8{Q_YgMA*aCE))Tm?kE%;j%YE2*Kb?U`3R
#VkBnu?LkL-8IRZqLJ?099)lIczP=W8D)ftTZP>#Buz&;bVm_9?I0x-Z#U^TqjYw;K{0<Cuus-*x8th&;W^~;=!w|nl(c`6QOzuPZ@TsCj(?$@>?K{O
?+{Cb@UUS{$#h`APE<wU)s}*KlMQ(<HtodlD&1@l1I6Wq<AK!jS~~Pp+xLk98=AlbDFT0PgMbyXf1t%-M@iaMPCa(0m}g$hUtR4D=nsu8Sk&~OPXYW6
R|DogNwh|{tlbm8`oh$%=?b6xU3Ls2S8ygPYVUfmKsCnI<lfyHEJD3TTU1W);s}mhNE6K6&eNkiJ((9Vng6k=uf;B}D|LG1!B4ItA`FF_nZ9N<>p%gJ
uosSEj}HzlPnJcEdo!!`_>+z-zlKK8D90$p_-=VkyO6okXD`0uwCYe`(ieQ=oPq2=C4bmwxiUmhYCDEpU-cv>f=!fOCPle-dN}C~ji687JQMjD;KdLF
>$-8tF8`5IH*Oli4ai#Zhu!DdVuF89%dC1VyswvK9sTl4X2#I;M7MesB|B=FtM#bdo&S~G#<fR%uD0BG6Ht3ROc;*p#7?t!SqCp}Q{FkMV^AdjHDX0u
7ED&L$I-AKG_JAkRf!~$@FJF>oSq9*uMQ)HkA2IrbRn1jr-122bvWqSc`OMjGcejX2pE=TKlO;`xVaG%^=bSEPd+Rh$|ujFh%IQxZp#GJv27tj>|JPE
T>Agw)zlKl4*}|y8qN?EOqkog|3sIK!f>ydXbN6IZe(h|63ZsDB=V6f@vq^Gp+Eb`mpdIRXEFNqEie^#Q1NH66!J8CG^m`y#FM96$sJ?~w6^i3Jw1<h
EyXq3->~ZbixFt<@pEt+s<A@CPn(gQVHxRf>v6@_fNxy<cf)uCr|t<ZDVtl`u)XQR=B`Le|Gs4VcxvyLHZ=y^0MwM4IVSpa+;^X*1_v<q&lk+T=J+Kt
1kpQ36ZJ5hY~eT5kr$#gFen_op72M-?{r-I)n_KxC<<<RqKQZSKgIT?94=ijyOiWRfPSCI;Z{B7`7|&g>qJzrZ-V!&<zp#SCkz;9u+6FblJo&aFJ^cd
<tSv&qtTz9+$pQE<;{R$0W+;v=qzQTi%trQE7E}5$&=>0_0QSTXU6!|oZB5a^XwR046Yz@!Pzn+em?U%X<YRbg=Z=#<40x)Yhhoe%QE5>n-$+VaTaKi
o+_P)4*4#LSVCP;#q>s%75}AE-ZhB{Jck-8LeUyo!8mcfftp1wK0uKVK`tK@X<V$pdrbG#{EP~G%;2RX2b%`xmq+hGrv_y8E~(wVD1sP@^<;24QK~BX
Ejcscu+dO0TnE&;C6pC`qcjnIvx3#NH@Gtq>3N-Qw=SbhWN&g&$lTg5*PuWYJ`neLM|cM=V0MLvk!Di625j`FqnxA(At_<Q{`>cae5#v;JraXpni6$_
Y&<g3w(%^a+6HKhq4Qi(lxFaG*-l>f!kQzoXIXIe=o44Y;<9-TJ~aLx%z8Z8@r$uc91Ys<Lih%G8wfba$f8_1YyPOP(_p#qs~Gj*imZHCTxbJWVf1b7
Amv)24U*83cTq#bv7t_JkE?tm&)c}?KmP1Sal}YewDnSJUTCWB&ablPxoj_nWH_(SX6=olNISSXksr4XDB#%eJ_2yMcb_9xpynho`duL!3|5<F%=nMe
xR0K<i_GFL)8YTgXsQ4$yTrv^_jQ1wQJfUhd<3XrNNW;jR#l^qQv_nH?)6RL6vKrFz=;kiaZ}Y#TByd(YJ7fo=(|93#y%or@YO+NlVayBiQCRa6a&w(
5R@(+<yaYUvWOV;d!{N0fE?NBr5V-sA@^E&OpjNT0)r38ZZP5rmmJkMoh?^jC(1NFdgT>Q>lVy0x5b^+yCY+e!Fz71AbZnPEfAA}HFkX)xRIuz<noT<
j7S$hnw1n{>pMPrnO%(cZyj8_QV^DY|1kdsCF=nkeywP#b}q5Q*SI&@nAOrI9o@pOU)_MTz)t8Yg9C8sH$75HLJiXDEx-%xEq=di`l!-{ojZEn`=xkV
*YP?MArDkwR3S*k4jp6;)(~rA<G`<472Su>T>~@{cF(K~_~#T0&M;?B5IF7spg!*Wn6HP-3;VyZ*EtT}BCT_~ZpDeSd3+%-6>wq{AA5iXC}yYd)q>Zb
S(^14{rQ=b!dHBoX!{~cdYjjA!@$uV`|(3%t#O^F#NWaEG?$woutz65jk#b$tJ4T;_?IWtBy%sF><=SZ8IpRdU*MCW(2{w>Yy}7OLXF>~V-!R$?%kPx
)Tmwkc>7Q-0_R0Q{YZJ>P_m40<N%d<koi?SRauNQ5#a8xM9NHqqwV<fI0!$b#07AGRJdb+Ina1d<egs7?vg0p&(DVT061BYlIL@+o%`(Amp9ls9Hv)x
zK>kIBEX+V4RUCAE*0h)E??e&sIlk!lstS2o0eq4FQdd9r>emqR~r0bOz!FC{l$NZu?+A3+Bhhs(->^^rj_v->P4OYF$Id$;+UY{&|Y6^v}&OJU+;;{
VH@Dp878O&X3>XoVs+LlAz4pjukY05lwgy74@rt69O;AK`yQ9j&D@R3|09FqmV`cwhfyRCvI6D%Evf6p?y`^qWQHA;pT0&wHu)N|Qeh^4I>BNIC1&$Z
u}laDi8`Kx!OJ4R3!TgNJm?%`Z$ltY?vu-P$0~od(VLMgnd?r%^A)0<&@s_rpVPh;dD0JUzK|=}=lHggtG1P0C`#Lr_cE-9lQ7KA5E04AIlZh&>}m5Z
)HA1}tbfUc-DW;ax+_qMcEsfrIP=lxAYJ@}zw?Ybl6$U|v?T*jxu^QvxV3;~W74hnegQ7rTDfiWu|0sR4_}#}-{Ls^oW8w`Rn7DkX(+fZydI=NW@zs(
-OsiO!L)RZKGswsH!NPQ&?+e(Y<On*@1#%WtStu)1jXv+$~>_HVyvIP^V3JZK3nvk4r9Toke28RLNv=#jREUfWd2ngkVZddf*OR7&4t7R!`eD^f|OrU
V4mtzY>t<`kHK=#k+-l-@}+m3nysg#r$I6G9KNe1SIW6A#Zh|ZN?FWj#?6>1N&JX?WKN9X?MfG*XZ4-g&nk>V_Kf97V&qqt_guy`PRWzL&{DhR5F9AG
MJ9lkTkR*f5Fwt(V=Q7j-7HwBA&Vo*e~(7zFy+66KDtT-%vj{>H3OqsGGGnQLUzlEGu7;}8D&m*^T|zCL`o#F9`<+WR=4WF8uv!ZUkA@k$@g79vapo?
t3y^8q@Y<CpweObIweB5;BiZmjssN`&pg>*rX&A=Wq6#y=~@P|Xe)zCE9cqjre-4Vvh4RK2<K9dD|iHPMu)^Ne5}(Z=DM|;D|fERt>RnStIHALqgx<1
oAG-evf7^$4HLI41v<LQ_Qf|%bb!sE`)e5x2=im@O#+B(hlKLt53-{Gqs|=1uy2Dc%u*QvXErcO-BqOpt&-HOFOk!BZb~iyUGWzmd9T`0VZjSpq!`DQ
1-=f8(_z)pEZ#`U(<&v%htJsae_ks}1{)pR>|dZNsr0YLa3v-UO-nyTCEqg#3qdc<N>={V#jM$j1@J4=6;$l&gAjF1supwZP>yy&TSa<ns`aEf57<HA
MQ?zg853AZOA<&qHDoHx+arw313Q@m&Z$a6@@I}R<-#QL$?8o`XaV-tOX{sK&9QU^dG9}fT%!&<XM7+Wqf>qOS;K*EbArW5&JWjXTtaOx#($Elx)kF7
1C$YN(?VpF6uX<>i}YnnHo_vKj`;UjnXkB*W!?znoxy%Bkz}=wDvo}Gv=~bN^fEj@v)&ET+6<wwb&9W2+_aKtGpsn$LSAubIWo_Vj9boKofo3Y|B|kP
nUXGy(@j&wU|i0>Bpam$erG`zG7A68CVBltd-dg!L>2i2#wj=FBA@gn2-B3xtqD*z+inrkSmR$<BpsJ)rzx4}n{~#eS%N7jr;51^&KR+LS+_eqVjbM`
R}qO$TBx|XO6QuM?6UZWC7DHO*oYE&v}Q<E;Sm0j!O>i|$t1ay|A7x2?UO1I>=~UCiP2k*#71+(jLmp`o_aKd+G4xv|5gL>aWChVQisBS0x?hW;c=yD
_TgYn%0Qp$Ozp7IxA8t#ZRKM`0q90`c?hSFb~Xig!d)G+V+hd>3KwVVAH46}((+cVy;BtwGmp}283|q=ia?{!R6w*`p<CYv>;f^=oqYz0DxeC|HfT(S
f!$LIB7?5;x_q7w(?|?UdP=Lc7j5G}gdLCX?=ETFk<6pq5sJ5~cwdag)*Pl(0ZLyZTcg(zzMhv{OzJ4+JU{^cdh1RzZdr-8EG^~buqhcAdp$=l=+!N@
EK?}QZ!)<FAbVpqbA_TVgIGgM4O>S<s&hFC#A&84AADvG3HwZ={o3j*!AGBo8BI%%QxSEGsimbcMQ&gyLy}BAXcOa5<OAi*8JVrm)84i#w!1d(z?&2^
3X7^cww`AQ4Hj1u4O14$ilG3si1ifHHvfQdw+7Iy{=yPAFf$qm!@Q2d!L)<3r~tUb$u^!sBY9|NCKa+%D$j=ZF0oN~J42kwN!T+)kA*>esG8LSdTIUz
L|VBGz=sGBWRlu@$-Ot0XG+;LVBmPGWOh|5f&S+*O?Q?-D(%;uIVZy7>{JBymU*f73TN%H`0RZ+jfMlb%S=of;;@cw>cM;{{r04C1$m6r8mQXw&~7Dg
lO){OpRf9oEDUkjOL4LHA~{$5mT#`nuphozxEWgbl5SYYTILG?SAxR^rnv?s7@U#&w9+*iO&VQ|j1mcLDE2m^pLDhxA?uZ~G!BnFiZl0){~dn{aC3gC
TmPM$uheftB=zU7z9ADN&ctnYzT-z&9l_cL0XrtSy7(W`oJr*lv_7wv4eG9<Hyw}08)ypcWp>8Kvvw>H3@UXRXdI<$#1yQqghW#avSlbvgqzWnQkDni
P%t162r_6$i9rsBxUGuJ!p|tg!ZQRSIoye0wB3b8E>D7D5EIVLMjW@HnW^wO3K2;NK=9i-q&53Yk5m&y&q?HAea1fE5CaQj14bDEu)li*PAB%=xA><=
P&<-cMn@_i=*b~m1%UmJ-oY8?xMYIE>ii7keKkQcJ=YN%*by!!T^=_eVY6!Dq(}5(`_cee0xPJ-;FaTeHbIKH`}WxIgdqI5+p9PljUq#m&!G1PFm2R5
9RS-hLc4%tp||7gm$46q3N8Ody&3>}(vc|6!UwuY5{P452T@Cul;4sO1A49G^!QPp$(TFYzX7C+M2C|sHSFWb-{Y=Tc$bY*|3T}!Gr$?KR)>x<<QJlh
B!6OitA|nDi7!5N^J#1_NdR$8FoH*)d+8Hs;Q$aFd$+pDTZWsv<r+vki=Nyn<@}kwbKwEHkofGUe*$JibmEP<YO(TIH&@a@a&x}yZ-$AH@}SdAePv)Z
l~gPcb+~7PgYsa4>i{?RuY*TTTdc@_aiMG~qgg7q)`fXVMl$!NTWoNcb#WmK^0Z6cNr;UIcmfY1uug_5?+T_8`$6cosZNl4-^YThCOq!Reh59oTY6U;
R$aN=gRc47%Aqa4tpAj&xA1CC0EpjkGA}+r&^8<n+@E6dI(iHwo54LqkduqpM-uopqCnmO`g7hDtD=?Z<pA8%N0^su3r$B_&*+jqx2AV;aO<OCnqIB9
<{016Mlv=IEKtC3rC&<N5Mn?7`a4Ae$9(tcEEQFww4>&UYU4`aEnC;KhNFDb&qon5M;`CummcB1pHL@|t0!c)j+f@|t+Q!#L~ON<hDbkd3`C$F86bLn
Fa8R~cMC4vB6Ynb=O(<5iI|UEgM=#HN3YSKHV`@@8SZ4Btl>Q7jcos~AvX{|9$cK`mZl@-p_C)83|u#!QmcFa{4a<**-njtui7HLzA{seQTj)%sRX@k
!{z8|Cg?o*=szr_G%0-bs$9!8Z?MAyYujg1>dXd^q$rq`#mA}nLEWPg-_&}#zYqi2MiBXu;3mkTLQp84+xKLki|R0(xt?46geD#?Et^tb49#N5kGM)R
K(16xcp3?dGQdNDy)G4)je>oT?PkTv^QURQLCnj77ht~T?_0tEr?l2;YxrSmA~JbyXS0oAcPUc^lY-f3{V{Nw>7+aVc-}ay*c>+ScuxPvzHVLUez~Hx
77unUPIeR;9+B1xP8%b@;r6=bmT`DhMl8Y|g9=ns4ETq;@}%x1Mv>E!_&<tXiuF>FGo~wOx1tQ<N+C2!hd3^t@iO1(<pgWgn3__KxwPlXq8iYfzf(9=
GJE_L6$xi|+?}yEZmxK@E|Y(syxI&a!5LR^F5<j8hPK0FNStKqj&b;0zejw2e9G8|YhG9-jGjdS9`RJyygcnQDAm1mGO7fU)_wi%MAj^RNMx@!{+$Zs
NM%$oY5Rnlpd=_<&9NR**lMBpzlMxHQt50xt&9YFRnUTlz-5H<<dw7-Cx_uBUQLPA*>((;vBUSjXIX2c#kp_7r|HQ+u3L0fVb}_Bi~`g{p)=n$&~r#u
O#Ug+de0}<1yxQ0qi&&+rh8Fq6i+2(FD{rY3>HsbWI<R65e_My8eyt-um?h4(S>rJbB~@Xqo*g~U7}x4mD!%?hF76XhiGptqY~Dr^Y5kJd)67|?sCgm
ppaK}8I6Qa#H73wA_Z)r<+r|0)CTe}JO%v`u<x|E*6M%U!l!eh?7Qnoe9@8><Ih{`9Bl#Tyd52I)JtF-yH&-(VicwkA<rPvl=Tnnv7-sS$`j7Zn9JoK
<*=Oczh`$@zQ4{e+1~2Ep)rv;nPKSlQ-*bfjdkp6(uIC3ApJzb%}WzFnmqoOhq+0AV-LV(=kkuhJSa|6*x(n<L>z~^|0aQ?)!ZN57uyenG4hIZ&Y;)b
nlO(pfprwxrIK9A-_f&yF;-8yA9$vkHWS%WpY`rz9_hX)-A-vWmHNMA(<_rri>3zqBN+3LbG4b!D~qgTRB-LwNLXhv1d#%IE)0z00AmaQkRYfGg}R5h
;<w#$cAN*jGD+wvN}iPz_a%uq9oYuiXRhcjOK0~h^D_B~;H*wG*;zH{MwNBrC8wy4%T5#sy?P0iYSMJ`y+`0_^d}L$b_mE<tz&rx<A@oeq4ECa?|c6p
YR?ywf)r+AJnI$_ZFy=l@yL-CFG|I@Nvfw&`ZlrLN0=M{_{*)Z(cRbyf;MOr^mq<K=48KABFB;P-Ii2eQDu-9<+Go9%F5x+?Hl5m1SW#zCHo8w?rh;i
=7zn=-;OrDK%=B*wJx@zjrh>x*1MIb5K9rR2a-EheNGj>Yz?(6j{?<S399)hw$5OGk+!5e3*GU@y^?ckRedQHA0?t{Y`X;_YDcYoA1s*puY7gcOg{3G
X80ffp5TKIO;^UitWG4u_9?Z`v$D=v;qy87#o6{*Euht<{|l7d2*MYfOBnD7{E@7xuV{dntp!K%CD<yRzz13<aNed9aTFmT06(RJr*XGScg;3y*~b-(
^NK^yCO9<T%{fO@lhuuoH$^)e4*0?_v~+o;kl<aJ^cX_?bOTvwwQ~mY(Ubg8<>Dv1tp@}9g}g5`U^Ri=e5}@$yL*9@O}EAIHwwVFa7^w9xNY(S_FMi`
Nv2Fr9b-{J^G{k3u%&bVSx>b>Q>3{Y1kn^{9HCo8`&(8)(Hl%sz8E{wd|sci=*2n7sw4SUMFu9q*~^URN6`SqA5X;W`LiPyHvp`2Zi$uG;J)xI%ca$y
bu4U`tL%%zuEk+UHYX>Q82Ej<ZVZD;m@oM&0W35h05@tX&K4PGMsbLaW5n_luQ4xE2l3dqhY8?-SA6gbAFeZ2n4q;l#+et=BEu&yVh@d5*5YEK2$^Il
GZ^kO)$8uor4aI$PBPbk3Z|Mh)~I$e3;rMj1B<3$=bsnmBq9470m<DiU>aqC0gaBq{GNOA+P^&agjnv9)bZRK%OF%|e~yGhrxZV-F@Zoa&l=NEwv@oz
i-o6M7KznE+UNM7#Dko8hiqnW%P<W>N!kY!`#?udmhD!^_2VBMH`_NL|CHSR!X|%z-;HOgHMhqaq!(Nz8&s0u=%q*ApH}ldAFqZ-CO-3`&*G&8%3<x(
wt%qUO1vja;q@B2H#7D#_`>F3JLeALJVn3GtUBJ%2>>E*P1OU~EsfNJq$PrErm40PrhD<;ee4ehMvL^vYVv+bz2=(-j&B7<Tr>&F$&jV+8=@r&t>4b!
C5l{Kal~cG{j2APf2wwDw<AIDnue`wuG4%+RQgetP|w&>xrLoX3$r5j336GqU12xPW78*=GU#$-GI~*h!k~y6Jd3u>T~#;)DJp|`O?Wb>kq_0HyfLh|
*rwxS<SO3pGasE7JovQGrH(Hp$|#Bo6e|Yt(c~AOfx2tN;;j3E-F7aO(-J|J%g4-cZ91{=teBU_sy6kk9*D-o1S;H%5A()w3XL%-#AFaw4-ez(?W*SV
M^#g|Uq80D1n_B%<isV;L<s84{*_tw^&AL!@zi==Z|Mi}apJ0nm;V@Bo{Y}E5JqhGiH;j8j_ni^Do8U_4#y_0K(r=wUEs{V;UydNuc4Wm+NdpKRORkE
U;Y1Yi%s9c%hl#%Ga4-BsFOmwZ$a>JY?-IYmvBl1RE;xW$`BOo46mLkx3#AT{J10a*#vlH|3ULZMhGcfBRIq0k?sZEt)Q+j9R>NLH*{}4`)LP0DPHT?
F|ztTxJZeKKopCl|8n^D^H?Q8DTMnS3cKUw)%&K>Sh#9V?sTG_vqDyjOv{wGfJ;WEo(Jrp5_`W2LVF-6_2Yy9e{^v{`<M$WLz$m9T8GesTRz&6CxXmk
5oJi{mW2I`RyuVy*fn6H2z@w;s3Z;@f5NYvKHlNdfGR=X_9IiB?X7x)Lqq7#_k;ZiNf4wwWgx!>t=>w?xV^G<_KKG3PUdp{8P5}O7#`}dKs4%va?}dO
$%ku}2_RCNizJ<t$5IPPO_U`zsZ#f@F|y*Gue$PhXpF1I8o(9roFaoehVSR=ypgq-<d#5)o*ni`r%MF0F?tFG$c;u|TTVvaNNLq$fBzO>;9eBf!pK;e
3rULtq-96&#;|@9qmGw2&&qK>OJtANlzC`EKlFD~uzwIv=@=9wq+3|~{m_|)swiit`-RH%y0q4Uc3a+&?%XWU4X4)C_-QaJhH_s+VHQNxS)wY^sEZxA
sw55`1#5U3F(F!jA^&@<My3&vQj{!w%dc|@db2iT8!V_PfYpBNHiFT%lM|_WlT*lRZp5ns(4EZBR~={6Rk4Z>Px}~e;|`W(TT83(Q`+iK^ue<eU4h(#
BkLo4S-KYRRWTgaq*x@>)V-@~WmP<D+s_Tf25MN@^XN9y<dpTAfgWfsD)n5NB6Q5w)udIB5F!;sYc|c63}#rZ=Qk>)Bq~zOhT5ntqE>OHHAVVaCq;9n
1^n>a!U7@6)2Skr8`1EPE5~fZUTh~E?kQ?y_O+qOgJfA(u;j8=AP&nnG(9<$fr8@=RiI71^LkZ?y?(Wv^a?`^5uqG#0EI?q8$7&$yG|1zu0T$$f0mw;
TU1gMHF;C5@(5VdIPBVatn{yp5H{G<jAA&hikGi~9@<&I8!iE33=zg**7AFnp;@xQV#p(|!IPGKPB8@r@V7`$;JpEso--?5>tsoSzD2SV-n8^U+p(oQ
s{+QSGT8<*V#W1xqxM^X7j((<nAtcIuo<FtKrA&pnp_cN-D07eYI&?pa;!~1h9PYE0Ke8eyk?|8THL@}9^L=85rln5B-nlUcj9>fNW=0_PgR{+*`NO?
z{7`J9ghcNgQR)@NB@Sc;iSX{xiPvMFoRIS9UpUhCw@G(^Zk~s$xLh%+1kJAE5(4S{1Flp*x)i;rTVg}DKFQpO@G1+L0C?snYZzVD$B+3AHCf;_8Wqd
6>X~fiH&wn97~i2VWO5)JJ=n%4%-`Ph6sY*(&LV8m1owuWkZpUWPNAgG)-l}Sa@b5Cw1gY-3WRomDET4H3v>~0j`7p%o@56Tp1-9b~Tl}>+yssqL8aq
<t?Kooh!ts?F{Hoh+zH!Fr@DCNZyGRLv9wbrbxXj3VGGp%<%E;_NEx7mLsK~ltqWXMwwPeDZ*1(rP)ogh>yUle*Zk=_j_WqgT$>>-bp3yOxQ2T8>*P2
*b`>G4Gqy50^8A$M7D2ReTM;B;2Ayp(~UAxUmEUZ#s5=;e;5q(lCVwy73NkAP4KBAc@<T%3O;fqM=R(vZrzQ*o32VEc<UOwyHZuHy??3Q8?>_GgqoN7
X7#t|HqK|jK<eNKArS20kIh0&@-MmNBKvAbBiKdDuS>c0Y0$0%6u`y(5vhJ9585ea`AG^~a%~>mde^}K4<pz9vwUL3k<tX7n$|b?bg&?>_+C~>Bcil*
f%qKL{Urg$`d_BXch#_-w^VwNMHe`=UgFpE%m8hz51PtAE|{A*fVUA5r6o!H>nqS~2mRNTksf9zYhva&Og3pa=&^Xklr82U$nWCHbw=k}>r~PRI0X_L
=2YVz+Lv4^#^~M;Ya;KMTY(89!Cld1ut20dHDq7C44*Z(#(G>&%oe!(KPJAQxOA(S)Q6*1*%i*A{@7H}p>IXARK&OZdOOZ~0y07MCmRRBJ#&iCrtkRG
Ywi$URNQ&_TPA=u3$5GzHhA60iJ|#B#ao7kP{<)(mDyerR#UyQd1_9!&#w;98Vylnw^Zl_0pHz#J4c{sSnE->S)_N&{NrN89l8MW83mmlXbb`qFuLI?
6e#?v_DDhC67{Y!W#zGHAJXsvM%q+~#W|6F(#u~c<PWqVB%_JX>fm@)CN<9q+pAJHq*qMd<6}d(4OqOKqXLTi3uH*FVqVOT>e!HQr_T0f7o2g5;oFyO
vxDWVT;l1fzwMo0{HRTr%;yF+i$<+R4?D-6q;;vs%)()0tzMb$7#|z?^egP*N!N&FLo#t1%)Mk_+Qh8XEy4OjdzBY0>qysiGq-kRVcg7j5Rh;w;DUM(
w1oGMGS+(+Gyu-mrWIcHVGK~n7HRI3q1adziT4(lsA#6`*W}HA-7!nX*$2Os5!(@_&?hw^H88RqJ3X^8o;|dtB%R69b@6U3usmj)FMQ84Tfc2-FVLsH
CV+VfmgmpDgDYS*OyO&gbRi#I92V)XyOp3Y=e)b6)u`U9#`OwxBbI~@<oDyy%3Y7`u`BEJ$K??TqAA0yr?pLJdx-G~s-YcDygqSec;F@=5FF=bf@WH=
=ey5H#C5LNYHyLLN)s%R4G%U*V$(QZ1BU=sIX?OFW)F6Sz712j3ySGF^iczef@dk_cYn5_QSN3%jF7+A73Z;VOXIj_sRT8WDA5uw-Y~6I6=95asb&~7
^NL>fs6O~s?mz-BlY7pk@g8J%j`ZXbT~fLF8y2$@4m_DAl^5ak);FgB!qf2i<6xq-l1j8!fRpzJW}fn~etP!05u<15q~t8N4GYUTLP>A*vMb+*QHyb(
Me2`HGnQc=+nG(kHjwy^`rq21UR$LoS1*_zSV%1(=W6Ep5gxhc_X<#FtbhsK?q@#O!<_eL$Szhap913v@l%r7M#<T&><9!g!$IE4pO@;G@#ltGHGhXN
2plF*EXsHLO9$oy7AowmFE}Z_{dUjOlx=x*0Yxx#h}?6LIt0;)_%;Gtm{dD5XjGQxWIb3J`0F$G^&X~Dc>O!E4)l$FNiSfyy=I*ht@TxAmsDjU3*SZT
^9Uv;mIR@x#-Bvy-U2qLMYDw#D}hbk2nkq^k<u{$VnSiEoz^`484Rl<E$%>03=twSKBI2pQD1%iFzuZG1gJAEy%b=|fhF(~ux?DN-SnF)k@5TauI1db
Eo-K;5`+5X^Y1NQ9oSb05<#(YC1PnkB<XeO^0`hSL7jN9%l^Dt8RTn1sc{s#g2d+)>vuA4@~~0ZM!4OyXHV4fTOU)Q;6WY!b2%tO^^o_OgsT9t<>C8M
UyqrAe5FFcb?Y|_9aEAjE@Bc!^U$G+-zF-EG`?jFMSq^~W~qtJ9kH?RJ(!djaLQDRhbF?JP=D<%4fO!6>D{hf3?uBfWk<wbd}O!7ec7l;Y29vQG+_Zz
0QIGa3^7_2rkY;3{oeO-=e!74-E%bMs4eN}VYHWwuY3OSUg7z-Kt!@L?B)l+&>A7qSVhhX_}EO0iXo24MDQIdwcSgL$9iGfu$qw-3%5eHvHCvs9nER=
ub&rz9+xpY?mxmj%#i#tGxIS|1?8b^scHv9H{Mz3Lx8a44}{ZLzw8d1#nA`&{0Tffb3)|Wm|Xz!yamHvvE&loVC!|4VE>Mj6fl1+b+;6N*YTEgAU%tT
HRsZ^hf1u;=dVd7=lqgw@lVz^mD5Qq3}RYfr1_8xxtCoUa<LvLjEs1hS%87lq}ryt?7>9x2Rn`<(iyrK1wsLdB~g(Euv^A#K!A9Elip1*)y3!}4rqFb
xg=*+*rXLLVRwxK3oIMJEvDdF(B~j?|Hj=Dnpb=@_Y3IA*{NbW{YUC-p^v#q7~b_PL<;I!Lou5Bv^XucO7$X-8;&o8rd&ih5M9UO$!&4I@k*xWxHQ1D
6NWg`dgY_-9!`xHF$ARx;0%yj?yqghIN_CL85+`QO)(;uM9A%GVSp>;&*j#Hv*&pe>vM!%;Sf20vY%YcbWZ$IM|XI8c8fuMs*T_4?^vRpaRWoYUhbiW
B5+51LrWT#u)jQbKC~D><H;3sibbuTkofh769@53hh`8A^za=;iA*ykB?Q?Tii?$z9ZjfL8LsWJa0-%?ddMC~;T)Lo^(%NMz_9{Cr1zGJeYwMUc^&=|
>~#fgk^)!WQ5V;f`_vF41Xpo=U-d4w_hU`oc^Fmb##s`?1UI4vXg65qjdpaR7bK~U`zt@oGa-k3Tn13SA|Mdix03X)9ziSa2}J!2`CP`)F9VAzP}~`C
a^Y%N=cO$DHRZ|IPZ93>8n&y&)z2|yaPMIMLhy0@`f2fOinnQ!QT%abBm0VivO~-=W?7klpowFe6+TJJ`m4fkJrO4VMH<aS4P#x%&D^LEzKbc~*|Bv(
;FHY@Y0m|zi6lD?&vm%s=k*0ogw3QXei|s5aQ53%siJS28r?}Qo_s0UzQe^ct4Go`!9oqGQ4j?Ggn1h(aVfgT$FLsKv*}@1zmaeb+s6mx36jh_)y_br
kd~hpt6PP)ieW-Y9UP_EI-+LGBARqN9Fm*!bxJ*>M9=piCRh@`<z%cu>8R!rL}-y8Z8CZ&Md|M3BDO`R)$;qtA7R{hvDn9t7GBLT35{0S#B)vy+_~VK
FeT|l!n8>UAUaTX;z9T7Vr!;|hiY^azw=MkxzPbyzEgp~$?--o#t;q)K!5~%`I&{jpYOueT0`wXxyw{H+L&xx4Y*B*8&b<%Gk;q6HQxV2EpK<gyD*&m
G`aE>hi~Pa>xI;xtjwAFeo_><M=$#mpZPYXfyPRtB^mvM%|r9=gvBjRh3Q)=!6kW61Com@9cfK;)J>qU-NphVdW|3#QCO$?pu$K$>|H45P9{MeaDYD;
EETLzYv@or$g(l>(P)Gn)s|8yD^JVi`{tSIX|hE20@-YsBnhEKR=2^Y9}%Uiw~#Eei&q6Punv>*t!0c|#=^HLyIh@^zzie|Qshj1pDgm5Aowjs<;^v=
Pt2l-+GSJ=inZdL%spA?yx{kn7zj;_d*v4w3R!dp6^fRLNA6ukO@rbg&)7{}(45IRLpz31SGn@oGyv5uRS#A4<hOHDKA+H;XgLs26}C5PkV_z06e`##
pqOcPp1t+Y8GnNjBlzDsEAI5!%C61srCYH5dO?TqCi2tKggt-qRSYu8aa0ew^Gz>-)D#>^FHU)j;pcS>`uwlaCQ{sypt2jOE<cCZ4YXta<esaf#KA0g
i69`PAl+-kU~-FiG5bgEsA%0=CNVILn;%If;aPnA_fACMIKFD~YLSMRFRjxjfU;m3alj-2jJdmz6AFjS8SCXlgFV*Za91P}s(Cy(b9Xoa1u78dSRi{m
zVI-O*4HQ@zbJw<wK;lxV3D;VDh}89FU+S2<IzmO%}LPH9V%TOE$e{R-bL9U6hf{%-C37V41XSrn8F2S$wg++h~+r7!WY|c*bb$u7Vr}%S0q*7hpIW^
V1Ej+e)-PVB$Ha|-^`p}DM%IjN7Xe^DD9S!JYn10o{tnT@VqLWO#6vsaJu0p$s%8q5c9#q|Fcz=Llb{W-I4q~l%=fT0swl-inAaeA0GZJ5|OoD6Q*70
de_)mh;U{9Kr21H^o)e6{FNll_e{#&fm*dB*lJfPkBrUL_}x}RD{+Qh$UG<;G$<QEkW}T7CZGs(dD^BKe(MC(%3!>@Epn8UTzm&St~k;H+4sncMgI9G
XMe0AukMNdm<A!4&O{}kfZiml`p<apcOvNfbjxC#?`;b#*g$ArW1~5gSm9EQ{}@;3923)u_~Eg2yR!NASCtU`&7<8$veGo^2X&!pYX(awNGv8r=g(1@
AKpFct6wHd)X{Dik2Hi=R+vtnm2fui*{W&r3h8^8S^kza4e|+(QRJn`1dFdzC&T}Yac-N0U};p8O)z;&Uit$!Jm*U_bH@>zwRl6`jsAzZ_0R<L<a{8B
Pz?bhH??hq!)OnlZ*UJV0Fm*)zwjs#Pv^hW$ynXqCA^I=6Mw}EcI}(<=LsSx-_GT8X?_a^pQ-d&4Q9B1K~5Y(z-yP_`QLP4y^ifdM$|xh|BTFFw0gL(
&;GM*FGcBG{)l)P^9N_&h-su#TiYPiw*$f3T>Ej?yK?F`qi-~wYFN%==5Tfy(hZ+m!m>-ysX>_<Ovm*h)3Gb&-OIJlP()yIg-fkrtyruGdPa9~1gq|(
*8v0;Ua)fs<WeGX+5CWn_Y{(ulC&UMU<$McZV%swqInZ}DaFV2GWGtnm?r?(O#;&_22^NW>O=^dkY&`xYN0cF%U7f7{~>_Oe~oxLvloWYK&ID5lk<;+
+_n&yqts7ac`J>(k?Q_H6Ma5l;VUI48+tttvFoG_4OFG?z|T+2&(7Zb$k2ns$%F2Mt#-a%Q1V%*IB?iMJv?4+I%pc@3<idH3dYuoNd#Vb(I^A3I^TqX
{;`f9`rDS|M^lyTDv@tZ*UYpeBqP<_Jg+c8XgDq(hMjDG6l`qEKe*2K^(%)sE_*zz|6_t))7bhXG?ONg;NN_;j9njHT!Ytm*zu2R_raRb-Zl(gjRcu)
vouR^crm;Jr1BMGjeAmHN(xWP{@KLnX|M>sg!tq*a5F@BK3v-|(CizFY+$b;84S!%PFnN*hh13<ife><S2BS>yNOEerRJvR*_n~mN{W;0TTNfsdi>ME
R!DqDSD#U`^M7Z9O5V)kS;|zIAwcL!knDQOa0U(%c5}w9I(nx-Lh7<vGFA5H^CvrhB^qi*XFf`>=w=nK5h-&Td!c_BL%0(o<M;c5mGkvA1JBXMOC0>w
o76qZU-RCVZyNn)C8zTfLH~dA0d&xtDhBp9Vh)oiKJIOpPN7$Yer&vwbL-v-eGY$90%G~8G4jY<`QFx|nSSY|&baV{1UwDKfRj(2-aq2k{jE%_WcG_T
DdHj&#YTxDrx7*JlKBO&C=n}qcA|#$X4O-E$gGt7al^J@y=JG^Eb=9Cz$Q>=me2w!UhHMIEhw8gKJoY7|5IdYUXR+*ya-%LpQ*4OjJ-li(v4z8Na5BE
i|L^nF-qbj=@;5K#uWXRCmth}1qVnAJyif9IbFTi1t``;o%d0TdZu&DSAhYB_dhE7Pl#9|VQuE4jpOo-&zr6@&Xj;cVNd5EnqGBVvZ(bTF{so*AtEMy
j3@B&Tp%(}{gZ!#Cig*xI9R_^sBJhzFj7#e`du9Pp^7R3Kq_+uyaTxs%d1cb!Qb^qwWgD<PRW(MNQ&W9DoQS;6FZ1&S_N$+ItSMi4hn^6T(+luh3JQT
EHOK)r-^%td)&qkGVej9SVaxLEI!hNUOqD9J0mTYFA%0lwtCRbYn~^~0(6?)vRNE3UF9>kof)6KEI;zR5i@U?I|>}|xh1`eJJCp9)rh+e!Y6K}>qiI9
$X{FFwv*<Cx06%lsYx@Cyt<SjmqVDZ%vtAL;9fCFCqzVxnI2_F2l#~-b)y-~ddOP<SkQbcHL`#gGI&>tn*7oPak6j<rP!?2g5uy%51*WL2zfdC$DNBQ
RV`GQaWubOWIj^$4h>)b%;#Il5cCOFuLrF0(vr8j^*GsLHrPzeCs%|hSMonP_NXofD+asDTRSf`*{in4SF9E0#!MpivatgRjo1{0i-LS^qCdArSSS39
{P2fD9)Z4&Z{GR1`P;wtfiGUQXGm=n7kHgYcwcFHVzTXxzUsjrNcA?Me_;haK^8yWVMo^2)fc2tS?K<J%B7QrdX-8F`j_TcI8Zut<)ukwVa)i87cMx>
HZ%fPrbCTMTS;ym6)OTh8$}Vw@I_iIQX~bguQ3NT5a132T9SZSbX9%x#E&EU8jTo91b-jko5nNj=8kdf2e}iwViK&C8P#h&C5hP`mq6bA1vbrBA*glR
I-ghbZ43JcjbyL*aPZ53E{{41Kjy&jv0qZjJl}iXGk4^p>4;IJh6L;`Gy8bFsRV2u*EUMc#gB*&`NV?eblo1OYuz#HW96hV<2W=Oq&PJDuP5OL`B5aU
l6K=Y;<plQ$Z379McfZb?I|Jfa#{;}RN@42K`P-CN6bBYiE&K@^xr{?HC*P*C<dM+bCLZpl3gSbvbYv3lP5iq=8lXVwogl`^k=+$Pf1#Hl3odHoLCmf
iLPqBV)Ku+=e#DXFfq!DBIw?9Hn#c1{%*xXmc2%CRQ0p7Xi%Ig78ZW`tQO#lZDU(M->zJjXZIq+gPZbrW|g&=E|>k^!RSjpB`r7zmA!uUQHUhxCHQh+
K0MyOTr*slLJWZcJ({bpXzF4XrONhsc}}2n*f$$$EpxIZL6Ts&7bau~{bkIF{_W$X3P0%C<ghl=*LiWs5>*)=(#9&(D{7Y`j}qOxL%*l5$JvGxQld(r
YdaRay{GtJ*j0!I0)Qk~@-t+1FTCL{8MGC~OGpq}AlzysbDV^$L!!mIJ$x~Jn`6sEh*_$8WpzI*7}!m)x6}=f)4ru9u7nPAdwn45)%Fsj2;r-g%P6yc
b!32`9_R!j9KdgGjl64e5H#x`#b!Yj@OCS8e#>ds28c=+m9J>1-bat+M1vD(4dp;vuPLJGl%-{qg{@6pskLqUB~3?SX}ldX(XLw1vVRA4k!M-gV1o4&
xM_0ymS%){goCBV<*Qy96mi4i3JuiwVcR-VHT@2ngj|k2meQ!fDCs?@?|33|Q$J%(qr#$KTZny`wHEr%paV7x`3u??7Du?zPB>vvbvA2HM2Ni_uw1Wb
DL9jF=A3D=nx~77RYT;qtzv4TBEajsO*69PQ-1}TPJMZnK@JgyZxYlyvTuHCT3o`k|I8EENi-2iOB$Xz+kQGBQS>5B4Tj#r9!j<w7bc9ZX>ZYK6Y6%h
8}wyY#&&rQuD05T#so_gIc*7t$Q5`z?W-`+bDoARerA+h{sFj4kJvpjEieMNHpeR1YPVoz?#UZSv@6#q07zz`#TMtAlh-;wEam?pgFz7GIRknSWrmt0
QGXu<obL8<!$$?QGEIg42ggzRu*)I|O-q-jW*M$1TdjLigg~p$JAZ2Q=&)G3gjX!=IZv@$i%Cb(UKsB~KciYHc4g?p>ifPUUh^%*qsx-mQ2IShe&~2j
4uUR|_ey(1cnTw~i-*E_$i3=IvbY$ICKr&tVsb#r-u>g44D};jD+J+}h|!hdrs0B|M#7|REE0PgH&M2@m3TM?IDLOzJ_NxKb+-0sfB!m<A4Zg1d9@WP
rJ$kD=IXVAZM!+eFCpY5f)p0fiR6|YC7>YBr2fg1rYw%a0_dL%(_Mae;2^tHyn(?DywUcp;uywu%3E)Ug~+&>@;jR#-9F_%d&1)IMPY1Cl;H}?youV^
GkJ2Z31s)7W~c!|QX7ZFF{DKuOUmfZ#CXd_shho}kTG+*6M_sRRRX^{XeIv?N8pO^m}FdPf-v#IuSRQTL(gZD0B;_6leNt_v)*xN-{Y}ZJ*-t+vDEGz
I)w;<OPl+nz!qu9BX5^VI#ejlrt_qGu$zn8>d9sry~bdYbbGv=7T;0?B=>Yo$|RH<uRhZkaz>M)Wc|o;(4DLeVQ+)`gK;<5c>!uwb-Z@cU=yJFnm7PE
Bk?U>+9pCIuXL5D<#KGiDCe1mXAgmcJ7o(9oh%Ess;!0B%>uz-A8wT6lA2B!q(w#t=#Mrx#GD#W#cGpE=ZON}fzXHWzPLVqLV&XPO|K8Mugf8M(07A<
aq_XLfff<SYsH5luOghHr)*T^c%krWDroh)IS3>;or8<d(4N$2sP$>{T7n1owelKnby}V#e;^~L@oFAEWbDv6Y5a4O#!$jkOQg~sFu3>xSv1=4)lpV|
-tIQ>(}I1mv~X8_CgV?-;@>23T+BQUElkS+R9*?6;W<7ri`1Nm3Kp_3<?Gd>g7GM!&Q;J_43i69`gPji>wP|bEO0_OVe-`KDrTlk(xejaL|?tY$walo
>&@%rK^hz(Dsx8-&_G#9lKL$o(`^Ng*<hJ(e{*|n3$IN<tFbIV>){Y=1QJk#E;039Y++wL`Y$TN`U;n=;@X-zMfM}LB!J7^S3{jre^AdaBsYE81p*tn
gqKp|p-is{m56zn48IYsK{X`StK*HSyOT^ey-y;kQ(9yymZe^)tfY$7^KAF4yd_bC2Wm?fwm9@s!<>!10eF2ge^W09xMWAh>NI`uDhiak%*r@%96k#Y
_RN2Llh(xDcRlv9qs|66XsX&7bCEdWJ!1tHDo>6KnJsxiMsL@OCZF;W!0qF7WV|V}&c3X9CCmzTc-9>nFZ09xSR%&KOLxG+u_6fGe|i_i3vkwO#d69}
j=K5!U4&%s+TCLt(g5Lt#Fm2jBaMyMat=A#DyH<Rez;yWv)nHL1^~kzn?m}|7a>~Bf1e0yhY3;Ef<sLXiAC%Vgj;4)PWBAk00l{x{9QpuQq3x3d#ip$
>cM$n5;txBim^6c8JGUG@Ipazr>PHCF?-OIoTV=nwG>?iKX3)@?f^huwkRftnq|4_IQ-k}{a*nBwR(`mGv@Hn@P<nh;rvZr&dtrzFhZ5Uir{L(hOQ?|
yr7uAGB~FOw_J?vN&=#@9DMu}00efk_FC8{o?HQ57YC<YvnEfcMw?3kw7*-pcP5D@;z$_#vnt53>%8=aQS<ev1#G$_drM>Ae0LF%=NTt=bK9$9#U)op
`Ngtc%kQY~P-yu>lp)bzO|QkS6CDd*WRP?fj_u&7e?RvCS)jO^)&?oZFrfrOY3*tcK82J3(;kp~O$1+Y-UXqpy1bQ^u`x&BxO)lRT#*o05I~=Z2=@#D
G_VwWL-LM5%L5-B)_xc>BGZC$5dGi@9z+DeS1vDS<^9_()(cNjpFd3)6L6Hv8PRL$dvh8^V#(ZPGD!z@X4#-1AFMd-RtG>V6nx&Lojk6IFYx?j5q@T#
8ix@|?K-(2Pdl&}^TEoYDA<;@MfDz5P{*!v%Z0sgpRhE-hfs}T5I)T9mh0BTi==}AJYg=I@-sLKJ!JiS$@cdrnzCCFV7<!E4{h;(bhA;{#FF(qk5Dn2
!u{s%L$A>=!_%)u`m+Grsi%I%4=Ns)=oeh@VCEQ}X@CDPPgQV8E($s)sIZh$ljX#<V@&P8=4U$nkqId|x>a&PAv9?+p{j#_N2`chh9BtXzdkQJD*K9_
Xiu~)tyBN?<7m{>j*Qdz<Utjt%kOYsFwe1=Nj%-H5cIrwsY=l2?X2fTRFfCQ*$-xXh;vRbT1!c)5Vv78k#2gBy(@JkMW_-uz;<Pt0Qm5{silg=cHp3^
fWpb!OmM8NQz;KJ&_a!aG0@SnxA4bB3Bv^a|3Vk?NR==09n3z>kfH(#*fe&SHN2emxm(GRT$0Y97|F}4y9NX?lc{dVLMwo=&MEwfC|+=M;jW`KMbMk(
I&tt`3q7R$!>*&qLg0n2UUj3LFfUH==kvlmn8<z0A%Vn}q|^=1en-~$Vhrwi<a5|EP?f1i2wwGld}tCsanpvP7Rf5>?1*rjv%QpJqFWtORNC7(vMEHe
Rw^X)w!9+gsUypU13E|Ar~F|~!<qSLYgnKo$e3(qR2yDg3<jv00<Z3DDvAOh=o9Ft(<4R|Z*=wtdGn)JXrdBFfDs$$nbw@!b+)s{EhaBS9sXgH`0E(-
+?^MR1DLtvrL7`N^-n`djsk=x<iw~_L5skvKLFAKNc%LLwipA8Mn!S>z4=K)RNm{w8Mj5=12+53QKxZvD6#Yg?S3cB`(1nrIWa<$mOJH=k<~8%Sg~)Q
zGQaWnWgyvHI{GS0fJMKTI}+^SunMj|EsG{Y`5_ep2ACnC|W!kSTmnv1BZ>4Irm;i)9XDPmW-h^LB14)0}D_dFc~}XIz>=PC_>s)OC9Ekkv#1ql6`bB
IVH&qQ7w=)Zzm;i+Z(EWor+Xg0+gJZy;Q?h63L@P-F1JN4}m#xrM(N6h1ANi+r%Yw4qSa|NmbH;GyTc?>`WVzB{lo)f2Zs^F_a5);3z*_Xr-Tz+054V
6|r6Z_P55?C?<{03L;DWpmqIcTnTH@7PG~F7(XCR=2$Pqzt2ZnBE-CCVo*;<*b`V6eFR^h#agS=i2j$XW7b?`b9%%RIo=mPN-hd{842l8ju1r~kpDuH
;}IW8$tv#UPx-TAC}!m4jSBdO8y{*Q4_FnLS#X)5#v-zDhCJCXToUSOX&NsvM~UX!WDVC8suPis3!qd|iRwc_O3RcO)QJgdA~M2D3(3h3s@`noEVUU6
X;DpRP45I^K_O1=ynSAB`norUJVq?IJZr#_`SzBhKsiysa=K3ORIG_y_nNIaM;1<Cui3NJh#B1*(ds(a60h8VV8lp|va+-E`yyMfk1bEr9%Gfl+bPH$
7P^3-(Q1JlXFEag@j{=AM=O@lc6*O^MYp*DcztHtGjN$HB)!O-hDxtk!BQC??G(}w5Hc&NvNMTS-o(NTzS=qa1ItcN#GLjsK!ZGCBFiG?I(Mzdq()`r
$2`>qm`yWYVTOd1{n^69b&DT8;?H5VY)+JE4C>$P*75{@)g)jMZ`Qn3#TuSLMClMg>u0vMLJ)EMvK4?o>;-o>;>F1mp$fSNGPg@QpEI<(dL52fTa-jt
R#9sAR>P~2pj3ulA~6hXj_x<Lh$&!qIIoO{T{NjpRRmC){V#hkXx8f7ffb(l+epId0_vXcGee0Dk*_x5yh}V<5R)=>LsN1Y^AHcPfY+-}c(P7t{?m#s
dy^L2CyKEXyCoct?O0krihyT`v?G9*uc*Ez^fZYP;&6<5Znfvx_=2b#F|+is1)v3KQ9(mnxYsFfKeGb$*IRpmrSwn3Rq=+>ZNx7Ya%^0@?|Ly~0`_w*
;)*?G6Pa-ltC0*a5Gg?6Fn^ads~r4C#SCZHo;405nDUwxPcX$e=`W?rX=(6&@1)aM343K94Hcp&MabbG8AIn$mSOiSNy*UP)aCy3_p4$-S%S&EvP`0D
R6JG;1a3mqEMz_~uzh);xT+Uju>JNg=G+Tis;eq`t89P5sob=PtxG-TX51mt#;85&WEa6Br(0lt?0-j{&rgh#3s=XXmXOQ-bpQ@C=cgDk<=IQkZ%%{<
xGBB^=D!=W|6;`eyNW_o?HGk}BUY<94z(w13Q932b3*~b*MGUYV<}16O3y*YY_O?Kguc14(oG*5uI>k1D)1`&tu^^;|0*KPj{JIG@mqXw=C@j0+J5^t
>gl}~6T)Hcf_azKZ4O@315SsO7S@P02x}jZ!xvJoC-mW{(L_ljdHtzdEz#OG2nMI{1EIX*Nx(dRN(>s%=Ps(P8n}wGuqItA41$C>`IPGvqz_(QYPuI<
<S1suEdS_odoJfewS6NDW(hl`nQB8hQvQArM``}yc3~;|=WUw?*iKbFmOXD&62#Qv)})R<EhVAs2H)Ge9#}a}ac@ZrMmVz;kEp#i5m_=8`)Pa;g7#?l
^6&1X7g30u5*!8-bHmTi9qL1O{;$}Fr<MDC5825XK0E-(3)Ii$Q99L?J74QmG`h!%$=>2S+);O1$_eU6RH)E3aLfQ!AG-&Cb%*-c?^a1xzdlmx8Ql&~
0Ba^Yq;Zx}qCO?>Q^@Vc+oF5t_*8-YNJC|m$aURyE&F$BkIOf=<lFi_K?;i0@;y3;v+nCy1kw;u&L;I(cu>^1zU!DDJO<dUzmYKba4a_#EWdE`q4~yn
wwoLl35C!QSiac-JK@bI#4oYW^xb5v7X0P2$pa;D(&P&lew?fidxzuzU7f|I!66CM-l)kVL{!K*^*(^jxX=WYL8jUZRvF5zy5;@&5|GlW+4lyq;253}
urd~3HeGkefsCJ-TQF8BQ5BJPe|EnPW9~B+`UodvbMnUa+$p?p6;eFfjm{1*6Anxu{Tv(sPeDa&=Mhg&8ta6{lY6w^L}Z30l$|9ud)Hqn@*K$Yf-wV*
hMj^=EC^kXzEGF9jjSkm0798*9|jN)N&U0z`uSYg-j~w<33-Zy3=jL!m32!Q+Wf-x`&VpTg}F^IRUtj8h>T&*{e;Kxr1zkOT?6H?W5MFScqZ(JK!=^Q
yj|d?zb-(Uy}s`mtSH?>vemjO^Z#2Hdr3K)mvgFO8;TTFH>fBtnzhmQZmOQs&^}_vQBG^&W&MopFnV42=zkqW(Rp}qrIC^VZ;dQMCK!tCAPu1g8)A#1
JA-Obit^9v;HdW0Npx)MNyQs}6C~Ar@uy53c@%$K)*Uee`5};Z*BTlIL89>VQ?Q|mwt01QJLhN>zA}?ssY{x6E4(3zc|#d*NuahGtA2urI6UekmyUWH
)&O^R?_=EKAG)fc_Z1_SN9YFQVmW*m48~LtvTyqhWTz}Jg#a|-sX;a7qe%*P3!+W&;rwZj@F}#8gvsf9f7jZPY8t|ciYMHbS8gpyR?6Do#Q4(>fZoTQ
X#{T#m`7nS<K<(k6ns83XHy^MTxKt&Z`cMWC66t|)Xo@Gn8obhkd8Y)Q~0RWf&Wh^VS5GAgrU}CU1TL9L$K}|TD*#f&T<{A3<8-^F2XXgLo-$ESQ=o2
y3l-7kR~J`&Smh~CJQ^6dVjR=3+{~m_<2?GBt$KspLkx;C+TM>S=FVNHy+ZF=Ie<T?hiK-`joa9Z{4T)+WJ!~jH3AgvW+(seCwv(H##;o$bbe#|4FJV
-#SAYd!^8#QJX4};>t<_qbj_m*15(?gi>I_4)iV=G?)R4rVh*1Se&|N_B=<DLk`|kF(tiXZny2%gNk=yagq1=4sq(-|3Yz}Q-B57Q-N@)!^wzU9|M{x
w7w#tIm59f_S~kxZ&KTWj;7OPDCq)p=rn#4K(vEzY2+T~zo^H21W^Ah?Han4=vGSk#}0I1Kp4@T!FOZ+R38upA-au=i8sAKt2P3_>gK;@eLKF$PQ4vS
3h7F|61<Dv5!pZ#WG#pg-2F$uYZlQkhXBJ*2LTaOc?Lxg^D|7q{Z{%iz<-szgnsa4LWJyU#jttV*F_vh(=cGb*lvXyR#B(8neDAg0c;wK|GY+fb&nS0
B0sR4$1_J6)0tK+f)Jsu7x06-EeT_3NU!lDVXwe>z>U5a7$(Cpm78Y$5bOss75A0`V0iE*Cd4Bcse8;NQ^D7**m8gYHKdN#yiyr1HqsXJ{X0{_FhoiM
(e;TMydNrt1TZGY9JVfoj?rZQj#`Lg^Nmb?&}G~W_)%GaE?K!l7q3TWsOp)E4kZFm9XY604;GkmFtD_FW$`aOsUlpBJ14dEgrTnmzlzAevYK*NPhRdE
W}(vvq=zK*;%NQ9y!lXufAUk293!Vv-$?G>23F(434Iy5wf0|VY-(5XQp6zpn>IChYn-Swqgc!f%-T~RL|7FJ%1+>=k$sBO#5+XyU>$LcDHg8*k`V^J
mx;W^C<TuYK@-1uq9LP}c|W=8Bvh|d+(jc<xTbpcMIp;Q&sew6UFqpUk!STGRfZ<vinM)-fMB4p>RCuh8=FaiyVd%^`VZadA3Yil=1v+PwxXj<Ubfdq
V}$f|Ll7mXuGksNHZ)Vy7$e|$TFXeda|2Dy<yrEqS5;=26+3m6q7M%%;(w*jG>eN3nKb0f143q>JEx<ylw1W<tRpy6+yI0vBlq(=0J|Q)gp7V0SZGcL
Drb`Gax;hh^lA!hQkp<E-;b{sspuppQ+MAsO-EmlbSr^wxmzS0o7yX^XUlEC<sUEtEMmpHYE=Wswv3w3;!AdDe6b|6@IhpS^LZfmUFxuw=6Km}Cam9b
DmF1Sx0r6PspEo090F<#>$8*O?iqGZWp=Kyhahn!?~Sgt5SD}+$*L1v+n=~x$8h%yneft#NYXdYv992?unl%TW%G`7vH-&vN)_<!f(3*#I&u;eHC|yh
LayOX-^8L@b%Hj0rnP3-pdTs00g>G;4AFx^P)9MmWV~$QLvbNTB|R`qxe*+RVOJP6f?;}$!7^Bw&+l3_8CBK((3_Vp2^2<*Ge;e^o5!)BP*{~LPr>WB
jj(FRDcahZH3_!<CWNI5%i-rGtd0U!tAB*d2S}DekFUPy5sZeVZHUMfC);u;ZtHaAuvSkB&-f{&b7$-QXo6VQFCTc6ifV&M&*LX?N1bs-L)}QSMl+@_
oD{Rdl_dK_y|(iC_~U+*r3Kbaklp^&OdFe+N}4qHVsuqzgoNT&iC(8fcw`a}=4r{nu@egqdGka6Qy71W;bKdgjU?ksS6}zv!csGcT7h0HCs8m+$d*)E
O^PCSGZuwqWkU|~>rFT#Q9Yi`B0=3Ame7}Wv>y*4GxKpMO_2Jv%b$yHdw4k>pe-D1IOS9UGzJV|TXB2YP24w2V~4%XC6iU*aw1~^d)?P5ZMNhr%>*Yd
==K9jG*VbW;PRIZu-Idul{=q169T7^+@)8^raiBE$^E89sZb~a1jiOwq2${OakS!F79?`(1rINMk3Jys1Y|a*d&hpeJWCg^(fz7v4$is=2Z7esS_YA;
{8Ksc@aHBI`tOiQpq;`gw*N7#IoMU2<ZZe`Pg2FSuBRPF2|^Nkg8~u}l;G3tCEjx0y!xlLGjQoeJta}_LH8b`3wuEX;6odCr)p>P!fx_y)8eNinGo3_
xm>r6+$3n`24Gau%ahULlbwsSW2e(YGoSNjatL|NF}$Nl;3gO6sI<1jxd8&|)m`MVK9@(q7DP4Tc%;JJEAkmObErHIp<R-AMjKBqDtBe+LwaW86VM>K
rv=ccb~4V_dL)XO_P<Tz_dvL5hR9))H2^?{n*}oy;xU-Ru*?aMs>(Ht^%Xr#UfT^VDH&x5B6Ti=@c+eXGZX<}%NeFR{|gtoe6V1}=5Rs&{>fwk*T7Sh
M&p;fLQ)2vTkSuMNeMEDaIQE8LLtdYbj<LbNVItKdk`eNA{7=TNkO3E07JW+Q$}RC6*r=OimneUKVeZgJqp<$Dd3loXs>e}_RKJ|CJzdur+bakJLiS$
`LZk<(A&8|&vWakNIibZf>mskccUqsKk?S~&zQ8`dwvw^ki5&|>}`j<VIEdu5#7DHA0}cE_2}5^g$G4!OaluUXZ4)Kfz>8MBWu}%xQk=)=-@u<0x2yy
-Gup4f)!{)jvJv3C5R;^a)M3XbZmD#PI)~T^c$rfu-~5Yh#l#?XRj<zBp!Ab+)^nw{@z50;#dbNy%*5Ucb;tEd@+I8SsG<Uk4Iznp5TdSxNL+WlCDnJ
89EJ|gf@wTC>_cBiLRBR9SOZ}PxZ|dFL%{=Hbt%vraeCAtiS0?P7W4HRm%x$?WBbdHx<Ls*X5QTbg8K@Q8GAcsmb`qmbN-u3qCBr<2kKiWQPR2g=F#^
Xv4V9m&T4A!o@V;40#o8zy9rM1VFPW;2do9U4G@}Go#fqvid@NC0h#m#=aS8inV=gref{f-^FEi9OZqqGjqWxcIbaCprgyKUk6vshFMyi<j>u?0NnRX
eHWW&{A3T_iiUEKQKxs%sG>l8gz-xk;{T@h&q<q{9h4O=feJJD>Q!x@B`I8~^OIdt;J^P~*X<IMGhhVoRpQ^$Z+T>pj+cO{9)F2D6~G@`x!q_4MR7ny
fM}>b-kXta(Ad;QkbA^bSjsQCV>*#+P_`0w0mkVYRGD6ep})-{cQ}pUvh0!R`85RLN<dd@{vg!GZY-TXf`A^YWn2xoI1mg_T#45f+phd?q6lZMR{KKq
o+UjY5-@%p)=WTLp;L_C>b;p<tG|P+wLLz&4+l^{bZLlmEXQUp&>A;Nx$Q)s_SDpGTo7S)7m{CLQl#@C3~gKy{<IW!tO*=!vM|HGb+mQf%o}?EV{zS?
jHIWaN$+8|-d|RL>aDh?G5jWcVwiB5!!YyI;5M+=?X^5^PS6`I0%=Wy4)uNVCTM`bo(HMWO%9GcupH6He9R&d+{pE&WiLl0x#yT)v38=T0|Pt8*^p!$
1&$TF<bDyOn&pc*X|!M8QAL}0L&!7P_z~N+1U>3R(lA7b%`S=$-`-+PwmlT>8M7VJR(lnXVG5|Jx?-nqO4+p^T@tnhM?o^^)iwjopNc9lSRvE&_2oxm
Pw<a-eb&5Icukozypk$(s~W%GK)^b6?Md(pQqi-!E^Y}WXDHqAbiI`jvdjU>{ncabaIxP}fq3)8q*OM;NM7G-6$32rW>gC?z{)ogAqmnM(bSL}G0Di&
P7RI8$FRLb<1r@%paKcz$lgz&NWdyOZ4;!07wzV|57;)<Z+u8DYldQ6UDPacCo*JN1QB^+2$(G?MPdH)Gy{%=F>VJtScIm!YF(hVBk<&7#7^(xTV8-U
PP!17_)u7p7Na5|5uo2(v1?e+^!}0#so6rpR`_;!gLje!%bo0c-zP7iaxoRuh3gqUuedy%2NiV@)sQsFR(D#teCOS|P90uLi2SqrQ6D6&FYnN+9hW>M
RC-Q6zpe(ByJF+QpWf3>Jjl?}4fHP$hVOu)&LspBt2&9r_zmp{Ws%U8IX)FT82}1=XP(+gCU!z@wqc&YOHILSxa0oECd?c91B3%LsjQq>1FEWoq2Xh3
ZXF_kr=d%TiSggBxfSU?U_603pZYztn7TU8xWX%b%;CtgjFZe}j}UuTw2hFx<Edi#tKL~RZ6ylV!(BB(;)Cx5gy6z3MGD83K!vUB|A8$mL#~njLEJ@o
((x@l4S~}3{6zjP10qVDM^#H=wVe8pR3G!nUa+}mz%h<ln74HQV*f57MV{MnUfh=fLNv60p4|oRRAUUS;5rpcyL3z&aj~lM-m?~xueLptUoM_);>Z$3
yXg~K6@%7e7EYGZ)b$Pd+8r&_$-%-j_|xChg{nKwB_-cs4b|3UA*2f)S5G}BmtB-p$SQ!RHG6wfXl?BFbIIeu!v5BkL^dP<cd#k`MH&@ZADO0ivXIQt
t*xrr2FTgbFH?OsR!G)BUm%B{fZeQN7`JsmDyU5krpqUQ(YdsmBqo%BbZQy5-~f@iXGCk?H&Xk`FCp^LgUtthU$}1fUPC??OU2AGFeI9o7cRxOl5+<$
*I7?g)37E&%=B;C$Uz_>D+t!1Jx(&ux|=1ib9)q055OpMxa7Und`ek#fvr5%4OCVV3(0bN5#;gfFgE;w3yzW6PWO5~kF9+~&ac#^B~$f@^2gsZ8bK2)
2s<-BGJZ244rO>pl9n$`$A$pDt4IRE&i=GSyg;|<FCLi|W48^fAvjBtrvzK(LQS_Z_|$otG!9nwKd~8pjv8MgSs+bW=sbCbgk5?9K9$YuZf1tOTl=6K
);{GBb-GHvVi{>jR+MwQ8g+y*!HAYQO1=bE6-z&z?w=4Q_k5y@<72S;86{UG;^c(SwWB^feG#f4tlag0pf(VyD`n;6e6d7_n1}@KGl$`?m&M%T#-Qzi
fOm7}cfe$58F*K?MaC5Vu_>ZzwEY9uM~otF{~NOsd(eJE271A9*+k321DbBy7!csG$vKwY-wgk6{eily?MR0?`CbbaJI^0weKaq1V8;n}Ruy`m+rQZ`
HblzULvk}H01AGgVIze!<YN!)k9ktcXwvh+*D*RJ_HY7C%Cw9mG+2*HhVL}OWz$Re-gCwV=lFAzl}|tmT(J58D_}khhgFs)hSB7`e9WDph8P>ct3CXS
-nh%1Hcsq>jXr!0yQe=1e#kwuIAl2BqbIVEEN&(Crt8;R{3@}j*K3%Ov{+*!R92qCEri-ilg}KelRMF|yv<9$grSrQFwAEEOd}0X`2Clv(;48ZdgtrQ
<YbuGK7<dtuWL5d>ijugis%L$7T7IdfCfY^-jawPbF+3%f0LpCUlFAB=3U~dkX&Y<74sG+4Knpc&il5h<V0Gw9VqhwSAf;-U1vZm+zODV8j|2brz-FY
HnB&6le?msZNc$UDg}Wdl=h`Y=B*uq-)a)l9*S{oNeW3vR+Mkn>xw(qBj}iD?)JF$ss}J!s7a6V9GwIf2!Hw;i0jLB4sd}t>h(yyq4)i`dVX!N2D+g2
%WGn{o$33w1LN1BdSP$i=Ec{%ieT_Ah4BwZ4d7#&hu-DASjO9z3Q46pm6IE~2Jk_{Dvp|8yHx=6tFrcuJm7nO{yY)R1^KalZ*jI#v$F_J?C3W>nUKYV
H&4H$Tbtx~T1`|+2#J3mjN>@uvjezb&ba?=6N{CIZ!F2|3YSVLb{%SJYM&BJ>G>~xqUsVE9dF|FS8Knoh}l4@7@xp;&I=YRPb@P1#l~tmKsN;#?78AQ
iok^}tQzH@8~&-Tk|TB<2)lM$AAkM7u2)Ruwt})Sd>QQ--lU;$+LL)+l%YrnWGLQKgi{wXZQQ%Ok9Cw<jHrDYA0glt4itxbDnU;WVy_Pq=bLaCELVW<
Zj9%aeFBZ^E|bH9NQL?q_Lug6{glm(&rh7+AIsT0of!ObAsmw%H#U#kp(}099e?>gfeGTi$+AW8&KZ-~@&-2W^`t&W&e;0^4(Fjv59&2c&1?&FLN{GX
8sSjWs@G5XoGXku<imqkNUkP*M|4@7j}J_IovDkqr`$+W5iG?FTKdmGyn7~(`L76W_%Ji43&-&G*V3n!C3eIDr~T`i+GXFqO#zP|Pigedx=0Rsa)hfq
eRvVkKksuB%1T3}>DTc!h-D?$04GNh$9r)10~lLNsI+iD03<??5j_8lUW8Z#gU_d~sWZ&<viW*RFj7O2FX-Pl*HrivWY8F?Uj`&VX^<2^GkTBU5?(?@
-eymEF^u_?W!M(8%d|vmH_B3>1wVS#qaU}5F2)(4W<JXqiP_=E>Sy>~xnj;472@z!NZRZN3$RMUAIrwO-djvJuP?CN%Uh{dH|y_rB*bc5*zX131FxxC
ZAy8b-k3NAJYh)H>r4;M*0I%iCVwe0-<#<wjV<wS7E6;_g9@qaEL8eTlW}Muoma`Az+-s^)A~jEnuAD$eP)P`;hTmKDH@Cx-0tiDHPs7Wl}0V>3h8$c
I19~}_;f6S!Jd#?6joI-LgCpanZxAOyNT_W7+w;eke)b)meMeqZ|SV;w>t;o|Lj`rx-9V`zsRv~*N-U(-fq)&F;XVZ{mDuH7e0<9<RB0RYRT1xGGV7S
fOuy~53*jeiQMO@<>}$(Hg<;MJ5e%n6&+{?m+mkX!;FRXEqPR(n%GP>o?c8+jd3yn`hKb3c2jN%)P4&IBr$-0`|4Akl17R<j-{UzMMxW!&B}s<Mv!p*
DSS|;Y@aq9j4F<iGj`SEYjVcEjx%s+p^XKBdCy<HC=}vq6am{&ovVij>5Z-5bqm{Ar=V_+I>w0&hbS`F=?Wf>#XUP7jGuC~k4vISyKg7)iP!Rc>1~}R
DEg@678Un%%Nf5pQU(q`=bBS&(1~I=#}IOSm;>S7BT!I!?`Oo0vIyRqL^cUDw$2Cr?N_3PV3pm-A)}VBCTF|!r22R4sCNaKigM#Z65MoGX)A|s6U;Nk
2mbtwIN^RKrydX%L0uCYx6e}qK)UPJHNd%-w&&<POSmnWdM~AM6VS4Iv+kN&8Zu?*Z8LQ)i)l6I{@N(j##gNX3$WHdb!CU*pq{&W;%=mI$q?x2&L;cr
ya?9>{3OqZR+jUr{r4^B!Z>h-&2hE?U}YJ~4o!fn_~BO*sl(pQ<l%`L4PpRX)C&Qe@{BmCER9cVpsW`?B^@~iFO9F@M2jW-1%2m=K*k!rauI9Kv#+;N
&W6h%eYSW@)O&v?IG5@OSRY#(A=o?IzA9|B)d#ApXdq#}UKXnTbH&2E7h%fb5^n*eo+bb6)pg;MX<0N!Y>ScNmk!zHR`3XUJW*Rht1~`_np}pTQktkD
%_I+y7lpb7e}}HBk0Y-ZiL*z`(m85G5oq~x-cW!lER^_li5dxtT+0@lagX8@$4-`njB?5BePucftc^C?HoTMT0qbP9<g-(zjEc3ba-H$-|HSz`E_W$k
h|D`qii~XBDnWbbSNzlsJ3WGYbio0(*M=Vqd?{i5zA5TSJM;Ei3@Llm%<1{-T;C6)9LEsyFkE@O`uz|>{izDkuk*M<f8%F}BT#U4SURsopr*o{DWMRz
?vfTMb%&f6OS}WLurxOp<Yzr2)8n?uA5>kBiX-E_ADRlmM+<;s0K4YyX&}n9xa_WTBR@9ms;T-bM@MmnQY>_SDH&BDhg(;bm<ueMw*Y)>IlFMLMoS@X
@~)xhms73coKX3fOrgN4!t4X!6_VXzN1vm|V{4(tECLbrNiLox9gSsNTET%mfN@#xp{;aT10;q{sD>d6*O_1rtUsBWL8HQP9>};3mJgwb|F(z(M>+5B
K-vh$<TQ5GAiBqxQnTN{_=8DI@RK}%XrN%xlCvKYIKajWO&&q(67d*(w)Hq@LZVZw0*rV!X7h{zsCyU@GTnNBz{EaX+HMoANfVO-5Bn5vxRJOO3Ih}e
cT9TqrriaxCb7C130#C(_&&n}40@6=kxFildRIr*DEKUf)3h38JDRexHooqlroM$SVS*JYGrGteqR7qjRCi6E2T9E-_A8!?sSX~2q*W<+>z3P4mru!-
;Y}ymA>+Nx4wb8H^ZUd9okhunFjHCqwWBc)h@zLc%fZ4N%hhe~OYjXny|935wR`8CMebpe-*9E#Q3`w_?5bkN|Bh=E3omY|j`%LUVdF11+yBD5K1tfp
p~$;P9tK&>SrgjbCdJHF@hhhJqQkB0a~EKBk;D(o;kJ(1id!j10Q;Y~jaU_{Dr_a{Yds`@0U;3FoP+yAg*G1ThCZ_f0cnE$U;o?73K+1;62Nb2I*={P
TwgV)@?6CFn0EZ<uyLC2TgvSGi8iX657?*t)QsaBnAnlrSwq#vT4b|59*w>wP-|8u1G`lWjFgU)Dro$ziUBA2Pn-CsRL%rPf^ksQT4B0d#5Ox|5)ztv
593!6$N;)>%DGJljLG7EVL1@9%1X*<snf}oWce+;E^ob*CEH6%<ZC4CfB7}5g-pb7N>kX{@9c&7@0CAUWK1VZ`LZ$~yO~l;VLA%hzbA1hl|nW}DM)^_
QEEV9H=UjA#vsUACjTmV-2P3P9XLT$+sVgA1;QW8;v`i>7hO+ponZW0uLxY6Tb2gRm3TN4C*Gf=!Y){!<1#{TQHk+S!B*fw<>cQ^gwLHkcEXvsvBG9+
iLqKg`?VgxUU_BIMOg`~ms#kQad5VtG}%biOx2(h4UV}x8nXPtfk2TMBP|w=@0%!=r_D~u4Of`iod5offN~V_is_^uB*hmnm5#?YtuV)_dp6rWK$HMc
E$mZ{88d3;7vxf27cpPOqg9v5{b<^pd!!rIf>nDYwZK&JJUJnyof7Ki+NJ(md&$Y3E36e65OF0m!<roAw0TIXu5K;M)2tVupC!9tJ^bKKcTBT3L4*63
?Ox}k$_ZBrP*{k3)62>&rsne|RCt5$t|k`;zDS+&r=MNCiyj728|^WhW>9$$p{9;+7Mb|H!%7L)y^Y4UAkVUgRDRO~?ah1%3Fqp0mvRb?GxalejmF6r
yrRVB04z<)`$iK+feP>~o4=wVj#d#SsXsh}h#jnh;Z@cn2DBm@fK%+&Fz|AHqI@>NF5RXND>l4nO4vpM7NW{!_x3i9yqlid*;O2CnaK<vfGA|2<5`^@
IzpiE*<Qw3X8r7Dn}{K%sF(`B`2~u+ucaBai^dpnhZJ%Jo%1Fi%)2R}<!9Rl4*@miUuzik>MFtct&K*CpZBpA)nmCAZ$%h~D&I&{g|EyTouw#{i^zt9
h*@=rw?)q1G-fjsmBcnYJOBoXT=)0V_^g&={S^r2aohMUHDoDodj9Os=`NxA8M<=EpP_JqnTAR8P5h5K7lCA%r{zz-1axFvccUroB_uX_Y}_mQKl##8
-zRFR+}ND95sqN7`-VDToVAZqMEMfDa{}7!U75n_WE+QU*_UuJsdLm{`si_dik@%mUDLT0Xq!93FUlQqy?YI8k*vDnKR;Vz(QHJxP_GcQy8C4|09O=L
B6f7?fAP{_Y^83%u^e&Uvgjw1Z2YF)&;54ntAw*WXa9#!HN+Qj5U`Sj1{UD#-MQ3<hGx#dkLo3@)}{0G-zv)5XOW{!RO9CMtPze;PYk=HK{yiW-y<~9
Ad_xzO(x_ods>MPjxE`p2>H}Kq6Zb9`<%wH-{6w_FQuE}hQ~+TXXy;6*im{s!;^lykpgSi4ugB_p$jrDER!VXZxN>Wv0(!KK0Azc0hnT_=<t1cyFV3d
5ba5*6^!O5j`}<axLvy6s<O<ANO@=5${(7HBc{+fw5syZJ47u@NTYTzgp2FWs-j}OqZ6w20sRC*M2R%uM!>eLu*0dvY4x^s!7r5Lj+6;!N_uhlZE-%w
;6VDLT?13`4Oy(Zk`sF2(J&9IRY72VhtqPJ%wGe0j{{2y*nr7U&SRRQ6(nyH)*7Z+d#@v(>Hexo=$jS6V7$^HCJ@XwQIThz<ZYK?=s7v#oOoEDz%dlo
I<1`D(!%wpECa3~z3oAj3Y${fre`7KUcldmy>p5B)mbe`>~h?ov(WF71m>aP>k(nxGA0HrdjhkGE(E3mb?2+2h&Mrv%o6<DBE0^vb+r>+R|9YzBr688
9`+!qy!Dm|LtZO)<mU_Lpj;i4;=`=X%L@f#f*@ehNHGG89%2pVlnvCDwPu3>>X%g`!m2uGUoga(l>g<o=f_csDu|1Vb!Fh8;ZY2UF;G(%1{(-6MRwQR
1C9L`xS34~jY8J1^qu;)FG)C0z+{%Rl9g@}xVaOCA2XNw^R#Z?O`c?Y6dH%}md^|5Zoh<NCp4tTn<YJn{@iN8`k!lF{(>pYboNu$YxqfL#$b|-K(}uQ
U~DYg*M7R%X27RXi*a?%eqUS;0U0J~L(Q}}B~u!^k<77TPG)VnyZ(|BW%jnRVGYfLAE&JVf9a9s&govO&5n%=`aii2GhhGVpTRHW-jSVVR(YZMdAJ*I
NmesCM;@l$tnEnZN@QpiB^KVO$!8(C@DE_EdeWz(-(D~M-Yq-$ssfmQyY@sQkmW20b_~?<t0bQ4Y<aW0&&|?5gH1uQ<Z<<YwFygr-Dyy@0#FsnIC|UF
7opZTf~27#!0(f~aWP9(26+lG=fEloLDPGiAaDknT9hDD^?kO_k$)gunZx_F*^hdsvsCzSsW}gT4Qr}h=;3+9C~AJ_j|N0qmBP+Wo|p-SiPy{+>X`rk
PtLQ>5Mle9c)pHtrMbw;d&AMPPh3mpIk+~hHL}iK>Rfz~nKdGIyYGz(9%jMvncnodgbi~?I=J}rPI#(C^I-f&VLvw*k{~NUVd1q@U~Y!jeznYx@9q;e
4t1yc?KA3}?mDn(MJ@-$gT8qlC<C%o9}RM+WNvb`uxRVH60?(Tn&a#WTgZ&OY)nJ<A2eI}RNtYcg!feLW}yl4=E!)J*nIQ20jUw+A9FahR5byC+Ox6n
cg&BGWOTs#ly?Tk`g3QomU8t*$<q!X`Qqd-w0&h-&^#jey0Rxjoa9Mp?$aOHFC}8lk%o^8u=|@|%l3o@*c02m{E(ZoSPwSRmNge#i$Z=uop8`YKRN7D
^@8m?+Jt&GErsLJ7EZgcD?j34N)D6vIOck;({1L0m1E(4##A8q|CPHeO{SxUkwmD)1iw46nj1S*5Csvy0#aD`nPi+yT)jt5HU}=)UM?t%M*3=X$b;~%
U9!9ZZhA)&f=bs9to8GaR+x0i`Z#*X$9NvNu6wy16o)9~K#5~WQS_X<hZJt`Uvxy?geN=N7LqKRr4Hut1k;6>b@0!Vu_WRU<rC9@63*;(O6cCCxpkJK
dHkGd;A0z(Gtp1KM6#@$S4hY&&(D`KqB*UFn3Z_VY)Op*{rQr2^;Cn%()R!LjPO4hakC6&^{-i4OaDJ|+0eAg*wZ;(xBw-O=vo^PAhDs$?g*G?NF0uu
#+o*>6|*zHIgOy*tXys0x+w<l>KI1O?^07<6k{OeQ6{isE~!S@`)@f`m}jq9ENx-2G3Z$U@`&rZ{ROS}x4~0|CYuCQ`xE?Bv?^2o-<zFx<~jZvKHUQs
`t)6$MpEv`C!#b~n|!#6xA+=xs9U$Q{v9V9Tj39XnxicAH~WK=n<=0I0BO*4IIf0za#c%x@)JURiwcOYkc^d%O6JAUrt%WVzc*=gk4CH!T#fn7WbyrS
5?m~@W<!>gRWbRio9L-r9}Y-*McZH}Fd9tfk1Y@xywq)5CJ)tgf8JGgY$Ez2(+cr*B#sWy+yHLEZdVh<CSAMd(5A`-ORl`EJB8`-ix8PV!~Ns{gcIq^
P-*Fk=ybMCY$H~N!23%>iY;Bke03n__a(59zh-oyIQR|A{?yLwRg1oTrmpnOMl=IZHuNc>+`osEKQ}l|&YLBMv7?DshQl{(WNw6J{ZpIjhW#lro;$PG
t6wj)WYscAHF&0E8A^jIQB2nb7=aU4#kT$Vr$Rm17JK=t7#PM!U7@lmo@QT_%pJnQLK>|W4n3UhsPx+kSv{bqAzp-*ZD9cma4TyJnCgf;Ipx>T<3D)|
#MWwAT303Wr*BVnd-c$oRr76GY2G7_N)59r{)L+^Kh;bTP;Zil&$EQ0XGb$E`wYO(sUR*kWtMOeLOOYL4cWPjGGpQJ6?|ajkYvjDKN5N(83ax*%aLGB
<tnKO1260VD@88ZhVSapo88@KYNEYk;o|q<k2TLe?$+5shGG!FF3r2f%2P3%zuZ3?O!!A%)E@d~A;=}`-o9$BF`>qBh#yC$H}_?b;hAvh^Ztu`YEklj
cmp3`34MHX3>nc`T6h<UJcX`X9rJG_<q38F0U0@=vdBFy<A+sQOvd-7E4V=ydg3BHr<5oH2$(u-w@c-0W|7*xU-p#CEF5OJpaLtwv?G?1Gz|Jrlv(@J
xH=m8Y@Ox;W)V~)p<J%@$tZ5!mvW(_RR}Svwhc=mK)=>Tf0+UWbrG(#R}p=>f@sY2Dty!VazuZDB_@)(=}jAQhx$mgiGCIU8W}AFtjbKM00ES*0+s$V
dY9|dvBYQl0ssI200dcD
"""),
}


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
