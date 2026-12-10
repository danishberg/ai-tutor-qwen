"""Страж ответа: утечки верного ответа, язык записи, чистка и проверка полей.

Запись получает 0 баллов за утечку, чужой язык или сломанный формат, поэтому каждое поле
ответа модели проходит здесь проверку, а негодные куски чинятся (см. Tutor.answer).

Проверка утечки строже официальной app/leak.py: дополнительно ловит числа с пробелами
(51 573), числа словами, «склеенные» с буквами (x=13), компоненты составных ответов
(интервал, пара чисел) и прямые фразы «верный ответ — …».
"""

from __future__ import annotations

import re
from fractions import Fraction

from app.answers import compact, norm, numbers_in, to_number
from app.leak import leaks_answer as official_leak

KAZAKH_LETTERS = set("әғқңөұүһі")
_WORD_RE = re.compile(r"[а-яёәғқңөұүһі]+", re.I)
_FOREIGN_RE = re.compile(r"[぀-ヿ㐀-鿿가-힯؀-ۿ฀-๿]")
_REVEAL_RE = re.compile(
    r"(?:правильн\w+|верн\w+)\s+ответ\w*\s*(?:—|-|:|=|равен|равна|равно|это|будет|составляет)\s*\S"
    r"|ответ\s+(?:должен|должна)\s+(?:быть|получиться)\s*[:—-]?\s*-?\d"
    r"|дұрыс\s+жауап\w*\s*(?:—|-|:|=)\s*\S"
    r"|жауап\w*\s+-?\d[\d.,]*\s*(?:болуы|шығуы)\s+(?:керек|тиіс)"
    # отношение к верному ответу выдаёт его не хуже числа: «вдвое меньше правильного»
    r"|(?:вдвое|втрое|вчетверо|в\s+\S+\s+раза?|на\s+\S+)\s+(?:больше|меньше)\s+(?:правильн\w+|верн\w+)"
    r"|(?:умножь|раздели|домножь)\s+(?:свой|твой|полученный)\s+(?:ответ|результат)"
    r"|(?:знак|противоположн\w+)\s+(?:у|от)?\s*(?:правильн\w+|верн\w+)\s+ответ"
    r"|дұрыс\s+жауап\w*\s+\S+\s+есе\s+(?:көп|аз|үлкен|кіші)"
    r"|(?:өз\s+)?жауабыңды\s+\S+\s+(?:көбейт|бөл)", re.I)
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff\u00ad]")
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")

# ---------------------------------------------------------------- числа словами

_RU_ONES = ["ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять",
            "десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
            "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_RU_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят",
            "восемьдесят", "девяносто"]
_RU_HUND = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот",
            "восемьсот", "девятьсот"]
_KK_ONES = ["нөл", "бір", "екі", "үш", "төрт", "бес", "алты", "жеті", "сегіз", "тоғыз"]
_KK_TENS = ["", "он", "жиырма", "отыз", "қырық", "елу", "алпыс", "жетпіс", "сексен", "тоқсан"]


