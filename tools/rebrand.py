"""Point the project at another GitHub repository and Kaggle account.

    python tools/rebrand.py --github USER/REPO --kaggle KAGGLE_USER [--site https://...]

Rewrites the links in README.md, tools/make_notebook.py, site/build_data.py and tools/demo.ps1,
then regenerates kaggle/train_tutor.ipynb. BENCH_REPORT.md is NOT touched: it must be regenerated
by a bench run in the new repository (see the docker-check workflow), never edited by hand.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD_REPO = "danishberg/ai-tutor-qwen"
OLD_KAGGLE = "torekuzek/ai-tutor-qwen-train"
OLD_SITE = "https://ai-tutor-qwen.vercel.app"
FILES = ["README.md", "tools/make_notebook.py", "site/build_data.py", "tools/demo.ps1"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--github", required=True, help="USER/REPO of the new public repository")
    ap.add_argument("--kaggle", required=True, help="Kaggle user name that will publish the notebook")
    ap.add_argument("--notebook", default="ai-tutor-qwen-train", help="Kaggle notebook slug")
    ap.add_argument("--site", default="", help="URL of the project page, if it is redeployed elsewhere")
    args = ap.parse_args()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.github):
        sys.exit("--github must look like USER/REPO")

    for name in FILES:
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        new = text.replace(OLD_REPO, args.github).replace(OLD_KAGGLE, f"{args.kaggle}/{args.notebook}")
        # a link to one specific Actions run of the old repository makes no sense in the new one
        new = re.sub(r"\[запуск \d+\]\((https://github\.com/[\w.-]+/[\w.-]+/actions)/runs/\d+\)",
                     r"[вкладка Actions](\1)", new)
        # the bench report of the new repository comes from its own docker-check run
        new = re.sub(r"Отчёт создан на коммите `[0-9a-f]+`[^\n]*\n",
                     "В новом репозитории отчёт создаёт проверка docker-check (GitHub Actions): бенч против контейнера в лимитах жюри.\n", new)
        if args.site:
            new = new.replace(OLD_SITE, args.site.rstrip("/"))
        if new != text:
            path.write_text(new, encoding="utf-8", newline="\n")
            print("updated", name)
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_notebook.py")], check=True, cwd=ROOT)
    print("kaggle/train_tutor.ipynb regenerated; REPO_URL =", f"https://github.com/{args.github}")
    print("Next: commit, push, create release v1.0 with model.gguf, run the docker-check workflow.")


if __name__ == "__main__":
    main()
