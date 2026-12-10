"""HTTP-сервис репетитора.

  POST /tutor   — запись CSV → {diagnosis, hint_steps, check_question}
  GET  /health  — 200, когда модель загружена и прогрета; до этого 503
  GET  /stats   — скорость и источники ответов за последние запросы
  GET  /        — демо-страница (живое демо для питча)

Запуск: uvicorn app.server:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import csv
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.tutor import ROOT, Tutor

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


class TutorRequest(BaseModel):
    """Поля строки CSV. Числа вместо строк и лишние поля допустимы."""

    model_config = ConfigDict(extra="allow")

    # Any: null, число или список в поле не должны давать 422 — запись всё равно получит ответ
    id: Any = None
    subject: Any = ""
    language: Any = ""
    task: Any = ""
    correct_answer: Any = ""
    student_answer: Any = ""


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


@app.post("/tutor")
def answer(req: TutorRequest):
    row = {key: as_text(value) for key, value in req.model_dump().items()}
    try:
        result, _, info = tutor.explain(row)
    except Exception:  # noqa: BLE001 — что бы ни случилось, запись получает валидный ответ
        lang = "kk" if row.get("language", "").lower().startswith(("kk", "kz", "каз", "қаз")) else "ru"
        return JSONResponse(LAST_RESORT[lang], headers={"X-Tutor-Source": "last-resort"})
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
