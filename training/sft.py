"""Supervised fine-tuning of Qwen4 on the exported passing attempts, with Unsloth (LoRA), reporting to W&B.

Each example is encoded with Qwen4's own chat encoder (encoding_qwen4.py, shipped with the checkpoint), which gives
the token ids and the loss labels together: only the model's turns are trained (its thinking, its text and its tool
calls), not the system prompt, the views or the tool results. Examples render under their `reasoning_effort` (see
export.py --effort) and keep every turn's thinking, as the harness sends it back.

Examples longer than --max-len tokens are left out, not cut: a cut attempt no longer ends where it passed.

    # check the data and the encoding only (no GPU, no Unsloth)
    uv run --with transformers --with tiktoken training/sft.py --check --tokenizer <Qwen4 checkpoint dir>

    # train (on flo, in the Unsloth environment)
    doppler run -p ytnoc -c prd --only-secrets WANB_API_KEY -- \
        python training/sft.py --model Qwen/Qwen4-35B-A3B --quant nf4 --max-len 16384 --name first
"""
from __future__ import annotations

import argparse
import collections
import importlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_examples(path: Path, models: list[str], harness: str) -> list[dict]:
    out = []
    for line in path.read_text().splitlines():
        ex = json.loads(line)
        m = ex["meta"]
        if models and not any(x in m["model"] for x in models):
            continue
        if harness and m["harness"] != harness:
            continue
        out.append(ex)
    return out


def encoder_for(tok):
    """Qwen4's chat encoder, from the module trust_remote_code loaded the tokenizer from."""
    mod = importlib.import_module(type(tok).__module__)
    return mod.Qwen4ChatEncoder(tok)


def encode(enc, ex: dict, effort: str) -> tuple[list[int], list[int]]:
    return enc.render_tokens_and_labels(ex["messages"], ex.get("tools") or None,
                                        reasoning_effort=effort or ex.get("reasoning_effort") or "low",
                                        preserve_thinking=True)


def encode_all(tok, exs: list[dict], max_len: int, effort: str) -> tuple[list[dict], collections.Counter]:
    enc = encoder_for(tok)
    rows, stats = [], collections.Counter()
    for ex in exs:
        if (ex["meta"].get("tokens") or 0) > max_len * 1.1:    # the export's count; skips encoding the longest
            stats["too long"] += 1
            continue
        try:
            ids, labels = encode(enc, ex, effort)
        except ValueError as e:
            # e.g. a tool call cut off at the token cap and retried: the encoder can't render it, and that turn
            # shouldn't be trained on
            stats["unrenderable: " + str(e).split(":")[0]] += 1
            continue
        if len(ids) > max_len:
            stats["too long"] += 1
            continue
        stats["kept"] += 1
        stats["tokens"] += len(ids)
        stats["trained tokens"] += sum(1 for x in labels if x >= 0)
        rows.append({"input_ids": ids, "labels": labels, "meta": ex["meta"]})
    return rows, stats


