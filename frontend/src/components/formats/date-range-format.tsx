import { PiCalendarBlankBold } from "react-icons/pi";

import { Highlight } from "@/components/formats/highlight";
import { useRangeText } from "@/hooks/use-range-text";
import { parseDay, pickRangeHighlight, toRangeValue } from "@/lib/date-range";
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
  const rangeOptions = (options ?? {}) as DateRangeFormatOptions;
  const from = parseDay(range.lower);
  const to = parseDay(range.upper);
  const text = rangeText(from, to, {
    style: rangeOptions.style,
    showLength: !!rangeOptions.show_length,
  });
  const highlight = pickRangeHighlight(from, to, rangeOptions);

  return (
    <Highlight highlight={highlight}>
      <span className="inline-flex items-center gap-1 whitespace-nowrap tabular-nums">
        <PiCalendarBlankBold
          className={
            highlight ? "shrink-0 opacity-70" : "text-muted-foreground shrink-0"
          }
        />
        {text}
      </span>
    </Highlight>
  );
}
