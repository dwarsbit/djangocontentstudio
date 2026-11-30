import * as R from "ramda";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Input } from "@/components/ui/input";
import { InvalidInput } from "@/lib/invalid-input";
import { boxesToRange, isInclusive, rangeBoxes } from "@/lib/ranges";
import type { DateString, ModelField, WidgetProps } from "@/types";

import { DateTimeWidget } from "./date-time-widget";

/**
 * A PostgreSQL number or datetime range as two boxes (two date and time
 * pickers for a datetime range), from and to. Either can stay
 * empty for an open end; both empty is no value. For integer ranges
 * "to" is the last number in the range; for decimal ranges it is not
 * in it. A start after the end keeps the form from saving.
 */
export function RangeWidget({
  field,
  value,
  onChange,
  id,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: {
  field?: ModelField;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
} & WidgetProps<unknown>) {
  const { t } = useTranslation();
  const kind = field?.range_kind ?? "integer";
  const [boxes, setBoxes] = useState(() => rangeBoxes(value));
  const [reported, setReported] = useState<unknown>(value);
  const messages = {
    order: t("widgets.range_widget.order"),
    orderExclusive: t("widgets.range_widget.order_exclusive"),
  };

  // A value from elsewhere (a reset, a loaded object) replaces the
  // boxes; the widget's own value keeps what the editor typed.
  if (value !== reported) {
    setReported(value);

    if (
      value instanceof InvalidInput ||
      !R.equals(boxesToRange(boxes, kind, messages), value ?? null)
    ) {
      setBoxes(rangeBoxes(value));
    }
  }

  function change(end: "lower" | "upper", text: string) {
    const next = { ...boxes, [end]: text };
    const range = boxesToRange(next, kind, messages);

    setBoxes(next);
    setReported(range);
    onChange(range);
  }

  const name = field?.verbose_name ?? "";
  const box = (end: "lower" | "upper") =>
    kind === "datetime" && field ? (
      <div
        className="w-60"
        aria-label={t(`widgets.range_widget.${end}_label`, { name })}
        role="group"
      >
        <DateTimeWidget
          field={field}
          value={(boxes[end] || null) as DateString | null}
          onChange={(next) => change(end, next ?? "")}
        />
      </div>
    ) : (
      <Input
        type="number"
        step={kind === "integer" ? 1 : "any"}
        value={boxes[end]}
        placeholder={t(
          `widgets.range_widget.${end === "lower" ? "from" : "to"}`,
        )}
        aria-label={t(`widgets.range_widget.${end}_label`, { name })}
        aria-invalid={ariaInvalid}
        className="w-32 tabular-nums"
        onChange={(e) => change(end, e.target.value)}
      />
    );

  return (
    <div
      role="group"
      id={id}
      aria-describedby={ariaDescribedBy}
      className="flex flex-wrap items-center gap-2"
    >
      {box("lower")}
      <span className="text-muted-foreground select-none" aria-hidden>
        –
      </span>
      {box("upper")}
      {!isInclusive(kind) && boxes.upper.trim() !== "" && (
        <span className="text-sm text-muted-foreground">
          {t("widgets.range_widget.exclusive_hint")}
        </span>
      )}
    </div>
  );
}
