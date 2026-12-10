"""HTTP-сервис репетитора.

  POST /tutor   — запись CSV → {diagnosis, hint_steps, check_question}
  GET  /health  — 200, когда модель загружена и прогрета; до этого 503
  GET  /stats   — скорость и источники ответов за последние запросы
  GET  /        — демо-страница (живое демо для питча)

Запуск: uvicorn app.server:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import csv
import json
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from typing import Any

from app.fallback import Fallback
from app.leak import is_same_answer, leaks_answer
from app.tutor import ROOT, Tutor, normalize_row

app = FastAPI(title="AI Tutor", docs_url=None, redoc_url=None)
tutor = Tutor()
STATIC = Path(__file__).resolve().parent / "static"

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Private-Network": "true",
    "Access-Control-Expose-Headers": "X-Tutor-Source, X-Tutor-Latency, X-Tutor-Gen-Tokens, "
                                     "X-Tutor-Gen-Tps, X-Tutor-Similarity",
    "Access-Control-Max-Age": "86400",
}


@app.middleware("http")
async def cors(request: Request, call_next):
    """Разрешает странице проекта (docs/index.html, GitHub Pages) обращаться к локальному сервису."""
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=CORS)
    response = await call_next(request)
    response.headers.update(CORS)
    return response


# прогрев в фоне: порт открыт сразу, /health отвечает 200 после загрузки модели
threading.Thread(target=lambda: tutor.wait_ready(timeout=120), daemon=True).start()


FIELDS = ("id", "subject", "language", "task", "correct_answer", "student_answer")


def parse_body(raw: bytes) -> dict:
    """Тело запроса — JSON-объект с полями строки CSV, при любом Content-Type (или без него).

    Числа вместо строк и лишние поля допустимы; не-JSON и не-объект дают пустую запись,
    которая всё равно получает валидный ответ из трёх полей (а не 422).
    """
    try:
        data = json.loads(raw.decode("utf-8-sig")) if raw else {}
    except (UnicodeDecodeError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    for key in FIELDS:
        data.setdefault(key, "")
    return data


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "; ".join(as_text(v) for v in value)
    return str(value)[:4000]


LAST_RESORT = {
    "ru": {"diagnosis": "Пока неверно: давай найдём, в каком месте решение пошло не так.",
           "hint_steps": ["Запиши, что дано и что требуется найти",
                          "Вспомни правило или формулу для этого типа задач",
                          "Выполни вычисления по шагам и проверь каждый из них"],
           "check_question": "На каком шаге твоё решение расходится с правилом, которое здесь нужно применить?"},
    "kk": {"diagnosis": "Әзірге дұрыс емес: шешудің қай жерінде қате кеткенін бірге табайық.",
           "hint_steps": ["Не берілгенін және нені табу керегін жазып ал",
                          "Осы типтегі есептің ережесін немесе формуласын есіңе түсір",
                          "Есептеулерді қадамдап орындап, әрқайсысын тексер"],
           "check_question": "Шешуіңнің қай қадамы осы жерде қолданылатын ережеге сәйкес келмейді?"},
}


@app.get("/health")
def health():
    if tutor.ready():
        return {"status": "ok"}
    return JSONResponse({"status": "loading"}, status_code=503)


def last_resort(row: dict) -> dict:
    """Ответ на случай исключения; тоже не выдаёт словесный верный ответ («дұрыс емес»)."""
    lang = "kk" if row.get("language", "").lower().startswith(("kk", "kz", "каз", "қаз")) else "ru"
    reply = LAST_RESORT[lang]
    try:
        correct, task = row.get("correct_answer", ""), row.get("task", "")
        text = " ".join([reply["diagnosis"], *reply["hint_steps"], reply["check_question"]])
        if not is_same_answer(row.get("student_answer", ""), correct) and leaks_answer(text, correct, task):
            diag, steps, check = Fallback(dict(normalize_row(row), language=lang), False, same=False).full()
            reply = {"diagnosis": diag, "hint_steps": steps, "check_question": check}
    except Exception:  # noqa: BLE001
        pass
    return reply


@app.post("/tutor")
async def answer(request: Request):
    row = {key: as_text(value) for key, value in parse_body(await request.body()).items()}
    try:
        result, _, info = await run_in_threadpool(tutor.explain, row)
    except Exception:  # noqa: BLE001 — что бы ни случилось, запись получает валидный ответ
        return JSONResponse(last_resort(row), headers={"X-Tutor-Source": "last-resort"})
    headers = {
        "X-Tutor-Source": info["source"],
        "X-Tutor-Latency": f"{info['latency_s']:.3f}",
        "X-Tutor-Gen-Tokens": str(info["gen_tokens"]),
        "X-Tutor-Gen-Tps": f"{info['gen_tps']:.1f}",
        "X-Tutor-Similarity": str(info["similarity"]),
    }
    return JSONResponse(result.to_dict(), headers=headers)


@app.get("/stats")
def stats():
    return tutor.stats()


@app.get("/samples")
def samples(limit: int = 24):
    """Примеры задач для демо-страницы (из открытого check.csv, если он есть в образе)."""
    path = ROOT / "data" / "check.csv"
    if not path.exists():
        return []
    keys = ("subject", "language", "task", "correct_answer", "student_answer")
    with path.open(encoding="utf-8") as f:
        rows = [{k: r[k] for k in keys} for r in csv.DictReader(f)]
    step = max(len(rows) // max(limit, 1), 1)
    return rows[::step][:limit]


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
