import dayjs from "dayjs";
import relativeTime from "dayjs/plugin/relativeTime";
import { useTranslation } from "react-i18next";
import {
  PiArrowCounterClockwiseBold,
  PiArrowsLeftRightBold,
  PiCalendarBlankBold,
  PiCalendarDotsBold,
  PiCalendarXBold,
  PiCaretDownBold,
  PiCheckBold,
  PiClockBold,
  PiEyeSlashBold,
  PiInfoBold,
  PiPencilSimpleBold,
  PiSealCheckBold,
  PiXBold,
} from "react-icons/pi";

import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { UserAvatar } from "@/components/ui/user-avatar";
import { cn } from "@/lib/utils";
import type { ReviewInfo } from "@/types";

import {
  formatShortTime,
  formatTime,
  timeZone,
  usePublishing,
} from "./publishing";

dayjs.extend(relativeTime);

type MarkerKind =
  | "draft"
  | "scheduled"
  | "live"
  | "past"
  | "pending"
  | "review"
  | "changes"
  | "expired"
  | "future";

const RINGS: Partial<Record<MarkerKind, string>> = {
  draft: "border-muted-foreground text-muted-foreground",
  pending: "border-warning text-warning",
  review:
    "border-violet-600 text-violet-600 dark:border-violet-400 dark:text-violet-400",
  changes: "border-destructive text-destructive",
  expired: "border-warning text-warning",
};

/** A step's dot on the timeline: what happened, what holds now, or what
 * is still to come. */
function Marker({ kind }: { kind: MarkerKind }) {
  if (kind === "live" || kind === "past") {
    return (
      <span
        className={cn(
          "size-4.5 shrink-0 rounded-full flex items-center justify-center text-card",
          kind === "live" ? "bg-success" : "bg-muted-foreground",
        )}
      >
        <PiCheckBold className="size-2.5" />
      </span>
    );
  }

  if (kind === "scheduled") {
    return (
      <PiClockBold className="size-4.5 shrink-0 text-blue-600 dark:text-blue-400" />
    );
  }

  if (kind === "future") {
    return (
      <span className="size-4.5 shrink-0 rounded-full border-[1.5px] border-dashed border-muted-foreground/70" />
    );
  }

  return (
    <span
      className={cn(
        "size-4.5 shrink-0 rounded-full border-2 flex items-center justify-center",
        RINGS[kind],
      )}
    >
      <span className="size-1.5 rounded-full bg-current" />
    </span>
  );
}

/** One step of the timeline: its marker, title and, on the right, its
 * date or what the user may do with it. */
function Step({
  kind,
  title,
  quiet = false,
  right,
  last = false,
  children,
  ...props
}: {
  kind: MarkerKind;
  title: React.ReactNode;
  // A step still to come: its title steps back.
  quiet?: boolean;
  right?: React.ReactNode;
  last?: boolean;
  children?: React.ReactNode;
} & Omit<React.ComponentProps<"li">, "title">) {
  return (
    <li className="flex gap-3" {...props}>
      <div className="flex flex-col items-center gap-1 pt-[5px]">
        <Marker kind={kind} />
        {!last && <span className="w-0.5 flex-1 min-h-2.5 rounded bg-border" />}
      </div>
      <div className={cn("flex-1 min-w-0 space-y-2", !last && "pb-3.5")}>
        <div className="flex items-center justify-between gap-2 min-h-7 text-sm">
          <span
            className={cn(
              "flex items-center gap-1.5 min-w-0",
              quiet ? "font-medium text-muted-foreground" : "font-semibold",
            )}
          >
            {title}
          </span>
          {right && (
            <div className="flex items-center gap-0.5 min-w-0">{right}</div>
          )}
        </div>
        {children}
      </div>
    </li>
  );
}

/** A date, with the full date and the time zone on hover. */
function Time({ value, className }: { value: string; className?: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className={cn("truncate", className)}>
          {formatShortTime(value)}
        </span>
      </TooltipTrigger>
      <TooltipContent>
        {formatTime(value)} · {timeZone()}
      </TooltipContent>
    </Tooltip>
  );
}

