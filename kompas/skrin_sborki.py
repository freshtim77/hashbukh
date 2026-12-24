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
{Wp48S^xk9=GL@E0stWa8~^|S5YJf5?Ee&;!(9M>@B6?0qp@D)_&>6$CRO-oa6xbt4~_jEIAU9QxPWkgT3A&j!g6fU3uPFt%tqb*QQ0QnQ0f#ok7STz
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
SWB;AUg^9eS+=QBP^6hpoz+4k(y%FgN~n?<7qH`N+v36rBXMk3I<icH!1kj5&_Q-mCEN2Qizq{=7Mp7_^JMkINF+($YZdGTjv*QPN)Qpm!U>(WWNd=>
e7^#-k_{wbdxaGyI9D2D#Dbx1h*2T2OgaqNRMK=pk-<kNBfFlKtyBx%A=4`mTv3Nci;5n91j5uyBIGfYQXEwn>+MH95zL(>Nx{uVJg^sz*{}rxB4SXn
I)4OYr99{-6}`ev#xI*;Y1F^(mud(@^=`6sR0&d{Y>iy0=u~9|A+GJ!QjJ+<tFwR<$gw4-1bBj0ey?Q%ShsM;=HgbgQ4A#vVKb#^I`&YnP)req3;{*P
6~b!$l@XUuM!ZY_{837QuOnWy`IcoK%sY3IRQnpt0lxR7w)_fBr(!BDHdC)@0z<k$&2_jhY;cMo`>PUpR=pOK(|?YtI_ZR;+nX`S14s8#@WFdypSI9~
ogh?o#p&L^_GeP(d&jCURdU-K8b^}Vo+J>iaUzn0lw2Ze<r{-?MIa?cjBuR>WP6keHMS+I<hRuGr$u+DNlk?=O=u~+m*5fos!m%+FhNJ--}YptO_{>B
_gvF~UG1J!OKPm1@s+y|Q67#1l88Ow@_Wk$Y&@*)#%mnoxR6q4HHBRRT@4l<UcWr@24(~U*5IPB_Ca}j%6tALTJpMulWk#Bq+*J=(rCWy<3wO#OpwC6
otMj;@e4k6jS%$R7k!j`bTkELAqb$$yn_h~g03vU%L2|xtoh30lz2H6`1FhIL<SfvbQ;)EfM7fkD*(<zIJ28)sIt52$d7c<k9MLCCc$`=Eh#Q<$gyT{
lohLpyp>2Merb@9^twZay)g#c+L|p=Im@{U>emSu`8o|2m~O5>&{fl)=U~d(v*hwy*=<vD6X1c1HYk1j)4&&P0j)AH#Oow85(H^BUu%dTp6d)1IPel-
TetiQSJF%f>GBJK4inzqsbu9M)4_U<=rhPm=aK1htV8V_JtS;B_fbeu+p|O>^hva(?&bbwyAE<D%_+NPB0<t@qhr`Itst2qE_rqhm(Kz@y>(W|%jS=I
4MTDI6Y6^Zl=aH;rMh>X8ylk>!27qne>jRU3ZGAcH<d~#a}01w-Z0=a#F8&R%M;U7#|{{0bNnNS3{1r4r#fO`DPNm&SPf)GO%L6LgK+?nvm(~|dniom
+#4Fkr!I|gRlF3i^~JoULVRR6Z8<`=gU$e=Lam^Q3kD{ewQ0$lwB}>oUx20tzepGYHE^}zGD(+7+`%=Xlb(er_F{a-90ODmYC-~TNtm)~XzPR`;%t!}
4aP?L2#!T+;j8=;cQ4f0`pyUPiwyi|;?`yMGpnl@zk9K5-Y<lVxlFt(t1tT23Ofqg-X4EAjA$^ALa69tp$+~ie*(HvCFQf8*iILT&_?AYge@bMQRiYn
(o`2S=-^?od4`0bt8Rg4KPW}*qQvWncI-IhCH_&ySW1+#cfYR<$IfU4B$@GS)`|cLO@_xBx$_BaQ^;p<C;t<)-sZsxiG%C8T8Q-2gM<7&qTl;5JZiB%
63dCD4asx|J=9d3I<vn#OpESdVv+-No#GGq;2UKW@9Ke{d<9@jHpR7*ra?;zaspinZjmR0NvOks<AgtO%H%Ojlgn=`&34+mfs<>h6M1uMz&v@}aU^t)
r!(cju3`((`)2@bs)c^u%eV^2K|j6FsKvdUnY40ZKO!=}A`^~*6W`~E8Thm@4(FLwku*)2%l@7#90vSE8x}}iV+@z@e;yl{`AZ>vvoUOI_F9WF2WsIL
6Z#lAW~UG0LHcNZ!1j7+x3veE0%&Lk+vb26T7_FjR_e68q&(acx{;m0W47HB_dbYjK@JYB*(!IQ;cTXuP89OX<b%m?&w0i=gnEv}_+369{F)>kUBY3B
fXOjT3s!$&V|Y2~8;K`_vj)uvXh7jLaJ`vQX=5MUt!N#F+my?=tlfT%up=<5zThOHv|RND@9S!@k2q=SPk(mk3?X?UJjC!y)5?Wt$xwXRx~I-pKy#yb
E?HB6;R8!LHNFQ+2wLLs(fFifmYD-lM5tTtZO=K5qrI>$^!@6@=)By{?d)V3)lKtKAsy8QH;I}=#{k^0AXgX9VPFd70)X)A%=Ik(uaDz0d9VEDAO+XM
Z0)e{EFk+Tufs+KEV)%Fom=py`a?7I1PGG4u8J!&IDB?ypsf}<<e#l<zY=ZkTOun~4pXY~`{VP-T|SJAz7w|b(UP?|payH+*aSnDos8km&7@yhjHtT!
ysv`*XSc-)xw`}cG9bLq8?o-^(^t6JWBPe)>EbgJ{IKQH2jfxeAX7*@(GmJEW(SU^?C<EXq1<w|s2>nlR&uFNUv@(jSiGYtD|pq_f<afDi8;dEH!iZ<
uLnrP1$LjjbZuj}<SZW*-1z&iwIOZ5aXRm|K&?g2=9+;aLnsSH(9BDM-^=OLfkW{<Nr*&QDp5fb4|Ft(R^2O!mfmsTb?!$+7GaAI#8QE6`*&1ffb&?;
*ix3^fGbhf3XkPSc1Z0x(A6y(=$ho}<U1!AtNE*3B*v?Ibq1sryHH*-LHRHYNxO7L73sCROO4Bl&6iNbcpl)&?5GSY{(C%J+iYPwb&~Y;$C{PVq4{eU
k=NLRn>w|WMw5)7{SmypsZbko|5#ks1DbX;bi@B-o0O;IOBd#CZ8FBt7Y$16U$Tn=ruRE2MWR9`uhB-+4Rym+J3r>Ap)Ev1Fb$q#8!%$15-2@heFHgk
&0ykLT$`WTD4KxpeEf5495j9$TdFQWL;X{h?KPuNUl5ba5P{Jo3clF@IRrQYFkC=^{Jx&iWTLHbeO!l9qytt8TWqT~52q#E$Z^4fX1Cl%PfT6Oeb&NC
sAW4{kBuQ7)uTvj>sTa}1j~S>LrIh2#6l?xXrWaa|FuZ7hwUQ0@x2j?wMXGPjc`gG+jGMur@nmI^cAlL%P6DOsbCIyqnSI<c0DJ?nD7;_xX_lEA+8}(
i^IMZ)`_a^S~m1kfK$kk@{b-v33z{*XA0hA;uLdKMRoM4N==M?l7fJ;_fS`z8LTxVhlwD9-u*y*br2G={c{bpBcUIPj)`cF5}Ztij|TAzF+lgmlXYiu
F_FNJ6t*Rn<dxQQ6<L=|-l1Kd8H;I#P|4>ec4gVeBJhABi<e;l=9>uhO&;ypw?4k*9seir%_jI{C=}+TZ{ePyhAKqnEgKkHfKX+-LaM&E=(eU-0s5+x
z<rebKUtpbV#=&V%3goK&}-TxAiVQdrAQATE&`sU{K=MH%Qg<EAjkc^Z{hLU0n8BqL94+cSilkWaKV*L<CCB(wVW?`8Vw<~#zEWd*fl2lWK!$-V?1Q1
lHp$P*fvOl5p|)w`;i`A{afZj2VvmHVLsXm)xS}Q36}m=%F~x(cwrT<tMV0=ekCW<cBKOuBiybonaXFzw;Vy{ZMWK6Io{ndvh(489r>PlFaPo}Jr<nm
jF&XAEG|oh0$;6!*UmoK#y~^SGfYG_w;WuJ7476h59EkGQNN3<an#oFVwRe_X$WCj9Or;kNy&5MO<WFSSkl^Q(6IWMOZ=l@+vxzD9pd+zGtQerxYN`y
ud=nvXK&rX_{4Rz(CUX#m4TfSw6v3?t_B;%AM6z!@yHyk!_xc_=#S-$P%IY5_SR@rRmiQ|;%~uaTA&)nbaD={gn<oUws~}>4vQ(QyK#W+T}6Zt;kBpw
_N_)Gkgd^^1wmji#IP2wmQ~0Z{h~it9Gj!4*(KKSdoWUvjN5wLwa3NFm`Z2aebjEqJP6NLcQh&Tv+4f06_)iN#nQ*5Tdok>5U6hnVT)AAgKTG>jzF|e
1>bAmV+eR8x5s;1;Krgd5KN#t^DIQa@%aQmJt8|Y^%vKXBN%QacRe~3ciu<>?UHm?mfGS&LS||qUn^QQbvtr(vD7cZK?ETDk0^AL5z5jlw(T?%Cb$Rx
ty697ynUF6RNOWC?!t%-q3B7*S>vmUkCQ0wB%$X!^I1!uo}+Ie#3CoPqtQS8`#!y5e}5DA11);U50m|TH?JW}p6ab1?!JE}*GZ$PxaDCZoTB@b=ED%Q
LqK{XUG#cK?5_tEop2AkkqS|h_`s8%g(T~V7WE`FGPBP@;0krqAWnuov(qP^eyD{Yj2tRn2MERZFA`#)77km~|2_ADT^3gQzRr;LgG&IXUMEyY9H-+=
NxEsh-g1Fnn=~{{`qmRT_mn(S!idPhq>RLD5>mFyW0VD+5_jKlZV(9?lRZp#-<TL1V5QA}2XonV+CDq40S%EFj}$b#Vw0Ut3oFkyRW7^5-wbxNx5OX?
M+U~Ge7I-)iqB(@O`5|YvA4XS1FoRp7xr(FS--{URcW%9oA8Yl$wI8~sg0!|?Le^MQkbEXVCNr5QA3TB+R2*b3J<@so=lE>B)8U;oxJo(`Z6%PY^D|;
PBDq4=WDC_8qlMFwxx#Nv_{jjhf4ZTN9W?HwySSf!f+$4$glPw3ZaD%+m-v%+~UOiBI=IwQbD-rdb=$$EW9Dx1?COaZr0W(F}ic)ht}^7jy`m6f4@q6
ddjLj7+Y?oe|DThC;T)$>Tf8gohCZ;S)X>2tBvl>44y=vinwWl4(1M)#MBK!!>}5Wos=IZOnC}){=G_qMin#-rEA4EGum0OVuv#ybI>RRkCb|Rc3xe1
;F6Yv)Yx*s3~@Y>14te=FvWLV$X2v)pOhVTh+go}(D2`Bjm(5(;sQHlmaK`LqJ&BNtb-0~Zllh{Dp}6X=1gm$-DECRE@WpMef$Ethsb2FP|912Vv-S&
avwA0Ec%Kk_!+hrIDmpaCozD@xS$<yOKF{Zk$QUpnslfx7qniEh61{w+(E;PyhM0CD(Xa?o_+DAH?|FLg#?dlMfBEQjwfEAShW=c8c@f^uqEKjZFS9*
cB%50I|y<OEjj8kAk>`G!cmW+$Xz8*_en47+T~q8lrg+l6r8EcqsAR)rI4|QC2Aj~Cvpp)vGg4~M<Pt7+L15xyKj@iF+XsI8$tO}D}t`b5t`Cisi1-X
;#ym^PPZ+>8*rJ%U)?M`QPS6Ww(*Bga-V#T3B3jx$a9qQ)bXkwKblEZXHm2$Eiw_Ab`;+Vn`>LPKM+56^ohY=b9(qnT6gF{;^(f?6V+zOE9ytdQa}IZ
gIR3V2jR&goh?nKh`Wn%3arXq1W#7-^$7qnL;2w10k7oe+To-rqs8{*ZX>!_CNkeamGb&ZV$*#9pk2=$@KP6fyFm)^2<xlRWcaqVnk&0nV)_T}Dy(K`
vaHn!Xk1Npr0IPoWn>V^Rmcng2%w)r5CA7bv<x56;Hx<@A*&>rA|G1RE1yr+cv+wW+?=+JVQxaRY1_%bpRh2OMt?xcIA@JEICsSN$OB=0r?&q<`#gf^
&i$L3*kQ;Q>7P73?#i+dOWNMCz%&Qjte@{)@sy|rmW)QlZ{FJCp!ww7WH8$f^l{-B^b2JF%@yOeiiD^<l_WBk=%evem0!|_-%J*my&F`MBvM<*qj)nv
{ffp!k!yknhuRyMumUGh#WwWPzW#NTZe%f{{<YMb#18ZNzzMi1-VuQ$T_CwTNN%@&8=2ffUeqTG;o-U(<uoGb5PO3QLQeZ=vxN#a$EHIO6(}k8dP}l$
$oF!x&WAR&(2dm>XNKSm9)Yt)*ID>n&>Dra9}T;2`z0Z|r$-Bq1YU}|Xq~gKR>+IOnI<BmrD{oEC<az!?lLf2C<?lo(empFkpR)vYbjAgoQ8CUh!^cJ
*TJXQaDq6t$n8zLTkV|GkQYGg72Q_<6~1+Dz_)p%$7dCD+fbWLWMku`qU=gDp`o{^98M#h86oM#JkF?YrCAqB>s_Q80RK@^GqlqLG>knHyz6gp&O6q>
rpr}+eI7h}Cwp_oQx<Q#*s8r-6k5gKapk$LB~E+kBeB#BA|2gmxpK=`t8MQn7t9VlyVrp5@VncR?TrK->cdB_p9Yx;*Pr;sopMfnjgC|a3>F6M$?0@e
vT<FJaQ0b65m{d(qn^L2qcA``;?2t-;7!)<6=uIoMUM?f)^6tWftMnWlN}FzebfnRUr@4+X7_-`A>QRXZe!u_^!JTd3EvkTXo4~eU0f2LoafSvmN}#L
%=zCS(u?3KgFeWjjFhR-6HG~s&PT@RU>-<1mMiA-yV8WbXI4If_U<8`vlqzbQJV%B;wX3p9-^RGlRLnsOC(W<bp}0fC?{qCFciEO+S<J+l(}E+)|!Gh
cL$&+sqZXz5Gr{s=q~Hz){|vSmKB#N9S4SqR3UNL>*af;BUBN7#Ex};^(Auf)A#Z<Cyd6NbZ{T)izhAFTE=@a2b5IKV<U#}$V{p(+ICxW;bBN-jXYA(
?6En<1{TT8&g@+4XrNE|268M0xN*1o5)Q0TV`c>MJj=0yU1eK=#ZBwl%hSWPES(Ls0uBJpCVmR!G${8$(g6`}UYlB)D^*M17rv)QQFl4Ke1W^IM38(~
l43yI!OIg8wu$Rs9iX@u+;~bmUNY}I{JX*!vD0Qq_`Y-;-V^|}8C>(B%-u_(b|hE!YDJOODsL}hpV@@h3E=XASQwhs&<p#pA;}Z2K94<*3}&Q~f}O8<
;eUDnW%OFj3}~Qn(^Ozwmf~J^&FdinH5cs->8yqPq=khNTs$U?ZFd#pvQu-(`q(#6pKk~4OATngn%O}n>Qw^55w6%ZH3s0%*JG|~$3HXCN)LreT0i}-
5U<?gP_nK~`L)BtD~-GyP0e=j?Q>2jHsVI#ys%#A!$Pyw58PQu9c$SWogiN?K;p-J;dYb!BfS*wt?}~760_{LwKHf{=k=+a%k>Y|qCT$WB{WjWyIU*r
u|Td#LRy3Ykk4IQOvJMJfAtkFvLoXn$btF7tl<4bn>-{rk})m@W7NM2?(c^L?L^zTG*#?#yaWO$^L=RWu14QHIe)$el(sJQIM}!`XYT*a*Fv$C=V$EG
d2Vna)4aky*gn<L@B?u#j+qN>AtG^lQV6)pp_0e&F(0keBfHA3*CCsI80VwYK-O@{`(NT_Q2x)vWBjH;iLFx_Zn$`o|9GLx)vhH=1xg%Gp)8onDC^#|
nO}a@ERxBo;Ue8r9^n)eZZEC4q0SDYf+`BIW#NJwz`aF$c^&4lM_y;Um<^7UiVD$sdE}h-jB)lPGC8o9MdF$m#dSdCZ(+osU9ZLK&2@Rlcdvdr)65gc
#Ve+QRKaXKe~nkJ=$4Kb-~HtN|L!F-e$|^8KDKG{V-;b7xzv6JJJGR{F}#xHwNKK}l;`y$_iBZf`F!sKcgOlMM(rSFLf*52okUpW8!ooM(!>3w13{#@
bEaT_Fng+9??@6{%L=7Fezl%xxD%+u1+zRbYG*6`aU%YNa=}nfT*v5bbUgPiIofgLGQ-F#>O94*FXZw%f(kyt2~Lme5-*ldI|yFPnye2%<_NoCH*wVB
q2qf$CP&=|Vo;?NWRkQ^?k%1kF@TaWiQzXwWjyc-Km8J#GVpH>`dv0ytXfn6OrS<K2J}WMcQ8tPgEKHb!LH?MTMosra2Jz|QpUi5#8^ZrKU0X94xB-|
?Z)7dqUQUgb)vF;YXfXJTT#<tT=XVag^z30(aG~?2vG!DQ|Y6TV^qrhczvbsffdsZ3RLUOD$zW1i}6mQy?_VkFUQM10C>j*UB^d4mz-;r^=3<dMjUvf
i`t6)VOKJNvGRhyBv(d2JMa{Q5vj?=6~tH~QxmZ#fzN#)Ze<H_F*qef6us6twQ)9P(}Bg0?s-|$Q&-XGc1jQrJ$!c;Nt@DpQief&Sf|aTPi-|z@Re7v
n!B57@<p_x%4<ydxU)3nr0uuXWNshJL%v)T#_VW2$B7Z*=Ou&{CVhrbh4g}SVOne3q=A0b>#LwTNh$l*8v(tLJ3{~af`t{DI@WqsIxL@^G6Nnt>LFUz
7iCU5SKFdDl`HoG@o+yotCPLr2t4Njh<CsA>acEGk)O_d8IPyUCS{Y6N&PaK#M!H*9Ls1A492s|8JFS1MfgA=5%@z$YBvTgtm-VFIa}1NsqoG``6#Mb
cRS)4@T2D-#nlZSFlp2S_U%0w&z6v-9~()jk48M7T0dnFF-%7v!q=GI_9;L6o?;2?csvlL)fNpubOOFwiLXeR2w{;Gu2_W&H$I&w=6X_m0>}U&^JIsK
VuwvTVF7m)3nF>zI40@IKD{A0eF3)6A(ftbbfuiX%DJCu)IMeRs;8iBZ8ZhdNhlio?}Jgsizu*yzcnZ^>C(IFikkz)*?_L)!f;`b=awZhJ@eo-5`tBX
ZO4zitfzT1|2VyYtW^zl+H~q?vVa1Q21?oPNmEu0dNL5{yE+?ukT}9rIfx8R0Sb4mN}Uk28@4XS8<R=5qXDu}DaHuFFosYJ;9_U;PxU_Z5Z$5{Q7)p?
m=$+I)PMaT$o|ko75Xz3dv$i16dDDTB{6$e{~myTCwak!_HObMru4E2S$@AX87twKFVzI=Xx``a%TRj=j}8h=fX5duA)ALvCbGyTvTo^qdW|<`y1;F-
<|<E0G=ZNMM0Ot))jndzM|{xzhT{3lezE04;S|k8!y63&@p?yB2)Ch?OA#9>Y%sk&8M&rceQhpOsLt{Xtn#9)<EASZ*NFIZm^8mXAz9_6U`0*th%~ep
h3k?9oGZ{)+JeJhj+PE3iTPfXaD&EKNuNulSz&j2E`{%`xsa0)qCqlv|BKkZ%%!lI3_g|q+KKTGAVidN{3pGoh5S}$eU9y@7m^Vg?hZPNw>WzVmWeNO
_ZgQ~yoVg2yF588=?QEXpImBwbL;s&IByyYlCQ5o52htfP%o7wPRS@%*9QOy!VUN~Opil~U9Xv>eF?U^60!VsQa__ZTL@v_s%YGjEgaEVr<Ai+oj`5B
^VHiYlRGGdWR<&J8%S^uYml=-j_<P{y~rsK3yp+}5PygR|EG;l#)J96PXec}pha->8h5#na4}O9Hm`(qG@0#h)YxV)12<vYwbp^vjgjMs_28t|)?1cK
<#=EYTSwWr_mTbec)o=CWE?C**I><WV$3^B%y<~dv%hA*>)_fF>Ag}79)gr4SLAS6{cFA5L{JTx5UeCW^Z@$-p8LE^zY?T`b9gWm{G#Q4c)TtDV=fl7
(&a#08+pvB9*MH&h$(S*SA})EePNU?Gw&~~m9+-!r^9CzLcIvJM&U+U31yzJm1G!JcdIdBZ?Ii2{D@OF=c-sCw*Q8h%FIZg<vtwwaqe?AkR+(AaAp7!
d=|DfYF^HCE$#(03CVYs(;VkrG0>E5R!tWU>1M=)N4<t|pF!$tW_Aw6HN_5v9z3_5mDE<@cE+$_GljwNcmCoU9%(0mmZGf;k4#uoaItIIGhg1ld#D4#
`VgdxP5?pbHG8oSG2+>QA2=T*l)bYd<k&sl8{4tJ+}d`%P`!Z@=da7fy?j68zpiE97wO_A9+3CxOmZtz7EZ$Uo{Ig4Nd?A*cc4Y0n)0A6d$^7DUew5j
@)+?&R0>k6vd#UR=IAD()jkk}cD#Vekiz>k0JoF%5?#tT(6DC1wgp}YL%^GO!*sNoz6oWKo(mM3`*W3{Bm70p$0Kuz3uErLKQ6ZB{cY<vP@w@G_`Pfo
Ke8lP&Oq<k>!cCQ@>4oCyHU9&k;gl2H(H^_D-?k-wxaw~xUcMYPNGh-dNZHmy_pbK>h}4?13s7Vz~!?!-DC|cx0BgU@r*fxDvPQUpi+Ht(Xaw=24+U>
g$Y(PP*X|S$xPGxzPXVZ7%-eccbZq$`-Iw6L)q{H9psIBgY;j*I@mT#xL^W>AV<Rv3Lq!|XPB*Y(#qS?(Y8W+h?*Hw5CZ04apYl56<xlDX(heQ*-nl_
@)pNr6pvBM`aP1u<tR=rTtw&iJD9KuEH|Ec*CvA6NI3E?uBY9uXwAW`D=E-TqoL)yU@K*F*=JGZfOJcC^-+$4G>>Ut=uSSS`t<a&`;D2LjFq@62_EjR
^j#qMAgG-5#5;;MU<e!8@>50ot(G<j>{B0C_>}>17kn|RJjr59rzvA#>KhFf(H(kzQxS6v5jmPV^CHIiuTaG$P{>6xCIl^h%u<0b!XO0t+z7PSjvtta
o-veAi#!E;6IXeSSAv?kxPEtlPK1es*=V$LHIOU18t7}AsE5mz%#J@bylBd|j#_}Z+M#BgLe=M3;{?&hc6lMkc)r@OE>vd=gqa?ml!P}lZ2=>i=@ggl
>-;&yCa!W_uP%Alp;U)sdQ<fUyz_X<9LAOy*38cvu~Vq0(An?{;YC7iOl`Ljd6-mSZ&UmeYJC0kC0=l8K+Wn~o@H}uA0;u%G3qt>vRF<g$52ezM3nAR
ORR{<v_PDZ)$zD(O#uge+~#?Dwiw{NpoSQSDb#2Unm<C4RbZxT9{Lh^ohT%N4Tn&Q;FZ`ZH58$i9GP3ua8nkcdKe>tRT5$|$MIc#uw%eNc}_%y0G2ML
ZxziT{pm?KGxX#J$z7%QFF4mOnf!#=kzVw^ucl^fBA%0A%5s`BZ6(&O%YF9XBn~%Wl-RI&QDV?1NFcumd`ukI?!9b6x~2`wxROeBf0zaC2F>`LSUM@p
xh~<7V#ctVZe8NU)|zqSJW0p)%e6~~4XSAD;gC&5+2%DaG$Zn-FB4)H!;}%8e0`EvEwNJ{S5SdYK9ftFTztYom!n-o^T8l|A1^0#;a)gq9CeO?8X$v%
4-+{YCZJ))Lu2|4O&uH)8_~S2Ulz6RZ=z@H$k1J)mJQ=bilsMj9fjZ`)6DsnB=J?`x<=QPQh_0IM?NCKC-voI8DSm6+ggpUW<s(Q`*a^G`OL{~7$|&S
7buK6UIJZ*ffK{4Q`xY!)aw9Y>}qI>ayis5-Tr7XM``^FiWAj9VocOry2(VBtdzB>pSTfcWoutjs5QC>L}JTta7n|x1QE1?_FpH5iuP_4PTPPG22U%k
;S9TuI~m+(aNNSey+T+qP((=6rrxBnvCttE11l@y;lmLht&X%4VAb0@;v(TyLi}EyGiZ+F$oE?kDvJUG=IfHG03=&%(JSGQfLzu|lfc_cHx<Qr=g#t7
Cb$LBMFxBEjngaVpV~krUcX1I$g|RW-5adbCBL?Ene~#FDTlyOpiHCs!qok*^|@cXl$aob`xEMgMSxj2cbO;q)xQWyz`W_ZF#62|-ig9qG$e7<@CsyU
6T^eLWbNgIluB09RvxKkwGhDqYuAWTd+3DzZ{I#`*z!+`8NFOUJ1^HEB@%Nb&(E9WgEiYsk<iSK=oQGs&}73IQ#=^$vsN3TrQ7GbbvsNUpt}9-jduzd
I1@cF$(e8XEO7(4WMB8qajH`%zqgU){KUOw(&^WtuFh1oqVGwhAS8}g((s$?nqQgi=^2U&&=^}f-mO{X{RnDgtSs@&Y2ViX0->%^r|XW9m1&fAfBR0r
E3&B+erH}=8W7ps%4jyjFWc}5#2Ph82c*`;v?T4(ocYVO2;hp?28^(3zsD`nYC<a_rjp6{v^U;V8QQmWGf$BBMZ6pcG|q7QSF|wZT$MV>o|)sQ1(+%o
jfTb~Wb#kZ4oVYgn`BCM*RTos(%=5F+)Xz#`ub-_eE{}gZI+I<hWb<x-O=M>$S;{d?3OqoB?3yqzRm)Cgkd)4`XdHkB*=c=|8bR$1<VS4`eGe=ZXH`5
Aqr{OZZ|#Ae}t5LPvNb;+Qi17#}66D(G91`r@ZRguVh2mU6I&yneU^Xpl%p=CslOI{z}-1e&KpQ=OzXScWDpr4-iY`jO{k29KSClCo=<~_hA0?*%K(r
M)TeIDc>-Gu}X2yGDv;AGD|lBpV-<cLnV*hTJwUgDy=#ufkx5<Cj8golM;Rpf4l^Zkld%mf#<BVp|6BA6O;ccjm4Pw!d*lp2SA;4^&~`3cCnv;lOTjk
5%;jhdHk%JEqxj$+f6I8>!L8KuN?vhUz%|)_IdU+JhAz{R`=)_wQ7<Fk1oxT1a2E{F!DZx0}Jh~Q9dZ@J&2_e8m-HQP`q#zc29)aKunGoBe_4%hYTeD
e@+bh3E<TJ`n{v{VcRWRS6|$MhA-ZmH5Ec(dQbjSa{NDQtCBcz+G0t1^+<CPWzUY*+%f~A9u(%T^ZH7}<SlYQ#;449+Mrp0s_^48I}u14et(r36+f&5
A-{LW*_DI6Aw6n}&oxEz9Pb9gHnB6{@jJ`Jx$oY1*}$V~XoL|6uNFhyEPL2m!R`}hb9G99#hBN1UkUpTNq9+ejkV-u#uA_gE&M#lZh1k-!#FQfSQLA&
>2Sw8*PhP^0^GVvNP4$lmUY2Pi$8?ee{osu9s0*xrefx_e;`M&kV3HW6l1jqrOHzb7-=bd_t{SUAXkDG;R2MvF;EgxXlp)c=G}sEBNq?r`Mu(57JB=Z
>X2Uf8-b9mbmw8fVZ*h=+DFT%;`YfwU}P8wJSf@ktkF@9Fy-^@kCd{bMK%C*9w97~U>Zr=xpqDH<AzGiI0oINHL!x5Gad$=&#YDVqo^WTrjyS|#cjiV
V&zp&R<)Jt-i`P7$pSn2C2dD{h$7i(?|u)aPw_+$OVKc0$k3TnEYGBpsyUP8w^CxC5Sb)4TxsM2u0i06z=3sfdQ=^iI5B)RHy0@zP%!3iCoLg$IK>b^
1{+nn`-IbwR*LA8yyKv{8Wob1e-5%kJY@f@M)RPiC6G?$gbQgkOVTN49a{fiBYa9d5Mp*9vmp2j{zD>EEA9F~CJ^omXIjdVrF^TJQoz+V$WYWVbG>5s
3*-0#DMZ>@&G&R?^m5&x79Y?9lTY5~4WCeR2{v}wG>AY)_Q96eQK=FDmzUXdFiC7a=MKLUVaL5vUb=ed1lYKxqn-Js>$__HZ3m2jUGo{LLJbyde{HWa
H}1FP;Y!O%&un^UUH(ASIcBue=Bqi|>fJSS#QZrKs4DU<_wzIe_22MfhMCe{A9SmYdLUAE?NI`{$SpTj;K>k9Q!6hKDgQkvW916U$T=Hwp4_P87>g(x
4brwj;h*)19fyw*FpQKakZ={o5LKh<O1<45JKKQC2QFQGs8KO_r=nhJ3Ap0R)HX6sFW@RlQax($^Q2CvotPvWG;tB6&PJ~GcW9*EE}`&q&H!&6;pn`a
BDv69Dpul0s8irBBZ2=={{Qr{IbNqcdk_CR4`RQ$?okbR^HT&f1oqWjM8#tl5a<hGOV_9-awAp*gE{MVFv^fu02mB{04^JEX3DNNJ+wCbSO(a?`^i}X
HPjY3W!7ll%suUaGxPy^y`S_IV&x}VvxL+E#}MpWwX+?@bu5b&CEYfujr7+^X7>AjD5sCF!4^_Bx0>c8UO!v8^-In#qfszW^#-%-9M9p5?*bsts?vY;
q159|YgEzmd8YxLR039UyTd!t$j19Lc|5e@ZdEYG?@7e5;5ITbbxqNAan0NQ)xue`tTVp~wO$VYD5wM>9paT{suOe42UNuX-8H~^hoAmn@AZZBf!EMq
wr(;0sPl170>xM@->J^R&gXNW?Q=kRE+{h)*i*Kl=feiTW*WX>I-BcV64b4tC4b4j0N#(_kn?Ktg0duH>|YQ81%KA4;g%vB%8qTm01q<HdW^#j6@<F*
_5|$fVm98z0P!xQ#dQ9%i)>TX|Kr0?UZLaraST&<v#jDi-)&tyi~H7CJ<jbf46my!GMab81ngGiTxd!kwEuGuZF-B{cy%r>taB+L?jerlN@@G^b-)^;
c;Hi!Zf(_p!a?dMh1kA>C3}OdjMTOvfJ4z0AlrbJ2S#n|O>6I;=qw+_=B4;t<IP_ZC+U<x;<mkl8yo4ptw<Q2B4-r;o|Wj)0<XsaqGi|bP|%;`BYQt}
VPc^ZsTs(f5x#($DB0MZ){)$iHs2+tukwfRp>SX0q$qO0L-C7(?;rd>ob6BdK`Y!$c~ceAx*9%v`PkZcC_;ixrVUWl;zt2Ic3XYpEHD-7Zv{=BmS9id
`|78TeA!C)l)yH*)SDc0Ga)wi^TGxagE&c-zo_+TmB57Uw`=FN*H(>tN=n*)GXXWtqK8x^rFek;hk5}B7e*&xh=1<(wb&mlf}QO&PK~^e6_Qk(Zz_u&
o-<pkwRS+^>2@6>mX+2AkZS3k6p=5B4BJ6}jB<Hxd7fQQ$}&Z>H6<gnUxqy}OC2aJg7L}P@k8E4!RlA}%S7|mJ#2zj8SdBO_{w)@)8)!o{K)w7v&swu
$l2%U2G9GNbhJrhPmD1bp781wFfMzA7mHNqf2l!U_l-!?#b;AZqk4qskHX2;2a<1jQ%$}|yX$gKtUFe`dS&9Bhx1SAB_&2S$0|c7o;$1~T86?0Bd+=4
j%P!jZj$_G72Lsxwl2BPQqOwdkW93`lP#SPRKyAtV?=y?b0al*^;O*$9{?(;1?IY~G=L&TH1zyVHTSy`UdB4juGjW-`>B(>+!tJbPDN*_JMt86ud{Fp
(>eo2QLeojG#yjwNxgpjrjL%EFVc8i9@69K0^Vetff8HO*#mSSpUJU^(6hKrc^~AK;i#dV2;@h~D1Sbi*&^1N4F#MkSk~gSx_0%G=L}xucWc4H-+1n&
b}ceCij7I~Sun)yY4_DTJj1{KpUmkisERglyI{gs`BkE-rv+=&nr5%Z2u;ezne00vl4XOyW4V$&DyE+0l-f2*bl>RKRqYLG(xr<`&Ay@0lVi5SaHu}S
%Q>k<L1yLrMWC)p34zi2(wEl|(-D6G5))5Od1bt?wry=DnVcmdz~qr(kGTbJ0%&`HzHM2n%T*gJTl?h4wCF6e%iapUM*Hu$;3j`y%pd#DP!w_cMe5C}
T$_WG(YwRV$rXEOk?&>?6s}YrIvPQa@kVlzDxAZUvx%$+t#Iol34PdxCk`SYWaa%2J7ut~h`7g|RLMNgj&0Eh>te0A9W+6U`o522^Tid{3cBUvG9BNX
ThfpK#wutD8Vr+9L`$$Ma1r&^E=FY__aDr(k>iAv)UmC#&}#=kkMxP<M1*4bRo$7o{lO{;g76N3`TMH!-%ray@oiqALv?A>renYNE|tS}nh<OP9)3yS
ni`#@LOjbMt+A$jorVqgPnkf328|#|9_8toj|DvUlO{`IG{I_0!;9b+$hL5>wsXbz7E2u;@3BM~V3@*y<pJys7oYLZDuUALQztGSFy`v3B<NNz4MNTp
z=7jUq`6*4b17lNdNf9Th-*&5$1U@kh`7s8LoY@bJ;##PMzaOZsoWZx{n!3d+ukIn?L-RuP{!1Y3=yh(%C{=UdIm=Rv(X(Ph?8EH)AE`%fQEXX;EhtQ
33};yw5jzU#t2Zj>(an~e;^w*dHLD;dkVxZoJldidpUM=a4N6ZW)W;^E;}&0*v!JC{5uRpaHmB8I?U$mm|+nE)G20}>e`A$Di7L}+UgKe<mKJc&Jxm!
Z~iqAgPfA=@7-P1$E`-df@jZpYj|~+`%Gwm!K<_A_O@JQx9w;Ao75SfA{xq18NZ|EA;{DkJwvD~2qjACO4Q1^C@k}}TV7C_ZZ}Rq9f%{Cz88^|8mh+%
U=F7nMG6NR$P!u)_+q{omP!Wsbt^PX^`0%I6~^`1eKAWp5pprsg85`}a~?kck*+YUt>;y$zZQ4OzfH`s<X$$lq)Nt+Z1nD}F;RG7z1yN$r>fx^R6P#}
0+2ASY(<NzZZ=+sSTjTUyR~sh*=jlUYGG!;Wh&YaNB{B~{M$ZUnoLZAkpMSMKz)0YL^e9v8B{KC?9aD%#@4k_Uc%nr4haV4GfqdOv5)L*o9|0#OCwZD
**q_q&{+MXRV#C<e+ryNqQHd=W<tpWpEGnNu~(3^+;I|;OHD!|>Q9V8yEHmZha@pTRf)c+N^w6RPC#coT>w$Qg06o%Q&|L%FpZ(3<3hWU3OK4|?NjIu
WaY%t@7%ww%}%S$P3XvfiVZfZT#ftcDSTOM+njT&@{xFR!dU{g*OOwKq-tP-N9~m9f9yOW?{+8PoMP|g39$?kHJymA>8L!e1BpyasY<{$8izUC_9B2h
%5MN??$7D{|3|i}tA`cf%@ho?{H5;KKDErKHz=;XJzK;@LpO%4QWzKQ1*`VxvaMnxKbI%t^Ntdw!nMhUuxa8*y!@?B56*ho=bzmkgo@B4C@L+{*$3d&
Z5t$fEnX8i8BDedXW-O9CBb`hRCt3DG^2eGYO)PJ(Zk1%CeGM0TnLr}(Cr)R{n5YReV7OT*lAu|q!QDxUrCkje*1o%RV!{qvMkEbzKb)V-<g21HdA3e
PAFbfI>mbkWYdHyf|GQaig}$AZ;or8zbK}$=j;=>+;UXvzd%`7TFWkTC>wPp>nd(Eut1<%U|iO82J(iX4~1xl?E~2<E*2?R(&9ij;hMccnm(%u?AaIk
{uWVSdvtJ?AwHi;y+we*8ocpe_1Y-e*G&i4kh}b9g*oYZ;nb^)X$hF76#uVdQX*oQ6d4tmdF|iS;-2o_sT-4sFO=dmw1m3%=WOrA!Ym4Gd(17397cQw
5`xQtiV*xp5dGlSAu*e(d4cZ?v>5`Vs{kC~R?=2i?-VQbB92#Sorzn!ehr6g&zL|RqXGEBoq>gXRuO0ltxg&fs^}bOb#mjHWKK(}ZLaH6(GTf!)B+?y
QJxBtexWUHxHJ?853775$}OJSOCO|7WqSK8D2r0HgdmKTc4?C`1B|^ooi*vF`o8O2^Ks3bB|`Uk!|(uxI6kY%5E2)|@5F9+ble_ik#FDKo&~V^zB#D!
WiP?~!S_INu+n6v99L44tUmg)+rmU*1M(zq#OE2B7g~yz%oWg{U%29AO1<6Tb{??G4T&;nKH>c8v3RNUPk&a_S|N(}IEQU1Vh6m5+-vr@riBV$KT4oG
_*NC~x5c4HF`51^whR%Eyn!a2%>8XBWXknSk=ZN-GZt~=Vgd-YFP>yalSyo)DpA^EzX`h|3V@!;2OGTzp|<-+h>q@*6+C<y1{Nc(KBU9V>|oLV&U5Z*
7-GtC%O@Am!?rQcp@=}$eIDK*jSn<{q7O7}(bXlH3&!2@DD|FSO>FcS?taE;H8US~<b=mlJ((T1@|&$Yt)q5I$)2*9!ccZ*1jHU*#^p_P2Uak-CBKRu
dyudUSGujC#5nWyyMa^aTbeL|O$7DyOO<Yg2vJ?QiLW~{U_Zk=!3W;=Omh^pO!@#A`wd+Sr(A5XcvsDJX*7;)6>sso_qPHw=p$w$>sk1H{kD*So=!kW
;YT}eFwbbF--r5LSBb+a4V^53NwhHdXz4hTycO~GYOr|VCFW63+T1(z%CW1Gwc*~z0s!8Lg&%V?zM&7RXw0afD;+1o&mzOT{$5{FADYyS5;z)D?mw&G
Y)w9>yYZ~U@7f(GO82r&LJYlpY=6uAb$yLPmj`9K@kPhaeY66Kh~8_)*T6IZ4{b!agezqKVUildcSHIA;FfP_1A!kSLL-b@;!dc_=h20WDb5<8;{p&9
+u6C^()h8`wfe1Ma)pd5TIG&n$Y=YXEH#q0D96LleJV1&FuxFd<4l5GC@jpJVBSCgXra-QEdNnIV+kI=NI^95dWTHbfJT;VVOa=5!7QLxQ#v<25`G26
=8IF^)6^W6)dBhK8Yqh07Q`mJ+~pGub;XjF{0v3U0%M@Ei-NerYD?d*D@dA2)5t!s=}Iz02ee-D>ZWi`A9)IqkAB}do4vH>1{%q&>HaGN>4nXz%)zM*
iBJcQ_hropsXs6oxRVt0D`syE7qiR~pzl(UpV2=LN2#jmQboB`2{yIN{ZV=W%+G1^Qm#uIJ*9VglCH{Drom67yfO*trJWc7&s$SwS?_Y@2V3*msA-v5
_;yTjoR1&EN)n@~fGJ*%o<?5_tXwX`yiG=lq$T+h@Jyr^bI)IV<)FJt2kv%2m~ZUsxLn^^xSg10T@VMguG#t^Q8T`_`o+O~0q20uk1nveC=b#aGrA=J
-)F7!X4OVYE&f@7C~$VWel-kfQnhzNXbYi|9<U&#tkcq9;1nCrVm6t%XWqM@`6s_4gASwp?P}0I*jpwsyURK<xd76}_eJA2I$G_CVPQ#{5`(-L62KsU
7fh%89u&`kJbIWsKC)ESwcd(%ji(4}+K=Y8@itmbfQ95Dp!gh0Dg}iRv(#5~;i;+nJk$>kekErD=__!_f^Kn1{UmcCK&Twl@?onA=fNXGvuLQiMdGd1
^{y160y9o{{SO2U^VoMapG1jU@CV9Vas+*#yB+J0bGgnK;KgHjcg5zpIWk?{|7vb|U1js`{hBk4w-0i9kes&Yl6kXQ_VcjoN7k9P+nCdbigyPpNKSBZ
<g%7;eBlF0#SS%gthNdaxi!ZYX`SU>X#3ntpN_)tks$A8&6(PwNXU4R^AK0(v3W2S0{OQ;Jd2`2T?6RLEuD2l;~mH=D9BPbGpU))(9fRaX;#WZ2G;25
ck^d)SI=I<lsnq<W1*36&{&7qHr;{m>}DU4P%eUP09o3Z=^Vic!QftAcT{x+tPO1g>l%R^2zBwCWumi)-JSDmANc}9pQ9M7NDXR|nn8O8*5A>J$ptHZ
q_U!59I^mdMH9&RwO*vgH8AN19=cd;3^cS(=f^~P)%`;XjsQI2ROVw1)NVGevfuO8s=lv`&4f^k7(`^QTm)3r>%Gqo?{VQyIiJp1X==#e57w9dfi(-f
TGwWYg-UVvx`MG~tfJ(CF9?wHL8zRy!FZp3zE&WGnFeB?Uum#@5?^8Uhj7jY3M@1ZH<N<OR3n<A27a*JY`c#`B*L|=zG6Qz>JYlG=vnvO<cdGJXVc?`
e4e;cslaY#P7dipRnN-8`uRUOQUkoYwDCTOQQL8Y(#2=0@YCu^1&AX0N&|gTx_rW#M|}KFe>?a;I8?MkuT0Hmqqvw5K4$_bzG00|JkIq>f>Uas_xtD{
^O3v^`tcHwn^Jdnu6LT|cfyl^pJ?{(FwXA_zNOs|4(=m4zr6qw?(La$hIBde2|h<ro6FshImSox?v9f9P$_5pG@B@;sV@yQt}OkaMQ)|TyK7_%aAn~t
J7EklT0gO-z`7l08tNvRz1gjZ%jb;a76FNm7TCb_hHmp2b0DNj80OgZ>3MS@_|SfeUA4V{)zn;4bnoyx@vG!x71BW+k+q2QKB3|_1IV{#%H9M8ZIgQK
;b=~GM#bNz(;x1V@i}H)N;zR(mPy?v<1Jevy+^RI{d~dKO^PCsps4~+8uLxOs>RWgb<Rk1x)UQPS1VYm&tDUZUGU>h)6Fg$6Ub8EK|Vg?Pf`l)-Uy(n
E(E~UDIfC0tT`Qn&JBRv?JcNbU82go*b6B-SM<67z{S!pWLr2Jera0kOoHgA1Xter5ksFA-*CXu?*QdSY_XB(ocC==zG!5e&8wrEK6(#R%TOWDK#-Qd
>9;FLpZx<GmN#^5hlki!Qk=JZt)Ap^_d#NHSAHcP4ly;!hd$DKlZuh!@X{F2JxJ%U=*YL;Ta(Kk<5KaB<9k)$4V!*NcNlWr2f+GU`+Ttjo5#>`+ZNV~
vd24G_OqtLz`gJUTNtuh3z->t=B-q~s5i|!lnhus3tymhCH2DZS~qQ{Rw~R85qhn$DCKFvx*$0*1{QdQW)i-{<}avTAj{UZc-}VqW3BC)ijdrO)ph!H
m)M?aN5Bov%9>y=3Y@wp2Z=Mh7co^|`_TMXFFD6#1vz`zmiFZTM^T3bv7-umLK)}bigoU}Q{T1<Me_u;NHVi|F-E1q>>?L&L4!AlPY7_c?n6W8g;%{?
6{8sAwc2HqA|)Pt$?8;MNndGCYo{2olMm8@%F%Hg?aRmszsp~Vpt}r!!`c!4TR@a0M5rR(JcApmslN<Oy?75SU=b%<oK-+K7Ex8Lv*Efgv_te4>8=_T
wwb5=zAiSC8?~a7rU$kg-^)gowggu|)cv?@uh#vC79oKbHwG_t4qpy|#NZ&|bkrbj&6+Q!3_i5BBNslq85*w4sf+h_`0TA&crlJ$ONV@CNnyyuu+}2_
?bnxLN<ZTx1pQEaP$DmaxaurA+zE-7lcf87-tLpU4%wzZ(gQd=24b~htHO<Dsu^~56Ed%YKDl=ZBK~e-!K1CP!yrhq(D9A!9I)qYLl9Kn6Ti#Z`2fkP
H@(y-acaBo{Kj^uN>-%U(t9kUx(*H>MU>8g3%NH9$qZ0Uz_}kfezJRv>TnVgiCVMhe%2u;XBEIG-VgUrzPMNMh%w#UJgZoOyuq)bWW?P)V4s%iiNbA%
hLDdwjNIRw$yPU#vf7U-)`o3-qLK6ep26zbjdsnS=bYLJf8B|#&cDYiGnOFVPKG$PQ7_{DhQO;`bK1a9%j_p3*a_E5S&+yJ@mqN`pP%@9Ut3_2GIC^i
ZtD?ni;IiD$Zc|ZMVJ(O@HrA01e9y~hAVB@GA0|$h-S8%893XH>8Vb)Eu(GPZRugILF0FxU%b_#^FvH59TcUgj&|MCWKzGKo8tvXjdk<-3`Sw8^8<<W
cdF<|_wM9_c*5T-SSeCXlCGXkMdSJcEnVU(Bi>!*J-1$uo$X20M^`GsA!0i^@vsWRgAZ~QBO|RkYm2;WLo+0fnBe<@1ifkXWuHx)S5`^OzOT?VdQEi%
D}4}76oL5%3Y1OBQNk)#1_tgzLql{@iH>Aj^FfuNut)ou>#@w}HgPa?lICKREq%=Aq@W$X3^4#5zE|14yG6{E(K7b-1!^{#7?l#XN_tW3B`GV+;QZTC
CC}ps$qy7zo;!--tU*5*magqZWu;)-&L!yZw|3g*lS!eF?b&zgM=W0%>+ks{Ctm~CAyjo{7iu}jUrlp4zrmN&Ge;zgB@HSauE`oAkeMMtGYE<0xahHp
ei5s$y1|+teI=u?N&{EwL_+TOciWA_i@uF_x>0?fqp0_2lLFCmSJPT9^HUbi|N7s;NWPS1l-4ZZU#c7*U~>2${WYCw0sD4&dHml_LD~X#3vXO+8*!wm
^*C<$#qp<q2bipT+-4r)Xo1-Q!v`OI!{kKK%b570TA@>O++N^!@>6K-BmkpXzP9$?<&!?SuE&Mp)yG7B^oDM+&JJ7Rr-p#ePt9v$2lKIK%Of)X6PK{u
;<2t51Pt^XaG;mlt%@Dl;oNemSZ>?Twe3Vo4os?yl*5br>qP!>W?Qeh595bb#1!$xLj_6=2vI;vzXYihQYhbNS<f_~D`H3w#`aruoA+U1yBA-qcGWzQ
)H^!_>Zm_KNVk<9*wAIO{h6@o95y7?cQoTbbSxk69#<j+NY@uGA-AgVQ6*_##dy;Nl}T)d&qrWtPj9_2;k1_ggh{`t8rP4u5+QLr9%j7R9G<q7{A)rK
{(Tbs!FQ8s>M*yq1$x1usxv6OTi_8;t#DJB0`Ap0;jK0n)GkljM|fiYi(KShmJdi93_PyT(X$ooU@hBt0Z5$&U*fNCTbD{FIC-b5HQCl>KBc85x-p7H
(~TyBx-!QQu`NbP6K@cWsuI))>hO^d_s$m_IWIfzd}_nhd8^HECL!Mq8V~>@%W@jKhM;qbF}64L%W`-$&}-8P+CzgG0EK_~EvVFUA;Pk>&Gg)G4K3mC
3zA)*+^q;p_CCBUmB4jAkqLbt|2K1mkE}!a4Z8GoEOB(PkQ7bl`Yvpc2g3N{9M`F79jL!V@*bfyE2S6X?N><fR5#A2{Au}7n7!`X+u^3WL$a3d+UObd
^Vh!}+V_83&#K&C9ex-Xra~XRUG1ut8<|vLz*IPHKt$|j+SAw@>Ax{XCo|hlbFqmM3t$OxvoeQ@ulQ~)=y+T_Nr*Jqnt}0b%-UfC$XG5Po0lJj^<rMy
NP*wwZ6?KP@OQ8IbLeR37GEg@{<ndTvl(C3nctnctLPA}0$AQbZ|3L?tZj@j$2Nmvt6^ouyoK==N#!n}AJq&>#?7fu({g9XrN7Y#Ldq_51*KAIfBw2L
1AH&m4@ed4!og37Y7wXy_PS-DqNR5YTShwRtIqIn;}1Q=SI>?A3dT(<+|M^m<9<K1KxNWXyrtJ=qpmw8vIIQX5zE`0M%Lz){@J~LvBJHumB)6ia^;Wt
vaV~M;pZL<48(&Rq_(dEH;_bh1ar{Jfyyzxq9Yg>>labmhk@^=Xh5!;?#zzEDUJ9^i|m2(Xs;;{=YOI;W7pf(hsM4Yw~3f}<Bs1z&kR!ir&cwab1)ZE
W*G!3d}2k`_hqDJQ~tj~yGO6Ya{;j%L+}ZYQsV!)3#LIEv)bmcgA}w0IhFhSooLy>kzh4{c!6+Q%_s3$>_mL-Eb73rW%;~4b&sLHD9nAZ(q~w%JQV9~
Dn>Axqa_%{CD^-GW(ouCJQ7f)<UN^X{%O&8{%*u;*Q~bGqXGa4^^@$Q=-@Bm;t;p+Gwxro(W}MTNJXdXNDM~ZKP}8&%C#uVvBl1f-^0m&+`&HRAV{MN
=_;Z9y?-DUK^WkPOj7{}4txjATDeocn4u+TD3oBg*ClUsP2^=MY~6)8hI%yZz;bsSRt1N1HxRYF2E?d$0gXgVc@J{IT{sflxIaN=RmPxOe+{)!Nkv3C
HbWhbxuy#IadbuJ?kZxRm`-!fh+=#7CDGiQU`~7TJlk8vqpui7W~Zi|wBE0a^sickp!yF$u`QVK+QZ(D6rt$~@akbWW!y%*g7tM=`7)TFwJSTCHu-(7
*-SZNaeIP<9VFh_RIcG0y^E%O84?&~!kI%)8r>njPXuLeS7xjJS9paU#tI8PIP}h1Ubtn5&l<Qy-=@Gw?YG<!I%{FXw1DtA8av=jdf}`NRS!-}xX{Vz
7+Hd9eQZ7Jk%d?LJ3TVvF4h~O8-VRnOfAGR<ZXZ<EmRS${lc3FrHYy$z-mhT`|1JLW>u07iO%RUs33LvdddXb*cwUESd_3)gLLzv@{X!~?nlCrfFd31
v+U<K7I0?zQY8pI!Z{?~r44uadI-V**i{8;^cr+K5ibKCy}7w=W!0#o<p~!s&?nPnk4uVOrYYAnZP7=Enyc*m6vFu6sb9Xl1RWcnSfKW9ygBwhWmj|~
vcz`oCPCizmS&umT}ej)_KbqBzcaSAAl(8SF>^n#=>S}D%qX~S=e}&4x{AZxsBx>5kOF8=;U-@SsO7AuO8yCqXIFnv?o@qc?Iz2*X<Sft3PwZo{g6l}
yIKkr&jS;2Vkp66Op~YQ@)ZuJBXb0Hpow)S7I6Q<E<UYhdl$~R12~|e<Y8@cs$mF7OM*P@fB(CudhkOEzknOp(}Wco!PS)+tQcDEr=fT+byWTq_}O?Z
#&GG_RP%Lg<+_M}ytQh*Z1DMch_Hju0T-bTD+5aASg>Gcfhw8$GF1OgJljD6$Vl$$lqtT%Knfuu&QyI9Nqt?5uBWs(z_lA1t*k|gsDAmTX??v;Y>`d#
K5WRdMS9#pUmsR8<R(+E2<Rt%5$9Na;Qq&97M_*#-ka#+xaY&4wk|WU#{5vhLFmoiQy6hKq1hiY_uM<^<S}sKTvRTnwuj>6A0Vqrtw<RI$Iw)UNOV8y
%SVR^E5A2sqE5t~M0O}5a*o4MpE3au;IAQ8WLo)$^;^ABrHA=Si9E~Y1BNKF+NF$<r*9b`A1>hgbR>8ziL9qGqOw6ZBeUf=3-3{%K8jtU!$uim5r&oX
3VXzOX#ioHb8ln9V+j3}Uf{<0Wwa1xWQoj7RKz{|0mIW|OGxbeEUQsUS6Q`~N94gF9ec5Pu+~J1DV0*AaZXwCcr=I0VSi>SXWttpsEP0ga&FJ0p&*-A
?s%2QHnWaCJP1H)OCx!uPvZ@<7@IM7>R-7;6t%G-O--@P6$O6NmvooaEaDLvD`w+ij|1C6=)QG{$s#!U^kB1HR~ktreQu8M8^&~wvm6e1>WG=$XKt4~
+87AyAuDZ8t<rPB!<FPZUNM5Vv@Q$Y1O1ya#5RKmN&A?16wgpVT(wU^r|k^#(?Dr}^?&NnJZ>;ce?_U`hCLVx{%GDFEGZYqB>C&d1GhvVyg9_0e?nNG
yIw8t;5k*w*6=!Jh4O%@tSD^E74Gc|r^+P8QT$HuupaRg7Jg|y!-7thd1s~3wQ4VPbm?${@8K(01q<oI<?AhiaZu(mqO|ks0@jLG&Tzji8i%59KG4_4
F#8I2?Z^-1YRwXPqmvfw;RP#$n@fgKPFPLA)N;WZ!aUm?%~0s!<*+Mxk%bj!Y=SgvWdiU^gN%N=Xy-mL(?o{cu9ouIbai-sR3{Jj6v{PM^M<y9^!JT;
x$BCu`m^VTZ_L6o{=PHvX>E(cHDWmucMscFta9rW$8z-SC`eIqtP<ZQ4&z_eIVc?Fqk0yZ<k5<XllM`GHKuza6e^@aH-LM;<PfSCC_;2r<eGO{vFE9_
tKK=AJY)5PwhRcbA~Hdi9Q-^?zY-Ta)vOV3?*Q1;kKf8p{ix>am#+xr4>zWSsOH0~th!NgcuHVQp4Hmqi9ZkNL{-pREZ)Sz(HU+%Eju;Rh#aMEcU7uE
52%BU@k_=*vWPnxHGj?7NMT~`Ae7+9%doodIm*{@8{ytH^}>>otCA_fVlFMw=ixpaq;!Pq5z`X7nW;u--BSqLXdab9v#cJH_%~7A9A1YP%gp6Os2=C7
2CiQqNunJd_f_uBx<smUq0lz={<ZQ#P1T8L1iN)-_!YR~kJyH;>eOSUb7u8*A&J6ZxR$P>`};*X!5~TU!%0rb5VLORco9B8N41B3<lE`>;_WZ6u-?k$
@~cm+(tV4;cFJoB6{Rj%j-gRH#xzN(qd{ST48(vA`xxWq_PN15D1jt+wRm2)HR*RQX9WYtzrq7)K`v_u1AS~_f;}7FM+98JB{oS%av}w;AD?_5;n)_A
^phu>BZvNb$vknw2Kp`n+Axa10c}h0BG8E>=E6IaCR8=)H-3_+8snA+!5ViM;=0wFz=Gj1v^%l?)()OS?ZQPQ^X`g2Q_?{DEvI89E1<(QJ0uS2oe#&O
1!pCa|HdEYPPCSA*=~4B0`BXQ4(EwedwW-57uuws@dAsYaclK`W77Pt%Vvm5Xp#7z0COsdW07a+U=cp;B~P;^`QrpF$>GnzyeV|8J#~ty)wnM4G!;%X
%-zD7H7glP<l`&UTsk--kY!^tQGUgnx0{C2g!UK7bhYfGWT16cq@8JT4HG|SAwwF-9LiWi2}-nVpduu@E#D#wWXG}PU!~f@MnyK#@56k*Me@|KE-VO(
Vk(QT*g%D3z~kpHoI#tiWWqKJWwyJm$ZxVkm#Zgv2du&S)hR@E^eK$kn32mj9;#M$f832crnv%^E4EjV1<moW$#?n<OFtgGwi`_d_6DA@#;vmWn@ESY
;y!;hcAK#@<mEi;b|lqjH(!pYs$PcHEm)j(ryB^NLCELPvgv<zknQ`{g6PY{sh^R09!30&jPEIBjjL>?YcS2q3;M)#4`E-#tJ+%=c01uWv5vRAEK5Q}
SX6$nS^A_d*|q}+ph#TeLPfuEeV>;S$a`g#@rT6DZ%z1qy6Y*V47B!(6aUvYgY9%e<>=Cl2~AGHGwhyNX)jp^{9&%$yndb|e#=-YJ|+P|VxgsKz*Ei{
5C)C``OkA5>)H~U$!<;O7X(0>X7tGNhv@}Tc#8a&lss){><{km--?ZddIT=gu(X`rOi&M*g!`$i06(Y8O((VuV27$Y4s<-+!0kf1j&N8oAgsZ^x$c8R
)W)5>P3eDc#isq%W>(lVI9CZHK&RE&{-24`o4%b$v;@@V-Aoag0;AQ<@9sxSR#wspu9g1K@%hn9dxmWX-F>J{u%a?sg@NXfbE_%<HkD-b1bSW1UF!En
lRijydI**-0_QK5qBBuTI_JQlFx+gtgk})v7W)4^=jkDD@E@pv5sEJ{)5f!U`h)f&@E=1LwLWo$!XHtSk@*sL8FCtcDq>(5=*CR!{=I*)1jLc&iofl&
yiuQ%uPH(8qbiKQ)C_<yY$mIXQqOSE0bw&f(W(Oo_D}hatR2)xRs{=lwM(aU;cSvFF&Qb+N)EfI3Z~ifdi|p;3>MOGoCVjaD8Bw_EPOn}Sct)z>gk=u
3mGTLjh=roz*NOOHJkx=l~=u}qW$Ek5;-Flf*s9>fA;yG?LqP;O3qviYOMZb^uE&uK(VAwr-9w5Id=ot^Au-hBSL7w|HA&3^4#Nzu`t*(@q?WDk1Q{~
woXgXj|?+t<JL%)$lAy*&=4oUf1zpb)(+*j;<+W_9_)07Ml6e3jbYw-m>6fzJ(*skuAeW!sP{RTE6V-%!YHx!)-AcD^!4C=ZfrXALwPnD!?u6J*?)92
^LxYoRMsoNNM?Nl3~h-dr%Md4&qSd-c`{RYDA-^2Kb(?RYNu`<RM%JHt=9x2CHAsOk0+)77tVoK@+uhy)X_N0hoOr%*O&aqxr{xf&RL9=3&aO!1M>9m
W7Ph7yL>@ro1JLFM_6sNXo!wq2;(;=By92JTx`3b7uggQ(nxg825ExVIV&;pFMv`@{=wlF>pMp=Yoe&bE8v4D4JOAzo<m4|1g$tCMYESBjslM1^@E%J
JS6*?m@^vo5G<WS@7rAO(H7B7jXpf$3z&^{FW}mynar`~|M+lfq9tACJU;pSot~=|D;I`;({UZ;bLcc%skJ0h0l<QI&!q!Kl%-8Lyd?mEfbS-;*CL7P
NfVL^A14mxHa*Cf;pFk!jBB;Dt%L&o#x*SRJ^Hx9as+X6B%LVWlDLEE?jZZICe9b4%t`TXk8lYtvn<K4aOGN}c^CSw-=8J2hN}AgXQUtCpF0=dOmfiH
XKeZ3nB~ikys$8CA>i@BgkXD7Ue5}+@g(Un8nfINu`+r0bXb6lLj8OVYTFDb_7pS|qZCw!SfQmdlicben+9LSq6)RdqqJj`lMRL7z#Ru~eHtZ87LUBW
Bf%@z>&Mhq85DAHB<_7?3V|1Bfl^*yt0Ap*B=lcV$EQx_V=DLfKQvcpXZ3R4kiIu>K(pka=P(lOROap(nP*OA1->Qrhhv9ozWht<VoFFAlUy*-fr>UU
F~3M9rp;u|QnAuO0Agdd-gc*w;;-)@OrDEwx&t1C4!}Q*E5oThN#q@V8AH|O!kwPwB{YepJMgASFAY$Mcx;P{vOJ7S4w*^Aagx1c`Tl^1Len$8X$>VC
#eSF?&GQx3XV<h(anhKZzRziF3ES*5>3>uP1bymB)Rvg}jlZs-$SK>?zw|X9R$G-JDhd_`0hNZ-d5R1KLb+XK!#3$GN=9Q{Cckswd>S!d@vYGj)}sQb
^aV~t#Ex%))QEvo1k_OMy$I;G8_Qbf&jESI_SDdsnw>s9K4jz?t#MqcRpOGS(+%ZU>cfP|!_$^3nfBX~;_v)zSJ;EzA*3VZU=i3)HWTB2&8W2EyMLs-
+fGlBG*llz7i2>D>UAGjy<~o<0G~NWMIj0#mNfNdU0L*TMjvQ$emqcH+&Y$ny2MaL{82p0fY@;K(fDZl&J9;*1pYw^%?|HxW}C(E<eJkgpwT9(!R?dP
r$mK<dt)Tf^R^{Sj4Mh$MZHwUxE^kAO+BfcXS+6&aO(1z@Hn38@`gkn>aY;E4%Gdom|<-kM-_2)Bln=MBk*$Qz>yljzDdYZ81~*-WNj=Ah%^Uz*dnss
#mfzx48hg(jxVS`q%^zA{sd5UwOfp(HD31NZ}EuKUpwnz6m?!j)p%`@0jB8v)Y?12(}=K^)BwY<Or9X|ZQ<5CM^?q|R|_IF^V;EMh7~H|++hVwJ9`#~
<xRAj?NNt4BNLGj89luklP;(DEGNnI8B?{Dw#$Ut(vN6D>eCfC`$&0=z*~oajwgtec}E_UP8=^Ow$O%Q%h!pNRohQI(!ywkZuGjTe`(7mWibFo0Q7r4
o;ICO>5Eu*UjW9!_(i*WDatp<qv^SDhD@}rN){Cfc!~6y5V=^(4DCV*O~XGR8lc*W7iC}%t`sVYBe1awyLh%A3Pc$%>)Fcw0qyZpkxq0?{NTm(W>zdI
!4t|BEzS)@9%HRbFteK2!N--<_4*-sFrxIJ{Yl)DDl6=p!@bN3fjm-ssoD9`L}(v^ta<wzjY9do_NJ`f`1VP0>3KR(=`Xz>%7}t8GRjZ%dz%Jfh0R`?
8xV3hUDTGszBFRcrKfvgfx&7767l*LLC7M{%TGWc4eura@BNQhb;S9@`laUjQ8ybM>DOdGDa;LfwuQ7;B>jg#bwy2LKI@-VO+DEn0FWMvixa{X<q2@L
W#>38k$KHMq%l6L>LfcB8l)!~RlwWzl&#B>xwNWL_-B45SqzI)CqDS2m<6GhS*P{e#J2YPFQEa!CpOfWS7jaqmF4K-KrBMr$Vd9Uov_bT+Uu=-9Ri<a
d78$X@-E}DIplx=Y+YR0OM(*e5+9d@ulQQ6QG<%^J&~ld7&kV^;m8bIR!K@vi8K*XZ=LV$A7lK%wRk`U30Y-2m=}!cqmUN~+n~JF+;j(SIHdDnDOvY#
1uo<Qi$!?s-G0Gd9^SBjmhZxBbHwn}s5<4Zm4LLBeF(s(^=AW&<EtC~)72}Tq=OgyX6d32Gz1~0dDMX4pKBD;e6&*T<*htaA~r<Ua2?Z;M`p1EyY^QM
(&QkTx9wwv_j~)5={;ake$GCa<{+b9f29nH5V@3u7$*@QKm+XQ8@3UJW1Zh%T8EyKj5JXD7bIYO2`vh5R4N9ro#;#Qe{3EtYSF~~QLME81T_x;&J)WV
)Z<U<Yh!aPn;2{dmd~+g(@O`XAgv?4dhK;yb2^gR8k1y#f#xQdrq4j)r1*b2KHY$QxrDlX0MZfCFnz3cU@Ua>9e%`7aW46t^kNKJ_(-j6RkW8^9rYAd
r6Me@fkaB0hANmZ2Jn$-J<b0owM&i;wYEnC*9W~*q>2J<Xwap7AlKnKx}6ZRT=Vk7@WEzcB8Iw$I^q@SW{Uw@q05W;zoU}R2WMl{B%v<l$@FK~1P(aO
rAEp&Oz|F89!5?6*^1@icXu=;7G1AQUV86%4Fd#i@_^SN;3N}@0FON7;=g`6ML@mzq<-MMfj)I`tjBEly-dr(Ki(Ws+k;6_wMphc-s@fHIgkcG!U)&x
V{j;`RQ8kWFjmt`1z|OtKyu5yFlDR0I=1@L<>aRd{ZxYJ95&=N5p2mlNmT{JxZv+B@e5mM%FEbT7-g4ra{)b2r#7R4Tr(-DEOjSjsE&$rBigG2+>OI4
L@$1Ee}OqlL{uMOiv1sAo07F!+#0u}Q2ML@i@c1+6AC#NdtPhRSi8ASSKN@xR5&^$#3MK#r$JrFEPf+DUwPb*H!-`B0Y0E&SDPm*%uA_&^qD}1cw(x_
HMA6|mR+$yAy<)&CYM<wF2>l@c6l$w@gvtgum`PLxPXZ|Q?kvTrnb+3i|fH{Xz<R!DyJyx*nOVh>fC^^7-^L-NZo9oFR~Gy=MqfjWc~!;;-Q391Ah&w
umFozWayDt<m6Y=o8X9$*-i?K%ZR<^VTAy$n2;)>BMgi>GR{p<Z*t8H@ff1Q#8f*X5zfIjsiutZ(ixS~gfg59?g_~NOVY+(NNa2UORvN!s(D4(y)5fG
N>v&`l>^(W;KNAN2jR?#JfgRBAfP*oJFmy+lYB3MFwNe(Ki?f`z0s!S7ybv@xG32$MFJ7+=(C9mj=d0H(P+s2Q5$O|0;z9_JYy6X{8fs@moiI961jET
)7tYzLvO78U0#C@lP=)*1hv|^di}c;@tZr2EFQjMLC>3y9wSx$sz(1o93kyfEbm{2Uns_`IgbT(MVXVWwAya`mLHrWfna8)bV!?E5U9Q-Qxo>1A;3KY
DnaTGl>_*w*T<b7elkQ*YXuZUg`<Sjum<o@{<}6U=}R(3-SGq{+1?QhuQ;_sDA|W(Q9+nqGGM7^=(iu7sUR3@IY6S6V1&VhrmAx4c$Nb^<B7q(<UOt>
j8b#x)x1RNv;Hq-%i7AdNR3JFzA`@-VDlE(iwfV^rnt)W560_6&I!Mtm$zqX^X-J6rBiX2S@zHd3#9rt-2Y42N&s_%6<)8n9P~5OFaosRis*b7a&X;D
e+v_C+`8%@L^?vH4Lx)9+MkWPgo`AXPQ6ddt%dW~jKwA@6ij4MCAwu_@HeJupSzNG(WNGViD32bNb|$r2+Sf>q^%9l8NuO6*QgGZ68BAgg5r`e#wOMd
3-x8*kT&W=e?Gy_4wTPuG`bMGFc$fH@#>gbIpgkj{n22UEi!#JFLDvddto9i>L^3LX?uBbrYbyYiC_dpm{VLrfV00+6@=m-Q~yZ$s9S8&pt2T2Dk$9n
<AS>vWzsT;{xI_GBnToU^?vQ)fZqv<j%NYk>wS#}_;&>vG#Yb{j9;`T_dmjY%(v=!Wli12QiAO%Y1WpK$i+HcJP95h(^G<H5FU!{@G_0uTm&a@?M_0c
9Y~fc!B+Fk<*_|D*gJzwXbBWm1?nSb5nZy7dCf7GBCg4^@$yGLJRlRrT&j)fXATQwQwX|*D?Z{2?=#deDV)4|6(#_;#1x7snjTcB7z|B)VPRtj8SfD}
Es^N*Tg!V@s-N>>gJ@|kp@?Z6ZQ^w%3(4UxDIc!X$hu4k-Di-XYy!~aRE-bzI6T%!Lm?5}blynk^(v8D%{AACf0Z5SSgyGQ9d^KgoV=e%Kp-1{5(r!6
_stfrKp`~_O7#zJ*ouhi?dXFvL-+|;gTlJ(VBq3r!0L)0gsHc+&nX>agozRjroDF!lj-5iBy4jGuqGGn0I<ZBq!yLacJ@Geh|pP(d<9m=U4I?hUkE_s
ztI!eRoPLIM(dA&x$zA4g5HB&Zjp&;&pvi1vryi<xN3M(a-7lmZ1n+W?;_tf$b6c)Hs4|>7Fg{k1jM+f-<?G^;B~0uX3*i$C<76Wpo`|+BLHkOKqfOF
$;*|ThS)?oUS=<4)8AqpA;*=+2Sw>gp1qx4=%v}rBSy`=!FWn8pk9?y5oFM}0rUy~a+KHS$HhnP)C<)21e(JDVV)E9V@>06C&=0bD$0*T*2agJ__K<N
)y@PeuU7XI()UD${>wC+%UuG5RUbRgcB(SFGdGNcx5uZ18Uz2uFyRJ$Y7uXxyY;BL5Zg$mWiD-_*K^!92ac`ja_6`~ZLq9io_FTRZN2$Di*GiQQ}kcn
)B)$1@vz2jpp)DNx&VjHTu)MZ4U|}o)}2L>8Qd)3oKU~}t2v|737H^M?rC7w$IPISeUHG12_&#D$-(me*~Du=l`JwcQw%b%_09lv$XDiRVVpjwd4P2#
7#AxhXhcYel?+-BX}h9l6GzT-RmYVGRNTi%aoiLS?BsZ+M~wd^e7mnsw5K5DwBON&w}v2EnT!(oEC1{}_T6und}R}aXso0>5%O?h>oC;zzVp4H7Kq%~
;M|Lm*?LMJBC9umeD*kW9={bjn4uG?sy>8n?t%6hkgX20zh|j@763*MF6r}sR{N&(DFd%GzB^<3I#b9qj_*(^B<guwwKK!s^l80KeE+`z?~2(Wg)2;k
W_RN?@1pk`(jm{O-9h8^??@mC2TF_}!OyPV`RSXM-DW4;=2Fs#Fo`OY$Uiu1%%%+rp28s`c^A;OeOlg67k^~Wheb5Jy~V{1GE)LZ!qQDF$YHuxTl)5K
@D|#Cx*F<Ho}8Y=Y#`}&K}@>zR(S{a@G_niE63*+^Xjv&s~FsUmjn=%Nd2s;#;AX%*RuJ8n&!Z8SamUCG*hU4<YnVRDRS1OhlnHgZ!CAQ%Q5?*+P4&p
opqstTO|0jF!s|+(N607vbP8dsd}?>V49VL87Cn3E5&u+2m>tA>`%v%3f$(=*s_AT8(^%Ps|hamDpSt0z)pmYR08O)ui?*|rzClTuxsliK>6Q^8`KZ)
mtf9=1lYb)1#mhE_TkNl^V5T^V-$|wo=uk8wC!BWd&OX2DSF0I=mVtygDIBSg{;F#xPcb<i1_Y&5tt65Q%Z(uZpDW{pF0%Cm0jQViGiLJ(UdzO=GD#!
6OkF<r39br97<#FY!LNx8~H5iAXj(3-ZD2S57CaQ^`m96O_ZEOcr-T`A-eXbw^q(-%#N&j%~TNZkM3Q<4}Ry5+|<z&vsNr$*UCk;ma31$wkqR8s1CV@
>nBH8MJh-G)u7Jb^Wl<-6bkRNt|cU(ZJU4@8UK~lb<~RxMbv*l=Y1wl&qNsW5GA9?ol%3L#_wBsY7kLaeJIGZwqFke&vi^wi1Q4f)C{8NTt>&&A?R)#
ha=DO@-`&|cruk<t3|WTNd~uOEJt>S;-UDX_YNx9q^5L5Wlz*4e+9!4L_RKkgMR)QFf*mYc|Xvqk5sp?{g6a?Opyim>EpXF(Gykoqz|`K3&4<_VPhHO
BE-*v8vdSG#@YD)0#i3k7m`;rLAY2}$R?zb#bh?p>@*da+#BO6IF&Np7(HyCQkW$oDpk?q^Fs$SBdp(ns4Fa@efTF>aP-qo;l{8FVyd={51n8`gJ-yz
z~ds7H-t~5;iFh-CUf&9_jnDAanKN_D<(c5dom(I!eqon#f|G$JQP=&w(1NC^XdK-SP8Vjn1nEtzrGfySB(1dyzEj(C2X3!>A*=xdL4nE4)=dp){5?d
UkDz-&SED$dBO}A{_X|gZRMc7k)@zMJn;*RW#L9y@b~$98dODk13;r%Ql>o|7S&f-zhzb>Q#+Kx#~UHc^>-rn#c2M+>n4)9!iU>V1mY`Ur-r@>jN(iz
FQIAjgA}O*hbYyQETjO%uYa<ZIFq?62|D0H3fMiql}M>sD8W3G0Oe<01Lv5UfFN6z{759lv9eoG%zWH+y1-Eq%9+n>i;TvmBG?9c;#)Ap#PD)mkWJd*
4Mwj4#Ss(mu_(n=4_J84Weu>5T9L}jg{iAyiYlY)l%I>M!H$u8;5QkOlJ#^JLV~x}C&!;Bjl;DR(6hsj-uz3u*!)zc*)Yg(oTpLBOX~z$FcO4mzlM(X
8f6)$_$v%#Gb5^dHjm{dLy>f5T`jj+FGds~aY5D<6F8Q}GA#Eu|1SP;IQc-zdk0cu;o9F|C<~8j+ECS3LMqVzg%<h9=-Ef}VoIoYVUHU@&l~Q+?e?Wu
OdS%95On*ma2RE0Fc5RA*rb59d6-M`w|+}g9Rj59QW#WSdDmEU)D2!vaFt_%<av!kvAN{pmaax>`{!2Tm8PE2K4+I)!JiV|697xC9Uz**=i*(?G#Ie_
%dT;(a$toAcNIF{_C)rx?I(a~7x2{zlvOcod2?|Aq`8e1B6Ra)7&QeHqxDe6i+!!F9;{!H_mER6Av-UEus1nB^0HdYE@@ZJ!#cQwZDq-=u<K#wBRd?v
VD{(m&agE=C0@y+hPT+cMglG~CXUN{MMsoWP3?8f0T-^b9Na|#j=6a@M>|R&JXSm4)J^xC((nd8juZNf+)s%$E1wP(0|*?c&zi??XRFJm;)CSivu}Ay
y<8ggxY`>x%#X&17zOuG$QJ=hkQDQ#-V@nE61JI6V$Fd$R&1~oL|5ex3Yadt;GnU3(!6-uYwlD%z2T9O;$)<^*z?`Lqyeq{TG-Et#@&vq5ZA}SCz>NF
{%*LkvhcDCVd9pGMMYRt!)<4-DOjLC#)23~f?_pmZaV$T1>3}y1C=w2=N_S@Hj;q~ZSSRvf2=g~nHIk%23$7;Iu{2uaaUy#z-66UjdH*V7aBzj6sqsX
G=q~)cYnO%wur2gfa`(6m^(5)IMD3aShwSEY3VxUt-mGXyNFtUYe0hXyuv*DtG|xERxUN0<3Lg`Wck%E>L$PW>4k%&ymq|Ufh>k*k3CKM(VJ-QM}=te
)l0)=7)Z0G!KciSp0$)p2sE5eH1A9n+vo=Vk?W?r@XK$LQ|LLFNU3#e{*x46LMWfBAuIYE)+Qmu&>w21Y;sQh@wf2rT^1nbtj(@5`ZnO70$boV?0cy6
8`b6Y)I_(Yrwg1ANb&{SBJW`I<u=rfQx1`dLcgpF4f;j{vsJ0^<D|&*xltLze3ARLGC`wDIZ6`wrI&U4)G@fw=Oda8shzg@a&3u`y<CSUJ4FS$FENx2
&z@a2u;9fFLC*bMWnG@^%93`BrZcqz`+4@e;p{T?Z^>o$&OOc1(aJ#6OPiwj7yuO5ElMShlVO;qf!D+!Vz*D8-@+T4EDpmXT?E}zSJKjt;o#3Koq*=Q
J~79WWq>-O1O_}^&KYw~BgFZ&tQR{`Pt|B-Z;i+S7g7sCAF#v{^2@;I#v#Gz_v3_hf~k?KWY$JnfjVGS;ro2R71~?%qJ-u+O3i4Xiv=zZ#o-p5%1?|r
NU^0wz5e5i)ZQ$Cmb2TVw%qvbH-^OP?3tRhcjpb<&^CsyAa|XdZuL7XsX~_SL*BuQKpUh8P-CgskeoP{wVe0Vm`joDjd;Q;eze2D16C0m(4qZFcLG;r
ge94((jErZCm|-T@CU$b)`SI+@bR@;gughLbOdT`SI>o>5H%pVlh|S91qMJ$$mbSWwJ<I$a(TLF34G}4X+BTY5w(NDW6ka0s8=D#NL6~cj!|934uj4w
Ho)#$UYgRx<R3+UZFj=m0Z$SMh_X8#ya0dUw2dX4el}D1xwSE=dgj2>b%pKr-k9m7LTSlq{w~?f6WUSV>E&YhJg!XVmkc~5A0vMW=LgZB+89Z}>oYhJ
OJgv7(_{FlL!)q!SlkQ!uSbTYO#^FbDEZp>tFTQ=0h)aj>{kWn=mj4&vNNuzFtFCtip%(fT~#8Lwc&QLK7XxweB~(1-xT-l69!Fe3@uRk#-}Nb%`1FN
GcArSx+eg?N;%fglD@qWi%epK3i8CMUEu)ai&9_>l;fwuN#z)rNabZ&OJk|+!1;G802&)9c~X;^28_nC`o<RTa!^f$Jd!UAdP`BOd%hZAfY4vt;YxC7
VC|2m17P`S+0dF*@MN!0LEuLXpBu9E=`b4<;$~<9N1xKFoPqM8@&P>I(0;5|ygho!8Sn6qjtc+!_Eo4_gMBioXaMN>`(G1#<A>T;#HEE4QB4damrYgg
1Y!PP04u-i`KgckB!*%55t@OZ4IZ(Yv4L2?l3p$(w$datv!WUF{vA&MA^awAKsgoK@mJU^p4Hb8hg^gd&KP7ZGPj~={Z*@ljJYwO8%+4aYv$E1PDvv$
azX(XiGvqW{E><WUN=HjFmW<*<ZO1n{Z1chW@^$dV$mlv!IQtPuT2yCw{{-3?epN!dt&v&FX{(UK4}WUI~UMpvsk*nc&=C7nRt*!K4nM54b3E)t!^OJ
<DCqK*eB=ETj;_QJFNgfa~-VCPOqYdV|y^%p)Z&GwuNQHj~d4|vd~Z~*HBFm0$efWEE6#6k0_!IwVs9@o#k&<XEA;$uI<e>0WgVeUDz7hr9+>z+iK$T
fOF)`iv3OS3KqBnlB({TgU2Qe7ntFXJ;?P53!%@Lm?&xzHHD=S$vHEC)ElNnOEsEco>j$^2cw>9=wz6yL2|kV7l~Y!*7zIkeyBT}`<l-Q(e|)+UbsXI
sjRKCP~3u5K&W}o%ehsJ)|YY!h56=`JP8Gb_$<QfFkYw%9-GzwVm2$IZ~D3i1q$|41Kd>{fMY8Wo?7T5m6b6fYdQy=MibQQ<VEagqqDEvLhf(Kx3D_g
!NlT649Z#WAJjw`in%K+fHmNnbQPyLY<4IM=^~O2nHbn}!XDc`^xu@xPa{3Ev00r#?OFI1|5q?T?D%P(m`#0)Pob-pdxZVkw#9xVYWiV)MEi(N5t3h3
B?4lMH$cV0FxH9c6=C;1cf(wQOAEbj-z-=zJs#jZ1o)?185%;98>LFtpE=k%P7MH0E2_N)1=HgCgKjo5FmgaOFIi~k3;3pX>El!LB&o91ge@0%jazu@
gpq>%r7)4@Qm)s1-0a-bk;`$KRE~2K+_)yl4MOGFG|hJ7omg|_#(}k+&2rxA?%;|uDJu)mg4khdZVC}iV&vpy2DjockeuV|ZG$*tG4XE1_w*A{Dm;GL
5II)}!&fx!t2G?%<7M*{;FWXkeN1tP+Dxp26BbZ%bm4%;hwIo7$5PdtGBw8~tN+RYpfyV}Wd@(1`{m2bqUE-nfkgE4bx1|mHmAo657g-Mz_5;}=dXDF
gHpr|^t9i253taH&~y$b7xr#2DxJEE)St}oTSKsVIFoBXu3{xO?}4mrz}$y}{T>lq$SgQ$hga^V&RbFTh*JbslCp}xy5{L7=Y=x2>*AIq0!mInjo`vx
k3^z^NoBpcd@R|Cd@e_~c05+@KmYhT)9}v7ynuwqzr{LjE8gq(c<&JSyaEIp%G~gpRUKfq2Z~$Z7nHEX0uf}V*O&cuDPRv+{?voET3**|CTG~S)Pd!H
b%f`+&&5V;RIFPHpSxNvOt0k5IvJ^=-|A!M7}1Lk*cHeyW5LPqo5Vcxe%-BagdL*>7Pwivg@LAl4|pISe&yk)2PM*t%(m{vL6oi5N$>Iu`?{~vv$lXw
zF#^>Z$V{wur8E(S^~mdT>$#%z7iK_8*S8%`*bGr+wNUoz42c8j6Rvbe;{=@7ndD`WQR3<th`I8n!<)2)8-iYTJ0C<^c!u9&?3X+Zbs2Y>{`S7T?c_n
;ZN1YM=MC2DS;+vY9)4esPA_2K%Uq8-`AnW)giT_-$llhBHk%48p()#vG^^Kc?*sU?O5O29yT;{l*^57>>A(5uO15MxyI%fDxru1v+ur3;Ye7+WuW0e
Q9^96WMsv;ceq;kXFkFRenTU3iV*~JjlLQgXhSEGJMZhgr%W>%no>FqRxh3w6O2mL&TM(O8?7dG|8IF}wZ{?M`RwHhXu*e*^YR`YB@-w1n=x^_odt2?
h)h`*d7)z#rwi6yq*?&y51tPMD2HVjRO4FDC<-tT`3&;Scj=kD?rlbHP82z@K*+U-Hpu0Om0Gr^qu$@Qh0#s40XVL?BMbwY<*KtkiSvgbuvnW=^HzK&
H(7cjP;M-G;No3ba}@Wk@+2c+FA;UcA{;1LEY%6xOYImK>*LDxPxFi=P}CVSRxV*$hBWo(ZY~xwCEMQUoNmoz;r}ytc0-@Ea2tVXM&Pp*<-{rq$d@74
;xicRx%!U%%boEIH|vNZ_Xs{C8;nITT|O5n+{uuz+OI6(v5~H?|Jm9n_o7=dQE^r}x0Of^ezx2dEU@Q+8APNk(b+_Noag@OV}HuJ?Gsi2rjoe39kS(O
keRpami8!teHyX=uj;^|1R;9<V=SBZT4mEk5~P~Mxz>xk)&7OVn%KIXb)%z9b{LI+8Zyr0G!ErI+;PnzeVz8e;sMOvqh7=JR3C!QKCy!}sS))OQ*M=F
wSC67*pWDOoY$C+XY;jw&WU17;59RSu5n`xoSBB2i<PH*xv4V3a#ZO6dQ1{yM-i{O-@A04kf&2*BX~;{x1K5pS8eS}Vbb4o7k-6~V^SV;(f72nHWb+u
{bXR!G2eY!p3M=DG=W{BZ2492)dI&#?G=<u0t?SW_wX-y_CMG+8KV4!SNk4L=6V)BLuf)ToyYdO2e5)bpzmC7-V10~+-;^BgVh%8K%ZJ8OH}wnN#y~E
{%NkhRa(iceSf~~_Oj~8!nH)cv*|d<qI3Gx61;s_LCR|;R>%_haC~(TJ1g+*Y3@lp<RwPN_Yp$vzx;$6LDFrByJI+22FHWJO2I)tlyK@LGPQUCK+UN8
9yoCoY5i?B^*oI=fQ-H5^KzO0f`Tp`c>k^&Wjtk9{5QjMOOVH_mgcJ8qA%^GMjKBTK*yYYK|UzoY8=2AQysiti*}t|uu&#=r7xup?3ugT_W(rwU$tf!
u9(rmwf7jF%q&<`tD(_>CtS&;Ral@aSGB&bGG%__M6&#Ez;({)b0xV?A1>YE6hy?tpec}TdwIz{|6q~p()2Nz?mFr9-f{dVn(xxcHAR(4<)fmqgsbT8
(4SAQ2Ly{2wz6ink$Rs{&KQbrmU9>QU@t*iV#Uv3!p?UDb^h=EQEmECxHRcDG2<>_x^UjiQ{$`#@zI!+sa7t(ofFE0n_t<yCa|B}VRiL;^?=K&ne}ec
Mno+7Ivl@X_EEZWJ`Zv~BdqlzG8rKz{QBsyZx7WMT`g+hws7O=X!22?W<0$RTqQWTDc?%FZ^zk&oRyX<5UC6i%drNldWreYoiApvV^mTzvZyKiA$Nak
IZG8&$ZI3L(x%g0)Usqf`+pVdIfC$`d3^DmPwHhNKjOYkg}z8(^KM+ADIBvEBkwr#1YHzbum`5;G58s;31f|O0NlT3rHVXAm3Cl<&Z;)d3e<lS*VXMT
d$k*ntyJM6HlrEJg${k{&Zb%(X8>_ywiY{>Dr_tM|JgwRKO>01`o!S2^^xf3h=;+_n>yo`A}@Y4DT4o4&P*|u$w*uf0mdAlqlIhetvcW|n=!T0k=MNK
E{nRA>C=Pnuk&i5*>5*kZAT(XWZA;=4Nsok1+!VQ5m(t=&wa6|GaVl9bIZhluH0wmk433+v?W~kRvDTx`x7R@d2==a4((^ixb045=4iHFzg12>CUN7t
)QJHj5y&UUw}7^JmE*p^;-R*&eE3i9rc$UnaXwF{Ug1~*xb!4fC!1PVMck8kxI}>{L-}B|G5Ko*L)N_vW;z6S2nySqWY=S9iNu5%C~r4a%F#RAHX-aA
CS7pKPGBRMC{e*g41P#oB()!KMAEyD-jQeZx)DN#J`TVp{nJ!hA$I1#rH2V=n{hzE`Ksm4lnmGKu+R?v!FMIHI~82KI{qVA?AdMJ=KW}@T`(@K)Mfeg
zpwGg2{Rv}MbyyWKxlfk+a=9>S7t6?aFL)AdmHohLZsN~Cjb>s2BDsjGz2ElFK;DmStJBi-)7bH(*)eJF9;##U-*@JQqP(ar<i1RVDWYKf|0~AcV&r|
f2^u(#2vr!rMU!lcIhlD3PiE#53J;PJQ3^@@gsXHyY#Fn(Yx3GMijr%-2f#{J?;v*!t_<Rr@p6NEvOKHav8QZ73Je0-F&!RV|<-1A;V1QBN~e=-ZcR<
`t_3d5-y9@pO4;r%3TUY$Iwsd=&99u>_s->@FTwLx>ICXfOLEGa!kLRmSrd(o@(kEy<B}p^%%ku@tV;`Cg1J4ar(PL(}@n@!OQe(Ap|uJqO9V7j^^(r
O#8P2f0KR228L(8c!kwLdN@*m%%xc=FtycY0g9yR2z!WvrC@SeM04HLxr5D}@IS|MYIIuF$x;|0XghDx$-H@Kx}>MwX?%MZ<*d#b`f;LXv<e8duHuK@
ZFbP_aN%K#E(c6T@^Ot^JK|?s;`V*;9Iz~t(L#pC+HaQYLm!4keCF$wI(lL$%$DQKSdD+BMDSiQKR;2(AMTznA;yC!BxM_aQ3(4X*lJ1pgbGIOgK#7J
S?(R#gfeVVXb)Om`4?y3JwIenn%2&+HiK$rUE*J@l05PfSHzoNlF$4dxKv#P^J(86k6SH`HY%lEBntU!iCv(DIYf#58CgFd!$KfsT7i$b`?EcvndBMA
Y+3J={IPk59385Wo=|!3MHTJ)tg1GKw>$P)U)G4D((9BOw&Zo!kaqW!(;%{L3Zza`A7w8`SE2H@``oHNeiZ?)wdhLM_3$S~wghOmHwbBwZpU5?DY-s2
s9@s)s@#nzyxj4>;w4;iIs&P|vwz#VA5-te%JbZ{)BJzp38CBjf;u6!bSw3Q=`Fbjd8wfs5LE+qUKZbJGs!qcl`BI~KwX2y99&KLeP|cuQAi#;MrH5T
S^ylW9|mZn>`>n1Q$~$^sIAj`*Bd8EKU{{-I7bMsP5MbXpl$1wFXhmES-&WT@IFP+h#;4|&Y_VR4)Lg+^?DI6);gxFPT{BbH*qt`AU&0m@cUu6%<a5F
zD#u?)+7Euuvugd!h+oyB2=d8saO0%ufE9XCGKJd4+<>?hQSEYKIEXqGB(3xj4e2t9h#5zTpyJA3Vvr9OfVWBD_#IRw#T`4mMOz>VRDF8Ne0mDn`?#Q
7yyz=gF@&)x@)enG58a_5VhZ(0GIoFi5B9U!_H*aFO3D=Oy<_|?nN2(lmTC=@9%)Zx6hKJ)+RWOy1z)kd-2M7XAp(FY2rd>k&6TGkuL|r9kUwQ(oz~I
Av~r{P0{(FL*nWfzK*~<x=o;i+<&ogY$$pd>Z4~MI{;fS>(4w0m&Fks;G4iumD=VBEnG3W6yU-f0)qg^+%_79%1m&b=P9oh)z}MZ#_L=KQQCABhvn6I
Mb46k)6xBV{!(oh9T!sXg)e71&UW>6QA<SkN-HGgboX=jjO63=-FZIM=^>K)&}d+5>+7X$GAs3;me>hNum2@eKohHvl!N1Z4WUwN`Nn%7ymtDmGm(hZ
F{nj0DvZ;2F&X&TC}J@FKiossnLI@IHu+;O$2mk9#oD(KmUrk8vsU40jwYw;^`pf}!^-dyw-kg>zNIbKY%J{`uCTXymF1o2x*vA~!w-ZW_UUKUAUdG|
a5sZO#eODPwk}XDZ}gQ0GKXD3({?H$TNa99W?Do&WC3Uj@t2Yg!kVM?DBSJY?4CFB-hA<2W2?eTGq<n*B8_DI1kP<MntULkd*O<s8!r+XyoNUqBahzn
qIa}5Hf%y_1kV0USN+C<s^dy3bn8JQGD-wg6aqq<&9^$E<p!ndDqO57Ao_&E3(<@~FJdA8X83A&QmX1f7V>u8n)l%~pO|(Oko(+P&GAoE9Qhk?O6@&Q
4`*a4JsF{-q7_GJd<(IynID01_mZoibN0x)T{r|kdqJf&)N04Qs!NO<LElnDAsGGZMz_t*=C&EWWsnx<`m87Fe2SachhGCklSPmwy>`BAJq~Ig$}l~E
-R(Ov&*1##VOUwt!7(UeVC_w40gnAP9d`5@2Z0SyX|!6rL113yIys&^v;8VMiR&)=*2e^JrQ#~LXav&M9Jt@*eSbwEijkl&5{1|m2qd}0WNb%ienfK?
EI*1;g}Y}?*E|{=+*#2K(uu{H`EX)&p_~>vTlIoDGADO;7$IdNvyXjKdBoDKQpdiJWX<YRoWfNahE~K0FdNi@31ql<H`x%L9ALFIKYCsiw#60x+#w$-
$L?ds-?mU1<c$~?_s4#abjVC*yDSFfwt3O8MWB&F0!*LtK2zr(K93gTni0Y>|3qoO2jc)zHwTDLh|{Q`*$QPE5dHfw8b@{r;CY}Dx77uOvy<Er0Xf*n
q9v5vaGY2d2ucbIo%Dt<GfS(R(~pmcjpZ=bLV7iv_UBo<s;$4HY3HNE7SYDiOS*Zn{RP&V?C%LuZiin&l2YVE)%|1=cP?2dtjbtFQK`za@1}3)LKUU?
HW4v$fOQYP){d<_Y<UURE-j#e^t>7s=CTcyYq{YzuQAThN>H1zR06mm#|~S@qGi(PB*f>3SFZzHjaDfG&`~r^K65XsKPgbrjENWoT-^nDSR7fgE9<b7
Oi3X$QL>D|HraS@SCFO~+&t*TcC?DN4jun`+=Q9w5tSg7%tU&51Y}v_$66dqe0LV0^N;ZtEJch=_8B)>sW0og;kI)<w+ppFBCGbNQ&h5-6gi$iX5!ff
D5Uh)<lOEZi}cczbk+jMBJwE}ChDy=p@(?WNf<|X_VI$w$GE3}16x#AAz5pd=bE3qy+}=sinE5Rj^CRT#I`2R?5tI3fKpMpFQH<SW%?sS!Q`R4Hq&yX
OXScV;6@vlEpm|Wg$9uax%+gu5`yIPXLCge^GTkZURFK=gH!=VXAgw^r|z&Tr>!ulsCNUnn7gJyYapRQrHjSLW1H-<e^0%<a_jCNB#xH)A1?&ZM_Us#
qbaqGpZ|X18}jmER4ojW_w%P|ufkeSYkm98<i-~{3hg1d<1>WdKIGK2HGi7<R^|d%1MPIZEnk45pzcvVw`k1|M{piU`D-aWCKU4Fxd(+8(9lWENt);C
*v-R;<g*hmE(ttgoy*X_fY3@<mioPzGXif7DRs#64@84~hDCx;>7{;GmR3-gAA_?*q}dk`mvM8L&hv_#hPs*Dk8XbK<eo00vLSbDdL2PA0UlmSSmGzl
2t;aQRThbu4yMjBN7!BuNtCFoKOuyA?^%}(xleB8xW7|t4=<b(6QAQN2X!o};XQZ~eRR$`Zlc(&ZX%8NibFyeTOc3^)wRT&N)aSu$;|>N%IJt!f-G-!
E`r3{(g~J+O|U!r)DIMv59ifV<dGs!iWGnx#C?le_0L|`b~#jXgg4RhZAlExYEjVMA`cwd5c_lwMu>=nyu=#7oiOQ=NfyzxY+~@>H-uk#Li^n?NHMA4
Ek1;n>UpaO$)YG}<pj_^x7sjSzl#O?;JTj>vB$#$rS~9FZcmF2@Ojxd?vm{xQ6v8vF7mOy8X)P|xyq!=LP-^h+71_siN3=$_5=zL*vHliRH<iny&B&r
=P=Q5r3%>in59YfreIcbr^g9mLvXTf-qe~0xjrk$4j7|BSfUvaY;wuDrTrmiDN+BSlycneOsU9}BX!kWSuR(Bmo}WL_!}t*ptsW<Jyq!>$p#38sR=K2
vc?-+OB@D(o50a<a!UgK78psIGp|Hs6F3bRecJX+sZ|=`StzWo!4jJY0|;Yxe65>vHsA?L?$OW3*p058{Gu9Vg{pRu8TO|Fmw<M9Z<HpfM}`(sIj&ZH
Q=y{cA}(1l<>UuIML5NgHMrK<fsdk=km8W_8N{j+0`h%GS+M<9xs}3+)ds34PnsZUWU_hFSn4J|P0+k^yCqSz6U#NVwAxRD{ziSL!r@k~rft?t9tkRb
h>LKrV}kuoJ8D_FBWaLehXjCt!DSdsN7@=QJDXIqUcq71>vd`RT2suEEGMHPg|x6Yw5$uoTe;HMXNad2p<G>QDlOnPEgg6DY1m<_aLI#lZQER?E5tD&
7$n62snXsdN#sfUbxU#G?=x;=V>+j)9VBM*JxN&BY5Sf3Nj0&pKsvm{dmwA%ms)&bWwYS=0XH6sjve0#HLOsX*!~R|j4uEjM}Z~FhFey9ihdHGX&g2n
g|hY+6(5}c7IjzoV@aWTm>S_>Pb<YU7Lj`Uryc2oq~;yhgUgggF}*<Rayk~v_$GV@Nyba4ESTq-;w<e+AUd%FfV|d>OHLs0k6vU#Z|zne8BTxSX<+7m
187Je4xRK<rKSMMoqRb$<g20P$zq`df#qOy$_G|)ec4`e!KX9=p(o7a#|pFYH+`HtPp!Rk3%~bc6aHkAY|P)~gIqT(G~0Owt2q{GDIrdS^t1@|h@@U?
&?_h{44b6UqxPK=dEgaFY39FLMiyN6N4%>RD7NR#{%Dvo!UkF02B+O@JU=%<L{H~wy5tWaT@ma*%b<*YQQ%YM7*9^bxj10t8ncNxJwA7N?aNbFyJa~2
SW~<~N!kBj%B21cBgXM}*FGJoBp6E;O9eH4_@I8|V_G8PRMp7=)wZFBl<ie#Jx7*_;ez5x+3=&E4QkRizW>PPuhbd%7537aKH~@sAyi4))w5$OCv%e8
Y=T063|vk=*n>XSPt7Y5Fq-XPM=8wMZTLn+X<1;~a(qDEf>o%yoH}hD+8g%tf5F`kG{@=Y=Ob(Gu-n)KzcxMs=*R)VHc6-odg&qP>pxNv{W!yBa*{Tg
f9Qh83-JV@LW~@OFHohx(0d&;uv4VvY}jR<+6M+JBR=;J12N1$i8-9aBp~&skFCZk^n0n2vdq=_W<IkwzYOo}pdZZIX9e$5UO{G{w>YHwDmg^>2fpnU
F5rq@_wMYn2#x4+6&BeSESw{sk&Dy4ip*DBMvq|l7^QJjrnh&~P!*n?rJna9y<7BL0Os2EXU+|9krF><TnBZr$-kY*%aLI2%ehBalsK}%lLiBXKt$qZ
lpigsRHmn#n2dvEdN|XG!Z&O2qwlS7<ZLs{jp&{_1I3%Sf#8kYL6Z}o`KNChrGfyBbt5dJHS6i23JqHwh3b^|XikvA;#p$2KRI)mbdou?EQO(9Hry(_
U4qAtb}$~vSAZynz;LfUtwZby@g)pWX~Hz=Ciu;4C;tN)YVGX@CJr!vQ;Z4rW3RCxWyWK;aF^i$p3~)9lkB<YVsAt?JoOijnThQ5akuvn<-&n+q=C9n
7)uuc&LKjBbV}TVlYLTZ$dFn*^BQrx^bml4KZDidw9SC!3c2>RcHeb7xdOv1WsEdt%_{E^l6F8aK&bM#{J?hTT7TTV@j<hF^;9uVrwQdz2?-I5=Jp=F
Px{m_AJG8ZMH5~3lT;hrYfoLL1V^4t;-yr%qkg@xcy|)=XXu!eS=?7^<lQzgf<flQ&g%}N9;t<sWiHLPES`6DabjxZd~~h>mbm-JOl%Yg2fMZ_TD;-3
FZ(0z9`r$t>Cj5fx;C&EFcQ~h-_<338Q%9=0qk%MB)aJ8A5oE-=dg$S0N<1WP74SnLuV;XO1fswov(+S4(iOTn&^-Stv?ZN3O?S85Wl_aQ+hh?&V6xL
A#Zqp#@WeVn=|nK2)c*|4Psu;fed(@MpA}v5r_~I>rZF$7e~cvn>?DA=E#G99EV7l*z3Nj7Jtq(C>2~mA}6s8Bp68;HjRVTT46Qhk^(N;WJm+V7i#!#
CqW*F4L1nxW?4+f%h#91`OC|CyMO;icMGnh{6QT<H=QJSR0w#c<1kUCe#Sl)^0HAJX8eMSUa>p-ft+<+w)5k{d*EOn2C~wEv{j<ZVvR1&M;&w~B|q29
9F;U-@9$;zNNHh5#Z9<0iz(ANby2-Di2q*FrzuHmV1LaeBOm<!@n08CYjA}Ih>QlSEk$9!{-LWNCd3zn07shdaIHij2wQe}YRvDX!GZvwL3&1GHX;_W
p)I%7VkMC!t9eskd$sAtgc(Gib7Wsd7VR-eTcr&5i5x`vTS;i_7~Y>4T*qa5gXj*maJ=uqbu`*Qsfs{|nko@UiPC$tV9C5q<yhV^X6L5lvzb^!J%VuI
;dk)AP?F7p!iNlI7eO`ZI*R&)gB^o71F%iy=5sslHzo8qHDry{bP4xtYT_4_|7`d2nLH$-YxVGgst~qQqy9#BRjDVsVL?+keX2y*IFfIr{Mj>?;gliL
K?+~)sr|&aQRm%LV@aSFDqBG_dlsKtr|*5oN>%UvW##kfT@RQgRH#GrOC+&K(g(<!kI9r%0d%SIO;e=!;G4{a{j{prk-$DTMj$Z~#nJr@_+-?KZ-*uP
uz?fm9Nm{<hSmpQ4+=V~*ewmv{42<KDp<|38Mg1wg$tWG?^?dmj3tCmqlT_j#tZ-e|5^as++kem00G~*0+s$V_Yc%rvBYQl0ssI200dcD
"""),
}


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
