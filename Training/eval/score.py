"""Harness evaluasi `cv.parse` v4: field-level P/R/F1, schema validity, snippet grounding.

    # 1. jalankan model pada test set (Ollama lokal, CPU)
    python3 Training/eval/score.py predict --ref Training/data/dataset-cv-v4-test.jsonl \
        --model qwen3:4b --out Training/results/preds-v4.jsonl

    # 2. hitung metrik
    python3 Training/eval/score.py score --ref Training/data/dataset-cv-v4-test.jsonl \
        --pred Training/results/preds-v4.jsonl --out Training/results/2026-12-11-baseline.json

    # 3. selftest + oracle check
    python3 Training/eval/score.py --selftest
"""

import argparse
import json
import math
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas.cv_parse import (  # noqa: E402
    SCHEMAS,
    SECTIONS,
    enforce_grounding,
    is_grounded_snippet,
    normalize,
    normalize_for_grounding,
    split_cv_sections,
)

SYNONYM_GROUPS = [
    ("javascript", {"js", "javascript"}),
    ("typescript", {"ts", "typescript"}),
    ("node.js", {"node", "nodejs", "node.js"}),
    ("react", {"react", "reactjs"}),
    ("postgresql", {"postgres", "postgresql"}),
    ("excel", {"excel"}),
    ("gpa", {"gpa", "ipk"}),
]
CANON = {alias: canon for canon, aliases in SYNONYM_GROUPS for alias in aliases}
FUZZY_FIELDS = {"company", "institution"}
NUMERIC_FIELDS = {"gpa", "years", "start_year", "end_year", "year"}
META_KEYS = {"confidence", "source_snippet"}


def norm(value):
    s = str(value).lower().strip()
    s = re.sub(r"[^\w\[\]\s./#+-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-/#+")
    return " ".join(CANON.get(tok, tok) for tok in s.split())


def token_overlap(a, b):
    ta, tb = set(norm(a).split()), set(norm(b).split())
    return len(ta & tb) / max(1, len(tb))


def months(date_str):
    m = re.match(r"(\d{4})-(\d{2})", str(date_str))
    return int(m.group(1)) * 12 + int(m.group(2)) if m else None


def flatten(section, obj):
    """JSON v4 `{"items": [...]}` -> {path: value}. Metadata confidence/snippet dipisah."""
    out = {}
    if not isinstance(obj, dict) or not isinstance(obj.get("items"), list):
        return out
    items = obj["items"]

    if section == "identity":
        for item in items:
            if not isinstance(item, dict):
                continue
            field = item.get("field")
            val = item.get("value")
            if field and val not in (None, "", []):
                out[f"identity.{field}"] = val
        return out

    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        for k, v in item.items():
            if k in META_KEYS:
                continue
            if isinstance(v, list) and all(isinstance(x, str) for x in v):
                for j, text in enumerate(v):
                    out[f"{section}[{i}].{k}[{j}]"] = text
            elif k == "is_current":
                out[f"{section}[{i}].is_current"] = bool(v)
            elif v not in (None, "", []):
                out[f"{section}[{i}].{k}"] = v
    return out


def same(field, pred, truth):
    name = field.rsplit(".", 1)[-1].split("[")[0]
    if name in NUMERIC_FIELDS:
        try:
            return abs(float(pred) - float(truth)) <= (0.05 if name == "gpa" else 0)
        except (TypeError, ValueError):
            return False
    if name == "is_current":
        return bool(pred) == bool(truth)
    if name in ("start_date", "end_date", "issue_date", "expiry_date"):
        a, b = months(pred), months(truth)
        if a is None or b is None:
            return norm(pred) == norm(truth)
        return abs(a - b) <= (1 if name in ("end_date", "expiry_date") else 0)
    if name in FUZZY_FIELDS:
        return token_overlap(pred, truth) >= 0.85
    return norm(pred) == norm(truth)


def valid_section(section, obj):
    if not isinstance(obj, dict) or not isinstance(obj.get("items"), list):
        return False
    for item in obj["items"]:
        if not isinstance(item, dict):
            return False
        if "source_snippet" not in item or "confidence" not in item:
            return False
        if section == "identity" and ("field" not in item or "value" not in item):
            return False
    return True


