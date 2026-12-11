# Task Board — Lamar Kerja AI

Papan progres implementasi. Sumber kebenaran fitur tetap ada di
[`docs/roadmap.md`](docs/roadmap.md); dokumen ini memecahnya menjadi milestone
yang bisa dicentang.

**Legenda:** `[ ]` belum · `[x]` selesai · `[!]` terblokir (lihat catatan)

**Status saat ini:** Phase 1 (M0–M4) tuntas · Phase 2 (M2.1 Local Runner & Ingest + M2.2 Minat & Dashboard) selesai diimplementasikan — menunggu penerapan SQL `0002` & `0003` ke Supabase serta uji live `pnpm db:seed` & `pnpm runner:daily`.

---

## Phase 0 — Fondasi

Target: aplikasi bisa dijalankan lokal dengan database dan autentikasi.

### M0 — Bootstrap & Fondasi (Batch 1)

**Workspace & tooling**
- [x] Pin `pnpm@10` (`packageManager`); `corepack enable` gagal di Windows (EPERM), jadi pnpm dipasang ke `%LOCALAPPDATA%\pnpm`
- [x] `.nvmrc` Node 22
- [x] Root `package.json` + `pnpm-workspace.yaml`
- [x] `tsconfig.base.json` (strict)
- [x] ESLint 9 flat config + Prettier
- [x] Vitest config + satu smoke test
- [x] `.env.example` lengkap (tanpa secret)
- [x] `.gitignore` mencakup `data/`, `.env`, artefak build

**Aplikasi web**
- [x] Scaffold Next.js 15 (App Router, TypeScript strict, standalone output)
- [x] Tailwind v4 + halaman dasar
- [x] Layout dashboard + navigasi dasar
- [x] `/api/health` + logger JSON (redaksi PII)
- [x] Halaman error/404

**Auth Supabase**
- [x] Tidak membuat `lib/supabase/client.ts`: auth berjalan lewat Server Actions, browser client belum diperlukan
- [x] `lib/supabase/server.ts` (`@supabase/ssr`, cookie session)
- [x] `lib/supabase/admin.ts` (`createAdminClient`, server-only)
- [x] `middleware.ts` refresh session + guard route
- [x] `/login`, `/register`, logout
- [x] Auto-create `profiles` saat user baru (`handle_new_user` trigger)

**Database**
- [x] `migrations/0001_phase1_schema.sql` (seluruh tabel Phase 1 + enum + index)
- [x] Trigger `updated_at`
- [x] RLS aktif + policy untuk semua tabel
- [x] Migration diterapkan ke project Supabase (`phase1_schema`)
- [x] Generate tipe `packages/db/src/types.ts`

**Dokumentasi**
- [x] Commit ADR-026 (Supabase)
- [x] Sinkronkan `architecture.md` & `setup.md` (hapus PostgreSQL self-host/Auth.js)
- [x] Catatan pemroses data Supabase di `privacy.md`

**Verifikasi M0**
- [x] `pnpm dev` jalan dan `/login` → `/dashboard` berfungsi (diuji lewat browser: register → onboarding → dashboard → logout → login)
- [x] `pnpm lint` hijau
- [x] `pnpm typecheck` hijau
- [x] `pnpm test` hijau
- [x] Tidak ada secret yang ter-commit

**Catatan M0**
- `output: "standalone"` otomatis aktif di Linux; di Windows dimatikan agar
  tracing symlink tidak gagal (EPERM). Paksa dengan `NEXT_OUTPUT=standalone`.
- RLS diverifikasi dengan dua akun: masing-masing hanya melihat satu baris
  `profiles` miliknya dan 0 baris milik user lain.
- Worker baru berupa kerangka (`readConfig`, daftar job); loop `cv.parse`
  menyusul di M3.

---

## Phase 1 — Profil dan CV

Target: user bisa mengisi data diri, mengunggah CV lama (opsional), dan
mengunduh CV PDF tanpa bergantung pada AI.

### M1 — Profil & Onboarding (Batch 1)

**Schema & validasi**
- [x] Schema zod profil (identitas)
- [x] Schema zod pendidikan
- [x] Schema zod pengalaman + bullet
- [x] Schema zod skill, sertifikasi, bahasa
- [x] Unit test validator

**API**
- [x] `GET/PATCH /api/profile` (+ `POST /api/profile/complete`)
- [x] CRUD `/api/profile/educations`
- [x] CRUD `/api/profile/experiences` (+ `experience_points`)
- [x] CRUD `/api/profile/skills`
- [x] CRUD `/api/profile/certifications`
- [x] CRUD `/api/profile/languages`
- [x] Error mapping zod → field

