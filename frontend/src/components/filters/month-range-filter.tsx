import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { MonthInput } from "@/components/widgets/month-widget";
import { parseDateValue } from "@/lib/format-date";
import { formatMonth, lastDayValue, monthValue } from "@/lib/format-month";

import { FilterTrigger } from "./filter-trigger";
import type { FilterComponentProps } from "./types";

/**
 * A range of months, for a MonthField or a DateField with MonthWidget:
 * From becomes `__gte` its first day, To `__lte` its last day, so a
 * plain DateField's days in those months match too. Either end may
 * stay empty.
 */
export function MonthRangeFilter({
  field,
  values,
  onChange,
  defaultOpen,
}: FilterComponentProps) {
  const { t, i18n } = useTranslation();
  const from = parseDateValue(values["gte"]);
  const to = parseDateValue(values["lte"]);
  const locale = i18n?.language;

  const range = [from, to]
    .map((date) => (date ? formatMonth(date, { style: "short", locale }) : ""))
    .filter(Boolean)
    .join(" – ");

  const change = (lookup: "gte" | "lte", value: string | null) => {
    const date = parseDateValue(value);

    onChange({
      [lookup]: date
        ? lookup === "gte"
          ? monthValue(date)
          : lastDayValue(date)
        : null,
    });
  };

  return (
    <Popover defaultOpen={defaultOpen}>
      <PopoverTrigger asChild>
        <FilterTrigger
          label={field.verbose_name}
          value={range}
          onClear={() => onChange({ gte: null, lte: null })}
        />
      </PopoverTrigger>
      <PopoverContent className="w-72 p-3 flex flex-col gap-3" align="start">
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1 text-sm text-muted-foreground">
            {t("list_view.filters.from")}
            <MonthInput
              aria-label={t("list_view.filters.from")}
              value={from ? monthValue(from) : null}
              onChange={(value) => change("gte", value)}
              clearable
              style="short"
              endMonth={to ?? undefined}
              placeholder="–"
            />
          </div>
          <div className="flex flex-col gap-1 text-sm text-muted-foreground">
            {t("list_view.filters.to")}
            <MonthInput
              aria-label={t("list_view.filters.to")}
              value={to ? monthValue(to) : null}
              onChange={(value) => change("lte", value)}
              clearable
              style="short"
              startMonth={from ?? undefined}
              placeholder="–"
            />
          </div>
        </div>
        {(values["gte"] || values["lte"]) && (
          <Button
            variant="outline"
            className="w-full"
            size="sm"
            onClick={() => onChange({ gte: null, lte: null })}
          >
            {t("common.clear")}
          </Button>
        )}
      </PopoverContent>
    </Popover>
  );
}
