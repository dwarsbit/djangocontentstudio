import dayjs from "dayjs";
import relativeTime from "dayjs/plugin/relativeTime";
import {
  type FormEvent,
  type ReactNode,
  useEffect,
  useId,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import {
  PiArrowRightBold,
  PiArrowsClockwiseBold,
  PiBugBold,
  PiCheckCircleBold,
  PiClockBold,
  PiCubeBold,
  PiPlayCircleBold,
  PiPulseBold,
  PiRepeatBold,
  PiStackBold,
  PiTerminalWindowBold,
  PiWarningBold,
  PiXCircleBold,
} from "react-icons/pi";
import { Link } from "react-router";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageBody, PageHeader } from "@/components/ui/page-header";
import { Spinner } from "@/components/ui/spinner";
import {
  type CommandRunStatus,
  isCommandBusy,
  type MaintenanceCommand,
  type RecentError,
  type RecentErrors as RecentErrorsData,
  type RecurringTask,
  type ServiceStatus,
  type StatusService,
  type StatusTask,
  type StatusTasks,
  type SystemStatus,
  useCommandCounts,
  useMaintenanceCommands,
  useRecentErrors,
  useRefreshStatus,
  useRunCommand,
  useStatusEnabled,
  useStatusTasks,
  useSystemStatus,
} from "@/hooks/use-status";
import { formatNumber } from "@/lib/format-number";
import { cn, getErrorMessage } from "@/lib/utils";

dayjs.extend(relativeTime);

type TaskFilter = "all" | "pending" | "finished";

const DOT: Record<ServiceStatus, string> = {
  ok: "bg-success",
  degraded: "bg-warning",
  down: "bg-destructive",
  unknown: "bg-muted-foreground/60",
};

const MESSAGE: Record<ServiceStatus, string> = {
  ok: "text-muted-foreground",
  degraded: "text-warning",
  down: "text-destructive",
  unknown: "text-muted-foreground",
};

/** The time now, updated so that "12 seconds ago" keeps counting. */
function useNow(interval = 10_000) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), interval);

    return () => clearInterval(timer);
  }, [interval]);

  return now;
}

/** A check's time: "3 ms" or "2.4 s". */
function formatElapsed(ms: number) {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

/** A run's time: "42 s", "3 min" or "1 h 5 min". */
function formatSeconds(seconds: number) {
  if (seconds < 60) {
    return `${seconds} s`;
  }
  if (seconds < 3600) {
    return `${Math.round(seconds / 60)} min`;
  }

  return `${Math.floor(seconds / 3600)} h ${Math.round((seconds % 3600) / 60)} min`;
}

/**
 * The system status page, opened from the user menu: the services the
 * site depends on, the tasks that wait, run or finished, and the
 * recurring tasks. Services are checked when the page opens and on
 * Refresh; the tasks keep themselves up to date.
 */
export function StatusPage() {
  const { t } = useTranslation();
  const enabled = useStatusEnabled();
  const { data: status, isError } = useSystemStatus();
  const { data: tasks } = useStatusTasks();
  const { data: errors } = useRecentErrors();
  const refresh = useRefreshStatus();
  const now = useNow();

  return (
    <div className="flex-1 min-h-0 flex flex-col">
      <PageHeader
        icon={<PiPulseBold />}
        title={t("status.title")}
        actions={
          <>
            {status && (
              <span className="text-sm text-muted-foreground max-sm:hidden">
                {t("status.checked", {
                  when: dayjs(status.checked_at).from(dayjs(now)),
                })}
              </span>
            )}
            <Button
              variant="outline"
              disabled={refresh.isPending}
              onClick={() => refresh.mutate()}
            >
              <PiArrowsClockwiseBold
                className={cn(refresh.isPending && "animate-spin")}
              />
              {t("status.refresh")}
            </Button>
          </>
        }
      />
      <PageBody className="space-y-5">
        {isError || !enabled ? (
          <EmptyState
            illustration="unavailable"
            title={t("status.unavailable_title")}
            description={t("status.unavailable_description")}
          />
        ) : (
          <>
            <Overview status={status} tasks={tasks} />
            <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] items-start">
              <div className="space-y-5 min-w-0">
                <Services status={status} />
                <Maintenance now={now} />
                <RecentErrors errors={errors} now={now} />
              </div>
              <div className="space-y-5 min-w-0">
                <RecentTasks tasks={tasks} now={now} />
                <RecurringTasks tasks={tasks} now={now} />
              </div>
            </div>
          </>
        )}
      </PageBody>
    </div>
  );
}

