import dayjs from "dayjs";
import localizedFormat from "dayjs/plugin/localizedFormat";
import relativeTime from "dayjs/plugin/relativeTime";
import { useTranslation } from "react-i18next";
import {
  PiDesktopBold,
  PiDeviceMobileBold,
  PiDeviceTabletBold,
  PiSignOutBold,
} from "react-icons/pi";
import { toast } from "sonner";

import { Card } from "@/components/analytics/parts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import useConfirmDialog from "@/hooks/use-confirm-dialog";
import {
  type ProfileSession,
  useEndOtherSessions,
  useEndSession,
  useSessions,
} from "@/hooks/use-profile";
import { getErrorMessage } from "@/lib/utils";

dayjs.extend(relativeTime);
dayjs.extend(localizedFormat);

// A session used in the last five minutes counts as active now, the
// interval the server records activity in.
const ACTIVE_NOW_MS = 5 * 60 * 1000;

const DEVICE_ICONS = {
  desktop: PiDesktopBold,
  phone: PiDeviceMobileBold,
  tablet: PiDeviceTabletBold,
};

/**
 * Where the user is logged in, from the sessions app: this session
 * first, the others with a Log out button each, and Log out everywhere
 * else in the header.
 */
export function SessionsCard() {
  const { t } = useTranslation();
  const confirm = useConfirmDialog();
  const { data: sessions, isError } = useSessions();
  const { mutateAsync: endOthers, isPending } = useEndOtherSessions();
  const others = sessions?.filter((session) => !session.current) ?? [];

  async function logOutOthers() {
    const count = others.length;
    const confirmed = await confirm({
      title: t("profile.sessions.confirm_title"),
      description: t("profile.sessions.confirm_description", { count }),
      okText: t("profile.sessions.confirm_ok", { count }),
    });

    if (!confirmed) return;

    try {
      const ended = await endOthers();
      toast.success(t("profile.sessions.ended_others", { count: ended }));
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  }

  return (
    <Card
      title={t("profile.sessions.title")}
      action={
        others.length > 0 && (
          <Button
            size="sm"
            variant="outline"
            isLoading={isPending}
            onClick={logOutOthers}
          >
            {t("profile.sessions.log_out_others")}
          </Button>
        )
      }
    >
      <div className="border-t">
        <p className="px-4 pt-3 text-sm text-muted-foreground">
          {t("profile.sessions.description")}
        </p>
        {isError ? (
          <p className="p-4 text-sm text-destructive">
            {t("profile.sessions.error")}
          </p>
        ) : !sessions ? (
          <div aria-busy className="p-4 space-y-3">
            {[0, 1].map((i) => (
              <div key={i} className="h-10 rounded bg-muted animate-pulse" />
            ))}
          </div>
        ) : (
          <ul className="divide-y">
            {sessions.map((session) => (
              <SessionRow key={session.id} session={session} />
            ))}
          </ul>
        )}
        {sessions && others.length === 0 && (
          <p className="px-4 pb-4 -mt-1 text-sm text-muted-foreground">
            {t("profile.sessions.only_here")}
          </p>
        )}
      </div>
    </Card>
  );
}

function SessionRow({ session }: { session: ProfileSession }) {
  const { t } = useTranslation();
  const { mutateAsync: end, isPending } = useEndSession();
  const Icon = DEVICE_ICONS[session.device] ?? PiDesktopBold;
  const lastActive = dayjs(session.last_active_at);
  const activeNow = session.current || dayjs().diff(lastActive) < ACTIVE_NOW_MS;
  const meta = [
    session.ip_address,
    t("profile.sessions.logged_in", {
      date: dayjs(session.created_at).format("ll"),
    }),
    activeNow
      ? t("profile.sessions.active_now")
      : t("profile.sessions.active", { when: lastActive.fromNow() }),
  ].filter(Boolean);

  async function logOut() {
    try {
      await end(session.id);
      toast.success(t("profile.sessions.ended"));
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  }

  return (
    <li className="flex items-center gap-3 px-4 py-3">
      <div className="size-9 shrink-0 rounded-md bg-muted text-muted-foreground flex items-center justify-center">
        <Icon className="size-5" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-medium truncate">{session.label}</span>
          {session.current && (
            <Badge tone="blue">{t("profile.sessions.this_device")}</Badge>
          )}
        </div>
        <div
          className="text-sm text-muted-foreground truncate"
          title={t("profile.sessions.last_active", {
            date: lastActive.format("LLL"),
          })}
        >
          {meta.join(" · ")}
        </div>
      </div>
      {!session.current && (
        <Button
          size="sm"
          variant="outline"
          isLoading={isPending}
          onClick={logOut}
          aria-label={t("profile.sessions.log_out_label", {
            label: session.label,
          })}
        >
          <PiSignOutBold />
          {t("profile.sessions.log_out")}
        </Button>
      )}
    </li>
  );
}
