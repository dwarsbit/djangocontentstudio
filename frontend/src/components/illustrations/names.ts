/**
 * The illustration set: line drawings for page-sized empty states (and,
 * as PNG files, for the emails). Each is an .svg file in
 * components/illustrations whose shapes carry color classes; the
 * colors come from the theme tokens (illustrations.css).
 */
export const ILLUSTRATIONS = [
  "content",
  "results",
  "media",
  "notifications",
  "backups",
  "activity",
  "email",
  "unavailable",
  "invite",
  "password",
  "two-factor",
  "new-login",
  "email-changed",
  "test",
  "digest",
] as const;

export type IllustrationName = (typeof ILLUSTRATIONS)[number];
