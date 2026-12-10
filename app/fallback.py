"""Запасные формулировки на случай, когда поле ответа модели забраковано стражем.

Порядок источников:
  1) эталонный разбор ближайшей задачи той же темы (если он не выдаёт ответ текущей задачи
     и не тащит чужие числа);
  2) общие шаблоны по предмету и языку.
Шаблоны не содержат чисел, поэтому не могут назвать верный ответ.
"""

from __future__ import annotations

import re

from app.answers import compact, norm, numbers_in, relation
from app.guard import field_ok
from app.guard import leaks as guard_leaks
from app.leak import leaks_answer as official_leak
from app.retriever import split_hints

_T = {
    "ru": {
        "right_diag": "Верно: ты выбрал правильный способ решения и не ошибся в вычислениях.",
        "right_steps": [
            "Проговори, какое правило или формулу ты применил и почему именно её",
            "Проверь результат другим способом или оценкой по порядку величины",
            "Убедись, что единицы измерения и округление соответствуют условию",
        ],
        "right_check": "Как изменится ответ, если одно из данных в условии увеличить вдвое?",
        "wrong_diag": "Ответ неверный: похоже, ошибка в выборе формулы или в одном из шагов вычисления.",
        "wrong_check": "На каком шаге твоё решение расходится с правилом, которое здесь нужно применить?",
        "last_diag": "Пока неверно: давай найдём, в каком месте решение пошло не так.",
        "last_check": "Выполняется ли условие задачи, если подставить в него твой результат?",
        "rel": {
            "units": "Ответ неверный: похоже на ошибку с единицами измерения или переводом величин.",
            "factor": "Ответ неверный: похоже, в формуле пропущен множитель или добавлен лишний.",
            "sign": "Ответ неверный: похоже, по ходу решения потерян знак.",
            "kelvin": "Ответ неверный: проверь, в каких единицах ты подставил температуру: во многих формулах нужна абсолютная температура (в кельвинах).",
            "given": "Ответ неверный: ты записал число из условия, а задача требует ещё одного шага.",
            "power": "Ответ неверный: проверь степень или корень в формуле.",
            "one": "Ответ неверный: похоже, один шаг пропущен или сделан лишний раз.",
        },
        "steps": {
            "math": ["Запиши, что дано и что требуется найти",
                     "Вспомни правило или формулу для этого типа задач и условия, при которых она работает",
                     "Выполни преобразования по шагам, проверяя знаки и область допустимых значений",
                     "Подставь результат в условие и проверь, что он ему удовлетворяет"],
            "physics": ["Выпиши данные и переведи все величины в единицы СИ",
                        "Определи, какой физический закон описывает ситуацию, и запиши его в общем виде",
                        "Вырази искомую величину буквами и только потом подставляй числа",
                        "Проверь размерность и правдоподобие результата"],
            "chemistry": ["Запиши уравнение реакции или формулу вещества и расставь коэффициенты",
                          "Переведи данные в количество вещества (моль), учитывая индексы и коэффициенты",
                          "Составь пропорцию или примени нужный закон и вырази искомую величину",
                          "Проверь единицы измерения и условия (температура, давление, объём)"],
            "informatics": ["Определи, что именно нужно посчитать и в каких единицах",
                            "Вспомни определение или алгоритм и выпиши его шаги",
                            "Проследи выполнение на маленьком примере вручную, записывая промежуточные значения",
                            "Проверь граничные случаи: первый и последний шаг, перевод единиц"],
        },
    },
    "kk": {
        "right_diag": "Дұрыс: сен шешу жолын дұрыс таңдап, есептеуді қатесіз орындадың.",
        "right_steps": [
            "Қандай ережені немесе формуланы қолданғаныңды және неге дәл соны таңдағаныңды түсіндір",
            "Нәтижені басқа тәсілмен немесе шамамен бағалау арқылы тексер",
            "Өлшем бірліктері мен дөңгелектеу есептің шартына сай екеніне көз жеткіз",
        ],
        "right_check": "Шарттағы бір шаманы екі есе арттырса, жауап қалай өзгереді?",
        "wrong_diag": "Жауабың дұрыс емес: формуланы таңдағанда немесе есептеудің бір қадамында қате жіберген сияқтысың.",
        "wrong_check": "Шешіміңнің қай қадамы осы есепте қолданылатын ережеге сәйкес келмейді?",
        "last_diag": "Әзірге дұрыс емес: шешудің қай жерінде қате кеткенін бірге табайық.",
        "last_check": "Нәтижеңді есептің шартына қойып тексерсең, шарт орындала ма?",
        "rel": {
            "units": "Жауабың дұрыс емес: өлшем бірліктерін бір-біріне айналдырғанда қателескен сияқтысың.",
            "factor": "Жауабың дұрыс емес: формулада бір көбейткіш түсіп қалған немесе артық қосылған сияқты.",
            "sign": "Жауабың дұрыс емес: шешу барысында таңба жоғалған сияқты.",
            "kelvin": "Жауабың дұрыс емес: температураны қандай бірлікпен қойғаныңды тексер: көптеген формулаларда абсолют температура (кельвинмен) керек.",
            "given": "Жауабың дұрыс емес: сен шарттағы санды жаздың, ал есеп тағы бір қадамды талап етеді.",
            "power": "Жауабың дұрыс емес: формуладағы дәрежені немесе түбірді тексер.",
            "one": "Жауабың дұрыс емес: бір қадам қалып қойған немесе артық орындалған сияқты.",
        },
        "steps": {
            "math": ["Не берілгенін және нені табу керегін жазып ал",
                     "Осы типтегі есептің ережесін немесе формуласын және оның қолданылу шарттарын есіңе түсір",
                     "Таңбаларды және мүмкін мәндер облысын тексере отырып, түрлендірулерді қадам-қадаммен орында",
                     "Нәтижені шартқа қойып, оны қанағаттандыратынын тексер"],
            "physics": ["Берілгендерді жазып, барлық шамаларды ХБЖ бірліктеріне айналдыр",
                        "Жағдайды қандай физикалық заң сипаттайтынын анықтап, оны жалпы түрде жаз",
                        "Ізделетін шаманы әріптермен өрнектеп, содан кейін ғана сандарды қой",
                        "Өлшем бірлігін және нәтиженің шындыққа жанасатынын тексер"],
            "chemistry": ["Реакция теңдеуін немесе заттың формуласын жазып, коэффициенттерді қой",
                          "Индекстер мен коэффициенттерді ескеріп, берілгендерден зат мөлшерін (моль) тап",
                          "Пропорция құр немесе қажетті заңды қолданып, ізделетін шаманы өрнекте",
                          "Өлшем бірліктерін және шарттарды (температура, қысым, көлем) тексер"],
            "informatics": ["Нақты нені және қандай бірлікпен есептеу керек екенін анықта",
                            "Анықтаманы немесе алгоритмді есіңе түсіріп, оның қадамдарын жаз",
                            "Шағын мысал үшін алгоритмді қолмен орындап, аралық мәндерді жазып отыр",
                            "Шеткі жағдайларды тексер: бірінші және соңғы қадам, бірліктерді айналдыру"],
        },
    },
}