/** An icon with a hint on hover and focus. */
function Hint({
  text,
  ...props
}: { text: string } & React.ComponentProps<"button">) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label={text}
          className="shrink-0 rounded-full text-muted-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring"
          {...props}
        >
          <PiInfoBold className="size-3.5" />
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-60">{text}</TooltipContent>
    </Tooltip>
  );
}

/** An icon-only button, named by its tooltip. */
function IconAction({
  label,
  children,
  ...props
}: { label: string } & React.ComponentProps<typeof Button>) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label={label} {...props}>
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

/** A step's value as the button that opens its menu. */
function ValueTrigger({
  children,
  ...props
}: React.ComponentProps<typeof Button>) {
  return (
    <DropdownMenuTrigger asChild>
      <Button variant="ghost" size="sm" className="-mr-2.5 min-w-0" {...props}>
        {children}
        <PiCaretDownBold className="text-muted-foreground" />
      </Button>
    </DropdownMenuTrigger>
  );
}

/** Who did something and how long ago, in small type under a step. */
function Byline({
  name,
  initials,
  avatar,
  when,
}: {
  name?: string | null;
  initials?: string | null;
  avatar?: string | null;
  when: string;
}) {
  const { t } = useTranslation();
  const ago = dayjs(when).fromNow();

  return (
    <div className="-mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground min-w-0">
      {name ? (
        <>
          <UserAvatar
            name={name}
            initials={initials}
            src={avatar}
            className="size-4.5"
          />
          <span className="truncate">{name}</span>
          <span className="shrink-0">· {ago}</span>
        </>
      ) : (
        t("publishing.changes.saved", { when: ago })
      )}
    </div>
  );
}

/**
 * The top of the edit page's sidebar on studios with publishing: the
 * object's publishing as a timeline. Each step is something that
 * happened or will happen (published, changes not live yet, going
 * offline) and carries what the user may do about it.
 */
