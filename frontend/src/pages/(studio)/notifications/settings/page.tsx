import { useTranslation } from "react-i18next";
import { PiBellBold } from "react-icons/pi";

import { NotificationSettings } from "@/components/notifications/notification-settings";
import { PageBody, PageHeader } from "@/components/ui/page-header";

/** The current user's notification settings. */
export function NotificationSettingsPage() {
  const { t } = useTranslation();

  return (
    <NotificationSettings>
      {({ status, body }) => (
        <>
          <PageHeader
            icon={<PiBellBold />}
            title={t("notifications.settings.title")}
            description={t("notifications.settings.description")}
            actions={status}
          />
          <PageBody>{body}</PageBody>
        </>
      )}
    </NotificationSettings>
  );
}
