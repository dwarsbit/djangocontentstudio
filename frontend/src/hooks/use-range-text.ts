import { useTranslation } from "react-i18next";

import { formatDateRange, rangeLength } from "@/lib/date-range";

/** The days of a range as one line: "Dec 3 – 9, 2026", "From Dec 3, 2026". */
export function useRangeText() {
  const { t, i18n } = useTranslation();

  return (
    from: Date | undefined,
    to: Date | undefined,
    {
      style,
      showLength,
    }: { style?: "short" | "medium" | "long"; showLength?: boolean } = {},
  ): string => {
    const formatted = formatDateRange(from, to, {
      style,
      locale: i18n?.language,
    });

    if (!formatted) {
      return "";
    }
    const text =
      formatted.open === "end"
        ? t("widgets.date_range.from", { date: formatted.text })
        : formatted.open === "start"
          ? t("widgets.date_range.until", { date: formatted.text })
          : formatted.text;

    return showLength && from && to
      ? `${text} · ${t("widgets.date_range.days", { count: rangeLength(from, to) })}`
      : text;
  };
}
