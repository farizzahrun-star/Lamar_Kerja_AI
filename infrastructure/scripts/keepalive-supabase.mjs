/**
 * Script keepalive ringan untuk mencegah project Supabase free tier ter-pause
 * akibat tidak ada aktivitas selama 7 hari.
 *
 * Menjalankan query SELECT paling ringan ke PostgREST (`/rest/v1/profiles`)
 * memakai `SUPABASE_SECRET_KEY`. Tanpa dependency eksternal (Node.js >= 22).
 */

import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const DEFAULT_TABLE = "profiles";
const DEFAULT_SELECT = "user_id";
const DEFAULT_TIMEOUT_MS = 15_000;
const DEFAULT_MAX_ATTEMPTS = 3;
const IDENTIFIER_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;
const SELECT_RE = /^[A-Za-z_][A-Za-z0-9_,*]*$/;

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR = path.resolve(SCRIPT_DIR, "..", "..");

/**
 * Parser `.env` minimalis tanpa dependency eksternal.
 */
export function parseEnvContent(content) {
  const result = {};

  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;

    const withoutExport = line.startsWith("export ") ? line.slice(7).trim() : line;
    const separatorIndex = withoutExport.indexOf("=");
    if (separatorIndex <= 0) continue;

    const key = withoutExport.slice(0, separatorIndex).trim();
    if (!IDENTIFIER_RE.test(key)) continue;

    let value = withoutExport.slice(separatorIndex + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"') && value.length >= 2) ||
      (value.startsWith("'") && value.endsWith("'") && value.length >= 2)
    ) {
      value = value.slice(1, -1);
    }

    result[key] = value;
  }

  return result;
}

/**
 * Memuat variabel lingkungan dari daftar file `.env` sesuai urutan prioritas
 * tanpa menimpa variabel yang sudah terisi.
 */
export function loadEnvFiles(candidates, target = process.env) {
  const seen = new Set();
  const loaded = [];

  for (const candidate of candidates) {
    const absolute = path.resolve(candidate);
    if (seen.has(absolute)) continue;
    seen.add(absolute);

    if (!existsSync(absolute)) continue;

    const parsed = parseEnvContent(readFileSync(absolute, "utf8"));
    for (const [key, value] of Object.entries(parsed)) {
      if (target[key] === undefined || target[key] === "") {
        target[key] = value;
      }
    }

    loaded.push(absolute);
  }

  return loaded;
}

function readIntOption(source, key, fallback, { min, max }) {
  const raw = source[key]?.trim();
  if (!raw) return fallback;

  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
    throw new Error(`${key} harus berupa bilangan bulat antara ${min} dan ${max}.`);
  }

  return parsed;
}

/**
 * Membaca dan memvalidasi konfigurasi keepalive dari environment.
 */
export function readKeepaliveConfig(source = process.env) {
  const rawUrl = (source.SUPABASE_URL ?? source.NEXT_PUBLIC_SUPABASE_URL ?? "").trim();
  if (!rawUrl) {
    throw new Error("SUPABASE_URL wajib diisi.");
  }

  let parsedUrl;
  try {
    parsedUrl = new URL(rawUrl);
  } catch {
    throw new Error("SUPABASE_URL bukan URL yang valid.");
  }

  if (parsedUrl.protocol !== "https:" && parsedUrl.protocol !== "http:") {
    throw new Error("SUPABASE_URL harus memakai skema http atau https.");
  }

  const supabaseKey = (source.SUPABASE_SECRET_KEY ?? source.SUPABASE_SERVICE_ROLE_KEY ?? "").trim();
  if (!supabaseKey) {
    throw new Error("SUPABASE_SECRET_KEY wajib diisi untuk keepalive Supabase.");
  }

  const table = (source.SUPABASE_KEEPALIVE_TABLE ?? DEFAULT_TABLE).trim() || DEFAULT_TABLE;
  if (!IDENTIFIER_RE.test(table)) {
    throw new Error("SUPABASE_KEEPALIVE_TABLE harus berupa nama tabel SQL yang valid.");
  }

  const select = (source.SUPABASE_KEEPALIVE_SELECT ?? DEFAULT_SELECT).trim() || DEFAULT_SELECT;
  if (!SELECT_RE.test(select)) {
    throw new Error("SUPABASE_KEEPALIVE_SELECT mengandung karakter yang tidak valid.");
  }

  return {
    supabaseUrl: parsedUrl.toString().replace(/\/+$/, ""),
    supabaseKey,
    table,
    select,
    timeoutMs: readIntOption(source, "SUPABASE_KEEPALIVE_TIMEOUT_MS", DEFAULT_TIMEOUT_MS, {
      min: 1_000,
      max: 60_000,
    }),
    maxAttempts: readIntOption(source, "SUPABASE_KEEPALIVE_MAX_ATTEMPTS", DEFAULT_MAX_ATTEMPTS, {
      min: 1,
      max: 5,
    }),
  };
}

/**
 * Kunci format baru (`sb_secret_...` / `sb_publishable_...`) bukan JWT sehingga
 * hanya dikirim melalui header `apikey` sesuai kontrak Supabase.
 */
export function isNewSupabaseApiKey(key) {
  return key.startsWith("sb_secret_") || key.startsWith("sb_publishable_");
}

