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
{Wp48S^xk9=GL@E0stWa8~^|S5YJf5?Ee&+_+0>h@B6?0qp@D)_&>6$CRO-oa6xbt4~_jEIAU9QxPWkgT3A&j!g6fU3uPFt%tqb*QQ0QnQ0f#ok7STz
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
z<rebKUtpbV#=&V%3goK&}-TxAiVQdrAQATE&`sU{K}?}56k20xS$nh6vwkVk$61~%=j|tg4^$mg#~<Uzl)4w9Mj*iG}P^3c!o}_Yxr`4+Z8jpnVxPR
)7!(hGMl4AppdoC!9~h$N975}Zw}Fw4p^!fu3xESpLF_9G*6)KSNUEbuvAOCOdGH7LAhFG%q7KhkT;NV{(mU2@9e(=1Fda1cyX8MCtvB`Y?^nL!$n;u
#***0^?@N>_kIrb*$FtD-*%4?{?d7?NKM>jn#Usv<yBMq`3GWdw|eT9bLf3VU}<Buq>r$I=y@yTG+pCRAU|VE{|rZWm!@rS3-?>dx8+XJ>T<CLEj@EZ
Y(oG#ObkY9HrxQL@BmYTlF?$4Rel^d73VA`HeZH6By-8QKHw6gEahc~NCyx-y?(1!nF?k!I(r$aa*{+GZGxJ%;r!>GWgxo(Q8#;PHZ*P9lwFfUw8p$8
a7`oaRLIw)2==)?z{~cW-I;jhgJ)`P*+dTfkU0Ub>=~J+A+Y9gvy>V7P!IF$Ltg_hZ-J4em$vLNJ+vfM`|O~l7LGL<rh1a2SxH+Q&v>rep<(|aak<0u
3S>}u;$?VfkYtKkiL;Iv*NxEIt!oIQK*0^30U42SinC#TSRW(cwt}02^Tt^J#B1&~GpViBSab?k)v1(*jmo<0VFN%Zl<BptgEVdJVL$2%{l{Mm+9ee0
5?13umDHMD5CT@+w|tij$-pI{Mg?w!l51`j-L?n+ZR%_#%q{5~m}<xXz4O~B7YclaX3;8RCcNW*XFWQO5#4GFsgn8fk$Q=)|L`K&9JfN+jIptHEQ{Jf
E;RbZ_ZMhaIK2X>YweE8q94F71_Lx&=bxhH`1<DZ@tDi|3=#|0AIK@*#jDOrsEelyj9q-MarM^7&>pW_Y2yS+fM$}$OFQsr3t!xb3AGVc=TnP#ty6D9
1pbT0mnOQn*Zc-I=aZi{RnKC~uk+=XSp!_m*g3PoSx^Z}O|%Y6k)wUSSM)SiOH{y$r_Nw<)I-f@VHHoy<8#zmcRiVII#_X`#PJ2Z8<1_#UrC{*O<$MO
vMVPud1x4tGoQSDKfbZ%<OcIx!AScyy6587%ZC~L|LI`K#2=AK7E*($pe58PhDqEjCyD0NJ3jRX^1_+t)X!50Rq+C;`h@*8i&^^Z?7hA}di@`@M!`?L
t{Q9BlT*@U6cjt_TgaeKz=<`wsPr62)w&m2`}lmDHzi~I$2QrO+~@F^Gu&+Bk)rHeDwOW0Goe!0-=SVr-lc9|*tu0^1O7aByjSuI9~X)kARFpDr5IM-
YxsA<LT@(Ym?PAEJM?s^U^D(mK!uO@H{B0HatwMhjUTQe1p=L>RyQ9qWZ1q;|B(Wh-~pB`!Z_@uy_oF2w(3+2#*7Y(%5L+0DQ#MfAOL+Sdxz!vTv7Sx
&n&+<2k^L>C8t|NSx~DK!zeIF*=uv+TGB|%2@9h>+!jp|7%=SVfb64n76}J#^n8(sb}YQ|n@js72zoOOsP`~A-93Z?y$)KWrn$bcd5;6F)9<A>NMNP3
F5HPGey|`t-N}Pg#S!G`)oF^pbH>2@QxBgnYnCf=%PsS>axYMYkaJ_?E{)#uoFZ1<#mn4!-0Y?^Ayv^B#JLe`ZClPymX{w8Cv5ScT~Mx|G5xdpPj>Of
cXxn?z4>rLPv<pC&#XRQMT@OVhcQC|@41>~a<j5nNR@{970G#eR+h5z^S~g^DzREa@-(5PoBat6hPtPobFIP~JLmzcpv+lQIZVDCvcDYhpO}pfWv`kU
E-wJy%hm+P7;$M%)mL|ZhQ)$IOtYdA>1!Nf?`69?EHXzFy1Qf=O_0d^$y9YF@PKERXspNVtpxg_U{tDJhWW_!Mf0Mr4u6!oA^T(wis!Peh=>EZB#klf
X{g4SyS15JCMe>o(De60HM~zY5Rm!!s>{UR3&%)>^wq)oi%}UYT!63Ug>%*2S~*^<v$bc+t$UiCjXC%8{B<sYXtK~L9$BvB8=Zr_s5{D)B{xZIXZoOH
v7CMpKj2WIe8xb)u3f;wDOVUKWctER9u%r}%Glz3unzbP5he+FoafoF-i=K;SrwFzmiRPc0LVEa@(^OC|8~7IrP{8peR}!jl;4MFUcI8Awrs>MeFkvA
c1K+;&a=XI^qT2R$}O!KU*i!f*I!OQgwY@$-n?31vnJ&vKu{QKb74=6GJkC3w<_hcjdL2HL*0yH3RoU@9+qXk-7)D#olt-u9!&E2w^6*J;G&5xr(?<K
>qnFDr&My;q&ADb`L5~`1^#Cge|Z^iq*m)3T~s<LAX&}%I!F|=3Gy^h9=35(aSuX-`fbUGo`EU5b`{>-Sg9MlkN)hA6zfb@i38XZCLdHenZS!ioG%`6
$X0jdWt!q^`Ijk7DD0u&Z(Y4p-euO`SFYi4z~ZPs&O=HA+y&^=(Cnm+2n}f!4FMx50KpKdHGza@$?IIxZ}lY6x5QE;;UZS2ZVZ}2G&DzK`=|>3gsQ7P
dq{zNwOwsC6-CQ*P4U648&MhXwh1$WUswVMtGD91Rsm7OcGWX6m>)TcuikRQY$6F1UC&Piw&#QBp}U`27!xYV^%J@w(RZ+E_;KhASGSZkKops_i37T_
0nSGlB>g!=d4uy#)^fTbw@va4zg%hg(M7_qxqDvsm`hH9Xjf=I$S<wU5fXea860}@Cw?7ewat}tv)NurjpYm9LDzZwV70~R=OAsY{GT1#_&@AMAL@km
7Gdz*X8fVC*A{yQe@t|a0L!h7OlY#<d3TDdPUBF|y`{NNE(W8SHj5pl_0>p*M(;ug^Yo5S<emYF>PY?m26I*F4XD0;ijG&1WKL%#YSReXE31L8*E?2g
$}cN3mmKPgbL~oc{R|32;(vBa$d+F+l)XIvaxQbj-(W?4)E1yV#LuxoqO*g5^c|&Qs~Aa85pv}n2oF{x1r3;INoLN2bXr~o*FU%4!Ob+zSwVW{K{JM|
iyp$P$kg9YomTQsVfK0GCutdRS5T%1=bk({(cGPGn9e>h`mpR^;zC!!8duR!R(S4srahu+PE0uPAoA@f(q{v$r13llaI#%&F5g`qO=}~joF+Ba@07?Y
c-%g3X%s5RPbY5Gu3qgG|KRQGoj~@Ikc`q%aipiTjb=zzCLBfCu^!nxdP(FZLMa>nIbNI?VVhECZ4{S~rZMINfn#uki5zb&i1HQcD76exz!Ua3(*f>i
rLANLUZ4^D(9Kqd^%(4>ig4K;O@MuoIzBlNh_ar*%++wB|Ir+CG=tWL8E(gBZi%h;p6LDu2<%(hsDt9I?gq?9t`t!eXi8cfGNCEXuQ$ObCf0GB`9TKC
vxX0mBS9kU-el`tVJN-0t1sM0AjM#d91@zK7h2pA`pI34r!Tbs>7e5djr>|lyQcPdEx#7jd}qjZl99b2jynJA^QQ*|hz8pHcY5LQ<Pn|ddYhnRimLXB
|4~SzuoORjD!9sRX(~~yUB{1%1l39YZ?uhoiigt>uDkY0hT_vAXV4Q5a`$?Zc&@&vjs?@w(sa)j{KcO6bcbx!zr1||V!EE=6Bg{PsBffB!$vzq?orgA
=d+{XNKxh|6V!1S;MMds0bq#+@z1T)1k;GEd@V^zsAU9zGd4LAP#*Fn`GL1dN*T@_6nt7Kwdyz_g~jV8A3tjzN+T~yGxNRpK9wy-hT2|R!yI*GeR5Ly
_dFeVxUV-*tr`zy7D4cid+Gh7CvOMoEu*TGHI%tHDON6~4g1GeMDb<w_SPW)rq|yQIrV7q+E<EF8C+9h{xXwMmm1kn&!{C`3eiGIh|HxoOy-Z{Jko90
KQkxxJrcX!VDTF@^XHnAbY>&s@9xStg&Jg7n2)3Zblwf(6Msd;Gex|O^VgI)-u0us=*0K?$is}!6y?w#XphK6@Oi;iCw`sMIoAqAi>$!l`BVG{7^^mx
#U;w&fhN^(GUK=8Mj`qOil_?tLv{h*9@Yxs9RiGOF<~A_kuyq7sLK5KrK)T9AP2Iv>=2+$0%&o-?hPiaq~7=GM6Yse(7Pvk_3{Cp<*r30CS|8u|2R9m
ULTmY*-~NolwVdizw@*!{$SlVAdVhYD*!SVH(MmmEz$76Akts$4NB(>rO&gz$a)@#xa1a3nry`=iCT7_o}HK$Zav|~r9iAfj-^4CjN5<Bgb_0*>PHd7
hP|nI%XR?kCUtadxS*U-*)fNxb?#@Oj4P&oor8(U_Q=?u(YFU&2u#->Og4E~$`vCKja|8b&$Tea0B1l7KQ=<P=d)hde;%$UD0SK>0OC0ZMgzP=w?Ccd
7E;v#X_Xd+$Uyxgd&xPb1EI5tJtEz$kUrHLD&cE7j?#egkOD(0&QJ9B!2bBb?IT)6PSW}#gm$6%lyq2|Jh8`@_OefqK1~Gr5}O~N;gIy>)9gZz41xCu
|0Q%{>f;>lDuD;SPsrHV1*`VOz@tkKvn;9=eI%pqz74YucM1Dw(kgCVe}NZICftG`W%zadUj2n!_~n@Z%TAOMN>HH-rl10}?pyz|X4Vv#QUP-;*Tihz
l~3GMLT)enK+hhiBzxSw8OPMBjM8E~InM@js&M(X%#{BK6&#|0O*4Ppj^5H7^oR&1{c71OH7L1xj5ct*>J`h*yFbJdtlp<s`+H4%qZ_DLv#o21Dz~h9
;F^#feMQHh%4kk-T5(2THD)jPOYBaqW?FbLxtU)9d#M^FNymKbKJO%X01&X!GSGV&l37D@-Pp8|U)*hSkI~XE0Ups<67ae1RT3+S60B!-IULFJE&m7_
%c>k>5L!BfPf1pG+v^6n<1;sSPN03JK@$1HSg*8+5|{C0`lG^HH@>_zI?NNu3L}C5$mkbU#JWn@&cHjei+jh4OfAQ_%TmU>K~A1x$oUB-AU4SYo~~<9
i&kr+IDhJroxqR7SE)WaW~{ONh3XKweZN0vuW+~2#dD2BOC4~g99yDk3y}K%Jpx<;!@Sn7^23XQ7w{cdOc%%0TJ1+o60$iPQ*CTSxdgj_{#D>KqF_P*
egwa*S(%}gvpRudH*cZJS2Isz!o$rNyNPDB1GEbBcRYuc1~9fqn$XiqtFTZGK;AhgLb9lrJEcG6@sz&|N@Xibbbvhg?nk^G&dZ21PbSJkys$;UfP;DD
C%s<c4r4RW5ln`OE0$GP4l+lxmG|C4HNqseXT^a?s_9!c-V||iLBx79tL+U08)@?GN@c~}PwiR(AUTh#OF)E^tWe#r8G%0Av1oE$k&<ZQD?eXo@w~A#
`+Y>A!np;A>Wh)FDFHbuq#FP_$_$qMs&&=SZ#D%F<eq!G1Tv`{yhpPK>?xWTUH!5Y9!BB@6My??TzMU)j=`B-Fv~f1^6LzjMTLEtNCb5Vi{g>|Ld|c{
tr|(WRwJoyWZ$N*^r7t+Sv9`fi08OBstr3q3ZhoQh_$h5P&bGu7z$)Sly3sWn|483GIuo_J3ryBxBHAQIhq~nIotqmCGsm~$+lgIQBW)pb^}_XCbfXp
evNf4F<{B2ny0V`u!`(qQnN=sVm>E~9~}0r18V0W(F<_Us5v;f|5K0#Td(+GEwl}_1<Y^fapwi&0+timV4Eq3R7>#7FI=}<=jik;cUWVQ?ZM8_nF%GE
sfa&_eh{xd4-CCj;&Y_JLi>2b4ZbZGy0fFjs~PFkht0d+bFb9cyE&16Vm8=edpf2_TggpmltlF$AL%?6FG}k{q%Eso=LSge&8YB@g6QEY_F$QH86OaR
o9P?h5J(KOQ$Up~+a#=Ek$>FoDnk?*@jZ<~3&o?$wR?y*f%!5;D%gO;Qxa<;EbrJ$c!qp)W!O?QLig$R@w~KRWKH8^sMscI(D%0VoW`v+j&U&MVH7MT
JnNyorO($tJUH@_w#UUy#YLqjQo3oN?NYrK*!Nr?iyfVX)4JG4Dg~%W=%QKJf<%{TA*isFJBc`Um8AaK&)0-?1iqDd@*~n~@R)+we(WsvNoHKtLM&z;
jAYJ~HN|$H*@miDGB6c1L6#LHz&#0~D;HW=qYwNYyQX(Glp|Cj$u1>k&i^((7fcyz%bL<`EW4J-K2RW<xYiL#vw^b?7#W&tPoXYfy;m^!8A$+f4z;!$
Z_>A=yNDhJ`<~<ymtXS&y=4ttR?9VuQ0)jei%2~uU6Uc;7ALK*!U@^%rK5k5goy{_r7f0oLMirkbJvdjB~E+ZccI*BX2kjIP`gEwECH~kI0{R|<}v6&
Tk0DX;A{`s0xuG2ut$hbiwS9LWTi&aOI~v5QMEDyz=<}Z+6ezW-P@y{q0Yp~x<43?itFL|hG%EgOkGS0SDoR@6yE@$2ps%W-}!qZ%u~l)fEXKRQK}VG
D0R?vC-3z>JYp1{HzsY<^SctZCUG?ge?Tz^&DK&>h{BHVgwpa0>64Gaa|HA4iN%#NPBy4Q5FO}eFLK*O=EBptAe>DEA?(KZLe)Q2L@MuV4JjsBK_qbi
yL}s=(Ug&P-zZ>BbX=I}D`qSb+9;-3B(_Mb16=Hy9vhvyTdb)vT*}5_rp|XNS(4H56u6p*sY$UZDH^-R-t<J2c#iL9b^+xWdmCoD74`V!DaBNCPQ;=H
dr$KXS_ma>W=*o{f!YhF<gFaxPvM!5U^7vQb|V6%3r~&?m5&6y{$_?^Uy-!V{y}ldz9iJUS^e4RI0e5QE2-SH;pK()q5!a?M1%-2++hE+twaad0zwU;
?PJ1enk7>v+liWJ7oX;pj%pEf<6|jXbZ#=EVCBZe??Rk%%&@)o68*dQ`Al+LU8`VWfC_wmc3zVSIN&XAdZTP}Urs<dKDR9#(xk+hW{!WMJe&n&9E0~f
^E=66x-7oNLaqi^JUAGN7=fz}6ExSImf*r@?%!wfZhB~o<L36(2CqvOn2XQu@d&P)qj2X-3mxv`#Ews*^pY6VcgWwM0%v&{|5Y)Xe)5Q?#@Nv1SqU4m
I)*2mJ*i}OoKM>^B$sq_5q}iD!u3sk0xfsak2e`j9|k@2uc}JAWU-HwkHiFM#=1;S94!gxn!by~Q*QU@@eW6~O5VAM&VOgZkSmV6AA49CL@(lp$^n=s
*+N@QEi-$|4NW)eK>yp;iK1V$K6$s?Bf4V}@BfZW55wky+&^ZTr0b$_`a>98jL>%e6UmA>#LQ}tZ-jsi%s6u}#ZTW{7Ct_s2f+QPJ!|@+Bp@U4t!mE9
>LL%s5n?l|=<i0qcE-;lcnR|8d|O*~W-o`{^LLV78obkL=hO%1A+HkZXrTk1wa+U=ZPTKwlmW*%C6<SL#%WH0;zEoRncn5bH66s%ARr~oz>D#FT7Ui{
lbGldzI~<X!mNKZ#vtQ{ksoReKr#w=O8(5khSFKz^2R~gS>Ta*bcvrIHhuRtlP-#JA9S52-!M>QzV>=}nGDk5(CsQBP{@-_^kTY2x2HTi?mT86Li=N%
#*G{@HU?TaG)ZTTHCIfV))7~$3&ZW?;Kd7eF8ocd{;eq6CU}4mT#_YFC^UU~Vz_9;H@$`j#yUWl(-j<DZQv0O`?MWF%nL+<aAU@lzO4PEi_E@GxYD>B
FL|TEIQEQ&7OMusN=<68V~YppdwVTOF3LX`uDg^sxfGDX*Auu)C;*=2gu-`c_mpU%G6fk#HUm+%LE|)YxQbgyM+E1Pxs(fw%$x_mqVw*g=1OA!F-6<j
>Def7LlF{9Flc_tsJVrKfL;CHLmlAuxk|%?XA;Q0;@SYn`sN2O+TM#xVz+`dA@ydlmTRNF@44Epsa$^e&$houQ+{@&+Oy{n(2X#WtKtj2Ms-CjNH0ps
c}gs*VzFy~cqyu)-Pd<DBy|4%rq{fUIhOBH8jV_rYqaCcax~9GRMB7}$^&XR<JNvs7dXgkV<&9}o!Yyv`o^$W=)mc$V@Cg1e6~7ro#IyPnOSSo)An|q
NwK|UCBsgBXL-j=)3yCKk|~w3w!gmL3yeUyE!m?_rkW%#n^}I_V(d0r633tk9gLefntMrpo+G^LA^~Mcw7GD|bbMUrkcOV0tq-Qhf1w76Tp(LC59tDj
u%FtD5M&s%QFN%>>vimj#8vw3nr|MiE$eRK2TL-Q6r;<)PWUPma}*iX?Cw;wyuVy>v=rx`n{5O|vhC+D8j5uai~*(pApPV+R=|#{J=}-2kMcgX0?0NS
DsCnPKPp{#jN&tx!>j!ATgms!g_@%uv}1~cM%9i^gkQ9x8sooL<`Ig(Rws58e8PF}d&E+>n-m7rMy?%c*SOdiOL&2a$2ZLJK-x0Cqd(mcX(Hc=EsRlQ
Cd4<lKLI$k16E*UrfLzm?HRjnV`QMvUD7f<5Y`QS^-6jtS;Ql63BL^U>fRZ$0oW6wF)o2`ZZFsF48}My)ytR5_~kupuvhSvO)&<$@z9J~r6uG+Ef%77
RbMyy(NqG0bK$dT0JFkkn0&G{G3LiMbkZS>iArEViW+lT_`drifo5m!IqMPJ!iC3|4w=2S0cEzA?nu>dV~O$FVfAi-!F{B@3q^PR+NzzAgcnhj+Z{0w
R|KOJjqS=E4|1$V0~<BS<4n9hLue9$w-5DwWR{BdzVWNIs*pcl({Cg^Y~d_4YBpxEty-cfBpcS=7FtfmFAL#OVto2nr$)xD7t?J%h=-m)HZ4nmSs>&^
!`p)q>qsmuk3yoi!k1o@D=}#z=C7I%q9g#OxYP#ajG~;6K;q?0Y{);=TUmfb@gyaUfvN)FXOU|(7-@{3F4ev<Urc~$o+45mHSv=U3~n(WFW@qd4;=6e
I!<qJun9a{ko5a*D3Tec<)Y2PlA4hNmH*7?ZL8Dqh*Zeo)RR_%HS)-SyahIEmCzU|M??2p(WeAXINO4pBoxN@o>2N-4C7U#j&ZN}O#8>BeT*E4Dh)k3
;Rd05|D-65a`#QvrLODg{C_lA@=5y6#gmESMJ#=j()M=5+IBXxpA$jQ(g2{T{H3V0pS1(v>cgL+RE+Ik9elUxi3b@6hrzPTXQvh#affB$ejvec_F*5T
+ch29Dhq6B7mQKs^u~#wYoRshsvz7x4Y0qi8CM(CZojN|xhsG7{oAZQ+8>dz<RA9Gp)dFa%o@77(QgoUn4g%UfhGloy|9~*vG3d4Z7}L_KK0S8>(It@
oNptNdjT@1b}{Sn#<tzR``A9`(qIRJt8a$%P{A$~On=oP<DSwtt__QGT<k+42ymv^)<DBi4M)nxfsXc*iZr;`_?MoMjZ9ZBUm#8+kfP$kJ>sSo=zW%$
H76-G=BRE01jqcO4F6^rT!HK;#pq_qB=j+GFD7PPgWn0>k=f5Ge`g?=|5ttBgwBBa1=EvICvolG!AFP7vEJ6rU3z=HiJS|S^{&-@SM2<r#|Aj|QU+Eq
b>DJkyLf8Jg8dtIpZc*2-l(LeZVihDZ>r>#XzBQ_e~L4Mb_6ZQ!NcK#Pz4}~h5>?0aa}?=tv0}AZ>SMv&y9%7J{a+dw}KZ94D1Fs!qh2qzj0~jnwP^0
@>8+7NCM^ppP5Dm*vSF5hc$?&+vWkT1(wD_dECA$TwH}04%f5y!ZD67jszOgxy}X(h{nD({p~LN-`C%aLdY>asE$4#B8t;qVH1yzt(smm>A|*J@C!~N
(I5>DH>XPO+%6b|QR|NG$&E=JCY1Sqvho(ogpu}UGU$nY18mTKk6&YlzpaQ3gSYrcsOpoX%E)`KYrTRJn^`5oC-PoG|DeHd!-YZrFNeKSD!_Dk-2(Ix
i*gv|`ARg3)a1<1m<h2zq~xHs0(Hj4#>lq)<X<ZTAOv(tX;$PBBX*pt#hG#nNT5+kU9zEy13qgWsyHe65%ZQxBE)b?*xB2xhyMJ+-!I#*jeyh3{q5j-
NKbcHFTRh2ttf1+9y)qQbSg9uEN6RQ($*?Cw@Adc*`4otF3`Jp!B*sF2tSj-Fn&!z$EWlVUfLNwE>jyBgHc`I1goBnTwbbmnEP#wM^PAJ@$uaUW32G6
S(EM%?(tQCcHm>I5_N%Dbx>j#2ck$ab2K{(Grp(7CA`z<6qrMkH&s)^AK%De+)pg3&&{NSmBrhl+zVl4sRu4beFJ_uIq=@3hr_XX{1avc=#l@~g#Xq6
<?-?9El#j68A`KnT(I21mBLVb#G>fqQJJdcGZ2*2BD9J0OCKR~W(cbN_~Nthn2%}!dx8b&Hpe7iNO{(X8!uj+SGafxe1F--@p)E;v~d0avCN-Al(<V@
>iZWTY-P+0jg;|c>Gm(%U^`{K9)nGoKdz6DSK~yl7r&Il?^YaX-S3R9bqXQ*tYjmK5j+Uup`)3)-H)wKdJ)ttU}?F)uP2A+Ut%f$HRW1aYxLItHCor~
+*nC>OP{1(23+HD^dlqeA2dowDv{f@Fx3M(eABDB4J49{Yu>1bWXSBhn=I!W)4p8nA+<TsC2t)dnSx~ITi64a!@GNt<>v@In{%zTSj*8;4IDWRgX0M)
*U^!P@tX#E=#2`0bdzT4HI(YF^tw!s=>#Yc1M=~2&fhAX>(CtK?)=ddVlBtJ_U@4^0WbfjP1Er79S0_{`B(S5A#uK9;58ml3JJ{ifbz^AamF<`u<Fvc
z?eqA^~CcXXpLiqmp&um7<noJm^)U}5zD)72*XD*Ue=v}#-luvjbuQ=!ixTEg@?E-vJ)BhO=aq`;fYr@ZQAet(q_<R0p&E4b@dJV=~`UF2a}q5{B*?_
@4y+JqwSWidpv3{T|p}=({r|4QB|f)V%qK%KmNWU>@lqFu<RH>il4Q<Kwu@xN>>s*5o;3FHeI)qu;UBr$c>`yD(X`di?RI3>N9c2c?bj{Bt3}&CCi5_
$eu{qmj_$}`yxNoV>TSFY0F?D2MZDXz3r7ji=zzo-&ud4S9?c$8J2ZD{grW?{NN<d^f?S|Q3Z&pqxoCeZlo$})fnx*Nh!5fPTFdr)?jGi+<ZHhcRqQi
(d(UFX{SZAN)oA=ae6FV@?h7lby~$;phdUqxsWnsEdXp~02en;Yk%#}<#Hm^!w(F2owR>CaRx{ASlqY-Lder-v-J#Ed8e(;s>QZxQ`&b0XC!t1rS~&b
0(wxKQ@4}6kc#c}YQUPUyJz(0m8iP^H5t;HBnbdN>KeN1z@*Jk)IS*56}n#Mp2%H!rtZDDLq`(lN&*F^04vYE-loCQ`BMh`$U?EA)v`7~ZZ|@i%wbpi
Yq?slJz5yV%tJAHNF4Mi#C+2b2=H9>v|1|!0!j)a@vg`xM<Fl#{EuBGHCbHiA%>TSack#PUckLp4<s$#mE9<LIeO+&gkJwv0hvBzqCPC}9PVI&X6>%@
lZ;b+p65M~JY4^tE;<{}k{$|&8vKzp|5c5tATG(Q0yj|nUYjkvZ2=GIb82@0TZr@Mjr((0XS7w6m@e`M+J^sqGb06z$anreR~>Gs;;<0K7~(Q^@)L#^
Ze58C8ziFk1Tv@+udS=Mj^XLtWEdO}C`hRsd&=-9#19&iG0v@jw2|o@r613n>rH<gRdx8nMFM<KbUO84B3-fwclA`>_#Gz-qJIcj$jKp)<p?3~5aoM7
qBrHb@3z9eoQ?WO;OV3qVbMJe(&yN76!Z@sdWf}9j-0S~;pJB7z_!1XxqGNyXkkvN$v4Fj6!@4v5c_w?*h_yhqL8Nom}+ZwvbtK4thpahh|HpB5uf7;
G0&EJp2wJD1K3m5VEIGF_#6+X0bg+b?<;jUTK=rL<as!;BD+{(v8-~kc`{aNo-i5L@A7~HL#HaosnN-W+P`qijyc{-!FE5T7l&Q9-y`mDaQ3lT0OZ(S
a7r6X^}Y&6N$xkBaed#j5t(BW>ihT3<b28Ca_v}h5A=CCI?@WoJxjMT%Lq~Y>2c^*6B96w6Qp0e=o789+eiJ`ecKHZU;C^X&^1q{^As$DYR8-!3j*@8
5Hk8)W%)CZOas+ew_z<98a9h-f>ymoPDQ=^wKOTv4_>!+q(=){l!Y~N3tMd^DeRI-oa{M0#JihRkbqu=)-e3+^LD|JO_08MNJjOccdM;MQ`3o}AU=#b
TZgc>5dAZ5)Uk2<?~xM)>#v*kWytC)shEr=XAeW}!i^Z25~u$F>EX4vUnaRiSg!-s&{3C?AfloN0kT!PS=2{*8Hpa*d-0B$$>R!CI;HTee^HH-mQc#h
<lq|~BXS+%iCmX9etN&bO%R0q>xT2+WY@azz<*YXe*&GBG$#9s1c%G0nMaD0crv9w$nt<%rF(EqJM?kE{Eu)MK%tP!3gOO@z{Go~$$zRVsSN{&lOFRd
pD|IO?HXWsU<&4y8<GfLUTW@jo@zH>k%@}+id!SZ!0x30-iKgnHqaWrw%>tRsG8Cnl^g9tT*2e|)#mm4N>g2c1$Gv1n@RTv+%9gq1NXkIZu)#%+}7H$
lI4&2p^orqlM%Tya@#K8*+GE8eg+o&qE&3f8WZ^j%RQAfJWa#f#Uf51nI5$)Ui@+vjGj~>@20xDxFiaNhT>>v<;wL3VYgo1tSTRXDeLC9-BDkaz7MV+
uV=G>oml^c+(^FQ0nOJ0xK|g4mtbb@b|fzZ>dJL{aRtpJo%*Ov^V1Cg8D2R5wi;OLTP+kXZ&HE$qq|oGU+sYi)ri&3u5~G82nQSZ$D{FZdX$gz<><ed
NyPDW4xeyb)%>tj6B3Cu!DvG+LGk=Uv8U8bCtDjF^IEc9>K0xU20U+}419X}&`Ac7Lb<aEW2FdaLPo@r?Y@gLY)il5{3E^*GcOlbrqfS(*UPS6J@0H2
YyT%b>U<G!OAV=WN;qKLZoJ?|k!2Hl0k{K}XD#Ysiv3VdmLH1thhrlD%E71C9(R4kMGjkPf$bndgUCr?ap*}}+!En)5eU<>R(tdfr}q?RN1zw#`3499
l8F}ka%Yc75XlA{9E}~IaZ%-hKCx#x0e#OX%>q+JWv8kDDv<DRA8)V0oZNg@r;5tOAR`=JMM7u)K$*UIz1hGt%Fksv+dfT;R-1;spyZmxmGc$hF-!Ir
x0N*8Q>2Nee@NP3Q#)_PJv(v-1>P3#J?p5GHu_a%bfHovN7zc~ZetI=JM(fIt?A@#G6Nb^TT&}G&2SA+yL5BuC0oKdE2#+ts!G9xkT*af3y`j)f<K&=
RCygF&ofcF%zZz9{-@e@@ZXLv6PxCuo6nj);z?ixS<IL&gEV#aU_y#w>rSZQxb(6^D^hGi=q|LpU@I422aCkbWv61W;JEb$kFcTs7FGmVsLxe~+$?51
`6G|<-==F`ozdu`s)}Yi`oqH|eX9(8Y11-d!1zO}<ZtZ2H|?Pi`4={Go>|0{hN-1@mc;ay`9je+O0(z6&G*)e=}&%;$IrEY$1GY*FOCbjT%)>jtL1(<
`S*BVSb_$hJ7IgMflNfV1MsZad}$tAd{zP8Kj|ekyTNO~!mpo4gFMZB<H`#ynVfN6Hvl%ZUg1Jpc+$F0j=_-`L6?;~7n66Ry=&<t0<}<PVd&~T(U~Y^
mrOsU{lX10t^1+{)oy?A$={t6xfS;S9K+!^p%k+$_pwZgB0-i7OmF>%nvH7HZLjrNxlbUfev)xnD9wuPoGu_y8C9y;5HkdLt)9+6jsD)7l~}~HIQp@U
tP`m14S4n`%d;@?Rxk(nOMX0RA#3ceAG$1Py|T7(FH@3ZfS+=VM)3l4`vCp3Q-RV=D?6Jmv@9U-ok+yqkAkJDly9bi&fu=(gkVz0b7aYYAg#}?9?L|$
T$rW(zXz|GD)syB8DC$Ar8@pz_mn2v(F!3YUZp~$$PWN#vx*TX{Nu<CzHg;who?X`P6-$Q0v_zYC|$=psx_J{qVC}MBI}EG`kvomR8QeR_{+6ZZH|+e
!S8x^2?-N>*_m!cHKbQBZLDV8s}eq*$7L_P@50Kc6_elP)8LTBV#%0tG~7=GP_jV<UQ|M6i8^B`(&@HX%X4Y#E0r8CEWV9jwYMah%<Gei2?~20wFJAK
gut}{K-^rYOt39c8d&To9)U$%5H_B*)Fl|IZ;ycs{1@w?>{Y02yq67h3FzR=QTa(Mm{6(z9hOXs$X$&*w3$&at{<Uv$06A@Fq%>qNYy)|t<{073(fDV
4>?;z{#?Bkr&N6OTWOPWa#-r`pz<ItkVS1*5W7MRM>8I51BkUeb$V@y#&&MG;BoXq{#PbnNN->#Kqz`uv-MYXTR7`80BKuSan?xAf#wUxqc%Sq9Y3}~
&ulalvrLHD<7kMeFX2L1poV)&(I7+K$yd4GFbxq2FR&yjoljtq4Sb6vykHf5Bx%^m8aEw^F%^EB7alv=NwUK_gng6;5IBf1X$^}L9B@U118J1BkV!s=
Opze$C(&{J2gV>}MCAM(S4hG3d4p+nEWTr3(bURi2WV?q4=YBBtAGRaI-R@U*?A_71L2A<uebim`ZbX2LNYgkowOO3vmXn5&f9Q26;zKeXu=0f-qZ7o
=SUU;!~}zO)D<;(MF?!#0&iOi<dGx+iWkx&>^*yQ&frNt)70H;<PkT!@H7v10zcUkx@p%HRr#w!*)h>hj~5@?A&<6cpU0%}wu+)52^oY(`*$T!$#ql2
96B#ira32iGev8M{XEOeE>)HT&@ef}0Ba^_e5{@V({Mwx?QTm{vuWM*u49=@Tni{%0GJDT3r#p7LNN1LTcWb1S29c4tI`mIigEdp59wR1q9iAh0`J~}
3Y>lQKNE{`<Gj%jZhc==-@m?i7tyk4mF}&v(0|0roD~L%n0_)Aw)gq>aXP(nor3sHjX{@UVp1#CZ$tzvQ3Ks~+wk42+}b@$nSUmc`^V;RJXPBDqNY}p
&Tj$Y0F=#wQi6pg#^l*X6%!P8gvin=bT)1z_GDNPz8?kCrBlF^gtexB!6<}hQ-x7ZM?^LXp)S2CmZv>Cr|QPuO8ijJ*RYT@zzLR0q3n}#Sqv~m01|p&
tXiz+VhT^O9cXoC_BkB@K%zBLd3>sSHlI(248z_P+?4TIpH>*8b-Ewr%WdqdH}KE74h%u{$1S_ozL={S>X92K=1mC{xCQ^se%7{T_@nmCf)g{pcuF!3
l`hA`O>Vxap<pCADx^ppA!N3?$3=?0Be)#+*JC(bo*w&r<CFz*UnbErfwM`IQT?kZQNqv)IH3Qt$GeWE#`B}=x6!6JJ0XjiYCSlzZf=Y5eHVW96Sq-c
goSOdo0vyAdcuFYjQWWnTSXgXMYl&w<Y@#rdXv^YZ2P>zQ5W3s7Ji!(8b9;EfU0+QE_Q=P!tp~~`Z;>|;^JHo{^b_MQ4#EwKVFIBLo&w&Ew*`v;rWQd
pWkq6YW4Z-3|UL(+L$nN+0-I%fQc?Qvg%huFI4p7PTM^y=j=`PClC(NqKDcE?Du&CkZx8fZh;OF6!&!;*f*T#<vov87~p=hkRQF^Lw6dSX!fsZ1#JZo
Pn~oHX`3mY<7HBfWer~akr;<FV``7zCFEc-3VBL6O*ZnAs~dzTsCc53XG2L^FdRo$p(~}9zf>Q(qghXue6j!2C{bzfZtrN_Rw{Qn>gwq6SCg&*d3BKR
EDNAQ$M>IR4ZlTW8K;$yIli#4=7g>en!PG7kHr}U@3wQlSFk}8zqQLNT30@70DB8?mXE{DR(mnC-yxX&2sIBEkv(Xjq%2>?bPW89hgyo@q2j*%plJ*M
RDdzOUFrH!X>k^5825=xM-xtT%Rq-uw_$}CBZ#=x%an#SOiVWLAbT%?InFjgRjBW=)rIw_rLfWRM76YNUUJ2ZRpHYxh@@Nlu-XbkZX&COL?Yz0p_M}_
sLN_o94~z8H=-XtJJ=nGYx##j$Xv(jKxZXwQ~?U7H73tyB`$a-$s+?cvbx1*qIgBsWQNbB!+34OsW98qgKx@leO{tS_B?cVoN{X${&PfJJn9gtX(WAL
0Xak)y;>8FvZlOxss-!jA#0c#gK=;9*cwixE0&~Z_RxEMYo{9x8$}adHh@sKCoc2d%8_{h#Fe&F%)_V;_PD$|v@CeUm2+qCZqRULU|HcwHHtTr=4qF8
knos7yc(Lwe8y~$sSc>nk+ShBb@5>XmQzc{TJAfl&RC@K`kjU|A93S|brb0Q7j)du^qXQJ`E}(bST9E5m@;u39Bk#!S&e@K&;j3CC1xABo5k<bNByb7
-G+;1MFJlyd=-uy-#DRTiUjjwN0jLPrR37;!bAY$wrHzd_pCGHRX99RIrT##TdR~$HP6q!5Y!b<*W0w0ZgPXk>m$u6B@C(^??-Hi4@kG;CkscQ&uouE
C{rCFI!h8Xif$DC+YwO&Brq8KRb|{eoo`wcl|51;UI{}w571^L*(1lJcGE;WRQm1PLIGS>Yv#BO%?+`f&V=kHX59G&D0Z_gh|tlTJPdqR35cDY&rk-B
sDyP;oqBz47e>vC&M0hoi3PhvaMnJdi^d<e&9+~JE$I)s$>2^g!RtaHPI7-9IcZLdaNj}DSNssv$VWwAZwnw;WL!vtzYA5S_Eh97^uW<%*RSKsqgNd>
NlJktVsQXeR{6j|F>+5qv0f{j;FTPlq4E!&Qo96#$ytRth0y8+6WmI_`id*T`X-{%yH+w#Kof*Pq=Fc4m;3}wFRN_8RuIGj2bKl`hc89Bk5cGsRp)2>
8-Xl>ErDUI$U~<cBNkjiY5!5wF~#YML?)b@Y-8P|ky+A<XKkxT8CD_SB*6uV5Wx)*^DsZ3G^FjG5j1jV+d3(cqyiV-fRP<HR<-(0$l#D`N57@6s_uz7
DeTgD9OR;9+9GwtSo%(~kiUDSn|RlW^@~S+*o<mk>q$Rj5g1kN7qj$ljvR@836o_%69(4o7F5X6vr>#=KCAW5dZ1n`G0kHPOZGd1I-bSmPq)a))(%k>
{Q(cJ#w4Zm#B$xRhK{EpEbe~!3{nq)#LQ_^FHm_`4s?Nph+U;;n*6f#U+vWz7)TZ5J~e$+FCknl4ad%5kTU=j@qbpp^r6ej4;p#K(Kp5e0#VV`VUJfi
JtWRC)(|*$U7{59K6&JtfCi89rdn*Xef*bY%J0zWJ4`6OiA7qCc1&r>XH*>KwPvutJ32X;mMXoHetu3U%mb2fHZX}V1hL&Rr2UX@2LNJ4cS>md)1WQ|
$*Qh9bU|8zz;OaQacu4f%mAOj_GLJ>ZgCjD%S}f{JnSh`<0}ycnODh10h)5u=Lxl1DsF%CK7;7=Bz`kP=eh``DnuXZn%Vdg0e@f@9U=|bwgoMC3^y^1
`cv9&t^l-cl?b+GN_77?Ugf7M@ZS508qh{_!?{1KBtZg73i9igOM|6AO|;jN9*yHE8WifR6l|_lDRGdv4rQdYu~ba%8A^f3Q@U;Kqd9i@l7)i!`AIrT
KkQDEp|8L+T4oLrB|g&`Y7(E=AZea~r(TrgC%_(G8`f2PY)5ma;n=I{k3SeeQ-~I{OSEEnIttu1OAXOuX$B`if#af&95TPVB5B$OiQF_~C3<<q;7Xi1
6<1Gaz%-|HjSs?xI||UJGwUKp3A={w>o9Gb71tC&L@DgHF%eiPk4Uh&jRiDLisqVaDdx4~-}<HcQ53&Jue6f}@von3$45qca2CLLmVUq}h@rceY|+qn
25q^)@Ebjj2u|%i<at&-(au9HRzFT&LNfGiDrvF&fX2247C!=xNmjT7=-FMPQh!J3Ia(pi6$gWLsqm)o6MNUCbc0Cj9`M78lYQ|ne-RC;&SfeNaurnR
f?>)PJeKHz7t#RXTJOcUqL^uWVw%=CFRGIb9MVVT^#KqAyLHw~73H7_t7a$q%O*g0sI=-kLK)hWF`uV14NNikU=Z`pu+hc7t>ki@Np3#1Vh9Gcq13g)
Hp5Lt)0UH;$rbLNAk8V4>I~f%Dh2CDw$>c|1f&Yi?^MV~E}Prt&(Hh(G%$3d)3Wh!z#P#8gU}E)@4wi7QruUnRX&IUR3WNZ#h$O8H3=^Y3hEcm7ggH&
8S^@wL6-8oV87LtO|Xf&Yg)^+Y@qHaneum;<+y_?DvS>*$x7V~`3`y}D<^JksyTh@7;r0PQg@&*o#FeZ7A@49qx)sI(e&-$8L04}a8Ti4a8=$gq~UIi
;_x(yZTR6`U4|C5tZ{<0?9{@g>_8W?-XPU5YPEVQs#C_#^?Ukrx4&!{9#>)stGpZ{VLT;B<RE{kmvS=RzlwJ_LhfT8_~eBPApXuYcj?TeWq}Lg8K8Dc
ZXzfoWBatN@rcbuJm4beJdk^RXp>jok|I04mFMO%PNcIdm}USzqxeKFgaZr379cgt`;|@>v0O;$r4>-;(A(TJz!3s%-Jds$mTYc!6~6VlECwkfwLlGR
?6y$EL<z7f<BV5RY7#Ic4M%n&=2c{M>}bEZy3B9^?AL*U+o16JER{yE32!sVYh0NbO%2xWVJi3083eLZLFWB}ud`eZ&`UbVW3b-Sb%XG+@~5!KB-?VD
?2PgG1o~@^SRYYjUlyCAUg&o$p4*yFdX}H1GR)0e7%LEf4MnQ-YXKS?VL=)l)1p&SMM`BT{izQSUP>wD{GEoBDsp}pp)nQoUphgQ;rFTjE0cI1cRW3E
S05^8IBvcxRUk^(Z1&QxpUYJUlq)=*?KiF%=Zk@m6g>sogNXEBzSPx_SZa|fSMAJa(JmtXmJE9xTb|ebDek_9DfzVr19(&yGwZB&E~`(rSL`5I_mKnX
^epXs4!CNd(Kvrr%sx@4Q{XOVt4=?zokK|9m{!>&x5;f>KxU>IcX})tb{%`gdX$QNGHu8)q2^cL=Au`odVi<oMex%k*FYrhdo|zw-(8(?ekacR1q;Fj
Q@~^T{jhn*31OJfvvZQ3>V>tYH>_$IB>WGX4HL(+-UrRcXx}VEt*zYBy4wL|2EgVN(a6uz>=h#9bSb`uOjECr;mDkTMj7VwBQt|SCC<kwsF}6wT_`XI
bMyHYm+W;#l%yXqSVaY#GsH{{t#VjOifdGde{>oMCN0-9wTfqTV|XvLP5Hxsj=gl|O#t=@s_K6dRdN0zr*szf)E}_H<plE6rtMW11X1d-Hd7luKJf7I
pS3!>AU5G_RvTq_2X6=dTO^|G-v*{O2{ej3mU^jd=KwKzb##hP-?E5%#+g`kUdu6@V^xevJqUVt`)<}j4aLwyTVhEJEH6Ij=)yXb{yQ=Gav;y6rH(D&
Ai{t5L6tWjDk4&IE!_kQZ<D%Vo)7xKvHZHK>^xX{D0H%jb*0Xv$Uj%gv(=(QYI}CgAR_$cyB6?RD3?_IVP7L$c<AGdda#h?)o|XPE-Yb3PHWtcr|EGU
9cCitJvW)*GDD{&N-a2!i*N8fNq7h9_Qf5gEibGSMS`jbowaJ_Zg|(uEx?$!BjIwQ#yG#Zyg7;#%cfzPR#o`0dHYn~Ua0a!^zm&=ia5s@^LSVhuvS>N
172}42HI(}J{cp2JVpwCgIzo^umvQ5V|xkYC*x^H(p>W5C_4PS20np5!%bZ-DWFbl?<JI;YW$m=Z6(yN(iv!DhBjf|y@6IPfQU1mV4kC0Ew8#2#l?jA
q4OIB2&D^uVeGOQK{ZiH&PfiEM$+f|W1kjpAc@SMr9{Cro8B-m#WFT%tTzbjop(zF$|PDagQiG%kluo-<8cGrn{<h9BFxER8@lB;IRlUj<5M_9KBY#3
=R@hhd@3t_JL@czTkPP6L9+NJ&*aGXX2;hGj8l5Iu)B}q04GTW6~big-!pFsizYOg@1lB5j=_<Wa#vX>$76|dyL>g7+&}UttX6eAkPzH3M`B+8xC(a&
4B*{JgJ4A^T4Mssj6?{fn!*bYeMU+6z1JPnLPqrAD$3HM7%g;`&TZ5x?^aXo=6EpAv8cDdNBKfO_Vt#+7BE;8^)mob5S5qD-VSTlI!7&xDZl${DzUVd
09W?>ZcB^C%WU*DcxdhWKN1W=IZ``i6YJn4`RaIvxL>)}XEuH^cwvE;>ruo*>k!b|4eKOXd0kKZSI>ijhYg_8I87|$RaOHi`J$o-HH)u&zwxFQMkssD
6p7M_8fGhUIP*0{K{;aTXnuW$hmDAQ0w1E^0UGJY`aRcmb(?bV!h&WI)tfG}o~}zRRltsMgz~u5ly})ou`#$|QSYAHzX=H)nf9+mPbfs0dUOZ@-8SQ~
-sSGPIQn%}-c>rs5e!-|ISq4AC!T4WA1JBNf7&ztZw4Q}UMpWW*1g_wEVL|-jSGC^>Ip;MwYja;r1KM#Dv>vfv<OD&Ji1)->=SLQG4>9TVFUASz#?F=
c2^{*!AR|?P#JQuIRgZ;(u@wqN1mj(2g1p-xV2>W)7wI1*wS?-6~A-jmoI4iI!k^rI;95?l@AfnB4}z_)*NwYO-Mw#^a5NDb09o-lInPIS-#lFy(^QN
rjeEIFDKMLeb?KwJ58t;lM$pxp}^gm2z1&r?jeo(7WkT^ORAL4f<hf5%YLM#Q5OFnye^y@U@Vm6&7UmN59<b95$Dh-eEX<#>Qgm)w=5VRK>z-wC;#~*
|7^GRB+kJRp#q}B&0{|1LMv&*t-;G(iyRk&xfm8m0tV1B3op}XAG@5g3imjYhm&Nqbi3=CvKvga7`&xJPm$`29nHY1JajhDJM%A@&55)<TFNL>nE)wU
vg!GPlg_K5^^}!Q+1!QK-hFQ(-kLp(ciCUIM`JIYB%|lMNbsI@q(xsyfy(4<fE7kkZ8m0V!{Xn4U14yGp|xghDwK<X9XbY?|1_z*ZNGOwrT|;ti~w^z
T&E9u+`&hp?>V-0@ahv4QGttTKU5F&;Y40xfVuB}_T8RVjzsP|BRB9+2vULN<Ae-|nMCZjfDCM-*2ANTT|~Cb$l+UlLu;g9qewGVa%_&8vcUzHom-wl
6|<qO_F<)b4&)LiRn*5@hoovE9v@sV>*%w}{tx@D;bMTkRgG|xBM|$!C?w>RKz*lFmvIW5{V$z%>oEtGMuVtwx~v1+TlUtnLq{S?ITWl^L|NZgRLMi3
#1?zKWyk_oE5iKZ_+B6eVts|%`W=1}65%EM?kp6x`}o?DwmVhi7_m=`JO}p7v4RK9*pl?x;c5+(wCvtu`E)p@3dQ*g4x}Ek>Z87-*rgzg@b=%-eVB+e
+>?FyF7~|I-)1&o+)!)Z=YT2ow|U7F9XdSX>}>MiitTUr!(!6#ehIi~zv~+yg4^_JYffM)E!!cG*B?2ll=NSpS}$r$X`ZZIA(at)7PrBzKJSrVA5VWD
jTwwA2dR}@IU!&@ZyMhcW8u}6Ho?(`!@CIHu(cmwcMo^Rin9dX`k)mHnB}=$uE;bnL6X6Qnl^>zjQ}I_WLF|IZvup)s76=Elv72y_rBLNwZ1=!l>u-x
RL8j-55^O!6vA6Vz$YAee4~C_ASPS|q#<yb4#$$zTWgi9<j@lC!roX9KDatHQBHxMC^y<Mw)2^p2hj;GJKwbChbGjb1?#gO-)MA%555xFErvTTgSdfF
3&x`Ig`v;X!0II>C!^b;KdmI|q8MHn-y>gUv_;;UEYn0<{2DMP3LzqN=8`=wHo9FU=Ss$BkXC+_etxJWum}Ve{Bj_ujKTUxk!Sc5VI*{No2}jHSoM9x
{$VLtv#QebSnSwPzr7$dof+G)-p0yMZ5;sm9hTl%W43(CQ_QcrF)J!x4WWGuRZU{qdBx3RX$!DFW>cjM>_(?Z#NDZ-`Cos>1I&}hWwxx=J_D4a7zlWu
;ci9846~_X*jEcvfjZ7$o85xD1la2N6+@=8tOZ#9T=6L3*s0otL{Q>6k_W&r)8M#@I`IOTA$J?XL0g<Tmro9Ho&cM#bF@|N>3dmhHf!8Aa*so<+>=oN
ZxLX+oz9Wy_xN9TGqYsYmSq<;iidc1zJGg3@Wd&v_t^x;NThm`%x^oFO8z->_{An^OZ2iZ+@@uCYWKwAomXL~(1s4d8efNTUj)`~aw<x7;A;SSW#kZT
nFd3{cZGd#^CZU^xOKN~u33=N&69tbwjlpG<kM7zR#YTS&K?wW|700U^j@%-pDO%cSX27c4-h3A+TCoF&=AiX&-!a2uarEp+`A^st4>7&C`j~Y8%@6r
(AtE*TM*pGuJ|#7u4y*uhSWo30!~`D%vhalS0<w{xC06S(TMXN0U=KA*uuW63alg&=7yZ-6X$qM{@cyyI3tI`B<(pv(}-$U(X~ohtME<*9%m0+23n#g
DYr+<b@C61VS8_p(RRpTm4^y7)U+y%=;J}XU6UW;CO9Pp7G3DO)wH2&kCa&TybF02moc|G2R;i)+}LH;*O#<Jwcz#@z+MWJwcALj^YV&mP63Dkl$g#&
u+dQPFTxBXE&Kd?!y9!A$t=BiGQ9-#C9{A{uKer9c=;)<<X?ylrlpO~5^mpq!aM~zu0%#CQ#}LDm+&0`(+{hPR`@cyHPgUb&Gyx6=d+7Wu*Ta8GZ3lU
Na@mkS|Z2KH|OF1Z3WNmli8BtA6}x@7gBd+vk(zh+RKb994`wQfJ?7%T$UEp*()N??@XtlBp)bj&bRU<I*s8lS=HewQ<0A@t-NUjIb8XPzX`?n6fp~r
ec^7cXo0sv5Jj__lFi;bBpz|8L$$k(Wct|sg;tmHcI3Zyw^rBxL6(kk@bUx6hww-;xNh${RNC{Z<qjg)D^J$SQu~L*`O(tgf*kV0d;sZ~j$8Jlvuae8
aVATZoWDibe=*ZFK4#1{R;$Ii>CvCu$IZ|f6VO^r-gCZO%P19hXav1I%p^uqQsmLWfz>$xzS2L^8vK*g-BW;+ej(;%{GU*^LyV$0Y?_*|P>OUof&elG
8u=9T6IK~rkZitOCx~S^$&mDkDuZF6sdyx3VY!#~nXuW+e}HpM24@9Yu&XCfM)Av>e>tAG`!ict`l@RFrK;^-Iufh=j6y1wz>5<E(@1e|Hv=D|Nu98l
{^QLboCu(Ptdv1BQ^`W{Gh4VnThwQ@YL1&Kt(%0@Xc59eV<HFFv!{iq$sa)-zQK3iHv_O^GP|r0==O6LoREmK;GaeQy^j6{Un~{_yfM4;(i4xHTaZ%s
2%p`<Yd!OT3>M@rGBEoE@$n+-s%KCuq??T4B(=#UYf5ExVntCBJ<^i#d+a+pnUWs>R+g?hB=Vl6eGK1q1EOxji@PGsOT#N0q>eeteI)$ub>3xO^4#D=
W^LGjR-hIjTmhn4$zpfb6R`qA1XUckG@P>3WAdN^uRz?|XT*h(nBb<%O%HPE@X?P6r7w82s$qERk7R$f<e$CPY98IRmCcg|2#k!%pcKVp%n~L8gG@5i
nrOeT`r0hOOeD=Y#bTFdp!*;Vg{u-191*A01{K!BBQr;BLwfv-U9oaDpt9Xm+(ow+WGV%*@}#rfOpI+mabEfv2ogxiQwv-Cj5bG&-9RhhA0u&b`0BMj
SzF8SV>wLl;LNEZn>nO0T8!~51ua>tlbLE^LPt8^QPzWE!6TAk6t3$#LCTGL?_BT<G?|8V1pE$6P-qxs4DozF)3YAZP=~3a;KI1WT@`2zEo)syGp$r~
#Jv)W{Tt0-l-0x_M)NpQVRAw2$~q;lD5^cD{m->X>UaD-Ghri_og@*b!jP9hM*KHHkfT-p=Bg#5A?8ARevgYE{tzCi(Rp7|Z5nl__3!h|6oUBD=dW@m
FYee{)k>}}va~I5K-*}^VGy_BYZl>k-H684YH5U2G^^l>OUY|^GUE6w%a66}zX=;W=?yZd1a9dcYT8&xMlpFZ-bK?ascvR2F!7)oljalldNiK9s(-5?
AXw*I8{S`YtSp*~yIQA&01(u*oet94%}J<XWk>lRxMQ?7psn5Ldl^p=aYVo1vHnXEt!FU2TyEBb7@u*OR8~`@T?#p5`n}b#TUD4qNRw1LfbL;+F?<Sy
AKI>JvwAmTLtf4LyyYdfuM+^7d<ZrOc{k=G=(WdCN`;@s!G`@ggqm41FIz$UfC5ZtwfLvjy~CwXxx5gY9}mQWQ#B8Qj0KRhn~Ey==_uqu@`U4vteuDi
3Kh{=rE>%q5{zIw*){evg>zs$>Ijgf?_mP3@P9*ECb}42ciCb5H3t>iTo!OvT`j&oykE=-1Y79&8$?L85KcHhMZKEyhozwD1mt3FiPTs$QnHe_DR^tj
c=Gl8Hdy09GxJJy?&eCi4SwzcDlM}yNDFF3JMqKTm&t(VuGK!WHOY<3i6lX87bJr<LP90=QcDoPBWGM-){R?aIXw~6taULJ36h}r2}f20TfJ~D?Qdux
A-JN)mb2+;f-O#ZMcKO<uc^&#-<*a>`dtqcae3Dl<}wi*rB{I~+gaC(F(qn>`H1NPIOS@X9PFbBMe797F{tail2NSHyfV!Xn!o2s*e_Z04L-vcdt5B@
Vrgv&yT9!6Qt&ceQI@QRq4bLTNO6oIgQ~A7(VdE)7EFPgMP9<Sv8~gf;fim9jEKWLIQUa_eQKKpCy%|{XQwn-tv?S|o9O`qumOAFrlAIIHB7xJP+<e)
gzvkO!6%w_Hz4JTpo6}~r_vBTseV{;rfzdAKT*;zrMW=m>}Oe&S#@H7csmAg6VlSm)jF$Kw?{Gh?h|kDiY=OfDn8TO>}XU1gErHDN7TH3=s_P|SN))M
TW^|p9|N!M!L|&;c>}=*tNwYm9|+zw;?je9GL~8sYr^Dflv${vuDqYoS$K3{97tnLj-L;DHlII=kGddbX*W!b%V0@mQ1=FV0vN=6R>ZSv9I2__cMd|h
=+OG;3d1gF>o-6H^8Mr;*KA<uaPwD1J1mYBLXo8KS<@rnec)NmjJAYZ%Znkxg(ZX%;e`08jY#V2Q!WG?{QxhkJoxqpKsx^KytrALAnDE?QvFh!KxxuQ
`5Hg!=%7>y&65xl5^opJ0zwX<m`&72OajZD4;==jI}$Zm>=}%`nKGr=v|2Sd)CiBmU4&_H>D&EF474$l*e#zl=7J-$W-<&GRF2ST+z9kVoHF9~2H0G4
JKkO@%J+1L`8z~PZZ|2>Tp$8tkLDI!wWdw%Nc=2;r2Vz85`KVTQ;1d<CAu)+C$Pdm-gy!+@!*(6bGJQe(Y{C1StSy)mu}Ykw*Zlt5JMC((&>0o7np<q
)WsIq=@^`Ab)n1aEyCD12#LfeeEqhDD;H8Ez~&C@i$XvtPdF_Yc9%}K5?vn+>-TUpI9dc<SVK8{>;NSbJ~{RN3GDTGK9gyRGOK8BI;xKLBGevHK<knM
BfiB%2~N1RQBl!y@1q>3Ct+K~xpA5E9xlhtxuD$>8ZCu5EryCh>%Cp-?FOGBf%aeJ>v!d5=(qkzBt$z#q;Dr_JoO4n%OLw$$y~jXg@G8ueGV*g`fR<K
76_>?Cb}GOGx<Liba)kgTB+Wy?HY}_Zp8MmH2KbPFai6M{-GO#DIt(tNgC9ZTj1htiRFD4HA$E#W|M6}7?V)alh0e8%$@6}Fl35G?u(oF|2Ou|;&}a3
X#CZFkUz#0I|bG$&2}}1x5m%n^E>%falD`;6fzww`9UCPsIUxOS?VVA&KBScY4>P`1g`Ti^C@veWZ$<D41RaeZt!SR3V(`X)KY2axC0;bQJP4-N02G8
0mB02`}YaB7f;Dt65Tx#y;E!o9nKMDJCC@0{DXgh|MLEf>0_{TZLWGcGHM4y(CGp6C}6rT-E^L#i40nv0t3yARQ$2jl#>HQTK(x&S`xVLvl9dwtYE&p
y&)t)8P2REKBJ`Jl%|iIrR@+fO8E2V<4K-)60#!L*DI=pWudd+u|0l~$#vDB<O^z-)y|k)U-s=&9y^~xe{b_1dk!i<hHAGCf3Q=t8^X_zG#JT564=BI
gi~SXE0`C+zQGB}<l`D~Ae~pVUeoyy^i@TclWY7u|D>4`f4p6dCq9t(65YIc>3e`UGm6TZv`_OGP#d*no9a$t`Rt_nt(B#{m32#nu(mL|sKB2#R|Uh6
!ck>B!s<dW<-zTIPvSlP+*2#tHVlb)Iq(Zm&YFqp^7Q6FyKXIN)<{-vy2VJU)~aKr(A6~YG7xc^gvv-rf#;P9&ZTP))g#*iF$K!SF7s<68I3q9wd~q+
J?QsfZnGdcW^Vvy)X>-nI36v!r9RZpV&0<C5NGgNiGJJt>~>$eb3jEDIL99zCthTkX`pnC1ND^dkk>Q_t0t#r-D)%e@KL={g55%8k){_Lv4N=#T(#vG
;{40&oQd{B8KTq?O#=Qc!XZO~kG>N1@98|E4@kOZK}@(?M3`aWt0EwjmCrxiK#F=%0Ui2%PBBgsI#(+zsoBPd5!ddvys)$gBeAy!oVL`|etNT!JZ3e_
V<pOBAb>m}Dw3+Vj@kC^7<T4=;=xt7f4P`OR5<({&f_=tIGTj5plckD%8*HyzsNCn@E3q}3cT1=nqHa?r;7>hhWvVKuGK}(6ZpVkeRNB#?))0GO0I+n
zXVGt<wEMf!&*78KgbR&Q>ZZ#6y3B7ic*lOc5qBfbL+{7(6<=HYzTIA*fPOTyl<a*nL4O<>h=1~WxukNMsr9}NU7xZ0r;Mf>22w#cZ@@_4%MgkO=1~P
Jl{jVP(fVWKmB0^gjE!^fQVot*zn`j!Iy{$GJ!YJ5AnXY?Y_w3R5grfCQ75-ZMryuKo|RWemWVLc(}jG?8X_b|Ls<k+f6iGL{8ED$Fj^~a}XzAr+1>u
ncD+rC+LdOt$e276)Asgl!#Zlq5=ME$Z<PNJRZ%}7ApOq9g3t3xXCsT(j<=)86na}-?5%}{85}eh)zgxH-PAY{NAK+DqYp5B`=!w5^*Na!50SmQBORJ
>-u(OrntC68kJLyXdd%Jv-#+0d&L~&`+~VTa*$fvFMT><omT?nYj<3!1_<$K97k%8PFbG{3ux@b2hUc&Zr$7+IBY2^V?O=%i4V#J#rw-g*R015;zCcs
v?k^88D{tOKaKa&-0U-9HLuFjX`kCP+Qenx2gI{pV8u24uSkFw4&P!CT;2gt$Es#A@jAEG=GFb6#pAkHQ>mR|QB0A^I7a|o7R?PyM=630Sx`<x8@Zsd
BT;VNbE~}l#Mxn|18^ByHB1MG%R7SNod1fKl<&lRUxIDbsBOqAJ8Vx(48--g{Z}Ek-|R8IP$WyqoMvMu3sQ%Wz!@-?C<U2hY3VAW1sQ&G1}fLS%dl_Q
P$9ubxsK|Xm>yI|dR_7I<aNc1wN0vK!QHl-*Ni(10j5oE)5X?j`K6s*h+^*5#{=;U>#m8Q!a@E<(yko(zd8|giJn;N&jrZ0EEp9R-U1040$qyTWkvY#
O8G8PjqhlPcM$)yYU{8rWZM+@EINP^IGM5>AvTTK^7zQIpd*hOSFca5j5qo$!qE75jkReDxY=y<;Shwx?vJ>e5u;6(`mAiA7?Sv9M?>9YpNTgEj7R9M
*qe8)F+MHf<83$ehw5qTlDq(Awj`4l4l?c&jn|$$W$=gp1ChsGK!tV7s~-foQ|mICc$M}ae_49a3mnlvv(+4;N}r8)!-8)joAmj6Qrm@PJYDxk{k-g?
+4&~!d)ot9q9Xo{HVU|~&?@}x{%zbWNm>AdXp*SR5WvfPnz#*_N8$MQ!`jd{)khnMGW+5cv~=l|o7japU{qFa&U=gL9<i&u{RgmM#OT}uQ(gur!z7!Y
FnXm-lM0yKHg^V)3rrHZElc-P_nOR^o|(3dr}{S}sqgCHl4-Jo^c62fguP1pKyba=VPkNO1ZTUPs$-I^sFXSXb33E^()|aMEp+D`BL3|3X&>>mwJz5p
&gGCWD*k*D`YX9$3mZib41(L+45H6cM#XWBA^C3g`55O82D9$i*LnTh%jL+U*wJJ<Xh~~vXbkW4Xg%khdo8gLQ<+?a!zI9WBI+5CN*uzrml)n>;00p(
Ve^u%WIvP)>l<Wum69ZGE^IZjW)u@Sh14KFl6%p~_@J*)5Zq4%%uZJ?(N=Ej#KSqFG$V;!_vKu7MyDCMhz$s0$>8b8H4Dmz14}E%5n`AO2_Ox~z0n*)
HF5D!>$eAwLpfCb;kndwGk8%>V^hu}nqKlM*yDG5yl7!iD?8x_&F0#65-TCwxBM>sMHM?n>w?5-W&1~uFIO^!k+f9gqfEY|4)nu}iv*WXAYvE1(G;s{
UlItOlY2mvx8)DVzVLmM1NTJOIT+mlOfk4;5o3MzMHI@DPRfQ~yAN~z*Z$G&npKGQJXjyZ#l8P|6@p3G)|L;efJYG-@(<)HH|b|Zd1j|s_2BDpuue?E
u<N@kp>TQf^ygReQxq(bxQWb;nylc>_s2juh;qhT@qFuL_-~xtF9NnC{xQQC#YFz43&S4mL%d)X8(j;r(@{7w+6pIz*o;_G;(w!61dA>2*bmPI3`Hp2
wQ_K~?Zq#;-uWdv_dlfYO7|IoWmd-=hzN-{CUs(0_*QG;$*!aEO^n=-Ega1UxP<>#_LvS07ZT2tfT*6!=MF#t(H%w1v2#XlVX;LiZ#?M4miO9>y|uby
ussl-o*W?{^HyI`;=phrMPESSsAdt~7JV<PB7YB0n38-`gIeF`yvmL#(f^(on%^sUbER~rc76+`iaG&sAH;5&U~4p`FA{;o2jeDlZXbf-_aM2Q1WRC(
#0hiA|K9+qu?S)9fsIKh793PP+H1$Oln*1%X(p;#(^$4${VU>CeMv#(6)aiQ?r}=`kQP$c_g=oMRM2fN00;A<YDOx1|7mgic5HP_gr(fTt@~-3kg1QI
5QRiH>35TD^>(RBH(g*!Zpx1jg&a&_#^LFtmD2;}hOsdh@(L)yy~*a(F&F;%9AjcRN#mF@&bXox>H;B`geL<`z7b`C!V@|;3dfR0PgU^~<$<vV{$1yU
nl{!(tEls#>j4PYpy6x7A)(Czl@SrB+YyHmufvv_@Ca>=qhhmISJQXsiT{*La8<%)$*tb*?YWe0nKC*YfxHb1X4wcaZ(&_bCm({ztN5w|fC$2r+tqx2
3-|jaWG2X^k9N<>ObEv7-Yb1?(xI)A>v?b$BzyMK^n2jGP=n+BfCF%$XquE0;duQoSY2TEfE`bc@x(3>JF%8ouz`CwW7*nUD`{frL`LQx=v@UO>AhWj
Vf@D-V4es<dV7U(05=JrIDfIsyPB?$1rXiyn<R%;mBo6$6yrCM5ymf@+iOpvgu~A_9t%*&SISqBJEjrJ$}HFVs~kS6uM1Lis4PhQSn}|%l_aS?Xu%RR
m&XZwXDDX{cFMr&*=A@aqvt~G6JoE#u}E}JP441mCcFEhDg!qWWbroe=teSLly(o<Zx}dZj0^`+g<BcNOp!7r+~*&hP<~iIi59xtTYRciY(v^wz7zKe
?T{ee#b{I(V`{s&R%@TnA+Mz;ghd5Z{%R*Q=@sNTx2R))UYqLK2n3#0)<MRk*9Lte-7=3hABBAqzCHYgC@r<I+Z{V6RoR|EH1*Lbj`W4lUD`VFW?NK<
R4p<pWi`-0ki4z|vOVgk(6jMi&ggBa3p@O;fN8pTpYz^BuyK;9wt{zPWW6-fK~MeDv&=T$4$-5CMGyRZW#p8H_~pPrz)>X=j9CTyO;r-i5l2qyz|_^n
G>rT*5h4m*zj%s$BuI()6?I({7ZZAPLkebr7gT=ar8`F*ApmX6N&l$rk=C11#^td`zddfhvkBvtMHcCn%)$;6O|5&1ZMUcE+7BE+AIHF-JqFgMJ+v^H
7t<ACZlz}ISgb*Dg@}^yWNxYj(+z|09d`t$e7DG=sY=Pb9u)XualH$yzq%wfG#!W^wH`ilY3g?}av6E>gD*y~#@#Y_jiAFs0Nzk+cq;$@h_p`0sYNx&
Bg~5pA$f<S*oc1j<u6Dp5f_#^uS)0MD?<F~!c#S~0;RwWO+!CNGd_n9BA49)LiX0-RI^9u0LZ)wh0?N^+saJBu9a>nay=a26&R2M6+Z2P778-7-d&!z
J8v>^75$6t%MHAkuq#?Em(x$`K(506vcs_5HW$OdrDh!Xu#>(JpHjO44Z)j({DGhx^2A>H9C^RUwZYF@+#x%X$*#dxzlq70+gusve{#CnhA7&yi9`Rw
quk2y7@fqW$E8r5)`$wzl@x7vYGSkK=7oC*AHX2vU%Ay}h8_;*+sy{o&7^4*5tL5-Xg<-xAFP|i+ok2Mh%h`feW!tM%>+y`N5$8{(R>HOzZ+AaZ&e6G
d54G*tIoBk_tv}Oku8+6(I2w?1>YWGnl6;9R#wvGn68f&OI7@I<chl0qn@!PwN2NE;&x#@ABjqsV?!r9IoHxiDD5x9$YSpBM&U}uzvl@(634PG(C-6O
QUDQ-%b%!+f-LaconTn-OPQJfSDSNPicMbmqCfAa{FScQkWP^q%@zM7e7d7qSidfLFN4)FvR~J!zoT)eO?4{bRe)@+R8Xn_I(I5TagmqK9`znFIRivJ
GOsjITnw&&zr<uDs_H~cN$}yh8(FbZwn;cHnRs4WQLT5;Rgq>BL^DH0sUD<efL<LbkRai8NTf26BM&welI3ffsCYN3pFGLipx%db6E*3{MGimc?NYW%
@wH|5D@PQ@TefhS6iX<lorc|#ZOmPp=R5XyK3^WL_MwBUEs{b#jR8LHw>6B%SvK{p@uEW#rT|lW?-e;3FW6jCmQVW?{i+)^S&zRVbW()zeD^AVIO2%t
IU~PECaxf-z5Qs0!^Rk@@}9<H=S1yanlO!(qS{f72v+jw=FO9@pS@k{rc*(Boig&N$E808jYr{jZ_KOYmpOCvU*+&tm*knAm)&4c-4qSzX-b@cH^bwl
9RMWQ?SLJHdXY6=E#Z)1Law(ateI?deW?3$eLIDs+9nr!IeY~MODIa{-+yHq?`Q7Y!?};$?=H_8i)`z}GF`AW0J(!ARjrsPk-IewuU~AAEJv7ikDJuX
(}EamdB;nce5}$Y6*_u?Hp5-z+vak;+fa6XI{<$Qhnjg#=ZPFVE0ACN)cvB4IdiyYLpW*Hc}aF?n+GMVDtAc9$MlU?-#YVyFD<hMB{5T#(LsBtz(y=J
102V7SZxMSj(@L~kQhbj-$CLCiJLqalmg~sWdt`;nFqpPFuaMS7}%P<8-@eE#I%wz9}-ZnP(9byyrb_|r<w-ePfzsWb)VcI^tnKL=B_oAwurBOSczY%
l)2M1dLPJhSCbw`$E$tjKWu{R&_Gm2=v>N&ccI2=JKM!y7{ntZELIRy&OcX{Z7fI7yKZc;OmzcZ#3}k~znGC9{;75lewLGYsf)AwzmJ<^J%t^GiITmc
DWK0JcP+=^Sc99`4H;Ns;%=k5Cu;HRY1#EzTsHwpjv`pM$7fKA9m-EM_4OMXwiZ)#gcAP=9ELncR!LVRI}2ra1y)8}V*c5iE5q3`->7vNn4f^`krLHt
E=1+)I4M31K%Le0BTQ=f5z(}6K6!)lH_|PtOFN$fK+-7v%mi4k{|LZ@0;_?^m-T2Lho3dRtwV~8tS<5-<p#-<Z)p@U-{xmZ)n=gY6Rq2FMHO0b*D=9t
zvxQE@=p2_cF-l!#E>vP#XQiZeQ6rMFpiNVBFY!LY{UBkV8xrDLw@aJP|JhE+T9R=_Ra!y-*kbr5WJ=_vQZes$);-AV<yAZUML_ix5&c|TbmgyFUq=x
qIZ0FBou;%u8njdjUQ2wQxQ20!&Mo#g!NJZuqG~{X+NcT2yz7|n?eUJ$dL&<=C^iTID^JIu*D?U4+dRnCF93<9QK9e5E*?!=3CS|9~1#xXIZktL-Pr^
e<Rs*#G>nR<&FdY$zDch+1D}?_y$Lp2kS4}=aQghH$ucNL%xUGPv_)22k*gM2sGxpC$scMHB%s=CC6A@t%DRracayped<2k99%nV2hPjMiw&AQku6~r
hBH0$N1^jmWU`{!=4~Zj*bi?La1_q#!Og__K6QAUSILun#XS_@R4otB_w=wLjvZ-bU4>JR9IR8IZ_Af$Bueg!bvK&fo-6vrAxHkiCdmrk6g_j&?*+EB
p)VxoL@&1kr#NV=zyMq|$^u~rw~Jjn^QWmqgsC45G&jBHVB!Q?&-h`3U1T!ovKuCF_HyriCly>hQnv6uF_%OABaCH$>8J7jmfPGoXY8DOZXD(S>9M5S
gw?lDr$HdhOZHpDrCNouOzp;)dV}+0))ZGe(5vx*)`IF@&CKVtjQzxhj!S-xn_|JzMcxNXgXrfk*pM3R3@M752?v^9Rh6Wh_-+!Iu!6Z=`#`Jb@)*^P
a7ZRQN6I(?PE4i|tBeIi+pI81z&!|f1x(0i&;Qt9tV_Iv9AoZ<>SrA&?URf4q=v2>UXDFCWls~>Mi#I2w#2wUfVy0nFwnrEt#+NwS1mEu-QXhS_UG1x
e;hd%tLye`7bh0J5}gGIox>6$Ki4I*`42&go>~vJe8Od&4FbHX=0cpalY*@5>BMc;(v+jflIKK_h}PUt#CBLa^X#{DV`0BBO6Ctp+g!8FHSe_@I|!&2
1!&bXfyVLp;mJzgS>awVX$;y|hbBw#P^;8b7E<iW9mPy{XBVG;z6ExCQa^_oX-Qde9jO*9Ay{C!qqSFgkK%hOi*~Pj+)ngY)`}i8turZ{sHJf{jlgZp
*gyQny~D4}&qjbLj9QTM0o*-*x@agFjZa5^*%N7gJXDqnh%4p2#twGq-fW>qIe&=WHmX=%iNNgL(%8lQ!7Qr->nm#92i?<Gk?g-QU}A;kvX~(pdk+P4
j4jR1csBMivL8r1f(31pvrh#Z0yX3T2Er#b6(^1~?WH0L7dKTK6iFeWO#3uu^2e_~OBaS`=h-DVxdy%12KC%O<u&lC{xy-$Ybn&5Cg^@K__~q6*X+b9
qwtnAz0a`W!++v#&&JL$`vs6KKhHJoWW}?)<C7+KvHPzA4o8t-Kci8kVlwDlBy~=pmaof3*yaf-T<s*&+^pH}IEmpCYUdx>#Dl`q^lVb}hWr2q6-?+l
IaFp5&H`Udb4sUqsi&A{UTs9PlaCIGZO01Z!nJJa4KEAH(lKdk0depZUTA)$6_KQDL)9SH3~ZJSf5JXdc?sUIaNvw<<Izn)RAUDK$#9(*k7d$*gq)#N
N*ziq%zBm^+(bg(Fla&QZ1g(&&>_EdsX>3^uRE4nuexFaYs$v)@QZPIV5?$6>9l%nLwKs)3%c7mls7)P!MIgToB)jp5|yy>i-9nV{*x8SH!EOu;5Dh4
?HXb-A@=!#4&=i-^jI*`OJwn8ECQ--#@ZNF#ScMIQQl8Y=2NWp74OHZ0)-ISI$5iT=(8%x{WCWHafU*75=9IEKNEG#poja1CN1yC0r62H_{KjrBE<wZ
vn-{EVzylfz+FLv$=yi+_*^ru_t^-X7AD+V=Hwt(%}&>KDMH^8JyI|c*Eih+{<2pb1?NX__zm{)R5v%h!42Ucvj3KEP|ab&B`FzealFbJYlMilHcW?2
qI4h1XBQ0jzsd~1=G~{?8SH~A0T)es{xvv?cX1ugbUG;UBMlYO>*>v2s(meN(+5$f<Doi&tIwYN6hmp`<M}A}yc+W&G*qK?cEA#~6x{UFee1d&Dl3kq
MrJcSG9_U}*yP95&bP0-5R@v1b9&<Pv&rHtX8uZKHiClyB~jb4_F|H7V$ov${HW_cbq-gI(I_rWGw1)Ul7Ad-vF2U$%nIQSxxXM^onIyBMD7@az$gNl
hM^+<Xlg)VY@4-*4~yQ$XQW`Mi!VF?K3w+?O-98OT!abwxgaD>(WQb_k}qWCqq2JB1ZD9bLp;(2PbFeFUgcHHNVtDmaxEFa%0`RJuI6mtTeWebdjKqN
Q&P<!d&<ie&Yp<Kev8K;y0C2Ng;l!biamulb_QBE)j-aX^;P6&@5;f{Rw0G-Z&QB#DgQ$O9&M>egO>)lNQT0h_u1O6YzcYMBZ9}<kl-!g5ZiDT(5wYN
VBfp+&yLze=G4|z;D5hZQQ!lW{rihH#J-*68WwCVhE?7V?gs=#zez3+E?zmBdosw&(drwuxId%{mZ~|-;^l;q|FDDM;MrD`ctdw5rW=vownsjNaLqp;
Ew7y*&f$7CD)5bUmB#{pMxtc+9|${yv}a$5+nY1y3qxqE)v=~cV^gXtsiX%-wKwlcMWg7to9D~Thtn*sF>%`%XeS3nMLAXJb8=!*D%-LqF4FK`@Y&--
sAu@t&h)d^1D~__1jLiSXNTF8x`7Z{8K)AD65Z5S4W1PYjW^Np=N5dhLZ!U=`#sh9aJe5Mj%YS+AUTXK_*(?G20*GCObUb6ocN{GPm<@*sjF9HOg(H=
HlNC45`h3)5D5)s-)b?N91>_F%fsjD7zi01AT_5A%0}Lxd8P?`fL)X|=#$4q<<Evl{U<)b5w8N)Ri0WIk{IG<{_iE(<)wAoP-CVyALN^q3i}&TewI34
^;POyrnnDjmm4|}tZ|;^9MyMboqG)PY<x3Z1zEmukOdUh?{p7z79~N-3FQZdq%af3CW}CYw<`BZKyY=%1dEU1aoRz1n71@!TR@azsgGIZuERjx)1pGV
EGxr_1Gtn_LVYk5=H|j?%rENE5_5;A@r(xO4KSqzpDXtCbbalZk9=R{Br^DMTRMZZLN_+|ZEMxtpDABaWMjCWd>0*Ab-sRY4U)nqkis=Abjb}?Cp?&I
fTsXwTfit(P0dB~@Yn=<ur~V!+D3v@W$Z3WO?3EbSYFraeOMOiTZ38j8E(>?=f5x=ddH1tWT6A<=GcoEM1u^WF1Fm{7(8-$XSHtOCri11Mo@@SG*wf@
=Dx!>)&)@8e1qv*H^7-d;l6Rx^--xD3BcI?Er$-1^?#BbvA&-VLixx^IScPq(ZMyV&y;4e^}+=~(p@f?J-BDgjmWtwl5jJh6!^1W+olnKqPhASQ7r82
N4JMSr61cRf>yTtsj)SiWTGn2qZZHe?{$)hKj4X5H>AeM*lAy~Uiq43Y!J_b6szO?0TT4u-dqdM>Xz5KSGs@%kQ4FO_;iU3C3v9pYUvY!iOXpzH6@2E
3|-gEngbsO7j#NUZ%a`Vqd?nJ$!C$pW1=6v`8nz4<CvAQn>SRYk3UI;b8as?!;-USv}exY-6I!fdf`ObNTm+WM$q2KceS^O#5cye3(VM%Iv}^nVp@Ql
42@q6Z)6f24pvy08MCysnc-q#{t8J=n69uPQ=Z6vELtI;3tREay7d&wq`W{Th&1gZkzukX*57ETnT?<qLt;J3FK8VPMVsyZFWV$;x%2=F?F3IJ4MdyL
<H4uoE$71F75n*Gh>>?Eos2k^+NmCCtNkGtEZrZoMyA8;>{2Oupw}7MW~`6fyw@o+uxg&k`+}Or-`bA}f2JDi+wBm125z2jZ%Kr@gEPN6zzhAXGXn`T
@!<wyqReJdo(@_U!Z5A)d|xzv$DR^woIo*Zo4n_+BCnTyp>e3;t&L*-PvkWp#YH<S9}O~V8l*G_mX;?a!JB`<Awz|_mw&7M=?~dPBe}q?ZAo=t)o+${
cDbLmQ|tKueeuWg8Y6&9QBU!QK8l*{B>+<zAa{Z4!AIUOB&Ld<WDn?uZa<fQQOGs(D0;v}zg6C%=`8_aFybSL0u0|c`!a5LeC>HyX{YVFg^I!*M(T3M
5g>!x6>W%@W+g0VapPps+3CTsy0Y1)74Z%IpXchEuID9xy#_H`1zTgG#KNzj4>T${;KBVUDU2uSLCJ1a%osN?FLNbIvi=c@8@{RBuVI&OJlH=7O2ZT7
)>=t(Ze*1^-8}mN4M9yohx<=oTXYN+Mp+vWyQ`3Q$cDat{sz~b-2R)6N_?#^jZ08My{9_$4_aX5Ee6hOWG++J1(l^5Am0e~NR)*P_F!XbW_q&TKB2|q
n^AxOL*JJ=oxG#tVkaW}f=+05_D_$#M2k4`Ep1I?yJ$y+Cj<GKUzN2zzTpvY91dNkE(ehL_8&kvIC7$$%!JFQz(OAtEtZs9nBP6Tqa3is>uMzGgC(5}
iv~m!OVr?PD*kJ%5zXLy2Cyx~fWVV<r*Nb!*%Kf22=8vn-&SA2yYEIua@pM+84MQCY9Am;q0q=q;d^n14}gs{w#ffwdnW+lOVBy2&i0=vgL^0`!K~zF
lm!?RWH?@X<JYQMe|5L7dNEZb;F)*`dE_33#qvP?Wtw?aAb~^jg{RMr4XFt?scfdXQejOgPiNDzx%Rl)A8&h+V8?l~L87||w2&x`n-RY{6D%~nGb=fb
y>!crD@WW!(gIO{L9lBV3Nb}x(h))FP{=?fr6UX(`#>rnI*bLW3+8`wg~Mss`zzH!h`751Q(E6V_L#$|>3CmQ`aB*y>kOtZ4>aMcaM~}HwpgZ~#*_;V
o>M`cSkaveqPNLfSazM}yP52j6(sLl<6s*r8Ss(Ho*xP3nmg6?r<?i`2b>}8m?eC}_xXE)SU!Zpk@$Cjo?Fuf{vG@gNMaUx?u~&gHDe|eC-DF^G4FTI
_+^+U7dxr9?yY7cfTNT-&t3N_HOcqEjvqpJ9&p~oel~e)qnwyr#-0WB<0&sk=aVInDt12W+#l*dkO>Kx6Au1ct&j``?$4%d(U#0g9I|M7QsWy(04=Q(
Zi*bJBL0fiuv6_`>sxQ0haJO`^0iTJALgEvdS$6!H^NhNc~_h}<S55(c>k{$BlFjtZLC9%0?t|UWxhC}aFf^5#RN4?*<G~=Wr5*ci3*#s2-GD8Bi{Z_
wkCohY#C)6EM-YmnsoMZsOACDA%9>@qBO)9J8@+}%-*)Unz?Z{UA@k$$D|X_rT%dpvv6!Xe=fEEb@?Raw~L2L<-jibNp}{)E@sJ#C3^xzVII)RCZ<R0
OI#|628>CmPidaa=ePp7%0~kq&ah3^G^ZuqbH~=lVfk%BSU%njYOm=~jI+Q)J=BW2Z8mq!WAuDkgfx5`FwPGOAlFIHb7yT8i`!=XX4wm<(Q`FL<vOxQ
SF;V;Az|yep2p`I!4l3NdCQ|Xq7zFR>8!{z>0CR0LsoGo)>H~aSyongT!%)|N9RLWM^BER^EWdQj<_Y2OqCo6!^-)>qHr4o<F!M9%kxdKK6$+(oDIc{
oQ6MAO&=hZUdZXw;#OTRBc*&mz(@~IB)_Kt!1z4)J)SAgz_zgAw*^Tu>nqR_I}+l`--?!q5rphQxm_Cs;lGb4PS^O~_le1}86hhQG>LZ_T!5eVm`lH?
7@EyhAZ4)cnBwztD{7{AI)Z^8-%13hsKnYOVqR!Qg!;}93}Y$TsLpIDeB(vGF=@H%lmgX63u_M!8;KiNS9xqDhR^^O{kh%i9^PJp!Ez0o=jz=Y5fh~a
2}z`2W7<Sa7P1otq08!GR556eBr6lOd7PYcdA@9z+D}#vGe?q37d@CUCHF8S&VE*?!WnW{tA)RVB@1&jaXn%${UVYEQZ-TqxEspJkLfJ_Q3%gcfdLta
?$-kgN>=0u{f!HscZA*vu|Ak|GVj2&ZgVmj&bQMVZ%EcuJYyhN%~URL0C!`W_rcAbGT)Qq<CaNKq0t;N-yhWY#0k^63vX9xo>Z_oUs*ckXg*G#k%Arg
jsCP53WmJ{&MMRjzLk&BqP{=1Ys<+ZGxJP48J>hqzu}xxzM&QJ3H7H^CIp};3Cn$^H!>w_Q3Aa3u#8mdaAz$2<iF=vapbCUBF85MO`qj-d{`d{a9|E!
{PEvw0Xn%{0vzYs;7`smYyjRKro-GZ5CyxJsJ{wLfMdLOEvd3MjNQIaCKZ7AU9hxDQHa3~%&cRIMR0lrieK0aHI0@?Tf?(lH8xK3{3!OL8(-oT`|6^b
d1u|vF7(9qUox*~R68!Q;@CVp{s3t!NkNNA=*njvo{&BjnD_gU_HYmI#3hEj7}xR;JSkR8S<m9sIM#oeh^62JQ9VTdZJcjgvQ{oeSR*`JXHRes7pRS;
w!0<bR1aFc8XA*>iY3bi=^4hwx@m(W0EPQh4?-hT#)H!Q!{J5o&0N3DfK?%blW7d!hb3mLwT|k_TlGtXggr9;kM%5(!T?wP0m-HIlcU%8^p3P>!e4Pz
lXMgxoJfZ|bBo(X-XTpy5NA^cAbC|nRM8l$UL59hALlpPB>dRr5s;NBWF9M~c?q45pFDakAUxoV{=^&gMsxpoZD*F7%5Y3W*=`|9&SRThFu6isGS1Tn
h_Ak@XmYq`Er^>B*`EZ}kzz6&`ulgmu3C$gug$14G-R|>p~!huJirV&DQwZ9br(PQc?^-<4dxynK&TM3hn@zgU7iQjxo%zvd@Nu|0>*&Q62fEHF1^CF
`e<<H$LbY5@p+cgiA>sqsVD9DSLl162+gm&jlbi_sAo@^)di-|4`)tUzJ`PJ0|XTTC0Y&FIq_5PKQ&`K+xV;4Z7p1!b+q~`+syQ}GDT}7h~&{Dw3;y`
7DusP?WPK1nu{Nh&j~%JW`7}0HrBj6lN8r#D*-8$q)K^AJ5^vdLOsN(ds`$fqCa5L1Blh{cN73vo~9<|fq0I(be6~HGlxb&W(SHTU`Gt%&3^!jV;o%c
`Q^xB#_XCn_F(N0V*p-7s^<m$qpcjph|!HfXu$gprXLZ;a4sua*-wfTioy^kyPy_>T*{0ge%*w>Awf$ssI*ewN-PMojfpV2E(`{t@4$XMMM&b!Ko^H^
BK2`iE0vY61l>4Z^1qx6;5;a&ltK=5m3;A#@{*(rxjC_!sZupW>IyKhnF4F!xj)=YJwjM;sJNXAEw{q1Hx3SGeE9f99WW|67K*Vd<;R(Fp{&p%HP~wC
&oDD>xNwKHu|`hRpnhcyj%OunLur#t7-nWTCqP;8dmy+urj-?M?3fH$tm|_^eH?j!+Uaa;_F!X>SZe)?IhN#bMyB>K-(V=trwhOA4oKD@-)b&mti(aG
`SZh#Xp!7zGGn@<<kX~Wqc9zV>A?p?n--##y&b;MW>>MO?A(Dihz7acm!?%F^m$zLxWrMWE>p1Nxd@ke42H3<sM>gUym8QS?1}TrxY%ST^+3gCB4#>s
2{flz@_ZA)V3#y~IJao&mjzgws}hUXiyz7Xo%016$U;iVyh8$R9AVU^UyOvKYZsNW-V)1?(2Gzq1x@>ghW#lj6yeF?;MQjr;>%|JdanhYY$E^!tb~u~
u(8goO^C$;ER_j;)D{wV9z`7GWwGX@?jSMa>2AD5<@_q)G;pn@$~~WNL$Eg-iMDdv$SeWH-!Dqge4N(>mWm8bc=88SysDrs+BmUw%pO%xQ<=vFvmAE!
T`K9`bBM;2(MRHn&>D<kDEX2{tQW5rQbAL446W)9i-}DOa-d2{L**1=R$r#A^Q~e=1YT+2wHTj0?JKK%XQp_>AQg}erd5GtC;RzxTxIhd>d~vhMyRw}
?5DEh;4IP#dR#}z&|_N~r5ytGM0=y?RhM!Yn0@PJ5m)^`4}7EOKJn_jeW2N1NDzv-p&DSS!jeGXfv{|_E;pm2_v3ZPLd?3a!Vx_mgW!S|EMlrSd#uxk
fb;zjTJo1&fLZd(0isWiF^VNK?|l^aiR36A&>&|)nS27xY!)&sJ=r4NHf5ACy>`ZR2z(z<?v?h6nZOP~!RO}}&da6;llhUtx|#}9S%-2NR!2!FA$>zG
1z3Go+G2o;F;E1}2s6z<!3b){*|CwT#D88g;>1_&9fJE4Rz+WbnI8?Pz0_b!cuPh#{X%?h?QMDKo)e8luImgi!f0j5m)lJ<h+S0LlAj?{+ZgUmFfrmX
>BxLGNYwbcGv~Ct<cSFpwur16STlYOsnmM2PgBsxIuwE$H#bFnkkynHd0pIHmMW4_YVyyW+r-f8B}!tXW|DDm3_^Wc4Q*^ZKoj*i!{+E}du%|qqTvW5
y6Y#~O(a>Y%*jd`cYYcI118Epg~|v<+QTp{`WzAfs<fX-dQ#YfLaGr(3_FTrJO59xyo2o%7qU51GE<CX`A2{gh`Cq_rfQla6L}*eFyLOJRxs{rG&+Ci
<&&1OtWHgss3;?C54u{wOs)td8C<$xHchlWi4>+k`c}(M(Kq)C0pX)Q4?ck3dMbYNWeH*)+~`MDSuIyB#{frTMQl7UN+^6OfqRc*E<GtXbc=u40aPA_
oA!f^Div6Vsi;^ozx%!|W!~AbU1r29)?(Vpye;ue1>Fg9_sKE=@Nh2AHW7SFl|A?!`O1fkz(dg^F$=Vnx{8@zb=<B-8mL{_ga=|M8?%b=>U9S0?c5r}
%yw!wGTeu5Afo3ItJK-pSzK@#7PzR^D9Itp2++)k(KcmG9;ZIqX~eiYqc3aTiRx8^C_<DK96QU{Ol%>6%k6<toX!c-r*QUm>S*gEsZ~QQUkVIIPi?E)
#U0sTjK}+@aOf}<^?PP3*oDnqOsE6gcfakxTH^jCRHr^3o=26+tQ6~u55t(#8?;+5{GQ1Q3t9HU^79{vl@v<6AobvUyaQ5CUk7x_*Vtuy16;qFscm!1
c5VroorMpyO&o<n28}Rmd$C?IM1T9bhKtrJ9Ibqv&Yw`{!!7M-&qem8jxr~~S1S$O*0Qrp6!wE`%2`zR&CAw{K1x%LHD8j?%SL58ZgxWXsjac8G{48f
&eg7kp+5uKrS&zU!2o@6Qh`a6G-yS$Af34ryaB+YDK^aDYyIA*3&4g`bdhBa`Q?`5F8ZRc*o9NeQytC&c8(l`l+2i#z(t0Uzv63vVQNHAS-cy*o+bp0
eH{UnjONr@Vm~8KeaCDYCn>v1%geQImUyBuCf%~2nS&tuma)tZVWj$QO|cLLjniE{;*n!ofje;$k!B-QKaSD$nST3i*Z5@tTy<X2?b8*5q`N{+k*^$2
hne_)eJ0jc8)%>$4K>$5x-n-@>f(1SiugT|DHM+tvzQHthkUk+O&*kr9m};EA0fk>NHuPuHQ%y&_La`!l^W)R7Y;qFie{SJzjU}nU9&L2kC=_N=k0`n
{+$$JTb5^n08^>rQlN2|Dpo$wr(rtEm<IWtm`O@LIb{T;TdRCUVCkqZkKJznecgpJ!=;;moavfN%t^>;mAYW^q49_?304m<LzN?Pv&RB3tgpkaPlUCj
E`u&ZeP2OJYbxHHu$y-bJ<ueauz)L1&tcs4_DzA83AVt&HG=dfOce~hcEC$kye`~os!DtCDM~fd%&9?ajxBG%wkFXz2!7O-{&BYAOa!Y-2$f4cyRRm_
f+1lgxQTqyy^+3jLWK#29zXftN6AbrT~>OseflxZ4ipc870Fpu3Ja{sAMAP&htsDIKeOGT?vFO^xqMZRCkdm3n(!`G<Ahk01#X3e6^j0;V?^nT+32IP
c@^TSiI?10oV58pD~he>5M@s8KkXiIHj=fKqe3;G9R;EFa9rb5t(~7NnCqN7Y0yppM|_;vtyE<d00ES?0+s$ViDDbRvBYQl0ssI200dcD
"""),
}


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
