"""ИИ-репетитор: поиск похожей задачи → промпт → модель → страж → JSON-ответ.

Бэкенды (переменная окружения TUTOR_BACKEND):
  llamacpp — llama-server с GGUF-моделью (так работает Docker-образ);
  hf       — transformers, для отладки и оценки на GPU в Kaggle;
  rule     — без модели: разбор из ближайшей задачи и шаблонов (проверка каркаса, страховка).

Главные настройки (переменные окружения):
  FEWSHOT_K        auto | 0 | 1 | 2 — сколько найденных примеров класть в промпт.
                   auto: 0 для дообученной модели, 1 для базовой (TUTOR_FINETUNED=0).
  RAG_MIN_SIM      порог близости, ниже которого найденная задача считается чужой темой (0.7).
  MAX_NEW_TOKENS   лимит длины ответа модели (320; казахские разборы длиннее русских).
  USE_GRAMMAR      1 — ограничивать вывод грамматикой GBNF (4–6 строк).
  MAX_RETRIES      сколько раз перегенерировать забракованный ответ (1).
  RETRY_BUDGET_S   перегенерация только если первая попытка уложилась в это время (5).
  HARD_DEADLINE_S  общий предел времени на запись; дальше — запасной разбор (22).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from app import guard
from app.answers import is_right
from app.fallback import Fallback
from app.prompt import GRAMMAR, IM_END, build_messages, render, system_prefix
from app.retriever import Retriever

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_ID = "Qwen/Qwen3.5-0.8B"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class TutorAnswer:
    diagnosis: str
    hint_steps: list[str] = field(default_factory=list)
    check_question: str = ""

    def to_dict(self) -> dict:
        return {"diagnosis": self.diagnosis, "hint_steps": self.hint_steps,
                "check_question": self.check_question}

    def text(self) -> str:
        return " ".join([self.diagnosis, *self.hint_steps, self.check_question])


# ---------------------------------------------------------------- разбор ответа

def parse_answer(raw: str) -> TutorAnswer | None:
    """JSON {diagnosis, hint_steps, check_question} → TutorAnswer (ответ сервиса, бенч)."""
    match = re.search(r"\{.*\}", raw or "", flags=re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    hints = data.get("hint_steps", [])
    if isinstance(hints, str):
        hints = [h for h in re.split(r"\s\|\s|\n", hints) if h.strip()]
    if not isinstance(data.get("diagnosis"), str) or not isinstance(hints, list):
        return None
    return TutorAnswer(data["diagnosis"].strip(), [str(h).strip() for h in hints if str(h).strip()],
                       str(data.get("check_question", "") or "").strip())


_JSON_STR = r'"((?:[^"\\]|\\.)*)"'


def salvage_json(raw: str) -> TutorAnswer | None:
    """Достаёт поля из оборванного JSON (модель упёрлась в лимит длины)."""
    def unescape(s: str) -> str:
        try:
            return json.loads(f'"{s}"')
        except json.JSONDecodeError:
            return s
    diag = re.search(r'"diagnosis"\s*:\s*' + _JSON_STR, raw)
    if not diag:
        return None
    steps_block = re.search(r'"hint_steps"\s*:\s*\[(.*?)(?:\]|$)', raw, flags=re.S)
    steps = [unescape(s) for s in re.findall(_JSON_STR + r'\s*(?:,|\])', steps_block.group(1) + "]")] \
        if steps_block else []
    check = re.search(r'"check_question"\s*:\s*' + _JSON_STR + r'\s*\}', raw)
    return TutorAnswer(unescape(diag.group(1)).strip(), [s.strip() for s in steps if s.strip()],
                       unescape(check.group(1)).strip() if check else "")


def parse_lines(raw: str, truncated: bool = False) -> TutorAnswer | None:
    """Строчный формат модели: диагноз, 2–4 шага, вопрос. Понимает и JSON, если модель выдала его.

    truncated=True — генерация оборвана лимитом длины: последняя строка недописана, её
    отбрасываем, а вопрос берём запасной.
    """
    raw = (raw or "").split(IM_END)[0]
    raw = re.sub(r"<think>.*?</think>", " ", raw, flags=re.S)
    raw = raw.split("<think>")[0].strip()          # незакрытый блок размышлений — не ответ
    if raw.startswith("{") or raw.startswith("```"):
        parsed = parse_answer(raw)
        return parsed if parsed is not None else salvage_json(raw)
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("```")]
    if truncated and lines:
        lines = lines[:-1]
        if not lines:
            return None
        return TutorAnswer(lines[0], lines[1:], "")
    if not lines:
        return None
    if len(lines) == 1:
        return TutorAnswer(lines[0])
    if len(lines) == 2:
        return TutorAnswer(lines[0], [lines[1]])
    return TutorAnswer(lines[0], lines[1:-1], lines[-1])


# ---------------------------------------------------------------- починка ответа

_RIGHT_RE = re.compile(r"\b(верн|правильн|молодец|дұрыс)", re.I)
_WRONG_RE = re.compile(r"(неверн|неправильн|ошиб|ошибк|перепутал|забыл|дұрыс емес|қате|шатастырд|ұмытт)", re.I)
# подтверждение — слово «верно» и сразу знак препинания; «Верно выбрано правило, но…» сюда не попадает
_CONFIRM_START_RE = re.compile(r"^\s*(верно|правильно|всё верно|дұрыс|иә,? дұрыс|молодец)\s*(?:[:.!,—–-]|$)", re.I)


def repair(parsed: TutorAnswer | None, row: dict, right: bool, fb: Fallback
           ) -> tuple[TutorAnswer, int]:
    """Проверяет каждое поле и заменяет негодные. Возвращает (ответ, ущерб 0…).

    Ущерб — сколько содержимого модели пришлось выбросить: 0 — ответ модели цел,
    3 и больше — потерян диагноз или почти всё; по нему решается, перегенерировать ли.
    """
    lang, correct, task = row["language"], row["correct_answer"], row["task"]

    def tidy(text: str, limit: int) -> str:
        text = guard.clean(text, limit)
        return text if right else guard.strip_leak(text, correct, task)

    def ok(text: str, sentence: bool = False) -> bool:
        return guard.field_ok(text, lang, correct, task, right, sentence)

    damage = 0
    diagnosis = tidy(parsed.diagnosis, 420) if parsed else ""
    if ok(diagnosis, True):
        if right and not _CONFIRM_START_RE.search(diagnosis) and \
                (not _RIGHT_RE.search(diagnosis) or _WRONG_RE.search(diagnosis)):
            diagnosis = ""  # ответ верный, а модель ищет ошибку
        elif not right and _CONFIRM_START_RE.search(diagnosis):
            diagnosis = ""  # ответ неверный, а модель его подтверждает
    if not ok(diagnosis, True):
        diagnosis, damage = fb.diagnosis(), damage + 3

    steps: list[str] = []
    for raw_step in (parsed.hint_steps if parsed else []):
        step = tidy(raw_step, 300)
        if ok(step) and not guard.similar(step, diagnosis) \
                and not any(guard.similar(step, s) for s in steps):
            steps.append(step)
    steps = steps[:4]
    if len(steps) < 2:
        spare = fb.steps()
        want = 2 if steps else min(max(len(spare), 2), 3)
        for extra in spare:
            if len(steps) >= want:
                break
            if not any(guard.similar(extra, s) for s in steps):
                steps.append(extra)
                damage += 1

    check = tidy(parsed.check_question, 300) if parsed else ""
    if not ok(check, True) or guard.similar(check, diagnosis):
        check, damage = fb.check_question(), damage + 1

    if len(steps) < 2:                             # последний рубеж: формат требует 2–4 шага
        steps = (steps + [s for s in fb.steps() if s not in steps])[:max(2, len(steps))]
    answer = TutorAnswer(diagnosis, steps, check)

    # проверки по ответу целиком: язык записи и утечка, собранная из разных полей
    if lang == "kk" and (not guard.language_ok(answer.text(), "kk", strict=False)
                         or guard.kazakh_share(answer.text()) < 0.1):
        answer = TutorAnswer(fb.diagnosis(), fb.steps()[:3], fb.check_question())
        damage += 6
    if not right and guard.leaks(answer.text(), correct, task):
        kept = [s for s in answer.hint_steps
                if not guard.leaks(f"{answer.diagnosis} {s}", correct, task)]
        answer = TutorAnswer(answer.diagnosis, kept, answer.check_question)
        damage += 1
        if len(kept) < 2 or guard.leaks(answer.text(), correct, task):
            answer = TutorAnswer(fb.diagnosis(), fb.steps()[:3], fb.check_question())
            damage += 6
    return answer, damage


# ---------------------------------------------------------------- бэкенды

class RuleBackend:
    """Без модели: пустой вывод, весь ответ собирается из ближайшей задачи и шаблонов."""

    name = "rule"

    def ready(self) -> bool:
        return True

    def warmup(self) -> None:
        return None

    def generate(self, prompt: str, temperature: float = 0.0, seed: int = 0,
                 timeout: float = 20.0) -> tuple[str, dict]:
        return "", {}


class HFBackend:
    """transformers. Для отладки и оценки на GPU; итоговые метрики считайте через llamacpp."""

    name = "hf"

    def __init__(self):
        import torch
        from transformers import AutoTokenizer

        model_id = os.getenv("MODEL_ID", DEFAULT_MODEL_ID)
        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        from transformers import AutoModelForCausalLM, AutoModelForImageTextToText
        model = None
        # Qwen3.5 опубликована как image-text-to-text: сначала текстовый класс, затем мультимодальный
        for cls in (AutoModelForCausalLM, AutoModelForImageTextToText):
            try:
                model = cls.from_pretrained(model_id, dtype=dtype)
                break
            except (ValueError, KeyError):
                continue
        if model is None:
            raise RuntimeError(f"не удалось загрузить {model_id}")
        adapter = os.getenv("LORA_PATH")
        if adapter:
            from peft import PeftModel
            model = PeftModel.from_pretrained(model, adapter)
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = model.to(self.device).eval()
        self.max_new_tokens = _env_int("MAX_NEW_TOKENS", 320)
        self.eos = self.tokenizer.convert_tokens_to_ids(IM_END)

    def ready(self) -> bool:
        return True

    def warmup(self) -> None:
        return None

    def generate(self, prompt: str, temperature: float = 0.0, seed: int = 0,
                 timeout: float = 20.0) -> tuple[str, dict]:
        import torch

        inputs = self.tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to(self.device)
        kwargs = {"do_sample": False}
        if temperature > 0:
            torch.manual_seed(seed)
            kwargs = {"do_sample": True, "temperature": temperature, "top_p": 0.9}
        start = time.perf_counter()
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens,
                                      eos_token_id=self.eos, pad_token_id=self.eos, **kwargs)
        new = out[0][inputs["input_ids"].shape[1]:]
        took = time.perf_counter() - start
        limit = int(new.shape[0]) >= self.max_new_tokens and int(new[-1]) != self.eos
        return self.tokenizer.decode(new, skip_special_tokens=True), {
            "predicted_n": int(new.shape[0]), "predicted_per_second": new.shape[0] / max(took, 1e-6),
            "limit": limit}


class LlamaCppBackend:
    """llama-server внутри образа. Эндпоинт /completion: свой ChatML-промпт, грамматика, KV-кэш."""

    name = "llamacpp"

    def __init__(self):
        import requests

        self.session = requests.Session()
        self.base = os.getenv("LLAMA_URL", "http://127.0.0.1:8081").rstrip("/")
        self.max_tokens = _env_int("MAX_NEW_TOKENS", 320)
        self.use_grammar = os.getenv("USE_GRAMMAR", "1") != "0"

    def ready(self) -> bool:
        try:
            return self.session.get(self.base + "/health", timeout=2).status_code == 200
        except Exception:  # noqa: BLE001 — сервер ещё не поднялся
            return False

    def warmup(self) -> None:
        """Прогрев: веса попадают в память, общий префикс промпта — в кэш llama-server.

        У Qwen3.5 часть слоёв рекуррентная: откатить их состояние назад нельзя, поэтому
        llama-server переиспользует начало промпта только от сохранённой контрольной точки.
        Прогревочный запрос — это в точности общий префикс всех промптов (системный промпт
        и начало сообщения ученика): точка создаётся на нём, и системный промпт (~190 токенов)
        больше не пересчитывается. Без этого прогрева кэш не срабатывает ни разу.
        """
        try:
            self.session.post(self.base + "/completion", timeout=60, json={
                "prompt": system_prefix() + "Язык:", "n_predict": 1, "temperature": 0,
                "cache_prompt": True})
        except Exception:  # noqa: BLE001
            pass

    def generate(self, prompt: str, temperature: float = 0.0, seed: int = 0,
                 timeout: float = 20.0) -> tuple[str, dict]:
        payload = {
            "prompt": prompt,
            "n_predict": self.max_tokens,
            "temperature": temperature,
            "seed": seed,
            "cache_prompt": True,            # системный префикс не пересчитывается
            "stop": [IM_END, "<|endoftext|>", "<|im_start|>"],
            "t_max_predict_ms": int(max(timeout - 1.5, 1.0) * 1000),
            "repeat_penalty": 1.0,
        }
        if temperature > 0:
            payload.update({"top_p": 0.9, "top_k": 40})
        if self.use_grammar:
            payload["grammar"] = GRAMMAR
        resp = self.session.post(self.base + "/completion", json=payload, timeout=(3, timeout))
        resp.raise_for_status()
        data = resp.json()
        meta = dict(data.get("timings", {}) or {})
        meta["limit"] = data.get("stop_type") == "limit" or bool(data.get("truncated"))
        return data.get("content", ""), meta


BACKENDS = {"rule": RuleBackend, "hf": HFBackend, "llamacpp": LlamaCppBackend}


# ---------------------------------------------------------------- репетитор

def normalize_row(row: dict) -> dict:
    """Приводит запись к строкам и нормальным кодам языка и предмета."""
    out = {k: ("" if v is None else str(v)).strip() for k, v in row.items()}
    for key in ("task", "correct_answer", "student_answer", "subject", "language"):
        out.setdefault(key, "")
    lang = out["language"].lower()
    if lang.startswith(("kk", "kz", "kaz", "қаз", "каз")):
        lang = "kk"
    elif lang.startswith(("ru", "рус", "орыс")):
        lang = "ru"
    else:
        lang = "kk" if any(ch in guard.KAZAKH_LETTERS for ch in out["task"].lower()) else "ru"
    out["language"] = lang
    subject = out["subject"].lower()
    aliases = {"mathematics": "math", "математика": "math", "физика": "physics",
               "химия": "chemistry", "информатика": "informatics", "cs": "informatics",
               "computer science": "informatics"}
    out["subject"] = aliases.get(subject, subject)
    return out


class Tutor:
    def __init__(self, backend: str | None = None, fewshot_k: int | None = None):
        name = backend or os.getenv("TUTOR_BACKEND", "rule")
        self.backend = BACKENDS[name]()
        if fewshot_k is None:
            raw = os.getenv("FEWSHOT_K", "auto").strip().lower()
            if raw == "auto":
                fewshot_k = 0 if os.getenv("TUTOR_FINETUNED", "1") == "1" else 1
            else:
                fewshot_k = int(raw)
        self.fewshot_k = max(0, min(int(fewshot_k), 3))
        self.min_sim = _env_float("RAG_MIN_SIM", 0.7)
        self.max_retries = _env_int("MAX_RETRIES", 1)
        self.retry_budget = _env_float("RETRY_BUDGET_S", 5.0)
        self.deadline = _env_float("HARD_DEADLINE_S", 22.0)
        self.ready_wait = _env_float("READY_WAIT_S", 5.0)   # сколько ждать модель, если она не готова
        files = os.getenv("RAG_FILES", "data/train.csv,data/synthetic.csv").split(",")
        self.retriever = Retriever.from_csv(*[ROOT / f.strip() for f in files if f.strip()])
        self._lock = threading.Lock()
        self._ready = False
        self.history: deque[dict] = deque(maxlen=500)

    # --- готовность
    def ready(self) -> bool:
        if not self._ready and self.backend.ready():
            self.backend.warmup()
            self._ready = True
        return self._ready

    def _rewarm(self) -> None:
        with self._lock:
            self.backend.warmup()

    def wait_ready(self, timeout: float = 20.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.ready():
                return True
            time.sleep(0.25)
        return self.ready()

    # --- основной путь
    def explain(self, row: dict) -> tuple[TutorAnswer, str, dict]:
        """Полный разбор записи: (ответ, сырой текст модели, служебные сведения)."""
        start = time.perf_counter()
        row = normalize_row(row)
        right = is_right(row["student_answer"], row["correct_answer"])
        found = self.retriever.search(row, k=max(self.fewshot_k, 1), right=right) \
            if len(self.retriever) else []
        known = [(r, s) for r, s in found if s >= self.min_sim]
        shots = [r for r, _ in known[: self.fewshot_k]]
        fb = Fallback(row, right, known[0][0] if known else None)
        prompt = render(build_messages(row, list(reversed(shots))))

        best: tuple[TutorAnswer, int] | None = None
        raw_best, timings, attempts, error = "", {}, 0, ""
        with self._lock:
            for attempt in range(1 + self.max_retries):
                elapsed = time.perf_counter() - start
                if attempt and elapsed > self.retry_budget:
                    break
                attempts += 1
                raw, meta = "", {}
                if elapsed > self.deadline - 4:
                    error = "queue timeout"        # долго ждали очереди: отвечаем запасным разбором
                elif self.wait_ready(timeout=self.ready_wait):
                    try:
                        raw, meta = self.backend.generate(
                            prompt, temperature=0.0 if attempt == 0 else 0.6, seed=attempt,
                            timeout=max(self.deadline - (time.perf_counter() - start), 2.0))
                    except Exception as exc:  # noqa: BLE001 — модель недоступна: запасной разбор
                        error = f"{type(exc).__name__}: {exc}"
                else:
                    error = "model not ready"
                answer, damage = repair(parse_lines(raw, bool(meta.get("limit"))), row, right, fb)
                if best is None or damage < best[1]:
                    best, raw_best, timings = (answer, damage), raw, meta or timings
                if damage < 3 or self.backend.name == "rule":
                    break
        answer, damage = best
        if self.backend.name == "llamacpp" and timings and timings.get("cache_n", 1) == 0:
            # кэш префикса потерян (например, llama-server перезапускался) — восстановим в фоне
            threading.Thread(target=self._rewarm, daemon=True).start()
        info = {
            "latency_s": time.perf_counter() - start,
            "damage": damage,
            "attempts": attempts,
            "source": "model" if damage == 0 else ("model+repair" if damage < 3 and raw_best else "fallback"),
            "similarity": round(found[0][1], 3) if found else 0.0,
            "shots": len(shots),
            "gen_tokens": timings.get("predicted_n", 0),
            "gen_tps": timings.get("predicted_per_second", 0.0),
            "prompt_tokens": timings.get("prompt_n", 0),
            "cached_tokens": timings.get("cache_n", 0),
            "error": error,
        }
        self.history.append(info)
        return answer, raw_best, info

    def answer(self, row: dict) -> tuple[TutorAnswer | None, str]:
        """Интерфейс шаблона (его ждёт bench/run_bench.py): (ответ, сырой текст модели)."""
        answer, raw, _ = self.explain(row)
        return answer, raw

    def stats(self) -> dict:
        items = list(self.history)
        if not items:
            return {"requests": 0}
        lat = sorted(i["latency_s"] for i in items)
        tps = sorted(i["gen_tps"] for i in items if i["gen_tps"])
        return {
            "requests": len(items),
            "latency_avg_s": round(sum(lat) / len(lat), 3),
            "latency_p95_s": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 3),
            "gen_tps_median": round(tps[len(tps) // 2], 1) if tps else 0.0,
            "sources": {s: sum(1 for i in items if i["source"] == s)
                        for s in ("model", "model+repair", "fallback")},
            "backend": self.backend.name,
            "fewshot_k": self.fewshot_k,
        }
