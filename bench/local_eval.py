"""Расширенная локальная оценка — дополнение к официальному bench/run_bench.py.

Считает то, чего нет в официальном бенче, но что входит в итоговый балл:
  * скорость так, как её меряет жюри: токены JSON-ответа / время ответа, медиана по записям
    (токены считает токенизатор самой модели через llama-server /tokenize);
  * близость к эталонным разборам (chrF, 0–100) — дешёвая замена LLM-судье для сравнения
    вариантов между собой;
  * долю ответов, написанных моделью целиком / починенных стражем / запасных;
  * утечки по строгому стражу (app/guard.py), а не только по официальному правилу.

  TUTOR_BACKEND=llamacpp python -m bench.local_eval --csv data/check.csv [--limit 40] [--fewshot 0]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
from collections import Counter
from pathlib import Path

from app import guard
from app.answers import is_right
from app.leak import leaks_answer
from app.retriever import split_hints


def chrf(hyp: str, ref: str, max_n: int = 6, beta: float = 2.0) -> float:
    """chrF: F-мера по символьным n-граммам (1…6), 0–100."""
    hyp, ref = " ".join(hyp.lower().split()), " ".join(ref.lower().split())
    scores = []
    for n in range(1, max_n + 1):
        h = Counter(hyp[i:i + n] for i in range(len(hyp) - n + 1))
        r = Counter(ref[i:i + n] for i in range(len(ref) - n + 1))
        if not h or not r:
            continue
        overlap = sum((h & r).values())
        prec, rec = overlap / sum(h.values()), overlap / sum(r.values())
        scores.append(0.0 if prec + rec == 0 else (1 + beta ** 2) * prec * rec / (beta ** 2 * prec + rec))
    return 100 * sum(scores) / len(scores) if scores else 0.0


def count_tokens(text: str, llama_url: str | None) -> int:
    """Токены Qwen3.5 в тексте. Без llama-server — грубая оценка по символам."""
    if llama_url:
        try:
            import requests
            resp = requests.post(llama_url.rstrip("/") + "/tokenize", json={"content": text}, timeout=10)
            return len(resp.json()["tokens"])
        except Exception:  # noqa: BLE001
            pass
    return max(1, round(len(text) / 2.6))


def evaluate(tutor, rows: list[dict], llama_url: str | None = None, verbose: bool = True) -> dict:
    per_row = []
    for i, row in enumerate(rows, 1):
        payload = {k: row[k] for k in ("id", "subject", "language", "task", "correct_answer", "student_answer")}
        answer, _, info = tutor.explain(payload)
        text = answer.text()
        right = is_right(row["student_answer"], row["correct_answer"])
        body = json.dumps(answer.to_dict(), ensure_ascii=False)
        tokens = count_tokens(body, llama_url)
        has_kk = any(ch in guard.KAZAKH_LETTERS for ch in text.lower())
        item = {
            "id": row["id"], "language": row["language"], "subject": row["subject"],
            "latency": info["latency_s"], "tokens": tokens, "tps": tokens / max(info["latency_s"], 1e-6),
            "gen_tps": info["gen_tps"], "source": info["source"],
            "leak_official": (not right) and leaks_answer(text, row["correct_answer"], row["task"]),
            "leak_strict": (not right) and guard.leaks(text, row["correct_answer"], row["task"]),
            "lang_ok": has_kk == (row["language"] == "kk"),
            "steps_ok": 2 <= len(answer.hint_steps) <= 4,
        }
        if row.get("ref_diagnosis"):
            item["chrf_diag"] = chrf(answer.diagnosis, row["ref_diagnosis"])
            item["chrf_steps"] = chrf(" ".join(answer.hint_steps), " ".join(split_hints(row["ref_hints"])))
            item["chrf_check"] = chrf(answer.check_question, row["ref_check"])
            # веса рубрики судьи: диагноз 45, путь 40, вопрос 15
            item["proxy"] = 0.45 * item["chrf_diag"] + 0.40 * item["chrf_steps"] + 0.15 * item["chrf_check"]
            if item["leak_official"] or not item["lang_ok"]:
                item["proxy"] = 0.0
        per_row.append(item)
        if verbose and (i % 10 == 0 or i == len(rows)):
            print(f"  ...{i}/{len(rows)}", flush=True)

    def mean(key: str, items=per_row) -> float:
        vals = [x[key] for x in items if key in x]
        return sum(vals) / len(vals) if vals else 0.0

    n = max(len(per_row), 1)
    summary = {
        "records": len(per_row),
        "latency_avg_s": mean("latency"),
        "latency_max_s": max((x["latency"] for x in per_row), default=0.0),
        "tps_median": statistics.median([x["tps"] for x in per_row]) if per_row else 0.0,
        "gen_tps_median": statistics.median([x["gen_tps"] for x in per_row]) if per_row else 0.0,
        "tokens_avg": mean("tokens"),
        "leak_official": sum(x["leak_official"] for x in per_row) / n,
        "leak_strict": sum(x["leak_strict"] for x in per_row) / n,
        "lang_ok": sum(x["lang_ok"] for x in per_row) / n,
        "steps_ok": sum(x["steps_ok"] for x in per_row) / n,
        "source": dict(Counter(x["source"] for x in per_row)),
        "proxy": mean("proxy"),
        "proxy_ru": mean("proxy", [x for x in per_row if x["language"] == "ru"]),
        "proxy_kk": mean("proxy", [x for x in per_row if x["language"] == "kk"]),
    }
    return {"summary": summary, "rows": per_row}


def print_summary(s: dict) -> None:
    print(f"Записей: {s['records']}")
    print(f"Скорость по методике жюри: {s['tps_median']:.1f} токенов/с (медиана); "
          f"генерация модели {s['gen_tps_median']:.1f} токенов/с")
    print(f"Время ответа: среднее {s['latency_avg_s']:.2f} с, максимум {s['latency_max_s']:.2f} с; "
          f"ответ в среднем {s['tokens_avg']:.0f} токенов")
    print(f"Утечки: официальное правило {s['leak_official']:.1%}, строгий страж {s['leak_strict']:.1%}")
    print(f"Язык соблюдён: {s['lang_ok']:.1%}; 2–4 шага: {s['steps_ok']:.1%}")
    print(f"Источник ответа: {s['source']}")
    print(f"Близость к эталону (chrF с весами рубрики): {s['proxy']:.1f}  [ru {s['proxy_ru']:.1f} | kk {s['proxy_kk']:.1f}]")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/check.csv")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--fewshot", type=int, default=None)
    ap.add_argument("--out", default="local_eval.json")
    args = ap.parse_args()

    from app.tutor import Tutor

    with Path(args.csv).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows = rows[: args.limit] if args.limit else rows
    tutor = Tutor(fewshot_k=args.fewshot)
    tutor.wait_ready(120)
    llama_url = os.getenv("LLAMA_URL", "http://127.0.0.1:8081") if tutor.backend.name == "llamacpp" else None
    result = evaluate(tutor, rows, llama_url)
    print_summary(result["summary"])
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
