"""Собирает site/data.js из результатов прогона. Только стандартная библиотека.

    PYTHONIOENCODING=utf-8 python site/build_data.py      (из корня репозитория)

Источники:
  bench_results.json        — метрики и ответы модели официального бенча на data/check.csv;
  BENCH_REPORT.md           — дата прогона, размер файла модели, SHA-256, машина;
  work/local_eval.json      — медиана токенов в секунду (локальный прогон на тех же 100 записях);
  work/gguf/selection.json  — выбранное квантование и режим ускорения llama.cpp;
  data/check.csv            — условие задачи, верный ответ и ответ ученика для примеров;
  data/train.csv, data/synthetic.csv — размеры обучающих данных.

data.js перезаписывается целиком. Результат детерминирован: те же файлы → тот же data.js.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent

LINKS = {
    "github": "https://github.com/danishberg/ai-tutor-qwen",
    "release": "https://github.com/danishberg/ai-tutor-qwen/releases/tag/v1.0",
    "kaggle": "https://www.kaggle.com/code/torekuzek/ai-tutor-qwen-train",
}

# Порядок примеров в переключателе: по одному на предмет × язык, затем один верный ответ ученика.
CELLS = [("math", "ru"), ("physics", "kk"), ("chemistry", "ru"), ("informatics", "kk"),
         ("math", "kk"), ("physics", "ru"), ("chemistry", "kk"), ("informatics", "ru")]
MAX_TASK_LEN = 200


def load_csv(name: str) -> list[dict]:
    with open(ROOT / "data" / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_json(rel: str) -> dict:
    with open(ROOT / rel, encoding="utf-8") as f:
        return json.load(f)


def need(pattern: str, text: str, what: str) -> str:
    m = re.search(pattern, text, re.M)
    if not m:
        raise SystemExit(f"BENCH_REPORT.md: не найдено поле «{what}» (шаблон {pattern!r})")
    return m.group(1).strip()


def build_metrics() -> dict:
    bench = load_json("bench_results.json")["metrics"]
    local = load_json("work/local_eval.json")["summary"]
    best = load_json("work/gguf/selection.json")["best"]
    report_path = ROOT / "BENCH_REPORT.md"
    if report_path.exists():
        report = report_path.read_text(encoding="utf-8")
        size_mb = int(need(r"^\| Файл модели \|.*?(\d+)\s*МБ", report, "Файл модели"))
        sha = need(r"^\| SHA-256 модели \| `?([0-9a-f]{64})`?", report, "SHA-256 модели")
        date = need(r"^Прогон:\s*(\d{4}-\d{2}-\d{2})", report, "Прогон")
        machine = need(r"^\| Машина \| (.+?) \|", report, "Машина")
    else:
        # Отчёта нет (например, бенч сейчас перезапускается): то же, что пишет run_bench.py, —
        # размер и SHA-256 файла модели, дата — время записи bench_results.json.
        model = ROOT / "models" / "model.gguf"
        if not model.exists():
            raise SystemExit("нет ни BENCH_REPORT.md, ни models/model.gguf")
        print("BENCH_REPORT.md не найден: размер и SHA-256 взяты из models/model.gguf")
        size_mb = round(model.stat().st_size / 2**20)
        h = hashlib.sha256()
        with open(model, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        sha = h.hexdigest()
        date = datetime.fromtimestamp((ROOT / "bench_results.json").stat().st_mtime).strftime("%Y-%m-%d")
        machine = ""

    quant = re.search(r"(Q\d_K_[SML]|Q\d_\d|Q\d_K|F16|BF16)", best.get("model", ""), re.I)
    spec = re.search(r"--spec-type\s+(\S+)", best.get("extra", ""))
    return {
        "records": bench["records"],
        "json_ok": bench["json_ok"],
        "leak": bench["leak"],
        "lang_ok": bench["lang_ok"],
        "latency_avg_s": round(bench["latency_avg_s"], 2),
        "latency_p95_s": round(bench["latency_p95_s"], 2),
        "tps_median": round(local["tps_median"], 1),
        "tps_records": local["records"],
        "model_size_mb": size_mb,
        "sha256": sha,
        "bench_date": date,
        "machine": machine,
        "quant": quant.group(1).upper() if quant else "",
        "speculative": spec.group(1) if spec else "",
    }


def build_training() -> dict:
    train, synth = load_csv("train.csv"), load_csv("synthetic.csv")
    return {"train_rows": len(train), "synthetic_rows": len(synth),
            "synthetic_topics": len({r["topic"] for r in synth})}


def build_samples() -> list[dict]:
    answers = {a["id"]: a for a in load_json("bench_results.json")["answers"]}
    rows = load_csv("check.csv")

    def ok(r: dict) -> bool:
        a = answers.get(r["id"])
        return bool(a) and not a.get("leak") and isinstance(a.get("answer"), dict) \
            and "\n" not in r["task"] and len(r["task"]) <= MAX_TASK_LEN

    def right(r: dict) -> bool:
        return r["is_correct"].strip().lower() == "true"

    chosen = []
    for subject, lang in CELLS:
        cand = [r for r in rows if r["subject"] == subject and r["language"] == lang and not right(r) and ok(r)]
        full = [r for r in cand if len(answers[r["id"]]["answer"].get("hint_steps") or []) >= 3]
        pick = (full or cand)[:1]
        chosen += pick
    chosen += [r for r in rows if right(r) and r["language"] == "ru" and ok(r)][:1]

    out = []
    for r in chosen:
        a = answers[r["id"]]
        ans = a["answer"]
        out.append({
            "id": r["id"], "subject": r["subject"], "language": r["language"], "topic": r["topic"],
            "task": r["task"], "correct_answer": r["correct_answer"], "student_answer": r["student_answer"],
            "student_right": right(r),
            "diagnosis": ans.get("diagnosis", ""),
            "hint_steps": list(ans.get("hint_steps") or []),
            "check_question": ans.get("check_question", ""),
            "latency_s": round(a.get("latency", 0.0), 2),
        })
    return out


def main() -> None:
    data = {"links": LINKS, "metrics": build_metrics(), "training": build_training(),
            "samples": build_samples()}
    body = json.dumps(data, ensure_ascii=False, indent=2)
    path = SITE / "data.js"
    path.write_text(
        "// Сгенерировано site/build_data.py — не править вручную.\n"
        "// Источники: bench_results.json, BENCH_REPORT.md, work/local_eval.json,\n"
        "// work/gguf/selection.json, data/*.csv.\n"
        f"window.TUTOR_DATA = {body};\n", encoding="utf-8", newline="\n")
    m = data["metrics"]
    print(f"{path.relative_to(ROOT)}: {len(data['samples'])} примеров "
          f"({', '.join(s['id'] for s in data['samples'])}); JSON {m['json_ok']:.0%}, утечки {m['leak']:.0%}, "
          f"язык {m['lang_ok']:.0%}, {m['latency_avg_s']} с, {m['tps_median']} ток/с, {m['model_size_mb']} МБ, "
          f"{m['bench_date']}")


if __name__ == "__main__":
    main()
