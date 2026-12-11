# Todolist Training AI (Multi-Task Qwen3-4B & Embedding ONNX)

Target:
1. **Multi-Task QLoRA `Qwen3-4B`** di **Google Colab (GPU T4 gratis)** → 1 model GGUF `Q4_K_M` (`lamar-all:q4`) untuk `mem_limit: 5g` Ollama VM, dievaluasi di **CPU lokal**:
   - `cv.parse` (v4, 7 bagian, wrapper `{"items": [...]}`, `confidence`, `source_snippet`, isolasi section ADR-027).
   - `job.extract` & `careers.validate` (ekstraksi HTML lowongan publik → `RawScrapedJob` & validasi halaman careers resmi PT/instansi, ADR-023 & ADR-028).
   - `career.readiness` (Task 3 analisis bukti, gap, dan langkah persiapan lintas bidang / *cross-job*, ADR-027).
2. **Embedding ONNX (`intfloat/multilingual-e5-small` / `bge-m3`)** untuk *semantic & cross-job retrieval* di CPU.

Acuan: [docs/ai-training.md](../docs/ai-training.md), [docs/evaluation.md](../docs/evaluation.md).

## Status Komponen Training (`Training/`)

| Komponen | File | Status |
|---|---|---|
| Kontrak terpusat (`cv_parse` v4 + `job_extract` + `career_readiness`) | `schemas/` & `schema.py` | ✅ Selftest lulus (semua kontrak + section splitter) |
| Generator CV v4 (7 bagian, `items` + `source_snippet` + `confidence`) | `data/gen_synthetic.py` | ✅ 2800 contoh v4 (400 CV, split 80/10/10) |
| Generator Job Extract & Careers Validate v1 | `data/gen_job_extract.py` | ✅ 640 contoh v1 (split per domain org, anti-injection) |
| Generator Career Readiness (cross-job) & Embedding Triplets | `data/gen_career_readiness.py` | ✅ 300 profil career v1 + 300 embedding triplets v1 |
| Harness Evaluasi CV v4 + section splitter | `eval/score.py` & `eval/try_cv.py` | ✅ Selftest + oracle F1=1.0 lulus |
| Harness Evaluasi Job Extract & Careers Validate | `eval/eval_job_extract.py` | ✅ Selftest + oracle gate lulus |
| Harness Evaluasi Career Readiness (cross-job) | `eval/eval_career_readiness.py` | ✅ Selftest + 0 fabricated evidence lulus |
| Harness Evaluasi Embedding (CPU / ONNX) | `eval/eval_embedding.py` | ✅ Selftest (`MRR@10`, `Recall@5`, `cross_job_acc`) lulus |
| Trainer Multi-Task QLoRA Colab (`--task all` atau single) | `train_colab.py` | ✅ Dry-run terverifikasi, **siap Colab smoke run** |
| Trainer Embedding + Export ONNX Colab | `train_embedding_colab.py` | ✅ Dry-run terverifikasi, **siap Colab smoke run** |
| Baseline penuh CPU (`qwen3:4b` & embedding dasar) | `results/` | ⬜ **Wajib dijalankan sebelum training penuh** |
| Training & Export di Colab (`lamar-all:q4` + ONNX) | `outputs/` | ⬜ Belum dijalankan |

> Sesuai ADR-017 & `docs/ai-training.md`: jalankan baseline pada seluruh eval set (`*-test.jsonl`) terlebih dahulu sebelum training penuh di Colab.

## Handoff Integrasi Runtime Aplikasi (Phase 6 & Phase 7 — di luar scope edit saat ini)

Perubahan runtime TypeScript/SQL berikut diperlukan agar aplikasi memakai seluruh kemampuan model hasil training di atas:

1. **`workers/src/prompts.ts` & `workers/src/sections.ts` (Phase 6 M6.2):**
   - Porting logika `split_cv_sections()` ke TypeScript agar setiap panggilan Ollama hanya menerima teks bagiannya (bukan CV penuh 12.000 karakter) dan teks ambigu masuk review manual tanpa fallback.
   - Tambahkan dukungan 3 bagian baru (`certifications`, `projects`, `languages`), field `skills.years`, dan opsi parsing `certifications` (`year`, `credential_url`).
