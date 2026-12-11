"""Facade utama kontrak schema + prompt untuk seluruh task training.

Tetap mengekspor seluruh simbol `cv.parse` (v4) serta kontrak `job.extract`,
`careers.validate`, dan `career.readiness`. Jalankan `python3 Training/schema.py`
untuk verifikasi seluruh schema, splitter, normalizer, dan grounding guard.
"""

import json

from schemas import *  # noqa: F401,F403
from schemas.career_readiness import (
    CAREER_READINESS_SCHEMA,
    career_readiness_prompt,
    verify_evidence_grounding,
)
from schemas.cv_parse import (
    SCHEMAS,
    SECTIONS,
    coerce_partial_date,
    enforce_grounding,
    is_grounded_snippet,
    normalize,
    normalize_for_grounding,
    split_cv_sections,
    to_yyyymm,
    user_prompt,
)
from schemas.job_extract import (
    CAREERS_VALIDATE_SCHEMA,
    JOB_EXTRACT_SCHEMA,
    careers_validate_prompt,
    clean_html_for_llm,
    job_extract_prompt,
)


def run_selftest():
    # 1. cv.parse v4 schemas & prompts
    for s in SECTIONS:
        json.dumps(SCHEMAS[s])
        assert SCHEMAS[s]["required"] == ["items"]
        p = user_prompt(s, "contoh teks")
        assert f"BAGIAN: {s}" in p and p.startswith("/no_think")

    # 2. Date coercions (YYYY-MM-DD worker parity + YYYY-MM helper)
    assert coerce_partial_date("February 2026") == "2026-02-01"
    assert coerce_partial_date("Mei 2022") == "2022-05-01"
    assert coerce_partial_date("2025") == "2025-01-01"
    assert coerce_partial_date("02/2026") == "2026-02-01"
    assert coerce_partial_date("Present") is None
    assert to_yyyymm("February 2026") == "2026-02"

    fixed = normalize(
        "experiences",
        {
            "items": [
                {
                    "company": "PT Contoh",
                    "title": "Engineer",
                    "start_date": "January 2024",
                    "end_date": "March 2025",
                    "is_current": True,
                    "confidence": 1.4,
                    "source_snippet": "PT Contoh Engineer January 2024",
                }
            ]
        },
    )
    assert fixed["items"][0]["start_date"] == "2024-01-01"
    assert fixed["items"][0]["end_date"] is None
    assert fixed["items"][0]["confidence"] == 1.0

    # 3. Deterministic section splitter (ADR-027)
    sample_cv = (
        "[NAMA]\nJunior Data Analyst\nJakarta | +628123456\n\n"
        "PENGALAMAN KERJA\nPTPN | Intern | Jun 2025 - Agu 2025\n- Olah data curah hujan\n\n"
        "PENDIDIKAN\n[KAMPUS] | S1 Agronomi | IPK 3.67\n\n"
        "KEAHLIAN\nPython, SQL, Excel\n\n"
        "SERTIFIKASI\nGoogle Data Analytics | Coursera | 2025\n\n"
        "PROYEK & RISET\nAnalisis Indeks Kekeringan | Researcher\n\n"
        "BAHASA\nBahasa Indonesia (Native), English (Fluent)"
    )
    split = split_cv_sections(sample_cv)
    assert split["ambiguous_blocks"] == []
    for s in SECTIONS:
        assert len(split["sections"][s]) == 1, f"section {s} kosong"
    assert "PTPN" in split["sections"]["experiences"][0]
    assert "PTPN" not in split["sections"]["educations"][0]

    # Ambiguous CV without headings -> must NOT fall back to full CV
    ambig = split_cv_sections("Teks bebas tanpa heading sama sekali yang cukup panjang.")
    assert len(ambig["ambiguous_blocks"]) == 1
    assert all(not ambig["sections"][s] for s in SECTIONS)

    # 4. Grounding & snippet parity check
    cv = (
        "Brand Manager | Beyondjersey.id | February 2026\n"
        "Field Assistant | PTPN | June 2025 | Internship\n"
        "Python (Advanced), 3 years of R\nExcel\n"
    )
    assert is_grounded_snippet("Brand Manager | Beyondjersey.id | February 2026", normalize_for_grounding(cv))
    assert not is_grounded_snippet("PT Karangan Abadi", normalize_for_grounding(cv))

    exp = enforce_grounding(
        "experiences",
        {
            "items": [
                {
                    "company": "Beyondjersey.id",
                    "title": "Brand Manager",
                    "employment_type": "full_time",
                    "confidence": 0.9,
                    "source_snippet": "Brand Manager | Beyondjersey.id | February 2026",
                },
                {
                    "company": "PTPN",
                    "title": "Field Assistant",
                    "employment_type": "internship",
                    "confidence": 0.9,
                    "source_snippet": "Field Assistant | PTPN | June 2025 | Internship",
                },
                {
                    "company": "Halusinasi Corp",
                    "title": "CEO",
                    "employment_type": "full_time",
                    "confidence": 0.9,
                    "source_snippet": "Halusinasi Corp CEO",
                },
            ]
        },
        cv,
    )
    assert len(exp["items"]) == 2
    assert exp["items"][0]["employment_type"] is None
    assert exp["items"][1]["employment_type"] == "internship"

    # 5. Job extract & careers validate
    json.dumps(JOB_EXTRACT_SCHEMA)
    json.dumps(CAREERS_VALIDATE_SCHEMA)
    cleaned = clean_html_for_llm("<html><script>bad()</script><h1>Backend Engineer</h1><a href='https://jobs.lever.co/acme'>Apply</a></html>")
    assert "bad()" not in cleaned and "Backend Engineer" in cleaned and "https://jobs.lever.co/acme" in cleaned
    assert "SUMBER_URL:" in job_extract_prompt("https://acme.com/jobs/1", cleaned)
    assert "DOMAIN_RESMI:" in careers_validate_prompt("PT Acme", "acme.com", "https://acme.com/careers", cleaned)

    # 6. Career readiness (cross-job)
    json.dumps(CAREER_READINESS_SCHEMA)
    prof = {
        "educations": [{"major": "Agronomi", "level": "S1"}],
        "projects": [{"name": "Analisis Indeks Kekeringan dengan Python"}],
        "certifications": [{"name": "Google Data Analytics"}],
        "skills": [{"name": "Python"}, {"name": "SQL"}],
    }
    assert "TARGET_ROLE: Data Analyst" in career_readiness_prompt(prof, "Data Analyst")
    assert verify_evidence_grounding(
        {"evidence": [{"source_ref": "Google Data Analytics"}]}, prof
    ) == []
    assert len(
        verify_evidence_grounding(
            {"evidence": [{"source_ref": "AWS Certified Solutions Architect"}]}, prof
        )
    ) == 1

    print("schema ok:", ", ".join(SECTIONS), "+ job_extract + careers_validate + career_readiness")


if __name__ == "__main__":
    run_selftest()
