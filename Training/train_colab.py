"""Trainer QLoRA Multi-Task & Single-Task untuk Qwen3-4B di Google Colab (GPU T4 16 GB).

Mendukung 3 task inti dengan penanda task eksplisit `[TASK: ...]` di system prompt:
- `cv_parse`         -> dataset-cv-v4 (ekstraksi CV 7 bagian format worker)
- `job_extract`      -> dataset-job-v1 (ekstraksi HTML lowongan & validasi careers)
- `career_readiness` -> dataset-career-v1 (analisis bukti & gap cross-job)
- `all` (default)    -> gabungkan seluruh task menjadi 1 GGUF Q4_K_M hemat RAM (VM 5 GB)

Contoh di Colab:
    !pip install -q unsloth
    !python Training/train_colab.py --task all --stage train --limit 30 --epochs 1
    !python Training/train_colab.py --task all --stage train
    !python Training/train_colab.py --task all --stage export
    !python Training/train_colab.py --task all --stage gguf

Cek lokal tanpa GPU:
    python3 Training/train_colab.py --task all --dry-run
"""

import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
BASE = "Qwen/Qwen3-4B"

TASK_FILES = {
    "cv_parse": ("dataset-cv-v4-train.jsonl", "dataset-cv-v4-val.jsonl"),
    "job_extract": ("dataset-job-v1-train.jsonl", "dataset-job-v1-val.jsonl"),
    "career_readiness": ("dataset-career-v1-train.jsonl", "dataset-career-v1-val.jsonl"),
}


def resolve_paths(args):
    tag = args.tag or ("lamar-all" if args.task == "all" else f"lamar-{args.task}")
    out = HERE / "outputs" / tag
    return {
        "tag": tag,
        "out": out,
        "adapter": out / "adapter",
        "merged": out / "merged",
        "gguf": out / "gguf",
    }


def load_jsonl_rows(args, split: str) -> list[dict]:
    if split == "train" and args.data:
        files = [Path(args.data)]
    elif split == "validation" and args.val:
        files = [Path(args.val)]
    elif args.task == "all":
        idx = 0 if split == "train" else 1
        files = [DATA_DIR / pair[idx] for pair in TASK_FILES.values()]
    else:
        idx = 0 if split == "train" else 1
        files = [DATA_DIR / TASK_FILES[args.task][idx]]

    rows = []
    for path in files:
        if not path.exists():
            raise FileNotFoundError(f"Dataset tidak ditemukan: {path}")
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))

    rng = random.Random(3407)
    rng.shuffle(rows)
    if args.limit and args.limit > 0:
        cap = args.limit if split == "train" else max(4, args.limit // 5)
        rows = rows[:cap]
    return rows


def load(model_path, max_seq, trainable=True):
    from unsloth import FastLanguageModel

    model, tok = FastLanguageModel.from_pretrained(
        model_name=model_path, max_seq_length=max_seq, load_in_4bit=True
    )
    if not trainable:
        return model, tok
    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
        use_gradient_checkpointing="unsloth",
        random_state=3407,
    )
    return model, tok


def render(tok, messages):
    """Completion-only: prompt = semua pesan kecuali yang terakhir."""
    try:
        prompt = tok.apply_chat_template(
            messages[:-1], tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
    except TypeError:
        prompt = tok.apply_chat_template(
            messages[:-1], tokenize=False, add_generation_prompt=True
        )
    return prompt + messages[-1]["content"] + tok.eos_token


def stage_train(args):
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer
    from unsloth.chat_templates import train_on_responses_only

    paths = resolve_paths(args)
    train_rows = load_jsonl_rows(args, "train")
    val_rows = load_jsonl_rows(args, "validation")

    model, tok = load(args.model, args.max_seq)
    train_ds = Dataset.from_list([{"text": render(tok, r["messages"])} for r in train_rows])
    val_ds = Dataset.from_list([{"text": render(tok, r["messages"])} for r in val_rows])

    trainer = SFTTrainer(
        model=model,
        processing_class=tok,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        args=SFTConfig(
            output_dir=str(paths["out"] / "checkpoints"),
            dataset_text_field="text",
            max_seq_length=args.max_seq,
            per_device_train_batch_size=2,
            gradient_accumulation_steps=8,
            num_train_epochs=args.epochs,
            learning_rate=1e-4,
            lr_scheduler_type="cosine",
            warmup_ratio=0.03,
            weight_decay=0.01,
            optim="adamw_8bit",
            logging_steps=10,
            eval_strategy="epoch",
            save_strategy="epoch",
            save_total_limit=2,
            load_best_model_at_end=True,
            metric_for_best_model="eval_loss",
            seed=3407,
            report_to="none",
        ),
    )
    trainer = train_on_responses_only(
        trainer,
        instruction_part="<|im_start|>user\n",
        response_part="<|im_start|>assistant\n",
    )
    trainer.train()
    paths["adapter"].mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(paths["adapter"]))
    tok.save_pretrained(str(paths["adapter"]))
    print(f"adapter -> {paths['adapter']}")


