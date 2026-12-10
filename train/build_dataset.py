"""Собирает обучающую выборку для дообучения: промпт (ChatML) → ответ в строчном формате.

Промпты строятся ТЕМ ЖЕ кодом, что и в сервисе (app/prompt.py, app/retriever.py), поэтому
модель учится ровно на том формате, который увидит в Docker-образе.

Что попадает в выборку:
  * data/train.csv      — 2000 открытых записей с эталонными разборами;
  * data/synthetic.csv  — синтетика по 32 новым темам (train/synth.py);
  * половина примеров идёт с найденной похожей задачей в промпте (режим FEWSHOT_K=1),
    половина — без неё (FEWSHOT_K=0), чтобы модель одинаково работала в обоих режимах;
  * похожая задача ищется без самой записи (leave-one-out) и кладётся только при близости
    выше порога — как и в сервисе.
Эталоны с утечкой ответа (по строгому стражу) в выборку не попадают.

Запуск:  python -m train.build_dataset --out sft.jsonl [--val data/check.csv --val-out val.jsonl]
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

from app import guard
from app.answers import is_right
from app.prompt import IM_END, build_messages, reference_text, render
from app.retriever import Retriever

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("ref_diagnosis") and r.get("ref_hints")]


def clean_target(row: dict) -> bool:
    right = is_right(row["student_answer"], row["correct_answer"])
    return right or not guard.leaks(reference_text(row), row["correct_answer"], row["task"])


def make_example(row: dict, retriever: Retriever, with_shot: bool, min_sim: float) -> dict:
    shots: list[dict] = []
    if with_shot:
        right = is_right(row["student_answer"], row["correct_answer"])
        found = retriever.search(row, k=1, right=right, exclude_id=row["id"])
        shots = [r for r, sim in found if sim >= min_sim]
    return {"id": row["id"], "language": row["language"], "shots": len(shots),
            "prompt": render(build_messages(row, shots)),
            "completion": reference_text(row) + IM_END}


def build(rows: list[dict], index_rows: list[dict], shot_share: float, min_sim: float,
          seed: int, both: bool = False) -> list[dict]:
    rng = random.Random(seed)
    retriever = Retriever(index_rows)
    out = []
    for row in rows:
        if not clean_target(row):
            continue
        if both:  # оценочная выборка: оба режима для каждой записи
            out.append(make_example(row, retriever, False, min_sim))
            out.append(make_example(row, retriever, True, min_sim))
        else:
            out.append(make_example(row, retriever, rng.random() < shot_share, min_sim))
    rng.shuffle(out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="*", default=["data/train.csv", "data/synthetic.csv", "data/extra.csv"])
    ap.add_argument("--val", default="data/check.csv")
    ap.add_argument("--out", default="sft.jsonl")
    ap.add_argument("--val-out", default="val.jsonl")
    ap.add_argument("--shot-share", type=float, default=0.5)
    ap.add_argument("--min-sim", type=float, default=0.7)
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()

    rows: list[dict] = []
    for name in args.train:
        part = load(ROOT / name)
        print(f"{name}: {len(part)} записей")
        rows.extend(part)
    examples = build(rows, rows, args.shot_share, args.min_sim, args.seed)
    Path(args.out).write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in examples),
                              encoding="utf-8")
    with_shot = sum(1 for e in examples if e["shots"])
    print(f"{args.out}: {len(examples)} примеров ({with_shot} с похожей задачей в промпте), "
          f"отброшено с утечкой: {len(rows) - len(examples)}")

    val_rows = load(ROOT / args.val)
    if val_rows:
        val = build(val_rows, rows, 0.5, args.min_sim, args.seed)
        Path(args.val_out).write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in val),
                                      encoding="utf-8")
        print(f"{args.val_out}: {len(val)} примеров для контроля (check.csv в обучении не участвует)")


if __name__ == "__main__":
    main()
