import * as React from "react";
import type { Matcher } from "react-day-picker";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { useRangeText } from "@/hooks/use-range-text";
import {
  type DateRangePreset,
  matchPreset,
  presetRange,
} from "@/lib/date-range";
import { getDateLocale } from "@/lib/languages";
import { cn } from "@/lib/utils";

export interface DayRange {
  from?: Date;
  to?: Date;
}

/**
 * Two months to pick a range of days on, with presets beside them and
 * the picked days with their count below. The first click picks the
 * first day, the second the last (either order); onChange gets done
 * when the range is complete, so a popover can close.
 */
export function DateRangePicker({
  value,
  onChange,
  presets = [],
  clearable = true,
  disabled,
  startMonth,
  endMonth,
  className,
}: {
  value: DayRange;
  onChange(range: DayRange | null, done: boolean): void;
  presets?: DateRangePreset[];
  clearable?: boolean;
  disabled?: Matcher | Matcher[];
  startMonth?: Date;
  endMonth?: Date;
  className?: string;
}) {
  const { t, i18n } = useTranslation();
  const rangeText = useRangeText();
  const weekStartsOn = getDateLocale(i18n?.language).options?.weekStartsOn ?? 0;
  // The first day of a range being picked: the next click ends it.
  const [anchor, setAnchor] = React.useState<Date | null>(null);
  const [month, setMonth] = React.useState<Date | undefined>(
    value.from ?? value.to,
  );
  const active = matchPreset(
    presets,
    value.from,
    value.to,
    new Date(),
    weekStartsOn,
  );

  const pickDay = (day: Date) => {
    if (anchor) {
      const [from, to] = day < anchor ? [day, anchor] : [anchor, day];
      setAnchor(null);
      onChange({ from, to }, true);
    } else {
      setAnchor(day);
      onChange({ from: day, to: undefined }, false);
    }
  };

  const pickPreset = (preset: DateRangePreset) => {
    const range = presetRange(preset, new Date(), weekStartsOn);
    setAnchor(null);
    setMonth(range.from);
    onChange(range, true);
  };

  return (
    <div className={cn("flex flex-col", className)}>
      <div className="flex flex-col sm:flex-row">
        {presets.length > 0 && (
          <div
            role="group"
            aria-label={t("widgets.date_range.presets_label")}
            className="flex sm:flex-col flex-wrap gap-0.5 p-2 border-b sm:border-b-0 sm:border-r sm:w-36 shrink-0"
          >
            {presets.map((preset) => (
              <Button
                key={preset}
                type="button"
                variant="ghost"
                size="sm"
                aria-pressed={active === preset}
                className={cn(
                  "justify-start font-normal",
                  active === preset &&
                    "bg-accent text-accent-foreground font-medium",
                )}
                onClick={() => pickPreset(preset)}
              >
                {t(`widgets.date_range.presets.${preset}`)}
              </Button>
            ))}
          </div>
        )}
        <Calendar
          mode="range"
          numberOfMonths={2}
          fixedWeeks
          month={month}
          onMonthChange={setMonth}
          disabled={disabled}
          startMonth={startMonth}
          endMonth={endMonth}
          selected={
            value.from || value.to
              ? { from: value.from, to: value.to }
              : undefined
          }
          // Clicks pick the days (pickDay); the calendar only shows them.
          onSelect={() => {}}
          onDayClick={(day, modifiers) => {
            if (!modifiers.disabled) {
              pickDay(day);
            }
          }}
        />
      </div>
      <div className="flex items-center gap-2 px-3 py-2.5 border-t min-h-12">
        <span
          className="flex-1 text-sm font-medium tabular-nums"
          aria-live="polite"
        >
          {rangeText(value.from, value.to, { showLength: true })}
        </span>
        {clearable && (value.from || value.to) && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setAnchor(null);
              onChange(null, true);
            }}
          >
            {t("common.clear")}
          </Button>
        )}
      </div>
    </div>
  );
}
