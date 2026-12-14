# -*- coding: utf-8 -*-
"""
Оформление чертежа «родными» инструментами КОМПАС-3D (API7), а не отрезками:
  - допуск формы/расположения (рамка с ответвлением-стрелкой)   — ITolerance
  - обозначение базы                                              — IBase
  - шероховатость поверхности                                     — IRough
  - неуказанная шероховатость в правом верхнем углу «√Rz 20 (√)»  — ISpecRough
  - технические требования над штампом                            — ITechnicalDemand

у каждого объекта есть запасной вариант: если API отказал, рисуется по-старому линиями и в консоль
пишется предупреждение — такой объект лучше потом заменить руками через меню «Обозначения».

номера спецзнаков КОМПАС (таблица спецзнаков, одинаковая в v21–v24):
  23 — цилиндричность, 26 — соосность, 27 — позиционный допуск, 28 — радиальное (торцовое) биение,
  29 — полное биение, 2 — Ø.
"""

import math
import traceback

SIGN_RUNOUT = 28
SIGN_POSITION = 27
SIGN_CYLINDRICITY = 23
SIGN_COAXIAL = 26

# спецзнаки КОМПАСа (через API в КОМПАС 23 символы Ø × ≥ уходят в кодировке 1251 и превращаются в Ш Ч ?)
SPEC = {"Ø": 2, "×": 4, "≥": 7}
TXT_SPECIAL = 0x11          # ksTItSpecialSymbol
H_NOTE = 3.5                # высота шрифта ТТ, мм (чтобы ТТ поместились над штампом)


def plain_text(s):
    return s.replace("Ø", "диам. ").replace("×", "x").replace("≥", ">=")


def fill_text(api7, itext, lines, height=None):
    """записать строки в IText; спецсимволы — элементами-спецзнаками. height — высота шрифта, мм."""
    if isinstance(lines, str):
        lines = [lines]
    try:
        try:
            itext.Clear()
        except Exception:
            pass
        for s in lines:
            tl = api7.ITextLine(itext.Add())
            parts, buf = [], ""
            for ch in s:
                if ch in SPEC:
                    if buf:
                        parts.append(buf)
                        buf = ""
                    parts.append(SPEC[ch])
                else:
                    buf += ch
            if buf:
                parts.append(buf)
            for p in parts:
                it = api7.ITextItem(tl.Add())
                if isinstance(p, int):
                    it.ItemType = TXT_SPECIAL
                    it.Number = p
                else:
                    it.ItemType = 0
                    it.Str = p
                if height:
                    try:
                        api7.ITextFont(it).Height = height
                    except Exception:
                        pass
                try:
                    it.Update()
                except Exception:
                    pass
        return True
    except Exception:
        itext.Str = "\n".join(plain_text(x) for x in lines)
        return False


# ksTablePointEnum — точка рамки, от которой идёт ответвление
TP_LEFT_BOTTOM, TP_LEFT_CENTER, TP_UP_CENTER, TP_RIGHT_CENTER, TP_BOTTOM_CENTER = 1, 2, 4, 6, 8
ARROW = 2                  # ksArrowEnum: ksLeaderArrow — обычная стрелка
LEADER_POINT = 1           # ksArrowEnum: ksLeaderPoint — точка на конце линии-выноски
BRAND_LEADER, MARK_LEADER = 22, 23    # ksDrBrandLeader / ksDrMarkerLeader (ILeaders.Add)


def _arrow_type(arrow):
    if isinstance(arrow, bool):
        return ARROW if arrow else 0
    return int(arrow)


def _put(obj, name, value):
    """записать свойство, только если оно реально есть у интерфейса (makepy молча 'проглатывает' лишнее)."""
    if name in getattr(type(obj), "_prop_map_put_", {}):
        setattr(obj, name, value)
        return True
    return False


def _last(exc_info=None):
    return traceback.format_exc().splitlines()[-1]


