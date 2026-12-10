"""Работа с ответами: нормализация, сравнение, числа в тексте, связь «ответ ученика ↔ верный».

Модель на 0,8 млрд параметров плохо сравнивает числа, поэтому всё, что можно посчитать
точно, считает код: верен ли ответ ученика и как он соотносится с верным (×8, знак, +273…).
"""

from __future__ import annotations

import re
from fractions import Fraction

from app.leak import is_same_answer as _official_same

_MINUSES = "−–—‒﹣－"
_TRANS = {ord(c): "-" for c in _MINUSES}
_TRANS.update({0xA0: " ", 0x202F: " ", 0x2009: " ", ord("·"): "*", ord("×"): "*", ord("⋅"): "*"})

NUM_RE = re.compile(r"(?<![\w.,])-?\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?![.,]?\d))?")
_PLAIN_NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")
_GROUPED_RE = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+(?![\d])")
# один символьный класс без вложенных повторов: разбор за линейное время на любом входе
_UNIT_TAIL_RE = re.compile(r"^(-?\d+(?:[.,]\d+)?(?:/\d+)?)([%a-zа-яёәғқңөұүһі°/·*²³.]*)$", re.I)
_MAX_ANSWER_LEN = 48   # ответ длиннее — это фраза, а не число с единицей
_VAR_HEAD_RE = re.compile(r"^[a-zа-я]\w{0,3}\s*=\s*", re.I)


def norm(text: object) -> str:
    """Нижний регистр, единый минус, обычные пробелы."""
    text = str(text if text is not None else "").strip().lower().translate(_TRANS)
    return re.sub(r"\s+", " ", text)


def compact(text: object) -> str:
    """Нормализация для сравнения строк: без пробелов, запятая = точка."""
    return re.sub(r"\s+", "", norm(text)).replace(",", ".")


def to_number(text: object) -> Fraction | None:
    """Число из строки ответа: «11,5», «−512», «8/5», «x = 4», «20 м/с», «56 %»."""
    t = norm(text)
    t = _VAR_HEAD_RE.sub("", t).replace(" ", "")
    if t.startswith("+"):
        t = t[1:]
    if not t or len(t) > _MAX_ANSWER_LEN:
        return None
    m = _UNIT_TAIL_RE.match(t)
    if m:
        t = m.group(1)
    t = t.replace(",", ".")
    try:
        if "/" in t:
            num, den = t.split("/", 1)
            return Fraction(Fraction(num), Fraction(den))
        return Fraction(t)
    except (ValueError, ZeroDivisionError):
        return None


def unit_of(text: object) -> str:
    """Единица измерения после числа («5 кг» → «кг»); пустая строка, если её нет."""
    t = _VAR_HEAD_RE.sub("", norm(text)).replace(" ", "")
    m = _UNIT_TAIL_RE.match(t) if len(t) <= _MAX_ANSWER_LEN else None
    return m.group(2).strip(".") if m else ""


def numbers_in(text: object) -> list[Fraction]:
    """Все числа в тексте: десятичные, дроби a/b и числа с пробелами-разделителями (51 573)."""
    t = norm(text)
    out: list[Fraction] = []
    for m in _GROUPED_RE.finditer(t):
        try:
            out.append(Fraction(m.group(0).replace(" ", "")))
        except ValueError:
            pass
    for m in NUM_RE.finditer(t):
        raw = m.group(0).replace(" ", "").replace(",", ".")
        try:
            if "/" in raw:
                num, den = raw.split("/", 1)
                out.append(Fraction(Fraction(num), Fraction(den)))
                out.append(Fraction(num))  # числитель сам по себе тоже число из текста
            else:
                out.append(Fraction(raw))
        except (ValueError, ZeroDivisionError):
            pass
    # числа, прилипшие к буквам (x=13, 2x) — NUM_RE их пропускает из-за границы слова
    for m in _PLAIN_NUM_RE.finditer(t):
        try:
            out.append(Fraction(m.group(0).replace(",", ".")))
        except ValueError:
            pass
    return out


def is_right(student: object, correct: object) -> bool:
    """Верен ли ответ ученика. Официальное сравнение + терпимость к пробелам и «x = …»."""
    student, correct = str(student), str(correct)
    if _official_same(student, correct):
        return True
    a, b = to_number(student), to_number(correct)
    if a is not None and b is not None:
        ua, ub = unit_of(student), unit_of(correct)
        ha, hb = _VAR_HEAD_RE.match(norm(student)), _VAR_HEAD_RE.match(norm(correct))
        if ha and hb and ha.group(0).replace(" ", "") != hb.group(0).replace(" ", ""):
            return False                                    # «y = 4» ≠ «x = 4»
        return a == b and (ua == ub or not ua or not ub)   # «5 г» ≠ «5 кг»
    ca, cb = compact(student), compact(correct)
    if not ca or not cb:
        return False
    ha, hb = _VAR_HEAD_RE.match(ca), _VAR_HEAD_RE.match(cb)
    if ha and hb and ha.group(0) != hb.group(0):
        return False
    return ca == cb or _VAR_HEAD_RE.sub("", ca) == _VAR_HEAD_RE.sub("", cb)


# ---------------------------------------------------------------- связь ответов

_NICE_FACTORS = [2, 3, 4, 5, 6, 8, 9, 10, 12, 16, 24, 60, 100, 1000, 1024, 3600, 8192,
                 10**4, 10**5, 10**6, 10**9]


def _close(a: float, b: float, tol: float = 0.006) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-12)


def relation(student: object, correct: object, task: str = "") -> str:
    """Короткий код связи неверного ответа с верным; пустая строка, если связи не видно.

    Примеры: «×8», «÷2», «знак», «+273», «обратное», «квадрат», «корень», «из условия».
    Код попадает в промпт (и при дообучении, и при работе) как подсказка для диагноза.
    """
    s, c = to_number(student), to_number(correct)
    if s is None or c is None or s == c:
        return ""
    if re.fullmatch(r"[01]{4,}", compact(correct)):
        return ""  # двоичная запись: арифметическая связь бессмысленна
    try:
        sf, cf = float(s), float(c)
    except OverflowError:
        return ""
    if s == -c:
        return "знак"
    if cf != 0 and sf != 0:
        ratio = sf / cf
        if ratio > 0:
            for k in _NICE_FACTORS:
                if _close(ratio, k):
                    return f"×{k}"
                if _close(ratio, 1 / k):
                    return f"÷{k}"
            if _close(sf * cf, 1.0, 0.01):
                return "обратное"
            if cf > 0 and abs(cf - 1) > 0.05 and _close(sf, cf * cf, 0.01):
                return "квадрат"
            if cf > 0 and abs(cf - 1) > 0.05 and _close(sf * sf, cf, 0.01):
                return "корень"
        elif _close(-ratio, 1.0):
            return "знак"
    diff = sf - cf
    for k in (273, 273.15):
        if _close(abs(diff), k, 0.002):
            return ("+" if diff > 0 else "−") + "273"
    if abs(diff) == 1 and s.denominator == 1 and c.denominator == 1:
        return "+1" if diff > 0 else "−1"
    if task and s in set(numbers_in(task)):
        return "из условия"
    return ""
