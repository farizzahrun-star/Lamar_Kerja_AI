# Lamar Kerja AI

Aplikasi web untuk membantu teman dan komunitas kecil yang diundang menemukan
pekerjaan serta menyiapkan lamaran secara aman dan terkendali: mengumpulkan
lowongan publik (scraping guest di Local Runner),
mencocokkan profil kandidat, menyiapkan draft CV, cover letter, dan jawaban form,
serta mengirimkan lamaran via email (Gmail API) atau portal apply (Playwright di
Local Runner).

Sistem dikelola tim internal 2 orang (target awal ~10 pengguna dalam 3 bulan),
tanpa biaya infrastruktur ($0), berjalan di Oracle Always Free VM (4 OCPU / 24 GB RAM)
+ laptop tim, dan **data CV kandidat tidak pernah dikirim ke penyedia AI komersial**.

## Prinsip Utama

1. **Manusia adalah otoritas akhir.** Tidak ada lamaran yang dikirim tanpa
   persetujuan pengguna. Default `PORTAL_AUTO_SUBMIT=false`. Hasil parsing CV
   hanya berupa saran yang wajib di-review.
2. **Template-first, rules-first, AI-last.** Sistem berjalan 100% tanpa LLM.
   AI internal (Ollama CPU-only `qwen3:4b`) saat ini dipakai untuk parsing CV
   (memerlukan persetujuan eksplisit); variasi teks lamaran direncanakan.
3. **Data kandidat tidak keluar ke pihak ketiga.** Tidak ada API key AI
   komersial. Kredensial akun platform (LinkedIn, Glints, dll.) **tidak pernah
   disimpan di server**.
4. **Scraping guest bertanggung jawab.** Berjalan di Local Runner (IP
   residensial tim), maks 10 lowongan/platform/hari, jeda acak 20-45 detik,
   berhenti jika ada login wall/CAPTCHA.
5. **Audit log lengkap.** Setiap aksi scraping, draft, persetujuan, dan
   pengiriman dicatat secara transparan.

**Arah pengembangan:** sistem akan menemukan halaman careers resmi PT/instansi
sebagai sumber lowongan tambahan, membaca teks CV yang benar-benar dipisah per
bagian, dan memberi penjelasan kesiapan untuk bidang yang diminati. Analisis
karier oleh LLM bersifat opsional dengan persetujuan tersendiri; skor lowongan
tetap dihitung dengan aturan yang dapat dijelaskan. Fitur-fitur ini belum
diimplementasikan.

## Alur Kerja 4 Tahap

```text
+-------------------------------------------------------------+
| Tahap 1: Pengumpulan Lowongan                               |
| Local Runner (Playwright guest) -> maks 10 lowongan/platform|
| + Sumber manual (URL, teks, CSV)                            |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
| Tahap 2: Pemilihan & Review oleh Pengguna                   |
| Matching rules-based (skor 0-100) -> Pengguna memilih       |
| lowongan yang ingin dilamar (maks 10/hari)                  |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
| Tahap 3: Pembuatan Draft & Persiapan Berkas                 |
| Template CV PDF + Cover letter (template / LLM lokal)       |
| + Jawaban form dari portal_answers -> Review & Approve      |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
| Tahap 4: Pengiriman Lamaran                                 |
| - Jalur A (Email): Worker kirim via Gmail API               |
| - Jalur B (Portal): Local Runner isi form (berhenti         |
|   sebelum Submit secara default)                            |
+-------------------------------------------------------------+
```

Detail lengkap alur ada di [docs/workflow.md](docs/workflow.md).

## Struktur Repository

```text
apps/
  web/           Dashboard, interface Next.js 15, renderer CV PDF, dan Route Handlers
  runner/        Local Runner (Playwright) untuk scraping guest & portal apply (Phase 2 & 6)

workers/
  src/           Worker polling Supabase (cv.parse via Ollama qwen3:4b, cv.cleanup, seed sintetis)

packages/
  db/            Tipe TypeScript database Supabase (generated)
  shared/        Schema validasi zod, konstanta domain, dan helper bersama

migrations/      Migration SQL Supabase Postgres + kebijakan RLS
docs/            Dokumentasi lengkap pengembangan
infrastructure/  Docker Compose, Caddy, dan script deploy
```

## Dokumentasi

- [Alur kerja 4 tahap](docs/workflow.md) — Panduan alur utama dari scraping hingga kirim
- [Arsitektur sistem](docs/architecture.md) — Komponen, model data, dan pipeline
- [Sumber lowongan & scraping](docs/sources.md) — Aturan scraping guest, batas, dan adapter
- [Panduan setup & Local Runner](docs/setup.md) — Menjalankan web, worker, runner, dan deploy
- [Roadmap pengembangan](docs/roadmap.md) — Rencana bertahap Phase 0 sampai Phase 7
- [Kebijakan privasi data](docs/privacy.md) — Aturan perlindungan data kandidat
- [Log keputusan arsitektur (ADR)](docs/decisions.md) — ADR-001 hingga ADR-028
- [Panduan onboarding tim](docs/team-onboarding.md) — Checklist hari pertama dan aturan akses
- [Panduan evaluasi model](docs/evaluation.md) — Pengukuran kualitas matching dan draft
- [Panduan training model AI](docs/ai-training.md) — Eksperimen model lokal (Phase 7)

## Urutan Fase Pengembangan

1. **Phase 0: Fondasi** — Scaffold monorepo, Supabase Auth + Postgres (RLS), schema awal, dan healthcheck.
2. **Phase 1: Profil dan CV** — Onboarding & CRUD profil lengkap, generator CV PDF (Template A/B), unggah CV + consent terversi, parsing CV via Ollama lokal (`cv.parse`), halaman review diff, dan pembersihan berkas (`cv.cleanup`).
3. **Phase 2: Tahap 1 & 2 (Scraping Guest & Pemilihan)** — Local Runner Playwright (10/platform/hari), ingest H-1, dan antrean pilihan user.
4. **Phase 3: Matching** — Rules-based matching (skor 0-100 dengan bobot 40/25/15/10/10).
5. **Phase 4: Tahap 3 (Antrean Persiapan)** — Template draft, `portal_answers`, dan alur review/approval.
6. **Phase 5: Tahap 4a (Email HR)** — Pengiriman email via Gmail API setelah approval.
7. **Phase 6: Tahap 4b (Portal & Easy Apply)** — Local Runner mengisi form portal dan berhenti sebelum Submit.
8. **Phase 7: Careers Resmi & Panduan Karier** — Penemuan URL careers PT/instansi,
   crawling sumber resmi, analisis bukti dan gap per minat (consent terpisah),
   serta peningkatan opsional lain.
