/**
 * A country's flag emoji from its two-letter code (NL → 🇳🇱), or "" for
 * a code without one (a custom country of django-countries).
 */
export function countryFlag(code: string | null | undefined): string {
  if (!code || !/^[A-Za-z]{2}$/.test(code)) {
    return "";
  }

  return String.fromCodePoint(
    ...[...code.toUpperCase()].map((letter) => 0x1f1a5 + letter.charCodeAt(0)),
  );
}

/** A CountryField's value as a list of codes, one or none without multiple. */
export function countryCodes(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.filter((code) => typeof code === "string" && code !== "");
  }

  return typeof value === "string" && value !== "" ? [value] : [];
}