# Запасные формулировки последнего рубежа: словарь вариантов внутри каждого поля не пересекается,
# поэтому словесный верный ответ («дұрыс емес», «қате», «неверно») не может попасть во все сразу.
_SAFE = {
    "ru": {
        "diag": ["В решении есть ошибка: разберём его по шагам.",
                 "Результат получился другим — пройдём путь заново."],
        "steps": [["Перечитай условие задачи и выпиши данные",
                   "Сравни каждое действие с изученным правилом"],
                  ["Начни сначала, двигаясь медленно",
                   "Оцени, разумен ли итог"]],
        "check": ["Какое действие стоит перепроверить первым?",
                  "Где именно расчёт мог сбиться?"],
    },
    "kk": {
        "diag": ["Шешуіңде қате бар: оны қадамдап бірге қарайық.",
                 "Нәтижең басқаша шықты: шешу жолын басынан тексерейік."],
        "steps": [["Есептің шартын қайта оқып, берілгендерді жаз",
                   "Әр әрекетті өткен ережемен салыстыр"],
                  ["Басынан баяу, асықпай қайтала",
                   "Шыққан нәтиженің ақылға қонымды екенін бағала"]],
        "check": ["Алдымен қай әрекетті қайта қарау керек?",
                  "Есептеу нақты қай жерде ауытқуы мүмкін?"],
    },
}


def scrub(text: str, correct: str) -> str:
    """Убирает из текста слова верного ответа (крайняя мера, когда все формулировки его содержат)."""
    tokens = re.findall(r"\w+", str(correct))
    if not tokens and str(correct).strip():
        return " ".join(str(text).replace(str(correct).strip(), " ").split())
    for tok in tokens:
        text = re.sub(rf"(?<!\w){re.escape(tok)}(?!\w)", " ", text, flags=re.I)
    return " ".join(text.split())


def _rel_kind(code: str) -> str:
    if not code:
        return ""
    if code == "знак":
        return "sign"
    if "273" in code:
        return "kelvin"
    if code == "из условия":
        return "given"
    if code in ("квадрат", "корень", "обратное"):
        return "power"
    if code in ("+1", "−1"):
        return "one"
    num = re.sub(r"\D", "", code)
    if num and int(num) in (8, 10, 60, 100, 1000, 1024, 3600, 8192, 10**4, 10**5, 10**6, 10**9):
        return "units"
    return "factor"


# числа, которые встречаются в формулах и переводах единиц независимо от условия задачи
_GENERIC_NUMBERS = {0, 1, 2, 8, 10, 14, 60, 100, 273, 1000, 1024, 3600}
_COEFF_RE = re.compile(r"\d+(?:[.,]\d+)?[a-z]")           # «3x»
_ASSIGN_RE = re.compile(r"[a-z]\s*=\s*-?\d+(?:[.,]\d+)?")  # «x = 1»