export function PublishingCard() {
  const { t } = useTranslation();
  const publishing = usePublishing();

  if (!publishing) {
    return null;
  }

  const { info, canPublish, isPending } = publishing;
  const { state } = info;
  const review = publishing.review;
  const current =
    review?.current?.status === "open" ||
    review?.current?.status === "changes_requested"
      ? review.current
      : null;
  // Whether it goes live through review: for editors, and for everyone
  // on studios that require it.
  const throughReview = !!review && (!canPublish || review.required);
  // Not live yet and without a date: what is left is publishing it.
  const unplanned = state === "draft" || !info.published_at;
  // When it goes (or went) offline: its date on studios with one (a
  // draft shows it only once it has one).
  const offline =
    (publishing.unpublish && (!unplanned || !!info.unpublish_at)) ||
    // Live content can always be taken offline, also without a date.
    (state === "published" && canPublish);

  const compare = info.pending && (
    <IconAction
      label={t("publishing.changes.compare")}
      onClick={publishing.openCompare}
    >
      <PiArrowsLeftRightBold />
    </IconAction>
  );
  const discard = info.pending && publishing.canDiscard && (
    <IconAction
      label={t("publishing.changes.discard")}
      disabled={isPending}
      onClick={publishing.discardChanges}
    >
      <PiArrowCounterClockwiseBold />
    </IconAction>
  );

  return (
    <section
      className="rounded-lg border bg-card shadow-xs w-full"
      data-testid="publishing-card"
    >
      <div className="px-5 pt-3 pb-1 flex items-center gap-2 min-h-11">
        <h4 className="font-semibold">{t("publishing.title")}</h4>
        {!current && throughReview && !canPublish && (
          <Hint text={t("review.hint")} data-testid="review-hint" />
        )}
      </div>
      <ol className="px-5 pt-2 pb-4 space-y-1">
        {unplanned ? (
          <Step
            kind="draft"
            title={
              <span data-testid="publishing-state">
                {t("publishing.states.draft")}
              </span>
            }
            last={!canPublish && !throughReview && !current && !offline}
          />
        ) : state === "scheduled" ? (
          <Step
            kind="scheduled"
            title={
              <span data-testid="publishing-state">
                {t("publishing.states.scheduled")}
              </span>
            }
            right={
              canPublish ? (
                <DropdownMenu>
                  <ValueTrigger
                    disabled={isPending}
                    data-testid="schedule-menu"
                  >
                    <Time value={info.published_at!} />
                  </ValueTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem
                      className="justify-start"
                      onSelect={publishing.openSchedule}
                    >
                      <PiCalendarDotsBold />
                      {t("publishing.schedule.edit")}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      variant="destructive"
                      className="justify-start"
                      onSelect={publishing.cancelSchedule}
                    >
                      <PiXBold />
                      {t("publishing.cancel_schedule.ok")}
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              ) : (
                <Time value={info.published_at!} className="font-medium" />
              )
            }
            last={!current && !offline}
          />
        ) : (
          <Step
            kind={state === "published" ? "live" : "past"}
            title={
              <span data-testid="publishing-state">
                {t("publishing.states.published")}
              </span>
            }
            right={
              <Time
                value={info.published_at!}
                className="text-muted-foreground"
              />
            }
            last={!info.pending && !current && !offline}
          />
        )}
        {unplanned && (canPublish || throughReview || !!current) && (
          <Step
            kind="future"
            quiet
            title={t("publishing.publish")}
            right={
              throughReview || current?.status === "open" ? (
                <span
                  className="text-muted-foreground"
                  data-testid="after-review"
                >
                  {t("review.after_review")}
                </span>
              ) : canPublish ? (
                <ButtonGroup>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={isPending}
                    onClick={publishing.publishNow}
                    data-testid="card-publish-now"
                  >
                    {t("publishing.publish_now")}
                  </Button>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button
                        variant="outline"
                        size="icon-sm"
                        disabled={isPending}
                        onClick={publishing.openSchedule}
                        aria-label={t("publishing.schedule.open")}
                      >
                        <PiCalendarBlankBold />
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>
                      {t("publishing.schedule.open")}
                    </TooltipContent>
                  </Tooltip>
                </ButtonGroup>
              ) : undefined
            }
            last={!current && !offline}
          />
        )}
        {unplanned && !canPublish && !throughReview && !current && (
          <Step
            kind="future"
            quiet
            title={t("publishing.publish")}
            right={
              <span className="text-muted-foreground">
                {t("publishing.not_scheduled")}
              </span>
            }
            last={!offline}
          />
        )}
        {current ? (
          <ReviewStep
            review={current}
            actions={
              <>
                {compare}
                {discard}
              </>
            }
            last={!offline}
          />
        ) : (
          info.pending && (
            <Step
              kind="pending"
              title={
                <>
                  <span className="leading-tight">
                    {t("publishing.changes.title")}
                  </span>
                  <Hint text={t("publishing.changes.hint")} />
                </>
              }
              right={
                <>
                  {compare}
                  {discard}
                </>
              }
              last={!offline}
              data-testid="pending-changes"
            >
              <Byline
                name={info.pending.edited_by}
                when={info.pending.edited_at}
              />
            </Step>
          )
        )}
        {offline &&
          (state === "expired" ? (
            <Step
              kind="expired"
              title={
                <span data-testid="publishing-state">
                  {t("publishing.states.expired")}
                </span>
              }
              right={
                info.unpublish_at && (
                  <Time
                    value={info.unpublish_at}
                    className="text-muted-foreground"
                  />
                )
              }
              last
            />
          ) : (
            <Step
              kind="future"
              quiet
              title={t("publishing.offline.title")}
              right={<OfflineValue />}
              last
            />
          ))}
      </ol>
    </section>
  );
}

/** When the object goes offline, as the control that changes it: a menu
 * for live content, the schedule for scheduled content. */
