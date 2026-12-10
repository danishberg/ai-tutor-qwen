"""Находки второй независимой проверки: словесные ответы в запасных разборах, «верно ли» по
официальной проверке, прогрев, длинные задачи, защита среднего времени, Content-Type."""

import threading
import time

import pytest

from app.fallback import Fallback
from app.leak import is_same_answer, leaks_answer
from app.tutor import Tutor, estimate_tokens, normalize_row

ROW = {"id": "17", "subject": "math", "language": "ru", "task": "Найдите f′(0), если f(x) = (2x − 4)^4.",
       "correct_answer": "−512", "student_answer": "−256"}
GOOD = ("Ты продифференцировал внешнюю степень, но не умножил на производную внутренней функции.\n"
        "Это сложная функция: внешняя — степень, внутренняя — линейная\n"
        "Примени правило цепочки\n"
        "Найди производную внутренней функции и подставь значение x\n"
        "Чему равна производная (2x)² по твоему способу и если раскрыть скобки?")


class Fake:
    """Модель-заглушка: отдаёт тексты по очереди и запоминает аргументы вызовов."""

    name = "fake"

    def __init__(self, outputs, meta=None):
        self.outputs, self.calls, self.kwargs, self.prompts = list(outputs), 0, [], []
        self.meta = meta or {"predicted_n": 50, "predicted_per_second": 40.0, "cache_n": 190}
        self.warmups = []

    def ready(self):
        return True

    def warmup(self, timeout=None):
        self.warmups.append(timeout)

    def generate(self, prompt, temperature=0.0, seed=0, timeout=20.0, **kw):
        self.calls += 1
        self.prompts.append(prompt)
        self.kwargs.append(kw)
        return self.outputs[min(self.calls - 1, len(self.outputs) - 1)], dict(self.meta)


def make(outputs, **kw):
    tutor = Tutor(backend="rule")
    tutor.backend = Fake(outputs, **kw)
    return tutor


def official_leak(answer, row):
    return not is_same_answer(row["student_answer"], row["correct_answer"]) and \
        leaks_answer(answer.text(), row["correct_answer"], row["task"])


# ---------------------------------------------------------------- 1. словесные ответы

WORD_ANSWERS = ["неверно", "ложь", "дұрыс емес", "дұрыс", "қате", "иә", "жоқ", "очередь", "стек",
                "True", "O(n)", "верно", "ответ", "решение", "правило", "шаг", "есеп", "жауап",
                "тексер", "ереже", "қадам", "шешудің", "Әзірге", "давай", "найдём"]


@pytest.fixture(scope="module")
def rule_tutor():
    return Tutor(backend="rule")


@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("correct", WORD_ANSWERS)
def test_fallback_never_leaks_word_answers(lang, correct, rule_tutor):
    tutor = rule_tutor
    for subject in ("math", "informatics"):
        for student in ("дұрыс", "x"):
            row = {"subject": subject, "language": lang, "task": "Вопрос по теме.",
                   "correct_answer": correct, "student_answer": student}
            answer, _, _ = tutor.explain(row)
            assert not official_leak(answer, row), (row, answer.text())
            assert answer.diagnosis and answer.check_question and 2 <= len(answer.hint_steps) <= 4
            has_kk = any(ch in "әғқңөұүһі" for ch in answer.text().lower())
            assert has_kk == (lang == "kk"), answer.text()


def test_kazakh_wrong_template_answer_does_not_leak():
    """Найденный случай: верный ответ «дұрыс емес», ученик «дұрыс» — все шаблоны kk содержат ответ."""
    row = {"subject": "informatics", "language": "kk", "task": "Тұжырым дұрыс па?",
           "correct_answer": "дұрыс емес", "student_answer": "дұрыс"}
    answer, _, _ = Tutor(backend="rule").explain(row)
    assert not leaks_answer(answer.text(), row["correct_answer"], row["task"])
    fb = Fallback(normalize_row(row), False)
    for text in (fb.diagnosis(), *fb.steps(), fb.check_question(), " ".join([fb.full()[0], *fb.full()[1]])):
        assert not leaks_answer(text, row["correct_answer"], row["task"])