function Card({
  title,
  description,
  aside,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-lg border bg-card shadow-xs overflow-hidden">
      <div className="flex items-start gap-3 px-4 py-3">
        <div className="flex-1 min-w-0">
          <h2 className="font-semibold">{title}</h2>
          {description && (
            <div className="text-xs text-muted-foreground">{description}</div>
          )}
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div aria-busy className="border-t">
      {Array.from({ length: rows }, (_, idx) => (
        <div key={idx} className="flex items-center gap-3 px-4 py-3">
          <div className="size-8 rounded-md bg-muted animate-pulse" />
          <div className="flex-1 space-y-1.5">
            <div className="h-3 w-1/3 rounded bg-muted animate-pulse" />
            <div className="h-2.5 w-1/2 rounded bg-muted animate-pulse" />
          </div>
        </div>
      ))}
    </div>
  );
}

function operational(services: StatusService[]) {
  // Services that are not checked are not counted.
  const checked = services.filter((service) => service.status !== "unknown");

  return {
    ok: checked.filter((service) => service.status === "ok").length,
    total: checked.length,
  };
}

/** The verdict in one card, with the three numbers that back it. */
function Overview({
  status,
  tasks,
}: {
  status?: SystemStatus;
  tasks?: StatusTasks;
}) {
  const { t } = useTranslation();

  if (!status) {
    return (
      <section
        aria-busy
        className="rounded-lg border bg-card shadow-xs h-[86px] animate-pulse"
      />
    );
  }

  const { ok, total } = operational(status.services);
  const troubled = status.services.filter(
    (service) => service.status === "down" || service.status === "degraded",
  );
  const failed = tasks?.counts.failed ?? 0;
  const Icon =
    status.status === "down"
      ? PiXCircleBold
      : status.status === "degraded"
        ? PiWarningBold
        : PiCheckCircleBold;

  const title =
    status.status === "down"
      ? t("status.overview.down", {
          count: troubled.filter((s) => s.status === "down").length,
        })
      : status.status === "degraded"
        ? t("status.overview.degraded", { count: troubled.length })
        : t("status.overview.ok");

  const lines = [
    troubled.length > 0
      ? troubled
          .slice(0, 2)
          .map((service) =>
            service.message
              ? `${service.label}: ${service.message}`
              : `${service.label}.`,
          )
          .join(" ")
      : t("status.overview.ok_description"),
    failed > 0 ? t("status.overview.failed_tasks", { count: failed }) : null,
  ].filter(Boolean);

  return (
    <section
      data-status={status.status}
      className="rounded-lg border bg-card shadow-xs px-4 py-4 flex flex-wrap items-center gap-x-6 gap-y-4"
    >
      <div className="flex items-center gap-3 flex-1 min-w-64">
        <span
          className={cn(
            "size-10 shrink-0 rounded-full flex items-center justify-center [&_svg]:size-5",
            status.status === "down"
              ? "bg-destructive/10 text-destructive"
              : status.status === "degraded"
                ? "bg-warning/15 text-warning"
                : "bg-success/10 text-success",
          )}
        >
          <Icon />
        </span>
        <div className="min-w-0">
          <div className="text-base font-semibold">{title}</div>
          <div className="text-sm text-muted-foreground">{lines.join(" ")}</div>
        </div>
      </div>
      <dl className="flex divide-x">
        <Figure
          value={t("status.of", { count: ok, total })}
          label={t("status.figures.services")}
        />
        <Figure
          value={tasks ? String(tasks.counts.pending) : "–"}
          label={t("status.figures.pending")}
        />
        <Figure
          value={tasks ? String(tasks.counts.failed) : "–"}
          label={t("status.figures.failed")}
        />
      </dl>
    </section>
  );
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="px-4 first:pl-0 last:pr-0 sm:first:pl-4 sm:first:border-l">
      <dd className="text-base font-semibold tabular-nums">{value}</dd>
      <dt className="text-xs text-muted-foreground">{label}</dt>
    </div>
  );
}

