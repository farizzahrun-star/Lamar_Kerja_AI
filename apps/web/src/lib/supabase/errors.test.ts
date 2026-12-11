import { describe, expect, it } from "vitest";

import { SupabaseQueryError, throwSupabaseError } from "./errors";

describe("SupabaseQueryError", () => {
  it("mengonversi PostgREST error polos menjadi instance Error dengan metadata", () => {
    const err = new SupabaseQueryError("preferences.user_settings", {
      code: "PGRST205",
      details: null,
      hint: null,
      message: "Could not find the table 'public.user_settings' in the schema cache",
    });

    expect(err).toBeInstanceOf(Error);
    expect(err.name).toBe("SupabaseQueryError");
    expect(err.code).toBe("PGRST205");
    expect(err.message).toContain("preferences.user_settings");
    expect(err.message).toContain("PGRST205");
    expect(err.message).toContain("migrations/");
  });

  it("tetap menyimpan kode error DB lain tanpa menambahkan petunjuk migrasi yang tidak relevan", () => {
    expect(() =>
      throwSupabaseError("applications.insert", {
        code: "23505",
        details: "Key already exists",
        hint: null,
        message: "duplicate key value violates unique constraint",
      }),
    ).toThrowError(SupabaseQueryError);

    try {
      throwSupabaseError("applications.insert", {
        code: "23505",
        message: "duplicate key value violates unique constraint",
      });
    } catch (caught) {
      expect(caught).toBeInstanceOf(SupabaseQueryError);
      expect((caught as SupabaseQueryError).code).toBe("23505");
      expect((caught as SupabaseQueryError).message).not.toContain("migrations/");
    }
  });
});