def _foreign_numbers(text: str, task: str) -> bool:
    """Текст соседней задачи несёт её собственные числа или выражения, которых нет в этой."""
    task_nums = set(numbers_in(task)) | _GENERIC_NUMBERS
    if any(n not in task_nums for n in numbers_in(text)):
        return True
    low, task_c = norm(text), compact(task)
    for m in list(_COEFF_RE.finditer(low)) + list(_ASSIGN_RE.finditer(low)):
        if compact(m.group(0)) not in task_c:
            return True
    return False


class Fallback:
    """Запасной разбор для одной записи: поля соседа по теме, затем общие шаблоны."""

    def __init__(self, row: dict, right: bool, neighbor: dict | None = None,
                 same: bool | None = None):
        # right — тон разбора (подтвердить или искать ошибку); same — официальное совпадение
        # ответов: только тогда официальная проверка не ищет утечку, и только тогда её не ищем мы
        self.row, self.right = row, right
        self.same = right if same is None else same
        lang = "kk" if row["language"] == "kk" else "ru"
        t = _T[lang]
        self._safe = _SAFE[lang]
        subject = row.get("subject") if row.get("subject") in t["steps"] else "math"
        self._diag: list[str] = []
        self._steps: list[str] = []
        self._check: list[str] = []
        if neighbor is not None:
            self._diag.append(neighbor.get("ref_diagnosis", ""))
            self._steps.extend(split_hints(neighbor.get("ref_hints", "")))
            self._check.append(neighbor.get("ref_check", ""))
        if right:
            self._diag.append(t["right_diag"])
            self._steps.extend(t["right_steps"])
            self._check.append(t["right_check"])
        else:
            kind = _rel_kind(relation(row["student_answer"], row["correct_answer"], row["task"]))
            if kind:
                self._diag.append(t["rel"][kind])
            self._diag.extend([t["wrong_diag"], t["last_diag"]])
            self._steps.extend(t["steps"][subject])
            self._check.extend([t["wrong_check"], t["last_check"]])
        self._generic_steps = list(t["right_steps"] if right else t["steps"][subject])
        self.neighbor_fields = 1 + len(split_hints(neighbor.get("ref_hints", ""))) + 1 if neighbor else 0

    def _usable(self, text: str, from_neighbor: bool) -> bool:
        row = self.row
        if not field_ok(text, row["language"], row["correct_answer"], row["task"], self.same):
            return False
        return not (from_neighbor and _foreign_numbers(text, row["task"]))

    def leaks(self, text: str) -> bool:
        """Текст выдаёт верный ответ (официальная проверка или более строгий страж)."""
        if self.same:
            return False
        correct, task = self.row["correct_answer"], self.row["task"]
        return official_leak(text, correct, task) or guard_leaks(text, correct, task)

    def _last(self, options: list[str]) -> str:
        """Первая формулировка без утечки; если утекают все — первая с вырезанными словами ответа."""
        for text in options:
            if not self.leaks(text):
                return text
        return scrub(options[0], self.row["correct_answer"])

    def diagnosis(self) -> str:
        for i, text in enumerate(self._diag):
            if self._usable(text, from_neighbor=(i == 0 and self.neighbor_fields > 0)):
                return text
        if self.right:
            return self._last([self._diag[-1]])
        return self._last([*(t for t in self._safe["diag"] if self._usable(t, False)), self._diag[-1]])

    def steps(self) -> list[str]:
        """Шаги соседа по теме, если их хватает; иначе — с добавлением общих шагов по предмету."""
        n_neighbor = max(self.neighbor_fields - 2, 0)
        own = [s for s in self._steps[:n_neighbor] if self._usable(s, from_neighbor=True)]
        if len(own) >= 2:
            return own[:4]
        out = own + [s for s in self._steps[n_neighbor:] if self._usable(s, from_neighbor=False)]
        # формат требует минимум два шага при любом исходе; запасные шаги тоже без утечки
        spares = [*self._generic_steps, *(s for group in self._safe["steps"] for s in group)]
        for spare in spares:
            if len(out) >= 2:
                break
            if spare not in out and self._usable(spare, from_neighbor=False):
                out.append(spare)
        for spare in spares:
            if len(out) >= 2:
                break
            spare = self._last([spare])
            if spare and spare not in out:
                out.append(spare)
        return out

    def check_question(self) -> str:
        for i, text in enumerate(self._check):
            if self._usable(text, from_neighbor=(i == 0 and self.neighbor_fields > 0)):
                return text
        safe = [] if self.right else [t for t in self._safe["check"] if self._usable(t, False)]
        return self._last([*safe, self._check[-1]])

    def full(self) -> tuple[str, list[str], str]:
        """Полный запасной разбор, который целиком (все поля вместе) не выдаёт верный ответ."""
        first = (self.diagnosis(), self.steps()[:3], self.check_question())
        candidates = [first]
        if not self.right:
            for diag in self._safe["diag"]:
                for steps in self._safe["steps"]:
                    for check in self._safe["check"]:
                        candidates.append((diag, list(steps), check))
        for diag, steps, check in candidates:
            if not self.leaks(" ".join([diag, *steps, check])):
                return diag, steps, check
        correct = self.row["correct_answer"]
        diag, steps, check = first
        return scrub(diag, correct), [scrub(s, correct) for s in steps], scrub(check, correct)
