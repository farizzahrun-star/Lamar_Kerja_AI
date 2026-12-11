"""Kontrak schema, prompt, section splitter, dan grounding untuk task `cv.parse` (v4).

Selaras dengan `workers/src/sections.ts` dan `packages/shared/src/schemas.ts`:
- Output setiap bagian dibungkus dalam `{"items": [...]}`.
- Setiap item wajib menyertakan `confidence` (0..1) dan `source_snippet` (verbatim).
- 7 bagian: `identity`, `experiences`, `educations`, `skills` (Phase 1) +
  `certifications`, `projects`, `languages` (Phase 6 / ADR-027).
- Pemisah section deterministik (`split_cv_sections`) mengisolasi teks sebelum
  inferensi tanpa fallback mengirim seluruh CV.
"""

import copy
import json
import math
import re

CV_PARSE_PROMPT_VERSION = "2026-12-11.v4"

SYS_CV_PARSE = (
    "[TASK: cv.parse]\n"
    "Anda adalah mesin ekstraksi data CV. Tugas Anda hanya menyalin informasi yang "
    "TERTULIS EKSPLISIT pada potongan bagian CV yang diberikan.\n"
    "Jangan pernah mengarang, menebak, menerjemahkan, atau menambahkan fakta di luar teks.\n"
    "Output hanya JSON valid sesuai schema `{\"items\": [...]}` tanpa markdown atau penjelasan.\n"
    "Setiap item WAJIB menyertakan `source_snippet` (kutipan persis dari teks, <= 400 karakter) "
    "dan `confidence` (angka 0 sampai 1).\n"
    "Gunakan null bila data opsional tidak tertulis. Jika tidak ada entri pada bagian ini, "
    "kembalikan `{\"items\": []}`.\n"
    "Salin nilai dan placeholder seperti [NAMA] apa adanya.\n"
    "Format tanggal `YYYY-MM-DD` atau `YYYY-MM` (bila hanya tahun gunakan `YYYY-01-01`). "
    "Jika `is_current` true, `end_date` wajib null.\n"
    "Isi `employment_type`, `level`, `years`, `gpa` HANYA bila tertulis eksplisit."
)
SYS = SYS_CV_PARSE

SECTIONS = (
    "identity",
    "experiences",
    "educations",
    "skills",
    "certifications",
    "projects",
    "languages",
)

IDENTITY_FIELDS = (
    "full_name",
    "headline",
    "summary",
    "phone",
    "address",
    "linkedin_url",
    "portfolio_url",
)

EMPLOYMENT_TYPES = (
    "full_time",
    "part_time",
    "contract",
    "internship",
    "freelance",
)

EDUCATION_LEVELS = ("SMA", "SMK", "D3", "S1", "S2", "S3")
SKILL_LEVELS = ("beginner", "intermediate", "advanced")
LANGUAGE_PROFICIENCIES = (
    "native",
    "fluent",
    "professional_working",
    "intermediate",
    "basic",
)


def _obj(props, required=None):
    return {
        "type": "object",
        "properties": props,
        "required": required if required is not None else list(props),
    }


def _items_envelope(item_schema, max_items):
    return _obj(
        {
            "items": {
                "type": "array",
                "maxItems": max_items,
                "items": item_schema,
            }
        },
        required=["items"],
    )


_CONFIDENCE = {"type": "number", "minimum": 0, "maximum": 1}
_SNIPPET = {"type": "string", "minLength": 1, "maxLength": 400}
_NULLABLE_STR = lambda max_len: {"type": ["string", "null"], "maxLength": max_len}