function Services({ status }: { status?: SystemStatus }) {
  const { t } = useTranslation();
  const groups: { name: string; services: StatusService[] }[] = [];

  for (const service of status?.services ?? []) {
    const group = groups.find((candidate) => candidate.name === service.group);

    if (group) {
      group.services.push(service);
    } else {
      groups.push({ name: service.group, services: [service] });
    }
  }

  const counts = status ? operational(status.services) : null;

  return (
    <Card
      title={t("status.services.title")}
      description={t("status.services.description")}
      aside={
        counts && (
          <span className="text-xs text-muted-foreground shrink-0 pt-0.5">
            {t("status.services.operational", {
              count: counts.ok,
              total: counts.total,
            })}
          </span>
        )
      }
    >
      {!status ? (
        <Loading rows={6} />
      ) : (
        groups.map((group) => (
          <div key={group.name} role="group" aria-label={group.name}>
            {group.name && (
              <div className="border-t bg-muted/50 px-4 py-1.5 text-xs font-medium text-muted-foreground">
                {group.name}
              </div>
            )}
            <ul>
              {group.services.map((service) => (
                <ServiceRow key={service.key} service={service} />
              ))}
            </ul>
          </div>
        ))
      )}
    </Card>
  );
}

function ServiceRow({ service }: { service: StatusService }) {
  const { t } = useTranslation();
  const detail = [
    service.detail,
    // How long the check took, when it is worth a number.
    (service.status === "ok" || service.status === "degraded") &&
    service.duration > 0
      ? formatElapsed(service.duration)
      : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <li
      data-status={service.status}
      className="border-t px-4 py-3 flex items-start gap-3"
    >
      <span
        aria-hidden
        className="size-8 shrink-0 rounded-md border bg-muted text-muted-foreground flex items-center justify-center [&_svg]:size-4 [&_span]:text-base"
      >
        {service.icon ? <span className={service.icon} /> : <PiCubeBold />}
      </span>
      <div className="flex-1 min-w-0">
        <div className="font-medium">
          <ServiceLabel service={service} />
        </div>
        {detail && (
          <div className="text-xs text-muted-foreground">{detail}</div>
        )}
        {service.message && (
          <div className={cn("text-xs mt-0.5", MESSAGE[service.status])}>
            {service.message}
          </div>
        )}
      </div>
      <Badge variant="secondary" className="gap-1.5 pl-1.5 shrink-0 mt-0.5">
        <span className={cn("size-1.5 rounded-full", DOT[service.status])} />
        {t(`status.service_status.${service.status}`)}
      </Badge>
    </li>
  );
}

/** A service's name: a link when it has a url. */
function ServiceLabel({ service }: { service: StatusService }) {
  if (!service.url) {
    return service.label;
  }

  const className =
    "underline-offset-4 hover:underline outline-none focus-visible:underline";

  return /^https?:\/\//i.test(service.url) ? (
    <a
      href={service.url}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
    >
      {service.label}
    </a>
  ) : (
    <Link to={`/${service.url.replace(/^\//, "")}`} className={className}>
      {service.label}
    </Link>
  );
}

/** The viewer's latest error reports (email mode with notifications). */
function RecentErrors({
  errors,
  now,
}: {
  errors?: RecentErrorsData;
  now: number;
}) {
  const { t } = useTranslation();

  if (!errors?.enabled) {
    return null;
  }

  return (
    <Card
      title={t("status.errors.title")}
      description={t("status.errors.description")}
    >
      {errors.errors.length === 0 ? (
        <div className="border-t px-4 py-8 text-center text-sm text-muted-foreground">
          {t("status.errors.empty")}
        </div>
      ) : (
        <ul>
          {errors.errors.map((error) => (
            <RecentErrorRow key={error.id} error={error} now={now} />
          ))}
        </ul>
      )}
      <div className="border-t px-4 py-2.5 text-xs">
        <Link
          to={`/notifications?event=${encodeURIComponent("error_reports.server_error")}`}
          className="inline-flex items-center gap-1 text-muted-foreground underline-offset-4 hover:underline hover:text-foreground"
        >
          {t("status.errors.all")}
          <PiArrowRightBold />
        </Link>
      </div>
    </Card>
  );
}

