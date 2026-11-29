import dayjs from "dayjs";
import localizedFormat from "dayjs/plugin/localizedFormat";
import { useState } from "react";

import { DateRangePicker } from "@/components/ui/date-range-picker";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { dateRangeBound, FILTER_PRESETS } from "@/lib/date-range";
import { FieldType } from "@/types";

import { FilterTrigger } from "./filter-trigger";
import type { FilterComponentProps } from "./types";

dayjs.extend(localizedFormat);

/**
 * A date range filter: the days picked on the calendar, or by a preset
 * such as Last 7 days, become `__gte`/`__lte` bounds. A DateField
 * filters on plain dates; a DateTimeField bounds the range to the start
 * and end of the picked days.
 */
export function DateRangeFilter({
  field,
  values,
  onChange,
  defaultOpen,
}: FilterComponentProps) {
  const [open, setOpen] = useState(!!defaultOpen);
  const isDateTime = field.type === FieldType.DateTimeField;
  const from = values["gte"] ? dayjs(values["gte"]) : null;
  const to = values["lte"] ? dayjs(values["lte"]) : null;

  const bound = (date: Date, lookup: "gte" | "lte") =>
    dateRangeBound(date, lookup, isDateTime);

  const range = [from?.format("ll"), to?.format("ll")]
    .filter(Boolean)
    .join(" – ");

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <FilterTrigger
          label={field.verbose_name}
          value={range}
          onClear={() => onChange({ gte: null, lte: null })}
        />
      </PopoverTrigger>
      <PopoverContent className="w-auto overflow-hidden p-0" align="start">
        <DateRangePicker
          value={{ from: from?.toDate(), to: to?.toDate() }}
          presets={FILTER_PRESETS}
          onChange={(selected, done) => {
            if (!done) {
              return;
            }
            onChange({
              gte: selected?.from ? bound(selected.from, "gte") : null,
              lte: selected?.to ? bound(selected.to, "lte") : null,
            });
            setOpen(false);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}
