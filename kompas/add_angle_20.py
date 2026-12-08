# -*- coding: utf-8 -*-
"""
добавляет угловой размер 20° (скос крюка) в ОТКРЫТЫЙ чертёж зажима.

как пользоваться:
  1. открой в КОМПАСе "04.054.003 Зажим.cdw" (он должен быть активным окном)
  2. python add_angle_20.py
  3. сохрани чертёж (Ctrl+S)

если не получится — скопируй весь вывод из консоли и скинь в чат.
"""

import sys
import traceback

H_BEVEL = 15.0      # вершина угла: точка (0, 15) — начало скоса на левом торце
BEVEL_ANGLE = 20.0
DIM_RADIUS = 20.0   # радиус размерной дуги (дуга встанет над крюком)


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
    return kompas, app, api7, c


def way_api5(kompas, c, d2):
    """угловой размер через API5: ksAngDimension."""
    p = kompas.GetParamStruct(c.ko_ADimParam)
    p.Init()

    s = p.GetSPar()
    s.Init()
    s.xc = 0.0
    s.yc = H_BEVEL
    s.ang1 = 90.0 - BEVEL_ANGLE   # направление скоса
    s.ang2 = 90.0                 # вертикаль (левый торец)
    s.rad = DIM_RADIUS
    try:
        s.dir = 1                 # против часовой: от ang1 к ang2
    except Exception:
        pass

    dp = p.GetDPar()
    dp.Init()

    tp = p.GetTPar()
    try:
        tp.Init(False)
    except Exception:
        tp.Init()
    flag = getattr(c, "_AUTONOMINAL", None)
    if flag is not None:
        tp.SetBitFlagValue(flag, True)

    ref = d2.ksAngDimension(p)
    if not ref:
        raise RuntimeError("ksAngDimension вернул 0, код ошибки КОМПАСа: {}".format(kompas.ksReturnResult()))


def way_api7(api7, app):
    """угловой размер через API7: AngleDimensions."""
    doc = api7.IKompasDocument2D(app.ActiveDocument)
    view = doc.ViewsAndLayersManager.Views.ActiveView
    sc = api7.ISymbols2DContainer(view)
    a = sc.AngleDimensions.Add()
    try:
        a.Xc, a.Yc = 0.0, H_BEVEL
        a.Angle1 = 90.0 - BEVEL_ANGLE
        a.Angle2 = 90.0
        a.Radius = DIM_RADIUS
        a.Update()
    except Exception:
        # для диагностики: какие свойства реально есть у объекта
        props = sorted(set(getattr(a, "_prop_map_get_", {}).keys()))
        print("    свойства IAngleDimension:", ", ".join(props) or "(не удалось прочитать)")
        raise


def main():
    try:
        kompas, app, api7, c = connect()
    except Exception:
        print("не получилось подключиться к КОМПАСу:")
        traceback.print_exc()
        return 1

    d2 = kompas.ActiveDocument2D()
    if not d2:
        print("нет открытого чертежа. открой '04.054.003 Зажим.cdw' и запусти ещё раз.")
        return 1
    try:
        d2.ksOpenView(1)  # делаем текущим вид с деталью
    except Exception:
        pass

    print("способ 1 (API5)...")
    try:
        way_api5(kompas, c, d2)
        print("  готово! размер 20° добавлен. сохрани чертёж (Ctrl+S).")
        return 0
    except Exception:
        traceback.print_exc()

    print("\nспособ 2 (API7)...")
    try:
        way_api7(api7, app)
        print("  готово! размер 20° добавлен. сохрани чертёж (Ctrl+S).")
        return 0
    except Exception:
        traceback.print_exc()

    print("\nоба способа не сработали — скинь весь этот текст в чат.")
    return 1


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
