import dayjs from "dayjs";
import relativeTime from "dayjs/plugin/relativeTime";
import { useTranslation } from "react-i18next";

import { formatDateTime, parseDateValue } from "@/lib/format-date";
import { isPast } from "@/lib/format-month";
import type { DateTimeFormatOptions } from "@/types";

import { PastHighlight } from "./past-highlight";

dayjs.extend(relativeTime);

/**
 * A date and time: relative to now by default ("3 hours ago"), with
 * the exact time on hover; with relative off, the date and time.
 */
export function DatetimeFormat({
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
  const {
    relative = true,
    style,
    highlight_past,
  } = (options ?? {}) as DateTimeFormatOptions;
  const exact = formatDateTime(date, { style, locale: i18n?.language });

  if (highlight_past && isPast(date, "moment")) {
    // The tooltip says Expired, with the exact time of a relative one.
    return (
      <PastHighlight past detail={relative ? exact : undefined}>
        <time dateTime={String(value)}>
          {relative ? dayjs(date).fromNow() : exact}
        </time>
      </PastHighlight>
    );
  }

  return relative ? (
    <time
      dateTime={String(value)}
      title={exact}
      className="font-normal text-muted-foreground whitespace-nowrap"
    >
      {dayjs(date).fromNow()}
    </time>
  ) : (
    <time dateTime={String(value)} className="whitespace-nowrap">
      {exact}
    </time>
  );
}
