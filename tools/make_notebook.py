"""Собирает kaggle/train_tutor.ipynb из ячеек ниже (чтобы ноутбук было удобно править в git).

  python tools/make_notebook.py
"""

import json
from pathlib import Path

CELLS: list[tuple[str, str]] = []


def md(text: str) -> None:
    CELLS.append(("markdown", text.strip("\n")))


def code(text: str) -> None:
    CELLS.append(("code", text.strip("\n")))


md("""
# ИИ-репетитор на Qwen3.5-0.8B — дообучение и сборка `model.gguf`

Ноутбук воспроизводит модель из Docker-образа команды: **Run All** → в Output появляются
`model.gguf`, `runtime.env`, `BENCH_REPORT.md` и таблица замеров `selection.md`.

Настройки Kaggle: **Accelerator — GPU T4 x2, Internet — On**.

Что происходит:
1. клонируется репозиторий команды — весь код дообучения лежит в нём (`train/`);
2. собирается обучающая выборка: `data/train.csv` + синтетика по 32 новым темам (`train/synth.py`);
3. LoRA-дообучение Qwen3.5-0.8B (`train/finetune.py`);
4. адаптер вливается в веса (`train/merge_lora.py`), модель конвертируется в GGUF и квантуется
   той же версией llama.cpp, что в базовом образе организатора (`train/export_gguf.py`);
5. на CPU меряются варианты (режим промпта, спекулятивное декодирование, квантование) и
   выбирается лучший по качеству и скорости (`train/select_config.py`);
6. официальный бенч шаблона на всём `data/check.csv` → `BENCH_REPORT.md`.
""")

code("""
# ---- настройки ----
REPO_URL  = "https://github.com/danishberg/ai-tutor-qwen"   # <- репозиторий команды (форк шаблона)
BRANCH    = "main"
MODEL_ID  = "Qwen/Qwen3.5-0.8B"
LLAMA_TAG = "b13075"            # версия llama.cpp из базового образа организатора (base/Dockerfile)

EPOCHS, LR, RANK = 3, 2e-4, 32
TIME_BUDGET_MIN  = 45           # если обучение не укладывается, число шагов сократится само
QUANTS           = "Q4_K_M,Q5_K_M,Q8_0"
SELECT_ROWS      = 20           # записей check.csv на один замер варианта
SMOKE_TEST       = False        # True — быстрый прогон всего ноутбука на 30 шагах обучения

import os, sys
if SMOKE_TEST:
    SELECT_ROWS, QUANTS = 4, "Q4_K_M,Q8_0"
BENCH_LIMIT = "--limit 8" if SMOKE_TEST else ""
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.path.abspath("work_nb")
REPO = f"{WORK}/repo"
os.makedirs(WORK, exist_ok=True)
os.environ.update(LLAMA_TAG=LLAMA_TAG, TOKENIZERS_PARALLELISM="false", PYTHONUNBUFFERED="1")
print("рабочая папка:", WORK)
""")

code("""
!nvidia-smi -L || echo "GPU не найден: включите Accelerator = GPU T4 x2"
!pip install -q -U "transformers>=5" "peft>=0.17" accelerate safetensors sentencepiece protobuf huggingface_hub
# ускоренная реализация линейного внимания Qwen3.5; без неё всё работает, только медленнее
!pip install -q flash-linear-attention || echo "flash-linear-attention не установился — используется эталонная реализация"
# ядра Triton из flash-linear-attention могут не собраться на T4 (sm75): проверяем прямой и обратный
# проход на формах Qwen3.5 в отдельном процессе; если упало — удаляем пакет, transformers возьмёт эталонную реализацию
import subprocess
FLA_CHECK = '''
import torch
from fla.ops.gated_delta_rule import chunk_gated_delta_rule
d = dict(device="cuda", dtype=torch.float16)
q, k, v = (torch.randn(2, 300, 16, 128, **d, requires_grad=True) for _ in range(3))
g = -torch.rand(2, 300, 16, device="cuda", requires_grad=True)
beta = torch.rand(2, 300, 16, **d, requires_grad=True)
out, _ = chunk_gated_delta_rule(q, k, v, g=g, beta=beta, use_qk_l2norm_in_kernel=True)
out.float().sum().backward()
torch.cuda.synchronize()
assert torch.isfinite(out).all() and torch.isfinite(q.grad).all()
print("flash-linear-attention: ядра работают на этой GPU")
'''
if subprocess.run([sys.executable, "-c", FLA_CHECK]).returncode != 0:
    print("flash-linear-attention не работает на этой GPU — удаляю, обучение пойдёт на эталонной реализации")
    subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "flash-linear-attention", "fla-core"])
    # transformers ≥ 5 иначе сам скачает те же ядра fla с Hub (kernels-community/fla)
    os.environ["USE_HUB_KERNELS"] = "0"
import torch, transformers, peft
print("torch", torch.__version__, "| transformers", transformers.__version__, "| peft", peft.__version__,
      "| cuda:", torch.cuda.is_available())
""")

