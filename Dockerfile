# Образ решения команды. Базовый образ организатора уже содержит llama.cpp (CPU),
# Python с зависимостями сервиса и базовую модель Qwen3.5-0.8B (/opt/models/base.gguf).
# Сборка базового образа — base/Dockerfile.
ARG BASE_IMAGE=ghcr.io/pavlentiyys/ai-hackathon-base:latest
FROM ${BASE_IMAGE}

WORKDIR /srv/tutor

# Зависимости сервиса совпадают с тем, что уже стоит в базовом образе (fastapi, uvicorn,
# pydantic, requests): pip только проверяет их, сеть при сборке не обязательна.
COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt \
    || echo "pip недоступен — используются пакеты базового образа"

COPY app/ app/
COPY prompts/ prompts/
# Открытые данные: индекс поиска похожих задач (RAG) и примеры для демо-страницы
COPY data/train.csv data/synthetic.csv data/extra.csv data/check.csv data/
COPY models/ models/
COPY docker/ docker/
RUN cp docker/entrypoint.sh /entrypoint.sh && chmod +x /entrypoint.sh \
    && python3 -c "import app.server" >/dev/null

# Корневая ФС при оценке доступна только для чтения: ничего не пишем на диск
ENV TUTOR_BACKEND=llamacpp \
    MODEL_PATH=/srv/tutor/models/model.gguf \
    LLAMA_URL=http://127.0.0.1:8081 \
    LLAMA_THREADS=4 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