SCHEMAS = {
    "identity": _items_envelope(
        _obj(
            {
                "field": {"type": "string", "enum": list(IDENTITY_FIELDS)},
                "value": {"type": "string", "minLength": 1, "maxLength": 2000},
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            }
        ),
        max_items=20,
    ),
    "experiences": _items_envelope(
        _obj(
            {
                "company": {"type": "string", "minLength": 1, "maxLength": 160},
                "title": {"type": "string", "minLength": 1, "maxLength": 160},
                "employment_type": {
                    "type": ["string", "null"],
                    "enum": [*EMPLOYMENT_TYPES, None],
                },
                "start_date": _NULLABLE_STR(10),
                "end_date": _NULLABLE_STR(10),
                "is_current": {"type": "boolean"},
                "description": _NULLABLE_STR(2000),
                "points": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {"type": "string", "maxLength": 300},
                },
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            },
            required=["company", "title", "confidence", "source_snippet"],
        ),
        max_items=30,
    ),
    "educations": _items_envelope(
        _obj(
            {
                "institution": {"type": "string", "minLength": 1, "maxLength": 160},
                "level": {
                    "type": ["string", "null"],
                    "enum": [*EDUCATION_LEVELS, None],
                },
                "major": _NULLABLE_STR(160),
                "gpa": {"type": ["number", "null"], "minimum": 0, "maximum": 4},
                "start_year": {"type": ["integer", "null"], "minimum": 1940, "maximum": 2100},
                "end_year": {"type": ["integer", "null"], "minimum": 1940, "maximum": 2100},
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            },
            required=["institution", "confidence", "source_snippet"],
        ),
        max_items=20,
    ),
    "skills": _items_envelope(
        _obj(
            {
                "name": {"type": "string", "minLength": 1, "maxLength": 60},
                "level": {
                    "type": ["string", "null"],
                    "enum": [*SKILL_LEVELS, None],
                },
                "years": {"type": ["number", "null"], "minimum": 0, "maximum": 60},
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            },
            required=["name", "confidence", "source_snippet"],
        ),
        max_items=60,
    ),
    "certifications": _items_envelope(
        _obj(
            {
                "name": {"type": "string", "minLength": 1, "maxLength": 160},
                "issuer": _NULLABLE_STR(160),
                "year": {"type": ["integer", "null"], "minimum": 1950, "maximum": 2100},
                "credential_url": _NULLABLE_STR(500),
                "issue_date": _NULLABLE_STR(10),
                "expiry_date": _NULLABLE_STR(10),
                "credential_id": _NULLABLE_STR(120),
                "achievements": {
                    "type": "array",
                    "maxItems": 10,
                    "items": {"type": "string", "maxLength": 300},
                },
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            },
            required=["name", "confidence", "source_snippet"],
        ),
        max_items=30,
    ),
    "projects": _items_envelope(
        _obj(
            {
                "name": {"type": "string", "minLength": 1, "maxLength": 200},
                "role": _NULLABLE_STR(160),
                "organization": _NULLABLE_STR(160),
                "start_date": _NULLABLE_STR(10),
                "end_date": _NULLABLE_STR(10),
                "outcome": _NULLABLE_STR(300),
                "points": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {"type": "string", "maxLength": 300},
                },
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            },
            required=["name", "confidence", "source_snippet"],
        ),
        max_items=20,
    ),
    "languages": _items_envelope(
        _obj(
            {
                "name": {"type": "string", "minLength": 1, "maxLength": 60},
                "proficiency": {
                    "type": ["string", "null"],
                    "enum": [*LANGUAGE_PROFICIENCIES, None],
                },
                "confidence": _CONFIDENCE,
                "source_snippet": _SNIPPET,
            },
            required=["name", "confidence", "source_snippet"],
        ),
        max_items=20,
    ),
}

SECTION_INSTRUCTIONS = {
    "identity": (
        "Ekstrak field identitas: full_name, headline, summary, phone, address, "
        "linkedin_url, portfolio_url. Maksimal 1 item per field. Lewati field "
        "yang tidak tertulis; jangan isi string kosong."
    ),
    "experiences": (
        "Ekstrak setiap pengalaman kerja/magang/freelance. start_date & end_date "
        "pakai YYYY-MM-DD atau YYYY-MM. is_current true hanya jika tertulis sekarang/present."
    ),
    "educations": (
        "Ekstrak riwayat pendidikan: institution, level (SMA/SMK/D3/S1/S2/S3), "
        "major, gpa (0-4), start_year, end_year."
    ),
    "skills": (
        "Ekstrak semua skill teknis, tools, dan soft skill yang tertulis eksplisit "
        "(bahasa asing masuk ke `languages`, bukan `skills`). Jangan mengarang level atau years."
    ),
    "certifications": (
        "Ekstrak sertifikasi/pelatihan: name, issuer (tanpa awalan 'by '), year, "
        "credential_url, issue_date, expiry_date, credential_id, achievements."
    ),
    "projects": (
        "Ekstrak proyek, riset, skripsi/tesis, atau publikasi: name, role, "
        "organization, start_date, end_date, outcome, points."
    ),
    "languages": (
        "Ekstrak kemampuan bahasa: name dan proficiency "
        "(native/fluent/professional_working/intermediate/basic)."
    ),
}