/**
 * Membangun URL dan header request PostgREST untuk ping database.
 */
export function buildKeepaliveRequest(config) {
  const url = new URL(`${config.supabaseUrl}/rest/v1/${config.table}`);
  url.searchParams.set("select", config.select);
  url.searchParams.set("limit", "1");

  /** @type {Record<string, string>} */
  const headers = {
    apikey: config.supabaseKey,
    Accept: "application/json",
    "User-Agent": "lamarkerja-keepalive",
  };

  if (!isNewSupabaseApiKey(config.supabaseKey)) {
    headers.Authorization = `Bearer ${config.supabaseKey}`;
  }

  return {
    url: url.toString(),
    headers,
  };
}

function isRetryableStatus(status) {
  return status === 429 || status >= 500;
}

const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function readSafeErrorSnippet(response) {
  try {
    const text = await response.text();
    const compact = text.replace(/\s+/g, " ").trim();
    return compact ? compact.slice(0, 160) : "";
  } catch {
    return "";
  }
}

/**
 * Mengirim ping ringan ke Supabase dengan retry otomatis untuk error sementara.
 */
export async function pingSupabase(config, deps = {}) {
  const fetchImpl = deps.fetchImpl ?? fetch;
  const sleepImpl = deps.sleepImpl ?? defaultSleep;
  const { url, headers } = buildKeepaliveRequest(config);

  let lastError;

  for (let attempt = 1; attempt <= config.maxAttempts; attempt += 1) {
    const startedAt = Date.now();
    let response;

    try {
      response = await fetchImpl(url, {
        method: "GET",
        headers,
        signal: AbortSignal.timeout(config.timeoutMs),
      });
    } catch (error) {
      lastError = error instanceof Error ? error : new Error(String(error));
      if (attempt >= config.maxAttempts) {
        throw lastError;
      }
      await sleepImpl(1_000 * attempt);
      continue;
    }

    if (response.ok) {
      await response.body?.cancel?.().catch(() => {});
      return {
        ok: true,
        status: response.status,
        attempt,
        durationMs: Date.now() - startedAt,
        table: config.table,
      };
    }

    const snippet = await readSafeErrorSnippet(response);
    const message = snippet
      ? `Supabase keepalive gagal (HTTP ${response.status}): ${snippet}`
      : `Supabase keepalive gagal (HTTP ${response.status}).`;

    lastError = new Error(message);

    if (!isRetryableStatus(response.status) || attempt >= config.maxAttempts) {
      throw lastError;
    }

    await sleepImpl(1_000 * attempt);
  }

  throw lastError ?? new Error("Supabase keepalive gagal.");
}

function printLog(level, event, data = {}) {
  const entry = JSON.stringify({
    ts: new Date().toISOString(),
    level,
    event,
    ...data,
  });

  if (level === "error") {
    process.stderr.write(`${entry}\n`);
    return;
  }

  process.stdout.write(`${entry}\n`);
}

function printHelp() {
  process.stdout.write(
    [
      "Penggunaan: node infrastructure/scripts/keepalive-supabase.mjs [--soft]",
      "",
      "Melakukan ping ringan ke Supabase PostgREST (SELECT ... LIMIT 1) agar",
      "project free tier tidak ter-pause karena tidak aktif.",
      "",
      "Opsi:",
      "  --soft  Log kegagalan tetapi tetap keluar dengan kode 0 (dipakai hook `pnpm dev`).",
      "",
      "Env wajib: SUPABASE_URL, SUPABASE_SECRET_KEY (dimuat otomatis dari .env / apps/web/.env.local).",
      "Env opsional: SUPABASE_KEEPALIVE_TABLE (default: profiles), SUPABASE_KEEPALIVE_SELECT (default: user_id).",
      "",
    ].join("\n"),
  );
}

/**
 * Mode `--soft` dipakai hook `pnpm dev`: kegagalan ping hanya dicatat sebagai
 * log, tidak boleh menggagalkan dev server.
 */
export function isSoftMode(argv = process.argv.slice(2)) {
  return argv.includes("--soft");
}

export async function main(argv = process.argv.slice(2)) {
  if (argv.includes("--help") || argv.includes("-h")) {
    printHelp();
    return;
  }

  loadEnvFiles([
    path.resolve(process.cwd(), ".env"),
    path.resolve(ROOT_DIR, ".env"),
    path.resolve(process.cwd(), "apps", "web", ".env.local"),
    path.resolve(ROOT_DIR, "apps", "web", ".env.local"),
  ]);

  const config = readKeepaliveConfig();
  const result = await pingSupabase(config);

  printLog("info", "supabase.keepalive.ok", {
    table: result.table,
    status: result.status,
    attempt: result.attempt,
    durationMs: result.durationMs,
  });
}

const invokedDirectly =
  typeof process.argv[1] === "string" && import.meta.url === pathToFileURL(process.argv[1]).href;

if (invokedDirectly) {
  main().catch((error) => {
    printLog("error", "supabase.keepalive.failed", {
      message: error instanceof Error ? error.message : String(error),
    });

    if (!isSoftMode()) {
      process.exitCode = 1;
    }
  });
}
