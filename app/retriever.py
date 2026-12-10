"""Поиск похожих задач (RAG) без сторонних библиотек: TF-IDF по символьным n-граммам.

Индекс строится при старте из открытых CSV, лежащих в образе. Вторая языковая модель
не используется — только счёт n-грамм и косинусная близость. Числа в условии заменяются
на «0», поэтому близкими считаются задачи одного типа с другими числами.

Найденная задача нужна трижды:
  1) как few-shot пример в промпте (если близость выше порога);
  2) как источник запасных формулировок, когда ответ модели забракован стражем;
  3) как признак «тема знакома» для статистики.
"""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from pathlib import Path

_DIGITS_RE = re.compile(r"\d+(?:[.,]\d+)?")
_SPACE_RE = re.compile(r"\s+")
_SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹", "00000000000000000000")


def canon(task: str) -> str:
    text = str(task).lower().translate(_SUB)
    text = _DIGITS_RE.sub("0", text)
    return _SPACE_RE.sub(" ", text).strip()


def grams(text: str, sizes: tuple[int, ...] = (3, 5)) -> dict[str, int]:
    text = f" {canon(text)} "
    out: dict[str, int] = defaultdict(int)
    for n in sizes:
        for i in range(len(text) - n + 1):
            out[text[i:i + n]] += 1
    return out


def split_hints(raw: str) -> list[str]:
    """Шаги в CSV разделены « | »; одиночный | внутри формулы (|z|) разделителем не считается."""
    return [s.strip() for s in re.split(r"\s\|\s", str(raw)) if s.strip()]


class Retriever:
    def __init__(self, rows: list[dict]):
        self.rows = [r for r in rows if r.get("ref_diagnosis") and r.get("ref_hints")]
        df: dict[str, int] = defaultdict(int)
        docs = []
        for row in self.rows:
            g = grams(row["task"])
            docs.append(g)
            for key in g:
                df[key] += 1
        n = max(len(docs), 1)
        self.idf = {k: math.log((1 + n) / (1 + v)) + 1.0 for k, v in df.items()}
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i, g in enumerate(docs):
            vec = {k: (1 + math.log(c)) * self.idf[k] for k, c in g.items()}
            length = math.sqrt(sum(w * w for w in vec.values())) or 1.0
            for k, w in vec.items():
                self.postings[k].append((i, w / length))
        # очень частые n-граммы почти не различают задачи, но стоят времени — отбрасываем
        cutoff = 0.5 * n
        self.postings = {k: v for k, v in self.postings.items() if len(v) <= cutoff}

    @classmethod
    def from_csv(cls, *paths: Path) -> "Retriever":
        rows: list[dict] = []
        for path in paths:
            if path and Path(path).exists():
                with Path(path).open(encoding="utf-8") as f:
                    rows.extend(csv.DictReader(f))
        return cls(rows)

    def __len__(self) -> int:
        return len(self.rows)

    def search(self, row: dict, k: int = 1, right: bool | None = None,
               exclude_id: str | None = None, exclude_topic: str | None = None
               ) -> list[tuple[dict, float]]:
        """k ближайших задач на том же языке (и с тем же статусом ответа, если задан right)."""
        g = grams(row["task"])
        vec = {key: (1 + math.log(c)) * self.idf[key] for key, c in g.items() if key in self.idf}
        length = math.sqrt(sum(w * w for w in vec.values())) or 1.0
        scores: dict[int, float] = defaultdict(float)
        for key, w in vec.items():
            for doc, dw in self.postings.get(key, ()):
                scores[doc] += w * dw
        lang, subject = row.get("language"), row.get("subject")
        out: list[tuple[dict, float]] = []
        seen_tasks = {canon(row["task"])} if exclude_id is not None else set()
        for doc, score in sorted(scores.items(), key=lambda kv: -kv[1]):
            cand = self.rows[doc]
            if cand.get("language") != lang:
                continue
            if exclude_id is not None and str(cand.get("id")) == str(exclude_id) \
                    and cand["task"] == row["task"]:
                continue
            if exclude_topic and cand.get("topic") == exclude_topic:
                continue
            if right is not None and (cand.get("is_correct", "false") == "true") != right:
                continue
            sim = score / length
            if subject and cand.get("subject") != subject:
                sim *= 0.8  # чужой предмет — пример менее полезен
            out.append((cand, sim))
            if len(out) >= k:
                break
        return out
