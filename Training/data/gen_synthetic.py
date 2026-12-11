"""Generator dataset sintetis v4 untuk `cv.parse` (deterministik, tanpa LLM, $0).

Selaras dengan `workers/src/sections.ts`:
- Wrapper `{"items": [...]}` per bagian.
- Setiap item menyertakan `confidence` (0..1) dan `source_snippet` verbatim dari input.
- 7 bagian: identity, experiences, educations, skills, certifications, projects, languages.
- Split per CV sumber (bukan acak antar baris): train 80 / val 10 / test 10.

    python3 Training/data/gen_synthetic.py --cvs 400 --out Training/data
"""

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas.cv_parse import (  # noqa: E402
    SECTIONS,
    SYS_CV_PARSE,
    is_grounded_snippet,
    normalize_for_grounding,
    task_name,
    user_prompt,
)

TITLES = [
    "Software Engineer",
    "Backend Engineer",
    "Frontend Developer",
    "Data Analyst",
    "QA Engineer",
    "Marketing Staff",
    "Finance Staff",
    "HR Officer",
    "Graphic Designer",
    "Operations Staff",
    "Sales Executive",
    "Customer Support",
]

MAJORS = [
    "Teknik Informatika",
    "Sistem Informasi",
    "Ilmu Komputer",
    "Manajemen",
    "Akuntansi",
    "Psikologi",
    "Desain Komunikasi Visual",
    "Teknik Industri",
    "Agronomi",
]

SKILLS = [
    "Python", "JavaScript", "TypeScript", "SQL", "Excel", "Figma", "Docker",
    "Git", "React", "Node.js", "Tableau", "Canva", "Adobe Illustrator",
    "Komunikasi", "Negosiasi", "Manajemen Proyek", "Public Speaking",
]

HEADLINES = {
    "id": {
        "fresh": ["Fresh Graduate {major}", "Lulusan Baru {major}", "Junior {title}"],
        "mid": ["{title} dengan 3 tahun pengalaman", "{title}"],
        "senior": ["Senior {title}", "{title} | 8 tahun pengalaman"],
    },
    "en": {
        "fresh": ["Fresh Graduate in {major}", "Junior {title}"],
        "mid": ["{title} with 3 years of experience", "{title}"],
        "senior": ["Senior {title}", "{title} | 8 years of experience"],
    },
}

BULLETS = {
    "id": [
        "Mengembangkan dan memelihara modul layanan internal",
        "Menangani 40+ tiket dukungan pengguna per minggu",
        "Menyusun laporan bulanan untuk manajemen",
        "Melakukan pengujian regresi sebelum rilis",
        "Meningkatkan waktu muat halaman sekitar 30%",
        "Mengoordinasikan tim lintas fungsi berisi 5 orang",
    ],
    "en": [
        "Built and maintained internal service modules",
        "Handled 40+ user support tickets per week",
        "Prepared monthly reports for management",
        "Performed regression testing before release",
        "Improved page load time by about 30%",
        "Coordinated a cross-functional team of 5 people",
    ],
}

MONTHS = {
    "id": ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}

NOW = {"id": "Sekarang", "en": "Present"}

SUMMARY = {
    "id": [
        "{title} dengan pengalaman {n} tahun di bidang operasional dan analisis data.",
        "Lulusan {major} yang fokus pada riset lapangan, dokumentasi, dan koordinasi tim.",
        "Profesional muda yang terbiasa menangani {skill1} dan {skill2} di tim lintas fungsi.",
    ],
    "en": [
        "{title} with {n} years of experience in operations and data analysis.",
        "{major} graduate focused on field research, documentation, and team coordination.",
        "Early-career professional experienced in {skill1} and {skill2} within cross-functional teams.",
    ],
}

CERT_NAMES = [
    "Google Data Analytics", "Microsoft Excel Advanced", "TOEFL ITP",
    "Digital Marketing Fundamentals", "BNSP Junior Web Developer",
    "Project Management Fundamentals", "Python for Data Science",
    "Agile Scrum Foundation",
]
CERT_ISSUERS = ["Coursera", "Google", "Microsoft", "BNSP", "[KAMPUS]", "LinkedIn Learning"]
CERT_ACHIEVEMENTS = {
    "id": [
        "Menyelesaikan 8 modul dengan nilai akhir 92",
        "Dinyatakan kompeten pada seluruh unit kompetensi",
        "Lulus dengan predikat sangat baik",
        "Meraih skor 580",
    ],
    "en": [
        "Completed 6-course specialization with distinction",
        "Passed all competency units",
        "Completed 8 modules with a final grade of 92",
        "Achieved a score of 580",
    ],
}

