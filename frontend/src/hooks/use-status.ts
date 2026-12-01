import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useDiscover } from "@/hooks/use-discover";
import { useHttp } from "@/hooks/use-http";
import type { DateTimeString } from "@/types";

// How often the user menu asks whether something is wrong.
export const STATUS_SUMMARY_INTERVAL = 5 * 60_000;
// How often the status page asks for the tasks, while it is open.
export const STATUS_TASKS_INTERVAL = 10_000;

export type ServiceStatus = "ok" | "degraded" | "down" | "unknown";

export interface StatusService {
  key: string;
  label: string;
  // The heading the service is listed under: its app.
  group: string;
  // A Phosphor icon class.
  icon: string | null;
  // Where the service's name links to: a path in the admin, or an
  // http(s) address (a new tab).
  url?: string | null;
  status: ServiceStatus;
  detail: string;
  message: string;
  // Milliseconds the check took.
  duration: number;
}

export interface SystemStatus {
  checked_at: DateTimeString;
  // The worst of the services: ok, degraded or down.
  status: ServiceStatus;
  services: StatusService[];
}

export type TaskRunStatus = "QUEUED" | "RUNNING" | "SUCCESS" | "FAILURE";

export interface StatusTask {
  key: string | null;
  title: string;
  source: string;
  status: TaskRunStatus | "SCHEDULED";
  // When it started (running) or finished.
  at: DateTimeString | null;
  // Seconds.
  duration: number | null;
  error_message: string | null;
}

export interface RecurringTask {
  key: string | null;
  title: string;
  source: string;
  schedule: string;
  next_run_at: DateTimeString | null;
  last_run_at: DateTimeString | null;
  last_status: TaskRunStatus | null;
  error_message: string | null;
  // Past its next run without having started.
  overdue: boolean;
}

export interface StatusTasks {
  // Whether a task backend reports its tasks.
  connected: boolean;
  pending: StatusTask[];
  finished: StatusTask[];
  recurring: RecurringTask[];
  counts: { pending: number; failed: number };
  // Task backends that could not be read.
  errors: string[];
}

export interface RecentError {
  id: number;
  // The first line of the error.
  title: string;
  // The logger that reported it.
  logger: string;
  // How often it happened while the notification was unread.
  count: number;
  first_seen: DateTimeString;
  last_seen: DateTimeString;
  read: boolean;
}

export interface RecentErrors {
  // Error reports by email with the notifications app: otherwise there
  // is nothing to show.
  enabled: boolean;
  errors: RecentError[];
}

/** Whether the signed-in user has the status page. */
export function useStatusEnabled() {
  const { data: discover } = useDiscover();

  return discover?.status?.enabled === true;
}

/** The services, as last checked (at most a minute ago). */
export function useSystemStatus() {
  const http = useHttp();

  return useQuery({
    retry: false,
    queryKey: ["status", "services"],
    async queryFn() {
      const { data } = await http.get<SystemStatus>("/status");

      return data;
    },
  });
}

/** Check the services again, now. */
export function useRefreshStatus() {
  const http = useHttp();
  const queryClient = useQueryClient();

  return useMutation({
    async mutationFn() {
      const { data } = await http.post<SystemStatus>("/status/refresh");

      return data;
    },
    onSuccess(data) {
      queryClient.setQueryData(["status", "services"], data);
      queryClient.setQueryData(["status", "summary"], {
        status: data.status,
        checked_at: data.checked_at,
      });
      void queryClient.invalidateQueries({ queryKey: ["status", "tasks"] });
      void queryClient.invalidateQueries({ queryKey: ["status", "errors"] });
    },
  });
}

/** The viewer's latest error reports, for the Recent errors card. */
export function useRecentErrors() {
  const http = useHttp();

  return useQuery({
    retry: false,
    queryKey: ["status", "errors"],
    async queryFn() {
      const { data } = await http.get<RecentErrors>("/status/errors");

      return data;
    },
  });
}

export function useStatusTasks() {
  const http = useHttp();

  return useQuery({
    retry: false,
    queryKey: ["status", "tasks"],
    refetchInterval: STATUS_TASKS_INTERVAL,
    refetchIntervalInBackground: false,
    async queryFn() {
      const { data } = await http.get<StatusTasks>("/status/tasks");

      return data;
    },
  });
}

