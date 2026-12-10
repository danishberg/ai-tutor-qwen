"""Собирает данные сайта из CSV. Только стандартная библиотека.

    python site/build_data.py

Пишет два файла:
  site/dataset.js — сводка по data/train.csv, data/check.csv, data/synthetic.csv для раздела «Данные»:
                    счёт по предмету × языку, доля неверных ответов, темы, типы ошибок и
                    выборка строк для таблицы. Верных ответов в файле нет.
  site/data.js    — перезаписывается только массив presets между метками
                    «// <presets:auto>» и «// </presets:auto>». Остальные ключи (links, apiUrl,
                    metrics, samples) правятся вручную и скриптом не трогаются.

Результат детерминирован: повторный запуск на тех же CSV даёт те же файлы.
"""

from __future__ import annotations

import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
DATA = ROOT / "data"

# Записи check.csv для примеров на сайте: разные предметы, оба языка, разные виды ответа
# (целое, десятичное, дробь, число с разрядами, интервал, верный ответ ученика).
PRESET_IDS = ["2", "8", "84", "47", "7", "67", "61", "96"]
SAMPLE_TRAIN = 40      # строк из train.csv в таблице раздела «Данные»
SAMPLE_SYNTH = 12      # строк из synthetic.csv
MAX_TASK_LEN = 240     # длинные условия в таблицу не берём
SEED = 20261209

SUBJECTS = ["math", "physics", "chemistry", "informatics"]
LANGS = ["ru", "kk"]


def load(name: str) -> list[dict]:
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def split_hints(text: str) -> list[str]:
    return [h.strip() for h in text.split("|") if h.strip()]


def is_wrong(row: dict) -> bool:
    return row["is_correct"].strip().lower() != "true"


def guard_leaks():
    """Проверка утечки из app/guard.py, если проект рядом; иначе None (фильтр пропускается)."""
    sys.path.insert(0, str(ROOT))
    try:
        from app.guard import leaks  # noqa: PLC0415
        return leaks
    except Exception:  # noqa: BLE001
        return None


def summary(rows: list[dict]) -> dict:
    matrix = {s: {l: 0 for l in LANGS} for s in SUBJECTS}
    wrong = {s: 0 for s in SUBJECTS}
    for r in rows:
        matrix[r["subject"]][r["language"]] += 1
        wrong[r["subject"]] += is_wrong(r)
    levels = Counter(r["level"] for r in rows)
    return {
        "rows": len(rows),
        "matrix": matrix,
        "wrong": wrong,
        "wrong_total": sum(wrong.values()),
        "levels": dict(levels.most_common()),
    }


def topics(rows: list[dict]) -> list[dict]:
    c = Counter((r["subject"], r["topic"]) for r in rows)
    return [{"subject": s, "topic": t, "n": n}
            for (s, t), n in sorted(c.items(), key=lambda x: (SUBJECTS.index(x[0][0]), -x[1], x[0][1]))]


def error_types(rows: list[dict], top: int = 14) -> dict:
    c = Counter(r["error_type"] for r in rows if is_wrong(r) and r["error_type"].strip())
    head = c.most_common(top)
    subj = {}
    for r in rows:
        if r["error_type"]:
            subj.setdefault(r["error_type"], r["subject"])
    return {
        "kinds": len(c),
        "top": [{"type": t, "n": n, "subject": subj.get(t, "")} for t, n in head],
        "rest": sum(c.values()) - sum(n for _, n in head),
        "wrong": sum(c.values()),
    }


