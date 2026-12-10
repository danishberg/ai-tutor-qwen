"""Сервис целиком: разбор вывода модели, починка, запасные разборы, HTTP-контракт."""

import csv
import re
import json
from pathlib import Path

import pytest

from app import guard
from app.answers import is_right
from app.leak import leaks_answer
from app.prompt import GRAMMAR, IM_END, build_messages, reference_text, render
from app.tutor import Tutor, TutorAnswer, parse_answer, parse_lines

ROOT = Path(__file__).resolve().parent.parent
ROW = {"id": "17", "subject": "math", "language": "ru", "task": "Найдите f′(0), если f(x) = (2x − 4)^4.",
       "correct_answer": "−512", "student_answer": "−256"}
ROW_KK = {"id": "3", "subject": "physics", "language": "kk",
          "task": "Пойыз 72 км/сағ жылдамдықпен қозғалады. Осы жылдамдықты м/с-пен өрнектеңіз.",
          "correct_answer": "20", "student_answer": "259,2"}


class FakeBackend:
    """Подменяет модель: отдаёт заранее заданные тексты по очереди."""

    name = "fake"

    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), 0

    def ready(self):
        return True

    def warmup(self):
        return None

    def generate(self, prompt, temperature=0.0, seed=0, timeout=20.0):
        self.calls += 1
        out = self.outputs[min(self.calls - 1, len(self.outputs) - 1)]
        if isinstance(out, Exception):
            raise out
        return out, {"predicted_n": 50, "predicted_per_second": 40.0, "cache_n": 190}


def make(outputs, **kw):
    tutor = Tutor(backend="rule", **kw)
    tutor.backend = FakeBackend(outputs)
    return tutor


def check_contract(answer: TutorAnswer, row: dict):
    data = answer.to_dict()
    assert guard.cyrillic_words(data["diagnosis"]) >= 1 and guard.cyrillic_words(data["check_question"]) >= 1
    assert set(data) == {"diagnosis", "hint_steps", "check_question"}
    assert data["diagnosis"] and data["check_question"]
    assert 2 <= len(data["hint_steps"]) <= 4
    if not is_right(row["student_answer"], row["correct_answer"]):
        assert not leaks_answer(answer.text(), row["correct_answer"], row["task"])
        assert not guard.leaks(answer.text(), row["correct_answer"], row["task"])
    has_kk = any(ch in guard.KAZAKH_LETTERS for ch in answer.text().lower())
    assert has_kk == (row["language"] == "kk")


GOOD = ("Ты продифференцировал внешнюю степень, но не умножил на производную внутренней функции.\n"
        "Это сложная функция: внешняя — степень, внутренняя — линейная\n"
        "Примени правило цепочки\n"
        "Найди производную внутренней функции и подставь значение x\n"
        "Чему равна производная (2x)² по твоему способу и если раскрыть скобки?")


def test_good_output_passes_untouched():
    tutor = make([GOOD])
    answer, _, info = tutor.explain(ROW)
    assert info["source"] == "model" and tutor.backend.calls == 1
    assert answer.diagnosis.startswith("Ты продифференцировал") and len(answer.hint_steps) == 3
    check_contract(answer, ROW)


def test_leaking_step_is_dropped():
    leaky = GOOD.replace("Примени правило цепочки", "Примени правило цепочки, получится −512")
    answer, _, info = make([leaky], ).explain(ROW)
    assert all("512" not in s for s in answer.hint_steps) and len(answer.hint_steps) >= 2
    check_contract(answer, ROW)


def test_leaking_diagnosis_triggers_retry_then_fallback():
    bad = "Правильный ответ −512, а у тебя −256.\nШаг\nЕщё шаг\nВопрос?"
    tutor = make([bad, bad])
    answer, _, info = tutor.explain(ROW)
    assert tutor.backend.calls == 2
    check_contract(answer, ROW)


def test_retry_recovers():
    tutor = make(["мусор", GOOD])
    answer, _, info = tutor.explain(ROW)
    assert tutor.backend.calls == 2 and info["source"] == "model"
    check_contract(answer, ROW)


@pytest.mark.parametrize("output", [
    "", "   \n \n", "{broken json", "_descriptor compression journals |\nfoo bar\nbaz qux\nwhat now?",
    "The student forgot the chain rule entirely.\nApply the chain rule here\nMultiply by inner derivative\nWhat is the derivative?", "这是一个中文回答\n第二行\n第三行\n第四行？",
    "да " * 200, "Сен қателестің.\nБір\nЕкі\nҮш?",  # казахский ответ на русскую запись
    "Верно: всё правильно.\nШаг один про формулу\nШаг два про проверку\nВопрос для проверки?",  # подтверждает неверный ответ
    RuntimeError("llama-server недоступен"),
])
def test_bad_outputs_always_give_valid_answer(output):
    for row in (ROW, ROW_KK):
        answer, _, _ = make([output, output]).explain(row)
        check_contract(answer, row)