**UI**
- [x] Wizard `/onboarding` per bagian
- [x] Autosave debounce + indikator tersimpan
- [x] Progress step (`profiles.onboarding_step`)
- [x] Halaman `/profile` (view + edit)
- [x] Editor bullet pengalaman (tambah/hapus/urutkan)
- [x] Uji RLS lintas user

### M2 — CV PDF (Batch 1)

- [x] Template A — fresh graduate
- [x] Template B — berpengalaman
- [x] Renderer `@react-pdf/renderer` (A4, tanpa Chromium)
- [x] `POST /api/resumes` + versioning
- [x] `GET /api/resumes/:id/file` (inline/attachment + ownership)
- [x] Halaman `/profile/cv` (pilih template, preview, download, riwayat)
- [x] Test render profil kosong/parsial/lengkap
- [x] Verifikasi isi teks PDF hasil render

### M3 — Upload CV, Consent, Parsing (Batch 2)

**Consent**
- [x] UI checkbox consent terpisah dari ToS
- [x] `POST /api/consent` + `DELETE /api/consent/cv_ai_processing`
- [x] Helper `requireConsent` → `403 CONSENT_REQUIRED`
- [x] Revoke: batalkan run, hapus suggestions, jadwalkan hapus file

**Upload**
- [x] `POST /api/cv/upload` (PDF/DOCX ≤ 10 MB, magic bytes, sha256)
- [x] Penyimpanan `CV_STORAGE_DIR/<user_id>/<uuid>`
- [x] Ekstraksi teks `pdfjs-dist` (PDF) + `mammoth` (DOCX)
- [x] Normalisasi teks + deteksi PDF scan (`skipped`)

**Worker `cv.parse`**
- [x] Worker polling `cv_parse_runs` via secret key
- [x] Klien Ollama (`think:false`, JSON Schema, timeout 180s)
- [x] Prompt versioned per bagian (identity/experiences/educations/skills)
- [x] Validasi zod + repair 1×
- [x] `confidence` + `source_snippet` (grounding check)
- [x] Circuit breaker 3 gagal/5 menit → jeda 10 menit

**Review**
- [x] Halaman review diff per field
- [x] Accept/reject per field, per bagian, dan semua
- [x] Merge ke profil (dedupe pengalaman/skill)
- [x] Tidak ada jalur otomatis model → `profiles`

**Fallback**
- [x] Ollama offline/timeout/JSON invalid → `failed` + form manual
- [x] `AI_ENABLED=false` → parsing dilewati

### M4 — Cleanup & Hardening (Batch 2)

- [x] Worker `cv.cleanup` (file > 30 hari)
- [x] Rate limit upload
- [x] Path traversal guard
- [x] Audit log (consent, upload, accept suggestion)
- [x] Seed script fixture sintetis
- [x] Update `setup.md`, `architecture.md`, `team-onboarding.md`, README

**Verifikasi Phase 1**
- [x] Register/login/logout + session persist
- [x] Onboarding autosave bertahan setelah reload
- [x] CV A/B preview & download, versioning benar
- [x] Upload tanpa consent → 403
- [x] PDF scan → `skipped` tanpa memanggil Ollama
- [x] Ollama mati → `failed`, form manual tetap jalan
- [x] `cv.cleanup` menghapus file kedaluwarsa
- [x] Log bebas PII

---

## Phase 2 — Scraping Guest & Pemilihan Lowongan

### M2.1 — Local Runner & Ingest
- [x] `apps/runner`: bootstrap, config, token runner
- [x] Endpoint `/api/runner/tasks`, `/api/runner/jobs`, `/api/runner/tasks/:id/result`
- [x] Worker `runner.plan` + `jobs.ingest` (normalisasi, dedupe, snapshot)
- [x] Adapter Playwright guest: Glints
- [x] Adapter Playwright guest: Jobstreet
- [x] Adapter Playwright guest: LinkedIn (halaman publik)
- [x] Fixture test per adapter
- [x] Kuota 10/platform/hari + jeda acak + deteksi blokir
- [x] `collector_runs` + halaman status runner
- [x] Deteksi `apply_channel` + ekstraksi email HR
- [x] Cadangan manual: URL, teks, CSV

### M2.2 — Minat & Dashboard
- [x] Master `interests`, `user_interests`, `user_platforms` (plus `user_settings`, migrasi `0002_phase2_schema.sql`)
- [x] API & halaman jobs (list, filter, detail)
- [x] Banner snapshot H-1 + fallback
- [x] Status per platform
- [x] `POST /api/applications` (status `queued`)
- [x] Batas harian antrean + pencegahan lamaran ganda

