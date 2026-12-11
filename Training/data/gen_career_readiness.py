"""Generator dataset sintetis untuk pencocokan CV & cross-job (Task 3 + Embedding).

Menghasilkan dua set file (split 80/10/10 berdasarkan `profile_id`):
1. `dataset-career-v1-{train,val,test}.jsonl` -> Task 3 `career.readiness` untuk Qwen3-4B.
   Menilai bukti nyata (proyek, sertifikasi, pengalaman, skill), gap, dan langkah
   persiapan lintas bidang tanpa menolak jurusan asal dan tanpa mengarang fakta.
2. `dataset-embedding-v1-{train,val,test}.jsonl` -> Triplet `(anchor, positive, negative)`
   untuk fine-tuning model embedding (`bge-m3` / `multilingual-e5-small`).

    python3 Training/data/gen_career_readiness.py --profiles 300 --out Training/data
"""

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas.career_readiness import (  # noqa: E402
    SYS_CAREER_READINESS,
    career_readiness_prompt,
    verify_evidence_grounding,
)

SCENARIOS = [
    {
        "domain": "agri_to_data",
        "is_cross_job": True,
        "major": "Agronomi",
        "target_role": "Data Analyst",
        "req_skills": ["SQL", "Python", "Data Visualization", "Statistical Analysis"],
        "good_projects": ["Analisis Indeks Kekeringan dengan Python dan RStudio"],
        "good_certs": ["Google Data Analytics"],
        "good_skills": ["Python", "SQL", "Excel", "Tableau"],
        "pos_job": "Data Analyst: mengolah data historis menggunakan SQL, Python, dan dashboard Tableau/Excel untuk insight bisnis.",
        "neg_job": "Senior iOS Mobile Engineer: membangun aplikasi native SwiftUI, CoreData, dan Objective-C.",
    },
    {
        "domain": "agri_to_ai",
        "is_cross_job": True,
        "major": "Teknologi Pertanian",
        "target_role": "AI Engineer",
        "req_skills": ["Python", "Machine Learning", "LLM Fine-tuning", "API Deployment"],
        "good_projects": ["Klasifikasi Penyakit Daun dengan PyTorch", "Pipeline Ekstraksi Dokumen dengan Qwen3"],
        "good_certs": ["DeepLearning.AI Machine Learning Specialization"],
        "good_skills": ["Python", "PyTorch", "Docker", "SQL"],
        "pos_job": "AI Engineer: mengembangkan pipeline LLM, fine-tuning model Qwen, dan evaluasi ekstraksi terstruktur.",
        "neg_job": "Tax Accounting Supervisor: menyusun SPT tahunan PPh badan, audit pajak, dan rekonsiliasi fiskal.",
    },
    {
        "domain": "accounting_to_ops",
        "is_cross_job": True,
        "major": "Akuntansi",
        "target_role": "Product Operations Analyst",
        "req_skills": ["SQL", "Process Mapping", "Stakeholder Coordination", "Reporting"],
        "good_projects": ["Otomasi Rekonsiliasi Laporan Operasional Mingguan"],
        "good_certs": ["SQL for Business Analysts"],
        "good_skills": ["Excel", "SQL", "Google Sheets"],
        "pos_job": "Product Operations Analyst: memantau metrik operasional harian dengan SQL dan menyusun SOP lintas tim.",
        "neg_job": "Embedded Firmware Engineer: pemrograman C/C++ mikrokontroler RTOS dan desain PCB.",
    },
    {
        "domain": "cs_to_backend",
        "is_cross_job": False,
        "major": "Teknik Informatika",
        "target_role": "Backend Engineer",
        "req_skills": ["TypeScript", "PostgreSQL", "REST API", "Docker"],
        "good_projects": ["API Antrean Lamaran Kerja dengan PostgreSQL dan Docker"],
        "good_certs": ["AWS Cloud Practitioner"],
        "good_skills": ["TypeScript", "Node.js", "PostgreSQL", "Docker"],
        "pos_job": "Backend Engineer: merancang REST API Node.js/TypeScript, skema PostgreSQL, dan worker queue.",
        "neg_job": "Agronomy Field Extension Officer: pendampingan budidaya kelapa sawit dan pemupukan lahan.",
    },
]