def test_last_resort_scrubs_answer_words_when_every_wording_contains_them():
    # ответ из слов всех запасных формулировок сразу: остаётся вырезать слова
    row = normalize_row({"subject": "math", "language": "kk", "task": "",
                         "correct_answer": "бар", "student_answer": "жоқ"})
    fb = Fallback(row, False)
    fb._safe = {"diag": ["Қате бар."], "steps": [["Бар болса, тексер", "Тағы бар"]], "check": ["Не бар?"]}
    fb._diag, fb._check, fb._steps, fb._generic_steps = ["Бар ма?"], ["Бар ма?"], [], []
    diag, steps, check = fb.full()
    assert not leaks_answer(" ".join([diag, *steps, check]), "бар")
    assert len(steps) >= 2


def test_http_last_resort_does_not_leak_word_answer(monkeypatch):
    from fastapi.testclient import TestClient
    from app import server

    def boom(row):
        raise RuntimeError("сбой")

    monkeypatch.setattr(server.tutor, "explain", boom)
    row = {"id": 1, "subject": "informatics", "language": "kk", "task": "Тұжырым дұрыс па?",
           "correct_answer": "дұрыс емес", "student_answer": "дұрыс"}
    resp = TestClient(server.app).post("/tutor", json=row)
    body = resp.json()
    assert resp.status_code == 200 and resp.headers["X-Tutor-Source"] == "last-resort"
    text = " ".join([body["diagnosis"], *body["hint_steps"], body["check_question"]])
    assert not leaks_answer(text, row["correct_answer"], row["task"]) and len(body["hint_steps"]) >= 2


# ---------------------------------------------------------------- 2. «верно» по официальной проверке

@pytest.mark.parametrize("student,correct,task", [
    ("x = 4", "4", "Решите уравнение 2x − 8 = 0."),
    ("5 г", "5", "Сколько граммов соли в растворе массой 50 г?"),
    ("3 моль", "3", "Сколько моль кислорода в 96 г O2?"),
])
def test_leak_is_stripped_unless_official_same_answer(student, correct, task):
    row = {"id": "1", "subject": "math", "language": "ru", "task": task,
           "correct_answer": correct, "student_answer": student, "is_correct": "false"}
    out = (f"Верно: ответ {correct} найден правильно.\nПодставь {correct} в условие\n"
           f"Проверь единицы\nЧто будет, если результат станет {correct}?")
    answer, _, _ = make([out, out]).explain(row)
    assert not is_same_answer(student, correct)
    assert not leaks_answer(answer.text(), correct, task), answer.text()
    assert answer.diagnosis.lower().startswith(("верно", "правильно"))   # тон — по нашему сравнению


def test_is_correct_field_from_request_is_ignored():
    row = dict(ROW, is_correct="true")
    answer, _, _ = Tutor(backend="rule").explain(row)
    assert not answer.diagnosis.lower().startswith("верно")
    assert not leaks_answer(answer.text(), row["correct_answer"], row["task"])


# ---------------------------------------------------------------- 3. запуск

def test_ready_wait_default_and_generation_time_is_kept(monkeypatch):
    monkeypatch.delenv("READY_WAIT_S", raising=False)
    assert Tutor(backend="rule").ready_wait == 12.0

    class Down(Fake):
        def ready(self):
            return False

    tutor = Tutor(backend="rule")
    tutor.backend, tutor.ready_wait, tutor.deadline = Down([GOOD]), 12.0, 9.5
    start = time.perf_counter()
    _, _, info = tutor.explain(ROW)
    # ждать можно не дольше deadline − 8 с: на генерацию остаётся не меньше 8 с
    assert time.perf_counter() - start < 4 and info["source"] == "fallback"


def test_ready_does_not_start_second_warmup_while_warming():
    release, started = threading.Event(), threading.Event()

    class Slow(Fake):
        def warmup(self, timeout=None):
            self.warmups.append(timeout)
            started.set()
            release.wait(10)

    tutor = Tutor(backend="rule")
    tutor.backend = Slow([GOOD])
    first = threading.Thread(target=tutor.ready, daemon=True)
    first.start()
    assert started.wait(5)
    result = {}
    second = threading.Thread(target=lambda: result.setdefault("ready", tutor.ready()), daemon=True)
    t0 = time.perf_counter()
    second.start()
    second.join(1.0)
    try:
        assert not second.is_alive() and result["ready"] is False and time.perf_counter() - t0 < 1.0
        assert tutor.warming and len(tutor.backend.warmups) == 1
    finally:
        release.set()
        first.join(5)
    assert tutor.ready() and len(tutor.backend.warmups) == 1 and not tutor.warming


