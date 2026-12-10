"""LoRA-дообучение Qwen3.5-0.8B на строчном формате репетитора (Kaggle, GPU T4).

Свой короткий цикл обучения вместо Trainer: полный контроль над маскированием (ошибка
считается только по ответу репетитора), смешанная точность fp16 и никаких скрытых настроек.

  python -m train.finetune --model Qwen/Qwen3.5-0.8B --data sft.jsonl --val val.jsonl --out lora

Адаптеры ставятся на все линейные слои текстовой части модели (зрительная башня и lm_head
не трогаются). На T4 три эпохи по ~2700 примерам занимают около 25–35 минут.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import random
import time
from pathlib import Path

import torch

# transformers ≥ 5 сам подгружает ядра с Hub (kernels-community/fla) при model.train(); им нужен
# Triton. Без Triton (Windows, CPU) загрузка падает — тогда остаётся эталонная реализация на torch.
# Ноутбук выставляет USE_HUB_KERNELS=0 и сам, если ядра fla не прошли проверку на этой GPU.
if importlib.util.find_spec("triton") is None:
    os.environ.setdefault("USE_HUB_KERNELS", "0")

SKIP_MODULES = ("visual", "vision", "merger", "projector", "audio", "lm_head", "embed")
AMP_DTYPE = torch.float16  # тип вычислений под autocast; bfloat16 — при --base-dtype bf16


def load_base(model_id: str, dtype: torch.dtype):
    """Qwen3.5 опубликована как image-text-to-text: пробуем текстовый класс, затем мультимодальный."""
    from transformers import AutoModelForCausalLM, AutoModelForImageTextToText

    last: Exception | None = None
    for cls in (AutoModelForCausalLM, AutoModelForImageTextToText):
        for key in ("dtype", "torch_dtype"):
            try:
                model, info = cls.from_pretrained(model_id, output_loading_info=True, **{key: dtype})
            except TypeError as exc:      # старое/новое имя аргумента dtype
                last = exc
                continue
            except (ValueError, KeyError, AttributeError) as exc:  # класс не подходит этой модели
                last = exc
                break
            # текстовый класс на мультимодальном снимке может не найти веса под своими именами
            # и молча оставить слои случайными — такой вариант отбрасываем
            missing = [k for k in (info or {}).get("missing_keys", []) if "lm_head" not in k]
            if missing:
                last = RuntimeError(f"{cls.__name__}: не загружено {len(missing)} тензоров, например {missing[:3]}")
                print(last, flush=True)
                del model
                break
            print(f"модель загружена: {cls.__name__} ({type(model).__name__})")
            return model
    raise RuntimeError(f"не удалось загрузить {model_id}: {last}")


def lora_targets(model) -> list[str]:
    names = [name for name, mod in model.named_modules()
             if isinstance(mod, torch.nn.Linear) and not any(k in name.lower() for k in SKIP_MODULES)]
    if not names:
        raise RuntimeError("не найдено линейных слоёв для LoRA")
    return names


def read_jsonl(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def encode(tokenizer, examples: list[dict], max_len: int) -> list[tuple[list[int], list[int]]]:
    """(input_ids, labels): в labels промпт закрыт значением -100, учится только ответ."""
    out, dropped = [], 0
    for ex in examples:
        prompt = tokenizer(ex["prompt"], add_special_tokens=False)["input_ids"]
        answer = tokenizer(ex["completion"], add_special_tokens=False)["input_ids"]
        if len(prompt) + len(answer) > max_len:
            dropped += 1
            continue
        out.append((prompt + answer, [-100] * len(prompt) + answer))
    if dropped:
        print(f"пропущено слишком длинных примеров: {dropped}")
    return out


def batches(data, batch_size: int, shuffle: bool, rng: random.Random):
    """Батчи из примеров близкой длины — меньше паддинга, быстрее эпоха."""
    order = list(range(len(data)))
    if shuffle:
        rng.shuffle(order)
    chunk = batch_size * 32
    result = []
    for i in range(0, len(order), chunk):
        part = sorted(order[i:i + chunk], key=lambda j: len(data[j][0]))
        result.extend(part[k:k + batch_size] for k in range(0, len(part), batch_size))
    if shuffle:
        rng.shuffle(result)
    return result


def collate(data, idx, pad_id: int, device):
    width = max(len(data[i][0]) for i in idx)
    ids = torch.full((len(idx), width), pad_id, dtype=torch.long)
    labels = torch.full((len(idx), width), -100, dtype=torch.long)
    mask = torch.zeros((len(idx), width), dtype=torch.long)
    for row, i in enumerate(idx):
        x, y = data[i]
        ids[row, :len(x)] = torch.tensor(x)
        labels[row, :len(y)] = torch.tensor(y)
        mask[row, :len(x)] = 1
    return ids.to(device), mask.to(device), labels.to(device)


def split_model(model):
    """(тело модели, выходной слой). Нужны, чтобы считать логиты только по токенам ответа.

    Словарь Qwen3.5 — около 250 тыс. токенов: логиты по всему промпту заняли бы гигабайты
    памяти на батч, а в ошибке участвуют только позиции ответа репетитора.
    """
    try:
        inner = model.get_base_model() if hasattr(model, "get_base_model") else model
        head = inner.get_output_embeddings()
        body = inner.base_model
        if head is None or body is inner:
            return None
        return body, head
    except (AttributeError, NotImplementedError):
        return None


def loss_fn(model, ids, mask, labels, amp: bool, parts=None):
    target = labels[:, 1:]
    keep = target != -100
    with torch.autocast(device_type=ids.device.type, dtype=AMP_DTYPE, enabled=amp):
        if parts is not None:
            hidden = parts[0](input_ids=ids, attention_mask=mask, use_cache=False).last_hidden_state
            logits = parts[1](hidden[:, :-1][keep])
            return torch.nn.functional.cross_entropy(logits.float(), target[keep])
        logits = model(input_ids=ids, attention_mask=mask, use_cache=False).logits
    logits = logits[:, :-1][keep].float()
    return torch.nn.functional.cross_entropy(logits, target[keep])


@torch.no_grad()
def evaluate(model, data, batch_size, pad_id, device, amp, parts=None) -> float:
    model.eval()
    total, count = 0.0, 0
    for idx in batches(data, batch_size, False, random.Random(0)):
        ids, mask, labels = collate(data, idx, pad_id, device)
        n = int((labels[:, 1:] != -100).sum())
        total += float(loss_fn(model, ids, mask, labels, amp, parts)) * n
        count += n
    model.train()
    return total / max(count, 1)


@torch.no_grad()
def show_samples(model, tokenizer, examples: list[dict], device, n: int = 3) -> None:
    model.eval()
    eos = tokenizer.convert_tokens_to_ids("<|im_end|>")
    for ex in examples[:n]:
        ids = tokenizer(ex["prompt"], return_tensors="pt", add_special_tokens=False).to(device)
        out = model.generate(**ids, max_new_tokens=200, do_sample=False, eos_token_id=eos, pad_token_id=eos)
        text = tokenizer.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        print("--- модель:\n" + text.strip() + "\n--- эталон:\n" + ex["completion"].replace("<|im_end|>", ""))
    model.train()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3.5-0.8B")
    ap.add_argument("--data", default="sft.jsonl")
    ap.add_argument("--val", default="val.jsonl")
    ap.add_argument("--out", default="lora")
    ap.add_argument("--epochs", type=float, default=3.0)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--alpha", type=int, default=64)
    ap.add_argument("--dropout", type=float, default=0.05)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--accum", type=int, default=2)
    ap.add_argument("--max-len", type=int, default=1024)
    ap.add_argument("--max-steps", type=int, default=0, help="для быстрой проверки; 0 — без ограничения")
    ap.add_argument("--warmup", type=float, default=0.05)
    ap.add_argument("--time-budget-min", type=float, default=0,
                    help="если обучение не укладывается в столько минут, число шагов сокращается")
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--base-dtype", choices=("fp32", "bf16"), default="fp32",
                    help="тип замороженных весов; bf16 — для GPU с 8 ГБ (RTX 30xx/40xx), на T4 bf16 нет")
    args = ap.parse_args()
    global AMP_DTYPE

    from peft import LoraConfig, get_peft_model
    from transformers import AutoTokenizer

    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    amp = device.type == "cuda"
    base_dtype = torch.bfloat16 if args.base_dtype == "bf16" else torch.float32
    if base_dtype == torch.bfloat16:
        AMP_DTYPE = torch.bfloat16
    print(f"устройство: {device}" + (f" ({torch.cuda.get_device_name(0)})" if amp else ""))

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None \
        else tokenizer.convert_tokens_to_ids("<|im_end|>")
    train = encode(tokenizer, read_jsonl(args.data), args.max_len)
    val_examples = read_jsonl(args.val) if args.val and Path(args.val).exists() else []
    val = encode(tokenizer, val_examples, args.max_len)
    lengths = sorted(len(x) for x, _ in train)
    print(f"обучение: {len(train)} примеров, контроль: {len(val)}; длина в токенах: "
          f"медиана {lengths[len(lengths) // 2]}, максимум {lengths[-1]}")

    model = load_base(args.model, base_dtype)
    if hasattr(model.config, "use_cache"):
        model.config.use_cache = False
    targets = lora_targets(model)
    model = get_peft_model(model, LoraConfig(r=args.rank, lora_alpha=args.alpha, lora_dropout=args.dropout,
                                             target_modules=targets, bias="none"))
    for p in model.parameters():
        if p.requires_grad:   # адаптеры учатся в fp32 при любом типе замороженных весов
            p.data = p.data.float()
    model.to(device).train()
    parts = split_model(model)
    print("логиты считаются " + ("только по токенам ответа" if parts else "по всей последовательности"))
    trainable = [p for p in model.parameters() if p.requires_grad]
    print(f"LoRA: слоёв {len(targets)}, обучаемых параметров {sum(p.numel() for p in trainable) / 1e6:.1f} млн")

    steps_per_epoch = math.ceil(len(train) / args.batch / args.accum)
    total_steps = max(int(steps_per_epoch * args.epochs), 1)
    if args.max_steps:
        total_steps = min(total_steps, args.max_steps)
    warmup = max(int(total_steps * args.warmup), 1)
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.0)
    plan = {"total": total_steps}  # может сократиться, если не укладываемся в бюджет времени
    schedule = torch.optim.lr_scheduler.LambdaLR(optimizer, lambda s: (s + 1) / warmup if s < warmup else
                                                 0.5 * (1 + math.cos(math.pi * min((s - warmup) / max(plan["total"] - warmup, 1), 1.0))))
    scaler = torch.amp.GradScaler(enabled=amp and AMP_DTYPE == torch.float16)

    log: list[dict] = []
    step, micro, started, running = 0, 0, time.time(), 0.0
    bad_losses = 0
    epoch = 0
    checkpointing, mark = False, None
    while step < total_steps:
        epoch += 1
        restart = False
        for idx in batches(train, args.batch, True, rng):
            ids, mask, labels = collate(train, idx, pad_id, device)
            try:
                loss = loss_fn(model, ids, mask, labels, amp, parts)
                if torch.isfinite(loss):
                    scaler.scale(loss / args.accum).backward()
            except torch.cuda.OutOfMemoryError:
                # не хватило памяти T4 на длинном батче: сначала gradient checkpointing,
                # потом батч вдвое меньше при вдвое большем накоплении (эффективный батч тот же)
                loss = None
                optimizer.zero_grad(set_to_none=True)
                micro -= micro % args.accum
                del ids, mask, labels
                torch.cuda.empty_cache()
                if not checkpointing:
                    checkpointing = True
                    try:
                        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
                        print("нехватка памяти GPU — включаю gradient checkpointing", flush=True)
                        restart = True
                        break
                    except Exception as exc:  # noqa: BLE001
                        print(f"gradient checkpointing недоступен: {exc}", flush=True)
                if args.batch == 1:
                    raise
                args.batch //= 2
                args.accum *= 2
                print(f"нехватка памяти GPU — батч {args.batch}, накопление {args.accum}", flush=True)
                restart = True
                break
            if not torch.isfinite(loss):
                # переполнение в fp16: без этой проверки GradScaler молча пропускал бы шаги,
                # и ноутбук собрал бы необученную модель
                bad_losses += 1
                optimizer.zero_grad(set_to_none=True)
                if amp:
                    amp = False
                    print("loss не конечен в fp16 — продолжаю обучение в fp32", flush=True)
                if bad_losses > 20:
                    raise SystemExit("loss не конечен даже в fp32: уменьшите --lr")
                continue
            running += float(loss.detach())
            micro += 1
            if micro % args.accum:
                continue
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(trainable, 1.0)
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad(set_to_none=True)
            schedule.step()
            step += 1
            if step == 5:
                mark = time.time()
            # скорость меряется на шагах 5–25: первые шаги включают компиляцию ядер Triton и прогрев,
            # по ним число шагов сократилось бы зря
            if step == 25 and args.time_budget_min and mark is not None:
                per_step = (time.time() - mark) / 20
                fit = step + int((args.time_budget_min * 60 - (time.time() - started)) / per_step)
                print(f"{per_step:.1f} с на шаг; всего по плану {(time.time() - started + (total_steps - step) * per_step) / 60:.0f} мин", flush=True)
                if fit < total_steps:
                    total_steps = plan["total"] = max(fit, step + 1)
                    print(f"не укладываемся в {args.time_budget_min} мин — сокращаю до {total_steps} шагов", flush=True)
            if step % 20 == 0 or step == total_steps:
                avg = running / (20 * args.accum if step % 20 == 0 else max(micro % (20 * args.accum), 1))
                print(f"шаг {step}/{total_steps}  loss {avg:.4f}  lr {schedule.get_last_lr()[0]:.2e}  "
                      f"{time.time() - started:.0f} c", flush=True)
                log.append({"step": step, "loss": avg})
                running = 0.0
            if step >= total_steps:
                break
        if restart:
            epoch -= 1
            continue
        if val:
            val_loss = evaluate(model, val, args.batch, pad_id, device, amp, parts)
            print(f"эпоха {epoch}: контрольный loss {val_loss:.4f}", flush=True)
            log.append({"epoch": epoch, "val_loss": val_loss})

    Path(args.out).mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out)
    (Path(args.out) / "train_log.json").write_text(json.dumps(
        {"args": vars(args), "log": log, "minutes": (time.time() - started) / 60}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"адаптер сохранён в {args.out}; обучение заняло {(time.time() - started) / 60:.1f} мин")
    if val_examples:
        show_samples(model, tokenizer, val_examples, device)


if __name__ == "__main__":
    main()