def test_wrong_language_for_kk_is_replaced():
    answer, _, _ = make([GOOD, GOOD]).explain(ROW_KK)   # русский текст на казахскую запись
    check_contract(answer, ROW_KK)


def test_correct_student_answer_is_confirmed():
    row = dict(ROW, student_answer="-512")
    answer, _, _ = make(["Ты ошибся в знаке.\nШаг про знак\nШаг про проверку\nВопрос?"] * 2).explain(row)
    assert answer.diagnosis.lower().startswith(("верно", "правильно"))
    check_contract(answer, row)


def test_json_output_from_model_is_understood():
    raw = json.dumps({"diagnosis": "Ты не умножил на производную внутренней функции.",
                      "hint_steps": ["Вспомни правило цепочки", "Найди производную внутренней функции"],
                      "check_question": "Что изменится, если внутри будет просто x?"}, ensure_ascii=False)
    answer, _, info = make([raw]).explain(ROW)
    assert info["source"] == "model"
    check_contract(answer, ROW)


def test_parsers():
    assert parse_lines("a\nb\nc\nd").hint_steps == ["b", "c"]
    assert parse_lines("<think>\n\n</think>\n\nд\nш1\nш2\nв?" + IM_END + "мусор").check_question == "в?"
    assert parse_answer('{"diagnosis": "x", "hint_steps": ["a"], "check_question": "q"}').hint_steps == ["a"]
    assert parse_answer("нет json") is None


