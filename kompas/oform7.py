# -*- coding: utf-8 -*-
"""
Оформление чертежа «родными» инструментами КОМПАС-3D (API7), а не отрезками:
  - допуск формы/расположения (рамка с ответвлением-стрелкой)   — ITolerance
  - обозначение базы                                              — IBase
  - шероховатость поверхности                                     — IRough
  - неуказанная шероховатость в правом верхнем углу «√Rz 20 (√)»  — ISpecRough
  - технические требования над штампом                            — ITechnicalDemand
  - позиция на сборочном чертеже                                  — IPositionLeader
  - линия разреза/сечения «А–А»                                   — ICutLine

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
H_DIM = 5.0                 # высота шрифта размеров и выносок (как в настройках КОМПАСа)
H_POS = 7.0                 # номера позиций и буквы разрезов — крупнее размерных чисел (ГОСТ 2.316)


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


# ---------- запасные варианты линиями (k — сколько единиц вида в 1 мм листа, т.е. 1/масштаб) ----------
def line_leader(d2, px, py, kx, ky, on, under=None, right=True, k=1.0, h=3.5, dot=False, arrow=True):
    """выноска отрезками: стрелка (точка, ничего) в (px, py), полка от (kx, ky), текст над и под полкой."""
    lines = [on] + ([under] if isinstance(under, str) else list(under or []))
    w = (max(len(t) for t in lines) * h * 0.62 + 3.0) * k
    ex = kx + w if right else kx - w
    d2.ksLineSeg(px, py, kx, ky, 2)
    d2.ksLineSeg(kx, ky, ex, ky, 2)
    if dot:
        d2.ksCircle(px, py, 0.5 * k, 1)
    elif arrow:
        a = math.atan2(ky - py, kx - px)
        for da in (0.2, -0.2):
            d2.ksLineSeg(px, py, px + 4 * k * math.cos(a + da), py + 4 * k * math.sin(a + da), 2)
    x0 = min(kx, ex) + 1.5 * k
    d2.ksText(x0, ky + 0.8 * k, 0, h, 1, 0, plain_text(on))
    for i, t in enumerate(lines[1:]):
        d2.ksText(x0, ky - (0.8 + h + i * (h + 1.5)) * k, 0, h, 1, 0, plain_text(t))


def line_rough(d2, x, y, value, k=1.0, h=3.5):
    """знак шероховатости отрезками, остриём в (x, y), значение под полкой."""
    d2.ksLineSeg(x, y, x - 1.6 * k, y + 2.8 * k, 2)
    d2.ksLineSeg(x, y, x + 3.8 * k, y + 6.5 * k, 2)
    d2.ksLineSeg(x + 3.8 * k, y + 6.5 * k, x + (5.5 + len(value) * h * 0.62) * k, y + 6.5 * k, 2)
    d2.ksText(x + 3.8 * k, y + 1.8 * k, 0, h, 1, 0, value)


def line_position(d2, px, py, sx, sy, num, right=True, k=1.0):
    """позиция отрезками: точка на детали, линия-выноска, полка, номер над полкой."""
    ex = sx + (9.0 if right else -9.0) * k
    d2.ksCircle(px, py, 0.5 * k, 1)
    d2.ksLineSeg(px, py, sx, sy, 2)
    d2.ksLineSeg(sx, sy, ex, sy, 2)
    d2.ksText((sx + ex) / 2 - H_POS * 0.3 * k, sy + 0.8 * k, 0, H_POS, 1, 0, str(num))


def line_cut(d2, p0, p1, letter, up=True, k=1.0):
    """горизонтальная линия разреза отрезками: разомкнутые штрихи по 8 мм внутрь от концов p0 (левый) и
    p1 (правый), стрелки в 2,5 мм от внешнего конца штриха, буквы снаружи. up — взгляд вверх."""
    sg = -1.0 if up else 1.0                     # с какой стороны от штриха стоят стрелки
    for (x, y), inside in ((p0, 1.0), (p1, -1.0)):
        for dy in (0.0, 0.3 * k):
            d2.ksLineSeg(x, y + dy, x + inside * 8.0 * k, y + dy, 1)
        xa = x + inside * 2.5 * k
        d2.ksLineSeg(xa, y + sg * 10.0 * k, xa, y, 2)
        for dx in (1.0, -1.0):
            d2.ksLineSeg(xa, y, xa + dx * k, y + sg * 3.5 * k, 2)
        tx = xa - 6.5 * k if inside > 0 else xa + 1.5 * k
        d2.ksText(tx, y + (sg * 10.0 - (0.0 if up else H_POS)) * k, 0, H_POS, 1, 0, letter)


class Tools(object):
    """инструменты оформления в текущем виде. manual — объект со старыми ручными функциями
    (tol_frame, datum, rough, ...) для запасного варианта."""

    def __init__(self, kompas, api7, c, d2, view7, warn, manual, scale=1.0):
        self.kompas, self.api7, self.c, self.d2 = kompas, api7, c, d2
        self.warn, self.manual = warn, manual
        self.scale = float(scale)                # масштаб вида: 2.0 для М 2:1
        self.k = 1.0                             # во сколько раз габарит из API5 больше единиц вида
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
            x1, y1, x2, _ = self._rect(ref)
            self.d2.ksDeleteObj(ref)
            if abs(self.scale - 1.0) > 0.01 and abs((x2 - x1) / 10.0 / self.scale - 1.0) < 0.15:
                self.k = self.scale              # габарит отдаётся в мм листа, а не в единицах вида
            return (x1, y1)
        except Exception:
            return (0.0, 0.0)

    def _shift_to(self, obj, x, y):
        """на сколько сдвинуть объект API7, чтобы левый нижний угол его габарита встал в (x, y)
        координат вида. возвращает (dx, dy, ширина, высота)."""
        x1, y1, x2, y2 = self._view_rect(obj)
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
        return ((x1 - self.off[0]) / self.k, (y1 - self.off[1]) / self.k,
                (x2 - self.off[0]) / self.k, (y2 - self.off[1]) / self.k)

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
            if abs(self.scale - 1.0) > 0.01 and not self._inside(self._view_rect(r), x, y):
                raise RuntimeError("знак после сдвига встал не туда")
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

    def _rough_check(self, r, x, y, target, right=True):
        rect = self._view_rect(r)
        wrong = rect[2] < x + 8.0 if right else rect[0] > x - 8.0        # полка ушла не в ту сторону
        if wrong or not (self._inside(rect, target[0], target[1], 1.5) and self._inside(rect, x, y, 2.0)):
            raise RuntimeError("знак встал не туда: габарит {:.1f},{:.1f}..{:.1f},{:.1f}".format(*rect))

    def _rough_leader(self, x, y, value, target, sign_type, right=True):
        """знак шероховатости на полке собственной линии-выноски — ОДИН объект «Шероховатость».
        проверено на КОМПАС 23 (diag_rough.py, опыт 12): порядок важен —
        1) ShelfDirection = 1 (полка вправо; 2 — вверх, -1 — влево), 2) BranchX0/Y0 = точка на поверхности
        (там стрелка), 3) LeaderLength/LeaderAngle — ножка от поверхности до начала полки (x, y).
        знак встаёт на полку: x..x+~28, y..y+~9 (при тексте 5 мм)."""
        r = None
        try:
            r, rp = self._new_rough(value, sign_type)
            rp.ShelfDirection = 1 if right else -1
            r.BranchX0, r.BranchY0 = target
            rp.LeaderLength = math.hypot(x - target[0], y - target[1])
            rp.LeaderAngle = math.degrees(math.atan2(y - target[1], x - target[0])) % 360.0
            r.Update()
            self._rough_check(r, x, y, target, right)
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

    def _rough_on_leader(self, x, y, value, target, sign_type, right=True):
        """вариант 3: линия-выноска инструментом (стрелка на поверхность, полка от (x, y))
        и знак шероховатости инструментом, стоящий остриём на этой полке."""
        if not self.leader(target[0], target[1], x, y, "\u00a0" * 11, None, right, quiet=True):
            raise RuntimeError("выноска под знак не встала")
        self._rough_plain(x + (3.0 if right else -24.0), y, value, 0.0, sign_type)
        return True

    def rough(self, x, y, value, ang=0.0, sign_type=0, leader_to=None, manual_args=None,
              shelf_right=True):
        """знак шероховатости. без выноски — остриём в (x, y), ang — поворот знака;
        с выноской (leader_to = точка на поверхности) — знак на полке, полка начинается в (x, y)
        и идёт вправо (shelf_right=False — влево), стрелка в leader_to (ГОСТ 2.309: «на полке линии-выноски»)."""
        errs = []
        if leader_to is None:
            ways = [lambda: self._rough_plain(x, y, value, ang, sign_type)]
        else:
            ways = [lambda: self._rough_leader(x, y, value, leader_to, sign_type, shelf_right)]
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
                return self._rough_on_leader(x, y, value, leader_to, sign_type, shelf_right)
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

    # ---------- позиция (Обозначения → Обозначение позиций) ----------
    def pos_leader(self, px, py, sx, sy, num, right=True, manual_args=None):
        """номер позиции на полке: точка на детали в (px, py), полка от (sx, sy) вправо/влево."""
        L = None
        try:
            L = self.sc.Leaders.Add(getattr(self.c, "ksDrPosLeader", 21))
            pl = self.api7.IPositionLeader(L)
            br = self.api7.IBranchs(L)
            br.X0, br.Y0 = sx, sy
            self._add_branch(br, px, py)
            for name, val in (("ShelfVisible", True), ("ShelfDirection", 1 if right else -1)):
                try:
                    _put(pl, name, val)
                except Exception:
                    pass
            fill_text(self.api7, self._itext(pl, "Positions"), str(num), height=H_POS)
            try:
                self.api7.IBaseLeader(L).ArrowType = LEADER_POINT
            except Exception:
                pass
            if not L.Update():
                raise RuntimeError("Update() = False")
            return True
        except Exception:
            self.warn("позиция {} через инструмент не вышла ({}) — нарисована линиями, лучше заменить через "
                      "Обозначения → Обозначение позиций".format(num, _last()))
            self._drop(L)
            if manual_args is not None:
                manual_args()
            return False

    # ---------- линия разреза / сечения (Обозначения → Линия разреза/сечения) ----------
    @staticmethod
    def _set_points(cl, flat):
        """ICutLine.Points — SAFEARRAY(double): x0, y0, x1, y1, ... (по справке SDK)."""
        try:
            import pythoncom
            from win32com.client import VARIANT
            cl.Points = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, flat)
        except Exception:
            cl.Points = flat

    def _side_extent(self, obj, y):
        """насколько обозначение торчит вниз и вверх от линии y (единицы вида)."""
        _, y1, _, y2 = self._view_rect(obj)
        return y - y1, y2 - y

    def cut_line(self, p0, p1, letter, up=True, manual_args=None):
        """линия разреза от p0 (левый конец) до p1 (правый), горизонтальная; up — смотрим вверх листа,
        тогда стрелки стоят снизу и упираются в штрихи (ГОСТ 2.305)."""
        cl = None
        try:
            cl = self.sc.CutLines.Add()
            self._set_points(cl, [float(v) for v in (p0[0], p0[1], p1[0], p1[1])])
            _put(cl, "AutoSorted", False)        # иначе текст (букву) задать нельзя — так в справке SDK
            _put(cl, "ArrowPos", not up)         # True — слева по ходу линии, т.е. сверху
            fill_text(self.api7, self._itext(cl, "Text"), letter)
            if not cl.Update():
                raise RuntimeError("Update() = False")
            lim = 30.0 / self.scale              # буква в нуле или дальше 30 мм от своего конца — ставим сами
            moved = False
            for nx, ny, p, out in (("X1", "Y1", p0, -1.0), ("X2", "Y2", p1, 1.0)):
                try:
                    tx, ty = getattr(cl, nx), getattr(cl, ny)
                    if (tx == 0 and ty == 0) or math.hypot(tx - p[0], ty - p[1]) > lim:
                        setattr(cl, nx, p[0] + out * 3.0 / self.scale)
                        setattr(cl, ny, p[1] + (-10.0 if up else 4.0) / self.scale)
                        moved = True
                except Exception:
                    pass
            if moved:
                cl.Update()
            below, above = self._side_extent(cl, p0[1])
            if (below < above) == up and abs(below - above) > 2.0 / self.scale:
                cl.ArrowPos = not bool(cl.ArrowPos)          # стрелки не с той стороны — переворачиваем
                cl.Update()
                below, above = self._side_extent(cl, p0[1])
                if (below < above) == up:
                    self.warn("разрез {0}–{0}: проверь, что стрелки смотрят {1}".format(
                        letter, "вверх" if up else "вниз"))
            rect = self._view_rect(cl)
            big = (rect[2] - rect[0] > abs(p1[0] - p0[0]) + 60.0 / self.scale or
                   rect[3] - rect[1] > 40.0 / self.scale)            # буква улетела в сторону
            if big or not (self._inside(rect, p0[0], p0[1], 3.0) and self._inside(rect, p1[0], p1[1], 3.0)):
                raise RuntimeError("линия встала не туда: габарит {:.1f},{:.1f}..{:.1f},{:.1f}".format(*rect))
            try:
                print("    [диагностика] линия разреза {}: габарит {:.1f},{:.1f}..{:.1f},{:.1f}; ArrowPos={}; "
                      "буквы ({:.1f},{:.1f}) ({:.1f},{:.1f})".format(
                          letter, *(rect + (cl.ArrowPos, cl.X1, cl.Y1, cl.X2, cl.Y2))))
            except Exception:
                pass
            return True
        except Exception:
            self.warn("линия разреза {0}–{0} через инструмент не вышла ({1}) — нарисована отрезками, лучше заменить "
                      "через Обозначения → Линия разреза/сечения".format(letter, _last()))
            self._drop(cl)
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
                    dp.ArrowPos = 1              # стрелка снаружи дуги, со стороны полки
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

    def half_diam(self, x, y0, y_end, value, manual_args=None, base=None):
        """диаметр, видимый только в половине разреза: размер с обрывом (стрелка одна, линия заходит за ось).
        base — x образующей, если размер вынесен за контур: от неё КОМПАС сам тянет выносную."""
        d = None
        xb = x if base is None else base
        try:
            d = self.sc.BreakLineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2, d.X3, d.Y3 = xb, y0, xb, y0, x, y_end
            t = self.api7.IDimensionText(d)
            t.Sign = 1                                   # Ø
            t.AutoNominalValue = False
            t.NominalValue = float(value)                # само число КОМПАС тут померить не может
            if not d.Update():
                raise RuntimeError("Update() = False")
            t = self.api7.IDimensionText(d)              # NominalValue у этого размера читается нулём, а текст верный
            if t.NominalText.Str.replace(",", ".") != "{:g}".format(value):
                raise RuntimeError("число не записалось: " + t.NominalText.Str)
            r = self._view_rect(d)
            if not (self._inside(r, x, y0, 1.0) and r[3] - r[1] < 3 * abs(y_end - y0)):
                raise RuntimeError("встал не туда: габарит {:.1f},{:.1f}..{:.1f},{:.1f}".format(*r))
            return True
        except Exception:
            self.warn("размер Ø{:g} с обрывом через инструмент не вышел ({}) — нарисован линиями".format(value, _last()))
            self._drop(d)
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


# ---------- поставить инструментом, а если не вышло (или T = None) — линиями ----------
def _k(T):
    return 1.0 / T.scale if T is not None else 1.0


def put_axis(T, d2, x1, y1, x2, y2):
    """осевая линия от (x1, y1) до (x2, y2)."""
    def manual():
        d2.ksLineSeg(x1, y1, x2, y2, 3)
    if T is None:
        manual()
    else:
        T.axis(x1, y1, x2, y2, manual_args=manual)


def put_axis_gaps(T, d2, y, xs):
    """горизонтальная осевая с разрывами под размерными числами (ГОСТ 2.307): xs — концы кусков."""
    for i in range(0, len(xs), 2):
        put_axis(T, d2, xs[i], y, xs[i + 1], y)


def put_centre(T, d2, x, y, semi):
    """обозначение центра окружности: две оси длиной semi в каждую сторону."""
    def manual():
        d2.ksLineSeg(x - semi, y, x + semi, y, 3)
        d2.ksLineSeg(x, y - semi, x, y + semi, 3)
    if T is None:
        manual()
    else:
        T.centre(x, y, semi, manual_args=manual)


def put_leader(T, d2, px, py, kx, ky, on, under=None, right=True, arrow=True):
    """линия-выноска в (px, py), полка от (kx, ky). arrow=False — без стрелки: так ведут выноску
    от оси отверстия (ГОСТ 2.318, ГОСТ 2.316)."""
    def manual():
        line_leader(d2, px, py, kx, ky, on, under, right, k=_k(T), arrow=arrow)
    if T is None:
        manual()
    else:
        T.leader(px, py, kx, ky, on, under, right, arrow=arrow, manual_args=manual)


def put_radius(T, d2, xc, yc, r, ang, shelf, under=None, right=True):
    """радиус на полке; без инструмента — выноска линиями."""
    a = math.radians(ang)

    def manual():
        line_leader(d2, xc + r * math.cos(a), yc + r * math.sin(a), shelf[0], shelf[1],
                    "R{:g}".format(r), under, right, k=_k(T))
    if T is None:
        manual()
    else:
        T.radial(xc, yc, r, ang, under=under, shelf=shelf, shelf_right=right, manual_args=manual)


def put_half_diam(T, d2, x, y0, y_end, value, base=None):
    """размер Ø с обрывом: стрелка в (x, y0), линия вертикально до (x, y_end), число вдоль линии слева.
    base — x, от которого тянуть выносную, если размер стоит сбоку от детали."""
    def manual():
        k = _k(T)
        up = 1 if y_end > y0 else -1
        d2.ksLineSeg(x, y0, x, y_end, 2)
        if base is not None:
            d2.ksLineSeg(base, y0, x + 2.0 * k, y0, 2)
        tip = [(x, y0), (x + 0.75 * k, y0 + up * 5 * k), (x, y0 + up * 4 * k), (x - 0.75 * k, y0 + up * 5 * k)]
        try:                                     # стрелка залитая, как у размеров КОМПАСа
            d2.ksColouring(0)
            for a, b in zip(tip, tip[1:] + tip[:1]):
                d2.ksLineSeg(a[0], a[1], b[0], b[1], 1)
            d2.ksEndObj()
        except Exception:
            for a in (tip[1], tip[3]):
                d2.ksLineSeg(x, y0, a[0], a[1], 2)
        d2.ksText(x - 1.8 * k, y0 + up * 5.4 * k, 90, H_NOTE, 1, 0, "@2~{:g}".format(value))
    if T is None:
        manual()
    else:
        T.half_diam(x, y0, y_end, value, manual_args=manual, base=base)


def put_rough(T, d2, x, y, value):
    """знак шероховатости остриём на линии контура в (x, y)."""
    def manual():
        line_rough(d2, x, y, value, k=_k(T))
    if T is None:
        manual()
    else:
        T.rough(x, y, value, manual_args=manual)


def put_position(T, d2, px, py, sx, sy, num, right=True):
    def manual():
        line_position(d2, px, py, sx, sy, num, right, k=_k(T))
    if T is None:
        manual()
    else:
        T.pos_leader(px, py, sx, sy, num, right, manual_args=manual)


def put_cut(T, d2, p0, p1, letter, up=True):
    def manual():
        line_cut(d2, p0, p1, letter, up, k=_k(T))
    if T is None:
        manual()
    else:
        T.cut_line(p0, p1, letter, up, manual_args=manual)


_CHAR_W = {"Ø": 3.7, "M": 3.7, "М": 3.7, "×": 3.0, "1": 2.4, ",": 1.5, ".": 1.5, " ": 2.0, "°": 2.0, "*": 2.0}


def text_w(s, h=H_DIM):
    """примерная ширина надписи шрифтом КОМПАСа высотой h, мм листа (снято с твоих скриншотов, с запасом)."""
    return sum(_CHAR_W.get(ch, 3.0) for ch in s) * h / 5.0


ARROW_OUT = 9.0             # зазор меньше (мм листа) — стрелки снаружи, внутрь две стрелки по 4 мм не влезают
SHELF_STEP = 6.5            # на сколько полка отходит от выносной линии (за наружную стрелку), мм листа


def dim_layout(dim, k=1.0):
    """как поставить размер, чтобы ничего не слиплось. k — масштаб вида.
    у размера с автоматической надписью КОМПАС всегда ставит число посередине между выносными
    (X3/Y3 двигают только размерную линию), поэтому не влезающее число само уходит на полку.
    возвращает (текст, стрелки снаружи, полка или None, полка вправо)."""
    name, x1, y1, x2, y2, x3, y3, o, opt = dim
    lo, hi = (min(x1, x2), max(x1, x2)) if o == "H" else (min(y1, y2), max(y1, y2))
    gap = (hi - lo) * k
    num = ("%g" % round(hi - lo, 3)).replace(".", ",")
    txt = ("Ø" if opt.get("diam") else opt.get("prefix", "")) + num + opt.get("suffix", "")
    outside = opt.get("outside") or opt.get("aside") or (gap < ARROW_OUT and not opt.get("inside"))
    if opt.get("shelf"):
        return txt, outside, opt["shelf"], opt.get("right", True)
    if opt.get("along") or opt.get("aside") or gap >= max(text_w(txt), text_w(opt.get("under", ""))) + 1.5:
        return txt, outside, None, True
    if o == "H":
        right = x3 >= (lo + hi) / 2
        return txt, outside, ((hi + SHELF_STEP / k) if right else (lo - SHELF_STEP / k), y3), right
    right = x3 >= (x1 + x2) / 2
    return txt, outside, (x3 + (SHELF_STEP / k if right else -SHELF_STEP / k), (lo + hi) / 2), right


def put_dims(api7, c, view, dims, warn, scale=1.0):
    """линейные размеры. dims — список (имя, x1, y1, x2, y2, x3, y3, "H"/"V", опции).
    опции: diam, prefix, suffix, under (строка под линией); shelf=(x, y) и right — надпись на полке;
    inside — стрелки внутрь, даже если зазор чуть меньше ARROW_OUT;
    aside — число сбоку на той же размерной линии, за наружной стрелкой: 1 — справа/сверху, -1 — слева/снизу
    (КОМПАС уводит его туда сам, когда в зазор не влезает; сторону выбирает точка X3/Y3);
    along — надпись вдоль размерной линии, сразу за наружной стрелкой (снизу или слева), как пишут на листе от руки;
    outside — стрелки снаружи, даже если влезают внутрь.
    число, которое не влезает между выносными, само уходит на полку — см. dim_layout."""
    sc = api7.ISymbols2DContainer(view)
    orient = {"H": getattr(c, "ksLinDHorizontal", 1), "V": getattr(c, "ksLinDVertical", 2)}
    diam = 1
    for n in ("ksDimSDiameter", "ksDimSDiametr", "ksDimDiameter"):
        if hasattr(c, n):
            diam = getattr(c, n)
            break
    for dim in dims:
        name, x1, y1, x2, y2, x3, y3, o, opt = dim
        try:
            _, outside, shelf, right = dim_layout(dim, scale)
            if opt.get("aside"):
                lo, hi = (min(x1, x2), max(x1, x2)) if o == "H" else (min(y1, y2), max(y1, y2))
                out = hi + 6.0 / scale if opt["aside"] > 0 else lo - 6.0 / scale
                x3, y3 = (out, y3) if o == "H" else (x3, out)
            d = sc.LineDimensions.Add()
            d.X1, d.Y1, d.X2, d.Y2, d.X3, d.Y3 = x1, y1, x2, y2, x3, y3
            d.Orientation = orient[o]
            if opt:
                t = api7.IDimensionText(d)
                if opt.get("diam"):
                    t.Sign = diam
                if opt.get("prefix"):
                    t.Prefix.Str = opt["prefix"]
                if opt.get("suffix"):
                    if any(ch in SPEC for ch in opt["suffix"]):
                        fill_text(api7, t.Suffix, opt["suffix"])     # «×» — спецзнаком
                    else:
                        t.Suffix.Str = opt["suffix"]
                if opt.get("under"):
                    try:
                        t.TextUnder.Str = opt["under"]
                    except Exception:
                        warn("подпись «{}» под размером {} (допиши руками)".format(opt["under"], name))
            try:
                dp = api7.IDimensionParams(d)
                dp.ArrowPos = 1 if outside else 0                # ksDimArrowOutside / ksDimArrowInside
            except Exception:
                print("  (размер {}: стрелки остались автоматические)".format(name))
            if shelf:
                try:
                    dp = api7.IDimensionParams(d)
                    dp.TextType = 2                              # ksDTPOnShelf
                    dp.ShelfDirection = 1 if right else -1
                    d.ShelfX, d.ShelfY = shelf
                except Exception:
                    warn("размер {}: число не ушло на полку, подвинь его руками ({})".format(name, _last()))
            elif opt.get("along"):
                api7.IDimensionParams(d).TextType = 1
            d.Update()
        except Exception:
            warn("размер {} — {}".format(name, _last()))


# ---------- то, что лежит на листе ----------
def spec_rough(api7, doc, value, warn, sign_type=0, add_sign=True):
    """неуказанная шероховатость «√Rz 20 (√)» — Оформление → Неуказанная шероховатость.
    add_sign=False — без «(√)»: когда на чертеже нет других знаков, т.е. шероховатость одна на всю деталь."""
    try:
        dd = api7.IDrawingDocument(doc)
        sr = dd.SpecRough
        sr.Text = value
        _put(sr, "AddSign", bool(add_sign))
        _put(sr, "SignType", sign_type)
        _put(sr, "AutoPlacement", True)
        if not sr.Update():
            raise RuntimeError("Update() = False")
        return True
    except Exception:
        warn("неуказанная шероховатость через инструмент не вышла ({}) — "
             "поставь: Оформление → Неуказанная шероховатость, {}{}".format(
                 _last(), value, " + (√)" if add_sign else ""))
        return False


def tech_demand(api7, doc, lines, warn, numbered=True, box=None):
    """технические требования: Оформление → Технические требования, пункты пронумерованы
    (numbered=False — без номера, когда пункт один;
    нумерация абзацев КОМПАСа: ksTNumbNewNumber = 2 у первого, ksTNumbNumber = 1 у остальных;
    если нумерацию через API включить не вышло — номера «1.», «2.» пишутся в сам текст).
    box — (x1, y1, x2, y2) на листе, мм: поставить туда, а не над штампом."""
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
                ln.Numbering = 0 if not numbered else 2 if i == 0 else 1
            except Exception:
                if numbered:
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
        _put(td, "AutoPlacement", not box)
        if box:
            td.BlocksGabarits = [float(v) for v in box]
        if not td.Update():
            raise RuntimeError("Update() = False")
        return True
    except Exception:
        try:
            dd = api7.IDrawingDocument(doc)
            td = dd.TechnicalDemand
            td.Text.Str = "\n".join("{}. {}".format(i, s) if numbered else s for i, s in enumerate(lines, start=1))
            _put(td, "AutoPlacement", True)
            if td.Update():
                return True
        except Exception:
            pass
        warn("технические требования через инструмент не вышли ({}) — вставь: Оформление → "
             "Технические требования → Ввод, текст пунктов есть в скрипте".format(_last()))
        return False
