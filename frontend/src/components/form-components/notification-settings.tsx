import * as R from "ramda";
import { useFormContext } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { NotificationSettings } from "@/components/notifications/notification-settings";
import { useNotificationsEnabled } from "@/hooks/use-notifications";

/**
 * The NotificationSettings form component: on a user's edit page, that
 * user's notification settings, saved as they change (not with the
 * form). The backend shows its tab to superusers only. A user who is
 * not saved yet has no settings.
 */
export function NotificationSettingsComponent() {
  const { t } = useTranslation();
  const form = useFormContext();
  const id = form.watch("id");
  const enabled = useNotificationsEnabled();

  if (!enabled) {
    return null;
  }

  if (R.isNil(id)) {
    return (
      <p className="text-sm text-muted-foreground">
        {t("notifications.settings.user_unsaved")}
      </p>
    );
  }

  return (
    // Edge to edge in the form set's card.
    <div className="-m-5">
      <NotificationSettings userId={id} embedded>
        {({ status, body }) => (
          <>
            <div className="flex items-center gap-4 px-4 py-3 border-b">
              <p className="flex-1 text-sm text-muted-foreground">
                {t("notifications.settings.user_intro")}
              </p>
              {status}
            </div>
            {body}
          </>
        )}
      </NotificationSettings>
    </div>
  );
}