def build_sample(rng, idx: int):
    sc = SCENARIOS[idx % len(SCENARIOS)]
    # 30% kandidat belum punya bukti pendukung pada bidang tujuan (gap jujur)
    has_evidence = rng.random() > 0.30

    skills = rng.sample(sc["good_skills"], rng.randint(2, len(sc["good_skills"]))) if has_evidence else ["Microsoft Word", "Komunikasi"]
    certs = [rng.choice(sc["good_certs"])] if (has_evidence and rng.random() > 0.25) else []
    projects = [rng.choice(sc["good_projects"])] if (has_evidence and rng.random() > 0.2) else []
    exp_title = "Research Assistant" if sc["is_cross_job"] else "Junior Software Engineer"

    profile = {
        "headline": f"Lulusan {sc['major']}" if sc["is_cross_job"] else sc["target_role"],
        "educations": [{"level": "S1", "major": sc["major"], "institution": "[KAMPUS]"}],
        "experiences": [
            {
                "company": "[PERUSAHAAN]",
                "title": exp_title,
                "points": [
                    f"Menggunakan {skills[0]} untuk menyusun laporan rutin tim"
                    if has_evidence
                    else "Menangani administrasi dokumentasi harian"
                ],
            }
        ],
        "skills": [{"name": s} for s in skills],
        "certifications": [{"name": c} for c in certs],
        "projects": [{"name": p} for p in projects],
    }

    evidence = []
    if has_evidence:
        for c in certs:
            evidence.append(
                {
                    "source_type": "certification",
                    "source_ref": c,
                    "claim": f"Memiliki sertifikasi {c}",
                    "relevance": f"Mendukung kompetensi langsung untuk peran {sc['target_role']}.",
                }
            )
        for p in projects:
            evidence.append(
                {
                    "source_type": "project",
                    "source_ref": p,
                    "claim": f"Mengerjakan proyek {p}",
                    "relevance": f"Menunjukkan praktik teknis relevan untuk {sc['target_role']}.",
                }
            )
        for s in skills[:2]:
            evidence.append(
                {
                    "source_type": "skill",
                    "source_ref": s,
                    "claim": f"Menguasai skill {s}",
                    "relevance": f"Dibutuhkan dalam pekerjaan sehari-hari {sc['target_role']}.",
                }
            )

    missing = [r for r in sc["req_skills"] if r.lower() not in " ".join(skills + projects + certs).lower()]
    gaps = [
        {
            "requirement": req,
            "severity": "must",
            "reason": f"Belum terlihat bukti tertulis untuk {req} pada profil terverifikasi.",
        }
        for req in (missing[:3] if missing else [sc["req_skills"][-1]])
    ]

    prep_steps = [
        {
            "action": f"Buat proyek portofolio ringkas yang mendemonstrasikan {gaps[0]['requirement']}.",
            "priority": "high",
        },
        {
            "action": f"Tambahkan hasil terukur dari pengalaman relevan ke ringkasan profil {sc['target_role']}.",
            "priority": "medium",
        },
    ]

    cross_notes = (
        f"Latar belakang {sc['major']} tetap dapat beralih ke {sc['target_role']} berdasarkan bukti proyek/sertifikasi."
        if sc["is_cross_job"]
        else None
    )

    truth = {
        "target_role": sc["target_role"],
        "evidence": evidence,
        "gaps": gaps,
        "prep_steps": prep_steps,
        "cross_job_notes": cross_notes,
    }

    assert verify_evidence_grounding(truth, profile) == []

    career_row = {
        "id": f"career-{idx:04d}",
        "task": "career_readiness",
        "profile_id": f"prof-{idx:04d}",
        "is_cross_job": sc["is_cross_job"],
        "messages": [
            {"role": "system", "content": SYS_CAREER_READINESS},
            {"role": "user", "content": career_readiness_prompt(profile, sc["target_role"], sc["req_skills"])},
            {"role": "assistant", "content": json.dumps(truth, separators=(",", ":"), ensure_ascii=False)},
        ],
    }

    anchor = (
        f"Pendidikan: S1 {sc['major']}. Pengalaman: {exp_title}. "
        f"Skill: {', '.join(skills)}. Proyek: {', '.join(projects) or '-'}. "
        f"Sertifikasi: {', '.join(certs) or '-'}."
    )
    if has_evidence:
        emb_pos, emb_neg, emb_cross = sc["pos_job"], sc["neg_job"], sc["is_cross_job"]
    else:
        # Kandidat tanpa bukti teknis: jadikan role target sebagai hard negative
        emb_pos = (
            "Operations & Documentation Staff: mengelola administrasi dokumentasi harian, "
            "koordinasi tim, dan Microsoft Word/Office."
        )
        emb_neg = sc["pos_job"]
        emb_cross = False

    emb_row = {
        "id": f"emb-{idx:04d}",
        "profile_id": f"prof-{idx:04d}",
        "domain": sc["domain"],
        "is_cross_job": emb_cross,
        "has_evidence": has_evidence,
        "anchor": anchor,
        "positive": emb_pos,
        "negative": emb_neg,
    }
    return career_row, emb_row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", type=int, default=300)
    ap.add_argument("--seed", type=int, default=3407)
    ap.add_argument("--out", default=str(Path(__file__).parent))
    args = ap.parse_args()

    rng = random.Random(args.seed)
    ids = list(range(args.profiles))
    rng.shuffle(ids)
    n_val = max(1, args.profiles // 10)
    n_test = max(1, args.profiles // 10)
    split_of = {i: "train" for i in ids}
    for i in ids[:n_test]:
        split_of[i] = "test"
    for i in ids[n_test : n_test + n_val]:
        split_of[i] = "val"

    career_rows = {"train": [], "val": [], "test": []}
    emb_rows = {"train": [], "val": [], "test": []}

    for i in range(args.profiles):
        c_row, e_row = build_sample(rng, i)
        sp = split_of[i]
        career_rows[sp].append(c_row)
        emb_rows[sp].append(e_row)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    for prefix, bucket in [("dataset-career-v1", career_rows), ("dataset-embedding-v1", emb_rows)]:
        for split, data in bucket.items():
            path = out / f"{prefix}-{split}.jsonl"
            with path.open("w", encoding="utf-8") as f:
                for row in data:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{path} : {len(data)} baris")

    print(f"ok: {args.profiles} profil career_readiness + embedding triplets")


if __name__ == "__main__":
    main()
