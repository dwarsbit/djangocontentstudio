import type { ReactNode } from "react";

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import type { BadgeColor, HighlightOption } from "@/types";

// The text colors of the badge palette, for light and dark.
const TEXT_COLORS: Record<BadgeColor, string> = {
  gray: "text-zinc-700 dark:text-zinc-300",
  blue: "text-blue-700 dark:text-blue-300",
  green: "text-green-700 dark:text-green-300",
  yellow: "text-amber-700 dark:text-amber-300",
  red: "text-red-700 dark:text-red-300",
  purple: "text-violet-700 dark:text-violet-300",
};

/**
 * A format's value in the highlight's color, with its label on hover
 * and for screen readers. detail (such as the exact time of a relative
 * one) goes on hover after the label.
 */
export function Highlight({
  highlight,
  detail,
  children,
}: {
  highlight?: HighlightOption;
  detail?: string;
  children: ReactNode;
}) {
  if (!highlight) {
    return <>{children}</>;
  }
  const label = highlight.label || undefined;
  const hover = [label, detail].filter(Boolean).join(" · ");
  const content = (
    <span
      data-highlight={highlight.color}
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap",
        TEXT_COLORS[highlight.color] ?? TEXT_COLORS.gray,
      )}
    >
      {children}
      {label && <span className="sr-only">({label})</span>}
    </span>
  );

  if (!hover) {
    return content;
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>{content}</TooltipTrigger>
      <TooltipContent side="top">{hover}</TooltipContent>
    </Tooltip>
  );
}
