#!/usr/bin/env bash
# Запускает llama-server с моделью и HTTP-сервис репетитора на порту 8000.
#
# Порт 8000 открывается сразу; GET /health отвечает 200, когда модель загружена и прогрета.
# llama-server работает под присмотром: если процесс упал, он перезапускается, а сервис
# на это время отвечает запасными разборами (валидный JSON на языке записи).
set -uo pipefail

cd /srv/tutor
[ -f docker/runtime.env ] && set -a && . docker/runtime.env && set +a

export TUTOR_FINETUNED=1
if [ ! -f "${MODEL_PATH}" ]; then
  if [ -n "${BASE_MODEL_PATH:-}" ] && [ -f "${BASE_MODEL_PATH}" ]; then
    echo "Нет ${MODEL_PATH} — запускаю базовую модель без дообучения (${BASE_MODEL_PATH})" >&2
    MODEL_PATH="${BASE_MODEL_PATH}"
    export TUTOR_FINETUNED=0
  else
    echo "Нет модели ${MODEL_PATH}: положите GGUF-файл в models/model.gguf (см. README)" >&2
    exit 1
  fi
fi

LLAMA_BIN="${LLAMA_BIN:-/app/llama-server}"
command -v "${LLAMA_BIN}" >/dev/null 2>&1 || LLAMA_BIN="$(command -v llama-server)"
THREADS="${LLAMA_THREADS:-4}"
PORT="${LLAMA_PORT:-8081}"

# -np 1: один слот, весь KV-кэш и все ядра — одному запросу; -c 2048 хватает с запасом
# (промпт до ~750 токенов + ответ до 320); --cache-ram 0: без лишнего кэша в ОЗУ.
BASE_ARGS=(-m "${MODEL_PATH}" --host 127.0.0.1 --port "${PORT}" -t "${THREADS}" -tb "${THREADS}"
           -c 2048 -np 1 --no-webui --cache-ram 0 --log-disable)

healthy() { curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; }

start_llama() {  # $1 — дополнительные аргументы строкой
  # shellcheck disable=SC2086
  "${LLAMA_BIN}" "${BASE_ARGS[@]}" $1 &
  LLAMA_PID=$!
}

wait_llama() {   # ждёт готовности до $1 секунд; 1, если процесс умер или не успел
  for _ in $(seq 1 "$(( $1 * 4 ))"); do
    healthy && return 0
    kill -0 "${LLAMA_PID}" 2>/dev/null || return 1
    sleep 0.25
  done
  return 1
}

supervise() {
  local extra="${LLAMA_EXTRA_ARGS:-}"
  start_llama "${extra}"
  if [ -n "${extra}" ] && ! wait_llama 25; then
    echo "llama-server не стартовал с аргументами «${extra}» — запускаю без них" >&2
    kill "${LLAMA_PID}" 2>/dev/null; wait "${LLAMA_PID}" 2>/dev/null
    extra=""
    start_llama ""
  fi
  while true; do
    wait "${LLAMA_PID}" 2>/dev/null
    echo "llama-server остановился — перезапуск" >&2
    sleep 1
    start_llama "${extra}"
  done
}

supervise &

exec python3 -m uvicorn app.server:app --host 0.0.0.0 --port 8000 --log-level warning