function RecentErrorRow({ error, now }: { error: RecentError; now: number }) {
  const { t } = useTranslation();

  return (
    <li
      data-read={error.read || undefined}
      className="border-t px-4 py-3 flex items-start gap-3"
    >
      <span
        aria-hidden
        className="size-8 shrink-0 rounded-md border bg-destructive/10 text-destructive flex items-center justify-center [&_svg]:size-4"
      >
        <PiBugBold />
      </span>
      <div className="flex-1 min-w-0">
        <div className={cn("break-words", !error.read && "font-semibold")}>
          {error.title}
        </div>
        <div className="text-xs text-muted-foreground break-all">
          {error.logger}
        </div>
      </div>
      <div className="text-right shrink-0 space-y-1">
        <div className="text-xs text-muted-foreground">
          {dayjs(error.last_seen).from(dayjs(now))}
        </div>
        {error.count > 1 && (
          <Badge variant="secondary" className="tabular-nums">
            {t("status.errors.count", { count: error.count })}
          </Badge>
        )}
      </div>
    </li>
  );
}

function RecentTasks({ tasks, now }: { tasks?: StatusTasks; now: number }) {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<TaskFilter>("all");

  if (tasks && !tasks.connected) {
    return (
      <Card
        title={t("status.tasks.title")}
        description={t("status.tasks.description")}
      >
        <EmptyState
          className="border-t py-10"
          icon={<PiStackBold />}
          title={t("status.tasks.disconnected_title")}
          description={t("status.tasks.disconnected_description")}
        />
      </Card>
    );
  }

  const pending = tasks?.pending ?? [];
  const finished = tasks?.finished ?? [];
  const rows =
    filter === "pending"
      ? pending
      : filter === "finished"
        ? finished
        : [...pending, ...finished];
  const filters: [TaskFilter, number][] = [
    ["all", pending.length + finished.length],
    ["pending", pending.length],
    ["finished", finished.length],
  ];

  return (
    <Card
      title={t("status.tasks.title")}
      description={t("status.tasks.description")}
    >
      <div
        role="group"
        aria-label={t("status.tasks.filter")}
        className="flex flex-wrap gap-1.5 px-4 pb-3"
      >
        {filters.map(([key, count]) => (
          <button
            key={key}
            type="button"
            aria-pressed={filter === key}
            onClick={() => setFilter(key)}
            className={cn(
              "h-6 rounded-full border px-2.5 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer outline-none focus-visible:ring-3 focus-visible:ring-ring",
              filter === key
                ? "bg-secondary border-transparent text-secondary-foreground"
                : "text-muted-foreground hover:bg-accent",
            )}
          >
            {t(`status.tasks.filters.${key}`)}
            <span className="tabular-nums opacity-70">{count}</span>
          </button>
        ))}
      </div>
      {tasks?.errors.map((error) => (
        <div
          key={error}
          role="alert"
          className="border-t px-4 py-2 text-xs text-destructive"
        >
          {t("status.tasks.error", { error })}
        </div>
      ))}
      {!tasks ? (
        <Loading />
      ) : rows.length === 0 ? (
        <div className="border-t px-4 py-8 text-center text-sm text-muted-foreground">
          {t(`status.tasks.empty.${filter}`)}
        </div>
      ) : (
        <>
          <ul>
            {rows.map((task, idx) => (
              <TaskRow key={idx} task={task} now={now} />
            ))}
          </ul>
          <div className="border-t bg-muted/50 px-4 py-2 text-xs text-muted-foreground">
            {t("status.tasks.footer", { count: rows.length })}
          </div>
        </>
      )}
    </Card>
  );
}