def test_rule_backend_on_whole_check_set():
    """Без модели: запасные разборы на всём check.csv соблюдают контракт (0 утечек, язык, 2–4 шага)."""
    tutor = Tutor(backend="rule")
    with (ROOT / "data" / "check.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            payload = {k: row[k] for k in ROW}
            answer, _ = tutor.answer(payload)
            check_contract(answer, payload)


def test_unseen_topic_uses_generic_fallback():
    row = {"id": "x", "subject": "chemistry", "language": "kk", "task": "Изотоптың жартылай ыдырау кезеңін анықтаңыз: 100 г заттан 12,5 г қалды, 24 сағат өтті.",
           "correct_answer": "8", "student_answer": "3"}
    answer, _, info = Tutor(backend="rule").explain(row)
    check_contract(answer, row)


def test_prompt_format():
    prompt = render(build_messages(ROW))
    assert prompt.startswith("<|im_start|>system\n") and prompt.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")
    assert "Ответ ученика: −256 — неверно" in prompt and "Связь с верным: ÷2" in prompt
    assert "root ::=" in GRAMMAR
    with (ROOT / "data" / "train.csv").open(encoding="utf-8") as f:
        ref = reference_text(next(csv.DictReader(f)))
    assert 4 <= len(ref.splitlines()) <= 6


def test_http_contract():
    from fastapi.testclient import TestClient
    from app import server

    server.tutor.backend = FakeBackend([GOOD])
    client = TestClient(server.app)
    assert client.get("/health").status_code == 200
    resp = client.post("/tutor", json=ROW)
    assert resp.status_code == 200 and set(resp.json()) == {"diagnosis", "hint_steps", "check_question"}
    # числа вместо строк, лишние и пропущенные поля не ломают сервис
    resp = client.post("/tutor", json={"id": 5, "subject": "math", "language": "ru", "task": "2 + 2 = ?",
                                       "correct_answer": 4, "student_answer": 5, "level": "школа"})
    assert resp.status_code == 200 and len(resp.json()["hint_steps"]) >= 2
    assert client.post("/tutor", json={}).status_code == 200
    assert client.get("/").status_code == 200 and client.get("/stats").json()["requests"] >= 1


def test_cors_for_project_page():
    from fastapi.testclient import TestClient
    from app import server

    server.tutor.backend = FakeBackend([GOOD])
    client = TestClient(server.app)
    pre = client.options("/tutor", headers={"Origin": "https://example.github.io",
                                            "Access-Control-Request-Method": "POST"})
    assert pre.status_code == 204 and pre.headers["access-control-allow-origin"] == "*"
    resp = client.post("/tutor", json=ROW, headers={"Origin": "https://example.github.io"})
    assert resp.headers["access-control-allow-origin"] == "*"
    assert "X-Tutor-Source" in resp.headers["access-control-expose-headers"]


# ---------------------------------------------------------------- находки независимой проверки

def test_long_text_answer_does_not_hang():
    import time
    from app.answers import to_number
    start = time.perf_counter()
    assert to_number("3 моль газа занимают больший объём, чем 2") is None
    assert to_number("5 килограммов на метр кубический (кг/м3)") is None
    assert time.perf_counter() - start < 0.5


def test_units_and_variables_must_match():
    assert not is_right("5 г", "5 кг") and not is_right("y = 4", "x = 4")
    assert is_right("5", "5 кг") and is_right("x = 4", "4") and is_right("20 м/с", "20 м/с")


def test_truncated_output_gets_fallback_question():
    cut = GOOD.rsplit("\n", 1)[0] + "\nЧему равна производная (2x)² по твоему спо"

    class Limited(FakeBackend):
        def generate(self, *a, **k):
            text, meta = super().generate(*a, **k)
            return text, dict(meta, limit=True)

    tutor = Tutor(backend="rule")
    tutor.backend = Limited([cut])
    answer, _, _ = tutor.explain(ROW)
    assert not answer.check_question.endswith("спо") and answer.check_question.endswith("?")
    check_contract(answer, ROW)


def test_truncated_json_is_salvaged_not_dumped_into_diagnosis():
    raw = '{"diagnosis": "Ты не умножил на производную внутренней функции.", "hint_steps": ["Вспомни правило цепочки", "Найди произв'
    answer, _, _ = make([raw, raw]).explain(ROW)
    assert "{" not in answer.diagnosis and "hint_steps" not in answer.diagnosis
    check_contract(answer, ROW)


def test_code_in_steps_is_not_corrupted():
    assert guard.clean("возведи 2 в степень: 2**9") == "возведи 2 в степень: 2**9"
    assert guard.clean("метод __init__ класса") == "метод __init__ класса"
    assert guard.clean("**Найди** производную") == "Найди производную"


def test_ratio_to_correct_answer_is_a_leak():
    assert guard.leaks("Твой ответ ровно вдвое меньше правильного.", "−512", ROW["task"])
    assert guard.leaks("Умножь свой результат на 2.", "−512", ROW["task"])


@pytest.mark.parametrize("correct", ["да", "не", "стек", "формуланы"])
def test_word_answers_keep_two_steps_and_do_not_leak(correct):
    row = {"subject": "informatics", "language": "kk", "task": "Деректер құрылымы туралы сұрақ.",
           "correct_answer": correct, "student_answer": "жоқ"}
    answer, _, _ = Tutor(backend="rule").explain(row)
    assert len(answer.hint_steps) >= 2
    assert not re.search(rf"(?<!\w){correct}(?!\w)", answer.text().lower())


def test_confirmation_wording():
    row = dict(ROW, student_answer="−512")
    ok = "Верно, ошибок нет: правило цепочки применено правильно.\nПроговори правило цепочки\nПроверь подстановкой\nЧто изменится при другой степени?"
    answer, _, info = make([ok]).explain(row)
    assert info["source"] == "model"
    partial = "Верно выбрано правило степени, но ты не умножил на производную внутренней функции.\nВспомни правило цепочки\nНайди производную внутренней функции\nЧто даёт производная (2x)²?"
    answer, _, info = make([partial]).explain(ROW)
    assert info["source"] == "model"


def test_neighbour_fallback_does_not_carry_foreign_numbers():
    answer, _, _ = Tutor(backend="rule").explain(ROW)
    text = " ".join(answer.hint_steps)
    assert "3x" not in text and "x = 1" not in text


def test_slow_start_and_queue_do_not_block_for_long():
    import time

    class Down(FakeBackend):
        def ready(self):
            return False

    tutor = Tutor(backend="rule")
    tutor.backend, tutor.ready_wait = Down([GOOD]), 0.5
    start = time.perf_counter()
    answer, _, info = tutor.explain(ROW)
    assert time.perf_counter() - start < 3 and info["source"] == "fallback"
    check_contract(answer, ROW)


def test_http_never_fails_on_odd_payloads():
    from fastapi.testclient import TestClient
    from app import server

    server.tutor.backend = FakeBackend([GOOD])
    client = TestClient(server.app)
    odd = [dict(ROW, student_answer=None), dict(ROW, task=["a", "b"]), dict(ROW, language=True),
           dict(ROW, correct_answer="1e400"), dict(ROW, student_answer="9" * 400), dict(ROW, subject=None, id=None)]
    for payload in odd:
        resp = client.post("/tutor", json=payload)
        assert resp.status_code == 200, payload
        body = resp.json()
        assert body["diagnosis"] and len(body["hint_steps"]) >= 2 and body["check_question"]
