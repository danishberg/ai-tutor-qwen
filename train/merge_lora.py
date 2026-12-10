"""Вливает LoRA-адаптер в веса базовой модели, не меняя ни имён тензоров, ни остальных файлов.

Зачем вручную, а не merge_and_unload + save_pretrained: Qwen3.5 — мультимодальная модель,
и при пересохранении через transformers имена тензоров и конфиг могут измениться, после чего
convert_hf_to_gguf.py из закреплённой версии llama.cpp их не узнает. Здесь исходные
safetensors правятся на месте: W ← W + (alpha/r)·B·A для слоёв с адаптером. Всё остальное
(конфиг, токенизатор, зрительная башня) копируется как есть, поэтому слитая папка
конвертируется в GGUF той же командой, какой организаторы собрали базовую модель.

  python -m train.merge_lora --base /path/to/Qwen3.5-0.8B --lora lora --out merged
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import torch
from safetensors import safe_open
from safetensors.torch import load_file, save_file


def lora_pairs(lora_dir: Path) -> tuple[dict[str, tuple[torch.Tensor, torch.Tensor]], float]:
    cfg = json.loads((lora_dir / "adapter_config.json").read_text(encoding="utf-8"))
    rank, alpha = cfg["r"], cfg["lora_alpha"]
    scale = alpha / (rank ** 0.5) if cfg.get("use_rslora") else alpha / rank
    weights = load_file(str(lora_dir / "adapter_model.safetensors"))
    pairs: dict[str, tuple[torch.Tensor, torch.Tensor]] = {}
    for key, a in weights.items():
        if ".lora_A" not in key:
            continue
        module = key.split(".lora_A")[0]
        b = weights[key.replace(".lora_A", ".lora_B")]
        name = module.removeprefix("base_model.model.")
        pairs[name] = (a.float(), b.float())
    return pairs, scale


def match_key(module: str, keys: set[str], suffix_index: dict[str, list[str]]) -> str | None:
    """Ключ тензора в файле базовой модели для слоя с адаптером.

    Имена модулей в загруженной модели и ключи в safetensors могут отличаться приставкой
    (model.language_model.…), поэтому ищем по самому длинному однозначному суффиксу.
    """
    parts = module.split(".")
    for start in range(len(parts)):
        if len(parts) - start < 3:
            break
        suffix = ".".join(parts[start:]) + ".weight"
        if start == 0 and suffix in keys:
            return suffix
        found = suffix_index.get(suffix, [])
        if len(found) > 1:
            # слой 0 текстовой модели и слой 0 блока MTP (mtp.layers.0.…) дают одинаковый суффикс:
            # LoRA стоит только на текстовой модели, MTP и зрительная башня не обучались
            found = [k for k in found if not any(p in ("mtp", "visual") for p in k.split(".")[:-len(parts[start:]) - 1])]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            return None
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="папка с исходной моделью (снимок с Hugging Face)")
    ap.add_argument("--lora", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    base, out = Path(args.base), Path(args.out)
    pairs, scale = lora_pairs(Path(args.lora))
    print(f"адаптеров: {len(pairs)}, масштаб {scale:g}")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shards = sorted(base.glob("*.safetensors"))
    if not shards:
        raise SystemExit(f"в {base} нет файлов *.safetensors")
    for item in base.iterdir():
        if item.is_file() and item.suffix != ".safetensors":
            shutil.copy2(item, out / item.name)

    all_keys: dict[str, Path] = {}
    for shard in shards:
        with safe_open(str(shard), framework="pt") as f:
            for key in f.keys():
                all_keys[key] = shard
    suffix_index: dict[str, list[str]] = {}
    for key in all_keys:
        parts = key.split(".")
        for start in range(1, len(parts)):
            suffix_index.setdefault(".".join(parts[start:]), []).append(key)

    plan: dict[str, str] = {}
    missing = []
    for module in pairs:
        key = match_key(module, set(all_keys), suffix_index)
        if key is None:
            missing.append(module)
        else:
            plan[key] = module
    if missing or len(plan) != len(pairs):
        raise SystemExit(f"не найдены тензоры для {len(missing)} слоёв, например: {missing[:3]}")

    merged = 0
    for shard in shards:
        with safe_open(str(shard), framework="pt") as f:
            metadata = f.metadata() or {"format": "pt"}
        tensors = load_file(str(shard))
        for key in list(tensors):
            if key not in plan:
                continue
            a, b = pairs[plan[key]]
            weight = tensors[key]
            delta = (b @ a) * scale
            if delta.shape != weight.shape:
                raise SystemExit(f"{key}: форма адаптера {tuple(delta.shape)} ≠ форме слоя {tuple(weight.shape)}")
            tensors[key] = (weight.float() + delta).to(weight.dtype)
            merged += 1
        save_file(tensors, str(out / shard.name), metadata=metadata)
        del tensors
    print(f"слито слоёв: {merged} из {len(pairs)} → {out}")


if __name__ == "__main__":
    main()
