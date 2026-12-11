"""Tes cepat CV sendiri (v4 + isolasi per section ADR-027).

    python3 Training/eval/try_cv.py ~/Documents/cv-saya.pdf --model qwen3:4b

Memisahkan teks CV dengan `split_cv_sections()` sebelum memanggil Ollama agar
tiap panggilan hanya menerima teks bagiannya dan teks tanpa batas bagian yang
jelas ditandai ke review manual (tanpa fallback mengirim CV penuh).
"""

import argparse
import json
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from schemas.cv_parse import (  # noqa: E402
    SCHEMAS,
    SECTIONS,
    SYS_CV_PARSE,
    enforce_grounding,
    is_grounded_snippet,
    normalize,
    normalize_for_grounding,
    split_cv_sections,
    user_prompt,
)
from score import flatten, norm  # noqa: E402

DATE_FIELDS = ("start_date", "end_date", "issue_date", "expiry_date")
TEXT_NAMES = {
    "full_name", "headline", "address", "company", "title", "institution", "major",
    "name", "points", "issuer", "achievements", "role", "organization", "outcome",
}
MIN_CHARS = 50


def from_pdf(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        sys.exit("pypdf belum ada. Jalankan: python3 -m pip install --user pypdf")
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def from_docx(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)


def extract(path):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return from_pdf(path)
    if suffix == ".docx":
        return from_docx(path)
    if suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="ignore")
    sys.exit(f"format {suffix} belum didukung. Simpan CV sebagai PDF, DOCX, atau TXT.")