---

## Phase 3 — Matching

- [ ] Rules engine bobot 40/25/15/10/10
- [ ] Skill dictionary
- [ ] Ekstraksi requirement dari deskripsi lowongan
- [ ] `breakdown_json` per komponen
- [ ] Worker `matching.compute` setelah ingest
- [ ] UI skor + alasan (matched/missing)
- [ ] Unit test tiap komponen skor

---

## Phase 4 — Antrean Persiapan

- [ ] Worker `application.prepare` berurutan + retry
- [ ] CV khusus lowongan (pilih & urutkan data)
- [ ] Template cover letter (5 varian)
- [ ] Subject/body email + pesan reach-out HR
- [ ] UI `portal_answers` (gaji, relokasi, notice period)
- [ ] Pencocokan pertanyaan form → jawaban tersimpan
- [ ] Pertanyaan tak terjawab → `needs_user`
- [ ] Editor draft + `review_before_send` + halaman review
- [ ] Audit trail perubahan draft/status

---

## Phase 5 — Email HR

- [ ] OAuth Gmail + token terenkripsi
- [ ] Worker `email.send` + jeda acak + lampiran CV
- [ ] Batas email harian + kill switch
- [ ] Simpan message ID + `tracking_events`
- [ ] `inbox.sync` (deteksi balasan)
- [ ] Halaman riwayat lamaran

---

## Phase 6 — Portal, Easy Apply & CV Parsing v2

### M6.1 — Portal & Easy Apply
- [ ] `runner_tasks` + handler `portal.apply`
- [ ] Profil browser per user + login manual + `session_status`
- [ ] Adapter Glints
- [ ] Adapter Jobstreet
- [ ] Adapter LinkedIn Easy Apply
- [ ] Unggah CV via signed URL berumur pendek
- [ ] Default berhenti sebelum Submit
- [ ] CAPTCHA/verifikasi → `needs_user`
- [ ] `runner.watchdog`
- [ ] Mode "hanya link"

### M6.2 — CV Parsing v2
- [ ] Pisahkan teks CV sebelum inferensi; tiap prompt hanya menerima teks
      bagiannya, chunk panjang tetap dalam bagian yang sama
- [ ] Teks tanpa batas bagian yang jelas masuk review manual; tidak fallback
      mengirim CV penuh
- [ ] Tambah parsing dan review sertifikasi serta proyek
- [ ] `confidence` + `source_snippet` di UI review
- [ ] Prompt/Modelfile tuning + eval F1
- [ ] Review diff per field + bulk accept/reject
- [ ] (Opsional) LoRA/QLoRA jika baseline mentok

---

## Phase 7 — Sumber Careers Resmi dan Panduan Karier

- [ ] Daftar PT/instansi target dari user + organisasi pada lowongan terkumpul
- [ ] Temukan URL careers di web; validasi domain resmi, halaman lowongan, dan
      ATS tertaut; kandidat meragukan masuk antrean tinjau
- [ ] Crawler halaman publik dengan batas per domain dan stop saat diblokir
- [ ] Ingest URL careers dan apply melalui dedupe, snapshot, dan monitoring
- [ ] Consent terpisah untuk analisis kesiapan karier berbasis profil yang
      sudah di-review
- [ ] Penjelasan bukti, gap, dan langkah persiapan per minat tanpa mengubah
      skor/ranking rules-based atau menyembunyikan lowongan tanpa bukti
- [ ] Eval lintas bidang, isolasi bagian CV, validasi URL, dan duplikat sumber

### Peningkatan opsional lainnya

- [ ] Toggle `AI_ENABLED` per environment + kill switch
- [ ] Eval set & harness `tests/eval` (draf + CV)
- [ ] Perbandingan template vs LLM
- [ ] Adapter Glassdoor (best effort)
- [ ] ATS publik (Greenhouse, Lever, Ashby, Workable)
- [ ] pgvector semantic matching
- [ ] Fine-tune embedding
- [ ] Dashboard statistik + export data lamaran

### Prasyarat Training Model
- [ ] Eval set 50–100 contoh terkunci
- [ ] Baseline prompt + `qwen3:4b` terukur (F1, hallucination, latency p95)
- [ ] Dataset ≥ 300 contoh, anonim, consent `ai_training_opt_in`
- [ ] Bukti prompt/Modelfile tidak lagi cukup
- [ ] Rencana rollback + model champion tersedia

---

## Backlog Teknis Lintas Phase

