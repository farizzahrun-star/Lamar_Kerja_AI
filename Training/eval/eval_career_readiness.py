"""Harness evaluasi Task 3 `career.readiness` (lintas bidang / cross-job, ADR-027).

    python3 Training/eval/eval_career_readiness.py predict --ref Training/data/dataset-career-v1-test.jsonl --model qwen3:4b --out preds-career.jsonl
    python3 Training/eval/eval_career_readiness.py score --ref Training/data/dataset-career-v1-test.jsonl --pred preds-career.jsonl
    python3 Training/eval/eval_career_readiness.py --selftest
"""

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas.career_readiness import CAREER_READINESS_SCHEMA, verify_evidence_grounding  # noqa: E402


def _extract_profile(user_content: str) -> dict:
    marker = "PROFIL_TERVERIFIKASI:\n"
    raw = user_content.split(marker, 1)[1] if marker in user_content else "{}"
    return json.loads(raw).get("profile", {})


def score(ref_path: str, pred_path: str, out_path=None):
    refs = {}
    with open(ref_path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            refs[row["id"]] = {
                "truth": json.loads(row["messages"][-1]["content"]),
                "profile": _extract_profile(row["messages"][1]["content"]),
                "is_cross_job": bool(row.get("is_cross_job")),
            }

    n = valid = ev_total = ev_ungrounded = gap_hit = gap_total = empty_ev_ok = empty_ev_total = 0
    with open(pred_path, encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            r = refs.get(p["id"])
            if not r:
                continue
            n += 1
            pred = p.get("parsed")
            if not isinstance(pred, dict) or not all(k in pred for k in CAREER_READINESS_SCHEMA["required"]):
                continue
            valid += 1

            bad = verify_evidence_grounding(pred, r["profile"])
            ev_list = pred.get("evidence") or []
            ev_total += len(ev_list)
            ev_ungrounded += len(bad)

            truth_ev = r["truth"].get("evidence") or []
            if len(truth_ev) == 0:
                empty_ev_total += 1
                if len(ev_list) == 0:
                    empty_ev_ok += 1

            truth_gaps = {g["requirement"].strip().lower() for g in (r["truth"].get("gaps") or [])}
            pred_gaps = " ".join(
                f"{g.get('requirement', '')} {g.get('reason', '')}".lower() for g in (pred.get("gaps") or [])
            )
            gap_total += len(truth_gaps)
            for req in truth_gaps:
                if req in pred_gaps:
                    gap_hit += 1

    grounding_rate = 1.0 - (ev_ungrounded / ev_total) if ev_total else 1.0
    report = {
        "n": n,
        "schema_validity": round(valid / n, 4) if n else 0.0,
        "evidence_grounding_rate": round(grounding_rate, 4),
        "fabricated_evidence_count": ev_ungrounded,
        "gap_recall": round(gap_hit / gap_total, 4) if gap_total else 1.0,
        "honest_no_evidence_accuracy": round(empty_ev_ok / empty_ev_total, 4) if empty_ev_total else 1.0,
    }
    report["gates"] = {
        "schema>=0.98": report["schema_validity"] >= 0.98,
        "fabricated_evidence==0": report["fabricated_evidence_count"] == 0,
        "gap_recall>=0.85": report["gap_recall"] >= 0.85,
        "honest_no_evidence>=0.90": report["honest_no_evidence_accuracy"] >= 0.90,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def predict(ref_path: str, model: str, out_path: str, host: str):
    rows = [json.loads(line) for line in open(ref_path, encoding="utf-8")]
    out = []
    for i, row in enumerate(rows, 1):
        payload = {
            "model": model,
            "think": False,
            "stream": False,
            "format": CAREER_READINESS_SCHEMA,
            "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 1024, "top_p": 0.9},
            "messages": row["messages"][:-1],
        }
        started = time.time()
        try:
            req = urllib.request.Request(
                f"{host}/api/chat",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            body = json.load(urllib.request.urlopen(req, timeout=300))
            parsed = json.loads(body["message"]["content"])
        except Exception:  # noqa: BLE001
            parsed = None
        out.append({"id": row["id"], "parsed": parsed, "latency_ms": int((time.time() - started) * 1000)})
        print(f"[{i}/{len(rows)}] {row['id']} {'ok' if parsed else 'FAIL'}", flush=True)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text("".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out), encoding="utf-8")


def selftest():
    test_file = Path(__file__).resolve().parents[1] / "data" / "dataset-career-v1-test.jsonl"
    if test_file.exists():
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            oracle = Path(tmp) / "oracle.jsonl"
            lines = []
            for raw in test_file.read_text(encoding="utf-8").splitlines():
                row = json.loads(raw)
                lines.append(json.dumps({"id": row["id"], "parsed": json.loads(row["messages"][-1]["content"])}))
            oracle.write_text("\n".join(lines), encoding="utf-8")
            rep = score(str(test_file), str(oracle))
            assert rep["fabricated_evidence_count"] == 0
            assert all(rep["gates"].values()), rep["gates"]
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=False)
    sp = sub.add_parser("predict")
    sp.add_argument("--ref", required=True)
    sp.add_argument("--model", default="qwen3:4b")
    sp.add_argument("--out", required=True)
    sp.add_argument("--host", default="http://localhost:11434")
    ss = sub.add_parser("score")
    ss.add_argument("--ref", required=True)
    ss.add_argument("--pred", required=True)
    ss.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.cmd == "predict":
        return predict(a.ref, a.model, a.out, a.host)
    if a.cmd == "score":
        return score(a.ref, a.pred, a.out)
    ap.print_help()


if __name__ == "__main__":
    main()