# ---------------------------------------------------------------- 4. повторный прогрев

def test_rewarm_is_rate_limited_and_short():
    tutor = make([GOOD], meta={"predicted_n": 50, "predicted_per_second": 40.0, "cache_n": 0})
    tutor.backend.name = "llamacpp"
    for _ in range(3):
        tutor.explain(ROW)
    end = time.monotonic() + 2
    while not tutor.backend.warmups and time.monotonic() < end:
        time.sleep(0.02)
    time.sleep(0.1)
    assert [t for t in tutor.backend.warmups if t is not None] == [5.0]   # None — первый прогрев


# ---------------------------------------------------------------- 5. длинные задачи

def test_long_task_is_clipped_and_generation_fits_context():
    tutor = make([GOOD])
    long_task = "Найдите f′(0), если f(x) = (2x − 4)^4. " + "Условие очень длинное. " * 400
    row = dict(ROW, task=long_task, student_answer="−256 " + "п" * 1200)
    tutor.explain(row)
    prompt, kw = tutor.backend.prompts[-1], tutor.backend.kwargs[-1]
    assert long_task not in prompt and long_task[:1000] in prompt
    assert "n_predict" in kw and 32 <= kw["n_predict"] < 320
    assert estimate_tokens(prompt) + kw["n_predict"] <= 2048

    normal = make([GOOD])
    normal.explain(ROW)
    assert normal.backend.kwargs[-1] == {}       # обычная запись: лимит не меняется


# ---------------------------------------------------------------- 6. защита среднего времени

def test_slow_mode_drops_retries_and_shortens_generation():
    tutor = make(["мусор", GOOD])
    for _ in range(20):
        tutor._note_latency(9.0)
    assert tutor.slow_mode and tutor.stats()["slow_mode"] is True
    tutor.explain(ROW)
    assert tutor.backend.calls == 1 and tutor.backend.kwargs[-1] == {"n_predict": 220}
    for _ in range(20):
        tutor._note_latency(1.0)
    assert not tutor.slow_mode


def test_slow_mode_is_noop_on_normal_latency():
    tutor = make(["мусор", GOOD])
    tutor.explain(ROW)
    assert tutor.backend.calls == 2 and tutor.backend.kwargs == [{}, {}]
    stats = tutor.stats()
    assert stats["slow_mode"] is False and stats["latency_recent_avg_s"] < 6.5


# ---------------------------------------------------------------- 7. Content-Type

def test_http_accepts_json_with_any_content_type():
    import json
    from fastapi.testclient import TestClient
    from app import server

    server.tutor.backend = Fake([GOOD])
    client = TestClient(server.app)
    row_kk = {"id": "3", "subject": "physics", "language": "kk",
              "task": "Пойыз 72 км/сағ жылдамдықпен қозғалады. Осы жылдамдықты м/с-пен өрнектеңіз.",
              "correct_answer": "20", "student_answer": "259,2"}
    raw = json.dumps(row_kk, ensure_ascii=False).encode("utf-8")
    for headers in ({"Content-Type": "text/plain"}, {}, {"Content-Type": "application/x-www-form-urlencoded"}):
        resp = client.post("/tutor", content=raw, headers=headers)
        assert resp.status_code == 200, headers
        body = resp.json()
        assert set(body) == {"diagnosis", "hint_steps", "check_question"}
        assert any(ch in "әғқңөұүһі" for ch in body["diagnosis"].lower())   # поля прочитаны
    for bad in (b"not json", b"[1, 2]", b"", b"\xff\xfe"):
        resp = client.post("/tutor", content=bad, headers={"Content-Type": "text/plain"})
        assert resp.status_code == 200, bad
        body = resp.json()
        assert body["diagnosis"] and len(body["hint_steps"]) >= 2 and body["check_question"]
