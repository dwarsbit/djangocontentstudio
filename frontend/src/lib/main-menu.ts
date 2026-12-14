import type { Path } from "react-router";

import type { ModelGroup, ModelGroupItem } from "@/types";

/** Whether a link's url leaves the admin: those open in a new tab. */
export function isExternalUrl(url: Partial<Path> | string | undefined) {
  return typeof url === "string" && /^https?:\/\//i.test(url);
}

/** A group's entries: its items, or its models on older servers. */
export function groupItems(group: ModelGroup): ModelGroupItem[] {
  return (
    group.items ??
    group.models.map((model) => ({ type: "model" as const, model }))
  );
}

/** The ids of the links and buttons placed in any group. */
export function groupedExtensionIds(groups: ModelGroup[]): Set<string> {
  const ids = new Set<string>();
  const walk = (group: ModelGroup) =>
    groupItems(group).forEach((item) => {
      if (item.type === "extension") {
        ids.add(item.extension_id);
      } else if (item.type === "group") {
        walk(item.group);
      }
    });

  groups.forEach(walk);

  return ids;
}
