import { useTranslation } from "react-i18next";
import { PiCalendarBlankBold } from "react-icons/pi";

import { formatDate, parseDateValue } from "@/lib/format-date";
import { isPast } from "@/lib/format-month";
import type { DateFormatOptions } from "@/types";

import { PastHighlight } from "./past-highlight";

export function DateFormat({
  value,
  options,
}: {
  value: unknown;
  options?: Record<string, unknown>;
}) {
  const { i18n } = useTranslation();
  const date = parseDateValue(value);

  if (!date) {
    return null;
  }
  const { style, highlight_past } = (options ?? {}) as DateFormatOptions;
  const past = !!highlight_past && isPast(date, "day");

  return (
    <PastHighlight past={past}>
      <span className="inline-flex items-center gap-1 whitespace-nowrap">
        <PiCalendarBlankBold
          className={past ? undefined : "text-muted-foreground"}
        />
        {formatDate(date, { style, locale: i18n?.language })}
      </span>
    </PastHighlight>
  );
}
