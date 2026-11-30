import dayjs from "dayjs";

import type { DateRangeFormatOptions, HighlightOption } from "@/types";

/**
 * A bound of the date range: a plain date for a DateField; for a
 * DateTimeField, the first or last instant of the picked day in the
 * browser's time zone (the one the list shows times in), with its
 * offset so the server reads that instant.
 */
export function dateRangeBound(
  date: Date,
  lookup: "gte" | "lte",
  isDateTime: boolean,
) {
  if (!isDateTime) {
    return dayjs(date).format("YYYY-MM-DD");
  }

  const day = dayjs(date);

  return (
    lookup === "gte" ? day.startOf("day") : day.endOf("day")
  ).toISOString();
}

/**
 * A range of days, both included: ISO dates (YYYY-MM-DD), null for an
 * open end. A two-field range puts its fields' values here; a range
 * field (a Postgres DateRangeField) sends this shape itself.
 */
export interface DateRangeValue {
  lower: string | null;
  upper: string | null;
}

/** The presets of DateRangeWidget (DATE_RANGE_PRESETS). */
export type DateRangePreset =
  | "today"
  | "yesterday"
  | "tomorrow"
  | "this_week"
  | "last_week"
  | "next_week"
  | "this_month"
  | "last_month"
  | "next_month"
  | "last_7_days"
  | "last_30_days"
  | "next_7_days"
  | "next_30_days"
  | "this_year";

/** The presets every date filter of the list page offers. */
export const FILTER_PRESETS: DateRangePreset[] = [
  "today",
  "last_7_days",
  "last_30_days",
  "this_month",
  "last_month",
  "next_7_days",
  "next_30_days",
  "this_year",
];

/** A value as a range: {lower, upper} with dates, else null. */
export function toRangeValue(value: unknown): DateRangeValue | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const { lower, upper } = value as Record<string, unknown>;
  const date = (part: unknown) =>
    typeof part === "string" && part !== "" ? part.slice(0, 10) : null;
  const range = { lower: date(lower), upper: date(upper) };

  return range.lower || range.upper ? range : null;
}

/** A day as an ISO date, in the browser's time zone. */
export function isoDay(date: Date): string {
  return dayjs(date).format("YYYY-MM-DD");
}

/** An ISO date as a local Date at midnight. */
export function parseDay(value: string | null | undefined): Date | undefined {
  const match = value ? /^(\d{4})-(\d{2})-(\d{2})/.exec(value) : null;

  return match
    ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
    : undefined;
}

function addDays(date: Date, days: number) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

/**
 * The days a preset picks, from today: weeks start on weekStartsOn
 * (0 is Sunday), as the calendar of the editor's language does.
 */
export function presetRange(
  preset: DateRangePreset,
  today: Date = new Date(),
  weekStartsOn = 0,
): { from: Date; to: Date } {
  const day = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const weekStart = addDays(day, -((day.getDay() - weekStartsOn + 7) % 7));
  const year = day.getFullYear();
  const month = day.getMonth();

  switch (preset) {
    case "today":
      return { from: day, to: day };
    case "yesterday":
      return { from: addDays(day, -1), to: addDays(day, -1) };
    case "tomorrow":
      return { from: addDays(day, 1), to: addDays(day, 1) };
    case "this_week":
      return { from: weekStart, to: addDays(weekStart, 6) };
    case "last_week":
      return { from: addDays(weekStart, -7), to: addDays(weekStart, -1) };
    case "next_week":
      return { from: addDays(weekStart, 7), to: addDays(weekStart, 13) };
    case "this_month":
      return {
        from: new Date(year, month, 1),
        to: new Date(year, month + 1, 0),
      };
    case "last_month":
      return {
        from: new Date(year, month - 1, 1),
        to: new Date(year, month, 0),
      };
    case "next_month":
      return {
        from: new Date(year, month + 1, 1),
        to: new Date(year, month + 2, 0),
      };
    case "last_7_days":
      return { from: addDays(day, -6), to: day };
    case "last_30_days":
      return { from: addDays(day, -29), to: day };
    case "next_7_days":
      return { from: day, to: addDays(day, 6) };
    case "next_30_days":
      return { from: day, to: addDays(day, 29) };
    case "this_year":
      return { from: new Date(year, 0, 1), to: new Date(year, 11, 31) };
  }
}

