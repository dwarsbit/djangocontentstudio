import type {
  DateHighlightOptions,
  DateWidgetOptions,
  HighlightOption,
  MonthStyle,
} from "@/types";

import { parseDateValue } from "./format-date";

const MONTH_OPTIONS: Record<MonthStyle, Intl.DateTimeFormatOptions> = {
  long: { month: "long", year: "numeric" },
  short: { month: "short", year: "numeric" },
  numeric: { month: "2-digit", year: "numeric" },
};

/** A month in the editor's language: "March 2026", "Mar 2026", "03/2026". */
export function formatMonth(
  date: Date,
  { style = "long", locale }: { style?: MonthStyle; locale?: string } = {},
): string {
  const options = MONTH_OPTIONS[style] ?? MONTH_OPTIONS.long;

  try {
    return new Intl.DateTimeFormat(locale, options).format(date);
  } catch {
    // An unknown locale: the browser's own still reads.
    return new Intl.DateTimeFormat(undefined, options).format(date);
  }
}

/** The first day of a date's month. */
export function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

/** The last day of a date's month. */
export function endOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth() + 1, 0);
}

function pad(value: number) {
  return String(value).padStart(2, "0");
}

/** A month as the ISO date of its first day: "2026-03-01". */
export function monthValue(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-01`;
}

/** The ISO date of the last day of a date's month: "2026-03-31". */
export function lastDayValue(date: Date): string {
  const last = endOfMonth(date);

  return `${last.getFullYear()}-${pad(last.getMonth() + 1)}-${pad(last.getDate())}`;
}

/**
 * A month widget's min_date and max_date as dates: a month is offered
 * when one of its days lies between them.
 */
export function getMonthLimits({ min_date, max_date }: DateWidgetOptions = {}) {
  return {
    startMonth: parseDateValue(min_date) ?? undefined,
    endMonth: parseDateValue(max_date) ?? undefined,
  };
}

/** Whether a month has a day between start and end (each optional). */
export function isMonthInRange(
  month: Date,
  start?: Date | null,
  end?: Date | null,
): boolean {
  if (start && endOfMonth(month) < startOfDay(start)) {
    return false;
  }
  if (end && startOfMonth(month) > startOfDay(end)) {
    return false;
  }
  return true;
}

function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

/**
 * Whether a date lies before now: for a month, before the current
 * month; for a plain date, before today; for a date and time, before
 * this moment.
 */
export function isPast(
  date: Date,
  unit: "month" | "day" | "moment",
  now: Date = new Date(),
): boolean {
  if (unit === "month") {
    return date < startOfMonth(now);
  }
  if (unit === "day") {
    return date < startOfDay(now);
  }
  return date < now;
}

/**
 * Whether date lies after now: after this month, after today or after
 * this moment. This month and today are neither past nor future.
 */
export function isFuture(
  date: Date,
  unit: "month" | "day" | "moment",
  now: Date = new Date(),
): boolean {
  if (unit === "month") {
    return date >= new Date(now.getFullYear(), now.getMonth() + 1, 1);
  }
  if (unit === "day") {
    return (
      date >= new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
    );
  }
  return date > now;
}

/**
 * The highlight of a date, date-time or month: highlight_past when it
 * lies before now, highlight_future when after, by unit.
 */
export function pickHighlight(
  date: Date,
  unit: "month" | "day" | "moment",
  options: DateHighlightOptions,
): HighlightOption | undefined {
  if (options.highlight_past && isPast(date, unit)) {
    return options.highlight_past;
  }
  if (options.highlight_future && isFuture(date, unit)) {
    return options.highlight_future;
  }
  return undefined;
}
