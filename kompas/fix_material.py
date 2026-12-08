# -*- coding: utf-8 -*-
"""
ставит материал во ВСЕ открытые в КОМПАСе документы:
  - в детали (.m3d) — материал детали (с плотностью);
  - в чертежах (.cdw) — графа «материал» в штампе.
потом сохраняет их.

как пользоваться:
  1. открой в КОМПАСе модель и оба чертежа зажима
  2. python fix_material.py
"""

import sys
import traceback

MATERIAL = "Сталь 10 ГОСТ 1050-2013"
DENSITY = 7.85


def connect():
    import pythoncom
    from win32com.client import Dispatch, gencache

    c = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    c3 = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants
    api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas = api5.KompasObject(
        Dispatch("Kompas.Application.5")._oleobj_.QueryInterface(
            api5.KompasObject.CLSID, pythoncom.IID_IDispatch))
    app = api7.IApplication(
        Dispatch("Kompas.Application.7")._oleobj_.QueryInterface(
            api7.IApplication.CLSID, pythoncom.IID_IDispatch))
    return kompas, app, c, c3


def main():
    print("материал, который будет проставлен:", MATERIAL)
    try:
        kompas, app, c, c3 = connect()
    except Exception:
        print("не получилось подключиться к КОМПАСу:")
        traceback.print_exc()
        return 1

    docs = app.Documents
    if docs.Count == 0:
        print("в КОМПАСе нет открытых документов — открой модель и чертежи.")
        return 1

    # сначала детали, потом чертежи (чтобы чертежи подхватили новый материал из модели)
    items = [docs.Item(i) for i in range(docs.Count)]
    part_type = getattr(c, "ksDocumentPart", 4)
    drw_type = getattr(c, "ksDocumentDrawing", 1)
    items.sort(key=lambda d: 0 if d.DocumentType == part_type else 1)

    for doc in items:
        name = doc.Name
        try:
            doc.Active = True
            if doc.DocumentType == part_type:
                part = kompas.ActiveDocument3D().GetPart(c3.pTop_Part)
                part.SetMaterial(MATERIAL, DENSITY)
                part.Update()
                doc.Save()
                print("  деталь:", name, "— материал поставлен, сохранено")
            elif doc.DocumentType == drw_type:
                try:
                    doc.RebuildDocument()  # обновить ассоциативные виды из модели
                except Exception:
                    pass
                stamp = doc.LayoutSheets.Item(0).Stamp
                stamp.Text(3).Str = MATERIAL
                stamp.Update()
                doc.Save()
                print("  чертёж:", name, "— штамп обновлён, сохранено")
            else:
                print("  пропускаю:", name)
        except Exception:
            print("  ! ошибка в", name)
            traceback.print_exc()

    print("\nготово.")
    return 0


if __name__ == "__main__":
    code = main()
    input("\nнажми Enter, чтобы закрыть окно...")
    sys.exit(code)
