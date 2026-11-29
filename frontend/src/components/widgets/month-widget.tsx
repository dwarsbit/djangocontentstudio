import * as React from "react";
import { useTranslation } from "react-i18next";
import { PiCaretDownBold } from "react-icons/pi";

import { Button } from "@/components/ui/button";
import { MonthPicker } from "@/components/ui/month-picker";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { parseDateValue } from "@/lib/format-date";
import {
  formatMonth,
  getMonthLimits,
  isMonthInRange,
  monthValue,
} from "@/lib/format-month";
import { cn } from "@/lib/utils";
import type {
  DateString,
  DateWidgetOptions,
  ModelField,
  MonthStyle,
  WidgetProps,
} from "@/types";

/**
 * A button showing a month that opens the month picker, with This
 * month and, when clearable, Clear. The value is the ISO date of the
 * month's first day.
 */
export function MonthInput({
  value,
  onChange,
  clearable,
  startMonth,
  endMonth,
  style = "long",
  placeholder,
  className,
  id,
  "aria-label": ariaLabel,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: {
  value: string | null | undefined;
  onChange(value: string | null): void;
  clearable: boolean;
  startMonth?: Date;
  endMonth?: Date;
  style?: MonthStyle;
  placeholder?: string;
  className?: string;
  id?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = React.useState(false);
  const date = parseDateValue(value);
  const thisMonth = new Date();
  const pick = (month: Date | null) => {
    onChange(month ? monthValue(month) : null);
    setOpen(false);
  };

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        id={id}
        aria-label={ariaLabel}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid}
        className={cn(
          "h-9 border border-border hover:border-ring px-3 rounded-md cursor-pointer data-[state=open]:border-ring flex items-center gap-2 select-none aria-invalid:border-destructive",
          className,
        )}
      >
        <div className="flex-1 text-left truncate">
          {date ? (
            <span className="text-foreground font-medium">
              {formatMonth(date, { style, locale: i18n?.language })}
            </span>
          ) : (
            <span className="text-muted-foreground">
              {placeholder ?? t("widgets.month_picker.placeholder")}
            </span>
          )}
        </div>
        <PiCaretDownBold className="size-4 shrink-0 text-muted-foreground/50" />
      </PopoverTrigger>
      <PopoverContent className="w-auto overflow-hidden p-0" align="start">
        <MonthPicker
          selected={date}
          startMonth={startMonth}
          endMonth={endMonth}
          onSelect={pick}
        />
        <div className="flex gap-2 p-3 border-t">
          <Button
            variant="outline"
            size="sm"
            className="flex-1"
            disabled={!isMonthInRange(thisMonth, startMonth, endMonth)}
            onClick={() => pick(thisMonth)}
          >
            {t("widgets.month_picker.this_month")}
          </Button>
          {clearable && date && (
            <Button
              variant="outline"
              size="sm"
              className="flex-1"
              onClick={() => pick(null)}
            >
              {t("common.clear")}
            </Button>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

/**
 * The month and year picker of a MonthField, or of a DateField with
 * MonthWidget: it saves the first day of the picked month.
 */
export function MonthWidget({
  value,
  onChange,
  field,
  options,
  id,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: {
  field: ModelField;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
} & WidgetProps<DateString | null, DateWidgetOptions>) {
  const { startMonth, endMonth } = getMonthLimits(options);

  return (
    <MonthInput
      id={id}
      aria-describedby={ariaDescribedBy}
      aria-invalid={ariaInvalid}
      value={value}
      onChange={(next) => onChange?.(next as DateString | null)}
      clearable={!field.required}
      startMonth={startMonth}
      endMonth={endMonth}
    />
  );
}
