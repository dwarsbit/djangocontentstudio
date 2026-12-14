import { useQuery } from "@tanstack/react-query";

import { useHttp } from "@/hooks/use-http";
import type {
  Dashboard,
  Extension,
  MapSettings,
  Model,
  ModelGroup,
} from "@/types";

export function useDiscover() {
  const http = useHttp();

  return useQuery({
    retry: false,
    staleTime: Infinity,
    queryKey: ["model-groups"],
    async queryFn() {
      const { data } = await http.get<{
        version: string;
        // DEBUG: the UI showcase is offered; absent from older servers.
        debug?: boolean;
        // The developer tools button; absent from older servers.
        devtools?: boolean;
        dashboard: Dashboard;
        extensions: Extension[];
        // The main menu's Favorites (stored: on the server, else in the
        // browser) and Recent sections; absent from older servers.
        favorites?: { enabled: boolean; stored: boolean };
        recent?: {
          limit: number;
          // With the preferences app: whether the editor shows them.
          stored?: boolean;
          show?: boolean;
        };
        model_groups: ModelGroup[];
        models: Model[];
        user_model: string;
        // The server's time zone, which conditions compare dates in.
        time_zone?: string;
        // The notifications app; absent from older servers.
        notifications?: {
          enabled: boolean;
          // Days read (and unread) notifications are kept; null: kept.
          retention: number | null;
          unread_retention: number | null;
          // Whether the site emails a digest of unread notifications.
          digest?: boolean;
        };
        // The system status page, when the user may open it; absent
        // from older servers.
        status?: { enabled: boolean };
        // The Backups page, when the user may open it; absent from
        // older servers.
        backups?: { enabled: boolean };
        // The Email activity page, when the user may open it; absent
        // from older servers.
        email_activity?: { enabled: boolean };
        // The Audit log page, when the user may open it; absent from
        // older servers.
        audit_log?: { enabled: boolean };
        multitenancy: {
          enabled: boolean;
          tenant_model: string | null;
        };
        // What MapWidget's map shows and searches with; absent from
        // older servers.
        map?: MapSettings;
        media_library: {
          enabled: boolean;
          folders: boolean;
          // Offered when the admin site's crop_image hook can run: the
          // built-in one (with Pillow and metadata) or the site's own.
          crop: boolean;
          // Offered when the admin site's reset_crop hook can run.
          crop_reset?: boolean;
          // The media item attribute holding the properties editors set
          // (MediaProperties, such as the focal point); null when off.
          properties?: string | null;
          // The media item attribute holding the metadata read from its
          // file (MediaMetadata); null when off.
          metadata?: string | null;
          // The names of IMAGE_SIZES, in order.
          image_sizes?: string[];
          models: {
            media_model: string | null;
            folder_model: string | null;
          };
        };
      }>("/discover");

      return data;
    },
  });
}
