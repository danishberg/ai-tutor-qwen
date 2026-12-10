"""Слитая модель (папка HF) → GGUF f16 → квантованные варианты для CPU.

Использует ту же закреплённую версию llama.cpp, что и базовый образ организатора:
  * convert_hf_to_gguf.py из исходников по тегу (как в .github/workflows/base-image.yml);
  * готовые бинарники llama-quantize / llama-imatrix / llama-server из релиза по тому же тегу.

Квантование идёт с матрицей важности (imatrix), посчитанной на наших же промптах: на 4–5
битах это заметно бережнее к качеству, чем обычное. Если imatrix посчитать не удалось,
квантуем без неё.

  python -m train.export_gguf --merged merged --work work --calib sft.jsonl --quants Q4_K_M,Q5_K_M,Q6_K,Q8_0
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path


def run(cmd: list[str], env: dict | None = None, check: bool = True) -> int:
    print("$", " ".join(str(c) for c in cmd), flush=True)
    proc = subprocess.run([str(c) for c in cmd], env=env)
    if check and proc.returncode:
        raise SystemExit(f"команда завершилась с кодом {proc.returncode}")
    return proc.returncode


EXE = ".exe" if os.name == "nt" else ""


def ensure_llama(work: Path, tag: str, bin_dir: Path | None = None) -> tuple[Path, Path, dict]:
    """Исходники (для конвертера) и бинарники llama.cpp нужной версии. Возвращает (src, bin, env).

    bin_dir — уже распакованные бинарники того же тега (например, сборка для Windows на локальной
    машине); без него скачивается сборка для Linux из релиза.
    """
    src, bins = work / "llama-src", (bin_dir or work / "llama-bin")
    if not (src / "convert_hf_to_gguf.py").exists():
        run(["git", "clone", "-q", "--depth", "1", "--branch", tag, "https://github.com/ggml-org/llama.cpp", src])
    if bin_dir is not None and not list(bins.rglob("llama-quantize" + EXE)):
        raise SystemExit(f"в {bin_dir} нет llama-quantize{EXE}")
    if not list(bins.rglob("llama-quantize" + EXE)):
        bins.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/ggml-org/llama.cpp/releases/download/{tag}/llama-{tag}-bin-ubuntu-x64.tar.gz"
        archive = work / "llama-bin.tar.gz"
        print("скачиваю", url, flush=True)
        urllib.request.urlretrieve(url, archive)
        with tarfile.open(archive) as tar:
            tar.extractall(bins)
        archive.unlink()
    bin_dir = next(bins.rglob("llama-quantize" + EXE)).parent
    for item in bin_dir.iterdir():
        if item.is_file() and item.name.startswith("llama"):
            item.chmod(0o755)
    env = dict(os.environ, LD_LIBRARY_PATH=f"{bin_dir}{os.pathsep}{os.environ.get('LD_LIBRARY_PATH', '')}")
    return src, bin_dir, env


def write_calibration(jsonl: Path, out: Path, limit: int = 160) -> None:
    lines = [json.loads(x) for x in jsonl.read_text(encoding="utf-8").splitlines() if x.strip()]
    text = "".join(x["prompt"] + x["completion"] + "\n" for x in lines[:limit])
    out.write_text(text, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--merged", required=True)
    ap.add_argument("--work", default="work")
    ap.add_argument("--tag", default=os.getenv("LLAMA_TAG", "b13075"))
    ap.add_argument("--quants", default="Q4_K_M,Q5_K_M,Q6_K,Q8_0")
    ap.add_argument("--calib", default="sft.jsonl")
    ap.add_argument("--no-imatrix", action="store_true")
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--bin-dir", default="", help="готовые бинарники llama.cpp того же тега (иначе скачать для Linux)")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    src, bin_dir, env = ensure_llama(work, args.tag, Path(args.bin_dir).resolve() if args.bin_dir else None)

    f16 = work / "model-f16.gguf"
    if not f16.exists():
        py_env = dict(env, PYTHONPATH=f"{src / 'gguf-py'}{os.pathsep}{os.environ.get('PYTHONPATH', '')}")
        run([sys.executable, src / "convert_hf_to_gguf.py", args.merged, "--outtype", "f16", "--outfile", f16],
            env=py_env)

    imatrix = None
    if not args.no_imatrix and Path(args.calib).exists():
        calib, candidate = work / "calibration.txt", work / "imatrix.gguf"
        write_calibration(Path(args.calib), calib)
        code = run([bin_dir / "llama-imatrix", "-m", f16, "-f", calib, "-o", candidate, "--chunks", "64",
                    "-c", "512", "-t", args.threads, "--parse-special"], env=env, check=False)
        if code == 0 and candidate.exists():
            imatrix = candidate
        else:
            print("imatrix посчитать не удалось — квантую без неё", flush=True)

    made = []
    for quant in [q.strip() for q in args.quants.split(",") if q.strip()]:
        out = work / f"model-{quant}.gguf"
        cmd = [bin_dir / "llama-quantize"]
        if imatrix and quant.upper() != "Q8_0":
            cmd += ["--imatrix", imatrix]
        code = run(cmd + [f16, out, quant, args.threads], env=env, check=False)
        if code == 0 and out.exists():
            made.append(out)
            print(f"готово: {out.name}, {out.stat().st_size / 2**20:.0f} МБ", flush=True)
    if not made:
        raise SystemExit("не получилось ни одного квантованного файла")
    (work / "export.json").write_text(json.dumps(
        {"tag": args.tag, "bin_dir": str(bin_dir), "f16": str(f16), "imatrix": bool(imatrix),
         "models": [str(m) for m in made]}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