def report(rows: list[dict], stats: collections.Counter, split: str) -> None:
    by = collections.Counter((r["meta"]["harness"], r["meta"]["model"]) for r in rows)
    print(f"{split}: {stats['kept']} examples kept, {stats['too long']} too long; "
          f"{stats['tokens']:,} tokens, {stats['trained tokens']:,} trained "
          f"({stats['trained tokens'] / max(stats['tokens'], 1):.0%})"
          + "".join(f"; {k} {v}" for k, v in stats.items() if k.startswith("unrenderable")))
    for (h, m), n in sorted(by.items()):
        print(f"  {h:9} {m:45} {n}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data" / "all"), help="an export.py output directory")
    ap.add_argument("--model", default="Qwen/Qwen4-35B-A3B", help="the base checkpoint (hub id or directory)")
    ap.add_argument("--tokenizer", default="", help="where to load the tokenizer from (default: --model)")
    ap.add_argument("--models", default="", help="comma-separated parts of source model names to keep")
    ap.add_argument("--harness", default="", choices=["", "spatial", "workshop"])
    ap.add_argument("--max-len", type=int, default=16384, help="leave out examples longer than this (tokens)")
    ap.add_argument("--effort", default="", help="render every example under this effort (default: each example's)")
    ap.add_argument("--check", action="store_true", help="only encode the data and report; no training")
    ap.add_argument("--probe", default="", help="comma-separated lengths (tokens): load the model, run one training "
                                                "step at each length and report peak memory and time; no training")
    # training
    ap.add_argument("--name", default="sft", help="the run's name: output under training/runs/<name>, W&B run name")
    ap.add_argument("--quant", default="nf4", choices=["bf16", "fp8", "nf4"],
                    help="how the base weights are held: bf16, fp8 (a pre-quantized FP8 checkpoint as --model) "
                         "or nf4 (4-bit routed experts; Unsloth's guide: ~42 GB at 1k tokens)")
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=16)
    ap.add_argument("--experts", action="store_true", help="also train the routed experts (LoRA on the MLPs)")
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--max-steps", type=int, default=-1)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--eval-every", type=int, default=50, help="steps between losses on the test split")
    ap.add_argument("--wandb-project", default="factorio")
    ap.add_argument("--no-wandb", action="store_true")
    ap.add_argument("--gguf", action="store_true", help="also save the adapter as a GGUF LoRA for llama.cpp --lora")
    a = ap.parse_args()

    data = Path(a.data)
    models = [m for m in a.models.split(",") if m]
    train_ex = load_examples(data / "sft-train.jsonl", models, a.harness)
    test_ex = load_examples(data / "sft-test.jsonl", models, a.harness)

    if a.check:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(a.tokenizer or a.model, trust_remote_code=True)
        for split, exs in (("train", train_ex), ("test", test_ex)):
            rows, stats = encode_all(tok, exs, a.max_len, a.effort)
            report(rows, stats, split)
        if train_ex:
            ids, labels = encode(encoder_for(tok), train_ex[0], a.effort)
            text = tok.decode(ids)
            trained = tok.decode([i for i, lab in zip(ids, labels) if lab >= 0])
            print("\n--- first example, as rendered (head) ---\n" + text[:1500])
            print("\n--- its trained tokens (head) ---\n" + trained[:1500])
        return 0

    if not a.no_wandb and not a.probe:
        key = os.environ.get("WANDB_API_KEY") or os.environ.get("WANB_API_KEY")
        if not key:
            print("no WANDB_API_KEY (or WANB_API_KEY); run under doppler, or --no-wandb", file=sys.stderr)
            return 2
        os.environ["WANDB_API_KEY"] = key
        os.environ.setdefault("WANDB_PROJECT", a.wandb_project)

    from unsloth import FastModel  # noqa: I001  (Unsloth wants to be imported before transformers)
    import torch
    from datasets import Dataset
    from transformers import Trainer, TrainingArguments

    import time
    t0 = time.time()
    model, processor = FastModel.from_pretrained(
        model_name=a.model, max_seq_length=max([a.max_len] + [int(x) for x in a.probe.split(",") if x]), load_in_4bit=a.quant == "nf4",
        full_finetuning=False, trust_remote_code=True)
    model = FastModel.get_peft_model(
        model, finetune_vision_layers=False, finetune_language_layers=True, finetune_attention_modules=True,
        finetune_mlp_modules=a.experts, r=a.rank, lora_alpha=a.alpha, lora_dropout=0, bias="none",
        random_state=3407, use_gradient_checkpointing="unsloth")
    print(f"loaded in {time.time() - t0:.0f}s; {torch.cuda.max_memory_allocated() / 2**30:.1f} GiB peak so far; "
          f"trainable {sum(p.numel() for p in model.parameters() if p.requires_grad):,}", flush=True)

    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(a.tokenizer or a.model, trust_remote_code=True)

    if a.probe:
        # one forward and backward pass per length, on the start of the longest training example (cut to length),
        # with the labels it carries there
        enc = encoder_for(tok)
        longest = max(train_ex, key=lambda e: e["meta"].get("tokens") or 0)
        ids, labels = encode(enc, longest, a.effort)
        model.train()
        for n in [int(x) for x in a.probe.split(",") if x]:
            x = torch.tensor([ids[:n]], device="cuda")
            y = torch.tensor([labels[:n]], device="cuda")
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            t = time.time()
            try:
                loss = model(input_ids=x, labels=y).loss
                loss.backward()
                torch.cuda.synchronize()
                print(f"probe {x.shape[1]:>6} tokens: peak {torch.cuda.max_memory_allocated() / 2**30:.1f} GiB, "
                      f"{time.time() - t:.1f}s, loss {loss.item():.3f}", flush=True)
            except torch.OutOfMemoryError:
                print(f"probe {x.shape[1]:>6} tokens: out of memory", flush=True)
                break
            finally:
                model.zero_grad(set_to_none=True)
        return 0

    train_rows, train_stats = encode_all(tok, train_ex, a.max_len, a.effort)
    test_rows, test_stats = encode_all(tok, test_ex, a.max_len, a.effort)
    report(train_rows, train_stats, "train")
    report(test_rows, test_stats, "test")
    strip = lambda rows: [{"input_ids": r["input_ids"], "labels": r["labels"]} for r in rows]   # noqa: E731

    def collate(batch):
        n = max(len(b["input_ids"]) for b in batch)
        pad = tok.pad_token_id if tok.pad_token_id is not None else 0
        ids = torch.tensor([b["input_ids"] + [pad] * (n - len(b["input_ids"])) for b in batch])
        labels = torch.tensor([b["labels"] + [-100] * (n - len(b["labels"])) for b in batch])
        mask = torch.tensor([[1] * len(b["input_ids"]) + [0] * (n - len(b["input_ids"])) for b in batch])
        return {"input_ids": ids, "labels": labels, "attention_mask": mask}

    out = HERE / "runs" / a.name
    args = TrainingArguments(
        output_dir=str(out), per_device_train_batch_size=1, per_device_eval_batch_size=1,
        gradient_accumulation_steps=a.grad_accum, num_train_epochs=a.epochs, max_steps=a.max_steps,
        learning_rate=a.lr, warmup_steps=0.03,         # a fraction of the steps (transformers 5.27 dropped warmup_ratio)
        lr_scheduler_type="cosine", optim="adamw_8bit", weight_decay=0.01,
        logging_steps=1, eval_strategy="steps" if test_rows else "no", eval_steps=a.eval_every,
        save_strategy="steps", save_steps=a.eval_every, save_total_limit=3, bf16=True, seed=3407,
        report_to="none" if a.no_wandb else "wandb", run_name=a.name, remove_unused_columns=False)
    if not a.no_wandb:
        import wandb      # started here so the run carries the data's description; the Trainer reuses it
        wandb.init(project=os.environ["WANDB_PROJECT"], name=a.name, config={
            "data": str(data), "models": a.models, "harness": a.harness, "max_len": a.max_len, "quant": a.quant,
            "experts": a.experts, "rank": a.rank, "train_examples": len(train_rows), "test_examples": len(test_rows),
            "trained_tokens": train_stats["trained tokens"]})
    trainer = Trainer(model=model, args=args, train_dataset=Dataset.from_list(strip(train_rows)),
                      eval_dataset=Dataset.from_list(strip(test_rows)) if test_rows else None,
                      data_collator=collate)
    trainer.train()
    model.save_pretrained(str(out / "adapter"))
    processor.save_pretrained(str(out / "adapter"))
    if a.gguf:
        model.save_pretrained_gguf(str(out / "adapter-gguf"), processor, save_method="lora",
                                   quantization_method="q8_0")
    print(f"saved {out / 'adapter'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
