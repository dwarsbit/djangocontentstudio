import { useTranslation } from "react-i18next";
import { PiCalendarBlankBold } from "react-icons/pi";

import { parseDateValue } from "@/lib/format-date";
import { formatMonth, isPast } from "@/lib/format-month";
import type { FormatDisplay, MonthFormatOptions } from "@/types";

import { PastHighlight } from "./past-highlight";

/**
 * A month and year. Without a style a table shows "Mar 2026" and a
 * read-only field "March 2026".
 */
export function MonthFormat({
  value,
  options,
  display = "cell",
}: {
  value: unknown;
  options?: Record<string, unknown>;
  display?: FormatDisplay;
}) {
  const { i18n } = useTranslation();
  const date = parseDateValue(value);

  if (!date) {
    return null;
  }
  const { style, highlight_past } = (options ?? {}) as MonthFormatOptions;
  const past = !!highlight_past && isPast(date, "month");
  const text = formatMonth(date, {
    style: style ?? (display === "cell" ? "short" : "long"),
    locale: i18n?.language,
  });

  return (
    <PastHighlight past={past}>
      <span className="inline-flex items-center gap-1 whitespace-nowrap">
        <PiCalendarBlankBold
          className={past ? undefined : "text-muted-foreground"}
        />
        {text}
      </span>
    </PastHighlight>
  );
}
