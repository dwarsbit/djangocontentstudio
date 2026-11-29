import { useTranslation } from "react-i18next";
import { PiCalendarBlankBold } from "react-icons/pi";

import { formatDate, parseDateValue } from "@/lib/format-date";
import { pickHighlight } from "@/lib/format-month";
import type { DateFormatOptions } from "@/types";

import { Highlight } from "./highlight";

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
  const { style, ...highlights } = (options ?? {}) as DateFormatOptions;
  const highlight = pickHighlight(date, "day", highlights);

  return (
    <Highlight highlight={highlight}>
      <span className="inline-flex items-center gap-1 whitespace-nowrap">
        <PiCalendarBlankBold
          className={highlight ? undefined : "text-muted-foreground"}
        />
        {formatDate(date, { style, locale: i18n?.language })}
      </span>
    </Highlight>
  );
}