class Tools(object):
    """инструменты оформления в текущем виде. manual — объект со старыми ручными функциями
    (tol_frame, datum, rough, ...) для запасного варианта."""

    def __init__(self, kompas, api7, c, d2, view7, warn, manual):
        self.kompas, self.api7, self.c, self.d2 = kompas, api7, c, d2
        self.warn, self.manual = warn, manual
        self.sc = api7.ISymbols2DContainer(view7)
        self.off = self._calibrate()

    # ---------- габарит объекта (API5) в координатах вида ----------
    def _rect(self, ref):
        rp = self.kompas.GetParamStruct(self.c.ko_RectParam)   # у ksRectParam нет Init()
        if not self.d2.ksGetObjGabaritRect(ref, rp):
            raise RuntimeError("ksGetObjGabaritRect = 0")
        b, t = rp.GetpBot(), rp.GetpTop()
        if not hasattr(b, "x"):                  # голый IDispatch — оборачиваем
            from win32com.client import Dispatch
            b, t = Dispatch(b), Dispatch(t)
        x1, y1, x2, y2 = b.x, b.y, t.x, t.y
        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))

    def _calibrate(self):
        """габарит в API5 может отдаваться в системе листа — меряем сдвиг на временном отрезке."""
        try:
            ref = self.d2.ksLineSeg(0.0, 0.0, 10.0, 10.0, 1)
            x1, y1, _, _ = self._rect(ref)
            self.d2.ksDeleteObj(ref)
            return (x1, y1)
        except Exception:
            return (0.0, 0.0)

    def _shift_to(self, obj, x, y):
        """на сколько сдвинуть объект API7, чтобы левый нижний угол его габарита встал в (x, y)
        координат вида. возвращает (dx, dy, ширина, высота)."""
        x1, y1, x2, y2 = self._rect(obj.Reference)
        x1, x2 = x1 - self.off[0], x2 - self.off[0]
        y1, y2 = y1 - self.off[1], y2 - self.off[1]
        return x - x1, y - y1, x2 - x1, y2 - y1

    def _move(self, obj, dx, dy):
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            self.d2.ksMoveObj(obj.Reference, dx, dy)

    # ---------- допуск формы / расположения ----------
    def _sign_cell(self, line, sign):
        """спецзнак в ячейку: элементом текста (надёжно), иначе строкой с кодом спецзнака."""
        try:
            line.Str = ""
            it = self.api7.ITextItem(line.Add())
            it.ItemType = getattr(self.c, "ksTItSpecialSymbol", 0x11)
            it.Number = sign
            try:
                it.Update()
            except Exception:
                pass
        except Exception:
            line.Str = "@{}~".format(sign)

    def _fill_tol_table(self, tol, sign, cells):
        tp = self.api7.IToleranceParam(tol)
        _put(tp, "BasePointPos", TP_LEFT_BOTTOM)
        _put(tp, "Vertical", False)
        try:
            tab = self.api7.ITable(tp.Table)
            if tab.RowsCount < 1:
                tab.AddRow(-1, True)
            need = 1 + len(cells)
            for _ in range(10):
                if tab.ColumnsCount >= need:
                    break
                tab.AddColumn(tab.ColumnsCount - 1, True)
            if tab.ColumnsCount < need:
                raise RuntimeError("в таблице допуска не добавились графы")
            for _ in range(10):                      # лишние пустые графы — убрать
                if tab.ColumnsCount <= need:
                    break
                tab.DeleteColumn(tab.ColumnsCount - 1)
            for col in range(need):
                cell = self.api7.ITableCell(tab.Cell(0, col))
                line = self.api7.ITextLine(cell.Text)
                if col == 0:
                    self._sign_cell(line, sign)
                else:
                    line.Str = cells[col - 1]
        except Exception:
            # запасной путь: свойства самого допуска (знак, значение, базы)
            tp.Sign = sign
            tp.Value = cells[0]
            for i, b in enumerate(cells[1:3], start=1):
                setattr(tp, "BaseValue{}".format(i), b)
        return tp

    def tolerance(self, sign, cells, x, y, target, branch_from=TP_BOTTOM_CENTER, manual_args=None, anchor="lb"):
        """рамка допуска с левым нижним углом в (x, y), ответвление со стрелкой в точку target
        (target=None — рамка без ответвления, например под полкой выноски).
        cells — ["0,03", "Б"]: значение, затем базы."""
        tol = None
        try:
            tol = self.sc.Tolerances.Add()
            self._fill_tol_table(tol, sign, cells)
            tol.Update()
            # габарит одной таблицы -> сдвиг; ответвление ставим «до сдвига», а сдвигаем
            # всё вместе последним действием (чтобы Update() API7 не вернул старое положение)
            dx, dy, w, h = self._shift_to(tol, x, y)
            if anchor == "lt":                       # (x, y) — левый верхний угол рамки
                dy -= h
            if target is not None:
                br = self.api7.IBranchs(tol)
                tx, ty = target[0] - dx, target[1] - dy
                ok = br.AddBranchByPoint(0, tx, ty)
                if not ok:
                    ok = br.AddBranchByPoint(-1, tx, ty)
                if not ok:
                    raise RuntimeError("AddBranchByPoint = False")
                try:
                    tol.SetBranchPos(0, branch_from)
                except Exception:
                    pass
                try:
                    tol.SetArrowType(0, ARROW)
                except Exception:
                    pass
                tol.Update()
            self._move(tol, dx, dy)
            return w
        except Exception:
            self.warn("допуск «{}» через инструмент не вышел ({}) — нарисован линиями, лучше заменить "
                      "через Обозначения → Допуск формы".format(" ".join(cells), _last()))
            if tol is not None:
                try:
                    tol.Delete()
                except Exception:
                    pass
            if manual_args is not None:
                manual_args()
            return None

    # ---------- база ----------
    def base(self, letter, x0, y0, bx, by, manual_args=None):
        """знак базы: треугольник на поверхности в (x0, y0), рамка с буквой в (bx, by)."""
        b = None
        try:
            b = self.sc.Bases.Add()
            _put(b, "AutoSorted", False)
            b.X0, b.Y0 = x0, y0
            b.BranchX, b.BranchY = bx, by
            try:
                self.api7.IText(b.Text).Str = letter
            except Exception:
                pass
            b.Update()
            try:                                     # та же страховка, что у шероховатости
                rect = self._view_rect(b)
                if not self._inside(rect, x0, y0) and self._inside(rect, 0.0, 0.0):
                    self._move(b, x0, y0)
            except Exception:
                pass
            return True
        except Exception:
            self.warn("база «{}» через инструмент не вышла ({}) — нарисована линиями, лучше заменить "
                      "через Обозначения → Обозначение базы".format(letter, _last()))
            if b is not None:
                try:
                    b.Delete()
                except Exception:
                    pass
            if manual_args is not None:
                manual_args()
            return False

    # ---------- шероховатость ----------
    def _view_rect(self, obj):
        x1, y1, x2, y2 = self._rect(obj.Reference)
        return (x1 - self.off[0], y1 - self.off[1], x2 - self.off[0], y2 - self.off[1])

    @staticmethod
    def _inside(rect, x, y, tol=0.6):
        return rect[0] - tol <= x <= rect[2] + tol and rect[1] - tol <= y <= rect[3] + tol

    def _anchor_shift(self, obj, x, y):
        """после Update(): если объект встал не в (x, y), а в начало координат вида (так бывает
        у знаков без выноски), возвращает нужный сдвиг (x, y); если на месте — (0, 0)."""
        rect = self._view_rect(obj)
        if self._inside(rect, x, y):
            return 0.0, 0.0
        if self._inside(rect, 0.0, 0.0):
            return x, y
        raise RuntimeError("объект встал непонятно куда: габарит {:.1f},{:.1f}..{:.1f},{:.1f}".format(*rect))

    @staticmethod
    def _add_branch(obj_branchs, x, y):
        ok = obj_branchs.AddBranchByPoint(0, x, y)
        if not ok:
            ok = obj_branchs.AddBranchByPoint(-1, x, y)
        if not ok:
            raise RuntimeError("AddBranchByPoint = False")

    def _new_rough(self, value, sign_type):
        r = self.sc.Roughs.Add()
        rp = self.api7.IRoughParams(r)
        for name, val in (("SignType", sign_type), ("ProcessingByContour", False)):
            try:
                setattr(rp, name, val)
            except Exception:
                pass
        rp.RoughParamText.Str = value
        return r, rp

    @staticmethod
    def _drop(obj):
        if obj is not None:
            try:
                obj.Delete()
            except Exception:
                pass

    def _rough_plain(self, x, y, value, ang, sign_type):
        """знак без выноски остриём в (x, y). поворот — только если ang != 0 (в КОМПАС 23 у IRough
        нет свойства Angle, поэтому вертикальные поверхности оформляем знаком на выноске)."""
        r = None
        try:
            r, rp = self._new_rough(value, sign_type)
            try:
                br = self.api7.IBranchs(r)
                br.X0, br.Y0 = x, y
            except Exception:
                pass
            try:
                r.BranchX0, r.BranchY0 = x, y
            except Exception:
                pass
            if ang:
                r.Angle = (r.Angle + ang) % 360.0
            r.Update()
            dx, dy = self._anchor_shift(r, x, y)
            self._move(r, dx, dy)
            return True
        except Exception:
            self._drop(r)
            raise

    def _shelf_right(self, rp):
        """включить у знака полку вправо (без полки КОМПАС не даёт добавить знаку выноску —
        отсюда «AddBranchByPoint = False» в прошлый раз)."""
        for v in (getattr(self.c, "ksLSRight", None), 1):
            if v is None:
                continue
            try:
                rp.ShelfDirection = v
                return True
            except Exception:
                continue
        return False

    def _rough_check(self, r, x, y, target):
        rect = self._view_rect(r)
        if not (self._inside(rect, target[0], target[1], 1.5) and self._inside(rect, x, y, 2.0)):
            raise RuntimeError("знак встал не туда: габарит {:.1f},{:.1f}..{:.1f},{:.1f}".format(*rect))

    def _rough_leader(self, x, y, value, target, sign_type):
        """знак шероховатости на полке собственной линии-выноски — ОДИН объект «Шероховатость».
        проверено на КОМПАС 23 (diag_rough.py, опыт 12): порядок важен —
        1) ShelfDirection = 1 (полка вправо; 2 — вверх, -1 — влево), 2) BranchX0/Y0 = точка на поверхности
        (там стрелка), 3) LeaderLength/LeaderAngle — ножка от поверхности до начала полки (x, y).
        знак встаёт на полку: x..x+~28, y..y+~9 (при тексте 5 мм)."""
        r = None
        try:
            r, rp = self._new_rough(value, sign_type)
            rp.ShelfDirection = 1
            r.BranchX0, r.BranchY0 = target
            rp.LeaderLength = math.hypot(x - target[0], y - target[1])
            rp.LeaderAngle = math.degrees(math.atan2(y - target[1], x - target[0])) % 360.0
            r.Update()
            self._rough_check(r, x, y, target)
            return True
        except Exception:
            self._drop(r)
            raise

    def _rough_diag(self):
        """один раз печатаем, что умеет знак шероховатости в этой версии КОМПАСа (для доводки)."""
        if getattr(self, "_diag_done", False):
            return
        self._diag_done = True
        try:
            r = self.sc.Roughs.Add()
            rp = self.api7.IRoughParams(r)
            print("    [диагностика] IRough:", sorted(getattr(type(r), "_prop_map_put_", {}).keys()))
            print("    [диагностика] IRoughParams:", sorted(getattr(type(rp), "_prop_map_put_", {}).keys()))
            try:
                print("    [диагностика] ShelfDirection по умолчанию:", rp.ShelfDirection)
            except Exception:
                pass
            names = {}
            for dct in getattr(self.c, "__dicts__", []):
                for k, v in dct.items():
                    if k.startswith("ksLS") or "Shelf" in k:
                        names[k] = v
            print("    [диагностика] константы полки:", names)
            self._drop(r)
        except Exception:
            pass

    def _rough_on_leader(self, x, y, value, target, sign_type):
        """вариант 3: линия-выноска инструментом (стрелка на поверхность, полка от (x, y) вправо)
        и знак шероховатости инструментом, стоящий остриём на этой полке."""
        if not self.leader(target[0], target[1], x, y, "\u00a0" * 11, quiet=True):
            raise RuntimeError("выноска под знак не встала")
        self._rough_plain(x + 3.0, y, value, 0.0, sign_type)
        return True

    def rough(self, x, y, value, ang=0.0, sign_type=0, leader_to=None, manual_args=None):
        """знак шероховатости. без выноски — остриём в (x, y), ang — поворот знака;
        с выноской (leader_to = точка на поверхности) — знак на полке, полка начинается в (x, y)
        и идёт вправо, стрелка в leader_to (ГОСТ 2.309: «на полке линии-выноски»)."""
        errs = []
        if leader_to is None:
            ways = [lambda: self._rough_plain(x, y, value, ang, sign_type)]
        else:
            ways = [lambda: self._rough_leader(x, y, value, leader_to, sign_type)]
        for way in ways:
            try:
                return way()
            except Exception:
                errs.append(_last())
        if leader_to is not None:
            # родной знак с выноской не встал — крайний случай: выноска + знак на её полке
            self.warn("шероховатость «{}»: знак с собственной выноской КОМПАС через API не принял ({}) — "
                      "поставлен знак на полке отдельной выноски; пришли мне вывод консоли".format(
                          value, " | ".join(errs)))
            self._rough_diag()
            try:
                return self._rough_on_leader(x, y, value, leader_to, sign_type)
            except Exception:
                errs.append(_last())
        self.warn("шероховатость «{}» через инструмент не вышла ({}) — нарисована линиями".format(
            value, " | ".join(errs)))
        if manual_args is not None:
            manual_args()
        return False

    # ---------- линия-выноска (Обозначения → Линия-выноска) ----------
    def _leader_text(self, ld, name):
        for get in (lambda: getattr(ld, "Get" + name)(0), lambda: getattr(ld, name)(0),
                    lambda: getattr(ld, name)):
            try:
                t = get()
                if t is not None:
                    return self.api7.IText(t)
            except Exception:
                continue
        raise RuntimeError("нет доступа к тексту выноски ({})".format(name))

    def leader(self, px, py, kx, ky, on, under=None, right=True, arrow=True, manual_args=None, quiet=False):
        """выноска: стрелка в (px, py), начало полки в (kx, ky), полка вправо/влево,
        on — текст над полкой, under — под полкой. arrow: True — стрелка, False — без стрелки,
        LEADER_POINT — точка (выноска, которая заканчивается на поверхности внутри контура)."""
        L = None
        try:
            L = self.sc.Leaders.Add(getattr(self.c, "ksDrLeader", 20))
            ld = self.api7.ILeader(L)
            br = self.api7.IBranchs(L)
            br.X0, br.Y0 = kx, ky
            self._add_branch(br, px, py)
            try:
                ld.ShelfDirection = 1 if right else -1
            except Exception:
                ld.SetShelfDirection(1 if right else -1)
            fill_text(self.api7, self._leader_text(ld, "TextOnShelf"), on)
            if under:
                fill_text(self.api7, self._leader_text(ld, "TextUnderShelf"), under)
            try:
                L.ArrowType = _arrow_type(arrow)
            except Exception:
                pass
            if not L.Update():
                raise RuntimeError("Update() = False")
            return True
        except Exception:
            if not quiet:
                self.warn("выноска «{}» через инструмент не вышла ({}) — нарисована линиями".format(on, _last()))
            if L is not None:
                try:
                    L.Delete()
                except Exception:
                    pass
            if manual_args is not None:
                manual_args()
            return False

    # ---------- знаки клеймения и маркирования (Обозначения → Обозначение клеймения / маркирования) ----------
    def _itext(self, obj, name):
        for get in (lambda: getattr(obj, name), lambda: getattr(obj, "Get" + name)()):
            try:
                t = get()
                if t is not None:
                    return self.api7.IText(t)
            except Exception:
                continue
        raise RuntimeError("нет доступа к тексту {}".format(name))

    def sign_leader(self, kind, px, py, sx, sy, on_branch=None, right=True, arrow=LEADER_POINT,
                    manual_args=None):
        """знак клеймения (kind="brand", треугольник) или маркирования (kind="mark", окружность) по
        ГОСТ 2.314: точка/стрелка в (px, py) на детали, линия-выноска к знаку, знак — у точки (sx, sy).
        on_branch — текст над наклонной ножкой (например «Кзи»)."""
        L = None
        what = "клеймения" if kind == "brand" else "маркирования"
        try:
            if kind == "brand":
                typ = getattr(self.c, "ksDrBrandLeader", BRAND_LEADER)
            else:
                typ = getattr(self.c, "ksDrMarkerLeader", getattr(self.c, "ksDrMarkLeader", MARK_LEADER))
            L = self.sc.Leaders.Add(typ)
            sl = self.api7.IBrandLeader(L) if kind == "brand" else self.api7.IMarkLeader(L)
            br = self.api7.IBranchs(L)
            br.X0, br.Y0 = sx, sy
            self._add_branch(br, px, py)
            if kind == "brand":
                try:
                    sl.Direction = bool(right)
                except Exception:
                    pass
            if on_branch:
                fill_text(self.api7, self._itext(sl, "TextOnBranch"), on_branch)
            # КОМПАС по умолчанию пишет в знак ссылку «п.1» — в исходном чертеже знаки пустые
            try:
                dt = self._itext(sl, "Designation")
                try:
                    dt.Clear()
                except Exception:
                    dt.Str = ""
            except Exception:
                pass
            try:
                self.api7.IBaseLeader(L).ArrowType = _arrow_type(arrow)
            except Exception:
                try:
                    L.ArrowType = _arrow_type(arrow)
                except Exception:
                    pass
            if not L.Update():
                raise RuntimeError("Update() = False")
            if kind == "brand":
                # знак должен стоять ПО ТУ сторону от точки sx, что просили (right — правее);
                # в КОМПАС 24 Direction=True поставил треугольник левее — проверяем по габариту и переворачиваем
                try:
                    rect = self._view_rect(L)
                    wrong = rect[2] < sx + 2.0 if right else rect[0] > sx - 2.0
                    if wrong:
                        sl.Direction = not bool(sl.Direction)
                        L.Update()
                except Exception:
                    pass
            if not getattr(self, "_sign_diag", False):
                self._sign_diag = True
                try:
                    print("    [диагностика] знак {}: габарит {:.1f},{:.1f}..{:.1f},{:.1f}; Direction={}".format(
                        what, *(self._view_rect(L) + (getattr(sl, "Direction", "?"),))))
                except Exception:
                    pass
            return True
        except Exception:
            self.warn("знак {} через инструмент не вышел ({}) — нарисован линиями; поставь его руками: "
                      "Обозначения → Обозначение {}".format(what, _last(), what))
            self._drop(L)
            if manual_args is not None:
                manual_args()
            return False

    # ---------- обозначение центра и осевая линия (Обозначения) ----------
    def centre(self, x, y, semi, two_axis=True, manual_args=None):
        m = None
        try:
            m = self.sc.CentreMarkers.Add()
            m.X, m.Y = x, y
            try:
                m.SignType = 2 if two_axis else 0    # ksCMTwoAxis / ksCMPlusPoint
            except Exception:
                pass
            try:
                m.SemiAxisAutoLength = False
            except Exception:
                pass
            try:
                m.SemiAxisLength = semi
            except Exception:
                pass
            if not m.Update():
                raise RuntimeError("Update() = False")
            return True
        except Exception:
            self.warn("обозначение центра через инструмент не вышло ({}) — нарисовано линиями".format(_last()))
            self._drop(m)
            if manual_args is not None:
                manual_args()
            return False

    def axis(self, x1, y1, x2, y2, manual_args=None):
        a = None
        try:
            a = self.sc.AxisLines.Add()
            a.X1, a.Y1, a.X2, a.Y2 = x1, y1, x2, y2
            if not a.Update():
                raise RuntimeError("Update() = False")
            return True
        except Exception:
            self.warn("осевая линия через инструмент не вышла ({}) — нарисована линией".format(_last()))
            self._drop(a)
            if manual_args is not None:
                manual_args()
            return False

    # ---------- радиальный и диаметральный размеры (Размеры) ----------
    def _dim_text(self, d, suffix=None, under=None, low=None, high=None, rect=False):
        t = self.api7.IDimensionText(d)
        if suffix:
            t.Suffix.Str = suffix
        if under:
            try:
                t.TextUnder.Str = under
            except Exception:
                t.Suffix.Str = (suffix or "") + " " + under
        if low or high:
            try:
                t.DeviationOn = True
                if high:
                    t.HighDeviation.Str = high
                if low:
                    t.LowDeviation.Str = low
            except Exception:
                t.Suffix.Str = (high or "") + (low or "") + (suffix or "")
        if rect:
            t.Rectangle = True

    def radial(self, xc, yc, r, ang, suffix=None, under=None, text_pos=None, manual_args=None,
               shelf=None, shelf_right=True, low=None, high=None):
        """радиус: центр (xc, yc), стрелка на дуге в направлении ang (°) от центра.
        shelf=(x, y) — надпись на полке, полка начинается в этой точке."""
        d = None
        try:
            d = self.sc.RadialDimensions.Add()
            d.Xc, d.Yc, d.Radius, d.Angle = xc, yc, r, ang
            self._dim_text(d, suffix=suffix, under=under, low=low, high=high)
            if shelf is not None:
                try:
                    dp = self.api7.IDimensionParams(d)
                    dp.TextType = 2                  # ksDTPOnShelf
                    dp.ShelfDirection = 1 if shelf_right else -1
                    d.ShelfX, d.ShelfY = shelf
                except Exception:
                    pass
            elif text_pos is not None:
                try:
                    self.api7.IDimensionParams(d).TextPos = text_pos
                except Exception:
                    pass
            if not d.Update():
                raise RuntimeError("Update() = False")
            return True
        except Exception:
            self.warn("радиус R{:g} через инструмент не вышел ({}) — нарисован линиями".format(r, _last()))
            if d is not None:
                try:
                    d.Delete()
                except Exception:
                    pass
            if manual_args is not None:
                manual_args()
            return False

    def chamfer(self, p1, p2, shelf, right=True, manual_args=None):
        """размер фаски 45° инструментом «Линейный размер» (вкладка «Размеры»): мерится катет фаски
        между p1 и p2 (по горизонтали), к значению — «×45°», надпись на полке от точки shelf."""
        d = None
        try:
            d = self.sc.LineDimensions.Add()
            d.X1, d.Y1 = p1
            d.X2, d.Y2 = p2
            d.X3, d.Y3 = (p1[0] + p2[0]) / 2.0, shelf[1]
            d.Orientation = getattr(self.c, "ksLinDHorizontal", 1)
            t = self.api7.IDimensionText(d)
            fill_text(self.api7, t.Suffix, "×45°")
            dp = self.api7.IDimensionParams(d)
            pm = getattr(type(d), "_prop_map_put_", {})
            on_shelf = False
            if "ShelfX" in pm:
                try:
                    dp.TextType = 2                  # ksDTPOnShelf — надпись на полке
                    dp.ShelfDirection = 1 if right else -1
                    d.ShelfX, d.ShelfY = shelf
                    on_shelf = True
                except Exception:
                    pass
            if not getattr(self, "_chamfer_diag", False):
                self._chamfer_diag = True
                print("    [диагностика] ILineDimension:", sorted(pm.keys()))
                print("    [диагностика] IDimensionParams:",
                      sorted(getattr(type(dp), "_prop_map_put_", {}).keys()))
            if not d.Update():
                raise RuntimeError("Update() = False")
            if not on_shelf:
                self.warn("фаска 1×45° поставлена линейным размером, но без полки — если надпись легла "
                          "неудачно, перетащи её мышкой (и пришли мне строки [диагностика])")
            return True
        except Exception:
            self.warn("размер фаски через инструмент не вышел ({}) — поставлен выноской".format(_last()))
            self._drop(d)
            if manual_args is not None:
                manual_args()
            return False

    def diametral(self, xc, yc, r, ang, low=None, suffix=None, rect=False, text_pos=None, manual_args=None):
        """диаметр окружности (xc, yc, r), размерная линия под углом ang (°);
        text_pos=1 — надпись за дугой по направлению ang, 0 — авто."""
        d = None
        try:
            d = self.sc.DiametralDimensions.Add()
            d.Xc, d.Yc, d.Radius, d.Angle = xc, yc, r, ang
            self._dim_text(d, suffix=suffix, low=low, rect=rect)
            if text_pos is not None:
                try:
                    self.api7.IDimensionParams(d).TextPos = text_pos
                except Exception:
                    pass
            if not d.Update():
                raise RuntimeError("Update() = False")
            return True
        except Exception:
            self.warn("диаметр Ø{:g} через инструмент не вышел ({}) — нарисован линиями".format(2 * r, _last()))
            if d is not None:
                try:
                    d.Delete()
                except Exception:
                    pass
            if manual_args is not None:
                manual_args()
            return False


