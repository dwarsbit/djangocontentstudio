import { useTranslation } from "react-i18next";

import type { SavedMarker } from "@/lib/conflicts";
import type { Model } from "@/types";

/**
 * Who saved: "Ben", "you, in another tab" or "someone else"; start: for
 * the start of a sentence ("Someone else").
 */
export function useSaverName() {
  const { t } = useTranslation();

  return (saved: SavedMarker | null, start = false) =>
    saved?.own
      ? t("conflicts.you_elsewhere")
      : (saved?.user?.name ??
        t(start ? "conflicts.someone_start" : "conflicts.someone"));
}

export function fieldLabel(model: Model, name: string) {
  const label = model.fields[name]?.verbose_name ?? name;
  return label.charAt(0).toUpperCase() + label.slice(1);
}