function TaskRow({ task, now }: { task: StatusTask; now: number }) {
  const { t } = useTranslation();
  const when = task.at ? dayjs(task.at).from(dayjs(now)) : null;

  return (
    <li data-status={task.status} className="border-t px-4 py-3 space-y-1">
      <div className="flex items-start justify-between gap-3">
        <div className="font-medium min-w-0 break-words">{task.title}</div>
        <Badge variant="secondary" className="gap-1.5 pl-1.5 shrink-0">
          {task.status === "RUNNING" ? (
            <Spinner className="size-3" />
          ) : (
            <span
              className={cn("size-1.5 rounded-full", {
                "bg-success": task.status === "SUCCESS",
                "bg-destructive": task.status === "FAILURE",
                "bg-muted-foreground/60":
                  task.status === "QUEUED" || task.status === "SCHEDULED",
              })}
            />
          )}
          {t(`status.task_status.${task.status}`)}
        </Badge>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 items-center text-xs text-muted-foreground empty:hidden">
        {task.source && <span>{task.source}</span>}
        {when && (
          <span className="inline-flex items-center gap-1">
            <PiClockBold />
            {task.status === "RUNNING"
              ? t("status.tasks.started", { when })
              : when}
          </span>
        )}
        {task.duration != null && (
          <span className="inline-flex items-center gap-1">
            <PiPlayCircleBold />
            {formatSeconds(task.duration)}
          </span>
        )}
      </div>
      {task.error_message && task.status === "FAILURE" && (
        <div className="text-xs text-destructive break-words">
          {task.error_message}
        </div>
      )}
    </li>
  );
}

function RecurringTasks({ tasks, now }: { tasks?: StatusTasks; now: number }) {
  const { t } = useTranslation();

  // Without a task backend and without registered tasks there is
  // nothing to say; the card above explains.
  if (tasks && !tasks.connected && tasks.recurring.length === 0) {
    return null;
  }

  return (
    <Card
      title={t("status.recurring.title")}
      description={t("status.recurring.description")}
    >
      {!tasks ? (
        <Loading />
      ) : tasks.recurring.length === 0 ? (
        <div className="border-t px-4 py-8 text-center text-sm text-muted-foreground">
          {t("status.recurring.empty")}
        </div>
      ) : (
        <ul>
          {tasks.recurring.map((task, idx) => (
            <RecurringRow key={task.key ?? idx} task={task} now={now} />
          ))}
        </ul>
      )}
    </Card>
  );
}

function RecurringRow({ task, now }: { task: RecurringTask; now: number }) {
  const { t } = useTranslation();
  const running = task.last_status === "RUNNING";
  const failed = task.last_status === "FAILURE";
  const last = task.last_run_at
    ? dayjs(task.last_run_at).from(dayjs(now))
    : null;

  return (
    <li
      data-overdue={task.overdue || undefined}
      className="border-t px-4 py-3 space-y-1"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="font-medium break-words">{task.title}</div>
          <div className="flex flex-wrap gap-x-3 gap-y-1 items-center text-xs text-muted-foreground empty:hidden">
            {task.source && <span>{task.source}</span>}
            {task.schedule && (
              <span className="inline-flex items-center gap-1">
                <PiRepeatBold />
                {task.schedule}
              </span>
            )}
          </div>
        </div>
        <div className="text-right shrink-0 space-y-1">
          {task.next_run_at && (
            <div className={cn("font-medium", task.overdue && "text-warning")}>
              {task.overdue
                ? t("status.recurring.due", {
                    when: dayjs(task.next_run_at).from(dayjs(now)),
                  })
                : t("status.recurring.next", {
                    when: dayjs(task.next_run_at).from(dayjs(now)),
                  })}
            </div>
          )}
          <div className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            {running ? (
              <>
                <Spinner className="size-3" />
                {t("status.recurring.running")}
              </>
            ) : last ? (
              <>
                <span
                  className={cn(
                    "size-1.5 rounded-full",
                    failed ? "bg-destructive" : "bg-success",
                  )}
                />
                {failed
                  ? t("status.recurring.failed", { when: last })
                  : t("status.recurring.succeeded", { when: last })}
              </>
            ) : (
              t("status.recurring.never")
            )}
          </div>
        </div>
      </div>
      {task.error_message && (failed || !last) && (
        <div className="text-xs text-destructive break-words">
          {task.error_message}
        </div>
      )}
    </li>
  );
}

