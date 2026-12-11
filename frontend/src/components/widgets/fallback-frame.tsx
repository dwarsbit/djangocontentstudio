import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { PiArrowCounterClockwiseBold } from "react-icons/pi";

import { FallbackBadge } from "@/components/formats/fallback-value";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useFallback } from "@/hooks/use-fallback";
import { isEmptyValue } from "@/lib/content-language";
import { FallbackGhostContext } from "@/lib/fallbacks";
import type { Model } from "@/types";

/** A fallback's value as the placeholder of a text input. */
function placeholderOf(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  if (typeof value === "object") {
    return "";
  }
  return String(value);
}

/**
 * A field with a fallback (ModelStudio.fallbacks) other than a foreign
 * key (whose picker shows it itself). While the field is empty, the
 * value it falls back to shows greyed out: as the placeholder of a text
 * input, or as the widget's own value otherwise (a date, a choice, a
 * switch, items), which the editor changes to make it their own. A
 * rule's label shows as a badge, and once the field has a value of its
 * own a reset button goes back to the fallback.
 */
export function FallbackFrame({
  model,
  name,
  value,
  onChange,
  textLike,
  render,
}: {
  model: Model;
  name: string;
  value: unknown;
  onChange(value: unknown): void;
  // A text input: the fallback is its placeholder.
  textLike: boolean;
  render(value: unknown, placeholder?: string): ReactNode;
}) {
  const { t } = useTranslation();
  const { config, resolved } = useFallback(model, name);
  const empty = isEmptyValue(value);
  const ghost = empty ? resolved : null;
  const rule = config !== null && !config.on_save;
  const from = ghost ? t("fallbacks.from", { source: ghost.source }) : null;
  const badge = ghost && rule && config?.label ? config.label : null;
  const canReset = rule && !empty && resolved !== null && !textLike;

  let control: ReactNode;

  if (!ghost) {
    control = render(value);
  } else if (textLike) {
    control = render(value, placeholderOf(ghost.value));
  } else {
    control = (
      // A column, so the widget keeps the width it has with a value.
      <div
        data-slot="fallback-value"
        title={from ?? undefined}
        className="flex flex-col"
      >
        <div className="flex flex-col opacity-60">
          <FallbackGhostContext value={true}>
            {render(ghost.value)}
          </FallbackGhostContext>
        </div>
        <span className="sr-only">{from}</span>
      </div>
    );
  }

  if (!badge && !canReset) {
    return control;
  }

  return (
    <div className="flex items-start gap-2">
      <div className="flex flex-1 min-w-0 flex-col">{control}</div>
      {badge && (
        <span className="flex h-9 items-center" title={from ?? undefined}>
          <FallbackBadge label={badge} />
        </span>
      )}
      {canReset && (
        // Back to following the fallback.
        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              aria-label={t("fallbacks.reset_value")}
              onClick={() => onChange(config?.empty ?? null)}
              className="shrink-0 rounded-md size-9 border border-border hover:border-ring flex items-center justify-center text-muted-foreground hover:text-foreground cursor-pointer outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              <PiArrowCounterClockwiseBold className="size-4" />
            </button>
          </TooltipTrigger>
          <TooltipContent side="top">
            {t("fallbacks.reset_value")}
          </TooltipContent>
        </Tooltip>
      )}
    </div>
  );
}
