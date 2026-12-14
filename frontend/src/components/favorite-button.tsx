import { useTranslation } from "react-i18next";
import { PiStarBold, PiStarFill } from "react-icons/pi";

import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useFavorites } from "@/hooks/use-favorites";
import { cn } from "@/lib/utils";

/**
 * The star that adds a model (objectId null) or an object to the
 * editor's favorites, or takes it out. Renders nothing when favorites
 * are off. `size="xs"` is the small one beside a main menu row.
 */
export function FavoriteButton({
  model,
  objectId,
  title,
  size = "sm",
  className,
}: {
  model: string;
  objectId: string | null;
  // Shown in the menu (kept with the favorite in the browser).
  title: string;
  size?: "sm" | "xs";
  className?: string;
}) {
  const { t } = useTranslation();
  const { enabled, isFavorite, toggle } = useFavorites();

  if (!enabled) {
    return null;
  }

  const starred = isFavorite(model, objectId);
  const label = starred
    ? t("favorites.remove_named", { name: title })
    : t("favorites.add_named", { name: title });

  const button = (
    <Button
      type="button"
      variant="ghost"
      size={size === "xs" ? "icon-xs" : "icon-sm"}
      aria-label={label}
      aria-pressed={starred}
      className={cn(
        "shrink-0",
        starred ? "text-foreground" : "text-muted-foreground",
        size === "xs" && "size-6",
        className,
      )}
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
        toggle(model, objectId, title);
      }}
    >
      {starred ? <PiStarFill /> : <PiStarBold />}
    </Button>
  );

  return (
    <Tooltip>
      <TooltipTrigger asChild>{button}</TooltipTrigger>
      <TooltipContent side={size === "xs" ? "right" : "bottom"}>
        {starred ? t("favorites.remove") : t("favorites.add")}
      </TooltipContent>
    </Tooltip>
  );
}