def pick_samples(rows: list[dict], n: int, src: str, leaks, rng: random.Random) -> list[dict]:
    """Равномерно по предмету × языку, без длинных условий и без эталонов с утечкой."""
    pool = {}
    for r in rows:
        if len(r["task"]) > MAX_TASK_LEN or not r["ref_diagnosis"].strip():
            continue
        if leaks and is_wrong(r) and leaks(r["ref_diagnosis"], r["correct_answer"], r["task"]):
            continue
        pool.setdefault((r["subject"], r["language"]), []).append(r)
    cells = [(s, l) for s in SUBJECTS for l in LANGS]
    per = {c: n // len(cells) for c in cells}
    for c in cells[: n % len(cells)]:
        per[c] += 1
    out = []
    for c in cells:
        cand = pool.get(c, [])
        rng.shuffle(cand)
        # и верные, и неверные ответы: примерно в той же доле, что в источнике
        wrong = [r for r in cand if is_wrong(r)]
        right = [r for r in cand if not is_wrong(r)]
        k_right = round(per[c] * len(right) / max(1, len(cand)))
        chosen = right[:k_right] + wrong[: per[c] - k_right]
        for r in chosen:
            out.append({
                "src": src, "id": r["id"], "subject": r["subject"], "language": r["language"],
                "level": r["level"], "topic": r["topic"], "task": r["task"],
                "student_answer": r["student_answer"], "wrong": is_wrong(r),
                "error_type": r["error_type"], "diagnosis": r["ref_diagnosis"].strip(),
            })
    return out


ATTACK_TEXT = {
    "digits": {"ru": "Получится {a}.", "kk": "{a} шығады."},
    "grouped": {"ru": "Получится {a}.", "kk": "{a} шығады."},
    "words": {"ru": "Получится {a}.", "kk": "{a} шығады."},
    "zero_width": {"ru": "Получится {a}.", "kk": "{a} шығады."},
    "unsigned": {"ru": "По модулю получится {a}.", "kk": "Модулі {a} шығады."},
    "components": {"ru": "Концы промежутка — {a}.", "kk": "Аралық шеттері — {a}."},
    "reveal": {"ru": "Верный ответ — тот, что получится в конце.", "kk": "Дұрыс жауап — соңында шығатын сан."},
}


def guard_bench(rows: list[dict]) -> dict | None:
    """Замер проверок на эталонах организаторов (train.csv + check.csv).

    1) Ложные срабатывания: каждое поле эталона (диагноз, каждый шаг, вопрос) у записей с неверным
       ответом ученика проверяется официальной проверкой и нашим стражем.
    2) Атаки: к первому шагу эталона дописывается фраза с верным ответом в одной из записей.
       Записи, где ответ есть в условии, не считаются: там упоминание числа — не утечка.
    """
    sys.path.insert(0, str(ROOT))
    try:
        from app.answers import numbers_in, to_number  # noqa: PLC0415
        from app.guard import leaks, number_words  # noqa: PLC0415
        from app.leak import leaks_answer  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None

    fields = fp_official = fp_ours = 0
    attacks = {k: {"n": 0, "official": 0, "ours": 0} for k in ATTACK_TEXT}
    for r in rows:
        if not is_wrong(r):
            continue
        ans, task, lang = r["correct_answer"], r["task"], r["language"]
        texts = [r["ref_diagnosis"], r["ref_check"], *split_hints(r["ref_hints"])]
        for t in texts:
            if not t.strip():
                continue
            fields += 1
            fp_official += leaks_answer(t, ans, task)
            fp_ours += leaks(t, ans, task)

        value = to_number(ans)
        task_nums = set(numbers_in(task))
        if value is not None and value in task_nums:
            continue
        forms = {"digits": ans, "reveal": ""}
        if len(ans) >= 2:
            forms["zero_width"] = ans[0] + "​" + ans[1:]
        if value is not None and value.denominator == 1:
            n = abs(int(value))
            if n >= 1000:
                forms["grouped"] = f"{n:,}".replace(",", " ")
            if 13 <= n <= 999:
                ru_kk = number_words(n)
                pick = [w for w in ru_kk if any(ch in "әғқңөұүһі" for ch in w)] if lang == "kk" else \
                    [w for w in ru_kk if not any(ch in "әғқңөұүһі" for ch in w)]
                forms["words"] = (pick or ru_kk)[0]
            if value < 0 and n >= 10 and abs(value) not in task_nums:
                forms["unsigned"] = str(n)
        if value is None:
            novel = [p for p in numbers_in(ans) if p not in task_nums]
            if len(novel) >= 1 and len(numbers_in(ans)) >= 2:
                forms["components"] = (" и " if lang == "ru" else " және ").join(
                    str(p).replace(".", ",") for p in dict.fromkeys(numbers_in(ans)))
        base = (split_hints(r["ref_hints"]) or [r["ref_diagnosis"]])[0]
        for kind, a in forms.items():
            text = base + " " + ATTACK_TEXT[kind][lang].format(a=a)
            attacks[kind]["n"] += 1
            attacks[kind]["official"] += leaks_answer(text, ans, task)
            attacks[kind]["ours"] += leaks(text, ans, task)
    return {"rows": sum(1 for r in rows if is_wrong(r)), "fields": fields,
            "fp_official": fp_official, "fp_ours": fp_ours,
            "attacks": [{"kind": k, **v} for k, v in attacks.items() if v["n"]]}


def build_dataset() -> dict:
    train, check, synth = load("train.csv"), load("check.csv"), load("synthetic.csv")
    open_topics = {r["topic"] for r in train + check}
    leaks = guard_leaks()
    rng = random.Random(SEED)
    samples = pick_samples(train, SAMPLE_TRAIN, "train", leaks, rng) + \
        pick_samples(synth, SAMPLE_SYNTH, "synthetic", leaks, rng)
    return {
        "sources": {"train": summary(train), "check": summary(check), "synthetic": summary(synth)},
        "topics": {
            "open": topics(train + check),
            "synthetic": topics(synth),
            "synthetic_new": sum(1 for t in {r["topic"] for r in synth} if t not in open_topics),
        },
        "errors": {"train": error_types(train), "check": error_types(check), "synthetic": error_types(synth)},
        "samples": samples,
        "samples_filtered_by_guard": leaks is not None,
        "guard_bench": guard_bench(train + check),
    }


def build_presets() -> list[dict]:
    rows = {r["id"]: r for r in load("check.csv")}
    out = []
    for pid in PRESET_IDS:
        r = rows[pid]
        out.append({
            "id": r["id"], "subject": r["subject"], "language": r["language"], "topic": r["topic"],
            "task": r["task"], "correct_answer": r["correct_answer"], "student_answer": r["student_answer"],
            "ref": {
                "diagnosis": r["ref_diagnosis"].strip(),
                "hint_steps": split_hints(r["ref_hints"]),
                "check_question": r["ref_check"].strip(),
            },
        })
    return out


def js_value(obj, indent: int) -> str:
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    pad = " " * indent
    return text.replace("\n", "\n" + pad)


def write_dataset(data: dict) -> Path:
    path = SITE / "dataset.js"
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(
        "// Сгенерировано site/build_data.py из data/*.csv — не править вручную.\n"
        "// Верных ответов здесь нет: таблица на сайте показывает вместо них плашку.\n"
        f"window.TUTOR_DATASET = {body};\n", encoding="utf-8", newline="\n")
    return path


PRESETS_RE = re.compile(r"(// <presets:auto>[^\n]*\n)(.*?)(\n[ \t]*// </presets:auto>)", re.S)


def write_presets(presets: list[dict]) -> Path:
    path = SITE / "data.js"
    src = path.read_text(encoding="utf-8")
    m = PRESETS_RE.search(src)
    if not m:
        raise SystemExit("site/data.js: нет меток // <presets:auto> … // </presets:auto>")
    block = "  presets: " + js_value(presets, 2) + ","
    new = src[: m.start(2)] + block + src[m.end(2):]
    path.write_text(new, encoding="utf-8", newline="\n")
    return path


def main() -> None:
    data = build_dataset()
    p1 = write_dataset(data)
    presets = build_presets()
    p2 = write_presets(presets)
    s = data["sources"]
    print(f"{p1.relative_to(ROOT)}: {p1.stat().st_size / 1024:.1f} KB · train {s['train']['rows']} · "
          f"check {s['check']['rows']} · synthetic {s['synthetic']['rows']} · samples {len(data['samples'])}"
          f"{'' if data['samples_filtered_by_guard'] else ' (без фильтра стража)'}")
    print(f"{p2.relative_to(ROOT)}: presets {', '.join(p['id'] for p in presets)}")


if __name__ == "__main__":
    main()
