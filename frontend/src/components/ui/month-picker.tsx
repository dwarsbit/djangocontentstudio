import * as React from "react";
import { useTranslation } from "react-i18next";
import {
  PiCaretDownBold,
  PiCaretLeftBold,
  PiCaretRightBold,
} from "react-icons/pi";

import { buttonVariants } from "@/components/ui/button";
import { isMonthInRange } from "@/lib/format-month";
import { cn } from "@/lib/utils";

// The years the year view shows at once: four rows of three.
const YEARS_PER_PAGE = 12;

function monthNames(locale: string | undefined): string[] {
  let formatter: Intl.DateTimeFormat;

  try {
    formatter = new Intl.DateTimeFormat(locale, { month: "short" });
  } catch {
    formatter = new Intl.DateTimeFormat(undefined, { month: "short" });
  }

  return Array.from({ length: 12 }, (_, month) =>
    formatter.format(new Date(2000, month, 1)),
  );
}

function yearInRange(year: number, start?: Date, end?: Date) {
  return (
    (!start || year >= start.getFullYear()) &&
    (!end || year <= end.getFullYear())
  );
}

const cellClass = cn(
  "h-9 rounded-md text-sm font-normal select-none cursor-pointer",
  "hover:bg-accent hover:text-accent-foreground",
  "focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
  "disabled:pointer-events-none disabled:opacity-50 disabled:text-muted-foreground",
  "data-[today=true]:bg-accent data-[today=true]:text-accent-foreground",
  "data-[selected=true]:bg-primary data-[selected=true]:text-primary-foreground data-[selected=true]:font-medium",
);

const navClass = cn(
  buttonVariants({ variant: "ghost" }),
  "size-8 p-0 aria-disabled:opacity-50 aria-disabled:pointer-events-none",
);

/**
 * A grid of months with a year stepper (‹ 2026 ›); the year opens a
 * grid of twelve years for larger jumps. selected is any day of the
 * picked month; onSelect gets the first day of the month picked.
 * startMonth and endMonth limit the months to those with a day
 * between them.
 */
function MonthPicker({
  selected,
  onSelect,
  defaultYear,
  startMonth,
  endMonth,
  className,
}: {
  selected?: Date | null;
  onSelect?(month: Date): void;
  defaultYear?: number;
  startMonth?: Date;
  endMonth?: Date;
  className?: string;
}) {
  const { t, i18n } = useTranslation();
  const today = new Date();
  const [year, setYear] = React.useState(
    () => selected?.getFullYear() ?? defaultYear ?? today.getFullYear(),
  );
  const [view, setView] = React.useState<"months" | "years">("months");
  const names = React.useMemo(
    () => monthNames(i18n?.language),
    [i18n?.language],
  );

  const pageStart =
    year - (((year % YEARS_PER_PAGE) + YEARS_PER_PAGE) % YEARS_PER_PAGE);
  const canStep = (step: number) =>
    view === "months"
      ? yearInRange(year + step, startMonth, endMonth)
      : Array.from({ length: YEARS_PER_PAGE }, (_, i) =>
          yearInRange(
            pageStart + step * YEARS_PER_PAGE + i,
            startMonth,
            endMonth,
          ),
        ).some(Boolean);
  const step = (direction: -1 | 1) => {
    if (canStep(direction)) {
      setYear(year + direction * (view === "months" ? 1 : YEARS_PER_PAGE));
    }
  };

  const navButton = (direction: -1 | 1) => {
    const enabled = canStep(direction);
    const label =
      view === "months"
        ? t(direction < 0 ? "common.previous_year" : "common.next_year")
        : t(
            direction < 0
              ? "widgets.month_picker.previous_years"
              : "widgets.month_picker.next_years",
          );

    return (
      <button
        type="button"
        className={navClass}
        aria-label={label}
        aria-disabled={enabled ? undefined : true}
        tabIndex={enabled ? undefined : -1}
        onClick={() => step(direction)}
      >
        {direction < 0 ? (
          <PiCaretLeftBold className="size-4" />
        ) : (
          <PiCaretRightBold className="size-4" />
        )}
      </button>
    );
  };

  return (
    <div
      data-slot="month-picker"
      className={cn("bg-background w-64 p-3", className)}
    >
      <div className="flex items-center justify-between gap-1 pb-2">
        {navButton(-1)}
        {view === "months" ? (
          <button
            type="button"
            className={cn(
              buttonVariants({ variant: "ghost", size: "sm" }),
              "h-8 gap-1 px-2 font-medium",
            )}
            aria-label={t("widgets.month_picker.pick_year")}
            onClick={() => setView("years")}
          >
            {year}
            <PiCaretDownBold className="size-3.5 opacity-50" />
          </button>
        ) : (
          <span className="text-sm font-medium" aria-live="polite">
            {pageStart} – {pageStart + YEARS_PER_PAGE - 1}
          </span>
        )}
        {navButton(1)}
      </div>
      <div className="grid grid-cols-3 gap-1">
        {view === "months"
          ? names.map((name, month) => {
              const date = new Date(year, month, 1);
              const isSelected =
                !!selected &&
                selected.getFullYear() === year &&
                selected.getMonth() === month;

              return (
                <button
                  key={month}
                  type="button"
                  className={cellClass}
                  disabled={!isMonthInRange(date, startMonth, endMonth)}
                  data-selected={isSelected}
                  data-today={
                    today.getFullYear() === year && today.getMonth() === month
                  }
                  aria-pressed={isSelected}
                  aria-label={date.toLocaleDateString(i18n?.language, {
                    month: "long",
                    year: "numeric",
                  })}
                  onClick={() => onSelect?.(date)}
                >
                  {name}
                </button>
              );
            })
          : Array.from({ length: YEARS_PER_PAGE }, (_, i) => {
              const value = pageStart + i;
              const isSelected = selected?.getFullYear() === value;

              return (
                <button
                  key={value}
                  type="button"
                  className={cellClass}
                  disabled={!yearInRange(value, startMonth, endMonth)}
                  data-selected={isSelected}
                  data-today={today.getFullYear() === value}
                  aria-pressed={isSelected}
                  onClick={() => {
                    setYear(value);
                    setView("months");
                  }}
                >
                  {value}
                </button>
              );
            })}
      </div>
    </div>
  );
}

export { MonthPicker };