def user_prompt(section: str, chunk: str) -> str:
    schema = json.dumps(SCHEMAS[section], separators=(",", ":"), ensure_ascii=False)
    return (
        "/no_think\n"
        f"BAGIAN: {section}\n"
        f"INSTRUKSI: {SECTION_INSTRUCTIONS[section]}\n"
        f"SCHEMA: {schema}\n"
        'TEKS CV:\n"""\n'
        f"{chunk.strip()}\n"
        '"""'
    )


def task_name(section: str) -> str:
    return f"cv_extract_{section}"


# ------------------------------------------------ deterministic section splitter

_HEADING_PATTERNS = {
    "identity": (
        r"ringkasan(?:\s+profesional)?",
        r"profil(?:\s+singkat)?",
        r"tentang\s+saya",
        r"professional\s+summary",
        r"summary",
        r"about(?:\s+me)?",
        r"career\s+objective",
        r"objective",
        r"contact(?:\s+information)?",
        r"kontak",
        r"data\s+diri",
    ),
    "experiences": (
        r"pengalaman(?:\s+kerja|\s+profesional|\s+organisasi)?",
        r"(?:work|professional|relevant)\s+experience(?:s)?",
        r"experience(?:s)?",
        r"employment(?:\s+history)?",
        r"riwayat\s+pekerjaan",
        r"magang\s*(?:&|dan)?\s*kerja",
    ),
    "educations": (
        r"pendidikan(?:\s+formal)?",
        r"riwayat\s+pendidikan",
        r"education(?:al)?(?:\s+background)?",
        r"academic(?:\s+background)?",
    ),
    "skills": (
        r"keahlian(?:\s+teknis)?",
        r"keterampilan",
        r"kemampuan",
        r"kompetensi",
        r"(?:technical\s+|core\s+|hard\s+|soft\s+)?skills?",
        r"tools?(?:\s*(?:&|dan)\s*technologies)?",
        r"tech\s+stack",
    ),
    "certifications": (
        r"sertifikasi(?:\s*(?:&|dan)\s*pelatihan)?",
        r"pelatihan(?:\s*(?:&|dan)\s*sertifikasi)?",
        r"lisensi(?:\s*(?:&|dan)\s*sertifikasi)?",
        r"certifications?(?:\s*(?:&|and)\s*(?:licenses|training))?",
        r"licenses?(?:\s*(?:&|and)\s*certifications?)?",
        r"courses?(?:\s*(?:&|and)\s*certifications?)?",
    ),
    "projects": (
        r"proyek(?:\s*(?:&|dan)\s*riset)?",
        r"riset(?:\s*(?:&|dan)\s*publikasi)?",
        r"publikasi",
        r"portofolio",
        r"projects?(?:\s*(?:&|and)\s*research)?",
        r"research(?:\s*(?:&|and)\s*publications?)?",
        r"publications?",
    ),
    "languages": (
        r"bahasa(?:\s+asing)?",
        r"kemampuan\s+bahasa",
        r"languages?",
    ),
}

_COMPILED_HEADINGS = [
    (
        section,
        re.compile(
            r"^\s*(?:[-*#•]+\s*)?(?:"
            + "|".join(patterns)
            + r")\s*:?\s*$",
            flags=re.IGNORECASE,
        ),
    )
    for section, patterns in _HEADING_PATTERNS.items()
]


def _match_heading(line: str):
    cleaned = re.sub(r"[\s:|\-_=]+$", "", line.strip())
    if not cleaned or len(cleaned) > 60:
        return None
    for section, pat in _COMPILED_HEADINGS:
        if pat.match(cleaned):
            return section
    return None