2. **`migrations/` (Phase 6/7):**
   - Perluas enum `parse_section` (`certifications`, `projects`, `languages`), tambahkan tabel `projects`, serta jenis consent terpisah untuk `career_readiness` (ADR-027) dan tabel target organisasi careers (ADR-028).
3. **`apps/runner/` & `packages/matching/` (Phase 3 & 7):**
   - Tambahkan fallback `job.extract` / `careers.validate` untuk halaman careers PT/instansi yang tidak punya adapter deterministik.
   - Integrasikan `packages/matching` (rules engine 40/25/15/10/10 + semantic embedding ONNX + Task 3 `career.readiness`).

## Langkah 0 — Ukur Baseline Penuh di CPU Lokal

Pastikan Ollama berjalan dan `qwen3:4b` tersedia:

```bash
# 1. CV parsing v4 (280 baris test)
python3 Training/eval/score.py predict --ref Training/data/dataset-cv-v4-test.jsonl --model qwen3:4b --out Training/results/pred-cv-v4-base.jsonl
python3 Training/eval/score.py score --ref Training/data/dataset-cv-v4-test.jsonl --pred Training/results/pred-cv-v4-base.jsonl --out Training/results/baseline-cv-v4.json

# 2. Job extract & careers validate (80 baris test)
python3 Training/eval/eval_job_extract.py predict --ref Training/data/dataset-job-v1-test.jsonl --model qwen3:4b --out Training/results/pred-job-v1-base.jsonl
python3 Training/eval/eval_job_extract.py score --ref Training/data/dataset-job-v1-test.jsonl --pred Training/results/pred-job-v1-base.jsonl --out Training/results/baseline-job-v1.json

# 3. Career readiness cross-job (30 baris test)
python3 Training/eval/eval_career_readiness.py predict --ref Training/data/dataset-career-v1-test.jsonl --model qwen3:4b --out Training/results/pred-career-v1-base.jsonl
python3 Training/eval/eval_career_readiness.py score --ref Training/data/dataset-career-v1-test.jsonl --pred Training/results/pred-career-v1-base.jsonl --out Training/results/baseline-career-v1.json

# 4. Baseline embedding (tanpa fine-tune)
python3 Training/eval/eval_embedding.py eval --ref Training/data/dataset-embedding-v1-test.jsonl --model intfloat/multilingual-e5-small --e5-prefix --out Training/results/baseline-embedding-v1.json
```

## Langkah 1 — Smoke Run di Google Colab (GPU T4)

Push branch `dev/training` terlebih dahulu dari lokal, lalu jalankan di Google Colab:

```python
!git clone -b dev/training https://github.com/farizzahrun-star/Lamar_Kerja_AI.git
%cd Lamar_Kerja_AI
!pip install -q unsloth sentence-transformers "optimum[onnxruntime]"

# Smoke test Qwen3-4B Multi-Task (30 contoh, 1 epoch)
!python Training/train_colab.py --task all --stage train --limit 30 --epochs 1

# Smoke test Embedding (60 triplet, 1 epoch)
!python Training/train_embedding_colab.py --stage train --limit 60 --epochs 1
```

- [ ] Verifikasi VRAM < 14 GB dan `eval_loss` turun.
- [ ] Simpan checkpoint ke Google Drive agar aman jika sesi Colab terputus.

## Langkah 2 — Training Penuh & Export (Colab)

Jalankan hanya jika baseline Langkah 0 gagal memenuhi gate:

- [ ] `!python Training/train_colab.py --task all --stage train`
- [ ] `!python Training/train_colab.py --task all --stage export`
- [ ] `!python Training/train_colab.py --task all --stage gguf` → unduh `qwen3-4b-lamar-all.Q4_K_M.gguf` + `Modelfile`
- [ ] `!python Training/train_embedding_colab.py --stage train --epochs 3`
- [ ] `!python Training/train_embedding_colab.py --stage onnx --quantize` → unduh folder `Training/outputs/embedding/onnx-int8`

## Langkah 3 — Evaluasi Challenger di CPU Lokal

- [ ] Daftarkan GGUF di Ollama: `ollama create lamar-all:q4 -f Modelfile`
- [ ] Jalankan ulang seluruh script evaluasi Langkah 0 menggunakan `--model lamar-all:q4` dan model ONNX terlatih.
- [ ] Promosikan menjadi champion hanya jika semua gate lulus tanpa regresi lintas task.
