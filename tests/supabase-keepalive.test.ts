import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

import {
  buildKeepaliveRequest,
  isSoftMode,
  loadEnvFiles,
  parseEnvContent,
  pingSupabase,
  readKeepaliveConfig,
} from "../infrastructure/scripts/keepalive-supabase.mjs";

describe("parseEnvContent & loadEnvFiles", () => {
  it("mem-parsing baris .env tanpa gagal pada komentar dan kutip", () => {
    const parsed = parseEnvContent(
      [
        "# komentar",
        "SUPABASE_URL=https://example.supabase.co",
        'export SUPABASE_SECRET_KEY="sb_secret_abc"',
        "EMPTY=",
      ].join("\n"),
    );

    expect(parsed).toEqual({
      SUPABASE_URL: "https://example.supabase.co",
      SUPABASE_SECRET_KEY: "sb_secret_abc",
      EMPTY: "",
    });
  });

  it("memuat fallback env file secara berurutan tanpa menimpa env yang sudah ada", () => {
    const tempDir = mkdtempSync(path.join(os.tmpdir(), "lk-keepalive-"));
    try {
      const primaryEnv = path.join(tempDir, ".env");
      const fallbackEnv = path.join(tempDir, ".env.local");

      writeFileSync(primaryEnv, "SUPABASE_URL=https://primary.supabase.co\n", "utf8");
      writeFileSync(
        fallbackEnv,
        "SUPABASE_URL=https://fallback.supabase.co\nSUPABASE_SECRET_KEY=sb_secret_fallback\n",
        "utf8",
      );

      const target: NodeJS.ProcessEnv = { EXISTING_KEY: "keep" };
      const loaded = loadEnvFiles([primaryEnv, fallbackEnv, path.join(tempDir, "missing")], target);

      expect(loaded).toEqual([primaryEnv, fallbackEnv]);
      expect(target.EXISTING_KEY).toBe("keep");
      expect(target.SUPABASE_URL).toBe("https://primary.supabase.co");
      expect(target.SUPABASE_SECRET_KEY).toBe("sb_secret_fallback");
    } finally {
      rmSync(tempDir, { recursive: true, force: true });
    }
  });
});

describe("readKeepaliveConfig", () => {
  it("memakai nilai default aman dan menormalkan trailing slash URL", () => {
    const config = readKeepaliveConfig({
      SUPABASE_URL: "https://ktdpqfqxdnlyryvsdwnh.supabase.co///",
      SUPABASE_SECRET_KEY: "sb_secret_example",
    });

    expect(config).toEqual({
      supabaseUrl: "https://ktdpqfqxdnlyryvsdwnh.supabase.co",
      supabaseKey: "sb_secret_example",
      table: "profiles",
      select: "user_id",
      timeoutMs: 15_000,
      maxAttempts: 3,
    });
  });

  it("menolak URL tidak valid, secret key kosong, dan nama tabel berbahaya", () => {
    expect(() =>
      readKeepaliveConfig({ SUPABASE_URL: "ftp://example.com", SUPABASE_SECRET_KEY: "k" }),
    ).toThrow("SUPABASE_URL");
    expect(() => readKeepaliveConfig({ SUPABASE_URL: "https://example.supabase.co" })).toThrow(
      "SUPABASE_SECRET_KEY",
    );
    expect(() =>
      readKeepaliveConfig({
        SUPABASE_URL: "https://example.supabase.co",
        SUPABASE_SECRET_KEY: "sb_secret_ok",
        SUPABASE_KEEPALIVE_TABLE: "profiles;drop table",
      }),
    ).toThrow("SUPABASE_KEEPALIVE_TABLE");
  });
});

describe("buildKeepaliveRequest", () => {
  it("hanya mengirim header apikey untuk kunci format baru sb_secret_", () => {
    const request = buildKeepaliveRequest({
      supabaseUrl: "https://example.supabase.co",
      supabaseKey: "sb_secret_123",
      table: "profiles",
      select: "user_id",
    });

    expect(request.url).toBe("https://example.supabase.co/rest/v1/profiles?select=user_id&limit=1");
    expect(request.headers.apikey).toBe("sb_secret_123");
    expect(request.headers.Authorization).toBeUndefined();
  });

  it("menyertakan Authorization Bearer untuk legacy service_role JWT", () => {
    const request = buildKeepaliveRequest({
      supabaseUrl: "https://example.supabase.co",
      supabaseKey: "eyJhbGciOiJIUzI1NiJ9.payload.sig",
      table: "interests",
      select: "id",
    });

    expect(request.url).toBe("https://example.supabase.co/rest/v1/interests?select=id&limit=1");
    expect(request.headers.apikey).toBe("eyJhbGciOiJIUzI1NiJ9.payload.sig");
    expect(request.headers.Authorization).toBe("Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig");
  });
});

describe("pingSupabase", () => {
  const baseConfig = {
    supabaseUrl: "https://example.supabase.co",
    supabaseKey: "sb_secret_123",
    table: "profiles",
    select: "user_id",
    timeoutMs: 5_000,
    maxAttempts: 3,
  };

  it("berhasil pada attempt pertama saat Supabase merespons 200", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("[]", { status: 200 }));
    const sleepMock = vi.fn().mockResolvedValue(undefined);

    const result = await pingSupabase(baseConfig, {
      fetchImpl: fetchMock,
      sleepImpl: sleepMock,
    });

    expect(result.ok).toBe(true);
    expect(result.status).toBe(200);
    expect(result.attempt).toBe(1);
    expect(result.table).toBe("profiles");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sleepMock).not.toHaveBeenCalled();
  });

  it("melakukan retry saat terjadi error jaringan atau status 5xx lalu sukses", async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new Error("fetch failed"))
      .mockResolvedValueOnce(new Response("Service Unavailable", { status: 503 }))
      .mockResolvedValueOnce(new Response("[]", { status: 200 }));
    const sleepMock = vi.fn().mockResolvedValue(undefined);

    const result = await pingSupabase(baseConfig, {
      fetchImpl: fetchMock,
      sleepImpl: sleepMock,
    });

    expect(result.ok).toBe(true);
    expect(result.attempt).toBe(3);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(sleepMock).toHaveBeenNthCalledWith(1, 1_000);
    expect(sleepMock).toHaveBeenNthCalledWith(2, 2_000);
  });

  it("langsung gagal tanpa retry saat menerima status 401", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response('{"message":"Invalid API key"}', { status: 401 }));
    const sleepMock = vi.fn().mockResolvedValue(undefined);

    await expect(
      pingSupabase(baseConfig, {
        fetchImpl: fetchMock,
        sleepImpl: sleepMock,
      }),
    ).rejects.toThrow("HTTP 401");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sleepMock).not.toHaveBeenCalled();
  });
});

describe("isSoftMode", () => {
  it("hanya aktif untuk flag --soft yang persis", () => {
    expect(isSoftMode(["--soft"])).toBe(true);
    expect(isSoftMode(["--soft", "--help"])).toBe(true);
    expect(isSoftMode([])).toBe(false);
    expect(isSoftMode(["--softly"])).toBe(false);
  });
});