PROJECT_NAMES = {
    "id": [
        "Analisis Indeks Kekeringan dan Produktivitas Tanaman",
        "Evaluasi Kualitas Benih pada Tiga Lahan Percobaan",
        "Studi Pengelolaan Limbah Perkebunan",
    ],
    "en": [
        "Analysis of the Drought Index and Crop Productivity",
        "Evaluation of Seed Quality across Three Experimental Plots",
        "Assessment of Plantation Waste Management",
    ],
}
PROJECT_ROLES = ["Undergraduate Research", "Research Assistant", "Capstone Project"]
PROJECT_BULLETS = {
    "id": [
        "Memproses 40 tahun data curah hujan historis menggunakan Google Earth Engine dan RStudio",
        "Melakukan analisis statistik hubungan antara variabel iklim dan produktivitas tanaman",
        "Melakukan survei lapangan dan wawancara terstruktur dengan 20 responden",
        "Menyusun laporan akhir dan mempresentasikan temuan kepada pembimbing",
    ],
    "en": [
        "Processed 40 years of historical rainfall data using Google Earth Engine and RStudio",
        "Applied statistical analysis to assess relationships between climate variables and productivity",
        "Conducted field surveys and structured interviews with 20 respondents",
        "Prepared the final report and presented findings to the supervisor",
    ],
}
PROJECT_OUTCOMES = {
    "id": ["Publikasi di [JURNAL] (2024)", "Laporan akhir diserahkan ke [KAMPUS]"],
    "en": ["Published in [JOURNAL] (2024)", "Final report submitted to [KAMPUS]"],
}
LANG_PROFICIENCY = {
    "native": "Native",
    "fluent": "Fluent",
    "professional_working": "Professional Working Proficiency",
    "intermediate": "Intermediate",
    "basic": "Basic",
}
EMPLOYMENT = {
    "id": {
        "full_time": "Full-time",
        "part_time": "Part-time",
        "contract": "Kontrak",
        "internship": "Magang",
        "freelance": "Freelance",
    },
    "en": {
        "full_time": "Full-time",
        "part_time": "Part-time",
        "contract": "Contract",
        "internship": "Internship",
        "freelance": "Freelance",
    },
}
LEVELS = {"id": ["SMA", "D3", "S1", "S1", "S2"], "en": ["SMA", "D3", "S1", "S1", "S2"]}


def _date(rng, lang, only_year=False):
    y, m = rng.randint(2012, 2024), rng.randint(1, 12)
    return y, m, (str(y) if only_year else f"{MONTHS[lang][m - 1]} {y}")


def _clip(text: str, limit: int = 380) -> str:
    return text[:limit].strip()


