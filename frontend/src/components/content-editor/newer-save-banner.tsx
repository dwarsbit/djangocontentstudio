import dayjs from "dayjs";
import relativeTime from "dayjs/plugin/relativeTime";
import { useTranslation } from "react-i18next";
import { PiArrowsClockwiseBold } from "react-icons/pi";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { SavedMarker } from "@/lib/conflicts";
import type { Model } from "@/types";

import { useSaverName } from "./conflict-names";

dayjs.extend(relativeTime);

/**
 * Above the form: someone else saved the object while it is open here. Get their changes loads them into the fields this
 * editor did not change, and asks about the fields both changed.
 */
export function NewerSaveBanner({
  model,
  saved,
  dirty,
  loading,
  onGet,
  onDismiss,
}: {
  model: Model;
  saved: SavedMarker;
  // Whether the form has unsaved changes.
  dirty: boolean;
  loading: boolean;
  onGet(): void;
  onDismiss(): void;
}) {
  const { t } = useTranslation();
  const saverName = useSaverName();
  const object = model.verbose_name;
  const when = saved.at ? dayjs(saved.at).fromNow() : null;
  const title = saved.own
    ? t("conflicts.banner_title_own", { object, when })
    : t("conflicts.banner_title", {
        name: saverName(saved, true),
        object,
        when,
      });

  return (
    <Alert variant="warning" className="mb-6" data-testid="newer-save-banner">
      <PiArrowsClockwiseBold />
      <AlertTitle className="line-clamp-none">{title}</AlertTitle>
      <AlertDescription>
        <p>
          {dirty
            ? t("conflicts.banner_dirty")
            : t("conflicts.banner_clean", { object })}
        </p>
        <div className="flex flex-wrap gap-2 mt-2">
          <Button size="sm" onClick={onGet} disabled={loading}>
            {t("conflicts.get_changes")}
          </Button>
          <Button size="sm" variant="ghost" onClick={onDismiss}>
            {t("conflicts.dismiss")}
          </Button>
        </div>
      </AlertDescription>
    </Alert>
  );
}
