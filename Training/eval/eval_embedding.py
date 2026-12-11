"""Harness evaluasi model Embedding untuk pencocokan CV & cross-job retrieval.

Mendukung:
- Evaluasi model HuggingFace / SentenceTransformer atau ONNX di CPU.
- Mode `--selftest` dengan encoder bag-of-tokens deterministik (tanpa dependensi GPU/internet)
  untuk memverifikasi metrik `MRR@10`, `Recall@5`, `nDCG@10`, dan `triplet_accuracy`.

    python3 Training/eval/eval_embedding.py eval --ref Training/data/dataset-embedding-v1-test.jsonl --model intfloat/multilingual-e5-small
    python3 Training/eval/eval_embedding.py --selftest
"""

import argparse
import json
import math
import re
import time
from collections import Counter
from pathlib import Path


def _cosine(v1: list[float], v2: list[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    return dot / (n1 * n2) if n1 and n2 else 0.0


def _encode_bow(texts: list[str], vocab: dict[str, int]) -> list[list[float]]:
    vecs = []
    for txt in texts:
        counts = Counter(re.findall(r"[a-z0-9.+#-]+", txt.lower()))
        v = [0.0] * len(vocab)
        for tok, c in counts.items():
            if tok in vocab:
                v[vocab[tok]] = float(c)
        vecs.append(v)
    return vecs


def evaluate_triplets(rows: list[dict], encoder_fn, out_path=None) -> dict:
    anchors = [r["anchor"] for r in rows]
    positives = [r["positive"] for r in rows]
    negatives = [r["negative"] for r in rows]

    # Pool kandidat unik untuk retrieval ranking (MRR@10, Recall@5, nDCG@10)
    corpus = list(dict.fromkeys(positives + negatives))
    corpus_idx = {txt: i for i, txt in enumerate(corpus)}

    t0 = time.time()
    anc_vecs = encoder_fn(anchors)
    lat_ms = (time.time() - t0) * 1000 / max(1, len(anchors))
    cor_vecs = encoder_fn(corpus)

    triplet_hit = cross_total = cross_hit = 0
    mrr_sum = recall5_sum = ndcg10_sum = 0.0

    for i, r in enumerate(rows):
        avec = anc_vecs[i]
        pos_i = corpus_idx[r["positive"]]
        neg_i = corpus_idx[r["negative"]]
        sims = [_cosine(avec, cvec) for cvec in cor_vecs]

        if sims[pos_i] > sims[neg_i]:
            triplet_hit += 1
        if r.get("is_cross_job"):
            cross_total += 1
            if sims[pos_i] > sims[neg_i]:
                cross_hit += 1

        ranked = sorted(range(len(corpus)), key=lambda idx: sims[idx], reverse=True)
        rank = ranked.index(pos_i) + 1
        if rank <= 10:
            mrr_sum += 1.0 / rank
            ndcg10_sum += 1.0 / math.log2(rank + 1)
        if rank <= 5:
            recall5_sum += 1.0

    n = len(rows)
    report = {
        "n": n,
        "triplet_accuracy": round(triplet_hit / n, 4) if n else 0.0,
        "cross_job_triplet_accuracy": round(cross_hit / cross_total, 4) if cross_total else 1.0,
        "mrr@10": round(mrr_sum / n, 4) if n else 0.0,
        "recall@5": round(recall5_sum / n, 4) if n else 0.0,
        "ndcg@10": round(ndcg10_sum / n, 4) if n else 0.0,
        "avg_query_ms": round(lat_ms, 2),
        "gates": {
            "triplet_acc>=0.90": (triplet_hit / n if n else 0.0) >= 0.90,
            "cross_job_acc>=0.85": (cross_hit / cross_total if cross_total else 1.0) >= 0.85,
            "mrr@10>=0.75": (mrr_sum / n if n else 0.0) >= 0.75,
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def run_eval(ref_path: str, model_name: str, is_e5: bool, out_path=None):
    from sentence_transformers import SentenceTransformer

    rows = [json.loads(ln) for ln in open(ref_path, encoding="utf-8")]
    model = SentenceTransformer(model_name, device="cpu")

    def encode(texts: list[str]):
        prefixed = [f"query: {t}" if is_e5 else t for t in texts]
        return model.encode(prefixed, normalize_embeddings=True).tolist()

    return evaluate_triplets(rows, encode, out_path=out_path)


def selftest():
    # 1. Uji deterministik perhitungan metrik retrieval & triplet
    unit_rows = [
        {
            "id": "u1",
            "is_cross_job": True,
            "anchor": "Agronomi Python SQL Google Data Analytics",
            "positive": "Data Analyst SQL Python Tableau",
            "negative": "iOS SwiftUI CoreData",
        },
        {
            "id": "u2",
            "is_cross_job": False,
            "anchor": "Informatika TypeScript PostgreSQL Docker",
            "positive": "Backend Engineer TypeScript PostgreSQL",
            "negative": "Agronomy Kelapa Sawit",
        },
    ]
    tokens = sorted(
        {
            tok
            for r in unit_rows
            for field in ("anchor", "positive", "negative")
            for tok in re.findall(r"[a-z0-9.+#-]+", r[field].lower())
        }
    )
    vocab = {tok: i for i, tok in enumerate(tokens)}
    unit_rep = evaluate_triplets(unit_rows, lambda texts: _encode_bow(texts, vocab))
    assert unit_rep["triplet_accuracy"] == 1.0, unit_rep
    assert unit_rep["mrr@10"] == 1.0, unit_rep

    # 2. Uji eksekusi pada dataset-embedding-v1-test.jsonl (sanity check BoW)
    test_file = Path(__file__).resolve().parents[1] / "data" / "dataset-embedding-v1-test.jsonl"
    if test_file.exists():
        rows = [json.loads(ln) for ln in test_file.read_text(encoding="utf-8").splitlines()]
        all_tokens = sorted(
            {
                tok
                for r in rows
                for field in ("anchor", "positive", "negative")
                for tok in re.findall(r"[a-z0-9.+#-]+", r[field].lower())
            }
        )
        all_vocab = {tok: i for i, tok in enumerate(all_tokens)}
        rep = evaluate_triplets(rows, lambda texts: _encode_bow(texts, all_vocab))
        assert rep["triplet_accuracy"] >= 0.85, rep
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=False)
    se = sub.add_parser("eval")
    se.add_argument("--ref", required=True)
    se.add_argument("--model", default="intfloat/multilingual-e5-small")
    se.add_argument("--e5-prefix", action="store_true")
    se.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.cmd == "eval":
        return run_eval(a.ref, a.model, a.e5_prefix, a.out)
    ap.print_help()


if __name__ == "__main__":
    main()