const RUN_DOT: Record<CommandRunStatus, string> = {
  queued: "bg-muted-foreground/60",
  running: "bg-muted-foreground/60",
  succeeded: "bg-success",
  failed: "bg-destructive",
};

/**
 * The maintenance commands the viewer may run, by group, each with its
 * latest run. Commands with options, or that delete data, ask first.
 */
function Maintenance({ now }: { now: number }) {
  const { t } = useTranslation();
  const { data, refetch } = useMaintenanceCommands();
  const runCommand = useRunCommand();
  const [open, setOpen] = useState<MaintenanceCommand | null>(null);

  if (data && data.commands.length === 0) {
    return null;
  }

  const groups: { name: string; commands: MaintenanceCommand[] }[] = [];

  for (const command of data?.commands ?? []) {
    const group = groups.find((candidate) => candidate.name === command.group);

    if (group) {
      group.commands.push(command);
    } else {
      groups.push({ name: command.group, commands: [command] });
    }
  }

  async function run(
    command: MaintenanceCommand,
    options: Record<string, boolean | number>,
  ) {
    try {
      await runCommand.mutateAsync({ key: command.key, options });
    } catch (e) {
      toast.error(getErrorMessage(e));
      return false;
    }

    if (data?.in_background) {
      toast.success(t("status.maintenance.started", { label: command.label }));
      return true;
    }

    // Without a task backend the run finished in the request.
    const { data: fresh } = await refetch();
    const last = fresh?.commands.find(
      (entry) => entry.key === command.key,
    )?.last_run;

    if (last?.status === "failed") {
      toast.error(t("status.maintenance.failed", { label: command.label }));
    } else {
      toast.success(
        t("status.maintenance.succeeded", { label: command.label }),
      );
    }

    return true;
  }

  return (
    <Card
      title={t("status.maintenance.title")}
      description={
        data?.in_background
          ? t("status.maintenance.description_background")
          : t("status.maintenance.description")
      }
    >
      {!data ? (
        <Loading rows={3} />
      ) : (
        groups.map((group) => (
          <div key={group.name} role="group" aria-label={group.name}>
            {group.name && (
              <div className="border-t bg-muted/50 px-4 py-1.5 text-xs font-medium text-muted-foreground">
                {group.name}
              </div>
            )}
            <ul>
              {group.commands.map((command) => (
                <CommandRow
                  key={command.key}
                  command={command}
                  now={now}
                  starting={
                    runCommand.isPending &&
                    runCommand.variables?.key === command.key
                  }
                  onRun={() =>
                    command.confirm ? setOpen(command) : void run(command, {})
                  }
                />
              ))}
            </ul>
          </div>
        ))
      )}
      <RunCommandDialog
        command={open}
        inBackground={data?.in_background ?? false}
        pending={runCommand.isPending}
        onRun={async (options) => {
          if (open && (await run(open, options))) {
            setOpen(null);
          }
        }}
        onClose={() => setOpen(null)}
      />
    </Card>
  );
}

