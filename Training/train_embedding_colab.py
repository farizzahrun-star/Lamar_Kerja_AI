"""Trainer Embedding (Colab T4 GPU) + Export ONNX untuk CPU-only semantic & cross-job matching.

Sesuai `docs/ai-training.md` & ADR-007:
- Fine-tune embedding (`intfloat/multilingual-e5-small` atau `BAAI/bge-m3`) memakai
  triplet `(anchor, positive, negative)` termasuk kasus cross-job.
- Export ke ONNX agar cepat dijalankan di VM CPU-only tanpa GPU.

Contoh di Colab:
    !pip install -q sentence-transformers optimum[onnxruntime]
    !python Training/train_embedding_colab.py --stage train --limit 60 --epochs 1
    !python Training/train_embedding_colab.py --stage train --epochs 3
    !python Training/train_embedding_colab.py --stage onnx

Cek lokal tanpa GPU:
    python3 Training/train_embedding_colab.py --dry-run
"""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
DEFAULT_MODEL = "intfloat/multilingual-e5-small"
OUT_DIR = HERE / "outputs" / "embedding"


def load_triplets(path: Path, limit: int = 0) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"Dataset embedding tidak ditemukan: {path}")
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if limit and limit > 0:
        rows = rows[:limit]
    return rows


def _prefix(model_name: str, text: str, kind: str) -> str:
    if "e5" in model_name.lower():
        return f"{'query' if kind == 'anchor' else 'passage'}: {text}"
    return text


def stage_train(args):
    from sentence_transformers import InputExample, SentenceTransformer, evaluation, losses
    from torch.utils.data import DataLoader

    train_rows = load_triplets(Path(args.data), limit=args.limit)
    val_rows = load_triplets(Path(args.val), limit=max(10, args.limit // 5) if args.limit else 0)

    model = SentenceTransformer(args.model)
    examples = [
        InputExample(
            texts=[
                _prefix(args.model, r["anchor"], "anchor"),
                _prefix(args.model, r["positive"], "passage"),
                _prefix(args.model, r["negative"], "passage"),
            ]
        )
        for r in train_rows
    ]
    loader = DataLoader(examples, shuffle=True, batch_size=args.batch_size)
    loss = losses.MultipleNegativesRankingLoss(model=model)

    evaluator = evaluation.TripletEvaluator(
        anchors=[_prefix(args.model, r["anchor"], "anchor") for r in val_rows],
        positives=[_prefix(args.model, r["positive"], "passage") for r in val_rows],
        negatives=[_prefix(args.model, r["negative"], "passage") for r in val_rows],
        name="val-crossjob",
    )

    ckpt_dir = OUT_DIR / "model"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    warmup = max(1, int(len(loader) * args.epochs * 0.1))
    model.fit(
        train_objectives=[(loader, loss)],
        evaluator=evaluator,
        epochs=int(args.epochs),
        warmup_steps=warmup,
        output_path=str(ckpt_dir),
        save_best_model=True,
    )
    print(f"embedding model -> {ckpt_dir}")


def stage_onnx(args):
    from optimum.onnxruntime import ORTModelForFeatureExtraction, ORTQuantizer
    from optimum.onnxruntime.configuration import AutoQuantizationConfig
    from transformers import AutoTokenizer

    src = Path(args.onnx_source or (OUT_DIR / "model"))
    if not src.exists():
        raise FileNotFoundError(f"Model terlatih belum ada di {src}; jalankan --stage train dulu.")
    onnx_dir = OUT_DIR / "onnx"
    onnx_dir.mkdir(parents=True, exist_ok=True)

    ort_model = ORTModelForFeatureExtraction.from_pretrained(str(src), export=True)
    tok = AutoTokenizer.from_pretrained(str(src))
    ort_model.save_pretrained(str(onnx_dir))
    tok.save_pretrained(str(onnx_dir))

    if args.quantize:
        q_dir = OUT_DIR / "onnx-int8"
        q_dir.mkdir(parents=True, exist_ok=True)
        quantizer = ORTQuantizer.from_pretrained(onnx_dir)
        qconfig = AutoQuantizationConfig.avx512_vnni(is_static=False, per_channel=False)
        quantizer.quantize(save_dir=str(q_dir), quantization_config=qconfig)
        tok.save_pretrained(str(q_dir))
        print(f"onnx int8 -> {q_dir}")

    print(f"onnx -> {onnx_dir}")


def dry_run(args):
    train_rows = load_triplets(Path(args.data), limit=args.limit)
    val_rows = load_triplets(Path(args.val))
    cross = sum(1 for r in train_rows if r.get("is_cross_job"))
    print(
        json.dumps(
            {
                "base_model": args.model,
                "train_triplets": len(train_rows),
                "train_cross_job": cross,
                "val_triplets": len(val_rows),
                "sample_anchor": _prefix(args.model, train_rows[0]["anchor"], "anchor")[:120],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["train", "onnx"], default="train")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--data", default=str(DATA_DIR / "dataset-embedding-v1-train.jsonl"))
    ap.add_argument("--val", default=str(DATA_DIR / "dataset-embedding-v1-val.jsonl"))
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--onnx-source", help="override folder model untuk export ONNX")
    ap.add_argument("--quantize", action="store_true", help="buat juga varian ONNX INT8 untuk CPU")
    ap.add_argument("--dry-run", action="store_true", help="verifikasi dataset tanpa GPU")
    args = ap.parse_args()
    if args.dry_run:
        return dry_run(args)
    {"train": stage_train, "onnx": stage_onnx}[args.stage](args)


if __name__ == "__main__":
    main()
