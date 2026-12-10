"""Промпт репетитора — единый источник формата и для дообучения, и для сервиса.

Модель пишет не JSON, а 4–6 коротких строк: диагноз, 2–4 шага, проверочный вопрос.
JSON с ключами собирает код. Так модель не тратит токены на служебную разметку
(экономия ~20 % генерации), а формат ответа сервиса гарантирован всегда.

Промпт собирается в ChatML здесь же, а не шаблоном llama-server: дообучение (train/) и
сервис (app/) используют одну и ту же функцию, расхождение форматов исключено.
"""

from __future__ import annotations

from pathlib import Path

from app.answers import is_right, relation
from app.retriever import split_hints

ROOT = Path(__file__).resolve().parent.parent
SYSTEM_PROMPT = (ROOT / "prompts" / "system.txt").read_text(encoding="utf-8").strip()

IM_START, IM_END = "<|im_start|>", "<|im_end|>"
# Qwen3.5 по умолчанию «думает»; пустой блок размышлений выключает это (как enable_thinking=False)
NO_THINK = "<think>\n\n</think>\n\n"

SUBJECT_NAMES = {"math": "математика", "physics": "физика", "chemistry": "химия",
                 "informatics": "информатика"}

# Грамматика llama.cpp (GBNF): 4–6 непустых строк. Гарантирует разбираемый ответ.
GRAMMAR = r'''root ::= line "\n" line "\n" line ("\n" line)? ("\n" line)? "\n" line
line ::= [^\n\x00-\x1f] [^\n]*
'''


def user_message(row: dict) -> str:
    """Запрос ученика. Статус ответа и связь с верным считает код, а не модель."""
    right = is_right(row["student_answer"], row["correct_answer"])
    verdict = "верно" if right else "неверно"
    subject = SUBJECT_NAMES.get(row.get("subject", ""), row.get("subject", "") or "—")
    lines = [
        f"Язык: {row['language']}. Предмет: {subject}.",
        f"Задача: {row['task']}",
        f"Верный ответ: {row['correct_answer']}",
        f"Ответ ученика: {row['student_answer']} — {verdict}",
    ]
    if not right:
        rel = relation(row["student_answer"], row["correct_answer"], row["task"])
        if rel:
            lines.append(f"Связь с верным: {rel}")
    return "\n".join(lines)


def target_text(diagnosis: str, hint_steps: list[str], check_question: str) -> str:
    """Эталонный ответ в строчном формате (то, чему учится модель)."""
    one = lambda s: " ".join(str(s).split())  # noqa: E731
    return "\n".join([one(diagnosis), *[one(h) for h in hint_steps], one(check_question)])


def reference_text(row: dict) -> str:
    return target_text(row["ref_diagnosis"], split_hints(row["ref_hints"])[:4], row["ref_check"])


def build_messages(row: dict, shots: list[dict] | None = None) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for ex in shots or []:
        messages.append({"role": "user", "content": user_message(ex)})
        messages.append({"role": "assistant", "content": reference_text(ex)})
    messages.append({"role": "user", "content": user_message(row)})
    return messages


def render(messages: list[dict], add_generation_prompt: bool = True) -> str:
    """ChatML-разметка Qwen. Ответы ассистента идут с пустым блоком размышлений."""
    parts = []
    for m in messages:
        content = m["content"]
        if m["role"] == "assistant":
            content = NO_THINK + content
        parts.append(f"{IM_START}{m['role']}\n{content}{IM_END}\n")
    if add_generation_prompt:
        parts.append(f"{IM_START}assistant\n{NO_THINK}")
    return "".join(parts)


def system_prefix() -> str:
    """Общее начало всех промптов — прогревается при старте и лежит в KV-кэше."""
    return f"{IM_START}system\n{SYSTEM_PROMPT}{IM_END}\n{IM_START}user\n"