code("""
import shutil, subprocess
if os.path.isdir(REPO):
    shutil.rmtree(REPO)
subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", BRANCH, REPO_URL, REPO], check=True)
%cd $REPO
!git log -1 --oneline
""")

md("## 1. Данные\n\nСинтетика генерируется детерминированно (seed зафиксирован), промпты строятся тем же кодом, что в сервисе.")

code("""
!python -m train.synth
!python -m train.build_dataset --out $WORK/sft.jsonl --val-out $WORK/val.jsonl
""")

md("## 2. Базовая модель\n\nСкачиваем снимок модели целиком: веса понадобятся и для дообучения, и для слияния.")

code("""
from huggingface_hub import snapshot_download
BASE_DIR = snapshot_download(MODEL_ID, local_dir=f"{WORK}/base-hf")
!ls -la $BASE_DIR | head -30

# Проверка формата: наш ChatML-промпт должен совпасть с шаблоном чата модели (режим без размышлений).
from transformers import AutoTokenizer
sys.path.insert(0, REPO)
from app.prompt import build_messages, render
tok = AutoTokenizer.from_pretrained(BASE_DIR)
demo = {"language": "ru", "subject": "math", "task": "Найдите f′(0), если f(x) = (2x − 4)^4.",
        "correct_answer": "−512", "student_answer": "−256"}
ours = render(build_messages(demo))
try:
    theirs = tok.apply_chat_template(build_messages(demo), tokenize=False, add_generation_prompt=True,
                                     enable_thinking=False)
    print("формат промпта совпадает с шаблоном модели" if ours == theirs else
          "ВНИМАНИЕ: формат отличается от шаблона модели (дообучение идёт на нашем формате, это допустимо):\\n"
          + repr(theirs[-120:]) + "\\n" + repr(ours[-120:]))
except Exception as exc:
    print("шаблон чата проверить не удалось:", exc)
print("токенов в промпте:", len(tok(ours, add_special_tokens=False)["input_ids"]))
""")

md("## 3. Дообучение (LoRA)")

code("""
steps = "--max-steps 30" if SMOKE_TEST else ""
!python -m train.finetune --model $BASE_DIR --data $WORK/sft.jsonl --val $WORK/val.jsonl --out $WORK/lora \\
    --epochs $EPOCHS --lr $LR --rank $RANK --alpha {2 * RANK} --time-budget-min $TIME_BUDGET_MIN $steps
""")

md("## 4. Слияние весов и сборка GGUF\n\nАдаптер вливается прямо в исходные safetensors, поэтому конвертация идёт той же командой, какой организаторы собрали базовую модель.")

code("""
!python -m train.merge_lora --base $BASE_DIR --lora $WORK/lora --out $WORK/merged
import gc, torch
gc.collect(); torch.cuda.empty_cache()
!python -m train.export_gguf --merged $WORK/merged --work $WORK/gguf --calib $WORK/sft.jsonl --quants $QUANTS
!ls -la $WORK/gguf/*.gguf
""")

md("## 5. Выбор конфигурации по замерам на CPU\n\nСкорость считается как у жюри: токены JSON-ответа / время ответа, медиана. Замеры идут на 4 потоках — как в контейнере оценки.")