function CommandRow({
  command,
  now,
  starting,
  onRun,
}: {
  command: MaintenanceCommand;
  now: number;
  starting: boolean;
  onRun(): void;
}) {
  const { t } = useTranslation();
  const [showOutput, setShowOutput] = useState(false);
  const last = command.last_run;
  const busy = isCommandBusy(command);

  return (
    <li
      data-command={command.key}
      className="border-t px-4 py-3 flex items-start gap-3"
    >
      <span
        aria-hidden
        className="size-8 shrink-0 rounded-md border bg-muted text-muted-foreground flex items-center justify-center [&_svg]:size-4 [&_span]:text-base"
      >
        {command.icon ? (
          <span className={command.icon} />
        ) : (
          <PiTerminalWindowBold />
        )}
      </span>
      <div className="flex-1 min-w-0">
        <div className="font-medium">{command.label}</div>
        {command.description && (
          <div className="text-sm text-muted-foreground">
            {command.description}
          </div>
        )}
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          {!last ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="size-1.5 rounded-full bg-muted-foreground/60" />
              {t("status.maintenance.never")}
            </span>
          ) : busy ? (
            <>
              <Badge variant="secondary" className="gap-1.5 pl-1.5">
                <Spinner className="size-3" />
                {t(`status.maintenance.status.${last.status}`)}
              </Badge>
              <span>
                {runLine(t, {
                  key: "started",
                  when: dayjs(last.started_at ?? last.queued_at).from(now),
                  user: last.user,
                })}
              </span>
            </>
          ) : (
            <span
              className={cn(
                "inline-flex items-center gap-1.5",
                last.status === "failed" && "text-destructive",
              )}
            >
              <span
                className={cn("size-1.5 rounded-full", RUN_DOT[last.status])}
              />
              {[
                runLine(t, {
                  key: last.status,
                  when: dayjs(last.finished_at ?? last.queued_at).from(now),
                  user: last.user,
                }),
                last.duration !== null ? formatSeconds(last.duration) : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </span>
          )}
          {last?.output && !busy && (
            <button
              type="button"
              aria-expanded={showOutput}
              className="underline underline-offset-4 hover:text-foreground"
              onClick={() => setShowOutput((shown) => !shown)}
            >
              {showOutput
                ? t("status.maintenance.hide_output")
                : t("status.maintenance.show_output")}
            </button>
          )}
        </div>
        {showOutput && last?.output && !busy && (
          <pre className="mt-2 max-h-64 overflow-auto rounded-md border bg-muted/50 px-3 py-2 font-mono text-xs whitespace-pre-wrap break-words">
            {last.output}
          </pre>
        )}
      </div>
      <Button
        variant="outline"
        size="sm"
        className="shrink-0"
        disabled={busy || starting}
        onClick={onRun}
      >
        {starting && <Spinner className="size-3" />}
        {command.confirm
          ? t("status.maintenance.run_ellipsis")
          : t("status.maintenance.run")}
      </Button>
    </li>
  );
}

/** "Succeeded 3 days ago by Alex Morgan" and the like. */
function runLine(
  t: ReturnType<typeof useTranslation>["t"],
  {
    key,
    when,
    user,
  }: { key: CommandRunStatus | "started"; when: string; user: string | null },
) {
  return user
    ? t(`status.maintenance.line.${key}_by`, { when, user })
    : t(`status.maintenance.line.${key}`, { when });
}

/**
 * Asks before running: the options with how many items they affect, the
 * command line it equals, and a warning when a long run happens in the
 * request.
 */
function RunCommandDialog({
  command,
  inBackground,
  pending,
  onRun,
  onClose,
}: {
  // null when closed.
  command: MaintenanceCommand | null;
  inBackground: boolean;
  pending: boolean;
  onRun(options: Record<string, boolean | number>): void;
  onClose(): void;
}) {
  return (
    <Dialog open={command !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg max-h-[calc(100dvh-2rem)] overflow-y-auto">
        {command && (
          <RunCommandForm
            // A fresh form, with the defaults, each time it opens.
            key={command.key}
            command={command}
            inBackground={inBackground}
            pending={pending}
            onRun={onRun}
            onClose={onClose}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function RunCommandForm({
  command,
  inBackground,
  pending,
  onRun,
  onClose,
}: {
  command: MaintenanceCommand;
  inBackground: boolean;
  pending: boolean;
  onRun(options: Record<string, boolean | number>): void;
  onClose(): void;
}) {
  const { t, i18n } = useTranslation();
  const id = useId();
  const counted = command.options.some((option) => option.counted);
  const { data: counts } = useCommandCounts(counted ? command.key : null);
  const [values, setValues] = useState<Record<string, boolean | number>>(() =>
    Object.fromEntries(
      command.options
        .filter((option) => option.default !== null)
        .map((option) => [option.name, option.default as boolean | number]),
    ),
  );

  const flags = command.options
    .filter((option) => option.flag && values[option.name] !== undefined)
    .flatMap((option) =>
      option.type === "boolean"
        ? values[option.name]
          ? [option.flag]
          : []
        : [`${option.flag} ${values[option.name]}`],
    );
  const total = command.options
    .filter((option) => option.counted && values[option.name] === true)
    .reduce((sum, option) => sum + (counts?.[option.name] ?? 0), 0);
  const nothingTicked =
    command.destructive &&
    command.options.length > 0 &&
    command.options.every(
      (option) => option.type !== "boolean" || !values[option.name],
    );

  function submit(event: FormEvent) {
    event.preventDefault();
    onRun(values);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <DialogHeader>
        <DialogTitle>
          {command.destructive
            ? t("status.maintenance.confirm_title", { label: command.label })
            : command.label}
        </DialogTitle>
        <DialogDescription>
          {command.description}
          {command.destructive && ` ${t("status.maintenance.cannot_undo")}`}
        </DialogDescription>
      </DialogHeader>
      {command.options.length > 0 && (
        <ul
          className={cn(
            command.options.length > 1 && "rounded-lg border divide-y",
          )}
        >
          {command.options.map((option) => (
            <li
              key={option.name}
              className={cn(
                "flex items-start gap-3",
                command.options.length > 1 && "px-3 py-2.5",
              )}
            >
              {option.type === "boolean" ? (
                <Checkbox
                  id={`${id}-${option.name}`}
                  className="mt-0.5"
                  checked={values[option.name] === true}
                  onCheckedChange={(checked) =>
                    setValues((previous) => ({
                      ...previous,
                      [option.name]: checked === true,
                    }))
                  }
                />
              ) : null}
              <div className="flex-1 min-w-0 space-y-0.5">
                <Label htmlFor={`${id}-${option.name}`}>{option.label}</Label>
                {option.help && (
                  <div className="text-xs text-muted-foreground">
                    {option.help}
                  </div>
                )}
                {option.type === "integer" && (
                  <Input
                    id={`${id}-${option.name}`}
                    type="number"
                    min={0}
                    className="mt-1.5 w-32"
                    value={
                      values[option.name] === undefined
                        ? ""
                        : String(values[option.name])
                    }
                    onChange={(event) =>
                      setValues((previous) => {
                        const next = { ...previous };

                        if (event.target.value === "") {
                          delete next[option.name];
                        } else {
                          next[option.name] = Number(event.target.value);
                        }

                        return next;
                      })
                    }
                  />
                )}
              </div>
              {option.counted && (
                <span className="text-sm tabular-nums shrink-0">
                  {counts === undefined ? (
                    <Spinner className="size-3" />
                  ) : counts[option.name] === null ? (
                    "–"
                  ) : (
                    formatNumber(counts[option.name] ?? 0, {
                      format: "full",
                      locale: i18n.language,
                    })
                  )}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {command.command && (
        <div className="flex items-center gap-2 rounded-md border px-3 py-2 font-mono text-xs text-muted-foreground overflow-x-auto">
          <PiTerminalWindowBold className="shrink-0" />
          <code className="whitespace-nowrap">
            manage.py {[command.command, ...flags].join(" ")}
          </code>
        </div>
      )}
      {command.long_running && !inBackground && (
        <Alert variant="warning">
          <PiWarningBold />
          <AlertDescription>
            {t("status.maintenance.long_run")}
          </AlertDescription>
        </Alert>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          {t("status.maintenance.cancel")}
        </Button>
        <Button
          type="submit"
          variant={command.destructive ? "destructive" : "default"}
          disabled={pending || nothingTicked}
        >
          {pending && <Spinner className="size-4" />}
          {command.destructive
            ? counts && counted
              ? t("status.maintenance.delete_count", {
                  count: total,
                  formatted: formatNumber(total, {
                    format: "full",
                    locale: i18n.language,
                  }),
                })
              : t("status.maintenance.delete")
            : t("status.maintenance.run")}
        </Button>
      </DialogFooter>
    </form>
  );
}
