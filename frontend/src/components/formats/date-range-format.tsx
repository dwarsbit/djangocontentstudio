import { PiCalendarBlankBold } from "react-icons/pi";

import { useRangeText } from "@/hooks/use-range-text";
import { parseDay, toRangeValue } from "@/lib/date-range";
import type { DateRangeFormatOptions } from "@/types";

/**
 * A range of days, {lower, upper}: "Dec 3 – 9, 2026", or "From Dec 3,
 * 2026" with an open end. A two-field range arrives with both values
 * (the table and the form put them together).
 */
export function DateRangeFormat({
  value,
  options,
}: {
  value: unknown;
  options?: Record<string, unknown>;
}) {
  const rangeText = useRangeText();
  const range = toRangeValue(value);

  if (!range) {
    return null;
  }
  const { style, show_length } = (options ?? {}) as DateRangeFormatOptions;
  const text = rangeText(parseDay(range.lower), parseDay(range.upper), {
    style,
    showLength: !!show_length,
  });

  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap tabular-nums">
      <PiCalendarBlankBold className="text-muted-foreground shrink-0" />
      {text}
    </span>
  );
}
