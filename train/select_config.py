"""Выбор конфигурации для образа по замерам на CPU: режим промпта, параметры llama-server, квантование.

Итоговый балл складывается из качества (35) и скорости (15), и одно влияет на другое,
поэтому варианты не угадываются, а меряются на записях check.csv тем же кодом, что работает
в образе (app/tutor.py + llama-server той же версии и с теми же аргументами).

Этап A — режим работы на одном квантовании:
    FEWSHOT_K = 0 / 1  ×  спекулятивное декодирование: нет / ngram-mod / draft-mtp
Этап B — квантование (Q4_K_M … Q8_0) в лучшем режиме.

Оценка варианта = 0,35 · близость к эталонам (chrF с весами рубрики судьи, 0–100)
                + 15 · (скорость варианта / лучшая скорость среди вариантов)
                − штраф за ответы не от модели (запасные разборы), утечки и чужой язык.
Скорость — как у жюри: токены JSON-ответа / время ответа, медиана по записям.

  python -m train.select_config --work work --out models/model.gguf --runtime-out docker/runtime.env
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8081

MODES = [  # (название, FEWSHOT_K, доп. аргументы llama-server)
    ("k0", 0, ""),
    ("k1", 1, ""),
    ("k0+mtp", 0, "--spec-type draft-mtp"),
    ("k1+mtp", 1, "--spec-type draft-mtp"),
    ("k1+ngram", 1, "--spec-type ngram-mod"),
    ("k1+ngram-short", 1, "--spec-type ngram-mod --spec-ngram-mod-n-match 12 --spec-ngram-mod-n-min 8 --spec-ngram-mod-n-max 48"),
]


class Server:
    def __init__(self, bin_dir: Path, model: Path, extra: str, threads: int):
        env = dict(os.environ, LD_LIBRARY_PATH=f"{bin_dir}:{os.environ.get('LD_LIBRARY_PATH', '')}")
        cmd = [str(bin_dir / "llama-server"), "-m", str(model), "--host", "127.0.0.1", "--port", str(PORT),
               "-t", str(threads), "-tb", str(threads), "-c", "2048", "-np", "1", "--no-webui",
               "--cache-ram", "0", "--log-disable", *extra.split()]
        self.proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def wait(self, timeout: float = 90) -> bool:
        import requests
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                return False
            try:
                if requests.get(f"http://127.0.0.1:{PORT}/health", timeout=2).status_code == 200:
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)
        return False

    def stop(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        time.sleep(1)


def measure(bin_dir: Path, model: Path, fewshot: int, extra: str, rows: list[dict], threads: int) -> dict | None:
    from app.tutor import Tutor
    from bench.local_eval import evaluate

    server = Server(bin_dir, model, extra, threads)
    try:
        if not server.wait():
            return None
        os.environ.update(TUTOR_BACKEND="llamacpp", LLAMA_URL=f"http://127.0.0.1:{PORT}")
        tutor = Tutor(backend="llamacpp", fewshot_k=fewshot)
        tutor.wait_ready(60)
        tutor.explain(dict(rows[0]))  # первый запрос не в счёт
        return evaluate(tutor, rows, f"http://127.0.0.1:{PORT}", verbose=False)["summary"]
    finally:
        server.stop()


def rank(results: list[dict]) -> list[dict]:
    best_tps = max((r["tps_median"] for r in results), default=1.0) or 1.0
    for r in results:
        valid = r["leak_official"] == 0 and r["lang_ok"] == 1.0
        # ответы должны идти от модели: запасные разборы спасают знакомые темы, но не новые
        from_model = (r["source"].get("model", 0) + r["source"].get("model+repair", 0)) / max(r["records"], 1)
        r["score"] = 0.35 * r["proxy"] + 15 * r["tps_median"] / best_tps - (0 if valid else 5) \
            - 10 * (1 - from_model)
    return sorted(results, key=lambda r: -r["score"])


def table(results: list[dict]) -> str:
    head = "| вариант | токенов/с (жюри) | ср. время, с | близость к эталону | утечки | язык | от модели | оценка |\n|---|---|---|---|---|---|---|---|\n"
    body = ""
    for r in results:
        model_share = r["source"].get("model", 0) / max(r["records"], 1)
        body += (f"| {r['name']} | {r['tps_median']:.1f} | {r['latency_avg_s']:.2f} | {r['proxy']:.1f} | "
                 f"{r['leak_official']:.0%} | {r['lang_ok']:.0%} | {model_share:.0%} | {r['score']:.2f} |\n")
    return head + body


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--csv", default="data/check.csv")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--reference-quant", default="Q5_K_M")
    ap.add_argument("--out", default="models/model.gguf")
    ap.add_argument("--runtime-out", default="docker/runtime.env")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    export = json.loads((work / "export.json").read_text(encoding="utf-8"))
    bin_dir = Path(export["bin_dir"])
    models = [Path(m) for m in export["models"]]
    with (ROOT / args.csv).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    # равномерно по файлу: в выборку попадают оба языка и все предметы
    step = max(len(rows) // args.limit, 1)
    rows = rows[::step][: args.limit]

    reference = next((m for m in models if args.reference_quant in m.name), models[0])
    print(f"Этап A: режим работы на {reference.name}, записей: {len(rows)}", flush=True)
    stage_a = []
    for name, fewshot, extra in MODES:
        res = measure(bin_dir, reference, fewshot, extra, rows, args.threads)
        if res is None:
            print(f"  {name}: llama-server не стартовал с «{extra}» — пропуск", flush=True)
            continue
        res.update(name=name, fewshot=fewshot, extra=extra, model=reference.name)
        stage_a.append(res)
        print(f"  {name}: {res['tps_median']:.1f} токенов/с, близость {res['proxy']:.1f}", flush=True)
    if not stage_a:
        raise SystemExit("ни один режим не запустился")
    stage_a = rank(stage_a)
    mode = stage_a[0]
    print(table(stage_a))

    print(f"Этап B: квантование в режиме {mode['name']}", flush=True)
    stage_b = [dict(mode, name=reference.name)]
    for model in models:
        if model == reference:
            continue
        res = measure(bin_dir, model, mode["fewshot"], mode["extra"], rows, args.threads)
        if res is None:
            continue
        res.update(name=model.name, fewshot=mode["fewshot"], extra=mode["extra"], model=model.name)
        stage_b.append(res)
        print(f"  {model.name}: {res['tps_median']:.1f} токенов/с, близость {res['proxy']:.1f}", flush=True)
    stage_b = rank(stage_b)
    print(table(stage_b))
    best = stage_b[0]

    out = (ROOT / args.out) if not Path(args.out).is_absolute() else Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / best["model"], out)
    runtime = (
        "# Сгенерировано train/select_config.py по замерам на CPU (см. ноутбук kaggle/train_tutor.ipynb).\n"
        f"# Модель: {best['model']}; режим: {mode['name']}; "
        f"{best['tps_median']:.1f} токенов/с по методике жюри на машине замера.\n"
        f"FEWSHOT_K={best['fewshot']}\n"
        f"LLAMA_EXTRA_ARGS=\"{best['extra']}\"\n"
        "MAX_NEW_TOKENS=320\n")
    runtime_path = (ROOT / args.runtime_out) if not Path(args.runtime_out).is_absolute() else Path(args.runtime_out)
    runtime_path.write_text(runtime, encoding="utf-8", newline="\n")  # файл читает bash: без \r и на Windows
    (work / "selection.json").write_text(json.dumps(
        {"stage_a": stage_a, "stage_b": stage_b, "best": best}, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "selection.md").write_text(
        "## Этап A — режим работы\n\n" + table(stage_a) + "\n## Этап B — квантование\n\n" + table(stage_b),
        encoding="utf-8")
    print(f"\nВыбрано: {best['model']} + режим {mode['name']} → {out}")
    print(f"Файл настроек: {runtime_path}\n{runtime}")


if __name__ == "__main__":
    main()