code("""
!python -m train.select_config --work $WORK/gguf --limit $SELECT_ROWS --threads 4 \\
    --out $REPO/models/model.gguf --runtime-out $REPO/docker/runtime.env
from IPython.display import Markdown, display
display(Markdown(open(f"{WORK}/gguf/selection.md", encoding="utf-8").read()))
""")

md("## 6. Официальный бенч на всём `check.csv` → `BENCH_REPORT.md`\n\nЗапускается выбранная модель с выбранными настройками — так же, как в Docker-образе.")

code("""
import json, time, subprocess, requests
export = json.load(open(f"{WORK}/gguf/export.json"))
runtime = dict(line.strip().split("=", 1) for line in open(f"{REPO}/docker/runtime.env", encoding="utf-8")
               if "=" in line and not line.startswith("#"))
extra = runtime.get("LLAMA_EXTRA_ARGS", "").strip('"').split()
env = dict(os.environ, LD_LIBRARY_PATH=export["bin_dir"])
server = subprocess.Popen([f"{export['bin_dir']}/llama-server", "-m", f"{REPO}/models/model.gguf", "--host", "127.0.0.1",
                           "--port", "8081", "-t", "4", "-tb", "4", "-c", "2048", "-np", "1", "--no-webui",
                           "--cache-ram", "0", "--log-disable", *extra], env=env)
for _ in range(120):
    try:
        if requests.get("http://127.0.0.1:8081/health", timeout=2).status_code == 200:
            break
    except Exception:
        pass
    time.sleep(1)
else:
    server.terminate()
    raise RuntimeError("llama-server не поднялся за 120 с: отчёт по запасным разборам был бы обманом")
os.environ.update(TUTOR_BACKEND="llamacpp", LLAMA_URL="http://127.0.0.1:8081",
                  FEWSHOT_K=runtime.get("FEWSHOT_K", "auto"), MAX_NEW_TOKENS=runtime.get("MAX_NEW_TOKENS", "320"))
try:
    !python -m bench.run_bench --csv data/check.csv --examples 4 $BENCH_LIMIT
    !python -m bench.local_eval --csv data/check.csv --out $WORK/local_eval.json $BENCH_LIMIT
finally:
    server.terminate()
""")

md("## 7. Итог\n\nВ Output: `model.gguf` (в релиз репозитория), `runtime.env` (закоммитить как `docker/runtime.env`), `BENCH_REPORT.md` (закоммитить и приложить к форме).")

code("""
import hashlib
for name, src in [("model.gguf", f"{REPO}/models/model.gguf"), ("runtime.env", f"{REPO}/docker/runtime.env"),
                  ("BENCH_REPORT.md", f"{REPO}/BENCH_REPORT.md"), ("selection.md", f"{WORK}/gguf/selection.md"),
                  ("train_log.json", f"{WORK}/lora/train_log.json")]:
    if os.path.exists(src):
        shutil.copy2(src, f"{WORK}/{name}")
h = hashlib.sha256()
with open(f"{WORK}/model.gguf", "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
print(f"model.gguf: {os.path.getsize(f'{WORK}/model.gguf') / 2**20:.0f} МБ, SHA-256 {h.hexdigest()}")
print(open(f"{WORK}/runtime.env", encoding="utf-8").read())

# освобождаем место в Output: промежуточные файлы не нужны
for junk in ("base-hf", "merged", "gguf/model-f16.gguf", "gguf/llama-src"):
    path = f"{WORK}/{junk}"
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        os.remove(path)
%cd $WORK
!ls -la $WORK
""")


def main() -> None:
    cells = []
    for kind, text in CELLS:
        cell = {"cell_type": kind, "metadata": {}, "source": text.splitlines(keepends=True)}
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
        cells.append(cell)
    nb = {"cells": cells, "nbformat": 4, "nbformat_minor": 5, "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True}}}
    out = Path(__file__).resolve().parent.parent / "kaggle" / "train_tutor.ipynb"
    out.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out, len(cells), "ячеек")


if __name__ == "__main__":
    main()
