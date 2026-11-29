import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

/**
 * A format's value in red with "Expired" on hover and for screen
 * readers, when highlight_past is on and the value lies in the past.
 */
export function PastHighlight({
  past,
  detail,
  children,
}: {
  past: boolean;
  // More for the tooltip, such as the exact time of a relative one.
  detail?: string;
  children: ReactNode;
}) {
  const { t } = useTranslation();

  if (!past) {
    return <>{children}</>;
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex items-center gap-1 text-destructive whitespace-nowrap">
          {children}
          <span className="sr-only">({t("formats.expired")})</span>
        </span>
      </TooltipTrigger>
      <TooltipContent side="top">
        {detail ? `${t("formats.expired")} · ${detail}` : t("formats.expired")}
      </TooltipContent>
    </Tooltip>
  );
}
