# -*- coding: utf-8 -*-
"""
Кондуктор — спецификация в КОМПАС-3D (файл .spw), ГОСТ 2.106 форма 1.

создаёт рядом со скриптом "04.054.000 Кондуктор.spw":
  Документация  — Модель сборочной единицы (МСЕ), Сборочный чертеж (СБ)
  Детали        — 1 Корпус, 2 Винт, 3 Зажим, 4 Пластина
  Стандартные изделия — 5 винт М6х10 (4 шт.), 6 втулка П 4х16 (2 шт.), 7 штифт 5х18 (2 шт.)
у каждой детали два листа (чертёж и аксонометрия), поэтому в графе «Формат» стоит «*)»,
а сами форматы перечислены в «Примечании» — так требует ГОСТ 2.106.
и заполняет штамп. позиции те же, что на сборочном чертеже (берутся из sborka_drawing.py).

рядом должны лежать остальные скрипты кондуктора: korpus.py, vint.py, zazhim.py, plastina.py, standart.py,
sborka.py, korpus_drawings.py, plastina_drawings.py, sborka_drawing.py, oform7.py — из них берутся обозначения и названия.

штамп и рамка в спецификации видны только в режиме «Разметка страниц» (Вид → Разметка страниц).

запуск:  python specifikaciya.py
"""

import os
import sys
import traceback

import korpus
import korpus_drawings as K
import oform7 as O
import plastina
import sborka as S
import sborka_drawing as D
import standart
import vint
import zazhim

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = "{} {}".format(S.ASM_MARKING, S.ASM_NAME)

# ================= содержание =================
DOCS, PARTS, STD = "Документация", "Детали", "Стандартные изделия"
SECTIONS = {DOCS: 5, PARTS: 20, STD: 25}          # номера разделов в стандартном стиле; ниже сверяются с самим стилем
# раздел, формат, позиция, обозначение, наименование, количество, примечание
ROWS = [
    (DOCS, "А4", "", D.ISO_MARKING, D.ISO_TYPE, "", ""),
    (DOCS, "А3", "", D.MARKING, D.DOC_TYPE, "", ""),
] + sorted([
    (PARTS, "*)", str(D.POS_KORPUS), korpus.MARKING, korpus.NAME, "1", "*) А3, А4"),
    (PARTS, "*)", str(D.POS_VINT), vint.MARKING, vint.NAME, "1", "*) А4, А4"),
    (PARTS, "*)", str(D.POS_ZAZHIM), zazhim.MARKING, zazhim.NAME, "1", "*) А4, А4"),
    (PARTS, "*)", str(D.POS_PLASTINA), plastina.MARKING, plastina.NAME, "1", "*) А4, А4"),
], key=lambda r: int(r[2])) + [
    (STD, "", str(pos), "", item.name, str(item.count), "")
    for pos, item in ((D.POS_SCREW, standart.SCREW), (D.POS_SMALL, standart.SMALL), (D.POS_SLEEVE, standart.SLEEVE),
                      (D.POS_PIN, standart.PIN))
]
STAMP = {1: S.ASM_NAME, 2: S.ASM_MARKING, 9: K.GROUP, 110: K.DEVELOPER, 111: K.CHECKER}

# типы колонок (ksSpecificationColumnTypeEnum)
C_FORMAT, C_POS, C_MARK, C_NAME, C_COUNT, C_NOTE = COLUMNS = (1, 3, 4, 5, 6, 7)

# графы бланка по ГОСТ 2.106, форма 1 (ширина в мм) — только для запасного варианта линиями
GRID = [("Формат", 6), ("Зона", 6), ("Поз.", 8), ("Обозначение", 70), ("Наименование", 63), ("Кол.", 10),
        ("Примечание", 22)]
HEAD_H, ROW_H = 15.0, 8.0

problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def last_error():
    return traceback.format_exc().splitlines()[-1]


def cells(row):
    """что писать в колонки: [(тип колонки, текст), ...] — пустые пропускаем."""
    return [(t, s) for t, s in zip(COLUMNS, row[1:]) if s]


