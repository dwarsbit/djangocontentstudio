import * as React from "react";
import { useFormContext, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { PiCalendarBlankBold } from "react-icons/pi";

import {
  DateRangePicker,
  type DayRange,
} from "@/components/ui/date-range-picker";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { useRangeText } from "@/hooks/use-range-text";
import { getDateLimits } from "@/lib/date-limits";
import {
  type DateRangeValue,
  isoDay,
  parseDay,
  rangeLength,
  toRangeValue,
} from "@/lib/date-range";
import { cn } from "@/lib/utils";
import type {
  DateRangeWidgetOptions,
  Model,
  ModelField,
  WidgetProps,
} from "@/types";

type DateRangeWidgetProps = {
  field: ModelField;
  model?: Model;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
} & WidgetProps<unknown, DateRangeWidgetOptions>;

/**
 * A range of days picked in one popover. With the end_field option the
 * widget sits on the first day's DateField and fills the end field
 * too; without it the value is one range, {lower, upper}, such as a
 * Postgres DateRangeField's.
 */
export function DateRangeWidget(props: DateRangeWidgetProps) {
  return props.options?.end_field ? (
    <TwoFieldRange {...props} endField={props.options.end_field} />
  ) : (
    <SingleRange {...props} />
  );
}

function SingleRange({ value, onChange, ...props }: DateRangeWidgetProps) {
  const range = toRangeValue(value);

  return (
    <DateRangeInput
      {...props}
      openEnd
      from={parseDay(range?.lower)}
      to={parseDay(range?.upper)}
      onRangeChange={(next) =>
        onChange?.(
          next
            ? ({
                lower: next.from ? isoDay(next.from) : null,
                upper: next.to ? isoDay(next.to) : null,
              } satisfies DateRangeValue)
            : null,
        )
      }
    />
  );
}

function TwoFieldRange({
  value,
  onChange,
  endField,
  ...props
}: DateRangeWidgetProps & { endField: string }) {
  const form = useFormContext();
  const end = useWatch({ name: endField });

  return (
    <DateRangeInput
      {...props}
      // An optional end field takes an open range: a first day alone.
      openEnd={!props.model?.fields[endField]?.required}
      from={parseDay(typeof value === "string" ? value : null)}
      to={parseDay(typeof end === "string" ? end : null)}
      onRangeChange={(next) => {
        form.setValue(endField, next?.to ? isoDay(next.to) : null, {
          shouldDirty: true,
          shouldValidate: true,
        });
        onChange?.(next?.from ? isoDay(next.from) : null);
      }}
    />
  );
}

function DateRangeInput({
  field,
  options,
  from,
  to,
  openEnd,
  onRangeChange,
  id,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: Omit<DateRangeWidgetProps, "value" | "onChange"> & {
  openEnd: boolean;
  from: Date | undefined;
  to: Date | undefined;
  onRangeChange(range: DayRange | null): void;
}) {
  const { t } = useTranslation();
  const rangeText = useRangeText();
  const [open, setOpen] = React.useState(false);
  // The days being picked: saved to the form once the range is done.
  // Closing the popover on a first day alone saves an open range where
  // the end may be empty, and drops it otherwise.
  const [draft, setDraft] = React.useState<DayRange>({ from, to });
  const limits = getDateLimits(options);
  const text = rangeText(from, to);

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setDraft({ from, to });
        } else if (
          openEnd &&
          draft.from &&
          !draft.to &&
          (draft.from.getTime() !== from?.getTime() || to)
        ) {
          onRangeChange({ from: draft.from });
        }
      }}
    >
      <PopoverTrigger
        id={id}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid}
        className={cn(
          "h-9 border border-border hover:border-ring px-3 rounded-md cursor-pointer data-[state=open]:border-ring flex items-center gap-2 select-none aria-invalid:border-destructive min-w-0",
        )}
      >
        <PiCalendarBlankBold className="size-4 shrink-0 text-muted-foreground" />
        <span className="flex-1 text-left truncate">
          {text ? (
            <span className="text-foreground font-medium">{text}</span>
          ) : (
            <span className="text-muted-foreground">
              {t("widgets.date_range.placeholder")}
            </span>
          )}
        </span>
        {from && to && (
          <span className="text-xs text-muted-foreground shrink-0">
            {t("widgets.date_range.days", { count: rangeLength(from, to) })}
          </span>
        )}
      </PopoverTrigger>
      <PopoverContent className="w-auto overflow-hidden p-0" align="start">
        <DateRangePicker
          value={draft}
          presets={options?.presets ?? []}
          clearable={!field.required}
          {...limits}
          onChange={(next, done) => {
            setDraft(next ?? {});
            if (done) {
              onRangeChange(next);
              setOpen(false);
            }
          }}
        />
      </PopoverContent>
    </Popover>
  );
}
