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
{Wp48S^xk9=GL@E0stWa8~^|S5YJf5?Ee&)fL#E8@B6?0qp@D)_&>6$CRO-oa6xbt4~_jEIAU9QxPWkgT3A&j!g6fU3uPFt%tqb*QQ0QnQ0f#ok7STz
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
R|DogNwh|{tlbm8`oh$%=?b3aYIWw|Z4Kvw;_h3yDPKJYFSU>IDOHG`oY)e2=%%P=k$k^NBwkE-t!kaDXb)6+61M6@X2z-M(BJ(8C73?TF<q_6_@-Dh
?|=uUTeL8eDcP(P1_A_@F3e2tf@@*3{zeS4Hl5NMrXCa=oxeRJ+*gXK>Ie@Z4^&Fjd$?Dk&i(m-Z>~3I{I<f0p(ihD95chXqf|0U%Ccp*zayYqW7;>L
OR@Krh^UK5X^BO`?-5pYJ!nC`lCRrXpAFqiyyNxCaOrF~INqZQb4fB8{lE;L#g1kWJ4}Siw9F_=5o~NXPCk@x{@q@SG3X-NG=|R}`nxGCTY#ow7}hSO
WsKSdCm4JHARkOzu42-_g?=O`+uEtHhd=0-q$4Lc$me#>Xx+^)UkNN8uZdw#ZyIDgUPSTY3U_wUPPo5&AAo-Kx(7I`jm+rum~zE0)&V7?SxY)aH@&cz
?(?9e7S2JHo=z7U7qN7hVuUkK>>e}?01->GG%;uDCuO9u+&m2{FQVh1<c*zFaVwY&J_t;K33V!%>k=lCV8KzT&vM!^*)1JK7Os^_Jq}qbL$hinfoj9v
>sGEu^xRe!@C05zvkO}%|HW|fWo^a3E<2jteNGALVL|kzar;>nwGs1Mycst>V64%I2tX=pJc(vkgQ)AXFj3_k&s$Rn^_n|Hx?jx@tu?J30bl4b3L8mx
1j<oyj^JfRFnw6iX$!YQ2}2MsBC%)3;$r#$9oCOPio^~!>rHUnF8i>*Oj`e~tyI0vYi8x+`Z}QVoBvTZXh`2G4KvGU^LVtw&WXm74Q$$TBRS1JgfbRI
vs%lJO3vc3=#H7Bk@tMZpKeN9lrkM^#w;$WL2nJ6bwOp?%+jKJ78n*#vhor{`tQ*V1iQDsV)Y-(eN{Q~Cz!bnqR!ohymgv`qrH>Rh8^j!?4hL7^98Z-
xcMcDNZVp?UfWWYrPgDVA9ahw!bo#IWe_HF5-{~0Y7Xm^kPI7}!|f43%d=3&S$yf(5R{+C#eQkW=TV&EA(a5Y1=DeQLD8*%JlA-8m$*?f2?8{GmsuZF
E5n?W1Ne?!&uZcVk65`cNI>^+<c8M!z)c0WY~`fi$vn@3r|%(_v_z4`=sRiOiO`&TEOBlS&|q%{6BIqN;Yj(HF+;Eyo|0unO0k8WWb(e3tThA`GaKc-
+HZY!7GFMmyP3*#P?Q+%gnT`5fSsh`LegOfJs^lDb6JD6;$s&@M`p>`VY#<&O!IsKgYHbk@|o>2htp~Ok&<JL6T@NQoysuwmecN>SYZM*EiqAD)E^4N
si9z<OThzqIOLP?dDl?+7`Eaz-RB9!Rw^(hkKe}ZX=CpcM^y5JAQ&h=G1#m+YuKy+i$S`Jb(HD_>y@gr%##gTGiMGb_x;6Oh6#lo9V|<%@(o<iBJu-N
YC$gLIen`cc~KZ4T(I;*vOf}h7$cwQ-%9S{Bks%DC|<YLEDUAI`T5W36jblYlSyMF5B*Uk`HK$oLcujx@*G0CdAPfx(_uVtT9<m;ol2FofnzJA6C^!n
k*aY6ecP6%vj!M|9lL1QszIwq;hLZ)7ilkBy&K(Gs3+cg5|qT>a1>K79Jc1I{n5*V;g-EBltk^?F-VgxClEOUGdA^%Ytx=!A!W52ESSUovG3+ul-rdR
!f;vg<Xi!H7x|}ba724@V(xaFvjE_0OLMs)eQ>0><rUGJ<-OTBb(+<^rj2fUZ2Hdc8z1G_Dm1)?p5s@3YxL$iqf0Q5Ta5pE{4vyI8zC0e2$~r<OI$43
usHepiJI!l^6r}e(1A@V<l@GZ3+*(_vH#8p8&sb~tmy#xpsi|$7?mA3X+w9ohyB$}lN&Yf-)1c3_mZ8tF`x=kthb~m@97`yQ0D@Sqn9UMxeyRFGc>?m
?)KYYVdbFmtgBCVyuJc=38r05unFC4_<N5D{+=<)-PE@9crdws2tZ^27G<)3W9`cD!1`YM#~tA!z1Z=z_m6-I^kiTR>BQOsvIZ^~HeVuJlzQn!qS&>r
#lA_!{a>|t;_3_num3dVwlshMpkk$w{y7zTX(D4~uqJhNfFW;9vA7kl-A>A2twww(buDn#LsbAtE$RIs9}=7I+51A>UFkW20T?Ozl{-5^pL<o&0f@nX
w`%|#q5lavxbMG>*MHo9OWp`%Jzzmg115Im0_jE~bU@R+khN)^=OG5wAVz>TmizH&aBWsQpg4y<tP2{o1N$cHOV1xz*lYuvhdmC2^xtE)Yd(s0qx$XU
ul@Y|ebffSt7n2YU=cRb@l9lhF_{5-&eS~$ZxpfwASh?vt+^qjCa_kT$bhf)0uo1MQe*wR{f)1SA=Tym6Uw{-A<!3gVVM3l9>;XR;Y^SW0p~<PxckDR
YXoBr1iaEEl+6ZjBa-b`A9)uLK*$9_3+WXUvPJW~)+VxN*UrMc4Zf`pvpfGhVeh##q?$8StK%jW{2ZWb(aIW?2-_JpJ3RRBup3$c%94Dy7e3=O)mR-Q
TJw~g{B#99zuf;-64V(VT+;MA?ZI_t%2vQeLB#HF>po~fR@ofV@dIruKoZ+=y4xB$i-9AZ)$?=vF;2JtO&a%&E*M3L)kw}8J_0>kpT4TIJ4AyeI5T~&
Fb$kxc+7!!zR9J!r$okCH^n*eZ>~rkYaOrSvQ6wMM$KJLQAq=@gLR81WAw#jbn9RAn7WcTb!BwOhckE21_L>9*XFrMI1l<+p*l_D(4bxxN^%-O!r7Ec
2%e7t9WD`k6$;UVI{9}itwcA-VF)b51wnT%dY-{SExT3iQHPKrm1MB>R_o>iX5x-j`*)s|Y)kVk444cgku+=h{k;>-Xgn)`jW<#ySp+raP(?I4k_5X3
cDI5gL`m~`j}Ur94ocZeic2+Hw~I}7-@U5rMvi{0I{U+?5v3X)Gg#Q;>h@M|RxMF^!F1k}jn`t-QiFTIn6Uq!FZSZ@WKT}d^P_Dp+%IoA&hBa;$ptga
^Y2^m`Iyb1_9>DO85p4r;bg$iO{In`^1wh2RX|-SyH`I`6FpJ7klgEN-nyL&KiC*K+88lML<=zq>hD*SoG|~>r2&WV=e_g^NM$2%DS53eB15eq7~?ZR
UNWnyjXa$`i_Z(Zbui-FaqAVbMz5;8WIp>(b#d;{J+caOHZRpR(u&jYE1K0B3yoMa*Pi3@&0be?NCz|3LPxcVkXV>7{+lU-G*%Lko_Q&7N+~!Av)h}u
GcSyU**x<oF4oQu+RSw^xiwAoNP(nxV3jbGd>N4dzRHoyM0iXtXSD>+%cm9NF!`d+HfAm~SV1&S330|%X*Sx7=W(9gu&oodq>8!SZr0KO5MwVMkhkEJ
dU4o(z3o}x6Xo8gS&!mg(4-qug!a(M%yAeB;#%F%!5UMRX<%aUTwjnakw)b>h+!(5VfP@BG}!|Ebd`ij<lifSkn(A;j!xICLn3y-07FtJKMIwH51G8m
5Y>fZ41<iQE^##U_1^qDnUCPs{`pyRzKd0cV;1C+1OQmOM{alYeofuUyIcf_m@~_g7F5XC!2$*<3J$(+4M9e~a8aZxj^|*jOTh2V+%&;{kuShI`!HSU
pVUHLB*2ziq5^X}T46g%(!My>r_+ODGlx$rPEE*4K*Tu-%peEh3t4MRt_0*FrRD%bvwB~a_g@8Y{X4+%i=@C#D-IDtEk~jP6fNP7G$R^!8%!nLn$_L%
$HRrw0iRdGxrU0Kahyd{>oA}_tixvWt#gF^MS~SIBA+V}zI!q>J_V?TdvL@K(LTrLNHiUy^TDAUF2Xu7@5xGFoQ|UBMX&AKi)Mcwr0JbD1j{IQh^_IS
q8pK@X~##IZ=#!5W<<MSDM*j7c&mzI;AS~(+U-yfMV)VlQ2XaGGk|g<qaMm9z(3H@Tr|?H9}q@W!ZS7milr^E`|9qQWg~4(4xuX8<0ptRd>$tfBmDv3
hFwAr3~UY=4ilWZRyv~LCYIS1+6RH&R~0%Tm^Lh>B6xfmjdMS4rZR-QgcZ;fpQHmsgDBwV@`McQ-@F{Z19OE)xJXyYz)B&mv3B-LbM^LdZkY%3*%*(6
?V90IVBSHYD9Wpt21}Bx#Jg?4X~@K42YkDtG0;Klh;97{$V-b-PY)NDgm=-I%9NTk8KJ-2E1M!ke;C?tlKT%g-~JYjbNA(f14}$Rq|}#&D`=6Fo}+n5
?!s7Lx`!T2?M*S1_Xvim5Siet0c7Hn;eEHKZhZ1)3?26evy#XI{q}rng9v&?AG7ldchH4QbnwM+tmCK$hxs6qzZYZtX!#?yO^pFzx=}|9*{!Z}ZOLz(
E{u&1&^Azp4Ddh4I2w47QN5PVzhZTpp9hrl1BspzA{i<GYby(n=~jUqkRlwtv2$;j|L9aAm5PUSj<CYbboV9Xo=u=bU7U{OSM5We?^UIHVwn7QqEN|C
mGEux?zf`OA!<cg7cMZtXoPrvb0oRtbl1%-e?GbjYn7V=WlDtp4q(FoUJMJ+rA!FW-n9tXC<z%YBWz#uPe0fO_et|T7CF->IE=@0^G;nZ8r@1povyza
NKZit6%hURI!TI8z(?N0b0l++hvkZPKrsLj3pW@6NlMl<0?fe>W))`kOfRg6<kE|T9#ueB#{*;DVM{tdv5N>cDztH@j;9>~$eBT&%u~*s<*eKe)!5Wd
5yx!9c?C-G(|<#GxE?G<wlKZuMkCV-B?MGtQxP?LKt(B$IwT8!oJ@O3-kLp`^4>7}W7ji673)Dd{p}AZztA1&XWe7(bYLep!#@|2lj`a@PFj*j_qWb_
v~I>(I1eVYS*>#I9U@TV(PM+kiu1c@vTKETYx35M=5DOrcQViU_sd?#!qIUK#PP1|#Xx0eiMNJl>$=+ulJIO0oi^|A2Up?k3%GM#5k2}Pei2kS!4V;I
^buiqH@0z=zPL<&aa>}483kk*!0e4)gNHBvf1J!k2o9fOy1a$3D)<|$%rytB$|#$PGFORoJ?Li7Q9#%q;ucncrF?OS_qRgPY>UEuxj4=X!Vu6@PfS5#
k%Ae?{eN;yd{s*>qV@}*U!S_xszzpg0#0zdfr27O<Wxf3Eh_LEMY~hVHcNYdY)u`XB9~u&k>1P>yH3n3Hs7J^MnUhewmvG+{0SNDdX0laN2Pzf7?Iw3
Ej%&$>g!w~4LQJ|2}K5U?yi=1ghUzVP|xqIbsxVy9?3-l-(N;;%ibiL_p$1q04f_tu>W^d>#^jEzYzDG7av&9?j`JpT!qBE!9B<0LQq73aKOTRLLtab
{uxZzHakso%V0*#^oE6MkOVxT3eEZ!9u4<6bq%yBuzk<nD1VN-P|&gXZ7+6N>+$Wq<TEG~AXm)&MHp0Xsi5_Z`TLhqr!M#Y)up@&fNTM+_8?%}vi$|m
IQ$(|2O5AUZuQ3-x>ktAQibSJ-$Rzl17wtUzn3<gGllx{Cl`!|e*GPwfr65CD#I-{s$DD-35dIEN?>uJtkvuv(49fE8NX9s%V{OPQ5*BrGg!kbg?dB%
bvd~UJ|bh!Ow{0=(RCuNLGEN*Chxn`h%k0W4Z_UB$X@64N|Y!q_alCr20P86pVu|hWj{_uUB#y#Fry~1wDrlymTMDEF6998#c*8K+Yov`fFT8VinY}1
oB3>eP+M|SQ-1O?6!eh45xKtb&l-GnvzaskThz!iW-4+K^rhh{$e{`p$QBW#Z0)g1*%pJ5dOESpQa&g2_=;AfWt5REAQ$D54zg*(L)&${ssU57e2mca
j`6|o=aJ&jw@o7F&@>XF`lrwFzd;;5dt}bHusLckdNQ%M=7ke@n#P3J*Jp4or(S5Dbt9j`{b+oKr>8>i+oBzOy_foWrZ0CR*aDE_avp4&Ndk}oLlc0O
Mf&Q6WwC|5fBQ2@fdKpzw?T{8br){At7XAuln;YM!Pl82bWZ;Mi$<VEOqnU-!%VGkGWAUay8xM3D=Ggyj9s$}Ya!Mh$@aE_^W${?V$KZZJ=^5>_i8@_
G>H=s53y%;>?%?fA9bkb&^%fXMom#*ie1Gb3OtFcUN|{_g~aMH4E`tkBDOr@2;qjWm?$uWPWvbbz3N=0qFH@S`WL_2D`g$T_sXtD3P#6^LOWdmgc>Se
rYw7<3tthD1ym+7OiBk;fMiNe2%Y{^X`BzR+j5epHoR^|RES*~MyrrD9m|RhHO~yeX&TN2MW~^$(n*HsJv#zh5Vq-Y?ExKOA7P)*^k`CFfd+%`-%wd3
w^9&u(3drQnXiP(ChRjHPpVRaBFu-7x*AOL{}Xa}G)ZFh>d2%?q3PbwW=Reh)fn(C%5waJSk^RE*Wx2@xCMwnSCd~sYo1s{j8UkqS^9%Z!^UkD#(8}@
u%nZvD*p$yZwQ(phn!ti-JY#LKHnM@E%R^Ro?_3BC0k%|P#ht|d&cb{g+rH_*0~K1z7Hh{$D)7W*{BbgE<Ojm3v}~d=}LIZc024O|MBo53V7iZTF%Ih
_th9y;x(4tdUdH#pe8BK(ugF@^K;%u3+Zp{!${D30FDdQjsK^FL?)j|IhdGrYWPyQm9G!dh&E%&$osl}1f9AgSx!D?IR!<i4eC0Tmjz-Ms7Z6x6e0zl
yRvDuIDyeH=%Bsc{7pME*pQ6Z9Std8EBs^LGGQuMp-x2D8pAOGu=RlB>$!^6rL7{F5qd8qai<(JB7;UuCi9x4+`(hoNfF?#<m)95wN9(_LJsd$)yXpx
7YtTyk-H&CV+7^()s2<F-QNO|oTq0bc=%myY5#pirdWG^>!~>Wo{dk``o%bDP`dOR6|?A;@wf44m~BUmIEn!#k(xZWebAt@a;`7`Fb(*|euF*#R}dZN
p`zE@l>7`mPxRSHFER+_ds@_~lJIRuDXVtpRW`y>EQKCp3tX$@EDiA36sc$Vpf{NWah@DQZqJHsPr@Px<pbyDKchRdv{#?$fJxBC<Soae(LisGG`gRs
!SY+xiUvoB{|vOxk&2ohwqQ$h4-l{lZp#>gk~kqo`0;n1HKGsw_JQZk=3mR!CgmYmPZfJSU=jHJz|;P;{e7($P_p;dhgk9sRLMcn&8}SB`9o2$Wa%72
(bkMQ`A+&T4wCv;-c{b)Oq5I!Ntl9w4)0OSCV3v|c848yw;d5zQ(g)RI_<XYsQskN0MyYM`~J2!CPT{9pNY1^wNro8k*_xrbB{>?@Q9La9C_CsyFacc
qYXH>qTHt1;yvsZfPbT94UnM(|DQDXJ+T@rGuHxM>ZB34$+PELT5nlElEG}{&Tw@viBYi1<4wb|O1S*A>(FBN=q9ew^Uy;)os$!nItshpO7TO+aensK
=B1kfiMI$lOJCiX)?;TN9p?W;R0xCSn{v<wWz6B!CvfcbPHR>%`&x@+q2|zxU_l?pd{&96h2NACr73V`$_mQ2G(AH#4tb^{!Qf151_e!6NL3u<NvWs>
vX<GM4_@yhx2Xl@75`LDq83LUb^S1oVhmctD<o`OhZ%YFgN(fx_y229d`^+0DzPR(LwYv!JGM<T;PEe`xe1%=c;D6$%cb8^hqB(CW<#VbPr<Xok01_s
SY2qnU`V&lUSmrVmiew2x1&qLS!FT?tpn;PYc7kfFj5-6&#IVmeN&415JccB(E+7nv^P1#Nu0UwbO&)Pv_0{ZtNLE2DU==gcL5DawGekIjgr{QzGSRO
c3yLACA+&?v$JpVR*kN??}pm%dxq?KeMxS%(P{|A?Tc3!Gh}jbt<tTBy~JVt!g9?auYWo}FJgSuP5#c*gx2pybDzH$Ka74Le0891vQV_hN}S%V0B?`>
sup>bLJ#4ujJELyeDb?yyOtC4*c<&sdac`pSQ!_@9YislE8S5e3PNQUs{rAMlzP~NTz*zc66G|O=@$h-SvlSh!^Pi}%U*Uk$%*E%X*?+tGt__8%mDQ)
ItRwniesdw2k&5hx6dy5fI$^k*7+e9rEgEq7A2(U3_4_mA92AzsVQ!L@_A1=yqx!nPU6D9;>nI~@JNPidG-3tj9wvkhcnDB?2aR1j_1IIGL3KJkKQgU
KjTC}fZ>&uTy%SI;G~nKT4Hz)NB^`&vz9|=4o5ZdC8cFVStOABKob{N0|@>GM!GKBJ!7%=4n_t5g~EG@cWV2xDLqPr=l~Z>fv!Q4^7Xx@R|oWK%+Mu{
P+$*jtDP+eJa_mV_8)BFhhKiy<0SU$J;$*}8&ZAueaY<a-NKGk*|HG!{YetnjnSTQKEs|?Gt~fFmI7V97V(xDDO`8B3QG$vA|GTg!=7?!pVrRmRcwM<
G<4hQH?smWx82okbVOf_L4a{K)nR8q^dbu#LSDy*&^?+K%Iu9}60c9rJ{om26?{6JkT&*WuQ%6vW~e_QRZrYk@B7eV?xe-ZM}6gf2l9+b)^ot}#B3e^
$7iTvwjw!`#U9wQu-(V-U?#4AGk6;BEMN)C^uLM&xK+4!%{@t-!+-$qeT2e#nGHK-+<3G9op`jn3A@ig<x{FK6v}hQy@u!0cP}?;NYtBy_LcLwZR<yA
HYv^l`O5LIIeMhkm2U~X{ze210=<CQjwSXLPz&qIPCt^{c$gHSqw84ocyj--NVhdQtZ^Yt`+GTK>p8Fp)@2)+ZIYv*Ts!c=8^oi`6kNwB5;PfywHQ;q
UmKwcx+{eMCx~v4UFzSu1nj8&H~sJH-)U(xELl!tl&a3;SDVvCQ$0HB?@XX}$Euc`bZC$T)J<Hs5ffseLH_guOYS|UyVI<j94K>SE;I2oYGE@PoTUrH
DeED4*vy?G&MMg0N7B;lp7-x2H)g~JfQqs|Yz2P|LVu=vO<I+A!Dv5mTSl8OFr|Ii#*E00z36%6L;SBZTk4MWHYdwljoW_9Y;dBa1s3$>HeRm1>V{Q}
k%%?C_gdEA|L^pN%o$#@-CZQePwd1M-Kw(PaO2~9pyP~4>biy=G4i9qX00<^{;YViolMeHwH=4`zc@Mzv*#OF&V6Y^ZFD;*6R-fCo;d(2X_vDJ=`z}f
)P<cj7-b3?hhjcm0tIPJ?cv0DtE(TCRlR`H>It?`g4XYufd-M<5W504K<Lz{-H2D(5-RylpmX<Ze?ML7kpS_sbrsDReKJW(>SxZ36!ptPCREVCydJ2&
EBlS4{8y(y!dg2GR%tWaguz~npA*)}UokFRPNX`~r;){8v>5T=s@>m;aiOvyD2pb#pN#B#0&iF#l;Z@?%JJ0Fv}`jqH~zXw;st)y*(S}e`J9pRE@rTL
2qUK4`<Eh9;DT>%`-YiV^X&g7xq+k@vKF{=qmYpdy}r)K?^{fW<|Uj+XZoN``50IjSla0)Mq$1|xS;uLk|}Ow3Tug&n{Ez~Ty_&I_>#Cy!uKbeaxuYF
v7N3uHvnC_cC>e)#5K30%0a<|lSsjmUn)1LXr}xwHS36vR<9tvE;HajUaONjGUjV_lXAN<?Nc=xQk&EDRaf5)o+%y@n0}h$vMDKUGvo14yZ6k@s>Jvl
eTTmT>~N!)v-BO<vFtult5o;kew!BSe|_VBtcJAJ={$Iu@FCG}7MnL48SeB+d88Z~C<7Sb+#9mxe0RX9-Xw}ZY|ciH1+75CvyVAwcB0gV2+iqGy^K6m
DB&$nqWIMUJVC5?QJm3XQ=2FUC8)F~^SfyUA#KN#I9`C~<=!cB14N!*D-xmg!O`U}89r2L@kKcpb32xG2jUhTDNY7M(fhh@0j|z=p^X#4+b}lOame|N
7z-eQ@9CV`o;ybrWsUO!4hB{oSQ?0i4!fs#eNbIo!dndM=i~9Cz>cf36D!u2U|%a!3)y<Tw06DhLOojIPF%y8ZWix7ad7S7qjJ~EpiQ9C!{iz6SaiOp
+x<q9@`)Tp$fN8fkF^E<7aZk8Eh{lg11#y0BVaHGtdJy<WG4IOhuazP1Ar`2!;}Y5Q6M>E<hDEm^d%S-nIy}rpK+;d2La@Bm}H^{Ax7!dZ&w@Ox20(l
hiec+JfpiF;%Q?#NvHL`Evwja^Yjwpe~NWq<`5gRDtC`fT^-!y6s|r$E$i+ku+ke1nSZ~C8v$;Xt7j+8<^jby<Igo}?%O^<qX@J}bg~EkKC|<8*&)hp
{mtG(oDy6^fo@)hU#VpC_1;;A_`z0Qo8MgFFY~c2@Ul<H`<U=xUcpYUcvR6^c6xuBn(kz@^7@X=$t>>!P>Jf-O*Y#8L6A`&*!(*(0L{@*pgcwXnFR|i
s?P*@Bmd8mXm4BSQMC%me6$_sW+JjK{Sm=8OQhYzuRu|XO&c?O8!@3#RT8~P#hx(u{ZMXUaMk@Hfr(~C0BR;PYw?ker9TDQgBa`Dt6!*n>|FsTFGPsI
kGGuPrqe%Je6yI&FdI30?YXf{8N7RP6l1Bmvi|<B6Qp56b$TlZ9l~X!4$MvWr=2AF^qHWXIT^>KhZivSCI`8;wv1-^dk!woj!hIL<Omj|nhslfU~nyP
ryeS#G#^E9el*cx)3vR|>>2+3h>o2)9xnSMSNz*BTu|+ig!?=(LE2*5IfeyHTI7VCT$ETlHdS>qE0XEAarOQq_L=rQK(sE(Wo{Fyf|y!74945Xu(XcZ
rc0PmN~E3h`HY+E*YhGWZKUZ-gx5ppA5zanBLj%At9}{mL5_8+SVRe!-F-|`I2navn)E!*sKQvGgc?wnD`ntu@Tj6RUqnkmqmSf8J{r7Enk`m5{s?j$
3Q_WQjCT11c~8*Kw_`3g>+EOCEp`lnnO2-1rWQ!FsYX%I4jJ4$-{qvEw(}`&LrT|(h<DOCJm^epyXW@h@OQ57iL|v*A#9h7dN9+#EoF|9x5{*goOF7w
5vR~FGgLgS+5-52+&3Nf94C)EMt*C&t&^};mrPlUc9J>FR5?mPSN1n@yeBCz&N&9M;Mm?Nz0CSfoM3e7C#e`992rrFT1Ep<f_pOHiZb(ZRlIj{e&8=Q
j7B9}YZAN)F%5p;Y{B6nKT=jcUxxSmCx}>`@`*wt>bgX>4`u+?g8juwmk7pw<;k(N8NvT$O$QzJi9TQT_}r@_HK~vu6q2vx=N>pbcg`P7DrF3xw^HK&
`BI)N;RU+!4?-9b&At6h9vNvm@LCZ{g^lWsjXkvtD6}*aZ0;QcI|x(n3A=oLn8bA*Z2K@R>r2DJU9Z~M(*rG|`+qVS2K4$|3AvX>(QbPsRk?<}EXPw2
xcKDyjlK$0i{p4{wj=ODulOv$pYf;sYe5@7Yq!KeM<Vo7wf#><HZIbnfV+E7Fw=MfJ*(dCpa5iE>QZLJhy7SR!k_-PcA)W9>d>q_>Wr_hvvF_-dL{pz
1xpm{4Y#G~BUnRD5>a+~2Y|v9`r8+spbo{k;An3al&x&e%f}h(|9%;fn@~T(Z*Aiba;h<QuJ>Q$peklokNLzuyY8Cfbc7eLRl_|NhZhy#aKY$o#ki=k
tb=jBxxC9IaebUc-W)$Z>3rP*jc7+5^-#V`JbesC3J?}L%;^;+ua1TE@ewy7tR0%?nA5bEyRaG8_b9)t@|mQaI&o$CAaojfZt05=AJxB=@f-K^aIlyC
653=}YJ<@OK~T^@I%qP&$s8F43+);Q{`mg6u8$VcdvjGXKm8yaiFby4i4(}o)FkSbPol9L@i1zRg=Q_MJJN2c*Yu==lZk`MAqj|>ay1w8%i@o+Oz@Y~
pxR6Lb4Xa)3(}@PzOi>n(6iuj&j+v6kB>^CesJ#4rAz2U3|@rv4=d`Sfa2Gf->BX@ml2G*(QyH4C8}vr*S=AI1s5Q=ijzbs$5*jH650D@xZX|KD288x
LNi|{?>uxTkZgT2dKl_-Kz~SVGSt6UNV*L(27$~F3xUcu{3z+lLK)fsF$v{wbdmRmGnF3VS_M4GV-hP=Vj_RGV@lQ^g{?~Wax8Ll{v1!=6|a~W=V1~(
8wN55P2-u&R7P42(*PDUq{Bm(x6%8IA7h(j!4UXt0f!z<0JgDVc8X0~D|KMnKlN$qULStt#hm#-A^P}|SgqNSJ23y1G2<UhsO}kNc?EPH8h1-uWYd-g
rSyKX@>_`!C)>(bUkCbAEy8k|<GtnT+<R2l<UiMa?xHH8Ji<|5ERX;TI!AfZF<9<A{dQA5FNYzYN<Q_irRC`ORA@Wd^N)NBgtOE@3iD5!Fa<M6wSK(N
sdZc;yUqD0$0)Na`y`Uj+J(<8*m_nlX$BubNw=(zYol@N39v)SvCG`WVL2gG&I8YqaycCn<`<Ldt2@kl)bMlJhU*SUa2Jc+%5aa8G`4mjQpk7}iT}fF
bKK^x)gI@ecmT0l;|t<a)*yd_!Gln}miM6y{BALrlcH71ki5F67~yh)t#BC!qU}v)XKwJ9GvDWGvkF9kfptY3%>*TLx7=+#9P%v5YALlfYUr;Dd3#i9
5~wgm`BoA*0Zt1yEjRN&u<+$<KAE^c{x_jgUbLnNh(j>fu<+{-L5)3;C;#UV+>_So;hVVga?5+29t8gK=P6CZ2F06`+qc+*P41PA<R)fc*_$WkbW}!$
%qcArZDwQ*TAk;0|4B%Q(=pC}N=WE~bU_iE$3H2E)I~pA)Euc^xpe1%f?me02(Ui&vmQ}z6VEU}`Ybx=RDJZ&2|ze1Ao_r^8)!X-cH|4}{{hRfY-$c0
uNIPtZ(tSX3@8Oy5!Wslj1i!jV3lPK7Guxqj}<7B^;n3RIzxTKZktkLU!H)&Ug6+C8A;mCTj1P+xAm&el^P;h{+##lS9dtb!a;wSHwYzFd(}Uadn@s)
vII4pP%!Z<OP)?K11_mCBHwxZN-o-+fzkh;I?UIw>OIx-Jt8{BLXO#D9XC6nc&T-#LeI~#PN{qqMZ=6_2!DtV0zz#^R}Ofn0l?3hNaWCbdQ57%E3e1&
5VS7Yi!i#GtEQk3Zrsl+AZq>HuuZ4Z5{7Xb$#VwJHB|~!|AoTR)mSkn%O4=&-ow)Rc4-wDw~3&f^QR(Q6>RLh&;^)Iq=>eJK@zWHFW3Ge#+5^xhCQ2}
9GJ0}tvGY!A&<E#uA0VEJR>)HaAa!U8=;lB=S((tJ$S(_r@wwzsmhuMEAFH44I%xNK=#U`4}lt47njPOwzr5DcM3x5xwK(!-?NUs3W+?yn;i1ZD#>8L
m7L`GHuD<<d=14;K~j=XcvIn+1QuY68F~s?dYbpvK;N_7#(?3ynRNxss=`>2Mp(%4(bsT?Xtq(tt0!zyC-wyO`$c~;zEl`b=t)F*I{~wtFMkB)L`eUK
c9pOEHZv8&qpxvEWd&C_J5Krf_SsUIDHH2*@IJaXN6NA+jtEj@3++LK$XYA`ekH?6&{?^dZ0yF9o}A#HEGId5u5IsIBx=|wXqB4)D1=%1wvpN#p3~jF
o3~yPXH>i~STW+PmU08woCo5qUo@RGRU1&^N%0W~l7i5M+`c&tglPfB(M-ays-U;$%!%JP!S~($5Y<r$L{pB&5M@80d}$AGZ?f_8QP7t;51IpHiRzz<
kVI@=+A7^BWeTaX@-lL~_4N`g$vZEAy_Af%D9(EpS>zpLE?kgW`b_r{0-;DVkqJ8Fm}Obg4#)hab^0t0dC4tr=JS%G-x08hC`^3==*W9eV?v^%{nfq=
BNkj5>TUU~l>iL$5q!JBZ$__azR@GLmbICwUQO{=u;^9)p)F)doQ62^7~;qvL=Fhn=S}57oO#*Rd@i(@B{@DZ>HO}+!lto=%@~nB{%uNR3ZAOUiW9zH
+?}!Lv)U`I39x{US^C)YSUb(M+pk%LOY-uBy)zXGA8`!S&_d)D2G{(Rh?_$iY4tTCd~-pbw>eTDB3gJf^xIr#U4(VHfdTGKvynd`qxhYEYFxaYX{EHe
4&i-s4U^j(=J1}5_-vU&4i0Y>CfY!#hXD3)_fr^Q9NIT86*ub;v2KW$glo|oTRO1U0H2)=5$pE5|0m&cqiGYnZKm6{8uf;fSRGGFR}DiV$PGN_GJVHa
H?K4!j(Jl>un3t5XxA8T?m{;ag6g8IO}e^9Hksd%JZ|CZc@5*y%oyx$Ao>Kiobs<l`tB0mf26cmqFhw{{vwegqM~Zc0gx?~M?Bnn|Gs=TX8iuAnrJeV
%|6{J+s^T$eyx(OtSVem0@6kC>*tOj^pq%B+p$yoI)58VP1;Oun1N@}>t!h{X>#^#6hAUHv!@*|m?-Q;4Rg6n{f>Le5F<-)3na#eZ*N3za`Fo6!IGA?
^Y^sW?0+4PD<uyH`B-X2E#RN^Y4b&m#vHY}&;W7juMyCNg!;Ss4_s>^(`ygUb80|jzt-mYLhcM1aO=P|gpDqWakp>AsbfdYn0|TM!Z~K>UdF)n*T8;h
Sdx;Pp%%ZhuC4B~$#=<PIk+JrtT=^Unf=cukf%ZI6+!6^M5l@NGLx&bz!o<Bbqa~Yk%{$%b1dNRh&LG4yWi$PiPYR>y|TWHWvA;@Qm;E~CyW#A82XCu
u4j^5=_&Y7lMQyRt1rwB3=SfZ52}V@%3w6VCk!|8QlC>nLs&O9fs$CFrNv$>0#977r}TIN;+ulY5fJ68KT&<W{hR1k@g5LW^)9HrpW2=oX9X07Z7J8L
q7X}ss-XCx(=G%hs7WY8O1($MIX`9&o>5Jw685ay-3E>$k}O&Ih{;M6DaeA5=rpxC%DnE=wM{&(YxZ>kH6`G>;Ea@a2}e9sJT?Mhn!L*49ZUd+oCqLw
{hWTO08+^Im^L<QcVUsf2A$a*Z7s>J7ABhCk>nE2icinp|A(<0$?lN*I5=x`eSFMrQ@evK!TY?VCkG7neNNE90Yd?ZSKf}0nkUY;NW;gMreoTC<4l)~
2I9X0WoRU+BJ%^vGH7w<W9O7))!+21nq@zpszH!QNzaEGzB_yUq$U`%bJ*Rr300@b*%Ew9x-XyktOR&7v>(Mr9MildIYJ3bpOS4J<B8Wg6}_u?c&^oh
@Z1G#l}2V&gP~-BwY|abpHr|{bLXGFz=Lq6V`yYD`5`0E09&bYvU_tL`a*spEY!5;xm?!c29nZlk=uf!ny19^9I`_yT_nDNFq|+YW>vgsV!ni1DT>Fg
&FUcs|50P~b$~h^eHLjocOKA@0HjP5nP*w#$?EeV@L!wdWIfdMCo*3whJD=TV~MFqb^UI**4INBy_aJJ?lHoD&DJ3Q|Kv^%JX@;93X_oX@&);g9Op4M
Ps@c%Y4vxilZ~0GuV5;{KEx?OJ>hNpoKZ=OI)}DIj-+GTO;tJ9>?Qi5?~|mxZGjV7?Si$k?Ma|?dvf~Zl1<=IeMi{T3EAQQ`01K}2qkeoFT;_vOfM$o
DTiN6%F<=+NH254Zj(rskY*K}wZ8!qeMT?IDlKP@MvnSyN<JJ%N?rbv<8mTvh{`YfIg_XLlV!qMO&+4Alkz4MWp4*JoI5{Nk<^F%_vYkl7Qt#hcNQI6
Gx9xWZ@&$2gMFy5uic^P(1dDy_M7VA!EdHqS&|XJN!G}kXWwF?Y~%T-&5oHjZP-|nCug-_y^wcilUP@w^vP7OVg_^6K}ysAO+mVec3X9Q*n$?=C6V~b
j#_vF4N>xhiERoduUMeyW0LI9iW^}8(uvIAnBaTLusi;_b>Ns?DQq;)YsB9PaW=F6*LyU(wF|$s4Bn*G^oN71;%i!rYUdXceWS|l09$M|bi6dR53)Kv
?#yfjHWqAS#TlYvhe3bUavjOA_FC}|hslF`Fx@6wav(a4x;cGxfO+NpFON{!Ujn)O+yt=0BAdmCe(FX6TK_2+Zk_!&#wLfp+#Gr(jP2=P(~9G6k!p*`
MQO4s?%4T6&#`|b6_hs8?Zs%Mh~8=SW*_S@#@eIqOusfW80=`Z7bWTmQRVJIsg{-uw+Rhs`dw0m(#z60CE(88G1lV%o^Y>va{=$u3QMZ=O}4wOkWV|1
Qmieri`36;vay*04-b2DA<TI=r@}b@E61B=p2rVsV73<Nr`x{ynYO84iVT`PXglBG*S&uJ)r9YR8XUSRm~)AuV=KM09_7)`yu(iIjk`~aM4j7;p<l=Z
luT4b^|<ohpU)Z%p?V@EUd{Lv#!F}+YhUMC2VA*6X+T}y4jzXl&yPpj7UE8qXWGENPgoJdL@Rq?o%d%VdEflHxuD>pZN5oq3dBy506^vwCu5R<Jf8)G
S`}>vFvxy+#iAn41y&;e&Nj$402OQAm)B$4ug*5@M~se3aPUu0TK4CD`&*;V6%RC3<fXMOM$86$+j*+Il=~_Ha6E147Ji+{^QzyInI0WQk16u5G77n}
_%93SI?``xB__>gFP7^l?+x^dw_sbcdPCBf=8la=c4YTL63#oYGRXsKUQbIkL-eXQGCKXeD3re%S>7dxOxCTFg&LIFeFk?IQqnmg95C-mUcKqANZS1|
ZVcO~1x~q#rwoQ8Es^QGg?`qyOqxrW(6@KyDPyFgjU@WJkB2N)Lrp7)ycwZCS;6Sy=~2@ap0gH{>?!LeuiRCFx~=sYa5sZ^yJ^Z+3mmY5vcuY@fTD<L
NXvez9yAJ^4@W%xIt>xR)CRf-^9}oF_x{7}^XBI39$>y<qMXthnjHExx;|pC!^}X6g||P{Y}@n)$@#<<Y+kLK1J1lphjcY6R2lBjY1-$JFcqvnMRgP0
jwKX&B9L03N{0m!=556v6Y=mmEhZ)S7L6G0QjjQjNL%%tR7FQ#_d3)(8mmq~nbX3P4<@_+{|n_$LP@f_=@ff_I^{j%<#1EErX@Ah7_q5fw=?-ma-y>|
Beo<2nuqXYOm;-LM+j9Du+)E^r$&p6dC{Jb7>fbqEyXGcK&G-v!BpGj2gdcy*w)rT0i~=+!Jog>R%xey4#d;k;@r$wBrlyj5<T|6LARX%Ux=zQXfQsb
z6r@L@RhE7(5H!Zpi#YwB+}_=5R)naPO-)CWXogtd?Pc%9Nvot@xoK|q_k=yo7k1p%o_aX{v|nG<Y)mw52hFHXghvM2nNJ4fLaRO;@(yG#TbDwanS2B
-W8BX(>MRVcMvW>bbC+bwjU!WzXUgVrsq_-B_Qirx>L2Ck!2FYS#pdEj8XQ(TdpgdmsxT01#;&!Wi!U20?d<A!_WgKbTQ{ZNzM^5C|de3l01rW91?2C
7bNP5lJ;UUb)auj9KN@&=3*D{uKLN&0B=lY!ySiC4Ga-b_c#e<`u3d68Qtv`ieC51B24EVKlZXCGOB8Kkh6d_;W;XUrJqfgq0R3lVMk&fL0#|+gJ|E&
Z@?An`IX&(Lwv0OJ8?@!coceK{#^nE05vC@{yat(D$s1ETwTLMy4%sRKr!`O9ofn#Ji$f!Al`ahS5~i7fKwO~z0$&(!e=oGfn*VxS{Q+QEW&CIO|!Rt
c3bcLqNhtLZO9zhbkIb7MjmAGcoTG5wANzgHm_!Ya69!9=6SYS;(J28w1X}OfK^VHIzkgfGg^@~C3&HLFfR>dvqI^;OzK8FUz>7TcWELy`kn_&fJfJm
Nd8UbPcf&*)>bJt5z(o?LK{*WHJ|jqYIBKrSAa_Gmi*0b6x1877ZOfr;kJG6O(l`3-Xu<_l>%fJ$HEv;Xp_e+#X5M$2Crf%KEp*M<Q!k5H_*iWc!y4^
k<<}M<Mwyy#sPN_6D(8dV-qG#Rz3OK0nO7jan&*a^R=i;4z^av(LR1!2y<N0F1qgBPAgC(y<`m^RPip*1EU<%j;pM;WqAgHisj<W8*9&L&x5BUFqWul
To7<h$H^s2$RbI54n&*U$$Tc`@T?>KxY56>t#Z4)?IUxXK)69Jdsc{o4Bj%7z?cp-EZW@eL~@0rJui{XM{k8xa~<D=RbUv%|EWh$S6s+dXyC|~p$aA9
3BU<q>f0=TMi)7`QISEkL$?`c)q(M_iw6P0`PTcFn*r4KHVd9wF7CQN*m6}_eq5o599x=0`?xU`uA=DcMYV1dUgu)}OxzTuK@eew?gDr*osWcT?1J}^
Cv$L2*Seo{@C_^L{kzk!H(s!Z3DAfNwbq^^j<p;R(F)gq%n`(&j`W#x|3SBX$xMPQ!g6fLXt`p^G9$&fwu_}$>F)AIz(pxm4YDy&xA(#6zpYyZNX$&D
N*z}pY+;#*oLb|za8dK%MuWfM>pcqXJCo9f#z|P*x}L=eVMa0Ifa=d3i2Ko|mE)O02HBj1VRDptRYUghA8p}5fv|72&z%m?X&HnbNoJUL@R+a1b{IRG
#av#9Et7l`^w~09XP-QfTu*5RLfUaQFBzn#`wdJ-&R!$#l7gcg>+A<*2#zHZ{8%M~>2fLeh`xOyL&+yAw@Xi++05w)m-Fs@_W6nIdzN9ho_Ga4fe)Uw
^ObM4@j)9&8*1YkoPJdJ7ad2Oq<cdl@jV&g{Wa73qvDnoQK1iHPd_WzrM{F`zlftV0`E+zizwU~ETQ~SIrrG6EN;mR%IM;Of537x%OFo_h_MbFCDKrc
?2;HUfLm@GkU$qJk;!Aceq%940V@2<Q-Zn}P1O6sy6kH>unf*n`J@8Mz-IX7#$q(j_qf16x@U7jDE(GB|4c;yD{Z*7q&~6r_jaHL@dJ4_`f#;-Tmcf)
xa9U*r&T=!d6TzGYoKOx((h_^o*A4(yKNI4lE-k^wVEFP*lzAGG^!@~G}sQtJ+ScemudBZdu_D@;*ldsu{VB#QYk-s40~`U92T-9{buDUo{k)R`KN^U
M6qNWt-r^n-z1?x{H)ML;g%Hm@I6efMb7Z}QBMfMHya>rkK^0ZLJm#b6d~GRx>G-&dH{;|k=EC|^{9v*<Ag8MEcl$rD6S&8HsXSDi=aOtF6{{K-8S{_
XA|7T(n$^#SYi4;ef1FHnXqFsmbopK`Xh>e?^44{j%ITx@@OQ9AWIg1doIoWiPDki5W-jdt#c+o%{qeKV2FtG>T4=*@DJp#%uvN=Z#`<!O3g<}EL?Z2
>ypfOT>*#s$q0_NN#d)(`7SatTQ9KTY0Dx>`}Tdj`R>TVSql*tqp?LCk5wg}`jT%tGcb(%dQAcWEaan*uOJ@S8_{@AHeo7F%g1j-XRunL0LxHBn!9&B
K}*B#J&v^PROfD;_bX_q1Cn&|YQ1+E3d~~-%Rh%==B1m_$J^AthGaX>qTQ}|kbWWp+JLYX=JN3iTYg#mkn6k8@!As>CTXqRi@MS^7?;fm9Equ7jp^-9
;t3&tOk8cWV!TmxMxVx6Pz>{8ueQ)pcx`La+AN3V4P1mOw_f%qO9~&|DE#H9;1-)qzd}{nw-9Jj2(tQ9PE3>7e+<1y;7`rRdgbf|XyRi~FcJ`>^K0{5
3#O|R{tLx#i`Dmby=7N>Cuy6sLyJ~24~u-j^!-*vl+V~p<{lugA?-NY<aiapLHqrBrseA`C|JEzkaZaekQ6`6j=@LaNV_rhD^^=<@hP$In=TdV;i#S_
os4@7i1UW>AXX<^-(GPW*7PZ1X}e@wRd0;j3ay=WdH@M}ae&}+@!j;PHM1Tg^ua=!P5IW!PbYdO7jsk)-2p^xoPoHb;M+~8=jG#j;WdxWX=D0xYk~jm
Wn7&!xb&p!qZX^|r9ny!PO>D7vOJ6#=2eUBUHpC%tgS&$a!77Ws3%L8y$2Q)1_3(7O7Kw5V?_XdAKV+obajsC5#0)ER|EGaWf^+ZVGd*T=#%R0pv*Tl
>x*(Wlq~h1LSCCbYiYG-I!-?w+NeNkdmfvx^;(0AAEc}jlSn`n@-HP<x)^gqH--hqRuecyj@oiHaM-`c>}y5PKW4XESeTts&nes%#`<GJjBPkTNpjLP
t`CrI2PjyXXcj@(B*3o;7diXqskpuu(C92}DSwt-fm(;-%@VWC6{M2{>&4Wm)e}hahmpA32zG!<T@$(*L%|CLEoTIDdGC*t`~RQJKMt{$)saGZI5mlp
*dm1%zEs!4j*X}(Sr_UdggM!MI4v%p1oGQQknnk*%P2^GJse3Y8zzs$_G?UDwNpnEtX$8ZQ)3cQ)XverD|(k-+y`PAOe;_>uA0^LR@AA68rSms8P8ie
oMjY$LeT;}JI)mGS4aUE>n#S)%3GH@UFYk}pb6jMQ`}rOBqla}M{z=ta#FMCr>jF|z@~Mw{6|<IPDOfQ=zmcQj;fo+Q)tR6&d-og7)11pYb}-?G$FMK
fK>hn4nSLK4{5IZHYaIEgsmRo@axPCAUnxg5^iyy^C*%L(I>m&at{xsuqlMhY>KPVe{OLaY?#G-I+wKt{ci4W6{2<Nu&u|Gp}|v#-GLr~%fz)@UI+)6
*lf6Aemml%t%G@I5y;Gul0_Bz$W8m)@G|>o{^lmAv=!#--F|eI17skkDB!&ksi^ML#%wb!Nr6jB5`^Kw!*qD;j%aLjDtM$3RmNjzX_;ag-4<J|4EJD6
#%13m0_AyW{FPBCwXy@XGp-4HC;B>>WMG37{)UGV2vBaZmW!s#6c2Z6c=4~-OE^XdD+8Gam#@N88Co8{9YJ>;>8tG-JUoYUmbJ`NqQapx=U<l%hY$V_
TO(g@=@K7KWvH)}NOph}DI?l}6uhnp?|KD^oDliEih7#k({RXGQY2jud7LT{upe+V!l>37@voN}^ky}n8Y7G1)HyD}`+rz6LR@7ITt+@az6mjR0+y6r
JQH5J6Y^7Y1KV6&^Hw$P9xy7$lHZltG@WMqu|5z~Z&OXNGFvo7s}2U(Pn9auRhZd&7GSD?R{|KBy&IcL7l&0w9Nxxi%g6o+!tt}kl2n|LOY!5!NakY0
Tx+$z-Ifp2VO?+TZGha6kZ7Ca-7BDYvebG*sfW>)WLK&`R|m{I-a>fp>ZgCF%jIJByD?^TL0Z>l4PALgDMIG?;97pjG9l_#MAI`0yP&83k?hRKb7*hs
S@iyjE6W)UsQswO$Hdy87;ZpVM<cEnp|ml8wd1#pgBR|p2=$QqOFK7D=w+b_D>DF_wQZ0s_X#-+00Naj;nhvO6tm3x7M<&Q5(6>=&{2KcPC>5MF(}pD
CjKYrQ`bs3UNMZ|f?~O9kdcalbbB4Gk?*3L-8?`RKRG*e8ni4S6`mtF@0g6-V}4fVwgsVeF#Fw{)HL{erA#CdyztT^PJ;Zb<){55+-pVo9$g*Jo*sSg
Asb&iFN^04RoYA^+7mDAP21qMO<a~Nv)FDBR>5hcEt2BH7;dI;i`g&A#0mPrvjW5f;DA%8cTH&oBat1*Nok3l-MBe^0{cjsM2#G!h&Ju-ix~gf`b)b=
2i7~&DV{yoo!YQ1dk2NxY3mpmW?Su3kD;Cu&hT|w6xp-uqdvcRa_`G-rMn}ZPwx{G&p~rk2W^xJA<VE~u$wXgeW@x*6|G(fN*0J4CgQ48aIg@*K_4X7
^e#_hygb8r988kof<<^I#0R<_es*{}!k|#ZRKwXv{|nkFT~du;c{E~?1l+!FfO2v=*5`*SBirdw4e}@0oe(Ms&=Tz3?1VTa)SF|U)A-8#kx&{v-Yd)f
jC?%-2oI2fnyd-&)_fdD4$A45!zcFm8nItpQN)PzsM{EI288AmN^^ULEmu@g7<?p-1X?rf*k@kZ*}GKm{0Xazfh$VoX_J&pZJGH$ysN8gPEgrl;YKaH
I%SW=LO3=m<i`&AegB9Y>3WDj=eAa{Vb%t+HvDI2cBR%-XhqW=n1We$AZA)js09XOIEfA#6kikgbPfp$6}9XWOjR#Vn6#T<KTy2)X+C`75{fXJk@^Ph
xMwd=GLgWBO80WqcR_HN+Ez>!N8}bK6Gka%ZIIFeY;g?Mh{Jw!N)4NfU*a~bO~-@hPt^8xz0p0Y?hWzT!a?%gZUuc@z#Xq#8UQA^6OtZMO2K_7oy6XV
HXit=)G_7<j0ndKtgTvQ*LvzTfj{|tcUJ);AhrC_uii0#XcdeFw8dnj|Etl}@EY(L9pA7ykv5?uyGFF5%O;`;JnuvpY($=rP;dvSmTrAls{GZi(F$dh
WIH%#;dnaZ4ghv~Ohx5?wP`wdCz&bch|rbu<pDjLZ$FHQndCa?$t?x)7Gr~|gD%r?2)=uY@+8pZ0m)xpW32IR_?1f<8q)+=goWIw=Yp5f5G6cfkss2_
UE{a);uz7W3m3reCLgJ{)u9>`QVG~t=SK5c<Y?h^<l~s6y*!K5YCgLuJDs=@zzRP*M#*5bYh!?nS}NgQuvuJ%txo*$tmfbg>dZ=EvxR+uqM^A@eo!@q
#Wuoam$IVFaN#4zA$^m+j{k@m>V&T^4HiH7%Ok{dXc?OC)3LFRNxsx;Psisw$><MrQ~P{?!f!)zUljk>yMIkX86zPn%}|rEIGrGuv%AcaS?{CTkqO$X
8O+;u{;vp#7Ou_is@x&PNY_60GA177u32r7#t}hP+c}W7Q8XfT9>kM1^4#AHd{RoZlg(0-4BXdK;Q(*lZ2&VLXPzdAd$@&3zxZtJt+f><3rHz;gsGHJ
Q+>tfMms3|&|SW6>Ci*(UsBK6_g13ii51kYW_J|I(*!Ed$-Xm+7D?_DR19Pc-N-D5Q=(ErZqMofel=!ENHQ&RXdX_z#)iv>Brfe|(Z%Ne@59}NP^*KD
rqg9c{45%PN<g!|k;nAjSxISIlPGF3xL@(b4nqK<j97Mix7EcF%x5lFMD<V$7!yQZ`(Jl0DNH<-nV5Fc>IWRa6Bk1ZR#nbDu`iM2WA<8yNlFnOBZcKV
W0|39dTkq1h>ed?ijwZZCW#_b$9q#`IDheMy-^-e;&yu9=Rc7B1_~IeK>Ns<UNDu45;f(2gC^fZ?7tQj@!giaYAy{|QM<tmzO&ND`u*XM3906+JS-`t
pVl$9s__#_rGqec)U8kar^TG!4bSsH^h+xph6tiaqvYBneHcs!>;*qAtj#j3#RgzBP3}!*Hm}x1f_qmmrSu8p&vm$?7)$Kwbc@R}{iUshhel~jPYnlH
s@TrZ(TlPBpeNiR*@y)_^<%3`BJWr`UgD)@OQ+YoZ0A}Y%W|RJi>|4=7}}MqqHcsvv5yk?OV$e8^}L~ZcjPrfw|@yBLk?Zi74<vQ1Aj1@Ijw}+288n;
7<H}8llf+d1)`wXqdzG~I3C=(bO&frMZY4cGK%cTPzj;u=zpR@(VLZiQ9S-7`*daMx~G5HMm?P}j5irB4MujzuJ^YMFxfHfP2v;FM5TtRJ`Ey@CnV1H
Q#~@YxIh|TFt5YZ#=eIcGP}6C@?ouPbVIb85_wYOmOu00M*%W`Xu87H>WzcNu5ma%`ef-*o}SP}v8hYX`H;uB5>$dUiNoalIx|Q62JUqDZZ<dJ`XhYJ
J47q}nLc5@Ok@;DIA}`FtZbaV=<>pmD=-Pt^>cHo<uTV>>Vv~WRy#>3ekuT1KTu@4J85J9cQgD4<aqI1J=QJGzAY-jP(*@0Dy@kkpoMM^_4@Q6C^ujN
K%n0Q`)#&!1;M9|VTmT)U&HaGu1qJPvds6h{U%plEyvBh6sO8;Nb>kUQ2wnmyhgF}AJ#tcjPm9`iJ()h0C?0#8iUHY5AB*`OXqZh!rhN~Q|lf1l2u*)
e_H7rH@`nr-$GQ3qmpcTyns6`ViC)yU>k>S(uCk6rBGj!a}?V!?$#jDy7tbP=Umfc7nSsu+75{yK(2jG8%e;_G9>(t;k@Z7WB6s_sZerf%6K*oB`SNp
(#|0-Rnia_SknfdK$VRx5Mxd=Uk2zMvp<@UQC*l#U+*-pT2Jk&ep#o?YJ_A?v<iVU?U5kXJmr{S-f47~+e+ivy%U|W1$yoydgJ3X`WH#h3IOL7a)6>+
l1O2M3*vdCd6pqRD&k{adiTXVvdSD!Azdg2mnYaIL5LzzwT==HK3tyrbv{dINDLWpfE1kpc&(Hk_A)-ic0g^?c@e}Rm)elGsdEG$tms}`Rgm8HkSQvd
=?~#cf~SKiq26!jq?fmNR&zHjzNDMy@)_FfTpx}#N!ZCCx_9*?^xmxUE60jUh<O<+4>|fpBS&;`Wlc|G4>EdPRMA0F*W_(|VBGUMz#L%1QDoIC`G*9F
z)y;F-TVz`BleCq=Le{W>qR^6k<S0Lv<%k#V{f7h&w}A#NLnUfCqRKOMT4DB0rZr?sx9AzmXzR=o|k?_M2=vfS3o4NvYRZ|>Hr9IAd+fx<qUqRfIjA~
`*m*v%+u3bcwY?KYrgk)ylnrvO)axli6H{~gnTQUeg5;%82~a-{^pZH_kFP5rEKLBhU!ud157I<pRLi<yLQ=6bI8dkx2%2ULK87wd<IfAHe8qfWwG%;
QLlNVtuPN-$|x>%-;j36^rg!-Mu766j_uVWY6UsN(@a@*5pB$ydnaCZc<sri-KCQ*8_KfL1H2+Fce>wC1!-XWw}8vz1ASY&18zTwl>oLs;Xz8e$08*7
{7#s2cU2CT=dK$x{nRh<T+Skn@+|0k@7l%;Nbek0(DB_0E3Vmty3Quf0<EhdvoYj=x1GpVSB0N)+@P)vl;~DWdP*b$M%iLEj*(Myl7@v5P%tb|arV!s
_6$1v)R+z@QSjqzZRB($#k_1T=;C4_d+7=+Z{x{R&Ub2<D%JC3A>-oH<F1iNamsbfqw#ENNhX=<0JxLBb}%bkG~vrS?1|5dp?pbZ8IBKb(jnNg+NQi&
!u#XR<EgKkm$c3g-cX~h`XGnj@p4#c+;FY-8XgWX{KNb&eLN1nwBsgjg`NpS`BBOD{CVYdW&{w(ci)6?(lNx|$#Cj|V52m|9D0OlPg%uP2VU~UmLO`k
$&F=I7^F~Ayu}*>8BSqqWQf-s69rlW*e*H9!P4#!Z*2Suu&R5-Dd}&xehiI?Dtg1Y8dmE|Q<nBgit)5=(y~#{#NiD-)j!zM+={sa2CQDJUy}CGR>%9e
536_uC&<lQE-%;>0@e~9&Pn}nh#6!&pO9Yo)fHwNEwi_J@eDT&V-a^Xx2s6a$Qkh_A=~6K^bPiMeQGd~ev`L!wbmB`#*b4UdRF^#Upx%(`jW4|uH=`L
zX5@U8m*8R?(}6;skipCr~a3$>SxP){PoHzst}+)J$GK{_n2GULxU_T{pO{m;2-j<Uewg~N5N%DGm46v4uYp23c}KLOU{_CZBs$@;RQ_SYN_rnNy=7k
;y3~cb9{2jOvQKDyHNnba*i@cfRQ)OmWq49o6mh`8~R+sb})xJSa-1VUl8C8uM}v*t%WD0_Tm-^;)#IKCk<G4#W@sJa<aEJOKz}1z_?sYi04Mx#G!+R
VByg=<mPw8WVkEOtu^t-v_{|%b%*b_P+sO&e3NhdsLr~PJ7<Jtg8GYnd|d$E>9I`?L(wz7(+!fzDC`f-Cs-2v$~S6$&V8`UJx&{nol@9jU;N`U^>+D1
wKZRl@%7}Pn!C68jG&~G=U|(>O1qQ31XK89Pw7S&=NoF6{g*X)bbyp2uLjy;z4>aO(vQyeOd{K>;UzdcK<5UU#mCqd?}UH8fP_nyr(WwHW)P!I+z%Ib
v1EpX3;IhFS!uw>`Bu4?uBxUltQF2cJ5!j!gZK&65yYIUqN)nxe4S$+1`#S=+ODzyGS6+AQN*LWM3WIi(jpBS1cx_+)*0RmOcN0sf-B7^$7DzagWn$N
x$(;b7Sc*C*F-?Af`&fq4G$D%;1G<>0y7yv3pSWf?N;hd7J>F(cG03{(0`hRt&Z3aH<~C!ahew5v5u-@C~OqLV7CEEy4a-=Ch~-JqS%^%@#z#V(ir|z
K2Tb-FvFMdb={o~n|Yp*<R-Al&xYIBVyR_dT2C1=@6m^Dp+F@xGs>=90I<_)1DlfY7A+gf${^f&O~U!chBf5SEaf@P-Xc^X>ckr!pV{59r$r?TSIl<W
J5UP{bO8gM>}|e&f{69G9rRrmDhS5mI+$iGTbK_Qu&);aO0CXsnnv7o>_A57j4~rS(SWqZe7AlP0b373-!t?B@PaMaHcDiniGiiE56TkDCQV*%@8;=%
#(63+p<edCh~W0lYA`dVGc{nm6Q^ony#J4>Pn*j`PEBDxYI{lPfo9L7|9j0sl1tZcYp~Y**k<$}ee}+5A?X@)Q87OX?Bm;Lz5FsGwh<F2?NRTWX)ZUr
a?r9(awkPR^Zw@I4wT!|sI$268wf76BU(4^&|&1}@Lgedpm$KBY~GhDqrsOfXP?wXChgacAHGxcvmq8J1rxX4cw2tc0uXS-wDnd}#^#IUvT*kE*)ms8
txyX$P-pPr4pnXAQF+VRur?XkewYp0*2{Da(1J5xfjCp`V!?V#E&q&x-P#u4mMA{A%fML#gt>JVMus*2=MubAe&$Kq>o*jSjC277`;~d&FTc)FO6N+z
QJn3vTPFf>eUFh#`quZbW#5nvF6dVRe{nHiF$Tw;TIwo^1?LlVz3ux^eq$SdMt5OahG#ld)H|VCLeSjweIHIbU6+y+Lrl`}ereNy>fG=3j+=hyhDdkV
zv><Sbz~eqp4G(7eN_a2EFIy!zNS~-7C!VSA#Vx~$Dk&yxD=5XOl8|fW6#)_yg3Z~%T8JzV%rF_=ePlow8}`t)S_pL;KA@rHylO!*B%Td+bwM5i=xD5
Z$cFfrLq-u!%?bBqy;ZHnQoF8n1rDvP${h+fV&uQ0io;zRkV_^-D=KhyhKJ7RS&8y-&&fEl}&B<gv;*g!E2Qcr{e&+u1n4VoS)@LLXgIxDS*Du#vmEm
U$)+BCraN2fUIS#=GQqpV&Qd|+{_u7j9VOA5>NS`T+`cbo)=7Dj<LYwGU18Jm-3XOflK=#?9_-ss@g+%5vGQz><as}02m{h@U@{O+km~<iV$C^GjyXv
rMiX-IlCH}Q`0{bk};lFgG=bQ=YtaT{P)La@KqMy$*(Q(HT0Pj1zjt9NikK^(8mUX7AZ^46IVWT`Zd`&konH4cO4AYHh*`%RVR7hD~4j%6FaF~GB^9w
6cPQ(M#)K<up=k5bIzW48exKNkO6UwCu#H?2H<97>tck$`NAX5%xJm@)_GSW128F2tg=I`of$J|+}-Scuu>3=Y2lm(Mqxq$fv9Ve(p~}XGW^xlx&fuD
h82OacLLzu;MhuWDfm;na0vl|gGj)?0>!#)B`;=rl?56-ou*OFMvO@pNb}K$l&oLxaQR(P(p~ws%9C|i^@ME{*n2GEV@mIMV(74CsZ|(NY>*-fSSqYD
574Ui2b8$RI=Ll31tB$d)MmHl(7n0dQec9o)F?6~ORyf-SU9NkcZ;7Zbl{~|@7grrKS8UfWop_1xY-er1=>*wk5-ZWcvreD!+8M$)@iL+T1Mk+?o+MC
JTn<_<cM}rOR=}{uDOg4R7Mplrnmxl+9$sQoT$>ohzey7Ev#^r1+~)TgsTLyy5B`YavH?Tlx8BHDvI1Q;r5Kc#4>`4KE%S|bm@#g5&*%7qy=^y4p7jI
a{R)H3KHc43s1?uT<F{*BvNapPV&NI5A<yV%p*HgZZ?vyr{mhQ103F;$!;+A$C4emwi={4I+2co^ZvO}^SKr8;H0u5HXi9B%Tc&#>P&i>NKCm%vk?Pt
iaXYxf+y3xSbf=>H^cCmL1d!5<QQe~Xe)0?m42<>_apo<6TkC!AU!`$M74RD-g(ApVbb{pirra2HW0Va^&=>Wn57^!yTUwN?)2)4h*?{QS&pwc3hT^<
w}QyFgwb{%x`0vNm$d6b>wLD=Fu%v179Ka9V%{5u%Ex(4eRHbuP4r5!bIzgWHh>#iB^@t+y<ouxmO~r%KrjtLz@AHXOx;wR72$g0{VMpark~e`ULjpH
HQE3iGNf#6oI<58un+jG8$wju-M*%Lf^os}MRG#Xp2{%8Bd<pL7WXW+Bnx`5Mzu?>ziH6=#K@D$0wPH`1ufa)XSSea_N>;H3S^?x8;s}hZ%yPqr1yb}
m(et+L%Y-?iqVKE*qnrRJGXI*?8FhH@7E$wdq!ME<r?6I#4Gmv0^_}0*+1zcCV<fqK!IEHv0FF~2Pl|X$IJjK0{6h3HQO3}s+9-2wzFN@m`NEEGSu!F
{TcWOYWwZV^^;5e5s{~l7$ZXpB4~DBj4N?I{qi^m1I72#pt4{e5E3MrOucJscnUP34UOUJx(|BOLC94zLu*|Uysz;c|E_taYDr9m1{C*r@hOn2u8O88
#rR#BSH$m^ghmmE7+HX50T=b3CLn7gG#odm)xK6KePgCAQmxzk3Fkao*k;}HWX%zJZOFIChScwRLO-mbT<E80rmKvEYM)~^w0{ENq=Cdsqa7MdMMiEd
ma6iSFc=?eAl2D<5W~&Jzqem9hge^S=PT;wRC{`7i!9;oZXzMEeBGnxyUB&VD-t~M6Tk7STx~3EL)W8T2Z{yud^9>T{uLxVdpT{`jC*FQUFP~Y{~iK*
1V@!n*6_Ut)hQWK^ZFj^&U@20EPyNy+%nfslXr_soD_lCMvEtAT9eHx0h$ORqF+!=A*%H!&|9B4I``P)W;3MtD%*3;VQ=GIN5MLIH_T)8y#L!FHWN)a
W6?Ex8H?Ke3!D`yum?PJFnhhFpDhUkkYS4GE}%T!0lT_ji){V5Ro5xLK}j&0i|ITcrHaAq-pqFxXfN~9YnlQ*@H}Uz&poal!fRaz-@nN?5OSl$<4m~>
l6KKmTGP?U8h_atF<)$>V-WGpwAZJ@R&Wy&^@vpFg<Y#GnxDDd*u>;214s^;$q~#T%4#eoM`AMHyynjg_=;yZKt-`Dy|q(NT}ynS`MuIo2jJ}85xb$o
e~EoHNv~i*)7UoN`F>+SfI5wDp_9&C(U!0nJo#o9+-@Te8iGJ5q!fXU(RRp)eFq#E90S(<95Do!8%8$IWK5shi9HpE$x~o`^OheGMM8S};O4IGNYLoa
B%`zywihxU%UbS;M7$re2BVa@=g#aBqJ-A{o&p~bu>aKhS3bpjrTH!g@kiDB*?U_dxkv#W-<JV~op6gMQTc$+SQ}?>?b*brz_q>Qt&XN|zaPhsPH!ko
lXIii%mwBxYiE}L2>&=I12BxuNXi0yNA0DjUqZ+(g)M-rPCUq^?r4RIl}0*TLGA|$MsO2rr181bD<JUskS2-?04lN4(NYsk#2GdyM@8kXP6<vI?7Y_k
{uwR+w5StsVFNtxeEUIpbdE>+&vhKxC3=QoGza`DUi;%jkX^$AN7NL=dhHTp?h|<>`Ec4`c$1)ruQDO2>{`MTO--YB;1`CRjdu%ji!a1(c@)!LdhTR=
m|ulM!~wF{bXGu9+|@4#h<aj+IytM1fKoss71|SwUW3m)C6%g?smt!J1|h$FAq&thz2fBW0?EkZC~*+uKrVpl_kr#hyz<xuY=jVf{daa(9>w;|uX*e3
MB4ds3zSUpEr&cmiZxG$`p}-T;wgfHJU_fZN6?VUJFA>1D+du!#+#GK4#~r*5kh=qoS!WMzv2yXf>L2SX7~Zw&ii_h7no4p^b!^9PBUI<TO>lAy-&bQ
)QfG==>I%M%X3i6B+ZcyFTcM_;NbIox7v+C9gJy?+%P@8LA{^R{1Fb~q|mfvvj64KfcScIN0A;7&=DKiRMnip^zB_64vE0XqKLut(-Qc1pZg6d&h?L@
v+HE&F|3_2I87t%G$+fZ;G+=el(Hkd11K$8cC$w%eKJ0^S+^QpS@=GnTtCM*NW%P5J=TQpX+-a8=&F7Qk(Rd-owFUBQjdDwnZ2q=Gs|l5V+DUsi*9t_
@G;t*+o5qX#h2Vkf_Q&O>{iw~eh!JcxJWw{+y7BU)P#Oay=m1}4C<O@9S)GQnD<Qha}MO9LUaR%mvja>h8$P+N9`3Sz|!S@Ei4)8@;kDzND}hz>Vay_
4tY{3sngd}fr%M=o(+n7rd$OBH7L5SSCWnL;`-D6!|1M64|uI5W9EYpiGRVirBab6gUoRbN6Vx%b`bo{Rm`x0k@W!gWI-IKa}qc<;=3{7J$#{41~tgv
cG0G8q785ydjimWy<DWD48Hjhv-DN{vC*W97(VIQ+p;#Suw_p8ZhE_-7YF=8=)-uSW%E_gQ_XKPL(=?+wj|<~KPAeqp@W%Vd*T~oCNupW0Mq=2>;(nG
6rCxs%uPO>4_%`6i%J{+*039@af}T39~Be6+SusiY11HEp-Gsc<E+XePO83@o!H`LYlI;P2&+2pEA2Pl{XUsFlBx!+qW#z%ViHC>qRuq@rfQIijL<vm
Cb6hgrUE1VM6}H-N&I=w-0LXcEoQh9?XxS};w*D2Q+oUIm3D_l5wj&I){{#v;VVm$TD3%M<tHfvn)croV*i`A@BswXJefZdXRe(dRcq9TM`O*zLbZ8@
jRTBRBxK#8BgyH55i^J_0+cj0rI`2}5oX7u>*h`lk<!A$pvfRh0v2xY?$kr!s!czhPfRF&E@5o$wNRq1jQ_krN-s?lpNK#RZGIJ9=!VX*?5As*1js8c
JLK2BZ~Yy-BeUqQbGG0rKAkSa`ROI2vt-%6O$Rwi(dZpa1J7mcD_p+xM@h|RvkEp_U;$yJ>)10_rl5vQX+UJDlrRTh#w-a(e5Js*zAAw}xFrd-myH#7
bH6an5ecmo0T0D`=2ED}W=2Ti)wd+?@4aAWPmeYYfViS`M$xB_tE>ZGX3)9)V0;4+ib2jn{;_l2XSM4R@47Ja>~CKq^A7V97ml)%C#(+4vXnpE7mtT5
t}{T=Q8FU=RNL$1KC!T#NCyX;iLFMaX-7*%=KZK-l1Mnl3dz#3s~Zh|Y2uCE;_n}>mx5#Ne8rWa$qRrQ7E7`r<dAOhxqrtT8|%5|gcE5CjDBS?QmlL&
UMGpX`o(T?pXQ&;fE`&JZaCnyMF?itRRXe%lx)E)bFKX{hr@B1R0{7GhyW&{i9f<XP%ssfqOurPp_yLdy0gis<*#I)sEx&dfHZ6>yv*hveelqy<{#!<
rZ0Z)l45f@6XbL5{FfaqzYyKo_Th!3arJd!V`J1BXg=Bw_>ps&F|Iq`Kbk_FIb%>GdDN}27#Nry2s_I&tV9q4i`0{iPK^QD5KK6bppARmLv$z`Xg^E6
!q+!ZIN=b9J0Xsi<B&vDt+2R6MD1=H<Yh%7B=wR9mt~oL2Jwwoe8E@=Y>3y=n0>8tB`sZ0pqK27r9!v-458ZSgpzDb+^IpCUciS_5eS`Ajq%Dh0%H`V
#Minx>k@V_!h+v+6Om{cErRCc_cD59NWc1uP#VxRLO?Dje_l!5;|)yOhv>3Bxki+?3rlMekC`g~OV!T%odFRV0aSPBUFl(<?}ughf2`d)pf0q+HX^xm
p42){l<ucJJ5hJYgg3CCUbmGBfbn8li^Fn6AsnU@ct;+G>>vYFn)SlaVosu|K(=W-AN}U!cjV@hlZ36J89};2?G_B6kF9XGKUxq(7ajBW=D8h*$EUKI
-rcAmPJF^_TqCPaqD8rG9_+mfO&=8ln1ch%ll~Sder&B!db8T8vjsD})){U&AkVUtXliGD<rm_fhRU&5YF<rWEACk8YX}ZhQ0UQadI<?R9lM0WR&HWo
n9q8be~(PBptN+Y<gjKUbSMk^GUu;B+(9$)&vn#<$($UjCGI(4#X4NYZFob&rvWA(t2Szc>pd3fs}&J<vfoDC>Li`@%~0f-NVC0ymX2{WBgrlz@?-(Z
d-6GnZ{{T1%4}Rn*-<qals8YF5jV911qVft+5EoCB9+Plu0hYn|L0cPq=D3L3jfeJ!BmDf6Ck8XANh1hgWq0$(0=WpKgk{MGEv5mBc}D(qFZV}tsDM5
ta~B9{2ISrXv`~b{-3R0IWTn9<2LM#abhBurs@CW>*s)(aC*pv%7D^9`;KLCS(4qiRmWX7)&kZD`k9{TL9EMf$oY8K5%-%GSL4WjBG!~v*^76{8lIzD
p|WupaFqg-*j%z5A<XO*w)FW*Ve&3czAhLuJUutFVDj{Fserv{g?MZXb<Fd^L=jq@x3UD=S8S30eh@b8>(2C5m6UrOf&5leW8O3+kx|VfGXpPYb<m6;
xESeY%pedLw#b~_>l^KVE0*#c4amrJ%ZIhSU?@ThlT9x~A;CPo;w4#|UCO{N7>=O7DIVIOc{w}b23>$(tecj^o>VF(p;U5v19tLFB;&k$_REg~=yw-?
b@TKI&f$W*_3!n7zV*_8%@?ye1VVUOw<jEveZgh^J`(rVQ?c&Etq4KKziC=HaSvep6-J6h>_vRtHWjELWqp!v{rQj8Gc)+=QQMFW7|jKwETb&3pi3Cl
*a80%*2Z5Lrr$4AE*J+%%gH@w<urSpT!R?RXLPS)E~4eh`kwL)yzO#Fp+G-pB(T3Ym@f*2u&J<nEw<%Jid)990zp|8Km*;}b;35~pp8ar!$mN8#c~UK
i-eWz#=;cbqlHWv#beC#WsuBt<@#lrN~)3dyb>uVrqlT!IFXN)7G26kf5*eL@@UuNn&BCDk&?*86&NLNY}Rb^|0!G{tc>=%7;}3bL+nw$xXQZ{5d&)x
viNwz9ahW~Ce{7(=`=ot0$Sjn8531HhhZ?js3Yi1*l~E}8n>fzwY<5q#TV~vXZ?_6tW{qN57d1+3W*!B5AKGpyPsB1%9-6mkmS!~-zHxOlQfu&6f+$l
nwPMBgTob>pl`Ts#}Kth)n@21V%z?}tS*LObHEu4)KGQH(M?ISzwyM<hw?*UF?W<$T0`KmMT@;ki-y%e#<>J}w}=Ci)^D(aS>Q*MB)SWcW!+P35WXB$
(5!<s7MD`{oqvy?s-{K_Gxx#J@%u<``s+E2WJ0NZ#LDX8t|l#wq@|8Jv@iNINBZO)c3mFS4%E4fV5E|mFDKtS#NFIZz5tPI4n|=Y_oQrSp@_cN63I~2
LN=qXF{Kb--ME~%a;6zGCsP`ClegZhKR#%RHKzB@4^E#ufaXhO*8-4FDUH2HPUu{Hvz+>CRqY6c`)o=e^YKDwSn=7)%UHej>C~|CqcU(N`zOWZ;X}N0
)Aou<xV|vb+#FE~{k|Y1)8RI3o0A-FE0H-5+h1><6e;-|P`s$uo1+=f?tS&;xoYEBAW*f)cb{ZXnodUy;81^#=83~wDuC7UIe_~^+OdyWW4mtV7!x24
q|cOw?lEnQEX@rmyShaMXfFZ4+4**_i2h6K1UE3-q6$uM#sjzi0H_kzgWQ>fe7;CUK-ugeP-xipXdpSKQVytR3hKMSb;@2jx5ghxdoEUD#I@Xc@=&bV
t4)C{gbckAWxu|RpXYv6c(>~PZR{-W?0LVgNiWO79Nc*Q;J?|FQqKZ3CG4r2NGwaBqz%ySYMC(I`kXB>WwdcXeFulrr)aI)xU}$5N#(SD6XF0>Ga2@u
R+s4Am3k3B+MDgH2fD&FtUxCxa|Rp6z2OI)D;o{LU-t>5m?xHc;>I5l-kV4-(z^iAB}K~5C0KG=lvgUAd+t@%sXyn(TWO>PXG4i$k^VoLy>0gZjG)|C
o8;}iy)zy!?96VD_fV;$NA*v1c}luyH)hOhwqm3rJxvbDhr~ax;BgP*=NX8Cbcz{oQX?6Xg}WV48}(>B>v!Iaw|AN2T5+Kce3?hpPNC*Dpv=-8o7~gx
EtQ0L5_nRgnSkcz$nIA&$q+L)`~NVVRSVou+u2|`Phzy}9^HB30m_dM<b+=MQmLmdN;WSahXOPwLhIua;4nZ2<SHC12Ojl7Fn*B_(d=IVXZ&<CYQRDe
VZbbw?55_-QN2k{2$^fJo?1qW_pSrA(P~4pbd&6sWFgb*)77P~{aMR5Z<3QD9Szek<I+TFih&9T`bn$qDB9m&NQr~jvvIh*kJ%1J-0&u_)W92gSN;a`
q)(oN(1)2VM4F%%u)U78ehP*~nGp{|OsdD18o|xo!i0mDf$nw}F7qF7(N?E7Ka}C5-Oknq@qj`Uu*V7cfBn$~$NmFl))s&3->P&hv5u?aKNQvrKK3ht
t&?xEDaK}*{$0}4Xi7Y|V*scoarNl43bwl;^CN<qM&OCF2{iuJ&i@!-spgPWu`{++(|1fWCzXLokym&P5!94Hg(280{7Li4uXonpeqX%VN}Lh<p*@C)
CfTF~&dEM|dAi>aepoYn$x?k*??_x4udrw`$35&tS(|^<hxrcN&s)X|R4LrqeNBmRNtAQQU#p7#HIl%1yBSfh0NQ<u|5`hi*56jxHZUe-;w_kpK%bs1
HWiF%KZ9P;`&`?(TEs5||0C7dJvLTnin|1>@fzNaUc@h}BZ{;Hjb_-fiK`ld7;YJO#&n|)C7O4XlWvjJSaMMMAU{ciX5C)^V@x=c*tCZ6^f+X&#Pqp>
PV!X>3#brJ^_#mpp`w<lR`A`LwMyg}5?0B$6Dp`OPh*ZOK7&C`NA(iY&f=nPtLB-nNq<GBN#mNmO`(ZOW|U&rfK0?Xbqz=q-XlKH$mAfBa8m%%MqE8f
AejBc4~8mAS8roJa?0(X>sCmB!UdRQ=uErO&1$b3=B<JGB7q&21y2M!h6ydR&r!o?x%6#ho?;wHFD&2urX7|c(`Gc1ut2Kj8r+NV>>7AndF8Isq!I`n
(GeZ8$KWV~zl0W&O<9kZLz182=9svWN#3219K=a0yjcc9!Nh>ysYkO#_PJ@>@0VvcbZW|p)N!5K6*QB`3yZY-)-&k<wy2eP=s6}C4mR)YM<Ml%moHAu
tYe0aU{2zY^vKbWv7!&1MXO{~7DE8P<6l_pyAzXQYczYg7Xs(%WWqwZOslNpO0kQ?1%3}XUQxTGleWp={BOs)u6iz8L8r$T*D0%q%6THlzDgr@f_9>?
?%2%0FZhTJkc*6+cVUGKvvAV|WfYC1Yn<O7;|f86=3_|Z0`Mm{&TRaYP(oN=UU|EY(#gnP;-B6SFgfDlX=lJTjQX8i@ieug^;8<_SC=E#Ciz#L+~DcC
AfuQ#lHhWHOBR2<(GVy&lgYwg)|?Q%B`W53*XAt{nIK3gTD?ux<d;c`hTdw-Ez{vOo5Z-_RbrtCmAZJJws0u^yNYALwebkm1GU@Bn=?R+S=Ie}mY1C@
khI}#{CfB<hg>`TQ9hF7l;2`KW23!{77#2aY+m{^NfR*DN~HZ2sq#UWpM<SV>8G2B;eb!#T}qKp0zJDomBI7+LO6%{C`qRV!6gX$_ojOL8v|X25^k-l
1WW@IG`ahV#V4hMR}FN_3&$ti3m6wT8ITLtX~XXrexZvqT_HL$=k{ttNW*#H|FXTeU41Wn^{N+L$cZKHH3zQ&AdGWR90%NUOzn~6b{#Ag;dZ~vq*<21
3medBdub4*ciBM0zQRFHWXREiT24Hc3xwQG9^>{=EJ*uDMg%bZg`1H3vPBDMc6^9Br&#kLk|rUsjsyu+{**#7j#p08lKtjL(|JU0{Dheo5S1R$EyQiq
p{R=O#i%J7GTdWP9)WW+Ydaj#e~pnY;Kn4R8(AYCiiFwCQK7|=D2urK76da!q&?NcF$^+~285WOpDeu;t3e-6y*HoJKVcl!bAQ_P+qqd28E{?fwl8;+
uF4f~IvUCcVMEmbS(VY8E7L0xuf*;F^+ZaTfJyNR_O}Rym6@{5V=#{%Bz_{yq7o$L`Q^&nAVXJ<Lrh{9LI}@O=yGAdIrQGKcz>S<Pah$m`@GPBo)_5f
iPC)jWN!~t8UL!TZMoecwFtdk`AI45H?{B9Af#8w{gJ#xuW>HwEz{{x_rH0bPX*Op%x_0r6(TmqV-7a}F`L6U{L3<G00Eq_0+s$V^gL+bvBYQl0ssI2
00dcD
"""),
}


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