def ask(host, model, section, chunk):
    payload = {
        "model": model,
        "think": False,
        "stream": False,
        "format": SCHEMAS[section],
        "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1024, "top_p": 0.9},
        "messages": [
            {"role": "system", "content": SYS_CV_PARSE},
            {"role": "user", "content": user_prompt(section, chunk)},
        ],
    }
    req = urllib.request.Request(
        f"{host}/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    body = json.load(urllib.request.urlopen(req, timeout=600))
    return body["message"]["content"]


def format_issues(section, parsed):
    out = []
    for i, item in enumerate(parsed.get("items") or []):
        if not isinstance(item, dict):
            continue
        for field in DATE_FIELDS:
            value = item.get(field)
            if isinstance(value, str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                out.append(f"{section}[{i}].{field} bukan YYYY-MM-DD: {value!r}")
        if item.get("is_current") and item.get("end_date"):
            out.append(f"{section}[{i}] is_current true tapi end_date terisi")
    return out


def ungrounded(section, parsed, chunk_text):
    haystack = norm(chunk_text)
    ground_hay = normalize_for_grounding(chunk_text)
    out = []
    for i, item in enumerate(parsed.get("items") or []):
        if not is_grounded_snippet(item.get("source_snippet", ""), ground_hay):
            out.append(f"{section}[{i}].source_snippet tidak ditemukan di chunk")
    for path, value in flatten(section, parsed).items():
        name = path.rsplit(".", 1)[-1].split("[")[0]
        if name in TEXT_NAMES and isinstance(value, str) and norm(value) not in haystack:
            out.append(f"{path} = {value!r}")
    return out


def run(path, model, host, out_path):
    raw = extract(path)
    cv_text = re.sub(r"[ \t]+", " ", raw).strip()
    if len(cv_text) < MIN_CHARS:
        sys.exit(
            f"teks CV cuma {len(cv_text)} karakter -> status skipped (kemungkinan PDF scan)."
        )

    split = split_cv_sections(cv_text)
    report = {
        "file": str(path),
        "model": model,
        "chars": len(cv_text),
        "ambiguous_blocks": len(split["ambiguous_blocks"]),
        "sections": {},
    }
    print(f"{path.name}: {len(cv_text)} karakter, model {model}")
    if split["ambiguous_blocks"]:
        print(f"PERHATIAN: {len(split['ambiguous_blocks'])} blok teks tanpa heading jelas -> ditandai review manual.")
    print(f"\n{'bagian':<15} {'chunks':>6} {'field':>5} {'ungrounded':>10} {'detik':>6}")
    print("-" * 48)

    for section in SECTIONS:
        chunks = split["sections"][section]
        if not chunks:
            print(f"{section:<15} {0:>6} {0:>5} {0:>10} {0.0:>6}")
            report["sections"][section] = {"parsed": {"items": []}, "ungrounded": [], "format_issues": [], "latency_s": 0.0}
            continue

        started = time.time()
        combined_items = []
        bad = []
        issues = []
        try:
            for chunk in chunks:
                parsed = normalize(section, json.loads(ask(host, model, section, chunk)))
                parsed = enforce_grounding(section, parsed, chunk)
                bad.extend(ungrounded(section, parsed, chunk))
                issues.extend(format_issues(section, parsed))
                combined_items.extend(parsed.get("items") or [])
        except Exception as exc:  # noqa: BLE001
            print(f"{section:<15} FAIL: {type(exc).__name__}: {exc}")
            report["sections"][section] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

        merged = {"items": combined_items}
        seconds = round(time.time() - started, 1)
        fields = len(flatten(section, merged))
        print(f"{section:<15} {len(chunks):>6} {fields:>5} {len(bad):>10} {seconds:>6}")
        report["sections"][section] = {
            "parsed": merged,
            "ungrounded": bad,
            "format_issues": issues,
            "latency_s": seconds,
        }
        for item in issues:
            print(f"  ~ {item}")
        for item in bad:
            print(f"  ! {item}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nhasil -> {out_path}")


def selftest():
    cv = "PENGALAMAN KERJA\n[PERUSAHAAN] | Software Engineer | 2022 - Sekarang\n - Menulis API"
    ok = {
        "items": [
            {
                "company": "[PERUSAHAAN]",
                "title": "Software Engineer",
                "employment_type": None,
                "start_date": "2022-01-01",
                "end_date": None,
                "is_current": True,
                "points": ["Menulis API"],
                "confidence": 0.95,
                "source_snippet": "[PERUSAHAAN] | Software Engineer | 2022 - Sekarang",
            }
        ]
    }
    assert ungrounded("experiences", ok, cv) == []
    bad = json.loads(json.dumps(ok))
    bad["items"][0]["company"] = "PT Karangan Abadi"
    bad["items"][0]["points"].append("Memimpin 50 orang")
    u = ungrounded("experiences", bad, cv)
    assert "experiences[0].company = 'PT Karangan Abadi'" in u
    assert "experiences[0].points[1] = 'Memimpin 50 orang'" in u
    assert format_issues(
        "experiences",
        {"items": [{"start_date": "Feb 2026", "end_date": "2026-10-01", "is_current": True}]},
    ) == [
        "experiences[0].start_date bukan YYYY-MM-DD: 'Feb 2026'",
        "experiences[0] is_current true tapi end_date terisi",
    ]
    guarded = enforce_grounding(
        "experiences",
        {
            "items": [
                {
                    "company": "[PERUSAHAAN]",
                    "title": "Software Engineer",
                    "employment_type": "full_time",
                    "confidence": 0.9,
                    "source_snippet": "[PERUSAHAAN] | Software Engineer | 2022 - Sekarang",
                }
            ]
        },
        cv,
    )
    assert guarded["items"][0]["employment_type"] is None
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cv", nargs="?", help="path CV (.pdf/.docx/.txt)")
    ap.add_argument("--model", default="qwen3:4b")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--out", help="default: Training/results/try-<namafile>.json")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.cv:
        ap.error("path CV wajib diisi (atau pakai --selftest)")
    path = Path(a.cv).expanduser()
    if not path.exists():
        sys.exit(f"file tidak ada: {path}")
    out = Path(a.out) if a.out else HERE.parent / "results" / f"try-{path.stem}.json"
    run(path, a.model, a.host, out)


if __name__ == "__main__":
    main()