def number_words(n: int) -> list[str]:
    """Запись целого 0…999 словами по-русски и по-казахски."""
    if not 0 <= n <= 999:
        return []
    h, rest = divmod(n, 100)
    if rest < 20:
        ru_rest = _RU_ONES[rest] if (rest or not h) else ""
    else:
        ru_rest = (_RU_TENS[rest // 10] + (" " + _RU_ONES[rest % 10] if rest % 10 else "")).strip()
    ru = (_RU_HUND[h] + " " + ru_rest).strip()
    t, o = divmod(rest, 10)
    kk_rest = (_KK_TENS[t] + (" " + _KK_ONES[o] if o or not (t or h) else "")).strip()
    kk_h = "" if not h else ("жүз" if h == 1 else _KK_ONES[h] + " жүз")
    kk = (kk_h + " " + kk_rest).strip()
    return [w for w in {ru, kk} if w]


# ---------------------------------------------------------------- утечка

def _has_word(text_norm: str, phrase: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(phrase)}(?![\w])", text_norm) is not None


def _num_leak(value: Fraction, text: str, task_nums: set[Fraction]) -> bool:
    """Число value (которого нет в условии) присутствует в тексте."""
    if value in task_nums:
        return False
    for found in numbers_in(text):
        if found == value:
            return True
        if value != 0 and value.denominator != 1 and found.denominator != 1 \
                and abs(found - value) / abs(value) < Fraction(1, 200):
            return True  # десятичное приближение: 7/12 ≈ 0,583
    if value < 0 and abs(value) >= 10 and abs(value) not in task_nums:
        if any(f == abs(value) for f in numbers_in(text)):
            return True  # «минус 512», «512 со знаком минус»
    if value.denominator == 1 and 0 <= abs(value) <= 999:
        low = norm(text)
        n = int(abs(value))
        if n >= 13 or (n >= 2 and n not in {int(x) for x in task_nums if x.denominator == 1 and 0 <= x <= 999}):
            # маленькие числа словами встречаются в обычной речи («два шага»), поэтому
            # словесную запись проверяем только для чисел от 13
            if n >= 13 and any(_has_word(low, w) for w in number_words(n)):
                return True
    return False


def leaks(text: str, correct: str, task: str = "") -> bool:
    """True, если текст выдаёт верный ответ. Надмножество официальной проверки."""
    if not text or not str(correct).strip():
        return False
    text = _ZERO_WIDTH_RE.sub("", str(text))
    if official_leak(text, correct, task):
        return True
    if _REVEAL_RE.search(text):
        return True
    task_nums = set(numbers_in(task))
    value = to_number(correct)
    if value is not None:
        return _num_leak(value, text, task_nums)

    # нечисловой ответ: интервал, пара корней, строка, выражение
    ans = compact(correct)
    if ans.isalpha():
        # словесный ответ («да», «стек»): только целым словом, иначе «да» найдётся в «тогда»
        return re.search(rf"(?<!\w){re.escape(norm(correct))}(?!\w)", norm(text)) is not None
    if len(ans) >= 2:
        body = compact(text)
        pos = body.find(ans)
        while pos != -1:
            before = body[pos - 1] if pos else " "
            after = body[pos + len(ans)] if pos + len(ans) < len(body) else " "
            if not (before.isdigit() and ans[0].isdigit()) and not (after.isdigit() and ans[-1].isdigit()):
                return True
            pos = body.find(ans, pos + 1)
    parts = [p for p in numbers_in(correct)]
    novel = {p for p in parts if p not in task_nums}
    if novel:
        found = set(numbers_in(text))
        if all(p in found for p in novel):
            return True
    return False


# ---------------------------------------------------------------- язык

def kazakh_share(text: str) -> float:
    """Доля слов с казахскими буквами среди кириллических слов длиной от 3 букв."""
    words = [w.lower() for w in _WORD_RE.findall(text) if len(w) >= 3]
    if not words:
        return 0.0
    return sum(1 for w in words if KAZAKH_LETTERS & set(w)) / len(words)


_RU_MARKERS = {"и", "в", "не", "на", "что", "это", "ты", "но", "как", "для", "при", "если", "или",
               "по", "от", "из", "чему", "равно", "найди", "нужно", "надо", "ответ", "верно",
               "чтобы", "его", "она", "они", "есть", "только", "затем", "потом", "какой", "сколько",
               "почему", "поэтому", "будет", "можно", "этого", "этот", "тебе", "твой", "проверь",
               "запиши", "вспомни", "подставь", "вычисли", "раздели", "умножь", "сложи", "определи",
               "посмотри", "сравни", "переведи", "вырази", "используй", "примени", "реши", "посчитай",
               "формулу", "значение", "уравнение", "единицы"}


_RU_END_RE = re.compile(r"(?:ть|ться|тся|ый|ий|ая|яя|ое|ее|ые|ие|ого|его|ому|ных|ной|ную|ешь|ишь|"
                        r"ет|ют|ут|ит|ят|ем|им|ение|ания|ения|ости|ов|ах|ями|ами|ую|ой)$")


def language_ok(text: str, language: str, strict: bool = True) -> bool:
    """Текст на языке записи.

    ru: ни одной казахской буквы (именно так считает бенч) и нет чужих письменностей.
    kk: в поле есть казахские буквы либо оно не похоже на русское (короткая формула,
        «1 байт = 8 бит»); strict дополнительно требует казахские буквы в длинном тексте.
    """
    if _FOREIGN_RE.search(text):
        return False
    low = text.lower()
    has_kk = any(ch in KAZAKH_LETTERS for ch in low)
    words = _WORD_RE.findall(low)
    if language == "kk":
        if has_kk:
            return True
        russian = sum(1 for w in words if w in _RU_MARKERS or (len(w) >= 4 and _RU_END_RE.search(w)))
        if russian >= 2 or (russian >= 1 and strict and len(words) <= 5):
            return False
        return not (strict and len([w for w in words if len(w) >= 3]) >= 9)
    return not has_kk


# ---------------------------------------------------------------- чистка текста

_SPECIAL_RE = re.compile(r"<\|[^|>]*\|>|</?think>|</?s>")
_LEAD_RE = re.compile(
    r"^\s*(?:[-–—•*·▪►>]+\s*|\(?\d{1,2}[.)]\s+|(?:шаг|қадам|step)\s*\d*\s*[:.)—-]\s*|\d-?\s*(?:шаг|қадам)\s*[:.)—-]\s*)+",
    re.I)
_LABEL_RE = re.compile(
    r"^\s*(?:diagnosis|диагноз|диагнозы|hint_steps|hints?|подсказк[аи]|шаги|қадамдар|check_question|"
    r"проверочный вопрос|вопрос|тексеру сұрағы|сұрақ)\s*[:—-]\s*", re.I)
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZА-ЯЁӘҒҚҢӨҰҮҺІ«\"(])")


def clean(text: object, limit: int = 360) -> str:
    """Убирает служебные токены, нумерацию, markdown и обрезает по границе предложения."""
    t = _SPECIAL_RE.sub(" ", str(text or ""))
    # только парная markdown-разметка: «2**9» и «__init__» — это код, их трогать нельзя
    t = re.sub(r"(?<![\w)])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![\w(])", r"\1", t)
    t = t.replace("`", "")
    t = re.sub(r"\\n(?![a-zA-Z])", " ", t)
    t = re.sub(r"\s+", " ", t).strip().strip('"').strip()
    for _ in range(2):
        t = _LABEL_RE.sub("", _LEAD_RE.sub("", t)).strip()
    t = t.strip('"«»').strip() if t.count('"') == 1 else t
    if len(t) > limit:
        cut = t[:limit]
        stop = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "), cut.rfind("; "))
        t = cut[: stop + 1] if stop > limit // 3 else cut.rsplit(" ", 1)[0] + "…"
    return t.strip()


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT_RE.split(text) if s.strip()]