# ---------- способ 1: API7 ----------
def section_numbers(descr):
    """номера разделов по их именам из стиля спецификации; если стиль не прочитался — стандартные."""
    res = dict(SECTIONS)
    try:
        secs = descr.SpecificationStyle.Sections
        for i in range(secs.Count):
            sec = secs.Item(i)
            if str(sec.Name).strip() in res:
                res[str(sec.Name).strip()] = int(sec.Number)
    except Exception:
        pass
    return res


def spc_object(api7, obj):
    """строка спецификации как ISpecificationObject: у него колонки и Update()."""
    try:
        return api7.ISpecificationObject(obj)
    except Exception:
        return obj


def fill_api7(api7, doc):
    descr = doc.SpecificationDescriptions.Active
    base = descr.BaseObjects
    nums = section_numbers(descr)
    # в бланке КОМПАСа после каждого раздела оставлены 2 запасные позиции: крепёж шёл с 7, а на сборочном он с 5
    tuning = descr.SpecificationTuning
    for i in range(tuning.Sections.Count):
        tuning.Sections.Item(i).ReserveStringCount = 0
    tuning.Update()
    done = []
    try:
        for row in ROWS:
            obj = base.Add(nums[row[0]], 0)
            if obj is None:
                raise RuntimeError("раздел «{}» ({}) не дал создать строку".format(row[0], nums[row[0]]))
            so = spc_object(api7, obj)
            done.append(so)
            for typ, text in cells(row):
                so.Columns.Column(typ, 1, 0).Text.Str = text
            if row[2]:
                try:
                    so.IncrementPosition = True          # следующая строка — следующая позиция
                except Exception:
                    pass
            if not so.Update():
                raise RuntimeError("Update() = False на строке «{}»".format(row[4]))
    except Exception:
        for so in done:                                  # не оставлять половину таблицы для способа 2
            try:
                so.Delete()
            except Exception:
                pass
        raise


# ---------- способ 2: API5 ----------
def fill_api5(kompas):
    spc = kompas.SpcActiveDocument().GetSpecification()
    for row in ROWS:
        if not spc.ksSpcObjectCreate("", 0, SECTIONS[row[0]], 0, 0, 0):
            raise RuntimeError("ksSpcObjectCreate = 0 на строке «{}»".format(row[4]))
        for typ, text in cells(row):
            spc.ksSetSpcObjectColumnText(typ, 1, 0, text)
        if not spc.ksSpcObjectEnd():
            raise RuntimeError("ksSpcObjectEnd = 0 на строке «{}»".format(row[4]))


def read_back(api7, doc):
    """прочитать строки обратно из документа и сверить: [(тип колонки -> текст), ...]."""
    base = doc.SpecificationDescriptions.Active.BaseObjects
    got = []
    for i in range(base.Count):
        so = spc_object(api7, base.Item(i))
        line = {}
        for typ in COLUMNS:
            try:
                line[typ] = " ".join(str(so.Columns.Column(typ, 1, 0).Text.Str or "").split())   # перенос = пробел
            except Exception:
                line[typ] = ""
        got.append(line)
    return got


def check(api7, doc):
    try:
        got = {line[C_NAME]: line for line in read_back(api7, doc)}
    except Exception:
        warn("прочитать строки обратно ({}) — глянь таблицу глазами".format(last_error()))
        return
    print("  в спецификации:")
    for line in got.values():
        print("    {:3} {:2} {:15} {:25} {:2} {}".format(*[line[t] for t in COLUMNS]))
    for row in ROWS:
        line = got.get(row[4])
        if line is None:
            warn("в таблице нет строки «{}»".format(row[4]))
            continue
        for typ, text in cells(row):
            if line[typ] != text:
                warn("строка «{}»: должно быть «{}», а стоит «{}»".format(row[4], text, line[typ]))


