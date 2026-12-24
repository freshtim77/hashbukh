# -*- coding: utf-8 -*-
"""
Кондуктор — 3D-сборка в КОМПАС-3D v24.

что делает:
  собирает "<обозначение> Кондуктор.a3d": корпус, винт, зажим, пластина
  и стандартные изделия — 4 винта М6 и 2 штифта Ø5 (держат пластину), 4 кондукторные втулки в пластине.

перед запуском рядом со скриптом должны лежать модели:
  "04.054.001 Корпус.m3d"          (korpus.py)
  "04.054.002 Винт.m3d"            (vint.py)
  "04.054.003 Зажим.m3d"           (zazhim.py)
  "04.054.004 Пластина.m3d"        (plastina.py)
  "Винт М6х10 ГОСТ 1491-80.m3d", "Втулка П 2,5х9 ГОСТ 26238-93.m3d", "Втулка П 4х16 ГОСТ 26238-93.m3d",
  "Штифт 5х18 ГОСТ 3128-70.m3d"    (standart.py)
имена файлов берутся из этих же скриптов, поэтому они тоже должны лежать рядом.

запуск:  python sborka.py

как стоят детали (координаты корпуса: x — ось расточки, y — вверх, z — к нам):
  зажим вставлен в расточку до упора: его торец с крюком на x = -6, крюк вверх,
        внутренняя грань крюка прижата к торцу корпуса x = 5;
  винт  головкой влево, конец резьбы на x = 50 (заподлицо с правым торцом),
        буртик упирается в торец зажима;
  пластина лежит на корпусе (y = 50), заподлицо с ним по бокам и справа;
  винты М6 головками на дне цековок пластины, штифты утоплены на 1 мм, втулки сверху заподлицо
        с пластиной — места заданы в standart.py.
"""

import os
import sys
import traceback

import korpus
import plastina
import standart
import vint
import zazhim

HERE = os.path.dirname(os.path.abspath(__file__))

ASM_NAME = "Кондуктор"
ASM_MARKING = "04.054.000"        # ПРОВЕРЬ обозначение сборки

KORPUS, ZAZHIM, VINT, PLASTINA = [os.path.join(HERE, "{} {}.m3d".format(m.MARKING, m.NAME))
                                  for m in (korpus, zazhim, vint, plastina)]

problems = []


def warn(what):
    problems.append(what)
    print("  ! не получилось:", what)


def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    const_3d = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(
            api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    kompas.Visible = True
    return kompas, app, api7, const_3d


# ---------------------------------------------------------------------------
def insert(kompas, app, api7, c3, adoc, path, origin, ax_x=(1, 0, 0), ax_y=(0, 1, 0)):
    """вставить компонент из файла и поставить: origin — куда встаёт начало координат детали,
    ax_x / ax_y — куда смотрят оси X и Y детали в координатах сборки."""
    name = os.path.basename(path)
    if not os.path.exists(path):
        warn("нет файла {} — сначала запусти скрипт этой детали".format(name))
        return
    top = adoc.GetPart(c3.pTop_Part)
    if not adoc.SetPartFromFile(path, top, True):
        warn("вставка " + name)
        return

    # способ 1: API5 — последний компонент в коллекции
    try:
        coll = adoc.PartCollection(True)
        comp = coll.GetByIndex(coll.GetCount() - 1)
        pl = comp.GetPlacement()
        pl.SetOrigin(*origin)
        pl.SetAxes(ax_x[0], ax_x[1], ax_x[2], ax_y[0], ax_y[1], ax_y[2])
        comp.SetPlacement(pl)
        comp.UpdatePlacement()
        return
    except Exception:
        err1 = traceback.format_exc().splitlines()[-1]

    # способ 2: API7 — IPart7.Placement
    try:
        d7 = api7.IKompasDocument3D(app.ActiveDocument)
        parts = d7.TopPart.Parts
        p7 = parts.Part(parts.Count - 1)
        pl = p7.Placement
        pl.SetOrigin(*origin)
        pl.SetAxes(ax_x[0], ax_x[1], ax_x[2], ax_y[0], ax_y[1], ax_y[2])
        p7.Placement = pl
        p7.UpdatePlacement(True)
        p7.Update()
        return
    except Exception:
        err2 = traceback.format_exc().splitlines()[-1]
    warn("положение {} (поставь сопряжениями руками) — {} / {}".format(name, err1, err2))


def build_assembly(kompas, app, api7, c3):
    adoc = kompas.Document3D()
    adoc.Create(False, False)          # False = сборка

    # 1 корпус — первым, он фиксируется в начале координат
    insert(kompas, app, api7, c3, adoc, KORPUS, (0, 0, 0))
    # 2 зажим: торец с крюком на x = -6, ось на y = 20, крюк вверх
    insert(kompas, app, api7, c3, adoc, ZAZHIM, (-6, 20, 0))
    # 3 винт: его ось X смотрит от конца резьбы к головке -> в сборке влево (-X), конец на x = 50
    insert(kompas, app, api7, c3, adoc, VINT, (50, 20, 0), ax_x=(-1, 0, 0), ax_y=(0, 1, 0))
    # 4 пластина: лежит на корпусе
    insert(kompas, app, api7, c3, adoc, PLASTINA, (0, korpus.BODY_H, 0))
    # стандартные изделия: винты М6, втулки и штифты
    for item in standart.ITEMS:
        for place in item.places:
            insert(kompas, app, api7, c3, adoc, item.path, place)

    try:
        top = adoc.GetPart(c3.pTop_Part)
        top.name = ASM_NAME
        top.marking = ASM_MARKING
        top.Update()
    except Exception:
        warn("имя/обозначение сборки — задай руками")
    try:
        adoc.RebuildDocument()
    except Exception:
        pass
    path = os.path.join(HERE, "{} {}.a3d".format(ASM_MARKING, ASM_NAME))
    try:
        adoc.SaveAs(path)
        print("сохранено:", path)
    except Exception:
        warn("сохранение сборки (сохрани руками)")


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, app, api7, c3 = connect()
    except Exception:
        print("\nне получилось подключиться к КОМПАСу:\n")
        traceback.print_exc()
        return 1

    print("собираю {} {}...".format(ASM_MARKING, ASM_NAME))
    try:
        build_assembly(kompas, app, api7, c3)
    except Exception:
        print("\nошибка при сборке (скинь этот текст в чат):\n")
        traceback.print_exc()
        return 1

    if problems:
        print("\nготово, но вот что проверить / скинуть мне:")
        for p in problems:
            print("  -", p)
    else:
        print("\nготово!")
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