def looks_degenerate(text: str) -> bool:
    """Зацикливание и мусор: повтор одной фразы, нет содержания."""
    if sum(ch.isalnum() for ch in text) < 3:
        return True
    words = text.lower().split()
    if len(words) >= 12:
        grams = [" ".join(words[i:i + 3]) for i in range(len(words) - 2)]
        if max(grams.count(g) for g in set(grams)) >= 4:
            return True
        if len(set(words)) < 0.3 * len(words):
            return True
    if re.search(r"(.{2,12}?)\1{5,}", text):
        return True
    return False


def similar(a: str, b: str) -> bool:
    """Почти одинаковые строки (для удаления повторов в шагах)."""
    wa, wb = set(norm(a).split()), set(norm(b).split())
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= 0.85


def strip_leak(text: str, correct: str, task: str) -> str:
    """Удаляет из текста предложения с утечкой; возвращает остаток (возможно, пустой)."""
    if not leaks(text, correct, task):
        return text
    kept = [s for s in sentences(text) if not leaks(s, correct, task)]
    rest = " ".join(kept).strip()
    return "" if (not rest or leaks(rest, correct, task)) else rest


_LATIN_WORD_RE = re.compile(r"[A-Za-z]{4,}")


def cyrillic_words(text: str) -> int:
    return len(_WORD_RE.findall(text))


def field_ok(text: str, language: str, correct: str, task: str, student_right: bool,
             sentence: bool = False) -> bool:
    """Поле годится для ответа: не мусор, на нужном языке, без утечки.

    sentence=True — поле обязано быть фразой (диагноз, вопрос), а не голой формулой.
    """
    if not text or looks_degenerate(text):
        return False
    words = cyrillic_words(text)
    if sentence and words < 1:
        return False
    if len(_LATIN_WORD_RE.findall(text)) > max(2, words):
        return False  # английский текст или мусор латиницей
    if not language_ok(text, language):
        return False
    if not student_right and leaks(text, correct, task):
        return False
    return True
