import { useTranslation } from "react-i18next";
import { PiLinkSimpleBold } from "react-icons/pi";

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import type {
  FallbackValue as IFallbackValue,
  FormatConfig,
  ModelField,
} from "@/types";

import { ForeignKeyFormat } from "./foreign-key-format";
import { FormatRenderer } from "./renderer";

/** Whether a value is one related object, as the API sends it. */
function isRelated(value: unknown): boolean {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value) &&
    "__str__" in value
  );
}

/**
 * The badge next to a rule's greyed-out value in the edit form: the
 * fallback's label (ModelStudio.fallbacks), such as "Project lead".
 */
export function FallbackBadge({
  label,
  className,
}: {
  label: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 shrink-0 rounded-full bg-muted px-2 py-px text-xs font-medium text-muted-foreground",
        className,
      )}
    >
      <PiLinkSimpleBold className="size-3" />
      {label}
    </span>
  );
}

/**
 * A value an empty field falls back to (a ModelStudio.fallbacks rule),
 * in a table cell or a read-only field: greyed out, with a link mark,
 * and where it comes from in a tooltip. A relation shows its object, any
 * other field its own format.
 */
export function FallbackValue({
  fallback,
  field,
  format,
  display,
}: {
  fallback: IFallbackValue;
  field?: ModelField;
  format?: FormatConfig | null;
  display?: "cell" | "field";
}) {
  const { t } = useTranslation();
  const from = t("fallbacks.from", { source: fallback.source });

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          data-slot="fallback-value"
          className="inline-flex items-center gap-1.5 min-w-0 text-muted-foreground [&_[data-slot=avatar]]:opacity-50 [&_[data-slot=relation-glyph]]:opacity-50"
        >
          <span className="min-w-0 truncate">
            {isRelated(fallback.value) ? (
              <ForeignKeyFormat value={fallback.value} field={field} />
            ) : (
              <FormatRenderer
                value={fallback.value}
                field={field}
                format={format}
                display={display}
              />
            )}
          </span>
          <PiLinkSimpleBold className="size-3.5 shrink-0" aria-hidden />
          <span className="sr-only">{from}</span>
        </span>
      </TooltipTrigger>
      <TooltipContent side="top">{from}</TooltipContent>
    </Tooltip>
  );
}