/** The overall status, for the dot on the user menu. */
export function useStatusSummary() {
  const http = useHttp();
  const enabled = useStatusEnabled();

  return useQuery({
    enabled,
    retry: false,
    queryKey: ["status", "summary"],
    refetchInterval: STATUS_SUMMARY_INTERVAL,
    refetchIntervalInBackground: false,
    async queryFn() {
      const { data } = await http.get<{
        status: ServiceStatus;
        checked_at: DateTimeString;
      }>("/status/summary");

      return data;
    },
  });
}

export type CommandRunStatus = "queued" | "running" | "succeeded" | "failed";

export interface CommandOption {
  // The keyword the command takes.
  name: string;
  label: string;
  help: string;
  type: "boolean" | "integer";
  default: boolean | number | null;
  // Whether the dialog asks how many items the option would affect.
  counted: boolean;
  // The command line flag ("--all"); null for a command that is a function.
  flag: string | null;
}

export interface CommandRun {
  status: CommandRunStatus;
  options: Record<string, boolean | number>;
  // The end of what the command printed, or the error.
  output: string;
  // Who started it.
  user: string | null;
  queued_at: DateTimeString;
  started_at: DateTimeString | null;
  finished_at: DateTimeString | null;
  // Seconds.
  duration: number | null;
}

export interface MaintenanceCommand {
  key: string;
  label: string;
  description: string;
  // The heading the command is listed under.
  group: string;
  // A Phosphor icon class.
  icon: string | null;
  // Whether Run opens a dialog first.
  confirm: boolean;
  // Whether it deletes data: a red button.
  destructive: boolean;
  // Whether it can take minutes (a warning when it runs in the request).
  long_running: boolean;
  // The management command it runs, "" for a function.
  command: string;
  options: CommandOption[];
  last_run: CommandRun | null;
}

export interface MaintenanceCommands {
  // Whether runs go to a task backend in the background, rather than
  // running in the request.
  in_background: boolean;
  commands: MaintenanceCommand[];
}

export function isCommandBusy(command: MaintenanceCommand) {
  const status = command.last_run?.status;

  return status === "queued" || status === "running";
}

/** The maintenance commands the viewer may run, with their latest runs. */
export function useMaintenanceCommands() {
  const http = useHttp();

  return useQuery({
    retry: false,
    queryKey: ["status", "commands"],
    // Followed closely while a run is queued or running.
    refetchInterval: (query) =>
      query.state.data?.commands.some(isCommandBusy)
        ? 3_000
        : STATUS_TASKS_INTERVAL * 3,
    refetchIntervalInBackground: false,
    async queryFn() {
      const { data } = await http.get<MaintenanceCommands>("/status/commands");

      return data;
    },
  });
}

/** How many items each counted option of a command would affect now. */
export function useCommandCounts(key: string | null) {
  const http = useHttp();

  return useQuery({
    enabled: key !== null,
    retry: false,
    gcTime: 0,
    queryKey: ["status", "commands", key, "counts"],
    async queryFn() {
      const { data } = await http.get<{
        counts: Record<string, number | null>;
      }>(`/status/commands/${key}/counts`);

      return data.counts;
    },
  });
}

/** Run a maintenance command; answers the command with its run. */
export function useRunCommand() {
  const http = useHttp();
  const queryClient = useQueryClient();

  return useMutation({
    async mutationFn({
      key,
      options,
    }: {
      key: string;
      options: Record<string, boolean | number>;
    }) {
      const { data } = await http.post<MaintenanceCommand>(
        `/status/commands/${key}/run`,
        { options },
      );

      return data;
    },
    onSuccess(command) {
      queryClient.setQueryData<MaintenanceCommands>(
        ["status", "commands"],
        (previous) =>
          previous && {
            ...previous,
            commands: previous.commands.map((entry) =>
              entry.key === command.key ? command : entry,
            ),
          },
      );
      void queryClient.invalidateQueries({ queryKey: ["status", "commands"] });
      void queryClient.invalidateQueries({ queryKey: ["status", "tasks"] });
    },
  });
}