def _split_long_chunk(text: str, max_chars: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    chunks = []
    paragraphs = re.split(r"\n{2,}", text)
    current = []
    current_len = 0

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(para) > max_chars:
            if current:
                chunks.append("\n\n".join(current))
                current = []
                current_len = 0
            lines = para.splitlines()
            buf = []
            buf_len = 0
            for ln in lines:
                if buf and buf_len + len(ln) + 1 > max_chars:
                    chunks.append("\n".join(buf))
                    buf = [ln]
                    buf_len = len(ln)
                else:
                    buf.append(ln)
                    buf_len += len(ln) + 1
            if buf:
                chunks.append("\n".join(buf))
            continue

        if current and current_len + len(para) + 2 > max_chars:
            chunks.append("\n\n".join(current))
            current = [para]
            current_len = len(para)
        else:
            current.append(para)
            current_len += len(para) + 2

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def split_cv_sections(cv_text: str, max_chars: int = 8000) -> dict:
    """Memisahkan teks CV secara deterministik per bagian (ADR-027).

    Mengembalikan dict:
      - `sections`: {section -> list[str]} (hanya teks bagian tersebut)
      - `ambiguous_blocks`: list[str] untuk teks yang tidak dapat dipetakan
        dengan yakin (ditandai review manual, TIDAK fallback kirim CV penuh).
    """
    sections = {s: [] for s in SECTIONS}
    ambiguous_blocks = []

    lines = cv_text.splitlines()
    current_section = None
    preface_lines = []
    buckets = {s: [] for s in SECTIONS}
    found_any_heading = False

    for raw_line in lines:
        matched = _match_heading(raw_line)
        if matched is not None:
            found_any_heading = True
            current_section = matched
            buckets[current_section].append(raw_line.strip())
            continue

        if current_section is None:
            preface_lines.append(raw_line)
        else:
            buckets[current_section].append(raw_line)

    preface_text = "\n".join(preface_lines).strip()
    if preface_text:
        if found_any_heading:
            # Header awal CV sebelum heading pertama merupakan blok identitas.
            buckets["identity"] = [preface_text, "", *buckets["identity"]]
        else:
            # Tidak ada heading yang dikenali sama sekali: tandai untuk review manual
            # tanpa mengirim CV penuh ke seluruh section (ADR-027).
            ambiguous_blocks.append(preface_text)

    for section in SECTIONS:
        joined = "\n".join(buckets[section]).strip()
        if joined:
            sections[section] = _split_long_chunk(joined, max_chars=max_chars)

    return {
        "sections": sections,
        "ambiguous_blocks": ambiguous_blocks,
    }


# ------------------------------------------------ normalizer & grounding
MONTHS = {
    "januari": 1, "january": 1, "jan": 1,
    "februari": 2, "february": 2, "feb": 2,
    "maret": 3, "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6,
    "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "agu": 8, "agt": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11,
    "desember": 12, "december": 12, "des": 12, "dec": 12,
}
NOW_WORDS = {"present", "sekarang", "saat ini", "current", "now", "ongoing"}
DATE_FIELDS = ("start_date", "end_date", "issue_date", "expiry_date")


def coerce_partial_date(value):
    """Setara `coercePartialDate` di `workers/src/sections.ts`: YYYY-MM-DD."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace(".", "")
    if not text or text in NOW_WORDS:
        return None

    iso = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", text)
    if iso:
        year = int(iso.group(1))
        month = int(iso.group(2)) if iso.group(2) else 1
        day = int(iso.group(3)) if iso.group(3) else 1
        if 1940 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year}-{month:02d}-{day:02d}"
        return None

    m_word = re.fullmatch(r"([a-z]+)\s+(\d{4})", text)
    if m_word:
        month = MONTHS.get(m_word.group(1))
        year = int(m_word.group(2))
        if month and 1940 <= year <= 2100:
            return f"{year}-{month:02d}-01"

    m_num = re.fullmatch(r"(\d{1,2})[/-](\d{4})", text)
    if m_num:
        month = int(m_num.group(1))
        year = int(m_num.group(2))
        if 1 <= month <= 12 and 1940 <= year <= 2100:
            return f"{year}-{month:02d}-01"

    return None


def to_yyyymm(value):
    """'February 2026' / '2025' / '2026-02-01' -> 'YYYY-MM'."""
    if not isinstance(value, str):
        return value
    s = value.strip().lower().replace(".", "")
    if s in NOW_WORDS:
        return None
    iso = coerce_partial_date(s)
    if iso:
        return iso[:7]
    return value


def normalize_for_grounding(text: str) -> str:
    """Setara `normalizeForGrounding` di `workers/src/sections.ts`."""
    return (
        text.lower()
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .strip()
        if not text
        else re.sub(
            r"\s+",
            " ",
            text.lower()
            .replace("\u201c", '"')
            .replace("\u201d", '"')
            .replace("\u2018", "'")
            .replace("\u2019", "'"),
        ).strip()
    )


def is_grounded_snippet(snippet: str, normalized_cv_text: str, min_ratio: float = 0.6) -> bool:
    """Setara `isGroundedSnippet` di `workers/src/sections.ts`."""
    if not isinstance(snippet, str):
        return False
    normalized_snippet = normalize_for_grounding(snippet)
    if not normalized_snippet:
        return False
    if normalized_snippet in normalized_cv_text:
        return True

    words = normalized_snippet.split(" ")
    if len(words) < 4:
        return False
    take = max(4, math.ceil(len(words) * min_ratio))
    candidate = " ".join(words[:take])
    return candidate in normalized_cv_text


def normalize(section: str, obj: dict) -> dict:
    """Perbaikan deterministik output model format `{"items": [...]}`."""
    obj = copy.deepcopy(obj)
    items = obj.get("items") if isinstance(obj, dict) else None
    if not isinstance(items, list):
        return obj
    for item in items:
        if not isinstance(item, dict):
            continue
        if "confidence" in item and isinstance(item["confidence"], (int, float)):
            c = float(item["confidence"])
            item["confidence"] = min(1.0, max(0.0, round(c, 2))) if math.isfinite(c) else 0.0
        for field in DATE_FIELDS:
            if field in item and item[field] is not None:
                item[field] = coerce_partial_date(item[field])
        if isinstance(item.get("issuer"), str):
            item["issuer"] = re.sub(
                r"^(by|issued by)\s+", "", item["issuer"], flags=re.I
            ).strip()
        if item.get("is_current"):
            item["end_date"] = None
    return obj


EMPLOYMENT_WORDS = {
    "full-time", "full time", "part-time", "part time", "contract", "kontrak",
    "internship", "intern", "magang", "freelance", "freelancer",
}
LEVEL_WORDS = ("beginner", "intermediate", "advanced", "expert", "pemula", "mahir", "lanjutan")
DURATION_WORDS = ("tahun", "years", "year", "yrs", "thn")


def _near(lines, needle):
    n = re.sub(r"\s+", " ", str(needle or "")).strip().lower()
    for line in lines:
        if n and n in line:
            return line
    return ""


def _around(cv_text, needle, span=150):
    n = re.sub(r"\s+", " ", str(needle or "")).strip().lower()
    hay = re.sub(r"\s+", " ", cv_text).lower()
    i = hay.find(n)
    return hay[i : i + len(n) + span] if i >= 0 else ""


def enforce_grounding(section: str, obj: dict, cv_text: str) -> dict:
    """Filter saran tanpa snippet valid + hapus metadata yang tidak tertulis di CV."""
    obj = copy.deepcopy(obj)
    items = obj.get("items") if isinstance(obj, dict) else None
    if not isinstance(items, list):
        return obj

    norm_cv = normalize_for_grounding(cv_text)
    lines = [re.sub(r"\s+", " ", ln).strip().lower() for ln in cv_text.splitlines() if ln.strip()]
    kept = []

    for item in items:
        if not isinstance(item, dict):
            continue
        snippet = item.get("source_snippet", "")
        if not is_grounded_snippet(snippet, norm_cv):
            continue

        if section == "experiences" and item.get("employment_type"):
            snippet_ctx = (
                str(item.get("source_snippet") or "").lower()
                + " "
                + _near(lines, item.get("company"))
            )
            if not any(word in snippet_ctx for word in EMPLOYMENT_WORDS):
                item["employment_type"] = None
        elif section == "skills":
            snippet_ctx = _near(lines, item.get("name"))
            if item.get("level") and not any(word in snippet_ctx for word in LEVEL_WORDS):
                item["level"] = None
            if item.get("years") is not None and not any(
                word in snippet_ctx for word in DURATION_WORDS
            ):
                item["years"] = None

        kept.append(item)

    obj["items"] = kept
    return obj