# ---------- способ 3: таблица линиями на листе А4 ----------
def draw_table(d2, x0, top, bottom):
    """бланк ГОСТ 2.106 форма 1 отрезками: x0, top — левый верхний угол, bottom — до какой высоты тянуть строки."""
    xs = [x0]
    for _, w in GRID:
        xs.append(xs[-1] + w)
    y = top - HEAD_H
    d2.ksLineSeg(xs[0], y, xs[-1], y, 1)
    n = int((y - bottom) / ROW_H + 1e-6)
    for i in range(1, n + 1):
        d2.ksLineSeg(xs[0], y - i * ROW_H, xs[-1], y - i * ROW_H, 2)
    for x in xs[1:-1]:
        d2.ksLineSeg(x, top, x, y - n * ROW_H, 1)
    for (title, w), x in zip(GRID, xs):
        if w < 9:                                         # узкие графы — заголовок вертикально
            d2.ksText(x + w / 2 + 1.2, top - HEAD_H + 1, 90, 3.5, 1, 0, title)
        else:
            d2.ksText(x + max(0.8, (w - len(title) * 2.3) / 2), top - HEAD_H / 2 - 1.7, 0, 3.5, 1, 0, title)

    def put(line, col, s, h=5.0):
        narrow = min(1.0, (GRID[col][1] - 1.6) / O.text_w(s, h))     # длинное сужаем, чтобы не вылезло за графу
        d2.ksText(xs[col] + 0.8, y - line * ROW_H + 1.6, 0, h, narrow, 0, s)

    line, section = 0, None
    for sec, fmt, pos, mark, name, count, note in ROWS:
        if sec != section:                                # пустая строка, заголовок раздела, пустая строка
            section = sec
            line += 2
            tx, ty = xs[4] + (GRID[4][1] - len(sec) * 3.0) / 2, y - line * ROW_H
            d2.ksText(tx, ty + 1.6, 0, 5.0, 1, 0, sec)
            d2.ksLineSeg(tx, ty + 1.0, tx + len(sec) * 3.0, ty + 1.0, 2)
            line += 1
        line += 1
        tail = ""
        if " ГОСТ " in name and O.text_w(name) > GRID[4][1]:
            name, tail = name.split(" ГОСТ ")
            tail = "ГОСТ " + tail
        for col, s, h in ((0, fmt, 3.5), (2, pos, 5.0), (3, mark, 5.0), (4, name, 5.0), (5, count, 5.0), (6, note, 3.5)):
            if s:
                put(line, col, s, h)
        if tail:                                          # «ГОСТ ...» не влез — на следующую строку
            line += 1
            put(line, 4, tail, 5.0)


def drawn_variant(kompas, app, api7, c):
    doc, _ = K.new_drawing(app, api7, c)
    draw_table(kompas.ActiveDocument2D(), 20.0, 292.0, 62.0)
    K.fill_stamp(kompas, doc, c, STAMP)
    save(doc, os.path.join(HERE, FILE + " - спецификация.cdw"))


def save(doc, path):
    try:
        doc.SaveAs(path)
        print("  сохранено:", path)
    except Exception:
        warn("сохранение (закрой старый файл и запусти ещё раз, или сохрани руками)")


def make_specification(kompas, app, api7, c):
    print("спецификация...")
    doc = None
    try:
        doc = app.Documents.AddWithDefaultSettings(K.const(c, ["ksDocumentSpecification"], 3), True)
        if doc is None:
            raise RuntimeError("документ не создался")
        try:
            fill_api7(api7, doc)
        except Exception:
            print("  (через API7 не вышло: {} — пробую через API5)".format(last_error()))
            fill_api5(kompas)
    except Exception:
        warn("таблица инструментом КОМПАСа ({}) — рисую бланк линиями на А4".format(last_error()))
        if doc is not None:
            try:
                doc.Close(0)                              # пустую не сохраняем
            except Exception:
                pass
        drawn_variant(kompas, app, api7, c)
        return
    try:
        api7.ISpecificationDocument(doc).RebuildDocument()       # позиции КОМПАС расставляет при перестроении
    except Exception:
        pass
    check(api7, doc)
    try:
        stamp = doc.LayoutSheets.Item(0).Stamp
        for col, txt in STAMP.items():
            stamp.Text(col).Str = txt
        stamp.Update()
    except Exception:
        warn("штамп спецификации ({}) — заполни в режиме «Разметка страниц»".format(last_error()))
    save(doc, os.path.join(HERE, FILE + ".spw"))


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c = K.connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1
    try:
        make_specification(kompas, app, api7, c)
    except Exception:
        print("\nошибка (скинь этот текст в чат):\n")
        traceback.print_exc()

    problems.extend(K.problems)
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