# ---------- то, что лежит на листе ----------
def spec_rough(api7, doc, value, warn, sign_type=0):
    """неуказанная шероховатость «√Rz 20 (√)» — Оформление → Неуказанная шероховатость."""
    try:
        dd = api7.IDrawingDocument(doc)
        sr = dd.SpecRough
        sr.Text = value
        _put(sr, "AddSign", True)
        _put(sr, "SignType", sign_type)
        _put(sr, "AutoPlacement", True)
        if not sr.Update():
            raise RuntimeError("Update() = False")
        return True
    except Exception:
        warn("неуказанная шероховатость через инструмент не вышла ({}) — "
             "поставь: Оформление → Неуказанная шероховатость, {} + (√)".format(_last(), value))
        return False


def tech_demand(api7, doc, lines, warn):
    """технические требования: Оформление → Технические требования, пункты пронумерованы
    (нумерация абзацев КОМПАСа: ksTNumbNewNumber = 2 у первого, ksTNumbNumber = 1 у остальных;
    если нумерацию через API включить не вышло — номера «1.», «2.» пишутся в сам текст)."""
    try:
        dd = api7.IDrawingDocument(doc)
        td = dd.TechnicalDemand
        txt = td.Text
        try:
            txt.Clear()
        except Exception:
            pass
        for i, s in enumerate(lines):
            ln = api7.ITextLine(txt.Add())
            ln.Str = s
            try:
                ln.Numbering = 2 if i == 0 else 1
            except Exception:
                ln.Str = "{}. {}".format(i + 1, s)
            try:                                     # шрифт 3,5 — чтобы ТТ не залезли на разрез
                for k in range(ln.Count):
                    try:
                        it = ln.GetTextItem(k)
                    except Exception:
                        it = ln.TextItem(k)
                    api7.ITextFont(it).Height = H_NOTE
                    try:
                        it.Update()
                    except Exception:
                        pass
            except Exception:
                pass
        _put(td, "AutoPlacement", True)
        if not td.Update():
            raise RuntimeError("Update() = False")
        return True
    except Exception:
        try:
            dd = api7.IDrawingDocument(doc)
            td = dd.TechnicalDemand
            td.Text.Str = "\n".join("{}. {}".format(i, s) for i, s in enumerate(lines, start=1))
            _put(td, "AutoPlacement", True)
            if td.Update():
                return True
        except Exception:
            pass
        warn("технические требования через инструмент не вышли ({}) — вставь: Оформление → "
             "Технические требования → Ввод, текст пунктов есть в скрипте".format(_last()))
        return False
