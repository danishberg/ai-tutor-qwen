IMAGE ?= ai-tutor:dev
PY ?= python3

.PHONY: install bench serve docker-build docker-run docker-bench check test eval synth dataset notebook

install:            ## зависимости сервиса
	$(PY) -m pip install -r requirements.txt

bench:              ## метрики и отчёт BENCH_REPORT.md на data/check.csv (бэкенд из TUTOR_BACKEND, по умолчанию rule)
	$(PY) -m bench.run_bench --csv data/check.csv --examples 3

serve:              ## сервис локально на :8000 (демо-страница — http://localhost:8000/)
	$(PY) -m uvicorn app.server:app --host 0.0.0.0 --port 8000

docker-build:       ## собрать образ решения (нужен models/model.gguf)
	docker build -t $(IMAGE) .

docker-run:         ## запустить образ в лимитах ТЗ: 8 ГБ RAM, 4 CPU, без сети, корень только для чтения
	docker run --rm -p 8000:8000 --cpuset-cpus=0-3 --cpus=4 --memory=8g --memory-swap=8g \
		--read-only --tmpfs /tmp:size=512m $(IMAGE)

docker-bench:       ## прогнать бенч против запущенного образа
	$(PY) -m bench.run_bench --url http://localhost:8000 --csv data/check.csv

check:              ## быстрая проверка, что всё на месте
	$(PY) -m bench.run_bench --limit 5 --examples 1

test:               ## модульные тесты: страж утечек, язык, починка ответа, HTTP-контракт
	$(PY) -m pytest -q tests

eval:               ## расширенная оценка: скорость по методике жюри, близость к эталонам
	$(PY) -m bench.local_eval --csv data/check.csv

synth:              ## пересоздать синтетические данные data/synthetic.csv
	$(PY) -m train.synth

dataset:            ## собрать обучающую выборку sft.jsonl / val.jsonl
	$(PY) -m train.build_dataset

notebook:           ## пересобрать kaggle/train_tutor.ipynb из tools/make_notebook.py
	$(PY) tools/make_notebook.py
