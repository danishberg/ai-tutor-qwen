"""Страж ответа: утечки, язык, чистка. Запуск: python -m pytest -q"""

import csv
import re
from pathlib import Path

from app import guard
from app.answers import is_right, relation, to_number

ROOT = Path(__file__).resolve().parent.parent


def rows(name):
    with (ROOT / "data" / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_number_parsing():
    assert to_number("−512") == -512
    assert to_number("11,5") == to_number("11.50")
    assert to_number("8/5") == to_number("1,6")
    assert to_number("x = 4") == 4
    assert to_number("20 м/с") == 20
    assert to_number("(−2; 2)") is None


def test_is_right_matches_labels():
    for r in rows("train.csv") + rows("check.csv") + rows("synthetic.csv"):
        assert is_right(r["student_answer"], r["correct_answer"]) == (r["is_correct"] == "true"), r["id"]


def test_relation_codes():
    assert relation("600", "75") == "×8"
    assert relation("−10", "10") == "знак"
    assert relation("300", "27") == "+273"
    assert relation("0,002", "2") == "÷1000"
    assert relation("1011011", "1101101") == ""


def test_leaks_caught():
    task = "Найдите f′(0), если f(x) = (2x − 4)^4."
    assert guard.leaks("Получится −512.", "−512", task)
    assert guard.leaks("Ответ: -512", "−512", task)
    assert guard.leaks("Должно выйти 512 со знаком минус", "−512", task)
    assert guard.leaks("Итого 51 573", "51573", "C975₁₆")
    assert guard.leaks("x=13", "13", "sin(4x) = 0 на [0; 3π]")
    assert guard.leaks("там тринадцать корней", "13", "sin(4x) = 0 на [0; 3π]")
    assert guard.leaks("түбірлер саны он үш", "13", "sin(4x) = 0, [0; 3π]")
    assert guard.leaks("это примерно 1,6", "8/5", "lim sin(8x)/(5x)")
    assert guard.leaks("решение — от −4 до 28", "(−4; 28)", "log₀,₅(x + 4) > −5")
    assert guard.leaks("Правильный ответ — это площадь круга", "78,5", "диаметр 10")


def test_no_false_leaks():
    assert not guard.leaks("Раздели на 8, затем на 1024", "75", "640×240, палитра 16 цветов")
    assert not guard.leaks("Подставь x = 0 в производную", "−512", "Найдите f′(0), если f(x) = (2x − 4)^4.")
    assert not guard.leaks("Сделай два шага и проверь", "2", "x² − 4 = 0, меньший корень по модулю")
    # число из условия утечкой не считается (как в официальной проверке)
    assert not guard.leaks("Посмотри на число 46 в массиве", "46", "a = [41, 23, 46, 4]; a[2] = ?")


def test_references_pass_strict_guard():
    """Эталонные разборы организаторов не должны браковаться стражем."""
    rejected = 0
    for r in rows("train.csv") + rows("check.csv"):
        right = r["is_correct"] == "true"
        for text in [r["ref_diagnosis"], *re.split(r"\s\|\s", r["ref_hints"]), r["ref_check"]]:
            rejected += not guard.field_ok(text, r["language"], r["correct_answer"], r["task"], right)
    assert rejected == 0


def test_language():
    assert guard.language_ok("Ты не учёл область определения логарифма.", "ru")
    assert not guard.language_ok("Сен логарифмнің анықталу облысын ескермедің.", "ru")
    assert guard.language_ok("Сен логарифмнің анықталу облысын ескермедің.", "kk")
    assert not guard.language_ok("Ты не учёл область определения логарифма и потерял корень.", "kk")
    assert guard.language_ok("1 байт = 8 бит", "kk")
    assert not guard.language_ok("这是中文", "ru")


def test_clean_and_degenerate():
    assert guard.clean("1. **Найди** производную<|im_end|>") == "Найди производную"
    assert guard.clean("Шаг 2: Подставь значение") == "Подставь значение"
    assert guard.clean("- Қадам 1: Формуланы жаз") == "Формуланы жаз"
    assert guard.looks_degenerate("да да да да да да да да да да да да да да")
    assert guard.looks_degenerate("...")
    assert not guard.looks_degenerate("T = t + 273")


def test_strip_leak_keeps_safe_sentence():
    text = "Ты забыл правило цепочки. Должно получиться −512."
    assert guard.strip_leak(text, "−512", "f(x) = (2x − 4)^4") == "Ты забыл правило цепочки."