/** The preset that picks exactly these days today, if any. */
export function matchPreset(
  presets: DateRangePreset[],
  from: Date | undefined,
  to: Date | undefined,
  today: Date = new Date(),
  weekStartsOn = 0,
): DateRangePreset | null {
  if (!from || !to) {
    return null;
  }

  return (
    presets.find((preset) => {
      const range = presetRange(preset, today, weekStartsOn);
      return (
        isoDay(range.from) === isoDay(from) && isoDay(range.to) === isoDay(to)
      );
    }) ?? null
  );
}

/** The number of days of a range, both ends counted. */
export function rangeLength(from: Date, to: Date): number {
  const utc = (date: Date) =>
    Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());

  return Math.round((utc(to) - utc(from)) / 86_400_000) + 1;
}

export type DateRangeStyle = "short" | "medium" | "long";

const RANGE_OPTIONS: Record<DateRangeStyle, Intl.DateTimeFormatOptions> = {
  short: { month: "short", day: "numeric" },
  medium: { dateStyle: "medium" },
  long: { dateStyle: "long" },
};

function rangeFormatter(
  locale: string | undefined,
  options: Intl.DateTimeFormatOptions,
) {
  try {
    return new Intl.DateTimeFormat(locale, options);
  } catch {
    // An unknown locale: the browser's own still reads.
    return new Intl.DateTimeFormat(undefined, options);
  }
}

/**
 * A range's days in the editor's language, with the shared month and
 * year written once ("Dec 3 – 9, 2026"). "short" leaves the year out
 * while both days fall in this year. An open end returns the other day
 * alone, with which end it is, for the caller's "From" or "Until".
 */
export function formatDateRange(
  from: Date | undefined,
  to: Date | undefined,
  {
    style = "medium",
    locale,
    today = new Date(),
  }: { style?: DateRangeStyle; locale?: string; today?: Date } = {},
): { text: string; open: "start" | "end" | null } | null {
  if (!from && !to) {
    return null;
  }
  const thisYear = today.getFullYear();
  const inThisYear = [from, to].every(
    (day) => !day || day.getFullYear() === thisYear,
  );
  const options =
    style === "short" && !inThisYear
      ? RANGE_OPTIONS.medium
      : (RANGE_OPTIONS[style] ?? RANGE_OPTIONS.medium);
  const formatter = rangeFormatter(locale, options);

  if (from && to) {
    const [first, last] = from <= to ? [from, to] : [to, from];
    return { text: formatter.formatRange(first, last), open: null };
  }

  return from
    ? { text: formatter.format(from), open: "end" }
    : { text: formatter.format(to as Date), open: "start" };
}

/**
 * A two-field range's value for DateRangeFormat: with a format naming
 * an end_field, the start value and the end field's value as {lower,
 * upper}; anything else stays as it is.
 */
export function withRangeEnd(
  format:
    { name?: string; options?: Record<string, unknown> } | null | undefined,
  value: unknown,
  values: Record<string, unknown> | undefined,
): unknown {
  const endField =
    format?.name === "DateRangeFormat" && format.options?.end_field;

  if (typeof endField !== "string" || !values) {
    return value;
  }

  return { lower: value ?? null, upper: values[endField] ?? null };
}

/**
 * The highlight of a range of days: highlight_past when it ended before
 * today, highlight_future when it starts after today, and
 * highlight_current when it includes today. An open end never ends and
 * an open start has always begun.
 */
export function pickRangeHighlight(
  from: Date | undefined,
  to: Date | undefined,
  options: Pick<
    DateRangeFormatOptions,
    "highlight_past" | "highlight_future" | "highlight_current"
  >,
  now: Date = new Date(),
): HighlightOption | undefined {
  if (!from && !to) {
    return undefined;
  }
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (to && to < today) {
    return options.highlight_past;
  }
  if (from && from > today) {
    return options.highlight_future;
  }
  return options.highlight_current;
}
