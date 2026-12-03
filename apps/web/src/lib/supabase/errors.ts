export interface PostgrestErrorLike {
  code?: string | null;
  details?: string | null;
  hint?: string | null;
  message?: string | null;
}

const MISSING_TABLE_CODES = new Set(["PGRST205", "42P01"]);

/**
 * Mengubah object error polos dari PostgREST/Supabase menjadi `Error` standar
 * agar Next.js / React Server Components menampilkan pesan error dan kode aslinya
 * alih-alih objek teredaksi `{code: ..., details: Null, hint: Null, message: ...}`.
 */
export class SupabaseQueryError extends Error {
  code: string | null;
  details: string | null;
  hint: string | null;

  constructor(context: string, error: PostgrestErrorLike) {
    const code = error.code ?? null;
    const message = error.message?.trim() || "Database query failed";
    const migrationHint =
      code && MISSING_TABLE_CODES.has(code)
        ? " Pastikan seluruh SQL migration (0001, 0002, 0003) di folder migrations/ sudah dijalankan di Supabase."
        : "";

    super(`[${context}] ${message}${code ? ` (code: ${code})` : ""}${migrationHint}`);
    this.name = "SupabaseQueryError";
    this.code = code;
    this.details = error.details ?? null;
    this.hint = error.hint ?? null;
  }
}

export function throwSupabaseError(context: string, error: PostgrestErrorLike): never {
  throw new SupabaseQueryError(context, error);
}