def cv_text(user_content):
    return user_content.split('"""')[1] if '"""' in user_content else user_content


def score(ref_path, pred_path, out_path=None):
    ref = {}
    with open(ref_path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            raw_cv = cv_text(row["messages"][1]["content"])
            ref[row["id"]] = {
                "section": row["section"],
                "truth": json.loads(row["messages"][-1]["content"]),
                "cv": norm(raw_cv),
                "cv_ground": normalize_for_grounding(raw_cv),
            }

    agg = {
        s: {"pred": 0, "truth": 0, "hit": 0, "hall": 0, "n": 0, "valid": 0, "snip_ok": 0, "items": 0}
        for s in SECTIONS
    }
    latencies = []
    with open(pred_path, encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            if p["id"] not in ref:
                continue
            item = ref[p["id"]]
            s = item["section"]
            a = agg[s]
            a["n"] += 1
            if p.get("latency_ms"):
                latencies.append(p["latency_ms"])
            obj = p.get("parsed")
            if not valid_section(s, obj):
                continue
            a["valid"] += 1

            for entry in obj["items"]:
                a["items"] += 1
                if is_grounded_snippet(entry.get("source_snippet", ""), item["cv_ground"]):
                    a["snip_ok"] += 1

            pred = flatten(s, obj)
            truth = flatten(s, item["truth"])
            a["pred"] += len(pred)
            a["truth"] += len(truth)
            for field, value in pred.items():
                if field in truth and same(field, value, truth[field]):
                    a["hit"] += 1
                elif norm(value) not in item["cv"]:
                    a["hall"] += 1

    total = {"pred": 0, "truth": 0, "hit": 0, "hall": 0, "n": 0, "valid": 0, "snip_ok": 0, "items": 0}
    report = {"per_section": {}}
    for s, a in agg.items():
        for k in total:
            total[k] += a[k]
        p = a["hit"] / a["pred"] if a["pred"] else 0.0
        r = a["hit"] / a["truth"] if a["truth"] else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        report["per_section"][s] = {
            "n": a["n"],
            "schema_validity": round(a["valid"] / a["n"], 4) if a["n"] else 0.0,
            "precision": round(p, 4),
            "recall": round(r, 4),
            "f1": round(f1, 4),
            "hallucination_rate": round(a["hall"] / a["pred"], 4) if a["pred"] else 0.0,
            "omission_rate": round(1 - r, 4),
            "snippet_grounding_rate": round(a["snip_ok"] / a["items"], 4) if a["items"] else 1.0,
        }

    p = total["hit"] / total["pred"] if total["pred"] else 0.0
    r = total["hit"] / total["truth"] if total["truth"] else 0.0
    latencies.sort()
    report["overall"] = {
        "n": total["n"],
        "schema_validity": round(total["valid"] / total["n"], 4) if total["n"] else 0.0,
        "precision": round(p, 4),
        "recall": round(r, 4),
        "field_f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
        "hallucination_rate": round(total["hall"] / total["pred"], 4) if total["pred"] else 0.0,
        "omission_rate": round(1 - r, 4),
        "snippet_grounding_rate": round(total["snip_ok"] / total["items"], 4) if total["items"] else 1.0,
        "latency_p50_ms": latencies[len(latencies) // 2] if latencies else None,
        "latency_p95_ms": latencies[min(len(latencies) - 1, math.ceil(len(latencies) * 0.95) - 1)]
        if latencies
        else None,
    }
    report["gates"] = {
        "field_f1>=0.82": report["overall"]["field_f1"] >= 0.82,
        "hallucination<=0.02": report["overall"]["hallucination_rate"] <= 0.02,
        "schema_validity>=0.98": report["overall"]["schema_validity"] >= 0.98,
        "omission<=0.15": report["overall"]["omission_rate"] <= 0.15,
        "snippet_grounding>=0.98": report["overall"]["snippet_grounding_rate"] >= 0.98,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def predict(ref_path, model, out_path, host):
    rows = [json.loads(line) for line in open(ref_path, encoding="utf-8")]
    out = []
    for i, row in enumerate(rows, 1):
        section = row["section"]
        payload = {
            "model": model,
            "think": False,
            "stream": False,
            "format": SCHEMAS[section],
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1024, "top_p": 0.9},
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
            raw = body["message"]["content"]
            cv_raw = cv_text(row["messages"][1]["content"])
            parsed = normalize(section, json.loads(raw))
            parsed = enforce_grounding(section, parsed, cv_raw)
        except Exception as exc:  # noqa: BLE001
            raw, parsed = f"{type(exc).__name__}: {exc}", None
        out.append({
            "id": row["id"],
            "section": section,
            "raw": raw,
            "parsed": parsed,
            "latency_ms": int((time.time() - started) * 1000),
        })
        print(f"[{i}/{len(rows)}] {row['id']} {'ok' if parsed else 'FAIL'}", flush=True)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(
        "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out), encoding="utf-8"
    )
    print(f"prediksi -> {out_path}")


def selftest():
    assert norm("  Software  Engineer. ") == "software engineer"
    assert norm("js") == norm("JavaScript") == "javascript"
    assert same("experiences[0].company", "[PERUSAHAAN] Teknologi", "[PERUSAHAAN] teknologi")
    assert same("experiences[0].start_date", "2022-03-01", "2022-03-01")
    assert not same("experiences[0].start_date", "2022-02-01", "2022-03-01")
    assert same("experiences[0].end_date", "2023-02-01", "2023-03-01")
    assert same("skills[0].name", "js", "javascript")
    assert same("educations[0].gpa", 3.6, 3.62)

    id_flat = flatten(
        "identity",
        {
            "items": [
                {"field": "full_name", "value": "[NAMA]", "confidence": 0.98, "source_snippet": "[NAMA]"},
                {"field": "address", "value": "[KOTA]", "confidence": 0.9, "source_snippet": "[KOTA]"},
            ]
        },
    )
    assert id_flat == {"identity.full_name": "[NAMA]", "identity.address": "[KOTA]"}

    exp_flat = flatten(
        "experiences",
        {
            "items": [
                {
                    "company": "X",
                    "title": "Y",
                    "employment_type": None,
                    "start_date": "2022-01-01",
                    "end_date": None,
                    "is_current": True,
                    "points": ["a", "b"],
                    "confidence": 0.9,
                    "source_snippet": "X Y",
                }
            ]
        },
    )
    assert set(exp_flat) == {
        "experiences[0].company",
        "experiences[0].title",
        "experiences[0].start_date",
        "experiences[0].is_current",
        "experiences[0].points[0]",
        "experiences[0].points[1]",
    }
    assert flatten("skills", {"items": []}) == {}

    # Isolasi section splitter pada CV panjang
    long_cv = "[NAMA]\n\nPENGALAMAN KERJA\n" + "\n".join(
        f"PT {i} | Engineer | Jan 2020 - Feb 2021" for i in range(60)
    ) + "\n\nSERTIFIKASI\nGoogle Data Analytics | Coursera | 2025"
    split = split_cv_sections(long_cv, max_chars=700)
    assert len(split["sections"]["experiences"]) >= 2
    assert len(split["sections"]["certifications"]) == 1
    assert "Google Data Analytics" in split["sections"]["certifications"][0]
    assert "Google Data Analytics" not in "".join(split["sections"]["experiences"])

    # Oracle test pada dataset-cv-v4-test.jsonl jika tersedia
    test_file = Path(__file__).resolve().parents[1] / "data" / "dataset-cv-v4-test.jsonl"
    if test_file.exists():
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            oracle_pred = Path(tmp) / "oracle.jsonl"
            lines = []
            for raw in test_file.read_text(encoding="utf-8").splitlines():
                row = json.loads(raw)
                lines.append(
                    json.dumps(
                        {
                            "id": row["id"],
                            "section": row["section"],
                            "parsed": json.loads(row["messages"][-1]["content"]),
                            "latency_ms": 100,
                        }
                    )
                )
            oracle_pred.write_text("\n".join(lines), encoding="utf-8")
            rep = score(str(test_file), str(oracle_pred))
            assert rep["overall"]["field_f1"] == 1.0, rep["overall"]
            assert rep["overall"]["hallucination_rate"] == 0.0
            assert rep["overall"]["snippet_grounding_rate"] == 1.0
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