function OfflineValue() {
  const { t } = useTranslation();
  const publishing = usePublishing()!;
  const { info, canPublish, isPending } = publishing;
  const value = info.unpublish_at ? (
    <Time value={info.unpublish_at} />
  ) : (
    <span className="font-normal text-muted-foreground">
      {t("publishing.never")}
    </span>
  );

  if (!canPublish || info.state === "draft") {
    return <span className="font-medium min-w-0 flex">{value}</span>;
  }

  if (info.state === "scheduled") {
    return (
      <Button
        variant="ghost"
        size="sm"
        className="-mr-2.5 min-w-0"
        disabled={isPending}
        onClick={publishing.openSchedule}
        aria-label={t("publishing.schedule.edit")}
      >
        {value}
        <PiPencilSimpleBold className="text-muted-foreground" />
      </Button>
    );
  }

  return (
    <DropdownMenu>
      <ValueTrigger disabled={isPending} data-testid="offline-menu">
        {value}
      </ValueTrigger>
      <DropdownMenuContent align="end">
        {publishing.unpublish && (
          <>
            <DropdownMenuItem
              className="justify-start"
              onSelect={publishing.openUnpublishDate}
            >
              <PiCalendarDotsBold />
              {t(
                info.unpublish_at
                  ? "publishing.offline.change"
                  : "publishing.offline.choose",
              )}
            </DropdownMenuItem>
            {info.unpublish_at && (
              <DropdownMenuItem
                className="justify-start"
                onSelect={publishing.removeUnpublishDate}
              >
                <PiCalendarXBold />
                {t("publishing.unpublish_date.remove")}
              </DropdownMenuItem>
            )}
            <DropdownMenuSeparator />
          </>
        )}
        <DropdownMenuItem
          variant="destructive"
          className="justify-start"
          onSelect={publishing.unpublishNow}
        >
          <PiEyeSlashBold />
          {t("publishing.offline.now")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** The object's request in review, or the changes asked for. */
function ReviewStep({
  review,
  actions,
  last,
}: {
  review: ReviewInfo;
  // Compare and discard, for a live object's changes in review.
  actions?: React.ReactNode;
  last: boolean;
}) {
  const { t } = useTranslation();
  const publishing = usePublishing()!;
  const controls = publishing.review!;
  const submitter = review.submitted_by;
  const changes = review.status === "changes_requested";
  // Comments hold the notes when the studio has them.
  const note = changes
    ? review.decision_note
    : controls.comments
      ? ""
      : review.note;
  // Whose turn it is: who asked for changes, or the reviewer asked.
  const other = changes ? review.decided_by : review.reviewer;

  return (
    <Step
      kind={changes ? "changes" : "review"}
      title={
        <span className="leading-tight" data-testid="review-state">
          {t(
            changes
              ? "review.states.changes_requested"
              : review.live
                ? "review.states.changes_in_review"
                : "review.states.open",
          )}
        </span>
      }
      right={actions}
      last={last}
      data-testid="review-section"
    >
      <Byline
        name={review.mine ? t("review.you") : submitter?.name}
        initials={submitter?.initials}
        avatar={submitter?.avatar}
        when={review.submitted_at}
      />
      {(other || !changes) && (
        <div className="text-xs text-muted-foreground truncate">
          {t(changes ? "review.reviewed_by" : "review.reviewer")}
          {": "}
          {other?.name ?? t("review.anyone")}
        </div>
      )}
      {note && (
        <p
          className="rounded-md border bg-muted px-3 py-2 text-sm whitespace-pre-wrap break-words"
          data-testid="review-note"
        >
          {note}
        </p>
      )}
      {(review.can_approve || (review.can_withdraw && !changes)) && (
        <div className="flex gap-2">
          {review.can_approve && (
            <Button
              variant="outline"
              size="sm"
              className="flex-1"
              disabled={publishing.isPending}
              onClick={controls.openReview}
            >
              <PiSealCheckBold />
              {t("review.review")}
            </Button>
          )}
          {review.can_withdraw && !changes && (
            <Button
              variant="outline"
              size="sm"
              className="flex-1"
              disabled={publishing.isPending}
              onClick={controls.withdraw}
              data-testid="review-withdraw"
            >
              {t("review.withdraw.ok")}
            </Button>
          )}
        </div>
      )}
    </Step>
  );
}