- [ ] CI: lint + typecheck + test per PR
- [ ] Backup & uji restore database
- [ ] Monitoring uptime + alert
- [ ] Rate limiting global
- [ ] Audit keamanan RLS (Supabase advisors)
- [x] Dokumentasi pemroses data pihak ketiga (Supabase)

---

## Log Progres

| Tanggal | Milestone | Catatan |
|---|---|---|
| 2026-11-12 | M0 | Task board dibuat; implementasi fondasi dimulai |
| 2026-11-12 | M0 | Scaffold workspace, web, auth Supabase, migration `0001_phase1_schema`, tipe DB, logger PII. Verifikasi: lint/typecheck/test/build hijau, alur daftar→dashboard→logout→login diuji lewat browser, RLS diuji dengan dua akun. Docs (ADR-026, architecture, setup, privacy) disinkronkan. |
| 2026-11-12 | M1 | Schema zod (`@lamarkerja/shared`), Route Handlers `/api/profile` + CRUD pendidikan/pengalaman(+poin)/skill/sertifikasi/bahasa, wizard `/onboarding` (autosave identitas 800ms + `onboarding_step`) dan `/profile`. Verifikasi Playwright: autosave bertahan setelah reload, reorder poin pengalaman, selesai onboarding → `/profile`, RLS lintas user pada seluruh tabel anak (0 baris terlihat, `404` pada mutasi lintas user). |
| 2026-11-12 | M2 | Template A (fresh graduate) & B (berpengalaman) dengan `@react-pdf/renderer` (A4 tanpa Chromium), penyimpanan `RESUME_STORAGE_DIR` + guard path traversal, `GET/POST /api/resumes` (versioning per user + snapshot `data_json`), `GET /api/resumes/:id/file` (inline/attachment + kepemilikan RLS), halaman `/profile/cv` (pilih template, preview iframe, unduh, riwayat versi). Unit test profil kosong/parsial/lengkap + ekstraksi teks PDF, serta verifikasi e2e Playwright lintas user. |
| 2026-11-12 | M3 (Consent) | Schema & teks kanonik `CV_AI_CONSENT_TEXT`, evaluator `evaluateConsentRecord` + `hashUserAgent` (SHA-256), helper server `requireConsent` (`403 CONSENT_REQUIRED`), endpoint `GET/POST /api/consent` & `GET/DELETE /api/consent/[kind]`, komponen `AiConsentCard` (checkbox opt-in terpisah dari ToS, default kosong) pada `/onboarding` & `/profile`, serta kaskade pencabutan (batalkan `cv_parse_runs`, hapus `cv_parse_suggestions`, jadwalkan hapus `uploaded_cvs`, catat `audit_log`). |
| 2026-11-16 | M3 (Upload) | `POST/GET /api/cv/upload` dengan gate consent, validasi magic bytes (`%PDF-`, OpenXML ZIP) + sha256 + batas 10 MB, penyimpanan `CV_STORAGE_DIR/<user_id>/<uuid>.<ext>` dengan guard traversal, ekstraksi teks `pdfjs-dist/legacy` (PDF) & `mammoth` (DOCX), normalisasi teks (`\u0000`, kontrol, whitespace, baris kosong), deteksi scan (< 50 karakter → `skipped`), pengantrean 4 `cv_parse_runs` (`identity`/`experiences`/`educations`/`skills`) bila `AI_ENABLED=true`, komponen `CvUploadCard` (drag & drop + riwayat + retensi 30 hari) di `/onboarding` & `/profile`, serta `audit_log` `cv.uploaded`. |
| 2026-11-16 | M3 (Worker `cv.parse`) | Worker TypeScript (`workers/src`) dengan loader `.env`, klien Supabase secret key, loop polling `cv_parse_runs` + klaim optimistis (`status= pending` + `attempts`), klien Ollama (`think:false`, JSON Schema via `format`, timeout 180s, parse JSON berpagar kode), prompt versioned `2026-11-16.v1` per bagian, validasi zod + repair 1×, grounding `source_snippet` (buang saran halusinasi), simpan `cv_parse_suggestions` idempoten, cek ulang consent sebelum proses (`CONSENT_REVOKED`/`CONSENT_OUTDATED`), skip `NO_EXTRACTABLE_TEXT`/`CV_EXPIRED`, retry `WORKER_MAX_ATTEMPTS` lalu `failed`, circuit breaker 3 gagal/5 menit → jeda 10 menit, dan `WORKER_ONCE=true` untuk uji satu iterasi. Verifikasi: 80 unit test hijau + smoke test nyata terhadap Ollama lokal untuk 4 bagian (identity 6, experiences 2, educations 1, skills 5 saran, semua `parsed`). |
| 2026-11-16 | M3 (Review & Fallback) | `planMerges` (`apps/web/src/lib/cv/merge.ts`) untuk normalisasi URL, patch identitas, insert pengalaman/pendidikan/skill, dan dedupe case-insensitive terhadap profil maupun batch yang sama; loader `loadCvReviewData` + `countPendingSuggestions`; endpoint `POST /api/cv/review/decisions` (accept/reject, update status via admin client, `audit_log` `cv.suggestion.accepted`/`rejected`); halaman `/profile/cv/review` dengan diff per field, skor confidence, `source_snippet`, terima/tolak per field, per bagian, dan semua, serta peringatan fallback ketika run `failed`/`skipped`; banner saran pending di `/profile/cv` dan tautan dari `CvUploadCard`. Verifikasi: 88 unit test + Playwright e2e (`check-m3-review.mjs`) memastikan reject per field, accept-all, dedupe, dan audit log. |
| 2026-11-16 | M4 (Cleanup & Hardening) | Worker `cv.cleanup` (`workers/src/cleanup.ts`) yang menghapus berkas & baris `uploaded_cvs` lewat `delete_after` (retensi 30 hari / consent dicabut) dengan guard `resolveSafeCvPath` dan audit log `cv.cleanup`; rate limit unggah CV per user 1 jam bergulir (`evaluateUploadRateLimit`, `CV_UPLOAD_MAX_PER_HOUR`, `429 RATE_LIMITED` + `Retry-After`); fixture & seed kandidat sintetis idempoten (`pnpm db:seed` → `workers/src/seed.ts`, `demo.kandidat@lamarkerja.local`); sinkronisasi `.env.example`, `docs/setup.md`, `docs/architecture.md`, `docs/team-onboarding.md`, dan `README.md`. Verifikasi: 97 unit test hijau, `typecheck` & `lint` bersih, serta e2e `check-m4.mjs` selesai (Phase 1 tuntas). |
| 2026-11-27 | Phase 2 (Website M2.2 + Cadangan Manual + Status Runner) | Migration `migrations/0002_phase2_schema.sql` & tipe `packages/db/src/types.ts`; shared normalizer, SHA-256 `raw_hash`, kanonikal URL, ekstraksi email HR, deteksi `apply_channel`, parser CSV, tanggal WIB, evaluator alert runner (`@lamarkerja/shared`); Route Handlers `/api/preferences*`, `/api/jobs*` (feed H-1 + fallback, manual URL/teks, import CSV), `/api/applications*` (batch atomik, kuota harian WIB, cegah duplikat non-`cancelled`, batal `queued`, `tracking_events`), `/api/runners*` (status `collector_runs`, token SHA-256, kill switch `job_sources.enabled`); UI sidebar + `/dashboard`, `/jobs`, `/jobs/[id]`, `/applications`, `/settings`, `/runner`, tautan lanjutan `/onboarding`; perluasan `pnpm db:seed` sintetis Phase 2. Verifikasi: `eslint`, `typecheck` 4 package, 124/124 unit test (25 file), dan `next build` (36/36 halaman) hijau. Menunggu apply SQL `0002_phase2_schema.sql` ke Supabase untuk uji live `db:seed` & browser. |
| 2026-11-27 | Phase 2 (M2.1 Local Runner & Ingest) | Migration `migrations/0003_phase2_runner_ingest.sql` (`runner_tasks`, `job_ingest_batches`) & tipe `@lamarkerja/db`; kontrak & helper bersama di `@lamarkerja/shared` (`runner-contracts.ts`, `job-ingest.ts`, `buildDailySearchPlan`, `prepareNormalizedJob`); endpoint token-auth `/api/runner/tasks`, `/api/runner/jobs`, `/api/runner/tasks/[id]/result` + update `middleware.ts`; worker `runner.plan` (`workers/src/plan.ts`) & `jobs.ingest` (`workers/src/ingest.ts`) berjalan independen dari `AI_ENABLED`; package baru `apps/runner` (`@lamarkerja/runner`) dengan guest browser (`profile-guest`), kuota 10/platform/hari, jeda acak 20–45s, fingerprint skipper, retensi HTML debug 7 hari, dan 3 adapter deterministik Playwright (Glints, Jobstreet, LinkedIn) beserta fixture HTML tersimpan; script root `runner:dev` & `runner:daily`, `.gitignore` `browser-profiles/`, dan `.env.example`. Verifikasi: `eslint`, `typecheck` 5 package, 148/148 unit test (33 file), dan `next build` (38/38 halaman) hijau. Menunggu apply SQL `0002` & `0003` ke Supabase serta `playwright install chromium` untuk uji live. |
