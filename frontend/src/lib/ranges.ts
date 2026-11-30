import { InvalidInput } from "@/lib/invalid-input";
import type { RangeKind, RangeValue } from "@/types";

/** The ends of a range, as the two boxes show them ("" for an open end). */
export function rangeBoxes(value: unknown): { lower: string; upper: string } {
  if (value instanceof InvalidInput) {
    return JSON.parse(value.text) as { lower: string; upper: string };
  }

  const range = asRange(value);

  return {
    lower: range?.lower == null ? "" : String(range.lower),
    upper: range?.upper == null ? "" : String(range.upper),
  };
}

/** A range value, or null for anything else. */
export function asRange(value: unknown): RangeValue | null {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const { lower = null, upper = null } = value as Partial<RangeValue>;
    return { lower, upper };
  }

  return null;
}

/** Whether a range's upper end is in it: integer and date ranges. */
export function isInclusive(kind: RangeKind | undefined): boolean {
  return kind !== "decimal" && kind !== "datetime";
}

/**
 * The boxes as a range: null when both are empty, an InvalidInput
 * (which keeps the form from saving) when the start comes after the
 * end, or not before it for a range without its end.
 */
export function boxesToRange(
  boxes: { lower: string; upper: string },
  kind: RangeKind | undefined,
  messages: { order: string; orderExclusive: string },
): RangeValue | InvalidInput | null {
  const lower = boxes.lower.trim();
  const upper = boxes.upper.trim();

  if (!lower && !upper) {
    return null;
  }

  if (lower && upper) {
    // Dates and datetimes compare as instants, numbers as numbers.
    const toValue = (text: string) =>
      kind === "date" || kind === "datetime" ? Date.parse(text) : Number(text);
    const a = toValue(lower);
    const b = toValue(upper);
    const inclusive = isInclusive(kind);

    if (!Number.isNaN(a) && !Number.isNaN(b) && (inclusive ? a > b : a >= b)) {
      return new InvalidInput(
        JSON.stringify(boxes),
        inclusive ? messages.order : messages.orderExclusive,
      );
    }
  }

  const end = (text: string) =>
    text ? (kind === "integer" ? Number(text) : text) : null;

  return { lower: end(lower), upper: end(upper) };
}