def stage_export(args):
    paths = resolve_paths(args)
    model, tok = load(str(paths["adapter"]), args.max_seq, trainable=False)
    paths["merged"].mkdir(parents=True, exist_ok=True)
    model.save_pretrained_merged(str(paths["merged"]), tok, save_method="merged_16bit")
    print(f"merged -> {paths['merged']}")


def stage_gguf(args):
    paths = resolve_paths(args)
    cpp = HERE / "llama.cpp"
    if not cpp.exists():
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/ggml-org/llama.cpp", str(cpp)],
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "-r", str(cpp / "requirements.txt")],
            check=True,
        )
    paths["gguf"].mkdir(parents=True, exist_ok=True)
    f16 = paths["gguf"] / f"qwen3-4b-{paths['tag']}.f16.gguf"
    q4 = paths["gguf"] / f"qwen3-4b-{paths['tag']}.Q4_K_M.gguf"
    subprocess.run(
        [sys.executable, str(cpp / "convert_hf_to_gguf.py"), str(paths["merged"]), "--outfile", str(f16)],
        check=True,
    )
    build_dir = cpp / "build"
    subprocess.run(
        ["cmake", "-B", str(build_dir), "-S", str(cpp), "-DGGML_METAL=OFF", "-DLLAMA_CURL=OFF"],
        check=True,
    )
    subprocess.run(
        ["cmake", "--build", str(build_dir), "--target", "llama-quantize", "-j", "4"],
        check=True,
    )
    subprocess.run(
        [str(build_dir / "bin" / "llama-quantize"), str(f16), str(q4), "Q4_K_M"],
        check=True,
    )

    modelfile = paths["gguf"] / "Modelfile"
    # Multi-task: tidak mengunci SYSTEM tunggal karena tiap worker request mengirim system prompt bertag [TASK: ...]
    system_line = (
        ""
        if args.task == "all"
        else 'SYSTEM "Anda adalah mesin ekstraksi terstruktur. Output hanya JSON valid sesuai schema."\n'
    )
    modelfile.write_text(
        f"FROM ./{q4.name}\n"
        "PARAMETER num_ctx 8192\n"
        "PARAMETER temperature 0\n"
        "PARAMETER top_p 0.9\n"
        "PARAMETER num_predict 1024\n"
        f"{system_line}",
        encoding="utf-8",
    )
    ollama_tag = f"{paths['tag']}:q4"
    print(f"gguf -> {q4}\nModelfile -> {modelfile}")
    print(f"di VM/lokal jalankan: ollama create {ollama_tag} -f Modelfile")


def dry_run(args):
    paths = resolve_paths(args)
    train_rows = load_jsonl_rows(args, "train")
    val_rows = load_jsonl_rows(args, "validation")
    counts = {}
    for r in train_rows:
        t = r.get("task", "unknown")
        counts[t] = counts.get(t, 0) + 1
        assert len(r["messages"]) == 3
        assert "[TASK:" in r["messages"][0]["content"], f"System prompt tanpa [TASK:]: {r['id']}"
        json.loads(r["messages"][-1]["content"])
    print(
        json.dumps(
            {
                "task_mode": args.task,
                "tag": paths["tag"],
                "train_total": len(train_rows),
                "val_total": len(val_rows),
                "train_by_task": counts,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["all", *TASK_FILES.keys()], default="all")
    ap.add_argument("--stage", choices=["train", "export", "gguf"], default="train")
    ap.add_argument("--tag", help="nama tag output (default: lamar-all atau lamar-<task>)")
    ap.add_argument("--model", default=BASE)
    ap.add_argument("--data", help="override path JSONL train")
    ap.add_argument("--val", help="override path JSONL validation")
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--max-seq", type=int, default=4096)
    ap.add_argument("--limit", type=int, default=0, help="smoke test: batasi N contoh train")
    ap.add_argument("--dry-run", action="store_true", help="verifikasi dataset tanpa GPU")
    args = ap.parse_args()
    if args.dry_run:
        return dry_run(args)
    {"train": stage_train, "export": stage_export, "gguf": stage_gguf}[args.stage](args)


if __name__ == "__main__":
    main()
