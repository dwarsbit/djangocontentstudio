import "@/components/illustrations/illustrations.css";

import type { IllustrationName } from "@/components/illustrations/names";
import { cn } from "@/lib/utils";

export type { IllustrationName };

// The files' markup, inlined by the build. Only these files of the
// package are ever rendered: nothing from a request reaches it.
const SOURCES = import.meta.glob<string>("../illustrations/*.svg", {
  query: "?raw",
  import: "default",
  eager: true,
});

function source(name: IllustrationName): string {
  return SOURCES[`../illustrations/${name}.svg`] ?? "";
}

/**
 * One illustration, 160 by 120 unless the class name sizes it.
 * Decorative: hidden from assistive technology, as the text beside it
 * says what it shows.
 */
export function Illustration({
  name,
  className,
}: {
  name: IllustrationName;
  className?: string;
}) {
  return (
    <span
      aria-hidden="true"
      data-slot="illustration"
      data-illustration={name}
      className={cn(
        "dcs-illustration inline-block w-40 h-30 shrink-0",
        className,
      )}
      dangerouslySetInnerHTML={{ __html: source(name) }}
    />
  );
}
