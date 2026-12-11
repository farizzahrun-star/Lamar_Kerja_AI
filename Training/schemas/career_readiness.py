"""Kontrak schema, prompt, dan grounding untuk Task 3: Penjelasan Kesiapan Karier (Cross-Job).

Patuh pada ADR-007 dan ADR-027:
- Input hanya memakai profil terstruktur yang SUDAH di-review user (bukan CV mentah penuh).
- Sertifikasi, proyek/portofolio, pengalaman, atau skill yang didukung profil dapat
  menjadi bukti lintas bidang (cross-job); jurusan asal sendiri tidak menjadi penghalang.
- Output hanya menjelaskan bukti, gap, dan langkah persiapan — TIDAK mengubah skor
  atau ranking rules-based dan TIDAK menolak/menyembunyikan lowongan.
"""

import json
import re

CAREER_READINESS_PROMPT_VERSION = "2026-12-11.v1"

EVIDENCE_SOURCE_TYPES = (
    "experience",
    "education",
    "certification",
    "project",
    "skill",
    "language",
)
GAP_SEVERITIES = ("must", "nice")
PREP_PRIORITIES = ("high", "medium", "low")

CAREER_READINESS_SCHEMA = {
    "type": "object",
    "properties": {
        "target_role": {"type": "string", "minLength": 1, "maxLength": 120},
        "evidence": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "properties": {
                    "source_type": {"type": "string", "enum": list(EVIDENCE_SOURCE_TYPES)},
                    "source_ref": {"type": "string", "minLength": 1, "maxLength": 160},
                    "claim": {"type": "string", "minLength": 1, "maxLength": 300},
                    "relevance": {"type": "string", "minLength": 1, "maxLength": 300},
                },
                "required": ["source_type", "source_ref", "claim", "relevance"],
            },
        },
        "gaps": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "properties": {
                    "requirement": {"type": "string", "minLength": 1, "maxLength": 160},
                    "severity": {"type": "string", "enum": list(GAP_SEVERITIES)},
                    "reason": {"type": "string", "minLength": 1, "maxLength": 300},
                },
                "required": ["requirement", "severity", "reason"],
            },
        },
        "prep_steps": {
            "type": "array",
            "maxItems": 15,
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "minLength": 1, "maxLength": 300},
                    "priority": {"type": "string", "enum": list(PREP_PRIORITIES)},
                },
                "required": ["action", "priority"],
            },
        },
        "cross_job_notes": {"type": ["string", "null"], "maxLength": 400},
    },
    "required": ["target_role", "evidence", "gaps", "prep_steps", "cross_job_notes"],
}

SYS_CAREER_READINESS = (
    "[TASK: career.readiness]\n"
    "Anda menganalisis kesiapan karier kandidat terhadap satu minat jabatan tujuan "
    "berdasarkan fakta profil terstruktur yang sudah diverifikasi user.\n"
    "Aturan wajib:\n"
    "1. Hanya kutip sertifikasi, proyek, pengalaman, pendidikan, atau skill yang BENAR-BENAR ADA di JSON profil.\n"
    "2. Untuk perpindahan bidang (cross-job), nilai bukti nyata dari proyek/sertifikasi/skill relevan; "
    "jangan menolak kandidat hanya karena jurusan kuliah asal berbeda.\n"
    "3. Jika bukti belum ada, nyatakan jujur pada `gaps` dan beri langkah konkret di `prep_steps`, "
    "dengan `evidence` kosong bila memang tidak ada pendukung.\n"
    "4. Output HANYA JSON valid sesuai schema tanpa markdown atau skor numerik."
)


def career_readiness_prompt(profile: dict, target_role: str, job_requirements=None) -> str:
    schema = json.dumps(CAREER_READINESS_SCHEMA, separators=(",", ":"), ensure_ascii=False)
    payload = {
        "target_role": target_role,
        "profile": profile,
    }
    if job_requirements:
        payload["job_requirements"] = job_requirements
    return (
        "/no_think\n"
        f"TARGET_ROLE: {target_role}\n"
        f"SCHEMA: {schema}\n"
        "PROFIL_TERVERIFIKASI:\n"
        f"{json.dumps(payload, separators=(',', ':'), ensure_ascii=False)}"
    )


def _norm_tokens(text: str) -> set[str]:
    cleaned = re.sub(r"[^\w\s]", " ", str(text or "").lower())
    return {tok for tok in cleaned.split() if len(tok) >= 2}


def _collect_profile_corpus(profile: dict) -> str:
    parts = []

    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, (str, int, float)) and not isinstance(node, bool):
            parts.append(str(node))

    walk(profile)
    return " ".join(parts).lower()


def verify_evidence_grounding(output: dict, profile: dict) -> list[str]:
    """Mengembalikan daftar bukti yang `source_ref`-nya tidak ditemukan di profil."""
    corpus = _collect_profile_corpus(profile)
    corpus_tokens = _norm_tokens(corpus)
    ungrounded = []
    for i, ev in enumerate(output.get("evidence") or []):
        if not isinstance(ev, dict):
            continue
        ref = str(ev.get("source_ref") or "").strip()
        ref_lower = re.sub(r"\s+", " ", ref).lower()
        if not ref_lower:
            ungrounded.append(f"evidence[{i}]: source_ref kosong")
            continue
        if ref_lower in corpus:
            continue
        ref_tokens = _norm_tokens(ref_lower)
        overlap = len(ref_tokens & corpus_tokens) / max(1, len(ref_tokens))
        if overlap < 0.75:
            ungrounded.append(f"evidence[{i}].source_ref = {ref!r}")
    return ungrounded