def make_cv(rng, idx):
    """Return (chunks: dict[section -> teks], truth: dict[section -> {"items": [...]}])."""
    lang = rng.choices(["id", "en", "mix"], weights=[50, 20, 30])[0]
    persona = rng.choices(["fresh", "mid", "senior"], weights=[25, 40, 35])[0]
    messy = rng.random() < 0.15
    has_skills = rng.random() > 0.08
    has_edu = rng.random() > 0.08
    only_year_dates = rng.random() < 0.15
    main_lang = "id" if lang in ("id", "mix") else "en"

    title = rng.choice(TITLES)
    major = rng.choice(MAJORS)
    headline = rng.choice(HEADLINES[main_lang][persona]).format(title=title, major=major)

    # ---------- identity (selaras workers/src/sections.ts: 7 IDENTITY_FIELDS) ----------
    lines = ["CURRICULUM VITAE", "[NAMA]", headline]
    contact_line = "[KOTA]"
    has_phone = rng.random() > 0.2
    if has_phone:
        contact_line += " | [TELEPON]"
    has_linkedin = rng.random() > 0.3
    has_portfolio = rng.random() > 0.45
    if has_linkedin:
        contact_line += " | https://linkedin.com/in/[PROFIL]"
    if has_portfolio:
        contact_line += " | https://github.com/[PROFIL]"
    lines.append(contact_line)

    summary = rng.choice(SUMMARY[main_lang]).format(
        title=title,
        major=major,
        n={"fresh": 0, "mid": 3, "senior": 8}[persona],
        skill1=rng.choice(SKILLS),
        skill2=rng.choice(SKILLS),
    )
    lines += ["", "RINGKASAN PROFESIONAL" if main_lang == "id" else "PROFESSIONAL SUMMARY", summary]

    id_items = [
        {"field": "full_name", "value": "[NAMA]", "confidence": 0.98, "source_snippet": "[NAMA]"},
        {"field": "headline", "value": headline, "confidence": 0.93, "source_snippet": _clip(headline)},
        {"field": "summary", "value": summary, "confidence": 0.92, "source_snippet": _clip(summary)},
        {"field": "address", "value": "[KOTA]", "confidence": 0.90, "source_snippet": _clip(contact_line)},
    ]
    if has_phone:
        id_items.append(
            {"field": "phone", "value": "[TELEPON]", "confidence": 0.95, "source_snippet": _clip(contact_line)}
        )
    if has_linkedin:
        id_items.append(
            {
                "field": "linkedin_url",
                "value": "https://linkedin.com/in/[PROFIL]",
                "confidence": 0.95,
                "source_snippet": "https://linkedin.com/in/[PROFIL]",
            }
        )
    if has_portfolio:
        id_items.append(
            {
                "field": "portfolio_url",
                "value": "https://github.com/[PROFIL]",
                "confidence": 0.94,
                "source_snippet": "https://github.com/[PROFIL]",
            }
        )
    header = "\n".join(lines)

    # ---------- experiences ----------
    n_exp = {"fresh": rng.randint(1, 2), "mid": rng.randint(2, 3), "senior": rng.randint(3, 4)}[persona]
    exp_items, exp_lines = [], []
    year_cursor = 2024
    for k in range(n_exp):
        explicit_type = rng.random() > 0.2
        etype = (
            "internship"
            if (persona == "fresh" and k == 0)
            else rng.choice(["full_time", "full_time", "contract", "freelance", "part_time"])
        )
        sy, sm, _ = _date(rng, main_lang, only_year_dates)
        sy = min(sy, year_cursor - 1)
        s_txt = f"{sy}" if only_year_dates else f"{MONTHS[main_lang][sm - 1]} {sy}"
        current = k == 0 and rng.random() > 0.55
        if current:
            end_txt, end_val, is_current = NOW[main_lang], None, True
        else:
            ey = min(sy + rng.randint(1, 3), 2025)
            em = rng.randint(1, 12)
            end_txt = f"{ey}" if only_year_dates else f"{MONTHS[main_lang][em - 1]} {ey}"
            end_val = f"{ey}-01-01" if only_year_dates else f"{ey}-{em:02d}-01"
            is_current = False
        year_cursor = sy
        bullets = rng.sample(BULLETS[main_lang], rng.randint(2, 4))
        job_title = title if k == 0 else rng.choice(TITLES)
        if explicit_type:
            head_line = f"[PERUSAHAAN] | {job_title} | {EMPLOYMENT[main_lang][etype]} | {s_txt} - {end_txt}"
            etype_truth = etype
        else:
            head_line = f"[PERUSAHAAN] | {job_title} | {s_txt} - {end_txt}"
            etype_truth = None
        exp_lines.append(head_line)
        exp_lines.extend(f" - {b}" for b in bullets)
        exp_lines.append("")
        snippet = _clip(head_line + "\n" + f" - {bullets[0]}")
        exp_items.append(
            {
                "company": "[PERUSAHAAN]",
                "title": job_title,
                "employment_type": etype_truth,
                "start_date": f"{sy}-01-01" if only_year_dates else f"{sy}-{sm:02d}-01",
                "end_date": end_val,
                "is_current": is_current,
                "description": None,
                "points": bullets,
                "confidence": 0.78 if only_year_dates else 0.94,
                "source_snippet": snippet,
            }
        )
    exp_chunk = ("PENGALAMAN KERJA\n" if main_lang == "id" else "WORK EXPERIENCE\n") + "\n".join(exp_lines).strip()

    # ---------- educations ----------
    edu_items, edu_lines = [], []
    if has_edu:
        level = rng.choice(LEVELS[main_lang])
        sy = rng.randint(2012, 2020)
        ongoing = rng.random() < 0.08
        ey = None if ongoing else sy + {"SMA": 3, "D3": 3, "S1": 4, "S2": 2}[level]
        has_gpa = level != "SMA" and rng.random() > 0.25
        gpa = round(rng.uniform(2.9, 3.95), 2) if has_gpa else None
        year_txt = f"{sy} - {'Sekarang' if ongoing and main_lang == 'id' else ('Present' if ongoing else ey)}"
        parts = ["[KAMPUS]", f"{level} {major}"]
        if gpa is not None:
            parts.append(f"IPK {gpa}" if main_lang == "id" else f"GPA {gpa}")
        edu_line = " | ".join(parts)
        edu_lines.extend([edu_line, year_txt])
        edu_items.append(
            {
                "institution": "[KAMPUS]",
                "level": level,
                "major": major,
                "gpa": gpa,
                "start_year": sy,
                "end_year": None if ongoing else ey,
                "confidence": 0.95,
                "source_snippet": _clip(f"{edu_line}\n{year_txt}"),
            }
        )
    edu_chunk = (
        ("PENDIDIKAN\n" if main_lang == "id" else "EDUCATION\n") + "\n".join(edu_lines)
        if edu_lines
        else "PENDIDIKAN\n-"
    )

    # ---------- skills ----------
    skill_items, skill_lines = [], []
    if has_skills:
        for name in rng.sample(SKILLS, rng.randint(4, 8)):
            has_level = rng.random() > 0.4
            level = rng.choice(["beginner", "intermediate", "advanced"]) if has_level else None
            years = rng.choice([1, 2, 3, 5, None]) if rng.random() > 0.7 else None
            label = {"beginner": "Beginner", "intermediate": "Intermediate", "advanced": "Advanced"}
            meta = [label[level]] if has_level else []
            if years:
                meta.append(f"{years} thn" if main_lang == "id" else f"{years} yrs")
            line = f"{name} ({', '.join(meta)})" if meta else name
            skill_lines.append(line)
            skill_items.append(
                {
                    "name": name,
                    "level": level,
                    "years": years,
                    "confidence": 0.94,
                    "source_snippet": line,
                }
            )
    skill_chunk = (
        ("KEAHLIAN\n" if main_lang == "id" else "SKILLS\n") + "\n".join(skill_lines)
        if skill_lines
        else "KEAHLIAN\n-"
    )

    # ---------- certifications ----------
    cert_items, cert_lines = [], []
    if rng.random() > 0.35:
        for name in rng.sample(CERT_NAMES, rng.randint(1, 3)):
            cy, cm, _ = _date(rng, "en")
            issuer = rng.choice(CERT_ISSUERS)
            has_id = rng.random() > 0.5
            has_url = rng.random() > 0.5
            ach = rng.sample(CERT_ACHIEVEMENTS[main_lang], rng.randint(1, 2))
            head = f"{name} | {issuer} | {MONTHS['en'][cm - 1]} {cy}"
            if has_id:
                head += " | ID: [KREDENSIAL]"
            if has_url:
                head += " | https://verify.example/[KREDENSIAL]"
            cert_lines.append(head)
            cert_lines.extend(f" - {a}" for a in ach)
            cert_lines.append("")
            cert_items.append(
                {
                    "name": name,
                    "issuer": issuer,
                    "year": cy,
                    "credential_url": "https://verify.example/[KREDENSIAL]" if has_url else None,
                    "issue_date": f"{cy}-{cm:02d}-01",
                    "expiry_date": None,
                    "credential_id": "[KREDENSIAL]" if has_id else None,
                    "achievements": ach,
                    "confidence": 0.93,
                    "source_snippet": _clip(head + "\n" + f" - {ach[0]}"),
                }
            )
    cert_chunk = (
        ("SERTIFIKASI\n" if main_lang == "id" else "CERTIFICATIONS\n") + "\n".join(cert_lines).strip()
        if cert_lines
        else "SERTIFIKASI\n-"
    )

    # ---------- projects ----------
    proj_items, proj_lines = [], []
    if rng.random() > 0.4:
        for name in rng.sample(PROJECT_NAMES[main_lang], rng.randint(1, 2)):
            sy, sm, _ = _date(rng, "en")
            ey, em = min(sy + rng.randint(1, 2), 2025), rng.randint(1, 12)
            role = rng.choice(PROJECT_ROLES)
            bullets = rng.sample(PROJECT_BULLETS[main_lang], rng.randint(2, 4))
            outcome = rng.choice(PROJECT_OUTCOMES[main_lang])
            head = (
                f"{name} | {role} | [KAMPUS] | "
                f"{MONTHS['en'][sm - 1]} {sy} - {MONTHS['en'][em - 1]} {ey}"
            )
            proj_lines.append(head)
            proj_lines.extend(f" - {b}" for b in bullets)
            proj_lines.append(f" - {outcome}")
            proj_lines.append("")
            proj_items.append(
                {
                    "name": name,
                    "role": role,
                    "organization": "[KAMPUS]",
                    "start_date": f"{sy}-{sm:02d}-01",
                    "end_date": f"{ey}-{em:02d}-01",
                    "outcome": outcome,
                    "points": bullets,
                    "confidence": 0.92,
                    "source_snippet": _clip(head + "\n" + f" - {bullets[0]}"),
                }
            )
    proj_chunk = (
        ("PROYEK & RISET\n" if main_lang == "id" else "PROJECTS & RESEARCH\n")
        + "\n".join(proj_lines).strip()
        if proj_lines
        else "PROYEK & RISET\n-"
    )

    # ---------- languages ----------
    lang_items, lang_lines = [], []
    for name, prof in [("Bahasa Indonesia", "native"), ("English", "professional_working")]:
        seg = f"{name} ({LANG_PROFICIENCY[prof]})"
        lang_lines.append(seg)
        lang_items.append({"name": name, "proficiency": prof, "confidence": 0.96, "source_snippet": seg})
    if rng.random() > 0.7:
        seg = "Japanese (Basic)"
        lang_lines.append(seg)
        lang_items.append({"name": "Japanese", "proficiency": "basic", "confidence": 0.95, "source_snippet": seg})
    lang_chunk = ("BAHASA\n" if main_lang == "id" else "LANGUAGES\n") + ", ".join(lang_lines)

    if messy:
        exp_chunk = "Halaman 1/2\n" + exp_chunk.replace(" | ", "\t")
        for item in exp_items:
            item["source_snippet"] = item["source_snippet"].replace(" | ", "\t")
        skill_chunk = "Halaman 2/2\n" + skill_chunk.replace("\n", "  ")

    chunks = {
        "identity": header,
        "experiences": exp_chunk,
        "educations": edu_chunk,
        "skills": skill_chunk,
        "certifications": cert_chunk,
        "projects": proj_chunk,
        "languages": lang_chunk,
    }
    truth = {
        "identity": {"items": id_items},
        "experiences": {"items": exp_items},
        "educations": {"items": edu_items},
        "skills": {"items": skill_items},
        "certifications": {"items": cert_items},
        "projects": {"items": proj_items},
        "languages": {"items": lang_items},
    }
    return chunks, truth


