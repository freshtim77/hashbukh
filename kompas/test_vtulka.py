# -*- coding: utf-8 -*-
"""
тестовый скрипт: проверка связки python + КОМПАС-3D v24.
строит простую втулку: наружный диаметр 50, внутренний 20, высота 20 мм.

запуск: открой КОМПАС (можно и не открывать, скрипт сам его запустит),
потом в командной строке:  python test_vtulka.py
"""

import sys
import traceback

# ---------- параметры детали (меняй тут) ----------
D_OUT = 50.0       # наружный диаметр, мм
D_IN = 20.0        # внутренний диаметр, мм
HEIGHT = 20.0      # высота, мм
NAME = "Втулка тестовая"
MARKING = "ТЕСТ.001"
MATERIAL = "Сталь 45 ГОСТ 1050-2013"
DENSITY = 7.82     # г/см3
# ---------------------------------------------------


def connect():
    """подключение к КОМПАСу через COM (стандартная шапка макросов КОМПАСа)."""
    import pythoncom
    from win32com.client import Dispatch, gencache

    # константы API5
    const = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    const_3d = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants

    # объект API5
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch
        )
    )
    kompas.Visible = True
    return kompas, const, const_3d


def build(kompas, const, const_3d):
    # новый документ-деталь
    doc = kompas.Document3D()
    doc.Create(False, True)  # (невидимый=False, деталь=True)
    part = doc.GetPart(const_3d.pTop_Part)

    # эскиз на плоскости XY: две концентрические окружности -> кольцо
    sketch = part.NewEntity(const_3d.o3d_sketch)
    sk_def = sketch.GetDefinition()
    sk_def.SetPlane(part.GetDefaultEntity(const_3d.o3d_planeXOY))
    sketch.Create()

    doc2d = sk_def.BeginEdit()
    doc2d.ksCircle(0, 0, D_OUT / 2, 1)  # стиль 1 = основная линия
    doc2d.ksCircle(0, 0, D_IN / 2, 1)
    sk_def.EndEdit()

    # выдавливание на высоту
    extr = part.NewEntity(const_3d.o3d_bossExtrusion)
    ex_def = extr.GetDefinition()
    ex_def.directionType = const_3d.dtNormal
    ex_def.SetSideParam(True, const_3d.etBlind, HEIGHT, 0, False)
    ex_def.SetSketch(sketch)
    extr.Create()

    # свойства детали
    part.name = NAME
    part.marking = MARKING
    try:
        part.SetMaterial(MATERIAL, DENSITY)
    except Exception:
        print("! материал не проставился, это не страшно, можно задать руками")
    part.Update()

    return doc


def main():
    print("подключаюсь к КОМПАСу...")
    try:
        kompas, const, const_3d = connect()
    except ImportError:
        print("\nне найден pywin32. выполни в командной строке:\n    pip install pywin32\n")
        return 1
    except Exception:
        print("\nне получилось подключиться к КОМПАСу. ошибка:\n")
        traceback.print_exc()
        return 1

    print("подключился, строю втулку...")
    try:
        build(kompas, const, const_3d)
    except Exception:
        print("\nошибка при построении (скинь этот текст в чат):\n")
        traceback.print_exc()
        return 1

    print("\nготово! втулка Ø{:g}/Ø{:g} x {:g} мм построена.".format(D_OUT, D_IN, HEIGHT))
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
