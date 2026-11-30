import { useTranslation } from "react-i18next";

import { formatDateTime, parseDateValue } from "@/lib/format-date";
import { formatFieldNumber, toNumber } from "@/lib/format-number";
import { asRange, isInclusive } from "@/lib/ranges";
import type { ModelField } from "@/types";

/**
 * A range as "1–5", "≥ 18" or "≤ 9" (an open end). A decimal or
 * datetime range's end is not in it, so an open start reads "< 10".
 * Datetimes show in the editor's language.
 */
export function RangeFormat({
  value,
  field,
  emptyValue,
}: {
  value: unknown;
  field?: ModelField;
  emptyValue?: string | null;
}) {
  const { t, i18n } = useTranslation();
  const range = asRange(value);

  if (!range || (range.lower == null && range.upper == null)) {
    return <span>{emptyValue ?? ""}</span>;
  }

  const end = (bound: number | string) => {
    if (field?.range_kind === "datetime") {
      const date = parseDateValue(bound);
      return date
        ? formatDateTime(date, { locale: i18n?.language })
        : String(bound);
    }

    const number = toNumber(bound);

    return number === null
      ? String(bound)
      : formatFieldNumber(number, { locale: i18n?.language });
  };

  let text: string;

  if (range.upper == null) {
    text = t("formats.range.at_least", { value: end(range.lower!) });
  } else if (range.lower == null) {
    text = isInclusive(field?.range_kind)
      ? t("formats.range.at_most", { value: end(range.upper) })
      : t("formats.range.below", { value: end(range.upper) });
  } else {
    text = `${end(range.lower)}–${end(range.upper)}`;
  }

  return <span className="tabular-nums whitespace-nowrap">{text}</span>;
}