def _audit(section: str, chunk: str, truth: dict, row_id: str):
    assert "items" in truth and isinstance(truth["items"], list), f"{row_id}: bukan format items"
    norm_chunk = normalize_for_grounding(chunk)
    for idx, item in enumerate(truth["items"]):
        snippet = item.get("source_snippet", "")
        assert is_grounded_snippet(snippet, norm_chunk), (
            f"{row_id}[{idx}]: source_snippet tidak ditemukan di chunk: {snippet!r}"
        )
        assert 0.0 <= float(item["confidence"]) <= 1.0, f"{row_id}[{idx}]: confidence invalid"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cvs", type=int, default=400)
    ap.add_argument("--seed", type=int, default=3407)
    ap.add_argument("--out", default=str(Path(__file__).parent))
    ap.add_argument("--prefix", default="dataset-cv-v4")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    ids = list(range(args.cvs))
    rng.shuffle(ids)
    n_val = max(1, args.cvs // 10)
    n_test = max(1, args.cvs // 10)
    split_of = {i: "train" for i in ids}
    for i in ids[:n_test]:
        split_of[i] = "test"
    for i in ids[n_test : n_test + n_val]:
        split_of[i] = "val"

    rows = {"train": [], "val": [], "test": []}
    for i in range(args.cvs):
        chunks, truth = make_cv(rng, i)
        for section in SECTIONS:
            chunk = chunks[section]
            rows[split_of[i]].append(
                {
                    "id": f"cv-{i:04d}-{section}",
                    "task": task_name(section),
                    "section": section,
                    "messages": [
                        {"role": "system", "content": SYS_CV_PARSE},
                        {"role": "user", "content": user_prompt(section, chunk)},
                        {
                            "role": "assistant",
                            "content": json.dumps(
                                truth[section], separators=(",", ":"), ensure_ascii=False
                            ),
                        },
                    ],
                }
            )

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for split, data in rows.items():
        path = out / f"{args.prefix}-{split}.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for row in data:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"{path} : {len(data)} baris")

    seen = {}
    for split, data in rows.items():
        for row in data:
            cv_id = row["id"].rsplit("-", 1)[0]
            assert seen.setdefault(cv_id, split) == split, f"{cv_id} bocor ke {split}"
            truth = json.loads(row["messages"][-1]["content"])
            chunk = row["messages"][1]["content"].split('"""')[1]
            _audit(row["section"], chunk, truth, row["id"])

    print(
        f"ok: {args.cvs} CV v4 terpisah per sumber, total {sum(map(len, rows.values()))} contoh"
    )


if __name__ == "__main__":
    main()
